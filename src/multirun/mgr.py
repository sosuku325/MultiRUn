import subprocess
import sys
import time
from pathlib import PurePath

POLL_INTERVAL = 1


def _script_name(script):
    return PurePath(script).name


class ProcessManager:
    def __init__(
        self,
        scripts,
        auto_restart=False,
        restart_delay=0,
        max_restarts=0,
        kill_others_on_failure=False,
        max_concurrent=0,
    ):
        self.scripts = list(scripts)
        self.auto_restart = auto_restart
        self.restart_delay = restart_delay
        self.max_restarts = max_restarts
        self.kill_others_on_failure = kill_others_on_failure
        self.max_concurrent = max_concurrent
        self.processes = {}
        self.pending_restarts = {}
        self.restart_counts = {}
        self.queue = []

    def start_all(self):
        if not self.max_concurrent:
            for script in self.scripts:
                self.start(script)
            return

        self.queue = list(self.scripts)
        self._start_queued()

    def start(self, script):
        if script in self.queue:
            self.queue.remove(script)
        self.restart_counts.pop(script, None)
        self._spawn(script)

    def _spawn(self, script):
        self.pending_restarts.pop(script, None)
        if self.is_running(script):
            return
        print(f"[multirun] start {_script_name(script)}")
        self.processes[script] = subprocess.Popen([sys.executable, script])

    def stop(self, script):
        self.restart_counts.pop(script, None)
        self.pending_restarts.pop(script, None)
        process = self.processes.pop(script, None)
        if process is None or process.poll() is not None:
            return
        process.terminate()
        process.wait()
        print(f"[multirun] stop {_script_name(script)}")

    def restart(self, script):
        self.stop(script)
        self.start(script)

    def is_running(self, script):
        process = self.processes.get(script)
        return process is not None and process.poll() is None

    def monitor(self):
        while self.processes or self.pending_restarts or self.queue:
            for script in list(self.processes):
                process = self.processes.get(script)
                if process is None:
                    continue
                exit_code = process.poll()
                if exit_code is not None:
                    self._handle_exit(script, exit_code)

            self._start_due_restarts()
            self._start_queued()

            if self.processes or self.pending_restarts or self.queue:
                time.sleep(POLL_INTERVAL)

        print("[multirun] all processes finished")

    def _handle_exit(self, script, exit_code):
        print(f"[multirun] {_script_name(script)} exited (exit code: {exit_code})")
        del self.processes[script]

        if exit_code != 0 and self.kill_others_on_failure:
            self._stop_others()
            return

        if not self.auto_restart:
            return

        count = self.restart_counts.get(script, 0) + 1
        if self.max_restarts and count > self.max_restarts:
            print(f"[multirun] {_script_name(script)} reached restart limit ({self.max_restarts})")
            return

        self.restart_counts[script] = count
        self.pending_restarts[script] = time.monotonic() + self.restart_delay

    def _stop_others(self):
        self.pending_restarts.clear()
        self.queue.clear()
        for script in list(self.processes):
            self.stop(script)

    def _start_queued(self):
        if not self.max_concurrent:
            return
        while self.queue and len(self.processes) + len(self.pending_restarts) < self.max_concurrent:
            self._spawn(self.queue.pop(0))

    def _start_due_restarts(self):
        now = time.monotonic()
        for script, due_at in list(self.pending_restarts.items()):
            if due_at <= now:
                del self.pending_restarts[script]
                self._spawn(script)

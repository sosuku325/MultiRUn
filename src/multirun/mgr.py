import subprocess
import sys
import time
from pathlib import PurePath

POLL_INTERVAL = 1


def _script_name(script):
    return PurePath(script).name


class ProcessManager:
    """Start, monitor, stop, and restart a set of child scripts."""

    def __init__(self, scripts, auto_restart=False):
        self.scripts = list(scripts)
        self.auto_restart = auto_restart
        self.processes = {}

    def start_all(self):
        for script in self.scripts:
            self.start(script)

    def start(self, script):
        if self.is_running(script):
            return
        print(f"[multirun] start {_script_name(script)}")
        self.processes[script] = subprocess.Popen([sys.executable, script])

    def stop(self, script):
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
        while self.processes:
            for script in list(self.processes):
                exit_code = self.processes[script].poll()
                if exit_code is not None:
                    self._handle_exit(script, exit_code)

            if self.processes:
                time.sleep(POLL_INTERVAL)

        print("[multirun] all processes finished")

    def _handle_exit(self, script, exit_code):
        print(f"[multirun] {_script_name(script)} exited (exit code: {exit_code})")
        if self.auto_restart:
            self.start(script)
        else:
            del self.processes[script]

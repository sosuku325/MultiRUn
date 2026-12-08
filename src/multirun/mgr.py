import signal
import subprocess
import sys
import threading
import time
import zlib
from pathlib import PurePath

POLL_INTERVAL = 1
CREATE_NEW_PROCESS_GROUP = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
_ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
_ANSI_RESET = "\033[0m"
_ANSI_COLORS = (
    "\033[36m",
    "\033[32m",
    "\033[33m",
    "\033[35m",
    "\033[34m",
    "\033[31m",
)
_LOG_LOCK = threading.Lock()


def _script_name(script):
    return PurePath(script).name


def _color_for(name):
    return _ANSI_COLORS[zlib.crc32(name.encode("utf-8")) % len(_ANSI_COLORS)]


def _enable_windows_ansi():
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        if mode.value & _ENABLE_VIRTUAL_TERMINAL_PROCESSING:
            return True
        return bool(kernel32.SetConsoleMode(handle, mode.value | _ENABLE_VIRTUAL_TERMINAL_PROCESSING))
    except (AttributeError, OSError):
        return False


def _color_enabled(no_color=False):
    if no_color:
        return False
    isatty = getattr(sys.stdout, "isatty", None)
    if isatty is None or not isatty():
        return False
    if sys.platform == "win32":
        return _enable_windows_ansi()
    return True


def _log(message, name=None, use_color=False, log_file=None):
    timestamp = time.strftime("%H:%M:%S")
    console_message = message
    if use_color and name is not None:
        console_message = f"{_color_for(name)}{message}{_ANSI_RESET}"
    with _LOG_LOCK:
        print(f"[{timestamp}] {console_message}")
        if log_file is not None:
            log_file.write(f"[{timestamp}] {message}\n")
            log_file.flush()


def _request_stop(process):
    if sys.platform == "win32":
        process.send_signal(signal.CTRL_BREAK_EVENT)
    else:
        process.terminate()


class ProcessManager:
    def __init__(
        self,
        scripts,
        auto_restart=False,
        restart_delay=0,
        max_restarts=0,
        kill_others_on_failure=False,
        max_concurrent=0,
        shutdown_timeout=5,
        no_color=False,
        log_file=None,
    ):
        self.scripts = list(scripts)
        self.auto_restart = auto_restart
        self.restart_delay = restart_delay
        self.max_restarts = max_restarts
        self.kill_others_on_failure = kill_others_on_failure
        self.max_concurrent = max_concurrent
        self.shutdown_timeout = shutdown_timeout
        self.use_color = _color_enabled(no_color)
        self.log_file = open(log_file, "a", encoding="utf-8") if log_file is not None else None
        self.processes = {}
        self.pending_restarts = {}
        self.restart_counts = {}
        self.queue = []
        self.output_threads = {}

    def close(self):
        with _LOG_LOCK:
            if self.log_file is not None:
                self.log_file.close()
                self.log_file = None

    def _write_log(self, message, name=None):
        _log(message, name=name, use_color=self.use_color, log_file=self.log_file)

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
        name = _script_name(script)
        self._write_log(f"[multirun] start {name}", name=name)
        process = subprocess.Popen(
            [sys.executable, "-u", script],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            bufsize=1,
            creationflags=CREATE_NEW_PROCESS_GROUP,
        )
        self.processes[script] = process
        thread = threading.Thread(target=self._forward_output, args=(script, process), daemon=True)
        thread.start()
        self.output_threads[script] = thread

    def _forward_output(self, script, process):
        name = _script_name(script)
        for line in process.stdout:
            self._write_log(f"[{name}] {line.rstrip()}", name=name)
        process.stdout.close()

    def _join_output(self, script):
        thread = self.output_threads.pop(script, None)
        if thread is not None:
            thread.join(timeout=1)

    def stop(self, script):
        self.restart_counts.pop(script, None)
        self.pending_restarts.pop(script, None)
        process = self.processes.pop(script, None)
        if process is None:
            return
        if process.poll() is not None:
            self._join_output(script)
            return

        name = _script_name(script)
        try:
            _request_stop(process)
        except OSError:
            process.terminate()

        try:
            process.wait(timeout=self.shutdown_timeout)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            self._write_log(f"[multirun] force killed {name}", name=name)

        self._join_output(script)
        self._write_log(f"[multirun] stop {name}", name=name)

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

        self._write_log("[multirun] all processes finished")

    def _handle_exit(self, script, exit_code):
        self._join_output(script)
        name = _script_name(script)
        self._write_log(f"[multirun] {name} exited (exit code: {exit_code})", name=name)
        del self.processes[script]

        if exit_code != 0 and self.kill_others_on_failure:
            self._stop_others()
            return

        if not self.auto_restart:
            return

        count = self.restart_counts.get(script, 0) + 1
        if self.max_restarts and count > self.max_restarts:
            self._write_log(
                f"[multirun] {name} reached restart limit ({self.max_restarts})",
                name=name,
            )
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

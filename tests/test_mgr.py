import io
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from multirun import mgr
from multirun.mgr import ProcessManager


class _TtyStringIO(io.StringIO):
    def isatty(self):
        return True


class ProcessManagerTest(unittest.TestCase):
    def setUp(self):
        self.log_capture = redirect_stdout(io.StringIO())
        self.log_capture.__enter__()
        self.addCleanup(self.log_capture.__exit__, None, None, None)

        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)

        self.original_poll_interval = mgr.POLL_INTERVAL
        mgr.POLL_INTERVAL = 0.05
        self.addCleanup(setattr, mgr, "POLL_INTERVAL", self.original_poll_interval)

        self.manager = ProcessManager([])

    def tearDown(self):
        for script in list(self.manager.processes):
            self.manager.stop(script)
        self.manager.close()

    def create_script(self, name, body):
        path = Path(self.temp_dir.name) / name
        path.write_text(body)
        return str(path)

    def test_start_launches_script(self):
        script = self.create_script("sleep.py", "import time\ntime.sleep(30)\n")

        self.manager.start(script)

        self.assertTrue(self.manager.is_running(script))

    def test_start_all_launches_multiple_scripts(self):
        first = self.create_script("first.py", "import time\ntime.sleep(30)\n")
        second = self.create_script("second.py", "import time\ntime.sleep(30)\n")
        self.manager = ProcessManager([first, second])

        self.manager.start_all()

        self.assertTrue(self.manager.is_running(first))
        self.assertTrue(self.manager.is_running(second))
        self.assertEqual(len(self.manager.processes), 2)

    def test_monitor_reports_exit_code(self):
        script = self.create_script("exit7.py", "raise SystemExit(7)\n")
        self.manager = ProcessManager([script])
        self.manager.start_all()

        output = io.StringIO()
        with redirect_stdout(output):
            self.manager.monitor()

        self.assertIn("exit code: 7", output.getvalue())
        self.assertEqual(self.manager.processes, {})

    def test_child_output_is_prefixed(self):
        script = self.create_script(
            "out.py",
            "import sys\n"
            "print('hello')\n"
            "print('oops', file=sys.stderr)\n",
        )
        self.manager = ProcessManager([script])
        self.manager.start_all()

        output = io.StringIO()
        with redirect_stdout(output):
            self.manager.monitor()

        self.assertIn("[out.py] hello", output.getvalue())
        self.assertIn("[out.py] oops", output.getvalue())
        self.assertRegex(output.getvalue(), r"\[\d{2}:\d{2}:\d{2}\] \[out.py\] hello")

    def test_color_detection_respects_tty_and_no_color(self):
        with redirect_stdout(_TtyStringIO()):
            with mock.patch.object(mgr, "_enable_windows_ansi", return_value=True):
                self.assertTrue(mgr._color_enabled())
            self.assertFalse(mgr._color_enabled(no_color=True))

    def test_color_for_is_deterministic(self):
        self.assertEqual(mgr._color_for("out.py"), mgr._color_for("out.py"))
        self.assertIn(mgr._color_for("out.py"), mgr._ANSI_COLORS)

    def test_logs_use_process_color(self):
        script = self.create_script("colored.py", "print('hello')\n")
        with mock.patch.object(mgr, "_color_enabled", return_value=True):
            self.manager = ProcessManager([script])

        output = io.StringIO()
        with redirect_stdout(output):
            self.manager.start_all()
            self.manager.monitor()

        color = mgr._color_for("colored.py")
        text = output.getvalue()
        self.assertIn(f"{color}[multirun] start colored.py{mgr._ANSI_RESET}", text)
        self.assertIn(f"{color}[colored.py] hello{mgr._ANSI_RESET}", text)

    def test_logs_have_no_ansi_codes_without_color(self):
        script = self.create_script("plain.py", "print('hello')\n")
        self.manager = ProcessManager([script])

        output = io.StringIO()
        with redirect_stdout(output):
            self.manager.start_all()
            self.manager.monitor()

        self.assertNotIn("\x1b[", output.getvalue())

    def test_log_file_captures_plain_log_lines(self):
        log_path = Path(self.temp_dir.name) / "multirun.log"
        script = self.create_script("logged.py", "print('hello')\n")
        with mock.patch.object(mgr, "_color_enabled", return_value=True):
            self.manager = ProcessManager([script], log_file=str(log_path))

        output = io.StringIO()
        with redirect_stdout(output):
            self.manager.start_all()
            self.manager.monitor()
        self.manager.close()

        log_text = log_path.read_text(encoding="utf-8")
        self.assertIn("[multirun] start logged.py", log_text)
        self.assertIn("[logged.py] hello", log_text)
        self.assertIn("exit code: 0", log_text)
        self.assertRegex(log_text, r"\[\d{2}:\d{2}:\d{2}\] \[logged.py\] hello")
        self.assertNotIn("\x1b[", log_text)
        color = mgr._color_for("logged.py")
        self.assertIn(f"{color}[logged.py] hello{mgr._ANSI_RESET}", output.getvalue())

    def test_log_file_appends_to_existing_content(self):
        log_path = Path(self.temp_dir.name) / "multirun.log"
        log_path.write_text("existing line\n", encoding="utf-8")
        script = self.create_script("appended.py", "print('hello')\n")
        self.manager = ProcessManager([script], log_file=str(log_path))

        self.manager.start_all()
        self.manager.monitor()
        self.manager.close()

        log_text = log_path.read_text(encoding="utf-8")
        self.assertTrue(log_text.startswith("existing line\n"))
        self.assertIn("[appended.py] hello", log_text)

    def test_stop_terminates_running_script(self):
        script = self.create_script("sleep.py", "import time\ntime.sleep(30)\n")
        self.manager.start(script)
        process = self.manager.processes[script]

        self.manager.stop(script)

        self.assertIsNotNone(process.poll())
        self.assertNotIn(script, self.manager.processes)

    def test_stop_joins_output_when_process_already_exited(self):
        script = self.create_script("quick.py", "print('done')\n")

        output = io.StringIO()
        with redirect_stdout(output):
            self.manager.start(script)
            process = self.manager.processes[script]
            process.wait()
            self.manager.stop(script)

        self.assertNotIn(script, self.manager.output_threads)
        self.assertIn("[quick.py] done", output.getvalue())

    def test_restart_replaces_running_process(self):
        script = self.create_script("sleep.py", "import time\ntime.sleep(30)\n")
        self.manager.start(script)
        old_process = self.manager.processes[script]

        self.manager.restart(script)

        new_process = self.manager.processes[script]
        self.assertIsNot(old_process, new_process)
        self.assertIsNotNone(old_process.poll())
        self.assertTrue(self.manager.is_running(script))
        self.assertEqual(len(self.manager.processes), 1)

    def test_auto_restart_launches_process_again(self):
        marker = Path(self.temp_dir.name) / "runs.txt"
        script = self.create_script(
            "restart.py",
            f"with open({str(marker)!r}, 'a', encoding='utf-8') as file:\n"
            "    file.write('x')\n",
        )
        self.manager = ProcessManager([script], auto_restart=True)
        self.manager.start_all()

        thread = threading.Thread(target=self.manager.monitor, daemon=True)
        thread.start()

        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if marker.exists() and len(marker.read_text(encoding="utf-8")) >= 2:
                break
            time.sleep(0.02)

        self.manager.auto_restart = False
        thread.join(timeout=5)

        self.assertFalse(thread.is_alive())
        self.assertGreaterEqual(len(marker.read_text(encoding="utf-8")), 2)

    def test_auto_restart_waits_for_delay(self):
        marker = Path(self.temp_dir.name) / "timestamps.txt"
        script = self.create_script(
            "delayed.py",
            "import time\n"
            f"with open({str(marker)!r}, 'a', encoding='utf-8') as file:\n"
            "    file.write(f'{time.monotonic()}\\n')\n",
        )
        self.manager = ProcessManager([script], auto_restart=True, restart_delay=0.3)
        self.manager.start_all()

        thread = threading.Thread(target=self.manager.monitor, daemon=True)
        thread.start()

        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if marker.exists() and len(marker.read_text(encoding="utf-8").splitlines()) >= 2:
                break
            time.sleep(0.02)

        self.manager.auto_restart = False
        thread.join(timeout=5)

        self.assertFalse(thread.is_alive())
        timestamps = [float(line) for line in marker.read_text(encoding="utf-8").splitlines()]
        self.assertGreaterEqual(len(timestamps), 2)
        self.assertGreaterEqual(timestamps[1] - timestamps[0], 0.25)

    def test_auto_restart_stops_at_limit(self):
        marker = Path(self.temp_dir.name) / "runs.txt"
        script = self.create_script(
            "limited.py",
            f"with open({str(marker)!r}, 'a', encoding='utf-8') as file:\n"
            "    file.write('x')\n",
        )
        self.manager = ProcessManager([script], auto_restart=True, max_restarts=2)
        self.manager.start_all()

        output = io.StringIO()
        with redirect_stdout(output):
            self.manager.monitor()

        self.assertIn("restart limit (2)", output.getvalue())
        self.assertEqual(len(marker.read_text(encoding="utf-8")), 3)
        self.assertEqual(self.manager.processes, {})

    def test_failure_stops_other_processes(self):
        failing = self.create_script("failing.py", "raise SystemExit(1)\n")
        sleeper = self.create_script("sleeper.py", "import time\ntime.sleep(30)\n")
        self.manager = ProcessManager([failing, sleeper], kill_others_on_failure=True)
        self.manager.start_all()
        sleeper_process = self.manager.processes[sleeper]

        output = io.StringIO()
        with redirect_stdout(output):
            self.manager.monitor()

        self.assertIsNotNone(sleeper_process.poll())
        self.assertEqual(self.manager.processes, {})
        self.assertEqual(self.manager.pending_restarts, {})
        self.assertIn("exit code: 1", output.getvalue())

    def test_max_concurrent_limits_running_processes(self):
        scripts = [
            self.create_script(f"worker{i}.py", "import time\ntime.sleep(0.3)\n")
            for i in range(3)
        ]
        self.manager = ProcessManager(scripts, max_concurrent=2)

        self.manager.start_all()

        self.assertEqual(len(self.manager.processes), 2)
        self.assertEqual(len(self.manager.queue), 1)

        thread = threading.Thread(target=self.manager.monitor, daemon=True)
        thread.start()

        max_seen = 0
        while thread.is_alive():
            max_seen = max(max_seen, len(self.manager.processes))
            time.sleep(0.01)

        thread.join(timeout=5)

        self.assertFalse(thread.is_alive())
        self.assertLessEqual(max_seen, 2)
        self.assertEqual(self.manager.queue, [])

    def test_stop_allows_graceful_exit(self):
        marker = Path(self.temp_dir.name) / "cleaned.txt"
        ready = Path(self.temp_dir.name) / "ready.txt"
        script = self.create_script(
            "graceful.py",
            "import signal\n"
            "import time\n"
            "stopped = []\n"
            "def handle(signum, frame):\n"
            f"    with open({str(marker)!r}, 'w', encoding='utf-8') as file:\n"
            "        file.write('cleaned')\n"
            "    stopped.append(True)\n"
            "signal.signal(signal.SIGTERM, handle)\n"
            "if hasattr(signal, 'SIGBREAK'):\n"
            "    signal.signal(signal.SIGBREAK, handle)\n"
            f"with open({str(ready)!r}, 'w', encoding='utf-8') as file:\n"
            "    file.write('ready')\n"
            "while not stopped:\n"
            "    time.sleep(0.05)\n",
        )
        self.manager = ProcessManager([script], shutdown_timeout=5)
        self.manager.start_all()
        self._wait_for_file(ready)

        self.manager.stop(script)

        self.assertEqual(marker.read_text(encoding="utf-8"), "cleaned")
        self.assertEqual(self.manager.processes, {})

    def test_stop_forces_kill_after_timeout(self):
        ready = Path(self.temp_dir.name) / "ready.txt"
        script = self.create_script(
            "stubborn.py",
            "import signal\n"
            "import time\n"
            "def ignore(signum, frame):\n"
            "    pass\n"
            "signal.signal(signal.SIGTERM, ignore)\n"
            "if hasattr(signal, 'SIGBREAK'):\n"
            "    signal.signal(signal.SIGBREAK, ignore)\n"
            f"with open({str(ready)!r}, 'w', encoding='utf-8') as file:\n"
            "    file.write('ready')\n"
            "while True:\n"
            "    time.sleep(0.05)\n",
        )
        self.manager = ProcessManager([script], shutdown_timeout=0.2)
        self.manager.start_all()
        self._wait_for_file(ready)
        process = self.manager.processes[script]

        output = io.StringIO()
        with redirect_stdout(output):
            self.manager.stop(script)

        self.assertIsNotNone(process.poll())
        self.assertIn("force killed", output.getvalue())

    def _wait_for_file(self, path, timeout=5):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if path.exists():
                return
            time.sleep(0.01)
        self.fail(f"timed out waiting for {path.name}")


if __name__ == "__main__":
    unittest.main()

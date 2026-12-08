<p align="right">
  <a href="README.md"><img src="https://img.shields.io/badge/Language-English-2f81f7?style=for-the-badge" alt="English"></a>
  <a href="README.ja.md"><img src="https://img.shields.io/badge/Language-%E6%97%A5%E6%9C%AC%E8%AA%9E-6e7681?style=for-the-badge" alt="日本語"></a>
</p>

# MultiRun

A tool for running multiple Python scripts at the same time. It monitors the processes and can restart or stop them. It uses only the Python 3 standard library.

## Usage

Change `SCRIPTS` in `src/multirun/main.py` to the scripts you want to run, then run:

```powershell
$env:PYTHONPATH="src"; python -m multirun.main
```

To use `ProcessManager` directly:

```python
from multirun.mgr import ProcessManager

manager = ProcessManager(
    ["app.py", "worker.py"],
    auto_restart=True,
    restart_delay=1,
    max_restarts=3,
    log_file="multirun.log",
)
try:
    manager.start_all()
    manager.monitor()
finally:
    manager.close()
```

`start_all()` starts all scripts, and `monitor()` keeps watching until the processes finish. Use `start(script)` to run one script, `stop(script)` to stop it, and `restart(script)` to restart it. `is_running(script)` returns whether it is running. If you use `log_file`, call `close()` when you are done.

## Settings

Arguments for `ProcessManager`:

- `scripts`: list of scripts to run
- `auto_restart` (`False`): restart a process when it exits
- `restart_delay` (`0`): seconds before an automatic restart
- `max_restarts` (`0`): maximum number of automatic restarts; `0` means unlimited
- `kill_others_on_failure` (`False`): stop the other processes when one exits with a non-zero code
- `max_concurrent` (`0`): maximum number of processes to run at once; `0` means unlimited
- `shutdown_timeout` (`5`): seconds to wait for a process to stop
- `no_color` (`False`): disable console colors
- `log_file` (`None`): log file, appended in UTF-8

If `max_concurrent` is set, `start_all()` starts up to the limit and waits for a free slot before starting the rest.

## Logs

Each line looks like `[HH:MM:SS] [name] message`. The stdout and stderr of a child process are combined.

If the console supports colors, each process name gets its own color. Set `no_color=True` to turn this off.

If `log_file` is set, the same lines are also written to the file. The file does not contain color codes.

## Stopping

On Windows, child processes are started with `CREATE_NEW_PROCESS_GROUP`, and `CTRL_BREAK_EVENT` is sent to stop them. To clean up in the child process, register a handler for `signal.SIGBREAK`.

If a process does not exit within `shutdown_timeout` seconds, it is killed. On POSIX, `SIGTERM` is sent.

## Tests

```powershell
python -m unittest discover -s tests -v
```

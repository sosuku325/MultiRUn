<p align="right">
  <a href="README.md"><img src="https://img.shields.io/badge/Language-English-6e7681?style=for-the-badge" alt="English"></a>
  <a href="README.ja.md"><img src="https://img.shields.io/badge/Language-%E6%97%A5%E6%9C%AC%E8%AA%9E-2f81f7?style=for-the-badge" alt="日本語"></a>
</p>

# MultiRun

複数の Python スクリプトを同時に動かすツール。プロセスの終了を監視し、再起動や停止を行う。Python 3 の標準ライブラリだけで動く。

## 使い方

`src/multirun/main.py` の `SCRIPTS` を動かしたいスクリプトに変えて実行する。

```powershell
$env:PYTHONPATH="src"; python -m multirun.main
```

`ProcessManager` を直接使う場合:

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

`start_all()` で全部起動し、`monitor()` で終了まで見る。1つだけ動かすときは `start(script)`、止めるときは `stop(script)`、再起動は `restart(script)`。`is_running(script)` で動いているか分かる。`log_file` を使ったら最後に `close()` を呼ぶ。

## 設定

`ProcessManager` の引数:

- `scripts`: 動かすスクリプトのリスト
- `auto_restart` (`False`): 終了したら自動で再起動する
- `restart_delay` (`0`): 自動再起動までの秒数
- `max_restarts` (`0`): 自動再起動の上限。`0` は無制限
- `kill_others_on_failure` (`False`): 終了コードが0以外なら他のプロセスを止める
- `max_concurrent` (`0`): 同時に動かすプロセスの上限。`0` は無制限
- `shutdown_timeout` (`5`): 停止を待つ秒数
- `no_color` (`False`): コンソールの色を消す
- `log_file` (`None`): ログを書くファイル。UTF-8で追記する

`max_concurrent` を指定すると、`start_all()` は上限まで起動し、残りは空きが出るまで待つ。

## ログ

`[HH:MM:SS] [名前] 本文` の形式で出す。子プロセスの stdout と stderr はまとめて表示する。

コンソールが色に対応していれば、プロセス名ごとに色が付く。`no_color=True` で消せる。

`log_file` を指定すると、同じ内容をファイルにも書く。ファイルには色を付けない。

## 停止

Windows では `CREATE_NEW_PROCESS_GROUP` を付けて子プロセスを起動し、`CTRL_BREAK_EVENT` を送る。子プロセス側で後片付けするには `signal.SIGBREAK` を登録する。

`shutdown_timeout` 秒待っても終わらないときは強制終了する。POSIX では `SIGTERM` を送る。

## テスト

```powershell
python -m unittest discover -s tests -v
```

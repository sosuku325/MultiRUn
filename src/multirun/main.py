from multirun.mgr import ProcessManager

SCRIPTS = ["a.py", "i.py"]


def main():
    manager = ProcessManager(SCRIPTS)
    manager.start_all()
    manager.monitor()


if __name__ == "__main__":
    main()

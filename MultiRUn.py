import subprocess
import sys
import time

program = ["a.py", "i.py"]
proc = []

for programs in program:
    print(f"start{programs}")
    process = subprocess.Popen([sys.executable, programs])
    proc.append((programs, process))

while True:
    for program, process in proc[:]:
        ended_prog = process.poll()

        if ended_prog is not None:
            print(f"{program} has stop (code: {ended_prog})")
            proc.remove((program, process))

    if not proc:
        print("done")
        break

    time.sleep(1)

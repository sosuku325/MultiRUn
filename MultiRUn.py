import subprocess
import sys
import time

program = ["a.py","i.py"]
proc = []

for programs in program:
    print(f"start{programs}")
    process = subprocess.Popen([sys.executable, programs])
    proc.append(process)
    

while True:
    for  process in proc[:]:
        if process.poll() is not None:
            print("proc has stop")
            proc.remove(process)
            
    if not proc:
        print("done")
        break
            
    time.sleep(1)
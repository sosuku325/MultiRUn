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
            
            
    time.sleep(1)
    print("done")
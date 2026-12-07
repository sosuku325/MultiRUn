import subprocess
import sys

program = ["a.py","i.py"]

for programs in program:
    print(f"start{programs}")
    subprocess.Popen([sys.executable, programs])
    


print("done")
    
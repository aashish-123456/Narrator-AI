import os, subprocess, sys, time
from pathlib import Path
grandchild = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])
Path(r'C:\Users\aashish\Downloads\AI-Tool-Stack\protocol_extractor_v2\oncology_phase36_9_acceptance\_tmp_cancel\grandchild.txt').write_text(str(grandchild.pid), encoding='utf-8')
time.sleep(60)

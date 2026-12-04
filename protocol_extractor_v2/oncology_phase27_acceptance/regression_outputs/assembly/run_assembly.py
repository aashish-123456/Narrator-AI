import json, os, socket, sys
from pathlib import Path
os.environ['CSR_POST_EXTRACTION_USE_LLM'] = '1'
os.environ['CSR_LLM_ROUTING'] = 'local'
os.environ['CSR_ASSEMBLY_MODEL'] = 'gemma4:latest'
os.environ['OLLAMA_LOCAL_URL'] = 'http://127.0.0.1:11434'
os.environ['CSR_ASSEMBLY_TIMEOUT_SECONDS'] = '100'
os.environ.pop('OLLAMA_API_KEY', None)
sys.path[:0] = [sys.argv[1], sys.argv[2]]
orig = socket.socket.connect
def guard(self, address):
    host = address[0] if isinstance(address, tuple) else str(address)
    if host not in {'127.0.0.1', 'localhost', '::1'}:
        raise OSError('EXTERNAL_NETWORK_BLOCKED')
    return orig(self, address)
socket.socket.connect = guard
import csr_full_template as full
headings = json.loads(Path(sys.argv[3]).read_text(encoding='utf-8'))
rows = json.loads(Path(sys.argv[4]).read_text(encoding='utf-8'))
result = full.assess_sections(headings, rows, study_id='SYN-P27-8801')
Path(sys.argv[5]).write_text(json.dumps(result), encoding='utf-8')

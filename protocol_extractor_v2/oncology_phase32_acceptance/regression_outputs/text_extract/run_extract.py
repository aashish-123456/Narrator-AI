import json, os, socket, sys
from pathlib import Path
os.environ['CSR_LLM_ROUTING'] = 'local'
os.environ['OLLAMA_LOCAL_URL'] = 'http://127.0.0.1:11434'
os.environ['OLLAMA_MODEL'] = 'gemma4:31b'
os.environ['OLLAMA_VISION_MODEL'] = 'gemma4:31b'
os.environ['OLLAMA_TIMEOUT_SECONDS'] = '40'
os.environ['DATABASE_URL'] = 'sqlite:///' + Path(sys.argv[2]).as_posix()
os.environ['STORAGE_ROOT'] = sys.argv[3]
os.environ.pop('OLLAMA_API_KEY', None)
sys.path.insert(0, sys.argv[1])
orig = socket.socket.connect
def guard(self, address):
    host = address[0] if isinstance(address, tuple) else str(address)
    if host not in {'127.0.0.1', 'localhost', '::1'}:
        raise OSError('EXTERNAL_NETWORK_BLOCKED')
    return orig(self, address)
socket.socket.connect = guard
import pip_bridge
result = pip_bridge.extract_pdf(Path(sys.argv[4]).read_bytes(), 'protocol.pdf', lambda *_: None)
texts = []
for extracted in result.pages:
    for region in extracted.regions:
        texts.append(region.text or '')
joined = '\n'.join(texts)
Path(sys.argv[5]).write_text(json.dumps({'status': 'RETURNED', 'llm_calls': int((result.llm or {}).get('calls') or 0), 'text': joined, 'base_url': os.getenv('OLLAMA_BASE_URL'), 'model': os.getenv('OLLAMA_MODEL'), 'study_present': 'SYN-P32-8801' in joined, 'rate_present': '30.0%' in joined}), encoding='utf-8')

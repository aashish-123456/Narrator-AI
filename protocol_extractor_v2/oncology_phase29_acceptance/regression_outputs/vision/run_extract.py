import json, os, socket, sys
from pathlib import Path
os.environ['CSR_LLM_ROUTING'] = 'local'
os.environ['OLLAMA_LOCAL_URL'] = 'http://127.0.0.1:11434'
os.environ['OLLAMA_MODEL'] = sys.argv[6]
os.environ['OLLAMA_VISION_MODEL'] = sys.argv[6]
os.environ['OLLAMA_TIMEOUT_SECONDS'] = '800' if sys.argv[5].lower().endswith('.png') else '40'
os.environ['DATABASE_URL'] = 'sqlite:///' + Path(sys.argv[2]).as_posix()
os.environ['STORAGE_ROOT'] = sys.argv[3]
os.environ['CSR_EXTRACTION_TRACE_PATH'] = sys.argv[7]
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
result = pip_bridge.extract_pdf(Path(sys.argv[4]).read_bytes(), sys.argv[5], lambda *_: None)
texts = []
for page in result.pages:
    for region in page.regions:
        texts.append(region.text or '')
Path(sys.argv[8]).write_text(json.dumps({'status': 'RETURNED', 'document_id': result.document_id, 'llm_calls': int((result.llm or {}).get('calls') or 0), 'text': '\n'.join(texts), 'base_url': os.getenv('OLLAMA_BASE_URL'), 'model': os.getenv('OLLAMA_MODEL')}), encoding='utf-8')

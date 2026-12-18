import json, os, socket, sys
from pathlib import Path
os.environ['CSR_LLM_ROUTING'] = 'local'
os.environ['DATABASE_URL'] = 'sqlite:///' + Path(sys.argv[2]).as_posix()
os.environ['STORAGE_BACKEND'] = 'local'
os.environ['STORAGE_ROOT'] = sys.argv[3]
sys.path.insert(0, sys.argv[1])
orig = socket.socket.connect
def guard(self, address):
    host = address[0] if isinstance(address, tuple) else str(address)
    if host not in {'127.0.0.1', 'localhost', '::1'}:
        raise OSError('EXTERNAL_NETWORK_BLOCKED:' + host)
    return orig(self, address)
socket.socket.connect = guard
import pip_bridge
payload = Path(sys.argv[4]).read_bytes()
try:
    result = pip_bridge.extract_pdf(payload, 'phase23-protocol.pdf', lambda *_: None)
    texts = []
    for page in result.pages:
        for region in page.regions:
            texts.append({'page': page.number, 'kind': region.kind, 'text': (region.text or '')[:240]})
    body = {'status': 'RETURNED', 'page_count': result.page_count, 'regions': texts, 'llm': result.llm, 'route': os.getenv('CSR_LLM_ROUTE_STATUS'), 'base_url': os.getenv('OLLAMA_BASE_URL')}
except Exception as exc:
    body = {'status': 'BLOCKED', 'error': type(exc).__name__ + ': ' + str(exc)[:400]}
Path(sys.argv[5]).write_text(json.dumps(body, default=str), encoding='utf-8')

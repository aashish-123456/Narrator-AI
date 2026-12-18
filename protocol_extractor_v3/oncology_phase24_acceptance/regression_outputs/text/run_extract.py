import json, os, socket, sys
from pathlib import Path
os.environ['CSR_LLM_ROUTING'] = 'local'
os.environ['DATABASE_URL'] = 'sqlite:///' + Path(sys.argv[2]).as_posix()
os.environ['STORAGE_BACKEND'] = 'local'
os.environ['STORAGE_ROOT'] = sys.argv[3]
os.environ['CSR_EXTRACTION_TRACE_PATH'] = sys.argv[6]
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
    result = pip_bridge.extract_pdf(payload, sys.argv[7], lambda *_: None)
    joined = []
    for page in result.pages:
        for region in page.regions:
            joined.append(region.text or '')
    text = '\n'.join(joined)
    body = {'status': 'RETURNED', 'page_count': result.page_count, 'marker_found': 'SYN-P24-8801 efficacy marker' in text, 'rate_found': '12.0%' in text, 'vision_marker_found': 'SYN-P24-VISION' in text, 'llm': result.llm, 'route': os.getenv('CSR_LLM_ROUTE_STATUS'), 'base_url': os.getenv('OLLAMA_BASE_URL'), 'configured_model': os.getenv('OLLAMA_MODEL', ''), 'document_id': result.document_id}
except Exception as exc:
    body = {'status': 'BLOCKED', 'error': type(exc).__name__ + ': ' + str(exc)[:400]}
Path(sys.argv[5]).write_text(json.dumps(body, default=str), encoding='utf-8')

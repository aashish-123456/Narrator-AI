import asyncio, json, os, socket, sys, time
from pathlib import Path
os.environ['CSR_LLM_ROUTING'] = 'local'
os.environ['LLM_PROVIDER'] = 'ollama'
os.environ['OLLAMA_BASE_URL'] = 'http://127.0.0.1:11434'
os.environ['OLLAMA_MODEL'] = 'gemma4:31b'
os.environ['OLLAMA_TIMEOUT_SECONDS'] = '20'
os.environ.pop('OLLAMA_API_KEY', None)
sys.path[:0] = [sys.argv[1], sys.argv[2]]
orig = socket.socket.connect
def guard(self, address):
    host = address[0] if isinstance(address, tuple) else str(address)
    if host not in {'127.0.0.1', 'localhost', '::1'}:
        raise OSError('EXTERNAL_NETWORK_BLOCKED')
    return orig(self, address)
socket.socket.connect = guard
from pip_api.adapters.llm import OllamaProvider, _coerce_json
from pip_api.config import get_settings
get_settings.cache_clear()
settings = get_settings()
base = settings.ollama_base_url
model = settings.ollama_model
body = {'client': 'OllamaProvider.complete', 'configured_model': model, 'endpoint_type': 'local', 'base_url': base, 'api_key_sent': False, 'attempted': False, 'completed': False, 'validated_output': False, 'hosted_contacted': False}
if 'ollama.com' in base or not base.startswith('http://127.0.0.1') and 'localhost' not in base:
    body['status'] = 'BLOCKED'
    body['error'] = 'refused non-local endpoint'
else:
    provider = OllamaProvider(model, base, None)
    started = time.perf_counter()
    body['attempted'] = True
    try:
        response = asyncio.run(provider.complete(system='Reply with one JSON object and no other text.', prompt='Return {"marker":"SYN-P25-MARKER"}.', max_tokens=40))
        parsed = _coerce_json(response.text or '')
        body.update({'status': 'RETURNED', 'completed': True, 'elapsed_seconds': round(time.perf_counter()-started, 3), 'response_model': response.model, 'validated_output': isinstance(parsed, dict) and parsed.get('marker') == 'SYN-P25-MARKER', 'output_chars': len(response.text or '')})
    except Exception as exc:
        message = str(exc).replace(getattr(settings, 'ollama_api_key', None) or '___', '[redacted]')
        body.update({'status': 'MODEL_MISSING' if 'not found' in message.lower() or '404' in message else 'FAILED', 'completed': False, 'elapsed_seconds': round(time.perf_counter()-started, 3), 'error_type': type(exc).__name__, 'error': message[:240]})
malformed = _coerce_json('not json')
body['malformed_response_status'] = 'FAILED' if malformed is None else 'UNEXPECTED'
Path(sys.argv[3]).write_text(json.dumps(body), encoding='utf-8')

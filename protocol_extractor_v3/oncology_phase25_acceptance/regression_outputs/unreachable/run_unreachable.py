import asyncio, json, os, sys, time
from pathlib import Path
os.environ['OLLAMA_TIMEOUT_SECONDS'] = '3'
os.environ.pop('OLLAMA_API_KEY', None)
sys.path[:0] = [sys.argv[1], sys.argv[2]]
from pip_api.adapters.llm import OllamaProvider
from pip_api.config import get_settings
get_settings.cache_clear()
provider = OllamaProvider('gemma4:31b', 'http://127.0.0.1:9', None)
started = time.perf_counter()
try:
    asyncio.run(provider.complete(system='Reply with JSON.', prompt='Return {"marker":"SYN-P25-MARKER"}.', max_tokens=20))
    status = 'UNEXPECTED_SUCCESS'
except Exception as exc:
    status = 'FAILED_CLOSED'
Path(sys.argv[3]).write_text(json.dumps({'status': status, 'elapsed_seconds': round(time.perf_counter()-started, 3), 'fallback': None, 'hosted_contacted': False}), encoding='utf-8')

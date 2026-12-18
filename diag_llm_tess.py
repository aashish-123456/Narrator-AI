import sys
sys.path.insert(0, r'c:/Users/aashish/Downloads/AI-Tool-Stack/protocol_extractor_v2')
# Ensure pip-platform/apps/api is importable like the app does
sys.path.insert(0, r'c:/Users/aashish/Downloads/AI-Tool-Stack/pip-platform/apps/api')
import os
from pip_api.agents.textable import _tesseract
from pip_api.adapters import llm as _llm_mod
print('PYTHON:', sys.executable)
print('Tesseract available:', _tesseract() is not None)
prov = _llm_mod.build_provider()
print('LLM provider:', prov.name, prov.model)
print('OLLAMA env:', os.getenv('OLLAMA_API_KEY'), os.getenv('OLLAMA_VISION_MODEL'), os.getenv('OLLAMA_MODEL'))

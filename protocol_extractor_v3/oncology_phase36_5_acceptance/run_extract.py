import json, os, sys
from pathlib import Path
os.environ['DATABASE_URL']='sqlite:///'+Path(sys.argv[1]).as_posix()
os.environ['STORAGE_ROOT']=sys.argv[2]
os.environ['CSR_LLM_ROUTING']='local'
os.environ['OLLAMA_LOCAL_URL']='http://127.0.0.1:11434'
os.environ.pop('OLLAMA_API_KEY', None)
from pip_bridge import extract_pdf
pdf=Path(sys.argv[3]).read_bytes()
result=extract_pdf(pdf, Path(sys.argv[3]).name)
Path(sys.argv[4]).write_text(json.dumps({'document_id': result.document_id, 'filename': result.filename, 'page_count': result.page_count, 'status': result.status, 'llm': result.llm}, default=str), encoding='utf-8')

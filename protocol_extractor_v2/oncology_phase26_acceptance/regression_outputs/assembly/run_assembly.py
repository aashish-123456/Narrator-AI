import json, os, socket, sys
from pathlib import Path
os.environ['CSR_POST_EXTRACTION_USE_LLM'] = '1'
os.environ['CSR_LLM_ROUTING'] = 'local'
os.environ['CSR_ASSEMBLY_MODEL'] = sys.argv[4]
os.environ['OLLAMA_LOCAL_URL'] = 'http://127.0.0.1:11434'
os.environ['CSR_ASSEMBLY_TIMEOUT_SECONDS'] = '240'
os.environ.pop('OLLAMA_API_KEY', None)
sys.path[:0] = [sys.argv[1], sys.argv[2]]
orig = socket.socket.connect
def guard(self, address):
    host = address[0] if isinstance(address, tuple) else str(address)
    if host not in {'127.0.0.1', 'localhost', '::1'}:
        raise OSError('EXTERNAL_NETWORK_BLOCKED')
    return orig(self, address)
socket.socket.connect = guard
import csr_post_extraction as post
rows = json.loads(Path(sys.argv[3]).read_text(encoding='utf-8'))
outcome = post.run_heading('11.5', 'Efficacy Results', rows, study_id='SYN-P26-8801')
os.environ['CSR_POST_EXTRACTION_USE_LLM'] = ''
missing = post.run_heading('12.3', 'Serious Adverse Events', [row for row in rows if row.get('evidence_id') != 'EV-P26-TLF'], study_id='SYN-P26-8801')
draft = outcome['draft']
body = {
  'packet_status': outcome['packet']['status'],
  'selected_ids': [item.get('evidence_id') for item in outcome['packet']['selection_reasons']],
  'rejected': outcome['packet'].get('missing_evidence'),
  'foreign_rejected': [item.get('evidence_id') for item in (outcome.get('intent') and [])],
  'draft_status': draft.get('status'),
  'candidate_text': draft.get('candidate_text') or '',
  'claims': draft.get('claims') or [],
  'model_identifier': draft.get('model_identifier') or draft.get('configured_model'),
  'attempted': draft.get('attempted'),
  'completed': draft.get('completed'),
  'model_invoked': draft.get('model_invoked'),
  'accepted_for_population': draft.get('accepted_for_population'),
  'validation': outcome['validation'],
  'missing_heading_status': missing['packet']['status'],
  'missing_model_invoked': missing['draft'].get('model_invoked'),
  'detail': draft.get('detail'),
  'configured_model': draft.get('configured_model'),
  'fallback': draft.get('fallback'),
}
retrieved = outcome['packet']
body['foreign_in_packet'] = 'EV-P26-FOREIGN' in json.dumps(retrieved)
Path(sys.argv[5]).write_text(json.dumps(body), encoding='utf-8')

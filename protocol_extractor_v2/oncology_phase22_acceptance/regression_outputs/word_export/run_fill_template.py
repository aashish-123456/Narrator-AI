import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import fitz, csr_export
out = Path(sys.argv[2]); template = sys.argv[3]
lines = ['Protocol Number: SYN-CARD-1001', 'Sponsor: Synthetic Sponsor Unit', 'Investigational Product: SYN-CARD stent', 'Indication: Coronary artery disease', 'Primary endpoint: MACE at Week 52']
document = fitz.open(); page = document.new_page(); y = 72
for line in lines:
    page.insert_text((72, y), line); y += 16
payload = document.tobytes(); document.close()
import types
result = types.SimpleNamespace(pdf_bytes=payload, pages=[], filename='cardio.pdf')
sap = types.SimpleNamespace(pdf_bytes=payload, pages=[], filename='cardio-sap.pdf')
docs = [{'kind': 'protocol', 'name': 'cardio.pdf', 'result': result}, {'kind': 'sap', 'name': 'cardio-sap.pdf', 'result': sap}]
try:
    exported = csr_export.fill_template(template, None, [], 'phase22_synthetic', str(out), package_docs=docs)
    status, error = 'RETURNED', ''
except Exception as exc:
    exported, status, error = {}, 'BLOCKED', type(exc).__name__ + ': ' + str(exc)[:300]
(out / 'word_result.json').write_text(json.dumps({'status': status, 'error': error, 'docx': exported.get('docx'), 'pdf': exported.get('pdf')}, default=str), encoding='utf-8')

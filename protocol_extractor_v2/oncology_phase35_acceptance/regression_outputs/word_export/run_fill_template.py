import json, sys, types
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import fitz, csr_builder, csr_export
out=Path(sys.argv[2]); template=sys.argv[3]; study=sys.argv[4]
document=fitz.open(); page=document.new_page(); page.insert_text((72,72), f'Protocol Number: {study}')
payload=document.tobytes(); document.close()
def doc(kind, name):
 return {'kind':kind,'name':name,'result':types.SimpleNamespace(pdf_bytes=payload, pages=[], filename=name)}
docs=[doc('protocol','protocol.pdf'), doc('sap','sap.pdf'), doc('tlf','tlf.pdf')]
cover=csr_builder.CSRTitlePage(cover_date='1 January 2026', fields={'study_title':csr_builder.CSRValue('Synthetic Phase 35 Cardiology Study','manual'),'protocol':csr_builder.CSRValue(study,'manual'),'test_drug':csr_builder.CSRValue('SYN-P35 stent','manual'),'indication':csr_builder.CSRValue('Coronary artery disease','manual'),'sponsors':csr_builder.CSRValue('Synthetic Sponsor Unit','manual'),'clinical_phase':csr_builder.CSRValue('2','manual'),'study_description':csr_builder.CSRValue('Synthetic Phase 35 cardiology study package.','manual')})
items=[]
for raw in json.loads(Path(sys.argv[5]).read_text(encoding='utf-8')):
 items.append(types.SimpleNamespace(**raw, title=raw['name'], caption=raw['name']))
try:
 exported=csr_export.fill_template(template, cover, items, 'phase35_synthetic', str(out), package_docs=docs)
 status, error='RETURNED',''
except Exception as exc:
 exported, status, error={}, 'BLOCKED', type(exc).__name__+': '+str(exc)[:300]
(out/'word_result.json').write_text(json.dumps({'status':status,'error':error}), encoding='utf-8')

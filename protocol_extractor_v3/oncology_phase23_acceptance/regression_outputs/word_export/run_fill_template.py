import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import fitz, csr_builder, csr_export, study_package_gate
out = Path(sys.argv[2]); template = sys.argv[3]
study = sys.argv[4]
lines = [f'Protocol Number: {study}', 'Sponsor: Synthetic Sponsor Unit', 'Investigational Product: SYN-P23 stent', 'Indication: Coronary artery disease', 'Primary endpoint: response rate at Week 24', 'Table P23 Efficacy', 'Arm SYN', 'Rate 12.0%', 'Footnote: p23 exact footnote']
document = fitz.open(); page = document.new_page(); y = 72
for line in lines:
    page.insert_text((72, y), line); y += 16
payload = document.tobytes(); document.close()
import types
def doc(kind, name):
    return {'kind': kind, 'name': name, 'result': types.SimpleNamespace(pdf_bytes=payload, pages=[], filename=name)}
docs = [doc('protocol', 'protocol.pdf'), doc('sap', 'sap.pdf'), doc('tlf', 'tlf.pdf')]
assessment = study_package_gate.assess_package(docs)
accepted = any(getattr(item, 'source_type', '').lower() == 'tlf' and getattr(item, 'identity_status', '') in {'MATCH', 'ACCEPTED_FOR_PACKAGE'} for item in assessment.documents)
cover = csr_builder.CSRTitlePage(cover_date='1 January 2026', fields={
    'study_title': csr_builder.CSRValue('Synthetic Phase 23 Cardiology Study', 'manual'),
    'protocol': csr_builder.CSRValue(study, 'manual'),
    'test_drug': csr_builder.CSRValue('SYN-P23 stent', 'manual'),
    'indication': csr_builder.CSRValue('Coronary artery disease', 'manual'),
    'sponsors': csr_builder.CSRValue('Synthetic Sponsor Unit', 'manual'),
    'clinical_phase': csr_builder.CSRValue('2', 'manual'),
    'study_description': csr_builder.CSRValue('Section 11.5 efficacy table. Arm SYN. Rate 12.0%. Footnote: p23 exact footnote.', 'manual'),
})
item = types.SimpleNamespace(key='T-P23', name='Table P23 Efficacy', title='Table P23 Efficacy', section='11.5', markdown='| Arm | Rate |\n| --- | --- |\n| SYN | 12.0% |\n\nFootnote: p23 exact footnote', footnote='p23 exact footnote', caption='Caption P23 efficacy rate')
items = [item] if accepted else []
try:
    exported = csr_export.fill_template(template, cover, items, 'phase23_synthetic', str(out), package_docs=docs)
    status, error = 'RETURNED', ''
except Exception as exc:
    exported, status, error = {}, 'BLOCKED', type(exc).__name__ + ': ' + str(exc)[:300]
(out / 'word_result.json').write_text(json.dumps({'status': status, 'error': error, 'tlf_accepted': accepted, 'package_status': assessment.package_status, 'docx': exported.get('docx'), 'pdf': exported.get('pdf')}, default=str), encoding='utf-8')

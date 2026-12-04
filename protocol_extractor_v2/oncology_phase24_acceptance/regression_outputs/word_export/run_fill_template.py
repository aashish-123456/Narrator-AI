import json, sys, types
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import fitz, csr_builder, csr_export, study_package_gate
out = Path(sys.argv[2]); template = sys.argv[3]; study = sys.argv[4]
lines = [f'Protocol Number: {study}', 'Sponsor: Synthetic Sponsor Unit', 'Investigational Product: SYN-P24 stent', 'Indication: Coronary artery disease', 'Primary endpoint: response rate at Week 24']
document = fitz.open(); page = document.new_page(); y = 72
for line in lines:
    page.insert_text((72, y), line); y += 16
payload = document.tobytes(); document.close()
def doc(kind, name):
    return {'kind': kind, 'name': name, 'result': types.SimpleNamespace(pdf_bytes=payload, pages=[], filename=name)}
docs = [doc('protocol', 'protocol.pdf'), doc('sap', 'sap.pdf'), doc('tlf', 'tlf.pdf')]
assessment = study_package_gate.assess_package(docs)
accepted = any(getattr(item, 'source_type', '').lower() == 'tlf' and getattr(item, 'identity_status', '') in {'MATCH', 'ACCEPTED_FOR_PACKAGE'} for item in assessment.documents)
cover = csr_builder.CSRTitlePage(cover_date='1 January 2026', fields={
    'study_title': csr_builder.CSRValue('Synthetic Phase 24 Cardiology Study', 'manual'),
    'protocol': csr_builder.CSRValue(study, 'manual'),
    'test_drug': csr_builder.CSRValue('SYN-P24 stent', 'manual'),
    'indication': csr_builder.CSRValue('Coronary artery disease', 'manual'),
    'sponsors': csr_builder.CSRValue('Synthetic Sponsor Unit', 'manual'),
    'clinical_phase': csr_builder.CSRValue('2', 'manual'),
    'study_description': csr_builder.CSRValue('Synthetic section text for Phase 24.', 'manual'),
})
def item(key, name, section, arm, note):
    return types.SimpleNamespace(key=key, evidence_id=key, name=name, title=name, section=section, markdown='| Arm | Rate |\n| --- | --- |\n| ' + arm + ' | 12.0% |', footnote=note, caption=name)
items = [
    item('EV-P24-EFF', 'Table P24 Efficacy', '11.5', 'SYN', 'p24 exact footnote'),
    item('EV-P24-EFF', 'Table P24 Efficacy', '11.5', 'SYN', 'p24 exact footnote'),
    item('EV-P24-BASE', 'Table P24 Baseline age', '11.2', 'ALPHA', 'p24 baseline footnote'),
    item('EV-P24-COMP', 'Table P24 Treatment compliance', '11.3', 'BETA', 'p24 compliance footnote'),
] if accepted else []
try:
    exported = csr_export.fill_template(template, cover, items, 'phase24_synthetic', str(out), package_docs=docs)
    status, error = 'RETURNED', ''
except Exception as exc:
    exported, status, error = {}, 'BLOCKED', type(exc).__name__ + ': ' + str(exc)[:300]
(out / 'word_result.json').write_text(json.dumps({'status': status, 'error': error, 'tlf_accepted': accepted, 'input_ids': ['EV-P24-EFF', 'EV-P24-EFF', 'EV-P24-BASE', 'EV-P24-COMP'], 'docx': exported.get('docx'), 'pdf': exported.get('pdf')}, default=str), encoding='utf-8')

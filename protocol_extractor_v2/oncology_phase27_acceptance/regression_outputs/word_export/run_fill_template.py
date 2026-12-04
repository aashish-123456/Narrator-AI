import json, sys, types
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import fitz, csr_builder, csr_export, study_package_gate
out = Path(sys.argv[2]); template = sys.argv[3]; study = sys.argv[4]
drafts = json.loads(Path(sys.argv[5]).read_text(encoding='utf-8'))
lines = [f'Protocol Number: {study}', 'Sponsor: Synthetic Sponsor Unit', 'Investigational Product: SYN-P27 stent', 'Indication: Coronary artery disease']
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
    'study_title': csr_builder.CSRValue('Synthetic Phase 27 Cardiology Study', 'manual'),
    'protocol': csr_builder.CSRValue(study, 'manual'),
    'test_drug': csr_builder.CSRValue('SYN-P27 stent', 'manual'),
    'indication': csr_builder.CSRValue('Coronary artery disease', 'manual'),
    'sponsors': csr_builder.CSRValue('Synthetic Sponsor Unit', 'manual'),
    'clinical_phase': csr_builder.CSRValue('2', 'manual'),
    'study_description': csr_builder.CSRValue('Synthetic Phase 27 cardiology study package.', 'manual'),
})
cover.inclusion = csr_builder.CSRValue(drafts.get('inclusion') or '', 'manual')
objectives = types.SimpleNamespace(markdown=drafts.get('objectives') or '', key='phase27-objectives')
def item(key, name, section, arm, header, value, note):
    return types.SimpleNamespace(key=key, evidence_id=key, name=name, title=name, section=section, markdown='| Arm | ' + header + ' |\n| --- | --- |\n| ' + arm + ' | ' + value + ' |', footnote=note, caption=name)
items = [
    item('EV-P27-EFF', 'Table P27 Efficacy', '11.5', 'SYN', 'Rate', '12.0%', 'p27 exact footnote'),
    item('EV-P27-EFF', 'Table P27 Efficacy', '11.5', 'SYN', 'Rate', '12.0%', 'p27 exact footnote'),
    item('EV-P27-BASE', 'Table P27 Baseline age', '11.2', 'ALPHA', 'Age', '64 years', 'p27 baseline footnote'),
    item('EV-P27-BASE2', 'Table P27 Baseline age alternate', '11.2', 'ALPHA', 'Age', '70 years', 'p27 conflict footnote'),
] if accepted else []
if items and drafts.get('efficacy'):
    items[0].summary = drafts['efficacy']
try:
    exported = csr_export.fill_template(template, cover, items, 'phase27_synthetic', str(out), objectives=objectives, package_docs=docs)
    status, error = 'RETURNED', ''
except Exception as exc:
    exported, status, error = {}, 'BLOCKED', type(exc).__name__ + ': ' + str(exc)[:300]
(out / 'word_result.json').write_text(json.dumps({'status': status, 'error': error, 'docx': exported.get('docx'), 'pdf': exported.get('pdf'), 'placed': exported.get('placed')}), encoding='utf-8')

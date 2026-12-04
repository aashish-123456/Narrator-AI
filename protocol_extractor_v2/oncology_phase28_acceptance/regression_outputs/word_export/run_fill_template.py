import json, sys, types
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import fitz, csr_builder, csr_export
out = Path(sys.argv[2]); template = sys.argv[3]; study = sys.argv[4]
drafts = json.loads(Path(sys.argv[5]).read_text(encoding='utf-8'))
lines = [f'Protocol Number: {study}', 'Sponsor: Synthetic Sponsor Unit', 'Investigational Product: SYN-P28 stent', 'Indication: Coronary artery disease']
document = fitz.open(); page = document.new_page(); y = 72
for line in lines:
    page.insert_text((72, y), line); y += 16
payload = document.tobytes(); document.close()
def doc(kind, name):
    return {'kind': kind, 'name': name, 'result': types.SimpleNamespace(pdf_bytes=payload, pages=[], filename=name)}
docs = [doc('protocol', 'protocol.pdf'), doc('sap', 'sap.pdf'), doc('tlf', 'tlf.pdf')]
cover = csr_builder.CSRTitlePage(cover_date='1 January 2026', fields={
    'study_title': csr_builder.CSRValue('Synthetic Phase 28 Cardiology Study', 'manual'),
    'protocol': csr_builder.CSRValue(study, 'manual'),
    'test_drug': csr_builder.CSRValue('SYN-P28 stent', 'manual'),
    'indication': csr_builder.CSRValue('Coronary artery disease', 'manual'),
    'sponsors': csr_builder.CSRValue('Synthetic Sponsor Unit', 'manual'),
    'clinical_phase': csr_builder.CSRValue('2', 'manual'),
    'study_description': csr_builder.CSRValue('Synthetic Phase 28 cardiology study package.', 'manual'),
})
def item(key, name, section, left, right, note):
    return types.SimpleNamespace(key=key, evidence_id=key, name=name, title=name, section=section, markdown='| Arm | Value |\n| --- | --- |\n| ' + left + ' | ' + right + ' |', footnote=note, caption=name)
items = [
    item('EV-P28-EFF', 'Table P28 Efficacy', '11.5', 'SYN', '6/20 (30.0%)', 'p28 efficacy footnote'),
    item('EV-P28-EFF', 'Table P28 Efficacy', '11.5', 'SYN', '6/20 (30.0%)', 'p28 efficacy footnote'),
    item('EV-P28-BASE', 'Table P28 Baseline age', '11.2', 'ALPHA', '64 years', 'p28 baseline footnote'),
    item('EV-P28-BASE2', 'Table P28 Baseline age alternate', '11.2', 'ALPHA', '70 years', 'p28 conflict footnote'),
    item('EV-P28-EXP', 'Table P28 Extent of exposure', '12.1', 'SYN', 'exposed 20', 'p28 exposure footnote'),
    item('EV-P28-AE', 'Table P28 Adverse events', '12.2', 'SYN', '8/20 (40.0%)', 'p28 ae footnote'),
    item('EV-P28-SAE', 'Table P28 Serious adverse events', '12.3', 'SYN', '2/20 (10.0%)', 'p28 sae footnote'),
    item('EV-P28-DEATH', 'Table P28 Deaths', '12.4', 'SYN', '1/20 (5.0%)', 'p28 death footnote'),
    item('EV-P28-LAB', 'Table P28 Laboratory', '12.5', 'SYN', '13.4 g/dL', 'p28 lab footnote'),
    item('EV-P28-VITAL', 'Table P28 Vital signs', '12.6', 'SYN', '128 mmHg', 'p28 vital footnote'),
]
if drafts.get('efficacy'):
    items[0].summary = drafts['efficacy']
try:
    exported = csr_export.fill_template(template, cover, items, 'phase28_synthetic', str(out), package_docs=docs)
    status, error = 'RETURNED', ''
except Exception as exc:
    exported, status, error = {}, 'BLOCKED', type(exc).__name__ + ': ' + str(exc)[:300]
(out / 'word_result.json').write_text(json.dumps({'status': status, 'error': error, 'docx': exported.get('docx'), 'pdf': exported.get('pdf')}), encoding='utf-8')

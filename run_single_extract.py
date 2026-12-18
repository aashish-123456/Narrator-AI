import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'protocol_extractor_v2'))
from protocol_extractor_v2 import pip_bridge as bridge

path = r"C:\Users\aashish\Downloads\Protocols\coronary artery disease.pdf"
print('Reading', path)
with open(path, 'rb') as f:
    data = f.read()

print('Running extract_pdf (this may take a while)')

def prog(msg, frac):
    print(f'PROGRESS: {msg} ({frac:.2%})')

res = bridge.extract_pdf(data, os.path.basename(path), progress=prog, force=True)
print('Status:', res.status, 'coverage:', res.coverage)
for p in res.pages:
    print(f'Page {p.number}: kind={p.kind} coverage={p.coverage} confidence={p.confidence} regions={len(p.regions)}')
    if p.number == 3:
        for r in p.regions:
            print(' - region:', r.kind, r.status, r.agent, r.bbox, 'confidence', r.confidence)
            if r.text:
                print('   text preview:', r.text[:200].replace('\n',' '))

print('LLM meta:', res.llm)
print('Exports:', [ (e.fmt, e.filename, e.size_bytes) for e in res.exports ])

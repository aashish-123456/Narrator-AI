import json

seg = json.load(open("studies/coronary_mixed/full_audit/segmentation.json", encoding="utf-8"))
for t in seg.get("TLF", []):
    print(f"{t['id']:15s} | {t['category']:25s} | {t['title'][:60]}")

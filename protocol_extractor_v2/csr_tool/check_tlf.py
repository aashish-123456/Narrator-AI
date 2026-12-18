import json
with open('test_output5/segmentation.json', 'r', encoding='utf-8') as f:
    seg = json.load(f)
for tlf in seg.get('TLF', []):
    print(f"  {tlf['id']}: {tlf['title'][:100]} (category: {tlf['category']})")
import json
with open('test_output6/population_plan.json', 'r', encoding='utf-8') as f:
    plan = json.load(f)
for section, data in plan.items():
    if section.startswith('12'):
        print(f"\n=== {section} ===")
        print(f"  Sources: {data.get('sources', [])}")
        print(f"  TLF Categories: {data.get('tlf_categories', [])}")
        print(f"  Missing TLF: {data.get('missing_tlf', [])}")
        print(f"  Gaps: {data.get('gaps', [])}")
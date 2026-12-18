import csv
with open('test_output3/CSR_trace.csv', 'r', encoding='utf-8') as f:
    reader = csv.DictReader(f)
    for row in reader:
        if row['section'].startswith('12'):
            print(f"Section: {row['section']}, Source: {row['source']}, Category: {row['category']}, Status: {row['status']}, Evidence: {row['evidence_ref'][:100] if row['evidence_ref'] else 'N/A'}")
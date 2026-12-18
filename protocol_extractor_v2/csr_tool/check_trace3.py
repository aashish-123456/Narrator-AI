import csv
with open('test_output3/CSR_trace.csv', 'r', encoding='utf-8') as f:
    reader = csv.DictReader(f)
    for row in reader:
        if row['csr_section'].startswith('12'):
            print(f"Section: {row['csr_section']}, Class: {row['content_class']}, Source: {row['source']}, Mode: {row['mode']}, Excerpt: {row['content_excerpt'][:150]}")
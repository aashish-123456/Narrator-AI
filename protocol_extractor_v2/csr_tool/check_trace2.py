import csv
with open('test_output3/CSR_trace.csv', 'r', encoding='utf-8') as f:
    reader = csv.DictReader(f)
    print("Headers:", reader.fieldnames)
    for row in reader:
        print(row)
        break
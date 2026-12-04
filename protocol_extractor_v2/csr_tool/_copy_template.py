"""Save a disposable docx copy of the CSR template. The .doc original is opened read-only."""
from pathlib import Path
import win32com.client

src = r"C:\Users\aashish\Downloads\Clinical_Study_Report_template_Version 2.0.doc"
dst = str(Path(__file__).resolve().parent / "_disposable_template.docx")
word = win32com.client.Dispatch("Word.Application")
word.Visible = False
word.DisplayAlerts = 0
document = word.Documents.Open(src, ReadOnly=True)
document.SaveAs2(dst, FileFormat=12)
document.Close(False)
word.Quit()
print(dst)

# Narrator AI CSR tool: setup

This sets up the CSR tool on a new Windows machine so it builds the same CSR as the original
installation.

## 1. Requirements

| Requirement | Why |
|---|---|
| Windows 10/11 | The Word export drives Microsoft Word through COM (`pywin32`). |
| Microsoft Word (desktop, licensed) | Fills the CSR template and saves the `.docx`. It can't be installed from this repo. |
| Python 3.12 | Runs the app. |
| Tesseract OCR, installed to `C:\Program Files\Tesseract-OCR` | Local OCR fallback for scanned protocol pages, for example the second page of the synopsis Study Design. Download it from the UB-Mannheim Tesseract builds. |
| NVIDIA API key ([build.nvidia.com](https://build.nvidia.com)) | AI text and vision: table and figure summaries, scanned pages, extraction. |

## 2. Install

```bat
git clone https://github.com/aashish-123456/Narrator-AI.git
cd Narrator-AI
py -3.12 -m venv venv
venv\Scripts\pip install -r protocol_extractor_v2\requirements.txt
```

## 3. Settings

1. Copy `.env.example` to `.env` in the repo root folder.
2. Put your own key in `NVIDIA_API_KEY=`.
3. Leave the other values as they are; these are the settings used for the RAPIDe-3 CSR.

Never commit `.env`: it holds your keys and is already listed in `.gitignore`.

The CSR Word template is included at
`protocol_extractor_v2/templates/Clinical_Study_Report_template_03.12.2026.doc` and is picked up
automatically. To use a different template, set `CSR_TEMPLATE=` in `.env`.

## 4. Run

```bat
venv\Scripts\streamlit.exe run protocol_extractor_v2\protocol_extractor.py --server.port 8501
```

Open http://localhost:8501, upload the study documents, run **Build CSR**, then **Export**.

## 5. What to expect

- Content copied from the protocol, SAP and TLF comes out the same as on the original machine:
  synopsis, introduction, sections 9.x, tables, footnotes and bold rows.
- AI-written summaries can differ slightly in wording, because the model does not produce
  identical text every run.
- The first build of a new document runs the full PDF extraction, so it is slower. Later builds
  reuse the saved extraction in `pip-platform/var-v2`, which is local and not in git.
- If NVIDIA image requests are unavailable, figure summaries fall back to text only, and scanned
  synopsis pages use the local Tesseract OCR.
- Only one Word export should run at a time on a machine.

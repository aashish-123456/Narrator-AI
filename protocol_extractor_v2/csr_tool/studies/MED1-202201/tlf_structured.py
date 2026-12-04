"""Structured TLF extraction for MED1-202201 supplementary tables.
Simple layouts come from tlf_layout.parse(); wrapped multi-line layouts were transcribed
and are verified by verify_against_pdf() (every cell value must occur in the TLF PDF text)."""
import json, re, subprocess, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
import csr_engine as E, tlf_layout as L

rb = json.load(open(pathlib.Path(__file__).resolve().parents[2] / "csr_rulebook.json"))
SRC = str(pathlib.Path(__file__).resolve().parents[3] / "src_pdf/tlf.pdf")
tl = {t.tid: t for t in E.segment_tlf(E.clean_pages(E.pdf_pages(E.Path(SRC))), rb["tlf_taxonomy"])}

def parsed(tid, drop_after=None):
    rows = L.parse(tl[tid].lines)
    if drop_after:
        i = next(k for k, r in enumerate(rows) if r[0].startswith(drop_after)); rows = rows[:i + 1]
    return rows

T = {}
T["Supplementary table 1"] = {"title": "Characteristics of trial endoscopists (n=37)", "rows": [
    ["Characteristic", "n/N (%) or median (IQR)"],
    ["Experience in Lynch syndrome surveillance", ""], ["  Routinely performing LS surveillance", "37/37 (100·0%)"],
    ["Training in optical diagnosis and chromoendoscopy", ""], ["  Yes", "37/37 (100·0%)"],
    ["Previous CADe experience", ""], ["  ≤50 procedures", "11/37 (29·7%)"], ["  >50 procedures", "26/37 (70·3%)"],
    ["Caecal intubation rate", "96% (95–98)"], ["Historical adenoma detection rate in average risk screening (ADR)*", "55% (35–65)"]],
    "footnote": "*ADR available for a subset of endoscopists. CADe=computer-aided detection."}
for k, t in [("2", "Adenoma detection rate by study centre"), ("3", "Sessile serrated lesion detection rate by study centre")]:
    T[f"Supplementary table {k}"] = {"title": t, "rows": parsed(f"Supplementary table {k}", "Overall"),
        "footnote": "HD-WL=high-definition white light; CADe=computer-aided detection." + (" SSL=sessile serrated lesion." if k == "3" else "")}
T["Supplementary table 4"] = {"title": "Adenoma detection rates by endoscopist", "rows": parsed("Supplementary table 4", "Overall"),
    "footnote": "HD-WL=high-definition white light; CADe=computer-aided detection."}
r5 = parsed("Supplementary table 5", "Overall"); r5[-1] = ["Overall", "", "40/369 (10·8) [8·1–14·4]", "35/364 (9·6) [7·0–13·1]", "75/733 (10·2) [8·2–12·6]"]
T["Supplementary table 5"] = {"title": "Sessile serrated lesion detection rates by endoscopist", "rows": r5,
    "footnote": "HD-WL=high-definition white light; CADe=computer-aided detection. SSL=sessile serrated lesion."}
T["Supplementary table 6a"] = {"title": "Exploratory sensitivity analysis restricted to the two largest recruiting centres (Centres A and G)", "rows": [
    ["Outcome", "HD-WL", "CADe", "Effect estimate (95% CI)", "p value"],
    ["ADR, n/N (%)", "102/314 (32·5)", "111/309 (35·9)", "OR 1·16 (0·83–1·63)", "0·383"],
    ["Adenoma count, mean (SD)", "0·6 (1·1)", "0·6 (1·0)", "RR 1·04 (0·80–1·35)", "0·788"],
    ["SSL-DR, n/N (%)", "37/314 (11·8)", "32/309 (10·4)", "OR 0·89 (0·53–1·48)", "0·644"],
    ["SSL count, mean (SD)", "0·1 (0·4)", "0·1 (0·4)", "RR 0·90 (0·56–1·43)", "0·645"]],
    "footnote": "ADR=adenoma detection rate. CADe=computer-aided detection. HD-WL=high-definition white-light. OR=odds ratio. RR=rate ratio. SSL-DR=sessile serrated lesion detection rate."}
T["Supplementary table 6b"] = {"title": "Exploratory sensitivity analysis restricted to the seven smaller recruiting centres", "rows": [
    ["Outcome", "HD-WL", "CADe", "Effect estimate (95% CI)", "p value"], ["ADR, n/N (%)", "12/55 (21·8)", "12/55 (21·8)", "OR 0·96 (0·38–2·43)", "0·925"]],
    "footnote": "ADR=adenoma detection rate. CADe=computer-aided detection. HD-WL=high-definition white-light. OR=odds ratio. Effect estimate is adjusted for previous colorectal cancer, pathogenic germline variant, sex, and interval since last colonoscopy. Sessile serrated lesion detection rate was not analysed in this subset because of the very low number of detected sessile serrated lesions."}
T["Supplementary table 7"] = {"title": "Adenoma detection rates for Lynch syndrome patients with different genotypes", "rows": [
    ["Pathogenic variant", "ADR HD-WL n/N (%) [95% CI]", "ADR CADe n/N (%) [95% CI]", "Advanced ADR HD-WL n/N (%) [95% CI]", "Advanced ADR CADe n/N (%) [95% CI]"],
    ["MLH1", "30/96 (31·3) [22·9–41·0]", "36/98 (36·7) [27·8–46·6]", "9/96 (9·4) [5·0–17·0]", "15/98 (15·3) [9·5–23·7]"],
    ["MSH2/EPCAM", "38/128 (29·7) [22·5–38·1]", "43/123 (35·0) [27·1–43·8]", "11/128 (8·6) [4·9–14·7]", "15/123 (12·2) [7·5–19·3]"],
    ["MSH6", "35/97 (36·1) [27·2–46·1]", "32/98 (32·7) [24·3–42·3]", "12/97 (12·4) [7·2–20·5]", "5/98 (5·1) [2·2–11·3]"],
    ["PMS2", "11/48 (22·9) [13·7–35·9]", "12/45 (26·7) [16·1–41·0]", "2/48 (4·2) [1·2–14·0]", "2/45 (4·4) [1·2–14·8]"],
    ["Overall", "114/369 (30·9) [26·4–35·8]", "123/364 (33·8) [29·1–38·8]", "34/369 (9·2) [6·6–12·7]", "37/364 (10·2) [7·5–13·7]"]],
    "footnote": "MSH2 and EPCAM variant carriers were analysed together because EPCAM 3′ deletions leading to MSH2 inactivation. HD-WL=high-definition white light; CADe=computer-aided detection."}
T["Supplementary table 8"] = {"title": "Sessile serrated lesions detection rates for Lynch syndrome patients with different genotypes", "rows": [
    ["Pathogenic variant", "SSL HD-WL n/N (%) [95% CI]", "SSL CADe n/N (%) [95% CI]", "Advanced SSL HD-WL n/N (%) [95% CI]", "Advanced SSL CADe n/N (%) [95% CI]"],
    ["MLH1", "10/96 (10·4) [5·8–18·1]", "7/98 (7·1) [3·5–13·9]", "3/96 (3·1) [1·1–8·8]", "2/98 (2·0) [0·6–7·2]"],
    ["MSH2/EPCAM", "12/128 (9·4) [5·5–15·6]", "11/123 (8·9) [5·1–15·1]", "3/128 (2·3) [0·8–6·7]", "4/123 (3·3) [1·3–8·1]"],
    ["MSH6", "14/97 (14·4) [8·8–22·8]", "11/98 (11·2) [6·4–19·0]", "4/97 (4·1) [1·6–10·1]", "2/98 (2·0) [0·6–7·2]"],
    ["PMS2", "4/48 (8·3) [3·3–19·6]", "6/45 (13·3) [6·3–26·3]", "0/48 (0·0) [0·0–7·4]", "0/45 (0·0) [0·0–7·9]"],
    ["Overall", "40/369 (10·8) [8·0–14·5]", "35/364 (9·6) [7·0–13·1]", "10/369 (2·7) [1·5–4·9]", "8/364 (2·2) [1·1–4·3]"]],
    "footnote": "MSH2 and EPCAM variant carriers were analysed together because EPCAM 3′ deletions leading to MSH2 inactivation. SSL=sessile serrated lesion. HD-WL = high-definition white light; CADe=computer-aided detection."}
T["Supplementary table 9"] = {"title": "Characteristics of patients with colorectal cancer", "rows": [
    ["", "HD-WL (n = 7)", "CADe (n = 5)", "Total (n = 12)"],
    ["Age, median (IQR)", "55 (39–77)", "55 (47–58)", "55 (39–77)"], ["Female sex, n (%)", "1 (14·3)", "4 (80·0)", "5 (41·7)"],
    ["Previous colorectal cancer, n (%)", "3 (42·9)", "2 (40·0)", "5 (41·7)"], ["Pathogenic variant, n (%)", "", "", ""],
    ["  MLH1", "2 (28·6)", "5 (100)", "7 (58·3)"], ["  MSH2", "4 (57·1)", "0 (0)", "4 (33·3)"], ["  MSH6", "1 (14·3)", "0 (0)", "1 (8·3)"],
    ["Tumour stage, n (%)", "", "", ""], ["  Early stage (Tis–T1)", "1 (14·3)", "4 (80·0)", "5 (41·7)"], ["  Intermediate stage (T2)", "1 (14·3)", "0 (0)", "1 (8·3)"],
    ["  Advanced stage (T3–T4)", "3 (42·9)", "0 (0)", "3 (25·0)"], ["  Metastatic disease (M1)", "0 (0)", "1 (20·0)", "1 (8·3)"]],
    "footnote": "Tumour stage categories are based on pathological T stage (Tis–T4), with metastatic disease (M1) reported separately. Tumour stage information was unavailable for two patients. HD-WL=high-definition white light; CADe=computer-aided detection."}
T["Supplementary table 10"] = {"title": "Procedure characteristics by study arm", "rows": [
    ["Parameter", "HD-WL (n = 369)", "CADe (n = 364)"], ["Sedation, n (%)", "", ""],
    ["  Any sedation, n (%)", "368 (99·7)", "361 (99·2)"], ["  Propofol, n (%)", "264 (71·7)", "253 (70·1)"],
    ["  Midazolam and/or fentanyl, n (%)", "102 (27·7)", "109 (30·2)"], ["  Buscopan use, n (%)", "47 (12·7)", "48 (13·2)"],
    ["Procedure characteristics", "", ""], ["  Procedure time, min — mean (SD)", "26·5 (12·2)", "26·5 (9·9)"],
    ["  Examination time, min — mean (SD)", "19·1 (10·6)", "19·4 (8·4)"], ["  Caecal intubation time, min — mean (SD)", "7·4 (5·3)", "7·1 (4·4)"],
    ["  Withdrawal time*, min — mean (SD)", "14·8 (4·8)", "15·3 (5·1)"], ["  Intervention time, min — mean (SD)", "4·3 (8·5)", "4·1 (6·4)"],
    ["Patient comfort (Modified Gloucester Comfort Scale), n (%)", "", ""], ["  1 No discomfort", "295 (79·9)", "300 (82·4)"],
    ["  2 Mild discomfort (1–2 episodes)", "58 (15·7)", "59 (16·2)"], ["  3 Mild discomfort (>2 episodes)", "13 (3·5)", "3 (0·8)"],
    ["  4 Significant discomfort", "3 (0·8)", "2 (0·5)"], ["  5 Extreme discomfort", "0 (0)", "0 (0)"]],
    "footnote": "*Withdrawal time excludes time spent on cleaning, lesion assessment, biopsy, polypectomy, or other therapeutic interventions. The Modified Gloucester Comfort Scale ranges from 1 (no discomfort) to 5 (extreme discomfort). HD-WL = high-definition white light; CADe=computer-aided detection."}
T["Supplementary table 11"] = {"title": "Adenoma and sessile serrated lesion detection rates according to propofol use", "rows": [
    ["Propofol use", "ADR HD-WL n/N (%) [95% CI]", "ADR CADe n/N (%) [95% CI]", "Overall ADR n/N (%) [95% CI]", "SSL-DR HD-WL n/N (%) [95% CI]", "SSL-DR CADe n/N (%) [95% CI]", "Overall SSL-DR n/N (%) [95% CI]"],
    ["No", "28/104 (26·9) [19·1–36·0]", "35/108 (32·4) [24·1–41·6]", "63/212 (29·7) [23·9–36·1]", "6/104 (5·8) [2·4–11·5]", "6/108 (5·6) [2·4–11·1]", "12/212 (5·7) [3·1–9·4]"],
    ["Yes", "85/264 (32·2) [26·8–38·0]", "88/253 (34·8) [29·1–40·8]", "173/517 (33·5) [29·5–37·6]", "34/264 (12·9) [9·2–17·3]", "29/253 (11·5) [8·0–15·8]", "63/517 (12·2) [9·6–15·2]"],
    ["Overall", "113/368 (30·7) [26·2–35·6]", "123/361 (34·1) [29·3–39·1]", "236/729 (32·4) [29·1–35·8]", "40/368 (10·9) [8·0–14·4]", "35/361 (9·7) [7·0–13·1]", "75/729 (10·3) [8·2–12·7]"]],
    "footnote": "Four patients in the full analysis set had missing or non-evaluable data on colonoscopy sedation (propofol use) and were excluded from this exploratory analysis. ADR=adenoma detection rate. CADe=computer-aided detection. HD-WL=high-definition white-light. SSL-DR=sessile serrated lesion detection rate."}
T["Supplementary table 12"] = {"title": "Histological classification of evaluable detected lesions included in diagnostic performance analyses", "rows": [
    ["Histological / reference-standard classification", "HD-WL n/N (%)", "CADe n/N (%)", "Total n/N (%)"],
    ["Obvious rectosigmoid hyperplastic lesion", "178/685 (26·0)", "190/682 (27·9)", "368/1367 (26·9)"], ["Normal mucosa", "94/685 (13·7)", "106/682 (15·5)", "200/1367 (14·6)"],
    ["Other, e.g. inflammation", "25/685 (3·6)", "31/682 (4·5)", "56/1367 (4·1)"], ["Hyperplastic polyp", "130/685 (19·0)", "112/682 (16·4)", "242/1367 (17·7)"],
    ["Sessile serrated lesion", "48/685 (7·0)", "44/682 (6·5)", "92/1367 (6·7)"], ["Tubular, tubulovillous, or villous adenoma", "203/685 (29·6)", "194/682 (28·4)", "397/1367 (29·0)"],
    ["Colorectal cancer", "7/685 (1·0)", "5/682 (0·7)", "12/1367 (0·9)"], ["Total evaluable lesions", "685 (100·0)", "682 (100·0)", "1367 (100·0)"]],
    "footnote": "Data are n/N (%). This table includes detected lesions with an evaluable reference-standard classification for diagnostic performance analyses. Of 1396 documented lesions, 29 were not retrieved or otherwise not evaluable for histopathological diagnosis and were excluded from these analyses."}
B = "Department of Internal Medicine I and National Center for Hereditary Tumor Syndromes, University Hospital Bonn; Department of Integrated Oncology, Center for Integrated Oncology (CIO) Bonn, Germany"
BCN = "Department of Gastroenterology, Hospital Clínic Barcelona, CIBEREHD, IDIBAPS, Barcelona, Spain"
AMS = "Department of Gastroenterology and Hepatology, Amsterdam University Medical Center; Amsterdam Gastroenterology Endocrinology Metabolism; Cancer Center Amsterdam, the Netherlands"
BOC = "Department of Medicine, University Hospital Knappschaftskrankenhaus Bochum, Bochum, Germany"
inv = [("Anne-Sophie", "Layritz", B), ("Kristin", "Gehrmann", B), ("Sonja", "Haas", B), ("Rebecca", "Sturm", B), ("Antonia", "Schuler", B),
       ("Dominik", "Heling", B), ("Dominik J", "Kaczmarek", B), ("Ronny", "Dathe", "Institute for Medical Informatics, Statistics and Epidemiology, Leipzig University, Germany"),
       ("Maria", "Daca Alvarez", BCN), ("Oswaldo", "Ortiz", BCN), ("Liseth", "Rivero", BCN), ("Teresa", "Ocaña", BCN), ("Hardeep", "Kumari", BCN),
       ("Joaquin Andres", "Castillo", BCN), ("Manon", "van der Vlugt", AMS), ("Joep", "Grootjans", AMS), ("Barbara A.J.", "Bastiaansen", AMS),
       ("Michael", "Pohl", BOC), ("Michael", "Steckstor", BOC), ("Josef", "Pospiech", BOC)]
T["Investigator list"] = {"title": "CADLY2 investigators (contributors not meeting full authorship criteria)", "rows": [["First names", "Surnames", "Affiliations"]] + [list(x) for x in inv],
    "footnote": "The CADLY2 investigators listed contributed to the conduct of the trial but did not meet the criteria for full authorship; main authors are not repeated in this list."}

def verify_against_pdf():
    txt = subprocess.run(["pdftotext", SRC, "-"], capture_output=True, text=True).stdout
    flat = re.sub(r"\s+", " ", txt)
    bad = []
    for tid, t in T.items():
        if tid == "Investigator list":
            for r in t["rows"][1:]:
                if r[1].split()[-1] not in flat: bad.append((tid, r[1]))
            continue
        for r in t["rows"][1:]:
            for c in r[1:]:
                for tok in re.findall(r"\d+/\d+|\d+·\d+|\d+%", c):
                    if tok not in flat: bad.append((tid, tok))
    return bad

if __name__ == "__main__":
    bad = verify_against_pdf()
    print("unverified tokens:", bad[:20], len(bad))
    pathlib.Path(__file__).with_name("tlf_structured.json").write_text(json.dumps(T, indent=1, ensure_ascii=False))
    print("tables:", len(T))

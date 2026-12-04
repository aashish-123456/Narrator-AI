# Oncology Phase 3 deterministic CSR — visual review

Artifact reviewed: `ONCOLOGY_PHASE3_DETERMINISTIC.pdf`

Status: **REVIEW_REQUIRED**. This review does not approve the CSR.

## Pages inspected

- Cover: page 1
- Title page: page 3
- Synopsis: page 4
- Abbreviations: page 9
- Efficacy: page 42
- Safety: page 48
- Discussion: page 54
- Section 14: page 55
- Multi-page/wide table continuation: page 58
- Appendices: page 64

Rendered page images from the final run are in `visual_review_final/`.

## Findings

### Critical / blocking

1. The cover still contains `[Study Title]`, `[Study number]`, and `[Dd month yyyy]`.
2. The title page contains only the GCP statement; canonical title, protocol identity, sponsor and other expected fields are absent.
3. The synopsis still contains `[to be entered]` for sponsor, study title, publication and study dates.
4. The package gate reports the TLF document identity as unresolved. The artifact cannot be final until that document is human-confirmed for the canonical study/package hash.
5. No figure was extracted (`figures=0`), so figure/caption placement could not be validated.

### Major / review required

1. Section 4 contains many blank definition cells (for example ACG, AI, CAD, CI). These are visibly unresolved rather than silently expanded, but the list is not final.
2. Section 11.5 now starts with the source table caption and tables; the previous background/reference prose is no longer inserted there. The displayed heading remains the template's fused `EFFICACYRESULTS` text.
3. Section 13 renders only: "The analysed study population is described by the validated disposition and baseline evidence." No efficacy or safety conclusion was added.
4. Section 12 contains planned AE/SAE framework text but no actual safety tables. The deterministic population map reports missing actual evidence rather than inventing findings.
5. Some copied source text contains PDF line-break artifacts such as `pro- cedure` and repeated AE intensity statements.
6. Section 14 table titles are generic (`Table`) because that is the extracted source title. The original values and footnotes are present, but artifact identification requires review.
7. The appendix page is an inventory shell; supporting files are not embedded.
8. Legacy provenance coverage is incomplete: 51 of 792 material paragraphs are `UNVERIFIED` (93.6% supported).
9. The table of contents contains broken Word cross-references (`Error! Bookmark not defined.`) for several subsections.

### Layout

- No inspected page showed clipped table columns or overlapping objects.
- Page 58 preserves four columns, repeats the header, and keeps the displayed footnotes. The wide table continues across pages rather than being clipped at the page-55 boundary.
- Section 14 pages preserve table rows, confidence-interval columns and displayed footnotes.
- No blank text-layer pages were detected.
- No detached figure caption could be assessed because the package yielded no figures.

## Outcome

The deterministic run is not valid enough to justify a GPT-OSS comparison run. GPT-OSS was therefore not enabled.

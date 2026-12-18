# Incremental build report

`IncrementalBuildPlanner` (foundation) produces a **preview** task list only. The production Composer still runs full Step 1 unless the user chooses fast-draft mode.

## Example preview (synthetic)

When only TLF PDF changes:

| Task | Stage | State |
|------|-------|-------|
| sec_protocol | csr_protocol_sections | REUSED_FROM_CACHE |
| extract_tlf | pdf_extraction | SCHEDULED |
| tlf_sum | tlf_summaries | SCHEDULED |
| word | csr_word_export | SCHEDULED |

Integration with UI "execution preview" is a **next** milestone (37.3).
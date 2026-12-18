import re
from csr_exc import swallow

with open('csr_builder.py', 'r', encoding='utf-8') as f:
    cb = f.read()

# 1. Update _DQ_ORPHAN_NUM if not already updated
old_orphan = '_DQ_ORPHAN_NUM = re.compile(r"^\\s*\\d+(?:\\.\\d+)+\\.?\\s*$")          # a lone "16.4"'
new_orphan = '_DQ_ORPHAN_NUM = re.compile(r"^\\s*(?:\\d+\\.|\\d+(?:\\.\\d+)+\\.?)\\s*$")  # a lone "4." or "16.4"'
if old_orphan in cb:
    cb = cb.replace(old_orphan, new_orphan)
    print("Updated _DQ_ORPHAN_NUM")

# 2. In _extract_study_design, do not strip heading numbers
old_des1 = """        win, _rn, _rt = _intro_capture(lines, i, running)
        if len(win.strip()) > len(s) + 30:
            body = _strip_heading_numbers(
                _drop_leading_heading(_intro_reflow(_join_orphan_bullets(win))))
            return CSRValue(_strip_soe_from_design(body), SRC_PROTOCOL)"""

new_des1 = """        win, _rn, _rt = _intro_capture(lines, i, running)
        if len(win.strip()) > len(s) + 30:
            body = _drop_leading_heading(_intro_reflow(_join_orphan_bullets(win)))
            return CSRValue(_strip_soe_from_design(body), SRC_PROTOCOL)"""

if old_des1 in cb:
    cb = cb.replace(old_des1, new_des1)
    print("Updated old_des1")

old_des2 = """    if win.strip():
        return CSRValue(_strip_soe_from_design(_strip_heading_numbers(
            _drop_leading_heading(_intro_reflow(_join_orphan_bullets(win))))), SRC_PROTOCOL)"""

new_des2 = """    if win.strip():
        return CSRValue(_strip_soe_from_design(
            _drop_leading_heading(_intro_reflow(_join_orphan_bullets(win)))), SRC_PROTOCOL)"""

if old_des2 in cb:
    cb = cb.replace(old_des2, new_des2)
    print("Updated old_des2")

# 3. Update _protocol_design_discussion
start_marker = "def _protocol_design_discussion(result, cap: int = 12000) -> str:"
end_marker = "def _protocol_design_rationale(result) -> str:"

idx_start = cb.find(start_marker)
idx_end = cb.find(end_marker)
assert idx_start != -1 and idx_end != -1, "Markers not found for _protocol_design_discussion"

new_pdd_func = """def _protocol_design_discussion(result, cap: int = 12000) -> str:
    \"\"\"Lift structured study-design discussion (Section 6.2 Rationale for Study Design and Control Group)
    from the protocol for CSR §9.2 with proper sideheadings and paragraphs. Study-agnostic; returns '' when not found.\"\"\"
    try:
        if _has_text_layer(result):
            lines = _dq_prejoin(_dq_body_lines(result))
            target_pat = re.compile(
                r"^\\s*(?:\\d+(?:\\.\\d+)*\\.?\\s+)?(?:rationale\\s+for\\s+(?:the\\s+)?study\\s+design|"
                r"discussion\\s+of\\s+study\\s+design|study\\s+design\\s+rationale)\\b", re.I)
            found_i = -1
            for i, l in enumerate(lines):
                if _DQ_TOC.search(l) or len(l) > 90:
                    continue
                if target_pat.search(l):
                    found_i = i
                    break
            if found_i >= 0:
                root_num = _dq_heading_num(lines[found_i])
                captured = [lines[found_i]]
                for j in range(found_i + 1, min(found_i + 250, len(lines))):
                    ln = lines[j].strip()
                    is_head = (
                        (bool(re.match(r"^\\d+(?:\\.\\d+)+\\.?\\s+[A-Z]", ln)) or
                         (bool(re.match(r"^\\d+\\.?\\s+[A-Z]", ln)) and len(ln) < 80 and ln[-1:] not in ".,;:"))
                        and len(ln) < 90
                    )
                    if is_head:
                        num = _dq_heading_num(ln)
                        if num and num != root_num and not num.startswith(root_num + "."):
                            break
                    captured.append(lines[j])
                body = _intro_reflow("\\n".join(captured))
                if len(body) >= 150:
                    return body[:cap]
    except Exception as _csr_exc:
        swallow(_csr_exc, "patch_csr_all")

    try:
        import fitz
        raw = getattr(result, "pdf_bytes", None)
        if not raw:
            return ""
        doc = fitz.open(stream=raw, filetype="pdf")
        text = "\\n".join(doc[i].get_text("text") or "" for i in range(doc.page_count))
        doc.close()
        m = re.search(r"(?im)^\\s*(?:\\d+(?:\\.\\d+)*\\.?\\s+)?(?:rationale\\s+for\\s+(?:the\\s+)?study\\s+design|discussion\\s+of\\s+study\\s+design)\\b", text)
        if m:
            rest = text[m.start():]
            nxt = re.search(r"\\n\\s*(?:\\d+\\.\\d+\\s+Appropriateness|\\d+\\.\\s+STUDY\\s+POPULATION|7\\.\\s+)", rest, re.I)
            body = rest[:nxt.start()] if nxt else rest[:cap]
            body = _intro_reflow(body)
            if len(body) >= 150:
                return body[:cap]
    except Exception as _csr_exc:
        swallow(_csr_exc, "patch_csr_all")
    return ""


"""

cb = cb[:idx_start] + new_pdd_func + cb[idx_end:]
with open('csr_builder.py', 'w', encoding='utf-8') as f:
    f.write(cb)
print("Successfully patched _protocol_design_discussion in csr_builder.py")

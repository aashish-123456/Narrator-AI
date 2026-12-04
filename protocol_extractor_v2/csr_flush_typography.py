"""Shared flush-left paragraph styles for Word HTML import.

Table title, summary, grid, footnotes, section headings, nested headings, and body
paragraphs share one left edge (margin-left:0; text-align:left).
"""
from __future__ import annotations

_FLUSH = "margin-left:0;margin-right:0;padding-left:0;text-align:left;"
_STACK_OPEN = (
    "<div style='margin:0;padding:0;text-align:left;width:100%;"
    "mso-element:para-border-div;mso-margin-left-alt:0;mso-padding-alt:0in 0in 0in 0in;'>"
)
_STACK_CLOSE = "</div>"


def stack_p(extra: str = "") -> str:
    return _FLUSH + extra


def wrap_flush_stack(inner: str) -> str:
    return _STACK_OPEN + inner + _STACK_CLOSE


# Narrative
P_BODY = stack_p("margin-top:0;margin-bottom:6pt;line-height:115%;")
P_BODY_TIGHT = stack_p("margin-top:0;margin-bottom:4pt;line-height:115%;")
P_HEAD = stack_p("margin-top:8pt;margin-bottom:3pt;font-weight:bold;")
P_HEAD_SEC = stack_p("margin-top:10pt;margin-bottom:4pt;font-weight:bold;font-size:11pt;")
P_HEAD_NESTED = stack_p("margin-top:8pt;margin-bottom:3pt;font-weight:bold;font-size:10.5pt;")
P_CAPTION = stack_p("margin-top:2pt;margin-bottom:8pt;font-size:9pt;")
P_CODE = stack_p("margin-top:0;margin-bottom:6pt;font-family:Consolas,monospace;font-size:9.5pt;")

# Tables / figures (TLF v4.1 stack)
P_TABLE_TITLE = stack_p("margin-top:12pt;margin-bottom:3pt;font-weight:bold;")
P_TABLE_SUMMARY = stack_p("margin-top:0;margin-bottom:6pt;line-height:115%;")
P_TABLE_FN_LABEL = stack_p("margin-top:6pt;margin-bottom:2pt;font-size:9pt;")
P_TABLE_FN = stack_p("margin-top:0;margin-bottom:4pt;font-size:9pt;")
P_HOME_TAG = stack_p("margin-top:8pt;margin-bottom:2pt;font-size:9pt;color:#444;")
P_FIG_TITLE = stack_p("margin-top:12pt;margin-bottom:3pt;font-weight:bold;")
P_FIG_DESC = stack_p("margin-top:0;margin-bottom:6pt;line-height:115%;")
P_FIG_CAP = stack_p("margin-top:2pt;margin-bottom:6pt;font-size:9pt;")
P_FIG_FN = stack_p("margin-top:0;margin-bottom:8pt;font-size:9pt;")
P_MEDIA = stack_p("margin-top:4pt;margin-bottom:4pt;")

# Lists: bullets inline at flush margin (no hanging list indent in Word)
P_BULLET = stack_p("margin-top:0;margin-bottom:3pt;")
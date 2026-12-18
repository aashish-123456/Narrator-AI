"""Design system for the Protocol Intelligence Platform screen.

One stylesheet, injected once. The alternative -- inline `style=` on every
element -- is how a UI ends up with six slightly different greys and four
button heights, and it makes a later restyle a search-and-replace across files.

Everything here is scoped to the PDF Analysis tool. The other tools in this app
are plain forms and look correct with Streamlit's defaults; overriding globally
would be a regression for them.

Tokens
------
Neutrals are a single cool-grey ramp so borders, panels and text all agree.
Indigo is the one accent, used only for interactive affordances and the "this
was reconstructed by a model" signal. Semantic colour (green/amber/red) is
reserved exclusively for extraction status, so it never competes with branding
for the reader's attention -- when everything is coloured, nothing is.
"""
from __future__ import annotations

import streamlit as st

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

/* ============================================================ tokens */
:root{
  --pip-bg:#ffffff;
  --pip-soft:#f8fafc;
  --pip-soft2:#eef1f5;
  --pip-line:#e6e9ee;
  --pip-line2:#cdd3dc;
  --pip-txt:#0b1220;
  --pip-txt2:#48505e;
  --pip-muted:#8b95a5;
  --pip-accent:#4f46e5;
  --pip-accent2:#6366f1;
  --pip-accent-soft:#eef0fe;
  --pip-ok:#15a34a;
  --pip-warn:#c98a04;
  --pip-bad:#dc2626;
  --pip-r:10px;
  --pip-shadow:0 1px 2px rgba(16,24,40,.05);
  --pip-shadow-lg:0 6px 22px rgba(16,24,40,.09);
  --pip-ink:#0b1220;
  --pip-font:'Inter',-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;
}

/* Enterprise console reads as one typeface. Applied to text elements only --
   NOT with a blanket [data-testid] !important, which forces this font onto
   Streamlit's Material-icon spans and makes the icon glyph render as its literal
   ligature text (that "upload upload" overlap on the Browse button). */
.stApp, .stApp p, .stApp span, .stApp label, .stApp li, .stApp a,
.stApp h1, .stApp h2, .stApp h3, .stApp h4,
.stApp button, .stApp input, .stApp select, .stApp textarea,
.stMarkdown, .stSelectbox{
  font-family:var(--pip-font);
}
/* ...and explicitly hand the icon spans back their icon font, so ligatures
   resolve to glyphs. !important wins over the rule above. */
[data-testid="stIconMaterial"], span[data-testid="stIconMaterial"][translate="no"],
.material-icons, .material-icons-outlined,
.material-symbols-outlined, .material-symbols-rounded,
[class*="material-symbols"], [class*="material-icons"]{
  font-family:'Material Symbols Rounded','Material Symbols Outlined','Material Icons'!important;
  /* icon ligatures must not be word-broken or the glyph splits into letters */
  font-feature-settings:'liga'!important;letter-spacing:normal!important;
}

/* Tinted canvas: white content cards gain depth sitting on a soft cool-grey
   field with faint brand-tinted light sources, rather than floating on flat
   white. Subtle on purpose -- an enterprise console, not a marketing page. */
.stApp{
  background:
    radial-gradient(900px 460px at 8% -6%,  rgba(99,102,241,.07), transparent 62%),
    radial-gradient(1000px 520px at 100% 0%, rgba(56,189,248,.05), transparent 60%),
    linear-gradient(180deg,#f4f6fb 0%, #eef1f7 100%);
  background-attachment:fixed;
}
[data-testid="stAppViewContainer"]{background:transparent;}

/* ====================================================== app chrome */
/* Sidebar stays light: the chatbot host puts a working selectbox here, and a
   dark rail would render its text unreadable. The enterprise feel comes from the
   topbar and the workspace, not from recolouring a control that has to work. */
section[data-testid="stSidebar"]{width:224px!important;min-width:224px!important;
  background:var(--pip-soft)!important;border-right:1px solid var(--pip-line);}
section[data-testid="stSidebar"] > div{width:224px!important;min-width:224px!important;}
section[data-testid="stSidebar"] .stSelectbox label{font-size:11.5px;color:var(--pip-txt2);}

/* Content keeps a comfortable console gutter; the topbar breaks out of it to
   span edge-to-edge via a matching negative margin. This is robust because
   native Streamlit widgets stay inside the padded container -- only the topbar
   opts out. */
.block-container{padding:0 26px 10px 26px!important;max-width:100%!important;}
header[data-testid="stHeader"]{height:0;background:transparent;}
#MainMenu, footer{visibility:hidden;}

/* ==================================================== enterprise topbar */
.pip-top{
  display:flex;align-items:center;gap:14px;height:56px;padding:0 22px;
  margin:0 -26px 16px -26px;              /* cancels .block-container gutter */
  background:var(--pip-ink);color:#fff;position:relative;
  box-shadow:0 1px 0 #1b2333, 0 4px 16px rgba(11,18,32,.14);
}
.pip-brand{display:flex;align-items:center;gap:11px;}
.pip-logo{
  width:30px;height:30px;border-radius:8px;display:grid;place-items:center;
  background:linear-gradient(135deg,#6366f1,#4f46e5);color:#fff;font-weight:800;
  font-size:15px;box-shadow:0 2px 8px rgba(79,70,229,.45);letter-spacing:-.03em;
}
.pip-brand .nm{font-size:14.5px;font-weight:680;letter-spacing:-.01em;color:#fff;line-height:1.1;}
.pip-brand .tag{font-size:10.5px;color:#8891a5;margin-top:1px;letter-spacing:.02em;}
.pip-top .divider{width:1px;height:26px;background:#232c3e;}
.pip-crumb{font-size:12.5px;color:#aab2c2;}
.pip-crumb b{color:#fff;font-weight:600;}
.pip-top .spacer{flex:1;}
.pip-pill{
  display:inline-flex;align-items:center;gap:7px;font-size:11.5px;color:#c7ccd6;
  background:#161e2e;border:1px solid #232c3e;border-radius:20px;padding:5px 12px;white-space:nowrap;
}
.pip-pill .dot{width:7px;height:7px;border-radius:50%;background:var(--pip-ok);
               box-shadow:0 0 0 3px rgba(21,163,74,.22);}
.pip-pill .dot.off{background:#8b95a5;box-shadow:0 0 0 3px rgba(139,149,165,.18);}
.pip-pill b{color:#fff;font-weight:600;}
.pip-plan{
  font-size:10.5px;font-weight:700;letter-spacing:.06em;color:#c7b3ff;
  background:#241b4d;border:1px solid #362a6b;border-radius:6px;padding:4px 9px;text-transform:uppercase;
}

/* ====================================================== drop zone */
[data-testid="stFileUploaderDropzone"]{
  background:var(--pip-soft);border:1.6px dashed var(--pip-line2);
  border-radius:12px;padding:20px 22px;transition:border-color .15s,background .15s;
}
[data-testid="stFileUploaderDropzone"]:hover{
  border-color:var(--pip-accent);background:var(--pip-accent-soft);
}
[data-testid="stFileUploaderDropzone"] button{
  border-radius:8px!important;border:1px solid var(--pip-line2)!important;
  font-weight:560!important;
}
/* Keep Streamlit's own dropzone caption text -- overriding it with ::before
   collides with the Browse button label. Just style the container. */

/* ====================================================== result head */
.pip-head{
  display:flex;align-items:center;gap:22px;padding:18px 20px;margin:2px 0 14px;
  background:linear-gradient(180deg,#ffffff,#fafbfe);
  border:1px solid var(--pip-line);border-radius:14px;box-shadow:var(--pip-shadow-lg);
}
.pip-ring{width:92px;height:92px;flex:0 0 92px;border-radius:50%;display:grid;place-items:center;}
.pip-ring .in{
  width:72px;height:72px;border-radius:50%;background:var(--pip-bg);
  display:flex;flex-direction:column;align-items:center;justify-content:center;
}
.pip-ring .num{font-size:19px;font-weight:700;line-height:1;font-variant-numeric:tabular-nums;}
.pip-ring .cap{font-size:8.5px;color:var(--pip-muted);letter-spacing:.1em;
               text-transform:uppercase;margin-top:3px;}
.pip-meta{flex:1;min-width:0;}
.pip-meta .name{
  font-size:14.5px;font-weight:640;color:var(--pip-txt);margin-bottom:4px;
  overflow:hidden;text-overflow:ellipsis;white-space:nowrap;
}
.pip-chips{display:flex;gap:5px;flex-wrap:wrap;}
.pip-chip{
  font-size:11px;color:var(--pip-txt2);background:var(--pip-soft);
  border:1px solid var(--pip-line);border-radius:16px;padding:3px 10px;white-space:nowrap;
}
.pip-chip b{color:var(--pip-txt);font-weight:640;}
.pip-chip.k{background:var(--pip-accent-soft);border-color:#ddddf5;color:var(--pip-accent);}
.pip-tiles{display:flex;gap:8px;flex-wrap:wrap;}
.pip-tile{
  background:var(--pip-soft);border:1px solid var(--pip-line);border-radius:9px;
  padding:9px 14px;min-width:84px;text-align:center;
}
.pip-tile .l{font-size:9px;color:var(--pip-muted);letter-spacing:.07em;text-transform:uppercase;}
.pip-tile .v{font-size:17px;font-weight:660;margin-top:2px;color:var(--pip-txt);
             font-variant-numeric:tabular-nums;}
.pip-tile.alert .v{color:var(--pip-warn);}

/* ========================================================= stages */
.pip-strip{display:flex;gap:5px;flex-wrap:wrap;margin:6px 0 2px;}
.pip-stage{
  font-size:10.5px;padding:5px 11px;border-radius:16px;border:1px solid var(--pip-line);
  color:var(--pip-muted);background:var(--pip-soft);white-space:nowrap;
}
.pip-stage.ok{color:var(--pip-ok);border-color:#bbf7d0;background:#f0fdf4;}
.pip-stage.on{color:var(--pip-accent);border-color:var(--pip-accent);
              background:var(--pip-accent-soft);font-weight:640;}

/* =========================================================== tabs */
.stTabs [data-baseweb="tab-list"]{
  gap:3px;border-bottom:1px solid var(--pip-line);padding-bottom:0;
}
.stTabs [data-baseweb="tab"]{
  height:38px;padding:0 15px;border-radius:8px 8px 0 0;background:transparent;
  font-size:13px;font-weight:520;color:var(--pip-txt2);
}
.stTabs [data-baseweb="tab"]:hover{background:var(--pip-soft);color:var(--pip-txt);}
.stTabs [aria-selected="true"]{
  background:var(--pip-soft)!important;color:var(--pip-txt)!important;font-weight:640!important;
}
.stTabs [data-baseweb="tab-highlight"]{background:var(--pip-accent);height:2px;}
.stTabs [data-baseweb="tab-panel"]{padding-top:14px;}

/* ======================================================= sections */
.pip-sec{
  font-size:11px;font-weight:660;color:var(--pip-muted);text-transform:uppercase;
  letter-spacing:.07em;margin:2px 0 9px;
}
.pip-card{
  background:var(--pip-bg);border:1px solid var(--pip-line);border-radius:11px;
  padding:14px 16px;margin-bottom:11px;box-shadow:var(--pip-shadow);
}
.pip-card .t{font-size:12.5px;font-weight:620;color:var(--pip-txt);margin-bottom:3px;}
.pip-card .s{font-size:11px;color:var(--pip-muted);font-family:ui-monospace,Menlo,monospace;}
.pip-card .b{font-size:13px;line-height:1.6;color:var(--pip-txt2);margin-top:8px;}

/* Provenance line: monospace so bbox digits align and read as data. */
.pip-prov{
  font-size:10.5px;color:var(--pip-muted);font-family:ui-monospace,SFMono-Regular,Menlo,monospace;
  line-height:1.6;
}
.pip-prov b{color:var(--pip-txt2);font-weight:600;}
.pip-vis{color:var(--pip-accent);font-weight:600;}

/* ==================================================== expanders */
[data-testid="stExpander"]{
  border:1px solid var(--pip-line)!important;border-radius:11px!important;
  box-shadow:var(--pip-shadow);margin-bottom:10px;background:var(--pip-bg);
}
[data-testid="stExpander"] summary{
  font-size:12.5px!important;font-weight:600!important;color:var(--pip-txt)!important;
  padding:11px 14px!important;
}
[data-testid="stExpander"] summary:hover{color:var(--pip-accent)!important;}

/* ====================================================== buttons */
.stDownloadButton button, .stButton button{
  border-radius:8px!important;border:1px solid var(--pip-line2)!important;
  font-size:12px!important;font-weight:560!important;padding:7px 12px!important;
  color:var(--pip-txt)!important;background:var(--pip-bg)!important;
  transition:border-color .12s, background .12s;
}
.stDownloadButton button:hover, .stButton button:hover{
  border-color:var(--pip-accent)!important;color:var(--pip-accent)!important;
  background:var(--pip-accent-soft)!important;
}
.stButton button[kind="primary"]{
  background:var(--pip-accent)!important;border-color:var(--pip-accent)!important;
  color:#fff!important;font-weight:620!important;
}
.stButton button[kind="primary"]:hover{
  background:#4338ca!important;border-color:#4338ca!important;color:#fff!important;
}

/* ======================================================= progress */
.stProgress > div > div > div > div{background:var(--pip-accent);}
.stProgress > div > div > div{background:var(--pip-soft2);}

/* ========================================================= misc */
[data-testid="stDataFrame"]{border:1px solid var(--pip-line);border-radius:10px;overflow:hidden;}
.pip-empty{
  text-align:center;padding:34px 20px;color:var(--pip-muted);font-size:13px;
  background:var(--pip-soft);border:1px dashed var(--pip-line2);border-radius:11px;
}

/* ==================================================== hero / landing */
.pip-hero{
  margin-top:12px;padding:30px 32px;border:1px solid var(--pip-line);border-radius:16px;
  background:
    radial-gradient(1200px 240px at 15% -40%, rgba(99,102,241,.09), transparent 60%),
    linear-gradient(180deg,#ffffff,#fbfcff);
  box-shadow:var(--pip-shadow-lg);
}
.pip-hero-h{font-size:22px;font-weight:720;letter-spacing:-.015em;color:var(--pip-txt);}
.pip-hero-s{font-size:13.5px;line-height:1.65;color:var(--pip-txt2);max-width:760px;margin-top:7px;}
.pip-feats{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin-top:22px;}
.pip-feat{
  display:flex;gap:13px;padding:15px 16px;border:1px solid var(--pip-line);border-radius:12px;
  background:var(--pip-bg);transition:border-color .14s, box-shadow .14s, transform .14s;
}
.pip-feat:hover{border-color:#d3d6ff;box-shadow:var(--pip-shadow-lg);transform:translateY(-1px);}
.pip-feat .ic{
  width:38px;height:38px;flex:0 0 38px;border-radius:10px;display:grid;place-items:center;
  font-size:18px;color:var(--pip-accent);background:var(--pip-accent-soft);border:1px solid #e0e2fb;
}
.pip-feat .ft{font-size:13.5px;font-weight:640;color:var(--pip-txt);margin-bottom:3px;}
.pip-feat .fd{font-size:12px;line-height:1.55;color:var(--pip-txt2);}
@media (max-width:900px){ .pip-feats{grid-template-columns:1fr;} }
.pip-note{
  font-size:12px;color:var(--pip-txt2);background:var(--pip-soft);
  border-left:3px solid var(--pip-accent);border-radius:0 8px 8px 0;padding:9px 13px;
  margin:8px 0;line-height:1.55;
}
hr{margin:14px 0!important;border-color:var(--pip-line)!important;}
</style>
"""


def inject() -> None:
    """Install the stylesheet. Idempotent per rerun; Streamlit dedupes identical markdown."""
    st.markdown(CSS, unsafe_allow_html=True)


def ring(pct: float, size: int = 92) -> str:
    """A coverage ring. Colour is the verdict, so it is never decorative."""
    colour = "#16a34a" if pct >= 99.99 else ("#ca8a04" if pct >= 90 else "#dc2626")
    return (
        f'<div class="pip-ring" style="width:{size}px;height:{size}px;flex:0 0 {size}px;'
        f"background:conic-gradient({colour} {pct * 3.6:.1f}deg, #eef0f4 0deg)\">"
        f'<div class="in"><div class="num" style="color:{colour}">{pct:.1f}%</div>'
        f'<div class="cap">coverage</div></div></div>'
    )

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
  /* Slate-based neutrals with a faint cool bias, the way Linear/Vercel read.
     One indigo accent; semantic colours reserved for status only. */
  --pip-bg:#ffffff;
  --pip-soft:#f8fafc;
  --pip-soft2:#f1f4f9;
  --pip-line:#eaecf1;
  --pip-line2:#d8dce4;
  --pip-txt:#0f172a;
  --pip-txt2:#475569;
  --pip-muted:#94a3b8;
  --pip-accent:#5b5ef0;
  --pip-accent2:#7c5cf0;
  --pip-accent-soft:#eef0ff;
  --pip-canvas:#f6f7f9;
  --pip-ok:#16a34a;
  --pip-warn:#d18e00;
  --pip-bad:#dc2626;
  --pip-r:12px;
  /* Two-layer soft shadows -- the tell of a considered SaaS surface. */
  --pip-shadow:0 1px 2px rgba(15,23,42,.04), 0 1px 3px rgba(15,23,42,.05);
  --pip-shadow-lg:0 10px 30px rgba(15,23,42,.08), 0 2px 6px rgba(15,23,42,.05);
  --pip-ink:#0f172a;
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
/* Soft tinted canvas so the white cards read as raised panels. */
.stApp{background:var(--pip-canvas);}
[data-testid="stAppViewContainer"] > .main{background:var(--pip-canvas);}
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
  /* Calm, near-white field with two faint brand light sources at the top corners
     -- enough to give white cards depth without the page reading as "busy". Kept
     clean and professional to match the LlamaParse-style rail. */
  background:
    radial-gradient(1000px 480px at -6% -10%, rgba(99,102,241,.07), transparent 56%),
    radial-gradient(900px 500px at 106% -8%,  rgba(56,189,248,.05), transparent 56%),
    linear-gradient(180deg,#f6f8fc 0%, #f3f5fa 100%);
  background-attachment:fixed;
}
[data-testid="stAppViewContainer"]{background:transparent;}

/* Hide Streamlit's toolbar/deploy button (the faint "Deploy" behind the badge). */
[data-testid="stToolbar"], [data-testid="stDecoration"], .stDeployButton,
[data-testid="stStatusWidget"]{display:none!important;}

/* ====================================================== app chrome */
/* ============================= light nav rail (LlamaParse-style, custom HTML) */
/* White rail, dark text, simple line icons, a soft-lavender active pill, and the
   Extraction Studio group as a collapsible <details>. Navigation is real
   <a href="?nav="> links; the collapse is pure CSS (no reload). */
/* The rail is ALWAYS visible. Collapsing it proved unreliable (it could get stuck
   shut, especially in Edge where Streamlit remembers the collapsed state), so we
   force it open regardless of that state and remove the collapse/expand buttons. */
section[data-testid="stSidebar"]{
  width:298px!important;min-width:298px!important;
  background:#ffffff!important;border-right:1px solid #ececf0;
  transform:none!important;visibility:visible!important;opacity:1!important;
  margin-left:0!important;left:0!important;transition:none!important;
}
section[data-testid="stSidebar"][aria-expanded="false"],
[data-testid="stSidebarCollapsed"]{
  transform:none!important;margin-left:0!important;visibility:visible!important;
  width:298px!important;min-width:298px!important;}
[data-testid="stSidebarCollapseButton"],
[data-testid="stExpandSidebarButton"]{display:none!important;}
section[data-testid="stSidebar"] > div{width:298px!important;min-width:298px!important;padding:0!important;}
section[data-testid="stSidebar"] [data-testid="stVerticalBlock"]{gap:0;}
section[data-testid="stSidebar"] .block-container,
section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"]{padding:0!important;}

.block-container{padding:0 26px 14px 26px!important;max-width:100%!important;}
/* Header stays but must never clip or hide the collapsed-sidebar re-open button. */
header[data-testid="stHeader"]{height:0!important;background:transparent!important;
  overflow:visible!important;z-index:999990!important;}
header[data-testid="stHeader"] [data-testid="stToolbar"],
#MainMenu, footer, [data-testid="stDecoration"],
.stDeployButton, [data-testid="stStatusWidget"]{display:none!important;visibility:hidden;}

/* Streamlit 1.56: when the sidebar is collapsed, this is the ONLY way back in.
   Our zeroed header + full-width topbar were covering it, so pin it top-left,
   fully visible and above everything, styled as a clear white button. */
[data-testid="stExpandSidebarButton"]{
  display:inline-flex!important;visibility:visible!important;opacity:1!important;
  position:fixed!important;top:10px!important;left:12px!important;z-index:999999!important;
  pointer-events:auto!important;}
[data-testid="stExpandSidebarButton"] button,
[data-testid="stExpandSidebarButton"] > button{
  background:#ffffff!important;border:1px solid #d7dbe6!important;border-radius:9px!important;
  color:#4f46e5!important;box-shadow:0 3px 12px rgba(16,24,40,.16)!important;
  width:36px!important;height:36px!important;display:inline-flex!important;
  align-items:center!important;justify-content:center!important;visibility:visible!important;
  opacity:1!important;}
[data-testid="stExpandSidebarButton"] svg{color:#4f46e5!important;fill:#4f46e5!important;}
/* the topbar must sit below the re-open button */
.pip-top{z-index:1;}

/* ---- brand ---- */
.pip-brandbox{padding:20px 18px 14px;display:flex;align-items:center;gap:12px;}
.pip-logo2{width:42px;height:42px;border-radius:12px;display:grid;place-items:center;color:#fff;
  background:linear-gradient(140deg,#7c5cf0,#4f46e5);box-shadow:0 6px 16px rgba(99,102,241,.26);}
.pip-logo2 svg{width:21px;height:21px;}
.pip-brandtxt .nm{font-size:18.5px;font-weight:750;color:#17172b;letter-spacing:-.02em;line-height:1.05;}
.pip-brandtxt .sub{font-size:12px;color:#9aa0ac;margin-top:3px;}
/* Full-width brand logo image (replaces the mark + wordmark when assets/narrator_logo.* exists). */
.pip-brandlogo{padding:16px 16px 12px;}
.pip-brandlogo img{display:block;width:100%;height:auto;}

/* ---- section label ---- */
.pip-navlabel{font-size:11px;font-weight:700;letter-spacing:.12em;text-transform:uppercase;
  color:#a3a8b4;padding:14px 20px 8px;}

/* ---- nav rows ---- */
.pip-nav{padding:0 12px;display:flex;flex-direction:column;gap:2px;}
.pip-nav a{display:flex;align-items:center;gap:12px;text-decoration:none;
  padding:9px 12px;border-radius:10px;color:#3f4453;font-size:14.5px;font-weight:520;
  transition:background .12s,color .12s;}
.pip-nav a:hover{background:#f4f4f8;color:#1a1a2e;}
.pip-nav a .ic{width:22px;height:22px;flex:0 0 22px;display:grid;place-items:center;color:#6b7280;}
.pip-nav a .ic svg{width:19px;height:19px;}
.pip-nav a .tx{flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.pip-nav a.on{background:#eef0fe;color:#4f46e5;font-weight:640;}
.pip-nav a.on .ic{color:#4f46e5;}

/* ---- collapsible Extraction Studio group ---- */
details.pip-group{margin:0;}
details.pip-group > summary{display:flex;align-items:center;list-style:none;cursor:pointer;
  border-radius:10px;padding-right:10px;transition:background .12s;}
details.pip-group > summary::-webkit-details-marker{display:none;}
details.pip-group > summary::marker{content:"";}
details.pip-group > summary:hover{background:#f4f4f8;}
details.pip-group > summary .grouplink{flex:1;min-width:0;display:flex;align-items:center;gap:12px;
  text-decoration:none;padding:9px 12px;color:#3f4453;font-size:14.5px;font-weight:520;}
details.pip-group > summary .grouplink .ic{width:22px;height:22px;flex:0 0 22px;display:grid;
  place-items:center;color:#6b7280;}
details.pip-group > summary .grouplink .ic svg{width:19px;height:19px;}
details.pip-group > summary .grouplink .tx{flex:1;min-width:0;white-space:nowrap;overflow:hidden;
  text-overflow:ellipsis;}
details.pip-group > summary .grouplink.on{color:#4f46e5;font-weight:640;}
details.pip-group > summary .grouplink.on .ic{color:#4f46e5;}
details.pip-group > summary:has(.grouplink.on){background:#eef0fe;}
.pip-chev2{width:15px;height:15px;flex:0 0 15px;color:#a3a8b4;transition:transform .18s;}
details.pip-group[open] > summary .pip-chev2{transform:rotate(180deg);}

/* ---- nested sub-tree (sources + views) ---- */
.pip-sub{margin:2px 0 4px 16px;padding-left:10px;display:flex;flex-direction:column;gap:2px;
  border-left:1.5px solid #e4e6ec;}
.pip-sub a{display:flex;align-items:center;gap:11px;text-decoration:none;
  padding:8px 10px;font-size:13.5px;font-weight:510;color:#4b5160;border-radius:9px;
  transition:background .12s,color .12s;}
.pip-sub a:hover{background:#f4f4f8;color:#1a1a2e;}
.pip-sub a .ic{width:22px;height:22px;flex:0 0 22px;display:grid;place-items:center;color:#6b7280;}
.pip-sub a .ic svg{width:17px;height:17px;}
.pip-sub a .tx{flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.pip-sub a.on{background:#eef0fe;color:#4f46e5;font-weight:620;}
.pip-sub a.on .ic{color:#4f46e5;}

/* small group labels inside the tree */
.pip-sublabel{font-size:9.5px;font-weight:700;letter-spacing:.11em;text-transform:uppercase;
  color:#b4b9c4;padding:9px 10px 4px;}

/* document switcher rows: compact fixed-width type badge, then the full file name.
   Names line up and use the remaining rail width; a long name ellipsizes (hover
   shows the full name via the row's title). */
.pip-sub a.src{gap:8px;padding:8px 8px;}
.pip-sub a.src .k{display:inline-flex;align-items:center;justify-content:center;
  flex:0 0 42px;min-width:42px;margin:0;padding:3px 5px;font-size:9px;letter-spacing:.02em;}
.pip-sub a.src .tx{flex:1;min-width:0;font-size:13px;font-weight:540;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.pip-sub a.src.on{background:#eef0fe;color:#4f46e5;}

/* status badges on the right of a row */
.pip-nav a .bdg{font-size:11px;font-weight:650;padding:3px 9px;border-radius:20px;white-space:nowrap;
  flex:0 0 auto;}
.bdg.ok{background:#e7f7ec;color:#16a34a;}
.bdg.warn{background:#fdf1dd;color:#bd7b00;}
.bdg.muted{background:#eef0f4;color:#7a8291;}

/* dividers between groups */
.pip-navdiv{height:1px;background:#ececf0;margin:12px 18px;}

/* off-state engine note (only when no vision model) */
.pip-side-status{margin:10px 16px;padding:11px 13px;border-radius:11px;
  background:#f8f8fb;border:1px solid #ececf0;font-size:12px;color:#5b6472;line-height:1.5;}
.pip-side-status .dot{display:inline-block;width:7px;height:7px;border-radius:50%;
  background:#98a2b3;margin-right:7px;}

/* ---- user card ---- */
.pip-userbox{margin:8px 14px 14px;padding:10px 12px;border:1px solid #ececf0;border-radius:13px;
  background:#fff;display:flex;align-items:center;gap:11px;box-shadow:0 1px 2px rgba(16,24,40,.03);}
.pip-avatar{width:38px;height:38px;border-radius:50%;display:grid;place-items:center;
  background:linear-gradient(140deg,#7c5cf0,#4f46e5);color:#fff;font-size:13px;font-weight:700;flex:0 0 38px;}
.pip-userbox .u{flex:1;min-width:0;}
.pip-userbox .u .n{font-size:14px;color:#17172b;font-weight:670;line-height:1.1;}
.pip-userbox .u .r{font-size:12px;color:#9aa0ac;margin-top:2px;white-space:nowrap;overflow:hidden;
  text-overflow:ellipsis;}
.pip-userbox .cv{color:#b6bdca;font-size:16px;line-height:1;}

/* ============================ DARK PREMIUM SIDEBAR ============================
   Deep navy rail with light nav text and a glowing active state. Overrides the
   light defaults above (same specificity, later in the cascade -> wins). Scoped to
   the sidebar; the topbar and main content stay light. The white-background brand
   logo sits on a white rounded card so it reads intentionally on the dark rail. */
section[data-testid="stSidebar"]{
  background:linear-gradient(180deg,#191a38 0%,#111228 100%)!important;
  border-right:1px solid rgba(255,255,255,.07);
}
section[data-testid="stSidebar"][aria-expanded="false"],
[data-testid="stSidebarCollapsed"]{
  background:linear-gradient(180deg,#191a38 0%,#111228 100%)!important;
}
.pip-brandlogo{margin:18px 12px 16px;padding:11px 12px;background:#fff;border-radius:16px;
  box-shadow:0 10px 26px rgba(0,0,0,.34),0 0 0 1px rgba(255,255,255,.05);}
.pip-brandlogo img{display:block;width:100%;height:auto;}
.pip-navlabel{color:#8f93c8;}
.pip-nav a{color:#c7cae8;}
.pip-nav a:hover{background:rgba(255,255,255,.06);color:#ffffff;}
.pip-nav a .ic{color:#9ca0d0;}
.pip-nav a.on{background:linear-gradient(90deg,rgba(124,92,240,.30),rgba(79,70,229,.18));
  color:#ffffff;box-shadow:inset 0 0 0 1px rgba(139,124,246,.38),0 4px 16px rgba(79,70,229,.28);}
.pip-nav a.on .ic{color:#bcb0fd;}
details.pip-group > summary:hover{background:rgba(255,255,255,.06);}
details.pip-group > summary .grouplink{color:#c7cae8;}
details.pip-group > summary .grouplink .ic{color:#9ca0d0;}
details.pip-group > summary .grouplink.on{color:#ffffff;}
details.pip-group > summary .grouplink.on .ic{color:#bcb0fd;}
details.pip-group > summary:has(.grouplink.on){
  background:linear-gradient(90deg,rgba(124,92,240,.30),rgba(79,70,229,.18));
  box-shadow:inset 0 0 0 1px rgba(139,124,246,.38);}
.pip-chev2{color:#8f93c8;}
.pip-sub{border-left:1.5px solid rgba(255,255,255,.11);}
.pip-sub a{color:#adb1d6;}
.pip-sub a:hover{background:rgba(255,255,255,.06);color:#ffffff;}
.pip-sub a .ic{color:#9ca0d0;}
.pip-sub a.on{background:rgba(124,92,240,.24);color:#ffffff;}
.pip-sub a.on .ic{color:#bcb0fd;}
.pip-sub a.src.on{background:rgba(124,92,240,.24);color:#ffffff;}
.pip-sublabel{color:#7b80b4;}
.pip-navdiv{background:rgba(255,255,255,.09);}
.pip-side-status{background:rgba(255,255,255,.05);border:1px solid rgba(255,255,255,.09);color:#b9bde0;}
.pip-userbox{background:rgba(255,255,255,.05);border:1px solid rgba(255,255,255,.10);
  box-shadow:0 1px 2px rgba(0,0,0,.22);}
.pip-userbox .u .n{color:#ffffff;}
.pip-userbox .u .r{color:#9297c4;}
.pip-userbox .cv{color:#7b80b4;}

/* ==================================================== enterprise topbar */
/* Light topbar to match the LlamaParse-style rail and content. */
.pip-top{
  display:flex;align-items:center;gap:14px;height:56px;padding:0 22px;
  margin:0 -26px 18px -26px;              /* cancels .block-container gutter */
  color:#3f4453;position:relative;
  background:#ffffff;border-bottom:1px solid #ececf0;
}
.pip-top::after{display:none;}
.pip-crumb{font-size:13px;color:#9aa0ac;font-weight:520;}
.pip-crumb b{color:#17172b;font-weight:660;}
.pip-top .spacer{flex:1;}
.pip-status{display:inline-flex;align-items:center;gap:8px;font-size:13px;color:#3f4453;font-weight:530;}
.pip-status .dot{width:7px;height:7px;border-radius:50%;background:#16a34a;
  box-shadow:0 0 0 3px rgba(22,163,74,.15);}
.pip-status .dot.off{background:#c0c6d2;box-shadow:0 0 0 3px rgba(192,198,210,.28);}
.pip-plan{
  font-size:11px;font-weight:700;letter-spacing:.03em;color:#4f46e5;margin-left:10px;
  background:#eef0fe;border:1px solid #dfe1fb;border-radius:20px;padding:4px 11px;white-space:nowrap;
}

/* ====================================================== drop zone */
[data-testid="stFileUploaderDropzone"]{
  background:linear-gradient(180deg, rgba(255,255,255,.92), rgba(248,250,255,.82));
  border:1.6px dashed #c3c9e6;border-radius:14px;padding:22px 24px;
  backdrop-filter:blur(6px);box-shadow:0 4px 18px rgba(79,70,229,.06);
  transition:border-color .15s,background .15s,box-shadow .15s;
}
[data-testid="stFileUploaderDropzone"]:hover{
  border-color:var(--pip-accent);
  background:linear-gradient(180deg, rgba(238,240,254,.95), rgba(238,240,254,.8));
  box-shadow:0 6px 22px rgba(79,70,229,.14);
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
/* Streamlit 1.69: track = [data-testid=stProgressBarTrack], fill = its child (moved by translateX).
   The old depth selectors (.stProgress > div > div > div) now hit the FILL and painted it the
   pale track colour, hiding progress (user report 2026-12-29). */
.stProgress [data-testid="stProgressBarTrack"]{background:var(--pip-soft2);}
.stProgress [data-testid="stProgressBarTrack"] > div{background:var(--pip-accent);}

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
.pip-csr-hero{
  border:1px solid var(--pip-line);border-radius:14px;padding:18px 20px 16px;margin:0 0 18px;
  background:linear-gradient(135deg,#fafbff 0%,#f6f8ff 55%,#fff 100%);
  box-shadow:var(--pip-shadow);
}
.pip-csr-hero h3{font-size:17px;font-weight:720;margin:0 0 6px;color:var(--pip-txt);letter-spacing:-.01em;}
.pip-csr-steps{display:flex;gap:10px;flex-wrap:wrap;margin-top:14px;}
.pip-csr-step{
  flex:1;min-width:168px;border:1px solid var(--pip-line);border-radius:10px;padding:11px 13px;
  background:var(--pip-bg);
}
.pip-csr-step .n{font-size:9.5px;font-weight:700;color:var(--pip-accent);letter-spacing:.08em;}
.pip-csr-step .t{font-size:13px;font-weight:640;color:var(--pip-txt);margin-top:5px;}
.pip-csr-step .d{font-size:11.5px;color:var(--pip-muted);margin-top:4px;line-height:1.45;}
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

/* =============================================== stat cards (dashboard) */
.pip-stats{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:2px 0 16px;}
@media (max-width:1100px){.pip-stats{grid-template-columns:repeat(2,1fr);}}
.pip-stat{background:#fff;border:1px solid var(--pip-line);border-radius:14px;padding:16px 18px;
  box-shadow:var(--pip-shadow);position:relative;overflow:hidden;}
.pip-stat .lab{font-size:12px;color:var(--pip-txt2);font-weight:500;}
.pip-stat .val{font-size:27px;font-weight:750;color:var(--pip-txt);margin-top:4px;
  letter-spacing:-.02em;font-variant-numeric:tabular-nums;}
.pip-stat .dlt{font-size:11.5px;margin-top:6px;font-weight:600;display:flex;align-items:center;gap:4px;}
.pip-stat .dlt.up{color:#16a34a;} .pip-stat .dlt.down{color:#dc2626;}
.pip-stat .ic{position:absolute;top:14px;right:14px;width:34px;height:34px;border-radius:10px;
  display:grid;place-items:center;font-size:16px;background:var(--pip-accent-soft);color:var(--pip-accent);}

/* =============================================== processing timeline */
.pip-flow{display:flex;align-items:flex-start;gap:0;margin:6px 0 4px;flex-wrap:wrap;}
.pip-step{flex:1;min-width:96px;text-align:center;position:relative;}
.pip-step:not(:last-child)::after{content:"";position:absolute;top:16px;left:60%;right:-40%;
  height:2px;background:var(--pip-line2);z-index:0;}
.pip-step.done:not(:last-child)::after{background:#34d399;}
.pip-step .dot{width:32px;height:32px;border-radius:50%;display:grid;place-items:center;
  margin:0 auto 7px;background:#fff;border:2px solid var(--pip-line2);color:var(--pip-muted);
  font-size:14px;position:relative;z-index:1;}
.pip-step.done .dot{background:#ecfdf5;border-color:#34d399;color:#16a34a;}
.pip-step.now .dot{background:var(--pip-accent-soft);border-color:var(--pip-accent);
  color:var(--pip-accent);animation:pip-pulse 1.4s ease-in-out infinite;}
@keyframes pip-pulse{0%,100%{box-shadow:0 0 0 0 rgba(99,102,241,.35);}50%{box-shadow:0 0 0 6px rgba(99,102,241,0);}}
.pip-step .lb{font-size:11px;color:var(--pip-txt2);font-weight:550;line-height:1.2;}
.pip-step .st{font-size:10px;margin-top:2px;}
.pip-step.done .st{color:#16a34a;} .pip-step.now .st{color:var(--pip-accent);}
.pip-step .st{color:var(--pip-muted);}

/* ================================================ generic panel + kv */
.pip-panel{background:#fff;border:1px solid var(--pip-line);border-radius:14px;padding:18px 20px;
  box-shadow:var(--pip-shadow);margin-bottom:14px;}
.pip-panel .ph{font-size:14px;font-weight:680;color:var(--pip-txt);margin-bottom:12px;
  display:flex;align-items:center;gap:8px;}
.pip-kv{display:grid;grid-template-columns:1fr 1fr;gap:12px 22px;}
.pip-kv .k{font-size:11px;color:var(--pip-muted);text-transform:uppercase;letter-spacing:.05em;}
.pip-kv .v{font-size:13.5px;color:var(--pip-txt);font-weight:600;margin-top:1px;}

/* Section tabs: turn Streamlit's tab row into a pill nav (secondary nav under the topbar). */
.stTabs [data-baseweb="tab-list"]{gap:4px;background:#fff;border:1px solid var(--pip-line);
  border-radius:12px;padding:5px;box-shadow:var(--pip-shadow);}
.stTabs [data-baseweb="tab"]{height:34px;border-radius:8px;padding:0 14px;font-size:12.5px;
  color:var(--pip-txt2);font-weight:550;}
.stTabs [data-baseweb="tab"]:hover{background:var(--pip-soft);color:var(--pip-txt);}
.stTabs [aria-selected="true"]{background:var(--pip-accent)!important;color:#fff!important;
  font-weight:600!important;}
.stTabs [data-baseweb="tab-highlight"],.stTabs [data-baseweb="tab-border"]{display:none;}

/* ============================================ modern-SaaS polish layer */

/* Typographic rhythm: comfortable line-height, no cramped headings. */
.stApp{ -webkit-font-smoothing:antialiased; text-rendering:optimizeLegibility;
  color:var(--pip-txt); }
.stApp p{ line-height:1.6; }

/* Page header: every section opens with a real title + one-line description,
   which is what turns a page of widgets into a "screen". */
.pip-page{ display:flex;align-items:flex-start;justify-content:space-between;gap:16px;
  padding:6px 0 16px;margin-bottom:8px;border-bottom:1px solid var(--pip-line); }
.pip-page .tt{ font-size:21px;font-weight:720;letter-spacing:-.02em;color:var(--pip-txt);
  line-height:1.2; }
.pip-page .ds{ font-size:13px;color:var(--pip-txt2);margin-top:4px;line-height:1.5;
  max-width:720px; }
.pip-page .rt{ flex:0 0 auto; }

/* Buttons: one shape language everywhere (outside the sidebar nav). */
.stApp:not(.x) .stButton>button, .stApp .stDownloadButton>button{
  border-radius:10px;font-weight:560;font-size:13px;padding:9px 15px;
  border:1px solid var(--pip-line2);background:#fff;color:var(--pip-txt);
  box-shadow:var(--pip-shadow);transition:border-color .12s,background .12s,box-shadow .12s;
}
.stApp .stButton>button:hover, .stApp .stDownloadButton>button:hover{
  border-color:#c3c8d4;background:var(--pip-soft);
}
.stApp .stButton>button[kind="primary"], .stApp .stDownloadButton>button[kind="primary"]{
  background:linear-gradient(180deg,#6366f1,#5b5ef0);border-color:#4f46e5;color:#fff;
  box-shadow:0 1px 2px rgba(79,70,229,.3),0 4px 12px rgba(79,70,229,.18);
}
.stApp .stButton>button[kind="primary"]:hover, .stApp .stDownloadButton>button[kind="primary"]:hover{
  background:linear-gradient(180deg,#5b5ef0,#4f46e5);border-color:#4338ca;
}
.stApp .stButton>button:focus-visible, .stApp .stDownloadButton>button:focus-visible{
  outline:2px solid var(--pip-accent);outline-offset:2px;
}

/* Inputs / selects: quieter borders, indigo focus ring. */
.stApp [data-baseweb="input"], .stApp [data-baseweb="select"] > div,
.stApp .stTextInput input, .stApp .stTextArea textarea{
  border-radius:10px!important;border-color:var(--pip-line2)!important;
}
.stApp .stTextInput input:focus, .stApp .stTextArea textarea:focus{
  border-color:var(--pip-accent)!important;box-shadow:0 0 0 3px rgba(91,94,240,.12)!important;
}

/* Expanders + dataframes as clean cards. */
[data-testid="stExpander"]{border:1px solid var(--pip-line)!important;border-radius:12px!important;
  box-shadow:var(--pip-shadow);background:#fff;overflow:hidden;}
[data-testid="stExpander"] summary{font-size:13px!important;font-weight:600!important;
  color:var(--pip-txt)!important;padding:12px 15px!important;}
[data-testid="stExpander"] summary:hover{color:var(--pip-accent)!important;}
[data-testid="stDataFrame"]{border:1px solid var(--pip-line);border-radius:12px;overflow:hidden;
  box-shadow:var(--pip-shadow);}

/* File uploader dropzone: premium dashed panel, roomy and inviting. */
[data-testid="stFileUploaderDropzone"]{
  background:#fbfcff;border:1.7px dashed #c7cdec;
  border-radius:16px;padding:30px 26px;
  transition:border-color .15s,background .15s,box-shadow .15s;}
[data-testid="stFileUploaderDropzone"]:hover{border-color:var(--pip-accent);
  background:var(--pip-accent-soft);box-shadow:0 8px 24px rgba(79,70,229,.10);}
[data-testid="stFileUploaderDropzone"] button{
  border-radius:9px!important;border:1px solid #d7dbf3!important;
  background:var(--pip-accent-soft)!important;color:var(--pip-accent)!important;
  font-weight:620!important;}
[data-testid="stFileUploaderDropzone"] button:hover{
  background:#e3e5fe!important;border-color:var(--pip-accent)!important;}

/* Progress bar in brand indigo. */
.stProgress [data-testid="stProgressBarTrack"]{background:var(--pip-soft2);}
.stProgress [data-testid="stProgressBarTrack"] > div{background:linear-gradient(90deg,#6366f1,#7c5cf0);}

/* Restyle st.info/success/warning as soft, bordered notices (not the loud default). */
[data-testid="stAlert"]{border-radius:12px;border:1px solid var(--pip-line);
  box-shadow:var(--pip-shadow);font-size:13px;}

/* A CSR-template-style section heading (e.g. "9.5  EFFICACY AND SAFETY VARIABLES"),
   set like the numbered headings in the Word CSR template rather than the app's
   small grey section labels. */
.pip-csrhead{font-family:Arial,Helvetica,sans-serif;font-weight:700;font-size:14.5px;
  color:#111827;letter-spacing:.01em;line-height:1.35;margin:10px 0 12px;
  padding-bottom:7px;border-bottom:1.5px solid #cbd0da;}

/* TLF §9.5: ONE shared left edge for the whole block -- header, summary, table and
   caption all begin at the same content-left, stacked one directly below another, and
   the table's first-column TEXT sits on that same edge too (no inner step-in). Set
   --pip-col1pad to a few px if you ever want the first-column labels nudged in from the
   shared edge; 0 keeps everything on the single line. */
:root{--pip-col1pad:0px;}
.pip-tbltitle{font-size:14px;font-weight:680;color:var(--pip-txt);line-height:1.4;
  margin:4px 0 8px!important;padding:0!important;text-align:left;}
.pip-tblsummary{font-size:13px;color:var(--pip-txt);line-height:1.15;
  margin:2px 0 12px!important;padding:0!important;text-align:left;}
.pip-tblnote{font-size:12px;color:var(--pip-txt2);font-style:italic;line-height:1.55;
  margin:8px 0 2px!important;padding:0!important;text-align:left;}
.pip-tblgap{height:1px;background:var(--pip-line);margin:20px 0 22px;}
.stMarkdown table,
[data-testid="stMarkdown"] table,
[data-testid="stMarkdownContainer"] table{margin:0!important;}
.stMarkdown table tr > *:first-child,
[data-testid="stMarkdown"] table tr > *:first-child,
[data-testid="stMarkdownContainer"] table tr > *:first-child{
  padding-left:var(--pip-col1pad)!important;border-left:0!important;}
/* first-column DATA cells: left (row labels); first-column HEADER: centred like the
   other headers, so it doesn't read as odd. */
.stMarkdown table td:first-child,
[data-testid="stMarkdown"] table td:first-child,
[data-testid="stMarkdownContainer"] table td:first-child{text-align:left!important;}
.stMarkdown table th:first-child,
[data-testid="stMarkdown"] table th:first-child,
[data-testid="stMarkdownContainer"] table th:first-child{text-align:center!important;}

/* ================================ multi-source CSR: doc rows, pickers, assembly */
.pip-filerow{font-size:13px;color:var(--pip-txt);padding:9px 2px;font-weight:520;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.pip-docrow{display:flex;align-items:center;gap:9px;padding:7px 0;
  border-top:1px solid var(--pip-line);font-size:12.5px;}
.pip-docrow:first-of-type{border-top:0;}
.pip-docrow .nm{flex:1;min-width:0;color:var(--pip-txt);font-weight:540;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.pip-docrow .cv{color:var(--pip-muted);font-size:11.5px;font-variant-numeric:tabular-nums;}
/* source-type badges (shared by doc rows and assembly rows) */
.k{font-size:10.5px;font-weight:700;letter-spacing:.03em;padding:2px 8px;border-radius:20px;
  text-transform:uppercase;flex:0 0 auto;}
.k.protocol{background:#eef0fe;color:#4f46e5;}
.k.sap{background:#e7f7ec;color:#15803d;}
.k.tlf{background:#fdf1dd;color:#b45309;}
.pip-itemprev{margin-top:9px;padding:10px 12px;background:var(--pip-canvas);
  border:1px solid var(--pip-line);border-radius:10px;font-size:11.5px;color:var(--pip-txt2);
  line-height:1.5;max-height:150px;overflow:auto;white-space:pre-wrap;}
.pip-empty.sm{padding:12px;font-size:12px;}
.pip-asmrow{display:flex;align-items:center;gap:9px;font-size:13px;color:var(--pip-txt);
  padding:5px 0;}
.pip-asmrow .sec{color:var(--pip-accent);font-weight:640;font-variant-numeric:tabular-nums;}
.pip-count{display:inline-block;min-width:20px;padding:1px 8px;border-radius:20px;
  background:var(--pip-accent-soft);color:var(--pip-accent);font-size:12px;font-weight:700;
  margin-left:6px;vertical-align:middle;}

/* ==================================== labelled dropdown (e.g. CSR section switch) */
.pip-fieldlab{font-size:11px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;
  color:var(--pip-muted);margin:0 0 6px 2px;}
/* Give the select a soft, premium surface with an indigo focus ring. */
.stApp [data-baseweb="select"] > div{
  border-radius:11px!important;border:1px solid var(--pip-line2)!important;
  background:#fff!important;box-shadow:var(--pip-shadow)!important;min-height:44px;
  font-weight:560;transition:border-color .12s,box-shadow .12s;
}
.stApp [data-baseweb="select"] > div:hover{border-color:#c3c8d4!important;}
.stApp [data-baseweb="select"] > div:focus-within{
  border-color:var(--pip-accent)!important;box-shadow:0 0 0 3px rgba(91,94,240,.14)!important;}
.stApp [data-baseweb="select"] svg{color:var(--pip-accent);}
/* The dropdown menu popover. */
[data-baseweb="popover"] [role="listbox"]{border-radius:12px!important;
  box-shadow:var(--pip-shadow-lg)!important;border:1px solid var(--pip-line)!important;padding:5px!important;}
[data-baseweb="popover"] [role="option"]{border-radius:8px!important;font-size:13.5px!important;
  padding:9px 12px!important;}
[data-baseweb="popover"] [role="option"]:hover{background:var(--pip-accent-soft)!important;
  color:var(--pip-accent)!important;}
[data-baseweb="popover"] [aria-selected="true"]{background:var(--pip-accent-soft)!important;
  color:var(--pip-accent)!important;font-weight:640!important;}

/* ============================ numbered step tracker (intake, mockup-style) */
.pip-track{display:flex;align-items:flex-start;gap:0;margin:2px 0 18px;overflow-x:auto;padding-bottom:2px;}
.pip-tstep{flex:1;min-width:118px;display:flex;flex-direction:column;align-items:center;
  text-align:center;position:relative;}
.pip-tstep:not(:last-child)::after{content:"";position:absolute;top:17px;left:calc(50% + 22px);
  right:calc(-50% + 22px);height:2px;background:var(--pip-line2);}
.pip-tstep.done:not(:last-child)::after{background:linear-gradient(90deg,#6366f1,#7c5cf0);}
.pip-tnum{width:34px;height:34px;border-radius:50%;display:grid;place-items:center;font-size:13px;
  font-weight:700;background:#fff;border:2px solid var(--pip-line2);color:var(--pip-muted);
  z-index:1;font-variant-numeric:tabular-nums;}
.pip-tstep.done .pip-tnum{background:linear-gradient(135deg,#6366f1,#5b52e8);border-color:#5b52e8;color:#fff;}
.pip-tstep.now .pip-tnum{background:var(--pip-accent-soft);border-color:var(--pip-accent);
  color:var(--pip-accent);box-shadow:0 0 0 4px rgba(99,102,241,.14);}
.pip-tstep .tl{font-size:12px;font-weight:620;color:var(--pip-txt2);margin-top:9px;line-height:1.2;}
.pip-tstep.done .tl,.pip-tstep.now .tl{color:var(--pip-txt);}
.pip-tstep .ts{font-size:10.5px;color:var(--pip-muted);margin-top:3px;line-height:1.3;}

/* ================================ AI-insight count tiles (real extraction data) */
.pip-insgrid{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin:2px 0 6px;}
@media (max-width:1100px){.pip-insgrid{grid-template-columns:repeat(2,1fr);}}
.pip-instile{background:#fff;border:1px solid var(--pip-line);border-radius:13px;padding:15px 16px;
  box-shadow:var(--pip-shadow);}
.pip-instile .v{font-size:27px;font-weight:760;color:var(--pip-accent);letter-spacing:-.02em;
  font-variant-numeric:tabular-nums;line-height:1;}
.pip-instile .l{font-size:11.5px;color:var(--pip-txt2);margin-top:7px;font-weight:520;}

.pip-study{background:#fff;border:1px solid var(--pip-line);border-radius:14px;padding:16px 18px;
  box-shadow:var(--pip-shadow);margin-bottom:10px;}
.pip-study .row1{display:flex;justify-content:space-between;align-items:baseline;gap:12px;}
.pip-study .id{font-size:15px;font-weight:700;letter-spacing:-.02em;}
.pip-study .when{font-size:12px;color:var(--pip-muted);}
.pip-study .title{font-size:13.5px;color:var(--pip-txt2);margin-top:4px;}
.pip-study .meta{display:flex;align-items:center;gap:8px;margin-top:10px;flex-wrap:wrap;}
.pip-chip.warn{background:#fdf1dd;color:#bd7b00;border-color:#f5d9a8;}
.pip-chip.ok{background:#e7f7ec;color:#16a34a;border-color:#bbf7d0;}
.pip-qitem{border:1px solid var(--pip-line);border-radius:8px;padding:10px;margin-bottom:6px;background:#fff;}
.pip-qitem.on{border-color:var(--pip-accent);background:#f8f8ff;}
.pip-qitem .top{display:flex;justify-content:space-between;font-size:12.5px;font-weight:640;}
.pip-qitem .note{font-size:11.5px;color:var(--pip-muted);margin-top:3px;}
.pip-qitem .conf{color:#dc2626;font-variant-numeric:tabular-nums;}

/* Refresh existing components to the new palette. */
.pip-card{border-radius:14px;box-shadow:var(--pip-shadow);}
.pip-panel{border-radius:14px;box-shadow:var(--pip-shadow);}
.pip-stat{border-radius:14px;box-shadow:var(--pip-shadow);}
.pip-chip{border-radius:8px;}

/* ---- Study Library: whole-card clickable study rows ---- */
.pip-lib{display:flex;flex-direction:column;gap:10px;margin-top:2px;}
.pip-scard{display:flex;align-items:stretch;text-decoration:none;background:#fff;
  border:1px solid var(--pip-line);border-radius:14px;overflow:hidden;box-shadow:var(--pip-shadow);
  transition:border-color .13s,box-shadow .13s,transform .13s;}
.pip-scard:hover{border-color:#c9ccff;box-shadow:var(--pip-shadow-lg);transform:translateY(-1px);}
.pip-scard .acc{flex:0 0 4px;background:var(--pip-accent);}
.pip-scard .acc.protocol{background:#5b5ef0;} .pip-scard .acc.sap{background:#16a34a;}
.pip-scard .acc.tlf{background:#d18e00;} .pip-scard .acc.literature{background:#64748b;}
.pip-scard .acc.doc{background:#94a3b8;} .pip-scard .acc.session{background:#7c5cf0;}
.pip-scard .main{flex:1;min-width:0;padding:13px 16px;}
.pip-scard .r1{display:flex;align-items:center;gap:10px;}
.pip-scard .ttl{flex:1;min-width:0;font-size:15px;font-weight:700;letter-spacing:-.02em;
  color:var(--pip-txt);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.pip-scard .date{flex:0 0 auto;font-size:12px;color:var(--pip-muted);white-space:nowrap;
  font-variant-numeric:tabular-nums;}
.pip-scard .sub{font-size:12.5px;color:var(--pip-txt2);margin-top:3px;white-space:nowrap;
  overflow:hidden;text-overflow:ellipsis;}
.pip-scard .chips{display:flex;align-items:center;gap:7px;margin-top:10px;flex-wrap:wrap;}
.pip-scard .chev{flex:0 0 auto;display:grid;place-items:center;padding-right:15px;color:#c3c8d4;
  font-size:24px;line-height:1;transition:color .13s,transform .13s;}
.pip-scard:hover .chev{color:var(--pip-accent);transform:translateX(2px);}
.pip-scard .k.literature,.pip-scard .k.doc{background:#eef1f6;color:#475569;}
/* status pill (Ready / N to review) */
.pip-st{font-size:11px;font-weight:650;padding:3px 10px;border-radius:20px;white-space:nowrap;
  display:inline-flex;align-items:center;gap:6px;}
.pip-st.ok{background:#e7f7ec;color:#16a34a;} .pip-st.warn{background:#fdf1dd;color:#bd7b00;}
.pip-st .dot{width:6px;height:6px;border-radius:50%;background:currentColor;}
/* the card is an <a>, so neutralise Streamlit's default link styling (blue + underline)
   and restore each element's intended colour. */
.pip-scard,.pip-scard:hover,.pip-scard:visited,.pip-scard *{text-decoration:none!important;}
.pip-scard .ttl{color:var(--pip-txt)!important;}
.pip-scard .sub{color:var(--pip-txt2)!important;}
.pip-scard .date{color:var(--pip-muted)!important;}
.pip-scard .pip-chip{color:var(--pip-txt2)!important;}
.pip-scard .pip-chip.ok{color:#16a34a!important;}
.pip-scard .pip-st.ok{color:#16a34a!important;} .pip-scard .pip-st.warn{color:#bd7b00!important;}
.pip-scard .k.protocol{color:#4f46e5!important;} .pip-scard .k.sap{color:#15803d!important;}
.pip-scard .k.tlf{color:#b45309!important;}
.pip-scard .k.literature,.pip-scard .k.doc{color:#475569!important;}

/* ==================== PREMIUM POLISH LAYER (lifts every screen) ====================
   Visual-only: richer layered shadows + a gentle, consistent hover on every card, a
   fine gradient accent on dashboard KPI tiles, a frosted floating app bar, refined
   data grids/expanders, and tactile buttons. No layout or logic changes. */
:root{
  --pip-shadow:0 1px 2px rgba(16,24,40,.05), 0 2px 8px rgba(16,24,40,.06);
  --pip-shadow-lg:0 14px 36px rgba(16,24,40,.11), 0 4px 12px rgba(16,24,40,.06);
  --pip-hair:0 0 0 1px rgba(16,24,40,.04);
}
/* Raised surfaces with a gentle, uniform hover lift. */
.pip-card,.pip-panel,.pip-stat,.pip-instile{
  box-shadow:var(--pip-shadow),var(--pip-hair);
  transition:box-shadow .17s ease, transform .17s ease, border-color .17s ease;}
.pip-card:hover,.pip-panel:hover,.pip-stat:hover,.pip-instile:hover{
  box-shadow:var(--pip-shadow-lg),var(--pip-hair);transform:translateY(-2px);border-color:#e2e5ef;}
/* Dashboard KPI tiles: a fine gradient accent line along the top edge. */
.pip-stat,.pip-instile{position:relative;overflow:hidden;}
.pip-stat::before,.pip-instile::before{content:"";position:absolute;inset:0 0 auto 0;height:3px;
  background:linear-gradient(90deg,#6366f1,#7c5cf0,#38bdf8);}
/* Frosted, floating app bar. */
.pip-top{background:rgba(255,255,255,.72)!important;
  backdrop-filter:saturate(170%) blur(12px);-webkit-backdrop-filter:saturate(170%) blur(12px);
  border-bottom:1px solid rgba(16,24,40,.06)!important;box-shadow:0 6px 22px rgba(16,24,40,.05);}
/* Page header: a touch more presence. */
.pip-page .tt{font-size:22px;}
/* Premium data grid + expanders: match the raised-card language. */
[data-testid="stDataFrame"]{box-shadow:var(--pip-shadow),var(--pip-hair)!important;border-radius:13px;}
[data-testid="stExpander"]{box-shadow:var(--pip-shadow),var(--pip-hair)!important;
  transition:box-shadow .17s ease;}
[data-testid="stExpander"]:hover{box-shadow:var(--pip-shadow-lg),var(--pip-hair)!important;}
/* Tactile buttons: a subtle press/lift. */
.stApp .stButton>button,.stApp .stDownloadButton>button{
  transition:border-color .12s,background .12s,box-shadow .12s,transform .1s;}
.stApp .stButton>button:hover,.stApp .stDownloadButton>button:hover{transform:translateY(-1px);}
.stApp .stButton>button:active,.stApp .stDownloadButton>button:active{transform:translateY(0);}

/* ==================== Package screen: premium download UI ==================== */
/* Complete-package hero card. */
.pip-pkg{display:flex;align-items:center;gap:16px;padding:18px 20px;border-radius:16px;
  border:1px solid #e2e5f5;box-shadow:var(--pip-shadow-lg),var(--pip-hair);
  background:
    radial-gradient(600px 170px at 8% -35%, rgba(99,102,241,.10), transparent 60%),
    linear-gradient(180deg,#ffffff,#fbfcff);margin-bottom:12px;}
.pip-pkg .picon{flex:0 0 52px;width:52px;height:52px;border-radius:14px;display:grid;place-items:center;
  color:#fff;background:linear-gradient(140deg,#6366f1,#7c5cf0);box-shadow:0 8px 18px rgba(99,102,241,.32);}
.pip-pkg .picon svg{width:26px;height:26px;}
.pip-pkg .pm{flex:1;min-width:0;display:flex;flex-direction:column;}
.pip-pkg .pm .pt{display:block;font-size:16px;font-weight:720;color:var(--pip-txt);letter-spacing:-.01em;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.pip-pkg .pm .psz{display:block;font-size:12.5px;color:var(--pip-muted);margin-top:3px;}
.pip-pkg .pm .pcon{display:flex;flex-wrap:wrap;gap:5px;margin-top:9px;}
.pip-pkg .pm .pcon span{font-size:10.5px;font-weight:600;color:var(--pip-txt2);background:#fff;
  border:1px solid var(--pip-line);border-radius:20px;padding:2px 9px;}
/* Format group header. */
.pip-grouphead{display:flex;align-items:center;gap:9px;margin:18px 0 10px;}
.pip-grouphead .gi{min-width:30px;height:24px;padding:0 8px;border-radius:7px;display:inline-grid;
  place-items:center;font-size:10.5px;font-weight:800;letter-spacing:.03em;color:#fff;}
.pip-grouphead .gt{font-size:13.5px;font-weight:680;color:var(--pip-txt);}
.pip-grouphead .gc{font-size:11.5px;color:var(--pip-muted);font-weight:560;}
/* A single downloadable file, as a file-manager row. */
.pip-fcard{display:flex;align-items:center;gap:12px;padding:10px 13px;background:#fff;
  border:1px solid var(--pip-line);border-radius:12px;box-shadow:var(--pip-shadow),var(--pip-hair);
  transition:border-color .13s,box-shadow .13s;min-height:44px;}
.pip-fcard:hover{border-color:#d3d6ff;box-shadow:var(--pip-shadow-lg),var(--pip-hair);}
.pip-fcard .ic{flex:0 0 38px;width:38px;height:38px;border-radius:10px;display:grid;place-items:center;
  font-size:9.5px;font-weight:800;letter-spacing:.03em;color:#fff;}
.pip-fcard .fmeta{flex:1;min-width:0;display:flex;flex-direction:column;}
.pip-fcard .fn{font-size:13px;font-weight:600;color:var(--pip-txt);white-space:nowrap;overflow:hidden;
  text-overflow:ellipsis;}
.pip-fcard .fsz{font-size:11px;color:var(--pip-muted);margin-top:2px;font-variant-numeric:tabular-nums;}
/* format-coloured icon squares (hero + group header + file cards) */
.fx-md{background:#5b5ef0!important;} .fx-json{background:#7c5cf0!important;}
.fx-pdf{background:#e0575b!important;} .fx-csv{background:#16a34a!important;}
.fx-html{background:#0ea5e9!important;} .fx-zip{background:#64748b!important;}
</style>
"""


def inject() -> None:
    """Install the stylesheet. Idempotent per rerun; Streamlit dedupes identical markdown."""
    st.markdown(CSS, unsafe_allow_html=True)


def page_header(title: str, desc: str = "", right: str = "") -> None:
    """A section's opening header: a real title + one-line description.

    This is what turns a stack of Streamlit widgets into a 'screen' -- every view
    starts with the same clear title/description rhythm, the way a SaaS console does.
    """
    st.markdown(
        f'<div class="pip-page"><div><div class="tt">{title}</div>'
        + (f'<div class="ds">{desc}</div>' if desc else "")
        + f'</div>{f"<div class=rt>{right}</div>" if right else ""}</div>',
        unsafe_allow_html=True,
    )


def ring(pct: float, size: int = 92) -> str:
    """A coverage ring. Colour is the verdict, so it is never decorative."""
    colour = "#16a34a" if pct >= 99.99 else ("#ca8a04" if pct >= 90 else "#dc2626")
    return (
        f'<div class="pip-ring" style="width:{size}px;height:{size}px;flex:0 0 {size}px;'
        f"background:conic-gradient({colour} {pct * 3.6:.1f}deg, #eef0f4 0deg)\">"
        f'<div class="in"><div class="num" style="color:{colour}">{pct:.1f}%</div>'
        f'<div class="cap">coverage</div></div></div>'
    )

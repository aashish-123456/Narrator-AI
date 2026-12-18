"""Interactive region viewer — the workspace pane, as a self-contained HTML component.

Stock Streamlit renders a page as a flat `st.image`: no zoom, no hover, no way to
click a region and see what produced it. That is the whole interaction model of
LlamaParse and Unstructured, so it has to be real.

This draws the page to a <canvas> with the region overlays composited on top and
handles zoom / pan / hover / select in the browser. It is deliberately a *one-way*
component (Streamlit -> HTML): selection state lives in JS, so clicking a region
is instant and never triggers a Streamlit rerun. Page navigation stays on the
Python side, where a rerun is cheap and expected.

The page raster is passed as a data URI, so the component has no server to call
and no asset paths to get wrong.
"""
from __future__ import annotations

import base64
import io
import json

from pip_bridge import PageView, render_page_plain
from table_render import table_fragment

# Category colours. Chosen for contrast against white paper AND against each
# other for viewers with colour-vision deficiency (blue/amber/violet/teal rather
# than the red/green pair a naive palette reaches for).
CATEGORY_STYLE = {
    "text_table": {"stroke": "#3b82f6", "fill": "rgba(59,130,246,0.13)", "label": "Text / Table"},
    "visual":     {"stroke": "#f59e0b", "fill": "rgba(245,158,11,0.15)", "label": "Image"},
    "diagram":    {"stroke": "#8b5cf6", "fill": "rgba(139,92,246,0.15)", "label": "Diagram"},
    "caption":    {"stroke": "#14b8a6", "fill": "rgba(20,184,166,0.15)", "label": "Caption"},
    "index":      {"stroke": "#ec4899", "fill": "rgba(236,72,153,0.13)", "label": "Index / TOC"},
}
STATUS_STYLE = {
    "extracted":        {"stroke": "#22c55e", "fill": "rgba(34,197,94,0.13)",  "label": "Extracted"},
    "needs_review":     {"stroke": "#eab308", "fill": "rgba(234,179,8,0.16)",  "label": "Needs review"},
    "needs_validation": {"stroke": "#eab308", "fill": "rgba(234,179,8,0.16)",  "label": "Validating"},
    "failed":           {"stroke": "#ef4444", "fill": "rgba(239,68,68,0.16)",  "label": "Failed"},
    "processing":       {"stroke": "#3b82f6", "fill": "rgba(59,130,246,0.16)", "label": "Processing"},
    "pending":          {"stroke": "#94a3b8", "fill": "rgba(148,163,184,0.12)", "label": "Pending"},
}


def _payload(page: PageView) -> list[dict]:
    out = []
    for r in page.regions:
        body, table, snip = "", "", ""

        if r.table_grid:
            # A table is rendered as a real <table>, not as pipe-delimited text.
            # Reading a 27-row adverse-events table out of raw markdown is
            # miserable, and it is the content people most want to inspect.
            table = table_fragment(r.table_grid)
            snip = f"{r.table_rows}×{r.table_cols} table" + (
                " (continuation)" if r.table_continues else ""
            )
        elif r.graph and r.graph.get("nodes"):
            n, e = len(r.graph["nodes"]), len(r.graph.get("edges", []))
            body = (r.description or "") + f"\n\nDecomposed to a graph: {n} nodes, {e} edges."
            snip = body.strip()
        elif r.description:
            body = snip = r.description
        elif r.text:
            body = snip = r.text

        out.append({
            "id": r.id[:8],
            "cat": r.category,
            "kind": r.kind,
            "status": r.status,
            "bbox": [round(v, 5) for v in r.bbox],
            "conf": round(r.confidence, 1),
            "agent": r.agent,
            "esc": bool(r.escalated),
            "notes": r.notes or "",
            "body": (body or "")[:2600],
            "table": table,
            "snip": (snip or "")[:150],
        })
    return out


def viewer_html(pdf_bytes: bytes, page: PageView, *, colour_by: str = "status",
                height: int = 780) -> str:
    """Build the standalone viewer for one page."""
    img = render_page_plain(pdf_bytes, page, dpi=150)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=88)  # JPEG: a PNG page raster is ~4x larger
    b64 = base64.b64encode(buf.getvalue()).decode()

    regions = _payload(page)
    detail = page.coverage_detail or {}

    return _TEMPLATE.replace("__IMG__", b64) \
        .replace("__REGIONS__", json.dumps(regions)) \
        .replace("__CATSTYLE__", json.dumps(CATEGORY_STYLE)) \
        .replace("__STATSTYLE__", json.dumps(STATUS_STYLE)) \
        .replace("__COLOURBY__", json.dumps(colour_by)) \
        .replace("__PAGENO__", str(page.number)) \
        .replace("__PAGEKIND__", page.kind) \
        .replace("__PAGECOV__", f"{page.coverage:.1f}") \
        .replace("__DETAIL__", json.dumps(detail)) \
        .replace("__HEIGHT__", str(height))


_TEMPLATE = r"""
<style>
  :root {
    --bg:#0f1419; --panel:#161b22; --panel2:#1c2230; --line:#2a3140;
    --txt:#e6edf3; --muted:#8b96a5; --accent:#3b82f6;
  }
  * { box-sizing:border-box; }
  .pipwrap {
    display:grid; grid-template-columns: 1fr 340px; gap:0;
    height:__HEIGHT__px; background:var(--bg); color:var(--txt);
    font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;
    border:1px solid var(--line); border-radius:10px; overflow:hidden;
  }
  .stage { position:relative; overflow:hidden; background:#0b0e12; }
  .toolbar {
    position:absolute; top:10px; left:10px; z-index:5; display:flex; gap:4px;
    background:rgba(22,27,34,.92); border:1px solid var(--line);
    border-radius:8px; padding:4px; backdrop-filter:blur(6px);
  }
  .toolbar button {
    background:transparent; border:0; color:var(--txt); cursor:pointer;
    padding:5px 9px; border-radius:5px; font-size:12px; font-weight:500;
  }
  .toolbar button:hover { background:var(--panel2); }
  .toolbar .sep { width:1px; background:var(--line); margin:3px 2px; }
  .zoomlbl { color:var(--muted); font-size:11px; padding:6px 4px; min-width:42px; text-align:center; }

  .pill {
    position:absolute; top:10px; right:10px; z-index:5;
    background:rgba(22,27,34,.92); border:1px solid var(--line);
    border-radius:8px; padding:6px 10px; font-size:11px; color:var(--muted);
    backdrop-filter:blur(6px);
  }
  .pill b { color:var(--txt); }

  canvas { display:block; cursor:grab; }
  canvas.drag { cursor:grabbing; }

  .legend {
    position:absolute; bottom:10px; left:10px; z-index:5; display:flex;
    flex-wrap:wrap; gap:8px; background:rgba(22,27,34,.92);
    border:1px solid var(--line); border-radius:8px; padding:7px 10px;
    font-size:11px; backdrop-filter:blur(6px); max-width:70%;
  }
  .legend span { display:flex; align-items:center; gap:5px; color:var(--muted); }
  .swatch { width:10px; height:10px; border-radius:2px; border:1.5px solid; }

  .side { background:var(--panel); border-left:1px solid var(--line);
          display:flex; flex-direction:column; overflow:hidden; }
  .sidehead { padding:12px 14px; border-bottom:1px solid var(--line); }
  .sidehead h3 { margin:0 0 8px; font-size:13px; font-weight:600; letter-spacing:.02em; }
  .bars { display:flex; flex-direction:column; gap:5px; }
  .bar { display:flex; align-items:center; gap:7px; font-size:11px; color:var(--muted); }
  .bar .n { width:58px; }
  .track { flex:1; height:5px; background:var(--panel2); border-radius:3px; overflow:hidden; }
  .fill { height:100%; background:var(--accent); border-radius:3px; }
  .bar .v { width:34px; text-align:right; color:var(--txt); font-variant-numeric:tabular-nums; }

  .list { flex:1; overflow-y:auto; }
  .item {
    padding:9px 14px; border-bottom:1px solid var(--line); cursor:pointer;
    border-left:3px solid transparent;
  }
  .item:hover { background:var(--panel2); }
  .item.sel { background:var(--panel2); border-left-color:var(--accent); }
  .item .top { display:flex; justify-content:space-between; align-items:center; gap:6px; }
  .tag { font-size:10px; font-weight:600; padding:2px 6px; border-radius:4px;
         border:1px solid; letter-spacing:.02em; }
  .conf { font-size:11px; color:var(--muted); font-variant-numeric:tabular-nums; }
  .item .snip { margin-top:4px; font-size:11px; color:var(--muted);
    overflow:hidden; display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; }

  .detail { border-top:1px solid var(--line); background:var(--panel2);
            padding:12px 14px; max-height:44%; overflow-y:auto; }
  .detail h4 { margin:0 0 6px; font-size:12px; }
  .meta { font-size:10.5px; color:var(--muted); line-height:1.65; margin-bottom:8px;
          font-family:ui-monospace,SFMono-Regular,Menlo,monospace; }
  .meta b { color:var(--txt); font-weight:600; }
  .body { font-size:11.5px; line-height:1.5; white-space:pre-wrap; color:#c9d4e0;
          background:var(--bg); border:1px solid var(--line); border-radius:6px;
          padding:8px; max-height:190px; overflow:auto;
          font-family:ui-monospace,SFMono-Regular,Menlo,monospace; }
  .empty { color:var(--muted); font-size:12px; padding:18px 14px; text-align:center; }
  .esc { color:#a78bfa; }

  /* Extracted tables, rendered as tables. Sticky header + tabular numerals so a
     long clinical table is actually scannable inside the inspector. */
  .ins-tbl { overflow:auto; border:1px solid var(--line); border-radius:6px;
             background:var(--bg); }
  .ins-tbl table { border-collapse:collapse; width:100%; font-size:11px; color:var(--txt); }
  .ins-tbl th { position:sticky; top:0; background:var(--panel); color:var(--txt);
                font-weight:600; font-size:10.5px; padding:6px 8px;
                border-bottom:2px solid var(--line); white-space:nowrap; }
  .ins-tbl td { padding:5px 8px; border-bottom:1px solid var(--line); line-height:1.4; }
  .ins-tbl td.num { font-variant-numeric:tabular-nums; white-space:nowrap;
                    font-family:ui-monospace,SFMono-Regular,Menlo,monospace; }
  .ins-tbl tbody tr:nth-child(even) { background:#12171f; }
  .ins-tbl tbody tr:hover { background:var(--panel2); }
  .ins-tbl tbody tr:last-child td { border-bottom:0; }
</style>

<div class="pipwrap">
  <div class="stage" id="stage">
    <div class="toolbar">
      <button id="zout">−</button>
      <div class="zoomlbl" id="zlbl">100%</div>
      <button id="zin">+</button>
      <div class="sep"></div>
      <button id="fit">Fit</button>
      <button id="one">1:1</button>
      <div class="sep"></div>
      <button id="tog">Regions</button>
    </div>
    <div class="pill">
      Page <b>__PAGENO__</b> · __PAGEKIND__ · coverage <b>__PAGECOV__%</b>
    </div>
    <canvas id="cv"></canvas>
    <div class="legend" id="legend"></div>
  </div>

  <div class="side">
    <div class="sidehead">
      <h3>Coverage by category</h3>
      <div class="bars" id="bars"></div>
    </div>
    <div class="list" id="list"></div>
    <div class="detail" id="detail">
      <div class="empty">Click a region to inspect it</div>
    </div>
  </div>
</div>

<script>
(function(){
  const REGIONS  = __REGIONS__;
  const CATSTYLE = __CATSTYLE__;
  const STATSTYLE= __STATSTYLE__;
  const COLOURBY = __COLOURBY__;
  const DETAIL   = __DETAIL__;

  const styleFor = r => (COLOURBY === "category")
      ? (CATSTYLE[r.cat] || CATSTYLE.text_table)
      : (STATSTYLE[r.status] || STATSTYLE.pending);

  // ---- coverage bars -----------------------------------------------------
  const bars = document.getElementById('bars');
  ['text','tables','images','diagrams','captions'].forEach(k=>{
    if (DETAIL[k] === undefined) return;
    const v = Math.max(0, Math.min(100, Number(DETAIL[k])||0));
    const d = document.createElement('div'); d.className='bar';
    d.innerHTML = `<div class="n">${k}</div>
      <div class="track"><div class="fill" style="width:${v}%;
        background:${v>=99.99?'#22c55e':(v>=80?'#eab308':'#ef4444')}"></div></div>
      <div class="v">${v.toFixed(0)}%</div>`;
    bars.appendChild(d);
  });

  // ---- legend ------------------------------------------------------------
  const legend = document.getElementById('legend');
  const src = (COLOURBY === "category") ? CATSTYLE : STATSTYLE;
  const present = new Set(REGIONS.map(r => COLOURBY==="category" ? r.cat : r.status));
  Object.entries(src).forEach(([k,v])=>{
    if (!present.has(k)) return;
    const s = document.createElement('span');
    s.innerHTML = `<i class="swatch" style="border-color:${v.stroke};background:${v.fill}"></i>${v.label}`;
    legend.appendChild(s);
  });

  // ---- canvas ------------------------------------------------------------
  const stage = document.getElementById('stage');
  const cv = document.getElementById('cv');
  const ctx = cv.getContext('2d');
  const img = new Image();

  let scale=1, ox=0, oy=0, sel=null, hov=null, showRegions=true;
  let dragging=false, lx=0, ly=0, fitScale=1;

  function resize(){
    cv.width  = stage.clientWidth;
    cv.height = stage.clientHeight;
    draw();
  }

  function fit(){
    const pad = 28;
    fitScale = Math.min((cv.width-pad)/img.width, (cv.height-pad)/img.height);
    scale = fitScale;
    ox = (cv.width  - img.width *scale)/2;
    oy = (cv.height - img.height*scale)/2;
    draw();
  }

  function draw(){
    ctx.fillStyle = '#0b0e12';
    ctx.fillRect(0,0,cv.width,cv.height);
    if (!img.width) return;

    ctx.save();
    ctx.translate(ox, oy);
    ctx.scale(scale, scale);
    // Page shadow, so the paper reads as a sheet rather than a flat texture.
    ctx.shadowColor = 'rgba(0,0,0,.55)'; ctx.shadowBlur = 22; ctx.shadowOffsetY = 5;
    ctx.fillStyle = '#fff';
    ctx.fillRect(0,0,img.width,img.height);
    ctx.shadowColor = 'transparent';
    ctx.drawImage(img, 0, 0);

    if (showRegions) {
      REGIONS.forEach(r=>{
        const st = styleFor(r);
        const x = r.bbox[0]*img.width,  y = r.bbox[1]*img.height;
        const w = (r.bbox[2]-r.bbox[0])*img.width;
        const h = (r.bbox[3]-r.bbox[1])*img.height;
        const active = (sel===r.id) || (hov===r.id);

        ctx.fillStyle = st.fill;
        ctx.fillRect(x,y,w,h);
        ctx.strokeStyle = st.stroke;
        ctx.lineWidth = (active ? 3.5 : 1.6)/scale;
        ctx.strokeRect(x,y,w,h);

        if (active){
          const t = `${r.kind} · ${r.conf}%`;
          ctx.font = `${13/scale}px -apple-system,sans-serif`;
          const tw = ctx.measureText(t).width + 10/scale;
          const th = 18/scale;
          const ly = (y > th+2/scale) ? y-th-2/scale : y+h+2/scale;
          ctx.fillStyle = st.stroke;
          ctx.fillRect(x, ly, tw, th);
          ctx.fillStyle = '#fff';
          ctx.fillText(t, x+5/scale, ly+13/scale);
        }
      });
    }
    ctx.restore();
    document.getElementById('zlbl').textContent = Math.round(scale/fitScale*100)+'%';
  }

  function hit(mx,my){
    const px = (mx-ox)/scale, py = (my-oy)/scale;
    let best=null, bestA=Infinity;
    REGIONS.forEach(r=>{
      const x=r.bbox[0]*img.width, y=r.bbox[1]*img.height;
      const w=(r.bbox[2]-r.bbox[0])*img.width, h=(r.bbox[3]-r.bbox[1])*img.height;
      if (px>=x && px<=x+w && py>=y && py<=y+h){
        // Smallest containing region wins: nested boxes must stay selectable.
        const a=w*h; if (a<bestA){ bestA=a; best=r; }
      }
    });
    return best;
  }

  // ---- region list -------------------------------------------------------
  const list = document.getElementById('list');
  REGIONS.forEach(r=>{
    const st = styleFor(r);
    const el = document.createElement('div');
    el.className='item'; el.dataset.id=r.id;
    el.innerHTML = `<div class="top">
        <span class="tag" style="color:${st.stroke};border-color:${st.stroke};background:${st.fill}">
          ${r.kind}</span>
        <span class="conf">${r.conf}%${r.esc?' <span class="esc">◆</span>':''}</span>
      </div>
      <div class="snip">${(r.snip||r.notes||'—').replace(/</g,'&lt;')}</div>`;
    el.onclick = ()=> select(r.id);
    el.onmouseenter = ()=>{ hov=r.id; draw(); };
    el.onmouseleave = ()=>{ hov=null; draw(); };
    list.appendChild(el);
  });
  if (!REGIONS.length) list.innerHTML = '<div class="empty">No regions on this page</div>';

  function select(id){
    sel = (sel===id) ? null : id;
    document.querySelectorAll('.item').forEach(e=>
      e.classList.toggle('sel', e.dataset.id===sel));
    const r = REGIONS.find(x=>x.id===sel);
    const d = document.getElementById('detail');
    if (!r){ d.innerHTML='<div class="empty">Click a region to inspect it</div>'; draw(); return; }
    const bb = r.bbox.map(v=>v.toFixed(3)).join(', ');
    // `r.table` is pre-escaped, server-rendered HTML; `r.body` is raw text and
    // must be escaped here.
    const content = r.table
      ? r.table
      : (r.body ? `<div class="body">${r.body.replace(/</g,'&lt;')}</div>` : '');
    d.innerHTML = `<h4>${r.kind} <span class="conf">· ${r.conf}%</span></h4>
      <div class="meta">
        page <b>__PAGENO__</b> · category <b>${r.cat}</b> · status <b>${r.status}</b><br>
        bbox <b>[${bb}]</b><br>
        agent <b>${r.agent}</b>${r.esc?' · <span class="esc">escalated to vision</span>':''}
        ${r.notes?`<br><i>${r.notes.replace(/</g,'&lt;')}</i>`:''}
      </div>
      ${content}`;
    draw();
  }

  // ---- interaction -------------------------------------------------------
  cv.addEventListener('mousedown', e=>{ dragging=true; lx=e.offsetX; ly=e.offsetY;
                                        cv.classList.add('drag'); });
  window.addEventListener('mouseup', ()=>{ dragging=false; cv.classList.remove('drag'); });
  cv.addEventListener('mousemove', e=>{
    if (dragging){ ox+=e.offsetX-lx; oy+=e.offsetY-ly; lx=e.offsetX; ly=e.offsetY; draw(); return; }
    const r = hit(e.offsetX,e.offsetY);
    const id = r?r.id:null;
    if (id!==hov){ hov=id; cv.style.cursor = id?'pointer':'grab'; draw(); }
  });
  cv.addEventListener('click', e=>{
    const r = hit(e.offsetX,e.offsetY);
    if (r) select(r.id);
  });
  cv.addEventListener('wheel', e=>{
    e.preventDefault();
    // Zoom about the cursor, not the origin -- anything else feels broken.
    const f = e.deltaY<0 ? 1.12 : 1/1.12;
    const ns = Math.max(fitScale*0.4, Math.min(fitScale*8, scale*f));
    ox = e.offsetX - (e.offsetX-ox)*(ns/scale);
    oy = e.offsetY - (e.offsetY-oy)*(ns/scale);
    scale = ns; draw();
  }, {passive:false});

  const zoomAt = f => {
    const cx=cv.width/2, cy=cv.height/2;
    const ns = Math.max(fitScale*0.4, Math.min(fitScale*8, scale*f));
    ox = cx-(cx-ox)*(ns/scale); oy = cy-(cy-oy)*(ns/scale); scale=ns; draw();
  };
  document.getElementById('zin').onclick  = ()=>zoomAt(1.25);
  document.getElementById('zout').onclick = ()=>zoomAt(1/1.25);
  document.getElementById('fit').onclick  = fit;
  document.getElementById('one').onclick  = ()=>{
    const cx=cv.width/2, cy=cv.height/2, ns=1;
    ox=cx-(cx-ox)*(ns/scale); oy=cy-(cy-oy)*(ns/scale); scale=ns; draw();
  };
  document.getElementById('tog').onclick  = ()=>{ showRegions=!showRegions; draw(); };

  img.onload = ()=>{ resize(); fit(); };
  img.src = 'data:image/jpeg;base64,__IMG__';
  window.addEventListener('resize', ()=>{ resize(); });
})();
</script>
"""

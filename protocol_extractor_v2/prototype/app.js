const TITLES = {
  library: "Study Library",
  intake: "Intake",
  studio: "Studio",
  review: "Review",
  tables: "Tables",
  csr: "CSR Composer",
  export: "Package",
};

const REVIEW = [
  { page: 12, agent: "TableIntelligence", meta: "vision · bbox [0.06, 0.41, 0.88, 0.94] · 71%", label: "selected table" },
  { page: 47, agent: "OCR Consensus", meta: "scanned band 2 · bbox [0.08, 0.22, 0.92, 0.71] · 62%", label: "OCR band" },
  { page: 88, agent: "TableIntelligence", meta: "vision · merged first column · 74%", label: "merged-cell table" },
  { page: 101, agent: "DiagramIntelligence", meta: "CONSORT · 11 nodes · 10 edges · 68%", label: "flowchart" },
  { page: 140, agent: "TableIntelligence", meta: "continuation of p.139 · 79%", label: "continuation" },
  { page: 162, agent: "CaptionLinker", meta: "orphan caption · no figure in 0.08 · 58%", label: "orphan caption" },
  { page: 174, agent: "TextExtractor", meta: "U+F0B7 bullets · 81%", label: "damaged text" },
];

function $(sel, root = document) {
  return root.querySelector(sel);
}
function $all(sel, root = document) {
  return [...root.querySelectorAll(sel)];
}

function showScreen(id) {
  $all(".screen").forEach((el) => el.classList.toggle("on", el.id === `screen-${id}`));
  $all(".navlink").forEach((el) => el.classList.toggle("on", el.dataset.screen === id));
  $("#crumb-screen").textContent = TITLES[id] || id;
  history.replaceState(null, "", `#${id}`);
}

function bindNav() {
  document.body.addEventListener("click", (e) => {
    const go = e.target.closest("[data-screen]");
    if (!go || go.closest("select")) return;
    const id = go.dataset.screen;
    if (TITLES[id]) {
      e.preventDefault();
      showScreen(id);
    }
  });
}

function bindStudio() {
  const tabs = $("#result-tabs");
  if (!tabs) return;
  tabs.addEventListener("click", (e) => {
    const tab = e.target.closest(".tab");
    if (!tab) return;
    $all(".tab", tabs).forEach((t) => t.classList.toggle("on", t === tab));
    ["md", "json", "tbl", "reg"].forEach((id) => {
      $(`#pane-${id}`).classList.toggle("hidden", tab.dataset.pane !== id);
    });
  });

  $("#toggle-overlay")?.addEventListener("click", () => {
    $all("#pagecard .region").forEach((r) => r.classList.toggle("hidden"));
  });

  $("#studio-index")?.addEventListener("click", (e) => {
    const item = e.target.closest(".ol");
    if (!item) return;
    $all("#studio-index .ol").forEach((x) => x.classList.toggle("on", x === item));
    $("#page-label").textContent = `Page ${item.dataset.page} of 186`;
  });

  $("#pagecard")?.addEventListener("click", (e) => {
    const region = e.target.closest(".region");
    if (!region) return;
    $all("#pagecard .region").forEach((r) => r.classList.toggle("sel", r === region));
    if (region.dataset.openTab) {
      const tab = $(`.tab[data-pane="${region.dataset.openTab}"]`);
      tab?.click();
    }
  });
}

function bindReview() {
  const queue = $("#queue");
  if (!queue) return;

  const select = (btn) => {
    $all(".qitem", queue).forEach((x) => x.classList.toggle("on", x === btn));
    const item = REVIEW[Number(btn.dataset.id)] || REVIEW[0];
    $("#rev-page").textContent = `Page ${item.page} · region crop`;
    $("#ins-agent").textContent = item.agent;
    $("#ins-meta").textContent = item.meta;
    $("#rev-region").textContent = item.label;
  };

  queue.addEventListener("click", (e) => {
    const item = e.target.closest(".qitem");
    if (item) select(item);
  });

  const resolve = () => {
    const on = $(".qitem.on", queue);
    if (!on) return;
    const next = on.nextElementSibling || on.previousElementSibling;
    on.remove();
    if (next) select(next);
    const n = $all(".qitem", queue).length;
    $("#q-count").textContent = `${n} open`;
    $("#review-badge").textContent = String(n);
    $("#rev-chip").textContent = n ? `Review ${n}` : "Review 0";
    if (!n) {
      $("#review-badge").style.display = "none";
      $("#rev-chip").classList.remove("warn");
      $("#rev-chip").textContent = "Ready";
    }
  };

  $("#btn-accept")?.addEventListener("click", resolve);
  $("#btn-fail")?.addEventListener("click", resolve);
  $("#btn-edit")?.addEventListener("click", () => showScreen("tables"));

  document.addEventListener("keydown", (e) => {
    if (!$("#screen-review").classList.contains("on")) return;
    if (e.target.closest("input, textarea, [contenteditable]")) return;
    const items = $all(".qitem", queue);
    const i = items.findIndex((x) => x.classList.contains("on"));
    if (e.key === "j" && items[i + 1]) select(items[i + 1]);
    if (e.key === "k" && items[i - 1]) select(items[i - 1]);
    if (e.key === "a") resolve();
    if (e.key === "e") showScreen("tables");
  });
}

function bindTables() {
  const list = $("#tbl-list");
  const filters = $("#tbl-filters");
  if (!list || !filters) return;

  filters.addEventListener("click", (e) => {
    const tab = e.target.closest(".tab");
    if (!tab) return;
    $all(".tab", filters).forEach((t) => t.classList.toggle("on", t === tab));
    const f = tab.dataset.filter;
    $all(".qitem", list).forEach((item) => {
      const tags = item.dataset.filter || "";
      item.style.display = f === "all" || tags.includes(f) ? "" : "none";
    });
  });

  list.addEventListener("click", (e) => {
    const item = e.target.closest(".qitem");
    if (!item) return;
    $all(".qitem", list).forEach((x) => x.classList.toggle("on", x === item));
  });
}

function bindCsr() {
  const outline = $("#csr-outline");
  if (!outline) return;
  const map = { title: "csr-title", pop: "csr-pop", "95": "csr-95" };
  outline.addEventListener("click", (e) => {
    const item = e.target.closest(".olcsr");
    if (!item) return;
    $all(".olcsr", outline).forEach((x) => x.classList.toggle("on", x === item));
    const target = map[item.dataset.sec] || "csr-title";
    ["csr-title", "csr-pop", "csr-95"].forEach((id) => {
      $(`#${id}`).classList.toggle("hidden", id !== target);
    });
  });
}

function bindIntake() {
  $("#extract-btn")?.addEventListener("click", () => showScreen("review"));
}

const hash = location.hash.slice(1);
bindNav();
bindStudio();
bindReview();
bindTables();
bindCsr();
bindIntake();
showScreen(TITLES[hash] ? hash : "studio");

/* PixelPipe web client: no build step, no dependencies. Text is always set with textContent;
   styles are only set through the CSSOM (the page ships a strict Content-Security-Policy). */
"use strict";
const $ = (id) => document.getElementById(id);
const SVGNS = "http://www.w3.org/2000/svg";
const MAX_BYTES = 10 * 1024 * 1024;
const TYPES = { jpg: "image/jpeg", jpeg: "image/jpeg", png: "image/png", webp: "image/webp" };
const HISTORY_POINTS = 60;      // 60 samples x 3 s = the last 3 minutes
let code = sessionStorage.getItem("pp_code") || "";
const pending = new Map();      // folder -> {st, bar, started}
const history = [];             // live samples for the chart
const progress = { sent: false, saw: false, opened: false };
let galleryTimer = null, lastKey = "", lastRender = 0, lastDone = 0, lastSend = 0, lastStatus = null;

/* ---------- helpers ---------- */
function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") el.className = v; else if (k === "text") el.textContent = v; else el.setAttribute(k, v);
  }
  el.append(...kids.filter((x) => x !== null && x !== undefined));
  return el;
}
function svg(tag, attrs = {}) {
  const el = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  return el;
}
const fmtBytes = (n) => n == null ? "?" : n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(1)} KB` : n < 1073741824 ? `${(n / 1048576).toFixed(2)} MB` : `${(n / 1073741824).toFixed(2)} GB`;
const fmtRes = (w, hgt) => (w && hgt) ? `${w} × ${hgt}` : "?";
// 99.5% must not read as "100%": keep one decimal at the very top end
const smaller = (before, after) => {
  const v = (1 - after / before) * 100;
  return v >= 99 ? `${Math.min(99.9, v).toFixed(1)}%` : `${Math.max(0, Math.round(v))}%`;
};
const variant = (img, size) => img.variants.find((v) => v.size === size);
const clock = (iso) => iso ? new Date(iso).toLocaleTimeString() : "?";

function toast(msg) {
  const t = $("toast"); t.textContent = msg; t.classList.add("show");
  clearTimeout(toast.h); toast.h = setTimeout(() => t.classList.remove("show"), 3500);
}

async function api(path, opts = {}) {
  const res = await fetch(path, { ...opts, headers: { "x-demo-code": code, "content-type": "application/json" } });
  if (res.status === 401) { lock(true); throw new Error("Invalid access code"); }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

function lock(locked) {
  $("lockNote").hidden = !locked;
  document.querySelectorAll("main .panel").forEach((p) => { p.style.opacity = locked ? 0.45 : 1; });
  if (locked) sessionStorage.removeItem("pp_code");
}

/* ---------- theme ---------- */
const root = document.documentElement;
try { const saved = localStorage.getItem("pp_theme"); if (saved) root.dataset.theme = saved; } catch (e) { /* storage may be blocked */ }
$("themeBtn").addEventListener("click", () => {
  const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  root.dataset.theme = dark ? "light" : "dark";
  try { localStorage.setItem("pp_theme", root.dataset.theme); } catch (e) { /* ignore */ }
});

$("codeForm").addEventListener("submit", (e) => {
  e.preventDefault(); code = $("code").value.trim(); sessionStorage.setItem("pp_code", code);
  $("code").value = ""; lock(false); refreshStatus(); loadGallery(); loadSummary();
});

/* ---------- guided demo ---------- */
function updateSteps() {
  $("g1").classList.toggle("done", progress.sent);
  $("g2").classList.toggle("done", progress.saw);
  $("g3").classList.toggle("done", progress.opened);
}

/* ---------- live status, pipeline diagram and chart ---------- */
function drawChart() {
  const el = $("chart"); el.replaceChildren();
  const W = 640, H = 150, P = 10, n = history.length;
  for (let i = 0; i < 4; i++) {
    const y = P + (i / 3) * (H - 2 * P);
    const line = svg("line", { x1: P, x2: W - P, y1: y, y2: y, "vector-effect": "non-scaling-stroke" });
    line.style.stroke = "var(--line)"; el.append(line);
  }
  if (n < 2) return;
  const peak = Math.max(10, ...history.map((p) => p.waiting + p.inFlight));
  const x = (i) => P + ((i + HISTORY_POINTS - n) / (HISTORY_POINTS - 1)) * (W - 2 * P);
  const yQ = (v) => H - P - (v / peak) * (H - 2 * P);
  const yW = (v) => H - P - (Math.min(v, 10) / 10) * (H - 2 * P);
  let area = `M ${x(0)} ${H - P}`;
  history.forEach((p, i) => { area += ` L ${x(i)} ${yQ(p.waiting + p.inFlight)}`; });
  area += ` L ${x(n - 1)} ${H - P} Z`;
  const fill = svg("path", { d: area }); fill.style.fill = "var(--brand2)"; fill.style.fillOpacity = "0.28"; fill.style.stroke = "var(--brand2)";
  fill.setAttribute("vector-effect", "non-scaling-stroke"); el.append(fill);
  let step = "";
  history.forEach((p, i) => { step += (i === 0 ? "M" : ` L ${x(i)} ${yW(history[i - 1].running)} L`) + ` ${x(i)} ${yW(p.running)}`; });
  const stepEl = svg("path", { d: step, fill: "none", "stroke-width": "2.5", "vector-effect": "non-scaling-stroke" });
  stepEl.style.stroke = "var(--brand)"; el.append(stepEl);
  $("chMaxQ").textContent = `(peak ${peak})`;
}

function paintStatus(s) {
  const waiting = s.queue.waiting, flight = s.queue.inFlight, running = s.workers.running;
  $("sWaiting").textContent = waiting; $("sFlight").textContent = flight;
  $("sFailed").textContent = s.queue.failed; $("sRun").textContent = running; $("sDes").textContent = s.workers.desired;
  $("workerBar").style.width = Math.min(100, (running / 10) * 100) + "%";
  $("sFailed").style.color = s.queue.failed > 0 ? "var(--bad)" : "";
  $("dlqDot").classList.toggle("bad", s.queue.failed > 0);
  $("liveAge").textContent = "updated " + new Date(s.time).toLocaleTimeString();
  const busy = waiting + flight > 0, now = Date.now();
  $("stUpload").classList.toggle("on", now - lastSend < 8000);
  $("stQueue").classList.toggle("on", busy);
  $("stWorkers").classList.toggle("on", flight > 0 || (waiting > 0 && running > 0));
  $("stStore").classList.toggle("on", now - lastDone < 8000);
  $("ar1").classList.toggle("on", waiting > 0 || now - lastSend < 8000);
  $("ar2").classList.toggle("on", busy && running > 0);
  $("ar3").classList.toggle("on", flight > 0);
  history.push({ waiting, inFlight: flight, running }); if (history.length > HISTORY_POINTS) history.shift();
  drawChart();
  if (progress.sent && (busy || running > 0)) progress.saw = true;
  updateSteps();
}

async function refreshStatus() {
  if (!code) return lock(true);
  try { lastStatus = await api("/api/status"); paintStatus(lastStatus); } catch (err) { $("liveAge").textContent = err.message; }
}

/* ---------- lifetime totals ---------- */
async function loadSummary() {
  if (!code) return;
  try {
    const s = await api("/api/summary");
    $("tImages").textContent = s.images; $("sStored").textContent = `${s.images} stored`;
    if (s.detailed > 0) {
      $("tIn").textContent = fmtBytes(s.originalBytes); $("tOut").textContent = fmtBytes(s.outputBytes);
      $("tSaved").textContent = smaller(s.originalBytes, s.outputBytes); $("tGps").textContent = s.gpsRemoved;
      $("tAvg").textContent = `${Math.round(s.processingMs / s.detailed)} ms`;
    }
  } catch (err) { /* the status line reports auth problems */ }
}

/* ---------- gallery ---------- */
function card(img) {
  const o = img.original, t = variant(img, 400);
  const cap = h("figcaption", {}, h("b", { text: img.name }));
  if (o && t) {
    cap.append(
      h("span", { class: "dims", text: `${fmtRes(o.width, o.height)} · ${fmtBytes(o.bytes)}` }),
      h("span", { class: "dims to", text: `→ ${fmtRes(t.width, t.height)} · ${fmtBytes(t.bytes)}` }),
      h("span", { class: "pill", text: `-${smaller(o.bytes, t.bytes)}` }));
    if (img.exif && img.exif.gps) cap.append(h("span", { class: "badge", text: "GPS location removed" }));
  }
  const fig = h("figure", { tabindex: "0", role: "button", "aria-label": `Compare ${img.name}` },
    h("img", { src: img.thumb, alt: img.name, loading: "lazy" }), cap);
  const open = () => openCompare(img);
  fig.addEventListener("click", open);
  fig.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } });
  return fig;
}

async function loadGallery() {
  if (!code) return;
  try {
    const { images } = await api("/api/images?limit=12");
    const key = images.map((i) => i.id + (i.original ? "+" : "-")).join("|");
    $("gCount").textContent = images.length ? `${images.length} newest, click one to compare` : "";
    $("empty").hidden = images.length > 0;
    if (key !== lastKey || Date.now() - lastRender > 10 * 60 * 1000) {   // signed links last 15 min
      lastKey = key; lastRender = Date.now(); $("gallery").replaceChildren(...images.map(card));
    }
    let finished = false;
    for (const img of images) {
      const p = pending.get(img.folder);
      if (p) { finish(p, img); pending.delete(img.folder); finished = true; }
    }
    if (finished) { lastDone = Date.now(); loadSummary(); }
  } catch (err) { /* the status line reports auth problems */ }
}

/* ---------- before / after comparison ---------- */
function removedList(exif) {
  const items = [];
  if (exif.gps) items.push("GPS location");
  if (exif.camera) items.push(`camera model (${exif.camera})`);
  if (exif.taken) items.push(`capture time (${exif.taken})`);
  if (!items.length && exif.found) items.push("other EXIF metadata");
  return items;
}

function slider(o, big) {
  const wrap = h("div", { class: "slider" });
  wrap.style.aspectRatio = `${o.width} / ${o.height}`;
  const after = h("img", { src: big.url, alt: `${big.size} px version` });
  const before = h("img", { src: o.url, alt: "original", class: "before" });
  const handle = h("div", { class: "handle" });
  const loading = h("div", { class: "loading", text: `Loading the original (${fmtBytes(o.bytes)})…` });
  before.addEventListener("load", () => loading.remove());
  before.addEventListener("error", () => { loading.textContent = "Could not load the original: reload the page."; });
  const range = h("input", { type: "range", min: "0", max: "100", value: "50", "aria-label": "Drag to compare the original with the 800 px version" });
  const set = (v) => { before.style.clipPath = `inset(0 ${100 - v}% 0 0)`; handle.style.left = v + "%"; };
  range.addEventListener("input", () => set(+range.value)); set(50);
  wrap.append(after, before, handle, h("span", { class: "lab l", text: `Original ${fmtBytes(o.bytes)}` }),
    h("span", { class: "lab r", text: `${big.size} px WebP ${fmtBytes(big.bytes)}` }), loading, range);
  return wrap;
}

function pane(title, src, alt, rows) {
  return h("section", { class: "pane" }, h("h4", { text: title }), h("img", { src, alt, loading: "lazy" }),
    h("dl", {}, ...rows.flatMap(([k, v]) => [h("dt", { text: k }), h("dd", { text: v })])));
}

function openCompare(img) {
  const out = $("cmp"); out.replaceChildren(h("h3", { text: img.name }));
  const o = img.original;
  if (!o) {
    out.append(h("p", { class: "hint", text: "This image was processed by an earlier worker version, so the original details were not recorded. Upload it again to see the full comparison." }),
      h("img", { src: img.full, alt: img.name, class: "solo" }));
    $("viewer").showModal(); return;
  }
  progress.opened = true; updateSteps();
  const big = variant(img, 800) || img.variants[img.variants.length - 1];
  const total = img.variants.reduce((a, v) => a + v.bytes, 0);
  const removed = removedList(img.exif);
  const megapixels = ((o.width * o.height) / 1e6).toFixed(1);

  out.append(h("p", { class: "sub", text: `Uploaded ${clock(img.uploadedAt)} · resized by worker ${img.worker}` }));
  out.append(h("div", { class: "chips" },
    ...(removed.length ? removed.map((r) => h("span", { class: "chip good", text: `Removed: ${r}` })) : [h("span", { class: "chip", text: "No private metadata in this file" })]),
    h("span", { class: "chip", text: `${o.format || "image"} → WebP` }),
    h("span", { class: "chip good", text: `${smaller(o.bytes, total)} smaller in total` })));
  out.append(h("div", { class: "kpis" },
    h("div", { class: "kpi" }, h("span", { class: "k", text: "Original" }), h("b", { text: fmtRes(o.width, o.height) })),
    h("div", { class: "kpi" }, h("span", { class: "k", text: "Original file" }), h("b", { text: fmtBytes(o.bytes) })),
    h("div", { class: "kpi" }, h("span", { class: "k", text: `All ${img.variants.length} outputs` }), h("b", { text: fmtBytes(total) })),
    h("div", { class: "kpi good" }, h("span", { class: "k", text: "Saved" }), h("b", { text: smaller(o.bytes, total) }))));

  out.append(slider(o, big));

  out.append(h("details", {}, h("summary", { text: "Compare side by side" }), h("div", { class: "ba" },
    pane("BEFORE: the original upload", o.url, "original", [
      ["Resolution", `${fmtRes(o.width, o.height)} (${megapixels} MP)`], ["File size", fmtBytes(o.bytes)], ["Format", o.format || "?"]]),
    pane(`AFTER: the ${big.size} px version`, big.url, `${big.size} px version`, [
      ["Resolution", fmtRes(big.width, big.height)], ["File size", `${fmtBytes(big.bytes)} (${smaller(o.bytes, big.bytes)} smaller)`], ["Format", "WebP"]]))));

  out.append(h("h4", { text: "All outputs at their true pixel size (scaled down only if the window is narrower)" }),
    h("div", { class: "true" }, ...img.variants.map((v) => h("figure", {},
      h("img", { src: v.url, width: v.width, alt: `${v.size} px version` }),
      h("figcaption", {}, `${v.size} px: ${fmtRes(v.width, v.height)} · ${fmtBytes(v.bytes)} `,
        h("a", { href: v.url, target: "_blank", rel: "noopener", text: "open" }))))));

  const rows = [["Original", o.bytes], ...img.variants.map((v) => [`${v.size} px`, v.bytes])];
  out.append(h("h4", { text: "File size" }), h("div", { class: "bars" }, ...rows.map(([label, n]) => {
    const fill = h("i"); fill.style.width = Math.max(0.8, (n / o.bytes) * 100) + "%";
    return h("div", { class: "barrow" }, h("span", { text: label }), h("div", { class: "track" }, fill), h("em", { text: fmtBytes(n) }));
  })));

  if (img.totalSeconds != null) {
    const wait = Math.max(0, img.totalSeconds - Math.ceil(img.processingMs / 1000));
    out.append(h("h4", { text: "Journey of this image" }), h("ol", { class: "journey" },
      h("li", {}, h("b", { text: "1. Uploaded" }), h("em", { text: clock(img.uploadedAt) }), h("span", { text: "direct to S3, event sent to SQS" })),
      h("li", {}, h("b", { text: "2. Waited in the queue" }), h("em", { text: `~${wait} s` }), h("span", { text: "includes any worker start-up" })),
      h("li", {}, h("b", { text: "3. Resized by a worker" }), h("em", { text: `${img.processingMs} ms` }), h("span", { text: "3 sizes, EXIF dropped" })),
      h("li", {}, h("b", { text: "4. Stored" }), h("em", { text: `${img.totalSeconds} s total` }), h("span", { text: "S3 + DynamoDB record" }))));
  }

  const facts = [
    removed.length ? `Privacy: removed from every output: ${removed.join(", ")}.` : "Privacy: no EXIF metadata was embedded in this file; the outputs carry none either.",
    `Total: ${fmtBytes(total)} for all ${img.variants.length} sizes vs ${fmtBytes(o.bytes)} original (${smaller(o.bytes, total)} smaller).`,
    `Work done: ${o.format || "image"} → WebP (quality 80), rotation applied, never upscaled.`,
    `Speed: resized in ${img.processingMs} ms by worker ${img.worker}` + (img.totalSeconds != null ? `; ${img.totalSeconds} s from upload to ready (includes queueing and any worker start-up).` : "."),
  ];
  out.append(h("ul", { class: "facts" }, ...facts.map((f) => h("li", { text: f }))));
  $("viewer").showModal();
}
$("viewerClose").addEventListener("click", () => $("viewer").close());
$("viewer").addEventListener("click", (e) => { if (e.target === $("viewer")) $("viewer").close(); });

function watchGallery() {
  clearInterval(galleryTimer);
  let ticks = 0;
  galleryTimer = setInterval(() => { loadGallery(); if (++ticks > 60 || pending.size === 0) clearInterval(galleryTimer); }, 4000);
}

/* ---------- upload ---------- */
function markSent() { progress.sent = true; lastSend = Date.now(); updateSteps(); }

function finish(p, img) {
  const secs = Math.round((Date.now() - p.started) / 1000);
  const o = img.original, t = variant(img, 400);
  p.st.textContent = o && t
    ? `done in ${secs}s · ${fmtRes(o.width, o.height)} ${fmtBytes(o.bytes)} → ${fmtRes(t.width, t.height)} ${fmtBytes(t.bytes)} (${smaller(o.bytes, t.bytes)} smaller)`
    : `processed in ${secs}s`;
  p.st.className = "st ok"; p.bar.remove();
}

function addRow(name) {
  const li = h("li", {});
  const st = h("span", { class: "st", text: "starting…" });
  const bar = h("progress", { max: "100", value: "0" });
  li.append(h("span", { class: "nm", text: name }), st, bar); $("uploads").prepend(li);
  return { li, st, bar };
}

async function uploadOne(file) {
  const row = addRow(file.name);
  const ext = (file.name.split(".").pop() || "").toLowerCase();
  const fail = (m) => { row.st.textContent = m; row.st.className = "st err"; row.bar.remove(); };
  if (!TYPES[ext]) return fail("not a JPG, PNG or WebP image");
  if (file.size > MAX_BYTES) return fail("larger than 10 MB");
  try {
    const sig = await api("/api/upload-url", { method: "POST",
      body: JSON.stringify({ filename: file.name, contentType: TYPES[ext], size: file.size }) });
    await new Promise((resolve, reject) => {
      const form = new FormData();
      Object.entries(sig.fields).forEach(([k, v]) => form.append(k, v));
      form.append("file", file);                       // the file must be the last field
      const xhr = new XMLHttpRequest(); xhr.open("POST", sig.url);
      xhr.upload.onprogress = (e) => { if (e.lengthComputable) { row.bar.value = (e.loaded / e.total) * 100; row.st.textContent = "uploading…"; } };
      xhr.onload = () => (xhr.status === 204 || xhr.status === 200 || xhr.status === 201) ? resolve() : reject(new Error(`upload rejected (${xhr.status})`));
      xhr.onerror = () => reject(new Error("network error during upload"));
      xhr.send(form);
    });
    row.st.textContent = "queued, waiting for a worker…"; row.bar.removeAttribute("value");
    pending.set(sig.key.split("/")[1], { ...row, started: Date.now() });
    markSent(); watchGallery(); refreshStatus();
  } catch (err) { fail(err.message); }
}

function handleFiles(files) { if (!code) return lock(true); [...files].slice(0, 20).forEach(uploadOne); }
$("file").addEventListener("change", (e) => { handleFiles(e.target.files); e.target.value = ""; });
const drop = $("drop");
["dragenter", "dragover"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); }));
["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
drop.addEventListener("drop", (e) => handleFiles(e.dataTransfer.files));
drop.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); $("file").click(); } });

/* ---------- sample photo (carries GPS + camera EXIF) and burst ---------- */
async function sendSample() {
  if (!code) return lock(true);
  const buttons = [$("sampleBtn"), $("heroSample")]; buttons.forEach((b) => { b.disabled = true; });
  try {
    const r = await api("/api/sample", { method: "POST", body: "{}" });
    const row = addRow("Marina_Bay_4000x3000.jpg (sample, 2.9 MB with GPS)");
    row.st.textContent = "queued, waiting for a worker…"; row.bar.removeAttribute("value");
    pending.set(r.key.split("/")[1], { ...row, started: Date.now() });
    markSent(); watchGallery(); refreshStatus();
    toast("Sample photo sent. Watch the pipeline above.");
  } catch (err) { toast(err.message); } finally { setTimeout(() => buttons.forEach((b) => { b.disabled = false; }), 2500); }
}
async function sendBurst(count) {
  if (!code) return lock(true);
  const buttons = [$("burstBtn"), $("heroBurst")]; buttons.forEach((b) => { b.disabled = true; });
  try {
    const r = await api("/api/burst", { method: "POST", body: JSON.stringify({ count }) });
    markSent(); toast(`Sent ${r.sent} images. Watch the workers scale up.`); refreshStatus();
    document.getElementById("pipeline").scrollIntoView({ behavior: "smooth" });
  } catch (err) { toast(err.message); } finally { setTimeout(() => buttons.forEach((b) => { b.disabled = false; }), 2500); }
}
$("sampleBtn").addEventListener("click", sendSample);
$("heroSample").addEventListener("click", sendSample);
$("burstRange").addEventListener("input", (e) => { $("burstN").textContent = e.target.value; });
$("burstBtn").addEventListener("click", () => sendBurst(+$("burstRange").value));
$("heroBurst").addEventListener("click", () => sendBurst(500));

/* ---------- start ---------- */
lock(!code);
refreshStatus(); loadGallery(); loadSummary();
setInterval(refreshStatus, 3000);
setInterval(loadGallery, 15000);
setInterval(loadSummary, 20000);

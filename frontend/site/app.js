/* PixelPipe web client: no build step, no dependencies. Text is always set with textContent. */
"use strict";
const $ = (id) => document.getElementById(id);
const MAX_BYTES = 10 * 1024 * 1024;
const TYPES = { jpg: "image/jpeg", jpeg: "image/jpeg", png: "image/png", webp: "image/webp" };
let code = sessionStorage.getItem("pp_code") || "";
const pending = new Map();      // folder -> {st, bar, started}
let galleryTimer = null;
let lastKey = "";
let lastRender = 0;            // image links are signed for 15 minutes, so re-render before they expire

/* ---------- helpers ---------- */
function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") el.className = v; else if (k === "text") el.textContent = v; else el.setAttribute(k, v);
  }
  el.append(...kids.filter((x) => x !== null && x !== undefined));
  return el;
}
const fmtBytes = (n) => n == null ? "?" : n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1048576).toFixed(2)} MB`;
const fmtRes = (w, hgt) => (w && hgt) ? `${w} × ${hgt}` : "?";
// 99.5% must not read as "100%": keep one decimal at the very top end
const smaller = (before, after) => {
  const v = (1 - after / before) * 100;
  return v >= 99 ? `${Math.min(99.9, v).toFixed(1)}%` : `${Math.max(0, Math.round(v))}%`;
};
const variant = (img, size) => img.variants.find((v) => v.size === size);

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

$("codeForm").addEventListener("submit", (e) => {
  e.preventDefault(); code = $("code").value.trim(); sessionStorage.setItem("pp_code", code);
  $("code").value = ""; lock(false); refreshStatus(); loadGallery();
});

/* ---------- live status ---------- */
async function refreshStatus() {
  if (!code) return lock(true);
  try {
    const s = await api("/api/status");
    $("sWaiting").textContent = s.queue.waiting; $("sFlight").textContent = s.queue.inFlight;
    $("sFailed").textContent = s.queue.failed; $("sRun").textContent = s.workers.running;
    $("sDes").textContent = s.workers.desired;
    $("workerBar").style.width = Math.min(100, (s.workers.running / 10) * 100) + "%";
    $("sFailed").style.color = s.queue.failed > 0 ? "var(--bad)" : "";
    $("liveAge").textContent = "updated " + new Date(s.time).toLocaleTimeString();
  } catch (err) { $("liveAge").textContent = err.message; }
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
    if (key !== lastKey || Date.now() - lastRender > 10 * 60 * 1000) {
      lastKey = key; lastRender = Date.now(); $("gallery").replaceChildren(...images.map(card));
    }
    for (const img of images) {
      const p = pending.get(img.folder);
      if (p) { finish(p, img); pending.delete(img.folder); }
    }
  } catch (err) { /* the status line reports auth problems */ }
}

/* ---------- before / after comparison ---------- */
function pane(title, src, alt, rows, loadingNote) {
  const img = h("img", { src, alt });
  const note = loadingNote ? h("p", { class: "hint", text: loadingNote }) : null;
  if (note) {
    img.addEventListener("load", () => note.remove());
    img.addEventListener("error", () => { note.textContent = "Could not load the original: the link may have expired, reload the page."; });
  }
  return h("section", { class: "pane" }, h("h4", { text: title }), img, note,
    h("dl", {}, ...rows.flatMap(([k, v]) => [h("dt", { text: k }), h("dd", { text: v })])));
}

function removedList(exif) {
  const items = [];
  if (exif.gps) items.push("GPS location");
  if (exif.camera) items.push(`camera model (${exif.camera})`);
  if (exif.taken) items.push(`capture time (${exif.taken})`);
  if (!items.length && exif.found) items.push("other EXIF metadata");
  return items;
}

function openCompare(img) {
  const root = $("cmp"); root.replaceChildren(h("h3", { text: img.name }));
  const o = img.original;
  if (!o) {
    root.append(h("p", { class: "hint", text: "This image was processed by an earlier worker version, so the original details were not recorded. Upload it again to see the full comparison." }),
      h("img", { src: img.full, alt: img.name, class: "solo" }));
    $("viewer").showModal(); return;
  }
  const big = variant(img, 800) || img.variants[img.variants.length - 1];
  const megapixels = ((o.width * o.height) / 1e6).toFixed(1);
  root.append(h("div", { class: "ba" },
    pane("BEFORE: the original upload", o.url, "original", [
      ["Resolution", `${fmtRes(o.width, o.height)} (${megapixels} MP)`], ["File size", fmtBytes(o.bytes)], ["Format", o.format || "?"]],
      `Loading the full-size original (${fmtBytes(o.bytes)})\u2026`),
    pane(`AFTER: the ${big.size} px version`, big.url, `${big.size} px version`, [
      ["Resolution", fmtRes(big.width, big.height)], ["File size", `${fmtBytes(big.bytes)} (${smaller(o.bytes, big.bytes)} smaller)`], ["Format", "WebP"]])));

  root.append(h("h4", { text: "All outputs, shown at their true pixel size (scaled down only if the window is narrower)" }),
    h("div", { class: "true" }, ...img.variants.map((v) => h("figure", {},
      h("img", { src: v.url, width: v.width, alt: `${v.size} px version` }),
      h("figcaption", { text: `${v.size} px: ${fmtRes(v.width, v.height)} · ${fmtBytes(v.bytes)}` })))));

  const rows = [["Original", o.bytes], ...img.variants.map((v) => [`${v.size} px`, v.bytes])];
  root.append(h("h4", { text: "File size" }), h("div", { class: "bars" }, ...rows.map(([label, n]) => {
    const fill = h("i"); fill.style.width = Math.max(0.8, (n / o.bytes) * 100) + "%";
    return h("div", { class: "barrow" }, h("span", { text: label }), h("div", { class: "track" }, fill), h("em", { text: fmtBytes(n) }));
  })));

  const total = img.variants.reduce((a, v) => a + v.bytes, 0);
  const removed = removedList(img.exif);
  const facts = [
    removed.length ? `Privacy: removed from every output: ${removed.join(", ")}.` : "Privacy: no EXIF metadata was embedded in this file; the outputs carry none either.",
    `Total: ${fmtBytes(total)} for all ${img.variants.length} sizes vs ${fmtBytes(o.bytes)} original (${smaller(o.bytes, total)} smaller).`,
    `Work done: ${o.format || "image"} → WebP (quality 80), rotation applied, never upscaled.`,
    `Speed: resized in ${img.processingMs} ms by worker ${img.worker}` + (img.totalSeconds != null ? `; ${img.totalSeconds} s from upload to ready (includes queueing and any worker start-up).` : "."),
  ];
  root.append(h("ul", { class: "facts" }, ...facts.map((f) => h("li", { text: f }))));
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
    watchGallery(); refreshStatus();
  } catch (err) { fail(err.message); }
}

function handleFiles(files) { if (!code) return lock(true); [...files].slice(0, 20).forEach(uploadOne); }
$("file").addEventListener("change", (e) => { handleFiles(e.target.files); e.target.value = ""; });
const drop = $("drop");
["dragenter", "dragover"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); }));
["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
drop.addEventListener("drop", (e) => handleFiles(e.dataTransfer.files));
drop.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); $("file").click(); } });

/* ---------- sample photo (carries GPS + camera EXIF) ---------- */
$("sampleBtn").addEventListener("click", async () => {
  if (!code) return lock(true);
  const btn = $("sampleBtn"); btn.disabled = true;
  try {
    const r = await api("/api/sample", { method: "POST", body: "{}" });
    const row = addRow("Marina_Bay_4000x3000.jpg (sample, 2.9 MB with GPS)");
    row.st.textContent = "queued, waiting for a worker…"; row.bar.removeAttribute("value");
    pending.set(r.key.split("/")[1], { ...row, started: Date.now() });
    watchGallery(); refreshStatus();
  } catch (err) { toast(err.message); } finally { setTimeout(() => { btn.disabled = false; }, 2500); }
});

/* ---------- burst demo ---------- */
$("burstRange").addEventListener("input", (e) => { $("burstN").textContent = e.target.value; });
$("burstBtn").addEventListener("click", async () => {
  if (!code) return lock(true);
  const btn = $("burstBtn"); btn.disabled = true;
  try {
    const r = await api("/api/burst", { method: "POST", body: JSON.stringify({ count: +$("burstRange").value }) });
    toast(`Sent ${r.sent} images. Watch the workers scale up.`); refreshStatus();
  } catch (err) { toast(err.message); } finally { setTimeout(() => { btn.disabled = false; }, 2500); }
});

/* ---------- start ---------- */
lock(!code);
refreshStatus(); loadGallery();
setInterval(refreshStatus, 3000);
setInterval(loadGallery, 15000);

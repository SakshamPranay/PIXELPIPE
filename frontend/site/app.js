/* PixelPipe web client: no build step, no dependencies. */
"use strict";
const $ = (id) => document.getElementById(id);
const MAX_BYTES = 10 * 1024 * 1024;
const TYPES = { jpg: "image/jpeg", jpeg: "image/jpeg", png: "image/png", webp: "image/webp" };
let code = sessionStorage.getItem("pp_code") || "";
let pending = new Map();        // folder -> {li, started}
let galleryTimer = null;
let lastIds = "";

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
  document.querySelectorAll("main .panel").forEach((p) => p.style.opacity = locked ? .45 : 1);
  if (locked) { sessionStorage.removeItem("pp_code"); }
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
async function loadGallery() {
  if (!code) return;
  try {
    const { images } = await api("/api/images?limit=24");
    const ids = images.map((i) => i.id).join("|");
    $("gCount").textContent = images.length ? `${images.length} newest` : "";
    $("empty").hidden = images.length > 0;
    if (ids !== lastIds) {
      lastIds = ids;
      $("gallery").replaceChildren(...images.map((img) => {
        const fig = document.createElement("figure");
        const el = document.createElement("img");
        el.src = img.thumb; el.alt = img.name; el.loading = "lazy";
        const cap = document.createElement("figcaption"); cap.textContent = img.name;
        fig.append(el, cap);
        fig.addEventListener("click", () => openViewer(img));
        return fig;
      }));
    }
    for (const img of images) {
      const p = pending.get(img.folder);
      if (p) { done(p, Math.round((Date.now() - p.started) / 1000)); pending.delete(img.folder); }
    }
  } catch (err) { /* status line reports auth problems */ }
}
function openViewer(img) {
  $("viewerImg").src = img.full; $("viewerImg").alt = img.name; $("viewer").showModal();
}
$("viewerClose").addEventListener("click", () => $("viewer").close());
$("viewer").addEventListener("click", (e) => { if (e.target === $("viewer")) $("viewer").close(); });

function watchGallery() {
  clearInterval(galleryTimer);
  let ticks = 0;
  galleryTimer = setInterval(() => { loadGallery(); if (++ticks > 60 || pending.size === 0) clearInterval(galleryTimer); }, 4000);
}

/* ---------- upload ---------- */
function done(p, secs) { p.st.textContent = `processed in ${secs}s`; p.st.className = "st ok"; p.bar.remove(); }

function addRow(name) {
  const li = document.createElement("li");
  const nm = document.createElement("span"); nm.className = "nm"; nm.textContent = name;
  const st = document.createElement("span"); st.className = "st"; st.textContent = "starting\u2026";
  const bar = document.createElement("progress"); bar.max = 100; bar.value = 0;
  li.append(nm, st, bar); $("uploads").prepend(li);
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
      xhr.upload.onprogress = (e) => { if (e.lengthComputable) { row.bar.value = (e.loaded / e.total) * 100; row.st.textContent = "uploading\u2026"; } };
      xhr.onload = () => (xhr.status === 204 || xhr.status === 200 || xhr.status === 201) ? resolve() : reject(new Error(`upload rejected (${xhr.status})`));
      xhr.onerror = () => reject(new Error("network error during upload"));
      xhr.send(form);
    });
    row.st.textContent = "queued, waiting for a worker\u2026"; row.bar.removeAttribute("value");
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

import { JSDOM } from "jsdom";
import fs from "node:fs";
const SITE = process.argv[2];
const html = fs.readFileSync(`${SITE}/index.html`, "utf8").replace(/<script src="app.js"><\/script>/, "");
const js = fs.readFileSync(`${SITE}/app.js`, "utf8");
let pass = 0, fail = 0;
const ok = (name, cond, extra = "") => { cond ? pass++ : fail++; console.log(`${cond ? "PASS" : "FAIL"}  ${name} ${cond ? "" : extra}`); };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const IMG = {
  id: "web/2026-abc/x", name: "x", folder: "2026-abc", modified: new Date().toISOString(),
  thumb: "https://s3/t400.webp", full: "https://s3/t800.webp",
  original: { width: 4000, height: 3000, bytes: 2900000, format: "JPEG", url: "https://s3/orig.jpg" },
  variants: [
    { size: 150, width: 150, height: 113, bytes: 3000, url: "https://s3/t150.webp" },
    { size: 400, width: 400, height: 300, bytes: 14000, url: "https://s3/t400.webp" },
    { size: 800, width: 800, height: 600, bytes: 52000, url: "https://s3/t800.webp" }],
  exif: { found: true, gps: true, camera: "Apple iPhone 15 Pro", taken: "2026:12:13 18:41:07" },
  processingMs: 412, worker: "3f2a9c1d", totalSeconds: 6,
};
const LEGACY = { id: "web/2026-old/o", name: "o", folder: "2026-old", modified: new Date().toISOString(),
  thumb: "https://s3/o4.webp", full: "https://s3/o8.webp", original: null,
  variants: [{ size: 400, width: null, height: null, bytes: 9000, url: "https://s3/o4.webp" }, { size: 800, width: null, height: null, bytes: 30000, url: "https://s3/o8.webp" }] };

async function boot({ code = "letmein", authOk = true, legacy = false } = {}) {
  const dom = new JSDOM(html, { runScripts: "outside-only", url: "https://app.test/", pretendToBeVisual: true });
  const w = dom.window; const calls = []; const uploads = [];
  let uploaded = false;
  w.sessionStorage.setItem("pp_code", code);
  w.matchMedia = () => ({ matches: false });
  w.Element.prototype.scrollIntoView = function () {};
  w.HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  w.HTMLDialogElement.prototype.close = function () { this.open = false; };
  w.fetch = async (path, opts = {}) => {
    calls.push({ path, headers: opts.headers, body: opts.body });
    const json = (status, body) => ({ status, ok: status < 400, json: async () => body });
    if (!authOk) return json(401, { error: "Invalid or missing access code." });
    if (path.startsWith("/api/status")) return json(200, { queue: { waiting: 12, inFlight: 3, failed: 1 }, workers: { running: 4, desired: 6, pending: 2 }, time: new Date().toISOString() });
    if (path.startsWith("/api/summary")) return json(200, { images: 42, detailed: 40, originalBytes: 104857600, outputBytes: 1048576, gpsRemoved: 7, processingMs: 20000, truncated: false });
    if (path.startsWith("/api/images")) return json(200, { images: legacy ? [LEGACY] : uploaded ? [IMG] : [] });
    if (path === "/api/sample") { uploaded = false; return json(200, { key: "web/2026-sample/Marina_Bay_4000x3000.jpg" }); }
    if (path === "/api/upload-url") return json(200, { url: "https://s3.test/post", fields: { key: "web/2026-abc/x.jpg", "Content-Type": "image/jpeg", policy: "p" }, key: "web/2026-abc/x.jpg" });
    if (path === "/api/burst") return json(200, { sent: JSON.parse(opts.body).count, batch: "b" });
    return json(404, {});
  };
  w.XMLHttpRequest = class {
    constructor() { this.upload = {}; }
    open(m, u) { this.method = m; this.url = u; }
    send(form) { uploads.push({ url: this.url, fields: [...form.keys()] }); setTimeout(() => { this.upload.onprogress?.({ lengthComputable: true, loaded: 5, total: 10 }); uploaded = true; this.status = 204; this.onload(); }, 10); }
  };
  w.eval(js);
  return { w, calls, uploads, doc: w.document };
}

// 1. unlocked: live status renders and the code header is sent
let t = await boot(); await sleep(150);
ok("status panel shows queue and workers", t.doc.getElementById("sWaiting").textContent === "12" && t.doc.getElementById("sFlight").textContent === "3" && t.doc.getElementById("sRun").textContent === "4" && t.doc.getElementById("sDes").textContent === "6");
ok("DLQ count highlighted when non-zero", t.doc.getElementById("sFailed").textContent === "1" && t.doc.getElementById("sFailed").style.color !== "");
ok("worker bar scales with running tasks", t.doc.getElementById("workerBar").style.width === "40%");
ok("every API call sends the access code", t.calls.length > 0 && t.calls.every((c) => c.headers["x-demo-code"] === "letmein"));
ok("lock banner hidden when a code is stored", t.doc.getElementById("lockNote").hidden === true);
ok("empty-gallery hint shown", t.doc.getElementById("empty").hidden === false);
ok("pipeline diagram lights up busy stages and flowing arrows", ["stQueue", "stWorkers", "ar2", "ar3"].every((id) => t.doc.getElementById(id).classList.contains("on")));
ok("lifetime tiles show totals, savings and averages", t.doc.getElementById("tImages").textContent === "42" && t.doc.getElementById("tIn").textContent === "100.00 MB" && t.doc.getElementById("tOut").textContent === "1.00 MB" && t.doc.getElementById("tSaved").textContent === "99.0%" && t.doc.getElementById("tGps").textContent === "7" && t.doc.getElementById("tAvg").textContent === "500 ms", t.doc.getElementById("tSaved").textContent);
ok("results stage shows the stored count", /42 stored/.test(t.doc.getElementById("sStored").textContent));
t.doc.getElementById("themeBtn").dispatchEvent(new t.w.Event("click"));
ok("theme toggle switches to dark and remembers it", t.doc.documentElement.dataset.theme === "dark" && t.w.localStorage.getItem("pp_theme") === "dark");

// 2. upload flow
const input = t.doc.getElementById("file");
const f = new t.w.File([new Uint8Array(1000)], "photo.jpg", { type: "image/jpeg" });
Object.defineProperty(input, "files", { value: [f], configurable: true });
input.dispatchEvent(new t.w.Event("change"));
await sleep(200);
ok("upload row created and queued", /queued|processed/.test(t.doc.getElementById("uploads").textContent), t.doc.getElementById("uploads").textContent);
ok("file is the LAST form field (S3 requirement)", t.uploads.length === 1 && t.uploads[0].fields.at(-1) === "file" && t.uploads[0].fields.includes("policy"), JSON.stringify(t.uploads));
await sleep(4500); // gallery poll runs every 4 s after an upload
ok("gallery shows the processed image", t.doc.querySelectorAll("#gallery figure").length === 1);
ok("live chart draws queue area and worker steps", t.doc.querySelectorAll("#chart path").length >= 2);
ok("guided demo ticks steps 1 and 2", t.doc.getElementById("g1").classList.contains("done") && t.doc.getElementById("g2").classList.contains("done"));
const rowText = t.doc.getElementById("uploads").textContent;
ok("upload row shows original -> thumbnail sizes", /done in/.test(rowText) && rowText.includes("4000 \u00d7 3000 2.77 MB") && rowText.includes("400 \u00d7 300 13.7 KB") && /99\.5% smaller/.test(rowText), rowText);
const capText = t.doc.querySelector("#gallery figcaption").textContent;
ok("gallery card shows original vs thumbnail resolution and size", capText.includes("4000 \u00d7 3000 \u00b7 2.77 MB") && capText.includes("\u2192 400 \u00d7 300 \u00b7 13.7 KB") && capText.includes("-99.5%") && capText.includes("GPS location removed"), capText);
t.doc.querySelector("#gallery figure").dispatchEvent(new t.w.Event("click"));
const cmp = t.doc.getElementById("cmp");
ok("click opens the before/after comparison dialog", t.doc.getElementById("viewer").open === true && /BEFORE/.test(cmp.textContent) && /AFTER/.test(cmp.textContent));
ok("comparison shows original resolution, megapixels and size", cmp.textContent.includes("4000 \u00d7 3000 (12.0 MP)") && cmp.textContent.includes("2.77 MB"));
ok("comparison lists all three outputs at true pixel size", cmp.querySelectorAll(".true img").length === 3 && cmp.querySelector(".true img").getAttribute("width") === "150" && cmp.textContent.includes("800 px: 800 \u00d7 600"));
ok("comparison shows original image and the 800 px image", cmp.querySelectorAll(".ba img").length === 2 && cmp.querySelector(".ba img").src.includes("orig.jpg"));
ok("privacy line names the removed GPS, camera and time", /removed from every output: GPS location, camera model \(Apple iPhone 15 Pro\), capture time/.test(cmp.textContent), cmp.textContent);
ok("shows worker timing and total savings", /resized in 412 ms by worker 3f2a9c1d; 6 s from upload/.test(cmp.textContent) && /for all 3 sizes vs 2.77 MB original/.test(cmp.textContent));
ok("size bars rendered for original and each output", cmp.querySelectorAll(".barrow").length === 4);
const range = cmp.querySelector(".slider input[type=range]");
ok("draggable before/after slider is present with both images", !!range && cmp.querySelectorAll(".slider img").length === 2 && cmp.querySelector(".slider .before").src.includes("orig.jpg"));
range.value = "30"; range.dispatchEvent(new t.w.Event("input"));
ok("dragging the slider reveals more of the 800 px image", cmp.querySelector(".slider .before").style.clipPath.includes("70%") && cmp.querySelector(".slider .handle").style.left === "30%", cmp.querySelector(".slider .before").style.clipPath);
ok("privacy chips and savings chip", [...cmp.querySelectorAll(".chip.good")].some((c) => c.textContent === "Removed: GPS location") && /smaller in total/.test(cmp.querySelector(".chips").textContent));
ok("KPI tiles show original, file size, outputs and saved", cmp.querySelectorAll(".kpi").length === 4 && cmp.querySelector(".kpi.good b").textContent.includes("%"));
ok("journey timeline lists upload, queue wait, resize, store", cmp.querySelectorAll(".journey li").length === 4 && /~5 s/.test(cmp.querySelector(".journey").textContent) && /412 ms/.test(cmp.querySelector(".journey").textContent), cmp.querySelector(".journey")?.textContent);
ok("guided demo ticks step 3 after opening a result", t.doc.getElementById("g3").classList.contains("done"));
t.doc.getElementById("sampleBtn").dispatchEvent(new t.w.Event("click")); await sleep(150);
ok("sample photo button calls the API and adds a row", t.calls.some((c) => c.path === "/api/sample") && /Marina_Bay_4000x3000/.test(t.doc.getElementById("uploads").textContent));

t.doc.getElementById("heroSample").dispatchEvent(new t.w.Event("click")); await sleep(120);
t.doc.getElementById("heroBurst").dispatchEvent(new t.w.Event("click")); await sleep(120);
ok("hero buttons start a sample and a 500-image burst", t.calls.filter((c) => c.path === "/api/sample").length >= 1 && t.calls.some((c) => c.path === "/api/burst" && JSON.parse(c.body).count === 500));

// 3. client-side validation
for (const [name, type, size] of [["doc.pdf", "application/pdf", 10], ["huge.png", "image/png", 11 * 1024 * 1024]]) {
  const bad = new t.w.File([new Uint8Array(size)], name, { type });
  Object.defineProperty(input, "files", { value: [bad], configurable: true });
  input.dispatchEvent(new t.w.Event("change")); await sleep(50);
}
const rows = t.doc.getElementById("uploads").textContent;
ok("rejects non-images and files over 10 MB before uploading", /not a JPG, PNG or WebP/.test(rows) && /larger than 10 MB/.test(rows) && t.uploads.length === 1);

// 4. burst
t.doc.getElementById("burstRange").value = "50"; t.doc.getElementById("burstRange").dispatchEvent(new t.w.Event("input"));
ok("burst slider updates the label", t.doc.getElementById("burstN").textContent === "50");
t.doc.getElementById("burstBtn").dispatchEvent(new t.w.Event("click")); await sleep(150);
ok("burst sends the chosen count and confirms", t.calls.some((c) => c.path === "/api/burst" && JSON.parse(c.body).count === 50) && /Sent 50/.test(t.doc.getElementById("toast").textContent), t.doc.getElementById("toast").textContent);

// 4b. an image from an older worker (no original details) still opens
const old = await boot({ legacy: true }); await sleep(150);
old.doc.querySelector("#gallery figure").dispatchEvent(new old.w.Event("click"));
ok("older image without details shows a clear note instead of breaking", /earlier worker version/.test(old.doc.getElementById("cmp").textContent));

// 5. wrong code -> locked
const bad = await boot({ code: "wrong", authOk: false }); await sleep(150);
ok("wrong access code locks the page", bad.doc.getElementById("lockNote").hidden === false && bad.w.sessionStorage.getItem("pp_code") === null);

// 6. no code at all
const none = await boot({ code: "" }); await sleep(100);
ok("no stored code shows the lock banner and makes no API calls", none.doc.getElementById("lockNote").hidden === false && none.calls.length === 0);

console.log(`\n${pass}/${pass + fail} UI checks passed`);
process.exit(fail ? 1 : 0);

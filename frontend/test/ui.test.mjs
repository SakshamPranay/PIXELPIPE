import { JSDOM } from "jsdom";
import fs from "node:fs";
const SITE = process.argv[2];
const html = fs.readFileSync(`${SITE}/index.html`, "utf8").replace(/<script src="app.js"><\/script>/, "");
const js = fs.readFileSync(`${SITE}/app.js`, "utf8");
let pass = 0, fail = 0;
const ok = (name, cond, extra = "") => { cond ? pass++ : fail++; console.log(`${cond ? "PASS" : "FAIL"}  ${name} ${cond ? "" : extra}`); };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function boot({ code = "letmein", authOk = true } = {}) {
  const dom = new JSDOM(html, { runScripts: "outside-only", url: "https://app.test/", pretendToBeVisual: true });
  const w = dom.window; const calls = []; const uploads = [];
  let uploaded = false;
  w.sessionStorage.setItem("pp_code", code);
  w.HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  w.HTMLDialogElement.prototype.close = function () { this.open = false; };
  w.fetch = async (path, opts = {}) => {
    calls.push({ path, headers: opts.headers, body: opts.body });
    const json = (status, body) => ({ status, ok: status < 400, json: async () => body });
    if (!authOk) return json(401, { error: "Invalid or missing access code." });
    if (path.startsWith("/api/status")) return json(200, { queue: { waiting: 12, inFlight: 3, failed: 1 }, workers: { running: 4, desired: 6, pending: 2 }, time: new Date().toISOString() });
    if (path.startsWith("/api/images")) return json(200, { images: uploaded ? [{ id: "web/2026-abc/x", name: "x", folder: "2026-abc", thumb: "https://s3/t.webp", full: "https://s3/f.webp", modified: new Date().toISOString() }] : [] });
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
ok("upload row marked processed", /processed in/.test(t.doc.getElementById("uploads").textContent), t.doc.getElementById("uploads").textContent);
t.doc.querySelector("#gallery figure").dispatchEvent(new t.w.Event("click"));
ok("clicking a thumbnail opens the large view", t.doc.getElementById("viewer").open === true && t.doc.getElementById("viewerImg").src.includes("f.webp"));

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

// 5. wrong code -> locked
const bad = await boot({ code: "wrong", authOk: false }); await sleep(150);
ok("wrong access code locks the page", bad.doc.getElementById("lockNote").hidden === false && bad.w.sessionStorage.getItem("pp_code") === null);

// 6. no code at all
const none = await boot({ code: "" }); await sleep(100);
ok("no stored code shows the lock banner and makes no API calls", none.doc.getElementById("lockNote").hidden === false && none.calls.length === 0);

console.log(`\n${pass}/${pass + fail} UI checks passed`);
process.exit(fail ? 1 : 0);

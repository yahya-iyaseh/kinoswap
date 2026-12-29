/* Kinoswap UI. Plain JS, no build step. Talks to server.py (same origin). */
"use strict";
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const FPS = 16;

// ---------- api ----------
async function call(path, body) {
  const r = await fetch(path, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const j = await r.json().catch(() => ({ error: `Unexpected reply (${r.status})` }));
  if (!r.ok || j.error) throw new Error(j.error || `Request failed (${r.status})`);
  return j;
}
async function upload(file) {
  const r = await fetch(`/api/upload?name=${encodeURIComponent(file.name)}`, { method: "PUT", body: file });
  const j = await r.json();
  if (!r.ok || j.error) throw new Error(j.error || "Upload failed");
  return j;
}
function toast(msg, err = false, ms = 4200) {
  const t = document.createElement("div");
  t.className = "toast" + (err ? " err" : ""); t.textContent = msg;
  if (err) t.prepend(Object.assign(document.createElement("b"), { textContent: "Couldn't do that. " }));
  t.setAttribute("role", err ? "alert" : "status");
  $("#toasts").append(t); if (ms) setTimeout(() => t.remove(), err ? ms + 3000 : ms);
  return t;
}
const fmtTime = s => `${Math.floor(s / 60)}:${(s % 60).toFixed(1).padStart(4, "0")}`;
const fmtDur = s => s >= 3600 ? `${Math.floor(s / 3600)} h ${Math.round(s % 3600 / 60)} min` : s >= 90 ? `${Math.round(s / 60)} min` : `${Math.max(1, Math.round(s))} s`;
const esc = t => String(t).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const clock = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const gb = b => (b / 1e9).toFixed(b < 1e9 ? 2 : 1) + " GB";

// ---------- state ----------
const S = {
  state: null, video: null, frame: null, points: [], mask: null, maskReq: 0, start: 0, frames: 33, res: "480p", fast: true, shape: "box",
  ref: null, refPoints: [], refBox: null, refHist: [], isoMode: "add", isoReq: 0, at: 0, cut: null, running: false, result: null, mode: "add", ai: null, lastArgs: null, autoRetried: false,
};
const segLen = () => S.frames / FPS;
// Taps belong to a frame: [x, y, include, t] (t = video time, on the 1/FPS grid). The shown frame is S.at, anywhere in the clip,
// so an object that only appears later can be tapped there; tracking then runs forward and backward from it.
const snap = t => Math.round(t * FPS) / FPS;
const onFrame = p => Math.abs((p[3] ?? S.at) - S.at) < 1e-3;
const here = () => S.points.filter(onFrame);
function fitWindow() {  // keep the shown frame inside the clip; taps left outside it move to the shown frame
  const end = S.start + Math.min(segLen(), S.video.duration) - 1 / FPS;
  S.at = snap(Math.min(Math.max(S.at, S.start), Math.max(S.start, end)));
  for (const p of S.points) if (p[3] < S.start - 1e-3 || p[3] > end + 1e-3) p[3] = S.at;
}

// ---------- tabs ----------
function show(view) {
  $$(".tab").forEach(t => { t.classList.toggle("active", t.dataset.view === view); t.toggleAttribute("aria-current", t.dataset.view === view); if (t.dataset.view === view) t.setAttribute("aria-current", "page"); });
  $$(".view").forEach(v => v.classList.toggle("active", v.id === "view-" + view));
  if (view === "library") loadLibrary();
  if (view === "models") loadModels();
  if (view === "system") loadSystem();
}
$$(".tab").forEach(t => t.onclick = () => show(t.dataset.view));
$("#enginePill").onclick = () => show("system");

// ---------- boot / engine status ----------
async function refreshState() {
  try {
    S.state = await call("/api/state");
  } catch { setEngine("bad", "App server stopped"); return; }
  const st = S.state; removerUI();
  setEngine(st.engine ? "ok" : "busy", st.engine ? "Engine ready" : "Starting engine…");
  $("#gate").classList.toggle("hidden", st.accepted);
  const needModels = st.missing.length > 0;
  const busyStage = !!S.video || !!S.result;  // a result opened from the Library also fills the stage
  $("#setupCard").classList.toggle("hidden", !needModels || busyStage);
  $("#videoDrop").classList.toggle("hidden", needModels || busyStage);
  fillModels(st.models, st.fit || {});
  $("#samLarge").disabled = !st.sam_large;
  $("#samLarge").closest(".switch").title = st.sam_large ? "" : "Install “Object selector · precise” in Models";
  $("#negative").value ||= st.negative;
  $("#ver").textContent = st.version;
  setAi(st.ai);
  updateGo();
}
function setEngine(kind, text) { $("#engineDot").className = "dot " + kind; $("#engineText").textContent = text; }
function fillModels(list, fit) {
  const sel = $("#model"), cur = sel.value;
  const note = { slow: " · slow on this Mac", no: " · too big for this Mac" };
  const label = n => (n.includes("14B") ? "Large · 14B" : "Small · 1.3B") + (n.endsWith(".gguf") ? " (4-bit)" : "") + (note[fit[n.includes("14B") ? "14B" : "1.3B"]] || "");
  const want = list.join("|") + JSON.stringify(fit);
  if (sel.dataset.list !== want) {
    sel.innerHTML = list.map(n => `<option value="${n}">${label(n)}</option>`).join("") || `<option value="">No swap model installed</option>`;
    sel.dataset.list = want;
    if (list.includes(cur)) sel.value = cur;
  }
}
setInterval(refreshState, 4000);

$("#acceptBtn").onclick = async () => { await call("/api/accept", {}); $("#gate").classList.add("hidden"); };

// ---------- video ----------
const video = $("#video"), overlay = $("#overlay"), ctx = overlay.getContext("2d");
async function setVideo(v) {
  S.video = v; S.points = []; S.mask = null; S.frame = null; S.result = null; S.start = 0; S.at = 0;
  $("#videoDrop").classList.add("hidden"); $("#setupCard").classList.add("hidden");
  $("#viewport").classList.remove("hidden"); $("#timeline").classList.remove("hidden");
  $("#replaceVideo").hidden = false;
  editMode();
  video.src = v.url;
  $("#clipMeta").textContent = `${v.w}×${v.h} · ${v.duration.toFixed(1)} s${v.audio ? " · sound" : ""}`;
  // longest clip that fits (a little short is fine: the server trims to what's there)
  const maxF = Math.floor(v.duration * FPS);
  $$("#lenSeg button").forEach(b => { b.disabled = +b.dataset.f > Math.max(17, maxF + 4); b.title = b.disabled ? `This video is only ${v.duration.toFixed(1)} s long` : b.dataset.tip || ""; });
  $$("#modeSeg button").forEach(b => b.disabled = false);
  if (S.frames > maxF + 4) pickLen([17, 33, 49, 81, 161].filter(f => f <= Math.max(17, maxF + 4)).pop());
  await new Promise(r => { if (video.readyState >= 1) r(); else video.onloadedmetadata = r; });
  video.currentTime = 0;
  layoutOverlay(); drawTrack(); loadStrip(); await grabFrame();
  updateGo(); estimate(); renderTabs();
}
async function loadStrip() {
  try {
    const r = await call("/api/strip", { video: S.video.path, n: 12 });
    $("#strip").innerHTML = r.urls.map(u => `<img src="${u}" alt="">`).join("");
  } catch { $("#strip").innerHTML = ""; }
}
async function grabFrame() {
  const r = await call("/api/frame", { video: S.video.path, t: S.at, res: S.res });
  S.frame = r;
  select();  // also sets the hint for this frame
}
function pickFile(accept) {
  return new Promise(res => { const i = document.createElement("input"); i.type = "file"; i.accept = accept; i.onchange = () => res(i.files[0]); i.click(); });
}
async function takeVideo(file) {
  if (!file) return;
  const t = toast("Preparing your video…", false, 0);  // stays up while HDR / large clips are converted
  try { await setVideo(await upload(file)); }
  catch (e) { toast(e.message, true); }
  finally { t.remove(); }
}
$("#videoInput").onchange = e => takeVideo(e.target.files[0]);
$("#replaceVideo").onclick = async () => takeVideo(await pickFile("video/*"));

// drag & drop anywhere on the stage: videos -> clip, images -> reference
for (const [el, kinds] of [[$(".stage-col"), "both"], [$("#imgDrop"), "image"]]) {
  el.addEventListener("dragover", e => { e.preventDefault(); (el.querySelector(".drop") || el).classList.add("over"); });
  el.addEventListener("dragleave", () => $$(".drop.over").forEach(d => d.classList.remove("over")));
  el.addEventListener("drop", e => {
    e.preventDefault(); $$(".drop.over").forEach(d => d.classList.remove("over"));
    const f = e.dataTransfer.files[0]; if (!f) return;
    if (f.type.startsWith("image/")) takeRef(f); else if (kinds === "both") takeVideo(f);
  });
}

// ---------- overlay: selection "lift" ----------
const maskCanvas = document.createElement("canvas"), ring = document.createElement("canvas");
let sweep = 0;
function layoutOverlay() {
  const r = video.getBoundingClientRect(), dpr = devicePixelRatio || 1;
  overlay.width = Math.round(r.width * dpr); overlay.height = Math.round(r.height * dpr);
  draw();
}
new ResizeObserver(layoutOverlay).observe(video);
function prepMask(img) {
  const w = overlay.width, h = overlay.height;
  if (!w || !h) return;  // stage hidden (result view); redone on the next resize
  maskCanvas.width = ring.width = w; maskCanvas.height = ring.height = h;
  const m = maskCanvas.getContext("2d"); m.clearRect(0, 0, w, h);
  m.drawImage(img, 0, 0, w, h);
  // mask image is white-on-black: turn black transparent
  const d = m.getImageData(0, 0, w, h), p = d.data;
  let x0 = w, y0 = h, x1 = -1, y1 = -1;
  for (let i = 0; i < p.length; i += 4) {
    if (p[i] > 127) { const x = (i >> 2) % w, y = (i >> 2) / w | 0; if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
    p[i + 3] = p[i]; p[i] = p[i + 1] = p[i + 2] = 255;
  }
  m.putImageData(d, 0, 0);
  S.maskBox = x1 >= 0 ? [x0, y0, x1, y1] : null;
  // outline ring = dilated mask minus mask
  const g = ring.getContext("2d"), k = Math.max(2, Math.round(w / 420));
  g.clearRect(0, 0, w, h);
  for (const [dx, dy] of [[k, 0], [-k, 0], [0, k], [0, -k], [k, k], [-k, -k], [k, -k], [-k, k]]) g.drawImage(maskCanvas, dx, dy);
  g.globalCompositeOperation = "destination-out"; g.drawImage(maskCanvas, 0, 0); g.globalCompositeOperation = "source-over";
}
function draw() {
  const w = overlay.width, h = overlay.height;
  ctx.clearRect(0, 0, w, h);
  if (!S.video || S.result || !video.paused) return;
  if (S.mask) {
    // dim everything else slightly, tint the subject, white lift outline with a soft yellow glow
    ctx.save(); ctx.fillStyle = "rgba(0,0,0,.28)"; ctx.fillRect(0, 0, w, h);
    ctx.globalCompositeOperation = "destination-out"; ctx.drawImage(maskCanvas, 0, 0); ctx.restore();
    ctx.save(); ctx.globalAlpha = .16; ctx.drawImage(tinted(maskCanvas, "#ffd60a"), 0, 0); ctx.restore();
    ctx.save(); ctx.shadowColor = "rgba(255,214,10,.9)"; ctx.shadowBlur = 14 * (devicePixelRatio || 1); ctx.drawImage(ring, 0, 0); ctx.restore();
    if (sweep > 0 && sweep < 1) {  // light sweep across the lifted subject
      const t = document.createElement("canvas"); t.width = w; t.height = h; const c = t.getContext("2d");
      const x = -w * .3 + sweep * w * 1.6, gr = c.createLinearGradient(x - w * .15, 0, x + w * .15, h * .3);
      gr.addColorStop(0, "rgba(255,255,255,0)"); gr.addColorStop(.5, "rgba(255,255,255,.55)"); gr.addColorStop(1, "rgba(255,255,255,0)");
      c.fillStyle = gr; c.fillRect(0, 0, w, h); c.globalCompositeOperation = "destination-in"; c.drawImage(maskCanvas, 0, 0);
      ctx.drawImage(t, 0, 0);
    }
    if (S.maskBox && (S.task === "remove" ? !S.state?.remover : S.shape === "box")) {  // free shape / remove: the whole box is regenerated
      const [x0, y0, x1, y1] = S.task === "remove" ? S.maskBox : fitBox(S.maskBox), dpr = devicePixelRatio || 1;
      ctx.save(); ctx.setLineDash([6 * dpr, 5 * dpr]); ctx.lineWidth = 1.5 * dpr; ctx.strokeStyle = "rgba(255,255,255,.85)";
      ctx.strokeRect(x0 - 6 * dpr, y0 - 6 * dpr, x1 - x0 + 12 * dpr, y1 - y0 + 12 * dpr); ctx.restore();
    }
  }
  const dpr = devicePixelRatio || 1;
  for (const [x, y, inc] of here()) {
    const cx = x * w, cy = y * h, r = 7 * dpr;
    ctx.beginPath(); ctx.arc(cx, cy, r, 0, 7); ctx.fillStyle = inc ? "#ffd60a" : "#ff6961"; ctx.fill();
    ctx.lineWidth = 2.5 * dpr; ctx.strokeStyle = "#fff"; ctx.stroke();
    ctx.beginPath(); ctx.strokeStyle = inc ? "#1d1700" : "#fff"; ctx.lineWidth = 2 * dpr;
    ctx.moveTo(cx - 3.5 * dpr, cy); ctx.lineTo(cx + 3.5 * dpr, cy);
    if (inc) { ctx.moveTo(cx, cy - 3.5 * dpr); ctx.lineTo(cx, cy + 3.5 * dpr); }
    ctx.stroke();
  }
}
const tintCache = document.createElement("canvas");
function tinted(src, color) {
  tintCache.width = src.width; tintCache.height = src.height;
  const c = tintCache.getContext("2d"); c.drawImage(src, 0, 0);
  c.globalCompositeOperation = "source-in"; c.fillStyle = color; c.fillRect(0, 0, src.width, src.height); c.globalCompositeOperation = "source-over";
  return tintCache;
}
function playSweep() {
  const t0 = performance.now();
  const step = now => { sweep = Math.min(1, (now - t0) / 750); draw(); if (sweep < 1) requestAnimationFrame(step); else { sweep = 0; draw(); } };
  requestAnimationFrame(step);
}
overlay.addEventListener("pointerdown", e => {
  if (!S.frame) return;
  if (S.running) return toast("The AI engine is busy with another project's swap. You can select here once it finishes.");
  if (!video.paused) return togglePlay();  // first tap while playing stops on this frame; tap again to select
  closeTrack();
  const r = overlay.getBoundingClientRect();
  const x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height;
  const inc = !(e.altKey || S.mode === "remove");
  if (!inc && !S.points.some(p => p[2])) { toast("Tap the object first, then use Exclude to trim the selection."); return; }
  S.points.push([x, y, inc, S.at]); draw(); select(); drawTrack();
});
async function select() {
  $("#undoBtn").disabled = $("#clearBtn").disabled = !S.points.length;
  $("#trackBtn").disabled = !S.points.some(p => p[2]);
  const pts = here(), elsewhere = S.points.length > pts.length;
  $("#stageHint").textContent = pts.length ? "Tap again to add, ⌥-tap or Exclude to remove"
    : elsewhere ? "Selected on another frame (yellow marks on the timeline). Tap here to correct the tracking, or press Preview tracking"
    : `Tap the object you want to ${S.task === "remove" ? "remove" : "replace"} · not in view? Play, or drag the white playhead, to find it`;
  drawTrack();
  if (!pts.some(p => p[2])) { S.mask = null; draw(); updateGo(); return; }
  if (S.running && jobTab === P[cur]?.id) { draw(); updateGo(); return; }  // this project is generating: no new selection now
  const id = ++S.maskReq;
  $("#selText").textContent = S.running ? "Selecting after the current swap…" : "Selecting…";
  $("#selSpin").classList.remove("hidden");
  try {
    const r = await call("/api/select", { frame: S.frame.path, points: pts.map(p => p.slice(0, 3)), sam: $("#samLarge").checked ? "large" : "base" });
    if (id !== S.maskReq) return;
    const img = new Image(); img.src = r.url; await img.decode();
    const first = !S.mask; S.mask = img; prepMask(img); draw(); if (first) playSweep();
  } catch (e) { toast(e.message, true); }
  finally { if (id === S.maskReq) $("#selSpin").classList.add("hidden"); updateGo(); }
}
new ResizeObserver(() => { if (S.mask) { prepMask(S.mask); draw(); } }).observe(overlay);
$("#undoBtn").onclick = undo;
function undo() { const p = S.points.pop(); if (p && !onFrame(p)) seekTo(p[3]); else select(); }
$("#trackBtn").onclick = () => busy($("#trackBtn"), async () => {
  video.pause();
  const r = await call("/api/track", { video: S.video.path, frame: S.frame.path, points: S.points, frames: S.frames, start: S.start,
    res: S.res, grow: +$("#grow").value, sam: $("#samLarge").checked ? "large" : "base" });
  S.tracking = true;
  $("#compare").classList.remove("hidden"); $("#trackNote").classList.remove("hidden"); $("#stageHint").classList.add("hidden");
  $("#handle").hidden = true; $$(".compare .tag").forEach(t => t.hidden = true); before.hidden = true;
  $("#afterWrap").style.clipPath = "none"; after.src = r.url; after.muted = true; after.play();
});
function closeTrack() {
  if (!S.tracking) return; S.tracking = false; after.pause();
  $("#trackNote").classList.add("hidden"); $("#compare").classList.add("hidden"); $("#stageHint").classList.remove("hidden");
}
$("#closeTrack").onclick = closeTrack;
$("#clearBtn").onclick = () => { S.points = []; select(); };
$$("#modeSeg button").forEach(b => b.onclick = () => {
  S.mode = b.dataset.mode; pressed("modeSeg", b); overlay.classList.toggle("remove", S.mode === "remove");
});

// ---------- timeline ----------
const track = $("#track");
function drawTrack() {
  if (!S.video) return;
  const d = S.video.duration, L = Math.min(segLen(), d);
  $("#segRange").style.left = (S.start / d * 100) + "%";
  $("#segRange").style.width = (L / d * 100) + "%";
  track.setAttribute("aria-valuenow", S.start.toFixed(1)); track.setAttribute("aria-valuetext", `Starts at ${S.start.toFixed(1)} s`);
  $("#playhead").style.left = ((video.paused ? S.at : video.currentTime) / d * 100) + "%";
  const marks = [...new Set(S.points.filter(p => p[2]).map(p => p[3]))];
  $("#tapMarks").innerHTML = marks.map(t => `<i style="left:${t / d * 100}%"></i>`).join("");
  $("#timeText").textContent = fmtTime(video.currentTime);
}
// Filmstrip: drag the white playhead to pick the frame to tap on; drag the clip (yellow frame) or anywhere else to move
// it; a click inside the clip puts the playhead there. Keys: ← → move the clip, ⇧← ⇧→ step one frame.
let scrub = null;  // {mode: "frame" | "move" | "press", x, off, rel}
const trackTime = e => { const r = track.getBoundingClientRect(); return (e.clientX - r.left) / r.width * S.video.duration; };
const nearHead = e => { const r = track.getBoundingClientRect(); return Math.abs(e.clientX - r.left - S.at / S.video.duration * r.width) <= 10; };
const inClip = t => t >= S.start && t <= S.start + segLen();
function moveClip(start, rel) {
  const d = S.video.duration;
  S.start = snap(Math.max(0, Math.min(d - Math.min(segLen(), d), start))); S.at = S.start + rel;
  fitWindow(); video.pause(); video.currentTime = S.at; drawTrack();
}
function seekTo(t) { S.at = t; fitWindow(); video.pause(); video.currentTime = S.at; S.mask = null; drawTrack(); grabFrame(); }
track.addEventListener("pointerdown", e => {
  if (!S.video || S.running) return;
  const t = trackTime(e), rel = S.at - S.start;
  scrub = nearHead(e) ? { mode: "frame" } : inClip(t) ? { mode: "press", x: e.clientX, off: t - S.start, rel }
    : { mode: "move", off: segLen() / 2, rel: 0 };
  track.setPointerCapture(e.pointerId); S.mask = null; draw();
  if (scrub.mode === "frame") { S.at = t; fitWindow(); video.pause(); video.currentTime = S.at; drawTrack(); }
  if (scrub.mode === "move") moveClip(t - scrub.off, 0);
  track.classList.toggle("grabbing", scrub.mode !== "frame");
});
track.addEventListener("pointermove", e => {
  if (!S.video) return;
  if (!scrub) { const t = trackTime(e); track.style.cursor = nearHead(e) ? "ew-resize" : inClip(t) ? "grab" : "pointer"; return; }
  const t = trackTime(e);
  if (scrub.mode === "press" && Math.abs(e.clientX - scrub.x) > 4) scrub.mode = "move";
  if (scrub.mode === "move") moveClip(t - scrub.off, scrub.rel);
  if (scrub.mode === "frame") { S.at = t; fitWindow(); video.currentTime = S.at; drawTrack(); }
});
let keyT;
track.addEventListener("keydown", e => {
  if (!S.video || S.running) return;
  const d = { ArrowLeft: -1, ArrowRight: 1, Home: -1e5, End: 1e5 }[e.key]; if (d === undefined) return;
  e.preventDefault(); S.mask = null;
  if (e.shiftKey) { S.at += d / FPS; fitWindow(); video.pause(); video.currentTime = S.at; drawTrack(); }
  else moveClip(S.start + d * 4 / FPS, S.at - S.start);
  clearTimeout(keyT); keyT = setTimeout(() => { grabFrame(); estimate(); }, 350);
});
track.addEventListener("pointerup", e => {
  if (!scrub) return;
  if (scrub.mode === "press") { S.at = trackTime(e); fitWindow(); video.pause(); video.currentTime = S.at; drawTrack(); }
  scrub = null; track.classList.remove("grabbing"); grabFrame(); estimate();
});

video.addEventListener("timeupdate", drawTrack);
video.addEventListener("seeked", () => { drawTrack(); draw(); });
function togglePlay() {
  if (!S.video || S.result) return;
  if (video.paused) {
    if (video.currentTime < S.start || video.currentTime >= S.start + segLen() - .05) video.currentTime = S.start;
    video.play(); draw();
  } else { video.pause(); seekTo(video.currentTime); }  // pausing picks this frame: tap the object here
}
video.addEventListener("play", () => { $("#playBtn use").setAttribute("href", "#i-pause"); $("#stageHint").style.opacity = 0; });
video.addEventListener("pause", () => { $("#playBtn use").setAttribute("href", "#i-play"); $("#stageHint").style.opacity = 1; draw(); });
(function tick() {
  if (S.video && !video.paused) {
    if (video.currentTime >= S.start + segLen()) { video.pause(); video.currentTime = S.at; }
    drawTrack();
  }
  requestAnimationFrame(tick);
})();
$("#playBtn").onclick = togglePlay;
// Sound: one switch for the clip and the result (the before side of a compare is always silent). Remembered.
S.muted = localStorage.getItem("kinoswap.muted") === "1";
function applyMute() {
  video.muted = S.muted; if (!S.tracking) $("#after").muted = S.muted;  // $(): runs before `after` is declared
  $$(".mute-btn").forEach(b => {
    b.setAttribute("aria-pressed", S.muted); b.title = S.muted ? "Unmute (M)" : "Mute (M)"; b.setAttribute("aria-label", b.title);
    b.querySelector("use").setAttribute("href", S.muted ? "#i-mute" : "#i-sound");
  });
}
function toggleMute() { S.muted = !S.muted; localStorage.setItem("kinoswap.muted", S.muted ? "1" : "0"); applyMute(); }
$$(".mute-btn").forEach(b => b.onclick = toggleMute);
applyMute();
document.addEventListener("keydown", e => {
  if (e.target.matches("input, textarea, select")) return;
  if (genOn && e.key !== "m") return;  // generating: this project can't be edited
  if (e.key === "m" && !e.metaKey && !e.ctrlKey && !e.altKey && $("#view-create").classList.contains("active")) toggleMute();
  if (e.code === "Space" && $("#view-create").classList.contains("active")) { e.preventDefault(); S.result ? toggleCompare() : togglePlay(); }
  if ((e.metaKey || e.ctrlKey) && e.key === "z" && S.points.length && !S.result) { e.preventDefault(); undo(); }
  if (!e.metaKey && !e.ctrlKey && !e.altKey && S.video && !S.result && $("#view-create").classList.contains("active")) {
    if (e.key === "s") $("#modeSeg [data-mode=add]").click();
    if (e.key === "e") $("#modeSeg [data-mode=remove]").click();
  }
});

// ---------- reference ----------
const refBox = $("#refBox"), refOv = $("#refOverlay");
let refImgEl = null;
async function takeRef(file) {
  if (!file) return;
  try {
    S.mirror = false; $("#refFlip").setAttribute("aria-pressed", false); refBox.classList.remove("flip");
    S.ref = await upload(file); S.refPoints = []; S.refBox = null; S.refHist = []; S.cut = null; S.cutMask = null; S.isoReq++;
    $("#imgDrop").classList.add("hidden"); $("#ref").classList.remove("hidden");
    if (!refImgEl) { refImgEl = new Image(); refImgEl.alt = "Reference image"; refBox.prepend(refImgEl); }
    refImgEl.src = S.ref.url; isoImg.src = S.ref.url;
    if ($("#isolate").checked) isolate();
    drawRef(); updateGo();
    if (S.ai?.enabled && !$("#prompt").value.trim()) aiWrite(true);
  } catch (e) { toast(e.message, true); }
}
$("#imgInput").onchange = e => takeRef(e.target.files[0]);
$("#refChange").onclick = async () => takeRef(await pickFile("image/*"));
function drawRef() { refOv.getContext("2d").clearRect(0, 0, refOv.width, refOv.height); }
// The thumbnail is too small to tap on: clicking it opens a large editor (taps to keep / remove, drag a box, Automatic).
refOv.addEventListener("click", () => { if (S.ref && $("#isolate").checked) openIso(); });
$("#isoOpen").onclick = openIso;
async function isolate() {
  const id = ++S.isoReq; $("#refSpin").classList.remove("hidden"); $("#isoSpin").classList.remove("hidden");
  const auto = !S.refPoints.length && !S.refBox;
  $("#isolateHint").textContent = "Finding the object…";
  try {
    const r = await call("/api/cutout", { image: S.ref.path, points: S.refPoints, box: S.refBox, sam: $("#samLarge").checked ? "large" : "base" });
    if (id !== S.isoReq) return;
    S.cut = r; refImgEl.src = r.url; draw();  // its proportions reshape the frame on the video
    const m = new Image(); m.src = r.mask_url; await m.decode(); S.cutMask = m;
    $("#isolateHint").textContent = auto ? (S.state?.matte ? "Isolated automatically. Not right? Fix the selection." : "Isolated. For more accurate edges, install the Background remover in Models.")
      : "Isolated with your taps.";
    $("#isoOpen").classList.remove("hidden");
  } catch (e) { if (id === S.isoReq) { toast(e.message, true); S.cut = null; S.cutMask = null; } }
  finally { if (id === S.isoReq) { $("#refSpin").classList.add("hidden"); $("#isoSpin").classList.add("hidden"); drawIso(); } }
}
$("#isolate").onchange = e => {
  refBox.classList.toggle("picking", e.target.checked);
  if (!S.ref) return;
  if (e.target.checked) isolate();
  else { S.isoReq++; S.cut = null; S.cutMask = null; refImgEl.src = S.ref.url; $("#isoOpen").classList.add("hidden"); $("#isolateHint").textContent = "Removes the background so only the object guides the swap."; drawRef(); }
};

const isoStage = $("#isoStage"), isoOv = $("#isoOv"), isoImg = new Image();  // gets its src with the first reference
isoImg.alt = "Reference image"; isoStage.prepend(isoImg);
function openIso() { $("#isoModal").classList.remove("hidden"); requestAnimationFrame(drawIso); }
function isoRect() {  // where the contained image sits inside the stage (CSS px)
  const r = isoStage.getBoundingClientRect(), k = Math.min(r.width / S.ref.w, r.height / S.ref.h);
  const w = S.ref.w * k, h = S.ref.h * k; return { x: (r.width - w) / 2, y: (r.height - h) / 2, w, h };
}
function drawIso(drag) {
  if ($("#isoModal").classList.contains("hidden") || !S.ref) return;
  const r = isoStage.getBoundingClientRect(), dpr = devicePixelRatio || 1, c = isoOv.getContext("2d");
  isoOv.width = r.width * dpr; isoOv.height = r.height * dpr; c.scale(dpr, dpr);
  const { x, y, w, h } = isoRect();
  if (S.cutMask) {  // dim everything that isn't kept
    c.fillStyle = "rgba(0,0,0,.62)"; c.fillRect(x, y, w, h);
    c.globalCompositeOperation = "destination-out"; c.drawImage(S.cutMask, x, y, w, h); c.globalCompositeOperation = "source-over";
  }
  const box = drag || S.refBox;
  if (box) { c.setLineDash([6, 4]); c.lineWidth = 2; c.strokeStyle = "#ffd60a"; c.strokeRect(x + box[0] * w, y + box[1] * h, (box[2] - box[0]) * w, (box[3] - box[1]) * h); c.setLineDash([]); }
  for (const [px, py, inc] of S.refPoints) {
    const cx = x + px * w, cy = y + py * h;
    c.beginPath(); c.arc(cx, cy, 7, 0, 7); c.fillStyle = inc ? "#ffd60a" : "#ff6961"; c.fill(); c.lineWidth = 2.5; c.strokeStyle = "#fff"; c.stroke();
    c.beginPath(); c.strokeStyle = inc ? "#1d1700" : "#fff"; c.lineWidth = 2; c.moveTo(cx - 3.5, cy); c.lineTo(cx + 3.5, cy);
    if (inc) { c.moveTo(cx, cy - 3.5); c.lineTo(cx, cy + 3.5); } c.stroke();
  }
}
let isoDown = null;
const isoAt = e => { const b = isoStage.getBoundingClientRect(), { x, y, w, h } = isoRect();
  return [Math.min(1, Math.max(0, (e.clientX - b.left - x) / w)), Math.min(1, Math.max(0, (e.clientY - b.top - y) / h))]; };
const isoBox = (a, b) => [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[0], b[0]), Math.max(a[1], b[1])];
isoOv.addEventListener("pointerdown", e => { isoDown = { at: isoAt(e), x: e.clientX, y: e.clientY, alt: e.altKey }; isoOv.setPointerCapture(e.pointerId); });
isoOv.addEventListener("pointermove", e => { if (isoDown && Math.hypot(e.clientX - isoDown.x, e.clientY - isoDown.y) > 6) drawIso(isoBox(isoDown.at, isoAt(e))); });
isoOv.addEventListener("pointerup", e => {
  if (!isoDown) return; const d = isoDown; isoDown = null;
  if (Math.hypot(e.clientX - d.x, e.clientY - d.y) > 6) S.refBox = isoBox(d.at, isoAt(e));
  else {
    const inc = !(d.alt || S.isoMode === "remove");
    if (!inc && !S.refPoints.some(p => p[2]) && !S.refBox && !S.cut) return toast("Tap the object first (or drag a box around it), then remove parts.");
    S.refPoints.push([...d.at, inc]);
  }
  S.refHist = [...(S.refHist || []), Math.hypot(e.clientX - d.x, e.clientY - d.y) > 6 ? "box" : "pt"];
  drawIso(); isolate();
});
$$("#isoMode button").forEach(b => b.onclick = () => { S.isoMode = b.dataset.mode; pressed("isoMode", b); });
$("#isoAuto").onclick = () => { S.refPoints = []; S.refBox = null; S.refHist = []; drawIso(); isolate(); };
$("#isoUndo").onclick = () => {
  const last = (S.refHist || []).pop(); if (!last) return;
  if (last === "box") S.refBox = null; else S.refPoints.pop();
  drawIso(); isolate();
};
$("#isoDone").onclick = () => $("#isoModal").classList.add("hidden");
$("#isoModal").addEventListener("click", e => { if (e.target.id === "isoModal") $("#isoModal").classList.add("hidden"); });
document.addEventListener("keydown", e => { if (e.key === "Escape") $("#isoModal").classList.add("hidden"); });
new ResizeObserver(() => drawIso()).observe(isoStage);

// Where the new object goes (free shape): the reference's proportions and the chosen size, standing where the old one
// stood. Same rule as KinoswapMaskToBoxes in engine_nodes, which makes the real mask.
function fitBox([x0, y0, x1, y1]) {
  const a = S.cut?.aspect || 0, k = S.size, bw = x1 - x0 + 1, bh = y1 - y0 + 1;
  let [nw, nh] = a && bw / bh > a ? [bw, bw / a] : a ? [bh * a, bh] : [bw, bh];
  nw *= k; nh *= k; const room = (y1 + 1) * .92; if (nh > room) { nw *= room / nh; nh = room; }
  const cx = (x0 + x1 + 1) / 2;
  return [Math.min(x0, Math.floor(cx - nw / 2)), Math.min(y0, Math.floor(y1 + 1 - nh)), Math.max(x1, Math.ceil(cx + nw / 2) - 1), y1];
}
S.size = 1; S.mirror = false;
$("#size").addEventListener("input", e => { S.size = +e.target.value; draw(); });
$("#refFlip").onclick = () => {
  S.mirror = !S.mirror; $("#refFlip").setAttribute("aria-pressed", S.mirror); $("#refBox").classList.toggle("flip", S.mirror);
};
// ---------- settings ----------
function pressed(group, b) { $$(`#${group} button`).forEach(x => { x.classList.toggle("active", x === b); x.setAttribute("aria-pressed", x === b); }); }
function segPick(id, attr, fn) { $$(`#${id} button`).forEach(b => b.onclick = () => { pressed(id, b); fn(b.dataset[attr]); estimate(); updateGo(); }); }
function pickLen(f) { S.frames = +f; pressed("lenSeg", $(`#lenSeg button[data-f="${S.frames}"]`)); if (S.video) { S.start = Math.min(S.start, Math.max(0, S.video.duration - segLen())); const a = S.at; fitWindow(); drawTrack(); if (a !== S.at) grabFrame(); } }
segPick("lenSeg", "f", pickLen);
segPick("speedSeg", "fast", v => S.fast = v === "1");
segPick("shapeSeg", "shape", v => { S.shape = v; $("#sizeRow").classList.toggle("hidden", v !== "box"); draw(); });
segPick("resSeg", "res", v => { S.res = v; if (S.video) { S.mask = null; grabFrame(); } });
$("#model").onchange = () => estimate();
function slider(id, out, fmt) {
  const el = $("#" + id), o = $("#" + out);
  const upd = () => { el.style.setProperty("--p", ((el.value - el.min) / (el.max - el.min) * 100) + "%"); o.textContent = fmt(+el.value); };
  el.addEventListener("input", upd); upd(); return el;
}
slider("grow", "growOut", v => v + " px");
slider("feather", "featherOut", v => v);
slider("strength", "strengthOut", v => v.toFixed(2));
slider("size", "sizeOut", v => v < 1.01 ? "Same" : "+" + Math.round(v * 100 - 100) + "%");
slider("steps", "stepsOut", v => v ? v : "Auto").addEventListener("change", estimate);
$("#dice").onclick = () => $("#seed").value = Math.floor(Math.random() * 1e6);
$("#prompt").addEventListener("input", () => { updateGo(); renderTabs(); });
$("#samLarge").onchange = () => S.points.length && select();

let estT;
function estimate() {
  clearTimeout(estT);
  estT = setTimeout(async () => {
    if (!S.video || !$("#model").value) return;
    try {
      const r = await call("/api/estimate", { video: S.video.path, res: S.res, frames: S.frames, fast: S.fast, model: $("#model").value, steps: +$("#steps").value || null, remove: S.task === "remove" });
      S.est = r; updateGo();
    } catch { }
  }, 150);
}
function missing() {
  if (!S.state?.engine) return "Waiting for the AI engine to start…";
  if (S.state?.missing?.length) return "Download the essential models first";
  if (!S.video) return "Add a video to begin";
  if (!S.points.some(p => p[2])) return `Tap the object you want to ${S.task === "remove" ? "remove" : "replace"}`;
  if (S.task === "remove") return "";
  if (!S.ref) return "Add a reference image of the new object";
  if (!$("#prompt").value.trim()) return "Describe the new object";
  return "";
}
function updateGo() {
  const m = missing();
  $("#goBtn").disabled = !!m || S.running;
  const e = S.est, other = S.running && jobTab != null && jobTab !== P[cur]?.id;
  $("#est").textContent = other ? "Another project is swapping. This one can start when it's done." : m || (e ? `About ${fmtDur(e.seconds)} · ${e.remover ? "Clean remove" : e.fast ? "Fast" : "Best quality"} · result ${e.out[0]}×${e.out[1]}` : "");
}

// ---------- run ----------
function args() {
  const steps = +$("#steps").value;
  return {
    video: S.video.path, image: S.task === "remove" ? null : S.cut ? S.cut.path : S.ref.path, prompt: $("#prompt").value.trim(), points: S.points,
    start: S.start, frames: S.frames, res: S.res, model: $("#model").value, fast: S.fast, seed: +$("#seed").value || 0,
    grow: +$("#grow").value, feather: +$("#feather").value, strength: +$("#strength").value, steps: steps || null,
    sam: $("#samLarge").checked ? "large" : "base", cache: $("#cache").checked, negative: $("#negative").value.trim(),
    shape: S.task === "remove" ? "outline" : S.shape,  // removal chooses its own mask
    size: S.size, mirror: S.mirror,
  };
}
async function go(a = args()) {
  closeTrack();
  try {
    S.lastArgs = a; await call("/api/run", a); jobTab = P[cur].id;
    S.running = true; video.pause(); draw(); lockUI();
    $("#goBar").classList.add("hidden"); $("#progress").classList.remove("hidden"); $("#verdict").classList.add("hidden");
    S.tracked = S.genSeen = false; setRoute("prep", 0); $("#progBar").style.width = "1%"; $("#progText").textContent = "Starting…"; $("#progTime").textContent = "";
    poll();
  } catch (e) { toast(e.message, true); }
}
$("#goBtn").onclick = () => { S.autoRetried = false; go(); };
// Replace / Remove
$("#removerLink").onclick = e => { e.preventDefault(); show("models"); };
const PROMPT_TIP = $("#prompt").placeholder;
const promptFor = { replace: "", remove: "" };  // each task keeps its own text: a new object vs what's behind it
segPick("taskSeg", "task", t => {
  promptFor[S.task || "replace"] = $("#prompt").value; $("#prompt").value = promptFor[t];
  S.task = t; const rm = t === "remove";
  removerUI();
  $("#imgDrop").classList.toggle("hidden", rm || !!S.ref); $("#ref").classList.toggle("hidden", rm || !S.ref);
  $("#objH").textContent = rm ? "Remove object" : "New object";
  $("#promptH").textContent = rm ? "What's behind it" : "Describe it";
  $("#promptHint").textContent = rm ? "Optional. Helps fill the gap, e.g. “an empty wooden table”." : "What it is, how it looks, and how it sits in the scene.";
  $("#prompt").placeholder = rm ? "An empty wooden table, soft daylight" : PROMPT_TIP;
  $("#goBtn").textContent = rm ? "Remove" : "Swap"; if (!S.points.length) $("#stageHint").textContent = `Tap the object you want to ${t} · not in view? Play, or drag the white playhead, to find it`;
  $("#promptAi").classList.toggle("hidden", rm || !S.ai?.enabled);
  updateGo(); draw();
});
function removerUI() {  // also rerun on state refresh: installing Clean remove changes what Remove shows
  const rm = S.task === "remove", rem = rm && !!S.state?.remover;
  $("#removeNote").classList.toggle("hidden", !rm); $("#removerTip").hidden = !!S.state?.remover;
  $("#shapeRow").classList.toggle("hidden", rm);  // removal picks its own mask shape
  $("#sizeRow").classList.toggle("hidden", rm || S.shape !== "box");
  for (const id of ["speedSeg", "model"]) $("#" + id).closest(".row").classList.toggle("hidden", rem);  // the remover has fixed settings
  $("#prompt").closest(".sec").classList.toggle("hidden", rem);  // and reads no text
  if (rem !== !!S.est?.remover) estimate();
  draw();
}
$("#cancelBtn").onclick = () => call("/api/cancel", {}).catch(() => { });
$("#pauseBtn").onclick = () => call("/api/pause", { on: !S.paused }).then(poll1).catch(e => toast(e.message, true));
const poll1 = () => call("/api/job").then(j => j.state === "running" && showPause(j)).catch(() => { });
function showPause(j) {  // the frozen engine keeps its place; elapsed and progress hold still
  S.paused = !!j.paused; $("#pauseBtn").textContent = S.paused ? "Continue" : "Pause";
  $("#genFx").classList.toggle("paused", S.paused);
  if (S.paused) { $("#progText").textContent = "Paused"; $("#genText").textContent = "Paused · press Continue to carry on"; }
}
function setRoute(p, frac) {
  const order = ["prep", "track", "gen", "fin"], i = order.indexOf(p);
  $$("#route li").forEach((li, k) => { li.classList.toggle("done", k < i); li.classList.toggle("now", k === i); });
  $("#progBar").style.width = Math.max(1, Math.min(100, frac * 100)) + "%";
}
async function poll() {
  let j;
  try { j = await call("/api/job"); } catch { setTimeout(poll, 1500); return; }
  if (j.state === "running") {
    const L = j.live || {}, el = j.elapsed || 0, est = j.estimate || 0;
    let phase = "prep", frac = Math.min(.06, el / Math.max(est, 1)), text = "Loading models…";
    if (L.phase === "Generating") S.genSeen = true;
    if (!L.phase && S.genSeen) { phase = "fin"; frac = .97; text = "Finishing · blending into the original"; }
    else if (!L.phase && S.tracked) { phase = "gen"; frac = .16; text = "Preparing the model…"; }  // between tracking and the first step
    if (L.phase === "Tracking the object") { S.tracked = true; phase = "track"; frac = .06 + .1 * L.step / L.steps; text = `Tracking the object · frame ${L.step} of ${L.steps}`; }
    if (L.phase === "Generating") { phase = "gen"; frac = .16 + .8 * L.step / L.steps; text = `Generating · step ${L.step} of ${L.steps}`; }
    if (L.phase === "Generating" && L.step === L.steps) { phase = "fin"; frac = .97; text = "Finishing · blending into the original"; }
    if (L.phase === "Finishing") { phase = "fin"; frac = .985; text = "Finishing · blending into the original video"; }
    setRoute(phase, frac); $("#progText").textContent = text;
    const left = L.phase === "Generating" && L.left != null ? L.left + 15 : Math.max(0, est - el);
    $("#progTime").textContent = `${clock(el)}${left ? " · ~" + fmtDur(left) + " left" : ""}`;
    $("#genText").textContent = text + (left ? ` · about ${fmtDur(left)} left` : "");
    if (!genOn) lockUI();
    showPause(j); setEngine(S.paused ? "paused" : "busy", S.paused ? "Paused" : "Swapping…");
    setTimeout(poll, 1000); return;
  }
  S.running = false; showPause(j); lockUI(); $("#progress").classList.add("hidden"); refreshState();
  if (j.state !== "done") $("#goBar").classList.remove("hidden");
  const away = jobTab != null && jobTab !== P[cur].id && P.find(t => t.id === jobTab);  // finished in a tab not on screen
  const gone = jobTab != null && !P.some(t => t.id === jobTab);  // its tab was closed
  if (away || gone) { $("#goBar").classList.toggle("hidden", !!S.result); if (away) away.done = true; renderTabs(); }
  if (gone && j.state === "done") { toast("A swap finished. It's in the Library."); notify("Swap finished"); }
  else if (away && j.state === "done") { away.snap.result = j; toast(`Finished: ${tabName(away.snap)}. Open its tab to see it.`); notify("Swap finished"); }
  else if (j.state === "done") { showResultHere(j); notify("Swap finished"); if (S.ai?.enabled && $("#autoCheck").checked && S.lastArgs) aiCheck(true);  /* not after a reload: the request is unknown */ }
  else if (j.state === "error") toast(j.error, true, 8000);
  else if (j.note) toast(j.note);
  updateGo();
}
function notify(msg) {
  if (document.hasFocus()) return;
  try { if (Notification.permission === "granted") new Notification("Kinoswap", { body: msg }); } catch { }
}

// ---------- result / compare ----------
const before = $("#before"), after = $("#after");
function showResult(j) {
  closeTrack(); S.result = j; $("#goBar").classList.add("hidden"); video.pause(); draw();
  $("#editTools").classList.add("hidden"); $("#resultTools").classList.remove("hidden"); $("#timeline").classList.add("hidden");
  $("#compare").classList.remove("hidden"); $("#stageHint").classList.add("hidden");
  $("#markedBadge").hidden = !j.marked; $("#fullBtn").hidden = !j.full;
  $("#againBtn").hidden = !S.lastArgs;
  before.src = j.before_url || ""; after.src = j.result_url;
  setView(j.before_url ? "compare" : "result");
  after.muted = S.muted; after.play().catch(() => { after.muted = true; after.play(); }); if (j.before_url) before.play();
}
function setView(v) {
  pressed("viewSeg", $(`#viewSeg [data-show=${v}]`));
  $("#viewSeg [data-show=compare]").disabled = !S.result?.before_url;
  $("#viewSeg [data-show=mask]").disabled = !S.result?.mask_url;
  const cmp = v === "compare";
  $("#afterWrap").style.clipPath = cmp ? "" : "none";
  $("#handle").hidden = !cmp; $$(".compare .tag").forEach(t => t.hidden = !cmp);
  before.hidden = !cmp;
  const src = v === "mask" ? S.result.mask_url : S.result.result_url;
  if (!after.src.endsWith(src)) { after.src = src; after.play(); }
}
$$("#viewSeg button").forEach(b => b.onclick = () => setView(b.dataset.show));
after.addEventListener("timeupdate", () => { if (!before.hidden && Math.abs(before.currentTime - after.currentTime) > .08) before.currentTime = after.currentTime; });
after.addEventListener("play", () => !before.hidden && before.play());
after.addEventListener("pause", () => before.pause());
function toggleCompare() { after.paused ? after.play() : after.pause(); }
const cmpEl = $("#compare"), handle = $("#handle");
let dragging = false;
const setCut = x => { const r = cmpEl.getBoundingClientRect(), p = Math.max(0, Math.min(100, (x - r.left) / r.width * 100)); cmpEl.style.setProperty("--cut", p + "%"); handle.setAttribute("aria-valuenow", Math.round(p)); };
cmpEl.addEventListener("pointerdown", e => { if (handle.hidden) return; dragging = true; cmpEl.setPointerCapture(e.pointerId); setCut(e.clientX); });
cmpEl.addEventListener("pointermove", e => dragging && setCut(e.clientX));
cmpEl.addEventListener("pointerup", () => dragging = false);
handle.addEventListener("keydown", e => {
  const cur = parseFloat(getComputedStyle(cmpEl).getPropertyValue("--cut")) || 50, d = e.key === "ArrowLeft" ? -5 : e.key === "ArrowRight" ? 5 : 0;
  if (d) { cmpEl.style.setProperty("--cut", Math.max(0, Math.min(100, cur + d)) + "%"); e.preventDefault(); }
});
function editMode() {
  S.result = null; after.pause(); before.pause();
  $("#editTools").classList.remove("hidden"); $("#resultTools").classList.add("hidden"); $("#timeline").classList.toggle("hidden", !S.video);
  $("#compare").classList.add("hidden"); $("#stageHint").classList.remove("hidden"); $("#verdict").classList.add("hidden");
  if (!S.running) $("#goBar").classList.remove("hidden");
  if (!S.video) { video.removeAttribute("src"); video.load(); $("#viewport").classList.add("hidden"); refreshState(); }  // opened from the Library with no clip loaded
  draw(); updateGo();
}
$("#editBtn").onclick = editMode;
$("#fullBtn").onclick = () => busy($("#fullBtn"), async () => {
  const r = await call("/api/full", { path: S.result.result });
  toast("Saved the whole video with your edit in place."); call("/api/reveal", { path: r.path });
});
$("#revealBtn").onclick = () => call("/api/reveal", { path: S.result.result }).catch(e => toast(e.message, true));
$("#againBtn").onclick = () => { const s = Math.floor(Math.random() * 1e6); $("#seed").value = s; go({ ...S.lastArgs, seed: s }); };
$("#reuseBtn").onclick = async () => {
  const r = S.result; const meta = await call("/api/probe", { path: r.result });
  await setVideo({ path: r.result, url: r.result_url, ...meta }); toast("The result is now your video. Tap the next thing to swap.");
};

// ---------- library ----------
async function loadLibrary() {
  const { items } = await call("/api/library");
  $("#libEmpty").classList.toggle("hidden", items.length > 0);
  $("#libGrid").innerHTML = items.map(it => `
    <div class="tile" data-path="${esc(it.path)}">
      <div class="thumb" data-url="${esc(it.url)}">${it.thumb ? `<img src="${it.thumb}" alt="">` : `<div class="none"><svg class="ic lg"><use href="#i-film"/></svg>No preview</div>`}<video muted loop playsinline preload="none"></video>
        ${it.duration ? `<span class="dur">${clock(Math.max(1, Math.round(it.duration)))}</span>` : ""}</div>
      ${it.prompt ? `<div class="title" title="${esc(it.prompt)}">${esc(it.prompt)}</div>` : ""}
      <div class="cap"><span>${new Date(it.time * 1000).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" })}</span>
        <button class="icon-btn" data-act="use" title="Swap something in this video" aria-label="Use as input"><svg class="ic"><use href="#i-chain"/></svg></button>
        <button class="icon-btn" data-act="reveal" title="Show in Finder" aria-label="Show in Finder"><svg class="ic"><use href="#i-folder"/></svg></button>
        <button class="icon-btn" data-act="del" title="Move to Trash" aria-label="Move to Trash"><svg class="ic"><use href="#i-trash"/></svg></button></div>
    </div>`).join("");
  $$("#libGrid .thumb").forEach(t => {
    const v = $("video", t);
    t.onmouseenter = () => { if (!v.src) v.src = t.dataset.url; v.play().catch(() => { }); };
    t.onmouseleave = () => v.pause();
    t.onclick = () => openResult(items.find(i => i.path === t.closest(".tile").dataset.path));
  });
  $$("#libGrid [data-act]").forEach(b => b.onclick = async e => {
    e.stopPropagation(); const path = b.closest(".tile").dataset.path;
    if (b.dataset.act === "reveal") return call("/api/reveal", { path });
    if (b.dataset.act === "use") {  // a new project with this result as its video
      const meta = await call("/api/probe", { path }); show("create");
      return newTab({ ...structuredClone(BLANK), video: { path, url: b.closest(".tile").querySelector(".thumb").dataset.url, ...meta } });
    }
    if (!b.classList.contains("armed")) { b.classList.add("armed"); b.textContent = "Move to Trash?"; setTimeout(() => loadLibrary(), 3500); return; }
    await call("/api/library/delete", { name: path.split("/").pop() }); toast("Moved to Trash"); loadLibrary();
  });
}
// A Library item opens in its own project tab, with the video, taps, reference and settings it was made with.
async function openResult(it) {
  show("create");
  const open = P.find((t, i) => (i === cur ? S.result : t.snap.result)?.result === it.path);
  if (open) return switchTo(open.id);
  const s = structuredClone(BLANK), a = it.args;
  s.result = { result: it.path, result_url: it.url, mask_url: it.mask_url, before: it.before, before_url: it.before_url, marked: true, full: it.full };
  if (a) {
    try { s.video = { path: a.video, url: it.video_url, ...(await call("/api/probe", { path: a.video })) }; } catch { }
    const k = (key, v) => v != null && (s[key] = v);
    k("points", a.points); k("start", a.start); k("frames", a.frames); k("res", a.res); k("fast", a.fast); k("lastArgs", a.points && a);
    if (a.shape) s.shape = a.shape; s.mirror = !!a.mirror; s.task = a.points && !a.image ? "remove" : "replace";
    s.at = a.points?.find(p => p[2])?.[3] ?? a.start ?? 0;
    if (it.image) s.ref = { path: it.image, url: it.image_url };
    Object.assign(s.ui, Object.fromEntries(Object.entries({ prompt: a.prompt, negative: a.negative, seed: a.seed, grow: a.grow, feather: a.feather,
      strength: a.strength, steps: a.steps || (a.points ? 0 : null), size: a.size, model: a.model }).filter(([, v]) => v != null)));
    if (a.sam) s.checks.samLarge = a.sam === "large"; if (a.cache != null) s.checks.cache = !!a.cache;
  }
  newTab(s);
}
function showResultHere(j) {
  if (!S.video) {  // no clip loaded: the stage takes its size from the result itself
    video.src = j.result_url; video.muted = true;
    $("#videoDrop").classList.add("hidden"); $("#viewport").classList.remove("hidden");
  }
  showResult(j);
}
$("#openResults").onclick = () => call("/api/open_folder", { which: "results" });

// ---------- models ----------
const GROUPS = [["Essentials", m => m.required], ["Better quality", m => m.key === "vace14"], ["Faster", m => m.key.startsWith("fast") && !m.required], ["More precise selection", m => m.key === "sam2l" || m.key === "birefnet"], ["Cleaner removal", m => m.key === "remover"]];
let modelPoll;
async function loadModels() {
  const r = await call("/api/models");
  ramGB = r.ram;
  $("#machine").textContent = `${r.ram} GB memory · ${r.disk_free} GB free`;
  $("#modelGroups").innerHTML = GROUPS.map(([name, f]) => {
    const ms = r.models.filter(f); if (!ms.length) return "";
    const need = ms.filter(m => m.required && !m.installed).reduce((a, m) => a + m.size, 0);
    return `<h2 class="group-h">${name}${need ? ` <button class="btn accent small" data-req>Download all · ${gb(need)}</button>` : ""}</h2><div class="mlist">${ms.map(row).join("")}</div>`;
  }).join("");
  $$("#modelGroups [data-dl]").forEach(b => b.onclick = () => call("/api/models/download", { key: b.dataset.dl }).then(loadModels).catch(e => toast(e.message, true)));
  $$("#modelGroups [data-req]").forEach(b => b.onclick = () => call("/api/models/download", { key: "required" }).then(loadModels));
  $$("#modelGroups [data-rm]").forEach(b => b.onclick = async () => {
    if (!b.classList.contains("armed")) { b.classList.add("armed"); b.textContent = "Delete from disk?"; setTimeout(loadModels, 3500); return; }
    await call("/api/models/delete", { key: b.dataset.rm }); loadModels(); refreshState();
  });
  clearTimeout(modelPoll);
  if (r.models.some(m => m.download && !m.download.error && !m.installed)) modelPoll = setTimeout(() => { if ($("#view-models").classList.contains("active")) loadModels(); }, 1000);
}
// Memory guide for this Mac: main models always show a verdict, parts of the pipeline only when they won't fit.
let ramGB = 0;
function fitChip(m) {
  const best = m.rec_gb ? ` Best with ${m.rec_gb} GB or more.` : "";
  if (m.fit === "no") return `<span class="chip warn" title="Needs at least ${m.mem_gb} GB of memory; this Mac has ${ramGB} GB.">Too big for this Mac</span>`;
  if (m.fit === "slow") return `<span class="chip warn" title="Runs with ${m.mem_gb} GB, but memory will spill to disk.${best} This Mac has ${ramGB} GB. Close other apps first.">Slow on this Mac</span>`;
  return m.rec_gb ? `<span class="chip good" title="This Mac has ${ramGB} GB.${best}">Runs well on this Mac</span>` : "";
}
function row(m) {
  const d = m.download || {}, active = d.total && !d.error && !m.installed;
  const lic = `<span class="chip ${m.commercial ? "" : "warn"}" title="Licence">${m.license.split(" · ")[0]}${m.commercial ? "" : " · non-commercial"}</span>`;
  const fit = fitChip(m);
  const act = m.installed
    ? `<span class="state"><svg class="ic"><use href="#i-check"/></svg>Installed</span><button class="btn plain small danger" data-rm="${m.key}">Delete</button>`
    : active ? `<span class="state">${d.queued && !d.done ? "Waiting…" : `${gb(d.done)} of ${gb(d.total)}`}</span>`
      : `<button class="btn small" data-dl="${m.key}"><svg class="ic"><use href="#i-download"/></svg>Download</button>`;
  return `<div class="mrow"><div class="t">${m.title}</div><div class="act">${act}</div><div class="d">${m.info}</div>
    <div class="chips"><span class="chip">${gb(m.size)}</span>${lic}${fit}</div>
    ${active ? `<div class="bar"><i style="width:${(d.done / d.total * 100).toFixed(1)}%"></i></div>` : ""}
    ${d.error ? `<div class="d warn">${d.error}</div>` : ""}</div>`;
}
$("#openModels").onclick = () => call("/api/open_folder", { which: "models" });
$("#setupBtn").onclick = async () => {
  await call("/api/models/download", { key: "required" });
  $("#setupBtn").disabled = true; $("#setupBar").classList.remove("hidden");
  const tick = async () => {
    const r = await call("/api/models"), req = r.models.filter(m => m.required);
    const total = req.reduce((a, m) => a + m.size, 0), done = req.reduce((a, m) => a + (m.installed ? m.size : (m.download?.done || 0)), 0);
    $("#setupBar i").style.width = (done / total * 100) + "%";
    $("#setupText").textContent = `${gb(done)} of ${gb(total)}`;
    const err = req.find(m => m.download?.error);
    if (err) { $("#setupText").textContent = err.download.error; $("#setupBtn").disabled = false; return; }
    if (req.every(m => m.installed)) { toast("Models ready. Drop a video to start."); refreshState(); return; }
    setTimeout(tick, 1000);
  };
  tick();
};

// ---------- system ----------
async function loadSystem() {
  const r = await call("/api/system"), m = r.memory;
  const used = m.free_pct == null ? null : 100 - m.free_pct;
  const bar = $("#memBar"); bar.style.width = (used ?? 0) + "%"; bar.className = used > 85 ? "bad" : used > 70 ? "mid" : "";
  $("#memText").textContent = `${m.total} GB total${used != null ? ` · ${used}% in use` : ""}${m.swap_gb ? ` · ${m.swap_gb} GB swapped to disk` : ""}`;
  const warn = [m.vm && "A virtual machine is holding memory. Close it before using the large 14B model.", m.swap_gb > 6 && "Heavy swapping slows swaps down a lot. Free memory, close apps, or use the small model."].filter(Boolean);
  $("#memWarn").textContent = warn.join(" "); $("#memWarn").classList.toggle("hidden", !warn.length);
  $("#topList").innerHTML = m.top.map(t => `<tr><td>${esc(t.name)}</td><td>${t.mem}</td></tr>`).join("");
  $("#engText").textContent = r.engine ? "Running." : "Not running. Press Restart engine.";
  if ($("#view-system").classList.contains("active")) setTimeout(loadSystem, 5000);
}
$("#freeBtn").onclick = () => call("/api/engine/free", {}).then(() => { toast("Models unloaded from memory"); loadSystem(); }).catch(e => toast(e.message, true));
$("#restartBtn").onclick = async () => { setEngine("busy", "Restarting…"); try { await call("/api/engine/restart", {}); toast("Engine restarted"); } catch (e) { toast(e.message, true); } refreshState(); loadSystem(); };
$("#logsBtn").onclick = () => call("/api/open_folder", { which: "logs" });

// ---------- AI assistant ----------
function setAi(ai) {
  if (!ai) return;
  S.ai = ai;
  const on = ai.enabled;
  $("#askSec").classList.toggle("hidden", !on);
  $("#promptAi").classList.toggle("hidden", !on || S.task === "remove");
  $("#suggestBtn").classList.toggle("hidden", !on);
  $("#checkBtn").hidden = !on;
  $("#autoCheckRow").classList.toggle("hidden", !on);
  $("#writeBtn").disabled = !on || !ai.vision; $("#suggestBtn").disabled = !on || !ai.vision;
  if (!$("#providers").children.length) renderProviders();
}
function renderProviders() {
  const ai = S.ai;
  $("#providers").innerHTML = ai.providers.map(p => `<button class="prov" role="radio" aria-checked="${p.id === (ai.provider || "")}" data-id="${p.id}"><b>${p.name}</b><small>${p.note}</small></button>`).join("");
  $$("#providers .prov").forEach(b => b.onclick = () => pickProvider(b.dataset.id));
  pickProvider(ai.provider || ai.providers[0].id, true);
}
function pickProvider(id, initial = false) {
  const p = S.ai.providers.find(x => x.id === id);
  $$("#providers .prov").forEach(b => b.setAttribute("aria-checked", b.dataset.id === id));
  $("#aiModel").value = initial && S.ai.provider === id && S.ai.model ? S.ai.model : p.default_model;
  $("#aiModels").innerHTML = p.models.map(m => `<option value="${m}">`).join("");
  $("#aiKeyRow").hidden = !p.needs_key; $("#aiUrlRow").hidden = !p.custom_url;
  $("#aiUrl").value = initial && S.ai.url ? S.ai.url : (p.base_url || "");
  $("#aiKeyLink").href = p.key_url || "#"; $("#aiKeyLink").hidden = !p.key_url;
  $("#aiKey").value = ""; $("#aiKey").placeholder = initial && S.ai.provider === id && S.ai.has_key ? "Saved in your Keychain" : "Paste your API key";
  $("#aiStatus").textContent = S.ai.enabled && S.ai.provider === id ? `Connected · ${S.ai.vision ? "sees images" : "text only"}` : "";
  $("#assistant").dataset.provider = id;
  if (id === "ollama" || id === "custom" || (S.ai?.enabled && S.ai.provider === id && S.ai.has_key)) localModels(id);
}
async function localModels(id) {
  // what the local server actually has; Ollama with nothing installed gets a hint instead of a dead default
  try {
    const { models } = await call("/api/ai/models", { provider: id, url: $("#aiUrl").value.trim() || null });
    if ($("#assistant").dataset.provider !== id) return;
    $("#aiModels").innerHTML = models.map(m => `<option value="${esc(m)}">`).join("");
    if ((id === "ollama" || id === "custom") && models.length && !models.includes($("#aiModel").value)) $("#aiModel").value = models.find(m => /vl|vision|llava|gemma3|qwen2\.5vl|minicpm/i.test(m)) || models[0];
    if (!models.length && id === "ollama") $("#aiStatus").textContent = "No models in Ollama yet. In Terminal: ollama pull qwen3-vl";
  } catch { }
}
$("#aiUrl").addEventListener("change", () => { const id = $("#assistant").dataset.provider; if (id === "ollama" || id === "custom") localModels(id); });
$("#aiSave").onclick = async () => {
  const id = $("#assistant").dataset.provider;
  $("#aiStatus").textContent = "Testing…"; $("#aiStatus").classList.remove("warn"); $("#aiSave").disabled = true;
  try {
    const r = await call("/api/ai/config", { provider: id, model: $("#aiModel").value.trim(), key: $("#aiKey").value.trim() || null, url: $("#aiUrl").value.trim() || null });
    $("#aiKey").value = ""; S.ai = r.ai; setAi(r.ai); pickProvider(id, true);
    toast(`Assistant connected: ${r.reply}`);
  } catch (e) { $("#aiStatus").textContent = e.message; $("#aiStatus").classList.add("warn"); }
  finally { $("#aiSave").disabled = false; }
};
$("#aiOff").onclick = async () => { const r = await call("/api/ai/config", { provider: null }); setAi(r.ai); pickProvider($("#assistant").dataset.provider); toast("Assistant turned off"); };

async function busy(btn, fn) {
  // swap the icon for a spinner, keep the label so the button doesn't jump
  const old = btn.innerHTML, ic = btn.querySelector("svg"); btn.disabled = true;
  if (ic && btn.textContent.trim()) ic.outerHTML = `<span class="spin"></span>`; else btn.innerHTML = `<span class="spin"></span>`;
  try { return await fn(); } catch (e) { toast(e.message, true, 7000); } finally { btn.disabled = false; btn.innerHTML = old; }
}
async function aiWrite(quiet = false) {
  if (!S.ref) return quiet || toast("Add a reference image first.");
  return busy($("#writeBtn"), async () => {
    const r = await call("/api/ai/write", { image: S.cut ? S.cut.path : S.ref.path, frame: S.frame?.path || null, hint: $("#prompt").value.trim() });
    $("#prompt").value = r.prompt; updateGo();
  });
}
$("#writeBtn").onclick = () => aiWrite();
$("#improveBtn").onclick = () => {
  if (!$("#prompt").value.trim()) return toast("Write a few words first, e.g. “red mug”.");
  busy($("#improveBtn"), async () => {
    const r = await call("/api/ai/improve", { prompt: $("#prompt").value.trim(), image: S.ref ? (S.cut ? S.cut.path : S.ref.path) : null, frame: S.frame?.path || null });
    $("#prompt").value = r.prompt; updateGo();
  });
};
$("#suggestBtn").onclick = () => {
  if (!S.frame) return toast("Add a video first.");
  busy($("#suggestBtn"), async () => {
    const r = await call("/api/ai/suggest", { frame: S.frame.path, points: S.points, prompt: $("#prompt").value.trim(), duration: S.video.duration });
    applySettings(r.settings); toast(r.why || "Settings updated");
  });
};
function applySettings(s = {}) {
  const set = (id, v) => { if (v == null) return; const el = $("#" + id); el.value = v; el.dispatchEvent(new Event("input")); };
  set("grow", s.grow); set("feather", s.feather); set("strength", s.strength); set("steps", s.steps);
  if (s.frames) $(`#lenSeg button[data-f="${[17, 33, 49, 81, 161].reduce((a, b) => Math.abs(b - s.frames) < Math.abs(a - s.frames) ? b : a)}"]`)?.click();
  if (s.fast != null) $(`#speedSeg button[data-fast="${s.fast ? 1 : 0}"]`).click();
  if (s.res) $(`#resSeg button[data-res="${s.res}"]`)?.click();
  if (s.shape && S.task !== "remove") $(`#shapeSeg button[data-shape="${s.shape}"]`)?.click();
  if (s.seed_change) $("#dice").click();
  if (s.prompt) { $("#prompt").value = s.prompt; updateGo(); }
  estimate();
}
$("#askForm").onsubmit = e => {
  e.preventDefault();
  const text = $("#askInput").value.trim(); if (!text) return;
  if (!S.frame) return toast("Add a video first, then ask.");
  busy($("#askForm button"), async () => {
    const r = await call("/api/ai/ask", { frame: S.frame.path, text, image: S.ref ? (S.cut ? S.cut.path : S.ref.path) : null });
    if ((r.remove ? "remove" : "replace") !== (S.task || "replace")) $(`#taskSeg [data-task=${r.remove ? "remove" : "replace"}]`).click();
    if (r.prompt) { $("#prompt").value = r.prompt; }
    if (r.points?.length) { S.points = r.points.map(([x, y]) => [x, y, true, S.at]); select(); }
    $("#askNote").textContent = r.note || "Done. Check the selection on the frame.";
    updateGo();
  });
};
$("#checkBtn").onclick = () => aiCheck(false);
async function aiCheck(auto) {
  if (!S.result?.result) return;
  return busy($("#checkBtn"), async () => {
    const r = await call("/api/ai/check", { result: S.result.result, image: S.lastArgs?.image || null, prompt: S.lastArgs?.prompt || "", before: S.result.before || null });
    const v = $("#verdict"); v.classList.remove("hidden");
    const sc = $("#vScore"); sc.textContent = `${r.score}/10`; sc.className = "score " + (r.score >= 7 ? "good" : r.score >= 5 ? "mid" : "bad");
    $("#vSummary").textContent = r.summary; $("#vIssues").innerHTML = (r.issues || []).map(i => `<li>${esc(i)}</li>`).join("");
    const canFix = S.lastArgs && r.fixes && Object.keys(r.fixes).length;
    $("#vApply").classList.toggle("hidden", !canFix);
    $("#vApply").onclick = () => { applySettings(r.fixes); editMode(); go({ ...args() }); };
    v.scrollIntoView({ behavior: "smooth", block: "nearest" });
    if (auto && canFix && r.score < 6 && !S.autoRetried) { S.autoRetried = true; toast("The assistant is trying again with its fixes…"); applySettings(r.fixes); editMode(); go({ ...args() }); }
  });
}

// While a project is generating, its editing is locked (tools, timeline, settings) and the stage shows the selected
// object shimmering with the progress. Other projects stay editable; the tabs, the Cancel button and the Library work.
let genOn = false;
function lockUI() {
  const on = S.running && jobTab != null && jobTab === P[cur]?.id && !S.result;
  genOn = on;
  $("#view-create").classList.toggle("generating", on);
  for (const el of [$("#editTools"), $("#timeline"), $(".inspector .scroll")]) el.inert = on;
  $("#genFx").classList.toggle("hidden", !on); $("#stageHint").classList.toggle("hidden", on || !!S.result);
  if (!on) return;
  video.pause(); $("#selSpin").classList.add("hidden");
  const sh = $("#genShine"), m = S.mask && maskCanvas.width ? `url(${maskCanvas.toDataURL()})` : "";
  sh.style.webkitMaskImage = sh.style.maskImage = m; sh.classList.toggle("whole", !m);  // no selection on this frame: the whole frame
}

// ---------- projects (tabs) ----------
// Each tab is a project: its video, taps, reference, settings and result. The page shows one at a time: switching saves
// the shown one into its tab and loads the other. Tabs are kept across restarts.
const KEEP = ["video", "points", "start", "at", "frames", "res", "fast", "shape", "mirror", "task", "ref", "refPoints", "refBox", "cut", "result", "lastArgs"];
const FIELDS = ["prompt", "negative", "seed", "grow", "feather", "strength", "steps", "size", "model"], CHECKS = ["isolate", "samLarge", "cache"];
let P = [], cur = 0, BLANK = null, jobTab = null, tabSeq = 1, switching = false;
function snapshot() {
  const s = Object.fromEntries(KEEP.map(k => [k, structuredClone(S[k] ?? null)]));
  s.ui = Object.fromEntries(FIELDS.map(id => [id, $("#" + id).value]));
  s.checks = Object.fromEntries(CHECKS.map(id => [id, $("#" + id).checked]));
  s.promptFor = { ...promptFor };
  return s;
}
const tabName = s => s.ui.prompt.trim() || (s.task === "remove" && s.video ? "Remove an object" : s.video ? "Untitled" : s.result ? "Result" : "New project");
async function restore(s) {
  closeTrack(); video.pause(); S.video = null; S.result = null;  // nothing below may act on the old video
  $(`#taskSeg [data-task="${s.task || "replace"}"]`).click();
  Object.assign(promptFor, s.promptFor);
  S.frames = s.frames; S.fast = s.fast; S.res = s.res; S.shape = s.shape || "box";
  pressed("lenSeg", $(`#lenSeg button[data-f="${S.frames}"]`)); pressed("speedSeg", $(`#speedSeg button[data-fast="${S.fast ? 1 : 0}"]`));
  pressed("resSeg", $(`#resSeg button[data-res="${S.res}"]`)); pressed("shapeSeg", $(`#shapeSeg button[data-shape="${S.shape}"]`));
  for (const id of FIELDS) {
    const el = $("#" + id), v = s.ui[id];
    if (v == null || (el.tagName === "SELECT" && ![...el.options].some(o => o.value === v))) continue;  // models still loading
    el.value = v; el.dispatchEvent(new Event("input"));
  }
  for (const id of CHECKS) $("#" + id).checked = !!s.checks[id];
  // reference
  S.ref = s.ref; S.refPoints = s.refPoints || []; S.refBox = s.refBox; S.refHist = []; S.cut = s.cut; S.cutMask = null; S.isoReq++;
  S.mirror = !!s.mirror; $("#refFlip").setAttribute("aria-pressed", S.mirror); refBox.classList.toggle("flip", S.mirror);
  if (S.ref) {
    if (!refImgEl) { refImgEl = new Image(); refImgEl.alt = "Reference image"; refBox.prepend(refImgEl); }
    refImgEl.src = S.cut ? S.cut.url : S.ref.url; isoImg.src = S.ref.url;
    const cut = S.cut;
    if (cut?.mask_url) { const m = new Image(); m.src = cut.mask_url; m.decode().then(() => { if (S.cut === cut) S.cutMask = m; }).catch(() => { }); }
  }
  $("#isoOpen").classList.toggle("hidden", !S.cut);
  $("#isolateHint").textContent = S.cut ? "Isolated. Not right? Fix the selection." : "Removes the background so only the object guides the swap.";
  const rm = S.task === "remove";
  $("#imgDrop").classList.toggle("hidden", rm || !!S.ref); $("#ref").classList.toggle("hidden", rm || !S.ref);
  removerUI();
  // video and taps
  S.lastArgs = s.lastArgs;
  if (s.video) {
    try {
      await setVideo(s.video);
      S.points = structuredClone(s.points || []); S.start = s.start || 0; S.at = s.at ?? S.start;
      fitWindow(); video.currentTime = S.at; drawTrack(); await grabFrame();
    } catch { toast("This project's video is no longer on this Mac.", true); S.video = null; }
  }
  if (!S.video) {
    S.points = []; S.start = S.at = 0; S.frame = null; S.mask = null;
    video.removeAttribute("src"); video.load(); $("#viewport").classList.add("hidden"); $("#timeline").classList.add("hidden");
    $("#replaceVideo").hidden = true; $("#clipMeta").textContent = ""; $("#videoDrop").classList.toggle("hidden", !!s.result);
    editMode();
  }
  if (s.result) showResultHere(s.result);
  const mine = S.running && jobTab === P[cur].id;
  $("#progress").classList.toggle("hidden", !mine); $("#goBar").classList.toggle("hidden", mine || !!s.result);
  updateGo(); estimate(); draw(); lockUI();
}
function renderTabs() {
  if (!BLANK) return;
  const bar = $("#projTabs"), plus = $("#newProj");
  bar.querySelectorAll(".ptab").forEach(t => t.remove());
  P.forEach((t, i) => {
    const s = i === cur && !switching ? snapshot() : t.snap, name = tabName(s), b = document.createElement("div");
    b.className = "ptab"; b.setAttribute("role", "tab"); b.tabIndex = 0; b.setAttribute("aria-selected", i === cur); b.title = name;
    b.innerHTML = `${S.running && jobTab === t.id ? '<span class="run" title="Swapping"></span>' : t.done ? '<span class="run" title="Finished"></span>' : ""}<span class="nm"></span>` +
      `<span class="x" role="button" aria-label="Close ${esc(name)}" title="Close"><svg class="ic"><use href="#i-clear"/></svg></span>`;
    $(".nm", b).textContent = name;
    b.onclick = e => e.target.closest(".x") ? closeTab(t.id) : switchTo(t.id);
    b.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); switchTo(t.id); } };
    bar.insertBefore(b, plus);
  });
}
async function switchTo(id) {
  const i = P.findIndex(t => t.id === id);
  if (i < 0 || switching) return;
  show("create");
  if (i === cur) return;
  P[cur].snap = snapshot(); cur = i; P[cur].done = false; switching = true;
  try { renderTabs(); await restore(P[cur].snap); }
  finally { switching = false; renderTabs(); saveTabs(); }
}
function newTab(s = structuredClone(BLANK)) {
  P.splice(cur + 1, 0, { id: tabSeq++, snap: s });
  return switchTo(tabSeq - 1);
}
async function closeTab(id) {
  const i = P.findIndex(t => t.id === id);
  if (i < 0 || switching) return;
  if (i !== cur) { P.splice(i, 1); if (i < cur) cur--; renderTabs(); return saveTabs(); }
  if (P.length === 1) P.push({ id: tabSeq++, snap: structuredClone(BLANK) });  // the last tab closes into a new, empty one
  P.splice(i, 1); cur = Math.min(i, P.length - 1); switching = true;
  try { renderTabs(); await restore(P[cur].snap); } finally { switching = false; renderTabs(); saveTabs(); }
}
function saveTabs() {
  if (!BLANK || switching) return;
  P[cur].snap = snapshot();
  localStorage.setItem("kinoswap.projects", JSON.stringify({ tabs: P.map(({ id, snap }) => ({ id, snap })), cur }));
}
setInterval(saveTabs, 3000);  // ponytail: periodic save, the window can be closed at any moment
addEventListener("pagehide", saveTabs);
$("#newProj").onclick = () => newTab();
$("#libNew").onclick = () => newTab();
addEventListener("keydown", e => {
  if (!(e.metaKey || e.ctrlKey) || e.altKey || e.shiftKey) return;
  if (e.key === "t") { e.preventDefault(); newTab(); }
});
async function initTabs() {
  BLANK = snapshot();
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem("kinoswap.projects")); } catch { }
  if (saved?.tabs?.length) {
    P = saved.tabs; cur = Math.min(saved.cur || 0, P.length - 1); tabSeq = Math.max(...P.map(t => t.id)) + 1;
    switching = true; renderTabs();
    try { await restore(P[cur].snap); } finally { switching = false; }
  } else P = [{ id: tabSeq++, snap: BLANK }];
  renderTabs();
}

// ---------- start ----------
refreshState().then(() => { if (S.state && S.state.missing.length) $("#setupSize").textContent = "about 10 GB"; });
const tabsReady = initTabs();
call("/api/job").then(async j => {  // a swap still running from before the window was closed or reloaded: show its progress
  if (j.state !== "running") return;
  await tabsReady; jobTab = P[cur].id; S.running = true; lockUI(); $("#goBar").classList.add("hidden"); $("#progress").classList.remove("hidden"); poll();
}).catch(() => { });
try { if (Notification.permission === "default") setTimeout(() => Notification.requestPermission().catch(() => { }), 4000); } catch { }

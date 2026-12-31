"use strict";
/* Photo booth: home → format → countdown and burst → pick and filter → result.
   Everything visual comes from window.THEME (theme.js). Photos are saved by the local server (booth.py)
   in the event's album folder; nothing leaves this computer. */
const T = window.THEME || {};
const $ = (s) => document.querySelector(s), $$ = (s) => Array.from(document.querySelectorAll(s));

/* ---------- theme (look.js has already turned it into CSS variables) ---------- */
const L = window.LOOK || { event: "#2F2AE8", eventInk: "#FFFFFF", eventOnBg: "#2F2AE8", caps: (t) => String(t).toUpperCase() };
const P = Object.assign({ bg: "#FFFFFF", text: "#0E0E0E", muted: "#5C5C5C", masthead: "" }, T.print || {});
const DISPLAY = T.displayFont || T.font || "Inter", UI = T.font || "Inter", DW = T.displayWeight || 800;
const DT = T.displayTracking ?? -0.065, R = Number(T.radius) || 0;
const HW = DW >= 700 ? 700 : DW; // weight of the headline and the countdown line
const strings = (list, fallback) => { const ok = (list || []).filter((s) => typeof s === "string" && s.trim()); return ok.length ? ok : fallback; };
const COUNT_LINES = strings(T.countLines, ["Nobody blink."]);
const HEADLINES = strings(T.headlines, ["They were there."]);

/* ---------- theme images (optional; one that is missing or broken is simply left out) ---------- */
const IMG = { logo: null, bg: null, frame: null };
function loadImg(rel) {
  return new Promise((res) => {
    if (typeof rel !== "string" || !rel.trim()) return res(null);
    const im = new Image(), t = setTimeout(() => res(null), 8000);
    im.onload = () => { clearTimeout(t); res(im); };
    im.onerror = () => { clearTimeout(t); res(null); };
    im.src = "/theme/" + encodeURI(rel.trim().replace(/^(\.\/|\/)+/, ""));
  });
}
async function loadImages() {
  [IMG.logo, IMG.bg, IMG.frame] = await Promise.all([loadImg(T.logo), loadImg(T.backgroundImage), loadImg(T.frameOverlay)]);
  if (IMG.logo) { $("#home-logo").src = IMG.logo.src; $("#home-logo").hidden = false; $("#home-label").hidden = true; fitEvent(); }
  if (IMG.bg) {
    const r = document.documentElement.style, k = Number(T.backgroundScrim);
    r.setProperty("--bg-image", 'url("' + IMG.bg.src + '")');
    r.setProperty("--scrim", Math.round((isFinite(k) && T.backgroundScrim !== "" ? Math.min(1, Math.max(0, k)) : 0.8) * 100) + "%");
    document.body.classList.add("bgimg");
  }
}
const imgSize = (im) => [im.naturalWidth || 300, im.naturalHeight || 150];
// the logo fitted in maxW x maxH, its box's bottom-right corner at (right, bottom); on photos it sits on a small
// plate in the print colour so any logo reads on any picture. Returns the width used (0 without a logo).
function drawLogo(x, right, bottom, maxW, maxH, plate) {
  if (!IMG.logo) return 0;
  const [iw, ih] = imgSize(IMG.logo), k = Math.min(maxW / iw, maxH / ih), w = iw * k, h = ih * k, p = plate ? Math.round(maxH * 0.25) : 0;
  if (plate) { x.fillStyle = P.bg; x.beginPath(); roundRect(x, right - w - 2 * p, bottom - h - 2 * p, w + 2 * p, h + 2 * p, Math.min(R, p + 6)); x.fill(); }
  x.drawImage(IMG.logo, right - w - p, bottom - h - p, w, h);
  return w + 2 * p;
}
// the frame overlay (transparent PNG) over the whole output, scaled to cover
function drawFrame(c) {
  if (!IMG.frame) return;
  const x = c.getContext("2d"), [iw, ih] = imgSize(IMG.frame), s = Math.max(c.width / iw, c.height / ih);
  x.setTransform(1, 0, 0, 1, 0, 0); x.drawImage(IMG.frame, (c.width - iw * s) / 2, (c.height - ih * s) / 2, iw * s, ih * s);
}

/* ---------- formats and filters ---------- */
const FMT = {
  landscape: { name: "The Landscape", ar: 3 / 2, shots: 1, meta: "1 photo · 3:2", desc: "Wide, the whole gang in the frame." },
  cover: { name: "The Cover", ar: 4 / 5, shots: 1, meta: "1 photo · 4:5", desc: "You on the cover, with a random headline." },
  coverxl: { name: "The Cover XL", ar: 3 / 2, shots: 1, meta: "1 photo · 3:2", desc: "The magazine cover, wide." },
  strip: { name: "The Strip", ar: 4 / 3, shots: 3, meta: "3 photos", desc: "The classic photo booth, three poses in a row." },
  print: { name: "The Print", ar: 1, shots: 1, meta: "1 photo · 1:1", desc: "A clean snapshot, white border, date and time." },
};
const FMT_IDS = Object.keys(FMT);
const MAX_TAKES = 3, RETURN_S = 12;
// tuned for a dark room lit with coloured LEDs: stretch levels, lift exposure, correct part of the colour cast
const FILTERS = {
  natural: { wb: 0.25, target: 0.31, curve: 0.25, sat: 1.0, warm: 2, grain: 9, mono: false, vig: 0.22 },
  bw: { wb: 0, target: 0.31, curve: 0.5, sat: 0, warm: 0, grain: 22, mono: true, vig: 0.5 },
};
const FILTER_IDS = Object.keys(FILTERS);

/* ---------- settings (this browser only) ---------- */
const DEFAULTS = { deviceId: "", mirror: true, mirrorOut: false, rot: 0, d1: 5, d2: 3, formats: ["cover", "strip", "print"], start: "cover" };
let cfg = Object.assign({}, DEFAULTS);
try { const s = localStorage.getItem("photobooth-cfg"); if (s) cfg = Object.assign(cfg, JSON.parse(s)); } catch (e) {}
function saveCfg() { try { localStorage.setItem("photobooth-cfg", JSON.stringify(cfg)); } catch (e) {} }
// formats the host offers; one only → the format screen is skipped
function offered() { const f = FMT_IDS.filter((k) => (cfg.formats || []).includes(k)); return f.length ? f : ["cover"]; }
function startIdx() { const o = offered(); return Math.max(0, o.indexOf(cfg.start)); }

/* ---------- state ---------- */
let info = { event: "", booth: "", next: 1 };
let screen = "home", fmt = "cover", fmtIdx = 0, filter = "natural";
let takes = [], series = [], pick = 0, title = "", lastLine = -1, lastTitle = -1, busy = false, camOk = false;
let timers = [], idle = null, stream = null, lockUntil = 0, discardArmed = null, resUrl = null;
const video = $("#cam");
function later(fn, ms) { const t = setTimeout(fn, ms); timers.push(t); return t; }
function clearTimers() { timers.forEach(clearTimeout); timers = []; }
function rand(list, avoid) { if (list.length < 2) return 0; let i; do { i = Math.floor(Math.random() * list.length); } while (i === avoid); return i; }
const pad3 = (n) => String(n).padStart(3, "0");
const hhmm = (d) => String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
const longDate = (d) => d.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
const shortDate = (d) => d.toLocaleDateString("en-GB", { day: "numeric", month: "long" });

/* ---------- screens ---------- */
function show(id) {
  screen = id; $$(".screen").forEach((s) => s.classList.toggle("on", s.id === "s-" + id));
  lockUntil = performance.now() + 500; // a press that lands right after a screen change does nothing
  disarmDiscard(); armIdle();
}
function armIdle() {
  clearTimeout(idle);
  if (screen === "formats" || screen === "choose") idle = setTimeout(goHome, 90000);
}
// every group starts the same way: the host's start format, Natural filter
function goHome() { clearTimers(); takes = []; busy = false; filter = "natural"; fmtIdx = startIdx(); $("#save-err").classList.remove("on"); renderHome(); show("home"); }
function fit() { const k = Math.min(innerWidth / 1280, innerHeight / 720); document.documentElement.style.setProperty("--k", k); }
addEventListener("resize", fit); fit();

function renderHome() {
  $("#home-event").textContent = L.caps(info.event || "Photo booth");
  $("#home-date").textContent = [longDate(new Date()), info.booth].filter(Boolean).join(" · ");
  $("#home-headline").textContent = T.headline || "Get in the frame.";
  renderTiles(); fitEvent();
  // without a camera, SPACE belongs to the camera button: Start loses its key tag
  $("#start-btn").disabled = !camOk; $("#start-btn").classList.toggle("nokey", !camOk);
  $("#home-live-label").textContent = camOk ? "Live" : "No camera"; $("#home-live-tag").classList.toggle("off", !camOk);
}
// the event name as large as it fits in the plane (no word cut, no overflow)
function fitEvent() {
  const el = $("#home-event"), box = el.parentElement;
  if (!box.clientHeight) return;
  let size = 104;
  for (; size > 36; size -= 4) {
    el.style.fontSize = size + "px";
    if (el.scrollWidth <= box.clientWidth + 1 && el.scrollHeight <= box.clientHeight + 1) break;
  }
  el.style.fontSize = size + "px";
}
// the home tiles: one per offered format, the selected one in the event colour; ← → change it
function renderTiles() {
  const box = $("#home-tiles"), list = offered();
  box.style.setProperty("--n", list.length);
  box.style.setProperty("--tile-size", list.length <= 3 ? "26px" : list.length === 4 ? "22px" : "19px");
  if (box.dataset.list !== list.join()) {
    box.dataset.list = list.join(); box.textContent = "";
    list.forEach((k, i) => {
      const b = document.createElement("button"); b.type = "button"; b.className = "tile"; b.dataset.homeFmt = k; b.tabIndex = -1;
      [["em", String(i + 1).padStart(2, "0")], ["b", FMT[k].name], ["span", FMT[k].meta]].forEach(([t, v]) => { const e = document.createElement(t); e.textContent = v; b.appendChild(e); });
      box.appendChild(b);
    });
  }
  $$(".tile").forEach((t, i) => t.classList.toggle("sel", i === fmtIdx));
  $("#start-hint").style.visibility = list.length > 1 ? "" : "hidden";
}

/* ---------- camera ---------- */
// what the camera panel says when there is no picture: a title, the button (it retries getUserMedia; a click or SPACE
// is a user gesture, so the browser can ask again) and short steps for this browser and this cause.
// Safari has no site icon on http://localhost and never asks again once denied, so the steps name each browser's
// own setting; macOS can also block the browser itself (System Settings).
const UA = navigator.userAgent;
const BROWSER = /firefox|fxios/i.test(UA) ? "Firefox" : /edg\//i.test(UA) ? "Edge"
  : /chrome|chromium|crios/i.test(UA) ? "Chrome" : /safari/i.test(UA) ? "Safari" : "";
const MAC = /Macintosh|Mac OS X/.test(UA);
const CAM_TITLE = {
  off: ["The camera is off.", "Enable the camera"], blocked: ["The camera is blocked.", "Try again"],
  system: [MAC ? "macOS blocks the camera." : "The camera is blocked.", "Try again"],
  none: ["No camera found.", "Try again"], busy: ["The camera is busy.", "Try again"],
};
function camSteps(kind) {
  const app = BROWSER || "your browser";
  const macos = "System Settings → Privacy & Security → Camera: turn on " + app + ", then quit and reopen " + app + ".";
  if (kind === "none") return ["Plug one in, then try again."];
  if (kind === "busy") return ["Close the other app using it, then try again.", ...(MAC ? ["Still nothing? " + macos] : [])];
  if (kind === "system") return MAC ? [macos, "Come back here and press Try again."]
    : ["Your system blocks the camera for this browser: allow it in the system's privacy settings, then try again."];
  if (kind === "off") return ["Your browser will ask first. Choose Allow."];
  const site = {
    Safari: ["Safari menu → Settings for localhost… → Camera: Allow.", "Reload the page (⌘R)."],
    Firefox: ["Click the permissions icon (the crossed-out camera) left of the address bar and remove the block.", "Reload the page, then try again."],
  }[BROWSER] || ["Click the site settings icon left of the address bar → Camera: Allow.", "Then press Try again."];
  return MAC ? [...site, "Still blocked? " + macos] : site;
}
let camAsking = false;
async function startCam() {
  if (camAsking) return;
  camAsking = true; camWaiting(true);
  if (stream) stream.getTracks().forEach((t) => t.stop());
  stream = null; camOk = false;
  const v = { width: { ideal: 1920 }, height: { ideal: 1080 } };
  try {
    // the camera picked in settings first; if it is gone, any camera
    if (cfg.deviceId) {
      try { stream = await navigator.mediaDevices.getUserMedia({ video: Object.assign({ deviceId: { exact: cfg.deviceId } }, v), audio: false }); }
      catch (e) { if (e && e.name === "NotAllowedError") throw e; cfg.deviceId = ""; saveCfg(); }
    }
    if (!stream) stream = await navigator.mediaDevices.getUserMedia({ video: v, audio: false });
    video.srcObject = stream; await video.play().catch(() => {});
    stream.getVideoTracks().forEach((t) => t.addEventListener("ended", () => { camOk = false; camError("none"); }));
    camOk = true; $("#camerr").classList.remove("on");
  } catch (e) {
    camError(await camReason(e));
  } finally { camAsking = false; camWaiting(false); }
  renderHome();
}
// sorts a getUserMedia failure: no device, blocked by the system, used by another app, blocked for this site,
// or the browser's question closed
async function camReason(e) {
  const n = (e && e.name) || "", m = String((e && e.message) || "");
  if (n === "NotFoundError" || n === "DevicesNotFoundError" || n === "OverconstrainedError") return "none";
  if (n === "NotReadableError" || n === "TrackStartError" || n === "AbortError") return /permission|system/i.test(m) ? "system" : "busy";
  if (n === "NotAllowedError" || n === "PermissionDeniedError") {
    let state = "prompt";
    try { state = (await navigator.permissions.query({ name: "camera" })).state; } catch (x) {}
    // Chrome on macOS: "Permission denied by system"; a site already allowed yet refused also means the system
    if (/system/i.test(m) || state === "granted") return "system";
    if (state === "prompt" && BROWSER !== "Safari") return "off";
    return "blocked";
  }
  try { const d = await navigator.mediaDevices.enumerateDevices(); if (!d.some((x) => x.kind === "videoinput")) return "none"; } catch (x) {}
  return "off";
}
function camWaiting(on) {
  const b = $("#cam-btn"); b.disabled = on;
  if (on) $("#cam-btn-label").textContent = "Waiting for the browser…";
}
function camError(kind) {
  if (!CAM_TITLE[kind]) kind = "off";
  const [title, btn] = CAM_TITLE[kind];
  $("#camerr-title").textContent = title; $("#cam-btn-label").textContent = btn;
  $("#camerr-help").replaceChildren(...camSteps(kind).map((t) => Object.assign(document.createElement("p"), { textContent: t })));
  $("#camerr").classList.add("on"); renderHome();
  if (screen !== "home" && screen !== "result") goHome();
}
function srcDims() {
  const w = video.videoWidth || 1920, h = video.videoHeight || 1080;
  return (cfg.rot || 0) % 180 ? { w: h, h: w } : { w, h };
}
// draws the rotated video centred on (cx, cy) at scale s, mirrored if asked
function drawCam(x, cx, cy, s, mirror) {
  const vw = video.videoWidth, vh = video.videoHeight; if (!vw) return;
  x.save(); x.translate(cx, cy); if (mirror) x.scale(-1, 1);
  x.rotate((cfg.rot || 0) * Math.PI / 180); x.scale(s, s);
  x.drawImage(video, -vw / 2, -vh / 2, vw, vh); x.restore();
}
function cropRect(w, h, ar) {
  let cw = w, ch = w / ar; if (ch > h) { ch = h; cw = h * ar; }
  return { x: (w - cw) / 2, y: (h - ch) / 2, w: cw, h: ch };
}

/* ---------- live drawing ---------- */
const homeC = $("#home-live"), homeX = homeC.getContext("2d");
const countC = $("#count-live"), countX = countC.getContext("2d");
let lastPrev = 0;
// the camera in a panel W x H, the selected format's frame clear and the rest under a light veil.
// cover = fill the panel (home); otherwise the whole frame is kept in view (countdown).
function drawFramed(x, W, H, ar, cover) {
  const d = srcDims(), r = cropRect(d.w, d.h, ar);
  let s = Math.max(W / d.w, H / d.h);
  if (!cover) s = Math.min(s, W / r.w, H / r.h);
  x.fillStyle = cover ? (T.camera || "#1A1920") : (T.paper || "#EDEDED"); x.fillRect(0, 0, W, H);
  if (!video.videoWidth) return;
  drawCam(x, W / 2, H / 2, s, !!cfg.mirror);
  const fw = Math.min(W, r.w * s), fh = Math.min(H, r.h * s), fx = (W - fw) / 2, fy = (H - fh) / 2;
  const cw = Math.min(W, d.w * s), ch = Math.min(H, d.h * s), cx = (W - cw) / 2, cy = (H - ch) / 2;
  x.save(); x.beginPath(); x.rect(cx, cy, cw, ch); x.rect(fx, fy, fw, fh);
  x.fillStyle = "rgba(255,255,255,.34)"; x.fill("evenodd"); x.restore();
}
function liveLoop(t) {
  if (screen === "home" && video.videoWidth) drawFramed(homeX, homeC.width, homeC.height, FMT[offered()[fmtIdx]].ar, true);
  if (screen === "count") drawFramed(countX, countC.width, countC.height, FMT[fmt].ar, false);
  if (screen === "formats" && video.videoWidth && t - lastPrev > 250) { lastPrev = t; updatePreviews(); }
  requestAnimationFrame(liveLoop);
}
function roundRect(x, l, t, w, h, r) { if (x.roundRect) x.roundRect(l, t, w, h, r); else x.rect(l, t, w, h); }

/* ---------- format cards with live previews (about 4 images/s) ---------- */
function buildCards() {
  const box = $("#cards"); box.textContent = "";
  const list = offered(); box.style.setProperty("--n", list.length);
  box.style.setProperty("--tile-size", list.length <= 3 ? "26px" : list.length === 4 ? "22px" : "19px");
  list.forEach((k, i) => {
    const f = FMT[k], b = document.createElement("button"); b.type = "button"; b.className = "card"; b.dataset.fmt = k; b.tabIndex = -1;
    const vis = document.createElement("div"); vis.className = "vis"; vis.appendChild(document.createElement("canvas"));
    const num = document.createElement("em"); num.textContent = String(i + 1).padStart(2, "0");
    const name = document.createElement("b"); name.className = "name"; name.textContent = f.name;
    const meta = document.createElement("span"); meta.className = "meta"; meta.textContent = f.meta;
    b.append(num, vis, name, meta); box.appendChild(b);
  });
}
function renderFormats() {
  $$(".card").forEach((c, i) => c.classList.toggle("sel", i === fmtIdx));
  const f = FMT[offered()[fmtIdx]] || FMT.cover;
  $("#fmt-name").textContent = f.name; $("#fmt-desc").textContent = f.meta + ". " + f.desc;
}
let prevTitle = null; const prevFrame = document.createElement("canvas");
function updatePreviews() {
  const d = srcDims(), sc = Math.min(1, 640 / Math.max(d.w, d.h));
  prevFrame.width = Math.round(d.w * sc); prevFrame.height = Math.round(d.h * sc); prevFrame._cache = null;
  drawCam(prevFrame.getContext("2d"), prevFrame.width / 2, prevFrame.height / 2, sc, !!cfg.mirror);
  const now = new Date(), shot = { canvas: prevFrame, at: now };
  if (prevTitle === null) prevTitle = HEADLINES[rand(HEADLINES, -1)];
  const meta = { num: pad3(info.next), at: now, time: hhmm(now), title: prevTitle };
  $$(".card").forEach((c) => {
    const k = c.dataset.fmt, out = composeAt(k, k === "strip" ? [shot, shot, shot] : shot, "natural", meta, 0.16);
    const cv = c.querySelector("canvas");
    if (cv.width !== out.width || cv.height !== out.height) { cv.width = out.width; cv.height = out.height; }
    cv.getContext("2d").drawImage(out, 0, 0);
  });
}

/* ---------- countdown and burst ---------- */
function chooseFormat(k) { fmt = k; takes = []; lastTitle = rand(HEADLINES, lastTitle); title = HEADLINES[lastTitle]; startTake(); }
function startTake() {
  clearTimers(); series = []; show("count");
  const n = FMT[fmt].shots;
  // squares: the shots of the burst (The Strip), or the takes so far for a single photo
  $("#bars").innerHTML = "<span></span>".repeat(n > 1 ? n : MAX_TAKES);
  if (n === 1) $$("#bars span").forEach((sq, i) => sq.classList.toggle("done", i < takes.length));
  shotLoop(0);
}
function shotLoop(i) {
  const n = FMT[fmt].shots;
  if (i >= n) { takes.push(n === 1 ? series[0] : series.slice()); pick = takes.length - 1; later(openChoose, 450); return; }
  if (i === 0) { lastLine = rand(COUNT_LINES, lastLine); $("#count-text").textContent = COUNT_LINES[lastLine]; }
  else $("#count-text").textContent = "Pose " + (i + 1) + ". Switch it up.";
  $("#count-step").textContent = FMT[fmt].name + " · " + (n === 1 ? "Take " + (takes.length + 1) + " of " + MAX_TAKES : "Photo " + (i + 1) + " of " + n);
  let left = Math.max(1, i === 0 ? cfg.d1 : cfg.d2);
  const num = $("#count-num");
  const tick = () => {
    if (left <= 0) {
      num.textContent = ""; num.classList.add("empty");
      capture(); $$("#bars span")[n === 1 ? takes.length : i].classList.add("done");
      later(() => shotLoop(i + 1), 650); return;
    }
    num.classList.remove("empty", "pop"); num.classList.toggle("two", left > 9); num.textContent = left; void num.offsetWidth; num.classList.add("pop");
    if (left <= 3) beep(left === 1 ? 990 : 660);
    left--; later(tick, 1000);
  };
  tick();
}
let actx = null;
function audio() { try { actx = actx || new (window.AudioContext || window.webkitAudioContext)(); } catch (e) {} return actx; }
function beep(freq) {
  const a = audio(); if (!a) return;
  try {
    const o = a.createOscillator(), g = a.createGain(), t = a.currentTime;
    o.frequency.value = freq; g.gain.setValueAtTime(0.18, t); g.gain.exponentialRampToValueAtTime(0.001, t + 0.15);
    o.connect(g); g.connect(a.destination); o.start(t); o.stop(t + 0.16);
  } catch (e) {}
}
function shutter() {
  const a = audio(); if (!a) return;
  try {
    const len = a.sampleRate * 0.12, buf = a.createBuffer(1, len, a.sampleRate), d = buf.getChannelData(0);
    for (let i = 0; i < len; i++) d[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / len, 3);
    const src = a.createBufferSource(), g = a.createGain(); g.gain.value = 0.5;
    src.buffer = buf; src.connect(g); g.connect(a.destination); src.start();
  } catch (e) {}
}
function capture() {
  const d = srcDims(), c = document.createElement("canvas"); c.width = d.w; c.height = d.h;
  drawCam(c.getContext("2d"), d.w / 2, d.h / 2, 1, !!cfg.mirrorOut);
  series.push({ canvas: c, at: new Date() });
  const f = $("#flash"); f.classList.remove("go"); void f.offsetWidth; f.classList.add("go");
  shutter();
}

/* ---------- filters ---------- */
// the last result is kept on the source canvas: the strip and the pick screen reuse it instead of filtering again
function filtered(src, ar, outW, filterId) {
  const key = ar + "|" + outW + "|" + filterId;
  if (src._cache && src._cache.key === key) return src._cache.c;
  const outH = Math.round(outW / ar), r = cropRect(src.width, src.height, ar);
  const c = document.createElement("canvas"); c.width = outW; c.height = outH;
  const x = c.getContext("2d", { willReadFrequently: true });
  x.imageSmoothingQuality = "high"; x.drawImage(src, r.x, r.y, r.w, r.h, 0, 0, outW, outH);
  const f = FILTERS[filterId] || FILTERS.natural, im = x.getImageData(0, 0, outW, outH), d = im.data, N = d.length;
  const hist = new Uint32Array(256); let sr = 0, sg = 0, sb = 0, cnt = 0, sl = 0;
  for (let i = 0; i < N; i += 16) { const l = (0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2]) | 0; hist[l]++; sl += l; sr += d[i]; sg += d[i + 1]; sb += d[i + 2]; cnt++; }
  const pct = (q) => { let acc = 0; const lim = cnt * q; for (let v = 0; v < 256; v++) { acc += hist[v]; if (acc >= lim) return v; } return 255; };
  const lo = Math.min(pct(0.006), 24), hi = Math.max(pct(0.997), 200);
  const mr = sr / cnt, mg = sg / cnt, mb = sb / cnt, m = (mr + mg + mb) / 3;
  const gain = (mc) => Math.min(1.25, Math.max(0.82, 1 + f.wb * (m / Math.max(mc, 1) - 1)));
  const mN = Math.min(0.9, Math.max(0.05, (sl / cnt - lo) / (hi - lo)));
  const ex = Math.min(1.35, Math.max(0.6, Math.log(f.target) / Math.log(mN)));
  const lut = (gc) => { const L = new Float32Array(256); for (let v = 0; v < 256; v++) { let t = (v * gc - lo) / (hi - lo); t = t < 0 ? 0 : t > 1 ? 1 : t; t = Math.pow(t, ex); t = t + f.curve * (t * t * (3 - 2 * t) - t); L[v] = 10 + t * 240; } return L; };
  const LR = lut(gain(mr)), LG = lut(gain(mg)), LB = lut(gain(mb));
  for (let i = 0; i < N; i += 4) {
    let r0 = LR[d[i]], g0 = LG[d[i + 1]], b0 = LB[d[i + 2]];
    const l = 0.299 * r0 + 0.587 * g0 + 0.114 * b0;
    if (f.mono) { r0 = g0 = b0 = l; }
    else {
      // gentle saturation: push already saturated colours less (skin under LEDs)
      const mx = Math.max(r0, g0, b0), mn = Math.min(r0, g0, b0), sat0 = mx > 0 ? (mx - mn) / mx : 0, k = 1 + (f.sat - 1) * (1 - sat0);
      r0 = l + (r0 - l) * k + f.warm; g0 = l + (g0 - l) * k + f.warm * 0.3; b0 = l + (b0 - l) * k - f.warm;
    }
    if (f.grain) { const n = (Math.random() + Math.random() - 1) * f.grain * (1.2 - l / 400); r0 += n; g0 += n; b0 += n; }
    d[i] = r0; d[i + 1] = g0; d[i + 2] = b0;
  }
  x.putImageData(im, 0, 0);
  const cx = outW / 2, cy = outH / 2, rr = Math.sqrt(outW * outW + outH * outH) / 2, g = x.createRadialGradient(cx, cy, rr * 0.45, cx, cy, rr);
  g.addColorStop(0, "rgba(0,0,0,0)"); g.addColorStop(1, "rgba(0,0,0," + f.vig + ")"); x.fillStyle = g; x.fillRect(0, 0, outW, outH);
  src._cache = { key, c };
  return c;
}

/* ---------- printed photos ---------- */
function font(x, size, weight, family, track) {
  if ("letterSpacing" in x) x.letterSpacing = (track || 0) + "px";
  x.font = (weight || 400) + " " + size + "px \"" + (family || UI) + "\", sans-serif";
}
// the event name and masthead (heavy, tight), the headline (bold), the small caps lines (date, number)
function display(x, size) { font(x, size, DW, DISPLAY, size * DT); }
function heading(x, size) { font(x, size, HW, DISPLAY, size * -0.045); }
function smallCaps(x, size) { font(x, size, 700, UI, size * 0.14); }
function fitSize(x, text, size, maxW, min) { for (; size > min; size -= 4) { display(x, size); if (x.measureText(text).width <= maxW) break; } display(x, size); return size; }
// cuts the text with "…" so it fits maxW in the current font
function ellipsize(x, text, maxW) {
  if (x.measureText(text).width <= maxW) return text;
  let t = text; while (t.length > 1 && x.measureText(t + "…").width > maxW) t = t.slice(0, -1);
  return t.trimEnd() + "…";
}
function wrap(x, text, maxW) {
  const words = text.split(" "), lines = []; let cur = "";
  words.forEach((w) => { const t = cur ? cur + " " + w : w; if (x.measureText(t).width > maxW && cur) { lines.push(cur); cur = w; } else cur = t; });
  if (cur) lines.push(cur); return lines;
}
// same number of lines as a plain wrap, but with the line breaks that make the lines most even
function wrapBalanced(x, text, maxW) {
  const lines = wrap(x, text, maxW), k = lines.length, w = text.split(" ");
  if (k < 2 || k > 3 || w.length > 14) return lines;
  const width = (a, b) => x.measureText(w.slice(a, b).join(" ")).width;
  let best = lines, bestW = Infinity;
  const tryIt = (cuts) => {
    const b = [0, ...cuts, w.length], ls = [], ws = [];
    for (let i = 0; i < b.length - 1; i++) { ls.push(w.slice(b[i], b[i + 1]).join(" ")); ws.push(width(b[i], b[i + 1])); }
    const m = Math.max(...ws); if (m <= maxW && m < bestW) { bestW = m; best = ls; }
  };
  for (let i = 1; i < w.length; i++) {
    if (k === 2) tryIt([i]);
    else for (let j = i + 1; j < w.length; j++) tryIt([i, j]);
  }
  return best;
}
// the largest size at which the text fits in maxLines lines; the last line is cut with "…" at the minimum size
function fitLines(x, text, maxW, size, min, maxLines, face = display) {
  let lines;
  for (;; size -= 4) {
    face(x, size); lines = wrapBalanced(x, text, maxW);
    if ((lines.length <= maxLines && lines.every((l) => x.measureText(l).width <= maxW)) || size <= min) break;
  }
  if (lines.length > maxLines) { lines = lines.slice(0, maxLines); lines[maxLines - 1] += " " + text.split(" ").slice(lines.join(" ").split(" ").length).join(" "); }
  lines = lines.map((l) => ellipsize(x, l, maxW));
  return { size, lines };
}
// darkens the bottom of a full-bleed photo so white text reads on it
function scrim(x, W, H, from, bottom) {
  const g = x.createLinearGradient(0, 0, 0, H);
  g.addColorStop(0, "rgba(0,0,0,0)"); g.addColorStop(from, "rgba(0,0,0,0)"); g.addColorStop(1, "rgba(0,0,0," + bottom + ")");
  x.fillStyle = g; x.fillRect(0, 0, W, H);
}
// the random headline, white, bottom left, up to 3 balanced lines
function headline(x, text, left, bottom, maxW, size, min) {
  const { size: sz, lines } = fitLines(x, text, maxW, size, min, 3, heading);
  heading(x, sz); x.fillStyle = "#FFFFFF"; x.textBaseline = "alphabetic";
  lines.forEach((ln, i) => x.fillText(ln, left, bottom - (lines.length - 1 - i) * sz * 1.04));
}
// a line of small capitals: text on the left, text on the right
function capsRow(x, left, right, y, l, r, size, color) {
  smallCaps(x, size); x.fillStyle = color; x.textBaseline = "alphabetic";
  const rw = r ? x.measureText(r).width : 0;
  x.textAlign = "right"; if (r) x.fillText(r, right, y);
  x.textAlign = "left"; x.fillText(ellipsize(x, l, right - left - rw - size * 2), left, y);
}
const eventName = () => L.caps(info.event || "Photo booth");
const mastheadText = () => L.caps(P.masthead || info.event || "Photo booth");
const dayCaps = (d) => shortDate(d).toUpperCase();
function canvasOf(W, H, S) { const c = document.createElement("canvas"); c.width = Math.round(W * S); c.height = Math.round(H * S); const x = c.getContext("2d"); x.scale(S, S); return [c, x]; }
// The Cover and The Cover XL: the photo full bleed, the masthead band in the event colour on top, the headline below
function coverLike(shot, f, meta, S, W, H, ar, k) {
  const [c, x] = canvasOf(W, H, S), pad = Math.round(48 * k);
  x.drawImage(filtered(shot.canvas, ar, Math.round(W * S), f), 0, 0, W, H); scrim(x, W, H, 0.55, 0.6);
  const m = mastheadText(), sz = fitSize(x, m, Math.round(150 * k), W - 2 * pad, 56), cs = Math.round(22 * k);
  const top = Math.round(40 * k), band = top + sz * 0.78 + Math.round(22 * k) + cs + Math.round(30 * k);
  x.fillStyle = L.event; x.fillRect(0, 0, W, band);
  display(x, sz); x.fillStyle = L.eventInk; x.textBaseline = "alphabetic"; x.fillText(ellipsize(x, m, W - 2 * pad), pad - sz * 0.04, top + sz * 0.74);
  const left = [P.masthead ? info.event : "", dayCaps(meta.at)].filter(Boolean).join(" · ").toUpperCase();
  capsRow(x, pad, W - pad, band - Math.round(30 * k), left, "NO. " + meta.num + " · " + meta.time, cs, L.eventInk);
  const lw = drawLogo(x, W - pad, H - pad, 200 * k, 56 * k, true);
  headline(x, meta.title, pad, H - pad, (W - 2 * pad) * (ar < 1 ? 1 : 0.75) - (lw ? lw + 32 : 0), Math.round(84 * k), 48);
  return c;
}
function composeCover(shot, f, meta, S) { return coverLike(shot, f, meta, S, 1080, 1350, 4 / 5, 1); }
function composeCoverXL(shot, f, meta, S) { return coverLike(shot, f, meta, S, 1500, 1000, 3 / 2, 1.1); }
// The Landscape: the photo full bleed, the event name and the date in white at the bottom
function composeLandscape(shot, f, meta, S) {
  const W = 1500, H = 1000, [c, x] = canvasOf(W, H, S), pad = 56;
  x.drawImage(filtered(shot.canvas, 3 / 2, Math.round(W * S), f), 0, 0, W, H); scrim(x, W, H, 0.5, 0.65);
  const lw = drawLogo(x, W - pad, H - pad - 44, 220, 56, true);
  const { size, lines } = fitLines(x, eventName(), Math.min(1100, W - 2 * pad - (lw ? lw + 32 : 0)), 104, 44, 2);
  display(x, size); x.fillStyle = "#FFFFFF"; x.textBaseline = "alphabetic";
  lines.forEach((ln, i) => x.fillText(ln, pad - size * 0.04, H - pad - 56 - (lines.length - 1 - i) * size * 0.9));
  capsRow(x, pad, W - pad, H - pad, dayCaps(meta.at) + " · " + meta.time, "NO. " + meta.num, 24, "#FFFFFF");
  return c;
}
// The Strip: three 4:3 photos on paper, the footer filled with the event colour
function composeStrip(list, f, meta, S) {
  const W = 600, H = 1800, [c, x] = canvasOf(W, H, S), m = 38, pw = W - 2 * m, ph = Math.round(pw * 3 / 4), gap = 26;
  x.fillStyle = P.bg; x.fillRect(0, 0, W, H);
  list.forEach((sh, i) => {
    const top = m + i * (ph + gap);
    x.save(); x.beginPath(); roundRect(x, m, top, pw, ph, R * 0.6); x.clip();
    x.drawImage(filtered(sh.canvas, 4 / 3, Math.round(pw * S), f), m, top, pw, ph); x.restore();
  });
  const ft = m + 3 * ph + 2 * gap + 13, fp = 44;
  x.fillStyle = L.event; x.fillRect(0, ft, W, H - ft);
  const { size, lines } = fitLines(x, eventName(), W - 2 * fp, 104, 40, 3);
  display(x, size); x.fillStyle = L.eventInk; x.textBaseline = "alphabetic";
  lines.forEach((ln, i) => x.fillText(ln, fp - size * 0.04, ft + fp + size * 0.74 + i * size * 0.9));
  drawLogo(x, W - fp, H - fp - 48, 200, 64, false);
  capsRow(x, fp, W - fp, H - fp, dayCaps(meta.at) + " · " + meta.time, "NO. " + meta.num, 22, L.eventInk);
  return c;
}
// The Print: a square photo on paper, the event name and the date in ink below
function composePrint(shot, f, meta, S) {
  const W = 1080, H = 1350, [c, x] = canvasOf(W, H, S);
  x.fillStyle = P.bg; x.fillRect(0, 0, W, H);
  x.save(); x.beginPath(); roundRect(x, 60, 60, 960, 960, R * 0.6); x.clip();
  x.drawImage(filtered(shot.canvas, 1, Math.round(960 * S), f), 60, 60, 960, 960); x.restore();
  const lw = drawLogo(x, W - 60, H - 112, 220, 64, false);
  const { size, lines } = fitLines(x, eventName(), lw ? 960 - lw - 32 : 960, 104, 44, 2);
  display(x, size); x.fillStyle = P.text; x.textBaseline = "alphabetic";
  lines.forEach((ln, i) => x.fillText(ln, 60 - size * 0.04, H - 116 - (lines.length - 1 - i) * size * 0.9));
  capsRow(x, 60, W - 60, H - 60, dayCaps(meta.at) + " · " + meta.time, "NO. " + meta.num, 24, P.muted);
  return c;
}
const SIZES = { landscape: [1500, 1000], coverxl: [1500, 1000], cover: [1080, 1350], print: [1080, 1350], strip: [600, 1800] };
// width of the photo inside each layout, to avoid upscaling a small camera picture too much
const PHOTO_W = { landscape: 1500, coverxl: 1500, cover: 1080, print: 960, strip: 524 };
function composeAt(k, take, f, meta, S) {
  const c = k === "cover" ? composeCover(take, f, meta, S) : k === "coverxl" ? composeCoverXL(take, f, meta, S)
    : k === "landscape" ? composeLandscape(take, f, meta, S) : k === "print" ? composePrint(take, f, meta, S) : composeStrip(take, f, meta, S);
  drawFrame(c);
  return c;
}
const takeTime = (t) => (Array.isArray(t) ? t[0].at : t.at);
const firstShot = (t) => (Array.isArray(t) ? t[0] : t);
function metaFor(t) { const at = takeTime(t); return { num: pad3(info.next), at, time: hhmm(at), title }; }
function preview(t, boxW, boxH) { const s = SIZES[fmt]; return composeAt(fmt, t, filter, metaFor(t), Math.min(boxW / s[0], boxH / s[1]) * 1.5); }
function outputScale(t) {
  const c = firstShot(t).canvas, r = cropRect(c.width, c.height, FMT[fmt].ar);
  return Math.min(1.5, Math.max(1, r.w / PHOTO_W[fmt]));
}

/* ---------- choose ---------- */
function openChoose() {
  const n = takes.length;
  $("#choose-step").textContent = "Step 3 / 3 · Take " + n + " of " + MAX_TAKES;
  $("#choose-title").textContent = n === 1 ? (fmt === "strip" ? "Do we keep the strip?" : "Do we keep it?") : "Which one do we keep?";
  $("#retake-btn").style.display = n < MAX_TAKES ? "" : "none";
  $("#s-choose .plane-title").style.fontSize = "";
  renderChoose(); show("choose");
}
function renderChoose() {
  $$("[data-filter]").forEach((b) => b.classList.toggle("sel", b.dataset.filter === filter));
  const n = takes.length;
  $("#choose-hint").textContent = n > 1 ? "← → photo" : FMT[fmt].name;
  const box = $("#shots"); box.textContent = "";
  for (let i = 0; i < MAX_TAKES; i++) {
    if (i >= n) {
      const s = document.createElement("div"); s.className = "slot";
      const b = document.createElement("b"); b.textContent = "Take " + (i + 1); s.appendChild(b);
      if (i === n) s.appendChild(document.createTextNode("If you start over (R)"));
      box.appendChild(s); continue;
    }
    const b = document.createElement("button"); b.type = "button"; b.className = "shot" + (i === pick ? " sel" : "");
    b.setAttribute("aria-label", "Pick take " + (i + 1));
    // the preview is drawn at 1.5x; its shown size is fitted to the tile here (CSS can't size it from the grid)
    const cv = preview(takes[i], 250, 470), k = Math.min(250 / cv.width, 470 / cv.height);
    cv.style.width = Math.round(cv.width * k) + "px"; cv.style.height = Math.round(cv.height * k) + "px";
    b.appendChild(cv);
    const num = document.createElement("em"); num.textContent = String(i + 1).padStart(2, "0"); b.appendChild(num);
    const badge = document.createElement("span"); badge.className = "kept"; badge.textContent = "Selected"; b.appendChild(badge);
    b.addEventListener("click", () => { pick = i; renderChoose(); armIdle(); });
    box.appendChild(b);
  }
}
function setFilter(id) { filter = id; renderChoose(); armIdle(); }
function retake() { if (takes.length < MAX_TAKES) startTake(); }
// discarding throws every take away, so it takes a second press within 3 s
function discard() {
  if (discardArmed) { goHome(); return; }
  $("#discard-label").textContent = "Press again to discard"; $("#discard-btn").classList.add("armed");
  discardArmed = setTimeout(disarmDiscard, 3000);
}
function disarmDiscard() { clearTimeout(discardArmed); discardArmed = null; $("#discard-label").textContent = "Discard"; $("#discard-btn").classList.remove("armed"); }

/* ---------- keep: save in the album ---------- */
function toBlob(c) { return new Promise((res, rej) => c.toBlob((b) => (b ? res(b) : rej(new Error("no image"))), "image/jpeg", 0.92)); }
async function keep() {
  if (busy || !takes.length) return; busy = true; clearTimers(); show("busy");
  $("#save-err").classList.remove("on");
  try {
    await new Promise((r) => setTimeout(r, 30));
    const t = takes[pick], meta = metaFor(t);
    const blob = await toBlob(composeAt(fmt, t, filter, meta, outputScale(t)));
    const r = await fetch("/api/photo?format=" + fmt, { method: "POST", headers: { "Content-Type": "image/jpeg" }, body: blob });
    const saved = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(saved.error || "the booth server answered " + r.status);
    if (resUrl) URL.revokeObjectURL(resUrl);
    resUrl = URL.createObjectURL(blob); $("#res-img").src = resUrl;
    $("#res-photo").classList.toggle("full", fmt === "cover"); // The Cover fills the 4:5 cell edge to edge
    $("#res-num").textContent = pad3(saved.num);
    $("#res-kept").textContent = "Kept · " + FMT[fmt].name;
    $("#res-fmt").textContent = FMT[fmt].name + (fmt === "strip" ? "" : " " + FMT[fmt].meta.split("· ")[1]);
    $("#res-filter").textContent = filter === "bw" ? "B&W" : "Natural";
    info.next = saved.num + 1; prevTitle = null;
    show("result"); startReturn(RETURN_S);
  } catch (e) {
    // keep the takes: the guest can try again
    console.warn("save", e);
    const why = e instanceof TypeError ? "the booth server is off" : e.message;
    $("#save-err").textContent = "The photo couldn't be saved (" + why + "). Press SPACE to try again.";
    $("#save-err").classList.add("on"); renderChoose(); show("choose");
  } finally { busy = false; }
}
function startReturn(sec) {
  clearTimers(); let left = sec;
  const step = () => {
    if (screen !== "result") return;
    $("#res-back").textContent = left + " s";
    $("#res-bar").style.width = (left / sec * 100) + "%";
    if (left <= 0) { goHome(); return; } left--; later(step, 1000);
  };
  step();
}

/* ---------- actions and keys ---------- */
function primary() {
  if (performance.now() < lockUntil) return;
  if (screen === "home") {
    if (!camOk) { startCam(); return; }
    const list = offered();
    if (list.length === 1) { chooseFormat(list[0]); return; }
    fmtIdx = Math.min(fmtIdx, list.length - 1); renderFormats(); show("formats");
  }
  else if (screen === "formats") chooseFormat(offered()[fmtIdx]);
  else if (screen === "choose") keep();
  else if (screen === "result") goHome();
}
function back() {
  if (screen === "formats" || screen === "result") goHome();
  else if (screen === "choose") discard();
  else if (screen === "count") {
    clearTimers();
    if (takes.length) openChoose(); else if (offered().length > 1) { renderFormats(); show("formats"); } else goHome();
  }
}
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-act],[data-fmt],[data-filter],[data-home-fmt]"); if (!b || b.disabled) return;
  if (b.dataset.homeFmt) { fmtIdx = offered().indexOf(b.dataset.homeFmt); renderTiles(); return; }
  if (b.dataset.fmt) { fmtIdx = offered().indexOf(b.dataset.fmt); renderFormats(); chooseFormat(b.dataset.fmt); return; }
  if (b.dataset.filter) { setFilter(b.dataset.filter); return; }
  const a = b.dataset.act;
  if (a === "start") primary(); else if (a === "keep") keep(); else if (a === "retake") retake(); else if (a === "back") back();
  else if (a === "discard") discard(); else if (a === "done") goHome(); else if (a === "settings") openSettings();
  else if (a === "camera") startCam();
});
document.addEventListener("keydown", (e) => {
  if ($("#settings").classList.contains("on")) { if (e.key === "Escape") closeSettings(); return; }
  if (e.repeat) { if (e.key === " ") e.preventDefault(); return; } // a held key must not run through several screens
  const k = e.key; armIdle();
  if (k === "Enter" && e.target.closest && e.target.closest("a[href]")) return; // a focused link (Album) opens itself
  if (k === " " || k === "Enter") { e.preventDefault(); primary(); }
  else if (k === "ArrowRight" || k === "ArrowLeft") {
    const dir = k === "ArrowRight" ? 1 : -1, n = offered().length;
    if (screen === "formats") { fmtIdx = (fmtIdx + dir + n) % n; renderFormats(); }
    else if (screen === "home") { fmtIdx = (fmtIdx + dir + n) % n; renderTiles(); }
    else if (screen === "choose" && takes.length > 1) { pick = (pick + dir + takes.length) % takes.length; renderChoose(); }
  }
  else if ((k === "ArrowUp" || k === "ArrowDown") && screen === "choose") { e.preventDefault(); const i = FILTER_IDS.indexOf(filter); setFilter(FILTER_IDS[(i + (k === "ArrowDown" ? 1 : -1) + FILTER_IDS.length) % FILTER_IDS.length]); }
  else if (k === "Escape" || k === "Backspace") { e.preventDefault(); back(); }
  else if ((k === "r" || k === "R") && screen === "choose") retake();
  else if ((k === "n" || k === "N") && screen === "choose") discard();
  else if ((k === "p" || k === "P") && screen === "home") openSettings();
  else if (k === "f" || k === "F") { if (document.fullscreenElement) document.exitFullscreen(); else document.documentElement.requestFullscreen().catch(() => {}); }
});

/* ---------- settings ---------- */
async function openSettings() {
  if (screen !== "home") return;
  const sel = $("#set-cam"); sel.textContent = "";
  try {
    const devs = (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "videoinput");
    devs.forEach((d, i) => { const o = document.createElement("option"); o.value = d.deviceId; o.textContent = d.label || "Camera " + (i + 1); sel.appendChild(o); });
    const cur = stream && stream.getVideoTracks()[0] && stream.getVideoTracks()[0].getSettings().deviceId;
    sel.value = cfg.deviceId || cur || (devs[0] && devs[0].deviceId) || "";
  } catch (e) {}
  $("#set-mirror").checked = !!cfg.mirror; $("#set-mirror-out").checked = !!cfg.mirrorOut; setRot(cfg.rot || 0);
  $("#set-d1").value = cfg.d1; $("#set-d2").value = cfg.d2;
  const box = $("#set-formats"); box.textContent = "";
  FMT_IDS.forEach((k) => {
    const l = document.createElement("label"), c = document.createElement("input"), g = document.createElement("span"), t = document.createElement("span");
    c.type = "checkbox"; c.value = k; c.checked = offered().includes(k); c.addEventListener("change", fillStart);
    g.className = "glyph g-" + k; g.style.setProperty("--ar", FMT[k].ar); t.className = "fname"; t.textContent = FMT[k].name.replace(/^The /, "");
    l.title = FMT[k].name + " · " + FMT[k].meta; l.append(c, g, t); box.appendChild(l);
  });
  fillStart();
  $("#set-info").textContent = "Next photo: no. " + pad3(info.next) + ". Photos are saved in the album folder on this computer.";
  $("#settings").classList.add("on");
}
function setRot(r) { $$("#set-rot input").forEach((i) => { i.checked = i.value === String(r); }); }
// − / + next to the countdown fields, kept between 1 and 15 s
$$("#set-form [data-step]").forEach((b) => b.addEventListener("click", () => {
  const [id, d] = b.dataset.step.split(":"), f = $("#" + id);
  f.value = Math.min(15, Math.max(1, (parseInt(f.value, 10) || 0) + Number(d)));
}));
function checkedFormats() { return $$("#set-formats input").filter((c) => c.checked).map((c) => c.value); }
function fillStart() {
  const sel = $("#set-default"), list = checkedFormats().length ? checkedFormats() : ["cover"], cur = sel.value || cfg.start;
  sel.textContent = "";
  list.forEach((k) => { const o = document.createElement("option"); o.value = k; o.textContent = FMT[k].name; sel.appendChild(o); });
  sel.value = list.includes(cur) ? cur : list[0];
}
async function closeSettings() {
  const n = (v, d) => { const x = parseInt(v, 10); return isFinite(x) ? Math.min(15, Math.max(1, x)) : d; };
  const newCam = $("#set-cam").value, camChanged = newCam && newCam !== cfg.deviceId;
  cfg.mirror = $("#set-mirror").checked; cfg.mirrorOut = $("#set-mirror-out").checked; cfg.rot = parseInt(($("#set-rot input:checked") || {}).value, 10) || 0;
  cfg.d1 = n($("#set-d1").value, 5); cfg.d2 = n($("#set-d2").value, 3);
  cfg.formats = checkedFormats().length ? checkedFormats() : ["cover"]; cfg.start = $("#set-default").value || cfg.formats[0];
  if (newCam) cfg.deviceId = newCam; saveCfg();
  $("#settings").classList.remove("on");
  buildCards(); fmtIdx = startIdx(); renderHome();
  if (camChanged || !camOk) await startCam();
}
$("#set-close").addEventListener("click", closeSettings);
// the flash plays once: without this it would replay each time the countdown screen shows again
$("#flash").addEventListener("animationend", () => $("#flash").classList.remove("go"));

/* ---------- start ---------- */
(async function start() {
  try { const r = await fetch("/api/info"); if (r.ok) info = Object.assign(info, await r.json()); } catch (e) {}
  document.title = (info.event ? info.event + " · " : "") + "Photo booth";
  fmtIdx = startIdx(); buildCards(); renderHome(); renderFormats();
  await Promise.all([loadImages(), document.fonts.load(DW + " 100px \"" + DISPLAY + "\""), document.fonts.load("500 20px \"" + UI + "\"")]).catch(() => {});
  await startCam(); requestAnimationFrame(liveLoop);
})();

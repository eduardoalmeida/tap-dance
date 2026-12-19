/* Tap Dance Player - interactive version of the video renderer.
 * Canvas uses a fixed logical size (W x H) scaled to the window.
 *
 * Runs in two hosts with the same API (api/library, api/session, api/script, audio):
 *   - the desktop GUI (tapdance gui, Python server), mouse + keyboard
 *   - the Android TV app (WebView, window.TapTV bridge), driven by the remote
 */
"use strict";

const TV = !!window.TapTV;

const W = 1280, H = 640;
const FOOT = { R: "#ff8a3d", L: "#40baff" };
const GOLD = "#ffd250", TEXT = "#f0f0f5", DIM = "#9696aa", FAINT = "#555569";
const SECTION_COLORS = ["#785ac8", "#3c9682", "#be5a6e", "#b48c3c", "#5078be", "#969646"];
const FONT = '"Segoe UI", Roboto, system-ui, sans-serif';
const font = (size, bold = true) => `${bold ? "bold " : ""}${size}px ${FONT}`;

// layout
const STRIP = { x0: 30, x1: W - 30, y0: 16, y1: 40 };
const NOW_X = 250;
const LANE = { L: 482, R: 576 };
const LANE_H = 74;
const HW_TOP = LANE.L - LANE_H / 2, HW_BOT = LANE.R + LANE_H / 2;
const COUNTS_Y = 430;
const FEET = { L: 960, R: 1125, cy: 228 };

const $ = (id) => document.getElementById(id);
const audio = $("audio");
const canvas = $("stage");
const ctx = canvas.getContext("2d");

const S = {
  session: null, script: null, moves: [], sounds: [], soundT: [], moveT: [], phrases: [],
  beats: [], downbeat: 0, duration: 1, pps: 230, actions: {},
  rate: 1, loop: null, loopOn: false, clicks: false,
  drag: null, hits: [], hover: null, scale: 1,
  lastAT: 0, lastPerf: 0, prevT: 0,
  library: null, songId: null, screen: "library", zone: "stage",
  renderScale: 1, frameGaps: [], lastFrame: 0,
};
const getJSON = async (url) => {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url}: ${r.status}`);
  return r.json();
};
const esc = (x) => String(x).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

// ------------------------------------------------------------------ helpers
const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
const mmss = (t, tenths = false) => {
  t = Math.max(0, t);
  const m = Math.floor(t / 60), s = t - m * 60;
  return tenths ? `${m}:${s.toFixed(1).padStart(4, "0")}` : `${m}:${String(Math.floor(s)).padStart(2, "0")}`;
};
function bisectRight(arr, x) {
  let lo = 0, hi = arr.length;
  while (lo < hi) { const mid = (lo + hi) >> 1; if (arr[mid] <= x) lo = mid + 1; else hi = mid; }
  return lo;
}
const bisectLeft = (arr, x) => {
  let lo = 0, hi = arr.length;
  while (lo < hi) { const mid = (lo + hi) >> 1; if (arr[mid] < x) lo = mid + 1; else hi = mid; }
  return lo;
};
function rgba(hex, a) {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
}
function rr(x, y, w, h, r) {
  ctx.beginPath();
  if (ctx.roundRect) { ctx.roundRect(x, y, w, h, r); return; }
  // older WebViews (Chrome < 99, e.g. Android TV images with WebView 90)
  r = Math.max(0, Math.min(r, Math.abs(w) / 2, Math.abs(h) / 2));
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}
function text(str, x, y, f, color, align = "left", base = "alphabetic") {
  ctx.font = f; ctx.fillStyle = color; ctx.textAlign = align; ctx.textBaseline = base;
  ctx.fillText(str, x, y);
}

// ------------------------------------------------------------------ loading
async function init() {
  document.body.classList.toggle("tv", TV);
  audio.preservesPitch = true;
  bindUI();
  resize();
  requestAnimationFrame(frame);
  S.library = await getJSON("api/library");
  // the desktop GUI serves one song: go straight to it; the TV always starts at the library
  if (!TV && S.library.songs.length === 1) await openSong(S.library.songs[0].id);
  else showLibrary();
}

async function openSong(id) {
  const loading = $("loading");
  loading.textContent = "Loading song…";
  loading.classList.remove("hidden");
  showScreen("player");
  S.songId = id;
  S.script = null;
  const q = `song=${encodeURIComponent(id)}`;
  S.session = await getJSON(`api/session?${q}`);
  $("title").textContent = S.session.title;
  document.title = `${S.session.title} - Tap Dance Player`;
  const sel = $("level");
  sel.innerHTML = "";
  for (const lvl of S.session.levels) {
    const o = document.createElement("option"); o.value = lvl; o.textContent = lvl; sel.appendChild(o);
  }
  sel.value = S.session.initial;
  audio.addEventListener("canplay", () => loading.classList.add("hidden"), { once: true });
  audio.src = `audio?${q}`;
  await loadScript(S.session.initial);
  updateLevelButton();
  S.zone = "stage";
}

function showScreen(name) {
  S.screen = name;
  $("library").classList.toggle("hidden", name !== "library");
  $("player").classList.toggle("hidden", name !== "player");
  if (name === "player") resize();
}

// ------------------------------------------------------------------ library
function showLibrary() {
  audio.pause();
  showScreen("library");
  renderLibrary();
}
async function refreshLibrary() {
  S.library = await getJSON("api/library");
  renderLibrary();
}
function renderLibrary() {
  const lib = S.library || { songs: [], folders: [] };
  const list = $("songs");
  list.innerHTML = "";
  if (!lib.songs.length) {
    list.innerHTML = `<p class="empty">No songs found yet.</p>`;
  }
  for (const song of lib.songs) {
    const b = document.createElement("button");
    b.className = "song nav";
    const meta = [song.levels.join(" · ")];
    if (song.tempo) meta.push(`${Math.round(song.tempo)} BPM`);
    if (song.duration) meta.push(mmss(song.duration));
    b.innerHTML = `<span class="t">${esc(song.title)}</span><span class="m">${esc(meta.join("  ·  "))}</span>`;
    b.onclick = () => openSong(song.id).catch(showError);
    list.appendChild(b);
  }
  $("folders").innerHTML = (lib.folders || []).map((f) => `<li>${esc(f)}</li>`).join("");
  $("libhelp").textContent = lib.help || "";
  $("pick").classList.toggle("hidden", !lib.canPick);
  $("forget").classList.toggle("hidden", !lib.picked);
  if (TV) focusFirst(libraryItems());
}
const libraryItems = () => [...document.querySelectorAll("#library button")].filter((b) => b.offsetParent);
window.onFolderPicked = () => refreshLibrary().catch(showError);
function showError(e) {
  console.error(e);
  const l = $("loading");
  l.textContent = `Error: ${e.message || e}`;
  l.classList.remove("hidden");
}

async function loadScript(level) {
  const sc = await getJSON(`api/script?song=${encodeURIComponent(S.songId)}&level=${encodeURIComponent(level)}`);
  S.script = sc;
  S.level = level;
  S.actions = sc.actions || S.session.actions || {};
  S.moves = sc.moves;
  S.moveT = S.moves.map((m) => m.start);
  S.sounds = [];
  for (const m of S.moves) for (const s of m.sounds) S.sounds.push({ ...s, move: m });
  S.sounds.sort((a, b) => a.t - b.t);
  S.soundT = S.sounds.map((s) => s.t);
  S.beats = sc.beats;
  S.downbeat = sc.downbeat;
  S.duration = sc.song.duration;
  // phrases = consecutive moves with the same section + phrase number
  S.phrases = [];
  for (const m of S.moves) {
    const last = S.phrases[S.phrases.length - 1];
    const first = m.sounds.length ? Math.min(m.start, m.sounds[0].t) : m.start;
    if (last && last.section === m.section && last.phrase === m.phrase && Math.abs(last.end - m.start) < 0.05) {
      last.end = m.end; last.moves.push(m);
    } else {
      S.phrases.push({ section: m.section, phrase: m.phrase, start: first, end: m.end, moves: [m] });
    }
  }
  const gaps = [];
  for (let i = 1; i < S.soundT.length; i++) { const g = S.soundT[i] - S.soundT[i - 1]; if (g > 1e-3) gaps.push(g); }
  gaps.sort((a, b) => a - b);
  const fast = gaps.length ? gaps[Math.floor(gaps.length / 10)] : 0.5;
  S.pps = clamp(40 / fast, 230, 400);
  const felt = sc.song.feel === "half time" ? ` · half-time feel (${Math.round(sc.song.felt_tempo)})` : "";
  $("tempo").textContent = `${Math.round(sc.song.tempo)} BPM${felt} · counted in 8s · ${S.moves.length} steps`;
  S.loop = null;
  if (S.loopOn) S.loop = phraseAt(currentTime());
}

// ------------------------------------------------------------------ time
function currentTime() {
  if (S.drag && S.drag.t !== undefined) return S.drag.t;
  const at = audio.currentTime;
  const now = performance.now();
  if (at !== S.lastAT) { S.lastAT = at; S.lastPerf = now; }
  if (audio.paused) return at;
  return at + Math.min(0.1, ((now - S.lastPerf) / 1000) * audio.playbackRate);
}
function seek(t, keepLoop = false) {
  t = clamp(t, 0, S.duration - 0.01);
  audio.currentTime = t;
  S.lastAT = t; S.lastPerf = performance.now(); S.prevT = t;
  // seeking somewhere else while looping: loop the phrase you landed in
  if (S.loopOn && !keepLoop && (!S.loop || t < S.loop.start - 0.1 || t >= S.loop.end)) S.loop = phraseAt(t + 0.05);
}
function moveIndexAt(t) { return bisectRight(S.moveT, t + 1e-3) - 1; }
function phraseAt(t) {
  for (const p of S.phrases) if (t >= p.start - 0.01 && t < p.end) return p;
  // before the first phrase / in a gap: the next one
  return S.phrases.find((p) => p.start > t) || S.phrases[S.phrases.length - 1] || null;
}
function moveSeekTime(m) { return m.sounds.length ? Math.min(m.start, m.sounds[0].t) - 0.03 : m.start; }

function togglePlay() {
  if (S.clicks) ensureAudioCtx();
  if (audio.paused) audio.play(); else audio.pause();
}
function setRate(r) {
  S.rate = r;
  audio.playbackRate = r;
  document.querySelectorAll(".speed").forEach((b) => b.classList.toggle("active", Number(b.dataset.rate) === r));
}
function stepMove(dir) {
  const t = currentTime();
  let i = moveIndexAt(t);
  if (dir < 0 && i >= 0 && t - moveSeekTime(S.moves[i]) > 0.25) dir = 0; // first: back to start of current
  i = clamp(i + dir, 0, S.moves.length - 1);
  seek(moveSeekTime(S.moves[i]));
}
function stepPhrase(dir) {
  const t = currentTime();
  let i = S.phrases.indexOf(phraseAt(t));
  if (dir < 0 && i >= 0 && t - S.phrases[i].start > 0.5) dir = 0;
  i = clamp(i + dir, 0, S.phrases.length - 1);
  seek(S.phrases[i].start - 0.03);
}

// ------------------------------------------------------------------ tap sounds
// Sounds are scheduled slightly ahead on the audio clock (not fired from the
// animation loop) so they stay tight even at 60 fps jitter.
const taps = new TapSynth();
const TAP_LOOKAHEAD = 0.12; // seconds of real time scheduled ahead
function ensureAudioCtx() { taps.ensure(); }
function resetTaps() {
  taps.cancel();
  S.tapUntil = audio.currentTime - 0.002;
}
function scheduleTaps(t) {
  if (!S.clicks || audio.paused || S.drag) return;
  const horizon = t + TAP_LOOKAHEAD * S.rate;
  if (S.tapUntil === undefined || S.tapUntil < t - 0.5 || S.tapUntil > horizon + 0.5) S.tapUntil = t - 0.002;
  const a = bisectRight(S.soundT, S.tapUntil), b = bisectRight(S.soundT, horizon);
  const now = taps.now();
  for (let i = a; i < b; i++) {
    const s = S.sounds[i];
    if (S.loopOn && S.loop && s.t >= S.loop.end) break; // the loop jumps back before these
    taps.play(s.action, s.foot, now + (s.t - t) / S.rate, s.move.accent);
  }
  S.tapUntil = Math.max(S.tapUntil, horizon);
}
/** Play the sounds of one move now, at the current speed (preview while paused). */
function auditionMove(m) {
  if (!m.sounds.length) return;
  taps.ensure();
  taps.cancel();
  const t0 = m.sounds[0].t, now = taps.now() + 0.05;
  for (const s of m.sounds) taps.play(s.action, s.foot, now + (s.t - t0) / S.rate, m.accent);
}

// ------------------------------------------------------------------ frame
function frame(now) {
  if (S.screen !== "player" || !S.script) { S.lastFrame = 0; requestAnimationFrame(frame); return; }
  watchFrameRate(now);
  const t = currentTime();
  // loop the phrase
  if (S.loopOn && S.loop && !audio.paused && !S.drag && t >= S.loop.end) {
    seek(S.loop.start - 0.03, true);
  }
  scheduleTaps(t);
  S.prevT = t;
  draw(t);
  $("time").textContent = `${mmss(t, true)} / ${mmss(S.duration)}`;
  $("play").textContent = audio.paused ? "▶" : "❚❚";
  requestAnimationFrame(frame);
}

function draw(t) {
  ctx.setTransform(S.scale, 0, 0, S.scale, 0, 0);
  const g = ctx.createLinearGradient(0, 0, 0, H);
  g.addColorStop(0, "#12121e"); g.addColorStop(1, "#221a30");
  ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
  if (!S.script) return;
  drawStrip(t);
  drawHighway(t);
  drawWheel(t);
  drawFeet(t);
  const first = S.moves.length ? moveSeekTime(S.moves[0]) : 0;
  if (t < first - 0.01) drawCountdown(t, first); else drawNowNext(t);
}

// ------------------------------------------------------------------ section strip (scrubber)
function drawStrip(t) {
  const { x0, x1, y0, y1 } = STRIP;
  const labels = [...new Set(S.script.sections.map((s) => s.label))].filter((l) => l !== "pickup").sort();
  const X = (tt) => x0 + ((x1 - x0) * clamp(tt, 0, S.duration)) / S.duration;
  for (const sec of S.script.sections) {
    const a = X(sec.start), b = X(sec.end);
    ctx.fillStyle = sec.label === "pickup" ? FAINT : SECTION_COLORS[labels.indexOf(sec.label) % SECTION_COLORS.length];
    ctx.fillRect(a, y0, Math.max(1, b - a - 2), y1 - y0);
    if (b - a > 22 && sec.label !== "pickup") text(sec.label, a + 6, y0 + 17, font(13), TEXT);
  }
  if (S.loopOn && S.loop) {
    ctx.fillStyle = "rgba(255,210,80,0.35)";
    ctx.fillRect(X(S.loop.start), y0 - 4, Math.max(3, X(S.loop.end) - X(S.loop.start)), y1 - y0 + 8);
  }
  // playhead with a knob you can drag
  const px = X(t);
  ctx.fillStyle = TEXT;
  ctx.fillRect(px - 1.5, y0 - 7, 3, y1 - y0 + 14);
  ctx.beginPath(); ctx.arc(px, y1 + 9, 7, 0, Math.PI * 2); ctx.fill();
}

// ------------------------------------------------------------------ highway
function countOfBeat(i) { return ((((i - S.downbeat) % 8) + 8) % 8) + 1; }

function drawHighway(t) {
  const pps = S.pps;
  const X = (tt) => NOW_X + (tt - t) * pps;
  const tLo = t - (NOW_X - 70) / pps, tHi = t + (W - NOW_X) / pps;
  // lanes
  for (const f of ["L", "R"]) {
    rr(20, LANE[f] - LANE_H / 2, W - 40, LANE_H, 12);
    ctx.fillStyle = "#1c1c2c"; ctx.fill(); ctx.strokeStyle = "#373750"; ctx.lineWidth = 1; ctx.stroke();
  }
  // loop range
  if (S.loopOn && S.loop) {
    const a = X(S.loop.start), b = X(S.loop.end);
    ctx.fillStyle = "rgba(255,210,80,0.07)";
    ctx.fillRect(a, HW_TOP - 30, b - a, HW_BOT - HW_TOP + 34);
    ctx.fillStyle = GOLD; ctx.fillRect(a - 1, HW_TOP - 30, 2, HW_BOT - HW_TOP + 34); ctx.fillRect(b - 1, HW_TOP - 30, 2, HW_BOT - HW_TOP + 34);
  }
  // beat grid + counts
  const i0 = Math.max(0, bisectLeft(S.beats, tLo)), i1 = bisectRight(S.beats, tHi);
  for (let i = i0; i < i1; i++) {
    const x = X(S.beats[i]), c = countOfBeat(i);
    ctx.strokeStyle = c === 1 ? "#78789a" : c === 5 ? "#505069" : "#37374b";
    ctx.lineWidth = c === 1 ? 3 : c === 5 ? 2 : 1;
    ctx.beginPath(); ctx.moveTo(x, HW_TOP); ctx.lineTo(x, HW_BOT); ctx.stroke();
    text(String(c), x, COUNTS_Y, c === 1 || c === 5 ? font(18, c === 1) : font(14), c === 1 ? TEXT : DIM, "center");
  }
  // step blocks (clickable)
  S.hits = [];
  const j0 = Math.max(0, bisectRight(S.moveT, tLo) - 2);
  const cur = moveIndexAt(t);
  for (let j = j0; j < S.moves.length; j++) {
    const m = S.moves[j];
    if (m.start > tHi) break;
    if (m.end < tLo || !m.sounds.length) continue;
    const xa = X(Math.min(...m.sounds.map((s) => s.t))) - 16;
    const xb = X(Math.max(m.end, ...m.sounds.map((s) => s.t))) - 20;
    const feet = new Set(m.sounds.map((s) => s.foot));
    const ya = LANE[feet.has("L") ? "L" : "R"] - LANE_H / 2 + 4;
    const yb = LANE[feet.has("R") ? "R" : "L"] + LANE_H / 2 - 4;
    const active = j === cur, hover = S.hover === m;
    rr(xa, ya, xb - xa, yb - ya, 10);
    ctx.fillStyle = active ? "#3a3456" : hover ? "#332f4c" : "#28263c"; ctx.fill();
    ctx.strokeStyle = m.accent ? GOLD : hover ? "#b4aee6" : "#5a5582"; ctx.lineWidth = hover ? 3 : 2; ctx.stroke();
    text(m.abbrev, xa + 7, ya + 15, font(13), active ? GOLD : DIM);
    S.hits.push({ x0: xa, x1: xb, y0: ya, y1: yb, move: m });
  }
  // sounds
  const a = bisectLeft(S.soundT, tLo), b = bisectRight(S.soundT, tHi);
  for (let k = a; k < b; k++) {
    const s = S.sounds[k];
    const x = X(s.t), y = LANE[s.foot] + 6;
    const past = s.t < t - 0.02, hit = Math.abs(s.t - t) < 0.06 * Math.max(S.rate, 0.5);
    const r = hit ? 22 : 17;
    ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2);
    ctx.fillStyle = past ? rgba(FOOT[s.foot], 0.35) : FOOT[s.foot]; ctx.fill();
    if (hit) { ctx.strokeStyle = TEXT; ctx.lineWidth = 2; ctx.stroke(); }
    text((S.actions[s.action] || {}).abbrev || "?", x, y + 1, font(13), "#14141e", "center", "middle");
  }
  // lane labels (gutter) and now line
  for (const f of ["L", "R"]) {
    rr(20, LANE[f] - LANE_H / 2, 46, LANE_H, 12);
    ctx.fillStyle = "#161624"; ctx.fill(); ctx.strokeStyle = "#373750"; ctx.lineWidth = 1; ctx.stroke();
    text(f, 43, LANE[f] + 2, font(28), FOOT[f], "center", "middle");
  }
  ctx.fillStyle = TEXT; ctx.fillRect(NOW_X - 1.5, HW_TOP - 10, 3, HW_BOT - HW_TOP + 20);
  ctx.beginPath(); ctx.moveTo(NOW_X - 8, HW_TOP - 18); ctx.lineTo(NOW_X + 8, HW_TOP - 18); ctx.lineTo(NOW_X, HW_TOP - 8); ctx.fill();
}

// ------------------------------------------------------------------ count wheel
function beatPos(t) {
  const b = S.beats, i = bisectRight(b, t) - 1;
  if (i < 0) return (t - b[0]) / (b[1] - b[0]);
  if (i >= b.length - 1) return b.length - 1 + (t - b[b.length - 1]) / (b[b.length - 1] - b[b.length - 2]);
  return i + (t - b[i]) / (b[i + 1] - b[i]);
}
function drawWheel(t) {
  const bp = beatPos(t), cur = Math.floor(bp + 1e-6), c = countOfBeat(cur);
  for (let n = 1; n <= 8; n++) {
    const x = 875 + (n - 1) * 42, y = 78;
    const on = n === c && t >= S.beats[0] - 0.05;
    const pulse = on ? Math.max(0, 1 - (bp - cur) * 2.5) : 0;
    ctx.beginPath(); ctx.arc(x, y, 16 + 5 * pulse, 0, Math.PI * 2);
    ctx.fillStyle = on ? GOLD : "#2d2d41"; ctx.fill();
    text(String(n), x, y + 1, font(14), on ? "#14141e" : DIM, "center", "middle");
  }
}

// ------------------------------------------------------------------ feet
function footPaths(cx, cy, side) {
  const k = side === "L" ? 1 : -1; // direction of the big toe (inner side)
  const toe = new Path2D();
  toe.ellipse(cx + k * 6, cy - 50, 44, 56, k * 0.08, 0, Math.PI * 2);
  for (const [dx, dy, r] of [[26, -114, 14], [2, -120, 10.5], [-16, -114, 9.5], [-30, -103, 8.5], [-40, -88, 7.5]]) {
    toe.moveTo(cx + k * dx + r, cy + dy); toe.arc(cx + k * dx, cy + dy, r, 0, Math.PI * 2);
  }
  const arch = new Path2D(); arch.ellipse(cx - k * 4, cy + 22, 31, 46, 0, 0, Math.PI * 2);
  const heel = new Path2D(); heel.ellipse(cx - k * 2, cy + 80, 35, 41, 0, 0, Math.PI * 2);
  return { toe, arch, heel, k,
    center: { toe: [cx + k * 6, cy - 62], heel: [cx - k * 2, cy + 80], whole: [cx, cy + 5] } };
}
function regionPaths(p, region) { return region === "whole" ? [p.toe, p.arch, p.heel] : [p[region]]; }

function arrow(x1, y1, x2, y2, color, alpha = 1, w = 6) {
  const ang = Math.atan2(y2 - y1, x2 - x1), hl = 16;
  ctx.save(); ctx.globalAlpha = alpha; ctx.lineCap = "round"; ctx.lineJoin = "round";
  for (const [c, lw] of [["#0e0e18", w + 5], [color, w]]) {
    ctx.strokeStyle = c; ctx.lineWidth = lw; ctx.beginPath();
    ctx.moveTo(x1, y1); ctx.lineTo(x2, y2);
    ctx.moveTo(x2 - hl * Math.cos(ang - 0.5), y2 - hl * Math.sin(ang - 0.5)); ctx.lineTo(x2, y2);
    ctx.lineTo(x2 - hl * Math.cos(ang + 0.5), y2 - hl * Math.sin(ang + 0.5));
    ctx.stroke();
  }
  ctx.restore();
}
function rings(x, y, r0, prog, color, n, alpha) {
  ctx.save();
  for (let i = 0; i < n; i++) {
    const p = clamp(prog - i * 0.18, 0, 1);
    if (p <= 0) continue;
    ctx.globalAlpha = alpha * (1 - p); ctx.strokeStyle = color; ctx.lineWidth = 4;
    ctx.beginPath(); ctx.ellipse(x, y, r0 + 34 * p, (r0 + 34 * p) * 0.8, 0, 0, Math.PI * 2); ctx.stroke();
  }
  ctx.restore();
}
function drawMotion(p, style, side, prog, color, alpha) {
  const [x, y] = p.center[style.region] || p.center.toe;
  const out = -p.k; // outward direction for this foot
  const r0 = style.region === "whole" ? 60 : 36;
  const e = 1 - Math.pow(1 - prog, 2); // ease-out
  switch (style.motion) {
    case "down": rings(x, y, r0, prog, TEXT, 1, alpha); break;
    case "tap": rings(x, y, r0 * 0.7, prog, TEXT, 1, alpha * 0.8); break;
    case "impact": rings(x, y, r0, prog, GOLD, 3, alpha); break;
    case "stomp":
      rings(x, y, r0, prog, GOLD, 2, alpha);
      arrow(x + out * 95, FEET.cy + 40, x + out * 95, FEET.cy + 40 - 70 * e, color, alpha);
      break;
    case "fwd": arrow(x, y + 30, x, y - 40 - 60 * e, TEXT, alpha); break;
    case "back": arrow(x, y - 40, x, y + 40 + 60 * e, TEXT, alpha); break;
    case "out": arrow(x, y, x + out * (50 + 50 * e), y, TEXT, alpha); break;
    case "up": arrow(x + out * 92, y + 60, x + out * 92, y - 20 - 50 * e, TEXT, alpha); rings(x, y, r0, prog, TEXT, 1, alpha * 0.6); break;
    case "leap": {
      ctx.save(); ctx.globalAlpha = alpha; ctx.strokeStyle = TEXT; ctx.lineWidth = 6; ctx.lineCap = "round";
      const x2 = x - out * 150 * e;
      ctx.beginPath(); ctx.moveTo(x, y - 20); ctx.quadraticCurveTo((x + x2) / 2, y - 140, x2, y - 20); ctx.stroke();
      ctx.restore(); break;
    }
  }
}

function footState(t, foot) {
  // last and next sound of this foot around t
  const i = bisectRight(S.soundT, t) - 1;
  let last = null, next = null;
  for (let k = i; k >= 0 && k > i - 40; k--) if (S.sounds[k].foot === foot) { last = S.sounds[k]; break; }
  for (let k = i + 1; k < S.sounds.length && k < i + 40; k++) if (S.sounds[k].foot === foot) { next = S.sounds[k]; break; }
  return { last, next };
}
function weightAt(t) {
  const i = moveIndexAt(t);
  for (let j = i; j >= 0; j--) {
    const m = S.moves[j];
    if (m.weight && (j < i || (m.sounds.length && m.sounds[m.sounds.length - 1].t <= t))) return m.weight;
  }
  return null;
}

function drawFeet(t) {
  const beat = 60 / (S.script.song.felt_tempo || S.script.song.tempo);
  const weight = weightAt(t);
  for (const foot of ["L", "R"]) {
    const cx = FEET[foot], cy = FEET.cy, col = FOOT[foot];
    const p = footPaths(cx, cy, foot);
    const { last, next } = footState(t, foot);
    // weight: a floor shadow under the supporting foot
    if (weight === foot) {
      ctx.save(); ctx.fillStyle = rgba(col, 0.16);
      ctx.beginPath(); ctx.ellipse(cx, cy + 10, 78, 150, 0, 0, Math.PI * 2); ctx.fill(); ctx.restore();
      ctx.save(); ctx.translate(cx - p.k * 70, cy + 10); ctx.rotate(-p.k * Math.PI / 2);
      text("WEIGHT", 0, 0, font(12), rgba(col, 0.9), "center", "middle"); ctx.restore();
    }
    // base foot
    for (const path of [p.toe, p.arch, p.heel]) {
      ctx.fillStyle = "#262438"; ctx.fill(path);
      ctx.strokeStyle = rgba(col, 0.45); ctx.lineWidth = 2; ctx.stroke(path);
    }
    // what just happened
    let glow = 0, prog = 1, style = null;
    if (last) {
      style = S.actions[last.action] || { region: "toe", motion: "down" };
      const wall = (t - last.t) / S.rate;         // seconds since the sound, in real time
      prog = clamp(wall / 0.45, 0, 1);
      const held = next ? t < next.t : t - last.t < beat * 1.5;
      glow = prog < 1 ? 1 - 0.7 * prog : (held && t - last.t < beat * 1.5 ? 0.3 : 0);
    }
    if (glow > 0) {
      for (const path of regionPaths(p, style.region)) { ctx.fillStyle = rgba(col, glow); ctx.fill(path); }
    }
    // what comes next: dashed outline of the region about to strike
    if (next && next.t - t < beat * 1.2) {
      const ns = S.actions[next.action] || { region: "toe" };
      const near = 1 - (next.t - t) / (beat * 1.2);
      ctx.save(); ctx.setLineDash([7, 6]); ctx.strokeStyle = rgba(col, 0.35 + 0.6 * near); ctx.lineWidth = 3;
      for (const path of regionPaths(p, ns.region)) ctx.stroke(path);
      ctx.restore();
    }
    text(foot, cx, cy + 22, font(34), glow > 0.5 ? "#14141e" : rgba("#f0f0f5", 0.55), "center", "middle");
    if (last && prog < 1) drawMotion(p, style, foot, prog, col, 1 - prog * 0.6);
    // caption
    if (last && glow > 0) {
      // captions end above the count row (COUNTS_Y)
      text(last.action.toUpperCase(), cx, cy + 165, font(24), col, "center");
      text(style.hint || "", cx, cy + 183, font(13, false), DIM, "center");
    } else if (next && next.t - t < beat * 1.2) {
      text(`next: ${next.action}`, cx, cy + 165, font(16, false), rgba(col, 0.7), "center");
    }
  }
}

// ------------------------------------------------------------------ now / next
function drawCountdown(t, first) {
  const beat = 60 / (S.script.song.felt_tempo || S.script.song.tempo);
  const n = Math.ceil((first - t) / beat - 1e-6);
  if (n <= 4) text(String(9 - n), 420, 230, font(150), GOLD, "center", "middle");
  else text("Get ready", 420, 230, font(64), TEXT, "center", "middle");
  const m = S.moves[0];
  if (m) text(`First: ${m.step} (${m.foot}) on ${m.count}`, 60, 360, font(28), DIM);
}

function drawNowNext(t) {
  const j = moveIndexAt(t);
  if (j < 0) return;
  const m = S.moves[j], x = 60;
  text(`NOW · section ${m.section} · phrase ${m.phrase}`, x, 72, font(13), FAINT);
  text(m.step, x, 136, font(60), m.accent ? GOLD : TEXT);
  ctx.font = font(60);
  const nw = ctx.measureText(m.step).width;
  if (m.sounds.length) {
    ctx.beginPath(); ctx.arc(x + nw + 52, 116, 26, 0, Math.PI * 2); ctx.fillStyle = FOOT[m.foot]; ctx.fill();
    text(m.foot, x + nw + 52, 118, font(28), "#14141e", "center", "middle");
  }
  let cx = x;
  const snds = m.sounds.length ? m.sounds : [{ count: "hold", t: m.start, foot: m.foot }];
  for (const s of snds) {
    const done = s.t <= t + 0.02;
    text(s.count, cx, 192, font(38), done ? FOOT[s.foot] : DIM);
    ctx.font = font(38); cx += ctx.measureText(s.count).width + 22;
  }
  if (m.timing && m.timing !== "normal") text(`(${m.timing})`, cx + 8, 190, font(17, false), DIM);
  const desc = (S.script.glossary[m.step] || {}).description || "";
  text(desc, x, 232, font(17, false), DIM);
  let y = 288, shown = 0;
  for (const n of S.moves.slice(j + 1)) {
    if (shown === 2) break;
    text(shown ? "THEN" : "NEXT", x, y, font(13), FAINT);
    const txt = n.sounds.length ? `${n.step}  (${n.foot})  ${n.counts}` : "Hold";
    text(txt, x + 60, y + 2, shown ? font(18, false) : font(28), shown ? DIM : TEXT);
    y += 42; shown++;
  }
}

// ------------------------------------------------------------------ input
function toLogical(ev) {
  const r = canvas.getBoundingClientRect();
  return { x: ((ev.clientX - r.left) / r.width) * W, y: ((ev.clientY - r.top) / r.height) * H };
}
const inStrip = (p) => p.y >= STRIP.y0 - 10 && p.y <= STRIP.y1 + 18 && p.x >= STRIP.x0 - 10 && p.x <= STRIP.x1 + 10;
const inHighway = (p) => p.y >= COUNTS_Y - 25 && p.y <= HW_BOT + 10;
const stripTime = (p) => clamp((p.x - STRIP.x0) / (STRIP.x1 - STRIP.x0), 0, 1) * S.duration;
const hitAt = (p) => S.hits.find((h) => p.x >= h.x0 && p.x <= h.x1 && p.y >= h.y0 && p.y <= h.y1) || null;

function bindUI() {
  canvas.addEventListener("pointerdown", (ev) => {
    const p = toLogical(ev);
    const wasPlaying = !audio.paused;
    if (inStrip(p)) {
      S.drag = { kind: "strip", wasPlaying, t: stripTime(p) };
    } else if (inHighway(p)) {
      S.drag = { kind: "hw", wasPlaying, x0: p.x, t0: currentTime(), moved: false, p };
    } else return;
    canvas.setPointerCapture(ev.pointerId);
    audio.pause();
  });
  canvas.addEventListener("pointermove", (ev) => {
    const p = toLogical(ev);
    if (!S.drag) {
      const h = inHighway(p) ? hitAt(p) : null;
      S.hover = h ? h.move : null;
      canvas.style.cursor = h ? "pointer" : inStrip(p) ? "ew-resize" : inHighway(p) ? "grab" : "default";
      return;
    }
    if (S.drag.kind === "strip") S.drag.t = stripTime(p);
    else {
      if (Math.abs(p.x - S.drag.x0) > 4) S.drag.moved = true;
      if (S.drag.moved) { S.drag.t = clamp(S.drag.t0 - (p.x - S.drag.x0) / S.pps, 0, S.duration); canvas.style.cursor = "grabbing"; }
    }
    if (S.drag.t !== undefined) audio.currentTime = S.drag.t;
  });
  const end = (ev) => {
    if (!S.drag) return;
    const d = S.drag, p = toLogical(ev);
    S.drag = null;
    if (d.kind === "hw" && !d.moved) {
      const h = hitAt(p);
      seek(h ? moveSeekTime(h.move) : d.t0 + (p.x - NOW_X) / S.pps);
      if (h && !d.wasPlaying && S.clicks) auditionMove(h.move); // paused: hear the step
    } else if (d.t !== undefined) seek(d.t);
    if (d.wasPlaying) audio.play();
  };
  canvas.addEventListener("pointerup", end);
  canvas.addEventListener("pointercancel", end);
  canvas.addEventListener("wheel", (ev) => { ev.preventDefault(); seek(currentTime() + (ev.deltaY + ev.deltaX) / S.pps); }, { passive: false });

  $("level").onchange = () => loadScript($("level").value).then(updateLevelButton).catch(showError);
  $("levelbtn").onclick = cycleLevel;
  $("back").onclick = showLibrary;
  $("rescan").onclick = () => refreshLibrary().catch(showError);
  $("pick").onclick = () => TV && window.TapTV.pickFolder();
  $("forget").onclick = () => { if (TV) window.TapTV.forgetFolders(); refreshLibrary().catch(showError); };
  for (const b of document.querySelectorAll(".step")) {
    // remote-friendly volume steppers (sliders are hard to use with a D-pad)
    b.onclick = () => {
      const input = $(b.dataset.for);
      input.value = clamp(Number(input.value) + Number(b.dataset.delta), Number(input.min), Number(input.max));
      input.dispatchEvent(new Event("input"));
    };
  }
  $("play").onclick = togglePlay;
  $("prev").onclick = (ev) => (ev.shiftKey ? stepPhrase(-1) : stepMove(-1));
  $("next").onclick = (ev) => (ev.shiftKey ? stepPhrase(1) : stepMove(1));
  document.querySelectorAll(".speed").forEach((b) => (b.onclick = () => setRate(Number(b.dataset.rate))));
  $("loop").onclick = toggleLoop;
  $("clicks").onclick = toggleClicks;
  const vols = JSON.parse(localStorage.getItem("tapdance.volumes") || "{}");
  const saveVols = () => localStorage.setItem("tapdance.volumes",
    JSON.stringify({ music: audio.volume, taps: taps.volume, on: S.clicks }));
  audio.volume = vols.music ?? 1;
  taps.setVolume(vols.taps ?? 0.8);
  $("volume").value = audio.volume;
  $("tapvol").value = taps.volume;
  $("volume").oninput = (ev) => { audio.volume = Number(ev.target.value); saveVols(); showVols(); };
  $("tapvol").oninput = (ev) => {
    taps.setVolume(Number(ev.target.value));
    if (!S.clicks && taps.volume > 0) toggleClicks(); // moving the slider turns the taps on
    saveVols(); showVols();
  };
  showVols();
  S.saveVols = saveVols;
  if (vols.on) { S.clicks = true; $("clicks").classList.add("on"); }
  for (const ev of ["pause", "seeking", "ratechange"]) audio.addEventListener(ev, resetTaps);
  audio.addEventListener("play", () => { if (S.clicks) taps.ensure(); resetTaps(); });
  window.addEventListener("resize", resize);
  window.addEventListener("keydown", (ev) => {
    if (TV && tvKey(ev)) { ev.preventDefault(); return; }
    if (S.screen !== "player") return;
    if (ev.target.tagName === "SELECT" || ev.target.tagName === "INPUT") return;
    const k = ev.key;
    if (k === " ") { ev.preventDefault(); togglePlay(); }
    else if (k === "ArrowLeft") { ev.preventDefault(); ev.shiftKey ? stepPhrase(-1) : stepMove(-1); }
    else if (k === "ArrowRight") { ev.preventDefault(); ev.shiftKey ? stepPhrase(1) : stepMove(1); }
    else if (k === "1") setRate(1);
    else if (k === "2") setRate(0.75);
    else if (k === "3") setRate(0.5);
    else if (k === "4") setRate(0.25);
    else if (k === "l" || k === "L") toggleLoop();
    else if (k === "c" || k === "C") toggleClicks();
    else if (k === "Home") seek(0);
  });
}
function toggleLoop() {
  S.loopOn = !S.loopOn;
  S.loop = S.loopOn ? phraseAt(currentTime()) : null;
  $("loop").classList.toggle("on", S.loopOn);
}
function toggleClicks() {
  ensureAudioCtx();
  S.clicks = !S.clicks;
  $("clicks").classList.toggle("on", S.clicks);
  if (!S.clicks) taps.cancel(); else S.tapUntil = undefined;
  if (S.saveVols) S.saveVols();
}
function showVols() {
  $("musicval").textContent = `${Math.round(audio.volume * 100)}%`;
  $("tapval").textContent = `${Math.round(taps.volume * 100)}%`;
}
function updateLevelButton() {
  $("levelbtn").textContent = `Level: ${S.level || ""}`;
  $("level").value = S.level;
}
function cycleLevel() {
  const lv = S.session.levels;
  const next = lv[(lv.indexOf(S.level) + 1) % lv.length];
  loadScript(next).then(updateLevelButton).catch(showError);
}

// ------------------------------------------------------------------ TV remote
// Stage (default): OK play/pause · ◀ ▶ step · ▲ previous phrase · ▼ go to the controls
// Controls bar:    ◀ ▶ ▲ ▼ move between buttons · OK press · ▲ from the top row / Back: stage
// Anywhere:        ⏯ play/pause · ⏪ ⏩ phrase · Back: controls → stage → song list → exit
const barItems = () => [...document.querySelectorAll("footer button")].filter((b) => b.offsetParent);
function focusFirst(items, preferred) {
  const el = (preferred && items.includes(preferred) && preferred) || items[0];
  if (el) el.focus({ preventScroll: true });
}
function moveFocus(items, dir) {
  if (!items.length) return;
  const i = items.indexOf(document.activeElement);
  items[clamp(i < 0 ? 0 : i + dir, 0, items.length - 1)].focus({ preventScroll: true });
}
/** Moves the focus to the nearest button in a direction (D-pad), or returns false at the edge. */
function moveFocusSpatial(items, dx, dy) {
  const cur = document.activeElement;
  if (!items.includes(cur)) { focusFirst(items); return true; }
  const a = cur.getBoundingClientRect();
  const ax = a.left + a.width / 2, ay = a.top + a.height / 2;
  let best = null, bestScore = Infinity;
  for (const el of items) {
    if (el === cur) continue;
    const b = el.getBoundingClientRect();
    const bx = b.left + b.width / 2, by = b.top + b.height / 2;
    const along = dx ? (bx - ax) * dx : (by - ay) * dy;   // distance in the wanted direction
    const across = dx ? Math.abs(by - ay) : Math.abs(bx - ax);
    if (along <= 4) continue;
    if (dx && across > a.height) continue;                 // left/right: stay in the row
    const score = along + across * 3;
    if (score < bestScore) { bestScore = score; best = el; }
  }
  if (!best) return false;
  best.focus({ preventScroll: true });
  return true;
}
function enterBar() {
  S.zone = "bar";
  document.body.classList.add("bar");
  focusFirst(barItems(), S.lastBarFocus);
}
function leaveBar() {
  S.lastBarFocus = document.activeElement;
  S.zone = "stage";
  document.body.classList.remove("bar");
  if (document.activeElement) document.activeElement.blur();
}
/** Back button (called by the Android activity). Returns false when the app should close. */
window.tvBack = () => {
  if (S.screen === "player") {
    if (S.zone === "bar") leaveBar(); else showLibrary();
    return true;
  }
  return false;
};
function tvKey(ev) {
  const k = ev.key;
  if (k === "MediaPlayPause" || k === "MediaPlay" || k === "MediaPause") {
    if (S.screen === "player") togglePlay();
    return true;
  }
  if (k === "MediaFastForward" || k === "MediaTrackNext") { if (S.screen === "player") stepPhrase(1); return true; }
  if (k === "MediaRewind" || k === "MediaTrackPrevious") { if (S.screen === "player") stepPhrase(-1); return true; }
  if (k === "GoBack" || k === "BrowserBack" || k === "Escape") { window.tvBack(); return true; }
  if (S.screen === "library") {
    if (k === "ArrowDown" || k === "ArrowRight") { moveFocus(libraryItems(), 1); return true; }
    if (k === "ArrowUp" || k === "ArrowLeft") { moveFocus(libraryItems(), -1); return true; }
    return false; // OK = click on the focused button
  }
  if (S.zone === "bar") {
    if (k === "ArrowRight") { moveFocusSpatial(barItems(), 1, 0) || moveFocus(barItems(), 1); return true; }
    if (k === "ArrowLeft") { moveFocusSpatial(barItems(), -1, 0) || moveFocus(barItems(), -1); return true; }
    if (k === "ArrowUp") { if (!moveFocusSpatial(barItems(), 0, -1)) leaveBar(); return true; }
    if (k === "ArrowDown") { moveFocusSpatial(barItems(), 0, 1); return true; }
    return false; // OK = click on the focused button
  }
  // stage
  if (k === "Enter" || k === " ") { togglePlay(); return true; }
  if (k === "ArrowLeft") { stepMove(-1); return true; }
  if (k === "ArrowRight") { stepMove(1); return true; }
  if (k === "ArrowUp") { stepPhrase(-1); return true; }
  if (k === "ArrowDown") { enterBar(); return true; }
  return false;
}

// ------------------------------------------------------------------ sizing
// The canvas backing store follows the physical pixels (720p, 1080p, 4K...). If
// drawing can't keep up (e.g. 4K on a small GPU) the render scale drops a step.
function resize() {
  const wrap = $("stage-wrap");
  if (!wrap.clientWidth || !wrap.clientHeight) return;
  const s = Math.min(wrap.clientWidth / W, wrap.clientHeight / H);
  // screen pixels per CSS pixel: devicePixelRatio, unless the page is zoomed out to fit (TV)
  const dpr = Math.min(window.devicePixelRatio || 1, (screen.width * (window.devicePixelRatio || 1)) / window.innerWidth) || 1;
  const k = Math.min(dpr * S.renderScale, 3840 / (W * s)); // never more than 4K wide
  canvas.style.width = `${Math.floor(W * s)}px`;
  canvas.style.height = `${Math.floor(H * s)}px`;
  canvas.width = Math.floor(W * s * k);
  canvas.height = Math.floor(H * s * k);
  S.scale = s * k;
  console.log(`display ${screen.width}x${screen.height} css @${dpr}x, canvas ${canvas.width}x${canvas.height} (render scale ${S.renderScale.toFixed(2)})`);
}
function watchFrameRate(now) {
  const gap = now - S.lastFrame;
  // only judge frames while playing; long gaps are a throttled/background window, not a slow GPU
  if (S.lastFrame && !document.hidden && !audio.paused && gap < 100) {
    S.frameGaps.push(gap);
    if (S.frameGaps.length >= 90) {
      const avg = S.frameGaps.reduce((a, b) => a + b, 0) / S.frameGaps.length;
      S.frameGaps = [];
      if (avg > 24 && S.renderScale > 0.5) { // below ~40 fps
        S.renderScale = Math.max(0.5, S.renderScale * 0.8);
        console.log(`slow frames (${avg.toFixed(1)} ms): lowering the render scale`);
        resize();
      }
    }
  }
  S.lastFrame = now;
}

init().catch(showError);

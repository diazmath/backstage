// Audio engine of the DJ Mix Studio: loading, waveforms, playback and the offline render share ONE graph,
// so what you hear in the browser is what gets rendered. Effects mirror scripts/rendu_projet.py.
export const SR = 44100;
export const CRETES_S = 200; // waveform peaks per second

let ctx = null;
export const contexte = () => (ctx ??= new AudioContext({ sampleRate: SR }));
const tampons = new Map();
export const cretes = new Map();
export const analyses = new Map();

export const url = src => "/media/" + src.split("/").map(encodeURIComponent).join("/");

export function tampon(src) {
  if (!tampons.has(src)) {
    const p = fetch(url(src))
      .then(r => { if (!r.ok) throw new Error("File not found: " + src); return r.arrayBuffer(); })
      .then(b => contexte().decodeAudioData(b))
      .then(buf => { cretes.set(src, calculeCretes(buf)); analyses.set(src, analyseVoix(buf)); return buf; });
    p.catch(() => tampons.delete(src));
    tampons.set(src, p);
  }
  return tampons.get(src);
}
export const pret = src => cretes.has(src);

function calculeCretes(buf) {
  const pas = Math.floor(buf.sampleRate / CRETES_S), n = Math.ceil(buf.length / pas), c = new Float32Array(n);
  for (let ch = 0; ch < buf.numberOfChannels; ch++) {
    const d = buf.getChannelData(ch);
    for (let i = 0; i < n; i++) { let m = c[i]; for (let j = i * pas, f = Math.min(j + pas, d.length); j < f; j += 8) { const v = Math.abs(d[j]); if (v > m) m = v; } c[i] = m; }
  }
  return c;
}

// start of the voice, end of the last word (+0.15 s) and loudness, to set a phrase's gain like mix_projet does (0.20 / rms)
function analyseVoix(buf) {
  const d = buf.getChannelData(0), n = d.length, fen = Math.floor(0.005 * SR);
  if (buf.duration > 20) return { attaque: 0, fin: buf.duration, rms: 0.1, duree: buf.duration };
  let max = 0; const env = new Float32Array(Math.ceil(n / fen));
  for (let i = 0; i < env.length; i++) { let m = 0; for (let j = i * fen; j < Math.min(n, (i + 1) * fen); j++) m = Math.max(m, Math.abs(d[j])); env[i] = m; max = Math.max(max, m); }
  const a = env.findIndex(v => v > 0.1 * max);
  let b = env.length - 1; while (b > 0 && env[b] < 0.03 * max) b--;
  let s = 0, k = 0; for (let i = 0; i < n; i += 4) if (Math.abs(d[i]) > 0.02) { s += d[i] * d[i]; k++; }
  return { attaque: Math.max(0, a * fen / SR - 0.015), fin: Math.min(buf.duration, b * fen / SR + 0.15), rms: k ? Math.sqrt(s / k) : 0.1, duree: buf.duration };
}

// ---------- effects helpers
function alea(graine) { let a = graine >>> 0; return () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }
const impulsions = new WeakMap(), bruits = new WeakMap();
function impulsion(c) {
  if (!impulsions.has(c)) {
    const n = Math.floor(c.sampleRate * 2.2), b = c.createBuffer(2, n, c.sampleRate), r = alea(7);
    for (let ch = 0; ch < 2; ch++) { const d = b.getChannelData(ch); for (let i = 0; i < n; i++) d[i] = (r() * 2 - 1) * Math.pow(1 - i / n, 3); }
    impulsions.set(c, b);
  }
  return impulsions.get(c);
}
function bruit(c) {
  if (!bruits.has(c)) {
    const n = c.sampleRate * 8, b = c.createBuffer(1, n, c.sampleRate), r = alea(11), d = b.getChannelData(0);
    for (let i = 0; i < n; i++) d[i] = r() * 2 - 1;
    bruits.set(c, b);
  }
  return bruits.get(c);
}
const swells = new Map(); // key -> AudioBuffer (reverse reverb before a phrase), made offline once
export async function prepareEffets(projet) {
  const B = 60 / projet.bpm;
  for (const c of projet.clips) {
    const av = c.fx?.avant;
    if (av?.type !== "swell") continue;
    const D = av.temps * B, cle = `${c.src}|${c.offset}|${D.toFixed(3)}|${c.gain}`;
    if (swells.has(cle)) continue;
    const buf = await tampon(c.src), long = 0.5 + 2.3;
    const off = new OfflineAudioContext(2, Math.ceil(long * SR), SR);
    const s = off.createBufferSource(); s.buffer = buf;
    const g = off.createGain(); g.gain.value = c.gain;
    const cv = off.createConvolver(); cv.buffer = impulsion(off);
    s.connect(g); g.connect(cv); cv.connect(off.destination);
    s.start(0, c.offset, Math.min(0.5, c.duree));
    const r = await off.startRendering(), n = Math.min(r.length, Math.ceil(D * SR)), sortie = contexte().createBuffer(2, n, SR);
    // reversed reverb: the tail grows toward the phrase, quadratic fade in
    for (let ch = 0; ch < 2; ch++) {
      const all = r.getChannelData(ch), rev = Float32Array.from(all).reverse(), dst = sortie.getChannelData(ch);
      for (let i = 0; i < n; i++) dst[i] = rev[rev.length - n + i] * 0.5 * Math.pow(i / n, 2);
    }
    swells.set(cle, sortie);
  }
}
const cleSwell = (c, B) => `${c.src}|${c.offset}|${(c.fx.avant.temps * B).toFixed(3)}|${c.gain}`;

// breakpoints (project time → gain) of the "creux" (music ducked under a phrase)
function pointsCreux(creux) {
  const pts = [];
  for (const [a, b, f, fd] of [...creux].sort((x, y) => x[0] - y[0])) pts.push([a - fd, 1], [a, f], [b, f], [b + fd, 1]);
  return pts;
}
function valeur(pts, t) {
  if (!pts.length || t <= pts[0][0]) return 1;
  for (let i = 1; i < pts.length; i++) if (t <= pts[i][0]) { const [t0, v0] = pts[i - 1], [t1, v1] = pts[i]; return t1 > t0 ? v0 + (v1 - v0) * (t - t0) / (t1 - t0) : v1; }
  return pts[pts.length - 1][1];
}

export const longueur = c => c.duree / c.vitesse;
export function volumePiste(projet, p) { const solo = projet.pistes.some(x => x.solo); return p.muet || (solo && !p.solo) ? 0 : p.volume; }

// Builds the whole graph from project time `depart`, the project instant `depart` sounding at context time `t0`.
export function graphe(c, projet, depart, t0, buffers, sans = []) {
  const B = 60 / projet.bpm, ct = t => t0 + (t - depart);
  const sortie = c.createGain(); sortie.connect(c.destination);
  const pistes = new Map(projet.pistes.map(p => { const g = c.createGain(); g.gain.value = sans.includes(p.id) ? 0 : volumePiste(projet, p); g.connect(sortie); return [p.id, g]; }));
  const sources = [];
  const joue = (buf, quand, offset, duree, dest, vitesse = 1) => {
    if (quand < t0 - 1e-3 || duree <= 0) return null;
    const s = c.createBufferSource(); s.buffer = buf; s.playbackRate.value = vitesse; s.connect(dest); s.start(quand, Math.max(0, offset), duree); sources.push(s); return s;
  };
  for (const clip of projet.clips) {
    const buf = buffers.get(clip.src), L = longueur(clip), bus = pistes.get(clip.piste);
    if (!buf || !bus) continue;
    const fx = clip.fx || {}, av = fx.avant || { type: "aucun" }, ap = fx.apres || { type: "aucun" };
    const avantD = av.type !== "aucun" ? av.temps * B : 0;
    if (clip.debut + L + 8 <= depart || clip.debut - avantD - 0.1 > depart + 1e5) continue;
    const out = c.createGain(); out.connect(bus);
    if (fx.coupeA != null) {
      if (fx.coupeA <= depart) continue;
      out.gain.setValueAtTime(1, Math.max(t0, ct(fx.coupeA - 0.01))); out.gain.linearRampToValueAtTime(0, ct(fx.coupeA));
    }
    const rel = Math.max(0, depart - clip.debut), quand = ct(Math.max(depart, clip.debut));
    // dry chain: source → envelope (gain, fades) → ducking → filter(s) → out
    const env = c.createGain(), fe = Math.min(clip.fonduEntree, L), fs = Math.min(clip.fonduSortie, L);
    const niveau = t => clip.gain * Math.min(1, fe > 0 ? t / fe : 1) * Math.min(1, fs > 0 ? (L - t) / fs : 1);
    let noeud = env;
    if (clip.debut + L > depart) {
      const src = joue(buf, quand, clip.offset + rel * clip.vitesse, Math.max(0.001, clip.duree - rel * clip.vitesse), env, clip.vitesse);
      if (src) {
        env.gain.setValueAtTime(Math.max(0, niveau(rel)), quand);
        for (const p of [fe, L - fs, L].filter(p => p > rel).sort((a, b) => a - b)) env.gain.linearRampToValueAtTime(Math.max(0, niveau(p)), ct(clip.debut + p));
      }
    }
    if (clip.creux?.length) {
      const pts = pointsCreux(clip.creux), g = c.createGain();
      g.gain.setValueAtTime(valeur(pts, Math.max(depart, clip.debut)), quand);
      for (const [t, v] of pts) if (t > depart) g.gain.linearRampToValueAtTime(v, ct(t));
      noeud.connect(g); noeud = g;
    }
    if (fx.filtre && fx.filtre !== "aucun") { const f = c.createBiquadFilter(); f.type = fx.filtre; f.frequency.value = fx.freq; f.Q.value = 0.7; noeud.connect(f); noeud = f; }
    if (av.type === "filtre") {
      const f = c.createBiquadFilter(); f.type = "highpass"; f.Q.value = 0.7;
      const fin = fx.filtre === "highpass" ? fx.freq : 20;
      f.frequency.setValueAtTime(1500, quand); f.frequency.exponentialRampToValueAtTime(Math.max(20, fin), ct(clip.debut + avantD));
      noeud.connect(f); noeud = f;
    }
    noeud.connect(out);
    if (fx.echo) {
      const d = c.createDelay(4), retour = c.createGain(), wet = c.createGain();
      d.delayTime.value = fx.echoTemps * B; retour.gain.value = fx.echoRetour; wet.gain.value = fx.echoNiveau;
      noeud.connect(d); d.connect(retour); retour.connect(d); d.connect(wet); wet.connect(out);
    }
    const reverb = Math.max(fx.reverb || 0, ap.type === "reverb" ? 0.5 : 0);
    if (reverb > 0) { const cv = c.createConvolver(), wet = c.createGain(); cv.buffer = impulsion(c); wet.gain.value = reverb * 0.6; noeud.connect(cv); cv.connect(wet); wet.connect(out); }
    // ---- before the phrase
    const T = clip.debut, finFichier = clip.offset + clip.duree, E = clip.debut + L;
    if (av.type === "swell") {
      const sb = swells.get(cleSwell(clip, B));
      if (sb && T - sb.duration >= depart) joue(sb, ct(T - sb.duration), 0, sb.duration, out);
    } else if (av.type === "riser" && T - avantD >= depart) {
      const f = c.createBiquadFilter(), g = c.createGain(); f.type = "bandpass"; f.Q.value = 1.2;
      f.frequency.setValueAtTime(400, ct(T - avantD)); f.frequency.exponentialRampToValueAtTime(6000, ct(T));
      const courbe = new Float32Array(32).map((_, i) => 0.25 * Math.pow(i / 31, 2));
      g.gain.setValueCurveAtTime(courbe, ct(T - avantD), avantD);
      f.connect(g); g.connect(out); joue(bruit(c), ct(T - avantD), 0, avantD, f);
    } else if (av.type === "begaie") {
      const n = Math.max(2, Math.round(av.temps * 2)), seg = 0.5 * B;
      for (let k = 0; k < n; k++) {
        const at = T - (n - k) * seg; if (at < depart) continue;
        const g = c.createGain(); g.gain.setValueAtTime(0, ct(at)); g.gain.linearRampToValueAtTime(0.8 * clip.gain, ct(at + 0.03));
        g.gain.setValueAtTime(0.8 * clip.gain, ct(at + seg - 0.03)); g.gain.linearRampToValueAtTime(0, ct(at + seg)); g.connect(out);
        joue(buf, ct(at), clip.offset, seg * clip.vitesse, g, clip.vitesse);
      }
    }
    // ---- after the phrase
    if (ap.type === "lancer" && E >= depart) {
      const hp = c.createBiquadFilter(), g = c.createGain(), d = c.createDelay(4), fb = c.createGain(), g2 = c.createGain();
      hp.type = "highpass"; hp.frequency.value = 300; g.gain.value = 0.6 * clip.gain; d.delayTime.value = 0.5 * B; fb.gain.value = 0.55; g2.gain.value = 0.6 * clip.gain;
      hp.connect(g); g.connect(out); hp.connect(d); d.connect(fb); fb.connect(d); d.connect(g2); g2.connect(out);
      joue(buf, ct(E), finFichier - 0.45, 0.45, hp, clip.vitesse);
    } else if (ap.type === "begaie") {
      const seg = 0.5 * B;
      [0.8, 0.6, 0.4].forEach((v, k) => {
        const at = E + k * seg; if (at < depart) return;
        const g = c.createGain(); g.gain.setValueAtTime(0, ct(at)); g.gain.linearRampToValueAtTime(v * clip.gain, ct(at + 0.02));
        g.gain.setValueAtTime(v * clip.gain, ct(at + seg - 0.03)); g.gain.linearRampToValueAtTime(0, ct(at + seg)); g.connect(out);
        joue(buf, ct(at), finFichier - seg * clip.vitesse, seg * clip.vitesse, g, clip.vitesse);
      });
    } else if (ap.type === "telephone") {
      const d = c.createDelay(4), fb = c.createGain(), wet = c.createGain(), bp = c.createBiquadFilter();
      d.delayTime.value = ap.temps * B; fb.gain.value = 0.45; wet.gain.value = 0.4; bp.type = "bandpass"; bp.frequency.value = 1000; bp.Q.value = 0.7;
      noeud.connect(d); d.connect(fb); fb.connect(d); d.connect(bp); bp.connect(wet); wet.connect(out);
    }
  }
  return { sortie, pistes, sources };
}

export async function buffersDe(projet, surErreur) {
  const res = new Map();
  await Promise.all([...new Set(projet.clips.map(c => c.src))].map(async s => { try { res.set(s, await tampon(s)); } catch (e) { surErreur?.(e.message); } }));
  return res;
}
export const finProjet = projet => Math.max(0, ...projet.clips.map(c => c.debut + longueur(c)));

// ---------- playback
let lecture = null, jeton = 0;
export const enLecture = () => lecture;
export async function joue(projet, depuis, { jusqua = null, surTemps, surFin, surErreur } = {}) {
  arrete(); const moi = ++jeton; const c = contexte(); await c.resume();
  const buffers = await buffersDe(projet, surErreur); await prepareEffets(projet);
  if (moi !== jeton) return;
  const fin = jusqua ?? finProjet(projet) + 3;
  if (depuis >= fin) depuis = 0;
  const t0 = c.currentTime + 0.06, g = graphe(c, projet, depuis, t0, buffers);
  if (jusqua != null) { g.sortie.gain.setValueAtTime(1, t0 + jusqua - depuis - 0.03); g.sortie.gain.linearRampToValueAtTime(0, t0 + jusqua - depuis); }
  lecture = { ...g, t0, depuis, projet };
  const tic = () => {
    if (lecture?.t0 !== t0) return;
    const t = depuis + Math.max(0, c.currentTime - t0); surTemps?.(t);
    if (t >= fin) { arrete(); surFin?.(); return; }
    requestAnimationFrame(tic);
  };
  requestAnimationFrame(tic);
}
export function arrete() {
  jeton++; if (!lecture) return;
  lecture.sources.forEach(s => { try { s.stop(); } catch {} }); lecture.sortie.disconnect(); lecture = null;
}
export function volumesPistes(projet) { if (lecture) for (const p of projet.pistes) lecture.pistes.get(p.id)?.gain.setTargetAtTime(volumePiste(projet, p), contexte().currentTime, 0.02); }

// one-off preview of a file (library)
let apercu = null;
export async function ecoute(src, { debut = 0, duree, surFin } = {}) {
  arreteApercu();
  const buf = await tampon(src), c = contexte(); await c.resume();
  const s = c.createBufferSource(); s.buffer = buf; s.connect(c.destination); s.start(0, debut, duree ?? buf.duration - debut);
  apercu = s; s.onended = () => { if (apercu === s) { apercu = null; surFin?.(); } };
  return s;
}
export function arreteApercu() { if (apercu) { try { apercu.stop(); } catch {} apercu = null; } }

// ---------- offline render (export, level check)
export async function rendHorsLigne(projet, { sans = [], de = 0, a = null } = {}) {
  const buffers = await buffersDe(projet); await prepareEffets(projet);
  const fin = a ?? finProjet(projet) + 3;
  const off = new OfflineAudioContext(2, Math.ceil((fin - de) * SR), SR);
  graphe(off, projet, de, 0, buffers, sans);
  return off.startRendering();
}
export function wav(buf) {
  const g = buf.getChannelData(0), d = buf.getChannelData(1), n = g.length;
  let crete = 0; for (let i = 0; i < n; i++) crete = Math.max(crete, Math.abs(g[i]), Math.abs(d[i]));
  const k = crete > 0.97 ? 0.97 / crete : 1, vue = new DataView(new ArrayBuffer(44 + n * 4));
  const ecrit = (o, s) => [...s].forEach((ch, i) => vue.setUint8(o + i, ch.charCodeAt(0)));
  ecrit(0, "RIFF"); vue.setUint32(4, 36 + n * 4, true); ecrit(8, "WAVEfmt "); vue.setUint32(16, 16, true); vue.setUint16(20, 1, true); vue.setUint16(22, 2, true);
  vue.setUint32(24, SR, true); vue.setUint32(28, SR * 4, true); vue.setUint16(32, 4, true); vue.setUint16(34, 16, true); ecrit(36, "data"); vue.setUint32(40, n * 4, true);
  for (let i = 0; i < n; i++) { vue.setInt16(44 + i * 4, Math.round(Math.max(-1, Math.min(1, g[i] * k)) * 32767), true); vue.setInt16(46 + i * 4, Math.round(Math.max(-1, Math.min(1, d[i] * k)) * 32767), true); }
  return { blob: new Blob([vue], { type: "audio/wav" }), reduit: k < 1 ? 1 - k : 0 };
}
// RMS of a mono mix of the render between a and b seconds (same measure as controle_niveaux.py)
export function rms(buf, a, b) {
  const g = buf.getChannelData(0), d = buf.getChannelData(1), i0 = Math.max(0, Math.floor(a * SR)), i1 = Math.min(g.length, Math.floor(b * SR));
  let s = 0; for (let i = i0; i < i1; i++) { const m = (g[i] + d[i]) / 2; s += m * m; }
  return i1 > i0 ? Math.sqrt(s / (i1 - i0)) : 0;
}

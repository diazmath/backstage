// The mix as a DJ thinks about it (songs, transitions, phrases) and its compilation into clips.
// Every placement rule of the skill is the default here (see references/rules.md).
import { analyses, tampon } from "./audio.js";

// the mixes folder layout (from studio.json, sent by /api/config at start-up)
export const DOSSIERS = { music: "music", instrumentals: "music/instrumentals", bridges: "music/bridges", final: "final", finalSuffix: "final" };
export const configure = c => Object.assign(DOSSIERS, c || {});
const dans = (src, d) => (src || "").startsWith(d.replace(/\/+$/, "") + "/");
// a song of the library: a WAV right inside the music folder (not an instrumental or a loop bridge)
export const estMorceau = src => dans(src, DOSSIERS.music) && !src.slice(DOSSIERS.music.length + 1).includes("/") && /\.wav$/.test(src);
export const estPont = src => dans(src, DOSSIERS.bridges);
export const estInstru = src => dans(src, DOSSIERS.instrumentals);

export const BPM = 126;
export const MARGE = 0.015;           // silence kept before the first word
export const ECHO_VOIX = { echo: true, echoTemps: 0.75, echoRetour: 0.22, echoNiveau: 0.22 };
export const ECHO_SORTIE = { echo: true, echoTemps: 0.5, echoRetour: 0.65, echoNiveau: 0.6 };
export const ECART_MAX = 0.06;        // beyond ~6 % tempo gap: no overlap, long fade
export const PLACES_EPROUVEES = [8, 10, 16, 18, 24, 26, 45, 46, 47, -20, -16, -12, -8, 58, 60];
export const COULEURS = ["#14b8a6", "#f472b6", "#f59e0b", "#84cc16", "#6366f1", "#ef4444", "#0ea5e9", "#a855f7", "#f97316", "#22c55e", "#e11d48", "#64748b"];
const uid = () => Math.random().toString(36).slice(2, 9);
const r4 = x => Math.round(x * 1e4) / 1e4;

export const nomComplet = src => src.split("/").pop().replace(/\.wav$/, "").replace(/__[\w-]{11}$/, "").replace(/_/g, " ");
// short song name: the title without artist, remix or video words ("Say It Right Rinzen Remix" → "Say It Right")
export function nomMorceau(src) {
  let n = nomComplet(src).replace(/\s+/g, " ").trim();
  if (n.includes(" - ")) n = n.split(" - ").slice(1).join(" - ");
  const coupe = /\s(?:david guetta|morten|remix|mix|lyric|official|extended|visualizer|visualiser|tribute|feat\.?|ft\.?|artbat|rinzen|instrumental|audio|edit|x)\b|\s[([｜|]/i;
  const m = n.slice(1).search(coupe);
  return (m > 0 ? n.slice(0, m + 1) : n).trim() || nomComplet(src);
}
export const FX = (o = {}) => ({ filtre: "aucun", freq: 800, echo: false, echoTemps: 0.75, echoRetour: 0.3, echoNiveau: 0.35, reverb: 0, ...o });

// ---------- a song in the mix
export function nouveauMorceau(biblio) {
  const drops = biblio.drops?.length ? biblio.drops : [biblio.premier_temps ?? 0];
  const mesF = 240 / biblio.bpm;
  const chante = biblio.chante || null;
  // default: from 16 bars before the first drop, about 2 minutes
  const entree = -16, sortie = entree + Math.round(120 / mesF);
  const finMax = Math.floor((biblio.duree - drops[0]) / mesF) - 1;
  return { id: uid(), src: biblio.src, nom: biblio.nom || nomMorceau(biblio.src), bpm: biblio.bpm, drops, duree: biblio.duree, chante,
    tonalite: biblio.tonalite || null, tempo: chante && partChantee(biblio) > 0.3 ? "propre" : "mix",
    entree: Math.max(entree, -Math.floor(drops[0] / mesF)), sortie: Math.min(sortie, finMax), gain: 1 };
}
export const partChantee = b => !b.chante?.length || !b.duree ? 0 : b.chante.reduce((s, [a, z]) => s + z - a, 0) / b.duree;
export const mesureDuDrop = (m, k) => (m.drops[k] - m.drops[0]) / (240 / m.bpm);

// ---------- timeline: where each song sits (bar 0 = its first drop). m.sauts = [[a, b]]: bars a→b skipped (a jump inside the song)
const sauts = m => [...(m.sauts || [])].sort((x, y) => x[0] - y[0]);
const sautees = (m, mes) => sauts(m).reduce((s, [a, b]) => s + (b <= mes ? b - a : a < mes ? mes - a : 0), 0);
export const tMesure = (cal, mesure) => cal.t0 + (mesure - sautees(cal.m, mesure)) * cal.M;
export function mesureA(cal, t) { let p = (t - cal.t0) / cal.M; for (const [a, b] of sauts(cal.m)) if (p >= a - 1e-6) p += b - a; return p; }
export function calage(plan) {
  const res = [];
  let tFin = plan.debut || 0, bpmHote = null;
  plan.morceaux.forEach((m, i) => {
    const ecart = bpmHote ? Math.abs(m.bpm - bpmHote) / bpmHote : 0;
    const bpmJoue = m.tempo === "propre" || !bpmHote || ecart > ECART_MAX ? m.bpm : bpmHote;
    const vitesse = bpmJoue / m.bpm, M = 240 / bpmJoue; // one bar in the project
    const tr = i > 0 ? plan.transitions[i - 1] : null;
    let entreeJouee = m.entree, cal = { m, i, bpmJoue, vitesse, M, t0: 0, ecart, piste: i % 2 ? "b" : "a" };
    const pose = (bar, t) => { cal.t0 = 0; cal.t0 = t - tMesure(cal, bar); }; // bar `bar` sounds at time t
    if (i === 0 || tr.type === "echo" || tr.type === "fondu") pose(m.entree, tFin);
    else if (tr.type === "boucle") { entreeJouee = tr.boucle + tr.longueur; pose(entreeJouee, tFin); }
    else if (tr.type === "croise") pose(m.entree + tr.mesures, tFin);
    cal.entreeJouee = entreeJouee; cal.debut = tMesure(cal, entreeJouee); cal.fin = tMesure(cal, m.sortie);
    res.push(cal);
    tFin = cal.fin; bpmHote = bpmJoue;
  });
  return res;
}

export function fenetreTransition(plan, cals, i) { // transition i between songs i and i+1
  const tr = plan.transitions[i], a = cals[i];
  if (!tr || !a) return null;
  const L = tr.type === "fondu" ? 15 : tr.type === "croise" ? tr.mesures * cals[i + 1].M : tr.mesures * a.M;
  return { debut: a.fin - L, fin: a.fin + (tr.type === "echo" ? a.M / 4 : 0), L };
}
export function typeConseille(plan, i) {
  const a = plan.morceaux[i], b = plan.morceaux[i + 1];
  return Math.abs(b.bpm - a.bpm) / a.bpm > ECART_MAX ? "fondu" : "boucle";
}
export const barMin = m => -Math.floor(m.drops[0] / (240 / m.bpm)); // first whole bar of the file
export function nouvelleTransition(plan, i) {
  return { type: typeConseille(plan, i), mesures: 8, longueur: 2, boucle: Math.max(-16, barMin(plan.morceaux[i + 1])), pont: null };
}

// ---------- compile the plan into clips (the project format read by the old editor and rendu_projet.py)
export async function compile(plan, projet, demandePont) {
  plan.transitions.forEach((tr, i) => { const m = plan.morceaux[i + 1]; if (m) tr.boucle = Math.max(tr.boucle, barMin(m)); });
  plan.morceaux.forEach(m => { m.entree = Math.max(m.entree, barMin(m)); m.sortie = Math.min(m.sortie, Math.floor((m.duree - m.drops[0]) / (240 / m.bpm))); });
  const cals = calage(plan), clips = [];
  let n = 0; const id = () => "k" + String(n++).padStart(3, "0");
  const coupures = []; // [t0, t1] music silenced (double calls)
  const creux = [];    // [t0, t1, facteur, fondu] music ducked under phrases
  // phrases first (they decide where the music is cut or ducked)
  const voix = [];
  for (const ph of plan.phrases) {
    const cal = cals.find(c => c.m.id === ph.morceau); if (!cal) continue;
    let an0; try { await tampon(ph.src); an0 = analyses.get(ph.src); } catch { continue; }
    // a phrase can be only some of its words: ph.de → ph.a (seconds in the file)
    const an = ph.de != null ? { ...an0, attaque: Math.max(0, ph.de - 0.03), fin: Math.min(an0.duree, (ph.a ?? an0.fin) + 0.12) } : an0;
    const dur = an.fin - an.attaque, gainBase = 0.2 / Math.max(0.02, an.rms) * (ph.gain ?? 1);
    const fxAvAp = { avant: ph.avant || { type: "aucun", temps: 2 }, apres: ph.apres || { type: "echo", temps: 0.75 } };
    const echo = fxAvAp.apres.type === "echo" ? { ...ECHO_VOIX, echoTemps: fxAvAp.apres.temps } : { echo: false };
    if (ph.type === "double") {
      const b = cal.M / 4, drop = tMesure(cal, ph.mesure), souffle = ph.souffle ?? 2;
      const finMot = drop - souffle * b, debutVoix = finMot + 0.15 - dur;
      const coupe = drop - Math.ceil((drop - (debutVoix - 0.05)) / b) * b;
      coupures.push([coupe, drop, coupe - b]);
      voix.push({ ph, t: debutVoix, dur, piste: "v", gain: gainBase * 1.2, an, fx: FX({ filtre: "highpass", freq: 110, ...echo, ...(echo.echo ? { echoNiveau: 0.3 } : {}), ...fxAvAp, coupeA: r4(drop) }) });
      const rappels = ph.rappel === 3 ? [[ph.mot, 2], [ph.mot2, 4]] : ph.rappel === 1 ? [[ph.mot2 ?? ph.mot, 2]] : [];
      for (const [mot, apres] of rappels) {
        if (mot == null) continue;
        const t = tMesure(cal, ph.mesure + apres) - 0.02, d = an.fin - mot;
        voix.push({ ph, t, dur: d, piste: "fx", gain: gainBase * 1.5, an, offset: mot, rappel: true,
          fx: FX({ filtre: "highpass", freq: 250, echo: true, echoTemps: 0.75, echoRetour: 0.5, echoNiveau: 0.45 }) });
        creux.push([t, t + d, 0.7, 0.15]);
      }
    } else if (ph.type === "rappel") { // a free recall: the sound placed on the recalls lane, big echo, music a bit lower
      const t = tMesure(cal, ph.mesure) + (ph.temps || 0) * cal.M / 4 - 0.02;
      voix.push({ ph, t, dur, piste: "fx", gain: gainBase * 1.5, an, fx: FX({ filtre: "highpass", freq: 250, echo: true, echoTemps: 0.75, echoRetour: 0.5, echoNiveau: 0.45, avant: fxAvAp.avant }) });
      creux.push([t, t + dur, 0.7, 0.15]);
    } else if (ph.type === "hache" && ph.mot != null) {
      const b = cal.M / 4, t = tMesure(cal, ph.mesure) + (ph.temps || 0) * b - MARGE, coupeMot = ph.mot + 0.12;
      voix.push({ ph, t, dur: coupeMot - an.attaque, piste: "fx", gain: gainBase * 1.3, an, fx: FX({ filtre: "highpass", freq: 110, ...fxAvAp, apres: { type: "aucun", temps: 1 } }) });
      voix.push({ ph, t: t + (coupeMot - an.attaque) + b, dur: an.fin - coupeMot, piste: "fx", gain: gainBase * 1.3, an, offset: coupeMot, fx: FX({ filtre: "highpass", freq: 110, ...echo, apres: fxAvAp.apres }) });
      creux.push([t, t + dur + b, 0.7, 0.15]);
    } else {
      const t = tMesure(cal, ph.mesure) + (ph.temps || 0) * cal.M / 4 - MARGE;
      voix.push({ ph, t, dur, piste: "v", gain: gainBase * 1.4, an, fx: FX({ filtre: "highpass", freq: 110, ...echo, ...fxAvAp }) });
      creux.push([t, t + dur, 0.45, 0.15]);
    }
  }
  // music
  for (let i = 0; i < cals.length; i++) {
    const cal = cals[i], m = cal.m, mesF = 240 / m.bpm, tr = i > 0 ? plan.transitions[i - 1] : null, suiv = plan.transitions[i];
    const info = { bpm: m.bpm, premier_temps: +(m.drops[0] % (60 / m.bpm)).toFixed(3), drops: m.drops };
    let entreeFondu = i === 0 ? 0.5 : 0.003, sortieFondu = 3;
    if (tr?.type === "boucle") {
      const L = tr.mesures, hote = cals[i - 1];
      let pont = tr.pont;
      const cle = `${m.src}|${tr.boucle}|${tr.longueur}|${L}|${hote.bpmJoue}`;
      if (!pont || pont.cle !== cle) { try { pont = { ...(await demandePont({ src: m.src, bpm: m.bpm, drop0: m.drops[0], m_boucle: tr.boucle, longueur: tr.longueur, mesures_hote: L, bpm_hote: hote.bpmJoue })), cle }; tr.pont = pont; } catch { pont = null; } }
      const dureePont = L * hote.M;
      if (pont) clips.push({ id: id(), src: pont.src, nom: m.nom + " (loop)", categorie: "musiques", piste: cal.piste, debut: r4(cal.debut - dureePont), offset: 0,
        duree: r4(dureePont), dureeSource: pont.duree, gain: m.gain, fonduEntree: 0.5, fonduSortie: 0.003, vitesse: 1, fx: FX(), info, role: "pont", morceau: m.id });
      else { entreeFondu = 0.003; }
    } else if (tr?.type === "fondu") entreeFondu = 0.5;
    else if (tr?.type === "croise") entreeFondu = tr.mesures * cal.M;
    if (suiv) { const f = fenetreTransition(plan, cals, i); if (suiv.type === "boucle") sortieFondu = f.L; else if (suiv.type === "fondu") sortieFondu = 15; else sortieFondu = 0.05; }
    // played span (minus the jumps inside the song), minus the cuts of double calls
    let morceaux = [], de = cal.entreeJouee;
    for (const [a, b] of sauts(m)) { if (b <= de || a >= m.sortie) continue; if (a > de) morceaux.push([tMesure(cal, de), tMesure(cal, a)]); de = Math.max(de, b); }
    if (m.sortie > de) morceaux.push([tMesure(cal, de), cal.fin]);
    for (const [a, b, avant] of coupures) { // silence from a to the drop b; the beat before a leaves in echo
      morceaux = morceaux.flatMap(([x, y, e]) => {
        if (y <= avant || x >= b) return [[x, y, e]];
        const r = [];
        if (avant > x) r.push([x, avant, e]);
        if (a > Math.max(x, avant)) r.push([Math.max(x, avant), Math.min(y, a), "echo"]);
        if (y > b) r.push([b, y, e]);
        return r.filter(([p, q]) => q - p > 0.01);
      });
    }
    if (suiv?.type === "echo") { // last beat leaves in echo
      const b = cal.M / 4;
      morceaux = morceaux.flatMap(([x, y, e]) => y >= cal.fin - 1e-3 && y - x > b ? [[x, y - b, e], [y - b, y, "echo"]] : [[x, y, e]]);
    }
    morceaux.forEach(([x, y, e], k) => {
      const premier = k === 0, dernier = k === morceaux.length - 1;
      clips.push({ id: id(), src: m.src, nom: m.nom, categorie: "musiques", piste: cal.piste, debut: r4(x), offset: r4(m.drops[0] + mesureA(cal, x + 1e-4) * mesF - 1e-4 * cal.vitesse),
        duree: r4((y - x) * cal.vitesse), dureeSource: m.duree, gain: m.gain, fonduEntree: premier ? entreeFondu : 0.003,
        fonduSortie: e === "echo" ? 0.05 : dernier ? Math.min(sortieFondu, y - x) : 0.003, vitesse: +cal.vitesse.toFixed(6),
        fx: FX(e === "echo" ? ECHO_SORTIE : {}), info, role: "morceau", morceau: m.id });
    });
  }
  // ducking: on every music clip that overlaps
  for (const c of clips) {
    const f = c.debut + c.duree / c.vitesse, k = creux.filter(([a, b]) => b > c.debut && a < f).map(x => x.map(r4));
    if (k.length) c.creux = k;
  }
  for (const v of voix) {
    const off = v.offset ?? v.an.attaque;
    clips.push({ id: id(), src: v.ph.src, nom: v.ph.texte + (v.rappel ? " (recall)" : ""), categorie: "propres", piste: v.piste, debut: r4(v.t), offset: r4(off),
      duree: r4(Math.max(0.05, v.dur)), dureeSource: v.an.duree, gain: +v.gain.toFixed(3), fonduEntree: 0.005, fonduSortie: 0.08, vitesse: 1, fx: v.fx,
      role: v.rappel ? "rappel" : "phrase", phrase: v.ph.id });
  }
  for (const e of plan.extras || []) clips.push(e);
  clips.sort((a, b) => a.debut - b.debut);
  const pv = projet.pistes?.length ? projet.pistes : [];
  const pistes = [["a", "Deck A"], ["b", "Deck B"], ["v", "Voice"], ["fx", "Recalls / effects"]].map(([i, nom]) => pv.find(p => p.id === i) || { id: i, nom, volume: 0.7, muet: false, solo: false });
  return { ...projet, bpm: BPM, origine: 0, pistes, clips, plan };
}

// ---------- reading an old script-made mix as a plan (best effort; the original is never touched)
export function infere(projet, biblio) {
  const mus = projet.clips.filter(c => c.categorie === "musiques");
  const fin = c => c.debut + c.duree / c.vitesse;
  const parSrc = new Map();
  for (const c of mus) {
    if (!estMorceau(c.src)) continue;
    if (!parSrc.has(c.src)) parSrc.set(c.src, []);
    parSrc.get(c.src).push(c);
  }
  const morceaux = [...parSrc.entries()].map(([src, cs]) => {
    const b = biblio.find(x => x.src === src) || {}, info = cs[0].info || {};
    const bpm = info.bpm || b.bpm || BPM, drops = info.drops?.length ? info.drops : b.drops || [0], mesF = 240 / bpm, bar = o => Math.round((o - drops[0]) / mesF);
    cs.sort((x, y) => x.debut - y.debut);
    const sauts = []; // the script jumps inside a song (e.g. first drop, then straight to the final build-up)
    for (let k = 1; k < cs.length; k++) { // where the file position jumps ahead of where continuous playback would be
      const p = cs[k - 1], c = cs[k], pos = p.offset + (c.debut - p.debut) * p.vitesse;
      if (c.offset - pos > mesF) { const x = bar(pos), z = bar(c.offset); if (z > x) sauts.push([x, z]); }
    }
    const v = cs.find(c => c.duree > 20)?.vitesse ?? cs[0].vitesse;
    return { id: uid(), src, nom: nomMorceau(src), bpm, drops, duree: b.duree || cs[0].dureeSource, chante: b.chante || null, tonalite: b.tonalite || null,
      tempo: Math.abs(v - 1) < 1e-3 ? "propre" : "mix", entree: bar(Math.min(...cs.map(c => c.offset))), sortie: bar(Math.max(...cs.map(c => c.offset + c.duree))),
      sauts, gain: 1, _debut: cs[0].debut, _fin: Math.max(...cs.map(fin)), _echo: cs[cs.length - 1].fx?.echo, _M: 240 / (bpm * v) };
  }).sort((a, b) => a._debut - b._debut);
  const transitions = morceaux.slice(1).map((m, i) => {
    const prec = morceaux[i];
    const pont = mus.find(c => estPont(c.src) && /\((boucle|loop)\)/.test(c.nom) && c.nom.startsWith(m.nom.slice(0, 12)));
    const mt = pont?.src.match(/_(-?\d+)_(\d+)x(\d+)_[\d.]+\.wav$/);
    if (mt) return { type: "boucle", mesures: +mt[2] * +mt[3], longueur: +mt[2], boucle: +mt[1], pont: null };
    const recouvre = prec._fin - m._debut;
    if (recouvre > 0.5) return { type: "croise", mesures: Math.max(1, Math.round(recouvre / m._M)), longueur: 2, boucle: -16, pont: null };
    if (prec._echo) return { type: "echo", mesures: 8, longueur: 2, boucle: -16, pont: null };
    return { type: "fondu", mesures: 8, longueur: 2, boucle: -16, pont: null };
  });
  const plan = { version: 1, debut: morceaux[0]?._debut || 0, morceaux, transitions, phrases: [], extras: [], personne: null, langue: null };
  const cals = calage(plan);
  // the intro (instrumental, phrases before the first song) and the effects lane stay as they are
  plan.extras = mus.filter(c => estInstru(c.src));
  const voix = projet.clips.filter(c => c.categorie !== "musiques").sort((a, b) => a.debut - b.debut);
  for (const c of voix) {
    if (/\((rappel|recall)\)/.test(c.nom)) {
      const ph = [...plan.phrases].reverse().find(p => p.src === c.src);
      if (ph) { if (ph.mot == null) { ph.mot = ph.mot2 = c.offset; ph.rappel = 1; } else { ph.mot2 = c.offset; ph.rappel = 3; } continue; }
    }
    if (c.piste !== "v" || c.debut < plan.debut - 0.5) { plan.extras.push(c); continue; }
    const t = c.debut + MARGE;
    const cal = [...cals].reverse().find(k => t >= k.debut - 0.01) || cals[0];
    if (!cal) continue;
    const enSilence = !mus.some(m => m.debut <= t + 0.3 && fin(m) >= t + 0.3);
    const base = { id: uid(), src: c.src, texte: c.nom, mot: null, mot2: null, rappel: 0, souffle: 2,
      avant: c.fx?.avant || { type: "aucun", temps: 2 }, apres: c.fx?.apres || { type: "echo", temps: 0.75 }, gain: 1 };
    if (enSilence) { // said in a cut: a double call before the next bar line (the drop)
      const f = fin(c), cible = [...cals].reverse().find(k => k.debut <= f + 3) || cal;
      plan.phrases.push({ ...base, type: "double", morceau: cible.m.id, mesure: Math.ceil(mesureA(cible, f) - 0.05), temps: 0 });
    } else {
      const pos = mesureA(cal, t), mes = Math.floor(pos + 1e-3);
      plan.phrases.push({ ...base, type: "musique", morceau: cal.m.id, mesure: mes, temps: Math.min(3, Math.round((pos - mes) * 4)) });
    }
  }
  for (const m of morceaux) for (const k of ["_debut", "_fin", "_echo", "_M"]) delete m[k];
  return plan;
}

// what the deck shows even for a mix without plan: songs and drops read from the clips
export function lecture(projet, biblio) {
  if (projet.plan) {
    const cals = calage(projet.plan);
    const drops = []; cals.forEach(c => c.m.drops.forEach((d, k) => { const t = tMesure(c, mesureDuDrop(c.m, k)); if (t >= c.debut - 0.01 && t <= c.fin + 0.01) drops.push({ t, morceau: c.m.id }); }));
    return { morceaux: cals.map(c => ({ id: c.m.id, nom: c.m.nom, debut: c.debut, fin: c.fin, src: c.m.src, cal: c })), drops: drops.sort((a, b) => a.t - b.t) };
  }
  const groupes = new Map();
  for (const c of projet.clips.filter(c => c.categorie === "musiques")) {
    const src = estPont(c.src) || estInstru(c.src) ? null : c.src; if (!src) continue;
    const g = groupes.get(src) || { id: src, nom: nomMorceau(src), src, debut: Infinity, fin: 0 };
    g.debut = Math.min(g.debut, c.debut); g.fin = Math.max(g.fin, c.debut + c.duree / c.vitesse); groupes.set(src, g);
  }
  const drops = [];
  for (const c of projet.clips) for (const d of c.info?.drops || []) {
    const t = c.debut + (d - c.offset) / c.vitesse; if (d >= c.offset && d <= c.offset + c.duree && !drops.some(x => Math.abs(x.t - t) < 1)) drops.push({ t, morceau: c.src });
  }
  return { morceaux: [...groupes.values()].sort((a, b) => a.debut - b.debut), drops: drops.sort((a, b) => a.t - b.t) };
}

// ---------- suggestions
const NOTES = { do: 0, "do#": 1, reb: 1, re: 2, "re#": 3, mib: 3, mi: 4, fa: 5, "fa#": 6, solb: 6, sol: 7, "sol#": 8, lab: 8, la: 9, "la#": 10, sib: 10, si: 11,
  c: 0, "c#": 1, db: 1, d: 2, "d#": 3, eb: 3, e: 4, f: 5, "f#": 6, gb: 6, g: 7, "g#": 8, ab: 8, a: 9, "a#": 10, bb: 10, b: 11 };
export function camelot(t) {
  if (!t) return null;
  const s = t.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "").replace("♯", "#").replace("♭", "b");
  const m = s.match(/^([a-z]+#?)\s*(.*)$/); if (!m || NOTES[m[1]] == null) return null;
  const mineur = /min|m$/.test(m[2]), n = NOTES[m[1]];
  const majeurs = [8, 3, 10, 5, 12, 7, 2, 9, 4, 11, 6, 1]; // C=8B …
  const num = mineur ? majeurs[(n + 3) % 12] : majeurs[n];
  return { num, lettre: mineur ? "A" : "B" };
}
const accordent = (a, b) => { const x = camelot(a), y = camelot(b); if (!x || !y) return true; const d = Math.min((x.num - y.num + 12) % 12, (y.num - x.num + 12) % 12); return d <= 1 && (d === 0 || x.lettre === y.lettre) || (d === 0); };
export function ordreConseille(morceaux) {
  if (morceaux.length < 3) return { ordre: [...morceaux], raison: "Songs in the order you added them." };
  const chantes = morceaux.filter(m => m.tempo === "propre"), autres = morceaux.filter(m => m.tempo !== "propre").sort((a, b) => a.bpm - b.bpm);
  // greedy: start on the calmest tempo, then the closest tempo, preferring keys that go together
  const reste = [...autres], ordre = [reste.shift()];
  while (reste.length) {
    const d = ordre[ordre.length - 1];
    reste.sort((a, b) => (Math.abs(a.bpm - d.bpm) + (accordent(a.tonalite, d.tonalite) ? 0 : 2)) - (Math.abs(b.bpm - d.bpm) + (accordent(b.tonalite, d.tonalite) ? 0 : 2)));
    ordre.push(reste.shift());
  }
  for (const c of chantes) { const k = Math.max(1, Math.min(ordre.length - 1, Math.round(ordre.length * 0.6))); ordre.splice(k, 0, c); }
  return { ordre, raison: "Energy rises, close tempos side by side" + (chantes.length ? ", the sung song after a calm drop at its own tempo" : "") + "." };
}

// free spots for a phrase over the music: empty bars, proven spots first, never where someone sings
export function placesLibres(plan, cals, phraseIgnoree) {
  const res = [];
  for (const cal of cals) {
    const m = cal.m, mesF = 240 / m.bpm, prises = plan.phrases.filter(p => p.morceau === m.id && p.id !== phraseIgnoree);
    const essais = [...PLACES_EPROUVEES, ...Array.from({ length: Math.floor((m.sortie - m.entree) / 2) }, (_, k) => m.entree + 2 * k)];
    for (const mes of [...new Set(essais)]) {
      if (mes < cal.entreeJouee + 2 || mes > m.sortie - 4) continue;
      if (prises.some(p => Math.abs(p.mesure - mes) < 2 || (p.type === "double" && mes >= p.mesure - 2 && mes <= p.mesure + 5))) continue;
      const tf = m.drops[0] + mes * mesF;
      if (m.chante?.some(([a, b]) => tf + 2 * mesF > a && tf < b)) continue;
      if (m.drops.some(d => Math.abs(d - tf) < mesF * 0.9)) continue;
      res.push({ morceau: m.id, nom: m.nom, mesure: mes, t: tMesure(cal, mes), eprouvee: PLACES_EPROUVEES.includes(mes) });
      if (res.filter(r => r.morceau === m.id).length >= 4) break;
    }
  }
  return res.sort((a, b) => b.eprouvee - a.eprouvee || a.t - b.t);
}

// "Let Claude place the phrases": a double call on each song's first drop, two phrases over the music per song
export function placeAuto(plan, phrases) {
  const fortes = phrases.filter(p => p.fort), autres = phrases.filter(p => !p.fort);
  const utilisees = new Set();
  const prends = (liste, repli) => { const p = liste.find(x => !utilisees.has(x.src)) || repli.find(x => !utilisees.has(x.src)); if (p) utilisees.add(p.src); return p; };
  plan.phrases = [];
  const cals = calage(plan);
  for (const cal of cals) {
    const p = prends(fortes, autres); if (!p) break;
    plan.phrases.push(nouvellePhrase(p, cal.m.id, 0, "double"));
  }
  for (const cal of cals) {
    for (const place of placesLibres(plan, calage(plan)).filter(x => x.morceau === cal.m.id).slice(0, 2)) {
      const p = prends(autres, fortes); if (!p) break;
      plan.phrases.push(nouvellePhrase(p, cal.m.id, place.mesure, "musique"));
    }
  }
  return plan;
}
export function nouvellePhrase(p, morceau, mesure, type) {
  const mot = p.mot?.debut ?? null;
  return { id: uid(), src: p.src, texte: p.texte, de: p.de ?? null, a: p.a ?? null, type, morceau, mesure, temps: 0, mot: type === "double" ? mot : null, mot2: type === "double" ? mot : null,
    rappel: type === "double" && mot != null ? 1 : 0, souffle: 2, avant: { type: "aucun", temps: 2 }, apres: { type: "echo", temps: 0.75 }, gain: 1 };
}
export const nouvelId = uid;

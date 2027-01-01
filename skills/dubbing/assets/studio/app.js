// Dubbing studio — all sound goes through Web Audio: one clock (AudioContext)
// drives playback, mic recording and the video, so everything stays sample-accurate.
"use strict";

const $ = (s) => document.querySelector(s);
const sessionFlow = new URLSearchParams(location.search).get("flow");
const express = sessionFlow === "express";
const combinedRoom = sessionFlow !== "guided";
/*  */
document.body.classList.toggle("express", express);
if (combinedRoom) {
  $("#ecran-salle").classList.add("combined");
  $("#t-salle").textContent = "Who’s playing?";
  $("#camera-aide").textContent = "Include your reactions in the recap. Saved on this computer.";
  $("#quick-practice").hidden = false;
  // Compare room layouts without duplicating controls or changing the session flow.
  const layout = express ? new URLSearchParams(location.search).get("room") : "cards";
  if (["cards", "columns", "spotlight", "storyboard"].includes(layout)) {
    const room = $("#ecran-salle"), grid = room.querySelector(".salle-grille");
    const team = room.querySelector(".salle-equipe"), devices = room.querySelector(".materiel");
    room.dataset.room = layout;
    $("#salle-nom").placeholder = "Add names";
    if (layout === "storyboard") grid.prepend($("#quick-cast"));
    else team.after($("#quick-cast"));
    if (layout === "spotlight") grid.prepend(devices);
    if (layout === "cards") {
      team.hidden = true;
      $("#quick-add").before($("#salle-noms"));
      $("#salle-noms").setAttribute("aria-label","Saved voices");
      $("#voice-menu").append($("#form-salle"));
      $("#salle-nom").placeholder = "First name";
      $("#salle-nom").maxLength = 40;
      $("#salle-nom").required = true;
      $("#form-salle label").textContent = "New voice name";
      $("#form-salle button").textContent = "Add & assign";
      $("#form-salle button").id = "add-voice";
      devices.append($("#conseils"));
      $("#quick-hint").setAttribute("role","status");
    }
    if (layout === "columns") {
      const heading = document.createElement("h2");
      heading.className = "titre-carte";
      heading.textContent = "Sound & camera";
      devices.prepend(heading);
    }
  }
}
const etat = {
  projet: null,
  persoActif: null,          // id of the dubbed character, "@Name" = all of one dubber's characters, null = all
  repertoire: [],            // saved names, managed in Settings
  equipe: [],                // only the people selected in this tab
  sel: null,                 // id of the selected line
  buffers: {},               // background, voices, + one entry per take
  lecture: null,             // { t0, depuis, jusqua, sources[], mode }
  posPause: 0,
  micro: null,               // { stream, source, worklet }
  capture: null,             // { morceaux[], t0 } while recording
  zoom: 200,                 // pixels per second on the rhythm band
  passe: null,               // 1 listen, 2 rehearse, 3 record (fullscreen), null = studio
  policeBande: "Inter", // rhythm band lettering (police_bande setting)
  preps: [],                 // preparation queue (/api/preparations)
};
// device settings defaults ("Reset to defaults" button)
const REGLAGES_DEFAUT = { micro: "", preroll: 3, bips: true, "auto-ecoute": true, latence: 0, zoom: 200,
  police_bande: "Inter", volume_bips: 1, taille_texte: 1,
  enchainer: true, filtre: true, vol_fond: 1, vol_prises: 1, voix_origine: false,
  export_voix_originales: false, export_auto_niveau: true, export_volume_fond: 1, export_volume_voix: 1, taille_video: 0.65 };
/**
 * Global settings shown both in the studio (quick access) and in the Settings panel:
 * /api/reglages key → fields that show it. One stored setting, several synced fields.
 */
const LIENS_REGLAGES = {
  enchainer: ["enchainer", "reg-enchainer"], filtre: ["filtre", "reg-filtre"],
  vol_fond: ["vol-fond", "reg-vol-fond"], vol_prises: ["vol-prises", "reg-vol-prises"],
  voix_origine: ["reg-voix-origine"],
  export_voix_originales: ["reg-ex-originales"], export_auto_niveau: ["reg-ex-niveau"],
  export_volume_fond: ["reg-ex-fond"], export_volume_voix: ["reg-ex-voix"],
  taille_video: ["reg-taille-video"], // share of the studio height given to the video (handle, −/+: poserTailleVideo)
};
const lireChamp = (el) => (el.type === "checkbox" ? el.checked : +el.value);
const ecrireChamp = (el, v) => { if (el.type === "checkbox") el.checked = !!v; else el.value = v; };
const ctx = new (window.AudioContext || window.webkitAudioContext)({ latencyHint: "interactive" });
const sortie = ctx.createGain();
sortie.connect(ctx.destination);

// ------------------------------------------------------------------ utilities
const fmt = (t) => {
  t = Math.max(0, t);
  const m = Math.floor(t / 60), s = t - m * 60;
  return `${m}:${s.toFixed(1).padStart(4, "0")}`;
};
const persoDe = (id) => etat.projet.personnages.find((p) => p.id === id);
const repliqueDe = (id) => etat.projet.repliques.find((r) => r.id === id);
const prisesDe = (rid) => etat.projet.prises.filter((p) => p.replique === rid);
const priseChoisie = (rid) => {
  const l = prisesDe(rid);
  return l.find((p) => p.choisie) || l[l.length - 1] || null;
};
const estMienne = (r) => {
  if (etat.passe === 2 || etat.passe === 3) return true; // in rehearsal everyone says their text: everything on the big line
  const a = etat.persoActif;
  if (!a) return true;
  if (a.startsWith("@")) return persoDe(r.perso)?.doubleur === a.slice(1);
  return r.perso === a;
};
const fenetre = (r) => [r.start - 0.35, Math.max(r.end, ...r.words.map(m => m.e)) + 1]; // same window as the export

/** Toast with a button ("Deleted · Undo"): the button works while the toast is shown. */
function toastAction(msg, libelle, action, ms = 8000) {
  toast(msg, ms);
  const b = document.createElement("button");
  b.type = "button";
  b.className = "toast-action";
  b.textContent = libelle;
  b.onclick = () => { $("#toast").hidden = true; action(); };
  $("#toast").append(b);
}

function toast(msg, ms = 2600) {
  const t = $("#toast");
  t.textContent = msg;
  t.hidden = false;
  clearTimeout(toast.h);
  toast.h = setTimeout(() => (t.hidden = true), ms);
}

const reglages = {
  get preroll() { return Math.max(1, +$("#preroll").value || 3); },
  get latenceManuelle() { return (+$("#latence").value || 0) / 1000; },
  latenceAuto() {
    const sortieLat = ctx.outputLatency || ctx.baseLatency || 0;
    const piste = etat.micro?.stream.getAudioTracks()[0];
    const entreeLat = piste?.getSettings?.().latency || 0;
    return sortieLat + entreeLat;
  },
};

// ------------------------------------------------------------------ loading
async function charger() {
  const [projet, equipe, projets, duServeur] = await Promise.all(
    ["/api/projet", "/api/equipe", "/api/projets", "/api/reglages"].map(async (u) => (await fetch(u)).json()));
  // settings /api/reglages does not store yet: local copy (localStorage) meanwhile; the server wins
  let locaux = {};
  try { locaux = JSON.parse(memo("reglages-extra") || "{}"); } catch (_) {}
  const globaux = { ...locaux, ...duServeur };
  etat.repertoire = equipe.personnes || [];
  try {
    const selection = JSON.parse(sessionStorage.getItem("doublage-presents"));
    if (Array.isArray(selection)) etat.equipe = etat.repertoire.filter(n => selection.includes(n));
  } catch { /* An empty selection works without browser storage. */ }
  // screen requested by the URL (#/v/<folder>/method, #/settings…: see allerRoute), else the library
  const adresse = location.hash;
  await majPreparations();
  rendreBibliotheque(projets);
  rendreNoms();
  listerMicros().catch(() => {});
  if (projet.aucun) {
    appliquerReglages(globaux);
    $("#chargement").textContent = "No video yet: prepare one from the library.";
    dessinerExemple();
    // first launch: nobody in the team, no video, and the welcome never completed in this browser
    const premiere = !etat.repertoire.length && !projets.projets.length && !memo("bienvenue-vue");
    return allerRoute(adresse || (premiere ? "#/welcome/1" : "#/library"), true);
  }
  etat.projet = projet;
  // one URL per project: otherwise the browser may serve the previous project's video
  const v = $("#video"), cle = "?p=" + encodeURIComponent(projets.ouvert || "");
  const [webm, mp4] = v.querySelectorAll("source");
  webm.src = "/media/apercu.webm" + cle;
  mp4.src = "/media/video.mp4" + cle;
  v.load();
  // sound first: a display error must never prevent loading the tracks (otherwise silent passes)
  const decode = async (url) => ctx.decodeAudioData(await (await fetch(url)).arrayBuffer());
  const pistes = Promise.all([decode("/media/fond.wav"), decode("/media/voix.wav")]);
  const r = etat.projet.reglages || {};
  appliquerReglages(r);
  appliquerReglages(globaux); // mic, latency, countdown…: the device's, shared by all videos
  etat.zoom = +$("#zoom").value;
  etat.persoActif = r.persoActif ?? etat.projet.personnages[0]?.id ?? null;
  etat.voixOrigine = globaux.voix_origine ?? !!r.voixOrigine; // muted by default (voix_origine setting)
  $("#titre").value = etat.projet.titre || "";
  document.title = `${etat.projet.titre} — Home Dubbing Studio`;
  rendreBarres();
  allerRoute(adresse || "#/library", true); // same video: right away; another one: /api/ouvrir then reload
  const recap = new URLSearchParams(location.search);
  if (recap.has("film") && recap.has("dossier")) {
    history.replaceState(null, "", express ? "/?flow=express#/library" : "/#/library");
    const url = "/album.html?" + new URLSearchParams({ film: recap.get("film"), dossier: recap.get("dossier") });
    $("#ouvrir-album").href = url + (express ? "&flow=express" : "");
    $("#recap").src = url + "&preview=1";
    $("#dlg-recap").showModal();
  }

  [etat.buffers.fond, etat.buffers.voix] = await pistes;
  // Albums can accumulate hundreds of old takes. Only preload the current
  // selection and leave connections free for the movie and thumbnails.
  const file = projet.repliques.map(r => priseChoisie(r.id)).filter(Boolean);
  await Promise.all(Array.from({ length: 3 }, async () => {
    while (file.length) {
      const p = file.pop();
      try { await chargerPrise(p); }
      catch { toast("A saved take could not be loaded. Reload the page to retry."); }
    }
  }));
  await chargerPoliceBande(etat.policeBande); // measureText must measure the real font before the first draw
  $("#chargement").hidden = true;

  etat.sel = etat.projet.repliques.find(estMienne)?.id || etat.projet.repliques[0]?.id;
  basculerVoixOrigine(etat.voixOrigine);
  rendreTout();
  requestAnimationFrame(boucle);
}

/** Waits for the band font (Inter by default, shipped in fonts/): without it word stretching is wrong. */
async function chargerPoliceBande(nom) {
  try { await document.fonts.load(`400 30px "${nom}"`); } catch (_) {}
  etat.policeBande = nom;
}

function appliquerReglages(r) {
  try { appliquerReglages2(r); } catch (e) { console.error("settings", e); }
}
function appliquerReglages2(r) {
  for (const [k, v] of Object.entries(r || {})) {
    const el = document.getElementById(k);
    if (!el || el.closest("#dlg-export")) continue;
    if (el.tagName === "SELECT" && v && ![...el.options].some((o) => o.value === v)) el.add(new Option("Saved microphone", v));
    if (el.type === "checkbox") el.checked = v; else el.value = v;
  }
  // global settings whose name differs from the field
  if (r?.taille_texte != null) $("#police").value = $("#taille-texte").value = r.taille_texte;
  if (r?.volume_bips != null) $("#volume-bips").value = Math.round(r.volume_bips * 100);
  for (const [k, ids] of Object.entries(LIENS_REGLAGES)) {
    const els = ids.map((id) => document.getElementById(id));
    if (r?.[k] != null) els.forEach((el) => ecrireChamp(el, r[k]));
    else if (els.length > 1) ecrireChamp(els[1], lireChamp(els[0])); // not stored yet: the studio value wins
  }
  if (r?.police_bande) {
    const choix = document.querySelector(`input[name="police-bande"][value="${r.police_bande}"]`);
    if (choix) choix.checked = true;
    chargerPoliceBande(r.police_bande).then(dessinerExemple);
  }
  majSorties();
}

/** Values shown next to the Settings sliders, and filled slider tracks. */
function majSorties() {
  $("#latence-val").textContent = `${+$("#latence").value > 0 ? "+" : ""}${$("#latence").value} ms`;
  $("#preroll-val").textContent = `${$("#preroll").value} s`;
  $("#volume-bips-val").textContent = `${$("#volume-bips").value} %`;
  $("#zoom-val").textContent = `${$("#zoom").value} px/s`;
  $("#taille-texte").value = $("#police").value;
  $("#taille-passe").textContent = Math.round(+$("#police").value * 100) + "%";
  $("#texte-moins").disabled = +$("#police").value <= +$("#police").min;
  $("#texte-plus").disabled = +$("#police").value >= +$("#police").max;
  $("#taille-texte-val").textContent = `${Math.round($("#police").value * 100)} %`;
  $("#reglage-volume-bips").hidden = !$("#bips").checked;
  for (const id of ["reg-vol-fond", "reg-vol-prises", "reg-ex-fond", "reg-ex-voix", "reg-taille-video"])
    $(`#${id}-val`).textContent = `${Math.round(+$(`#${id}`).value * 100)} %`;
  appliquerTailleVideo();
  $("#reg-ex-resume").textContent = `Export: ${$("#reg-ex-originales").checked ? "original voices" : "silence"} on undubbed lines, `
    + `${$("#reg-ex-niveau").checked ? "takes matched to the originals" : "takes as recorded"}, background ${$("#reg-ex-fond-val").textContent}, voices ${$("#reg-ex-voix-val").textContent}.`;
  remplirCurseurs();
}
function remplirCurseurs(racine = document) {
  for (const c of racine.querySelectorAll('input[type="range"]'))
    c.style.setProperty("--rempli", `${((c.value - c.min) / (c.max - c.min)) * 100}%`);
}
document.addEventListener("input", (e) => { if (e.target.type === "range") remplirCurseurs(e.target.parentElement); });
const memo = (k, v) => { try { return v === undefined ? localStorage.getItem("doublage-" + k) : localStorage.setItem("doublage-" + k, v); } catch (_) { return null; } };

async function chargerPrise(p) {
  if (etat.buffers[p.id]) return;
  const res = await fetch("/" + p.fichier);
  if (!res.ok) throw new Error("Take unavailable");
  const data = await res.arrayBuffer();
  etat.buffers[p.id] = await ctx.decodeAudioData(data);
}

// ------------------------------------------------------------------ saving
let minuterieSauvegarde;
function sauver() {
  if (!etat.projet) return;
  clearTimeout(minuterieSauvegarde);
  minuterieSauvegarde = setTimeout(ecrireProjet, 400);
}
/** Bar "Save": writes anything still pending right away, then starts the export. */
async function sauverEtExporter() {
  if (!etat.projet) return;
  clearTimeout(minuterieSauvegarde);
  try { if (await ecrireProjet() === false) return; } catch (err) { return toast("Save failed: " + err.message, 6000); }
  exporter();
}
async function ecrireProjet() {
  const p = etat.projet;
  const reglagesUI = { persoActif: etat.persoActif, voixOrigine: !!etat.voixOrigine };
  for (const id of ["vol-fond", "vol-prises", "police", "preroll", "latence", "zoom", "bips", "auto-ecoute", "enchainer", "filtre"]) {
    const el = document.getElementById(id);
    reglagesUI[id] = el.type === "checkbox" ? el.checked : el.value;
  }
  const rep = await fetch("/api/projet?dossier=" + encodeURIComponent(etat.bibliotheque.ouvert), {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      titre: p.titre, personnages: p.personnages, repliques: p.repliques, reglages: reglagesUI,
      prises: p.prises.map((x) => ({ id: x.id, choisie: !!x.choisie })), revision: p.revision,
    }),
  });
  if (!rep.ok && (rep.status !== 409 || etat.run)) {
    const message = rep.status === 412 ? "A different video is open. Reopen this scene." : "Could not save the current script.";
    if (etat.run) throw new Error(message);
    toast(message, 6000);
    return false;
  }
  // 409: prepare.py rewrote the characters or lines since loading; the server kept its own
  if (rep.status === 409) {
    const d = await rep.json();
    Object.assign(p, { personnages: d.personnages, repliques: d.repliques, prises: d.prises, revision: d.revision });
    rendreTout(); rendreNoms(); rendreCasting();
    toast("Characters and lines were updated outside the studio: reloaded them", 6000);
  }
  canal.postMessage({ type: "maj" });
}

// ------------------------------------------------------------------ playback
/** Delay between Web Audio playing a sound and it leaving the headphones (Bluetooth: 150-250 ms). */
const latSortie = () => ctx.outputLatency || ctx.baseLatency || 0;

/**
 * Position we HEAR right now. The video, the rhythm band and the clock follow
 * this value, otherwise picture and text run ahead of the sound in the headphones.
 */
function maintenant() {
  if (!etat.lecture) return etat.posPause;
  return etat.lecture.depuis + (ctx.currentTime - etat.lecture.t0 - latSortie());
}

/** Forced original (pass 1, a line's VO): the "Our dub | Original" switch has no effect. */
const voixForcees = (mode) => mode === "original" || !!etat.vo;
/** "Replay" ("ecoute" mode outside VO) always plays the take: our dub forced. */
const doublageForce = (mode) => mode === "ecoute" && !etat.vo;
/** Everywhere else (studio, pass 2, studio takes) we follow the switch, voix_origine setting (true = Original). */
const voixOrigine = (mode) => voixForcees(mode) || (!doublageForce(mode) && etat.voixOrigine);
/** Pass 3 ("tout" mode): no film sound, only the beeps — the mic must not pick up the film.
 * Sources still play at gain 0: same clock, same t0, same latency compensation. */
const filmMuet = (mode) => mode === "tout";

/** Gain envelope: 0 during the given intervals (30 ms fades), 1 elsewhere. */
function couper(param, intervalles, depuis, t0, base) {
  param.setValueAtTime(base, t0);
  for (const [a, b] of intervalles) {
    if (b < depuis) continue;
    const ta = t0 + Math.max(0, a - depuis), tb = t0 + Math.max(0, b - depuis);
    param.setValueAtTime(a <= depuis ? 0 : base, ta);
    param.linearRampToValueAtTime(0, ta + 0.03);
    param.setValueAtTime(0, tb);
    param.linearRampToValueAtTime(base, tb + 0.03);
  }
}

/**
 * Starts playback at `depuis`. mode = "normal" | "enregistrement" | "ecoute".
 * Only two states ("Our dub | Original" switch, V key):
 *  - Our dub (default): background + our takes, no original voices;
 *  - Original: the film as is, background + original voices, no takes (except the line being recorded, muted).
 * mode = "original" (pass 1): always the original. mode = "ecoute" (Replay): always our dub.
 * mode = "repetition" (pass 2): background, no takes; original voices per the switch.
 * Original voices and takes each go through a bus (etat.lecture.busVoix / busPrises): the switch
 * opens one and closes the other live on the same clock, without restarting, even during a take.
 */
function jouer(depuis, { jusqua = null, mode = "normal", exclure = null } = {}) {
  if (!etat.buffers.fond || !etat.buffers.voix) return toast("The sound is still loading, try again in a moment");
  arreter(false);
  if (ctx.state === "suspended") ctx.resume();
  const t0 = ctx.currentTime + 0.12;
  const sources = [];
  const vol = (id) => +$(id).value;
  const src = (buffer, gain, quand, offset, duree) => {
    const s = ctx.createBufferSource();
    s.buffer = buffer;
    s.connect(gain);
    if (offset < 0) { quand -= offset; offset = 0; }
    if (offset >= buffer.duration) return;
    duree === undefined ? s.start(quand, offset) : s.start(quand, offset, Math.max(0, duree));
    sources.push(s);
  };
  const gain = (v) => { const g = ctx.createGain(); g.gain.value = v; g.connect(sortie); return g; };

  // background
  src(etat.buffers.fond, gain(filmMuet(mode) ? 0 : vol("#vol-fond")), t0, depuis);

  const repliques = etat.projet.repliques;
  const avecPrise = voixForcees(mode) || mode === "repetition" || mode === "tout" ? [] : repliques.filter((r) => r.id !== exclure && priseChoisie(r.id) && vol("#vol-prises") > 0);
  const original = !filmMuet(mode) && voixOrigine(mode);

  const busVoix = gain(original ? 1 : 0); // live on/off (basculerVoixOrigine)
  {
    const gVoix = ctx.createGain();
    gVoix.connect(busVoix);
    couper(gVoix.gain, exclure ? [fenetre(repliqueDe(exclure))] : [], depuis, t0, 1); // the line being recorded stays muted
    src(etat.buffers.voix, gVoix, t0, depuis);
  }

  // recorded takes, each limited to its line's window; bus closed in "Original"
  const gPrises = gain(original ? 0 : vol("#vol-prises"));
  const lu = new Map(); // overlapping slices from one continuous mic play only once
  for (const r of avecPrise.sort((a, b) => a.start - b.start)) {
    const p = priseChoisie(r.id);
    const buf = etat.buffers[p.id];
    if (!buf) continue;
    const [a, b] = fenetre(r);
    if (b < depuis) continue;
    const debutJeu = Math.max(a, depuis, p.debut, lu.get(p.session) ?? -Infinity);
    const finJeu = Math.min(b, p.debut + buf.duration);
    if (finJeu <= debutJeu) continue;
    if (p.session) lu.set(p.session, finJeu);
    src(buf, gPrises, t0 + (debutJeu - depuis), debutJeu - p.debut, b - debutJeu);
  }

  // studio-style countdown beeps: 3 beeps, speech lands on the 4th beat
  if ((mode === "enregistrement" || mode === "tout") && $("#bips").checked) {
    const r = repliqueDe(etat.sel);
    for (const k of [3, 2, 1]) {
      const tb = r.start - k;
      if (tb < depuis) continue;
      const o = ctx.createOscillator(), g = ctx.createGain();
      o.frequency.value = 1000;
      g.gain.value = 0.18 * (+$("#volume-bips").value / 100); // beep volume (volume_bips setting)
      o.connect(g).connect(sortie);
      o.start(t0 + (tb - depuis));
      o.stop(t0 + (tb - depuis) + 0.12);
      sources.push(o);
    }
  }

  etat.lecture = { t0, depuis, jusqua, sources, mode, busVoix, busPrises: gPrises, force: voixForcees(mode) || doublageForce(mode) || filmMuet(mode) };
  const v = $("#video");
  v.pause();
  v.currentTime = Math.max(0, depuis); // the display loop starts the video when the sound reaches the headphones
  boutonsLecture(true);
}

function arreter(garderPosition = true) {
  const l = etat.lecture;
  if (!l) return;
  const t = maintenant();
  for (const s of l.sources) { try { s.stop(); } catch (_) {} }
  etat.lecture = null;
  if (garderPosition) etat.posPause = Math.max(0, Math.min(t, etat.projet.duree));
  const v = $("#video");
  v.pause();
  v.playbackRate = 1;
  v.currentTime = etat.posPause;
  boutonsLecture(false);
  if (etat.capture) finirEnregistrement();
}

function boutonsLecture(enCours) {
  for (const b of [$("#btn-lecture"), $("#pb-lecture")]) {
    b.innerHTML = ico(enCours ? "pause" : "lecture");
    b.setAttribute("aria-label", enCours ? "Pause" : "Play");
  }
}

function allerA(t) {
  t = Math.max(0, Math.min(t, etat.projet.duree));
  if (etat.lecture && !etat.capture) jouer(t, { jusqua: etat.lecture.jusqua, mode: etat.lecture.mode });
  else { etat.posPause = t; $("#video").currentTime = t; }
}

// ------------------------------------------------------------------ microphone
const CODE_WORKLET = `
class Capture extends AudioWorkletProcessor {
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (ch) this.port.postMessage({ t: currentTime, d: ch.slice(0) });
    return true;
  }
}
registerProcessor("capture", Capture);`;

async function ouvrirMicro() {
  if (microActif()) return etat.micro;
  fermerMicro();
  const id = $("#micro").value;
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: {
      deviceId: id ? { exact: id } : undefined,
      echoCancellation: false, noiseSuppression: false, autoGainControl: false, channelCount: 1,
    },
  });
  if (!ouvrirMicro.module) {
    const url = URL.createObjectURL(new Blob([CODE_WORKLET], { type: "application/javascript" }));
    try { await ctx.audioWorklet.addModule(url); }
    catch (e) { stream.getTracks().forEach(t => t.stop()); throw e; }
    finally { URL.revokeObjectURL(url); }
    ouvrirMicro.module = true;
  }
  const source = ctx.createMediaStreamSource(stream);
  const worklet = new AudioWorkletNode(ctx, "capture", { numberOfInputs: 1, numberOfOutputs: 1, outputChannelCount: [1] });
  const muet = ctx.createGain();
  muet.gain.value = 0;
  source.connect(worklet).connect(muet).connect(ctx.destination); // the node must be pulled to run
  worklet.port.onmessage = (e) => {
    if (etat.micro?.worklet !== worklet) return;
    if (etat.capture) etat.capture.morceaux.push(e.data);
    // pass 3 level meter: level of the last block, decaying gently
    const d = e.data.d;
    let s = 0;
    for (let i = 0; i < d.length; i++) s += d[i] * d[i];
    etat.micro.niveau = Math.max(Math.sqrt(s / d.length), (etat.micro.niveau || 0) * 0.97);
  };
  etat.micro = { stream, source, worklet, niveau: 0 };
  $("#latence-auto").textContent = `${Math.round(reglages.latenceAuto() * 1000)} ms`;
  stream.getAudioTracks()[0].onended = () => {
    if (etat.micro?.stream !== stream) return;
    if (etat.capture) arreter();
    fermerMicro();
    if (document.body.dataset.ecran === "salle") aideMicro("absent");
    if (etat.passe === 3 && !etat.run) quitterPasse("salle");
    if (document.body.dataset.ecran === "casting") rendreCasting();
  };
  await listerMicros().catch(() => {});
  return etat.micro;
}

function fermerMicro() {
  if (!etat.micro) return;
  etat.micro.stream.getTracks().forEach((t) => t.stop());
  etat.micro.source.disconnect();
  etat.micro.worklet.disconnect();
  etat.micro = null;
}

async function listerMicros() {
  const sel = $("#micro");
  const devices = (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "audioinput");
  const courant = sel.value; // read after the wait: settings may have been applied meanwhile
  sel.innerHTML = "";
  sel.add(new Option("Default microphone", ""));
  devices.forEach((d, i) => { if (d.deviceId) sel.add(new Option(d.label || `Microphone ${i + 1}`, d.deviceId)); });
  if (courant && ![...sel.options].some((o) => o.value === courant)) sel.add(new Option("Saved microphone (not connected)", courant));
  sel.value = courant;
  $("#salle-micro").innerHTML = sel.innerHTML;
  $("#salle-micro").value = courant;
}

// ------------------------------------------------------------------ recording
async function enregistrer() {
  if (etat.capture) return arreter();
  if (!microActif() && enPleinEcran()) await (document.exitFullscreen || document.webkitExitFullscreen).call(document);
  const r = repliqueDe(etat.sel);
  if (!r) return toast("Pick a line to dub");
  try { await ouvrirMicro(); } catch (e) {
    return toast(etapesMicro(causeMicro(e, (await permission("microphone"))?.state)).join(" "), 9000);
  }
  if (ctx.state === "suspended") await ctx.resume();
  const depuis = Math.max(0, r.start - reglages.preroll);
  const jusqua = Math.min(etat.projet.duree, fenetre(r)[1]) + Math.max(0, reglages.latenceAuto() + reglages.latenceManuelle) + 0.05;
  jouer(depuis, { jusqua, mode: "enregistrement", exclure: r.id });
  if (!etat.lecture) return; // tracks not loaded yet
  etat.capture = { morceaux: [], t0: etat.lecture.t0, depuis, replique: r.id, par: persoDe(r.perso)?.doubleur || "" };
  $("#rec").hidden = false;
  scene.classList.add("capture");
  $("#btn-enregistrer").classList.add("actif");
  $("#btn-enregistrer").textContent = "Stop · Esc";
}

async function finirEnregistrement() {
  const cap = etat.capture;
  etat.capture = null;
  $("#rec").hidden = true;
  $("#decompte").hidden = true;
  $("#btn-enregistrer").classList.remove("actif");
  $("#btn-enregistrer").textContent = "Record · R";
  scene.classList.remove("capture");
  if (etat.passe === 3) rendrePasseBas();
  if (cap.camera?.state === "recording") cap.camera.stop();
  if (cap.abandon) return;
  if (!cap.morceaux.length) return toast("No sound came from the microphone");

  // Rebuilds the signal from the audio clock instant t0 (playback start).
  const sr = ctx.sampleRate;
  const fin = cap.morceaux[cap.morceaux.length - 1];
  const total = Math.max(0, Math.round((fin.t - cap.t0) * sr) + fin.d.length);
  const pcm = new Float32Array(total);
  for (const m of cap.morceaux) {
    const pos = Math.round((m.t - cap.t0) * sr);
    if (pos + m.d.length <= 0 || pos >= total) continue;
    const a = Math.max(0, -pos);
    pcm.set(m.d.subarray(a, Math.min(m.d.length, total - pos)), pos + a);
  }
  // sample 0 matches `depuis`, minus the sound -> ear -> mouth -> mic path
  const debut = cap.depuis - (cap.latence ?? (reglages.latenceAuto() + reglages.latenceManuelle));
  if (cap.tout) {
    if (debut + total / sr <= repliqueDe(cap.replique).start) return toast("Stopped before the first line");
    return montrerFin(cap, wav(pcm, sr), debut);
  }
  const params = new URLSearchParams({ replique: cap.replique, debut, par: cap.par });
  const res = await fetch("/api/prise?" + params, {
    method: "POST", body: wav(pcm, sr),
  });
  const prise = await res.json();
  if (prise.erreur) return toast(prise.erreur, 5000);
  for (const p of etat.projet.prises) if (p.replique === prise.replique) p.choisie = false;
  etat.projet.prises.push(prise);
  await chargerPrise(prise);
  rendreTout();

  if ($("#auto-ecoute").checked) {
    ecouter(cap.replique, () => { if ($("#enchainer").checked) suivante(1); });
  } else if ($("#enchainer").checked) suivante(1);
}

/** One clock for the movie, microphone and silent webcam. Keep the whole
 * take until Save so a failed upload can be retried without another performance. */
async function enregistrerTout() {
  const premiere = fileRec()[0];
  if (!premiere) return toast("No line to record");
  if (!microActif()) return quitterPasse("salle");
  if (ctx.state === "suspended") await ctx.resume();
  if (etat.capture || etat.run || etat.passe !== 3) return;
  const depuis = express ? -reglages.preroll : Math.min(0, premiere.start - reglages.preroll);
  const latence = reglages.latenceAuto() + reglages.latenceManuelle;
  const jusqua = etat.projet.duree + Math.max(0, latence) + 0.05;
  selectionner(premiere.id);
  jouer(depuis, { jusqua, mode: "tout" });
  if (!etat.lecture) return;
  const cap = etat.capture = { morceaux: [], t0: etat.lecture.t0, depuis, latence, replique: premiere.id, tout: true };
  if (cameraActive()) {
    try {
      const cam = cap.camera = new MediaRecorder(etat.camera, { videoBitsPerSecond: 2500000 });
      const blocs = [];
      cap.video = new Promise(resolve => {
        cam.ondataavailable = e => { if (e.data.size) blocs.push(e.data); };
        cam.onerror = () => resolve(null);
        cam.onstop = () => resolve(blocs.length ? new Blob(blocs, { type: cam.mimeType }) : null);
      });
      // MediaRecorder starts at the first available camera frame, before film time zero.
      cam.onstart = () => { cap.debutCamera = cap.depuis + ctx.currentTime - cap.t0 - latSortie(); };
      cam.start(1000);
    } catch {
      cap.video = null;
      fermerCamera();
      toast("Camera unavailable. Recording voices only.");
    }
  }
  $("#capture-mode").textContent = cameraActive() ? "Mic + camera · Film muted" : "Mic only · Film muted";
  $("#rec").hidden = false;
  scene.classList.add("capture");
  $("#pb-rec").innerHTML = ico("stop") + "Stop";
}

async function montrerFin(cap, audio, debut) {
  const btn = $("#revue-garder"), dlg = $("#dlg-revue");
  etat.run = { audio, debut };
  fermerCamera();
  fermerMicro();
  if ($("#dlg-changer").open) $("#dlg-changer").close();
  scene.append(dlg);
  btn.hidden = true;
  $("#t-revue").textContent = "Saving to album…";
  $("#revue-resume").textContent = "Finishing the recording…";
  dlg.showModal();
  const video = await cap.video;
  etat.run.video = video;
  etat.run.camera = cap.debutCamera ?? cap.depuis;
  await sauverSession();
}
$("#dlg-revue").oncancel = e => e.preventDefault();
$("#revue-garder").onclick = sauverSession;
async function sauverSession() {
  const btn = $("#revue-garder"), run = etat.run;
  if (!run || run.enCours) return;
  run.enCours = true;
  btn.hidden = true;
  $("#t-revue").textContent = "Saving to album…";
  $("#revue-resume").textContent = run.video ? "Preparing the film, group video and recap on this computer…" : "Preparing your dubbed film on this computer…";
  try {
    clearTimeout(minuterieSauvegarde);
    await ecrireProjet();
    const options = { ...OPTIONS_EXPORT_DEFAUT(), debut: run.debut, camera: run.camera, revision: etat.projet.revision };
    const q = new URLSearchParams({ dossier: etat.bibliotheque.ouvert, options: JSON.stringify(options) });
    const res = await fetch("/api/session?" + q, { method: "POST",
      headers: { "X-Audio-Bytes": String(run.audio.size) },
      body: run.video ? new Blob([run.audio, run.video]) : run.audio });
    const data = await res.json();
    if (!res.ok && data.camera === false) run.video = null;
    if (!res.ok) throw new Error(data.erreur || "Could not save your recording");
    etat.run = null;
    $("#dlg-revue").close();
    quitterPasse("accueil");
    const recap = new URLSearchParams({ dossier: etat.bibliotheque.ouvert, film: data.video.split("/").pop() });
    if (express) recap.set("flow", "express");
    location.replace("/?" + recap + "#/library");
  } catch (e) {
    run.enCours = false;
    $("#t-revue").textContent = "Could not save";
    $("#revue-resume").textContent = e.message;
    btn.textContent = "Try again";
    btn.hidden = false;
    btn.focus();
  }
}

function wav(pcm, sr) {
  const buf = new ArrayBuffer(44 + pcm.length * 2);
  const v = new DataView(buf);
  const ecr = (o, s) => [...s].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
  ecr(0, "RIFF"); v.setUint32(4, 36 + pcm.length * 2, true); ecr(8, "WAVE");
  ecr(12, "fmt "); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, sr, true); v.setUint32(28, sr * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
  ecr(36, "data"); v.setUint32(40, pcm.length * 2, true);
  for (let i = 0; i < pcm.length; i++) v.setInt16(44 + i * 2, Math.max(-1, Math.min(1, pcm[i])) * 0x7fff, true);
  return new Blob([buf], { type: "audio/wav" });
}

function ecouter(rid = etat.sel, ensuite = null) {
  const r = repliqueDe(rid);
  if (!r) return;
  jouer(Math.max(0, r.start - 1.2), { jusqua: Math.min(etat.projet.duree, r.end + 0.9), mode: "ecoute" });
  if (etat.lecture) etat.lecture.ensuite = ensuite;
}

// ------------------------------------------------------------------ navigation
function suivante(dir) {
  const liste = etat.projet.repliques.filter(estMienne);
  if (!liste.length) return;
  const i = liste.findIndex((r) => r.id === etat.sel);
  let cible;
  if (i < 0) cible = dir > 0 ? liste.find((r) => r.start >= maintenant()) || liste[0] : liste[liste.length - 1];
  else cible = liste[Math.max(0, Math.min(liste.length - 1, i + dir))];
  selectionner(cible.id, true);
}

function selectionner(rid, positionner = false) {
  etat.sel = rid;
  const r = repliqueDe(rid);
  if (positionner && r && !etat.capture) {
    if (etat.lecture) arreter(false);
    etat.posPause = Math.max(0, r.start - 1);
    $("#video").currentTime = etat.posPause;
  }
  rendreRepliques();
  document.querySelector(`#repliques li[data-id="${rid}"]`)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
}

// ------------------------------------------------------------------ picture sync
// requestVideoFrameCallback gives the exact instant each frame is shown: we measure the gap
// with the sound heard at that instant (video.currentTime only moves in steps, too coarse).
etat.imageVue = { ecart: 0, quand: 0 };
etat.dernierSaut = 0;
(() => {
  const v = $("#video");
  if (!v.requestVideoFrameCallback) return; // old browser: fall back to currentTime
  const cb = (_, meta) => {
    if (etat.lecture) {
      const avance = (meta.expectedDisplayTime - performance.now()) / 1000;
      etat.imageVue = { ecart: maintenant() + avance - meta.mediaTime, quand: performance.now() };
    }
    v.requestVideoFrameCallback(cb);
  };
  v.requestVideoFrameCallback(cb);
})();

/**
 * The (muted) video follows the heard sound. Small gaps: speed the video up / slow it down.
 * Big gap: one single jump, then give the video time to restart — jumping repeatedly
 * while it seeks leaves it stuck on a black screen.
 */
function synchroVideo(t, l) {
  const v = $("#video");
  if (t < 0 || t < l.depuis - 0.15) { if (!v.paused) v.pause(); return; }
  if (v.ended && t >= etat.projet.duree - 0.1) return;
  if (v.paused) { v.play().catch(() => {}); return; } // play() starts slightly before the sound
  if (v.seeking) return;
  const frais = performance.now() - etat.imageVue.quand < 300;
  const ecart = frais ? etat.imageVue.ecart : t - v.currentTime;
  if (Math.abs(ecart) > 0.5 && performance.now() - etat.dernierSaut > 1500) {
    etat.dernierSaut = performance.now();
    etat.imageVue.quand = 0;
    v.currentTime = t + 0.15; // the jump itself takes a little time
    return;
  }
  v.playbackRate = 1 + Math.max(-0.3, Math.min(0.3, ecart * 2.5));
}

// ------------------------------------------------------------------ display loop
function boucle() {
  const t = maintenant();
  const l = etat.lecture;
  if (l) {
    // the video follows the audio clock
    synchroVideo(t, l);
    if (l.jusqua !== null && t >= l.jusqua) {
      const ensuite = l.ensuite;
      etat.posPause = l.jusqua;
      arreter();
      if (l.mode === "ecoute") etat.posPause = l.depuis;
      if (ensuite) ensuite();
    } else if (t >= etat.projet.duree && !etat.capture) {
      arreter();
      if (etat.passe === 1) entrerPasse(2);
      else if (etat.passe === 2 && microActif()) entrerPasse(3);
    }
  }
  if (etat.capture) {
    const r = repliqueDe(etat.capture.replique);
    const reste = r.start - t;
    const d = $("#decompte");
    d.hidden = reste <= 0;
    d.textContent = reste > 0 ? Math.ceil(reste) : "";
  }
  $("#temps").textContent = fmt(t);
  if (etat.passe) majPasse(t);
  const curseur = $("#apercu b");
  if (curseur) {
    curseur.style.left = `${(t / etat.projet.duree) * 100}%`;
    curseur.previousElementSibling && ($("#apercu .fait").style.width = curseur.style.left);
  }
  dessinerBande(t);
  requestAnimationFrame(boucle);
}

// ------------------------------------------------------------------ rhythm band
const canvas = $("#rythmo");
const g2d = canvas.getContext("2d");

// band colours read once from style.css (:root), to keep a single source
const T = (n) => (T[n] ??= getComputedStyle(document.documentElement).getPropertyValue(n).trim());

const vitesseBande = () => etat.zoom * (etat.passe ? Math.max(1, Math.sqrt(+$("#police").value)) : 1);

function dessinerBande(t) {
  const dpr = window.devicePixelRatio || 1;
  const W = canvas.clientWidth, H = canvas.clientHeight;
  if (!W || !H) return;
  if (canvas.width !== Math.round(W * dpr) || canvas.height !== Math.round(H * dpr)) {
    canvas.width = Math.round(W * dpr);
    canvas.height = Math.round(H * dpr);
  }
  g2d.setTransform(dpr, 0, 0, dpr, 0, 0);
  const echelle = +$("#police").value || 1;
  const hVoulue = tracerBande(g2d, W, H, t, {
    pps: vitesseBande(), echelle, repliques: etat.projet.repliques, capture: !!etat.capture,
  });
  // the band grows with the text: its frame never shrinks below its lanes (the canvas fills the frame)
  const cadre = canvas.parentElement;
  if (cadre.style.getPropertyValue("--h-bande") !== hVoulue + "px") { cadre.style.setProperty("--h-bande", hVoulue + "px"); majPoigneeVideo(); }
}

/**
 * Draws the rhythm band (studio, passes and Settings preview): white background, small line for the others on top,
 * big line for the dubber below, each word fitted to its timing (ecrireEtire), duration strokes
 * above the words (cyan on the current line), black sync bar. Returns the wanted height.
 */
/**
 * Puts each line on a lane so two overlapping lines are never written
 * on top of each other: greedy allocation by start time, on the width actually drawn (dubber
 * label + words stretched or squeezed per ecrireEtire's rule, never under 55 %). My lines and the
 * others use separate lanes. Group sessions reserve a lane per speaker when possible.
 * Computed for the whole project and cached: the band height does not jump during playback.
 */
const etiquetteRole = p => p?.doubleur && p.nom ? p.doubleur + " · " + nomAffiche(p) : p?.doubleur || nomAffiche(p);
const tailleEtiquette = (moi, t) => moi ? Math.max(14, Math.min(22, Math.round(t * .45))) : 13;
const MAX_RANGEES = 3;
function disposerRangees(g, repliques, mienne, pps, tMoi, tAutre, police, nomDe) {
  // font in the key, loaded or not: widths measured on the fallback font must not stay cached
  const cle = [etat.passe ? innerHeight : 0, pps, tMoi, tAutre, police, document.fonts.check(`400 ${tMoi}px ${police}`), etat.persoActif, etat.passe,
    repliques.map((r) => `${r.id}${r.perso}${r.start}${r.end}${r.words.length}${r.words.at(-1)?.e}${r.text}`).join("|"),
    etat.projet?.personnages.map((p) => p.nom + p.doubleur).join("|")].join("§");
  disposerRangees.cache ??= new Map();
  if (disposerRangees.cache.get(cle)?.rangees.has(repliques[0])) return disposerRangees.cache.get(cle);
  const etendue = (r, moi) => {
    const taille = moi ? tMoi : tAutre;
    g.font = `600 ${tailleEtiquette(moi, tMoi)}px Inter, system-ui, sans-serif`;
    const largeur = 24 + g.measureText(nomDe(r)).width;
    const debut = r.start * pps - (etat.passe ? 0 : largeur);
    g.font = `400 ${taille}px ${police}`;
    let fin = -Infinity;
    const mots = r.words.filter((m) => m.w.trim());
    mots.forEach((m, i) => {
      const xm = m.s * pps; // each word starts at its time, never pushed by the previous one
      fin = Math.max(fin, xm + formeMot(g, m.w.trim(), m.e * pps - xm, placeMot(mots, i, (s) => s * pps, taille), taille).w);
    });
    return [debut, Math.max(fin, r.end * pps, debut + largeur)];
  };
  const rangees = new Map();
  const compte = {};
  for (const moi of [true, false]) {
    const fins = [], preferees = new Map();
    const liste = repliques.filter((r) => mienne(r) === moi).map((r) => [r, etendue(r, moi)]).sort((a, b) => a[1][0] - b[1][0]);
    // Reserve a stable lane per speaker when they fit. In a larger cast reuse a
    // free lane only between turns. Never move a word away from its timestamp.
    const personne = r => persoDe(r.perso)?.doubleur || r.perso;
    const groupe = etat.passe && moi;
    const noms = groupe ? [...new Set(liste.map(([r]) => personne(r)))] : [];
    const limite = groupe ? Math.max(2, Math.min(6, Math.floor((innerHeight * 0.58 - 18) / (30 + tailleEtiquette(true, tMoi) + tMoi * 1.35)))) : MAX_RANGEES;
    if (noms.length <= limite) {
      noms.forEach((nom, i) => preferees.set(nom, i));
      fins.push(...noms.map(() => -Infinity));
    }
    for (const [r, [a, b]] of liste) {
      const nom = groupe && personne(r);
      let k = groupe ? preferees.get(nom) : undefined;
      if (k == null || fins[k] + 12 > a) {
        k = fins.findIndex((f, i) => f + 12 <= a && (noms.length > limite || i >= noms.length));
        if (k < 0 && fins.length < limite) k = fins.length;
        if (k < 0) k = fins.findIndex(f => f + 12 <= a);
        if (k < 0) k = fins.length;
      }
      if (groupe && !preferees.has(nom)) preferees.set(nom, k);
      fins[k] = Math.max(fins[k] ?? -Infinity, b);
      rangees.set(r, k);
    }
    compte[moi] = moi ? Math.max(1, fins.length) : fins.length; // no empty lane for the others (pass 2)
  }
  const res = { rangees, nM: compte[true], nA: compte[false] };
  if (disposerRangees.cache.size > 20) disposerRangees.cache.clear();
  disposerRangees.cache.set(cle, res);
  return res;
}

function tracerBande(g, W, H, t, { pps, echelle, repliques, capture = false, exemple = false }) {
  const barre = Math.round(W * 0.28);
  const X = (s) => barre + (s - t) * pps;
  const t0 = t - barre / pps - 1, t1 = t + (W - barre) / pps + 1;
  const police = `"${etat.policeBande}", Inter, sans-serif`;
  const tMoi = Math.round(33 * echelle);               // my line (single weight: slightly bigger)
  const tAutre = Math.round(16 * Math.min(echelle, 1.6));
  const hA = Math.round(20 + 24 * Math.min(echelle, 1.6)); // one lane of the others' small line
  const etiquette = etat.passe ? tailleEtiquette(true, tMoi) + 4 : 0;
  const hM = Math.round(26 + tMoi * 1.35) + etiquette;             // one lane of my line
  const mienne = (r) => (exemple ? r.moi : estMienne(r));
  const persoR = (r) => (!exemple && persoDe(r.perso)) || r.p || { couleur: "#888", nom: "?" };
  const nomDe = (r) => etiquetteRole(persoR(r));
  const { rangees, nA, nM } = disposerRangees(g, repliques, mienne, pps, tMoi, tAutre, police, nomDe);
  const hautA = nA * hA;
  const hVoulue = hautA + nM * hM + 18;
  // Large text and crowded scenes can fill the screen. Keep the active lane
  // visible without covering the video controls or changing any word's x position.
  const hMax = etat.passe ? Math.floor(innerHeight * 0.58) : hVoulue;
  const cible = etat.passe && repliques.find(r => r.end >= t);
  const ligne = rangees.get(cible) ?? nM - 1;
  const decalage = Math.max(0, Math.min(hVoulue - H, (ligne + 0.5) * hM - H / 2));

  g.clearRect(0, 0, W, H);
  g.fillStyle = T("--bande");
  g.fillRect(0, 0, W, H);
  // band taller than its lanes (small video): lanes centred, whole-pixel offset (crisp); X does not change
  const oy = Math.max(0, Math.round((H - hVoulue) / 2)) - Math.round(decalage);
  g.save();
  g.translate(0, oy);
  g.fillStyle = T("--bande-filet");
  g.fillRect(0, hautA, W, 1);
  // one tick per second
  g.fillStyle = T("--graduation");
  g.font = "10px Inter, system-ui, sans-serif";
  for (let s = Math.ceil(t0); s <= t1; s++) {
    const x = X(s);
    g.fillRect(x, H - oy - (s % 5 ? 6 : 10), 1, s % 5 ? 6 : 10); // at the bottom of the band, even when offset
    if (s % 5 === 0 && !exemple) g.fillText(fmt(s).replace(/\.0$/, ""), x + 4, H - oy - 2);
  }

  // "current" line: the selected one, or in rehearsal / playback the one reaching the bar
  const suivante = (etat.passe === 2 || etat.passe === 3 || exemple) ? repliques.find((r) => mienne(r) && r.end >= t - 0.1) : null;
  for (const r of repliques) {
    if (r.end < t0 - 2 || r.start > t1) continue;
    const p = persoR(r);
    const moi = mienne(r);
    const courante = exemple || etat.passe ? r === suivante || (r.start <= t && r.end >= t) : r.id === etat.sel;
    const k = rangees.get(r) ?? 0;
    const xa = X(r.start);
    const taille = moi ? tMoi : tAutre;
    const base = moi ? hautA + k * hM : k * hA;
    const yBarre = moi ? base + 12 + etiquette : base + 7;
    const y = moi ? base + 22 + etiquette + Math.round(tMoi * 0.95) : base + hA - 11;

    // Speaker and role share the colour of the casting card.
    const nom = nomDe(r);
    g.font = `600 ${tailleEtiquette(moi, tMoi)}px Inter, system-ui, sans-serif`;
    const ln = g.measureText(nom).width;
    const yNom = etat.passe ? yBarre - 8 : moi ? yBarre + 14 : y;
    const xNom = etat.passe ? xa + 12 : xa - 8 - ln;
    g.fillStyle = T(moi ? "--encre-douce" : "--encre");
    g.fillText(nom, xNom, yNom);
    g.fillStyle = p.couleur;
    g.beginPath(); g.arc(xNom - 8, yNom - 4, 4, 0, Math.PI * 2); g.fill();

    // text fitted to each word's timing: stretched if slow, squeezed if fast
    g.font = `400 ${taille}px ${police}`;
    g.fillStyle = T(!moi ? "--encre-douce" : courante ? "--encre" : "--encre-attente");
    const trait = T(!moi ? "--repere-autre" : courante ? "--repere" : "--repere-doux");
    // each word starts exactly at X(start) and its stroke covers X(start)→X(end): a word's overflow
    // is absorbed by that word (squeezed, then smaller), never by pushing the next ones (or the band drifts)
    let fin = -Infinity;
    const mots = r.words.filter((m) => m.w.trim());
    for (let i = 0; i < mots.length; i++) {
      const m = mots[i], xm = X(m.s);
      if (xm > W) break;
      fin = Math.max(fin, ecrireEtire(m.w.trim(), xm, y, X(m.e) - xm, taille, g, placeMot(mots, i, X, taille)));
      const f = g.fillStyle;
      g.fillStyle = trait;
      g.fillRect(xm, yBarre, Math.max(2, X(m.e) - xm), moi ? 4 : 2.5);
      g.fillStyle = f;
    }
    if (moi && !exemple && !etat.passe && priseChoisie(r.id)) { // dubbed line: a discreet rule below
      g.fillStyle = T("--encre");
      g.globalAlpha = 0.22;
      g.fillRect(xa, y + Math.round(tMoi * 0.3), Math.max(2, fin - xa), 2);
      g.globalAlpha = 1;
    }
  }

  g.restore();
  // sync bar
  g.fillStyle = T("--encre");
  g.fillRect(barre - 1, 0, 3, H);
  g.beginPath();
  g.moveTo(barre - 7, 0); g.lineTo(barre + 8, 0); g.lineTo(barre + 0.5, 9); g.fill();
  return Math.min(hMax, hVoulue);
}

/** Free space for word i: up to the next word's start (small gap before), unlimited for the last one. */
function placeMot(mots, i, X, taille) {
  const n = mots[i + 1];
  if (!n) return Infinity;
  const colle = !/^\s/.test(n.w) || /^[-'’]/.test(n.w); // elided or hyphenated words ("l'aide", "excusez-moi") stick to the previous one
  return Math.max(taille * 0.4, X(n.s) - X(mots[i].s) - (colle ? 1 : taille * 0.2));
}

/**
 * Shape of a word starting at its time (g.font already at `taille`): spaced out if slow (≤ 0.45 × size between
 * letters), squeezed if fast (≥ 55 %); if it still overflows its duration, its font shrinks (≥ 60 %),
 * and as a last resort it is squeezed further so it never bites into the next word.
 * Returns { k: font scale, sx: squeeze, ecart, w: drawn width }.
 */
function formeMot(g, txt, duree, place, taille) {
  const largeur = Math.min(Math.max(taille * 0.4, duree), place); // a small gap before the next word
  const nat = g.measureText(txt).width, n = [...txt].length;
  if (nat < largeur && n >= 2) {
    const ecart = Math.min(taille * 0.45, (largeur - nat) / (n - 1));
    return { k: 1, sx: 1, ecart, w: nat + ecart * (n - 1) };
  }
  if (nat * 0.55 <= largeur) { const sx = Math.min(1, largeur / nat); return { k: 1, sx, ecart: 0, w: nat * sx }; }
  const k = Math.max(0.6, largeur / (nat * 0.55));
  const sx = Math.min(0.55, place / (nat * k));
  return { k, sx, ecart: 0, w: nat * k * sx };
}

/** Writes a word from x (its time) within its duration `largeur`; returns the end x actually used. */
function ecrireEtire(txt, x, y, largeur, taille, g = g2d, place = Infinity) {
  if (!txt) return x;
  const { k, sx, ecart, w } = formeMot(g, txt, largeur, place, taille);
  if (!ecart) {
    g.save();
    g.translate(x, y);
    g.scale(k * sx, k); // font scaled from the baseline
    g.fillText(txt, 0, 0);
    g.restore();
    return x + w;
  }
  // word shorter than its duration: letters are spaced out like on a real rhythm band
  let cx = x;
  for (const c of txt) {
    g.fillText(c, cx, y);
    cx += g.measureText(c).width + ecart;
  }
  return cx - ecart;
}

/** Live preview in Settings: a sample line with the chosen zoom, size and lettering. */
const EXEMPLE = (() => {
  const mots = (txt, debut, fin) => {
    const l = txt.split(" "), d = (fin - debut) / l.length;
    return l.map((w, i) => ({ w: " " + w, s: debut + i * d, e: debut + (i + 1) * d - d * 0.15 }));
  };
  return [
    { start: -0.8, end: 0.1, moi: false, p: { couleur: "#ff5d5d", doubleur: "Arthur" }, words: mots("Oh, excuse me!", -0.8, 0.1) },
    { start: 0.2, end: 1.45, moi: true, p: { couleur: "#4fb3ff", doubleur: "Marin" },
      words: [{ w: " Something", s: 0.2, e: 0.62 }, { w: " is", s: 0.68, e: 0.78 }, { w: " happening", s: 0.84, e: 1.45 }] },
    { start: 1.65, end: 2.8, moi: true, p: { couleur: "#4fb3ff", doubleur: "Marin" }, words: mots("down in the depths…", 1.65, 2.8) },
  ];
})();
function dessinerExemple() {
  const c = $("#apercu-bande");
  if (!c || !c.clientWidth) return;
  const dpr = window.devicePixelRatio || 1;
  const W = c.clientWidth;
  const echelle = +$("#police").value || 1;
  const g = c.getContext("2d");
  // height first (the band grows with the text), then the drawing
  const h = Math.round(20 + 24 * Math.min(echelle, 1.6)) + Math.round(22 + Math.round(33 * echelle) * 1.35 + 4) + 18;
  c.style.height = h + "px";
  c.width = Math.round(W * dpr); c.height = Math.round(h * dpr);
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  const passe = etat.passe; etat.passe = null;
  tracerBande(g, W, h, -0.1, { pps: +$("#zoom").value * 0.8, echelle, repliques: EXEMPLE, exemple: true });
  etat.passe = passe;
  const preroll = +$("#preroll").value, bips = $("#bips").checked, lat = +$("#latence").value;
  $("#apercu-decompte").textContent = Math.ceil(preroll);
  $("#apercu-bips").textContent = bips ? "3 beeps, then speak" : "Silent countdown";
  $("#apercu-legende").textContent = `${preroll} s countdown · ${bips ? `beeps at ${$("#volume-bips").value} %` : "no beeps"} · `
    + ($("#auto-ecoute").checked ? "your take replays by itself" : "no automatic replay")
    + (lat ? ` · takes shifted ${Math.abs(lat)} ms ${lat > 0 ? "earlier" : "later"}` : "");
  c.setAttribute("aria-label", `Preview of the rhythm band at ${Math.round(echelle * 100)} % text size and ${$("#zoom").value} pixels per second, lettered in ${etat.policeBande}`);
}

// drag the band to move around
(() => {
  let glisse = null;
  canvas.addEventListener("pointerdown", (e) => {
    if (etat.capture) return;
    glisse = { x: e.clientX, t: maintenant(), joue: !!etat.lecture, bouge: false };
    if (etat.lecture) arreter();
    canvas.setPointerCapture(e.pointerId);
  });
  canvas.addEventListener("pointermove", (e) => {
    if (!glisse) return;
    const dx = e.clientX - glisse.x;
    if (Math.abs(dx) > 3) glisse.bouge = true;
    allerA(glisse.t - dx / vitesseBande());
  });
  canvas.addEventListener("pointerup", (e) => {
    if (!glisse) return;
    if (!glisse.bouge) {
      // single click: selects the line under the pointer
      const rect = canvas.getBoundingClientRect();
      const t = maintenant() + (e.clientX - rect.left - rect.width * 0.28) / vitesseBande();
      const r = etat.projet.repliques.find((r) => t >= r.start - 0.1 && t <= r.end + 0.1);
      if (r) selectionner(r.id);
    }
    if (glisse.joue) jouer(maintenant(), { mode: etat.passe === 2 ? "repetition" : "normal" });
    glisse = null;
  });
  canvas.addEventListener("wheel", (e) => {
    if (etat.capture) return;
    e.preventDefault();
    allerA(maintenant() + (e.deltaX || e.deltaY) / vitesseBande());
  }, { passive: false });
})();

// ------------------------------------------------------------------ list rendering
function rendreTout() {
  rendreSelecteur();
  rendrePersos();
  rendreRepliques();
  rendreApercu();
}

function rendreSelecteur() {
  remplirSelecteur($("#perso-actif"));
}

function remplirSelecteur(sel) {
  sel.innerHTML = "";
  sel.add(new Option("Everyone", ""));
  // grouped by dubber: everyone quickly finds their characters
  const groupes = new Map();
  for (const p of etat.projet.personnages) {
    const k = p.doubleur || "";
    if (!groupes.has(k)) groupes.set(k, []);
    groupes.get(k).push(p);
  }
  const cles = [...groupes.keys()].sort((a, b) => (!a) - (!b) || a.localeCompare(b));
  for (const k of cles) {
    const g = document.createElement("optgroup");
    g.label = k || "No dubber";
    if (k && groupes.get(k).length > 1) g.append(new Option(`${k}: all their characters`, "@" + k));
    for (const p of groupes.get(k)) g.append(new Option(k ? `${nomAffiche(p)} (${k})` : nomAffiche(p), p.id));
    sel.append(g);
  }
  sel.value = etat.persoActif || "";
  if (sel.value !== (etat.persoActif || "")) { etat.persoActif = null; sel.value = ""; }
}

function rendrePersos() {
  const ul = $("#persos");
  ul.innerHTML = "";
  for (const p of etat.projet.personnages) {
    const lignes = etat.projet.repliques.filter((r) => r.perso === p.id);
    const faites = lignes.filter((r) => priseChoisie(r.id)).length;
    const li = document.createElement("li");
    const a = etat.persoActif;
    li.className = p.id === a || (a?.startsWith("@") && p.doubleur === a.slice(1)) ? "actif" : "";
    li.style.setProperty("--c", p.couleur);
    li.innerHTML = `<input type="color"><input class="nom" spellcheck="false">
      <button class="qui-double" title="Change who dubs this character"></button><span class="compte"></span>
      <button class="btn mini" title="Dub this character">Dub</button>`;
    const [couleur, nom, quiDouble, compte, btn] = li.children;
    quiDouble.textContent = p.doubleur || "+ dubber";
    quiDouble.classList.toggle("vide", !p.doubleur);
    quiDouble.onclick = () => afficher("salle");
    couleur.value = p.couleur;
    nom.value = nomAffiche(p);
    couleur.setAttribute("aria-label", `Colour of ${nomAffiche(p)}`);
    nom.setAttribute("aria-label", "Character name");
    compte.textContent = `${faites}/${lignes.length}`;
    couleur.oninput = () => { p.couleur = couleur.value; li.style.setProperty("--c", p.couleur); rendreRepliques(); rendreApercu(); sauver(); };
    nom.onchange = () => { p.nom = nom.value.trim() || p.nom; rendreSelecteur(); rendreRepliques(); rendreCasting(); sauver(); };
    btn.onclick = () => choisirPerso(p.id);
    if (!lignes.length) {
      const sup = document.createElement("button");
      sup.className = "btn mini rond plat";
      sup.innerHTML = ico("fermer");
      sup.setAttribute("aria-label", `Remove ${nomAffiche(p)}`);
      sup.title = "Remove (no lines)";
      sup.onclick = () => {
        etat.projet.personnages = etat.projet.personnages.filter((x) => x !== p);
        if (etat.persoActif === p.id) etat.persoActif = null;
        rendreTout(); sauver();
      };
      li.append(sup);
    }
    ul.append(li);
  }
  const toutes = etat.projet.repliques.length;
  const faites = etat.projet.repliques.filter((r) => priseChoisie(r.id)).length;
  $("#progression").textContent = `${faites}/${toutes} lines dubbed`;
}

function choisirPerso(id) {
  etat.persoActif = id || null;
  if (etat.lecture && !etat.capture) jouer(maintenant(), { jusqua: etat.lecture.jusqua, mode: etat.lecture.mode });
  const r = repliqueDe(etat.sel);
  if (!r || !estMienne(r)) etat.sel = etat.projet.repliques.find(estMienne)?.id ?? etat.sel;
  rendreTout();
  sauver();
}

function rendreRepliques() {
  const ol = $("#repliques");
  const filtre = $("#filtre").checked && etat.persoActif;
  ol.innerHTML = "";
  for (const r of etat.projet.repliques) {
    if (filtre && !estMienne(r)) continue;
    const p = persoDe(r.perso) || { couleur: "#888" };
    const prises = prisesDe(r.id);
    const li = document.createElement("li");
    li.dataset.id = r.id;
    li.style.setProperty("--c", p.couleur);
    li.className = (r.id === etat.sel ? "sel " : "") + (estMienne(r) ? "" : "autre");
    li.innerHTML = `
      <div class="r-tete"><i class="pastille"></i><span class="t">${fmt(r.start)}</span><select aria-label="Character who says this line"></select>
        <span class="etat">${priseChoisie(r.id) ? ico("ok") + "dubbed" : ""}</span></div>
      <div class="r-texte" contenteditable="plaintext-only" spellcheck="false" role="textbox" aria-label="Line text"></div>
      <div class="r-outils">
        <button class="btn mini vif" data-a="rec">Record</button>
        <button class="btn mini" data-a="vo" title="Listen to the original version">VO</button>
        <div class="prises"></div>
        ${estSon(r) ? `<span class="r-temps"><label>Start <input type="number" step="0.05" min="0" data-k="start" aria-label="Sound start (seconds)"></label><label>End <input type="number" step="0.05" min="0" data-k="end" aria-label="Sound end (seconds)"></label></span>` : ""}
        <span style="flex:1"></span>
        <button class="btn mini rond plat" data-a="couper" title="Split the line in two (if two characters speak)" aria-label="Split the line">${ico("couper")}</button>
        <button class="btn mini rond plat" data-a="fusion" title="Merge with the next line" aria-label="Merge with the next line">${ico("fusionner")}</button>
        <button class="btn mini rond plat" data-a="suppr" title="Delete the line (song lyrics, noise…)" aria-label="Delete the line">${ico("supprimer")}</button>
      </div>`;
    const sel = li.querySelector("select");
    for (const x of etat.projet.personnages) sel.add(new Option(nomAffiche(x), x.id));
    sel.value = r.perso;
    sel.onclick = (e) => e.stopPropagation();
    sel.onchange = () => { r.perso = sel.value; for (const x of prises) x.perso = r.perso; rendreTout(); sauver(); };
    const texte = li.querySelector(".r-texte");
    texte.textContent = r.text;
    texte.onblur = () => {
      const nouveau = texte.textContent.trim();
      if (nouveau && nouveau !== r.text) { remplacerTexte(r, nouveau); sauver(); }
    };
    texte.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); texte.blur(); } e.stopPropagation(); };
    for (const champ of li.querySelectorAll(".r-temps input")) {
      champ.value = r[champ.dataset.k].toFixed(2);
      champ.onclick = (e) => e.stopPropagation();
      champ.onkeydown = (e) => e.stopPropagation(); // Space, R, ←/→ stay in the field
      champ.onchange = () => changerTempsSon(r, champ.dataset.k, +champ.value);
    }

    const zp = li.querySelector(".prises");
    prises.forEach((x, i) => {
      const s = document.createElement("span");
      s.className = "prise" + (x === priseChoisie(r.id) ? " choisie" : "");
      s.innerHTML = `<button class="num" title="Keep this take">P${i + 1}${x === priseChoisie(r.id) ? " kept" : ""}</button><button title="Play" aria-label="Play take ${i + 1}">${ico("lecture")}</button><button title="Delete" aria-label="Delete take ${i + 1}">${ico("fermer")}</button>`;
      const [garder, jouerP, sup] = s.children;
      garder.onclick = jouerP.onclick = async (e) => {
        e.stopPropagation();
        const lire = e.currentTarget === jouerP;
        try { await chargerPrise(x); }
        catch { return toast("Could not load this take."); }
        prises.forEach(y => (y.choisie = y === x));
        rendreTout(); sauver();
        if (lire) ecouter(r.id);
      };
      sup.onclick = async (e) => {
        e.stopPropagation();
        await fetch(`/api/prise/${x.id}`, { method: "DELETE" });
        etat.projet.prises = etat.projet.prises.filter((y) => y !== x);
        const reste = prisesDe(r.id);
        delete etat.buffers[x.id];
        if (x.choisie && reste.length) {
          reste.at(-1).choisie = true;
          await chargerPrise(reste.at(-1)).catch(() => toast("Could not load the previous take."));
        }
        rendreTout();
      };
      zp.append(s);
    });

    li.onclick = (e) => {
      const a = e.target.closest("[data-a]")?.dataset.a;
      if (a === "rec") { selectionner(r.id); return enregistrer(); }
      if (a === "vo") return jouerVO(r);
      if (a === "couper") return montrerCoupe(li, r);
      if (a === "fusion") return fusionner(r);
      if (a === "suppr") return supprimerReplique(r);
      if (e.target.closest(".r-texte") || e.target.closest("button")) return;
      selectionner(r.id, true);
    };
    ol.append(li);
  }
  rendrePersos();
}

function jouerVO(r) {
  // VO = background + full original voice, without takes, just for this line
  etat.vo = true;
  jouer(Math.max(0, r.start - 0.8), { jusqua: r.end + 0.6, mode: "ecoute" });
  etat.vo = false;
}

/** "Our dub | Original" switch (studio) and "Voices off | Original" (pass 2): on = Original.
 * V, both switches and the setting: one single voix_origine setting. */
function basculerVoixOrigine(on = !etat.voixOrigine) {
  etat.voixOrigine = on;
  for (const b of document.querySelectorAll(".segment [data-original]")) b.setAttribute("aria-pressed", String((b.dataset.original === "1") === on));
  $("#reg-voix-origine").checked = on;
  // live on the Web Audio clock: open one bus and close the other, playback (or the take) continues
  const l = etat.lecture;
  if (l?.busVoix && !l.force) {
    l.busVoix.gain.setTargetAtTime(on ? 1 : 0, ctx.currentTime, 0.015);
    l.busPrises.gain.setTargetAtTime(on ? 0 : +$("#vol-prises").value, ctx.currentTime, 0.015);
  }
  sauverReglages();
}
for (const b of document.querySelectorAll(".segment [data-original]")) b.onclick = () => basculerVoixOrigine(b.dataset.original === "1");

/** "Sound" line (laugh, scream, breath…): a single noise "word" covering the whole line. */
const estSon = (r) => r.words.length > 0 && r.words.every((m) => m.bruit);

function remplacerTexte(r, nouveau) {
  // a sound stays one block over its duration ("Ha ha ha!" is not split into timed words)
  if (estSon(r)) { r.words = [{ ...r.words[0], w: " " + nouveau, s: r.start, e: r.end }]; r.text = nouveau; return; }
  // keep the timing: spread the new words over the line's duration
  const mots = nouveau.split(/\s+/);
  if (mots.length === r.words.length) mots.forEach((w, i) => (r.words[i].w = " " + w));
  else {
    const total = mots.reduce((s, w) => s + w.length, 0) || 1;
    let t = r.start;
    const duree = r.end - r.start;
    r.words = mots.map((w) => {
      const d = (duree * w.length) / total;
      const m = { w: " " + w, s: +t.toFixed(3), e: +(t + d).toFixed(3) };
      t += d;
      return m;
    });
  }
  r.text = nouveau;
}

function montrerCoupe(li, r) {
  li.querySelector(".mots")?.remove();
  if (r.words.length < 2) return toast("Not enough words to split");
  const zone = document.createElement("div");
  zone.className = "mots";
  zone.title = "Click the first word of the new line";
  r.words.forEach((m, i) => {
    if (i === 0) return;
    const b = document.createElement("button");
    b.innerHTML = ico("couper");
    b.append(m.w.trim());
    b.onclick = (e) => { e.stopPropagation(); couper2(r, i); };
    zone.append(b);
  });
  li.append(zone);
}

function couper2(r, i) {
  const liste = etat.projet.repliques;
  const a = r.words.slice(0, i), b = r.words.slice(i);
  const id = "r" + Date.now().toString(36);
  const nouvelle = { id, perso: r.perso, start: b[0].s, end: b[b.length - 1].e, words: b, text: b.map((m) => m.w).join("").trim() };
  Object.assign(r, { words: a, end: a[a.length - 1].e, text: a.map((m) => m.w).join("").trim() });
  liste.splice(liste.indexOf(r) + 1, 0, nouvelle);
  rendreTout(); sauver();
  toast("Line split: change the character of the second part if needed");
}

/** Character of the line closest to t (among `garder`, otherwise all). */
function persoProche(t, garder = () => true) {
  const l = etat.projet.repliques.filter(garder);
  const pres = (r) => Math.max(r.start - t, t - r.end, 0);
  return (l.length ? l : etat.projet.repliques).reduce((a, r) => (!a || pres(r) < pres(a) ? r : a), null)?.perso;
}

/** "Add a sound here": a sound the detection missed (laugh, scream, breath), 1 s at the playhead.
 * Character picked in "Dubbing", otherwise that of the closest line. "manuel": prepare.py
 * --sounds-only never replaces it (automatic detection can miss sounds). */
function ajouterSon() {
  const p = etat.projet;
  const t0 = +Math.min(Math.max(0, maintenant()), Math.max(0, p.duree - 0.2)).toFixed(2);
  const t1 = +Math.min(p.duree, t0 + 1).toFixed(2);
  const a = etat.persoActif;
  const perso = (a && persoDe(a)) ? a : persoProche(t0, a?.startsWith("@") ? estMienne : undefined) || p.personnages[0]?.id;
  if (!perso) return toast("Add a character first");
  const r = { id: "r" + Date.now().toString(36), perso, start: t0, end: t1, text: "(…)", manuel: true,
    words: [{ w: " (…)", s: t0, e: t1, a: 1, p: 1, bruit: true }] };
  const i = p.repliques.findIndex((x) => x.start > t0);
  p.repliques.splice(i < 0 ? p.repliques.length : i, 0, r);
  etat.sel = r.id;
  rendreTout(); sauver();
  const li = document.querySelector(`.repliques li[data-id="${r.id}"]`);
  li?.scrollIntoView({ block: "center" });
  li?.querySelector(".r-texte")?.focus();
  toast("Sound added: type what to do (laughs, screams…) and adjust start / end");
}
$("#btn-ajout-son").onclick = () => etat.projet && ajouterSon();

/** Start / end of a sound, editable in the list (the rhythm band follows). */
function changerTempsSon(r, cle, v) {
  if (!Number.isFinite(v)) return rendreTout();
  const start = cle === "start" ? Math.max(0, Math.min(v, r.end - 0.05)) : r.start;
  const end = cle === "end" ? Math.min(etat.projet.duree, Math.max(v, r.start + 0.05)) : r.end;
  Object.assign(r, { start: +start.toFixed(2), end: +end.toFixed(2) });
  r.words = [{ ...r.words[0], s: r.start, e: r.end }];
  etat.projet.repliques.sort((a, b) => a.start - b.start);
  rendreTout(); sauver();
}

function supprimerReplique(r) {
  const liste = etat.projet.repliques;
  const i = liste.indexOf(r);
  liste.splice(i, 1);
  if (etat.sel === r.id) etat.sel = (liste[i] || liste[i - 1])?.id;
  rendreTout(); sauver();
  toast("Line deleted");
}

function fusionner(r) {
  const liste = etat.projet.repliques;
  const i = liste.indexOf(r), s = liste[i + 1];
  if (!s) return;
  r.words = [...r.words, ...s.words];
  r.end = s.end;
  r.text = r.words.map((m) => m.w).join("").trim();
  for (const p of prisesDe(s.id)) { p.replique = r.id; p.perso = r.perso; }
  liste.splice(i + 1, 1);
  rendreTout(); sauver();
}

function rendreApercu() {
  const zone = $("#apercu");
  const D = etat.projet.duree;
  zone.innerHTML = `<span class="fait"></span>`; // part already played (pass 1 bar)
  for (const r of etat.projet.repliques) {
    const i = document.createElement("i");
    i.style.left = `${(r.start / D) * 100}%`;
    i.style.width = `${Math.max(0.15, ((r.end - r.start) / D) * 100)}%`;
    i.style.background = persoDe(r.perso)?.couleur || "#888";
    if (priseChoisie(r.id)) i.className = "doublee";
    zone.append(i);
  }
  zone.append(document.createElement("b"));
}

// ------------------------------------------------------------------ export
// "Export the video" exports right away (current settings), then shows "Your dubbed video is ready".
// "Export again with other options" opens all options and exports again; the first file stays.
// defaults: those of the Settings panel ("Export defaults")
const OPTIONS_EXPORT_DEFAUT = () => ({
  voix_originales: $("#reg-ex-originales").checked, auto_niveau: $("#reg-ex-niveau").checked,
  volume_fond: +$("#reg-ex-fond").value, volume_voix: +$("#reg-ex-voix").value,
});
etat.optionsExport = null;

function vueExport(nom) {
  for (const v of ["attente", "fini", "options"]) $(`#ex-vue-${v}`).hidden = v !== nom;
}

function resumeExport() {
  const p = etat.projet;
  const faites = p.repliques.filter((r) => priseChoisie(r.id)).length;
  return { faites, total: p.repliques.length, texte: `${p.titre} · ${faites} of ${p.repliques.length} lines dubbed` };
}

function exporter() {
  if (!etat.projet) return;
  etat.optionsExport ??= OPTIONS_EXPORT_DEFAUT();
  if (!$("#dlg-export").open) $("#dlg-export").showModal();
  lancerExport(etat.optionsExport);
}

async function lancerExport(opts) {
  const debut = performance.now();
  vueExport("attente");
  $("#ex-attente-resume").textContent = resumeExport().texte;
  try {
    const res = await (await fetch("/api/export", { method: "POST", body: JSON.stringify(opts) })).json();
    if (res.erreur) throw new Error(res.erreur);
    const duree = Math.max(1, Math.round((performance.now() - debut) / 1000));
    $("#ex-fini-resume").textContent = `${resumeExport().texte} · exported in ${duree} s`;
    $("#ex-video").src = "/" + res.video;
    $("#ex-dl-mp4").href = "/" + res.video;
    $("#ex-dl-wav").href = "/" + res.audio;
    $("#ex-chemin").textContent = res.chemin;
    vueExport("fini");
    $("#ex-dl-mp4").focus();
  } catch (err) {
    $("#dlg-export").close();
    toast("Export failed: " + err.message, 6000);
  }
}

function ouvrirOptionsExport() {
  const o = etat.optionsExport ?? OPTIONS_EXPORT_DEFAUT();
  $("#ex-originales").checked = o.voix_originales;
  $("#ex-niveau").checked = o.auto_niveau;
  $("#ex-fond").value = o.volume_fond;
  $("#ex-voix").value = o.volume_voix;
  $("#export-resume").textContent = `${resumeExport().texte} · same picture, new sound mix`;
  majOptionsExport();
  vueExport("options");
  $("#ex-originales").focus();
}

/** Live summary of what the new file will contain. */
function majOptionsExport() {
  const { faites, total } = resumeExport();
  const reste = total - faites, orig = $("#ex-originales").checked, niveau = $("#ex-niveau").checked;
  const pc = (id) => `${Math.round(+$(id).value * 100)} %`;
  for (const id of ["#ex-originales", "#ex-niveau"]) $(id).closest(".option").querySelector(".etat-option").textContent = $(id).checked ? "On" : "Off";
  $("#ex-originales-aide").textContent = orig
    ? `The ${reste} line${reste > 1 ? "s" : ""} nobody recorded keep their original voice.`
    : `The ${reste} line${reste > 1 ? "s" : ""} nobody recorded stay silent: only the background plays there.`;
  $("#ex-fond-val").textContent = pc("#ex-fond");
  $("#ex-voix-val").textContent = pc("#ex-voix");
  $("#ex-contenu").textContent = `${etat.projet.titre}, ${duree(etat.projet.duree)}. ${faites} line${faites > 1 ? "s" : ""} in your voices, `
    + `${orig ? "original voices" : "silence"} on the other ${reste}, ${niveau ? "takes matched to the originals" : "takes as recorded"}, `
    + `background at ${pc("#ex-fond")}, voices at ${pc("#ex-voix")}.`;
  remplirCurseurs($("#ex-vue-options"));
}

$("#ex-vue-options").oninput = majOptionsExport;
$("#ex-vers-options").onclick = ouvrirOptionsExport;
$("#ex-retour").onclick = () => vueExport("fini");
$("#ex-annuler-options").onclick = () => vueExport("fini");
$("#ex-defaut").onclick = () => { etat.optionsExport = OPTIONS_EXPORT_DEFAUT(); ouvrirOptionsExport(); };
$("#ex-vue-options").onsubmit = (e) => {
  e.preventDefault();
  etat.optionsExport = {
    voix_originales: $("#ex-originales").checked, auto_niveau: $("#ex-niveau").checked,
    volume_fond: +$("#ex-fond").value, volume_voix: +$("#ex-voix").value,
  };
  lancerExport(etat.optionsExport);
};
$("#ex-biblio").onclick = () => { $("#dlg-export").close(); afficher("accueil"); };
$("#ex-nouvelle-seance").onclick = () => { $("#dlg-export").close(); afficher("salle"); };
$("#dlg-export").addEventListener("close", () => $("#ex-video").pause());
$("#dlg-recap").addEventListener("close", () => {
  $("#recap").removeAttribute("src");
  majBibliotheque();
});
$("#autre-scene").onclick = () => {
  $("#dlg-recap").close();
  $("#ecran-accueil .logo-air").click();
  requestAnimationFrame(() => {
    const gallery = $("#cartes-videos .ouvrir-air") || $("#jouer-vedette");
    gallery.focus({ preventScroll: true });
    gallery.scrollIntoView({ block: "center" });
  });
};
// during export, Esc does not close the dialog (the result would land nowhere)
$("#dlg-export").addEventListener("cancel", (e) => { if (!$("#ex-vue-attente").hidden) e.preventDefault(); });
for (const dlg of document.querySelectorAll("dialog"))
  dlg.addEventListener("click", (e) => { if (e.target.closest("[data-fermer]")) dlg.close(); });

// ------------------------------------------------------------------ controls
$("#btn-lecture").onclick = () => (etat.lecture ? arreter() : jouer(maintenant()));
$("#btn-prec").onclick = () => suivante(-1);
$("#btn-suiv").onclick = () => suivante(1);
$("#btn-enregistrer").onclick = enregistrer;
$("#btn-ecouter").onclick = () => ecouter();
$("#perso-actif").onchange = (e) => choisirPerso(e.target.value);
$("#filtre").onchange = () => { rendreRepliques(); sauver(); };
$("#titre").onchange = (e) => { etat.projet.titre = e.target.value; document.title = `${e.target.value} — Home Dubbing Studio`; sauver(); rendreBarres(); };
// device settings (Settings panel): live preview while sliders move
$("#zoom").oninput = (e) => { etat.zoom = +e.target.value; majSorties(); dessinerExemple(); sauverReglages(); };
// text size: one global setting (taille_texte), adjustable in the studio, Settings and with + / −
const changerTaille = (v) => {
  const el = $("#police");
  el.value = Math.max(+el.min, Math.min(+el.max, Math.round(v * 10) / 10));
  majSorties(); dessinerExemple(); sauverReglages();
};
$("#police").oninput = (e) => changerTaille(+e.target.value);
$("#taille-texte").oninput = (e) => changerTaille(+e.target.value);
const changerPolice = (d) => changerTaille(+$("#police").value + d);
$("#texte-moins").onclick = () => changerPolice(-0.2);
$("#texte-plus").onclick = () => changerPolice(0.2);
$("#latence").oninput = () => { majSorties(); dessinerExemple(); sauverReglages(); };
$("#preroll").oninput = () => { majSorties(); dessinerExemple(); sauverReglages(); };
$("#volume-bips").oninput = () => { majSorties(); dessinerExemple(); sauverReglages(); };
for (const id of ["#bips", "#auto-ecoute"]) $(id).addEventListener("change", () => { majSorties(); dessinerExemple(); sauverReglages(); });
// lettering cards: each written in its own font, so all four must be loaded
for (const nom of ["Patrick Hand", "Kalam", "Shantell Sans", "Inter"]) document.fonts.load(`400 28px "${nom}"`).catch(() => {});
$("#police-bande").addEventListener("change", async (e) => { await chargerPoliceBande(e.target.value); dessinerExemple(); sauverReglages(); });
$("#micro").onchange = () => {
  fermerMicro(); sauverReglages();
  ouvrirMicro().then(() => ($("#niveau-reglages").hidden = false)).catch(() => toast("Microphone unavailable"));
};
$("#btn-tester-micro").onclick = async () => {
  try {
    if (ctx.state === "suspended") await ctx.resume();
    await ouvrirMicro(); $("#niveau-reglages").hidden = false; toast("Microphone on: speak to see the level");
  } catch (_) { toast("Microphone blocked or missing: allow it in the browser", 5000); }
};
// linked fields: copy into the other fields of the same setting, side effects, global save
for (const [k, ids] of Object.entries(LIENS_REGLAGES)) {
  for (const id of ids) {
    const el = document.getElementById(id);
    el.addEventListener(el.type === "range" ? "input" : "change", () => {
      for (const autre of ids) if (autre !== id) ecrireChamp(document.getElementById(autre), lireChamp(el));
      majSorties();
      if (k === "filtre" && etat.projet && id !== "filtre") rendreRepliques();
      if (k === "voix_origine" && etat.projet) return basculerVoixOrigine(el.checked);
      if (k.startsWith("vol_") && id.startsWith("reg-") && etat.lecture && !etat.capture) jouer(maintenant(), { jusqua: etat.lecture.jusqua, mode: etat.lecture.mode });
      sauverReglages();
    });
  }
}
$("#btn-reinit").onclick = async () => {
  appliquerReglages(REGLAGES_DEFAUT);
  $("#micro").value = "";
  etat.zoom = REGLAGES_DEFAUT.zoom;
  await chargerPoliceBande(REGLAGES_DEFAUT.police_bande);
  dessinerExemple(); sauverReglages();
  toast("Settings back to their defaults");
};

/** Device settings: kept for all videos (and in the open project, as before). */
let minuterieReglages;
function sauverReglages() {
  sauver();
  clearTimeout(minuterieReglages);
  minuterieReglages = setTimeout(() => {
    const r = {};
    for (const id of ["micro", "preroll", "bips", "auto-ecoute", "latence", "zoom"]) {
      const el = document.getElementById(id);
      r[id] = el.type === "checkbox" ? el.checked : el.value;
    }
    r.police_bande = document.querySelector('input[name="police-bande"]:checked')?.value || REGLAGES_DEFAUT.police_bande;
    r.volume_bips = +$("#volume-bips").value / 100;
    r.taille_texte = +$("#police").value;
    const extra = {};
    for (const [k, [id]] of Object.entries(LIENS_REGLAGES)) r[k] = extra[k] = lireChamp(document.getElementById(id));
    memo("reglages-extra", JSON.stringify(extra)); // fallback while the server ignores these keys
    fetch("/api/reglages", { method: "PUT", body: JSON.stringify(r) });
  }, 400);
}
for (const id of ["#vol-fond", "#vol-prises", "#enchainer"]) {
  $(id).addEventListener("change", () => {
    sauver();
    if (etat.lecture && !etat.capture && id.startsWith("#vol")) jouer(maintenant(), { jusqua: etat.lecture.jusqua, mode: etat.lecture.mode });
  });
}
$("#btn-ajout-perso").onclick = () => {
  const n = etat.projet.personnages.length + 1;
  const couleurs = ["#ff5d5d", "#4fb3ff", "#ffc93c", "#5ee38b", "#c77dff", "#ff8fd1", "#4ff0e0", "#ff9f43"];
  let id = "p" + n;
  while (persoDe(id)) id += "b";
  etat.projet.personnages.push({ id, nom: `Character ${n}`, couleur: couleurs[(n - 1) % couleurs.length] });
  rendreTout(); sauver();
};
$("#apercu").onclick = (e) => {
  const rect = e.currentTarget.getBoundingClientRect();
  allerA(((e.clientX - rect.left) / rect.width) * etat.projet.duree);
};

// ------------------------------------------------------------------ flow screens
// Library → team, roles and devices → scene. The original guided preview keeps a separate casting step.
const scene = document.querySelector(".scene");
const ETAPES_SEANCE = [["salle", "Room"], ["casting", "Roles"], ["passe", "Scene"]];

// Titles in the session header.
function rendreBarres() {
  for (const el of document.querySelectorAll(".scene-name")) el.textContent = etat.projet?.titre || "";
}

function afficher(ecran) {
  if (combinedRoom && ecran === "casting") ecran = "salle";
  if (!etat.projet && !["accueil", "bienvenue"].includes(ecran)) ecran = "accueil";
  if (ecran !== "studio" && ecran !== "passe" && etat.lecture && !etat.capture) arreter();
  if (reglagesOuverts() && ecran !== "accueil") basculerReglages(false, false);
  if (ecran !== "salle" && voiceMenu.open) voiceMenu.close();
  document.body.dataset.ecran = ecran;
  if (ecran !== "accueil" && !albumPane.hidden) afficherCollection(false);
  if (ecran === "accueil" && albumPane.hidden) majBibliotheque();
  if (["salle", "casting"].includes(ecran)) rendreFil(ecran);
  else if (!etat.capture) {
    fermerCamera();
    if (ecran !== "studio") fermerMicro();
  }
  if (ecran === "salle") {
    rendreNoms();
    if (!etat.repertoire.length && !cardRoom) $("#salle-nom").focus({ preventScroll: true });
    /*  */
      verifierSalle();
    /*  */
  }
  if (ecran === "casting") rendreCasting();
  if (ecran !== "studio") window.scrollTo(0, 0);
  rendreWidget();
}

function rendreFil(ecran) {
  const i = ETAPES_SEANCE.findIndex(([k]) => k === ecran);
  for (const ol of document.querySelectorAll(".fil-seance")) {
    ol.innerHTML = "";
    ETAPES_SEANCE.forEach(([k, nom], j) => {
      const li = document.createElement("li");
      if (j < i && ol.closest("#ecran-casting")) {
        li.className = "faite";
        li.innerHTML = `<button type="button" id="step-room" data-aller="${k}"></button>`;
        li.firstChild.textContent = `${j + 1} ${nom}`;
      } else li.textContent = `${j + 1} ${nom}`;
      if (j === i) li.setAttribute("aria-current", "step");
      ol.append(li);
    });
  }
}

document.addEventListener("click", (e) => {
  const aller = e.target.closest("button[data-aller]");
  if (aller) return afficher(aller.dataset.aller);
  const bv = e.target.closest("button[data-bv]");
  if (bv) {
    const n = bv.dataset.bv;
    if (n === "passer" || n === "biblio") { memo("bienvenue-vue", "1"); return afficher("accueil"); }
    allerEtapeBv(+n);
  }
});

// ------------------------------------------------------------------ team (settings, welcome and "who is in the room")
// The combined room keeps a draft of the cast until the group chooses practice or recording.
let quickCast = null;
const cardRoom = $("#ecran-salle").dataset.room === "cards";
const voiceMenu = $("#voice-menu");
let picking = null;
function positionVoiceMenu() {
  if (!voiceMenu.open) return;
  const trigger = $('#quick-roles [aria-expanded="true"] strong');
  if (!trigger) return;
  const r = trigger.getBoundingClientRect(), gap = 8;
  const left = Math.min(innerWidth - voiceMenu.offsetWidth - 12, Math.max(12,r.left));
  const below = innerHeight-r.bottom-12, above = r.top-12;
  const h = voiceMenu.offsetHeight;
  const top = below >= h+gap || below >= above ? r.bottom+gap : r.top-h-gap;
  voiceMenu.style.left = left+"px";
  voiceMenu.style.top = Math.max(12, Math.min(top,innerHeight-h-12))+"px";
}
function chooseVoice(role, card) {
  picking = role;
  card.setAttribute("aria-expanded","true");
  $("#voice-prompt").textContent = "Voice for " + nomAffiche(role);
  for (const b of document.querySelectorAll("#salle-noms button"))
    b.setAttribute("aria-pressed",String(role.doubleur === b.textContent));
  $("#salle-nom").value = "";
  $("#salle-nom").setCustomValidity("");
  $("#form-salle").hidden = !!etat.repertoire.length;
  $("#quick-add").hidden = !etat.repertoire.length;
  voiceMenu.showModal();
  positionVoiceMenu();
  const target = $('#salle-noms [aria-pressed="true"]') || $("#salle-noms button") || $("#salle-nom");
  target.focus({preventScroll:true});
  target.scrollIntoView({block:"nearest"});
}
voiceMenu.addEventListener("close", () => {
  if (voiceMenu.open) return;
  picking = null;
  $('#quick-roles [aria-expanded="true"]')?.setAttribute("aria-expanded","false");
  $("#salle-nom").value = "";
  majBoutonSalle();
});
voiceMenu.onclick = e => {
  if (e.target !== voiceMenu) return;
  const r = voiceMenu.getBoundingClientRect();
  if (e.clientX<r.left || e.clientX>r.right || e.clientY<r.top || e.clientY>r.bottom) voiceMenu.close();
};
window.addEventListener("resize", positionVoiceMenu);
$("#quick-add").onclick = () => {
  $("#quick-add").hidden = true;
  $("#form-salle").hidden = false;
  positionVoiceMenu();
  $("#salle-nom").focus();
};
$("#voice-close").onclick = () => voiceMenu.close();
function assignVoice(name) {
  const role = picking;
  const index = quickCast.roles.indexOf(role);
  if (index < 0 || !etat.repertoire.includes(name)) return;
  role.doubleur = name;
  const team = etat.repertoire.filter(n => quickCast.roles.some(role=>role.doubleur === n));
  const free = quickCast.roles.filter(r => !team.includes(r.doubleur));
  if (free.length) tirerAuSort({...etat.projet,personnages:quickCast.roles}, team, free);
  quickCast.key = JSON.stringify(team);
  voiceMenu.close();
  selectionnerEquipe(team);
  $("#quick-roles").children[index]?.focus({preventScroll:true});
}
function showQuickCast(shuffle = false) {
  if (!combinedRoom || !etat.projet || !dansSalle()) return;
  const team = etat.equipe, panel = $("#quick-cast");
  panel.hidden = !team.length && !cardRoom;
  if (!team.length && !cardRoom) { quickCast = null; return; }
  if (voiceMenu.open) voiceMenu.close();
  const key = JSON.stringify(team);
  if (shuffle || quickCast?.key !== key || quickCast.project !== etat.projet) {
    const roles = etat.projet.personnages.map(role => ({...role}));
    if (cardRoom && !team.length) for (const role of roles) delete role.doubleur;
    const assigned = new Set(roles.map(role => role.doubleur));
    if (shuffle || [...assigned].some(n => !team.includes(n)) ||
        (!cardRoom && assigned.size < Math.min(team.length, roles.length))) {
      tirerAuSort({...etat.projet, personnages:roles}, team);
    }
    quickCast = {key, roles, project:etat.projet};
  }
  const list = $("#quick-roles");
  const layout = $("#ecran-salle").dataset.room;
  list.replaceChildren();
  $("#quick-shuffle").hidden = cardRoom ? etat.repertoire.length < 2 : team.length < 2;
  for (const role of quickCast.roles) {
    const row = document.createElement(cardRoom ? "button" : "label");
    row.innerHTML = '<img alt=""><span></span><small></small>';
    const image = row.querySelector("img");
    if (layout) {
      const frame = document.createElement("picture");
      image.replaceWith(frame);
      frame.append(image);
      image.onload = () => ajusterVignette(image);
    }
    image.src = urlPhoto(momentPhoto(etat.projet,role));
    row.querySelector("span").textContent = nomAffiche(role);
    row.querySelector("small").textContent = partParole(etat.projet,lignesDe(role));
    if (layout === "columns") {
      const share = row.querySelector("small").textContent;
      row.style.setProperty("--voice-share", share === "<1%" ? "1%" : share);
    }
    if (cardRoom) {
      row.type = "button";
      row.id = "voice-"+list.childElementCount;
      row.setAttribute("aria-haspopup","dialog");
      row.setAttribute("aria-expanded","false");
      row.setAttribute("aria-controls","voice-menu");
      const voice = document.createElement("strong");
      voice.textContent = role.doubleur || "Choose a voice";
      row.append(voice);
      row.onclick = () => chooseVoice(role, row);
      list.append(row);
      continue;
    }
    const select = document.createElement("select");
    row.append(select);
    select.setAttribute("aria-label","Voice for " + nomAffiche(role));
    for (const n of team) select.add(new Option(n,n));
    select.value = role.doubleur;
    select.onchange = () => { role.doubleur = select.value; quickHint(); };
    list.append(row);
  }
  quickHint();
}
function quickHint() {
  const waiting = etat.equipe.filter(n => !quickCast.roles.some(role => role.doubleur === n));
  $("#quick-hint").textContent = cardRoom
    ? etat.repertoire.length ? "Select a card to change the voice." : "Select a card to add your first voice."
    : waiting.length ? "No role yet — " + waiting.join(", ")
    : "Read your lines as they cross the black line. Your take saves automatically.";
}
function startQuick(record) {
  if (!dansSalle() || !quickCast || !etat.equipe.length || salle.attente) return;
  if (!$("#chargement").hidden) return toast("Loading the scene…");
  if (record && !microActif()) return;
  etat.projet.personnages.forEach((role,i) => { role.doubleur = quickCast.roles[i].doubleur; });
  rendreTout();
  sauver();
  entrerPasse(record ? 3 : express ? 2 : 1);
  if (record) enregistrerPasse3();
}
$("#quick-shuffle").onclick = () => {
  if (cardRoom && etat.equipe.length < 2) selectionnerEquipe(etat.repertoire);
  showQuickCast(true);
};
$("#quick-practice").onclick = async () => { if (!cardRoom) await ajouterNoms($("#salle-nom")); startQuick(false); };

function selectionnerEquipe(noms) {
  etat.equipe = etat.repertoire.filter(n => noms.includes(n));
  try { sessionStorage.setItem("doublage-presents", JSON.stringify(etat.equipe)); } catch {}
  for (const b of document.querySelectorAll("#salle-noms button")) {
    b.setAttribute("aria-pressed", String(etat.equipe.includes(b.textContent)));
  }
  $("#salle-compte").textContent = etat.repertoire.length ? etat.equipe.length + " selected" : "";
  $("#salle-tous").hidden = etat.repertoire.length < 2;
  $("#salle-tous").textContent = etat.equipe.length === etat.repertoire.length ? "Clear selection" : "Select all";
  $("#salle-vide").textContent = etat.repertoire.length ? "Select who’s playing." : "Add a name to get started.";
  showQuickCast();
  majBoutonSalle();
}
$("#salle-tous").onclick = () => selectionnerEquipe(etat.equipe.length === etat.repertoire.length ? [] : etat.repertoire);

async function sauverEquipe() {
  const r = await fetch("/api/equipe", { method: "PUT", body: JSON.stringify({ personnes: etat.repertoire }) });
  etat.repertoire = (await r.json()).personnes;
}

function rendreNoms() {
  const salleNoms = $("#salle-noms"), reglagesNoms = $("#reglages-noms");
  salleNoms.replaceChildren();
  reglagesNoms.replaceChildren();
  for (const n of etat.repertoire) {
    const choix = document.createElement("li"), b = document.createElement("button");
    b.type = "button";
    b.textContent = n;
    if (cardRoom && !salleNoms.children.length) b.id = "choose-voice";
    b.onclick = () => picking && cardRoom ? assignVoice(n) : selectionnerEquipe(etat.equipe.includes(n)
      ? etat.equipe.filter(x => x !== n) : [...etat.equipe, n]);
    choix.append(b);
    salleNoms.append(choix);

    const li = document.createElement("li");
    li.innerHTML = `<button class="edit-person" type="button"></button><button type="button">${ico("fermer")}</button>`;
    li.firstChild.textContent = n;
    li.firstChild.setAttribute("aria-label","Rename " + n);
    li.firstChild.onclick = () => editPerson(li.firstChild, n);
    li.lastChild.setAttribute("aria-label", `Remove ${n}`);
    li.lastChild.onclick = async () => {
      etat.repertoire = etat.repertoire.filter(x => x !== n);
      for (const p of etat.projet?.personnages || []) if (p.doubleur === n) delete p.doubleur;
      await sauverEquipe();
      rendreNoms();
      if (etat.projet) { rendreTout(); rendreCasting(); sauver(); }
    };
    reglagesNoms.append(li);
  }
  if (cardRoom && dansSalle() && etat.projet && !etat.equipe.length) {
    const saved = etat.repertoire.filter(n => etat.projet.personnages.some(r => r.doubleur === n));
    selectionnerEquipe(saved.length ? saved : etat.repertoire);
  } else selectionnerEquipe(etat.equipe);
  const np = etat.projet?.personnages.length || 0;
  $("#salle-resume").textContent = np + (np === 1 ? " character" : " characters") + " · " + duree(etat.projet?.duree || 0);
}

function editPerson(button, oldName) {
  const input = document.createElement("input");
  input.value = oldName;
  input.maxLength = 40;
  input.setAttribute("aria-label","New name for " + oldName);
  button.replaceWith(input);
  input.focus(); input.select();
  input.onkeydown = e => {
    e.stopPropagation();
    if (e.key === "Escape") { input.onblur=null; input.replaceWith(button); button.focus(); }
    else if (e.key === "Enter") { e.preventDefault(); input.blur(); }
  };
  input.onblur = async () => {
    const value = input.value.trim();
    if (!value || oldName === value || value.includes(",") || etat.repertoire.includes(value)) {
      if (value && value !== oldName) toast("Choose a different first name.");
      input.replaceWith(button);
      return;
    }
    const replace = n => n === oldName ? value : n;
    const people = etat.repertoire.map(replace);
    input.disabled=true;
    try {
      const response = await fetch("/api/equipe", {method:"PUT",body:JSON.stringify({personnes:people})});
      if (!response.ok) throw Error();
      etat.repertoire = (await response.json()).personnes;
    } catch { input.replaceWith(button); toast("Could not save this name."); return; }
    etat.equipe = etat.equipe.map(replace);
    let modified = false;
    for (const role of etat.projet?.personnages || []) {
      if (role.doubleur === oldName) { role.doubleur = value; modified = true; }
    }
    rendreNoms();
    if (modified) { rendreTout(); rendreCasting(); sauver(); }
  };
}
async function ajouterNoms(champ) {
  const noms = champ.value.split(",").map(x => x.trim().slice(0, 40)).filter(Boolean);
  if (!noms.length) return;
  const role = champ.id === "salle-nom" && cardRoom && picking;
  if (role && noms.length !== 1) {
    champ.setCustomValidity("Choose one name for this role.");
    champ.reportValidity();
    return;
  }
  const nouveaux = [...new Set(noms)].filter(n => !etat.repertoire.includes(n));
  if (role) {
    const submit = $("#form-salle button");
    if (submit.disabled) return;
    submit.disabled = true;
    try {
      if (nouveaux.length) {
        const response = await fetch("/api/equipe", {method:"PUT",body:JSON.stringify({personnes:[...etat.repertoire,...nouveaux]})});
        if (!response.ok) throw Error();
        etat.repertoire = (await response.json()).personnes;
      }
      const index = quickCast.roles.indexOf(role);
      if (picking === role && voiceMenu.open) assignVoice(noms[0]);
      rendreNoms();
      $("#quick-roles").children[index]?.focus({preventScroll:true});
    } catch {
      champ.setCustomValidity("Could not save this name. Try again.");
      champ.reportValidity();
      champ.setCustomValidity("");
    }
    finally { submit.disabled = false; }
    return;
  }
  champ.value = "";
  if (nouveaux.length) {
    etat.repertoire.push(...nouveaux);
    await sauverEquipe();
  }
  if (champ.id === "salle-nom") etat.equipe.push(...noms);
  rendreNoms();
  rendreCasting();
  champ.focus();
}
$("#form-salle").onsubmit = (e) => { e.preventDefault(); ajouterNoms($("#salle-nom")); };
$("#form-reglages-noms").onsubmit = (e) => { e.preventDefault(); ajouterNoms($("#reglages-nom")); };
$("#salle-nom").oninput = e => {
  e.target.setCustomValidity("");
  majBoutonSalle();
};

// Session setup starts in the room for every layout.
function demarrerSeance() {
  afficher("salle");
}

/** New video where no character has a dubber: draw at random right away. */
function distribuerSiLibres() {
  if (!etat.equipe.length || !etat.projet) return;
  const libres = etat.projet.personnages.filter((p) => !p.doubleur || !etat.equipe.includes(p.doubleur));
  if (libres.length === etat.projet.personnages.length) melanger();
  else if (libres.length) { // only characters without a present dubber
    tirerAuSort(etat.projet, etat.equipe, libres);
    rendreTout(); sauver();
  }
}

function melanger() {
  if (!etat.equipe.length || !etat.projet) return;
  tirerAuSort(etat.projet, etat.equipe);
  etat.persoActif = null;
  rendreTout(); sauver();
}

const lignesDe = (p) => etat.projet.repliques.filter((r) => r.perso === p.id);

function rendreResumeEquipe() {
  const ul = $("#resume-equipe");
  ul.innerHTML = "";
  for (const n of etat.equipe) {
    const persos = etat.projet.personnages.filter((p) => p.doubleur === n);
    const lignes = persos.flatMap(lignesDe);
    const nb = lignes.length;
    const li = document.createElement("li");
    li.innerHTML = `<b></b><strong>${partParole(etat.projet, lignes)}</strong> · ${nb} line${nb === 1 ? "" : "s"}`;
    li.title = tempsParole(lignes).toFixed(1) + " seconds of dialogue";
    li.firstChild.textContent = n;
    ul.append(li);
  }
}

/** The dubber's first name, in the character's colour, is itself the picker. */
function remplirPilule(sel, p) {
  sel.innerHTML = "";
  for (const n of etat.equipe) sel.add(new Option(n, n));
  sel.add(new Option("Nobody", "-"));
  sel.value = p.doubleur || "-";
  sel.classList.toggle("vide", !p.doubleur);
}

function rendreCasting() {
  if (!etat.projet) return;
  rendreResumeEquipe();
  $("#btn-remelanger").hidden = etat.equipe.length < 2;
  const info = $("#casting-info");
  info.textContent = !microActif() ? "Practice only. Return to the room to allow the microphone."
    : salle.erreurCamera || "";
  info.hidden = !info.textContent;
  const grille = $("#cartes-casting");
  grille.innerHTML = "";
  // biggest roles first
  const total = tempsParole(etat.projet.repliques);
  const persos = [...etat.projet.personnages].sort((a, b) => tempsParole(lignesDe(b)) - tempsParole(lignesDe(a)));
  for (const p of persos) {
    const lignes = lignesDe(p);
    const parole = tempsParole(lignes);
    const longue = [...lignes].sort((a, b) => (b.end - b.start) - (a.end - a.start))[0];
    const c = document.createElement("article");
    c.className = "carte-role verre";
    c.dataset.id = p.id;
    c.style.setProperty("--c", p.couleur);
    c.innerHTML = `<div class="photo grain"><img alt="" loading="lazy"><span class="quand"></span>
        <button type="button" class="fleche g">${ico("gauche")}</button><button type="button" class="fleche d">${ico("droite")}</button></div>
      <div class="corps">
        <div class="nom-ligne"><i class="pastille"></i><label class="sr" for="nom-${p.id}">Character name</label><input id="nom-${p.id}" class="nom-perso" spellcheck="false"></div>
        <div class="par"><span>dubbed by</span><span class="pilule-qui"><select></select>${ico("bas")}</span></div>
        <p class="stats"><strong>${partParole(etat.projet, lignes)}</strong> · ${lignes.length} line${lignes.length > 1 ? "s" : ""} · ${parole.toFixed(1)} s of speech</p>
        <div class="barre-progres"><i style="width:${total ? (100 * parole) / total : 0}%"></i></div>
        <p class="citation"></p>
      </div>`;
    // frame: a moment where the character speaks; the arrows move between their lines
    const img = c.querySelector("img"), quand = c.querySelector(".quand");
    img.onerror = () => { img.hidden = true; };
    const montrer = (t) => { img.hidden = false; img.src = urlPhoto(t); quand.textContent = fmt(t).replace(/\.\d$/, ""); };
    montrer(momentPhoto(etat.projet, p));
    const moments = lignes.map((r) => +((r.start + r.end) / 2).toFixed(2));
    const pas = (d) => {
      if (!moments.length) return;
      let i = moments.findIndex((m) => m >= momentPhoto(etat.projet, p) - 0.01);
      if (i < 0) i = 0;
      p.vignette = moments[(i + d + moments.length) % moments.length];
      montrer(p.vignette);
      sauver();
    };
    const [g, d] = c.querySelectorAll(".fleche");
    g.setAttribute("aria-label", `Previous frame of ${nomAffiche(p)}`);
    d.setAttribute("aria-label", `Next frame of ${nomAffiche(p)}`);
    g.hidden = d.hidden = moments.length < 2;
    g.onclick = () => pas(-1);
    d.onclick = () => pas(1);

    const nom = c.querySelector(".nom-perso");
    nom.value = nomAffiche(p);
    nom.onchange = () => { p.nom = nom.value.trim() || p.nom; nom.value = nomAffiche(p); rendreTout(); sauver(); };
    nom.onkeydown = (e) => { if (e.key === "Enter") nom.blur(); };

    const sel = c.querySelector("select");
    sel.setAttribute("aria-label", `Who dubs ${nomAffiche(p)}`);
    remplirPilule(sel, p);
    sel.onchange = () => {
      if (sel.value === "-") delete p.doubleur; else p.doubleur = sel.value;
      sel.classList.toggle("vide", !p.doubleur);
      rendreTout(); rendreResumeEquipe(); sauver();
    };
    c.querySelector(".citation").textContent = longue ? `“${longue.text.trim()}”` : "";
    grille.append(c);
  }
}

/** Slot-machine draw: names scroll in each pill and then stop one by one. */
function animerTirage() {
  rendreCasting();
  if (matchMedia("(prefers-reduced-motion: reduce)").matches || !etat.equipe.length) return;
  [...document.querySelectorAll(".carte-role")].forEach((c, k) => {
    const sel = c.querySelector("select"), final = sel.value;
    sel.disabled = true;
    const h = setInterval(() => { sel.value = etat.equipe[Math.floor(Math.random() * etat.equipe.length)]; }, 70);
    setTimeout(() => { clearInterval(h); sel.value = final; sel.disabled = false; }, 500 + k * 220);
  });
}

function allerCasting() {
  memo("consignes-vues", "1");
  const persos = etat.projet.personnages;
  const complet = persos.every(p => etat.equipe.includes(p.doubleur));
  // Make room for a newly selected player when the previous cast occupied every role.
  const places = new Set(persos.map(p => p.doubleur).filter(n => etat.equipe.includes(n)));
  const libres = persos.filter(p => !etat.equipe.includes(p.doubleur)).length;
  const repartir = places.size + libres < Math.min(persos.length, etat.equipe.length);
  if (repartir) melanger();
  else if (!complet) distribuerSiLibres();
  afficher("casting");
  if ((!complet || repartir) && etat.equipe.length > 1) animerTirage();
}
$("#btn-remelanger").onclick = () => { melanger(); animerTirage(); };
$("#btn-cest-parti").onclick = () => {
  if (!$("#chargement").hidden) return toast("Loading the scene…");
  if (!microActif()) return afficher("salle");
  entrerPasse(1);
};

// ------------------------------------------------------------------ library (home)
// Only the collection changes. The header, Settings controls and their scroll position stay mounted.
const albumPane = $("#collection-album");
let montageAlbum;
async function monterAlbum(selection) {
  const response = await fetch("/album.html");
  if (!response.ok) throw Error();
  const page = new DOMParser().parseFromString(await response.text(), "text/html");
  albumPane.replaceChildren(...page.querySelectorAll("main, dialog, #record-undo"));
  $("#album-ajouter").href = "#/new";
  return initialiserAlbum(albumPane, new URLSearchParams(selection));
}
function liensCollection() {
  const library = $(".library-switch .to-library"), album = $(".library-switch .to-album");
  library.href = reglagesOuverts() ? "#/settings" : "#/library";
  album.href = reglagesOuverts() ? "#/album/settings" : "#/album";
  (albumPane.hidden ? album : library).removeAttribute("aria-current");
  (albumPane.hidden ? library : album).setAttribute("aria-current", "page");
}
function afficherCollection(album, selection) {
  if (albumPane.hidden === !album) return;
  $(".biblio").hidden = album;
  albumPane.hidden = !album;
  $("#ecran-accueil").setAttribute("aria-labelledby", album ? "titre-album" : "t-accueil");
  liensCollection();
  if (!album) {
    $("#film")?.pause();
    return;
  }
  if (montageAlbum) montageAlbum.then(refresh => refresh?.());
  else montageAlbum = monterAlbum(selection).catch(() => {
    montageAlbum = null;
    albumPane.textContent = "Could not load the album. Check the studio is running and try again.";
  });
}
const duree = (s) => `${Math.floor(Math.round(s) / 60)}:${String(Math.round(s) % 60).padStart(2, "0")}`;
const ouvertIl = (s) => {
  const j = Math.floor((Date.now() / 1000 - s) / 86400);
  return j <= 0 ? "Opened today" : j === 1 ? "Opened yesterday" : `Opened ${j} days ago`;
};
const depuis = (s) => { s = Math.max(0, Math.round(s)); return s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, "0")} s`; };
const mmss = (s) => { s = Math.max(0, Math.round(s)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };

async function majBibliotheque() {
  try {
    const [liste, album] = await Promise.all([fetch("/api/projets").then(r => r.json()),
      fetch("/api/album").then(r => r.json()).catch(() => null)]);
    liste.recente = album?.editions[0];
    rendreBibliotheque(liste);
    /*  */
  } catch (_) {}
}

function signalerDuree(parent, projet) {
  if (projet.duree <= 120 || !projet.duree) return;
  const info = document.createElement("span");
  info.className = "longue";
  info.tabIndex = 0;
  info.setAttribute("role", "note");
  info.innerHTML = ico("clock") + "<span>Over 2 minutes. This scene may feel long to dub in one go.</span>";
  parent.append(info);
}

function rendreVedette(p, edition) {
  const cadre = $("#vedette");
  cadre.hidden = !p;
  if (!p) return;
  const film = edition?.vues.film;
  const v = cadre.querySelector("video");
  const url = film ? "/api/album/video?" + new URLSearchParams({ dossier: p.dossier, nom: film }) : "";
  if (v.dataset.url !== url) {
    v.hidden = true;
    v.dataset.url = url;
    v.removeAttribute("src");
    if (url) {
      v.onloadedmetadata = () => { v.currentTime = v.duration * .595; };
      v.onseeked = () => { v.hidden = false; };
      v.src = url;
    }
  }
  cadre.querySelector("img").src = "/api/vignette?" + new URLSearchParams({ projet: p.dossier, t: p.photo });
  cadre.querySelector(".sur-titre span").textContent = film ? "Latest recording" : "Recently opened";
  $("#titre-vedette").textContent = edition?.titre || p.titre;
  const voix = edition?.equipe || p.interpretes || [];
  $("#gens-vedette").textContent = voix.join(", ");
  $("#info-vedette").textContent = [duree(p.duree), voix.length && (voix.length + (voix.length === 1 ? " person" : " people")),
    p.roles + (p.roles === 1 ? " role" : " roles"),
    p.repliques + (p.repliques === 1 ? " line" : " lines")].filter(Boolean).join("  ·  ");
  signalerDuree($("#info-vedette"), p);
  $("#voir-vedette").hidden = !film;
  $("#voir-vedette").href = "/album.html?" + new URLSearchParams({ dossier: p.dossier, film });
  $("#jouer-vedette").textContent = film ? "Dub again" : "Open";
  $("#jouer-vedette").classList.toggle("noir", !film);
  $("#jouer-vedette").onclick = () => ouvrirProjet(p.dossier);
}

function rendreBibliotheque(liste = etat.bibliotheque) {
  if (!liste) return;
  etat.bibliotheque = liste;
  const { projets } = liste;
  const filtre = $("#filtrer-videos").value, tri = $("#trier-videos").value;
  const ordre = { short: (a, b) => a.duree - b.duree, roles: (a, b) => a.roles - b.roles,
    name: (a, b) => a.titre.localeCompare(b.titre) };
  const selection = projets.find(p => p.dossier === liste.recente?.dossier) || projets[0];
  const vedette = !express && filtre === "all" && tri === "recent" && !reglagesOuverts() ? selection : null;
  rendreVedette(vedette, vedette?.dossier === liste.recente?.dossier ? liste.recente : null);
  $("#t-accueil span").textContent = express ? "Choose a scene" : vedette ? "More videos" : "Your videos";
  const grille = $("#cartes-videos");
  grille.innerHTML = "";
  let n = 0;
  for (const p of ordre[tri] ? [...projets].sort(ordre[tri]) : projets) {
    if (p === vedette) continue;
    if ((filtre === "short" && p.duree > 120) || (filtre === "started" && (!p.doublees || p.doublees >= p.repliques))
        || (filtre === "new" && p.doublees)) continue;
    const voix = p.interpretes || [], roles = p.roles ?? p.personnages;
    n++;
    const c = document.createElement("article");
    c.className = "carte-video scene-air";
    const faites = p.repliques ? Math.round((100 * p.doublees) / p.repliques) : 0;
    c.innerHTML = `<button type="button" class="ouvrir-air" data-a="seance">
      <span class="vignette"><img alt="" loading="lazy"><span class="duree">${duree(p.duree || 0)}</span>
        ${ico("lecture")}<span class="progression-air" style="width:${faites}%"></span></span>
      <span class="nom-air"></span>
      <span class="detail">${ico("equipe")}${roles} role${roles === 1 ? "" : "s"} · ${p.repliques} line${p.repliques === 1 ? "" : "s"}</span>
      <span class="equipe"></span>
    </button>
    <div class="actions-carte"><button type="button" class="btn btn-plus" aria-haspopup="menu" aria-expanded="false" title="More">${ico("options")}</button></div>`;
    const img = c.querySelector("img");
    img.onerror = () => img.remove();
    img.src = `/api/vignette?projet=${encodeURIComponent(p.dossier)}&t=${p.photo}`;
    c.querySelector(".nom-air").textContent = p.titre.replace(/[⚜️]/gu, "").replace(/\s+/g," ").trim();
    c.querySelector(".ouvrir-air").title = p.titre + " · " + ouvertIl(p.ouvert_le);
    signalerDuree(c, p);
    const personnes = c.querySelector(".equipe");
    if (voix.length) personnes.textContent = `${voix.length} ${voix.length === 1 ? "person" : "people"} · ${voix.join(", ")}`;
    else if (p.equipe.length) personnes.textContent = `${p.equipe.length} cast · ${p.equipe.join(", ")}`;
    personnes.title = personnes.textContent;
    c.querySelector(".ouvrir-air").onclick = () => ouvrirProjet(p.dossier);
    const plus = c.querySelector(".btn-plus");
    plus.setAttribute("aria-label", `More actions for ${p.titre}`);
    plus.onclick = () => ouvrirMenuCarte(plus, p);
    grille.append(c);
  }
  // videos being prepared, next in the same grid
  const prep = document.createElement("div");
  prep.id = "cartes-prep";
  prep.style.display = "contents";
  grille.append(prep);
  rendreCartesPrep();
  const enRoute = actives().length;
  $("#biblio-resume").textContent = n + (enRoute ? ` · ${enRoute} preparing` : "");
  $("#t-accueil").hidden = !n && !enRoute && !!vedette;
  $("#aucun-resultat").hidden = !!vedette || n > 0 || !projets.length || !!enRoute;
  $("#aucun-projet").hidden = projets.length > 0 || etat.preps.some((p) => p.etat !== "annule" && p.etat !== "fini");
  $("#btn-corbeille").hidden = !liste.corbeille;
  $("#btn-corbeille").textContent = `Bin (${liste.corbeille || 0})`;
}

async function ouvrirProjet(dossier, suite = "seance") {
  if (etat.projet && dossier === etat.bibliotheque?.ouvert) { // already loaded: no need to reload the page
    if (suite === "casting" && etat.equipe.length) { distribuerSiLibres(); return afficher("casting"); }
    return demarrerSeance();
  }
  arreter(false);
  toast("Opening…", 8000);
  const r = await fetch("/api/ouvrir", { method: "POST", body: JSON.stringify({ dossier }) });
  if (!r.ok) return toast((await r.json()).erreur || "Could not open this video");
  history.pushState(null, "", `#/v/${encodeURIComponent(dossier)}/${{ casting: "cast" }[suite] || "who"}`);
  location.reload();
}

$("#ajouter-video").onclick = $("#btn-nouvelle").onclick = () => $("#dlg-videos").showModal();
$("#btn-preparer").onclick = async (e) => {
  const id = await lancerPreparation($("#dlg-videos [data-formulaire]"), e.currentTarget);
  if (id == null) return;
  $("#dlg-videos").close();
  ouvrirPrep(id);
};
$("#filtrer-videos").onchange = $("#trier-videos").onchange = () => rendreBibliotheque();
$("#ecran-accueil .logo-air").onclick = $(".library-switch .to-library").onclick = e => {
  if (!albumPane.hidden) {
    if (e.currentTarget.tagName === "BUTTON") location.hash = $(".library-switch .to-library").hash;
    return;
  }
  e.preventDefault();
  $("#filtrer-videos").value = "all"; $("#trier-videos").value = "recent";
  rendreBibliotheque();
  window.scrollTo(0, 0);
};

// ------------------------------------------------------------------ delete a video: bin, Undo, Bin
// Nothing is erased: the server moves the folder to <projects>/.corbeille; Undo (8 s) or "Bin" restore it.
function fermerMenuCarte(rendreFocus = false) {
  const m = document.querySelector(".menu-carte");
  if (!m) return;
  const b = m.previousElementSibling;
  m.remove();
  b?.setAttribute("aria-expanded", "false");
  document.removeEventListener("pointerdown", fermerMenuCarte.dehors, true);
  if (rendreFocus) b?.focus();
}
function ouvrirMenuCarte(bouton, p) {
  const dejaOuvert = bouton.getAttribute("aria-expanded") === "true";
  fermerMenuCarte();
  if (dejaOuvert) return;
  const m = document.createElement("div");
  m.className = "menu-carte";
  m.setAttribute("role", "menu");
  m.setAttribute("aria-label", `Actions for ${p.titre}`);
  // other actions (rename, duplicate) may come here
  const items = [{ libelle: "Delete…", ico: "supprimer", faire: () => demanderSuppression(p, bouton) }];
  for (const it of items) {
    const b = document.createElement("button");
    b.type = "button";
    b.setAttribute("role", "menuitem");
    b.innerHTML = `<svg class="ico" aria-hidden="true"><use href="/icones.svg#${it.ico}"/></svg><span></span>`;
    b.querySelector("span").textContent = it.libelle;
    b.onclick = () => { fermerMenuCarte(); it.faire(); };
    m.append(b);
  }
  m.onkeydown = (e) => {
    const l = [...m.querySelectorAll("[role=menuitem]")], i = l.indexOf(document.activeElement);
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); fermerMenuCarte(true); }
    else if (e.key === "Tab") fermerMenuCarte();
    else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      l[(i + (e.key === "ArrowDown" ? 1 : -1) + l.length) % l.length].focus();
    }
  };
  bouton.after(m);
  bouton.setAttribute("aria-expanded", "true");
  fermerMenuCarte.dehors = (e) => { if (!m.contains(e.target) && e.target.closest(".btn-plus") !== bouton) fermerMenuCarte(); };
  document.addEventListener("pointerdown", fermerMenuCarte.dehors, true);
  m.querySelector("[role=menuitem]").focus();
}

function demanderSuppression(p, bouton) {
  const dlg = $("#dlg-supprimer");
  $("#t-supprimer").textContent = `Delete “${p.titre}”?`;
  dlg.dataset.dossier = p.dossier;
  dlg.onclose = () => { if (dlg.returnValue !== "ok" && bouton.isConnected) bouton.focus(); };
  dlg.returnValue = "";
  $("#supprimer-ok").disabled = false;
  dlg.showModal();
  $("#supprimer-ok").onclick = async () => {
    $("#supprimer-ok").disabled = true;
    const ouverte = etat.projet && p.dossier === etat.bibliotheque?.ouvert;
    let r = null;
    try { r = await fetch(`/api/projets/${encodeURIComponent(p.dossier)}/supprimer`, { method: "POST" }); } catch (_) {}
    const rep = r ? await r.json().catch(() => ({})) : {};
    if (!r?.ok) { $("#supprimer-ok").disabled = false; return toast(rep.erreur || "Could not delete this video", 5000); }
    dlg.close("ok");
    // the open video: the server closed it (ouvert = null), so any opening goes through /api/ouvrir again;
    // etat.projet stays in memory (the display loop reads it) but we can no longer return to the studio

    // focus moves to the next card (or the search) before this one disappears
    const cartes = [...document.querySelectorAll("#cartes-videos .carte-video .btn-plus")];
    const i = cartes.indexOf(bouton);
    const apres = cartes[i + 1] ? i : cartes[i - 1] ? i - 1 : -1;
    await majBibliotheque();
    const suivants = document.querySelectorAll("#cartes-videos .carte-video .btn-plus");
    (apres >= 0 && suivants[apres] ? suivants[apres] : $("#cherche-video")).focus();
    toastAction("Deleted", "Undo", () => restaurerVideo(rep.nom), 8000);
  };
}

async function restaurerVideo(nom) {
  let r = null;
  try { r = await fetch(`/api/corbeille/${encodeURIComponent(nom)}/restaurer`, { method: "POST" }); } catch (_) {}
  if (!r?.ok) return toast(((r && await r.json().catch(() => null)) || {}).erreur || "Could not restore this video", 5000), false;
  await majBibliotheque();
  toast("Restored");
  return true;
}

async function rendreCorbeille() {
  const ul = $("#liste-corbeille");
  let liste = [];
  try { liste = (await (await fetch("/api/corbeille")).json()).corbeille || []; } catch (_) {}
  ul.innerHTML = "";
  if (!liste.length) { ul.innerHTML = `<li class="vide-etat">The bin is empty.</li>`; return; }
  for (const v of liste) {
    const li = document.createElement("li");
    li.innerHTML = `<div class="quoi"><b></b><span></span></div><button type="button" class="btn mini">Restore</button>`;
    li.querySelector("b").textContent = v.titre;
    li.querySelector("span").textContent = ouvertIl(v.supprime_le).replace("Opened", "Deleted");
    const b = li.querySelector("button");
    b.setAttribute("aria-label", `Restore ${v.titre}`);
    b.onclick = async () => {
      b.disabled = true;
      if (!(await restaurerVideo(v.nom))) { b.disabled = false; return; }
      await rendreCorbeille();
      (ul.querySelector("button") || $("#dlg-corbeille .fermer")).focus();
    };
    ul.append(li);
  }
}
$("#btn-corbeille").onclick = async () => { $("#toast").hidden = true; await rendreCorbeille(); $("#dlg-corbeille").showModal(); };

// The same Settings panel pushes the active collection aside.
const reglagesOuverts = () => $("#pousse-reglages").classList.contains("ouvert");
function basculerReglages(ouvert = !reglagesOuverts(), rendreFocus = true) {
  $("#pousse-reglages").classList.toggle("ouvert", ouvert);
  liensCollection();
  if (albumPane.hidden) rendreBibliotheque();
  $("#btn-reglages").setAttribute("aria-expanded", ouvert);
  if (ouvert) { majSorties(); requestAnimationFrame(dessinerExemple); }
  else if (rendreFocus) $("#btn-reglages").focus();
}
$("#btn-reglages").onclick = () => basculerReglages();
$("#pousse-reglages").addEventListener("transitionend", (e) => { if (e.target.id === "pousse-reglages") dessinerExemple(); });
$("#btn-fermer-reglages").onclick = () => basculerReglages(false);
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && ["accueil", "studio"].includes(document.body.dataset.ecran) && reglagesOuverts() && !document.querySelector("dialog[open]") && !etat.capture)
    basculerReglages(false);
});

// ------------------------------------------------------------------ new video: form (dialog and welcome)
for (const zone of document.querySelectorAll("[data-formulaire]")) {
  zone.append($("#modele-formulaire").content.cloneNode(true));
  zone.style.display = "flex"; zone.style.flexDirection = "column"; zone.style.gap = "18px";
  // unique ids per form, so each label targets its own field
  for (const champ of zone.querySelectorAll("[data-champ]")) champ.id = `${zone.dataset.formulaire}-${champ.dataset.champ}`;
  const file = zone.querySelector('[data-champ="fichier"]'), link = zone.querySelector('[data-champ="lien"]');
  if (zone.dataset.formulaire === "bv") {
    zone.querySelector(".link-label").textContent = "Paste a video link";
    link.placeholder = "YouTube, Vimeo or X";
    link.inputMode = "url";
    zone.querySelector('[data-champ="fin"]').placeholder = "1:30";
  }
  const label = zone.querySelector(".file-pick span"), original = label.textContent;
  file.onchange = () => {
    if (file.files.length) link.value = "";
    label.textContent = file.files[0]?.name || original;
  };
  link.addEventListener("input", () => { if (link.value) { file.value = ""; label.textContent = original; } });
}

/** Sends the video (link or file) to the preparation queue; returns the preparation id, or null. */
async function lancerPreparation(zone, btn) {
  const champ = (k) => zone.querySelector(`[data-champ="${k}"]`);
  let video = champ("lien").value.trim();
  const fichier = champ("fichier").files[0];
  btn.disabled = true;
  try {
    if (fichier) {
      toast(`Uploading ${fichier.name}…`, 120000);
      const r = await fetch("/api/televerser?nom=" + encodeURIComponent(fichier.name), { method: "POST", body: fichier });
      const j = await r.json();
      if (!r.ok || j.erreur) throw new Error(j.erreur || "upload failed");
      video = j.chemin;
      $("#toast").hidden = true;
    }
    if (!video) throw new Error("Paste a link or choose a file");
    const opts = { video, debut: champ("debut").value, fin: champ("fin").value, personnages: champ("persos").value };
    const r = await fetch("/api/preparer", { method: "POST", body: JSON.stringify(opts) });
    const j = await r.json();
    if (!r.ok || j.erreur) throw new Error(j.erreur || "could not start the preparation");
    for (const k of ["lien", "fichier", "debut", "fin", "persos"]) champ(k).value = "";
    await majPreparations();
    return j.id ?? (etat.preps.find((p) => p.etat === "en_cours")?.id || "unique");
  } catch (e) {
    toast(e.message, 5000);
    return null;
  } finally {
    btn.disabled = false;
  }
}

// ------------------------------------------------------------------ preparations: queue, widget, dialog
const ETAPES_PREP = [
  ["telechargement", "Download the video", "From the link, up to 1080p", "Downloading"],
  ["extraction", "Extract picture and sound", "A preview for the browser, full quality kept for export", "Extracting picture and sound"],
  ["separation", "Separate voices from the background", "Music and effects stay, the voices go", "Separating voices"],
  ["transcription", "Write out the lines", "Speech to text, only where someone speaks", "Writing out the lines"],
  ["alignement", "Place every word on the voice", "So the text reaches the bar right on time", "Placing every word"],
  ["sons", "Catch laughs, sighs and screams", "Sounds without words become lines too", "Catching laughs and sighs"],
  ["voix", "Recognise the voices", "One character per voice", "Recognising the voices"],
];
etat.suiviEtapes = {};   // id → { etape, depuis, durees{}, journal[] }: each step's duration, measured here
etat.prepSuivie = null;  // the preparation shown in the dialog or the welcome screen (auto-open)
const actives = () => etat.preps.filter((p) => p.etat === "attente" || p.etat === "en_cours");

async function lirePreparations() {
  try {
    const r = await fetch("/api/preparations");
    if (r.ok) return (await r.json()).preparations || [];
  } catch (_) {}
  // old server: a single preparation, no steps
  try {
    const s = await (await fetch("/api/preparation")).json();
    const e = { en_cours: "en_cours", finie: "fini", erreur: "erreur" }[s.etat];
    if (!e) return [];
    return [{ id: "unique", titre: "New video", etat: e, etape: null, etape_nom: null, pourcent: null, debut: null, fin: null,
      projet: s.projet, lignes: null, personnages: null, derniere_ligne: (s.lignes || []).at(-1) || "", journal: s.lignes, position: e === "en_cours" ? 0 : null }];
  } catch (_) { return []; }
}

async function majPreparations() {
  const liste = await lirePreparations();
  const avant = new Map(etat.preps.map((p) => [p.id, p]));
  etat.preps = liste;
  const maint = Date.now() / 1000;
  for (const p of liste) {
    const s = (etat.suiviEtapes[p.id] ??= { etape: p.etape, depuis: p.etape === 1 || p.etape == null ? p.debut ?? maint : maint, durees: {}, journal: [] });
    if (p.etape !== s.etape) {
      if (s.etape) s.durees[s.etape] = maint - s.depuis;
      s.etape = p.etape; s.depuis = maint;
    }
    if (p.journal) s.journal = p.journal;
    else if (p.derniere_ligne && s.journal.at(-1) !== p.derniere_ligne) { s.journal.push(p.derniere_ligne); s.journal.splice(0, s.journal.length - 200); }
    const a = avant.get(p.id);
    if (a && a.etat !== p.etat) {
      if (p.etat === "fini") preparationFinie(p);
      if (["fini", "erreur", "annule"].includes(p.etat)) majBibliotheque();
    }
  }
  if (document.body.dataset.ecran === "accueil") {
    rendreCartesPrep();
    if (etat.bibliotheque) $("#aucun-projet").hidden = etat.bibliotheque.projets.length > 0 || etat.preps.some((p) => p.etat !== "annule" && p.etat !== "fini");
  }
  rendreWidget(); rendrePrepDialogue(); rendreBvPrep();
  clearTimeout(majPreparations.h);
  if (actives().length) majPreparations.h = setTimeout(majPreparations, 1000);
}

/** A preparation just finished. Opened automatically only if it was being watched in the dialog. */
function preparationFinie(p) {
  if (p.id !== etat.prepSuivie || !p.projet) return;
  if ($("#dlg-prep").open) {
    toast("Ready, opening…");
    ouvrirProjet(p.projet, "seance");
  }
}

async function annulerPrep(id) {
  try { await fetch(`/api/preparations/${encodeURIComponent(id)}/annuler`, { method: "POST" }); } catch (_) {}
  majPreparations();
}

/** Re-renders a block without losing keyboard focus (preparations are re-read every second). */
function garderFocus(conteneur, rendu) {
  const cle = conteneur.contains(document.activeElement) ? document.activeElement.dataset.cle : null;
  rendu();
  if (cle) conteneur.querySelector(`[data-cle="${CSS.escape(cle)}"]`)?.focus();
}

const etapeTxt = (p) => {
  if (p.etat === "attente") {
    const devant = actives()[Math.max(0, (p.position ?? 1) - 1)];
    return devant && devant !== p ? `Waiting, starts after ${devant.titre}` : "Waiting";
  }
  if (p.etat === "erreur") return "Preparation failed";
  if (p.etat === "annule") return "Cancelled";
  if (p.etat === "fini") return `Ready${p.lignes != null ? ` · ${p.lignes} lines` : ""}${p.debut && p.fin ? ` · took ${depuis(p.fin - p.debut)}` : ""}`;
  return p.etape ? `${ETAPES_PREP[p.etape - 1][3]} · step ${p.etape} of 7` : "Starting…";
};
const ecoule = (p) => (p.debut ? (p.fin || Date.now() / 1000) - p.debut : 0);

function rendreCartesPrep() {
  const zone = $("#cartes-prep");
  if (!zone) return;
  garderFocus(zone, () => {
    zone.innerHTML = "";
    for (const p of etat.preps.filter((x) => ["attente", "en_cours", "erreur"].includes(x.etat))) {
      const c = document.createElement("article");
      c.className = "carte-video verre prep";
      const pct = p.pourcent ?? 0;
      const badge = p.etat === "attente" ? ["attente", "Waiting"] : p.etat === "erreur" ? ["erreur", "Failed"] : ["", `Preparing${p.pourcent != null ? ` · ${pct}%` : ""}`];
      c.innerHTML = `<div class="vignette grain"><span class="badge ${badge[0]}"></span></div>
        <div class="corps">
          <h2></h2>
          <p class="detail"></p>
          <div class="barre-progres vif" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}"><i style="width:${pct}%"></i></div>
          <p class="equipe detail"></p>
          <div class="actions-carte">
            <button type="button" class="btn grand" data-cle="voir-${p.id}">${p.etat === "erreur" ? "Show the log" : "Show the steps"}</button>
            ${p.etat === "erreur" ? "" : `<button type="button" class="btn grand plat" data-cle="annuler-${p.id}">Cancel</button>`}
          </div>
        </div>`;
      c.querySelector(".badge").textContent = badge[1];
      c.querySelector("h2").textContent = p.titre;
      c.querySelector(".detail").textContent = etapeTxt(p);
      c.querySelector(".barre-progres").setAttribute("aria-label", `Preparation of ${p.titre}`);
      c.querySelector(".equipe").textContent = p.etat === "en_cours" ? `${depuis(ecoule(p))} so far · usually 1 to 3 minutes`
        : p.etat === "attente" ? "Starts by itself" : (p.derniere_ligne || "").slice(0, 120);
      c.querySelector(`[data-cle="voir-${p.id}"]`).onclick = () => ouvrirPrep(p.id);
      const ann = c.querySelector(`[data-cle="annuler-${p.id}"]`);
      if (ann) { ann.setAttribute("aria-label", `Cancel the preparation of ${p.titre}`); ann.onclick = () => annulerPrep(p.id); }
      zone.append(c);
    }
  });
}

/** Bottom-right widget of the library: all videos being prepared, collapsible into a pill. */
function rendreWidget() {
  const w = $("#prep-widget");
  const vis = etat.preps.filter((p) => p.etat !== "annule");
  w.hidden = !vis.length;
  if (!vis.length) return;
  const act = actives(), attente = vis.filter((p) => p.etat === "attente").length;
  const prets = vis.filter((p) => p.etat === "fini").length, rates = vis.filter((p) => p.etat === "erreur").length;
  const titre = act.length ? `Preparing ${act.length} video${act.length > 1 ? "s" : ""}` : `${prets} video${prets > 1 ? "s" : ""} ready`;
  const sous = [attente && `${attente} waiting`, prets && act.length && `${prets} ready`, rates && `${rates} failed`].filter(Boolean).join(" · ");
  $("#prep-titre").textContent = titre;
  if (sous) { const s = document.createElement("span"); s.textContent = ` · ${sous}`; $("#prep-titre").append(s); }
  const replie = memo("prep-replie") === "1";
  $("#prep-pilule").hidden = !replie;
  $("#prep-liste").hidden = replie;
  const enCours = act.find((p) => p.etat === "en_cours");
  $("#prep-pilule-txt").textContent = titre;
  $("#prep-pilule-pct").textContent = enCours?.pourcent != null ? ` · ${enCours.pourcent}%` : "";
  $("#prep-pilule").style.setProperty("--p", `${enCours?.pourcent ?? (act.length ? 0 : 100)}%`);
  garderFocus($("#prep-lignes"), () => {
    const ul = $("#prep-lignes");
    ul.innerHTML = "";
    for (const p of vis) {
      const li = document.createElement("li");
      if (p.etat === "fini") {
        li.innerHTML = `<div class="prep-pret"><span class="coche">${ico("ok")}</span><span class="txt"><b></b><span></span></span>
          <button type="button" class="btn noir" data-cle="ouvrir-${p.id}">Open</button></div>`;
        li.querySelector("b").textContent = p.titre;
        li.querySelector(".txt span").textContent = etapeTxt(p);
        const b = li.querySelector("button");
        b.setAttribute("aria-label", `Open ${p.titre}`);
        b.onclick = () => p.projet && ouvrirProjet(p.projet, "seance");
      } else {
        const pct = p.pourcent ?? 0;
        li.innerHTML = `<button type="button" class="prep-ligne" data-cle="ligne-${p.id}">
          <span class="t1"><span></span><span>${p.etat === "en_cours" && p.pourcent != null ? pct + "%" : ""}</span></span>
          <span class="t2"><span></span><span>${p.etat === "en_cours" ? depuis(ecoule(p)) : ""}</span></span>
          ${ico("droite")}
          ${p.etat === "en_cours" ? `<span class="barre-progres vif"><i style="width:${pct}%"></i></span>` : ""}</button>`;
        li.querySelector(".t1 span").textContent = p.titre;
        li.querySelector(".t2 span").textContent = etapeTxt(p);
        li.querySelector("button").setAttribute("aria-label", `${p.titre}: ${etapeTxt(p)}. Show the steps`);
        li.querySelector("button").onclick = () => ouvrirPrep(p.id);
      }
      ul.append(li);
    }
  });
}
$("#prep-replier").onclick = () => { memo("prep-replie", "1"); rendreWidget(); $("#prep-pilule").focus(); };
$("#prep-pilule").onclick = () => { memo("prep-replie", "0"); rendreWidget(); $("#prep-replier").focus(); };

/** The 7 steps of prepare.py with their state (done · duration, running · duration, upcoming). */
function rendreEtapes(ol, p) {
  const s = etat.suiviEtapes[p.id] || { durees: {} };
  const maint = Date.now() / 1000;
  ol.innerHTML = "";
  ETAPES_PREP.forEach(([, titre, aide], i) => {
    const k = i + 1;
    const faite = p.etat === "fini" || (p.etape && k < p.etape);
    const encours = p.etape === k && ["en_cours", "erreur"].includes(p.etat);
    const li = document.createElement("li");
    li.className = faite ? "faite" : encours ? "encours" : "";
    if (encours) li.setAttribute("aria-current", "step");
    const quand = faite ? `done${s.durees[k] ? " · " + mmss(s.durees[k]) : ""}`
      : encours ? (p.etat === "erreur" ? "failed" : `running · ${mmss(maint - (s.depuis || maint))}`) : "to come";
    li.innerHTML = `<span class="rond-etape">${faite ? ico("ok") : k}</span><span><b></b><small></small></span><span class="quand">${quand}</span>`;
    li.querySelector("b").textContent = titre;
    li.querySelector("small").textContent = aide;
    ol.append(li);
  });
}

function ouvrirPrep(id) {
  etat.prepSuivie = id;
  if (!$("#dlg-prep").open) $("#dlg-prep").showModal();
  rendrePrepDialogue();
}

function rendrePrepDialogue() {
  if (!$("#dlg-prep").open) return;
  const p = etat.preps.find((x) => x.id === etat.prepSuivie);
  if (!p) return;
  const titre = { fini: `${p.titre} is ready`, erreur: "Preparation failed", annule: "Preparation cancelled" }[p.etat] || `Preparing ${p.titre}`;
  $("#t-prep").textContent = titre;
  const active = p.etat === "en_cours";
  $("#prep-sous-titre").textContent = active ? "This scene will open automatically when it’s ready."
    : p.etat === "erreur" ? "See details below." : etapeTxt(p);
  $("#prep-progress").hidden = !active;
  $("#prep-now").textContent = ETAPES_PREP[p.etape - 1]?.[3] || "Starting…";
  const pct = Math.max(0, Math.min(100, Math.round(p.pourcent || 0)));
  $("#prep-percent").textContent = pct + "%";
  $("#prep-bar").value = pct;
  rendreEtapes($("#prep-etapes"), p);
  const journal = $("#nv-journal"), bas = journal.scrollTop + journal.clientHeight >= journal.scrollHeight - 4;
  journal.textContent = (etat.suiviEtapes[p.id]?.journal || []).join("\n");
  if (p.etat === "erreur") $("#prep-details").open = true;
  // the running preparation has its full log at the old address
  if (p.etat === "en_cours" && $("#prep-details").open) {
    fetch("/api/preparation").then((r) => r.json()).then((s) => {
      if (s.lignes?.length && etat.prepSuivie === p.id) { journal.textContent = s.lignes.join("\n"); if (bas) journal.scrollTop = journal.scrollHeight; }
    }).catch(() => {});
  }
  if (bas) journal.scrollTop = journal.scrollHeight;
  $("#prep-annuler").hidden = !["attente", "en_cours"].includes(p.etat);
  const ouvrir = $("#prep-ouvrir");
  ouvrir.disabled = p.etat !== "fini";
  ouvrir.hidden = ouvrir.disabled;
}
$("#prep-annuler").onclick = () => annulerPrep(etat.prepSuivie);
$("#prep-ouvrir").onclick = () => {
  const p = etat.preps.find((x) => x.id === etat.prepSuivie);
  if (p?.projet) ouvrirProjet(p.projet, "seance");
};
$("#prep-details").addEventListener("toggle", rendrePrepDialogue);

// ------------------------------------------------------------------ first launch (welcome)
function ouvrirBienvenue() {
  afficher("bienvenue");
  allerEtapeBv(1);
}

function allerEtapeBv(n) {
  $("#ecran-bienvenue").dataset.etape = n;
  for (const li of document.querySelectorAll("#bv-fil li")) {
    li.className = +li.dataset.n < n ? "faite" : "";
    if (+li.dataset.n === n) li.setAttribute("aria-current", "step"); else li.removeAttribute("aria-current");
  }
  window.scrollTo(0, 0);

  if (n === 4) $("#ecran-bienvenue [data-formulaire] input")?.focus();
  if (n === 5) rendreBvPrep();
  const titre = document.querySelector(`.bv-etape[data-n="${n}"] h1`);
  if (n !== 4 && titre) { titre.tabIndex = -1; titre.focus({ preventScroll: true }); }
}

$("#bv-preparer").onclick = async (e) => {
  const id = await lancerPreparation($("#ecran-bienvenue [data-formulaire]"), e.currentTarget);
  if (id == null) return;
  memo("bienvenue-vue", "1");
  etat.prepSuivie = id;
  allerEtapeBv(5);
};

// All preparation layouts use the same job status and completion controls.
const preparation = $(".preparation");
const preparationLayout = new URLSearchParams(location.search).get("layout");
if (["wave","line","pulse","dial","steps","focus"].includes(preparationLayout)) preparation.dataset.layout = preparationLayout;
const nomsEtapes = ["Get the video", "Extract sound", "Separate voices", "Write the lines", "Time the words", "Find reactions", "Identify speakers"];
for (let i = 0; i < 80; i++) {
  const bar = document.createElement("i");
  bar.style.height = (9 + Math.abs(Math.sin(i*.22) * Math.cos(i*.72)) * 90) + "%";
  $(".prep-wave").append(bar);
}
function rendreBvPrep() {
  if (document.body.dataset.ecran !== "bienvenue") return;
  const p = etat.preps.find(x => x.id === etat.prepSuivie);
  if (!p) return;
  const done = p.etat === "fini", failed = ["erreur", "annule"].includes(p.etat);
  const pct = done ? 100 : Math.min(100, Math.max(0, Math.round(p.pourcent || 0)));
  const step = p.etape || 0;
  $("#prep-heading").textContent = done ? "Your scene is ready" : failed ? "Preparation stopped" : "Preparing your scene";
  $("#bv-prep-titre").textContent = p.titre;
  $("#prep-stage").textContent = done ? "Time to choose your roles" : failed ? "Open the library for details" : ETAPES_PREP[step-1]?.[3] || "Waiting to start";
  $("#bv-prep-temps").textContent = done ? etapeTxt(p) : failed ? "" : [step && ("Step " + step + " of 7"), depuis(ecoule(p)) + " elapsed"].filter(Boolean).join(" · ");
  $(".prep-graphic").setAttribute("aria-valuenow", pct);
  preparation.style.setProperty("--progress", pct + "%");
  $("#prep-value").textContent = pct + "%";
  for (const [i,bar] of [...$(".prep-wave").children].entries()) bar.classList.toggle("past", i < pct * .8);
  const list = $("#bv-prep-etapes");
  list.replaceChildren(...nomsEtapes.map((name,i) => {
    const li = document.createElement("li");
    if (done || i + 1 < step) li.className = "done";
    else if (i + 1 === step) li.setAttribute("aria-current","step");
    const n = document.createElement("span");
    if (li.className) n.innerHTML = ico("ok"); else n.textContent = i + 1;
    li.append(n,name);
    return li;
  }));
  $(".prep-tip").hidden = done || failed;
  $("#bv-distribuer").hidden = !done;
  $('[data-bv="biblio"]').hidden = done;
}
$("#bv-distribuer").onclick = () => {
  const p = etat.preps.find((x) => x.id === etat.prepSuivie);
  if (p?.projet) ouvrirProjet(p.projet);
};

// mic level (room and Settings): read from the same worklet as the capture
(function boucleNiveaux() {
  const n = Math.min(1, (etat.micro?.niveau || 0) * 8);
  for (const zone of [$("#niveau-reglages"), $("#mm-niveau")]) {
    if (zone.offsetParent === null) continue;
    const barres = zone.children;
    for (let i = 0; i < barres.length; i++) {
      barres[i].classList.toggle("on", n * barres.length > i);
      barres[i].style.height = `${30 + 70 * Math.min(1, Math.max(0, n * barres.length - i))}%`;
    }
  }
  requestAnimationFrame(boucleNiveaux);
})();

// ------------------------------------------------------------------ the 3 passes (fullscreen)
// Modes of the studio scene: same audio clock, same video, same rhythm band.
/** Pass 3: the whole scene, everyone, in film order. */
const fileRec = () => [...etat.projet.repliques].sort((a, b) => a.start - b.start);
const enregistrerPasse3 = () => (etat.capture ? arreter() : enregistrerTout());

function entrerPasse(n) {
  if (!etat.projet) return;
  if (ctx.state !== "running") ctx.resume(); // inside the click: Chrome only allows sound after a gesture
  if (etat.capture) arreter();
  else if (etat.lecture) arreter(false);
  etat.passe = n;
  scene.dataset.passe = n;
  document.body.dataset.ecran = "passe";
  for (const li of document.querySelectorAll(".etapes li")) li.classList.toggle("faite", +li.dataset.n < n);
  for (const b of document.querySelectorAll(".etapes [data-etape-passe]")) {
    if (+b.dataset.etapePasse === n) b.setAttribute("aria-current", "step"); else b.removeAttribute("aria-current");
  }
  majPasse.cle = null;
  // pass 1: the line timeline moves into the dark bottom bar; otherwise it goes back to its place
  if (n === 1) document.querySelector(".pb-apercu").append($("#apercu"));
  else $(".rythmo-cadre").after($("#apercu"));
  if (!enPleinEcran() && (scene.requestFullscreen || scene.webkitRequestFullscreen)) {
    Promise.resolve((scene.requestFullscreen || scene.webkitRequestFullscreen).call(scene))
      .then(() => navigator.keyboard?.lock?.(["Escape"])) // Esc then reaches the page: it stops a take without exiting
      .catch(() => {});
  }
  if (combinedRoom) $("#pb-suite").firstChild.textContent = microActif() ? "Next " : "Set up mic ";
  if (n === 3) {
    // everyone at once: all lines big on the band; the studio choice comes back on exit
    if (!("persoAvantPasse" in etat)) etat.persoAvantPasse = etat.persoActif;
    etat.persoActif = null;
    const premiere = fileRec()[0];
    if (premiere) { // the band and HUD show the scene start, where recording will begin
      selectionner(premiere.id);
      etat.posPause = 0;
      $("#video").currentTime = 0;
      $("#capture-mode").textContent = cameraActive() ? "Mic + camera · Film muted" : "Mic only · Film muted";
    }
    rendrePasseBas();
  } else jouer(0, { mode: n === 1 ? "original" : "repetition" });
}

function quitterPasse(vers = combinedRoom ? "salle" : "casting") {
  if (!etat.passe || etat.run) return;
  if (etat.capture) return arreter();
  if (etat.lecture) arreter(false);
  etat.passe = null;
  delete scene.dataset.passe;
  if ("persoAvantPasse" in etat) { etat.persoActif = etat.persoAvantPasse; delete etat.persoAvantPasse; sauver(); }
  $(".rythmo-cadre").after($("#apercu"));
  navigator.keyboard?.unlock?.();
  if (enPleinEcran()) (document.exitFullscreen || document.webkitExitFullscreen).call(document);
  rendreTout();
  afficher(vers);
}

/** "Who speaks" bubble (pass 1), "your turn" (pass 2) or "who records" (pass 3), level meter, clock. */
function majPasse(t) {
  $("#pb-temps").textContent = fmt(t); // same tenth-of-a-second reading as the studio (#temps)
  const n = etat.passe, rs = etat.projet.repliques;
  let r = null, petit = "", grand = "", apres = "";
  if (n === 1) {
    r = rs.find((x) => t >= x.start - 0.15 && t <= x.end + 0.15);
    if (r) { const p = persoDe(r.perso); petit = `${nomAffiche(p)} speaks`; grand = p.doubleur ? `${p.doubleur}'s role` : ""; }
  } else if (n === 2) {
    r = rs.find((x) => t >= x.start - 2 && t <= x.end);
    if (r) {
      const p = persoDe(r.perso), reste = r.start - t;
      petit = "Your turn";
      grand = p.doubleur || nomAffiche(p);
      apres = `${p.doubleur ? nomAffiche(p) + " · " : ""}${reste > 0.05 ? `in ${Math.ceil(reste)} s` : "now"}`;
    }
  } else if (etat.capture?.tout) { // everyone continuously: whose turn, line by line
    r = rs.find((x) => x.end >= t);
    if (r) {
      const p = persoDe(r.perso), reste = r.start - t;
      petit = "Your turn";
      grand = p.doubleur || nomAffiche(p);
      apres = `${nomAffiche(p)} · ${reste > 0.05 ? `in ${Math.ceil(reste)} s` : "now"}`;
    }
  } else { // before starting: who opens the scene
    r = fileRec()[0];
    if (r) {
      const p = persoDe(r.perso);
      petit = "First up";
      grand = p.doubleur || nomAffiche(p);
      apres = `${nomAffiche(p)} · ${fileRec().length} lines`;
    }
  }
  const suite = $("#passe-suite");
  const prochaine = n > 1 && rs.find(x => x.perso !== r?.perso && x.start > t && x.start <= t + 5);
  suite.hidden = !prochaine;
  if (prochaine) {
    const p = persoDe(prochaine.perso);
    const texte = "Next · " + etiquetteRole(p) + " · " + Math.ceil(prochaine.start - t) + " s";
    if (suite.textContent !== texte) suite.textContent = texte;
  }
  const bulle = $("#passe-appel");
  const cle = r ? `${n}|${r.id}|${petit}|${grand}|${apres}` : "";
  if (cle !== majPasse.cle) {
    majPasse.cle = cle;
    bulle.hidden = !r;
    if (r) {
      bulle.querySelector(".pastille").style.background = persoDe(r.perso)?.couleur || "#888";
      bulle.querySelector(".appel-petit").textContent = petit;
      bulle.querySelector(".appel-grand").textContent = grand;
      bulle.querySelector(".appel-apres").textContent = apres;
    }
  }
  if (n === 3) {
    const niveau = Math.min(1, (etat.micro?.niveau || 0) * 8);
    const barres = $("#niveau-micro").children;
    for (let i = 0; i < barres.length; i++) barres[i].classList.toggle("on", niveau * barres.length > i);
  }
}
[30, 55, 80, 65, 40, 20].forEach((h, i) => ($("#niveau-micro").children[i].style.height = h + "%"));

/** Pass 3: a single button, "Record the scene · R" then "Stop · Esc". */
function rendrePasseBas() {
  if (!etat.capture) $("#pb-rec").innerHTML = ico("rec") + "Record";
  majPasse.cle = null;
}

$("#pb-lecture").onclick = () => {
  if (etat.lecture) return arreter();
  jouer(maintenant() >= etat.projet.duree - 0.1 ? 0 : maintenant(), { mode: etat.passe === 1 ? "original" : "repetition" });
};
/** Passes 1–2: ⏮ / ⏭ from the studio transport, over all the scene's lines, placed 1 s before the start
 *  (like `suivante` in the studio). While playing, `allerA` restarts on the same clock, same mode; the HUD follows. */
function passeLigne(dir) {
  const t = maintenant(), debuts = fileRec().map((r) => Math.max(0, r.start - 1));
  const cible = dir > 0 ? debuts.find((d) => d > t + 0.05) : debuts.reverse().find((d) => d < t - 0.5);
  if (cible === undefined && dir > 0) return;
  allerA(cible ?? 0);
}
$("#pb-prec").onclick = () => passeLigne(-1);
$("#pb-suiv").onclick = () => passeLigne(1);
$("#pb-rec").onclick = enregistrerPasse3;
$("#btn-sortir-passe").onclick = () => quitterPasse();

// "1 Listen · 2 Rehearse · 3 Record" dots: switch pass directly, staying fullscreen.
// Pass 3 checks the mic in allerPasse; during a
// recording we first ask "Stop the recording?" (the current run is not kept).
function changerPasse(n) {
  if (!etat.passe || etat.run || n === etat.passe) return;
  if (etat.capture) {
    const dlg = $("#dlg-changer");
    if (dlg.open) return;
    scene.append(dlg);
    dlg.dataset.vers = n;
    $("#t-changer").textContent = n === 1 ? "Go back to Listen?" : "Go back to Rehearse?";
    $("#changer-info").textContent = "This will discard the recording in progress. Your saved recordings stay in the album.";
    $("#changer-ok").textContent = n === 1 ? "Discard and listen" : "Discard and rehearse";
    return dlg.showModal();
  }
  if (etat.lecture) arreter(false);
  allerPasse(n);
}
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-etape-passe]");
  if (b) changerPasse(+b.dataset.etapePasse);
});
$("#changer-ok").onclick = () => {
  const n = +$("#dlg-changer").dataset.vers;
  $("#dlg-changer").close();
  if (etat.capture) { etat.capture.abandon = true; arreter(false); }
  allerPasse(n);
};

canal.onmessage = async ({ data }) => {
  if (!etat.projet || data.type !== "maj" || etat.capture || etat.run) return;
  const d = await (await fetch("/api/projet")).json();
  if (d.aucun || d.revision !== etat.projet.revision) return;
  etat.projet.personnages = d.personnages;
  etat.projet.titre = d.titre;
  etat.repertoire = (await (await fetch("/api/equipe")).json()).personnes;
  rendreTout(); rendreNoms(); rendreCasting();
};

// Fullscreen on the whole scene (video + rhythm band + controls), not just the video:
// the band is needed to dub.
function enPleinEcran() { return document.fullscreenElement || document.webkitFullscreenElement; }
function basculerPleinEcran() {
  if (enPleinEcran()) (document.exitFullscreen || document.webkitExitFullscreen).call(document);
  else (scene.requestFullscreen || scene.webkitRequestFullscreen)?.call(scene)?.catch(() => {});
}

// ------------------------------------------------------------------ mic before fullscreen
// The browser's "allow the microphone?" prompt, shown in fullscreen, breaks the session:
// we ask beforehand, in the page. The click on "Go fullscreen" provides the gesture fullscreen requires.

// ------------------------------------------------------------------ microphone help, per browser and per error
// Safari has no padlock on http://localhost and never asks again once denied, so the steps name each browser's
// own setting; macOS can also block the browser itself (System Settings).
const UA = navigator.userAgent;
const NAVIGATEUR = /firefox|fxios/i.test(UA) ? "Firefox" : /edg\//i.test(UA) ? "Edge"
  : /chrome|chromium|crios/i.test(UA) ? "Chrome" : /safari/i.test(UA) ? "Safari" : "";
const MAC = /Macintosh|Mac OS X/.test(UA);

/** Why getUserMedia failed: "absent" (no device), "systeme" (the OS blocks the browser), "occupe" (busy or
 *  unreadable), "bloque" (the site is denied), "ferme" (the browser's question was closed). */
function causeMicro(err, etatPermission) {
  const n = err?.name, m = String(err?.message || "");
  if (n === "NotFoundError" || n === "OverconstrainedError" || n === "DevicesNotFoundError") return "absent";
  if (n === "NotReadableError" || n === "TrackStartError" || n === "AbortError") return /permission|system/i.test(m) ? "systeme" : "occupe";
  // Chrome on macOS: "Permission denied by system"; a site already allowed yet refused also means the OS
  if (n === "NotAllowedError" && (/system/i.test(m) || etatPermission === "granted")) return "systeme";
  if (n === "NotAllowedError" && etatPermission === "prompt" && NAVIGATEUR !== "Safari") return "ferme";
  return "bloque";
}

/** Short steps to get the microphone back, for this browser and this cause (plain text, English). */
function etapesMicro(cause) {
  const appli = NAVIGATEUR || "your browser";
  const macos = `System Settings → Privacy & Security → Microphone: turn on ${appli}, then quit and reopen ${appli}.`;
  if (cause === "absent") return ["No microphone found: plug one in (or pick another in Settings), then press Allow microphone."];
  if (cause === "occupe") return ["Another app is using the microphone: close it, then press Allow microphone.", ...(MAC ? [`Still nothing? ${macos}`] : [])];
  if (cause === "systeme") return MAC ? [macos, "Come back here and press Allow microphone."]
    : ["Your system blocks the microphone for this browser: allow it in the system's privacy settings, then press Allow microphone."];
  if (cause === "ferme") return ["The browser's question was closed. Press Allow microphone to see it again."];
  const site = {
    Safari: ["Safari menu → Settings for localhost… → Microphone: Allow.", "Reload the page (⌘R), then click Allow microphone."],
    Firefox: ["Click the permissions icon (the crossed-out microphone) left of the address bar and remove the block.", "Reload the page, then press Allow microphone."],
  }[NAVIGATEUR] || ["Click the site settings icon left of the address bar → Microphone: Allow.", "Reload the page, then press Allow microphone."];
  return MAC ? [...site, macos] : site;
}

// Permissions are handled in the room. Camera failure never blocks the mic.
const salle = { attente: false, erreur: "", erreurCamera: "" };
const dansSalle = () => document.body.dataset.ecran === "salle";
const microActif = () => etat.micro?.stream.getAudioTracks()[0]?.readyState === "live";
const cameraActive = () => etat.camera?.getVideoTracks()[0]?.readyState === "live";
const cameraVoulue = () => $("#salle-camera").checked;
$("#salle-camera").checked = memo("camera") !== "off";

function fermerCamera() {
  etat.camera?.getTracks().forEach(piste => piste.stop());
  etat.camera = null;
  $("#salle-apercu").srcObject = null;
  $("#salle-apercu").hidden = true;
}

function majBoutonSalle() {
  const b = $("#btn-distribuer");
  b.disabled = salle.attente || !(etat.equipe.length || $("#salle-nom").value.trim());
  $("#salle-vide").hidden = !b.disabled || salle.attente;
  const blocked = !!salle.erreur;
  b.disabled ||= blocked;
  $("#mm-retry").hidden = !blocked;
  $("#mm-retry").disabled = salle.attente;
  $("#mm-retry").textContent = salle.attente ? "Checking…" : "Allow microphone";
  b.textContent = blocked ? "Choose roles" : salle.attente ? "Checking devices…"
    : !microActif() ? (cameraVoulue() ? "Allow mic & camera" : "Allow microphone")
    : cameraVoulue() && !cameraActive() && !salle.erreurCamera ? "Allow camera" : "Choose roles";
  if (combinedRoom) {
    $("#quick-practice").disabled = salle.attente || !(etat.equipe.length || $("#salle-nom").value.trim());
    const ready = microActif() && (!cameraVoulue() || cameraActive() || !!salle.erreurCamera);
    if (blocked || (!salle.attente && ready)) b.textContent = "Record";
  }
  $("#salle-micro").disabled = salle.attente || (blocked && salle.erreur === "bloque");
  $("#salle-camera").disabled = salle.attente;
  $(".materiel").classList.toggle("mic-blocked", blocked);
}

function aideMicro(cause = "") {
  salle.erreur = cause;
  $("#mm-niveau").hidden = !microActif();
  const steps = cause ? etapesMicro(cause) : [];
  $("#mm-help").hidden = steps.length < 2;
  $("#mm-help").open = false;
  $("#mm-help p").textContent = steps.slice(1).join(" ");
  $("#mm-aide").textContent = cause ? steps[0]
    : microActif() ? "Speak to check the level." : "Allow the microphone to record your voices.";
  $("#conseils").hidden = combinedRoom ? !cause || !cardRoom : !!memo("consignes-vues") && microActif() && !cause;
  majBoutonSalle();
}

async function permission(nom) {
  try { return await navigator.permissions.query({ name: nom }); } catch { return null; }
}

async function verifierSalle() {
  salle.erreurCamera = "";
  $("#camera-statut").textContent = "";
  aideMicro();
  await listerMicros().catch(() => {});
  const [micro, camera] = await Promise.all([permission("microphone"), permission("camera")]);
  if (!dansSalle() || salle.attente) return;
  if (salle.permission) salle.permission.onchange = null;
  salle.permission = micro;
  if (micro) micro.onchange = () => {
    if (dansSalle() && !salle.attente) verifierSalle();
  };
  if (micro?.state === "denied") { fermerMicro(); fermerCamera(); return aideMicro("bloque"); }
  if (microActif() || micro?.state === "granted") {
    await preparerSalle(false, camera?.state === "granted");
  }
}

async function preparerSalle(avancer, camera) {
  if (salle.attente) return;
  salle.attente = true;
  majBoutonSalle();
  try {
    if (ctx.state === "suspended") ctx.resume().catch(() => {});
    await ouvrirMicro();
    if (!dansSalle()) return fermerMicro();
    aideMicro();
    if (camera && cameraVoulue() && !cameraActive()) {
      try {
        if (!window.MediaRecorder) throw new Error("Camera recording unavailable");
        etat.camera = await navigator.mediaDevices.getUserMedia({ audio: false,
          video: { facingMode: "user", width: { ideal: 1280 }, height: { ideal: 720 }, frameRate: { ideal: 30 } } });
        if (!dansSalle() || !cameraVoulue()) return fermerCamera();
        salle.erreurCamera = "";
        $("#salle-apercu").srcObject = etat.camera;
        $("#salle-apercu").hidden = false;
        etat.camera.getVideoTracks()[0].onended = () => {
          fermerCamera();
          salle.erreurCamera = "Camera disconnected. You can still dub the film.";
          $("#camera-statut").textContent = salle.erreurCamera;
          if (etat.passe) $("#capture-mode").textContent = "Mic only · Film muted";
          if (document.body.dataset.ecran === "casting") rendreCasting();
          majBoutonSalle();
        };
      } catch {
        salle.erreurCamera = "Camera unavailable. You can still dub the film with the microphone.";
      }
      $("#camera-statut").textContent = salle.erreurCamera;
    }
    if (avancer && dansSalle() && etat.equipe.length) allerCasting();
  } catch (e) {
    if (dansSalle()) { fermerCamera(); aideMicro(causeMicro(e, (await permission("microphone"))?.state)); }
  } finally {
    salle.attente = false;
    majBoutonSalle();
  }
}

$("#salle-camera").onchange = () => {
  memo("camera", cameraVoulue() ? "on" : "off");
  salle.erreurCamera = "";
  $("#camera-statut").textContent = "";
  if (!cameraVoulue()) fermerCamera();
  majBoutonSalle();
};
$("#salle-micro").onchange = () => {
  fermerMicro();
  $("#micro").value = $("#salle-micro").value;
  sauverReglages();
  preparerSalle(false, false);
};
$("#btn-distribuer").onclick = async () => {
  if (!cardRoom) await ajouterNoms($("#salle-nom"));
  if (!etat.equipe.length || !dansSalle()) return;
  if (combinedRoom && microActif() && (!cameraVoulue() || cameraActive() || salle.erreurCamera)) return startQuick(true);
  // A permission request must never silently start a recording.
  preparerSalle(!combinedRoom, !salle.erreurCamera);
};
$("#mm-retry").onclick = () => preparerSalle(false, !salle.erreurCamera);
window.addEventListener("pagehide", () => { fermerCamera(); fermerMicro(); });
function allerPasse(n) {
  if (n === 3 && !microActif()) return quitterPasse("salle");
  entrerPasse(n);
}

function surPleinEcran() {
  const on = !!enPleinEcran();
  scene.classList.toggle("plein", on && !etat.passe);
  $("#btn-plein").textContent = on ? "Exit fullscreen · F" : "Fullscreen · F";
  // the toast must be inside the fullscreen element to stay visible
  (on ? scene : document.body).appendChild($("#toast"));
  if (!on && etat.passe) quitterPasse(); // browser Esc during a pass
}
document.addEventListener("fullscreenchange", surPleinEcran);
document.addEventListener("webkitfullscreenchange", surPleinEcran);
$("#btn-plein").onclick = basculerPleinEcran;

// fullscreen editor by default; "Characters & lines" opens the panel, which slides in and pushes the scene
function basculerPanneau(ouvert = !$("#pousse-studio").classList.contains("ouvert")) {
  if (ouvert && reglagesOuverts()) basculerReglages(false, false); // only one side panel open at a time
  $("#pousse-studio").classList.toggle("ouvert", ouvert);
  $("#btn-panneau").setAttribute("aria-expanded", ouvert);
  if (ouvert) document.querySelector("#repliques li.sel")?.scrollIntoView({ block: "nearest" });
}
$("#btn-panneau").onclick = () => basculerPanneau();
$("#btn-fermer-panneau").onclick = () => { basculerPanneau(false); $("#btn-panneau").focus(); };
$("#video").addEventListener("dblclick", () => { if (!etat.passe) basculerPleinEcran(); });

document.addEventListener("keydown", (e) => {
  const ecran = document.body.dataset.ecran;
  if (etat.run) return;
  if (ecran !== "studio" && ecran !== "passe") return;
  if (e.target.closest("input, select, [contenteditable], dialog, #reglages")) return;
  if (ecran === "passe") {
    if (!e.metaKey && !e.ctrlKey && ["+", "=", "-", "_"].includes(e.key)) {
      e.preventDefault(); return changerPolice(["+", "="].includes(e.key) ? 0.2 : -0.2);
    }
    if (e.key === "Escape") { e.preventDefault(); etat.capture ? arreter() : quitterPasse(); }
    else if (e.code === "Space" && etat.passe !== 3) { e.preventDefault(); $("#pb-lecture").click(); }
    else if ((e.key === "ArrowLeft" || e.key === "ArrowRight") && etat.passe !== 3) { e.preventDefault(); passeLigne(e.key === "ArrowRight" ? 1 : -1); }
    else if ((e.key === "r" || e.key === "R") && etat.passe === 3) { e.preventDefault(); enregistrerPasse3(); }
    else if ((e.key === "v" || e.key === "V") && etat.passe === 2) { e.preventDefault(); basculerVoixOrigine(); }
    else if (["1", "2", "3"].includes(e.key) && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); changerPasse(+e.key); }
    return;
  }
  if (e.code === "Space") { e.preventDefault(); $("#btn-lecture").click(); }
  else if (e.key === "r" || e.key === "R") { e.preventDefault(); enregistrer(); }
  else if (e.key === "ArrowRight") { e.preventDefault(); suivante(1); }
  else if (e.key === "ArrowLeft") { e.preventDefault(); suivante(-1); }
  else if (e.key === "Enter") { e.preventDefault(); ecouter(); }
  else if (e.key === "v" || e.key === "V") { e.preventDefault(); basculerVoixOrigine(); }
  else if (e.key === "f" || e.key === "F") { e.preventDefault(); basculerPleinEcran(); }
  else if (e.key === "+" || e.key === "=") { e.preventDefault(); changerPolice(0.1); }
  else if (e.key === "-" || e.key === "_") { e.preventDefault(); changerPolice(-0.1); }
  else if (e.key === "Escape" && etat.capture) arreter();
});

// ------------------------------------------------------------------ addresses: one screen = one URL
// Each screen has its own URL so a reload or Back keeps the user's place.
// Hash routes (the static server always serves "/"): #/library, #/settings, #/album, #/album/settings, #/new, #/prep/<id>, #/welcome/<n>,
// #/v/<folder>/who|cast|method|studio|studio/settings|pass/<n>|done|export. The URL is derived from the page (routeCourante) and pushed
// to history on every change; Back/Forward and reload go through allerRoute.
const ROUTE_ECRAN = { who: "salle", cast: combinedRoom ? "salle" : "casting", method: "salle" };
const route = { applique: false };

/** The address of what is shown: screen, pass, welcome step, open dialog, Settings. */
function routeCourante() {
  const e = document.body.dataset.ecran, id = etat.projet && etat.bibliotheque?.ouvert;
  const v = (s) => (id ? `#/v/${encodeURIComponent(id)}/${s}` : "#/library");
  if (e === "bienvenue") return `#/welcome/${$("#ecran-bienvenue").dataset.etape || 1}`;
  if ($("#dlg-revue").open) return v("done");
  if ($("#dlg-export").open) return v("export");
  if (e === "passe" && etat.passe) return v(`pass/${etat.passe}`);
  const k = Object.keys(ROUTE_ECRAN).find((r) => ROUTE_ECRAN[r] === e);
  if (k) return v(k === "studio" && reglagesOuverts() ? "studio/settings" : k);
  if ($("#dlg-prep").open && etat.prepSuivie != null) return `#/prep/${encodeURIComponent(etat.prepSuivie)}`;
  if ($("#dlg-videos").open) return "#/new";
  if (!albumPane.hidden) return reglagesOuverts() ? "#/album/settings" : "#/album";
  return reglagesOuverts() ? "#/settings" : "#/library";
}

function majUrl() {
  if (route.applique || !document.body.dataset.ecran) return;
  const h = routeCourante();
  if (h !== location.hash) history.pushState(null, "", h);
}
// a single listener: any change of screen, pass, step, dialog or Settings updates the URL
{
  const obs = new MutationObserver(majUrl), voir = (el, attr) => obs.observe(el, { attributes: true, attributeFilter: [attr] });
  voir(document.body, "data-ecran"); voir(scene, "data-passe"); voir($("#ecran-bienvenue"), "data-etape");
  voir($("#pousse-reglages"), "class");
  for (const id of ["#dlg-revue", "#dlg-export", "#dlg-prep", "#dlg-videos"]) voir($(id), "open");
}

/** Goes to address `h` (page load, Back/Forward). A reloaded pass or "Done!" returns to the
 *  room: fullscreen needs a click, and the mic is checked first; a reloaded export returns to the studio. */
async function allerRoute(h, auChargement = false) {
  if (etat.run || etat.capture?.tout) {
    if (etat.capture) arreter();
    history.replaceState(null, "", routeCourante());
    return;
  }
  if (/^#(?:studio$|\/v\/[^/]+\/(?:studio(?:\/settings)?|export|lines|characters)$)/.test(h)) {
    h = h.endsWith("/settings") ? "#/settings" : "#/library";
    history.replaceState(null, "", h);
  }
  const anciens = { seance: "who", casting: "cast" }; // old addresses (#seance…)
  const m = h.match(/^#\/v\/([^/]+)\/(.+)$/);
  const id = m && decodeURIComponent(m[1]);
  let s = m ? m[2] : anciens[h.slice(1)] && etat.projet ? anciens[h.slice(1)] : null;
  if (m && id !== (etat.projet && etat.bibliotheque?.ouvert)) {
    // a different video from the one open on the server: open it, then the page reloads on the same address
    let essai = null;
    try { essai = sessionStorage.getItem("route-essai"); } catch (_) {}
    if (essai !== id) {
      try { sessionStorage.setItem("route-essai", id); } catch (_) {}
      const r = await fetch("/api/ouvrir", { method: "POST", body: JSON.stringify({ dossier: id }) }).catch(() => null);
      if (r?.ok) return location.reload();
    }
    toast("This video is not in the library any more");
    s = null; h = "#/library";
  }
  try { sessionStorage.removeItem("route-essai"); } catch (_) {}
  route.applique = true;
  try {
    const pas = s?.match(/^pass\/([123])$/);
    for (const d of document.querySelectorAll("dialog[open]")) {
      const garder = (d.id === "dlg-revue" && s === "done") || (d.id === "dlg-export" && s === "export")
        || (d.id === "dlg-videos" && h === "#/new") || (d.id === "dlg-prep" && h.startsWith("#/prep/"));
      if (!garder) d.close();
    }
    const album = h.match(/^#\/album(\/settings)?(?:\?(.*))?$/);
    const settings = h === "#/settings" || !!album?.[1];
    if (!settings && reglagesOuverts()) basculerReglages(false, false);
    if (s) {
      if (pas && etat.passe && !auChargement) { if (etat.passe !== +pas[1]) entrerPasse(+pas[1]); }
      else if (s === "done" && etat.passe && $("#dlg-revue").open) {}
      else {
        const ecran = ROUTE_ECRAN[s] || "salle";
        if (etat.passe) quitterPasse(ecran);
        if (ecran === "casting" && (!etat.equipe.length || !microActif())) afficher("salle");
        else if (ecran === "casting") allerCasting();
        else afficher(ecran);
      }
    } else if (h.startsWith("#/welcome/")) {
      if (etat.passe) quitterPasse("accueil");
      const n = Math.min(5, Math.max(1, +h.split("/")[2] || 1));
      if (n === 5 && etat.prepSuivie == null) etat.prepSuivie = etat.preps.at(-1)?.id ?? null;
      afficher("bienvenue");
      allerEtapeBv(n === 1 || (n === 5 && etat.prepSuivie != null) ? n : 4);
    } else {
      if (etat.passe) quitterPasse("accueil");
      afficherCollection(!!album, album?.[2]);
      afficher("accueil");
      if (settings && !reglagesOuverts()) basculerReglages(true);
      else if (h === "#/new" && !$("#dlg-videos").open) {
        $("#dlg-videos").showModal();
        if (new URLSearchParams(location.search).has("custom")) $("#dlg-videos .custom-scene").open = true;
      }
      else if (h.startsWith("#/prep/")) {
        const p = etat.preps.find((x) => String(x.id) === decodeURIComponent(h.slice(7)));
        if (p) ouvrirPrep(p.id);
      }
    }
  } finally {
    route.applique = false;
    history.replaceState(null, "", routeCourante()); // the real address (a reloaded pass returns to the room)
  }
}
window.addEventListener("popstate", () => allerRoute(location.hash));

charger().catch((e) => {
  $("#chargement").textContent = "Could not load the video: " + e.message;
  console.error(e);
});

// ------------------------------------------------------------------ rounded picture corners
// Keep the full active picture, including captions. Ignore a black edge only
// when multiple frames agree on the size of the two opposite bars.
let bords = { x: 0, y: 0 };
function mesurerBords(video) {
  const w = 240, h = 160;
  const canvas = document.createElement("canvas");
  canvas.width = w; canvas.height = h;
  const g = canvas.getContext("2d", { willReadFrequently: true });
  let precedent, essais = 0, dernier = -1;
  function verifier() {
    if (video.readyState < 2 || Math.abs(video.currentTime - dernier) < .24 || essais >= 14) return;
    dernier = video.currentTime;
    essais++;
    g.drawImage(video, 0, 0, w, h);
    const pixels = g.getImageData(0, 0, w, h).data;
    const bord = (taille, longueur, vertical, sens) => {
      for (let i = 0; i < taille * .29; i++) {
        const pos = sens ? taille - 1 - i : i;
        let clairs = 0;
        for (let j = 0; j < longueur; j++) {
          const k = (vertical ? j * w + pos : pos * w + j) * 4;
          if (Math.max(pixels[k], pixels[k + 1], pixels[k + 2]) > 21 && ++clairs > longueur * .025) return i;
        }
      }
      return -1;
    };
    const paire = (a, b, taille) => a < 0 || b < 0 || Math.abs(a - b) > 3 ? null
      : Math.min(a, b) < 3 ? 0 : (Math.min(a, b) + .5) / taille;
    const x = paire(bord(w, h, true, false), bord(w, h, true, true), w);
    const y = paire(bord(h, w, false, false), bord(h, w, false, true), h);
    if (x == null || y == null) return;
    if (precedent && Math.abs(precedent.x - x) < .009 && Math.abs(precedent.y - y) < .013) {
      bords = { x: Math.min(x, precedent.x), y: Math.min(y, precedent.y) };
      ajusterVideo();
      video.removeEventListener("timeupdate", verifier);
    }
    precedent = { x, y };
  }
  video.addEventListener("timeupdate", verifier);
  video.addEventListener("loadeddata", verifier, { once: true });
}

function ajusterVideo() {
  const v = $("#video"), cadre = v.parentElement;
  if (!v.videoWidth || !cadre.clientHeight) return;
  const cw = cadre.clientWidth, ch = cadre.clientHeight;
  const r = v.videoWidth / v.videoHeight;
  const { x, y } = bords;
  const marge = etat.passe ? 6 : 0;
  const w = Math.min((cw - marge * 2) / (1 - 2 * x), (ch - marge * 2) * r / (1 - 2 * y));
  const h = w / r;
  const rayon = Math.min(28, Math.round(Math.min(w, h) * .065));
  Object.assign(v.style, { width: w + "px", height: h + "px", left: (cw - w) / 2 + "px", top: (ch - h) / 2 + "px",
    clipPath: `inset(${100 * y}% ${100 * x}% round ${rayon}px)` });
  v.classList.add("ajustee");
}
mesurerBords($("#video"));
$("#video").addEventListener("loadedmetadata", ajusterVideo);
new ResizeObserver(ajusterVideo).observe($("#video").parentElement);

// ------------------------------------------------------------------ video size (studio)
// The video takes the --taille-video share (25–75 %) of the height it shares with the band; the band keeps at
// least its lanes (--h-bande), so the real upper limit depends on the window and the text size.
// Global taille_video setting; ajusterVideo follows via the .ecran ResizeObserver.
function bornesTailleVideo() {
  const e = $(".ecran"), c = $(".rythmo-cadre");
  const dispo = e.getBoundingClientRect().height + c.getBoundingClientRect().height;
  const hBande = parseFloat(c.style.getPropertyValue("--h-bande")) || 0;
  return { dispo, max: dispo > 0 ? Math.max(0.25, Math.min(0.75, (dispo - hBande) / dispo)) : 0.75 };
}
function appliquerTailleVideo() {
  $(".scene").style.setProperty("--taille-video", +$("#reg-taille-video").value || 0.65);
  majPoigneeVideo();
}
/** Handle (role=separator) and − / +: the size actually shown, and the current limit. */
function majPoigneeVideo() {
  const p = $("#poignee-video");
  if (!p || document.body.dataset.ecran !== "studio") return;
  const { max } = bornesTailleVideo();
  const v = Math.min(+$("#reg-taille-video").value || 0.65, max), pc = Math.round(v * 100);
  p.setAttribute("aria-valuemax", Math.round(max * 100));
  p.setAttribute("aria-valuenow", pc);
  p.setAttribute("aria-valuetext", `Video ${pc} % of the height`);
  $("#btn-video-moins").disabled = v <= 0.255;
  $("#btn-video-plus").disabled = v >= max - 0.005;
}
function poserTailleVideo(v, { garder = true, anime = false } = {}) {
  const { max } = bornesTailleVideo();
  v = Math.round(Math.min(max, Math.max(0.25, v)) * 1000) / 1000;
  const sc = $(".scene");
  if (anime) { // step by step (keyboard, − / +): small glide; by finger, the video follows instantly
    sc.classList.add("anime-taille");
    clearTimeout(poserTailleVideo.minuterie);
    poserTailleVideo.minuterie = setTimeout(() => sc.classList.remove("anime-taille"), 260);
  }
  $("#reg-taille-video").value = v;
  majSorties(); // Settings percentage + appliquerTailleVideo
  if (garder) sauverReglages();
}
(() => {
  const p = $("#poignee-video");
  if (!p) return;
  const actuelle = () => +p.getAttribute("aria-valuenow") / 100;
  let tire = null;
  p.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    e.preventDefault();
    tire = { y: e.clientY, h: $(".ecran").getBoundingClientRect().height, dispo: bornesTailleVideo().dispo };
    p.setPointerCapture(e.pointerId);
    p.classList.add("tire"); document.body.classList.add("tire-video");
  });
  p.addEventListener("pointermove", (e) => {
    if (tire?.dispo) poserTailleVideo((tire.h + e.clientY - tire.y) / tire.dispo, { garder: false });
  });
  const lacher = () => {
    if (!tire) return;
    tire = null;
    p.classList.remove("tire"); document.body.classList.remove("tire-video");
    sauverReglages();
  };
  p.addEventListener("pointerup", lacher);
  p.addEventListener("pointercancel", lacher);
  p.addEventListener("dblclick", () => poserTailleVideo(REGLAGES_DEFAUT.taille_video, { anime: true }));
  p.addEventListener("keydown", (e) => { // horizontal separator: ↑ raises the handle (smaller video)
    const cible = { ArrowUp: actuelle() - 0.05, ArrowDown: actuelle() + 0.05, Home: 0.25, End: 0.75 }[e.key];
    if (cible == null) return;
    e.preventDefault(); e.stopPropagation();
    poserTailleVideo(cible, { anime: true });
  });
  $("#btn-video-moins").onclick = () => poserTailleVideo(actuelle() - 0.05, { anime: true });
  $("#btn-video-plus").onclick = () => poserTailleVideo(actuelle() + 0.05, { anime: true });
  new ResizeObserver(majPoigneeVideo).observe($(".scene")); // the upper limit moves with the window
})();

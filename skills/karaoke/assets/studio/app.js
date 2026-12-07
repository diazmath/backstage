/* Home Karaoke — the studio web app (served by scripts/studio.py).
   Screens: home "Your songs", add + prepare, lyrics, backgrounds (look),
   friends as stickers (optional, always skippable), order + transitions + export. Hash routing (#/…). */
"use strict";

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const app = $("#app");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const mmss = (s) => { s = Math.max(0, Math.round(s || 0)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
const duree = (s) => { s = Math.round(s || 0); return s >= 60 ? `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, "0")}` : `${s} s`; };
const LANGUES = { fr: "French", en: "English", es: "Spanish", pt: "Portuguese", it: "Italian", de: "German" };
const ETAPES = [
  ["Get the song", "From the link or the file"],
  ["Remove the voice", "Music kept clean, the singer's voice set aside as a guide"],
  ["Write out the lyrics", "Speech-to-text model on this computer"],
  ["Time every word and find the beat", "So each word lights up when it is sung, and transitions land on the beat"],
];

// Screen generation: bumped on every route change; a timer or response that arrives late
// (screen left in the meantime) redraws nothing.
let generation = 0;
const perime = (g) => g !== generation;
let minuteurs = [];
function plusTard(fn, ms) {
  const g = generation;
  const id = setTimeout(() => { if (!perime(g)) fn(); }, ms); minuteurs.push(id); return id;
}
let fermerCamera = null;
function arreterTout() {
  minuteurs.forEach(clearTimeout); minuteurs = [];
  cancelAnimationFrame(boucleLecture);
  for (const s of ["#son-fond", "#son-voix", "#son-ecoute"]) { const a = $(s); a.pause(); a.onplay = a.onpause = null; }
  if (fermerCamera) fermerCamera();
}

// Studio unreachable (terminal window closed…): show a banner instead of failing silently.
function horsLigne(oui) {
  let b = $("#hors-ligne");
  if (!oui) { if (b) b.remove(); return; }
  if (b) return;
  b = document.createElement("div");
  b.id = "hors-ligne"; b.className = "hors-ligne"; b.setAttribute("role", "alert");
  b.innerHTML = `<b>Studio stopped: restart it.</b> <span>Run the studio again on this computer, then reload this page. Your last change may not be saved.</span>`;
  document.body.prepend(b);
}

async function api(methode, url, corps, brut = false) {
  const opts = { method: methode, headers: {} };
  if (corps !== undefined) {
    if (brut) opts.body = corps;
    else { opts.body = JSON.stringify(corps); opts.headers["Content-Type"] = "application/json"; }
  }
  let r;
  try { r = await fetch(url, opts); } catch {
    horsLigne(true);
    throw new Error("The studio isn't answering. Restart it, then reload the page.");
  }
  horsLigne(false);
  const d = await r.json().catch(() => ({}));
  if (!r.ok) { const e = new Error(d.erreur || `Something went wrong (error ${r.status}).`); e.statut = r.status; throw e; }
  return d;
}

function toast(msg) {
  const t = document.createElement("div");
  t.className = "toast"; t.textContent = msg; t.setAttribute("role", "status");
  document.body.append(t); setTimeout(() => t.remove(), 4500);
}
// a failed save never goes unnoticed
addEventListener("unhandledrejection", (e) => { e.preventDefault(); toast(e.reason?.message || "Something went wrong."); });

// Failed task message (contract: "erreur" = one sentence, "details" = last raw log lines)
function erreurTache(t, defaut) {
  const brut = t.details || t.derniere_ligne || "";
  return `<p class="erreur">${esc(t.erreur || defaut)}</p>${brut ? `<details class="details"><summary>Details</summary><pre class="journal">${esc(brut)}</pre></details>` : ""}`;
}
// Dismiss a failed or cancelled card (POST /api/taches/<id>/oublier); if the studio lacks this route, it still disappears here.
const oubliees = new Set();
async function oublier(id) {
  oubliees.add(id);
  try { await api("POST", `/api/taches/${encodeURIComponent(id)}/oublier`); } catch (e) { if (e.statut !== 404) toast(e.message); }
}

function entete(gauche, droite = "") {
  return `<header class="entete"><div class="gauche">${gauche}</div><div class="droite">${droite}</div></header>`;
}
const accueil = `<a class="pilule accueil" href="#/">Home</a>`;
// Top bar buttons: secondary pills, then the step's black button. On phones (≤ 600 px),
// the pills move into a "⋯" menu so the bar fits on two rows.
function actions(pilules, principal = "", etiquette = "Steps") {
  const p = pilules.filter(Boolean);
  return `<nav aria-label="${etiquette}" class="rang serre actions">${p.length ? `<span class="larges rang serre">${p.join("")}</span>
    <details class="plus"><summary class="pilule" aria-label="More">⋯</summary><div class="menu">${[`<a class="pilule" href="#/">Home</a>`, ...p].join("")}</div></details>` : ""}${principal}</nav>`;
}
addEventListener("click", (e) => {  // an open menu closes on outside click
  $$("details.plus[open], details.choix-chanson[open]").forEach((x) => { if (!x.contains(e.target)) x.open = false; });
});

// Song picker (top bar of song screens): thumbnail, title, "Song 1 of 3 · artist",
// ‹ › to go to the previous / next song on the same screen, ▾ to pick from the list (no progress line below).
let NUIT = null;
async function chargerNuit() {
  const [s, l] = await Promise.all([api("GET", "/api/soiree"), api("GET", "/api/chansons")]);
  NUIT = { ordre: s.ordre, par: Object.fromEntries(l.chansons.map((x) => [x.dossier, x])) };
}
function selecteurChanson(d, actif, chanson) {
  const o = NUIT ? NUIT.ordre : [], par = NUIT ? NUIT.par : {};
  const i = o.indexOf(d), c = { ...(par[d] || {}), titre: chanson.titre, artiste: chanson.artiste };
  const lien = (x) => `#/chanson/${encodeURIComponent(x)}/${actif}`;
  const mini = (x) => `<span class="mini" style="background-image:url('${esc(par[x]?.vignette || "")}')"></span>`;
  // drawn chevrons (a "‹" glyph isn't vertically centred in the circle)
  const chevron = (sens) => `<svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="${sens === "‹" ? "M15 5l-7 7 7 7" : "M9 5l7 7-7 7"}"/></svg>`;
  const fleche = (x, signe, nom) => x ? `<a class="rond" href="${lien(x)}" aria-label="${nom} song: ${esc(par[x]?.titre || x)}">${chevron(signe)}</a>`
    : `<span class="rond" aria-disabled="true">${chevron(signe)}</span>`;
  const liste = (o.includes(d) ? o : [d, ...o]);
  return `<nav class="selecteur" aria-label="Song">${fleche(i > 0 ? o[i - 1] : null, "‹", "Previous")}
    <details class="choix-chanson"><summary>${mini(d)}<span class="txt"><b>${esc(c.titre || d)}</b>
      <span>${i >= 0 ? `Song ${i + 1} of ${o.length}` : "Not in tonight's karaoke"}${c.artiste ? " · " + esc(c.artiste) : ""}</span></span><svg class="v" width="14" height="14" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9l6 6 6-6"/></svg></summary>
      <div class="menu">${liste.map((x) => `<a href="${lien(x)}" ${x === d ? 'aria-current="true"' : ""}>${mini(x)}<span>${o.includes(x) ? o.indexOf(x) + 1 + " " : ""}${esc(par[x]?.titre || x)}</span></a>`).join("")}</div></details>
    ${fleche(i >= 0 && i < o.length - 1 ? o[i + 1] : null, "›", "Next")}</nav>`;
}

// "Next…" / "Skip" buttons live in the nav bar, never at the bottom of the page.
// suivant = HTML of the step's black button ("Next: …"). With no next step, "Video" is the black button.
// Plain words: Look → Backgrounds, Sing → Video.
function navChanson(d, actif, chanson, suivant = "") {
  const lien = (cle, nom) => `<a class="pilule" href="#/chanson/${encodeURIComponent(d)}/${cle}" ${actif === cle ? 'aria-current="page"' : ""}>${nom}</a>`;
  const video = `<a class="${suivant ? "pilule" : "noir moyen"}" href="#/mix">Video</a>`;
  return entete(`${accueil}${selecteurChanson(d, actif, chanson)}`,
    actions([lien("paroles", "Lyrics"), lien("look", "Backgrounds"), `<a class="pilule" href="#/amis">People</a>`, suivant ? video : ""],
      suivant ? `<span class="sep" aria-hidden="true"></span>${suivant}` : video, "This song"));
}

// ================================================================ routing
async function route() {
  arreterTout();
  const g = ++generation;
  const h = location.hash.replace(/^#/, "") || "/";
  const m = h.match(/^\/chanson\/([^/]+)\/(paroles|look)(\?flux)?$/);
  try {
    if (h === "/") return await ecranAccueil();
    if (h === "/ajouter") return await ecranAjout();
    if (m) await chargerNuit();
    if (perime(g)) return;
    if (m) return m[2] === "paroles" ? await ecranParoles(decodeURIComponent(m[1])) : await ecranLook(decodeURIComponent(m[1]));
    if (h === "/amis") return await ecranAmis();
    if (h === "/mix") return await ecranMix();
    location.hash = "#/";
  } catch (e) {
    if (perime(g)) return;
    app.innerHTML = `<div class="cadre">${entete(accueil)}<p class="erreur">${esc(e.message)}</p></div>`;
  }
}
addEventListener("hashchange", route);

// ================================================================ 1 · home
// The whole card opens the song (no "Open" button, no repeated badges).
function carteChanson(c, dans) {
  const lang = LANGUES[c.langue] || (c.langue ? c.langue.toUpperCase() : "");
  const lien = `#/chanson/${encodeURIComponent(c.dossier)}/paroles`;
  return `<article class="carte ouvrable" data-ouvrir="${esc(lien)}" data-titre="${esc((c.titre + " " + c.artiste).toLowerCase())}">
    <div class="vignette">${c.vignette ? `<img src="${esc(c.vignette)}" alt="">` : `<span class="doux">Making the backgrounds…</span>`}</div>
    <div class="corps">
      <div><h2><a href="${lien}">${esc(c.titre)}</a></h2><p class="doux">${[c.artiste, mmss(c.duree), lang].filter(Boolean).map(esc).join(" · ")}</p>
        ${c.sans_voix ? `<p class="petit doux">No voice found: this looks instrumental</p>` : ""}</div>
      <div class="rang" style="justify-content:space-between">
        <label class="coche"><input type="checkbox" data-dans="${esc(c.dossier)}" ${dans ? "checked" : ""}> Play tonight</label>
        <button class="pilule petite" type="button" data-retirer="${esc(c.dossier)}" aria-label="Remove ${esc(c.titre)}">Remove</button>
      </div>
    </div></article>`;
}

function cartePreparation(p) {
  const etape = p.etape ? `Step ${p.etape} of 4 · ` : "Waiting · ";
  const fini = ["erreur", "annule"].includes(p.etat);
  return `<article class="carte">
    <div class="vignette"><span class="doux">${p.etat === "erreur" ? "Preparation failed" : p.etat === "annule" ? "Cancelled" : esc(ETAPES[(p.etape || 1) - 1][0]) + "…"}</span></div>
    <div class="corps">
      <div><h2>${esc(p.titre)}</h2>${fini ? "" : `<p class="doux">Preparing on this computer</p>`}</div>
      ${p.etat === "erreur" ? erreurTache(p, "Something went wrong while preparing this song.") : ""}
      ${fini ? "" : `<div class="champ"><div class="barre"><div style="width:${p.pourcent}%"></div></div>
        <p class="petit doux num">${etape}${p.pourcent}%${restant(p)}</p></div>`}
      <div class="rang" style="justify-content:flex-end">${fini
        ? `<button class="pilule petite" type="button" data-oublier="${esc(p.id)}" aria-label="Dismiss ${esc(p.titre)}">Dismiss</button>`
        : `<button class="pilule petite" type="button" data-annuler="${esc(p.id)}" aria-label="Cancel and remove ${esc(p.titre)}">Cancel</button>`}</div>
    </div></article>`;
}

function restant(p) {
  if (!p.debut || p.pourcent < 4) return "";
  const passe = Date.now() / 1000 - p.debut;
  const reste = passe * (100 - p.pourcent) / p.pourcent;
  return reste > 90 ? ` · about ${Math.round(reste / 60)} min left` : " · less than 2 min left";
}

async function ecranAccueil() {
  const g = generation;
  const d = await api("GET", "/api/chansons");
  if (perime(g)) return;
  const ordre = d.soiree.ordre;
  const parNom = Object.fromEntries(d.chansons.map((c) => [c.dossier, c]));
  // a failed card stays until "Dismiss"; a cancelled one disappears (Cancel = "Cancel and remove")
  const actives = d.preparations.filter((p) => !oubliees.has(p.id) && ["attente", "en_cours", "erreur"].includes(p.etat));
  const total = d.chansons.reduce((s, c) => s + (c.duree || 0), 0);
  const ce_soir = ordre.filter((x) => parNom[x]);
  // grid in tonight's order, then the other songs
  const rang = (c) => (ordre.includes(c.dossier) ? ordre.indexOf(c.dossier) : 1e6);
  const chansons = [...d.chansons].sort((a, b) => rang(a) - rang(b));
  app.innerHTML = `<div class="cadre">
    ${entete(`<label class="pilule recherche"><span class="sr-only">Search</span>
      <input id="cherche" type="search" placeholder="Title, artist…"></label>`, `<a class="noir" href="#/ajouter">+ Add a song</a>`)}
    ${(d.alertes || []).map((m) => `<div class="alerte" role="status">${esc(m)}</div>`).join("")}
    <div class="titre"><h1>Your songs</h1>
      <p>${d.chansons.length} song${d.chansons.length === 1 ? "" : "s"}${total ? " · " + duree(total) : ""} · made on this computer, nothing sent online.</p></div>
    ${d.chansons.length || actives.length ? `<div class="grille" id="grille">${actives.map(cartePreparation).join("")}${chansons.map((c) => carteChanson(c, ordre.includes(c.dossier))).join("")}</div>`
      : `<div class="vide"><p>No song yet. Add one from a YouTube link or a file on this computer.</p><p style="margin-top:16px"><a class="noir" href="#/ajouter">+ Add a song</a></p></div>`}
    <section class="soiree" aria-label="Tonight's karaoke">
      <div class="champ" style="gap:10px"><h2 class="section">Tonight's karaoke</h2>
        <div class="liste">${ce_soir.length ? ce_soir.map((x, i) => `${i ? '<span class="doux">→</span>' : ""}<span class="puce">${i + 1} ${esc(parNom[x].titre)}</span>`).join("")
          : `<span class="doux" style="font-weight:400">Tick “Play tonight” on the songs you want to sing.</span>`}</div>
        <p class="doux">${ce_soir.length} song${ce_soir.length === 1 ? "" : "s"}${d.duree ? " · " + duree(d.duree) : ""} · smooth transitions on the beat</p></div>
      <a class="noir grand" ${ce_soir.length ? `href="#/mix"` : 'aria-disabled="true" style="opacity:.4;pointer-events:none"'}>Make the karaoke video →</a>
    </section></div>`;
  $("#cherche").addEventListener("input", (e) => {
    const q = e.target.value.toLowerCase();
    $$("#grille .carte[data-titre]").forEach((c) => { c.hidden = q && !c.dataset.titre.includes(q); });
  });
  $$("[data-ouvrir]").forEach((c) => c.addEventListener("click", (e) => {
    if (!e.target.closest("a, button, input, label")) location.hash = c.dataset.ouvrir;
  }));
  $$("[data-dans]").forEach((b) => b.addEventListener("change", async () => {
    try {
      const o = (await api("GET", "/api/soiree")).ordre.filter((x) => x !== b.dataset.dans);
      if (b.checked) o.push(b.dataset.dans);
      await api("PUT", "/api/soiree", { ordre: o });
    } catch (e) { toast(e.message); }
    route();
  }));
  $$("[data-retirer]").forEach((b) => b.addEventListener("click", async () => {
    if (!confirm("Remove this song? It goes to the .corbeille folder next to your songs.")) return;
    try { await api("POST", `/api/chanson/${encodeURIComponent(b.dataset.retirer)}/supprimer`); route(); } catch (e) { toast(e.message); }
  }));
  $$("[data-annuler]").forEach((b) => b.addEventListener("click", async () => {
    b.disabled = true;
    try { await api("POST", `/api/preparations/${b.dataset.annuler}/annuler`); await oublier(b.dataset.annuler); } catch (e) { toast(e.message); }
    route();
  }));
  $$("[data-oublier]").forEach((b) => b.addEventListener("click", async () => { b.disabled = true; await oublier(b.dataset.oublier); route(); }));
  if (actives.some((p) => p.etat !== "erreur") || d.chansons.some((c) => !c.vignette)) {
    plusTard(async () => { if ((location.hash || "#/") === "#/" && !$("#cherche").value) route(); }, 2500);
  }
}

// ================================================================ 2 · add a song
let derniereTache = null;
async function ecranAjout() {
  app.innerHTML = `<div class="cadre">
    ${entete(`<a class="pilule" href="#/">← Songs</a>`, `<span class="petit doux">Everything runs on this computer</span>`)}
    <div class="titre"><h1>Add a song.</h1><p>Paste a link or pick a file: we remove the voice and time every word.</p></div>
    <div class="colonnes">
      <section class="panneau" aria-label="The song">
        <div class="champ"><label for="lien">A link</label><input id="lien" class="saisie grande" placeholder="https://www.youtube.com/watch?v=…" autocomplete="off"></div>
        <div class="ou">or</div>
        <div class="depot" id="depot"><div><p style="font-weight:600">Drop a file here</p><p class="petit doux" id="fichier-nom">MP4, MOV, MP3, M4A, WAV…</p></div>
          <button class="pilule" type="button" id="choisir">Choose a file</button><input type="file" id="fichier" accept="audio/*,video/*" hidden></div>
        <div class="trois">
          <div class="champ"><label for="deb">Start</label><input id="deb" class="saisie num" placeholder="0:00"></div>
          <div class="champ"><label for="fin">End</label><input id="fin" class="saisie num" placeholder="end of song"></div>
          <div class="champ"><label for="lang">Language</label><select id="lang" class="saisie"><option value="">Detect</option>
            ${Object.entries(LANGUES).map(([k, v]) => `<option value="${k}">${v}</option>`).join("")}</select></div>
        </div>
        <p class="petit doux">Start and end are optional: keep the whole song or only the part you want to sing.</p>
        <p class="erreur" id="erreur" hidden></p>
        <div class="rang" style="justify-content:flex-end"><button class="noir grand" type="button" id="preparer">Prepare the song →</button></div>
      </section>
      <section class="panneau" aria-label="Preparing" id="suivi"></section>
    </div></div>`;
  let chemin = null;
  const prendre = async (f) => {
    $("#fichier-nom").textContent = `${f.name} · sending to the studio…`;
    chemin = null;
    try {
      const r = await api("POST", `/api/televerser?nom=${encodeURIComponent(f.name)}`, f, true);
      chemin = r.chemin; $("#fichier-nom").textContent = f.name; $("#lien").value = "";
    } catch (e) { $("#fichier-nom").textContent = e.message; }
  };
  $("#choisir").onclick = () => $("#fichier").click();
  $("#fichier").onchange = (e) => e.target.files[0] && prendre(e.target.files[0]);
  const depot = $("#depot");
  depot.ondragover = (e) => { e.preventDefault(); depot.classList.add("survol"); };
  depot.ondragleave = () => depot.classList.remove("survol");
  depot.ondrop = (e) => { e.preventDefault(); depot.classList.remove("survol"); if (e.dataTransfer.files[0]) prendre(e.dataTransfer.files[0]); };
  $("#preparer").onclick = async (e) => {
    const bouton = e.currentTarget;
    const source = $("#lien").value.trim() || chemin;
    const err = $("#erreur");
    err.hidden = true;
    if (!source) { err.textContent = "Paste a link or choose a file first."; err.hidden = false; return; }
    bouton.disabled = true;  // no double submit while the studio responds
    try {
      const t = await api("POST", "/api/preparer", { source, debut: $("#deb").value, fin: $("#fin").value, langue: $("#lang").value });
      derniereTache = t.id; $("#lien").value = ""; chemin = null; $("#fichier-nom").textContent = "MP4, MOV, MP3, M4A, WAV…";
      $("#deb").value = ""; $("#fin").value = "";
      suivre();
    } catch (x) { err.textContent = x.message; err.hidden = false; }
    finally { bouton.disabled = false; }
  };
  suivre();
}

async function suivre() {
  const g = generation;
  const zone = $("#suivi");
  if (!zone) return;
  const d = await api("GET", "/api/chansons");
  if (perime(g)) return;
  const p = d.preparations.filter((x) => !oubliees.has(x.id)).find((x) => x.id === derniereTache)
    || d.preparations.filter((x) => ["en_cours", "attente"].includes(x.etat)).at(-1);
  if (!p) {
    zone.innerHTML = `<h2 class="section">Preparing</h2><p class="doux">Nothing is being prepared. Add a song on the left: it shows up in your songs when it is ready.</p>`;
    return;
  }
  const fait = p.etat === "fini";
  zone.innerHTML = `<div class="rang" style="justify-content:space-between;align-items:baseline"><h2 class="section">${esc(p.titre)}</h2>
      <span class="petit doux num">${fait ? "Ready" : p.etat === "erreur" ? "Failed" : p.etat === "annule" ? "Cancelled" : restant(p).replace(" · ", "") || "starting…"}</span></div>
    <div class="barre haute"><div style="width:${p.pourcent}%"></div></div>
    <ol class="etapes">${ETAPES.map(([n, desc], i) => {
      const k = i + 1, cls = fait || k < p.etape ? "fait" : k === p.etape && p.etat === "en_cours" ? "actif" : "";
      return `<li class="${cls}"><span class="rond">${cls === "fait" ? "✓" : k}</span><div><p class="nom">${n}</p><p class="petit doux">${desc}</p></div></li>`;
    }).join("")}</ol>
    ${p.etat === "erreur" ? erreurTache(p, "Something went wrong while preparing this song.") : ""}
    ${fait && p.dossier ? `<div class="rang"><a class="noir" href="#/chanson/${encodeURIComponent(p.dossier)}/paroles">Check the lyrics →</a><a class="pilule" href="#/">Back to my songs</a></div>`
      : ["erreur", "annule"].includes(p.etat) ? `<div><button class="pilule" type="button" id="oublier">Dismiss</button></div>`
      : `<p class="petit doux">You can leave this screen: the song shows up in your list when it is ready. The very first time, the models download once (about 3 GB).</p>
         <div><button class="pilule" type="button" id="annuler">Cancel</button></div>`}`;
  const b = $("#annuler");
  if (b) b.onclick = async () => { b.disabled = true; try { await api("POST", `/api/preparations/${p.id}/annuler`); } catch (e) { toast(e.message); } suivre(); };
  const o = $("#oublier");
  if (o) o.onclick = async () => { o.disabled = true; await oublier(p.id); derniereTache = null; suivre(); };
  if (["en_cours", "attente"].includes(p.etat)) plusTard(suivre, 1500);
}

// ================================================================ 3 · lyrics
let boucleLecture = 0;
async function ecranParoles(d) {
  const g = generation;
  let c = await api("GET", `/api/chanson/${encodeURIComponent(d)}`);
  if (perime(g)) return;
  const fond = $("#son-fond"), voix = $("#son-voix");
  fond.src = `/chansons/${encodeURIComponent(d)}/media/fond.wav`;
  voix.src = `/chansons/${encodeURIComponent(d)}/media/voix.wav`;
  voix.volume = c.guide ?? 0.2;
  let edition = null; // line being added
  const partieA = (t) => [...c.parties].reverse().find((p) => p.debut <= t + 0.01) || c.parties[0];
  const style = (c.look?.mots && c.look.mots !== "auto") ? c.look.mots : "nus";

  function lignesHTML() {
    const out = [];
    const L = c.lignes;
    if (!L.length) out.push(`<li class="instru"><span class="t">0:00</span><span>♪ No voice found: this looks instrumental · ${Math.round(c.duree)} s. Add a line if someone does sing.</span></li>`);
    L.forEach((l, i) => {
      const avant = i ? L[i - 1].fin : 0;
      if (l.debut - avant >= (i ? 7 : 4)) out.push(`<li class="instru"><button class="t" data-aller="${avant}">${mmss(avant)}</button><span>♪ ${i ? "Instrumental" : "Intro"} · ${Math.round(l.debut - avant)} s · countdown shown</span></li>`);
      out.push(`<li data-ligne="${i}"><button class="t" data-aller="${l.debut}">${mmss(l.debut)}</button><span class="texte">${l.mots.map((m, j) =>
        `<span class="mot${m.p < 0.6 ? " doute" : ""}" data-mot="${i}:${j}" title="${m.p < 0.6 ? "The computer was unsure about this word. Click to fix it." : "Click to fix"}">${esc(m.w)}</span>`).join(" ")}</span>
        <button class="retirer" data-retirer="${i}" aria-label="Remove this line">Remove</button></li>`);
    });
    if (L.length && c.duree - L.at(-1).fin >= 4) out.push(`<li class="instru"><button class="t" data-aller="${L.at(-1).fin}">${mmss(L.at(-1).fin)}</button><span>♪ Outro · ${Math.round(c.duree - L.at(-1).fin)} s</span></li>`);
    return out.join("");
  }

  app.innerHTML = `<div class="cadre">${navChanson(d, "paroles", c, `<a class="noir moyen" href="#/chanson/${encodeURIComponent(d)}/look">Next: backgrounds →</a>`)}
    <div class="titre"><h1>Check the lyrics.</h1><p>Click a word to fix it; underlined words are the unsure ones.</p></div>
    <div class="colonnes">
      <div style="display:flex;flex-direction:column;gap:14px">
        <div class="apercu" id="apercu"><div class="ligne ${style}" id="ap-ligne"></div><div class="suivante" id="ap-suiv"></div>
          <div class="pause" id="ap-pause" hidden><span></span></div><span class="bandeau">${esc(c.titre)}</span></div>
        <div class="lecteur"><button class="rond-noir" id="jouer" aria-label="Play">▶</button><span class="num" id="temps">0:00 / ${mmss(c.duree)}</span>
          <div class="frise" id="frise"><div class="rail"></div><div class="lu" id="lu"></div>
            ${c.parties.map((p) => `<div class="part ${p.genre}" data-part="${p.id}" title="${esc(p.nom)}" style="left:${p.debut / c.duree * 100}%;width:calc(${(p.fin - p.debut) / c.duree * 100}% - 3px)"></div>`).join("")}</div></div>
        <div class="rang serre">
          <label class="pilule guide" style="cursor:default">Singer's voice (to help you) <input type="range" id="guide" min="0" max="100" value="${Math.round((c.guide ?? 0.2) * 100)}"> <span class="doux num" id="guide-v" style="font-weight:400">${Math.round((c.guide ?? 0.2) * 100)}%</span></label>
        </div>
        <p class="petit doux">Turn it up to learn the song. The video uses this level for this song.</p>
        <div class="trois" style="grid-template-columns:1fr 1fr">
          <div class="champ"><label for="titre-v">Title in the video</label><input id="titre-v" class="saisie" value="${esc(c.titre)}"></div>
          <div class="champ"><label for="artiste-v">Artist</label><input id="artiste-v" class="saisie" value="${esc(c.artiste)}" placeholder="Who sings it"></div></div>
      </div>
      <section class="panneau" aria-label="Lyrics" style="padding:12px 8px;gap:0">
        <div class="rang" style="justify-content:space-between;padding:12px 20px"><h2 class="moyen" id="compte">${c.lignes.length} line${c.lignes.length === 1 ? "" : "s"}</h2>
          <button class="pilule petite" type="button" id="ajouter-ligne">+ Add a line here</button></div>
        <ol class="lignes" id="lignes">${lignesHTML()}</ol>
      </section>
    </div>
    </div>`;

  // Never take "lignes" from the response: an edit made during the round trip would be overwritten by the old version.
  let attente = null;
  const sauver = () => { clearTimeout(attente); attente = setTimeout(async () => {
    try {
      const { lignes, ...reste } = await api("PUT", `/api/chanson/${encodeURIComponent(d)}`, { lignes: c.lignes });
      if (!perime(g)) c = { ...c, ...reste, lignes: c.lignes };
    } catch (e) { toast(`Not saved: ${e.message}`); }
  }, 400); };
  const nbLignes = () => `${c.lignes.length} line${c.lignes.length === 1 ? "" : "s"}`;
  const redessiner = () => { $("#lignes").innerHTML = lignesHTML(); $("#compte").textContent = nbLignes(); brancher(); ligneVue = -2; };  // the preview picks up the fixed word

  function brancher() {
    $$("#lignes [data-aller]").forEach((b) => b.onclick = () => { fond.currentTime = voix.currentTime = +b.dataset.aller; maj(); });
    $$("#lignes [data-retirer]").forEach((b) => b.onclick = () => { c.lignes.splice(+b.dataset.retirer, 1); redessiner(); sauver(); });
    $$("#lignes [data-mot]").forEach((s) => s.onclick = () => {
      if (s.querySelector("input")) return;
      const [i, j] = s.dataset.mot.split(":").map(Number);
      const m = c.lignes[i].mots[j];
      s.innerHTML = `<input value="${esc(m.w)}" aria-label="Fix this word">`;
      const inp = s.querySelector("input"); inp.focus(); inp.select();
      // Finish each edit once: Enter followed by the blur caused by the redraw used to save the word twice
      // (and Escape still saved via that blur).
      let fini = false;
      const finir = (garder) => {
        if (fini) return;
        fini = true;
        if (garder) {
          const parts = inp.value.trim().split(/\s+/).filter(Boolean);
          if (!parts.length) c.lignes[i].mots.splice(j, 1);
          else {
            const pas = (m.e - m.s) / parts.length;
            c.lignes[i].mots.splice(j, 1, ...parts.map((w, k) => ({ w, s: m.s + k * pas, e: m.s + (k + 1) * pas, p: 1 })));
          }
          if (!c.lignes[i].mots.length) c.lignes.splice(i, 1);
          sauver();
        }
        redessiner();
      };
      inp.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); finir(true); } if (e.key === "Escape") { e.preventDefault(); finir(false); } };
      inp.onclick = (e) => e.stopPropagation();
      inp.onblur = () => finir(true);
    });
  }
  brancher();

  $("#ajouter-ligne").onclick = () => {
    if (edition) return;
    const t = fond.currentTime || 0;
    const i = c.lignes.findIndex((l) => l.debut > t);
    const li = document.createElement("li");
    li.innerHTML = `<span class="t">${mmss(t)}</span><input class="saisie" placeholder="Words of the new line, then Enter" style="height:40px">`;
    const avant = i < 0 ? null : $(`#lignes [data-ligne="${i}"]`);
    $("#lignes").insertBefore(li, avant);
    edition = li;
    const inp = li.querySelector("input"); inp.focus();
    inp.onkeydown = (e) => {
      if (e.key === "Escape") { edition = null; li.remove(); }
      if (e.key !== "Enter") return;
      const mots = inp.value.trim().split(/\s+/).filter(Boolean);
      edition = null;
      if (!mots.length) { li.remove(); return; }
      const fin = Math.min(i < 0 ? c.duree : c.lignes[i].debut - 0.05, t + Math.max(1.5, mots.length * 0.35));
      const pas = (fin - t) / mots.length;
      c.lignes.splice(i < 0 ? c.lignes.length : i, 0, { id: "l" + Date.now(), debut: t, fin, mots: mots.map((w, k) => ({ w, s: t + k * pas, e: t + (k + 1) * pas, p: 1 })) });
      redessiner(); sauver();
    };
  };

  // the person's theme (theme/theme.json): its colours and display font in the preview, as in the video
  for (const [k, v] of Object.entries(c.theme?.couleurs || {})) $("#apercu").style.setProperty(`--${k}`, v);
  if (c.theme?.police) {
    new FontFace("Theme Display", `url("${c.theme.police}")`).load().then((f) => {
      document.fonts.add(f); $("#ap-ligne")?.style.setProperty("font-family", '"Theme Display", "Bowlby One", sans-serif');
    }).catch(() => {});
  }
  // title / artist renamed: the top bar picker updates right away
  const renommer = async (champ, val) => {
    try { await api("PUT", `/api/chanson/${encodeURIComponent(d)}`, { [champ]: val }); }
    catch (e) { toast(`Not saved: ${e.message}`); return; }
    if (perime(g)) return;
    c[champ] = val;
    if (NUIT?.par[d]) NUIT.par[d][champ] = val;
    $(".selecteur").outerHTML = selecteurChanson(d, "paroles", c);
    $("#apercu .bandeau").textContent = c.titre;
  };
  $("#titre-v").onchange = (e) => renommer("titre", e.target.value);
  $("#artiste-v").onchange = (e) => renommer("artiste", e.target.value);
  $("#guide").oninput = (e) => { voix.volume = e.target.value / 100; $("#guide-v").textContent = `${e.target.value}%`; };
  $("#guide").onchange = (e) => api("PUT", `/api/chanson/${encodeURIComponent(d)}`, { guide: e.target.value / 100 }).catch((x) => toast(`Not saved: ${x.message}`));
  $("#jouer").onclick = () => {
    if (fond.paused) { voix.currentTime = fond.currentTime; fond.play(); voix.play(); }
    else { fond.pause(); voix.pause(); }
  };
  fond.onplay = () => { $("#jouer").textContent = "❚❚"; $("#jouer").setAttribute("aria-label", "Pause"); };
  fond.onpause = () => { $("#jouer").textContent = "▶"; $("#jouer").setAttribute("aria-label", "Play"); };
  $("#frise").onclick = (e) => {
    const r = e.currentTarget.getBoundingClientRect();
    fond.currentTime = voix.currentTime = (e.clientX - r.left) / r.width * c.duree; maj();
  };

  let ligneVue = -2, partieVue = null;
  function maj() {
    const t = fond.currentTime || 0;
    // resync the voice only on real drift: resyncing every frame makes it stutter (Safari especially)
    if (!voix.paused && Math.abs(voix.currentTime - t) > 0.3) voix.currentTime = t;
    $("#temps").textContent = `${mmss(t)} / ${mmss(c.duree)}`;
    $("#lu").style.width = `${t / c.duree * 100}%`;
    const p = partieA(t);
    if (p && p.id !== partieVue) {
      partieVue = p.id;
      const img = c.vignettes["nu:" + p.id] || c.vignettes[p.id];
      if (img) $("#apercu").style.backgroundImage = `url("${img}")`;
      $$("#frise .part").forEach((x) => x.classList.toggle("ici", x.dataset.part === p.id));
    }
    // shown line: the last one started (or the next one if under 3 s away), as in the video
    let i = c.lignes.findIndex((l) => l.debut > t) - 1;
    if (i === -2) i = c.lignes.length - 1;
    const prochaine = c.lignes[i + 1];
    let montre = i;
    if (i < 0 || (c.lignes[i].fin + 1 < t && prochaine && prochaine.debut - t < 3)) montre = i + 1;
    else if (c.lignes[i].fin + 1 < t) montre = -1;
    const l = c.lignes[montre];
    $("#ap-pause").hidden = !!l;
    if (!l && prochaine) $("#ap-pause span").textContent = `♪ ${i < 0 ? "Intro" : "Instrumental"} · ${mmss(prochaine.debut - t)}`;
    if (!l && !prochaine) $("#ap-pause").hidden = true;
    if (montre !== ligneVue) {
      ligneVue = montre;
      $("#ap-ligne").innerHTML = l ? l.mots.map((m, j) => `<span data-j="${j}">${esc(m.w.replace(/[,.;:]$/, ""))}</span>`).join("") : "";
      const s = c.lignes[montre + 1];
      $("#ap-suiv").textContent = l && s && s.debut - l.fin < 6 ? s.mots.map((m) => m.w).join(" ") : "";
      $$("#lignes li").forEach((x) => x.classList.toggle("courante", +x.dataset.ligne === montre && x.dataset.ligne !== undefined));
    }
    if (l) {
      const courant = l.mots.reduce((k, m, j) => (m.s <= t ? j : k), -1);
      $$("#ap-ligne span").forEach((s, j) => {
        s.className = j === courant && t < l.fin + 0.15 ? "maintenant" : l.mots[j].s > t ? "avenir" : "";
      });
      $$(`#lignes [data-mot^="${montre}:"]`).forEach((s) => s.classList.toggle("chante", +s.dataset.mot.split(":")[1] === courant && !fond.paused));
    }
  }
  const boucle = () => { maj(); boucleLecture = requestAnimationFrame(boucle); };
  boucle();
  if (c.vignettes_en_cours) {
    const encore = async () => {
      const n = await api("GET", `/api/chanson/${encodeURIComponent(d)}`);
      if (perime(g)) return;
      c.vignettes = n.vignettes; partieVue = null;
      if (n.vignettes_en_cours) plusTard(encore, 2000);
    };
    plusTard(encore, 2000);
  }
}

// ================================================================ 4 · backgrounds
async function ecranLook(d) {
  const flux = location.hash.endsWith("?flux");
  const gen = generation;
  let [c, soiree, liste, { amis }] = await Promise.all([api("GET", `/api/chanson/${encodeURIComponent(d)}`), api("GET", "/api/soiree"),
    api("GET", "/api/chansons"), api("GET", "/api/amis")]);
  if (perime(gen)) return;
  let choisi = null, propos = null, filtre = null;
  const groupe = (p) => (p.genre === "refrain" ? "refrain" : p.id);
  const titres = Object.fromEntries(liste.chansons.map((x) => [x.dossier, x.titre]));

  function rendre() {
    if (perime(gen)) return;  // screen left during a request
    const look = c.look || {};
    const fonds = look.fonds || {};
    const nbFonds = look.unique ? 1 : new Set(c.parties.map(groupe)).size;
    const premier = {};
    const figures = c.parties.map((p) => {
      const g = groupe(p);
      const meme = premier[g] !== undefined && !look.unique ? premier[g] : null;
      if (premier[g] === undefined) premier[g] = p.debut;
      const f = look.unique ? fonds._unique : fonds[g];
      const info = meme !== null ? `same as ${mmss(meme)}` : (f?.epingle ? "pinned" : "");
      return `<button class="partie" type="button" data-groupe="${esc(g)}" data-partie="${p.id}" aria-pressed="${choisi === p.id}">
        <span class="img" style="background-image:url('${esc(c.vignettes[p.id] || "")}')"></span>
        <span class="leg"><b>${esc(p.nom)}</b><span class="doux num">${mmss(p.debut)}${info ? " · " + info : ""}</span></span></button>`;
    }).join("");
    const p = c.parties.find((x) => x.id === choisi);
    const g = p && (look.unique ? "_unique" : groupe(p));
    const epingle = g && fonds[g]?.epingle;
    const prochaine = flux && soiree.ordre.indexOf(d) >= 0 && soiree.ordre.indexOf(d) < soiree.ordre.length - 1
      ? soiree.ordre[soiree.ordre.indexOf(d) + 1] : null;
    app.innerHTML = `<div class="cadre">${navChanson(d, "look", c,
      `${prochaine ? `<a class="pilule" href="#/chanson/${encodeURIComponent(prochaine)}/look?flux">Next song's backgrounds</a>` : ""}<a class="noir moyen" href="#/amis">Next: friends (optional) →</a>`)}
      ${flux && soiree.ordre.length > 1 ? `<div class="rang serre"><span class="petit doux">Tonight's songs:</span>${soiree.ordre.map((x) =>
        `<a class="pilule petite" href="#/chanson/${encodeURIComponent(x)}/look?flux" ${x === d ? 'aria-current="page"' : ""}>${esc(titres[x] || x)}</a>`).join("")}</div>` : ""}
      <div class="rang" style="justify-content:space-between;align-items:flex-end">
        <div class="titre"><h1>Backgrounds, made for you.</h1>
          <p>A new background for every part of the song, made for you. Pin or swap any of them.</p></div>
        <label class="interrupteur pilule" style="height:52px">Automatic <input type="checkbox" id="auto" ${look.auto !== false ? "checked" : ""}></label>
      </div>
      <section class="panneau" aria-label="Backgrounds for each part of the song">
        <div class="rang" style="justify-content:space-between"><h2 class="moyen">${esc(c.titre)} · ${c.parties.length} part${c.parties.length === 1 ? "" : "s"} · ${nbFonds} background${nbFonds === 1 ? "" : "s"}</h2>
          <div class="rang serre"><button class="pilule petite" type="button" id="regenerer">Generate new ones</button>
            <button class="pilule petite" type="button" id="unique" aria-pressed="${!!look.unique}">One background for the whole song</button></div></div>
        <div class="parties">${figures}</div>
        ${c.vignettes_en_cours ? `<p class="petit doux">Drawing the backgrounds…</p>` : ""}
        <p class="petit doux">Each chorus gets the same background so it feels like a return; the background changes on the beat where a part starts. Click one to pin it or swap it.</p>
        ${p ? `<div class="rang serre"><span style="font-weight:600">${esc(p.nom)}:</span>
          <button class="pilule petite" type="button" id="epingler">${epingle ? "Unpin" : "Pin this one"}</button>
          <button class="pilule petite" type="button" id="changer">Swap it</button></div>` : ""}
      </section>
      <div class="colonnes">
        ${propos ? `<section class="panneau" aria-label="Swap a background">
          <div class="rang" style="justify-content:space-between;align-items:baseline"><h2 class="moyen">Swap “${esc(p?.nom || "")}” for…</h2>
            <button class="lien" type="button" id="encore">More</button></div>
          <div class="propositions">${propos === "attente" ? `<div class="attente">Generating fresh ones…</div>` : propos.map((x, i) =>
            `<button type="button" data-prop="${i}" aria-label="${esc(x.famille)} background" title="${esc(x.famille)}" style="background-image:url('${esc(x.image)}')"></button>`).join("")}</div>
          <div class="rang serre"><span class="petit doux">Only this family:</span>
            ${[null, ...c.filtres].map((f) => `<button class="pilule petite" type="button" data-filtre="${esc(f || "")}" aria-pressed="${filtre === f}">${esc(f || "All")}</button>`).join("")}</div>
        </section>` : ""}
        <div style="display:flex;flex-direction:column;gap:18px">
          <fieldset><legend>Words</legend><div class="choix">${Object.entries({ auto: "Automatic", etiquettes: "Cream labels", nus: "Bare words", blocs: "Dark blocks" }).map(([k, v]) =>
            `<button class="pilule petite" type="button" data-mots="${k}" aria-pressed="${(look.mots || "auto") === k}">${v}</button>`).join("")}</div>
            <p class="petit doux">Automatic picks the word style that reads best on each background.</p></fieldset>
          <fieldset><label class="interrupteur">Small objects <input type="checkbox" id="objets" ${look.objets !== false ? "checked" : ""}></label>
            <p class="petit doux">An illustrated object drops in when its word is sung (“fire” → flame, “heart” → heart), and shooting stars cross the sky behind the text.</p></fieldset>
          <div class="panneau" style="padding:18px 22px;flex-direction:row;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px">
            <div><p style="font-weight:600">People stickers</p><p class="petit doux">${amis.length ? `${amis.length} friend${amis.length === 1 ? "" : "s"} · they pop in on the songs` : "Optional: put your friends in the video"}</p></div>
            <a class="pilule petite" href="#/amis">Manage people</a></div>
        </div>
      </div>
      </div>`;
    brancher();
  }

  const action = async (corps) => { c = await api("POST", `/api/chanson/${encodeURIComponent(d)}/fonds`, corps); rendre(); attendre(); };
  async function charger() {
    propos = "attente"; rendre();
    try { propos = (await api("POST", `/api/chanson/${encodeURIComponent(d)}/propositions`, { filtre, n: 12, graine: Math.floor(Math.random() * 1e6) })).propositions; }
    catch (e) { propos = null; toast(e.message); }
    rendre();
  }
  function brancher() {
    $$("[data-partie]").forEach((b) => b.onclick = () => { choisi = choisi === b.dataset.partie ? null : b.dataset.partie; propos = null; rendre(); });
    $("#auto").onchange = (e) => action({ action: "auto", valeur: e.target.checked });
    $("#regenerer").onclick = () => action({ action: "regenerer" });
    $("#unique").onclick = () => action({ action: "unique", valeur: !c.look.unique });
    const p = c.parties.find((x) => x.id === choisi);
    const g = p && (c.look.unique ? "_unique" : groupe(p));
    if ($("#epingler")) $("#epingler").onclick = () => action({ action: "epingler", groupe: g, valeur: !c.look.fonds[g]?.epingle });
    if ($("#changer")) $("#changer").onclick = charger;
    if ($("#encore")) $("#encore").onclick = charger;
    $$("[data-filtre]").forEach((b) => b.onclick = () => { filtre = b.dataset.filtre || null; charger(); });
    $$("[data-prop]").forEach((b) => b.onclick = () => { const x = propos[+b.dataset.prop]; propos = null; action({ action: "remplacer", groupe: g, fond: x.fond }); });
    $$("[data-mots]").forEach((b) => b.onclick = async () => { c = await api("PUT", `/api/chanson/${encodeURIComponent(d)}`, { mots: b.dataset.mots }); rendre(); attendre(); });
    $("#objets").onchange = async (e) => { c = await api("PUT", `/api/chanson/${encodeURIComponent(d)}`, { objets: e.target.checked }); rendre(); };
  }
  function attendre() {
    if (!c.vignettes_en_cours) return;
    plusTard(async () => { c = await api("GET", `/api/chanson/${encodeURIComponent(d)}`); if (propos !== "attente") rendre(); attendre(); }, 1500);
  }
  rendre(); attendre();
}

// ================================================================ 5 · friends (optional)
async function ecranAmis() {
  const gen = generation;
  let [a, liste, soiree] = await Promise.all([api("GET", "/api/amis"), api("GET", "/api/chansons"), api("GET", "/api/soiree")]);
  if (perime(gen)) return;
  const titres = Object.fromEntries(liste.chansons.map((x) => [x.dossier, x.titre]));
  const nom = (i) => a.amis.find((x) => x.id === i)?.nom || "Someone";

  function rendre() {
    if (perime(gen)) return;
    const prets = a.amis.filter((x) => x.sticker);
    app.innerHTML = `<div class="cadre">
      ${entete(`${accueil}<span class="petit doux">Tonight's karaoke · for every song</span>`,
        actions([`<a class="pilule" href="#/mix">Skip this step</a>`], `<a class="noir moyen" href="#/mix">Next: the video →</a>`, "Next step"))}
      <div class="rang" style="justify-content:space-between;align-items:flex-end">
        <div class="titre"><span class="surtitre">Optional · just for fun</span><h1>Put your friends in the video.</h1>
          <p>Add friends' photos: each becomes a sticker that bounces on the beat. Or skip this step.</p></div></div>
      <div class="colonnes">
        <section class="panneau" aria-label="People">
          <div class="depot" id="depot"><div><p style="font-weight:600">Drop photos here</p><p class="petit doux">One face per photo works best. JPG, PNG, HEIC.</p></div>
            <div class="rang serre"><button class="pilule" type="button" id="camera">Take a photo</button><button class="pilule" type="button" id="choisir">Choose photos</button></div>
            <input type="file" id="fichiers" accept="image/*,.heic,.heif" multiple hidden></div>
          ${a.amis.length ? `<div class="amis">${a.amis.map((x) => `<article class="ami">
            ${x.sticker ? `<div class="photo"><img src="/${esc(x.sticker)}?v=1" alt="${esc(x.nom || "Friend")}'s sticker"></div>`
              : x.etat === "erreur" ? `<div class="photo decoupe"><span class="erreur petit" style="padding:0 12px;text-align:center">${esc(x.erreur || "No person found in this photo.")}</span></div>`
              : `<div class="photo decoupe"><div class="barre"><div style="width:60%"></div></div><span class="petit doux">Cutting out…</span></div>`}
            <label class="champ"><span class="etiquette-champ">Name</span><input class="saisie" data-nom="${x.id}" value="${esc(x.nom)}" placeholder="Their name"></label>
            <div class="bas"><span>${a.chante[x.id] ? `Sings ${a.chante[x.id]} song${a.chante[x.id] > 1 ? "s" : ""}` : "Pops in on choruses"}</span>
              <button class="lien" type="button" data-enlever="${x.id}" aria-label="Remove ${esc(x.nom || "this friend")}">Remove</button></div></article>`).join("")}</div>`
            : `<p class="doux">No friends yet. Their stickers will show here.</p>`}
        </section>
        <div style="display:flex;flex-direction:column;gap:18px">
          <fieldset><legend>When do they appear?</legend>
            ${[["auto", "Automatic", "The singer of the song in a corner the whole time; everyone pops in on the choruses; a sticker jumps in when its name is sung."],
              ["chanteur", "Only the singer", "Just the person who sings each song."], ["aucun", "No stickers", ""]].map(([k, t, desc]) =>
              `<label class="radio"><input type="radio" name="quand" value="${k}" ${a.quand === k ? "checked" : ""}><span><b>${t}</b>${desc ? `<br><span class="petit doux">${desc}</span>` : ""}</span></label>`).join("")}
          </fieldset>
          <section class="panneau" aria-label="Who sings what" style="gap:4px">
            <h2 class="moyen" style="margin-bottom:8px">Who sings what</h2>
            ${soiree.ordre.length ? soiree.ordre.map((d, i) => {
              const choix = (a.qui[d] || []);
              const val = choix.includes("tous") ? "tous" : choix[0] || "";
              const effectif = (a.effectif[d] || []).map(nom).join(" + ");
              return `<div class="qui"><span>${i + 1} ${esc(titres[d] || d)}</span><select data-qui="${esc(d)}" ${prets.length ? "" : "disabled"}>
                <option value="">${prets.length ? `Random${effectif && !val ? ` (${esc(effectif)})` : ""}` : "Add a friend first"}</option>
                ${prets.map((x) => `<option value="${x.id}" ${val === x.id ? "selected" : ""}>${esc(x.nom || "Friend")}</option>`).join("")}
                ${prets.length > 1 ? `<option value="tous" ${val === "tous" ? "selected" : ""}>Everyone</option>` : ""}</select></div>`;
            }).join("") : `<p class="doux">Tick “Play tonight” on the songs on the home screen first.</p>`}
            <p class="petit doux" style="margin-top:8px">Shared out at random if you skip this. The singer's name also goes next to the artist at the bottom of the video.</p>
          </section>
        </div>
      </div>
      <div class="pied"><span class="petit doux">${a.amis.length ? `${a.amis.length} friend${a.amis.length > 1 ? "s" : ""} added · you can come back and add more any time` : "Nobody added · that's fine"}</span></div></div>`;
    brancher();
  }
  async function envoyer(fichiers) {
    for (const f of fichiers) {
      try { await api("POST", `/api/amis?fichier=${encodeURIComponent(f.name || "photo.jpg")}`, f, true); }
      catch (e) { toast(e.message); }
    }
    a = await api("GET", "/api/amis"); rendre(); attendre();
  }
  function brancher() {
    $("#choisir").onclick = () => $("#fichiers").click();
    $("#fichiers").onchange = (e) => envoyer([...e.target.files]);
    const depot = $("#depot");
    depot.ondragover = (e) => { e.preventDefault(); depot.classList.add("survol"); };
    depot.ondragleave = () => depot.classList.remove("survol");
    depot.ondrop = (e) => { e.preventDefault(); depot.classList.remove("survol"); envoyer([...e.dataTransfer.files].filter((f) => /image|heic|heif/i.test(f.type + f.name))); };
    $("#camera").onclick = () => camera(envoyer);
    $$("[data-nom]").forEach((i) => i.onchange = async () => { a = await api("PUT", `/api/amis/${i.dataset.nom}`, { nom: i.value }); rendre(); });
    $$("[data-enlever]").forEach((b) => b.onclick = async () => { a = await api("DELETE", `/api/amis/${b.dataset.enlever}`); rendre(); });
    $$('input[name="quand"]').forEach((r) => r.onchange = () => api("PUT", "/api/soiree", { quand: r.value }));
    $$("[data-qui]").forEach((s) => s.onchange = async () => {
      const qui = { ...a.qui, [s.dataset.qui]: s.value ? [s.value] : [] };
      await api("PUT", "/api/soiree", { qui }); a = await api("GET", "/api/amis"); rendre();
    });
  }
  function attendre() {
    if (!a.amis.some((x) => x.etat === "decoupe")) return;
    plusTard(async () => { a = await api("GET", "/api/amis"); if (!document.activeElement?.dataset?.nom) rendre(); attendre(); }, 2000);
  }
  rendre(); attendre();
}

async function camera(envoyer) {
  let flux;
  try { flux = await navigator.mediaDevices.getUserMedia({ video: { width: 1280, height: 720 } }); }
  catch { toast("The camera is not available. Choose photos instead."); return; }
  const fond = document.createElement("div");
  fond.className = "camera";
  fond.innerHTML = `<div class="boite" role="dialog" aria-label="Take a photo"><video autoplay playsinline muted></video>
    <div class="rang" style="justify-content:flex-end"><button class="pilule" type="button" data-fermer>Cancel</button><button class="noir" type="button" data-photo>Take the photo</button></div></div>`;
  document.body.append(fond);
  const v = fond.querySelector("video"); v.srcObject = flux;
  // also closed when leaving the screen (arreterTout): the camera never stays on
  const fermer = () => { flux.getTracks().forEach((t) => t.stop()); fond.remove(); fermerCamera = null; };
  fermerCamera = fermer;
  fond.querySelector("[data-fermer]").onclick = fermer;
  fond.querySelector("[data-photo]").onclick = () => {
    const c = document.createElement("canvas"); c.width = v.videoWidth; c.height = v.videoHeight;
    const x = c.getContext("2d"); x.translate(c.width, 0); x.scale(-1, 1); x.drawImage(v, 0, 0);
    c.toBlob((b) => { fermer(); envoyer([new File([b], "camera.jpg", { type: "image/jpeg" })]); }, "image/jpeg", 0.92);
  };
}

// ================================================================ 6 · order, transitions, export
async function ecranMix() {
  const gen = generation;
  let [s, liste, ex] = await Promise.all([api("GET", "/api/soiree"), api("GET", "/api/chansons"), api("GET", "/api/export")]);
  if (perime(gen)) return;
  const parNom = Object.fromEntries(liste.chansons.map((x) => [x.dossier, x]));
  let choisie = 0, ouvert = false;  // "Customise" collapsed by default: order and Export are enough
  const cle = (i) => `${s.ordre[i]}>${s.ordre[i + 1]}`;
  const IMG = Object.keys(s.images);
  const trans = (i) => {
    const t = s.transitions[cle(i)] || {};
    return { image: t.image || IMG[i % IMG.length], son: t.son || "mixe", temps: t.temps || 8 };
  };
  const sonCourt = { mixe: "mixed on the beat", echo: "echo out", fondu: "short fade" };
  const LONGUEURS = { 4: "Short", 8: "Medium", 16: "Long" };
  // Singer's voice: one level per song; here it sets every song at once.
  // guide_commun: shared level, null = levels differ ("Mixed"); missing (older studio) = export.guide.
  const guideCommun = () => (s.guide_commun !== undefined ? s.guide_commun : (s.export?.guide ?? 0.2));

  function rendre() {
    if (perime(gen)) return;
    const o = s.ordre;
    const t = o.length > 1 ? trans(Math.min(choisie, o.length - 2)) : null;
    const a = parNom[o[choisie]], b = parNom[o[choisie + 1]];
    const tache = ex.tache;
    const enCours = tache && ["en_cours", "attente"].includes(tache.etat);
    const guide = guideCommun();
    // a single download button, in the top bar (video up to date → it's the black button)
    const principal = ex.a_jour && !enCours ? `<a class="noir moyen" href="${esc(ex.derniere)}" download>Download the video ↓</a>`
      : `<button class="noir moyen" type="button" id="exporter" ${o.length && !enCours ? "" : "disabled"}>${enCours ? "Exporting…" : "Export the video →"}</button>`;
    app.innerHTML = `<div class="cadre">
      ${entete(`${accueil}<span class="petit doux">Tonight's karaoke · ${o.length} song${o.length === 1 ? "" : "s"}</span>`,
        actions([o.length ? `<a class="pilule" href="#/chanson/${encodeURIComponent(o[0])}/look">Backgrounds</a>` : "",
          `<a class="pilule" href="#/amis">People</a>`,
          ex.derniere ? `<a class="pilule" href="${esc(ex.derniere)}" target="_blank" rel="noopener">Play it</a>` : "",
          ex.derniere && !(ex.a_jour && !enCours) ? `<a class="pilule" href="${esc(ex.derniere)}" download title="The last export, made before your latest changes">Download the last one ↓</a>` : ""],
        principal, "Export"))}
      <div class="titre"><h1>One video, smooth all the way.</h1><p>Drag the songs into order, then export.</p></div>
      ${o.length ? "" : `<div class="vide">No song in tonight's karaoke yet. Tick “Play tonight” on the home screen.</div>`}
      <div class="colonnes">
        <div style="display:flex;flex-direction:column;gap:14px;min-width:0">
          <section class="ordre" aria-label="Order">${o.map((d, i) => {
            const c = parNom[d] || { titre: d };
            return `<div class="morceau" draggable="true" data-i="${i}"><span class="mini" style="background-image:url('${esc(c.vignette || "")}')"></span>
              <span class="nom"><span class="poignee" aria-hidden="true">⠿</span> ${i + 1} ${esc(c.titre)}</span><span class="petit doux num">${mmss(c.duree)}</span></div>`;
          }).join("")}</section>
          ${o.length > 1 ? `<p class="doux">Transitions: automatic, on the beat</p>` : ""}
        </div>
        <section class="panneau" aria-label="Your video">
          <h2 class="moyen">Your video</h2>
          <p class="doux">Full HD video${s.duree ? " · " + duree(s.duree) : ""}</p>
          ${tache ? `<div class="champ"><div class="barre haute"><div style="width:${tache.pourcent}%"></div></div>
            ${tache.etat === "erreur" ? erreurTache(tache, "The export stopped.") : `<p class="petit doux num">${tache.etat === "fini" ? "Done." : tache.etat === "annule" ? "Cancelled." : `${tache.pourcent}%${restant(tache)}`}</p>`}</div>` : ""}
          ${tache?.etat === "fini" && tache.resultat?.video ? `<video controls src="/exports/${esc(tache.resultat.video.split(/[\\/]/).pop())}"></video>
            <p class="petit doux">Saved next to your songs: ${esc(tache.resultat.video)}</p>`
            : `<p class="petit doux">Made on this computer, about 1 min per song.</p>`}
        </section>
      </div>
      <details class="personnaliser" id="personnaliser" ${ouvert ? "open" : ""}><summary>Customise <span aria-hidden="true">›</span></summary>
        <div class="colonnes">
          ${t ? `<section class="panneau" aria-label="Transitions">
            <h2 class="moyen">Transitions</h2>
            <div class="choix">${o.slice(0, -1).map((x, i) => `<button class="trans" type="button" data-trans="${i}" aria-pressed="${choisie === i}">${i + 1} → ${i + 2} · ${esc(s.images[trans(i).image])}<span>${sonCourt[trans(i).son]}</span></button>`).join("")}</div>
            <p style="font-weight:600">${esc(a?.titre)} → ${esc(b?.titre)}</p>
            <fieldset><legend>Picture</legend><div class="volets">${IMG.map((k) => `<button type="button" data-image="${k}" aria-pressed="${t.image === k}"><span class="ic ${k}"></span>${esc(s.images[k])}</button>`).join("")}</div></fieldset>
            <fieldset><legend>Sound</legend><div class="choix">${Object.entries(s.sons).map(([k, v]) =>
              `<button class="pilule petite" type="button" data-son="${k}" aria-pressed="${t.son === k}">${esc(v)}${k === "mixe" ? " · recommended" : ""}</button>`).join("")}</div></fieldset>
            <div class="rang"><label class="rang serre" style="font-weight:600">Length <select class="saisie" id="temps" style="width:auto;height:40px">${[4, 8, 16].map((n) =>
              `<option value="${n}" ${t.temps === n ? "selected" : ""}>${LONGUEURS[n]}</option>`).join("")}</select></label>
              ${a && b && a.tempo && b.tempo && Math.abs(a.tempo - b.tempo) / a.tempo > 0.08 ? `<span class="petit doux">These two songs have quite different speeds: a short fade or the echo may sound better.</span>` : ""}</div>
            <div><button class="pilule" type="button" id="ecouter">Listen to this transition</button></div>
          </section>` : ""}
          <section class="panneau export" aria-label="Video options">
            <h2 class="moyen">Video options</h2>
            <label class="champ"><span class="etiquette-champ">Name on the opening screen (optional)</span><input class="saisie" id="nom" value="${esc(s.nom)}" placeholder="Lisa → “Lisa's karaoke”"></label>
            <label class="ligne-option">Opening screen with the name <input type="checkbox" id="titre" ${s.export.titre ? "checked" : ""} style="width:20px;height:20px;accent-color:#0A0A0A"></label>
            <label class="ligne-option">Countdown before the first words <input type="checkbox" id="decompte" ${s.export.decompte ? "checked" : ""} style="width:20px;height:20px;accent-color:#0A0A0A"></label>
            <label class="ligne-option guide-mix"><span>Singer's voice (to help you)<span class="petit doux" style="display:block;font-weight:400">Sets every song</span></span>
              <span class="rang serre" style="font-weight:400;flex-wrap:nowrap"><input type="range" id="guide" min="0" max="100" step="5" value="${Math.round((guide ?? 0.2) * 100)}" aria-label="Singer's voice level for every song">
              <span class="doux num" id="guide-v" style="min-width:3.5em;text-align:right">${guide === null ? "Mixed" : guide > 0 ? Math.round(guide * 100) + "%" : "Off"}</span></span></label>
          </section>
        </div>
      </details></div>`;
    brancher();
  }
  const sauver = async (corps) => {
    try {
      s = { ...s, ...(await api("PUT", "/api/soiree", corps)) };
      const [n, e] = await Promise.all([api("GET", "/api/soiree"), api("GET", "/api/export")]);
      s.duree = n.duree; if (n.guide_commun !== undefined) s.guide_commun = n.guide_commun; ex = e;
    } catch (e) { toast(`Not saved: ${e.message}`); }
    rendre();
  };
  const changer = (champ, val) => {
    const t = { ...trans(choisie), [champ]: val };
    sauver({ transitions: { ...s.transitions, [cle(choisie)]: t } });
  };
  function brancher() {
    $("#personnaliser").ontoggle = (e) => { ouvert = e.target.open; };
    $$("[data-trans]").forEach((b) => b.onclick = () => { choisie = +b.dataset.trans; rendre(); });
    $$("[data-image]").forEach((b) => b.onclick = () => changer("image", b.dataset.image));
    $$("[data-son]").forEach((b) => b.onclick = () => changer("son", b.dataset.son));
    if ($("#temps")) $("#temps").onchange = (e) => changer("temps", +e.target.value);
    if ($("#ecouter")) $("#ecouter").onclick = async (e) => {
      const bouton = e.currentTarget;
      bouton.textContent = "Mixing…"; bouton.disabled = true;
      try {
        const r = await api("POST", "/api/ecouter", { a: s.ordre[choisie], b: s.ordre[choisie + 1] });
        if (perime(gen)) return;
        const son = $("#son-ecoute"); son.src = r.audio; son.play(); bouton.textContent = "Listen again";
      } catch (err) { toast(err.message); bouton.textContent = "Listen to this transition"; }
      bouton.disabled = false;
    };
    $("#nom").onchange = (e) => sauver({ nom: e.target.value });
    $("#titre").onchange = (e) => sauver({ export: { ...s.export, titre: e.target.checked } });
    $("#decompte").onchange = (e) => sauver({ export: { ...s.export, decompte: e.target.checked } });
    $("#guide").oninput = (e) => { $("#guide-v").textContent = +e.target.value ? `${e.target.value}%` : "Off"; };
    $("#guide").onchange = (e) => { const x = e.target.value / 100; s.guide_commun = x; sauver({ guide: x }); };
    if ($("#exporter")) $("#exporter").onclick = async (e) => {
      e.currentTarget.disabled = true;
      try { ex.tache = await api("POST", "/api/export"); rendre(); suivreExport(); } catch (err) { toast(err.message); rendre(); }
    };
    let tire = null;
    $$(".morceau").forEach((m) => {
      m.ondragstart = () => { tire = +m.dataset.i; m.classList.add("glisse"); };
      m.ondragend = () => m.classList.remove("glisse");
      m.ondragover = (e) => { e.preventDefault(); m.classList.add("dessus"); };
      m.ondragleave = () => m.classList.remove("dessus");
      m.ondrop = (e) => {
        e.preventDefault();
        const vers = +m.dataset.i;
        if (tire === null || tire === vers) return;
        const o = [...s.ordre]; const [x] = o.splice(tire, 1); o.splice(vers, 0, x);
        choisie = 0; sauver({ ordre: o });
      };
    });
  }
  async function suivreExport() {
    const n = await api("GET", "/api/export");
    if (perime(gen)) return;
    ex = n; rendre();
    if (ex.tache && ["en_cours", "attente"].includes(ex.tache.etat)) plusTard(suivreExport, 1500);
  }
  rendre();
  if (ex.tache && ["en_cours", "attente"].includes(ex.tache.etat)) plusTard(suivreExport, 1500);
}

route();

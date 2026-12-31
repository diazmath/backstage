// DJ Mix Studio — screens: first launch, add music, add a person, home, new mix, the deck (+ sheets), check & export.
import * as A from "./audio.js";
import * as P from "./plan.js";

// ---------- tiny helpers
// null / false children are skipped (replaceChildren and append would print "null")
for (const nomF of ["replaceChildren", "append"]) { const f = Element.prototype[nomF]; Element.prototype[nomF] = function (...k) { return f.apply(this, k.flat(Infinity).filter(x => x != null && x !== false)); }; }
const $ = s => document.querySelector(s);
function h(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "style" && typeof v === "object") for (const [s, w] of Object.entries(v)) { if (s.startsWith("--")) e.style.setProperty(s, w); else e.style[s] = w; }
    else if (k.startsWith("on")) e[k.toLowerCase()] = v;
    else if (k === "className" || k === "textContent" || k === "value" || k === "checked" || k === "disabled" || k === "innerHTML") e[k] = v;
    else e.setAttribute(k, v === true ? "" : v);
  }
  for (const k of kids.flat(Infinity)) if (k != null && k !== false) e.append(k.nodeType ? k : String(k));
  return e;
}
const ICONES = {
  play: '<path d="M8 5v14l11-7z" class="p"/>', pause: '<rect x="6" y="5" width="4" height="14" rx="1" class="p"/><rect x="14" y="5" width="4" height="14" rx="1" class="p"/>',
  prec: '<path d="M18 6l-8 6 8 6V6z"/><path d="M6 6v12"/>', suiv: '<path d="M6 6l8 6-8 6V6z"/><path d="M18 6v12"/>',
  croix: '<path d="M6 6l12 12M18 6L6 18"/>', poignee: '<circle cx="9" cy="6" r="1.6" class="p"/><circle cx="15" cy="6" r="1.6" class="p"/><circle cx="9" cy="12" r="1.6" class="p"/><circle cx="15" cy="12" r="1.6" class="p"/><circle cx="9" cy="18" r="1.6" class="p"/><circle cx="15" cy="18" r="1.6" class="p"/>',
  cadenas: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>', envoi: '<path d="M12 16V4"/><path d="M7 9l5-5 5 5"/><path d="M4 20h16"/>',
  copie: '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h9"/>',
  retour: '<path d="M19 12H5"/><path d="M11 6l-6 6 6 6"/>',
  boucle: '<path d="M17 2l4 4-4 4"/><path d="M3 11v-1a4 4 0 0 1 4-4h14"/><path d="M7 22l-4-4 4-4"/><path d="M21 13v1a4 4 0 0 1-4 4H3"/>',
};
function ico(nom, taille = 18) {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("width", taille); s.setAttribute("height", taille); s.setAttribute("aria-hidden", "true");
  s.setAttribute("class", "ico"); s.innerHTML = ICONES[nom].replace(/class="p"/g, 'fill="currentColor" stroke="none"'); return s;
}
const mmss = t => `${Math.floor(Math.max(0, t) / 60)}:${String(Math.floor(Math.max(0, t) % 60)).padStart(2, "0")}`;
const horloge = t => `${Math.floor(Math.max(0, t) / 60)}:${(Math.max(0, t) % 60).toFixed(2).padStart(5, "0")}`;
const dureeTxt = t => `${Math.floor(t / 60)} min ${String(Math.round(t % 60)).padStart(2, "0")}`;
const norm = s => (s || "").toLowerCase().normalize("NFD").replace(/\p{M}/gu, "");
let minuteToast = null;
function toast(t) { document.querySelector(".toast")?.remove(); const e = h("div", { className: "toast", role: "status" }, t); document.body.append(e); clearTimeout(minuteToast); minuteToast = setTimeout(() => e.remove(), 4000); }
async function api(chemin, opts = {}) {
  const r = await fetch(chemin, { ...opts, headers: opts.body && !(opts.body instanceof Blob) && typeof opts.body === "string" ? { "Content-Type": "application/json" } : undefined });
  const t = await r.text(); let j = null; try { j = t ? JSON.parse(t) : null; } catch { j = t; }
  if (!r.ok) throw new Error(j?.erreur || `The studio server answered ${r.status}`);
  return j;
}
const post = (chemin, corps) => api(chemin, { method: "POST", body: corps instanceof Blob ? corps : JSON.stringify(corps ?? {}) });
const lien = (href, texte, cls = "btn") => h("a", { href, className: cls }, texte);
// a link that goes back: arrow icon before the label
const retour = (href, texte = "Back") => h("a", { href, className: "btn retour" }, ico("retour", 18), texte);
// the studio's top bar, the same on every page but the deck (which keeps its own header); the current page is marked
const NAV = [["#/bienvenue", "First steps", "btn plat"], ["#/bibliotheque", "Library", "btn"], ["#/musique", "Add music", "btn"], ["#/personne", "Add a person", "btn"], ["#/nouveau", "New mix", "btn noir"]];
const barreNav = (actif = "#/") => h("header", { className: "entete barre-nav" }, h("a", { className: "marque", href: "#/", "aria-current": actif === "#/" ? "page" : null }, "DJ Mix Studio"),
  h("nav", { className: "groupe", "aria-label": "Studio" }, NAV.map(([href, texte, cls]) => h("a", { href, className: href === actif ? "btn courant" : cls, "aria-current": href === actif ? "page" : null }, texte))));
// fingerprint of what is heard (clips + lanes): the render stores it, so the deck and the home page know when the sound is out of date
function empreinteSon(projet) {
  const t = JSON.stringify({ clips: projet.clips, pistes: projet.pistes }); let x = 0x811c9dc5;
  for (let i = 0; i < t.length; i++) { x ^= t.charCodeAt(i); x = Math.imul(x, 0x01000193); }
  return (x >>> 0).toString(16) + "-" + t.length.toString(16);
}
const memo = { get: k => { try { return JSON.parse(localStorage.getItem(k)); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} } };

// ---------- shared data
let biblio = [], personnes = [];
async function chargeBiblio() {
  try { biblio = (await api("/api/bibliotheque")).filter(b => b.categorie === "musiques" && P.estMorceau(b.src)).map(b => ({ ...b, nom: P.nomMorceau(b.src) })); } catch { biblio = []; }
  return biblio;
}
async function chargePersonnes() { try { personnes = await api("/api/personnes"); } catch { personnes = []; } return personnes; }
const couleurDe = (src, liste) => P.COULEURS[Math.max(0, liste.findIndex(m => m.src === src)) % P.COULEURS.length];

// ---------- router
let nettoyage = [];
function quitte() { nettoyage.forEach(f => f()); nettoyage = []; A.arrete(); A.arreteApercu(); }
async function route() {
  quitte();
  const [chemin, q] = location.hash.replace(/^#\/?/, "").split("?"), [vue, ...reste] = chemin.split("/"), params = new URLSearchParams(q || "");
  const app = $("#app"); app.replaceChildren(); window.scrollTo(0, 0);
  const nom = decodeURIComponent(reste.join("/"));
  try {
    if (vue === "bienvenue") await vueBienvenue(app);
    else if (vue === "musique") await vueMusique(app);
    else if (vue === "personne") await vuePersonne(app);
    else if (vue === "nouveau") await vueNouveau(app, params);
    else if (vue === "deck" && nom) await vueDeck(app, nom);
    else if (vue === "export" && nom) await vueExport(app, nom);
    else if (vue === "bibliotheque") await vueBibliotheque(app, params);
    else await vueAccueil(app);
  } catch (e) { app.append(h("div", { className: "page" }, h("h1", {}, "Something went wrong."), h("p", { className: "chapo" }, e.message), retour("#/", "Your mixes"))); console.error(e); }
}
addEventListener("hashchange", route);

// =====================================================================  A · first launch
async function vueBienvenue(app) {
  await Promise.all([chargeBiblio(), chargePersonnes()]);
  memo.set("dj.bienvenue", true);
  const musique = biblio.length >= 3, voix = personnes.length > 0;
  const etape = (n, titre, texte, href, bouton, fait, actif) => h("article", { className: "carte" + (actif ? " forte" : "") },
    h("div", { className: "entete" }, h("span", { className: "etiquette" + (fait || actif ? " noire" : "") }, fait ? "Done" : String(n)), h("span", { className: "doux petit" }, fait ? "done" : actif ? "to do now" : "next")),
    h("h2", { className: "grand" }, titre), h("p", { className: "doux" }, texte),
    href ? lien(href, bouton, "btn grand" + (actif ? " noir" : "")) : h("span", { className: "btn grand", "aria-disabled": "true" }, bouton));
  app.append(h("div", { className: "page" },
    barreNav("#/bienvenue"),
    h("div", { className: "titre-bloc" }, h("h1", { className: "geant" }, "A party mix where your friends talk on the drops."),
      h("p", { className: "chapo" }, "Bring your songs and a video of someone talking. The studio finds the drops, cuts their best phrases and builds a mix you can change by hand.")),
    h("section", { className: "trois", "aria-label": "Three steps" },
      etape(1, "Add your music", "YouTube or SoundCloud links, or audio files. At least 3 songs for a mix. Tempo and drops are found for you.", "#/musique", "Add music", musique, !musique),
      etape(2, "Add a voice", "A video where your friend talks: an interview, a vlog, a voice note. You keep the phrases you like.", "#/personne", "Add a person", voix, musique && !voix),
      etape(3, "Build the mix", "Phrases go before the drops and in the gaps, transitions loop in on the beat. Then you change what you want.", musique && voix ? "#/nouveau" : null, musique && voix ? "Build a mix" : "Needs steps 1 and 2", false, musique && voix)),
    h("section", { className: "entete", style: { borderTop: "1px solid var(--filet)", paddingTop: "24px" } },
      h("div", {}, h("h3", {}, "Already have mixes?"), h("p", { className: "doux" }, "Your mixes are on the home page.")), lien("#/", "Your mixes"))));
}

// =====================================================================  1 · home
async function vueAccueil(app) {
  let mixes;
  try { mixes = await api("/api/mixes"); }
  catch { mixes = (await api("/api/projets")).map(nom => ({ nom })); }
  if (!mixes.length && !memo.get("dj.bienvenue")) { location.hash = "#/bienvenue"; return; }
  const aRendre = memo.get("dj.aRendre"); memo.set("dj.aRendre", null);
  if (aRendre && mixes.find(m => m.nom === aRendre)?.perime) setTimeout(() => toast(h("span", {}, `${aRendre} has changes that aren't rendered yet · `, h("a", { href: `#/export/${encodeURIComponent(aRendre)}`, style: { color: "inherit", fontWeight: 600 } }, "Render"))), 300);
  const sansMain = new Set(mixes.filter(m => / \(hand\)$/.test(m.nom)).map(m => m.nom.replace(/ \(hand\)$/, "")));
  let audio = null, enCours = null; // enCours: { nom, bouton, onde } of the card that plays
  nettoyage.push(() => audio?.pause());
  const finLecture = () => { if (!enCours) return; enCours.bouton.classList.remove("vif"); enCours.bouton.textContent = enCours.bouton.dataset.label || "Listen"; enCours.onde.progres(null); };
  const joue = (m, bouton, onde, fraction = null) => {
    if (audio && enCours?.nom === m.nom) { // same card: toggle, or seek when the strip was clicked
      if (fraction != null) { if (audio.duration) audio.currentTime = fraction * audio.duration; if (audio.paused) audio.play(); return; }
      if (!audio.paused) { audio.pause(); finLecture(); enCours = null; audio = null; return; }
    }
    audio?.pause(); finLecture();
    audio = new Audio(A.url(m.rendu.m4a || m.rendu.wav)); enCours = { nom: m.nom, bouton, onde }; const moi = audio;
    if (fraction != null) audio.addEventListener("loadedmetadata", () => { moi.currentTime = fraction * moi.duration; }, { once: true });
    audio.play(); bouton.classList.add("vif");
    const maj = () => { if (audio !== moi) return; if (!moi.paused || moi.currentTime === 0) { bouton.textContent = "Playing · " + mmss(moi.currentTime); onde.progres(moi.duration ? moi.currentTime / moi.duration : 0); } requestAnimationFrame(maj); };
    maj();
    audio.onended = () => { finLecture(); enCours = null; audio = null; };
  };
  const carte = m => {
    const ecouter = m.perime ? "Listen (before changes)" : "Listen";
    const bouton = h("button", { className: "btn", type: "button", disabled: !m.rendu, "data-label": ecouter }, m.rendu ? ecouter : "No render yet");
    const onde = ondeCarte(m, m.rendu ? f => joue(m, bouton, onde, f) : null);
    nettoyage.push(onde.detruit);
    bouton.onclick = () => joue(m, bouton, onde);
    const meta = [m.personne, m.langue, m.duree && mmss(m.duree), m.drops != null && `${m.drops} drop${m.drops === 1 ? "" : "s"}`].filter(Boolean).join(" · ");
    return h("article", { className: "carte" },
      h("div", { className: "entete-carte" }, h("div", { className: "titre-carte" }, h("h2", {}, m.nom), h("span", { className: "doux" }, meta)),
        h("span", { className: "pastilles-carte" }, m.final ? h("span", { className: "etiquette noire" }, ico("cadenas", 13), "final") : h("span", { className: "etiquette" }, "draft"),
          m.perime ? h("span", { className: "etiquette perime", title: "Changed since the last render" }, "Out of date") : null)),
      (m.perime && onde.el.classList.add("ancienne"), onde.el),
      h("div", { className: "pilules" },
        m.final ? h("button", { className: "btn", type: "button", onclick: () => nouvelleVersion(m.nom) }, "New version from this one") : lien(`#/deck/${encodeURIComponent(m.nom)}`, "Open the deck", "btn noir"),
        bouton,
        m.perime ? lien(`#/export/${encodeURIComponent(m.nom)}`, m.changements ? `Render again · ${m.changements} change${m.changements > 1 ? "s" : ""}` : "Render again", "btn a-refaire") : null,
        m.final ? null : boutonSupprimer(m)),
      h("span", { className: "doux petit" }, m.final ? "Locked · read-only" : [m.rendu?.date && `Rendered ${new Date(m.rendu.date).toLocaleString()}`, m.editeAMain && "edited by hand"].filter(Boolean).join(" · ") || "Never rendered"),
      sansMain.has(m.nom) ? h("span", { className: "doux petit" }, `Rebuilt by Claude; your hand version is saved as "${m.nom} (hand)".`) : null,
      m.original ? h("span", { className: "doux petit" }, `From the script mix “${m.original}”, which stays as it is.`) : null);
  };
  // two clicks: "Delete" then "Delete for good?" (back to "Delete" after 4 s); the files go to the studio's trash folder
  const boutonSupprimer = m => {
    let arme = 0;
    const b = h("button", { className: "btn plat supprimer", type: "button", onclick: async () => {
      if (!arme) { b.textContent = "Delete for good?"; b.classList.add("arme"); arme = setTimeout(() => { arme = 0; b.textContent = "Delete"; b.classList.remove("arme"); }, 4000); return; }
      clearTimeout(arme); b.disabled = true;
      try {
        const r = await post("/api/supprimer/" + encodeURIComponent(m.nom));
        if (enCours?.nom === m.nom) { audio?.pause(); audio = null; enCours = null; }
        await route(); toast(`${m.nom} deleted · kept in ${r.corbeille}`);
      } catch (e) { b.disabled = false; toast(e.message); }
    } }, "Delete");
    return b;
  };
  app.append(h("div", { className: "page" },
    barreNav("#/"),
    h("div", { className: "titre-bloc" }, h("h1", {}, "Your mixes."), h("p", { className: "chapo" }, "One mix per person and language. Finals are locked: start a new version from them.")),
    h("section", { className: "grille-cartes", "aria-label": "Mixes" }, mixes.filter(m => !/ \(hand\)$/.test(m.nom) && !m.editable).map(carte),
      h("article", { className: "carte vide" }, h("h2", {}, "Someone new?"),
        h("p", { className: "doux" }, "Paste a video of them talking. Their voice is isolated, written out word by word and cut into clean phrases."),
        lien("#/personne", "Start with someone new"))),
    ));
}
// Sound profile of a mix card: mirrored bars from the last WAV render (server peaks), drops on top, voice phrases as dots
// along the bottom. Without a render: the plan (songs as a dashed baseline) with the same drops and dots.
const ONDE_H = 64, ONDE_HAUT = 11, ONDE_BAS = 9; // strip height, drop-marker band, phrase-dot band
const SVG = (tag, attrs = {}) => { const e = document.createElementNS("http://www.w3.org/2000/svg", tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); return e; };
const filePics = { actifs: 0, attente: [] }; // at most 3 waveform requests at once (the first ones are computed)
function chargePics(nom) {
  return new Promise((ok, ko) => {
    const lance = () => { filePics.actifs++; api("/api/onde/" + encodeURIComponent(nom)).then(ok, ko).finally(() => { filePics.actifs--; filePics.attente.shift()?.(); }); };
    filePics.actifs < 3 ? lance() : filePics.attente.push(lance);
  });
}
let idOnde = 0;
function ondeCarte(m, seek) {
  const el = h("div", { className: "onde-carte" + (m.rendu ? "" : " plan"), style: { height: ONDE_H + "px" } });
  const svg = SVG("svg", { "aria-hidden": "true" }); el.append(svg);
  if (seek) Object.assign(el, { tabIndex: 0, role: "slider", ariaLabel: `Play ${m.nom} from a point`, ariaValueMin: 0, ariaValueMax: 100, ariaValueNow: 0 });
  let pics = null, largeur = 0, fraction = null, pret = !m.rendu?.wav; const clipId = "onde-joue-" + (++idOnde);
  const duree = () => pics?.duree || m.duree || 1;
  const dessine = () => {
    const W = el.clientWidth; if (!W || !pret) return; largeur = W;
    svg.setAttribute("viewBox", `0 0 ${W} ${ONDE_H}`); svg.setAttribute("width", W); svg.setAttribute("height", ONDE_H);
    const x = t => Math.min(W - 1, Math.max(1, t / duree() * W)), y0 = ONDE_HAUT, y1 = ONDE_H - ONDE_BAS, mi = (y0 + y1) / 2, demi = (y1 - y0) / 2;
    const fond = SVG("g", { class: "barres" }), joue = SVG("g", { class: "barres joue", "clip-path": `url(#${clipId})` });
    if (pics) {
      const n = Math.max(120, Math.min(180, Math.round(W / 3))), pas = W / n, bw = Math.max(1.5, pas * .56);
      const r = pics.rms.map((v, i, t) => ((t[i - 1] ?? v) + 2 * v + (t[i + 1] ?? v)) / 4); // light smoothing: an envelope, not noise
      const forts = (m.tempsDrops || []).map(t => [t, t + 16]); // the 16 s after each drop lean darker
      const moy = Array.from({ length: n }, (_, i) => { // mean over a fractional range: no 2-vs-3 bucket aliasing
        const a = i / n * r.length, b = (i + 1) / n * r.length; let sm = 0;
        for (let k = Math.floor(a); k < Math.ceil(b); k++) sm += r[k] * (Math.min(b, k + 1) - Math.max(a, k));
        return sm / (b - a);
      }), haut = Math.max(...moy) || 1;
      for (let i = 0; i < n; i++) {
        const v = moy[i] / haut, hh = Math.max(1, Math.pow(v, 1.6) * demi), t = (i + .5) / n * duree();
        const attrs = { x: (i * pas + (pas - bw) / 2).toFixed(2), y: (mi - hh).toFixed(2), width: bw.toFixed(2), height: (2 * hh).toFixed(2), rx: (bw / 2).toFixed(2) };
        const fort = forts.some(([d, f]) => t >= d && t < f);
        fond.append(SVG("rect", { ...attrs, class: fort ? "fort" : "" })); joue.append(SVG("rect", attrs));
      }
    } else { // plan: each song a dashed segment on the centre line, with a small gap between songs
      for (const [a, b] of m.morceaux?.length ? m.morceaux : [[0, duree()]]) {
        const xa = x(a) + 2, xb = x(b) - 2; if (xb - xa < 2) continue;
        const l = { x1: xa, x2: xb, y1: mi, y2: mi }; fond.append(SVG("line", l)); joue.append(SVG("line", l));
      }
    }
    const reperes = SVG("g", { class: "reperes" });
    for (const t of m.tempsDrops || []) { const xx = x(t); reperes.append(SVG("path", { d: `M${xx - 3.5} 1.5h7l-3.5 5z`, class: "drop" }), SVG("line", { x1: xx, x2: xx, y1: 8, y2: y1, class: "fil" })); }
    let dernier = -9; for (const t of m.phrases || []) { const xx = x(t); if (xx - dernier < 3.2) continue; dernier = xx; reperes.append(SVG("circle", { cx: xx, cy: ONDE_H - 3, r: 1.3, class: "phrase" })); }
    const clip = SVG("clipPath", { id: clipId }), rect = SVG("rect", { x: 0, y: 0, height: ONDE_H, width: 0 }); clip.append(rect);
    const tete = SVG("line", { class: "tete", y1: 2, y2: ONDE_H - 2, x1: 0, x2: 0 });
    svg.replaceChildren(SVG("defs"), fond, joue, reperes, tete); svg.firstChild.append(clip);
    el.classList.add("pret"); progres(fraction);
  };
  const progres = f => {
    fraction = f; el.classList.toggle("lecture", f != null);
    const rect = svg.querySelector("clipPath rect"), tete = svg.querySelector(".tete"); if (!rect) return;
    const xx = (f || 0) * largeur; rect.setAttribute("width", xx); tete.setAttribute("x1", xx); tete.setAttribute("x2", xx);
    if (seek) el.ariaValueNow = Math.round((f || 0) * 100);
  };
  if (m.rendu?.wav) chargePics(m.nom).then(p => { pics = p; }).catch(() => {}).finally(() => { pret = true; if (!pics) el.classList.add("plan"); dessine(); });
  if (seek) {
    el.onclick = e => { const b = el.getBoundingClientRect(); seek(Math.min(.999, Math.max(0, (e.clientX - b.left) / b.width))); };
    el.onkeydown = e => { const d = { ArrowRight: 10, ArrowLeft: -10 }[e.key]; if (!d) return; e.preventDefault(); seek(Math.min(.999, Math.max(0, (fraction || 0) + d / duree()))); };
  }
  let attente = 0; const ro = new ResizeObserver(() => { if (el.clientWidth === largeur) return; cancelAnimationFrame(attente); attente = requestAnimationFrame(dessine); });
  ro.observe(el);
  return { el, progres, detruit: () => ro.disconnect() };
}
// a mix written by Claude's script always opens in its editable version: the one already made, or a new one read from its clips
// (the original stays as it is, so the script can keep regenerating it)
async function versionEditableDe(nom, projet) {
  const noms = await api("/api/projets");
  let n = `${nom} editable`, i = 2; while (noms.includes(n)) n = `${nom} editable ${i++}`;
  const p = P.infere(projet, biblio), pers = personnes.find(x => projet.clips.some(c => c.src.includes(x.dossier)));
  p.personne = pers ? { nom: pers.nom, dossier: pers.dossier } : null; p.langue = / EN/.test(nom) ? "EN" : "FR";
  const nv = await P.compile(p, { nom: n, pistes: projet.pistes }, demandePont); nv.editeAMain = true;
  await post("/api/projet/" + encodeURIComponent(n), nv);
  await post("/api/editables", { original: nom, editable: n });
  return n;
}
async function nouvelleVersion(nom) {
  const projet = await api("/api/projet/" + encodeURIComponent(nom));
  const noms = (await api("/api/projets"));
  const base = nom.replace(/ version finale v\d+$/, "");
  let i = 2; while (noms.includes(`${base} v${i}`)) i++;
  projet.nom = `${base} v${i}`; projet.editeAMain = false;
  await post("/api/projet/" + encodeURIComponent(projet.nom), projet);
  location.hash = `#/deck/${encodeURIComponent(projet.nom)}`;
}

// =====================================================================  jobs (preparing music or a voice)
function suitJob(id, rappel) {
  let fini = false;
  const tour = async () => {
    if (fini) return;
    try { const j = await api("/api/jobs/" + id); rappel(j); if (j.fini || j.erreur) { fini = true; return; } } catch (e) { rappel({ id, erreur: e.message, etapes: [] }); fini = true; return; }
    setTimeout(tour, 1000);
  };
  tour(); nettoyage.push(() => { fini = true; });
}
function etapesJob(j) {
  return h("div", { style: { display: "flex", flexDirection: "column", gap: "8px" } },
    h("div", { className: "progres" }, h("i", { style: { width: Math.round((j.progres || 0) * 100) + "%" } })),
    h("ol", { className: "etapes" }, (j.etapes || []).map(e => h("li", { className: e.etat }, e.nom + (e.etat === "running" && e.detail ? " · " + e.detail : "")))),
    j.erreur ? h("div", { className: "bandeau" }, h("span", { className: "alerte" }), h("span", {}, j.erreur), h("span")) : null);
}
function ondeFichier(src, drops = [], hauteur = 56) {
  const box = h("div", { className: "forme-onde", style: { height: hauteur + "px" } }), cv = h("canvas"); box.append(cv);
  A.tampon(src).then(buf => {
    const pk = A.cretes.get(src), w = box.clientWidth || 600, dpr = devicePixelRatio || 1;
    cv.width = w * dpr; cv.height = hauteur * dpr; const g = cv.getContext("2d"); g.scale(dpr, dpr); g.fillStyle = "rgba(10,10,10,.62)";
    let max = 0; for (const v of pk) max = Math.max(max, v);
    for (let x = 0; x < w; x += 3) { const i0 = Math.floor(x / w * pk.length), i1 = Math.floor((x + 3) / w * pk.length); let m = 0; for (let i = i0; i < i1; i++) m = Math.max(m, pk[i]); const hh = Math.max(1, m / (max || 1) * (hauteur / 2 - 6)); g.fillRect(x, hauteur / 2 - hh, 2, 2 * hh); }
    drops.forEach((d, k) => box.append(h("span", { className: "drapeau", style: { left: (d / buf.duration * 100) + "%", top: "4px", bottom: "auto" } }, "DROP " + (k + 1))));
  }).catch(() => box.append(h("span", { className: "doux petit", style: { padding: "8px" } }, "Waveform not available")));
  return box;
}

// =====================================================================  B · add music
async function vueMusique(app) {
  await chargeBiblio();
  const jobs = new Map(); // id -> job
  const zoneJobs = h("div", { style: { display: "flex", flexDirection: "column" } }), zoneBiblio = h("ul", { className: "liste" });
  const majBiblio = () => zoneBiblio.replaceChildren(...biblio.map((b, i) => h("li", { style: { display: "flex", justifyContent: "space-between", gap: "8px" } },
    h("span", { style: { display: "flex", alignItems: "center", gap: "8px", fontWeight: 600, minWidth: 0 } }, h("span", { className: "pastille", style: { "--c": P.COULEURS[i % P.COULEURS.length] } }), b.nom),
    h("span", { className: "doux num", style: { whiteSpace: "nowrap" } }, b.bpm ? `${Math.round(b.bpm)} · ${(b.drops || []).length} drop${(b.drops || []).length === 1 ? "" : "s"}` : "not analysed"))));
  const titreJobs = h("h2", {}, "Preparing");
  const majJobs = () => {
    titreJobs.textContent = jobs.size ? `Preparing · ${jobs.size} song${jobs.size > 1 ? "s" : ""}` : "Preparing";
    zoneJobs.replaceChildren(...[...jobs.values()].map(j => {
      const r = j.resultat || {};
      const kids = [h("div", { className: "entete" }, h("b", {}, j.titre || r.nom || "Song"), h("span", { className: "doux petit" }, j.erreur ? "Stopped" : j.fini ? "Ready" : (j.etapes || []).find(e => e.etat === "running")?.nom || "Waiting"))];
      if (j.fini && r.src) {
        kids.push(ondeFichier(r.src, r.drops || []));
        const chips = [r.bpm && `${Math.round(r.bpm)} BPM`, r.tonalite, r.chante && `sung · ${Math.round(P.partChantee(r) * 100)} % of the song`].filter(Boolean);
        kids.push(h("div", { className: "pilules" }, chips.map(c => h("span", { className: "etiquette" }, c))));
        if (r.bpm && Math.abs(r.bpm - P.BPM) / P.BPM > P.ECART_MAX) kids.push(h("div", { className: "bandeau" }, h("span", { className: "alerte" }),
          h("span", {}, h("b", {}, P.nomMorceau(r.src)), ` · ${Math.round(r.bpm)} BPM, far from the others (${P.BPM}): it can only come in with a long fade.`), h("span")));
      } else kids.push(etapesJob(j));
      return h("div", { style: { display: "flex", flexDirection: "column", gap: "10px", padding: "14px 0", borderTop: "1px solid var(--filet)" } }, kids);
    }));
    if (!jobs.size) zoneJobs.append(h("p", { className: "vide-msg" }, "Nothing preparing. Add a link or drop files above."));
  };
  const lance = async corps => {
    try {
      const j = await post("/api/jobs/musique", corps); jobs.set(j.id, j); majJobs();
      suitJob(j.id, async x => { jobs.set(x.id, x); majJobs(); if (x.fini && !x.erreur) { await chargeBiblio(); majBiblio(); } });
    } catch (e) { toast(e.message); }
  };
  try { for (const j of await api("/api/jobs")) if (j.type === "musique" && !j.fini) { jobs.set(j.id, j); suitJob(j.id, x => { jobs.set(x.id, x); majJobs(); }); } } catch {}
  const champ = h("input", { id: "liens", type: "url", placeholder: "https://www.youtube.com/watch?v=…", style: { flex: "1 1 300px" } });
  const ajoute = () => { const liens = champ.value.split(/\s+/).filter(x => /^https?:\/\//.test(x)); if (!liens.length) return toast("Paste a link that starts with https://"); liens.forEach(l => lance({ lien: l })); champ.value = ""; };
  champ.onkeydown = e => { if (e.key === "Enter") ajoute(); };
  const fichier = h("input", { type: "file", accept: "audio/*,.wav,.mp3,.m4a,.flac", multiple: true, className: "sr", id: "fichiers" });
  const envoie = async files => {
    for (const f of files) {
      try { toast(`Copying ${f.name}…`); const r = await api(`/api/upload?dest=musique&nom=${encodeURIComponent(f.name)}`, { method: "POST", body: f }); lance({ src: r.src }); }
      catch (e) { toast(e.message); }
    }
  };
  fichier.onchange = () => envoie([...fichier.files]);
  const depot = h("div", { className: "depot" }, ico("envoi", 24), h("b", {}, "Drop audio files here"),
    h("span", { className: "doux petit" }, "mp3, wav, m4a, flac · or ", h("label", { for: "fichiers", style: { textDecoration: "underline", cursor: "pointer", fontWeight: 600 } }, "browse")), fichier);
  depot.ondragover = e => { e.preventDefault(); depot.classList.add("survol"); };
  depot.ondragleave = () => depot.classList.remove("survol");
  depot.ondrop = e => { e.preventDefault(); depot.classList.remove("survol"); envoie([...e.dataTransfer.files]); };
  majBiblio(); majJobs();
  app.append(h("div", { className: "page" },
    barreNav("#/musique"),
    h("div", { className: "entete etapes-ligne" }, retour("#/"), h("div", { className: "etapes-pastilles" }, h("i", { className: "fait" }), h("i"), h("i"), "Step 1 of 3 · music")),
    h("div", { className: "titre-bloc" }, h("h1", {}, "Add your music."), h("p", { className: "chapo" }, "Paste links or drop files. Each song is prepared on this computer: tempo, drops, and where someone sings.")),
    h("div", { className: "colonnes" },
      h("div", { className: "large" },
        h("section", { className: "panneau", "aria-label": "Add" }, h("label", { for: "liens", style: { fontWeight: 600 } }, "Links (YouTube, SoundCloud), one or several"),
          h("div", { className: "pilules" }, champ, h("button", { className: "btn grand noir", type: "button", onclick: ajoute }, "Add")), depot),
        h("section", { className: "panneau", "aria-label": "Preparing" }, titreJobs, zoneJobs)),
      h("aside", { className: "etroit panneau", "aria-label": "Your music" },
        h("div", { className: "entete" }, h("h2", {}, "Your music"), h("span", { className: "doux" }, `${biblio.length} songs`)), zoneBiblio,
        h("p", { className: "doux petit" }, "Songs close to 126 BPM mix best. A sung song keeps its own tempo."),
        lien("#/personne", "Next: add a voice", "btn grand noir"), h("span", { className: "doux petit", style: { textAlign: "center" } }, "You can go on while songs prepare.")))));
}

// =====================================================================  C · add a person
async function vuePersonne(app) {
  let langue = "EN", job = null, dossier = null, choixVoix = null;
  const zoneJob = h("section", { className: "panneau", hidden: true }), zoneVoix = h("section", { className: "panneau", hidden: true }), zonePhrases = h("section", { className: "panneau", hidden: true });
  const nom = h("input", { id: "prenom", placeholder: "Their first name" }), source = h("input", { id: "source", type: "url", placeholder: "https://youtu.be/…" });
  const fichier = h("input", { type: "file", accept: "audio/*,video/*", id: "fichier-voix", className: "sr" });
  const langues = h("div", { className: "pilules" });
  const majLangues = () => langues.replaceChildren(...[["FR", "French"], ["EN", "English"]].map(([k, t]) => h("button", { className: "btn", type: "button", "aria-pressed": String(langue === k), onclick: () => { langue = k; majLangues(); } }, t)));
  majLangues();
  let audio = null; nettoyage.push(() => audio?.pause());
  const echantillon = (src, ex, bouton) => {
    if (audio && !audio.paused) { audio.pause(); if (audio.dataset.b === bouton.id) return; }
    audio = new Audio(A.url(src)); audio.dataset.b = bouton.id; audio.currentTime = ex.debut; audio.play();
    const stop = () => { if (audio.currentTime >= ex.fin) audio.pause(); else if (!audio.paused) requestAnimationFrame(stop); }; stop();
  };
  const majVoix = () => {
    const r = job?.resultat || {}; const voix = r.voix || [];
    zoneVoix.hidden = !voix.length;
    zoneVoix.replaceChildren(h("h2", {}, `Which one is ${nom.value || "them"}?`),
      h("p", { className: "doux" }, `${voix.length} voices in this video. Only their answers become phrases, never the interviewer's questions.`),
      h("div", { className: "trois", style: { gridTemplateColumns: "repeat(auto-fill, minmax(240px, 1fr))" } }, voix.map((v, k) => {
        const ex = v.exemples?.[0];
        const b = h("button", { className: "choix", type: "button", id: "voix-" + v.id, "aria-pressed": String(choixVoix === v.id), onclick: async () => {
          if (ex && (r.src || r.source)) echantillon(r.src || r.source, ex, b);
          choixVoix = v.id; majVoix();
        } }, `Voice ${k + 1}`, ex ? h("span", { className: "phrase", style: { fontSize: "16px" } }, `“${ex.texte}”`) : null, h("small", {}, `${Math.round((v.part || 0) * 100)} % of the talking · click to hear`));
        return b;
      })),
      h("button", { className: "btn grand noir", type: "button", disabled: choixVoix == null || job?.attente !== "voix", onclick: async () => {
        try { await post(`/api/personnes/${encodeURIComponent(dossier)}/voix`, { voix: choixVoix }); toast("Cutting their phrases…"); } catch (e) { toast(e.message); }
      } }, `This is ${nom.value || "them"}`));
  };
  const majPhrases = async () => {
    await chargePersonnes();
    const p = personnes.find(x => x.dossier === dossier); if (!p) return;
    zonePhrases.hidden = false;
    const gardees = p.phrases.filter(x => x.statut === "garde"), fortes = gardees.filter(x => x.fort);
    zonePhrases.replaceChildren(
      h("div", { className: "entete" }, h("h2", {}, "Keep the ones you like"), h("span", { className: "doux" }, `${gardees.length} kept · aim for ~30 (${fortes.length} of 8 strong ones for the drops)`)),
      h("ul", { className: "liste" }, p.phrases.filter(x => x.statut !== "ecarte").map(x => {
        const jouer = h("button", { className: "btn rond", type: "button", "aria-label": "Play" }, ico("play", 16));
        jouer.onclick = () => A.ecoute(x.src);
        const statut = async s => { try { await post(`/api/personnes/${encodeURIComponent(dossier)}/phrases`, { src: x.src, statut: s }); majPhrases(); } catch (e) { toast(e.message); } };
        return h("li", { style: { display: "grid", gridTemplateColumns: "44px minmax(0,1fr) auto", gap: "12px", alignItems: "center" } }, jouer,
          h("span", {}, h("span", { className: "phrase", style: { display: "block", fontSize: "17px" } }, `“${x.texte}”`),
            h("span", { className: "doux petit" }, [`${(x.duree || 0).toFixed(1)} s`, x.fort ? "strong for a drop" : "good over the music", x.mot && `word to recall: ${x.mot.texte}`, x.verifie === false && "last word being re-cut"].filter(Boolean).join(" · "))),
          x.statut === "garde" ? h("button", { className: "btn mini noir", type: "button", onclick: () => statut("propose") }, "Kept")
            : h("span", { className: "pilules" }, h("button", { className: "btn mini", type: "button", onclick: () => statut("garde") }, "Keep"), h("button", { className: "btn mini plat", type: "button", onclick: () => statut("ecarte") }, "Skip")));
      })),
      lien(`#/nouveau?personne=${encodeURIComponent(dossier)}`, "Next: build my first mix", "btn grand noir"));
  };
  const demarre = async corps => {
    try {
      job = await post("/api/jobs/personne", corps); zoneJob.hidden = false;
      suitJob(job.id, j => {
        job = j; dossier = j.resultat?.dossier || j.dossier || dossier;
        zoneJob.replaceChildren(h("h2", {}, j.titre || "Preparing"), etapesJob(j));
        if (j.attente === "voix" || j.resultat?.voix) majVoix();
        if (j.fini && !j.erreur) majPhrases();
      });
    } catch (e) { toast(e.message); }
  };
  const go = async () => {
    if (!nom.value.trim()) return toast("Write their first name first.");
    if (fichier.files[0]) {
      try { const r = await api(`/api/upload?dest=voix&nom=${encodeURIComponent(fichier.files[0].name)}`, { method: "POST", body: fichier.files[0] }); demarre({ nom: nom.value.trim(), src: r.src, langue }); } catch (e) { toast(e.message); }
    } else if (/^https?:\/\//.test(source.value.trim())) demarre({ nom: nom.value.trim(), lien: source.value.trim(), langue });
    else toast("Paste a video link or pick a file.");
  };
  fichier.onchange = () => { source.value = fichier.files[0]?.name || ""; };
  app.append(h("div", { className: "page" },
    barreNav("#/personne"),
    h("div", { className: "entete etapes-ligne" }, retour("#/musique"), h("div", { className: "etapes-pastilles" }, h("i", { className: "fait" }), h("i", { className: "fait" }), h("i"), "Step 2 of 3 · voice")),
    h("div", { className: "titre-bloc" }, h("h1", {}, "Whose voice?"), h("p", { className: "chapo" }, "A video where they talk. Their voice is isolated, every word is written out, and the best phrases are cut for you to sort.")),
    h("div", { className: "colonnes" },
      h("div", { className: "etroit" },
        h("section", { className: "panneau", "aria-label": "Person" },
          h("label", { className: "champ" }, "Their first name", nom),
          h("label", { className: "champ" }, "Video link", source),
          h("span", { className: "doux petit" }, "or ", h("label", { for: "fichier-voix", style: { textDecoration: "underline", cursor: "pointer", fontWeight: 600 } }, "pick a video or audio file"), fichier),
          h("div", { className: "champ" }, "Language they speak", langues),
          h("button", { className: "btn grand noir", type: "button", onclick: go }, "Get their phrases")),
        zoneJob),
      h("div", { className: "large" }, zoneVoix, zonePhrases,
        h("section", { className: "panneau" }, h("h2", {}, "Already added"), (await chargePersonnes()).length
          ? h("ul", { className: "liste" }, personnes.map(p => h("li", { className: "entete" }, h("b", {}, p.nom), h("span", { className: "doux" }, `${p.phrases.length} phrases`))))
          : h("p", { className: "vide-msg" }, "Nobody yet."))))));
}

// =====================================================================  2 · new mix
// the shared music plans: song file-name fragments in order, from studio.json ("plans"); without them, every
// analysed song of the library in the suggested order
const PLANS = {
  fete: { nom: "Party plan", motifs: [] },
  long: { nom: "Long plan", motifs: [] },
  vide: { nom: "Empty", motifs: [] },
};
async function vueNouveau(app, params) {
  await Promise.all([chargeBiblio(), chargePersonnes()]);
  const s = { personne: params.get("personne") || personnes[0]?.dossier || null, langue: "EN", plan: "fete", morceaux: [], auto: true, raison: "" };
  for (const k of ["fete", "long"]) PLANS[k].motifs = P.DOSSIERS.plans?.[k] || [];
  const morceauxDuPlan = k => {
    if (k === "vide") return [];
    if (!PLANS[k].motifs.length) return P.ordreConseille(biblio.filter(b => b.bpm).map(P.nouveauMorceau)).ordre;
    return PLANS[k].motifs.map(mo => biblio.find(b => b.src.includes(mo))).filter(b => b && b.bpm).map(P.nouveauMorceau);
  };
  const conseille = () => { const r = P.ordreConseille(s.morceaux); s.morceaux = r.ordre; s.raison = r.raison; };
  s.morceaux = morceauxDuPlan("fete"); s.raison = "The shared party plan, in its usual order.";
  const p0 = personnes.find(p => p.dossier === s.personne); if (p0?.langue) s.langue = p0.langue;
  const racine = h("div", { className: "page" }); app.append(racine);
  const rendu = () => {
    const pers = personnes.find(p => p.dossier === s.personne);
    const total = (() => { if (!s.morceaux.length) return 0; const plan = { morceaux: s.morceaux, transitions: s.morceaux.slice(1).map((_, i) => P.nouvelleTransition({ morceaux: s.morceaux }, i)) }; const c = P.calage(plan); return c[c.length - 1].fin - c[0].debut; })();
    const liste = listeOrdre(s.morceaux, () => { s.raison = "Your order."; rendu(); }, k => { s.morceaux.splice(k, 1); rendu(); });
    const ajout = h("select", { "aria-label": "Add a song from your music", onchange: e => { const b = biblio.find(x => x.src === e.target.value); if (b) { s.morceaux.push(P.nouveauMorceau(b)); s.raison = "Your order."; rendu(); } } },
      h("option", { value: "" }, "Add a song from your music…"), biblio.filter(b => b.bpm && !s.morceaux.some(m => m.src === b.src)).map(b => h("option", { value: b.src }, `${b.nom} · ${Math.round(b.bpm)} BPM`)));
    const construit = h("button", { className: "btn geant noir", type: "button", disabled: s.morceaux.length < 2 || !pers }, "Build the mix");
    construit.onclick = async () => {
      construit.disabled = true; construit.textContent = "Building…";
      try {
        const noms = await api("/api/projets"), court = (pers.nom || "Mix").split(" ")[0];
        let nom = `Mix ${court} ${s.langue}`, i = 2; while (noms.includes(nom)) nom = `Mix ${court} ${s.langue} ${i++}`;
        const plan = { version: 1, personne: { nom: pers.nom, dossier: pers.dossier }, langue: s.langue, morceaux: s.morceaux, transitions: [], phrases: [], extras: [] };
        plan.transitions = s.morceaux.slice(1).map((_, i) => P.nouvelleTransition(plan, i));
        const phrases = pers.phrases.filter(x => x.statut !== "ecarte" && (x.statut === "garde" || !pers.phrases.some(y => y.statut === "garde")));
        if (s.auto) P.placeAuto(plan, phrases);
        const projet = await P.compile(plan, { nom, pistes: [] }, demandePont);
        projet.editeAMain = true;
        await post("/api/projet/" + encodeURIComponent(nom), projet);
        location.hash = `#/deck/${encodeURIComponent(nom)}`;
      } catch (e) { toast(e.message); construit.disabled = false; construit.textContent = "Build the mix"; }
    };
    racine.replaceChildren(
      barreNav("#/nouveau"),
      h("div", { className: "titre-bloc" }, h("h1", {}, "Whose voice, on what music?"), h("p", { className: "chapo" }, "Three choices, then the deck opens. Everything can change later.")),
      h("div", { className: "colonnes" },
        h("div", { className: "large" },
          h("section", { className: "panneau", "aria-label": "Voice" }, h("h2", {}, "1 · Voice"),
            h("div", { className: "trois", style: { gridTemplateColumns: "repeat(auto-fill, minmax(180px, 1fr))" } },
              personnes.map(p => h("button", { className: "choix", type: "button", "aria-pressed": String(p.dossier === s.personne), onclick: () => { s.personne = p.dossier; if (p.langue) s.langue = p.langue; rendu(); } },
                p.nom, h("small", {}, `${p.phrases.length} phrases`))),
              h("a", { className: "choix", href: "#/personne", style: { borderStyle: "dashed", textDecoration: "none" } }, "Someone new", h("small", {}, "from a video link"))),
            h("div", { className: "champ" }, "Language of the phrases", h("div", { className: "pilules" }, [["FR", "French"], ["EN", "English"]].map(([k, t]) =>
              h("button", { className: "btn", type: "button", "aria-pressed": String(s.langue === k), onclick: () => { s.langue = k; rendu(); } }, t))))),
          h("section", { className: "panneau", "aria-label": "Music" }, h("h2", {}, "2 · Music"),
            h("div", { className: "trois" }, Object.entries(PLANS).map(([k, pl]) => {
              const ms = k === "vide" ? [] : morceauxDuPlan(k), d = ms.length ? (() => { const plan = { morceaux: ms, transitions: ms.slice(1).map((_, i) => P.nouvelleTransition({ morceaux: ms }, i)) }; const c = P.calage(plan); return c[c.length - 1].fin - c[0].debut; })() : 0;
              return h("button", { className: "choix", type: "button", "aria-pressed": String(s.plan === k), onclick: () => { s.plan = k; s.morceaux = morceauxDuPlan(k); s.raison = k === "vide" ? "" : "The shared plan, in its usual order."; rendu(); } },
                pl.nom, h("small", {}, k === "vide" ? "pick songs yourself" : `${ms.length} songs · ${mmss(d)}`));
            }))),
          h("section", { className: "panneau", "aria-label": "Phrases" }, h("h2", {}, "3 · Phrases"),
            h("label", { className: "ligne-champ" }, "Let Claude place them with the usual template", h("input", { type: "checkbox", checked: s.auto, onchange: e => { s.auto = e.target.checked; } })),
            h("p", { className: "doux" }, "A double call before each song's first drop with its word recalled, two phrases over the music per song in free bars. You then change what you want on the deck."))),
        h("aside", { className: "etroit panneau", "aria-label": "Songs in this mix" },
          h("div", { className: "entete" }, h("h2", {}, "Songs, in order"), h("span", { className: "doux num" }, `${s.morceaux.length} · ${mmss(total)}`)),
          s.morceaux.length >= 3 ? h("div", { className: "bandeau", style: { gridTemplateColumns: "minmax(0,1fr) auto" } }, h("span", {}, h("b", {}, s.raison.startsWith("Your") ? "Your order" : "Suggested order"), " · ", s.raison.replace(/^Your order\.?/, "drag a song by its handle")),
            h("button", { className: "btn mini", type: "button", onclick: () => { conseille(); rendu(); } }, "Suggest again")) : null,
          h("span", { className: "doux petit" }, "Drag a song by its handle to change the order. Transitions are redone at once."),
          liste, ajout, construit,
          h("span", { className: "doux petit", style: { textAlign: "center" } }, "Existing mixes are never touched."))));
  };
  rendu();
}

// a list of songs reordered by drag and drop (handle), with the transition written under each pair
function listeOrdre(morceaux, surChange, surRetire) {
  const ol = h("ol", { className: "ordre" });
  const trans = i => { const plan = { morceaux }, t = P.typeConseille(plan, i), a = morceaux[i], b = morceaux[i + 1], e = Math.abs(b.bpm - a.bpm) / a.bpm;
    return t === "boucle" ? `loop entry · ${(e * 100).toFixed(1)} % tempo gap` : `long fade · ${(e * 100).toFixed(0)} % tempo gap, too far to overlap`; };
  morceaux.forEach((m, k) => {
    const poignee = h("button", { className: "poignee", type: "button", "aria-label": `Move ${m.nom}` }, ico("poignee", 16));
    const li = h("li", { className: "morceau" }, poignee, h("span", { className: "pastille", style: { "--c": P.COULEURS[k % P.COULEURS.length] } }),
      h("span", { style: { fontWeight: 600, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" } }, `${k + 1} ${m.nom}`),
      h("span", { className: "doux petit num" }, m.tempo === "propre" ? `${Math.round(m.bpm)} own tempo` : `${Math.round(m.bpm)} · ${m.drops.length} drop${m.drops.length > 1 ? "s" : ""}`),
      h("button", { className: "retirer", type: "button", "aria-label": `Remove ${m.nom}`, onclick: () => surRetire(k) }, ico("croix", 14)));
    li.dataset.k = k; ol.append(li);
    if (k < morceaux.length - 1) ol.append(h("li", { className: "entre" }, trans(k)));
    poignee.onkeydown = e => { // keyboard: arrows move the song
      if (e.key !== "ArrowUp" && e.key !== "ArrowDown") return; e.preventDefault();
      const j = k + (e.key === "ArrowUp" ? -1 : 1); if (j < 0 || j >= morceaux.length) return;
      morceaux.splice(j, 0, morceaux.splice(k, 1)[0]); surChange(); requestAnimationFrame(() => document.querySelectorAll(".ordre .poignee")[j]?.focus());
    };
    poignee.onpointerdown = e => {
      e.preventDefault(); poignee.setPointerCapture(e.pointerId); li.classList.add("saisi");
      const repere = h("li", { className: "repere", "aria-hidden": "true" }); let cible = k;
      const bouge = ev => {
        const items = [...ol.querySelectorAll(".morceau")];
        cible = items.length; for (let i = 0; i < items.length; i++) { const r = items[i].getBoundingClientRect(); if (ev.clientY < r.top + r.height / 2) { cible = i; break; } }
        li.style.transform = `translateY(${ev.clientY - e.clientY}px)`;
        const avant = items[cible]; avant ? ol.insertBefore(repere, avant) : ol.append(repere);
      };
      poignee.onpointermove = bouge;
      poignee.onpointerup = () => {
        poignee.onpointermove = poignee.onpointerup = null; repere.remove(); li.classList.remove("saisi"); li.style.transform = "";
        let j = cible > k ? cible - 1 : cible; if (j !== k) { morceaux.splice(j, 0, morceaux.splice(k, 1)[0]); surChange(); }
      };
    };
  });
  return ol;
}

// the bridge of a loop entry is built by the server (rubberband, like mix_projet.py)
async function demandePont(o) { return post("/api/pont", o); }

// =====================================================================  3 · the deck
async function vueDeck(app, nom) {
  await Promise.all([chargeBiblio(), chargePersonnes()]);
  let projet = await api("/api/projet/" + encodeURIComponent(nom));
  const mixes = await api("/api/mixes").catch(() => []);
  const infoMix = mixes.find(m => m.nom === nom) || {}, verrou = !!infoMix.final;
  if (!projet.plan && !verrou) {
    app.append(h("div", { className: "page" }, h("p", { className: "doux" }, "Opening the editable version…")));
    const e = infoMix.editable || await versionEditableDe(nom, projet);
    location.replace(`#/deck/${encodeURIComponent(e)}`); return;
  }
  if (!verrou) { projet.empreinteSon = empreinteSon(projet); projet.modifs = projet.modifs || 0; }
  const d = { avisVu: null, zoom: memo.get("dj.zoom") || 10, tete: 0, choix: null, histo: [], dernier: JSON.stringify(projet) };
  let lu = P.lecture(projet, biblio), minuterie = null;
  const plan = () => projet.plan;
  const etat = h("span", { className: "doux petit" }, verrou ? "Final · read-only" : "Saved");
  const sauve = async () => {
    if (verrou) return;
    clearTimeout(minuterie);
    try { await post("/api/projet/" + encodeURIComponent(nom), projet); etat.textContent = "Saved"; } catch (e) { etat.textContent = "Not saved: " + e.message; }
  };
  const valide = (garderLecture = true) => {
    d.histo.push(d.dernier); if (d.histo.length > 60) d.histo.shift();
    projet.editeAMain = true; projet.modifs = (projet.modifs || 0) + 1; projet.empreinteSon = empreinteSon(projet);
    d.dernier = JSON.stringify(projet); lu = P.lecture(projet, biblio);
    etat.textContent = "Saving…"; clearTimeout(minuterie); minuterie = setTimeout(sauve, 400);
    rendu(); if (garderLecture && A.enLecture()) joue(d.tete);
  };
  const recompile = async () => { if (!plan()) return valide(); etat.textContent = "Rebuilding…"; projet = await P.compile(plan(), projet, demandePont); valide(); };
  const annule = () => { if (!d.histo.length) return; projet = JSON.parse(d.histo.pop()); d.dernier = JSON.stringify(projet); lu = P.lecture(projet, biblio); clearTimeout(minuterie); minuterie = setTimeout(sauve, 400); rendu(); };
  // is the last render behind the mix? (undo back to the rendered state = up to date again)
  const enRetard = () => {
    const r = infoMix.rendu; if (verrou || !r) return null;
    if (r.empreinte) return projet.empreinteSon === r.empreinte ? null : { n: Math.max(1, (projet.modifs || 0) - (r.modifs || 0)) };
    return infoMix.perime || d.histo.length ? { n: d.histo.length || null } : null;
  };
  const versExport = async e => { e?.preventDefault(); if (minuterie) await sauve(); location.hash = `#/export/${encodeURIComponent(nom)}`; };
  const btnRendu = h("a", { className: "btn noir", href: `#/export/${encodeURIComponent(nom)}`, onclick: versExport });
  const majRendu = () => {
    const r = enRetard();
    btnRendu.classList.toggle("a-refaire", !!r);
    btnRendu.replaceChildren(...(r ? [h("span", { className: "point-vif", "aria-hidden": "true" }), r.n ? `Render again · ${r.n} change${r.n > 1 ? "s" : ""}` : "Render again"] : ["Check & render"]));
    btnRendu.title = r ? "Your changes aren't in the rendered sound yet" : "";
  };
  nettoyage.push(() => { if (enRetard()) memo.set("dj.aRendre", nom); });
  const fin = () => A.finProjet(projet);
  const cals = () => plan() ? P.calage(plan()) : [];
  const personne = () => personnes.find(p => p.dossier === plan()?.personne?.dossier) || personnes.find(p => projet.clips.some(c => c.src.includes(p.dossier)));

  // ---------- playback
  const joue = (depuis, opts = {}) => A.joue(projet, depuis, { ...opts, surTemps: t => { d.tete = t; placeTete(); suit(); }, surFin: () => majTransport(), surErreur: toast }).then(majTransport);
  const lectureOuPause = () => { if (A.enLecture()) { A.arrete(); majTransport(); } else joue(d.tete); majTransport(); };
  const dropsT = () => lu.drops.map(x => x.t);
  const saute = sens => { // jump to 2 bars before the next / previous drop
    const avance = 2 * 240 / P.BPM, l = dropsT().map(z => Math.max(0, z - avance));
    const cible = sens > 0 ? l.find(x => x > d.tete + 0.3) : [...l].reverse().find(x => x < d.tete - 0.3);
    if (cible == null) return; d.tete = cible; placeTete(); centre(); if (A.enLecture()) joue(d.tete); };

  // ---------- layout
  const racine = h("div", { className: "page large" }); app.append(racine);
  const btnLecture = h("button", { className: "btn lecture", type: "button", "aria-label": "Play or pause (space)", onclick: lectureOuPause });
  const position = h("span", { className: "temps num" });
  const majTransport = () => {
    const joueOn = !!A.enLecture();
    btnLecture.classList.toggle("joue", joueOn); btnLecture.replaceChildren(ico(joueOn ? "pause" : "play", 18), horloge(d.tete));
  };
  const vue = h("section", { className: "vue-ensemble", "aria-label": "Whole mix" });
  const defile = h("div", { className: "defile" }), pistes = h("div", { className: "pistes" });
  defile.append(pistes);
  const fiche = h("aside", { className: "fiche", "aria-label": "Details", hidden: true });
  const timeline = h("section", { className: "timeline", "aria-label": "Timeline" }, defile,
    h("div", { className: "aide-clavier" }, h("span", {}, h("b", {}, "Space"), " play / pause"), h("span", {}, h("b", {}, "D"), " next drop · ", h("b", {}, "⇧D"), " previous"),
      h("span", {}, h("b", {}, "← →"), " move the selected phrase one beat · ", h("b", {}, "⇧"), " one bar"), h("span", {}, h("b", {}, "⌘Z"), " undo"), h("span", {}, h("b", {}, "⌘C ⌘V"), " copy, paste · ", h("b", {}, "⌘D"), " duplicate"), h("span", {}, "Drag a phrase to move it")));
  // comments on the deck (feedback only: stored apart from the mix, never rendered, never "out of date")
  let coms = [], lanesEl = {}, bulle = null;
  const btnCom = h("button", { className: "btn", type: "button", "aria-pressed": "false", title: "Comment mode: click anywhere on the timeline to leave a note ( C )", onclick: () => modeCom(!d.modeCom) }, "Comment", h("kbd", { className: "touche" }, "C"));
  const btnListeCom = h("button", { className: "btn mini plat", type: "button", onclick: () => { d.listeCom = !d.listeCom; renduCom(); } });
  const panneauCom = h("aside", { className: "panneau-com", "aria-label": "Comments", hidden: true });
  const banniere = h("div");
  racine.append(
    h("header", { className: "entete" },
      h("div", { className: "groupe" }, retour("#/", "Your mixes"), h("div", { style: { display: "flex", flexDirection: "column" } }, h("b", { style: { fontSize: "18px" } }, projet.nom), etat)),
      h("div", { className: "transport" },
        h("button", { className: "btn rond", type: "button", "aria-label": "Previous drop", onclick: () => saute(-1) }, ico("prec")), btnLecture,
        h("button", { className: "btn rond", type: "button", "aria-label": "Next drop", onclick: () => saute(1) }, ico("suiv")), position,
        h("button", { className: "btn", type: "button", title: "Phrases, words and songs to put at the playhead ( / or ⌘K )", onclick: () => ouvreSpot(null) }, "Add", h("kbd", { className: "touche" }, "/")),
        btnCom, btnRendu)),
    banniere, vue, h("div", { className: "sous-vue" }, h("button", { className: "btn mini plat", type: "button", title: "Insert a song from your music after the song under the playhead",
      onclick: () => ouvreSpot(null, "morceaux") }, "Add a song here"), btnListeCom), h("div", { className: "deck-zone" }, timeline, fiche, panneauCom));

  const ENTETE = 112;
  const x = t => t * d.zoom;
  let tetes = [];
  const placeTete = () => {
    tetes.forEach(e => e.style.left = ENTETE + x(d.tete) + "px");
    const s = lu.morceaux.filter(m => d.tete >= m.debut - 0.01).pop(), cal = s?.cal;
    let txt = mmss(d.tete);
    if (cal) { const mes = (d.tete - cal.t0) / cal.M, prochain = lu.drops.find(z => z.t > d.tete); txt = `${s.nom.slice(0, 22)} · bar ${Math.floor(mes)}` + (prochain ? ` · drop in ${(prochain.t - d.tete).toFixed(1)} s` : ""); }
    else { const prochain = lu.drops.find(z => z.t > d.tete); if (prochain) txt += ` · drop in ${(prochain.t - d.tete).toFixed(1)} s`; }
    position.textContent = txt;
    const tv = vue.querySelector(".tete"); if (tv) tv.style.left = (d.tete / Math.max(1, fin()) * 100) + "%";
    btnLecture.lastChild && (btnLecture.lastChild.textContent = horloge(d.tete));
  };
  const suit = () => { const w = defile.clientWidth - ENTETE, px = x(d.tete); if (px > defile.scrollLeft + w - 60 || px < defile.scrollLeft) defile.scrollLeft = px - 80; };
  const centre = () => { defile.scrollLeft = Math.max(0, x(d.tete) - (defile.clientWidth - ENTETE) / 3); };

  // ---------- render all
  function rendu() {
    banniere.replaceChildren(); majRendu();
    const retard = enRetard();
    if (retard && d.avisVu !== projet.modifs) banniere.append(h("div", { className: "avis-rendu", role: "status" }, h("span", { className: "point-vif", "aria-hidden": "true" }),
      h("span", {}, "Your changes aren't in the sound yet."), h("a", { href: `#/export/${encodeURIComponent(nom)}`, onclick: versExport }, "Render now"),
      h("button", { className: "fermer petit", type: "button", "aria-label": "Hide until the next change", onclick: () => { d.avisVu = projet.modifs; rendu(); } }, ico("croix", 14))));
    if (d.avisAjout) banniere.append(offreEditable());
    else if (verrou) banniere.append(h("div", { className: "bandeau" }, h("span", { className: "alerte" }), h("span", {}, "This mix is final and locked. Changes are not saved."), h("button", { className: "btn mini", type: "button", onclick: () => { reprise(); nouvelleVersion(nom); } }, "Start a new version from it")));
    renduVue(); renduPistes(); renduFiche(); renduCom(); placeTete(); majTransport();
  }
  // locked or script mixes: say it before any pick, with the way out right there
  const peutAjouter = () => !!plan() && !verrou;
  const reprise = () => memo.set("dj.reprise", { tete: d.tete, scroll: defile.scrollLeft, add: !spotFond.hidden || !!d.avisAjout, onglet: spot.onglet, quand: Date.now() });
  function offreEditable(court = false) { // only finals are locked now: they stay read-only, a new version is the way to add
    return h("div", { className: "bandeau offre-editable" + (court ? " court" : "") }, h("span", { className: "alerte" }),
      h("span", {}, "This mix is final and locked. Start a new version from it to add phrases and songs."),
      h("button", { className: "btn mini noir", type: "button", onclick: e => { e.currentTarget.disabled = true; reprise(); nouvelleVersion(nom); } }, "Start a new version from it"));
  }
  function refuseAjout() { if (!spotFond.hidden) { spotFond.querySelector(".offre-editable")?.classList.add("flash"); return; } d.avisAjout = true; rendu(); banniere.querySelector(".offre-editable")?.scrollIntoView({ block: "nearest" }); }
  async function versionEditable() { location.hash = `#/deck/${encodeURIComponent(await versionEditableDe(projet.nom, projet))}`; }

  // overview strip: songs as blocks, drops as ticks, the frame of what the deck shows; drag a song to reorder
  function renduVue() {
    const total = Math.max(1, fin()), ms = lu.morceaux;
    vue.replaceChildren();
    ms.forEach((m, k) => {
      const debut = k === 0 ? 0 : m.debut, finM = k === ms.length - 1 ? total : ms[k + 1].debut;
      const b = h("div", { className: "bloc", style: { flex: `0 0 ${Math.max(0, (finM - debut) / total * 100)}%` }, title: plan() ? "Click to go there · drag to reorder" : "Click to go there" },
        h("b", {}, h("span", { className: "pastille", style: { "--c": P.COULEURS[k % P.COULEURS.length], width: "9px", height: "9px" } }), m.nom), h("small", {}, mmss(m.debut)));
      b.onpointerdown = e => {
        const x0 = e.clientX; let bouge = false, cible = k; const repere = h("span", { className: "repere-depot" });
        b.setPointerCapture(e.pointerId);
        b.onpointermove = ev => {
          if (!plan() || Math.abs(ev.clientX - x0) < 6) return; bouge = true; b.classList.add("saisi");
          const blocs = [...vue.querySelectorAll(".bloc")]; cible = blocs.length;
          for (let i = 0; i < blocs.length; i++) { const r = blocs[i].getBoundingClientRect(); if (ev.clientX < r.left + r.width / 2) { cible = i; break; } }
          const r = vue.getBoundingClientRect(), bl = blocs[cible]?.getBoundingClientRect(); repere.style.left = ((bl ? bl.left : r.right - 3) - r.left) + "px"; vue.append(repere);
        };
        b.onpointerup = ev => {
          b.onpointermove = b.onpointerup = null; repere.remove(); b.classList.remove("saisi");
          if (!bouge) { const r = vue.getBoundingClientRect(); d.tete = (ev.clientX - r.left) / r.width * total; placeTete(); centre(); if (A.enLecture()) joue(d.tete); return; }
          const j = cible > k ? cible - 1 : cible; if (j !== k) reordonne(k, j);
        };
      };
      vue.append(b);
    });
    lu.drops.forEach(z => vue.append(h("span", { className: "tic", style: { left: (z.t / total * 100) + "%" } })));
    const cadre = h("span", { className: "cadre" }); placeCadre(cadre); vue.append(cadre);
    for (const c of coms) if (!(c.statut === "resolved" && d.cacheResolus)) { const t = tCom(c); if (t != null) vue.append(h("span", { className: "tic-com" + (c.statut === "resolved" ? " resolu" : ""), style: { left: (t / total * 100) + "%" }, title: c.texte })); }
    vue.append(h("span", { className: "tete", style: { left: (d.tete / total * 100) + "%" } }));
  }
  function placeCadre(e) { // inset 4 px from the strip's edges so it never sits on its rounded corners
    const total = Math.max(1, fin()), g = Math.min(100, defile.scrollLeft / d.zoom / total * 100), w = Math.min(100 - g, (defile.clientWidth - ENTETE) / d.zoom / total * 100);
    e.style.left = `calc(${g}% + 4px)`; e.style.width = `calc(${w}% - 8px)`;
  }
  function reordonne(k, j) {
    const pl = plan(), anciens = pl.morceaux.map(m => m.id), paires = new Map(pl.transitions.map((t, i) => [anciens[i] + ">" + anciens[i + 1], t]));
    pl.morceaux.splice(j, 0, pl.morceaux.splice(k, 1)[0]);
    pl.transitions = pl.morceaux.slice(1).map((m, i) => { const t = paires.get(pl.morceaux[i].id + ">" + m.id); return t ? t : P.nouvelleTransition(pl, i); });
    toast("Order changed: transitions redone"); recompile();
  }

  // lanes
  function renduPistes() {
    const total = fin() + 30, largeur = x(total), cs = cals();
    pistes.replaceChildren(); pistes.style.width = ENTETE + largeur + "px"; tetes = [];
    lanesEl = {};
    const rangee = (titre, sous, couloir, piste, cle) => {
      lanesEl[cle || piste] = couloir;
      const nomP = h("div", { className: "nom-piste" }, h("b", {}, titre), sous ? h("small", {}, sous) : null);
      if (piste) { const p = projet.pistes.find(x => x.id === piste); if (p) nomP.append(h("button", { className: "btn muet", type: "button", "aria-pressed": String(!!p.muet), onclick: () => { p.muet = !p.muet; A.volumesPistes(projet); valide(false); } }, p.muet ? "Muted" : "Mute")); }
      couloir.style.width = largeur + "px";
      // a click anywhere on a lane (not on a phrase) puts the playhead there; drag to scrub
      couloir.addEventListener("pointerdown", e => {
        if (e.button || e.target.closest(".puce-voix, .drapeau, .clip-musique, .pin-com")) return; cale(e, couloir);
        if (d.choix && !e.target.closest(".pastille-trans, .muet-zone")) { const x1 = e.clientX, vide = ev => { removeEventListener("pointerup", vide); if (Math.abs(ev.clientX - x1) < 5) setTimeout(() => choisit(null)); }; addEventListener("pointerup", vide); } // a click on empty timeline deselects and closes the sheet
        if (piste !== "v" && piste !== "fx") return; // a click (not a drag) on an empty spot of the voice lanes opens the search for that time
        const x0 = e.clientX, leve = ev => { removeEventListener("pointerup", leve); if (Math.abs(ev.clientX - x0) < 5) ouvreSpot(Math.max(0, (ev.clientX - couloir.getBoundingClientRect().left) / d.zoom)); };
        addEventListener("pointerup", leve);
      });
      pistes.append(h("div", { className: "rangee" }, nomP, couloir));
    };
    // ruler
    const regle = h("div", { className: "couloir regle" }); regle.append(h("canvas"));
    lu.drops.forEach((z, k) => regle.append(h("button", { className: "drapeau", type: "button", style: { left: x(z.t) + "px" }, onclick: () => { d.tete = Math.max(0, z.t - 4 * 240 / P.BPM); placeTete(); if (A.enLecture()) joue(d.tete); } }, "DROP " + (k + 1))));
    rangee("Bars", "from each drop", regle, null, "regle");
    // transitions
    const ct = h("div", { className: "couloir transitions" });
    if (plan()) plan().transitions.forEach((t, i) => {
      const f = P.fenetreTransition(plan(), cs, i); if (!f) return;
      const choisi = d.choix?.type === "transition" && d.choix.i === i;
      ct.append(h("button", { className: `pastille-trans ${t.type === "boucle" ? "boucle" : ""} ${choisi ? "choisi" : ""}`, type: "button", "data-i": i,
        style: { left: x(f.debut) + "px", width: Math.max(90, x(f.fin - f.debut)) + "px" }, onclick: () => choisit({ type: "transition", i }) },
        t.type === "boucle" ? `Loop entry · ${t.mesures} bars` : t.type === "echo" ? "Echo out" : t.type === "croise" ? `Crossfade · ${t.mesures} bars` : "Long fade"));
    });
    else lu.morceaux.slice(1).forEach(m => ct.append(h("span", { className: "pastille-trans", style: { left: x(m.debut - 4) + "px", width: "90px", cursor: "default" } }, "Transition")));
    rangee("Transitions", plan() ? `${plan().transitions.filter(t => t.type === "boucle").length} of ${plan().transitions.length} loops` : null, ct, null, "transitions");
    // decks
    for (const [piste, titre] of [["a", "Deck A"], ["b", "Deck B"]]) {
      const c = h("div", { className: "couloir platine" });
      for (const clip of projet.clips.filter(k => k.piste === piste)) {
        const idM = clip.morceau || clip.src, choisi = d.choix?.type === "morceau" && d.choix.id === idM;
        const k = lu.morceaux.findIndex(m => m.id === clip.morceau || m.src === clip.src);
        const e = h("button", { className: "clip-musique" + (choisi ? " choisi" : ""), type: "button", style: { left: x(clip.debut) + "px", width: Math.max(4, x(A.longueur(clip))) + "px" },
          onclick: ev => { if (ev.detail === 0) choisit({ type: "morceau", id: idM }); } }, h("canvas"),
          h("span", { className: "etiq" }, h("span", { className: "pastille", style: { "--c": P.COULEURS[Math.max(0, k) % P.COULEURS.length], width: "9px", height: "9px" } }), clip.nom));
        e.dataset.id = clip.id; c.append(e);
        e.onpointerdown = ev => glisseMorceau(ev, e, clip, c);
        // sung parts (hatched)
        const m = plan()?.morceaux.find(z => z.id === clip.morceau);
        for (const [a, b] of m?.chante || []) {
          const ta = clip.debut + (a - clip.offset) / clip.vitesse, tb = clip.debut + (b - clip.offset) / clip.vitesse;
          const g = Math.max(ta, clip.debut), f2 = Math.min(tb, clip.debut + A.longueur(clip)); if (f2 > g) c.append(h("span", { className: "chante-zone", style: { left: x(g) + "px", width: x(f2 - g) + "px" } }));
        }
      }
      // a double call does not cut the song: it keeps running, silent, and comes back on the drop
      const parMorceau = new Map();
      for (const k of projet.clips.filter(k => k.piste === piste && k.categorie === "musiques" && k.role !== "pont")) {
        const cle = k.morceau || k.src; if (!parMorceau.has(cle)) parMorceau.set(cle, []); parMorceau.get(cle).push(k);
      }
      for (const [cle, ks] of parMorceau) {
        ks.sort((p, q) => p.debut - q.debut);
        for (let i = 1; i < ks.length; i++) {
          const p = ks[i - 1], q = ks[i], finP = p.debut + A.longueur(p), trou = q.debut - finP;
          const suite = Math.abs(q.offset - (p.offset + p.duree + trou * p.vitesse)) < 0.08; // same song, time kept running
          if (trou > 0.3 && suite) c.append(h("button", { className: "muet-zone", type: "button", style: { left: x(finP) + "px", width: x(trou) + "px" },
            title: "The song keeps playing here, muted for the double call", "aria-label": "Song muted for the double call", onclick: () => choisit({ type: "morceau", id: cle }) }, x(trou) > 52 ? h("span", {}, "muted") : null));
        }
      }
      rangee(titre, null, c, piste);
    }
    // voice + recalls
    const alertes = alertesPhrases();
    for (const [piste, titre, sous] of [["v", "Voice", personne()?.nom || ""], ["fx", "Recalls", "effects"]]) {
      const c = h("div", { className: "couloir " + (piste === "v" ? "voix" : "effets") });
      c.ondragover = e => e.preventDefault();
      c.ondrop = e => { e.preventDefault(); let item = null; try { item = JSON.parse(e.dataTransfer.getData("application/json")); } catch {} if (item) ajoutePhrase(item, (e.clientX - c.getBoundingClientRect().left) / d.zoom, piste); };
      for (const clip of projet.clips.filter(k => k.piste === piste)) c.append(puce(clip, alertes.get(clip.id)));
      rangee(titre, sous, c, piste);
    }
    poseEpingles();
    const tete = h("span", { className: "tete-lecture" }); pistes.append(tete); tetes.push(tete);
    requestAnimationFrame(dessine);
  }
  // drag a song clip sideways to move the song in time (snapped to its bars); a plain click puts the playhead there and selects it
  function glisseMorceau(ev, e, clip, couloir) {
    if (ev.button) return;
    const x0 = ev.clientX, idM = clip.morceau || clip.src, pl = plan(), k = pl ? pl.morceaux.findIndex(m => m.id === clip.morceau) : -1;
    const cal = k >= 0 ? cals()[k] : null, mobile = !!cal && !verrou;
    const debutM = Math.min(...projet.clips.filter(c => (c.morceau || c.src) === idM).map(c => c.debut));
    const suivent = mobile ? [...pistes.querySelectorAll(".clip-musique, .puce-voix")].filter(el => (projet.clips.find(c => c.id === el.dataset.id)?.debut ?? -1) >= debutM - 0.01) : [];
    const etiq = h("div", { style: { position: "fixed", zIndex: 50, pointerEvents: "none", background: "var(--encre)", color: "#fff", font: "600 12px Inter, sans-serif", padding: "4px 8px", borderRadius: "8px" } });
    let bouge = false, prevenu = false;
    const mesures = dx => Math.round(dx / d.zoom / cal.M);
    e.setPointerCapture(ev.pointerId);
    e.onpointermove = m => {
      const dx = m.clientX - x0; if (!bouge && Math.abs(dx) < 6) return; bouge = true;
      if (!mobile) { if (!prevenu && (!pl || verrou)) toast("Make an editable version to move songs."); prevenu = true; return; }
      suivent.forEach(el => el.style.transform = `translateX(${dx}px)`);
      const n = mesures(dx); etiq.textContent = (n > 0 ? "+" : n < 0 ? "−" : "") + Math.abs(n) + (Math.abs(n) === 1 ? " bar" : " bars");
      etiq.style.left = m.clientX + 14 + "px"; etiq.style.top = m.clientY - 30 + "px"; if (!etiq.isConnected) document.body.append(etiq);
    };
    e.onpointerup = e.onpointercancel = m => {
      e.onpointermove = e.onpointerup = e.onpointercancel = null; etiq.remove(); suivent.forEach(el => el.style.transform = "");
      if (!bouge) {
        if (m.type !== "pointerup") return;
        const jouait = !!A.enLecture(); d.tete = Math.max(0, Math.min(fin(), (m.clientX - couloir.getBoundingClientRect().left) / d.zoom));
        choisit({ type: "morceau", id: idM }); if (jouait) joue(d.tete); return;
      }
      if (mobile && m.type === "pointerup") deplaceMorceau(k, mesures(m.clientX - x0));
    };
  }
  function deplaceMorceau(k, n) {
    const pl = plan(), cs = cals(), cal = cs[k], m = cal.m, sens = v => v > 0 ? "later" : "earlier", s = v => Math.abs(v) + (Math.abs(v) === 1 ? " bar" : " bars");
    if (!n) return;
    if (k > 0) {
      const cp = cs[k - 1], p = cp.m, finMax = Math.floor((p.duree - p.drops[0]) / (240 / p.bpm));
      const sortie = Math.max(cp.entreeJouee + 8, Math.min(finMax, p.sortie + Math.round(n * cal.M / cp.M))), dp = sortie - p.sortie;
      if (!dp) return toast(`${p.nom} can't play ${n > 0 ? "longer" : "shorter"}: ${m.nom} stays where it is`);
      p.sortie = sortie;
      toast(`${m.nom} moved ${s(Math.round(dp * cp.M / cal.M))} ${sens(dp)}: ${p.nom} plays ${s(dp)} ${dp > 0 ? "longer" : "shorter"}`);
    } else if (pl.extras?.length) {
      const debut = Math.max(0, (pl.debut || 0) + n * cal.M), dt = debut - (pl.debut || 0);
      if (Math.abs(dt) < 1e-3) return toast(`${m.nom} already starts at 0:00`);
      pl.debut = +debut.toFixed(4); toast(`${m.nom} moved ${s(Math.round(dt / cal.M))} ${sens(dt)}`);
    } else {
      const entree = Math.max(P.barMin(m), Math.min(m.sortie - 8, m.entree - n)), de = m.entree - entree;
      if (!de) return toast(`${m.nom} can't start ${n > 0 ? "earlier" : "later"} in its file`);
      m.entree = entree; toast(`${m.nom} starts ${s(de)} ${de > 0 ? "earlier" : "later"} in its file: everything after moves ${s(de)} ${sens(de)}`);
    }
    recompile();
  }
  function cale(e, couloir) {
    const pose = ev => { d.tete = Math.max(0, Math.min(fin(), (ev.clientX - couloir.getBoundingClientRect().left) / d.zoom)); placeTete(); };
    const jouait = !!A.enLecture(); if (jouait) A.arrete(); pose(e);
    const bouge = ev => pose(ev), lache = () => { removeEventListener("pointermove", bouge); removeEventListener("pointerup", lache); if (jouait) joue(d.tete); majTransport(); };
    addEventListener("pointermove", bouge); addEventListener("pointerup", lache);
  }
  function puce(clip, alerte) {
    const ph = plan()?.phrases.find(p => p.id === clip.phrase), id = ph ? ph.id : clip.id;
    const choisi = d.choix?.type === "phrase" && d.choix.id === id;
    const fx = clip.fx || {}, av = fx.avant?.type && fx.avant.type !== "aucun" ? NOMS_AVANT[fx.avant.type] : null, ap = fx.apres?.type && fx.apres.type !== "aucun" ? NOMS_APRES[fx.apres.type] : null;
    const type = clip.role === "rappel" ? "recall" : ph ? { double: "double call", musique: "over the music", hache: "chopped word", intro: "intro", rappel: "recall" }[ph.type] : clip.piste === "fx" ? "effect" : "phrase";
    const e = h("button", { className: `puce-voix ${clip.piste === "fx" ? "effet" : ""} ${ph?.type === "double" ? "double" : ""} ${choisi ? "choisi" : ""}`, type: "button",
      style: { left: x(clip.debut) + "px", width: Math.max(clip.piste === "fx" ? 60 : 120, x(A.longueur(clip))) + "px" }, title: clip.nom },
      h("span", { className: "txt" }, `“${clip.nom.replace(/ \((rappel|recall)\)$/, "")}”`),
      clip.piste === "v" ? h("span", { className: "meta" }, [type, av && av + " →", ap && "→ " + ap].filter(Boolean).join(" · ")) : null,
      alerte ? h("span", { className: "alerte", title: alerte }) : null);
    e.dataset.id = clip.id;
    e.onpointerdown = ev => {
      if (ev.button) return; const x0 = ev.clientX, debut0 = clip.debut; let bouge = false;
      e.setPointerCapture(ev.pointerId);
      e.onpointermove = m => { const dx = m.clientX - x0; if (Math.abs(dx) > 3) bouge = true; if (bouge && !verrou && clip.role !== "rappel") e.style.left = x(Math.max(0, debut0 + dx / d.zoom)) + "px"; };
      e.onpointerup = m => {
        e.onpointermove = e.onpointerup = null;
        if (!bouge || verrou || clip.role === "rappel") { choisit({ type: "phrase", id }); return; }
        deplacePhrase(clip, ph, debut0 + (m.clientX - x0) / d.zoom, !m.altKey, debut0);
      };
    };
    return e;
  }
  function deplacePhrase(clip, ph, t, aimant, debut0 = clip.debut) {
    t = Math.max(0, t);
    if (ph) {
      const cal = [...cals()].reverse().find(k => t + P.MARGE >= k.debut - 0.01) || cals()[0]; if (!cal) return;
      const pos = (t + P.MARGE - cal.t0) / cal.M;
      if (ph.type === "double") { // the drop moves by as many bars as the chip was dragged (same direction)
        const avant = cals().find(k => k.m.id === ph.morceau) || cal, dropT = P.tMesure(avant, ph.mesure) + Math.round((t - debut0) / avant.M) * avant.M;
        const cible = [...cals()].reverse().find(k => dropT >= k.debut - 0.01) || cals()[0];
        ph.morceau = cible.m.id; ph.mesure = Math.round(P.mesureA(cible, dropT));
      }
      else { ph.morceau = cal.m.id; ph.mesure = Math.floor(pos + 1e-6); ph.temps = aimant ? Math.round((pos - ph.mesure) * 4) : (pos - ph.mesure) * 4; if (ph.temps >= 4) { ph.mesure++; ph.temps = 0; } }
      recompile();
    } else {
      const B = 60 / projet.bpm; clip.debut = +(aimant ? Math.round(t / B) * B : t).toFixed(4); valide();
    }
  }
  function dessine() {
    const v0 = defile.scrollLeft, v1 = v0 + defile.clientWidth, dpr = devicePixelRatio || 1;
    const prepare = (cv, a, b, hh) => { cv.style.left = a + "px"; cv.style.width = (b - a) + "px"; cv.width = Math.max(1, (b - a) * dpr); cv.height = hh * dpr; const g = cv.getContext("2d"); g.scale(dpr, dpr); return g; };
    const rc = pistes.querySelector(".regle canvas");
    if (rc) {
      const g = prepare(rc, v0, v1, 46); g.font = "11px Inter, sans-serif"; g.fillStyle = "#4a4a46"; g.strokeStyle = "#cfcfc8";
      for (let s = Math.floor(v0 / d.zoom / 10) * 10; x(s) < v1; s += 10) { const px = x(s) - v0; g.fillText(mmss(s), px + 3, 13); g.beginPath(); g.moveTo(px + .5, 0); g.lineTo(px + .5, 16); g.stroke(); }
      for (const cal of cals()) { // bar numbers counted from each song's drop
        let pas = 4; while (pas * cal.M * d.zoom < 34) pas *= 2;
        for (let m = Math.ceil(cal.entreeJouee / pas) * pas; m <= cal.m.sortie; m += pas) { const t = P.tMesure(cal, m), px = x(t) - v0; if (px < -40 || px > v1 - v0 + 40 || t < cal.debut - 0.01) continue; if (m === 0) continue; g.fillText((m > 0 ? "+" : "−") + Math.abs(m), px + 2, 40); g.fillRect(px, 30, 1, 14); }
      }
    }
    for (const e of pistes.querySelectorAll(".clip-musique")) {
      const clip = projet.clips.find(c => c.id === e.dataset.id), cv = e.querySelector("canvas"); if (!clip) continue;
      const gauche = x(clip.debut), large = x(A.longueur(clip)), a = Math.max(0, v0 - gauche - ENTETE), b = Math.min(large, v1 - gauche);
      if (b <= a) { cv.style.width = "0"; continue; }
      const g = prepare(cv, Math.floor(a), Math.ceil(b), 82), pk = A.cretes.get(clip.src), base = Math.floor(a), n = Math.ceil(b) - base, mi = 47;
      if (!pk) { A.tampon(clip.src).then(() => requestAnimationFrame(dessine)).catch(() => {}); g.fillStyle = "#8a8a84"; g.font = "11px Inter"; g.fillText("loading…", 8, 50); continue; }
      g.fillStyle = "rgba(10,10,10,.62)";
      for (let i = 0; i < n; i += 3) {
        const t0 = clip.offset + (base + i) / d.zoom * clip.vitesse, t1 = clip.offset + (base + i + 3) / d.zoom * clip.vitesse;
        let m = 0; for (let j = Math.floor(t0 * A.CRETES_S); j < Math.floor(t1 * A.CRETES_S) && j < pk.length; j++) m = Math.max(m, pk[j]);
        const tt = clip.debut + (base + i) / d.zoom, f = Math.min(1, clip.fonduEntree > 0 ? (tt - clip.debut) / clip.fonduEntree : 1, clip.fonduSortie > 0 ? (clip.debut + A.longueur(clip) - tt) / clip.fonduSortie : 1);
        let k = 1; for (const [c0, c1, fa] of clip.creux || []) if (tt >= c0 && tt <= c1) k = fa;
        const hh = Math.max(0.5, Math.min(30, m * clip.gain * f * k * 34)); g.fillRect(i, mi - hh, 2, 2 * hh);
      }
    }
    const tv = vue.querySelector(".cadre"); if (tv) placeCadre(tv);
  }
  let trame = 0; defile.onscroll = () => { cancelAnimationFrame(trame); trame = requestAnimationFrame(dessine); };
  defile.addEventListener("wheel", e => { if (e.ctrlKey || e.metaKey) { e.preventDefault(); const z = Math.max(2, Math.min(80, d.zoom * (e.deltaY < 0 ? 1.15 : 0.87))); const c = x(d.tete) - defile.scrollLeft; d.zoom = z; memo.set("dj.zoom", z); renduPistes(); defile.scrollLeft = x(d.tete) - c; placeTete(); } }, { passive: false });
  if (window.ResizeObserver) { const ro = new ResizeObserver(() => requestAnimationFrame(dessine)); ro.observe(defile); nettoyage.push(() => ro.disconnect()); }
  const surTaille = () => requestAnimationFrame(dessine); addEventListener("resize", surTaille); nettoyage.push(() => removeEventListener("resize", surTaille));

  // problems shown in place: phrase over singing, too long, overlaps
  function alertesPhrases() {
    const res = new Map(), voix = projet.clips.filter(c => c.piste === "v").sort((a, b) => a.debut - b.debut);
    voix.forEach((c, k) => {
      const L = A.longueur(c), msgs = [];
      if (L > 3.5 && c.role !== "rappel") msgs.push("over 3.5 s: it runs over the bar");
      if (k && voix[k - 1].debut + A.longueur(voix[k - 1]) > c.debut + 0.05) msgs.push("overlaps the phrase before");
      if (c.gain > 4) msgs.push("weak source (gain over 4), may hiss");
      for (const m of plan()?.morceaux || []) {
        const cal = cals().find(z => z.m.id === m.id); if (!cal || !m.chante) continue;
        const a = m.drops[0] + (c.debut - cal.t0) / cal.M * (240 / m.bpm), b = a + L * cal.vitesse;
        if (c.debut >= cal.debut && c.debut <= cal.fin && m.chante.some(([x0, x1]) => b > x0 + 0.2 && a < x1 - 0.2) && plan()?.phrases.find(p => p.id === c.phrase)?.type !== "double") msgs.push("over the singing");
      }
      if (msgs.length) res.set(c.id, msgs.join(" · "));
    });
    return res;
  }

  // ---------- selection + sheets
  // selecting reopens the sheet; closing it (× or Esc) only hides it: the clip stays selected, arrows still move it
  function choisit(c) { d.choix = c; if (c) d.ficheFermee = false; rendu(); }
  const fermeFiche = () => { d.ficheFermee = true; renduFiche(); };
  let replie = 0;
  function montreFiche(ouverte) { // the sheet slides its width away, the timeline takes the room (spring easing, none if reduced motion)
    clearTimeout(replie);
    if (ouverte) { if (fiche.hidden) { fiche.hidden = false; fiche.classList.add("repliee"); void fiche.offsetWidth; } fiche.classList.remove("repliee"); return; }
    if (fiche.hidden) return;
    fiche.classList.add("repliee");
    const lent = !matchMedia("(prefers-reduced-motion: reduce)").matches;
    replie = setTimeout(() => { if (fiche.classList.contains("repliee")) fiche.hidden = true; }, lent ? 420 : 0);
  }
  function renduFiche() {
    const ouverte = !!d.choix && !d.ficheFermee; montreFiche(ouverte); if (!ouverte) return;
    const fermer = h("button", { className: "fermer", type: "button", "aria-label": "Close the panel (Esc)", title: "Close (Esc) · the clip stays selected", onclick: fermeFiche }, ico("croix"));
    if (d.choix.type === "transition") ficheTransition(fermer);
    else if (d.choix.type === "morceau") ficheMorceau(fermer);
    else ftPhrase(fermer);
  }
  function ficheTransition(fermer) {
    const pl = plan(), i = d.choix.i, t = pl.transitions[i], a = pl.morceaux[i], b = pl.morceaux[i + 1], cs = cals(), f = P.fenetreTransition(pl, cs, i);
    const ecart = Math.abs(b.bpm - cs[i].bpmJoue) / cs[i].bpmJoue, tropLoin = ecart > P.ECART_MAX, M = cs[i].M;
    const change = o => { Object.assign(t, o); recompile(); };
    const mesF = 240 / b.bpm, candidats = [-32, -24, -16, -8, -4, 8, 16].filter(m => b.drops[0] + m * mesF > 0 && b.drops[0] + (m + t.longueur) * mesF < b.duree);
    fiche.replaceChildren(
      h("div", { className: "haut" }, h("span", { className: "doux petit" }, `Transition ${i + 1} of ${pl.transitions.length} · at ${mmss(f.debut)}`), fermer),
      h("h2", { className: "grand" }, `${a.nom} → ${b.nom}`),
      h("div", { className: "segment", role: "group", "aria-label": "Kind" },
        h("button", { type: "button", "aria-pressed": String(t.type === "boucle"), disabled: tropLoin, title: tropLoin ? "Tempos too far apart to overlap" : "", onclick: () => change({ type: "boucle" }) }, "Loop entry"),
        h("button", { type: "button", "aria-pressed": String(t.type === "echo"), onclick: () => { b.entree = Math.max(0, b.entree); change({ type: "echo" }); } }, "Echo out"),
        h("button", { type: "button", "aria-pressed": String(t.type === "fondu"), onclick: () => change({ type: "fondu" }) }, "Long fade")),
      h("p", { className: "doux petit" }, t.type === "boucle" ? `${b.nom} rises little by little in a 2-bar loop, ${a.nom} dies down over the same bars, then ${b.nom} leaves the loop and goes on.`
        : t.type === "echo" ? `${a.nom}'s last beat leaves in echo and ${b.nom} lands on its drop.` : t.type === "croise" ? `Crossfade kept from Claude's script: ${b.nom} comes in over ${t.mesures} bars. Pick one of the three kinds to change it.` : `${a.nom} fades out over 15 s, then ${b.nom} starts.`),
      t.type !== "fondu" ? h("div", { className: "champ" }, "Length", h("div", { className: "pilules" }, [4, 6, 8].map(n => h("button", { className: "pilule", type: "button", "aria-pressed": String(t.mesures === n), onclick: () => change({ mesures: n }) }, `${n} bars · ${(n * M).toFixed(1)} s`)))) : null,
      t.type !== "fondu" ? h("span", { className: "doux petit" }, "Never longer than 8 bars: a loop that turns 25–30 s was a “catastrophe”.") : null,
      t.type === "boucle" ? h("div", { className: "champ" }, `Which 2 bars of ${b.nom} loop`, h("div", { className: "passages" }, candidats.map(m => {
        const jouer = h("span", { className: "btn rond", style: { minHeight: "40px", width: "40px" } }, ico("play", 14));
        const btn = h("button", { className: "passage", type: "button", "aria-pressed": String(t.boucle === m), onclick: e => {
          if (e.target.closest(".btn")) { A.ecoute(b.src, { debut: b.drops[0] + m * mesF, duree: t.longueur * mesF * 2 }); return; }
          change({ boucle: m });
        } }, jouer, h("span", {}, `Bars ${m} → ${m + t.longueur}`, h("small", {}, m >= 0 ? "from the drop: gives the drop away" : m >= -8 ? "the build-up" : "a calm passage before the drop")));
        return btn;
      }))) : null,
      h("dl", {}, h("dt", {}, "Tempo gap"), h("dd", {}, `${(ecart * 100).toFixed(1)} % · ${Math.round(cs[i].bpmJoue)} → ${Math.round(b.bpm)}`),
        h("dt", {}, a.nom), h("dd", {}, `leaves at bar ${a.sortie}`),
        h("dt", {}, b.nom), h("dd", {}, t.type === "boucle" ? `continues from bar ${t.boucle + t.longueur}` : `starts at bar ${t.type === "echo" ? Math.max(0, b.entree) : b.entree}`)),
      tropLoin ? h("div", { className: "bandeau" }, h("span", { className: "alerte" }), h("span", {}, `${(ecart * 100).toFixed(0)} % apart: overlapping would force the tempo. Long fade chosen.`), h("span")) : null,
      h("div", { className: "pilules" },
        h("button", { className: "btn", type: "button", onclick: () => { A.arrete(); d.tete = Math.max(0, f.debut - 8 * M); const jusqua = f.fin + 8 * M; joue(d.tete, { jusqua }); } }, "Listen to this transition")),
      h("div", { className: "sep" }, h("h3", {}, "Not offered, on purpose"), h("span", { className: "doux petit" }, "Stop then start · drum rolls · ping-pong between songs · volume rising by steps · tempo coming back by steps.")),
      h("div", { className: "sep" }, h("span", { className: "doux petit" }, `${pl.transitions.filter(z => z.type === "boucle").length} of ${pl.transitions.length} transitions are loop entries` + (pl.transitions.filter(z => z.type === "boucle").length * 2 < pl.transitions.length ? " · fewer than half" : ""))));
  }
  function ficheMorceau(fermer) {
    const pl = plan(), m = pl?.morceaux.find(z => z.id === d.choix.id);
    if (!m) {
      const s = lu.morceaux.find(z => z.id === d.choix.id);
      fiche.replaceChildren(h("div", { className: "haut" }, h("span", { className: "doux petit" }, "Song"), fermer), h("h2", { className: "grand" }, s?.nom || d.choix.id),
        h("p", { className: "doux" }, "This mix was written by Claude's script. Make an editable version to change its songs."), h("button", { className: "btn noir", type: "button", onclick: versionEditable }, "Make an editable version"));
      return;
    }
    const k = pl.morceaux.indexOf(m), cal = cals()[k], joueS = (m.sortie - cal.entreeJouee) * cal.M;
    const change = o => { Object.assign(m, o); recompile(); };
    const pas = (cle, delta) => h("button", { className: "btn mini", type: "button", onclick: () => change({ [cle]: m[cle] + delta }) }, (delta > 0 ? "+" : "−") + Math.abs(delta));
    const recherche = h("input", { type: "search", placeholder: "Search a title…", "aria-label": "Search the library" });
    const resultats = h("ul", { className: "liste" });
    const majRes = () => resultats.replaceChildren(...biblio.filter(b => b.bpm && b.src !== m.src && norm(b.nom).includes(norm(recherche.value))).slice(0, 6).map(b => {
      const e = Math.abs(b.bpm - cal.bpmJoue) / cal.bpmJoue;
      return h("li", {}, h("button", { className: "btn plat", type: "button", style: { width: "100%", justifyContent: "space-between" }, onclick: () => {
        const n = P.nouveauMorceau(b); const ancien = { ...m }; Object.assign(m, { ...n, id: m.id });
        const hors = pl.phrases.filter(p => p.morceau === m.id && (p.mesure < m.entree || p.mesure > m.sortie));
        toast(`${ancien.nom} → ${m.nom}` + (hors.length ? ` · ${hors.length} phrase(s) to place again` : "")); recompile();
      } }, b.nom, h("span", { className: "doux num" }, `${Math.round(b.bpm)} · ${e > P.ECART_MAX ? "long fade only" : (e * 100).toFixed(1) + " %"}`)));
    }));
    recherche.oninput = majRes; majRes();
    const ecart = k ? Math.abs(m.bpm - cals()[k - 1].bpmJoue) / cals()[k - 1].bpmJoue : 0;
    fiche.replaceChildren(
      h("div", { className: "haut" }, h("span", { className: "doux petit" }, `Song ${k + 1} of ${pl.morceaux.length} · deck ${cal.piste.toUpperCase()}`), fermer),
      h("h2", { className: "grand" }, m.nom),
      h("span", { className: "doux" }, [`${Math.round(m.bpm)} BPM`, m.tonalite, m.chante ? `sung · ${Math.round(P.partChantee(m) * 100)} %` : "sung parts not analysed"].filter(Boolean).join(" · ")),
      ondeFichier(m.src, m.drops, 64),
      h("div", { className: "champ" }, "What part plays",
        h("div", { className: "entete" }, h("span", {}, "In ", h("b", {}, `bar ${cal.entreeJouee}`)), h("span", { className: "pilules" }, pas("entree", -4), pas("entree", 4))),
        h("div", { className: "entete" }, h("span", {}, "Out ", h("b", {}, `bar ${m.sortie}`)), h("span", { className: "pilules" }, pas("sortie", -4), pas("sortie", 4)))),
      h("p", { className: "num", style: { fontWeight: 600 } }, `${dureeTxt(joueS)} played `, h("span", { className: "doux", style: { fontWeight: 400 } }, "· aim ~2 min, never under 1 min 30")),
      joueS < 90 ? h("div", { className: "bandeau" }, h("span", { className: "alerte" }), h("span", {}, "Under 1 min 30: let the song play, with its drops."), h("span")) : null,
      h("div", { className: "champ" }, "Tempo", h("div", { className: "segment" },
        h("button", { type: "button", "aria-pressed": String(m.tempo === "propre"), onclick: () => change({ tempo: "propre" }) }, `Own tempo · ${Math.round(m.bpm)}`),
        h("button", { type: "button", "aria-pressed": String(m.tempo !== "propre"), disabled: ecart > P.ECART_MAX, onclick: () => change({ tempo: "mix" }) }, k ? `Match the mix · ${Math.round(cals()[k - 1].bpmJoue)}` : "Match the mix")),
        h("span", { className: "doux petit" }, m.chante && P.partChantee(m) > 0.3 ? "A sung song keeps its own tempo by default: stretching a voice sounds wrong." : "Playing faster or slower changes the pitch slightly, like a turntable.")),
      h("label", { className: "champ" }, `Volume · ${Math.round(m.gain * 100)} %`, h("input", { type: "range", min: 0, max: 1.5, step: 0.05, value: m.gain, onchange: e => change({ gain: +e.target.value }) })),
      h("div", { className: "pilules" }, h("button", { className: "btn", type: "button", onclick: () => { d.tete = cal.debut; joue(d.tete); } }, "Listen from its start"),
        h("button", { className: "btn", type: "button", disabled: pl.morceaux.length < 3, onclick: () => {
          pl.phrases = pl.phrases.filter(p => p.morceau !== m.id); pl.morceaux.splice(k, 1);
          pl.transitions = pl.morceaux.slice(1).map((_, i) => pl.transitions[i] && i < k - 1 ? pl.transitions[i] : P.nouvelleTransition(pl, i)); d.choix = null; recompile();
        } }, "Remove from the mix")),
      h("div", { className: "sep" }, h("h3", {}, "Swap for another song"), recherche, resultats,
        h("span", { className: "doux petit" }, "Transitions on both sides are redone. Its phrases stay where their bars still exist.")));
  }
  function ftPhrase(fermer) {
    const pl = plan(), ph = pl?.phrases.find(p => p.id === d.choix.id);
    const clip = ph ? projet.clips.find(c => c.phrase === ph.id && c.role !== "rappel") : projet.clips.find(c => c.id === d.choix.id);
    if (!clip) { d.choix = null; fiche.hidden = true; return; }
    const B = 60 / projet.bpm;
    const fxDe = () => ph ? { avant: ph.avant, apres: ph.apres } : { avant: clip.fx.avant || { type: "aucun", temps: 2 }, apres: clip.fx.apres || (clip.fx.echo ? { type: "echo", temps: clip.fx.echoTemps } : { type: "aucun", temps: 0.75 }) };
    const ef = fxDe();
    const changeFx = (cote, o) => {
      const v = { ...ef[cote], ...o };
      if (ph) { ph[cote] = v; recompile(); }
      else { clip.fx[cote] = v; if (cote === "apres") Object.assign(clip.fx, v.type === "echo" ? { echo: true, echoTemps: v.temps } : { echo: false }); valide(); }
    };
    const change = o => { Object.assign(ph, o); recompile(); };
    const texte = (ph?.texte || clip.nom).replace(/ \((rappel|recall)\)$/, "");
    const mots = h("p", { className: "mots" }, `“${texte}”`);
    const coupe = h("div", { className: "champ", hidden: true });
    if (ph) api("/api/mots?src=" + encodeURIComponent(ph.src)).then(liste => {
      if (!Array.isArray(liste) || !liste.length) return;
      // keep only some words of the phrase: from word X to word Y
      const iDe = ph.de == null ? 0 : Math.max(0, liste.findIndex(w => w.debut >= ph.de - 0.05));
      let iA = ph.a == null ? liste.length - 1 : liste.length - 1; if (ph.a != null) { const k = liste.findIndex(w => w.fin >= ph.a - 0.05); if (k >= 0) iA = k; }
      const choix = (val, surChange) => h("select", { onchange: e => surChange(+e.target.value) }, liste.map((w, k) => h("option", { value: k, selected: k === val }, `${k + 1}. ${w.mot}`)));
      const applique = (x, y) => { if (y < x) [x, y] = [y, x]; const tout = x === 0 && y === liste.length - 1;
        change({ de: tout ? null : liste[x].debut, a: tout ? null : liste[y].fin, texte: liste.slice(x, y + 1).map(w => w.mot).join(" ").replace(/[.,!?;:]+$/, ""), mot: null, mot2: null, rappel: 0 }); };
      coupe.hidden = false;
      coupe.replaceChildren("Only some of its words", h("div", { className: "pilules", style: { alignItems: "center" } },
        choix(iDe, x => applique(x, iA)), h("span", { className: "doux" }, "to"), choix(iA, y => applique(iDe, y)),
        ph.de != null ? h("button", { className: "btn mini", type: "button", onclick: () => change({ de: null, a: null, texte: liste.map(w => w.mot).join(" ").replace(/[.,!?;:]+$/, "") }) }, "Whole phrase") : null));
      if (ph.type === "musique") return;
      mots.replaceChildren("“", ...liste.flatMap((w, k) => [h("button", { type: "button", "aria-pressed": String(ph.mot2 != null && Math.abs(w.debut - ph.mot2) < 0.03 || ph.rappel !== 3 && ph.mot != null && Math.abs(w.debut - ph.mot) < 0.03),
        onclick: () => { const prec = liste[Math.max(0, k - 1)]; change(ph.type === "hache" ? { mot: w.debut } : { mot: ph.rappel === 3 ? prec.debut : w.debut, mot2: w.debut, rappel: ph.rappel || 1 }); } }, w.mot), " "]), "”");
    }).catch(() => mots.after(h("span", { className: "doux petit" }, "Word timing not ready yet.")));
    const dropsListe = lu.drops.map((z, k) => ({ k, t: z.t, nom: lu.morceaux.find(m => m.id === z.morceau)?.nom || "" }));
    const prisDrop = new Set((pl?.phrases || []).filter(p => p.type === "double" && p.id !== ph?.id).map(p => { const c = cals().find(z => z.m.id === p.morceau); return c ? Math.round(P.tMesure(c, p.mesure)) : null; }));
    const kids = [h("div", { className: "haut" }, h("span", { className: "doux petit" }, `Phrase · ${mmss(clip.debut)}`), fermer), mots, coupe];
    if (ph) {
      kids.push(h("span", { className: "doux petit" }, ph.type === "musique" ? "" : ph.type === "hache" ? "Click the word to chop." : "Click a word to make it the one recalled after the drop."),
        h("div", { className: "segment", role: "group", "aria-label": "Kind" },
          h("button", { type: "button", "aria-pressed": String(ph.type === "musique"), onclick: () => change({ type: "musique" }) }, "Over the music"),
          h("button", { type: "button", "aria-pressed": String(ph.type === "double"), onclick: () => { const cal = cals().find(c => c.m.id === ph.morceau); change({ type: "double", mesure: Math.ceil(ph.mesure / 4) * 4 || 0 }); void cal; } }, "Double call"),
          h("button", { type: "button", "aria-pressed": String(ph.type === "hache"), onclick: () => change({ type: "hache" }) }, "Chopped word"),
          h("button", { type: "button", "aria-pressed": String(ph.type === "rappel"), onclick: () => change({ type: "rappel" }) }, "Recall")));
      if (ph.type === "double") {
        const s = ph.souffle ?? 2, deroule = h("div", { className: "deroule", style: { gridTemplateColumns: "1.6fr .7fr 1.9fr 1fr 1.2fr" + (ph.rappel ? " 1.4fr".repeat(ph.rappel === 3 ? 2 : 1) : "") } },
          h("span", { className: "mus" }, h("em", {}, "music")), h("span", { className: "ech" }, "echo"), h("span", { className: "phr" }, "phrase"), h("span", { className: "souf" }, `breath ${(s * B).toFixed(1)} s`), h("span", { className: "drp" }, "DROP"),
          ph.rappel ? h("span", { className: "mus" }, h("em", {}, "recall")) : null, ph.rappel === 3 ? h("span", { className: "mus" }, h("em", {}, "word")) : null);
        kids.push(h("div", { className: "champ" }, "How it sounds", deroule),
          h("label", { className: "champ" }, "On which drop", h("select", { onchange: e => { const z = dropsListe[+e.target.value]; const cal = [...cals()].reverse().find(c => z.t >= c.debut - 0.5) || cals()[0]; change({ morceau: cal.m.id, mesure: Math.round((z.t - cal.t0) / cal.M) }); } },
            dropsListe.map(z => { const cal = cals().find(c => c.m.id === ph.morceau), ici = cal && Math.abs(P.tMesure(cal, ph.mesure) - z.t) < 0.5;
              return h("option", { value: z.k, selected: ici }, `Drop ${z.k + 1} · ${z.nom.slice(0, 24)} · ${mmss(z.t)}${!ici && prisDrop.has(Math.round(z.t)) ? " (taken)" : ""}`); }))),
          h("label", { className: "champ" }, "Recall", h("select", { onchange: e => change({ rappel: +e.target.value }) },
            [[0, "None"], [1, "Once · the word"], [3, "Three times · phrase, end, word"]].map(([v, t]) => h("option", { value: v, selected: (ph.rappel || 0) === v }, t)))),
          ph.rappel && ph.mot == null ? h("span", { className: "doux petit" }, "Pick the word above to hear the recall.") : null,
          h("button", { className: "btn", type: "button", onclick: () => { // a free recall of this phrase, 2 bars after its drop, editable on its own
            const r = P.nouvellePhrase({ src: ph.src, texte: ph.texte, de: ph.mot ?? ph.de, a: ph.a }, ph.morceau, ph.mesure + 2, "rappel");
            pl.phrases.push(r); d.choix = { type: "phrase", id: r.id }; toast("Recall added 2 bars after the drop: drag it or trim its words"); recompile(); } }, "+ Recall after the drop"),
          h("label", { className: "champ" }, "Breath before the drop", h("select", { onchange: e => change({ souffle: +e.target.value }) },
            [[1, "1 beat"], [2, "2 beats · about 1 s (usual)"], [3, "3 beats"]].map(([v, t]) => h("option", { value: v, selected: s === v }, `${t}`)))));
      } else {
        const libres = P.placesLibres(pl, cals(), ph.id).slice(0, 6);
        kids.push(h("div", { className: "champ" }, "Where", h("div", { className: "entete" }, h("span", {}, `${pl.morceaux.find(m => m.id === ph.morceau)?.nom.slice(0, 26)} · bar ${ph.mesure}${ph.temps ? ` beat ${Math.round(ph.temps) + 1}` : ""}`),
          h("span", { className: "pilules" }, h("button", { className: "btn mini", type: "button", onclick: () => change({ mesure: ph.mesure - 1 }) }, "−1 bar"), h("button", { className: "btn mini", type: "button", onclick: () => change({ mesure: ph.mesure + 1 }) }, "+1 bar")))),
          libres.length ? h("div", { className: "champ" }, "Free spots", h("div", { className: "pilules" }, libres.map(l => h("button", { className: "pilule", type: "button", onclick: () => change({ morceau: l.morceau, mesure: l.mesure, temps: 0 }) }, `${l.nom.slice(0, 14)} · bar ${l.mesure} · ${mmss(l.t)}`)))) : null,
          h("span", { className: "doux petit" }, ph.type === "musique" ? "Music ducked to 45 % under the voice, voice ×1.4. Spots where someone sings are never offered." : ph.type === "rappel" ? "A recall: big echo, voice brighter, music lowered to 70 % under it. Use “Only some of its words” to keep just the word." : "The phrase stops after the chosen word, one beat of silence, then the rest."));
      }
    } else kids.push(h("p", { className: "doux petit" }, clip.role === "rappel" ? "A recall: change it from its phrase." : "This mix was written by Claude's script: you can move this phrase and set its effects. Make an editable version to change its kind."));
    // effects before / after
    const pills = (cote, liste, noms) => h("div", { className: "pilules" }, liste.map(t => h("button", { className: "pilule", type: "button", "aria-pressed": String(ef[cote].type === t), onclick: () => changeFx(cote, { type: t }) }, noms[t])));
    kids.push(h("div", { className: "sep" }, h("h3", {}, "Voice effects"), h("span", { className: "doux petit" }, "One effect before, one after. Tails stop at the drop: the 1 s breath stays."),
      h("div", { className: "champ" }, "Before the phrase", pills("avant", ["aucun", "swell", "filtre", "riser", "begaie"], NOMS_AVANT),
        ef.avant.type !== "aucun" ? h("select", { "aria-label": "Length", onchange: e => changeFx("avant", { temps: +e.target.value }) }, [[1, "1 beat"], [2, "2 beats"], [4, "1 bar"]].map(([v, t]) => h("option", { value: v, selected: ef.avant.temps === v }, t))) : null),
      h("div", { className: "champ" }, "After the phrase", pills("apres", ["aucun", "echo", "reverb", "lancer", "begaie", "telephone"], NOMS_APRES),
        ["echo", "telephone"].includes(ef.apres.type) ? h("select", { "aria-label": "Echo every", onchange: e => changeFx("apres", { temps: +e.target.value }) }, [[0.25, "¼ beat"], [0.5, "½ beat"], [0.75, "¾ beat"], [1, "1 beat"]].map(([v, t]) => h("option", { value: v, selected: ef.apres.temps === v }, `Echo every ${t}`))) : null),
      ph ? h("button", { className: "btn mini", type: "button", onclick: () => { pl.phrases.filter(p => p.type === ph.type).forEach(p => { p.avant = { ...ph.avant }; p.apres = { ...ph.apres }; }); toast("Effects copied to every phrase of this kind"); recompile(); } },
        `Apply to every ${ph.type === "double" ? "double call" : ph.type === "hache" ? "chopped word" : "phrase over the music"}`) : null));
    const avD = ef.avant.type !== "aucun" ? ef.avant.temps * B : 0;
    kids.push(h("div", { className: "pilules" },
      h("button", { className: "btn vif", type: "button", onclick: () => { const solo = { ...projet, pistes: projet.pistes.map(p => ({ ...p, muet: p.id === "a" || p.id === "b" })) }; A.joue(solo, Math.max(0, clip.debut - avD - 0.2), { jusqua: clip.debut + A.longueur(clip) + 2.5, surErreur: toast }); } }, "Phrase alone"),
      h("button", { className: "btn", type: "button", onclick: () => { const M = 240 / P.BPM; d.tete = Math.max(0, clip.debut - 2 * M); joue(d.tete, { jusqua: clip.debut + A.longueur(clip) + 3 * M }); } }, "Listen in the mix"),
      h("button", { className: "btn plat", type: "button", title: "⌘C", onclick: () => copie() }, "Copy"),
      h("button", { className: "btn plat", type: "button", title: "⌘V · at the playhead", onclick: () => colle() }, "Paste"),
      ph ? h("button", { className: "btn plat", type: "button", title: "⌘D", onclick: duplique }, "Duplicate") : null,
      !verrou ? h("button", { className: "btn plat", type: "button", onclick: () => { if (ph) { pl.phrases = pl.phrases.filter(p => p.id !== ph.id); d.choix = null; recompile(); } else { projet.clips = projet.clips.filter(c => c.id !== clip.id); d.choix = null; valide(); } } }, "Remove") : null));
    fiche.replaceChildren(...kids);
  }

  // ---------- phrase library: whole phrases or single words, from any person; drag onto the voice lane or + at the playhead
  const motsParPersonne = new Map();
  // reglages (a paste): the copied phrase's settings are kept; where it lands still follows the deck's rules (near a drop = double call…)
  function ajoutePhrase(item, t, piste = "v", reglages = null) {
    const pl = plan(); if (!pl || verrou) return refuseAjout();
    if (!item?.src) return;
    const cal = [...cals()].reverse().find(k => t >= k.debut - 0.01) || cals()[0];
    const garde = ph => { if (!reglages) return ph; const r = reglages;
      Object.assign(ph, { gain: r.gain ?? 1, avant: { ...(r.avant || ph.avant) }, apres: { ...(r.apres || ph.apres) } });
      if (ph.type === "double" && r.type === "double") Object.assign(ph, { souffle: r.souffle ?? 2, rappel: r.rappel ?? ph.rappel, mot: r.mot ?? ph.mot, mot2: r.mot2 ?? ph.mot2 });
      if (ph.type === "musique" && r.type === "hache" && r.mot != null) Object.assign(ph, { type: "hache", mot: r.mot });
      return ph; };
    const deja = item.de == null && pl.phrases.some(x => x.src === item.src && x.de == null);
    const dit = (ph, txt) => toast(reglages ? `Pasted “${item.texte}” · ${{ double: "double call", musique: "over the music", hache: "chopped word", rappel: "recall" }[ph.type]}` + (deja ? " · already used in this mix" : "") + " · ⌘Z to undo" : txt);
    if (piste === "fx") { // dropped on the recalls lane = a recall, exactly where it was dropped
      const pos = P.mesureA(cal, t), mes = Math.floor(pos), ph = garde(P.nouvellePhrase(item, cal.m.id, mes, "rappel"));
      ph.temps = Math.max(0, Math.min(3, Math.round((pos - mes) * 4)));
      pl.phrases.push(ph); d.choix = { type: "phrase", id: ph.id }; dit(ph, `Recall “${item.texte}” added`); return recompile();
    }
    const pres = item.de == null && lu.drops.find(z => Math.abs(z.t - t) < 3);
    const pos = P.mesureA(cal, t), mes = Math.floor(pos);
    const ph = garde(pres ? P.nouvellePhrase(item, cal.m.id, Math.round(P.mesureA(cal, pres.t)), "double") : P.nouvellePhrase(item, cal.m.id, mes, "musique"));
    if (!pres) ph.temps = Math.max(0, Math.min(3, Math.round((pos - mes) * 4)));
    if (reglages) dit(ph); else if (deja) toast("Already used in this mix: the same phrase twice is avoided");
    pl.phrases.push(ph); d.choix = { type: "phrase", id: ph.id }; return recompile();
  }

  // ---------- add a song from the library right after the song under the playhead (same defaults as "Build the mix")
  function ajouteMorceau(b) {
    const pl = plan(); if (!pl || verrou) return refuseAjout();
    if (!b?.bpm) return;
    const cs = cals(); let k = -1; cs.forEach((c, i) => { if (d.tete >= c.debut - 0.01) k = i; }); if (k < 0) k = 0;
    const m = P.nouveauMorceau(b), avant = pl.morceaux[k], apres = pl.morceaux[k + 1], anciennes = pl.transitions;
    pl.morceaux.splice(k + 1, 0, m);
    // transitions before and after the new song are new; every other one is kept; phrases stay on their song and bar
    pl.transitions = pl.morceaux.slice(1).map((_, i) => i < k ? anciennes[i] : i > k + 1 ? anciennes[i - 1] : P.nouvelleTransition(pl, i));
    d.choix = { type: "morceau", id: m.id };
    toast(`${m.nom} added after ${avant.nom}` + (apres ? `, before ${apres.nom}` : "") + " · transitions set · ⌘Z to undo");
    return recompile();
  }

  // ---------- copy / paste: an in-app clipboard (localStorage), so a phrase goes from one mix to another; the file path is enough
  const CLE_PP = "dj.pressePapier";
  const surSelection = () => { // the selected clip as a clipboard entry: { item, reglages, piste }
    if (d.choix?.type !== "phrase") return null;
    const ph = plan()?.phrases.find(p => p.id === d.choix.id), clip = projet.clips.find(c => c.id === d.choix.id) || (ph && projet.clips.find(c => c.phrase === ph.id && c.role !== "rappel"));
    if (ph) { const { id, morceau, mesure, temps, ...r } = ph; return { item: { src: ph.src, texte: ph.texte, de: ph.de ?? null, a: ph.a ?? null, mot: ph.mot != null ? { debut: ph.mot } : null }, reglages: r, piste: ph.type === "rappel" ? "fx" : "v" }; }
    if (!clip) return null;
    const rappel = clip.role === "rappel" || /\((rappel|recall)\)$/.test(clip.nom), texte = clip.nom.replace(/ \((rappel|recall)\)$/, "");
    const fx = clip.fx || {}, avant = fx.avant || { type: "aucun", temps: 2 }, apres = fx.apres || (fx.echo ? { type: "echo", temps: fx.echoTemps } : { type: "aucun", temps: 0.75 });
    return { item: { src: clip.src, texte, de: rappel ? clip.offset : null, a: null }, reglages: { type: rappel ? "rappel" : "musique", gain: 1, avant, apres }, piste: rappel ? "fx" : "v" };
  };
  function copie(entree = surSelection()) {
    if (!entree) return toast("Select a phrase or a recall to copy it.");
    memo.set(CLE_PP, { ...entree, mix: projet.nom }); toast(`Copied “${entree.item.texte}” · ⌘V to paste at the playhead`); return true;
  }
  function colle(t = d.tete, e = memo.get(CLE_PP)) {
    if (d.modeCom) modeCom(false);
    if (e?.morceau) { const b = biblio.find(x => x.src === e.morceau); if (!b) return toast("This song is no longer in your music."); return (dansMix(b) ? toast(`${b.nom} is already in this mix.`) : ajouteMorceau(b)); }
    if (!e?.item?.src) return toast("Nothing copied yet: select a phrase and press ⌘C.");
    return ajoutePhrase(e.item, t, e.piste || "v", e.reglages || {});
  }
  function coupe() {
    if (!plan() || verrou) return refuseAjout();
    const e = surSelection(); if (!e) return toast("Select a phrase to cut it.");
    const ph = plan().phrases.find(p => p.id === d.choix.id);
    if (!ph && projet.clips.find(c => c.id === d.choix.id)?.role === "rappel") return toast("A recall: change it from its phrase.");
    memo.set(CLE_PP, { ...e, mix: projet.nom }); supprimeChoix(); toast(`Cut “${e.item.texte}” · ⌘V to paste at the playhead · ⌘Z to undo`);
  }
  function duplique() { // one bar after the original; a double call goes to the next drop
    if (!plan() || verrou) return refuseAjout();
    const e = surSelection(), ph = d.choix && plan().phrases.find(p => p.id === d.choix.id); if (!e || !ph) return toast("Select a phrase to duplicate it.");
    const cal = cals().find(c => c.m.id === ph.morceau); if (!cal) return;
    if (ph.type === "double") { const t0 = P.tMesure(cal, ph.mesure), z = lu.drops.find(x => x.t > t0 + 3); if (!z) return toast("No drop after this one to duplicate the double call to."); return colle(z.t, e); }
    const t = P.tMesure(cal, ph.mesure + 1 + (ph.temps || 0) / 4) + 0.01;
    return colle(t, e);
  }
  // ---------- spotlight search: opens on demand (a click on an empty spot of the voice lanes, / or ⌘K, the Phrases button);
  // the chosen sound then follows the mouse over the timeline, snapped to the beat, and a click drops it
  const spotFond = h("div", { className: "spot-fond", hidden: true });
  const spot = { t: null, i: 0, res: [], joue: null, mode: null };
  const cible = (item, t, piste = "v") => { // where ajoutePhrase would put it
    const cal = [...cals()].reverse().find(k => t >= k.debut - 0.01) || cals()[0]; if (!cal) return null;
    if (piste === "fx") { const pos = P.mesureA(cal, t), mes = Math.floor(pos), tp = Math.max(0, Math.min(3, Math.round((pos - mes) * 4)));
      return { t: P.tMesure(cal, mes + tp / 4), txt: `recall · ${cal.m.nom.slice(0, 20)} · bar ${mes} · beat ${tp + 1}` }; }
    const k = item.de == null ? lu.drops.findIndex(z => Math.abs(z.t - t) < 3) : -1;
    if (k >= 0) return { t: lu.drops[k].t, txt: `double call · DROP ${k + 1}`, double: true, drop: k + 1 };
    const pos = P.mesureA(cal, t), mes = Math.floor(pos), temps = Math.max(0, Math.min(3, Math.round((pos - mes) * 4)));
    return { t: P.tMesure(cal, mes + temps / 4), txt: `${cal.m.nom.slice(0, 24)} · bar ${mes} · beat ${temps + 1}` };
  };
  const chargeMots = async p => {
    if (!p || motsParPersonne.has(p.dossier)) return motsParPersonne.get(p?.dossier);
    try { const r = await api("/api/mots-personne?dossier=" + encodeURIComponent(p.dossier)); motsParPersonne.set(p.dossier, r); return r; } catch { return null; }
  };
  const spotInput = h("input", { type: "text", className: "spot-champ", placeholder: "Search a phrase, a word or a song…", "aria-label": "Search the library", autocomplete: "off" });
  const spotListe = h("ul", { className: "spot-liste", role: "listbox" }), spotPied = h("div", { className: "spot-pied" });
  spotFond.append(h("div", { className: "spot", role: "dialog", "aria-label": "Search the library" }, spotInput, spotListe, spotPied));
  spotFond.onpointerdown = e => { if (e.target === spotFond) fermeSpot(); };
  document.body.append(spotFond); nettoyage.push(() => { spotFond.remove(); lache(); });
  // the Add panel: one place for everything that can go at the playhead. Tabs: All · Phrases · Words · Songs; a voice picker; nothing navigates away
  const ONGLETS = [["tout", "All"], ["phrases", "Phrases"], ["mots", "Words"], ["morceaux", "Songs"]];
  const spotOnglets = h("div", { className: "spot-onglets" });
  spotInput.before(spotOnglets);
  const extrait = b => [b.src, { debut: b.drops?.[0] ? Math.max(0, b.drops[0] - 8) : 30, duree: 16 }];
  const dansMix = b => !!plan()?.morceaux.some(m => m.src === b.src) || lu.morceaux.some(m => m.src === b.src);
  const ligneMorceau = b => ({ genre: "morceau", b, texte: b.nom, ecoute: extrait(b),
    meta: ["song", b.bpm && `${Math.round(b.bpm)} BPM`, b.tonalite, dansMix(b) ? "in this mix · Enter swaps the song under the playhead" : "Enter adds it after the song under the playhead"].filter(Boolean).join(" · ") });
  function resultatsSpot() {
    const q = norm(spotInput.value).trim(), o = spot.onglet || "tout", res = [];
    const moi = personnes.find(p => p.dossier === spot.gens) || personne() || personnes[0], autres = spot.gens ? [] : personnes.filter(p => p !== moi);
    const meta = (p, x) => [p.nom, `${(x.duree || 0).toFixed(1)} s`, x.fort && "strong for a drop", projet.clips.some(c => c.src === x.src) && "used"].filter(Boolean).join(" · ");
    const phrasesDe = (p, n, filtre) => (p?.phrases || []).filter(x => x.statut !== "ecarte" && filtre(x)).slice(0, n)
      .map(x => ({ genre: "phrase", item: { src: x.src, texte: x.texte, mot: x.mot, fort: x.fort, duree: x.duree }, texte: `“${x.texte}”`, meta: meta(p, x), ecoute: [x.src] }));
    const motsDe = n => { const mots = [];
      for (const p of [moi, ...(q ? autres : [])]) { const r = p && motsParPersonne.get(p.dossier); if (!r) continue;
        for (const w of r.mots) { const k = norm(w.mot).replace(/[^\p{L}\p{N}']/gu, ""); if (k && k.startsWith(q) && mots.length < n) mots.push({ genre: "mot", item: { src: w.src, texte: w.mot.replace(/[.,!?;:]+$/, ""), de: w.debut, a: w.fin },
          texte: w.mot.replace(/[.,!?;:]+$/, ""), meta: `word · ${p.nom} · from “${w.phrase.slice(0, 40)}”`, ecoute: [w.src, { debut: Math.max(0, w.debut - 0.03), duree: w.fin - w.debut + 0.15 }] }); } }
      return mots; };
    const songs = n => biblio.filter(b => b.bpm && norm(b.nom + " " + b.src).includes(q)).sort((x, y) => dansMix(x) - dansMix(y)).slice(0, n).map(ligneMorceau);
    if (o === "morceaux") return songs(60);
    if (o === "mots") return motsDe(80);
    if (o === "phrases") { res.push(...phrasesDe(moi, 120, x => !q || norm(x.texte).includes(q))); if (q) for (const p of autres) res.push(...phrasesDe(p, 6, x => norm(x.texte).includes(q))); return res; }
    if (!q) { res.push(...phrasesDe(moi, 12, x => x.fort)); if (!res.length) res.push(...phrasesDe(moi, 12, () => true)); return res; }
    res.push(...phrasesDe(moi, 8, x => norm(x.texte).includes(q)));
    for (const p of autres) res.push(...phrasesDe(p, 3, x => norm(x.texte).includes(q)));
    res.push(...motsDe(8), ...songs(4));
    return res;
  }
  function renduSpot() {
    const o = spot.onglet || "tout", moi = personnes.find(p => p.dossier === spot.gens) || personne() || personnes[0];
    spotOnglets.replaceChildren(h("div", { className: "segment", role: "tablist", "aria-label": "What to add" }, ONGLETS.map(([k, t]) =>
      h("button", { type: "button", role: "tab", "aria-selected": String(o === k), "aria-pressed": String(o === k), tabindex: "-1", onclick: () => { spot.onglet = k; spot.i = 0; renduSpot(); spotInput.focus(); } }, t))),
      o === "morceaux" ? null : h("select", { "aria-label": "Whose voice", tabindex: "-1", onchange: e => { spot.gens = e.target.value; spot.i = 0; chargeMots(personnes.find(p => p.dossier === spot.gens)).then(() => { if (!spotFond.hidden) renduSpot(); }); renduSpot(); spotInput.focus(); } },
        personnes.map(p => h("option", { value: p.dossier, selected: p === moi }, `${p.nom} · ${p.phrases.length}`))));
    spotInput.placeholder = { morceaux: "Search a song to add or swap…", mots: "Search a word…", phrases: "Search a phrase…" }[o] || "Search a phrase, a word or a song…";
    spot.res = resultatsSpot(); spot.i = Math.min(spot.i, Math.max(0, spot.res.length - 1));
    const offre = spotFond.querySelector(".offre-editable"); if (peutAjouter()) offre?.remove(); else if (!offre) spotOnglets.before(offreEditable(true));
    spotFond.querySelector(".spot").classList.toggle("lecture-seule", !peutAjouter());
    const action = (txt, titre, f) => txt === "Copy"
      ? h("button", { className: "btn rond ico-copie", type: "button", tabindex: "-1", "aria-label": "Copy", title: "Copy (⌘C)", onclick: ev => { ev.stopPropagation(); f(); } }, ico("copie", 16))
      : h("button", { className: "btn mini plat copier", type: "button", tabindex: "-1", title: titre, onclick: ev => { ev.stopPropagation(); f(); } }, txt);
    spotListe.replaceChildren(...spot.res.map((r, k) => {
      const jouer = h("button", { className: "btn rond" + (spot.joue === r ? " vif" : ""), type: "button", "aria-label": "Preview", tabindex: "-1" }, ico(spot.joue === r ? "pause" : "play", 14));
      jouer.onclick = e => { e.stopPropagation(); if (spot.joue === r) { A.arreteApercu(); spot.joue = null; return renduSpot(); }
        spot.joue = r; renduSpot(); A.ecoute(r.ecoute[0], { ...(r.ecoute[1] || {}), surFin: () => { if (spot.joue === r) { spot.joue = null; renduSpot(); } } }).catch(err => { spot.joue = null; toast(err.message); renduSpot(); }); };
      const actions = r.genre === "morceau"
        ? [dansMix(r.b) ? null : action("Copy", "Copy (⌘C), then ⌘V on the deck adds it at the playhead", () => copieSpot(r)), peutAjouter() ? action("Swap", "Swap the song under the playhead for this one", () => { fermeSpot(); echange(r.b); }) : null]
        : [action("Copy", "Copy (⌘C), then ⌘V on the deck", () => copieSpot(r))];
      return h("li", { role: "option", "aria-selected": String(k === spot.i), "aria-disabled": peutAjouter() ? null : "true", title: peutAjouter() ? null : "This mix is final: start a new version from it to place this", onpointerenter: () => { if (spot.i !== k) { spot.i = k; spotListe.querySelectorAll("li").forEach((x, j) => x.setAttribute("aria-selected", String(j === k))); } }, onclick: () => peutAjouter() ? choisitSpot(r) : refuseAjout() },
        jouer, h("span", { className: "t" }, h("span", { className: r.genre === "morceau" ? "" : "phrase" }, r.texte), h("small", {}, r.meta)), h("span", { className: "actions" }, ...actions.filter(Boolean)));
    }), spot.res.length ? null : h("li", { className: "vide-msg" }, o === "mots" && !motsParPersonne.get(moi?.dossier)?.mots?.length ? "No word timed yet for this voice." : "Nothing found."));
    const r = moi && motsParPersonne.get(moi.dossier);
    spotPied.replaceChildren(
      h("span", { className: "doux petit" }, !peutAjouter() ? "▶ to listen, ⌘C to copy · placing needs a new version of this final" : o === "morceaux" ? `Enter adds it after the song at ${mmss1(d.tete)} · ⌘C to copy · Esc to close` : `Enter picks it, then click a spot or press Enter again: it goes at ${mmss1(spot.t ?? d.tete)} · ⌘C to copy · Esc to close`),
      r?.manque && o !== "morceaux" ? h("button", { className: "btn mini", type: "button", onclick: async e => { const b = e.currentTarget; try { const j = await post("/api/jobs/mots", { dossier: moi.dossier }); b.disabled = true; b.textContent = "Reading…";
        suitJob(j.id, x => { if (x.fini) { motsParPersonne.delete(moi.dossier); if (x.erreur) toast(x.erreur); chargeMots(moi).then(() => { if (!spotFond.hidden) renduSpot(); }); } }); } catch (err) { toast(err.message); } } }, `Read the words of ${r.manque} phrase${r.manque > 1 ? "s" : ""}`) : null);
    spotListe.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
  }
  function ouvreSpot(t = null, onglet = null) {
    if (d.modeCom) modeCom(false); fermeBulle(); lache(); spot.t = t; spot.i = 0; if (onglet) spot.onglet = onglet; else if (!spot.onglet) spot.onglet = "tout";
    spotFond.hidden = false; spotInput.value = ""; renduSpot(); spotInput.focus();
    Promise.all([personne(), ...personnes].map(chargeMots)).then(() => { if (!spotFond.hidden) renduSpot(); });
  }
  function fermeSpot() { spotFond.hidden = true; if (spot.joue) { A.arreteApercu(); spot.joue = null; } }
  spotInput.oninput = () => { spot.i = 0; renduSpot(); };
  spotInput.onkeydown = e => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); spot.i = Math.max(0, Math.min(spot.res.length - 1, spot.i + (e.key === "ArrowDown" ? 1 : -1))); renduSpot(); }
    else if (e.key === "Enter") { e.preventDefault(); if (!peutAjouter()) return refuseAjout(); if (spot.res[spot.i]) choisitSpot(spot.res[spot.i]); }
    else if (e.key.toLowerCase() === "c" && (e.metaKey || e.ctrlKey) && spotInput.selectionStart === spotInput.selectionEnd && spot.res[spot.i]) { e.preventDefault(); copieSpot(spot.res[spot.i]); }
    else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); fermeSpot(); }
  };
  const copieSpot = r => r.genre === "morceau" ? (dansMix(r.b) ? toast(`${r.b.nom} is already in this mix.`) : copie({ morceau: r.b.src, item: { texte: r.b.nom }, piste: "morceau" })) : copie({ item: r.item, reglages: null, piste: "v" });
  function echange(b) { // swap: the sheet of the song under the playhead, with this song searched
    const cal = [...cals()].reverse().find(k => d.tete >= k.debut - 0.01) || cals()[0];
    if (!plan() || verrou || !cal) return refuseAjout();
    choisit({ type: "morceau", id: cal.m.id });
    const champ = fiche.querySelector("input[type=search]"); if (champ) { champ.value = b.nom; champ.dispatchEvent(new Event("input")); champ.focus(); }
    toast(`Pick it below to swap ${cal.m.nom}`);
  }
  function choisitSpot(r) {
    const tIci = spot.t; fermeSpot(); if (d.modeCom) modeCom(false);
    if (r.genre === "morceau") return dansMix(r.b) ? echange(r.b) : ajouteMorceau(r.b);
    if (!plan() || verrou) return refuseAjout();
    porte(r.item, tIci ?? d.tete);
  }

  // the sound on the cursor: a ghost at its real length on the lane under the mouse, snapped as it will land, with the exact spot
  let tenu = null; // { item, tIci, chip, ghost, t, piste }
  const dureeItem = item => item.duree || (item.de != null && item.a != null ? item.a - item.de + 0.12 : null) || 1.6;
  function porte(item, tIci) {
    const chip = h("div", { className: "porte-son" }, h("b", {}, `“${item.texte}”`), h("small", {}, ""));
    const ghost = h("span", { className: "fantome", hidden: true }, h("span", { className: "souffle-f" }));
    tenu = { item, tIci, chip, ghost, t: null }; document.body.append(chip); document.body.classList.add("porte-actif");
    const r = defile.getBoundingClientRect(), v = lanesEl.v?.getBoundingClientRect();
    suisSouris({ clientX: r.left + ENTETE + (x(tIci ?? d.tete) - defile.scrollLeft), clientY: v ? v.top + v.height / 2 : r.top + 140 });
  }
  function lache() { if (!tenu) return; tenu.chip.remove(); tenu.ghost.remove(); Object.values(lanesEl).forEach(el => el.classList.remove("cible-ok", "cible-non")); tenu = null; document.body.classList.remove("porte-actif"); }
  function placeFantome(item, t, piste) { // where ajoutePhrase will put it: start, length, double call
    const c = cible(item, t, piste); if (!c) return null;
    const dur = dureeItem(item), cal = [...cals()].reverse().find(k => c.t >= k.debut - 0.01) || cals()[0], b = (cal?.M || 240 / P.BPM) / 4;
    if (c.double) { const fin = c.t - 2 * b + 0.15; return { ...c, debut: fin - dur, dur, souffle: c.t - fin }; }
    return { ...c, debut: c.t - (piste === "fx" ? 0.02 : P.MARGE), dur, souffle: 0 };
  }
  function suisSouris(e) {
    if (!tenu) return;
    const r = defile.getBoundingClientRect(), dedans = e.clientX >= r.left + ENTETE && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
    const t = Math.max(0, (e.clientX - r.left - ENTETE + defile.scrollLeft) / d.zoom);
    const lane = dedans ? Object.entries(lanesEl).find(([, el]) => { const b = el.getBoundingClientRect(); return e.clientY >= b.top && e.clientY <= b.bottom; })?.[0] : null;
    const valide = lane === "v" || lane === "fx", piste = lane === "fx" ? "fx" : "v";
    Object.entries(lanesEl).forEach(([k, el]) => { el.classList.toggle("cible-ok", k === lane && valide); el.classList.toggle("cible-non", k === lane && !valide); });
    const f = valide ? placeFantome(tenu.item, t, piste) : null;
    tenu.t = f ? t : null; tenu.piste = piste; tenu.lane = lane; tenu.ghost.hidden = !f;
    let txt;
    if (f) {
      const el = lanesEl[lane]; if (tenu.ghost.parentNode !== el) el.append(tenu.ghost);
      tenu.ghost.style.left = x(f.debut) + "px"; tenu.ghost.style.width = Math.max(6, x(f.dur + f.souffle)) + "px";
      tenu.ghost.firstChild.style.width = f.souffle ? (f.souffle / (f.dur + f.souffle) * 100) + "%" : "0";
      tenu.ghost.classList.toggle("double", !!f.double);
      const o = ouEst(f.t); txt = [mmss1(f.t), barTxt(o), LANES[lane], o.morceau && `in ${o.morceau}`].filter(Boolean).join(" · ") + (f.double ? ` · double call: phrase, 2-beat breath, DROP ${f.drop}` : piste === "fx" ? " · recall" : "") + " · click to drop";
    } else txt = lane ? `Not here: phrases and words go on Voice, recalls on Recalls` : `Move over Voice or Recalls · Enter: at ${mmss1(tenu.tIci ?? d.tete)} · Esc cancels`;
    tenu.chip.classList.toggle("non", !!lane && !valide); tenu.chip.lastChild.textContent = txt;
    // the label sits above the lane, never over the ghost
    if (lane) { const lb = lanesEl[lane].getBoundingClientRect(), gx = f ? r.left + ENTETE + x(f.debut) - defile.scrollLeft : e.clientX;
      tenu.chip.style.left = Math.max(8, Math.min(innerWidth - 340, gx)) + "px"; tenu.chip.style.top = Math.max(8, lb.top - tenu.chip.offsetHeight - 6) + "px"; }
    else { tenu.chip.style.left = e.clientX + 16 + "px"; tenu.chip.style.top = e.clientY + 14 + "px"; }
  }
  const bouge = e => suisSouris(e);
  addEventListener("pointermove", bouge); nettoyage.push(() => removeEventListener("pointermove", bouge));
  defile.addEventListener("pointerdown", e => {
    if (!tenu) return; e.preventDefault(); e.stopImmediatePropagation();
    if (e.button === 2) return lache();
    suisSouris(e); if (tenu.t == null) { if (tenu.lane) toast("Not here: phrases and words go on Voice, recalls on Recalls."); return; }
    const { item, t, piste } = tenu; lache(); ajoutePhrase(item, t, piste);
  }, true);
  defile.addEventListener("contextmenu", e => { if (tenu) { e.preventDefault(); lache(); } });
  const clavierSpot = e => {
    const champ = ["INPUT", "SELECT", "TEXTAREA"].includes(e.target.tagName);
    if (tenu && e.key === "Escape") { e.preventDefault(); e.stopPropagation(); lache(); }
    else if (tenu && e.key === "Enter" && !champ) { e.preventDefault(); e.stopPropagation(); const { item, tIci } = tenu; lache(); ajoutePhrase(item, tIci ?? d.tete); }
    else if (spotFond.hidden && ((e.key === "k" && (e.metaKey || e.ctrlKey)) || (e.key === "/" && !champ))) { e.preventDefault(); e.stopPropagation(); ouvreSpot(null); }
  };
  addEventListener("keydown", clavierSpot, true); nettoyage.push(() => removeEventListener("keydown", clavierSpot, true));


  // ---------- comments on the deck: feedback pins on any lane, anchored to a clip when dropped on one; kept in studio/commentaires/<mix>.json
  const LANES = { regle: "Bars", transitions: "Transitions", a: "Deck A", b: "Deck B", v: "Voice", fx: "Recalls" };
  const urlCom = action => `/api/commentaires/${encodeURIComponent(nom)}` + (action ? `?action=${action}` : "");
  const mmss1 = t => `${Math.floor(Math.max(0, t) / 60)}:${(Math.max(0, t) % 60).toFixed(1).padStart(4, "0")}`;
  function ancreDe(cible, t) { // the clip under the click, if any
    const puceEl = cible.closest(".puce-voix"), musEl = cible.closest(".clip-musique"), trEl = cible.closest(".pastille-trans[data-i]");
    if (puceEl) { const c = projet.clips.find(k => k.id === puceEl.dataset.id); if (!c) return null;
      const a = c.phrase ? { type: c.role === "rappel" ? "rappel" : "phrase", id: c.phrase } : { type: "clip", id: c.id };
      return { ancre: { ...a, offset: +(t - c.debut).toFixed(3) }, piste: c.piste, label: c.nom.replace(/ \((rappel|recall)\)$/, ""), phrase: true }; }
    if (musEl) { const c = projet.clips.find(k => k.id === musEl.dataset.id); if (!c) return null; const id = c.morceau || c.src, m = lu.morceaux.find(z => z.id === id || z.src === c.src);
      return { ancre: { type: "morceau", id, offset: +(t - (m?.debut ?? c.debut)).toFixed(3) }, piste: c.piste, label: m?.nom || c.nom }; }
    if (trEl && plan()) { const i = +trEl.dataset.i, a = plan().morceaux[i], b = plan().morceaux[i + 1], f = P.fenetreTransition(plan(), cals(), i); if (!a || !b || !f) return null;
      return { ancre: { type: "transition", de: a.id, vers: b.id, offset: +(t - f.debut).toFixed(3) }, piste: "transitions", label: `${a.nom} → ${b.nom}` }; }
    return null;
  }
  function clipAncre(a) {
    if (a.type === "phrase") return projet.clips.find(c => c.phrase === a.id && c.role !== "rappel");
    if (a.type === "rappel") return projet.clips.find(c => c.phrase === a.id && c.role === "rappel") || projet.clips.find(c => c.phrase === a.id);
    if (a.type === "clip") return projet.clips.find(c => c.id === a.id);
    if (a.type === "morceau") return projet.clips.find(c => (c.morceau || c.src) === a.id && c.categorie === "musiques");
    return null;
  }
  function debutAncre(a) {
    if (a.type === "morceau") { const m = lu.morceaux.find(z => z.id === a.id || z.src === a.id); return m ? m.debut : null; }
    if (a.type === "transition") { const pl = plan(); if (!pl) return null; const i = pl.morceaux.findIndex(m => m.id === a.de); if (i < 0 || pl.morceaux[i + 1]?.id !== a.vers) return null; return P.fenetreTransition(pl, cals(), i)?.debut ?? null; }
    return clipAncre(a)?.debut ?? null;
  }
  const tCom = c => { if (c.ancre) { const d0 = debutAncre(c.ancre); if (d0 != null) return d0 + (c.ancre.offset || 0); } return c.t; };
  const pisteCom = c => { const a = c.ancre; if (!a || debutAncre(a) == null) return c.piste; if (a.type === "transition") return "transitions"; return clipAncre(a)?.piste || c.piste; };
  function ouEst(t) { // bar from the nearest drop + the song under t
    const k = lu.drops.reduce((best, z, i) => best < 0 || Math.abs(z.t - t) < Math.abs(lu.drops[best].t - t) ? i : best, -1);
    const cal = [...cals()].reverse().find(c => t >= c.debut - 0.01), M = cal?.M || 240 / P.BPM, m = [...lu.morceaux].reverse().find(z => t >= z.debut - 0.01);
    if (k < 0) return { mesure: null, drop: null, morceau: m?.nom || null };
    return { mesure: Math.round((t - lu.drops[k].t) / M), drop: k + 1, morceau: m?.nom || null };
  }
  const barTxt = o => o.drop == null ? "" : o.mesure === 0 ? `on drop ${o.drop}` : `bar ${o.mesure > 0 ? "+" : "−"}${Math.abs(o.mesure)} ${o.mesure > 0 ? "after" : "before"} drop ${o.drop}`;
  const etiquetteAncre = c => { const t = tCom(c), o = ouEst(t); return c.ancre ? (c.contexte?.clip || "") : o.morceau || ""; };
  function poseEpingles() {
    for (const c of coms) {
      if (c.statut === "resolved" && d.cacheResolus) continue;
      const t = tCom(c), el = lanesEl[pisteCom(c)] || lanesEl.regle; if (t == null || !el) continue;
      const r = c.statut === "resolved" ? " resolu" : "";
      const pin = h("button", { className: "pin-com" + r, type: "button", style: { left: x(t) + "px" }, "aria-label": `Comment: ${c.texte}` }, h("span", { className: "apercu" }, c.texte));
      pin.dataset.id = c.id; pin.onpointerdown = ev => ev.stopPropagation(); pin.onclick = ev => { ev.stopPropagation(); ouvreFil(c, pin); };
      el.append(pin);
      if (el !== lanesEl.regle) lanesEl.regle?.append(h("span", { className: "ligne-com" + r, style: { left: x(t) + "px" } }));
    }
  }
  function fermeBulle() { const v = bulle?.querySelector("input")?.value.trim(); if (v) d.brouillonCom = v; bulle?.remove(); bulle = null; }
  function placeBulle(b, cx, cy) {
    b.style.left = Math.max(8, Math.min(innerWidth - 316, cx - 20)) + "px"; b.style.top = Math.max(8, Math.min(innerHeight - 260, cy + 14)) + "px";
    document.body.append(b); bulle = b;
  }
  async function enregistre(action, corps) {
    try { const r = await post(urlCom(action), corps); return r; } catch (e) { toast("Comment not saved: " + e.message); return null; }
  }
  function ouvreComposeur(cx, cy, o) {
    fermeBulle();
    const ctx = ouEst(o.t), champ = h("input", { type: "text", placeholder: "Write a comment…", "aria-label": "Comment", autocomplete: "off", value: d.brouillonCom || "" }); d.brouillonCom = null;
    const b = h("div", { className: "bulle-com", role: "dialog", "aria-label": "New comment" },
      h("span", { className: "doux petit" }, [mmss1(o.t), barTxt(ctx), LANES[o.piste] || o.piste, o.label && `“${o.label}”`].filter(Boolean).join(" · ")), champ,
      h("span", { className: "doux petit" }, "Enter to save · Esc to cancel"));
    champ.onkeydown = async e => {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); champ.value = ""; fermeBulle(); }
      else if (e.key === "Enter" && !e.isComposing) {
        e.preventDefault(); const texte = champ.value.trim(); if (!texte) return fermeBulle();
        const c = await enregistre("ajout", { t: +o.t.toFixed(3), piste: o.piste, ancre: o.ancre, texte,
          contexte: { morceau: ctx.morceau, phrase: o.phrase ? o.label : null, clip: o.label || null, mesure: ctx.mesure, drop: ctx.drop, piste: LANES[o.piste] || o.piste } });
        champ.value = ""; fermeBulle(); if (c) { coms.push(c); renduVue(); renduPistes(); renduCom(); }
      }
    };
    placeBulle(b, cx, cy); champ.focus();
  }
  function ouvreFil(c, el) {
    fermeBulle();
    const t = tCom(c), o = ouEst(t), zone = h("textarea", { "aria-label": "Comment text", rows: 3 }); zone.value = c.texte;
    const maj = async champs => { const r = await enregistre("maj", { id: c.id, ...champs }); if (r) { Object.assign(c, r); fermeBulle(); renduVue(); renduPistes(); renduCom(); } };
    zone.onkeydown = e => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); fermeBulle(); } else if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); maj({ texte: zone.value.trim() || c.texte }); } };
    const b = h("div", { className: "bulle-com", role: "dialog", "aria-label": "Comment" },
      h("div", { className: "entete" }, h("span", { className: "doux petit" }, [mmss1(t), barTxt(o), LANES[pisteCom(c)], etiquetteAncre(c) && `“${etiquetteAncre(c)}”`].filter(Boolean).join(" · ")),
        h("button", { className: "fermer petit", type: "button", "aria-label": "Close", onclick: fermeBulle }, ico("croix", 14))),
      zone,
      c.reply ? h("div", { className: "reply-claude" }, h("b", {}, "Claude: "), c.reply) : null,
      h("div", { className: "pilules" },
        h("button", { className: "btn mini noir", type: "button", onclick: () => maj({ texte: zone.value.trim() || c.texte }) }, "Save"),
        h("button", { className: "btn mini", type: "button", onclick: () => maj({ statut: c.statut === "resolved" ? "open" : "resolved" }) }, c.statut === "resolved" ? "Reopen" : "Resolve"),
        h("button", { className: "btn mini plat", type: "button", onclick: async () => { if (await enregistre("suppr", { id: c.id })) { coms = coms.filter(z => z !== c); fermeBulle(); renduVue(); renduPistes(); renduCom(); } } }, "Delete")));
    const r = el.getBoundingClientRect(); placeBulle(b, r.left, r.bottom);
  }
  function modeCom(on) {
    d.modeCom = on; fermeBulle();
    if (on) { lache(); fermeSpot(); d.listeCom = true; if (d.choix) d.ficheFermee = true; renduFiche(); }
    document.body.classList.toggle("mode-com", on); btnCom.setAttribute("aria-pressed", String(on)); renduCom();
  }
  function texteClaude() {
    const r = enRetard(), etatSon = verrou ? "final (locked)" : !infoMix.rendu ? "not rendered yet" : r ? `out of date (${r.n ? `${r.n} change${r.n > 1 ? "s" : ""} ` : ""}since the last render)` : "up to date";
    const ouverts = coms.filter(c => c.statut !== "resolved").sort((p, q) => tCom(p) - tCom(q));
    const ligne = c => { const t = tCom(c), o = ouEst(t), lab = etiquetteAncre(c);
      return `- ${[mmss1(t), barTxt(o), `${LANES[pisteCom(c)] || pisteCom(c)}${lab ? (c.ancre ? ` "${lab}"` : ` (in "${lab}")`) : ""}`, c.texte].filter(Boolean).join(" · ")}`; };
    return [`# Feedback on the mix "${nom}"`, "", `Render: ${etatSon}`, `Comments file: studio/commentaires/${nom}.json`, "", `## Open comments (${ouverts.length})`, ...ouverts.map(ligne), "",
      "Please fix each open comment above in this mix, then write what you changed in the `reply` field of that comment in the comments file."].join("\n");
  }
  async function copiePourClaude() {
    const md = texteClaude(); d.dernierePourClaude = md;
    try { await navigator.clipboard.writeText(md); }
    catch { const z = h("textarea", { style: { position: "fixed", opacity: "0" } }); z.value = md; document.body.append(z); z.select(); document.execCommand("copy"); z.remove(); }
    toast(`Copied ${coms.filter(c => c.statut !== "resolved").length} open comments for Claude`);
  }
  function renduCom() {
    const ouverts = coms.filter(c => c.statut !== "resolved").length;
    btnListeCom.textContent = coms.length ? `Comments · ${ouverts} open` : "Comments"; btnListeCom.setAttribute("aria-pressed", String(!!d.listeCom));
    panneauCom.hidden = !(d.listeCom || d.modeCom); if (panneauCom.hidden) return;
    const liste = coms.filter(c => !(c.statut === "resolved" && d.cacheResolus)).sort((p, q) => tCom(p) - tCom(q));
    panneauCom.replaceChildren(
      h("div", { className: "entete" }, h("h2", {}, "Comments"), h("button", { className: "fermer", type: "button", "aria-label": "Close the comments", onclick: () => { d.listeCom = false; if (d.modeCom) modeCom(false); else renduCom(); } }, ico("croix"))),
      d.modeCom ? h("p", { className: "doux petit" }, "Comment mode: click anywhere on the timeline to leave a note. A note on a clip moves with it. Esc leaves.")
        : h("button", { className: "btn mini", type: "button", onclick: () => modeCom(true) }, "Add a comment"),
      h("div", { className: "pilules" },
        h("button", { className: "btn mini noir", type: "button", disabled: !ouverts, onclick: copiePourClaude }, "Copy for Claude"),
        h("button", { className: "btn mini", type: "button", "aria-pressed": String(!!d.cacheResolus), onclick: () => { d.cacheResolus = !d.cacheResolus; renduVue(); renduPistes(); renduCom(); } }, d.cacheResolus ? "Show resolved" : "Hide resolved")),
      liste.length ? h("ul", { className: "liste-com" }, liste.map(c => { const t = tCom(c), o = ouEst(t), lab = etiquetteAncre(c);
        return h("li", {}, h("button", { type: "button", className: c.statut === "resolved" ? "resolu" : "", onclick: () => { d.tete = t; placeTete(); centre(); if (A.enLecture()) joue(d.tete); } },
          h("span", { className: "doux petit num" }, [mmss1(t), barTxt(o), LANES[pisteCom(c)]].filter(Boolean).join(" · ")),
          lab ? h("span", { className: "ancre-com" + (c.ancre ? "" : " doux") }, !c.ancre ? `in ${lab}` : /phrase|rappel|clip/.test(c.ancre.type) ? `“${lab}”` : lab) : null,
          h("span", { className: "texte-com" }, c.texte),
          c.statut === "resolved" ? h("span", { className: "etiquette" }, "resolved") : null,
          c.reply ? h("span", { className: "reply-claude" }, h("b", {}, "Claude: "), c.reply) : null)); }))
        : h("p", { className: "vide-msg" }, coms.length ? "Only resolved comments, hidden." : "No comment yet."));
  }
  defile.addEventListener("pointerdown", e => { // comment mode: a click drops a note there (nothing is selected or dragged)
    if (!d.modeCom || tenu || e.button || !spotFond.hidden || e.target.closest(".pin-com, .bulle-com")) return;
    const r = defile.getBoundingClientRect(); if (e.clientX < r.left + ENTETE) return;
    e.preventDefault(); e.stopPropagation();
    const t = Math.max(0, (e.clientX - r.left - ENTETE + defile.scrollLeft) / d.zoom);
    const lane = Object.entries(lanesEl).find(([, el]) => { const b = el.getBoundingClientRect(); return e.clientY >= b.top && e.clientY <= b.bottom; })?.[0] || "regle";
    const an = ancreDe(e.target, t);
    ouvreComposeur(e.clientX, e.clientY, { t, piste: an?.piste || lane, ancre: an?.ancre || null, label: an?.label || null, phrase: !!an?.phrase });
  }, true);
  defile.addEventListener("click", e => { if (d.modeCom && !e.target.closest(".pin-com")) { e.preventDefault(); e.stopPropagation(); } }, true);
  nettoyage.push(() => { fermeBulle(); document.body.classList.remove("mode-com"); });

  // ---------- keyboard
  const clavier = e => {
    if (["INPUT", "SELECT", "TEXTAREA"].includes(e.target.tagName)) return;
    if (e.code === "Space") { e.preventDefault(); lectureOuPause(); }
    else if ((e.key === "d" || e.key === "D") && !e.metaKey && !e.ctrlKey) saute(e.shiftKey ? -1 : 1);
    else if (e.key === "z" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); annule(); }
    else if ((e.metaKey || e.ctrlKey) && !e.altKey && ["c", "v", "x", "d"].includes(e.key.toLowerCase())) {
      const k = e.key.toLowerCase(); if (k === "c" && getSelection()?.toString()) return; // copying text on the page stays the browser's
      e.preventDefault(); ({ c: () => copie(), v: () => colle(), x: coupe, d: duplique })[k]();
    }
    else if (e.key === "Escape") { if (bulle) fermeBulle(); else if (d.modeCom) modeCom(false); else if (d.choix && !d.ficheFermee) fermeFiche(); else choisit(null); }
    else if ((e.key === "c" || e.key === "C") && !e.metaKey && !e.ctrlKey && !e.altKey) { e.preventDefault(); modeCom(!d.modeCom); }
    else if ((e.key === "Backspace" || e.key === "Delete") && d.choix && !verrou) { e.preventDefault(); supprimeChoix(); }
    else if ((e.key === "ArrowLeft" || e.key === "ArrowRight") && d.choix?.type === "phrase" && !verrou) {
      e.preventDefault(); const ph = plan()?.phrases.find(p => p.id === d.choix.id), s = e.key === "ArrowLeft" ? -1 : 1;
      if (ph) { if (e.shiftKey || ph.type === "double") ph.mesure += s; else { ph.temps = (ph.temps || 0) + s; if (ph.temps < 0) { ph.temps = 3; ph.mesure--; } if (ph.temps > 3) { ph.temps = 0; ph.mesure++; } } recompile(); }
      else { const c = projet.clips.find(c => c.id === d.choix.id); if (c) { c.debut = Math.max(0, c.debut + s * (e.shiftKey ? 4 : 1) * 60 / projet.bpm); valide(); } }
    }
  };
  // Delete / Backspace removes the selected phrase or song (⌘Z brings it back)
  function supprimeChoix() {
    const pl = plan(), c = d.choix;
    if (c.type === "phrase") {
      const ph = pl?.phrases.find(p => p.id === c.id);
      if (ph) { pl.phrases = pl.phrases.filter(p => p !== ph); d.choix = null; toast(`“${ph.texte}” removed · ⌘Z to undo`); recompile(); return; }
      const clip = projet.clips.find(k => k.id === c.id);
      if (clip && clip.role !== "rappel") { projet.clips = projet.clips.filter(k => k !== clip); d.choix = null; toast(`“${clip.nom}” removed · ⌘Z to undo`); valide(); }
    } else if (c.type === "morceau") {
      if (!pl) return toast("Make an editable version to remove songs.");
      const k = pl.morceaux.findIndex(m => m.id === c.id); if (k < 0) return;
      if (pl.morceaux.length < 3) return toast("A mix keeps at least 2 songs.");
      const m = pl.morceaux[k];
      pl.phrases = pl.phrases.filter(p => p.morceau !== m.id); pl.morceaux.splice(k, 1);
      pl.transitions = pl.morceaux.slice(1).map((_, i) => pl.transitions[i] && i < k - 1 ? pl.transitions[i] : P.nouvelleTransition(pl, i));
      d.choix = null; toast(`${m.nom} removed from the mix · ⌘Z to undo`); recompile();
    }
  }
  addEventListener("keydown", clavier); nettoyage.push(() => removeEventListener("keydown", clavier));
  coms = await api(urlCom()).catch(() => []);
  const rep0 = memo.get("dj.reprise"); if (rep0 && Date.now() - rep0.quand < 30000) { memo.set("dj.reprise", null); d.tete = rep0.tete || 0; }
  rendu(); centre();
  if (rep0 && Date.now() - rep0.quand < 30000) { defile.scrollLeft = rep0.scroll || 0; placeTete(); if (rep0.add) ouvreSpot(null, rep0.onglet); }
  // waveforms of the music, loaded in the background
  for (const src of new Set(projet.clips.filter(c => c.categorie === "musiques").map(c => c.src))) A.tampon(src).then(() => requestAnimationFrame(dessine)).catch(() => {});
}
const NOMS_AVANT = { aucun: "None", swell: "Reverse swell", filtre: "Filter opening", riser: "Riser", begaie: "Stutter first syllable" };
const NOMS_APRES = { aucun: "None", echo: "Echo on the beat", reverb: "Reverb tail", lancer: "Delay throw on last word", begaie: "Stutter last word", telephone: "Telephone" };

// =====================================================================  7 · check, render, send, lock
async function vueExport(app, nom) {
  await Promise.all([chargeBiblio(), chargePersonnes()]);
  const projet = await api("/api/projet/" + encodeURIComponent(nom)), lu = P.lecture(projet, biblio);
  const mixes = await api("/api/mixes").catch(() => []), info = mixes.find(m => m.nom === nom) || {};
  const total = A.finProjet(projet), pers = personnes.find(p => projet.clips.some(c => c.src.includes(p.dossier)));
  const voix = projet.clips.filter(c => c.piste === "v" || c.piste === "fx").sort((a, b) => a.debut - b.debut);
  const plan = projet.plan, cals = plan ? P.calage(plan) : [];
  // drop table
  const lignesDrops = lu.drops.map((z, k) => {
    const ph = plan ? plan.phrases.find(p => p.type === "double" && (() => { const c = cals.find(x => x.m.id === p.morceau); return c && Math.abs(P.tMesure(c, p.mesure) - z.t) < 0.5; })()) : null;
    const clip = ph ? projet.clips.find(c => c.phrase === ph.id && c.role !== "rappel") : projet.clips.filter(c => c.piste === "v" && c.debut < z.t && c.debut > z.t - 6).pop();
    const rappels = projet.clips.filter(c => c.piste === "fx" && c.debut > z.t && c.debut < z.t + 12 && (!clip || c.src === clip.src));
    return { k, t: z.t, phrase: clip?.nom || "—", rappel: rappels.map(r => "…" + r.nom.replace(/ \((rappel|recall)\)$/, "").split(" ").slice(-2).join(" ")).join(" → ") || "—" };
  });
  const niveaux = h("div", { className: "tableau" }, h("p", { className: "vide-msg" }, "Measuring the music under each phrase…"));
  const sousDrops = new Map();
  const tableDrops = () => h("div", { className: "tableau" },
    h("div", { className: "tl tete", style: { gridTemplateColumns: "60px 70px minmax(0,1fr) 180px 100px" } }, h("span", {}, "Drop"), h("span", {}, "Minute"), h("span", {}, "Phrase before it"), h("span", {}, "Recalled"), h("span", {}, "Music under")),
    lignesDrops.map(l => h("div", { className: "tl", style: { gridTemplateColumns: "60px 70px minmax(0,1fr) 180px 100px" } }, h("b", {}, l.k + 1), h("span", {}, mmss(l.t)), h("span", { className: "phrase" }, l.phrase === "—" ? "—" : `“${l.phrase}”`), h("span", {}, l.rappel), h("span", {}, sousDrops.get(l.k)?.toFixed(2) ?? "…"))));
  const zoneDrops = h("div", {}, tableDrops());
  // listen first
  const aEcouter = [];
  const premierDouble = voix.find(c => c.piste === "v" && (plan ? plan.phrases.find(p => p.id === c.phrase)?.type === "double" : !projet.clips.some(m => m.categorie === "musiques" && m.debut <= c.debut + 0.3 && m.debut + m.duree / m.vitesse >= c.debut + 0.3)));
  if (premierDouble) aEcouter.push([premierDouble.debut - 4, `Double call “${premierDouble.nom}” · last word not eaten by the drop?`]);
  if (plan) { const i = plan.transitions.findIndex(t => t.type === "boucle"); if (i >= 0) { const f = P.fenetreTransition(plan, cals, i); aEcouter.push([f.debut - 4, `${plan.morceaux[i].nom} → ${plan.morceaux[i + 1].nom} loop · rises smoothly?`]); } }
  const propre = plan?.morceaux.findIndex((m, k) => k && m.tempo === "propre" && m.chante); if (propre > 0) aEcouter.push([cals[propre].debut - 6, `${plan.morceaux[propre].nom} enters at its own tempo`]);
  const chop = voix.find(c => plan?.phrases.find(p => p.id === c.phrase)?.type === "hache"); if (chop) aEcouter.push([chop.debut - 2, `Chopped “${chop.nom}” · on the beat?`]);
  const effet = voix.find(c => c.fx?.avant?.type && c.fx.avant.type !== "aucun" || ["lancer", "begaie", "telephone", "reverb"].includes(c.fx?.apres?.type)); if (effet) aEcouter.push([effet.debut - 3, `Voice effects on “${effet.nom}”`]);
  const lignesEcoute = h("div", { className: "liste" });
  const ecoute = (t, b) => { if (A.enLecture() && b.classList.contains("vif")) { A.arrete(); b.classList.remove("vif"); return; } document.querySelectorAll(".ecoute.vif").forEach(x => x.classList.remove("vif")); b.classList.add("vif"); A.joue(projet, Math.max(0, t), { jusqua: t + 22, surFin: () => b.classList.remove("vif"), surErreur: toast }); };
  const ligneEcoute = ([t, txt]) => { const b = h("button", { className: "btn rond ecoute", type: "button", "aria-label": "Play " + mmss(t) }, ico("play", 16)); b.onclick = () => ecoute(t, b);
    return h("div", { style: { display: "grid", gridTemplateColumns: "44px 64px minmax(0,1fr)", gap: "12px", alignItems: "center", padding: "10px 0", borderTop: "1px solid var(--filet)" } }, b, h("b", { className: "num" }, mmss(t + 4 > 0 ? t + 4 : 0)), h("span", {}, txt)); };
  lignesEcoute.append(...aEcouter.slice(0, 5).map(ligneEcoute));
  // render + send + lock
  const progres = h("div", { className: "progres", hidden: true }, h("i", { style: { width: "0%" } })), etatRendu = h("span", { className: "doux petit" }, info.rendu ? `Last render: ${info.rendu.date ? new Date(info.rendu.date).toLocaleString() : "saved"}` : "Not rendered yet");
  let rendu = info.rendu || null;
  const lecteur = h("audio", { controls: true, style: { width: "100%" }, hidden: !rendu, src: rendu ? A.url(rendu.m4a || rendu.wav) : null });
  const montrer = h("button", { className: "btn grand", type: "button", disabled: !rendu?.m4a, onclick: async () => { try { await post("/api/montrer", { chemin: rendu.m4a }); toast(P.DOSSIERS.airdrop ? "Shown in Finder: AirDrop it to your phone" : "Shown in its folder: send it to your phone"); } catch (e) { toast(e.message); } } }, P.DOSSIERS.airdrop ? "Show in Finder to AirDrop" : "Show the file to send it");
  const rendre = h("button", { className: "btn geant noir", type: "button", disabled: !!info.final }, "Render the mix");
  rendre.onclick = async () => {
    rendre.disabled = true; progres.hidden = false; let p = 0; const anim = setInterval(() => { p = Math.min(0.95, p + 0.01); progres.firstChild.style.width = p * 100 + "%"; }, 400);
    etatRendu.textContent = "Rendering on this computer… (about 1 s per 10 s of mix)";
    try {
      const buf = await A.rendHorsLigne(projet), { blob, reduit } = A.wav(buf);
      etatRendu.textContent = "Saving the WAV and making the m4a…";
      try { rendu = await api(`/api/rendu/${encodeURIComponent(nom)}?empreinte=${encodeURIComponent(empreinteSon(projet))}&modifs=${projet.modifs || 0}`, { method: "POST", body: blob }); }
      catch { const a = h("a", { href: URL.createObjectURL(blob), download: nom + ".wav" }); a.click(); rendu = null; }
      progres.firstChild.style.width = "100%";
      etatRendu.textContent = rendu ? `Rendered · ${mmss(buf.duration)}${reduit ? ` · volume lowered ${Math.round(reduit * 100)} % to avoid clipping` : ""}` : "Downloaded (the server could not save it)";
      if (rendu) { lecteur.src = A.url(rendu.m4a || rendu.wav); lecteur.hidden = false; montrer.disabled = !rendu.m4a; verrouiller.disabled = false; }
    } catch (e) { etatRendu.textContent = "Render failed: " + e.message; }
    clearInterval(anim); rendre.disabled = false;
  };
  const verrouiller = h("button", { className: "btn grand", type: "button", disabled: !rendu || !!info.final, style: { borderColor: "var(--encre)" } }, "Lock as final");
  verrouiller.onclick = async () => { try { const r = await post("/api/final/" + encodeURIComponent(nom), {}); toast(`Locked as "${r.nom || r}"`); location.hash = "#/"; } catch (e) { toast(e.message); } };
  app.append(h("div", { className: "page" },
    h("header", { className: "entete" }, retour(`#/deck/${encodeURIComponent(nom)}`, "Back to the deck"), h("span", { className: "doux petit" }, `${nom} · ${mmss(total)}`)),
    h("div", { className: "titre-bloc" }, h("h1", {}, "Check, then send it."), h("p", { className: "chapo" }, "Levels are measured. What can't be measured is said plainly.")),
    h("div", { className: "colonnes" },
      h("div", { className: "large" },
        h("section", { className: "panneau", "aria-label": "Listen first" }, h("h2", {}, "Listen to these first"), aEcouter.length ? lignesEcoute : h("p", { className: "vide-msg" }, "Nothing special to point out.")),
        h("section", { className: "panneau", "aria-label": "Drops" }, h("h2", {}, "Drops"), zoneDrops),
        h("section", { className: "panneau", "aria-label": "Level check" }, h("h2", {}, "Level check"), niveaux)),
      h("aside", { className: "etroit" },
        h("section", { className: "panneau" }, h("h2", {}, "Not checked"),
          h("ul", { style: { margin: 0, paddingLeft: "18px", lineHeight: 1.7 } }, h("li", {}, `That it's ${pers?.nom || "the person"} speaking, not the interviewer`), h("li", {}, "That no phrase lands over the singing of a song"), h("li", {}, "How the recalls and voice effects sound")),
          h("span", { className: "doux petit" }, "Claude can't listen. These need your ears.")),
        h("section", { className: "panneau" }, h("h2", {}, "Render"), h("p", { className: "doux num" }, `WAV 44.1 kHz + m4a 192 kbps · ${dureeTxt(total)}`), rendre, progres, etatRendu, lecteur, montrer),
        h("section", { className: "panneau" }, h("h2", {}, "Keep this one"),
          h("p", { className: "doux" }, `Copies the WAV, the m4a and the mix to ${P.DOSSIERS.final}/ as "${nom} ${P.DOSSIERS.finalSuffix} vN". It can't be changed after; new ideas go in a new version.`), verrouiller)))));
  // level check: render without the voice, then measure under each phrase (like controle_niveaux.py)
  try {
    const sans = await A.rendHorsLigne(projet, { sans: ["v", "fx"] });
    const lignes = voix.map((c, k) => {
      const a = c.debut, b = a + A.longueur(c), r = A.rms(sans, a + 0.1, b - 0.1), rappel = c.piste === "fx";
      const chev = k && voix[k - 1].piste === c.piste && a < voix[k - 1].debut + A.longueur(voix[k - 1]) - 0.05;
      const pb = [(!rappel && r > 0.08) && `music ${r.toFixed(2)} under it (max 0.08)`, c.gain > 4 && `voice gain ${c.gain.toFixed(1)} (weak source, may hiss)`, chev && "overlaps the phrase before"].filter(Boolean);
      return { c, r, pb };
    });
    lignesDrops.forEach(l => { const c = voix.find(v => v.nom === l.phrase && v.piste === "v"); if (c) sousDrops.set(l.k, A.rms(sans, c.debut + 0.1, c.debut + A.longueur(c) - 0.1)); });
    zoneDrops.replaceChildren(tableDrops());
    const aVoir = lignes.filter(l => l.pb.length);
    niveaux.replaceChildren(
      h("p", { className: "doux" }, `${lignes.length} phrases · ${lignes.length - aVoir.length} fine · ${aVoir.length} to look at`),
      ...aVoir.map(l => h("div", { className: "bandeau", style: { marginTop: "8px" } }, h("span", { className: "alerte" }), h("span", {}, h("b", {}, `“${l.c.nom}”`), ` · ${mmss(l.c.debut)} · ${l.pb.join(" · ")}`),
        lien(`#/deck/${encodeURIComponent(nom)}`, "Show on the deck", "lien"))),
      h("details", {}, h("summary", { style: { cursor: "pointer", fontWeight: 600, padding: "10px 0" } }, "Every phrase"),
        h("div", { className: "tl tete", style: { gridTemplateColumns: "70px 60px 70px 90px minmax(0,1fr)" } }, h("span", {}, "Minute"), h("span", {}, "Lane"), h("span", {}, "Gain"), h("span", {}, "Music"), h("span", {}, "Phrase")),
        lignes.map(l => h("div", { className: "tl", style: { gridTemplateColumns: "70px 60px 70px 90px minmax(0,1fr)" } }, h("span", {}, mmss(l.c.debut)), h("span", {}, l.c.piste === "v" ? "voice" : "recall"), h("span", {}, l.c.gain.toFixed(1)), h("span", {}, l.r.toFixed(3)), h("span", {}, l.c.nom)))),
      h("p", { className: "doux petit" }, "Usual values: ≈ 0.01–0.02 under a double call, 0.03–0.06 under a phrase over the ducked music, 0.15–0.20 under a recall."));
  } catch (e) { niveaux.replaceChildren(h("p", { className: "vide-msg" }, "Could not measure: " + e.message)); }
}

// =====================================================================  library: everything the studio has, in four tabs
async function vueBibliotheque(app, params) {
  const [tout] = await Promise.all([api("/api/bibliotheque-complete"), chargePersonnes()]);
  const ONGLETS = [["musique", "Music"], ["voix", "Voices"], ["brut", "Raw"], ["rendus", "Renders"]];
  const s = { onglet: ONGLETS.some(o => o[0] === params.get("onglet")) ? params.get("onglet") : "musique", q: {}, ouverts: new Set(), plafond: 200, motsDe: new Map(), sousOnglet: {} };
  const usages = src => tout.usages[src] || [];
  const listeMixes = noms => noms.length ? h("span", { className: "pilules", style: { gap: "6px" } }, noms.map(n => lien(`#/deck/${encodeURIComponent(n)}`, n, "btn mini"))) : h("span", { className: "doux petit" }, "Not used in a mix yet");
  const dureeCourte = t => t >= 3600 ? `${Math.floor(t / 3600)} h ${String(Math.floor(t % 3600 / 60)).padStart(2, "0")}` : mmss(t);

  // one sound at a time: the playing button turns cyan, a second click stops it
  const lecteur = { bouton: null, audio: null, source: null };
  const stop = () => {
    lecteur.audio?.pause(); lecteur.audio = null; try { lecteur.source?.stop(); } catch {} lecteur.source = null; A.arreteApercu();
    document.querySelectorAll(".biblio-page audio").forEach(a => a.pause());
    const b = lecteur.bouton; lecteur.bouton = null;
    if (b) { b.classList.remove("vif"); b.replaceChildren(ico("play", 16)); b.setAttribute("aria-label", "Play"); }
  };
  nettoyage.push(stop);
  const joueur = (src, { debut = 0, duree, long = false, etiquette = "Play", repli = null } = {}) => {
    const b = h("button", { className: "btn rond", type: "button", "aria-label": etiquette, title: etiquette }, ico("play", 16));
    b.onclick = async e => {
      e.stopPropagation();
      if (lecteur.bouton === b) return stop();
      stop(); lecteur.bouton = b; b.classList.add("vif"); b.replaceChildren(ico("pause", 16)); b.setAttribute("aria-label", "Stop");
      const fin = () => { if (lecteur.bouton === b) stop(); };
      if (long) { // long files stream with seeking (Range) instead of being decoded whole
        const essaie = (f, ensuite) => {
          const a = new Audio(A.url(f)); lecteur.audio = a; a.onended = fin;
          if (debut) a.currentTime = debut;
          a.play().catch(err => { if (lecteur.audio !== a || err.name === "AbortError") return; if (ensuite) return essaie(ensuite, null); fin(); toast("This sound could not be played"); });
        };
        essaie(src, repli && repli !== src ? repli : null); // an m4a the browser can't read falls back to the WAV
      } else {
        try { const so = await A.ecoute(src, { debut, duree, surFin: fin }); if (lecteur.bouton !== b) { try { so.stop(); } catch {} } else lecteur.source = so; }
        catch (err) { fin(); toast(err.message); }
      }
    };
    return b;
  };
  // a row: play, a title that opens the details, chips on the right
  const ligne = (cle, jouer, titre, meta, chips, detail, attrs = {}) => {
    const ouvert = s.ouverts.has(cle);
    const ouvre = h("button", { className: "ligne-titre", type: "button", "aria-expanded": detail ? String(ouvert) : null, disabled: !detail, onclick: () => { ouvert ? s.ouverts.delete(cle) : s.ouverts.add(cle); rendu(); } },
      h("span", { className: "t", title: attrs.title || null }, titre), meta ? h("span", { className: "doux petit" }, meta) : null);
    return h("li", { className: "ligne-biblio" + (ouvert ? " ouverte" : "") }, jouer || h("span"), ouvre,
      chips?.length ? h("span", { className: "pilules chips" }, chips) : h("span"), ouvert && detail ? h("div", { className: "detail" }, detail()) : null);
  };
  const tag = (t, noir) => h("span", { className: "etiquette" + (noir ? " noire" : "") }, t);
  const rien = t => h("p", { className: "vide-msg" }, t);

  // ---------- tabs
  const morceaux = tout.morceaux.map(m => ({ ...m, court: P.nomMorceau(m.src) })).sort((a, b) => a.court.localeCompare(b.court));
  function ongletMusique(q) {
    const res = morceaux.filter(m => norm(m.court + " " + m.nom + " " + m.utilise.join(" ")).includes(q));
    return { compte: `${res.length} of ${morceaux.length} songs`, action: lien("#/musique", "Add music", "btn noir"),
      corps: res.length ? h("ul", { className: "liste biblio-liste" }, res.map(m => {
        const n = (m.drops || []).length, sung = m.chante?.length ? Math.round(P.partChantee(m) * 100) : null;
        const meta = [m.bpm && `${Math.round(m.bpm)} BPM`, m.tonalite, m.analyse ? `${n} drop${n === 1 ? "" : "s"}` : "not analysed", m.duree && mmss(m.duree), sung != null && `sung ${sung} %`].filter(Boolean).join(" · ");
        return ligne("m:" + m.src, joueur(m.src, { long: true }), m.court, meta,
          [m.instrumental ? tag("Instrumental") : null, m.utilise.length ? tag(`${m.utilise.length} mix${m.utilise.length > 1 ? "es" : ""}`) : null],
          () => [ondeFichier(m.src, m.drops || [], 64),
            h("div", { className: "champ" }, "Used in", listeMixes(m.utilise)),
            m.instrumental ? h("div", { className: "entete" }, h("span", { className: "doux petit" }, "Instrumental · " + m.instrumental.split("/").pop()), joueur(m.instrumental, { long: true, etiquette: "Play the instrumental" })) : h("span", { className: "doux petit" }, "No instrumental yet"),
            h("span", { className: "doux petit" }, m.src)], { title: P.nomComplet(m.src) });
      })) : rien("No song matches.") };
  }
  function ongletVoix(q) {
    const res = personnes.filter(p => norm(p.nom).includes(q) || p.phrases.some(x => norm(x.texte).includes(q)));
    const total = personnes.reduce((a, p) => a + p.phrases.length, 0);
    return { compte: `${res.length} of ${personnes.length} people · ${total} phrases`, action: lien("#/personne", "Add a person", "btn noir"),
      corps: res.length ? h("ul", { className: "liste biblio-liste" }, res.map(p => {
        const gardees = p.phrases.filter(x => x.statut === "garde").length, ecartees = p.phrases.filter(x => x.statut === "ecarte").length;
        const trouvees = q && !norm(p.nom).includes(q) ? p.phrases.filter(x => norm(x.texte).includes(q)).length : 0;
        const meta = [p.langue === "FR" ? "French" : p.langue === "EN" ? "English" : p.langue, `${p.phrases.length} phrases`, `${gardees} kept`, `${ecartees} skipped`, trouvees && `${trouvees} matching`].filter(Boolean).join(" · ");
        const premiere = p.phrases.find(x => x.statut !== "ecarte");
        return ligne("p:" + p.dossier, premiere ? joueur(premiere.src, { etiquette: "Play a phrase" }) : null, p.nom, meta,
          [p.phrases.some(x => usages(x.src).length) ? tag("in mixes") : null], () => detailPersonne(p, norm(p.nom).includes(q) ? "" : q));
      })) : rien("Nobody matches.") };
  }
  function detailPersonne(p, q) {
    const sous = s.sousOnglet[p.dossier] || "phrases", zone = h("div", { className: "detail-zone" });
    const seg = h("div", { className: "segment", style: { maxWidth: "320px" } },
      h("button", { type: "button", "aria-pressed": String(sous === "phrases"), onclick: () => { s.sousOnglet[p.dossier] = "phrases"; rendu(); } }, "Phrases"),
      h("button", { type: "button", "aria-pressed": String(sous === "mots"), onclick: () => { s.sousOnglet[p.dossier] = "mots"; rendu(); } }, "Words"));
    if (sous === "phrases") {
      const res = p.phrases.filter(x => norm(x.texte).includes(q));
      zone.append(h("span", { className: "doux petit" }, `${res.length} phrase${res.length === 1 ? "" : "s"}${res.length > 200 ? " · first 200 shown" : ""}`),
        res.length ? h("ul", { className: "liste sous-liste" }, res.slice(0, 200).map(x => h("li", {}, joueur(x.src),
          h("span", { style: { minWidth: 0 } }, h("span", { className: "phrase", style: { display: "block", color: x.statut === "ecarte" ? "var(--doux)" : null } }, `“${x.texte}”`),
            h("span", { className: "doux petit" }, [`${(x.duree || 0).toFixed(1)} s`, x.fort && "strong", x.statut === "garde" ? "kept" : x.statut === "ecarte" ? "skipped" : null,
              usages(x.src).length ? "used in " + usages(x.src).join(", ") : null].filter(Boolean).join(" · ")))))) : rien("No phrase matches."));
    } else motsPersonne(p, q, zone);
    return [seg, zone];
  }
  async function motsPersonne(p, q, zone) {
    let r = s.motsDe.get(p.dossier);
    if (!r) {
      zone.replaceChildren(rien("Loading the words…"));
      try { r = await api("/api/mots-personne?dossier=" + encodeURIComponent(p.dossier)); s.motsDe.set(p.dossier, r); } catch (e) { zone.replaceChildren(rien(e.message)); return; }
    }
    const kids = [];
    if (r.manque) {
      const b = h("button", { className: "btn mini noir", type: "button" }, `Read the words of ${r.manque} phrase${r.manque > 1 ? "s" : ""}`);
      b.onclick = async () => { try { const j = await post("/api/jobs/mots", { dossier: p.dossier }); b.disabled = true; b.textContent = "Reading…";
        suitJob(j.id, x => { const e = x.etapes?.[0]; b.textContent = e?.detail ? `Reading… ${e.detail}` : "Reading…"; if (x.fini) { s.motsDe.delete(p.dossier); if (x.erreur) toast(x.erreur); rendu(); } }); } catch (e) { toast(e.message); } };
      kids.push(h("div", { className: "bandeau", style: { gridTemplateColumns: "minmax(0,1fr) auto" } }, h("span", { className: "petit" }, `${r.total - r.manque} of ${r.total} phrases have their words timed. Reading the rest takes about ${Math.max(1, Math.round(r.manque * 4 / 60))} min, once.`), b));
    }
    const vus = new Map();
    for (const w of r.mots) { const k = norm(w.mot).replace(/[^\p{L}\p{N}']/gu, ""); if (!k || !k.includes(q.trim())) continue; if (!vus.has(k)) vus.set(k, []); vus.get(k).push(w); }
    const groupes = [...vus.entries()].sort((a, b) => a[0].localeCompare(b[0]));
    kids.push(h("span", { className: "doux petit" }, `${groupes.length} different word${groupes.length === 1 ? "" : "s"}${groupes.length > 150 ? " · first 150 shown" : ""} · click a word to hear it`));
    kids.push(h("div", { className: "pilules" }, groupes.slice(0, 150).map(([, ws]) => {
      const w = ws[0], c = h("button", { className: "pilule", type: "button", title: `from “${w.phrase}”` + (ws.length > 1 ? ` · said ${ws.length} times` : "") }, w.mot.replace(/[.,!?;:]+$/, "") + (ws.length > 1 ? ` ×${ws.length}` : ""));
      c.onclick = () => { stop(); document.querySelectorAll(".pilule.vif").forEach(x => x.classList.remove("vif")); c.classList.add("vif");
        A.ecoute(w.src, { debut: Math.max(0, w.debut - 0.03), duree: w.fin - w.debut + 0.15, surFin: () => c.classList.remove("vif") }).catch(e => { c.classList.remove("vif"); toast(e.message); }); };
      c.classList.toggle("vif", false); return c;
    })));
    if (!groupes.length && !r.manque) kids.push(rien("No word found."));
    zone.replaceChildren(...kids);
  }
  function ongletBrut(q) {
    const sources = tout.sources.filter(x => norm(x.nom + " " + x.id).includes(q));
    const extraits = tout.extraits.filter(x => norm(x.texte + " " + x.video).includes(q));
    const plus = h("button", { className: "btn", type: "button", onclick: () => { s.plafond += 200; rendu(); } }, `Show 200 more · ${extraits.length - s.plafond} left`);
    return { compte: `${sources.length} recordings · ${extraits.length} extracts`, action: null,
      corps: [h("h3", {}, `Source recordings · ${sources.length}`),
        sources.length ? h("ul", { className: "liste biblio-liste" }, sources.map(x => ligne("s:" + x.src, joueur(x.src, { long: true }), x.nom,
          [x.dossier + "/", dureeCourte(x.duree)].join(" · "),
          [tag(x.transcript ? "transcript" : "no transcript", false), tag(x.voix ? "isolated voice" : "no isolated voice", false)].map((e, k) => { if (!(k ? x.voix : x.transcript)) e.classList.add("bord"); return e; }),
          () => [h("audio", { controls: true, preload: "metadata", src: A.url(x.src), style: { width: "100%" }, onplay: e => { if (lecteur.bouton) { const a = e.target; stop(); a.play(); } } }),
            x.voix ? h("div", { className: "entete" }, h("span", { className: "doux petit" }, "Isolated voice · " + x.voix), joueur(x.voix, { long: true, etiquette: "Play the isolated voice" })) : null,
            h("span", { className: "doux petit" }, [x.src, x.transcript].filter(Boolean).join(" · "))]))) : rien("No recording matches."),
        h("h3", { style: { marginTop: "12px" } }, `Extracts not cleaned yet · ${extraits.length}`),
        h("span", { className: "doux petit" }, "Cut from the recordings by sentence, before cleaning. The clean ones are in Voices."),
        extraits.length ? h("ul", { className: "liste biblio-liste" }, extraits.slice(0, s.plafond).map(x => ligne("e:" + x.src, joueur(x.src), `“${x.texte}”`, `${x.video} · ${x.duree.toFixed(1)} s`, null, null))) : rien("No extract matches."),
        extraits.length > s.plafond ? plus : null] };
  }
  function ongletRendus(q) {
    const res = tout.rendus.filter(r => norm(r.nom + " " + (r.mix || "")).includes(q));
    return { compte: `${res.length} of ${tout.rendus.length} renders`, action: null,
      corps: res.length ? h("ul", { className: "liste biblio-liste" }, res.map(r => {
        const src = r.m4a || r.wav;
        const montre = h("button", { className: "btn mini", type: "button", onclick: async e => { e.stopPropagation(); try { await post("/api/montrer", { chemin: src }); toast("Shown"); } catch (err) { toast(err.message); } } }, P.DOSSIERS.reveal || "Show the file");
        return ligne("r:" + r.dossier + r.nom, joueur(src, { long: true, repli: r.wav }), r.nom,
          [r.date && new Date(r.date).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }), r.duree && mmss(r.duree), [r.wav && "wav", r.m4a && "m4a"].filter(Boolean).join(" + ")].filter(Boolean).join(" · "),
          [r.dossier === P.DOSSIERS.final ? h("span", { className: "etiquette noire" }, ico("cadenas", 13), "final") : null,
            r.mix ? lien(`#/deck/${encodeURIComponent(r.mix)}`, r.mix === r.nom ? "Open the mix" : r.mix, "btn mini") : h("span", { className: "doux petit" }, "no mix"), montre], null);
      })) : rien("No render matches.") };
  }

  // ---------- page
  const recherche = h("input", { type: "search", "aria-label": "Search", style: { flex: "1 1 260px" } });
  const compte = h("span", { className: "doux petit num" }), action = h("span"), corps = h("div", { className: "biblio-corps" }), onglets = h("div", { className: "segment onglets-biblio", role: "tablist" });
  const PLACE = { musique: "Search a song or a mix…", voix: "Search a person or a phrase…", brut: "Search a recording or an extract…", rendus: "Search a render or a mix…" };
  const COMPTES = { musique: morceaux.length, voix: personnes.length, brut: tout.sources.length + tout.extraits.length, rendus: tout.rendus.length };
  function rendu() {
    onglets.replaceChildren(...ONGLETS.map(([k, t]) => h("button", { type: "button", role: "tab", "aria-selected": String(s.onglet === k), "aria-pressed": String(s.onglet === k),
      onclick: () => { if (s.onglet === k) return; stop(); s.onglet = k; s.plafond = 200; history.replaceState(null, "", `#/bibliotheque?onglet=${k}`); recherche.value = s.q[k] || ""; rendu(); } },
      t, h("span", { className: "num compte-onglet" }, COMPTES[k]))));
    recherche.placeholder = PLACE[s.onglet];
    const r = { musique: ongletMusique, voix: ongletVoix, brut: ongletBrut, rendus: ongletRendus }[s.onglet](norm(recherche.value).trim());
    compte.textContent = r.compte; action.replaceChildren(r.action || "");
    if (lecteur.bouton && !lecteur.bouton.isConnected) stop();
    corps.replaceChildren(r.corps);
  }
  recherche.oninput = () => {
    s.q[s.onglet] = recherche.value; s.plafond = 200;
    const q = norm(recherche.value).trim(); // searching a phrase opens the people who said it
    if (s.onglet === "voix" && q.length > 1) personnes.forEach(p => { if (!norm(p.nom).includes(q) && p.phrases.some(x => norm(x.texte).includes(q))) s.ouverts.add("p:" + p.dossier); });
    rendu();
  };
  rendu();
  app.append(h("div", { className: "page biblio-page" },
    barreNav("#/bibliotheque"),
    h("div", { className: "titre-bloc" }, h("h1", {}, "Library."), h("p", { className: "chapo" }, "Every song, voice, raw recording and render the studio has. Play anything; open a row for its details.")),
    onglets,
    h("section", { className: "panneau", "aria-label": "Library" }, h("div", { className: "entete" }, recherche, h("div", { className: "groupe" }, compte, action)), corps)));
}

// the mixes folder layout comes from the server (studio.json), then the first screen
api("/api/config").then(P.configure, () => {}).finally(route);

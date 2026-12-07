// Shared by the studio and the "Lines" (lines.html) / "Characters" (characters.html) pages.
"use strict";

// Tabs notify each other when the project changes, otherwise one tab's save would overwrite another's.
const canal = "BroadcastChannel" in window ? new BroadcastChannel("doublage") : { postMessage() {}, onmessage: null };

const melange = (l) => {
  for (let i = l.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [l[i], l[j]] = [l[j], l[i]];
  }
  return l;
};

/**
 * Randomly assigns who dubs which character, balancing the workload: biggest roles first,
 * each to the dubber with the fewest lines so far (ties broken at random).
 */
function tirerAuSort(projet, equipe) {
  if (!equipe.length) return;
  const nb = (p) => projet.repliques.filter((r) => r.perso === p.id).length;
  const charge = new Map(melange([...equipe]).map((n) => [n, 0]));
  const persos = melange([...projet.personnages]).sort((a, b) => nb(b) - nb(a));
  for (const p of persos) {
    const [qui] = [...charge.entries()].sort((a, b) => a[1] - b[1])[0];
    p.doubleur = qui;
    charge.set(qui, charge.get(qui) + nb(p));
  }
}

/** Display name: "Personnage 3" (generic name written by prepare.py, kept as is in projet.json) becomes "Character 3". */
const nomAffiche = (p) => (p?.nom || "?").replace(/^Personnage (\d+)$/, "Character $1");

/** Moment where the character speaks the longest: their default "photo". */
function momentPhoto(projet, perso) {
  if (perso.vignette != null) return perso.vignette;
  const l = projet.repliques.filter((r) => r.perso === perso.id).sort((a, b) => (b.end - b.start) - (a.end - a.start))[0];
  return l ? (l.start + l.end) / 2 : 0;
}
const urlPhoto = (t) => `/api/vignette?t=${(+t).toFixed(2)}`;

/** Icon from icones.svg, decorative: the button carries its own label. */
const ico = (nom) => `<svg class="ico" aria-hidden="true"><use href="/icones.svg#${nom}"/></svg>`;

// ------------------------------------------------------------------ shared navigation bar
// The same bar on top of every page of a video (studio, who is here, who plays whom, method, Lines, Characters),
// drawn by a single function so the pages stay consistent. Text only, no icons, plain-text title (no logo).
// No "Casting" pill: it dropped people into the session flow unexpectedly; outside a session, roles are changed
// on the Characters page. The session setup screens show the bar without Save and Play.
// Everything opens in the same tab, so navigating never piles up new windows.
const FENETRES = { "/lines.html": "doublage-repliques", "/characters.html": "doublage-personnages" };
const dansStudio = !FENETRES[location.pathname];
try { window.name = dansStudio ? "doublage-studio" : FENETRES[location.pathname]; } catch (_) {}

const ONGLETS_VIDEO = [
  ["studio", "Studio", "Record line by line"],
  ["lines", "Lines", "The whole script, on its own page"],
  ["characters", "Characters", "Characters, their picture and who dubs them"],
];

/**
 * Draws the bar into `el` (a <nav>): Home + video title on the left; on the right Studio · Lines · Characters
 * (aria-current on `actif`), Settings (opens the settings panel in the studio, #/v/<dossier>/studio/settings, so settings
 * are reachable from the studio too; elsewhere it leads there in the same tab), Save (saves, then starts the video export),
 * then "Play" in black (enters the session). On the session setup screens (`actif` = "method") Save and Play are left out. `dossier` = folder of the open project (addresses #/v/<dossier>/…).
 * `champTitre` (studio) replaces the title with the field that edits it.
 */
function barreVideo(el, { dossier, titre, actif, champTitre }) {
  const route = (s) => (dansStudio ? "" : "/") + (dossier ? `#/v/${encodeURIComponent(dossier)}/${s}` : "#/library");
  const versStudio = "";
  const page = () => "";
  const liens = {
    studio: `href="${route("studio")}"${versStudio}`,
    lines: `href="/lines.html"${page()}`,
    characters: `href="/characters.html"${page()}`,
  };
  // session setup screens (who is here, who plays whom, how it works): no Save or Play, the step's own
  // "Let's go" / "Start pass 1" is the only primary action and nothing is recorded yet
  const seance = actif === "method";
  el.classList.add("barre-video");
  el.classList.toggle("bv-seance", seance);
  if (!el.getAttribute("aria-label")) el.setAttribute("aria-label", "Video");
  // same simple layout as the library header: Home and the title on the left, pills on the right,
  // "Play" in black on the far right like "New video"
  el.innerHTML = `<div class="bv-gauche"><a class="marque bv-home" href="${dansStudio ? "" : "/"}#/library"${versStudio}>Home</a><span class="bv-titre"></span></div>
    <div class="bv-droite">
      <ul class="bv-onglets">${ONGLETS_VIDEO.map(([k, nom, aide]) =>
        `<li><a class="btn grand bv-onglet" ${liens[k]} title="${aide}"${k === actif ? ` aria-current="page"` : ""}>${nom}</a></li>`).join("")}</ul>
      <a class="btn grand bv-onglet bv-reglages" href="${route("studio/settings")}" aria-controls="reglages" aria-expanded="false" title="Settings: the same panel as on the library">Settings</a>
${seance ? "" : `
      <a class="btn grand bv-export" href="${route("export")}"${versStudio} title="Save, then make the dubbed .mp4">Save</a>
      <a class="btn noir grand bv-passes" href="${route("method")}"${versStudio} title="Play the scene: listen, rehearse, record">Play</a>`}
    </div>`;
  const t = el.querySelector(".bv-titre");
  t.textContent = titre || "";
  t.title = titre || "";
  if (champTitre) t.replaceWith(champTitre);
  // on Lines and Characters, "Save" opens the studio in the same tab, which saves then exports as soon as it is ready
  if (!dansStudio && !seance) {
    const save = el.querySelector(".bv-export");
    save.href = route("studio");
    save.onclick = () => { try { sessionStorage.setItem("doublage-exporter-apres", "1"); } catch (_) {} };
  }
}

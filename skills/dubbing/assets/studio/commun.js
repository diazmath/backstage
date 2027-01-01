// Casting, icons and thumbnail framing for the guided session.
"use strict";

// Tabs notify each other when the project changes, otherwise one tab's save would overwrite another's.
const canal =
  /*  */
  "BroadcastChannel" in window ? new BroadcastChannel("doublage") : { postMessage() {}, onmessage: null };

const melange = (l) => {
  for (let i = l.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [l[i], l[j]] = [l[j], l[i]];
  }
  return l;
};

const tempsParole = (lignes) => lignes.reduce((s, r) => s + Math.max(0, r.end - r.start), 0);
function partParole(projet, lignes) {
  const part = 100 * tempsParole(lignes) / (tempsParole(projet.repliques) || 1);
  return part > 0 && part < 1 ? "<1%" : Math.round(part) + "%";
}

/** Assign a character once for the whole scene. Minimise consecutive roles first,
 * then balance speaking time. Keep the existing cast when filling vacancies. */
function tirerAuSort(projet, equipe, libres = projet.personnages) {
  if (!equipe.length || !libres.length) return;
  const ordre = [...projet.repliques].sort((a, b) => a.start - b.start);
  const roles = new Map(projet.personnages.map(p => [p.id, { p, temps: 0, voisins: new Map() }]));
  for (const [i, r] of ordre.entries()) {
    const role = roles.get(r.perso), avant = roles.get(ordre[i - 1]?.perso);
    if (!role) continue;
    role.temps += Math.max(0, r.end - r.start);
    if (!avant || role === avant) continue;
    const poids = r.start < ordre[i - 1].end ? 4 : r.start - ordre[i - 1].end < 2 ? 2 : 1;
    for (const [a, b] of [[role, avant], [avant, role]]) {
      a.voisins.set(b, (a.voisins.get(b) || 0) + poids);
    }
  }
  const noms = melange([...equipe]);
  const charges = noms.map(() => 0);
  const liste = melange([...roles.values()]).sort((a, b) => b.voisins.size - a.voisins.size || b.temps - a.temps);
  const aPlacer = liste.filter(r => libres.includes(r.p));
  for (const r of liste) {
    if (libres.includes(r.p)) continue;
    r.index = noms.indexOf(r.p.doubleur);
    if (r.index >= 0) charges[r.index] += r.temps;
  }
  // Explore distinct assignments only (unused names are interchangeable).
  // Bound the search on large casts. The first path is already a greedy solution.
  let budget = 12000, conflits = Infinity, ecart = Infinity, choix;
  function placer(i, cout) {
    if (cout > conflits || --budget < 0) return;
    if (i === aPlacer.length) {
      const score = charges.reduce((s, v) => s + v * v, 0);
      if (cout < conflits || score < ecart) {
        conflits = cout; ecart = score; choix = aPlacer.map(r => r.index);
      }
      return;
    }
    const role = aPlacer[i], penalites = noms.map(() => 0);
    for (const [autre, poids] of role.voisins) {
      if (autre.index >= 0) penalites[autre.index] += poids;
    }
    const candidats = noms.map((_, j) => j).sort((a, b) => penalites[a] - penalites[b] || charges[a] - charges[b]);
    let libre = false;
    for (const j of candidats) {
      if (!charges[j] && !penalites[j]) {
        if (libre) continue;
        libre = true;
      }
      const avant = charges[j];
      charges[j] += role.temps;
      role.index = j;
      placer(i + 1, cout + penalites[j]);
      delete role.index;
      charges[j] = avant;
      if (budget <= 0) break;
    }
  }
  placer(0, 0);
  aPlacer.forEach((r, i) => { r.p.doubleur = noms[choix[i]]; });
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

function ajusterVignette(img) {
  img.style.transform = "";
  const c = document.createElement("canvas");
  c.width = 32; c.height = 64;
  const g = c.getContext("2d");
  g.drawImage(img, 0, 0, 32, 64);
  const px = g.getImageData(0, 0, 32, 64).data;
  const sombre = y => px.subarray(y * 128, y * 128 + 128).every((n, i) => i % 4 === 3 || n < 22);
  let b = 0;
  while (b < 16 && sombre(b) && sombre(63 - b)) b++;
  if (b >= 2 && b < 16) img.style.transform = "scale(" + Math.max(1, (img.naturalWidth / img.naturalHeight) * 9 / 16 / (1 - b / 32)) + ")";
}

document.addEventListener("load", e => {
  if (e.target.matches?.(".photo img,.scene-air .vignette img")) ajusterVignette(e.target);
}, true);

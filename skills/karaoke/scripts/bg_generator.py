"""Colourful lyric-video style backgrounds: pattern families x palettes, drawn at random from a seed.

A background = {"famille", "palette", "graine"} (family, palette, seed): these three values are enough to redraw
it identically (drawing: bg_painter.py, with skia). This module needs plain Python only: studio.py and prepare.py
use it to give each part of the song a background, render.py to draw it.

Rules:
  - one background per part of the song (intro, verse, chorus, break, outro);
  - every chorus shares the same background (a sense of return);
  - two consecutive parts never share a family;
  - fast tempo -> lively families and palettes; slow tempo -> calmer, darker ones.

Colours (for more variety): in "mix" mode (default), ~70 % of backgrounds get a random palette
(palette_aleatoire, stored in the background: {"palette": "libre", "couleurs": {...}}) and any family can take any
palette; in "classic" mode, only the classic palettes. palette_de(fond) reads both.

The person's theme (<songs folder>/theme/theme.json, optional; charger_theme): their palette replaces the built-in
ones for every family, "families" limits the families, "images" adds a "Your images" family (their photos, drawn by
bg_painter), and the text colours (TEXTE) derive from the palette. No theme file: the built-in look, unchanged.
"""
from __future__ import annotations

import colorsys
import hashlib
import json
import random
import re
import sys
from pathlib import Path

# base colours (ARGB)
CREME, VERT, VERTCLAIR, ROSE, ROUGE, JAUNE = 0xFFFFF3CF, 0xFF12301F, 0xFF1F9D55, 0xFFFF4F8B, 0xFFE63946, 0xFFFFC93C
BLEU, ORANGE, VIOLET, NUIT, TURQUOISE, MENTHE = 0xFF6EC6F2, 0xFFFF8A3D, 0xFF5B2DA8, 0xFF1B2A6B, 0xFF14B8A6, 0xFF8FE0B4
PRUNE, BORDEAUX, NOIR, BLANC = 0xFF2E1463, 0xFF3A0A12, 0xFF111111, 0xFFFFFFFF

# palette: background, pattern (tone on tone), three accents, dark colour (ink, blocks), light background?
PALETTES = {
    "framboise": dict(fond=0xFFFF5C8A, motif=0xFFF0325A, a1=JAUNE, a2=VERTCLAIR, a3=CREME, sombre=VERT, clair=False),
    "citron": dict(fond=0xFFFFF0B8, motif=JAUNE, a1=ROUGE, a2=VERTCLAIR, a3=0xFFFF7EB0, sombre=VERT, clair=True),
    "sapin": dict(fond=VERTCLAIR, motif=VERT, a1=CREME, a2=ROSE, a3=JAUNE, sombre=VERT, clair=False),
    "soleil": dict(fond=JAUNE, motif=ROUGE, a1=CREME, a2=VERT, a3=ROSE, sombre=VERT, clair=True),
    "lagon": dict(fond=TURQUOISE, motif=0xFF0E9A8B, a1=JAUNE, a2=CREME, a3=ROSE, sombre=0xFF0A3F3A, clair=False),
    "vanille": dict(fond=CREME, motif=0xFFD3E6A6, a1=ORANGE, a2=VERTCLAIR, a3=ROSE, sombre=VERT, clair=True),
    "ciel": dict(fond=BLEU, motif=0xFF4FB0E6, a1=JAUNE, a2=ROSE, a3=CREME, sombre=PRUNE, clair=True),
    "cosmos": dict(fond=VIOLET, motif=0xFF7443CC, a1=ORANGE, a2=JAUNE, a3=ROSE, sombre=0xFF24104F, clair=False),
    "braise": dict(fond=ROUGE, motif=ORANGE, a1=JAUNE, a2=CREME, a3=ROSE, sombre=BORDEAUX, clair=False),
    "minuit": dict(fond=NUIT, motif=0xFF263A8C, a1=CREME, a2=ROSE, a3=JAUNE, sombre=0xFF101A45, clair=False),
    "abricot": dict(fond=ORANGE, motif=0xFFF4731F, a1=BLEU, a2=ROSE, a3=CREME, sombre=VERT, clair=False),
    "menthe": dict(fond=MENTHE, motif=0xFF6FD3A0, a1=VIOLET, a2=ROSE, a3=ORANGE, sombre=PRUNE, clair=True),
}

# family: display name, site filter, palettes that suit it, energy (0 calm .. 1 lively)
FAMILLES = {
    "rayures": dict(nom="Stripes", filtre="Stripes", palettes=["framboise", "lagon", "braise", "ciel", "cosmos"], energie=0.8),
    "biais": dict(nom="Slanted stripes", filtre="Stripes", palettes=["sapin", "minuit", "cosmos", "framboise", "abricot"], energie=0.6),
    "zigzag": dict(nom="Zigzag", filtre="Stripes", palettes=["lagon", "framboise", "ciel", "abricot", "cosmos"], energie=0.8),
    "grille": dict(nom="Tilted grid", filtre="Stripes", palettes=["abricot", "ciel", "lagon", "menthe"], energie=0.5),
    "damier": dict(nom="Wavy checks", filtre="Checks", palettes=["citron", "menthe", "ciel", "framboise"], energie=0.6),
    "losanges": dict(nom="Diamonds", filtre="Checks", palettes=["menthe", "ciel", "citron", "lagon"], energie=0.5),
    "pois": dict(nom="Dots", filtre="Dots", palettes=["soleil", "ciel", "menthe", "framboise", "minuit"], energie=0.8),
    "confettis": dict(nom="Confetti", filtre="Dots", palettes=["ciel", "minuit", "cosmos", "menthe", "vanille"], energie=1.0),
    "rayons": dict(nom="Sun rays", filtre="Rays & spirals", palettes=["braise", "soleil", "framboise", "cosmos"], energie=1.0),
    "spirale": dict(nom="Spiral", filtre="Rays & spirals", palettes=["cosmos", "lagon", "minuit", "braise"], energie=0.7),
    "nuit": dict(nom="Night frame", filtre="Night", palettes=["sapin", "minuit", "cosmos"], energie=0.3),
    "rosaces": dict(nom="Rose windows", filtre="Night", palettes=["minuit", "cosmos", "sapin"], energie=0.2),
    "foret": dict(nom="Forest", filtre="Landscapes", palettes=["vanille", "menthe", "citron"], energie=0.3),
    "couchant": dict(nom="Sunset waves", filtre="Landscapes", palettes=["cosmos", "minuit", "braise"], energie=0.2),
}
FILTRES = ["Stripes", "Checks", "Dots", "Rays & spirals", "Night", "Landscapes"]

# word styles: automatic, cream labels, bare words, dark blocks
STYLES = {"auto": "Automatic", "etiquettes": "Cream labels", "nus": "Bare words", "blocs": "Dark blocks"}
CHARGES = {"rayures", "zigzag", "grille", "pois", "confettis", "losanges", "foret"}  # busy patterns: words need a label


MODES_COULEURS = ("mix", "classic")
CLES_PALETTE = ("fond", "motif", "a1", "a2", "a3", "sombre", "clair")
ACCENTS_CLASSIC = [CREME, JAUNE, ROSE, ROUGE, VERTCLAIR, BLEU, ORANGE, MENTHE]


# ---------------------------------------------------------------- random palettes
def _hls(h: float, l: float, s: float) -> int:
    r, g, b = colorsys.hls_to_rgb(h % 1.0, min(1.0, max(0.0, l)), min(1.0, max(0.0, s)))
    return 0xFF000000 | int(r * 255 + 0.5) << 16 | int(g * 255 + 0.5) << 8 | int(b * 255 + 0.5)


def luminance(c: int) -> float:
    def lin(v):
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * lin((c >> 16) & 255) + 0.7152 * lin((c >> 8) & 255) + 0.0722 * lin(c & 255)


def contraste(a: int, b: int) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def teinte(c: int) -> float:
    return colorsys.rgb_to_hls(((c >> 16) & 255) / 255, ((c >> 8) & 255) / 255, (c & 255) / 255)[0]


def _ecart_teinte(a: int, b: int) -> float:
    d = abs(teinte(a) - teinte(b)) % 1.0
    return min(d, 1 - d)


def palette_aleatoire(rng: random.Random) -> dict:
    """A new palette in the classic spirit: a bold background (vivid, light or dark), a tone-on-tone pattern,
    three saturated accents that stand out from the background (free hues mixed with the classic accents), a very dark ink."""
    h = rng.random()
    genre = rng.choices(["vif", "clair", "sombre"], [0.55, 0.25, 0.20])[0]
    if genre == "vif":
        s, l = rng.uniform(0.65, 0.95), rng.uniform(0.45, 0.62)
        if 0.18 < h < 0.48:  # greens and yellow-greens turn neon fast: tone them down
            s, l = min(s, 0.6), min(l, 0.44)
    elif genre == "clair":
        s, l = rng.uniform(0.55, 0.90), rng.uniform(0.82, 0.92)
    else:
        s, l = rng.uniform(0.45, 0.80), rng.uniform(0.14, 0.26)
    fond = _hls(h, l, s)
    sens = -1 if genre == "clair" or (genre == "vif" and rng.random() < 0.5) else 1
    motif = _hls(h + rng.uniform(-0.02, 0.02), l + sens * rng.uniform(0.06, 0.10), s)
    sombre = _hls(h + rng.uniform(-0.03, 0.03), rng.uniform(0.08, 0.14), min(1.0, s * 0.9 + 0.1))
    libres = [_hls(h + d + rng.uniform(-0.04, 0.04), rng.uniform(0.52, 0.66), rng.uniform(0.75, 0.95))
              for d in (0.5, 1 / 3, 2 / 3, 0.15, 0.85)]
    candidats = libres + ACCENTS_CLASSIC
    rng.shuffle(candidats)
    accents = []
    for c in candidats:  # each accent must show on the background and not duplicate another accent
        if (contraste(c, fond) >= 1.7 or _ecart_teinte(c, fond) > 0.14) and _ecart_teinte(c, motif) > 0.06 \
                and all(_ecart_teinte(c, a) > 0.06 or abs(luminance(c) - luminance(a)) > 0.2 for a in accents):
            accents.append(c)
        if len(accents) == 3:
            break
    for c in (CREME, JAUNE, ROSE):
        if len(accents) < 3 and c not in accents:
            accents.append(c)
    return dict(fond=fond, motif=motif, a1=accents[0], a2=accents[1], a3=accents[2], sombre=sombre,
                clair=luminance(fond) > 0.30)


def palette_de(fond: dict) -> dict:
    """A background's colours: its random palette if stored in it, otherwise the named palette."""
    c = fond.get("couleurs")
    if isinstance(c, dict) and all(k in c for k in CLES_PALETTE):
        return c
    return PALETTES.get(fond.get("palette"), PALETTES["sapin"])


def couleurs_valides(c) -> bool:
    return isinstance(c, dict) and all(k in c for k in CLES_PALETTE) and \
        all(isinstance(c[k], int) and 0 <= c[k] <= 0xFFFFFFFF for k in CLES_PALETTE if k != "clair")


def style_auto(fond: dict) -> str:
    """The word style that reads best on this background."""
    pal = palette_de(fond)
    if fond["famille"] in CHARGES:
        return "blocs" if pal["clair"] else "etiquettes"
    return "nus"


def fond_aleatoire(rng: random.Random, energie: float = 0.5, eviter: set | None = None,
                   filtre: str | None = None, couleurs: str = "mix") -> dict:
    """A random background, preferably from a family close to the wanted energy.
    couleurs "mix": random palette ~70 % of the time, otherwise any classic palette;
    "classic": one of the classic palettes that suit this family."""
    noms = [f for f in AUTORISEES if (not filtre or FAMILLES[f]["filtre"] == filtre)
            and f not in (eviter or set())] or list(AUTORISEES)
    poids = [(3.0 if f == IMAGES else 1.0) / (0.25 + abs(FAMILLES[f]["energie"] - energie)) for f in noms]
    famille = rng.choices(noms, poids)[0]
    if famille == IMAGES:  # one of the person's images, under a scrim in the theme's dark colour
        images = [i for i in THEME["images"] if f"image:{i}" not in (eviter or set())] or THEME["images"]
        pal = dict(palette_theme(rng) if THEME.get("palette") else palette_aleatoire(rng), clair=False)
        return {"famille": IMAGES, "palette": "libre", "couleurs": pal, "image": rng.choice(images),
                "graine": rng.randrange(1, 10**6)}
    if THEME and THEME.get("palette"):
        return {"famille": famille, "palette": "libre", "couleurs": palette_theme(rng), "graine": rng.randrange(1, 10**6)}
    if couleurs == "mix" and rng.random() < 0.7:
        return {"famille": famille, "palette": "libre", "couleurs": palette_aleatoire(rng),
                "graine": rng.randrange(1, 10**6)}
    palettes = list(PALETTES) if couleurs == "mix" else FAMILLES[famille]["palettes"]
    return {"famille": famille, "palette": rng.choice(palettes), "graine": rng.randrange(1, 10**6)}


def groupe_de(partie: dict) -> str:
    """All choruses share one background: their group is "refrain"; other parts have their own."""
    return "refrain" if partie["genre"] == "refrain" else partie["id"]


def energie_de(tempo: float, genre: str) -> float:
    e = min(1.0, max(0.0, (float(tempo or 110) - 80) / 60))
    return min(1.0, e + 0.25) if genre == "refrain" else (e * 0.7 if genre in ("intro", "outro", "pont") else e)


def generer_look(parties: list[dict], tempo: float, graine: int, garder: dict | None = None,
                 unique: bool = False, fond_unique: dict | None = None, couleurs: str = "mix") -> dict:
    """One background per group of parts. garder: pinned {group: background}, kept as is.
    unique: a single background for the whole song (key "_unique"); the per-part backgrounds stay stored
    in case the user switches back to one per part."""
    rng = random.Random(graine)
    garder = garder or {}
    fonds: dict[str, dict] = {}
    precedente = None
    for p in parties:
        g = groupe_de(p)
        if g in fonds:
            precedente = fonds[g]["famille"]
            continue
        if g in garder:
            fonds[g] = dict(garder[g], epingle=True)
        else:
            eviter = {precedente} if precedente else set()
            eviter |= {f["famille"] for f in fonds.values() if f["famille"] != IMAGES} if len(fonds) < len(AUTORISEES) - 2 else set()
            eviter |= {f"image:{f['image']}" for f in fonds.values() if f.get("image")}  # a different image per part
            avant = fonds.get(groupe_de(parties[parties.index(p) - 1])) if parties.index(p) else None
            for _ in range(6):  # consecutive parts: no two backgrounds of similar hue
                f = fond_aleatoire(rng, energie_de(tempo, p["genre"]), eviter, couleurs=couleurs)
                if not avant or _ecart_teinte(palette_de(f)["fond"], palette_de(avant)["fond"]) > 0.08:
                    break
            fonds[g] = f
        precedente = fonds[g]["famille"]
    if unique:
        fonds["_unique"] = dict(fond_unique or fonds.get("refrain") or next(iter(fonds.values()), None)
                                or fond_aleatoire(rng, energie_de(tempo, "refrain"), couleurs=couleurs))
    return fonds


def propositions(n: int, graine: int, filtre: str | None = None, tempo: float = 110, couleurs: str = "mix") -> list[dict]:
    """n new backgrounds for the "Swap … for…" grid."""
    rng = random.Random(graine)
    vus, sortie = set(), []
    essais = 0
    while len(sortie) < n:
        essais += 1
        f = fond_aleatoire(rng, rng.random(), filtre=filtre, couleurs=couleurs)
        cle = (f["famille"], f["palette"], _empreinte(f))
        if cle in vus and essais < 30 * n:  # few combinations (filter + classic palettes): accept a duplicate
            continue
        vus.add(cle)
        sortie.append(f)
    return sortie


def _empreinte(fond: dict) -> str:
    c = fond.get("couleurs")
    c = [c, fond["image"]] if fond.get("image") else c
    return hashlib.md5(json.dumps(c, sort_keys=True).encode()).hexdigest()[:6] if c else ""


def cle_fond(fond: dict, style: str = "") -> str:
    palette = fond["palette"] + (f"{_empreinte(fond)}" if fond.get("couleurs") else "")
    theme = f"-t{THEME['cle']}" if THEME and THEME["cle"] else ""  # theme font / text colours: new thumbnails
    return f"{fond['famille']}-{palette}-{fond['graine']}" + (f"-{style}" if style else "") + theme


def look_par_defaut(projet: dict, graine: int | None = None) -> dict:
    graine = graine if graine is not None else random.randrange(1, 10**6)
    return marquer({"auto": True, "graine": graine, "unique": False, "mots": "auto", "objets": True, "couleurs": "mix",
                    "fonds": generer_look(projet.get("parties", []), projet.get("tempo") or 110, graine)})


def fond_de_partie(projet: dict, partie: dict) -> dict:
    look = projet.get("look") or {}
    fonds = look.get("fonds") or {}
    if look.get("unique") and "_unique" in fonds:
        return fonds["_unique"]
    return fonds.get(groupe_de(partie)) or next(iter(fonds.values()), None) or \
        {"famille": "biais", "palette": "sapin", "graine": 1}


# ---------------------------------------------------------------- the person's theme
IMAGES = "images"  # the "Your images" family (only while the theme has images)
FAMILLES_INTEGREES, FILTRES_INTEGRES = list(FAMILLES), list(FILTRES)
AUTORISEES = list(FAMILLES)  # families the generator may draw
TEXTE_DEFAUT = dict(clair=CREME, sombre=VERT, vif=JAUNE)  # labels, ink, highlight of the sung word
TEXTE = dict(TEXTE_DEFAUT)
THEME: dict | None = None  # validated theme.json; None = the built-in look
_lu = None
CLES_THEME = ("palette", "families", "images", "font", "title")


def _avertir(msg: str) -> None:
    print(f"[karaoke] theme.json: {msg}", file=sys.stderr, flush=True)


def _couleur(v) -> int | None:
    if isinstance(v, str) and re.fullmatch(r"#?[0-9a-fA-F]{6}", v.strip()):
        return 0xFF000000 | int(v.strip().lstrip("#"), 16)
    return None


def _vers(a: int, b: int, u: float) -> int:
    return 0xFF000000 | sum(int(round(((a >> d) & 255) * (1 - u) + ((b >> d) & 255) * u)) << d for d in (16, 8, 0))


def _saturation(c: int) -> float:
    return colorsys.rgb_to_hls(((c >> 16) & 255) / 255, ((c >> 8) & 255) / 255, (c & 255) / 255)[2]


def _lire_theme(dossier: Path) -> dict | None:
    """theme.json validated: a bad value is ignored with a one-line warning, never a crash."""
    try:
        brut = json.loads((dossier / "theme.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        _avertir(f"not valid JSON ({e}); using the built-in look")
        return None
    if not isinstance(brut, dict):
        _avertir("must be a JSON object like {\"palette\": [\"#ff3d7f\", ...]}; using the built-in look")
        return None
    for k in brut:
        if k not in CLES_THEME:
            _avertir(f"unknown key {k!r} ignored (keys: {', '.join(CLES_THEME)})")
    th: dict = {"dossier": dossier, "palette": [], "families": [], "images": [], "font": None, "title": ""}
    p = brut.get("palette")
    if p is not None:
        cols = [_couleur(v) for v in p] if isinstance(p, list) else []
        if not 3 <= len(cols) <= 6 or None in cols:
            _avertir(f"palette must list 3 to 6 colours like \"#ff3d7f\"; got {p!r}, ignored")
        else:
            th["palette"] = cols
    f = brut.get("families")
    if f is not None:
        noms = {}
        for k in FAMILLES_INTEGREES:
            noms[k] = [k]
            noms.setdefault(FAMILLES[k]["nom"].lower(), []).append(k)
            noms.setdefault(FAMILLES[k]["filtre"].lower(), []).append(k)
        for v in (f if isinstance(f, list) else [f]):
            cle = v.strip().lower() if isinstance(v, str) else None
            if cle in ("images", "your images"):
                th["families"].append(IMAGES)
                continue
            if cle not in noms:
                _avertir(f"unknown family {v!r} ignored (families: {', '.join(FAMILLES[k]['nom'] for k in FAMILLES_INTEGREES)}, images)")
                continue
            th["families"] += [x for x in noms[cle] if x not in th["families"]]
    im = brut.get("images")
    if im is not None:
        for v in (im if isinstance(im, list) else [im]):
            fichier = dossier / "images" / v if isinstance(v, str) and v.strip() else None
            if not fichier or fichier.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp") or not fichier.is_file() \
                    or fichier.parent.resolve() != (dossier / "images").resolve():
                _avertir(f"image {v!r} ignored (needs a .jpg, .png or .webp file in theme/images/)")
            elif v not in th["images"]:
                th["images"].append(v)
    po = brut.get("font")
    if po is not None:
        fichier = dossier / "fonts" / po if isinstance(po, str) and po.strip() else None
        if not fichier or fichier.suffix.lower() not in (".ttf", ".otf") or not fichier.is_file() \
                or fichier.parent.resolve() != (dossier / "fonts").resolve():
            _avertir(f"font {po!r} ignored (needs a .ttf or .otf file in theme/fonts/); using Bowlby One")
        else:
            th["font"] = fichier
    ti = brut.get("title")
    if ti is not None:
        if isinstance(ti, str) and ti.strip():
            th["title"] = ti.strip()[:60]
        else:
            _avertir("title must be a short text; ignored")
    return th


def _appliquer(th: dict | None) -> None:
    global THEME
    THEME = th
    FAMILLES.pop(IMAGES, None)
    FILTRES[:] = FILTRES_INTEGRES
    AUTORISEES[:] = FAMILLES_INTEGREES
    TEXTE.clear()
    TEXTE.update(TEXTE_DEFAUT)
    if not th:
        return
    choisies = [x for x in th["families"] if x != IMAGES]
    if choisies or (th["families"] and th["images"]):  # ["images"] alone: only the person's images
        AUTORISEES[:] = choisies
        FILTRES[:] = [f for f in FILTRES_INTEGRES if any(FAMILLES[x]["filtre"] == f for x in AUTORISEES)]
    if th["images"]:
        FAMILLES[IMAGES] = dict(nom="Your images", filtre="Your images", palettes=[], energie=0.5)
        FILTRES.append("Your images")
        AUTORISEES.append(IMAGES)
    if th["palette"]:  # text colours from the palette, pushed until they read well on each other
        cols = th["palette"]
        clair = max(cols, key=luminance)
        for _ in range(12):
            if luminance(clair) >= 0.62:
                break
            clair = _vers(clair, BLANC, 0.15)
        sombre = min(cols, key=luminance)
        for _ in range(20):
            if contraste(sombre, clair) >= 7:
                break
            sombre = _vers(sombre, NOIR, 0.15)
        vif = max([c for c in cols if c not in (clair, min(cols, key=luminance))] or [clair], key=_saturation)
        for _ in range(12):
            if contraste(vif, sombre) >= 4.5:
                break
            vif = _vers(vif, BLANC, 0.12)
        TEXTE.update(clair=clair, sombre=sombre, vif=vif)
    sig = {"palette": th["palette"], "families": th["families"], "images": th["images"]}
    th["signature"] = hashlib.md5(json.dumps(sig).encode()).hexdigest()[:8] if any(sig.values()) else ""
    th["cle"] = hashlib.md5(json.dumps([th["palette"], str(th["font"] or "")]).encode()).hexdigest()[:6] \
        if th["palette"] or th["font"] else ""


def charger_theme(racine) -> dict | None:
    """Reads <songs folder>/theme/theme.json (again only if it changed). No file: the built-in look."""
    global _lu
    dossier = Path(racine) / "theme"
    try:
        cle = (str(dossier), (dossier / "theme.json").stat().st_mtime_ns)
    except OSError:
        cle = (str(dossier), None)
    if cle != _lu:
        _lu = cle
        _appliquer(_lire_theme(dossier) if cle[1] is not None else None)
    return THEME


def palette_theme(rng: random.Random) -> dict:
    """A palette made only of the theme's colours: one as the background, a tone-on-tone pattern, the others as
    accents, the theme's dark colour as ink."""
    cols = THEME["palette"]
    fond = rng.choice(cols)
    h, l, s = colorsys.rgb_to_hls(((fond >> 16) & 255) / 255, ((fond >> 8) & 255) / 255, (fond & 255) / 255)
    motif = _hls(h, l + (-1 if l > 0.5 else 1) * rng.uniform(0.06, 0.10), s)
    autres = [c for c in cols if c != fond]
    rng.shuffle(autres)
    accents = [c for c in autres if contraste(c, fond) >= 1.7 or _ecart_teinte(c, fond) > 0.14]
    for c in autres + [TEXTE["clair"], TEXTE["vif"], TEXTE["sombre"], CREME]:
        if len(accents) < 3 and c not in accents and c != fond:
            accents.append(c)
    return dict(fond=fond, motif=motif, a1=accents[0], a2=accents[1], a3=accents[2], sombre=TEXTE["sombre"],
                clair=luminance(fond) > 0.30)


def signature_theme() -> str:
    return THEME["signature"] if THEME else ""


def marquer(look: dict) -> dict:
    """Notes which theme the look's backgrounds were drawn with (nothing without a theme)."""
    if signature_theme():
        look["theme"] = signature_theme()
    else:
        look.pop("theme", None)
    return look


def _encore_valable(fond: dict) -> bool:
    return fond.get("famille") != IMAGES or bool(THEME and fond.get("image") in THEME["images"])


def accorder(projet: dict) -> bool:
    """Backgrounds drawn under another theme (or none): the unpinned ones are drawn again with the current theme
    (same seed, so studio.py and render.py get the same ones). True if the look changed."""
    look = projet.get("look")
    if not isinstance(look, dict) or not isinstance(look.get("fonds"), dict) or look.get("theme", "") == signature_theme():
        return False
    fonds = look["fonds"]
    garder = {g: f for g, f in fonds.items() if f.get("epingle") and not g.startswith("_") and _encore_valable(f)}
    unique = fonds.get("_unique")
    unique = unique if unique and unique.get("epingle") and _encore_valable(unique) else None
    look["fonds"] = generer_look(projet.get("parties", []), projet.get("tempo") or 110, look.get("graine", 1), garder,
                                 look.get("unique"), unique, couleurs=look.get("couleurs", "mix"))
    marquer(look)
    return True

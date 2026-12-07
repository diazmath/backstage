# /// script
# requires-python = ">=3.10"
# dependencies = ["skia-python", "numpy", "soundfile"]
# ///
"""Renders the karaoke video (MP4 1920×1080, 30 fps) in a colourful lyric-video style:
title card, countdown, highlighted sung word, next line, instrumental break screen, small objects,
friends' stickers bouncing on the beat, title / artist (+ "sung by") at the bottom, generated backgrounds
that change on the beat at each song part, picture transitions between songs. Sound: the instrumentals
mixed on the beat (mixing.py) + optional guide vocals.

Usage (macOS, Windows, Linux):
  uv run render.py SONGS_FOLDER [--songs a,b] [--out video.mp4] [--height 720]
                   [--workers 6] [--start 30 --duration 20] [--images 12.5 40.2]
  uv run render.py --thumbnails PROJECT                   # background image of each song part (site)
  uv run render.py --proposals BACKGROUNDS.json FOLDER    # images of proposed backgrounds (site, "Swap")
Order, transitions, friends and export options are read from SONGS_FOLDER/soiree.json
(written by studio.py).
"""
from __future__ import annotations

import argparse
import bisect
import json
import math
import random
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
from pathlib import Path

import numpy as np
import skia

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bg_painter  # noqa: E402
import bg_generator  # noqa: E402
import mixing  # noqa: E402
import video_objects  # noqa: E402
from bg_painter import P, _chemin, _trait, decor, melange  # noqa: E402
from bg_generator import CREME, JAUNE, PALETTES, ROSE, VERT  # noqa: E402
from bg_generator import ROUGE as ROUGE_DEFAUT  # noqa: E402
from keywords import normalise, objet_du_mot  # noqa: E402

L, H, IPS = 1920, 1080, 30
POLICES = Path(__file__).resolve().parent.parent / "assets" / "fonts"


def log(msg: str) -> None:
    print(f"[karaoke] {msg}", flush=True)


# ---------------------------------------------------------------- text
_polices: dict = {}


def police(nom, taille):
    cle = (nom, round(taille, 2))
    if cle not in _polices:
        if nom not in _polices:
            fichier = {"bowlby": "BowlbyOne-Regular.ttf", "inter": "Inter-Black.ttf", "inter-gras": "Inter-Bold.ttf",
                       "inter-800": "Inter-ExtraBold.ttf"}[nom]
            theme = bg_generator.THEME and bg_generator.THEME["font"]
            if nom == "bowlby" and theme:  # the theme's display font for lyrics and cards; Bowlby One if it fails
                tf = skia.Typeface.MakeFromFile(str(theme))
                if tf and tf.unicharToGlyph(ord("A")):
                    _polices[nom] = tf
                else:
                    print(f"[karaoke] theme font {theme.name} could not be loaded; using Bowlby One", file=sys.stderr, flush=True)
            _polices[nom] = _polices.get(nom) or skia.Typeface.MakeFromFile(str(POLICES / fichier))
            assert _polices[nom], f"font not found: {POLICES / fichier}"
        f = skia.Font(_polices[nom], taille)
        f.setSubpixel(True)
        f.setEdging(skia.Font.Edging.kAntiAlias)
        f.setLinearMetrics(True)
        _polices[cle] = f
    return _polices[cle]


# system fallback fonts for characters missing from Bowlby / Inter (emoji, Chinese, Korean, Japanese,
# symbols): macOS, then Windows, then Linux. A character none of them has is dropped (and logged).
SECOURS = ["Apple Color Emoji", "Arial Unicode MS", "Apple SD Gothic Neo", "Hiragino Sans", "PingFang SC", "Apple Symbols",
           "Segoe UI Emoji", "Segoe UI Symbol", "Microsoft YaHei", "Malgun Gothic", "Yu Gothic",
           "Noto Color Emoji", "Noto Sans CJK SC", "Noto Sans CJK JP", "Noto Sans CJK KR", "DejaVu Sans"]
_secours: dict = {}
_absents: set = set()


def _secours_de(car: str):
    if car not in _secours:
        _secours[car] = None
        if not _secours.get("_liste"):
            fm = skia.FontMgr()
            _secours["_liste"] = [tf for tf in (fm.matchFamilyStyle(n, skia.FontStyle.Bold()) for n in SECOURS) if tf]
        for tf in _secours["_liste"]:
            if tf.unicharToGlyph(ord(car)):
                _secours[car] = tf
                break
    return _secours[car]


def bloc(f, texte, espace=0.0):
    """(TextBlob, width) of a text, with letter spacing in pixels. Characters missing from the font use a
    system fallback font; those no font has are dropped."""
    morceaux = []  # (font, glyphs)
    for car in texte:
        g = f.unicharToGlyph(ord(car))
        fo = f
        if not g and car.isprintable() and not car.isspace():
            tf = _secours_de(car)
            if tf is not None:
                fo = skia.Font(tf, f.getSize())
                g = fo.unicharToGlyph(ord(car))
            elif car not in _absents and unicodedata.category(car) not in ("Mn", "Cf"):
                _absents.add(car)
                log(f"character with no font, removed from the video: {car!r}")
        if not g:
            continue
        if morceaux and morceaux[-1][0] is fo:
            morceaux[-1][1].append(g)
        else:
            morceaux.append((fo, [g]))
    if not morceaux:
        return None, 0.0
    b = skia.TextBlobBuilder()
    x = 0.0
    for fo, glyphes in morceaux:
        xs = []
        for w in fo.getWidths(glyphes):
            xs.append(x)
            x += w + espace
        b.allocRunPosH(fo, glyphes, xs, 0)
    return b.make(), x - espace


def alpha(couleur, a):
    return (couleur & 0x00FFFFFF) | (int(max(0.0, min(1.0, a)) * 255) << 24)


# ---------------------------------------------------------------- word styles
CONTRASTE_MIN = 3.0   # WCAG, large text: ink vs background behind the words
ROUGE_MOT_DEFAUT = 0xFFC8102E  # red of the sung word on its yellow bubble (the base palette's ROUGE only reaches 2.7:1 there)
FUTUR = 0.6            # opacity of words not sung yet


def style_mots(fond: dict, choix: str) -> dict:
    """Word colours and font for the style (cream labels, bare words, dark blocks) and the palette.
    Contrast guard: the ink of bare words is chosen from the background pixels behind the text
    (bg_painter.echantillon); if neither the dark ink nor cream reaches 3:1 there, words switch to cream labels."""
    nom = choix if choix in ("etiquettes", "nus", "blocs") else bg_generator.style_auto(fond)
    pal = bg_generator.palette_de(fond)
    sombre = pal["sombre"]
    pixels = bg_painter.echantillon(fond)
    T = bg_generator.TEXTE  # cream / green / yellow, or the theme's light / dark / highlight colours
    CREME, VERT, JAUNE = T["clair"], T["sombre"], T["vif"]
    de_theme = bool(bg_generator.THEME and bg_generator.THEME["palette"])
    if de_theme:  # the sung word: highlight unless it melts into the background
        bulle = JAUNE if fond["famille"] == bg_generator.IMAGES or bg_generator.contraste(JAUNE, pal["fond"]) >= 1.5 else CREME
        ROUGE_MOT = ROUGE = VERT
    else:
        bulle, ROUGE_MOT, ROUGE = (JAUNE if pal["fond"] != JAUNE else CREME), ROUGE_MOT_DEFAUT, ROUGE_DEFAUT
    encre, lisible = CREME, 0.0
    if nom == "nus":
        encre = max((sombre, CREME), key=lambda e: bg_painter.contraste_sur(e, pixels))
        lisible = bg_painter.contraste_sur(encre, pixels)
        if lisible < CONTRASTE_MIN:
            nom = "etiquettes"
    if nom == "etiquettes":
        st = dict(police="bowlby", taille=140, marge=(14, 28, 20), espace=0, normal=(CREME, VERT),
                  cours=(bulle if de_theme else (JAUNE if pal["fond"] != JAUNE else ROSE), VERT), forme="rect", ecart=0.0)
    elif nom == "blocs":
        st = dict(police="inter", taille=150, marge=(6, 30, 14), espace=-5 / 165, normal=(sombre, CREME),
                  cours=(JAUNE if de_theme else CREME, ROUGE), forme="rect", ecart=0.0)
    else:
        clair = encre != CREME
        st = dict(police="bowlby", taille=150, marge=(0, 0, 0), espace=0, normal=(None, encre),
                  cours=(bulle, ROUGE_MOT), forme="bulle", ecart=0.52,
                  ombre=None if clair else (sombre if bg_generator.contraste(sombre, CREME) > 4 else VERT, 8))
    st["nom"] = nom
    # upcoming words: 60% opacity, more if the bare ink no longer reaches 3:1 on this background
    st["futur"] = bg_painter.opacite_lisible(encre, pixels, FUTUR, CONTRASTE_MIN + 0.6) if nom == "nus" else FUTUR  # margin: shadow, anti-aliasing
    st["plaque"] = None if nom == "nus" else sombre  # plate behind the next line
    st["encre_suivante"] = st["normal"][1] if nom == "nus" else CREME
    if nom == "nus" and lisible < 4.5:  # busy background: veil behind the next line (small text)
        st["voile"] = CREME if encre != CREME else sombre
    st["bandeau"] = (VERT, CREME, JAUNE, sombre)  # title ink, title label, artist ink, artist label
    return st


def mise_en_page(mots: list[str], st: dict, zone) -> dict:
    """Lays out a line's words in the zone; the size shrinks until everything fits (3 rows at most)."""
    x0, y0, x1, y1 = zone
    mh, mc, mb = st["marge"]
    gros = 1.06
    for pas in range(70):
        F = st["taille"] * (1 - pas * 0.02)
        k = F / st["taille"]
        f = police(st["police"], F)
        blocs = [bloc(f, m, st["espace"] * F) for m in mots]
        nu = st["marge"] == (0, 0, 0)
        ex, ey = (F * st["ecart"], 26 * k) if nu else (40 * k, 22 * k)
        cases = [(lg + 2 * mc * k, F + (mh + mb) * k) for _, lg in blocs]
        rangs, rang, x = [], [], 0.0
        for i, (lg, _) in enumerate(cases):
            if rang and x + lg * gros > (x1 - x0) * 0.97:
                rangs.append(rang)
                rang, x = [], 0.0
            rang.append((i, x))
            x += lg + ex
        rangs.append(rang)
        hl = cases[0][1] if cases else F
        total = len(rangs) * hl + (len(rangs) - 1) * ey
        large = max((max(x + cases[i][0] * gros for i, x in r) for r in rangs if r), default=0)
        if total <= (y1 - y0) and large <= (x1 - x0) and len(rangs) <= 3:
            break
    m = f.getMetrics()
    base_y = (F - (m.fDescent - m.fAscent)) / 2 - m.fAscent
    y = (y0 + y1) / 2 - total / 2
    places = []
    for r in rangs:
        for i, x in r:
            places.append(dict(x=x0 + x, y=y, l=cases[i][0], h=hl, bloc=blocs[i][0]))
        y += hl + ey
    boite = (x0 - 30, (y0 + y1) / 2 - total / 2 - 20, x0 + large + 30, (y0 + y1) / 2 + total / 2 + 24)
    return dict(F=F, k=k, places=places, base_y=base_y + mh * k, mc=mc * k, boite=boite)


def dessine_ligne(c, page, st, mots, t, fin_ligne, opacite=1.0):
    """The current line: words already sung at full opacity, the sung word highlighted (tilted, enlarged,
    label), upcoming words paler."""
    k = page["k"]
    nu = st["marge"] == (0, 0, 0)
    dits = [i for i, m in enumerate(mots) if m["s"] <= t]
    courant = dits[-1] if dits and t < fin_ligne + 0.15 else None
    ordre = [i for i in range(len(mots)) if i != courant] + ([courant] if courant is not None else [])
    for i in ordre:
        pl, m = page["places"][i], mots[i]
        if pl["bloc"] is None:
            continue
        en_cours = i == courant
        futur = m["s"] > t
        fond, encre = st["cours"] if en_cours else st["normal"]
        a = opacite * (st.get("futur", FUTUR) if futur else 1.0)
        af = opacite * (0.85 if futur else 1.0)  # an upcoming word's label stays nearly opaque so it stays readable
        rot, ech = (-3.0, 1.06) if en_cours else ((-1.5, 1.0) if (i % 2 and st["nom"] != "nus") else (0.0, 1.0))
        if en_cours:
            u = min(1.0, (t - m["s"]) / 0.12)
            ech *= 0.86 + 0.14 * (1 + 2.2 * (u - 1) ** 3 + 1.2 * (u - 1) ** 2)
        c.save()
        c.translate(pl["x"] + pl["l"] / 2, pl["y"] + pl["h"] / 2)  # the word grows from its centre
        c.rotate(rot)
        c.scale(ech, ech)
        c.translate(-pl["l"] / 2, -pl["h"] / 2)
        if fond is not None and (en_cours or not nu):
            if nu or st["forme"] == "bulle":
                r = 56 * k
                rr = skia.RRect()
                rr.setRectRadii(skia.Rect.MakeLTRB(-30 * k, -6 * k, pl["l"] + 30 * k, pl["h"] + 14 * k),
                                [skia.Point(r, r), skia.Point(r, r), skia.Point(r, r), skia.Point(8 * k, 8 * k)])
                c.drawRRect(rr, P[alpha(fond, af)])
            else:
                c.drawRect(skia.Rect.MakeWH(pl["l"], pl["h"]), P[alpha(fond, af)])
        elif st.get("ombre") and not en_cours:
            col, d = st["ombre"]
            c.drawTextBlob(pl["bloc"], page["mc"] + d * k, page["base_y"] + d * k, P[alpha(col, a)])
        c.drawTextBlob(pl["bloc"], page["mc"], page["base_y"], P[alpha(encre, a)])
        c.restore()


def page_suivante(mots: list[str], largeur: float) -> dict:
    taille = 52
    while True:
        f = police("inter-800", taille)
        b, lg = bloc(f, " ".join(mots), -0.01 * taille)
        if lg <= largeur or taille < 28:
            return dict(bloc=b, l=lg, taille=taille)
        taille *= 0.94


def dessine_suivante(c, pg, st, x, y, opacite):
    if pg["bloc"] is None:
        return
    if st["plaque"] is not None:
        r = skia.Rect.MakeLTRB(x - 22, y - pg["taille"] * 0.98, x + pg["l"] + 22, y + pg["taille"] * 0.34)
        c.drawRoundRect(r, 14, 14, P[alpha(st["plaque"], 0.92 * opacite)])
        c.drawTextBlob(pg["bloc"], x, y, P[alpha(CREME, 0.8 * opacite)])
    else:
        if st.get("voile") is not None:
            r = skia.Rect.MakeLTRB(x - 22, y - pg["taille"] * 0.98, x + pg["l"] + 22, y + pg["taille"] * 0.34)
            c.drawRoundRect(r, 14, 14, P[alpha(st["voile"], 0.7 * opacite)])
        elif st.get("ombre"):
            c.drawTextBlob(pg["bloc"], x + 4, y + 4, P[alpha(st["ombre"][0], 0.6 * opacite)])
        c.drawTextBlob(pg["bloc"], x, y, P[alpha(st["encre_suivante"], 0.8 * opacite)])


def etiquette(c, texte, nom_police, taille, x, y, fond, encre, ancre="gauche", rot=0.0, pad=(20, 10), espace=0.0,
              avec_note=False):
    """Text on a label (filled rectangle); x, y = bottom-left corner (or bottom-right, or centre).
    avec_note: an eighth note drawn before the text (the ♪ glyph isn't in Inter)."""
    f = police(nom_police, taille)
    b, lg = bloc(f, texte, espace)
    if b is None:
        return 0
    m = f.getMetrics()
    h = -m.fAscent * 0.78 + 2 * pad[1]
    note = -m.fAscent * 0.95 if avec_note else 0.0
    lg += note * 1.15
    w = lg + 2 * pad[0]
    gx = x if ancre == "gauche" else (x - w if ancre == "droite" else x - w / 2)
    c.save()
    c.translate(gx + w / 2, y - h / 2)
    c.rotate(rot)
    if fond is not None:
        c.drawRect(skia.Rect.MakeLTRB(-w / 2, -h / 2, w / 2, h / 2), P[fond])
    if note:
        bg_painter.note(c, -w / 2 + pad[0] - note * 0.12, -note / 2 - h * 0.02, note, encre, 0)
    c.drawTextBlob(b, -w / 2 + pad[0] + note * 1.15, h / 2 - pad[1], P[encre])
    c.restore()
    return w


# ---------------------------------------------------------------- wipes (picture transitions)
def volet(c, genre, u, dessine_apres, sens=1):
    """The next scene covers the previous one (already drawn), u from 0 to 1."""
    e = u * u * (3 - 2 * u)
    c.save()
    if genre == "zoom":
        k = 1.14 - 0.14 * e
        c.saveLayerAlpha(None, int(255 * e))
        c.translate(L / 2, H / 2)
        c.scale(k, k)
        c.translate(-L / 2, -H / 2)
        dessine_apres(c)
        c.restore()
        c.restore()
        return
    if genre == "rideau":
        bord = e * (H + 30)
        c.clipRect(skia.Rect.MakeLTRB(0, 0, L, bord), doAntiAlias=True)
        dessine_apres(c)
        c.restore()
        c.drawRect(skia.Rect.MakeLTRB(0, bord - 16, L, bord), P[CREME])
        return
    if genre == "cercle":
        r = e * 1140
        ch = skia.Path()
        ch.addCircle(L / 2, H / 2, r)
        c.clipPath(ch, doAntiAlias=True)
        dessine_apres(c)
        c.restore()
        _trait.setColor(CREME)
        _trait.setStrokeWidth(16)
        c.drawCircle(L / 2, H / 2, r + 8, _trait)
        return
    if genre == "bandes":
        n = 6
        ch = skia.Path()
        for k in range(n):
            v = min(max((u - k * 0.07) / (1 - (n - 1) * 0.07), 0.0), 1.0)
            v = v * v * (3 - 2 * v)
            y0, y1 = k * H / n, (k + 1) * H / n + 1
            ch.addRect(skia.Rect.MakeLTRB(0, y0, v * L, y1) if k % 2 == 0 else skia.Rect.MakeLTRB(L - v * L, y0, L, y1))
        c.clipPath(ch, doAntiAlias=True)
        dessine_apres(c)
        c.restore()
        return
    # diagonal wipe with a cream edge
    bord = -260 + e * (L + 520)
    pts = [(-400, 0), (bord + 130, 0), (bord - 130, H), (-400, H)]
    bande = [(bord + 130, 0), (bord + 190, 0), (bord - 70, H), (bord - 130, H)]
    if sens < 0:
        pts, bande = [(L - x, y) for x, y in pts], [(L - x, y) for x, y in bande]
    c.clipPath(_chemin([pts]), doAntiAlias=True)
    dessine_apres(c)
    c.restore()
    c.drawPath(_chemin([bande]), P[CREME])


# ---------------------------------------------------------------- friends' stickers
def _reb(u):
    return 1 + 2.2 * (u - 1) ** 3 + 1.2 * (u - 1) ** 2


class Stickers:
    def __init__(self, amis: list[dict], racine: Path):
        self.images = {}
        for a in amis:
            f = racine / a["sticker"]
            if f.exists():
                img = skia.Image.open(str(f))
                if img:
                    self.images[a["id"]] = img.makeRasterImage().withDefaultMipmaps()
        self.noms = {normalise(a["nom"]): a["id"] for a in amis
                     if a.get("nom") and normalise(a["nom"]) and a["id"] in self.images}  # an empty name matches no word

    def dessine(self, c, ident, x, y, w, rot=0.0, a=1.0):
        img = self.images.get(ident)
        if img is None or w < 4 or a < 0.01:
            return
        e = w / img.width()
        c.save()
        c.translate(x, y)
        c.rotate(rot)
        c.scale(e, e)
        rect = skia.Rect.MakeXYWH(-img.width() / 2, -img.height() / 2, img.width(), img.height())
        if a < 0.995:
            c.saveLayerAlpha(rect, int(255 * a))
        c.drawImageRect(img, rect, skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kLinear))
        if a < 0.995:
            c.restore()
        c.restore()

    def hauteur(self, ident, w):
        img = self.images.get(ident)
        return w * img.height() / img.width() if img else w


# ---------------------------------------------------------------- rendering
ZONE = (170, 190, 1660, 720)       # area of the current line (no corner sticker)
ZONE_STICKER = (170, 190, 1500, 720)
Y_SUIVANTE = 820                    # baseline of the next line
COIN = [(1735, 330, 290), (1735, 700, 240)]  # singer(s): centre x, centre y, width


class Rendu:
    def __init__(self, plan: dict, racine: Path):
        self.plan, self.racine = plan, racine
        self.chansons = plan["chansons"]
        self.transitions = plan["transitions"]
        self.stickers = Stickers(plan.get("amis", []), racine)
        quand = plan.get("quand", "auto")
        rng = random.Random(2026)
        self.t_vis = [ch["visible"][0] for ch in self.chansons]
        for k, ch in enumerate(self.chansons):
            look = ch["look"]
            ch["choix_mots"] = look.get("mots", "auto")
            ch["avec_objets"] = look.get("objets", True)
            for pt in ch["parties"]:
                pt["fond"] = bg_generator.fond_de_partie({"look": look}, pt)
            if not ch["parties"]:
                ch["parties"] = [{"id": "s1", "genre": "couplet", "debut": ch["T"], "fin": ch["T"] + ch["duree"],
                                  "fond": bg_generator.fond_de_partie({"look": look}, {"id": "s1", "genre": "couplet"})}]
            ch["t_parties"] = [p["debut"] for p in ch["parties"]]
            ch["volets"] = [rng.choice(list(mixing.IMAGES)) for _ in ch["parties"]]
            ch["periode"] = 60 / ch["tempo"]
            ch["coin"] = ch["chanteurs"][:2] if quand in ("auto", "chanteur") else []
            ch["coin"] = [i for i in ch["coin"] if i in self.stickers.images]
        for k, ch in enumerate(self.chansons):
            self._ecrans(ch)
            self._stickers(ch, quand, k)
        self._objets()

    # ---------------- time
    def chanson_a(self, t):
        return max(bisect.bisect_right(self.t_vis, t) - 1, 0)

    def pouls(self, ch, t):
        i = bisect.bisect_right(ch["temps"], t) - 1
        if i < 0:
            return 0.0
        return (0.5 + 0.5 * math.cos(2 * math.pi * (t - ch["temps"][i]) / ch["periode"])) ** 2

    def temps_avant(self, ch, t, n):
        """The last n beats strictly before t (regular grid if the song doesn't have enough)."""
        i = bisect.bisect_left(ch["temps"], t - 0.08)
        res = ch["temps"][max(0, i - n):i]
        while len(res) < n:
            res.insert(0, (res[0] if res else t) - ch["periode"])
        return res

    def partie_a(self, ch, t):
        return ch["parties"][max(bisect.bisect_right(ch["t_parties"], t) - 1, 0)]

    # ---------------- lines, screens, breaks
    def _ecrans(self, ch):
        lignes = [l for l in ch["lignes"] if ch["visible"][0] - 1 < l["debut"] < ch["visible"][1]]
        ecrans, pauses = [], []
        debut_chanson = max(ch["visible"][0], self.plan["titre"]["fin"] if self.plan["titre"]["actif"] and ch is self.chansons[0] else 0)
        for i, l in enumerate(lignes):
            prec = lignes[i - 1] if i else None
            suiv = lignes[i + 1] if i + 1 < len(lignes) else None
            trou = l["debut"] - (prec["fin"] if prec else debut_chanson - 10)
            compte = None
            if trou >= 3.0:
                temps4 = self.temps_avant(ch, l["debut"], 4)
                a = max((prec["fin"] + 1.0) if prec else ch["visible"][0], temps4[0] - ch["periode"] - 0.3)
                if self.plan["decompte"]:
                    compte = temps4
                if trou >= 7.0:
                    pa = (prec["fin"] + 1.2) if prec else debut_chanson + 0.3
                    if a - pa > 1.5:
                        pauses.append(dict(a=pa, b=a, cible=l["debut"], nom="Intro" if not prec else "Instrumental"))
            else:
                a = ecrans[-1]["b"] if ecrans else l["debut"] - 1.0
            if suiv and suiv["debut"] - l["fin"] < 3.0:
                b = min(suiv["debut"] - 0.05, max(l["fin"] + 0.25, suiv["debut"] - 1.2))
            else:
                b = l["fin"] + 1.0
            ecrans.append(dict(a=a, b=b, ligne=l, suivante=suiv if suiv and suiv["debut"] - l["fin"] < 6 else None,
                               compte=compte))
        ch["ecrans"], ch["t_ecrans"], ch["pauses"] = ecrans, [e["a"] for e in ecrans], pauses
        zone = ZONE_STICKER if ch["coin"] else ZONE
        for e in ecrans:
            fond = self.partie_a(ch, (e["ligne"]["debut"] + e["ligne"]["fin"]) / 2)["fond"]  # where the line is sung
            e["st"] = style_mots(fond, ch["choix_mots"])
            e["page"] = mise_en_page([m["w"].upper().strip(",.;:") for m in e["ligne"]["mots"]], e["st"], zone)
            e["page_suiv"] = page_suivante([m["w"].upper() for m in e["suivante"]["mots"]], zone[2] - zone[0]) if e["suivante"] else None

    def ecran_a(self, ch, t):
        i = bisect.bisect_right(ch["t_ecrans"], t) - 1
        if i >= 0 and t < ch["ecrans"][i]["b"]:
            return ch["ecrans"][i]
        return None

    # ---------------- stickers: singer in the corner, the group on choruses, a sung name
    def _stickers(self, ch, quand, rang):
        apparitions = []  # (a, b, ident, x, y, w, entrance)
        a0, b0 = ch["visible"]
        avant = self.chansons[rang - 1]["coin"] if rang else []
        apres = self.chansons[rang + 1]["coin"] if rang + 1 < len(self.chansons) else []
        for k, ident in enumerate(ch["coin"]):
            x, y, w = COIN[k]
            # same singer in the same corner in the adjacent song: they stay put, no exit or entrance
            reste_avant = k < len(avant) and avant[k] == ident
            reste_apres = k < len(apres) and apres[k] == ident
            apparitions.append(dict(a=a0 - 1.0 if reste_avant else a0 + 0.4 + 0.25 * k,
                                    b=b0 + 1.0 if reste_apres else b0 - 0.3, id=ident, x=x, y=y, w=w, genre="coin",
                                    deja=reste_avant, reste=reste_apres))
        if quand == "auto" and self.stickers.images:
            autres = [i for i in self.stickers.images if i not in ch["coin"]]  # singers are already in the corner
            for pt in ch["parties"]:
                if pt["genre"] != "refrain" or pt["fin"] - pt["debut"] < 4:
                    continue
                n = min(len(autres), 5)
                for j, ident in enumerate(autres[:n]):
                    x = 960 + (j - (n - 1) / 2) * 230
                    apparitions.append(dict(a=pt["debut"] + j * ch["periode"], b=pt["fin"] - 0.2, id=ident, x=x,
                                            y=H - 70, w=200, genre="bande"))
            for l in ch["lignes"]:
                for m in l["mots"]:
                    mot = normalise(m["w"])
                    ident = self.stickers.noms.get(mot) if mot else None
                    if ident:
                        apparitions.append(dict(a=m["s"] - 0.1, b=m["s"] + 2.4, id=ident, x=1700, y=H - 260,
                                                w=250, genre="nom"))
        ch["apparitions"] = [p for p in apparitions if p["b"] > p["a"]]

    def dessine_stickers(self, c, ch, t, genres):
        p = self.pouls(ch, t)
        for s in ch["apparitions"]:
            if s["genre"] not in genres or not (s["a"] <= t <= s["b"] + 0.4):
                continue
            u = 1.0 if s.get("deja") else min(1.0, (t - s["a"]) / 0.45)
            v = 0.0 if s.get("reste") else max(0.0, (t - s["b"]) / 0.4)
            ech = max(_reb(u), 0.0) * (1 - v * v)
            x, y = s["x"], s["y"]
            if s["genre"] in ("bande", "nom"):
                h = self.stickers.hauteur(s["id"], s["w"])
                y += h * 0.6 * (1 - _reb(u)) + h * v * v * 0.8
                ech = 1 - v * v * 0.2
            y -= 16 * p  # bounce on the beat
            rot = 3 * math.sin(2 * math.pi * t / 3.1 + s["x"] / 300) + 2 * p * (1 if int(s["x"]) % 2 else -1)
            self.stickers.dessine(c, s["id"], x, y, s["w"] * ech * (1 + 0.03 * p), rot)

    # ---------------- objects: a sung keyword drops an object; shooting stars
    def _objets(self):
        self.objets = []
        rng = np.random.RandomState(7)
        refrains = []
        for k, ch in enumerate(self.chansons):
            if not ch["avec_objets"]:
                continue
            refrains += [p["debut"] for p in ch["parties"] if p["genre"] == "refrain" and ch["visible"][0] < p["debut"] < ch["visible"][1]]
            actifs: list[dict] = []
            for e in ch["ecrans"]:
                for i, m in enumerate(e["ligne"]["mots"]):
                    nom = objet_du_mot(m["w"])
                    t = m["s"]
                    if not nom or not (ch["visible"][0] + 0.5 < t < ch["visible"][1] - 1.5):
                        continue
                    deja = next((o for o in actifs if o["nom"] == nom and o["a"] <= t < o["b"]), None)
                    if deja:
                        deja["b"] = max(deja["b"], min(t + 3.0, ch["visible"][1] - 0.4))
                        continue
                    vivants = [o for o in actifs if o["a"] <= t < o["b"]]
                    if len(vivants) >= 3:
                        vieux = min(vivants, key=lambda o: o["a"])
                        vieux["b"] = max(t + 0.4, vieux["a"] + 1.0)
                    duree = float(rng.uniform(3.5, 6.0))
                    pl = e["page"]["places"][i]
                    cx, cy = pl["x"] + pl["l"] / 2, pl["y"] + pl["h"] / 2
                    o = self._placer(ch, nom, t, min(t + duree, ch["visible"][1] - 0.4), cx, cy, rng, actifs)
                    if o:
                        o["chanson"] = k
                        actifs.append(o)
            self.objets += actifs
        # shooting stars and meteors (behind the text), a big one at the start of each chorus
        scenes = [{"t": ch["visible"][0], "fond": "x"} for ch in self.chansons]
        ciel, _ = video_objects.planifie(scenes, [], [], [], None, None, lambda f: H - 130, [], refrains,
                                        self.plan["total"], graine=11)
        for o in ciel:
            k = self.chanson_a(o["a"])
            if not self.chansons[k]["avec_objets"] or o["b"] > self.chansons[k]["visible"][1]:
                continue
            o["chanson"] = k
            self.objets.append(o)
        for o in self.objets:
            ch = self.chansons[o["chanson"]]
            o["contour"] = bg_painter.contour_objets(self.partie_a(ch, o["a"])["fond"])
        self.programme = video_objects.Programme(self.objets)

    def _boites(self, ch, t):
        boites = [(0, H - 140, L, H)]  # title / artist strip
        e = self.ecran_a(ch, t)
        if e:
            boites.append(e["page"]["boite"])
            if e["page_suiv"]:
                x0 = (ZONE_STICKER if ch["coin"] else ZONE)[0]
                boites.append((x0 - 30, Y_SUIVANTE - 70, x0 + e["page_suiv"]["l"] + 30, Y_SUIVANTE + 30))
        for p in ch["pauses"]:
            if p["a"] <= t < p["b"]:
                boites.append((560, 440, 1360, 640))
        for k in range(len(ch["coin"])):
            x, y, w = COIN[k]
            h = self.stickers.hauteur(ch["coin"][k], w)
            boites.append((x - w / 2 - 10, y - h / 2 - 10, x + w / 2 + 10, y + h / 2 + 10))
        return boites

    def _placer(self, ch, nom, a, b, cx, cy, rng, actifs):
        taille = float(rng.uniform(130, 175)) * video_objects.PLATS.get(nom, 1.0)
        r = taille * 0.55
        essais = []
        for x in range(130, L - 120, 70):
            for y in range(120, H - 160, 70):
                essais.append((math.hypot(x - cx, y - cy) * 0.6 + float(rng.uniform(0, 260)), x, y))
        essais.sort()
        for _, x, y in essais[:400]:
            libre = True
            tt = a
            while tt <= min(b, a + 3.0) and libre:
                for (l0, h0, r0, b0) in self._boites(ch, tt):
                    if x + r > l0 and x - r < r0 and y + r > h0 and y - r < b0:
                        libre = False
                        break
                tt += 0.3
            if not libre:
                continue
            if any(o["a"] <= b and a <= o["b"] and math.hypot(o["x"] - x, o["y"] - y) < r + o["taille"] * 0.55 + 10 for o in actifs):
                continue
            return dict(nom=nom, mode="lie", a=a - 0.05, b=b, x=float(x), y=float(y), taille=taille,
                        rot=float(rng.uniform(-8, 8)), per=float(rng.uniform(3.2, 5.5)), phase=float(rng.uniform(0, 6.28)))
        return None

    # ---------------- drawing
    def fond(self, c, ch, t, p):
        """Background of the current part; at the start of a part, the new background comes in on the beat (short wipe)."""
        i = max(bisect.bisect_right(ch["t_parties"], t + 0.2) - 1, 0)
        pt = ch["parties"][i]
        if i > 0 and t < pt["debut"] + 0.2 and pt["fond"] != ch["parties"][i - 1]["fond"]:
            u = (t - (pt["debut"] - 0.2)) / 0.4
            decor(c, ch["parties"][i - 1]["fond"], t, p)
            volet(c, ch["volets"][i], max(0.0, min(1.0, u)), lambda cc: decor(cc, pt["fond"], t, p), 1 if i % 2 else -1)
        else:
            decor(c, pt["fond"], t, p)

    def bandeau(self, c, ch):
        noms = [a["nom"] for a in self.plan.get("amis", []) if a["id"] in ch["chanteurs"] and a.get("nom")]
        artiste = ch["artiste"] or ""
        if noms:
            artiste = (artiste + " · " if artiste else "") + "sung by " + " & ".join(noms)
        T = bg_generator.TEXTE
        ct, et, ca, ea = (T["sombre"], T["clair"], T["vif"], T["sombre"])
        w = etiquette(c, ch["titre"].upper(), "inter", 46, 80, H - 48, et, ct, espace=-1.0, pad=(20, 12))
        if artiste:
            taille = 34
            while taille > 18 and police("inter-gras", taille).measureText(artiste) + 40 > L - 160 - w - 60:
                taille -= 2
            etiquette(c, artiste, "inter-gras", taille, L - 80, H - 48, ea, ca, ancre="droite", pad=(18, 12))

    def paroles(self, c, ch, t):
        x0 = (ZONE_STICKER if ch["coin"] else ZONE)[0]
        for pz in ch["pauses"]:
            if pz["a"] <= t < pz["b"]:
                reste = max(0, math.ceil(pz["cible"] - t))
                a = min(1.0, (t - pz["a"]) / 0.3, (pz["b"] - t) / 0.3)
                c.saveLayerAlpha(None, int(255 * max(a, 0)))
                p = self.pouls(ch, t)
                c.save()
                c.translate(L / 2, 540)
                c.scale(1 + 0.03 * p, 1 + 0.03 * p)
                etiquette(c, f"{pz['nom'].upper()} · {reste // 60}:{reste % 60:02d}", "inter", 64, 0, 40,
                          bg_generator.palette_de(self.partie_a(ch, t)["fond"])["sombre"], bg_generator.TEXTE["clair"], ancre="centre", rot=-2, pad=(30, 18),
                          avec_note=True)
                c.restore()
                c.restore()
        e = self.ecran_a(ch, t)
        if not e:
            return
        op = min(1.0, (t - e["a"]) / 0.18, (e["b"] - t) / 0.18) if e["b"] - e["a"] > 0.4 else 1.0
        if e["compte"] and t < e["ligne"]["debut"]:
            restants = sum(1 for b in e["compte"] if b > t)
            for j in range(min(restants, 4)):
                c.drawCircle(x0 + 14 + j * 40, 140, 14 * (1 + 0.25 * self.pouls(ch, t)), P[bg_generator.TEXTE["vif"]])
                _trait.setColor(e["st"]["normal"][1] if e["st"]["nom"] == "nus" else bg_generator.TEXTE["sombre"])
                _trait.setStrokeWidth(4)
                c.drawCircle(x0 + 14 + j * 40, 140, 14 * (1 + 0.25 * self.pouls(ch, t)), _trait)
        dessine_ligne(c, e["page"], e["st"], e["ligne"]["mots"], t, e["ligne"]["fin"], op)
        if e["page_suiv"]:
            dessine_suivante(c, e["page_suiv"], e["st"], x0, Y_SUIVANTE, op)

    def scene(self, c, k, t, textes=True):
        ch = self.chansons[k]
        p = self.pouls(ch, t)
        self.fond(c, ch, t, p)
        objets = [o for o in self.programme.a(t) if o["chanson"] == k]
        video_objects.dessine(c, [o for o in objets if o["mode"] == "passage"], t, p)
        self.dessine_stickers(c, ch, t, ("bande",))
        video_objects.dessine(c, [o for o in objets if o["mode"] != "passage"], t, p)
        self.bandeau(c, ch)
        if textes:
            self.paroles(c, ch, t)
        self.dessine_stickers(c, ch, t, ("coin", "nom"))

    def carton(self, c, t):
        """Title card: "Lisa's karaoke", number of songs, then 3-2-1 on the beat."""
        ti = self.plan["titre"]
        ch = self.chansons[0]
        fin = ti["fin"]
        sortie = max(0.0, (t - fin) / 0.4)
        if sortie >= 1:
            return
        entree = min(1.0, t / 0.5)
        c.saveLayerAlpha(None, int(255 * (1 - sortie)))
        c.save()
        c.translate(L / 2, 470)
        k = (0.7 + 0.3 * _reb(entree)) * (1 + 0.25 * sortie)
        c.scale(k, k)
        T = bg_generator.TEXTE
        etiquette(c, ti["texte"].upper(), "bowlby", 120, 0, 0, T["clair"], T["sombre"], ancre="centre", rot=-2, pad=(36, 26))
        etiquette(c, ti["sous"], "inter", 40, 0, 110, T["sombre"], T["clair"], ancre="centre", pad=(22, 12))
        c.restore()
        premiers = [l["debut"] for l in ch["lignes"]]
        if not premiers or premiers[0] - fin > 3.0:  # 3-2-1 only if singing starts right after the card
            c.restore()
            return
        temps3 = [b for b in ch["temps"] if b < fin][-3:]
        if len(temps3) < 3:  # music hasn't started yet: 3-2-1 at the first song's tempo
            temps3 = [fin - j * ch["periode"] for j in (3, 2, 1)]
        for j, b in enumerate(temps3):
            prochain = temps3[j + 1] if j + 1 < len(temps3) else fin
            if b <= t < prochain:
                u = min(1.0, (t - b) / 0.15)
                f = police("bowlby", 190 * (0.6 + 0.4 * _reb(u)))
                txt = str(3 - j)
                lg = f.measureText(txt)
                c.drawString(txt, L / 2 - lg / 2 + 8, 830 + 8, f, P[T["sombre"]])
                c.drawString(txt, L / 2 - lg / 2, 830, f, P[T["vif"]])
        c.restore()

    def carton_fin(self, c, t):
        """End card "Thanks for singing!" over the last song's outro (after its last line)."""
        ch = self.chansons[-1]
        if not ch["lignes"]:
            return
        a = ch["lignes"][-1]["fin"] + 1.5
        if self.plan["total"] - a < 2.5 or t < a:
            return
        entree = min(1.0, (t - a) / 0.5)
        sortie = max(0.0, 1 - (self.plan["total"] - t) / 0.6)
        c.saveLayerAlpha(None, int(255 * min(entree * 2, 1.0) * (1 - sortie)))
        c.save()
        c.translate(L / 2, 470)
        k = (0.7 + 0.3 * _reb(entree)) * (1 + 0.03 * self.pouls(ch, t))
        c.scale(k, k)
        T = bg_generator.TEXTE
        etiquette(c, "THANKS FOR SINGING!", "bowlby", 120, 0, 0, T["clair"], T["sombre"], ancre="centre", rot=-2, pad=(36, 26))
        etiquette(c, self.plan["titre"]["texte"], "inter", 40, 0, 110, T["sombre"], T["clair"], ancre="centre", pad=(22, 12))
        c.restore()
        c.restore()

    def image(self, c, t):
        k = self.chanson_a(t)
        tr = next((x for x in self.transitions if abs(t - x["t"]) < x["duree"] / 2), None)
        if tr:
            u = (t - (tr["t"] - tr["duree"] / 2)) / tr["duree"]
            self.scene(c, tr["avant"], t)
            volet(c, tr["image"], u, lambda cc: self.scene(cc, tr["apres"], t), 1 if tr["apres"] % 2 else -1)
        else:
            self.scene(c, k, t, textes=not (self.plan["titre"]["actif"] and t < self.plan["titre"]["fin"] + 0.2))
        if self.plan["titre"]["actif"] and t < self.plan["titre"]["fin"] + 0.4:
            self.carton(c, t)
        self.carton_fin(c, t)


# ---------------------------------------------------------------- background thumbnails (for the site)
TEXTE_VIGNETTE = ["SING", "IT", "LOUD", "TONIGHT"]


def vignette(fond: dict, choix_mots: str, mots: list[str], fichier: Path, largeur: int = 640):
    hauteur = largeur * 9 // 16
    surface = skia.Surface(largeur, hauteur)
    st = style_mots(fond, choix_mots)
    with surface as c:
        c.scale(largeur / L, largeur / L)
        decor(c, fond, 2.0, 0.3)
        if mots:  # no words: background only (the site's lyrics preview draws the words on top)
            page = mise_en_page(mots, st, ZONE)
            fausses = [{"s": i * 0.5, "e": i * 0.5 + 0.4} for i in range(len(mots))]
            dessine_ligne(c, page, st, fausses, 0.5 * min(1, len(mots) - 1) + 0.05, 10)
    fichier.parent.mkdir(parents=True, exist_ok=True)
    donnees = surface.makeImageSnapshot().encodeToData(skia.EncodedImageFormat.kJPEG, 85)
    fichier.write_bytes(bytes(donnees))


def vignettes_projet(projet: Path) -> dict:
    """One image per group of parts (choruses share theirs) -> media/fonds/<key>.jpg + index.json."""
    data = json.loads((projet / "projet.json").read_text(encoding="utf-8"))
    bg_generator.accorder(data)  # backgrounds drawn under another theme: same ones as the studio and the video
    look = data.get("look") or bg_generator.look_par_defaut(data)
    index = {}
    for pt in data.get("parties", []):
        fond = bg_generator.fond_de_partie({"look": look}, pt)
        lignes = [l for l in data.get("lignes", []) if pt["debut"] <= l["debut"] < pt["fin"]]
        mots = [m["w"].upper().strip(",.;:") for m in lignes[0]["mots"]][:5] if lignes else TEXTE_VIGNETTE
        cle = bg_generator.cle_fond(fond, look.get("mots", "auto"))
        f = projet / "media" / "fonds" / f"{cle}.jpg"
        if not f.exists():
            vignette(fond, look.get("mots", "auto"), mots, f)
        index[pt["id"]] = f"media/fonds/{f.name}"
        nu = projet / "media" / "fonds" / f"{bg_generator.cle_fond(fond)}-nu.jpg"
        if not nu.exists():
            vignette(fond, "auto", [], nu)
        index[f"nu:{pt['id']}"] = f"media/fonds/{nu.name}"
    (projet / "media" / "fonds").mkdir(parents=True, exist_ok=True)
    (projet / "media" / "fonds" / "index.json").write_text(json.dumps(index), encoding="utf-8")
    return index


# ---------------------------------------------------------------- output
def rend_morceau(rendu: Rendu, i0: int, n: int, hauteur: int, sortie: Path, qualite: int = 20):
    largeur = hauteur * 16 // 9
    tampon = np.zeros((hauteur, largeur, 4), dtype=np.uint8)
    surface = skia.Surface(tampon)
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{largeur}x{hauteur}",
           "-r", str(IPS), "-i", "-", "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", str(qualite), "-g", "60", "-colorspace", "bt709",
           "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv", str(sortie)]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    with surface as c:
        for i in range(n):
            c.save()
            c.scale(hauteur / H, hauteur / H)
            rendu.image(c, (i0 + i + 0.5) / IPS)
            c.restore()
            surface.flushAndSubmit()
            ff.stdin.write(tampon.data)
            if i % 30 == 29:
                print(f"images {i + 1}", flush=True)
    ff.stdin.close()
    if ff.wait():
        sys.exit("ffmpeg failed")
    print(f"images {n}", flush=True)


def exporter(racine: Path, a) -> Path:
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg not found (brew / winget / apt install ffmpeg)")
    soiree = mixing.lire_soiree(racine)
    pl = mixing.plan(racine, soiree, a.chansons.split(",") if a.chansons else None)
    debut = a.debut or 0.0
    fin = min(pl["total"], debut + a.duree) if a.duree else pl["total"]
    n = round((fin - debut) * IPS)
    i0 = round(debut * IPS)
    sortie = Path(a.sortie) if a.sortie else racine / "exports" / f"karaoke-{time.strftime('%Y%m%d-%H%M%S')}.mp4"
    sortie.parent.mkdir(parents=True, exist_ok=True)
    partiel = sortie.with_name(sortie.name + ".part")  # renamed to .mp4 only once everything succeeded
    log(f"{len(pl['chansons'])} song(s), {fin - debut:.1f} s, {n} frames")
    tmp = Path(tempfile.mkdtemp(prefix="karaoke_"))
    procs: list = []

    def arret(signum, _frame):  # Cancel from the site (SIGTERM): stop the renders, finally cleans up
        raise SystemExit(f"export cancelled (signal {signum})")
    for sig in (getattr(signal, "SIGTERM", None), getattr(signal, "SIGBREAK", None)):
        if sig is not None:
            signal.signal(sig, arret)
    try:
        (tmp / "plan.json").write_text(json.dumps(pl), encoding="utf-8")
        son = tmp / "son.wav"
        fil_son = threading.Thread(target=mixing.mixer, args=(racine, pl, son, debut, fin), daemon=True)
        fil_son.start()
        k = max(1, min(a.processus, n // 120 or 1))
        bornes = [round(j * n / k) for j in range(k + 1)]
        morceaux, faits = [], [0] * k

        def suivre(j, proc):
            for ligne in proc.stdout:
                if ligne.startswith("images "):
                    faits[j] = int(ligne.split()[1])
        for j in range(k):
            f = tmp / f"m{j:02d}.mp4"
            morceaux.append(f)
            pr = subprocess.Popen([sys.executable, __file__, str(racine), "--plan", str(tmp / "plan.json"),
                                   "--hauteur", str(a.hauteur), "--morceau", str(i0 + bornes[j]),
                                   str(bornes[j + 1] - bornes[j]), str(f)], stdout=subprocess.PIPE, text=True)
            procs.append(pr)
            threading.Thread(target=suivre, args=(j, pr), daemon=True).start()
        dernier = -1
        while any(p.poll() is None for p in procs):
            pc = int(100 * sum(faits) / max(n, 1))
            if pc != dernier:
                print(f"[karaoke] render {pc}%| {sum(faits)}/{n} frames", flush=True)
                dernier = pc
            time.sleep(0.5)
        if any(p.returncode for p in procs):
            sys.exit("one of the renders failed")
        fil_son.join()
        (tmp / "liste.txt").write_text("".join(f"file '{f.as_posix()}'\n" for f in morceaux))
        assemblage = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(tmp / "liste.txt"),
                                       "-i", str(son), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                                       "-shortest", "-movflags", "+faststart", "-f", "mp4", str(partiel)])
        procs.append(assemblage)
        if assemblage.wait():
            sys.exit("assembling the video failed")
        partiel.replace(sortie)
    finally:
        for pr in procs:  # cancel or failure: no render is left running
            if pr.poll() is None:
                pr.kill()
                pr.wait()
        shutil.rmtree(tmp, ignore_errors=True)
    log(f"video ready: {sortie}")
    print(json.dumps({"video": str(sortie), "duree": round(fin - debut, 2)}))
    return sortie


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("racine", nargs="?", type=Path, metavar="SONGS_FOLDER", help="songs folder (with soiree.json)")
    p.add_argument("--songs", "--chansons", dest="chansons", metavar="SONGS", help="song folders in order, comma-separated (default: soiree.json)")
    p.add_argument("--out", "--sortie", dest="sortie", metavar="FILE", help="MP4 file (default: <folder>/exports/karaoke-<date>.mp4)")
    p.add_argument("--height", "--hauteur", dest="hauteur", type=int, default=H, metavar="HEIGHT", help="1080 (default) or 720 for a faster render")
    p.add_argument("--workers", "--processus", dest="processus", type=int, default=6, metavar="N", help="parallel renders (default: 6)")
    p.add_argument("--start", "--debut", dest="debut", type=float, metavar="SECONDS", help="render only an excerpt: start (s)")
    p.add_argument("--duration", "--duree", dest="duree", type=float, metavar="SECONDS", help="render only an excerpt: duration (s)")
    p.add_argument("--images", type=float, nargs="+", metavar="SECONDS", help="only write still PNG frames at these times")
    p.add_argument("--thumbnails", "--vignettes", dest="vignettes", type=Path, metavar="PROJECT", help="background images of a song (site)")
    p.add_argument("--proposals", "--propositions", dest="propositions", nargs=2, metavar=("BACKGROUNDS_JSON", "FOLDER"), help="images of proposed backgrounds (site)")
    p.add_argument("--words", "--mots", dest="mots", default="auto", metavar="STYLE", help="word style for the proposals")
    p.add_argument("--plan", help=argparse.SUPPRESS)
    p.add_argument("--morceau", nargs=3, metavar=("FRAME0", "N", "FILE"), help=argparse.SUPPRESS)
    a = p.parse_args()
    if a.vignettes:
        bg_generator.charger_theme(a.vignettes.expanduser().resolve().parent)
        print(json.dumps(vignettes_projet(a.vignettes.expanduser().resolve())))
        return
    if a.propositions:
        fonds = json.loads(Path(a.propositions[0]).read_text(encoding="utf-8"))
        dossier = Path(a.propositions[1])
        bg_generator.charger_theme(dossier.resolve().parents[2])  # <songs folder>/<song>/media/propositions
        for f in fonds:
            cible = dossier / f"{bg_generator.cle_fond(f, a.mots)}.jpg"
            if not cible.exists():
                vignette(f, a.mots, TEXTE_VIGNETTE, cible, 480)
        print(json.dumps({"ok": len(fonds)}))
        return
    if not a.racine:
        p.error("the songs folder is required")
    racine = a.racine.expanduser().resolve()
    bg_generator.charger_theme(racine)
    if a.morceau:
        pl = json.loads(Path(a.plan).read_text(encoding="utf-8"))
        rend_morceau(Rendu(pl, racine), int(a.morceau[0]), int(a.morceau[1]), a.hauteur, Path(a.morceau[2]))
        return
    if a.images:
        pl = mixing.plan(racine, mixing.lire_soiree(racine), a.chansons.split(",") if a.chansons else None)
        rendu = Rendu(pl, racine)
        surface = skia.Surface(L, H)
        dossier = Path(a.sortie) if a.sortie else racine / "exports"
        dossier.mkdir(parents=True, exist_ok=True)
        for t in a.images:
            with surface as c:
                rendu.image(c, t)
            f = dossier / f"image_{t:07.2f}.png"
            surface.makeImageSnapshot().save(str(f), skia.kPNG)
            print(f)
        return
    exporter(racine, a)


if __name__ == "__main__":
    main()

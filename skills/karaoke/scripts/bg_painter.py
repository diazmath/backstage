"""Draws the animated backgrounds in the colourful lyric-video style (skia).
Each pattern family can be drawn with any palette from bg_generator.PALETTES, and the background's seed picks
the variants (direction, decorations, side). Decorations stay near the edges: the karaoke text occupies the
centre-left of the screen.

decor(c, fond, t, pouls): fond = {"famille", "palette", "graine"}; t in seconds; pouls 0..1 (peaks on
each beat of the song).
"""
from __future__ import annotations

import math
import random
import sys

import numpy as np
import skia

import bg_generator
from bg_generator import CREME, JAUNE, ROSE, VERT, cle_fond, palette_de

L, H = 1920, 1080


class _Peintures(dict):
    def __missing__(self, couleur):
        self[couleur] = skia.Paint(Color=couleur, AntiAlias=True)
        return self[couleur]


P = _Peintures()
_trait = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style)


def melange(a, b, u):
    """Colour between a and b (u = 0: a, u = 1: b)."""
    return 0xFF000000 | sum(int(round(((a >> d) & 255) * (1 - u) + ((b >> d) & 255) * u)) << d for d in (16, 8, 0))


def _chemin(polys):
    chemin = skia.Path()
    for pts in polys:
        chemin.addPoly([skia.Point(float(x), float(y)) for x, y in pts], True)
    return chemin


# ---------------------------------------------------------------- small shapes
def fleur(c, x, y, r, couleur, coeur, angle):
    c.save()
    c.translate(x, y)
    c.rotate(angle)
    for _ in range(8):
        c.drawOval(skia.Rect.MakeXYWH(-r * 0.24, -r * 1.05, r * 0.48, r), P[couleur])
        c.rotate(45)
    c.drawCircle(0, 0, r * 0.24, P[coeur])
    c.restore()


def etoile(c, x, y, r, n, couleur, echelle=1.0, angle=0.0, creux=0.74):
    pts = []
    for i in range(n * 2):
        a = math.pi * i / n + math.radians(angle)
        d = (r * creux if i % 2 else r) * echelle
        pts.append(skia.Point(x + d * math.cos(a), y + d * math.sin(a)))
    chemin = skia.Path()
    chemin.addPoly(pts, True)
    c.drawPath(chemin, P[couleur])


def polygone(c, pts, couleur, echelle=1.0, angle=0.0):
    cx, cy = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
    c.save()
    c.translate(cx, cy)
    c.rotate(angle)
    c.scale(echelle, echelle)
    chemin = skia.Path()
    chemin.addPoly([skia.Point(x - cx, y - cy) for x, y in pts], True)
    c.drawPath(chemin, P[couleur])
    c.restore()


def eclair(c, x, y, k, couleur, echelle, angle):
    pts = [(0, 0), (180, 20), (90, 150), (260, 160), (20, 390), (90, 210), (-50, 200)]
    polygone(c, [(x + px * k, y + py * k) for px, py in pts], couleur, echelle, angle)


def feuille(c, cx, cy, rx, ry, rot, couleur, pied, balancement):
    c.save()
    c.translate(*pied)
    c.rotate(balancement)
    c.translate(cx - pied[0], cy - pied[1])
    c.rotate(rot)
    c.drawOval(skia.Rect.MakeLTRB(-rx, -ry, rx, ry), P[couleur])
    c.restore()


def note(c, x, y, taille, couleur, angle, double=False):
    c.save()
    c.translate(x + taille * 0.5, y + taille * 0.5)
    c.rotate(angle)
    c.scale(taille, taille)
    c.translate(-0.5, -0.5)
    p = P[couleur]

    def tete(cx, cy):
        c.save()
        c.translate(cx, cy)
        c.rotate(-22)
        c.drawOval(skia.Rect.MakeLTRB(-0.15, -0.105, 0.15, 0.105), p)
        c.restore()

    if double:
        tete(0.2, 0.84)
        tete(0.72, 0.76)
        c.drawRect(skia.Rect.MakeLTRB(0.28, 0.16, 0.34, 0.84), p)
        c.drawRect(skia.Rect.MakeLTRB(0.80, 0.08, 0.86, 0.76), p)
        c.drawPath(_chemin([[(0.28, 0.14), (0.86, 0.05), (0.86, 0.23), (0.28, 0.32)]]), p)
    else:
        tete(0.36, 0.84)
        c.drawRect(skia.Rect.MakeLTRB(0.44, 0.1, 0.50, 0.84), p)
        ch = skia.Path()
        ch.moveTo(0.44, 0.08)
        ch.lineTo(0.50, 0.08)
        ch.cubicTo(0.56, 0.24, 0.84, 0.30, 0.72, 0.60)
        ch.cubicTo(0.74, 0.44, 0.60, 0.38, 0.44, 0.34)
        ch.close()
        c.drawPath(ch, p)
    c.restore()


def sapin(c, x, base, h, couleur, angle):
    c.save()
    c.translate(x, base)
    c.rotate(angle)
    c.drawRect(skia.Rect.MakeLTRB(-h * 0.04, -h * 0.14, h * 0.04, 0), P[couleur])
    for k, demi in enumerate((0.17, 0.24, 0.31)):
        haut, bas = -h * (1.0 - 0.22 * k), -h * (0.62 - 0.25 * k)
        c.drawPath(_chemin([[(0, haut), (demi * h, bas), (-demi * h, bas)]]), P[couleur])
    c.restore()


def rosace(c, x, y, r, angle, bord, petales, perles, fond):
    c.save()
    c.translate(x, y)
    c.rotate(angle)
    c.drawCircle(0, 0, r, P[bord])
    c.drawCircle(0, 0, r * 0.93, P[fond])
    for k in range(12):
        c.drawOval(skia.Rect.MakeLTRB(-r * 0.10, -r * 0.86, r * 0.10, -r * 0.36), P[petales[k % 2]])
        c.rotate(15)
        c.drawCircle(0, -r * 0.80, r * 0.05, P[perles])
        c.rotate(15)
    c.drawCircle(0, 0, r * 0.31, P[bord])
    c.drawCircle(0, 0, r * 0.26, P[fond])
    c.drawCircle(0, 0, r * 0.06, P[petales[0]])
    c.restore()


def polaroid(c, x, y, w, angle, couleur, astre):
    c.save()
    c.translate(x, y)
    c.rotate(angle)
    c.drawRect(skia.Rect.MakeLTRB(-w / 2, -w * 0.6, w / 2, w * 0.6), P[CREME])
    cadre = skia.Rect.MakeLTRB(-w * 0.42, -w * 0.52, w * 0.42, w * 0.32)
    c.clipRect(cadre, doAntiAlias=True)
    c.drawRect(cadre, P[couleur])
    c.drawCircle(w * 0.14, -w * 0.2, w * 0.15, P[astre])
    c.drawOval(skia.Rect.MakeLTRB(-w * 0.7, w * 0.1, w * 0.3, w * 0.9), P[VERT])
    c.restore()


# ---------------------------------------------------------------- precomputed grids
_cases = []
for _i in range(-1, 9):
    for _j in range(-1, 6):
        if (_i + _j) % 2 == 0:
            x0, y0, n = _i * 240.0, _j * 240.0, 6
            k = np.arange(n) / n * 240
            _cases.append(np.concatenate([np.stack([x0 + k, np.full(n, y0)], 1), np.stack([np.full(n, x0 + 240), y0 + k], 1),
                                          np.stack([x0 + 240 - k, np.full(n, y0 + 240)], 1), np.stack([np.full(n, x0), y0 + 240 - k], 1)]))
_cases = np.array(_cases)

_cadre = []
_m = 52
for _a, _b, _n in (((_m, _m), (L - _m, _m), (0, -1)), ((L - _m, _m), (L - _m, H - _m), (1, 0)),
                   ((L - _m, H - _m), (_m, H - _m), (0, 1)), ((_m, H - _m), (_m, _m), (-1, 0))):
    _long = abs(_b[0] - _a[0]) + abs(_b[1] - _a[1])
    for _k in range(0, int(_long), 8):
        _cadre.append((_a[0] + (_b[0] - _a[0]) * _k / _long, _a[1] + (_b[1] - _a[1]) * _k / _long, _n[0], _n[1]))
_cadre = np.array(_cadre)
_cadre_s = np.arange(len(_cadre)) / len(_cadre) * 2 * math.pi

_zigzag = _chemin([[(x, 40 + j * 190 + (45 if k % 2 else -45)) for k, x in enumerate(range(-320, L + 400, 80))]
                   + [(x, 40 + j * 190 + (45 if k % 2 else -45) + 46) for k, x in reversed(list(enumerate(range(-320, L + 400, 80))))]
                   for j in range(7)])
_losanges = _chemin([[(x, y - 78), (x + 62, y), (x, y + 78), (x - 62, y)]
                     for j in range(-2, 12) for x in [i * 220 + (110 if j % 2 else 0) for i in range(-2, 11)] for y in [j * 130]])

_variantes: dict = {}


def variante(fond: dict) -> dict:
    """What the seed picks: decoration side, scroll direction, decorations, pattern size and angle, confetti.
    Ranges are deliberately wide so backgrounds vary a lot."""
    cle = cle_fond(fond)
    if cle not in _variantes:
        rng = random.Random(fond["graine"])
        pal = palette_de(fond)
        accents = [pal["a1"], pal["a2"], pal["a3"]]
        rng.shuffle(accents)
        h = np.random.RandomState(fond["graine"] % (2**31))
        decos = ["eclair", "fleur", "etoile", "note", "astre"]
        deco = rng.choice(decos)
        _variantes[cle] = dict(
            miroir=rng.random() < 0.5, sens=rng.choice([-1, 1]), deco=deco,
            deco2=rng.choice([d for d in decos if d != deco]), accents=accents, pas=rng.randrange(160, 330, 10),
            angle=rng.choice([-1, 1]) * rng.randrange(15, 41), pois=rng.randrange(40, 92, 2),
            ecart=rng.randrange(240, 360, 10), maille=rng.randrange(110, 200, 10), trait=rng.randrange(12, 30, 2),
            biais=rng.randrange(140, 260, 10),
            confettis=[dict(x=h.uniform(0, L), y=h.uniform(0, H + 120), d=h.uniform(22, 54), couleur=k % 3,
                            forme=k % 3, tour=h.uniform(-25, 25), chute=h.uniform(10, 22), phase=h.uniform(0, 6.28))
                       for k in range(int(h.uniform(50, 120)))])
    return _variantes[cle]


def decoration(c, genre, x, y, r, couleur, autre, t, bat, sens=1):
    """A large corner decoration."""
    if genre == "eclair":
        eclair(c, x - r * 0.6, y - r, r / 200, couleur, bat, 2 * math.sin(t * 0.7))
    elif genre == "fleur":
        fleur(c, x, y, r * 0.9, couleur, autre, sens * t * 7)
    elif genre == "etoile":
        etoile(c, x, y, r * 0.85, 12, couleur, bat, t * 5 * sens)
    elif genre == "note":
        note(c, x - r * 0.6, y - r * 0.6, r * 1.2, couleur, 8 * math.sin(2 * math.pi * t / 4.2), double=sens > 0)
    else:  # astre: a pulsing sun
        c.drawCircle(x, y, r * 0.8 * bat + 14, P[autre])
        c.drawCircle(x, y, r * 0.8 * bat, P[couleur])


_photos: dict = {}
MARGE_PHOTO = 1.08  # the image is prepared a bit larger than the screen for the slow zoom and drift


def photo(nom: str, voile: int):
    """One of the person's images (theme/images/), cover-cropped, slightly blurred and darkened with a scrim in the
    theme's dark colour so the lyrics stay readable. Prepared once per process; None if it can't be read."""
    th = bg_generator.THEME
    cle = (str(th["dossier"]) if th else "", nom, voile)
    if cle not in _photos:
        _photos[cle] = None
        try:
            img = skia.Image.open(str(th["dossier"] / "images" / nom)) if th and nom else None
        except (ValueError, OSError, RuntimeError):
            img = None
        if img is not None and img.width() > 0:
            w, h = int(L * MARGE_PHOTO), int(H * MARGE_PHOTO)
            surface = skia.Surface(w, h)
            k = max(w / img.width(), h / img.height())
            flou = skia.Paint(ImageFilter=skia.ImageFilters.Blur(2.5, 2.5, skia.TileMode.kClamp))
            with surface as c:
                c.drawImageRect(img, skia.Rect.MakeXYWH((w - img.width() * k) / 2, (h - img.height() * k) / 2,
                                                        img.width() * k, img.height() * k),
                                skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kNone), flou)
                c.drawColor((voile & 0x00FFFFFF) | 0x80000000)  # 50 % scrim
            _photos[cle] = surface.makeImageSnapshot()
        else:
            print(f"[karaoke] theme image {nom!r} could not be read; a plain colour is used", file=sys.stderr, flush=True)
    return _photos[cle]


def decor(c, fond, t, pouls):
    """Animated background at time t (family × palette × seed)."""
    pal, v = palette_de(fond), variante(fond)
    a1, a2, a3 = v["accents"]
    famille = fond["famille"]
    bat = 1 + 0.07 * pouls
    bal = lambda periode, amp, phase=0.0: amp * math.sin(2 * math.pi * t / periode + phase)
    c.save()
    # large decorations top-right and bottom-left: the karaoke text sits centre-left
    if famille == "images":
        img = photo(fond.get("image"), pal["sombre"])
        if img is None:
            c.drawColor(pal["fond"])
        else:  # slow zoom in and out (24 s) and a gentle drift
            z = 1.0 + 0.035 * (0.5 - 0.5 * math.cos(2 * math.pi * t / 24 + v["pas"]))
            dx = v["sens"] * 28 * math.sin(2 * math.pi * t / 31)
            w, h = img.width() * z, img.height() * z
            c.drawImageRect(img, skia.Rect.MakeXYWH(L / 2 - w / 2 + dx, H / 2 - h / 2, w, h),
                            skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kNone))
    elif famille == "rayures":
        c.drawColor(pal["fond"])
        pas = v["pas"]
        dx = (t * 14 * v["sens"]) % pas
        for k in range(-2, L // pas + 3):
            c.drawRect(skia.Rect.MakeXYWH(k * pas + pas / 2 + dx, 0, pas / 2, H), P[pal["motif"]])
        decoration(c, v["deco"], 1750, 150, 130, a1, a2, t, bat)
        decoration(c, v["deco2"], 120, 960, 100, a2, a1, t, bat, -1)
    elif famille == "biais":
        c.drawColor(pal["fond"])
        c.save()
        c.rotate(v["angle"], L / 2, H / 2)
        b = v["biais"]
        d = (t * 10 * v["sens"]) % b
        for k in range(-(2600 // b), 4000 // b):
            c.drawRect(skia.Rect.MakeXYWH(k * b + d, -700, b / 2, H + 1400), P[pal["motif"]])
        c.restore()
        decoration(c, v["deco"], 1740, 170, 130, a1, a2, t, bat)
    elif famille == "zigzag":
        c.drawColor(pal["fond"])
        c.save()
        c.translate((t * 10 * v["sens"]) % 160 - 160, bal(11, 14))
        c.drawPath(_zigzag, P[pal["motif"]])
        c.restore()
        eclair(c, 1600, 30, 0.9, a1, bat, bal(9, 2))
        eclair(c, 40, 870, 0.45, a2, bat, bal(8, 3, 2))
        for k, (x, y, r) in enumerate(((1500, 520, 8), (1840, 470, 6), (90, 300, 7), (1470, 90, 6))):
            c.drawCircle(x, y, r * (1 + 0.3 * math.sin(t * 0.9 + k * 1.7)), P[CREME])
    elif famille == "grille":
        c.drawColor(pal["fond"])
        c.save()
        c.rotate(v["angle"], L / 2, H / 2)
        m, tr = v["maille"], v["trait"]
        d = (t * 8) % m
        for k in range(-(800 // m), 3000 // m):
            c.drawRect(skia.Rect.MakeXYWH(k * m + d, -700, tr, H + 1400), P[pal["motif"]])
            c.drawRect(skia.Rect.MakeXYWH(-500, k * m - 300 + d, L + 1000, tr), P[pal["motif"]])
        c.restore()
        polaroid(c, 1720, 210, 230, 7 + bal(7, 2.5), a1, JAUNE)
        polaroid(c, 1800, 520, 170, -9 + bal(6, 2.5, 1.5), a2, CREME)
        fleur(c, 120, 960, 80, a3, JAUNE, t * 8)
    elif famille == "damier":
        c.drawColor(pal["fond"])
        x, y = _cases[..., 0], _cases[..., 1]
        dx = 40 * np.sin(y / 170 + 0.55 * t) + 24 * np.sin(y / 95 - 0.33 * t + x / 400)
        dy = 32 * np.sin(x / 210 + 0.42 * t) + 18 * np.sin(x / 120 + 0.27 * t + y / 350)
        c.drawPath(_chemin(np.stack([x + dx, y + dy], -1)), P[pal["motif"]])
        fleur(c, 1740, 170, 120, a1, a2 if a2 != a1 else JAUNE, t * 7)
        feuille(c, 1650, 380, 50, 140, -30, pal["a2"], (1715, 520), bal(6, 3))
        note(c, 30, 820, 150, pal["sombre"], -10 + bal(3.6, 9, 1.5))
    elif famille == "losanges":
        c.drawColor(pal["fond"])
        c.save()
        c.translate((t * 7 * v["sens"]) % 220 - 220, (t * 7 * 260 / 220) % 260 - 260)
        c.drawPath(_losanges, P[pal["motif"]])
        c.restore()
        etoile(c, 1730, 200, 135, 8, a1, bat, t * 5, creux=0.6)
        c.drawCircle(1730, 200, 34, P[a2])
        etoile(c, 120, 950, 70, 8, a3, bat, t * 6, creux=0.6)
    elif famille == "pois":
        c.drawColor(pal["fond"])
        e = v["ecart"]
        d = (t * 9) % e
        r = min(v["pois"], e * 0.3)
        for i in range(-1, L // e + 2):
            for j in range(-1, H // e + 2):
                c.drawCircle(i * e + d, j * e + d, r, P[pal["motif"]])
                c.drawCircle(i * e + e / 2 + d, j * e + e / 2 + d, r, P[pal["motif"]])
        g = 1 + 0.10 * pouls
        for cx, cy, ry, rot in ((1640, 200, 70, -30), (1730, 155, 80, 0), (1820, 200, 70, 30)):
            c.save()
            c.translate(cx, cy)
            c.rotate(rot)
            c.drawOval(skia.Rect.MakeLTRB(-26, -ry * g, 26, ry * g), P[a2 if a2 != pal["motif"] else CREME])
            c.restore()
        etoile(c, 130, 950, 100, 12, pal["sombre"], bat, t * 5)
    elif famille == "confettis":
        c.drawColor(pal["fond"])
        for k in v["confettis"]:
            c.save()
            c.translate(k["x"] + 26 * math.sin(0.35 * t + k["phase"]), (k["y"] + k["chute"] * t) % (H + 120) - 60)
            c.rotate(k["tour"] * t + k["phase"] * 57)
            d, coul = k["d"], (a1, a2, a3)[k["couleur"]]
            if k["forme"] == 0:
                c.drawRect(skia.Rect.MakeLTRB(-d / 2, -d * 0.22, d / 2, d * 0.22), P[coul])
            elif k["forme"] == 1:
                c.drawCircle(0, 0, d * 0.3, P[coul])
            else:
                c.drawPath(_chemin([[(0, -d * 0.45), (d * 0.42, d * 0.3), (-d * 0.42, d * 0.3)]]), P[coul])
            c.restore()
        etoile(c, 1740, 180, 115, 12, a1, bat, t * 5)
    elif famille == "rayons":
        c.drawColor(pal["fond"])
        a0 = math.radians(t * 2.5 * v["sens"])
        cx, cy = 1720, 190
        c.drawPath(_chemin([[(cx, cy)] + [(cx + 2600 * math.cos(a0 + math.radians(k * 36 + e)), cy + 2600 * math.sin(a0 + math.radians(k * 36 + e)))
                                          for e in (0, 18)] for k in range(10)]), P[pal["motif"]])
        c.drawCircle(cx, cy, 140 * bat + 16, P[CREME])
        c.drawCircle(cx, cy, 140 * bat, P[JAUNE if pal["fond"] != JAUNE else pal["a1"]])
        for k, (x, y, r) in enumerate(((1820, 640, 46), (90, 940, 34), (1600, 860, 30))):
            etoile(c, x, y, r, 4, CREME, 1 + 0.18 * math.sin(t * 0.8 + k * 1.9), t * 4, creux=0.36)
    elif famille == "spirale":
        c.drawColor(pal["fond"])
        phase = t * 14 / 120
        cx, cy = 1600, 330
        for j in range(18, -1, -1):
            c.drawCircle(cx, cy, (j + phase % 1) * 120, P[(pal["fond"], pal["motif"])[(j - int(phase)) % 2]])
        c.drawCircle(cx, cy, 130 * bat, P[a1])
        c.save()
        c.translate(cx, cy)
        c.rotate(-18 + bal(9, 4))
        _trait.setColor(a2)
        _trait.setStrokeWidth(22)
        c.drawOval(skia.Rect.MakeLTRB(-260, -62, 260, 62), _trait)
        c.restore()
        for k, (x, y, r, coul) in enumerate(((120, 930, 62, a2), (1290, 90, 36, a3), (1820, 760, 56, CREME))):
            etoile(c, x, y, r, 4, coul, 1 + 0.18 * math.sin(t * 0.8 + k * 1.9), t * 4 * (1 if k % 2 else -1), creux=0.36)
    elif famille == "nuit":
        c.drawColor(pal["fond"])
        s = _cadre_s
        d = 12 * np.sin(31 * s + 0.6 * t) + 8 * np.sin(67 * s - 0.45 * t) + 6 * np.sin(13 * s + 0.3 * t)
        c.drawPath(_chemin([np.stack([_cadre[:, 0] + d * _cadre[:, 2], _cadre[:, 1] + d * _cadre[:, 3]], -1)]), P[pal["sombre"]])
        etoile(c, 1700, 820, 120, 14, CREME, bat, t * 5)
        etoile(c, 220, 860, 70, 10, ROSE if pal["a2"] != ROSE else pal["a3"], bat, -t * 7)
        for k, (x, y, r) in enumerate(((420, 150, 7), (1320, 120, 5), (1740, 560, 7), (700, 940, 5), (1100, 900, 6), (250, 500, 5))):
            c.drawCircle(x, y, r * (1 + 0.3 * math.sin(t * 0.9 + k * 1.7)), P[CREME])
        note(c, 1580, 110, 150, CREME, 8 + bal(4.4, 9, 2), double=True)
    elif famille == "rosaces":
        c.drawColor(pal["fond"])
        rosace(c, 960, 480, 560, t * 1.2, pal["motif"], (melange(pal["motif"], CREME, 0.12), melange(pal["fond"], pal["motif"], 0.5)),
               melange(pal["motif"], CREME, 0.25), pal["fond"])
        rosace(c, 1740, 200, 140, -t * 4, CREME, (a1, a2), JAUNE, pal["sombre"])
        rosace(c, 130, 930, 90, t * 5, JAUNE, (a2, a3), CREME, pal["sombre"])
    elif famille == "foret":
        c.drawColor(pal["fond"])
        for j in range(6):
            for i in range(9):
                sapin(c, i * 250 + (125 if j % 2 else 0) - 40, 150 + j * 200, 120, pal["motif"], 2.5 * math.sin(t * 0.8 + i * 1.3 + j))
        c.drawCircle(1720, 170, 110 * bat, P[a1])
        sapin(c, 1580, 1000, 230, pal["a2"], bal(6, 1.6, 1))
        sapin(c, 1840, 1000, 290, pal["a2"], bal(7, 1.6, 2))
        sapin(c, 1710, 1000, 400, pal["sombre"], bal(8, 1.4))
    elif famille == "couchant":
        c.drawColor(pal["fond"])
        bandes = (melange(pal["fond"], ROSE, 0.6), ROSE, pal["a1"] if pal["a1"] != CREME else 0xFFFF8A3D, JAUNE)
        for y, couleur in zip((170, 330, 470, 580), bandes):
            c.drawRect(skia.Rect.MakeLTRB(0, y + bal(13, 6, y), L, H), P[couleur])
        sx = 1400 if v["miroir"] else 520
        c.drawCircle(sx, 650, 250 * (1 + 0.03 * pouls), P[CREME])
        c.drawRect(skia.Rect.MakeLTRB(0, 650, L, H), P[0xFF3D63D6])
        xs = np.arange(-40, L + 80, 40)
        mer = (0xFF2E4BB5, 0xFF1B2A6B, 0xFF24388F, 0xFF16225A, 0xFF1B2A6B)
        for k in range(5):
            ys = 700 + k * 78 + 15 * np.sin(xs / 150 + t * 0.7 * (1 if k % 2 else -1) + k * 1.3) + 6 * np.sin(xs / 61 - t * 0.5 + k)
            c.drawPath(_chemin([list(zip(xs, ys)) + [(L + 80, H + 10), (-40, H + 10)]]), P[mer[k]])
        for k, (dx, y, l) in enumerate(((0, 672, 150), (-30, 690, 90), (36, 681, 60))):
            l *= 1 + 0.25 * math.sin(t * 0.6 + k * 2)
            c.drawRoundRect(skia.Rect.MakeLTRB(sx + dx - l, y - 4, sx + dx + l, y + 4), 4, 4, P[CREME])
    c.restore()


_echantillons: dict = {}


def echantillon(fond: dict, zone=(170, 190, 1660, 860)) -> np.ndarray:
    """Background colours (N×3, 0..255) behind the text: the background drawn small at three instants,
    pixels of the lyrics area. Used to pick a readable ink (render.py's contrast guard)."""
    cle = (cle_fond(fond), zone)
    if cle not in _echantillons:
        k = 1 / 8
        w, h = int(L * k), int(H * k)
        surface = skia.Surface(w, h)
        x0, y0, x1, y1 = (int(v * k) for v in zone)
        pix = []
        for t in (0.7, 2.0, 3.3):
            with surface as c:
                c.save()
                c.scale(k, k)
                decor(c, fond, t, 0.3)
                c.restore()
            img = surface.makeImageSnapshot().toarray()  # BGRA or RGBA depending on the platform
            rgb = img[y0:y1, x0:x1, :3].reshape(-1, 3).astype(np.float32)
            if surface.imageInfo().colorType() == skia.kBGRA_8888_ColorType:
                rgb = rgb[:, ::-1]
            pix.append(rgb)
        _echantillons[cle] = np.concatenate(pix)
    return _echantillons[cle]


def _luminances(rgb: np.ndarray) -> np.ndarray:
    v = rgb / 255
    v = np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)
    return v @ np.array([0.2126, 0.7152, 0.0722])


def contraste_sur(couleur: int, rgb: np.ndarray, centile: float = 10) -> float:
    """WCAG contrast of a colour on a sampled background: the low percentile (worst 10% of pixels)."""
    lc = _luminances(np.array([[(couleur >> 16) & 255, (couleur >> 8) & 255, couleur & 255]], np.float32))[0]
    lf = _luminances(rgb)
    r = (np.maximum(lc, lf) + 0.05) / (np.minimum(lc, lf) + 0.05)
    return float(np.percentile(r, centile))


def opacite_lisible(couleur: int, rgb: np.ndarray, depart: float, minimum: float = 3.0, centile: float = 10) -> float:
    """Smallest opacity (from `depart` up) at which the colour over the background still reaches `minimum`:1
    (low percentile of pixels): upcoming words stay paler without becoming unreadable."""
    c = np.array([(couleur >> 16) & 255, (couleur >> 8) & 255, couleur & 255], np.float32)
    lf = _luminances(rgb)
    for a in np.arange(depart, 1.0001, 0.05):
        lm = _luminances(rgb * (1 - a) + c * a)
        r = (np.maximum(lm, lf) + 0.05) / (np.minimum(lm, lf) + 0.05)
        if np.percentile(r, centile) >= minimum:
            return float(min(a, 1.0))
    return 1.0


def contour_objets(fond: dict) -> int:
    """Outline colour of small objects: dark on light backgrounds, cream on dark ones."""
    pal = palette_de(fond)
    return pal["sombre"] if pal["clair"] or fond["famille"] in ("rayures", "pois", "damier", "losanges") else CREME

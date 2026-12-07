"""Small illustrated objects dropped into the karaoke video when a keyword is sung, plus shooting stars and
meteorites crossing the screen. Used by render.py.

Each object is drawn as flat shapes in a unit square centred on (0, 0), with a thin outline that lifts it off the
background. Two kinds of appearance:
  1. a sung keyword (MOTS_CHANT): the object lands above the lyrics band, on the left or the right;
  2. the sky: shooting stars and meteorites, the only things that cross the screen (behind the text).
Keyword objects never land on the sung lyrics or the title/artist band.
"""
import bisect
import math
import re
import unicodedata
from pathlib import Path

import numpy as np
import skia

L, H = 1920, 1080
CREME, VERT, VERTCLAIR, ROSE, ROUGE, JAUNE = 0xFFFFF3CF, 0xFF12301F, 0xFF1F9D55, 0xFFFF4F8B, 0xFFE63946, 0xFFFFC93C
BLEU, ORANGE, VIOLET, NUIT, TURQUOISE, MENTHE = 0xFF6EC6F2, 0xFFFF8A3D, 0xFF5B2DA8, 0xFF1B2A6B, 0xFF14B8A6, 0xFF8FE0B4
PRUNE, BORDEAUX, BLANC = 0xFF2E1463, 0xFF3A0A12, 0xFFFFFFFF
GRIS, ARGENT, BRUN, PEAU, OR_ = 0xFF56607A, 0xFFC9D3DD, 0xFF8B5A2B, 0xFFF2C38B, 0xFFF0A92E
BLEUFONCE = 0xFF2F6FD6

_INTER = Path(__file__).resolve().parent.parent / "assets" / "fonts" / "Inter-Black.ttf"  # shipped with the skill
_police = []


def _font(taille):
    if not _police:
        _police.append(skia.Typeface.MakeFromFile(str(_INTER)))
    f = skia.Font(_police[0], taille)
    f.setEdging(skia.Font.Edging.kAntiAlias)
    f.setSubpixel(True)
    return f


# ---------------------------------------------------------------- basic shapes (units: unit square)

def cercle(x, y, r):
    p = skia.Path()
    p.addCircle(x, y, r)
    return p


def ovale(l, t, r, b):
    p = skia.Path()
    p.addOval(skia.Rect.MakeLTRB(l, t, r, b))
    return p


def rect(l, t, r, b, rayon=0.0):
    p = skia.Path()
    if rayon:
        p.addRoundRect(skia.Rect.MakeLTRB(l, t, r, b), rayon, rayon)
    else:
        p.addRect(skia.Rect.MakeLTRB(l, t, r, b))
    return p


def poly(*pts):
    p = skia.Path()
    p.addPoly([skia.Point(x, y) for x, y in pts], True)
    return p


def trait(*xy):
    """Polyline: trait(x0, y0, x1, y1, ...)."""
    p = skia.Path()
    p.moveTo(xy[0], xy[1])
    for k in range(2, len(xy), 2):
        p.lineTo(xy[k], xy[k + 1])
    return p


def etoile_pts(cx, cy, r, n=5, creux=0.45, angle=-90):
    return [(cx + (r if i % 2 == 0 else r * creux) * math.cos(math.radians(angle + 180 * i / n)),
             cy + (r if i % 2 == 0 else r * creux) * math.sin(math.radians(angle + 180 * i / n))) for i in range(2 * n)]


def tourne(p, deg, cx=0.0, cy=0.0):
    q = skia.Path(p)
    q.transform(skia.Matrix.RotateDeg(deg, skia.Point(cx, cy)))
    return q


def moins(a, b):
    return skia.Op(a, b, skia.PathOp.kDifference_PathOp)


def coeur_path(cx, cy, s):
    p = skia.Path()
    p.moveTo(cx, cy + 0.42 * s)
    p.cubicTo(cx - 0.62 * s, cy + 0.02 * s, cx - 0.5 * s, cy - 0.52 * s, cx, cy - 0.22 * s)
    p.cubicTo(cx + 0.5 * s, cy - 0.52 * s, cx + 0.62 * s, cy + 0.02 * s, cx, cy + 0.42 * s)
    p.close()
    return p


# An object = list of elements (path, colour, width): width None = filled, otherwise a stroke of that width.
# ("texte", string, x, y, size, colour) for a text element (no outline).

def _chaussure():
    haut = skia.Path()
    haut.moveTo(-0.44, 0.13)
    haut.lineTo(-0.41, -0.12)
    haut.quadTo(-0.33, -0.22, -0.18, -0.17)
    haut.lineTo(-0.02, -0.02)
    haut.quadTo(0.30, 0.0, 0.43, 0.07)
    haut.quadTo(0.48, 0.13, 0.42, 0.14)
    haut.close()
    vague = skia.Path()
    vague.moveTo(-0.30, 0.07)
    vague.quadTo(-0.05, 0.10, 0.22, 0.02)
    return [(rect(-0.47, 0.10, 0.47, 0.24, 0.07), CREME, None), (haut, ROUGE, None), (vague, CREME, 0.045),
            (trait(-0.17, -0.12, -0.08, -0.15), BLANC, 0.03), (trait(-0.10, -0.06, -0.01, -0.09), BLANC, 0.03),
            (trait(-0.03, -0.01, 0.06, -0.04), BLANC, 0.03), (rect(-0.47, 0.19, 0.47, 0.24, 0.03), GRIS, None)]


def _velo():
    cadre = [(trait(-0.26, 0.14, -0.06, -0.12, 0.0, 0.14, -0.26, 0.14), ROUGE, 0.05),
             (trait(-0.06, -0.12, 0.18, -0.12, 0.0, 0.14), ROUGE, 0.05),
             (trait(0.18, -0.12, 0.26, 0.14), ROUGE, 0.05),
             (trait(0.18, -0.12, 0.15, -0.22, 0.25, -0.24), NUIT, 0.04)]
    roues = [(cercle(-0.26, 0.14, 0.2), NUIT, 0.055), (cercle(0.26, 0.14, 0.2), NUIT, 0.055),
             (cercle(-0.26, 0.14, 0.03), NUIT, None), (cercle(0.26, 0.14, 0.03), NUIT, None)]
    return roues + cadre + [(rect(-0.14, -0.2, -0.0, -0.15, 0.025), NUIT, None), (cercle(0.0, 0.14, 0.045), JAUNE, None)]


def _roue():
    rayons = [(trait(0, 0, 0.36 * math.cos(a), 0.36 * math.sin(a)), ARGENT, 0.025) for a in np.linspace(0, 2 * math.pi, 12, endpoint=False)]
    return [(cercle(0, 0, 0.42), NUIT, 0.09), (cercle(0, 0, 0.36), ARGENT, 0.02)] + rayons + [(cercle(0, 0, 0.07), JAUNE, None)]


def _casque():
    dome = skia.Path()
    dome.moveTo(-0.44, 0.12)
    dome.cubicTo(-0.44, -0.40, 0.40, -0.40, 0.46, 0.06)
    dome.lineTo(0.30, 0.12)
    dome.close()
    fentes = [(ovale(-0.30 + 0.17 * k, -0.24 + abs(k - 1.5) * 0.04, -0.20 + 0.17 * k, -0.04 + abs(k - 1.5) * 0.04), NUIT, None) for k in range(4)]
    return [(dome, JAUNE, None)] + fentes + [(rect(-0.46, 0.08, 0.34, 0.16, 0.04), NUIT, None),
                                               (trait(-0.30, 0.16, -0.10, 0.36, 0.12, 0.16), NUIT, 0.03)]


def _lunettes():
    sangle = skia.Path()
    sangle.moveTo(-0.48, 0.02)
    sangle.quadTo(0, -0.08, 0.48, 0.02)
    return [(sangle, ROSE, 0.07), (ovale(-0.40, -0.16, -0.04, 0.16), NUIT, None), (ovale(0.04, -0.16, 0.40, 0.16), NUIT, None),
            (ovale(-0.35, -0.11, -0.09, 0.11), BLEU, None), (ovale(0.09, -0.11, 0.35, 0.11), BLEU, None),
            (trait(-0.06, -0.02, 0.06, -0.02), NUIT, 0.05), (ovale(-0.30, -0.08, -0.22, -0.02), BLANC, None),
            (ovale(0.14, -0.08, 0.22, -0.02), BLANC, None)]


def _bonnet():
    dome = skia.Path()
    dome.moveTo(-0.40, 0.22)
    dome.cubicTo(-0.44, -0.42, 0.44, -0.42, 0.40, 0.22)
    dome.close()
    return [(dome, ROSE, None), (rect(-0.42, 0.14, 0.42, 0.26, 0.05), ROUGE, None),
            (ovale(-0.24, -0.20, -0.08, -0.08), CREME, None), (ovale(-0.06, 0.02, 0.10, 0.10), CREME, None)]


def _vague():
    p = skia.Path()
    p.moveTo(-0.48, 0.30)
    p.cubicTo(-0.40, -0.10, -0.10, -0.40, 0.20, -0.32)
    p.cubicTo(0.44, -0.26, 0.48, 0.0, 0.30, 0.04)
    p.cubicTo(0.18, 0.06, 0.12, -0.10, 0.20, -0.14)
    p.cubicTo(0.0, -0.12, -0.10, 0.10, 0.0, 0.30)
    p.close()
    ecume = skia.Path()
    ecume.moveTo(-0.30, 0.06)
    ecume.cubicTo(-0.22, -0.14, -0.02, -0.28, 0.20, -0.25)
    return [(p, BLEUFONCE, None), (ecume, BLANC, 0.05), (rect(-0.48, 0.26, 0.48, 0.34, 0.04), BLEU, None)]


def _goutte():
    p = skia.Path()
    p.moveTo(0, -0.44)
    p.cubicTo(0.12, -0.22, 0.32, -0.02, 0.32, 0.14)
    p.cubicTo(0.32, 0.34, 0.16, 0.44, 0, 0.44)
    p.cubicTo(-0.16, 0.44, -0.32, 0.34, -0.32, 0.14)
    p.cubicTo(-0.32, -0.02, -0.12, -0.22, 0, -0.44)
    p.close()
    return [(p, BLEU, None), (ovale(-0.20, 0.04, -0.10, 0.24), BLANC, None)]


def _medaille():
    return [(poly((-0.30, -0.46), (-0.10, -0.46), (0.06, -0.02), (-0.12, 0.0)), BLEUFONCE, None),
            (poly((0.30, -0.46), (0.10, -0.46), (-0.06, -0.02), (0.12, 0.0)), ROUGE, None),
            (cercle(0, 0.16, 0.28), OR_, None), (cercle(0, 0.16, 0.20), JAUNE, None),
            (poly(*etoile_pts(0, 0.17, 0.13)), OR_, None)]


def _chrono():
    return [(rect(-0.07, -0.46, 0.07, -0.34, 0.02), NUIT, None), (rect(0.20, -0.38, 0.32, -0.28, 0.02), NUIT, None),
            (cercle(0, 0.06, 0.40), NUIT, None), (cercle(0, 0.06, 0.32), CREME, None),
            (trait(0, 0.06, 0, -0.18), ROUGE, 0.05), (trait(0, 0.06, 0.14, 0.12), NUIT, 0.05),
            (cercle(0, 0.06, 0.04), ROUGE, None)] + \
           [(trait(0.27 * math.cos(a), 0.06 + 0.27 * math.sin(a), 0.31 * math.cos(a), 0.06 + 0.31 * math.sin(a)), NUIT, 0.03)
            for a in np.linspace(0, 2 * math.pi, 12, endpoint=False)]


def _coeur():
    return [(coeur_path(0, 0.02, 1.0), ROUGE, None), (ovale(-0.30, -0.24, -0.18, -0.10), ROSE, None)]


def _dossard():
    return [(rect(-0.44, -0.32, 0.44, 0.32, 0.04), CREME, None), (rect(-0.44, -0.32, 0.44, -0.18, 0.04), ROUGE, None),
            ("texte", "42", 0.0, 0.25, 0.42, NUIT),
            (cercle(-0.36, -0.25, 0.03), ARGENT, None), (cercle(0.36, -0.25, 0.03), ARGENT, None),
            (cercle(-0.36, 0.25, 0.03), ARGENT, None), (cercle(0.36, 0.25, 0.03), ARGENT, None)]


def _montagne():
    return [(poly((-0.48, 0.34), (-0.12, -0.28), (0.12, 0.10), (0.24, -0.06), (0.48, 0.34)), VERTCLAIR, None),
            (poly((-0.12, -0.28), (-0.24, -0.08), (-0.16, -0.12), (-0.10, -0.04), (-0.02, -0.12)), CREME, None),
            (trait(-0.12, -0.28, -0.12, -0.46), NUIT, 0.03), (poly((-0.12, -0.46), (0.06, -0.41), (-0.12, -0.36)), ROUGE, None)]


def _drapeau():
    items = [(trait(-0.36, 0.46, -0.36, -0.44), NUIT, 0.06), (rect(-0.34, -0.42, 0.44, 0.06), BLANC, None)]
    for i in range(4):
        for j in range(3):
            if (i + j) % 2 == 0:
                items.append((rect(-0.34 + i * 0.195, -0.42 + j * 0.16, -0.34 + (i + 1) * 0.195, -0.42 + (j + 1) * 0.16), NUIT, None))
    return items


def _bouteille():
    return [(rect(-0.10, -0.46, 0.10, -0.34, 0.03), ROUGE, None), (rect(-0.13, -0.36, 0.13, -0.28, 0.02), NUIT, None),
            (rect(-0.22, -0.30, 0.22, 0.46, 0.09), BLEU, None), (rect(-0.22, -0.04, 0.22, 0.18), CREME, None),
            (poly((0, -0.0), (-0.06, 0.10), (0.06, 0.10)), BLEUFONCE, None), (rect(-0.15, -0.24, -0.08, -0.08, 0.03), BLANC, None)]


def _banane():
    p = skia.Path()
    p.moveTo(-0.40, -0.18)
    p.cubicTo(-0.30, 0.30, 0.20, 0.38, 0.44, 0.02)
    p.cubicTo(0.20, 0.20, -0.20, 0.12, -0.32, -0.24)
    p.close()
    return [(p, JAUNE, None), (trait(-0.36, -0.22, -0.40, -0.32), BRUN, 0.06), (cercle(0.43, 0.03, 0.03), BRUN, None)]


def _haltere():
    return [(trait(-0.40, 0, 0.40, 0), ARGENT, 0.07), (rect(-0.34, -0.26, -0.22, 0.26, 0.04), NUIT, None),
            (rect(-0.22, -0.18, -0.14, 0.18, 0.03), NUIT, None), (rect(0.22, -0.26, 0.34, 0.26, 0.04), NUIT, None),
            (rect(0.14, -0.18, 0.22, 0.18, 0.03), NUIT, None)]


def _pansement():
    items = [(rect(-0.46, -0.15, 0.46, 0.15, 0.15), PEAU, None), (rect(-0.15, -0.12, 0.15, 0.12, 0.03), CREME, None)]
    items += [(cercle(x, y, 0.018), 0xFFD9A066, None) for x in (-0.34, -0.25) for y in (-0.05, 0.05)]
    items += [(cercle(x, y, 0.018), 0xFFD9A066, None) for x in (0.25, 0.34) for y in (-0.05, 0.05)]
    return [(tourne(p, -35), c, e) if not isinstance(p, str) else (p, c, e) for p, c, e in items]


def _thermometre():
    items = [(rect(-0.09, -0.44, 0.09, 0.20, 0.09), BLANC, None), (cercle(0, 0.28, 0.16), ROUGE, None),
             (rect(-0.04, -0.20, 0.04, 0.24, 0.04), ROUGE, None)]
    items += [(trait(0.03, y, 0.08, y), GRIS, 0.02) for y in (-0.34, -0.26, -0.18, -0.10, -0.02)]
    return [(tourne(p, 20), c, e) for p, c, e in items]


def _zzz():
    lune = moins(cercle(-0.12, 0.08, 0.30), cercle(0.02, -0.02, 0.26))
    return [(lune, JAUNE, None), (trait(0.12, -0.38, 0.28, -0.38, 0.12, -0.20, 0.28, -0.20), BLANC, 0.05),
            (trait(0.26, -0.06, 0.38, -0.06, 0.26, 0.06, 0.38, 0.06), BLANC, 0.045),
            (trait(0.30, 0.20, 0.38, 0.20, 0.30, 0.29, 0.38, 0.29), BLANC, 0.04)]


def _eclair():
    return [(poly((0.10, -0.48), (-0.30, 0.06), (-0.02, 0.06), (-0.12, 0.48), (0.32, -0.10), (0.04, -0.10), (0.16, -0.48)), JAUNE, None)]


def _flamme():
    def fl(s, dy):
        p = skia.Path()
        p.moveTo(0, 0.44 * s + dy)
        p.cubicTo(-0.40 * s, 0.44 * s + dy, -0.40 * s, 0.0 + dy, -0.20 * s, -0.16 * s + dy)
        p.cubicTo(-0.18 * s, -0.04 * s + dy, -0.10 * s, -0.0 + dy, -0.06 * s, -0.04 * s + dy)
        p.cubicTo(-0.12 * s, -0.24 * s + dy, 0.0, -0.40 * s + dy, 0.06 * s, -0.48 * s + dy)
        p.cubicTo(0.10 * s, -0.30 * s + dy, 0.42 * s, -0.12 * s + dy, 0.36 * s, 0.14 * s + dy)
        p.cubicTo(0.34 * s, 0.36 * s + dy, 0.18 * s, 0.44 * s + dy, 0, 0.44 * s + dy)
        p.close()
        return p
    return [(fl(1.0, 0), ORANGE, None), (fl(0.6, 0.17), JAUNE, None)]


def _algue():
    items = []
    for x, h, ph in ((-0.22, 0.86, 0), (0.02, 0.70, 1.2), (0.22, 0.80, 2.3)):
        p = skia.Path()
        p.moveTo(x, 0.44)
        for k in range(1, 7):
            y = 0.44 - h * k / 6
            p.quadTo(x + 0.10 * math.sin(k * 1.6 + ph), y + h / 12, x + 0.04 * math.sin(k * 1.6 + ph + 1), y)
        items.append((p, VERTCLAIR, 0.08))
    return items + [(cercle(0.34, -0.30, 0.05), BLEU, None), (cercle(0.40, -0.16, 0.035), BLEU, None)]


def _lune():
    return [(moins(cercle(0, 0, 0.40), cercle(0.18, -0.12, 0.34)), JAUNE, None),
            (cercle(-0.22, 0.12, 0.04), OR_, None), (cercle(-0.12, 0.26, 0.03), OR_, None)]


def _soleil():
    rayons = [(tourne(poly((0, -0.47), (0.07, -0.33), (-0.07, -0.33)), a), ORANGE, None) for a in range(0, 360, 30)]
    return rayons + [(cercle(0, 0, 0.27), JAUNE, None), (ovale(-0.14, -0.14, -0.04, -0.06), CREME, None)]


def _carte():
    items = [(poly((-0.46, -0.30), (-0.16, -0.38), (-0.16, 0.32), (-0.46, 0.40)), CREME, None),
             (poly((-0.16, -0.38), (0.16, -0.30), (0.16, 0.40), (-0.16, 0.32)), 0xFFEBDDB0, None),
             (poly((0.16, -0.30), (0.46, -0.38), (0.46, 0.32), (0.16, 0.40)), CREME, None),
             (ovale(-0.08, -0.22, 0.12, -0.06), VERTCLAIR, None)]
    pts = [(-0.36, 0.24), (-0.22, 0.10), (-0.06, 0.16), (0.08, 0.02), (0.20, 0.08), (0.30, -0.12)]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        items.append((trait((x0 * 2 + x1) / 3, (y0 * 2 + y1) / 3, (x0 + x1 * 2) / 3, (y0 + y1 * 2) / 3), ROUGE, 0.035))
    items += [(trait(0.27, -0.24, 0.39, -0.12), ROUGE, 0.05), (trait(0.39, -0.24, 0.27, -0.12), ROUGE, 0.05)]
    return items


def _trophee():
    coupe = skia.Path()
    coupe.moveTo(-0.28, -0.40)
    coupe.lineTo(0.28, -0.40)
    coupe.cubicTo(0.28, -0.02, 0.10, 0.06, 0, 0.06)
    coupe.cubicTo(-0.10, 0.06, -0.28, -0.02, -0.28, -0.40)
    coupe.close()
    anse = lambda s: (trait(0.26 * s, -0.32, 0.40 * s, -0.30, 0.38 * s, -0.12, 0.18 * s, -0.04), OR_, 0.05)
    return [anse(1), anse(-1), (coupe, JAUNE, None), (rect(-0.05, 0.04, 0.05, 0.22), OR_, None),
            (rect(-0.20, 0.22, 0.20, 0.30, 0.02), OR_, None), (rect(-0.26, 0.30, 0.26, 0.44, 0.03), BRUN, None),
            (poly(*etoile_pts(0, -0.20, 0.11)), CREME, None)]


def _flocon():
    items = []
    for a in range(0, 360, 60):
        items.append((tourne(trait(0, 0, 0, -0.44), a), BLANC, 0.06))
        items.append((tourne(trait(-0.12, -0.36, 0, -0.26, 0.12, -0.36), a), BLANC, 0.05))
    return items + [(cercle(0, 0, 0.08), BLEU, None)]


def _fleur():
    items = [(tourne(ovale(-0.11, -0.46, 0.11, -0.06), a), ROSE, None) for a in range(0, 360, 45)]
    return items + [(cercle(0, 0, 0.14), JAUNE, None)]


def _diamant():
    return [(poly((-0.42, -0.12), (-0.24, -0.34), (0.24, -0.34), (0.42, -0.12), (0, 0.42)), BLEU, None),
            (poly((-0.42, -0.12), (0.42, -0.12), (0.24, -0.34), (-0.24, -0.34)), 0xFFB5E6FA, None),
            (poly((-0.14, -0.12), (0.14, -0.12), (0, 0.42)), 0xFF9BD8F5, None),
            (trait(-0.24, -0.34, -0.14, -0.12, 0, -0.34, 0.14, -0.12, 0.24, -0.34), BLEUFONCE, 0.025),
            (trait(-0.42, -0.12, 0, 0.42, 0.42, -0.12), BLEUFONCE, 0.025)]


def _rosace():
    items = [(cercle(0, 0, 0.44), NUIT, None), (cercle(0, 0, 0.40), BLEUFONCE, None)]
    for k in range(12):
        items.append((tourne(ovale(-0.05, -0.38, 0.05, -0.15), k * 30), (ROUGE, JAUNE)[k % 2], None))
    return items + [(cercle(0, 0, 0.14), NUIT, None), (cercle(0, 0, 0.10), VIOLET, None), (cercle(0, 0, 0.04), JAUNE, None)]


def _cloche():
    p = skia.Path()
    p.moveTo(-0.38, 0.24)
    p.cubicTo(-0.26, 0.14, -0.30, -0.36, 0, -0.36)
    p.cubicTo(0.30, -0.36, 0.26, 0.14, 0.38, 0.24)
    p.close()
    return [(rect(-0.05, -0.46, 0.05, -0.34, 0.02), BRUN, None), (cercle(0, 0.30, 0.09), OR_, None), (p, JAUNE, None),
            (rect(-0.40, 0.20, 0.40, 0.28, 0.04), OR_, None), (ovale(-0.18, -0.24, -0.10, -0.02), CREME, None)]


def _sapin():
    return [(rect(-0.05, 0.30, 0.05, 0.46), BRUN, None), (poly((0, -0.10), (0.38, 0.34), (-0.38, 0.34)), VERTCLAIR, None),
            (poly((0, -0.30), (0.30, 0.10), (-0.30, 0.10)), VERTCLAIR, None), (poly((0, -0.48), (0.22, -0.12), (-0.22, -0.12)), VERTCLAIR, None)]


def _feuille():
    p = skia.Path()
    p.moveTo(0, -0.46)
    p.cubicTo(0.36, -0.26, 0.36, 0.20, 0, 0.36)
    p.cubicTo(-0.36, 0.20, -0.36, -0.26, 0, -0.46)
    p.close()
    return [(tourne(p, 30), ORANGE, None), (tourne(trait(0, -0.36, 0, 0.46), 30), BRUN, 0.035),
            (tourne(trait(0, -0.05, 0.16, -0.18), 30), BRUN, 0.025), (tourne(trait(0, 0.12, -0.16, -0.02), 30), BRUN, 0.025)]


def _champignon():
    chapeau = skia.Path()
    chapeau.moveTo(-0.44, 0.02)
    chapeau.cubicTo(-0.44, -0.46, 0.44, -0.46, 0.44, 0.02)
    chapeau.close()
    return [(rect(-0.13, -0.02, 0.13, 0.42, 0.08), CREME, None), (chapeau, ROUGE, None),
            (cercle(-0.20, -0.14, 0.07), CREME, None), (cercle(0.06, -0.26, 0.06), CREME, None), (cercle(0.24, -0.08, 0.05), CREME, None)]


def _piano():
    items = [(rect(-0.46, -0.30, 0.46, 0.30, 0.04), NUIT, None)]
    for k in range(6):
        items.append((rect(-0.42 + k * 0.14, -0.26, -0.30 + k * 0.14, 0.26, 0.02), CREME, None))
    for k in (0, 1, 3, 4):
        items.append((rect(-0.33 + k * 0.14, -0.26, -0.25 + k * 0.14, 0.04, 0.015), NUIT, None))
    return items


def _disco():
    items = [(trait(0, -0.48, 0, -0.38), ARGENT, 0.03), (cercle(0, 0.02, 0.40), GRIS, None)]
    for i in range(-3, 4):
        for j in range(-3, 4):
            x, y = i * 0.11, 0.02 + j * 0.11
            if x * x + (y - 0.02) ** 2 < 0.33 ** 2:
                items.append((rect(x - 0.045, y - 0.045, x + 0.045, y + 0.045, 0.01), (ARGENT, 0xFFE8EEF5, BLEU, ROSE)[(i * 3 + j * 5) % 4], None))
    return items + [(poly(*etoile_pts(0.30, -0.30, 0.12, 4, 0.3)), BLANC, None)]


def _etoile():
    return [(poly(*etoile_pts(0, 0.03, 0.48)), JAUNE, None), (cercle(-0.08, -0.04, 0.05), CREME, None)]


def _planete():
    anneau = ovale(-0.48, -0.10, 0.48, 0.14)
    avant = skia.Path()
    avant.moveTo(-0.48, 0.02)
    avant.cubicTo(-0.48, 0.20, 0.48, 0.20, 0.48, 0.02)
    return [(tourne(anneau, -18), JAUNE, 0.05), (cercle(0, 0, 0.28), VIOLET, None),
            (ovale(-0.20, -0.12, 0.04, -0.04), ROSE, None), (ovale(-0.04, 0.08, 0.18, 0.15), ROSE, None),
            (tourne(avant, -18), JAUNE, 0.05)]


def _etoile_filante():
    return [(trait(-0.46, 0.36, 0.0, -0.04), ORANGE, 0.07), (trait(-0.38, 0.12, 0.0, -0.04), ROSE, 0.05),
            (trait(-0.20, 0.46, 0.0, -0.04), JAUNE, 0.05), (poly(*etoile_pts(0.16, -0.16, 0.30)), JAUNE, None)]


def _aura():
    pointes = [(tourne(poly((0, -0.48), (0.10, -0.24), (-0.10, -0.24)), a), JAUNE, None) for a in range(0, 360, 30)]
    return pointes + [(cercle(0, 0, 0.32), OR_, None), (cercle(0, 0, 0.22), JAUNE, None), (cercle(0, 0, 0.12), CREME, None)]


def _oeil():
    amande = skia.Path()
    amande.moveTo(-0.46, 0.04)
    amande.quadTo(0, -0.42, 0.46, 0.04)
    amande.quadTo(0, 0.38, -0.46, 0.04)
    amande.close()
    cils = [(trait(x, -0.16 - 0.08 * (1 - abs(x) * 2), x * 1.25, -0.30 - 0.06 * (1 - abs(x) * 2)), NUIT, 0.035) for x in (-0.24, 0, 0.24)]
    return cils + [(amande, BLANC, None), (cercle(0, 0.04, 0.18), BRUN, None), (cercle(0, 0.04, 0.09), NUIT, None),
                   (cercle(0.06, -0.02, 0.04), BLANC, None)]


def _palmier():
    tronc = skia.Path()
    tronc.moveTo(0.02, 0.46)
    tronc.quadTo(-0.06, 0.10, 0.06, -0.20)
    feuilles = []
    for a, l in ((-150, 0.36), (-120, 0.32), (-60, 0.32), (-30, 0.36), (-90, 0.28)):
        f = skia.Path()
        f.moveTo(0.06, -0.20)
        r = math.radians(a)
        ex, ey = 0.06 + l * math.cos(r) * 1.1, -0.20 + l * math.sin(r) * 0.8 + 0.1
        f.quadTo(0.06 + l * 0.6 * math.cos(r) - 0.06, -0.20 + l * 0.6 * math.sin(r) - 0.08, ex, ey)
        f.quadTo(0.06 + l * 0.6 * math.cos(r) + 0.04, -0.20 + l * 0.6 * math.sin(r) + 0.02, 0.06, -0.20)
        feuilles.append((f, VERTCLAIR, None))
    return [(tronc, BRUN, 0.08)] + feuilles + [(cercle(0.0, -0.16, 0.05), BRUN, None), (cercle(0.11, -0.15, 0.05), BRUN, None)]


def _appareil():
    return [(rect(-0.44, -0.24, 0.44, 0.30, 0.06), NUIT, None), (rect(-0.20, -0.34, 0.06, -0.20, 0.03), NUIT, None),
            (cercle(0, 0.04, 0.20), CREME, None), (cercle(0, 0.04, 0.14), BLEUFONCE, None), (cercle(-0.04, 0.0, 0.04), BLANC, None),
            (rect(0.24, -0.18, 0.36, -0.10, 0.02), JAUNE, None), (rect(-0.44, -0.08, 0.44, -0.04), ROUGE, None)]


def _sablier():
    return [(rect(-0.32, -0.46, 0.32, -0.36, 0.03), BRUN, None), (rect(-0.32, 0.36, 0.32, 0.46, 0.03), BRUN, None),
            (poly((-0.24, -0.36), (0.24, -0.36), (0.03, 0.0), (0.24, 0.36), (-0.24, 0.36), (-0.03, 0.0)), 0xFFDDF3FF, None),
            (poly((-0.12, -0.18), (0.12, -0.18), (0.0, -0.02)), JAUNE, None),
            (poly((-0.20, 0.34), (0.20, 0.34), (0.0, 0.14)), JAUNE, None), (trait(0, -0.02, 0, 0.16), JAUNE, 0.02)]


def _reveil():
    items = [(cercle(-0.26, -0.30, 0.13), ROUGE, None), (cercle(0.26, -0.30, 0.13), ROUGE, None),
             (trait(-0.24, 0.30, -0.32, 0.44), NUIT, 0.05), (trait(0.24, 0.30, 0.32, 0.44), NUIT, 0.05),
             (cercle(0, 0.02, 0.38), ROUGE, None), (cercle(0, 0.02, 0.30), CREME, None),
             (trait(0, 0.02, 0, -0.18), NUIT, 0.045), (trait(0, 0.02, 0.14, 0.10), NUIT, 0.045)]
    return items + [(cercle(0.25 * math.cos(a), 0.02 + 0.25 * math.sin(a), 0.02), NUIT, None) for a in np.linspace(0, 2 * math.pi, 4, endpoint=False)]


def _bouclier():
    p = skia.Path()
    p.moveTo(0, -0.46)
    p.lineTo(0.38, -0.32)
    p.cubicTo(0.38, 0.10, 0.20, 0.32, 0, 0.46)
    p.cubicTo(-0.20, 0.32, -0.38, 0.10, -0.38, -0.32)
    p.close()
    q = skia.Path(p)
    q.transform(skia.Matrix.Scale(0.76, 0.76))
    return [(p, GRIS, None), (q, ARGENT, None), (poly((0.06, -0.30), (-0.14, 0.04), (0.0, 0.04), (-0.06, 0.30), (0.16, -0.06), (0.02, -0.06), (0.10, -0.30)), JAUNE, None)]


def _crane():
    tete = skia.Path()
    tete.moveTo(-0.20, 0.30)
    tete.lineTo(-0.20, 0.16)
    tete.cubicTo(-0.48, 0.06, -0.44, -0.42, 0, -0.42)
    tete.cubicTo(0.44, -0.42, 0.48, 0.06, 0.20, 0.16)
    tete.lineTo(0.20, 0.30)
    tete.close()
    return [(tete, CREME, None), (ovale(-0.25, -0.16, -0.05, 0.04), NUIT, None), (ovale(0.05, -0.16, 0.25, 0.04), NUIT, None),
            (poly((0, 0.06), (-0.05, 0.14), (0.05, 0.14)), NUIT, None),
            (trait(-0.08, 0.20, -0.08, 0.30), NUIT, 0.03), (trait(0.0, 0.20, 0.0, 0.30), NUIT, 0.03), (trait(0.08, 0.20, 0.08, 0.30), NUIT, 0.03),
            (cercle(-0.13, -0.08, 0.03), BLANC, None), (cercle(0.17, -0.08, 0.03), BLANC, None),
            (ovale(-0.40, 0.0, -0.28, 0.08), ROSE, None), (ovale(0.28, 0.0, 0.40, 0.08), ROSE, None)]


def _coeur_brise():
    c = coeur_path(0, 0.02, 1.0)
    fente = poly((-0.02, -0.40), (0.06, -0.14), (-0.06, 0.04), (0.04, 0.22), (0.0, 0.50), (0.6, 0.5), (0.6, -0.5))
    gauche = moins(c, fente)
    droite = skia.Op(c, fente, skia.PathOp.kIntersect_PathOp)
    return [(tourne(gauche, -8, 0, 0.4), ROUGE, None), (tourne(droite, 8, 0, 0.4), ROUGE, None)]


def _note():
    tete = tourne(ovale(-0.30, 0.18, 0.04, 0.42), -22, -0.13, 0.30)
    crochet = skia.Path()
    crochet.moveTo(0.0, -0.44)
    crochet.cubicTo(0.06, -0.24, 0.36, -0.20, 0.24, 0.10)
    crochet.cubicTo(0.26, -0.08, 0.14, -0.16, 0.0, -0.20)
    crochet.close()
    return [(tete, JAUNE, None), (rect(-0.02, -0.44, 0.05, 0.30), JAUNE, None), (crochet, JAUNE, None)]


def _meteorite():
    roc = poly((-0.40, -0.06), (-0.30, -0.30), (-0.04, -0.40), (0.24, -0.34), (0.40, -0.12), (0.38, 0.16), (0.20, 0.36),
               (-0.10, 0.40), (-0.34, 0.26))
    return [(roc, 0xFF8A6A55, None), (ovale(-0.30, -0.26, -0.02, -0.04), 0xFFA88B72, None),
            (cercle(0.14, -0.14, 0.09), 0xFF6B5040, None), (cercle(-0.14, 0.16, 0.12), 0xFF6B5040, None),
            (cercle(0.22, 0.16, 0.06), 0xFF6B5040, None)]


def _question():
    return [(cercle(0, 0, 0.44), JAUNE, None), ("texte", "?", 0.0, 0.22, 0.62, NUIT)]


OBJETS = {
    # sport & everyday
    "chaussure": _chaussure, "vélo": _velo, "roue": _roue, "casque": _casque, "lunettes de natation": _lunettes,
    "bonnet de bain": _bonnet, "vague": _vague, "goutte": _goutte, "médaille": _medaille, "chrono": _chrono,
    "cœur": _coeur, "dossard": _dossard, "montagne": _montagne, "drapeau d'arrivée": _drapeau, "bouteille d'eau": _bouteille,
    "banane": _banane, "haltère": _haltere, "pansement": _pansement, "thermomètre": _thermometre, "dodo": _zzz,
    "éclair": _eclair, "flamme": _flamme, "algues": _algue, "lune": _lune, "soleil": _soleil, "carte": _carte,
    "trophée": _trophee, "flocon": _flocon,
    # songs
    "fleur": _fleur, "diamant": _diamant, "rosace": _rosace, "cloche": _cloche, "sapin": _sapin, "feuille": _feuille,
    "champignon": _champignon, "piano": _piano, "boule disco": _disco, "étoile": _etoile, "planète": _planete,
    "étoile filante": _etoile_filante, "boule d'énergie": _aura, "œil": _oeil, "palmier": _palmier,
    "appareil photo": _appareil, "sablier": _sablier, "réveil": _reveil, "bouclier": _bouclier, "crâne": _crane,
    "cœur brisé": _coeur_brise, "note": _note, "point d'interrogation": _question, "météorite": _meteorite,
}
PLATS = {"chaussure": 1.4, "vélo": 1.2, "dossard": 1.15, "haltère": 1.25, "pansement": 1.2, "lunettes de natation": 1.3,
         "banane": 1.2, "trophée": 1.2, "piano": 1.15, "carte": 1.1, "vague": 1.1, "appareil photo": 1.1, "casque": 1.15,
         "algues": 1.1, "bonnet de bain": 1.15}  # flat or thin objects: drawn bigger

# object outline colour per background key (the karaoke uses the default; render.py recolours outlines per part)
CONTOUR = {"defaut": VERT}

# sung words (English, Spanish, French; lower case, no accents) -> object; only unambiguous words
_TABLE_CHANT = {
    "diamant": "diamond diamonds diamant diamants ice cristal",
    "étoile": "star stars estrella estrellas etoile etoiles",
    "lune": "moon moonshine luna noche noches night nuit",
    "soleil": "sun sol soleil",
    "palmier": "playa palms palmera",
    "cœur": "heart love corazon amor amour coeur besos besitos bisous",
    "œil": "eyes ojos ojitos yeux oeil sight",
    "appareil photo": "foto fotos photo photos",
    "flamme": "fire fuego feu flammes burn",
    "sablier": "tiempo ratito time",
    "boule disco": "party dancing dance bailar perrear",
    "fleur": "fleurs fleur flores flor",
    "crâne": "dead muerte mort",
    "sapin": "woods forest",
    "boule d'énergie": "alien saiyan saien",
    "bouclier": "bulletproof titanium",
    "planète": "universe world mundo",
    "éclair": "energy",
    "médaille": "medaille",
    "rosace": "notre-dame",
    "goutte": "pleurer larmes agua water lluvia pluie",
    "note": "chante chanter chantent canciones cancion melodic sing",
    "dodo": "dormir dors",
}
MOTS_CHANT = {m: objet for objet, mots in _TABLE_CHANT.items() for m in mots.split()}
MOTS_CLES = MOTS_CHANT


def normalise(mot):
    """Normalise a word: "L'EAU," -> "eau"; "?" -> "?"."""
    m = unicodedata.normalize("NFD", mot.lower().replace("œ", "oe"))
    m = "".join(ch for ch in m if unicodedata.category(ch) != "Mn")
    if m.strip() == "?":
        return "?"
    m = re.sub(r"^[a-z]{1,5}['’]", "", m)
    return re.sub(r"[^a-z0-9\-]", "", m)


# ---------------------------------------------------------------- drawing

_formes = {}
_pinceau = skia.Paint(AntiAlias=True)


def forme(nom):
    if nom not in _formes:
        _formes[nom] = OBJETS[nom]()
    return _formes[nom]


def dessine_objet(c, nom, x, y, taille, angle, contour, alpha=1.0):
    """Draw object `nom`, `taille` px wide, centred on (x, y), tilted by `angle` degrees, outlined in `contour`."""
    elements = forme(nom)
    c.save()
    c.translate(x, y)
    c.rotate(angle)
    c.scale(taille, taille)
    if alpha < 0.995:
        c.saveLayerAlpha(skia.Rect.MakeLTRB(-0.75, -0.75, 0.75, 0.75), int(255 * max(alpha, 0.0)))
    bord = 7.0 / max(taille, 40)  # outline of about 3.5 px whatever the size
    p = _pinceau
    p.setStyle(skia.Paint.kStroke_Style)
    p.setStrokeJoin(skia.Paint.kRound_Join)
    p.setStrokeCap(skia.Paint.kRound_Cap)
    p.setColor(contour)
    for e in elements:
        if e[0] == "texte":
            continue
        p.setStrokeWidth(bord if e[2] is None else e[2] + bord)
        c.drawPath(e[0], p)
    for e in elements:
        if e[0] == "texte":
            _, txt, tx, ty, tt, couleur = e
            f = _font(tt)
            largeur = f.measureText(txt)
            c.drawString(txt, tx - largeur / 2, ty, f, skia.Paint(AntiAlias=True, Color=couleur))
            continue
        chemin, couleur, epais = e
        if epais is None:
            p.setStyle(skia.Paint.kFill_Style)
        else:
            p.setStyle(skia.Paint.kStroke_Style)
            p.setStrokeWidth(epais)
        p.setColor(couleur)
        c.drawPath(chemin, p)
    if alpha < 0.995:
        c.restore()
    c.restore()


def _lisse(u):
    return u * u * (3 - 2 * u)


def _bezier(o, u):
    (x0, y0), (cx, cy), (x1, y1) = o["p0"], o["pc"], o["p1"]
    return ((1 - u) ** 2 * x0 + 2 * (1 - u) * u * cx + u * u * x1, (1 - u) ** 2 * y0 + 2 * (1 - u) * u * cy + u * u * y1)


TOMBE, PART = 0.5, 0.4  # duration of the landing drop and of the exit fade of keyword objects


def etat(o, t):
    """Keyword object: position, size, angle and opacity at time t. It drops from the top to its spot with a small
    bounce, stays put (very slight float), then fades out while shrinking a little."""
    x, y = o["x"], o["y"] + 3 * math.sin(2 * math.pi * t / o["per"] + o["phase"])
    ech, alpha = 1.0, 1.0
    u = (t - o["a"]) / TOMBE
    if u < 1:
        if u < 0.75:
            y -= (o["y"] + o["taille"]) * (1 - (u / 0.75) ** 2)
        else:
            y -= 22 * math.sin(math.pi * (u - 0.75) / 0.25)
    v = (t - (o["b"] - PART)) / PART
    if v > 0:
        v = min(v, 1.0)
        alpha = 1 - _lisse(v)
        ech = 1 - 0.12 * v
    return x, y, o["taille"] * ech, o["rot"], alpha


_queue = skia.Paint(AntiAlias=True)


def melange(a, b, u):
    return 0xFF000000 | sum(int(round(((a >> d) & 255) * (1 - u) + ((b >> d) & 255) * u)) << d for d in (16, 8, 0))


def dessine_passage(c, o, t):
    """Shooting star or meteorite: the head follows its path, the trail fades out behind it."""
    u = min(max((t - o["a"]) / (o["b"] - o["a"]), 0.0), 1.0)
    alpha = min(1.0, u / 0.08, (1 - u) / 0.15)
    if alpha <= 0.01:
        return
    meteore = o["nom"] == "météorite"
    n, longueur = 30, o["queue"]
    for k in range(n, 0, -1):
        uk = u - longueur * k / n
        if uk < 0:
            continue
        x, y = _bezier(o, uk)
        f = 1 - k / n
        if meteore:  # fire: red-orange at the tip, yellow near the rock
            _queue.setColor(melange(ROUGE, JAUNE, f))
            r = o["taille"] * (0.10 + 0.32 * f)
        else:
            _queue.setColor(melange(CREME, o["couleur"], f))
            r = o["taille"] * (0.08 + 0.24 * f)
        _queue.setAlphaf(alpha * (0.25 + 0.75 * f) * (0.3 + 0.7 * f))
        c.drawCircle(x, y, r, _queue)
    x, y = _bezier(o, u)
    dessine_objet(c, o["nom"], x, y, o["taille"], o["rot"] + o["spin"] * (t - o["a"]), o["contour"], alpha)


def dessine(c, objets, t, pouls=0.0):
    for o in objets:
        if o["mode"] == "passage":
            dessine_passage(c, o, t)
            continue
        x, y, taille, angle, alpha = etat(o, t)
        if taille > 2 and alpha > 0.01:
            dessine_objet(c, o["nom"], x, y, taille, angle, o["contour"], alpha)


# ---------------------------------------------------------------- appearance schedule

class Interdits:
    """Rectangles where no object may land, each valid over a time interval."""

    def __init__(self):
        self.cases = {}

    def ajoute(self, a, b, r):
        for k in range(int(a), int(b) + 1):
            self.cases.setdefault(k, []).append((a, b, r))

    def touche(self, t, x, y, rayon):
        for a, b, (l, h, r, bas) in self.cases.get(int(t), ()):
            if a <= t <= b and x + rayon > l and x - rayon < r and y + rayon > h and y - rayon < bas:
                return True
        return False


MAX_LIES = 3  # max keyword objects on screen at once


def planifie(scenes, ecrans, chant, portraits, boite_texte, boite_karaoke, bandeau_haut, rafales, drops, total, graine=2026):
    """Sung-keyword objects + shooting stars and meteorites. Returns (objects, triggers).
    scenes: [{"t": start, "fond": background key}]; chant: sung lines {"a", "b", "mots": [(word, time), ...]};
    boite_karaoke(line) -> lyrics plate rectangle; bandeau_haut(fond) -> top of the title/artist band;
    drops: drop times (one big shooting star or meteorite each). ecrans, portraits, boite_texte and rafales are
    unused, kept for call compatibility."""
    rng = np.random.RandomState(graine)
    interdit = Interdits()
    for l in chant:
        interdit.ajoute(l["a"] - 0.2, l["b"] + 0.2, boite_karaoke(l))
    t_scenes = [s["t"] for s in scenes]
    fins = [s["t"] for s in scenes[1:]] + [total]

    def scene_de(t):
        i = max(bisect.bisect_right(t_scenes, t) - 1, 0)
        return scenes[i], fins[i] - 0.45

    # --- keywords in time order: (time, object, word, who, sung line, word index)
    mots = []
    for l in chant:
        for i, m in enumerate(l["mots"]):
            nom = MOTS_CHANT.get(normalise(m[0]))
            if nom and l["a"] <= m[1] <= l["b"]:
                mots.append((m[1], nom, m[0], "chant", l, i))
    mots.sort(key=lambda x: x[0])

    lies = []  # keyword objects already scheduled

    def actifs(t):
        return [o for o in lies if o["a"] <= t < o["b"]]

    def vie_libre(o, depuis=None):
        """Until when the landed object touches neither text, nor the title band, nor another keyword object
        (at most o["b"]); None if it cannot land at all."""
        bas = bandeau_haut(o["fond"])
        r = o["taille"] * 0.5 + 8
        if not (r + 12 < o["x"] < L - r - 12 and r + 12 < o["y"] and o["y"] + r < bas):
            return None
        t = max(o["a"] + TOMBE * 0.75, depuis or 0.0)
        while t <= o["b"]:
            if interdit.touche(t, o["x"], o["y"], r):
                return t - 0.1
            for q in lies:
                if q is not o and q["a"] <= t < q["b"] and math.hypot(q["x"] - o["x"], q["y"] - o["y"]) < r + q["taille"] * 0.5 + 6:
                    return t - 0.1
            t += 0.2
        return o["b"]

    declenches = []
    for t, nom, mot, qui, source, i in mots:
        s, fin = scene_de(t + 0.05)
        duree = rng.uniform(4, 8)
        b = min(t + duree, fin)
        deja = next((o for o in actifs(t) if o["nom"] == nom), None)
        if deja:  # the word comes back: the object stays longer (while its spot stays free)
            ancien = deja["b"]
            deja["b"] = max(deja["b"], b)
            deja["b"] = max(ancien, vie_libre(deja, depuis=ancien) or ancien)
            declenches.append((t, nom, mot, qui, "prolongé"))
            continue
        if b - t < 2.0:
            continue
        en_place = sorted(actifs(t), key=lambda o: o["a"])
        if len(en_place) >= MAX_LIES:  # too many objects: the oldest leaves
            vieux = en_place[0]
            vieux["b"] = min(vieux["b"], max(t + PART, vieux["a"] + TOMBE + PART))
        taille0 = rng.uniform(140, 200) * PLATS.get(nom, 1.0)
        essais = []
        x0, y0, x1, y1 = boite_karaoke(source)
        for _ in range(120):  # above the lyrics band, on the left or the right
            gauche = rng.uniform() < 0.5
            x = rng.uniform(140, max(x0 + 60, 160)) if gauche else rng.uniform(min(x1 - 60, L - 160), L - 140)
            y = rng.uniform(y0 - 260, y0 + 40)
            essais.append((abs(y - (y0 - 110)) + rng.uniform(0, 80), x, y))
        pris, meilleur = None, None
        for taille in (taille0, taille0 * 0.8, taille0 * 0.65):
            for _, x, y in sorted(essais)[:90]:
                o = dict(nom=nom, mode="lie", a=t - 0.05, b=b, x=x, y=y, taille=taille, fond=s["fond"],
                         contour=CONTOUR.get(s["fond"], VERT), rot=rng.uniform(-7, 7), per=rng.uniform(3.2, 5.5),
                         phase=rng.uniform(0, 6.28), mot=mot, qui=qui)
                fin_libre = vie_libre(o)
                if fin_libre is None:
                    continue
                vie = fin_libre - o["a"]
                if vie >= min(4.0, b - o["a"]):  # spot free long enough
                    o["b"], pris = fin_libre, o
                    break
                if vie >= 1.8 and (meilleur is None or vie > meilleur[0]):
                    meilleur = (vie, o, fin_libre)
            if pris:
                break
        if not pris and meilleur:  # spot free for less time: it leaves before the next text arrives
            pris = meilleur[1]
            pris["b"] = meilleur[2]
        if pris:
            lies.append(pris)
            declenches.append((t, nom, mot, qui, "nouveau"))
        else:
            declenches.append((t, nom, mot, qui, "pas de place"))

    # --- shooting stars and meteorites: the only things that cross the screen (behind the text)
    passages = []

    def passage(t, grosse=False):
        s, fin = scene_de(t)
        if t < s["t"] + 0.6:
            return False
        meteore = rng.uniform() < 0.45
        if meteore:
            taille = rng.uniform(130, 160) if grosse else rng.uniform(80, 115)
            duree = rng.uniform(2.6, 3.4) if grosse else rng.uniform(1.5, 3.0)
        else:
            taille = rng.uniform(140, 170) if grosse else rng.uniform(70, 100)
            duree = rng.uniform(2.0, 2.8) if grosse else rng.uniform(0.8, 2.0)
        if t + duree > fin:
            return False
        m = taille + 40
        coin = rng.randint(4)
        p0 = (rng.uniform(-m, L * 0.45), -m) if coin < 2 else (-m, rng.uniform(-m, H * 0.35))
        p1 = (rng.uniform(L * 0.55, L + m), H + m) if coin % 2 == 0 else (L + m, rng.uniform(H * 0.55, H + m))
        if rng.uniform() < 0.5:  # right to left
            p0, p1 = (L - p0[0], p0[1]), (L - p1[0], p1[1])
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        lg = math.hypot(dx, dy)
        courbe = rng.uniform(-240, 240)
        o = dict(nom="météorite" if meteore else "étoile", mode="passage", a=t, b=t + duree, p0=p0, p1=p1,
                 pc=((p0[0] + p1[0]) / 2 - dy / lg * courbe, (p0[1] + p1[1]) / 2 + dx / lg * courbe), taille=taille,
                 fond=s["fond"], contour=CONTOUR.get(s["fond"], VERT), rot=rng.uniform(0, 360),
                 spin=rng.choice([-1, 1]) * (rng.uniform(30, 70) if meteore else rng.uniform(60, 140)),
                 queue=rng.uniform(0.16, 0.26) if not meteore else rng.uniform(0.2, 0.3),
                 couleur=rng.choice([JAUNE, JAUNE, ORANGE, ROSE]))
        passages.append(o)
        declenches.append((t, o["nom"] + (" (grosse, drop)" if grosse else ""), "", "ciel", "nouveau"))
        return True

    t = rng.uniform(6, 14)
    while t < total:
        if passage(t) and rng.uniform() < 0.25:
            passage(t + rng.uniform(0.8, 2.5))
        t += rng.uniform(15, 40)
    for d in drops:
        passage(d + 0.1, grosse=True)
    objets = sorted(lies + passages, key=lambda o: o["a"])
    declenches.sort(key=lambda x: x[0])
    return objets, declenches


class Programme:
    """Fast lookup of the objects visible at a given time."""

    def __init__(self, objets):
        self.par_seconde = {}
        for o in objets:
            for k in range(int(o["a"]), int(o["b"]) + 1):
                self.par_seconde.setdefault(k, []).append(o)

    def a(self, t):
        return [o for o in self.par_seconde.get(int(t), ()) if o["a"] <= t <= o["b"]]


def planche(fichier, cols=8, case=300):
    """Contact sheet of every object in the library, with its name."""
    noms = list(OBJETS)
    rangs = math.ceil(len(noms) / cols)
    s = skia.Surface(cols * case, rangs * case)
    f = _font(24)
    with s as c:
        c.drawColor(CREME)
        for k, nom in enumerate(noms):
            x, y = (k % cols) * case, (k // cols) * case
            c.drawRoundRect(skia.Rect.MakeXYWH(x + 8, y + 8, case - 16, case - 16), 24, 24, skia.Paint(AntiAlias=True, Color=0xFFF6E7B8))
            dessine_objet(c, nom, x + case / 2, y + case / 2 - 22, 190, 0, VERT)
            largeur = f.measureText(nom)
            c.drawString(nom, x + case / 2 - largeur / 2, y + case - 30, f, skia.Paint(AntiAlias=True, Color=VERT))
    s.makeImageSnapshot().save(str(fichier), skia.kPNG)

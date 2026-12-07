# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = ["rembg[cpu]>=2.0.50", "pillow", "pillow-heif", "scipy", "numpy"]
# ///
"""Friend's photo -> cut-out sticker with a thick white border and a soft shadow.
The photo's background is removed on this computer (rembg).

Usage: uv run --python 3.11 sticker.py PHOTO OUTPUT.png [--model isnet-general-use]
The first time, rembg downloads its model (~170 MB) into ~/.u2net.
"""
import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps
from scipy import ndimage

HAUT = 700      # height of the person in the sticker (px)
CONTOUR = 34    # white border thickness
OMBRE = (12, 16, 14)  # shadow x, y offset and blur
PERSONNE_MIN = 0.03   # less than 3 % of the photo cut out: no person
PAS_DE_PERSONNE = "No person found in this photo."  # written to stderr, exit code 1: studio.py matches this sentence


def sticker(photo: Path, sortie: Path, modele: str) -> Path:
    from rembg import new_session, remove
    try:
        import pillow_heif  # iPhone HEIC photos
        pillow_heif.register_heif_opener()
    except ImportError:
        pass
    src = ImageOps.exif_transpose(Image.open(photo)).convert("RGB")
    if max(src.size) > 1600:
        src.thumbnail((1600, 1600), Image.LANCZOS)
    print("[karaoke] cutting out the photo", flush=True)
    alpha = np.asarray(remove(src, session=new_session(modele), only_mask=True, post_process_mask=False),
                       dtype=np.float32) / 255
    zones, n = ndimage.label(alpha > 0.5)
    if n == 0 or float((alpha > 0.5).mean()) < PERSONNE_MIN:  # nothing (or almost) cut out: no person
        sys.exit(PAS_DE_PERSONNE)
    if n > 1:  # keep only the person (largest blob), holes filled
        tailles = ndimage.sum(alpha > 0.5, zones, range(1, n + 1))
        alpha = alpha * (zones == 1 + int(np.argmax(tailles)))
    alpha = np.maximum(alpha, ndimage.binary_fill_holes(alpha > 0.5) * 1.0)
    alpha = ndimage.gaussian_filter(alpha, 2.0)
    alpha = np.clip((alpha - 0.6) / 0.16, 0, 1)
    h, w = alpha.shape
    ys, xs = np.nonzero(alpha > 0.5)
    if ys.max() >= h - 3:  # person cut off at the bottom of the photo: round off the bust
        cx, bas = (xs.min() + xs.max()) / 2, h - 4
        rx, ry = (xs.max() - xs.min()) * 0.56, h * 0.5
        yy, xx = np.mgrid[0:h, 0:w]
        dist = ((xx - cx) / rx) ** 2 + ((yy - (bas - ry)) / ry) ** 2
        alpha = alpha * np.where(yy < bas - ry, 1.0, np.clip((1 - dist) * 60, 0, 1))
        ys, xs = np.nonzero(alpha > 0.5)
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    perso = Image.fromarray(np.dstack([np.asarray(src), (alpha * 255).astype(np.uint8)])[y0:y1, x0:x1], "RGBA")
    k = HAUT / perso.height
    perso = perso.resize((max(1, round(perso.width * k)), HAUT), Image.LANCZOS)
    marge = CONTOUR + 2 * OMBRE[2] + max(OMBRE[:2]) + 8
    W, Hh = perso.width + 2 * marge, perso.height + 2 * marge
    a = np.zeros((Hh, W), np.float32)
    a[marge:marge + perso.height, marge:marge + perso.width] = np.asarray(perso)[:, :, 3] / 255
    # white border: dilated mask, blurred then re-thresholded (rounded corners, gaps filled)
    large = ndimage.distance_transform_edt(a < 0.5) <= CONTOUR
    large = ndimage.gaussian_filter(large.astype(np.float32), 12)
    large = np.clip((ndimage.gaussian_filter((large > 0.5).astype(np.float32), 1.6) - 0.5) * 3 + 0.5, 0, 1)
    ombre = ndimage.gaussian_filter(np.roll(np.roll(large, OMBRE[1], axis=0), OMBRE[0], axis=1), OMBRE[2]) * 0.38
    out = Image.new("RGBA", (W, Hh), (0, 0, 0, 0))
    out = Image.alpha_composite(out, Image.fromarray(np.dstack([np.zeros((Hh, W, 3), np.uint8) + np.uint8([30, 20, 40]),
                                                                (ombre * 255).astype(np.uint8)]), "RGBA"))
    out = Image.alpha_composite(out, Image.fromarray(np.dstack([np.full((Hh, W, 3), 255, np.uint8),
                                                                (large * 255).astype(np.uint8)]), "RGBA"))
    calque = Image.new("RGBA", (W, Hh), (0, 0, 0, 0))
    calque.paste(perso, (marge, marge))
    out = Image.alpha_composite(out, calque)
    sortie.parent.mkdir(parents=True, exist_ok=True)
    out.save(sortie)
    print(f"[karaoke] sticker ready: {sortie}", flush=True)
    return sortie


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("photo", type=Path)
    p.add_argument("sortie", type=Path)
    p.add_argument("--model", "--modele", dest="modele", metavar="MODEL", default="isnet-general-use", help="rembg model (isnet-general-use, u2net_human_seg…)")
    a = p.parse_args()
    sticker(a.photo, a.sortie, a.modele)


if __name__ == "__main__":
    main()

"""Running order of the karaoke night (song order, transitions, title card) and audio mixing.

Python + numpy + soundfile only: studio.py uses it for "Listen to this transition", render.py for the video.
Every time in the plan is in seconds of the final video ("global time").

Audio transitions:
  mixe   mixed on the beat: the last N beats of song A blend into the first N of B,
         B's first beat lands on a beat of A (equal-power crossfade);
  echo   echo out: A stops on its last beat and repeats as an echo, B comes in 2 beats later;
  fondu  short fade: A fades over 2.5 s, B comes in over 0.6 s.
"Last beat" = A's last STRONG beat (niveaux()), not the fading tail of the track: otherwise the mix
falls into a silent gap. B comes in on its first strong beat. If B starts singing right away, B is delayed
(by a whole number of A's beats) so its picture is on screen and its countdown played before its first line.
Level: each song is brought to ~ -12 LUFS (BS.1770), then a limiter keeps the mix under -1 dBTP.
Guide vocal: each song's own level (projet.json "guide", 0.2 by default); no shared level at export any more.
Picture transitions: slanted wipe, opening circle, curtain, sliding bands, zoom fade.
"""
from __future__ import annotations

import json
import math
import random
from pathlib import Path

import numpy as np
import soundfile as sf

import bg_generator

SR = 44100
IMAGES = {"biais": ("Slanted wipe", 0.5), "cercle": ("Opening circle", 0.7), "rideau": ("Curtain", 0.6),
          "bandes": ("Sliding bands", 0.75), "zoom": ("Zoom fade", 0.65)}
SONS = {"mixe": "Mixed on the beat", "echo": "Echo out, next song on the drop", "fondu": "Short fade"}
TITRE_DUREE = 4.0  # title card at the start
GUIDE_DEFAUT = 0.2
CIBLE_LUFS = -12.0
PLAFOND = 10 ** (-2.0 / 20)  # true peak (between samples); headroom to stay under -1 dBTP after AAC
BLOC = 0.2  # level curve step (s)


def lire_soiree(racine: Path) -> dict:
    try:
        d = json.loads((racine / "soiree.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault("nom", "")
    d.setdefault("ordre", [])
    d.setdefault("transitions", {})
    d.setdefault("amis", [])
    d.setdefault("quand", "auto")
    d.setdefault("qui", {})
    d.setdefault("export", {})
    d["export"] = {"titre": True, "decompte": True, **d["export"]}
    d["export"].pop("guide", None)  # old shared setting: the guide vocal is now set per song
    return d


def transition_de(soiree: dict, a: str, b: str, rang: int) -> dict:
    """Transition between two songs: the one chosen in the site, otherwise a different picture each time."""
    choix = soiree.get("transitions", {}).get(f"{a}>{b}", {})
    images = list(IMAGES)
    return {"image": choix.get("image") if choix.get("image") in IMAGES else images[rang % len(images)],
            "son": choix.get("son") if choix.get("son") in SONS else "mixe",
            "temps": int(choix.get("temps")) if str(choix.get("temps", "")).isdigit() and int(choix["temps"]) in (4, 8, 16) else 8}


def chanteurs_de(soiree: dict, dossier: str) -> list[str]:
    """Who sings this song: the site's choice, otherwise a random friend (always the same one for the song)."""
    amis = [a["id"] for a in soiree.get("amis", []) if a.get("sticker")]
    if not amis:
        return []
    choix = [i for i in soiree.get("qui", {}).get(dossier, []) if i in amis or i == "tous"]
    if "tous" in choix:
        return amis
    if choix:
        return choix
    return [random.Random(dossier).choice(amis)]


def lire_projet(dossier: Path) -> dict:
    return json.loads((dossier / "projet.json").read_text(encoding="utf-8"))


def _temps_de(p: dict) -> list[float]:
    t = [x for x in p.get("temps", []) if 0 <= x <= p["duree"]]
    if len(t) < 2:
        periode = 60 / (p.get("tempo") or 100)
        t = list(np.arange(0, p["duree"], periode))
    return t


_cache_niveaux: dict = {}


def niveaux(dossier: Path) -> tuple[np.ndarray, float] | None:
    """Level curve of the instrumental (dB RMS per BLOC-second block) and the song's "strong" threshold
    (median - 12 dB, between -36 and -30 dBFS). None if the audio is missing."""
    f = dossier / "media" / "fond.wav"
    try:
        cle = (str(f), f.stat().st_mtime_ns)
    except OSError:
        return None
    if cle not in _cache_niveaux:
        x, sr = sf.read(str(f), dtype="float32", always_2d=True)
        x = x.mean(1)
        h = max(1, int(sr * BLOC))
        n = len(x) // h
        db = 10 * np.log10((x[:n * h].reshape(n, h) ** 2).mean(1) + 1e-12)
        seuil = max(-36.0, min(float(np.median(db)) - 12, -30.0))
        _cache_niveaux[cle] = (db, seuil)
    return _cache_niveaux[cle]


def _fort(niv, a: float, b: float) -> bool:
    """Is the music strong between a and b (mean energy above the threshold, no block 10 dB below it)?"""
    if niv is None:
        return True
    db, seuil = niv
    i, j = max(0, int(a / BLOC)), max(int(a / BLOC) + 1, int(math.ceil(b / BLOC)))
    morceau = db[i:j]
    return bool(len(morceau)) and 10 * math.log10(float(np.mean(10 ** (morceau / 10)))) >= seuil \
        and float(morceau.min()) >= seuil - 10


def dernier_temps_fort(p: dict, grille: list[float], niv) -> float:
    periode = 60 / (p.get("tempo") or 100)
    candidats = [x for x in grille if x <= p["duree"] - 0.05] or [p["duree"]]
    for x in reversed(candidats):
        if x < p["duree"] * 0.5:
            break
        if _fort(niv, x - periode, x):
            return x
    return candidats[-1]


def premier_temps_fort(p: dict, grille: list[float], niv) -> float:
    """The first beat where B's music is present (never after its first line, at most 4 s)."""
    l0 = p["lignes"][0]["debut"] if p.get("lignes") else p["duree"]
    periode = 60 / (p.get("tempo") or 100)
    for x in grille:
        if x > min(4.0, l0 - 0.1):
            break
        if _fort(niv, x, x + periode):
            return x
    return 0.0


def _caler(t: float, grille: list[float]) -> float:
    if not grille:
        return t
    return float(min(grille, key=lambda x: abs(x - t)))


def plan(racine: Path, soiree: dict, chansons: list[str] | None = None) -> dict:
    """The full running order of the video: where each song starts, its parts, lines and beats in
    global time, the transitions, the title card."""
    ordre = chansons or soiree.get("ordre") or []
    projets = []
    for d in ordre:
        try:
            projets.append((d, lire_projet(racine / d)))
        except (OSError, ValueError):
            continue
        bg_generator.accorder(projets[-1][1])  # backgrounds follow the current theme (theme/theme.json)
    if not projets:
        raise ValueError("no song in the karaoke")
    ex = soiree["export"]
    niv = {d: niveaux(racine / d) for d, _ in projets}
    premiere = projets[0][1]["lignes"][0]["debut"] if projets[0][1].get("lignes") else 5.0
    T = max(0.0, (6.0 if ex.get("titre") else 2.5) - premiere)
    sortie = []
    transitions = []
    entrees: dict[int, list] = {}  # entry envelope of each song (set by the previous transition)
    for k, (d, p) in enumerate(projets):
        grille = _temps_de(p)
        sortie.append({"dossier": d, "T": T, "p": p, "grille": grille, "enveloppe": [(T - 1, 1.0)], "echo": None})
        if k + 1 == len(projets):
            break
        tr = transition_de(soiree, d, projets[k + 1][0], k)
        d2, suivant = projets[k + 1]
        g2 = _temps_de(suivant)
        f2 = premier_temps_fort(suivant, g2, niv[d2])
        periode = 60 / (p.get("tempo") or 100)
        p2 = 60 / (suivant.get("tempo") or 100)
        dernier = dernier_temps_fort(p, grille, niv[d])
        cur = sortie[-1]
        # earliest the picture can change: after A's last line, not too long before A ends
        fin_a = max([T + l["fin"] + 0.4 for l in p.get("lignes", []) if l["debut"] < dernier] or [T])
        # lead needed between B's picture and its first line: wipe finished + 4-beat countdown
        avance = IMAGES[tr["image"]][1] / 2 + max(1.5, 4 * p2 + 0.3)
        l0 = suivant["lignes"][0]["debut"] if suivant.get("lignes") else None
        if tr["son"] == "mixe":
            ov = min(tr["temps"] * periode, max(2 * periode, p["duree"] * 0.4))
            o = _caler(dernier - ov, grille)
            G = T + o
            ov = dernier - o
            milieu = G + ov / 2
            au_plus_tot = max(fin_a, G)
            retard = _retard(l0, G - f2, milieu, au_plus_tot, avance, periode)
            milieu = max(au_plus_tot, min(milieu, G + retard - f2 + (l0 or 0) - avance)) if l0 is not None else milieu
            # if B sings right away it comes in fast (its 1st line must be heard); A fades out until B is there
            ovb = ov if l0 is None else min(ov, max(0.5, l0 - f2))
            fa = retard + ovb if retard or ovb < ov else ov
            cur["enveloppe"] += [(G + fa * i / 8, math.cos(math.pi / 2 * i / 8)) for i in range(9)]
            Gb = G + retard
            T2 = Gb - f2
            entree = [(T2 - 1, 0.0), (Gb, 0.0)] + [(Gb + ovb * i / 8, math.sin(math.pi / 2 * i / 8)) for i in range(1, 9)]
        elif tr["son"] == "echo":
            G = T + dernier
            milieu = G + periode
            au_plus_tot = max(fin_a, G)
            retard = _retard(l0, G + 2 * periode - f2, milieu, au_plus_tot, avance, periode)
            T2 = G + 2 * periode + retard - f2
            if l0 is not None:
                milieu = max(au_plus_tot, min(milieu, T2 + l0 - avance))
            cur["enveloppe"] += [(G - 0.01, 1.0), (G + 0.03, 0.0)]
            entre = T2 + f2 - G  # B comes in while the echo is still at ~ -12 dB: no gap
            retour = min(0.9, max(0.55, 0.25 ** (1 / max(1.0, entre / (periode / 2)))))
            cur["echo"] = {"source": (dernier - periode, dernier), "a": G, "delai": periode / 2, "retour": retour,
                           "duree": max(tr["temps"] * periode, entre + 2 * periode)}
            entree = [(T2 - 1, 0.0), (T2 + f2, 0.0), (T2 + f2 + 0.04, 1.0)]
        else:
            fin = T + min(p["duree"], dernier + periode / 2)
            milieu = fin - 0.3
            # if B sings right away: A starts fading earlier (the picture can change from then on),
            # rather than delaying B into A's silent tail
            plus_tot = 0.0
            if l0 is not None:
                plus_tot = min(max(0.0, (fin - 2.5) + avance - (fin - 0.6 + l0 - f2)), max(0.0, fin - 2.5 - fin_a))
            G = fin - 2.5 - plus_tot
            au_plus_tot = max(fin_a, G)
            retard = _retard(l0, fin - 0.6 - f2, milieu, au_plus_tot, avance, periode)
            T2 = fin - 0.6 + retard - f2
            if l0 is not None:
                milieu = max(au_plus_tot, min(milieu, T2 + l0 - avance))
            cur["enveloppe"] += [(G, 1.0), (fin + retard, 0.0)]
            entree = [(T2 + f2 - 1, 0.0), (T2 + f2, 0.0), (T2 + f2 + 0.6, 1.0)]
        # the picture changes on a beat (A's before B comes in, B's after), never too late for B's 1st line
        grille_image = [T + x for x in grille if T + x <= T2 + f2] + [T2 + x for x in g2 if x >= f2]
        cale = _caler(milieu, [x for x in grille_image if abs(x - milieu) < 0.6] or [milieu])
        milieu = cale if l0 is None or cale <= T2 + l0 - avance + 0.05 else milieu
        transitions.append({"t": milieu, "image": tr["image"], "duree": IMAGES[tr["image"]][1], "son": tr["son"],
                            "temps": tr["temps"], "avant": k, "apres": k + 1, "G": round(G, 3),
                            "entree_b": round(T2 + f2, 3), "retard": round(retard, 3)})
        T = T2
        entrees[k + 1] = entree
    total = sortie[-1]["T"] + sortie[-1]["p"]["duree"]
    sortie[-1]["enveloppe"] += [(total - 1.5, 1.0), (total, 0.0)]
    chansons_plan = []
    for k, s in enumerate(sortie):
        if k in entrees:
            s["enveloppe"] = entrees[k] + s["enveloppe"][1:]
        p, T = s["p"], s["T"]
        visible = (transitions[k - 1]["t"] if k else 0.0, transitions[k]["t"] if k < len(transitions) else total)
        parties = [{**pt, "debut": pt["debut"] + T, "fin": pt["fin"] + T} for pt in p.get("parties", [])]
        lignes = [{"id": l["id"], "debut": l["debut"] + T, "fin": l["fin"] + T,
                   "mots": [{"w": m["w"], "s": m["s"] + T, "e": m["e"] + T} for m in l["mots"]]}
                  for l in p.get("lignes", []) if l.get("mots")]
        chansons_plan.append({
            "dossier": s["dossier"], "titre": p.get("titre", s["dossier"]), "artiste": p.get("artiste", ""),
            "T": T, "duree": p["duree"], "tempo": p.get("tempo") or 100, "visible": visible,
            "temps": [T + x for x in s["grille"]], "parties": parties, "lignes": lignes,
            "look": p.get("look") or {}, "chanteurs": chanteurs_de(soiree, s["dossier"]),
            # this song's guide vocal level (Lyrics screen; the Mix slider sets them all at once)
            "guide": min(1.0, max(0.0, float(p["guide"] if p.get("guide") is not None else GUIDE_DEFAUT))),
            "enveloppe": s["enveloppe"], "echo": s["echo"],
        })
    duree_min = sum(c["duree"] for c in chansons_plan)
    nom = (soiree.get("nom") or "").strip()
    return {"total": round(total, 3), "chansons": chansons_plan, "transitions": transitions,
            "titre": {"actif": bool(ex.get("titre")), "fin": TITRE_DUREE,
                      "texte": (bg_generator.THEME or {}).get("title") or (f"{nom}'s karaoke" if nom else "Tonight's karaoke"),
                      "sous": f"{len(chansons_plan)} song{'s' if len(chansons_plan) > 1 else ''} · {max(1, round(duree_min / 60))} min"},
            "decompte": bool(ex.get("decompte", True)),
            "amis": [a for a in soiree.get("amis", []) if a.get("sticker")], "quand": soiree.get("quand", "auto")}


def _retard(l0, debut_b, milieu, au_plus_tot, avance, periode) -> float:
    """How much to delay B (a whole number of A's beats) so its first line comes at least "avance" seconds
    after the picture can change. debut_b = global time of B's start (without delay)."""
    if l0 is None:
        return 0.0
    image = max(au_plus_tot, min(milieu, debut_b + l0 - avance))  # same as the final midpoint in plan()
    manque = image + avance - (debut_b + l0)
    return math.ceil(manque / periode - 1e-6) * periode if manque > 0 else 0.0


# ---------------------------------------------------------------- audio
def _lire(f: Path) -> np.ndarray:
    x, sr = sf.read(str(f), dtype="float32", always_2d=True)
    if x.shape[1] == 1:
        x = np.repeat(x, 2, axis=1)
    if sr != SR:  # prepare.py writes 44.1 kHz; safety net for a hand-placed file
        n = int(len(x) * SR / sr)
        x = np.stack([np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x[:, c]) for c in range(2)], 1).astype("float32")
    return x[:, :2]


# BS.1770 K-weighting filter (48 kHz coefficients), applied in the frequency domain: same energy as real filtering
_K = ([1.53512485958697, -2.69169618940638, 1.19839281085285], [1.0, -1.69065929318241, 0.73248077421585],
      [1.0, -2.0, 1.0], [1.0, -1.99004745483398, 0.99007225036621])


def _k2(freqs: np.ndarray) -> np.ndarray:
    z = np.exp(-2j * np.pi * np.minimum(freqs, 23999) / 48000)
    h = np.ones_like(z)
    for b, a in ((_K[0], _K[1]), (_K[2], _K[3])):
        h *= (b[0] + b[1] * z + b[2] * z * z) / (a[0] + a[1] * z + a[2] * z * z)
    return np.abs(h) ** 2


def lufs(x: np.ndarray, sr: int = SR) -> float:
    """Integrated loudness (LUFS, BS.1770-4: 400 ms blocks, -70 LUFS and -10 LU gates)."""
    q = int(sr * 0.1)
    n = len(x) // q
    if n < 4:
        return -70.0
    energie = np.zeros(n)
    h = np.sqrt(_k2(np.fft.rfftfreq(n * q, 1 / sr)))  # |H|: zero-phase filtered signal, same energy
    for c in range(x.shape[1]):
        y = np.fft.irfft(np.fft.rfft(x[:n * q, c]) * h, n * q)
        energie += (y.reshape(n, q) ** 2).mean(1)
        del y
    blocs = np.convolve(energie, np.ones(4) / 4, "valid")
    sonie = -0.691 + 10 * np.log10(blocs + 1e-12)
    garde = blocs[sonie > -70]
    if not len(garde):
        return -70.0
    relatif = -0.691 + 10 * np.log10(garde.mean()) - 10
    garde = garde[-0.691 + 10 * np.log10(garde) > relatif]
    return float(-0.691 + 10 * np.log10(garde.mean()))


_cache_gains: dict = {}


def _gain(f: Path, guide: float, x: np.ndarray) -> float:
    """Gain that brings the song (instrumental + guide vocal) to CIBLE_LUFS, between -12 and +12 dB."""
    cle = (str(f), f.stat().st_mtime_ns, round(guide, 3))
    if cle not in _cache_gains:
        _cache_gains[cle] = 10 ** (min(12.0, max(-12.0, CIBLE_LUFS - lufs(x))) / 20)
    return _cache_gains[cle]


_PHASES = None


def crete_vraie(mix: np.ndarray) -> np.ndarray:
    """Peak of each sample including inter-sample peaks (×4 oversampling, 32-point windowed sinc),
    like the BS.1770 "true peak"."""
    global _PHASES
    if _PHASES is None:
        k = np.arange(-16, 16)
        _PHASES = [(np.sinc(k + f) * np.hanning(34)[1:-1]).astype("float32") for f in (0.25, 0.5, 0.75)]
    crete = np.abs(mix).max(1)
    for c in range(mix.shape[1]):
        for h in _PHASES:
            np.maximum(crete, np.abs(np.convolve(mix[:, c], h / h.sum(), "same")), out=crete)
    return crete


def limiteur(mix: np.ndarray, plafond: float = PLAFOND, bloc: int = 256) -> np.ndarray:
    """Look-ahead limiter: gain drops one block before a peak and recovers one block after (interpolated,
    never above the needed gain), so no (true) peak exceeds the ceiling; everything else is untouched."""
    n = len(mix)
    if not n:
        return mix
    nb = -(-n // bloc)
    crete = np.zeros(nb * bloc, dtype="float32")
    crete[:n] = crete_vraie(mix)
    besoin = np.minimum(1.0, plafond / np.maximum(crete.reshape(nb, bloc).max(1), 1e-9))
    if besoin.min() >= 1.0:
        return mix
    tenu = np.minimum(besoin, np.minimum(np.r_[besoin[1:], 1.0], np.r_[1.0, besoin[:-1]]))
    centres = (np.arange(nb) + 0.5) * bloc
    g = np.interp(np.arange(n), centres, tenu).astype("float32")
    mix = mix * g[:, None]
    return np.clip(mix, -plafond, plafond)


def mixer(racine: Path, pl: dict, sortie: Path, debut: float = 0.0, fin: float | None = None,
          guide: float | None = None) -> Path:
    """The instrumentals (+ guide vocal) placed at the right time, with their fades and echoes; each song at
    ~ -12 LUFS, limiter under -1 dBTP."""
    fin = pl["total"] if fin is None else min(fin, pl["total"])
    force = guide  # None: each song's own level; a number: the same everywhere (0 for "Listen to this transition")
    n = int(round((fin - debut) * SR))
    mix = np.zeros((max(n, 1), 2), dtype="float32")
    for ch in pl["chansons"]:
        a, b = ch["T"], ch["T"] + ch["duree"]
        if b < debut or a > fin:
            continue
        media = racine / ch["dossier"] / "media"
        x = _lire(media / "fond.wav")
        guide = ch.get("guide", GUIDE_DEFAUT) if force is None else force
        if guide > 0 and (media / "voix.wav").exists():
            v = _lire(media / "voix.wav")
            m = min(len(x), len(v))
            x = x[:m] + v[:m] * guide
        x *= _gain(media / "fond.wav", guide, x)
        # part of the song that falls within [debut, fin]
        i0 = max(0, int(round((debut - a) * SR)))
        j0 = max(0, int(round((a - debut) * SR)))
        long_ = min(len(x) - i0, n - j0)
        if long_ <= 0:
            continue
        env_t, env_g = zip(*sorted(ch["enveloppe"]))
        tg = debut + (j0 + np.arange(long_)) / SR
        g = np.interp(tg, env_t, env_g).astype("float32")
        mix[j0:j0 + long_] += x[i0:i0 + long_] * g[:, None]
        e = ch["echo"]
        if e:  # echo out: the last beat repeated, quieter each time
            s0, s1 = int(e["source"][0] * SR), int(e["source"][1] * SR)
            src = x[s0:s1].copy()
            if len(src):
                k = min(len(src) // 4, int(0.02 * SR))
                if k:
                    src[:k] *= np.linspace(0, 1, k)[:, None]
                    src[-k:] *= np.linspace(1, 0, k)[:, None]
                nb = max(1, int(e["duree"] / e["delai"]))
                for r in range(1, nb + 1):
                    gain = e["retour"] ** r
                    pos = e["a"] + (r - 1) * e["delai"] - (s1 - s0) / SR + e["delai"]
                    p0 = int(round((pos - debut) * SR))
                    q0, q1 = max(0, p0), min(n, p0 + len(src))
                    if q1 > q0:
                        mix[q0:q1] += src[q0 - p0:q1 - p0] * gain
    mix = limiteur(mix)
    sortie.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(sortie), mix, SR)
    return sortie

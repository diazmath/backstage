# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = [
#   "soundfile",
#   "numpy",
#   "pillow>=10.1",
#   "speechbrain>=1.0",
#   "torch<2.9",  # same limits as prepare.py
#   "torchaudio<2.9",
#   "mlx-whisper; sys_platform == 'darwin' and platform_machine == 'arm64'",
#   "faster-whisper; sys_platform != 'darwin' or platform_machine != 'arm64'",
# ]
# ///
"""Check who says what in a prepared project, then apply the corrected split. 100% local.

  evidence: per phrase, the time, text, current character and voice similarity; the suspicious passages
            transcribed again in short windows; contact sheets of frames taken during each phrase.
            Writes evidence.txt, sheet-*.jpg and plan-draft.json in PROJECT/review. Leaves projet.json alone.
  apply:    rebuilds the lines of projet.json from a reviewed plan (backup first, takes kept).

Usage (macOS, Windows, Linux):
  uv run --python 3.11 review.py evidence PROJECT [--anchor "Name=12.3,45.6"]... [--model large]
  uv run --python 3.11 review.py apply PROJECT PLAN.json [--dry-run]

Plan (plan-draft.json is a valid one, to correct):
  {"characters": [{"id": "p1", "name": "Man on the train"},
                  {"id": "song", "name": "Song (do not dub)", "dub": false}],
   "lines": [{"start": 6.53, "end": 9.65, "speaker": "p1", "text": "Corrected text."},
             {"start": 12.0, "end": 14.5, "speaker": "p1", "text": "Missed sentence.", "align": true},
             {"start": 15.0, "end": 16.2, "speaker": "p1", "new_sound": "(laughs)"}],
   "drop": [[20.1, 21.0]], "silence": [[30.0, 30.4]]}

Every voice must have a line: apply lists each "uncovered voice" left ("silence" = checked, nobody speaks there).
"""
from __future__ import annotations

import argparse
import difflib
import io
import json
import re
import subprocess
import sys
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import soundfile as sf

import prepare

VOIX_FIABLE = 1.0        # seconds: below, a voice print says little
SON_LONG = 1.5           # seconds: a longer "sound" may hide dialogue
LETTRES_S = 32           # letters per second: nobody speaks faster, the text is not where it is spoken
SANS_MOTS = 0.8          # seconds of voice with no line at all
FENETRE, PAS = 10.0, 5.0  # second transcription: 10 s windows every 5 s, so each passage is heard twice
IMAGES = (0.1, 0.37, 0.63, 0.9)  # moments of the phrase shown on the contact sheets
GRIS = "#9aa0a6"         # colour of a character nobody dubs
# voice with no line, checked on the final lines (finer than SANS_MOTS)
COUVERT_PAS = 0.05       # seconds
COUVERT_PLANCHER_DB, COUVERT_ECART_DB = -45.0, 26.0  # absolute floor, and gap below the loud voice (p95)
COUVERT_MARGE = 0.15     # seconds around each line


def lire_projet(projet: Path) -> tuple[Path, str, dict]:
    fichier = projet / "projet.json"
    if not fichier.exists():
        sys.exit(f"no projet.json in {projet}: run prepare.py first")
    texte = fichier.read_text(encoding="utf-8")
    return fichier, texte, json.loads(texte)


# ---------------------------------------------------------------- evidence
def phrases(data: dict) -> list[dict]:
    """The project's words cut again into short phrases (pauses, sentence ends): one voice each.
    Each sound is a phrase of its own, even when it was joined to words in one line."""
    res = []
    for r in data["repliques"]:
        suites: list[list[dict]] = []
        for m in r["words"]:
            if suites and not suites[-1][-1].get("bruit") and not m.get("bruit"):
                suites[-1].append(m)
            else:
                suites.append([m])
        for s in suites:
            son = bool(s[0].get("bruit"))
            morceaux = [prepare.ligne([dict(m) for m in s])] if son else prepare.decouper_morceaux([{"words": s}])
            res += [{**m, "perso": r["perso"], "son": son} for m in morceaux]
    return sorted(res, key=lambda p: p["start"])


def voix_sans_ligne(x16: np.ndarray, lignes: list[dict]) -> list[dict]:
    """Passages where the voice track is loud and no line is placed (same level as prepare.candidats_sons)."""
    db = prepare.trames_voix(x16)
    fort = db > max(prepare.SONS_PLANCHER_DB, float(np.percentile(db, 95)) - prepare.SONS_ECART_DB)
    for l in lignes:
        fort[max(0, int(l["start"] / 0.02) - prepare.SONS_MARGE): int(l["end"] / 0.02) + prepare.SONS_MARGE] = False
    zones: list[list[int]] = []
    for i in np.flatnonzero(fort):
        if zones and i - zones[-1][1] <= prepare.SONS_SOUFFLE:
            zones[-1][1] = int(i)
        else:
            zones.append([int(i), int(i)])
    return [{"start": round(a * 0.02, 2), "end": round((b + 1) * 0.02, 2), "text": "[voice, no line]",
             "words": [], "perso": None, "son": True, "vide": True}
            for a, b in zones if (b + 1 - a) * 0.02 >= SANS_MOTS]


def soupcons(p: dict) -> list[str]:
    """Why this phrase deserves a second transcription."""
    if p.get("vide"):
        return ["voice, no line"]
    if p["son"]:
        return ["long sound"] if p["end"] - p["start"] > SON_LONG else []
    # prepare.decouper_morceaux caps a stretched word at this duration: a word that reaches it was stretched
    etires = [m["w"].strip() for m in p["words"] if m["e"] - m["s"] >= 0.3 + 0.12 * len(m["w"].strip()) - 0.02]
    raisons = [f"stretched: {', '.join(etires)}"] if etires else []
    if len(re.sub(r"\W", "", p["text"])) > LETTRES_S * (p["end"] - p["start"]):
        raisons.append("too fast")
    return raisons


def reecouter(x16: np.ndarray, lignes: list[dict], langue: str | None, modele: str) -> list[str]:
    """Transcribes the suspicious passages again. Short windows recover sentences missed on the whole track."""
    louches = [p for p in lignes if p["soupcons"]]
    duree = len(x16) / 16000
    departs = [t for t in np.arange(0, max(duree - PAS, PAS), PAS)
               if any(prepare.chevauchement(t, t + FENETRE, p["start"], p["end"]) > 0.3 for p in louches)]
    if not departs:
        return ["No suspicious passage."]
    prepare.log(f"transcribing {len(departs)} short window(s) again ({modele})")
    if prepare.APPLE_SILICON:
        import mlx_whisper
        repo = {"turbo": "mlx-community/whisper-large-v3-turbo",
                "large": "mlx-community/whisper-large-v3-mlx"}.get(modele, modele)

        def lire(clip):
            return [(s["start"], s["end"], s["text"], s["avg_logprob"], s["compression_ratio"])
                    for s in mlx_whisper.transcribe(clip, path_or_hf_repo=repo, language=langue,
                                                    condition_on_previous_text=False)["segments"]]
    else:
        from faster_whisper import WhisperModel
        dev = "cuda" if prepare.device() == "cuda" else "cpu"
        model = WhisperModel({"turbo": "large-v3-turbo", "large": "large-v3"}.get(modele, modele), device=dev,
                             compute_type="float16" if dev == "cuda" else "int8")

        def lire(clip):
            return [(s.start, s.end, s.text, s.avg_logprob, s.compression_ratio)
                    for s in model.transcribe(clip, language=langue, condition_on_previous_text=False)[0]]
    res = []
    for t in departs:
        fin = min(t + FENETRE, duree)
        res.append(f"\n{t:.1f}-{fin:.1f}")
        res += [f"  now    {p['start']:7.2f}-{p['end']:7.2f}  {p['text']}" for p in lignes
                if prepare.chevauchement(t, fin, p["start"], p["end"]) > 0]
        precedent = ""
        for a, b, texte, confiance, repetition in lire(x16[int(t * 16000): int(fin * 16000)]):
            if prepare.HALLUCINATIONS.search(texte) or texte == precedent:
                continue  # invented subtitle credits; a loop is shown once
            precedent = texte
            doute = " (repetition loop?)" if repetition > 2.4 else " (unsure)" if confiance < -0.8 else ""
            res.append(f"  heard  {t + a:7.2f}-{t + min(b, FENETRE):7.2f}  {texte.strip()[:200]}{doute}")
    return res


def ressemblances(x16: np.ndarray, lignes: list[dict], ancres: dict[str, list[int]]) -> np.ndarray:
    """Mean voice similarity (-1..1) of each phrase to the phrases of each anchor, itself left out."""
    prepare.log("voice prints with SpeechBrain ECAPA")
    e = prepare.empreintes(prepare.charger_ecapa(), x16, lignes)
    m = e @ e.T
    np.fill_diagonal(m, np.nan)
    res = np.full((len(lignes), len(ancres)), np.nan)
    for k, siennes in enumerate(ancres.values()):
        for i in range(len(lignes)):
            v = [m[i, j] for j in siennes if j != i]
            res[i, k] = np.mean(v) if v else np.nan
    return res


def planches(video: Path, lignes: list[dict], sortie: Path) -> int:
    """Contact sheets: one row per phrase, its number and text above frames in time order."""
    from PIL import Image, ImageDraw, ImageFont

    def image(t: float):
        brut = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{t:.3f}", "-i", str(video),
                               "-frames:v", "1", "-vf", "scale=360:360:force_original_aspect_ratio=decrease",
                               "-f", "image2pipe", "-c:v", "png", "-"], capture_output=True).stdout
        return Image.open(io.BytesIO(brut)).convert("RGB") if brut else None  # nothing after the last frame

    prepare.log("frames during each phrase")
    with ThreadPoolExecutor(4) as ex:
        images = list(ex.map(image, [p["start"] + (p["end"] - p["start"]) * q for p in lignes for q in IMAGES]))
    larg, haut = next((im.size for im in images if im), (360, 200))
    titre, n = 24, len(IMAGES)
    rangs = max(1, 1500 // (haut + titre))
    try:  # the site's font has the accents that Pillow's own font lacks
        police = ImageFont.truetype(
            str(Path(__file__).parent.parent / "assets" / "studio" / "fonts" / "Inter-latin.woff2"), 16)
    except OSError:
        police = ImageFont.load_default(16)
    for k in range(0, len(lignes), rangs):
        lot = lignes[k: k + rangs]
        planche = Image.new("RGB", (n * (larg + 4), len(lot) * (haut + titre)), "white")
        dessin = ImageDraw.Draw(planche)
        for i, p in enumerate(lot):
            y = i * (haut + titre)
            dessin.text((4, y + 2), f"#{p['n']}  {p['start']:.2f}-{p['end']:.2f}  {p['text']}", "black", police)
            for j in range(n):
                if im := images[(k + i) * n + j]:
                    planche.paste(im, (j * (larg + 4), y + titre))
        planche.save(sortie / f"sheet-{k // rangs + 1:02d}.jpg", quality=85)
    return -(-len(lignes) // rangs)


def preuves(projet: Path, sortie: Path, demandes: list[str], langue: str | None, modele: str) -> None:
    import torch
    import torchaudio

    _, _, data = lire_projet(projet)
    x, sr = sf.read(str(projet / "media" / "voix.wav"), dtype="float32", always_2d=True)
    x16 = torchaudio.functional.resample(torch.from_numpy(x.mean(1)), sr, 16000).numpy()
    lignes = phrases(data)
    lignes = sorted(lignes + voix_sans_ligne(x16, lignes), key=lambda p: p["start"])
    for n, p in enumerate(lignes, 1):
        p["n"], p["soupcons"] = n, soupcons(p)
    noms = {p["id"]: p["nom"] for p in data["personnages"]}

    parlees = [i for i, p in enumerate(lignes) if not p["son"]]
    ancres: dict[str, list[int]] = {}
    for d in demandes:
        nom, _, temps = d.rpartition("=")
        try:
            instants = [prepare.temps(t.strip()) for t in temps.split(",")]
        except ValueError:
            instants = []
        if not nom or not instants or None in instants:
            sys.exit(f'--anchor "{d}": write it "Name=12.3,45.6" (moments when this person speaks)')
        for t in instants:
            i = next((i for i in parlees if lignes[i]["start"] - 0.1 <= t <= lignes[i]["end"] + 0.1), None)
            if i is None:
                sys.exit(f'--anchor "{d}": no phrase at {t} s')
            ancres.setdefault(nom, []).append(i)
    if not demandes:  # by default, compare with the current characters
        for pid in noms:
            siennes = [i for i in parlees if lignes[i]["perso"] == pid]
            if siennes:
                ancres[pid] = [i for i in siennes if lignes[i]["end"] - lignes[i]["start"] >= 0.8] or siennes

    scores = ressemblances(x16, lignes, ancres) if lignes else np.empty((0, 0))
    if langue is None:
        try:
            langue = next((s.get("langue") for s in json.loads(
                (projet / "transcription.json").read_text(encoding="utf-8")) if s.get("langue")), None)
        except (OSError, ValueError):
            pass

    txt = [f"{data.get('titre', '')}: {len(lignes)} phrases",
           "Characters: " + ", ".join(f"{i} = {n}" for i, n in noms.items()), "",
           f"Voice similarity to each column (* = closest, ~ = phrase under {VOIX_FIABLE:g} s, unreliable print)",
           "   #    start     end  now   " + " ".join(f"{k[:10]:>10}" for k in ancres) + "  text"]
    for p, v in zip(lignes, scores):
        haut = np.nanmax(v) if np.isfinite(v).any() else None
        cases = " ".join(f"{'--' if np.isnan(s) else f'{s:.2f}' + ('*' if s == haut else ' '):>10}" for s in v)
        court = "~" if p["end"] - p["start"] < VOIX_FIABLE else " "
        alerte = f"   <!> {'; '.join(p['soupcons'])}" if p["soupcons"] else ""
        txt.append(f"{p['n']:4d} {p['start']:8.2f}{p['end']:8.2f}{court} {p['perso'] or '-':5} {cases}  {p['text']}{alerte}")
    txt += ["", "Suspicious passages (<!>) transcribed again in short overlapping windows. Evidence, not truth:",
            "it can loop or invent words. Trust what two windows agree on."]
    txt += reecouter(x16, lignes, langue, modele)

    sortie.mkdir(parents=True, exist_ok=True)
    for vieille in sortie.glob("sheet-*.jpg"):
        vieille.unlink()
    nb = planches(projet / "media" / "video.mp4", lignes, sortie)
    (sortie / "evidence.txt").write_text("\n".join(txt) + "\n", encoding="utf-8")
    entrees = [{"start": p["start"], "end": p["end"], "speaker": p["perso"], "text": p["text"],
                **({"sounds": "only"} if p["son"] else {})} for p in lignes if not p.get("vide")]
    brouillon = ('{"characters": [\n  '
                 + ",\n  ".join(json.dumps({"id": i, "name": n}, ensure_ascii=False) for i, n in noms.items())
                 + '\n ],\n "lines": [\n  '
                 + ",\n  ".join(json.dumps(e, ensure_ascii=False) for e in entrees) + '\n ],\n "drop": []}\n')
    (sortie / "plan-draft.json").write_text(brouillon, encoding="utf-8")
    print("\n".join(txt))
    prepare.log(f"{sortie}: evidence.txt, plan-draft.json, {nb} contact sheet(s)")


# ---------------------------------------------------------------- apply
def en_mots(texte: str) -> list[str]:
    """Words of a text; punctuation on its own ("?", "-") stays with its neighbour."""
    res: list[str] = []
    avant = ""
    for t in texte.split():
        if re.search(r"\w", t):
            res.append(avant + t)
            avant = ""
        elif res:
            res[-1] += " " + t
        else:
            avant += t + " "
    return res


def corriger(mots: list[dict], texte: str) -> list[dict]:
    """Puts the corrected text on the timed words. An unchanged word keeps its time; the words that replace
    others share the time of those they replace."""
    nouveaux = en_mots(texte)
    if not nouveaux or all(m.get("bruit") for m in mots):  # a sound is one block, never timed words
        return [{**mots[0], "w": " " + texte.strip(), "e": max(m["e"] for m in mots)}]

    def cle(w: str) -> str:
        w = unicodedata.normalize("NFKD", w.lower())
        return re.sub(r"[\W_]", "", "".join(c for c in w if not unicodedata.combining(c)))

    # groups (old words, new words): one to one when the counts match
    groupes: list[tuple[list[dict], list[str]]] = []
    avant: list[str] = []
    for op, a, b, c, d in difflib.SequenceMatcher(None, [cle(m["w"]) for m in mots], [cle(w) for w in nouveaux],
                                                  autojunk=False).get_opcodes():
        if op == "insert":  # an added word has no time of its own: it shares its neighbour's
            (groupes[-1][1] if groupes else avant).extend(nouveaux[c:d])
        elif b - a == d - c:
            groupes += [([m], [w]) for m, w in zip(mots[a:b], nouveaux[c:d])]
        elif d > c:
            groupes.append((mots[a:b], nouveaux[c:d]))
        if groupes and avant:
            groupes[0][1][:0] = avant
            avant = []
    res = []
    for vieux, neufs in groupes:
        if len(vieux) == len(neufs) == 1:
            res.append({**vieux[0], "w": " " + neufs[0]})
            continue
        t, duree = vieux[0]["s"], max(m["e"] for m in vieux) - vieux[0]["s"]
        for w in neufs:
            e = t + duree * len(w) / sum(map(len, neufs))
            res.append({"w": " " + w, "s": round(t, 3), "e": round(e, 3)})
            t = e
    return res


def caler(voix: Path, nouvelles: list[dict]) -> None:
    """Times the text of the "align" lines on the voice, inside their window (prepare.py's aligner)."""
    segs = []
    for n in nouvelles:
        mots = en_mots(n["text"])
        pas = (n["end"] - n["start"]) / len(mots)
        segs.append({"n": n, "words": [{"w": " " + w, "s": n["start"] + i * pas, "e": n["start"] + (i + 1) * pas}
                                       for i, w in enumerate(mots)]})
    for s in prepare.aligner(voix, segs, [[n["start"], n["end"]] for n in nouvelles]):
        if not any(m.get("a") for m in s["words"]):
            sys.exit(f"cannot align \"{s['n']['text']}\" in {s['n']['start']}-{s['n']['end']}: widen the window")
        # same duration cap per word as prepare.py
        s["n"]["words"] = [m for l in prepare.decouper_morceaux([s]) for m in l["words"]]
        mots = s["n"]["words"]
        prepare.log(f"aligned {mots[0]['s']:.2f}-{mots[-1]['e']:.2f}, score {s['score']:.2f}: {s['n']['text']}")


def voix_a_decouvert(projet: Path, repliques: list[dict], silences: list[list[float]]) -> list[tuple[float, float, float]]:
    """Every moment of the voice track that is loud with no line in front of it: (start, end, dB)."""
    x, sr = sf.read(str(projet / "media" / "voix.wav"), dtype="float32", always_2d=True)
    pas = int(COUVERT_PAS * sr)
    t = x.mean(1)[: len(x) // pas * pas].reshape(-1, pas)
    db = 20 * np.log10(np.sqrt((t ** 2).mean(1)) + 1e-6)
    seuil = max(COUVERT_PLANCHER_DB, float(np.percentile(db, 95)) - COUVERT_ECART_DB) if len(db) else 0.0
    couvert = [(r["start"] - COUVERT_MARGE, r["end"] + COUVERT_MARGE) for r in repliques] + [tuple(s) for s in silences]
    trous: list[list[float]] = []
    for i in np.flatnonzero(db > seuil):
        a = i * COUVERT_PAS
        if any(d <= a <= f for d, f in couvert):
            continue
        if trous and a - trous[-1][1] < 0.35:
            trous[-1][1:] = [a + COUVERT_PAS, max(trous[-1][2], float(db[i]))]
        else:
            trous.append([a, a + COUVERT_PAS, float(db[i])])
    return [(a, b, v) for a, b, v in trous if b - a >= 0.195]


def appliquer(projet: Path, plan: dict, a_blanc: bool) -> None:
    fichier, texte, data = lire_projet(projet)
    erreurs: list[str] = []
    persos = {p["id"]: p for p in plan.get("characters", [])}
    entrees = sorted(plan.get("lines", []), key=lambda l: l["start"])
    if not entrees:
        sys.exit("the plan has no lines")

    # ---- which words of the project each line takes
    mots = [{"m": m, "pris": None, "manuel": bool(r.get("manuel")),
             # words, and sounds a person added or edited: they never disappear silently
             "protege": not m.get("bruit") or (all(x.get("bruit") for x in r["words"])
                                               and not prepare.est_son_auto(r))}
            for r in data["repliques"] for m in r["words"]]
    mots.sort(key=lambda q: q["m"]["s"])

    def dans(q: dict, a: float, b: float) -> bool:
        return a - 0.005 <= (q["m"]["s"] + q["m"]["e"]) / 2 <= b + 0.005

    lignes = []
    for l in entrees:
        ou = f"{l['start']}-{l['end']}"
        if l.get("speaker") not in persos:
            erreurs.append(f"{ou}: speaker {l.get('speaker')!r} is not in \"characters\"")
        if l["end"] <= l["start"]:
            erreurs.append(f"{ou}: the end is before the start")
        nouveau = str(l.get("new_sound") or "").strip()  # a sound the automatic pass missed
        veut_sons = l.get("align") or nouveau or l.get("sounds") in (True, "only")
        veut_mots = l.get("align") or not (nouveau or l.get("sounds") == "only")
        siens = [q for q in mots if dans(q, l["start"], l["end"]) and (veut_sons if q["m"].get("bruit") else veut_mots)]
        if any(q["pris"] is not None for q in siens):
            erreurs.append(f"{ou}: shares words with another line")
        for q in siens:
            q["pris"] = l
        n = {**l, "words": [dict(q["m"]) for q in siens]}
        if nouveau:  # it fills the given window
            n["words"] = [{"w": " " + nouveau, "s": l["start"], "e": l["end"], "a": 1, "p": 1, "seg": -1, "bruit": True}]
            n["align"] = False
        elif l.get("align"):
            if not en_mots(l.get("text", "")):
                erreurs.append(f"{ou}: an \"align\" line needs a text")
        elif not siens:
            erreurs.append(f"{ou}: nothing there (\"sounds\": \"only\" for a sound, \"align\": true for a missed sentence)")
        elif "text" in l and not l["text"].strip():
            erreurs.append(f"{ou}: empty text (use \"drop\" to remove it)")
        elif "text" in l:
            n["words"] = corriger(n["words"], l["text"])
        lignes.append(n)
    alignees = [n for n in lignes if n.get("align")]
    erreurs += [f"{b['start']}-{b['end']}: overlaps another \"align\" window"
                for a, b in zip(alignees, alignees[1:]) if b["start"] < a["end"]]
    enleves = [q for q in mots if q["pris"] is None]
    erreurs += [f"{q['m']['s']:.2f}: \"{q['m']['w'].strip()}\" is in no line (cover it, or add its time range to \"drop\")"
                for q in enleves if q["protege"] and not any(dans(q, a, b) for a, b in plan.get("drop", []))]
    if erreurs:
        sys.exit("plan refused, nothing changed:\n  " + "\n  ".join(erreurs))
    if alignees:
        caler(projet / "media" / "voix.wav", alignees)

    # ---- lines: a line keeps the id of the old line it covers best
    libres = {r["id"]: r for r in data["repliques"]}
    repliques = []
    for n in lignes:
        m = n["words"]
        r = {"id": None, "perso": n["speaker"], "start": m[0]["s"], "end": max(x["e"] for x in m),
             "text": " ".join(x["w"].strip() for x in m), "words": m}
        if all(x.get("bruit") for x in m):
            r["manuel"] = True  # reviewed: --sounds-only must not replace it
        repliques.append(r)
    paires = sorted(((prepare.chevauchement(r["start"], r["end"], o["start"], o["end"]), -i, o["id"])
                     for i, r in enumerate(repliques) for o in data["repliques"]), reverse=True)
    for commun, i, oid in paires:
        if commun > 0 and repliques[-i]["id"] is None and oid in libres:
            repliques[-i]["id"] = libres.pop(oid)["id"]
    connus = {r["id"] for r in data["repliques"]}
    nouveaux = (f"r{i}" for i in range(1, 100000) if f"r{i}" not in connus)
    for r in repliques:
        r["id"] = r["id"] or next(nouveaux)
    repliques.sort(key=lambda r: r["start"])

    # ---- characters: colour and dubber stay unless the plan says otherwise
    anciens = {p["id"]: p for p in data["personnages"]}
    libre = [c for c in prepare.COULEURS if c not in {p["couleur"] for p in anciens.values()}] or prepare.COULEURS
    personnages = []
    for i, (pid, c) in enumerate(persos.items()):
        p = dict(anciens.get(pid) or {"id": pid, "nom": c.get("name", pid), "couleur": libre[i % len(libre)]})
        p["nom"] = c.get("name", p["nom"])
        if c.get("dub") is False:
            p["couleur"] = GRIS
            p.pop("doubleur", None)
        elif c.get("dubber"):
            p["doubleur"] = c["dubber"]
        personnages.append(p)

    # ---- takes: attached to the line that covers their moment, as when prepare.py is run again
    avant = {r["id"]: r for r in data["repliques"]}
    prises = []
    for p in data["prises"]:
        o = avant.get(p["replique"])
        prises.append({"t0": o["start"], "t1": o["end"], **p} if o else p)
    neuf = {"personnages": [], "repliques": repliques, "prises": [], "reglages": {}}
    prepare.conserver({**data, "personnages": [], "prises": prises}, neuf)
    par_id = {r["id"]: r for r in repliques}
    avis, choisies = [], {}
    for p, o in zip(neuf["prises"], data["prises"]):
        r = par_id[p["replique"]]
        t0, t1 = p.get("t0", r["start"]), p.get("t1", r["end"])
        commun = prepare.chevauchement(t0, t1, r["start"], r["end"])
        if commun <= 0:
            erreurs.append(f"take {p['id']} ({t0:.2f}-{t1:.2f}) would have no line: keep one there, "
                           "or delete the take in the studio first")
        if abs(t0 - r["start"]) > 0.5 or abs(t1 - r["end"]) > 0.5:
            avis.append(f"take {p['id']} was recorded for {t0:.2f}-{t1:.2f}, its line is now "
                        f"{r['start']:.2f}-{r['end']:.2f}: listen to it, record it again if needed")
        if p["perso"] != o["perso"]:
            avis.append(f"take {p['id']} now belongs to another character ({o['perso']} -> {p['perso']})")
        if p.get("choisie"):  # two lines joined: one take plays, the others stay available on the line
            rival = choisies.get(r["id"])
            if rival:
                avis.append(f"line {r['start']:.2f} has takes from several old lines: check which one is kept")
            if rival is None or commun > rival[0]:
                if rival:
                    rival[1]["choisie"] = False
                choisies[r["id"]] = (commun, p)
            else:
                p["choisie"] = False
    if erreurs:
        sys.exit("plan refused, nothing changed:\n  " + "\n  ".join(erreurs))

    avis += [f"line {r['start']:.2f}-{r['end']:.2f} lasts more than 8 s: hard to say in one breath"
             for r in repliques if r["end"] - r["start"] > 8]
    avis += [f"character {p['nom']} is gone (dubber: {p.get('doubleur', 'nobody')})"
             for i, p in anciens.items() if i not in persos]
    noms = {p["id"]: p["nom"] for p in personnages}
    for r in repliques:
        print(f"{r['start']:7.2f}-{r['end']:7.2f}  {noms[r['perso']][:24]:24}  {r['text']}")
    for q in enleves:
        print(f"removed {q['m']['s']:.2f}: {q['m']['w'].strip()}")
    for n in alignees:
        dessous = [q["m"]["w"].strip() for q in mots if q["pris"] is not None
                   and (q["pris"]["start"], q["pris"]["end"]) == (n["start"], n["end"])]
        if dessous:
            print(f"replaced by the aligned text in {n['start']}-{n['end']}: {' '.join(dessous)}")
    for a in avis:
        print(f"check: {a}")
    trous = voix_a_decouvert(projet, repliques, plan.get("silence", []))
    for a, b, v in trous:
        print(f"uncovered voice {a:.2f}-{b:.2f} ({v:.0f} dB): add its line, a \"new_sound\", or a \"silence\" range")
    if not trous:
        print("every voice has a line")
    if a_blanc:
        return prepare.log("dry run, nothing written")

    neuve = {**data, "personnages": personnages, "repliques": repliques, "prises": neuf["prises"],
             # a studio tab opened before must not put its old lines back (see studio.py)
             "revision": int(data.get("revision") or 0) + 1}
    if data.get("reglages", {}).get("persoActif") in set(anciens) - set(persos):
        neuve["reglages"] = {k: v for k, v in data["reglages"].items() if k != "persoActif"}
    sauvegarde = projet / f"projet.json.bak-{time.strftime('%Y%m%d-%H%M%S')}"
    while sauvegarde.exists():  # two plans applied within the same second
        sauvegarde = sauvegarde.with_name(sauvegarde.name + "b")
    with sauvegarde.open("x", encoding="utf-8") as f:
        f.write(texte)
    tmp = projet / "projet.json.review.tmp"
    tmp.write_text(json.dumps(neuve, ensure_ascii=False, indent=1), encoding="utf-8")
    if fichier.read_text(encoding="utf-8") != texte:  # a take or a fix saved by the studio meanwhile
        tmp.unlink()
        sys.exit("projet.json changed while the plan was being applied: nothing written, run it again")
    tmp.replace(fichier)
    prepare.log(f"{len(repliques)} lines, {len(personnages)} characters, {len(neuf['prises'])} take(s) kept, "
                f"backup: {sauvegarde.name}")


def main() -> None:
    for flux in (sys.stdout, sys.stderr):  # Windows consoles are not always UTF-8
        flux.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = p.add_subparsers(dest="action", required=True)
    e = sp.add_parser("evidence", help="voice similarity, second transcription and contact sheets")
    e.add_argument("project", type=Path)
    e.add_argument("--anchor", action="append", default=[], metavar="NAME=TIMES",
                   help='moments when you are sure who speaks, e.g. "Anna=12.3,45.6" (repeat per person)')
    e.add_argument("--output", type=Path, metavar="FOLDER", help="default: PROJECT/review")
    e.add_argument("--language", metavar="LANG", help="default: the one found by prepare.py")
    e.add_argument("--model", default="turbo", metavar="MODEL", help="Whisper model: turbo or large")
    a = sp.add_parser("apply", help="rebuild the lines from a reviewed plan")
    a.add_argument("project", type=Path)
    a.add_argument("plan", type=Path)
    a.add_argument("--dry-run", action="store_true", help="show the result without writing anything")
    o = p.parse_args()
    projet = o.project.expanduser().resolve()
    if o.action == "evidence":
        preuves(projet, (o.output or projet / "review").expanduser().resolve(), o.anchor, o.language, o.model)
    else:
        appliquer(projet, json.loads(o.plan.read_text(encoding="utf-8")), o.dry_run)


if __name__ == "__main__":
    main()

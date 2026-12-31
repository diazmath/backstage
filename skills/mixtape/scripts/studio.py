# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""DJ Mix Studio: the local web studio of the mixtape skill (standard-library server; heavy work runs the skill's
other scripts in the background with `uv run`).

Usage (macOS, Windows, Linux):
  uv run studio.py MIXES_FOLDER [--port 8765] [--no-browser] [--read-only]

MIXES_FOLDER holds everything (created if missing). Default layout:
  music/                    songs (44.1 kHz WAV), music/analysis.json (tempo, drops, key), music/instrumentals/,
                            music/bridges/ (loop bridges made by the transition editor)
  recordings/, transcripts/ raw recordings of the people and their word-timed transcripts
  people/<person>/phrases/  clean phrases, one WAV per phrase; people/<person>/person.json (status of each phrase)
  projects/                 one JSON per mix          comments/   notes pinned on the deck, one JSON per mix
  renders/                  rendered WAV + m4a         final/      locked versions (never changed)
An optional MIXES_FOLDER/studio.json maps any of these to other folders (see references/studio.md).
--read-only refuses every change (used to inspect a folder safely).
"""
from __future__ import annotations

import argparse
import csv
import json
import operator
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import unicodedata
import uuid
import wave
import webbrowser
from collections import Counter
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

SKILL = Path(__file__).resolve().parent.parent
SCRIPTS = SKILL / "scripts"
APP = SKILL / "assets" / "studio"

DEFAULTS = {
    "music": "music",
    "instrumentals": "music/instrumentals",
    "bridges": "music/bridges",
    "analysis": "music/analysis.json",
    "phrases": "people/{person}/phrases",
    "person_info": "people/{person}/person.json",
    # raw recordings: new ones go into the last entry; "id": "prefix" = the id is the file name before "__"
    "recordings": [{"audio": "recordings", "transcripts": "transcripts", "voice": None, "id": "prefix"}],
    "projects": "projects",
    "comments": "comments",
    "editables": "editables.json",
    "renders": "renders",
    "final": "final",
    "final_suffix": "final",
    "cache": ".studio-cache",
    "extracts": None,          # optional: folder of older raw cuts, <id>__<title>/
    "extracts_catalog": None,  # optional: CSV (fichier, texte, video, duree_s) of those cuts
    "plans": {},               # optional: {"fete": [...], "long": [...]} song file-name fragments, in order
}

ROOT = Path.cwd()
CFG = dict(DEFAULTS)
READ_ONLY = False
NOM_PROJET = re.compile(r"^[\w\- ()',][\w\- ()',.]{0,99}$")
DOSSIER = re.compile(r"^[\w\-.]+$")
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".mjs": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".json": "application/json", ".woff2": "font/woff2", ".woff": "font/woff",
         ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".ico": "image/x-icon", ".webp": "image/webp",
         ".txt": "text/plain; charset=utf-8"}
AUDIO = {".wav": "audio/wav", ".m4a": "audio/mp4", ".mp3": "audio/mpeg"}

UV = ["uv", "run", "--quiet", "--python", "3.11"]
YTDLP = ["uvx", "yt-dlp", "-x", "--audio-format", "wav", "--postprocessor-args", "-ar 44100 -ac 2",
         "--no-playlist", "--restrict-filenames", "--print", "after_move:filepath", "--no-simulate"]

SEPARATIONS = threading.Semaphore(3)  # never more than 3 voice/instrumental separations at once
VERROU = threading.RLock()  # analysis file, people info, word cache, jobs


class Erreur(Exception):
    """Error shown as is to the person (an English sentence)."""

    def __init__(self, message, code=400):
        super().__init__(message)
        self.code = code


# ------------------------------------------------------------------ folders (from studio.json)
def chemin(cle):
    return ROOT / CFG[cle]


def configure(root):
    global ROOT, CFG, PROJETS, CACHE, JOBS_DIR, ONDES, FINAL, RENDUS, EDITABLES, COMMENTAIRES, MUSIQUE, INSTRUS, PONTS, ANALYSE
    ROOT = Path(root).expanduser().resolve()
    CFG = dict(DEFAULTS)
    f = ROOT / "studio.json"
    if f.exists():
        try:
            CFG.update(json.loads(f.read_text(encoding="utf-8")))
        except ValueError as e:
            sys.exit(f"{f} is not valid JSON: {e}")
    for cle in ("phrases", "person_info"):
        if "{person}" not in CFG[cle]:
            sys.exit(f"studio.json: \"{cle}\" must contain {{person}}")
    PROJETS, CACHE, FINAL, RENDUS = chemin("projects"), chemin("cache"), chemin("final"), chemin("renders")
    JOBS_DIR, ONDES = CACHE / "jobs", CACHE / "waveforms"
    EDITABLES, COMMENTAIRES = chemin("editables"), chemin("comments")
    MUSIQUE, INSTRUS, PONTS, ANALYSE = chemin("music"), chemin("instrumentals"), chemin("bridges"), chemin("analysis")


def dossier_phrases(personne):
    return ROOT / CFG["phrases"].format(person=personne)


def fichier_personne(personne):
    return ROOT / CFG["person_info"].format(person=personne)


def dossiers_personnes():
    """Every person folder name (the {person} part of the phrases pattern) that has a phrases folder."""
    avant, apres = CFG["phrases"].split("{person}", 1)
    base = ROOT / avant
    if not base.is_dir():
        return []
    return sorted(d.name for d in base.iterdir() if d.is_dir() and (d / apres.strip("/")).is_dir())


def personne_de(src):
    """The person folder a phrase file belongs to (from its path), or None."""
    avant, apres = CFG["phrases"].split("{person}", 1)
    avant, apres = avant.strip("/"), apres.strip("/")
    parties = Path(src).parts
    n = len(Path(avant).parts) if avant else 0
    if len(parties) <= n or (avant and Path(*parties[:n]).as_posix() != avant):
        return None
    if apres and Path(*parties[n + 1:n + 1 + len(Path(apres).parts)]).as_posix() != apres:
        return None
    return parties[n]


def est_phrase(src):
    return personne_de(src) is not None


def sous(src, dossier):
    """Is `src` (relative to the root) inside `dossier` (relative)?"""
    return src.startswith(dossier.rstrip("/") + "/")


def config_publique():
    return {"music": CFG["music"], "instrumentals": CFG["instrumentals"], "bridges": CFG["bridges"],
            "final": CFG["final"], "finalSuffix": CFG["final_suffix"],
            "reveal": "Show in Finder" if sys.platform == "darwin" else "Show in folder", "airdrop": sys.platform == "darwin",
            "readOnly": READ_ONLY, "plans": CFG.get("plans") or {}}


# ------------------------------------------------------------------ helpers
def lit_json(f, defaut=None):
    try:
        return json.loads(Path(f).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return defaut


def ecrit_json(f, donnees):
    if READ_ONLY:
        raise Erreur("The studio is open read-only", 403)
    f = Path(f).resolve()  # a file that is a symlink: write its target, keep the link
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f".{f.name}.tmp")
    tmp.write_text(json.dumps(donnees, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)


def iso(t):
    return datetime.fromtimestamp(t).astimezone().isoformat(timespec="seconds")


def rel(f):
    return Path(f).relative_to(ROOT).as_posix()


def dans_repo(chemin_):
    """A path (relative to the root, or absolute) resolved, or None if it leaves the mixes folder."""
    f = Path(chemin_)
    f = (f if f.is_absolute() else ROOT / f).resolve()
    return f if f == ROOT or ROOT in f.parents else None


def slug(texte, maxi=60):
    t = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "_", t).strip("_")[:maxi].strip("_") or "untitled"


def nom_dossier(dossier):
    """"abc123__Alex_Martin_Talk" -> "Alex Martin Talk"."""
    return dossier.split("__", 1)[-1].replace("_", " ")


def duree_wav(f):
    try:
        with wave.open(str(f)) as w:
            return round(w.getnframes() / w.getframerate(), 3)
    except Exception:
        return round(max(0, f.stat().st_size - 44) / (44100 * 4), 3)


def lance(cmd, message, timeout=None):
    """Run a command from the mixes folder; return its standard output or raise Erreur(message)."""
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        detail = (r.stderr or r.stdout).strip().splitlines()[-1:] or [""]
        raise Erreur(f"{message} ({detail[0][:200]})")
    return r.stdout


def script(nom, *args):
    return UV + [str(SCRIPTS / nom), *map(str, args)]


def derniere_ligne_json(sortie):
    lignes = [l for l in sortie.strip().splitlines() if l.strip()]
    return json.loads(lignes[-1])


def convertit_wav(entree, sortie):
    sortie.parent.mkdir(parents=True, exist_ok=True)
    if shutil.which("ffmpeg"):
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(entree), "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le", str(sortie)]
    elif shutil.which("afconvert"):
        cmd = ["afconvert", "-f", "WAVE", "-d", "LEI16@44100", "-c", "2", str(entree), str(sortie)]
    else:
        raise Erreur("ffmpeg is needed to read this file: install it and restart the studio")
    lance(cmd, "This file could not be read as audio")


def m4a(wav):
    sortie = wav.with_suffix(".m4a")
    if shutil.which("afconvert"):
        cmd = ["afconvert", "-f", "m4af", "-d", "aac", "-b", "192000", str(wav), str(sortie)]
    elif shutil.which("ffmpeg"):
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-c:a", "aac", "-b:a", "192k", str(sortie)]
    else:
        raise Erreur("ffmpeg is needed to make the m4a")
    lance(cmd, "The m4a could not be made")
    return sortie


def montre(f):
    """Show a file in the system file browser."""
    if sys.platform == "darwin":
        subprocess.run(["open", "-R", str(f)], check=False)
    elif os.name == "nt":
        subprocess.run(["explorer", "/select,", str(f)], check=False)
    else:
        subprocess.run(["xdg-open", str(f.parent)], check=False)


# ------------------------------------------------------------------ library
def element(chemin_, categorie, **infos):
    nom = re.sub(r"__[\w-]{11}$", "", chemin_.stem).replace("_", " ")
    return {"src": rel(chemin_), "nom": nom, "categorie": categorie, **infos}


def wavs(dossier, motif="*.wav"):
    return sorted(dossier.glob(motif)) if dossier.is_dir() else []


def catalogue_extraits():
    """Older raw cuts listed in a CSV (optional, studio.json "extracts_catalog")."""
    if not CFG.get("extracts_catalog") or not chemin("extracts_catalog").exists():
        return []
    videos = {d.name.split("__")[0]: nom_dossier(d.name) for d in wavs(chemin("extracts"), "*__*")} if CFG.get("extracts") else {}
    with open(chemin("extracts_catalog"), newline="", encoding="utf-8") as f:
        return [{**ligne, "groupe": videos.get(ligne["video"], ligne["video"])} for ligne in csv.DictReader(f)]


def bibliotheque():
    analyse = lit_json(ANALYSE, {})
    elements = [element(f, "musiques", **analyse.get(f.name, {})) for f in wavs(MUSIQUE)]
    elements += [element(f, "musiques") for f in wavs(INSTRUS)]
    for p in dossiers_personnes():
        for f in wavs(dossier_phrases(p)):
            nom = re.sub(r"^\d+__", "", f.stem).replace("_", " ")
            elements.append({**element(f, "propres"), "nom": nom, "groupe": nom_dossier(p)})
    elements += [element(f, "rendus") for f in wavs(RENDUS)]
    for ligne in catalogue_extraits():
        elements.append({"src": ligne["fichier"], "nom": ligne["texte"], "categorie": "phrases", "groupe": ligne["groupe"],
                         "duree": float(ligne["duree_s"])})
    return elements


def compact(texte):
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", texte.lower()).encode("ascii", "ignore").decode())


def instrumental_de(nom_morceau, instrumentaux):
    """The instrumental of a song ("artist_song_instrumental.wav" <-> "Artist_-_Song__..."), or None."""
    c = compact(nom_morceau)

    def trouve(mot):  # a word split in two pieces that are both present ("lostwoods" <-> "lost in the woods")
        return mot in c or any(len(mot[:i]) >= 3 and len(mot[i:]) >= 3 and mot[:i] in c and mot[i:] in c for i in range(3, len(mot) - 2))
    for f in instrumentaux:
        mots_ = [m for m in re.sub(r"_instrumental.*$", "", f.stem).lower().split("_") if m]
        if mots_ and all(trouve(m) for m in mots_[1:] or mots_) and (len(mots_) == 1 or trouve(mots_[0]) or len(mots_[1]) >= 5):
            return rel(f)
    return None


def enregistrements():
    """(audio folder, transcripts folder, isolated-voice pattern, id mode) of each recordings entry."""
    return [(ROOT / e["audio"], ROOT / e["transcripts"], e.get("voice"), e.get("id", "prefix")) for e in CFG["recordings"]]


def ident_de(f, mode):
    return f.stem.split("__")[0] if mode == "prefix" else f.stem


def bibliotheque_complete():
    """Everything the Library page shows, in one call: songs, people's usage, raw sources, renders, raw extracts."""
    analyse = lit_json(ANALYSE, {})
    usages = {}
    for f in sorted(PROJETS.glob("*.json")):
        for c in lit_json(f, {}).get("clips", []):
            s = c.get("src", "")
            if sous(s, CFG["music"]) or est_phrase(s):
                liste = usages.setdefault(s, [])
                if f.stem not in liste:
                    liste.append(f.stem)
    instrumentaux = [f for f in wavs(INSTRUS) if "instrumental" in f.stem]
    morceaux = []
    for f in wavs(MUSIQUE):
        a = analyse.get(f.name, {})
        morceaux.append({**element(f, "musiques", **a), "duree": a.get("duree") or duree_wav(f), "analyse": bool(a.get("bpm")),
                         "instrumental": instrumental_de(f.stem, instrumentaux), "utilise": usages.get(rel(f), [])})

    sources = []
    for audio, transcripts, voix_motif, mode in enregistrements():
        for f in wavs(audio):
            ident = ident_de(f, mode)
            transcript = transcripts / f"{ident}.json"
            voix = ROOT / voix_motif.format(id=ident) if voix_motif else None
            sources.append({"src": rel(f), "nom": nom_dossier(f.stem), "id": f.stem.split("__")[0], "dossier": rel(audio),
                            "duree": duree_wav(f), "transcript": rel(transcript) if transcript.exists() else None,
                            "voix": rel(voix) if voix and voix.exists() else None})

    projets = {compact(f.stem): f.stem for f in PROJETS.glob("*.json")}
    rendus = {}
    for d in (RENDUS, FINAL):
        dossier = rel(d)
        for f in sorted(d.iterdir()) if d.is_dir() else []:
            if f.suffix.lower() not in (".wav", ".m4a") or not f.is_file():
                continue
            r = rendus.setdefault(f"{dossier}/{f.stem}", {"nom": f.stem, "dossier": dossier, "wav": None, "m4a": None, "duree": None, "date": None})
            r[f.suffix.lower()[1:]] = rel(f)
            if f.suffix.lower() == ".wav":
                r["duree"] = duree_wav(f)
            r["date"] = max(r["date"] or "", iso(f.stat().st_mtime))
            base = re.sub(r" sans piste \w+$", "", f.stem)
            r["mix"] = projets.get(compact(base))

    extraits = [{"src": l["fichier"], "texte": l["texte"], "video": l["groupe"], "duree": float(l["duree_s"] or 0)} for l in catalogue_extraits()]
    return {"morceaux": morceaux, "usages": usages, "sources": sources,
            "rendus": sorted(rendus.values(), key=lambda r: r["date"] or "", reverse=True), "extraits": extraits}


# ------------------------------------------------------------------ mixes
def fichier_final(nom, ext):
    """The file of the final folder for this mix, even if its name differs by punctuation
    ("Mix X final v2" <-> "Mix X - final v2.wav"). Read only."""
    exact = FINAL / f"{nom}{ext}"
    if exact.exists() or not FINAL.is_dir():
        return exact
    cle = compact(nom)
    return next((f for f in FINAL.glob(f"*{ext}") if f.is_file() and compact(f.stem) == cle), exact)


def est_final(nom):
    suffixe = re.escape(CFG["final_suffix"].lower())
    return bool(re.search(rf"\b{suffixe}\b", nom.lower())) or any(fichier_final(nom, ext).exists() for ext in (".json", ".wav", ".m4a"))


def empreinte_rendu(nom):
    """What the studio rendered: the fingerprint of the project's sound at render time (<cache>/rendus/<name>.json)."""
    return CACHE / "rendus" / f"{nom}.json"


def rendu_de(nom):
    wav, son = RENDUS / f"{nom}.wav", RENDUS / f"{nom}.m4a"
    if not wav.exists() and not son.exists():  # a final version: its render lives in the final folder
        wav, son = fichier_final(nom, ".wav"), fichier_final(nom, ".m4a")
    if not wav.exists() and not son.exists():
        return None
    t = max(f.stat().st_mtime for f in (wav, son) if f.exists())
    r = {"wav": rel(wav) if wav.exists() else None, "m4a": rel(son) if son.exists() else None, "date": iso(t), "mtime": t}
    e = lit_json(empreinte_rendu(nom), None)
    if e and wav.exists() and abs(wav.stat().st_mtime - e.get("mtime", 0)) < 2:  # a render redone by a script has no fingerprint
        r["empreinte"], r["modifs"] = e.get("empreinte"), e.get("modifs", 0)
    return r


def perime(p, f, r):
    """Is the rendered sound behind the project? (n = number of changes since, when known)"""
    if not r or est_final(f.stem):
        return False, None
    if r.get("empreinte"):
        if p.get("empreinteSon") and p["empreinteSon"] != r["empreinte"]:
            return True, max(1, int(p.get("modifs", 0)) - int(r.get("modifs") or 0))
        return False, None
    return bool(p.get("editeAMain")) and f.stat().st_mtime > r["mtime"] + 2, None


def resume_mix(f):
    p = lit_json(f, {})
    nom = f.stem
    clips = p.get("clips", [])
    dossiers = Counter(d for c in clips if (d := personne_de(c.get("src", ""))))
    personne = nom_dossier(dossiers.most_common(1)[0][0]) if dossiers else None
    langue = (p.get("plan") or {}).get("langue") or ("EN" if " EN" in nom else "FR")
    drops = []
    for c in clips:
        info = c.get("info") or {}
        if c.get("categorie") != "musiques" or sous(c["src"], CFG["bridges"]):
            continue
        for d in info.get("drops", []):
            if c["offset"] - 0.01 <= d < c["offset"] + c["duree"]:  # offsets rounded to 0.1 ms
                t = c["debut"] + (d - c["offset"]) / c.get("vitesse", 1)
                if all(abs(t - x) > 0.5 for x in drops):
                    drops.append(t)
    fin = max((c["debut"] + c["duree"] / c.get("vitesse", 1) for c in clips), default=0)
    morceaux = []  # song ranges on the timeline (to draw cards without a render)
    for c in sorted((c for c in clips if c.get("categorie") == "musiques" and not sous(c["src"], CFG["bridges"])), key=lambda c: c["debut"]):
        a, b = c["debut"], c["debut"] + c["duree"] / c.get("vitesse", 1)
        if morceaux and morceaux[-1][2] == c["src"] and a <= morceaux[-1][1] + 0.5:
            morceaux[-1][1] = max(morceaux[-1][1], b)
        else:
            morceaux.append([a, b, c["src"]])
    phrases = sorted({round(c["debut"], 1) for c in clips if c.get("categorie") == "propres"})
    rendu = rendu_de(nom)
    en_retard, changements = perime(p, f, rendu)
    return {"nom": nom, "personne": personne, "langue": langue, "duree": round(fin, 2), "drops": len(drops),
            "final": est_final(nom), "editeAMain": bool(p.get("editeAMain")), "modifie": iso(f.stat().st_mtime), "rendu": rendu,
            "perime": en_retard, "changements": changements, "plan": bool(p.get("plan")),
            "tempsDrops": sorted(round(t, 1) for t in drops), "phrases": phrases, "morceaux": [[round(a, 1), round(b, 1)] for a, b, _ in morceaux]}


def cretes_wav(f, n=400, fenetres=24, longueur=2048):
    """Sound profile of a WAV in n slices (RMS and peak, 0..1), read in small windows: fast even on 45 min."""
    import array
    with open(f, "rb") as h:
        if h.read(12)[8:] != b"WAVE":
            raise Erreur("This render is not a WAV file")
        fmt = data = None
        while (entete := h.read(8)) and len(entete) == 8:
            cid, taille = entete[:4], int.from_bytes(entete[4:], "little")
            if cid == b"fmt ":
                b = h.read(taille)
                code = int.from_bytes(b[0:2], "little")
                if code == 0xFFFE and len(b) >= 26:  # WAVE_FORMAT_EXTENSIBLE: the real format starts the sub-format
                    code = int.from_bytes(b[24:26], "little")
                fmt = (code, int.from_bytes(b[2:4], "little"), int.from_bytes(b[4:8], "little"), int.from_bytes(b[14:16], "little"))
                h.seek(taille & 1, 1)
            elif cid == b"data":
                data = (h.tell(), taille)
                break
            else:
                h.seek(taille + (taille & 1), 1)
        if not fmt or not data:
            raise Erreur("This WAV file has no sound data")
        code, canaux, frequence, bits = fmt
        octets = bits // 8
        bloc = octets * canaux
        if not (code == 1 and bits in (16, 24, 32) or code == 3 and bits == 32):
            raise Erreur("This WAV format is not supported for the waveform")
        total = min(data[1], Path(f).stat().st_size - data[0]) // bloc
        echelle = 1.0 if code == 3 else float(1 << (bits - 1))

        def valeurs(b):
            if code == 3:
                return array.array("f", b)
            if bits == 16:
                return array.array("h", b)
            if bits == 32:
                return array.array("i", b)
            return [int.from_bytes(b[i:i + 3], "little", signed=True) for i in range(0, len(b) - 2, 3)]

        rms, pics = [], []
        for k in range(n):
            a, b = total * k // n, total * (k + 1) // n
            somme, compte, pic = 0.0, 0, 0.0
            pas = max(1, (b - a) // fenetres)
            for debut in range(a, b, pas):
                h.seek(data[0] + debut * bloc)
                lu = h.read(min(longueur, b - debut) * bloc)
                v = valeurs(lu[:len(lu) - len(lu) % bloc])
                v = v[::2 * canaux]  # one channel, every other frame: enough for a profile, 4x faster
                if len(v):
                    somme += sum(map(operator.mul, v, v))
                    compte += len(v)
                    pic = max(pic, max(v), -min(v))
            rms.append((somme / compte) ** 0.5 / echelle if compte else 0.0)
            pics.append(pic / echelle)
    haut = max(rms) or 1.0
    return {"duree": round(total / frequence, 2), "rms": [round(min(1, x / haut), 3) for x in rms],
            "pics": [round(min(1, x), 3) for x in pics]}


def onde(nom):
    """Sound profile of the last render, cached in <cache>/waveforms/<name>.json (recomputed when the WAV changes)."""
    r = rendu_de(nom)
    if not r or not r["wav"]:
        raise Erreur("This mix has no WAV render", 404)
    wav = ROOT / r["wav"]
    st = wav.stat()
    cle = {"v": 3, "mtime": st.st_mtime, "taille": st.st_size}  # v: changes when the computation changes
    cache = ONDES / f"{nom}.json"
    c = lit_json(cache)
    if c and all(c.get(k) == v for k, v in cle.items()):
        return c
    c = {**cle, **cretes_wav(wav)}
    if READ_ONLY:
        return c
    ONDES.mkdir(parents=True, exist_ok=True)
    tmp = cache.with_name(f".{uuid.uuid4().hex[:8]}.json")
    tmp.write_text(json.dumps(c, separators=(",", ":")))
    tmp.replace(cache)
    return c


# ------------------------------------------------------------------ deck comments
VERROU_COM = threading.Lock()


def commentaires(nom):
    return lit_json(COMMENTAIRES / f"{nom}.json", {"mix": nom, "commentaires": []}).get("commentaires", [])


def change_commentaires(nom, action, c):
    """action: ajout (add) | maj (update) | suppr (delete). Comments work on a final too: they never touch the mix."""
    champs = ("t", "piste", "ancre", "contexte", "texte", "statut", "reply")
    with VERROU_COM:
        liste = commentaires(nom)
        if action == "ajout":
            nouveau = {"id": uuid.uuid4().hex[:10], "statut": "open", "createdAt": iso(time.time()), "reply": None}
            nouveau.update({k: c[k] for k in champs if k in c})
            if not str(nouveau.get("texte") or "").strip():
                raise Erreur("A comment needs some text")
            liste.append(nouveau)
            res = nouveau
        else:
            res = next((x for x in liste if x.get("id") == c.get("id")), None)
            if not res:
                raise Erreur("This comment does not exist", 404)
            if action == "suppr":
                liste.remove(res)
            else:
                res.update({k: c[k] for k in champs if k in c})
                res["updatedAt"] = iso(time.time())
        ecrit_json(COMMENTAIRES / f"{nom}.json", {"mix": nom, "commentaires": liste})
        return res


def editable_de(nom, noms):
    """The editable version of a script-made mix: the recorded one, else "<name> editable"."""
    e = lit_json(EDITABLES, {}).get(nom)
    if e in noms:
        return e
    return f"{nom} editable" if f"{nom} editable" in noms else None


def note_editable(original, editable):
    if not NOM_PROJET.match(original or "") or not NOM_PROJET.match(editable or ""):
        raise Erreur("This mix name is not valid")
    with VERROU_COM:
        m = lit_json(EDITABLES, {})
        m[original] = editable
        ecrit_json(EDITABLES, m)
    return m


def mixes():
    res = sorted((resume_mix(f) for f in PROJETS.glob("*.json")), key=lambda m: m["modifie"], reverse=True)
    noms = {m["nom"] for m in res}
    par_nom = {m["nom"]: m for m in res}
    for m in res:  # a script-made mix always opens in its editable version
        if not m["plan"] and not m["final"]:
            e = editable_de(m["nom"], noms)
            if e:
                m["editable"] = e
                par_nom[e]["original"] = m["nom"]
    return res


def supprime_mix(nom):
    """Deletes a draft: its project, render, comments and hand copy move to <cache>/trash/<name> <date>/ (nothing is erased).
    Finals and final/ are never touched."""
    if est_final(nom):
        raise Erreur("This mix is final and locked", 403)
    projet = PROJETS / f"{nom}.json"
    if not projet.exists():
        raise Erreur("This mix does not exist", 404)
    corbeille = CACHE / "trash" / f"{nom} {datetime.now():%Y-%m-%d %H%M%S}"
    corbeille.mkdir(parents=True)
    for f, dest in ((projet, projet.name), (PROJETS / f"{nom} (hand).json", f"{nom} (hand).json"), (RENDUS / f"{nom}.wav", f"{nom}.wav"),
                    (RENDUS / f"{nom}.m4a", f"{nom}.m4a"), (COMMENTAIRES / f"{nom}.json", f"{nom} comments.json")):
        if f.exists():
            shutil.move(f.resolve(), corbeille / dest)
    for f in (empreinte_rendu(nom), ONDES / f"{nom}.json"):
        f.unlink(missing_ok=True)
    with VERROU_COM:
        m = lit_json(EDITABLES, {})
        if any(nom in (o, e) for o, e in m.items()):
            ecrit_json(EDITABLES, {o: e for o, e in m.items() if nom not in (o, e)})
    return {"ok": True, "corbeille": rel(corbeille)}


def met_en_finale(nom):
    if est_final(nom):
        raise Erreur("This mix is already a final version", 403)
    projet = PROJETS / f"{nom}.json"
    wav = RENDUS / f"{nom}.wav"
    if not projet.exists():
        raise Erreur("This mix does not exist", 404)
    if not wav.exists():
        raise Erreur("Render this mix before making it final")
    son = wav.with_suffix(".m4a")
    if not son.exists():
        son = m4a(wav)

    def pris(nouveau):
        return (PROJETS / f"{nouveau}.json").exists() or any((FINAL / f"{nouveau}{e}").exists() for e in (".json", ".wav", ".m4a"))

    suffixe = CFG["final_suffix"]
    n = 2 if pris(f"{nom} {suffixe}") else 1
    while pris(f"{nom} {suffixe} v{n}"):
        n += 1
    nouveau = f"{nom} {suffixe} v{n}"
    FINAL.mkdir(parents=True, exist_ok=True)
    shutil.copy2(wav, FINAL / f"{nouveau}.wav")
    shutil.copy2(son, FINAL / f"{nouveau}.m4a")
    donnees = {**lit_json(projet, {}), "nom": nouveau}
    ecrit_json(PROJETS / f"{nouveau}.json", donnees)
    ecrit_json(FINAL / f"{nouveau}.json", donnees)
    return {"nom": nouveau, "wav": rel(FINAL / f"{nouveau}.wav"), "m4a": rel(FINAL / f"{nouveau}.m4a")}


# ------------------------------------------------------------------ people and phrases
def meta_personne(dossier):
    return lit_json(fichier_personne(dossier))


def phrases_du_dossier(d):
    res = []
    for f in wavs(d):
        texte = re.sub(r"^\d+__", "", f.stem).replace("_", " ")
        res.append({"src": rel(f), "texte": texte, "duree": duree_wav(f)})
    return res


def personnes():
    res = []
    for dossier in dossiers_personnes():
        meta = meta_personne(dossier) or {}
        infos = {p["src"]: p for p in meta.get("phrases", [])}
        phrases = []
        for p in phrases_du_dossier(dossier_phrases(dossier)):
            extra = {k: v for k, v in infos.get(p["src"], {}).items() if k in ("fort", "mot", "statut", "verifie") and v is not None}
            phrases.append({**p, **extra})
        entree = {"nom": meta.get("nom") or nom_dossier(dossier), "dossier": dossier, "phrases": phrases}
        if meta.get("langue"):
            entree["langue"] = meta["langue"]
        if meta.get("voix") is not None:
            entree["voix"] = meta["voix"]
        res.append(entree)
    return res


def dossier_valide(dossier):
    d = dossier_phrases(dossier) if DOSSIER.match(dossier or "") and ".." not in dossier else None
    if not d or not d.is_dir():
        raise Erreur("This person does not exist", 404)
    return d


def statut_phrase(dossier, src, statut):
    if statut not in ("propose", "garde", "ecarte"):
        raise Erreur("The status must be propose, garde or ecarte")
    d = dossier_valide(dossier)
    with VERROU:
        meta = meta_personne(dossier) or {"nom": nom_dossier(dossier), "langue": None, "voix": None, "phrases": []}
        for p in meta["phrases"]:
            if p["src"] == src:
                p["statut"] = statut
                break
        else:
            trouve = next((p for p in phrases_du_dossier(d) if p["src"] == src), None)
            if not trouve:
                raise Erreur("This phrase is not in this person's folder", 404)
            meta["phrases"].append({**trouve, "fort": False, "mot": None, "statut": statut, "verifie": False})
        ecrit_json(fichier_personne(dossier), meta)
    return {"ok": True}


def lit_mots(langue, fichiers):
    """Every word of each phrase file, with its time inside the file (transcribe.py --check --json)."""
    args = ["--check", "--json", *fichiers] + ([] if langue in ("auto", "", None) else ["--lang", langue])
    return derniere_ligne_json(lance(script("transcribe.py", *args), "The words could not be read", timeout=3600))


def mots(src):
    f = dans_repo(src)
    if not f or f.suffix != ".wav" or not f.is_file():
        raise Erreur("This phrase file does not exist", 404)
    cle = rel(f)
    with VERROU:
        cache = lit_json(CACHE / "mots.json", {})
        if cle in cache and cache[cle].get("mtime") == f.stat().st_mtime:
            return cache[cle]["mots"]
    if READ_ONLY:
        raise Erreur("The words of this phrase were never read (read-only studio)", 403)
    meta = meta_personne(personne_de(cle) or "") or {}
    res = lit_mots((meta.get("langue") or "auto").lower(), [cle])
    retient_mots({cle: res[cle]})
    return res[cle]["mots"]


def retient_mots(resultats):
    with VERROU:
        cache = lit_json(CACHE / "mots.json", {})
        for cle, r in resultats.items():
            cache[cle] = {"mtime": (ROOT / cle).stat().st_mtime, "texte": r["texte"], "mots": r["mots"]}
        ecrit_json(CACHE / "mots.json", cache)


# ------------------------------------------------------------------ jobs
JOBS = {}


def mots_personne(dossier):
    """Every word of every clean phrase of a person (from the word cache), to place single words."""
    d = dossier_valide(dossier)
    with VERROU:
        cache = lit_json(CACHE / "mots.json", {})
    res, manque = [], []
    for p in phrases_du_dossier(d):
        f = ROOT / p["src"]
        c = cache.get(p["src"])
        if not c or c.get("mtime") != f.stat().st_mtime:
            manque.append(p["src"])
            continue
        for w in c["mots"]:
            if w["mot"].strip():
                res.append({"mot": w["mot"].strip(), "src": p["src"], "debut": w["debut"], "fin": w["fin"], "phrase": p["texte"]})
    return {"mots": res, "manque": len(manque), "total": len(manque) + len({m["src"] for m in res})}


def job_mots(job, dossier):
    job.etape(0, "running")
    a_lire = [p["src"] for p in phrases_du_dossier(dossier_phrases(dossier))]
    with VERROU:
        cache = lit_json(CACHE / "mots.json", {})
    a_lire = [s for s in a_lire if not (s in cache and cache[s].get("mtime") == (ROOT / s).stat().st_mtime)]
    langue = ((meta_personne(dossier) or {}).get("langue") or "auto").lower()
    for k in range(0, len(a_lire), 20):
        lot = a_lire[k:k + 20]
        job.etape(0, "running", f"{k + len(lot)} of {len(a_lire)}")
        retient_mots(lit_mots(langue, lot))
    job.etape(0, "done")
    job.termine({"dossier": dossier, "lus": len(a_lire)})


class Job:
    def __init__(self, type_, titre, etapes, **extra):
        self.d = {"id": uuid.uuid4().hex[:10], "type": type_, "titre": titre, "etapes": [{"nom": e, "etat": "todo"} for e in etapes],
                  "progres": 0.0, "fini": False, "cree": iso(time.time()), **extra}
        self.contexte = {}
        with VERROU:
            JOBS[self.d["id"]] = self
        self.sauve()

    @property
    def id(self):
        return self.d["id"]

    def sauve(self):
        e = self.d["etapes"]
        fait = sum(x["etat"] == "done" for x in e) + 0.5 * sum(x["etat"] == "running" for x in e)
        self.d["progres"] = round(fait / len(e), 3) if e else 1.0
        with VERROU:
            ecrit_json(JOBS_DIR / f"{self.id}.json", {**self.d, "contexte": self.contexte})

    def etape(self, k, etat, detail=None):
        self.d["etapes"][k]["etat"] = etat
        if detail is not None:
            self.d["etapes"][k]["detail"] = detail
        self.sauve()

    def public(self):
        return dict(self.d)

    def lance(self, fonction, *args):
        def corps():
            try:
                fonction(self, *args)
            except Exception as e:
                for x in self.d["etapes"]:
                    if x["etat"] == "running":
                        x["etat"] = "error"
                message = str(e) if isinstance(e, Erreur) else f"Something went wrong: {e}"
                if not isinstance(e, Erreur):
                    traceback.print_exc()
                self.d.update(erreur=message, fini=True)
                self.d.pop("attente", None)
                self.sauve()

        threading.Thread(target=corps, daemon=True).start()
        return self.public()

    def termine(self, resultat):
        self.d.update(resultat=resultat, fini=True)
        self.d.pop("attente", None)
        self.sauve()


def recharge_jobs():
    for f in sorted(JOBS_DIR.glob("*.json")):
        d = lit_json(f)
        if not d:
            continue
        job = Job.__new__(Job)
        job.contexte = d.pop("contexte", {})
        job.d = d
        if not d.get("fini") and d.get("attente") != "voix":
            for x in d["etapes"]:
                if x["etat"] == "running":
                    x["etat"] = "error"
            d.update(fini=True, erreur="The studio was restarted before this finished. Please start it again.")
            if not READ_ONLY:
                job.sauve()
        JOBS[d["id"]] = job


def telecharge(lien, modele):
    """yt-dlp as in SKILL.md; returns the path of the wav."""
    if not re.match(r"^https?://", lien or ""):
        raise Erreur("This link does not look like a web address")
    extra = ["--js-runtimes", "node"] if shutil.which("node") else []
    sortie = lance(YTDLP[:2] + extra + YTDLP[2:] + ["-o", modele, lien], "The download failed. Check the link and try again", timeout=1800)
    lignes = [l.strip() for l in sortie.splitlines() if l.strip()]
    f = Path(lignes[-1]) if lignes else None
    if f and not f.is_absolute():
        f = ROOT / f
    if not f or not f.exists():
        raise Erreur("The download finished but the audio file was not found")
    return f


def ajoute_analyse(nom_fichier, valeurs):
    with VERROU:
        analyse = lit_json(ANALYSE, {})
        analyse[nom_fichier] = {**analyse.get(nom_fichier, {}), **valeurs}
        ecrit_json(ANALYSE, analyse)
        return analyse[nom_fichier]


def analyse_morceau(src):
    """analyze_tracks.py on one song, in the studio's field names."""
    with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
        sortie = Path(tmp) / "analysis.json"
        lance(script("analyze_tracks.py", src, "--out", sortie), "The tempo could not be found", timeout=1800)
        r = next(iter(json.loads(sortie.read_text(encoding="utf-8")).values()))
    return {"bpm": r["bpm"], "premier_temps": r["first_beat"], "duree": r["duration"], "drops": r["drops"], "tonalite": r["key"]}


def separe_morceau(f):
    """separate.py on a song: keeps the instrumental and finds where the singer sings."""
    instru = INSTRUS / f"{f.stem}_instrumental.wav"
    with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
        lance(["python3" if shutil.which("python3") else sys.executable, str(SCRIPTS / "separate.py"), str(f), tmp],
              "The voice could not be separated", timeout=3600)
        voix, inst = Path(tmp) / f"{f.stem}__vocals.wav", Path(tmp) / f"{f.stem}__instrumental.wav"
        r = derniere_ligne_json(lance(script("studio_tools.py", "sung", voix, inst, instru), "The sung parts could not be found"))
    return {"chante": r["chante"], "instrumental": rel(instru)}


def job_musique(job, lien, src):
    if src:
        f = dans_repo(src)
        if not f or not f.is_file():
            raise Erreur("The uploaded song was not found")
        job.etape(0, "done", "Uploaded")
    else:
        job.etape(0, "running")
        f = telecharge(lien, f"{CFG['music']}/%(title).80s__%(id)s.%(ext)s")
        job.etape(0, "done")
    src = rel(f)
    job.d["titre"] = re.sub(r"__[\w-]{11}$", "", f.stem).replace("_", " ")
    job.etape(1, "running")
    analyse = analyse_morceau(src)
    entree = ajoute_analyse(f.name, analyse)
    n = len(analyse["drops"])
    job.etape(1, "done", f"{analyse['bpm']:g} BPM, {n} drop{'' if n == 1 else 's'}")
    job.etape(2, "running", "Waiting for a free slot" if SEPARATIONS._value == 0 else None)
    with SEPARATIONS:
        job.d["etapes"][2].pop("detail", None)
        job.etape(2, "running")
        sep = separe_morceau(f)
    entree = ajoute_analyse(f.name, sep)
    job.etape(2, "done")
    job.etape(3, "done")
    job.termine({"src": src, **entree})


# --- a person: picking phrases in the transcript
VIDES = set("""a an the and or but so of to in on at for with from by is are was were be been it its this that these those
i you he she we they me him her us them my your our their do does did have has had not no yes just very really
le la les un une des et ou mais donc de du au aux en dans sur pour par avec est sont était être ce cette ces ça
je tu il elle on nous vous ils elles me te se mon ton son ma ta sa mes tes ses notre votre leur leurs ne pas plus
que qui quoi dont où oui non si y bien très aussi alors""".split())  # filler words (English, French)


HESITATIONS = {"euh", "heu", "bah", "ben", "ouais", "um", "uh", "uhm", "hmm", "mmh", "er", "erm"}


def norme(mot):
    t = unicodedata.normalize("NFKD", mot.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", t)


def candidats(transcription, etiquettes, segments_voix, voix):
    """Sentences (or clauses) of 1.0 to 3.5 s, at most 12 words, said by the chosen voice."""
    segs = [s for s in transcription["segments"] if s["end"] - s["start"] > 0.2 and s["text"].strip()]
    tous = [w for s in transcription["segments"] for w in s.get("words", [])]
    debuts = [w["start"] for w in tous]
    choix = []
    for s, e in zip(segs, etiquettes):
        if e != voix:
            continue
        mots_ = [w for w in s.get("words", []) if w["word"].strip()]
        # split into clauses (commas) grouped by sentence (full stops)
        phrases, cour, prop = [], [], []
        for w in mots_:
            prop.append(w)
            fin_txt = w["word"].strip()[-1:]
            if fin_txt in ",;:" or fin_txt in ".?!…":
                cour.append(prop)
                prop = []
            if fin_txt in ".?!…":
                phrases.append(cour)
                cour = []
        if prop:
            cour.append(prop)
        if cour:
            phrases.append(cour)
        for props in phrases:
            for i in range(len(props)):
                for j in range(i, len(props)):
                    ws = [w for p in props[i:j + 1] for w in p]
                    duree = ws[-1]["end"] - ws[0]["start"]
                    if len(ws) > 12 or duree > 3.5:
                        break
                    if duree < 1.0:
                        continue
                    texte = "".join(w["word"] for w in ws).strip()
                    distincts = {norme(w["word"]) for w in ws} - {""}
                    if len(distincts) < 3 or norme(ws[0]["word"]) in HESITATIONS:  # "yeah it's it's"
                        continue
                    dernier = norme(ws[-1]["word"])
                    fort = 1.2 <= duree <= 2.6 and len(dernier) >= 4 and dernier not in VIDES
                    entiere = i == 0 and j == len(props) - 1
                    score = (2 if entiere else 0) + (1.5 if fort else 0) - abs(duree - 1.9) * 0.4 + (0 if len(ws) >= 3 else -1)
                    k = debuts.index(ws[0]["start"]) if ws[0]["start"] in debuts else -1
                    avant = tous[k - 1]["end"] if k > 0 else 0
                    k2 = debuts.index(ws[-1]["start"]) if ws[-1]["start"] in debuts else -1
                    apres = tous[k2 + 1]["start"] if 0 <= k2 < len(tous) - 1 else ws[-1]["end"] + 1
                    choix.append({"debut": max(ws[0]["start"], avant), "fin": max(ws[-1]["end"] + 0.05, min(ws[-1]["end"] + 0.15, apres - 0.02)),
                                  "texte": re.sub(r"[.,;:?!…]+$", "", texte).strip(), "fort": fort, "score": score,
                                  "dernier": ws[-1]["word"].strip(), "t_mot": ws[-1]["start"]})
    retenus = []
    for c in sorted(choix, key=lambda c: -c["score"]):
        if len(retenus) >= 60:
            break
        if all(c["fin"] <= r["debut"] or c["debut"] >= r["fin"] for r in retenus):
            retenus.append(c)
    return sorted(retenus, key=lambda c: c["debut"])


def extrait(source, phrases, dossier, elargi=False):
    """extract_phrases.py on a list; returns {number: key_word_time_in_the_file}."""
    with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
        liste = [[p["n"], max(0, p["debut"] - (0.1 if elargi else 0)), p["fin"] + (0.3 if elargi else 0), p["fichier"],
                  p["t_mot"] if p["fort"] else None] for p in phrases]
        Path(tmp, "list.json").write_text(json.dumps(liste, ensure_ascii=False), encoding="utf-8")
        with SEPARATIONS:
            sortie = lance(script("extract_phrases.py", source, Path(tmp, "list.json"), dossier), "The phrases could not be cut", timeout=3600)
    res = {}
    for l in sortie.splitlines():
        m = re.match(r"^(\d+) [\d.]+s rms [\d.]+ (?:word=(-?[\d.]+))?", l.strip())
        if m:
            res[int(m.group(1))] = float(m.group(2)) if m.group(2) else None
    return res


def verifie(phrases, langue):
    res = lit_mots(langue, [p["src"] for p in phrases])
    retient_mots(res)
    for p in phrases:
        r = res.get(p["src"], {"mots": []})
        dits = [norme(m["mot"]) for m in r["mots"] if norme(m["mot"])]
        p["verifie"] = bool(dits) and dits[-1] == norme(p["dernier"])
        if p["fort"]:
            for m in reversed(r["mots"]):
                if norme(m["mot"]) == norme(p["dernier"]):
                    p["mot_debut"] = m["debut"]
                    break


def nouveaux_enregistrements():
    audio, transcripts, _, _ = enregistrements()[-1]
    return audio, transcripts


def job_personne(job, nom, lien, src, langue):
    audio, transcripts = nouveaux_enregistrements()
    if src:
        f = dans_repo(src)
        if not f or not f.is_file():
            raise Erreur("The uploaded recording was not found")
        job.etape(0, "done", "Uploaded")
    else:
        job.etape(0, "running")
        f = telecharge(lien, f"{rel(audio)}/%(id)s__{slug(nom)}.%(ext)s")
        job.etape(0, "done")
    ident = f.stem.split("__", 1)[0]
    dossier = f"{ident}__{slug(nom)}"
    job.d["dossier"] = dossier
    job.contexte.update(nom=nom, langue=langue, source=rel(f), dossier=dossier, ident=ident, transcript=rel(transcripts / f"{ident}.json"))
    transcript = transcripts / f"{ident}.json"
    job.etape(1, "running")
    if not transcript.exists():
        transcript.parent.mkdir(parents=True, exist_ok=True)
        args = [rel(f), "--out", rel(transcript)] + ([] if langue == "auto" else ["--lang", langue])
        lance(script("transcribe.py", *args), "The words could not be written out", timeout=7200)
    job.etape(1, "done")
    job.etape(2, "running")
    voix = derniere_ligne_json(lance(script("speakers.py", rel(f), rel(transcript)), "The voices could not be told apart", timeout=3600))
    ecrit_json(CACHE / f"voix_{ident}.json", voix)
    job.etape(2, "done", f"{len(voix['voix'])} voices")
    if len(voix["voix"]) == 1:  # a single voice: no question to ask
        job.contexte["voix"] = 0
        return job_phrases(job)
    job.d.update(attente="voix", resultat={"dossier": dossier, "src": rel(f), "voix": voix["voix"]})
    job.sauve()


def job_phrases(job):
    c = job.contexte
    dossier, langue = c["dossier"], c["langue"]
    voix = lit_json(CACHE / f"voix_{c['ident']}.json")
    transcript = c.get("transcript") or rel(nouveaux_enregistrements()[1] / f"{c['ident']}.json")
    transcription = lit_json(ROOT / transcript)
    job.etape(3, "running")
    liste = candidats(transcription, voix["etiquettes"], voix["segments"], c["voix"])
    if not liste:
        raise Erreur("No usable phrase was found for this voice")
    sortie = dossier_phrases(dossier)
    numeros = [int(m.group(1)) for x in wavs(sortie) if (m := re.match(r"^(\d+)__", x.name))]
    n0 = max(numeros, default=0) + 1
    for k, p in enumerate(liste):
        p["n"], p["fichier"] = n0 + k, slug(p["texte"].lower(), 60)
        p["src"] = rel(sortie / f"{p['n']:02d}__{p['fichier']}.wav")
    job.etape(3, "running", f"{len(liste)} phrases")
    mots_ = extrait(c["source"], liste, rel(sortie))
    for p in liste:
        p["mot_debut"] = mots_.get(p["n"])
    job.etape(3, "done", f"{len(liste)} phrases")
    job.etape(4, "running")
    verifie(liste, langue)
    a_refaire = [p for p in liste if not p["verifie"]]
    if a_refaire:
        job.etape(4, "running", f"Re-cutting {len(a_refaire)} phrases with a wider window")
        mots_ = extrait(c["source"], a_refaire, rel(sortie), elargi=True)
        for p in a_refaire:
            p["mot_debut"] = mots_.get(p["n"])
        verifie(a_refaire, langue)
    ok = sum(p["verifie"] for p in liste)
    with VERROU:
        meta = meta_personne(dossier) or {"nom": c["nom"], "langue": langue, "voix": c["voix"], "phrases": []}
        meta.update(nom=c["nom"], langue=langue, voix=c["voix"])
        deja = {p["src"] for p in meta["phrases"]}
        for p in liste:
            if p["src"] in deja:
                continue
            meta["phrases"].append({"src": p["src"], "texte": p["texte"], "duree": duree_wav(ROOT / p["src"]), "fort": p["fort"],
                                    "mot": {"texte": p["dernier"].strip(".,;:?!…"), "debut": round(p["mot_debut"], 2)} if p["fort"] and p.get("mot_debut") is not None else None,
                                    "statut": "propose", "verifie": p["verifie"]})
        ecrit_json(fichier_personne(dossier), meta)
    job.etape(4, "done", f"{ok} of {len(liste)} phrases end on the right word")
    job.termine({"dossier": dossier, "nom": c["nom"], "phrases": len(liste), "verifiees": ok})


def choisit_voix(dossier, voix):
    with VERROU:
        job = next((j for j in JOBS.values() if j.d.get("dossier") == dossier and j.d.get("attente") == "voix"), None)
        if not job:
            raise Erreur("No voice choice is waiting for this person", 404)
        ids = [v["id"] for v in (job.d.get("resultat") or {}).get("voix", [])]
        if voix not in ids:
            raise Erreur("This voice does not exist")
        job.contexte["voix"] = voix
        job.d.pop("attente", None)
        job.sauve()
    return job.lance(job_phrases)


def job_rendu(job, nom):
    """Server-side render of a project with studio_render.py (same sound as the browser render)."""
    job.etape(0, "running")
    wav = RENDUS / f"{nom}.wav"
    lance(script("studio_render.py", PROJETS / f"{nom}.json", "--root", ROOT, "--out", wav), "The mix could not be rendered", timeout=3600)
    job.etape(0, "done")
    job.etape(1, "running")
    son = m4a(wav)
    job.etape(1, "done")
    job.termine({"wav": rel(wav), "m4a": rel(son)})


# ------------------------------------------------------------------ HTTP
class Handler(BaseHTTPRequestHandler):
    def envoie(self, code, corps, type_="application/json", entetes=None):
        if not isinstance(corps, bytes):
            corps = json.dumps(corps, ensure_ascii=False).encode()
            type_ = "application/json; charset=utf-8"
        self.send_response(code)
        self.send_header("Content-Type", type_)
        self.send_header("Content-Length", str(len(corps)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (entetes or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(corps)

    def fichier(self, f, type_):
        """Send a file in chunks, with Range support (seeking in the audio)."""
        taille = f.stat().st_size
        debut, fin, code = 0, taille - 1, 200
        plage = self.headers.get("Range")
        if plage and (m := re.match(r"bytes=(\d*)-(\d*)$", plage.strip())) and taille:
            a, b = m.groups()
            if a == "" and b:
                debut = max(0, taille - int(b))
            else:
                debut, fin = int(a or 0), min(int(b) if b else taille - 1, taille - 1)
            if debut > fin or debut >= taille:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{taille}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            code = 206
        self.send_response(code)
        self.send_header("Content-Type", type_)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(fin - debut + 1))
        self.send_header("Cache-Control", "no-store" if type_.startswith("text/html") else "no-cache")
        if code == 206:
            self.send_header("Content-Range", f"bytes {debut}-{fin}/{taille}")
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(f, "rb") as h:
            h.seek(debut)
            reste = fin - debut + 1
            while reste > 0:
                bloc = h.read(min(1 << 20, reste))
                if not bloc:
                    break
                self.wfile.write(bloc)
                reste -= len(bloc)

    def corps_brut_vers(self, destination):
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0:
            raise Erreur("The request has no content")
        destination.parent.mkdir(parents=True, exist_ok=True)
        with open(destination, "wb") as h:
            while n > 0:
                bloc = self.rfile.read(min(1 << 20, n))
                if not bloc:
                    break
                h.write(bloc)
                n -= len(bloc)

    def corps_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        try:
            return json.loads(self.rfile.read(n)) if n else {}
        except ValueError:
            raise Erreur("The request is not valid JSON")

    def nom_projet(self, chemin_, prefixe):
        nom = unquote(chemin_[len(prefixe):])
        if not NOM_PROJET.match(nom):
            raise Erreur("This mix name is not valid")
        return nom

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        self.protege(self.get)

    def do_POST(self):
        self.protege(self.post)

    def local(self):
        """Only the studio site may talk to the server (blocks other sites and DNS rebinding)."""
        port = self.server.server_address[1]
        permis = {f"localhost:{port}", f"127.0.0.1:{port}"}
        origine = self.headers.get("Origin")
        return self.headers.get("Host", "").lower() in permis and (
            self.command != "POST" or origine is None or origine.lower() in {f"http://{h}" for h in permis})

    def protege(self, fonction):
        try:
            if not self.local():
                self.close_connection = True  # the request body has not been read
                raise Erreur("Only the studio page can use this server", 403)
            fonction()
        except Erreur as e:
            self.envoie(e.code, {"erreur": str(e)})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            traceback.print_exc()
            self.envoie(500, {"erreur": f"Something went wrong on the studio server: {e}"})

    def get(self):
        url = urlparse(self.path)
        chemin_, q = unquote(url.path), parse_qs(url.query)
        if chemin_ in ("/", "/index.html"):
            return self.fichier(APP / "index.html", TYPES[".html"])
        if chemin_.startswith("/app/"):
            f = (APP / chemin_[len("/app/"):]).resolve()
            if (APP.resolve() in f.parents) and f.is_file():
                return self.fichier(f, TYPES.get(f.suffix.lower(), "application/octet-stream"))
            raise Erreur("This file does not exist", 404)
        if chemin_.startswith("/media/"):
            f = dans_repo(chemin_[len("/media/"):])
            if f and f.suffix.lower() in AUDIO and f.is_file():
                return self.fichier(f, AUDIO[f.suffix.lower()])
            raise Erreur("This sound file does not exist", 404)
        if chemin_ == "/api/config":
            return self.envoie(200, config_publique())
        if chemin_ == "/api/bibliotheque":
            return self.envoie(200, bibliotheque())
        if chemin_ == "/api/bibliotheque-complete":
            return self.envoie(200, bibliotheque_complete())
        if chemin_ == "/api/projets":
            return self.envoie(200, sorted(f.stem for f in PROJETS.glob("*.json")))
        if chemin_.startswith("/api/projet/"):
            f = PROJETS / f"{self.nom_projet(chemin_, '/api/projet/')}.json"
            if f.exists():
                return self.envoie(200, f.read_bytes(), "application/json; charset=utf-8")
            raise Erreur("This mix does not exist", 404)
        if chemin_ == "/api/mixes":
            return self.envoie(200, mixes())
        if chemin_ == "/api/editables":
            return self.envoie(200, lit_json(EDITABLES, {}))
        if chemin_.startswith("/api/commentaires/"):
            return self.envoie(200, commentaires(self.nom_projet(chemin_, "/api/commentaires/")))
        if chemin_.startswith("/api/onde/"):
            return self.envoie(200, onde(self.nom_projet(chemin_, "/api/onde/")))
        if chemin_ == "/api/personnes":
            return self.envoie(200, personnes())
        if chemin_ == "/api/mots-personne":
            return self.envoie(200, mots_personne((q.get("dossier") or [""])[0]))
        if chemin_ == "/api/mots":
            return self.envoie(200, mots((q.get("src") or [""])[0]))
        if chemin_ == "/api/jobs":
            with VERROU:
                liste = sorted((j.public() for j in JOBS.values()), key=lambda d: d["cree"], reverse=True)
            return self.envoie(200, [d for d in liste if not d["fini"] or d.get("attente")] + [d for d in liste if d["fini"]][:20])
        if chemin_.startswith("/api/jobs/"):
            job = JOBS.get(chemin_[len("/api/jobs/"):])
            if not job:
                raise Erreur("This task does not exist", 404)
            return self.envoie(200, job.public())
        raise Erreur("Not found", 404)

    def post(self):
        url = urlparse(self.path)
        chemin_, q = unquote(url.path), parse_qs(url.query)
        if READ_ONLY and chemin_ != "/api/montrer":
            raise Erreur("The studio is open read-only: nothing can be changed", 403)
        if chemin_.startswith("/api/projet/"):
            nom = self.nom_projet(chemin_, "/api/projet/")
            if est_final(nom):
                raise Erreur("This mix is final and locked", 403)
            donnees = self.corps_json()
            if not isinstance(donnees, dict) or "clips" not in donnees:
                raise Erreur("This is not a mix project")
            ecrit_json(PROJETS / f"{nom}.json", donnees)
            return self.envoie(200, {"ok": True})
        if chemin_ == "/api/editables":
            c = self.corps_json() or {}
            return self.envoie(200, note_editable(c.get("original"), c.get("editable")))
        if chemin_.startswith("/api/commentaires/"):
            nom = self.nom_projet(chemin_, "/api/commentaires/")
            action = (q.get("action") or ["ajout"])[0]
            if action not in ("ajout", "maj", "suppr"):
                raise Erreur("Unknown action")
            return self.envoie(200, change_commentaires(nom, action, self.corps_json() or {}))
        if chemin_.startswith("/api/rendu/"):
            nom = self.nom_projet(chemin_, "/api/rendu/")
            wav = RENDUS / f"{nom}.wav"
            CACHE.mkdir(parents=True, exist_ok=True)
            tmp = CACHE / f"rendu_{uuid.uuid4().hex[:8]}.wav"
            self.corps_brut_vers(tmp)
            if tmp.read_bytes()[:4] != b"RIFF":
                tmp.unlink()
                raise Erreur("The render is not a WAV file")
            wav.parent.mkdir(parents=True, exist_ok=True)
            tmp.replace(wav)
            son = m4a(wav)
            if q.get("empreinte"):
                ecrit_json(empreinte_rendu(nom), {"empreinte": q["empreinte"][0], "modifs": int((q.get("modifs") or ["0"])[0] or 0),
                                                  "mtime": wav.stat().st_mtime, "date": iso(time.time())})
            return self.envoie(200, {"wav": rel(wav), "m4a": rel(son)})
        if chemin_ == "/api/montrer":
            f = dans_repo(self.corps_json().get("chemin") or "")
            if not f or not f.exists():
                raise Erreur("This file does not exist", 404)
            montre(f)
            return self.envoie(200, {"ok": True})
        if chemin_.startswith("/api/final/"):
            return self.envoie(200, met_en_finale(self.nom_projet(chemin_, "/api/final/")))
        if chemin_.startswith("/api/supprimer/"):
            return self.envoie(200, supprime_mix(self.nom_projet(chemin_, "/api/supprimer/")))
        if chemin_ == "/api/upload":
            dest = (q.get("dest") or [""])[0]
            nom = Path((q.get("nom") or ["sound"])[0]).name
            if dest not in ("musique", "voix"):
                raise Erreur("The destination must be musique or voix")
            CACHE.mkdir(parents=True, exist_ok=True)
            tmp = CACHE / f"upload_{uuid.uuid4().hex[:8]}{Path(nom).suffix.lower()[:6]}"
            try:
                self.corps_brut_vers(tmp)
                base = slug(Path(nom).stem, 80)
                if dest == "musique":
                    sortie, k = MUSIQUE / f"{base}.wav", 2
                    while sortie.exists():
                        sortie, k = MUSIQUE / f"{base}_{k}.wav", k + 1
                else:
                    sortie = nouveaux_enregistrements()[0] / f"up{uuid.uuid4().hex[:9]}__{base}.wav"
                convertit_wav(tmp, sortie)
            finally:
                tmp.unlink(missing_ok=True)
            return self.envoie(200, {"src": rel(sortie)})
        if chemin_ == "/api/pont":
            p = self.corps_json()
            f = dans_repo(p.get("src") or "")
            if not f or not f.is_file() or f.suffix != ".wav":
                raise Erreur("This song file does not exist", 404)
            try:
                args = {"src": rel(f), **{k: float(p[k]) for k in ("bpm", "drop0", "m_boucle", "bpm_hote")},
                        "longueur": int(p.get("longueur", 2)), "mesures_hote": int(p.get("mesures_hote", 8)), "dossier": CFG["bridges"]}
            except (KeyError, TypeError, ValueError):
                raise Erreur("The bridge needs src, bpm, drop0, m_boucle, longueur, mesures_hote and bpm_hote")
            res = derniere_ligne_json(lance(script("studio_tools.py", "bridge", json.dumps(args)), "The loop bridge could not be built"))
            return self.envoie(200, res)
        if chemin_ == "/api/jobs/musique":
            p = self.corps_json()
            if not p.get("lien") and not p.get("src"):
                raise Erreur("Give a link or an uploaded file")
            job = Job("musique", "Adding a song", ["Downloaded", "Tempo and drops", "Voice separated", "Ready"])
            return self.envoie(200, job.lance(job_musique, p.get("lien"), p.get("src")))
        if chemin_ == "/api/jobs/personne":
            p = self.corps_json()
            nom, langue = (p.get("nom") or "").strip(), (p.get("langue") or "en").lower()
            if not nom:
                raise Erreur("Give the person's name")
            if not p.get("lien") and not p.get("src"):
                raise Erreur("Give a link or an uploaded file")
            job = Job("personne", f"Adding {nom}", ["Downloaded", "Every word written out", "Who speaks when",
                                                    "Cutting clean phrases", "Checking each phrase by listening back"])
            return self.envoie(200, job.lance(job_personne, nom, p.get("lien"), p.get("src"), langue))
        if chemin_ == "/api/jobs/mots":
            dossier = self.corps_json().get("dossier") or ""
            mots_personne(dossier)
            job = Job("mots", "Reading every word", ["Every word written out"], dossier=dossier)
            return self.envoie(200, job.lance(job_mots, dossier))
        if chemin_ == "/api/jobs/rendu":
            nom = self.corps_json().get("nom") or ""
            if not NOM_PROJET.match(nom) or not (PROJETS / f"{nom}.json").exists():
                raise Erreur("This mix does not exist", 404)
            job = Job("rendu", f"Rendering {nom}", ["Rendering", "m4a ready"])
            return self.envoie(200, job.lance(job_rendu, nom))
        if m := re.match(r"^/api/personnes/([^/]+)/(voix|phrases)$", chemin_):
            dossier, quoi = m.groups()
            p = self.corps_json()
            if quoi == "voix":
                try:
                    return self.envoie(200, choisit_voix(dossier, int(p.get("voix"))))
                except (TypeError, ValueError):
                    raise Erreur("Choose a voice")
            return self.envoie(200, statut_phrase(dossier, p.get("src") or "", p.get("statut")))
        raise Erreur("Not found", 404)

    def log_message(self, *args):
        pass


def port_libre(port):
    for p in range(port, port + 20):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    sys.exit(f"No free port between {port} and {port + 19}")


def main():
    global READ_ONLY
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", help="the mixes folder (created if missing)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--read-only", action="store_true", help="refuse every change (inspect a folder safely)")
    a = ap.parse_args()
    READ_ONLY = a.read_only
    configure(a.folder)
    if not READ_ONLY:
        ROOT.mkdir(parents=True, exist_ok=True)
        for d in (PROJETS, JOBS_DIR, MUSIQUE):
            d.mkdir(parents=True, exist_ok=True)
    elif not ROOT.is_dir():
        sys.exit(f"{ROOT} does not exist")
    if not shutil.which("uv"):
        print("Warning: uv is not in the PATH, adding songs and people will fail. Start the studio from a terminal where uv works.")
    recharge_jobs()
    port = port_libre(a.port)
    url = f"http://localhost:{port}"
    print(f"DJ Mix Studio: {url}   (folder: {ROOT}{', read-only' if READ_ONLY else ''}; Ctrl+C to stop)", flush=True)
    if not a.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

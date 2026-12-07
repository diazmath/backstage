# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = [
#   "demucs>=4.0.1",
#   "yt-dlp[default]",
#   "soundfile",
#   "numpy",
#   "librosa>=0.10",
#   "mlx-whisper; sys_platform == 'darwin' and platform_machine == 'arm64'",
#   "faster-whisper; sys_platform != 'darwin' or platform_machine != 'arm64'",
# ]
# ///
"""Prepares a song for karaoke, 100 % locally.

  1. song (yt-dlp link or video / audio file) -> media/original.wav (trimmed to --start / --end)
  2. Demucs htdemucs_ft -> media/fond.wav (instrumental) and media/voix.wav (guide vocal)
  3. Whisper (word timestamps) on the non-silent parts of the vocal, hallucinations removed
  4. tempo and beats (librosa), song parts (intro / verse / chorus / break / outro),
     keywords for the small objects, generated backgrounds -> projet.json, read by studio.py and render.py

Usage (macOS, Windows, Linux):
  uv run --python 3.11 prepare.py SONG_OR_LINK [--root FOLDER] [--out FOLDER]
                                  [--start 0:30] [--end 1:15] [--language en] [--model turbo]
  uv run --python 3.11 prepare.py --steps parts PROJECT    # redo only tempo + parts
"""
from __future__ import annotations

import argparse
import difflib
import json
import platform
import random
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bg_generator  # noqa: E402
from keywords import objet_du_mot  # noqa: E402

SR = 44100
APPLE_SILICON = sys.platform == "darwin" and platform.machine() == "arm64"


# Plain sentences read by the studio ("[karaoke] erreur : …") and shown as is in the site
LIEN = "This link has no video or sound we can use."
PAS_AUDIO = "This file isn't audio or video."
DEBUT_FIN = "The start must be before the end."
DEBUT_APRES = "The start is after the end of the song."
INTROUVABLE = "We can't find this file."
NODE = "To read YouTube links, install Node.js (nodejs.org), then try again."
GENERIQUE = "Something went wrong while preparing this song."


def log(msg: str) -> None:
    print(f"[karaoke] {msg}", flush=True)


def echouer(phrase: str, details: str = "") -> None:
    """Stops the preparation with a plain sentence (technical detail printed just before, for "Details")."""
    if details:
        print(details.rstrip(), flush=True)
    log(f"erreur : {phrase}")
    sys.exit(1)


def etape(n: int, msg: str) -> None:
    """Line read by the studio for the progress bar (4 steps). The "étape N/4" format is parsed: keep it."""
    log(f"étape {n}/4 : {msg}")


def ffmpeg(*args: str) -> None:
    if not shutil.which("ffmpeg"):
        echouer("ffmpeg is missing: install it (macOS `brew install ffmpeg`, Windows `winget install ffmpeg`, "
                "Linux `sudo apt install ffmpeg`), then try again.")
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *args], check=True)


def duree_du_son(source: Path) -> float | None:
    """Audio duration of the file (ffprobe); stops with a plain sentence if it has no audio."""
    if not shutil.which("ffprobe"):
        return None
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
                        "stream=codec_type:format=duration", "-of", "json", str(source)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        info = json.loads(r.stdout or "{}")
    except ValueError:
        info = {}
    if r.returncode != 0 or not info.get("streams"):
        echouer(PAS_AUDIO, r.stderr)
    try:
        return float(info.get("format", {}).get("duration"))
    except (TypeError, ValueError):
        return None


def temps(txt: str | None) -> float | None:
    """'90', '1:30', '01:02:03.5' -> seconds."""
    if not txt:
        return None
    s = 0.0
    try:
        for part in str(txt).split(":"):
            s = s * 60 + float(part)
    except ValueError:
        echouer("Start and end look like 1:30 or 90.")
    return s


def slug(txt: str) -> str:
    txt = unicodedata.normalize("NFKD", txt).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-zA-Z0-9]+", "-", txt).strip("-").lower()[:60] or "chanson"


def device() -> str:
    import torch
    if torch.cuda.is_available():
        return "cuda"
    if torch.backends.mps.is_available():
        return "mps"
    return "cpu"


# ---------------------------------------------------------------- 1. link -> file
def telecharger(url: str) -> tuple[Path, dict]:
    """YouTube, SoundCloud, Vimeo… via yt-dlp (audio only). YouTube needs a JS runtime (node or deno).
    File named after the video id (never any characters Windows dislikes)."""
    dossier = Path.home() / ".cache" / "karaoke" / "telechargements"
    dossier.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "-m", "yt_dlp", "-f", "ba/b", "-x", "--audio-format", "wav",
           "--no-playlist", "-o", str(dossier / "%(id)s.%(ext)s"),
           "--print", "after_move:filepath", "--print", "after_move:KARAOKE_INFO\t%(artist,uploader)s\t%(track,title)s",
           "--progress", "--newline"]
    js = next((x for x in ("deno", "node", "bun") if shutil.which(x)), None)
    if js:
        cmd += ["--js-runtimes", js]
    log(f"downloading {url}")
    proc = subprocess.Popen([*cmd, url], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", errors="replace")
    chemin, sortie, info = None, [], {}
    for ligne in proc.stdout:
        ligne = ligne.rstrip()
        sortie.append(ligne)
        if m := re.search(r"\[download\]\s+(\d+(?:\.\d+)?)%", ligne):
            print(f"téléchargement {float(m.group(1)):.0f}%|", flush=True)
        elif ligne.startswith("KARAOKE_INFO\t"):
            _, artiste, titre = (ligne.split("\t") + ["", ""])[:3]
            info = {"artiste": "" if artiste in ("NA", "None") else re.sub(r"\s*(VEVO| - Topic)$", "", artiste),
                    "titre": titre}
        elif ligne and Path(ligne).suffix == ".wav" and Path(ligne).exists():
            chemin = Path(ligne)
    if proc.wait() or not chemin:
        brut = "\n".join(sortie[-15:])
        if re.search(r"youtu\.?be", url, re.I) and not js:
            echouer(NODE, brut)
        if re.search(r"JavaScript runtime|--js-runtimes|n challenge", brut, re.I):
            echouer(NODE if not js else GENERIQUE, brut)
        if re.search(r"Unsupported URL|not a valid URL|No video formats found|Unable to extract|Video unavailable|"
                     r"HTTP Error 4\d\d|Requested format is not available|Unable to download webpage|"
                     r"Failed to resolve|nodename nor servname|Name or service not known|getaddrinfo", brut, re.I):
            echouer(LIEN, brut)
        echouer(GENERIQUE, brut)
    return chemin, info


BRUIT = r"official|video|audio|lyrics?|visuali[sz]er|clip|hd|4k|hq|m/?v"


def titre_artiste(nom: str) -> tuple[str, str]:
    """File name or video title -> (title, artist), best effort.
    "Rihanna_-_Diamonds_Lyric_Video__1WifEFI6eK8" -> ("Diamonds", "Rihanna"); keeps "ft." / "feat."."""
    nom = re.sub(r"__[\w-]{11}$|\s*\[[\w-]{6,}\]$", "", nom.strip())  # YouTube id
    nom = re.sub(r"_+", " ", nom)
    nom = re.sub(r"\s*[｜|].*$", "", nom)  # "Title (Visualizer) ｜ Album": drop the album
    nom = re.sub(r"\s*[\(\[][^)\]]*\b(" + BRUIT + r")\b[^)\]]*[\)\]]", "", nom, flags=re.I)
    nom = re.sub(r"\b(ft|feat)\b\.?(?=\s)", lambda x: x.group(1) + ".", nom, flags=re.I)
    nom = re.sub(r"\s+", " ", nom).strip(" -–")
    artiste = ""
    if m := re.match(r"(.+?)\s+[-–]\s+(.+)$", nom):
        artiste, nom = m.group(1).strip(), m.group(2).strip(" -–")
    # "Diamonds Lyric Video", "Un Ratito 360 Visualizer Album": drop the tail, except a following "ft. …"
    # (never the first word of the title: "Video Killed the Radio Star")
    if (m := re.search(r"\b(official\s+)?(music\s+|lyrics?\s+)?(video|audio|visuali[sz]er|clip)\b", nom, re.I)) and m.start() > 0:
        reste = re.search(r"\b(ft|feat)\.\s.*$", nom[m.end():], re.I)
        nom = (nom[: m.start()] + (" " + reste.group(0) if reste else "")).strip(" -–")
        nom = re.sub(r"\s+", " ", nom)
    return nom, artiste


# ---------------------------------------------------------------- 2. audio + Demucs
def extraire(source: Path, media: Path, debut: float | None, fin: float | None) -> None:
    coupe = []
    if debut is not None:
        coupe += ["-ss", f"{debut:.3f}"]
    if fin is not None:
        coupe += ["-to", f"{fin:.3f}"]
    log("audio -> media/original.wav")
    tmp = media / "original.tmp.wav"
    try:
        ffmpeg(*coupe, "-i", str(source), "-vn", "-ac", "2", "-ar", str(SR), str(tmp))
    except subprocess.CalledProcessError:
        tmp.unlink(missing_ok=True)
        echouer(PAS_AUDIO)
    if not tmp.exists() or sf.info(str(tmp)).frames == 0:
        tmp.unlink(missing_ok=True)
        echouer(DEBUT_APRES if debut else PAS_AUDIO)
    tmp.replace(media / "original.wav")


def separer(media: Path, modele: str) -> None:
    # htdemucs_ft leaves much less vocal in the instrumental than htdemucs
    log(f"separating vocals / music with Demucs {modele} ({device()})")
    import demucs.separate
    tmp = media / "_demucs"
    demucs.separate.main(["-n", modele, "--two-stems", "vocals", "-d", device(),
                          "-o", str(tmp), "--filename", "{stem}.{ext}", str(media / "original.wav")])
    out = tmp / modele
    shutil.move(str(out / "vocals.wav"), media / "voix.wav")
    shutil.move(str(out / "no_vocals.wav"), media / "fond.wav")
    shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------- 3. Whisper
def niveau_voix(voix: Path) -> np.ndarray:
    """Vocal level in 20 ms steps, normalised to its 95th percentile (1 = clear voice)."""
    x, sr = sf.read(str(voix), dtype="float32", always_2d=True)
    x = x.mean(1)
    pas = int(sr * 0.02)
    n = len(x) // pas
    niv = np.sqrt((x[: n * pas].reshape(n, pas) ** 2).mean(1) + 1e-12)
    niv = np.convolve(niv, np.ones(3) / 3, mode="same")
    return niv / max(float(np.percentile(niv, 95)), 1e-6)


def zones_de_chant(voix: Path) -> list[list[float]]:
    """Zones where the isolated vocal isn't silent: Whisper only transcribes there."""
    niv = niveau_voix(voix)
    db = 20 * np.log10(niv + 1e-9)
    actif = db > -26
    zones: list[list[float]] = []
    debut = None
    for i, v in enumerate(np.append(actif, False)):
        if v and debut is None:
            debut = i * 0.02
        elif not v and debut is not None:
            if zones and debut - zones[-1][1] < 1.0:
                zones[-1][1] = i * 0.02
            else:
                zones.append([debut, i * 0.02])
            debut = None
    duree = len(niv) * 0.02
    return [[max(0.0, a - 0.3), min(duree, b + 0.3)] for a, b in zones if b - a > 0.3]


def transcrire(voix: Path, langue: str | None, modele: str) -> tuple[list[dict], str | None]:
    """Segments [{words:[{w, s, e, p}], logprob, silence, text}] + detected language."""
    segments, langue_vue = [], langue
    zones = zones_de_chant(voix)
    if not zones:
        return [], langue
    if APPLE_SILICON:
        import mlx_whisper
        repo = {"turbo": "mlx-community/whisper-large-v3-turbo",
                "large": "mlx-community/whisper-large-v3-mlx"}.get(modele, modele)
        log(f"transcribing with mlx-whisper ({repo})")
        res = mlx_whisper.transcribe(str(voix), path_or_hf_repo=repo, language=langue, word_timestamps=True,
                                     condition_on_previous_text=False, clip_timestamps=[t for z in zones for t in z])
        langue_vue = res.get("language") or langue
        for seg in res["segments"]:
            mots = [{"w": m["word"], "s": float(m["start"]), "e": float(m["end"]), "p": float(m.get("probability", 1))}
                    for m in seg.get("words", []) if m["word"].strip()]
            if mots:
                segments.append({"words": mots, "logprob": seg.get("avg_logprob", 0), "text": seg.get("text", ""),
                                 "silence": seg.get("no_speech_prob", 0)})
    else:
        from faster_whisper import WhisperModel
        nom = {"turbo": "large-v3-turbo", "large": "large-v3"}.get(modele, modele)
        dev = "cuda" if device() == "cuda" else "cpu"
        log(f"transcribing with faster-whisper ({nom}, {dev})")
        model = WhisperModel(nom, device=dev, compute_type="float16" if dev == "cuda" else "int8")
        segs, info = model.transcribe(str(voix), language=langue, word_timestamps=True, vad_filter=False,
                                      condition_on_previous_text=False,
                                      clip_timestamps=[t for z in zones for t in z])
        langue_vue = info.language
        for seg in segs:
            mots = [{"w": m.word, "s": m.start, "e": m.end, "p": m.probability}
                    for m in (seg.words or []) if m.word.strip()]
            if mots:
                segments.append({"words": mots, "logprob": seg.avg_logprob, "text": seg.text,
                                 "silence": seg.no_speech_prob})
    return segments, langue_vue


# Phrases Whisper "hears" in music or silence (YouTube subtitle credits…)
HALLUCINATIONS = re.compile(
    r"sous-?titr|amara\.org|abonnez|merci d.avoir regard|thanks? for watching|subtitles by|subt[ií]tulos|"
    r"suscr[ií]b|subscribe|www\.|\.com|♪|^\W*(merci|thank you|you|music|musique|música)\W*$", re.I)


def filtrer(segments: list[dict]) -> list[dict]:
    garde = []
    for seg in segments:
        texte = "".join(m["w"] for m in seg["words"]).strip()
        if HALLUCINATIONS.search(texte) or not re.search(r"\w", texte):
            continue
        if seg.get("logprob", 0) < -1.5:
            continue
        if seg.get("silence", 0) > 0.6 and seg.get("logprob", 0) < -0.7:
            continue
        garde.append(seg)
    if len(garde) < len(segments):
        log(f"{len(segments) - len(garde)} segment(s) dropped (Whisper hallucinations on the music)")
    return garde


def montee(niveau: np.ndarray, d: float, f: float) -> float:
    """Moment the voice really starts within word [d, f]: Whisper often starts a word
    in the silence or in the tail of the previous note."""
    i0, i1 = int(d / 0.02), max(int(f / 0.02), int(d / 0.02) + 1)
    tranche = niveau[i0:i1]
    if len(tranche) == 0:
        return d
    if tranche[:2].max() < 0.08:
        fort = np.nonzero(tranche > 0.08)[0]
        return (i0 + fort[0]) * 0.02 if len(fort) else d
    return d


def mots_propres(segments: list[dict], niveau: np.ndarray) -> list[dict]:
    """Timed words, rejoined ("j" + "'ai"), realigned on the vocal; words "heard" during a
    vocal silence are dropped (made up)."""
    mots, jetes = [], 0
    for n_seg, seg in enumerate(segments):
        for m in seg["words"]:
            w, d, f = m["w"].strip(), float(m["s"]), float(m["e"])
            if not re.search(r"\w", w):
                if mots and mots[-1]["seg"] == n_seg:
                    mots[-1]["w"] += w
                continue
            if mots and mots[-1]["seg"] == n_seg and (w[0] in "'’-" or mots[-1]["w"][-1] in "'’"):
                mots[-1]["w"] += w
                mots[-1]["e"] = round(max(f, mots[-1]["e"]), 3)
                continue
            i0, i1 = int(d / 0.02), max(int(f / 0.02), int(d / 0.02) + 1)
            tranche = niveau[i0:i1]
            if len(tranche) == 0 or tranche.max() < 0.08:
                jetes += 1
                continue
            d = min(max(d, montee(niveau, d, f)), f - 0.05)
            plafond = 0.35 + 0.15 * len(w)  # a held word stays lit, but doesn't start seconds too early
            d = max(d, f - max(plafond, 1.6))
            mots.append({"w": w, "s": round(d, 3), "e": round(max(f, d + 0.08), 3),
                         "p": round(float(m.get("p", 1)), 2), "seg": n_seg})
    if jetes:
        log(f"{jetes} word(s) dropped (heard during a vocal silence)")
    return mots


LONGUEUR_LIGNE = 42  # max characters on a karaoke line (it is shown very large)


def couper_lignes(mots: list[dict]) -> list[list[dict]]:
    """Lines: Whisper phrases split at breaths, then halved while too long
    (at the widest gap between words, near the middle, preferably after a comma)."""
    long = lambda l: sum(len(x["w"]) + 1 for x in l) - 1

    def coupe(l):
        if long(l) <= LONGUEUR_LIGNE or len(l) < 2:
            return [l]

        def note(j):
            gauche = long(l[:j]) / long(l)
            return (2 * min(l[j]["s"] - l[j - 1]["e"], 1.0) + (0.6 if l[j - 1]["w"][-1] in ",.!?;:" else 0)
                    + (0.4 if l[j]["w"][0].isupper() and l[j]["w"] != "I" else 0) - 1.6 * abs(gauche - 0.5))
        j = max(range(1, len(l)), key=note)
        return coupe(l[:j]) + coupe(l[j:])

    groupes: list[list[dict]] = []
    for m in mots:
        g = groupes[-1] if groupes else None
        if g and m["s"] - g[-1]["e"] <= 0.9 and not re.search(r"[.!?…]$", g[-1]["w"]) and m["seg"] == g[-1]["seg"]:
            g.append(m)
        else:
            groupes.append([m])
    lignes: list[list[dict]] = []
    for g in groupes:
        for l in coupe(g):
            if lignes and long(l) <= 8 and l[0]["s"] - lignes[-1][-1]["e"] < 0.4 and long(lignes[-1]) + long(l) <= LONGUEUR_LIGNE + 6:
                lignes[-1] += l  # a lone short word joins the previous line
            else:
                lignes.append(l)
    # Whisper loop: the same line more than 3 times in a row over an almost absent vocal
    propres = []
    for l in lignes:
        texte = " ".join(m["w"] for m in l).lower()
        if sum(1 for x in propres[-3:] if " ".join(m["w"] for m in x).lower() == texte) >= 3:
            continue
        propres.append(l)
    return propres


# ---------------------------------------------------------------- 4. tempo, beats, parts
def tempo_et_temps(fond: Path) -> tuple[float, list[float]]:
    import librosa
    y, sr = librosa.load(str(fond), sr=22050, mono=True)
    tempo, cadres = librosa.beat.beat_track(y=y, sr=sr, units="frames", tightness=120)
    tempo = float(np.atleast_1d(tempo)[0])
    temps_ = librosa.frames_to_time(cadres, sr=sr).tolist()
    while tempo and tempo < 75:
        tempo *= 2
    while tempo > 175:
        tempo /= 2
    duree = len(y) / sr
    if len(temps_) < 4:  # no clear beat: a regular grid at the detected tempo (or 100)
        tempo = tempo or 100.0
        temps_ = list(np.arange(0, duree, 60 / tempo))
    else:  # extend the grid at tempo before the first detected beat and after the last (quiet intro, ending)
        periode = float(np.median(np.diff(temps_)))
        avant = list(np.arange(temps_[0] - periode, -0.01, -periode))[::-1]
        apres = list(np.arange(temps_[-1] + periode, duree, periode))
        temps_ = avant + temps_ + apres
    return round(tempo, 1), [round(t, 3) for t in temps_]


def normal(txt: str) -> str:
    txt = unicodedata.normalize("NFKD", txt.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9 ]+", "", txt).strip()


def energie_par_seconde(fond: Path) -> np.ndarray:
    x, sr = sf.read(str(fond), dtype="float32", always_2d=True)
    x = x.mean(1)
    n = len(x) // sr
    if n == 0:
        return np.zeros(1)
    return np.sqrt((x[: n * sr].reshape(n, sr) ** 2).mean(1) + 1e-12)


def caler(t: float, temps_: list[float], avant: bool = True) -> float:
    """The beat closest to t, preferably just before."""
    if not temps_:
        return t
    arr = np.array(temps_)
    if avant:
        ok = arr[arr <= t + 0.05]
        if len(ok) and t - ok[-1] < 1.2:
            return float(ok[-1])
    return float(arr[np.argmin(np.abs(arr - t))])


def parties(lignes: list[dict], duree: float, temps_: list[float], energie: np.ndarray) -> list[dict]:
    """Simple split: intro (before the singing), outro (after), instrumental breaks, and sections of lines
    in between. A line that comes back elsewhere in the song (nearly identical text) is a chorus line;
    runs of chorus lines form the choruses, the rest the verses.
    Without repetition, the loudest section becomes the chorus."""
    if not lignes:
        return [{"id": "s1", "genre": "intro", "nom": "Instrumental", "debut": 0.0, "fin": round(duree, 3)}]
    textes = [normal(l["texte"]) for l in lignes]
    repete = []
    for i, t in enumerate(textes):
        r = any(j != i and abs(i - j) > 0 and difflib.SequenceMatcher(None, t, u).ratio() > 0.72
                for j, u in enumerate(textes) if len(t) > 3)
        repete.append(r)
    # smoothing: a line follows its two neighbours when they agree ("Fire away / Ricochet /
    # Fire away" is one chorus)
    repete = [repete[i] if not (0 < i < len(repete) - 1 and repete[i - 1] == repete[i + 1]) else repete[i - 1]
              for i in range(len(repete))]
    # sections: split on a pause longer than 2 bars or a chorus <-> verse change
    periode = 60 / max(60.0, (len(temps_) - 1) / max(temps_[-1] - temps_[0], 1e-3) * 60) if len(temps_) > 2 else 0.5
    pause = max(4.0, 8 * periode)
    sections, courante = [], None
    for i, l in enumerate(lignes):
        if (courante is None or l["debut"] - lignes[i - 1]["fin"] > pause or courante["refrain"] != repete[i]
                or l["debut"] - courante["debut"] > 40):
            courante = {"refrain": repete[i], "lignes": [i], "debut": l["debut"]}
            sections.append(courante)
        else:
            courante["lignes"].append(i)
    # a one-line "chorus" in the middle of a verse is a verse
    for k, s in enumerate(sections):
        if s["refrain"] and len(s["lignes"]) == 1 and len(sections) > 2:
            s["refrain"] = False
    if not any(s["refrain"] for s in sections) and len(sections) > 1:
        fort = max(sections, key=lambda s: energie[int(lignes[s["lignes"][0]]["debut"]):
                                                   max(int(lignes[s["lignes"][-1]]["fin"]), int(lignes[s["lignes"][0]]["debut"]) + 1)].mean()
                   if len(energie) else 0)
        fort["refrain"] = True
    # merge neighbouring sections of the same kind with no pause between them
    fusion = []
    for s in sections:
        if fusion and fusion[-1]["refrain"] == s["refrain"] and lignes[s["lignes"][0]]["debut"] - lignes[fusion[-1]["lignes"][-1]]["fin"] <= pause \
                and lignes[s["lignes"][-1]]["fin"] - fusion[-1]["debut"] <= 50:
            fusion[-1]["lignes"] += s["lignes"]
        else:
            fusion.append(s)
    out: list[dict] = []
    t0 = lignes[0]["debut"]
    if t0 > 3:
        out.append({"genre": "intro", "debut": 0.0})
    for k, s in enumerate(fusion):
        debut = lignes[s["lignes"][0]]["debut"]
        if out and out[-1]["genre"] != "intro" and k > 0:
            fin_prec = lignes[fusion[k - 1]["lignes"][-1]]["fin"]
            if debut - fin_prec > pause + 2:
                out.append({"genre": "pont", "debut": fin_prec + 0.6})
        out.append({"genre": "refrain" if s["refrain"] else "couplet", "debut": debut})
    fin_chant = lignes[-1]["fin"]
    if duree - fin_chant > 4:
        out.append({"genre": "outro", "debut": fin_chant + 0.8})
    # boundaries snapped to beats, slightly before the first line of each part
    for p in out:
        if p["debut"] > 0:
            voulu = max(0.0, p["debut"] - 0.35)
            cale = caler(voulu, temps_)
            p["debut"] = round(cale if cale <= p["debut"] - 0.15 else voulu, 3)  # never after the first word
    out[0]["debut"] = 0.0
    propres = []
    for p in out:
        if propres and p["debut"] - propres[-1]["debut"] < 2.0:
            if p["genre"] == "refrain":
                propres[-1]["genre"] = "refrain"
            continue
        propres.append(p)
    noms = {"intro": "Intro", "couplet": "Verse", "refrain": "Chorus", "pont": "Break", "outro": "Outro"}
    compte: dict[str, int] = {}
    for i, p in enumerate(propres):
        p["id"] = f"s{i + 1}"
        p["fin"] = round(propres[i + 1]["debut"] if i + 1 < len(propres) else duree, 3)
        compte[p["genre"]] = compte.get(p["genre"], 0) + 1
        p["nom"] = noms[p["genre"]] + (f" {compte[p['genre']]}" if p["genre"] == "couplet" else "")
    return [{k: p[k] for k in ("id", "genre", "nom", "debut", "fin")} for p in propres]


def keywords(lignes: list[dict]) -> list[dict]:
    """Sung words that drop a small object (table in keywords.py)."""
    sortie = []
    for l in lignes:
        for m in l["mots"]:
            objet = objet_du_mot(m["w"])
            if objet:
                sortie.append({"t": m["s"], "mot": m["w"], "objet": objet, "ligne": l["id"]})
    return sortie


def pret(projet: Path, data: dict) -> None:
    tmp = projet / "projet.json.tmp"
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(projet / "projet.json")


# ---------------------------------------------------------------- main
def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("chanson", help="file (video or audio), link (YouTube…), or existing project with --steps")
    p.add_argument("--root", "--racine", dest="racine", metavar="FOLDER", type=Path, help="folder holding the songs (default: ./karaoke)")
    p.add_argument("--out", "--sortie", dest="sortie", metavar="FOLDER", type=Path, help="song folder (default: <root>/<title>)")
    p.add_argument("--start", "--debut", dest="debut", metavar="TIME", help="start of the excerpt (e.g. 0:30)")
    p.add_argument("--end", "--fin", dest="fin", metavar="TIME", help="end of the excerpt (e.g. 1:15)")
    p.add_argument("--language", "--langue", dest="langue", metavar="LANG", default=None, help="fr, en, es… (default: auto-detect)")
    p.add_argument("--model", "--modele", dest="modele", metavar="MODEL", default="turbo", help="turbo (fast) or large (more accurate)")
    p.add_argument("--separation", default="htdemucs_ft", help="htdemucs_ft (best, default) or htdemucs (4x faster)")
    p.add_argument("--title", "--titre", dest="titre", metavar="TITLE", help="displayed title (default: from the file name)")
    p.add_argument("--artist", "--artiste", dest="artiste", metavar="ARTIST", help="displayed artist")
    p.add_argument("--steps", "--etapes", dest="etapes", metavar="STEPS", default="son,demucs,whisper,parties",
                   help="redo only some steps of an existing project (audio, demucs, whisper, parts), e.g. --steps parts")
    a = p.parse_args()
    etapes = {{"audio": "son", "parts": "parties"}.get(e, e) for e in a.etapes.split(",")}  # English step names accepted

    existant = Path(a.chanson).expanduser()
    lien, deja_coupe = None, False
    if (existant / "projet.json").exists():
        # song already prepared: redo it in its folder (title, artist, pinned backgrounds, guide vocal kept)
        projet = existant.resolve()
        ancien = json.loads((projet / "projet.json").read_text(encoding="utf-8"))
        nom = ancien.get("titre", projet.name)
        lien = ancien.get("lien")
        source = Path(ancien.get("source") or projet / "media" / "original.wav")
        source_gardee = str(source)
        extrait = ancien.get("extrait") or {}
        if "son" in etapes:
            etape(1, "get the song")
            if not source.is_file() and lien:
                source, _ = telecharger(lien)
                source_gardee = str(source)
            elif not source.is_file():  # original file deleted: start again from the already trimmed audio
                if not (projet / "media" / "original.wav").is_file():
                    echouer(INTROUVABLE, f"fichier introuvable : {source}")
                source = projet / "media" / "_source.wav"
                shutil.copy2(projet / "media" / "original.wav", source)
                log("the original file no longer exists: starting again from media/original.wav (already trimmed)")
                extrait, deja_coupe = {}, True
            if a.debut is None and a.fin is None and extrait:  # same excerpt as before
                a.debut, a.fin = extrait.get("debut"), extrait.get("fin")
    else:
        ancien = {}
        etape(1, "get the song")
        if re.match(r"https?://", a.chanson):
            lien = a.chanson
            source, info = telecharger(a.chanson)
        else:
            source, info = Path(a.chanson).expanduser().resolve(), {}
        if not source.exists():
            echouer(INTROUVABLE, f"fichier introuvable : {source}")
        if not source.is_file():
            echouer(PAS_AUDIO, f"not a file: {source}")
        source_gardee = str(source)
        titre, artiste = titre_artiste(source.stem)
        if info.get("titre"):
            titre, artiste2 = titre_artiste(info["titre"])
            artiste = artiste2 or info.get("artiste") or artiste
        titre, artiste = a.titre or titre or source.stem, a.artiste or artiste
        nom = titre
        projet = (a.sortie or (a.racine or Path.cwd() / "karaoke") / slug(f"{titre}")).expanduser().resolve()
        if projet.exists() and (projet / "projet.json").exists() and not a.sortie:
            k = 2
            while (projet.parent / f"{projet.name}-{k}").exists():
                k += 1
            projet = projet.parent / f"{projet.name}-{k}"
        ancien = {"titre": titre, "artiste": artiste}
    debut, fin = temps(None if a.debut is None else str(a.debut)), temps(None if a.fin is None else str(a.fin))
    if "son" in etapes:
        if debut is not None and fin is not None and debut >= fin:
            echouer(DEBUT_FIN)
        longueur = duree_du_son(source)
        if longueur and debut is not None and debut >= longueur:
            echouer(DEBUT_APRES, f"start {debut:.1f} s, song is {longueur:.1f} s long")
    log(f"titre : {nom}")  # parsed by the studio: keep the format
    log(f"dossier : {projet.name}")  # parsed by the studio (this folder must not go to the trash): keep the format
    media = projet / "media"
    media.mkdir(parents=True, exist_ok=True)

    if "son" in etapes:
        extraire(source, media, debut, fin)
        (media / "_source.wav").unlink(missing_ok=True)
    if "demucs" in etapes:
        etape(2, "remove the voice")
        separer(media, a.separation)

    cache = projet / "transcription.json"
    langue = a.langue
    if "whisper" in etapes or not cache.exists():
        etape(3, "write out the lyrics")
        segments, langue = transcrire(media / "voix.wav", a.langue, a.modele)
        cache.write_text(json.dumps({"langue": langue, "segments": segments}, ensure_ascii=False), encoding="utf-8")
    lu = json.loads(cache.read_text(encoding="utf-8"))
    langue = langue or lu.get("langue")

    etape(4, "time every word and find the beat")
    niveau = niveau_voix(media / "voix.wav")
    if "whisper" in etapes or not ancien.get("lignes"):
        mots = mots_propres(filtrer(lu["segments"]), niveau)
        lignes = [{"id": f"l{i + 1}", "debut": l[0]["s"], "fin": l[-1]["e"], "texte": " ".join(m["w"] for m in l),
                   "mots": [{k: m[k] for k in ("w", "s", "e", "p")} for m in l]}
                  for i, l in enumerate(couper_lignes(mots))]
    else:
        lignes = ancien["lignes"]  # lines corrected in the studio: kept
    log(f"{len(lignes)} lines")
    if not lignes:
        log("no vocal found: the song looks instrumental")
    log("tempo and beats (librosa)")
    tempo, temps_ = tempo_et_temps(media / "fond.wav")
    log(f"tempo {tempo:.0f} BPM")
    duree = sf.info(str(media / "fond.wav")).duration
    decoupe = parties(lignes, duree, temps_, energie_par_seconde(media / "fond.wav"))
    log("parts: " + ", ".join(f"{s['nom']} {s['debut']:.0f}s" for s in decoupe))

    data = {
        "titre": ancien.get("titre") or nom,
        "artiste": ancien.get("artiste", ""),
        "source": source_gardee,
        **({"lien": lien} if lien else {}),
        "extrait": ({"debut": debut, "fin": fin} if "son" in etapes and not (deja_coupe and debut is None and fin is None)
                    else ancien.get("extrait", {})),
        "duree": round(duree, 3),
        "langue": langue,
        "tempo": tempo,
        "temps": temps_,
        "parties": decoupe,
        "lignes": lignes,
        "objets": keywords(lignes),
        "guide": ancien.get("guide", 0.2),
        "sans_voix": not lignes,  # no line found: the studio doesn't add it to the night by default
    }
    bg_generator.charger_theme(projet.parent)  # <songs folder>/theme/theme.json, if any
    look = ancien.get("look")
    if look and look.get("fonds"):
        garder = {g: f for g, f in look["fonds"].items() if f.get("epingle")}
        garder = {g: f for g, f in garder.items() if not g.startswith("_")}
        look["fonds"] = bg_generator.generer_look(decoupe, tempo, look.get("graine", 1), garder, look.get("unique"),
                                                look["fonds"].get("_unique"), couleurs=look.get("couleurs", "mix"))
        data["look"] = bg_generator.marquer(look)
    else:
        data["look"] = bg_generator.look_par_defaut(data, random.randrange(1, 10**6))
    pret(projet, data)
    log(f"project ready: {projet}")
    print(json.dumps({"projet": str(projet), "lignes": len(lignes), "tempo": tempo, "parties": len(decoupe),
                      "sans_voix": not lignes}))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception:  # noqa: BLE001 — the traceback for "Details", a plain sentence for the site
        import traceback
        traceback.print_exc(file=sys.stdout)
        log(f"erreur : {GENERIQUE}")
        sys.exit(1)

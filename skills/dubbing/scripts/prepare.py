# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = [
#   "demucs>=4.0.1",
#   "yt-dlp[default]",
#   "soundfile",
#   "numpy",
#   "scikit-learn",
#   "speechbrain>=1.0",
#   "torch<2.9",  # silero-vad loads its model with torch.jit.load, gone from recent versions
#   "torchaudio<2.9",
#   "silero-vad>=5.1",
#   "transformers>=4.40",
#   "mlx-whisper; sys_platform == 'darwin' and platform_machine == 'arm64'",
#   "faster-whisper; sys_platform != 'darwin' or platform_machine != 'arm64'",
# ]
# ///
"""Prepare a dubbing project from a video, 100% locally.

  1. video -> media/video.mp4 (silent H.264, plays in every browser)
  2. Demucs (htdemucs_ft) -> media/fond.wav (music + effects) and media/voix.wav (voices)
  3. Whisper -> lines timed word by word, plus non-word sounds ("hmm", "ah", laughs)
  4. SpeechBrain voice prints (ECAPA) + clustering -> one character per voice
  5. projet.json, read by the dubbing studio (studio.py)

Usage (macOS, Windows, Linux):
  uv run --python 3.11 prepare.py VIDEO_OR_LINK [--output FOLDER] [--start 12:30] [--end 14:00]
                                  [--characters 3] [--language en] [--model turbo]
  uv run --python 3.11 prepare.py --sounds-only PROJECT   # only redo the non-word sounds
"""
from __future__ import annotations

import argparse
import json
import platform
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 44100
COULEURS = ["#ff5d5d", "#4fb3ff", "#ffc93c", "#5ee38b", "#c77dff", "#ff8fd1", "#4ff0e0", "#ff9f43"]
APPLE_SILICON = sys.platform == "darwin" and platform.machine() == "arm64"


def log(msg: str) -> None:
    print(f"[dubbing] {msg}", flush=True)


def ffmpeg(*args: str) -> None:
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg not found. Install it: macOS `brew install ffmpeg`, "
                 "Windows `winget install ffmpeg`, Linux `sudo apt install ffmpeg`.")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


def temps(txt: str | None) -> float | None:
    """'90', '1:30', '01:02:03.5' -> seconds."""
    if not txt:
        return None
    s = 0.0
    for part in txt.split(":"):
        s = s * 60 + float(part)
    return s


def slug(txt: str) -> str:
    txt = unicodedata.normalize("NFKD", txt).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-zA-Z0-9]+", "-", txt).strip("-").lower() or "project"


def device() -> str:
    import torch
    if torch.cuda.is_available():
        return "cuda"
    if torch.backends.mps.is_available():
        return "mps"
    return "cpu"


# ---------------------------------------------------------------- 0. link -> file
def telecharger(url: str) -> Path:
    """YouTube, Vimeo, X… via yt-dlp. YouTube needs a JS runtime (node or deno) when one is available."""
    dossier = Path.home() / ".cache" / "dubbing" / "downloads"
    dossier.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "-m", "yt_dlp", "-f", "bv*[height<=1080]+ba/b", "--merge-output-format", "mp4",
           "--no-playlist", "-o", str(dossier / "%(title).80s [%(id)s].%(ext)s"),
           "--print", "after_move:filepath", "--quiet", "--no-warnings"]
    for js in ("deno", "node", "bun"):
        if shutil.which(js):
            cmd += ["--js-runtimes", js]
            break
    log(f"downloading {url}")
    res = subprocess.run([*cmd, url], capture_output=True, text=True)
    if res.returncode:
        sys.exit(f"download failed:\n{res.stderr[-1500:]}\n"
                 "Tip: install node or deno (YouTube needs one), or download the video by hand.")
    return Path(res.stdout.strip().splitlines()[-1])


# ---------------------------------------------------------------- 1. media
def extraire(video: Path, media: Path, debut: float | None, fin: float | None) -> None:
    coupe = []
    if debut is not None:
        coupe += ["-ss", f"{debut:.3f}"]
    if fin is not None:
        coupe += ["-to", f"{fin:.3f}"]
    log("video -> media/video.mp4 (H.264, no sound)")
    ffmpeg(*coupe, "-i", str(video), "-an", "-sn",
           "-vf", "scale='min(1920,iw)':-2,format=yuv420p",
           # a keyframe every 0.5 s: the browser can seek instantly
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-g", "12", "-keyint_min", "12",
           "-movflags", "+faststart", str(media / "video.mp4"))
    apercu(media)
    log("sound -> media/original.wav")
    ffmpeg(*coupe, "-i", str(video), "-vn", "-ac", "2", "-ar", str(SR),
           str(media / "original.wav"))


def apercu(media: Path) -> None:
    """Light copy for the site: WebM VP8 720p, a keyframe every 0.5 s.
    Chrome on macOS can stay on a black frame after a seek when the video goes through the
    hardware decoder (H.264, and VP9 at 720p). VP8 is always software-decoded, so it seeks
    instantly anywhere. video.mp4 (full quality) is used for the export."""
    log("preview for the site -> media/apercu.webm")
    ffmpeg("-i", str(media / "video.mp4"), "-an", "-vf", "scale=-2:'min(720,ih)'",
           "-c:v", "libvpx", "-crf", "10", "-b:v", "2M", "-g", "12", "-threads", "8",
           "-deadline", "realtime", "-cpu-used", "8", str(media / "apercu.webm"))


# ---------------------------------------------------------------- 2. Demucs
def separer(media: Path, modele: str) -> None:
    # htdemucs_ft (default) leaves much less residual voice in the background than htdemucs,
    # for ~4x the compute; htdemucs stays available for long videos on CPU.
    log(f"separating voices / background with Demucs {modele} ({device()})")
    import demucs.separate
    tmp = media / "_demucs"
    demucs.separate.main([
        "-n", modele, "--two-stems", "vocals", "-d", device(),
        "-o", str(tmp), "--filename", "{stem}.{ext}", str(media / "original.wav"),
    ])
    out = tmp / modele
    shutil.move(str(out / "vocals.wav"), media / "voix.wav")
    shutil.move(str(out / "no_vocals.wav"), media / "fond.wav")
    shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------- 3. Whisper
def zones_de_parole(voix: Path) -> list[list[float]]:
    """Regions where the isolated voice track is not silent. Whisper only transcribes there,
    so it no longer skips the first line after a long musical intro."""
    x, sr = sf.read(str(voix), dtype="float32", always_2d=True)
    x = x.mean(1)
    hop = int(0.02 * sr)
    n = len(x) // hop
    rms = np.sqrt((x[: n * hop].reshape(n, hop) ** 2).mean(1) + 1e-12)
    db = 20 * np.log10(rms)
    actif = db > max(-45.0, float(np.percentile(db, 95)) - 30)
    zones: list[list[float]] = []
    debut = None
    for i, v in enumerate(np.append(actif, False)):
        if v and debut is None:
            debut = i * 0.02
        elif not v and debut is not None:
            if zones and debut - zones[-1][1] < 0.6:
                zones[-1][1] = i * 0.02
            else:
                zones.append([debut, i * 0.02])
            debut = None
    duree = len(x) / sr
    return [[max(0.0, a - 0.25), min(duree, b + 0.25)] for a, b in zones if b - a > 0.2]


def transcrire(voix: Path, langue: str | None, modele: str) -> list[dict]:
    """Returns segments [{words:[{w, s, e}], logprob, silence}]."""
    segments = []
    if APPLE_SILICON:
        import mlx_whisper
        repo = {"turbo": "mlx-community/whisper-large-v3-turbo",
                "large": "mlx-community/whisper-large-v3-mlx"}.get(modele, modele)
        log(f"transcribing with mlx-whisper ({repo})")
        zones = zones_de_parole(voix)
        # No hallucination_silence_threshold: it glues different voices into one sentence.
        res = mlx_whisper.transcribe(
            str(voix), path_or_hf_repo=repo, language=langue, word_timestamps=True,
            condition_on_previous_text=False, clip_timestamps=[t for z in zones for t in z] or "0")
        for seg in res["segments"]:
            mots = [{"w": m["word"], "s": m["start"], "e": m["end"]}
                    for m in seg.get("words", []) if m["word"].strip()]
            if mots:
                segments.append({"words": mots, "logprob": seg.get("avg_logprob", 0),
                                 "silence": seg.get("no_speech_prob", 0), "langue": res.get("language")})
    else:
        from faster_whisper import WhisperModel
        nom = {"turbo": "large-v3-turbo", "large": "large-v3"}.get(modele, modele)
        dev = "cuda" if device() == "cuda" else "cpu"
        log(f"transcribing with faster-whisper ({nom}, {dev})")
        model = WhisperModel(nom, device=dev, compute_type="float16" if dev == "cuda" else "int8")
        segs, info = model.transcribe(str(voix), language=langue, word_timestamps=True,
                                      vad_filter=True, condition_on_previous_text=False)
        for seg in segs:
            mots = [{"w": m.word, "s": m.start, "e": m.end}
                    for m in (seg.words or []) if m.word.strip()]
            if mots:
                segments.append({"words": mots, "logprob": seg.avg_logprob, "silence": seg.no_speech_prob,
                                 "langue": info.language})
    return segments


def whisper_court(modele: str):
    """Transcriber for short clips (16 kHz array) with a text prompt."""
    if APPLE_SILICON:
        import mlx_whisper
        repo = {"turbo": "mlx-community/whisper-large-v3-turbo",
                "large": "mlx-community/whisper-large-v3-mlx"}.get(modele, modele)

        def lire(clip, langue, amorce):
            res = mlx_whisper.transcribe(clip, path_or_hf_repo=repo, language=langue, initial_prompt=amorce,
                                         condition_on_previous_text=False)
            return " ".join(s["text"].strip() for s in res["segments"] if s.get("avg_logprob", 0) > -1.5)
        return lire
    from faster_whisper import WhisperModel
    nom = {"turbo": "large-v3-turbo", "large": "large-v3"}.get(modele, modele)
    dev = "cuda" if device() == "cuda" else "cpu"
    model = WhisperModel(nom, device=dev, compute_type="float16" if dev == "cuda" else "int8")

    def lire(clip, langue, amorce):
        segs, _ = model.transcribe(clip, language=langue, initial_prompt=amorce, vad_filter=False,
                                   condition_on_previous_text=False)
        return " ".join(s.text.strip() for s in segs if s.avg_logprob > -1.5)
    return lire


# Whisper skips sounds that are not words. A prompt full of them shows it we want them.
AMORCES = {
    "fr": "Hmm… Ah ! Oh ! Euh… Ha ha ha ! Aïe ! Pff… Hein ? Ouf ! Oh là là !",
    "en": "Hmm… Ah! Oh! Uh… Ha ha ha! Ouch! Huh? Phew! Whoa!",
}

# Thresholds for the non-word sound search. Deliberately loose: stricter values (Silero 0.5, loud passage
# within 22 dB of the max with a -40 dB floor, 0.2 to 3 s, 160 ms margin) missed many interjections.
SONS_PAROLE = 0.2          # minimum share of the passage that Silero hears as a voice…
SONS_HUMAIN = 0.1          # …or minimum score of a human sound (laugh, scream, sigh…) from the AudioSet tagger
SONS_ECART_DB = 30         # "loud" passage: within 30 dB of the voice track's high level (95th percentile)…
SONS_PLANCHER_DB = -45     # …and above -45 dB
SONS_DUREE_MIN, SONS_DUREE_MAX = 0.1, 6.0  # seconds
SONS_MARGE = 3             # 20 ms frames left free around existing lines (60 ms)
SONS_SOUFFLE = 10          # two breaths less than 10 frames (0.2 s) apart: one sound
SONS_LETTRES_S = 12        # at most 12 letters per second in Whisper's text (otherwise it is making it up)
SONS_MUSIQUE = 0.3         # the tagger is sure it is music or noise (not a voice): drop it

# Sound tagger: AST trained on AudioSet (527 labels), ~350 MB downloaded the first time, then offline.
# It names the sound when Whisper finds no text, and spots music left in the voice track.
# In priority order: AudioSet labels -> text (fr, en).
ETIQUETEUR = "MIT/ast-finetuned-audioset-10-10-0.4593"
SONS_ETIQUETTES = [
    (("Laughter", "Baby laughter", "Giggle", "Snicker", "Belly laugh", "Chuckle, chortle"), "(rire)", "(laughs)"),
    (("Screaming", "Yell", "Shout", "Battle cry", "Children shouting", "Bellow", "Whoop"), "(cri)", "(screams)"),
    (("Sigh",), "(soupir)", "(sighs)"),
    (("Gasp", "Breathing", "Pant", "Wheeze"), "(souffle)", "(breathes)"),
    (("Grunt", "Groan"), "(grognement)", "(grunts)"),
    (("Cough",), "(toux)", "(coughs)"),
    (("Crying, sobbing", "Baby cry, infant cry"), "(pleurs)", "(cries)"),
    (("Whimper", "Wail, moan"), "(gémissement)", "(whimpers)"),
    (("Humming",), "(fredonne)", "(hums)"),
    (("Singing", "Male singing", "Female singing", "Child singing", "Choir", "Rapping", "Yodeling"),
     "(chante)", "(sings)"),
]
# Human voice without a label of its own: never dropped, shown with Whisper's text or "(…)".
VOIX_AUDIOSET = {
    "Speech", "Male speech, man speaking", "Female speech, woman speaking", "Child speech, kid speaking",
    "Conversation", "Narration, monologue", "Babbling", "Speech synthesizer", "Whispering", "Human voice",
    "Sneeze", "Sniff", "Hiccup", "Burping, eructation", "Snoring", "Whistling", "Chant", "Mantra",
    "Human group actions", "Cheering", "Crowd", "Chatter",
}


def etiqueteur():
    """Local AudioSet tagger: 16 kHz clip -> {label: score 0..1} (multi-label)."""
    import torch
    from transformers import ASTFeatureExtractor, ASTForAudioClassification

    extracteur = ASTFeatureExtractor.from_pretrained(ETIQUETEUR)
    modele = ASTForAudioClassification.from_pretrained(ETIQUETEUR).eval()
    noms = modele.config.id2label

    def scores(clip) -> dict[str, float]:
        entree = extracteur(clip, sampling_rate=16000, return_tensors="pt")
        with torch.no_grad():
            p = torch.sigmoid(modele(**entree).logits)[0]
        return {noms[i]: float(v) for i, v in enumerate(p)}
    return scores


def nommer_son(scores: dict[str, float], langue: str) -> tuple[str | None, bool]:
    """(sound text, is music?) from the tagger. text = None: unnamed voice ("(…)")."""
    humains = VOIX_AUDIOSET | {e for t, _, _ in SONS_ETIQUETTES for e in t}
    haut = max(scores, key=scores.get)
    # music, explosion, wind… on top, confident, and almost no voice: music left in the voice track
    musique = (haut not in humains and scores[haut] >= SONS_MUSIQUE
               and max(scores.get(e, 0) for e in humains) < SONS_HUMAIN)
    # the most likely human sound (Gasp 0.44 beats Sigh 0.13)
    score, fr, en = max((max(scores.get(e, 0) for e in etiquettes), fr, en) for etiquettes, fr, en in SONS_ETIQUETTES)
    if score >= SONS_HUMAIN:
        return (fr if langue == "fr" else en), musique
    return None, musique


def trames_voix(x16: np.ndarray) -> np.ndarray:
    """Voice track level (dB) per 20 ms frame."""
    pas = 320
    n = len(x16) // pas
    return 20 * np.log10(np.sqrt((x16[: n * pas].reshape(n, pas) ** 2).mean(1) + 1e-12))


def candidats_sons(x16: np.ndarray, lignes: list[dict]) -> list[tuple[int, int, float]]:
    """Passages where the voice track is loud but no line is placed: (start, end, Silero speech share),
    in 20 ms frames."""
    import torch
    from silero_vad import get_speech_timestamps, load_silero_vad

    db = trames_voix(x16)
    n = len(db)
    fort = db > max(SONS_PLANCHER_DB, float(np.percentile(db, 95)) - SONS_ECART_DB)
    for m in lignes:  # already a line there (with a small margin): leave it alone
        fort[max(0, int(m["start"] / 0.02) - SONS_MARGE): int(m["end"] / 0.02) + SONS_MARGE] = False
    parole = np.zeros(n, bool)
    for t in get_speech_timestamps(torch.from_numpy(x16), load_silero_vad(), sampling_rate=16000,
                                   min_speech_duration_ms=60, return_seconds=True):
        parole[int(t["start"] / 0.02): int(t["end"] / 0.02) + 1] = True

    trous, debut = [], None
    for i, v in enumerate(np.append(fort, False)):
        if v and debut is None:
            debut = i
        elif not v and debut is not None:
            if trous and debut - trous[-1][1] < SONS_SOUFFLE:  # two close breaths: one sound
                trous[-1][1] = i
            else:
                trous.append([debut, i])
            debut = None
    return [(a, b, float(parole[a:b].mean())) for a, b in trous
            if SONS_DUREE_MIN <= (b - a) * 0.02 <= SONS_DUREE_MAX]


def onomatopees(voix: Path, morceaux: list[dict], langue: str | None, modele: str) -> list[dict]:
    """Voice sounds left without text (sighs, screams, laughs, "hmm"): one chunk per sound.

    Looks for passages where the voice track is loud but no word is placed. Keeps those that the Silero
    speech detector or the AudioSet tagger hear as a voice, and drops those the tagger is sure are music
    (some music stays in the voice track). Then asks Whisper again with the prompt; if it finds nothing,
    the tagger names the sound ("(laughs)", "(screams)"…), and as a last resort it shows "(…)"."""
    log("looking for non-word sounds (interjections, laughs, screams…)")
    import torch
    import torchaudio

    x, sr = sf.read(str(voix), dtype="float32", always_2d=True)
    x16 = torchaudio.functional.resample(torch.from_numpy(x.mean(1)), sr, 16000).numpy()
    trous = candidats_sons(x16, morceaux)
    if not trous:
        return []

    if langue not in AMORCES:
        langue = "fr" if langue is None else langue
    amorce = AMORCES.get(langue, AMORCES["en"])
    etiqueter = etiqueteur()
    lire = None  # Whisper is only loaded if there is a sound left to read
    sons, musique = [], 0
    for a, b, part in trous:
        t0, t1 = a * 0.02, b * 0.02
        clip = x16[int(max(0, t0 - 0.15) * 16000): int((t1 + 0.15) * 16000)]
        nom, est_musique = nommer_son(etiqueter(clip), langue)
        if est_musique:
            musique += 1
            continue
        if part < SONS_PAROLE and nom is None:  # neither Silero nor the tagger hears a voice
            continue
        lire = lire or whisper_court(modele)
        texte = re.sub(r"\s+", " ", lire(clip, langue, amorce)).strip()
        # the prompt copied back, a hallucination, or too many letters for the duration
        # (a full sentence in a 0.14 s breath: Whisper is copying a line from the film)
        lettres = len(re.sub(r"(\w)\1+", r"\1", re.sub(r"\W", "", texte)))
        if (not re.search(r"\w", texte) or HALLUCINATIONS.search(texte) or len(texte.split()) > 8
                or (len(texte) >= 12 and texte in amorce) or lettres > SONS_LETTRES_S * (t1 - t0 + 0.3)):
            texte = nom or "(…)"
        sons.append({"start": round(t0, 3), "end": round(t1, 3), "text": texte,
                     "words": [{"w": " " + texte, "s": round(t0, 3), "e": round(t1, 3), "a": 1, "p": 1.0,
                                "seg": -1 - len(sons), "bruit": True}]})
    if musique:
        log(f"{musique} music passage(s) dropped from the voice track")
    log(f"{len(sons)} non-word sound(s) added (interjections, laughs, screams…)")
    return sons


# Phrases Whisper "hears" in music or silence (YouTube subtitle credits).
HALLUCINATIONS = re.compile(
    r"sous-?titr|amara\.org|abonnez-vous|merci d'avoir regard|thanks for watching|subtitles by|"
    r"^\W*(merci|thank you|you)\W*$", re.I)


def filtrer(segments: list[dict]) -> list[dict]:
    garde = []
    for seg in segments:
        texte = "".join(m["w"] for m in seg["words"]).strip()
        if HALLUCINATIONS.search(texte) or not re.search(r"\w", texte):
            continue
        if seg.get("logprob", 0) < -1.5:  # Whisper is guessing a word in noise or music
            continue
        if seg.get("silence", 0) > 0.6 and seg.get("logprob", 0) < -0.7:
            continue
        garde.append(seg)
    if len(garde) < len(segments):
        log(f"{len(segments) - len(garde)} segment(s) dropped (Whisper hallucinations on music)")
    return garde


# ---------------------------------------------------------------- 3b. word-level alignment
def aligner(voix: Path, segments: list[dict], fenetres: list[list[float]] | None = None) -> list[dict]:
    """Snaps every word to the audio by forced alignment (wav2vec2 MMS, multilingual).

    Whisper's timestamps can be off by 0.5 to 2 s. So the whole text of a speech region (detected
    on the signal, hence reliable) is aligned on the whole region: every word lands within ~20 ms,
    and the rhythm band sticks to the voice. review.py gives its own windows (fenetres) instead."""
    import torch
    import torchaudio
    from torchaudio.pipelines import MMS_FA

    log("aligning words on the voice (MMS)")
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    model = MMS_FA.get_model(with_star=False).to(dev)
    dico = MMS_FA.get_dict(star=None)
    x, sr = sf.read(str(voix), dtype="float32", always_2d=True)
    x16 = torchaudio.functional.resample(torch.from_numpy(x.mean(1)), sr, 16000)

    def lettres(w: str) -> str:
        w = unicodedata.normalize("NFKD", w.lower()).encode("ascii", "ignore").decode()
        return "".join(c for c in w if dico.get(c, 0) != 0)

    segs = [{**seg, "words": [dict(m) for m in seg["words"]], "score": None} for seg in segments]
    # Close regions are merged: Whisper may date a sentence in the small region next door,
    # and the aligner still finds its real place in the widened region.
    zones: list[list[float]] = [list(f) for f in fenetres or []]
    for z in [] if fenetres else zones_de_parole(voix):
        if zones and z[0] - zones[-1][1] < 1.5:
            zones[-1][1] = z[1]
        else:
            zones.append(list(z))
    groupes: dict[int, list[dict]] = {}
    for seg in segs:  # each segment joins the region that contains (or nearly touches) its middle
        t = (seg["words"][0]["s"] + seg["words"][-1]["e"]) / 2
        k = min(range(len(zones)), key=lambda i: 0 if zones[i][0] <= t <= zones[i][1]
                else min(abs(t - zones[i][0]), abs(t - zones[i][1]))) if zones else -1
        groupes.setdefault(k, []).append(seg)

    rates = 0
    for k, groupe in groupes.items():
        mots = [m for seg in groupe for m in seg["words"]]
        a, b = (zones[k] if k >= 0 else (mots[0]["s"] - 1, mots[-1]["e"] + 1))
        a, b = max(0.0, a - 0.1), b + 0.1
        idx = [i for i, m in enumerate(mots) if lettres(m["w"])]
        if not idx:
            continue
        try:
            wav = x16[int(a * 16000): int(b * 16000)][None].to(dev)
            with torch.inference_mode():
                em, _ = model(wav)
            toks = [dico[c] for i in idx for c in lettres(mots[i]["w"])]
            al, sc = torchaudio.functional.forced_align(em.cpu(), torch.tensor([toks]), blank=0)
            spans = torchaudio.functional.merge_tokens(al[0], sc[0].exp())
        except Exception:  # text longer than the audio, etc.: keep Whisper's timing
            rates += len(groupe)
            continue
        pas = wav.shape[1] / em.shape[1] / 16000
        j = 0
        for i in idx:
            n = len(lettres(mots[i]["w"]))
            sp = spans[j: j + n]
            j += n
            mots[i]["s"] = round(a + sp[0].start * pas, 3)
            mots[i]["e"] = round(a + sp[-1].end * pas, 3)
            mots[i]["a"] = 1
            mots[i]["p"] = float(np.mean([x.score for x in sp]))
        # words without letters ("92.7"): placed between their aligned neighbours
        for i, m in enumerate(mots):
            if not m.get("a"):
                prev = next((mots[j]["e"] for j in range(i - 1, -1, -1) if mots[j].get("a")), None)
                nxt = next((mots[j]["s"] for j in range(i + 1, len(mots)) if mots[j].get("a")), None)
                m["s"] = prev if prev is not None else max(0.0, nxt - 0.3)
                m["e"] = nxt if nxt is not None else m["s"] + 0.3
        for seg in groupe:
            ps = [m["p"] for m in seg["words"] if "p" in m]
            seg["score"] = float(np.mean(ps)) if ps else None
    if rates:
        log(f"{rates} segment(s) keep Whisper's timing (alignment failed)")
    segs.sort(key=lambda sg: sg["words"][0]["s"])
    return segs


def ligne(mots: list[dict]) -> dict:
    mots[0]["w"] = " " + mots[0]["w"].lstrip()  # each word keeps its original space
    return {"start": mots[0]["s"], "end": mots[-1]["e"],
            "text": "".join(m["w"] for m in mots).strip(), "words": mots}


def decouper_morceaux(segments: list[dict], trou: float = 0.3, max_duree: float = 4.0) -> list[dict]:
    """Fine cuts (short pauses, sentence ends) so a chunk holds a single voice.
    Whisper often glues two characters into one segment when they answer each other quickly."""
    morceaux = []
    for n_seg, seg in enumerate(segments):
        mots: list[dict] = []
        for m in seg["words"]:
            # a lone "?", or a word fragment ("C" + "'est"): glued to the previous word
            if mots and (not re.search(r"\w", m["w"]) or not m["w"][:1].isspace()):
                fin = m["e"] if re.search(r"\w", m["w"]) else mots[-1]["e"]  # punctuation has no duration
                mots[-1] = {**mots[-1], "w": mots[-1]["w"] + m["w"].strip(), "e": fin}
            else:
                mots.append(dict(m))
        courant: list[dict] = []
        for m in mots:
            m["seg"] = n_seg
            # A word does not last seconds: if the alignment (or Whisper, over music) stretches it across
            # the silence before it, cap it to a speakable duration anchored on its end.
            plafond = 0.3 + 0.12 * len(m["w"].strip())
            m["s"] = round(float(max(m["s"], m["e"] - plafond)), 3)
            m["e"] = round(float(max(m["e"], m["s"] + 0.05)), 3)
            if courant and (m["s"] - courant[-1]["e"] > trou
                            or re.search(r"[.?!…]$", courant[-1]["w"].strip())
                            or m["e"] - courant[0]["s"] > max_duree):
                morceaux.append(courant)
                courant = []
            courant.append(m)
        if courant:
            morceaux.append(courant)
    return [ligne(m) for m in morceaux]


def regrouper(morceaux: list[dict], persos: list[int], trou: float = 1.0,
              max_duree: float = 8.0) -> tuple[list[dict], list[int]]:
    """Joins consecutive chunks of the same voice into lines that are comfortable to dub."""
    lignes: list[dict] = []
    qui: list[int] = []
    for m, p in zip(morceaux, persos):
        if (lignes and qui[-1] == p and m["start"] - lignes[-1]["end"] <= trou
                and m["end"] - lignes[-1]["start"] <= max_duree):
            lignes[-1] = ligne(lignes[-1]["words"] + m["words"])
        else:
            lignes.append(m)
            qui.append(p)
    return lignes, qui


# ---------------------------------------------------------------- 4. characters
def charger_ecapa():
    from speechbrain.inference.speaker import EncoderClassifier
    cache = Path.home() / ".cache" / "dubbing" / "ecapa"
    return EncoderClassifier.from_hparams(source="speechbrain/spkrec-ecapa-voxceleb", savedir=str(cache))


def empreintes(enc, x16: np.ndarray, lignes: list[dict]) -> np.ndarray:
    """One normalised voice print per line (16 kHz clip, at least 0.3 s)."""
    import torch
    embs = []
    for l in lignes:
        a, b = int(max(0, l["start"] - 0.05) * 16000), int((l["end"] + 0.05) * 16000)
        bout = x16[a:b]
        if len(bout) < 16000 * 0.3:
            bout = np.pad(bout, (0, int(16000 * 0.3) - len(bout)))
        with torch.no_grad():
            e = enc.encode_batch(torch.from_numpy(bout)[None]).squeeze().cpu().numpy()
        embs.append(e / (np.linalg.norm(e) + 1e-9))
    return np.array(embs)


def diariser(voix: Path, lignes: list[dict], nb: int | None, seuil: float) -> list[int]:
    import torch
    import torchaudio
    from sklearn.cluster import AgglomerativeClustering

    log("voice prints with SpeechBrain ECAPA")
    x, sr = sf.read(str(voix), dtype="float32", always_2d=True)
    x16 = torchaudio.functional.resample(torch.from_numpy(x.mean(1)), sr, 16000).numpy()
    embs = empreintes(charger_ecapa(), x16, lignes)
    longues = [i for i, l in enumerate(lignes) if l["end"] - l["start"] >= 0.8]
    if len(lignes) < 2:
        return [0] * len(lignes)

    # First cluster the lines long enough for a reliable voice print…
    base = longues if len(longues) >= 2 else list(range(len(lignes)))
    if nb:
        algo = AgglomerativeClustering(n_clusters=min(nb, len(base)), metric="cosine", linkage="average")
    else:
        algo = AgglomerativeClustering(n_clusters=None, distance_threshold=seuil,
                                       metric="cosine", linkage="average")
    etiq = algo.fit_predict(embs[base])

    # …characters who barely speak (< 2 lines) are merged into the closest one…
    centres = {k: embs[[base[j] for j in range(len(base)) if etiq[j] == k]].mean(0) for k in set(etiq)}
    if not nb:
        for k in [k for k in centres if (etiq == k).sum() < 2 and len(centres) > 1]:
            autres = {j: c for j, c in centres.items() if j != k}
            cible = max(autres, key=lambda j: float(centres[k] @ autres[j]))
            etiq[etiq == k] = cible
            del centres[k]
            centres[cible] = embs[[base[j] for j in range(len(base)) if etiq[j] == cible]].mean(0)

    # …then each short line joins the closest centre.
    resultat = [-1] * len(lignes)
    for j, i in enumerate(base):
        resultat[i] = int(etiq[j])
    seg_de = lambda i: lignes[i]["words"][0].get("seg")
    for i in range(len(lignes)):
        if resultat[i] >= 0:
            continue
        # A bit too short for a reliable print takes the voice of the rest (or start) of its
        # sentence when it touches it; otherwise the closest voice.
        for j in (i + 1, i - 1):
            if (0 <= j < len(lignes) and j in base and seg_de(j) == seg_de(i)
                    and min(abs(lignes[j]["start"] - lignes[i]["end"]), abs(lignes[i]["start"] - lignes[j]["end"])) < 0.8):
                resultat[i] = resultat[j]
                break
        else:
            resultat[i] = int(max(centres, key=lambda k: float(embs[i] @ centres[k])))

    # Renumber by order of appearance: character 1 speaks first.
    ordre: dict[int, int] = {}
    for k in resultat:
        ordre.setdefault(k, len(ordre))
    return [ordre[k] for k in resultat]


# ---------------------------------------------------------------- re-run on an existing project
def chevauchement(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def conserver(ancien: dict, data: dict) -> None:
    """A new split must not lose anything: takes are attached to the line that best overlaps their
    moment, and character names / colours follow their lines."""
    anciennes = {r["id"]: r for r in ancien.get("repliques", [])}
    preroll = float(ancien.get("reglages", {}).get("preroll", 3) or 3)
    for p in ancien.get("prises", []):
        if "t0" in p:
            t0, t1 = p["t0"], p["t1"]
        else:  # take from an older version: infer the line from the recorded window
            t0, t1 = p["debut"] + preroll, p["debut"] + max(preroll + 0.2, p.get("duree", 0) - 1.0)
        cible = max(data["repliques"], key=lambda r: (chevauchement(t0, t1, r["start"], r["end"]),
                                                      -abs(r["start"] - t0)))
        data["prises"].append({**p, "replique": cible["id"], "perso": cible["perso"]})

    # only names chosen by the user are carried over ("Personnage 3" means nothing after a new split)
    noms = {q["id"]: q for q in ancien.get("personnages", []) if not re.fullmatch(r"(Personnage|Character) \d+", q["nom"])}
    doubleurs = {q["id"]: q["doubleur"] for q in ancien.get("personnages", []) if q.get("doubleur")}
    pris = set()
    for perso in data["personnages"]:
        score: dict[str, float] = {}
        for r in data["repliques"]:
            if r["perso"] != perso["id"]:
                continue
            for o in anciennes.values():
                score[o["perso"]] = score.get(o["perso"], 0) + chevauchement(r["start"], r["end"], o["start"], o["end"])
        if score:
            meilleur = max(score, key=score.get)
            if score[meilleur] > 0 and meilleur not in pris:
                pris.add(meilleur)
                if meilleur in noms:
                    perso["nom"], perso["couleur"] = noms[meilleur]["nom"], noms[meilleur]["couleur"]
                if meilleur in doubleurs:  # whoever dubbed this character keeps it
                    perso["doubleur"] = doubleurs[meilleur]
    ids = {q["id"] for q in data["personnages"]}
    if data["reglages"].get("persoActif") not in ids:
        data["reglages"].pop("persoActif", None)


# ---------------------------------------------------------------- re-run of the sounds only
SONS_VOIX_MIN = 0.3  # minimum ECAPA similarity to a character; below it, use the closest line's voice


def est_son_auto(r: dict) -> bool:
    """A "sound" line placed by prepare.py that nobody has touched since (text, character, timing)."""
    if r.get("manuel") or not r["words"] or not all(m.get("bruit") for m in r["words"]):
        return False
    sig = r.get("son")  # signature set at detection; missing on older projects
    return not sig or sig == {"texte": r["text"], "perso": r["perso"], "start": r["start"], "end": r["end"]}


def signer_son(r: dict) -> None:
    r["son"] = {"texte": r["text"], "perso": r["perso"], "start": r["start"], "end": r["end"]}


def relancer_sons(projet: Path, langue: str | None, modele: str) -> None:
    """--sounds-only: redo the non-word sound search on an existing project without losing anything.

    Old automatic sounds with no take that were never edited are replaced by the new ones; everything
    else (lines, takes, characters, dubbers, settings) is kept as is. Each new sound goes to the character
    whose voice (ECAPA print) is the most similar. projet.json is backed up first."""
    import time

    import torch
    import torchaudio

    fichier = projet / "projet.json"
    if not fichier.exists():
        sys.exit(f"no projet.json in {projet}")
    texte = fichier.read_text(encoding="utf-8")
    sauvegarde = projet / f"projet.json.bak-{time.strftime('%Y%m%d-%H%M%S')}"
    sauvegarde.write_text(texte, encoding="utf-8")
    log(f"backup: {sauvegarde.name}")
    data = json.loads(texte)

    avec_prises = {p["replique"] for p in data["prises"]}
    anciens = [r for r in data["repliques"] if est_son_auto(r) and r["id"] not in avec_prises]
    gardees = [r for r in data["repliques"] if r not in anciens]
    if langue is None:
        try:
            langue = next((s.get("langue") for s in json.loads((projet / "transcription.json").read_text())
                           if s.get("langue")), None)
        except (OSError, ValueError):
            pass
    sons = onomatopees(projet / "media" / "voix.wav", gardees, langue, modele)
    (projet / "onomatopees.json").write_text(json.dumps(sons, ensure_ascii=False))

    # ---- who owns each sound: the most similar voice among existing characters
    log("voice prints with SpeechBrain ECAPA (sounds -> characters)")
    x, sr = sf.read(str(projet / "media" / "voix.wav"), dtype="float32", always_2d=True)
    x16 = torchaudio.functional.resample(torch.from_numpy(x.mean(1)), sr, 16000).numpy()
    enc = charger_ecapa()
    paroles = [r for r in gardees if not all(m.get("bruit") for m in r["words"])] or gardees
    centres = {}
    for perso in {r["perso"] for r in paroles}:
        siennes = [r for r in paroles if r["perso"] == perso]
        fiables = [r for r in siennes if r["end"] - r["start"] >= 0.8] or siennes
        c = empreintes(enc, x16, fiables).mean(0)
        centres[perso] = c / (np.linalg.norm(c) + 1e-9)
    embs = empreintes(enc, x16, sons) if sons else []

    def voisine(s: dict) -> str:
        return min(gardees, key=lambda r: max(r["start"] - s["end"], s["start"] - r["end"], 0))["perso"]

    pris = {r["id"] for r in data["repliques"]}
    libres = (f"r{i}" for i in range(1, 100000) if f"r{i}" not in pris)
    nouvelles = []
    for s, e in zip(sons, embs):
        # an old sound at the same place lends its id (stable links across re-runs)
        ancien = next((r for r in anciens if chevauchement(r["start"], r["end"], s["start"], s["end"]) > 0), None)
        if ancien:
            anciens.remove(ancien)
        perso, score = max(((p, float(e @ c)) for p, c in centres.items()), key=lambda pc: pc[1],
                           default=(None, 0.0))
        if perso is None or score < SONS_VOIX_MIN or s["end"] - s["start"] < 0.3:
            perso = voisine(s) if gardees else (data["personnages"][0]["id"] if data["personnages"] else "p1")
        r = {"id": ancien["id"] if ancien else next(libres), "perso": perso, **s}
        signer_son(r)
        nouvelles.append(r)

    retires = sum(1 for r in data["repliques"] if est_son_auto(r) and r["id"] not in avec_prises)
    data["repliques"] = sorted(gardees + nouvelles, key=lambda r: r["start"])
    if not data["personnages"] and nouvelles:
        data["personnages"] = [{"id": "p1", "nom": "Personnage 1", "couleur": COULEURS[0]}]
    # a studio tab opened before the re-run must not overwrite the new lines (see studio.py)
    data["revision"] = int(data.get("revision") or 0) + 1
    tmp = fichier.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(fichier)
    log(f"{retires} old automatic sound(s) replaced, {len(nouvelles)} sound(s) added, "
        f"{len(data['repliques'])} lines")
    print(json.dumps({"projet": str(projet), "sons": len(nouvelles), "retires": retires,
                      "repliques": len(data["repliques"]), "sauvegarde": str(sauvegarde)}))


# ---------------------------------------------------------------- main
def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    # English flags; the original French spellings stay accepted as aliases.
    p.add_argument("video", nargs="?", help="video file or link (YouTube…)")
    p.add_argument("--output", "--sortie", dest="sortie", type=Path, metavar="FOLDER",
                   help="project folder (default: ./dubbing/<video-name>)")
    p.add_argument("--root", "--racine", dest="racine", type=Path, metavar="FOLDER",
                   help="folder that holds the projects (default: ./dubbing)")
    p.add_argument("--start", "--debut", dest="debut", metavar="TIME", help="start of the clip (e.g. 12:30)")
    p.add_argument("--end", "--fin", dest="fin", metavar="TIME", help="end of the clip (e.g. 14:00)")
    p.add_argument("--characters", "--personnages", dest="personnages", type=int, metavar="N",
                   help="number of characters, if known")
    p.add_argument("--threshold", "--seuil", dest="seuil", type=float, metavar="VALUE", default=0.62,
                   help="cosine distance that separates two voices (lower = more characters)")
    p.add_argument("--language", "--langue", dest="langue", default=None, metavar="LANG", help="en, fr… (default: auto-detect)")
    p.add_argument("--model", "--modele", dest="modele", default="turbo", metavar="MODEL",
                   help="Whisper model: turbo (fast) or large (more accurate)")
    p.add_argument("--separation", default="htdemucs_ft", metavar="MODEL",
                   help="Demucs model: htdemucs_ft (best, default) or htdemucs (4x faster)")
    p.add_argument("--steps", "--etapes", dest="etapes", metavar="STEPS", default="media,demucs,whisper,characters",
                   help="only redo some steps (media, demucs, whisper, characters), e.g. --steps characters")
    p.add_argument("--sounds-only", "--sons-seulement", dest="sons_seulement", type=Path, metavar="PROJECT",
                   help="only redo the non-word sound search on this project, without losing anything")
    a = p.parse_args()
    if a.sons_seulement:
        return relancer_sons(a.sons_seulement.expanduser().resolve(), a.langue, a.modele)
    if not a.video:
        p.error("a video or a link is required (or --sounds-only PROJECT)")

    video = telecharger(a.video) if re.match(r"https?://", a.video) else Path(a.video).expanduser().resolve()
    if not video.exists():
        sys.exit(f"video not found: {video}")
    nom = re.sub(r"\s*\[[\w-]{6,}\]$", "", video.stem)  # drop the YouTube id
    projet = (a.sortie or (a.racine or Path.cwd() / "dubbing") / slug(nom)).expanduser().resolve()
    log(f"title: {nom}")  # read by the studio (preparation queue)
    log(f"folder: {projet.name}")  # read by the studio: this folder cannot be moved to the bin
    etapes = {"personnages": "characters"}  # French step name still accepted
    media = projet / "media"
    media.mkdir(parents=True, exist_ok=True)
    (projet / "prises").mkdir(exist_ok=True)
    etapes = {etapes.get(e.strip(), e.strip()) for e in a.etapes.split(",")}
    debut, fin = temps(a.debut), temps(a.fin)

    if "media" in etapes:
        extraire(video, media, debut, fin)
    if "demucs" in etapes:
        separer(media, a.separation)

    cache = projet / "transcription.json"
    if "whisper" in etapes or not cache.exists():
        segments = transcrire(media / "voix.wav", a.langue, a.modele)
        cache.write_text(json.dumps(segments, ensure_ascii=False))
    # filter before aligning: an invented sentence would take a real one's place in the alignment
    segments = filtrer(json.loads(cache.read_text()))
    morceaux = decouper_morceaux(aligner(media / "voix.wav", segments))
    sons = projet / "onomatopees.json"  # cache: redone with the transcription
    if "whisper" in etapes or not sons.exists():
        langue = a.langue or next((s.get("langue") for s in segments if s.get("langue")), None)
        sons.write_text(json.dumps(onomatopees(media / "voix.wav", morceaux, langue, a.modele), ensure_ascii=False))
    morceaux = sorted(morceaux + json.loads(sons.read_text()), key=lambda m: m["start"])
    if not morceaux:
        sys.exit("no speech detected in the video")
    persos = diariser(media / "voix.wav", morceaux, a.personnages, a.seuil)
    lignes, persos = regrouper(morceaux, persos)
    n = max(persos) + 1
    log(f"{len(lignes)} lines")
    log(f"{n} character(s) detected")

    ancien = {}
    if (projet / "projet.json").exists():
        ancien = json.loads((projet / "projet.json").read_text())
    duree = sf.info(str(media / "fond.wav")).duration
    repliques = [{"id": f"r{i + 1}", "perso": f"p{persos[i] + 1}", **l} for i, l in enumerate(lignes)]
    for r in repliques:
        if all(m.get("bruit") for m in r["words"]):
            signer_son(r)  # --sounds-only may replace it as long as nobody has touched it
    personnages = [{"id": f"p{k + 1}", "nom": f"Personnage {k + 1}",
                    "couleur": COULEURS[k % len(COULEURS)]} for k in range(n)]
    data = {
        "titre": ancien.get("titre") or nom,
        "source": str(video),
        "extrait": {"debut": debut, "fin": fin},
        "duree": round(duree, 3),
        "personnages": personnages,
        "repliques": repliques,
        "prises": [],
        "reglages": ancien.get("reglages", {}),
    }
    if ancien:
        conserver(ancien, data)
    # a studio tab opened before the re-run must not put back its old characters and lines (see studio.py)
    data["revision"] = int(ancien.get("revision") or 0) + 1
    (projet / "projet.json").write_text(json.dumps(data, ensure_ascii=False, indent=1))
    log(f"project ready: {projet}")
    print(json.dumps({"projet": str(projet), "personnages": n, "repliques": len(lignes)}))


if __name__ == "__main__":
    main()

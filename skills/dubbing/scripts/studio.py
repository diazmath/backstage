# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "soundfile"]
# ///
"""Local dubbing studio: serves the site, records takes, exports the dubbed video.

Usage (macOS, Windows, Linux):
  uv run studio.py PROJECT_FOLDER [--port 8765] [--no-browser]
  uv run studio.py PROJECTS_FOLDER            # opens on the library to switch video
                                              # or prepare a new one
  uv run studio.py PROJECT_FOLDER --export [--with-original-voices]   # direct export
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import numpy as np
import soundfile as sf

SR = 44100
MORCEAU = 2 * 1024 * 1024  # max size of a partial response (see _fichier)
APP = Path(__file__).resolve().parent.parent / "assets" / "studio"


VERROU = threading.Lock()
PREPARE = Path(__file__).resolve().parent / "prepare.py"
# dubbers' names are reused from one video to the next, so they live outside the projects
EQUIPE = Path.home() / ".dubbing" / "equipe.json"
# device settings (microphone, latency, countdown…): shared by every video
REGLAGES = Path.home() / ".dubbing" / "reglages.json"
CLES_REGLAGES = ("micro", "preroll", "bips", "auto-ecoute", "latence", "zoom")
POLICES_BANDE = ("Inter", "Patrick Hand", "Kalam", "Shantell Sans")
# newer settings: default value, then bounds (or allowed choices)
DEFAUTS_REGLAGES = {"police_bande": "Inter", "volume_bips": 1.0, "taille_texte": 1.0,
                    # studio, playback and export: same defaults as REGLAGES_DEFAUT in app.js
                    "enchainer": True, "filtre": True, "voix_origine": False,
                    "export_voix_originales": False, "export_auto_niveau": True,
                    "vol_fond": 1.0, "vol_prises": 1.0, "export_volume_fond": 1.0, "export_volume_voix": 1.0,
                    "taille_video": 0.65}  # share of the height given to the video in the studio (handle, -/+)
BORNES_REGLAGES = {"volume_bips": (0.0, 1.0), "taille_texte": (0.6, 2.5),
                   "vol_fond": (0.0, 1.5), "vol_prises": (0.0, 2.0),
                   "export_volume_fond": (0.0, 1.5), "export_volume_voix": (0.0, 2.0),
                   "taille_video": (0.25, 0.75)}
BOOLEENS_REGLAGES = ("enchainer", "filtre", "voix_origine", "export_voix_originales", "export_auto_niveau")
# types pinned here: on Windows, mimetypes reads the registry (.js served as text/plain…)
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".js": "text/javascript; charset=utf-8", ".json": "application/json; charset=utf-8",
         ".svg": "image/svg+xml", ".txt": "text/plain; charset=utf-8", ".woff2": "font/woff2",
         ".woff": "font/woff", ".webm": "video/webm", ".mp4": "video/mp4", ".wav": "audio/wav",
         ".jpg": "image/jpeg", ".png": "image/png"}


def lire_equipe() -> dict:
    try:
        return json.loads(EQUIPE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"personnes": []}


def ecrire_equipe(data: dict) -> dict:
    personnes = []
    for n in data.get("personnes", []):
        n = str(n).strip()[:40]
        if n and n not in personnes:
            personnes.append(n)
    EQUIPE.parent.mkdir(parents=True, exist_ok=True)
    EQUIPE.write_text(json.dumps({"personnes": personnes}, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"personnes": personnes}


def lire_reglages() -> dict:
    try:
        lus = json.loads(REGLAGES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        lus = {}
    return {**DEFAUTS_REGLAGES, **(lus if isinstance(lus, dict) else {})}


def borne(v, bas: float, haut: float, defaut: float | None = None) -> float | None:
    """Number clamped to [bas, haut]; defaut if it is not a number."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return defaut
    return defaut if v != v else min(haut, max(bas, v))  # v != v: NaN


def ecrire_reglages(data: dict) -> dict:
    """Merges the received keys into the saved settings (the site may send only some of them)."""
    propres = {k: v for k, v in lire_reglages().items() if k in CLES_REGLAGES or k in DEFAUTS_REGLAGES}
    propres.update({k: data[k] for k in CLES_REGLAGES if isinstance(data.get(k), (str, int, float, bool))})
    if data.get("police_bande") in POLICES_BANDE:
        propres["police_bande"] = data["police_bande"]
    for k, (bas, haut) in BORNES_REGLAGES.items():
        v = data.get(k)  # JSON numbers only (no booleans or text)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and (v := borne(v, bas, haut)) is not None:
            propres[k] = v
    propres.update({k: data[k] for k in BOOLEENS_REGLAGES if isinstance(data.get(k), bool)})
    REGLAGES.parent.mkdir(parents=True, exist_ok=True)
    REGLAGES.write_text(json.dumps(propres, ensure_ascii=False, indent=1), encoding="utf-8")
    return propres


def moment_photo(d: dict) -> float:
    """Middle of the longest line of the biggest part: the video's thumbnail in the library."""
    lignes = d.get("repliques", [])
    if not lignes:
        return min(5.0, float(d.get("duree") or 0) / 2)
    compte: dict[str, int] = {}
    for r in lignes:
        compte[r["perso"]] = compte.get(r["perso"], 0) + 1
    role = max(compte, key=compte.get)
    r = max((r for r in lignes if r["perso"] == role), key=lambda r: r["end"] - r["start"])
    return round((r["start"] + r["end"]) / 2, 2)


def prises_retenues(lignes, prises):
    """Keep the editor's choice for each line, falling back to its first take."""
    ids = {r["id"] for r in lignes}
    choix = {}
    for prise in prises:
        rid = prise["replique"]
        if rid in ids and (prise.get("choisie") or rid not in choix):
            choix[rid] = prise
    return choix


def interpretes(prises):
    """Credit the recorded takes, even after the roles have been reassigned."""
    return sorted({p["par"].strip() for p in prises if (p.get("par") or "").strip()}, key=str.casefold)


def lister_projets(racine: Path, *, dialogue: bool = False) -> list[dict]:
    projets = []
    for f in racine.glob("*/projet.json"):
        if f.parent.name.startswith("."):  # .corbeille (bin) and hidden folders
            continue
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        modifie = f.stat().st_mtime
        lignes = d.get("repliques", [])
        retenues = prises_retenues(lignes, d.get("prises", []))
        projets.append({**({"dialogue": [r["text"] for r in lignes if r.get("text")]} if dialogue else {}),
                        "dossier": f.parent.name, "titre": d.get("titre") or f.parent.name,
                        "duree": d.get("duree"), "repliques": len(d.get("repliques", [])),
                        "doublees": len(retenues), "interpretes": interpretes(retenues.values()),
                        "roles": len({r["perso"] for r in lignes}),
                        "equipe": sorted({p["doubleur"] for p in d.get("personnages", []) if p.get("doubleur")}),
                        "personnages": len(d.get("personnages", [])),
                        "photo": moment_photo(d),
                        "modifie": modifie, "ouvert_le": d.get("ouvert_le") or modifie})
    return sorted(projets, key=lambda p: -max(p["modifie"], p["ouvert_le"]))


def vignette(dossier: Path, t: float) -> Path:
    """Video frame at time t (a character's picture while they speak), cached."""
    try:
        duree = float(json.loads((dossier / "projet.json").read_text(encoding="utf-8")).get("duree") or t)
    except (OSError, ValueError):
        duree = t
    t = max(0.0, min(float(t), duree))
    dest = dossier / "media" / "vignettes" / f"{t:.2f}.jpg"
    if not dest.exists():
        dest.parent.mkdir(exist_ok=True)
        ffmpeg("-ss", f"{t:.3f}", "-i", str(dossier / "media" / "video.mp4"), "-frames:v", "1",
               "-vf", "scale=640:-2", "-q:v", "4", str(dest))
    return dest


# prepare.py steps in their real order, with the log line that STARTS each one and its estimated
# weight in the total time (drives the displayed percentage; sum = 100):
#   1 download 10 (absent for a local file: the others are rescaled)
#   2 extraction 5 (H.264 video, WebM preview, sound)   3 Demucs separation 35   4 Whisper transcription 25
#   5 MMS alignment 15   6 non-word sounds 5   7 voice prints 5
# The prefixes must match the log() messages in prepare.py.
ETAPES = (
    ("telechargement", 10, ("downloading ",)),
    ("extraction", 5, ("video -> ", "preview for the site", "sound -> ")),
    ("separation", 35, ("separating voices",)),
    ("transcription", 25, ("transcribing ",)),
    ("alignement", 15, ("aligning words",)),
    ("sons", 5, ("looking for non-word sounds",)),
    ("voix", 5, ("voice prints",)),
)


class Preparation:
    """One video in the queue: a prepare.py subprocess and what is read from its log."""

    def __init__(self, cmd: list[str], titre: str, locale: bool):
        self.id = uuid.uuid4().hex[:8]
        self.cmd, self.titre, self.locale = cmd, titre, locale
        self.proc: subprocess.Popen | None = None
        self.journal: list[str] = []
        self.etat = "attente"  # attente (waiting) | en_cours (running) | fini (done) | erreur | annule
        self.etape = 0  # 0 = not started yet
        self.fraction = 0.0  # progress within the step (tqdm bar "45%|"), 0..1
        self.debut: float | None = None
        self.fin: float | None = None
        self.projet: str | None = None
        self.dossier: str | None = None  # folder written by prepare.py (known from "folder: …")
        self.lignes: int | None = None
        self.personnages: int | None = None

    def lire_ligne(self, ligne: str) -> None:
        """Advances the step from a log line ("[dubbing] …" or a progress bar)."""
        texte = ligne.removeprefix("[dubbing] ")
        for i, (_, _, debuts) in enumerate(ETAPES, 1):
            if i >= self.etape and texte.startswith(debuts):
                if i > self.etape:
                    self.etape, self.fraction = i, 0.0
                break
        if m := re.search(r"(\d{1,3})%\|", ligne):
            self.fraction = max(self.fraction, min(int(m.group(1)), 100) / 100)
        if m := re.match(r"title: (.+)", texte):
            self.titre = m.group(1).strip()
        if m := re.match(r"folder: (.+)", texte):
            self.dossier = Path(m.group(1).strip()).name
        if m := re.match(r"(\d+) lines$", texte):
            self.lignes = int(m.group(1))
        if m := re.match(r"(\d+) character", texte):
            self.personnages = int(m.group(1))
        if m := re.match(r"project ready: (.+)", texte):
            self.projet = Path(m.group(1).strip()).name

    def pourcent(self) -> int:
        if self.etat == "fini":
            return 100
        etapes = ETAPES[1:] if self.locale else ETAPES
        decale = 1 if self.locale else 0
        total = sum(p for _, p, _ in etapes)
        fait = sum(p for k, (_, p, _) in enumerate(etapes, 1 + decale) if k < self.etape)
        if self.etape:
            fait += ETAPES[self.etape - 1][1] * self.fraction
        return max(0, min(99, int(fait * 100 / total)))

    def vue(self, position: int | None) -> dict:
        nom = ETAPES[self.etape - 1][0] if self.etape else None
        return {"id": self.id, "titre": self.titre, "etat": self.etat,
                "etape": self.etape or None, "etape_nom": nom, "pourcent": self.pourcent(),
                "debut": self.debut, "fin": self.fin,
                "projet": self.projet if self.etat == "fini" else None,
                "lignes": self.lignes, "personnages": self.personnages,
                "derniere_ligne": self.journal[-1] if self.journal else "", "position": position}


class Preparations:
    """Queue: several videos can be sent, only one prepare.py runs at a time
    (Demucs and Whisper use the whole machine)."""

    def __init__(self, racine: Path):
        self.racine = racine
        self.file: list[Preparation] = []
        self.verrou = threading.RLock()

    def ajouter(self, opts: dict) -> dict:
        video = str(opts.get("video", "")).strip()
        if not video:
            raise ValueError("paste a link or choose a video file")
        uv = shutil.which("uv")
        if not uv:
            raise RuntimeError("uv not found in the PATH")
        cmd = [uv, "run", "--python", "3.11", str(PREPARE), "--root", str(self.racine)]
        for cle in ("debut", "fin", "personnages", "langue"):  # French flag aliases, accepted by prepare.py
            val = str(opts.get(cle) or "").strip()
            if val:
                if cle == "personnages" and not val.isdigit():
                    raise ValueError("the number of characters must be a whole number")
                cmd.append(f"--{cle}={val}")  # "--key=value" form: the value can never pass for an option
        cmd += ["--", video]  # the link or path can never pass for an option
        locale = not re.match(r"https?://", video)
        titre = Path(video).stem if locale else video
        prep = Preparation(cmd, titre, locale)
        prep.journal = [f"$ prepare.py {video}"]
        with self.verrou:
            self.file.append(prep)
            position = sum(p.etat in ("attente", "en_cours") for p in self.file) - 1
            self._suivante()
        return {"id": prep.id, "position": position}

    def _suivante(self) -> None:
        with self.verrou:
            if any(p.etat == "en_cours" for p in self.file):
                return
            prep = next((p for p in self.file if p.etat == "attente"), None)
            if not prep:
                return
            prep.etat, prep.debut = "en_cours", time.time()
            try:
                # separate process group: cancelling also stops uv, Python and their children
                extra = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt"
                         else {"start_new_session": True})
                prep.proc = subprocess.Popen(prep.cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                             text=True, encoding="utf-8", errors="replace", bufsize=1, **extra)
            except OSError as e:
                prep.journal.append(str(e))
                prep.etat, prep.fin = "erreur", time.time()
                return self._suivante()
        threading.Thread(target=self._suivre, args=(prep,), daemon=True).start()

    def _suivre(self, prep: Preparation) -> None:
        for ligne in prep.proc.stdout:
            ligne = ligne.rstrip()
            if not ligne:
                continue
            if ligne.startswith("{"):
                try:
                    fin = json.loads(ligne)
                    prep.projet = Path(fin["projet"]).name
                    prep.lignes, prep.personnages = fin.get("repliques"), fin.get("personnages")
                    continue
                except (ValueError, KeyError, TypeError):
                    pass
            # progress bars (tqdm) write \r: keep only the last state
            ligne = ligne.split("\r")[-1][-300:]
            with self.verrou:
                if prep.etat == "annule":  # last lines of a process being stopped
                    continue
                prep.journal.append(ligne)
                del prep.journal[:-200]
                prep.lire_ligne(ligne)
        code = prep.proc.wait()
        with self.verrou:
            if prep.etat == "en_cours":
                prep.etat = "fini" if code == 0 and prep.projet else "erreur"
                if prep.etat == "fini":
                    try:  # the real title (the one projet.json keeps)
                        d = json.loads((self.racine / prep.projet / "projet.json").read_text(encoding="utf-8"))
                        prep.titre = d.get("titre") or prep.titre
                    except (OSError, ValueError):
                        pass
            prep.fin = prep.fin or time.time()
            self._suivante()

    def annuler(self, pid: str) -> dict:
        with self.verrou:
            prep = next((p for p in self.file if p.id == pid), None)
            if not prep:
                raise KeyError(pid)
            if prep.etat in ("attente", "en_cours"):
                prep.journal.append("cancelled")
                arreter = prep.etat == "en_cours"
                prep.etat, prep.fin = "annule", time.time()
                if arreter and prep.proc and prep.proc.poll() is None:
                    try:
                        if os.name == "nt":
                            prep.proc.terminate()
                        else:
                            os.killpg(prep.proc.pid, signal.SIGTERM)
                    except OSError:
                        pass
                # the next one starts when _suivre sees the process end;
                # a cancelled waiting preparation blocks nothing
            return self._vue(prep)

    def _vue(self, prep: Preparation) -> dict:
        actives = [p for p in self.file if p.etat in ("en_cours", "attente")]
        actives.sort(key=lambda p: p.etat != "en_cours")
        return prep.vue(actives.index(prep) if prep in actives else None)

    def liste(self) -> dict:
        with self.verrou:
            actives = [p for p in self.file if p.etat == "en_cours"] + [p for p in self.file if p.etat == "attente"]
            finies = sorted((p for p in self.file if p not in actives), key=lambda p: -(p.fin or 0))
            return {"preparations": [p.vue(i) for i, p in enumerate(actives)] + [p.vue(None) for p in finies]}

    def statut(self) -> dict:
        """Legacy shape (/api/preparation): the running preparation, else the most recent one."""
        with self.verrou:
            prep = (next((p for p in self.file if p.etat == "en_cours"), None)
                    or next((p for p in self.file if p.etat == "attente"), None)
                    or max(self.file, key=lambda p: p.fin or 0, default=None))
            if not prep:
                return {"etat": "aucune", "lignes": [], "projet": None}
            etat = {"attente": "en_cours", "fini": "finie", "annule": "erreur"}.get(prep.etat, prep.etat)
            return {"etat": etat, "lignes": prep.journal[-60:], "projet": prep.projet if etat == "finie" else None}


def ffmpeg(*args: str) -> None:
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg not found (brew / winget / apt install ffmpeg)")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


class Projet:
    def __init__(self, dossier: Path):
        self.dir = dossier
        self.fichier = dossier / "projet.json"
        if not self.fichier.exists():
            sys.exit(f"no projet.json in {dossier}: run prepare.py first")
        (dossier / "prises").mkdir(exist_ok=True)
        (dossier / "exports").mkdir(exist_ok=True)
        media = dossier / "media"
        if not (media / "apercu.webm").exists() and (media / "video.mp4").exists():
            # project prepared before the WebM preview existed (see prepare.apercu)
            print("[dubbing] creating the video preview for the site (once)…", flush=True)
            ffmpeg("-i", str(media / "video.mp4"), "-an", "-vf", "scale=-2:'min(720,ih)'",
                   "-c:v", "libvpx", "-crf", "10", "-b:v", "2M", "-g", "12", "-threads", "8",
                   "-deadline", "realtime", "-cpu-used", "8", str(media / "apercu.webm"))

    def lire(self) -> dict:
        return json.loads(self.fichier.read_text(encoding="utf-8"))

    def ecrire(self, data: dict) -> None:
        tmp = self.fichier.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.fichier)

    # ------------------------------------------------------------ takes
    def ajouter_prise(self, brut: bytes, replique: str, debut: float, par: str = "") -> dict:
        pid = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
        dest = self.dir / "prises" / f"{pid}.wav"
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(brut)
        try:
            ffmpeg("-i", f.name, "-ac", "1", "-ar", str(SR), str(dest))
        finally:
            Path(f.name).unlink(missing_ok=True)
        with VERROU:
            data = self.lire()
            r = next((r for r in data["repliques"] if r["id"] == replique), None)
            if r is None:
                dest.unlink(missing_ok=True)
                raise ValueError(f"unknown line: {replique}")
            prise = {"id": pid, "replique": replique, "perso": r["perso"], "debut": round(debut, 4),
                     "t0": r["start"], "t1": r["end"],  # to re-attach it if prepare.py is re-run
                     "fichier": f"prises/{pid}.wav", "duree": round(sf.info(str(dest)).duration, 3)}
            for p in data["prises"]:
                if p["replique"] == replique:
                    p["choisie"] = False
            if par := par.strip()[:40]:  # who dubbed it (group recording)
                prise["par"] = par
            prise["choisie"] = True
            data["prises"].append(prise)
            self.ecrire(data)
        return prise

    def supprimer_prise(self, pid: str) -> None:
        with VERROU:
            data = self.lire()
            prise = next((p for p in data["prises"] if p["id"] == pid), None)
            if not prise:
                return
            data["prises"].remove(prise)
            (self.dir / prise["fichier"]).unlink(missing_ok=True)
            restantes = [p for p in data["prises"] if p["replique"] == prise["replique"]]
            if prise.get("choisie") and restantes:
                restantes[-1]["choisie"] = True
            self.ecrire(data)

    def sauver(self, recu: dict) -> dict:
        """The site sends characters + lines (+ chosen takes); the files stay on the server side.

        prepare.py (a re-run, --steps characters, --sounds-only) rewrites the project while the site is open
        and bumps "revision": a tab loaded before (other revision) does not replace the characters or the
        lines, it gets "perime" (stale) and reloads them. The rest of its save (title, settings…) goes through."""
        with VERROU:
            data = self.lire()
            perime = ("repliques" in recu or "personnages" in recu) and recu.get("revision") != data.get("revision")
            for cle in ("titre", "personnages", "repliques", "reglages"):
                if cle in recu and not (perime and cle in ("personnages", "repliques")):
                    data[cle] = recu[cle]
            choix = {p["id"]: p.get("choisie", False) for p in recu.get("prises", [])}
            for p in data["prises"]:
                if p["id"] in choix:
                    p["choisie"] = choix[p["id"]]
            ids = {r["id"]: r["perso"] for r in data["repliques"]}
            for p in data["prises"]:  # a reassigned line takes its takes along
                if p["replique"] in ids:
                    p["perso"] = ids[p["replique"]]
            self.ecrire(data)
            return {**data, "perime": True} if perime else data

    def vignette(self, t: float) -> Path:
        return vignette(self.dir, t)

    def marquer_ouvert(self) -> None:
        """Opening date, for the library (lost if prepare.py is re-run: harmless)."""
        with VERROU:
            data = self.lire()
            data["ouvert_le"] = time.time()
            self.ecrire(data)

    # ------------------------------------------------------------ export
    def exporter(self, voix_originales: bool = False, auto_niveau: bool = True,
                 volume_fond: float = 1.0, volume_voix: float = 1.0,
                 *, session=None) -> dict:
        data = self.lire()
        media = self.dir / "media"
        nom = re.sub(r"[^\w-]+", "-", data.get("titre", "dub")).strip("-")[:40] or "dub"
        stamp = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]
        base = f"{nom}-dub-{stamp}"
        exports = self.dir / "exports"
        # Stage a whole edition together. The album only lists it when the film is in place.
        with tempfile.TemporaryDirectory(dir=exports) as tmp:
            stage = Path(tmp)
            wav = stage / f"{base}.wav"
            mp4 = wav.with_suffix(".mp4")
            nouvelles = []
            if session:
                micro, camera, opts = session
                if data.get("revision") != opts.get("revision"):
                    raise ValueError("The script changed during recording. Reload the scene.")
                nouvelles = self.decouper_session(stage, data, micro, opts["debut"], stamp)
            prises = nouvelles if session else data["prises"]
            sortie, retenues = self.mixer(data, prises, stage, voix_originales,
                                          auto_niveau, volume_fond, volume_voix)
            sf.write(str(wav), sortie, SR)
            ffmpeg("-i", str(media / "video.mp4"), "-i", str(wav), "-map", "0:v:0", "-map", "1:a:0",
                   "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest",
                   "-movflags", "+faststart", str(mp4))
            if session and camera:
                # The group view keeps laughter between lines and has no film sound.
                try:
                    filmer_groupe(mp4, camera, stage / "micro.wav", opts, len(sortie) / SR)
                except (OSError, ValueError, subprocess.SubprocessError) as err:
                    raise ErreurCamera("Camera video unreadable. Save the dubbed film without the camera.") from err

            equipe = interpretes(retenues)
            mp4.with_suffix(".json").write_text(json.dumps({"titre": data.get("titre"), "equipe": equipe}),
                                                encoding="utf-8")
            if nouvelles:
                with VERROU:
                    actuel = self.lire()
                    if actuel["repliques"] != data["repliques"] or actuel.get("revision") != data.get("revision"):
                        raise ValueError("The script changed during export. Reload the scene.")
                    lignes = {p["replique"] for p in nouvelles}
                    for p in actuel["prises"]:
                        if p["replique"] in lignes:
                            p["choisie"] = False
                    for p in nouvelles:
                        (stage / p["fichier"]).replace(self.dir / p["fichier"])
                    actuel["prises"].extend(nouvelles)
                    self.ecrire(actuel)
            for fichier in stage.glob(base + ".*"):
                if fichier != mp4:
                    fichier.replace(exports / fichier.name)
            mp4.replace(exports / mp4.name)
        return {"video": f"exports/{mp4.name}", "audio": f"exports/{wav.name}",
                "repliques_doublees": len(retenues), "repliques": len(data["repliques"]),
                "chemin": str(exports / mp4.name)}

    def decouper_session(self, stage, data, micro, debut, session):
        """Resample once, then cut on exact sample boundaries. Never gate quiet syllables."""
        cible = stage / "micro.wav"
        ffmpeg("-f", "wav", "-i", str(micro), "-ac", "1", "-ar", str(SR), str(cible))
        pcm, _ = sf.read(str(cible), dtype="float32")
        origine = round(debut * SR)
        noms = {p["id"]: p.get("doubleur", "") for p in data["personnages"]}
        (stage / "prises").mkdir()
        prises = []
        for r in data["repliques"]:
            a, b = fenetre(r)
            i = max(0, round(a * SR) - origine)
            j = min(len(pcm), round(b * SR) - origine)
            if j <= i or origine + j <= round(r["start"] * SR):
                continue  # stopped before this line
            pid = f"{session}-{len(prises)}"
            chemin = f"prises/{pid}.wav"
            sf.write(str(stage / chemin), pcm[i:j], SR)
            prises.append({"id": pid, "session": session, "replique": r["id"], "perso": r["perso"],
                           "par": noms.get(r["perso"], ""), "debut": (origine + i) / SR,
                           "t0": r["start"], "t1": r["end"], "duree": (j - i) / SR,
                           "fichier": chemin, "choisie": True})
        if not prises:
            raise ValueError("No line reached the microphone.")
        return prises

    def mixer(self, data, prises, stage, voix_originales, auto_niveau, volume_fond, volume_voix):
        media = self.dir / "media"
        fond, _ = sf.read(str(media / "fond.wav"), dtype="float32", always_2d=True)
        voix, _ = sf.read(str(media / "voix.wav"), dtype="float32", always_2d=True)
        n = len(fond)
        sortie = fond[:, :2] * volume_fond
        masque = np.ones(n, dtype="float32")
        groupe = np.zeros(n, dtype="float32")
        choisies = prises_retenues(data["repliques"], prises)
        retenues = []

        # Two overlapping slices of the same mic contain the same samples. Merge
        # their windows before levelling or fading, including after a studio edit.
        par_session = {}
        for r in data["repliques"]:
            p = choisies.get(r["id"])
            if not p:
                continue
            a, b = fenetre(r)
            pos = round(p["debut"] * SR)
            debut = max(0, round(a * SR), pos)
            fin = min(n, round(b * SR), pos + round(p["duree"] * SR))
            if fin > debut:
                retenues.append(p)
                par_session.setdefault(p.get("session") or p["id"], []).append((debut, fin, pos, p, r))
        for tranches in par_session.values():
            tranches.sort(key=lambda t: t[0])
            blocs = []
            for debut, fin, pos, p, r in tranches:
                if not blocs or debut > blocs[-1][1]:
                    blocs.append([debut, fin, []])
                blocs[-1][1] = max(blocs[-1][1], fin)
                blocs[-1][2].append((debut, fin, pos, p, r))
            for a, b, morceaux in blocs:
                bout = np.zeros(b - a, dtype="float32")
                for debut, fin, pos, p, r in morceaux:
                    chemin = stage / p["fichier"]
                    if not chemin.exists():
                        chemin = self.dir / p["fichier"]
                    take, _ = sf.read(str(chemin), dtype="float32", always_2d=True)
                    extrait = take[debut - pos:fin - pos].mean(axis=1)
                    bout[debut - a:debut - a + len(extrait)] = extrait
                ra = max(a, round(min(m[-1]["start"] for m in morceaux) * SR))
                rb = min(b, round(max(m[-1]["end"] for m in morceaux) * SR))
                if auto_niveau and rb > ra:
                    ref = np.sqrt(np.mean(voix[ra:rb] ** 2))
                    act = np.sqrt(np.mean(bout[ra - a:rb - a] ** 2))
                    if ref > 0.001 and act > 0.001:
                        # A whisper or a missing original must not bury the group's take.
                        bout *= float(np.clip(ref / act, 10 ** (-3 / 20), 8.0))
                # Fade only at the outside edges, never through an interior word.
                env = np.ones_like(bout)
                k = min(round(0.04 * SR), len(bout) // 2)
                entree, fin = min(k, ra - a), min(k, b - rb)
                if entree:
                    env[:entree] = np.linspace(0, 1, entree)
                if fin:
                    env[-fin:] = np.linspace(1, 0, fin)
                masque[a:b] = np.minimum(masque[a:b], 1 - env)
                groupe[a:b] += bout * env
        sortie += (groupe * volume_voix)[:, None]
        if voix_originales:
            sortie += voix[:n, :2] * masque[:, None] * volume_voix
        return limiter(sortie), retenues


def fenetre(r):
    # Same time window as the editor. Include the last word even in older scripts.
    fin = max([r["end"], *(m["e"] for m in r.get("words", []))])
    return r["start"] - 0.35, fin + 1.0


def limiter(signal):
    crete = float(np.abs(signal).max())
    if crete > 0.98:
        return np.tanh(signal / crete * 1.2) / np.tanh(1.2) * 0.98
    return signal


class ErreurCamera(Exception):
    pass


def filmer_groupe(film, camera, voix, opts, duree):
    """Align the silent webcam stream to the film. Use exactly one audio track per view."""
    groupe = film.with_suffix(".people.mp4")
    ensemble = film.with_suffix(".together.mp4")
    debut = opts["camera"]
    origine = round(opts["debut"] * SR)
    son = (f"atrim=start_sample={max(0, -origine)},asetpts=PTS-STARTPTS,"
           f"adelay={max(0, origine)}S,apad=whole_len={round(duree * SR)}")
    enc = ("-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p")
    filtre = (f"setpts=PTS-STARTPTS,trim=start={max(0, -debut)},setpts=PTS-STARTPTS,"
              f"fps=30,tpad=start_duration={max(0, debut)}:start_mode=clone:stop_mode=clone:stop_duration={duree},trim=duration={duree},"
              "scale=trunc(iw/2)*2:trunc(ih/2)*2,setsar=1")
    ffmpeg("-protocol_whitelist", "file", "-format_whitelist", "matroska,webm,mov,mp4,m4a,3gp,3g2,mj2",
           "-i", str(camera), "-i", str(voix), "-vf", filtre, "-af", son, "-map", "0:v:0", "-map", "1:a:0",
           *enc, "-c:a", "aac", "-b:a", "128k", "-t", str(duree), "-movflags", "+faststart", str(groupe))

    def dimensions(path):
        size = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0",
                                        "-show_entries", "stream=width,height", "-of", "csv=p=0", str(path)])
        return map(int, size.decode().strip().split(",")[:2])

    w, h = dimensions(film)
    cw, ch = dimensions(groupe)
    facteur = min(w * 0.28 / cw, h * 0.35 / ch)
    largeur, hauteur = (max(2, 2 * round(x * facteur / 2)) for x in (cw, ch))
    rayon = max(1, round(min(largeur, hauteur) * 0.13))
    marge = max(2, 2 * round(min(w, h) * 0.016))
    # A reusable antialiased alpha mask avoids evaluating a pixel expression on every frame.
    y, x = np.ogrid[:hauteur, :largeur]
    dx = np.maximum(0, np.abs(x + .5 - largeur / 2) - largeur / 2 + rayon)
    dy = np.maximum(0, np.abs(y + .5 - hauteur / 2) - hauteur / 2 + rayon)
    alpha = np.clip((rayon + .5 - np.hypot(dx, dy)) * 255, 0, 255).astype("uint8")
    masque = film.parent / "mask.pgm"
    masque.write_bytes(f"P5\n{largeur} {hauteur}\n255\n".encode() + alpha.tobytes())
    filtre = (f"[1:v]scale={largeur}:{hauteur},format=yuva420p[room];"
              "[room][2:v]alphamerge[pip];"
              f"[0:v][pip]overlay=W-w-{marge}:{marge}[v]")
    ffmpeg("-i", str(film), "-i", str(groupe), "-i", str(masque), "-filter_complex", filtre,
           "-map", "[v]", "-map", "0:a:0", *enc, "-c:a", "copy", "-movflags", "+faststart", str(ensemble))


class Studio:
    """The open project can change on the way (library on the site)."""

    def __init__(self, racine: Path, projet: Projet | None):
        self.racine = racine
        self.projet = projet
        self.preparation = Preparations(racine)

    def ouvrir(self, dossier: str) -> None:
        cible = (self.racine / dossier).resolve()
        if cible.parent != self.racine.resolve() or not (cible / "projet.json").exists():
            raise ValueError(f"video not found: {dossier}")
        self.projet = Projet(cible)
        self.projet.marquer_ouvert()

    def dossier_projet(self, dossier: str) -> Path:
        cible = (self.racine / dossier).resolve()
        if cible.parent != self.racine.resolve() or not (cible / "projet.json").exists():
            raise ValueError(f"video not found: {dossier}")
        return cible

    def album_file(self, dossier, nom):
        exports = self._enfant(self.racine, dossier) / "exports"
        fichier = exports / self._nom_sur(nom)
        if (exports.is_symlink() or fichier.is_symlink() or fichier.suffix != ".mp4"
                or not fichier.is_file() or fichier.resolve().parent != exports.resolve()):
            raise LookupError(nom)
        return fichier

    def nommer_interpretes(self, dossier, nom, noms):
        """Only change the local credits shared by all views of this recording."""
        if not isinstance(noms, list) or not all(isinstance(n, str) and len(n.strip()) <= 40 for n in noms):
            raise ValueError("Invalid names")
        equipe = list(dict.fromkeys(n.strip() for n in noms if n.strip()))
        with VERROU:
            film = self.album_file(dossier, nom)
            meta = film.with_suffix(".json")
            if film.stem.endswith((".people", ".together")) or meta.is_symlink():
                raise LookupError(nom)
            infos = json.loads(meta.read_text(encoding="utf-8")) if meta.exists() else {}
            if not isinstance(infos, dict):
                raise ValueError("Invalid recording metadata")
            infos["equipe"] = equipe
            with tempfile.TemporaryDirectory(dir=film.parent) as tmp:
                sortie = Path(tmp) / meta.name
                sortie.write_text(json.dumps(infos, ensure_ascii=False), encoding="utf-8")
                sortie.replace(meta)
        return equipe

    def deplacer_enregistrement(self, dossier, nom, restaurer=None):
        """Move only the selected album edition. Source media and project takes stay intact."""
        if not isinstance(dossier, str) or not isinstance(nom, str):
            raise ValueError("Invalid recording")
        film = Path(self._nom_sur(nom))
        if film.suffix != ".mp4" or film.stem.endswith((".people", ".together")):
            raise LookupError(nom)
        if restaurer is not None and (not isinstance(restaurer, str) or not re.fullmatch("[0-9a-f]{32}", restaurer)):
            raise ValueError("Invalid undo reference")
        with VERROU:
            exports = self._enfant(self.racine, dossier) / "exports"
            bin_dir = exports / ".removed"
            token = restaurer or uuid.uuid4().hex
            entry = bin_dir / token
            if exports.is_symlink() or bin_dir.is_symlink() or entry.is_symlink():
                raise LookupError(nom)
            source, target = (entry, exports) if restaurer else (exports, entry)
            if not (source / film).is_file():
                raise LookupError(nom)
            files = [film.with_suffix(ext) for ext in (".mp4", ".people.mp4", ".together.mp4", ".json", ".wav")]
            for f in files:
                if (source / f).is_symlink() or (target / f).is_symlink():
                    raise LookupError(nom)
                if (target / f).exists():
                    raise FileExistsError(f.name)
            if not restaurer:
                entry.mkdir(parents=True)
            moved = []
            try:
                # The film is the album index. Remove it first and restore it last.
                for f in (reversed(files) if restaurer else files):
                    if (source / f).is_file():
                        (source / f).rename(target / f)
                        moved.append(f)
            except OSError:
                for f in reversed(moved):
                    (target / f).rename(source / f)
                raise
            if restaurer:
                entry.rmdir()
            return {"token": token}

    def album(self):
        with VERROU:
            return self._editions()

    def _editions(self):
        editions = []
        for projet in lister_projets(self.racine):
            dossier = projet["dossier"]
            try:
                exports = self._enfant(self.racine, dossier) / "exports"
            except LookupError:
                continue
            if exports.is_symlink():
                continue
            for film in exports.glob("*.mp4"):
                if film.stem.endswith((".people", ".together")) or film.is_symlink() or not film.is_file():
                    continue
                meta = film.with_suffix(".json")
                try:
                    infos = {} if meta.is_symlink() else json.loads(meta.read_text(encoding="utf-8"))
                except (ValueError, OSError):
                    infos = {}
                vues = {}
                for nom, suffixe in (("together", ".together.mp4"), ("film", ".mp4"), ("people", ".people.mp4")):
                    try:
                        vues[nom] = self.album_file(dossier, film.with_suffix(suffixe).name).name
                    except LookupError:
                        continue
                if "film" in vues:
                    editions.append({"dossier": dossier, "titre": infos.get("titre") or projet["titre"],
                                     "equipe": infos.get("equipe", []), "date": film.stat().st_mtime,
                                     "photo": projet["photo"], "vues": vues})
        return sorted(editions, key=lambda x: -x["date"])

    # ------------------------------------------------------------ bin
    # Deleting a video destroys nothing: its folder moves to <root>/.corbeille/<folder>-<YYYYMMDD-HHMMSS>,
    # from where it can be restored (Undo in the toast, or "Bin" at the bottom of the library).
    @property
    def corbeille(self) -> Path:
        return self.racine / ".corbeille"

    @staticmethod
    def _nom_sur(nom: str) -> str:
        """A single folder name, never a path: no /, \\, .., nor hidden folder."""
        if (not nom or nom != nom.strip() or nom.startswith(".") or any(c in nom for c in "/\\\0:")
                or len(nom) > 255):
            raise LookupError(nom)
        return nom

    def _enfant(self, parent: Path, nom: str) -> Path:
        cible = parent / self._nom_sur(nom)
        if (cible.is_symlink() or cible.resolve().parent != parent.resolve()
                or not (cible / "projet.json").is_file()):
            raise LookupError(nom)
        return cible

    def supprimer(self, dossier: str) -> dict:
        """-> {nom} in the bin. LookupError: not a video; RuntimeError: being prepared (409)."""
        with self.preparation.verrou, VERROU:
            cible = self._enfant(self.racine, dossier)
            if any(p.etat == "en_cours" and p.dossier == cible.name for p in self.preparation.file):
                raise RuntimeError("this video is being prepared: cancel the preparation first")
            self.corbeille.mkdir(exist_ok=True)
            nom = f"{cible.name}-{time.strftime('%Y%m%d-%H%M%S')}"
            dest, i = self.corbeille / nom, 2
            while dest.exists():
                dest, i = self.corbeille / f"{nom}-{i}", i + 1
            cible.rename(dest)  # same disk: instant move, nothing copied or erased
            if self.projet and self.projet.dir.resolve() == cible.resolve():
                self.projet = None  # the open video is gone: the site goes back to the library
            return {"nom": dest.name, "dossier": cible.name}

    def restaurer(self, nom: str) -> dict:
        """Puts a video from the bin back in the library (name taken: suffix -2, -3…)."""
        with self.preparation.verrou, VERROU:
            source = self._enfant(self.corbeille, nom)
            m = re.fullmatch(r"(.+)-\d{8}-\d{6}(?:-\d+)?", source.name)
            base = m.group(1) if m else source.name
            dest, i = self.racine / base, 2
            while dest.exists():
                dest, i = self.racine / f"{base}-{i}", i + 1
            source.rename(dest)
            return {"dossier": dest.name}

    def lister_corbeille(self) -> list[dict]:
        if not self.corbeille.is_dir():
            return []
        vues = []
        for f in self.corbeille.glob("*/projet.json"):
            m = re.fullmatch(r"(.+)-(\d{8}-\d{6})(?:-\d+)?", f.parent.name)
            try:
                titre = json.loads(f.read_text(encoding="utf-8")).get("titre")
            except (OSError, ValueError):
                titre = None
            try:
                quand = time.mktime(time.strptime(m.group(2), "%Y%m%d-%H%M%S")) if m else f.parent.stat().st_mtime
            except ValueError:
                quand = f.parent.stat().st_mtime
            vues.append({"nom": f.parent.name, "titre": titre or (m.group(1) if m else f.parent.name),
                         "supprime_le": quand})
        return sorted(vues, key=lambda v: -v["supprime_le"])


def options_export(o):
    return dict(voix_originales=bool(o.get("voix_originales", False)), auto_niveau=bool(o.get("auto_niveau", True)),
                volume_fond=borne(o.get("volume_fond", 1.0), 0.0, 2.0, 1.0),
                volume_voix=borne(o.get("volume_voix", 1.0), 0.0, 2.0, 1.0))


def handler(studio: Studio):
    class H(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _json(self, obj, code=200):
            body = json.dumps(obj, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _local(self, ecriture: bool) -> bool:
            """Only the studio site may talk to the server (blocks other sites and DNS rebinding)."""
            port = self.server.server_address[1]
            permis = {f"localhost:{port}", f"127.0.0.1:{port}"}
            origine = self.headers.get("Origin")
            if self.headers.get("Host", "").lower() in permis and not (
                    ecriture and origine is not None and origine.lower() not in {f"http://{h}" for h in permis}):
                return True
            self.send_error(403)
            return False

        def _corps(self) -> bytes:
            return self.rfile.read(int(self.headers.get("Content-Length", 0)))

        def _fichier(self, chemin: Path, corps: bool = True):
            if not chemin.is_file():
                return self.send_error(404)
            taille = chemin.stat().st_size
            typ = (TYPES.get(chemin.suffix.lower()) or mimetypes.guess_type(chemin.name)[0]
                   or "application/octet-stream")
            debut, fin = 0, taille - 1
            plage = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
            if plage:  # Safari and Chrome need it to seek in the video
                if plage.group(1):
                    debut = int(plage.group(1))
                    fin = int(plage.group(2)) if plage.group(2) else taille - 1
                else:
                    debut = taille - int(plage.group(2))
                # Short responses: otherwise Chrome keeps half-read connections open, the 6
                # connections per site end up blocked and the video stays black after a seek.
                fin = min(fin, taille - 1, debut + MORCEAU - 1)
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {debut}-{fin}/{taille}")
            else:
                self.send_response(200)
            self.send_header("Content-Type", typ)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(fin - debut + 1))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            if not corps:
                return
            with open(chemin, "rb") as f:
                f.seek(debut)
                reste = fin - debut + 1
                try:
                    while reste > 0:
                        bloc = f.read(min(1 << 20, reste))
                        if not bloc:
                            break
                        self.wfile.write(bloc)
                        reste -= len(bloc)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        def do_HEAD(self):
            self.do_GET(corps=False)

        def do_GET(self, corps: bool = True):
            if not self._local(False):
                return
            chemin = unquote(urlparse(self.path).path)
            projet = studio.projet

            if chemin == "/api/projet":
                return self._json(projet.lire() if projet else {"aucun": True})
            if chemin == "/api/equipe":
                return self._json(lire_equipe())
            if chemin == "/api/reglages":
                return self._json(lire_reglages())
            if chemin == "/api/projets":
                dialogue = parse_qs(urlparse(self.path).query).get("dialogue") == ["1"]
                return self._json({"projets": lister_projets(studio.racine, dialogue=dialogue),
                                   "ouvert": projet.dir.name if projet else None,
                                   "corbeille": len(studio.lister_corbeille())})
            if chemin == "/api/corbeille":
                return self._json({"corbeille": studio.lister_corbeille()})
            if chemin == "/api/preparation":
                return self._json(studio.preparation.statut())
            if chemin == "/api/preparations":
                return self._json(studio.preparation.liste())
            if chemin == "/api/album":
                return self._json({"editions": studio.album()})
            if chemin == "/api/album/video":
                q = parse_qs(urlparse(self.path).query)
                try:
                    return self._fichier(studio.album_file(q["dossier"][0], q["nom"][0]), corps)
                except (LookupError, OSError):
                    return self.send_error(404)
            if chemin == "/api/vignette":
                q = parse_qs(urlparse(self.path).query)
                try:  # ?projet=…: thumbnail of another video in the library
                    dossier = studio.dossier_projet(q["projet"][0]) if "projet" in q else projet and projet.dir
                    if not dossier:
                        return self.send_error(404)
                    return self._fichier(vignette(dossier, float(q.get("t", ["0"])[0])), corps)
                except (ValueError, OSError, RuntimeError, subprocess.CalledProcessError):
                    return self.send_error(404)
            if chemin in ("/characters.html", "/lines.html", "/personnages.html", "/repliques.html"):
                self.send_response(302)
                self.send_header("Location", "/#/library")
                self.end_headers()
                return
            if chemin == "/":
                chemin = "/index.html"
            for prefixe in ("/media/", "/prises/", "/exports/"):
                if chemin.startswith(prefixe):
                    if not projet:
                        return self.send_error(404)
                    cible = (projet.dir / chemin.lstrip("/")).resolve()
                    if projet.dir.resolve() not in cible.parents or ".removed" in cible.parts:
                        return self.send_error(403)
                    return self._fichier(cible, corps)
            cible = (APP / chemin.lstrip("/")).resolve()
            if APP.resolve() not in cible.parents:
                return self.send_error(403)
            return self._fichier(cible, corps)

        def _album_change(self, undo=False):
            try:
                data = json.loads(self._corps())
                token = data["token"] if undo else None
                if undo and token is None:
                    raise ValueError()
                result = studio.deplacer_enregistrement(data["dossier"], data["nom"], token)
                return self._json(result)
            except LookupError:
                return self._json({"erreur": "Recording not found."}, 404)
            except (TypeError, ValueError):
                return self._json({"erreur": "Invalid recording."}, 400)
            except FileExistsError:
                return self._json({"erreur": "A recording with that name already exists."}, 409)
            except OSError:
                return self._json({"erreur": "Could not move the recording."}, 500)

        def do_PUT(self):
            if not self._local(True):
                return
            chemin = urlparse(self.path).path

            if chemin == "/api/album/restore":
                return self._album_change(undo=True)
            if chemin == "/api/album/speakers":
                try:
                    d = json.loads(self._corps())
                    noms = studio.nommer_interpretes(d["dossier"], d["nom"], d["equipe"])
                    return self._json({"equipe": noms})
                except LookupError:
                    return self._json({"erreur": "Recording not found."}, 404)
                except (ValueError, TypeError, AttributeError):
                    return self._json({"erreur": "Check the names and try again."}, 400)
                except OSError:
                    return self._json({"erreur": "Could not save these names."}, 500)
            if chemin == "/api/projet" and studio.projet:
                projet = studio.projet
                dossier = parse_qs(urlparse(self.path).query).get("dossier", [projet.dir.name])[0]
                if dossier != projet.dir.name:
                    return self._json({"erreur": "A different video is open."}, 412)
                data = projet.sauver(json.loads(self._corps()))
                return self._json(data, 409 if data.get("perime") else 200)
            if chemin == "/api/equipe":
                return self._json(ecrire_equipe(json.loads(self._corps())))
            if chemin == "/api/reglages":
                return self._json(ecrire_reglages(json.loads(self._corps())))
            self.send_error(404)

        def do_POST(self):
            if not self._local(True):
                return
            url = urlparse(self.path)
            q = parse_qs(url.query)
            projet = studio.projet
            try:

                if url.path == "/api/televerser":
                    return self._json({"chemin": str(self._televerser(q["nom"][0]))})
                if url.path == "/api/preparer":
                    return self._json(studio.preparation.ajouter(json.loads(self._corps() or b"{}")))
                if m := re.fullmatch(r"/api/preparations/(\w+)/annuler", url.path):
                    try:
                        return self._json(studio.preparation.annuler(m.group(1)))
                    except KeyError:
                        return self._json({"erreur": "unknown preparation"}, 404)
                if url.path == "/api/reglages":
                    return self._json(ecrire_reglages(json.loads(self._corps())))
                # /api/projets/<folder>/supprimer and /api/corbeille/<name>/restaurer: a single segment,
                # decoded then checked (Studio._nom_sur, _enfant); ../, absolute paths, %2e%2e, %2f -> 404
                if m := re.fullmatch(r"/api/(projets|corbeille)/([^/]+)/(supprimer|restaurer)", url.path):
                    if (m.group(1), m.group(3)) not in (("projets", "supprimer"), ("corbeille", "restaurer")):
                        return self.send_error(404)
                    try:
                        nom = unquote(m.group(2), errors="strict")
                        return self._json(studio.supprimer(nom) if m.group(3) == "supprimer"
                                          else studio.restaurer(nom))
                    except (LookupError, UnicodeDecodeError):
                        return self._json({"erreur": "video not found"}, 404)
                    except RuntimeError as e:
                        return self._json({"erreur": str(e)}, 409)
                if url.path == "/api/ouvrir":
                    studio.ouvrir(json.loads(self._corps())["dossier"])
                    return self._json({"ok": True})
                if not projet:
                    raise RuntimeError("no video is open")
                if url.path == "/api/prise":
                    prise = projet.ajouter_prise(self._corps(), q["replique"][0], float(q["debut"][0]),
                                                 q.get("par", [""])[0])
                    return self._json(prise)
                if url.path == "/api/export":
                    return self._json(projet.exporter(**options_export(json.loads(self._corps() or b"{}"))))
                if url.path == "/api/session":
                    return self._session(q)
            except ErreurCamera as e:
                return self._json({"erreur": str(e), "camera": False}, 422)
            except Exception as e:  # the error is shown on the site
                return self._json({"erreur": str(e)}, 500)
            self.send_error(404)

        def _session(self, q):
            # Two consecutive blobs. Stream to local temporary files, never buffer the video in RAM.
            projet = studio.projet
            if not projet or q["dossier"][0] != projet.dir.name:
                return self._json({"erreur": "A different video is open. Reopen this scene."}, 409)
            taille = int(self.headers["Content-Length"])
            audio = int(self.headers["X-Audio-Bytes"])
            if not 44 < audio <= taille <= 1024 ** 3 or audio > 256 * 1024 ** 2:
                return self._json({"erreur": "Invalid recording size."}, 413)
            o = json.loads(q["options"][0])
            o["debut"] = borne(o.get("debut"), -60, 86400, 0)
            o["camera"] = borne(o.get("camera"), -60, 86400, 0)
            with tempfile.TemporaryDirectory() as tmp:
                micro = Path(tmp) / "mic.wav"
                camera = Path(tmp) / "camera" if taille > audio else None
                for fichier, reste in ((micro, audio), (camera, taille - audio)):
                    if not fichier:
                        continue
                    with fichier.open("wb") as sortie:
                        while reste:
                            bloc = self.rfile.read(min(1 << 20, reste))
                            if not bloc:
                                raise ValueError("Recording interrupted")
                            sortie.write(bloc)
                            reste -= len(bloc)
                return self._json(projet.exporter(**options_export(o), session=(micro, camera, o)))

        def _televerser(self, nom: str) -> Path:
            """Video picked on the site: copied in chunks (it can be several GB)."""
            nom = re.sub(r"[^\w.\- ]+", "_", Path(nom).name).strip() or "video.mp4"
            dossier = studio.racine / "_videos"
            dossier.mkdir(parents=True, exist_ok=True)
            dest = dossier / nom
            reste = int(self.headers.get("Content-Length", 0))
            with open(dest, "wb") as f:
                while reste > 0:
                    bloc = self.rfile.read(min(1 << 20, reste))
                    if not bloc:
                        break
                    f.write(bloc)
                    reste -= len(bloc)
            return dest

        def do_DELETE(self):
            if not self._local(True):
                return
            url = urlparse(self.path)
            if url.path == "/api/album/recording":
                return self._album_change()
            if url.path.startswith("/api/prise/") and studio.projet:
                studio.projet.supprimer_prise(url.path.rsplit("/", 1)[1])
                return self._json({"ok": True})
            self.send_error(404)

    return H


def port_libre(depart: int) -> int:
    for port in range(depart, depart + 50):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    raise RuntimeError("no free port")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    # English flags; the original French spellings stay accepted as aliases.
    p.add_argument("projet", type=Path, metavar="FOLDER", help="a project folder, or the folder that holds the projects")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-browser", "--pas-de-navigateur", dest="pas_de_navigateur", action="store_true",
                   help="do not open a browser window")
    p.add_argument("--export", "--exporter", dest="exporter", action="store_true",
                   help="export the dubbed video, then quit")
    p.add_argument("--with-original-voices", "--avec-voix-originales", dest="avec_voix_originales",
                   action="store_true", help="on export, keep the original voices on lines nobody dubbed")
    a = p.parse_args()
    dossier = a.projet.expanduser().resolve()
    if (dossier / "projet.json").exists():
        racine, projet = dossier.parent, Projet(dossier)
    else:  # projects folder: reopen the last modified one (or none: the site offers to prepare one)
        racine = dossier
        racine.mkdir(parents=True, exist_ok=True)
        recents = lister_projets(racine)
        projet = Projet(racine / recents[0]["dossier"]) if recents else None
    if projet and not a.exporter:
        projet.marquer_ouvert()

    if a.exporter:
        if not projet:
            sys.exit(f"no project in {dossier}")
        print(json.dumps(projet.exporter(voix_originales=a.avec_voix_originales), ensure_ascii=False))
        return

    port = port_libre(a.port)
    url = f"http://localhost:{port}/"
    class StudioHTTPServer(ThreadingHTTPServer):
        # A browser may request many thumbnails alongside the initial scripts.
        request_queue_size = 128

    serveur = StudioHTTPServer(("127.0.0.1", port), handler(Studio(racine, projet)))
    print(f"[dubbing] studio open at {url}  (Ctrl+C to stop)", flush=True)
    if not a.pas_de_navigateur:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

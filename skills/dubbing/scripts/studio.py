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


def lister_projets(racine: Path) -> list[dict]:
    projets = []
    for f in racine.glob("*/projet.json"):
        if f.parent.name.startswith("."):  # .corbeille (bin) and hidden folders
            continue
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        modifie = f.stat().st_mtime
        projets.append({"dossier": f.parent.name, "titre": d.get("titre") or f.parent.name,
                        "duree": d.get("duree"), "repliques": len(d.get("repliques", [])),
                        "doublees": len({p["replique"] for p in d.get("prises", [])}),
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
                 volume_fond: float = 1.0, volume_voix: float = 1.0) -> dict:
        data = self.lire()
        media = self.dir / "media"
        fond, _ = sf.read(str(media / "fond.wav"), dtype="float32", always_2d=True)
        voix, _ = sf.read(str(media / "voix.wav"), dtype="float32", always_2d=True)
        n = len(fond)
        sortie = fond[:, :2] * volume_fond
        masque = np.ones(n, dtype="float32")  # 1 = keep the original voice
        doublees = 0

        prises = {}
        for p in data["prises"]:
            if p.get("choisie") or p["replique"] not in prises:
                prises[p["replique"]] = p

        for r in data["repliques"]:
            p = prises.get(r["id"])
            if not p:
                continue
            doublees += 1
            a, b = r["start"] - 0.35, r["end"] + 0.6  # useful window around the line
            fade = int(0.04 * SR)
            ia, ib = max(0, int(a * SR)), min(n, int(b * SR))
            m = np.zeros(max(0, ib - ia), dtype="float32")
            k = min(fade, len(m) // 2)
            if k:  # fade to cut the original voice without a click
                m[:k] = np.linspace(1, 0, k)
                m[-k:] = np.linspace(0, 1, k)
            masque[ia:ib] = np.minimum(masque[ia:ib], m)

            take, _ = sf.read(str(self.dir / p["fichier"]), dtype="float32")
            if take.ndim > 1:
                take = take.mean(1)
            # put sample 0 of the take at time p["debut"] of the video
            pos = int(round(p["debut"] * SR))
            t0, t1 = max(ia, pos), min(ib, pos + len(take))
            if t1 <= t0:
                continue
            bout = take[t0 - pos: t1 - pos].copy()
            env = np.ones_like(bout)
            k = min(fade, len(bout) // 2)  # take fade in / fade out
            if k:
                env[:k] = np.linspace(0, 1, k)
                env[-k:] = np.linspace(1, 0, k)
            bout *= env
            if auto_niveau:
                ra, rb = int(r["start"] * SR), int(r["end"] * SR)
                ref = np.sqrt(np.mean(voix[ra:rb] ** 2) + 1e-12)
                act = np.sqrt(np.mean(bout ** 2) + 1e-12)
                bout *= float(np.clip(ref / act, 0.25, 8.0))
            sortie[t0:t1] += (bout * volume_voix)[:, None]

        if voix_originales:
            sortie += voix[:n, :2] * masque[:, None] * volume_voix

        crete = float(np.abs(sortie).max())
        if crete > 0.98:  # soft limiter rather than clipping
            sortie = np.tanh(sortie / crete * 1.2) / np.tanh(1.2) * 0.98

        nom = re.sub(r"[^\w-]+", "-", data.get("titre", "dub")).strip("-")[:40] or "dub"
        stamp = time.strftime("%Y%m%d-%H%M%S")
        wav = self.dir / "exports" / f"{nom}-dub-{stamp}.wav"
        mp4 = wav.with_suffix(".mp4")
        sf.write(str(wav), sortie, SR)
        ffmpeg("-i", str(media / "video.mp4"), "-i", str(wav), "-map", "0:v:0", "-map", "1:a:0",
               "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest",
               "-movflags", "+faststart", str(mp4))
        return {"video": f"exports/{mp4.name}", "audio": f"exports/{wav.name}",
                "repliques_doublees": doublees, "repliques": len(data["repliques"]),
                "chemin": str(mp4)}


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
                return self._json({"projets": lister_projets(studio.racine),
                                   "ouvert": projet.dir.name if projet else None,
                                   "corbeille": len(studio.lister_corbeille())})
            if chemin == "/api/corbeille":
                return self._json({"corbeille": studio.lister_corbeille()})
            if chemin == "/api/preparation":
                return self._json(studio.preparation.statut())
            if chemin == "/api/preparations":
                return self._json(studio.preparation.liste())
            if chemin == "/api/vignette":
                q = parse_qs(urlparse(self.path).query)
                try:  # ?projet=…: thumbnail of another video in the library
                    dossier = studio.dossier_projet(q["projet"][0]) if "projet" in q else projet and projet.dir
                    if not dossier:
                        return self.send_error(404)
                    return self._fichier(vignette(dossier, float(q.get("t", ["0"])[0])), corps)
                except (ValueError, OSError, RuntimeError, subprocess.CalledProcessError):
                    return self.send_error(404)
            if chemin == "/":
                chemin = "/index.html"
            for prefixe in ("/media/", "/prises/", "/exports/"):
                if chemin.startswith(prefixe):
                    if not projet:
                        return self.send_error(404)
                    cible = (projet.dir / chemin.lstrip("/")).resolve()
                    if projet.dir.resolve() not in cible.parents:
                        return self.send_error(403)
                    return self._fichier(cible, corps)
            cible = (APP / chemin.lstrip("/")).resolve()
            if APP.resolve() not in cible.parents:
                return self.send_error(403)
            return self._fichier(cible, corps)

        def do_PUT(self):
            if not self._local(True):
                return
            chemin = urlparse(self.path).path
            if chemin == "/api/projet" and studio.projet:
                data = studio.projet.sauver(json.loads(self._corps()))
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
                    o = json.loads(self._corps() or b"{}")
                    return self._json(projet.exporter(
                        voix_originales=bool(o.get("voix_originales", False)),
                        auto_niveau=bool(o.get("auto_niveau", True)),
                        volume_fond=borne(o.get("volume_fond", 1.0), 0.0, 2.0, 1.0),
                        volume_voix=borne(o.get("volume_voix", 1.0), 0.0, 2.0, 1.0)))
            except Exception as e:  # the error is shown on the site
                return self._json({"erreur": str(e)}, 500)
            self.send_error(404)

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
    serveur = ThreadingHTTPServer(("127.0.0.1", port), handler(Studio(racine, projet)))
    print(f"[dubbing] studio open at {url}  (Ctrl+C to stop)", flush=True)
    if not a.pas_de_navigateur:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

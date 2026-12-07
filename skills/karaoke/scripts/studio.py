# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "soundfile"]
# ///
"""Local karaoke studio: serves the site (assets/studio), prepares songs, keeps tonight's choices,
makes the friends' stickers and runs the video export.

Usage (macOS, Windows, Linux):
  uv run studio.py SONGS_FOLDER [--port 8766] [--no-browser]

The folder holds one song per subfolder (written by prepare.py), soiree.json (order, transitions,
friends, export options), amis/ (photos and stickers) and exports/ (videos). Heavy jobs run in
`uv run` subprocesses: prepare.py (Demucs, Whisper), sticker.py (rembg), render.py (skia).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import mimetypes
import os
import random
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import uuid
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
import bg_generator  # noqa: E402
import mixing  # noqa: E402
from keywords import objet_du_mot  # noqa: E402

APP = SCRIPTS.parent / "assets" / "studio"
VERROU = threading.RLock()
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".js": "text/javascript; charset=utf-8", ".json": "application/json; charset=utf-8",
         ".svg": "image/svg+xml", ".woff2": "font/woff2", ".ttf": "font/ttf", ".mp4": "video/mp4",
         ".wav": "audio/wav", ".jpg": "image/jpeg", ".png": "image/png", ".txt": "text/plain; charset=utf-8"}
MAX_JSON = 20 * 1024 * 1024        # max JSON body (a long song's lyrics fit in < 1 MB)
MAX_PHOTO = 40 * 1024 * 1024

# Phrases shown in the site when a job fails.
# prepare.py prints the same phrases ("[karaoke] erreur : …"); these patterns catch the rest.
LIEN = "This link has no video or sound we can use."
PAS_AUDIO = "This file isn't audio or video."
DEBUT_FIN = "The start must be before the end."
DEBUT_APRES = "The start is after the end of the song."
INTROUVABLE = "We can't find this file."
NODE = "To read YouTube links, install Node.js (nodejs.org), then try again."
GENERIQUE = "Something went wrong while preparing this song."
PAS_DE_PERSONNE = "No person found in this photo."
DEJA = "This song is already being prepared."
MOTIFS_PREPARATION = [
    (r"No supported JavaScript runtime|JavaScript runtime|--js-runtimes|n challenge solving failed", NODE),
    (r"Unsupported URL|is not a valid URL|No video formats found|Unable to extract|Video unavailable|"
     r"HTTP Error 4\d\d|Requested format is not available|Unable to download webpage|"
     r"nodename nor servname|Name or service not known|Failed to resolve|getaddrinfo failed", LIEN),
    (r"Invalid data found when processing input|does not contain any stream|moov atom not found|"
     r"could not find codec parameters|Output file .* does not contain any stream", PAS_AUDIO),
    (r"fichier introuvable|No such file or directory", INTROUVABLE),
]
MOTIFS_EXPORT = [(r"No space left on device", "the disk is full. Free some space, then try again."),
                 (r"No such file or directory|FileNotFoundError", "a file it needs is missing. Prepare the song again."),
                 (r"MemoryError|Cannot allocate memory", "the computer ran out of memory. Close other apps, then try again.")]


class Introuvable(LookupError):
    """Unknown song, task or friend: 404."""

    def __init__(self, nom: str, quoi: str = "song"):
        super().__init__(nom)
        self.phrase = f"We can't find this {quoi}."


class Refus(Exception):
    """Request refused with a phrase for the site (400, 409 for a conflict, 413 for an upload that is too big)."""

    def __init__(self, message: str, code: int = 400):
        super().__init__(message)
        self.code = code


def uv() -> str:
    chemin = shutil.which("uv")
    if not chemin:
        raise RuntimeError("uv not found in the PATH")
    return chemin


def env_enfant() -> dict:
    """Subprocesses use UTF-8 everywhere (on Windows, accented titles would otherwise break the logs)."""
    return {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}


def arreter(proc: subprocess.Popen) -> None:
    """Stops a subprocess and its children (uv -> Python -> ffmpeg…)."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, timeout=15)
        else:
            os.killpg(proc.pid, signal.SIGTERM)
    except (OSError, subprocess.SubprocessError):
        pass


def ecrire_json(f: Path, data) -> None:
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1, allow_nan=False), encoding="utf-8")
    tmp.replace(f)


def nombre(x, nom: str, mini: float | None = None, maxi: float | None = None) -> float:
    """A real finite number from the site (not a bool, text or NaN), clamped between mini and maxi."""
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
        raise Refus(f"{nom} must be a number.")
    x = float(x)
    if mini is not None:
        x = max(mini, x)
    if maxi is not None:
        x = min(maxi, x)
    return x


def secondes(txt: str) -> float:
    s = 0.0
    for part in txt.split(":"):
        s = s * 60 + float(part)
    return s


def sonder(f: Path) -> float | None:
    """Audio duration of a file (ffprobe). None if ffprobe is missing; Refus if the file has no audio."""
    if not shutil.which("ffprobe"):
        return None
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
                            "stream=codec_type:format=duration", "-of", "json", str(f)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    try:
        info = json.loads(r.stdout or "{}")
    except ValueError:
        info = {}
    if r.returncode != 0 or not info.get("streams"):
        raise Refus(PAS_AUDIO)
    try:
        return float(info.get("format", {}).get("duration"))
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- background jobs
class Tache:
    """A subprocess followed line by line (preparation, sticker, thumbnails, export)."""

    def __init__(self, genre: str, cmd: list[str], titre: str = "", cle: str = ""):
        self.id = uuid.uuid4().hex[:8]
        self.genre, self.cmd, self.titre, self.cle = genre, cmd, titre, cle
        self.proc: subprocess.Popen | None = None
        self.etat = "attente"  # attente | en_cours | fini | erreur | annule
        self.journal: list[str] = []
        self.etape, self.fraction = 0, 0.0
        self.barres, self.dernier_pc = 0, 0.0  # progress bars already finished in this step
        self.debut = self.fin = None
        self.resultat: dict = {}
        self.dossier: str | None = None
        self.locale = True
        self.message: str | None = None   # "[karaoke] erreur : …" printed by the script
        self.source = ""                  # preparation: the link or path (duplicate guard)
        self.televerse: Path | None = None  # preparation: the copy in _fichiers/, deleted at the end
        self.chansons: list[str] = []     # export: the songs in the video
        self.sortie: Path | None = None   # export: the video
        self.signature = None             # thumbnails: project state at launch

    def lire(self, ligne: str) -> None:
        texte = ligne.removeprefix("[karaoke] ")
        if m := re.match(r"étape (\d)/4", texte):
            self.etape, self.fraction, self.barres, self.dernier_pc = int(m.group(1)), 0.0, 0, 0.0
        if m := re.search(r"(\d{1,3})%\|", ligne):
            pc = min(int(m.group(1)), 100) / 100
            if self.genre == "preparation" and self.etape == 2:  # Demucs htdemucs_ft: 4 models, 4 bars
                if pc < self.dernier_pc - 0.2:
                    self.barres += 1
                self.dernier_pc = pc
                self.fraction = min(1.0, (self.barres + pc) / 4)
            else:
                self.fraction = pc if self.genre == "export" else max(self.fraction, pc)
        if m := re.match(r"titre : (.+)", texte):
            self.titre = m.group(1).strip()
        if m := re.match(r"dossier : (.+)", texte):
            self.dossier = m.group(1).strip()
        if m := re.match(r"erreur : (.+)", texte):
            self.message = m.group(1).strip()

    def pourcent(self) -> int:
        if self.etat == "fini":
            return 100
        if self.genre == "export":
            return int(self.fraction * 99)
        poids = [3 if self.locale else 10, 55, 25, 10]
        fait = sum(poids[: max(0, self.etape - 1)]) + (poids[self.etape - 1] * self.fraction if self.etape else 0)
        return max(0, min(99, int(fait * 100 / sum(poids))))

    def phrase(self) -> str:
        """The plain phrase for a failed job in the site; the raw log goes in "details"."""
        brut = "\n".join(self.journal[-60:])
        if self.genre == "sticker":
            return PAS_DE_PERSONNE if PAS_DE_PERSONNE in brut else (self.message or "We couldn't make a sticker from this photo.")
        if self.genre == "export":
            if self.message:
                return self.message if self.message.startswith("The export stopped") else f"The export stopped: {self.message}"
            raison = next((p for m, p in MOTIFS_EXPORT if re.search(m, brut)), "something went wrong.")
            return f"The export stopped: {raison}"
        if self.genre == "preparation":
            if self.message:
                return self.message
            for motif, phrase in MOTIFS_PREPARATION:
                if re.search(motif, brut, re.I):
                    if phrase == NODE and any(shutil.which(js) for js in ("node", "deno", "bun")):
                        continue
                    return phrase
            return GENERIQUE
        return self.message or "Something went wrong."

    def vue(self) -> dict:
        return {"id": self.id, "genre": self.genre, "titre": self.titre, "etat": self.etat, "etape": self.etape,
                "pourcent": self.pourcent(), "debut": self.debut, "fin": self.fin, "dossier": self.dossier,
                "cle": self.cle, "resultat": self.resultat,
                "erreur": self.phrase() if self.etat == "erreur" else None,
                "details": "\n".join(self.journal[-15:]) if self.etat in ("erreur", "annule") else "",
                "derniere_ligne": self.journal[-1] if self.journal else ""}


class File:
    """One queue per kind of job: only one preparation (or one export) runs at a time.
    apres(t) follows a finished job, echec(t) a failed or cancelled one (cleanup)."""

    def __init__(self, apres=None, echec=None):
        self.taches: list[Tache] = []
        self.apres, self.echec = apres, echec

    def ajouter(self, t: Tache) -> Tache:
        with VERROU:
            self.taches.append(t)
            self._suivante()
        return t

    def _suivante(self) -> None:
        with VERROU:
            if any(t.etat == "en_cours" for t in self.taches):
                return
            t = next((t for t in self.taches if t.etat == "attente"), None)
            if not t:
                return
            t.etat, t.debut = "en_cours", time.time()
            extra = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt"
                     else {"start_new_session": True})  # cancelling also stops uv, Python and their children
            try:
                t.proc = subprocess.Popen(t.cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                          encoding="utf-8", errors="replace", bufsize=1, env=env_enfant(), **extra)
            except OSError as e:
                t.journal.append(str(e))
                t.etat, t.fin = "erreur", time.time()
                self._suite(t)
                return self._suivante()
        threading.Thread(target=self._suivre, args=(t,), daemon=True).start()

    def _suite(self, t: Tache) -> None:
        rappel = self.apres if t.etat == "fini" else self.echec if t.etat in ("erreur", "annule") else None
        if rappel:
            try:
                rappel(t)
            except Exception as e:  # noqa: BLE001 — a callback must not block the queue
                t.journal.append(f"after: {e}")

    def _suivre(self, t: Tache) -> None:
        for ligne in t.proc.stdout:
            ligne = ligne.rstrip()
            if not ligne:
                continue
            if ligne.startswith("{"):
                try:
                    t.resultat = json.loads(ligne)
                    continue
                except ValueError:
                    pass
            ligne = ligne.split("\r")[-1][-300:]
            with VERROU:
                if t.etat == "annule":
                    continue
                t.journal.append(ligne)
                del t.journal[:-200]
                t.lire(ligne)
        code = t.proc.wait()
        with VERROU:
            if t.etat == "en_cours":
                t.etat = "fini" if code == 0 else "erreur"
            t.fin = t.fin or time.time()
        self._suite(t)
        with VERROU:
            self._suivante()

    def trouver(self, tid: str) -> Tache:
        t = next((t for t in self.taches if t.id == tid), None)
        if not t:
            raise Introuvable(tid, "task")
        return t

    def annuler(self, tid: str) -> dict:
        with VERROU:
            t = self.trouver(tid)
            if t.etat in ("attente", "en_cours"):
                arret = t.etat == "en_cours"
                t.etat, t.fin = "annule", time.time()
                if arret and t.proc and t.proc.poll() is None:
                    arreter(t.proc)  # cleanup happens when the process has finished (_suivre)
                elif not arret:
                    self._suite(t)
            return t.vue()

    def oublier(self, tid: str) -> Tache:
        """Removes a finished, failed or cancelled job from the list."""
        with VERROU:
            t = self.trouver(tid)
            if t.etat in ("attente", "en_cours"):
                raise Refus("This is still running: cancel it first.", 409)
            self.taches.remove(t)
            return t

    def actives(self) -> list[Tache]:
        with VERROU:
            return [t for t in self.taches if t.etat in ("attente", "en_cours")]

    def vues(self) -> list[dict]:
        with VERROU:
            return [t.vue() for t in self.taches]


# ---------------------------------------------------------------- the studio
class Studio:
    def __init__(self, racine: Path):
        self.racine = racine
        self.preparations = File(apres=self._apres_preparation, echec=self._echec_preparation)
        self.vignettes = File()
        self.stickers = File(apres=self._apres_sticker, echec=self._echec_sticker)
        self.exports = File(apres=self._apres_export, echec=self._echec_export)
        self.alertes: list[str] = []  # damaged files set aside, shown in the site
        self._abimes: set = set()
        self._relancer_stickers()

    def alerter(self, message: str) -> None:
        with VERROU:
            if message not in self.alertes:
                self.alertes.append(message)
            print(f"[karaoke] {message}", file=sys.stderr, flush=True)

    # ------------ safe paths (a single folder name, never a path)
    def _nom_sur(self, nom) -> Path:
        if (not isinstance(nom, str) or not nom or nom.startswith(".") or any(c in nom for c in "/\\\0:")
                or len(nom) > 120):
            raise Introuvable(str(nom))
        cible = self.racine / nom
        if cible.is_symlink() or cible.resolve().parent != self.racine.resolve():
            raise Introuvable(nom)
        return cible

    def chanson(self, nom: str) -> Path:
        cible = self._nom_sur(nom)
        if not (cible / "projet.json").is_file():
            raise Introuvable(nom)
        return cible

    def lire_projet(self, f: Path) -> dict:
        """projet.json; if damaged, a <file>.bad-<date> copy is kept and it is never overwritten."""
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            if not isinstance(d, dict):
                raise ValueError("not an object")
            return d
        except ValueError:
            cle = (str(f), f.stat().st_mtime_ns)
            if cle not in self._abimes:
                self._abimes.add(cle)
                copie = f.with_name(f"{f.name}.bad-{time.strftime('%Y%m%d-%H%M%S')}")
                shutil.copy2(f, copie)
                self.alerter(f"The song file {f.parent.name}/projet.json is damaged: a copy was kept as {copie.name}. "
                             "Prepare the song again, or fix the file.")
            raise Refus(f"This song's file is damaged ({f.parent.name}/projet.json). Prepare the song again.", 409)

    def projet(self, nom: str) -> dict:
        bg_generator.charger_theme(self.racine)  # theme/theme.json, read again when it changes
        with VERROU:
            d = self.lire_projet(self.chanson(nom) / "projet.json")
            if bg_generator.accorder(d):  # the theme changed: unpinned backgrounds follow it
                self.sauver_projet(nom, d)
        return d

    def sauver_projet(self, nom: str, data: dict) -> None:
        ecrire_json(self.chanson(nom) / "projet.json", data)

    # ------------ tonight (soiree.json)
    def soiree(self) -> dict:
        f = self.racine / "soiree.json"
        with VERROU:
            if f.exists():
                try:
                    ok = isinstance(json.loads(f.read_text(encoding="utf-8")), dict)
                except ValueError:
                    ok = False
                if not ok:  # damaged: set aside, never overwritten
                    copie = f.with_name(f"soiree.json.bad-{time.strftime('%Y%m%d-%H%M%S')}")
                    try:
                        f.replace(copie)
                        self.alerter(f"Tonight's settings file (soiree.json) was damaged: a copy was kept as {copie.name} "
                                     "and tonight starts again from scratch.")
                    except OSError:
                        pass
            s = mixing.lire_soiree(self.racine)
        # safe types, whatever the file contains
        for cle, genre, defaut in (("ordre", list, []), ("transitions", dict, {}), ("amis", list, []),
                                   ("qui", dict, {}), ("export", dict, {})):
            if not isinstance(s.get(cle), genre):
                s[cle] = defaut
        s["amis"] = [a for a in s["amis"] if isinstance(a, dict) and isinstance(a.get("id"), str)]
        s["qui"] = {d: [i for i in v if isinstance(i, str)] for d, v in s["qui"].items() if isinstance(v, list)}
        s["export"].pop("guide", None)  # the guide voice is set per song
        noms = {d["dossier"] for d in self.lister()}
        vus = set()
        s["ordre"] = [d for d in s["ordre"] if isinstance(d, str) and d in noms and not (d in vus or vus.add(d))]
        return s

    def guide_commun(self, ordre: list[str]) -> float | None:
        """The guide-voice level shared by tonight's songs, None if they differ ("Mixed")."""
        niveaux = set()
        for nom in ordre:
            try:
                g = self.projet(nom).get("guide")
            except (LookupError, Refus):
                continue
            niveaux.add(round(float(g if isinstance(g, (int, float)) else 0.2), 3))
        return niveaux.pop() if len(niveaux) == 1 else None

    def vue_soiree(self) -> dict:
        s = self.soiree()
        return {**s, "guide_commun": self.guide_commun(s["ordre"]), "alertes": list(self.alertes)}

    def sauver_soiree(self, recu: dict) -> dict:
        """Checks every received field (400 on a wrong type) before writing anything."""
        with VERROU:
            s = self.soiree()
            noms = {d["dossier"] for d in self.lister()}
            if "nom" in recu:
                if not isinstance(recu["nom"], str):
                    raise Refus("The name must be text.")
                s["nom"] = recu["nom"].strip()[:40]
            if "ordre" in recu:
                if not isinstance(recu["ordre"], list) or not all(isinstance(d, str) for d in recu["ordre"]):
                    raise Refus("The order must be a list of songs.")
                s["ordre"] = list(dict.fromkeys(d for d in recu["ordre"] if d in noms))
            if "transitions" in recu:
                tr = recu["transitions"]
                if not isinstance(tr, dict) or not all(isinstance(v, dict) for v in tr.values()):
                    raise Refus("The transitions aren't valid.")
                propres = {}
                for cle, v in tr.items():
                    t = {}
                    if v.get("image") in mixing.IMAGES:
                        t["image"] = v["image"]
                    if v.get("son") in mixing.SONS:
                        t["son"] = v["son"]
                    if v.get("temps") in (4, 8, 16) and not isinstance(v.get("temps"), bool):
                        t["temps"] = v["temps"]
                    if ">" in cle and t:
                        propres[cle] = t
                s["transitions"] = propres
            if "quand" in recu:
                if recu["quand"] not in ("auto", "chanteur", "aucun"):
                    raise Refus("Unknown sticker setting.")
                s["quand"] = recu["quand"]
            if "qui" in recu:
                qui = recu["qui"]
                if not isinstance(qui, dict) or not all(isinstance(v, list) and all(isinstance(i, str) for i in v)
                                                        for v in qui.values()):
                    raise Refus("Who sings what isn't valid.")
                s["qui"] = {d: list(dict.fromkeys(v)) for d, v in qui.items()}
            if "export" in recu:
                ex = recu["export"]
                if not isinstance(ex, dict) or any(not isinstance(ex[k], bool) for k in ("titre", "decompte") if k in ex):
                    raise Refus("The export options aren't valid.")
                for k in ("titre", "decompte"):
                    if k in ex:
                        s["export"][k] = ex[k]
                # export.guide no longer exists: ignored
            s["quand"] = s.get("quand") if s.get("quand") in ("auto", "chanteur", "aucun") else "auto"
            s["export"] = {"titre": bool(s["export"].get("titre", True)), "decompte": bool(s["export"].get("decompte", True))}
            if "guide" in recu:  # the Mix slider sets the guide voice of every song tonight
                g = round(nombre(recu["guide"], "The singer's voice level", 0.0, 1.0), 3)
                for nom in s["ordre"]:
                    d = self.projet(nom)
                    d["guide"] = g
                    self.sauver_projet(nom, d)
            ecrire_json(self.racine / "soiree.json", s)
        return self.vue_soiree()

    # ------------ library
    def lister(self) -> list[dict]:
        sortie = []
        for f in self.racine.glob("*/projet.json"):
            if f.parent.name.startswith((".", "_")):
                continue
            try:
                d = self.lire_projet(f)
            except (OSError, Refus):
                continue
            idx = self.index_vignettes(f.parent)
            if not idx:  # song prepared without the studio, or thumbnails deleted
                try:
                    self.faire_vignettes(f.parent.name)
                except (LookupError, RuntimeError):
                    pass
            parties = [p for p in d.get("parties", []) if isinstance(p, dict)]
            refrain = next((p for p in parties if p.get("genre") == "refrain"), parties[0] if parties else None)
            fonds = (d.get("look") or {}).get("fonds", {})
            epingles = sum(1 for g, x in fonds.items() if isinstance(x, dict) and x.get("epingle") and not g.startswith("_"))
            sortie.append({"dossier": f.parent.name, "titre": d.get("titre") or f.parent.name,
                           "artiste": d.get("artiste", ""), "duree": d.get("duree"), "langue": d.get("langue"),
                           "tempo": d.get("tempo"), "lignes": len(d.get("lignes", [])),
                           "sans_voix": self.sans_voix(d),
                           "vignette": (f"/chansons/{f.parent.name}/{idx[refrain['id']]}" if refrain and refrain.get("id") in idx else None),
                           "fonds": "automatic" if not epingles else f"{epingles} pinned",
                           "modifie": f.stat().st_mtime})
        return sorted(sortie, key=lambda c: -c["modifie"])

    @staticmethod
    def sans_voix(d: dict) -> bool:
        """No lyric line found during preparation: the song looks instrumental."""
        return bool(d.get("sans_voix")) and not d.get("lignes")

    def index_vignettes(self, dossier: Path) -> dict:
        try:
            idx = json.loads((dossier / "media" / "fonds" / "index.json").read_text(encoding="utf-8"))
            return {k: v for k, v in idx.items() if (dossier / v).exists()}
        except (OSError, ValueError, AttributeError, TypeError):
            return {}

    def faire_vignettes(self, nom: str) -> None:
        """Starts a song's thumbnails; after a failure, only retries if the project has changed."""
        dossier = self.chanson(nom)
        signature = (dossier / "projet.json").stat().st_mtime_ns
        with VERROU:
            siennes = [t for t in self.vignettes.taches if t.cle == nom]
            if any(t.etat in ("attente", "en_cours") for t in siennes):
                return
            if siennes and siennes[-1].etat == "erreur" and siennes[-1].signature == signature:
                return
            # the list keeps only the latest job of each song
            self.vignettes.taches = [t for t in self.vignettes.taches if t.cle != nom]
            t = Tache("vignettes", [uv(), "run", "-q", str(SCRIPTS / "render.py"), "--vignettes", str(dossier)], cle=nom)
            t.signature = signature
            self.vignettes.ajouter(t)

    def vue_chanson(self, nom: str) -> dict:
        d = self.projet(nom)
        dossier = self.chanson(nom)
        idx = self.index_vignettes(dossier)
        look = d.get("look") or {}
        attendues = {p["id"]: f"media/fonds/{bg_generator.cle_fond(bg_generator.fond_de_partie(d, p), look.get('mots', 'auto'))}.jpg"
                     for p in d.get("parties", [])}
        if any(idx.get(k) != v or f"nu:{k}" not in idx for k, v in attendues.items()):
            self.faire_vignettes(nom)
        en_cours = any(t.cle == nom and t.etat in ("attente", "en_cours") for t in self.vignettes.taches)
        th = bg_generator.THEME
        theme = {"police": f"/theme/fonts/{quote(th['font'].name)}" if th and th["font"] else None,
                 "couleurs": {k: f"#{bg_generator.TEXTE[v] & 0xFFFFFF:06x}" for k, v in
                              (("creme", "clair"), ("vert", "sombre"), ("jaune", "vif"), ("rouge", "sombre"))}
                 if th and th["palette"] else None}
        return {**d, "dossier": nom, "sans_voix": self.sans_voix(d),
                "vignettes": {k: f"/chansons/{nom}/{v}" for k, v in idx.items()},
                "vignettes_en_cours": en_cours, "familles": bg_generator.FAMILLES, "filtres": bg_generator.FILTRES,
                "theme": theme}

    def modifier_chanson(self, nom: str, recu: dict) -> dict:
        with VERROU:
            d = self.projet(nom)
            for cle in ("titre", "artiste"):
                if cle in recu:
                    if not isinstance(recu[cle], str):
                        raise Refus("The title and artist must be text.")
                    d[cle] = recu[cle].strip()[:80]
            if "guide" in recu:
                d["guide"] = round(nombre(recu["guide"], "The singer's voice level", 0.0, 1.0), 3)
            if "lignes" in recu:
                if not isinstance(recu["lignes"], list) or not all(isinstance(l, dict) and isinstance(l.get("mots", []), list)
                                                                   for l in recu["lignes"]):
                    raise Refus("The lyrics aren't valid.")
                brutes = []
                for l in recu["lignes"]:
                    mots = []
                    for m in l.get("mots", []):
                        if not isinstance(m, dict) or not isinstance(m.get("w"), str):
                            raise Refus("The lyrics aren't valid.")
                        if not m["w"].strip():
                            continue
                        s_ = round(nombre(m.get("s"), "A word's time", 0.0), 3)
                        e_ = round(max(s_, nombre(m.get("e"), "A word's time", 0.0)), 3)
                        mots.append({"w": m["w"].strip()[:40], "s": s_, "e": e_,
                                     "p": nombre(m.get("p", 1), "A word's confidence", 0.0, 1.0)})
                    if mots:
                        brutes.append((l.get("id") if isinstance(l.get("id"), str) else None, mots))
                lignes = []
                for i, (ident, mots) in enumerate(sorted(brutes, key=lambda x: x[1][0]["s"])):
                    lignes.append({"id": ident or f"l{i + 1}", "debut": mots[0]["s"], "fin": mots[-1]["e"],
                                   "texte": " ".join(m["w"] for m in mots), "mots": mots})
                d["lignes"] = lignes
                d["objets"] = [{"t": m["s"], "mot": m["w"], "objet": o, "ligne": l["id"]}
                               for l in lignes for m in l["mots"] if (o := objet_du_mot(m["w"]))]
            look = d.setdefault("look", bg_generator.look_par_defaut(d))
            if "mots" in recu:
                if recu["mots"] not in bg_generator.STYLES:
                    raise Refus("Unknown word style.")
                look["mots"] = recu["mots"]
            for cle in ("objets", "auto"):
                if cle in recu:
                    if not isinstance(recu[cle], bool):
                        raise Refus(f"{cle} must be true or false.")
                    look[cle] = recu[cle]
            self.sauver_projet(nom, d)
        return self.vue_chanson(nom)

    def fonds(self, nom: str, recu: dict) -> dict:
        """Background actions: regenerer, couleurs (mix | classic), unique, epingler, remplacer, auto."""
        action = recu.get("action")
        if action not in ("regenerer", "couleurs", "unique", "epingler", "remplacer", "auto"):
            raise Refus("Unknown background action.")
        if "groupe" in recu and not isinstance(recu["groupe"], str):
            raise Refus("Unknown part.")
        if "fond" in recu and not isinstance(recu["fond"], dict):
            raise Refus("This background isn't valid.")
        with VERROU:
            d = self.projet(nom)
            look = d.setdefault("look", bg_generator.look_par_defaut(d))
            fonds = look.setdefault("fonds", {})
            garder = {g: f for g, f in fonds.items() if f.get("epingle") and not g.startswith("_")}
            unique = fonds.get("_unique") if fonds.get("_unique", {}).get("epingle") else None
            if action == "couleurs" and recu.get("valeur") in bg_generator.MODES_COULEURS:
                look["couleurs"] = recu["valeur"]
                action = "regenerer"  # unpinned parts take the new colours right away
            mode = look.get("couleurs", "mix")
            if action == "regenerer":
                look["graine"] = random.randrange(1, 10**6)
                look["fonds"] = bg_generator.generer_look(d.get("parties", []), d.get("tempo"), look["graine"], garder,
                                                        look.get("unique"), unique, couleurs=mode)
                if look.get("unique") and not unique:  # single background: draw a new one
                    look["fonds"]["_unique"] = bg_generator.fond_aleatoire(random.Random(look["graine"]), 0.7, couleurs=mode)
            elif action == "unique":
                look["unique"] = bool(recu.get("valeur"))
                if look["unique"]:
                    fonds["_unique"] = dict(fonds.get("refrain") or next((f for g, f in fonds.items() if not g.startswith("_")), None)
                                            or bg_generator.fond_aleatoire(random.Random(), 0.7, couleurs=mode))
                else:
                    fonds.pop("_unique", None)
            elif action == "epingler":
                g = recu.get("groupe")
                if g in fonds:
                    fonds[g]["epingle"] = bool(recu.get("valeur"))
            elif action == "remplacer":
                g, f = recu.get("groupe"), recu.get("fond") or {}
                libre = f.get("palette") == "libre" and bg_generator.couleurs_valides(f.get("couleurs"))
                image = f.get("image")
                if f.get("famille") == bg_generator.IMAGES and (not libre or image not in (bg_generator.THEME or {}).get("images", [])):
                    raise Refus("This image is no longer in the theme.")
                if f.get("famille") in bg_generator.FAMILLES and (f.get("palette") in bg_generator.PALETTES or libre):
                    graine = f.get("graine", 1)
                    neuf = {"famille": f["famille"], "palette": f["palette"],
                            "graine": int(nombre(graine, "The seed")), "epingle": True}
                    if f["famille"] == bg_generator.IMAGES:
                        neuf["image"] = image
                    if libre:
                        neuf["couleurs"] = {k: f["couleurs"][k] for k in bg_generator.CLES_PALETTE}
                    if look.get("unique"):
                        fonds["_unique"] = neuf
                    elif g:
                        fonds[g] = neuf
            elif action == "auto":
                look["auto"] = bool(recu.get("valeur"))
                if look["auto"]:  # back to automatic: everything regenerated, nothing pinned
                    look["graine"] = random.randrange(1, 10**6)
                    look["unique"] = False
                    look["fonds"] = bg_generator.generer_look(d.get("parties", []), d.get("tempo"), look["graine"], couleurs=mode)
            bg_generator.marquer(look)
            self.sauver_projet(nom, d)
        self.faire_vignettes(nom)
        return self.vue_chanson(nom)

    def export_a_jour(self, video: Path) -> bool:
        """Is the latest video newer than everything it is made of (soiree.json, friends, tonight's songs)?
        Compared with the time the export STARTED (exports/<name>.json), not when writing ended: a setting
        changed during the export makes the video stale. If up to date, the site offers "Download"."""
        sources = [self.racine / "soiree.json"] + list((self.racine / "amis").glob("*"))
        sources += [self.racine / d / "projet.json" for d in self.soiree().get("ordre", [])]
        dates = [f.stat().st_mtime for f in sources if f.exists()]
        try:
            debut = float(json.loads(video.with_suffix(".json").read_text(encoding="utf-8"))["debut"])
        except (OSError, ValueError, KeyError, TypeError):
            debut = video.stat().st_mtime  # video made before this version, or without the studio
        return not dates or debut >= max(dates)

    def propositions(self, nom: str, recu: dict) -> dict:
        d = self.projet(nom)
        filtre = recu.get("filtre") if recu.get("filtre") in bg_generator.FILTRES else None
        n = int(nombre(recu.get("n", 12), "n", 1, 24))
        graine = recu.get("graine")
        graine = int(nombre(graine, "The seed", 0, 2**31)) if graine is not None else random.randrange(1, 10**6)
        fonds = bg_generator.propositions(n, graine, filtre, d.get("tempo") or 110,
                                        (d.get("look") or {}).get("couleurs", "mix"))
        mots = (d.get("look") or {}).get("mots", "auto")
        dossier = self.chanson(nom) / "media" / "propositions"
        dossier.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
            json.dump(fonds, f)
        try:
            subprocess.run([uv(), "run", "-q", str(SCRIPTS / "render.py"), "--propositions", f.name, str(dossier), "--mots", mots],
                           check=True, capture_output=True, timeout=180, env=env_enfant())
        finally:
            Path(f.name).unlink(missing_ok=True)
        return {"propositions": [{"fond": x, "image": f"/chansons/{nom}/media/propositions/{bg_generator.cle_fond(x, mots)}.jpg",
                                  "famille": bg_generator.FAMILLES[x["famille"]]["nom"]} for x in fonds]}

    def supprimer(self, nom: str) -> dict:
        """The song moves to .corbeille (nothing is deleted)."""
        with VERROU:
            cible = self.chanson(nom)
            if any(t.dossier == nom and t.etat == "en_cours" for t in self.preparations.taches):
                raise RuntimeError("This song is being prepared: cancel the preparation first.")
            if any(nom in t.chansons for t in self.exports.actives()):
                raise RuntimeError("This song is in the video being exported: wait for the export to finish, or cancel it.")
            corbeille = self.racine / ".corbeille"
            corbeille.mkdir(exist_ok=True)
            dest = corbeille / f"{nom}-{time.strftime('%Y%m%d-%H%M%S')}"
            cible.rename(dest)
            s = self.soiree()
            if nom in s["ordre"]:
                s["ordre"].remove(nom)
            ecrire_json(self.racine / "soiree.json", s)
            return {"corbeille": dest.name}

    # ------------ preparation
    def preparer(self, opts: dict) -> dict:
        """Checks the request (400 with a plain phrase) before queuing it."""
        source = opts.get("source")
        if not isinstance(source, str) or not source.strip():
            raise Refus("Paste a link or choose a file.")
        source = source.strip()
        cmd = [uv(), "run", "--python", "3.11", str(SCRIPTS / "prepare.py"), "--racine", str(self.racine)]
        bornes = {}
        for cle in ("debut", "fin", "langue"):
            val = opts.get(cle)
            if val is None:
                continue
            if not isinstance(val, (str, int, float)) or isinstance(val, bool):
                raise Refus("Start and end look like 1:30 or 90.")
            val = str(val).strip()
            if val:
                if cle in ("debut", "fin"):
                    if not re.fullmatch(r"\d+(:\d{1,2}){0,2}(\.\d+)?", val):
                        raise Refus("Start and end look like 1:30 or 90.")
                    bornes[cle] = secondes(val)
                if cle == "langue" and not re.fullmatch(r"[a-z]{2,3}", val):
                    raise Refus("Unknown language.")
                cmd.append(f"--{cle}={val}")
        if "debut" in bornes and "fin" in bornes and bornes["debut"] >= bornes["fin"]:
            raise Refus(DEBUT_FIN)
        lien = re.match(r"https?://", source, re.I)
        televerse = None
        if lien:
            if not re.fullmatch(r"https?://[^\s/:]+\.[^\s/:]+(:\d+)?(/\S*)?", source, re.I):
                raise Refus(LIEN)
            cle = source
        else:
            f = Path(source).expanduser()
            if not f.exists():
                if re.search(r"[/\\]|\.\w{2,4}$", source):
                    raise Refus(INTROUVABLE)
                raise Refus(LIEN)
            if not f.is_file():
                raise Refus(PAS_AUDIO)
            duree = sonder(f)
            if duree and bornes.get("debut", 0) >= duree:
                raise Refus(DEBUT_APRES)
            f = f.resolve()
            cle = str(f)
            if (self.racine / "_fichiers").resolve() in f.parents:
                televerse = f
        cmd += ["--", source]  # the link or path can't be taken for an option
        with VERROU:
            if any(t.source == cle for t in self.preparations.actives()):
                raise Refus(DEJA, 409)
            t = Tache("preparation", cmd, titre_provisoire(Path(source).stem) if not lien else source)
            t.locale, t.source, t.televerse = not lien, cle, televerse
            t.journal = [f"$ prepare.py {source}"]
            self.preparations.ajouter(t)
            return t.vue()

    def _apres_preparation(self, t: Tache) -> None:
        with VERROU:
            nom = Path(t.resultat.get("projet", "")).name or t.dossier
            self._effacer_televerse(t)
            if nom:
                t.dossier = nom
                try:
                    vide = self.sans_voix(self.projet(nom))
                except (LookupError, Refus):
                    return
                s = self.soiree()
                if nom not in s["ordre"] and not vide:  # a ready song joins tonight's karaoke
                    s["ordre"].append(nom)              # (not a song without vocals)
                    ecrire_json(self.racine / "soiree.json", s)
                self.faire_vignettes(nom)

    def _echec_preparation(self, t: Tache) -> None:
        """Failed or cancelled preparation: the uploaded copy and the half-made folder are removed."""
        with VERROU:
            self._effacer_televerse(t)
            self._effacer_dossier_inacheve(t.dossier)

    def _effacer_televerse(self, t: Tache) -> None:
        f = t.televerse
        if f and not any(x.televerse == f for x in self.preparations.actives() if x is not t):
            f.unlink(missing_ok=True)
            try:
                if f.parent != (self.racine / "_fichiers").resolve():
                    f.parent.rmdir()  # its hash folder, if empty
            except OSError:
                pass

    def _effacer_dossier_inacheve(self, nom: str | None) -> None:
        """A song folder without projet.json (interrupted preparation). Never a finished folder."""
        if not nom:
            return
        try:
            cible = self._nom_sur(nom)
        except LookupError:
            return
        if (cible.is_dir() and not (cible / "projet.json").exists()
                and not any(x.dossier == nom for x in self.preparations.actives())):
            shutil.rmtree(cible, ignore_errors=True)

    def oublier(self, tid: str) -> dict:
        """The Dismiss button on a failed or cancelled card."""
        for file in (self.preparations, self.stickers, self.exports, self.vignettes):
            try:
                t = file.oublier(tid)
            except Introuvable:
                continue
            if t.genre == "preparation":
                with VERROU:
                    self._effacer_televerse(t)
                    self._effacer_dossier_inacheve(t.dossier)
            return {"oublie": tid}
        raise Introuvable(tid, "task")

    # ------------ friends
    def ajouter_ami(self, brut: bytes, nom_fichier: str, nom: str) -> dict:
        if not brut:
            raise Refus("This photo is empty.")
        ident = "a" + uuid.uuid4().hex[:6]
        ext = (Path(nom_fichier).suffix.lower() or ".jpg")[:6]
        if ext not in (".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp"):
            ext = ".jpg"
        dossier = self.racine / "amis"
        dossier.mkdir(parents=True, exist_ok=True)
        photo = dossier / f"{ident}-photo{ext}"
        photo.write_bytes(brut)
        with VERROU:
            s = self.soiree()
            ami = {"id": ident, "nom": (nom or "").strip()[:30], "photo": f"amis/{photo.name}", "sticker": None, "etat": "decoupe"}
            s["amis"].append(ami)
            ecrire_json(self.racine / "soiree.json", s)
        self._decouper(ident, photo)
        return ami

    def _decouper(self, ident: str, photo: Path) -> None:
        self.stickers.ajouter(Tache("sticker", [uv(), "run", "-q", "--python", "3.11", str(SCRIPTS / "sticker.py"),
                                                str(photo), str(photo.parent / f"{ident}.png")], cle=ident))

    def _relancer_stickers(self) -> None:
        """On startup: stickers left in "decoupe" (studio stopped while cutting out) are restarted."""
        try:
            for a in self.soiree()["amis"]:
                photo = self.racine / str(a.get("photo") or "")
                if a.get("etat") == "decoupe" and not a.get("sticker") and photo.is_file():
                    self._decouper(a["id"], photo)
        except (RuntimeError, OSError):
            pass

    def _marquer_ami(self, ident: str, **champs) -> None:
        with VERROU:
            s = self.soiree()
            for a in s["amis"]:
                if a["id"] == ident:
                    a.update(champs)
                    if champs.get("etat") == "pret":
                        a.pop("erreur", None)
            ecrire_json(self.racine / "soiree.json", s)

    def _apres_sticker(self, t: Tache) -> None:
        self._marquer_ami(t.cle, sticker=f"amis/{t.cle}.png", etat="pret")

    def _echec_sticker(self, t: Tache) -> None:
        if t.etat == "erreur":  # kept in soiree.json: the error survives a restart
            self._marquer_ami(t.cle, etat="erreur", erreur=t.phrase())

    def vue_amis(self) -> dict:
        s = self.soiree()
        erreurs = {t.cle: t.phrase() for t in self.stickers.taches if t.etat == "erreur"}
        for a in s["amis"]:
            if a["id"] in erreurs and not a.get("sticker"):
                a["etat"], a["erreur"] = "erreur", a.get("erreur") or erreurs[a["id"]]
        compte = {}
        for d in s["ordre"]:
            for i in mixing.chanteurs_de(s, d):
                compte[i] = compte.get(i, 0) + 1
        return {"amis": s["amis"], "quand": s["quand"], "qui": s["qui"], "chante": compte,
                "effectif": {d: mixing.chanteurs_de(s, d) for d in s["ordre"]}}

    def modifier_ami(self, ident: str, recu: dict) -> dict:
        if not isinstance(recu.get("nom"), str):
            raise Refus("The name must be text.")
        with VERROU:
            s = self.soiree()
            ami = next((a for a in s["amis"] if a["id"] == ident), None)
            if not ami:
                raise Introuvable(ident, "friend")
            ami["nom"] = recu["nom"].strip()[:30]
            ecrire_json(self.racine / "soiree.json", s)
        return self.vue_amis()

    def supprimer_ami(self, ident: str) -> dict:
        with VERROU:
            s = self.soiree()
            if not any(a["id"] == ident for a in s["amis"]):
                raise Introuvable(ident, "friend")
            s["amis"] = [a for a in s["amis"] if a["id"] != ident]
            s["qui"] = {d: [i for i in v if i != ident] for d, v in s["qui"].items()}
            ecrire_json(self.racine / "soiree.json", s)
        return self.vue_amis()

    # ------------ transitions and export
    def ecouter(self, a, b) -> dict:
        """The a-to-b transition, mixed as in the export (a few seconds before and after its middle)."""
        self.chanson(a), self.chanson(b)
        s = self.soiree()
        s["export"] = {**s["export"], "titre": False}
        pl = mixing.plan(self.racine, s, [a, b])
        tr = pl["transitions"][0]
        dossier = self.racine / "exports" / "ecoute"
        dossier.mkdir(parents=True, exist_ok=True)
        for vieux in dossier.glob("*.wav"):
            vieux.unlink(missing_ok=True)
        f = dossier / f"{a}-{b}-{uuid.uuid4().hex[:4]}.wav"
        mixing.mixer(self.racine, pl, f, max(0.0, tr["t"] - 7), tr["t"] + 6, guide=0.0)
        return {"audio": f"/exports/ecoute/{f.name}", "transition": tr}

    def exporter(self) -> dict:
        with VERROU:  # two clicks: one export
            if self.exports.actives():
                raise RuntimeError("An export is already running.")
            s = self.soiree()
            if not s["ordre"]:
                raise Refus("Tick at least one song for tonight's karaoke.")
            sortie = self.racine / "exports" / f"karaoke-{time.strftime('%Y%m%d-%H%M%S')}.mp4"
            t = Tache("export", [uv(), "run", "-q", str(SCRIPTS / "render.py"), str(self.racine), "--sortie", str(sortie)],
                      "karaoke")
            t.chansons, t.sortie = list(s["ordre"]), sortie
            self.exports.ajouter(t)
            return t.vue()

    def _apres_export(self, t: Tache) -> None:
        if t.sortie and t.sortie.exists():  # the export START time, for export_a_jour
            ecrire_json(t.sortie.with_suffix(".json"), {"debut": t.debut, "fin": t.fin, "chansons": t.chansons})

    def _echec_export(self, t: Tache) -> None:
        if t.sortie:
            t.sortie.with_name(t.sortie.name + ".part").unlink(missing_ok=True)

    def vue_export(self) -> dict:
        vues = self.exports.vues()
        exports = sorted((self.racine / "exports").glob("karaoke-*.mp4"), key=lambda f: f.stat().st_mtime)
        return {"tache": vues[-1] if vues else None,
                "derniere": f"/exports/{exports[-1].name}" if exports else None,
                "a_jour": bool(exports) and self.export_a_jour(exports[-1])}

    def duree_soiree(self) -> float | None:
        try:
            return mixing.plan(self.racine, self.soiree())["total"]
        except (ValueError, OSError, KeyError, IndexError, TypeError, AttributeError):
            return None


def refuser_constante(c: str):
    """NaN / Infinity aren't JSON: refused (they would break projet.json for the browser)."""
    raise ValueError(c)


def titre_provisoire(nom: str) -> str:
    """The name shown on the card before prepare.py gives the real title."""
    return re.sub(r"__[\w-]{11}$|\s*\[[\w-]{6,}\]$", "", nom).replace("_", " ").strip() or nom


# ---------------------------------------------------------------- server
def handler(studio: Studio):
    class H(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _json(self, obj, code=200):
            corps = json.dumps(obj, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            if getattr(self, "command", None) != "HEAD":
                self.wfile.write(corps)

        def send_error(self, code, message=None, explain=None):
            """Every error, even http.server's own (unknown method, unreadable request), is answered in JSON."""
            self.close_connection = True
            try:
                self._json({"erreur": message or HTTPStatus(code).phrase}, code)
            except (OSError, ValueError):
                pass

        def _traiter(self, fn, *args) -> None:
            """Every request gets a JSON answer, never a dropped connection."""
            try:
                fn(*args)
            except Introuvable as e:
                self._json({"erreur": e.phrase}, 404)
            except Refus as e:
                self._json({"erreur": str(e)}, e.code)
            except RuntimeError as e:
                self._json({"erreur": str(e)}, 409)
            except (ValueError, TypeError, AttributeError, KeyError, IndexError):
                self._json({"erreur": "This request isn't valid."}, 400)
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception:  # noqa: BLE001 — details go to the terminal, a phrase to the site
                traceback.print_exc()
                try:
                    self._json({"erreur": "Something went wrong in the studio. The details are in its terminal."}, 500)
                except OSError:
                    pass

        def _local(self, ecriture: bool) -> bool:
            """Only the studio page may talk to the server (blocks other sites and DNS rebinding)."""
            port = self.server.server_address[1]
            permis = {f"localhost:{port}", f"127.0.0.1:{port}"}
            origine = self.headers.get("Origin")
            if self.headers.get("Host", "").lower() in permis and not (
                    ecriture and origine is not None and origine.lower() not in {f"http://{h}" for h in permis}):
                return True
            self._json({"erreur": "Only the studio page can talk to the studio."}, 403)
            return False

        def _longueur(self, maxi: int) -> int:
            try:
                n = int(self.headers.get("Content-Length", 0))
            except ValueError:
                raise Refus("This request isn't valid.") from None
            if n < 0:
                raise Refus("This request isn't valid.")
            if n > maxi:
                self.close_connection = True
                raise Refus("This is too big for the studio.", 413)
            return n

        def _corps(self, maxi: int = MAX_JSON) -> bytes:
            n = self._longueur(maxi)
            brut = self.rfile.read(n) if n else b""
            if len(brut) < n:
                raise Refus("The upload stopped before the end.")
            return brut

        def _donnees(self) -> dict:
            brut = self._corps()
            try:
                d = json.loads(brut or b"{}", parse_constant=refuser_constante)
            except ValueError:
                raise Refus("The request isn't valid JSON.") from None
            if not isinstance(d, dict):
                raise Refus("The request must be a JSON object.")
            return d

        def _fichier(self, chemin: Path | None, corps: bool = True):
            if not chemin or not chemin.is_file():
                return self._json({"erreur": "Not found."}, 404)
            taille = chemin.stat().st_size
            typ = TYPES.get(chemin.suffix.lower()) or mimetypes.guess_type(chemin.name)[0] or "application/octet-stream"
            debut, fin = 0, taille - 1
            plage = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", "").strip())
            if plage and (plage.group(1) or plage.group(2)):
                if plage.group(1):
                    debut = int(plage.group(1))
                    fin = int(plage.group(2)) if plage.group(2) else taille - 1
                else:
                    debut = max(0, taille - int(plage.group(2)))
                fin = min(fin, taille - 1, debut + 2 * 1024 * 1024 - 1)
                if debut >= taille or fin < debut:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{taille}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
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

        def _sous(self, base: Path, relatif: str) -> Path | None:
            cible = (base / relatif).resolve()
            return cible if base.resolve() in cible.parents else None

        def do_HEAD(self):
            self.do_GET(corps=False)

        def do_GET(self, corps: bool = True):
            if self._local(False):
                self._traiter(self._get, corps)

        def do_PUT(self):
            if self._local(True):
                self._traiter(self._put)

        def do_POST(self):
            if self._local(True):
                self._traiter(self._post)

        def do_DELETE(self):
            if self._local(True):
                self._traiter(self._delete)

        def _get(self, corps: bool):
            chemin = unquote(urlparse(self.path).path)
            if chemin == "/api/chansons":
                return self._json({"chansons": studio.lister(), "preparations": studio.preparations.vues(),
                                   "soiree": studio.soiree(), "duree": studio.duree_soiree(),
                                   "alertes": list(studio.alertes)})
            if m := re.fullmatch(r"/api/chanson/([^/]+)", chemin):
                return self._json(studio.vue_chanson(m.group(1)))
            if chemin == "/api/soiree":
                return self._json({**studio.vue_soiree(), "duree": studio.duree_soiree(),
                                   "images": {k: v[0] for k, v in mixing.IMAGES.items()}, "sons": mixing.SONS})
            if chemin == "/api/amis":
                return self._json(studio.vue_amis())
            if chemin == "/api/export":
                return self._json(studio.vue_export())
            if chemin.startswith("/api/"):
                return self._json({"erreur": "Not found."}, 404)
            if m := re.fullmatch(r"/chansons/([^/]+)/(.+)", chemin):
                try:
                    base = studio.chanson(m.group(1))
                except LookupError:
                    return self._json({"erreur": "Not found."}, 404)
                return self._fichier(self._sous(base, m.group(2)), corps)
            for prefixe in ("/amis/", "/exports/", "/theme/"):
                if chemin.startswith(prefixe):
                    return self._fichier(self._sous(studio.racine / prefixe.strip("/"), chemin[len(prefixe):]), corps)
            if chemin == "/":
                chemin = "/index.html"
            return self._fichier(self._sous(APP, chemin.lstrip("/")), corps)

        def _put(self):
            chemin = unquote(urlparse(self.path).path)
            if m := re.fullmatch(r"/api/chanson/([^/]+)", chemin):
                return self._json(studio.modifier_chanson(m.group(1), self._donnees()))
            if chemin == "/api/soiree":
                return self._json(studio.sauver_soiree(self._donnees()))
            if m := re.fullmatch(r"/api/amis/(\w+)", chemin):
                return self._json(studio.modifier_ami(m.group(1), self._donnees()))
            self._json({"erreur": "Not found."}, 404)

        def _post(self):
            url = urlparse(self.path)
            chemin, q = unquote(url.path), parse_qs(url.query)
            if chemin == "/api/televerser":
                if not q.get("nom"):
                    raise Refus("The file has no name.")
                return self._json({"chemin": str(self._televerser(q["nom"][0]))})
            if chemin == "/api/preparer":
                return self._json(studio.preparer(self._donnees()))
            if m := re.fullmatch(r"/api/preparations/(\w+)/annuler", chemin):
                return self._json(studio.preparations.annuler(m.group(1)))
            if m := re.fullmatch(r"/api/taches/(\w+)/oublier", chemin):
                return self._json(studio.oublier(m.group(1)))
            if m := re.fullmatch(r"/api/chanson/([^/]+)/(supprimer|fonds|propositions)", chemin):
                nom, action = m.group(1), m.group(2)
                if action == "supprimer":
                    return self._json(studio.supprimer(nom))
                if action == "fonds":
                    return self._json(studio.fonds(nom, self._donnees()))
                return self._json(studio.propositions(nom, self._donnees()))
            if chemin == "/api/amis":
                return self._json(studio.ajouter_ami(self._corps(MAX_PHOTO), q.get("fichier", ["photo.jpg"])[0],
                                                     q.get("nom", [""])[0]))
            if chemin == "/api/ecouter":
                o = self._donnees()
                if not isinstance(o.get("a"), str) or not isinstance(o.get("b"), str):
                    raise Refus("Choose two songs.")
                return self._json(studio.ecouter(o["a"], o["b"]))
            if chemin == "/api/export":
                return self._json(studio.exporter())
            if m := re.fullmatch(r"/api/export/(\w+)/annuler", chemin):
                return self._json(studio.exports.annuler(m.group(1)))
            self._json({"erreur": "Not found."}, 404)

        def _delete(self):
            chemin = urlparse(self.path).path
            if m := re.fullmatch(r"/api/amis/(\w+)", chemin):
                return self._json(studio.supprimer_ami(m.group(1)))
            self._json({"erreur": "Not found."}, 404)

        def _televerser(self, nom: str) -> Path:
            """Song picked in the site: copied in chunks (a video can be large) to
            _fichiers/<content hash>/<original name>: two files with the same name don't overwrite each other,
            the same file twice gives the same path (the duplicate guard spots it), and prepare.py still
            reads the real name for the title."""
            p = Path(re.sub(r"[^\w.\- ]+", "_", Path(nom).name).strip() or "chanson.mp4")
            dossier = studio.racine / "_fichiers"
            dossier.mkdir(parents=True, exist_ok=True)
            reste = self._longueur(1 << 40)
            if not reste:
                raise Refus("This file is empty.")
            tmp = dossier / f".{uuid.uuid4().hex}.part"
            empreinte = hashlib.sha1()
            try:
                with open(tmp, "wb") as f:
                    while reste > 0:
                        bloc = self.rfile.read(min(1 << 20, reste))
                        if not bloc:
                            break
                        f.write(bloc)
                        empreinte.update(bloc)
                        reste -= len(bloc)
                if reste > 0:
                    raise Refus("The upload stopped before the end.")
                dest = dossier / empreinte.hexdigest()[:12] / f"{p.stem[:100]}{p.suffix[:8]}"
                dest.parent.mkdir(exist_ok=True)
                tmp.replace(dest)
                return dest
            finally:
                tmp.unlink(missing_ok=True)

    return H


def port_libre(depart: int) -> int:
    for port in range(depart, depart + 50):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    raise RuntimeError("no free port")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("racine", type=Path, nargs="?", default=Path("karaoke"), help="songs folder (default: ./karaoke)")
    p.add_argument("--port", type=int, default=8766, help="first port to try (default: 8766)")
    p.add_argument("--no-browser", "--pas-de-navigateur", dest="pas_de_navigateur", action="store_true",
                   help="don't open the browser")
    a = p.parse_args()
    racine = a.racine.expanduser().resolve()
    if (racine / "projet.json").exists():  # a single song given: open its parent folder
        racine = racine.parent
    racine.mkdir(parents=True, exist_ok=True)
    if bg_generator.charger_theme(racine):
        print(f"[karaoke] theme: {racine / 'theme' / 'theme.json'}", flush=True)
    port = port_libre(a.port)
    url = f"http://localhost:{port}/"
    serveur = ThreadingHTTPServer(("127.0.0.1", port), handler(Studio(racine)))
    print(f"[karaoke] studio open at {url}  (Ctrl+C to stop)", flush=True)
    if not a.pas_de_navigateur:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

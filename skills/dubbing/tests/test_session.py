# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "soundfile"]
# ///
"""Run with uv run tests/test_session.py. Uses only synthetic media in a temporary directory."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from studio import Projet, SR, Studio, ffmpeg, lister_projets


def decode(path, *args):
    return subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(path), *args, "-"])


class TestSession(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.dir = self.root / "scene"
        media = self.dir / "media"
        media.mkdir(parents=True)
        self.data = {
            "titre": "Test", "duree": 4, "revision": 1, "prises": [],
            "personnages": [{"id": "a", "doubleur": "A"}, {"id": "b", "doubleur": "B"}],
            "repliques": [
                {"id": "r1", "perso": "a", "start": .4, "end": 1.0, "words": [{"e": 1.05}]},
                {"id": "r2", "perso": "b", "start": .9, "end": 1.3},
                {"id": "r3", "perso": "a", "start": 3.5, "end": 4},
            ],
        }
        (self.dir / "projet.json").write_text(json.dumps(self.data))
        ffmpeg("-f", "lavfi", "-i", "color=black:s=480x270:r=30:d=4", "-c:v", "libx264", str(media / "video.mp4"))
        (media / "apercu.webm").touch()  # these tests only use the full-quality film
        self.projet = Projet(self.dir)
        self.studio = Studio(self.root, self.projet)
        self.mic = self.root / "mic.wav"
        self.opts = {"revision": 1, "debut": -.2, "camera": -.2}
        sf.write(media / "fond.wav", np.zeros((4 * SR, 2)), SR)
        sf.write(media / "voix.wav", np.full((4 * SR, 2), .005), SR)
        # 48 kHz mic, 200 ms preroll. The markers exercise a shared window,
        # a quiet ending 800 ms late, a laugh between lines and the final word.
        self.signal = np.zeros(48000 * 42 // 10)
        for t, level in [(.5, .15), (1, .2), (2.1, .004), (2.7, .12), (3.98, .15)]:
            i = round((t + .2) * 48000)
            self.signal[i:i + 480] = level
        sf.write(self.mic, self.signal, 48000)

    def test_remove_and_restore_only_one_album_entry(self):
        exports = self.dir / "exports"
        names = ["take.mp4", "take.together.mp4", "take.people.mp4", "take.wav", "take.json"]
        for name in names + ["take.other.mp4"]:
            (exports / name).write_bytes(b"{}")
        project = (self.dir / "projet.json").read_bytes()
        for bad in ("../take.mp4", "take.people.mp4", "take.together.mp4", "take.wav"):
            with self.assertRaises(LookupError):
                self.studio.deplacer_enregistrement("scene", bad)
        outside = self.root / "other"
        outside.mkdir()
        (exports / ".removed").symlink_to(outside)
        with self.assertRaises(LookupError):
            self.studio.deplacer_enregistrement("scene", names[0])
        (exports / ".removed").unlink()
        change = self.studio.deplacer_enregistrement
        token = change("scene", names[0])["token"]
        self.assertEqual([e["vues"]["film"] for e in self.studio.album()], ["take.other.mp4"])
        self.assertFalse(any((exports / n).exists() for n in names))
        with self.assertRaises(ValueError):
            change("scene", names[0], "../other")
        (exports / "take.wav").touch()
        with self.assertRaises(FileExistsError):
            change("scene", names[0], token)
        (exports / "take.wav").unlink()
        change("scene", names[0], token)
        for n in names:
            self.assertEqual((exports / n).read_bytes(), b"{}")
        self.assertEqual(len(self.studio.album()), 2)
        self.assertEqual((self.dir / "projet.json").read_bytes(), project)

    def test_timing_and_levels(self):
        out = self.projet.exporter(session=(self.mic, None, self.opts), auto_niveau=False)
        pcm, sr = sf.read(self.dir / out["audio"])
        self.assertEqual(sr, SR)
        self.assertEqual(len(pcm), 4 * SR)
        for t, level in [(.5, .15), (1, .2), (2.1, .004), (3.98, .15)]:
            i = round(t * SR)
            pos = np.flatnonzero(pcm[i - 100:i + 100, 0] > level / 2)[0] - 100
            self.assertLessEqual(abs(pos), 1)
            self.assertAlmostEqual(pcm[i + 200, 0], level, delta=.0001)
        self.assertAlmostEqual(pcm[round(2.705 * SR), 0], 0, delta=.0001)
        # A second export through the editor must preserve timing and not sum shared samples.
        edit = self.projet.exporter(auto_niveau=False)
        np.testing.assert_array_equal(sf.read(self.dir / edit["audio"])[0], pcm)
        with_gain = self.projet.exporter()
        normal, _ = sf.read(self.dir / with_gain["audio"])
        self.assertGreaterEqual(normal[SR + 200, 0], .2 * .707)
        self.assertEqual(len(self.studio.album()), 3)
        self.assertEqual(list(self.studio.album()[0]["vues"]), ["film"])

    def test_three_versions(self):
        camera = self.root / "camera.webm"
        # Camera changes from black to white at film time 1 s, the second mic marker.
        ffmpeg("-f", "lavfi", "-i", "color=black:s=320x180:r=30:d=4.2",
               "-vf", "drawbox=color=white:t=fill:enable='gte(t,1.2)'", "-c:v", "libvpx", str(camera))
        self.projet.exporter(session=(self.mic, camera, self.opts), auto_niveau=False)
        edition, = self.studio.album()
        self.assertEqual(set(edition["vues"]), {"film", "people", "together"})
        self.assertEqual(edition["equipe"], ["A", "B"])
        for vue, nom in edition["vues"].items():
            path = self.studio.album_file("scene", nom)
            pcm = np.frombuffer(decode(path, "-vn", "-ac", "1", "-f", "f32le"), dtype="<f4")
            self.assertLess(abs(len(pcm) - 4 * SR), 1024)
            self.assertLessEqual(abs(np.flatnonzero(pcm > .08)[0] - .5 * SR), 44)
            laugh = abs(pcm[round(2.705 * SR)])
            if vue == "people":
                self.assertGreater(laugh, .08)
            else:
                self.assertLess(laugh, .001)
            if vue == "film":
                continue
            h, w = (270, 480) if vue == "together" else (180, 320)
            frames = np.frombuffer(decode(path, "-an", "-pix_fmt", "gray", "-f", "rawvideo"), dtype="u1")
            frames = frames.reshape(-1, h, w)
            self.assertEqual(len(frames), 120)
            self.assertLessEqual(abs(np.flatnonzero(frames[:, 40, -40] > 128)[0] - 30), 1)
            if vue == "together":
                self.assertLess(frames[60, 10, -11], 20)  # rounded corner
                self.assertGreater(frames[60, 40, -40], 220)
                self.assertLess(frames[60, 40, 40], 20)

    def test_short_take_and_stale_script(self):
        with self.assertRaises(ValueError):
            self.projet.exporter(session=(self.mic, None, {**self.opts, "revision": 0}))
        self.assertEqual(self.studio.album(), [])
        sf.write(self.mic, self.signal[:48000], 48000)
        self.projet.exporter(session=(self.mic, None, self.opts))
        takes = self.projet.lire()["prises"]
        self.assertEqual([t["replique"] for t in takes], ["r1"])
        self.assertEqual(self.studio.album()[0]["equipe"], ["A"])
        for folder, name in [("../scene", "a.mp4"), ("scene", "../media/video.mp4"), ("scene", "a.json")]:
            with self.assertRaises(LookupError):
                self.studio.album_file(folder, name)

    def test_speakers_follow_used_takes_and_stay_with_each_recording(self):
        film = self.projet.exporter(session=(self.mic, None, self.opts))["video"]
        data = self.projet.lire()
        data["personnages"][0]["doubleur"] = "New cast"
        data["prises"].append({**data["prises"][0], "choisie": False, "par": "Discarded"})
        self.projet.ecrire(data)
        self.projet.exporter()
        self.assertTrue(all(e["equipe"] == ["A", "B"] for e in self.studio.album()))
        projet, = lister_projets(self.root)
        self.assertEqual(projet["roles"], 2)
        self.assertEqual(projet["interpretes"], ["A", "B"])
        nom = Path(film).name
        self.studio.nommer_interpretes("scene", nom, [" A ", "A", "C", ""])
        tags = {e["vues"]["film"]: e["equipe"] for e in self.studio.album()}
        self.assertEqual(tags.pop(nom), ["A", "C"])
        self.assertEqual(list(tags.values()), [["A", "B"]])
        self.assertEqual(self.projet.lire(), data)
        with self.assertRaises(LookupError):
            self.studio.nommer_interpretes("scene", "../media/video.mp4", ["C"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

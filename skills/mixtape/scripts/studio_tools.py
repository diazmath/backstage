# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "scipy", "soundfile", "librosa"]
# ///
"""Small audio jobs of the studio (run by studio.py; the last printed line is JSON).

  uv run studio_tools.py sung VOCALS.wav INSTRUMENTAL.wav OUT_INSTRUMENTAL.wav
      where the singer sings (from the vocals stem) + the instrumental saved as 16-bit stereo
      -> {"chante": [[start, end], ...]}
  uv run studio_tools.py bridge '{"src", "bpm", "drop0", "m_boucle", "longueur", "mesures_hote", "bpm_hote", "dossier"}'
      loop bridge of a transition (reused when it exists) -> {"src", "duree"}

Paths are relative to the current folder (the mixes folder).
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 44100


def sung(voice, sr):
    """Where the voice sings: RMS over 50 ms, smoothed over 0.5 s, > 8 % of its 95th percentile;
    gaps < 0.8 s filled, parts < 1 s ignored."""
    mono = voice.mean(axis=1)
    step = int(0.05 * sr)
    n = len(mono) // step
    rms = np.sqrt((mono[: n * step].reshape(n, step) ** 2).mean(axis=1))
    smooth = np.convolve(rms, np.ones(10) / 10, mode="same")
    active = smooth > 0.08 * np.percentile(smooth, 95)
    spans, start = [], None
    for k, a in enumerate(np.append(active, False)):
        if a and start is None:
            start = k
        elif not a and start is not None:
            spans.append([start * 0.05, k * 0.05])
            start = None
    merged = []
    for a, b in spans:
        if merged and a - merged[-1][1] < 0.8:
            merged[-1][1] = b
        else:
            merged.append([a, b])
    return [[round(a, 2), round(b, 2)] for a, b in merged if b - a >= 1.0]


def cmd_sung(vocals, instrumental, out):
    voice, sr = sf.read(vocals, dtype="float32", always_2d=True)
    x, sr_i = sf.read(instrumental, dtype="float32", always_2d=True)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    sf.write(out, x if x.shape[1] == 2 else np.repeat(x, 2, axis=1), sr_i, subtype="PCM_16")
    return {"chante": sung(voice, sr)}


def stretch(audio, duration):
    """Stretch a piece of music to `duration` seconds without changing its pitch (rubberband, else librosa)."""
    n = int(round(duration * SR))
    if shutil.which("rubberband"):
        with tempfile.TemporaryDirectory() as d:
            sf.write(f"{d}/a.wav", audio, SR)
            subprocess.run(["rubberband", "-q", "--fine", "--time", f"{duration * SR / len(audio):.6f}", f"{d}/a.wav", f"{d}/b.wav"], check=True)
            out = sf.read(f"{d}/b.wav", dtype="float32", always_2d=True)[0]
    else:
        import librosa
        rate = len(audio) / (duration * SR)
        out = np.stack([librosa.effects.time_stretch(audio[:, k], rate=rate) for k in (0, 1)], axis=1)
    return np.pad(out, ((0, max(0, n - len(out))), (0, 0)))[:n]


def make_bridge(src, bar, drop0, loop_bar, length, host_bars, host_bar, out):
    """Write `out`: `length` bars of `src` (bar loop_bar counted from drop0, bar = one of its bars in seconds) stretched
    to the host tempo, looped over `host_bars` bars, click-free joins (6 ms), no bass then bass back at half way,
    volume rising all along."""
    from scipy.signal import butter, sosfiltfilt
    out.parent.mkdir(parents=True, exist_ok=True)
    sound, sr = sf.read(src, dtype="float32", always_2d=True)
    assert sr == SR, f"{src}: {sr} Hz"
    d0 = drop0 + loop_bar * bar
    turn = stretch(sound[int(d0 * SR):int((d0 + length * bar) * SR)], length * host_bar)
    edge = int(0.006 * SR)  # click-free join at each turn of the loop
    turn[:edge] *= np.linspace(0, 1, edge)[:, None]
    turn[-edge:] *= np.linspace(1, 0, edge)[:, None]
    loop = np.concatenate([turn] * (host_bars // length))
    x = np.arange(len(loop)) / SR / host_bar  # position in bars inside the transition
    no_bass = sosfiltfilt(butter(2, 250, "highpass", fs=SR, output="sos"), loop, axis=0)
    bass = np.clip(x - (host_bars / 2 - 0.5), 0, 1)[:, None]  # the bass comes back half way
    volume = (0.06 + 0.94 * np.clip(x / (host_bars * 0.7), 0, 1) ** 1.3)[:, None]
    sf.write(out, ((no_bass * (1 - bass) + loop * bass) * volume).astype("float32"), SR)


def cmd_bridge(p):
    bpm, bpm_host = float(p["bpm"]), float(p["bpm_hote"])
    drop0, loop_bar = float(p["drop0"]), float(p["m_boucle"])
    length, host_bars = int(p.get("longueur", 2)), int(p.get("mesures_hote", 8))
    key = re.sub(r"[^\w-]+", "_", Path(p["src"]).stem)[:40]
    out = Path(p.get("dossier") or "music/bridges") / f"{key}_{drop0:.2f}_{loop_bar:g}_{length}x{host_bars // length}_{bpm_host:.2f}.wav"
    if not out.exists():
        make_bridge(p["src"], 240 / bpm, drop0, loop_bar, length, host_bars, 240 / bpm_host, out)
    return {"src": out.as_posix(), "duree": round(host_bars * 240 / bpm_host, 4)}


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    if sys.argv[1] == "sung":
        print(json.dumps(cmd_sung(*sys.argv[2:5])))
    elif sys.argv[1] == "bridge":
        print(json.dumps(cmd_bridge(json.loads(sys.argv[2]))))
    else:
        sys.exit(__doc__)

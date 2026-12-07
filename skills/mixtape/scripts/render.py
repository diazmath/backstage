# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "scipy", "soundfile"]
# ///
"""Render a project (from build_mix.py) to a WAV, and optionally an M4A for phones.

Usage:
  uv run render.py PROJECT.json [--out MIX.wav] [--mute v,fx] [--m4a]

--mute v,fx renders without the voice decks: that file is what check_levels.py measures under each phrase.
"""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import butter, sosfilt

SR = 44100
_sources = {}


def load(src):
    if src not in _sources:
        audio, sr = sf.read(src, dtype="float32", always_2d=True)
        if sr != SR:
            sys.exit(f"{src}: {sr} Hz, expected {SR}")
        _sources[src] = audio if audio.shape[1] == 2 else np.repeat(audio[:, :1], 2, axis=1)
    return _sources[src]


def clip_audio(c):
    """Samples of a clip after speed change (turntable style), gain, fades and automation (env, dull), before filter
    and echo."""
    source = load(c["src"])
    n = int(c["length"] / c["speed"] * SR)
    pos = c["offset"] * SR + np.arange(n) * c["speed"]
    lead = int((pos < 0).sum())  # a clip may start a little before the file (ducking fades): pad with silence
    pos = pos[(pos >= 0) & (pos < len(source) - 1)]
    if c["speed"] == 1 and len(pos):
        i = int(round(pos[0]))
        audio = source[i:i + len(pos)].copy()
    else:
        audio = np.stack([np.interp(pos, np.arange(len(source)), source[:, k]) for k in (0, 1)], axis=1).astype(np.float32)
    audio = np.concatenate([np.zeros((lead, 2), np.float32), audio])
    n = len(audio)
    t = np.arange(n) / SR
    env = np.ones(n)
    if c["fade_in"] > 0:
        env = np.minimum(env, t / c["fade_in"])
    if c["fade_out"] > 0:
        env = np.minimum(env, (n / SR - t) / c["fade_out"])
    audio = audio * (c["gain"] * np.clip(env, 0, 1))[:, None]
    tp = c["start"] + t  # project time of each sample
    if c.get("dull"):  # crossfade to a muffled (lowpassed) copy between two project times, then stay muffled
        d = c["dull"]
        part = np.clip((tp - d["from"]) / max(d["to"] - d["from"], 1e-6), 0, 1)[:, None]
        audio = audio * (1 - part) + sosfilt(butter(2, d["freq"], "lowpass", fs=SR, output="sos"), audio, axis=0) * part
    if c.get("env"):  # gain automation: [[project_time, gain], ...], linear between points, held outside
        pts = sorted(c["env"])
        audio = audio * np.interp(tp, [x for x, _ in pts], [g for _, g in pts])[:, None]
    return audio


def render(project, mute=()):
    volumes = {d: 0.0 if d in mute else 0.7 for d in project["decks"]}
    end = max(c["start"] + c["length"] / c["speed"] for c in project["clips"]) + 3
    mix = np.zeros((int(end * SR), 2), dtype=np.float32)
    beat = 60 / project["bpm"]
    for c in project["clips"]:
        v = volumes.get(c["deck"], 0.7)
        if v == 0:
            continue
        audio = clip_audio(c)
        fx = c["fx"]
        if fx["filter"] != "none":
            audio = sosfilt(butter(2, fx["freq"], fx["filter"], fs=SR, output="sos"), audio, axis=0)
        i = max(0, int(c["start"] * SR))
        n = len(audio)
        mix[i:i + n] += audio[:len(mix) - i] * v
        if fx["echo"]:
            delay, level = int(fx["echo_beats"] * beat * SR), fx["echo_level"]
            j = i + delay
            while level > 0.005 and j < len(mix):
                m = min(n, len(mix) - j)
                mix[j:j + m] += audio[:m] * v * level
                level *= fx["echo_feedback"]
                j += delay
    return mix


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project")
    ap.add_argument("--out")
    ap.add_argument("--mute", default="", help="comma-separated decks to silence, e.g. v,fx")
    ap.add_argument("--m4a", action="store_true", help="also write an AAC .m4a next to the WAV (needs ffmpeg)")
    a = ap.parse_args()
    project = json.loads(Path(a.project).read_text(encoding="utf-8"))
    mute = [d for d in a.mute.split(",") if d]
    mix = render(project, mute)
    chunk = 10 * SR
    peaks = np.abs(mix).max(axis=1)[: len(mix) // chunk * chunk].reshape(-1, chunk).max(axis=1)
    print("peak per 10 s:", " ".join(f"{x:.2f}" for x in peaks))
    peak = float(np.abs(mix).max())
    if peak > 0.97:
        mix *= 0.97 / peak
    default = Path(a.project).with_name(project["name"] + (" (no " + "+".join(mute) + ")" if mute else "") + ".wav")
    out = Path(a.out) if a.out else default
    out.parent.mkdir(parents=True, exist_ok=True)
    sf.write(out, mix, SR, subtype="PCM_16")
    print(f"{out}  ({len(mix) / SR:.0f} s, peak before normalisation {peak:.2f})")
    if a.m4a:
        if not shutil.which("ffmpeg"):
            sys.exit("ffmpeg not found: cannot write the .m4a")
        m4a = out.with_suffix(".m4a")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(out), "-c:a", "aac", "-b:a", "192k", str(m4a)], check=True)
        print(m4a)


if __name__ == "__main__":
    main()

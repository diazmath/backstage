# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "scipy", "soundfile"]
# ///
"""Render a studio project (projects/<name>.json, written by the studio) to a WAV, without the browser.

Same sound as the studio's browser render: speed, gain, fades, filter, echo, and the effects the deck writes on a clip
(fx.reverb, clip.creux = music ducked under a phrase, fx.coupeA = hard stop, fx.avant / fx.apres = effects before and
after a phrase). A clip with none of those effects is rendered exactly like the original script renderer (same WAV to
the sample).

Usage:
  uv run studio_render.py PROJECT.json [--root MIXES_FOLDER] [--out MIX.wav] [--mute v,fx] [--m4a]

--root: the folder that clip paths ("src") are relative to (default: the current folder).
--mute: lanes to silence (e.g. v,fx renders the music alone, for a level check).
"""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import butter, fftconvolve, lfilter, sosfilt

SR = 44100
ROOT = Path.cwd()
sources = {}


def load(src):
    if src not in sources:
        audio, sr = sf.read(ROOT / src, dtype="float32", always_2d=True)
        if sr != SR:
            sys.exit(f"{src}: {sr} Hz, expected {SR}")
        sources[src] = audio if audio.shape[1] == 2 else np.repeat(audio, 2, axis=1)
    return sources[src]


def impulse():
    """The studio's reverb: 2.2 s of decaying stereo noise, fixed seed, normalised like the browser's ConvolverNode
    (-58 dB / mean power)."""
    n = int(SR * 2.2)
    noise = np.random.default_rng(7).uniform(-1, 1, (n, 2)) * ((1 - np.arange(n) / n) ** 3)[:, None]
    return noise * (10 ** (-58 / 20) / np.sqrt(np.mean(noise ** 2)))


def reverb(audio):
    ir = impulse()
    return np.stack([fftconvolve(audio[:, k], ir[:, k]) for k in (0, 1)], axis=1)


def biquad(kind, f0, q):
    """Biquad coefficients like BiquadFilterNode (RBJ formulas)."""
    w = 2 * np.pi * min(f0, SR / 2 - 100) / SR
    alpha, cw = np.sin(w) / (2 * q), np.cos(w)
    if kind == "highpass":
        b = [(1 + cw) / 2, -(1 + cw), (1 + cw) / 2]
    else:  # bandpass (0 dB gain at the centre)
        b = [alpha, 0, -alpha]
    a = [1 + alpha, -2 * cw, 1 - alpha]
    return np.array(b) / a[0], np.array(a) / a[0]


def sweep(audio, kind, f_start, f_end, q=0.7071, block=256):
    """Filter whose frequency glides (geometrically) from f_start to f_end over the whole of `audio`."""
    out, state = np.zeros_like(audio), [np.zeros(2), np.zeros(2)]
    n = len(audio)
    for i in range(0, n, block):
        f = f_start * (f_end / f_start) ** (min(i + block / 2, n) / max(n, 1))
        b, a = biquad(kind, f, q)
        for k in (0, 1):
            out[i:i + block, k], state[k] = lfilter(b, a, audio[i:i + block, k], zi=state[k])
    return out


def fades(x, d=0.03):
    x = x.copy()
    m = min(int(d * SR), len(x) // 2)
    if m:
        x[:m] *= np.linspace(0, 1, m)[:, None]
        x[-m:] *= np.linspace(1, 0, m)[:, None]
    return x


def echoes(x, delay, level, feedback):
    """(offset in samples, sound) of an echo line, until the level is inaudible."""
    res, j = [], delay
    while level > 0.005:
        res.append((j, x * level))
        level *= feedback
        j += delay
    return res


def uses_effects(c):
    fx = c["fx"]
    return (fx.get("reverb", 0) > 0 or bool(c.get("creux")) or fx.get("coupeA") is not None
            or (fx.get("avant") or {}).get("type", "aucun") != "aucun" or (fx.get("apres") or {}).get("type", "aucun") not in ("aucun", "echo"))


def effects(c, audio, i, bpm):
    """Render of a clip that uses the deck's effects. `audio` = the clip after gain and envelope (not filtered yet),
    i = project sample where it starts. Returns (first sample, sound to add to the mix, lane volume not applied)."""
    fx, B = c["fx"], 60 / bpm
    n = len(audio)
    if c.get("creux"):  # music ducked under a phrase (project times)
        tp = c["debut"] + np.arange(n) / SR
        g = np.ones(n)
        for t0, t1, factor, fade in c["creux"]:
            w = np.clip(np.minimum((tp - (t0 - fade)) / fade, ((t1 + fade) - tp) / fade) if fade > 0 else ((tp >= t0) & (tp <= t1)).astype(float), 0, 1)
            g *= 1 - (1 - factor) * w
        audio = audio * g[:, None]
    if fx["filtre"] != "aucun":
        audio = sosfilt(butter(2, fx["freq"], fx["filtre"], fs=SR, output="sos"), audio, axis=0)
    before, after = fx.get("avant") or {"type": "aucun"}, fx.get("apres") or {"type": "aucun"}
    if before["type"] == "filtre":  # "telephone" that opens up over the first D seconds
        m = min(n, int(before.get("temps", 1) * B * SR))
        end = fx["freq"] if fx["filtre"] == "highpass" else 20
        if m > 0:
            audio = audio.copy()
            audio[:m] = sweep(audio[:m], "highpass", 1500, end)
    parts = [(0, audio)]  # (offset from the clip start, sound)
    if fx["echo"]:
        parts += echoes(audio, int(fx["echoTemps"] * B * SR), fx["echoNiveau"], fx["echoRetour"])
    rv = max(fx.get("reverb", 0), 0.5 if after["type"] == "reverb" else 0)
    if rv > 0:
        parts.append((0, reverb(audio) * rv * 0.6))

    D = before.get("temps", 1) * B
    nD = int(D * SR)
    if before["type"] == "swell" and nD > 0:  # reversed reverb rising up to the clip start
        tail = reverb(audio[: int(0.5 * SR)])[::-1][-nD:]
        tail = tail * (np.linspace(0, 1, len(tail)) ** 2)[:, None] * 0.5
        parts.append((-len(tail), tail))
    elif before["type"] == "riser" and nD > 0:  # rising filtered noise
        noise = np.random.default_rng(11).uniform(-1, 1, (nD, 2))
        noise = sweep(noise, "bandpass", 400, 6000, q=1.0) * (np.linspace(0, 1, nD) ** 2 * 0.25)[:, None]
        parts.append((-nD, noise))
    elif before["type"] == "begaie":  # stutter
        k = max(2, round(before.get("temps", 1) * 2))
        bit = fades(audio[: int(0.5 * B * SR)]) * 0.8
        step = int(0.5 * B * SR)
        parts += [(-(k - j) * step, bit) for j in range(k)]

    e = n  # clip end (samples from its start)
    if after["type"] == "lancer":  # throw: high-passed echo of the last word
        bit = sosfilt(butter(2, 300, "highpass", fs=SR, output="sos"), audio[-int(0.45 * SR):], axis=0)
        parts += [(e + j - int(0.5 * B * SR), x) for j, x in echoes(bit, int(0.5 * B * SR), 0.6, 0.55)]
    elif after["type"] == "begaie":
        step = int(0.5 * B * SR)
        bit = fades(audio[-step:])
        parts += [(e + j * step, bit * g) for j, g in enumerate((0.8, 0.6, 0.4))]
    elif after["type"] == "telephone":
        delay = max(1, int(after.get("temps", 1) * B * SR))
        tail = np.zeros((n + delay * 40, 2), dtype=np.float32)
        for j, x in echoes(audio, delay, 0.4, 0.45):
            if j < len(tail):
                tail[j: j + len(x)] += x[: len(tail) - j]
        tail = tail[e:]
        last = np.flatnonzero(np.abs(tail).max(axis=1) > 1e-4)
        tail = tail[: last[-1] + 1 if len(last) else 0]
        if len(tail):
            b, a = biquad("bandpass", 1000, 0.7)
            tail = lfilter(b, a, tail, axis=0)
            m = min(len(tail), int(0.01 * SR))
            tail[:m] *= np.linspace(0, 1, m)[:, None]
            parts.append((e, tail))

    first = min(j for j, _ in parts)
    out = np.zeros((max(j + len(x) for j, x in parts) - first, 2), dtype=np.float32)
    for j, x in parts:
        out[j - first: j - first + len(x)] += x
    if fx.get("coupeA") is not None:  # everything stops at this project time (10 ms fade)
        k = int(fx["coupeA"] * SR) - (i + first)
        m = int(0.01 * SR)
        if k < len(out):
            out[max(0, k):] = 0
            a = max(0, k - m)
            if k > 0:
                out[a:k] *= np.linspace(1, 0, m)[m - (k - a):, None]
    return i + first, out


def render(project, mute=()):
    solo = any(p["solo"] for p in project["pistes"])
    volumes = {p["id"]: 0 if p["muet"] or (solo and not p["solo"]) else p["volume"] for p in project["pistes"]}
    for lane in mute:
        volumes[lane] = 0
    end = max(c["debut"] + c["duree"] / c["vitesse"] for c in project["clips"]) + 3
    mix = np.zeros((int(end * SR), 2), dtype=np.float32)
    for c in project["clips"]:
        source = load(c["src"])
        n = int(c["duree"] / c["vitesse"] * SR)
        pos = c["offset"] * SR + np.arange(n) * c["vitesse"]
        pos = pos[pos < len(source) - 1]
        audio = np.stack([np.interp(pos, np.arange(len(source)), source[:, k]) for k in (0, 1)], axis=1)
        n = len(audio)
        t = np.arange(n) / SR
        env = np.ones(n)
        if c["fonduEntree"] > 0:
            env = np.minimum(env, t / c["fonduEntree"])
        if c["fonduSortie"] > 0:
            env = np.minimum(env, (n / SR - t) / c["fonduSortie"])
        audio *= (c["gain"] * env)[:, None]
        fx = c["fx"]
        if uses_effects(c):
            first, out = effects(c, audio, int(c["debut"] * SR), project["bpm"])
            if first < 0:
                out, first = out[-first:], 0
            m = max(0, min(len(out), len(mix) - first))
            mix[first: first + m] += out[:m] * volumes[c["piste"]]
            continue
        if fx["filtre"] != "aucun":
            audio = sosfilt(butter(2, fx["freq"], fx["filtre"], fs=SR, output="sos"), audio, axis=0)
        i = int(c["debut"] * SR)
        v = volumes[c["piste"]]
        mix[i: i + n] += audio[: len(mix) - i] * v
        if fx["echo"]:
            delay, level = int(fx["echoTemps"] * 60 / project["bpm"] * SR), fx["echoNiveau"]
            j = i + delay
            while level > 0.005 and j < len(mix):
                m = min(n, len(mix) - j)
                mix[j: j + m] += audio[:m] * v * level
                level *= fx["echoRetour"]
                j += delay
    return mix


def main():
    global ROOT
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project")
    ap.add_argument("--root", default=".")
    ap.add_argument("--out")
    ap.add_argument("--mute", default="", help="comma-separated lanes to silence, e.g. v,fx")
    ap.add_argument("--m4a", action="store_true", help="also write an AAC .m4a next to the WAV (needs ffmpeg)")
    a = ap.parse_args()
    ROOT = Path(a.root).resolve()
    project = json.loads(Path(a.project).read_text(encoding="utf-8"))
    mute = [d for d in a.mute.split(",") if d]
    mix = render(project, mute)
    chunk = 10 * SR
    peaks = np.abs(mix).max(axis=1)[: len(mix) // chunk * chunk].reshape(-1, chunk).max(axis=1)
    print("peak per 10 s:", " ".join(f"{x:.2f}" for x in peaks))
    peak = np.abs(mix).max()
    if peak > 0.97:
        mix *= 0.97 / peak
    out = Path(a.out) if a.out else Path(a.project).with_suffix(".wav")
    out.parent.mkdir(parents=True, exist_ok=True)
    sf.write(out, mix, SR, subtype="PCM_16")
    print(f"{out}  ({len(mix) / SR:.0f} s, peak before normalisation {peak:.2f})")
    if a.m4a:
        if not shutil.which("ffmpeg"):
            sys.exit("ffmpeg not found: cannot write the .m4a")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(out), "-c:a", "aac", "-b:a", "192k", str(out.with_suffix(".m4a"))], check=True)
        print(out.with_suffix(".m4a"))


if __name__ == "__main__":
    main()

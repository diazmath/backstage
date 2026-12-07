# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "scipy", "soundfile", "librosa"]
# ///
"""Analyse tracks for a DJ mix: tempo, first beat, drops, estimated key, energy per 8-bar block.

Usage:
  uv run analyze_tracks.py tracks/*.wav [--out analysis.json]

A drop = the bass comes back at once after at least 4 bars with almost no bass. Drop times are the first strong kick,
which is what the plan calls bar 0. Always read the 8-bar block view too: automatic drops can miss a soft drop or
catch a false one; the agent picks the reference drop of each track from this output.
"""
import argparse
import json
from pathlib import Path

import librosa
import numpy as np
from scipy.signal import butter, sosfiltfilt

SR = 22050
NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


def mmss(t):
    return f"{int(t) // 60}:{int(t) % 60:02d}"


def key_of(y):
    chroma = librosa.feature.chroma_cqt(y=librosa.effects.harmonic(y), sr=SR).mean(axis=1)
    scores = [(np.corrcoef(np.roll(profile, i), chroma)[0, 1], f"{NOTES[i]} {name}")
              for i in range(12) for profile, name in ((MAJOR, "major"), (MINOR, "minor"))]
    return sorted(scores, reverse=True)[0][1]


def kick_near(bass, t, beat):
    """Snap a drop to the real attack of the kick (the beat grid can lock on hi-hats, half a beat off)."""
    a, b = max(0, int((t - 0.6 * beat) * SR)), int((t + 0.75 * beat) * SR)
    win = int(0.005 * SR)
    env = np.convolve(np.abs(bass[a:b]), np.ones(win) / win, mode="same")
    if not len(env) or env.max() <= 0:
        return float(t)
    return float((a + np.flatnonzero(env > 0.5 * env.max())[0]) / SR)


def analyse(path):
    y, _ = librosa.load(path, sr=SR, mono=True)
    duration = len(y) / SR
    onset = librosa.onset.onset_strength(y=y, sr=SR)
    _, beats = librosa.beat.beat_track(onset_envelope=onset, sr=SR, units="time")
    # dance tracks have a fixed tempo: search to 0.1 BPM the regular grid that best fits the onsets (and its phase)
    approx = 60 / np.median(np.diff(beats)) if len(beats) > 2 else 120.0
    t_env = librosa.times_like(onset, sr=SR)
    best = (-1, approx, 0.0)
    for bpm in np.arange(round(approx) - 3, round(approx) + 3.01, 0.1):
        phase = (t_env * bpm / 60) % 1
        histo = np.bincount((phase * 32).astype(int) % 32, weights=onset, minlength=32)
        if histo.max() > best[0]:
            best = (histo.max(), bpm, (histo.argmax() + 0.5) / 32 * 60 / bpm)
    _, bpm, first_beat = best
    bar = 240 / bpm

    bass = sosfiltfilt(butter(4, 120, "lowpass", fs=SR, output="sos"), y)
    edges = np.arange(first_beat, duration, 60 / bpm)

    def per_beat(signal):
        return np.array([np.sqrt(np.mean(signal[int(a * SR):int((a + 60 / bpm) * SR)] ** 2) + 1e-12) for a in edges])

    e_bass, e_all = per_beat(bass), per_beat(y)
    ref_b, ref_a = np.percentile(e_bass, 95), np.percentile(e_all, 95)
    strong = e_bass > 0.5 * ref_b
    drops = []
    for i in range(16, len(strong) - 16):
        if strong[i:i + 16].mean() > 0.8 and strong[i - 16:i].mean() < 0.25:
            j = next((k for k in range(i, i + 16) if strong[k:k + 4].all()), i)
            if not drops or edges[j] - drops[-1] > 8 * bar:
                drops.append(kick_near(bass, edges[j], 60 / bpm))

    result = {"bpm": round(float(bpm), 1), "first_beat": round(float(first_beat), 3), "duration": round(duration, 2),
              "drops": [round(d, 3) for d in drops], "key": key_of(y)}
    print(f"\n=== {Path(path).name}")
    print(f"duration {mmss(duration)}   tempo {bpm:.1f} BPM (bar = {bar:.3f} s)   key ~ {result['key']}")
    print("drops (bass returns after a break): " + (", ".join(f"{mmss(d)} ({d:.2f} s)" for d in drops) or "none detected"))
    print("8-bar blocks (bass | overall level, % of max):")
    for k in range(0, len(edges), 32):
        b, t = e_bass[k:k + 32].mean() / ref_b, e_all[k:k + 32].mean() / ref_a
        print(f"  {mmss(edges[k]):>5}  bass {'#' * int(b * 20):<20} {b * 100:3.0f}%   all {'#' * int(t * 20):<20} {t * 100:3.0f}%")
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+")
    ap.add_argument("--out", default="analysis.json")
    a = ap.parse_args()
    out = Path(a.out)
    results = json.loads(out.read_text()) if out.exists() else {}
    for f in a.files:
        results[Path(f).name] = analyse(f)
    out.write_text(json.dumps(results, indent=1), encoding="utf-8")
    print(f"\n{out}")


if __name__ == "__main__":
    main()

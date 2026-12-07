# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "scipy", "soundfile"]
# ///
"""Measure every phrase of a project, since the agent cannot listen to the mix.

Usage:
  uv run check_levels.py PROJECT.json

Renders the music alone (voice decks muted, at the scale render.py gives a file rendered with --mute v) and prints,
for each voice clip: time, bar, role, duration, gain, music level under it, and flags. Then a drop table (drop time, phrase, recalled word) to give to the person with the mix.

Targets (RMS of the music under the phrase):
  before_drop  ~0.01-0.02 (near silence)      over (ducked music)  ~0.03-0.06      recall (full drop)  ~0.10-0.20
Flags: LOUD MUSIC (> 0.08 under a phrase), GAIN (> 4: quiet source, hiss), OVERLAP (two phrases on the same deck),
SHORT BREATH (< 0.7 s between the end of a double-call or break phrase and the drop or the music coming back),
SUNG (the track's vocals stem is loud under the phrase: the person would talk over the singer; needs "vocals" on the
track in the plan).
"""
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent))
from render import SR, render  # noqa: E402

_stems = {}


def stem_level(path, a, b):
    """RMS of a vocals stem between a and b (seconds in the file), relative to its loud passages."""
    if path not in _stems:
        y, sr = sf.read(path, dtype="float32", always_2d=True)
        y = y.mean(axis=1)
        frames = np.sqrt(np.mean(y[: len(y) // sr * sr].reshape(-1, sr) ** 2, axis=1))
        _stems[path] = (y, sr, max(np.percentile(frames, 95), 1e-6))
    y, sr, ref = _stems[path]
    x = y[max(0, int(a * sr)):max(0, int(b * sr))]
    return float(np.sqrt(np.mean(x ** 2)) / ref) if len(x) else 0.0


def sung_under(project, a, b):
    """Highest relative vocals level of the music clips playing between project times a and b."""
    worst = 0.0
    for c in project["clips"]:
        if c["kind"] != "music" or not c.get("vocals") or c["gain"] < 0.2:
            continue
        s, e = c["start"], c["start"] + c["length"] / c["speed"]
        lo, hi = max(a, s), min(b, e)
        if hi - lo > 0.1:
            worst = max(worst, stem_level(c["vocals"], c["offset"] + (lo - s) * c["speed"], c["offset"] + (hi - s) * c["speed"]))
    return worst


def mmss(t):
    return f"{int(t) // 60}:{t % 60:04.1f}"


def main():
    project = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    music = render(project, mute=("v", "fx"))
    fx_only = render(project, mute=tuple(d for d in project["decks"] if d != "fx"))
    n = min(len(music), len(fx_only))
    peak = float(np.abs(music[:n] + fx_only[:n]).max())  # the targets were calibrated on the render without the
    music = music.mean(axis=1) * min(1.0, 0.97 / max(peak, 1e-9))  # phrase deck, peak-normalised like render.py
    bar = 240 / project["bpm"]
    voices = sorted((c for c in project["clips"] if c["kind"] == "voice"), key=lambda c: c["start"])
    problems = 0
    for k, c in enumerate(voices):
        a = c["start"]
        b = a + c["length"] / c["speed"]
        level = float(np.sqrt(np.mean(music[int((a + 0.1) * SR):max(int((a + 0.1) * SR) + 1, int((b - 0.1) * SR))] ** 2)))
        role = c.get("role", "phrase")
        flags = []
        if role in ("phrase", "before_drop", "chain", "break") and level > 0.08:
            flags.append("LOUD MUSIC")
        if c["gain"] > 4:
            flags.append("GAIN")
        if any(d["deck"] == c["deck"] and d["start"] < a < d["start"] + d["length"] / d["speed"] - 0.05 for d in voices[:k]):
            flags.append("OVERLAP")
        if role in ("before_drop", "break"):
            breath = c["drop_at"] - (b - 0.15)  # bounds() keeps 0.15 s of tail after the last word
            flags.append(f"breath {breath:.2f}s")
            if breath < 0.7:
                flags.append("SHORT BREATH")
        if role != "recall" and role != "chop":
            sung = sung_under(project, a, b)
            if sung > 0.3:
                flags.append(f"SUNG {sung:.2f}")
        problems += any(f.isupper() for f in flags)
        print(f"{mmss(a)}  bar {a / bar:5.1f}  {role:11} {b - a:4.1f}s  gain {c['gain']:.1f}  music {level:.3f}  "
              f"{' '.join(flags):24} {c['name'][:50]}")

    print("\nDrop table (give it with the mix):")
    print("| Drop | Time | Phrase before the drop | Recalled |")
    print("|---|---|---|---|")
    for n, c in enumerate(v for v in voices if v.get("role") == "before_drop"):
        rec = [r["name"].removesuffix(" (recall)") for r in voices if r.get("role") == "recall" and r["src"] == c["src"]
               and 0 < r["start"] - c["drop_at"] < 6 * bar]
        print(f"| {n + 1} | {mmss(c['drop_at'])} | {c['name']} | {'yes, 2 bars after' if rec else '-'}"
              f"{' (x' + str(len(rec)) + ')' if len(rec) > 1 else ''} |")
    print(f"\n{len(voices)} voice clips, {problems} with a flag to fix or to mention.")
    print("Not measured (say so): who is speaking, whether a recall sounds good, whether the transitions feel right.")


if __name__ == "__main__":
    main()

# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "soundfile"]
# ///
"""Cut clean phrase files (isolated voice) out of a recording of the speaker.

Usage:
  uv run extract_phrases.py SOURCE.wav LIST.json OUT_DIR [--no-isolate]

LIST.json: [[number, start_s, end_s, "short_name", key_word_start_s_or_null], ...]
  start/end = times in SOURCE, taken from the word timestamps of the transcript (end = end of the last word + 0.1-0.3 s:
  clipped word endings are the most common mistake).
  key_word_start = time (in SOURCE) where the key word starts, for a recall after a drop.

Steps: glue the passages (with 0.6 s of margin) into one batch, isolate the voice once on that batch with BS-Roformer
(much faster than the whole recording; skipped with --no-isolate for a clean home recording), re-cut each phrase on the
nearest energy dip around its edges (avoids clipped words), write OUT_DIR/NN__short_name.wav and print its duration,
level and "word=..." (seconds of the key word INSIDE the cut file: the "word" value of a before_drop phrase).
"""
import argparse
import json
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent))
from separate import separate  # noqa: E402

MARGIN = 0.6


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source")
    ap.add_argument("list")
    ap.add_argument("out_dir")
    ap.add_argument("--no-isolate", action="store_true", help="keep the voice as is (clean recording, no music behind)")
    a = ap.parse_args()
    items = json.loads(Path(a.list).read_text(encoding="utf-8"))
    sr = sf.info(a.source).samplerate
    if sr != 44100:
        sys.exit(f"{a.source}: {sr} Hz, convert it to 44.1 kHz stereo first (see SKILL.md, step 1)")
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        parts, pos, shift = [], 0, {}
        for n, start, end, *_ in items:
            i = max(0, int((start - MARGIN) * sr))
            x, _ = sf.read(a.source, start=i, stop=int((end + MARGIN) * sr), dtype="float32", always_2d=True)
            shift[n] = pos - i  # index in the batch = index in the source + shift
            parts.append(x)
            pos += len(x)
        batch = Path(tmp) / "batch.wav"
        sf.write(batch, np.concatenate(parts), sr)
        if not a.no_isolate:
            batch = separate(batch, Path(tmp) / "out", stems=("Vocals",))["Vocals"]
        y, sr = sf.read(batch, dtype="float32", always_2d=True)

    env = np.convolve(np.abs(y).max(axis=1), np.ones(441) / 441, mode="same")

    def dip(i, before, after):
        lo, hi = max(0, i - int(before * sr)), min(len(env), i + int(after * sr))
        return lo + int(np.argmin(env[lo:hi]))

    for n, start, end, name, *rest in items:
        word = rest[0] if rest else None
        d = shift[n]
        i, j = dip(int(start * sr) + d, 0.12, 0.06), dip(int(end * sr) + d, 0.08, 0.12)
        x = y[i:j]
        sf.write(out / f"{n:02d}__{name}.wav", x, sr, subtype="PCM_16")
        print(f"{n:02d} {len(x) / sr:.2f}s rms {np.sqrt((x ** 2).mean()):.3f}",
              f"word={word - (i - d) / sr:.2f}" if word else "", name)


if __name__ == "__main__":
    main()

"""Split a whole file into vocals and instrumental (BS-Roformer via audio-separator), locally.

Usage:
  python3 separate.py INPUT.wav OUT_DIR      (standard library only; it calls uvx audio-separator)

Writes OUT_DIR/<name>__vocals.wav and OUT_DIR/<name>__instrumental.wav. Use it for:
  - a sung track: the vocals stem lets check_levels.py flag phrases placed over the singer; the instrumental is the
    music for an interlude where the speaker talks;
  - a noisy recording of the speaker before transcription (Whisper is more precise on a clean voice).
The first run downloads the model (~600 MB). It is heavy: run at most 2-3 separations at the same time.
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

MODEL = "model_bs_roformer_ep_317_sdr_12.9755.ckpt"
MODEL_DIR = Path.home() / ".cache" / "audio-separator-models"


def separate(src, out_dir, stems=("Vocals", "Instrumental")):
    src, out_dir = Path(src).resolve(), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        cmd = ["uvx", "--python", "3.11", "--from", "audio-separator[cpu]", "audio-separator", str(src),
               "--model_filename", MODEL, "--output_dir", tmp, "--output_format", "WAV", "--model_file_dir", str(MODEL_DIR)]
        if len(stems) == 1:
            cmd += ["--single_stem", stems[0]]
        subprocess.run(cmd, check=True, capture_output=True)
        written = {}
        for f in Path(tmp).glob("*.wav"):
            for s in stems:
                if f"({s})" in f.name:
                    dest = out_dir / f"{src.stem}__{s.lower()}.wav"
                    shutil.move(str(f), dest)
                    written[s] = dest
    return written


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    for stem, path in separate(sys.argv[1], sys.argv[2]).items():
        print(stem, path)

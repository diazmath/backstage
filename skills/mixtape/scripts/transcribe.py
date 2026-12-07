# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = [
#   "mlx-whisper; sys_platform == 'darwin' and platform_machine == 'arm64'",
#   "faster-whisper; sys_platform != 'darwin' or platform_machine != 'arm64'",
# ]
# ///
"""Local Whisper with one timestamp per word (mlx-whisper on Apple Silicon, faster-whisper elsewhere).

Usage:
  uv run transcribe.py SOURCE.wav --out transcript.json [--lang en]      transcript of the speaker's recording
  uv run transcribe.py --check phrases/*.wav [--lang en] [--words]       re-transcribe cut phrases to verify them

Transcript format (same for both engines): {"text", "segments": [{"start", "end", "text", "words": [{"word", "start",
"end"}]}]}. --check prints what each clip really says: a missing or different last word = the cut is too tight.
--words also prints every word's start inside the clip (use it for the "word" of a recall). --json (with --check) prints
one JSON line instead: {"file": {"texte", "mots": [{"mot", "debut", "fin"}]}} (used by the studio).
First run downloads the model (~1.5-3 GB). Pass --model to use a smaller one (e.g. "small" / "mlx-community/whisper-small-mlx").
"""
import argparse
import json
import platform
import sys
from pathlib import Path

APPLE = sys.platform == "darwin" and platform.machine() == "arm64"


def transcribe(path, lang=None, words=True, model=None):
    if APPLE:
        import mlx_whisper
        return mlx_whisper.transcribe(str(path), path_or_hf_repo=model or "mlx-community/whisper-large-v3-mlx", language=lang,
                                      word_timestamps=words, condition_on_previous_text=False,
                                      hallucination_silence_threshold=2.0 if words else None)
    from faster_whisper import WhisperModel
    m = WhisperModel(model or "large-v3", device="auto", compute_type="int8")
    segs, _ = m.transcribe(str(path), language=lang, word_timestamps=words, condition_on_previous_text=False, vad_filter=True)
    out = []
    for s in segs:
        out.append({"start": s.start, "end": s.end, "text": s.text,
                    "words": [{"word": w.word, "start": w.start, "end": w.end} for w in (s.words or [])]})
    return {"text": "".join(s["text"] for s in out), "segments": out}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+")
    ap.add_argument("--out", help="transcript JSON (source mode)")
    ap.add_argument("--lang", help="language code, e.g. en, fr, es (auto-detected if omitted)")
    ap.add_argument("--check", action="store_true", help="verify cut phrase files")
    ap.add_argument("--words", action="store_true", help="with --check: print each word's start time")
    ap.add_argument("--json", action="store_true", help="with --check: print one JSON line with every word of each file")
    ap.add_argument("--model")
    a = ap.parse_args()
    if not a.check:
        if len(a.files) != 1 or not a.out:
            sys.exit("source mode: one file and --out")
        r = transcribe(a.files[0], a.lang, True, a.model)
        r = {"text": r["text"], "segments": [{k: s[k] for k in ("start", "end", "text", "words")} for s in r["segments"]]}
        Path(a.out).write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        for s in r["segments"]:
            print(f"{s['start']:8.2f} {s['end']:8.2f}  {s['text'].strip()}")
        print(a.out)
        return
    if a.json:
        res = {}
        for f in a.files:
            r = transcribe(f, a.lang, True, a.model)
            res[f] = {"texte": r["text"].strip(), "mots": [{"mot": w["word"].strip(), "debut": round(w["start"], 3), "fin": round(w["end"], 3)}
                                                         for s in r["segments"] for w in s.get("words", [])]}
        print(json.dumps(res, ensure_ascii=False))
        return
    for f in sorted(a.files):
        r = transcribe(f, a.lang, a.words, a.model)
        print(f"{Path(f).name[:48]} -> {r['text'].strip()}")
        if a.words:
            print("    " + " ".join(f"{w['word'].strip()}@{w['start']:.2f}" for s in r["segments"] for w in s.get("words", [])))


if __name__ == "__main__":
    main()

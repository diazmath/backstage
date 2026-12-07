# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "scipy", "soundfile", "librosa"]
# ///
"""Turn a mix plan (JSON written by the agent) into a project: a list of timed audio clips that render.py plays.

Usage:
  uv run build_mix.py PLAN.json [--out PROJECT.json]

The plan format is documented in references/plan-format.md (example: assets/example-plan.json).
Paths in the plan are relative to the plan file. Phrase files may be glob patterns ("phrases/07__*.wav").

Vocabulary:
  bar 0 of a track = the first kick of its reference drop (negative bars = before it).
  A "segment" places a track on the project timeline: its `anchor_bar` falls at the time `at`.
  The same track can be used by several segments (to jump from one part of the track to another).
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import butter, sosfilt, sosfiltfilt

SR = 44100
MARGIN = 0.015  # silence kept before the attack of the first word
ECHO_VOICE = {"echo": True, "echo_beats": 0.75, "echo_feedback": 0.22, "echo_level": 0.22}
ECHO_OUT = {"echo": True, "echo_beats": 0.75, "echo_feedback": 0.45, "echo_level": 0.3}
MAX_TEMPO_GAP = 0.06  # above this, two tracks are not layered (see references/rules.md)

clips = []
warnings = []
_audio_cache = {}
_bounds_cache = {}


def load(path):
    path = str(path)
    if path not in _audio_cache:
        audio, sr = sf.read(path, dtype="float32", always_2d=True)
        if sr != SR:
            sys.exit(f"{path}: {sr} Hz, convert it to 44.1 kHz first (see SKILL.md, step 1)")
        _audio_cache[path] = audio if audio.shape[1] == 2 else np.repeat(audio[:, :1], 2, axis=1)
    return _audio_cache[path]


def add_clip(src, name, kind, deck, start, offset, length, gain=1.0, fade_in=0.003, fade_out=0.003, speed=1.0, **extra):
    fx = {"filter": "none", "freq": 800, "echo": False, "echo_beats": 0.75, "echo_feedback": 0.3, "echo_level": 0.35}
    meta = {k: extra.pop(k) for k in list(extra) if k not in fx}
    c = {
        "id": f"c{len(clips):03d}", "src": str(src), "name": name, "kind": kind, "deck": deck,
        "start": round(start, 4), "offset": round(offset, 4), "length": round(length, 4),
        "gain": round(gain, 3), "fade_in": round(fade_in, 4), "fade_out": round(fade_out, 4), "speed": round(speed, 6),
        "fx": {**fx, **extra}, **meta,
    }
    clips.append(c)
    return c


def end_of(c):
    return c["start"] + c["length"] / c["speed"]


# ---------------------------------------------------------------- music

class Segment:
    """A track placed on the timeline: bar `anchor_bar` of the track falls at project time `at`."""

    def __init__(self, track, deck, anchor_bar, at, play_bpm=None):
        self.track, self.deck = track, deck
        self.src = track["path"]
        self.bpm, self.bar0 = track["bpm"], track["bar0"]
        self.speed = (play_bpm or self.bpm) / self.bpm  # plays faster/slower like a turntable (pitch moves too)
        self.bar = 240 / self.bpm  # one bar in the file, in seconds
        self.t0 = at - anchor_bar * self.bar / self.speed  # project time of bar 0
        self.end = None

    @property
    def played_bar(self):
        return self.bar / self.speed

    def t(self, bar):
        return self.t0 + bar * self.bar / self.speed

    def clip(self, start_bar, end_bar=None, src=None, **options):
        src = src or self.src
        offset = self.bar0 + start_bar * self.bar
        length = (end_bar - start_bar) * self.bar if end_bar is not None else sf.info(src).duration - offset
        if -0.05 < offset < 0:  # rounding of the drop time
            offset, length = 0.0, length + offset
        if offset < 0:
            sys.exit(f"{self.track['id']}: bar {start_bar} starts before the beginning of the file")
        meta = {"track": self.track["id"]}
        if self.track.get("vocals_path"):
            meta["vocals"] = self.track["vocals_path"]
        return add_clip(src, self.track.get("title", self.track["id"]), "music", self.deck, self.t(start_bar), offset, length,
                        speed=self.speed, **meta, **options)


def cut(c, t):
    """Split a music clip at project time t; return the second half (or None)."""
    v, start = c["speed"], c["start"]
    if not start + 0.01 < t < end_of(c) - 0.01:
        return None
    rest = {**c, "id": f"c{len(clips):03d}", "fx": dict(c["fx"]), "start": round(t, 4),
            "offset": round(c["offset"] + (t - start) * v, 4), "length": round((end_of(c) - t) * v, 4), "fade_in": 0.003}
    c.update(length=round((t - start) * v, 4), fade_out=0.003)
    clips.append(rest)
    return rest


def music_between(t0, t1):
    """Cut every music clip at t0 and t1 and return the clips lying between them."""
    for t in (t0, t1):
        for c in [c for c in clips if c["kind"] == "music"]:
            cut(c, t)
    return [c for c in clips if c["kind"] == "music" and c["start"] >= t0 - 0.01 and end_of(c) <= t1 + 0.01]


def duck(t0, t1, factor=0.45, fade=0.15):
    """Lower the music between t0 and t1 so the voice is heard, with crossfades at the edges."""
    for c in music_between(t0 - fade, t1 + fade):
        v, end = c["speed"], end_of(c)
        for d in clips:  # neighbours fade out/in while the ducked copy fades in/out
            if d is not c and d["src"] == c["src"] and d["deck"] == c["deck"]:
                if abs(end_of(d) - c["start"]) < 0.01:
                    d["fade_out"] = fade
                if abs(d["start"] - end) < 0.01:
                    d["fade_in"] = fade
        c.update(gain=round(c["gain"] * factor, 3), start=round(c["start"] - fade, 4), offset=round(c["offset"] - fade * v, 4),
                 length=round(c["length"] + 2 * fade * v, 4), fade_in=fade, fade_out=fade)


def stretch(audio, duration):
    """Stretch a piece of music to `duration` seconds without changing its pitch (rubberband, else librosa)."""
    if shutil.which("rubberband"):
        with tempfile.TemporaryDirectory() as d:
            sf.write(f"{d}/a.wav", audio, SR)
            subprocess.run(["rubberband", "-q", "--fine", "--time", f"{duration * SR / len(audio):.6f}", f"{d}/a.wav", f"{d}/b.wav"], capture_output=True,
                           check=True)
            out = sf.read(f"{d}/b.wav", dtype="float32", always_2d=True)[0]
    else:
        import librosa
        rate = len(audio) / (duration * SR)
        out = np.stack([librosa.effects.time_stretch(audio[:, k], rate=rate) for k in (0, 1)], axis=1)
    n = int(round(duration * SR))
    return np.pad(out, ((0, max(0, n - len(out))), (0, 0)))[:n]


def make_loop_bridge(src, bar, bar0, loop_bar, length, host_bars, host_bar, out):
    """Write `out`: `length` bars of `src` stretched to the host tempo, looped over `host_bars` host bars, click-free
    joins, bass removed then coming back halfway, volume rising continuously."""
    audio = load(src)
    a = bar0 + loop_bar * bar
    turn = stretch(audio[int(a * SR):int((a + length * bar) * SR)], length * host_bar)
    edge = int(0.006 * SR)
    turn[:edge] *= np.linspace(0, 1, edge)[:, None]
    turn[-edge:] *= np.linspace(1, 0, edge)[:, None]
    bridge = np.concatenate([turn] * max(1, host_bars // length))
    x = np.arange(len(bridge)) / SR / host_bar  # position in host bars
    no_bass = sosfiltfilt(butter(2, 250, "highpass", fs=SR, output="sos"), bridge, axis=0)
    bass = np.clip(x - (host_bars / 2 - 0.5), 0, 1)[:, None]
    volume = (0.06 + 0.94 * np.clip(x / (host_bars * 0.7), 0, 1) ** 1.3)[:, None]
    out.parent.mkdir(parents=True, exist_ok=True)
    sf.write(out, ((no_bass * (1 - bass) + bridge * bass) * volume).astype("float32"), SR)


# ---------------------------------------------------------------- voice

def bounds(path):
    """Trim a phrase file on its real attack (Whisper often starts a word early) and keep a generous tail.
    Returns (offset, length, gain) where gain brings the phrase to a common loudness."""
    if path not in _bounds_cache:
        v = sosfilt(butter(4, 110, "highpass", fs=SR, output="sos"), load(path), axis=0)
        active = np.abs(v).max(axis=1) > 0.02
        rms = np.sqrt(np.mean(v[active] ** 2)) if active.any() else 1.0
        win = int(0.005 * SR)
        env = np.convolve(np.abs(v).max(axis=1), np.ones(win) / win, mode="same")
        loud = np.flatnonzero(env > 0.1 * env.max())
        if not len(loud):
            sys.exit(f"{path}: silent file")
        start = max(0, loud[0] - int(MARGIN * SR))
        end = min(len(v), np.flatnonzero(env > 0.03 * env.max())[-1] + int(0.15 * SR))
        _bounds_cache[path] = (start / SR, (end - start) / SR, 0.20 / rms)
    return _bounds_cache[path]


def phrase_name(path):
    stem = Path(path).stem
    return stem.split("__", 1)[-1].replace("_", " ")


def voice(path, t, louder=1.0, deck="v", role="phrase", **fx):
    offset, length, gain = bounds(path)
    if gain > 4:
        warnings.append(f"{Path(path).name}: gain {gain:.1f} (quiet source, hiss risk)")
    add_clip(path, phrase_name(path), "voice", deck, t, offset, length, gain=gain * louder, fade_in=0.005, fade_out=0.08,
             filter="highpass", freq=110, role=role, **fx)
    return length


def over(path, seg, bar, beat=0, duck_to=0.45, louder=1.4):
    """Phrase on top of the music, starting on a bar (+ beats): the music is ducked under it."""
    t = seg.t(bar) + beat * seg.played_bar / 4 - MARGIN
    length = voice(path, t, louder=louder, **ECHO_VOICE)
    if duck_to < 1:
        duck(t, t + length, duck_to)


def recall(path, word_at, t, label="recall"):
    """Replay the end of a phrase from its key word (word_at = seconds into the phrase file) at time t, over the drop,
    with a lot of echo."""
    offset, length, gain = bounds(path)
    win = int(0.02 * SR)
    env = np.convolve(np.abs(load(path)).max(axis=1), np.ones(win) / win, mode="same")
    a, b = max(0, int((word_at - 0.12) * SR)), int((word_at + 0.05) * SR)
    start = (a + int(np.argmin(env[a:b]))) / SR  # nearest dip = start of the word
    length = offset + length - start
    add_clip(path, f"{phrase_name(path)} ({label})", "voice", "fx", t - 0.02, start, length, gain=gain * 1.5, fade_in=0.015,
             fade_out=0.08, filter="highpass", freq=250, echo=True, echo_beats=0.75, echo_feedback=0.5, echo_level=0.45, role="recall")
    duck(t, t + length, factor=0.7)


def before_drop(path, seg, bar, word=None, word2=None, breath_beats=2, breath=None, cut_gap=0.05):
    """Double call: the music stops on a whole beat, its last beat leaves in an echo, the phrase is said in the gap,
    then a breath of silence and the drop hits. The breath is `breath_beats` beats (2 = about 1 s at 126 BPM) or
    `breath` seconds if given; the cut falls at least `cut_gap` seconds before the phrase starts. Optional recalls of
    the key word 2 bars after the drop (word) and of the very last word 4 bars after (word2)."""
    _, length, _ = bounds(path)
    beat = seg.played_bar / 4
    drop = seg.t(bar)
    finish = drop - (breath if breath is not None else breath_beats * beat)  # last word over (bounds() keeps 0.15 s of tail)
    start = finish + 0.15 - length
    t0 = drop - np.ceil((drop - start + cut_gap) / beat) * beat
    for c in music_between(t0, drop):
        clips.remove(c)
    for c in music_between(t0 - beat, t0):  # last beat before the cut leaves in an echo
        c["fade_out"] = 0.05
        c["fx"].update(echo=True, echo_beats=0.5, echo_feedback=0.65, echo_level=0.6)
    voice(path, start, louder=1.2, role="before_drop", drop_at=round(drop, 4), **{**ECHO_VOICE, "echo_level": 0.3})
    if word is not None:
        recall(path, word, seg.t(bar + 2))
    if word2 is not None:
        recall(path, word2, seg.t(bar + 4))


def spoken_break(path, seg, bar, fade=2.0, breath=None, dull_hz=400, floor=0.15, louder=1.0, echo=False):
    """Phrase said alone before the music comes back (end of a spoken intro, a pause before a restart). The music
    playing before it fades to `floor` and gets muffled (lowpass `dull_hz`) over `fade` seconds, then dies out under
    the phrase and is silent when the last word ends; after `breath` seconds of silence (default 2 beats), the music
    comes back at bar `bar` of `seg` (on its grid): start the next segment's first clip there."""
    _, length, _ = bounds(path)
    back = seg.t(bar)
    silence = back - (breath if breath is not None else 2 * seg.played_bar / 4)  # last word over, music at zero
    start = silence + 0.15 - length
    t_fade = start - fade
    for c in music_between(silence, back):
        if c["start"] < back - 0.01:
            clips.remove(c)
    for c in music_between(t_fade, silence):
        c.setdefault("env", []).extend([[round(t_fade, 4), 1.0], [round(start, 4), floor], [round(silence, 4), 0.0]])
        c["dull"] = {"freq": dull_hz, "from": round(t_fade, 4), "to": round(start, 4)}
    for c in clips:  # no crossfade dip where the music was split at the fade start
        if c["kind"] == "music" and abs(c["start"] - t_fade) < 0.002:
            c["fade_in"] = 0
        if c["kind"] == "music" and abs(end_of(c) - t_fade) < 0.002:
            c["fade_out"] = 0
    fx = ECHO_VOICE if echo else {}
    voice(path, start, louder=louder, role="break", drop_at=round(back, 4), **fx)


def chop(seg, bar, hits):
    """Chopped word on the beat: hits = [[bar_offset, beat, phrase_path, volume], ...] relative to `bar`."""
    beat = seg.played_bar / 4
    for b, bt, path, vol in hits:
        offset, length, gain = bounds(path)
        add_clip(path, phrase_name(path), "voice", "fx", seg.t(bar) + (4 * b + bt) * beat - MARGIN, offset, length,
                 gain=gain * vol * 1.3, fade_in=0.005, fade_out=0.02, filter="highpass", freq=110, role="chop")


def chain(seg, bar, until, paths, max_gap=0.7, duck_to=1.0):
    """Phrases one after another from `bar` to project time `until`, with equal pauses (at most max_gap s).
    For interludes where the voice should talk almost non-stop. duck_to < 1 lowers the music under the whole chain."""
    lengths = [bounds(p)[1] for p in paths]
    t = seg.t(bar) + 0.25
    gap = min(max_gap, max(0.15, (until - t - sum(lengths)) / max(1, len(lengths) - 1)))
    for p, d in zip(paths, lengths):
        voice(p, t, role="chain")
        t += d + gap
    if duck_to < 1:
        duck(seg.t(bar) + 0.25, t - gap, duck_to)
    if t - gap > until + 0.05:
        warnings.append(f"chain at bar {bar}: runs {t - gap - until:.2f} s past its end, drop a phrase")


# ---------------------------------------------------------------- plan

def build(plan_path):
    plan_path = Path(plan_path).resolve()
    root = plan_path.parent
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    bpm = float(plan.get("bpm", 126))
    grid_bar = 240 / bpm

    def path_of(pattern):
        hits = sorted(root.glob(pattern)) if any(ch in pattern for ch in "*?[") else [p for p in [root / pattern] if p.exists()]
        if len(hits) != 1:
            sys.exit(f"'{pattern}': expected exactly one file, found {len(hits)}")
        return str(hits[0].resolve())

    tracks = {}
    for tr in plan["tracks"]:
        tr = dict(tr)
        tr["path"] = path_of(tr["file"])
        tr["bar0"] = float(tr.get("bar0", (tr.get("drops") or [0])[0]))
        tr["bpm"] = float(tr["bpm"])
        if tr.get("vocals"):
            tr["vocals_path"] = path_of(tr["vocals"])
        tracks[tr["id"]] = tr

    segments = {}

    def when(spec):
        if isinstance(spec, (int, float)):
            return float(spec)
        if "segment" in spec:
            s = segments[spec["segment"]]
            return s.t(spec.get("bar", 0)) + spec.get("beat", 0) * s.played_bar / 4
        return spec["bar"] * grid_bar + spec.get("beat", 0) * grid_bar / 4

    def clip_options(seg, o):
        opts = {}
        if "gain" in o:
            opts["gain"] = o["gain"]
        for key in ("fade_in", "fade_out"):
            if f"{key}_bars" in o:
                opts[key] = round(o[f"{key}_bars"] * seg.played_bar, 3)
            elif key in o:
                opts[key] = o[key]
        if o.get("highpass"):
            opts.update(filter="highpass", freq=o["highpass"])
        if o.get("lowpass"):
            opts.update(filter="lowpass", freq=o["lowpass"])
        if o.get("echo_out"):
            opts.update(ECHO_OUT)
            opts.setdefault("fade_out", 0.05)
        return opts

    for s in plan["segments"]:
        track = tracks[s["track"]]
        deck = s.get("deck", "a")
        loop = s.get("loop_in")
        at = when(s["at"])
        if loop:  # "loop" transition: `at` is the moment we leave the loop and the track plays on normally
            host = segments[loop["host"]]
            host_bars, length = int(loop.get("host_bars", 8)), int(loop.get("length", 2))
            seg = Segment(track, deck, loop["bar"] + length, at)
            gap = abs(240 / host.played_bar - track["bpm"]) / track["bpm"]
            if gap > MAX_TEMPO_GAP:
                warnings.append(f"{s['id']}: tempo gap {gap:.0%} with {loop['host']} is above 6%, prefer a 15 s fade out then a clean start")
            out = root / "work" / "bridges" / f"{s['id']}_{loop['bar']:g}_{length}x{host_bars // length}_{240 / host.played_bar:.2f}.wav"
            if not out.exists():
                make_loop_bridge(track["path"], seg.bar, seg.bar0, loop["bar"], length, host_bars, host.played_bar, out)
            add_clip(out.resolve(), f"{track.get('title', track['id'])} (loop)", "music", deck, at - host_bars * host.played_bar, 0,
                     host_bars * host.played_bar, fade_in=0.5, track=track["id"])
        else:
            seg = Segment(track, deck, s.get("anchor_bar", 0), at, s.get("play_bpm"))
        if track.get("sung") and abs(seg.speed - 1) > 0.02:
            warnings.append(f"{s['id']}: sung track played {seg.speed - 1:+.1%} off its tempo, keep it at its own tempo")
        segments[s["id"]] = seg
        for o in s.get("clips", []):
            src = path_of(o["file"]) if o.get("file") else None  # e.g. the instrumental stem for an interlude
            seg.clip(o["from"], o.get("to"), src=src, **clip_options(seg, o))

    for p in plan.get("phrases", []):
        kind = p["type"]
        seg = segments.get(p.get("segment"))
        if kind == "over":
            over(path_of(p["file"]), seg, p["bar"], p.get("beat", 0), p.get("duck", 0.45), p.get("louder", 1.4))
        elif kind == "before_drop":
            before_drop(path_of(p["file"]), seg, p["bar"], p.get("word"), p.get("word2"), p.get("breath_beats", 2),
                        p.get("breath"), p.get("cut_gap", 0.05))
        elif kind == "break":
            spoken_break(path_of(p["file"]), seg, p["bar"], p.get("fade", 2.0), p.get("breath"), p.get("dull_hz", 400),
                         p.get("floor", 0.15), p.get("louder", 1.0), p.get("echo", False))
        elif kind == "recall":
            recall(path_of(p["file"]), p["word"], when(p["at"]))
        elif kind == "chop":
            chop(seg, p["bar"], [[b, bt, path_of(f), v] for b, bt, f, v in p["hits"]])
        elif kind == "chain":
            chain(seg, p["bar"], when(p["until"]), [path_of(f) for f in p["files"]], p.get("max_gap", 0.7),
                  p.get("duck", 1.0))
        else:
            sys.exit(f"unknown phrase type '{kind}'")

    decks = sorted({c["deck"] for c in clips if c["kind"] == "music"}) + ["v", "fx"]
    return {"name": plan.get("name", plan_path.stem), "bpm": bpm, "decks": decks, "clips": clips}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plan")
    ap.add_argument("--out")
    a = ap.parse_args()
    project = build(a.plan)
    out = Path(a.out) if a.out else Path(a.plan).with_suffix(".project.json")
    out.write_text(json.dumps(project, ensure_ascii=False, indent=1), encoding="utf-8")
    end = max(end_of(c) for c in clips)
    bar = 240 / project["bpm"]
    print(f"{out}  ({len(clips)} clips, {int(end) // 60}:{int(end) % 60:02d})")
    for c in sorted(clips, key=lambda c: c["start"]):
        print(f"  {int(c['start']) // 60}:{c['start'] % 60:05.2f}  bar {c['start'] / bar:6.2f}  {c['deck']:2}  x{c['speed']:.3f}"
              f"  gain {c['gain']:.2f}  {c['length'] / c['speed']:6.1f}s  {c['name'][:50]}")
    for w in warnings:
        print("WARNING:", w)


if __name__ == "__main__":
    main()

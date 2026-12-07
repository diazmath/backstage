# Mix plan format (`plan.json`)

One JSON file describes a mix. `build_mix.py` turns it into a project of timed clips; `render.py` plays it.
Paths are relative to the plan file. Phrase files may be glob patterns (`"phrases/07__*.wav"`, exactly one match).
A full working example: `assets/example-plan.json`.

```json
{
 "name": "Birthday mix",
 "bpm": 126,
 "tracks": [...],
 "segments": [...],
 "phrases": [...]
}
```

`bpm` is the project grid, used for `{"bar": n}` times and for echo delays. Pick the tempo of most tracks.

## Bars

**Bar 0 of a track is the first kick of its reference drop** (`bar0`, default: first value of `drops`).
Negative bars are before it. One bar = 240 / bpm seconds in the file. Counting from the drop keeps every placement
musical: "bar -8" is always 8 bars before the drop, whatever the intro length.

## `tracks`

| Field | Meaning |
|---|---|
| `id` | short key used by segments |
| `title` | display name (optional) |
| `file` | 44.1 kHz WAV |
| `bpm` | tempo of the file (from `analyze_tracks.py`) |
| `drops` | drop times in seconds (first kick); the first one is bar 0 unless `bar0` is given |
| `bar0` | time of bar 0 if it is not the first drop (e.g. the drop you actually play) |
| `sung` | `true` if someone sings: warns when its tempo is pushed |
| `vocals` | vocals stem of the track (`separate.py`): lets `check_levels.py` flag phrases over the singer |

## `segments`

A segment places a track on the timeline: bar `anchor_bar` of the track falls at time `at`. Use several segments of
the same track to jump (e.g. from the first drop straight to the final build-up).

| Field | Meaning |
|---|---|
| `id`, `track`, `deck` | deck `a` / `b` alternate between consecutive tracks (`v` and `fx` are reserved for voices) |
| `anchor_bar` | default 0 |
| `at` | seconds, `{"bar": n, "beat": k}` on the project grid, or `{"segment": "id", "bar": n, "beat": k}` |
| `play_bpm` | play faster/slower, turntable style (pitch moves too). Instrumental tracks only, a few % at most |
| `loop_in` | loop transition, see below |
| `clips` | the bars actually played: list of clip objects |

Clip object: `from`, `to` (bars; `to: null` = to the end of the file), and optional `gain`, `fade_in` / `fade_out`
(seconds) or `fade_in_bars` / `fade_out_bars`, `highpass` / `lowpass` (Hz), `echo_out: true` (the last bar leaves in
an echo), `file` (play another file on the same grid, e.g. the instrumental stem for an interlude).

### Loop transition

```json
{"id": "beta", "track": "beta", "deck": "b", "at": {"segment": "alpha", "bar": 40},
 "loop_in": {"bar": -8, "length": 2, "host": "alpha", "host_bars": 8},
 "clips": [{"from": -6, "to": null}]}
```

Bars `bar` .. `bar + length` of the incoming track loop under the last `host_bars` bars of the `host` segment,
stretched to its tempo without changing pitch (rubberband if installed, else librosa), bass coming back halfway,
volume rising continuously. At `at` the loop ends and the track continues from bar `bar + length`: the first clip
starts there. Make the host fade out over the same bars: `{"from": 32, "to": 40, "fade_out_bars": 8, "highpass": 200}`.

## `phrases`

| `type` | Fields | What it does |
|---|---|---|
| `over` | `file`, `segment`, `bar`, `beat` (0), `duck` (0.45; 1 = no ducking), `louder` (1.4) | phrase on the music, music ducked under it |
| `before_drop` | `file`, `segment`, `bar` (the drop), `word`, `word2`, `breath_beats` (2) or `breath` (seconds), `cut_gap` (0.05) | double call: cut + echo, phrase, ~1 s breath, drop; recalls 2 and 4 bars after |
| `recall` | `file`, `word`, `at` | replay a phrase from its key word at any time |
| `chop` | `segment`, `bar`, `hits`: `[[bar_offset, beat, file, volume], ...]` | chopped word on the beat |
| `chain` | `segment`, `bar`, `until` (a time), `files`, `max_gap` (0.7), `duck` (1) | phrases back to back, for interludes |
| `break` | `file`, `segment`, `bar` (when the music comes back), `fade` (2.0), `breath` (2 beats), `floor` (0.15), `dull_hz` (400), `louder` (1), `echo` (false) | phrase said alone: the music fades and gets muffled, dies out under the phrase, silence, then the music comes back |

`word` / `word2` are seconds **inside the cut phrase file** where the key word starts: printed as `word=` by
`extract_phrases.py`, or read from `transcribe.py --check --words`. If the recall starts with a bit of the previous
word, add a few hundredths.

`before_drop` timing: the end of the last word lands `breath` seconds (or `breath_beats` beats) before the drop, and the
music is cut on the whole beat that leaves at least `cut_gap` seconds of silence before the phrase. Keep the defaults
(2 beats, 0.05 s); a tighter breath is only for a drop where the person asked for it.

Intro phrases: place them with `over` on the quiet bars of the first track's intro (odd bars are often empty when
even bars carry a chord); use `"duck": 1, "louder": 1` if the intro is already quiet.

Spoken intro ending (`break`): the intro plays on, then over `fade` seconds the music drops to `floor` and crossfades to
a muffled copy (lowpass `dull_hz`), keeps fading under the phrase, and is silent when the last word ends. After
`breath` seconds of silence, bar `bar` of `segment` (on its grid) is the moment the music comes back: start the next
segment's first clip there. Music clips that would play during the silence are removed. Typical use: an instrumental
intro under the speaker, a final question said alone, then the original track restarts on a bar line.

```json
{"type": "break", "file": "phrases/09__*.wav", "segment": "intro", "bar": -8, "fade": 2.0, "breath": 0.35}
```

## Project file

`build_mix.py` writes `<plan>.project.json`: `{name, bpm, decks, clips}`. Each clip has `src`, `deck`, `start`,
`offset`, `length`, `speed`, `gain`, `fade_in`, `fade_out`, `fx` (filter, echo), optional automation (`env`:
`[[project_time, gain], ...]`, linear; `dull`: `{freq, from, to}`, crossfade to a lowpassed copy) and, for voices,
`role` (`phrase`, `before_drop`, `recall`, `chop`, `chain`, `break`) and `drop_at` (the drop, or the return of the
music after a `break`). It is regenerated from the plan each time:
edit the plan, not the project.

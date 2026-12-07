---
name: mixtape
description: DJ mix with spoken voice samples. From a few tracks and a video or recording of someone speaking (an interview, a speech, a vlog, a voice memo, or the user's own voice), builds a continuous DJ mix where that person's best phrases land on the music, all on this computer. Finds tempo and drops, transcribes with word timestamps (Whisper), isolates the voice, cuts clean phrases, places them with proven rules (phrase over ducked music, "double call" before a drop with an echo cut and a one-second breath, key word recalled after the drop, chopped word, 8-bar loop transitions, never over sung parts), renders a WAV and M4A, and checks the result by measurement. Use it whenever someone wants a mix with a friend's voice, quotes or catchphrases on a DJ set, a birthday, wedding, farewell or retirement mix with someone's words, voice drops or shout-outs before a drop, a tribute or hype mix from an interview, or to put a speech on house music, even if they don't say "DJ".
license: MIT
compatibility: Needs a local agent with a shell (Claude Code, Codex, Cursor, Gemini CLI). Uses ffmpeg, uv and Python 3.11 (installed by uv). Optional rubberband for best loop quality. macOS, Windows, Linux.
metadata:
  version: "1.0.0"
  category: music
  tagline: A DJ mix where a friend's best phrases drop right before the beat.
  demo: media/mixtape/demo.gif
  prompt: Make a birthday mix with my friend's best lines from this video on the drops
---

# DJ Voice Mix

The person gets one audio file (WAV + M4A): their tracks mixed like a DJ set, with phrases from someone's recording
placed on the music. A phrase plays over the ducked music. Before each drop the music cuts, the phrase is said, a
one-second breath, then the drop, and the key word echoes again on top of it.

**You cannot listen.** Every check is a measurement or a re-transcription. Say so each time you deliver a mix, and
list the 3 to 5 moments (with their minute) the person should listen to first.

`<skill>` = this skill's folder. Every script declares its dependencies (PEP 723): run them with
`uv run --python 3.11 <skill>/scripts/<name>.py`, written `RUN <name>.py` below (define it as a shell function if
you like; do not store the command in a variable, zsh fails on that).

## Rules for this skill

- Everything stays on this computer. Ask before installing anything and before downloading from a link.
- The person needs the rights to use the tracks and **the consent of the person whose voice is used**. Say it once,
  briefly, at the start, then go on.
- Act, then show: build a first version, deliver it, and adjust from feedback. Short feedback ("weird", "too fast")
  usually hides a musical cause: look for it (a word eaten by a drop, a phrase over the singer, a tempo pushed).
- Placement rules are in `references/rules.md`. Read them before writing a plan. They are the value of this skill.

## 1. Prerequisites and inputs

```bash
uv --version && ffmpeg -version | head -1
```

| | uv | ffmpeg | rubberband (optional) |
|---|---|---|---|
| macOS | `brew install uv` | `brew install ffmpeg` | `brew install rubberband` |
| Windows | `winget install astral-sh.uv` | `winget install ffmpeg` | not needed (librosa fallback) |
| Linux | `curl -LsSf https://astral.sh/uv/install.sh \| sh` | `sudo apt install ffmpeg` | `sudo apt install rubberband-cli` |

Make a work folder for the mix (`<mix>/`) with `tracks/`, `voice/`, `phrases/`. Convert every input to 44.1 kHz
stereo WAV (videos too, ffmpeg takes the audio):

```bash
ffmpeg -i "INPUT" -vn -ar 44100 -ac 2 "<mix>/tracks/<short_name>.wav"
ffmpeg -i "VIDEO_OR_MEMO" -vn -ar 44100 -ac 2 "<mix>/voice/speaker.wav"
```

A link instead of a file: ask first, then `uvx yt-dlp -x --audio-format wav -o "<mix>/voice/speaker.%(ext)s" URL`
(if YouTube refuses, add `--js-runtimes node` when Node is installed).

Ask only what you cannot guess: the order of the tracks if it matters, the occasion (it drives which phrases to
pick), the language of the speaker. Default length: about 2 minutes per track.

## 2. Analyse the tracks

```bash
RUN analyze_tracks.py <mix>/tracks/*.wav --out <mix>/analysis.json
```

Gives tempo, drops (first kick after a break, in seconds) and an 8-bar energy view. Check the drops against the
energy view; pick the reference drop of each track (it becomes bar 0). For tracks with a singer, also run
`python3 <skill>/scripts/separate.py <track>.wav <mix>/stems/`: the vocals stem shows where they sing (set it as
`vocals` in the plan) and the instrumental can carry interludes.

## 3. Transcribe the speaker

```bash
RUN transcribe.py <mix>/voice/speaker.wav --out <mix>/transcript.json --lang en
```

Word timestamps: `segments[i].words[j] = {word, start, end}`. If the recording has music or noise behind the voice,
separate it first (`separate.py`) and transcribe the vocals stem; cut phrases from the original either way.

## 4. Choose the phrases

Read the transcript and pick, for a mix of N tracks: about 2 short phrases per drop for the double calls (short, with
one word that hits, to recall), 3-4 phrases per track to place over the music, plus a few for the intro. One idea per
track, in an order that tells a small story. Only the speaker's own words (skip interview questions). Write
`<mix>/list.json`:

```json
[[1, 12.40, 14.95, "we_did_it", 14.10], [2, 31.02, 33.30, "best_night_ever", null]]
```

`[number, start, end, short_name, key_word_start_or_null]`, times in the source. End = end of the last word + 0.1 to
0.3 s.

## 5. Cut and verify the phrases

```bash
RUN extract_phrases.py <mix>/voice/speaker.wav <mix>/list.json <mix>/phrases
RUN transcribe.py --check <mix>/phrases/*.wav --lang en --words
```

The first isolates the voice (BS-Roformer, model ~600 MB on first run; `--no-isolate` for a clean home recording)
and prints `word=` for each recall. The second re-transcribes every file: a missing or different last word means the
cut is too tight. Widen the window in `list.json` and cut again.

## 6. Write the plan

Copy `assets/example-plan.json` to `<mix>/plan.json` and adapt it. Format: `references/plan-format.md`. In short:
tracks (file, bpm, drops), segments (which bars of which track play when, deck a/b alternating, loop transitions),
phrases (`over`, `before_drop`, `recall`, `chop`, `chain`, `break`). Bars count from each track's drop.

Defaults that follow the rules:

- every drop you keep gets a `before_drop` with a `word` recall (and `word2` on one or two strong ones);
- `over` phrases on quiet or instrumental bars, 8 to 16 bars after a drop or in a break, never over a singer;
- at least half of the transitions use `loop_in` (8 host bars) with the outgoing track fading over the same 8 bars;
- tempo gap above 6 %: no layering, fade out over 8 bars, then a clean start;
- sung tracks keep their own tempo (no `play_bpm`); the next track aligns on them;
- a `chop` of the signature phrase on the first drop or the finale, once or twice per mix;
- a spoken intro can end on a `break`: the music fades out muffled, one phrase said alone, a short silence, then
  the first track restarts on a bar.

## 7. Build, render, measure

```bash
RUN build_mix.py <mix>/plan.json
RUN render.py <mix>/plan.project.json --m4a
RUN check_levels.py <mix>/plan.project.json
```

`build_mix.py` prints every clip and warnings (tempo gap, sung track pushed, quiet source, chain too long).
`check_levels.py` prints, for each phrase, the music level under it and flags; then a drop table.

Targets for the music under a phrase (measured at the scale of the delivered file): ~0.01-0.02 before a drop,
~0.03-0.06 under an `over` phrase, ~0.10-0.20 under a recall at full volume (lower values are fine). Fix or report: `LOUD MUSIC` (> 0.08), `GAIN` (> 4, weak source with
hiss), `OVERLAP`, `SHORT BREATH` (< 0.7 s before a drop or before the music comes back), `SUNG` (phrase over the singer). Then rebuild and re-check.

## 8. Deliver

Give the M4A (plays on phones) and the WAV paths, with:

- the drop table from `check_levels.py` (drop, minute, phrase, recalled word);
- the 3-5 moments to listen to first, with their minute (first double call, each loop transition, any flag you could
  not fix);
- what was not verified: who is speaking, whether the voice blends with the song, whether a recall sounds good.

When the person likes a version, copy its WAV, M4A and `plan.json` to `<mix>/final/` and work on a new plan name
afterwards; never overwrite a kept version.

## Open the studio

When the person would rather see and change the mix by hand (or asks for "the studio", "the deck", a web page),
start the local studio on a mixes folder:

```bash
uv run <skill>/scripts/studio.py <mixes folder>        # e.g. ./mixes ; created if missing; opens the browser
```

It runs until stopped (Ctrl+C); start it in the background and give the URL it prints. There, the person adds songs
(links or files: tempo, drops and sung parts are found for them), adds a person from a video or a voice memo (every
word written out, the voices told apart, clean phrases cut and checked), builds a mix, then moves phrases, songs and
transitions on the deck, pins comments, checks the levels and renders a WAV + m4a. Everything runs on this computer.
The folder layout and the optional `studio.json` that maps it are in `references/studio.md`. Read a project or its
comments from `<mixes folder>/projects/` and `comments/` when the person asks you to act on what they did there.

## Single song with a singer

To put the voice inside one sung song (no mix), keep the song whole and in order, use its dead times, and insert
8-bar instrumental interludes after a sung "paragraph" where the voice talks almost non-stop (`chain`). Details:
`references/rules.md`, rules 18-24.

## Files

- `scripts/analyze_tracks.py`: tempo, drops, key, 8-bar energy (librosa).
- `scripts/separate.py`: vocals / instrumental split (audio-separator, BS-Roformer).
- `scripts/transcribe.py`: Whisper with word timestamps (mlx-whisper on Apple Silicon, faster-whisper elsewhere), and
  `--check` to verify cut phrases.
- `scripts/extract_phrases.py`: clean phrase files from a list of times.
- `scripts/build_mix.py`: plan → project (placement rules as code).
- `scripts/render.py`: project → WAV / M4A.
- `scripts/check_levels.py`: measurements in place of listening, drop table.
- `scripts/studio.py`: the local DJ Mix Studio (standard-library server; front in `assets/studio/`), with
  `studio_render.py` (renders a studio project), `studio_tools.py` (sung parts, loop bridges) and `speakers.py`
  (who speaks when).
- `assets/example-plan.json`: a complete plan to copy.
- `references/rules.md`: the placement rules and why. `references/plan-format.md`: the plan format.
  `references/studio.md`: the studio's data folder and `studio.json`.

Two ways to edit a mix: through `plan.json` (rebuilt and re-measured by the scripts above), or by hand in the studio.

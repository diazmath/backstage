---
name: dubbing
description: Home dubbing studio. From a video (a file or a YouTube link…), it separates the voices from the background sound (Demucs), transcribes the dialogue (Whisper), recognises the characters by their voice, then opens a local dubbing site with a scrolling rhythm band (bande rythmo), countdown beeps, line-by-line microphone recording for each character, and export of the dubbed video as MP4. Everything runs on this computer, on macOS, Windows and Linux. Use this skill whenever someone wants to dub a video, a movie or a scene, redo the voices of a clip, make a fandub or a parody dub, dub a film with friends, use a rhythm band, remove the voices from a video to talk over it, do dialogue karaoke, or record a voice-over on an existing scene, even if they don't say "dubbing".
license: MIT
compatibility: Needs a local agent with a shell (Claude Code, Codex, Cursor, Gemini CLI), a microphone and a recent browser. Uses uv, ffmpeg and Python 3.10-3.12 (Demucs, Whisper, SpeechBrain installed by uv on first run). macOS, Windows, Linux.
metadata:
  version: "1.3.0"
  category: party
  tagline: Dub any movie scene with friends, with a scrolling rhythm band and an MP4 export.
  demo: media/dubbing/demo.gif
  prompt: Let's dub the diner scene from this movie with my friends tonight
---

# Home dubbing studio

Three scripts do all the work, on macOS, Windows and Linux:

- `scripts/prepare.py`: video → dubbing project. It separates voices and background (Demucs htdemucs_ft), transcribes (Whisper: mlx-whisper on Apple Silicon Macs, faster-whisper elsewhere), snaps every word to the voice by forced alignment (wav2vec2 MMS, ~20 ms accuracy), then groups the lines by voice (SpeechBrain ECAPA voice prints). Everything is local, with no account or API key.
- `scripts/review.py`: gathers the evidence on who says what (voices, frames, a second listen), then applies the corrected split (step 3).
- `scripts/studio.py`: starts the dubbing site on `http://localhost:8765` (standard Python server). It receives the microphone takes and does the MP4 export.

All three declare their dependencies in their header (PEP 723), so `uv run` installs what they need by itself. Nothing has to be installed by hand besides `uv` and `ffmpeg`.

`<skill>` below means this skill's folder.

## Rules

- Keep everything on this computer. The only downloads are the video itself (when given a link), the Python packages and the models on first run.
- Ask before installing anything (uv, ffmpeg, node) and say how big the first-run download is (see step 2).
- The person is responsible for having the rights to the videos they dub; dubbing a scene for a private party is the intended use.

## 1. Check the requirements

```bash
uv --version && ffmpeg -version | head -1
```

If something is missing, give the command for the person's system and run it only once they agree:

| | uv | ffmpeg |
|---|---|---|
| macOS | `brew install uv` | `brew install ffmpeg` |
| Windows | `winget install astral-sh.uv` | `winget install ffmpeg` |
| Linux | `curl -LsSf https://astral.sh/uv/install.sh \| sh` | `sudo apt install ffmpeg` |

A YouTube link also needs `node` or `deno` (yt-dlp uses one to decode YouTube). They are often already installed.

## 2. Prepare the project

```bash
uv run --python 3.11 <skill>/scripts/prepare.py "<video or link>" --output "<folder>/<short-name>" [--language en]
```

Useful options:
- `--start 12:30 --end 15:00`: keep only one scene. **For a full movie, always cut a scene**: the browser loads the audio tracks in memory, and beyond about ten minutes the site gets heavy. A 1 to 5 minute scene is also the right size to dub with friends. Prefer one continuous scene to a trailer: a trailer cuts between many voices, very short lines and songs, which is where detection fails most.
- `--characters N`: forces the number of voices when you know it. It sometimes helps, but it can also merge two people into one character: compare the result with the evidence of step 3.
- `--threshold 0.62`: without `--characters`, a lower value separates more voices and a higher one merges more.
- `--model large`: more accurate but slower transcription (the default is `turbo`).
- `--separation htdemucs`: 4× faster separation that leaves more residual voice in the background. The default `htdemucs_ft` is the best choice, except for a long video on a machine without a GPU.
- `--steps characters`: only re-runs voice detection (the transcription is cached in `transcription.json`). `--steps whisper,characters` also redoes the transcription.

Without `--output`, the project goes to `./dubbing/<video-name>`; `--root <folder>` changes that parent folder.

Re-running on an existing project loses nothing: every take already recorded is attached to the new line that covers its moment, names given to characters follow their lines, and the site's settings are kept.

Transcription only runs where the voice track is not silent; otherwise Whisper skips lines after a musical intro. Phrases Whisper invents over music (subtitle credits, "Thank you.", words with very low confidence) are dropped automatically. Song lyrics stay: delete them in the site with one click on 🗑.

Whisper skips sounds that are not words ("hmm", "ah", laughs, screams, sighs, breaths). A second pass finds them: it takes passages where the voice track is loud with no word at all (0.1 to 6 s), keeps those that the Silero speech detector or an AudioSet sound tagger (AST model, local) recognise as a voice, drops those the tagger hears as music, then asks Whisper again with a prompt full of interjections. When Whisper finds nothing, the tagger names the sound ("(laughs)", "(screams)", "(sighs)", "(breathes)"…; in French "(rire)"…), and as a last resort it shows "(…)", so the dubber knows there is a sound to make. These sounds are cached in `onomatopees.json`, which is redone with `--steps whisper`.

To redo **only the sounds** of a project already started (without touching the takes):
```bash
uv run --python 3.11 <skill>/scripts/prepare.py --sounds-only "<project>"
```
It first backs up `projet.json.bak-<date>`, only replaces automatic sounds that have no take and were never edited, adds the new ones (each to the character whose voice is the most similar) and keeps everything else. If the studio is open on this project, reload its tabs afterwards (a tab loaded before can no longer overwrite the new lines: the server keeps them and the tab reloads). In the studio, **+ Add a sound here** (in the "Lines" header) adds a missed sound by hand at the playhead; start and end are adjusted on the line.

The first time, the tool downloads the models (Demucs ~300 MB, Whisper ~1.5 GB, MMS aligner ~1.2 GB, ECAPA ~80 MB, Silero VAD ~2 MB, AST sound tagger ~350 MB, about 3.5 GB in total) into the standard caches. Later runs don't need the internet. On an Apple Silicon Mac, a 2 min 30 trailer takes about 2 minutes.

Why forced alignment: Whisper's word timestamps can be off by 0.5 s or more. The rhythm band is only usable if the text crosses the bar exactly when the voice speaks.

The resulting project folder (file names are internal and stay as they are):
```
projet.json          characters (+ dubber, chosen picture), lines (timed words), takes, settings
transcription.json   Whisper cache
onomatopees.json     cache of the non-word sounds
media/video.mp4      silent H.264 video, full quality (used for the export)
media/apercu.webm    VP8 720p copy played by the site (instant seeking, see troubleshooting)
media/fond.wav       music + sound effects (no voices)
media/voix.wav       voices only
media/original.wav   original sound
media/vignettes/     character pictures for the role cards
prises/*.wav         microphone takes
exports/             dubbed MP4, WAV, optional .people.mp4 and .together.mp4, album metadata
review/              evidence and plan of step 3 (can be deleted afterwards)
```

## 3. Review who says what (every video)

The automatic split is a first draft. Voice prints are unreliable under about 1 second, so a character can hold several people, a song or breaths can become a character, and Whisper can miss a sentence or place it seconds away. Always do this review before opening the studio.

**a. Gather the evidence**

```bash
uv run --python 3.11 <skill>/scripts/review.py evidence "<project>" [--model large]
```

It changes nothing in the project's lines and writes `<project>/review/`:
- `evidence.txt` (also printed): one row per phrase with its time, current character, voice similarity to each character (`*` closest, `~` too short to trust) and text. `<!>` marks suspicious passages: a long sound, a stretched word, text too fast to be spoken there, voice with no line. Those are transcribed again in short windows, shown as "heard" under the current text ("now").
- `sheet-01.jpg`…: four frames, in time order, during each phrase, with the same `#` numbers. Look at every sheet.
- `plan-draft.json`: the current split, ready to correct.

`--model large` hears more than the default `turbo` (one more download, ~3 GB, the first time).

**b. Decide who speaks**, phrase by phrase, by crossing three clues:
1. **Picture**: whose mouth moves from one frame to the next. The person on screen may be listening: off-screen lines, voice-over and phone calls are judged on voice and dialogue.
2. **Dialogue**: who answers whom, who is being addressed.
3. **Voice**: similarity to phrases whose speaker is certain. The first table compares with the detected characters, which may be mixed up. Once a few phrases of 1 s or more are certain, run it again with them as anchors (any moment inside the phrase): `--anchor "Anna=12.3,45.6" --anchor "Man on the train=20.1"`. Compare the columns of one row; no absolute value proves anything.

Name people from what the dialogue, the credits or the title establish; otherwise use a neutral description ("Man on the train"). Never identify a real person from their face.

**c. Write the plan**: copy `plan-draft.json` to `plan.json` next to it (the draft is overwritten by each evidence run) and correct it.

```json
{"characters": [{"id": "p1", "name": "Anna"},
                {"id": "p2", "name": "Man on the train"},
                {"id": "song", "name": "Song (do not dub)", "dub": false}],
 "lines": [{"start": 6.53, "end": 9.65, "speaker": "p1", "text": "The corrected sentence."},
           {"start": 12.0, "end": 14.5, "speaker": "p2", "text": "A sentence that was missed.", "align": true},
           {"start": 15.1, "end": 15.6, "speaker": "p1", "sounds": "only"}],
 "drop": [[20.1, 21.0]]}
```

- A line takes the existing words between `start` and `end`. Join the phrases of one sentence (same speaker, 8 s at most); never put two people in one line.
- `text` corrects misheard words; unchanged words keep their exact time. Leave it out to keep the text.
- `"align": true`: for a missed or displaced sentence. The text is timed on the voice inside the window and replaces the words found there. Keep the window tight around the voice, write numbers as words, and `drop` the displaced words left elsewhere.
- Sounds (breaths, laughs, "(…)") disappear unless a line asks for them: `"sounds": "only"` for a sound line, `true` to keep them inside a sentence. Keep those worth acting, not stray breaths.
- `"new_sound": "(laughs)"`: a sound the automatic pass missed; it fills the window from `start` to `end`.
- Song lyrics go to their own character with `"dub": false`.
- **Every voice must have a line.** `apply` (also with `--dry-run`) lists each `uncovered voice` still without one. Re-listen to it, look at the frames, then add the missing words (`"align": true`) or a `new_sound` ("(…)" when someone speaks but the words cannot be made out). Use `"silence": [[30.0, 30.4]]` only for a passage where nobody makes a sound (music or noise left in the voice track). Repeat until it prints "every voice has a line".
- Existing ids keep their colour and dubber. Words left out must be listed in `drop`, otherwise the plan is refused.
- **Never invent a line.** The second transcription is evidence, not truth: it loops and makes words up. Use a sentence only if two windows agree or the scene confirms it; otherwise keep what is there and note the time.

**d. Apply it**

```bash
uv run --python 3.11 <skill>/scripts/review.py apply "<project>" "<project>/review/plan.json" --dry-run
uv run --python 3.11 <skill>/scripts/review.py apply "<project>" "<project>/review/plan.json"
```

It backs up `projet.json` first and keeps dubbers, settings and recorded takes (each goes to the line that covers its moment; the plan is refused if a take would have no line). Read the "removed" and "check" lines it prints. A studio tab already open reloads the new lines. If `prepare.py --steps characters` is run afterwards, the automatic split comes back: apply the plan again.

**e. Tell the person what is doubtful**: list the passages you could not settle, with their times, so they can check them by ear. Apply any accepted corrections with the review script and reload the project before recording. If the evidence shows that the whole split is wrong, `prepare.py … --steps characters --characters N` or another `--threshold` can give a better draft; don't chase a perfect detection with repeated re-runs. If a song appears on a role card, remind the group to skip those lines.

## 4. Start the studio

```bash
uv run <skill>/scripts/studio.py "<projects folder>"     # e.g. ./dubbing: reopens the last video
uv run <skill>/scripts/studio.py "<project>"             # or one specific video
```

Prefer the folder that holds the projects. The site opens on the **Library**. A first visit to an empty studio offers a short welcome and the option to prepare a video or skip setup. The library features the latest session, with search, filters, sorting, **Album**, **Settings** and **New video**. Use the **Backstage** logo to return to the library. Search videos and recordings by title, speaker or dialogue with ⌘K or Ctrl K.

- **Settings** slides in from the right on both **Library** and **Album**. You can switch tabs without losing the open panel, your draft or your scroll position. Press Escape to close the panel on the current tab. All settings in one place, kept for every video (`~/.dubbing/reglages.json`): **Team** (dubbers' first names) · **Microphone and timing** (microphone + level test, countdown, beeps and their volume, auto-replay, auto-advance, "only my lines", latency correction) · **Rhythm band** (speed, text size, lettering: Inter by default, or the handwritten Patrick Hand, Kalam and Shantell Sans, bundled with the site) · **Sound mix** (background and take volumes, original voices on opening) · **Export defaults**. A rhythm band preview follows every slider live. The studio controls (volumes, text size, V, Auto-advance) write the same settings.
- **New video** prepares a video from the site (link or file, with optional start, end and character count under **Customize scene**): the preparation dialog shows the current step and percentage. Expand **Details** for all seven steps and the log. It opens the scene when done if the dialog stayed open. Several can be queued: they run one after the other, each has its card in the library, and the small panel at the bottom right (collapsible into a pill) lists them with their progress; **Cancel** stops one. `uv` just needs to be in the server's PATH.
- Open a scene in `/#/library` to see the default **Portrait cards** layout. **Express** remains optional at `/?flow=express#/library`. Both flows share projects and recordings.
- **First launch** shows a welcome, the video form and progress. When the video is ready the group continues to **Who’s playing?** Skip setup goes straight to the library.

Run it in the background: it is a server that runs until Ctrl+C. It opens the browser, takes the first free port from 8765, then prints the URL. Add `--no-browser` if you don't want it to open a window.

The interface is in English. The library and setup use rounded controls on pale blue and white surfaces. Playback uses a dark stage with cyan accents. Explain the main actions briefly.
1. Open a scene or press **Dub again**. The clock marks clips longer than two minutes. **Who’s playing?** combines role cards, microphone and camera on one page. Manage the full roster in **Settings → Team**.
2. Click a card to open its dropdown. Pick a saved name or use **Add name** and **Add & assign** to save a new player and assign the role in place. The first name field opens automatically for an empty roster. Each card shows the character’s share of dialogue time. **Shuffle** in the heading above the cards prioritises separating consecutive roles, then balancing time. One character stays with the same person.
3. Check the microphone. The optional camera starts on and remembers an opt-out. Make sure everyone agrees before filming. If the microphone is blocked, follow the browser instructions and press **Allow microphone** beside the input. The cards keep their assignments and **Practice first** stays available.
4. **Practice first** opens **Listen**. Use **Skip** to jump to **Rehearse**, then **Next** to reach **Ready**. Follow the speaker and character on the rhythm band and use A− or A+ for size. After granting device access, press **Record** here or directly on **Who’s playing?** to start a continuous take with the film muted. Granting access alone never starts a take.
5. Finishing the take automatically saves it and opens a preview over the library. **Together** shows the group in the upper right. Use **Album** to review past sessions, correct speaker names or download each view. Without a camera, only the film is available.
6. Click **Choose another scene** to return to the video gallery. To correct credits, click a name in the album and edit its field. **Delete recording** removes the selected recording and its views from the album. **Undo** restores it while the page is open.

In the scene, Space plays or pauses Listen and Rehearse. V changes original voices during Rehearse. R starts recording in the final step. Esc exits. Switching to another step during a take asks whether to discard the current take.

**Rhythm band text size**: Use Settings or the A− and A+ controls under the video. The band grows with the text. The lettering fonts are bundled with the site (`assets/studio/fonts/`, OFL license), so it looks the same on Mac, Windows and Linux.

**Dubbing as a group**: everyone picks their character in turn on the same computer, and all takes add up in the same project. The browser microphone only works on `localhost` (or HTTPS), so the site is not meant to be opened from another device on the network.

## 5. Export without the site

```bash
uv run <skill>/scripts/studio.py "<project>" --export [--with-original-voices]
```

The command exports chosen takes. A session exports the new performance. Each take covers the line from 350 ms before it starts to one second after its last word, within the recording. Overlapping slices of one recording are mixed once. Automatic level matching reduces the voice by at most 3 dB before limiting. The result is in `<project>/exports/`. Give the person the path to the MP4.

## Verify the recording separately

Check the first, middle and last lines in the saved film, including the end of a soft word. Switch album views at the same instant to check the camera. Compare the chosen WAV take and the exported audio if a line seems short. A positive latency correction in Settings moves future takes earlier. Leave the existing files intact. For a repeatable synthetic check, run `uv run <skill>/tests/test_session.py`. It needs ffmpeg and ffprobe and writes only in a temporary directory.

## When something goes wrong

Read `references/troubleshooting.md`: silent microphone, voice out of sync, slow Demucs without a GPU, YouTube refusing the download, Windows, etc.

## Files

- `scripts/prepare.py` — video → project (separation, transcription, alignment, characters).
- `scripts/review.py` — evidence on who speaks, then applies the reviewed split.
- `scripts/studio.py` — local server for the dubbing site, takes and export.
- `assets/studio/` — the site (HTML, CSS, JS, icons, bundled OFL fonts).
- `references/troubleshooting.md` — common problems and fixes.

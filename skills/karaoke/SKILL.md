---
name: karaoke
description: Home Karaoke. Turns any song (a YouTube, SoundCloud or Vimeo link, or a video or audio file) into a karaoke video, all on this computer. It removes the voice (Demucs), writes out the lyrics with every word timed (Whisper), finds the beat and the song's parts, then opens a local site where you check the lyrics, keep or swap the generated backgrounds, optionally turn friends' photos into bouncing stickers, put several songs in order with smooth beat-matched transitions, and export one MP4 (1920×1080) in a colourful lyric-video style. Works on macOS, Windows and Linux. Use this skill whenever someone wants to make a karaoke, a karaoke video from a YouTube link, a sing-along or lyrics video for a party, an instrumental with the words on screen, a karaoke night with friends, or to remove the vocals from a song to sing over it, even if they don't say "karaoke".
license: MIT
compatibility: Needs a local agent with a shell (Claude Code, Codex, Cursor, Gemini CLI), uv and ffmpeg; uv installs Python 3.11, Demucs, Whisper (mlx-whisper or faster-whisper), librosa, skia and rembg on first run. Node.js or Deno for YouTube links. macOS, Windows, Linux.
metadata:
  version: "1.0.0"
  category: party
  tagline: Any song, any link, turned into a beat-synced karaoke video for tonight's party.
  demo: media/karaoke/demo.gif
  prompt: Make a karaoke video of this YouTube link for our party
---

# Home Karaoke

Four scripts do the work, on macOS, Windows and Linux:

- `scripts/prepare.py`: song → song folder. Optional start/end cut, Demucs `htdemucs_ft` (instrumental + vocals kept as a guide voice), Whisper with word timestamps (mlx-whisper on Apple Silicon, faster-whisper elsewhere) run only on the non-silent parts of the vocals, with Whisper's hallucinations dropped. Then tempo and beats (librosa), the song's parts (intro / verse / chorus / break / outro, choruses found because their lines come back), the words that drop a little object, and a generated background for each part.
- `scripts/studio.py`: the local site on `http://localhost:8766` (standard-library Python server). It runs the other scripts in the background and shows their progress.
- `scripts/render.py`: the karaoke MP4, rendered with skia in parallel processes, and the background thumbnails for the site.
- `scripts/sticker.py`: a friend's photo → cut-out sticker with a thick white edge (rembg, local).

Each script declares its dependencies in its header (PEP 723), so `uv run` installs what it needs. Nothing to install by hand except `uv` and `ffmpeg`. No account, no API key, nothing sent online (apart from downloading the song and, the first time, the models).

Modules shared by these scripts: `bg_generator.py` (background families and palettes), `bg_painter.py` (draws them), `mixing.py` (running order and audio transitions), `keywords.py` and `video_objects.py` (little objects dropped on sung words). Data files and some internal keys keep short French names (`soiree.json` = tonight's settings, `projet.json` = a song).

`<skill>` below means this skill's folder.

## 1. Check the prerequisites

```bash
uv --version && ffmpeg -version | head -1
```

| | uv | ffmpeg |
|---|---|---|
| macOS | `brew install uv` | `brew install ffmpeg` |
| Windows | `winget install astral-sh.uv` | `winget install ffmpeg` |
| Linux | `curl -LsSf https://astral.sh/uv/install.sh \| sh` | `sudo apt install ffmpeg` |

YouTube links also need `node` or `deno` (yt-dlp uses it to read YouTube). They are often already installed.

Ask the person before installing anything. Only download songs they have the right to use (their own files, royalty-free music, or content they are allowed to copy where they live).

## 2. Offer a look of their own

Before preparing the songs, invite the person in one short message, for example: "Do you want the colourful default look, or your own art direction? Give me a mood or party theme (90s neon, golden wedding, beach night), a few colours, your own photos or images, or a font feeling. One of these is enough, I'll propose the rest."

- Default look: no theme file, go on.
- Their own: from whatever they give, propose the rest (3 to 6 colours, the families that fit the mood, a display font), then write `<songs folder>/theme/theme.json` (see [The theme file](#the-theme-file)). Copy their images into `theme/images/`. For a font, use an OFL font: say you are going online first, then download a `.ttf` into `theme/fonts/` from Fontsource (`https://cdn.jsdelivr.net/fontsource/fonts/<font-id>@latest/latin-400-normal.ttf`) or Google Fonts.
- Once a song is prepared, show the look before the full export: `uv run <skill>/scripts/render.py "<songs folder>" --songs <song folder name> --images <2-3 times with lyrics> --out "<songs folder>/exports/preview"`, look at the 2-3 PNGs yourself, share them, adjust the theme until they like it.
- The look can change anytime: edit `theme.json`, then **Generate new ones** in Backgrounds (the site reads the theme again), or just re-render: backgrounds that are not pinned follow the new theme by themselves.

## 3. Start the studio (the usual way)

```bash
uv run <skill>/scripts/studio.py "<songs folder>"      # e.g. ./karaoke ; created if missing
```

Run it in the background: it serves until Ctrl+C, opens the browser, and takes the first free port from 8766 (`--port`, `--no-browser` to not open a window). Then tell the person how it goes, in a few lines:

1. **Your songs** (home): a card per song (click it to open the song) with its look, title, artist, length; **Play tonight** ticks it for tonight; **Remove** (the folder goes to `.corbeille/`, nothing is deleted). **+ Add a song** at the top. At the bottom, **Tonight's karaoke** lists the ticked songs in order with the total length, and **Make the karaoke video →** (straight to the Mix).
2. **Add a song**: a link or a file (drop it or **Choose a file**), optional **Start** / **End**, **Language** (Detect by default). **Prepare the song →** runs the 4 steps with a progress bar (Get the song → Remove the voice → Write out the lyrics → Time every word and find the beat). Several songs queue up; **Cancel** stops one; the same link or file twice is refused ("This song is already being prepared."). Wrong input is refused at once in plain words (a page with no media, a file that isn't audio or video, start after end…). A failed card says why in one sentence, with **Details** (the raw log) and **Dismiss**. The screen can be left: the song appears in the list when ready and is ticked for tonight, except a song where no voice was found ("No voice found: this looks instrumental"), which is not ticked.
3. **Check the lyrics**: a preview with the song's background and the words lighting up, play/pause, a timeline of the song's parts, the **Singer's voice (to help you)** level of this song (also its level in the video), the title and artist shown in the video. Click a word to fix it (type several words to split it, empty to delete it); words the computer was unsure about are underlined; **+ Add a line here** adds a line at the playhead; **Remove** on a line deletes it; instrumental parts show as "♪ Intro · 24 s".
4. **Backgrounds, made for you** (Backgrounds): one generated background per part, in a colourful lyric-video style; every chorus shares one; they change on the beat where a part starts. Nothing to choose. Click a part to **Pin this one** or **Swap it** (a grid of fresh ones, filter by family: Stripes, Checks, Dots, Rays & spirals, Night, Landscapes), **Generate new ones** (pinned ones stay), **One background for the whole song**, **Automatic** (back to all-generated). **Words**: Automatic / Cream labels / Bare words / Dark blocks. **Small objects** on/off.
5. **Put your friends in the video** (People) — optional, always a **Skip**. Drop photos, **Choose photos** (several) or **Take a photo**; each becomes a sticker in a few seconds; give each a name. **When do they appear?** Automatic (the singer of the song in a corner, everyone pops in on the choruses, a sticker jumps in when its name is sung) / Only the singer / No stickers. **Who sings what** per song (random if left alone); the singer's name goes next to the artist ("sung by Lisa").
6. **One video, smooth all the way** (Mix): drag the songs into order; "Transitions: automatic, on the beat". **Customise ›** (closed by default) opens, between two songs, the picture transition (Slanted wipe, Opening circle, Curtain, Sliding bands, Zoom fade), the sound (Mixed on the beat · recommended / Echo out, next song on the drop / Short fade), the length (4, 8 or 16 beats), **Listen to this transition**, and the export options: name on the opening screen (optional), title card, countdown, and the **Singer's voice** slider, which sets every song of tonight at once (it shows "Mixed" when the songs have different levels). **Export the video** with progress, then the video plays in the page and **Download** appears while the video is up to date (any change made after the export started makes it out of date). A song in the video being exported can't be removed.

## 4. Without the site

```bash
# one song (repeat for each); --start/--end keep only a part
uv run --python 3.11 <skill>/scripts/prepare.py "<link or file>" --root "<songs folder>" [--start 0:30 --end 2:10] [--language en] [--title "..." --artist "..."]
# the video: order, transitions, friends and options come from <songs folder>/soiree.json (written by the site)
uv run <skill>/scripts/render.py "<songs folder>" [--songs song-a,song-b] [--out video.mp4] [--height 720] [--workers 8]
```

Useful options:
- `prepare.py --model large`: more accurate lyrics, slower (default `turbo`). `--separation htdemucs`: 4× faster voice removal, a bit more voice left in the music.
- `prepare.py "<song folder>"`: redo the whole song in its own folder (same start/end, title, artist, singer's voice level and pinned backgrounds; the lyrics are written out again). It reads the original file, else downloads again from the saved link, else starts from `media/original.wav`.
- `prepare.py "<song folder>" --steps parts`: redo only tempo, beats and parts (edited lyrics and pinned backgrounds are kept). `--steps whisper,parts` also redoes the lyrics.
- `render.py --images 12.5 40.2 --out <folder>`: write a few still frames (PNG) to check the look quickly. `--start 30 --duration 20`: render only a passage.

Without `soiree.json`, `render.py` needs `--songs`. A minimal `soiree.json`: `{"nom": "Lisa", "ordre": ["song-a", "song-b"]}`.

What a songs folder holds:
```
soiree.json                 tonight: order, transitions, friends (and a failed sticker's reason), who sings what, export options
<song>/projet.json          title, artist, source (+ link), extract, tempo, beats, parts, lines (timed words), look (backgrounds),
                            guide (singer's voice level in the video, per song, default 0.2), sans_voix (no lyrics found)
<song>/transcription.json   Whisper cache
<song>/media/original.wav   the cut song      media/fond.wav  instrumental      media/voix.wav  guide voice
<song>/media/fonds/         background thumbnails for the site
amis/                       friends' photos and stickers (<id>.png)
exports/                    karaoke-<date>.mp4 + karaoke-<date>.json (when the export started)
_fichiers/                  songs chosen in the site, copied while they are prepared (deleted afterwards)
```

## 5. The video

1920×1080, 30 fps, H.264 + AAC. A title card ("Lisa's karaoke", number of songs) then 3-2-1 on the beat; countdown dots in the 4 beats before singing starts after a pause; the line being sung in big letters, the word being sung popping out (label, slight tilt), the rest of the line lighter, the next line underneath; "♪ Instrumental · 0:16" during long breaks; illustrated objects that drop in when their word is sung ("fire" → flame, "diamond" → diamond…) and shooting stars behind the text (a big one at each chorus); friends' stickers bouncing on the beat; title and artist (+ "sung by") at the bottom. Backgrounds come from a generator (14 families × 12 palettes, seeded, in a colourful lyric-video style, or the theme's palette, families and images) and change on the beat at each part. Between songs, the instrumentals are mixed (equal-power crossfade with the next song's first beat on a beat, or echo out, or a short fade) and the picture changes with the chosen transition. On an Apple M-series Mac, 80 s of video renders in about 10 s.

## The theme file

`<songs folder>/theme/theme.json`, optional; without it the video has the built-in colourful look. Every key is optional:

```json
{
  "palette": ["#1a0b3d", "#ff2e88", "#2bd9fe", "#f9f871", "#7b2ff7"],
  "families": ["Stripes", "Confetti", "Sun rays"],
  "images": ["beach.jpg", "us.png"],
  "font": "Bungee-Regular.ttf",
  "title": "Beach Night Karaoke"
}
```

- `palette`: 3 to 6 hex colours. Every background family uses only these; the word labels, highlight and ink derive from them with readable contrast.
- `families`: the background families allowed (names as in the site: Stripes, Slanted stripes, Zigzag, Tilted grid, Wavy checks, Diamonds, Dots, Confetti, Sun rays, Spiral, Night frame, Rose windows, Forest, Sunset waves, or a filter name like Night), plus `images`. `["images"]` alone = only their images.
- `images`: files in `theme/images/` (.jpg, .png, .webp). They become a **Your images** family: cover-cropped to 1920×1080, slightly blurred, darkened with a scrim, a slow zoom. The generator gives them to parts like other families, and the Swap grid has a **Your images** filter.
- `font`: a `.ttf` or `.otf` in `theme/fonts/`, used for the lyrics and the title card instead of Bowlby One (back to Bowlby One if it can't be loaded).
- `title`: the opening title card text (otherwise "<name>'s karaoke").

A bad value is ignored with a one-line `theme.json:` warning; nothing crashes. Pinned backgrounds keep their look.

## Troubleshooting

- **First preparation is slow**: the models download once (Demucs ~300 MB, Whisper turbo ~1.5 GB, rembg ~170 MB for stickers). Later runs work offline. Without a GPU, Demucs takes about the song's length; use `--separation htdemucs` for long songs.
- **YouTube refuses the download**: install `node` or `deno`, update yt-dlp (`uv cache clean yt-dlp` then retry), or download the file by hand and choose it in the site.
- **Words light up a bit early or late**: Whisper's timing on singing is rarely perfect. Fix wrong words in Check the lyrics; for a badly timed line, delete it and add it again at the right moment with **+ Add a line here**.
- **Lyrics missing in a passage**: the voice was too quiet or buried in the mix. Add the lines by hand.
- **Wrong parts / chorus**: the split is a simple heuristic (lines that come back = chorus). It only changes where backgrounds change; use **One background for the whole song** if it bothers you.
- **Two songs with very different tempos**: "Mixed on the beat" does not stretch the music; pick Echo out or Short fade.
- **"uv not found" in the site**: start the studio from a terminal where `uv` is in the PATH.
- **Port taken**: the studio takes the next free port and prints the URL.
- **A friend's sticker says "No person found in this photo."**: use a photo where the person is clearly in front, with some contrast with the background. A failed sticker stays marked after a restart; a sticker cut-out interrupted by a restart starts again by itself.
- **"This link has no video or sound we can use."**: the page has no media yt-dlp can read (or the link is wrong). **"To read YouTube links, install Node.js…"**: yt-dlp needs node or deno for YouTube.
- **A settings file was damaged** (`soiree.json` or a song's `projet.json` that isn't valid JSON): the studio never overwrites it. A damaged `soiree.json` is set aside as `soiree.json.bad-<date>` and tonight starts again; a damaged `projet.json` is copied to `projet.json.bad-<date>` and the song is hidden until it is fixed or prepared again. The site shows a warning.
- **Windows**: run the commands in PowerShell; paths with spaces need quotes.

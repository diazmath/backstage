# DJ Mix Studio: data folder and studio.json

The studio (`scripts/studio.py`) works on one **mixes folder**. Everything it reads and writes is inside it, and every
path it stores (clip `src` in a project, phrase paths) is relative to it.

```bash
uv run <skill>/scripts/studio.py <mixes folder> [--port 8765] [--no-browser] [--read-only]
```

It opens `http://localhost:8765` (or the next free port). `--read-only` refuses every change: use it to look at a
folder safely.

## Default layout

Created as needed; a new folder can start empty.

| Path | What |
|---|---|
| `music/` | songs, 44.1 kHz WAV (uploads and links are converted) |
| `music/analysis.json` | per song file: `bpm`, `premier_temps` (first beat), `duree`, `drops`, `tonalite` (key), `chante` (sung parts), `instrumental` |
| `music/instrumentals/` | `<song>_instrumental.wav`, made when a song is added |
| `music/bridges/` | loop bridges made by the transition editor (generated, can be deleted) |
| `recordings/` | raw recordings of the people (`<id>__<name>.wav`) |
| `transcripts/` | `<id>.json`, word-timed transcript of each recording |
| `people/<person>/phrases/` | clean phrases, one WAV each: `NN__words_of_the_phrase.wav` |
| `people/<person>/person.json` | name, language, chosen voice, status of each phrase (kept, skipped), key word |
| `projects/<mix>.json` | one mix each (clips, lanes, and the plan the deck edits) |
| `comments/<mix>.json` | notes pinned on the deck; never part of the sound |
| `renders/<mix>.wav`, `.m4a` | the last render of each mix |
| `final/` | locked versions (`<mix> final vN`: WAV, m4a and project); never changed by the studio |
| `editables.json` | which editable copy opens for a mix made by a script |
| `.studio-cache/` | jobs, waveforms, word cache (generated, can be deleted) |

`<person>` is a folder name like `up1a2b3c4d5__Alex` (an id, two underscores, the name).

## studio.json

An optional `<mixes folder>/studio.json` maps any key to another path (relative to the mixes folder). Keys left out
keep the default. Use it to point the studio at an existing project layout instead of moving files.

```json
{
  "music": "music",
  "instrumentals": "music/instrumentals",
  "bridges": "music/bridges",
  "analysis": "music/analysis.json",
  "phrases": "people/{person}/phrases",
  "person_info": "people/{person}/person.json",
  "recordings": [
    {"audio": "recordings", "transcripts": "transcripts", "voice": null, "id": "prefix"}
  ],
  "projects": "projects",
  "comments": "comments",
  "editables": "editables.json",
  "renders": "renders",
  "final": "final",
  "final_suffix": "final",
  "cache": ".studio-cache",
  "extracts": null,
  "extracts_catalog": null,
  "plans": {}
}
```

- `phrases` and `person_info` must contain `{person}`, as one whole folder name.
- `recordings`: one or more folders of raw recordings. `id` is `prefix` (the id is the file name before `__`) or
  `stem` (the whole file name). `voice` is an optional pattern for an isolated voice file, with `{id}`. New recordings
  (uploads, links) go into the **last** entry.
- `final_suffix`: the words added to a locked version's name; a mix whose name ends with them is read-only.
- `extracts`, `extracts_catalog`: optional older raw cuts, listed on the Library page (CSV columns `fichier`,
  `texte`, `video`, `duree_s`).
- `plans`: optional shared music plans for the New mix page, `{"fete": [...], "long": [...]}`, each a list of song
  file-name fragments in order. Without them, the party plan takes every analysed song in the suggested order.
- A folder or file may be a symlink (to keep projects in a git repo, for example): the studio follows it.

## What runs behind the buttons

| Button | Script |
|---|---|
| Add music (link or file) | `yt-dlp` (links), `analyze_tracks.py`, `separate.py`, `studio_tools.py sung` |
| Add a person | `transcribe.py`, `speakers.py` (who speaks when), `extract_phrases.py`, `transcribe.py --check --json` |
| Loop transition | `studio_tools.py bridge` (rubberband if installed, else librosa) |
| Render the mix | in the browser (same sound graph as playback); the server saves the WAV and makes the m4a |
| Server-side render (`POST /api/jobs/rendu`) | `studio_render.py` (same sound as the browser render) |

`studio_render.py <mixes folder>/projects/<mix>.json --root <mixes folder> --out mix.wav` renders a studio project
from the command line too.

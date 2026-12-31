# Troubleshooting

## Preparation (`prepare.py`)

- **`ffmpeg not found`**: install it (`brew install ffmpeg` / `winget install ffmpeg` / `sudo apt install ffmpeg`), then on Windows reopen the terminal so the PATH is up to date.
- **YouTube download fails**: `node` or `deno` must be in the PATH. If it still fails (private video, age restriction, region lock), ask the person to download the video themselves and give you the file.
- **Slow**: Demucs and SpeechBrain use CUDA (Nvidia), MPS (Mac) or else the CPU. On CPU, expect about 1× the video's length for Demucs. On Windows/Linux without a GPU, Whisper runs in int8 on the CPU: `--model turbo` is still the right choice.
- **Nothing transcribed / "no speech detected"**: check the video really has voices (listen to `media/voix.wav`), then force the language with `--language en` (or `fr`, `es`…).
- **Wrong text over music**: re-run with `--steps whisper,characters --model large`.
- **Wrong number of characters**: `--steps characters --characters N`. It is fast because the transcription is cached, but it can merge two people: review the split afterwards (step 3 of `SKILL.md`).
- **Python**: the scripts need Python 3.10 to 3.12 (`--python 3.11` handles it through uv). Python 3.13 is not yet supported by every audio dependency.
- **Windows, paths with spaces**: put the path in quotes.

## Studio (site)

- **Black screen, the video does not show**: on some Macs, Chrome gets stuck when seeking in a hardware-decoded video (H.264, or VP9 at 720p). That is why the site plays `media/apercu.webm` in VP8, decoded in software. If an older project lacks this file, `studio.py` creates it at startup. If it stays black anyway: hard-reload the page (Cmd/Ctrl+Shift+R), then fully restart the browser, especially after a Chrome update.
- **The microphone does not work**: the browser must have microphone permission for `localhost`. **Settings → Microphone and timing** picks the input. The site must be opened at `http://localhost:…` (not the network IP), otherwise the browser blocks the microphone.
- **Rhythm band text is not exactly on the voice**: check that the `prepare.py` output contains the line "aligning words on the voice (MMS)"; if not, re-run with `--steps characters`. On a single word, it is a transcription error: fix the text in the site. The display already compensates the headphone latency reported by the browser (Chrome, Edge, Firefox), and the video is resynced frame by frame on the sound (measured gap < 25 ms).
- **Some voice is still audible in the background**: leftover from the separation. It is faint with `htdemucs_ft` (default); for a project prepared with `--separation htdemucs`, re-run with `--steps demucs,whisper,characters`.
- **My voice is late / early on the lips on playback**: **Settings → Microphone and timing → latency correction**. If the voice is late, raise the value; if early, lower it. Sound card latency is already compensated, but Bluetooth headphones often add 150 to 250 ms that the system misreports. With wired headphones the offset usually disappears.
- **The film can be heard in the take**: use headphones.
- **Site slow or crashing while loading**: the video is too long. Make a new project from one scene (`--start/--end`).
- **Browsers**: recent Chrome, Edge, Firefox and Safari. The site has no online dependency and works offline.
- **Port already taken**: the server picks the next free port automatically, and the URL is printed in the terminal.

## Export

- The video is not re-encoded (H.264 copy), only the sound is (AAC 192k), so the export takes a few seconds.
- The result is written to `<project>/exports/`: an `.mp4` and the sound alone as a `.wav`.
- Take too loud or too quiet: the option that matches takes to the original voices' level adjusts the volume automatically, with a gain bounded between ×0.25 and ×8.

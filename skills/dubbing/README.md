# Dubbing

> Dub any movie scene with friends, with a scrolling rhythm band and an MP4 export.

![Dubbing studio](../../media/dubbing/demo.gif)

## Try it

Install it in Claude Code with `/plugin install dubbing --marketplace diazmath/backstage`, or in any other agent with `npx skills add diazmath/backstage --skill dubbing` ([all options](../../docs/install.md)). Then say to your agent:

- "Let's dub the diner scene from this movie with my friends tonight: here's the file, from 12:30 to 15:00."
- "Remove the voices from this YouTube clip so we can redo them, there are 3 characters."
- "Set up a fandub of this trailer with a rhythm band and export the result as an MP4."

## What it does

1. Takes a video file or a link (YouTube, Vimeo…) and keeps just the scene you want.
2. Separates the voices from the music and sound effects (Demucs), transcribes the dialogue (Whisper) and snaps every word to the voice.
3. Recognises the characters by their voice and lets you hand out the parts to your friends.
4. Opens a local dubbing site: listen, rehearse, then record the whole scene with a scrolling rhythm band, countdown beeps and "Your turn" cues. Each line can be redone on its own in the studio.
5. Exports the dubbed video as an MP4 (and the sound as a WAV), with your takes levelled and mixed over the original background.

Wear headphones while recording, or the microphone picks up the film.

## Screenshots

<table>
<tr><td width="50%"><a href="../../media/dubbing/screens/01-library.png"><img src="../../media/dubbing/screens/01-library.png" alt="Your videos: one card per prepared scene, with its length, dubbed lines and team."></a><br><sub>Your videos: one card per prepared scene, with its length, dubbed lines and team.</sub></td><td width="50%"><a href="../../media/dubbing/screens/02-new-video.png"><img src="../../media/dubbing/screens/02-new-video.png" alt="New video: the preparation dialog walks through the seven steps, from download to voice recognition."></a><br><sub>New video: the preparation dialog walks through the seven steps, from download to voice recognition.</sub></td></tr>
<tr><td width="50%"><a href="../../media/dubbing/screens/03-who-is-in-the-room.png"><img src="../../media/dubbing/screens/03-who-is-in-the-room.png" alt="Who is in the room? Type the first names of everyone who will dub."></a><br><sub>Who is in the room? Type the first names of everyone who will dub.</sub></td><td width="50%"><a href="../../media/dubbing/screens/04-who-plays-whom.png"><img src="../../media/dubbing/screens/04-who-plays-whom.png" alt="Who plays whom: one card per character, roles dealt fairly, then Let's go."></a><br><sub>Who plays whom: one card per character, roles dealt fairly, then Let's go.</sub></td></tr>
<tr><td width="50%"><a href="../../media/dubbing/screens/05-three-passes.png"><img src="../../media/dubbing/screens/05-three-passes.png" alt="How it works: listen, rehearse, then record the scene, each pass fullscreen."></a><br><sub>How it works: listen, rehearse, then record the scene, each pass fullscreen.</sub></td><td width="50%"><a href="../../media/dubbing/screens/06-rehearse-pass.png"><img src="../../media/dubbing/screens/06-rehearse-pass.png" alt="Rehearse: the rhythm band scrolls under the film and &quot;Your turn&quot; names the next dubber."></a><br><sub>Rehearse: the rhythm band scrolls under the film and "Your turn" names the next dubber.</sub></td></tr>
<tr><td width="50%"><a href="../../media/dubbing/screens/07-studio-editor.png"><img src="../../media/dubbing/screens/07-studio-editor.png" alt="The studio: redo any line on its own, with the Characters &amp; lines panel open."></a><br><sub>The studio: redo any line on its own, with the Characters &amp; lines panel open.</sub></td><td width="50%"><a href="../../media/dubbing/screens/08-export.png"><img src="../../media/dubbing/screens/08-export.png" alt="Your dubbed video is ready: watch it, download the MP4 or the sound only."></a><br><sub>Your dubbed video is ready: watch it, download the MP4 or the sound only.</sub></td></tr>
<tr><td width="50%"><a href="../../media/dubbing/screens/09-microphone-help.png"><img src="../../media/dubbing/screens/09-microphone-help.png" alt="Microphone blocked: short steps for your browser, here Safari on a Mac."></a><br><sub>Microphone blocked: short steps for your browser, here Safari on a Mac.</sub></td><td></td></tr>
</table>

## Requirements

| | |
|---|---|
| Agents | Claude Code, Codex, Cursor, Gemini CLI (needs a shell) |
| Systems | macOS, Windows, Linux |
| Hardware | A microphone and headphones. A GPU (Nvidia or Apple Silicon) is optional and makes it much faster |
| Software | [uv](https://docs.astral.sh/uv/), ffmpeg, a recent Chrome, Edge, Firefox or Safari; node or deno for YouTube links |
| Installed on first run | Python 3.11 packages via uv (Demucs, Whisper, SpeechBrain, PyTorch, yt-dlp…) |
| Disk / time | ~3.5 GB of models plus the Python packages, downloaded once, then about 1 min of processing per minute of video on an Apple Silicon Mac, slower on CPU only |

## Privacy

Everything stays on your computer. The video, the separated tracks, the transcription and your recordings are only written to the project folder (by default `./dubbing/<video>/`), and the team names and settings to `~/.dubbing/`. The studio server listens on `127.0.0.1` only and refuses requests from other sites. The internet is only used to download the video when you give a link, and the packages and models on the first run.

## Your videos

You are responsible for having the rights to the videos you use. The skill is made for dubbing a scene for fun at home. Don't publish dubbed versions of material you don't own or have permission to use.

## Credits

The bundled fonts (Inter, Patrick Hand, Kalam, Shantell Sans) are under the SIL Open Font License (`assets/studio/fonts/OFL.txt`). Some icons are drawn after Lucide (ISC, `assets/studio/LICENSE-icons.txt`).

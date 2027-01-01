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
4. Opens a local dubbing site where you can practise first or go straight to recording the whole scene with a scrolling rhythm band, countdown beeps and "Your turn" cues.
5. Exports the dubbed video as an MP4 (and the sound as a WAV), with your takes levelled and mixed over the original background.

## Record together

Open a scene from `/#/library`. The default **Portrait cards** layout puts the roles, microphone and camera together on **Who’s playing?**

Click a character’s card to open its dropdown. Pick a saved name or choose **Add name**, enter a first name and click **Add & assign**. If the roster is empty, the name field opens right away. Manage the full roster in **Settings → Team**. The panel stays open when you switch between **Library** and **Album**.

Each card shows the character’s share of dialogue. With two or more saved names, use **Shuffle** in the heading above the cards to redistribute roles. It tries to avoid giving consecutive parts to one person.

Check the microphone and camera preview. The camera is optional and starts on by default. Check that everyone is happy to be filmed. If the camera is unavailable, you can still record voices. If microphone access is blocked, click **Allow microphone** beside the input to retry. Your assignments stay in place and you can still practise.

- **Practice first** opens **Listen**. Use **Skip** to jump to **Rehearse**, **A− / A+** to resize the text and **Next** to reach **Ready**. Press **Record** when you’re ready.
- To record straight away, grant device access and press **Record** on **Who’s playing?** The countdown starts and the film goes quiet for your take.

When the take ends, it saves automatically and a preview opens over the library. **Together** shows the group in the upper right. In **Album**, correct voice credits and switch between **Together**, **Film** and **Group** without losing your place. Each view downloads as a separate MP4. Earlier exports and sessions without a webcam have the film view only.

Click **Choose another scene** to return to the gallery. Use **⌘K** or **Ctrl K** to search by title, speaker or dialogue. Click a name in the album to fix a credit. **Delete recording** removes that recording and all its views. Click **Undo** before leaving the page to restore it.

The optional **Express** flow at `/?flow=express#/library` shares the same projects and recordings.

## Backstage preview

The demo uses an illustrated scene and fictional names.

<table>
<tr><td width="50%" valign="top"><a href="../../media/dubbing/screens/01-library.png"><img src="../../media/dubbing/screens/01-library.png" alt="Watch the latest dub or play the scene again."></a><br><sub>Watch the latest dub or play the scene again.</sub></td><td width="50%" valign="top"><a href="../../media/dubbing/screens/02-new-video.png"><img src="../../media/dubbing/screens/02-new-video.png" alt="Choose a file or paste a video link."></a><br><sub>Choose a file or paste a video link.</sub></td></tr>
<tr><td width="50%" valign="top"><a href="../../media/dubbing/screens/03-who-is-in-the-room.png"><img src="../../media/dubbing/screens/03-who-is-in-the-room.png" alt="Set up roles, microphone and camera together."></a><br><sub>Set up roles, microphone and camera together.</sub></td><td width="50%" valign="top"><a href="../../media/dubbing/screens/04-who-plays-whom.png"><img src="../../media/dubbing/screens/04-who-plays-whom.png" alt="Choose a voice on a character card or add a new name."></a><br><sub>Choose a voice on a character card or add a new name.</sub></td></tr>
<tr><td width="50%" valign="top"><a href="../../media/dubbing/screens/05-three-passes.png"><img src="../../media/dubbing/screens/05-three-passes.png" alt="Listen to the scene or skip to rehearsal."></a><br><sub>Listen to the scene or skip to rehearsal.</sub></td><td width="50%" valign="top"><a href="../../media/dubbing/screens/06-rehearse-pass.png"><img src="../../media/dubbing/screens/06-rehearse-pass.png" alt="Speak as each word crosses the black line."></a><br><sub>Speak as each word crosses the black line.</sub></td></tr>
<tr><td width="50%" valign="top"><a href="../../media/dubbing/screens/09-microphone-help.png"><img src="../../media/dubbing/screens/09-microphone-help.png" alt="Allow microphone access or practise without it."></a><br><sub>Allow microphone access or practise without it.</sub></td><td width="50%" valign="top"><a href="../../media/dubbing/screens/08-export.png"><img src="../../media/dubbing/screens/08-export.png" alt="Press Record when everyone is ready."></a><br><sub>Press Record when everyone is ready.</sub></td></tr>
<tr><td colspan="2" valign="top"><a href="../../media/dubbing/screens/10-album.png"><img src="../../media/dubbing/screens/10-album.png" alt="Replay a saved performance, edit the credits or download an MP4."></a><br><sub>Replay a saved performance, edit the credits or download an MP4.</sub></td></tr>
</table>

## Requirements

| | |
|---|---|
| Agents | Claude Code, Codex, Cursor, Gemini CLI (needs a shell) |
| Systems | macOS, Windows, Linux |
| Hardware | A microphone and an optional webcam. A GPU (Nvidia or Apple Silicon) is optional and makes it much faster |
| Software | [uv](https://docs.astral.sh/uv/), ffmpeg with ffprobe, a recent Chrome, Edge, Firefox or Safari; node or deno for YouTube links |
| Installed on first run | Python 3.11 packages via uv (Demucs, Whisper, SpeechBrain, PyTorch, yt-dlp…) |
| Disk / time | ~3.5 GB of models plus the Python packages, downloaded once, then about 1 min of processing per minute of video on an Apple Silicon Mac, slower on CPU only |

## Privacy

Everything stays on your computer. The video, the separated tracks, the transcription, camera recaps and your voice recordings are only written to the project folder (by default `./dubbing/<video>/`), and the team names and settings to `~/.dubbing/`. The studio server listens on `127.0.0.1` only and refuses requests from other sites. The internet is only used to download the video when you give a link, and the packages and models on the first run.

## Your videos

You are responsible for having the rights to the videos you use. The skill is made for dubbing a scene for fun at home. Don't publish dubbed versions of material you don't own or have permission to use.

## Credits

The bundled fonts (Inter, Patrick Hand, Kalam, Shantell Sans) are under the SIL Open Font License (`assets/studio/fonts/OFL.txt`). Some icons are drawn after Lucide (ISC, `assets/studio/LICENSE-icons.txt`).

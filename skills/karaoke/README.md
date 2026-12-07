# Karaoke

> Any song, any link, turned into a beat-synced karaoke video for tonight's party.

![Karaoke studio and video](../../media/karaoke/demo.gif)

## Try it

Install it in Claude Code with `/plugin install karaoke --marketplace diazmath/backstage`, or in any other agent with `npx skills add diazmath/backstage --skill karaoke` ([all options](../../docs/install.md)). Then say to your agent:

- "Make a karaoke video of this song: https://www.youtube.com/watch?v=…"
- "We're having a karaoke night on Saturday. Here are 5 songs, put them in one video with smooth transitions."
- "Remove the vocals from `song.mp3` and put the lyrics on screen so I can sing over it."

## Make it yours

The colourful look is the default, but the agent invites you to bring your own art direction: a mood, colours, your photos, a font. One of them is enough; it proposes the rest and shows you a few still frames before the export.

- "Make it a 90s neon karaoke: hot pink, cyan and purple, a chunky retro font."
- "It's for a golden wedding: use these photos of the couple as backgrounds, gold and cream colours, title 'Anna & Tom, 50 years'."
- "Beach night theme, only calm backgrounds, and put these holiday pictures in."

## What it does

1. Gets the song from a link (YouTube, SoundCloud, Vimeo…) or a file, optionally keeping only a part.
2. Removes the voice (Demucs) and keeps it as a quiet guide voice you can turn up or down.
3. Writes out the lyrics with every word timed (Whisper), finds the tempo, the beats and the song's parts.
4. Opens a local studio in your browser: check and fix the lyrics, keep or swap the generated backgrounds,
   turn friends' photos into bouncing stickers, put several songs in order.
5. Exports one 1920×1080 MP4: colourful backgrounds that change on the beat, the sung word popping out,
   little objects dropping on keywords, beat-matched transitions between songs.

## Screenshots

<table>
<tr><td width="50%"><a href="../../media/karaoke/screens/01-songs.png"><img src="../../media/karaoke/screens/01-songs.png" alt="Your songs: every prepared song, ticked for tonight's karaoke."></a><br><sub>Your songs: every prepared song, ticked for tonight's karaoke.</sub></td><td width="50%"><a href="../../media/karaoke/screens/02-add-song.png"><img src="../../media/karaoke/screens/02-add-song.png" alt="Add a song from a link or a file, with the four preparation steps and a progress bar."></a><br><sub>Add a song from a link or a file, with the four preparation steps and a progress bar.</sub></td></tr>
<tr><td width="50%"><a href="../../media/karaoke/screens/03-lyrics.png"><img src="../../media/karaoke/screens/03-lyrics.png" alt="Check the lyrics: words light up as they are sung; unsure words are underlined."></a><br><sub>Check the lyrics: words light up as they are sung; unsure words are underlined.</sub></td><td width="50%"><a href="../../media/karaoke/screens/04-backgrounds.png"><img src="../../media/karaoke/screens/04-backgrounds.png" alt="Backgrounds made for each part of the song, with the Swap grid for the chorus."></a><br><sub>Backgrounds made for each part of the song, with the Swap grid for the chorus.</sub></td></tr>
<tr><td width="50%"><a href="../../media/karaoke/screens/05-friends.png"><img src="../../media/karaoke/screens/05-friends.png" alt="Put your friends in the video: photos become bouncing stickers."></a><br><sub>Put your friends in the video: photos become bouncing stickers.</sub></td><td width="50%"><a href="../../media/karaoke/screens/06-mix.png"><img src="../../media/karaoke/screens/06-mix.png" alt="Mix: songs in order, beat-matched transitions and video options under Customise."></a><br><sub>Mix: songs in order, beat-matched transitions and video options under Customise.</sub></td></tr>
<tr><td width="50%"><a href="../../media/karaoke/screens/07-title-card.png"><img src="../../media/karaoke/screens/07-title-card.png" alt="The video's opening title card."></a><br><sub>The video's opening title card.</sub></td><td width="50%"><a href="../../media/karaoke/screens/08-chorus.png"><img src="../../media/karaoke/screens/08-chorus.png" alt="A chorus: the sung word pops, stickers bounce, small objects drop on keywords."></a><br><sub>A chorus: the sung word pops, stickers bounce, small objects drop on keywords.</sub></td></tr>
<tr><td width="50%"><a href="../../media/karaoke/screens/09-own-theme.png"><img src="../../media/karaoke/screens/09-own-theme.png" alt="Your own art direction: a custom palette, your image as background and your font."></a><br><sub>Your own art direction: a custom palette, your image as background and your font.</sub></td><td></td></tr>
</table>

## Requirements

| | |
|---|---|
| Agents | Claude Code, Codex, Cursor, Gemini CLI (needs a shell) |
| Systems | macOS, Windows, Linux |
| You install | [uv](https://docs.astral.sh/uv/) and ffmpeg (Node.js or Deno for YouTube links) |
| Installed on first run | Python 3.11 and packages via `uv` (Demucs, Whisper, librosa, skia, rembg) |
| Disk / time | ~3 GB of packages and models (Demucs ~300 MB, Whisper turbo ~1.5 GB, rembg ~170 MB); first song 5 to 10 min, then about the song's length without a GPU, much less on Apple Silicon |

## Privacy

Everything stays on your computer, and you don't need an account or an API key. The only network use is downloading the song
you asked for and, the first time, the packages and models. Friends' photos are cut out locally.

## Your songs

You are responsible for having the rights to the songs you download and use. Stick to your own files,
royalty-free music, or content you are allowed to copy, and respect the terms of the sites you download from.

Fonts: Inter and Bowlby One, both under the SIL Open Font License (see `assets/fonts/OFL.txt`). A theme font you add should be OFL too.

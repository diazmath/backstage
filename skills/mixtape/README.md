# Mixtape

> A DJ mix where a friend's best phrases drop right before the beat.

![Mixtape studio: the deck, a phrase placed before a drop, a comment, render](../../media/mixtape/demo.gif)

## Try it

Install it in Claude Code with `/plugin install mixtape --marketplace diazmath/backstage`, or in any other agent with `npx skills add diazmath/backstage --skill mixtape` ([all options](../../docs/install.md)). Then say to your agent:

- "Make a birthday mix with these 5 tracks and put my friend's best lines from this video on the drops."
- "Here is my brother's wedding speech and a house playlist: build a 10-minute mix with his voice in it."
- "I recorded a voice memo: make a hype mix with my own phrases before every drop."

## What it does

1. Finds the tempo and the drops of each track.
2. Transcribes the speaker with a timestamp on every word, isolates the voice and cuts clean phrases.
3. Places them with rules tested at real parties: a phrase over the lowered music, a "double call" before each drop
   (the music cuts with an echo, the phrase, a one-second breath, then the drop), the key word echoed after the drop,
   a chopped word on the beat, smooth 8-bar loop transitions, never over a singer.
4. Renders a WAV and an M4A for your phone.
5. Measures every phrase (the agent can't listen) and gives you a table of drops and the moments to check first.

## The studio

A local web page to make the mix by hand, for people who prefer to see it. Ask your agent to "open the mixtape
studio", or run `uv run scripts/studio.py ./mixes` yourself.

- **Add music**: paste links or drop audio files; tempo, drops, key and sung parts are found for you.
- **Add a person**: a video or a voice memo; their words are written out, the voices told apart, and their best
  phrases cut clean and checked by listening back. Keep or skip each one.
- **Build a mix**: pick the voice and the songs; phrases land before the drops and in the gaps, transitions loop in on
  the beat.
- **The deck**: move phrases and songs, change transitions and voice effects, pin comments for your agent.
- **Check and render**: level check and drop table, then one WAV + m4a, and lock a version you like.

Everything lives in one folder you choose (songs, people, projects, renders); see
[references/studio.md](references/studio.md).

## Screenshots

<table>
<tr><td width="50%"><a href="../../media/mixtape/screens/01-home.png"><img src="../../media/mixtape/screens/01-home.png" alt="Your mixes, each with the sound of its last render"></a><br>Your mixes, each with the sound of its last render</td><td width="50%"><a href="../../media/mixtape/screens/02-deck.png"><img src="../../media/mixtape/screens/02-deck.png" alt="The deck: songs on decks A and B, drops, the voice lane"></a><br>The deck: songs on decks A and B, drops, the voice lane</td></tr>
<tr><td width="50%"><a href="../../media/mixtape/screens/03-add-panel.png"><img src="../../media/mixtape/screens/03-add-panel.png" alt="The Add panel: phrases, words and songs"></a><br>The Add panel: phrases, words and songs</td><td width="50%"><a href="../../media/mixtape/screens/04-place-before-drop.png"><img src="../../media/mixtape/screens/04-place-before-drop.png" alt="Placing a phrase right before a drop: it becomes a double call"></a><br>Placing a phrase right before a drop: it becomes a double call</td></tr>
<tr><td width="50%"><a href="../../media/mixtape/screens/05-phrase-sheet.png"><img src="../../media/mixtape/screens/05-phrase-sheet.png" alt="A phrase's sheet: its words, type and how it sounds"></a><br>A phrase's sheet: its words, type and how it sounds</td><td width="50%"><a href="../../media/mixtape/screens/06-comments.png"><img src="../../media/mixtape/screens/06-comments.png" alt="Comments pinned on the deck, ready to copy for your agent"></a><br>Comments pinned on the deck, ready to copy for your agent</td></tr>
<tr><td width="50%"><a href="../../media/mixtape/screens/07-new-mix.png"><img src="../../media/mixtape/screens/07-new-mix.png" alt="New mix: whose voice, which songs, in which order"></a><br>New mix: whose voice, which songs, in which order</td><td width="50%"><a href="../../media/mixtape/screens/08-library.png"><img src="../../media/mixtape/screens/08-library.png" alt="The library: songs, voices, recordings and renders"></a><br>The library: songs, voices, recordings and renders</td></tr>
</table>

## Requirements

| | |
|---|---|
| Agents | Claude Code, Codex, Cursor, Gemini CLI (needs a shell) |
| Systems | macOS, Windows, Linux |
| Installed on first run | uv, ffmpeg, Python packages (librosa, Whisper, audio-separator); rubberband optional |
| Disk / time | 2 to 4 GB of models (Whisper + voice separation), first run ~10 min; a 10-minute mix renders in about a minute |

## Your rights and their consent

Use tracks you have the right to use, and only use someone's voice with their consent. The skill is made for
private parties and gifts: a birthday, a wedding, a farewell, a team night.

## Privacy

Everything stays on your computer. Nothing is uploaded. The only downloads are the models (and a video, if you give
a link and agree).

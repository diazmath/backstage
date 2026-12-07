<div align="center">

# Backstage: No more boring parties.

You bring the friends. Backstage takes care of the rest of the party.
Ask your AI agent and the night is set up on your laptop in minutes. More skills coming soon.

Works with Claude Code, Claude.ai and Claude Desktop, OpenAI Codex, Cursor, Gemini CLI, GitHub Copilot, and any agent that reads [Agent Skills](https://agentskills.io).

</div>

## The skills

<!-- skills:start -->
<table>
<tr><td width="50%" valign="top"><a href="skills/dubbing"><img src="media/dubbing/demo.gif" alt="Dubbing demo" width="100%"></a><br><a href="skills/dubbing"><b>Dubbing</b></a><br>Dub any movie scene with friends, with a scrolling rhythm band and an MP4 export.<br><i>"Let's dub the diner scene from this movie with my friends tonight"</i></td><td width="50%" valign="top"><a href="skills/karaoke"><img src="media/karaoke/demo.gif" alt="Karaoke demo" width="100%"></a><br><a href="skills/karaoke"><b>Karaoke</b></a><br>Any song, any link, turned into a beat-synced karaoke video for tonight's party.<br><i>"Make a karaoke video of this YouTube link for our party"</i></td></tr>
<tr><td width="50%" valign="top"><a href="skills/mixtape"><img src="media/mixtape/demo.gif" alt="Mixtape demo" width="100%"></a><br><a href="skills/mixtape"><b>Mixtape</b></a><br>A DJ mix where a friend's best phrases drop right before the beat.<br><i>"Make a birthday mix with my friend's best lines from this video on the drops"</i></td><td width="50%" valign="top"><a href="skills/photobooth"><img src="media/photobooth/demo.gif" alt="Photobooth demo" width="100%"></a><br><a href="skills/photobooth"><b>Photobooth</b></a><br>Turn any laptop and webcam into a party photo booth with countdowns, strips and a live album.<br><i>"Set up a photo booth for my party tonight"</i></td></tr>
</table>

One skill only, in Claude Code:

```
/plugin install dubbing --marketplace diazmath/backstage
/plugin install karaoke --marketplace diazmath/backstage
/plugin install mixtape --marketplace diazmath/backstage
/plugin install photobooth --marketplace diazmath/backstage
```
<!-- skills:end -->

## Make it yours

Each skill is a starting point you can restyle. Tell your agent the colours, fonts, logo or mood of your party: the photo booth and the karaoke video pick them up directly, and your agent can restyle the other pages the same way. Everything is plain HTML, CSS and Python on your computer, so you can change any of it.

## Install

### Claude Code

```
/plugin install backstage --marketplace diazmath/backstage
```

That installs every skill (Claude Code 2.1.275 or later). To pick only one, install it by name instead: `/plugin install karaoke --marketplace diazmath/backstage`.

### Codex, Cursor, Gemini CLI, GitHub Copilot and other agents

```
npx skills add diazmath/backstage --global --agent '*'
```

This installs the skills for every agent the [Skills CLI](https://skills.sh) supports. Add `--skill karaoke` to install only one, or drop `--global` to install them in the current project only.

### Gemini CLI extension

```
gemini extensions install https://github.com/diazmath/backstage
```

### pi

```
pi install git:github.com/diazmath/backstage
```

### Claude.ai and Claude Desktop

Download a skill's zip from the [latest release](https://github.com/diazmath/backstage/releases/latest) and upload it in *Settings → Capabilities → Skills*. These skills need to run programs on your computer, so they work best in an agent that has a shell, such as Claude Code or Codex.

More details in [docs/install.md](docs/install.md).

## Use

Ask your agent in plain words, for example *"make a karaoke video of this YouTube link"*.
The right skill starts on its own. You can also call one by name: `/karaoke` in Claude Code, `$karaoke` in Codex.

## How they work

Audio separation, transcription and video export run on your machine, so your photos and voices stay there.
Each skill installs what it needs the first time, then opens a simple page in your browser.
They are made for groups: birthdays, weddings, team nights, family evenings, the party that was supposed to be quiet.
All of them run on macOS, Windows and Linux.

## Contributing

Ideas, bug reports and new skills are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE). Each skill lists its extra requirements (ffmpeg, Python…) in its own README.

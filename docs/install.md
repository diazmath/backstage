# Install

Every skill is a folder with a `SKILL.md` file ([Agent Skills](https://agentskills.io) format).
Any agent that reads that format can use it.

## Claude Code (plugin marketplace)

```
/plugin install backstage --marketplace diazmath/backstage
```

On Claude Code older than 2.1.275, add the marketplace first:

```
/plugin marketplace add diazmath/backstage
/plugin install backstage@backstage
```

That installs every skill. To pick one, use its name instead of the first `backstage`, for example `karaoke@backstage`.

Update later with `/plugin marketplace update backstage`.

## Codex, Cursor, Gemini CLI, GitHub Copilot, OpenCode and others

The [`skills`](https://skills.sh) installer copies a skill into the right folder for your agent:

```
npx skills add diazmath/backstage --global --agent '*'
```

Add `--skill <skill-name>` to install only one. Leave out `--agent` to choose your agents from a list.

## Gemini CLI

```
gemini extensions install https://github.com/diazmath/backstage
```

## pi

```
pi install git:github.com/diazmath/backstage
```

## Claude.ai and Claude Desktop

1. Download `<skill-name>.zip` from the [latest release](https://github.com/diazmath/backstage/releases/latest).
2. Open *Settings → Capabilities → Skills → Upload skill* and pick the zip.

Skills that record your mic, open a local page or export video need an agent that runs on your
computer (Claude Code, Codex…). Each skill's README says where it works.

## Manually

Clone the repo and copy `skills/<skill-name>/` into your agent's skills folder,
for example `~/.claude/skills/` for Claude Code.

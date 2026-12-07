---
name: my-skill
description: What the skill does in one or two sentences, then when to use it. List the words people really say ("photo booth", "selfie corner", "party camera"…) and end with "even if they don't say X". Max 1024 characters.
license: MIT
compatibility: Needs a local agent with a shell (Claude Code, Codex, Cursor, Gemini CLI). Uses ffmpeg and Python 3.10+. macOS, Windows, Linux.
metadata:
  version: "0.1.0"
  category: party
  tagline: One short line shown in the gallery and the marketplace.
  demo: media/my-skill/demo.gif
  prompt: The sentence someone would say to start it
---

# My Skill

One paragraph: what the person gets at the end.

## Steps

1. Check the requirements (run `scripts/check.py`); install what is missing after asking.
2. …
3. Open the local page and tell the person what to do next.

## Rules

- Keep everything on this computer.
- …

## Files

- `scripts/`: code the agent runs.
- `assets/`: templates, fonts, page files used in the output.
- `references/`: longer docs the agent reads only when needed.

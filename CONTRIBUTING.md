# Contributing

Thanks for helping. Bug reports and ideas go in [Issues](https://github.com/diazmath/backstage/issues). To add or change a skill, open a pull request.

## Add a skill

1. Copy `template/` to `skills/<your-skill-name>/` (lowercase, hyphens, English).
2. Fill in `SKILL.md`: `name` = folder name, a `description` that says when to use it, and the
   `metadata` fields (`version`, `category`, `tagline`, `demo`, and `prompt`: the sentence someone would say to start it).
3. Fill in the skill's `README.md` for humans: a demo GIF, three example prompts, requirements.
4. Put the demo GIF and screenshots in `media/<your-skill-name>/`, not inside the skill
   (the skill folder is what people download, keep it light).
5. Run `python3 scripts/build.py`. It checks the skill and updates the marketplace and the gallery.

## Rules for every skill

- English everywhere (names, UI, docs).
- Runs locally. Ask before installing anything, and before sending anything online.
- Works on macOS, Windows and Linux, or says clearly where it doesn't.
- No personal data, private names or paid assets in the repo.
- Bump `metadata.version` when you change a skill, and add a line to `CHANGELOG.md`.

## Release

Maintainers add a `## x.y.z` heading to `CHANGELOG.md`, run the build, and tag `vX.Y.Z`. The release workflow attaches one zip per skill.

#!/usr/bin/env python3
"""Validate every skill and regenerate every file derived from them.

Sources of truth:
  - skills/<name>/SKILL.md  each skill (frontmatter + instructions)
  - CHANGELOG.md            the repo version (its first "## x.y.z" heading)
  - REPO below              the repo identity

Generated (never edit by hand):
  - .claude-plugin/marketplace.json  Claude Code marketplace: the "backstage" bundle + one plugin per skill
  - .claude-plugin/plugin.json       Claude Code bundle plugin
  - .codex-plugin/plugin.json        Codex plugin
  - .cursor-plugin/plugin.json       Cursor plugin
  - gemini-extension.json            Gemini CLI extension
  - package.json                     pi package
  - skills/<name>/agents/openai.yaml display name and default prompt for OpenAI-compatible agents
  - the gallery between the skills markers in README.md
  - dist/<name>.zip with --zip       upload format for Claude.ai / Desktop

  python3 scripts/build.py          validate and regenerate
  python3 scripts/build.py --check  fail if generated files are out of date (CI)
  python3 scripts/build.py --zip    also build dist/*.zip
"""
import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / "skills"
README = ROOT / "README.md"
CHANGELOG = ROOT / "CHANGELOG.md"
DIST = ROOT / "dist"

REPO = {
    "name": "backstage",
    "display_name": "Backstage",
    "description": "No more boring parties. Your AI agent sets up the karaoke, the photo booth, the movie dubbing and a DJ mix with your friend's voice, all on your laptop. More skills coming soon.",
    "short_description": "No more boring parties",
    "author": {"name": "Mathieu Diaz", "url": "https://github.com/diazmath"},
    "repository": "https://github.com/diazmath/backstage",
    "license": "MIT",
    "keywords": ["party", "karaoke", "dubbing", "photo-booth", "dj", "music", "video", "local-first"],
}

NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
REQUIRED_META = ("version", "category", "tagline", "prompt")
ZIP_SKIP = {".DS_Store", "__pycache__", "node_modules", ".venv"}


def parse_frontmatter(text):
    """Flat `key: value` pairs plus one nested `metadata:` map (enough for SKILL.md)."""
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if not m:
        return None
    data, parent = {}, None
    for line in m.group(1).splitlines():
        if not line.strip():
            continue
        key, _, value = line.strip().partition(":")
        value = value.strip().strip('"').strip("'")
        if line.startswith((" ", "\t")) and parent:
            data[parent][key] = value
        elif value:
            data[key], parent = value, None
        else:
            data[key], parent = {}, key
    return data


def repo_version():
    m = re.search(r"^## (\d+\.\d+\.\d+)", CHANGELOG.read_text(encoding="utf-8"), re.M)
    if not m:
        sys.exit("CHANGELOG.md needs a first heading like '## 1.0.0'")
    return m.group(1)


def load_skills():
    skills, errors = [], []
    for skill_md in sorted(SKILLS.glob("*/SKILL.md")):
        folder = skill_md.parent
        fm = parse_frontmatter(skill_md.read_text(encoding="utf-8"))
        where = f"skills/{folder.name}"
        if fm is None:
            errors.append(f"{where}: SKILL.md has no frontmatter")
            continue
        name, desc, meta = fm.get("name", ""), fm.get("description", ""), fm.get("metadata") or {}
        if name != folder.name:
            errors.append(f"{where}: name '{name}' must match the folder name")
        if not NAME_RE.match(name) or len(name) > 64:
            errors.append(f"{where}: name must be lowercase-hyphen, max 64 chars")
        if not desc or len(desc) > 1024:
            errors.append(f"{where}: description is required, max 1024 chars")
        for key in REQUIRED_META:
            if not meta.get(key):
                errors.append(f"{where}: metadata.{key} is required")
        if not (folder / "README.md").exists():
            errors.append(f"{where}: README.md is missing")
        skills.append({"name": name, "description": desc, "meta": meta})
    return skills, errors


def to_json(data):
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def title(skill):
    return skill["name"].replace("-", " ").title()


def marketplace(skills, version):
    plugins = [{
        "name": REPO["name"],
        "source": "./",
        "description": f"Recommended: every Backstage skill in one plugin ({', '.join(s['name'] for s in skills)}).",
        "version": version,
        "license": REPO["license"],
        "keywords": REPO["keywords"],
    }]
    plugins += [{
        "name": s["name"],
        "source": "./",
        "strict": False,
        "skills": [f"./skills/{s['name']}"],
        "description": s["meta"]["tagline"],
        "version": s["meta"]["version"],
        "category": s["meta"]["category"],
        "license": REPO["license"],
    } for s in skills]
    return to_json({
        "$schema": "https://json.schemastore.org/claude-code-marketplace.json",
        "name": REPO["name"],
        "owner": REPO["author"],
        "metadata": {"description": REPO["description"], "version": version},
        "plugins": plugins,
    })


def base_manifest(version):
    return {
        "name": REPO["name"],
        "description": REPO["description"],
        "version": version,
        "author": REPO["author"],
        "homepage": REPO["repository"],
        "repository": REPO["repository"],
        "license": REPO["license"],
        "keywords": REPO["keywords"],
    }


def codex_manifest(skills, version):
    return to_json({**base_manifest(version), "skills": "./skills/", "interface": {
        "displayName": REPO["display_name"],
        "shortDescription": REPO["short_description"],
        "longDescription": REPO["description"],
        "developerName": REPO["author"]["name"],
        "category": "Creativity",
        "websiteURL": REPO["repository"],
        "defaultPrompt": [s["meta"]["prompt"] for s in skills],
    }})


def openai_yaml(skill):
    q = lambda s: json.dumps(s, ensure_ascii=False)  # JSON strings are valid YAML scalars
    return (
        "interface:\n"
        f"  display_name: {q(title(skill))}\n"
        f"  short_description: {q(skill['meta']['tagline'])}\n"
        f"  default_prompt: {q('Use $' + skill['name'] + ': ' + skill['meta']['prompt'])}\n"
    )


def readme(skills):
    text = README.read_text(encoding="utf-8")
    if skills:
        cells = []
        for s in skills:
            m, link = s["meta"], f"skills/{s['name']}"
            media = next((p for p in (m.get("demo", ""), f"media/{s['name']}/cover.png") if p and (ROOT / p).exists()), None)
            img = f'<a href="{link}"><img src="{media}" alt="{title(s)} demo" width="100%"></a><br>' if media else ""
            cells.append(f'<td width="50%" valign="top">{img}<a href="{link}"><b>{title(s)}</b></a><br>{m["tagline"]}<br><i>"{m["prompt"]}"</i></td>')
        rows = ["<tr>" + "".join(cells[i:i + 2]) + "</tr>" for i in range(0, len(cells), 2)]
        installs = [f"/plugin install {s['name']} --marketplace diazmath/backstage" for s in skills]
        gallery = "\n".join(["<table>", *rows, "</table>", "", "One skill only, in Claude Code:", "", "```", *installs, "```"])
    else:
        gallery = "_No skills published yet._"
    return re.sub(
        r"(<!-- skills:start -->\n).*?(\n<!-- skills:end -->)",
        lambda m: m.group(1) + gallery + m.group(2),
        text,
        flags=re.S,
    )


def outputs(skills, version):
    files = {
        ROOT / ".claude-plugin" / "marketplace.json": marketplace(skills, version),
        ROOT / ".claude-plugin" / "plugin.json": to_json(base_manifest(version)),
        ROOT / ".codex-plugin" / "plugin.json": codex_manifest(skills, version),
        ROOT / ".cursor-plugin" / "plugin.json": to_json({
            "$schema": "https://cursor.com/schemas/cursor-plugin/plugin.json",
            **base_manifest(version), "displayName": REPO["display_name"], "category": "productivity",
        }),
        ROOT / "gemini-extension.json": to_json({k: base_manifest(version)[k] for k in ("name", "version", "description")}),
        ROOT / "package.json": to_json({
            "name": REPO["name"], "private": True, "description": REPO["description"],
            "license": REPO["license"], "repository": "github:diazmath/backstage",
            "keywords": ["pi-package"], "pi": {"skills": ["./skills"]},
        }),
        README: readme(skills),
    }
    for s in skills:
        files[SKILLS / s["name"] / "agents" / "openai.yaml"] = openai_yaml(s)
    return files


def build_zips(skills):
    DIST.mkdir(exist_ok=True)
    for s in skills:
        folder = SKILLS / s["name"]
        with zipfile.ZipFile(DIST / f"{s['name']}.zip", "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(folder.rglob("*")):
                if f.is_file() and not ZIP_SKIP & set(f.parts):
                    z.write(f, Path(s["name"]) / f.relative_to(folder))
        print(f"dist/{s['name']}.zip")


def main():
    skills, errors = load_skills()
    if errors:
        print("\n".join(errors), file=sys.stderr)
        sys.exit(1)

    files = outputs(skills, repo_version())
    if "--check" in sys.argv:
        stale = [p.relative_to(ROOT) for p, c in files.items()
                 if not p.exists() or p.read_text(encoding="utf-8") != c]
        if stale:
            print(f"Out of date, run scripts/build.py: {', '.join(map(str, stale))}", file=sys.stderr)
            sys.exit(1)
    else:
        for path, content in files.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
    if "--zip" in sys.argv:
        build_zips(skills)
    print(f"{len(skills)} skill(s) OK")


if __name__ == "__main__":
    main()

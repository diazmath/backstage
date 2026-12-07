---
name: photobooth
description: Home photo booth. Builds and launches a local photo booth page for a party or a brand event. Guests pick a format (The Landscape, The Cover, The Cover XL, The Strip, The Print), smile for a countdown, keep the best take with a filter; every photo is saved in the event's album on this computer, with an album page and a fullscreen slideshow. The host gives it their own art direction: a party theme or mood ("80s disco", "tropical wedding"), a brand, their colours, fonts, logo, background picture or a party frame; the agent proposes the rest. A clean Studio style is the default. Use this skill whenever someone wants a photo booth, a "photomaton", a selfie corner, a party camera, a wedding or birthday photo station, a photo wall slideshow, or brand activation photos, even if they don't say "photo booth".
license: MIT
compatibility: Needs a local agent with a shell (Claude Code, Codex, Cursor, Gemini CLI), Python 3.8+ (standard library only), a webcam and Chrome or Edge. macOS, Windows, Linux.
metadata:
  version: "1.0.0"
  category: party
  tagline: Turn any laptop and webcam into a party photo booth with countdowns, strips and a live album.
  demo: media/photobooth/demo.gif
  prompt: Set up a photo booth for my party tonight
---

# Home photo booth

One local web page (`assets/booth/`) and one standard-library Python server (`scripts/booth.py`). Nothing to install besides Python 3.8+ and Chrome or Edge. It runs on macOS, Windows and Linux. Everything the guests see is in English.

`<skill>` below means this skill's folder.

## 1. Invite the host to make it theirs (always first)

Before building anything, open with one short message (with choices if your agent supports them) that invites the host to give the booth their own look:
- **Look**: "Studio style", the default clean white, black and cyan look; or "Your own art direction": a party theme or mood ("80s disco", "tropical wedding", "black tie"), a brand, their colours, their images (a logo or monogram, a background picture, a reference picture, a party frame), fonts. Any one of these is enough: you propose the rest.
- **Event name**: printed on the home screen and on every photo (e.g. "Housewarming party"). Free text.

If they skip the look, use the Studio style and ask only for the event name.

## 2. Your own art direction (only if asked)

1. **Collect the brief**: whatever they give (a mood in words, a brand name or website, colours, a logo, pictures, a font). Ask nothing more if one input is enough to start; fill the gaps yourself and show them in the mockup.
2. **Research only for a brand**: if they name a brand, look it up online (say so first; the booth itself never goes online): its site, logo and visual identity, main colours, background, typefaces, button shape and tone of voice. If the site can't be reached, ask for a logo or the colours. A mood or party theme needs no research: derive the palette, fonts and tone from it.
3. **Images** (optional): copy the host's files into `<event>/theme/images/` (PNG, JPG, WebP or SVG with a width and height) and reference them relatively in `theme.js`:
   - `logo`: their logo or monogram. It shows on the home screen and is printed small in a bottom corner of every photo, away from faces (on a small plate in the print colour on full-bleed formats).
   - `backgroundImage`: a picture behind the home and format screens, cropped to cover and veiled with `bg` (`backgroundScrim`, 0 to 1, default 0.8) so the text stays readable.
   - `frameOverlay`: a transparent PNG drawn over every saved photo, scaled to cover. Keep its middle clear so it never covers faces; one frame serves all formats (design it around 4:5: on wider or taller formats such as The Strip its edges are cropped).
   You can also make simple images yourself (a monogram, a pattern) if the host wants one and has none. A missing or broken image is left out and the booth keeps working.
4. **Fonts**: use only fonts you can bundle locally with an open licence (Google Fonts, OFL). Download the `.woff2` files into `<event>/theme/fonts/` from Fontsource, e.g. `https://cdn.jsdelivr.net/fontsource/fonts/<font-id>:vf@latest/latin-wght-normal.woff2` for a variable font, or `https://cdn.jsdelivr.net/fontsource/fonts/<font-id>@latest/latin-<weight>-normal.woff2` for one weight (`<font-id>` is the lowercase name with dashes, e.g. `space-grotesk`). This goes online: say so first. For a proprietary brand font, pick the closest open font and say so.
5. **Mockup first (required)**: before writing the theme file, show the host a mockup of their art direction: the Home screen and The Cover output, using the same layouts as the Studio style (for example a quick static HTML preview, or the colours, fonts, images and sample copy laid out side by side). Get their approval and apply their edits. Never build a themed booth from an unapproved mockup.
6. **Write the theme**: copy `<skill>/assets/themes/studio/theme.js` to `<event>/theme/theme.js` and change only the values: colours, `font`, `displayFont`, `displayWeight`, `displayTracking`, `radius`, `print`, the image keys, `headline`, `lead`, and the `countLines` and `headlines` written in the theme's tone (in English, short, at least 15 of each). Put the `@font-face` rules in `<event>/theme/fonts.css` using `url(fonts/<file>.woff2)`, and list that file in `fontCss: ["fonts.css"]`. `countLines` and `headlines` must be lists of non-empty strings.
7. **Keep it readable**: `accentInk` must be readable on `accent`, and `ink` on `bg` (also over the veiled background image). The booth has to be readable from a few steps away.
8. **Check the theme**: if Node.js is installed, run `node --check <event>/theme/theme.js` (a syntax error makes the booth silently fall back to the Studio style), then launch the booth and check that the colours, fonts and images show on the home screen and on a test photo.

## 3. Launch the booth

```bash
python3 <skill>/scripts/booth.py --event "<event name>" [--dir "<event folder>"] [--booth "Booth no. 1"] [--port 8780]
```

- **Event folder**: the default is `~/Photobooth/<event-slug>/`. It holds `event.json` (event name and booth label), the optional `theme/` folder (own art direction: `theme.js`, `fonts/`, `images/`; without it the Studio style is used) and `album/`. For your own art direction, use the folder where you wrote `theme/`.
- **Browser**: it opens `http://localhost:8780` itself. Use Chrome or Edge. The server listens on this computer only: nothing is reachable from the network.
- **Album**: every kept photo is saved as `album/001-cover-23h41.jpg`, `002-strip-23h45.jpg`… Numbering carries on from the photos already there.
- **Album page**: `http://localhost:8780/album` (also the "Album" link on the home screen) shows every kept photo, newest first, refreshed every 5 s; click one to see it big, ← → to browse, Download to save it. **Slideshow · S** plays every photo fullscreen (6 s each, new photos shown next; SPACE pause, ← → browse, Esc exit), for a TV or projector during the party.
- **Getting the photos to guests**: there is no QR code or upload; share the album folder after the party (e.g. a shared drive link).
- **Port busy** (another app on 8780): the booth refuses to start; use `--port 8781`.

Then tell the host, briefly:
- Press **F** for fullscreen, and **P** on the home screen for settings: camera, mirror, rotation, countdown durations, which formats are offered and the one selected at the start. With a single format offered, the format screen is skipped.
- Guests need only **SPACE**, the **arrows** and **Esc**. On the pick screen, **R** starts over; **N**, **Esc** or Discard throw the takes away after a second press.
- Unused screens return to the home screen after 90 s; the result screen returns after 12 s. Each group starts on the host's start format and the Natural filter.
- The look can be changed again anytime: ask for another mood, colours or images, then reload the page.
- **Ctrl+C** in the terminal stops the booth. The photos stay in the album folder.

## How the booth works (for changes)

- **`assets/booth/index.html`, `booth.css`**: the five screens (home, formats, countdown, choose, result), the "Developing…" screen and the settings dialog. All colours and fonts are CSS variables filled from `theme.js`; the optional background image sits behind the home and format screens under a veil of `bg`.
- **`assets/booth/booth.js`**: the camera (without a picture, the home camera panel says why: off, blocked for the site, blocked by the system, not found or busy, with short steps for the browser in use (Safari, Chrome, Edge, Firefox; plus the macOS privacy step on a Mac) and an "Enable the camera" / "Try again" button that SPACE also presses; `startCam`, `camReason`, `camSteps`, `camError`), live previews on the format cards, countdown with beeps and burst (3 shots for The Strip), filters (Natural, B&W, tuned for dark rooms with coloured LEDs), the composition of each format on a canvas, the optional logo and frame overlay on every output (`drawLogo`, `drawFrame`; a failed image is skipped), up to 3 takes, saving through `POST /api/photo` (on failure the takes stay on the pick screen) and the keyboard (held keys are ignored). Settings are kept in the browser (`localStorage`).
- **`assets/themes/studio/theme.js`**: the default theme and the model for your own art direction (colours, fonts, copy, images).
- **`scripts/booth.py`**: listens on 127.0.0.1 only; serves `/booth/*`, `/album` (`assets/booth/album.html`), `/photos/*` (the album files), `/api/photos`, `/theme/*` (the event theme with its fonts and images, falling back to the Studio theme), `/api/info` and `POST /api/photo` (JPEG only, from the booth page only).

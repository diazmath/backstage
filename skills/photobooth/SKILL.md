---
name: photobooth
description: Home photo booth. Builds and launches a local photo booth page for a party or a brand event. Guests pick a format (The Landscape, The Cover, The Cover XL, The Strip, The Print), smile for a countdown, keep the best take with a filter; every photo is saved in the event's album on this computer, with an album page and a fullscreen slideshow. The default look is Color field: one flat plane in the event's colour, big Inter type, a strict grid and square tiles; the host picks the event colour, or gives their own art direction (a party theme or mood like "80s disco" or "tropical wedding", a brand, their colours, fonts, logo, background picture or a party frame) and the agent proposes the rest. Use this skill whenever someone wants a photo booth, a "photomaton", a selfie corner, a party camera, a wedding or birthday photo station, a photo wall slideshow, or brand activation photos, even if they don't say "photo booth".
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

The default look is **Color field**: one flat plane in the event colour, heavy Inter type, a strict grid, square tiles and a black Start bar. The event colour is the main theme variable: it fills the plane on every guest screen, the selected format, the strip footer and The Cover's masthead. Text on it turns near-black or white by itself, whichever reads better.

Before building anything, open with one short message (with choices if your agent supports them) that asks for:
- **Event colour**: the one bright colour of the booth. Propose one from what you know about the party (ultramarine `#2F2AE8` is the default; tomato `#FF4B1F` for a summer party, court green `#00A65A` for a sports club, black `#0E0E0E` for a black-tie evening…). One colour is enough.
- **Or your own art direction**, if they want more than a colour: a party theme or mood ("80s disco", "tropical wedding"), a brand, their images (a logo or monogram, a background picture, a party frame), fonts. Any one of these is enough: you propose the rest.
- **Event name**: printed big on the home screen and on every photo (e.g. "Housewarming party"). Free text.

If they skip the look, keep ultramarine and ask only for the event name.

## 2. The event colour, or your own art direction

**Only a colour**: copy `<skill>/assets/themes/studio/theme.js` to `<event>/theme/theme.js` and change `eventColor` (any CSS colour). Leave `eventInk` empty: the booth picks near-black or white ink by contrast. No mockup is needed for a colour alone; show the host the home screen once the booth is running.

**Your own art direction**:
1. **Collect the brief**: whatever they give (a mood in words, a brand name or website, colours, a logo, pictures, a font). Ask nothing more if one input is enough to start; fill the gaps yourself and show them in the mockup. Start from the event colour: pick it first (the brand's main colour, or the mood's signature colour), then the rest of the palette around it.
2. **Research only for a brand**: if they name a brand, look it up online (say so first; the booth itself never goes online): its site, logo and visual identity, main colours, background, typefaces, button shape and tone of voice. If the site can't be reached, ask for a logo or the colours. A mood or party theme needs no research: derive the palette, fonts and tone from it.
3. **Images** (optional): copy the host's files into `<event>/theme/images/` (PNG, JPG, WebP or SVG with a width and height) and reference them relatively in `theme.js`:
   - `logo`: their logo or monogram. It shows at the top of the colour plane on the home screen and is printed small in a bottom corner of every photo, away from faces (on a small plate in the print colour on full-bleed formats). Make sure it reads on the event colour.
   - `backgroundImage`: a picture inside the colour plane of the home and format screens, cropped to cover and veiled with the event colour (`backgroundScrim`, 0 to 1, default 0.8) so the text stays readable.
   - `frameOverlay`: a transparent PNG drawn over every saved photo, scaled to cover. Keep its middle clear so it never covers faces; one frame serves all formats (design it around 4:5: on wider or taller formats such as The Strip its edges are cropped).
   You can also make simple images yourself (a monogram, a pattern) if the host wants one and has none. A missing or broken image is left out and the booth keeps working.
4. **Fonts**: Inter is bundled and is the default for everything. Use other fonts only if the art direction needs them, and only fonts you can bundle locally with an open licence (Google Fonts, OFL); a heavy grotesk such as Archivo Black for the event name is a good second face. Download the `.woff2` files into `<event>/theme/fonts/` from Fontsource, e.g. `https://cdn.jsdelivr.net/fontsource/fonts/<font-id>:vf@latest/latin-wght-normal.woff2` for a variable font, or `https://cdn.jsdelivr.net/fontsource/fonts/<font-id>@latest/latin-<weight>-normal.woff2` for one weight (`<font-id>` is the lowercase name with dashes, e.g. `archivo-black`). This goes online: say so first. For a proprietary brand font, pick the closest open font and say so.
5. **Mockup first (required)**: before writing the theme file, show the host a mockup of their art direction: the Home screen and The Cover output, using the same layouts as the default look (for example a quick static HTML preview, or the colours, fonts, images and sample copy laid out side by side). Get their approval and apply their edits. Never build a themed booth from an unapproved mockup.
6. **Write the theme**: copy `<skill>/assets/themes/studio/theme.js` to `<event>/theme/theme.js` and change only the values: `eventColor` first, then `eventInk` (leave empty for automatic), `eventCaps`, the other colours (`bg`, `ink`, `inkText`, `paper`, `muted`, `line`, `control`, `camera`), `radius`, `font`, `displayFont`, `displayWeight`, `displayTracking`, `print`, the image keys, `headline`, and the `countLines` and `headlines` written in the theme's tone (in English, short, at least 15 of each). Put the `@font-face` rules in `<event>/theme/fonts.css` using `url(fonts/<file>.woff2)`, and list that file in `fontCss: ["fonts.css"]`. `countLines` and `headlines` must be lists of non-empty strings. A dark theme works too: a dark `bg` with a light `ink` turns the black action bar light.
7. **Keep it readable**: `ink` on `bg` and `inkText` on `ink` need strong contrast; the event colour gets its own ink automatically. The booth has to be readable from a few steps away.
8. **Check the theme**: if Node.js is installed, run `node --check <event>/theme/theme.js` (a syntax error makes the booth silently fall back to the default look), then launch the booth and check that the colours, fonts and images show on the home screen and on a test photo.

## 3. Launch the booth

```bash
python3 <skill>/scripts/booth.py --event "<event name>" [--dir "<event folder>"] [--booth "Booth no. 1"] [--port 8780]
```

- **Event folder**: the default is `~/Photobooth/<event-slug>/`. It holds `event.json` (event name and booth label), the optional `theme/` folder (the event colour or an own art direction: `theme.js`, `fonts/`, `images/`; without it the default Color field look in ultramarine is used) and `album/`. For your own art direction, use the folder where you wrote `theme/`.
- **Browser**: it opens `http://localhost:8780` itself. Use Chrome or Edge. The server listens on this computer only: nothing is reachable from the network.
- **Album**: every kept photo is saved as `album/001-cover-23h41.jpg`, `002-strip-23h45.jpg`… Numbering carries on from the photos already there.
- **Album page**: `http://localhost:8780/album` (also the "Album" link on the home screen) shows every kept photo, newest first, refreshed every 5 s; click one to see it big, ← → to browse, Download to save it. **Slideshow · S** plays every photo fullscreen (6 s each, new photos shown next; SPACE pause, ← → browse, Esc exit), for a TV or projector during the party.
- **Getting the photos to guests**: there is no QR code or upload; share the album folder after the party (e.g. a shared drive link).
- **Port busy** (another app on 8780): the booth refuses to start; use `--port 8781`.

Then tell the host, briefly:
- Press **F** for fullscreen, and **P** on the home screen for settings: camera, mirror, rotation, countdown durations, which formats are offered and the one selected at the start. With a single format offered, the format screen is skipped.
- Guests need only **SPACE**, the **arrows** and **Esc** (on the home screen, ← → pick the format). On the pick screen, **R** starts over; **N**, **Esc** or Discard throw the takes away after a second press.
- Unused screens return to the home screen after 90 s; the result screen returns after 12 s. Each group starts on the host's start format and the Natural filter.
- The look can be changed again anytime: ask for another event colour, mood or images, then reload the page.
- **Ctrl+C** in the terminal stops the booth. The photos stay in the album folder.

## How the booth works (for changes)

- **`assets/booth/index.html`, `booth.css`**: the five screens (home, formats, countdown, choose, result), the "Developing…" screen and the settings dialog, in the Color field layout: a colour plane on the left (5 of 12 grid columns), the working side on the right with a top bar, 1 px rules and a black action bar with the SPACE key. The optional background image sits inside the plane of the home and format screens under a veil of the event colour.
- **`assets/booth/look.js`**: shared by the booth and the album page; copies `theme.js` into CSS variables and picks the ink on the event colour by contrast (`inkOn`), plus `--event-on-bg`, the event colour as text on the page or the ink when it is too pale.
- **`assets/booth/booth.js`**: the home tiles (← → or a click pick the format; the camera shows that format's frame clear and the rest veiled, `renderTiles`, `drawFramed`), the camera (without a picture, the home camera panel says why: off, blocked for the site, blocked by the system, not found or busy, with short steps for the browser in use (Safari, Chrome, Edge, Firefox; plus the macOS privacy step on a Mac) and an "Enable the camera" / "Try again" button that SPACE also presses; `startCam`, `camReason`, `camSteps`, `camError`), live previews on the format cards, countdown with beeps and burst (3 shots for The Strip), filters (Natural, B&W, tuned for dark rooms with coloured LEDs), the composition of each format on a canvas (the event colour fills The Strip's footer and the masthead band of The Cover and The Cover XL, `coverLike`, `composeStrip`), the optional logo and frame overlay on every output (`drawLogo`, `drawFrame`; a failed image is skipped), up to 3 takes, saving through `POST /api/photo` (on failure the takes stay on the pick screen) and the keyboard (held keys are ignored). Settings are kept in the browser (`localStorage`).
- **`assets/themes/studio/theme.js`**: the default theme (Color field, ultramarine) and the model for the event colour or your own art direction (colours, fonts, copy, images). Old theme files still work: `accent` stands for `eventColor` when `eventColor` is missing.
- **`scripts/booth.py`**: listens on 127.0.0.1 only; serves `/booth/*`, `/album` (`assets/booth/album.html`), `/photos/*` (the album files), `/api/photos`, `/theme/*` (the event theme with its fonts and images, falling back to the Color field theme), `/api/info` and `POST /api/photo` (JPEG only, from the booth page only).

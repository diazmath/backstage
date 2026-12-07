# Photobooth

> Turn any laptop and webcam into a party photo booth with countdowns, strips and a live album.

![Photo booth](../../media/photobooth/demo.gif)

## Try it

Install it in Claude Code with `/plugin install photobooth --marketplace diazmath/backstage`, or in any other agent with `npx skills add diazmath/backstage --skill photobooth` ([all options](../../docs/install.md)). Then say to your agent:

- "Set up a photo booth for my housewarming party tonight."
- "I need a selfie corner for our wedding, with photo strips and a slideshow on the TV."
- "Make a photo booth in our brand colours for the product launch, here's our website."

## What it does

1. Asks for the look (the clean Studio style or your own, see below) and the event name.
2. Starts a small local server and opens the booth page in Chrome or Edge.
3. Guests pick a format (The Landscape, The Cover, The Cover XL, The Strip, The Print), smile for a countdown with beeps, then keep their best take in Natural or B&W.
4. Every kept photo is saved as a JPEG in the event's album folder on your computer.
5. The album page shows every photo as it arrives, with a fullscreen slideshow for a TV or projector.

Guests only need the keyboard: SPACE, the arrows and Esc. The host presses P for settings (camera, mirror, rotation, countdown, formats) and F for fullscreen.

## Screenshots

<table>
  <tr>
    <td width="50%" valign="top"><a href="../../media/photobooth/screens/01-home.png"><img src="../../media/photobooth/screens/01-home.png" alt="Home screen with the live camera, in the default Studio style."></a><br><sub>Home screen with the live camera, in the default Studio style.</sub></td>
    <td width="50%" valign="top"><a href="../../media/photobooth/screens/02-formats.png"><img src="../../media/photobooth/screens/02-formats.png" alt="Choose a format, each card with a live preview."></a><br><sub>Choose a format, each card with a live preview.</sub></td>
  </tr>
  <tr>
    <td width="50%" valign="top"><a href="../../media/photobooth/screens/03-countdown.png"><img src="../../media/photobooth/screens/03-countdown.png" alt="The countdown, with beeps and a new line each time."></a><br><sub>The countdown, with beeps and a new line each time.</sub></td>
    <td width="50%" valign="top"><a href="../../media/photobooth/screens/04-pick.png"><img src="../../media/photobooth/screens/04-pick.png" alt="Up to three takes: keep the best one, in Natural or B&amp;W."></a><br><sub>Up to three takes: keep the best one, in Natural or B&amp;W.</sub></td>
  </tr>
  <tr>
    <td width="50%" valign="top"><a href="../../media/photobooth/screens/05-cover.png"><img src="../../media/photobooth/screens/05-cover.png" alt="The finished print: The Cover, with a random headline."></a><br><sub>The finished print: The Cover, with a random headline.</sub></td>
    <td width="50%" valign="top"><a href="../../media/photobooth/screens/06-strip.png"><img src="../../media/photobooth/screens/06-strip.png" alt="The finished print: The Strip, three poses in a row."></a><br><sub>The finished print: The Strip, three poses in a row.</sub></td>
  </tr>
  <tr>
    <td width="50%" valign="top"><a href="../../media/photobooth/screens/07-album.png"><img src="../../media/photobooth/screens/07-album.png" alt="The album page, newest first, with a fullscreen slideshow."></a><br><sub>The album page, newest first, with a fullscreen slideshow.</sub></td>
    <td width="50%" valign="top"><a href="../../media/photobooth/screens/08-disco-home.png"><img src="../../media/photobooth/screens/08-disco-home.png" alt="Your own art direction: an 80s disco theme with its own font, logo and background."></a><br><sub>Your own art direction: an 80s disco theme with its own font, logo and background.</sub></td>
  </tr>
  <tr>
    <td width="50%" valign="top"><a href="../../media/photobooth/screens/09-disco-cover.png"><img src="../../media/photobooth/screens/09-disco-cover.png" alt="The same theme on a print, with the logo and a party frame."></a><br><sub>The same theme on a print, with the logo and a party frame.</sub></td>
    <td width="50%" valign="top"><a href="../../media/photobooth/screens/10-no-camera.png"><img src="../../media/photobooth/screens/10-no-camera.png" alt="No camera yet: the booth says why and offers one button to fix it."></a><br><sub>No camera yet: the booth says why and offers one button to fix it.</sub></td>
  </tr>
</table>

## Make it yours

Give the agent one thing, such as a mood, a brand, colours, a logo or a picture, and it proposes the rest, shows you a mockup, and builds the booth once you approve. Your logo appears on the home screen and small on every photo; a background picture can sit behind the home and format screens; a transparent party frame can go over every photo. You can change the look again anytime.

- "Make the photo booth 80s disco with neon pink."
- "Use our wedding colours, sage and ivory, and this monogram as the logo."
- "Tropical birthday: put this beach photo behind the home screen and this frame over every photo."

## Requirements

| | |
|---|---|
| Agents | Claude Code, Codex, Cursor, Gemini CLI (needs a shell) |
| Systems | macOS, Windows, Linux |
| Hardware | A webcam (built-in or USB) and a screen guests can see |
| Software | Python 3.8+ (standard library only), Chrome or Edge |
| Installed on first run | Nothing |

## Privacy

Everything stays on your computer. The server listens on `127.0.0.1` only, so nothing is reachable from the network, and photos are only written to the album folder (by default `~/Photobooth/<event>/album/`). The only time the agent goes online is for your own art direction: to research a brand you name or to download open-licence fonts, and it tells you first. Your images are copied into the event folder and never uploaded.

The bundled Inter font is under the SIL Open Font License (`assets/booth/fonts/OFL.txt`).

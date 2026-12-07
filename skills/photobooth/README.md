# Photobooth

> Turn any laptop and webcam into a party photo booth with countdowns, strips and a live album.

![Photo booth](../../media/photobooth/demo.gif)

## Try it

Install it in Claude Code with `/plugin install photobooth --marketplace diazmath/backstage`, or in any other agent with `npx skills add diazmath/backstage --skill photobooth` ([all options](../../docs/install.md)). Then say to your agent:

- "Set up a photo booth for my housewarming party tonight."
- "I need a selfie corner for our wedding, with photo strips and a slideshow on the TV."
- "Make a photo booth in our brand colours for the product launch, here's our website."

## What it does

1. Asks for the event colour (or your own art direction, see below) and the event name.
2. Starts a small local server and opens the booth page in Chrome or Edge.
3. Guests pick a format (The Landscape, The Cover, The Cover XL, The Strip, The Print), smile for a countdown with beeps and a flash, then keep their best take in Natural or B&W.
4. Every kept photo is saved as a JPEG in the event's album folder on your computer.
5. The album page shows every photo as it arrives, with a fullscreen slideshow for a TV or projector.

By default the booth uses the Color field look. Each screen is a flat plane in your event colour next to the camera, with big Inter type on a strict grid, square tiles and a black Start bar. The strip footer and the cover masthead are printed in the same colour. Text on the colour switches between black and white, whichever reads better.

Guests only need the keyboard: SPACE, the arrows and Esc. The host presses P for settings (camera, mirror, rotation, countdown, formats) and F for fullscreen.

## Screenshots

<table>
  <tr>
    <td width="50%" valign="top"><a href="../../media/photobooth/screens/01-home.png"><img src="../../media/photobooth/screens/01-home.png" alt="Home screen in the default Color field look: the event colour plane, the live camera framed for the chosen format, and the format tiles."></a><br><sub>Home screen in the default Color field look: the event colour plane, the live camera framed for the chosen format, and the format tiles.</sub></td>
    <td width="50%" valign="top"><a href="../../media/photobooth/screens/02-formats.png"><img src="../../media/photobooth/screens/02-formats.png" alt="Choose a format, each card with a live preview."></a><br><sub>Choose a format, each card with a live preview.</sub></td>
  </tr>
  <tr>
    <td width="50%" valign="top"><a href="../../media/photobooth/screens/03-countdown.png"><img src="../../media/photobooth/screens/03-countdown.png" alt="The countdown: a giant number in the colour plane, beeps and a new line each time."></a><br><sub>The countdown: a giant number in the colour plane, beeps and a new line each time.</sub></td>
    <td width="50%" valign="top"><a href="../../media/photobooth/screens/04-pick.png"><img src="../../media/photobooth/screens/04-pick.png" alt="Up to three takes: keep the best one, in Natural or B&amp;W."></a><br><sub>Up to three takes: keep the best one, in Natural or B&amp;W.</sub></td>
  </tr>
  <tr>
    <td width="50%" valign="top"><a href="../../media/photobooth/screens/05-cover.png"><img src="../../media/photobooth/screens/05-cover.png" alt="The finished print: The Cover, with the event colour masthead and a random headline."></a><br><sub>The finished print: The Cover, with the event colour masthead and a random headline.</sub></td>
    <td width="50%" valign="top"><a href="../../media/photobooth/screens/06-strip.png"><img src="../../media/photobooth/screens/06-strip.png" alt="The finished print: The Strip, three poses and a footer in the event colour."></a><br><sub>The finished print: The Strip, three poses and a footer in the event colour.</sub></td>
  </tr>
  <tr>
    <td width="50%" valign="top"><a href="../../media/photobooth/screens/07-album.png"><img src="../../media/photobooth/screens/07-album.png" alt="The album page, newest first, with a fullscreen slideshow."></a><br><sub>The album page, newest first, with a fullscreen slideshow.</sub></td>
    <td width="50%" valign="top"><a href="../../media/photobooth/screens/08-disco-home.png"><img src="../../media/photobooth/screens/08-disco-home.png" alt="Your own art direction: an 80s disco theme with its own colour, font, logo and background."></a><br><sub>Your own art direction: an 80s disco theme with its own colour, font, logo and background.</sub></td>
  </tr>
  <tr>
    <td width="50%" valign="top"><a href="../../media/photobooth/screens/09-disco-cover.png"><img src="../../media/photobooth/screens/09-disco-cover.png" alt="The same theme on a print, with the logo and a party frame."></a><br><sub>The same theme on a print, with the logo and a party frame.</sub></td>
    <td width="50%" valign="top"><a href="../../media/photobooth/screens/10-no-camera.png"><img src="../../media/photobooth/screens/10-no-camera.png" alt="No camera yet: the booth says why and offers one button to fix it."></a><br><sub>No camera yet: the booth says why and offers one button to fix it.</sub></td>
  </tr>
</table>

## Make it yours

The quickest change is the event colour. Name one ("tomato red", "our club green", "black for a black-tie night") and the booth and every print use it. To go further, give the agent a mood, a brand, colours, a logo or a picture. It proposes the rest, shows you a mockup and builds the booth once you approve. Your logo goes on the colour plane and small on every photo, a background picture can fill the colour plane, and a transparent party frame can go over every photo. Open-licence fonts can replace Inter. You can change the look again at any time.

- "Make the photo booth tomato red for our summer party."
- "Make the photo booth 80s disco with neon pink."
- "Use our wedding colours, sage and ivory, and this monogram as the logo."
- "Tropical birthday: put this beach photo on the home screen and this frame over every photo."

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

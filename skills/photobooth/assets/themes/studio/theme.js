// Color field: the default look. One flat plane in the event colour, heavy Inter, a strict grid,
// square corners and a black action bar. The event colour is the main variable: it fills the plane on the
// guest screens, the selected tile, the strip footer and The Cover's masthead, and nothing else.
// Your own art direction (a mood, a party theme or a brand) is a copy of this file in
// <event>/theme/theme.js with other values, plus optional fonts and images next to it.
window.THEME = {
  name: "Color field",
  // the event colour: the one bright colour of the booth (default ultramarine)
  eventColor: "#2F2AE8",
  eventInk: "",           // text on the event colour; "" = near-black or white, picked by contrast
  eventCaps: true,        // the event name in capitals on the plane and the photos
  // the rest of the palette
  bg: "#FFFFFF",          // paper: screens and tiles
  ink: "#0E0E0E",         // text, 1 px rules and the black action bar
  inkText: "#FFFFFF",     // text on the action bar
  paper: "#EDEDED",       // fog: quiet fills behind pictures and the slideshow
  muted: "#5C5C5C",       // secondary text
  line: "#0E0E0E",        // grid rules
  control: "#0E0E0E",     // outline of inputs and key tags
  camera: "#1A1920",      // behind the camera picture
  radius: 0,              // corners of pictures, tiles and buttons, px (0 = square)
  // fonts: CSS files listed in fontCss are loaded from the theme folder (e.g. ["fonts.css"]).
  // Inter is bundled. A second face for the event name is an option, not the default
  // (e.g. displayFont "Archivo Black" with displayWeight 400, bundled in <event>/theme/fonts/).
  font: "Inter",
  displayFont: "Inter",
  displayWeight: 800,
  displayTracking: -0.065, // em
  fontCss: [],
  // images (optional): files in <event>/theme/images/, referenced relatively, e.g. "images/logo.png".
  // PNG, JPG, WebP or SVG (give an SVG a width and height). An image that is missing or fails to load is left out.
  logo: "",              // top of the colour plane, and printed small on every photo (bottom corner, away from faces)
  backgroundImage: "",   // inside the colour plane of the home and format screens, cropped to cover, under a veil of the event colour
  backgroundScrim: 0.8,  // how much of the event colour veils the background image, 0 to 1 (higher = more readable)
  frameOverlay: "",      // transparent PNG drawn over every saved photo, scaled to cover (keep the middle clear)
  // printed photos (the event colour fills the strip footer and The Cover's masthead)
  print: {
    bg: "#FFFFFF",        // strip and print paper
    text: "#0E0E0E",
    muted: "#5C5C5C",
    masthead: "",         // big title on The Cover; "" = the event name
  },
  // copy
  headline: "Get in the frame.",
  countLines: [
    "Look at the lens, not the screen.", "Nobody blink.", "Freeze.", "Everyone in the frame.",
    "Last chance to fix your hair.", "Smiling is optional.", "Act natural.", "Eyes open, it helps.",
    "The light is good. Use it.", "Pretend you're photogenic.", "The camera doesn't lie. Sorry.",
    "Breathe. It's just a photo. Forever.", "Which is your good side again?", "Don't force it, it shows.",
    "Blurry is not a style.", "A little dignity. Just a little.", "Stop touching your hair, it's too late.",
    "This one goes to the group chat.", "Natural, not frozen.", "It's going in the album. Own it.",
    "Smile, you have no choice.", "The camera has seen worse. Not much worse.",
  ],
  headlines: [
    "They were there.", "Special edition.", "Several witnesses, no proof.", "Nobody was ready.",
    "Icons confirmed.", "The main characters of the night.", "These looks did damage.",
    "The guest list in one shot.", "Charisma at an illegal level.", "The red carpet was the floor.",
    "Reported for excessive glamour.", "The last one before the next one.", "Everyone is talking about it.",
    "Glow certified.", "Too chic for a Tuesday.", "Rumour confirmed.",
  ],
};

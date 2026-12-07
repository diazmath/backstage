// Studio style: the default look (white, Inter, black, one cyan).
// Your own art direction (a mood, a party theme or a brand) is a copy of this file in
// <event>/theme/theme.js with other values, plus optional fonts and images next to it.
window.THEME = {
  name: "Studio",
  // UI colours
  bg: "#FFFFFF",          // screens and cards
  ink: "#0A0A0A",         // text and main buttons
  inkText: "#FFFFFF",     // text on main buttons
  paper: "#F4F4F0",       // quiet fills and status pills
  muted: "#4a4a46",       // secondary text
  line: "#e6e6e0",        // hairlines, card outlines
  control: "#dcdcd6",     // outline of secondary buttons
  accent: "#00E0FF",      // the only bright colour: live, countdown, progress, kept shot
  accentInk: "#0A0A0A",   // text on the accent
  camera: "#2a2a28",      // behind the camera picture
  radius: 18,             // picture corners, px
  // fonts: CSS files listed in fontCss are loaded from the theme folder (e.g. ["fonts.css"])
  font: "Inter",
  displayFont: "Inter",
  displayWeight: 600,
  displayTracking: -0.044, // em
  fontCss: [],
  // images (optional): files in <event>/theme/images/, referenced relatively, e.g. "images/logo.png".
  // PNG, JPG, WebP or SVG (give an SVG a width and height). An image that is missing or fails to load is left out.
  logo: "",              // home screen, and printed small on every photo (bottom corner, away from faces)
  backgroundImage: "",   // behind the home and format screens, cropped to cover, under a veil of `bg`
  backgroundScrim: 0.8,  // how much of `bg` veils the background image, 0 to 1 (higher = more readable)
  frameOverlay: "",      // transparent PNG drawn over every saved photo, scaled to cover (keep the middle clear)
  // printed photos
  print: {
    bg: "#FFFFFF",        // strip and print border
    text: "#0A0A0A",
    muted: "#4a4a46",
    masthead: "PHOTO BOOTH", // big title on The Cover; "" = the event name in capitals
  },
  // copy
  headline: "Get in the frame.",
  lead: "Pick a format, smile for the countdown, keep the best one. Every photo goes into the party album.",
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

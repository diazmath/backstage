"use strict";
/* Shared by the booth page and the album page: turns window.THEME (theme.js) into CSS variables.
   The event colour is the main variable. The ink written on it (near-black or white) is picked by contrast,
   unless the theme sets eventInk, so text stays readable on any event colour. */
(function () {
  const T = window.THEME || {};
  const probe = document.createElement("canvas").getContext("2d");
  // any CSS colour → [r, g, b] (0-255), or null if the browser can't read it
  function rgb(c) {
    if (typeof c !== "string" || !c.trim()) return null;
    probe.fillStyle = "#010203"; probe.fillStyle = c.trim();
    const v = probe.fillStyle;
    if (v === "#010203" && c.trim().toLowerCase() !== "#010203") return null;
    if (v[0] === "#") return [1, 3, 5].map((i) => parseInt(v.slice(i, i + 2), 16));
    const m = v.match(/[\d.]+/g); return m ? m.slice(0, 3).map(Number) : null;
  }
  const lum = (c) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]); };
  const contrast = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
  const DARK = "#0E0E0E", LIGHT = "#FFFFFF";
  // the ink (near-black or white) that reads best on a colour
  function inkOn(color) { const c = rgb(color); if (!c) return LIGHT; return contrast(c, rgb(DARK)) >= contrast(c, rgb(LIGHT)) ? DARK : LIGHT; }

  const event = rgb(T.eventColor) ? T.eventColor : rgb(T.accent) ? T.accent : "#2F2AE8";
  const eventInk = rgb(T.eventInk) ? T.eventInk : inkOn(event);
  const bg = rgb(T.bg) ? T.bg : "#FFFFFF", ink = rgb(T.ink) ? T.ink : DARK;
  // the event colour as a mark or a word on the page: the ink instead when it is too pale to read there
  const eventOnBg = contrast(rgb(event), rgb(bg)) >= 3 ? event : ink;

  const r = document.documentElement.style, set = (k, v) => { if (v !== undefined && v !== null && v !== "") r.setProperty(k, v); };
  set("--bg", bg); set("--ink", ink); set("--ink-text", T.inkText); set("--fog", T.paper); set("--muted", T.muted);
  set("--line", T.line); set("--control", T.control); set("--camera", T.camera);
  set("--event", event); set("--event-ink", eventInk); set("--event-on-bg", eventOnBg);
  set("--radius", (Number(T.radius) || 0) + "px");
  set("--font", T.font ? '"' + T.font + '"' : null); set("--display", T.displayFont ? '"' + T.displayFont + '"' : null);
  set("--dw", T.displayWeight); set("--dt", T.displayTracking !== undefined ? T.displayTracking + "em" : null);
  (T.fontCss || []).forEach((f) => { const l = document.createElement("link"); l.rel = "stylesheet"; l.href = "/theme/" + f; document.head.appendChild(l); });

  window.LOOK = {
    event, eventInk, eventOnBg, inkOn,
    // the event name in capitals unless the theme says eventCaps: false
    caps: (s) => (T.eventCaps === false ? String(s) : String(s).toLocaleUpperCase("en")),
  };
})();

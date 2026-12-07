#!/usr/bin/env python3
"""Photo booth server: serves the booth page on http://localhost:<port> and saves kept photos in
<event folder>/album/. It listens on this computer only: nothing is reachable from the network.

Standard library only; Python 3.8+ on macOS, Windows and Linux.

    python3 booth.py --event "Housewarming party" [--dir <event folder>] [--port 8780] [--booth "Booth no. 1"] [--no-open]

The event folder (default ~/Photobooth/<event-slug>) holds:
    event.json   event name and booth label (written on first launch, edited by hand afterwards)
    theme/       optional own art direction: theme.js, its fonts and images/ (logo, background, frame);
                 without it the default Color field look is used
    album/       every kept photo, numbered 001-cover-23h41.jpg, 002-strip-23h45.jpg…
"""
import argparse
import json
import mimetypes
import re
import socket
import sys
import threading
import time
import unicodedata
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs, unquote

SKILL = Path(__file__).resolve().parent.parent
BOOTH = SKILL / "assets" / "booth"
DEFAULT_THEME = SKILL / "assets" / "themes" / "studio"
MAX_PHOTO = 40 * 1024 * 1024
FORMATS = {"landscape", "cover", "coverxl", "strip", "print"}
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("font/woff", ".woff")
mimetypes.add_type("text/javascript", ".js")
# theme images (logo, background, frame overlay); some systems lack these in their mime table
for _type, _ext in (("image/png", ".png"), ("image/jpeg", ".jpg"), ("image/jpeg", ".jpeg"), ("image/webp", ".webp"), ("image/svg+xml", ".svg")):
    mimetypes.add_type(_type, _ext)


def slug(text):
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")
    return s or "photobooth-" + time.strftime("%Y-%m-%d")


def inside(base, rel):
    """File `rel` under `base`, or None if it escapes it, is invalid or does not exist."""
    try:
        p = (base / unquote(rel)).resolve()
        p.relative_to(base.resolve())
        return p if p.is_file() else None
    except (ValueError, OSError):
        return None


def next_number(album):
    nums = [int(m.group(1)) for f in album.glob("*.jpg") for m in [re.match(r"(\d+)-", f.name)] if m]
    return max(nums, default=0) + 1


def photo_list(album):
    """Kept photos, newest first: file name, number, format and time from the name."""
    out = []
    for f in album.glob("*.jpg"):
        m = re.match(r"(\d+)-([a-z]+)-(\d\dh\d\d)\.jpg$", f.name)
        if m:
            out.append({"file": f.name, "num": int(m.group(1)), "format": m.group(2), "time": m.group(3)})
    return sorted(out, key=lambda p: -p["num"])


def make_handler(event_dir, port):
    album = event_dir / "album"
    theme = event_dir / "theme"
    lock = threading.Lock()
    origins = {f"http://localhost:{port}", f"http://127.0.0.1:{port}"}

    def config():
        try:
            return json.loads((event_dir / "event.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def send(self, code, body, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def json(self, code, obj):
            self.send(code, json.dumps(obj).encode(), "application/json")

        def file(self, path):
            if not path:
                return self.send(404, b"Not found", "text/plain")
            ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            self.send(200, path.read_bytes(), ctype)

        def do_GET(self):
            path = urlparse(self.path).path
            if path in ("/", "/index.html"):
                return self.file(BOOTH / "index.html")
            if path in ("/album", "/album/"):
                return self.file(BOOTH / "album.html")
            if path.startswith("/photos/"):
                return self.file(inside(album, path[len("/photos/"):]))
            if path == "/api/photos":
                return self.json(200, {"event": config().get("event", ""), "photos": photo_list(album)})
            if path.startswith("/booth/"):
                return self.file(inside(BOOTH, path[len("/booth/"):]))
            if path.startswith("/theme/"):
                rel = path[len("/theme/"):]
                found = inside(theme, rel) if (theme / "theme.js").is_file() else None
                return self.file(found or inside(DEFAULT_THEME, rel) or inside(BOOTH, rel))
            if path == "/api/info":
                cfg = config()
                return self.json(200, {"event": cfg.get("event", ""), "booth": cfg.get("booth", ""), "next": next_number(album)})
            self.send(404, b"Not found", "text/plain")

        def do_POST(self):
            u = urlparse(self.path)
            if u.path != "/api/photo":
                return self.json(404, {"error": "not found"})
            # only the booth page itself may save: another site open in the browser cannot
            origin = self.headers.get("Origin")
            if origin and origin not in origins:
                return self.json(403, {"error": "forbidden"})
            if self.headers.get("Content-Type", "").split(";")[0].strip() != "image/jpeg":
                return self.json(415, {"error": "expected a JPEG"})
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return self.json(400, {"error": "bad length"})
            if not 0 < n <= MAX_PHOTO:
                return self.json(400, {"error": "empty or too large"})
            data = self.rfile.read(n)
            if len(data) != n or data[:3] != b"\xff\xd8\xff":
                return self.json(400, {"error": "incomplete or not a JPEG"})
            fmt = parse_qs(u.query).get("format", ["photo"])[0]
            fmt = fmt if fmt in FORMATS else "photo"
            try:
                with lock:
                    album.mkdir(parents=True, exist_ok=True)
                    num = next_number(album)
                    name = f"{num:03d}-{fmt}-{time.strftime('%Hh%M')}.jpg"
                    (album / name).write_bytes(data)
            except OSError as e:
                print(f"  could not save: {e}", flush=True)
                return self.json(507, {"error": "the album folder is full or not writable"})
            print(f"  saved {name}", flush=True)
            self.json(200, {"num": num, "file": name})

    return Handler


class Server(ThreadingHTTPServer):
    request_queue_size = 64
    daemon_threads = True


def main():
    # a console that cannot print an emoji or "·" (Windows, piped output) must not stop the booth
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="Local photo booth")
    ap.add_argument("--event", help="event name shown on the booth and the photos")
    ap.add_argument("--dir", help="event folder (default ~/Photobooth/<event-slug>)")
    ap.add_argument("--booth", help='label next to the date on the home screen, e.g. "Booth no. 1"')
    ap.add_argument("--port", type=int, default=8780)
    ap.add_argument("--no-open", action="store_true", help="do not open the browser")
    a = ap.parse_args()
    if not a.event and not a.dir:
        ap.error("give --event or --dir")

    # another local app may already hold the port
    with socket.socket() as probe:
        probe.settimeout(0.3)
        if probe.connect_ex(("127.0.0.1", a.port)) == 0:
            sys.exit(f"Port {a.port} is already used by another app. Try --port {a.port + 1}.")

    event_dir = Path(a.dir).expanduser() if a.dir else Path.home() / "Photobooth" / slug(a.event)
    event_dir.mkdir(parents=True, exist_ok=True)
    (event_dir / "album").mkdir(exist_ok=True)
    cfg_path = event_dir / "event.json"
    try:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cfg = {}
    if a.event:
        cfg["event"] = a.event
    if a.booth is not None:
        cfg["booth"] = a.booth
    cfg.setdefault("event", event_dir.name)
    cfg.setdefault("booth", "")
    cfg_path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    try:
        server = Server(("127.0.0.1", a.port), make_handler(event_dir, a.port))
    except OSError as e:
        sys.exit(f"Port {a.port} is busy ({e}). Try --port {a.port + 1}.")
    url = f"http://localhost:{a.port}"
    theme = "own art direction (theme/theme.js)" if (event_dir / "theme" / "theme.js").is_file() else "Color field (default look)"
    print(f"Photo booth for {cfg['event']!r} · {theme}")
    print(f"  booth page:  {url}")
    print(f"  album page:  {url}/album")
    print(f"  album:       {event_dir / 'album'}")
    print("Ctrl+C to stop.", flush=True)
    if not a.no_open:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()

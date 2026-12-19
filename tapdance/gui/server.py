"""Local web GUI: a tiny HTTP server that hands the scripts and the audio to the
browser page in ``static/`` (canvas player with seeking, slow motion, loops).

Only binds to 127.0.0.1. Endpoints:

    /                      the player page (static/index.html, app.js, style.css)
    /api/library           the songs on offer (here: the one song of this session)
    /api/session           song title, available levels, action styles
    /api/script?level=X    the tap script of a level
    /audio                 the song (served with Range support, so seeking works)

The Android TV app serves the same endpoints from its song folders, with a
``song=<id>`` parameter; this server has a single song and ignores it.
"""

from __future__ import annotations

import json
import mimetypes
import re
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .. import script as script_io
from ..notation import LEVEL_NAMES, actions_table

STATIC = Path(__file__).parent / "static"
LEVEL_ORDER = list(LEVEL_NAMES.values())


class Session:
    def __init__(self, audio: Path, scripts: dict[str, Path], title: str, initial: str):
        self.audio = audio
        self.scripts = dict(sorted(scripts.items(), key=lambda kv: LEVEL_ORDER.index(kv[0])
                                   if kv[0] in LEVEL_ORDER else 99))
        self.title = title
        self.initial = initial if initial in scripts else next(iter(self.scripts))

    def library(self) -> dict:
        sc = script_io.load(self.scripts[self.initial])
        return {
            "songs": [{"id": "0", "title": self.title, "levels": list(self.scripts),
                       "tempo": sc["song"]["tempo"], "duration": sc["song"]["duration"]}],
            "folders": [str(self.scripts[self.initial].parent)],
            "canPick": False,
            "picked": 0,
        }

    def info(self) -> dict:
        return {
            "title": self.title,
            "levels": list(self.scripts),
            "initial": self.initial,
            "actions": actions_table(),  # for scripts made before they carried their notation
        }


def find_scripts(any_script: Path) -> dict[str, Path]:
    """All level scripts of the same song next to ``any_script``."""
    m = re.match(r"^(.*)\.(\w+)\.tap\.json$", any_script.name)
    if not m:
        return {script_io.load(any_script)["level"]: any_script}
    stem = m.group(1)
    out = {}
    for p in any_script.parent.glob(f"{stem}.*.tap.json"):
        lvl = p.name[len(stem) + 1:-len(".tap.json")]
        out[lvl] = p
    return out


def audio_for(script_path: Path) -> Path:
    """Locate the song a script was made from (stored path, or next to the script)."""
    stored = Path(script_io.load(script_path)["song"]["file"])
    cands = [stored, script_path.parent / stored.name, script_path.parent / stored,
             script_path.parent.parent / stored, Path.cwd() / stored]
    for cand in cands:
        if cand.exists():
            return cand
    raise FileNotFoundError(f"audio of {script_path.name} not found (looked for {stored})")


def make_handler(session: Session):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):  # quiet
            pass

        def _send(self, body: bytes, ctype: str, status=HTTPStatus.OK, extra: dict | None = None):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, obj):
            self._send(json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            url = urlparse(self.path)
            path = url.path
            if path == "/api/library":
                return self._json(session.library())
            if path == "/api/session":
                return self._json(session.info())
            if path == "/api/script":
                lvl = parse_qs(url.query).get("level", [session.initial])[0]
                p = session.scripts.get(lvl)
                if not p:
                    return self._send(b"unknown level", "text/plain", HTTPStatus.NOT_FOUND)
                return self._json(script_io.load(p))
            if path == "/audio":
                return self._audio()
            name = "index.html" if path in ("/", "") else path.lstrip("/")
            f = (STATIC / name).resolve()
            if STATIC.resolve() not in f.parents or not f.is_file():
                return self._send(b"not found", "text/plain", HTTPStatus.NOT_FOUND)
            ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype.endswith("javascript"):
                ctype += "; charset=utf-8"
            return self._send(f.read_bytes(), ctype)

        def _audio(self):
            f = session.audio
            size = f.stat().st_size
            ctype = mimetypes.guess_type(f.name)[0] or "audio/wav"
            rng = self.headers.get("Range")
            m = re.match(r"bytes=(\d*)-(\d*)", rng or "")
            if not m:
                return self._send(f.read_bytes(), ctype, extra={"Accept-Ranges": "bytes"})
            start = int(m.group(1)) if m.group(1) else max(0, size - int(m.group(2) or 0))
            end = int(m.group(2)) if m.group(1) and m.group(2) else size - 1
            end = min(end, size - 1)
            if start > end:
                return self._send(b"", ctype, HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE,
                                  {"Content-Range": f"bytes */{size}"})
            with open(f, "rb") as fh:
                fh.seek(start)
                body = fh.read(end - start + 1)
            return self._send(body, ctype, HTTPStatus.PARTIAL_CONTENT,
                              {"Accept-Ranges": "bytes", "Content-Range": f"bytes {start}-{end}/{size}"})

    return Handler


def serve(session: Session, port: int = 8765, open_browser: bool = True) -> None:
    try:
        httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(session))
    except OSError:
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(session))  # port busy: any free one
    url = f"http://127.0.0.1:{httpd.server_address[1]}/"
    print(f"[gui] {session.title}: levels {', '.join(session.scripts)}")
    print(f"[gui] open {url}   (Ctrl+C to stop)")
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[gui] stopped")
    finally:
        httpd.server_close()

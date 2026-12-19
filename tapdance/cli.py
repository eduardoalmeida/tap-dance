"""Command line interface.

    tapdance choreograph SONG [--level beginner|intermediate|advanced|all] [-o DIR]
    tapdance render SONG SCRIPT.json [-o OUT.mp4] [--start S --duration D]
    tapdance make SONG [--level ...]          # both parts in one go
    tapdance gui SONG|SCRIPT.json             # interactive player in the browser

SONG can be a local audio file or a YouTube URL (best audio is downloaded once).
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from . import script as script_io
from .choreographer import MusicAnalysis, analyze, choreograph, to_markdown
from .source import is_url
from .source import resolve as resolve_song
from .notation import LEVEL_NAMES

LEVEL_CHOICES = list(LEVEL_NAMES.values()) + ["all"]


def _levels(arg: str) -> list[str]:
    return list(LEVEL_NAMES.values()) if arg == "all" else [arg]


def _analysis(song: Path, out_dir: Path, reuse: bool = True) -> MusicAnalysis:
    cache = out_dir / f"{song.stem}.analysis.json"
    if reuse and cache.exists() and cache.stat().st_mtime >= song.stat().st_mtime:
        print(f"[listen] using cached analysis {cache}")
        return MusicAnalysis.from_dict(json.loads(cache.read_text(encoding="utf-8")))
    print(f"[listen] analysing {song.name} ...")
    t0 = time.time()
    music = analyze(song, verbose=True)
    cache.write_text(json.dumps(music.to_dict(), indent=1), encoding="utf-8")
    print(f"[listen] done in {time.time() - t0:.1f}s -> {cache}")
    return music


def _resolve_song(args) -> Path:
    """Local path or URL -> local audio file (downloads URLs once, into the output dir)."""
    if getattr(args, "_song_path", None):
        return args._song_path
    default_dir = "out" if is_url(args.song) else str(Path(args.song).parent)
    out_dir = Path(getattr(args, "out", None) or default_dir)
    song = resolve_song(args.song, out_dir)
    args._song_path, args._song_title = song.path, song.title
    if getattr(args, "title", None) is None:
        args.title = song.title
    return song.path


def cmd_choreograph(args) -> list[Path]:
    song = _resolve_song(args)
    out_dir = Path(args.out or song.parent)
    out_dir.mkdir(parents=True, exist_ok=True)
    music = _analysis(song, out_dir, reuse=not args.reanalyse)
    paths = []
    for lvl in _levels(args.level):
        sc = choreograph(music, lvl, seed=args.seed)
        sc["song"]["file"] = str(song.resolve())  # absolute: the script can be opened from anywhere
        sc["song"]["title"] = args._song_title
        if is_url(args.song):
            sc["song"]["source_url"] = args.song
        p = out_dir / f"{song.stem}.{lvl}.tap.json"
        script_io.save(sc, p)
        (out_dir / f"{song.stem}.{lvl}.tap.md").write_text(to_markdown(sc), encoding="utf-8")
        n_sounds = sum(len(m["sounds"]) for m in sc["moves"])
        print(f"[create] {lvl:<12} {len(sc['moves'])} moves, {n_sounds} taps, "
              f"{len(sc['glossary'])} different steps -> {p}")
        paths.append(p)
    return paths


def cmd_render(args, script_path: Path | None = None) -> None:
    sp = Path(script_path or args.script)
    sc = script_io.load(sp)
    if args.title is None:
        args.title = sc["song"].get("title")
    audio = _resolve_song(args)
    out = Path(args.output) if getattr(args, "output", None) else sp.with_suffix("").with_suffix(".mp4")
    print(f"[render] {sp.name} -> {out}")
    t0 = time.time()
    from .render import render_video
    render_video(sc, audio, out, height=args.height, fps=args.fps, start=args.start,
                 duration=args.duration, title=args.title)
    print(f"[render] done in {time.time() - t0:.1f}s")


def cmd_make(args) -> None:
    for p in cmd_choreograph(args):
        cmd_render(args, p)


def _song_and_scripts(args) -> tuple[Path, dict[str, Path], str, str]:
    """Audio, scripts by level, title and initial level for ``gui`` and ``export``.

    SONG may be an existing ``*.tap.json`` (its sibling levels are used) or a song
    file / URL (missing levels are choreographed first).
    """
    from .gui.server import audio_for, find_scripts

    if args.song.lower().endswith(".tap.json"):
        sp = Path(args.song)
        scripts = find_scripts(sp)
        audio = audio_for(sp)
        sc = script_io.load(sp)
        title = args.title or sc["song"].get("title") or audio.stem
        initial = sc["level"] if args.level == "all" else args.level
        if args.level != "all":
            scripts = {args.level: scripts[args.level]}
        return audio, scripts, title, initial
    song = _resolve_song(args)
    out_dir = Path(args.out or song.parent)
    scripts = {}
    missing = []
    for lvl in _levels(args.level):
        p = out_dir / f"{song.stem}.{lvl}.tap.json"
        (scripts.__setitem__(lvl, p) if p.exists() and not args.regenerate else missing.append(lvl))
    if missing:
        level_arg = args.level
        for lvl in missing:
            args.level = lvl
            scripts[lvl] = cmd_choreograph(args)[0]
        args.level = level_arg
    scripts = {lvl: scripts[lvl] for lvl in LEVEL_NAMES.values() if lvl in scripts}
    initial = "beginner" if args.level == "all" else args.level
    return song, scripts, args.title or args._song_title or song.stem, initial


def cmd_gui(args) -> None:
    from .gui.server import Session, serve

    audio, scripts, title, initial = _song_and_scripts(args)
    serve(Session(audio, scripts, title, initial), port=args.port, open_browser=not args.no_browser)


def cmd_export(args) -> None:
    from .export import adb_push, export_song

    audio, scripts, title, _ = _song_and_scripts(args)
    folder = export_song(audio, scripts, title, Path(args.dest), audio_format=args.audio)
    print(f"exported {folder}")
    if args.adb:
        print(adb_push(folder, serial=args.serial))


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="tapdance", description="Tap dance choreography from music.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def video_opts(p):
        p.add_argument("--height", type=int, default=720, help="video height (16:9), default 720")
        p.add_argument("--fps", type=int, default=30)
        p.add_argument("--start", type=float, default=0.0, help="render from this second (preview)")
        p.add_argument("--duration", type=float, default=None, help="render only this many seconds")
        p.add_argument("--title", default=None, help="title shown in the video (default: file name)")

    def create_opts(p):
        p.add_argument("--level", choices=LEVEL_CHOICES, default="all")
        p.add_argument("--seed", type=int, default=7, help="change it to get a different routine")
        p.add_argument("-o", "--out", help="output directory (default: next to the song)")
        p.add_argument("--reanalyse", action="store_true", help="ignore the cached analysis")

    p = sub.add_parser("choreograph", help="part 1: listen to the song and write tap scripts")
    p.add_argument("song", help="audio file or YouTube URL")
    create_opts(p)
    p.set_defaults(func=cmd_choreograph)

    p = sub.add_parser("render", help="part 2: render a script on top of the song as a video")
    p.add_argument("song", help="audio file or YouTube URL")
    p.add_argument("script")
    p.add_argument("-o", "--output")
    video_opts(p)
    p.set_defaults(func=cmd_render)

    p = sub.add_parser("make", help="part 1 + part 2")
    p.add_argument("song", help="audio file or YouTube URL")
    create_opts(p)
    video_opts(p)
    p.set_defaults(func=cmd_make)

    p = sub.add_parser("gui", help="interactive player: seek, slow motion, loops")
    p.add_argument("song", help="audio file, YouTube URL or an existing *.tap.json")
    create_opts(p)
    p.add_argument("--regenerate", action="store_true", help="re-create scripts even if they exist")
    p.add_argument("--title", default=None)
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-browser", action="store_true", help="don't open the browser automatically")
    p.set_defaults(func=cmd_gui)

    p = sub.add_parser("export", help="pack a song folder (audio + scripts) for the Android TV app")
    p.add_argument("song", help="audio file, YouTube URL or an existing *.tap.json")
    create_opts(p)
    p.add_argument("--regenerate", action="store_true", help="re-create scripts even if they exist")
    p.add_argument("--title", default=None)
    p.add_argument("--dest", default="out/tv", help="where to write the song folder (default: out/tv)")
    p.add_argument("--audio", choices=["wav", "original"], default="wav",
                   help="wav (default, best quality) or the original download (e.g. opus, much smaller)")
    p.add_argument("--adb", action="store_true", help="also copy it to the TV with adb")
    p.add_argument("--serial", default=None, help="adb device (e.g. 192.168.1.20:5555) if several are connected")
    p.set_defaults(func=cmd_export)

    args = ap.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()

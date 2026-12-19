"""Packs a song for the Android TV app (android-tv/).

A song folder holds everything the app needs and nothing else::

    <stem>/
        <stem>.wav                    the music (or the original download, e.g. .webm/opus)
        <stem>.beginner.tap.json      one script per level, each self-contained:
        <stem>.intermediate.tap.json  song.file names the audio in the same folder and
        <stem>.advanced.tap.json      "actions" carries the notation

The app reads song folders from ``/sdcard/TapDance`` (``adb_push`` copies there),
from its own folder ``Android/data/<package>/files/songs``, or from a folder picked
on the TV (e.g. on a USB drive).
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from . import script as script_io
from .notation import actions_table

DEVICE_SONGS = "/sdcard/TapDance"
APP_ID = "io.github.eduardoalmeida.tapdance.tv"
ORIGINAL_EXT = (".webm", ".opus", ".ogg", ".m4a", ".mp3", ".flac")


def export_song(audio: Path, scripts: dict[str, Path], title: str, dest: Path, audio_format: str = "wav") -> Path:
    """Writes ``dest/<stem>/`` and returns it."""
    audio = Path(audio)
    if audio_format == "original":
        original = next((audio.with_suffix(ext) for ext in ORIGINAL_EXT if audio.with_suffix(ext).exists()), None)
        if original is None:
            raise SystemExit(f"no original download next to {audio} (looked for {', '.join(ORIGINAL_EXT)})")
        audio = original
    stem = audio.stem
    folder = Path(dest) / stem
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    shutil.copy2(audio, folder / audio.name)
    for level, path in scripts.items():
        sc = script_io.load(path)
        sc["song"]["file"] = audio.name  # relative: found next to the script on the device
        sc["song"]["title"] = title
        sc.setdefault("actions", actions_table())
        script_io.save(sc, folder / f"{stem}.{level}.tap.json")
    return folder


def find_adb() -> str:
    """adb from PATH or from the Android SDK (ANDROID_HOME / ANDROID_SDK_ROOT)."""
    found = shutil.which("adb")
    if found:
        return found
    for var in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        root = os.environ.get(var)
        if root:
            for name in ("adb.exe", "adb"):
                p = Path(root) / "platform-tools" / name
                if p.exists():
                    return str(p)
    raise SystemExit("adb not found: install the Android platform-tools or set ANDROID_HOME")


def adb_push(folder: Path, serial: str | None = None) -> str:
    """Copies a song folder to the TV (replacing an older copy) and returns a summary."""
    adb = [find_adb()] + (["-s", serial] if serial else [])
    target = f"{DEVICE_SONGS}/{folder.name}"
    subprocess.run(adb + ["shell", "rm", "-rf", target], check=True)
    subprocess.run(adb + ["shell", "mkdir", "-p", DEVICE_SONGS], check=True)
    out = subprocess.run(adb + ["push", str(folder), DEVICE_SONGS + "/"], check=True,
                         capture_output=True, text=True)
    # Android 11+: the app reads /sdcard/TapDance with "All files access"; grant it (harmless if the
    # app isn't installed yet or the device is older; the app also asks for it on screen).
    subprocess.run(adb + ["shell", "appops", "set", "--uid", APP_ID, "MANAGE_EXTERNAL_STORAGE", "allow"],
                   capture_output=True)
    return (out.stdout.strip().splitlines() or [""])[-1] + f"\n-> {target}"

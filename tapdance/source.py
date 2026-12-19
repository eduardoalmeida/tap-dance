"""Where the music comes from: a local file or a YouTube (or any yt-dlp supported) URL."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Song:
    path: Path          # local audio file used for analysis and for the video soundtrack
    title: str


def is_url(s: str) -> bool:
    return bool(re.match(r"^https?://", s.strip(), re.I))


def _slug(s: str, maxlen: int = 60) -> str:
    s = re.sub(r"[^\w\s-]", "", s, flags=re.UNICODE).strip().lower()
    return re.sub(r"[\s_-]+", "-", s)[:maxlen].strip("-") or "song"


def clean_title(t: str) -> str:
    """Drop the usual YouTube decorations: (Official Video), [Lyric Video], (Audio) ..."""
    t = re.sub(r"\s*[\(\[][^\)\]]*\b(official|lyrics?|video|audio|visuali[sz]er|hd|4k)\b[^\)\]]*[\)\]]",
               "", t, flags=re.I)
    return t.strip() or t


def resolve(song: str, download_dir: Path) -> Song:
    if not is_url(song):
        p = Path(song)
        if not p.exists():
            raise FileNotFoundError(song)
        return Song(p, p.stem)
    return download(song, download_dir)


def _js_runtimes() -> dict:
    """YouTube needs a JS runtime to solve its stream signatures (otherwise HTTP 403)."""
    import shutil
    return {name: {} for name in ("deno", "node", "bun") if shutil.which(name)}


def download(url: str, download_dir: Path) -> Song:
    """Download the best audio stream and decode it losslessly to WAV.

    The best available stream (usually Opus ~160 kbps or AAC 128-256 kbps) is
    kept as is, and decoded once to 16/24-bit WAV so no further lossy step is
    added before analysis or before the video's AAC encode.
    Downloads are cached: the same URL is not fetched twice.
    """
    import yt_dlp

    download_dir.mkdir(parents=True, exist_ok=True)
    base = {"quiet": True, "no_warnings": True, "noprogress": True, "noplaylist": True, "js_runtimes": _js_runtimes()}
    with yt_dlp.YoutubeDL(base) as ydl:
        info = ydl.extract_info(url, download=False)
    raw_title = info.get("title") or info["id"]
    title = clean_title(raw_title)
    stem = f"{_slug(raw_title)}-{info['id']}"
    wav = download_dir / f"{stem}.wav"
    meta = download_dir / f"{stem}.source.json"
    if wav.exists():
        print(f"[source] using cached download {wav}")
        return Song(wav, title)

    print(f"[source] downloading best audio of '{title}' ...")
    opts = {
        **base,
        "format": "bestaudio/best",
        "outtmpl": str(download_dir / f"{stem}.%(ext)s"),
        "keepvideo": True,  # keep the original stream next to the WAV
        "postprocessors": [{"key": "FFmpegExtractAudio", "preferredcodec": "wav"}],
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
    if not wav.exists():
        raise RuntimeError(f"download finished but {wav} was not produced")
    meta.write_text(json.dumps({
        "url": url, "id": info.get("id"), "title": title, "uploader": info.get("uploader"),
        "duration": info.get("duration"), "format": info.get("format"), "acodec": info.get("acodec"),
        "abr": info.get("abr"), "asr": info.get("asr"),
    }, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"[source] {info.get('acodec')} {info.get('abr')} kbps {info.get('asr')} Hz -> {wav}")
    return Song(wav, title)

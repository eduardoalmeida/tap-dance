"""Reading / writing tap scripts (the contract between part 1 and part 2)."""

from __future__ import annotations

import json
from itertools import groupby
from pathlib import Path


def save(script: dict, path: str | Path) -> None:
    Path(path).write_text(json.dumps(script, indent=1, ensure_ascii=False), encoding="utf-8")


def load(path: str | Path) -> dict:
    script = json.loads(Path(path).read_text(encoding="utf-8"))
    if not str(script.get("format", "")).startswith("tapdance-script/"):
        raise ValueError(f"{path} is not a tapdance script")
    return script


def _mmss(t: float) -> str:
    return f"{int(t // 60)}:{t % 60:04.1f}"


def to_markdown(script: dict) -> str:
    """A printable dance sheet: one line per 8-count phrase."""
    song = script["song"]
    out = [
        f"# Tap script - {song.get('title') or Path(song['file']).name}",
        "",
        f"**Level:** {script['level']} · **Tempo:** {song['tempo']:.0f} BPM"
        + (f" (half-time feel, {song['felt_tempo']:.0f})" if song.get("feel") == "half time" else "") + " · "
        f"**Time:** {song['time_signature']} · counted in {song['counted_in']}s · seed {script['seed']}",
        "",
        "Notation: `Step (R: 1 &)` = step name, foot that starts it, and the counts of each sound "
        "(`e` `&` `a` = 16th subdivisions, `trip` `let` = triplets).",
        "",
    ]
    sections = {(s["label"], s["start_beat"]): s for s in script["sections"]}
    by_sec = groupby(script["moves"], key=lambda m: (m["section"], _section_start(script, m)))
    for (label, sbeat), moves in by_sec:
        sec = sections.get((label, sbeat))
        moves = list(moves)
        head = f"## Section {label}"
        if sec:
            head += f"  ({_mmss(sec['start'])} - {_mmss(sec['end'])}, energy {sec['energy_level']})"
        out += [head, ""]
        for ph, pm in groupby(moves, key=lambda m: m["phrase"]):
            pm = list(pm)
            parts = [f"{m['step']} ({m['foot']}: {m['counts']})" if m["counts"] != "hold" else "Hold" for m in pm]
            out.append(f"- **{ph}** `{_mmss(pm[0]['start'])}` {' · '.join(parts)}")
        out.append("")
    out += ["## Glossary", ""]
    for name, g in script["glossary"].items():
        out.append(f"- **{name}** (`{g['abbrev']}`, {g['level']}, {g['sounds']} sounds): {g['description']}")
    out.append("")
    return "\n".join(out)


def _section_start(script: dict, move: dict) -> int:
    for s in script["sections"]:
        if s["start_beat"] <= move["beat"] + 1e-6 < s["end_beat"] + 1e-6 and s["label"] == move["section"]:
            return s["start_beat"]
    return -1

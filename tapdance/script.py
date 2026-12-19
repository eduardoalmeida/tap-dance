"""Reading / writing tap scripts: the contract between the choreographer and the players.

A script is plain JSON (see the README for the fields). The action names in
``moves[].sounds[].action`` and the level names come from ``tapdance.notation``.
"""

from __future__ import annotations

import json
from pathlib import Path


def save(script: dict, path: str | Path) -> None:
    Path(path).write_text(json.dumps(script, indent=1, ensure_ascii=False), encoding="utf-8")


def load(path: str | Path) -> dict:
    script = json.loads(Path(path).read_text(encoding="utf-8"))
    if not str(script.get("format", "")).startswith("tapdance-script/"):
        raise ValueError(f"{path} is not a tapdance script")
    return script

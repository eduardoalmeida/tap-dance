"""Guards for the package layout: the players only speak the shared notation."""

import ast
from pathlib import Path

from tapdance.choreographer.vocabulary import STEPS
from tapdance.notation import ACTION_ABBREV, ACTION_STYLE, ACTIONS

PKG = Path(__file__).resolve().parents[1] / "tapdance"


def test_every_step_sound_is_a_known_action():
    used = {s.action for step in STEPS for s in step.sounds}
    assert used <= set(ACTIONS)
    assert set(ACTION_ABBREV) == set(ACTION_STYLE) == set(ACTIONS)


def _imports(path: Path) -> set[str]:
    mods = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module)
        elif isinstance(node, ast.Import):
            mods.update(a.name for a in node.names)
    return mods


def test_players_do_not_depend_on_the_choreographer():
    for f in [PKG / "render.py", *(PKG / "gui").rglob("*.py")]:
        bad = {m for m in _imports(f) if "choreographer" in m or m in ("analysis", "vocabulary", "composer")}
        assert not bad, f"{f.name} imports {bad}"

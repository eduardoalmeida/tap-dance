"""End to end on the synthetic demo song (needs ffmpeg for the video test)."""

import importlib.util
import shutil
from pathlib import Path

import pytest

from tapdance import script as script_io
from tapdance.choreographer import analyze, choreograph, to_markdown

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def demo_song(tmp_path_factory):
    spec = importlib.util.spec_from_file_location("demo", ROOT / "examples" / "make_demo_song.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    path = tmp_path_factory.mktemp("song") / "demo.wav"
    mod.main(str(path))
    return path


@pytest.fixture(scope="module")
def music(demo_song):
    return analyze(demo_song)


def test_analysis_finds_tempo_and_structure(music):
    assert music.tempo == pytest.approx(116, rel=0.02)
    labels = [s.label for s in music.sections if s.label != "pickup"]
    # verse / chorus alternate and the chorus comes back with the same label
    assert len(set(labels)) >= 3
    assert any(labels.count(lab) >= 2 for lab in labels)


def test_script_round_trip(music, tmp_path):
    sc = choreograph(music, "beginner")
    p = tmp_path / "s.json"
    script_io.save(sc, p)
    assert script_io.load(p) == sc
    md = to_markdown(sc)
    assert "## Glossary" in md


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_render_short_video(music, demo_song, tmp_path):
    from tapdance.render import render_video
    sc = choreograph(music, "advanced")
    out = render_video(sc, demo_song, tmp_path / "v.mp4", height=360, fps=12, start=10, duration=3,
                       progress=False)
    assert out.exists() and out.stat().st_size > 10_000

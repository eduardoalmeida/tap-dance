import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from tapdance import script as script_io
from tapdance.choreographer import choreograph
from tapdance.gui.server import Session, find_scripts, make_handler
from tests.test_choreographer import fake_music


@pytest.fixture()
def server(tmp_path):
    audio = tmp_path / "song.wav"
    audio.write_bytes(bytes(range(256)) * 40)
    music = fake_music()
    music.path = str(audio)
    for lvl in ("beginner", "advanced"):
        script_io.save(choreograph(music, lvl), tmp_path / f"song.{lvl}.tap.json")
    scripts = find_scripts(tmp_path / "song.beginner.tap.json")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(Session(audio, scripts, "Song", "beginner")))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}", audio
    httpd.shutdown()


def get(url, headers=None):
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers or {})) as r:
        return r.status, dict(r.headers), r.read()


def test_session_lists_levels_in_order_and_action_styles(server):
    base, _ = server
    _, _, body = get(base + "/api/session")
    info = json.loads(body)
    assert info["levels"] == ["beginner", "advanced"]
    assert info["actions"]["brush"]["motion"] == "fwd"
    assert info["actions"]["spank"]["motion"] == "back"


def test_script_per_level(server):
    base, _ = server
    sc = json.loads(get(base + "/api/script?level=advanced")[2])
    assert sc["level"] == "advanced"
    assert all("weight" in m for m in sc["moves"])


def test_audio_supports_range_requests_for_seeking(server):
    base, audio = server
    status, headers, body = get(base + "/audio", {"Range": "bytes=100-199"})
    assert status == 206
    assert body == audio.read_bytes()[100:200]
    assert headers["Content-Range"] == f"bytes 100-199/{audio.stat().st_size}"


def test_static_page_and_no_path_traversal(server):
    base, _ = server
    assert b"Tap Dance Player" in get(base + "/")[2]
    with pytest.raises(urllib.error.HTTPError) as e:
        get(base + "/../server.py")
    assert e.value.code == 404


def test_audio_is_found_wherever_the_command_runs(tmp_path, monkeypatch):
    from tapdance.gui.server import audio_for
    song = tmp_path / "examples" / "song.wav"
    song.parent.mkdir()
    song.write_bytes(b"RIFF")
    sc = choreograph(fake_music(), "beginner")
    sc["song"]["file"] = "examples/song.wav"          # relative path from an older script
    out = tmp_path / "out"
    out.mkdir()
    script_io.save(sc, out / "song.beginner.tap.json")
    monkeypatch.chdir(tmp_path.parent)                 # run from somewhere else
    assert audio_for(out / "song.beginner.tap.json").resolve() == song.resolve()


def test_library_lists_the_song_like_the_tv_app(server):
    base, _ = server
    lib = json.loads(get(base + "/api/library")[2])
    assert [s["title"] for s in lib["songs"]] == ["Song"]
    assert lib["songs"][0]["levels"] == ["beginner", "advanced"]
    # the page always passes song=<id>; the desktop server has one song and ignores it
    sc = json.loads(get(base + f"/api/script?song={lib['songs'][0]['id']}&level=beginner")[2])
    assert sc["level"] == "beginner"

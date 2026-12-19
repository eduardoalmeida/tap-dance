"""tapdance export: a self-contained song folder for the Android TV app."""
import json

from tapdance import script as script_io
from tapdance.choreographer import choreograph
from tapdance.export import export_song
from tapdance.notation import ACTIONS
from tests.test_choreographer import fake_music


def test_song_folder_has_audio_and_self_contained_scripts(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    audio = src / "my-song.wav"
    audio.write_bytes(b"RIFF....WAVE")
    music = fake_music()
    music.path = str(audio)
    scripts = {}
    for lvl in ("beginner", "intermediate"):
        sc = choreograph(music, lvl)
        sc["song"]["file"] = str(audio.resolve())  # absolute PC path, useless on the TV
        sc.pop("actions", None)                    # as in scripts made before they carried it
        scripts[lvl] = src / f"my-song.{lvl}.tap.json"
        script_io.save(sc, scripts[lvl])

    folder = export_song(audio, scripts, "My Song", tmp_path / "tv")

    assert folder == tmp_path / "tv" / "my-song"
    assert sorted(p.name for p in folder.iterdir()) == [
        "my-song.beginner.tap.json", "my-song.intermediate.tap.json", "my-song.wav"]
    for lvl in scripts:
        sc = json.loads((folder / f"my-song.{lvl}.tap.json").read_text(encoding="utf-8"))
        assert sc["song"]["file"] == "my-song.wav"
        assert sc["song"]["title"] == "My Song"
        assert set(sc["actions"]) == set(ACTIONS)


def test_original_download_can_replace_the_wav(tmp_path):
    audio = tmp_path / "song.wav"
    audio.write_bytes(b"wav")
    (tmp_path / "song.webm").write_bytes(b"opus")
    music = fake_music()
    script_io.save(choreograph(music, "beginner"), tmp_path / "song.beginner.tap.json")

    folder = export_song(audio, {"beginner": tmp_path / "song.beginner.tap.json"}, "Song",
                         tmp_path / "tv", audio_format="original")

    assert (folder / "song.webm").read_bytes() == b"opus"
    assert not (folder / "song.wav").exists()
    assert script_io.load(folder / "song.beginner.tap.json")["song"]["file"] == "song.webm"

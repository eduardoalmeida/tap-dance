import pytest

from tapdance.choreographer import LEVELS, MusicAnalysis, Section, choreograph, count_label
from tapdance.notation import LEVEL_BY_NAME


def fake_music(bpm=120.0, sections=(("A", 32, 0.3), ("B", 32, 0.9), ("A", 32, 0.3), ("B", 32, 0.9))):
    period = 60 / bpm
    n = sum(s[1] for s in sections) + 4
    beats = [0.5 + i * period for i in range(n)]
    secs, b = [Section("pickup", 0, 4, beats[0], beats[4], 0.0)], 4
    for label, length, energy in sections:
        end_t = beats[b + length] if b + length < n else beats[-1] + period
        secs.append(Section(label, b, b + length, beats[b], end_t, energy))
        b += length
    return MusicAnalysis("fake.wav", beats[-1] + 1, bpm, beats, 4, [0.5] * n, [0.5] * n, secs)


LEVEL_LIST = ["beginner", "intermediate", "advanced"]


@pytest.mark.parametrize("level", LEVEL_LIST)
@pytest.mark.parametrize("bpm", [70.0, 120.0, 170.0])
def test_moves_fill_the_song_without_overlap(level, bpm):
    sc = choreograph(fake_music(bpm), level)
    moves = sc["moves"]
    assert moves
    for a, b in zip(moves, moves[1:]):
        assert b["beat"] == pytest.approx(a["beat"] + a["beats"], abs=1e-3)
    assert moves[-1]["beat"] + moves[-1]["beats"] == pytest.approx(4 + 128, abs=1e-3)


@pytest.mark.parametrize("level", LEVEL_LIST)
@pytest.mark.parametrize("bpm", [70.0, 120.0, 170.0])
def test_sounds_respect_the_level_speed_limit(level, bpm):
    cfg = LEVELS[LEVEL_BY_NAME[level]]
    sc = choreograph(fake_music(bpm), level)
    times = sorted(s["t"] for m in sc["moves"] for s in m["sounds"])
    gaps = [b - a for a, b in zip(times, times[1:])]
    assert min(gaps) >= cfg.min_gap_s - 1e-3


def test_harder_levels_are_busier():
    music = fake_music()
    dens = []
    for lvl in LEVEL_LIST:
        sc = choreograph(music, lvl)
        dens.append(sum(len(m["sounds"]) for m in sc["moves"]))
    assert dens[0] < dens[1] < dens[2]


def test_same_seed_same_routine_and_other_seed_differs():
    music = fake_music()
    a = choreograph(music, "intermediate", seed=1)
    b = choreograph(music, "intermediate", seed=1)
    c = choreograph(music, "intermediate", seed=2)
    assert a == b
    assert [m["step"] for m in a["moves"]] != [m["step"] for m in c["moves"]]


@pytest.mark.parametrize("level", LEVEL_LIST)
def test_repeated_sections_repeat_the_choreography(level):
    sc = choreograph(fake_music(), level)
    by_section = {}
    for m in sc["moves"]:
        start = 4 + 32 * ((int(m["beat"] + 1e-6) - 4) // 32)
        by_section.setdefault(start, []).append(m["step"])
    assert by_section[4] == by_section[68]      # A ... A
    assert by_section[36] == by_section[100]    # B ... B


def test_feet_are_resolved():
    sc = choreograph(fake_music(), "advanced")
    feet = {s["foot"] for m in sc["moves"] for s in m["sounds"]}
    assert feet == {"L", "R"}


def test_count_labels():
    assert count_label(4, 4) == "1"
    assert count_label(11, 4) == "8"
    assert count_label(12, 4) == "1"
    assert count_label(4.5, 4) == "&"
    assert count_label(4.25, 4) == "e"
    assert count_label(4.75, 4) == "a"
    assert count_label(3, 4) == "8"  # pickup beat before the first downbeat


def test_fast_song_is_counted_in_half_time_for_beginners():
    sc = choreograph(fake_music(164.0), "beginner")
    assert sc["song"]["feel"] == "half time"
    assert sc["song"]["felt_tempo"] == pytest.approx(82, abs=0.5)
    # every step lasts at least one felt beat (2 real beats)
    assert all(m["beats"] >= 2 - 1e-6 for m in sc["moves"])
    # counts follow the felt beat: one 8-count = 16 real beats
    first = sc["moves"][0]
    assert first["count"] == "1"
    assert choreograph(fake_music(164.0), "advanced")["song"]["feel"] == "normal"

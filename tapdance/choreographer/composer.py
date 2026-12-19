"""Composing: turns a MusicAnalysis into a tap script.

How it thinks (mirrors how a tap teacher builds a routine):

1. The song is cut into sections; every section into phrases of 8 counts.
2. For each section *label* (A, B, ...) it composes a few combos. Sections
   with the same label (a chorus that comes back) reuse the same combos, so
   the routine is learnable.
3. Inside a section the combos follow a phrase plan, e.g. ``A A B A!`` -
   the ``!`` means the phrase ends with a "button" (accented ending).
4. A combo is built step by step choosing from the vocabulary allowed by the
   level, aiming at a target density (sounds per beat) set by the energy of
   the music, and rejecting anything that is physically too fast for the level
   at this tempo.
5. Feet are resolved at the end by simulating where the weight is, so combos
   naturally alternate right / left when they end on the other foot.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from .analysis import BEATS_PER_PHRASE, MusicAnalysis, Section
from ..notation import ADVANCED, BEGINNER, INTERMEDIATE, LEVEL_BY_NAME, LEVEL_NAMES, actions_table
from .vocabulary import STEPS, STEPS_BY_NAME, Step, glossary

EPS = 1e-6
COUNT_IN_BEATS = 4  # the dancer needs at least "5, 6, 7, 8" before the first step


@dataclass(frozen=True)
class LevelConfig:
    level: int
    density: tuple[float, float]   # target sounds/beat for low .. high energy
    min_gap_s: float               # fastest allowed interval between two sounds
    max_taps_per_s: float          # fastest allowed average inside one step
    scales: tuple[float, ...]      # allowed timing scales (2 = half time, 0.5 = double time)
    own_level_bias: float          # preference for steps of exactly this level
    temperature: float             # randomness of choices
    phrase_plan: tuple[str, ...]   # combo letters used phrase after phrase
    half_time_above_bpm: float | None = None  # count the whole song in half time above this tempo


LEVELS: dict[int, LevelConfig] = {
    BEGINNER: LevelConfig(BEGINNER, (0.6, 1.4), 0.22, 4.5, (1.0, 2.0), 0.0, 0.6, ("A", "A", "A", "A!"), 130.0),
    INTERMEDIATE: LevelConfig(INTERMEDIATE, (1.1, 2.4), 0.13, 7.5, (1.0, 2.0), 0.8, 0.5, ("A", "A", "B", "B!"), 190.0),
    ADVANCED: LevelConfig(ADVANCED, (1.8, 3.6), 0.075, 13.0, (0.5, 1.0), 1.2, 0.45, ("A", "B", "A", "C!")),
}


@dataclass
class Placed:
    step: Step
    pos: float     # beats from the start of the phrase
    scale: float

    @property
    def span(self) -> float:
        return self.step.span * self.scale

    @property
    def tail(self) -> float:
        return self.step.tail_silence * self.scale


# ------------------------------------------------------------------ combos
class ComboBuilder:
    def __init__(self, cfg: LevelConfig, beat_period: float, rng: random.Random):
        self.cfg = cfg
        self.period = beat_period
        self.rng = rng
        self.min_gap_beats = cfg.min_gap_s / beat_period
        self.pool = [s for s in STEPS if s.level <= cfg.level]
        tempo = 60.0 / beat_period
        # fast song for this level: everything is danced on half-time counts (82 instead of 164 BPM)
        self.half_time = cfg.half_time_above_bpm is not None and tempo > cfg.half_time_above_bpm
        self.base_scale = 2.0 if self.half_time else 1.0
        self.scales = tuple(sorted({max(sc, 1.0) * self.base_scale for sc in cfg.scales} if self.half_time
                                   else set(cfg.scales)))
        if self.half_time:
            self.scales = (2.0,)

    # -- feasibility ---------------------------------------------------
    def _playable(self, step: Step, scale: float) -> bool:
        if not step.sounds:
            return True
        if step.n_sounds > 1 and step.min_gap() * scale < self.min_gap_beats - EPS:
            return False
        if step.n_sounds > 1:
            first = min(s.offset for s in step.sounds)
            last = max(s.offset for s in step.sounds)
            dur_s = max(last - first, 0.25) * scale * self.period
            if (step.n_sounds - 1) / dur_s > self.cfg.max_taps_per_s:
                return False
        return True

    def _fits(self, step: Step, scale: float, pos: float, remaining: float, prev: Placed | None) -> bool:
        span = step.span * scale
        if span > remaining + EPS:
            return False
        # metric alignment: 2-beat steps on even counts, bar steps on the bar
        align = 4 if span >= 4 else (2 if span >= 2 else min(span, 1))
        if (pos / align) % 1 > EPS and abs((pos / align) % 1 - 1) > EPS:
            return False
        first = min((s.offset for s in step.sounds), default=0.0) * scale
        if prev is None:
            if first < -EPS and pos < EPS:  # no pickups into the previous phrase
                return False
            return True
        if prev.step.sounds and step.sounds and prev.tail + first < self.min_gap_beats - EPS:
            return False
        return True

    # -- scoring -------------------------------------------------------
    def _score(self, step: Step, scale: float, target: float, used: dict[str, int], prev: Placed | None) -> float:
        cfg = self.cfg
        dens = step.density / scale * self.base_scale  # sounds per *felt* beat
        score = -1.6 * abs(dens - target)
        if step.level == cfg.level:
            score += cfg.own_level_bias
        score -= 0.6 * used.get(step.name, 0)
        if prev is not None and prev.step.name == step.name:
            score -= 0.8
        if "rest" in step.tags:
            score -= 1.2 if cfg.level > BEGINNER else 0.4
        if scale != self.base_scale:
            score -= 0.5  # prefer the natural timing
        if "bar" in step.tags:
            score += 0.3
        return score

    def build(self, n_beats: float, target: float, ending: bool = False) -> list[Placed]:
        """Compose a combo filling ``n_beats`` beats."""
        for _attempt in range(30):
            combo = self._try_build(n_beats, target, ending)
            if combo is not None:
                return combo
        # fallback that always works: plain steps
        return [Placed(STEPS_BY_NAME["Step"], float(i), 1.0) for i in range(int(round(n_beats)))]

    def _try_build(self, n_beats: float, target: float, ending: bool) -> list[Placed] | None:
        combo: list[Placed] = []
        used: dict[str, int] = {}
        pos = 0.0
        while pos < n_beats - EPS:
            remaining = n_beats - pos
            prev = combo[-1] if combo else None
            ending_slot = ending and remaining <= 2 * self.base_scale + EPS
            cands = []
            for step in self.pool:
                is_end = "ending" in step.tags
                if is_end and not ending_slot:
                    continue
                for scale in self.scales:
                    if not self._playable(step, scale) or not self._fits(step, scale, pos, remaining, prev):
                        continue
                    if ending_slot:
                        # the button must land exactly at the end of the phrase window
                        if not (step.accent and abs(step.span * scale - remaining) < EPS):
                            continue
                        s = 2.0 + (1.0 if is_end else 0.0) + (0.5 if step.level == self.cfg.level else 0)
                    else:
                        s = self._score(step, scale, target, used, prev)
                    cands.append((s, step, scale))
            if not cands and ending_slot:
                ending_slot = False  # no button fits: fill normally
                ending = False
                continue
            if not cands:
                return None
            best = max(c[0] for c in cands)
            weights = [math.exp((c[0] - best) / self.cfg.temperature) for c in cands]
            _, step, scale = self.rng.choices(cands, weights=weights)[0]
            combo.append(Placed(step, pos, scale))
            used[step.name] = used.get(step.name, 0) + 1
            pos += step.span * scale
        if abs(pos - n_beats) > EPS:
            return None
        return combo


def with_ending(combo: list[Placed], n_beats: float, builder: ComboBuilder, target: float) -> list[Placed]:
    """Same combo but the last ~2 beats replaced by a button."""
    keep = [p for p in combo if p.pos + p.span <= n_beats - 2 * builder.base_scale + EPS]
    start = keep[-1].pos + keep[-1].span if keep else 0.0
    tail = builder.build(n_beats - start, target, ending=True)
    return keep + [Placed(p.step, p.pos + start, p.scale) for p in tail]


# ---------------------------------------------------------------- counting
def count_label(beat_pos: float, downbeat: int) -> str:
    """Dance count of a (fractional) beat: 1..8 with e / & / a subdivisions."""
    rel = beat_pos - downbeat
    whole = math.floor(rel + EPS)
    frac = rel - whole
    if frac < 0.02 or frac > 0.98:
        return str(int(whole + (1 if frac > 0.98 else 0)) % BEATS_PER_PHRASE + 1)
    for val, lab in ((0.25, "e"), (0.5, "&"), (0.75, "a"), (1 / 3, "trip"), (2 / 3, "let")):
        if abs(frac - val) < 0.03:
            return lab
    return "·"


# --------------------------------------------------------------- top level
def choreograph(music: MusicAnalysis, level: str | int = "beginner", seed: int = 7) -> dict:
    lvl = LEVEL_BY_NAME[level] if isinstance(level, str) else int(level)
    cfg = LEVELS[lvl]
    rng = random.Random(f"{seed}-{lvl}")
    builder = ComboBuilder(cfg, music.beat_period, rng)
    bs = builder.base_scale
    phrase_len = int(BEATS_PER_PHRASE * bs)  # an 8-count spans 16 beats in half time

    combos: dict[tuple, list[Placed]] = {}
    placed: list[tuple[int, int, Section, Placed]] = []  # (abs_phrase_start_beat, phrase_idx, section, step)

    for sec_i, sec in enumerate(music.sections):
        if sec.label == "pickup":
            continue
        lo, hi = cfg.density
        target = lo + (hi - lo) * sec.energy
        n_phr = math.ceil(sec.n_beats / phrase_len)
        for ph in range(n_phr):
            start = sec.start_beat + ph * phrase_len
            length = min(phrase_len, sec.end_beat - start)
            letter = cfg.phrase_plan[ph % len(cfg.phrase_plan)]
            last = ph == n_phr - 1
            base = letter.rstrip("!")
            ending = letter.endswith("!") or last
            key = (sec.label, sec.energy_level, base, length)
            if key not in combos:
                combos[key] = builder.build(length, target)
            combo = combos[key]
            if ending:
                ekey = key + ("end",)
                if ekey not in combos:
                    combos[ekey] = with_ending(combo, length, builder, target)
                combo = combos[ekey]
            if start < COUNT_IN_BEATS * bs and not placed:
                continue  # no room for a "5, 6, 7, 8": use the first phrase as the count-in
            for p in combo:
                placed.append((start, ph, sec, p))

    db = _counting_downbeat(music, phrase_len)
    moves = _realise(music, placed, bs, lambda b: count_label((b - db) / bs, 0))
    # the beat grid the dancer counts on (every other beat in half time)
    felt_beats = music.beats[db % 2::2] if builder.half_time else music.beats
    felt_downbeat = db // 2 if builder.half_time else db
    used = sorted({m["step"] for m in moves}, key=lambda n: (STEPS_BY_NAME[n].level, n))
    return {
        "format": "tapdance-script/1",
        "level": LEVEL_NAMES[lvl],
        "seed": seed,
        "song": {
            "file": music.path,
            "duration": round(music.duration, 3),
            "tempo": round(music.tempo, 2),
            "time_signature": "4/4",
            "counted_in": BEATS_PER_PHRASE,
            "feel": "half time" if builder.half_time else "normal",
            "felt_tempo": round(music.tempo / builder.base_scale, 2),
        },
        "beats": [round(b, 4) for b in felt_beats],      # counted beats
        "downbeat": felt_downbeat,                       # index in "beats" of the first "1"
        "sections": [
            {"label": s.label, "start": round(s.start, 3), "end": round(s.end, 3),
             "start_beat": s.start_beat, "end_beat": s.end_beat,
             "energy": round(s.energy, 3), "energy_level": s.energy_level}
            for s in music.sections
        ],
        "moves": moves,
        "glossary": glossary([STEPS_BY_NAME[n] for n in used]),
        # how each sound is labelled and drawn: makes the script playable on its own
        "actions": actions_table(),
    }


def _counting_downbeat(music: MusicAnalysis, phrase_len: int) -> int:
    """Beat index of the first count "1".

    In half time an 8-count spans two analysis phrases; pick the phase that puts
    most section starts on a "1" so new sections begin a fresh 8-count.
    """
    db = music.downbeat
    if phrase_len <= BEATS_PER_PHRASE:
        return db
    starts = [s.start_beat for s in music.sections if s.label != "pickup"]
    cands = [db + k * BEATS_PER_PHRASE for k in range(phrase_len // BEATS_PER_PHRASE)]
    best = max(cands, key=lambda c: sum((st - c) % phrase_len == 0 for st in starts))
    return best % phrase_len


def _realise(music: MusicAnalysis, placed: list[tuple[int, int, Section, Placed]], base_scale: float,
             counter) -> list[dict]:
    weight = "L"  # start with weight on the left: first free foot is the right one
    moves = []
    for i, (phrase_start, ph, sec, p) in enumerate(placed):
        free = "R" if weight == "L" else "L"
        beat0 = phrase_start + p.pos
        sounds = []
        for s in p.step.sounds:
            b = beat0 + s.offset * p.scale
            sounds.append({
                "t": round(music.time_at(b), 4),
                "beat": round(b, 4),
                "foot": free if s.foot == "F" else weight,
                "action": s.action,
                "count": counter(b),
            })
        lead = sounds[0]["foot"] if sounds else free
        moves.append({
            "i": i,
            "step": p.step.name,
            "abbrev": p.step.abbrev,
            "level": LEVEL_NAMES[p.step.level],
            "foot": lead,
            "start": round(music.time_at(beat0), 4),
            "end": round(music.time_at(beat0 + p.span), 4),
            "beat": round(beat0, 4),
            "beats": round(p.span, 4),
            "timing": "half time" if p.scale > base_scale else ("double time" if p.scale < base_scale else "normal"),
            "count": counter(beat0),
            "counts": " ".join(s["count"] for s in sounds) or "hold",
            "section": sec.label,
            "phrase": ph + 1,
            "accent": p.step.accent,
            "sounds": sounds,
        })
        if p.step.weight_after == "F":
            weight = free
        moves[-1]["weight"] = weight  # foot carrying the weight after the move
    return moves

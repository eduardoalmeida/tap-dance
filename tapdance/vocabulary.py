"""Tap step vocabulary.

Every step is described as a small rhythmic pattern of *sounds*. Feet are given
relative to the dancer's weight at the moment the step starts:

* ``F`` - the *free* foot (the one not carrying weight),
* ``W`` - the *weight* foot (the supporting foot).

This makes every step side-agnostic: the choreographer only tracks which foot
holds the weight, and the same combo naturally "goes to the other side" when it
ends with the weight swapped, exactly like tap combos are taught.

Offsets are in beats, relative to the start of the slot the step occupies.
A negative offset is a *pickup* (e.g. the brush of a flap on the "&" before
the beat); it is only allowed when the previous step leaves enough silence.
"""

from __future__ import annotations

from dataclasses import dataclass, field

BEGINNER, INTERMEDIATE, ADVANCED = 1, 2, 3
LEVEL_NAMES = {BEGINNER: "beginner", INTERMEDIATE: "intermediate", ADVANCED: "advanced"}
LEVEL_BY_NAME = {v: k for k, v in LEVEL_NAMES.items()}

# Short labels used on the timeline markers for each kind of sound.
ACTION_ABBREV = {
    "step": "St", "stamp": "Sa", "stomp": "So", "toe": "T", "heel": "H",
    "dig": "D", "brush": "B", "spank": "Sp", "ball": "Ba", "change": "Ch",
    "hop": "Hp", "leap": "Lp", "chug": "Cg", "scuff": "Sc", "pull": "P",
    "land": "Ld", "scrape": "Sr", "jump": "J",
}

# How each sound is drawn on the feet (top view, toes up):
#   region - which part of the foot strikes: "toe" (ball + toes), "heel" or "whole"
#   motion - "down"   plain strike, small ring
#            "impact" strong strike (stamp), big rings
#            "stomp"  strike then lift (up arrow after the rings)
#            "tap"    light touch, no weight
#            "fwd"    brushes forward (arrow toward the toes)
#            "back"   brushes backward (arrow toward the heel)
#            "out"    scrapes outward
#            "up"     the foot leaves the floor (hop / jump)
#            "leap"   travels onto the other foot
ACTION_STYLE = {
    "step":   {"region": "whole", "motion": "down",   "hint": "put the foot down, take the weight"},
    "stamp":  {"region": "whole", "motion": "impact", "hint": "whole foot, accented, keep weight"},
    "stomp":  {"region": "whole", "motion": "stomp",  "hint": "whole foot, accented, lift it"},
    "toe":    {"region": "toe",   "motion": "tap",    "hint": "tap the toe"},
    "heel":   {"region": "heel",  "motion": "down",   "hint": "drop the heel"},
    "dig":    {"region": "heel",  "motion": "impact", "hint": "strike the heel, no weight"},
    "brush":  {"region": "toe",   "motion": "fwd",    "hint": "ball brushes forward"},
    "spank":  {"region": "toe",   "motion": "back",   "hint": "ball brushes backward"},
    "ball":   {"region": "toe",   "motion": "down",   "hint": "on the ball"},
    "change": {"region": "toe",   "motion": "down",   "hint": "weight back on the ball"},
    "hop":    {"region": "toe",   "motion": "up",     "hint": "spring up, land same foot"},
    "leap":   {"region": "toe",   "motion": "leap",   "hint": "spring onto the other foot"},
    "chug":   {"region": "heel",  "motion": "fwd",    "hint": "slide forward, drop the heel"},
    "scuff":  {"region": "heel",  "motion": "fwd",    "hint": "heel brushes forward"},
    "pull":   {"region": "toe",   "motion": "back",   "hint": "spring back, spanking"},
    "land":   {"region": "toe",   "motion": "down",   "hint": "land on the ball"},
    "scrape": {"region": "toe",   "motion": "out",    "hint": "scrape outward"},
    "jump":   {"region": "whole", "motion": "up",     "hint": "jump"},
}


@dataclass(frozen=True)
class Sound:
    offset: float        # beats, relative to step start
    foot: str            # "F" (free) or "W" (weight)
    action: str          # key of ACTION_ABBREV


@dataclass(frozen=True)
class Step:
    name: str
    abbrev: str
    level: int
    span: float                      # beats the step occupies
    sounds: tuple[Sound, ...]
    weight_after: str                # "F" or "W" - who carries the weight after the step
    description: str = ""
    accent: bool = False             # good for hits / phrase endings
    tags: tuple[str, ...] = field(default_factory=tuple)

    @property
    def n_sounds(self) -> int:
        return len(self.sounds)

    @property
    def density(self) -> float:
        """Sounds per beat."""
        return self.n_sounds / self.span

    @property
    def pickup(self) -> float:
        """How far (in beats) the step reaches into the previous slot."""
        return max(0.0, -min((s.offset for s in self.sounds), default=0.0))

    @property
    def tail_silence(self) -> float:
        """Silence (beats) between the last sound and the end of the slot."""
        if not self.sounds:
            return self.span
        return self.span - max(s.offset for s in self.sounds)

    def min_gap(self) -> float:
        """Smallest distance between two consecutive sounds (beats)."""
        offs = sorted(s.offset for s in self.sounds)
        gaps = [b - a for a, b in zip(offs, offs[1:])]
        return min(gaps) if gaps else self.span


def _s(*triples: tuple[float, str, str]) -> tuple[Sound, ...]:
    return tuple(Sound(o, f, a) for o, f, a in triples)


STEPS: list[Step] = [
    # ------------------------------------------------------------ beginner
    Step("Hold", "—", BEGINNER, 1, (), "W", "Freeze, keep the weight where it is.", tags=("rest",)),
    Step("Step", "St", BEGINNER, 1, _s((0, "F", "step")), "F", "Put the free foot down and shift the weight onto it."),
    Step("Stamp", "Sa", BEGINNER, 1, _s((0, "F", "stamp")), "F", "Strike the whole foot flat and keep the weight on it.", accent=True),
    Step("Stomp", "So", BEGINNER, 1, _s((0, "F", "stomp")), "W", "Strike the whole foot flat and lift it again (no weight).", accent=True),
    Step("Toe Tap", "TT", BEGINNER, 1, _s((0, "F", "toe")), "W", "Tap the toe of the free foot, no weight."),
    Step("Heel Drop", "HD", BEGINNER, 1, _s((0, "W", "heel")), "W", "Lift and drop the heel of the supporting foot."),
    Step("Dig", "Dg", BEGINNER, 1, _s((0, "F", "dig")), "W", "Strike the heel of the free foot into the floor, no weight."),
    Step("Brush", "Br", BEGINNER, 1, _s((0, "F", "brush")), "W", "Swing the free foot forward striking the ball on the floor."),
    Step("Shuffle", "Sh", BEGINNER, 1, _s((0, "F", "brush"), (0.5, "F", "spank")), "W", "Brush forward, spank back (2 sounds)."),
    Step("Flap", "Fl", BEGINNER, 1, _s((-0.5, "F", "brush"), (0, "F", "step")), "F", "Brush forward and step onto the ball (2 sounds, '& 1')."),
    Step("Ball Change", "BC", BEGINNER, 1, _s((0, "F", "ball"), (0.5, "W", "change")), "W", "Quick weight shift to the ball of the free foot and back."),
    Step("Toe Heel", "TH", BEGINNER, 1, _s((0, "F", "toe"), (0.5, "F", "heel")), "F", "Step on the ball, then drop the heel (2 sounds)."),
    Step("Hop", "Hp", BEGINNER, 1, _s((0, "W", "hop")), "W", "Spring up and land on the same (supporting) foot."),
    Step("Step Heel", "SH", BEGINNER, 2, _s((0, "F", "step"), (1, "F", "heel")), "F", "Step on the ball, then drop the heel on the next count."),
    Step("Stamp Hold", "Sa—", BEGINNER, 2, _s((0, "F", "stamp")), "F", "Accented stamp and freeze.", accent=True, tags=("ending",)),
    # -------------------------------------------------------- intermediate
    Step("Spank", "Sp", INTERMEDIATE, 1, _s((0, "F", "spank")), "W", "Brush the ball of the free foot backward."),
    Step("Chug", "Cg", INTERMEDIATE, 1, _s((0, "W", "chug")), "W", "Slide the supporting foot forward dropping the heel."),
    Step("Flap Heel", "FH", INTERMEDIATE, 1, _s((-0.5, "F", "brush"), (0, "F", "step"), (0.5, "F", "heel")), "F", "Flap then drop the heel (3 sounds)."),
    Step("Shuffle Step", "ShS", INTERMEDIATE, 2, _s((0, "F", "brush"), (0.5, "F", "spank"), (1, "F", "step")), "F", "Shuffle then step onto the same foot."),
    Step("Shuffle Ball Change", "SBC", INTERMEDIATE, 2, _s((0, "F", "brush"), (0.5, "F", "spank"), (1, "F", "ball"), (1.5, "W", "change")), "W", "Shuffle followed by a ball change (4 sounds)."),
    Step("Flap Ball Change", "FBC", INTERMEDIATE, 2, _s((-0.5, "F", "brush"), (0, "F", "step"), (1, "W", "ball"), (1.5, "F", "change")), "F", "Flap, then ball change with the other foot."),
    Step("Irish", "Ir", INTERMEDIATE, 2, _s((0, "F", "brush"), (0.5, "F", "spank"), (1, "W", "hop"), (1.5, "F", "step")), "F", "Shuffle, hop, step (4 sounds)."),
    Step("Cramp Roll", "CR", INTERMEDIATE, 1, _s((0, "F", "ball"), (0.25, "W", "ball"), (0.5, "F", "heel"), (0.75, "W", "heel")), "W", "Jump: land ball, ball, heel, heel (4 sounds in 16ths).", accent=True),
    Step("Paddle and Roll", "PR", INTERMEDIATE, 1, _s((0, "F", "dig"), (0.25, "F", "spank"), (0.5, "F", "ball"), (0.75, "F", "heel")), "F", "Dig, spank, ball, heel on the same foot (4 sounds in 16ths)."),
    Step("Riff", "Rf", INTERMEDIATE, 1, _s((0, "F", "toe"), (0.25, "F", "scuff"), (0.5, "F", "heel")), "W", "Toe, heel scuff and heel drop in front (3 sounds)."),
    Step("Single Time Step", "TS1", INTERMEDIATE, 4, _s((0, "F", "stomp"), (1, "F", "brush"), (1.5, "F", "spank"), (2, "W", "hop"), (2.5, "F", "step"), (3, "W", "brush"), (3.5, "W", "step")), "W", "Stomp, shuffle, hop, step, flap - the classic single time step.", tags=("bar",)),
    Step("Heel Toe Heel", "HTH", INTERMEDIATE, 1, _s((0, "F", "heel"), (0.5, "F", "toe"), (0.75, "F", "heel")), "F", "Heel dig, step on the toe, drop the heel."),
    # ------------------------------------------------------------ advanced
    Step("Pullback", "PB", ADVANCED, 1, _s((0, "W", "pull"), (0.25, "W", "land")), "W", "Spring backward off the supporting foot, spanking, landing on the same ball."),
    Step("Double Pullback", "DPB", ADVANCED, 1, _s((0, "F", "pull"), (0.25, "W", "pull"), (0.5, "F", "land"), (0.75, "W", "land")), "W", "Pullback on both feet: pull, pull, land, land (4 sounds).", accent=True),
    Step("Wing", "Wg", ADVANCED, 1, _s((0, "W", "scrape"), (0.25, "W", "brush"), (0.5, "W", "land")), "W", "Scrape out, brush in and land on the supporting foot (3 sounds)."),
    Step("Five Sound Riff", "R5", ADVANCED, 1, _s((0, "F", "toe"), (0.2, "F", "scuff"), (0.4, "F", "heel"), (0.6, "F", "toe"), (0.8, "F", "heel")), "F", "Toe, scuff, heel, toe, heel (quintuplets)."),
    Step("Buffalo", "Bf", ADVANCED, 2, _s((0, "F", "leap"), (0.5, "W", "brush"), (0.75, "W", "spank"), (1, "W", "leap")), "W", "Leap, shuffle the other foot, leap onto it."),
    Step("Maxie Ford", "MF", ADVANCED, 2, _s((0, "F", "step"), (0.5, "W", "brush"), (0.75, "W", "spank"), (1, "F", "pull"), (1.25, "F", "land"), (1.5, "W", "toe")), "F", "Step, shuffle, pullback, toe tap behind."),
    Step("Cincinnati", "Cin", ADVANCED, 2, _s((0, "F", "brush"), (0.25, "F", "spank"), (0.5, "W", "hop"), (1, "F", "brush"), (1.25, "F", "step"), (1.5, "F", "heel")), "F", "Shuffle, hop, flap, heel drop (6 sounds)."),
    Step("Paradiddle", "Pd", ADVANCED, 1, _s((0, "F", "dig"), (1 / 3, "F", "spank"), (2 / 3, "F", "heel")), "W", "Dig, spank, heel drop in triplets."),
    Step("Double Time Step", "TS2", ADVANCED, 4, _s((0, "F", "stomp"), (1, "F", "brush"), (1.5, "F", "spank"), (2, "W", "hop"), (2.25, "F", "brush"), (2.5, "F", "step"), (3, "W", "brush"), (3.25, "W", "step"), (3.5, "F", "step")), "F", "Stomp, shuffle, hop, flap, flap, step - the double time step.", tags=("bar",)),
    Step("Triple Time Step", "TS3", ADVANCED, 4, _s((0, "F", "stomp"), (0.5, "F", "brush"), (0.75, "F", "spank"), (1, "W", "hop"), (1.5, "F", "brush"), (1.75, "F", "spank"), (2, "F", "step"), (2.5, "W", "brush"), (2.75, "W", "step"), (3, "F", "step"), (3.5, "W", "stamp")), "W", "Stomp, shuffle, hop, shuffle step, flap, step, stamp.", accent=True, tags=("bar",)),
    Step("Cramp Roll Stamp", "CRS", ADVANCED, 2, _s((0, "F", "ball"), (0.25, "W", "ball"), (0.5, "F", "heel"), (0.75, "W", "heel"), (1, "F", "stamp")), "F", "Cramp roll finished with an accented stamp.", accent=True, tags=("ending",)),
]

STEPS_BY_NAME: dict[str, Step] = {s.name: s for s in STEPS}


def glossary(steps: list[Step] | None = None) -> dict[str, dict]:
    """A serialisable description of the steps (used in the script output)."""
    out = {}
    for s in steps or STEPS:
        out[s.name] = {
            "abbrev": s.abbrev,
            "level": LEVEL_NAMES[s.level],
            "beats": s.span,
            "sounds": len(s.sounds),
            "description": s.description,
            "pattern": [
                {"offset": round(x.offset, 4), "foot": x.foot, "action": x.action} for x in s.sounds
            ],
        }
    return out

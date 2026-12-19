"""Shared notation: the vocabulary of a tap script that every part speaks.

The choreographer writes these names into scripts; the video renderer and the
GUI read them to label and draw each sound. Nothing here knows how routines are
composed (that is ``tapdance.choreographer``).

* levels           - the difficulty levels a script can have
* actions          - the kinds of sound a foot can make (``sounds[].action``)
* ACTION_ABBREV    - the short label of each action on the timeline
* ACTION_STYLE     - how each action is drawn on the feet
"""

from __future__ import annotations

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

ACTIONS = tuple(ACTION_STYLE)


def actions_table() -> dict[str, dict]:
    """The notation as stored in scripts (``script["actions"]``): style + abbrev per action."""
    return {k: {**v, "abbrev": ACTION_ABBREV[k]} for k, v in ACTION_STYLE.items()}

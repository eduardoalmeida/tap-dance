"""The mechanical part: script + music -> MP4 with an animated tap notation.

Screen layout (1280x720 base, scales with --height):

    +--------------------------------------------------------------------+
    | song · level · BPM                                        0:42/3:15 |
    | [ section strip A | B | A | C ...          ^ playhead ]            |
    |                                                                    |
    |  NOW  Shuffle Ball Change   (R)         [ 1 2 3 4 5 6 7 8 ]        |
    |       1  &  2  &                          L-foot     R-foot         |
    |  NEXT Flap  (L)  & 3                      (flash on every sound)    |
    |                                                                    |
    | ---- highway: L lane / R lane, notes scroll to the "now" line ---- |
    +--------------------------------------------------------------------+
"""

from __future__ import annotations

import bisect
import math
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .vocabulary import ACTION_ABBREV, ACTION_STYLE

FOOT_COLOR = {"R": (255, 138, 61), "L": (64, 186, 255)}
BG_TOP, BG_BOTTOM = (18, 18, 30), (34, 26, 48)
TEXT, DIM, FAINT = (240, 240, 245), (150, 150, 170), (85, 85, 105)
GOLD = (255, 210, 80)
SECTION_COLORS = [(120, 90, 200), (60, 150, 130), (190, 90, 110), (180, 140, 60), (80, 120, 190), (150, 150, 70)]

_FONT_CANDIDATES = {
    "bold": ["segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf", "Arial Bold.ttf", "Helvetica-Bold.ttf"],
    "regular": ["segoeui.ttf", "arial.ttf", "DejaVuSans.ttf", "Arial.ttf", "Helvetica.ttf"],
}
_FONT_DIRS = [Path("C:/Windows/Fonts"), Path("/usr/share/fonts/truetype/dejavu"), Path("/Library/Fonts"),
              Path("/System/Library/Fonts/Supplemental")]


def _font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    for name in _FONT_CANDIDATES[kind]:
        for d in _FONT_DIRS:
            p = d / name
            if p.exists():
                return ImageFont.truetype(str(p), size)
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


def _mmss(t: float) -> str:
    t = max(0.0, t)
    return f"{int(t // 60)}:{int(t % 60):02d}"


class Renderer:
    def __init__(self, script: dict, height: int = 720, fps: int = 30, title: str | None = None):
        self.s = script
        self.fps = fps
        self.H = height - height % 2
        self.W = int(round(self.H * 16 / 9)) // 2 * 2
        self.k = self.H / 720
        k = self.k
        self.f_title = _font("bold", int(26 * k))
        self.f_small = _font("regular", int(18 * k))
        self.f_tiny = _font("bold", int(14 * k))
        self.f_now = _font("bold", int(64 * k))
        self.f_counts = _font("bold", int(40 * k))
        self.f_next = _font("bold", int(30 * k))
        self.f_count_big = _font("bold", int(30 * k))
        self.f_huge = _font("bold", int(150 * k))
        self.f_counts_small = _font("bold", int(24 * k))
        self.f_tiny_regular = _font("regular", int(13 * k))
        self.title = title or script["song"].get("title") or Path(script["song"]["file"]).stem

        self.moves = script["moves"]
        self.move_starts = [m["start"] for m in self.moves]
        self.sounds = sorted(((snd["t"], snd, m) for m in self.moves for snd in m["sounds"]), key=lambda x: x[0])
        self.sound_times = [x[0] for x in self.sounds]
        self.beats = script["beats"]
        self.downbeat = script["downbeat"]
        self.duration = script["song"]["duration"]
        self.first_move_t = self.moves[0]["start"] if self.moves else 0.0
        # highway geometry
        self.now_x = int(250 * k)
        # pixels per second: zoom in so that fast passages (10th percentile gap) don't overlap
        gaps = sorted(b - a for a, b in zip(self.sound_times, self.sound_times[1:]) if b - a > 1e-3)
        fast = gaps[len(gaps) // 10] if gaps else 0.5
        self.pps = min(max(230.0, 40.0 / fast), 400.0) * k
        self.lane_y = {"L": int(545 * k), "R": int(640 * k)}
        self.lane_h = int(70 * k)
        self._bg = self._background()

    # --------------------------------------------------------- static layer
    def _background(self) -> Image.Image:
        W, H, k = self.W, self.H, self.k
        img = Image.new("RGB", (W, H))
        d = ImageDraw.Draw(img)
        for y in range(H):
            a = y / H
            d.line([(0, y), (W, y)], fill=tuple(int(BG_TOP[i] * (1 - a) + BG_BOTTOM[i] * a) for i in range(3)))
        # header
        title = self.title
        while d.textlength(title, font=self.f_title) > W * 0.55 and len(title) > 4:
            title = title[:-2].rstrip() + "…"
        self.title = title
        d.text((int(30 * k), int(18 * k)), title, font=self.f_title, fill=TEXT)
        lvl = self.s["level"].upper()
        tw = d.textlength(self.title, font=self.f_title)
        bx = int(30 * k + tw + 18 * k)
        bw = d.textlength(lvl, font=self.f_tiny) + 20 * k
        d.rounded_rectangle([bx, int(22 * k), bx + bw, int(48 * k)], radius=int(8 * k),
                            fill={"BEGINNER": (60, 150, 90), "INTERMEDIATE": (190, 130, 40),
                                  "ADVANCED": (190, 60, 70)}.get(lvl, (90, 90, 90)))
        d.text((bx + 10 * k, int(26 * k)), lvl, font=self.f_tiny, fill=TEXT)
        info = (f"{self.s['song']['tempo']:.0f} BPM · half-time feel ({self.s['song']['felt_tempo']:.0f})"
                if self.s["song"].get("feel") == "half time" else f"{self.s['song']['tempo']:.0f} BPM")
        room = W - 150 * k - (bx + bw + 16 * k)  # keep clear of the clock on the right
        for cand in (info + " · counted in 8s", info, ""):
            if d.textlength(cand, font=self.f_small) <= room:
                break
        d.text((bx + bw + 16 * k, int(24 * k)), cand, font=self.f_small, fill=DIM)
        # section strip
        x0, x1, y0, y1 = int(30 * k), W - int(30 * k), int(66 * k), int(86 * k)
        self.strip = (x0, x1, y0, y1)
        labels = sorted({sec["label"] for sec in self.s["sections"]})
        for sec in self.s["sections"]:
            a = x0 + (x1 - x0) * sec["start"] / self.duration
            b = x0 + (x1 - x0) * min(sec["end"], self.duration) / self.duration
            col = FAINT if sec["label"] == "pickup" else SECTION_COLORS[labels.index(sec["label"]) % len(SECTION_COLORS)]
            d.rectangle([a, y0, max(a + 1, b - 2), y1], fill=col)
            if b - a > 22 * k and sec["label"] != "pickup":
                d.text((a + 5 * k, y0 + 1 * k), sec["label"], font=self.f_tiny, fill=TEXT)
        # highway lanes
        for foot, y in self.lane_y.items():
            d.rounded_rectangle([int(20 * k), y - self.lane_h // 2, W - int(20 * k), y + self.lane_h // 2],
                                radius=int(12 * k), fill=(28, 28, 44), outline=(55, 55, 80))
        return img

    # ------------------------------------------------------------ dynamics
    def frame(self, t: float) -> Image.Image:
        img = self._bg.copy()
        d = ImageDraw.Draw(img)
        k, W = self.k, self.W
        d.text((W - int(30 * k), int(24 * k)), f"{_mmss(t)} / {_mmss(self.duration)}",
               font=self.f_small, fill=DIM, anchor="ra")
        x0, x1, y0, y1 = self.strip
        px = x0 + (x1 - x0) * min(t / self.duration, 1)
        d.rectangle([px - 1, y0 - 4 * k, px + 1, y1 + 4 * k], fill=TEXT)

        self._draw_highway(d, t)
        self._draw_feet(d, t)
        self._draw_beat_counter(d, t)
        if t < self.first_move_t - 1e-3:
            self._draw_countdown(d, t)
        else:
            self._draw_now_next(d, t)
        return img

    def _beat_pos(self, t: float) -> float:
        b = self.beats
        i = bisect.bisect_right(b, t) - 1
        if i < 0:
            return (t - b[0]) / (b[1] - b[0])
        if i >= len(b) - 1:
            return len(b) - 1 + (t - b[-1]) / (b[-1] - b[-2])
        return i + (t - b[i]) / (b[i + 1] - b[i])

    def _count_of_beat(self, i: int) -> int:
        return (i - self.downbeat) % 8 + 1

    def _draw_highway(self, d: ImageDraw.ImageDraw, t: float) -> None:
        k, W = self.k, self.W
        t_lo = t - (self.now_x - 20 * k) / self.pps
        t_hi = t + (W - self.now_x) / self.pps
        top = self.lane_y["L"] - self.lane_h // 2
        bot = self.lane_y["R"] + self.lane_h // 2
        # beat grid
        i0 = max(0, bisect.bisect_left(self.beats, t_lo))
        i1 = bisect.bisect_right(self.beats, t_hi)
        for i in range(i0, i1):
            x = self.now_x + (self.beats[i] - t) * self.pps
            c = self._count_of_beat(i)
            col, w = ((120, 120, 150), 3) if c == 1 else (((80, 80, 105), 2) if c == 5 else ((55, 55, 75), 1))
            d.line([(x, top), (x, bot)], fill=col, width=max(1, int(w * k)))
            d.text((x, int(482 * k)), str(c), font=self.f_tiny if c not in (1, 5) else self.f_small,
                   fill=TEXT if c == 1 else DIM, anchor="mt")
        # step blocks
        j0 = max(0, bisect.bisect_right(self.move_starts, t_lo) - 2)
        for m in self.moves[j0:]:
            if m["start"] > t_hi:
                break
            if m["end"] < t_lo or not m["sounds"]:
                continue
            xa = self.now_x + (min(s["t"] for s in m["sounds"]) - t) * self.pps - 16 * k
            xb = self.now_x + (max(m["end"], max(s["t"] for s in m["sounds"])) - t) * self.pps - 20 * k
            feet = {s["foot"] for s in m["sounds"]}
            ya = self.lane_y["L" if "L" in feet else "R"] - self.lane_h // 2 + 4 * k
            yb = self.lane_y["R" if "R" in feet else "L"] + self.lane_h // 2 - 4 * k
            active = m["start"] <= t < m["end"]
            fill = (58, 52, 86) if active else (40, 38, 60)
            d.rounded_rectangle([xa, ya, xb, yb], radius=int(10 * k), fill=fill,
                                outline=GOLD if m["accent"] else (90, 85, 130), width=max(1, int(2 * k)))
            d.text((xa + 6 * k, ya + 1 * k), m["abbrev"], font=self.f_tiny, fill=GOLD if active else DIM)
        # sound markers
        a = bisect.bisect_left(self.sound_times, t_lo)
        b = bisect.bisect_right(self.sound_times, t_hi)
        r = int(17 * k)
        for st, snd, _m in self.sounds[a:b]:
            x = self.now_x + (st - t) * self.pps
            y = self.lane_y[snd["foot"]] + int(6 * k)
            col = FOOT_COLOR[snd["foot"]]
            past = st < t - 0.02
            if past:
                col = tuple(int(c * 0.35 + 30) for c in col)
            hit = abs(st - t) < 0.06
            rr = r + (int(5 * k) if hit else 0)
            d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=col, outline=TEXT if hit else None, width=max(1, int(2 * k)))
            d.text((x, y), ACTION_ABBREV.get(snd["action"], "?"), font=self.f_tiny,
                   fill=(20, 20, 30), anchor="mm")
        # lane labels in a left gutter (drawn last so notes slide under them)
        for foot, y in self.lane_y.items():
            ya, yb = y - self.lane_h // 2, y + self.lane_h // 2
            d.rounded_rectangle([int(20 * k), ya, int(64 * k), yb], radius=int(12 * k), fill=(22, 22, 36),
                                outline=(55, 55, 80))
            d.text((int(42 * k), y), foot, font=self.f_next, fill=FOOT_COLOR[foot], anchor="mm")
        # now line
        d.line([(self.now_x, top - 8 * k), (self.now_x, bot + 8 * k)], fill=TEXT, width=max(2, int(3 * k)))

    # ------------------------------------------------------------- feet
    # Same drawing as the GUI (gui/static/app.js): feet seen from above, toes up.
    # The region that strikes lights up (toe / heel / whole foot), a motion mark
    # shows how (rings = strike, arrows = brush forward / spank back / scrape out /
    # hop up), the next region of each foot is outlined, and the foot that carries
    # the weight has a floor shadow.
    _FOOT_BG = (26, 22, 38)

    def _mix(self, col, a):
        a = max(0.0, min(1.0, a))
        return tuple(int(c * a + b * (1 - a)) for c, b in zip(col, self._FOOT_BG))

    def _foot_shapes(self, cx, cy, side, sc):
        k = 1 if side == "L" else -1
        E = lambda x, y, rx, ry: [cx + x * sc - rx * sc, cy + y * sc - ry * sc, cx + x * sc + rx * sc, cy + y * sc + ry * sc]
        toes = [E(k * dx, dy, r, r) for dx, dy, r in ((26, -114, 14), (2, -120, 10.5), (-16, -114, 9.5), (-30, -103, 8.5), (-40, -88, 7.5))]
        return {
            "k": k,
            "toe": [E(k * 6, -50, 44, 56)] + toes,
            "arch": [E(-k * 4, 22, 31, 46)],
            "heel": [E(-k * 2, 80, 35, 41)],
            "center": {"toe": (cx + k * 6 * sc, cy - 62 * sc), "heel": (cx - k * 2 * sc, cy + 80 * sc), "whole": (cx, cy + 5 * sc)},
        }

    @staticmethod
    def _region(shapes, region):
        return shapes["toe"] + shapes["arch"] + shapes["heel"] if region == "whole" else shapes[region]

    def _arrow(self, d, x1, y1, x2, y2, col, w):
        ang = math.atan2(y2 - y1, x2 - x1)
        hl = 16 * self.k
        head = [(x2, y2), (x2 - hl * math.cos(ang - 0.5), y2 - hl * math.sin(ang - 0.5)),
                (x2 - hl * math.cos(ang + 0.5), y2 - hl * math.sin(ang + 0.5))]
        d.line([(x1, y1), (x2, y2)], fill=(14, 14, 24), width=w + 5)
        d.polygon(head, fill=(14, 14, 24), outline=(14, 14, 24), width=4)
        d.line([(x1, y1), (x2, y2)], fill=col, width=w)
        d.polygon(head, fill=col)

    def _rings(self, d, x, y, r0, prog, col, n, alpha):
        for i in range(n):
            p = min(1.0, max(0.0, prog - i * 0.18))
            if p <= 0:
                continue
            r = (r0 + 34 * p) * self.k
            d.ellipse([x - r, y - r * 0.8, x + r, y + r * 0.8], outline=self._mix(col, alpha * (1 - p)),
                      width=max(2, int(4 * self.k)))

    def _motion(self, d, shapes, style, prog, col, alpha, cy):
        x, y = shapes["center"].get(style["region"], shapes["center"]["toe"])
        out, k = -shapes["k"], self.k
        r0 = 60 if style["region"] == "whole" else 36
        e = 1 - (1 - prog) ** 2
        white = self._mix(TEXT, alpha)
        w = max(3, int(6 * k))
        m = style["motion"]
        if m in ("down", "tap"):
            self._rings(d, x, y, r0 * (0.7 if m == "tap" else 1), prog, TEXT, 1, alpha)
        elif m in ("impact", "stomp"):
            self._rings(d, x, y, r0, prog, GOLD, 3 if m == "impact" else 2, alpha)
            if m == "stomp":
                self._arrow(d, x + out * 95 * k, cy + 40 * k, x + out * 95 * k, cy + (40 - 70 * e) * k, self._mix(col, alpha), w)
        elif m == "fwd":
            self._arrow(d, x, y + 30 * k, x, y - (40 + 60 * e) * k, white, w)
        elif m == "back":
            self._arrow(d, x, y - 40 * k, x, y + (40 + 60 * e) * k, white, w)
        elif m == "out":
            self._arrow(d, x, y, x + out * (50 + 50 * e) * k, y, white, w)
        elif m == "up":
            self._arrow(d, x + out * 92 * k, y + 60 * k, x + out * 92 * k, y - (20 + 50 * e) * k, white, w)
        elif m == "leap":
            x2 = x - out * 150 * e * k
            pts = [((1 - u) ** 2 * x + 2 * (1 - u) * u * (x + x2) / 2 + u ** 2 * x2,
                    (1 - u) ** 2 * (y - 20 * k) + 2 * (1 - u) * u * (y - 140 * k) + u ** 2 * (y - 20 * k))
                   for u in [i / 12 for i in range(13)]]
            d.line(pts, fill=white, width=w, joint="curve")

    def _weight_at(self, t: float):
        i = bisect.bisect_right(self.move_starts, t + 1e-3) - 1
        for j in range(i, -1, -1):
            m = self.moves[j]
            if "weight" in m and (j < i or (m["sounds"] and m["sounds"][-1]["t"] <= t)):
                return m["weight"]
        return None

    def _draw_feet(self, d: ImageDraw.ImageDraw, t: float) -> None:
        k = self.k
        sc = 0.85 * k
        cy = int(318 * k)
        beat = 60.0 / self.s["song"].get("felt_tempo", self.s["song"]["tempo"])
        weight = self._weight_at(t)
        i = bisect.bisect_right(self.sound_times, t) - 1
        for foot, cx in (("L", int(950 * k)), ("R", int(1110 * k))):
            col = FOOT_COLOR[foot]
            shapes = self._foot_shapes(cx, cy, foot, sc)
            last = next((self.sounds[j][1] for j in range(i, max(-1, i - 40), -1) if self.sounds[j][1]["foot"] == foot), None)
            nxt = next((self.sounds[j][1] for j in range(i + 1, min(len(self.sounds), i + 40)) if self.sounds[j][1]["foot"] == foot), None)
            if weight == foot:
                d.ellipse([cx - 70 * sc, cy - 140 * sc, cx + 70 * sc, cy + 150 * sc], fill=self._mix(col, 0.16))
                d.text((cx - shapes["k"] * 78 * sc, cy + 80 * sc), "WEIGHT", font=self.f_tiny,
                       fill=self._mix(col, 0.9), anchor="mm")
            for box in shapes["toe"] + shapes["arch"] + shapes["heel"]:
                d.ellipse(box, fill=(38, 36, 56), outline=self._mix(col, 0.45), width=max(1, int(2 * k)))
            glow, prog, style = 0.0, 1.0, None
            if last:
                style = ACTION_STYLE.get(last["action"], {"region": "toe", "motion": "down"})
                prog = min(1.0, (t - last["t"]) / 0.45)
                held = t < nxt["t"] if nxt else t - last["t"] < beat * 1.5
                glow = 1 - 0.7 * prog if prog < 1 else (0.3 if held and t - last["t"] < beat * 1.5 else 0.0)
            if glow > 0:
                for box in self._region(shapes, style["region"]):
                    d.ellipse(box, fill=self._mix(col, glow))
            if nxt and nxt["t"] - t < beat * 1.2:
                near = 1 - (nxt["t"] - t) / (beat * 1.2)
                ns = ACTION_STYLE.get(nxt["action"], {"region": "toe"})
                for box in self._region(shapes, ns["region"]):
                    for a in range(0, 360, 30):  # dashed outline
                        d.arc(box, a, a + 16, fill=self._mix(col, 0.35 + 0.6 * near), width=max(2, int(3 * k)))
            d.text((cx, cy + 22 * sc), foot, font=self.f_next,
                   fill=(20, 20, 30) if glow > 0.5 else self._mix(TEXT, 0.55), anchor="mm")
            if last and prog < 1:
                self._motion(d, shapes, style, prog, col, 1 - prog * 0.6, cy)
            if last and glow > 0:
                d.text((cx, cy + 128 * sc), last["action"].upper(), font=self.f_counts_small, fill=col, anchor="mt")
                d.text((cx, cy + 160 * sc), style.get("hint", ""), font=self.f_tiny_regular, fill=DIM, anchor="mt")
            elif nxt and nxt["t"] - t < beat * 1.2:
                d.text((cx, cy + 132 * sc), f"next: {nxt['action']}", font=self.f_small, fill=self._mix(col, 0.7), anchor="mt")

    def _draw_beat_counter(self, d: ImageDraw.ImageDraw, t: float) -> None:
        k = self.k
        bp = self._beat_pos(t)
        cur = math.floor(bp + 1e-6)
        c = self._count_of_beat(cur)
        x0, y = int(870 * k), int(140 * k)
        step = int(42 * k)
        for n in range(1, 9):
            x = x0 + (n - 1) * step
            on = n == c and t >= self.beats[0] - 0.05
            pulse = max(0.0, 1 - (bp - cur) * 2.5) if on else 0
            r = int(17 * k + 5 * k * pulse)
            d.ellipse([x - r, y - r, x + r, y + r], fill=GOLD if on else (45, 45, 65))
            d.text((x, y), str(n), font=self.f_tiny, fill=(20, 20, 30) if on else DIM, anchor="mm")

    def _draw_countdown(self, d: ImageDraw.ImageDraw, t: float) -> None:
        k = self.k
        to_go = self.first_move_t - t
        period = 60.0 / self.s["song"].get("felt_tempo", self.s["song"]["tempo"])
        n = math.ceil(to_go / period - 1e-6)
        if n <= 4:
            txt = str(9 - n)  # 5 6 7 8
            col = GOLD
        else:
            txt, col = "Get ready", TEXT
        f = self.f_huge if n <= 4 else self.f_now
        d.text((int(420 * k), int(290 * k)), txt, font=f, fill=col, anchor="mm")
        if self.moves:
            m = self.moves[0]
            d.text((int(60 * k), int(410 * k)), f"First: {m['step']} ({m['foot']}) on {m['count']}",
                   font=self.f_next, fill=DIM)

    def _draw_now_next(self, d: ImageDraw.ImageDraw, t: float) -> None:
        k = self.k
        j = bisect.bisect_right(self.move_starts, t) - 1
        # skip pure holds when announcing "next"
        if j < 0:
            return
        m = self.moves[j]
        x = int(60 * k)
        d.text((x, int(118 * k)), f"NOW · section {m['section']} · phrase {m['phrase']}", font=self.f_tiny, fill=FAINT)
        col = FOOT_COLOR[m["foot"]]
        name = m["step"]
        d.text((x, int(140 * k)), name, font=self.f_now, fill=GOLD if m["accent"] else TEXT)
        nw = d.textlength(name, font=self.f_now)
        if m["sounds"]:
            bx = x + nw + int(28 * k)
            d.ellipse([bx, int(160 * k), bx + int(52 * k), int(212 * k)], fill=col)
            d.text((bx + int(26 * k), int(186 * k)), m["foot"], font=self.f_next, fill=(20, 20, 30), anchor="mm")
        # counts with the current sound highlighted
        cx = x
        for snd in m["sounds"] or [{"count": "hold", "t": m["start"], "foot": m["foot"]}]:
            done = snd["t"] <= t + 0.02
            fc = FOOT_COLOR[snd["foot"]] if done else DIM
            d.text((cx, int(222 * k)), snd["count"], font=self.f_counts, fill=fc)
            cx += d.textlength(snd["count"], font=self.f_counts) + int(22 * k)
        if m.get("timing") and m["timing"] != "normal":
            d.text((cx + int(10 * k), int(238 * k)), f"({m['timing']})", font=self.f_small, fill=DIM)
        desc = self.s["glossary"].get(m["step"], {}).get("description", "")
        d.text((x, int(285 * k)), desc, font=self.f_small, fill=DIM)
        # next moves
        y = int(345 * k)
        shown = 0
        for n in self.moves[j + 1:]:
            if shown == 2:
                break
            label = "NEXT" if shown == 0 else "THEN"
            f = self.f_next if shown == 0 else self.f_small
            fill = TEXT if shown == 0 else DIM
            d.text((x, y + int(6 * k)), label, font=self.f_tiny, fill=FAINT)
            txt = f"{n['step']}  ({n['foot']})  {n['counts']}" if n["sounds"] else "Hold"
            d.text((x + int(60 * k), y), txt, font=f, fill=fill)
            y += int(48 * k)
            shown += 1


def render_video(script: dict, audio_path: str | Path, out_path: str | Path, height: int = 720, fps: int = 30,
                 start: float = 0.0, duration: float | None = None, title: str | None = None,
                 progress: bool = True) -> Path:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg not found on PATH")
    r = Renderer(script, height=height, fps=fps, title=title)
    end = script["song"]["duration"] if duration is None else min(script["song"]["duration"], start + duration)
    n_frames = max(1, int((end - start) * fps))
    out_path = Path(out_path)
    cmd = [
        ffmpeg, "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{r.W}x{r.H}", "-r", str(fps), "-i", "-",
        "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", str(audio_path),
        "-map", "0:v", "-map", "1:a",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-shortest", str(out_path),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for f in range(n_frames):
            proc.stdin.write(r.frame(start + f / fps).tobytes())
            if progress and (f % (fps * 5) == 0 or f == n_frames - 1):
                sys.stdout.write(f"\r  rendering {100 * (f + 1) / n_frames:5.1f}%")
                sys.stdout.flush()
    finally:
        proc.stdin.close()
        rc = proc.wait()
    if progress:
        print()
    if rc != 0:
        raise RuntimeError(f"ffmpeg failed with exit code {rc}")
    return out_path

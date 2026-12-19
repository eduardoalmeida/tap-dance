"""Synthesise a small royalty-free demo song to try the pipeline with.

Structure (116 BPM, 4/4): intro(4 bars) verse(8) chorus(8) verse(8) chorus(8) bridge(8) chorus(8) outro(2)
Usage:  python examples/make_demo_song.py examples/demo_song.wav
"""

import sys

import numpy as np
import soundfile as sf

SR = 22050
BPM = 116
BEAT = 60 / BPM


def tone(freq, dur, amp=0.2, decay=3.0):
    t = np.arange(int(dur * SR)) / SR
    env = np.exp(-decay * t) * np.minimum(1, t * 200)
    return amp * env * (np.sin(2 * np.pi * freq * t) + 0.3 * np.sin(4 * np.pi * freq * t))


def kick():
    t = np.arange(int(0.25 * SR)) / SR
    f = 50 + 90 * np.exp(-30 * t)
    return 0.9 * np.exp(-12 * t) * np.sin(2 * np.pi * np.cumsum(f) / SR)


def noise_hit(dur, amp, decay, hp=True, seed=0):
    rng = np.random.default_rng(seed)
    n = rng.standard_normal(int(dur * SR))
    if hp:
        n = np.diff(n, prepend=0)
    t = np.arange(len(n)) / SR
    return amp * n * np.exp(-decay * t)


CHORDS = {
    "verse": [(220.0, 261.6, 329.6), (174.6, 220.0, 261.6), (196.0, 246.9, 293.7), (164.8, 207.7, 246.9)],
    "chorus": [(261.6, 329.6, 392.0), (196.0, 246.9, 293.7), (220.0, 261.6, 329.6), (174.6, 220.0, 261.6)],
    "bridge": [(293.7, 349.2, 440.0), (246.9, 293.7, 370.0), (329.6, 392.0, 493.9), (261.6, 329.6, 392.0)],
}


def section(kind, bars, energy):
    n = int(bars * 4 * BEAT * SR)
    out = np.zeros(n + SR)
    chords = CHORDS.get(kind, CHORDS["verse"])

    def add(sig, t):
        i = int(t * SR)
        out[i:i + len(sig)] += sig[: max(0, len(out) - i)]

    for bar in range(bars):
        t0 = bar * 4 * BEAT
        ch = chords[bar % 4]
        for f in ch:  # pad chord
            add(tone(f, 4 * BEAT, 0.05 + 0.04 * energy, decay=0.6), t0)
        add(tone(ch[0] / 2, 2 * BEAT, 0.25 * energy + 0.05, decay=1.5), t0)  # bass
        add(tone(ch[0] / 2, 2 * BEAT, 0.2 * energy, decay=1.5), t0 + 2 * BEAT)
        if kind == "intro":
            add(kick() * 0.5, t0)
            continue
        for b in range(4):
            tb = t0 + b * BEAT
            if b in (0, 2) or (energy > 0.7 and b == 3):
                add(kick() * (0.6 + 0.4 * energy), tb + (0.5 * BEAT if b == 3 else 0))
            if b in (1, 3):
                add(noise_hit(0.18, 0.25 + 0.25 * energy, 18, seed=bar * 4 + b), tb)
            subdiv = 4 if energy > 0.7 else 2
            for s in range(subdiv):
                add(noise_hit(0.04, 0.05 + 0.05 * energy, 90, seed=1000 + s), tb + s * BEAT / subdiv)
    return out[:n]


def main(path):
    plan = [("intro", 4, 0.2), ("verse", 8, 0.45), ("chorus", 8, 0.95), ("verse", 8, 0.45),
            ("chorus", 8, 0.95), ("bridge", 8, 0.6), ("chorus", 8, 1.0), ("intro", 2, 0.2)]
    song = np.concatenate([section(k, b, e) for k, b, e in plan])
    song = np.concatenate([np.zeros(int(0.6 * SR)), song, np.zeros(SR)])  # a bit of silence first
    song /= np.abs(song).max() * 1.1
    sf.write(path, song.astype(np.float32), SR)
    print(f"wrote {path} ({len(song) / SR:.1f}s)")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "examples/demo_song.wav")

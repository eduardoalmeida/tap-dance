"""Music analysis: the part that "listens" to the song.

Extracts what a tap choreographer cares about:

* tempo and beat positions,
* where the bars start (downbeat phase, 4/4 assumed),
* the phrase grid (tap is counted in eights: 2 bars of 4/4),
* sections (verse / chorus-like blocks) with a label so repeated
  parts of the song get repeated choreography,
* the energy of every section, which drives how busy the feet are.

Only numpy + librosa are needed (no scikit-learn).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

BEATS_PER_BAR = 4
BEATS_PER_PHRASE = 8  # tap dancers count in eights
PENALTY = 1.0         # higher = fewer, longer sections


@dataclass
class Section:
    label: str          # "A", "B", ... equal labels = musically similar
    start_beat: int     # index into MusicAnalysis.beats (inclusive)
    end_beat: int       # exclusive
    start: float        # seconds
    end: float          # seconds
    energy: float       # 0..1, relative to the whole song

    @property
    def n_beats(self) -> int:
        return self.end_beat - self.start_beat

    @property
    def energy_level(self) -> str:
        return "low" if self.energy < 0.35 else ("high" if self.energy > 0.7 else "mid")


@dataclass
class MusicAnalysis:
    path: str
    duration: float
    tempo: float
    beats: list[float]                # beat times (s)
    downbeat: int                     # index of the first beat that is a "1"
    beat_energy: list[float]          # 0..1 per beat
    beat_accent: list[float]          # 0..1 onset strength per beat
    sections: list[Section] = field(default_factory=list)

    # ------------------------------------------------------------ helpers
    @property
    def beat_period(self) -> float:
        return 60.0 / self.tempo

    def time_at(self, beat_pos: float) -> float:
        """Time (s) of a fractional beat index, extrapolating outside the grid."""
        b = np.asarray(self.beats)
        if len(b) < 2:
            return float(beat_pos * self.beat_period)
        if beat_pos <= 0:
            return float(b[0] + beat_pos * (b[1] - b[0]))
        if beat_pos >= len(b) - 1:
            return float(b[-1] + (beat_pos - (len(b) - 1)) * (b[-1] - b[-2]))
        i = int(np.floor(beat_pos))
        frac = beat_pos - i
        return float(b[i] + frac * (b[i + 1] - b[i]))

    def to_dict(self) -> dict:
        d = asdict(self)
        d["tempo"] = round(self.tempo, 2)
        d["beats"] = [round(t, 4) for t in self.beats]
        d["beat_energy"] = [round(x, 3) for x in self.beat_energy]
        d["beat_accent"] = [round(x, 3) for x in self.beat_accent]
        for s in d["sections"]:
            s["energy"] = round(s["energy"], 3)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "MusicAnalysis":
        d = dict(d)
        d["sections"] = [Section(**s) for s in d.get("sections", [])]
        return cls(**d)


# ---------------------------------------------------------------- analysis
def analyze(path: str | Path, sr: int = 22050, hop: int = 512, verbose: bool = False) -> MusicAnalysis:
    import librosa

    path = str(path)
    y, sr = librosa.load(path, sr=sr, mono=True)
    duration = float(len(y) / sr)
    if verbose:
        print(f"  loaded {duration:.1f}s of audio")

    onset_env = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop)
    tempo, beat_frames = librosa.beat.beat_track(onset_envelope=onset_env, sr=sr, hop_length=hop, units="frames")
    tempo = float(np.atleast_1d(tempo)[0])
    tracked = librosa.frames_to_time(np.asarray(beat_frames, dtype=int), sr=sr, hop_length=hop)
    beats = _fill_beat_grid(tracked, duration, tempo)
    beat_frames = np.clip(librosa.time_to_frames(beats, sr=sr, hop_length=hop), 0, len(onset_env) - 1)
    if len(beats) > 1:
        tempo = float(60.0 * (len(beats) - 1) / (beats[-1] - beats[0]))
    if verbose:
        print(f"  tempo ~{tempo:.1f} BPM, {len(beats)} beats")

    # ---- per-beat features
    S = np.abs(librosa.stft(y, hop_length=hop)) ** 2
    mel = librosa.feature.melspectrogram(S=S, sr=sr, n_mels=64)
    mel_db = librosa.power_to_db(mel)
    low_onset = librosa.onset.onset_strength(S=mel_db[:10], sr=sr, hop_length=hop)  # kick / bass region
    chroma = librosa.feature.chroma_stft(S=S, sr=sr, hop_length=hop)
    mfcc = librosa.feature.mfcc(S=mel_db, n_mfcc=13)
    rms = librosa.feature.rms(S=np.sqrt(S), hop_length=hop)[0]

    beat_rms = _sync_mean(rms[None, :], beat_frames)[0][: len(beats)]
    beat_low = _sync_max(low_onset[None, :], beat_frames, width=2)[0][: len(beats)]
    beat_onset = _sync_max(onset_env[None, :], beat_frames, width=2)[0][: len(beats)]
    beat_chroma = _sync_mean(chroma, beat_frames)[:, : len(beats)]
    beat_mfcc = _sync_mean(mfcc, beat_frames)[:, : len(beats)]

    feats = np.vstack([_zscore(beat_chroma), _zscore(beat_mfcc), _zscore(beat_rms[None, :]) * 2])
    bar_phase = _estimate_downbeat(beat_low, beat_chroma)
    downbeat = _estimate_phrase_phase(feats, bar_phase)
    if verbose:
        print(f"  first count '1' at beat {downbeat} ({beats[downbeat]:.2f}s)")

    energy = _normalise(beat_rms)
    accent = _normalise(beat_onset)

    sections = _find_sections(feats, energy, beats, downbeat)
    if verbose:
        print("  sections: " + " ".join(f"{s.label}[{s.n_beats}]" for s in sections))

    return MusicAnalysis(
        path=path,
        duration=duration,
        tempo=tempo,
        beats=[float(t) for t in beats],
        downbeat=int(downbeat),
        beat_energy=[float(x) for x in energy],
        beat_accent=[float(x) for x in accent],
        sections=sections,
    )


# ---------------------------------------------------------------- internals
def _fill_beat_grid(times: np.ndarray, duration: float, tempo: float) -> np.ndarray:
    """Regularise the tracked beats: fill dropouts and extend to the whole song.

    Works in seconds with a sub-frame period estimate (median of frame-quantised
    intervals would bias the tempo and make the extended grid drift).
    """
    if len(times) < 4:
        return np.arange(0, duration, 60.0 / max(tempo, 1e-3))
    d = np.diff(times)
    med = np.median(d)
    good = d[(d > 0.8 * med) & (d < 1.2 * med)]
    period = float(good.mean()) if len(good) else float(med)
    out = [float(times[0])]
    for t in times[1:]:
        gap = t - out[-1]
        k = int(round(gap / period))
        for j in range(1, k):  # missed beats inside the song
            out.append(out[-1] + gap / k)
        if k >= 1:
            out.append(float(t))
    first, last = out[0], out[-1]
    head = [first - period * j for j in range(int(first / period), 0, -1)]
    tail = [last + period * j for j in range(1, int((duration - last) / period) + 1) if last + period * j < duration - 0.05]
    return np.asarray(head + out + tail)


def _sync_mean(data: np.ndarray, frames: np.ndarray) -> np.ndarray:
    bounds = list(frames) + [data.shape[1]]
    cols = []
    for a, b in zip(bounds[:-1], bounds[1:]):
        b = max(b, a + 1)
        cols.append(data[:, a:b].mean(axis=1))
    return np.stack(cols, axis=1)


def _sync_max(data: np.ndarray, frames: np.ndarray, width: int = 2) -> np.ndarray:
    cols = [data[:, max(0, f - width): f + width + 1].max(axis=1) for f in frames]
    return np.stack(cols, axis=1)


def _normalise(x: np.ndarray) -> np.ndarray:
    lo, hi = np.percentile(x, 5), np.percentile(x, 95)
    return np.clip((x - lo) / max(hi - lo, 1e-9), 0, 1)


def _zscore(x: np.ndarray) -> np.ndarray:
    return (x - x.mean(axis=1, keepdims=True)) / (x.std(axis=1, keepdims=True) + 1e-9)


def _estimate_downbeat(beat_low: np.ndarray, beat_chroma: np.ndarray) -> int:
    """Pick the bar phase where kicks are strongest and harmony changes."""
    n = len(beat_low)
    if n < BEATS_PER_BAR * 2:
        return 0
    chroma_change = np.r_[0, np.linalg.norm(np.diff(beat_chroma, axis=1), axis=0)]
    low = beat_low / (beat_low.max() + 1e-9)
    chg = chroma_change / (chroma_change.max() + 1e-9)
    scores = []
    for k in range(BEATS_PER_BAR):
        sel = np.arange(k, n, BEATS_PER_BAR)
        scores.append(low[sel].mean() + 0.7 * chg[sel].mean())
    return int(np.argmax(scores))


def _estimate_phrase_phase(feats: np.ndarray, bar_phase: int) -> int:
    """Choose which bar starts an 8-count: musical changes happen on phrase starts."""
    n = feats.shape[1]
    h = BEATS_PER_PHRASE
    nov = np.zeros(n)
    for i in range(h, n - h):
        nov[i] = np.linalg.norm(feats[:, i:i + h].mean(axis=1) - feats[:, i - h:i].mean(axis=1))
    cands = [p for p in range(BEATS_PER_PHRASE) if p % BEATS_PER_BAR == bar_phase]
    # squared: a few big changes (section boundaries) outweigh many small ones
    scores = [float((nov[p::BEATS_PER_PHRASE] ** 2).mean()) if len(nov[p::BEATS_PER_PHRASE]) else 0.0 for p in cands]
    return int(cands[int(np.argmax(scores))])


def _segment_dp(x: np.ndarray, penalty: float, min_len: int = 2, max_len: int = 8) -> list[int]:
    """Optimal piecewise-constant segmentation of the columns of x. Returns start indices."""
    n = x.shape[1]
    csum = np.c_[np.zeros((x.shape[0], 1)), np.cumsum(x, axis=1)]
    csq = np.r_[0, np.cumsum((x ** 2).sum(axis=0))]

    def cost(a: int, b: int) -> float:
        m = (csum[:, b] - csum[:, a]) / (b - a)
        return float(csq[b] - csq[a] - (b - a) * (m ** 2).sum())

    best = np.full(n + 1, np.inf)
    best[0] = 0.0
    prev = np.zeros(n + 1, dtype=int)
    for b in range(1, n + 1):
        for L in range(1, min(max_len, b) + 1):
            a = b - L
            if L < min_len and a != 0 and b != n:  # short segments only at the edges
                continue
            c = best[a] + cost(a, b) + penalty
            if c < best[b]:
                best[b], prev[b] = c, a
    starts, b = [], n
    while b > 0:
        starts.append(int(prev[b]))
        b = prev[b]
    return sorted(starts)


def _find_sections(feats: np.ndarray, energy: np.ndarray, beats: np.ndarray, downbeat: int) -> list[Section]:
    """Segment the song on the phrase grid and label similar sections."""
    n = feats.shape[1]
    P = BEATS_PER_PHRASE
    starts = list(range(downbeat, n, P))
    if n - starts[-1] < 2 and len(starts) > 1:
        starts.pop()
    period = float(np.median(np.diff(beats))) if len(beats) > 1 else 0.5

    phrase_vecs = np.stack([feats[:, s: (starts[i + 1] if i + 1 < len(starts) else n)].mean(axis=1)
                            for i, s in enumerate(starts)], axis=1)
    spread = float(((phrase_vecs - phrase_vecs.mean(axis=1, keepdims=True)) ** 2).sum(axis=0).mean())
    cut = _segment_dp(phrase_vecs, penalty=PENALTY * spread) if len(starts) > 1 else [0]

    segs = [(starts[a], (starts[b] if b < len(starts) else n)) for a, b in zip(cut, cut[1:] + [len(starts)])]
    if len(segs) > 1 and segs[-1][1] - segs[-1][0] < BEATS_PER_BAR:  # tiny tail: fold into previous
        segs[-2:] = [(segs[-2][0], segs[-1][1])]
    pickup = downbeat > 0
    if pickup:
        segs = [(0, downbeat)] + segs

    # label: a section close to an earlier one reuses its label ("the chorus again")
    means = [feats[:, a:b].mean(axis=1) for a, b in segs]
    body = list(range(1 if pickup else 0, len(segs)))
    pair = [np.linalg.norm(means[i] - means[j]) for i in body for j in body if i < j]
    same_thr = 0.5 * float(np.median(pair)) if pair else 0.0
    labels: list[str] = ["pickup"] if pickup else []
    n_labels = 0
    for i in body:
        prev = [(np.linalg.norm(means[i] - means[j]), labels[j]) for j in body if j < i]
        best = min(prev, default=(np.inf, ""))
        if best[0] < same_thr:
            labels.append(best[1])
        else:
            labels.append(chr(ord("A") + n_labels) if n_labels < 26 else f"S{n_labels}")
            n_labels += 1

    out = []
    for (a, b), lab in zip(segs, labels):
        end_t = float(beats[b]) if b < len(beats) else float(beats[-1] + period)
        out.append(Section(lab, int(a), int(b), float(beats[a]), end_t, float(energy[a:b].mean())))
    # re-normalise section energies over the song so quiet / loud parts contrast
    body_secs = [s for s in out if s.label != "pickup"]
    es = np.array([s.energy for s in body_secs])
    if len(es) and es.max() - es.min() > 1e-6:
        for s in body_secs:
            s.energy = float((s.energy - es.min()) / (es.max() - es.min()))
    return out

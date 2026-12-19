# tapdance

Listens to a song, writes a tap dance routine for it at three levels (beginner, intermediate, advanced), and renders a video of the music with animated tap notation on top.

```
song.mp3 ──► [1. creative]  listen → choreograph ──► song.<level>.tap.json  (+ .tap.md dance sheet)
                                                            │
song.mp3 ──────────────────► [2. mechanical]  render ◄──────┘ ──► song.<level>.mp4
```

The two parts are independent. The JSON script is the contract between them, so you can hand-edit a script, or produce one some other way, and still render it.

## Setup

Requires Python 3.10+ and `ffmpeg` on the PATH.

```bash
python -m venv .venv
.venv/Scripts/pip install -e .[dev]        # Linux/macOS: .venv/bin/pip
```

## Usage

```bash
# both parts, all three levels  ->  out/song.{beginner,intermediate,advanced}.{tap.json,tap.md,mp4}
tapdance make path/to/song.mp3 -o out

# straight from YouTube: best audio stream is downloaded once (cached) and decoded to WAV
tapdance make "https://www.youtube.com/watch?v=Z-9gQjUZMm0" --level beginner -o out

# part 1 only (a different --seed gives a different routine)
tapdance choreograph song.mp3 --level intermediate --seed 3 -o out

# interactive player in the browser (seek, ½ / ¼ speed, loop a phrase)
tapdance gui out/song.beginner.tap.json

# part 2 only, e.g. a quick 20 s preview
tapdance render song.mp3 out/song.intermediate.tap.json --start 30 --duration 20 --height 480
```

**From a URL.** Any URL that yt-dlp supports works wherever a song file is expected. yt-dlp picks the best audio-only stream (on YouTube, usually Opus at about 130–160 kbps) and keeps it as is next to a lossless WAV decode, so no extra lossy step is added before analysis. The video title becomes the on-screen title, with "(Official Video)" and similar tags removed. YouTube requires a JavaScript runtime to unlock its streams (deno, node or bun on the PATH, otherwise you get HTTP 403); it is detected automatically.

To try it without a song of your own: `python examples/make_demo_song.py examples/demo_song.wav` synthesises a 2-minute verse/chorus/bridge track.

## Project layout

```
tapdance/
  notation.py        shared: level names and the actions a foot can make (labels, how to draw them)
  script.py          shared: the script format, load / save
  source.py          song input: local file or YouTube URL
  cli.py             the `tapdance` command
  choreographer/     part 1, creative
    analysis.py      listening: tempo, beats, 8-count phrases, sections, energy
    vocabulary.py    the tap steps and their rhythmic patterns
    composer.py      builds the routine for each level
    sheet.py         the printable Markdown dance sheet
  render.py          part 2: MP4 video
  gui/               part 2: interactive player (server.py + static/ web page)
  export.py          packs a song folder for the Android TV app
android-tv/          Android TV app: the same player page, driven by the remote
```

The two parts only meet through the script (`script.py`) and the shared notation (`notation.py`). The video renderer and the GUI never import the choreographer; a test enforces this.

## Part 1 – the creative part

**Listening** (`tapdance/analysis.py`, librosa):
- tempo and beat grid (gaps filled, extended over quiet intros);
- bar phase (kick drum energy plus harmonic change) and 8-count phase (musical novelty), because tap is counted in eights;
- sections: an optimal (DP) segmentation of the 8-count phrases. Sections that sound alike share a label (`A`, `B`, `C`, …), so a chorus that comes back gets the same choreography;
- the energy of each section.

**Choreographing** (`tapdance/choreographer.py`, `tapdance/vocabulary.py`):
- The vocabulary has about 35 real tap steps (Shuffle, Flap, Ball Change, Cramp Roll, Irish, Time Steps, Pullbacks, Wings, Maxie Ford, Cincinnati, …). Each is a rhythmic pattern of sounds with a *free* or *weight* foot per sound.
- Combos are built step by step, aiming at a sounds-per-beat target. The level sets the range and the section's energy sets the point inside it.
- Each level has its own speed limits (minimum gap between taps in seconds), so the same level adapts to the tempo. On slow songs, advanced dancers can get double time.
- **Half-time feel:** above 130 BPM for beginners (190 BPM for intermediate), the whole routine is counted in half time. A 164 BPM song is danced at 82: one 8-count spans 16 beats, and the counts, count wheel and timeline follow the felt beat.
- Phrase plans mirror how routines are taught:

  | level | steps allowed | plan per section | min gap |
  |---|---|---|---|
  | beginner | basic steps | `A A A A!` | 0.22 s |
  | intermediate | + intermediate | `A A B B!` | 0.13 s |
  | advanced | everything | `A B A C!` | 0.075 s |

  `!` marks a phrase that ends with a "button" (Stamp Hold, Cramp Roll Stamp, …).
- Feet are resolved by tracking the weight, so a combo that ends on the other foot repeats on the other side automatically.
- The first 8 counts are left free for a "5, 6, 7, 8" count-in when the song starts dancing immediately.

## The script format (`*.tap.json`)

```jsonc
{
  "format": "tapdance-script/1",
  "level": "intermediate",
  "song": {"file": "...", "tempo": 116.0, "duration": 113.3, "time_signature": "4/4", "counted_in": 8},
  "beats": [0.118, 0.635, ...],          // beat grid (s)
  "downbeat": 1,                          // index of the first count "1"
  "sections": [{"label": "B", "start": 8.9, "end": 25.4, "energy_level": "mid", ...}],
  "moves": [{
    "step": "Shuffle Ball Change", "abbrev": "SBC", "foot": "R",
    "start": 8.91, "end": 9.94, "count": "1", "counts": "1 & 2 &",
    "section": "B", "phrase": 1, "timing": "normal",
    "sounds": [{"t": 8.91, "foot": "R", "action": "brush", "count": "1"}, ...]
  }],
  "glossary": {"Shuffle Ball Change": {"description": "...", "pattern": [...]}}
}
```

The `.tap.md` file next to it is a printable dance sheet with one line per 8-count phrase, for example
`Shuffle Ball Change (R: 1 & 2 &) · Flap (L: & 3) · …`

## Part 2 – the mechanical part

`tapdance/render.py` draws each frame with Pillow and pipes it to ffmpeg, which muxes it with the song (H.264 + AAC). On screen:
- **NOW / NEXT / THEN**: the current step, the foot that starts it, and its counts. Each count lights up as its sound happens.
- **count wheel 1–8** pulsing on the beat, and the **section strip** with a playhead;
- **feet**: L and R flash with the action name (BRUSH, SPANK, HOP, …) on every tap;
- **timeline**: one lane per foot, with every sound as a note scrolling into the "now" line (`B` brush, `Sp` spank, `St` step, `H` heel, `T` toe, `Ba` ball, `Ch` change, `P`/`Ld` pull/land, …). Step blocks are outlined in gold for accents, and the zoom adapts to the fastest passages.
- a countdown ("5 6 7 8") before the first step.

Rendering takes about 3 ms per frame (a 2-minute song at 720p30 renders in about 20 s).

## Interactive player (GUI)

```bash
tapdance gui out/song.beginner.tap.json            # open existing scripts (all levels of that song)
tapdance gui "https://www.youtube.com/watch?v=..."  # or a song / URL: missing scripts are created first
```

This starts a local server (127.0.0.1 only) and opens the player in your browser. It shows the same screen as the video, but you can interact with it:

| | |
|---|---|
| **Navigate** | Click a step block to jump to it. Click empty timeline to jump to that time. Drag the timeline or the playhead in the section strip to scrub. The mouse wheel also scrubs. |
| **Speed** | 1×, ¾, ½ and ¼, with pitch preserved (keys `1`–`4`). |
| **Practice** | *Loop phrase* repeats the current 8-count (`L`). *Tap sounds* plays a synthesized tap shoe sound for every tap (`C`). While paused, clicking a step plays its sounds at the current speed. |
| **Volume** | Separate sliders for the music and for the tap sounds (saved between sessions). Turn the music down to hear only the feet. |
| **Keys** | `Space` play/pause · `←/→` previous/next step · `Shift+←/→` previous/next phrase · `Home` start |
| **Level** | Switch between the generated levels without losing your position. |

### Feet notation (GUI and video)
The feet are seen from above with the toes up. Every sound lights the part of the foot that makes it, and a mark shows how:

| region | sounds | mark |
|---|---|---|
| toe (ball + toes) | toe, ball, change, land | ring: strike |
| toe | brush / spank | arrow toward the toes / toward the heel |
| toe | scrape | arrow outward |
| toe | hop / leap | up arrow / arc toward the other foot |
| heel | heel, dig, scuff, chug | ring (dig: gold), arrow forward for scuff and chug |
| whole foot | step, stamp, stomp, jump | rings (stamp/stomp in gold, stomp adds a lift arrow) |

So Toe Heel lights the toe first and then the heel. A dashed outline previews the next part of each foot to strike, and a shadow plus the word WEIGHT shows which foot carries the weight. The styles are defined once in `vocabulary.ACTION_STYLE` and used by both the GUI and the video renderer.

### Tap sounds
`gui/static/taps.js` synthesizes an approximation of each action in the browser (Web Audio), so you can hear what the routine will sound like when danced:

- **Plate strike:** a very short burst ringing a few metallic resonances. The toe plate is smaller and brighter; the heel plate is bigger and lower.
- **Floor thump:** added when weight goes down (step, ball change, hop, land, stamp…). Stamp and jump are the heaviest.
- **Whole foot:** step, stamp and stomp are a toe and heel flam a few milliseconds apart.
- **Glancing sounds:** brush, spank, scuff and scrape have a swish that leads into a light tick on the count. Spank is shorter and brighter than brush; scrape is long.
- **Variation:** each tap varies slightly, the two shoes are tuned a little apart and panned left and right, and accented steps are louder.

Sounds are scheduled about 120 ms ahead on the audio clock, so they stay in time at every speed. The taps keep their natural length when the music is slowed down. A compressor and a soft limiter keep dense advanced passages from clipping.

## Android TV app

`android-tv/` is an app for Android TV (built for an NVIDIA Shield 2019, Android 11). It shows the same player as the GUI, full screen, at 720p, 1080p or 4K, and you drive it with the remote. See [android-tv/README.md](android-tv/README.md) to build and install it.

Send a song to the TV (adb over USB or the network), with all its levels:

```
tapdance export out/song.beginner.tap.json --adb            # or: tapdance export song.mp3 --adb
tapdance export <song> --adb --audio original               # the original download (~2.7 MB opus) instead of the WAV (~33 MB)
```

Without `--adb` the song folder is written to `out/tv/<song>/`. Copy it to `TapDance/` on the TV's storage or to a USB drive.

## Tests

```bash
.venv/Scripts/python -m pytest -q
```

The tests check that moves tile the song without overlaps, that every level respects its speed limit at 70, 120 and 170 BPM, that harder levels are busier, that routines are deterministic per seed, and that repeated sections repeat their choreography. They also run analysis, a script round-trip and a short render on the synthetic demo song.

## Ideas for next steps
- Swing / shuffle feel detection (tap is often on swung eighths), and 3/4 time (waltz clog).
- Use strong onsets (hits, breaks) for accents and stop-time.
- Optional LLM pass that names the combos and writes teaching cues.
- A teaching mode: the video slowed to 75 % with each combo looped.

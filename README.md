# ticktock

A command-line tool that listens to a mechanical clock through your microphone (or a WAV recording) and measures its **beat error** — the asymmetry between the "tick" and "tock" halves of the pendulum's swing — in real time.

Beat error is the primary diagnostic for whether a pendulum clock is hanging in beat. A clock that is out of beat runs unreliably and may stop; bringing the error close to zero (usually by shimming the case) is one of the first adjustments any horologist makes.

## What it measures

For each pendulum swing, ticktock prints:

- **Interval** — seconds between this tick and the previous one.
- **BE** — signed beat error in milliseconds. Alternating intervals are labelled A and B by parity from the first interval ever seen; `BE = mean(A) − mean(B)`. A positive value means the A half of the swing is longer than the B half; the sign tells you which way to shim the case.
- **avg** — a rolling average beat error over the last 20 intervals.

Example output from a wall regulator with the mic taped inside the case:

```
  19:17:41  1.125s  BE:     ---  avg:     ---
  19:17:44  1.102s  BE:   +22.5ms  avg:     ---
  19:17:46  1.092s  BE:   -10.5ms  avg:     ---
  19:17:49  1.102s  BE:   -10.4ms  avg:    +6.0ms
  19:17:52  1.089s  BE:   -13.1ms  avg:    -0.3ms
  19:17:54  1.096s  BE:    -7.4ms  avg:    +1.6ms
  19:17:57  1.096s  BE:    -0.0ms  avg:    +0.2ms
```

## Prerequisites

- macOS (the live-audio path uses PortAudio via `sounddevice`; file replay works anywhere)
- Python 3.12+
- [`uv`](https://github.com/astral-sh/uv) for dependency management
- PortAudio: `brew install portaudio`

## Install

```bash
uv sync
```

## Usage

### Listen live from the microphone

```bash
uv run ticktock
```

The first 3 seconds are a calibration phase. After that, beat errors print as they are measured. Stop with `Ctrl-C`.

### Pick a specific input device

```bash
uv run ticktock --list-devices
uv run ticktock --device 2
```

### Record live audio to a WAV file

```bash
uv run ticktock --record my_clock.wav
```

Writes a mono 44.1 kHz 16-bit PCM WAV on exit. The file can be replayed through the tool later, which is useful for iterating on the algorithm without sitting next to the clock.

### Replay a recording offline

```bash
uv run ticktock --input my_clock.wav
```

Accepts mono or stereo WAV at any sample rate. Timestamps in the output are file-relative (`MM:SS.mmm`) instead of wall-clock. The first 3 seconds of the file are used for calibration; the calibration estimator is adaptive and handles windows that already contain ticks, so you don't need to capture silence at the start.

### Show a chart at the end

```bash
uv run ticktock --input my_clock.wav --plot
```

Opens a matplotlib window with two panels:

- **Top** — the smoothed signal envelope over time, the detection threshold, and a marker on every tick the tool locked onto. Use this to check mic placement: a well-placed mic produces one clean, unambiguous peak per tick.
- **Bottom** — signed beat error per tick plus the rolling average. Use this to see drift and asymmetry over the session.

## How it works

1. **Calibration (3s):** a detection threshold and peak prominence are derived from the first few seconds of audio. The estimator handles both silent and already-ticking calibration windows — the threshold lands in the gap between the noise floor and the tick level.
2. **Processing pipeline (per 1s chunk):**
   - 4th-order Butterworth high-pass at 500 Hz removes room rumble and HVAC; mechanical clicks are broadband up to several kHz, so the sharp transients survive.
   - 15 ms moving-RMS envelope smoothing turns each tick into a single broad bump.
   - `scipy.signal.find_peaks` returns every candidate above threshold/prominence.
   - **Refractory pass:** walk peaks in time order, keep the first, suppress anything within 300 ms of it. This locks onto the escapement **drop** event (the sharpest, most timing-stable sub-event of a tick) rather than whichever sub-event happens to be loudest on a given beat. Without this, occasional swaps between "drop louder" and "impulse louder" would inject jitter equal to the drop-to-impulse gap.
   - Filter state and a 100 ms audio overlap carry across chunks so peaks that straddle a chunk boundary are detected exactly once.
3. **Beat error:** intervals are labelled A/B by parity. Instantaneous BE is `latest-A − latest-B`; the rolling average is `mean(A) − mean(B)` over the last 20 intervals. Intervals more than 15% from the running median are rejected as outliers.

## Mic placement tips

Mic placement matters more than any algorithm tweak. The goal is **one clean, unambiguous peak per tick**, which you can verify with `--plot`.

- Tape the mic inside the case, close to the escapement (behind the dial, at the top of the movement). Higher in the case is better than lower — the pendulum bob itself is almost silent.
- Prefer a wooden side panel over the back panel or the glass door. The side panel damps the mic mechanically and gives a single clean impulse; the back panel can resonate and the glass door reflects sound.
- Keep the mic away from chains and weights — chain links occasionally click on the sprocket.
- If the movement has a strike train, position the mic where the escapement is loud relative to the strike hammers.

After any mic move, re-run with `--plot` and zoom the top panel to a single tick. One peak per tick is good; two peaks means try a different spot.

## Project layout

```
src/ticktock/
├── cli.py          Entry point, arg parsing, main loop, display formatting
├── audio.py        AudioStream (live mic) and FileAudioSource (WAV replay)
├── processing.py   High-pass filter, envelope smoothing, peak detection, calibration
├── analysis.py     BeatAnalyzer — intervals to signed beat error, outlier rejection
└── plot.py         matplotlib chart (envelope + tick markers, BE timeline)
```

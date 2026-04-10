# Implementation Plan: ticktock — Clock Beat Error Monitor

## Context

Build a Python CLI tool from scratch (greenfield) that uses the MacBook microphone to detect grandfather clock ticks and calculate **Beat Error** in real-time. The spec is in `docs/01-concept.md`. No code exists yet.

## Project Structure

```
ticktock/
├── pyproject.toml              # uv-managed, hatchling build
├── docs/01-concept.md          # existing spec
└── src/ticktock/
    ├── __init__.py             # version only
    ├── __main__.py             # python -m ticktock entry
    ├── cli.py                  # arg parsing, main loop, display
    ├── audio.py                # sounddevice stream management
    ├── processing.py           # filter, envelope, peak detection
    └── analysis.py             # beat error math, rolling stats
```

## Dependencies

- `sounddevice>=0.5`, `numpy>=2.0`, `scipy>=1.14`
- Prerequisite: `brew install portaudio` (required by sounddevice)

## Implementation Steps

### Step 1: Scaffolding + Device Listing
- Create `pyproject.toml` with dependencies and `ticktock = "ticktock.cli:main"` entry point
- Create `src/ticktock/__init__.py`, `__main__.py`
- Implement `audio.py`: `AudioStream` class with `list_devices()` static method
- Implement `cli.py` with `--list-devices` argument
- **Verify**: `uv run ticktock --list-devices` prints audio devices

### Step 2: Audio Capture
- Complete `AudioStream`: `open()`, `read_chunk()`, `close()`, context manager
  - Blocking reads via `sd.InputStream.read()` (not callbacks — simpler for sequential 1s chunks)
  - Mono, 44100 Hz, returns 1D float64 array
- Implement `processing.py`: `design_highpass()` (Butterworth 500Hz, order 4) and `process_chunk()` (filter → normalize → abs envelope)
- **Verify**: Run near clock, print max amplitude per chunk to confirm mic picks up ticks

### Step 3: Peak Detection + Calibration
- `processing.py`: Add `compute_noise_floor(chunks, ba)` — threshold = mean + 4*std of envelope over calibration data
- `processing.py`: Add `detect_peaks(envelope, threshold)` — wraps `scipy.signal.find_peaks` with `distance=0.4s`, `prominence=0.3`
- `cli.py`: 3-second calibration phase (3 × `read_chunk()`), then print peak timestamps/intervals
- **Verify**: Intervals should cluster around ~1.0s

### Step 4: Beat Error + Continuous Loop
- Implement `analysis.py`: `BeatAnalyzer` class
  - `feed_peaks()`: converts peak indices to absolute timestamps, computes intervals, rejects outliers (±20% from expected beat), updates rolling deque
  - `_compute_beat_error()`: `|Δt_odd - Δt_even|` in milliseconds
  - `_compute_rolling_beat_error()`: average over rolling window (20 beats)
  - Cross-chunk continuity via `_last_peak_time` carried between chunks
- Complete `cli.py` main loop: display interval, beat error, rolling avg, ASCII signal meter
- Ctrl+C handling via `signal.SIGINT` flag + context manager cleanup
- **Verify**: End-to-end test with actual clock

### Step 5: Polish
- Handle edge cases: no peaks in chunk (print warning), stream errors, bad device index
- Add `--device`, `--expected-beat`, `--calibration` CLI args
- Add `--debug` flag for troubleshooting (prints raw peak count per chunk)

## Key Design Decisions

- **Blocking reads over callbacks**: Sequential 1s chunks don't benefit from callback complexity
- **`lfilter` not `filtfilt`**: Real-time chunk processing; 500Hz high-pass transient settles in ~2ms, negligible
- **4-sigma noise threshold**: Conservative starting point; can expose `--threshold-factor` if needed
- **`deque(maxlen=20)`** for rolling window: Simple, bounded memory

## Critical Files

| File | Role |
|------|------|
| `pyproject.toml` | Project definition, deps, entry point |
| `src/ticktock/cli.py` | Main loop, orchestration, display |
| `src/ticktock/processing.py` | Signal processing pipeline |
| `src/ticktock/analysis.py` | Beat error math, rolling stats |
| `src/ticktock/audio.py` | Sounddevice stream management |

## Verification

1. `uv run ticktock --list-devices` — lists audio devices
2. `uv run ticktock` near a ticking clock — should show calibration, then continuous beat readings
3. Beat error values should stabilize after ~10 beats as rolling average kicks in
4. Ctrl+C should exit cleanly

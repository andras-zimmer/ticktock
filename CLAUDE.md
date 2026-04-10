# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

**ticktock** is a Python CLI tool that measures the **beat error** of a mechanical pendulum clock from microphone input or a WAV file recording. Beat error is the signed asymmetry between the "tick" and "tock" halves of the pendulum's swing, in milliseconds.

See `README.md` for user-facing documentation. This file focuses on what's needed to make code changes.

## Prerequisites

- macOS with PortAudio: `brew install portaudio`
- Python 3.12+ with `uv` for dependency management

## Commands

```bash
uv sync                                    # Install dependencies
uv run ticktock --list-devices             # List audio input devices
uv run ticktock                            # Live beat error monitor
uv run ticktock --record out.wav           # Live + record to WAV
uv run ticktock --input file.wav           # Replay a recording offline
uv run ticktock --input file.wav --plot    # Replay + show matplotlib chart
```

## Module layout

- **`src/ticktock/cli.py`** — entry point, arg parsing, calibration/main-loop orchestration, display formatting, optional WAV recording, optional end-of-run plot.
- **`src/ticktock/audio.py`** — `AudioStream` (live mic via `sounddevice.InputStream`) and `FileAudioSource` (WAV replay via `scipy.io.wavfile`). Both expose the same context-manager + `read()` interface; both return 1D float64 mono arrays. `FileAudioSource` accepts any sample rate; its `sample_rate` attribute is populated on `__enter__`.
- **`src/ticktock/processing.py`** — `calibrate()` (threshold + prominence from calibration audio) and `SignalProcessor` (stateful: Butterworth high-pass, envelope smoothing, peak detection, refractory-period pass, cross-chunk filter/overlap state).
- **`src/ticktock/analysis.py`** — `BeatAnalyzer`: peaks → timestamps → intervals → signed beat error with outlier rejection and rolling average.
- **`src/ticktock/plot.py`** — matplotlib chart generation (envelope + tick markers panel, signed-BE panel). Called at end-of-run when `--plot` is set. `matplotlib` is lazy-imported inside `generate_plot()`.

## Signal pipeline

Per 1-second chunk, `SignalProcessor.process(chunk, threshold, prominence)`:

1. Prepends a 100 ms overlap buffer from the previous chunk so peaks straddling a chunk boundary are still seen whole.
2. Runs a 4th-order Butterworth high-pass at 500 Hz using `lfilter` with carried state (`lfilter_zi`) — not `filtfilt`, because processing is chunked and we need continuity across chunks.
3. Computes a 15 ms moving-RMS envelope (squared signal → boxcar convolve → sqrt). This turns each tick into a single broad bump.
4. Calls `scipy.signal.find_peaks` with `height=threshold, prominence=prominence` — **no `distance=` argument**. Scipy's `distance` keeps the *tallest* peak in each window, which is the wrong rule for us.
5. **Refractory pass:** walks peaks in time order, keeps the first, and suppresses any peak within `REFRACTORY_PERIOD_SEC = 0.3` of it. State (`_samples_seen`, `_last_kept_abs`) is carried across chunks so a peak at the start of one chunk can be suppressed by a peak near the end of the previous one.
6. Returns `(peak_indices, peak_heights, envelope)` — all re-indexed to the start of the new (post-overlap) portion of the chunk.

The refactoring to first-peak-wins (vs. scipy's default tallest-peak-wins) was done because deadbeat escapements produce several audible sub-events per tick (drop, impulse, reverberation) spread over a few tens of ms. The **drop** event (metal-on-metal impact as a tooth lands on the locking face of a pallet) is the sharpest and most timing-stable reference; whichever sub-event is loudest can flip from beat to beat and inject jitter equal to the drop-to-impulse gap. See the comment block on `REFRACTORY_PERIOD_SEC` in `processing.py` for the full rationale.

## Calibration

`calibrate(chunks, sample_rate)` runs on the first 3 seconds of audio and returns `(threshold, prominence)`. The estimator is adaptive and works whether or not the calibration window contains ticks:

- Noise floor: `mean + 8·std` of the envelope values below the median (guaranteed to be between-tick silence).
- Tick level: 99th percentile of the envelope.
- If `tick_level > 5 × noise_floor` (calibration contains ticks), the threshold is placed at `0.4 × tick_level` — well into the gap between spurious bumps and real ticks. Otherwise it falls back to the noise floor.
- `prominence = 0.5 × threshold`.

After calibration, the calibration chunks are re-fed through `SignalProcessor.process()` once (discarding the output) to warm up the filter state and overlap buffer. This avoids a spurious startup transient on the first main-loop chunk.

## Beat error (`BeatAnalyzer`)

Beat error is **signed**. The first interval ever seen is labelled A, the second B, the third A, and so on. Parity is tracked via a global counter (`_total_intervals`) that is independent of the rolling deque's eviction, so the A/B labelling stays consistent as the window slides.

- **Instantaneous BE:** `intervals[-1] - intervals[-2]` with a sign flip when the newest interval is a B, so the result is always oriented as `A − B`.
- **Rolling average BE:** `mean(A intervals) − mean(B intervals)` over the last 20 intervals, reported once there are ≥4 intervals.
- **Outlier rejection:** any interval more than 15% from the rolling median is skipped (not added to the deque), BUT `_last_peak_time` is still updated so that one rejected interval doesn't cause a death-spiral of growing gaps that all get rejected.

A positive BE means the "A" half of the swing is longer, telling the user which way to shim.

## Audio format notes

- Live input: `sounddevice.InputStream` is configured with `dtype='float32'` (its constraint), then `AudioStream.read()` upcasts to float64.
- File input: `FileAudioSource` reads any WAV via `scipy.io.wavfile.read`, downmixes stereo → channel 0, and normalizes integer PCM to `[-1.0, 1.0]` float64. Short trailing chunks are zero-padded so downstream shape is stable. `read()` raises `EOFError` when the file is exhausted; the main loop catches this to exit cleanly.
- Recording: `--record` accumulates chunks during the run and writes a mono 44.1 kHz 16-bit PCM WAV on exit (float64 → clip → int16). This format round-trips exactly through `FileAudioSource`.

## Plot

`plot.generate_plot(envelope, sample_rate, threshold, beat_records, envelope_start)` draws two stacked matplotlib panels and calls `plt.show()` (blocking). The `envelope_start` parameter is the absolute time (seconds) corresponding to envelope sample 0 — typically `CALIBRATION_SECONDS` because the envelope is only collected from the first main-loop chunk onward. Without this offset, the tick markers (which use absolute `record["time"]`) would be indexed incorrectly into the envelope array.

Envelope is downsampled by a factor of 20 for display — still >2 kHz effective rate, more than enough resolution for the ~15 ms tick bumps.

## Things to keep in mind when editing

- Don't re-add `distance=` to the `find_peaks` call in `processing.py` — it would break the first-peak-wins semantics.
- The sample rate is dynamic throughout the pipeline (`SignalProcessor` and `BeatAnalyzer` take it as a constructor argument, `FileAudioSource` exposes it after `__enter__`). Don't hard-code 44100.
- When adding state to `SignalProcessor`, make sure it's reset per-instance and handles cross-chunk continuity correctly — the overlap buffer, filter state (`_zi`), and refractory state (`_samples_seen`, `_last_kept_abs`) are all examples of state that must persist between `process()` calls.
- `BeatAnalyzer`'s A/B parity depends on `_total_intervals`, not the deque length — changing the deque size won't affect which interval is an A.
- The main CLI loop wraps `stream.read()` in a `try/except EOFError` so file input terminates cleanly at end-of-file.

## Specs (historical)

- `docs/01-concept.md` — original project specification
- `docs/implementation_plan.md` — initial step-by-step plan (now superseded by the actual code)

import numpy as np
from scipy.signal import butter, lfilter, lfilter_zi, find_peaks

# Butterworth high-pass filter parameters
HP_CUTOFF = 500.0  # Hz
HP_ORDER = 4

# Refractory period after an accepted peak: any subsequent peak within this
# window is ignored. This implements a FIRST-PEAK-WINS rule per tick.
#
# Why first-peak-wins rather than tallest-peak-wins (scipy's default): a
# deadbeat escapement produces several audible sub-events per tick — the
# drop (tooth slamming into the locking face), the impulse (tooth sliding
# up the impulse face), and any case/mechanism reverberation — spread over
# a few tens of ms. The drop is a metal-on-metal impact that happens at a
# precise angular position of the pendulum, making it the sharpest and
# most timing-stable reference event. The impulse is a gradual force whose
# timing shifts with pendulum amplitude. If we let the loudest peak in a
# cluster win, a tick-to-tick swap between "drop louder" and "impulse
# louder" injects jitter equal to the drop-to-impulse gap (~10-200ms).
# Locking onto the first peak instead gives consistent timing regardless
# of which sub-event is currently loudest.
#
# Must be shorter than the fastest tick period we want to detect (0.3s is
# safe down to mantle clocks ~0.5s period) but longer than the total span
# of escapement sub-events (~100ms worst case).
REFRACTORY_PERIOD_SEC = 0.3

# Envelope smoothing window. A mechanical tick lasts ~5-30ms; smoothing over
# ~15ms turns the noisy sample-level |filtered| into a single broad bump per
# tick so find_peaks sees one peak per tick instead of thousands of micro-peaks.
ENVELOPE_WINDOW_SEC = 0.015

# Overlap between consecutive chunks (seconds).
# Must exceed the envelope window so smoothing doesn't get truncated at seams.
OVERLAP_SEC = 0.1


def _make_filter(sample_rate: int):
    return butter(HP_ORDER, HP_CUTOFF / (sample_rate / 2), btype="high")


def _smooth_envelope(signal: np.ndarray, window_samples: int) -> np.ndarray:
    """Moving RMS over `window_samples`. Output has same length as input."""
    squared = signal * signal
    kernel = np.ones(window_samples) / window_samples
    smoothed = np.convolve(squared, kernel, mode="same")
    return np.sqrt(smoothed)


def calibrate(chunks: list[np.ndarray], sample_rate: int) -> tuple[float, float]:
    """Compute peak detection threshold and prominence from calibration audio.

    Works whether or not the calibration window contains ticks:
      - Noise floor is estimated from samples below the envelope median
        (guaranteed to be between-tick silence — ticks are rare transients).
      - Tick level is estimated from the 99th percentile of the envelope
        (during a tick if the calibration contains any, or near the noise
        floor if it doesn't).
      - Threshold is placed well above noise and well below tick level.

    Returns (threshold, prominence).
    """
    b, a = _make_filter(sample_rate)
    window = max(1, int(ENVELOPE_WINDOW_SEC * sample_rate))
    envelopes = []
    for chunk in chunks:
        filtered = lfilter(b, a, chunk)
        envelopes.append(_smooth_envelope(filtered, window))
    all_env = np.concatenate(envelopes)

    median = float(np.median(all_env))
    quiet = all_env[all_env <= median]
    noise_mean = float(np.mean(quiet))
    noise_std = float(np.std(quiet))
    noise_floor = noise_mean + 8.0 * noise_std

    tick_level = float(np.percentile(all_env, 99))

    # If the calibration contains ticks, tick_level >> noise_floor and we
    # place the threshold at a fraction of the tick level (well into the
    # gap between spurious bumps and real ticks). Otherwise (truly silent
    # calibration), fall back to the noise floor.
    if tick_level > 5.0 * noise_floor:
        threshold = 0.4 * tick_level
    else:
        threshold = noise_floor

    prominence = threshold * 0.5
    return threshold, prominence


class SignalProcessor:
    """Stateful signal processor that carries filter state and overlap between chunks."""

    def __init__(self, sample_rate: int):
        self.sample_rate = sample_rate
        self._b, self._a = _make_filter(sample_rate)
        # Initialize filter state so the first sample doesn't cause a transient
        self._zi = lfilter_zi(self._b, self._a) * 0.0
        self._envelope_window = max(1, int(ENVELOPE_WINDOW_SEC * sample_rate))
        self._overlap_samples = int(OVERLAP_SEC * sample_rate)
        self._refractory_samples = int(REFRACTORY_PERIOD_SEC * sample_rate)
        self._prev_tail: np.ndarray | None = None  # raw audio tail from previous chunk
        # Absolute sample counter and last-kept-peak tracking for the
        # refractory pass. The counter increments by len(chunk) per call
        # so peak indices can be compared across chunk boundaries.
        self._samples_seen = 0
        self._last_kept_abs: int = -(10**18)

    def process(
        self, chunk: np.ndarray, threshold: float, prominence: float
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Process one audio chunk with overlap and continuous filter state.

        Returns (peak_indices, peak_heights, envelope) where indices and
        envelope are relative to the start of the *new* chunk (not the overlap
        region).
        """
        # Build the working buffer: overlap from previous chunk + new chunk
        if self._prev_tail is not None:
            buf = np.concatenate([self._prev_tail, chunk])
            overlap_len = len(self._prev_tail)
        else:
            buf = chunk
            overlap_len = 0

        # Save tail of this chunk for next iteration
        self._prev_tail = chunk[-self._overlap_samples:]

        # Filter with carried state
        filtered, self._zi = lfilter(self._b, self._a, buf, zi=self._zi)
        env = _smooth_envelope(filtered, self._envelope_window)

        # Find all candidate peaks above threshold/prominence. We deliberately
        # do NOT pass `distance=` to find_peaks — scipy's distance filter
        # keeps the TALLEST peak in each window, which is the wrong rule for
        # us (see REFRACTORY_PERIOD_SEC above). The refractory pass below
        # enforces first-peak-wins instead.
        peaks, props = find_peaks(env, height=threshold, prominence=prominence)
        heights = props["peak_heights"]

        # Keep only peaks that fall in the new portion (past the overlap)
        mask = peaks >= overlap_len
        peaks = peaks[mask] - overlap_len  # re-index relative to chunk start
        heights = heights[mask]

        # Refractory pass: walk peaks in time order, keep the first, and
        # suppress any peak within `_refractory_samples` of it. State is
        # carried across chunks via `_last_kept_abs` so a peak at the start
        # of this chunk can be suppressed by a peak near the end of the
        # previous chunk.
        kept_peaks: list[int] = []
        kept_heights: list[float] = []
        for p_rel, h in zip(peaks, heights):
            p_abs = self._samples_seen + int(p_rel)
            if p_abs - self._last_kept_abs >= self._refractory_samples:
                kept_peaks.append(int(p_rel))
                kept_heights.append(float(h))
                self._last_kept_abs = p_abs

        self._samples_seen += len(chunk)

        chunk_env = env[overlap_len:]  # envelope for the new portion only
        return (
            np.array(kept_peaks, dtype=int),
            np.array(kept_heights, dtype=float),
            chunk_env,
        )

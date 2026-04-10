from collections import deque

# Outlier rejection: discard intervals that deviate more than 15% from the median
OUTLIER_TOLERANCE = 0.15

# Rolling window size for smoothing beat error
ROLLING_WINDOW = 20


class BeatAnalyzer:
    """Turns detected peaks into timestamped beat-error records.

    Beat error is reported SIGNED. Intervals alternate between two types
    (tick-tock and tock-tick); we call the first interval we ever see "A"
    and the second "B", and define beat error as `mean(A) - mean(B)`. The
    sign therefore tells you consistently which half of the swing is longer,
    which is what you need to know when shimming a case to bring it in beat.
    A positive value means the "A" half of the swing (whichever you hear
    first after starting the tool) takes longer than the "B" half.
    """

    def __init__(self, sample_rate: int):
        self.sample_rate = sample_rate
        self._last_peak_time: float | None = None
        self._intervals: deque[float] = deque(maxlen=ROLLING_WINDOW)
        # Total number of intervals ever appended (including those that have
        # since aged out of the deque). Used to track A/B parity consistently.
        self._total_intervals = 0

    def _deque_is_type_a(self, deque_index: int) -> bool:
        """Is the interval at `deque_index` within self._intervals a type-A
        interval? We fix A = global index 0 (the very first interval we saw).
        """
        global_index = (self._total_intervals - len(self._intervals)) + deque_index
        return global_index % 2 == 0

    def feed(
        self, peak_indices: list[int] | "numpy.ndarray", chunk_start_time: float
    ) -> list[dict]:
        """Process peaks from one chunk. Returns a list of beat records.

        Each record: {
            "time": absolute timestamp of the peak (seconds),
            "interval": time since previous peak (seconds),
            "beat_error_ms": signed instantaneous beat error (ms) or None,
            "avg_beat_error_ms": signed rolling average beat error (ms) or None,
        }
        """
        results = []
        for idx in peak_indices:
            peak_time = chunk_start_time + idx / self.sample_rate

            if self._last_peak_time is not None:
                interval = peak_time - self._last_peak_time

                # Outlier rejection: skip interval but still update last_peak_time
                if len(self._intervals) >= 2:
                    median = float(sorted(self._intervals)[len(self._intervals) // 2])
                    if abs(interval - median) / median > OUTLIER_TOLERANCE:
                        self._last_peak_time = peak_time
                        continue

                self._intervals.append(interval)
                self._total_intervals += 1

                beat_error_ms = None
                avg_beat_error_ms = None

                if len(self._intervals) >= 2:
                    # Instantaneous signed BE = (latest A-interval) - (latest B-interval).
                    # Equivalently: raw diff with a sign flip when the newest
                    # interval is a B (so the result is always oriented A-minus-B).
                    raw = self._intervals[-1] - self._intervals[-2]
                    latest_is_a = self._deque_is_type_a(len(self._intervals) - 1)
                    signed = raw if latest_is_a else -raw
                    beat_error_ms = signed * 1000.0

                if len(self._intervals) >= 4:
                    # Rolling average: mean(A) - mean(B) over the window.
                    a_vals = [
                        v for i, v in enumerate(self._intervals) if self._deque_is_type_a(i)
                    ]
                    b_vals = [
                        v for i, v in enumerate(self._intervals) if not self._deque_is_type_a(i)
                    ]
                    if a_vals and b_vals:
                        avg_beat_error_ms = (
                            sum(a_vals) / len(a_vals) - sum(b_vals) / len(b_vals)
                        ) * 1000.0

                results.append(
                    {
                        "time": peak_time,
                        "interval": interval,
                        "beat_error_ms": beat_error_ms,
                        "avg_beat_error_ms": avg_beat_error_ms,
                    }
                )

            self._last_peak_time = peak_time

        return results

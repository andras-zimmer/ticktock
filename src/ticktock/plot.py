import numpy as np


# Downsample envelope for display: keep every Nth sample.
# 44100 Hz / 20 = 2205 Hz effective rate; a 15ms tick = ~33 samples — clearly visible.
_DOWNSAMPLE = 20


def generate_plot(
    envelope: np.ndarray,
    sample_rate: int,
    threshold: float,
    beat_records: list[dict],
    envelope_start: float = 0.0,
) -> None:
    """Draw a two-panel chart summarising the run and call plt.show().

    Top panel: smoothed envelope over time with threshold line and tick markers.
    Bottom panel: signed beat error per tick with rolling average overlay.

    Parameters
    ----------
    envelope:
        Concatenated smoothed envelope for the entire run (one sample per
        audio sample, from the start of the first main-loop chunk).
    sample_rate:
        Audio sample rate in Hz.
    threshold:
        Peak detection threshold (horizontal line on the top panel).
    beat_records:
        List of dicts from BeatAnalyzer.feed(): keys "time", "interval",
        "beat_error_ms", "avg_beat_error_ms".
    envelope_start:
        Absolute time (seconds) of envelope sample 0. Typically CALIBRATION_SECONDS
        since the envelope is collected starting from the first main-loop chunk.
    """
    import matplotlib.pyplot as plt

    env_ds = envelope[::_DOWNSAMPLE]
    t_env = envelope_start + np.arange(len(env_ds)) * (_DOWNSAMPLE / sample_rate)

    tick_times = [r["time"] for r in beat_records]
    tick_heights = [
        float(envelope[
            max(0, min(round((r["time"] - envelope_start) * sample_rate), len(envelope) - 1))
        ])
        for r in beat_records
    ]

    be_times = [r["time"] for r in beat_records if r["beat_error_ms"] is not None]
    be_vals = [r["beat_error_ms"] for r in beat_records if r["beat_error_ms"] is not None]
    avg_times = [r["time"] for r in beat_records if r["avg_beat_error_ms"] is not None]
    avg_vals = [r["avg_beat_error_ms"] for r in beat_records if r["avg_beat_error_ms"] is not None]

    fig, (ax_env, ax_be) = plt.subplots(
        2, 1, figsize=(12, 6), sharex=False, layout="constrained"
    )

    # --- Top: envelope + threshold + tick markers ---
    ax_env.fill_between(t_env, env_ds, alpha=0.25, color="#4c9be8")
    ax_env.plot(t_env, env_ds, linewidth=0.7, color="#4c9be8", label="Envelope")
    ax_env.axhline(threshold, color="#e85c4c", linewidth=1.2, linestyle="--", label="Threshold")
    if tick_times:
        ax_env.scatter(
            tick_times, tick_heights,
            marker="^", s=60, color="#e8a020", zorder=3,
            label=f"Ticks ({len(tick_times)})",
        )
    ax_env.set_ylabel("Amplitude")
    ax_env.set_xlabel("Time (s)")
    ax_env.set_title("Signal envelope with detected ticks")
    ax_env.legend(loc="upper right", fontsize=8)
    ax_env.set_xlim(left=0)

    # --- Bottom: beat error timeline ---
    if be_vals:
        ax_be.scatter(be_times, be_vals, s=10, color="#4c9be8", alpha=0.6, zorder=2, label="Instantaneous BE")
    if avg_vals:
        ax_be.plot(avg_times, avg_vals, color="#e85c4c", linewidth=1.5, label="Rolling avg BE")
    ax_be.axhline(0, color="black", linewidth=0.8, linestyle=":")
    ax_be.set_ylabel("Beat error (ms)")
    ax_be.set_xlabel("Time (s)")
    ax_be.set_title("Signed beat error over time  (+ = A half longer)")
    ax_be.legend(loc="upper right", fontsize=8)
    ax_be.set_xlim(left=0)

    plt.show()

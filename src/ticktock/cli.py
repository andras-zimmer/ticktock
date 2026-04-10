import argparse
import time

import numpy as np
from scipy.io import wavfile

from ticktock.audio import (
    AudioStream,
    FileAudioSource,
    DEFAULT_SAMPLE_RATE,
    list_devices,
)
from ticktock.processing import calibrate, SignalProcessor
from ticktock.analysis import BeatAnalyzer

CALIBRATION_SECONDS = 3
CHUNK_DURATION = 1.0


def signal_bar(height: float, width: int = 20) -> str:
    """ASCII signal strength meter. height should be 0.0–1.0."""
    filled = int(min(max(height, 0.0), 1.0) * width)
    return "[" + "#" * filled + "." * (width - filled) + "]"


def format_time(record_time: float, use_wall_clock: bool) -> str:
    if use_wall_clock:
        return time.strftime("%H:%M:%S")
    # File-relative: MM:SS.mmm
    minutes = int(record_time // 60)
    seconds = record_time - minutes * 60
    return f"{minutes:02d}:{seconds:06.3f}"


def format_beat(
    record: dict, height: float, threshold: float, use_wall_clock: bool
) -> str:
    ts = format_time(record["time"], use_wall_clock)
    interval_str = f"{record['interval']:.3f}s"
    if record["beat_error_ms"] is not None:
        be_str = f"{record['beat_error_ms']:+7.1f}ms"
    else:
        be_str = "    ---"
    if record["avg_beat_error_ms"] is not None:
        avg_str = f"{record['avg_beat_error_ms']:+7.1f}ms"
    else:
        avg_str = "    ---"
    # Scale height relative to threshold: 1x threshold = 0%, 10x = 100%
    relative = (height / threshold - 1.0) / 9.0 if threshold > 0 else 0.0
    bar = signal_bar(relative)
    return f"  {ts}  {interval_str}  BE: {be_str}  avg: {avg_str}  {bar}"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="ticktock",
        description="Detect grandfather clock ticks and measure beat error.",
    )
    parser.add_argument(
        "--list-devices",
        action="store_true",
        help="List available audio input devices and exit.",
    )
    parser.add_argument(
        "--device",
        type=int,
        default=None,
        help="Audio input device index (use --list-devices to find it).",
    )
    parser.add_argument(
        "--input",
        type=str,
        default=None,
        metavar="PATH",
        help="Process a WAV file instead of live audio. "
        "Must be mono/stereo WAV at 44.1 kHz.",
    )
    parser.add_argument(
        "--record",
        type=str,
        default=None,
        metavar="PATH",
        help="Record live audio to a WAV file (mono, 44.1 kHz, 16-bit) "
        "while processing. Ignored when --input is set.",
    )
    parser.add_argument(
        "--plot",
        action="store_true",
        help="Show a chart of the signal envelope and beat error at the end of the run.",
    )
    return parser.parse_args(argv)


def save_recording(path: str, chunks: list[np.ndarray], sample_rate: int) -> None:
    if not chunks:
        return
    data = np.concatenate(chunks)
    # Convert float64 → int16 with clipping
    clipped = np.clip(data, -1.0, 1.0)
    int16 = (clipped * 32767.0).astype(np.int16)
    wavfile.write(path, sample_rate, int16)
    print(f"Saved recording to {path} ({len(data) / sample_rate:.1f}s)")


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)

    if args.list_devices:
        print(list_devices())
        return

    use_wall_clock = args.input is None
    recorded_chunks: list[np.ndarray] = []
    do_record = args.record is not None and args.input is None
    all_envelopes: list[np.ndarray] = []
    all_records: list[dict] = []

    if args.input is not None:
        source = FileAudioSource(args.input, chunk_duration=CHUNK_DURATION)
        print(f"Processing {args.input}...")
    else:
        source = AudioStream(device=args.device, chunk_duration=CHUNK_DURATION)

    with source as stream:
        sample_rate = stream.sample_rate
        analyzer = BeatAnalyzer(sample_rate)
        processor = SignalProcessor(sample_rate)

        # --- Calibration phase ---
        if args.input is not None:
            print(
                f"Input sample rate: {sample_rate} Hz. "
                f"Calibrating from first {CALIBRATION_SECONDS}s of file..."
            )
        else:
            print(
                f"Calibrating noise floor ({CALIBRATION_SECONDS}s) — "
                f"keep the room quiet..."
            )
        cal_chunks = []
        try:
            for _ in range(CALIBRATION_SECONDS):
                chunk = stream.read()
                cal_chunks.append(chunk)
                if do_record:
                    recorded_chunks.append(chunk)
        except EOFError:
            print("File too short for calibration.")
            return

        threshold, prominence = calibrate(cal_chunks, sample_rate)

        # Warm up the processor's filter state and overlap buffer by running
        # the calibration chunks through it. This prevents a spurious startup
        # transient on the first main-loop chunk.
        for chunk in cal_chunks:
            processor.process(chunk, threshold, prominence)

        print(
            f"Calibration done. Threshold: {threshold:.4f}  "
            f"Prominence: {prominence:.4f}"
        )
        print()
        if args.input is None:
            print("Listening for ticks...  (Ctrl-C to stop)")
        else:
            print("Processing file...")
        print("-" * 60)

        # --- Main loop ---
        chunk_index = 0
        last_beat_wall = time.monotonic()
        try:
            while True:
                try:
                    chunk = stream.read()
                except EOFError:
                    break

                if do_record:
                    recorded_chunks.append(chunk)

                chunk_start = CALIBRATION_SECONDS + chunk_index * CHUNK_DURATION

                peak_indices, peak_heights, chunk_env = processor.process(
                    chunk, threshold, prominence
                )
                records = analyzer.feed(peak_indices, chunk_start)

                if args.plot:
                    all_envelopes.append(chunk_env)
                    all_records.extend(records)

                now = time.monotonic()
                if (
                    use_wall_clock
                    and not records
                    and now - last_beat_wall > 2.5
                ):
                    print(f"  {time.strftime('%H:%M:%S')}  (no tick detected)")

                for i, record in enumerate(records):
                    h = peak_heights[i] if i < len(peak_heights) else 0.0
                    print(
                        format_beat(record, h, threshold, use_wall_clock)
                    )
                    last_beat_wall = now

                chunk_index += 1
        except KeyboardInterrupt:
            print("\nStopped.")

    if args.plot and all_envelopes:
        from ticktock.plot import generate_plot
        generate_plot(
            np.concatenate(all_envelopes),
            sample_rate,
            threshold,
            all_records,
            envelope_start=float(CALIBRATION_SECONDS),
        )

    if do_record:
        save_recording(args.record, recorded_chunks, sample_rate)

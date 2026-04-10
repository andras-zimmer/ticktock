import numpy as np
import sounddevice as sd
from scipy.io import wavfile

DEFAULT_SAMPLE_RATE = 44100
CHANNELS = 1
DTYPE = "float32"


def list_devices() -> str:
    return str(sd.query_devices())


class AudioStream:
    def __init__(
        self,
        device: int | None = None,
        chunk_duration: float = 1.0,
        sample_rate: int = DEFAULT_SAMPLE_RATE,
    ):
        self.device = device
        self.sample_rate = sample_rate
        self.chunk_duration = chunk_duration
        self.chunk_samples = int(chunk_duration * sample_rate)
        self._stream: sd.InputStream | None = None

    def __enter__(self):
        self._stream = sd.InputStream(
            samplerate=self.sample_rate,
            channels=CHANNELS,
            dtype=DTYPE,
            device=self.device,
            blocksize=self.chunk_samples,
        )
        self._stream.start()
        return self

    def __exit__(self, *exc):
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None

    def read(self) -> np.ndarray:
        """Read one chunk of audio. Returns 1D float64 mono array."""
        assert self._stream is not None, "Stream not open"
        data, _ = self._stream.read(self.chunk_samples)
        return data[:, 0].astype(np.float64)


class FileAudioSource:
    """Reads audio from a WAV file, exposing the same interface as AudioStream.

    Accepts mono or stereo WAV at any sample rate — the file's rate is exposed
    via the `sample_rate` attribute so downstream processing can adapt to it.
    Stereo files are downmixed to channel 0. Integer PCM is normalized to
    [-1.0, 1.0]. Raises EOFError from read() when the file is exhausted.
    """

    def __init__(self, path: str, chunk_duration: float = 1.0):
        self.path = path
        self.chunk_duration = chunk_duration
        self.sample_rate: int = 0  # populated in __enter__
        self.chunk_samples: int = 0
        self._data: np.ndarray | None = None
        self._cursor = 0

    def __enter__(self):
        rate, data = wavfile.read(self.path)
        self.sample_rate = int(rate)
        self.chunk_samples = int(self.chunk_duration * self.sample_rate)

        # Stereo → channel 0
        if data.ndim == 2:
            data = data[:, 0]

        # Normalize integer PCM to [-1.0, 1.0]
        if np.issubdtype(data.dtype, np.integer):
            max_val = float(np.iinfo(data.dtype).max)
            data = data.astype(np.float64) / max_val
        else:
            data = data.astype(np.float64)

        self._data = data
        self._cursor = 0
        return self

    def __exit__(self, *exc):
        self._data = None

    def read(self) -> np.ndarray:
        """Read one chunk from the file. Raises EOFError at end-of-file."""
        assert self._data is not None, "File not open"
        start = self._cursor
        end = start + self.chunk_samples
        if start >= len(self._data):
            raise EOFError
        chunk = self._data[start:end]
        self._cursor = end
        # If the last chunk is short, pad with zeros so downstream shape is stable.
        if len(chunk) < self.chunk_samples:
            padded = np.zeros(self.chunk_samples, dtype=np.float64)
            padded[: len(chunk)] = chunk
            chunk = padded
        return chunk

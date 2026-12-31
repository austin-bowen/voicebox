import os
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO

import numpy as np

from voicebox.audio import Audio
from voicebox.sinks.sink import Sink
from voicebox.tts.utils import get_audio_from_wav_file, sample_width_to_dtype
from voicebox.types import FileOrPath


@dataclass
class WaveFile(Sink):
    """
    Writes audio to a WAV file.

    Each instance makes one recording: the first call to :meth:`play` opens the
    file, and later calls add to the end of it. All audio must have the same
    sample rate.

    The file is complete and readable after each call to :meth:`play`, but it
    is kept open until :meth:`close` is called. Can also be used as a context
    manager, which closes the file on exit.

    To write a single clip to a file, see :func:`write_audio_to_wav`.

    Example:
        >>> with WaveFile('speech.wav') as sink:
        >>>     voicebox = SimpleVoicebox(sink=sink)
        >>>     voicebox.say('Hello, world!')
        >>>     voicebox.say('How are you?')  # Added to the same file

    Args:
        file (FileOrPath):
            The file to write to. If a path is given, the file will be opened
            in write mode. If a file-like object is given, it will be written
            to directly, and must be seekable to play more than one audio.
            It will not be closed by :meth:`close`.
        append (bool):
            Whether to keep the existing contents of the file, if it already
            exists, in which case the sample rates must match. If ``False``
            (default), an existing file will be replaced. Ignored if ``file``
            is a file-like object.
        sample_width (int):
            The number of bytes to use per sample. Must be 1, 2, or 4.
    """

    file: FileOrPath
    append: bool = False
    sample_width: int = 2

    _open_file: IO[bytes] | None = field(
        default=None, init=False, repr=False, compare=False
    )
    _writer: wave.Wave_write | None = field(
        default=None, init=False, repr=False, compare=False
    )
    _closed: bool = field(default=False, init=False, repr=False, compare=False)

    def __enter__(self) -> "WaveFile":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def play(self, audio: Audio) -> None:
        """
        Write the audio to the end of the recording.

        Raises:
            ValueError:
                If the sink is closed, the audio is invalid, or its sample rate
                does not match the audio already in the file.
        """

        if self._closed:
            raise ValueError("Cannot play audio; WaveFile is closed.")

        audio.check()

        if self._writer is None:
            self._open(audio)
        else:
            _check_sample_rates_match(audio, self._writer.getframerate(), self.file)
            self._write(_signal_to_bytes(audio.signal, self.sample_width))

    def close(self) -> None:
        """
        Close the file. No more audio can be played after this.

        Does nothing if already closed.
        """

        self._closed = True

        writer, self._writer = self._writer, None
        open_file, self._open_file = self._open_file, None

        try:
            if writer is not None:
                writer.close()
        finally:
            if open_file is not None:
                open_file.close()

    def _open(self, audio: Audio) -> None:
        """Open the file and write the first audio to it."""

        is_path = isinstance(self.file, (Path, str))

        # Do everything that could fail before replacing the existing file
        signal = audio.signal
        if is_path and self.append and os.path.isfile(self.file):
            signal = _prepend_existing_signal(audio, self.file)
        signal_bytes = _signal_to_bytes(signal, self.sample_width)

        if is_path:
            self._open_file = open(self.file, "wb")

        self._writer = wave.open(self._open_file or self.file, "wb")
        self._writer.setnchannels(1)
        self._writer.setsampwidth(self.sample_width)
        self._writer.setframerate(audio.sample_rate)

        self._write(signal_bytes)

    def _write(self, signal_bytes: bytes) -> None:
        # This also updates the length in the file header
        self._writer.writeframes(signal_bytes)

        if self._open_file is not None:
            self._open_file.flush()


def write_audio_to_wav(
    audio: Audio,
    file_or_path: FileOrPath,
    append: bool = False,
    sample_width: int = 2,
) -> None:
    audio.check()

    if isinstance(file_or_path, (Path, str)):
        file_or_path = str(file_or_path)
        needs_append = append and os.path.isfile(file_or_path)
    else:
        # file_or_path is file-like object
        needs_append = False

    if needs_append:
        signal = _prepend_existing_signal(audio, file_or_path)
    else:
        signal = audio.signal

    signal_bytes = _signal_to_bytes(signal, sample_width)

    with wave.open(file_or_path, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(sample_width)
        wav_file.setframerate(audio.sample_rate)
        wav_file.writeframes(signal_bytes)


def _prepend_existing_signal(audio: Audio, path: str | Path) -> np.ndarray:
    """Returns the signal in the existing WAV file followed by the audio's signal."""
    existing_audio = get_audio_from_wav_file(path)
    _check_sample_rates_match(audio, existing_audio.sample_rate, path)
    return np.concatenate([existing_audio.signal, audio.signal])


def _check_sample_rates_match(
    audio: Audio, existing_sample_rate: int, file: FileOrPath
) -> None:
    if audio.sample_rate != existing_sample_rate:
        raise ValueError(
            f"Cannot append audio to existing file {file}: "
            f"Sample rates do not match: "
            f"new={audio.sample_rate}; "
            f"existing={existing_sample_rate}"
        )


def _signal_to_bytes(signal: np.ndarray, sample_width: int) -> bytes:
    dtype = sample_width_to_dtype[sample_width]

    # Assuming signal is in range[-1, 1], scale to [-max_value, max_value)
    max_value = 2 ** (8 * sample_width - 1) - 1
    signal = signal.astype(np.float64)
    signal *= max_value
    return signal.astype(dtype).tobytes()

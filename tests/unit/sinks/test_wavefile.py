import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import numpy as np
from parameterized import parameterized

from voicebox.audio import Audio
from voicebox.sinks.wavefile import WaveFile, write_audio_to_wav
from voicebox.tts.utils import get_audio_from_wav_file
from voicebox.voiceboxes import SimpleVoicebox
from voicebox.voiceboxes.splitter import SimpleSentenceSplitter


def build_audio(*samples: float, sample_rate: int = 8000) -> Audio:
    return Audio(np.float32(samples), sample_rate)


class WaveFileTest(unittest.TestCase):
    def setUp(self):
        self.file = Mock()
        self.sink = WaveFile(self.file)

    def test_constructor_defaults(self):
        self.assertIs(self.sink.file, self.file)
        self.assertFalse(self.sink.append)
        self.assertEqual(2, self.sink.sample_width)

    def test_constructor(self):
        file = Mock()
        sink = WaveFile(file, append=True, sample_width=4)

        self.assertIs(sink.file, file)
        self.assertTrue(sink.append)
        self.assertEqual(4, sink.sample_width)


class WaveFilePlayTest(unittest.TestCase):
    def setUp(self):
        temp_dir = TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.path = Path(temp_dir.name) / "test.wav"

    def build_sink(self, *args, **kwargs) -> WaveFile:
        sink = WaveFile(*args, **kwargs)
        self.addCleanup(sink.close)
        return sink

    def assert_file_has(self, *samples: float, file=None) -> None:
        # Tolerance allows for 16-bit quantization
        result = get_audio_from_wav_file(file or self.path)
        self.assertEqual(8000, result.sample_rate)
        np.testing.assert_allclose(result.signal, samples, atol=1e-3)

    @parameterized.expand([(str,), (Path,)])
    def test_file_is_readable_after_each_play(self, path_type):
        sink = self.build_sink(path_type(self.path))

        sink.play(build_audio(0.1, 0.2))
        self.assert_file_has(0.1, 0.2)

        sink.play(build_audio(0.3))
        self.assert_file_has(0.1, 0.2, 0.3)

        sink.play(build_audio(0.4))
        self.assert_file_has(0.1, 0.2, 0.3, 0.4)

    def test_file_like_object(self):
        with BytesIO() as file:
            sink = self.build_sink(file)
            sink.play(build_audio(0.1))
            sink.play(build_audio(0.2))
            sink.close()

            self.assertFalse(file.closed)
            file.seek(0)
            self.assert_file_has(0.1, 0.2, file=file)

    def test_saves_all_chunks_of_split_text(self):
        tts = Mock()
        tts.get_speech.side_effect = [
            build_audio(0.1),
            build_audio(0.2),
            build_audio(0.3),
        ]
        voicebox = SimpleVoicebox(
            tts,
            effects=[],
            sink=self.build_sink(self.path),
            text_splitter=SimpleSentenceSplitter(),
        )

        voicebox.say("One. Two. Three.")

        self.assert_file_has(0.1, 0.2, 0.3)

    def test_replaces_existing_file_by_default(self):
        write_audio_to_wav(build_audio(0.1), self.path)

        sink = self.build_sink(self.path)
        self.assert_file_has(0.1)  # Not replaced until something is played

        sink.play(build_audio(0.2))
        self.assert_file_has(0.2)

    def test_append_keeps_existing_file(self):
        write_audio_to_wav(build_audio(0.1), self.path)

        sink = self.build_sink(self.path, append=True)
        sink.play(build_audio(0.2))
        sink.play(build_audio(0.3))

        self.assert_file_has(0.1, 0.2, 0.3)

    def test_append_creates_missing_file(self):
        sink = self.build_sink(self.path, append=True)
        sink.play(build_audio(0.1))
        self.assert_file_has(0.1)

    def test_append_with_different_sample_rate_leaves_file_unchanged(self):
        write_audio_to_wav(build_audio(0.1), self.path)
        sink = self.build_sink(self.path, append=True)

        with self.assertRaisesRegex(ValueError, "Sample rates do not match"):
            sink.play(build_audio(0.2, sample_rate=16000))

        self.assert_file_has(0.1)

    def test_sample_rate_change_raises_ValueError(self):
        sink = self.build_sink(self.path)
        sink.play(build_audio(0.1))

        with self.assertRaisesRegex(ValueError, "Sample rates do not match"):
            sink.play(build_audio(0.2, sample_rate=16000))

        sink.play(build_audio(0.3))
        self.assert_file_has(0.1, 0.3)

    def test_invalid_audio_leaves_existing_file_unchanged(self):
        write_audio_to_wav(build_audio(0.1), self.path)
        sink = self.build_sink(self.path)

        self.assertRaises(ValueError, sink.play, build_audio(2.0))

        self.assert_file_has(0.1)

    def test_context_manager_closes_file(self):
        with WaveFile(self.path) as sink:
            sink.play(build_audio(0.1))
            open_file = sink._open_file
            self.assertFalse(open_file.closed)

        self.assertTrue(open_file.closed)
        self.assertRaises(ValueError, sink.play, build_audio(0.2))
        self.assert_file_has(0.1)

        sink.close()  # Closing again does nothing

    def test_close_without_playing_does_not_create_file(self):
        WaveFile(self.path).close()
        self.assertFalse(self.path.exists())


class WriteAudioToWavTest(unittest.TestCase):
    @parameterized.expand(
        [
            (1, [-0.992188, 0.0, 0.492188, 0.992187]),
            (2, [-0.999970, 0.0, 0.499970, 0.999970]),
            (4, [-1.0, 0.0, 0.5, 1.0]),
        ]
    )
    def test(self, sample_width: int, expected_signal):
        audio = Audio(
            signal=np.float32([-1.0, 0.0, 0.5, 1.0]),
            sample_rate=44100,
        )

        with BytesIO() as file:
            write_audio_to_wav(audio, file, sample_width=sample_width)
            file.seek(0)

            result = get_audio_from_wav_file(file)

        expected_audio = Audio(
            signal=np.float32(expected_signal),
            sample_rate=audio.sample_rate,
        )

        self.assertEqual(result, expected_audio)

    def test_append(self):
        with TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "test.wav"
            write_audio_to_wav(build_audio(0.1), path, append=True)
            write_audio_to_wav(build_audio(0.2), path, append=True)

            result = get_audio_from_wav_file(path)

        np.testing.assert_allclose(result.signal, [0.1, 0.2], atol=1e-3)

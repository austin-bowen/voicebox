import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import numpy as np
from piper_tts import AudioChunk, PiperVoice, SynthesisConfig

from voicebox.ssml import SSML
from voicebox.tts.pipertts import PiperTTS


class PiperTTSTest(unittest.TestCase):
    def setUp(self):
        self.sample_rate = 22050

        self.voice = Mock(PiperVoice)
        self.voice.config = Mock(sample_rate=self.sample_rate)
        self.voice.synthesize.return_value = iter(
            [
                self._build_chunk([0.0, 0.1, 0.2]),
                self._build_chunk([-0.3, -0.4]),
            ]
        )

        self.syn_config = SynthesisConfig(length_scale=2.0)

        self.tts = PiperTTS(self.voice, self.syn_config)

    def test_constructor_defaults(self):
        tts = PiperTTS(self.voice)

        self.assertIs(tts.voice, self.voice)
        self.assertIsNone(tts.syn_config)

    def test_constructor(self):
        self.assertIs(self.tts.voice, self.voice)
        self.assertIs(self.tts.syn_config, self.syn_config)

    def test_sample_rate_property(self):
        self.assertEqual(self.sample_rate, self.tts.sample_rate)

    @patch("voicebox.tts.pipertts.PiperVoice.load")
    def test_build_defaults(self, mock_load):
        tts = PiperTTS.build("model.onnx")

        self.assertIsInstance(tts, PiperTTS)
        self.assertIs(tts.voice, mock_load.return_value)
        self.assertIsNone(tts.syn_config)

        mock_load.assert_called_once_with(
            "model.onnx",
            config_path=None,
            use_cuda=False,
        )

    @patch("voicebox.tts.pipertts.PiperVoice.load")
    def test_build(self, mock_load):
        model_path = Path("model.onnx")

        tts = PiperTTS.build(
            model_path,
            use_cuda=True,
            syn_config=self.syn_config,
            config_path="config.json",
        )

        self.assertIs(tts.voice, mock_load.return_value)
        self.assertIs(tts.syn_config, self.syn_config)

        mock_load.assert_called_once_with(
            model_path,
            config_path="config.json",
            use_cuda=True,
        )

    @patch("voicebox.tts.pipertts.download_voice")
    def test_download_voice_defaults(self, mock_download_voice):
        mock_download_voice.return_value = "en_US-lessac-medium"

        result = PiperTTS.download_voice(
            language="en_US",
            voice="lessac",
            quality="medium",
        )

        self.assertEqual(Path.cwd() / "en_US-lessac-medium.onnx", result)

        mock_download_voice.assert_called_once_with(
            "en_US-lessac-medium",
            Path.cwd(),
            force_redownload=False,
        )

    @patch("voicebox.tts.pipertts.download_voice")
    def test_download_voice_creates_download_dir(self, mock_download_voice):
        mock_download_voice.return_value = "en_US-lessac-medium"

        with TemporaryDirectory() as temp_dir:
            download_dir = Path(temp_dir) / "nested" / "voices"

            result = PiperTTS.download_voice(
                language="en_US",
                voice="lessac",
                quality="medium",
                download_dir=str(download_dir),
                force_redownload=True,
            )

            self.assertTrue(download_dir.is_dir())

        self.assertEqual(download_dir / "en_US-lessac-medium.onnx", result)

        mock_download_voice.assert_called_once_with(
            "en_US-lessac-medium",
            download_dir,
            force_redownload=True,
        )

    @patch("voicebox.tts.pipertts.download_voice")
    def test_download_voice_returns_path_of_renamed_voice(self, mock_download_voice):
        """Piper returns the voice's current name if it has been renamed."""
        mock_download_voice.return_value = "en_US-new_name-medium"

        with TemporaryDirectory() as temp_dir:
            result = PiperTTS.download_voice(
                language="en_US",
                voice="old_name",
                quality="medium",
                download_dir=temp_dir,
            )

        self.assertEqual(Path(temp_dir) / "en_US-new_name-medium.onnx", result)

    def test_get_speech(self):
        result = self.tts.get_speech("Hello. World.")

        np.testing.assert_allclose(result.signal, [0.0, 0.1, 0.2, -0.3, -0.4])
        self.assertEqual(self.sample_rate, result.sample_rate)
        result.check()

        self.voice.synthesize.assert_called_once_with(
            "Hello. World.",
            syn_config=self.syn_config,
        )

    def test_get_speech_without_syn_config(self):
        tts = PiperTTS(self.voice)

        result = tts.get_speech("Hello. World.")

        np.testing.assert_allclose(result.signal, [0.0, 0.1, 0.2, -0.3, -0.4])

        self.voice.synthesize.assert_called_once_with("Hello. World.", syn_config=None)

    def test_get_speech_adds_sentence_silence_between_chunks(self):
        self.syn_config.sentence_silence = 2 / self.sample_rate

        result = self.tts.get_speech("Hello. World.")

        np.testing.assert_allclose(
            result.signal,
            [0.0, 0.1, 0.2, 0.0, 0.0, -0.3, -0.4],
        )
        self.assertEqual(np.float32, result.signal.dtype)

    def test_get_speech_returns_empty_audio_when_no_chunks(self):
        self.voice.synthesize.return_value = iter([])

        result = self.tts.get_speech("")

        self.assertEqual(0, len(result.signal))
        self.assertEqual(np.float32, result.signal.dtype)
        self.assertEqual(self.sample_rate, result.sample_rate)
        result.check()

    def test_get_speech_with_SSML_raises_ValueError(self):
        with self.assertRaises(ValueError):
            self.tts.get_speech(SSML("<speak>foo</speak>"))

        self.voice.synthesize.assert_not_called()

    def _build_chunk(self, samples: list[float]) -> AudioChunk:
        return AudioChunk(
            sample_rate=self.sample_rate,
            sample_width=2,
            sample_channels=1,
            audio_float_array=np.array(samples, dtype=np.float32),
            phonemes=[],
            phoneme_ids=[],
        )

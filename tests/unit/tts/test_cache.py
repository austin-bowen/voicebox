import unittest
from typing import Mapping
from unittest.mock import Mock, call, patch

import cachetools
import numpy as np
from parameterized import parameterized

from unit.utils import assert_called_with_exactly, build_audio
from voicebox.audio import Audio
from voicebox.effects import Normalize, Tail
from voicebox.tts.cache import CachedTTS, PrerecordedTTS
from voicebox.voiceboxes import SimpleVoicebox


def build_nonzero_audio() -> Audio:
    return Audio(np.array([0.0, 0.5, -0.25], dtype=np.float32), sample_rate=3)


def say_with_mutating_effects(tts, text: str) -> Audio:
    """Returns the audio played after applying effects that modify their input."""
    sink = Mock()
    voicebox = SimpleVoicebox(tts, effects=[Normalize(), Tail(1.0)], sink=sink)
    voicebox.say(text)
    return sink.play.call_args.args[0]


class CachedTTSTest(unittest.TestCase):
    def setUp(self):
        self.audio = build_audio(signal_len=10, sample_rate=1)

        self.mock_tts = Mock()
        self.setup_mock_tts({})

    def test_build_defaults(self):
        tts = CachedTTS.build(self.mock_tts)

        self.assertIs(tts.tts, self.mock_tts)
        self.assertIsInstance(tts.cache, cachetools.LRUCache)
        self.assertEqual(60, tts.cache.maxsize)
        self.assertEqual(
            self.audio.len_seconds,
            tts.cache.getsizeof(self.audio),
        )
        self.mock_tts.get_speech.assert_not_called()

    def test_build_with_max_size(self):
        tts = CachedTTS.build(self.mock_tts, max_size=100)

        self.assertIs(tts.tts, self.mock_tts)
        self.assertIsInstance(tts.cache, cachetools.LRUCache)
        self.assertEqual(100, tts.cache.maxsize)
        self.assertEqual(
            self.audio.len_seconds,
            tts.cache.getsizeof(self.audio),
        )
        self.mock_tts.get_speech.assert_not_called()

    @parameterized.expand(
        [
            ("bytes",),
            ("count",),
            ("seconds",),
        ]
    )
    def test_build_with_size_func_aliases(self, size_func):
        tts = CachedTTS.build(self.mock_tts, size_func=size_func)

        self.assertIs(tts.tts, self.mock_tts)
        self.assertIsInstance(tts.cache, cachetools.LRUCache)
        self.assertEqual(60, tts.cache.maxsize)

        expected_size = {
            "bytes": self.audio.len_bytes,
            "count": 1,
            "seconds": self.audio.len_seconds,
        }[size_func]

        self.assertEqual(expected_size, tts.cache.getsizeof(self.audio))
        self.mock_tts.get_speech.assert_not_called()

    def test_build_with_cache_class(self):
        tts = CachedTTS.build(self.mock_tts, cache_class=cachetools.LFUCache)

        self.assertIs(tts.tts, self.mock_tts)
        self.assertIsInstance(tts.cache, cachetools.LFUCache)
        self.assertEqual(60, tts.cache.maxsize)
        self.assertEqual(
            self.audio.len_seconds,
            tts.cache.getsizeof(self.audio),
        )
        self.mock_tts.get_speech.assert_not_called()

    def test_get_speech_returns_cached_audio(self):
        foo_audio = build_audio(1)
        self.setup_mock_tts({"foo": foo_audio})
        cache = {}

        tts = CachedTTS(self.mock_tts, cache)

        # First call for foo does not exist in cache;
        # second call for foo comes from cache, not mock_tts
        for _ in range(2):
            result = tts.get_speech("foo")
            self.assertEqual(foo_audio, result)
            self.assertIsNot(cache["foo"], result)
            self.assertDictEqual({"foo": foo_audio}, cache)
            self.mock_tts.get_speech.assert_called_once_with("foo")

    def test_effects_do_not_modify_cached_audio(self):
        self.mock_tts.get_speech.side_effect = lambda text: build_nonzero_audio()
        tts = CachedTTS.build(self.mock_tts)

        # First call is a cache miss; the rest are hits
        played = [say_with_mutating_effects(tts, "foo") for _ in range(3)]

        self.mock_tts.get_speech.assert_called_once_with("foo")
        self.assertEqual(6, len(played[0]))
        self.assertEqual(played[0], played[1])
        self.assertEqual(played[0], played[2])
        self.assertEqual(build_nonzero_audio(), tts.get_speech("foo"))

    def test_get_speech_does_not_cache_audios_too_large(self):
        too_large_audio = build_audio(100)
        self.setup_mock_tts({"too large": too_large_audio})

        tts = CachedTTS.build(self.mock_tts, max_size=1, size_func="bytes")

        result = tts.get_speech("too large")
        self.assertEqual(result, too_large_audio)
        self.assertDictEqual({}, dict(tts.cache))
        self.mock_tts.get_speech.assert_called_once_with("too large")

        result = tts.get_speech("too large")
        self.assertEqual(result, too_large_audio)
        self.assertDictEqual({}, dict(tts.cache))
        assert_called_with_exactly(
            self.mock_tts.get_speech,
            [call("too large"), call("too large")],
        )

    def test_get_speech_raises_ValueError_if_not_too_large(self):
        class ErrorCache(dict):
            def __setitem__(self, key, value):
                raise ValueError("Whoopsiedoodle!")

        self.setup_mock_tts({"foo": build_audio()})

        tts = CachedTTS(self.mock_tts, ErrorCache())

        self.assertRaises(ValueError, tts.get_speech, "foo")

    def setup_mock_tts(self, texts_to_audios: Mapping[str, Audio]) -> None:
        self.mock_tts.get_speech.side_effect = lambda text: texts_to_audios[text]


class PrerecordedTTSTest(unittest.TestCase):
    def setUp(self):
        self.foo_audio = build_audio(1)
        self.bar_audio = build_audio(2)
        self.baz_audio = build_audio(3)

        self.fallback_tts = Mock()
        self.setup_fallback_tts({})

    def test_get_speech_with_fallback_tts(self):
        self.setup_fallback_tts({"baz": self.baz_audio})

        tts = PrerecordedTTS(
            texts_to_audios={
                "foo": self.foo_audio,
                "bar": self.bar_audio,
            },
            fallback_tts=self.fallback_tts,
        )

        self.assertEqual(tts.get_speech("foo"), self.foo_audio)
        self.assertEqual(tts.get_speech("bar"), self.bar_audio)
        self.assertIs(tts.get_speech("baz"), self.baz_audio)

        self.fallback_tts.get_speech.assert_called_once_with("baz")

    def test_get_speech_without_fallback_tts(self):
        tts = PrerecordedTTS(
            texts_to_audios={
                "foo": self.foo_audio,
                "bar": self.bar_audio,
            },
        )

        self.assertEqual(tts.get_speech("foo"), self.foo_audio)
        self.assertEqual(tts.get_speech("bar"), self.bar_audio)
        self.assertRaises(KeyError, tts.get_speech, "baz")

    def test_effects_do_not_modify_prerecorded_audio(self):
        tts = PrerecordedTTS({"foo": build_nonzero_audio()})

        played = [say_with_mutating_effects(tts, "foo") for _ in range(2)]

        self.assertEqual(6, len(played[0]))
        self.assertEqual(played[0], played[1])
        self.assertEqual(build_nonzero_audio(), tts.get_speech("foo"))

    @parameterized.expand([True, False])
    def test_from_tts(self, use_as_fallback: bool):
        self.setup_fallback_tts(
            {
                "foo": self.foo_audio,
                "bar": self.bar_audio,
                "baz": self.baz_audio,
            }
        )

        tts = PrerecordedTTS.from_tts(
            self.fallback_tts,
            texts=["foo", "baz"],
            use_as_fallback=use_as_fallback,
        )

        self.assertDictEqual(
            {"foo": self.foo_audio, "baz": self.baz_audio}, tts.texts_to_audios
        )

        if use_as_fallback:
            self.assertIs(tts.fallback_tts, self.fallback_tts)
        else:
            self.assertIsNone(tts.fallback_tts)

        assert_called_with_exactly(
            self.fallback_tts.get_speech,
            [call("foo"), call("baz")],
        )

    @patch("voicebox.tts.cache.get_audio_from_wav_file")
    def test_from_wav_files(self, get_audio_from_wav_file):
        get_audio_from_wav_file.side_effect = lambda file: {
            "foo.wav": self.foo_audio,
            "bar.wav": self.bar_audio,
        }[file]

        tts = PrerecordedTTS.from_wav_files(
            texts_to_files={
                "foo": "foo.wav",
                "bar": "bar.wav",
            },
            fallback_tts=self.fallback_tts,
        )

        self.assertDictEqual(
            {"foo": self.foo_audio, "bar": self.bar_audio},
            tts.texts_to_audios,
        )

        self.assertIs(tts.fallback_tts, self.fallback_tts)

        assert_called_with_exactly(
            get_audio_from_wav_file,
            [call("foo.wav"), call("bar.wav")],
        )

    def setup_fallback_tts(self, texts_to_audios: Mapping[str, Audio]) -> None:
        self.fallback_tts.get_speech.side_effect = lambda text: texts_to_audios[text]


if __name__ == "__main__":
    unittest.main()

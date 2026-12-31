import unittest
from threading import Event, Thread
from time import sleep
from unittest.mock import Mock, call

from parameterized import parameterized

from unit.utils import assert_called_with_exactly
from voicebox.effects import Normalize
from voicebox.sinks import SoundDevice
from voicebox.tts import PicoTTS
from voicebox.voiceboxes.parallel import ParallelVoicebox
from voicebox.voiceboxes.splitter import NoopSplitter


class ParallelVoiceboxTest(unittest.TestCase):
    def setUp(self):
        self.foo_audio = Mock()
        self.bar_audio = Mock()

        self.tts = Mock()
        self.tts.get_speech.side_effect = lambda it: {
            "foo": self.foo_audio,
            "bar": self.bar_audio,
        }[it]

        self.effect = Mock()
        self.effect.apply.side_effect = lambda it: it
        self.effects = [self.effect]

        self.sink = Mock()

        self.text_splitter = Mock()
        self.text_splitter.split.side_effect = lambda it: [it]

        self.voicebox = ParallelVoicebox(
            tts=self.tts,
            effects=self.effects,
            sink=self.sink,
            text_splitter=self.text_splitter,
            queue_get_timeout=0.1,
        )

    def tearDown(self):
        self.voicebox.stop()

    def test_constructor(self):
        self.assertIs(self.voicebox.tts, self.tts)
        self.assertIs(self.voicebox.effects, self.effects)
        self.assertIs(self.voicebox.sink, self.sink)
        self.assertIs(self.voicebox.text_splitter, self.text_splitter)

    def test_constructor_defaults(self):
        voicebox = ParallelVoicebox(start=False)

        self.assertIsInstance(voicebox.tts, PicoTTS)

        effects = voicebox.effects
        self.assertEqual(1, len(effects))
        self.assertIsInstance(effects[0], Normalize)

        self.assertIsInstance(voicebox.sink, SoundDevice)

        self.assertIsInstance(voicebox.text_splitter, NoopSplitter)

    def test_property_setters(self):
        value = Mock()

        self.voicebox.tts = value
        self.assertIs(self.voicebox.tts, value)

        self.voicebox.effects = value
        self.assertIs(self.voicebox.effects, value)

        self.voicebox.sink = value
        self.assertIs(self.voicebox.sink, value)

        self.voicebox.text_splitter = value
        self.assertIs(self.voicebox.text_splitter, value)

    def test_constructor_with_start_False(self):
        self.voicebox = ParallelVoicebox(start=False)

        sleep(0.5)
        self.assertFalse(self.voicebox.is_alive())

        self.voicebox.start()
        sleep(0.5)
        self.assertTrue(self.voicebox.is_alive())

    def test_say(self):
        self.voicebox.say("foo")
        self.voicebox.say("bar")
        self.check()

    def test_say_all(self):
        self.voicebox.say_all(["foo", "bar"])
        self.check()

    @parameterized.expand(["tts", "effect", "sink"])
    def test_error_skips_only_the_failed_message(self, source: str):
        mock, message = {
            "tts": (self.tts.get_speech, "Error while generating speech"),
            "effect": (self.effect.apply, "Error while generating speech"),
            "sink": (self.sink.play, "Error while playing audio"),
        }[source]
        error = RuntimeError("test error")
        succeed = mock.side_effect
        first_call = True

        def fail_once(arg):
            nonlocal first_call
            if first_call:
                first_call = False
                raise error
            return succeed(arg) if succeed else None

        mock.side_effect = fail_once

        with self.assertLogs("voicebox.voiceboxes.parallel", "ERROR") as logs:
            self.voicebox.say_all(["foo", "bar", "foo"])
            self.voicebox.wait_until_done(timeout=5)

        self.assertTrue(self.voicebox.is_alive())

        played = [call(self.bar_audio), call(self.foo_audio)]
        self.assertEqual(played, self.sink.play.call_args_list[-2:])
        # The sink is only given the first message if it is what failed
        self.assertEqual(3 if source == "sink" else 2, self.sink.play.call_count)

        self.assertEqual(1, len(logs.records))
        self.assertIn(message, logs.records[0].getMessage())
        self.assertIs(error, logs.records[0].exc_info[1])

    @parameterized.expand([True, False])
    def test_stop(self, wait: bool):
        self.assertTrue(self.voicebox.is_alive())

        self.voicebox.stop(wait=wait)

        if not wait:
            self.voicebox.join()

        self.assertFalse(self.voicebox.is_alive())

    def test_context_manager(self):
        with self.voicebox:
            self.assertTrue(self.voicebox.is_alive())

        self.voicebox.join()
        self.assertFalse(self.voicebox.is_alive())

    def test_context_manager_finishes_queued_speech_on_exit(self):
        # Slower than the wait interval, so exiting has to wait more than once
        self.sink.play.side_effect = lambda _: sleep(0.3)

        with self.voicebox:
            self.voicebox.say_all(["foo", "bar"] * 2)

        self.assertEqual(
            [call(self.foo_audio), call(self.bar_audio)] * 2,
            self.sink.play.call_args_list,
        )
        self.voicebox.join(timeout=5)
        self.assertFalse(self.voicebox.is_alive())

    def test_context_manager_drops_queued_speech_on_exception(self):
        playing = Event()
        finish_playing = Event()
        self.addCleanup(finish_playing.set)

        def play(_):
            playing.set()
            finish_playing.wait(timeout=5)

        self.sink.play.side_effect = play

        with self.assertRaises(RuntimeError):
            with self.voicebox:
                self.voicebox.say_all(["foo", "bar"] * 2)
                self.assertTrue(playing.wait(timeout=5))
                raise RuntimeError

        # Exited while the first audio was still playing
        self.assertFalse(finish_playing.is_set())

        finish_playing.set()
        self.voicebox.join(timeout=5)
        self.assertFalse(self.voicebox.is_alive())
        self.sink.play.assert_called_once_with(self.foo_audio)

    def test_context_manager_does_not_hang_if_never_started(self):
        voicebox = ParallelVoicebox(
            tts=self.tts, effects=[], sink=self.sink, start=False
        )
        self.check_exit_does_not_hang(voicebox)
        self.sink.play.assert_not_called()

    def test_context_manager_does_not_hang_if_stopped_in_block(self):
        self.sink.play.side_effect = lambda _: sleep(0.2)
        self.check_exit_does_not_hang(self.voicebox, stop=True)
        self.assertLess(self.sink.play.call_count, 10)

    def check_exit_does_not_hang(self, voicebox, stop: bool = False):
        def use_voicebox():
            with voicebox:
                voicebox.say_all(["foo"] * 10)
                if stop:
                    voicebox.stop()

        # Use a thread so that a hang fails the test instead of blocking it
        thread = Thread(target=use_voicebox, daemon=True)
        thread.start()
        thread.join(timeout=5)
        self.assertFalse(thread.is_alive())

    def check(self):
        self.voicebox.wait_until_done()

        assert_called_with_exactly(
            self.text_splitter.split,
            [call("foo"), call("bar")],
        )

        assert_called_with_exactly(
            self.tts.get_speech,
            [call("foo"), call("bar")],
        )

        assert_called_with_exactly(
            self.effect,
            [
                call(self.foo_audio),
                call(self.bar_audio),
            ],
        )

        assert_called_with_exactly(
            self.sink,
            [
                call(self.foo_audio),
                call(self.bar_audio),
            ],
        )

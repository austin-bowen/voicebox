from pathlib import Path
from typing import Literal

import numpy as np
from piper_tts import PiperVoice, SynthesisConfig
from piper_tts.download_voices import download_voice
from piper_tts.voice import _with_sentence_silence

from voicebox.audio import Audio
from voicebox.ssml import SSML
from voicebox.tts.tts import TTS
from voicebox.types import StrOrSSML


class PiperTTS(TTS):
    """
    Offline TTS using `Piper <https://github.com/OHF-Voice/piper1-gpl>`_,
    a fast neural TTS engine with voices in many languages.

    Use :meth:`download_voice` to download a voice model, and :meth:`build`
    to create a new instance of this class from the model file.

    Supports `SSML <https://www.w3.org/TR/speech-synthesis/>`_: ✘

    Example:

        >>> model_path = PiperTTS.download_voice(
        ...     language="en_US",
        ...     voice="lessac",
        ...     quality="medium",
        ... )
        >>> tts = PiperTTS.build(model_path)

    Args:
        voice:
            The loaded Piper voice to use.
        syn_config:
            (Optional) Synthesis options, such as speed, volume, speaker,
            and silence between sentences. If not given, Piper's defaults
            are used.
    """

    voice: PiperVoice
    syn_config: SynthesisConfig | None

    def __init__(
        self,
        voice: PiperVoice,
        syn_config: SynthesisConfig | None = None,
    ):
        self.voice = voice
        self.syn_config = syn_config

    @property
    def sample_rate(self) -> int:
        """Sample rate of the voice in Hz."""
        return self.voice.config.sample_rate

    @classmethod
    def build(
        cls,
        model_path: str | Path,
        use_cuda: bool = False,
        syn_config: SynthesisConfig | None = None,
        config_path: str | Path | None = None,
    ) -> "PiperTTS":
        """
        Build a new instance of ``PiperTTS`` from a voice model file.

        Args:
            model_path:
                Path to the ``.onnx`` voice model file, e.g. the path returned
                by :meth:`download_voice`.
            use_cuda:
                (Optional) Whether to run the model on an NVIDIA GPU instead of
                the CPU. Requires a build of ONNX Runtime with CUDA support,
                e.g. the ``onnxruntime-gpu`` package. Defaults to ``False``.
            syn_config:
                (Optional) Synthesis options, such as speed, volume, speaker,
                and silence between sentences. If not given, Piper's defaults
                are used.
            config_path:
                (Optional) Path to the voice's JSON config file.
                Defaults to ``model_path`` with ``.json`` appended,
                e.g. ``voice.onnx.json``.
        """

        voice = PiperVoice.load(
            model_path,
            config_path=config_path,
            use_cuda=use_cuda,
        )

        return cls(voice, syn_config)

    @staticmethod
    def download_voice(
        *,
        language: str,
        voice: str,
        quality: Literal["x_low", "low", "medium", "high"],
        download_dir: str | Path | None = None,
        force_redownload: bool = False,
    ) -> Path:
        """
        Download a Piper voice model and its config file.

        Files that already exist are not downloaded again,
        unless ``force_redownload`` is ``True``.

        See the `voice samples <https://rhasspy.github.io/piper-samples/>`_
        to listen to the available voices.

        Args:
            language:
                Language and region code of the voice, e.g. ``"en_US"``.
            voice:
                Name of the voice, e.g. ``"lessac"``.
            quality:
                Quality of the voice. Not every voice has every quality.
            download_dir:
                (Optional) Directory to save the files in. Created if it does
                not exist. Defaults to the current working directory.
            force_redownload:
                (Optional) Whether to download the files even if they already
                exist. Defaults to ``False``.

        Returns:
            Path to the ``.onnx`` model file, which can be given to
            :meth:`build`. If Piper has renamed the voice, then the file has
            the new name instead of the requested one.
        """

        download_dir = Path(download_dir) if download_dir else Path.cwd()
        download_dir.mkdir(parents=True, exist_ok=True)

        model_name = f"{language}-{voice}-{quality}"
        model_name = download_voice(
            model_name,
            download_dir,
            force_redownload=force_redownload,
        )

        return download_dir / f"{model_name}.onnx"

    def get_speech(self, text: StrOrSSML) -> Audio:
        if isinstance(text, SSML):
            raise ValueError("PiperTTS does not support SSML.")

        chunks = self.voice.synthesize(text, syn_config=self.syn_config)

        # PiperVoice.synthesize ignores syn_config.sentence_silence
        if self.syn_config:
            chunks = _with_sentence_silence(chunks, self.syn_config)

        signals = [chunk.audio_float_array for chunk in chunks]

        # Piper yields no chunks when there is nothing to say, e.g. empty text
        signal = np.concatenate(signals) if signals else np.zeros(0, dtype=np.float32)

        return Audio(
            signal=signal,
            sample_rate=self.sample_rate,
        )

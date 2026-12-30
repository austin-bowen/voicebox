from pathlib import Path
from typing import Literal

import numpy as np

from voicebox import SSML
from voicebox.audio import Audio
from voicebox.tts import TTS
from voicebox.types import StrOrSSML
from piper_tts import PiperVoice, SynthesisConfig
from piper_tts.download_voices import download_voice


class PiperTTS(TTS):
    voice: PiperVoice
    syn_config: SynthesisConfig | None

    def __init__(
        self,
        voice: PiperVoice,
        syn_config: SynthesisConfig | None,
    ):
        self.voice = voice
        self.syn_config = syn_config

    @property
    def sample_rate(self) -> int:
        return self.voice.config.sample_rate

    @classmethod
    def build(
        cls,
        model_path: str | Path,
        use_cuda: bool = False,
        syn_config: SynthesisConfig | None = None,
    ) -> "PiperTTS":
        voice = PiperVoice.load(
            model_path,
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

        chunks = [
            chunk.audio_float_array
            for chunk in self.voice.synthesize(
                text,
                syn_config=self.syn_config,
            )
        ]

        # Piper yields no chunks when there is nothing to say, e.g. empty text
        signal = np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)

        return Audio(
            signal=signal,
            sample_rate=self.sample_rate,
        )

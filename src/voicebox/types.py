from pathlib import Path
from typing import IO, Any, Dict, Union

from voicebox.ssml import SSML

FileOrPath = Union[IO[bytes], str, Path]

KWArgs = Dict[str, Any]

StrOrSSML = Union[str, SSML]

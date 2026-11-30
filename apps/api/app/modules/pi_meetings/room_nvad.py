"""A neural voice detector next to the loudness gate (the `nvad` upgrade).

The loudness gate in `room_vad.py` cannot tell a voice from other loud things: a door, typing, a
cough, music, or a speaker's hiss. Speech-to-text then writes sentences out of those sounds (found
live: captions from a fake microphone's beeps). Silero VAD (MIT licence, a 1.2 MB ONNX model that
is kept in `models/`) says, for each 32 ms of 16 kHz audio, how likely it is a human voice. A frame
counts as voice only when it is loud enough AND the model agrees: this can only remove false turns.

It needs `onnxruntime` and numpy. Where either is missing (or the model fails) the detector
reports itself unavailable, once, and the loudness gate works alone as before. Nothing is stored:
each person's probe keeps only the model's small state and under 32 ms of audio.
"""

import logging
from array import array
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

MODEL_PATH = Path(__file__).parent / "models" / "silero_vad_16k_op15.onnx"
RATE = 16000
CHUNK = 512  # samples (32 ms): the model's fixed input size at 16 kHz
CONTEXT = 64  # samples of the previous chunk the model wants in front of each one
ON = 0.5  # the probability that starts "voice"
OFF = 0.35  # ...and the lower one that ends it (so a voice does not flicker)

_session: Any = None
_unavailable = False


def available() -> bool:
    """Load the model once. False (and the reason logged once) when it cannot be used."""
    global _session, _unavailable
    if _session is not None:
        return True
    if _unavailable:
        return False
    try:
        import onnxruntime

        options = onnxruntime.SessionOptions()
        options.inter_op_num_threads = 1
        options.intra_op_num_threads = 1
        _session = onnxruntime.InferenceSession(
            str(MODEL_PATH), sess_options=options, providers=["CPUExecutionProvider"]
        )
    except Exception as error:  # noqa: BLE001 - a missing wheel or model must never stop a room
        _unavailable = True
        logger.warning("room_nvad_unavailable reason=%s", type(error).__name__)
        return False
    return True


class VoiceProbe:
    """One person's stream: feed it 16 kHz 16-bit mono PCM, read whether it sounds like a voice."""

    def __init__(self) -> None:
        import numpy as np

        self._np = np
        self._state = np.zeros((2, 1, 128), dtype="float32")
        self._context = np.zeros((1, CONTEXT), dtype="float32")
        self._buffer = array("h")
        self.probability: float | None = None  # None until the first 32 ms have come in
        self.voiced: bool | None = None  # None until then too

    def push(self, pcm: bytes) -> bool | None:
        """Add audio; returns the current verdict (None while there is not yet 32 ms)."""
        self._buffer.frombytes(pcm[: len(pcm) - len(pcm) % 2])
        while len(self._buffer) >= CHUNK:
            chunk = self._buffer[:CHUNK]
            del self._buffer[:CHUNK]
            self._run(chunk)
        return self.voiced

    def _run(self, chunk: "array[int]") -> None:
        np = self._np
        x = np.frombuffer(chunk.tobytes(), dtype="int16").astype("float32") / 32768.0
        window = np.concatenate([self._context, x.reshape(1, -1)], axis=1)
        out, self._state = _session.run(
            None,
            {"input": window, "state": self._state, "sr": np.array(RATE, dtype="int64")},
        )
        self._context = window[:, -CONTEXT:]
        self.probability = float(out[0][0])
        if self.voiced:
            self.voiced = self.probability >= OFF
        else:
            self.voiced = self.probability >= ON

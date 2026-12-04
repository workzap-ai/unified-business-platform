"""Is the turn finished? A second opinion next to the silence timer (the `smart_turn` upgrade).

The turn cutter ends a turn after a fixed pause (0.9 s). That is too slow after a short complete
phrase and too quick in the middle of a thought. Pipecat's Smart Turn v3 (BSD-2-Clause; an 8 MB
int8 ONNX model, about 8M parameters) listens to the last 8 seconds of one person's audio and says
how likely it is that they have finished speaking. Here that is only a hint: it moves the cutter's
end-of-turn pause between a short and a long value (`end_silence_for`). It never ends a turn
itself, never starts one, and never decides whether pi answers.

Not proven for our callers: Smart Turn lists 23 languages and Urdu is not one of them (Hindi,
Bengali and Arabic are). Whether it helps on Urdu and Roman Urdu is exactly what the offline
measurement in `scripts/measure_smart_turn.py` is for, so this stays a per-workspace flag, off by
default. The model file is not part of the repository: put `smart-turn-v3.2-cpu.onnx` where
`ROOM_SMART_TURN_MODEL` points (or in `models/`). Without the file, without `onnxruntime` or
numpy, or on any error, the detector reports itself unavailable, once, and the fixed pause is used.

The features are Whisper's log-mel spectrogram, written here in numpy so the room agent does not
need `transformers`. `tests/unit/test_pi_room_smart_turn.py` pins its numbers.

Nothing is stored: audio goes in, one number comes out.
"""

import logging
import os
from array import array
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

MODEL_NAME = "smart-turn-v3.2-cpu.onnx"
MODEL_PATH = Path(__file__).parent / "models" / MODEL_NAME
RATE = 16000
WINDOW_S = 8  # the model reads the last 8 seconds; shorter audio is padded in front with zeros
N_FFT = 400
HOP = 160
N_MELS = 80

# the cutter's pause after the last voice, by how finished the turn sounds
COMPLETE_AT = 0.8  # at least this likely finished: the short pause is enough
INCOMPLETE_AT = 0.2  # at most this likely finished: wait longer
SHORT_END_S = 0.6
LONG_END_S = 1.4

_session: Any = None
_unavailable = False
_filters: Any = None
_window: Any = None


def end_silence_for(probability: float | None, default: float) -> float:
    """How long a pause ends the turn, given the model's view. No view: the default, unchanged."""
    if probability is None:
        return default
    if probability >= COMPLETE_AT:
        return min(default, SHORT_END_S)
    if probability <= INCOMPLETE_AT:
        return max(default, LONG_END_S)
    return default


def _model_path() -> Path:
    override = os.environ.get("ROOM_SMART_TURN_MODEL", "").strip()
    return Path(override) if override else MODEL_PATH


def available() -> bool:
    """Load the model once. False (and the reason logged once) when it cannot be used."""
    global _session, _unavailable
    if _session is not None:
        return True
    if _unavailable:
        return False
    try:
        import numpy  # noqa: F401
        import onnxruntime

        options = onnxruntime.SessionOptions()
        options.inter_op_num_threads = 1
        options.intra_op_num_threads = 1
        options.execution_mode = onnxruntime.ExecutionMode.ORT_SEQUENTIAL
        _session = onnxruntime.InferenceSession(
            str(_model_path()), sess_options=options, providers=["CPUExecutionProvider"]
        )
    except Exception as error:  # noqa: BLE001 - a missing wheel or model must never stop a room
        _unavailable = True
        logger.warning("room_smart_turn_unavailable reason=%s", type(error).__name__)
        return False
    return True


def _hz_to_mel(hz: Any) -> Any:
    """The Slaney mel scale: linear below 1 kHz, logarithmic above."""
    import numpy as np

    hz = np.asarray(hz, dtype="float64")
    mel = hz / (200.0 / 3.0)
    log_region = hz >= 1000.0
    return np.where(
        log_region, 15.0 + np.log(np.maximum(hz, 1e-10) / 1000.0) / (np.log(6.4) / 27.0), mel
    )


def _mel_to_hz(mel: Any) -> Any:
    import numpy as np

    mel = np.asarray(mel, dtype="float64")
    hz = mel * (200.0 / 3.0)
    log_region = mel >= 15.0
    return np.where(log_region, 1000.0 * np.exp((np.log(6.4) / 27.0) * (mel - 15.0)), hz)


def mel_filters() -> Any:
    """Whisper's 80 Slaney-normalised triangular filters over 201 frequency bins, (201, 80)."""
    global _filters
    if _filters is not None:
        return _filters
    import numpy as np

    bins = 1 + N_FFT // 2
    freqs = np.linspace(0.0, RATE / 2, bins)
    points = _mel_to_hz(np.linspace(_hz_to_mel(0.0), _hz_to_mel(8000.0), N_MELS + 2))
    diff = np.diff(points)
    slopes = points[None, :] - freqs[:, None]  # (bins, N_MELS + 2)
    down = -slopes[:, :-2] / diff[:-1]
    up = slopes[:, 2:] / diff[1:]
    filters = np.maximum(0.0, np.minimum(down, up))
    filters *= (2.0 / (points[2 : N_MELS + 2] - points[:N_MELS]))[None, :]
    _filters = filters
    return _filters


def log_mel(samples: Any) -> Any:
    """Whisper's log-mel features for exactly WINDOW_S seconds of 16 kHz float audio:
    shape (N_MELS, WINDOW_S * 100)."""
    global _window
    import numpy as np

    if _window is None:
        _window = np.hanning(N_FFT + 1)[:-1]  # periodic Hann, as Whisper's extractor builds it
    x = np.asarray(samples, dtype="float64")
    x = (x - x.mean()) / np.sqrt(x.var() + 1e-7)  # do_normalize=True: zero mean, unit variance
    x = np.pad(x, N_FFT // 2, mode="reflect")
    frames = 1 + (len(x) - N_FFT) // HOP
    index = np.arange(N_FFT)[None, :] + HOP * np.arange(frames)[:, None]
    power = np.abs(np.fft.rfft(x[index] * _window[None, :], axis=1)) ** 2  # (frames, bins)
    mel = (power @ mel_filters()).T[:, :-1]  # the extractor drops the last frame
    spec = np.log10(np.maximum(mel, 1e-10))
    spec = np.maximum(spec, spec.max() - 8.0)
    return ((spec + 4.0) / 4.0).astype("float32")


def window_samples(pcm: bytes) -> Any:
    """The last WINDOW_S seconds of 16-bit mono PCM as float audio, zero-padded in front."""
    import numpy as np

    samples = array("h")
    samples.frombytes(pcm[: len(pcm) - len(pcm) % 2])
    audio = np.frombuffer(samples.tobytes(), dtype="int16").astype("float32") / 32768.0
    size = WINDOW_S * RATE
    if len(audio) >= size:
        return audio[-size:]
    return np.pad(audio, (size - len(audio), 0))


def complete_probability(pcm: bytes) -> float | None:
    """How likely it is that the speaker has finished (0 to 1), from 16 kHz 16-bit mono PCM of
    their turn so far. None when the detector cannot run. Blocking (a few tens of milliseconds
    on one CPU thread): call it from a worker thread."""
    if not available():
        return None
    try:
        features = log_mel(window_samples(pcm))[None, :, :]
        out = _session.run(None, {"input_features": features})
        return float(out[0].reshape(-1)[0])
    except Exception as error:  # noqa: BLE001 - one bad reading must never stop a room
        logger.warning("room_smart_turn_failed reason=%s", type(error).__name__)
        return None

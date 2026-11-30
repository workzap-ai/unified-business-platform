"""Steady background noise taken out of a finished turn before it is sent to speech-to-text (the
`denoise` upgrade).

A fan, a hum or street hiss makes speech-to-text less sure (and sometimes invent words). The
noise of a room is mostly steady, so it can be measured in the quietest moments of the turn itself
and subtracted from the whole turn: spectral gating. This is the light, numpy-only kind of noise
suppression, used on a finished turn (not on live frames, so it adds no delay while someone talks).
A neural suppressor (RNNoise, DeepFilterNet) does better on changing noise, and needs a native
library; this one needs nothing but numpy, which every image already has.

It is careful rather than strong: a turn with little noise is left as it is, the gain never drops
below a floor (so speech is never muted), and any problem returns the original audio. Whether it
helps the transcript of real speech is NOT proven here (modern speech models are often trained on
noisy audio, and denoising can hurt them): that is why it is a flag, and why the room logs only
numbers. Only the signal-to-noise gain on synthetic signals is measured (see the tests).
"""

import logging
from array import array

logger = logging.getLogger(__name__)

N_FFT = 512  # 32 ms at 16 kHz
HOP = 128
QUIET_SHARE = 0.2  # the quietest fifth of the frames is taken to be the room's noise
OVERSUBTRACT = 1.6  # remove a little more than the measured noise (it varies a bit)
GAIN_FLOOR = 0.12  # never turn a frequency down further than this (speech is never muted)
MIN_SECONDS = 0.8  # a shorter turn has too little quiet to measure the noise from
SKIP_ABOVE_SNR_DB = 25.0  # a turn this much louder than its noise is left exactly as it is


def clean(pcm: bytes, rate: int) -> bytes:
    """The turn (16-bit mono PCM) with its steady noise reduced, or `pcm` itself when it is too
    short, already clean, or anything goes wrong."""
    try:
        import numpy as np
    except ImportError:  # pragma: no cover - numpy is in every image
        return pcm
    samples = np.frombuffer(pcm[: len(pcm) - len(pcm) % 2], dtype="int16")
    if len(samples) < MIN_SECONDS * rate:
        return pcm
    try:
        x = samples.astype("float32") / 32768.0
        window = np.hanning(N_FFT).astype("float32")
        padded = np.concatenate([np.zeros(N_FFT, "float32"), x, np.zeros(N_FFT, "float32")])
        starts = np.arange(0, len(padded) - N_FFT + 1, HOP)
        frames = np.stack([padded[s : s + N_FFT] * window for s in starts])
        spectrum = np.fft.rfft(frames, axis=1)
        magnitude = np.abs(spectrum)
        energy = (magnitude**2).mean(axis=1)
        order = np.argsort(energy)
        quiet = order[: max(3, int(len(order) * QUIET_SHARE))]
        noise = magnitude[quiet].mean(axis=0)
        loud = float(np.sqrt(energy[order[-max(3, len(order) // 10) :]].mean()))
        noise_level = float(np.sqrt((noise**2).mean()))
        if noise_level <= 1e-6 or 20 * np.log10(max(loud, 1e-9) / noise_level) > SKIP_ABOVE_SNR_DB:
            return pcm  # silence, or already clean
        gain = np.clip(1.0 - OVERSUBTRACT * noise / np.maximum(magnitude, 1e-9), GAIN_FLOOR, 1.0)
        # smooth over time (3 frames) so the gain does not flutter ("musical noise")
        kernel = np.array([0.25, 0.5, 0.25], dtype="float32")
        gain = np.apply_along_axis(lambda g: np.convolve(g, kernel, mode="same"), 0, gain)
        out_frames = np.fft.irfft(spectrum * gain, n=N_FFT, axis=1) * window
        out = np.zeros(len(padded), dtype="float32")
        norm = np.zeros(len(padded), dtype="float32")
        for s, frame in zip(starts, out_frames, strict=True):
            out[s : s + N_FFT] += frame
            norm[s : s + N_FFT] += window * window
        out = out / np.maximum(norm, 1e-6)
        result = np.clip(out[N_FFT : N_FFT + len(x)] * 32768.0, -32768, 32767).astype("int16")
        return array("h", result.tolist()).tobytes()
    except Exception:  # noqa: BLE001 - a denoiser problem must never cost the person's words
        logger.warning("room_denoise_failed")
        return pcm

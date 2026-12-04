"""The end-of-turn hint (smart_turn upgrade): the pause that ends a turn can move a little, never
far, and never without the model; and the numpy features have Whisper's shape and range."""

import numpy as np

from app.modules.pi_meetings import room_smart_turn
from app.modules.pi_meetings.room_vad import (
    END_MAX_S,
    END_MIN_S,
    END_SILENCE_S,
    HINT_AFTER_S,
    TurnCutter,
)

RATE = 16000
LOUD = b"\xe8\x03" * (RATE // 10)  # 0.1 s of a loud voice
QUIET = b"\x00\x00" * (RATE // 10)


def talk(cutter, seconds, t, who="g_1"):
    for _ in range(round(seconds * 10)):
        cutter.feed(who, LOUD, t)
        t += 0.1
    return t


def pause(cutter, seconds, t, who="g_1"):
    ended = []
    for _ in range(round(seconds * 10)):
        ended += cutter.feed(who, QUIET, t)
        t += 0.1
    return t, ended


def test_the_pause_moves_only_with_a_view_and_only_in_range() -> None:
    f = room_smart_turn.end_silence_for
    assert f(None, END_SILENCE_S) == END_SILENCE_S  # no model: unchanged
    assert f(0.95, END_SILENCE_S) == room_smart_turn.SHORT_END_S  # sounds finished: quicker
    assert f(0.05, END_SILENCE_S) == room_smart_turn.LONG_END_S  # mid-thought: patient
    assert f(0.5, END_SILENCE_S) == END_SILENCE_S  # unsure: unchanged
    assert END_MIN_S <= room_smart_turn.SHORT_END_S and room_smart_turn.LONG_END_S <= END_MAX_S
    assert room_smart_turn.SHORT_END_S > HINT_AFTER_S  # never before the model could answer


def test_a_finished_sounding_turn_ends_sooner() -> None:
    cutter = TurnCutter(sample_rate=RATE)
    t = talk(cutter, 2.0, 0.0)
    t, _ = pause(cutter, 0.5, t)  # a pause: the hint is asked once
    assert cutter.hint_snapshot("g_1", t) is not None
    assert cutter.hint_snapshot("g_1", t) is None  # once per pause
    cutter.set_end_silence("g_1", room_smart_turn.SHORT_END_S)
    t, ended = pause(cutter, 0.2, t)  # 0.7 s of quiet: past 0.6, before the usual 0.9
    assert len(ended) == 1


def test_an_unfinished_sounding_turn_waits_longer() -> None:
    cutter = TurnCutter(sample_rate=RATE)
    t = talk(cutter, 2.0, 0.0)
    t, _ = pause(cutter, 0.5, t)
    assert cutter.hint_snapshot("g_1", t) is not None
    cutter.set_end_silence("g_1", room_smart_turn.LONG_END_S)
    t, ended = pause(cutter, 0.6, t)  # 1.1 s of quiet: the usual pause has passed
    assert ended == [] and cutter.is_speaking("g_1")
    t, ended = pause(cutter, 0.4, t)  # 1.5 s: now it ends
    assert len(ended) == 1


def test_a_hint_cannot_be_extreme_or_stale() -> None:
    cutter = TurnCutter(sample_rate=RATE)
    t = talk(cutter, 2.0, 0.0)
    cutter.set_end_silence("g_1", 0.01)  # before any pause: ignored
    t, _ = pause(cutter, 0.5, t)
    assert cutter.hint_snapshot("g_1", t) is not None
    cutter.set_end_silence("g_1", 0.01)
    t, ended = pause(cutter, 0.1, t)  # 0.6 s: the floor holds, so it ends at 0.6 and not before
    assert len(ended) == 1
    # a hint that arrives after the person went on does nothing
    cutter = TurnCutter(sample_rate=RATE)
    t = talk(cutter, 2.0, 0.0)
    t, _ = pause(cutter, 0.5, t)
    assert cutter.hint_snapshot("g_1", t) is not None
    t = talk(cutter, 0.3, t)  # they went on
    cutter.set_end_silence("g_1", room_smart_turn.SHORT_END_S)
    t, ended = pause(cutter, 0.7, t)
    assert ended == []  # still the usual 0.9 s


def test_a_short_turn_is_not_read_and_the_pause_resets_for_the_next_turn() -> None:
    cutter = TurnCutter(sample_rate=RATE)
    t = talk(cutter, 0.5, 0.0)
    t, _ = pause(cutter, 0.5, t)
    assert cutter.hint_snapshot("g_1", t) is None  # too little voice to judge
    cutter = TurnCutter(sample_rate=RATE)
    t = talk(cutter, 2.0, 0.0)
    t, _ = pause(cutter, 0.5, t)
    cutter.hint_snapshot("g_1", t)
    cutter.set_end_silence("g_1", room_smart_turn.SHORT_END_S)
    t, ended = pause(cutter, 0.2, t)
    assert len(ended) == 1
    t = talk(cutter, 2.0, t)  # the next turn starts with the usual pause again
    t, _ = pause(cutter, 0.7, t)
    assert cutter.is_speaking("g_1")


def test_without_the_model_nothing_runs(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("ROOM_SMART_TURN_MODEL", str(tmp_path / "missing.onnx"))
    monkeypatch.setattr(room_smart_turn, "_session", None)
    monkeypatch.setattr(room_smart_turn, "_unavailable", False)
    assert room_smart_turn.available() is False
    assert room_smart_turn.complete_probability(b"\x00\x01" * 1600) is None


def test_features_have_whispers_shape_and_range() -> None:
    audio = np.random.default_rng(0).normal(0, 0.1, room_smart_turn.WINDOW_S * RATE)
    features = room_smart_turn.log_mel(audio)
    assert features.shape == (80, 800) and features.dtype == np.float32
    assert np.isfinite(features).all()
    assert features.max() - features.min() <= 2.0 + 1e-3  # Whisper clips 8 log10 units, /4
    filters = room_smart_turn.mel_filters()
    assert filters.shape == (201, 80) and (filters >= 0).all()


def test_short_audio_is_padded_in_front_and_long_audio_keeps_the_end() -> None:
    short = room_smart_turn.window_samples(b"\x10\x00" * 1000)
    assert len(short) == 8 * RATE and not short[:-1000].any() and short[-1000:].all()
    long = room_smart_turn.window_samples(b"\x10\x00" * (10 * RATE))
    assert len(long) == 8 * RATE


# 21 values of the reference: transformers' WhisperFeatureExtractor(chunk_length=8) on
# default_rng(1).normal(0, 0.1, 128000) with do_normalize=True, taken as features[::27, ::130]
REFERENCE = [
    0.907, 1.097, 1.137, 0.984, 1.155, 1.212, 1.116, 1.001, 1.232, 0.987, 1.132, 1.17, 1.006,
    1.115, 1.195, 1.058, 1.183, 1.12, 1.035, 1.172, 1.123,
]  # fmt: skip


def test_features_match_whispers_own_extractor() -> None:
    audio = np.random.default_rng(1).normal(0, 0.1, room_smart_turn.WINDOW_S * RATE)
    ours = room_smart_turn.log_mel(audio.astype("float32"))[::27, ::130].flatten()
    assert np.allclose(ours, REFERENCE, atol=2e-3)

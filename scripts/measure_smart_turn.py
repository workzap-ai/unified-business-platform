"""Measure Smart Turn on a recording, offline: no network, no model credit, nothing stored.

    python scripts/measure_smart_turn.py PERSON.wav [--model PATH] [--labels labels.json]

PERSON.wav is ONE person's track: 16 kHz, mono, 16-bit (the room agent's own format; cut it with
ffmpeg first: `ffmpeg -i in.wav -ar 16000 -ac 1 -sample_fmt s16 person.wav`).

It replays the audio through the same turn cutter the room uses, and at the first pause of every
long-enough turn asks the model how finished the turn sounds. For each turn it prints when the
cutter ends it with the usual 0.9 s pause, the model's probability, the pause the hint would have
used, and how long the model took. With `--labels` (a JSON list of true/false, one per printed turn:
"was the speaker really finished here?") it also prints how often the model agreed. Label 20 to 30
turns by hand from the recording: that is the evidence for turning the upgrade on or leaving it off.
Urdu is not on Smart Turn's language list, so this number is the only proof there is.
"""

import argparse
import json
import os
import statistics
import sys
import time
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api"))

from app.modules.pi_meetings import room_smart_turn  # noqa: E402
from app.modules.pi_meetings.room_vad import (  # noqa: E402
    END_SILENCE_S,
    HINT_AFTER_S,
    HINT_MIN_S,
    TurnCutter,
)

FRAME_S = 0.02


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("wav")
    parser.add_argument("--model", help="path to smart-turn-v3.2-cpu.onnx")
    parser.add_argument("--labels", help="JSON list of true/false, one per turn")
    args = parser.parse_args()
    if args.model:
        os.environ["ROOM_SMART_TURN_MODEL"] = args.model
    if not room_smart_turn.available():
        print("model unavailable: pass --model PATH to smart-turn-v3.2-cpu.onnx", file=sys.stderr)
        return 2
    with wave.open(args.wav, "rb") as wav:
        if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (16000, 1, 2):
            print("the file must be 16 kHz, mono, 16-bit", file=sys.stderr)
            return 2
        pcm = wav.readframes(wav.getnframes())
    step = int(16000 * FRAME_S) * 2
    cutter = TurnCutter(sample_rate=16000)
    rows: list[dict] = []
    t = 0.0
    for offset in range(0, len(pcm) - step + 1, step):
        t += FRAME_S
        for turn in cutter.feed("p", pcm[offset : offset + step], t):
            row = next((r for r in reversed(rows) if "ended" not in r), None)
            if row is not None:
                row["ended"] = round(turn.ended_at, 2)
        early = cutter.hint_snapshot("p", t)
        if early is not None:
            began = time.perf_counter()
            probability = room_smart_turn.complete_probability(early.pcm)
            took = (time.perf_counter() - began) * 1000
            rows.append(
                {
                    "asked_at": round(t, 2),
                    "voiced_from": round(early.started_at, 2),
                    "p_finished": None if probability is None else round(probability, 3),
                    "pause_with_hint": room_smart_turn.end_silence_for(probability, END_SILENCE_S),
                    "ms": round(took),
                }
            )
    print(f"pause that ends a turn today: {END_SILENCE_S}s; asked after {HINT_AFTER_S}s of quiet")
    print(f"a turn needs {HINT_MIN_S}s of voice to be asked about; {len(rows)} asks\n")
    for number, row in enumerate(rows):
        print(number, json.dumps(row))
    times = [r["ms"] for r in rows]
    if times:
        print(f"\nmodel time per ask: median {statistics.median(times)} ms, max {max(times)} ms")
    if args.labels:
        labels = json.loads(Path(args.labels).read_text())
        pairs = [
            (bool(label), (row["p_finished"] or 0.0) >= 0.5)
            for label, row in zip(labels, rows, strict=False)
        ]
        if pairs:
            agree = sum(1 for label, guess in pairs if label == guess)
            print(f"agreement with your labels: {agree}/{len(pairs)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

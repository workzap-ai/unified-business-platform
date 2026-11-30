# pi voice room: latency and audio upgrades (branch `pi/voice-latency`)

Six upgrades for pi's voice in video rooms. **All are off by default**, each behind a workspace flag
in `response_rules.brain` (validated in `pi/policy.py`, carried to the agent in `Orders.voice`,
read by `RoomRun.apply` into `Settings.fast`). With every flag off the code path is the one that
was there before. Nothing here was run against real audio or a real model: the numbers below come
from fake waits and synthetic signals (`apps/api/scripts/room_voice_bench.py`,
`tests/unit/room_audio_synth.py`), and each says so.

| Flag | Short name | What it turns on |
|---|---|---|
| `meeting_room_stream` | `stream` | sentence-by-sentence speech, speech-to-text started during the pause, filler dropped when the answer is first |
| `meeting_room_echo` | `echo` | pi's own voice, heard back through a customer's microphone, is not a person |
| `meeting_room_nvad` | `nvad` | a neural voice detector (Silero) as an AND-gate beside the loudness gate |
| `meeting_room_denoise` | `denoise` | steady background noise removed from a finished turn before speech-to-text |

Prompt caching needs no flag: the provider's cached-token count is read and logged as numbers.

## Measuring: the `room_latency` line

One log line per turn that was read, numbers only, never words:
`room_latency reason=spoke stt_ms=… reply_ms=… tts_ms=… first_audio_ms=… [early_read=0|1] [sentences=n]`.
`stt_ms` is from the end of the turn to the words, `reply_ms` the model, `tts_ms` the first audio,
`first_audio_ms` is end of turn to the first piece of the answer (a filler sound is not counted).
Compare a room with the flags off and on using this line. `ai.prompt_cache purpose=… cached=… of=…`
shows how much of a prompt the provider served from its cache.

## 1. Streaming reply and streaming speech: built as sentence-by-sentence speech, NOT token streaming

The rules (AI disclosure, one question and it last, no price or money, no forbidden asks) are
checked on the whole reply, and `voice.reply_to` may replace the whole reply after the model answered
(an answer that repeats the person, a question already asked, a blocked ledger question). A spoken
word cannot be taken back, so streaming the model's tokens into speech would put unchecked words in
the room. Also the gateway has no streaming path. So the reply is made and gated exactly as before;
only its AUDIO is made per sentence, all sentences at once, and the first is played while the others
are still being made (`split_sentences`, `_audio_for`, `_play`). The words spoken, their order and
the transcript are the same as without the flag (tested). The subtitle shows the whole line when
pi starts. The filler ("mm-hm") is now made while the answer is worked out and dropped if the answer
arrives first and the sound is not yet playing (it used to block the answer by about its own
synthesis time).
Not built: a first sentence spoken before the model has finished. That needs per-sentence gates that
do not depend on later text and a retry-proof reply path; it is a spec question (see the report).

## 2. Speculative generation: built for the reading step only

When a person pauses for 0.45 s after at least 2 s of voice, speech-to-text starts on the audio so
far (once per turn). If the turn then ends with only quiet added, that reading is the turn's
reading; if the person went on, it is dropped and the whole turn is read again. No state is touched
by the early reading. Cost: one extra speech-to-text call for a turn where the person resumed.
Not built: speculative reply generation. `_on_turn` changes the call's state (history, ledger,
facts) around the reply, so a reply made early would need that code split into a pure part and a
committing part.

## 3. Prompt caching

OpenAI caches the longest repeated beginning of a prompt of 1024 tokens or more. The reply system
prompt is about 1,090 tokens (characters / 4, an estimate) and is the first thing in the request;
memory and persona are appended after it, and the changing data is in the user message. So the
order is already cache-friendly (pinned by a test), but the fixed part sits only just above the
threshold: **whether the cache hits is unknown until `ai.prompt_cache` is read from a live call.**
Other providers (Gemini, Anthropic) are not touched.

## 4. Neural VAD

Silero VAD v6 (MIT), the 16 kHz model only (1.2 MB, vendored in `pi_meetings/models/`, licence next
to it), run with `onnxruntime` on 32 ms chunks per person. A frame counts as voice only when it is
loud enough AND the model agrees, so it can only remove false turns (beeps, hum, keyboard,
hallucinated captions). It is not a turn-taking model: the end-of-turn pause is unchanged.
Measured on synthetic signals with the real model: silence, white noise, 120 Hz hum and a 440 Hz
beep never reached the voice threshold (highest probability 0.32); a synthetic vowel-like signal
reached 0.87 at its best. That says it rejects non-speech; it does NOT say how it handles real
speech, soft voices or Urdu. Not built: a semantic end-of-turn model.
Image: add `onnxruntime==1.31.0` (in `requirements-room-agent.txt`). Linux cp312 wheel exists
(23.8 MB download); onnxruntime also pulls flatbuffers, protobuf, sympy, coloredlogs, packaging. The
installed size was NOT measured (no Docker build on this machine): expect tens of MB more.
If the wheel or model is missing the room logs `room_nvad_unavailable` once and runs on the loudness gate.

## 5. Echo reference

pi keeps one loudness number per 20 ms of what it sends (a few seconds, no sound). For each customer
microphone it asks, over the last second: does the incoming loudness rise and fall like pi's voice
at some delay between 0 and 1.4 s, only quieter (or at most a little louder), and is the delay the
same as a moment ago (6 of the last 8 verdicts)? If so the frame counts as quiet and is not learned
as noise. Synthetic results over 12 seeds (voice-like noise, `MIN_CORR=0.85`): echo at -10 dB and
-20 dB judged an echo in 95% of windows after the first 1.2 s; an independent person 4% (worst seed
14%); a person talking over a -20 dB echo 4%; a 0.3 s "hmm" 0%. A real echo is less clean than the
synthetic one (room, AGC, speaker distortion), so the real hit rate is unknown. Cost of a miss: the
old behaviour. Cost of a false positive: a few frames of a person's voice during pi's speech count
as quiet.

## 6. Noise suppression

numpy-only spectral gating on a finished turn (not live frames): the room's noise is estimated from
the quietest fifth of the turn's frames and subtracted with a floor; a turn that is already clean
(over 25 dB between its loud part and its noise), shorter than 0.8 s, or any failure returns the
audio unchanged. Synthetic vowel-like speech with white noise or mains hum: SDR +5.6 to +12.6 dB at
0 to 10 dB input SNR, 0 dB gain (untouched) at 20 dB. **Not measured: the effect on a real
transcript.** Recent speech models are often robust to noise and artefacts can hurt them, so this is
a flag to try with the `room_latency` and a transcript comparison, not a default.
Not tried: RNNoise / DeepFilterNet (native or heavy dependencies).

## Offline benchmark (fake waits, synthetic audio; not a prediction)

`python scripts/room_voice_bench.py` from `apps/api`. With STT 0.9 s, reply 1.1 s and TTS 0.7 s as
fixed fake waits: last word to first audio of the answer 4.56 s with everything off, 3.33 s with
`stream` on (-1.23 s, 27%): 0.7 s from the early reading and about 0.5 s from the filler no longer
blocking. The fake TTS takes the same time for a short or long sentence, so the gain from speaking
sentence by sentence is NOT visible in it (real synthesis time grows with the text). Barge-in on
synthetic sounds played while pi speaks: echo at -10 dB stops pi with the loudness gate alone and
not with `echo`; "hmm" and a -20 dB echo never stop pi; a 1.5 s interruption stops pi in both.

## What only a live test can show

1. `stream`: in a room, compare `first_audio_ms` with the flag off and on over 10 turns; listen for
   a gap or a change of voice between sentences; check `early_read=1` turns exist.
2. `echo`: customer on laptop speakers, no headphones: pi should finish its sentence while the
   customer is silent, and still stop when the customer really speaks over it.
3. `nvad`: a call with a fan or typing: fewer "unheard" or invented captions; watch for a soft
   speaker that stops being heard.
4. `denoise`: compare transcripts of the same noisy turn with the flag off and on.
5. prompt cache: `ai.prompt_cache` lines for `pi_meeting_voice` (cached tokens above 0 on the second turn).

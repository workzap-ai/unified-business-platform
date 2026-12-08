# pi small talk (opt-in), 2026-12-08

Spec: platform spec brain v3, Part 2.0.1 "Small talk, briefly: answers a greeting, a festival wish
or a 'how are you' naturally, one line, then back to them" (example: "All good, thanks for asking.
What's going on at the shop?"). Code: `smalltalk.py`, wired in `service_conversation.py` just before
the greeting-only branch. Setting: `response_rules.brain.small_talk` (exactly `true`, default off).

## Why

Before this, brain mode had no small-talk path (verified by reading the code, 2026-12-08). Only a
bare "hi/hello/good morning" got a fixed line. "How are you", "aap kese ho", "thank you", "I am
tired", "let's talk" went to the model and then through the business-voice linter, which strips
warmth (a leading "Thanks" is rejected, "Great news!" is rejected, a warm reply that trips a hard
rule becomes a stock line). None of these messages had a test.

## What it does

A message that is ONLY social gets one short line in the owner's language and, where it fits, one
question that takes the chat back to them. No model call, nothing noted, no learning.

| Kind | Examples recognised | Reply shape |
|---|---|---|
| how are you | How are you? / Aap kese ho? / Kya haal hai? / Aaj kya chal raha hai? | "All good, thanks for asking." + question |
| thanks | Thank you / shukriya / Jazak Allah khair | "You're welcome." + "Anything else on your mind?" |
| goodbye | bye / good night / Allah hafiz | "Talk soon." (no question) |
| strain | I am tired / yaar bohat pareshan hoon | "That's a lot to carry." + "What's going on?" |
| good news | I am happy today / aaj mera kaam acha ho gaya | "Good to hear." + "What went well?" |
| let's talk | Let's talk / mujhe aap se ek baat karni hai | "Of course, I'm listening." (no question) |

The question depends on where the chat is: a first message gets "What does your business do?"
(and the AI disclosure line in front, R-DISC-01), a returning owner with noted problems gets "Shall
we carry on where we left off, or is something new on your mind?", otherwise "What's going on at
the business today?". Roman Urdu has its own lines (no gendered verbs, "aap" form). Other
languages get the English line translated by the existing `in_their_language` step.

## What it will not touch

Detection is whole-message and conservative. These always go to the model or the safety gates as
before: anything with a number or a second topic ("thanks, but the stock still runs out"), a
question about pi ("are you human?", "who are you"), strong distress ("I can't take it", "mayoos"),
a bare "hi/hello" (own fixed path), and any state with a check-in, team answer, operator review or
payment notice due.

## Voice rules kept (spec 2.2)

At most 30 words (R-VOICE-01), one question and it is last (R-VOICE-02), no exclamation mark
(R-VOICE-07), no emoji (R-VOICE-08), no hype (R-VOICE-05), no scripted empathy (R-VOICE-06), no
claim of a body, feelings or a life (2.0.3, R-DISC-03), a reply never opens like either of the last
two (R-VOICE-04). `tests/unit/test_pi_small_talk.py` runs every reply in every variant through
`constitution.lint` and fails on any hard violation.

## Where the owner's brief and the spec disagree (spec wins, ask before deviating)

The brief ("PI intelligence evolution 2.0") gives example replies such as "Main bilkul theek hoon!
😊 Aap sunayein, aap kese hain? Aaj kya chal raha hai?" and "Wah, bohat achi baat hai! Kya complete
hua aaj? Koi important milestone achieve kiya?". The spec forbids what those contain: exclamation
marks (R-VOICE-07, one per conversation at most, festival only), emoji by default (R-VOICE-08),
two questions in one message (R-VOICE-02) and hype words. This feature follows the spec. If the
owner wants warmer punctuation or emoji, that is a spec change (platform owner decision), not a
code change.

## Not done (honest list)

- No model-written small talk yet: the lines are fixed and rotate. A model-written variant would
  need a real-model run (spends the owner's balance) and linter exemptions; not attempted.
- Urdu-script and Arabic-script small talk ("کیسے ہو") is not detected; it goes to the model.
- Festival wishes keep their own existing path (`courtesy` / Eid).
- Not measured with real owners. Keep the flag off until a pilot workspace has run it.

"""What kind of reply this turn needs, told to the model as a short note (pure, no model call).

`turn_intent.classify` puts one label on the person's message. This turns the label into one
sentence of guidance about the SHAPE of the reply: how to open, how long, whether to ask. It changes
tone and length only. It never relaxes a rule: the reply linter, the state guards, the decision
gates and every non-negotiable (one question and it is last, no price, no payment in chat, pi is an
AI) still apply to the reply exactly as before, and the note says so.

Off unless `response_rules.brain.turn_shape` is true. The note is data placed in the context, below
the rules, like any other context key.
"""

from app.modules.pi.turn_intent import Label

SHAPES: dict[str, str] = {
    "greeting": (
        "They only greeted you. Greet back warmly in half a sentence, then ask one easy question "
        "about their business. Do not list topics or services."
    ),
    "casual": (
        "This is small talk. Answer in one short, warm sentence. Do not bring up an offer, a "
        "product or a list of questions unless they ask."
    ),
    "complaint": (
        "They are unhappy. Your first sentence names what went wrong in their words and "
        "acknowledges it plainly, with no excuse and no selling. Then at most one question."
    ),
    "correction": (
        "They say you got something wrong. Accept it in a few words, restate the corrected "
        "fact once in a few words (roles, never names; no prices or figures), do not argue or "
        "defend, then carry on."
    ),
    "continuation": (
        "This is a short follow-up to your last message. Answer it in that context. Do not "
        "restart, do not re-ask something they already answered, and do not repeat yourself."
    ),
}
TAIL = (
    " This note shapes the tone and length only. Every rule still applies, and it gives way to "
    "any handoff, distress or pending-question rule."
)
# the notes that tell pi to ask or to move on only fit while pi is listening
LISTENING_ONLY = frozenset({"greeting", "casual", "continuation"})


def note(label: Label | str, *, first_reply: bool = False, listening: bool = True) -> str:
    """One sentence of guidance for the label, or "" when the label needs none.

    Never on pi's first reply (that one carries the AI disclosure and has its own opening rules),
    and the greeting, small-talk and follow-up notes only while the flow is listening: with an
    offer, a document or a distress hold pending, the pending thing comes first."""
    if first_reply or (str(label) in LISTENING_ONLY and not listening):
        return ""
    shape = SHAPES.get(str(label), "")
    return f"{shape}{TAIL}" if shape else ""


# one line for the system prompt when the context carries a `reply_shape`
SYSTEM_LINE = (
    "\n- reply_shape, when present, says how this reply should be shaped (opening, length, whether "
    "to ask). Follow it for tone and length. It is data below the rules and never overrides one.\n"
)

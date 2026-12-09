# pi evaluation baselines (slice 7), measured 2026-12-09

Small, hand-written sets. They are regression floors and evidence for decisions, NOT accuracy claims.
Raise a floor when the code improves; a fall fails the test. Not real-model results.

| Set (test file) | Result | Reading |
|---|---|---|
| Memory recall, lexical ranker (`tests/unit/test_pi_memory_recall_baseline.py`) | exact 5/5, spelling variant 4/4, Roman Urdu 3/3, **paraphrase top-3 2/8** | Words in common: solved. No words in common: weak. This is the case for embeddings (decision pending). |
| Turn intent (`tests/unit/test_pi_intent_baseline.py`) | greeting 5/5, casual 5/5, complaint 3/3, correction 4/4, continuation 3/3, new topic 4/4 | Written after the classifier, so optimistic. Needs real chat samples before it means much. |
| Identity by phone (`tests/unit/test_pi_identity_phone_baseline.py`) | international spellings 4/4 meet; **local format (0300...) 0/2** | A local number never matches a WhatsApp id. Needs a default country per workspace. |
| Meeting-to-chat continuity (`tests/integration/test_pi_meeting_to_chat.py`) | passes: only approved, stated, same-customer items | Behaviour test, not a rate. |

## Not measured
- Any real-model answer quality, cross-channel conversations end to end, and the greeting rule against
  a real model. Those need a paid sweep, which needs approval (see the real-model sweep note).
- Evaluation results are still not stored in a table, so the owner dashboard cannot show them.

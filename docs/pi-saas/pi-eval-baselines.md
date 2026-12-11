# pi evaluation baselines (slice 7), measured 2026-12-09

Small, hand-written sets. They are regression floors and evidence for decisions, NOT accuracy claims.
Raise a floor when the code improves; a fall fails the test. Not real-model results.

| Set (test file) | Result | Reading |
|---|---|---|
| Memory recall, ranker + concept lexicon (`tests/unit/test_pi_memory_recall_baseline.py`) | exact 5/5, spelling variant 4/4, Roman Urdu 3/3, **paraphrase 8/8 first (was top-3 2/8 before `memory_concepts.py`)**, held-out 11/12 first, 12/12 top 3 | The held-out set was written before the lexicon, but a plural-form bug was found by looking at its misses, so it is not fully unseen. Real conversations are the true test. Embeddings stay a pending decision. |
| Memory benchmark, five abilities (`tests/unit/test_pi_memory_abilities.py`, `evalkit/memory_bench.py`), 2026-12-11 | single 9/10, multi (two sessions, top 3) 8/8, **temporal 3/8**, **update 3/5**, abstain 8/8 | Scores whether the ranker retrieves the evidence, not whether it fits the prompt budget or a reply uses it. Temporal and update are the measured case for giving facts a time span (plan Phase D2). The abstain set found one real defect ("team" in "cricket team" matched the staff concept) and the word was removed from the lexicon. 40 hand-written cases over one invented memory: small, to be grown. |
| Meeting extraction gate (`tests/unit/test_pi_meeting_extraction_gate.py`, `evalkit/meeting_extraction.py`), 2026-12-11 | 22 proposals, recall 1.0, precision 1.0, **unsafe kept 0** | Scores `insight_rules.validate`, not the model: unsourced claims, prices in guesses, names as owners, invented due dates and figures, phone numbers. A second test proves the eval fails when the figure check is off. How well the model proposes is a paid check, not run. 22 hand-written proposals: small, to be grown from real failures. |
| Turn intent (`tests/unit/test_pi_intent_baseline.py`) | greeting 5/5, casual 5/5, complaint 3/3, correction 4/4, continuation 3/3, new topic 4/4 | Written after the classifier, so optimistic. Needs real chat samples before it means much. |
| Identity by phone (`tests/unit/test_pi_identity_phone_baseline.py`) | international spellings 4/4 meet; **local format (0300...) 0/2** | A local number never matches a WhatsApp id. Needs a default country per workspace. |
| Meeting-to-chat continuity (`tests/integration/test_pi_meeting_to_chat.py`) | passes: only approved, stated, same-customer items | Behaviour test, not a rate. |

## Not measured
- Any real-model answer quality, cross-channel conversations end to end, and the greeting rule against
  a real model. Those need a paid sweep, which needs approval (see the real-model sweep note).
- Evaluation results are still not stored in a table, so the owner dashboard cannot show them.

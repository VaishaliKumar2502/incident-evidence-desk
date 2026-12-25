# Phase 2 chat and risk-based acceptance

The public page accepts one question and a **simulated** persona. The API still accepts explicit structured context for integrations and deterministic evaluation. The server extracts only unambiguous service names, incident IDs, and fully dated UTC times from the question. It never invents a date from the fictional incident corpus. A missing field returns a focused clarification; the next message is paired with the original question and checked against the latest published evidence. Mixed incident/approval questions require distinct event and action times.

The browser keeps only recent **nonrestricted user questions** in localStorage. The current page keeps assistant turns in memory; switching persona clears the conversation and evidence. Only service and incident ID carry into a new question. A follow-up to an unresolved question carries its original intent and missing field. Reopening a saved question fills the editor but re-runs it under the current persona and corpus revision. No assistant answer, restricted passage, citation, password, or raw question is stored server-side by this feature. This is a synthetic, single-browser convenience, not authenticated enterprise history. Do not use it for actual confidential incidents.

## Risk-driven coverage

| Risk | Executable evidence | Manual Preview observation |
| --- | --- | --- |
| Supported phrasing silently rejected | C53 and `test_runbook_recommendation_is_routed_and_missing_service_is_clarified` | Runbook recommendation yields cited diagnostics, never `UNSUPPORTED_REQUEST` or approval. |
| Missing or ambiguous scope/time becomes a guessed answer | C42–C43; `test_question_only_clarification_and_runbook_regression`; `tests/test_question_context.py` | Ask without a UTC date or with two services: receive a specific follow-up, not an asserted owner/approval. |
| Event time confused with action time | C52 and question-only mixed integration test | 02:14 ownership is Team Blue; 03:10 rollback is revoked, each with distinct citation. |
| Incorrect effective time or as-known view | C01–C09, C40–C41 | Blue at 02:14; Green at 03:02 in latest view. Avoid claiming a later unpublished revision was known earlier. |
| Missing or conflicting authority | C35–C36, C49; isolated PostgreSQL scenarios | Insufficient evidence or needs review, not a fabricated team. Do not publish these variants to the shared demo. |
| Wrong approval scope/revocation | C17–C24, C38–C39 | Runbook is diagnostic guidance; grant at 02:50, revocation by Incident Commander at 02:55 prevents 03:10 rollback. |
| Restricted note or stale citation leaks | C33–C34, C46; `test_phase2_mixed_access.py`; citation hydration in DB eval | Public reveals no note existence; on-call gets access route; security reviewer gets exact permitted span. Switching persona clears old evidence. |
| Dependency lead mistaken for failure/root cause | C25–C28, C52 | Checkout symptoms observed; payments failure/root cause is not asserted. |
| Replay/index visibility/error fallback | C08–C10, C50; two-process test; hosted-mode fail-closed test | Accepted revision remains pinned. The current `/ask` has no serving derived index, so no stale-index watermark claim. |
| Browser history masquerades as authentication | UI tests and localStorage use of `textContent` | Recent questions on the same browser can be reused; restricted answers are never saved; no cross-device/real-company claim. |

Run `uv run ruff check src tests scripts`, `uv run python scripts/check_corpus_manifest.py`, `uv run python scripts/check_phase2_eval.py`, then `uv run python -m pytest -q` on a machine with the local PostgreSQL test setup. Capture the 53-case DB evaluation report, including failures and citation correctness. Do not point the test fixture at the shared Supabase production database. After pushing a Preview commit, manually verify the above cases against revision 2. Production acceptance needs a fresh public `/ask` request after merging the tested commit to `main`; record its URL, SHA, UTC time, revision, outcome, and citation IDs. A Preview report alone does not close the public Production gate.

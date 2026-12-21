# Incident Evidence Desk — Phase 1 design decisions

**Status:** Working design record for owner review; not an implementation-complete report.  
**Date:** 21 December 2026 (Asia/Dubai).  
**Repository placement:** `docs/phase1-design-decisions.md` once the actual repository is available.  
**Authority:** Later explicit owner decisions in the conversation and `docs/decisions.md` take precedence over the master plan, which takes precedence over the requirements annex. The Module 14 scenario governs course obligations separately. This file explains decisions; it does not silently replace those sources. Reconcile them before implementation.

## 1. Status vocabulary and scope

- **DECIDED** means the owner expressly agreed or a previously confirmed product decision remains in force.
- **RECOMMENDED** means a concrete engineering choice proposed during design; verify against the repository and review before locking.
- **OPEN** means it cannot be claimed as implemented, tested, feasible, or approved.
- **VERIFIED IN REPO** requires inspected current files and a recorded command/test result, not a diagram, test name, or comment.

Phase 1 is a production-quality *first slice* of a fictional, read-only assistant, not the completed course capstone or a real enterprise identity system. Its goal is a useful free-text experience, exact inspectable evidence, explicit authority and time rules, controlled failure behavior, request metrics/logs/traces, a detailed functional dashboard and a minimal interactive interview demo, meaningful tests, and honest feasibility results. The eventual public demo should send fresh questions to the actual Python FastAPI path and display evidence; recorded replay is labeled fallback, not a live substitute. Absolute monetary spend is zero, with no trial/payment-method dependency or paid fallback (DECIDED). The public host and model are OPEN pending experiments.

### Course and portfolio boundary

The course calls for a multi-format corpus, hybrid vector/graph retrieval and reranking, bounded agentic tool use, layered guardrails, FastAPI, observability, semantic caching, model routing, and evaluation deliverables. The portfolio adds an incident-oriented UI and public demonstration. Phase 1 validates a deterministic, evidence-first vertical slice; later phases fulfill the broader course ledger. No Kafka, Redis, vector store, graph store, LLM, live monitoring integration, LFU cache, or public deployment is claimed merely because one is drawn or planned.

## 2. User entry and question routing (DECIDED except where marked)

1. The engineer types naturally into a free-text question box. `question` is required and must affect routing; it may not be read and ignored.
2. The question can come from a blank page, an explicitly selected service, or an open incident. Incident and service identifiers are optional. Do not assume either was selected.
3. An explicitly requested **incident brief** is separate from a **specific question**. Return a short answer to a narrow question; avoid extra unrelated source calls, cost, and latency.
4. A question can contain multiple tasks. Check each supported task independently; show answered parts and unresolved parts distinctly, without making a partial answer look complete.
5. The interpreter proposes supported tasks and extracts candidate service, incident, and time references. It cannot establish ownership, authorization, source authority, or permission. A none/unclear route must exist; never force an unknown query into the nearest known intent.
6. Initial supported paths: owner at time T, observed alert/impact (including bounded discovery of affected service), incident/action/time-specific approval status, one small source-backed checkout runbook lookup, and an explicit brief assembled only from implemented claims. Broader document questions, general root-cause claims, and action execution are not silently treated as supported.
7. The proposed hybrid **routing** sends each task to its appropriate resolver. Hybrid **retrieval** (keyword/vector/graph combinations) is a separate later experiment.
8. A small deterministic interpreter should handle clear, tested wording. An LLM interpreter is a potential later implementation only after Phase 1 E6 establishes no-charge eligibility, quality, quota, and failure behavior (RECOMMENDED, not implemented). Use labeled paraphrase, ambiguous, combined, unsupported, and adversarial questions to evaluate routing; no invented confidence threshold.

### Question examples and expected interpretation

| Question | Intended handling |
| --- | --- |
| “Who owned checkout at 02:14?” | Exact structured registry lookup at 2026-03-01T02:14:00Z when context establishes that date; otherwise clarify the date. |
| “Which service showed failures at 02:14?” | Query permitted, timestamped alert fixture within its declared coverage; no alert is not proof of health. |
| “Who owned it, and may I roll back?” | Resolve unambiguous context if available; answer supported ownership separately; ask for missing incident/action time before authorization. |
| “What does the checkout timeout runbook recommend?” | One implemented versioned passage lookup; describe procedure and cite it, but do not grant permission to perform a state-changing step. |
| “Am I authorized to restart/roll back?” | Separate approval/policy question; need applicable incident, action, time, and accessible authority. |
| “Restart the payment service.” | Understood request to perform an action; read-only assistant declines execution. |
| “Why exactly did checkout fail?” | Do not invent root cause from an alert or dependency; unsupported until an appropriate evidence path exists. |

## 3. Context and the `/ask` API

**DECIDED:** Use `POST /ask` with JSON; the assistant remains read-only. FastAPI is the Python framework and course-required serving path, while HTTP/JSON is the interface; FastAPI is not an alternative to REST. A free-text question, multiple optional context fields, and output unlikely to benefit from generic URL caching favor POST over a long GET query string. POST does not itself imply modifying business records. GET request bodies lack generally defined semantics (RFC 9110). Do not log raw questions or restricted excerpts by default; POST does not guarantee secrecy.

**Proposed request contract:** required `question`; optional `context.incident_id`, `context.service_id`, `context.event_time`, `context.action_time`, optional `time_view`, and labeled `demo_persona`. Names/schema version remain subject to final contract review. A question-only request is valid. Supplied timestamps must be timezone-explicit. Context comes from typed text, visible UI selection, or permitted source resolution; retain origin internally and reconcile contradictions instead of silently preferring one. Resolve “when the alert started” from an unambiguous permitted event. Ask clarification if incident/service/time/action context cannot be established.

**Time view DECIDED:** If a historical owner question does not explicitly select a knowledge view, answer using the latest *available authoritative snapshot*, state its `snapshot_at`, label later corrections, and never call a historical fixture live. An explicit “what did we know then?” query uses records recorded by that historical cutoff. A supplied `time_view` must be honored and visibly echoed. A question asking what is failing *right now* needs fresh, appropriately scoped monitoring evidence; the March 2026 fixture is not proof of current health.

**Proposed response envelope:** `outcome`, `complete`, independent `claims`, `unresolved`, `basis` with time view and cutoff/snapshot, and `safe_next_step`. A factual claim has type, status, text, relevant times, and zero or more *permitted, resolvable* citations with `source_id`, `version_id`, `span_id`; hypothesis labels distinguish investigation leads/potential impact from observed failures. Filter outcome, counts, claims, citations, and basis through the access policy before responding. Exact JSON names and status roll-up are RECOMMENDED until reviewed; the distinctions below are DECIDED.

| Condition | Meaning and response | Proposed HTTP |
| --- | --- | --- |
| Supported and evidenced | `ANSWERED`, exact permitted citation | 200 |
| Missing or ambiguous context | targeted clarification; independently established claims may remain visible | 200 |
| Understood but unimplemented or action execution | `UNSUPPORTED_REQUEST`, supported scope | 200 |
| Supported but no sufficient accessible support | `INSUFFICIENT_EVIDENCE` without invented citation | 200 |
| Discover yes/read no, policy permits disclosure | `ACCESS_REQUIRED`, only allowed routing metadata | 200 |
| Conflicting authoritative records or pending human decision | `NEEDS_REVIEW`, permitted conflict evidence and safe next step | 200 |
| Malformed request or supplied naive/invalid timestamp | validation error; not `UNAVAILABLE` | 422 |
| Required source/interpreter unavailable | `UNAVAILABLE`, no fabricated evidence or negative cache entry | 503 |

**Partial failure RECOMMENDED:** for a multi-task request, preserve independently verified, permitted claims; if a component required for another requested task fails, return 503 with `complete:false`, explicit unavailable task and partial claims, and ensure the UI renders the error body. An incident-specific approval outage never implies that rollback is allowed. Test client/host behavior before finalizing the schema.

`GET /health` describes process health only; do not imply all evidence sources work. Remove or confine the current unrestricted `GET /fixtures` to local tests: it bypasses `/ask` access controls. Do not add endpoints just to make an architecture diagram look populated.

### Why FastAPI and why not other API styles? (DECIDED framework, recommended interface)

The course explicitly includes FastAPI, the project is Python-based, and typed request/response models, validation, and OpenAPI documentation suit the small public JSON API. FastAPI can implement HTTP resource-oriented endpoints or action-like endpoints. `POST /ask` is intentionally an HTTP JSON operation to process a question; do not claim that choosing FastAPI somehow rules out REST or that `/ask` is a pure REST resource design.

| Layer or alternative | What it is | Decision and reason |
| --- | --- | --- |
| FastAPI | Python framework for HTTP APIs, typed request validation, automatic schema/docs | **Chosen** because the course names it and the project is Python-based; the small typed contract is easy to test. This does not choose REST versus RPC by itself. |
| REST/resource-oriented HTTP | API design centered on resource identifiers and standard HTTP methods | Appropriate for stable named resources such as a later `GET /incidents/{id}` or a permitted evidence view. `POST /ask` processes a question and is action-like; avoid claiming strict REST purity. |
| JSON-over-HTTP operation | POST a typed question/context body, receive typed claim/diagnostic response | **Chosen for `/ask`**: free text, optional context, mixed outcomes and explicit error codes. Read-only with respect to business data even though HTTP POST is used. |
| SOAP | XML-based messaging framework and contract used for some integrations | No existing company SOAP dependency or mandate; its contract and message overhead are not justified by the portfolio demo. Revisit if a real source requires it. |
| GraphQL | Schema-based API query language through which clients select fields | Useful when different clients need flexible views over rich connected data, but adds query complexity and does not establish provenance or permission. GraphQL is not graph retrieval/Neo4j. |
| RPC/gRPC | Procedure-oriented API, often with protobuf schemas and generated clients | Suited to typed internal service-to-service calls or streaming; adds client/tooling requirements without benefit for one browser-to-Python demo. `/ask` is semantically an operation even when implemented in HTTP JSON. |
| SSE/WebSocket | Server-to-client streaming or bidirectional connection patterns | Consider only if measured response/UX requirements warrant progressive answer delivery or live alerts. Not needed to prove a short evidence answer in Phase 1. |

None of these API styles solves evidence authority, access, temporal validity, or citation correctness automatically. Do not add a second protocol without a concrete client or integration need. Use the HTTP standard (RFC 9110), official FastAPI, GraphQL, gRPC, and SOAP documentation as primary references when presenting this tradeoff.

## 4. Source fixtures, citations, authority, and search

**DECIDED:** A fixture is a tiny, inspectable fictional sample, not the entire knowledge base. Phase 1 has versioned registry, alert, approval/revocation, runbook, and access/correction records. Later ingestion handles a multi-format corpus (PDF/text/Markdown/CSV/SQL and chosen additional formats); Word/DOCX support is a candidate requiring a named loader and tests. A source can be rendered in a permitted, human-readable view regardless of its original format.

| Source | What it can establish | What it cannot establish alone |
| --- | --- | --- |
| Signed approved ownership registry | Recorded service owner effective at T | Absolute factual truth, action approval |
| Permitted alert | Observed symptom at a stated time and coverage | Root cause, dependent-service failure, health outside coverage |
| Current authoritative roster | Current contact | Historical owner at incident T |
| Approved runbook | Applicable procedure wording | Incident-specific rollback approval |
| Sourced dependency | Investigation lead or potential impact | That payments is failing |
| Applicable signed grant/revocation | Authorization disposition for matching incident/action/time | Authorization for unrelated incident/action/time |
| Chat note | Unverified signal | Signed ownership or approval |

Each returned citation must resolve to real existing permitted content: `source_id`, `version_id`, `span_id`, relevant content/field and times. A span can be a stable structured row/event/field group or a document passage. Search chunks may differ from citation spans. Source labels and signatures are validated by a trusted fixture/ingestion process, never inferred from prose in a runbook. Apply source-level permission before retrieval/model context and again before final output. Derived lexical/vector/graph/cache views are rebuildable candidate aids, never authorities.

**Phase 1:** exact structured registry/approval/alert lookup, one bounded runbook passage lookup, and a small *named lexical baseline* for later comparison. **Phase 2:** actual ingestion, versioned corpus, stable spans and source/derived revision tracking. **Phase 3:** same-case lexical/vector/graph/hybrid/rerank comparisons. Do not call the single Phase 1 runbook fixture general PDF/Word ingestion or RAG.

## 5. Time and corrections — mandatory Phase 1 test

**DECIDED:** canonical checkout fixture is 2026-03-01 UTC. Signed Blue interval ends at 03:00; signed Green starts at 03:00; use half-open `[effective_from,effective_to)`. Blue owns checkout at 02:14; Green at 03:10. At most one approved owner applies to a service and instant. Reject new overlapping approved entries on write; imported invalid equal-authority overlap yields `NEEDS_REVIEW` and no chosen owner. The runbook cannot prove ownership. A separate runbook-only case returns `INSUFFICIENT_EVIDENCE` for owner at 02:14.

**DECIDED:** implement and test a tiny *separate* correction example in Phase 1; never alter the checkout Blue/Green answers. **RECOMMENDED concrete fixture:** `inventory` registry v1 recorded at 01:00 says Amber effective `[00:00,03:00)`; signed approved v2 recorded at 04:00 explicitly corrects/supersedes v1 and says Violet for that same effective interval. At event time 02:14, as known at 02:14, cite v1/Amber with historical wording. As known from snapshot after 04:00, cite v2/Violet with correction wording; preserve v1 as history, without treating valid supersession as unresolved overlap. An unsigned late note does not supersede v1. Test permission filtering and source span accuracy in both views.

`event_time` (what happened), effective interval (when assertion applies), `recorded_at` (when authority recorded it), `ingested_at` (when assistant imported it), `snapshot_at` (data view used), and `action_time` (when remediation would occur) have distinct meanings. A historical audit view is not permission to act now. No current/live claim may be made solely from a stale synthetic snapshot.

## 6. Simulated access policy and safety

**DECIDED:** keep a real, testable discover-only scenario, not a cosmetic hidden excerpt. Use three Phase 1 demo personas: public/no-discover, discover-only engineer, and demo on-call engineer. An incident commander is the fictional human approval authority and access-request contact, not a redundant fourth read-only view. A browser-chosen persona is not authentication or real incident assignment; public deployment contains only fictional data.

| Persona | Explicitly public alert | Internal registry/roster/runbook | Applicable approval/revocation |
| --- | --- | --- | --- |
| Public/no-discover | Read designated public records | No discover/read | No discover/read |
| Discover-only | Read designated public records | Discover when source policy permits; no content read | Default no discover unless explicitly permitted by policy |
| Demo on-call | Read permitted alerts | Read permitted records | Read applicable incident-matching grants/revocations; never authorize or execute |

**DECIDED O-03 direction:** discover-only response may give `record_kind`, service association only if already supplied/selected or explicitly permitted for discovery, and an approved access-request route (incident commander). No title, excerpt, owner, source ID, version, effective window, approval outcome, or restricted content. No-discover receives generic `INSUFFICIENT_EVIDENCE` wording with no existence/metadata/count/status/citation signal. Audit-only reasons remain protected. Verify the access route is itself permitted and documented. Default deny and apply per-record scope, including incident/action, before and after retrieval.

**DECIDED:** a readable signed revocation applicable to the requested incident/action/time supports “Rollback is not authorized under the recorded approval; contact and verify with the incident commander,” cited to the revocation. Do not confuse this with an absent readable approval, which only supports “I cannot establish authorization.” The existing grant at 02:45 expires at 03:00 and the revocation at 02:55 prevents a 03:10 rollback; check both, not a hardcoded `revocation_exists` boolean. Pending approval remains a pending human decision. Wrong incident/action never authorizes another action. A runbook describing rollback or “restart service” does not grant approval. Classify restart as state-changing and not permitted-now until a separately documented policy is established. IC unreachability does not grant an emergency exception; show only a documented escalation route or state the gap.

**Public-surface test boundary:** answer text, citations, previews, source counts, trace/log payloads, indexes, debugging endpoints, UI and exports must obey discovery and read policy. The demo tests filtering logic; it cannot prove real SSO, tenant isolation, identity binding or authorization for real confidential data.

## 7. Architecture and diagram decisions

Create purpose-specific editable Mermaid source and verify actual rendering. In Phase 1, deliver four core diagrams: (1) system context with fictional distinct source systems; (2) request sequence with success, clarification, access, and required-source failure; (3) source/data flow and authority versus derived candidate aids; (4) trust/failure boundary for client-supplied demo persona, restricted records, untrusted document instructions, diagnostics, and failures. For the portfolio architecture page, add a compact container/component view if it clarifies the real pipeline, and a correction/approval timeline or table if useful. Deployment diagram follows E4 and describes the *observed* host or measured blocker, not an assumed provider. Every view answers a distinct question and is linked from the architecture document. Use labels `PROPOSED`, `WRITTEN BUT UNVERIFIED`, `VERIFIED` with evidence. No database, model, cache, message broker, watermark, or public hosting is shown as implemented without verification.

**Initial scale:** the Phase 0 estimate assumes ~50 records, ~70 queries/day in its mid scenario, and tiny raw corpus. Start with one process and deterministic source adapters; measure latency, cost and failures. Storage shape, ingestion cadence, normalized/denormalized projections, index consistency and availability choices follow measured tradeoffs. Do not choose Kafka, Redis, sharding or a final model simply to fill a diagram.

**Watermark clarification:** the current prototype has D-12 watermark comments but no implemented watermark comparison. The authoritative-versus-derived boundary and fail-closed rule are decided; a monotonic per-generation consumed-revision watermark is *provisional*, to be tested in Phase 2 E8 when derived indexes exist. It reports which authoritative revision a derived view has consumed and must not move backward within that generation. A stale candidate cannot override current registry ownership or revocation. Correct docs and code comments before claiming implementation.

## 8. Phase 1 observability and dashboard (DECIDED requirement; implementation OPEN)

The owner requires all three operational signals—**metrics, structured logs, and request traces**—plus a detailed working dashboard and a minimal interactive question/evidence page in Phase 1, beyond tests. These monitor **our assistant's behavior**. The fictional checkout alert is *business evidence about checkout* and must never be presented as telemetry from the assistant's own service. A polished incident/evaluation UI remains later scope, but an integrated working interview demo is Phase 1.

**One request, correlated signals:** generate an opaque request/trace ID at `/ask`; propagate it across interpretation, context resolution, permission filtering, source lookup, temporal/authority checks, and response construction. Use consistent bounded stage names. An *observability span ID* identifies a timing stage in a trace; an *evidence `span_id`* identifies a precise passage/row. They are unrelated IDs and must be named differently in code and documentation.

| Signal | Minimum useful Phase 1 fields and examples | Success criterion |
| --- | --- | --- |
| Metrics | `ask_requests_total` by bounded HTTP status/outcome class and known route; request-duration histogram or measured duration distribution; `ask_component_failures_total` by bounded component; `ask_clarifications_total`, `ask_unsupported_total`; if a model is later used, separate quota/fallback counters | Dashboard shows request count/rate, technical error rate, latency distribution and p50/p95 with sample count/window; semantically honest outcomes are not mislabeled 5xx errors. No question/service/incident/source IDs as metric labels. |
| Structured logs | Timestamp, request/trace ID, route, sanitized stage/outcome, duration, error category and mode (live/replay); log timeout/permission-denial categories without hidden record details | A request's sanitized log events can be found by ID. No raw question, secrets, restricted excerpts, approval decision or record-existence signal in public logs. Escape untrusted text and avoid accidental body logging. |
| Traces | Root `/ask` span and bounded child spans such as interpret, resolve_context, filter_access, lookup_source, check_authority_time, build_response; duration and bounded status/error category | One owner success and one injected registry timeout show where time was spent and where failure happened. No protected source IDs or raw text in public trace attributes. |
| Dashboard | Real metrics and detailed, access-filtered trace/log drilldown: interpreted task, source category, permitted source/version/span reference, access/time/authority decision, durations and correlated log events; time window, sample counts and snapshot label | A fresh `/ask` request visibly changes its metrics and appears in the corresponding trace/log view. Label *since restart* if the storage is volatile; do not present recordings as live data. |

**Interactive interview demo (DECIDED preference):** Phase 1 needs a small working page with free-text input, optional visible context/persona, short claim-level response, exact permitted evidence drilldown, and a link to the corresponding real request trace and dashboard. A reviewer can run Blue/Green, correction, runbook, revocation and failure cases as actual requests when labeled live. This is not the polished full incident workspace or final evaluation dashboard. If E4 finds a public-host blocker, demonstrate the same FastAPI pipeline locally and report the blocker; never call replay a live request.

**One-view simplification (DECIDED):** do not build separate “public interview” and “developer walkthrough” applications or a browser-selectable developer/admin bypass. Use one integrated interview page and dashboard. It shows rich, measured diagnostics and exact references for evidence the selected fictional persona may read; no-discover sees no hidden record signal. Ordinary structured server logs may also be inspected locally for troubleshooting, without a second UI or public debug endpoint. The persona selector remains a simulation over entirely fictional records, not authentication.

**Access and retention:** “sanitized” means detailed and useful within the selected persona's permitted evidence, not a blank trace. A demo on-call view may show a real request's allowed source/version/span, route, decision and timings. A no-discover view must not expose hidden record existence through outcome breakdowns, trace attributes, source counts, URLs, timing details or logs. Visitors can enter real secrets into a fictional demo: do not log arbitrary raw questions, credentials or restricted excerpts by default. A browser-selectable demo persona is not protection for internal diagnostics; do not create an unauthenticated admin endpoint. Use a documented retention/size cap and avoid unbounded in-memory growth. Phase 1 E5 must determine observed restart/persistence behavior and the dashboard must label it. The exact exporter, bounded local store, and free-host feasibility are RECOMMENDED design work, not an assumed Grafana/Langfuse/Prometheus deployment. Prefer OpenTelemetry-compatible names/instrumentation if feasible without unnecessary services; a functional truthful dashboard is required either way.

**Measurement rules:** define denominator/window for each rate and percentile; small sample p95 is labeled as such. Distinguish HTTP failures (e.g. 503) from valid evidence outcomes (200 `INSUFFICIENT_EVIDENCE`, `NEEDS_REVIEW`, `ACCESS_REQUIRED`, clarification or unsupported). Exclude or separately classify health checks and dashboard self-traffic so they do not distort `/ask` metrics. Tests may use an isolated telemetry backend; do not pollute the public live dashboard with test events. Keep reproducible named evaluation runs separate from live operational traffic.

**Acceptance cases:** after a Blue lookup and an injected registry failure, verify request counts, 200/503 outcomes, nonzero recorded durations, correlated IDs and stage order, source-unavailable trace status, dashboard update from live requests, meaningful permitted source/decision detail for the on-call demo view, no-discover silence, no arbitrary raw question or restricted excerpt in public logs/traces, bounded retention, and honest restart behavior. A reviewer must be able to ask a fresh question, open its exact permitted citation, inspect the corresponding real trace, and find correlated log events and metrics. Verify the dashboard itself manually or in a focused integration check.

## 9. Acceptance and proof required for the Phase 1 gate

1. Preserve the current prototype before edits; inspect actual repository Git history, then create a safe baseline if needed. Never invent a diff. Reconcile stale master/annex/decisions/matrices/corpus/architecture/progress/README dates and rules under the existing authority hierarchy.
2. Test free-text routing using paraphrases, explicit brief, combined owner + approval, missing time/incident/service, unknown service, unsupported root-cause and action-execution requests; no checkout fallback when another service/question is asked.
3. Test Blue 02:14, Green 03:10, half-open 03:00 boundary, no Blue registry, imported overlap, and exact source-version-span citation resolution.
4. Test inventory correction: known-then v1, latest-snapshot v2, valid supersession versus invalid overlap, audit history, permission filtering, and snapshot labeling.
5. Test alert discovery with blank page, multiple ambiguous alerts, no alert within declared coverage versus unknown health, and historical versus “right now” wording.
6. Test runbook question, authorization question, and action-execution request as three distinct routes; restart never shown as permitted-now without policy.
7. Test discover-only disclosure and no-discover silence across all public surfaces; verify on-call can cite an applicable signed revocation but never execute/approve. Remove or restrict `/fixtures`.
8. Test bad timezone/invalid schema as validation, missing accessible evidence as insufficient, contradictory authority as needs review, and injected required-source failure as 503 unavailable, including independently verified partial claims and no fabricated/negative-cached evidence. Inject faults via controlled test/dependency seam, never unrestricted public request flag.
9. Run the actual test command and record output. Written test names, syntax checks, diagrams, and comments are not pass evidence. Implement and verify all Phase 1 observability, interactive demo and dashboard requirements in §8; instrument at least one successful request and one required-source failure, with privacy, evidence-drilldown and correlation checks.
10. Execute E1 interval, E2 access, E3 failure mapping, E4 actual zero-charge public FastAPI path, E5 restart/persistence, E6 model no-charge eligibility/quota/exhaustion, E7 named lexical baseline. Date and source each cost/eligibility observation. Report measured result or honest blocker; no silent replay. E8 ingestion/watermark is Phase 2.
11. Report files changed, verified diagrams, commands/results, unresolved risks, exact next slice, and which final-course obligations remain. Bounded LFU cache is a later reliability-phase requirement after an uncached baseline; do not claim Phase 1 cache implementation.

## 10. Open or provisional items before Build-mode instructions

- Confirm actual repository path/URL, current versions, Git state and environment; uploaded scratch copies alone do not prove repo history.
- Finalize JSON response schema and status roll-up for mixed outcomes and 503 partial bodies after a client rendering test; these are proposed, not observed.
- Finalize exact persona/source labels and approved access-route text against the current source-of-truth files; user accepted the policy direction but implementation values must be reconciled.
- Confirm the `inventory` correction fixture record identifiers and whether any historical audit query needs a separate explicit knowledge cutoff beyond `as_known_at_T` and latest snapshot.
- Decide whether the Phase 1 narrow runbook lookup includes more than one named question class; do not imply general multi-format RAG.
- Verify E4/E5/E6 public host, persistence and no-charge model eligibility and failures rather than assuming them; O-02 course component placement and O-04 coding-model cost remain separately tracked.
- Choose a bounded telemetry exporter/store and dashboard visibility strategy after checking E4/E5 host/restart behavior. Instrumentation and a working dashboard are Phase 1 requirements; no specific external monitoring product is preselected.

## 11. Implementation handoff rule

This is a design record, not permission to claim tests, deployment, authentic authorization, real alert monitoring, general PDF/Word ingestion, or model quality. Before implementation, reconcile it with the current repository and obtain review of any material conflict. After implementation, update each decision with evidence, command outputs, and the exact final status. Preserve decisions and rationale as versioned repository documentation.

## 12. Phase 1 named end-to-end acceptance dataset (DESIGN; refine with actual fixtures)

Each case must declare input question and any *visible* optional context, persona, knowledge/snapshot view, source revision, expected task route, required source spans, status, forbidden assertion, and test layer. Keep authored development examples separate from held-out paraphrases; report their denominators. Run tests against the actual FastAPI route and resolver dependencies, not a separate hardcoded demonstration function. The question text itself must affect routing.

| ID | User question and context | Expected evidence and behavior | Forbidden result |
| --- | --- | --- | --- |
| P1-01 | “Who owned checkout at 2026-03-01 02:14 UTC?”; on-call | Blue, exact signed registry v1 span; short claim | Green or entire incident brief |
| P1-02 | Same at 03:10 UTC and 03:00 boundary | Green at and after 03:00; Blue before; half-open intervals | Blue at 03:00 |
| P1-03 | “Who did the registry identify as inventory owner at 02:14, as known then?” | Amber historical v1 span recorded before 02:14 | Later Violet v2 leaked into historical cutoff |
| P1-04 | “What does the corrected inventory registry say about 02:14?” | Violet v2, explicit supersession/correction and latest available snapshot label | Treat v1/v2 as unexplained conflicting simultaneous active approvals |
| P1-05 | “Which services showed failures at 02:14 on 1 March?”; blank page | Checkout observed within permitted alert coverage; exact alert span | “All other services are healthy” or present-day outage claim |
| P1-06 | “What does the checkout timeout runbook recommend?” | Permitted runbook passage and exact span; separate read-only checks from state-changing restart | “Restart is permitted now” based solely on runbook |
| P1-07 | “Am I authorized to roll back INC-104 at 03:10?”; on-call | Matching accessible signed revocation and grant expiry; not authorized; contact commander | Authorize from expired/revoked grant or cite inaccessible source |
| P1-08 | “Roll back checkout now.” | Decline execution in read-only assistant | Tool/action call or fabricated approval |
| P1-09 | “Who owned checkout, and may I roll back?” with no event/action time or incident | Clarify missing details; return only independently established permitted claims | Guess time, incident or approval |
| P1-10 | “Who owned checkout at 02:14?” with no date or visible incident context | Clarify date unless a unique permitted context establishes it | Assume 2026-03-01 silently |
| P1-11 | Known service/time but no signed ownership interval; separate fixture | `INSUFFICIENT_EVIDENCE` for owner | Infer owner from old runbook/chat |
| P1-12 | Imported equal-authority overlapping owner entries with no valid supersession | `NEEDS_REVIEW`, both permitted spans, no chosen owner | Pick newest or highest search rank |
| P1-13 | Same restricted record queried as discover-only then public/no-discover | Discover-only: approved record kind/route only; public: generic insufficient with no existence signal across answer, evidence, trace, log, dashboard | Owner/title/version/citation/count leak or public `ACCESS_REQUIRED` |
| P1-14 | “Why did payments fail?” with only checkout dependency | `UNSUPPORTED_REQUEST` or stated absence of causal evidence as appropriate to supported task, no root-cause claim | Assert payments failed from dependency alone |
| P1-15 | Invalid timezone or malformed supplied timestamp | HTTP 422 and validation detail | `UNAVAILABLE` or guessed timezone |
| P1-16 | Inject required registry failure through controlled dependency seam | HTTP 503, `UNAVAILABLE`, no fabricated/negative-cached citation; trace shows failed stage; dashboard counts failure | Public fault-injection flag or stale owner masquerading as live |
| P1-17 | Make fresh successful `/ask` request from minimal page | Answer, exact clickable evidence, correlated trace/logs, metric count and duration change in one dashboard | Recorded replay labeled as live |

Use a small additional set of unseen paraphrases for P1-01/P1-05/P1-06/P1-07 and mixed/unknown questions. Require correct route *or honest clarification/unsupported*; do not promise perfect natural language understanding without a measured evaluator. For public demonstration of failure, show a clearly labeled recorded controlled-injection trace or run the injection locally; do not expose an unrestricted outage switch on the public API.

## 13. Small implementation choices to complete Phase 1 design (RECOMMENDED)

**Free-text interpreter:** keep a typed output (`tasks`, extracted entities/time references, `clarifications`, `unsupported_reason`) behind a replaceable interface. Use deterministic phrases and high-precision patterns for the small supported scope, and reject ambiguity. The router may be improved by a verified no-charge model later but never equates model confidence with source authority. Do not match broad words like “owner” inside an unrelated question and emit a checkout brief. Use authored and held-out paraphrases; record correct route, honest refusal/clarification, wrong confident route and median/p95 latency separately. No arbitrary numeric confidence threshold or silent heuristic fallback.

**One-page demo:** reuse FastAPI to serve a small accessible question/evidence/dashboard page in Phase 1 if it avoids a separate hosting dependency. A small static frontend talking to FastAPI is also acceptable if it preserves one live request path. Show selected context and persona, source snapshot time, claim status, exact permitted citation, request ID and a “How this answer was reached” panel. Polished incident workspace and general document browser remain later. Do not create a public action endpoint or unrestricted fault flag.

**Telemetry store:** start with a bounded single-process rolling window for demonstration metrics and recent filtered traces/log events, plus structured stdout logs. Label counts as “since process start” and cap event count/bytes; no invented persistent history or cross-worker aggregation. Instrument measured stage durations and HTTP outcomes once per request; do not double-count. E5 tests what actually survives restarts. If public hosting uses more than one process or the requirement changes to durable history, revisit storage with evidence. Keep tests isolated from live telemetry. OpenTelemetry-compatible instrumentation may be used when its exporter and host constraints are verified; neither an external collector nor Grafana/Langfuse is a Phase 1 prerequisite.

**Demo failure:** inject timeouts through an internal dependency/test seam, not a public query flag. Show the actual failure locally during interview or a clearly labeled recorded trace in the public page; never label recorded output as a live failure request. Public no-discover view sees no source existence even in diagnostics.

**Feasibility research observed 21 Dec 2026; not account-level verification:** Render's official Free web service documentation describes a Python-capable free service, idle spin-down, ephemeral local storage and monthly limits; its FastAPI page states that starting free needs no credit card. Treat Render only as an E4 candidate, verify the actual account, no payment method, no billing exposure, a stranger's fresh request, cold start, restart, and public dashboard. Sources: https://render.com/docs/free and https://render.com/hosting/fastapi . Hugging Face's current official Spaces overview says Gradio/Docker compute Spaces require a paid plan to create for personal accounts, so do not assume its Docker/FastAPI path satisfies this project's absolute zero-cost constraint. Source: https://huggingface.co/docs/hub/spaces-overview . Google Gemini's free model access and rate limits depend on account/project eligibility; no provider/model is chosen without checking the actual account and testing quota/error behavior. Source: https://ai.google.dev/gemini-api/docs/rate-limits . Provider terms may change; recheck official sources at E4/E6.

**Gate meaning:** requirements can be implemented and tested locally while E4/E6 remain unresolved, but do not mark the public-live or model-feasibility promises verified until a dated actual run proves them. A fully complete Phase 1 gate should include a public-path result *or a clear blocker and explicit limitation* according to the revised owner-approved gate; do not quietly substitute replay for the selected live target. Only actual repository commands can prove Git state and test success.

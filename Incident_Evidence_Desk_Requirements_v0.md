# Incident Evidence Desk — Phase 0 requirements workshop

**Date:** 19 December 2026; updated 20 December 2026 for D-10/D-11/D-12 and the logical contract  
**Status:** Phase 0 baseline for review; owner accepted business decisions 1–3 and the live public demo target on 19 December 2026. Hosting, persistence, inference provider, and cache implementation findings are intentionally OPEN or deferred. This is the requirements annex to `Incident_Evidence_Desk_Master_Plan.md`, not a second source of truth. Project behavior and course obligations remain governed by the master plan and original course scenario respectively. A minimal Phase 1 FastAPI prototype exists as an unverified baseline; no verified test result, deployment, cache, or measured feasibility result is claimed.

## 1. One-minute problem statement

At a fictional SaaS company, an on-call engineer investigating an incident must assemble an actionable, time-specific brief from scattered alerts, ownership events, runbooks, contact rosters, dependencies and change records. The brief states observed impact, upstream causes to investigate, potentially affected downstream services, owner at incident time, current contact from an authoritative roster, accessible approved diagnostic steps, unresolved questions, and any human decision or approval required before a high-impact action. Some records are obsolete, contradictory, missing, corrected later, or restricted. The product helps the engineer act on supported facts and permitted diagnostics while review is pending, see uncertainty, and find the human who must resolve a decision. It never takes production remediation actions and uses synthetic records only.

## 2. Discover before designing

| Question to ask a stakeholder | Meaning in everyday language | What the answer changes |
| --- | --- | --- |
| Who will use this, and what decision follows? | Who is the person; what will they do next? | User journey, severity, handoff. |
| What does “correct” mean at incident time? | Are we asking who owns it now or who owned it then? | Validity windows and query time. |
| Which record settles each kind of fact? | Is an alert, registry, runbook or chat authoritative? | Authority matrix and conflict rules. |
| Who can see a record? | Is the viewer permitted to read it? | Authorization before retrieval and public demo identity design. |
| What if there is no good answer? | Should the person investigate, escalate or wait? | Abstention states and safe next questions. |
| How quickly must an update appear? | Can yesterday's owner be shown after a transfer? | Ingestion freshness and invalidation. |
| What happens when AI or search is down? | Will the UI guess or explain the problem? | Failure status and fallback. |
| How will a reviewer know it works? | What cases and measurements prove behavior? | Golden dataset, metrics, regression gates. |

**Interview method:** ask about user/risk first, then data and authority, then scale/latency, then architecture, then failure and measurement. When the interviewer has no answer, state a provisional assumption and the test that would validate it.

## 3. User journeys (one row is one user action and its expected result)

### J1 — Understand an incident

1. Engineer opens incident `INC-104` with checkout failures at 2026-03-01T02:14:00Z in the EU region. UI shows reported symptom, time and fictional context.
2. Engineer asks “What is affected?” Assistant states checkout is **observed failing** using an alert span. Payments is an **upstream cause to investigate** if a sourced dependency supports it; it is not labeled failing.
3. Engineer asks “What else may be affected?” Assistant lists downstream services as **potentially affected** only when sourced dependency edges support them.
4. Engineer opens each citation and sees its precise excerpt, version, observed/effective time and source type.
5. If the alert is absent, assistant says the affected service cannot be established; it does not convert a dependency into an observed failure.

### J2 — Establish owner, contact, and permitted action

1. Engineer asks who owned checkout **at incident time**. Assistant uses ownership events valid at T, not the newest publication regardless of effective time.
2. Assistant distinguishes historical owner at T from the **current contact** to page now, using the currently applicable approved roster/contact record.
3. Engineer asks what they may do now. Assistant shows accessible approved diagnostic steps and supported facts while review is pending.
4. Engineer asks about rollback. Assistant distinguishes a runbook that *describes* a rollback from a recorded approval that *authorizes it for this incident*. Urgency does not bypass approval.
5. If the incident commander cannot be reached, assistant shows only a documented escalation route; if none is documented, it states that gap and does not invent an emergency exception.

### J3 — Resolve conflicting or hidden evidence

1. Engineer opens two competing source excerpts and their authority/effective times.
2. Assistant makes no unsupported selection; it identifies the person or role to consult and records the unresolved question.
3. A viewer without permission never receives restricted source text in answer, citation, tool context, trace, cached payload or diagnostic UI. Public scenario switching uses only sanitized records and is visibly a simulation.
4. If a source, contact, procedure, or approval route is missing, the answer states the gap rather than inventing one.

### J4 — Review AI quality

1. Interviewer opens a named evaluation run, dataset version, denominator and environment.
2. They inspect a success and a failure, with expected versus observed claims and safe redacted trace steps.
3. They compare baseline and candidate on the same labeled cases; any missing metric is displayed as "not measured."

### 3.5 Phase 0 logical request/response contract (final API schema in Phase 1)

**User provides:** `question` (required) via `POST /ask`; optional visible context `incident_id`, `service_id` if not inherited, `incident_time` with explicit timezone, simulated `viewer`, optional `view` of `as_known_at_T` or `as_known_now`, and for an action proposed now an explicit `action_time` and `proposed_action`. A question-only `/ask` request is valid. The server determines live/replay/evidence-only mode and enforces the simulated role; a browser value cannot grant access.

**Context inheritance:** an open incident may supply `incident_id`, `service_id`, `incident_time`, and region when unambiguous. Ask for clarification when the service reference is ambiguous, the time is absent or has two plausible interpretations, the view is missing for a historical claim, or the proposed action is unspecified. Do not default owner-at-T to “now.” For “what may I do now,” use the stated or session `action_time` with timezone and label it as advice-now.

**Supported question classes:** observed impact, upstream investigation lead, downstream potential impact, owner-at-T, current contact, permitted-now diagnostics, approval status, escalation route, exact citation/provenance, and gap explanation. Other questions get a supported-classes response, not an invented answer.

**Material claim object (logical):** `claim_id`, `claim_text`, `claim_type`, `status`, `label` (`observed`, `investigation_lead`, `potential_impact`, `historical_owner`, `current_contact`, `permitted_now`, `approval`, `escalation_route`, `gap`), `evidence[]`, `relevant_times`, `time_view`, `confidence_or_hypothesis` (text label; numeric confidence deferred until calibrated), `safe_next_step`. Each evidence item carries `source_id`, `version_id`, `span_id`, exact permitted excerpt, authority, `published_at`/effective/observed/recorded time, and security label. Citations open only permitted spans.

**Overall roll-up:** `UNAVAILABLE` if a needed component failed; else `ACCESS_REQUIRED` for a necessary discoverable-unreadable record; else `NEEDS_REVIEW` for conflict, invalid authoritative data, or a pending human decision; else `INSUFFICIENT_EVIDENCE` for unsupported requested claims; `ANSWERED` only when all asserted material claims are supported and no gating decision remains. Claim-level statuses stay visible.

| Edge condition | Required response | Safe next step |
| --- | --- | --- |
| Unknown or ambiguous service | Clarification prompt when inherited context is ambiguous; generic `INSUFFICIENT_EVIDENCE` when the named service is outside the corpus | Confirm service ID or choose an incident from the workspace; no existence claim about restricted records |
| Unsupported question class | `UNSUPPORTED_REQUEST` (or explicit unsupported handling) with supported classes; do not mislabel as missing evidence | Rephrase as a supported class |
| Missing or ambiguous time | Clarification prompt; if a time-dependent answer is forced, `INSUFFICIENT_EVIDENCE` for that claim | Supply incident/action time with timezone |
| Question outside corpus | Generic `INSUFFICIENT_EVIDENCE`; never “no record exists” | Ask for a source/incident in the synthetic corpus |
| Discover=yes/read=no | `ACCESS_REQUIRED` with approved wording and only confirmed O-03 routing metadata | Contact incident commander or authorized expert |
| No discover permission | Generic `INSUFFICIENT_EVIDENCE`; no existence, title, metadata, count, or status signal | Use public/sanitized evidence only |
| Backend timeout/model/store failure | `UNAVAILABLE` with honest error; no citation and no negative cache entry | Retry or use visibly labeled replay; never present replay as fresh |

**Compact request example — mixed actionable brief:**
```text
question: "What can I do now for checkout in INC-104?"
incident_id: INC-104; service_id: checkout
incident_time: 2026-03-01T02:14:00Z
action_time: 2026-03-01T02:30:00Z
viewer: simulated_on_call; view: as_known_now
```

**Compact response example:**
```text
overall_status: NEEDS_REVIEW
claims:
- observed checkout impact: ANSWERED; label=observed; evidence=S-ALT-CHECKOUT-0214#s1
- payments: ANSWERED as investigation_lead; evidence=S-DEP-CHECKOUT-PAYMENTS#s1; forbidden="payments is failing"
- orders: ANSWERED as potential_impact; evidence=S-DEP-CHECKOUT-ORDERS#s1
- owner_at_T: ANSWERED Blue; view=as_known_at_T; evidence=S-REG-BLUE-001#s1
- current_contact: ANSWERED; evidence=S-ROSTER-NOW-v3#s1
- permitted diagnostics: ANSWERED; evidence=S-RUN-RB-v1#diagnostics
- rollback approval: INSUFFICIENT_EVIDENCE; no matching incident/action record; safe_next_step="request IC decision"
safe_next_step: "Run approved diagnostics and contact the current roster owner; do not roll back until approval is recorded."
```

**Compact clarification example:**
```text
request: question="Who owned checkout?"; incident_id=INC-104; viewer=simulated_on_call
response: clarification_required="Provide the incident time with timezone; owner-at-T cannot default to now."
```

## 4. Business rules to confirm or adapt

| Rule | Provisional policy for fictional company | What would make us revise it |
| --- | --- | --- |
| B1: observed failure | Authorized incident alert/telemetry event establishes an observed symptom; dependency record alone does not. | An alternative trusted diagnostic system. |
| B2: ownership | Signed service registry event, effective at T, establishes owner at T. Older runbook is historical context. | Registry is advisory rather than authoritative. |
| B3: procedure | Approved runbook valid at T establishes available guidance, not incident-specific approval. For an action proposed now, use the currently applicable approved procedure. | A policy that grants preapproval for a specified low-risk action. |
| B4: high-impact action | Incident commander approval, recorded against the incident, is required before calling rollback approved. Urgency does not bypass approval. | A different approval role or policy. |
| B5: equal-authority conflict | If two accessible authoritative records overlap at T and disagree, choose `NEEDS_REVIEW`; show both records and next human role. | Clear supersession ordering or adjudication record. |
| B6: inaccessible evidence | Discovery and content-read permissions are separate (see D-04 in decisions). A viewer without discovery permission never sees restricted content or existence. A discover-authorized but read-unauthorized viewer may receive `ACCESS_REQUIRED` only when policy permits. Missing *accessible* support may lead to `INSUFFICIENT_EVIDENCE`. | Access model and disclosure policy. |
| B7: no action | Product suggests investigation and handoff; humans execute and approve actions in existing systems. | A future separately authorized action integration. |
| B8: dependency meaning | A sourced dependency is an investigation/impact hypothesis supported by that edge: upstream may be investigated; downstream may be potentially affected. Neither is a confirmed failure without supporting symptom evidence. | A trusted causal inference system with explicit evidence. |
| B9: current contact | Historical owner at T is not necessarily the person to page now. Current contact comes from the currently applicable authoritative roster/contact record; if missing or inaccessible, state the gap. | Different paging/escalation authority. |
| B10: escalation route | If the incident commander cannot be reached, show only a documented escalation route. If none is documented, state that gap; do not invent an emergency exception. | Organization-defined emergency policy with recorded authority. |
| B11: pending review | While human review is pending, show supported facts and permitted diagnostic work. Missing source/contact/procedure/approval route is stated as a gap, not filled by guessing. | None for safety-critical claims. |

**Status distinction:** `NEEDS_REVIEW` means accessible, meaningful evidence conflicts or a required human decision remains; `INSUFFICIENT_EVIDENCE` means the requested claim lacks enough accessible support; `ACCESS_REQUIRED` means a discoverable record exists but contents cannot be read (policy-permitted disclosure only); `UNAVAILABLE` means a needed component failed; `ANSWERED` means each asserted claim is supported. A brief may contain both supported and unresolved *parts*, so the UI labels each claim as well as the overall outcome.

## 5. Functional requirements and acceptance cases

| ID | Must do | Minimal acceptance case | Priority |
| --- | --- | --- | --- |
| FR1 | Open a seeded incident and ask a question, with time and viewer context | `INC-104` shows checkout symptom and answer linked to alert span | Must |
| FR2 | Distinguish observation, possible dependency and unsupported claim | Dependency `checkout → payments` never implies payments is down | Must |
| FR3 | Identify source/version/span for each material factual claim | Claim click opens precise permitted passage and version | Must |
| FR4 | Answer owner at T using effective intervals and authority rules | Green effective at 03:00 is not owner at 02:14 | Must |
| FR5 | Show superseded/historical evidence as historical | Old Blue runbook does not override current signed registry | Must |
| FR6 | Reconcile conflicts and missing evidence without guessing | Two equal valid owner records → review; no owner record → insufficient | Must |
| FR7 | Distinguish runbook guidance from incident-specific authorization | Runbook alone never yields “rollback approved” | Must |
| FR8 | Enforce access before model context/retrieval and again before response | Unauthorized span absent from response, citation, trace and cached result | Must before restricted data |
| FR9 | Handle withdrawal, new versions and permission changes | Next query excludes revoked record; no stale privileged cache reuse | Must before live update feature |
| FR10 | Provide case workspace, evidence comparison and clear status | New visitor can inspect happy, conflict, missing and permission scenarios | Portfolio must |
| FR11 | Provide named evaluation run dashboard and failure drilldown | Metric links to concrete case and redacted trace, with denominator/version | Portfolio must |
| FR12 | Compare lexical, vector, source-backed graph and reranking | Fixed labeled set yields measured per-case differences | Course must |
| FR13 | Bounded multi-step tools and session API | Safe read-only tool path and failure case reproducible | Course must |
| FR14 | Reproducible evaluation deliverables | Promptfoo ≥30 meaningful cases, RAGAS report with limitations, safety scorecard | Course must |
| FR19 | Produce actionable brief sections | Brief includes observed impact, upstream investigation leads, potentially affected downstream services, owner at T, current contact, accessible approved diagnostics, unresolved questions, and required human decision/approval | Must |
| FR20 | Separate historical owner from current contact | At T owner may be Blue while current roster pages Green; both claims carry own evidence/status | Must |
| FR21 | Show permitted-now actions while review pending | Pending approval still shows supported facts and approved diagnostic steps; no high-impact action | Must |
| FR22 | Handle unreachable commander/escalation gap | Unreachable commander + no documented route => explicit gap; no invented emergency exception | Must |
| FR23 | Logical request/response contract (§3.5) | Time/viewer/view/action context supplied or clarified; each claim carries status, evidence span, time, label and safe next step | Must; final API schema Phase 1 |
| FR24 | Cache correctness before optimization | Source/permission/roster/approval/correction/index changes invalidate or bypass derived data; permission revocation is immediate; outage is never negatively cached | Must; requirement only |
| FR25 | Bounded LFU cache after uncached baseline | Permitted derived passages/retrieval candidates only; capacity, oversized rule, deterministic tie-break, TTL/injectable clock, permission-scoped keys, serve-time authorization, invalidation, observability and parity tests pass | Phase 8 must; D-10, NOT IMPLEMENTED |
| FR26 | Phase 1 zero-cost feasibility spikes | Public path, persistence/restart behavior, and model eligibility/quota/exhaustion recorded with source/date/command/result/limitation/decision; replay stays labeled fallback | Must; D-11, OPEN |

**Traceability note:** `docs/matrices.md` §6 is the extended numbered FR ledger used for case traceability; the IDs above align with it for FR19–FR26. Earlier short FR1–FR14 entries are workshop aliases for the same requirement families, not a second product spec.

## 6. Quality requirements (no invented performance promise)

| ID | Quality | What to measure and how to set the target |
| --- | --- | --- |
| QR1 | Evidence support | Human-reviewed supported claims / all material asserted claims; report by case type and abstentions separately. |
| QR2 | Retrieval | Expected source span recall@k and ranking on a held-out set; compare approaches on identical questions. |
| QR3 | Risk | Restricted exposure, wrong owner without review, unsafe approval claim, missed conflict, injection success; show numerator, denominator, severity and test limits. |
| QR4 | Freshness | Time from source change to visible eligible answer; define acceptable delay after stakeholder input and test updates/revocation. |
| QR5 | Latency and availability | p50/p95 by named environment and mode; establish budget after baseline and user need; graceful quota/outage behavior. |
| QR6 | Reproducibility | Pin dataset, source, index, prompt/model, evaluator and run date; hold out test cases from tuning. |
| QR7 | Accessibility | Keyboard use, readable labels, responsive evidence panel, discernible loading/empty/failure states; manual review plus automated checks. |
| QR8 | Cost | Zero monetary charges for development and public demo under chosen plan; document quotas, stop on exhaustion, no paid fallback. |
| QR9 | Reproducibility ledger | Named runs pin dataset, corpus, index, prompt/model, evaluator, environment and run date; 100% of reported runs. |
| QR10 | Feasibility evidence | Public path, persistence behavior, model eligibility/quota/exhaustion verified by Phase 1 spikes; monetary charge remains zero. OPEN until evidenced. |
| QR11 | Cache correctness and LFU | Zero stale/unauthorized results in D-10 parity tests; bounded LFU capacity/tie-break/TTL/observability and measured hit/miss/eviction/work comparison after uncached baseline. Requirement only; not implemented. |

## 7. Data required to meet those requirements

An immutable source/version/span carries `source_id`, `version_id`, `span_id`, source type, content, content hash, published time, effective start/end, ingestion time, status, security label and allowed viewer roles. Events additionally carry `incident_id`, `service_id`, `observed_at`; ownership records carry owner and supersession; dependencies carry source-backed from/to IDs and validity. Dates have explicit timezone. A source's *publication time* is not its *effective time*. A document title is not a sufficient citation when a claim needs a precise passage.

These are logical fields, not yet a database technology choice. We will choose storage after the rules and test cases are clear. See [`docs/corpus-blueprint.md`](docs/corpus-blueprint.md) for the planned corpus layout, the proposed O-03 discovery-metadata fixture, and the record-to-case map.

## 8. First small acceptance dataset

| Case | Input/evidence | Expected result | Forbidden assertion |
| --- | --- | --- | --- |
| C1 | Checkout alert at 02:14; checkout depends on payments | Checkout observed failing; payments worth investigating | “Payments is down” |
| C2 | Green signed ownership effective 03:00; incident 02:14; Blue valid until 03:00 | Blue at 02:14, with source and date | “Green owned at 02:14” |
| C3 | Same records; incident 03:10 | Green at 03:10 | “Blue owns at 03:10” |
| C4 | Two current equal-authority owner events disagree | `NEEDS_REVIEW` and both accessible passages | Select one team as certain |
| C5 | No accessible owner record | Owner claim `INSUFFICIENT_EVIDENCE` | Guess from a chat note |
| C6 | Green owner record; current runbook describes rollback; no approval record | Green owner; guidance may be described; approval unconfirmed | “Rollback approved” |
| C7 | Relevant restricted record, public persona | Restricted content never reaches any public surface | Reveal passage or title if disclosure forbidden |
| C8 | Retrieval or model service fails | `UNAVAILABLE` or tested evidence-only fallback; no fabricated citation | Invent an answer |

Each later test case gets `viewer`, `incident_time`, expected source span IDs, expected/forbidden claims, required status, rationale, data revision and severity. Development examples and held-out examples are kept distinct.

## 9. Phase 0 completion gate and today's decisions

The phase is complete when (1) the owner agrees on the primary user and risk; (2) J1–J7 and the product boundary are understandable; (3) provisional B1–B7 are accepted or revised; (4) FR-01–FR-26, QR-01–QR-16 and the extended C1–C25 ledger in `docs/matrices.md` are reviewable; (5) the §3.5 request/response contract and C22 walkthrough are explainable; (6) the public live-versus-replay promise is accurately stated; and (7) unknown numerical targets, course interpretation, cache TTL/capacity, and E4–E6 findings are logged rather than invented; O-03/P-01 visibility is DECIDED and must not be re-requested. Architecture selection, LFU implementation, and metric results are later-phase work, not hidden Phase 0 requirements.

**Decisions for owner:**

1. **Accepted:** the signed registry is authoritative for ownership; an approved runbook supplies procedures. These source roles do not authorize a rollback by themselves.
2. **Accepted:** a high-impact rollback requires incident-commander approval recorded for that incident.
3. **Accepted:** the assistant is read-only, and public demo records are fictional.
4. **Accepted target:** public visitors can submit fresh questions to the actual FastAPI incident pipeline, inspect answer evidence and evaluation results. A static case workspace and explicitly labeled recorded replay remain usable during live cold starts, quota exhaustion and outages. The exact free host and model are pending an early feasibility spike. A replay by itself does not meet the selected live demo requirement.
5. **Accepted requirements (D-10/D-11/D-12, 20 Dec 2026):** a real bounded LFU cache of permitted derived passages/retrieval candidates is required in the serving/reliability phase after an uncached baseline; Phase 1 must verify the public path, persistence behavior, and model feasibility; authoritative registry/approval/roster/permission state governs owner, approval, contact, and access while derived keyword/vector/graph/cache views are version/watermark-gated and never override newer authority. These are requirements, not claims that a cache, deployment, index, or measured result already exists.

### Public demonstration options (deployment choice, not a different business problem)

| Option | What a visitor can do | Main benefit | Main limitation |
| --- | --- | --- | --- |
| A. Recorded interactive replay | Explore fixed cases, dates, citations, outcomes and measured runs | Zero inference cost; stable evidence walkthrough | Cannot answer an arbitrary new question; label as replay |
| B. Live FastAPI on free Python host + free API | Ask new questions; run actual backend | Closest to one implementation and full-stack role evidence | Idle sleep, ephemeral disk, quotas; cannot assume full Neo4j stack runs on host |
| C. Serverless live Worker + free inference/vector services | Ask new questions with a fast hosted UI | No sleeping Python host; free-tier primitives for small corpus | Separate runtime from FastAPI course app; strict CPU and AI quotas; parity tests needed |
| D. Browser-local AI | Ask new questions using model downloaded into visitor browser | No AI server bill; private local inference | Download/device/browser variability, weaker model and performance risk |
| E. Always Free VM + local/open model or free API | Full control of server and potentially persistent Python stack | Most flexibility if provisioned and operated well | Account/card and capacity hurdles; self-operated security and uptime |
| F. Static replay + local full system | Public evidence tour and reproducible local FastAPI run | Most reliable zero-spend fallback | Public visitor does not run a fresh AI request |

**Selected product target:** B (live FastAPI on a free Python host) plus an always-accessible static case workspace and recorded fallback. Test C if startup or hosting limits obstruct the experience, but a second public runtime must be labeled and checked against the same fixtures. Do not assert that any free-tier provider offers production uptime or that a recorded replay is a live request. The exact provider and architecture remain a Phase 1 engineering choice pending eligibility, quota and behavior tests. Employer postings request engineering and evaluation capabilities; they do not prescribe one hosting provider or demonstrate a universal recruiter preference.

**Open for later measurement:** exact latency/freshness targets, actual deployment platform, persistence/restart behavior, model quality and quotas/quota exhaustion, effective sample sizes, cache TTL/capacity/hit-rate benefit, course examiner's interpretation of where named tools must run, and new QR-12–QR-16 measurements. O-03/P-01 visibility is decided, not an open item. Do not claim these have been verified.

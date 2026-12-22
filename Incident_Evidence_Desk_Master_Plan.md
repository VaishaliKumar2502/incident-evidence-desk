# Incident Evidence Desk: source of truth and learning plan

**Version:** 2.4, contract, fixtures, LFU, Phase 1 spikes and tradeoff teaching reconciliation 20 December 2026  
**Owner:** Vaishali Kumar  
**Status:** product brief and teaching plan; core business and public demo requirements selected, hosting/provider feasibility pending; no implementation or measured result is claimed.  
**Purpose:** build a public, zero-spend portfolio demonstration while learning to design and evaluate AI systems from first principles.

## 1. The problem we will solve

At an invented SaaS company, an on-call engineer investigating an incident needs an actionable, evidence-backed brief they can use right now: what is observed to be failing, what upstream causes are worth investigating, which downstream services may be affected, who owned the affected service **at the incident time**, who to contact now from the currently applicable authoritative roster, which accessible approved diagnostic steps may be taken now, what remains unresolved, and what human decision or approval is required before a high-impact action. The answers are scattered across versioned runbooks, service registry events, change records, incident reports, contact rosters, and informal notes. These sources may disagree, become obsolete, be future-dated, corrected later, or be inaccessible to the current viewer.

**Product:** Incident Evidence Desk is a read-only, human decision-support workspace. It assembles a short incident brief where each material claim has its own evidence and status, labels disputed or historical evidence, shows the chronology, and asks for human verification when authority is unclear. It does not deploy, roll back, run arbitrary code, or authorize remediation. Its central test is whether a person can make a better next decision when the evidence is messy, not whether an LLM can write a fluent answer.

**Key distinctions the brief must preserve:** a `checkout → payments` dependency does not prove payments is failing; a potentially affected downstream service is not a confirmed failing service; historical owner is not necessarily the person to page now; a runbook describing rollback is not approval to perform it. Use time-valid evidence for historical claims and the currently applicable approved procedure for an action proposed now. Urgency does not bypass approval.

**Distinctive five-minute demonstration:** the canonical fictional incident is 2026-03-01 UTC; checkout failures appear at 02:14Z in the EU region. The brief shows the observed checkout symptom, a sourced upstream payments investigation lead, downstream services that may be affected, and the owner supported at 02:14 by a signed Blue registry record valid until 03:00 (with a Green record effective at 03:00 supporting Green at 03:10). It shows the current on-call contact from the approved roster, approved diagnostic steps that are safe now, and a rollback action that remains pending human approval. A runbook-only Blue ownership claim is shown as a separate insufficient-evidence case. The visitor can switch to a *public, sanitized persona fixture* and see restricted content excluded. No real confidential text or live telemetry integration exists.

**Positioning:** an evidence and quality workbench for incident decisions. A generic document chatbot would not demonstrate chronology, conflicting authority, source revocation, permission-safe retrieval, and measured abstention in one coherent workflow. This is a design inference from the sampled roles in Section 12, not a claim that any employer endorses the project.

## 2. Users, outcomes, boundaries

| User | Decision they need | Harm to avoid |
| --- | --- | --- |
| On-call engineer | Locate current owner and approved diagnostic guidance | Follow obsolete instructions or contact the wrong team |
| Incident commander | See contested claims and next verification step | Treat a suggestion as an authorized rollback |
| Knowledge maintainer | Correct a stale or contradictory record | Quietly overwrite historical evidence |
| AI quality reviewer | Diagnose which layer failed | Declare a fluent answer correct because it has a citation |
| Interviewer | Inspect realistic cases and real evaluation runs | Mistake a recorded replay for a live request |

Synthetic records and synthetic demo personas only. No real employer data, credentials, personal information, live incident integration, privileged login simulation that can leak data, enterprise SSO, guaranteed availability, or commercial production claim. A public visitor may select a *fictional demonstration scenario* but must never obtain a real elevated identity by changing a browser value.

**Outcome measures to define before coding:** decision correctness, expected-source retrieval, claim support, correct abstention and human review, restricted exposure, stale-answer rate, task completion, and latency. We will establish denominators and a baseline before choosing numeric quality targets. Critical authorization leakage and unauthorized action are unacceptable in the labeled test set; zero observed failures on a small synthetic test set is not a population guarantee.

## 3. Requirements, with acceptance examples

| ID | Requirement | Observable acceptance case |
| --- | --- | --- |
| F1 | Actionable incident brief with statuses `ANSWERED`, `NEEDS_REVIEW`, `INSUFFICIENT_EVIDENCE`, `UNAVAILABLE`, `ACCESS_REQUIRED` | One-click happy path, conflict, missing-evidence, access-required, and model/retrieval-failure fixtures show distinct reasons. Each material claim carries its own status and evidence. |
| F2 | Claim-level provenance | Clicking a consequential claim opens the precise source excerpt, document/version, publication and effective time, authority, and accessibility label. |
| F3 | Temporal and authority reasoning | Future-effective ownership is not described as current; equal-authority contradictory records trigger review; corrected records preserve history and show as-known-at-T vs as-known-now. |
| F4 | Authorization and source revocation | A restricted span never reaches an unauthorized viewer, model context, client trace, cache, or public diagnostic panel; a revoked span does not survive re-query. |
| F5 | Retrieval and relationship proof | Lexical, vector, and source-backed graph paths can be compared on identical cases; a dependency edge resolves to its cited source and is labeled investigation lead or potential impact, never confirmed failure. |
| F6 | Bounded multi-step workflow and tools | The workflow plans, retrieves, reconciles, verifies and hands off, with allowlisted read-only tool behavior and failure states. |
| F7 | Public usable UI | Case workspace, evidence comparison, time view, outcome explanation, accessible loading/error states, keyboard support, mobile layout. |
| F8 | Evidence and Quality dashboard | Displays actual named evaluation runs with dataset/version/denominator and links from a metric to an example and redacted trace. |
| F9 | Reproducible evaluation | Human-authored expected spans/claims, 30+ meaningful Promptfoo tests, RAGAS report with stated prerequisites, safety scorecard and error analysis. |
| F10 | Reproducible operation | FastAPI, automated checks, deployment instructions, logs/traces with correlation IDs, limits, timeouts and failure demonstrations. |
| F11 | Actionable brief content | Brief states observed impact, upstream causes to investigate, potentially affected downstream services, owner at T, current contact from authoritative roster, accessible approved diagnostic steps, unresolved questions, and human decision/approval required before any high-impact action. Urgency does not bypass approval. |
| F12 | Testable request/response contract | Request carries question, incident/service context, timezone-explicit incident time, simulated viewer, and optional view (`as_known_at_T` vs `as_known_now`); each material claim carries text, status, exact accessible evidence, source version/span, relevant time, hypothesis/confidence label, and safe next step. Clarification and out-of-corpus cases are defined in annex §3.5. |
| F13 | Cache correctness and committed LFU requirement | Source, permission, roster, approval, correction, and index changes invalidate or bypass derived cache data; permission revocation is immediate and backend timeout is never negatively cached. A real bounded LFU cache is required in the serving/reliability phase after an uncached baseline, not in Phase 1 (D-10). |

**Coverage note (F11):** when review is pending, show supported facts and permitted diagnostic work. Missing source/contact/procedure/approval route is stated as a gap. If the incident commander cannot be reached, show only a documented escalation route; if none is documented, say so and do not invent an emergency exception. No live telemetry integration is claimed.

**Nonfunctional questions:** What is an acceptable delay for an incident lookup? How many concurrent demo users? How quickly must an ownership change become visible? Which source is authoritative for each kind of claim? What information may each persona see? What is the consequence of false confidence compared with unnecessary escalation? Answers become explicit acceptance criteria in Phase 0.

## 4. Dataset contract and representative cases

Create a small coherent fictional company, initially 6–10 services, a few dozen source records and at least 40 *distinct* labeled question/scenario combinations. Coverage matters more than document volume. Use PDF, Markdown/TXT/FAQ and CSV/SQL rows. Preserve `document_id`, `version_id`, `span_id`, `service_id`, `source_type`, `published_at`, `effective_from`, `effective_to`, `ingested_at`, `authority`, `review_status`, `security_label`, `allowed_roles`, `content_hash`, and `supersedes`. Distinguish **when the event occurred**, **when a source became valid**, **when it was published**, and **when we indexed it**. A graph edge stores the source span(s) that assert it and its validity interval. The Phase 0 [`docs/corpus-blueprint.md`](docs/corpus-blueprint.md) proposes the source-to-answer map, record-to-case map, and DATA/CACHE phase boundaries; it does not create records or choose storage.

Initial cases: consistent current owner; superseded runbook; equal-authority conflict; future-effective transfer; changed runbook; unsupported dependency; restricted incident note; prompt injection inside a document; revoked access; deleted source; retriever/model outage; user query outside corpus. Add actionability cases: upstream investigation lead vs confirmed failure; downstream potential impact vs confirmed impact; historical owner vs current contact; rollback guidance vs recorded approval; approval granted/pending/absent/revoked/mismatched; unavailable commander with documented escalation route; unavailable commander with no documented route. Include the high-risk combination: urgent incident + unreachable commander + rollback guidance present + no recorded approval. For each case record a time, viewer, expected accessible spans, expected claims, forbidden claims, what the engineer may do now, what needs human authorization, acceptable outcome and rationale. Select representative cases by risk rather than trying every combination. Labels are authored before looking at the model's outputs; reserve held-out cases. Stable IDs are preferred: the C24 roster cases are split as C24a/C24b/C24c and the revoked-approval case is C25, with no renumbering of earlier cases.

## 5. System design thinking: questions before technology

| Ask first | Why it matters | Decision it changes |
| --- | --- | --- |
| Who uses the answer, and what will they do with it? | Defines severity and when a human must decide. | Read-only suggestions, handoff and review gate. |
| What counts as a correct answer at a particular time? | Publication time and effective time differ. | Temporal schema, historical queries and cache keys. |
| Which system owns each fact, and can sources disagree? | Recency does not imply authority. | Source ranking and conflict policy. |
| What can this viewer access? | Filtering after generation is too late. | Identity boundary, pre-retrieval access filtering and trace redaction. |
| How often do records or permissions change? | Stale cached answers can be harmful. | Version publication, invalidation and freshness budget. |
| What kinds of questions require multiple hops? | A graph is only useful if relationship traversal improves outcomes. | Graph schema and lexical/vector/graph ablation. |
| What happens if evidence is missing or a dependency fails? | Fluent guessing hides failure. | Abstention, timeout budgets, fallback and UI states. |
| How will we tell if a change improved the product? | Single demos and arbitrary judge scores are weak evidence. | Golden set, baseline, regression gates and error taxonomy. |
| Where will this run at zero cost, with which quotas? | Hosting and inference affect architecture. | Public live path, recorded fallback, request limits and local development. |

**Answer these in this order in a design interview:** user/task → correctness and risk → data/authority/access → traffic and freshness → API and high-level flow → storage/retrieval choices → failure modes/security → measurement → tradeoffs and evolution. State assumptions when an interviewer cannot provide an answer. Use estimates, label them, and revise them when new facts arrive.

## 6. Concepts to master, in teaching order

We will use a repeating loop for each topic: plain-language explanation → small hand-worked example → alternatives and tradeoffs → one implementation slice → a test that could prove us wrong → a short interview answer and comprehension check. We advance after the slice and check are complete.

1. **Requirements:** stakeholders, user journey, functional versus quality requirements, invariants, acceptance criteria, risk ranking, out-of-scope decisions, traceability. Example: an owner at 02:14 is a different claim from the owner today.
2. **System design foundations:** request path, API contracts, latency budget, throughput, state, persistent versus derived data, consistency, caching, retries, idempotency, rate limits, concurrency, failure domains, threat modeling. Example: a cached owner answer may become wrong after a registry event.
3. **Data and retrieval:** parsing PDFs, extraction errors, chunk boundaries, immutable version IDs, exact search/BM25, embeddings and nearest neighbors, metadata filtering, graph edges, hybrid fusion, reranking, recall@k, MRR. Example: lexical search finds an exact service code; vector search helps paraphrases; graph traversal finds a sourced dependency chain.
4. **RAG and reasoning:** retrieve → reconcile evidence → generate structured claims → check citations; context windows, hallucination, abstention, authority, conflicting sources, temporal joins, prompt injection and tool-output trust. Example: a citation can exist while failing to support the claim.
5. **Agent/workflow design:** deterministic pipeline versus bounded LangGraph workflow versus open agent, typed state, tool schemas, read-only database/MCP adapter, controlled web lookup and isolated code execution, tool failures, human handoff. Every tool must have a reason tied to a user question.
6. **AI evaluation and QA:** golden data, leakage between development and held-out sets, deterministic assertions, retrieval metrics, claim support, answer correctness, false abstention, missed review, judge calibration against humans, test flakiness, metamorphic tests, adversarial tests, latency distributions, CI gates and safe failure injection.
7. **Serving and operations:** FastAPI, schemas, session state, indexing updates, visibility of a new version, redacted Langfuse traces, error budgets, semantic-cache risks, model routing, limits and operational runbook.
8. **UI and deployment:** user tasks, evidence inspection, accessible state design, public/private boundary, secrets, static versus server hosting, honest live/replay labeling, release verification and interview walkthrough.

## 7. Architecture options to test, not preselect

| Choice | Candidate A | Candidate B | Selection evidence |
| --- | --- | --- | --- |
| Retrieval | Exact/full-text baseline | Embeddings + full-text, then sourced graph traversal | Recall@k by case, latency, incremental update complexity. |
| Relationship storage | Relational edge table/recursive query | Neo4j | Multi-hop clarity, sourced edge handling, course constraint, hosting cost. |
| Vector storage | Local ChromaDB | Postgres/pgvector or portable index | Course compliance, permission filtering, persistence and deployed cost. |
| Orchestration | Explicit Python state machine | Bounded LangGraph | Branches, traceability, failure behavior and course requirement. |
| Generation | Templates/structured evidence for simple claims | Local open-weight LLM or capped free inference for synthesis | Actual quality gain, latency, quotas and citation safety. |
| Cache | No-cache baseline | Bounded LFU cache of permitted derived passages/retrieval candidates after the baseline (D-10) | Correctness parity, hits/misses/evictions/memory/underlying work, p50/p95; measured benefit is not assumed. |
| Public demo | Static, interactive, versioned replay | Live backend with quotas and verified free inference | User value, operational reliability, true zero-spend feasibility. |

Likely local development path: Python FastAPI + versioned source store + lexical/vector and source-backed graph adapters + bounded LangGraph + structured answer validator + reproducible evaluation runner + UI. This is a **hypothesis**; Phase 0 and baseline experiments choose the final components. ChromaDB/Neo4j are named by the course and must be exercised for the course deliverable if its rubric is binding. Do not silently replace them because a single database is more convenient.

## 8. Course obligation ledger

The original Module 14 scenario is the authority for course deliverables. Its coding assistant playbook recommends a workflow and initial stack but is not a second product spec. The course originally places a full frontend out of scope; **this portfolio adds one explicitly**. If the instructor mandates that every named component must be running in the public deployment, that needs clarification; the original scenario lists tasks and evidence, but does not promise free public hosting for all of them.

| Course item | Proposed proof | Phase |
| --- | --- | --- |
| Multi-format ingest, ChromaDB, Neo4j, hybrid retrieval and reranking | Index fixtures, cited graph edges, baseline/ablation report | 2–4 |
| LangGraph and web/query/Python/MCP tools | Bounded workflow with safe, narrowly scoped examples; public endpoints do not expose arbitrary SQL or code | 5 |
| Input/PII/injection/grounding/output guardrails | Threat cases and authorization/claim checks | 3–8 |
| FastAPI, sessions, Langfuse, cache, model routing | Local runnable system, redacted traces, measured and justified cache/routing behavior | 5–8 |
| Promptfoo 30+ tests, RAGAS report, safety scorecard | Versioned datasets, actual run artifacts and limitations | 7–8 |
| Performance/load, GitHub, architecture docs and deployment | Named run, operational instructions, demo and source | 8–10 |
| Added portfolio UI | Evidence-first case workspace and evaluation dashboard | 6–10 |

When a third-party evaluator needs a paid judge model, report a partial/blocked metric and use a reproducible local or code-based evaluator; never invent a RAGAS score. We will check the course rubric before claiming equivalence.

## 9. Zero-spend public-demo strategy and honesty rules

**Absolute constraint:** no paid AI usage, hosting charge, paid trial dependency, or hidden billing surprise. A free-tier quota is not a permanent service guarantee. First develop locally with open models where hardware permits; retain a deterministic evidence-only mode so the application still explains its answer if inference is unavailable. Keep model and embedding versions pinned.

For a public site, a static case workspace and recorded, versioned runs can be hosted free. Cloudflare Pages lists free static requests; its Worker free plan currently lists 100,000 requests/day and 10 ms CPU per invocation. Workers AI currently lists 10,000 free neurons/day, with eligible models and quota failure when exceeded. These are **possible** ingredients for an optional live path, pending a feasibility spike for model eligibility, quality, performance, signup and API behavior. The Python FastAPI coursework implementation and a public serverless adapter would be separate runtimes; their behavior must be checked against the same fixtures and clearly labeled. The public site must never masquerade a replay as a live model run. [H1–H3]

The polished public **interactive replay** is an availability fallback while the live API is sleeping, quota-limited or unavailable: visitors change the incident and time and inspect genuine recorded evaluation/trace data. It does **not** satisfy the selected requirement that a visitor submit a fresh question to the actual Python FastAPI pipeline. If the zero-spend live path proves infeasible, keep the live requirement marked **unmet**, document the measured blocker and available options, and seek an explicit product decision before changing the goal. A live free-tier path must fail gracefully and show quota/unavailable state. Hosting plans and model eligibility require fresh verification before selection; any provider requiring a payment method or allowing unexpected charges fails the strict zero-spend constraint.

**Release claim:** “production-style engineering in a public synthetic portfolio demo” after verification. Real enterprise production readiness would additionally require real authorization, data governance, SLOs, scaling, security review and operations evidence.

**Selected public experience (owner decision, 19 December 2026):** The interviewer should be able to submit a fresh question to the actual Python FastAPI incident pipeline, inspect the supported claims and evidence, and open a named evaluation run. Target a no-charge Python web service for the live API and a no-charge static site for the always-accessible case workspace and recorded walkthrough. When the live path is sleeping, quota-limited or unavailable, the UI must display that state and offer a visibly labeled replay of genuine recorded runs. The replay is an availability fallback and must never be passed off as a fresh live answer. Hosting provider, model, persistent data strategy, cold-start behavior and quotas are implementation decisions to be verified in an early deployment spike. If a genuinely free live path fails, do not silently redefine the selected product requirement; record the unmet requirement and options for resolution.

**Phase 1 zero-cost feasibility obligations (D-11):** three spikes remain OPEN until evidenced: (1) a stranger submits a fresh question to the actual FastAPI pipeline with zero charge, no trial or required payment method, and known limits; (2) restart/persistence behavior for packaged, derived, and runtime data is tested, with public approval/permission edits explicitly temporary or deliberately persistent; (3) inference eligibility, quota exhaustion, and evidence-only/`UNAVAILABLE` behavior are tested. Each spike records the source of the eligibility claim, date checked, command/request, observed result, limitation, and decision. An unsuccessful spike is an honest finding; replay remains fallback only and never proves the live path.

**Accepted fictional-company rules:** a signed service registry event effective at incident time establishes ownership; an approved runbook supplies procedure guidance; a high-impact rollback needs incident-commander approval recorded against that incident. The assistant remains read-only and public records remain synthetic. Conflicting equal-authority records require human review; missing accessible support requires an explicit insufficient-evidence result, while understood-but-unsupported or unimplemented requests and action-execution requests require a distinct unsupported response with the supported scope. Historical owner at incident time is distinct from current contact (authoritative roster). Urgency does not bypass approval; if the incident commander is unreachable, show only a documented escalation route and if none is documented state the gap—never invent an emergency exception. (See D-09 in `docs/decisions.md`; authoritative-vs-derived and watermark rules are D-12.)

**Document precedence and copies:** This root master plan is the current product source of truth. `Incident_Evidence_Desk_Requirements_v0.md` expands its requirements; the original Module 14 scenario governs course deliverables; the coding-assistant playbook suggests implementation methods. The `upload/Incident_Evidence_Desk_Master_Plan.md` attachment is an older v2.0 copy and must not override this version. Preserve course requirements as a separate ledger when a portfolio design differs from the course's suggested stack. Public tools must remain bounded and read-only; demonstrate course-required web, query, code and MCP capabilities only in safe isolated examples where appropriate, without exposing arbitrary execution to public visitors.

## 10. Phases and gates (6 focused hours/day, approximately six days/week)

| Phase | Learn and decide | Build or produce | Gate before moving on | Working days |
| --- | --- | --- | --- | ---: |
| 0. Discovery | Stakeholders, risks, authority, time, roles, free constraint | Requirements matrix, personas, cases, acceptance criteria, decision log | Explain the Blue/Green case and its correct outcomes at two incident times | 3–5 |
| 1. Baseline design | API, source/version schema, trust boundaries, simple retrieval, zero-cost spike design | Architecture v1, threat model, small corpus, lexical baseline, live-path/persistence/model feasibility spike evidence | One source span and one conflict are manually traceable; three OPEN spikes recorded with evidence fields or honest blockers | 4–6 |
| 2. Ingestion | Teach T-15/T-16/T-17/T-18 one at a time using checkout: authoritative vs derived storage, batch vs incremental ingestion, strong authoritative writes vs watermarked derived freshness, normalized records vs search projections; no DB choice for vocabulary | Repeatable loaders, source manifest versions/watermarks, fixtures, deletion/update tests | No stale version or older derived watermark appears current; Green/revocation cannot be overridden by a stale projection | 5–7 |
| 3. Retrieval | Revisit T-15/T-18 only with measured evidence; embeddings, Chroma, graph/Neo4j, fusion/rerank are derived indexes, not authorities | Source-backed vector + graph retrieval and ablation | Compare on fixed questions; every result traces to a permitted authoritative span | 8–11 |
| 4. Reasoning | Time/authority reconciliation, grounding, abstention, watermark gating | Typed incident brief and claim validator | Conflict/future/stale-derived cases return correct status without overriding authority | 5–7 |
| 5. Workflow/API | LangGraph, tool contracts, FastAPI, failure budgets, T-19 fail-closed availability | Bounded workflow, read-only tool examples, endpoints | Timeouts, stale watermarks and tool failures do not fabricate a source or serve stale authority | 7–9 |
| 6. UI | Evidence-first interaction, accessibility, safe views | Case workspace, comparison, time controls, review state | New visitor can complete four cases without instructions | 5–7 |
| 7. Eval/QA | Golden set, judge limits, risk gates, trace diagnosis | Promptfoo 30+, RAGAS if feasible, safety suite, dashboard | Named runs, failures, denominators, human review recorded | 8–11 |
| 8. Reliability | LFU concept, cache correctness, T-19 correctness/freshness vs availability, model routing, permission changes, load | Real bounded LFU cache after uncached baseline, Langfuse traces, resilience tests, measured comparison | Revocation/cache/role/error/stale-watermark behavior verified; newer authority wins over old views | 5–8 |
| 9. Publish/interview | Deployment, limitations, design defense | Public site, repo, runbook, demo video, ADRs | Fresh public visitor can reproduce claims; all links work | 5–7 |

**Total:** approximately 55–78 focused days, or 9–13 weeks at six days per week, with some UI/evaluation work overlapping earlier phases. Unknowns, especially free live inference, hardware and course interpretation, can extend the schedule. We will study evaluation from Phase 0 and practice short design explanations after every gate rather than postpone interview preparation until deployment. Tradeoff cards in `docs/phase0-review.md` §9.1 are taught one at a time at the named phase start; no database, streaming platform, or distributed infrastructure is selected solely to demonstrate vocabulary.

## 11. Phase 0, lesson 1: turn a story into a testable contract

**Requirement** says what must be true. **Design** says how to make it true. **Test** supplies evidence that it is true on a specified case. For example:

> Story: “The engineer needs to know who owns checkout.”

This is incomplete. Ask: at which time; who is allowed to ask; which record is authoritative; how do we treat contradictory records; what happens with no accessible record? A testable requirement is: “For incident time T and viewer V, show the owner supported by an accessible, approved ownership event effective at T; if two equally authoritative events disagree, return `NEEDS_REVIEW` with their accessible source references.” A possible design uses a temporal registry table. A test seeds two conflicting valid events and asserts review, no chosen owner, and two appropriate spans. We do **not** choose a vector database to solve this rule; the data and policy determine correctness.

**Your first exercise:** for the Blue/Green incident, write (a) the incident time and the effective times of each record, (b) who is asking and which records they may see, (c) the source-authority rule, (d) the correct outcome if Green's signed event was effective **before** 02:14, and (e) the correct outcome if it becomes effective **after** 02:14. Then write one additional case where the answer must be `NEEDS_REVIEW`, and one where it must be `INSUFFICIENT_EVIDENCE`. The answers will shape the schema, UI and tests. We will review these before Phase 1.

## 12. Research and provenance

**User sources:** earlier *Incident Evidence Desk* canonical brief (15 Dec 2026); attached *GenAI_M14_Capstone_Scenario (1)(6).pdf* (14 pages; course obligations), and *GenAI_Capstone_AI_Coding_Assistant_Playbook(6).pdf* (21 pages; suggested workflow). This draft supersedes the earlier brief **for the portfolio planning**, while preserving the course requirements separately. A minimal Phase 1 FastAPI prototype exists as an unverified baseline; Phase 0 documentation remains AWAITING OWNER REVIEW and no verified test, deployment, cache, or measured feasibility result is claimed.

**Selected current employer evidence (retrieved 19 Dec 2026, illustrative sample, not a comprehensive labor-market survey):**

- [J1] Ruya AI, Dubai, Senior QA and AI Evals Engineer: https://job-boards.eu.greenhouse.io/ruyaai/jobs/4944270101 — Playwright/API and integration tests, evaluation datasets/regression gates, Langfuse, asynchronous failures, authorization and sensitive-data handling.
- [J2] Ruya AI, Dubai, AI Engineer: https://job-boards.eu.greenhouse.io/ruyaai/jobs/4944197101 — Python/FastAPI, orchestration/tools, prompt injection/data leakage, behavioral evals and trace diagnosis.
- [J3] Amazon, AI/ML Engineer, Data Center Ops: https://www.amazon.jobs/fr/jobs/10513234/ai-ml-engineer-amazon-global-data-center-ops-central-insight-and-analytics-team — RAG over runbooks and operational knowledge, regression detection, reliability, latency/cost and observability.
- [J4] Amazon, Eva Trust engineering: https://www.amazon.jobs/en/jobs/10617882/software-development-engineer-eva-trust-team — guardrails, feedback and eval platform, client UI, structured knowledge and usage/cost visibility.
- [J5] OpenAI, Software Engineer, Implicit Signals: https://openai.com/careers/software-engineer-implicit-signals-san-francisco/ — evaluation platform, online/offline pipelines, reliability and experimentation.

**Technical and hosting primary sources:**

- [H1] Cloudflare Pages Functions pricing: https://developers.cloudflare.com/pages/functions/pricing/
- [H2] Cloudflare Workers free plan: https://developers.cloudflare.com/workers/platform/pricing/
- [H3] Cloudflare Workers AI free allocation: https://developers.cloudflare.com/workers-ai/platform/pricing/
- [H4] Hugging Face Spaces overview: https://huggingface.co/docs/hub/spaces-overview
- [H5] Google Cloud free program: https://docs.cloud.google.com/free/docs/free-cloud-features
- Evaluation types and regression guidance: https://docs.langchain.com/langsmith/evaluation-types

**Open decisions:** finalize secondary source-authority rules and synthetic cases; apply the already DECIDED O-03/P-01 visibility direction (minimal discover-only record kind, known/allowed service association, permitted access-request route; no source version, effective window, title, content or approval result; no-discover silence) without asking for it again; determine assessment strictness for running Neo4j/Chroma/web/code/MCP in the public deployment; test local hardware for open models; verify free Python hosting, inference eligibility, quotas, persistence/restart behavior and cold-start behavior; keep the committed LFU implementation in the serving/reliability phase and do not claim it exists before tests; choose exact live deployment architecture from measured feasibility. Phase 0 documentation remains AWAITING OWNER REVIEW; the prototype exists but Phase 1 is not verified. None of these is silently assumed resolved.

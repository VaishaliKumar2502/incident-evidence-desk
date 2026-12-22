# Architecture

**Status:** Phase 1 draft (reconciled 21 Dec 2026). Components labeled PROPOSED / BASELINE-PROTOTYPE / NOT IMPLEMENTED. Minimal FastAPI `/ask` prototype exists in `src/main.py` but is not verification-complete (tests not run in this pass). No database, LLM, RAG, vector store, graph DB, cache, watermark engine, or deployment is implemented.

**Reconciled rules (must match decisions):** 2026-03-01 UTC checkout Blue/Green fixture (D-01); D-04 disclosure (no-discover silence / discover-no-read ACCESS_REQUIRED metadata-only / authorized read); signed revocation is cited proof when accessible+applicable (D-03/D-09); unsupported request vs missing evidence are distinct; watermark is provisional design only until Phase 2 E8; correction example is separate inventory Amber/Violet case; runbook lookup is small/bounded and "restart service" is state-changing (never permitted-now by runbook text).

---

## 1. System-context diagram

```mermaid
%%{init: {'theme': 'base', 'themeVariables': { 'primaryColor': '#f8f9fa', 'primaryBorderColor': '#6c757d', 'secondaryColor': '#e9ecef', 'tertiaryColor': '#dee2e6', 'fontFamily': 'sans-serif' }}}%%
graph TD
    subgraph Public Internet
        Q[Stranger submits fresh question] -->|HTTP| FastAPI[FastAPI slice]
    end
    subgraph "Incident Evidence Desk"
        direction LR
        FastAPI -->|Permission gate| Permissions[Server-side discover/read permission]
        Permissions -->|Authorized| Retrieval[Retrieval resolver]
        Permissions -->|Discover-only| AccessPayload[Access-disclosure payload]
        Permissions -->|No-discover| SilentPayload[No-signal payload]
        Retrieval -->|Versioned sources| AuthStore[Authoritative registry]
        Retrieval -->|Derived views| Derived[Derived keyword/vector/graph views]
        AuthStore -->|Signed events, intervals| Watermark[Watermark gating]
        Derived -->|Carries revision watermark| Watermark
        FastAPI -->|Typed brief| Q
    end
    style Public Internet fill:#f8f9fa,stroke:#6c757d
    style FastAPI fill:#e9ecef,stroke:#6c757d
    style Permissions fill:#dee2e6,stroke:#6c757d
    style Retrieval fill:#dee2e6,stroke:#6c757d
    style AccessPayload fill:#d4edda,stroke:#28a745
    style SilentPayload fill:#d4edda,stroke:#28a745
    style AuthStore fill:#fff3cd,stroke:#ffc107
    style Derived fill:#fff3cd,stroke:#ffc107
    style Watermark fill:#ffe7cc,stroke:#ff8c00
```

*Labels: `PROPOSED` = not yet implemented; `BASELINE-PROTOTYPE` = minimal code exists but not verified/complete; `NOT IMPLEMENTED` = no working component. Permission gate is the chokepoint for D-04. D-12 watermark gating is **provisional design only** (no watermark comparison implemented).*

---

## 2. Component/container diagram

```mermaid
graph LR
    subgraph "FastAPI slice (IMPLEMENTED - Phase 1 minimal)"
        direction LR
        API[POST /ask] --> Gate[Permission gate middleware]
        Gate --> Resolver[Ownership resolve resolver]
        Gate --> CacheStub[Cache stub: always bypass; uncached baseline]
    end

    subgraph "Authoritative registry (PROPOSED - synthetic fixture)"
        direction LR
        R[Signed ownership events]
        R -->|Half-open intervals| IntervalEngine[effective_from/effective_to engine]
        IntervalEngine -->|Resolve at T| OwnerEngine[Owner-at-T decision]
    end

    subgraph "Derived views (PROPOSED - rebuildable aids)"
        direction LR
        KW[Keyword index] -->|Watermark+hash| Watermark1
        VEC[Vector index] -->|Watermark+hash| Watermark2
        GRAPH[Graph index] -->|Watermark+hash| Watermark3
    end

    subgraph "Synthetic fixtures (IMPLEMENTED - Phase 1 fixture)"
        direction LR
        BLUE[S-REG-BLUE-001] -->|[…, 03:00)| BlueValid
        GREEN[S-REG-GREEN-002] -->|[03:00, +∞)| GreenValid
        RESTRICTED[S-NOTE-RESTRICTED-001] -->|discover=yes/read=no| AccessCond
        ROSTER[S-ROSTER-NOW-v3] -->|current contact| CurrentContact
        DEP_PYMT[S-DEP-CHECKOUT-PAYMENTS] -->|checkout→payments| DepEdges
        DEP_ORD[S-DEP-CHECKOUT-ORDERS] -->|checkout→orders| DepEdges
    end

    style "FastAPI slice" fill:#e9ecef,stroke:#6c757d,stroke-width:2px
    style "Authoritative registry" fill:#fff3cd,stroke:#ffc107
    style "Derived views" fill:#fff3cd,stroke:#ffc107
    style "Synthetic fixtures" fill:#d4edda,stroke:#28a745
```

*Labels: Authoritative registry/derived indexes are `PROPOSED/NOT IMPLEMENTED` beyond fixture dicts. The prototype has a deterministic resolver/owner logic only (`BASELINE-PROTOTYPE`), not a watermark engine or derived indexes.*

---

## 3. Request sequence diagram

```mermaid
sequenceDiagram
    participant Q as Stranger / On-call
    participant F as FastAPI /ask
    participant G as Permission gate
    participant R as Retrieval resolver
    participant A as Auth registry
    participant D as Derived views
    participant B as Brief builder
    participant RO as Response output

    Q->>F: POST /ask {question, service, incident_time, viewer, view}
    F->>G: Check discover/read permission for viewer+service+record
    alt discover=yes, read=no
        G-->>F: ACCESS_REQUIRED with approved wording only
        F->>B: Build brief with ACCESS_REQUIRED claims only
    alt no-discover permission
        G-->>F: INSUFFICIENT_EVIDENCE generic wording
        F->>B: Build brief with INSUFFICIENT_EVIDENCE claims only
    alt authorized reader
        G->>R: Resolve owner-at-T from registry at incident_time
        R->>A: Query signed events, [effective_from, effective_to) covering T
        alt interval found
            A-->>R: Exact source_id, version_id, span_id
            R->>D: Check derived views' watermarks vs authoritative revision
            D-->>R: Exclude if watermark behind; no override
            R->>B: Return source spans, versions, permits
        alt no interval found
            R-->>B: INSUFFICIENT_EVIDENCE
        end
        B->>RO: Typed brief with claim objects
        RO-->>Q: 200 JSON with statuses, evidence spans, relevant times, safe next step
    end
    
    alt component failure at any point
        G->>B: UNAVAILABLE with honest service error
        B->>RO: 503/500 JSON: {"error": "service unavailable", "detail": "..."}
        RO-->>Q: Honest error, no fabricated citation
    end
```

*Key rules enforced at the permission gate (G):*
- **D-04:** Discovery ≠ read; `ACCESS_REQUIRED` only for discover=yes/read=no with explicit policy wording
- **D-12:** Watermark gating — derived views must compare their revision watermark with current authoritative revision before supplying an answer
- **Fail-closed:** Any component failure → `UNAVAILABLE`, never `INSUFFICIENT_EVIDENCE` or `ACCESS_REQUIRED` unless the failure is specifically a permission gate outcome
- **No-discover:** Reveals no record-existence signal; generic `INSUFFICIENT_EVIDENCE` wording only

---

## 4. Source-of-truth and derived-data diagram

```mermaid
graph TB
    subgraph "Authoritative source (single writer, append-only)"
        direction LR
        S Reg[Signed registry events: S-REG-BLUE-001, S-REG-GREEN-002,<br/>S-APR-RB-INC104-GRANTED, S-APR-RB-INC104-REVOKED,<br/>S-ROSTER-NOW-v3, S-DEP-CHECKOUT-PAYMENTS, S-DEP-CHECKOUT-ORDERS]
        S Reg -->|Immutable, signed| AuthStore[(Authoritative registry store)]
        AuthStore -->|Watermark revision| WatermarkA[Derived view A: keyword index]
        AuthStore -->|Watermark revision| WatermarkB[Derived view B: vector index]
        AuthStore -->|Watermark revision| WatermarkC[Derived view C: graph index]
    end

    subgraph "Derived views (rebuildable aids, never authority)"
        direction LR
        KW[Keyword index] -->|consumes+watermark| WA[Derived A: carries source_id/version_id/content_hash/revision]
        VEC[Vector index] -->|consumes+watermark| WB[Derived B: carries source_id/version_id/content_hash/revision]
        GRAPH[Graph index] -->|consumes+watermark| WC[Derived C: carries source_id/version_id/content_hash/revision]
    end

    subgraph "Query-time checks"
        direction LR
        Q1[Query: incident_time T, viewer role] -->|compare| WC
        Q2[Watermark check: derived.revision >= AuthStore.latest?] -->|yes| Q3[Source lookup: source_id→exact span]
        Q3 -->|permitted| ANS[Authorized answer with exact permitted span]
        Q3 -->|behind/wrong hash| FAIL[Fail closed: rebuild/exclude]
        Q3 -->|no accessible record| INS[INSUFFICIENT_EVIDENCE / ACCESS_REQUIRED / UNAVAILABLE]
    end

    style AuthStore fill:#d4edda,stroke:#28a745,stroke-width:2px
    style WatermarkA fill:#fff3cd,stroke:#ffc107
    style WatermarkB fill:#fff3cd,stroke:#ffc107
    style WatermarkC fill:#fff3cd,stroke:#ffc107
    style ANS fill:#d4edda,stroke:#28a745
    style INS fill:#ffe7cc,stroke:#ff8c07
```

*Rules:*
- **Only** `AuthStore` (signed registry events, approval records, current roster, permission snapshots) decides `owner-at-T`, `approval`, `current contact`, and `access`.
- **Derived** views (keyword, vector, graph, cache) are **rebuildable aids** — they never become a second authority.
- **Each** derived view carries a **monotonic source-revision watermark** (the newest authoritative revision it has consumed). Before use, the watermark is compared with the current authoritative revision; if behind or hash-mismatched, the derived view is excluded/rebuilt and the query fails closed.
- **No answer cache** does **not** prove strong consistency across layers; QR-04 ≤60 s is a source-freshness SLO, not a consistency guarantee.
- **Fail-closed:** Stale conflict/invalid authority → `NEEDS_REVIEW`; missing derived support → `INSUFFICIENT_EVIDENCE`; component failure → `UNAVAILABLE`.

---

*Next step: Step 2 — Audit existing tradeoff register and record provisional technology choices tied to requirements.*
## Phase 1 implemented architecture (22 Dec 2026)

**Status labels used in diagrams:** `VERIFIED` (tested locally), `WRITTEN BUT UNVERIFIED` (code/diagram exists, hosted behavior untested), `PROPOSED` (design intent, not implemented). Diagrams live in `docs/diagrams/` as editable `.mmd` files with locally rendered `.svg` previews:
- [01-system-context.mmd](diagrams/01-system-context.mmd) / [01-system-context.svg](diagrams/01-system-context.svg)
- [02-request-sequence.mmd](diagrams/02-request-sequence.mmd) / [02-request-sequence.svg](diagrams/02-request-sequence.svg)
- [03-source-data-flow.mmd](diagrams/03-source-data-flow.mmd) / [03-source-data-flow.svg](diagrams/03-source-data-flow.svg)
- [04-trust-failure-boundaries.mmd](diagrams/04-trust-failure-boundaries.mmd) / [04-trust-failure-boundaries.svg](diagrams/04-trust-failure-boundaries.svg)
- [05-component-container.mmd](diagrams/05-component-container.mmd) / [05-component-container.svg](diagrams/05-component-container.svg)

Local render command: `cd docs/diagrams && for f in 0*.mmd; do npx --yes @mermaid-js/mermaid-cli -i "$f" -o "${f%.mmd}.svg"; done` — all 5 SVGs generated locally. **WRITTEN BUT UNVERIFIED:** GitHub Mermaid rendering cannot be checked until files are pushed; do not claim GitHub preview success.

**What actually exists (single Python process, in-memory fixtures):**
- `incident_desk.api:app` exposes `GET /`, `GET /dashboard`, `GET /metrics?persona=...`, `POST /ask`.
- `router.handle_request` executes stages `interpret → fetch → access → authority_time → build`; `source_lookup` is an internal/test dependency seam, not a public fault-injection parameter.
- `access.py` enforces `no_discover`/`discover_only`/`on_call`; client-selected `demo_persona` is simulation only, never authentication; user-supplied incident/service/time context is visible input, never authenticated.
- `fixtures.py` holds authoritative signed/approved versioned records only (`10` records, `11` spans); `lexical_baseline.py` is a derived candidate aid that never becomes authority, with no watermark gating yet (PROPOSED for later phases: [watermark rule](#5.11-authoritative-vs-derived-boundary-d-12)).
- `telemetry.py` keeps bounded per-persona in-memory aggregates (`MAX_EVENTS=200`, `MAX_RECENT=50`), and `incident_desk.structured` emits JSON logs with `request_id`, `outcome`, `http_status`, `persona`, stage statuses, `duration_ms` only — no raw question text or source content.
- Citation clicks in the demo page use DOM `textContent` + `addEventListener` with exact permitted `span_text`; untrusted punctuation/markup is never inserted into inline JS or parsed as HTML.

**Measured evidence:** see [estimates.md §8.8](estimates.md#88-phase-1-local-measurement-ledger-22-dec-2026) for exact commands, sample sizes, p50/p95, throughput, memory, and the trigger for reconsidering the single-process design. No database, broker, cache, vector/graph index, or model is added.

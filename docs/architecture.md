# Architecture

**Status:** Phase 1 draft. All components labeled PROPOSED or IMPLEMENTED per current status. No code, database, or service is selected beyond the minimal FastAPI slice. Architecture traces an incident question to the exact fictional evidence needed for each claim.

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

*Labels: `PROPOSED` = not yet implemented; `IMPLEMENTED` = in the minimal slice. The permission gate is the single chokepoint that enforces D-04 discovery/read separation and D-12 watermark gating before any source is consulted.*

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

*Labels: The authoritative registry and derived indexes are `PROPOSED` in the Phase 1 slice — the slice only implements the `Resolver` and `OwnerEngine` with synthetic fixtures. Derived indexes are acknowledged as rebuildable aids that will be added in later phases but carry watermarks so they can never override authoritative decisions.*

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
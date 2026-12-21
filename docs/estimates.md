# Back-of-the-envelope estimates (Step 8)

**Status:** DRAFT — estimates, not measurements. Updated 20 Dec 2026.
All numbers below are arithmetic from labeled assumptions. No latency, quota, price, or traffic figure has been measured or verified. Phase 1 replaces provisional targets with measurements.

Method follows the inspected GFG *Back of the Envelope Estimation in System Design* article (19 Jan 2026): define parameters → calculate → convert units → include overhead → check feasibility → interpret → state limitations. The Jam with AI guide (#4) frames this as approximation for feasibility, not precision.

## 8.1 Assumptions (change any one and redo the math)

| ID | Assumption | Value | Range | Basis |
| --- | --- | --- | --- | --- |
| A1 | Services in fictional company | 8 | 6–10 | Master plan §4 |
| A2 | Source records in corpus | 50 | 40–60 | Master plan §4 "few dozen"; annex §5 |
| A3 | Average raw record size | 3 KB | 2–5 KB | Provisional for PDF/text/CSV spans |
| A4 | Demo visitors per day | 35 | 10–200 | Provisional portfolio traffic |
| A5 | Questions per visitor | 2 | 1–4 | Provisional |
| A6 | Peak-to-average factor | 10× | 5–20× | Short interview/demo bursts |
| A7 | Redacted trace size per query | 10 KB | 5–20 KB | Provisional |
| A8 | Index overhead vs raw corpus | 5× | 3–10× | Lexical + vector + graph structures |
| A9 | End-to-end latency target | p95 ≤ 3 s | 1–5 s | Provisional; not a user-validated SLO |
| A10 | Model inference used on every query | No | Optional free/local only | Zero-cost constraint D-07 |

## 8.2 Traffic

Arithmetic: `queries/day = visitors/day × questions/visitor`; `average QPS = queries/day ÷ 86,400`; `peak QPS = average × A6`.

| Scenario | Calculation | Queries/day | Average QPS | Peak QPS |
| --- | --- | --- | --- | --- |
| Low | 10 × 1 | 10 | 1.16e-4 | 5.8e-4 (10×) |
| Mid | 35 × 2 | 70 | 8.10e-4 | 8.10e-3 |
| High | 200 × 4 | 800 | 9.26e-3 | 9.26e-2 |

Concurrency (Little's law, `L = λW`, `W = 3 s`): mid peak `0.0081 × 3 = 0.024` in-flight; high peak `0.0926 × 3 = 0.28` in-flight. **Decision affected:** a single Python process is plausibly sufficient; no load balancer, sharding, replicas, or queue is justified by these estimates (guide Parts II/III/IV/VIII deferred until measurement contradicts).

## 8.3 Storage

| Item | Calculation | Value | Range |
| --- | --- | --- | --- |
| Raw corpus | A2 × A3 = 50 × 3 KB | 150 KB | 80–300 KB |
| Indexes | raw × A8 = 150 KB × 5 | 750 KB | 0.24–3.0 MB |
| Labeled cases | 50 × 1 KB | 50 KB | 40–60 KB |
| Traces/day | mid queries × A7 = 70 × 10 KB | 700 KB/day | 50 KB–16 MB/day |
| Traces/30 days | 700 KB × 30 | 21 MB | 1.5–480 MB |

**Decision affected:** corpus/index storage is negligible; trace retention needs an explicit cap or sampling (high case 480 MB/month). Persistent DB choice is not driven by volume; correctness/transaction needs drive it (D-02).

## 8.4 Latency budget (provisional, unmeasured)

| Stage | Provisional range | Notes |
| --- | --- | --- |
| API + simulated role gate | 0.02–0.05 s | Server-side permission before retrieval |
| Lexical/exact retrieval | 0.05–0.20 s | Small corpus |
| Reconciliation (intervals, authority, access) | 0.02–0.10 s | Deterministic |
| Optional local inference | 0.50–2.00 s | Only if free/local verified; A10 |
| Serialization/render | 0.05–0.10 s | Claim objects + citations |
| **Sum** | **0.64–2.45 s** | Within A9 (3 s) if inference ≤ 2 s |

**Decision affected:** if measured inference p95 > 2.5 s or quota fails, use deterministic evidence-only mode and label it; do not silently replay (D-06/D-07).

## 8.5 Freshness and cost

- Freshness target: accepted **source** change visible ≤ 60 s (provisional QR-04); permission revocation is immediate and is not covered by the 60 s target. Derived cache entries must be version-, role-, time-, index-, approval-, and roster-scoped with invalidation (D-04/D-10).
- Cache decision: bounded LFU is a confirmed requirement for Phase 8 after an uncached baseline (D-10), not a claim that a cache exists. Capacity, oversized-entry rule, tie-break, aging window, and TTL remain PROPOSED design fields until a measured slice; FIFO/LRU/size-aware are teaching/ablation alternatives. See [corpus-blueprint.md](corpus-blueprint.md) §8.
- Cost/feasibility target: monetary spend = 0 (D-07). Public path, persistence behavior, provider quotas/eligibility/exhaustion are OPEN (O-01/O-05/O-06, D-11); no quota numbers are claimed here. Verify in Phase 1 spikes and record source/date/command/result/limitation/decision in a versioned cost/quota ledger.

## 8.6 Limitations

Order-of-magnitude only. A4/A5/A6 are guesses; a single viral demo could exceed A6. Index overhead varies by embedding dimension. Trace volume depends on instrumentation. These estimates justify "start simple," not a capacity guarantee. Revisit when Phase 1 measures real p50/p95 and provider behavior.

**Exercise:** Using A4=200, A5=4, A7=20 KB, compute 30-day trace storage and name the decision it changes. *Model answer:* `200×4=800 queries/day × 20 KB = 16 MB/day × 30 = 480 MB/month`; this justifies a retention cap/sampling policy and makes "store every trace forever" a bad default at the high end.

## 8.7 Deferred cache and spike estimates

No cache capacity, hit rate, or benefit is asserted from A1–A10; the estimates only justify starting without a cache and measuring later. The Phase 8 LFU slice must compare uncached and cached paths on identical cases/roles/times/corpus versions and record hits, misses, evictions, invalidations, underlying work, memory, p50/p95, stale results, and unauthorized results. Phase 1 E4/E5/E6 records must contain evidence or honest blockers before any public-path, persistence, or model-feasibility claim is made.

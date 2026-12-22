# Back-of-the-envelope estimates (Step 8)

**Status:** DRAFT (20 Dec 2026) for §8.1–§8.7 arithmetic assumptions; UPDATED 22 Dec 2026 with local Phase 1 measurements/blockers in §8.8–§8.9.
§8.1–§8.7 numbers below are arithmetic from labeled assumptions, not measurements. §8.8–§8.9 record executed local measurements and honest public-route blockers; hosted/public/quota values remain unverified unless explicitly evidenced.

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

## 8.8 Phase 1 local measurement ledger (22 Dec 2026)

**Status:** VERIFIED locally on one macOS Python 3.11 process via `TestClient` and one local Uvicorn process; **PUBLIC ROUTE, E4, E5, E6 UNVERIFIED / BLOCKED** (§8.9). `628.3 req/s` is in-process `TestClient` threads, **not hosted capacity**; `386.5 KB` is `tracemalloc` allocations during the measured loop, **not total process RAM**; lexical `recall@3=4/8` is a small candidate-aid result, **not a successful general retriever**. No general scalability or uptime claim is made.

**Exact command (measurement harness):**
`uv run --python /Users/vaishaligupta/.local/share/uv/python/cpython-3.11-macos-aarch64-none/bin/python3.11 --with pytest --with fastapi --with httpx python /var/folders/48/5r897prx1gz2sf3jrjtb71xc0000gn/T/opencode/phase1_measure.py`
plus throughput command: same `uv run ... python - << 'PY'` running `ThreadPoolExecutor(max_workers=8)` × 80 `/ask` calls and measuring wall time.

**Implemented fixture workload recalculated (replaces A2/A3 provisional draft for Phase 1):**
- `10` in-memory `EvidenceRecord` objects, `11` spans, approx `2.63 KB` raw text (`fixture_measure`).
- No database, broker, cache, vector index, graph index, or model is present, so A8 `5×` index overhead does **not** apply to this slice; derived `lexical_baseline.py` ranks the same 11 spans on demand.
- Trace retention is bounded in memory: `MAX_EVENTS=200`, `MAX_RECENT=50` per persona bucket (`telemetry.py`); no persistent 30-day trace storage is asserted.

**Actual calls by intent and brief (internal/external):**
- Single ownership `/ask`: stages `interpret → fetch → access → authority_time → build`; `1` in-memory fetch of `10` records; `0` external calls.
- Actionable brief (3 tasks in one question): `1` interpret, `1` fetch, `1` access, `3` authority_time calls, `1` build; `3` claims; `0` external calls.
- E3 controlled seam failure: `interpret → fetch(error)`; real HTTP `503`, `1` telemetry event, `1` correlated structured log line, no manual telemetry insert.

**Measured latency / throughput / memory (sample sizes explicit):**
| Measurement | Sample | p50 | p95 | max | Notes |
| --- | --- | --- | --- | --- | --- |
| Warm `/ask` single ownership | 200 sequential `TestClient` requests | 3.764 ms | 4.619 ms | 5.878 ms | `tracemalloc` current 249.5 KB, peak 386.5 KB = allocations during measured loop only, **not total process RAM** |
| Bounded burst (8 concurrent interviewers) | 80 requests, 8 `TestClient` threads | 11.686 ms | 15.099 ms | 17.636 ms | Wall `0.127 s`, observed local throughput `628.3 req/s` (in-process threads, **not hosted capacity**), all HTTP 200 |
| E7 API exact-citation cases | 8 named cases × 5 repeats | 1.267 ms | 1.585 ms | — | `8/8` expected exact citations on current small corpus |
| E7 lexical candidate baseline | 8 named cases | 0.050 ms | 0.060 ms | — | `recall@1=1/8`, `recall@3=4/8`, `recall@5=5/8`; candidate aid only, **not a successful general retriever**, never authority |

**E1/E2/E3 acceptance against live API:** E1 `6/6` interval/correction/revocation cases passed (Blue before `2026-03-01T03:00:00Z`, Green at boundary, Violet correction, signed revocation "not authorized" + contact commander); E2 on-call `ANSWERED` with 1 exact citation vs public `INSUFFICIENT_EVIDENCE` / discover-only `ACCESS_REQUIRED`, persona-scoped `/metrics` shows no cross-persona counts/outcomes/recent events; E3 HTTP `503` with `error_counts.dependency=1` and matching `request_id` across trace/log.

**Limitations:** single local process, in-memory fixtures only, no network/disk/model/serialization overhead of a hosted deployment, `TestClient` in-process concurrency rather than real Uvicorn workers, 8-case lexical denominator is intentionally small. Latency numbers are observations on this machine, not an SLO or capacity guarantee.

**Tradeoff decision and change trigger:** keep the single-process design (adds no Kafka/Redis/vector DB/model/cache merely for diagrams; consistent with A9 provisional `p95 ≤ 3 s`). Reconsider single-process design if hosted measurements of the same named workload show `p95 > 2.5 s` for evidence-only queries, sustained throughput > `600 req/s` with rising queue/latency under ≥8 concurrent real clients, memory growth unbounded across requests, or a measured requirement for persistence/multi-worker coordination. Update this ledger with observed result, exact command, limitations, and decision before changing architecture.

**Local Uvicorn observation (not public; named 5.0 s window, 22 Dec 2026):** `.venv/bin/python -m pytest -q::test_qr13_local_uvicorn_observation_window_not_public` and standalone equivalent: `10/10` `GET /health` HTTP `200` over `5.0 s`, max health `9.97 ms`, `0` errors; first real HTTP `/ask` `10.74 ms`, HTTP `200`, exact `"Blue"` citation; 5 subsequent `/ask` `[10.0, 6.37, 5.36, 5.17, 5.78] ms`; `GET /`, `/dashboard`, `/metrics?persona=on_call_engineer` all HTTP `200` with `requests_total=1`. Process peak RSS measured separately via `resource.getrusage(RUSAGE_SELF).ru_maxrss` after 200 local `/ask` requests: `54,509,568 bytes` (`51.98 MiB`), reported as actual process peak RSS on macOS, **not** `tracemalloc` and **not hosted RAM**. Neither observation measures spin-down/cold start of a hosted service or an uptime SLO.

## 8.9 Provider, public-route, and NFR ledger (22 Dec 2026)

**CI:** **NOT CONFIGURED** — `ls -la .github/workflows` = no directory; no CI pass claim. Basic static checks run locally in isolated `.venv`: `.venv/bin/ruff check src tests` = `All checks passed!` with `[tool.ruff.lint] select = ["E4", "E7", "E9", "F"]` in `pyproject.toml` (parent-directory global ruff config enabled all rules; project config overrides). Full local suite: `.venv/bin/python -m pytest -q` = `49 passed, 1 warning in 7.22s` (Starlette `httpx` deprecation warning in `.venv/lib/python3.11/site-packages/fastapi/testclient.py:1`). Repeatable setup: `uv sync --python /Users/vaishaligupta/.local/share/uv/python/cpython-3.11-macos-aarch64-none/bin/python3.11` with `[dependency-groups] dev` (`pytest`, `httpx`, `uvicorn`, `ruff`).

**Official provider terms rechecked before E4/E6 (22 Dec 2026):**
| Provider | Source URL | Terms verified | Status / limits |
| --- | --- | --- | --- |
| Render Free Web Service | `https://render.com/docs/free` | Free web services spin down after 15 min idle; ~1 min spin-up with loading page; local filesystem changes lost on redeploy/restart/spin down; ephemeral filesystem; free instances not for production; outbound bandwidth/pipeline minutes counted. | Candidate only, **not established choice**; `https://dashboard.render.com/register` HTTP `200`; `render_api_no_auth_http=401`; no account/payment method; do not add card or deploy a paid service. |
| Render Docker deploy docs | `https://render.com/hosting/docker` | Page fetched; body truncated in fetch output. | No account/CLI (`which render` not found); no deployment. |
| Cloudflare Workers | `https://www.cloudflare.com/products/workers` | Free tier no credit card; `100,000 requests/day`, `10 ms CPU/request`. | FastAPI Python path is **not directly** a Worker; not deployed; no account/CLI (`which cloudflared` not found). |
| Groq | `https://console.groq.com/docs/rate-limits`, `https://console.groq.com/docs/billing-faqs` | Pages fetched; rate/billing body truncated in fetch output. | `groq_models_no_auth_http=401`; no account/quota/error evidence; no real allowance consumed; 429 simulated in `api.py::_inference_seam` only. |

**Costs, exposure, retention:** Local monetary spend `0`; no provider account, payment method, paid plan, or real external inference calls (`0` external calls in local measurements). Public exposure **none**; no public URL claimed. Bounded per-persona in-memory telemetry `MAX_EVENTS=200`, `MAX_RECENT=50`; non-`on_call` recent events omit question kind/source/span details; raw visitor question text not written to metrics/logs; synthetic source IDs/spans only. Render's ephemeral FS is a documented deployment limitation, not a persistence solution.

**E4 public reachability / E5 restart-persistence / E6 optional inference status:**
| ID | Method and evidence | Status / blocker / exact manual steps |
| --- | --- | --- |
| E4 | Provider docs + `curl` unauthenticated checks + local Uvicorn named window (§8.8). | **BLOCKED / UNVERIFIED.** No Render/Groq credentials, no GitHub repo/remote/pushed branch (`git remote -v` empty), no provider CLI; user forbids repo/remote/commit/push and payment methods. Manual steps required from user: create/push GitHub repo/branch; sign in Render with no payment method; confirm Free Web Service eligibility in dashboard; create Free Web Service from pushed branch (not paid); after idle verify spin-down/~1 min cold start, stranger fresh `POST /ask`, evidence display, `GET /`, `GET /dashboard`, and separate injected-failure behavior; report real URL only after real request. Do not claim public demo or uptime SLO before that. |
| E5 | Local repeat-process test `tests/test_phase1_spikes_qr.py::test_e5_restart_persistence_fixtures_and_volatile_telemetry`: fixture `sha256` unchanged across two fresh Python processes; exact `"Blue"` citation in both; `/metrics` `requests_total=1` in both (in-memory telemetry starts empty on restart). | **LOCAL PASS / HOSTED DEFERRED.** Fixtures are immutable packaged code; telemetry and dashboard state are volatile per process and not cross-worker; no public host restart observed. |
| E6 | Local test `test_e6_simulated_429_quota_exhaustion_no_paid_fallback` via `api._inference_seam` raising `QuotaExhaustedError` (`status_code=429`): HTTP `503` `UNAVAILABLE`, `basis={"error":"quota_exhausted","upstream_status":429}`, `error_counts.quota_exhausted=1`, one correlated structured log, safe next step states no paid fallback/silent replay; deterministic `ANSWERED` after seam cleared. | **SIMULATED 429 PASS / ACCOUNT ELIGIBILITY BLOCKED.** No Groq account/quota/error evidence; do not consume real free allowance or add payment. |

**NFR ledger (Phase 1 owner / method / target status / measured result or NOT APPLICABLE/DEFERRED / evidence):**
| NFR | Owner | Method | Target status | Result | Evidence |
| --- | --- | --- | --- | --- | --- |
| Latency warm p95 | Phase 1 | Local sequential + Uvicorn named window | `provisional` `≤3 s` | `4.619 ms` local `TestClient`; local Uvicorn warm `[10.0, 6.37, 5.36, 5.17, 5.78] ms`; hosted **DEFERRED** | §8.8, `phase1_measure.py`, `test_qr13_local_uvicorn_observation_window_not_public` |
| Source freshness | Later phases | No mutable source change in immutable packaged fixtures | `provisional` `≤60 s` | **NOT APPLICABLE / DEFERRED** — no source-change freshness result claimed | `fixtures.py`, §8.8 |
| Burst scalability / capacity | Phase 1 decision, later hosted verification | 8 `TestClient` threads ×80 `/ask` | `provisional` | `628.3 req/s` local in-process only; single-process decision retained; hosted capacity **DEFERRED** | §8.8, `docs/decisions.md` D-16 |
| Availability / public reachability | Phase 1 E4 / later operations | Local Uvicorn 5.0 s window only | **not agreed** | Local `10/10` HTTP `200`, `0` errors; public window, spin-down/cold start, errors separate from QR-06 injected-failure mapping **DEFERRED / BLOCKED** | §8.8, §8.9 E4 |
| Security boundary / input / injection | Phase 1 | Pydantic `max_length=500`, `extra="forbid"`, timezone validation, role gate, DOM text rendering, structured-log redaction tests | `agreed` | **PASS** local: `422` on >500 chars/unknown field/bad timezone; no `/fixtures`; prompt-injection text does not change approval/access; secret probe absent from logs/metrics; untrusted citation markup rendered exact text | `tests/test_phase1_api_contract.py`, `tests/test_phase1_telemetry_dashboard.py`, `test_qr15_security_boundary_input_and_injection_checks` |
| Maintainability / extension | Phase 1 + later phases | `test_typed_adapter_extension_without_changing_resolver` + `test_qr12_maintainability_extension_question_route_and_source_adapter` | `agreed` for small slice | **PASS** local: typed source adapter and `QUESTION_ROUTE_EXTENSIONS`/`RESOLVER_EXTENSIONS` without changing resolver; full corpus/general ingestion **DEFERRED** | `tests/test_phase1_core.py`, `tests/test_phase1_spikes_qr.py`, `router.py` |
| Repeatable setup / static checks | Phase 1 | `uv sync` dev group, `.venv/bin/python -m pytest -q`, `.venv/bin/ruff check src tests` | `agreed` | **PASS** local: `49 passed, 1 warning`; `ruff All checks passed!`; CI **NOT CONFIGURED** | `pyproject.toml`, `uv.lock`, §8.9 |
| Memory | Phase 1 | `tracemalloc` loop + `resource.getrusage` child peak RSS | `provisional` | `386.5 KB` `tracemalloc` allocations during loop (**not process RAM**); `54,509,568 bytes` / `51.98 MiB` actual child process peak RSS after 200 local `/ask`; hosted RAM **DEFERRED** | §8.8, `test_qr14_actual_process_peak_rss_local` |
| Optional inference / quota exhaustion | Phase 1 E6 | Local seam simulation only | `agreed` deterministic fallback | **PASS** simulated 429; real free-tier eligibility **BLOCKED** | §8.9 E6, `api.py::_inference_seam` |

**Unresolved risks:** public route and Render/Groq no-charge eligibility unverified; hosted cold start/spin-down and real availability unknown; source-change freshness unmeasured; no persistent telemetry across restarts/workers; no GitHub push so Mermaid diagrams render locally as SVG but GitHub rendering unverified; no CI configured; E7 lexical `4/8` top-3 is not a general retrieval result. **Exact next slice (after user review, not started):** `E4/E5/E6 public-route, persistence, and optional-inference eligibility verification on the small immutable Phase 1 fixture slice`; full corpus, general ingestion, vector/graph retrieval, polished incident dashboard, and bounded LFU remain later phases. **Phase 1 is not marked complete** while the agreed public target and mandatory E4/E5/E6 acceptance remain unverified.

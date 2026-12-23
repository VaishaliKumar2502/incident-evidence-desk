# Phase 2 ingestion/reconciliation review (local plan record)

**Status:** planning record (no full corpus/DB implementation in this slice).  
**Date:** 2026-12-23 (local).  
**Scope:** repository reconciliation + Phase 1 foundation fixes only.

## Decisions captured

- **Corpus layout (explicit):** committed original synthetic source files live under `data/corpus/base/`; isolated contradictory/malformed/restricted/late/corrected/withdrawn/malicious scenarios live under `data/corpus/variants/`; reproducible source manifest lives at `data/corpus/manifest.json` (stable IDs, versions, relative paths, SHA-256 hashes, parser/source kind). Labeled evaluation cases live under `eval/` (expected/forbidden claims and citation IDs).
- **`src/incident_desk/fixtures.py` is transitional only.** It is a Phase 1 test/demo adapter, not the original corpus, and must not depend on a parser that has not been built. Phase 2 runtime authority will come from ingested/published corpus revisions.
- **Multi-document requirement:** original facts are scattered across registry export, monitoring alerts, runbook/procedure material, approval/revocation records, roster, dependency records, and notes. `/ask` must combine all relevant permitted documents for a multi-part question, cite each material factual claim with exact source/version/span, and visibly mark unresolved parts.
- **Host/DB (chosen, unverified):** Vercel is the chosen public FastAPI demo host; PostgreSQL is the chosen database family. Live deployment, free-account eligibility, quotas, persistence, and cold-start behavior remain unverified until real hosted evidence exists.
- **Controlled ingestion:** validation, idempotency, quarantine, correction, withdrawal, rollback, and atomic publish are required. A bad import never becomes an accepted public conflict.
- **Citations:** exact claim-to-span citations are required. A citation proves where a claim came from, not that the source is factually true.

## Time rules (normative)

- **Effective time** determines when a fact applies in the world.
- **Recorded time** says when the source system recorded/signed the fact.
- **Ingested time** says when the importer received/parsed the file.
- **Published revision** determines what `/ask` could know (only published revisions are visible).
- **As-known-at answers** use the knowledge cutoff/published revision visible at that cutoff; they must not leak later-published facts.

**Canonical Team Green case:** Team Blue is owner at 02:14 UTC (`REG-CHECKOUT@v1#owner_row`, effective until 03:00Z). Team Green is recorded at 02:55Z and effective at 03:00Z (`REG-CHECKOUT@v2#owner_row`), so Team Green is owner at 03:02 and 03:10. The canonical Team Green revision must be published before the 03:02 as-known-at check.

**Delayed-ingestion variant (isolated):** the same Team Green record arrives/ingested at 03:05Z in `data/corpus/variants/late/`; it cannot appear in an as-known-at 03:02 answer. Effective/recorded facts remain unchanged; only arrival/ingest/publish visibility changes.

## Freshness / E8 measurement

Do not use filesystem `mtime` as a source-freshness clock. Measure E8 visibility lag by querying after publication and recording the first observed answer that uses the new revision (`published_at` / revision id vs answer-observed revision). Do not subtract publication time from an arbitrary later request. Report ingest lag, publish lag, and serving-visibility lag separately.

## Source format inventory (planned)

At least: one actual CSV ownership export, one actual text-extractable PDF runbook, Markdown/TXT notes or procedure material, and structured alert/approval/revocation/roster/dependency exports. Human-readable owner names use full Team names (`Team Blue`, `Team Green`, `Team Amber`, `Team Violet`). Preserve existing citation identities (`REG-CHECKOUT@v1#owner_row`, `REG-CHECKOUT@v2#owner_row`) and temporal facts.

## Phase 1 foundation fixes in this slice

- Unknown/typo demo persona fails closed to no-discover (never on-call).
- `signature_valid` must be explicitly true for authoritative signed/approved fixtures; missing/false is invalid (synthetic flag, not cryptographic verification).
- Citation span rendering uses the same resolved record set as the answer (no global fixture lookup).
- Mixed answered/missing/unsupported/clarification parts are not marked complete; incident brief includes required slots and reports missing contact/dependency/approval gaps as incomplete.

## Still planned (not implemented)

Full `data/corpus/base` + `variants` files, `data/corpus/manifest.json`, `eval/` labels, ingestion CLI, PostgreSQL schema/migrations, atomic publish/query-by-revision runtime, derived watermark E8 enforcement, real Vercel deployment, and provider/hosted eligibility evidence.

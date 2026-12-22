"""Named small lexical baseline (Phase 1 E7).

Deterministic token-overlap ranking over exact fixture spans. This is a
rebuildable candidate aid, never an authority: returned spans must still pass
access filtering and authority checks before any claim is built.
"""
from __future__ import annotations

import re
from typing import Any

from .fixtures import ALL_RECORDS

TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> set[str]:
    return set(TOKEN_RE.findall(text.lower()))


def lexical_rank_spans(query: str, records: list | None = None) -> list[dict[str, Any]]:
    records = list(ALL_RECORDS if records is None else records)
    q = _tokens(query)
    scored = []
    for rec in records:
        for span_id, span in rec.spans.items():
            toks = _tokens(span.text)
            overlap = q & toks
            if overlap:
                scored.append({
                    "source_id": rec.source_id,
                    "version_id": rec.version_id,
                    "span_id": span_id,
                    "score": len(overlap) / max(1, len(q)),
                    "overlap": sorted(overlap),
                })
    scored.sort(key=lambda x: (-x["score"], x["source_id"], x["version_id"], x["span_id"]))
    return scored

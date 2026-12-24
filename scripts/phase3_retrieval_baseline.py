#!/usr/bin/env python3
"""Small, reproducible Phase 3 candidate-retrieval baseline over base originals.

This is intentionally a weak word-overlap baseline, not an answer engine.
Temporal authority and permission decisions remain in the Phase 2 resolver.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

from incident_desk.domain import parse_utc
from incident_desk.ingest.parse_original import parse_source_file

ROOT = Path(__file__).resolve().parents[1]
CASE_IDS = {
    "C11", "C12", "C13", "C14", "C15", "C16", "C17", "C18",
    "C25", "C26", "C27", "C28", "C39",
}
TOP_K = 5


def tokens(value: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", value.lower()))


def base_spans() -> list[tuple[str, str, str, str]]:
    entries = json.loads((ROOT / "data/corpus/manifest.json").read_text())["entries"]
    out = []
    for entry in entries:
        if entry["bundle"] != "base":
            continue
        parsed = parse_source_file(ROOT / entry["path"], entry)
        for span in parsed.spans:
            identity = span.span_id
            if not ("@" in identity and "#" in identity):
                identity = f"{entry['source_id']}@{entry['version_id']}#{identity}"
            out.append((identity, span.text, entry["published_at_utc"], entry["access_rule"]))
    return out


def main() -> None:
    cases = json.loads((ROOT / "eval/cases/phase2_cases_v1.json").read_text())["cases"]
    spans = base_spans()
    results = []
    counts = defaultdict(lambda: {"found": 0, "required": 0, "cases": 0})
    for case in cases:
        if case["case_id"] not in CASE_IDS:
            continue
        q = tokens(case["question"])
        cutoff = parse_utc(case["as_known_at_utc"])
        ranked = []
        for citation, text, published_at, access_rule in spans:
            if access_rule != "internal_on_call" or parse_utc(published_at) > cutoff:
                continue
            overlap = len(q & tokens(text))
            if overlap:
                ranked.append((overlap, citation))
        ranked.sort(key=lambda item: (-item[0], item[1]))
        top = [citation for _, citation in ranked[:TOP_K]]
        expected = set(case["required_citations"])
        found = len(expected.intersection(top))
        split = case["split"]
        counts[split]["found"] += found
        counts[split]["required"] += len(expected)
        counts[split]["cases"] += 1
        results.append({
            "case_id": case["case_id"], "split": split,
            "found": found, "required": len(expected),
            "missed": sorted(expected.difference(top)), "top5": top,
        })
    summary = {split: {**c, "recall_at_5": c["found"] / c["required"]} for split, c in sorted(counts.items())}
    print(json.dumps({"method": "word_overlap", "k": TOP_K, "scope": "13 selected base-corpus cases; candidate recall only", "summary": summary, "cases": results}, indent=2))


if __name__ == "__main__":
    main()

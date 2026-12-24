#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from incident_desk.db.postgres import apply_migrations, database_url, migration_status, transaction
from incident_desk.db import repository as repo
from incident_desk.db.admin import correct_source_version, withdraw_source_version
from incident_desk.ingest.importer import import_source, load_manifest, manifest_entry_for_path, validate_only, ImportErrorWithReport

ROOT = Path(__file__).resolve().parents[1]


def cmd_validate(args):
    out = validate_only(ROOT, args.source_path)
    print(json.dumps(out, indent=2, sort_keys=True))
    return 0 if out["ok"] else 2


def cmd_import(args):
    with transaction() as conn:
        try:
            out = import_source(conn, ROOT, args.source_path, publish=args.publish, scenario_id=args.scenario)
        except ImportErrorWithReport as e:
            print(json.dumps({"status": "quarantined", "error": e.code, "report": e.report}, indent=2, sort_keys=True))
            return 2
    print(json.dumps(out, indent=2, sort_keys=True))
    return 0


def cmd_publish(args):
    with transaction() as conn:
        manifest = load_manifest(ROOT)
        if args.source_path:
            entry_paths = [args.source_path]
        elif args.bundle == "base":
            entry_paths = [e["path"] for e in manifest["entries"] if e.get("bundle") == "base" and e.get("authority_class") not in {"test_metadata"}]
        else:
            raise SystemExit("provide --source-path or --bundle base")
        # Import and publish all requested sources in one transaction. An invalid
        # file aborts the entire candidate, while its quarantine report is saved
        # in a separate restricted transaction by import_source.
        rev = repo.create_revision(conn, scenario_id=args.scenario, note=args.note or "manual publish", status="draft")
        imported = []
        cur = repo.current_published_revision(conn)
        if cur and args.source_path:
            for member in repo.revision_members(conn, int(cur["revision_id"])):
                if member["status"] == "accepted":
                    repo.add_revision_member(
                        conn, rev, int(member["id"]),
                        scenario_published_at_utc=member["scenario_published_at_utc"],
                    )
        for source_path in entry_paths:
            r = import_source(conn, ROOT, source_path, publish=False, scenario_id=args.scenario)
            imported.append({"source_path": source_path, **r})
            sv = repo.get_source_version(conn, r["source_id"], r["version_id"])
            if sv and sv["status"] == "accepted":
                if args.source_path:
                    # A single-source republish replaces the prior version of that physical source ID.
                    existing_members = repo.revision_members(conn, rev)
                    for m in existing_members:
                        if m["source_id"] == sv["source_id"]:
                            conn.execute("DELETE FROM corpus_revision_members WHERE revision_id=%s AND source_version_id=%s", (rev, int(m["id"])))
                entry = manifest_entry_for_path(manifest, source_path)
                repo.add_revision_member(
                    conn, rev, int(sv["id"]),
                    scenario_published_at_utc=entry.get("published_at_utc"),
                )
        repo.publish_revision(conn, rev)
        out = {"status": "published", "revision_id": rev, "items": imported}
    print(json.dumps(out, indent=2, sort_keys=True))
    return 0


def cmd_status(args):
    with transaction() as conn:
        cur = repo.current_published_revision(conn)
        counts = {t: repo.count_rows(conn, t) for t in ["source_versions", "source_spans", "ownership_records", "alert_records", "approval_grants", "approval_revocations", "roster_records", "dependency_edges", "import_attempts", "corpus_revisions"]}
        members = repo.revision_members(conn, int(cur["revision_id"])) if cur else []
    out = {
        "database_url_configured": bool(database_url()),
        "migrations": migration_status(),
        "published_revision": cur,
        "published_member_count": len(members),
        "counts": counts,
    }
    print(json.dumps(out, indent=2, sort_keys=True, default=str))
    return 0


def cmd_withdraw(args):
    with transaction() as conn:
        out = withdraw_source_version(conn, source_id=args.source_id, version_id=args.version_id, reason=args.reason)
    print(json.dumps(out, indent=2, sort_keys=True))
    return 0


def cmd_correct(args):
    with transaction() as conn:
        out = correct_source_version(conn, source_id=args.source_id, old_version_id=args.old_version_id, new_version_id=args.new_version_id, note=args.note)
    print(json.dumps(out, indent=2, sort_keys=True))
    return 0


def main():
    p = argparse.ArgumentParser(description="Controlled Phase 2 corpus ingest/admin CLI (no public endpoints).")
    sub = p.add_subparsers(dest="cmd", required=True)

    m = sub.add_parser("migrate", help="Apply DB migrations")
    m.set_defaults(func=lambda args: (print(json.dumps({"applied": apply_migrations()}, indent=2)) or 0))

    v = sub.add_parser("validate", help="Validate/dry-run parse a source file against manifest")
    v.add_argument("source_path")
    v.set_defaults(func=cmd_validate)

    i = sub.add_parser("import", help="Validate and import a source file")
    i.add_argument("source_path")
    i.add_argument("--publish", action="store_true")
    i.add_argument("--scenario")
    i.set_defaults(func=cmd_import)

    pub = sub.add_parser("publish", help="Publish accepted sources as a revision")
    pub.add_argument("--source-path")
    pub.add_argument("--bundle", choices=["base"])
    pub.add_argument("--scenario")
    pub.add_argument("--note")
    pub.set_defaults(func=cmd_publish)

    s = sub.add_parser("status", help="Show DB/migration/published revision status")
    s.set_defaults(func=cmd_status)

    w = sub.add_parser("withdraw", help="Withdraw a source version and republish pointer without it")
    w.add_argument("--source-id", required=True)
    w.add_argument("--version-id", required=True)
    w.add_argument("--reason", required=True)
    w.set_defaults(func=cmd_withdraw)

    c = sub.add_parser("correct", help="Mark old version corrected and publish replacement version")
    c.add_argument("--source-id", required=True)
    c.add_argument("--old-version-id", required=True)
    c.add_argument("--new-version-id", required=True)
    c.add_argument("--note", required=True)
    c.set_defaults(func=cmd_correct)

    args = p.parse_args()
    try:
        raise SystemExit(args.func(args))
    except ImportErrorWithReport as exc:
        print(json.dumps({"status": "quarantined", "error": exc.code, "report": exc.report}, indent=2, sort_keys=True))
        raise SystemExit(2) from exc


if __name__ == "__main__":
    main()

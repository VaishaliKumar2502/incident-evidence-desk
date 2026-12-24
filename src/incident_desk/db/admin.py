from __future__ import annotations

from typing import Any

from psycopg import Connection

from . import repository as repo


def withdraw_source_version(conn: Connection, *, source_id: str, version_id: str, reason: str) -> dict[str, Any]:
    sv = repo.get_source_version(conn, source_id, version_id)
    if not sv:
        raise KeyError(f"unknown source version {source_id}@{version_id}")
    repo.mark_source_status(conn, int(sv["id"]), "withdrawn")
    # remove from current published revision by creating a new published revision without it
    cur = repo.current_published_revision(conn)
    new_rev = None
    if cur:
        new_rev = repo.create_revision(conn, scenario_id=cur.get("scenario_id"), note=f"withdraw {source_id}@{version_id}: {reason}", status="draft")
        for m in repo.revision_members(conn, int(cur["revision_id"])):
            if int(m["id"]) == int(sv["id"]):
                continue
            if m["status"] == "accepted":
                repo.add_revision_member(conn, new_rev, int(m["id"]), scenario_published_at_utc=m["scenario_published_at_utc"])
        repo.publish_revision(conn, new_rev)
    return {"status": "withdrawn", "source_version_id": int(sv["id"]), "published_revision_id": new_rev}


def correct_source_version(conn: Connection, *, source_id: str, old_version_id: str, new_version_id: str, note: str) -> dict[str, Any]:
    old = repo.get_source_version(conn, source_id, old_version_id)
    new = repo.get_source_version(conn, source_id, new_version_id)
    if not old or not new:
        raise KeyError("old/new source version must exist (import new version first)")
    repo.mark_source_status(conn, int(old["id"]), "corrected")
    # publish replacement: keep other members, swap old->new
    cur = repo.current_published_revision(conn)
    rev_id = repo.create_revision(conn, scenario_id=(cur.get("scenario_id") if cur else None), note=f"correction {source_id}@{old_version_id}->{new_version_id}: {note}", status="draft")
    if cur:
        for m in repo.revision_members(conn, int(cur["revision_id"])):
            if int(m["id"]) == int(old["id"]):
                continue
            if m["status"] == "accepted":
                repo.add_revision_member(conn, rev_id, int(m["id"]), scenario_published_at_utc=m["scenario_published_at_utc"])
    repo.add_revision_member(conn, rev_id, int(new["id"]), scenario_published_at_utc=new["manifest_scenario_published_at_utc"])
    repo.publish_revision(conn, rev_id)
    return {"status": "corrected", "old_source_version_id": int(old["id"]), "new_source_version_id": int(new["id"]), "published_revision_id": rev_id}

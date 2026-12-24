from __future__ import annotations

import json
from typing import Any

from psycopg import Connection


def _json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def get_source_version(conn: Connection, source_id: str, version_id: str) -> dict | None:
    return conn.execute(
        "SELECT * FROM source_versions WHERE source_id=%s AND version_id=%s",
        (source_id, version_id),
    ).fetchone()


def get_source_version_by_id(conn: Connection, source_version_id: int) -> dict | None:
    return conn.execute("SELECT * FROM source_versions WHERE id=%s", (source_version_id,)).fetchone()


def insert_source_version(conn: Connection, record: dict[str, Any]) -> int:
    row = conn.execute(
        """
        INSERT INTO source_versions (
            source_id, version_id, source_kind, format, source_owner, authority_class, access_rule,
            original_path, content_sha256, byte_size, parser_version, status,
            recorded_at_utc, effective_from_utc, effective_to_utc, observed_at_utc,
            manifest_scenario_published_at_utc, manifest_json
        ) VALUES (
            %(source_id)s, %(version_id)s, %(source_kind)s, %(format)s, %(source_owner)s, %(authority_class)s, %(access_rule)s,
            %(original_path)s, %(content_sha256)s, %(byte_size)s, %(parser_version)s, %(status)s,
            %(recorded_at_utc)s, %(effective_from_utc)s, %(effective_to_utc)s, %(observed_at_utc)s,
            %(manifest_scenario_published_at_utc)s, %(manifest_json)s::jsonb
        ) RETURNING id
        """,
        {**record, "manifest_json": _json(record["manifest_json"])},
    ).fetchone()
    assert row is not None
    return int(row["id"])


def insert_span(conn: Connection, source_version_id: int, span: dict[str, Any]) -> None:
    conn.execute(
        """
        INSERT INTO source_spans(source_version_id, span_id, locator_type, locator, text,
                                 citation_source_id, citation_version_id, citation_span_id)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
        """,
        (source_version_id, span["span_id"], span["locator_type"], span["locator"], span["text"],
         span["citation_source_id"], span["citation_version_id"], span["citation_span_id"]),
    )


def insert_import_attempt(conn: Connection, attempt: dict[str, Any]) -> int:
    row = conn.execute(
        """
        INSERT INTO import_attempts(command, source_path, source_id, version_id, content_sha256, parser_version, status)
        VALUES (%(command)s,%(source_path)s,%(source_id)s,%(version_id)s,%(content_sha256)s,%(parser_version)s,%(status)s)
        RETURNING id
        """,
        attempt,
    ).fetchone()
    assert row is not None
    return int(row["id"])


def finish_import_attempt(conn: Connection, attempt_id: int, *, status: str, error_code: str | None = None, error_detail: str | None = None, quarantine_report: dict | None = None) -> None:
    conn.execute(
        """
        UPDATE import_attempts
        SET finished_at_utc=NOW(), status=%s, error_code=%s, error_detail=%s, quarantine_report=%s::jsonb
        WHERE id=%s
        """,
        (status, error_code, error_detail, _json(quarantine_report) if quarantine_report is not None else None, attempt_id),
    )


def insert_typed_record(conn: Connection, table: str, row: dict[str, Any]) -> None:
    cols = list(row.keys())
    sql = f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(['%(' + c + ')s' for c in cols])})"
    conn.execute(sql, row)


def create_revision(conn: Connection, *, scenario_id: str | None = None, note: str | None = None, status: str = "draft") -> int:
    row = conn.execute(
        "INSERT INTO corpus_revisions(status, scenario_id, note) VALUES (%s,%s,%s) RETURNING revision_id",
        (status, scenario_id, note),
    ).fetchone()
    assert row is not None
    return int(row["revision_id"])


def add_revision_member(conn: Connection, revision_id: int, source_version_id: int, *, scenario_published_at_utc: str | None = None) -> None:
    conn.execute(
        """
        INSERT INTO corpus_revision_members(revision_id, source_version_id, scenario_published_at_utc)
        VALUES (%s,%s,%s)
        ON CONFLICT (revision_id, source_version_id) DO UPDATE
        SET scenario_published_at_utc=COALESCE(EXCLUDED.scenario_published_at_utc, corpus_revision_members.scenario_published_at_utc)
        """,
        (revision_id, source_version_id, scenario_published_at_utc),
    )


def publish_revision(conn: Connection, revision_id: int) -> None:
    # Two ingestion workers must not race to replace the single visible pointer.
    conn.execute("SELECT pg_advisory_xact_lock(913072116)")
    candidate = conn.execute("SELECT status FROM corpus_revisions WHERE revision_id=%s FOR UPDATE", (revision_id,)).fetchone()
    if candidate is None or candidate["status"] != "draft":
        raise ValueError("only a draft revision may be published")
    # An empty revision is valid when the last eligible source is withdrawn.
    # The controlled CLI still requires a nonempty input selection.
    if conn.execute(
        """SELECT 1 FROM corpus_revision_members m JOIN source_versions sv ON sv.id=m.source_version_id
           WHERE m.revision_id=%s AND sv.status <> 'accepted' LIMIT 1""", (revision_id,),
    ).fetchone():
        raise ValueError("cannot publish a withdrawn, corrected, or quarantined source")
    conn.execute("UPDATE corpus_revisions SET status='superseded' WHERE status='published' AND revision_id <> %s", (revision_id,))
    conn.execute("UPDATE corpus_revisions SET status='published' WHERE revision_id=%s", (revision_id,))
    conn.execute(
        """
        INSERT INTO published_revision_pointer(id, revision_id, updated_at_utc)
        VALUES (1, %s, NOW())
        ON CONFLICT (id) DO UPDATE SET revision_id=EXCLUDED.revision_id, updated_at_utc=NOW()
        """,
        (revision_id,),
    )


def current_published_revision(conn: Connection) -> dict | None:
    return conn.execute(
        """
        SELECT r.*, p.updated_at_utc AS published_at_utc
        FROM published_revision_pointer p
        JOIN corpus_revisions r ON r.revision_id=p.revision_id
        WHERE p.id=1
        """
    ).fetchone()


def revision_members(conn: Connection, revision_id: int) -> list[dict[str, Any]]:
    return list(
        conn.execute(
            """
            SELECT sv.*, m.scenario_published_at_utc
            FROM corpus_revision_members m
            JOIN source_versions sv ON sv.id=m.source_version_id
            WHERE m.revision_id=%s
            ORDER BY sv.source_id, sv.version_id
            """,
            (revision_id,),
        ).fetchall()
    )


def count_rows(conn: Connection, table: str) -> int:
    row = conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()
    assert row is not None
    return int(row["n"])


def source_versions_for_revision(conn: Connection, revision_id: int) -> list[dict[str, Any]]:
    return revision_members(conn, revision_id)


def mark_source_status(conn: Connection, source_version_id: int, status: str) -> None:
    conn.execute("UPDATE source_versions SET status=%s WHERE id=%s", (status, source_version_id))


def update_source_access_rule(conn: Connection, source_version_id: int, access_rule: str) -> None:
    if not get_source_version_by_id(conn, source_version_id):
        raise KeyError(f"unknown source version id {source_version_id}")
    conn.execute(
        "INSERT INTO source_access_events(source_version_id, access_rule) VALUES (%s,%s)",
        (source_version_id, access_rule),
    )


def effective_source_access_rule(conn: Connection, source_version_id: int) -> str:
    row = conn.execute(
        """SELECT COALESCE(
             (SELECT access_rule FROM source_access_events WHERE source_version_id=%s ORDER BY id DESC LIMIT 1),
             (SELECT access_rule FROM source_versions WHERE id=%s)
           ) AS access_rule""",
        (source_version_id, source_version_id),
    ).fetchone()
    if row is None or row["access_rule"] is None:
        raise KeyError(f"unknown source version id {source_version_id}")
    return str(row["access_rule"])


def visible_source_versions_as_known(
    conn: Connection,
    *,
    revision_id: int,
    as_known_at_utc: str,
) -> list[dict[str, Any]]:
    """Model-time visibility: uses revision member scenario_published_at_utc.

    Real DB ingested_at/published_at are audit clocks and must NOT be used as the
    fictional March incident timeline.
    """
    return list(
        conn.execute(
            """
            SELECT sv.*, m.scenario_published_at_utc,
                   COALESCE((SELECT e.access_rule FROM source_access_events e
                             WHERE e.source_version_id=sv.id ORDER BY e.id DESC LIMIT 1), sv.access_rule)
                   AS effective_access_rule
            FROM corpus_revision_members m
            JOIN source_versions sv ON sv.id=m.source_version_id
            WHERE m.revision_id=%s
              AND m.scenario_published_at_utc IS NOT NULL
              AND m.scenario_published_at_utc <= %s::timestamptz
            ORDER BY sv.source_id, sv.version_id
            """,
            (revision_id, as_known_at_utc),
        ).fetchall()
    )


def visible_ownership_as_known(conn: Connection, *, revision_id: int, as_known_at_utc: str, service_id: str, event_time_utc: str) -> list[dict[str, Any]]:
    return list(
        conn.execute(
            """
            SELECT sv.source_id, sv.version_id, m.scenario_published_at_utc, sv.ingested_at_utc,
                   COALESCE((SELECT e.access_rule FROM source_access_events e
                             WHERE e.source_version_id=sv.id ORDER BY e.id DESC LIMIT 1), sv.access_rule)
                   AS effective_access_rule,
                   o.owner_team, o.effective_from_utc, o.effective_to_utc, o.recorded_at_utc,
                   sp.text AS span_text, sp.locator, sp.span_id
            FROM corpus_revision_members m
            JOIN source_versions sv ON sv.id=m.source_version_id
            JOIN ownership_records o ON o.source_version_id=sv.id
            JOIN source_spans sp ON sp.source_version_id=sv.id AND sp.span_id=o.span_id
            WHERE m.revision_id=%s
              AND m.scenario_published_at_utc IS NOT NULL
              AND m.scenario_published_at_utc <= %s::timestamptz
              AND o.service_id=%s
              AND o.effective_from_utc <= %s::timestamptz
              AND (o.effective_to_utc IS NULL OR %s::timestamptz < o.effective_to_utc)
            ORDER BY o.recorded_at_utc, sv.version_id
            """,
            (revision_id, as_known_at_utc, service_id, event_time_utc, event_time_utc),
        ).fetchall()
    )

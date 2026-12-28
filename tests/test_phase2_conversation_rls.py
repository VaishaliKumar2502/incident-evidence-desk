from __future__ import annotations

import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo

from incident_desk.api import app
from incident_desk.db import conversations as conv_store
from incident_desk.db.postgres import apply_migrations, connect
from test_phase2_postgres_ingestion import ROOT

pytest_plugins = ["test_phase2_postgres_ingestion"]

EVIDENCE_TABLES = (
    "source_versions", "source_spans", "ownership_records", "alert_records",
    "approval_grants", "approval_revocations", "roster_records",
    "dependency_edges", "source_access_events", "corpus_revisions",
    "corpus_revision_members", "published_revision_pointer",
)


def _turn(**overrides):
    base = dict(
        persona="on_call_engineer",
        user_content="Who owned checkout at 2:14 a.m. UTC on 1 March 2026?",
        assistant_content="Team Blue owned checkout.",
        citations=[],
        outcome="ANSWERED",
        complete=True,
        basis={"revision_id": 2},
        context={"service_id": "checkout"},
        pending_question=None,
        pending_missing=None,
    )
    base.update(overrides)
    return base


@pytest.fixture(scope="module")
def rls_env(pg_url):
    with connect(pg_url) as conn:
        base_params = conn.info.get_parameters()
    base_dsn = make_conninfo(**{k: v for k, v in base_params.items() if k != "options"})
    schema = "ied_rls_" + uuid.uuid4().hex[:12]
    role = "ied_reader_" + uuid.uuid4().hex[:12]
    admin_dsn = make_conninfo(base_dsn, options=f"-c search_path={schema}")
    with connect(base_dsn) as conn:
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        conn.execute(sql.SQL("CREATE ROLE {} LOGIN").format(sql.Identifier(role)))
        conn.commit()
    apply_migrations(admin_dsn)
    script = (ROOT / "scripts/phase2_supabase_reader.sql").read_text().replace("incident_desk_reader", role)
    with connect(admin_dsn) as conn:
        conn.execute(script)
        params = conn.info.get_parameters()
        if conn.info.password:
            params["password"] = conn.info.password
        params["user"] = role
        reader_dsn = make_conninfo(**params)
    yield role, reader_dsn, admin_dsn
    with connect(base_dsn) as conn:
        conn.execute(sql.SQL("DROP OWNED BY {} CASCADE").format(sql.Identifier(role)))
        conn.execute("REVOKE CONNECT ON DATABASE postgres FROM " + sql.Identifier(role).as_string(conn))
        conn.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(role)))
        conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema)))
        conn.commit()


def _reader(rls_env):
    return connect(rls_env[1])


def test_exact_privileges_and_policies(rls_env):
    role, _, admin_dsn = rls_env
    with connect(admin_dsn) as conn:
        columns = ", ".join(
            f"has_table_privilege('{role}', tablename, '{priv}') AS can_{priv.lower()}"
            for priv in ("SELECT", "INSERT", "UPDATE", "DELETE")
        )
        rows = conn.execute(
            f"SELECT tablename, {columns} FROM pg_tables "
            "WHERE schemaname = current_schema()"
        ).fetchall()
    by_table = {r["tablename"]: r for r in rows}
    for table in EVIDENCE_TABLES:
        assert (by_table[table]["can_select"], by_table[table]["can_insert"],
                by_table[table]["can_update"], by_table[table]["can_delete"]) == (True, False, False, False)
    assert (by_table["demo_conversations"]["can_select"], by_table["demo_conversations"]["can_insert"],
            by_table["demo_conversations"]["can_update"], by_table["demo_conversations"]["can_delete"]) == (True, True, True, False)
    assert (by_table["demo_messages"]["can_select"], by_table["demo_messages"]["can_insert"],
            by_table["demo_messages"]["can_update"], by_table["demo_messages"]["can_delete"]) == (True, True, False, False)
    with connect(admin_dsn) as conn:
        assert conn.execute(
            f"SELECT has_sequence_privilege('{role}', 'demo_messages_message_id_seq', 'USAGE, SELECT') AS ok"
        ).fetchone()["ok"] is True
        assert conn.execute(
            f"SELECT has_function_privilege('{role}', 'prune_expired_conversations(interval)', 'EXECUTE') AS ok"
        ).fetchone()["ok"] is True
        policies = conn.execute(
            "SELECT tablename, policyname, cmd FROM pg_policies "
            "WHERE schemaname = current_schema() AND roles = %s::name[]",
            ([role],),
        ).fetchall()
    select_policies = [p for p in policies if p["policyname"] == f"{role}_select"]
    assert len(select_policies) == 12
    scoped = [p for p in policies if p["policyname"].startswith(f"{role}_conversation")]
    assert len(scoped) == 5
    assert all(p["policyname"] != f"{role}_conversation" for p in policies)


def test_unbound_role_cannot_read_or_insert(rls_env):
    with _reader(rls_env) as conn:
        assert conn.execute("SELECT count(*) AS n FROM demo_conversations").fetchone()["n"] == 0
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(
                "INSERT INTO demo_conversations(conversation_id, session_token_hash, persona) "
                "VALUES (%s, %s, 'on_call_engineer')",
                (str(uuid.uuid4()), conv_store.hash_session_token("a" * 32)),
            )
        conn.rollback()
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("DELETE FROM demo_conversations")


def test_cross_session_id_guessing_blocked_at_db_and_api(rls_env, monkeypatch):
    _, reader_dsn, admin_dsn = rls_env
    hash_a = conv_store.hash_session_token("a" * 32)
    hash_b = conv_store.hash_session_token("b" * 32)
    with _reader(rls_env) as conn_a, _reader(rls_env) as conn_b:
        conv_a = conv_store.create_conversation(conn_a, hash_a, "on_call_engineer")["conversation_id"]
        conv_b = conv_store.create_conversation(conn_b, hash_b, "security_reviewer")["conversation_id"]
        conn_a.commit()
        conn_b.commit()
        conv_store.append_turn(conn_a, conv_a, hash_a, **_turn())
        conn_a.commit()

        assert conv_store.get_conversation(conn_a, conv_b, hash_a) is None
        assert conv_store.append_turn(conn_a, conv_b, hash_a, **_turn()) is None
        assert conn_a.execute(
            "UPDATE demo_conversations SET persona='public' WHERE conversation_id=%s", (conv_b,)
        ).rowcount == 0
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn_a.execute("DELETE FROM demo_conversations WHERE conversation_id=%s", (conv_b,))
        with pytest.raises(psycopg.Error):
            conn_a.execute(
                "INSERT INTO demo_messages(conversation_id, session_token_hash, seq, role, content) "
                "VALUES (%s, %s, 99, 'user', 'cross-session')",
                (conv_b, hash_b),
            )
        conn_a.rollback()

        with connect(admin_dsn) as admin:
            assert admin.execute(
                "SELECT count(*) AS n FROM demo_messages WHERE conversation_id=%s", (conv_b,)
            ).fetchone()["n"] == 0
            assert admin.execute(
                "SELECT persona FROM demo_conversations WHERE conversation_id=%s", (conv_b,)
            ).fetchone()["persona"] == "security_reviewer"

        monkeypatch.setenv("INCIDENT_DESK_DATABASE_URL", reader_dsn)
        client = TestClient(app)
        assert client.get(
            f"/conversations/{conv_b}?persona=security_reviewer",
            headers={"X-Demo-Session": "a" * 32},
        ).status_code == 404
        assert client.post(
            "/ask",
            headers={"X-Demo-Session": "a" * 32},
            json={"conversation_id": conv_b, "demo_persona": "security_reviewer", "question": "Who owned checkout?"},
        ).status_code == 404


def test_permitted_writes_and_seven_day_retention(rls_env):
    _, _, admin_dsn = rls_env
    hash_a = conv_store.hash_session_token("a" * 32)
    hash_b = conv_store.hash_session_token("b" * 32)
    with _reader(rls_env) as conn_a, _reader(rls_env) as conn_b:
        active = conv_store.create_conversation(conn_a, hash_a, "on_call_engineer")
        conv_store.append_turn(conn_a, active["conversation_id"], hash_a, **_turn())
        conn_a.commit()
        assert [m["seq"] for m in conv_store.get_conversation(conn_a, active["conversation_id"], hash_a)["messages"]] == [1, 2]

        conv_store.bind_session(conn_b, hash_b)
        conn_a.execute(
            "INSERT INTO demo_conversations(conversation_id, session_token_hash, persona, updated_at_utc) "
            "VALUES (%s, %s, 'on_call_engineer', NOW() - INTERVAL '8 days')",
            (str(uuid.uuid4()), hash_a),
        )
        conn_b.execute(
            "INSERT INTO demo_conversations(conversation_id, session_token_hash, persona, updated_at_utc) "
            "VALUES (%s, %s, 'public', NOW() - INTERVAL '8 days')",
            (str(uuid.uuid4()), hash_b),
        )
        conn_a.commit()
        conn_b.commit()
        conv_store.create_conversation(conn_a, hash_a, "on_call_engineer")
        conn_a.commit()
        assert [m["seq"] for m in conv_store.get_conversation(conn_a, active["conversation_id"], hash_a)["messages"]] == [1, 2]

        with connect(admin_dsn) as admin:
            expired = admin.execute(
                "SELECT count(*) AS n FROM demo_conversations "
                "WHERE updated_at_utc < NOW() - %s::interval",
                (conv_store.RETENTION_INTERVAL,),
            ).fetchone()["n"]
            orphan_messages = admin.execute(
                "SELECT count(*) AS n FROM demo_messages m "
                "LEFT JOIN demo_conversations c ON c.conversation_id = m.conversation_id "
                "WHERE c.conversation_id IS NULL"
            ).fetchone()["n"]
        assert expired == 0
        assert orphan_messages == 0


def test_evidence_tables_read_only_for_reader_role(rls_env):
    with _reader(rls_env) as conn:
        conv_store.bind_session(conn, conv_store.hash_session_token("a" * 32))
        assert conn.execute("SELECT count(*) AS n FROM source_versions").fetchone()["n"] == 0
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("DELETE FROM source_access_events")


def test_diagnostics_json_insert_and_rls_isolation_under_reader_role(rls_env):
    _, _, admin_dsn = rls_env
    hash_a = conv_store.hash_session_token("c" * 32)
    hash_b = conv_store.hash_session_token("d" * 32)
    with _reader(rls_env) as conn_a, _reader(rls_env) as conn_b:
        conv = conv_store.create_conversation(conn_a, hash_a, "on_call_engineer")
        cid = conv["conversation_id"]
        diag = {
            "request_id": "req-rls-diag",
            "duration_ms": 17,
            "revision_id": 3,
            "visibility_note": "Diagnostics are synthetic/access-filtered; raw question text is not logged.",
            "stages": [{"stage": "pin_revision", "status": "ok", "duration_ms": 0, "detail": {"revision_id": 3}}],
        }
        assert conv_store.append_turn(
            conn_a, cid, hash_a, **_turn(diagnostics=diag)
        ) is not None
        listed = conv_store.list_conversations(conn_a, hash_a, persona="on_call_engineer")
        assert [i["conversation_id"] for i in listed] == [cid]
        conn_a.commit()

        got_a = conv_store.get_conversation(conn_a, cid, hash_a, persona="on_call_engineer")
        assert got_a is not None
        assert got_a["messages"][1]["diagnostics"] == diag
        assert got_a["messages"][0]["diagnostics"] == {}

        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn_a.execute("UPDATE demo_messages SET diagnostics_json='{}'::jsonb WHERE conversation_id=%s", (cid,))
        conn_a.rollback()

        assert conv_store.get_conversation(conn_b, cid, hash_b, persona="on_call_engineer") is None
        assert conv_store.list_conversations(conn_b, hash_b, persona="on_call_engineer") == []

    with connect(admin_dsn) as admin:
        stored = admin.execute(
            "SELECT diagnostics_json FROM demo_messages WHERE conversation_id=%s AND role='assistant'", (cid,)
        ).fetchone()["diagnostics_json"]
        assert stored == diag

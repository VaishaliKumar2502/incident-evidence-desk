from __future__ import annotations

import hashlib
import json
import re
import uuid
from typing import Any

from psycopg import Connection

TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{24,128}$")
HASH_RE = re.compile(r"^[0-9a-f]{64}$")
UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
RETENTION_INTERVAL = "7 days"


class ConversationAccessError(LookupError):
    pass


def bind_session(conn: Connection, token_hash: str) -> None:
    if not isinstance(token_hash, str) or not HASH_RE.match(token_hash):
        raise ConversationAccessError("invalid session token hash")
    conn.execute("SELECT set_config('app.session_token_hash', %s, true)", (token_hash,))


def prune_expired(conn: Connection) -> None:
    conn.execute(
        "SELECT prune_expired_conversations(%s::interval)",
        (RETENTION_INTERVAL,),
    )


def validate_session_token(token: str | None) -> str:
    if not isinstance(token, str) or not TOKEN_RE.match(token):
        raise ConversationAccessError("invalid session token")
    return token


def hash_session_token(token: str | None) -> str:
    return hashlib.sha256(validate_session_token(token).encode("utf-8")).hexdigest()


def validate_conversation_id(value: str | None) -> str:
    if not isinstance(value, str) or not UUID_RE.match(value):
        raise ConversationAccessError("invalid conversation identifier")
    return value.lower()


def _message_dict(row: dict[str, Any]) -> dict[str, Any]:
    claims = row.get("claims_json") or []
    return {
        "message_id": int(row["message_id"]),
        "seq": int(row["seq"]),
        "role": row["role"],
        "content": row["content"],
        "citations": row["citations_json"] or [],
        "claims": claims,
        "outcome": row["outcome"],
        "complete": row["complete"],
        "basis": row["basis_json"] or {},
    }


def _conversation_dict(row: dict[str, Any], messages: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "conversation_id": str(row["conversation_id"]),
        "persona": row["persona"],
        "context": row["context_json"] or {},
        "pending_question": row["pending_question"],
        "pending_missing": row["pending_missing"],
        "created_at": row["created_at_utc"].isoformat() if row.get("created_at_utc") else None,
        "updated_at": row["updated_at_utc"].isoformat() if row.get("updated_at_utc") else None,
        "messages": messages,
    }


def create_conversation(conn: Connection, token_hash: str, persona: str) -> dict[str, Any]:
    bind_session(conn, token_hash)
    prune_expired(conn)
    conversation_id = str(uuid.uuid4())
    conn.execute(
        """
        INSERT INTO demo_conversations(conversation_id, session_token_hash, persona)
        VALUES (%s, %s, %s)
        """,
        (conversation_id, token_hash, persona),
    )
    return get_conversation(conn, conversation_id, token_hash, persona=persona)  # type: ignore[return-value]


def _load(conn: Connection, conversation_id: str, token_hash: str, persona: str | None) -> tuple[dict[str, Any], list[dict[str, Any]]] | None:
    row = conn.execute(
        "SELECT * FROM demo_conversations WHERE conversation_id=%s AND session_token_hash=%s",
        (conversation_id, token_hash),
    ).fetchone()
    if row is None:
        return None
    if persona is not None and row["persona"] != persona:
        return None
    messages = [
        _message_dict(m)
        for m in conn.execute(
            "SELECT * FROM demo_messages WHERE conversation_id=%s ORDER BY seq ASC",
            (conversation_id,),
        ).fetchall()
    ]
    return row, messages


def get_conversation(conn: Connection, conversation_id: str, token_hash: str, persona: str | None = None) -> dict[str, Any] | None:
    bind_session(conn, token_hash)
    found = _load(conn, conversation_id, token_hash, persona)
    if found is None:
        return None
    return _conversation_dict(*found)


def list_conversations(conn: Connection, token_hash: str, persona: str | None = None) -> list[dict[str, Any]]:
    bind_session(conn, token_hash)
    sql = """
        SELECT c.conversation_id, c.persona, c.pending_missing, c.updated_at_utc,
               (SELECT m.content FROM demo_messages m
                 WHERE m.conversation_id=c.conversation_id AND m.role='user'
                 ORDER BY m.seq ASC LIMIT 1) AS first_question,
               (SELECT COUNT(*) FROM demo_messages m
                 WHERE m.conversation_id=c.conversation_id) AS message_count
        FROM demo_conversations c
        WHERE c.session_token_hash=%s
    """
    params: list[Any] = [token_hash]
    if persona is not None:
        sql += " AND c.persona=%s"
        params.append(persona)
    sql += " ORDER BY c.updated_at_utc DESC, c.conversation_id DESC LIMIT 30"
    rows = conn.execute(sql, params).fetchall()
    return [
        {
            "conversation_id": str(r["conversation_id"]),
            "persona": r["persona"],
            "first_question": r["first_question"] or "New conversation",
            "message_count": int(r["message_count"]),
            "pending_missing": r["pending_missing"],
            "updated_at": r["updated_at_utc"].isoformat() if r.get("updated_at_utc") else None,
        }
        for r in rows
    ]


def append_turn(
    conn: Connection,
    conversation_id: str,
    token_hash: str,
    *,
    persona: str,
    user_content: str,
    assistant_content: str,
    citations: list[dict[str, Any]],
    claims: list[dict[str, Any]] | None = None,
    outcome: str,
    complete: bool,
    basis: dict[str, Any],
    context: dict[str, Any],
    pending_question: str | None,
    pending_missing: str | None,
) -> dict[str, Any] | None:
    bind_session(conn, token_hash)
    conn.execute("SELECT conversation_id FROM demo_conversations WHERE conversation_id=%s FOR UPDATE", (conversation_id,))
    found = _load(conn, conversation_id, token_hash, persona)
    if found is None:
        return None
    row, messages = found
    owner_hash = row["session_token_hash"]
    next_seq = max((m["seq"] for m in messages), default=0) + 1
    conn.execute(
        """
        INSERT INTO demo_messages(conversation_id, session_token_hash, seq, role, content, citations_json, outcome, complete, basis_json, claims_json)
        VALUES (%s, %s, %s, 'user', %s, '[]'::jsonb, NULL, NULL, '{}'::jsonb, '[]'::jsonb)
        """,
        (conversation_id, owner_hash, next_seq, user_content[:1500]),
    )
    conn.execute(
        """
        INSERT INTO demo_messages(conversation_id, session_token_hash, seq, role, content, citations_json, outcome, complete, basis_json, claims_json)
        VALUES (%s, %s, %s, 'assistant', %s, %s::jsonb, %s, %s, %s::jsonb, %s::jsonb)
        """,
        (
            conversation_id,
            owner_hash,
            next_seq + 1,
            assistant_content[:4000],
            json.dumps(citations, sort_keys=True),
            outcome,
            complete,
            json.dumps(basis, sort_keys=True),
            json.dumps(claims or [], sort_keys=True),
        ),
    )
    conn.execute(
        """
        UPDATE demo_conversations
        SET context_json=%s::jsonb, pending_question=%s, pending_missing=%s, updated_at_utc=NOW()
        WHERE conversation_id=%s AND session_token_hash=%s
        """,
        (json.dumps(context, sort_keys=True), pending_question, pending_missing, conversation_id, token_hash),
    )
    updated = get_conversation(conn, conversation_id, token_hash, persona=persona)
    assert updated is not None
    return updated

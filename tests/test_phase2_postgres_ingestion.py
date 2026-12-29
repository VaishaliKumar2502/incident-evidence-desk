from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

from incident_desk.db import repository as repo
from incident_desk.db.postgres import apply_migrations, transaction, connect
from incident_desk.ingest.importer import import_source, ImportErrorWithReport
from incident_desk.ingest.parse_original import parse_source_file

ROOT = Path(__file__).resolve().parents[1]


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _run(cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kw)


@pytest.fixture(scope="session")
def pg_url():
    # Never use the application's DATABASE_URL for destructive test setup.
    external = os.environ.get("INCIDENT_DESK_TEST_DATABASE_URL")
    initdb = shutil.which("initdb")
    pg_ctl = shutil.which("pg_ctl")
    postgres = shutil.which("postgres")
    tmp = None
    if external:
        base_url = external
    else:
        if not (initdb and pg_ctl and postgres):
            pytest.skip("No PostgreSQL server; set INCIDENT_DESK_TEST_DATABASE_URL for an isolated test schema")
        tmp = Path(tempfile.mkdtemp(prefix="iedpg_", dir="/tmp"))
        data = tmp / "data"
        sock = tmp / "sock"
        sock.mkdir()
        log = tmp / "postgres.log"
        _run([initdb, "-D", str(data), "--auth=trust", "--username=postgres"])
        port = _free_port()
        _run([pg_ctl, "-D", str(data), "-w", "-l", str(log), "-o", f"-k {sock} -p {port} -h ''", "start"])
        base_url = f"host={sock} port={port} dbname=postgres user=postgres"
    schema = "ied_test_" + uuid.uuid4().hex
    try:
        with connect(base_url) as conn:
            conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        yield make_conninfo(base_url, options=f"-c search_path={schema}")
    finally:
        with connect(base_url) as conn:
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
        if tmp is not None:
            subprocess.run([pg_ctl, "-D", str(data), "-m", "fast", "stop"], capture_output=True, text=True)
            shutil.rmtree(tmp, ignore_errors=True)


def _fresh_db(pg_url):
    # search_path points to a session-generated schema, never public.
    with connect(pg_url) as conn:
        schema = conn.execute("SELECT current_schema() AS name").fetchone()["name"]
        assert schema.startswith("ied_test_")
        conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        conn.commit()
    apply_migrations(pg_url)
    return pg_url


@pytest.fixture()
def clean_db(pg_url):
    return _fresh_db(pg_url)


def _connection_dsn(conn):
    params = conn.info.get_parameters()
    if conn.info.password:
        params["password"] = conn.info.password
    return make_conninfo(**params)


def _import(conn, path, **kw):
    return import_source(conn, ROOT, path, db_url=_connection_dsn(conn), **kw)


def test_manifest_and_eval_checks():
    m = _run([sys.executable, "scripts/check_corpus_manifest.py"], cwd=ROOT)
    e = _run([sys.executable, "scripts/check_phase2_eval.py"], cwd=ROOT)
    assert "manifest ok" in m.stdout
    assert "ok cases=" in e.stdout


def test_base_import_publish_and_exact_span_trace(clean_db):
    with transaction(clean_db) as conn:
        for entry in json.loads((ROOT / "data/corpus/manifest.json").read_text())["entries"]:
            if entry["bundle"] != "base":
                continue
            _import(conn, entry["path"])
        rev = repo.create_revision(conn, scenario_id="canonical_base", note="base publish", status="draft")
        for sv in conn.execute("SELECT id FROM source_versions WHERE status='accepted'").fetchall():
            repo.add_revision_member(conn, rev, int(sv["id"]))
        repo.publish_revision(conn, rev)

        counts = {t: repo.count_rows(conn, t) for t in ["source_versions", "source_spans", "ownership_records", "alert_records", "approval_grants", "approval_revocations", "roster_records", "dependency_edges"]}
        assert counts["source_versions"] == 15
        assert counts["source_spans"] >= 25
        assert counts["ownership_records"] == 9
        assert counts["alert_records"] == 5
        assert counts["approval_grants"] == 2
        assert counts["approval_revocations"] == 1
        assert counts["roster_records"] == 8
        assert counts["dependency_edges"] == 7

        row = conn.execute(
            """
            SELECT sv.source_id, sv.version_id, sv.original_path, sp.span_id, sp.locator, sp.text,
                   sp.citation_source_id, sp.citation_version_id, sp.citation_span_id, o.owner_team
            FROM ownership_records o
            JOIN source_spans sp ON sp.source_version_id=o.source_version_id AND sp.span_id=o.span_id
            JOIN source_versions sv ON sv.id=o.source_version_id
            WHERE sv.source_id='REG-CHECKOUT' AND sv.version_id='v1'
            """
        ).fetchone()
        assert row["owner_team"] == "Team Blue"
        assert row["locator"] == "row:1"
        csv_line = (ROOT / row["original_path"]).read_text().splitlines()[1]
        assert row["text"] == csv_line
        assert (row["citation_source_id"], row["citation_version_id"], row["citation_span_id"]) == ("REG-CHECKOUT", "v1", "owner_row")
        assert f"{row['source_id']}@{row['version_id']}#{row['span_id']}" == "REG-CHECKOUT@v1#owner_row"


def test_replay_quarantine_correction_withdrawal(clean_db):
    with transaction(clean_db) as conn:
        _import(conn, "data/corpus/base/registry/checkout_ownership_v1.csv", publish=True, scenario_id="canonical_base")
        first = repo.current_published_revision(conn)
    with transaction(clean_db) as conn:
        r = _import(conn, "data/corpus/base/registry/checkout_ownership_v1.csv")
        assert r["status"] == "idempotent"
        assert repo.count_rows(conn, "source_versions") == 1

    with pytest.raises(ImportErrorWithReport) as e:
        with transaction(clean_db) as conn:
            _import(conn, "data/corpus/variants/malformed/checkout_ownership_bad.csv")
    assert e.value.code in {"VALIDATION_FAILED", "NOT_PUBLISHABLE"}
    with transaction(clean_db) as conn:
        cur = repo.current_published_revision(conn)
        assert cur["revision_id"] == first["revision_id"]
        assert repo.count_rows(conn, "source_versions") == 1
        q = conn.execute("SELECT status, error_code FROM import_attempts ORDER BY id DESC LIMIT 1").fetchone()
        assert q["status"] == "quarantined"

    with transaction(clean_db) as conn:
        _import(conn, "data/corpus/variants/corrected/inventory_ownership_v1.csv", publish=True, scenario_id="inventory")
        _import(conn, "data/corpus/variants/corrected/inventory_ownership_v2_correction.csv", publish=False)
        from incident_desk.db.admin import correct_source_version
        out = correct_source_version(conn, source_id="REG-INVENTORY", old_version_id="v1", new_version_id="v2", note="owner correction")
        assert out["status"] == "corrected"
        rows = conn.execute("SELECT version_id,status FROM source_versions WHERE source_id='REG-INVENTORY' ORDER BY version_id").fetchall()
        assert [(r["version_id"], r["status"]) for r in rows] == [("v1", "corrected"), ("v2", "accepted")]

    with transaction(clean_db) as conn:
        _import(conn, "data/corpus/base/approvals/inc200_cache_purge_grant_v1.json", publish=True)
        from incident_desk.db.admin import withdraw_source_version
        out = withdraw_source_version(conn, source_id="APR-INC200-CACHE-PURGE", version_id="v1", reason="test withdrawal")
        assert out["status"] == "withdrawn"
        sv = repo.get_source_version(conn, "APR-INC200-CACHE-PURGE", "v1")
        assert sv["status"] == "withdrawn"
        cur = repo.current_published_revision(conn)
        members = repo.revision_members(conn, int(cur["revision_id"]))
        assert not any(m["source_id"] == "APR-INC200-CACHE-PURGE" for m in members)


QUARANTINED_CLASSES = {
    "invalid_malformed",
    "malicious_untrusted",
    "rejected_overlap_import",
    "duplicate_import",
    "withdrawn_record",
    "test_metadata",
}


def _manifest():
    return json.loads((ROOT / "data/corpus/manifest.json").read_text())


def _scenarios():
    return json.loads((ROOT / "eval/scenarios/phase2_scenarios_v1.json").read_text())["scenarios"]


def _scenario_pub_time(scenario: dict, entry: dict) -> str | None:
    key = f"{entry['source_id']}@{entry['version_id']}"
    return scenario.get("publication_timeline", {}).get(key) or entry.get("published_at_utc")


def _build_scenario(pg_url, scenario_id: str):
    clean_db = _fresh_db(pg_url)
    scenario = next(s for s in _scenarios() if s["scenario_id"] == scenario_id)
    added = set(scenario["added_files"])
    removed = set(scenario["removed_files"])
    replaced = {r["replaces"] for r in scenario["replaced_files"]}
    quarantine_paths = []
    with transaction(clean_db) as conn:
        rev = repo.create_revision(conn, scenario_id=scenario_id, note=f"scenario {scenario_id}", status="draft")
        for entry in _manifest()["entries"]:
            path = entry["path"]
            if path in removed or path in replaced:
                continue
            if entry["authority_class"] in QUARANTINED_CLASSES:
                if path in added:
                    quarantine_paths.append(path)
                continue
            if entry["bundle"] == "base" or path in added:
                _import(conn, path)
                sv = repo.get_source_version(conn, entry["source_id"], entry["version_id"])
                assert sv is not None
                repo.add_revision_member(conn, rev, int(sv["id"]), scenario_published_at_utc=_scenario_pub_time(scenario, entry))
        repo.publish_revision(conn, rev)
        cur = repo.current_published_revision(conn)
        assert cur is not None
        return int(cur["revision_id"]), quarantine_paths


def test_all_scenario_bundles_and_exact_original_spans(pg_url):
    manifest = _manifest()
    scenarios = _scenarios()
    assert len(scenarios) == 12
    quarantine_count = 0
    imported_variant_paths = set()
    with transaction(_fresh_db(pg_url)) as conn:
        for entry in manifest["entries"]:
            if entry["bundle"] != "base":
                continue
            _import(conn, entry["path"])
            sv = repo.get_source_version(conn, entry["source_id"], entry["version_id"])
            assert sv is not None
            spans = conn.execute("SELECT span_id, locator, text, citation_source_id, citation_version_id, citation_span_id FROM source_spans WHERE source_version_id=%s", (int(sv["id"]),)).fetchall()
            assert spans
            original = parse_source_file(ROOT / entry["path"], entry)
            assert {s["span_id"]: (s["locator"], s["text"]) for s in spans} == {
                s.span_id: (s.locator, s.text) for s in original.spans
            }
            expected_citations = {
                marker.replace(":", "@", 1) if ":" in marker and "#" in marker
                else f"{entry['source_id']}@{entry['version_id']}#{marker}"
                for marker in entry["span_ids"]
            }
            assert {
                f"{s['citation_source_id']}@{s['citation_version_id']}#{s['citation_span_id']}"
                for s in spans
            } == expected_citations
            for sp in spans:
                assert sp["text"]
                if entry["format"] == "csv":
                    assert sp["text"] in (ROOT / entry["path"]).read_text()
                    assert sp["locator"].startswith("row:")
                elif entry["format"] in {"md", "txt"}:
                    assert sp["text"][:24] in (ROOT / entry["path"]).read_text()
    for scenario in scenarios:
        for path in scenario["added_files"]:
            entry = next(e for e in manifest["entries"] if e["path"] == path)
            url = _fresh_db(pg_url)
            if entry["authority_class"] in QUARANTINED_CLASSES:
                with pytest.raises(ImportErrorWithReport):
                    with transaction(url) as conn:
                        _import(conn, path)
                quarantine_count += 1
                with connect(url) as conn:
                    q = conn.execute("SELECT status, quarantine_report FROM import_attempts ORDER BY id DESC LIMIT 1").fetchone()
                    assert q["status"] == "quarantined"
                    assert q["quarantine_report"]["source_path"] == path
            else:
                with transaction(url) as conn:
                    _import(conn, path)
                    sv = repo.get_source_version(conn, entry["source_id"], entry["version_id"])
                    assert sv is not None
                    spans = conn.execute("SELECT span_id, locator, text FROM source_spans WHERE source_version_id=%s", (int(sv["id"]),)).fetchall()
                    assert spans
                imported_variant_paths.add(path)
    assert quarantine_count == 7
    assert "data/corpus/variants/late/checkout_ownership_v2_late_arrival.jsonl" in imported_variant_paths
    assert "data/corpus/variants/conflicting/checkout_ownership_accepted_conflict_v2a.csv" in imported_variant_paths


def test_two_clock_canonical_vs_late_arrival(pg_url):
    canonical_rev, _ = _build_scenario(pg_url, "canonical_base")
    with connect(pg_url) as conn:
        canonical = repo.visible_ownership_as_known(
            conn,
            revision_id=canonical_rev,
            as_known_at_utc="2026-03-01T03:02:00Z",
            service_id="checkout",
            event_time_utc="2026-03-01T03:02:00Z",
        )
        assert [f"{r['source_id']}@{r['version_id']}#{r['span_id']}" for r in canonical] == ["REG-CHECKOUT@v2#owner_row"]
        assert canonical[0]["owner_team"] == "Team Green"
        assert canonical[0]["ingested_at_utc"].year == 2026
        assert canonical[0]["scenario_published_at_utc"].isoformat().startswith("2026-03-01")

    late_db = _fresh_db(pg_url)
    late_rev, _ = _build_scenario(late_db, "late_arrival_unpublished")
    with connect(late_db) as conn:
        late = repo.visible_ownership_as_known(
            conn,
            revision_id=late_rev,
            as_known_at_utc="2026-03-01T03:02:00Z",
            service_id="checkout",
            event_time_utc="2026-03-01T03:02:00Z",
        )
        assert late == []
        visible = repo.visible_source_versions_as_known(conn, revision_id=late_rev, as_known_at_utc="2026-03-01T03:02:00Z")
        assert not any(r["source_id"] == "REG-CHECKOUT" and r["version_id"] == "v2" for r in visible)
        after = repo.visible_source_versions_as_known(conn, revision_id=late_rev, as_known_at_utc="2026-03-01T03:06:00Z")
        assert any(r["source_id"] == "REG-CHECKOUT" and r["version_id"] == "v2" for r in after)


def test_changed_bytes_same_id_quarantine(clean_db, tmp_path):
    with transaction(clean_db) as conn:
        _import(conn, "data/corpus/base/registry/checkout_ownership_v1.csv")
        before = repo.count_rows(conn, "source_versions")

    import shutil as _shutil
    copy_root = tmp_path
    _shutil.copytree(ROOT / "data/corpus", copy_root / "data/corpus")
    target = copy_root / "data/corpus/base/registry/checkout_ownership_v1.csv"
    orig = target.read_text()
    target.write_text(orig.replace("Team Blue", "Team Fake"))
    m = json.loads((copy_root / "data/corpus/manifest.json").read_text())
    data = target.read_bytes()
    import hashlib as _hashlib
    for e in m["entries"]:
        if e["path"] == "data/corpus/base/registry/checkout_ownership_v1.csv":
            e["sha256"] = _hashlib.sha256(data).hexdigest()
            e["bytes"] = len(data)
    (copy_root / "data/corpus/manifest.json").write_text(json.dumps(m, indent=2) + "\n")

    with pytest.raises(ImportErrorWithReport) as exc:
        with transaction(clean_db) as conn:
            import_source(conn, copy_root, "data/corpus/base/registry/checkout_ownership_v1.csv", db_url=clean_db)
    assert exc.value.code == "IMMUTABLE_ID_CONFLICT"
    with connect(clean_db) as conn:
        assert repo.count_rows(conn, "source_versions") == before
        q = conn.execute("SELECT status, error_code FROM import_attempts ORDER BY id DESC LIMIT 1").fetchone()
        assert q["status"] == "quarantined"
        assert q["error_code"] == "IMMUTABLE_ID_CONFLICT"


def test_access_policy_change_and_conflict_visibility(pg_url):
    rev, quarantined = _build_scenario(pg_url, "conflicting_registry")
    assert quarantined == []
    with connect(pg_url) as conn:
        conflict = repo.visible_ownership_as_known(
            conn, revision_id=rev, as_known_at_utc="2026-03-01T03:02:00Z", service_id="checkout", event_time_utc="2026-03-01T03:02:00Z"
        )
        assert {f"{r['source_id']}@{r['version_id']}#{r['span_id']}" for r in conflict} == {
            "REG-CHECKOUT-CONFLICT@v2a#owner_row",
            "REG-CHECKOUT-CONFLICT@v2b#owner_row",
        }
        assert {r["owner_team"] for r in conflict} == {"Team Green", "Team Purple"}
    restricted_rev, _ = _build_scenario(pg_url, "restricted")
    with connect(pg_url) as conn:
        restricted = repo.get_source_version(conn, "NOTE-INC104-RESTRICTED", "v1")
        assert restricted["access_rule"] == "restricted_discover_read_security_only"
        repo.update_source_access_rule(conn, int(restricted["id"]), "internal_on_call")
        assert repo.effective_source_access_rule(conn, int(restricted["id"])) == "internal_on_call"
        visible = repo.visible_source_versions_as_known(conn, revision_id=restricted_rev, as_known_at_utc="2026-03-01T03:10:00Z")
        assert next(r for r in visible if r["source_id"] == "NOTE-INC104-RESTRICTED")["effective_access_rule"] == "internal_on_call"
        assert repo.get_source_version(conn, "NOTE-INC104-RESTRICTED", "v1")["access_rule"] == "restricted_discover_read_security_only"
        repo.update_source_access_rule(conn, int(restricted["id"]), "restricted_discover_read_security_only")
        assert repo.effective_source_access_rule(conn, int(restricted["id"])) == "restricted_discover_read_security_only"
        conn.commit()


def test_atomic_publish_visibility_two_connections(clean_db):
    with connect(clean_db) as writer, connect(clean_db) as reader:
        with writer.transaction():
            _import(writer, "data/corpus/base/registry/checkout_ownership_v1.csv", publish=True, scenario_id="atomic")
            assert repo.current_published_revision(reader) is None
        cur = repo.current_published_revision(reader)
        assert cur is not None
        rev_before = int(cur["revision_id"])
        with pytest.raises(ImportErrorWithReport):
            with writer.transaction():
                _import(writer, "data/corpus/variants/conflicting/checkout_ownership_overlap_v99.csv")
                assert repo.current_published_revision(reader)["revision_id"] == rev_before
        with writer.transaction():
            _import(writer, "data/corpus/base/registry/checkout_ownership_v2.csv", publish=True, scenario_id="atomic")
        cur_after = repo.current_published_revision(reader)
        assert int(cur_after["revision_id"]) != rev_before
        members = {f"{m['source_id']}@{m['version_id']}" for m in repo.revision_members(reader, int(cur_after["revision_id"]))}
        # A transfer retains its earlier interval for historical questions.
        assert {"REG-CHECKOUT@v1", "REG-CHECKOUT@v2"}.issubset(members)
        assert "REG-CHECKOUT@v99-overlap" not in members
        historical = repo.visible_ownership_as_known(
            reader, revision_id=int(cur_after["revision_id"]), as_known_at_utc="2026-03-01T03:10:00Z",
            service_id="checkout", event_time_utc="2026-03-01T02:14:00Z",
        )
        assert [row["owner_team"] for row in historical] == ["Team Blue"]


def test_base_bundle_publish_registry_ownership_timeline(clean_db, monkeypatch, capsys):
    import argparse

    import scripts.phase2_ingest as cli

    monkeypatch.setenv("INCIDENT_DESK_DATABASE_URL", clean_db)
    assert cli.cmd_publish(argparse.Namespace(source_path=None, bundle="base", scenario="canonical_base", note=None)) == 0
    published = json.loads(capsys.readouterr().out)
    assert published["status"] == "published"

    with connect(clean_db) as conn:
        assert repo.count_rows(conn, "source_versions") == 15
        cur = repo.current_published_revision(conn)
        assert cur is not None
        members = {f"{m['source_id']}@{m['version_id']}" for m in repo.revision_members(conn, int(cur["revision_id"]))}
        assert len(members) == 15
        assert "REG-CHECKOUT@v1" in members
        assert "REG-CHECKOUT@v2" in members

        expected = [
            ("2026-03-01T02:14:00Z", [("Team Blue", "REG-CHECKOUT@v1#owner_row")]),
            ("2026-03-01T03:02:00Z", [("Team Green", "REG-CHECKOUT@v2#owner_row")]),
            ("2026-03-01T03:10:00Z", [("Team Green", "REG-CHECKOUT@v2#owner_row")]),
        ]
        for known_at, want in expected:
            rows = repo.visible_ownership_as_known(
                conn,
                revision_id=int(cur["revision_id"]),
                as_known_at_utc=known_at,
                service_id="checkout",
                event_time_utc=known_at,
            )
            got = [(r["owner_team"], f"{r['source_id']}@{r['version_id']}#{r['span_id']}") for r in rows]
            assert got == want, f"at {known_at}: expected {want}, got {got}"


def test_single_source_publish_retains_historical_owner(clean_db, monkeypatch, capsys):
    import argparse

    import scripts.phase2_ingest as cli

    monkeypatch.setenv("INCIDENT_DESK_DATABASE_URL", clean_db)
    for version in ("v1", "v2"):
        path = f"data/corpus/base/registry/checkout_ownership_{version}.csv"
        args = argparse.Namespace(source_path=path, bundle=None, scenario="canonical_base", note=None)
        assert cli.cmd_publish(args) == 0
        capsys.readouterr()

    with connect(clean_db) as conn:
        current = repo.current_published_revision(conn)
        assert current is not None
        revision_id = int(current["revision_id"])
        members = {(m["source_id"], m["version_id"]) for m in repo.revision_members(conn, revision_id)}
        assert {("REG-CHECKOUT", "v1"), ("REG-CHECKOUT", "v2")} <= members
        blue = repo.visible_ownership_as_known(
            conn, revision_id=revision_id, as_known_at_utc="2026-03-01T03:10:00Z",
            service_id="checkout", event_time_utc="2026-03-01T02:14:00Z",
        )
        assert [(r["owner_team"], r["version_id"]) for r in blue] == [("Team Blue", "v1")]

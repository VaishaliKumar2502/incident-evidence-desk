"""Keep ordinary tests independent of a developer's hosted application URL.

PostgreSQL integration fixtures use INCIDENT_DESK_TEST_DATABASE_URL or a
disposable local server and explicitly set the app URL where required.
"""

import pytest


@pytest.fixture(autouse=True)
def isolate_application_environment(monkeypatch):
    for name in ("INCIDENT_DESK_DATABASE_URL", "DATABASE_URL", "INCIDENT_DESK_EVIDENCE_MODE", "VERCEL"):
        monkeypatch.delenv(name, raising=False)

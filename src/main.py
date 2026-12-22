"""Backward-compatible shim. Phase 1 slice lives in incident_desk package."""

from incident_desk.api import app

__all__ = ["app"]

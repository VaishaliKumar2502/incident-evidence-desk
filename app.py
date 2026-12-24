"""Vercel's root entrypoint for the packaged FastAPI application."""

import importlib
import sys
from pathlib import Path

# Keep the src layout importable even when the deployment does not install this project.
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
app = importlib.import_module("incident_desk.api").app

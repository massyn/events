"""Settings for the community editor, all from environment variables."""

import os
import secrets
from pathlib import Path

BASE = Path(__file__).resolve().parent


class Config:
    # Relative paths are taken from the repository root, absolute ones are kept.
    COMMUNITY_DIR = BASE / os.getenv("COMMUNITY_DIR", "community")
    DOCS_DIR = BASE / os.getenv("DOCS_DIR", "docs")
    SITE_TEMPLATES_DIR = BASE / "templates"
    # A fresh key each start is fine for a local editor: it only signs the flash
    # messages and CSRF tokens, so a restart just logs a stale form out.
    SECRET_KEY = os.getenv("SECRET_KEY") or secrets.token_hex(32)
    # Where the browser looks up coordinates for an address (OpenStreetMap's Nominatim).
    NOMINATIM_URL = os.getenv("NOMINATIM_URL", "https://nominatim.openstreetmap.org/search")

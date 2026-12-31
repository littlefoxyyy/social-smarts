"""Keys for login and history, from .env or the environment."""

import os
from pathlib import Path

from dotenv import dotenv_values

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
NAMES = (
    "CLERK_PUBLISHABLE_KEY", "R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET",
    "D1_DATABASE_ID", "D1_API_TOKEN",
)


class MissingSettings(Exception):
    def __init__(self, names):
        self.names = names
        super().__init__(", ".join(names))


def load(path=ENV_FILE):
    # Read without changing os.environ, so programs this app starts never receive the keys.
    values = {**dotenv_values(path), **os.environ}
    found = {name: (values.get(name) or "").strip() for name in NAMES}
    missing = [name for name, value in found.items() if not value]
    if missing:
        raise MissingSettings(missing)
    return found

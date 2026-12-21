"""Isolates tests from real settings, history, browser profile and saved credentials."""

import os
import tempfile

import keyring
from keyring.backend import KeyringBackend

os.environ["NAUKRI_DATA_DIR"] = os.getenv("NAUKRI_TEST_DATA_DIR") or tempfile.mkdtemp(prefix="naukri-tests-")
for _name in ("GEMINI_API_KEY", "GOOGLE_OAUTH_CLIENT_ID", "GOOGLE_OAUTH_CLIENT_SECRET"):
    os.environ[_name] = ""


class MemoryKeyring(KeyringBackend):
    priority = 1

    def __init__(self) -> None:
        super().__init__()
        self.items: dict[tuple[str, str], str] = {}
        self.broken = False

    def _check(self) -> None:
        if self.broken:
            raise RuntimeError("store unavailable")

    def get_password(self, service, username):
        self._check()
        return self.items.get((service, username))

    def set_password(self, service, username, password):
        self._check()
        self.items[(service, username)] = password

    def delete_password(self, service, username):
        self._check()
        del self.items[(service, username)]


MEMORY_KEYRING = MemoryKeyring()
keyring.set_keyring(MEMORY_KEYRING)

from core import ai  # noqa: E402  (settings are read when it loads, so after the folder above is set)

# Waits are tested by their length, not by waiting.
ai.LIMIT_WAITS = (0, 0, 0)
ai.BUSY_WAIT = 0

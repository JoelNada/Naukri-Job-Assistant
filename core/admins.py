"""Who can open the admin dashboard: the people who build this app.

The repository is public, so the list keeps a fingerprint (SHA-256) of each admin's Gmail address, not the
address itself. Anyone can read the fingerprints, but they cannot turn them back into addresses.

To add an admin:
  1. Get the fingerprint of their Gmail address:
         python -m core.admins someone@gmail.com
  2. Add a line to ADMINS below, with their name and that fingerprint.
  3. Add the same fingerprint to Supabase, so the dashboard's numbers open for them too
     (Supabase > SQL editor):
         insert into public.admins (email_sha256, name) values ('<fingerprint>', '<name>');
  4. Release a new version. Once they update and connect that Gmail in Settings, the Admin button appears.

To remove an admin, delete their line here and their row in Supabase, then release.
The list only decides whether the button shows. Supabase checks the same list again before it sends any data.
"""

from __future__ import annotations

import hashlib
import sys

# name: SHA-256 of the lower-case Gmail address (step 1 above).
ADMINS: dict[str, str] = {
    "Adithya": "24d4a83accacd2581f77a1aee59d66da39f243901fed3f2d9413e166f44bdc1b",  # pragma: allowlist secret (a fingerprint, not a secret)
    "Joel": "f2db89544f85552257ad469d246aab50bc474ddf734950c7e3ca6b91224f3d4e",  # pragma: allowlist secret (a fingerprint, not a secret)
}


def fingerprint(email: str) -> str:
    return hashlib.sha256(email.strip().lower().encode("utf-8")).hexdigest()


def is_admin(email: str) -> bool:
    return bool(email) and fingerprint(email) in {value for value in ADMINS.values() if value}


if __name__ == "__main__":
    if len(sys.argv) != 2 or "@" not in sys.argv[1]:
        sys.exit("Usage: python -m core.admins someone@gmail.com")
    print(fingerprint(sys.argv[1]))

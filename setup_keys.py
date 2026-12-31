"""Asks for each key that is missing from .env or has the wrong form, and saves it there.

Typed keys are not shown.
"""

import re
from getpass import getpass

from dotenv import dotenv_values

from insights.settings import ENV_FILE, NAMES

LABELS = {
    "CLERK_PUBLISHABLE_KEY": "Clerk publishable key (pk_test_...)",
    "R2_ACCOUNT_ID": "Cloudflare account ID",
    "R2_ACCESS_KEY_ID": "R2 Access Key ID",
    "R2_SECRET_ACCESS_KEY": "R2 Secret Access Key",
    "R2_BUCKET": "R2 bucket name",
    "D1_DATABASE_ID": "D1 database ID",
    "D1_API_TOKEN": "Cloudflare API token with the D1: Edit permission",
}
HEX32 = ("[0-9a-f]{32}", "32 characters, only 0-9 and a-f")
FORMS = {
    "R2_ACCOUNT_ID": HEX32,
    "R2_ACCESS_KEY_ID": HEX32,
    "R2_SECRET_ACCESS_KEY": ("[0-9a-f]{64}", "64 characters, only 0-9 and a-f"),
}
ANY = (r"[^\s'\"#]+", "one word without spaces or quotes")


def fits(name, value):
    return re.fullmatch(FORMS.get(name, ANY)[0], value or "") is not None


def main(path=ENV_FILE, ask=getpass):
    saved = dotenv_values(path)
    wanted = [name for name in NAMES if not fits(name, saved.get(name))]
    if not wanted:
        print("Every key is already in .env.")
        return
    print("Paste each value and press Enter. Nothing appears while you paste; that is normal.\n")
    path.touch(mode=0o600)
    for name in wanted:
        while not fits(name, value := ask(f"{LABELS[name]}: ").strip()):
            print(f"  That was {len(value)} characters. Expected {FORMS.get(name, ANY)[1]}. Try again.")
        lines = [line for line in path.read_text().splitlines() if not line.startswith(f"{name}=")]
        path.write_text("\n".join([*lines, f"{name}={value}"]) + "\n")
    path.chmod(0o600)
    print("\nSaved. Start the app with: .venv/bin/python server.py")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nStopped. The values entered so far are saved.")

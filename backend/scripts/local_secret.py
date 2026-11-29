"""Makes sure backend/.env has a key for signing logins (run.bat calls this through launch.py).

With an empty key the server starts, saves a new account, then fails to sign it in. Docker has its own: start.py.
"""
from __future__ import annotations

import re
import secrets
from pathlib import Path

# an empty value or the example's placeholder; a real key is left alone
_UNSET = re.compile(r"(?m)^SECRET_KEY=(?:change-me)?[ \t]*(?=\r?$)")
_ANY = re.compile(r"(?m)^SECRET_KEY=")


def ensure(env_file: Path) -> bool:
    """Writes a random SECRET_KEY into `env_file` if it has none. Returns whether it changed the file."""
    text = env_file.read_bytes().decode("utf-8") if env_file.exists() else ""
    line = f"SECRET_KEY={secrets.token_hex(32)}"
    if _UNSET.search(text):
        text = _UNSET.sub(line, text)
    elif not _ANY.search(text):
        text += ("" if not text or text.endswith("\n") else "\n") + line + "\n"
    else:
        return False
    env_file.write_bytes(text.encode("utf-8"))
    return True


if __name__ == "__main__":
    changed = ensure(Path(__file__).resolve().parents[1] / ".env")
    print("Added a login secret to backend/.env" if changed else "backend/.env already has a login secret")

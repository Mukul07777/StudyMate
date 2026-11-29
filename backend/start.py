"""Container entry point: lets StudyMate start with no .env file.

Logins are signed with SECRET_KEY. When none (or a weak placeholder) is given, a random one is made once and kept in
the data volume, so sign-ins survive a restart and no two installs share a key.
"""
import os
import secrets
import sys
from pathlib import Path

WEAK = {"", "change-me", "dev-insecure-secret-change-me"}


def ensure_secret(folder: Path) -> None:
    key = os.environ.get("SECRET_KEY", "")
    if key not in WEAK and len(key) >= 32:
        return
    store = folder / "secret_key"
    if not store.exists():
        folder.mkdir(parents=True, exist_ok=True)
        store.write_text(secrets.token_urlsafe(48), encoding="utf-8")
        store.chmod(0o600)
    os.environ["SECRET_KEY"] = store.read_text(encoding="utf-8").strip()


if __name__ == "__main__":
    ensure_secret(Path(os.environ.get("SECRET_DIR", "/data")))
    os.execv(sys.executable, [sys.executable, "-m", "uvicorn", "app.main:app", *sys.argv[1:]])

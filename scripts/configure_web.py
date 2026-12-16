#!/usr/bin/env python3
"""Create a private, local web configuration without replacing existing secrets."""
import getpass
import os
from pathlib import Path
import secrets
import shlex

from werkzeug.security import generate_password_hash


def main():
    path = Path(__file__).resolve().parents[1] / ".web.env"
    if path.exists() or path.is_symlink():
        raise SystemExit(".web.env already exists; edit it locally rather than overwriting secrets.")
    password = getpass.getpass("Choose a web password (at least 12 characters): ")
    if len(password) < 12:
        raise SystemExit("Use at least 12 characters.")
    if password != getpass.getpass("Confirm password: "):
        raise SystemExit("Passwords do not match.")
    values = {
        "JUKEBOX_WEB_PASSWORD_HASH": generate_password_hash(password),
        "JUKEBOX_WEB_SESSION_SECRET": secrets.token_urlsafe(48),
        "JUKEBOX_WEB_BIND": "127.0.0.1",
        "JUKEBOX_WEB_PORT": "8080",
        "JUKEBOX_WEB_ALLOWED_HOSTS": "localhost,127.0.0.1",
        "JUKEBOX_WEB_SECURE_COOKIE": "0",
        "JUKEBOX_WEB_TRUST_PROXY": "0",
        "JUKEBOX_WEB_ALLOW_HTTP_LAN": "0",
    }
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write("# Local secrets: never commit, upload, or screenshot this file.\n")
            for key, value in values.items():
                stream.write(f"{key}={shlex.quote(value)}\n")
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        path.unlink()
        raise
    print("Created private .web.env. Default: loopback-only, accessible through an SSH tunnel.")


if __name__ == "__main__":
    main()

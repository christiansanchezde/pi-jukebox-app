#!/usr/bin/env python3
"""Render systemd service templates for a Pi without installing or starting them."""
import argparse
import getpass
import os
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parents[1]
SERVICES = ("pi-jukebox.service", "pi-shutdown.service", "pi-jukebox-web.service")
POLICY = "pi-jukebox-poweroff.sudoers"
USER_PATTERN = re.compile(r"[a-z_][a-z0-9_-]{0,31}")


def render(user, app_path, output_dir, template_dir=ROOT / "scripts"):
    if not USER_PATTERN.fullmatch(user) or user == "root":
        raise ValueError("Use an ordinary lowercase Linux account, not root.")
    allowed = rf"/home/{re.escape(user)}/jukebox(?:-[a-zA-Z0-9_-]+)?"
    if not re.fullmatch(allowed, app_path):
        raise ValueError("Path must be /home/<that-user>/jukebox or /home/<that-user>/jukebox-<suffix>.")

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    outputs = [output_dir / name for name in (*SERVICES, POLICY)]
    if any(path.exists() or path.is_symlink() for path in outputs):
        raise FileExistsError("Output already exists; choose a new empty directory.")

    rendered = []
    for name in SERVICES:
        template = (Path(template_dir) / name).read_text(encoding="utf-8")
        if "@JUKEBOX_PATH@" not in template:
            raise ValueError(f"Missing path placeholder in {name}.")
        text = template.replace("@JUKEBOX_PATH@", app_path).replace("@JUKEBOX_USER@", user)
        if "@JUKEBOX_" in text:
            raise ValueError(f"Unresolved template placeholder in {name}.")
        rendered.append(text)
    # Exact command only: no shell, sudo wildcard, arbitrary arguments, or general sudo.
    rendered.append(f"{user} ALL=(root) NOPASSWD: /usr/bin/systemctl poweroff\n")

    for path, text in zip(outputs, rendered):
        # Refuse existing files and symlinks rather than overwriting local units.
        with path.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
    return outputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, help="Empty directory for rendered units")
    parser.add_argument("--user", default=os.environ.get("JUKEBOX_SERVICE_USER") or getpass.getuser())
    parser.add_argument("--path", default=os.environ.get("JUKEBOX_SERVICE_PATH") or str(ROOT))
    args = parser.parse_args()
    try:
        outputs = render(args.user, args.path, args.output_dir)
    except (OSError, ValueError) as error:
        print(f"Cannot render services: {error}", file=sys.stderr)
        return 1
    print(f"Rendered {len(outputs) - 1} units and a poweroff policy for {args.user} in {args.output_dir}.")
    print("Nothing was installed or restarted. Review each unit before installation.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

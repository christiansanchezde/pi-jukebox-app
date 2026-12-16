# Deploying Updates

Use this guide for an **already-working Pi**. For first installation use
[Setup](SETUP.md); for testing before production use [Development](DEVELOPMENT.md).
No OS reflash or Git checkout on the Pi is needed for an application update.

**Computer** commands run in Linux/WSL, from the repository root. **Pi** commands
run after `ssh jukebox-pi`. Examples use `/home/chris/jukebox`; adjust for your
account. Keep your real address in local SSH config, not tracked files.

## What Deployment Does

| Mode | Uploads | Does not do |
|------|---------|-------------|
| `app` | Python, web HTML/CSS/JS, scripts/services, runtime requirements | Transfer music, mappings, secrets, environments, or delete files |
| `music` | MP3/WAV/OGG/FLAC from local `music/` | Delete remote-only songs; matching names **can be overwritten** |
| `mappings` | Local `mappings.cfg` | Merge browser edits; it **replaces** the file |

No mode installs packages, activates service definitions, or restarts services.
Targets must be `/home/<user>/jukebox` or `/home/<user>/jukebox-<suffix>`.
Deleted source files remain remotely; review obsolete files individually rather
than enabling `rsync --delete`.

## 1. Validate and Preview

**Computer:** finish local tests and, for hardware changes, test the isolated
`jukebox-dev` copy first.
If this is your first test run, prepare `.venv-web` using
[Development, step 1](DEVELOPMENT.md#1-prepare-and-run-local-tests) first.

```bash
bash scripts/test.sh
bash scripts/deploy.sh app --host jukebox-pi --path /home/chris/jukebox --dry-run
```

Review the list: only application files should appear. A preview makes no changes.
Do not proceed if tests or transfer validation fail.

## 2. Back Up and Stop Services

**Pi:** schedule a short outage. Stop writers before making a consistent backup:

```bash
cd /home/chris/jukebox
sudo systemctl stop pi-jukebox.service
# Only if the optional web service is installed:
sudo systemctl stop pi-jukebox-web.service
```

`Unit ... not loaded` for the web service means it is not installed; omit that
command and subsequent web commands. Leave `pi-shutdown.service` running unless
you are deliberately updating shutdown code; never run two listeners.

```bash
BACKUP="$HOME/jukebox-backup-$(date +%Y%m%d_%H%M%S).tar.gz"
# Save code, environments, settings, and assignments; exclude audio and logs.
# The archive contains secrets. Keep it private and never commit/share it.
umask 077
tar --exclude='./music' --exclude='./.git' --exclude='./.runtime' \
    --exclude='./.vscode' --exclude='./.audit' --exclude='./backups' \
    --exclude='*.log*' -czf "$BACKUP" .
tar -tzf "$BACKUP" >/dev/null
printf 'Backup saved: %s\n' "$BACKUP"
```

Keep this filename for rollback. Ensure enough free space; virtual environments
are included to support dependency rollback. Audio needs its own backup before
music changes. If backup fails, restart the old services and stop the update.

## 3. Upload Code Only

**Computer:**

```bash
bash scripts/deploy.sh app --host jukebox-pi --path /home/chris/jukebox
```

**Expected:** the transfer completes without an rsync error. Existing Pi music,
card assignments, and `.web.env` are untouched. Do not run the `music` or
`mappings` modes for an ordinary code update.

If transfer fails, do not start partially updated code. Restore your backup first.

## 4. Install Changed Dependencies, Then Start

**Pi:** run only the package commands for requirements that changed in this release.
No dependency changes? Skip straight to service startup.

This release updates the `setuptools` security pin. Validate installation in the
development Pi environment first; local hardware-free tests cannot prove that
ARM64 package installation or hardware playback succeeds.

```bash
cd /home/chris/jukebox
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
# Only if web requirements changed and the web environment already exists:
.venv-web/bin/python -m pip install -r requirements_web.txt
.venv-web/bin/python -m pip check
```

For the first web installation, follow [Web UI](WEB_UI.md) rather than assuming
its environment or service exists. Do not regenerate existing web secrets.

```bash
sudo systemctl start pi-jukebox.service
# Only if installed:
sudo systemctl start pi-jukebox-web.service
systemctl status pi-jukebox.service --no-pager
journalctl -u pi-jukebox.service -n 50 --no-pager
```

Wait a few seconds, check status again, then test one card, removal/replacement,
and web login/upload if enabled. Check web logs with
`journalctl -u pi-jukebox-web.service -n 50 --no-pager`.

A copied `.service` file does **not** update `/etc/systemd/system/`. For a deliberate
unit change, first back up the installed unit outside that directory, review
user/paths, install it, run `sudo systemctl daemon-reload`, and restart that service.
Do not reinstall units on every code deployment.

## 5. Roll Back If Validation Fails

**Pi:** stop affected services and restore the actual archive from step 2:

```bash
sudo systemctl stop pi-jukebox.service
# Only if installed:
sudo systemctl stop pi-jukebox-web.service
cd /home/chris/jukebox
# Replace BACKUP_TIMESTAMP with your saved filename.
tar -xzf "$HOME/jukebox-backup-BACKUP_TIMESTAMP.tar.gz" -C /home/chris/jukebox
sudo systemctl start pi-jukebox.service
# Only if it was installed before the update:
sudo systemctl start pi-jukebox-web.service
```

Music is not deleted or restored by this archive. Extraction overwrites archived
files but does not remove new modules or packages; review release additions
individually. This is a manual rollback, not an atomic release mechanism.
Restore separately backed-up systemd units if changed, then reload systemd.
Verify playback after recovery before attempting another update.

## Separate Music and Mapping Updates

Prefer browser uploads: they refuse overwrites. For bulk audio, preview `music`
mode first; keep a separate audio backup if matching paths might change.
To replace mappings deliberately, stop playback/web writers, back up the Pi file,
then preview and run `mappings` mode. Never replace newer browser assignments
unintentionally with an old computer copy.

Optional VS Code tasks come from `.vscode-template/tasks.json`. Copy or merge
into ignored `.vscode/tasks.json`; use **Tasks: Run Task**. Preview is the default,
and the target defaults to `jukebox-dev`. Remove old tasks using `--delete`.

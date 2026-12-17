# Deploying Updates

Use this guide for an **already-working Pi**. For first installation use
[Setup](SETUP.md); for testing before production use [Development](DEVELOPMENT.md).
No OS reflash or Git checkout on the Pi is needed for an application update.

**Computer** commands run in Linux/WSL, from the repository root. **Pi** commands
run after `ssh jukebox-pi`. The computer's ignored `.deploy.env` holds your
alias and paths; see [local setup](SETUP.md#save-deployment-paths-locally). It
is never transferred to the Pi. Keep real addresses in local SSH config.

## What Deployment Does

| Mode | Uploads | Does not do |
|------|---------|-------------|
| `app` | Python, web HTML/CSS/JS, scripts/services, runtime requirements | Transfer music, mappings, secrets, environments, or delete files |
| `music` | MP3/WAV/OGG/FLAC from local `music/` | Delete remote-only songs; matching names **can be overwritten** |
| `mappings` | Local `mappings.cfg` | Merge browser edits; it **replaces** the file |

After `source .deploy.env`, the SSH alias and development path are defaults.
Use `--path "$JUKEBOX_PI_APP_DIR"` explicitly for production. Command-line options
override the environment. The implicit development path must have a `jukebox-`
suffix and differ from the configured production path. The script does not
source files automatically.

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
source .deploy.env
bash scripts/test.sh
bash scripts/deploy.sh app --path "$JUKEBOX_PI_APP_DIR" --dry-run
```

Review the list: only application files should appear. A preview makes no changes.
Do not proceed if tests or transfer validation fail.

## 2. Back Up and Stop Services

**Pi:** schedule a short outage. Stop writers before making a consistent backup:

```bash
cd "$HOME/jukebox"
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
bash scripts/deploy.sh app --path "$JUKEBOX_PI_APP_DIR"
```

**Expected:** the transfer completes without an rsync error. Existing Pi music,
card assignments, and `.web.env` are untouched. Do not run the `music` or
`mappings` modes for an ordinary code update.

If transfer fails, do not start partially updated code. Restore your backup first.

## 4. Install Changed Dependencies, Then Start

**Pi:** run only the package commands for requirements that changed in this release.
No dependency changes? Skip straight to service startup.

Validate dependency changes in the development Pi environment first. Local
hardware-free tests cannot prove that ARM64 package installation or hardware
playback succeeds.

```bash
cd "$HOME/jukebox"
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

The `.service` files in `scripts/` are **templates**, not installable units.
An app transfer does not alter your installed units. For a deliberate unit change,
back up the installed unit, render new copies using [Setup](SETUP.md#6-test-then-enable-startup),
review paths, install only the unit you intend to change, then reload systemd and
restart that service. Do not reinstall units on every code update.

### Acceptance Checklist

Run these checks after an update. They do not deploy code or regenerate secrets.
The upload/card tests deliberately add test data; reboot and shutdown interrupt
the player. Use a spare card, not an existing assignment you want to preserve.

**Pi:** check the installed services and boot configuration:

```bash
systemctl status pi-jukebox.service pi-shutdown.service pi-jukebox-web.service caddy --no-pager
systemctl is-enabled pi-jukebox.service pi-shutdown.service pi-jukebox-web.service caddy
```

Omit the web service or Caddy only if you intentionally did not install them.
Every listed service should remain `active (running)` and report `enabled`.
Wait 30 seconds and check again; an initial active status is not enough.
To spot restart loops and an unmigrated root-run shutdown unit:

```bash
systemctl show pi-jukebox.service pi-shutdown.service pi-jukebox-web.service \
    -p Id -p User -p WorkingDirectory -p NRestarts
```

The three application units should use your ordinary Pi account and intended
application directory. Check that restart counts do not keep increasing.
`User=root` for shutdown means the [migration](SHUTDOWN_MIGRATION.md) is pending.

For either documented Caddy setup (HTTPS or opted-in HTTP), confirm Python is loopback-only:

```bash
ss -ltn 'sport = :8080'
```

**Expected:** `127.0.0.1:8080`, not a wildcard or LAN address. This checks binding,
not router/firewall security.

| Check | Action | Pass condition |
|-------|--------|----------------|
| HTTPS and web process | Open `https://jukebox.local/health`, using your actual configured name | No certificate warning; response is `{"ok":true}` |
| Authentication | Open the UI in a private browser window, then sign in | Login required; correct password opens the library |
| Existing music | Browse known folders and play a known card | Previously available songs remain and playback works |
| Upload | Create a unique `verification` folder and upload two small songs | Both appear; uploading the same file again refuses replacement |
| RFID and mappings | Start a scan, wait for acknowledgement, then present a spare card and save its assignment | Fresh ID captured and saved; remove and re-present to play |
| Playback | Remove the card, then present it again | Removal stops sound; replacement advances to the next song |
| Persistence | Reboot, reopen the UI, and repeat a card test | Services restart automatically; songs and assignments remain |

`/health` checks the web process only; it does not prove RFID, audio, or GPIO work.
Card assignment changes `mappings.cfg`, not the physical card UID.
For [opted-in trusted-LAN HTTP](LAN_ACCESS.md#optional-http-on-a-trusted-lan),
use the configured `http://` URL for the connection check. Expect an unencrypted
connection and the browser's “Not secure” label, not HTTPS certificate validation.
Follow [Web UI](WEB_UI.md#3-upload-a-song-and-assign-a-card) for scan details and
[HTTPS setup](LAN_ACCESS.md#5-trust-the-local-certificate-on-windows) for CA trust.
If using an SSH tunnel instead, test `http://localhost:8080/health` through it.

Only when earlier checks pass and an interruption is acceptable:

```bash
sudo systemctl reboot
```

SSH disconnects. Reconnect after the Pi returns and repeat the service checks.
Test the physical shutdown button last: it intentionally powers off the Pi.
Restore power before further checks.

If a check fails, do not redeploy blindly. Inspect the affected service's journal:

```bash
sudo journalctl -b -u pi-jukebox.service -u pi-shutdown.service \
    -u pi-jukebox-web.service -u caddy -n 80 --no-pager
free -h
df -h "$HOME/jukebox"
```

Redact addresses and local settings before sharing logs. Never share `.web.env`
or identifying screenshots. Passing these checks is a smoke test, not a complete
security audit or a guarantee against later failures.

## 5. Roll Back If Validation Fails

**Pi:** stop affected services and restore the actual archive from step 2:

```bash
sudo systemctl stop pi-jukebox.service
# Only if installed:
sudo systemctl stop pi-jukebox-web.service
cd "$HOME/jukebox"
# Replace BACKUP_TIMESTAMP with your saved filename.
tar -xzf "$HOME/jukebox-backup-BACKUP_TIMESTAMP.tar.gz" -C "$HOME/jukebox"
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
and each task asks for the target. Enter the development path unless you intend
to update production. Task prompts do not automatically read `.deploy.env`;
check their values against your local configuration. Remove old tasks using
`--delete`.

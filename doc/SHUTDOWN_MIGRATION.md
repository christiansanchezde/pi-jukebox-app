# Migrate the Shutdown Service Safely

Older installations run `pi-shutdown.service` as root using Python files and a
virtual environment in the user's application directory. Anyone who can change
those files could obtain root when that service restarts. A world-writable
application directory makes this worse.

The new unit runs as the Pi user. A separate sudoers rule allows that user to run
only `/usr/bin/systemctl poweroff` without a password. **Existing installed units
and sudoers files are not modified by application deployment.** This migration is
manual so your working player and shutdown button are not changed unexpectedly.

## Before You Begin

- Back up and update application code with [Deployment](DEPLOYMENT.md), including
  `src/shutdown.py` and `scripts/render_services.py`. The new Python script also
  supports the old root-run unit temporarily, so code transfer alone does not
  migrate or harden it.
- Connect as the regular Pi user. Confirm this user already has GPIO access;
  playback uses the same hardware permissions.
- Schedule a short maintenance window. The physical shutdown button is unavailable
  while its listener is stopped. Do not press the button during this procedure.
- Have a working administrator login. Never edit `/etc/sudoers` blindly.

## 1. Review Current State and Render Replacements

**Pi:**

```bash
cd "$HOME/jukebox"
systemctl cat pi-shutdown.service
systemctl status pi-shutdown.service --no-pager
ls -ld "$HOME/jukebox"

UNIT_DIR=$(mktemp -d "$HOME/jukebox-units.XXXXXX")
python3 scripts/render_services.py --output-dir "$UNIT_DIR"
cat "$UNIT_DIR/pi-shutdown.service" "$UNIT_DIR/pi-jukebox-poweroff.sudoers"
```

The rendered unit should use your Pi user and your actual application path.
The rule should contain only that user and `/usr/bin/systemctl poweroff`.
Rendering does not install or restart anything. An installed legacy unit may
still say `User=root` until the following steps are complete.

If the directory permissions show `777`, remove unintended group/other write
access to the top-level directory:

```bash
chmod go-w "$HOME/jukebox"
ls -ld "$HOME/jukebox"
```

This does **not** fix permissions on existing files or subdirectories. Review
ownership and write access separately, especially `src/`, `scripts/`, `.venv/`,
and `.venv-web/`; do not blindly change your music collection. The application
user must retain its required write access to music and mappings.

## 2. Validate and Install the Narrow Poweroff Policy

**Pi:** validate the generated file, and check whether the destination already
exists. If it exists, **stop and review it**; do not overwrite another policy.

```bash
sudo visudo -cf "$UNIT_DIR/pi-jukebox-poweroff.sudoers"
sudo ls -l /etc/sudoers.d/pi-jukebox-poweroff
```

A `No such file or directory` result for the second command means the destination
is absent. Only if syntax is valid and that file is absent, install it:

```bash
sudo install -o root -g root -m 440 "$UNIT_DIR/pi-jukebox-poweroff.sudoers" /etc/sudoers.d/pi-jukebox-poweroff
sudo -k
sudo -n -l /usr/bin/systemctl poweroff
```

The last command checks permission; it **does not shut down the Pi**. It must
succeed before continuing. `sudo -k` clears cached authentication, so a later
administrative command may request your password again.

Run `sudo -l` and review existing permissions privately. This new rule does not
remove any pre-existing broad rule such as `NOPASSWD: ALL`; such a rule can still
allow root access from the application account. Resolve that separately using
`visudo` and a tested administrator account before relying on this protection.

## 3. Replace Only the Shutdown Unit

**Pi:** save the current unit before stopping it:

```bash
OLD_UNIT="$HOME/pi-shutdown.service.before-$(date +%Y%m%d_%H%M%S)"
sudo cp -p /etc/systemd/system/pi-shutdown.service "$OLD_UNIT"
printf 'Saved previous unit: %s\n' "$OLD_UNIT"
sudo systemctl stop pi-shutdown.service
sudo install -m 644 "$UNIT_DIR/pi-shutdown.service" /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl start pi-shutdown.service
systemctl status pi-shutdown.service --no-pager
systemctl show pi-shutdown.service -p User -p WorkingDirectory
journalctl -u pi-shutdown.service -n 30 --no-pager
```

**Expected:** it remains active and reports your regular user, not root. Playback
and the web unit are not restarted. Check for GPIO permission errors in the journal.

To test the physical button, first close work and warn anyone using the jukebox:
**pressing it intentionally powers the Pi off**. Reconnect after reboot and check
that playback and shutdown services are active. In timed mode, the web backend
should remain inactive and disabled at boot; reopen a maintenance window only
when needed. In always-on mode, also check web startup. Automated tests cannot
verify the physical button, sudo policy, or GPIO permissions on your Pi.

## 4. Roll Back if Needed

If the new listener fails, restore the saved unit using its actual filename:

```bash
sudo systemctl stop pi-shutdown.service
sudo install -m 644 "$HOME/pi-shutdown.service.before-BACKUP_TIMESTAMP" /etc/systemd/system/pi-shutdown.service
sudo systemctl daemon-reload
sudo systemctl start pi-shutdown.service
systemctl status pi-shutdown.service --no-pager
```

The old root service remains compatible with the updated shutdown script, but
restoring it also restores the root/writable-code risk. Do not enable LAN access
until the cause is resolved. Review the separately installed sudoers rule with an
administrator; do not remove unrelated sudo rules.

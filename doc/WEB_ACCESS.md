# Temporary Web Access

Use an SSH session to open the installed web UI for a limited maintenance
window. The Pi's playback and shutdown services keep running. Caddy, if used,
also stays running so other sites are not interrupted.

The default window is **15 minutes**. You can choose a whole number from
**1 to 120**. The timer closes the web backend even if you disconnect from SSH;
logging out does **not** close it immediately. Save edits and finish uploads
before the deadline. An upload interrupted at expiry may fail: check the library
after reopening rather than assuming it completed.

This limits how long the application is available, not who can see unencrypted
traffic while it is open. HTTP passwords, cookies, uploads, and responses can
be intercepted or changed by an attacker able to observe the connection.
Prefer an SSH tunnel or HTTPS; use HTTP only on a trusted LAN with network
restrictions. A stopped backend does not close Caddy's ports or invalidate old
browser sessions. Do not expose the service to the internet.

## Where Commands Run

| Command | Where to run it |
|---------|-----------------|
| `bash scripts/deploy.sh app ...` | Computer/WSL, in the local repository |
| `bash scripts/web-access.sh ...` | Pi, after `ssh jukebox-pi` |

The access helper controls **the machine where it runs**; it does not SSH to
the Pi or read the computer's `.deploy.env`. An error saying the web service is
not loaded in WSL does not mean it is missing on the Pi.

You can also control the Pi from your computer through SSH. **Computer/WSL,
repository root:** first configure your ignored `.deploy.env` using
[local setup](SETUP.md#save-deployment-paths-locally). Each example sources
this trusted file before using its SSH host and production application path.
Stop if sourcing fails or either value is empty. These are alternatives,
not commands to run together.

Read-only status:

```bash
source .deploy.env &&
ssh "$JUKEBOX_SSH_HOST" \
  "cd '$JUKEBOX_PI_APP_DIR' && bash scripts/web-access.sh status"
```

Open a window; interactive SSH permits sudo authentication:

```bash
source .deploy.env &&
ssh -t "$JUKEBOX_SSH_HOST" \
  "cd '$JUKEBOX_PI_APP_DIR' && bash scripts/web-access.sh open 15 --health-host \"\$(hostname).local\""
```

Finish early:

```bash
source .deploy.env &&
ssh -t "$JUKEBOX_SSH_HOST" \
  "cd '$JUKEBOX_PI_APP_DIR' && bash scripts/web-access.sh close"
```

The SSH host and application path expand on your computer. The escaped
`\$(hostname)` expands on the Pi, not WSL. Select manual mode first as
explained below, and use the health host allowed by your configuration.
The [OpenSSH manual](https://man.openbsd.org/ssh) explains interactive `-t`.

You do not need `source .venv-web/bin/activate` for installed-service commands.
The service starts the Pi's Python environment and `start-web.sh` loads the
Pi's private `.web.env`. Never copy or source that file on your computer.
The computer's `.deploy.env` selects a destination; it does not configure
SSH keys or change the Pi's web credentials.

## Before You Start

- The Pi must have the updated application, the installed
  `pi-jukebox-web.service`, and its existing private `.web.env`. Do not run
  secret generation again on a working installation.
- If an older shutdown service runs as root, follow
  [Shutdown migration](SHUTDOWN_MIGRATION.md) before exposing the web UI to
  the LAN. Also review existing broad passwordless sudo permissions.
- The helper uses `curl` for a local health check. If `command -v curl` prints
  nothing on the Pi, install it with `sudo apt-get update && sudo apt-get install -y curl`.
- For an existing Pi, follow [Deployment](DEPLOYMENT.md) to back up, stop
  affected services, preview and transfer application files, and restart
  playback. `app` deployment transfers the helper but does not replace music,
  mappings, folder metadata, or web credentials. Stop if any step fails.
- If using Caddy for direct LAN access, keep Python bound to the Pi's
  `127.0.0.1:8080`. You can complete [LAN access](LAN_ACCESS.md) after the
  initial loopback test below.
- Connect as your regular Pi account with `ssh jukebox-pi`. Run the helper as
  that user, **not** `sudo bash`: it asks for sudo when needed. Do not add a
  broad passwordless sudo rule.

## Try a Short Window

**Pi — after connecting over SSH:**

```bash
cd "$HOME/jukebox"
bash scripts/web-access.sh manual
```

For a custom installation, use the Pi application directory recorded in your
computer's `.deploy.env` instead of `$HOME/jukebox`. Do not source the computer's
file in the Pi session.

This deliberately disables web startup at boot and closes the web service.
It does not disable playback or stop Caddy. Expect a successful completion; if
it fails, stop and check the troubleshooting section. You only need to select
manual mode once unless you later re-enable automatic startup.

Open a one-minute test window:

```bash
WEB_HEALTH_HOST="$(hostname).local"
bash scripts/web-access.sh open 1 --health-host "$WEB_HEALTH_HOST"
```

This uses the Pi's usual `.local` name for the health-check `Host` header.
It must appear in your existing `JUKEBOX_WEB_ALLOWED_HOSTS` configuration.
If you configured another name, replace the variable's value with that name;
for a loopback-only setup that allows `localhost`, use `WEB_HEALTH_HOST=localhost`.
Do not regenerate your password or change the allowlist just to run this check.
The helper still connects to `127.0.0.1`, not through your Wi-Fi network.

Check that it is open and that the local backend responds:

```bash
bash scripts/web-access.sh status
curl -q --noproxy '*' -i --connect-timeout 5 --max-time 10 \
  -H "Host: $WEB_HEALTH_HOST" http://127.0.0.1:8080/health
```

**Expected:** the web service is active and `/health` returns HTTP `200` with
`{"ok":true}`. If using Caddy, also open the hostname configured for your Pi
from Windows, for example `http://jukebox.local/health`. A hostname is only
an example until it resolves and matches your configuration. Stop if the Pi
check fails; `/health` verifies only the web process, not RFID or audio.

Now wait for expiry:

```bash
sleep 70
bash scripts/web-access.sh status
systemctl is-active pi-jukebox-web.service
```

**Expected:** the window is closed and the web service is inactive. The final
command returns a nonzero status for an inactive service; that is normal here.
If Caddy remains active, a fresh browser request can return **502** because its
backend is stopped. A page already displayed or audio already received may
remain in the browser; that does not mean the backend is still open.

## Use and Close a Normal Window

**Pi:**

```bash
WEB_HEALTH_HOST="$(hostname).local"
bash scripts/web-access.sh open 15 --health-host "$WEB_HEALTH_HOST"
```

Use the same configured health host you verified above, including when opening
a new SSH session.

From Windows, open your configured address and sign in. Use the library, then
finish early with:

```bash
bash scripts/web-access.sh close
```

Run `bash scripts/web-access.sh status` to confirm closure. A second `open`
while a window is active is not an extension; close the current window first.
After a reboot, manual mode leaves the backend closed; open a new window when
needed. The web password and `.web.env` stay unchanged.

## If a Check Fails

- **Helper missing:** check the application transfer completed and the file is
  present under `$HOME/jukebox/scripts/`; do not recreate web secrets.
- **Service not installed or failed:** follow [Web UI service installation](WEB_UI.md#4-enable-automatic-startup).
  Inspect the error and `journalctl -u pi-jukebox-web.service -n 50 --no-pager`.
- **Loopback health check fails with custom settings:** the helper checks port
  8080 with host `localhost` by default. If your web service uses a different
  port or allowed host, use `open 15 --health-host YOUR_HOST --health-port YOUR_PORT`.
  The health check still connects only to loopback; use your configured values.
- **Window did not close or web remains active:** stop using the browser and
  run `bash scripts/web-access.sh close` again. If it fails, request an emergency
  stop with `sudo systemctl stop pi-jukebox-web.service` and check
  `systemctl status pi-jukebox-web.service --no-pager` and the journal. Confirm
  it is inactive and remains so; do not reopen it or rely on the timer until the
  issue is resolved.
- **Pi health succeeds but Windows cannot connect:** check the configured LAN
  name, Caddy status, network/firewall, and [LAN troubleshooting](LAN_ACCESS.md#6-test-and-use).
  Intermittent connectivity requires repeated checks, not a single successful ping.

Never share private configuration, real network settings, or unsanitized logs.

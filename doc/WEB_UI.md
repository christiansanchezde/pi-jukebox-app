# Music Library Web UI

The optional browser service lets you browse music folders, upload songs, read
RFID IDs, and edit card assignments. It runs separately from playback and never
opens GPIO/SPI devices. Choose an SSH tunnel or configure HTTPS once for direct
access from your Windows computer.

**Computer** means Linux/WSL in the repository. **Pi** means your SSH session.
On the Pi, commands assume `$HOME/jukebox`; adjust if you installed elsewhere.
The computer's `.deploy.env` is not transferred to the Pi.

**Already using the web UI?** Do not repeat secret generation or reinstall
working environments. Go to [automatic startup](#4-enable-automatic-startup)
if it is not enabled, or directly to [LAN access](LAN_ACCESS.md) if it is.

## 1. Install the Web Files Once

If these files are not on the Pi, follow [Deployment](DEPLOYMENT.md) to back up,
stop affected services, and upload `app` mode. For a new board, finish [Setup](SETUP.md)
first. Do not transfer mappings just to enable the web UI.

**Pi:**

```bash
cd "$HOME/jukebox"
python3 -m venv .venv-web
.venv-web/bin/python -m pip install -r requirements_web.txt
.venv-web/bin/python -m pip check
.venv-web/bin/python scripts/configure_web.py
bash scripts/start-web.sh
```

Choose a unique password of at least 12 characters. Configuration creation writes
private `.web.env` with mode `600` and refuses to replace existing secrets.
Keep this terminal open. Use small test uploads until the bounded service below
is installed. Playback can keep running: the web server does not access the
reader directly. Do not run a second playback process.

**Expected:** the web server listens on **the Pi's** `127.0.0.1:8080`. This is
intentionally not a direct LAN address. Keep passwords and settings out of Git.

## 2. Open It Securely on Your Computer

**Computer ? a second terminal:**

```bash
ssh -o ExitOnForwardFailure=yes -N -L 127.0.0.1:8080:127.0.0.1:8080 jukebox-pi
```

**Nothing printed is normal:** `-N` keeps a tunnel open without opening a shell.
Leave it running and open `http://localhost:8080` in your computer's browser.
Sign in with your web password. SSH encrypts traffic between computer and Pi.
Press Ctrl+C in this terminal to close the tunnel.

If local port 8080 is busy, use `-L 127.0.0.1:8081:127.0.0.1:8080` and browse
`http://localhost:8081`. This does not change the Pi's listening port.

## 3. Upload a Song and Assign a Card

1. Select **New folder**, e.g. `Bedtime stories`.
2. Open that folder, select **Upload songs**, and choose audio from your device.
3. Confirm the filenames appear in the library.
4. Ensure the updated playback service is running, then choose **Start 30-second scan**.
5. Wait for reader acknowledgement; remove any existing card and present the card again.
6. Choose **Use captured ID**, select the folder, and **Save assignment**.

Playback alone owns the reader. Old playback code cannot publish reader status:
restart the updated `pi-jukebox.service` during your update window if needed.
Never run `read_tags.py` alongside playback.

- Supported uploads: MP3, WAV, OGG, FLAC; 64 MiB/file, at most 25 files, 128 MiB/request
  including multipart overhead. Start with smaller batches on a Pi 3B.
- Existing songs cannot be overwritten. Rename a conflicting new file. No song-delete
  endpoint exists. Filenames are sanitized, so spaces may become underscores.
- An assignment changes `mappings.cfg`, **not a card's physical UID**. Scanning alone
  does not save it. Removing an assignment does not remove songs.
- `DEFAULT` is the fallback folder. Valid edits apply on the next card presentation,
  without interrupting a song already playing.
- Capture suppresses playback until card removal. Stale/offline reader status does
  not mean ?no card.?

Assignments saved in the browser stay on the Pi. Uploading a separate local
`mappings.cfg` later would replace them.

## 4. Enable Automatic Startup

**Pi:** stop the foreground web server with Ctrl+C. If the service is already
installed, do not reinstall it merely to enable it. Check first:

```bash
systemctl status pi-jukebox-web.service --no-pager
```

If the unit is **not loaded**, render and inspect it as the ordinary Pi user:

```bash
cd "$HOME/jukebox"
UNIT_DIR=$(mktemp -d "$HOME/jukebox-units.XXXXXX")
python3 scripts/render_services.py --output-dir "$UNIT_DIR"
cat "$UNIT_DIR/pi-jukebox-web.service"
sudo install -m 644 "$UNIT_DIR/pi-jukebox-web.service" /etc/systemd/system/
sudo systemctl daemon-reload
```

Then, whether newly installed or already present:

```bash
sudo systemctl enable --now pi-jukebox-web.service
systemctl status pi-jukebox-web.service --no-pager
journalctl -u pi-jukebox-web.service -n 50 --no-pager
```

**Expected:** `active (running)`, still active after a few seconds, and login works
through the tunnel. The web unit runs unprivileged, bounds temporary upload storage
to 320 MiB RAM, limits memory to 384 MiB, and disables swap for this process.
Concurrent large requests may exhaust those limits; retry smaller batches. Validate
these protections on your hardware before relying on them.

The size limits are ceilings, **not memory preallocated at startup**. Actual RAM
usage varies; measure it on your Pi instead of assuming a number:

```bash
systemctl status pi-jukebox-web.service --no-pager
free -h
```

Look for `Memory:` while idle and during a small upload. Caddy, if installed for
HTTPS, is a second always-running process; check `systemctl status caddy --no-pager`
too. The limits apply to the systemd web service, not a foreground test process.

Later code updates use [Deployment](DEPLOYMENT.md), not repeated secret generation
or service installation. `Unit ... not loaded` means the unit has not been installed.

## 5. Troubleshooting

| Symptom | What to do |
|---------|------------|
| Tunnel appears idle | Normal; open the browser while it stays running |
| Address already in use | Use local tunnel port 8081 as shown above |
| Browser cannot connect | Check SSH tunnel and web service status/logs |
| Startup rejects `.web.env` | Check owner and `600` permissions; do not print its contents publicly |
| Reader unavailable | Start updated playback; check SPI and that no other process owns the reader |
| Upload conflicts | Rename the new song; existing songs are intentionally protected |
| Upload fails/restarts service | Try smaller batches; check free space and web logs |
| Invalid host / rejected request | Match the browser hostname to the configured allowed hosts |

For WSL preview use a clone in the Linux filesystem, not a Windows mount without
permission metadata. See [Development](DEVELOPMENT.md).

## 6. Direct HTTPS on Your Local Network

Once configured, open the Pi's HTTPS hostname directly in Windows: no SSH tunnel
or development checkout is needed for daily use. Follow the step-by-step
[Windows LAN access guide](LAN_ACCESS.md) for hostname resolution, Caddy, certificate
trust, testing, and rollback. The same approach can be used by an iPad, but each
device needs to trust the local certificate authority separately.

For access from trusted home PCs without installing certificates, the guide also
documents [explicitly opted-in HTTP](LAN_ACCESS.md#optional-http-on-a-trusted-lan)
through Caddy, with Python still bound to loopback.
Direct HTTP transmits your password, session cookies, and uploads in plaintext.
A Wi-Fi password and web login do not provide end-to-end encryption; prefer HTTPS
or the SSH tunnel.
Never forward the web service through your router to the public internet.

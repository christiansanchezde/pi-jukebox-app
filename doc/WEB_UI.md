# Music Library Web UI

The optional browser service lets you browse music folders, upload songs, read
RFID IDs, and edit card assignments. It runs separately from playback and never
opens GPIO/SPI devices. Start with an encrypted SSH tunnel; add HTTPS for iPad access.

**Computer** means Linux/WSL in the repository. **Pi** means your SSH session.
Examples use `chris` and `/home/chris/jukebox`; adjust your account and service paths.

## 1. Install the Web Files Once

If these files are not on the Pi, follow [Deployment](DEPLOYMENT.md) to back up,
stop affected services, and upload `app` mode. For a new board, finish [Setup](SETUP.md)
first. Do not transfer mappings just to enable the web UI.

**Pi:**

```bash
cd /home/chris/jukebox
python3 -m venv .venv-web
.venv-web/bin/python -m pip install -r requirements_web.txt
.venv-web/bin/python -m pip check
.venv-web/bin/python scripts/configure_web.py
bash scripts/start-web.sh
```

Choose a unique password of at least 12 characters. Configuration creation writes
private `.web.env` with mode `600` and refuses to replace existing secrets.
Keep this terminal open. Use small test uploads until the bounded service below
is installed. Stop foreground playback if it already owns the reader; do not
run a second playback process.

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

**Pi:** stop the foreground web server with Ctrl+C. Templates assume `chris`
and `/home/chris/jukebox`; edit the web unit's `User` and paths first if different.

```bash
cd /home/chris/jukebox
sudo install -m 644 scripts/pi-jukebox-web.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now pi-jukebox-web.service
systemctl status pi-jukebox-web.service --no-pager
journalctl -u pi-jukebox-web.service -n 50 --no-pager
```

**Expected:** `active (running)`, still active after a few seconds, and login works
through the tunnel. The web unit runs unprivileged, bounds temporary upload storage
to 320 MiB RAM, limits memory to 384 MiB, and disables swap for this process.
Concurrent large requests may exhaust those limits; retry smaller batches. Validate
these protections on your hardware before relying on them.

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

## 6. Optional HTTPS for Computers and iPads

An iPad cannot use your computer's `localhost` tunnel URL. Use Caddy for encrypted
LAN access; Python stays on loopback. Choose a hostname resolvable by **every**
client, or a stable LAN address. Do not expose the service through router port forwarding.

**Pi:**

```bash
sudo apt-get install -y caddy
cd /home/chris/jukebox
nano .web.env
```

Keep your existing password hash/session secret. Set these non-secret options,
using your actual hostname locally instead of the example `jukebox.local`:

```bash
JUKEBOX_WEB_BIND=127.0.0.1
JUKEBOX_WEB_ALLOWED_HOSTS=localhost,127.0.0.1,jukebox.local
JUKEBOX_WEB_SECURE_COOKIE=1
JUKEBOX_WEB_TRUST_PROXY=1
JUKEBOX_WEB_ALLOW_HTTP_LAN=0
```

Merge [Caddyfile.example](Caddyfile.example) into `/etc/caddy/Caddyfile`; use the
same hostname/address there. The example does not create DNS/mDNS records.

```bash
sudo caddy validate --config /etc/caddy/Caddyfile
sudo systemctl restart pi-jukebox-web.service
sudo systemctl restart caddy
```

### Trust the Public Certificate

Caddy's `tls internal` uses a local certificate authority. Each client must trust
its **public root certificate**; never distribute `root.key` or another private key.
On the Pi, locate the public certificate:

```bash
sudo find /var/lib/caddy -type f -name root.crt
```

Copy that file to your home folder so it can be downloaded over SSH. A common path
is shown below; replace it with the path returned by `find` if different:

```bash
sudo install -m 644 /var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt \
    "$HOME/jukebox-root.crt"
```

**Computer:** download this public certificate only:

```bash
scp jukebox-pi:/home/chris/jukebox-root.crt ./jukebox-root.crt
```

Import it into the trusted-root store used by your computer/browser. Transfer the
public certificate securely to the iPad, install its profile, then enable full trust
under **Settings > General > About > Certificate Trust Settings**, following
[Apple's instructions](https://support.apple.com/en-us/102390).

Open `https://jukebox.local` (or your configured address) on each client.
**Expected:** no certificate warning and successful login. Never permanently
bypass warnings. In HTTPS mode, use this HTTPS URL: secure cookies do not work
through the original plain-HTTP tunnel URL.

For other certificate options, see [Caddy's HTTPS guide](https://caddyserver.com/docs/automatic-https).
Direct LAN HTTP requires explicit insecure opt-in and is not the recommended setup.
Redact addresses, filenames, settings, and image metadata before sharing screenshots.

# Music Library Web UI

The optional, password-protected web UI is for caregivers to organize songs and
listening cards. It runs separately from playback and never opens GPIO/SPI
devices. The player can keep running while you use it.

**Computer** means Linux/WSL in the repository. **Pi** means your SSH session;
Pi commands assume `$HOME/jukebox`. The computer's `.deploy.env` is not
transferred. If the web UI already works, do not regenerate secrets or repeat
installation: see [temporary access](WEB_ACCESS.md) or [LAN access](LAN_ACCESS.md).

## 1. Install the Web Files Once

For a new board, finish [Setup](SETUP.md) first. If the web files are missing
from an existing Pi, use [Deployment](DEPLOYMENT.md) to back up and upload
application files. Do not transfer mappings just to install the web UI.

**Pi:**

```bash
cd "$HOME/jukebox"
python3 -m venv .venv-web
.venv-web/bin/python -m pip install -r requirements_web.txt
.venv-web/bin/python -m pip check
```

**Expected:** `No broken requirements found.` Stop if installation fails.
Create configuration only if `.web.env` does not already exist:

```bash
.venv-web/bin/python scripts/configure_web.py
```

Choose a unique password of at least 12 characters. The script creates a private
`.web.env` and refuses to replace existing secrets. If it already exists, leave
it unchanged. Do not share its contents.

Test the server in this terminal:

```bash
bash scripts/start-web.sh
```

**Expected:** the server stays running and listens on **the Pi's**
`127.0.0.1:8080`, not directly on the LAN. Leave this terminal open and use a
second terminal for the next step. Use small test uploads; the service limits
in step 4 do not apply to this foreground process.

## 2. Open It Securely on Your Computer

**Computer — a second terminal:**

```bash
ssh -o ExitOnForwardFailure=yes -N -L 127.0.0.1:8080:127.0.0.1:8080 jukebox-pi
```

Nothing printed is normal: the command keeps a tunnel open. In your computer's
browser, open `http://localhost:8080` and sign in with your web password. SSH
encrypts traffic between the computer and Pi. Press Ctrl+C in this terminal to
close the tunnel.

If local port 8080 is busy, use `-L 127.0.0.1:8081:127.0.0.1:8080` instead
and open `http://localhost:8081`. The Pi port does not change.
If the site fails, check the foreground server and SSH error before continuing.

## 3. Upload a Song and Assign a Card

1. In **Music library**, create or select a folder, then upload a few small songs.
   Confirm their filenames appear. Existing songs are not overwritten.
2. Optionally edit the folder's title and description to make its contents easier
   to recognize. The directory name, for example `001`, stays unchanged.
3. In **Listening cards**, start a scan. Wait for reader acknowledgement, remove
   any existing card, and present the card again.
4. Use the captured ID, choose a folder, and save the assignment. Then remove
   and re-present the card to test playback on the Pi.

The scan reads a card's ID; it does not change its physical UID or save an
assignment by itself. `DEFAULT` is the fallback for unknown cards. Mapping edits
apply on the next card presentation without interrupting a song already playing.
Capture suppresses playback until card removal. Stale/offline reader status does
not mean “no card.”

Playback alone owns the reader. Start the updated playback service for scan
support; never run `read_tags.py` alongside playback.

### Folder Details and Song Previews

Folder titles (up to 80 characters) and descriptions (up to 1000 characters)
are optional plain text. They are stored on the Pi in the ignored
`.library-metadata.json`, keyed by the existing folder name. An untitled folder
continues to display its name. Editing details does **not** rename folders, move
songs, or alter assignments. Keep metadata and its lock/backup private; back it
up as described in [Deployment](DEPLOYMENT.md#2-back-up-and-stop-services).

After signing in, use **Play on this computer** to listen through your browser
and computer speakers, not the Pi's speakers. Use the player controls to pause or seek.
The browser fetches audio only when requested; some browsers cannot play every
format. If a preview fails, try a supported format or another browser. A preview
does not change RFID playback or its track history.

Uploads support MP3, WAV, OGG, and FLAC: up to 64 MiB per file, 25 files and
128 MiB per request including multipart overhead. Try smaller batches on a Pi
3B. Filenames are sanitized, so spaces may become underscores. There is no
song-delete endpoint. Assignments saved here stay on the Pi; uploading another
`mappings.cfg` later explicitly replaces them.

## 4. Enable Automatic Startup

Stop the foreground web server with Ctrl+C. Install its service if necessary;
you can then choose timed or automatic startup.

**Pi:**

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

Review the rendered user and path before installing. Stop if a command fails.
An app transfer does not automatically update an installed unit.

**Choose one mode:**

- **Timed access:** follow [Temporary web access](WEB_ACCESS.md). This disables
  web startup at boot and opens the service only for a bounded window.
- **Always on:** run the commands below if you prefer the UI available after
  every reboot.

```bash
sudo systemctl enable --now pi-jukebox-web.service
systemctl status pi-jukebox-web.service --no-pager
```

For always-on mode, expect `active (running)` after a few seconds and a working
login through the tunnel. Check logs with
`journalctl -u pi-jukebox-web.service -n 50 --no-pager` if it fails.

The web service runs unprivileged, limits RAM-backed temporary upload storage to
320 MiB, caps memory at 384 MiB, and disables swap for that process. These are
ceilings, not preallocated memory. Large concurrent uploads may require smaller
batches. Measure real usage on your Pi, including Caddy if installed:

```bash
systemctl status pi-jukebox-web.service caddy --no-pager
free -h
```

## 5. Troubleshooting

| Symptom | First check |
|---------|-------------|
| Tunnel appears idle | Normal; keep it open while using the browser |
| Browser cannot connect | Check the SSH tunnel and whether the web service is open |
| Startup rejects `.web.env` | Check owner and mode `600`; never publish its contents |
| Reader unavailable | Check playback service, SPI, and that no other process owns the reader |
| Folder details changed elsewhere | Refresh and review the latest values before saving |
| Folder details unavailable | Back up `.library-metadata.json` privately; inspect and repair it before editing |
| Upload conflicts | Rename the new song; existing songs are protected |
| Preview fails | Try another supported browser/format and check web logs |
| Invalid host | Match the browser hostname to the configured allowed hosts |

For WSL preview, use a clone in the Linux filesystem, not a Windows mount
without permission metadata. See [Development](DEVELOPMENT.md).

## 6. Direct HTTPS on Your Local Network

[LAN access](LAN_ACCESS.md) explains Windows name resolution, Caddy, certificate
trust, and testing. Each HTTPS client needs to trust the Pi's local certificate
authority. The guide also describes [trusted-LAN HTTP](LAN_ACCESS.md#optional-http-on-a-trusted-lan)
when avoiding certificate installation is more important than encryption.

HTTP exposes passwords, session cookies, and uploads to interception and
alteration. Temporary access limits the exposure window, but does not encrypt
traffic. Use it only on a trusted LAN; never forward the service to the internet.

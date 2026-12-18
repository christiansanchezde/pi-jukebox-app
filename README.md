# Pi Jukebox

[![Tests and secret scan](https://github.com/christiansanchezde/pi-jukebox-app/actions/workflows/ci.yml/badge.svg)](https://github.com/christiansanchezde/pi-jukebox-app/actions/workflows/ci.yml)
[![Python CI: 3.10 and 3.13](https://img.shields.io/badge/Python%20CI-3.10%20%7C%203.13-blue)](doc/DEVELOPMENT.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-green)](LICENSE)

A screen-free music player for children: present an RFID card to play a folder,
remove it to stop, and present it again to play the next track. An optional,
password-protected web UI lets a caregiver manage music and card assignments.

## Web UI Preview

**Music library:** browse numbered folders by their friendly titles, upload
songs, and preview audio on your computer without interrupting the Pi's player.

![Jukebox web interface showing example folders and songs](doc/img/web-ui-preview.png)

<details>
<summary>Preview the listening-card interface</summary>

Read a card ID, choose its music folder, and save the assignment. Friendly
folder titles help you choose without changing folder names or physical card IDs.

![Listening-card interface showing example IDs and folder assignments](doc/img/web-ui-cards-preview.png)

</details>

*Both previews use synthetic data, not a personal music library or real card IDs.*

## Get Started

| Your goal | Guide |
|-----------|-------|
| Build a new jukebox and install the player | [First-time setup](doc/SETUP.md) |
| Learn about wiring and components | [Architecture and wiring](doc/ARCHITECTURE.md) |
| Manage songs and listening cards | [Web UI](doc/WEB_UI.md) |
| Open the UI securely from a computer | [SSH tunnel](doc/WEB_UI.md#2-open-it-securely-on-your-computer) or [LAN access](doc/LAN_ACCESS.md) |
| Open the web UI only when needed | [Temporary web access](doc/WEB_ACCESS.md) |
| Update an existing Pi or roll back | [Deployment and acceptance checklist](doc/DEPLOYMENT.md) |
| Develop locally and test on a Pi | [Development](doc/DEVELOPMENT.md) |
| Migrate an older root-run shutdown service | [Shutdown migration](doc/SHUTDOWN_MIGRATION.md) |

Start with **First-time setup** for a new SD card. If your Pi already works,
do not reflash it or regenerate web secrets: use **Deployment** for code updates.
The guides label commands by where they run and include checks before proceeding.

## Quick Launch: 15-Minute Web UI

For an **already installed web service** with configured
[LAN access](doc/LAN_ACCESS.md). Run these commands from the repository root
on your **Linux computer or Windows WSL**, not on the Pi.

First configure your computer's ignored `.deploy.env` using
[local setup](doc/SETUP.md#save-deployment-paths-locally). Each command below
sources that trusted file to select `JUKEBOX_SSH_HOST` and `JUKEBOX_PI_APP_DIR`.
Keep your actual account, host, and paths there, not in public documentation.
Stop if sourcing fails or either setting is empty.

**Once**, select manual mode on the Pi through SSH:

```bash
source .deploy.env &&
ssh -t "$JUKEBOX_SSH_HOST" \
  "cd '$JUKEBOX_PI_APP_DIR' && bash scripts/web-access.sh manual"
```

This stops the web backend and disables its startup at boot; playback is unchanged.
If already in manual mode, skip this step.

**Each time**, load your settings and open a window:

```bash
source .deploy.env &&
ssh -t "$JUKEBOX_SSH_HOST" \
  "cd '$JUKEBOX_PI_APP_DIR' && bash scripts/web-access.sh open 15 --health-host \"\$(hostname).local\""
```

- Enter your Pi account's sudo password if prompted. Wait for **Web health check passed**.
- Open your configured LAN address, for example `http://jukebox.local` for
  opted-in HTTP or `https://jukebox.local` for HTTPS, and sign in.
- The host and application path come from your computer's `.deploy.env`.
  The escaped `\$(hostname)` runs on the Pi; its `.local` name must be allowed
  by the web configuration. Use your configured name if different.
- The backend stops automatically after the timed window, with additional
  startup/shutdown time possible. Logging out of SSH does **not** close it early.

No Python environment activation is needed. The installed service uses the
Pi's `.venv-web` and loads its private `.web.env`; do not source that file on
your computer.

Save edits and finish uploads before expiry. To close early from your computer:

```bash
source .deploy.env &&
ssh -t "$JUKEBOX_SSH_HOST" \
  "cd '$JUKEBOX_PI_APP_DIR' && bash scripts/web-access.sh close"
```

Playback and Caddy stay running. HTTP remains unencrypted. See
[Temporary web access](doc/WEB_ACCESS.md) for status checks and troubleshooting.

## Platform

The target is **Raspberry Pi OS Lite 64-bit, Debian 13 / Trixie, ARM64, and
Python 3.13**; the reference board is a Pi 3B. A reader, LEDs, shutdown button, speakers,
microSD card, and suitable power supply are needed; see the wiring guide.
Validate OS and dependency upgrades before applying them to a working player.
See the [finished jukebox](doc/img/Jukebox.jpg) and [printable case files](doc/case).

## Clone and Test

On a **Linux computer or Windows WSL**:

```bash
git clone https://github.com/christiansanchezde/pi-jukebox-app.git
cd pi-jukebox-app
```

Follow [Development](doc/DEVELOPMENT.md) to install test dependencies, then run:

```bash
bash scripts/test.sh
```

CI runs the hardware-free tests on Python 3.10 and 3.13 and scans for secrets.
RFID, GPIO, speakers, browser playback, and actual Pi deployment still require
manual testing. A status badge reflects the workflow result, not a security audit.

## Music and Privacy

A fresh clone contains no music or personal settings. Songs live in `music/`;
for example, card mapping `A1B2C3D4=001` points to `music/001/`. Optional folder
titles and descriptions do not change the folder name or card mapping.

An application deployment does **not** delete music or replace mappings,
folder metadata, or credentials. Music and mappings have separate, explicit
transfer modes; matching music can be overwritten and a mapping transfer
replaces the destination file. See [Deployment](doc/DEPLOYMENT.md).

An SSH tunnel or HTTPS protects web traffic. Optional trusted-LAN HTTP is
unencrypted: passwords, session cookies, and uploads can be intercepted or
altered. A temporary [maintenance window](doc/WEB_ACCESS.md) reduces exposure
time, but does not encrypt HTTP. Do not expose the service to the internet.

Keep credentials, audio, personal configuration, and identifying screenshots out
of Git; see [Security and sharing](doc/SECURITY.md).

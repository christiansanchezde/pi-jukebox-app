# First-Time Setup

Use this guide for a **new SD card**. If your Pi already works, go directly to
[Deployment](DEPLOYMENT.md); do not reflash it.

**Where to type:** **Computer** means a Linux/WSL terminal in the repository;
**Pi** means the terminal opened by `ssh jukebox-pi`. The examples use account
`chris`, alias `jukebox-pi`, and folder `/home/chris/jukebox`. These are example
values: use your account consistently in paths and service files.

## 1. Flash and Wire the Pi

1. Back up any existing SD card. Flashing erases the selected card.
2. In [Raspberry Pi Imager](https://www.raspberrypi.com/software/), choose your
   model and **Raspberry Pi OS Lite (64-bit), Debian 13 / Trixie**. Check the OS
   description; do not substitute a newer major version without testing.
3. Customize the image: hostname `jukebox`, your user/password, Wi-Fi if needed,
   and SSH. Choose a strong password or provision your public SSH key.
4. With power disconnected, follow the [wiring table](ARCHITECTURE.md).
   The MFRC522 uses **3.3 V**, not 5 V; LEDs need current-limiting resistors.
5. Boot and find the board's address in your router. `jukebox.local` may work
   on networks with mDNS support.

## 2. Prepare Your Computer

**Computer ? Ubuntu/Debian or WSL:**

```bash
sudo apt-get update
sudo apt-get install -y git openssh-client rsync python3 python3-venv
git clone https://github.com/christiansanchezde/pi-jukebox-app.git
cd pi-jukebox-app
```

If already cloned, just open that folder. On Windows, use VS Code's WSL extension
and **WSL: Reopen Folder in WSL**. Do not mix Windows and WSL SSH keys.

### Make an SSH shortcut

**Computer:** create a key only if this filename does not already exist. Choose
its passphrase when prompted; never overwrite an existing private key.

```bash
mkdir -p ~/.ssh
chmod 700 ~/.ssh
ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519_jukebox
ssh-copy-id -i ~/.ssh/id_ed25519_jukebox.pub chris@jukebox.local
nano ~/.ssh/config
```

Add this block to the local config, preserving any existing entries:

```sshconfig
Host jukebox-pi
    HostName jukebox.local
    User chris
    IdentityFile ~/.ssh/id_ed25519_jukebox
    IdentitiesOnly yes
```

If `.local` does not resolve, replace `HostName` and the `ssh-copy-id` destination
with the board's address **locally**, never in this repository. Verify the Pi's
host-key fingerprint through a trusted source before accepting first contact.

```bash
chmod 600 ~/.ssh/config
ssh -o PreferredAuthentications=publickey -o PasswordAuthentication=no jukebox-pi
```

**Expected:** a Pi shell prompt. A key passphrase prompt is normal; a request for
the Pi account password means key login still needs attention.

## 3. Prepare the Pi Runtime

**Pi:**

```bash
cat /etc/os-release
uname -m
python3 --version
sudo apt-get update
sudo apt-get install -y rsync vlc python3-venv python3-dev build-essential liblgpio-dev
sudo raspi-config
```

Expect Debian 13/Trixie, `aarch64`, and Python 3.13.x. In `raspi-config`, enable
**Interface Options > SPI** and choose your audio output. Reboot if requested,
then reconnect from your computer.

```bash
id
ls -l /dev/spidev* /dev/gpiochip*
```

The application user needs access to audio, SPI, and GPIO devices. If necessary,
add it to the corresponding `audio`, `spi`, or `gpio` groups and log in again.
Do not use `chmod -R 777` or run playback as root to bypass permissions.

## 4. Install Application Files

**Computer ? preview first, then upload:**

```bash
bash scripts/deploy.sh app --host jukebox-pi --path /home/chris/jukebox --dry-run
bash scripts/deploy.sh app --host jukebox-pi --path /home/chris/jukebox
```

The real transfer creates the target; a preview does not. Only application files
are uploaded. No music, mappings, credentials, or virtual environments are transferred.

**Pi ? create its own Python environment:**

```bash
cd /home/chris/jukebox
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
```

**Expected:** `No broken requirements found.` Do not copy your computer's
virtual environment to the Pi: it uses a different CPU architecture.

## 5. Add a Song and a Card

**Computer:** put your own audio in `music/001/` and optional fallback audio in
`music/default/`. This folder is ignored by Git. Transfer it separately:

```bash
mkdir -p music/001 music/default
# Copy your audio into these folders before running the transfer.
bash scripts/deploy.sh music --host jukebox-pi --path /home/chris/jukebox --dry-run
bash scripts/deploy.sh music --host jukebox-pi --path /home/chris/jukebox
```

**Pi:** before playback runs, scan a card and note its hexadecimal ID:

```bash
cd /home/chris/jukebox
.venv/bin/python src/read_tags.py
```

Press Ctrl+C after reading it. Never run this diagnostic alongside playback.

**Computer:** initialize your ignored mapping file **only if it does not exist**:

```bash
cp -n examples/mappings.cfg.example mappings.cfg
nano mappings.cfg
```

Replace the synthetic ID with your card's ID:

```ini
# Example only: UID = folder inside music/
A1B2C3D4=001
DEFAULT=default
```

```bash
bash scripts/deploy.sh mappings --host jukebox-pi --path /home/chris/jukebox --dry-run
bash scripts/deploy.sh mappings --host jukebox-pi --path /home/chris/jukebox
```

This explicit transfer replaces Pi assignments. For future changes you can use
[the web UI](WEB_UI.md) instead; do not overwrite its edits with an old local file.

## 6. Test, Then Enable Startup

**Pi:**

```bash
cd /home/chris/jukebox
bash scripts/start.sh
```

Test a known card, removal, and replacement to advance tracks. Press Ctrl+C.
If something fails, fix it before enabling startup.

Service templates use `chris` and `/home/chris/jukebox`. If you used another user,
open each template in `nano` and replace those example paths. Set the playback
service's `User` to your account; **keep shutdown's `User=root`**.

```bash
sudo install -m 644 scripts/pi-jukebox.service /etc/systemd/system/
sudo install -m 644 scripts/pi-shutdown.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now pi-jukebox.service pi-shutdown.service
systemctl status pi-jukebox.service pi-shutdown.service --no-pager
```

**Expected:** both services show `active (running)`. Check again after a few
seconds: an initial green status alone does not prove startup completed.
Test the shutdown button last; it intentionally halts the board.

## Next Steps and Troubleshooting

- [Enable browser uploads and assignments](WEB_UI.md).
- [Update code without losing music](DEPLOYMENT.md).
- [Develop and run automated tests](DEVELOPMENT.md).

| Symptom | First checks |
|---------|--------------|
| SSH alias does not resolve | Edit `~/.ssh/config` in the same WSL/Linux environment used for deployment |
| SSH says permission denied | Check user, installed public key, and `IdentityFile`; do not share private keys |
| No card reads | SPI enabled, 3.3 V wiring, device access, only one reader process |
| No sound | Audio output, volume, `cvlc`, and user audio permissions |
| Red LED | Mapping/default folder exists and contains supported audio |
| Service keeps restarting | `journalctl -u pi-jukebox.service -n 50 --no-pager` |

Use the [official Pi setup](https://www.raspberrypi.com/documentation/computers/getting-started.html)
and [remote-access documentation](https://www.raspberrypi.com/documentation/computers/remote-access.html)
for OS-specific details. Sanitize logs and screenshots before sharing them.

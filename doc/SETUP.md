# First-Time Setup

Use this guide for a **new SD card**. If your Pi already works, go directly to
[Deployment](DEPLOYMENT.md); do not reflash it.

**Where to type:** **Computer** means a Linux/WSL terminal in the repository;
**Pi** means the terminal opened by `ssh jukebox-pi`. The examples use account
`piuser` and alias `jukebox-pi`. Replace them with your Pi account
and local alias. Service units are rendered for your actual account and path.

## Where Settings Belong

| Setting | Location | Purpose |
|---------|----------|---------|
| Pi hostname, e.g. `jukebox` | Pi OS; chosen when flashing | Usually advertised as `jukebox.local` through mDNS |
| SSH shortcut `jukebox-pi` | Computer/WSL `~/.ssh/config` | SSH login shortcut; not a browser hostname |
| Pi deployment paths | Computer's ignored `.deploy.env` | Actual production/development destinations |
| Web password and allowed hostname | Pi application's private `.web.env` | Browser authentication and access settings |
| Service user and paths | Rendered units installed on the Pi | Concrete values for systemd, not public personal defaults |

In a **Pi shell**, `$HOME/jukebox` means the signed-in Pi user's application.
In a **computer shell**, `$HOME` is your computer account's home, not the Pi's.
Use the Pi paths from `.deploy.env` for deployment; do not replace them with
your computer's `$HOME`. Personal paths in private configuration are normal.

**Setup order:** flash and SSH → install playback → test a card → enable services.
Then follow [Web UI](WEB_UI.md), followed by [Windows HTTPS access](LAN_ACCESS.md).
Do not run one-time setup commands again just to update a working player.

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

**Computer — Ubuntu/Debian or WSL:**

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
ssh-copy-id -i ~/.ssh/id_ed25519_jukebox.pub piuser@jukebox.local
vi ~/.ssh/config
```

In `vi`, press `i` to edit. When finished, press **Esc**, type `:wq`, and press
**Enter** to save and exit. To discard changes, use **Esc**, `:q!`, **Enter**.

Add this block to the local config, preserving any existing entries:

```sshconfig
Host jukebox-pi
    HostName jukebox.local
    User piuser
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

### Save deployment paths locally

**Computer — back in the checkout:**

```bash
cp -n examples/deploy.env.example .deploy.env
vi .deploy.env
source .deploy.env
```

Set the SSH alias, your Pi user, and the production/development paths in this
ignored file. Values are examples until you change them. Never put passwords or
keys there. Source it again in each new terminal. Only source files you trust:
`source` executes shell commands. This file stays on your computer, not the Pi.
`JUKEBOX_PI_USER` is a reference; the SSH alias's `User` setting controls login.

Source `.deploy.env` before computer commands that use `JUKEBOX_SSH_HOST` or
the Pi paths, including [remote web access](WEB_ACCESS.md#where-commands-run).
It is not a Python virtual environment. Installed services use their own Pi
environments; the web service loads the Pi's private `.web.env` automatically.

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

**Computer — preview first, then upload:**

```bash
source .deploy.env &&
bash scripts/deploy.sh app --path "$JUKEBOX_PI_APP_DIR" --dry-run
bash scripts/deploy.sh app --path "$JUKEBOX_PI_APP_DIR"
```

The real transfer creates the target; a preview does not. Only application files
are uploaded. No music, mappings, credentials, or virtual environments are transferred.

**Pi — create its own Python environment:**

```bash
cd "$HOME/jukebox"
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
bash scripts/deploy.sh music --path "$JUKEBOX_PI_APP_DIR" --dry-run
bash scripts/deploy.sh music --path "$JUKEBOX_PI_APP_DIR"
```

**Pi:** before playback runs, scan a card and note its hexadecimal ID:

```bash
cd "$HOME/jukebox"
.venv/bin/python src/read_tags.py
```

Press Ctrl+C after reading it. Never run this diagnostic alongside playback.

**Computer:** initialize your ignored mapping file **only if it does not exist**:

```bash
cp -n examples/mappings.cfg.example mappings.cfg
vi mappings.cfg
```

Replace the synthetic ID with your card's ID:

```ini
# Example only: UID = folder inside music/
A1B2C3D4=001
DEFAULT=default
```

```bash
bash scripts/deploy.sh mappings --path "$JUKEBOX_PI_APP_DIR" --dry-run
bash scripts/deploy.sh mappings --path "$JUKEBOX_PI_APP_DIR"
```

This explicit transfer replaces Pi assignments. For future changes you can use
[the web UI](WEB_UI.md) instead; do not overwrite its edits with an old local file.

## 6. Test, Then Enable Startup

**Pi:**

```bash
cd "$HOME/jukebox"
bash scripts/start.sh
```

Test a known card, removal, and replacement to advance tracks. Press Ctrl+C.
If something fails, fix it before enabling startup.

Render service templates as your normal Pi user. The renderer detects your
account and application directory; it does **not** install or start anything.
Do not install the templates directly: they contain placeholders.
For a custom installation you can export `JUKEBOX_SERVICE_USER` and
`JUKEBOX_SERVICE_PATH` in the **Pi** shell before rendering. These are separate
from the computer's deployment variables.

```bash
UNIT_DIR=$(mktemp -d "$HOME/jukebox-units.XXXXXX")
python3 scripts/render_services.py --output-dir "$UNIT_DIR"
cat "$UNIT_DIR/pi-jukebox.service" "$UNIT_DIR/pi-shutdown.service"
```

Check `User` and paths in the output. Both playback and shutdown should use
your normal account. Review the generated poweroff policy too:

```bash
cat "$UNIT_DIR/pi-jukebox-poweroff.sudoers"
sudo visudo -cf "$UNIT_DIR/pi-jukebox-poweroff.sudoers"
```

The policy grants this account passwordless permission for **only**
`/usr/bin/systemctl poweroff`. If `/etc/sudoers.d/pi-jukebox-poweroff` already
exists, stop and review it rather than overwriting it. If validation succeeded
and the destination does not already exist, install the policy, then check
its permission without shutting down the board:

```bash
sudo install -o root -g root -m 440 "$UNIT_DIR/pi-jukebox-poweroff.sudoers" /etc/sudoers.d/pi-jukebox-poweroff
sudo -k
sudo -n -l /usr/bin/systemctl poweroff
```

The last command should succeed; it does not perform the shutdown. `sudo -k`
clears cached sudo authentication, so the next administrative command may ask
for your password. Check `sudo -l` for pre-existing broader passwordless rules;
this policy cannot override an existing `NOPASSWD: ALL`. If the check fails,
do not enable the shutdown listener yet. Now install the rendered units:

```bash
sudo install -m 644 "$UNIT_DIR/pi-jukebox.service" /etc/systemd/system/
sudo install -m 644 "$UNIT_DIR/pi-shutdown.service" /etc/systemd/system/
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
| SSH times out intermittently | Pause deployment; follow [Wi-Fi checks](LAN_ACCESS.md#intermittent-ssh-or-wi-fi) before changing SSH settings |
| No card reads | SPI enabled, 3.3 V wiring, device access, only one reader process |
| No sound | Audio output, volume, `cvlc`, and user audio permissions |
| Red LED | Mapping/default folder exists and contains supported audio |
| Service keeps restarting | `journalctl -u pi-jukebox.service -n 50 --no-pager` |

Use the [official Pi setup](https://www.raspberrypi.com/documentation/computers/getting-started.html)
and [remote-access documentation](https://www.raspberrypi.com/documentation/computers/remote-access.html)
for OS-specific details. Sanitize logs and screenshots before sharing them.

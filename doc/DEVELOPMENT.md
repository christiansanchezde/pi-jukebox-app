# Development and Testing

Work locally, test without hardware, then try an isolated copy on your Pi.
Keep production in `$HOME/jukebox` and development in `$HOME/jukebox-dev` on
the Pi. They still share one physical reader and audio device.

Use Linux/WSL on your **computer**. See [SSH setup](SETUP.md#2-prepare-your-computer)
if needed. The target platform is Debian 13/Trixie, ARM64, Python 3.13; local
Python 3.10 is also tested. Do not reflash an already-working board.

## 1. Prepare and Run Local Tests

**Computer — from the repository root:**

```bash
sudo apt-get update
sudo apt-get install -y git openssh-client rsync python3 python3-venv
python3 -m venv .venv-web
.venv-web/bin/python -m pip install -r requirements_web.txt
.venv-web/bin/python -m pip check
bash scripts/test.sh
```

The test script checks dependencies, Python/shell syntax, and the complete
`unittest` suite. **Expected:** `OK`, with no skipped tests. Missing web packages
or Linux tools are errors, not a successful partial run.

Tests use temporary libraries, fake SSH and service commands, and mocked
hardware. They never connect to your Pi or alter its music. Add regressions as
`tests/test_*.py`; there is no coverage percentage requirement yet.

`tests/test_documentation.py` also checks public paths/addresses, editor
instructions, and Bash examples. It parses commands without running any setup
or deployment steps.

| Environment | Purpose |
|-------------|---------|
| `.venv-web` on computer | Web development and hardware-free tests |
| `.venv` on Pi | Playback, RFID, GPIO; install `requirements.txt` here only |
| `.venv-web` on Pi | Optional browser service |
| `.venv-host` on computer | Optional audio normalization; `requirements_host.txt` |

Never copy virtual environments between Windows, WSL, and ARM64.

## 2. Preview the Browser UI Locally

For a running web server in WSL, keep the clone under the Linux filesystem
(e.g. `~/src/pi-jukebox-app`). Windows-mounted paths without permission metadata
can report `.web.env` as world-readable; startup rejects that deliberately.

**Computer:**

```bash
mkdir -p music/001
# Only if local mappings.cfg does not already exist:
cp -n examples/mappings.cfg.example mappings.cfg
.venv-web/bin/python scripts/configure_web.py
bash scripts/start-web.sh
```

Open `http://localhost:8080` and use the password you chose. Reader status will
be unavailable without playback hardware. Stop with Ctrl+C. Configuration
creation is one-time; it refuses to overwrite an existing `.web.env`.

Use synthetic assignments, optional folder details, and a few test songs. This
preview has its own ignored `.library-metadata.json`; it must not point to
production music or metadata. Never commit real settings, filenames, or screenshots.
Browser audio previews play on your computer and do not require the RFID reader.

## 3. Prepare an Isolated Pi Copy

**Computer:**

Load your trusted local settings in each terminal before deploying; see
[local setup](SETUP.md#save-deployment-paths-locally) if `.deploy.env` is missing.
This selects the Pi target, not the Python environment.

```bash
source .deploy.env &&
bash scripts/deploy.sh app --dry-run
bash scripts/deploy.sh app
```

**Pi:**

```bash
cd "$HOME/jukebox-dev"
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
mkdir -p music/001
# First initialization only: preserve any existing development assignments.
cp -n "$HOME/jukebox/mappings.cfg" ./mappings.cfg
```

Add independent test songs and folder metadata, not a production symlink. Adjust
development mappings to those test folders. For the development web UI, prepare `.venv-web` and generate
separate secrets here, as in [Web UI](WEB_UI.md). Set its port to `8081` in the
local `.web.env` if production already uses `8080`, then tunnel to `8081`.

Do not install an automatically-starting development playback service. Preparing
a second folder alone does not interrupt production.

## 4. Test the Hardware in a Short Maintenance Window

**Pi:** only one process can own RFID/GPIO. Stop production playback before
running the development copy; leave shutdown running for ordinary tests.

```bash
sudo systemctl stop pi-jukebox.service
cd "$HOME/jukebox-dev"
bash scripts/start.sh
```

Test these, then press Ctrl+C:

- Known card starts the expected folder; blue LED blinks.
- Removal stops sound; replacement advances tracks.
- Unknown card uses `DEFAULT`; invalid/empty folders show an error.
- Development web capture reads a fresh presentation and suppresses playback
  until removal; mapping edits apply on the next presentation.
- Exiting playback leaves no orphan VLC process.

**Always restart production afterwards, even if a test fails:**

```bash
sudo systemctl start pi-jukebox.service
systemctl status pi-jukebox.service --no-pager
```

If SSH disconnects, reconnect and verify production manually. Do not run
`read_tags.py` alongside playback. Test shutdown changes separately; pressing
the button halts the board.

## 5. Repeat, Then Release

For each change: edit locally, run `bash scripts/test.sh`, preview/upload to
`jukebox-dev`, and validate affected behavior. Test folder edits, preview, and
the card workflow where relevant. Stop any foreground development web process
during its code transfer. Install changed requirements separately.

The timed web-access helper controls the installed production web unit. Do not
assume an isolated `jukebox-dev` directory gives it an independent systemd unit:
test its lifecycle deliberately on the Pi with the
[temporary-access guide](WEB_ACCESS.md), after coordinating the interruption.

When satisfied, follow [Deployment](DEPLOYMENT.md) for production backup,
transfer, startup, and rollback. Code upload alone is not a complete release.

GitHub Actions runs tests on Python 3.10/3.13 and a redacted secret scan; it needs
no Pi connection, credentials, or self-hosted runner. CI cannot verify physical
wiring, sound, actual card reads, or iPad certificate trust. Record manual checks
and limitations in your PR, using sanitized screenshots only.

Use `feature:`, `fix:`, `refactor:`, `docs:`, `core:`, or `format:` commits.
Keep changes focused; include purpose, linked issues, and validation in PRs.
Follow [security and sharing](SECURITY.md) before publishing anything.

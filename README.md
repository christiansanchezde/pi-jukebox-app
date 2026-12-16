# Pi Jukebox

A screen-free music player: place an RFID card to play a folder, remove it to stop,
and place it again to advance to the next track. An optional authenticated web UI
lets you upload songs and assign cards from a computer or tablet.

<img src="./doc/img/Jukebox.jpg" alt="Jukebox" width="80%"/>

## Choose Your Guide

| I want to... | Start here |
|--------------|------------|
| Build a jukebox on a new SD card | [First-time setup](doc/SETUP.md) |
| Update an already-working Pi | [Deployment and rollback](doc/DEPLOYMENT.md) |
| Upload songs or assign RFID cards in a browser | [Web UI and HTTPS](doc/WEB_UI.md) |
| Develop changes and run tests | [Development](doc/DEVELOPMENT.md) |
| Connect the reader, LEDs, and button | [Architecture and wiring](doc/ARCHITECTURE.md) |

## Supported Platform

Use **Raspberry Pi OS Lite (64-bit), Debian 13 / Trixie**, with its **Python 3.13**.
The reference Pi 3B reported Debian 13.4, `aarch64`, and Python 3.13.5 on
December 11, 2026. These are observed patch versions, not an exact image lock.
Validate updates; do not automatically switch to a newer OS major version.
**A working board does not need reflashing to continue development.**

Hardware: Raspberry Pi 3B, MFRC522 SPI reader, three LEDs with resistors, shutdown
button, speakers/audio output, microSD card, and a suitable power supply.

## Fetch the Project

Run on your **computer, in Linux or WSL**:

```bash
git clone https://github.com/christiansanchezde/pi-jukebox-app.git
cd pi-jukebox-app
```

Then follow the guide for your goal. Windows users should use one WSL terminal
consistently: Windows and WSL have separate SSH configuration and keys.

## Your Music and Settings Stay Yours

A fresh clone contains **no music, personal card assignments, or credentials**.
Create local `mappings.cfg` from `examples/mappings.cfg.example`, or configure
assignments through the web UI. Audio belongs in `music/<folder>/`.

| Transfer | What changes on the Pi |
|----------|------------------------|
| `deploy.sh app` | Application source, web assets, startup/service files, runtime requirements |
| `deploy.sh music` | Audio only; matching filenames can be replaced |
| `deploy.sh mappings` | Explicitly replaces `mappings.cfg` |

**Application deployment never deletes music or replaces mappings or secrets.**
It does not install dependencies or restart services. Browser uploads never
replace an existing song. The [deployment guide](doc/DEPLOYMENT.md) explains each step.

## Using the Player

- Map hexadecimal card IDs to folders, e.g. synthetic `A1B2C3D4=001` plays `music/001/`.
- `DEFAULT=default` selects `music/default/` for unknown cards.
- Use numbered filenames such as `01-intro.mp3` for predictable track order.
- Green means ready; blue blinks during playback; red signals a missing/invalid folder.
- Track history is in memory and resets on restart. The hardware button shuts down the Pi.

## Tests and Contributing

The hardware-free suite covers uploads, authentication, mappings, reader IPC,
playback cleanup, and deployment safety. After [preparing the test environment](doc/DEVELOPMENT.md):

```bash
bash scripts/test.sh
```

GitHub Actions runs the suite on Python 3.10 and 3.13 and scans for secrets.
Real RFID, audio, GPIO, and tablet/certificate behavior still require Pi testing.

Keep credentials, audio, personal configuration, and identifying screenshots out
of Git. See [security and sharing](doc/SECURITY.md) and [printable case files](doc/case).
The [legacy schematic](doc/img/schematic.png) has LED/button discrepancies;
use the [current pin table and wiring warning](doc/ARCHITECTURE.md) when building.

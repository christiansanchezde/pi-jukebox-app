#!/usr/bin/env python3
"""Listen for the shutdown button without running the listener as root."""
import os
import subprocess
from signal import pause


def shutdown_system():
    # Keep the old root service working until an operator migrates its unit.
    command = ["/usr/bin/systemctl", "poweroff"]
    if os.geteuid() != 0:
        command = ["/usr/bin/sudo", "-n", *command]
    print("Gracefully powering off the system...", flush=True)
    try:
        result = subprocess.run(command, check=False)
    except OSError as error:
        print(f"Poweroff command failed: {error}", flush=True)
        return
    if result.returncode:
        print("Poweroff denied or failed; check the shutdown policy and journal.", flush=True)


def main():
    from gpiozero import Button

    # Button defaults to pull_up=True and triggers on a falling edge.
    shutdown_btn = Button(13)
    shutdown_btn.when_pressed = shutdown_system
    print("Shutdown listener active on GPIO 13. Press the hardware button to halt...", flush=True)
    pause()


if __name__ == "__main__":
    main()

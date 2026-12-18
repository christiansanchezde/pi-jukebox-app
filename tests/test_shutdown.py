"""Poweroff listener tests: subprocesses and hardware are never invoked."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import shutdown


class ShutdownTests(unittest.TestCase):
    def test_unprivileged_listener_calls_only_sudo_poweroff(self):
        with patch.object(shutdown.os, "geteuid", return_value=1000, create=True), patch.object(
            shutdown.subprocess, "run", return_value=Mock(returncode=0),
        ) as run:
            shutdown.shutdown_system()
        run.assert_called_once_with(
            ["/usr/bin/sudo", "-n", "/usr/bin/systemctl", "poweroff"], check=False,
        )

    def test_legacy_root_service_remains_compatible(self):
        with patch.object(shutdown.os, "geteuid", return_value=0, create=True), patch.object(
            shutdown.subprocess, "run", return_value=Mock(returncode=0),
        ) as run:
            shutdown.shutdown_system()
        run.assert_called_once_with(["/usr/bin/systemctl", "poweroff"], check=False)

    def test_denial_and_missing_command_do_not_crash_listener(self):
        with patch.object(shutdown.os, "geteuid", return_value=1000, create=True):
            with patch.object(shutdown.subprocess, "run", return_value=Mock(returncode=1)):
                shutdown.shutdown_system()
            with patch.object(shutdown.subprocess, "run", side_effect=OSError("unavailable")):
                shutdown.shutdown_system()

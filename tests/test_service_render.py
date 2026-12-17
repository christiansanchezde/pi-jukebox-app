"""Service rendering is independent of the Pi, root, and installed units."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/render_services.py"
SPEC = importlib.util.spec_from_file_location("render_services", SCRIPT)
RENDERER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(RENDERER)


class ServiceRenderingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.output = Path(self.temp.name) / "units"

    def test_custom_user_and_path_are_rendered_without_installing(self):
        outputs = RENDERER.render("piuser", "/home/piuser/jukebox", self.output)
        self.assertEqual({path.name for path in outputs}, set(RENDERER.SERVICES) | {RENDERER.POLICY})
        for path in outputs:
            if path.name == RENDERER.POLICY:
                continue
            text = path.read_text()
            self.assertNotIn("@JUKEBOX_", text)
            self.assertIn("WorkingDirectory=/home/piuser/jukebox\n", text)
            self.assertIn("/home/piuser/jukebox/", text)
        playback = (self.output / "pi-jukebox.service").read_text()
        web = (self.output / "pi-jukebox-web.service").read_text()
        shutdown = (self.output / "pi-shutdown.service").read_text()
        self.assertIn("User=piuser\n", playback)
        self.assertIn("User=piuser\n", web)
        self.assertIn("ReadWritePaths=/home/piuser/jukebox\n", web)
        self.assertIn("MemoryMax=384M\n", web)
        self.assertIn("User=piuser\n", shutdown)
        self.assertNotIn("User=root\n", shutdown)
        self.assertEqual(
            (self.output / RENDERER.POLICY).read_text(),
            "piuser ALL=(root) NOPASSWD: /usr/bin/systemctl poweroff\n",
        )

    def test_development_path_is_supported(self):
        RENDERER.render("piuser", "/home/piuser/jukebox-dev", self.output)
        self.assertIn(
            "/home/piuser/jukebox-dev/scripts/start.sh",
            (self.output / "pi-jukebox.service").read_text(),
        )

    def test_invalid_user_or_path_are_rejected(self):
        for user, path in (
            ("root", "/home/root/jukebox"),
            ("piuser;bad", "/home/piuser/jukebox"),
            ("piuser", "/home/other/jukebox"),
            ("piuser", "/home/piuser/jukebox/../music"),
            ("piuser", "/home/piuser/jukebox\nUser=root"),
            ("piuser", "/home/piuser/jukebox%h"),
        ):
            with self.subTest(user=user, path=path):
                with self.assertRaises(ValueError):
                    RENDERER.render(user, path, self.output)
        self.assertFalse(self.output.exists())

    def test_existing_units_are_never_overwritten(self):
        self.output.mkdir()
        unit = self.output / "pi-jukebox.service"
        unit.write_text("keep")
        with self.assertRaises(FileExistsError):
            RENDERER.render("piuser", "/home/piuser/jukebox", self.output)
        self.assertEqual(unit.read_text(), "keep")
        self.assertEqual(list(self.output.iterdir()), [unit])

    def test_environment_values_are_supported(self):
        env = dict(os.environ, JUKEBOX_SERVICE_USER="piuser",
                   JUKEBOX_SERVICE_PATH="/home/piuser/jukebox-dev")
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--output-dir", str(self.output)],
            env=env, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Nothing was installed or restarted", result.stdout)
        self.assertIn(
            "WorkingDirectory=/home/piuser/jukebox-dev",
            (self.output / "pi-jukebox-web.service").read_text(),
        )

    def test_cli_options_override_environment(self):
        env = dict(os.environ, JUKEBOX_SERVICE_USER="root", JUKEBOX_SERVICE_PATH="/")
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--user", "piuser",
             "--path", "/home/piuser/jukebox", "--output-dir", str(self.output)],
            env=env, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

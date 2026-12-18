"""Public examples, local configuration, and complete-test entrypoint checks."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class PublicConfigurationTests(unittest.TestCase):
    def test_example_mappings_are_synthetic_and_loadable(self):
        import sys
        sys.path.insert(0, str(ROOT / "src"))
        from jukebox_library import MappingStore
        values, default = MappingStore(ROOT / "examples/mappings.cfg.example").load()
        self.assertEqual(values, {"A1B2C3D4": "001"})
        self.assertEqual(default, "default")

    def test_https_example_uses_tls_and_requires_a_specific_lan(self):
        caddy = (ROOT / "doc/Caddyfile.example").read_text(encoding="utf-8")
        self.assertIn("tls internal", caddy)
        # TEST-NET-1 is deliberately nonlocal; the operator must configure the LAN.
        self.assertIn("@not_lan not remote_ip 192.0.2.0/24", caddy)
        self.assertIn("respond @not_lan 403", caddy)
        self.assertIn("reverse_proxy 127.0.0.1:8080", caddy)
        self.assertNotIn("remote_ip private_ranges", caddy)

    @unittest.skipUnless(shutil.which("git"), "Requires Git")
    def test_local_files_are_ignored_but_example_is_not(self):
        # An isolated repository checks the published rules, not local excludes.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".gitignore").write_text((ROOT / ".gitignore").read_text())
            subprocess.run(["git", "init", "--quiet", directory], check=True)
            for name in (
                "mappings.cfg", ".web.env", ".web.env.backup", ".deploy.env",
                ".env.production", "config.env", "music/song.mp3", "music/demo.mp3",
                ".runtime/reader.json", "state.sqlite3", "private.key",
                "jukebox-root.crt", "id_ed25519.pub", "session.har",
                ".library-metadata.json", ".library-metadata.json.backup", ".library-metadata.lock",
            ):
                with self.subTest(path=name):
                    result = subprocess.run(
                        ["git", "check-ignore", "--quiet", name], cwd=root,
                    )
                    self.assertEqual(result.returncode, 0)
            result = subprocess.run(
                ["git", "check-ignore", "--quiet", "examples/mappings.cfg.example"],
                cwd=root,
            )
            self.assertEqual(result.returncode, 1)

    @unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "Requires Linux/WSL")
    def test_test_entrypoint_rejects_missing_environment(self):
        env = dict(os.environ, JUKEBOX_TEST_PYTHON="/nonexistent/jukebox-python")
        result = subprocess.run(
            ["bash", str(ROOT / "scripts/test.sh")], env=env,
            capture_output=True, text=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Create .venv-web", result.stderr)

"""Deployment safety checks; integration tests use real rsync, never a real Pi."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
BASH = shutil.which("bash")
RSYNC = shutil.which("rsync")


class DeploymentTaskTests(unittest.TestCase):
    def test_default_task_is_preview_and_target_requires_a_choice(self):
        tasks = json.loads((ROOT / ".vscode-template/tasks.json").read_text())
        default = [
            task for task in tasks["tasks"]
            if task.get("group", {}).get("isDefault")
        ]
        self.assertEqual(len(default), 1)
        self.assertIn("--dry-run", default[0]["args"])
        remote = next(item for item in tasks["inputs"] if item["id"] == "remoteDirectory")
        self.assertNotIn("default", remote)
        self.assertIn("jukebox-dev", remote["description"])

    def test_tasks_have_no_deletion_or_gitignore_based_transfer(self):
        tasks = json.loads((ROOT / ".vscode-template/tasks.json").read_text())
        for task in tasks["tasks"]:
            for argument in task["args"]:
                self.assertFalse(argument.startswith("--delete"))
                self.assertNotIn("--exclude-from=", argument)
        labels = {task["label"] for task in tasks["tasks"]}
        self.assertIn("Deploy Application", labels)
        self.assertIn("Sync Music Directory", labels)
        self.assertIn("Deploy Tag Mappings", labels)


@unittest.skipUnless(os.name == "posix" and BASH and RSYNC, "Requires Linux/WSL, bash, and rsync")
class DeploymentIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="jukebox deployment ")
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.project = base / "source project"
        self.board = base / "fake board"
        self.board.mkdir()
        self.target = self.board / "jukebox-dev"
        self.bin = base / "bin"
        self.bin.mkdir()
        self.calls = base / "calls.jsonl"

        self.write(self.project / "scripts/deploy.sh", (ROOT / "scripts/deploy.sh").read_text())
        self.write(self.project / "scripts/start.sh", "#!/bin/bash\necho start\n")
        self.write(self.project / "scripts/pi-jukebox.service", "[Service]\n")
        self.write(self.project / "src/jukebox.py", "print('new application')\n")
        self.write(self.project / "src/package/module.py", "VALUE = 1\n")
        self.write(self.project / "requirements.txt", "gpiozero==2.0.1\n")
        self.write(self.project / "requirements_web.txt", "Flask==3.1.3\n")
        self.write(self.project / "scripts/configure_web.py", "# local setup helper\n")
        self.write(self.project / "scripts/render_services.py", "# service template renderer\n")
        self.write(self.project / "src/webui/templates/index.html", "<h1>Library</h1>\n")
        self.write(self.project / "src/webui/static/app.css", "body { color: black; }\n")
        self.write(self.project / "src/webui/static/app.js", "'use strict';\n")
        self.write(self.project / "mappings.cfg", "DEFAULT=new-folder\n")
        for relative in (
            "AGENTS.md", "config.env", "state.db", ".vscode/tasks.json",
            ".git/config", ".venv/private.txt", "src/__pycache__/junk.pyc",
            "scripts/private.env", "doc/img/private.png", "music/001/new.mp3",
            ".web.env", ".deploy.env", ".runtime/reader.json", "src/webui/static/private.png",
            ".library-metadata.json", ".library-metadata.lock",
            "src/webui/static/private.env", ".venv-web/private.txt",
        ):
            self.write(self.project / relative, "local-only data\n")

        # These wrappers substitute a local directory for the SSH endpoint.
        # Real rsync still evaluates every include/exclude and performs the transfer.
        wrapper = """#!/usr/bin/env python3
import json
import os
from pathlib import Path
import shlex
import sys

tool = Path(sys.argv[0]).name
with open(os.environ["FAKE_CALLS"], "a") as stream:
    stream.write(json.dumps([tool, *sys.argv[1:]]) + "\\n")
if tool == "ssh":
    command = shlex.split(sys.argv[2])
    if command[:3] != ["mkdir", "-p", "--"]:
        raise SystemExit("Unexpected remote command")
    remote = command[3]
else:
    remote = sys.argv[-1].split(":", 1)[1].rstrip("/")
prefix = "/home/piuser/"
if not remote.startswith(prefix):
    raise SystemExit("Unexpected remote path")
destination = Path(os.environ["FAKE_BOARD"]) / remote[len(prefix):]
if tool == "ssh":
    destination.mkdir(parents=True, exist_ok=True)
else:
    executable = os.environ["REAL_RSYNC"]
    os.execv(executable, [executable, *sys.argv[1:-1], str(destination) + "/"])
"""
        for name in ("ssh", "rsync"):
            executable = self.bin / name
            self.write(executable, wrapper)
            executable.chmod(0o755)
        self.env = dict(
            os.environ,
            PATH=str(self.bin) + os.pathsep + os.environ["PATH"],
            FAKE_CALLS=str(self.calls),
            FAKE_BOARD=str(self.board),
            REAL_RSYNC=RSYNC,
        )
        for name in ("JUKEBOX_SSH_HOST", "JUKEBOX_PI_DEV_DIR", "JUKEBOX_PI_APP_DIR"):
            self.env.pop(name, None)

    @staticmethod
    def write(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def deploy(self, mode="app", extra=(), expect_success=True):
        result = subprocess.run(
            [
                BASH, str(self.project / "scripts/deploy.sh"), mode,
                "--host", "fake-pi", "--path", "/home/piuser/jukebox-dev", *extra,
            ],
            cwd=self.project,
            env=self.env,
            text=True,
            capture_output=True,
        )
        if expect_success:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0)
        return result

    def recorded_calls(self):
        if not self.calls.exists():
            return []
        return [json.loads(line) for line in self.calls.read_text().splitlines()]

    def test_application_transfer_is_allowlisted(self):
        self.deploy()
        expected = {
            "src/jukebox.py", "src/package/module.py", "scripts/deploy.sh",
            "scripts/start.sh", "scripts/pi-jukebox.service", "requirements.txt",
            "requirements_web.txt", "scripts/configure_web.py", "scripts/render_services.py",
            "src/webui/templates/index.html", "src/webui/static/app.css", "src/webui/static/app.js",
        }
        actual = {str(path.relative_to(self.target)) for path in self.target.rglob("*") if path.is_file()}
        self.assertEqual(actual, expected)

    def test_application_preserves_existing_music_and_local_state(self):
        existing = {
            "music/001/new.mp3": "existing song",
            "music/002/only-on-pi.mp3": "keep this song",
            "mappings.cfg": "DEFAULT=existing-folder\n",
            ".venv/marker": "keep environment",
            "jukebox.log": "keep log",
            "config.env": "keep settings",
            "state.db": "keep database",
            "src/old_module.py": "# no implicit deletion\n",
            ".web.env": "keep web secrets",
            ".library-metadata.json": "keep folder titles",
            ".runtime/reader.json": "keep live telemetry",
            ".venv-web/marker": "keep web environment",
        }
        for relative, content in existing.items():
            self.write(self.target / relative, content)
        self.deploy()
        for relative, content in existing.items():
            self.assertEqual((self.target / relative).read_text(), content, relative)

    def test_application_preview_does_not_create_destination_or_invoke_ssh(self):
        self.deploy(extra=("--dry-run",))
        self.assertFalse(self.target.exists())
        calls = self.recorded_calls()
        self.assertEqual([call[0] for call in calls], ["rsync"])
        self.assertIn("--dry-run", calls[0])

    def test_application_transfer_does_not_require_local_music(self):
        shutil.rmtree(self.project / "music")
        self.write(self.target / "music/001/song.mp3", "remote-only library")
        self.deploy()
        self.assertEqual((self.target / "music/001/song.mp3").read_text(), "remote-only library")
        self.assertTrue((self.target / "src/jukebox.py").is_file())

    def test_application_preview_does_not_modify_existing_source(self):
        self.write(self.target / "src/jukebox.py", "old application")
        self.deploy(extra=("--dry-run",))
        self.assertEqual((self.target / "src/jukebox.py").read_text(), "old application")
        self.assertFalse((self.target / "requirements.txt").exists())

    def test_application_preserves_linked_music_directory(self):
        shared_music = self.board / "shared music"
        self.write(shared_music / "001/new.mp3", "production library")
        self.target.mkdir()
        (self.target / "music").symlink_to(shared_music, target_is_directory=True)
        self.deploy()
        self.assertTrue((self.target / "music").is_symlink())
        self.assertEqual((shared_music / "001/new.mp3").read_text(), "production library")

    def test_music_sync_preserves_remote_only_songs_and_excludes_non_audio(self):
        self.write(self.target / "music/002/only-on-pi.mp3", "keep")
        self.write(self.project / "music/003/UPPER.MP3", "new uppercase audio")
        self.write(self.project / "music/settings.env", "never upload")
        self.deploy("music")
        self.assertEqual((self.target / "music/002/only-on-pi.mp3").read_text(), "keep")
        self.assertEqual((self.target / "music/003/UPPER.MP3").read_text(), "new uppercase audio")
        self.assertTrue((self.target / "music/001/new.mp3").is_file())
        self.assertFalse((self.target / "music/settings.env").exists())
        self.assertFalse((self.target / "src").exists())

    def test_music_preview_does_not_modify_existing_song(self):
        self.write(self.target / "music/001/new.mp3", "original audio")
        self.deploy("music", extra=("--dry-run",))
        self.assertEqual((self.target / "music/001/new.mp3").read_text(), "original audio")
        self.assertEqual([call[0] for call in self.recorded_calls()], ["rsync"])

    def test_mapping_transfer_is_explicit_and_separate(self):
        self.write(self.target / "mappings.cfg", "old mapping")
        self.write(self.target / "music/001/song.mp3", "keep")
        self.deploy("mappings")
        self.assertEqual((self.target / "mappings.cfg").read_text(), "DEFAULT=new-folder\n")
        self.assertEqual((self.target / "music/001/song.mp3").read_text(), "keep")
        self.assertFalse((self.target / "src").exists())

    def test_mapping_preview_keeps_existing_configuration(self):
        self.write(self.target / "mappings.cfg", "old mapping")
        self.deploy("mappings", extra=("--dry-run",))
        self.assertEqual((self.target / "mappings.cfg").read_text(), "old mapping")

    def test_rejects_unsafe_targets_before_network_commands(self):
        for extra in (
            ("--host", "-oProxyCommand=bad"),
            ("--host", "fake;bad"),
            ("--path", "/"),
            ("--path", "/home/piuser/jukebox/../music"),
            ("--path", "/home/piuser/jukebox;bad"),
        ):
            with self.subTest(extra=extra):
                self.deploy(extra=extra, expect_success=False)
        self.assertEqual(self.recorded_calls(), [])

    def test_missing_music_fails_without_network_commands(self):
        shutil.rmtree(self.project / "music")
        self.deploy("music", expect_success=False)
        self.assertEqual(self.recorded_calls(), [])

    def test_transfers_never_delete_or_manage_services(self):
        self.deploy()
        calls = self.recorded_calls()
        self.assertEqual([call[0] for call in calls], ["ssh", "rsync"])
        self.assertTrue(calls[0][2].startswith("mkdir -p -- "))
        self.assertFalse(any(argument.startswith("--delete") for argument in calls[1]))

    def test_environment_defaults_use_development_and_options_override_them(self):
        self.env.update(
            JUKEBOX_SSH_HOST="fake-pi", JUKEBOX_PI_DEV_DIR="/home/piuser/jukebox-dev",
            JUKEBOX_PI_APP_DIR="/home/piuser/jukebox",
        )
        command = [BASH, str(self.project / "scripts/deploy.sh"), "app"]
        result = subprocess.run(command, cwd=self.project, env=self.env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.target / "src/jukebox.py").exists())
        self.assertFalse((self.board / "jukebox/src/jukebox.py").exists())

        result = subprocess.run(
            command + ["--path", "/home/piuser/jukebox"],
            cwd=self.project, env=self.env, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.board / "jukebox/src/jukebox.py").exists())

    def test_invalid_environment_defaults_are_rejected_before_network(self):
        self.env.update(JUKEBOX_SSH_HOST="fake;bad", JUKEBOX_PI_DEV_DIR="/home/piuser/jukebox-dev")
        result = subprocess.run(
            [BASH, str(self.project / "scripts/deploy.sh"), "app"],
            cwd=self.project, env=self.env, capture_output=True, text=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.recorded_calls(), [])

    def test_production_cannot_become_the_implicit_environment_target(self):
        self.env.update(
            JUKEBOX_SSH_HOST="fake-pi", JUKEBOX_PI_DEV_DIR="/home/piuser/jukebox",
            JUKEBOX_PI_APP_DIR="/home/piuser/jukebox",
        )
        command = [BASH, str(self.project / "scripts/deploy.sh"), "app"]
        result = subprocess.run(command, cwd=self.project, env=self.env, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.recorded_calls(), [])
        # A suffixed production path must also be selected explicitly.
        self.env.update(JUKEBOX_PI_DEV_DIR="/home/piuser/jukebox-stage",
                        JUKEBOX_PI_APP_DIR="/home/piuser/jukebox-stage")
        result = subprocess.run(command, cwd=self.project, env=self.env, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.recorded_calls(), [])

    def test_deploy_does_not_automatically_source_local_file(self):
        marker = self.project / "unexpected"
        self.write(self.project / ".deploy.env", f"touch '{marker}'\n")
        result = subprocess.run(
            [BASH, str(self.project / "scripts/deploy.sh"), "app"],
            cwd=self.project, env=self.env, capture_output=True, text=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(marker.exists())
        self.assertEqual(self.recorded_calls(), [])


if __name__ == "__main__":
    unittest.main()

"""Keep public setup examples generic and check shell syntax without execution."""
import ipaddress
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
GUIDES = [ROOT / "README.md", *sorted((ROOT / "doc").glob("*.md"))]
PUBLIC_EXAMPLES = [
    *GUIDES,
    ROOT / "doc/Caddyfile.example",
    *sorted((ROOT / "examples").glob("*")),
    ROOT / ".vscode-template/tasks.json",
]
DOCUMENTATION_NETWORKS = [
    ipaddress.ip_network(prefix)
    for prefix in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24")
]


def remote_access_examples():
    examples = []
    for path in (ROOT / "README.md", ROOT / "doc/WEB_ACCESS.md"):
        blocks = re.findall(
            r"^```bash[ \t]*\n(.*?)^```[ \t]*$",
            path.read_text(encoding="utf-8"),
            re.MULTILINE | re.DOTALL,
        )
        examples.extend(
            (path, index, block)
            for index, block in enumerate(blocks, start=1)
            if "ssh " in block and "$JUKEBOX_SSH_HOST" in block
        )
    return examples


def fake_ssh_environment(root):
    binaries = root / "bin"
    binaries.mkdir()
    fake_ssh = binaries / "ssh"
    fake_ssh.write_text(
        '#!/bin/bash\nprintf "%s\\0" "$@" > "$JUKEBOX_DOC_SSH_ARGS"\n',
        encoding="utf-8",
    )
    fake_ssh.chmod(0o755)
    capture = root / "ssh-arguments"
    environment = dict(
        os.environ,
        PATH=str(binaries) + os.pathsep + os.environ.get("PATH", ""),
        HOME=str(root / "computer-home"),
        JUKEBOX_DOC_SSH_ARGS=str(capture),
    )
    return environment, capture


class DocumentationTests(unittest.TestCase):
    def test_public_home_paths_use_only_the_synthetic_account(self):
        for path in PUBLIC_EXAMPLES:
            with self.subTest(path=str(path.relative_to(ROOT))):
                text = path.read_text(encoding="utf-8")
                users = set(re.findall(r"/home/([A-Za-z_][A-Za-z0-9_.-]*)", text))
                self.assertTrue(
                    users <= {"piuser"},
                    "Use $HOME, placeholders, or the synthetic piuser account.",
                )

    def test_public_ipv4_examples_are_loopback_or_documentation_addresses(self):
        for path in PUBLIC_EXAMPLES:
            text = path.read_text(encoding="utf-8")
            for value in re.findall(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])", text):
                with self.subTest(path=str(path.relative_to(ROOT))):
                    address = ipaddress.ip_address(value)
                    self.assertTrue(
                        address.is_loopback
                        or any(address in network for network in DOCUMENTATION_NETWORKS),
                        "Use documentation-only addresses, not real network settings.",
                    )

    def test_public_local_hostnames_use_only_the_synthetic_board(self):
        for path in PUBLIC_EXAMPLES:
            with self.subTest(path=str(path.relative_to(ROOT))):
                hosts = set(re.findall(
                    r"(?<![\w.-])([A-Za-z0-9][A-Za-z0-9-]*)\.local\b",
                    path.read_text(encoding="utf-8"),
                ))
                self.assertTrue(
                    hosts <= {"jukebox"},
                    "Use the synthetic jukebox.local name or a hostname variable.",
                )

    def test_terminal_editing_examples_use_vi(self):
        for path in GUIDES:
            with self.subTest(path=str(path.relative_to(ROOT))):
                self.assertIsNone(
                    re.search(r"\bnano\s+", path.read_text(encoding="utf-8")),
                    "Use vi for terminal editing instructions.",
                )

    def test_markdown_code_fences_are_balanced(self):
        for path in GUIDES:
            with self.subTest(path=str(path.relative_to(ROOT))):
                fences = re.findall(r"^```", path.read_text(encoding="utf-8"), re.MULTILINE)
                self.assertEqual(len(fences) % 2, 0)

    @unittest.skipUnless(shutil.which("bash"), "Requires Bash")
    def test_bash_examples_parse_without_running_commands(self):
        checked = 0
        for path in GUIDES:
            text = path.read_text(encoding="utf-8")
            blocks = re.findall(r"^```bash[ \t]*\n(.*?)^```[ \t]*$", text, re.MULTILINE | re.DOTALL)
            for index, block in enumerate(blocks, start=1):
                with self.subTest(path=str(path.relative_to(ROOT)), block=index):
                    result = subprocess.run(
                        ["bash", "-n"], input=block, capture_output=True, text=True,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                checked += 1
        self.assertGreater(checked, 0, "No Bash documentation examples were checked.")

    @unittest.skipUnless(shutil.which("bash"), "Requires Bash")
    def test_remote_web_examples_source_settings_and_keep_hostname_on_pi(self):
        examples = remote_access_examples()
        self.assertGreaterEqual(len(examples), 6)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            environment, capture = fake_ssh_environment(root)
            (root / ".deploy.env").write_text(
                "export JUKEBOX_SSH_HOST=example-pi\n"
                "export JUKEBOX_PI_APP_DIR=/home/piuser/jukebox\n",
                encoding="utf-8",
            )
            for path, index, block in examples:
                with self.subTest(path=str(path.relative_to(ROOT)), block=index):
                    self.assertIn("source .deploy.env", block)
                    result = subprocess.run(
                        ["bash", "-eu", "-c", block], cwd=root, env=environment,
                        capture_output=True, text=True,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    arguments = capture.read_bytes().decode("utf-8").split("\0")[:-1]
                    self.assertEqual(arguments[-2], "example-pi")
                    command = arguments[-1]
                    self.assertTrue(command.startswith(
                        "cd '/home/piuser/jukebox' && bash scripts/web-access.sh ",
                    ))
                    if " open " in command:
                        self.assertIn('--health-host "$(hostname).local"', command)

    @unittest.skipUnless(shutil.which("bash"), "Requires Bash")
    def test_remote_web_examples_do_not_connect_without_local_settings(self):
        examples = remote_access_examples()
        self.assertTrue(examples)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            environment, capture = fake_ssh_environment(root)
            for path, index, block in examples:
                with self.subTest(path=str(path.relative_to(ROOT)), block=index):
                    result = subprocess.run(
                        ["bash", "-eu", "-c", block], cwd=root, env=environment,
                        capture_output=True, text=True,
                    )
                    self.assertNotEqual(result.returncode, 0)
                    self.assertFalse(capture.exists())

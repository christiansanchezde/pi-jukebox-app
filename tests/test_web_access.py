"""Exercise the shell controller with fake systemd/sudo, never real services."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/web-access.sh"
BASH = shutil.which("bash")
FLOCK = shutil.which("flock")

FAKE_TOOL = r'''#!/usr/bin/python3
import fcntl
import json
import os
from pathlib import Path
import stat
import sys
import time

tool = Path(sys.argv[0]).name
args = sys.argv[1:]
if tool == "id":
    print("12345")
    sys.exit(0)
if tool == "getent":
    print("piuser:x:12345:12345:Test:" + os.environ["FAKE_HOME"] + ":/bin/bash")
    sys.exit(0)
if tool == "stat":
    path = Path(args[-1])
    home = Path(os.environ["FAKE_HOME"])
    owner = "12345" if path == home or home in path.parents or path == home.parent else "0"
    print(owner + " " + format(stat.S_IMODE(os.stat(path).st_mode), "o"))
    sys.exit(0)
if tool == "sleep":
    sys.exit(0)

with open(os.environ["FAKE_STATE"], "r+", encoding="utf-8") as stream:
    fcntl.flock(stream, fcntl.LOCK_EX)
    state = json.load(stream)
    state["calls"].append([tool, *args])
    output = ""
    code = 0
    if tool == "systemctl":
        if args[0] == "cat":
            output = state["unit_text"]
        elif args[0] == "show":
            prop = next(value.split("=", 1)[1] for value in args if value.startswith("--property="))
            unit = args[-1]
            values = state["web"] if unit == "pi-jukebox-web.service" else state["window"]
            output = values.get(prop, "")
        else:
            raise SystemExit("unexpected unprivileged systemctl command")
    elif tool == "curl":
        if state.get("health") == "fail":
            code = 22
        elif state.get("health") == "wrong_status":
            output = '{"ok":true}\n400'
        elif state.get("expire_during_health"):
            state["window"]["LoadState"] = "not-found"
            state["web"]["ActiveState"] = "inactive"
            state["web"]["SubState"] = "dead"
            output = '{"ok":true}\n200'
        else:
            output = '{"ok":true}\n200'
    elif tool == "sudo":
        if args == ["-v"]:
            code = int(state.get("sudo_fail", False))
        elif args[:1] == ["/usr/bin/systemd-run"]:
            state["window"]["LoadState"] = "loaded"
            state["window"]["Transient"] = "yes"
            state["window"]["Description"] = next(
                value.split("=", 1)[1] for value in args if value.startswith("--description=")
            )
            state["window"]["ActiveState"] = "active"
            state["window"]["SubState"] = "running"
            state["web"]["ActiveState"] = "active"
            state["web"]["SubState"] = "running"
            mode = state.get("start_mode")
            if mode == "foreign":
                state["window"]["Description"] = "Jukebox web access 00000000-0000-0000-0000-000000000000"
                code = 1
            elif mode == "fail_owned":
                code = 1
            elif mode == "fail_absent":
                state["window"]["LoadState"] = "not-found"
                code = 1
            if state.get("start_delay"):
                Path(os.environ["FAKE_STARTED"]).touch()
                time.sleep(state["start_delay"])
        elif args[:3] == ["/usr/bin/systemctl", "stop", "pi-jukebox-web-window.service"]:
            if state.get("controller_stop_fail"):
                code = 1
            else:
                state["window"]["LoadState"] = "not-found"
                state["window"]["ActiveState"] = "inactive"
                state["window"]["SubState"] = "dead"
                # Model the controller's ExecStopPost.
                state["web"]["ActiveState"] = "inactive"
                state["web"]["SubState"] = "dead"
        elif args[:3] == ["/usr/bin/systemctl", "stop", "pi-jukebox-web.service"]:
            if state.get("web_stop_fail"):
                code = 1
            elif state.get("web_still_running"):
                state["web"]["ActiveState"] = "activating"
                state["web"]["SubState"] = "auto-restart"
            elif state.get("web_still_pending"):
                state["web"]["ActiveState"] = "inactive"
                state["web"]["SubState"] = "dead"
                state["web"]["Job"] = "42 /org/freedesktop/systemd1/job/42"
            else:
                state["web"]["ActiveState"] = "inactive"
                state["web"]["SubState"] = "dead"
                state["web"]["Job"] = ""
        elif args == ["/usr/bin/systemctl", "disable", "--now", "pi-jukebox-web.service"]:
            if state.get("disable_fail"):
                code = 1
            else:
                state["web"]["UnitFileState"] = "disabled"
                state["web"]["ActiveState"] = "inactive"
                state["web"]["SubState"] = "dead"
        else:
            raise SystemExit("unexpected privileged command: " + repr(args))
    else:
        raise SystemExit("unexpected fake tool")
    stream.seek(0)
    json.dump(state, stream)
    stream.truncate()
    fcntl.flock(stream, fcntl.LOCK_UN)
if output:
    print(output)
sys.exit(code)
'''


@unittest.skipUnless(os.name == "posix" and BASH and FLOCK, "Requires Linux/WSL, bash, and flock")
class WebAccessTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="web access ")
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.home = base / "home"
        self.home.mkdir(mode=0o700)
        self.bin = base / "bin"
        self.bin.mkdir()
        for name in ("id", "getent", "stat", "systemctl", "sudo", "curl", "sleep"):
            path = self.bin / name
            path.write_text(FAKE_TOOL, encoding="utf-8")
            path.chmod(0o755)
        self.state_path = base / "state.json"
        self.env = dict(
            os.environ,
            PATH=str(self.bin) + os.pathsep + os.environ["PATH"],
            FAKE_HOME=str(self.home),
            FAKE_STATE=str(self.state_path),
            FAKE_STARTED=str(base / "started"),
        )
        self.save({
            "web": {
                "LoadState": "loaded", "User": "piuser", "UnitFileState": "disabled",
                "ActiveState": "inactive", "SubState": "dead",
            },
            "window": {
                "LoadState": "not-found", "ActiveState": "inactive", "SubState": "dead",
                "Transient": "no", "Description": "",
            },
            "unit_text": "[Unit]\nDescription=Web\n[Install]\nWantedBy=multi-user.target\n",
            "calls": [],
        })

    def load(self):
        return json.loads(self.state_path.read_text(encoding="utf-8"))

    def save(self, state):
        self.state_path.write_text(json.dumps(state), encoding="utf-8")

    def change(self, **kwargs):
        state = self.load()
        state.update(kwargs)
        self.save(state)

    def change_unit(self, unit, **kwargs):
        state = self.load()
        state[unit].update(kwargs)
        self.save(state)

    def run_script(self, *args):
        return subprocess.run(
            [BASH, str(SCRIPT), *args], env=self.env, capture_output=True, text=True, timeout=20,
        )

    def privileged(self):
        return [call for call in self.load()["calls"] if call[0] == "sudo"]

    def controller_call(self):
        calls = [call for call in self.privileged() if call[1:2] == ["/usr/bin/systemd-run"]]
        self.assertEqual(len(calls), 1)
        return calls[0]

    def assert_no_controller_stop(self):
        self.assertNotIn(
            ["sudo", "/usr/bin/systemctl", "stop", "pi-jukebox-web-window.service"],
            self.privileged(),
        )

    def test_open_defaults_to_bounded_fixed_root_controller(self):
        result = self.run_script("open")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("health check passed", result.stdout)
        self.assertIn("Logout does not close", result.stdout)
        call = self.controller_call()
        for argument in (
            "--collect", "--unit=pi-jukebox-web-window.service", "--property=Type=exec",
            "--property=Restart=no", "--property=RuntimeMaxSec=15m",
            "--property=TimeoutStartSec=30s", "--property=TimeoutStopSec=30s",
            "--property=ExecStartPre=/usr/bin/systemctl start pi-jukebox-web.service",
            "--property=ExecStopPost=/usr/bin/systemctl stop pi-jukebox-web.service",
        ):
            self.assertIn(argument, call)
        self.assertEqual(call[-2:], ["/usr/bin/sleep", "infinity"])
        curl = next(call for call in self.load()["calls"] if call[0] == "curl")
        self.assertEqual(curl[1], "-q")
        self.assertIn("Host: localhost", curl)
        self.assertIn("http://127.0.0.1:8080/health", curl)
        self.assertEqual(self.load()["web"]["ActiveState"], "active")

    def test_valid_durations_and_health_settings(self):
        for value in ("1", "120", "015"):
            with self.subTest(value=value):
                self.change_unit("web", ActiveState="inactive", SubState="dead")
                self.change_unit("window", LoadState="not-found")
                self.change(calls=[])
                result = self.run_script("open", value, "--health-host", "jukebox.local",
                                         "--health-port", "8081")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("--property=RuntimeMaxSec={}m".format(int(value)), self.controller_call())
                curl = next(call for call in self.load()["calls"] if call[0] == "curl")
                self.assertIn("Host: jukebox.local", curl)
                self.assertIn("http://127.0.0.1:8081/health", curl)

    def test_invalid_arguments_do_not_use_sudo(self):
        cases = [
            ("open", "0"), ("open", "121"), ("open", "-1"), ("open", "1m"),
            ("open", "9999999999999999"), ("open", "2", "extra"),
            ("open", "--health-host", "bad host"), ("open", "--health-host", "a\r\nX:y"),
            ("open", "--health-port", "80"), ("open", "--health-port", "65536"),
            ("open", "--health-port"), ("session",), ("close", "extra"),
        ]
        for args in cases:
            with self.subTest(args=args):
                result = self.run_script(*args)
                self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.privileged(), [])

    def test_open_refuses_enabled_running_and_existing_units(self):
        variants = [
            ("web", {"UnitFileState": "enabled"}),
            ("web", {"UnitFileState": "static"}),
            ("web", {"ActiveState": "active", "SubState": "running"}),
            ("web", {"ActiveState": "activating", "SubState": "auto-restart"}),
            ("window", {"LoadState": "loaded", "ActiveState": "deactivating"}),
        ]
        for unit, values in variants:
            with self.subTest(unit=unit, values=values):
                initial = self.load()
                self.change_unit(unit, **values)
                result = self.run_script("open")
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(self.privileged(), [])
                self.save(initial)

    def test_start_failure_stops_only_owned_window(self):
        self.change(start_mode="fail_owned")
        result = self.run_script("open")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Closing the window created", result.stderr)
        self.assertEqual(self.load()["web"]["ActiveState"], "inactive")
        self.assertIn(["sudo", "/usr/bin/systemctl", "stop", "pi-jukebox-web-window.service"],
                      self.privileged())

    def test_failed_creation_with_foreign_or_missing_window_never_stops_it(self):
        for mode in ("foreign", "fail_absent"):
            with self.subTest(mode=mode):
                self.change(start_mode=mode, calls=[])
                self.change_unit("web", ActiveState="inactive", SubState="dead")
                self.change_unit("window", LoadState="not-found")
                result = self.run_script("open")
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Cannot confirm ownership", result.stderr)
                self.assert_no_controller_stop()
                self.assertNotIn(["sudo", "/usr/bin/systemctl", "stop", "pi-jukebox-web.service"],
                                 self.privileged())

    def test_health_failure_and_400_close_owned_window(self):
        for health in ("fail", "wrong_status"):
            with self.subTest(health=health):
                self.change(health=health, calls=[])
                self.change_unit("web", ActiveState="inactive", SubState="dead")
                self.change_unit("window", LoadState="not-found")
                result = self.run_script("open")
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("health check failed", result.stderr)
                self.assertEqual(self.load()["web"]["ActiveState"], "inactive")
                self.assertEqual(self.load()["window"]["LoadState"], "not-found")

    def test_expiry_during_health_check_is_not_reported_as_ready(self):
        self.change(expire_during_health=True)
        result = self.run_script("open")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("health check passed", result.stdout)
        self.assert_no_controller_stop()

    def test_close_stops_backend_even_if_controller_absent(self):
        self.change_unit("web", ActiveState="active", SubState="running")
        result = self.run_script("close")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(["sudo", "/usr/bin/systemctl", "stop", "pi-jukebox-web.service"],
                      self.privileged())
        self.assert_no_controller_stop()
        self.assertEqual(self.load()["web"]["ActiveState"], "inactive")

    def test_close_refuses_foreign_unit_without_stopping_backend(self):
        self.change_unit("window", LoadState="loaded", Transient="no",
                         Description="Foreign controller", ActiveState="active")
        result = self.run_script("close")
        self.assertNotEqual(result.returncode, 0)
        self.assert_no_controller_stop()
        self.assertNotIn(["sudo", "/usr/bin/systemctl", "stop", "pi-jukebox-web.service"],
                         self.privileged())

    def test_failed_controller_stop_still_attempts_backend_stop_but_fails(self):
        self.assertEqual(self.run_script("open").returncode, 0)
        self.change(controller_stop_fail=True, calls=[])
        result = self.run_script("close")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(["sudo", "/usr/bin/systemctl", "stop", "pi-jukebox-web.service"],
                      self.privileged())
        self.assertNotIn("service is stopped", result.stdout)

    def test_close_and_manual_never_claim_success_if_stop_fails(self):
        for flag in ("web_stop_fail", "web_still_running", "web_still_pending"):
            for action in ("close", "manual"):
                with self.subTest(flag=flag, action=action):
                    self.change_unit("web", ActiveState="inactive", SubState="dead", Job="")
                    settings = {
                        "web_stop_fail": False, "web_still_running": False,
                        "web_still_pending": False, "calls": [],
                    }
                    settings[flag] = True
                    self.change(**settings)
                    result = self.run_script(action)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertNotIn("service is stopped", result.stdout)
                    self.assertNotIn(["sudo", "/usr/bin/systemctl", "disable", "--now",
                                      "pi-jukebox-web.service"], self.privileged())

    def test_manual_closes_owned_window_and_disables_web_only(self):
        self.assertEqual(self.run_script("open").returncode, 0)
        self.change_unit("web", UnitFileState="enabled")
        self.change(calls=[])
        result = self.run_script("manual")
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = self.privileged()
        self.assertEqual(calls, [
            ["sudo", "-v"],
            ["sudo", "/usr/bin/systemctl", "stop", "pi-jukebox-web-window.service"],
            ["sudo", "/usr/bin/systemctl", "stop", "pi-jukebox-web.service"],
            ["sudo", "/usr/bin/systemctl", "disable", "--now", "pi-jukebox-web.service"],
        ])
        self.assertEqual(self.load()["web"]["UnitFileState"], "disabled")

    def test_manual_refuses_also_and_failed_disable(self):
        self.change(unit_text="[Install]\nAlso=pi-jukebox.service\n")
        result = self.run_script("manual")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.privileged(), [])
        self.change(unit_text="[Install]\nWantedBy=multi-user.target\n", disable_fail=True)
        result = self.run_script("manual")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("disabled at boot", result.stdout)

    def test_status_is_read_only_and_does_not_claim_http_health(self):
        result = self.run_script("status")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("does not test HTTP health", result.stdout)
        self.assertEqual(self.privileged(), [])
        self.assertFalse((self.home / ".local").exists())

    def test_service_owner_and_private_lock_directory_are_required(self):
        self.change_unit("web", User="different-user")
        self.assertNotEqual(self.run_script("open").returncode, 0)
        self.assertEqual(self.privileged(), [])
        self.change_unit("web", User="piuser")
        self.home.chmod(0o777)
        self.assertNotEqual(self.run_script("open").returncode, 0)
        self.assertEqual(self.privileged(), [])

    def test_writable_home_ancestor_or_symlinked_lock_dir_is_rejected(self):
        self.home.parent.chmod(0o777)
        self.assertNotEqual(self.run_script("open").returncode, 0)
        self.assertEqual(self.privileged(), [])
        self.home.parent.chmod(0o700)
        (self.home / ".local").symlink_to(self.home.parent, target_is_directory=True)
        self.assertNotEqual(self.run_script("open").returncode, 0)
        self.assertEqual(self.privileged(), [])

    def test_unloaded_backend_or_sudo_denial_never_start_controller(self):
        self.change_unit("web", LoadState="not-found")
        self.assertNotEqual(self.run_script("open").returncode, 0)
        self.assertEqual(self.privileged(), [])
        self.change_unit("web", LoadState="loaded")
        self.change(sudo_fail=True)
        self.assertNotEqual(self.run_script("open").returncode, 0)
        self.assertEqual(self.privileged(), [["sudo", "-v"]])

    def test_concurrent_open_requests_do_not_close_each_other(self):
        self.change(start_delay=0.3)
        processes = [
            subprocess.Popen([BASH, str(SCRIPT), "open"], env=self.env,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            for _ in range(2)
        ]
        results = []
        for process in processes:
            stdout, stderr = process.communicate(timeout=20)
            results.append((process.returncode, stdout, stderr))
        self.assertEqual(sorted(result[0] == 0 for result in results), [False, True])
        self.assertEqual(len([call for call in self.privileged()
                              if call[1:2] == ["/usr/bin/systemd-run"]]), 1)
        self.assert_no_controller_stop()
        self.assertEqual(self.load()["web"]["ActiveState"], "active")

    def test_close_waits_for_start_to_finish_then_closes_that_window(self):
        self.change(start_delay=0.5)
        opener = subprocess.Popen(
            [BASH, str(SCRIPT), "open"], env=self.env,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        self.addCleanup(lambda: opener.poll() is None and opener.kill())
        deadline = time.monotonic() + 10
        while not Path(self.env["FAKE_STARTED"]).exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertTrue(Path(self.env["FAKE_STARTED"]).exists(), "open did not reach systemd-run")
        closed = self.run_script("close")
        stdout, stderr = opener.communicate(timeout=20)
        self.assertEqual(opener.returncode, 0, stderr)
        self.assertEqual(closed.returncode, 0, closed.stderr)
        self.assertEqual(self.load()["web"]["ActiveState"], "inactive")
        self.assertEqual(self.load()["window"]["LoadState"], "not-found")


if __name__ == "__main__":
    unittest.main()

"""Web security and filesystem regressions, using a local Flask test client."""
from concurrent.futures import ThreadPoolExecutor
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
try:
    from webui.app import create_app
    from webui.server import server_options
    from werkzeug.security import generate_password_hash
except ImportError:
    create_app = None


def wav_bytes(frames=800):
    stream = io.BytesIO()
    with wave.open(stream, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(8000)
        audio.writeframes(b"\0\0" * frames)
    return stream.getvalue()


@unittest.skipUnless(create_app, "Install requirements_web.txt in a Linux/WSL environment")
class WebTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.folder = self.root / "music" / "001"
        self.folder.mkdir(parents=True)
        (self.root / "mappings.cfg").write_text("# Local tags\nABC=001\nDEFAULT=001\n")
        self.config = dict(
            TESTING=True, SECRET_KEY="a" * 48,
            PASSWORD_HASH=generate_password_hash("test-password", method="pbkdf2:sha256:1000"),
            TRUSTED_HOSTS=["localhost"], SESSION_COOKIE_SECURE=False,
        )
        self.app = create_app(self.root, self.config)
        self.client = self.app.test_client()
        self.login()

    def login(self, client=None):
        client = client or self.client
        client.get("/login")
        with client.session_transaction() as session:
            token = session["csrf_token"]
        response = client.post("/login", data={"csrf_token": token, "password": "test-password"})
        self.assertEqual(response.status_code, 302)
        with client.session_transaction() as session:
            self.token = session["csrf_token"]

    def headers(self, **values):
        return {"X-CSRF-Token": self.token, **values}

    def upload(self, files, client=None):
        response = (client or self.client).post("/api/uploads", headers=self.headers(), data={
            "folder": "001",
            "files": [(io.BytesIO(content), name) for name, content in files],
        })
        # Werkzeug's test request builder may spool the multipart body to disk.
        response.request.environ["wsgi.input"].close()
        return response

    def revision(self):
        return self.client.get("/api/mappings").json["revision"]

    def test_authentication_required_for_library_reader_and_mutations(self):
        anonymous = self.app.test_client()
        for path in ("/api/library", "/api/reader", "/api/mappings"):
            self.assertEqual(anonymous.get(path).status_code, 401)
        self.assertEqual(anonymous.post("/api/uploads").status_code, 401)
        self.assertEqual(anonymous.get("/").status_code, 302)

    def test_login_csrf_and_throttling(self):
        client = self.app.test_client()
        self.assertEqual(client.post("/login", data={"password": "bad"}).status_code, 403)
        client.get("/login")
        with client.session_transaction() as session:
            token = session["csrf_token"]
        for _ in range(5):
            self.assertEqual(client.post("/login", data={"csrf_token": token, "password": "bad"}).status_code, 401)
        self.assertEqual(client.post("/login", data={"csrf_token": token, "password": "bad"}).status_code, 429)

    def test_login_rotates_session_and_csrf(self):
        client = self.app.test_client()
        client.get("/login")
        with client.session_transaction() as session:
            old = session["csrf_token"]
            session["arbitrary"] = "remove me"
        self.login(client)
        with client.session_transaction() as session:
            self.assertNotEqual(old, session["csrf_token"])
            self.assertNotIn("arbitrary", session)

    def test_csrf_origin_and_untrusted_hosts_rejected(self):
        self.assertEqual(self.client.post("/api/folders", json={"name": "new"}).status_code, 403)
        response = self.client.post(
            "/api/folders", json={"name": "new"},
            headers=self.headers(Origin="http://evil.invalid"),
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.get("/api/library", headers={"Host": "evil.invalid"}).status_code, 400)
        self.assertEqual(self.client.post("/logout").status_code, 403)

    def test_security_headers_and_secure_cookie(self):
        response = self.client.get("/")
        self.assertIn("frame-ancestors 'none'", response.headers["Content-Security-Policy"])
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        app = create_app(self.root, {**self.config, "SESSION_COOKIE_SECURE": True})
        response = app.test_client().get("/login", base_url="https://localhost")
        self.assertIn("Secure", response.headers["Set-Cookie"])
        self.assertIn("HttpOnly", response.headers["Set-Cookie"])
        self.assertIn("SameSite=Strict", response.headers["Set-Cookie"])

    def test_missing_or_plaintext_secrets_fail_startup(self):
        for settings in ({"SECRET_KEY": None}, {"PASSWORD_HASH": "plaintext-password"}):
            with self.assertRaises(ValueError):
                create_app(self.root, {**self.config, **settings})

    def test_templates_and_assets_are_served(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Music library", response.data)
        self.assertIn(b"csrf-token", response.data)
        for path in ("/static/app.css", "/static/app.js"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            response.close()

    def test_library_lists_audio_and_excludes_hidden_or_linked_entries(self):
        (self.folder / "01-song.mp3").write_bytes(b"existing")
        (self.folder / "private.env").write_text("not listed")
        response = self.client.get("/api/library")
        self.assertEqual(response.json["folders"][0]["tracks"], [{"name": "01-song.mp3", "bytes": 8}])
        self.assertIn(".mp3", response.json["allowed_extensions"])

    @unittest.skipUnless(os.name == "posix", "Requires Linux directory-relative filesystem APIs")
    def test_folder_creation_validates_names_and_preserves_existing_folder(self):
        self.assertEqual(self.client.post("/api/folders", headers=self.headers(), json={"name": "Stories"}).status_code, 201)
        self.assertEqual(self.client.post("/api/folders", headers=self.headers(), json={"name": "Stories"}).status_code, 409)
        for name in ("../outside", "/tmp", ".hidden", r"a\b"):
            self.assertEqual(self.client.post("/api/folders", headers=self.headers(), json={"name": name}).status_code, 400)

    @unittest.skipUnless(os.name == "posix", "Requires Linux directory-relative filesystem APIs")
    def test_upload_valid_audio_sanitizes_and_never_overwrites(self):
        self.assertEqual(self.upload([("a song.wav", wav_bytes())]).status_code, 201)
        song = self.folder / "a_song.wav"
        self.assertEqual(song.read_bytes(), wav_bytes())
        self.assertEqual(self.upload([("a song.wav", wav_bytes())]).status_code, 409)
        self.assertEqual(song.read_bytes(), wav_bytes())
        self.assertFalse(list(self.folder.glob(".upload-*")))

    @unittest.skipUnless(os.name == "posix", "Requires Linux directory-relative filesystem APIs")
    def test_invalid_format_and_paths_leave_no_partial_files(self):
        for name, content in (("bad.mp3", b"not audio"), ("wrong.mp3", wav_bytes()), ("../escape.wav", wav_bytes()), ("bad.txt", b"text")):
            self.assertEqual(self.upload([(name, content)]).status_code, 400)
            self.assertEqual(list(self.folder.iterdir()), [])

    @unittest.skipUnless(os.name == "posix", "Requires Linux directory-relative filesystem APIs")
    def test_upload_larger_than_multipart_buffer_succeeds(self):
        content = wav_bytes(frames=600000)
        self.assertEqual(self.upload([("large.wav", content)]).status_code, 201)
        self.assertEqual((self.folder / "large.wav").read_bytes(), content)

    @unittest.skipUnless(os.name == "posix", "Requires Linux directory-relative filesystem APIs")
    def test_failed_batch_is_not_published(self):
        response = self.upload([("good.wav", wav_bytes()), ("bad.wav", b"broken")])
        self.assertEqual(response.status_code, 400)
        self.assertEqual(list(self.folder.iterdir()), [])

    @unittest.skipUnless(os.name == "posix", "Requires Linux directory-relative filesystem APIs")
    def test_request_spooling_failure_leaves_existing_music_untouched(self):
        existing = self.folder / "keep.mp3"
        existing.write_bytes(b"existing song")
        with patch("flask.wrappers.Request._get_file_stream", side_effect=OSError("temporary buffer full")):
            response = self.upload([("new.wav", wav_bytes())])
        self.assertEqual(response.status_code, 507)
        self.assertEqual(existing.read_bytes(), b"existing song")
        self.assertEqual(list(self.folder.iterdir()), [existing])

    def test_service_isolates_request_buffers_and_bounds_memory(self):
        service = (Path(__file__).resolve().parents[1] / "scripts/pi-jukebox-web.service").read_text()
        self.assertIn("TemporaryFileSystem=/tmp:rw,nosuid,nodev,noexec,size=320M", service)
        self.assertIn("Environment=TMPDIR=/tmp", service)
        self.assertIn("MemoryMax=384M", service)
        self.assertIn("MemorySwapMax=0", service)

    @unittest.skipUnless(os.name == "posix", "Requires Linux directory-relative filesystem APIs")
    def test_limits_duplicate_names_and_disk_reserve(self):
        self.app.config["MAX_FILE_BYTES"] = 10
        self.assertEqual(self.upload([("large.wav", wav_bytes())]).status_code, 400)
        self.assertEqual(list(self.folder.iterdir()), [])
        self.app.config["MAX_FILE_BYTES"] = 64000000
        self.assertEqual(self.upload([("same.wav", wav_bytes()), ("same.wav", wav_bytes())]).status_code, 400)
        self.app.config["DISK_RESERVE_BYTES"] = 10 ** 20
        self.assertEqual(self.upload([("song.wav", wav_bytes())]).status_code, 507)
        self.assertEqual(list(self.folder.iterdir()), [])

    @unittest.skipUnless(os.name == "posix", "Requires Linux directory-relative filesystem APIs")
    def test_symlinked_folder_root_and_filename_are_rejected(self):
        outside = self.root / "outside"
        outside.mkdir()
        (self.root / "music" / "linked").symlink_to(outside, target_is_directory=True)
        response = self.client.post("/api/uploads", headers=self.headers(), data={
            "folder": "linked", "files": (io.BytesIO(wav_bytes()), "new.wav"),
        })
        self.assertEqual(response.status_code, 400)
        (self.folder / "existing.wav").symlink_to(outside / "private")
        self.assertEqual(self.upload([("existing.wav", wav_bytes())]).status_code, 409)
        self.assertEqual(list(outside.iterdir()), [])
        linked = self.root / "dev"
        linked.mkdir()
        (linked / "music").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ValueError):
            create_app(linked, self.config)

    @unittest.skipUnless(os.name == "posix", "Requires Linux directory-relative filesystem APIs")
    def test_concurrent_upload_collision_publishes_one_complete_song(self):
        clients = [self.app.test_client(), self.app.test_client()]
        for client in clients:
            self.login(client)
        # Each independent authenticated session has its own CSRF token.
        def send(client):
            with client.session_transaction() as session:
                token = session["csrf_token"]
            return client.post("/api/uploads", headers={"X-CSRF-Token": token}, data={
                "folder": "001", "files": (io.BytesIO(wav_bytes()), "same.wav"),
            }).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(send, clients)), [201, 409])
        self.assertEqual((self.folder / "same.wav").read_bytes(), wav_bytes())

    def test_mapping_save_edit_and_conflict_require_revision(self):
        self.assertEqual(self.client.post("/api/mappings", headers=self.headers(), json={"uid": "DEF", "folder": "001"}).status_code, 400)
        revision = self.revision()
        response = self.client.post("/api/mappings", headers=self.headers(), json={"uid": "DEF", "folder": "001", "revision": revision})
        self.assertEqual(response.status_code, 201)
        response = self.client.post("/api/mappings", headers=self.headers(), json={"uid": "123", "folder": "001", "revision": revision})
        self.assertEqual(response.status_code, 409)
        response = self.client.post("/api/mappings", headers=self.headers(), json={"uid": "ABC", "previous_uid": "ABC", "folder": "001", "revision": self.revision()})
        self.assertEqual(response.status_code, 201)

    def test_reader_capture_requires_heartbeat_and_matching_cancel(self):
        self.assertEqual(self.client.get("/api/reader").json["available"], False)
        self.assertEqual(self.client.post("/api/reader/capture", headers=self.headers()).status_code, 409)
        bridge = self.app.extensions["jukebox_reader"]
        bridge.publish(None, force=True)
        response = self.client.post("/api/reader/capture", headers=self.headers())
        self.assertEqual(response.status_code, 202)
        self.assertEqual(self.client.delete("/api/reader/capture", headers=self.headers(), json={"request_id": "wrong"}).status_code, 409)
        self.assertEqual(self.client.delete("/api/reader/capture", headers=self.headers(), json={"request_id": response.json["request_id"]}).status_code, 200)

    def test_server_defaults_and_proxy_guards(self):
        with patch.dict(os.environ, {}, clear=True):
            options = server_options()
            self.assertEqual(options["host"], "127.0.0.1")
            self.assertNotIn("trusted_proxy", options)
            from waitress.adjustments import Adjustments
            self.assertEqual(Adjustments(**options).threads, 4)
        for env in (
            {"JUKEBOX_WEB_BIND": "0.0.0.0"},
            {"JUKEBOX_WEB_TRUST_PROXY": "1"},
            {"JUKEBOX_WEB_PORT": "80"},
            {"JUKEBOX_WEB_SECURE_COOKIE": "1"},
        ):
            with patch.dict(os.environ, env, clear=True):
                with self.assertRaises(ValueError):
                    server_options()
        with patch.dict(os.environ, {"JUKEBOX_WEB_TRUST_PROXY": "1", "JUKEBOX_WEB_SECURE_COOKIE": "1"}, clear=True):
            self.assertEqual(server_options()["trusted_proxy"], "127.0.0.1")

    def test_documented_http_settings_keep_loopback_and_ignore_proxy_headers(self):
        env = {
            "JUKEBOX_WEB_BIND": "127.0.0.1",
            "JUKEBOX_WEB_SECURE_COOKIE": "0",
            "JUKEBOX_WEB_TRUST_PROXY": "0",
            "JUKEBOX_WEB_ALLOW_HTTP_LAN": "1",
        }
        with patch.dict(os.environ, env, clear=True):
            options = server_options()
            self.assertEqual(options["host"], "127.0.0.1")
            self.assertNotIn("trusted_proxy", options)
            self.assertNotIn("trusted_proxy_headers", options)
            self.assertTrue(options["clear_untrusted_proxy_headers"])
            from waitress.adjustments import Adjustments
            self.assertEqual(Adjustments(**options).threads, 4)
        with patch.dict(os.environ, {**env, "JUKEBOX_WEB_TRUST_PROXY": "1"}, clear=True):
            with self.assertRaises(ValueError):
                server_options()


if __name__ == "__main__":
    unittest.main()

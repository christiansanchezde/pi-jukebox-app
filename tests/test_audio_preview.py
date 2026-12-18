"""Browser preview streams must remain authenticated and inside the music tree."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from webui.app import create_app
from werkzeug.security import generate_password_hash


class AudioPreviewTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.folder = self.root / "music/001"
        self.folder.mkdir(parents=True)
        self.content = b"sample-audio-bytes-for-streaming"
        (self.folder / "01-song.mp3").write_bytes(self.content)
        self.app = create_app(self.root, {
            "TESTING": True, "SECRET_KEY": "a" * 48,
            "PASSWORD_HASH": generate_password_hash("test-password", method="pbkdf2:sha256:1000"),
            "TRUSTED_HOSTS": ["localhost"], "SESSION_COOKIE_SECURE": False,
        })
        self.client = self.app.test_client()
        with self.client.session_transaction() as session:
            session["authenticated"] = True
            session["csrf_token"] = "test-token"
        self.url = "/api/audio/001/01-song.mp3"

    def test_full_audio_stream_is_authenticated_and_not_cached(self):
        with self.client.get(self.url) as response:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data, self.content)
            self.assertEqual(response.content_length, len(self.content))
            self.assertEqual(response.mimetype, "audio/mpeg")
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
            self.assertIn("media-src 'self'", response.headers["Content-Security-Policy"])
        anonymous = self.app.test_client()
        self.assertEqual(anonymous.get(self.url).status_code, 401)
        self.assertEqual(anonymous.head(self.url).status_code, 401)
        self.assertEqual(anonymous.get(self.url, headers={"Range": "bytes=0-3"}).status_code, 401)

    def test_head_and_ranges_support_seeking(self):
        with self.client.head(self.url) as response:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data, b"")
            self.assertEqual(response.content_length, len(self.content))
        for value, expected in (
            ("bytes=0-3", self.content[:4]),
            ("bytes=4-", self.content[4:]),
            ("bytes=-5", self.content[-5:]),
        ):
            with self.subTest(range=value), self.client.get(self.url, headers={"Range": value}) as response:
                self.assertEqual(response.status_code, 206)
                self.assertEqual(response.data, expected)
                self.assertEqual(response.headers["Accept-Ranges"], "bytes")
                self.assertEqual(response.content_length, len(expected))

    def test_invalid_range_is_416_and_closes_file(self):
        with self.client.get(self.url, headers={"Range": "bytes=9999-10000"}) as response:
            self.assertEqual(response.status_code, 416)

    def test_unsafe_names_missing_and_non_audio_files_are_not_served(self):
        (self.folder / "private.env").write_text("not audio")
        (self.folder / ".hidden.mp3").write_bytes(self.content)
        (self.folder / "directory.mp3").mkdir()
        for path, expected in (
            ("/api/audio/001/private.env", 400),
            ("/api/audio/001/.hidden.mp3", 400),
            ("/api/audio/001/missing.mp3", 404),
            ("/api/audio/002/01-song.mp3", 404),
            ("/api/audio/001/directory.mp3", 400),
            ("/api/audio/../01-song.mp3", 400),
            ("/api/audio/001/a%5Cb.mp3", 400),
            ("/api/audio/001/..%2Fprivate.env", 404),
        ):
            with self.subTest(path=path), self.client.get(path) as response:
                self.assertEqual(response.status_code, expected)

    @unittest.skipUnless(os.name == "posix", "Requires symlinks and FIFOs")
    def test_symlinks_fifos_and_replaced_music_root_are_rejected(self):
        outside = self.root / "outside.mp3"
        outside.write_bytes(b"outside")
        (self.folder / "linked.mp3").symlink_to(outside)
        (self.root / "music/linked").symlink_to(self.folder, target_is_directory=True)
        os.mkfifo(self.folder / "pipe.mp3")
        for url in (
            "/api/audio/001/linked.mp3", "/api/audio/linked/01-song.mp3", "/api/audio/001/pipe.mp3",
        ):
            with self.subTest(url=url), self.client.get(url) as response:
                self.assertEqual(response.status_code, 400)
        (self.root / "music").rename(self.root / "old-music")
        (self.root / "music").symlink_to(self.root / "old-music", target_is_directory=True)
        with self.client.get(self.url) as response:
            self.assertEqual(response.status_code, 400)

    def test_stream_closes_on_head_and_interrupted_response(self):
        import webui.audio as audio
        original = os.fdopen
        opened = []
        def recording(*args, **kwargs):
            stream = original(*args, **kwargs)
            opened.append(stream)
            return stream
        with patch.object(audio.os, "fdopen", recording):
            response = self.client.get(self.url, buffered=False)
            next(iter(response.response))
            response.close()
            self.assertTrue(opened[-1].closed)
            response = self.client.head(self.url)
            response.close()
            self.assertTrue(opened[-1].closed)

    def test_preview_does_not_touch_player_reader_or_mappings(self):
        mappings = self.root / "mappings.cfg"
        mappings.write_text("ABC=001\n")
        runtime_before = {path.name: path.read_bytes() for path in (self.root / ".runtime").iterdir()}
        with patch("webui.app.ReaderBridge.start_capture", side_effect=AssertionError("No reader access")):
            with self.client.get(self.url) as response:
                self.assertEqual(response.status_code, 200)
        self.assertEqual(mappings.read_text(), "ABC=001\n")
        self.assertEqual(
            {path.name: path.read_bytes() for path in (self.root / ".runtime").iterdir()},
            runtime_before,
        )


if __name__ == "__main__":
    unittest.main()

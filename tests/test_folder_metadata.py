"""Folder annotations must never rename music or rewrite card assignments."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from webui.app import create_app
from webui.library_metadata import MAX_BYTES, MetadataStore
from werkzeug.security import generate_password_hash


class FolderMetadataTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.folder = self.root / "music/001"
        self.folder.mkdir(parents=True)
        (self.folder / "song.mp3").write_bytes(b"existing song")
        self.mapping = self.root / "mappings.cfg"
        self.mapping.write_text("A1B2C3D4=001\nDEFAULT=001\n")
        self.path = self.root / ".library-metadata.json"
        self.store = MetadataStore(self.path)
        self.app = create_app(self.root, {
            "TESTING": True, "SECRET_KEY": "a" * 48,
            "PASSWORD_HASH": generate_password_hash("test-password", method="pbkdf2:sha256:1000"),
            "TRUSTED_HOSTS": ["localhost"], "SESSION_COOKIE_SECURE": False,
        })
        self.client = self.app.test_client()
        with self.client.session_transaction() as session:
            session["authenticated"] = True
            session["csrf_token"] = "test-token"

    def library(self):
        response = self.client.get("/api/library")
        self.assertEqual(response.status_code, 200)
        return response.json

    def save(self, title="Bedtime stories", description="Quiet songs.", revision=None, headers=None):
        return self.client.post("/api/folders/001/metadata", json={
            "title": title, "description": description,
            "revision": revision if revision is not None else self.library()["metadata_revision"],
        }, headers=headers if headers is not None else {"X-CSRF-Token": "test-token"})

    def test_absent_metadata_falls_back_without_creating_metadata(self):
        result = self.library()
        self.assertEqual(result["folders"][0]["name"], "001")
        self.assertEqual(result["folders"][0]["display_name"], "001")
        self.assertEqual(result["folders"][0]["description"], "")
        self.assertEqual(result["metadata_revision"], hashlib.sha256(b"").hexdigest())
        self.assertIsNone(result["metadata_warning"])
        self.assertFalse(self.path.exists())

    def test_annotations_persist_without_renaming_or_changing_audio_or_mappings(self):
        old_mapping = self.mapping.read_bytes()
        old_song = (self.folder / "song.mp3").read_bytes()
        result = self.save()
        self.assertEqual(result.status_code, 200)
        folder = self.library()["folders"][0]
        self.assertEqual(folder["name"], "001")
        self.assertEqual(folder["display_name"], "Bedtime stories")
        self.assertEqual(folder["description"], "Quiet songs.")
        self.assertEqual(self.mapping.read_bytes(), old_mapping)
        self.assertEqual((self.folder / "song.mp3").read_bytes(), old_song)
        self.assertEqual(MetadataStore(self.path).snapshot()[0]["001"]["title"], "Bedtime stories")
        if os.name == "posix":
            self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_clearing_annotations_does_not_delete_folder(self):
        self.assertEqual(self.save().status_code, 200)
        self.assertEqual(self.save(title="", description="").status_code, 200)
        self.assertEqual(self.library()["folders"][0]["display_name"], "001")
        self.assertTrue(self.folder.is_dir())
        self.assertTrue((self.folder / "song.mp3").is_file())

    def test_stale_revision_is_a_conflict_and_never_overwrites(self):
        revision = self.library()["metadata_revision"]
        self.assertEqual(self.save(revision=revision).status_code, 200)
        response = self.save(title="Other title", revision=revision)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.library()["folders"][0]["display_name"], "Bedtime stories")

    def test_authentication_csrf_and_origin_are_required(self):
        anonymous = self.app.test_client()
        self.assertEqual(anonymous.post("/api/folders/001/metadata", json={}).status_code, 401)
        self.assertEqual(self.save(headers={}).status_code, 403)
        self.assertEqual(self.save(headers={
            "X-CSRF-Token": "test-token", "Origin": "https://evil.invalid",
        }).status_code, 403)

    def test_limits_types_control_characters_and_schema(self):
        for title, description in (
            ("x" * 81, ""), ("", "x" * 1001), (None, ""), ("", []),
            ("two\nlines", ""), ("nul\0title", ""), ("", "nul\0description"),
        ):
            with self.subTest(title=repr(title)[:40]):
                self.assertEqual(self.save(title=title, description=description).status_code, 400)
        response = self.client.post("/api/folders/001/metadata", json={
            "title": "Title", "description": "", "revision": "a" * 64, "name": "renamed",
        }, headers={"X-CSRF-Token": "test-token"})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(self.path.exists())

    def test_metadata_request_has_a_small_independent_body_limit(self):
        self.assertEqual(self.save(description="x" * (17 * 1024)).status_code, 413)
        self.assertFalse(self.path.exists())

    def test_corrupt_or_oversized_metadata_preserved_and_library_still_available(self):
        for raw in (
            b"{not-json", b"\xff", b"x" * (MAX_BYTES + 1),
            b'{"version":1,"folders":{},"folders":{}}',
            b'{"version":true,"folders":{}}',
            b'{"version":1,"folders":{"../outside":{"title":"","description":""}}}',
        ):
            with self.subTest(raw=raw[:60]):
                self.path.write_bytes(raw)
                library = self.library()
                self.assertEqual(library["folders"][0]["display_name"], "001")
                self.assertIsNone(library["metadata_revision"])
                self.assertIsNotNone(library["metadata_warning"])
                self.assertEqual(self.save(revision="a" * 64).status_code, 400)
                self.assertEqual(self.path.read_bytes(), raw)

    @unittest.skipUnless(os.name == "posix", "Requires symlinks")
    def test_symlink_metadata_lock_and_music_folder_are_rejected(self):
        outside = self.root / "outside.json"
        outside.write_text('{"version":1,"folders":{}}')
        self.path.symlink_to(outside)
        self.assertIsNotNone(self.library()["metadata_warning"])
        self.assertEqual(self.save(revision="a" * 64).status_code, 400)
        self.assertTrue(self.path.is_symlink())
        self.path.unlink()
        lock = self.root / ".library-metadata.lock"
        lock.unlink()
        lock.symlink_to(outside)
        self.assertIsNotNone(self.library()["metadata_warning"])
        lock.unlink()
        (self.root / "music/linked").symlink_to(self.folder, target_is_directory=True)
        response = self.client.post("/api/folders/linked/metadata", json={
            "title": "Title", "description": "", "revision": "a" * 64,
        }, headers={"X-CSRF-Token": "test-token"})
        self.assertEqual(response.status_code, 400)

    def test_missing_folder_cannot_receive_metadata(self):
        response = self.client.post("/api/folders/002/metadata", json={
            "title": "Title", "description": "", "revision": "a" * 64,
        }, headers={"X-CSRF-Token": "test-token"})
        self.assertEqual(response.status_code, 404)
        self.assertFalse(self.path.exists())

    def test_html_is_plain_text_and_unicode_is_preserved(self):
        title = '<img src=x onerror="alert(1)">'
        self.assertEqual(self.save(title=title, description="Música 🎵").status_code, 200)
        folder = self.library()["folders"][0]
        self.assertEqual(folder["display_name"], title)
        self.assertEqual(folder["description"], "Música 🎵")
        self.assertEqual(json.loads(self.path.read_text())["folders"]["001"]["title"], title)

    def test_separate_instances_serialize_concurrent_edits(self):
        revision = self.store.snapshot()[1]
        def update(index):
            try:
                MetadataStore(self.path).update("001", f"Title {index}", "", revision)
                return "saved"
            except FileExistsError:
                return "conflict"
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(update, range(2)))
        self.assertCountEqual(results, ["saved", "conflict"])
        self.assertIsNone(self.store.snapshot()[2])


if __name__ == "__main__":
    unittest.main()

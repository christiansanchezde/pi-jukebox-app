"""Mapping validation, revisions, atomic persistence, and concurrent writers."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from jukebox_library import MappingStore, folder_name, tag_uid


class MappingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "mappings.cfg"
        self.path.write_text("# Keep this comment\nABC=001\nDEFAULT=default\n")
        self.store = MappingStore(self.path)

    def test_normalizes_uid_and_rejects_unsafe_folders(self):
        self.assertEqual(tag_uid(" abc "), "ABC")
        self.assertEqual(folder_name("Bedtime stories"), "Bedtime stories")
        for name in ("../music", "a/b", r"a\b", ".hidden", "", "trailing."):
            with self.assertRaises(ValueError):
                folder_name(name)

    def test_updates_preserve_comments_and_default(self):
        self.store.update("ABC", "002", previous_uid="ABC", revision=self.store.revision())
        self.assertEqual(self.store.load(), ({"ABC": "002"}, "default"))
        self.assertIn("# Keep this comment", self.path.read_text())
        self.assertFalse(list(self.path.parent.glob(".jukebox-*")))

    def test_uid_rename_and_duplicate_conflict(self):
        self.store.update("DEF", "003", previous_uid="ABC")
        with self.assertRaises(FileExistsError):
            self.store.update("DEF", "004")
        self.assertEqual(self.store.load()[0], {"DEF": "003"})

    def test_stale_revision_does_not_lose_changes(self):
        revision = self.store.revision()
        self.store.update("DEF", "003", revision=revision)
        with self.assertRaises(FileExistsError):
            self.store.remove("ABC", revision=revision)
        self.assertIn("ABC", self.store.load()[0])

    def test_duplicate_or_malformed_file_is_rejected(self):
        for text in ("ABC=001\nabc=002\n", "DEFAULT=one\nDEFAULT=two\n", "invalid line\n"):
            self.path.write_text(text)
            with self.assertRaises(ValueError):
                self.store.load()

    def test_remove_mapping_does_not_touch_music(self):
        song = self.path.parent / "music" / "001" / "keep.mp3"
        song.parent.mkdir(parents=True)
        song.write_bytes(b"existing audio")
        self.store.remove("ABC")
        self.assertEqual(song.read_bytes(), b"existing audio")
        self.assertEqual(self.store.load(), ({}, "default"))

    @unittest.skipUnless(os.name == "posix", "Independent writers use Linux flock")
    def test_competing_writers_only_one_can_use_revision(self):
        revision = self.store.revision()
        def save(uid):
            try:
                MappingStore(self.path).update(uid, "003", revision=revision)
                return True
            except FileExistsError:
                return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(save, ("DEF", "123")))
        self.assertEqual(sum(results), 1)
        self.assertEqual(len(self.store.load()[0]), 2)


if __name__ == "__main__":
    unittest.main()

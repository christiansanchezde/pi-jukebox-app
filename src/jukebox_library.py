"""Hardware-independent music paths and atomic RFID-to-folder mappings."""
import os
from contextlib import contextmanager
import hashlib
from pathlib import Path
import re
import tempfile
import threading


AUDIO_EXTS = (".mp3", ".wav", ".ogg", ".flac")


def folder_name(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 64:
        raise ValueError("Folder names must contain between 1 and 64 characters.")
    if (
        value.startswith(".") or value.endswith((" ", "."))
        or not all(character.isalnum() or character in " _-." for character in value)
    ):
        raise ValueError("Use letters, numbers, spaces, hyphens, underscores, or dots; no paths.")
    return value


def tag_uid(value):
    if not isinstance(value, str):
        raise ValueError("Enter an uppercase hexadecimal tag ID.")
    value = value.strip().upper()
    if value != "DEFAULT" and not re.fullmatch(r"[0-9A-F]{1,16}", value):
        raise ValueError("Tag IDs must contain 1 to 16 hexadecimal characters.")
    return value


def music_folder(root, name):
    root = Path(root)
    if root.is_symlink():
        raise ValueError("The web library cannot use a linked music directory.")
    path = root / folder_name(name)
    if path.is_symlink():
        raise ValueError("Linked music folders are not supported.")
    if path.resolve().parent != root.resolve():
        raise ValueError("Folder must be inside the music directory.")
    return path


def atomic_json(path, text):
    """Write a complete text document before replacing its destination."""
    path = Path(path)
    if path.is_symlink():
        raise ValueError("Refusing to replace a linked configuration file.")
    descriptor, temporary = tempfile.mkstemp(prefix=".jukebox-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


class MappingStore:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()

    def load(self):
        if self.path.is_symlink():
            raise ValueError("Linked mapping files are not supported.")
        mappings, default = {}, None
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return mappings, default
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                raise ValueError("Mapping lines must use UID=folder.")
            uid, folder = (item.strip() for item in line.split("=", 1))
            uid, folder = tag_uid(uid), folder_name(folder)
            if uid == "DEFAULT":
                if default is not None:
                    raise ValueError("Duplicate DEFAULT mapping.")
                default = folder
            else:
                if uid in mappings:
                    raise ValueError("Duplicate tag ID in mappings.")
                mappings[uid] = folder
        return mappings, default

    def revision(self):
        if self.path.is_symlink():
            raise ValueError("Linked mapping files are not supported.")
        try:
            content = self.path.read_bytes()
        except FileNotFoundError:
            content = b""
        return hashlib.sha256(content).hexdigest()

    @contextmanager
    def _locked(self):
        with self.lock:
            descriptor = None
            try:
                if os.name == "posix":
                    import fcntl
                    lock_path = self.path.with_name(".mappings.lock")
                    descriptor = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
                    fcntl.flock(descriptor, fcntl.LOCK_EX)
                yield
            finally:
                if descriptor is not None:
                    os.close(descriptor)

    def _check_revision(self, revision):
        if revision is not None and revision != self.revision():
            raise FileExistsError("Mappings changed in another session. Refresh and try again.")

    def _write(self, mappings, default):
        try:
            comments = [
                line for line in self.path.read_text(encoding="utf-8").splitlines()
                if not line.strip() or line.lstrip().startswith("#")
            ]
        except FileNotFoundError:
            comments = ["# RFID UID = folder inside music/"]
        text = "\n".join(comments) + "\n"
        text += "".join(f"{uid}={folder}\n" for uid, folder in sorted(mappings.items()))
        if default is not None:
            text += f"DEFAULT={default}\n"
        atomic_json(self.path, text)

    def update(self, uid, folder, previous_uid=None, revision=None):
        uid, folder = tag_uid(uid), folder_name(folder)
        with self._locked():
            self._check_revision(revision)
            mappings, default = self.load()
            if previous_uid is None and uid != "DEFAULT" and uid in mappings:
                raise FileExistsError("That tag ID already has a mapping. Edit it instead.")
            if previous_uid is not None:
                previous_uid = tag_uid(previous_uid)
                if previous_uid != "DEFAULT" and previous_uid not in mappings:
                    raise FileNotFoundError("The original tag mapping no longer exists.")
                if previous_uid != uid:
                    if uid == "DEFAULT" or previous_uid == "DEFAULT":
                        raise ValueError("Edit the default folder separately from tag IDs.")
                    if uid in mappings:
                        raise FileExistsError("That tag ID already has a mapping.")
                    del mappings[previous_uid]
            if uid == "DEFAULT":
                default = folder
            else:
                mappings[uid] = folder
            self._write(mappings, default)

    def remove(self, uid, revision=None):
        uid = tag_uid(uid)
        with self._locked():
            self._check_revision(revision)
            mappings, default = self.load()
            if uid == "DEFAULT":
                if default is None:
                    raise FileNotFoundError("The default mapping does not exist.")
                default = None
            else:
                if uid not in mappings:
                    raise FileNotFoundError("The tag mapping does not exist.")
                del mappings[uid]
            self._write(mappings, default)

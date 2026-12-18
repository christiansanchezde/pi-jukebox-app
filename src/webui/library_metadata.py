"""Optional folder annotations, independent of audio and RFID assignments."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import stat
import threading

from jukebox_library import atomic_json, folder_name


MAX_BYTES = 1024 * 1024
WARNING = "Folder details are unavailable. Existing music and card assignments are unchanged."


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate metadata field.")
        result[key] = value
    return result


def annotations(title, description):
    if not isinstance(title, str) or not isinstance(description, str):
        raise ValueError("Folder title and description must be text.")
    title = title.strip()
    description = description.replace("\r\n", "\n").replace("\r", "\n").strip()
    if len(title) > 80 or len(description) > 1000:
        raise ValueError("Use at most 80 characters for the title and 1000 for the description.")
    if any(ord(char) < 32 or ord(char) == 127 for char in title):
        raise ValueError("The folder title must be a single line of text.")
    if any((ord(char) < 32 and char not in "\n\t") or ord(char) == 127 for char in description):
        raise ValueError("The description contains unsupported control characters.")
    return {"title": title, "description": description}


class MetadataStore:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()

    @contextmanager
    def _locked(self):
        with self.lock:
            descriptor = None
            try:
                if os.name == "posix":
                    import fcntl
                    descriptor = os.open(
                        self.path.with_name(".library-metadata.lock"),
                        os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600,
                    )
                    if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                        raise ValueError("The metadata lock must be a regular file.")
                    fcntl.flock(descriptor, fcntl.LOCK_EX)
                yield
            finally:
                if descriptor is not None:
                    os.close(descriptor)

    def _read(self):
        if self.path.is_symlink():
            raise ValueError("Linked metadata files are not supported.")
        try:
            flags = os.O_RDONLY
            if os.name == "posix":
                flags |= os.O_NOFOLLOW | os.O_NONBLOCK
            descriptor = os.open(self.path, flags)
        except FileNotFoundError:
            return {}, hashlib.sha256(b"").hexdigest()
        with os.fdopen(descriptor, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise ValueError("Metadata must be a regular file.")
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("Metadata is too large.")
        document = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
        if (
            not isinstance(document, dict) or set(document) != {"version", "folders"}
            or type(document["version"]) is not int or document["version"] != 1
            or not isinstance(document["folders"], dict)
        ):
            raise ValueError("Invalid metadata format.")
        folders = {}
        for name, value in document["folders"].items():
            folder_name(name)
            if not isinstance(value, dict) or set(value) != {"title", "description"}:
                raise ValueError("Invalid folder details.")
            folders[name] = annotations(value["title"], value["description"])
        return folders, hashlib.sha256(raw).hexdigest()

    def snapshot(self):
        """Unreadable annotations never make the music library unavailable."""
        try:
            with self._locked():
                folders, revision = self._read()
                return folders, revision, None
        except (ValueError, OSError):
            return {}, None, WARNING

    def update(self, name, title, description, revision):
        name = folder_name(name)
        value = annotations(title, description)
        if not isinstance(revision, str) or len(revision) != 64:
            raise ValueError("Refresh the library before editing folder details.")
        with self._locked():
            try:
                folders, current = self._read()
            except (ValueError, OSError) as error:
                raise ValueError(WARNING + " Back up and repair the metadata file before editing.") from error
            if revision != current:
                raise FileExistsError("Folder details changed in another session. Refresh and review before saving.")
            if value["title"] or value["description"]:
                folders[name] = value
            else:
                folders.pop(name, None)
            text = json.dumps({"version": 1, "folders": folders}, ensure_ascii=False, indent=2) + "\n"
            if len(text.encode("utf-8")) > MAX_BYTES:
                raise ValueError("Metadata is too large.")
            atomic_json(self.path, text)
            return hashlib.sha256(text.encode("utf-8")).hexdigest()

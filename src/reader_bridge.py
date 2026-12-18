"""Local file IPC: only the playback process owns the physical RFID reader."""
import json
import math
from pathlib import Path
import re
import time
import threading
import uuid

from jukebox_library import atomic_json, tag_uid


class ReaderBridge:
    def __init__(self, base_dir, clock=time.time):
        self.directory = Path(base_dir) / ".runtime"
        if self.directory.is_symlink():
            raise ValueError("Linked runtime directories are not supported.")
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.state_path = self.directory / "reader.json"
        self.capture_path = self.directory / "capture.json"
        self.clock = clock
        self.last_uid = None
        self.seen_at = None
        self.last_write = 0
        self.previous = None
        self.instance_id = uuid.uuid4().hex
        self.capture_id = None
        self.capture_state = "idle"
        self.capture_uid = None
        self.learning = False
        self.hold_until_removed = False
        self.command_lock = threading.Lock()

    @staticmethod
    def _read(path):
        try:
            if path.is_symlink():
                return {}
            with path.open(encoding="utf-8") as stream:
                value = json.loads(stream.read(4096))
            return value if isinstance(value, dict) else {}
        except (OSError, ValueError):
            return {}

    def start_capture(self):
        with self.command_lock:
            status = self.status()
            if not status["available"]:
                raise FileExistsError("Reader unavailable. Start the updated playback process.")
            command = self._read(self.capture_path)
            expires = command.get("expires_at", 0)
            pending = (
                isinstance(expires, (int, float)) and math.isfinite(expires) and expires > self.clock()
                and not command.get("cancelled")
                and command.get("instance_id") == status.get("instance_id")
            )
            if command.get("request_id") == status.get("capture_id"):
                pending = status.get("capture_state") in ("waiting-removal", "armed") or status["learning"]
            if pending or status.get("learning"):
                raise FileExistsError("A tag capture is already in progress.")
            request_id = uuid.uuid4().hex
            atomic_json(self.capture_path, json.dumps({
                "request_id": request_id, "instance_id": status.get("instance_id"),
                "expires_at": self.clock() + 30,
            }))
            return request_id

    def stop_capture(self, request_id=None):
        with self.command_lock:
            command = self._read(self.capture_path)
            if not command:
                return
            if not isinstance(request_id, str) or request_id != command.get("request_id"):
                raise FileExistsError("The capture changed. Refresh before cancelling it.")
            command["cancelled"] = True
            atomic_json(self.capture_path, json.dumps(command))

    def capture_active(self, uid=None):
        """Acknowledge commands, require a fresh presentation, and mute until removal."""
        command = self._read(self.capture_path)
        expires = command.get("expires_at", 0)
        valid = (
            command.get("instance_id") == self.instance_id
            and isinstance(expires, (int, float))
            and math.isfinite(expires)
            and 0 < expires - self.clock() <= 31
            and isinstance(command.get("request_id"), str)
            and re.fullmatch(r"[0-9a-f]{32}", command["request_id"]) is not None
        )
        request_id = command.get("request_id")
        if valid and request_id != self.capture_id:
            self.capture_id, self.capture_uid = request_id, None
            if command.get("cancelled"):
                # A cancellation before start still needs a matching acknowledgement.
                self.capture_state = "cancelled"
                self.learning = False
            else:
                self.capture_state = "waiting-removal" if uid else "armed"
                self.learning = True
        if self.learning:
            if self.capture_state == "captured" and not command.get("cancelled"):
                # The deadline bounds waiting, not the lifetime of a captured result.
                self.learning = bool(uid)
            elif not valid or command.get("cancelled"):
                self.capture_state = "cancelled" if command.get("cancelled") else "timed-out"
                self.learning = False
                self.hold_until_removed = bool(uid)
            elif self.capture_state == "waiting-removal" and not uid:
                self.capture_state = "armed"
            elif self.capture_state == "armed" and uid:
                self.capture_uid = tag_uid(uid)
                self.capture_state = "captured"
        if not uid:
            self.hold_until_removed = False
        return self.learning or self.hold_until_removed

    def publish(self, uid, learning=False, available=True, force=False):
        now = self.clock()
        if uid:
            uid = tag_uid(uid)
            if uid == "DEFAULT":
                raise ValueError("DEFAULT is not a physical tag.")
            self.last_uid = uid
            self.seen_at = now
        snapshot = (uid, learning, available, self.capture_id, self.capture_state)
        if not force and snapshot == self.previous and now - self.last_write < 2:
            return
        atomic_json(self.state_path, json.dumps({
            "uid": uid, "last_uid": self.last_uid, "seen_at": self.seen_at,
            "learning": learning, "available": available, "updated_at": now,
            "instance_id": self.instance_id, "capture_id": self.capture_id,
            "capture_state": self.capture_state, "capture_uid": self.capture_uid,
        }))
        self.previous, self.last_write = snapshot, now

    def status(self):
        data = self._read(self.state_path)
        updated = data.get("updated_at", 0)
        fresh = (
            isinstance(updated, (float, int)) and math.isfinite(updated)
            and 0 <= self.clock() - updated <= 8
        )
        available = fresh and data.get("available") is True
        def valid_uid(value):
            try:
                return tag_uid(value) if value is not None and value != "DEFAULT" else None
            except ValueError:
                return None

        seen = data.get("seen_at")
        if not isinstance(seen, (int, float)) or not math.isfinite(seen):
            seen = None
        return {
            "available": available,
            "uid": valid_uid(data.get("uid")) if available else None,
            "last_uid": valid_uid(data.get("last_uid")),
            "seen_at": seen,
            "learning": available and data.get("learning") is True,
            "updated_at": updated if fresh else None,
            "instance_id": data.get("instance_id") if isinstance(data.get("instance_id"), str) else None,
            "capture_id": data.get("capture_id") if available and isinstance(data.get("capture_id"), str) else None,
            "capture_state": data.get("capture_state", "idle") if available else "idle",
            "capture_uid": valid_uid(data.get("capture_uid")) if available else None,
        }

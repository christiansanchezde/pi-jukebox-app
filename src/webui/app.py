"""Authenticated LAN management; no GPIO, SPI, or RFID dependencies."""
from datetime import timedelta
import hmac
import os
from pathlib import Path
import re
import secrets
import shutil
import threading
import time
from urllib.parse import urlsplit

from flask import Flask, jsonify, redirect, render_template, request, session, url_for
from mutagen import File as AudioFile
from mutagen import MutagenError
from mutagen.flac import FLAC
from mutagen.mp3 import MP3
from mutagen.oggflac import OggFLAC
from mutagen.oggopus import OggOpus
from mutagen.oggspeex import OggSpeex
from mutagen.oggvorbis import OggVorbis
from mutagen.wave import WAVE
from werkzeug.exceptions import HTTPException
from werkzeug.security import check_password_hash
from werkzeug.utils import secure_filename

from jukebox_library import AUDIO_EXTS, MappingStore, folder_name, music_folder
from reader_bridge import ReaderBridge
from webui.audio import audio_response
from webui.library_metadata import MetadataStore


def create_app(base_dir=None, config=None):
    root = Path(base_dir or Path(__file__).resolve().parents[2])
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ.get("JUKEBOX_WEB_SESSION_SECRET"),
        PASSWORD_HASH=os.environ.get("JUKEBOX_WEB_PASSWORD_HASH"),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        SESSION_COOKIE_SECURE=os.environ.get("JUKEBOX_WEB_SECURE_COOKIE") == "1",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
        TRUSTED_HOSTS=os.environ.get("JUKEBOX_WEB_ALLOWED_HOSTS", "localhost,127.0.0.1").split(","),
        MAX_CONTENT_LENGTH=128 * 1024 * 1024,
        MAX_FORM_MEMORY_SIZE=512 * 1024,
        MAX_FORM_PARTS=40,
        MAX_FILE_BYTES=64 * 1024 * 1024,
        MAX_UPLOAD_FILES=25,
        DISK_RESERVE_BYTES=20 * 1024 * 1024,
    )
    if config:
        app.config.update(config)
    if not isinstance(app.secret_key, str) or len(app.secret_key) < 32:
        raise ValueError("Configure a session secret of at least 32 characters.")
    password_hash = app.config["PASSWORD_HASH"]
    if not isinstance(password_hash, str) or not re.fullmatch(
        r"(?:scrypt:\d+:\d+:\d+|pbkdf2:sha256:\d+)\$[A-Za-z0-9]+\$[0-9a-f]{64,128}",
        password_hash,
    ):
        raise ValueError("Configure a generated password hash, not a plaintext password.")
    try:
        check_password_hash(password_hash, "startup-format-check")
    except (ValueError, OverflowError) as error:
        raise ValueError("Invalid password hash parameters.") from error
    music = root / "music"
    if music.is_symlink():
        raise ValueError("Do not run the write-enabled web UI with music linked to production.")
    music.mkdir(mode=0o755, exist_ok=True)
    mappings = MappingStore(root / "mappings.cfg")
    metadata = MetadataStore(root / ".library-metadata.json")
    bridge = ReaderBridge(root)
    upload_lock = threading.RLock()
    login_lock = threading.Lock()
    attempts = {}
    app.extensions.update(jukebox_mappings=mappings, jukebox_reader=bridge, jukebox_metadata=metadata)

    def csrf():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_urlsafe(32)
        return session["csrf_token"]

    @app.before_request
    def protect():
        if request.routing_exception is not None:
            raise request.routing_exception
        if request.endpoint not in ("login", "static", "health") and not session.get("authenticated"):
            if request.path.startswith("/api/"):
                return jsonify(error="Sign in to manage your jukebox."), 401
            return redirect(url_for("login"))
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            token = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token")
            expected = session.get("csrf_token")
            if not isinstance(token, str) or not expected or not hmac.compare_digest(token, expected):
                return jsonify(error="Invalid or missing CSRF token. Reload the page."), 403
            origin = request.headers.get("Origin")
            if origin:
                parsed = urlsplit(origin)
                if parsed.scheme != request.scheme or parsed.netloc != request.host:
                    return jsonify(error="Cross-origin requests are not allowed."), 403

    @app.after_request
    def security_headers(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; media-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Cache-Control"] = "no-store"
        if request.is_secure:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    @app.errorhandler(HTTPException)
    def http_error(error):
        if request.path.startswith("/api/"):
            return jsonify(error=error.description), error.code
        return error

    @app.errorhandler(ValueError)
    def invalid(error):
        return jsonify(error=str(error)), 400

    @app.errorhandler(FileExistsError)
    def conflict(error):
        return jsonify(error=str(error) or "A file with that name already exists."), 409

    @app.errorhandler(FileNotFoundError)
    def missing(error):
        return jsonify(error="Folder or mapping not found. Refresh the page."), 404

    @app.errorhandler(OSError)
    def io_error(error):
        app.logger.error("Jukebox storage operation failed: %s", type(error).__name__)
        return jsonify(error="Storage operation failed. Check permissions and free space."), 507

    @app.get("/health")
    def health():
        return jsonify(ok=True)

    @app.route("/login", methods=["GET", "POST"])
    def login():
        error = None
        if request.method == "POST":
            address, now = request.remote_addr or "unknown", time.monotonic()
            with login_lock:
                recent = [stamp for stamp in attempts.get(address, []) if now - stamp < 60]
                if len(recent) >= 5:
                    response = jsonify(error="Too many sign-in attempts. Wait one minute.")
                    response.headers["Retry-After"] = "60"
                    return response, 429
                if len(attempts) >= 256 and address not in attempts:
                    attempts.clear()
                attempts[address] = recent + [now]
            if check_password_hash(password_hash, request.form.get("password", "")):
                with login_lock:
                    attempts.pop(address, None)
                session.clear()
                session["authenticated"] = True
                session.permanent = True
                csrf()
                return redirect(url_for("index"))
            error = "Incorrect password."
        return render_template("login.html", csrf_token=csrf(), error=error), 401 if error else 200

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.get("/")
    def index():
        return render_template("index.html", csrf_token=csrf())

    @app.get("/api/library")
    def library():
        details, metadata_revision, metadata_warning = metadata.snapshot()
        folders = []
        for directory in sorted(music.iterdir(), key=lambda path: path.name.casefold()):
            if directory.is_symlink() or not directory.is_dir() or directory.name.startswith("."):
                continue
            try:
                folder_name(directory.name)
            except ValueError:
                continue
            tracks = [
                {"name": path.name, "bytes": path.stat().st_size}
                for path in sorted(directory.iterdir(), key=lambda path: path.name.casefold())
                if not path.is_symlink() and path.is_file() and path.suffix.lower() in AUDIO_EXTS
            ]
            annotation = details.get(directory.name, {})
            folders.append({
                "name": directory.name, "tracks": tracks,
                "display_name": annotation.get("title") or directory.name,
                "description": annotation.get("description", ""),
            })
        return jsonify(
            folders=folders, free_bytes=shutil.disk_usage(music).free,
            allowed_extensions=list(AUDIO_EXTS), max_upload_bytes=app.config["MAX_FILE_BYTES"],
            metadata_revision=metadata_revision, metadata_warning=metadata_warning,
        )

    def data():
        value = request.get_json(silent=True)
        if not isinstance(value, dict):
            raise ValueError("Send a JSON object.")
        return value

    @app.post("/api/folders")
    def create_folder():
        name = folder_name(data().get("name"))
        if os.name != "posix":
            raise ValueError("Run the write-enabled web server on the Pi, Linux, or WSL.")
        descriptor = os.open(music, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.mkdir(name, mode=0o755, dir_fd=descriptor)
        finally:
            os.close(descriptor)
        return jsonify(name=name), 201

    @app.post("/api/folders/<folder>/metadata")
    def save_folder_metadata(folder):
        # Metadata is small; do not apply the much larger audio-upload allowance.
        request.max_content_length = 16 * 1024
        directory = music_folder(music, folder)
        if not directory.is_dir():
            raise FileNotFoundError()
        payload = data()
        if set(payload) != {"title", "description", "revision"}:
            raise ValueError("Send only title, description, and metadata revision.")
        revision = metadata.update(
            directory.name, payload["title"], payload["description"], payload["revision"],
        )
        return jsonify(ok=True, revision=revision)

    @app.get("/api/audio/<folder>/<filename>")
    def preview_audio(folder, filename):
        return audio_response(music, folder, filename)

    @app.post("/api/uploads")
    def upload():
        directory = music_folder(music, request.form.get("folder"))
        if not directory.is_dir():
            raise FileNotFoundError()
        files = request.files.getlist("files")
        if not 1 <= len(files) <= app.config["MAX_UPLOAD_FILES"]:
            raise ValueError("Choose between 1 and 25 audio files.")
        names = []
        for file in files:
            raw = file.filename or ""
            if raw != raw.replace("\\", "/").split("/")[-1]:
                raise ValueError("Filenames must not contain paths.")
            name = secure_filename(raw)
            if not name or Path(name).suffix.lower() not in AUDIO_EXTS:
                raise ValueError("Upload MP3, WAV, OGG, or FLAC audio only.")
            names.append(name)
        if len(set(names)) != len(names):
            raise ValueError("Some selected files have duplicate sanitized filenames.")
        if os.name != "posix":
            raise ValueError("Run the upload server on the Pi, Linux, or WSL.")
        staged, published = [], []
        formats = {
            ".mp3": (MP3,), ".wav": (WAVE,), ".flac": (FLAC,),
            ".ogg": (OggVorbis, OggOpus, OggSpeex, OggFLAC),
        }
        with upload_lock:
            root_fd = os.open(music, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                directory_fd = os.open(directory.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=root_fd)
            finally:
                os.close(root_fd)
            try:
                for name in names:
                    try:
                        os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
                    except FileNotFoundError:
                        continue
                    else:
                        raise FileExistsError("A song with that name already exists. Rename it before uploading.")
                for file, name in zip(files, names):
                    temporary = ".upload-" + secrets.token_hex(16)
                    descriptor = os.open(
                        temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                        0o600, dir_fd=directory_fd,
                    )
                    staged.append((temporary, name))
                    size = 0
                    with os.fdopen(descriptor, "wb") as stream:
                        while chunk := file.stream.read(64 * 1024):
                            size += len(chunk)
                            if size > app.config["MAX_FILE_BYTES"]:
                                raise ValueError("A song exceeds the 64 MiB file limit.")
                            disk = os.fstatvfs(directory_fd)
                            if disk.f_bavail * disk.f_frsize - len(chunk) < app.config["DISK_RESERVE_BYTES"]:
                                raise OSError("Disk reserve reached.")
                            stream.write(chunk)
                        stream.flush()
                        os.fsync(stream.fileno())
                    try:
                        read_fd = os.open(temporary, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=directory_fd)
                        with os.fdopen(read_fd, "rb") as audio_stream:
                            audio = AudioFile(audio_stream)
                            if not isinstance(audio, formats[Path(name).suffix.lower()]):
                                raise ValueError("The audio format does not match the file extension.")
                            os.fchmod(audio_stream.fileno(), 0o644)
                    except (MutagenError, ValueError, EOFError) as error:
                        raise ValueError("A file does not contain readable audio.") from error
                    if not size or audio is None:
                        raise ValueError("A file does not contain readable audio.")
                # Hard linking on the same filesystem publishes complete files without overwrite.
                for temporary, destination in staged:
                    os.link(temporary, destination, src_dir_fd=directory_fd, dst_dir_fd=directory_fd)
                    published.append((temporary, destination))
                os.fsync(directory_fd)
            except Exception:
                for temporary, destination in published:
                    try:
                        original = os.stat(temporary, dir_fd=directory_fd, follow_symlinks=False)
                        final = os.stat(destination, dir_fd=directory_fd, follow_symlinks=False)
                        if (original.st_dev, original.st_ino) == (final.st_dev, final.st_ino):
                            os.unlink(destination, dir_fd=directory_fd)
                    except FileNotFoundError:
                        pass
                raise
            finally:
                for temporary, _ in staged:
                    try:
                        os.unlink(temporary, dir_fd=directory_fd)
                    except FileNotFoundError:
                        pass
                os.close(directory_fd)
        return jsonify(uploaded=names), 201

    @app.get("/api/mappings")
    def read_mappings():
        with mappings._locked():
            values, default = mappings.load()
            return jsonify(mappings=values, default=default, revision=mappings.revision())

    def require_revision(value):
        if not isinstance(value, str) or len(value) != 64:
            raise ValueError("Refresh mappings before changing them.")
        return value

    @app.post("/api/mappings")
    def save_mapping():
        payload = data()
        folder = music_folder(music, payload.get("folder"))
        if not folder.is_dir():
            raise FileNotFoundError()
        mappings.update(
            payload.get("uid"), folder.name, payload.get("previous_uid"),
            require_revision(payload.get("revision")),
        )
        return jsonify(ok=True), 201

    @app.delete("/api/mappings/<uid>")
    def remove_mapping(uid):
        mappings.remove(uid, require_revision(request.headers.get("X-Mapping-Revision")))
        return jsonify(ok=True)

    @app.get("/api/reader")
    def reader():
        return jsonify(bridge.status())

    @app.post("/api/reader/capture")
    def capture():
        status = bridge.status()
        if not status["available"]:
            return jsonify(error="Reader unavailable. Run the updated jukebox playback process."), 409
        request_id = bridge.start_capture()
        return jsonify(request_id=request_id, expires_in=30), 202

    @app.delete("/api/reader/capture")
    def cancel_capture():
        payload = request.get_json(silent=True) or {}
        if not isinstance(payload, dict):
            raise ValueError("Send a JSON object with the capture request ID.")
        bridge.stop_capture(payload.get("request_id"))
        return jsonify(ok=True)

    return app

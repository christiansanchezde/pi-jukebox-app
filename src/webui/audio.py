"""Authenticated audio responses anchored to no-follow directory descriptors."""
import errno
import os
from pathlib import Path
import stat

from flask import request, send_file

from jukebox_library import folder_name


MIME_TYPES = {
    ".mp3": "audio/mpeg", ".wav": "audio/wav",
    ".ogg": "audio/ogg", ".flac": "audio/flac",
}


def audio_response(music, folder, filename):
    folder_name(folder)
    if (
        not isinstance(filename, str) or not 1 <= len(filename) <= 255
        or filename.startswith(".") or "/" in filename or "\\" in filename
        or any(ord(char) < 32 or ord(char) == 127 for char in filename)
        or Path(filename).suffix.lower() not in MIME_TYPES
    ):
        raise ValueError("Choose an audio filename without paths.")
    if os.name != "posix":
        raise ValueError("Run audio previews on the Pi, Linux, or WSL.")
    root_fd = directory_fd = descriptor = None
    stream = None
    try:
        root_fd = os.open(music, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        directory_fd = os.open(
            folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=root_fd,
        )
        descriptor = os.open(
            filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd,
        )
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("Only regular audio files can be previewed.")
        stream = os.fdopen(descriptor, "rb")
        descriptor = None
        response = send_file(
            stream, mimetype=MIME_TYPES[Path(filename).suffix.lower()],
            download_name=filename, conditional=False, etag=False, max_age=0,
        )
        response.content_length = info.st_size
        response.make_conditional(
            request.environ, accept_ranges=True, complete_length=info.st_size,
        )
        # Keep streaming, but ensure HEAD and aborted responses close the file too.
        response.direct_passthrough = False
        response.call_on_close(stream.close)
        stream = None  # Response owns it from here, including on disconnect.
        return response
    except OSError as error:
        if error.errno in (errno.ELOOP, errno.ENOTDIR):
            raise ValueError("Linked audio paths are not supported.") from error
        raise
    finally:
        if stream is not None:
            stream.close()
        for fd in (descriptor, directory_fd, root_fd):
            if fd is not None:
                os.close(fd)

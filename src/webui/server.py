"""Run a single production web process; playback owns all GPIO and RFID."""
import ipaddress
import os

from waitress import serve

from webui.app import create_app


def server_options():
    bind = os.environ.get("JUKEBOX_WEB_BIND", "127.0.0.1")
    try:
        loopback = bind == "localhost" or ipaddress.ip_address(bind).is_loopback
    except ValueError as error:
        raise ValueError("JUKEBOX_WEB_BIND must be localhost or an IP address.") from error
    port = int(os.environ.get("JUKEBOX_WEB_PORT", "8080"))
    if not 1024 <= port <= 65535:
        raise ValueError("Use a nonprivileged port between 1024 and 65535.")
    proxy = os.environ.get("JUKEBOX_WEB_TRUST_PROXY") == "1"
    secure = os.environ.get("JUKEBOX_WEB_SECURE_COOKIE") == "1"
    if proxy and (not loopback or not secure):
        raise ValueError("HTTPS proxy mode requires a loopback bind and secure cookies.")
    if secure and not proxy:
        raise ValueError("Secure cookies require the configured HTTPS reverse proxy.")
    if not loopback and os.environ.get("JUKEBOX_WEB_ALLOW_HTTP_LAN") != "1":
        raise ValueError("LAN HTTP is plaintext. Enable HTTPS or explicitly opt in to LAN HTTP.")
    options = dict(
        host=bind, port=port, threads=4, connection_limit=8,
        max_request_body_size=128 * 1024 * 1024,
        inbuf_overflow=1024 * 1024, channel_timeout=120,
        clear_untrusted_proxy_headers=True,
    )
    if proxy:
        if bind != "127.0.0.1":
            raise ValueError("Use 127.0.0.1 for the documented Caddy proxy configuration.")
        options.update(trusted_proxy="127.0.0.1", trusted_proxy_headers={"x-forwarded-proto"})
    return options


def main():
    options = server_options()
    serve(create_app(), **options)


if __name__ == "__main__":
    main()

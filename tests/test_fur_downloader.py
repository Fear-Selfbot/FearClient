import socket

import pytest

from src.fur.downloader import _PublicHTTPSConnection, _validate_public_https_url
from src.fur.exceptions import DownloadError


def test_rejects_non_https_download_url() -> None:
    with pytest.raises(DownloadError, match="public HTTPS"):
        _validate_public_https_url("http://example.com/module.zip")


def test_rejects_private_ip_literal() -> None:
    with pytest.raises(DownloadError, match="non-public"):
        _validate_public_https_url("https://127.0.0.1/module.zip")


def test_rejects_private_dns_result(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", 443))
        ],
    )

    with pytest.raises(DownloadError, match="non-public"):
        _validate_public_https_url("https://downloads.example.test/module.zip")


def test_accepts_public_dns_result(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))
        ],
    )

    _validate_public_https_url("https://downloads.example.test/module.zip")


def test_rejects_nonstandard_port() -> None:
    with pytest.raises(DownloadError, match="public HTTPS"):
        _validate_public_https_url("https://example.com:8443/module.zip")



def test_connection_rejects_private_dns_at_connect_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.1.10", 443))
        ],
    )
    connection = _PublicHTTPSConnection("downloads.example.test", timeout=1)

    with pytest.raises(DownloadError, match="non-public"):
        connection.connect()

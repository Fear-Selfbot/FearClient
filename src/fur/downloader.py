from __future__ import annotations

import asyncio
import hashlib
import hmac
import http.client
import ipaddress
import logging
import re
import socket
import ssl
import urllib.error
import urllib.request
from pathlib import Path, PurePosixPath
from urllib.parse import urljoin, urlsplit

from fearModule.fur.downloader import ModuleDownloader as ModuleDownloaderInterface

from .exceptions import DownloadError
from .models import Package

log = logging.getLogger(__name__)

DEFAULT_REPOSITORY_URL = (
    "https://raw.githubusercontent.com/Fear-Selfbot/Fear-User-Repository/main"
)

DEFAULT_TIMEOUT = 30.0
DEFAULT_MAX_ARCHIVE_SIZE = 100 * 1024 * 1024
CHUNK_SIZE = 1024 * 1024
_SHA256_PATTERN = re.compile(r"^[a-f0-9]{64}$")


def _validate_public_https_url(url: str) -> None:
    """Reject non-HTTPS URLs and hosts resolving to non-public IP addresses."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise DownloadError(f"Invalid download URL: {exc}") from exc

    if (
        parts.scheme.lower() != "https"
        or not parts.hostname
        or parts.username is not None
        or parts.password is not None
        or parts.fragment
        or port not in (None, 443)
    ):
        raise DownloadError("Download URL must be a public HTTPS URL")

    hostname = parts.hostname.rstrip(".")
    if not hostname or "%" in hostname:
        raise DownloadError("Invalid download hostname")

    try:
        addresses = {ipaddress.ip_address(hostname)}
    except ValueError:
        addresses = set()

        try:
            for result in socket.getaddrinfo(
                hostname,
                443,
                type=socket.SOCK_STREAM,
            ):
                address = result[4][0]

                if not isinstance(address, str):
                    raise DownloadError(
                        f"Invalid address returned for host: {hostname}"
                    )

                addresses.add(ipaddress.ip_address(address.split("%", maxsplit=1)[0]))
        except (OSError, ValueError) as exc:
            raise DownloadError(f"Cannot resolve download host: {hostname}") from exc

    if not addresses or any(not address.is_global for address in addresses):
        raise DownloadError("Download URL resolves to a non-public IP address")


class _PublicHTTPSConnection(http.client.HTTPSConnection):
    """Connect only to a public address resolved for the requested hostname."""

    def __init__(
        self,
        host: str,
        port: int | None = None,
        timeout: float | None = None,
        source_address: tuple[str, int] | None = None,
        blocksize: int = 8192,
        context: ssl.SSLContext | None = None,
        check_hostname: bool | None = None,
    ) -> None:
        if context is None:
            context = ssl.create_default_context()

        if check_hostname is not None:
            context.check_hostname = check_hostname

        super().__init__(
            host,
            port=port,
            timeout=timeout,
            source_address=source_address,
            blocksize=blocksize,
            context=context,
        )

        self._ssl_context = context
        self._source_address = source_address

    def connect(self) -> None:
        addresses = socket.getaddrinfo(
            self.host,
            self.port,
            type=socket.SOCK_STREAM,
        )
        last_error: OSError | None = None

        for family, socktype, protocol, _, address in addresses:
            host_address = address[0]

            if not isinstance(host_address, str):
                raise DownloadError("Invalid address returned by DNS")

            ip = ipaddress.ip_address(host_address.split("%", maxsplit=1)[0])
            if not ip.is_global:
                raise DownloadError("Download URL resolves to a non-public IP address")

            connection = socket.socket(family, socktype, protocol)
            try:
                connection.settimeout(self.timeout)

                if self._source_address is not None:
                    connection.bind(self._source_address)

                connection.connect(address)
                self.sock = self._ssl_context.wrap_socket(
                    connection,
                    server_hostname=self.host,
                )
                return
            except OSError as exc:
                connection.close()
                last_error = exc

        if last_error is not None:
            raise last_error

        raise OSError(f"Could not resolve download host: {self.host}")

class _PublicHTTPSHandler(urllib.request.HTTPSHandler):
    def __init__(
        self,
        debuglevel: int = 0,
        context: ssl.SSLContext | None = None,
        check_hostname: bool | None = None,
    ) -> None:
        super().__init__(
            debuglevel=debuglevel,
            context=context,
            check_hostname=check_hostname,
        )
        self._ssl_context = context
        self._ssl_check_hostname = check_hostname

    def https_open(self, req):
        return self.do_open(
            _PublicHTTPSConnection,
            req,
            context=self._ssl_context,
            check_hostname=self._ssl_check_hostname,
        )


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urljoin(req.full_url, newurl)
        _validate_public_https_url(target)
        return super().redirect_request(req, fp, code, msg, headers, target)


class ModuleDownloader(ModuleDownloaderInterface):
    def __init__(
        self,
        repository_url: str = DEFAULT_REPOSITORY_URL,
        timeout: float = DEFAULT_TIMEOUT,
        max_archive_size: int = DEFAULT_MAX_ARCHIVE_SIZE,
    ) -> None:
        self.repository_url = repository_url.rstrip("/")
        self.timeout = timeout
        self.max_archive_size = max_archive_size

    async def download(
        self,
        package: Package,
        destination: Path,
    ) -> Path:
        self._validate_archive_path(package)

        try:
            await asyncio.to_thread(
                self._download,
                package,
                destination,
            )
        except DownloadError:
            raise
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise DownloadError(
                f"Failed to download {package.id}@{package.version}: {exc}"
            ) from exc

        log.debug(
            "Downloaded module %s@%s",
            package.id,
            package.version,
        )

        return destination

    async def download_url(
        self,
        url: str,
        destination: Path,
        sha256: str | None = None,
    ) -> Path:
        """Download a public HTTPS ZIP URL with size and optional hash checks."""
        if sha256 is not None and not _SHA256_PATTERN.fullmatch(sha256):
            raise DownloadError(
                "SHA256 must contain exactly 64 lowercase hex characters"
            )

        try:
            await asyncio.to_thread(
                self._download_url,
                url,
                destination,
                sha256,
            )
        except DownloadError:
            raise
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise DownloadError(f"Failed to download module archive: {exc}") from exc

        return destination

    @staticmethod
    def _validate_archive_path(package: Package) -> None:
        expected = f"modules/{package.id}/{package.version}.zip"

        if package.archive != expected:
            raise DownloadError(
                f"Invalid archive path for {package.id}@{package.version}"
            )

        path = PurePosixPath(package.archive)

        if (
            path.is_absolute()
            or "\\" in package.archive
            or any(part in {"", ".", ".."} for part in path.parts)
        ):
            raise DownloadError(f"Unsafe archive path: {package.archive}")

    def _download(self, package: Package, destination: Path) -> None:
        url = f"{self.repository_url}/{package.archive}"

        request = urllib.request.Request(
            url,
            headers={"User-Agent": "FearClient"},
        )

        destination.parent.mkdir(parents=True, exist_ok=True)

        digest = hashlib.sha256()
        total_size = 0

        try:
            with (
                urllib.request.urlopen(
                    request,
                    timeout=self.timeout,
                ) as response,
                destination.open("wb") as file,
            ):
                content_length = response.headers.get("Content-Length")

                if content_length is not None:
                    try:
                        declared_size = int(content_length)
                    except ValueError as exc:
                        raise DownloadError("Invalid Content-Length header") from exc

                    if declared_size > self.max_archive_size:
                        raise DownloadError("Archive exceeds maximum allowed size")

                while chunk := response.read(CHUNK_SIZE):
                    total_size += len(chunk)

                    if total_size > self.max_archive_size:
                        raise DownloadError("Archive exceeds maximum allowed size")

                    digest.update(chunk)
                    file.write(chunk)

            actual_hash = digest.hexdigest()

            if actual_hash != package.sha256:
                raise DownloadError(
                    f"SHA256 mismatch for {package.id}@{package.version}: "
                    f"expected {package.sha256}, got {actual_hash}"
                )

        except Exception:
            destination.unlink(missing_ok=True)
            raise

    def _download_url(
        self,
        url: str,
        destination: Path,
        expected_sha256: str | None,
    ) -> None:
        _validate_public_https_url(url)
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            _SafeRedirectHandler(),
            _PublicHTTPSHandler(),
        )
        request = urllib.request.Request(
            url,
            headers={"User-Agent": "FearClient"},
        )
        destination.parent.mkdir(parents=True, exist_ok=True)

        digest = hashlib.sha256()
        total_size = 0

        try:
            with opener.open(request, timeout=self.timeout) as response:
                _validate_public_https_url(response.geturl())
                content_length = response.headers.get("Content-Length")

                if content_length is not None:
                    try:
                        declared_size = int(content_length)
                    except ValueError as exc:
                        raise DownloadError("Invalid Content-Length header") from exc

                    if declared_size < 0 or declared_size > self.max_archive_size:
                        raise DownloadError("Archive exceeds maximum allowed size")

                with destination.open("xb") as file:
                    while chunk := response.read(CHUNK_SIZE):
                        total_size += len(chunk)

                        if total_size > self.max_archive_size:
                            raise DownloadError(
                                "Archive exceeds maximum allowed size"
                            )

                        digest.update(chunk)
                        file.write(chunk)

            if expected_sha256 is not None and not hmac.compare_digest(
                digest.hexdigest(),
                expected_sha256,
            ):
                raise DownloadError("SHA256 mismatch for downloaded archive")

        except Exception:
            destination.unlink(missing_ok=True)
            raise

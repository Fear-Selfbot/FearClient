
from __future__ import annotations

import asyncio
import hashlib
import logging
import urllib.error
import urllib.request
from pathlib import Path, PurePosixPath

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

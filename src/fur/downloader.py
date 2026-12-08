from __future__ import annotations

import asyncio
import hashlib
import logging
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from .exceptions import DownloadError
from .models import Package

log = logging.getLogger(__name__)

DEFAULT_REGISTRY_URL = (
    "https://raw.githubusercontent.com/Fear-Selfbot/Fear-User-Repository/main"
)


class ModuleDownloader:
    def __init__(
        self,
        modules_path: Path,
        repository_url: str = DEFAULT_REGISTRY_URL,
        timeout: float = 30.0,
    ) -> None:
        self.modules_path = modules_path
        self.repository_url = repository_url.rstrip("/")
        self.timeout = timeout

    async def download(self, package: Package) -> Path:
        try:
            content = await asyncio.to_thread(
                self._download,
                package.archive,
            )
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise DownloadError(
                f"Failed to download {package.id}@{package.version}: {exc}"
            ) from exc

        self._verify_checksum(content, package)

        return self._save_temp(content, package)

    def _download(self, archive: str) -> bytes:
        url = f"{self.repository_url}/{archive}"

        request = urllib.request.Request(
            url,
            headers={"User-Agent": "FearClient"},
        )

        with urllib.request.urlopen(
            request,
            timeout=self.timeout,
        ) as response:
            return response.read()

    @staticmethod
    def _verify_checksum(content: bytes, package: Package) -> None:
        actual_hash = hashlib.sha256(content).hexdigest()

        if actual_hash != package.sha256:
            raise DownloadError(
                f"SHA256 mismatch for {package.id}@{package.version}: "
                f"expected {package.sha256}, got {actual_hash}"
            )

    @staticmethod
    def _save_temp(content: bytes, package: Package) -> Path:
        temp_dir = Path(tempfile.mkdtemp(prefix="fear-module-"))
        archive_path = temp_dir / f"{package.id}-{package.version}.zip"

        archive_path.write_bytes(content)

        log.debug(
            "Downloaded module %s@%s",
            package.id,
            package.version,
        )

        return archive_path

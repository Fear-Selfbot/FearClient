import asyncio
import json
import logging
import time
import urllib.error
import urllib.request
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from fearModule.fur.registry import RegistryClient as RegistryClientInterface
from fearModule.types import ModuleEntry, ModuleVersion, Registry
from pydantic import ValidationError

from .exceptions import RegistryError

DEFAULT_REGISTRY_URL = (
    "https://raw.githubusercontent.com/"
    "Fear-Selfbot/Fear-User-Repository/main/registry.json"
)

log = logging.getLogger("Registry")


class RegistryClient(RegistryClientInterface):
    def __init__(
        self,
        registry_url: str = DEFAULT_REGISTRY_URL,
        timeout: float = 15.0,
    ) -> None:
        self.registry_url = registry_url
        self.timeout = timeout
        self.registry: Registry | None = None

    async def fetch(self) -> Registry:
        try:
            log.info("Fetching registry.json")
            content = await asyncio.to_thread(self._download)
            data = json.loads(content)
            registry = Registry.model_validate(data)

        except (
            urllib.error.URLError,
            TimeoutError,
            OSError,
            json.JSONDecodeError,
            ValidationError,
        ) as exc:
            raise RegistryError(f"Failed to fetch FUR registry: {exc}") from exc

        self.registry = registry
        return registry

    def _download(self) -> bytes:
        parts = urlsplit(self.registry_url)
        query = urlencode(
            [
                *parse_qsl(parts.query, keep_blank_values=True),
                ("_fear_refresh", str(time.time_ns())),
            ]
        )
        url = urlunsplit(parts._replace(query=query))

        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": "FearClient",
                "Cache-Control": "no-cache, no-store, max-age=0",
                "Pragma": "no-cache",
            },
        )

        with urllib.request.urlopen(
            request,
            timeout=self.timeout,
        ) as response:
            return response.read()

    def _require_registry(self) -> Registry:
        if self.registry is None:
            raise RegistryError("Registry has not been fetched yet")

        return self.registry

    def get_module(self, module_id: str) -> ModuleEntry | None:
        return self._require_registry().modules.get(module_id)

    def get_latest_version(
        self,
        module_id: str,
    ) -> ModuleVersion | None:
        module = self.get_module(module_id)

        if module is None:
            return None

        return module.versions[module.latest]

    def get_versions(
        self,
        module_id: str,
    ) -> dict[str, ModuleVersion]:
        module = self.get_module(module_id)

        if module is None:
            return {}

        return module.versions

    def list_modules(self) -> dict[str, ModuleEntry]:
        return self._require_registry().modules

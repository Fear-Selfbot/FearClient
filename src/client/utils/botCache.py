import hashlib
import json
import os
import re
import tempfile
import time
from pathlib import Path

from config import config

TOKEN_PATTERN = re.compile(r"^\d+:[A-Za-z0-9_-]+$")

BOT_TOKEN_CACHE_TTL = 7 * 24 * 60 * 60  # 1 Week


class BotTokenCache:
    def __init__(
        self,
        client_name: str,
        ttl: int = BOT_TOKEN_CACHE_TTL,
        cache_dir: Path | None = None,
    ) -> None:
        self.ttl = ttl

        client_hash = hashlib.sha256(client_name.encode()).hexdigest()[:16]
        resolved_dir = (
            cache_dir if cache_dir is not None else config.DATA_DIR / "tokens"
        )

        self.cache_file = resolved_dir / f"{client_hash}.json"

    def get(self) -> str | None:
        try:
            data = json.loads(self.cache_file.read_text(encoding="utf-8"))

            token = data.get("token")
            created_at = data.get("created_at")

            if not isinstance(token, str) or not TOKEN_PATTERN.fullmatch(token):
                return None

            if not isinstance(created_at, (int, float)):
                return None

            if time.time() - created_at >= self.ttl:
                return None

            return token

        except OSError, json.JSONDecodeError, AttributeError:
            return None

    def set(self, token: str) -> None:
        if not TOKEN_PATTERN.fullmatch(token):
            raise ValueError("Invalid bot token")

        self.cache_file.parent.mkdir(parents=True, exist_ok=True)

        temporary_path: Path | None = None

        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.cache_file.parent,
                suffix=".tmp",
                delete=False,
            ) as file:
                temporary_path = Path(file.name)

                json.dump(
                    {
                        "token": token,
                        "created_at": time.time(),
                    },
                    file,
                    indent=2,
                )

                file.flush()
                os.fsync(file.fileno())

            os.replace(temporary_path, self.cache_file)

        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

    def clear(self) -> None:
        self.cache_file.unlink(missing_ok=True)

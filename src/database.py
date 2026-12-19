from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import TYPE_CHECKING

from sqlalchemy import event, text
from sqlalchemy.dialects.sqlite import dialect
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.schema import CreateTable

from src.fur.validation import is_valid_module_id

if TYPE_CHECKING:
    from fearModule import Module
    from sqlalchemy.ext.asyncio import AsyncSession

_SCHEMA_TABLE = "_fear_module_schema"
_SCHEMA_VERSION = 1
_SQLITE_BUSY_TIMEOUT = 5.0


class ModuleDatabaseError(RuntimeError):
    """A module database could not be initialized safely."""


class _ModuleDatabase:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.session_factory = session_factory


class ModuleDatabaseManager:
    """Own one persistent SQLite database and engine per module ID."""

    def __init__(self, data_dir: Path) -> None:
        data_dir = Path(data_dir)
        if data_dir.is_symlink():
            raise ModuleDatabaseError("Data directory cannot be a symlink")
        directory = data_dir / "databases"
        if directory.is_symlink():
            raise ModuleDatabaseError("Database directory cannot be a symlink")
        self.directory = directory.resolve()
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        if self.directory.is_symlink() or not self.directory.is_dir():
            raise ModuleDatabaseError("Database path must be a regular directory")
        self._engines: dict[str, AsyncEngine] = {}

    async def initialize(self, module: Module, module_id: str) -> None:
        models = module.database_models
        if models is None:
            return
        if not is_valid_module_id(module_id):
            raise ModuleDatabaseError(f"Invalid module ID: {module_id!r}")
        if _SCHEMA_TABLE in models.metadata.tables:
            raise ModuleDatabaseError(f"{_SCHEMA_TABLE} is reserved")

        await self.dispose(module_id)
        path = self.directory / f"{module_id}.sqlite3"
        if path.is_symlink():
            raise ModuleDatabaseError(f"Database file cannot be a symlink: {path}")

        engine = create_async_engine(
            URL.create("sqlite+aiosqlite", database=str(path)),
            connect_args={"timeout": _SQLITE_BUSY_TIMEOUT},
        )
        event.listen(engine.sync_engine, "connect", self._enable_foreign_keys)

        try:
            await self._initialize_schema(engine, models)
            os.chmod(path, 0o600)
        except Exception:
            await engine.dispose()
            raise

        self._engines[module_id] = engine
        module.db = _ModuleDatabase(async_sessionmaker(engine, expire_on_commit=False))

    async def _initialize_schema(self, engine: AsyncEngine, models: type) -> None:
        fingerprint = self._schema_fingerprint(models)
        async with engine.begin() as connection:
            tables = set(
                await connection.scalars(
                    text("SELECT name FROM sqlite_master WHERE type = 'table'")
                )
            )
            if _SCHEMA_TABLE in tables:
                row = (
                    await connection.execute(
                        text(
                            f"SELECT version, fingerprint FROM {_SCHEMA_TABLE} "
                            "WHERE id = 1"
                        )
                    )
                ).one_or_none()
                if row is None or row.version != _SCHEMA_VERSION:
                    raise ModuleDatabaseError("Unsupported module database schema")
                if row.fingerprint != fingerprint:
                    raise ModuleDatabaseError(
                        "Module database schema changed without a migration"
                    )
                return

            if tables:
                raise ModuleDatabaseError(
                    "Existing module database has no schema-version record"
                )

            await connection.run_sync(models.metadata.create_all)
            await connection.execute(
                text(
                    f"CREATE TABLE {_SCHEMA_TABLE} "
                    "(id INTEGER PRIMARY KEY CHECK (id = 1), "
                    "version INTEGER NOT NULL, fingerprint TEXT NOT NULL)"
                )
            )
            await connection.execute(
                text(
                    f"INSERT INTO {_SCHEMA_TABLE} (id, version, fingerprint) "
                    "VALUES (1, :version, :fingerprint)"
                ),
                {"version": _SCHEMA_VERSION, "fingerprint": fingerprint},
            )

    @staticmethod
    def _schema_fingerprint(models: type) -> str:
        statements = (
            str(CreateTable(table).compile(dialect=dialect()))
            for table in sorted(
                models.metadata.tables.values(), key=lambda item: item.name
            )
        )
        return hashlib.sha256("\n".join(statements).encode()).hexdigest()

    @staticmethod
    def _enable_foreign_keys(connection: object, _: object) -> None:
        cursor = connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
        finally:
            cursor.close()

    async def dispose(self, module_id: str) -> None:
        engine = self._engines.pop(module_id, None)
        if engine is not None:
            await engine.dispose()

    async def dispose_all(self) -> None:
        for module_id in tuple(self._engines):
            await self.dispose(module_id)

    async def dispose_except(self, module_ids: set[str]) -> None:
        for module_id in tuple(self._engines):
            if module_id not in module_ids:
                await self.dispose(module_id)

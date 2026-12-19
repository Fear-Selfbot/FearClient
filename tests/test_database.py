from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from fearModule import Module
from sqlalchemy import text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from src.database import ModuleDatabaseError, ModuleDatabaseManager
from src.loader.loader import ModuleLoader


class FirstBase(DeclarativeBase):
    pass


class FirstRecord(FirstBase):
    __tablename__ = "records"

    id: Mapped[int] = mapped_column(primary_key=True)
    value: Mapped[str]


class SecondBase(DeclarativeBase):
    pass


class SecondRecord(SecondBase):
    __tablename__ = "records"

    id: Mapped[int] = mapped_column(primary_key=True)
    other_value: Mapped[int]


class FirstModule(Module):
    database_models = FirstBase

    def on_load(self) -> None:
        pass


class SecondModule(Module):
    database_models = SecondBase

    def on_load(self) -> None:
        pass


class PreviousGeneration(Module):
    def on_load(self) -> None:
        pass

    async def on_load_async(self) -> None:
        pass


class FailingGeneration(Module):
    def on_load(self) -> None:
        pass

    async def on_load_async(self) -> None:
        raise RuntimeError("async initialization failed")


@pytest.mark.asyncio
async def test_module_databases_are_isolated_and_persist(tmp_path: Path) -> None:
    manager = ModuleDatabaseManager(tmp_path)
    first = FirstModule(cast(Any, SimpleNamespace()))
    second = FirstModule(cast(Any, SimpleNamespace()))

    await manager.initialize(first, "first-module")
    await manager.initialize(second, "second-module")
    async with first.db.session_factory.begin() as session:
        session.add(FirstRecord(value="private"))

    with pytest.raises(RuntimeError, match="rollback"):
        async with first.db.session_factory.begin() as session:
            session.add(FirstRecord(value="discarded"))
            raise RuntimeError("rollback")

    async def save(value: str) -> None:
        async with first.db.session_factory.begin() as session:
            session.add(FirstRecord(value=value))

    await asyncio.gather(save("parallel-a"), save("parallel-b"))

    async with second.db.session_factory() as session:
        assert await session.scalar(text("SELECT COUNT(*) FROM records")) == 0
        assert await session.scalar(text("PRAGMA foreign_keys")) == 1
        assert await session.scalar(text("PRAGMA busy_timeout")) == 5000
    async with first.db.session_factory() as session:
        assert await session.scalar(text("SELECT COUNT(*) FROM records")) == 3

    database_path = tmp_path / "databases" / "first-module.sqlite3"
    await manager.dispose_all()
    assert database_path.is_file()

    restarted = ModuleDatabaseManager(tmp_path)
    restored = FirstModule(cast(Any, SimpleNamespace()))
    await restarted.initialize(restored, "first-module")
    async with restored.db.session_factory() as session:
        assert await session.scalar(text("SELECT value FROM records")) == "private"
    await restarted.dispose_all()


@pytest.mark.asyncio
async def test_module_database_rejects_schema_changes_without_migration(
    tmp_path: Path,
) -> None:
    manager = ModuleDatabaseManager(tmp_path)
    first = FirstModule(cast(Any, SimpleNamespace()))
    await manager.initialize(first, "sample")
    await manager.dispose_all()

    changed = SecondModule(cast(Any, SimpleNamespace()))
    with pytest.raises(ModuleDatabaseError, match="schema changed"):
        await manager.initialize(changed, "sample")


@pytest.mark.asyncio
async def test_database_init_failure_best_effort_restores_previous_generation(
    tmp_path: Path,
) -> None:
    manager = ModuleDatabaseManager(tmp_path)
    fear = SimpleNamespace(
        _user=SimpleNamespace(
            add_handler=lambda *_: None, remove_handler=lambda *_: None
        ),
        _bot=SimpleNamespace(
            add_handler=lambda *_: None, remove_handler=lambda *_: None
        ),
    )
    previous = FirstModule(cast(Any, fear))
    replacement = SecondModule(cast(Any, fear))
    await manager.initialize(previous, "sample")

    loader = ModuleLoader(tmp_path / "modules", database_manager=manager)
    loader._loaded_modules = [replacement]
    loader.modules = [replacement]
    loader._loaded_module_ids = {id(replacement): "sample"}
    loader._rollback_generation = (
        [previous],
        {"previous-import"},
        set(),
        {id(previous): "sample"},
    )

    with pytest.raises(ModuleDatabaseError, match="schema changed"):
        await loader.run_async_load_hooks()

    assert len(loader._loaded_modules) == 1
    restored = loader._loaded_modules[0]
    assert isinstance(restored, FirstModule)
    assert restored is not previous
    async with restored.db.session_factory() as session:
        assert await session.scalar(text("SELECT COUNT(*) FROM records")) == 0
    await manager.dispose_all()


@pytest.mark.asyncio
async def test_async_load_failure_best_effort_restores_previous_generation(
    tmp_path: Path,
) -> None:
    fear = SimpleNamespace(
        _user=SimpleNamespace(
            add_handler=lambda *_: None, remove_handler=lambda *_: None
        ),
        _bot=SimpleNamespace(
            add_handler=lambda *_: None, remove_handler=lambda *_: None
        ),
    )
    previous = PreviousGeneration(cast(Any, fear))
    failed = FailingGeneration(cast(Any, fear))
    loader = ModuleLoader(tmp_path / "modules")
    loader._loaded_modules = [failed]
    loader.modules = [failed]
    loader._loaded_module_ids = {id(failed): "sample"}
    loader._rollback_generation = (
        [previous],
        {"previous-import"},
        set(),
        {id(previous): "sample"},
    )

    with pytest.raises(RuntimeError, match="Async load hook failed"):
        await loader.run_async_load_hooks()

    assert len(loader._loaded_modules) == 1
    assert isinstance(loader._loaded_modules[0], PreviousGeneration)

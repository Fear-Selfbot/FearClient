from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock

import pytest
from fearModule import Module
from pydantic import BaseModel, ValidationError

from modules.system.monitoring import SystemMonitor
from modules.system.monitoring.utils import _format_bytes, _format_duration
from src.client.utils.createInstance import create_bot, create_user
from src.client.utils.waiter import MessageWaiter
from src.loader.handlers import ModuleHandlerRegistry
from src.loader.imports import ModuleImporter
from src.loader.loader import ModuleLoader


def _ns(**kwargs: Any) -> Any:
    return cast(Any, SimpleNamespace(**kwargs))


def test_create_user_and_create_bot(monkeypatch: pytest.MonkeyPatch) -> None:
    user_calls: list[dict[str, Any]] = []
    bot_calls: list[dict[str, Any]] = []

    monkeypatch.setattr(
        "src.client.utils.createInstance.get_settings",
        lambda _: {"plugins": {"root": "mock"}},
    )
    monkeypatch.setattr(
        "src.client.utils.createInstance.FearUser",
        lambda **kw: user_calls.append(kw) or kw,
    )
    monkeypatch.setattr(
        "src.client.utils.createInstance.FearBot",
        lambda **kw: bot_calls.append(kw) or kw,
    )

    fear = _ns(
        name="fear",
        api_id=1,
        api_hash="h",
        phone="+7",
        bot_token="tok",
        _user=SimpleNamespace(me=SimpleNamespace(id=99)),
    )
    u = cast(dict[str, Any], create_user(fear))
    b = cast(dict[str, Any], create_bot(fear))
    assert u["phone_number"] == "+7"
    assert b["owner_id"] == 99
    assert "phone_number" not in b


async def test_message_waiter_videonote_duplicate_and_delete_error() -> None:
    waiter = MessageWaiter()
    broken_sent = SimpleNamespace(delete=AsyncMock(side_effect=RuntimeError("gone")))
    reply = _ns(text="vn")
    client = _ns(
        send_message=AsyncMock(return_value=broken_sent),
        send_video_note=AsyncMock(return_value=broken_sent),
    )

    waiter.message_pool[10] = _ns()
    with pytest.raises(RuntimeError, match="Already waiting"):
        await waiter.send_message_wait(client, 10, "hi")
    waiter.message_pool.pop(10, None)

    async def resolve_vn() -> None:
        await asyncio.sleep(0.01)
        item = waiter.message_pool[20]
        item.message = reply
        item.event.set()

    t = asyncio.create_task(resolve_vn())
    out = await waiter.send_videonote_wait(
        client, 20, "vn.mp4", delete=True, timeout=1.0
    )
    await t
    assert out is reply
    assert 20 not in waiter.message_pool


def test_handler_registry_rollback_and_removal() -> None:
    h0 = object()
    h2 = object()
    failing = MagicMock()
    user_c = SimpleNamespace(
        add_handler=MagicMock(side_effect=[None, RuntimeError("boom")]),
        remove_handler=MagicMock(),
    )
    bot_c = SimpleNamespace(add_handler=MagicMock(), remove_handler=MagicMock())
    fear = _ns(_user=user_c, _bot=bot_c)
    mod = _ns(
        user_handler_groups=[(h0, 0), (h2, 2)],
        bot_handler_groups=[(failing, 0)],
        secretary_handler_groups=[],
        user_handlers=[h0, h2],
        bot_handlers=[failing],
        secretary_handlers=[],
    )

    reg = ModuleHandlerRegistry()
    with pytest.raises(RuntimeError, match="boom"):
        reg._add_module_handlers(fear, [mod])
    # First handler was rolled back on group=0
    user_c.remove_handler.assert_called_once_with(h0)

    # Removal swallows ValueError cleanly for both group=0 and non-zero group
    user_c.remove_handler = MagicMock(side_effect=ValueError("already removed"))
    bot_c.remove_handler = MagicMock()
    reg._remove_module_handlers(fear, [mod])
    bot_c.remove_handler.assert_called_once_with(failing)


async def test_module_importer_settings_purge_and_async_error_isolation(
    tmp_path: Path,
) -> None:
    class Cfg(BaseModel):
        count: int = 3

    cfg_dir = tmp_path / "module-configs"
    cfg_dir.mkdir()
    (cfg_dir / "valid.json").write_text('{"count": 42}', encoding="utf-8")
    (cfg_dir / "broken.json").write_text("{not-json", encoding="utf-8")

    class ValidMod(Module):
        settings_model = Cfg

        def on_load(self) -> None:
            pass

        def on_unload(self) -> None:
            pass

    class BadCfgMod(Module):
        settings_model = Cfg

        def on_load(self) -> None:
            pass

        def on_unload(self) -> None:
            pass

    class NoSettingsMod(Module):
        def on_load(self) -> None:
            pass

        def on_unload(self) -> None:
            pass

    storage = SimpleNamespace(data_dir=tmp_path)
    importer = ModuleImporter(tmp_path / "deps", _ns(storage=storage))

    loaded_valid = cast(Cfg, importer._load_module_settings(ValidMod, "valid"))
    assert loaded_valid.count == 42

    with pytest.raises(json.JSONDecodeError):
        importer._load_module_settings(BadCfgMod, "broken")

    assert importer._load_module_settings(NoSettingsMod, "none") is None
    in_memory_default = cast(Cfg, importer._load_module_settings(ValidMod, None))
    assert in_memory_default.count == 3

    # Corrupt schema raises ValidationError
    (cfg_dir / "schema-err.json").write_text(
        json.dumps({"count": "not-an-int"}), encoding="utf-8"
    )
    with pytest.raises(ValidationError):
        importer._load_module_settings(BadCfgMod, "schema-err")

    # _purge_imports deletes root & submodules
    pkg_name = "_tmp_fear_purge_pkg"
    sub_name = f"{pkg_name}.sub"
    sys.modules[pkg_name] = ModuleType(pkg_name)
    sys.modules[sub_name] = ModuleType(sub_name)
    ModuleImporter._purge_imports(pkg_name)
    assert pkg_name not in sys.modules
    assert sub_name not in sys.modules

    # _run_async_load_hooks & _unload_instances_async isolate module exceptions
    events: list[str] = []

    class BadAsync(Module):
        name = "BadAsync"

        def on_load(self) -> None:
            pass

        async def on_load_async(self) -> None:
            raise RuntimeError("bad load")

        async def on_unload_async(self) -> None:
            raise RuntimeError("bad unload async")

        def on_unload(self) -> None:
            raise RuntimeError("bad unload")

    class GoodAsync(Module):
        name = "GoodAsync"

        def on_load(self) -> None:
            pass

        async def on_load_async(self) -> None:
            events.append("good_load")

        async def on_unload_async(self) -> None:
            events.append("good_unload_async")

        def on_unload(self) -> None:
            events.append("good_unload")

    mods: list[Module] = [BadAsync(_ns()), GoodAsync(_ns())]
    await ModuleImporter._run_async_load_hooks(mods)
    await ModuleImporter._unload_instances_async(mods)
    assert events == ["good_load", "good_unload_async", "good_unload"]


async def test_module_loader_load_and_unload_flows(tmp_path: Path) -> None:
    modules_dir = tmp_path / "modules"
    mod_pkg = modules_dir / "sample"
    mod_pkg.mkdir(parents=True)
    (mod_pkg / "main.py").write_text(
        "from fearModule import Command, ClientType, Module\n"
        "class Sample(Module):\n"
        "    name = 'Sample'\n"
        "    def on_load(self):\n"
        "        cmd = Command('ping', '.', 'Ping', ClientType.USER)\n"
        "        self.add_commands([cmd])\n"
        "    def on_unload(self):\n"
        "        pass\n",
        encoding="utf-8",
    )

    loader = ModuleLoader(modules_dir, dependency_path=tmp_path / "deps")
    user_c = SimpleNamespace(
        add_handler=MagicMock(), remove_handler=MagicMock(), is_connected=False
    )
    bot_c = SimpleNamespace(
        add_handler=MagicMock(), remove_handler=MagicMock(), is_connected=False
    )
    fear = _ns(
        _user=user_c,
        _bot=bot_c,
        clients=[user_c, bot_c],
    )

    # Empty unload_all_async is a clean no-op
    await loader.unload_all_async(fear)
    assert loader.modules == []

    loader.load_in_client(fear)
    assert len(loader.modules) == 1
    assert loader.last_load_error is None
    assert "sample" in loader.module_load_durations

    await loader.unload_all_async(fear)
    assert loader.modules == []
    assert not loader._loaded_modules


def test_monitoring_report_views_and_formatters(tmp_path: Path) -> None:
    assert _format_bytes(None) == "N/A"
    assert "MiB" in _format_bytes(2 * 1024 * 1024)
    assert _format_duration(None) == "N/A"
    assert "d " in _format_duration(90000)

    modules_dir = tmp_path / "m"
    deps_dir = tmp_path / "d"
    modules_dir.mkdir()
    deps_dir.mkdir()
    fake_client = _ns(
        started_at=0.0,
        loader=SimpleNamespace(
            modules=[],
            last_load_duration=None,
            last_load_error="err",
            last_load_at=None,
            module_load_durations={"ModA": 0.05},
        ),
        module_manager=SimpleNamespace(
            installed=dict,
            storage=SimpleNamespace(modules_dir=modules_dir, dependencies_dir=deps_dir),
        ),
    )
    mon = SystemMonitor(fake_client)
    assert "**System monitoring**" in mon.render("help")
    assert "**System monitoring**" in mon.render("unknown-view")
    assert "**Modules**" in mon.render("modules")
    assert "ModA: 50 ms" in mon.render("modules")
    assert "**Disk**" in mon.render("disk")
    assert "**Memory**" in mon.render("memory")
    assert "**CPU**" in mon.render("cpu")
    assert "**FearClient process**" in mon.render("process")

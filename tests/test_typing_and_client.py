from __future__ import annotations

import asyncio
import inspect
import os
import signal
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Self, cast, get_type_hints
from unittest.mock import AsyncMock, MagicMock

import pytest

from config import PROXYSettings, Settings, get_settings
from src.client.client import FearClient
from src.fur.manager import ModuleManager
from src.loader.loader import ModuleLoader


def _ns(**kwargs: Any) -> Any:
    return cast(Any, SimpleNamespace(**kwargs))


def _set_required_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    get_settings.cache_clear()
    monkeypatch.setenv("API_ID", "12345")
    monkeypatch.setenv("API_HASH", "hash")
    monkeypatch.setenv("PHONE", "+10000000000")
    monkeypatch.setenv("NAME", "fear_test")
    monkeypatch.setenv("MODULES_DIR", str(tmp_path / "modules"))
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SESSIONS_DIR", str(tmp_path / "sessions"))


def test_fear_client_annotations_and_methods_match_runtime() -> None:
    """Prevent regressions where base SDK annotations hide runtime methods in ty."""
    hints = get_type_hints(FearClient)
    assert hints["loader"] is ModuleLoader
    assert hints["module_manager"] is ModuleManager

    for loader_method in (
        "load_in_client",
        "run_async_load_hooks",
        "run_async_unload_hooks",
        "unload_all_async",
    ):
        assert callable(getattr(ModuleLoader, loader_method))

    assert inspect.iscoroutinefunction(ModuleLoader.run_async_load_hooks)
    assert inspect.iscoroutinefunction(ModuleLoader.run_async_unload_hooks)
    assert inspect.iscoroutinefunction(ModuleLoader.unload_all_async)

    assert inspect.iscoroutinefunction(ModuleManager.install_url)
    assert inspect.iscoroutinefunction(ModuleManager.install_archive)


async def test_fear_client_setup_start_and_restart_lifecycle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_required_env(monkeypatch, tmp_path)
    try:
        fc = FearClient(
            name="fear_test",
            api_id=12345,
            api_hash="hash",
            phone="+10000000000",
        )
        assert isinstance(fc.loader, ModuleLoader)
        assert isinstance(fc.module_manager, ModuleManager)

        user = _ns(
            start=AsyncMock(),
            stop=AsyncMock(),
            get_bot_token=AsyncMock(return_value=("bot:token", False)),
            setup_bot_settings=AsyncMock(side_effect=asyncio.CancelledError()),
        )

        class _FakeBot:
            def __init__(self) -> None:
                self.start = AsyncMock()
                self.stop = AsyncMock()

            async def __aenter__(self) -> Self:
                return self

            async def __aexit__(self, *args: object) -> None:
                return None

        bot = _FakeBot()
        monkeypatch.setattr("src.client.client.create_user", lambda _: user)
        monkeypatch.setattr("src.client.client.create_bot", lambda _: cast(Any, bot))

        fc.loader.load_in_client = MagicMock()
        fc.loader.run_async_load_hooks = AsyncMock()
        fc.loader.run_async_unload_hooks = AsyncMock()
        fc.loader.modules = [cast(Any, SimpleNamespace(name="Sys", version="1.0.0"))]

        await fc.setup()
        assert fc.clients == [user, bot]
        assert fc.startup is False
        user.start.assert_awaited_once_with(use_qr=True)
        user.get_bot_token.assert_awaited_once()
        user.setup_bot_settings.assert_awaited_once_with(bot)
        user.stop.assert_awaited_once()
        fc.loader.load_in_client.assert_called_once_with(fc)
        fc.loader.run_async_load_hooks.assert_awaited_once()

        # Subsequent setup with cached token & active restart_message skips QR & bot setup
        fc.startup = True
        fc.restart_message = _ns(edit=AsyncMock())
        user.get_bot_token = AsyncMock(return_value=("bot:cached", True))
        await fc.setup()
        user.stop.assert_awaited()

        # start() calls setup() + compose() and propagates compose errors cleanly
        compose_mock = AsyncMock()
        monkeypatch.setattr("src.client.client.compose", compose_mock)
        monkeypatch.setattr(fc, "setup", AsyncMock())
        await fc.start()
        compose_mock.assert_awaited_once_with(fc.clients)

        monkeypatch.setattr(
            "src.client.client.compose", AsyncMock(side_effect=RuntimeError("net"))
        )
        with pytest.raises(RuntimeError, match="net"):
            await fc.start()

        # _scheduled_restart runs full unload/reload/start & updates restart_message
        restart_msg = _ns(edit=AsyncMock())
        fc.restart_message = restart_msg
        await fc._scheduled_restart()
        assert fc.loader.run_async_unload_hooks.await_count == 1
        assert fc.loader.run_async_load_hooks.await_count == 3
        assert "reloaded" in restart_msg.edit.call_args.args[0]
        assert fc.restart_message is None

        # restart() schedules _create_restart_task idempotently while pending
        fc.restart()
        await asyncio.sleep(0)
        first_task = fc.restart_task
        assert first_task is not None
        fc._create_restart_task()
        assert fc.restart_task is first_task
        await first_task

        # _exec_process_restart handles os.execv and OSError gracefully
        execv_calls: list[tuple[str, list[str]]] = []

        def fake_execv(exe: str, argv: list[str]) -> None:
            execv_calls.append((exe, argv))
            raise OSError("simulated")

        monkeypatch.setattr(os, "execv", fake_execv)
        FearClient._exec_process_restart()
        assert execv_calls == [(sys.executable, [sys.executable, *sys.argv])]

        loop_spy = MagicMock()
        monkeypatch.setattr(asyncio, "get_running_loop", lambda: loop_spy)
        fc.restart_process()
        loop_spy.call_later.assert_called_once_with(2.0, fc._exec_process_restart)
    finally:
        get_settings.cache_clear()


async def test_scheduled_restart_restarts_clients_after_module_load_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_required_env(monkeypatch, tmp_path)
    try:
        events: list[str] = []
        user = _ns(
            stop=AsyncMock(), start=AsyncMock(side_effect=lambda: events.append("user"))
        )
        bot = _ns(
            stop=AsyncMock(), start=AsyncMock(side_effect=lambda: events.append("bot"))
        )
        loader = _ns(
            run_async_unload_hooks=AsyncMock(
                side_effect=lambda: events.append("unload")
            ),
            prepare_reload=MagicMock(side_effect=lambda _: events.append("prepare")),
            load_in_client=MagicMock(side_effect=RuntimeError("replacement failed")),
            restore_previous_generation=AsyncMock(
                side_effect=lambda: events.append("restore")
            ),
        )
        fc = FearClient(
            name="fear_test",
            api_id=12345,
            api_hash="hash",
            phone="+10000000000",
        )
        fc._user = user
        fc._bot = bot
        fc.loader = loader
        restart_message = _ns(edit=AsyncMock())
        fc.restart_message = restart_message

        await fc._scheduled_restart()

        assert events == ["unload", "prepare", "restore", "user", "bot"]
        loader.load_in_client.assert_called_once_with(fc)
        restart_message.edit.assert_awaited_once()
        assert fc.restart_message is None
    finally:
        get_settings.cache_clear()


async def test_main_shutdown_is_idempotent_and_calls_unload_all_async(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import main

    _set_required_env(monkeypatch, tmp_path)
    try:
        unload_mock = AsyncMock()
        user = SimpleNamespace(is_connected=True, stop=AsyncMock())
        bot = SimpleNamespace(is_connected=False, stop=AsyncMock())
        registered_signals: list[tuple[Any, Any]] = []

        fake_client = SimpleNamespace(
            _user=user,
            _bot=bot,
            loader=SimpleNamespace(unload_all_async=unload_mock),
            start=AsyncMock(side_effect=asyncio.CancelledError()),
        )

        monkeypatch.setattr(main, "FearClient", lambda **_: fake_client)

        real_loop = asyncio.get_running_loop()

        def capture_signal_handler(sig: Any, callback: Any) -> None:
            registered_signals.append((sig, callback))
            if sig == signal.SIGTERM:
                raise NotImplementedError("unsupported on platform")

        monkeypatch.setattr(real_loop, "add_signal_handler", capture_signal_handler)

        await main.main()

        assert [sig for sig, _ in registered_signals] == [signal.SIGINT, signal.SIGTERM]
        # Invoke captured SIGINT callback AFTER CancelledError shutdown completed;
        # shutdown() must remain idempotent and unload_all_async must run only once.
        sigint_callback = registered_signals[0][1]
        sigint_callback()
        await asyncio.sleep(0)

        unload_mock.assert_awaited_once_with(fake_client)
        user.stop.assert_awaited_once_with(block=True, clear_handlers=True)
        bot.stop.assert_not_awaited()
    finally:
        get_settings.cache_clear()


async def test_main_cleans_up_after_startup_error_and_unload_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import main

    _set_required_env(monkeypatch, tmp_path)
    try:
        user = SimpleNamespace(is_connected=True, stop=AsyncMock())
        bot = SimpleNamespace(
            is_connected=True,
            stop=AsyncMock(side_effect=RuntimeError("stop failed")),
        )
        unload = AsyncMock(side_effect=RuntimeError("unload failed"))
        fake_client = SimpleNamespace(
            _user=user,
            _bot=bot,
            loader=SimpleNamespace(unload_all_async=unload),
            start=AsyncMock(side_effect=RuntimeError("startup failed")),
        )
        monkeypatch.setattr(main, "FearClient", lambda **_: fake_client)
        monkeypatch.setattr(
            asyncio.get_running_loop(),
            "add_signal_handler",
            lambda *_: None,
        )

        with pytest.raises(RuntimeError, match="startup failed"):
            await main.main()

        unload.assert_awaited_once_with(fake_client)
        user.stop.assert_awaited_once_with(block=True, clear_handlers=True)
        bot.stop.assert_awaited_once_with(block=True, clear_handlers=True)
    finally:
        get_settings.cache_clear()


def test_config_settings_and_proxy_variants(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_required_env(monkeypatch, tmp_path)
    try:
        s1 = get_settings()
        s2 = get_settings()
        assert s1 is s2
        assert isinstance(s1, Settings)
        assert (tmp_path / "sessions").is_dir()

        http_proxy = PROXYSettings(
            HOST="127.0.0.1",
            PORT=8080,
            USER="u",
            PASSWORD="p",
            TYPE="http",
        ).HTTP
        assert http_proxy is not None

        socks_proxy = PROXYSettings(
            HOST="127.0.0.1",
            PORT=1080,
            TYPE="socks5",
        ).SOCKS5
        assert socks_proxy is not None
    finally:
        get_settings.cache_clear()

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from modules.system.handlers import fur, help, widget
from modules.system.handlers.fur.common import (
    ARCHIVE_INSTALL_STAGES,
    make_progress_reporter,
    respond,
)
from modules.system.monitoring import SystemMonitor
from modules.system.monitoring.utils import _directory_size
from src.client.filters import owner_only_filter
from src.client.utils.waiter import MessageWaiter
from src.client.widgets import (
    WIDGET_MAX_COMPRESSED_BYTES,
    WIDGET_MAX_DATA_BYTES,
    WIDGET_MAX_RAW_BYTES,
    owner_widget_filter,
    send_owner_widget,
    validate_widget_data,
    validate_widget_html,
)


def test_panel_html_fits_telegram_widget_limits() -> None:
    raw = validate_widget_html(widget._PANEL_HTML)
    assert len(raw) <= WIDGET_MAX_RAW_BYTES


def test_widget_validation_rejects_invalid_inputs() -> None:
    with pytest.raises(ValueError, match="empty"):
        validate_widget_html("")

    with pytest.raises(ValueError, match="NUL"):
        validate_widget_html("<b>\x00</b>")

    with pytest.raises(ValueError, match=str(WIDGET_MAX_RAW_BYTES)):
        validate_widget_html("x" * (WIDGET_MAX_RAW_BYTES + 1))

    incompressible = "".join(chr(0x4E00 + i) for i in range(4500))
    with pytest.raises(ValueError, match=str(WIDGET_MAX_COMPRESSED_BYTES)):
        validate_widget_html(incompressible)

    assert validate_widget_data(None) is None
    with pytest.raises(ValueError, match=str(WIDGET_MAX_DATA_BYTES)):
        validate_widget_data("x" * (WIDGET_MAX_DATA_BYTES + 1))


async def test_send_owner_widget_and_handlers() -> None:
    bot = SimpleNamespace(
        owner_id=777,
        send_widget=AsyncMock(return_value=SimpleNamespace(id=10)),
        answer_widget_query=AsyncMock(return_value=True),
        edit_message_widget_data=AsyncMock(return_value=True),
        fear=SimpleNamespace(
            started_at=0.0,
            loader=SimpleNamespace(
                modules=[SimpleNamespace(name="System", version="1.0.0")]
            ),
            module_manager=SimpleNamespace(installed=lambda: {"dick-shake": "1.0.1"}),
        ),
    )

    await send_owner_widget(bot, "<b>ok</b>", chat_data='{"a":1}')  # type: ignore[arg-type]
    assert bot.send_widget.await_count == 1

    await widget.widget_handler(
        bot,  # type: ignore[arg-type]
        SimpleNamespace(from_user=SimpleNamespace(id=777)),  # type: ignore[arg-type]
    )
    assert bot.send_widget.await_count == 2

    query = SimpleNamespace(
        id="42",
        data="modules",
        chat=SimpleNamespace(id=777),
        message_id=10,
        from_user=SimpleNamespace(id=777),
    )
    await widget.widget_query_handler(bot, query)  # type: ignore[arg-type]
    bot.answer_widget_query.assert_awaited_once()
    bot.edit_message_widget_data.assert_awaited_once()

    owner_filter = owner_widget_filter()
    assert owner_filter(bot, SimpleNamespace(from_user=SimpleNamespace(id=777)))
    assert not owner_filter(bot, SimpleNamespace(from_user=SimpleNamespace(id=999)))


async def test_message_waiter_sends_waits_and_cleans_up() -> None:
    waiter = MessageWaiter()
    sent = SimpleNamespace(delete=AsyncMock())
    reply = SimpleNamespace(text="ok")
    client = SimpleNamespace(
        send_message=AsyncMock(return_value=sent),
        send_voice=AsyncMock(return_value=sent),
        send_video_note=AsyncMock(return_value=sent),
    )

    async def resolve_soon() -> None:
        await asyncio.sleep(0.01)
        pool_item = waiter.message_pool[1]
        pool_item.message = reply  # type: ignore[assignment]
        pool_item.event.set()

    task = asyncio.create_task(resolve_soon())
    result = await waiter.send_message_wait(
        client,  # type: ignore[arg-type]
        1,
        "hello",
        delete=True,
        timeout=1.0,
    )
    await task
    assert result is reply
    sent.delete.assert_awaited_once()
    assert 1 not in waiter.message_pool

    # Timeout cleans up message_pool
    timed_out = await waiter.send_voice_wait(
        client,  # type: ignore[arg-type]
        2,
        "voice.ogg",
        delete=False,
        timeout=0.01,
    )
    assert timed_out is None
    assert 2 not in waiter.message_pool


def test_system_monitor_storage_is_thread_safe(tmp_path: Path) -> None:
    modules_dir = tmp_path / "modules"
    deps_dir = tmp_path / "deps"
    modules_dir.mkdir()
    deps_dir.mkdir()
    (modules_dir / "a.py").write_bytes(b"12345")
    (deps_dir / "b.bin").write_bytes(b"1234567890")

    calls = 0

    def installed() -> dict[str, str]:
        nonlocal calls
        calls += 1
        return {"mod": "1.0.0"}

    fake_client = SimpleNamespace(
        started_at=0.0,
        loader=SimpleNamespace(
            modules=[],
            last_load_duration=0.1,
            last_load_error=None,
            last_load_at="now",
            module_load_durations={},
        ),
        module_manager=SimpleNamespace(
            installed=installed,
            storage=SimpleNamespace(
                modules_dir=modules_dir,
                dependencies_dir=deps_dir,
            ),
        ),
    )
    monitor = SystemMonitor(fake_client)  # type: ignore[arg-type]

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: monitor._storage(), range(8)))

    assert all(item == (5, 10, 1) for item in results)
    assert calls == 1
    assert _directory_size(modules_dir) == 5

    overview = monitor.render("overview")
    assert "**FearClient System**" in overview
    assert "**CPU**" in overview
    assert "**Disk**" in overview


def test_help_bot_command_does_not_require_global_user() -> None:
    bot_cmd = help.botCommand()
    assert bot_cmd.handlers


async def test_fur_list_avoids_duplicate_registry_fetch() -> None:
    fetch_mock = AsyncMock()
    manager = SimpleNamespace(
        installed=lambda: {"a": "1.0.0"},
        registry=SimpleNamespace(
            fetch=fetch_mock,
            list_modules=dict,
        ),
    )
    msg = SimpleNamespace(edit=AsyncMock())
    await fur.list._show_modules(msg, manager, fetch_registry=False)  # type: ignore[arg-type]
    fetch_mock.assert_not_called()
    msg.edit.assert_awaited_once()


async def test_common_helpers_and_lazy_config_import() -> None:
    import config

    assert config.config is not None

    flt = owner_only_filter()
    bot = SimpleNamespace(owner_id=55)
    assert flt(bot, SimpleNamespace(from_user=SimpleNamespace(id=55)))
    assert not flt(bot, SimpleNamespace(from_user=SimpleNamespace(id=1)))

    msg = SimpleNamespace(
        edit=AsyncMock(), reply_text=AsyncMock(return_value="replied")
    )
    assert await respond(msg, "hi", is_bot=False) is msg  # type: ignore[arg-type]
    msg.edit.assert_awaited_once_with("hi")
    assert await respond(msg, "hi", is_bot=True) == "replied"  # type: ignore[arg-type]
    msg.reply_text.assert_awaited_once_with("hi")

    status = SimpleNamespace(edit=AsyncMock())
    reporter = make_progress_reporter(
        status,  # type: ignore[arg-type]
        "**Install**",
        ARCHIVE_INSTALL_STAGES,
    )
    await reporter(ARCHIVE_INSTALL_STAGES[1])
    rendered = status.edit.call_args.args[0]
    assert "✅ Проверка архива и распаковка" in rendered
    assert "⏳ Установка зависимостей" in rendered

    await reporter("Неизвестный этап")
    assert "⏳ Неизвестный этап" in status.edit.call_args.args[0]

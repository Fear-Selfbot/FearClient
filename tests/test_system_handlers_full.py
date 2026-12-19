from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock

from fearModule import ClientType

from modules.system.handlers import help, monitoring, reload, widget
from modules.system.handlers.fur import (
    install,
    install_url,
    remove,
    update,
    upload,
)
from modules.system.handlers.fur import list as fur_list
from modules.system.main import System
from src.fur.exceptions import ModuleInstallError, ModuleNotInstalledError


def _ns(**kwargs: Any) -> Any:
    return cast(Any, SimpleNamespace(**kwargs))


def test_system_module_on_load_and_on_unload() -> None:
    fear = _ns()
    sys_mod = System(fear)
    sys_mod.on_load()
    assert monitoring._monitor is not None
    assert sys_mod.user_handlers
    assert sys_mod.bot_handlers
    assert sys_mod.secretary_handlers

    sys_mod.on_unload()
    assert monitoring._monitor is None


async def test_help_and_reload_handlers() -> None:
    mod_with_cmds = SimpleNamespace(
        header="📦 Demo",
        get_commands=lambda ct: (
            "📦 Demo\n.ping — Pong"
            if ct == ClientType.USER
            else (
                "📦 Demo\n.sec — Sec"
                if ct == ClientType.SECRETARY
                else "📦 Demo\n/b — Bot"
            )
        ),
    )
    user_client = _ns(
        fear=SimpleNamespace(
            loader=SimpleNamespace(modules=[mod_with_cmds]),
            restart=MagicMock(),
            restart_message=None,
        )
    )

    msg = _ns(
        chat=SimpleNamespace(id=1, type=SimpleNamespace(name="PRIVATE")),
        from_user=SimpleNamespace(id=999),
        edit=AsyncMock(),
        edit_text=AsyncMock(return_value="edited-reload"),
        reply=AsyncMock(return_value=_ns(edit=AsyncMock())),
    )
    await help.help_handler(user_client, msg)
    rendered = msg.edit.call_args.args[0]
    assert ".ping — Pong" in rendered
    assert ".sec — Sec" in rendered

    empty_client = _ns(fear=SimpleNamespace(loader=SimpleNamespace(modules=[])))
    await help.help_handler(empty_client, msg)
    assert msg.edit.call_args.args[0] == "Команды отсутствуют."

    await help.help_handler_bot(user_client, msg)
    assert "/b — Bot" in msg.reply.call_args.args[0]

    await help.help_handler_bot(empty_client, msg)
    assert msg.reply.call_args.args[0] == "Команды отсутствуют."

    await reload.reload_handler(user_client, msg)
    assert user_client.fear.restart_message == "edited-reload"
    user_client.fear.restart.assert_called_once()


async def test_monitoring_handler_all_branches() -> None:
    monitoring.set_monitor(None)
    fear = SimpleNamespace(restart_process=MagicMock())
    client = _ns(fear=fear)
    msg = _ns(command=["sys"], edit=AsyncMock())

    await monitoring.system_handler(client, msg)
    assert "not initialized" in msg.edit.call_args.args[0]

    fake_monitor = SimpleNamespace(
        client=fear,
        render=MagicMock(
            side_effect=lambda view: (
                "**FearClient System**\n**CPU**\n**Runtime**"
                if view == "overview"
                else "CPU ok"
            )
        ),
    )
    monitoring.set_monitor(cast(Any, fake_monitor))

    try:
        # Overview
        await monitoring.system_handler(client, _ns(command=["sys"], edit=msg.edit))
        assert "🖥️ **FearClient System**" in msg.edit.call_args.args[0]

        # Single view + help
        await monitoring.system_handler(
            client, _ns(command=["sys", "cpu"], edit=msg.edit)
        )
        assert "Use `.sys help`" in msg.edit.call_args.args[0]

        await monitoring.system_handler(
            client, _ns(command=["sys", "a", "b"], edit=msg.edit)
        )
        assert ".sys restart bot" in msg.edit.call_args.args[0]

        # Restart process supported vs unsupported
        await monitoring.system_handler(
            client, _ns(command=["sys", "restart", "bot"], edit=msg.edit)
        )
        fear.restart_process.assert_called_once()

        no_restart_fear = SimpleNamespace()
        fake_monitor.client = no_restart_fear
        await monitoring.system_handler(
            _ns(fear=no_restart_fear),
            _ns(command=["sys", "restart", "bot"], edit=msg.edit),
        )
        assert "not supported" in msg.edit.call_args.args[0]

        # Render error path
        fake_monitor.render = MagicMock(side_effect=RuntimeError("boom"))
        await monitoring.system_handler(
            _ns(fear=no_restart_fear),
            _ns(command=["sys"], edit=msg.edit),
        )
        assert "System monitoring failed" in msg.edit.call_args.args[0]
    finally:
        monitoring.set_monitor(None)


async def test_fur_install_install_url_remove_and_update_handlers() -> None:
    manager = SimpleNamespace(
        refresh=AsyncMock(),
        install=AsyncMock(return_value="1.2.3"),
        install_url=AsyncMock(return_value=SimpleNamespace(id="pkg", version="1.0.0")),
        remove=AsyncMock(),
        installed=MagicMock(return_value={"alpha": "1.0.0", "beta": "1.0.0"}),
        update=AsyncMock(side_effect=["1.1.0", "1.0.0"]),
    )
    fear = SimpleNamespace(
        module_manager=manager,
        restart=MagicMock(),
        restart_message=None,
    )
    client = _ns(fear=fear)

    # .fins invalid usage + @latest + ModuleInstallError + bot success
    msg_bad = _ns(command=["fins"], edit=AsyncMock(), reply=AsyncMock())
    await install.install_handler(client, msg_bad)
    assert "Использование:" in msg_bad.edit.call_args.args[0]

    msg_empty_ver = _ns(command=["fins", "demo@"], edit=AsyncMock())
    await install.install_handler(client, msg_empty_ver)
    assert "Использование:" in msg_empty_ver.edit.call_args.args[0]

    status_bot = _ns(edit=AsyncMock(return_value="bot-edited"))
    msg_bot = _ns(
        command=["fins", "demo@latest"],
        reply=AsyncMock(return_value=status_bot),
    )
    await install.install_bot_handler(client, msg_bot)
    assert manager.install.call_args is not None
    assert manager.install.call_args.args == ("demo",)
    assert manager.install.call_args.kwargs["version"] is None
    assert callable(manager.install.call_args.kwargs["progress"])
    assert fear.restart_message is status_bot
    status_bot.edit.assert_awaited()

    manager.install = AsyncMock(side_effect=ModuleInstallError("fail"))
    msg_err = _ns(command=["fins", "demo@1.0.0"], edit=AsyncMock())
    await install.install_handler(client, msg_err)
    assert "Не удалось установить" in msg_err.edit.call_args.args[0]

    # .finsurl usage + bad sha + success + error
    u_bad = _ns(command=["finsurl"], edit=AsyncMock())
    await install_url.install_url_handler(client, u_bad)
    assert "Использование:" in u_bad.edit.call_args.args[0]

    u_sha = _ns(
        command=["finsurl", "https://example.com/a.zip", "xyz"], edit=AsyncMock()
    )
    await install_url.install_url_handler(client, u_sha)
    assert "64" in u_sha.edit.call_args.args[0]

    u_ok = _ns(
        command=["finsurl", "https://example.com/a.zip", "a" * 64],
        edit=AsyncMock(side_effect=[None, "edited-url"]),
    )
    await install_url.install_url_handler(client, u_ok)
    manager.install_url.assert_awaited()

    manager.install_url = AsyncMock(side_effect=ModuleInstallError("bad url"))
    u_err = _ns(command=["finsurl", "https://example.com/a.zip"], edit=AsyncMock())
    await install_url.install_url_handler(client, u_err)
    assert "Не удалось установить" in u_err.edit.call_args.args[0]

    # .frem usage + not installed + install error + bot success
    await remove.remove_handler(client, _ns(command=["frem"], edit=AsyncMock()))
    manager.remove = AsyncMock(side_effect=ModuleNotInstalledError("x"))
    r_miss = _ns(command=["frem", "x"], edit=AsyncMock())
    await remove.remove_handler(client, r_miss)
    assert "не установлен" in r_miss.edit.call_args.args[0]

    manager.remove = AsyncMock(side_effect=ModuleInstallError("rm err"))
    r_err = _ns(command=["frem", "x"], edit=AsyncMock())
    await remove.remove_handler(client, r_err)
    assert "Не удалось удалить" in r_err.edit.call_args.args[0]

    manager.remove = AsyncMock()
    bot_status = _ns(edit=AsyncMock())
    r_bot = _ns(command=["frem", "x"], reply=AsyncMock(return_value=bot_status))
    await remove.remove_bot_handler(client, r_bot)
    assert fear.restart_message is bot_status

    # .fupd usage + refresh err + empty + mixed outcomes (updated/unchanged/error)
    await update.update_handler(
        client, _ns(command=["fupd", "a", "b"], edit=AsyncMock())
    )
    manager.refresh = AsyncMock(side_effect=ModuleInstallError("net"))
    up_err = _ns(command=["fupd"], edit=AsyncMock())
    await update.update_handler(client, up_err)
    assert "Не удалось получить" in up_err.edit.call_args.args[0]

    manager.refresh = AsyncMock()
    manager.installed = MagicMock(return_value={})
    up_empty = _ns(command=["fupd"], edit=AsyncMock())
    await update.update_handler(client, up_empty)
    assert "Нет установленных" in up_empty.edit.call_args.args[0]

    manager.installed = MagicMock(return_value={"alpha": "1.0.0", "beta": "1.0.0"})
    manager.update = AsyncMock(side_effect=["1.1.0", "1.0.0"])
    up_ok = _ns(command=["fupd"], edit=AsyncMock(return_value="up-edited"))
    await update.update_handler(client, up_ok)
    assert "alpha: 1.0.0 → 1.1.0" in up_ok.edit.call_args.args[0]

    manager.update = AsyncMock(side_effect=ModuleNotInstalledError("gone"))
    up_bot_fail = _ns(
        command=["fupd", "missing"],
        reply=AsyncMock(return_value=None),
    )
    await update.update_bot_handler(client, up_bot_fail)
    up_bot_fail.reply.assert_awaited()


async def test_fur_upload_and_list_handlers(tmp_path: Path) -> None:
    upload._pending_prompts.clear()

    # Prompt eviction beyond _MAX_PENDING_PROMPTS
    for mid in range(upload._MAX_PENDING_PROMPTS + 3):
        prompt_msg = _ns(
            reply_text=AsyncMock(
                return_value=SimpleNamespace(chat=SimpleNamespace(id=10), id=mid)
            )
        )
        await upload.upload_prompt_handler(_ns(), prompt_msg)
    assert len(upload._pending_prompts) == upload._MAX_PENDING_PROMPTS

    status_msg = _ns(edit=AsyncMock(return_value="done-upload"))
    storage = SimpleNamespace(fur_dir=tmp_path)
    manager = SimpleNamespace(
        storage=storage,
        install_archive=AsyncMock(
            return_value=SimpleNamespace(id="mod", version="1.0.0")
        ),
    )
    fear = SimpleNamespace(
        module_manager=manager, restart=MagicMock(), restart_message=None
    )
    client = _ns(
        me=SimpleNamespace(id=1),
        fear=fear,
        download_media=AsyncMock(return_value=str(tmp_path / "m.zip")),
    )

    valid_reply_id = upload._MAX_PENDING_PROMPTS + 2
    # Non-matching / non-zip / oversized / download failure / success
    await upload.upload_archive_handler(
        client,
        _ns(chat=None, from_user=None, reply_to_message=None),
    )
    await upload.upload_archive_handler(
        client,
        _ns(
            chat=SimpleNamespace(id=10),
            from_user=SimpleNamespace(id=1),
            reply_to_message=SimpleNamespace(id=valid_reply_id),
            document=SimpleNamespace(file_name="bad.txt", file_size=10),
            reply_text=AsyncMock(),
        ),
    )
    assert (10, valid_reply_id) in upload._pending_prompts

    oversized_msg = _ns(
        chat=SimpleNamespace(id=10),
        from_user=SimpleNamespace(id=1),
        reply_to_message=SimpleNamespace(id=valid_reply_id),
        document=SimpleNamespace(file_name="big.zip", file_size=10**9),
        reply_text=AsyncMock(),
    )
    await upload.upload_archive_handler(client, oversized_msg)
    assert (10, valid_reply_id) not in upload._pending_prompts

    # Re-prompt and perform full upload + error branch
    await upload.upload_prompt_handler(
        client,
        _ns(
            reply_text=AsyncMock(
                return_value=SimpleNamespace(chat=SimpleNamespace(id=10), id=999)
            )
        ),
    )
    upload_ok = _ns(
        chat=SimpleNamespace(id=10),
        from_user=SimpleNamespace(id=1),
        reply_to_message=SimpleNamespace(id=999),
        document=SimpleNamespace(file_name="mod.zip", file_size=100),
        reply_text=AsyncMock(return_value=status_msg),
    )
    await upload.upload_archive_handler(client, upload_ok)
    manager.install_archive.assert_awaited_once()
    fear.restart.assert_called()

    # Empty download_media path triggers error edit
    await upload.upload_prompt_handler(
        client,
        _ns(
            reply_text=AsyncMock(
                return_value=SimpleNamespace(chat=SimpleNamespace(id=10), id=1000)
            )
        ),
    )
    client.download_media = AsyncMock(return_value=None)
    err_status = _ns(edit=AsyncMock())
    await upload.upload_archive_handler(
        client,
        _ns(
            chat=SimpleNamespace(id=10),
            from_user=SimpleNamespace(id=1),
            reply_to_message=SimpleNamespace(id=1000),
            document=SimpleNamespace(file_name="mod.zip", file_size=100),
            reply_text=AsyncMock(return_value=err_status),
        ),
    )
    assert "Не удалось установить архив" in err_status.edit.call_args.args[0]

    # fur.list handlers & callback branches
    entry = SimpleNamespace(latest="1.2.0", versions={"1.0.0": None, "1.2.0": None})
    list_manager = _ns(
        refresh=AsyncMock(),
        installed=MagicMock(return_value={"alpha": "1.0.0"}),
        get_installed_version=MagicMock(return_value="1.0.0"),
        registry=SimpleNamespace(
            fetch=AsyncMock(),
            list_modules=lambda: {"alpha": entry},
            get_module=lambda name: entry if name == "alpha" else None,
        ),
    )
    list_fear = SimpleNamespace(module_manager=list_manager)
    bot_client = _ns(
        me=SimpleNamespace(id=55, is_bot=True),
        owner_id=55,
        fear=list_fear,
        delete_business_messages=AsyncMock(),
    )
    user_client = _ns(
        me=SimpleNamespace(id=55, is_bot=False),
        fear=list_fear,
        delete_business_messages=AsyncMock(),
    )

    await fur_list.list_handler(user_client, _ns(edit=AsyncMock()))
    bot_status = _ns(edit=AsyncMock())
    bot_list_message = _ns(reply=AsyncMock(return_value=bot_status))
    await fur_list.list_bot_handler(bot_client, bot_list_message)
    bot_list_message.reply.assert_awaited_once()
    assert bot_status.edit.await_count == 2

    list_manager.registry.fetch = AsyncMock(side_effect=ModuleInstallError("offline"))
    bot_error_status = _ns(edit=AsyncMock())
    l_err = _ns(edit=AsyncMock(), reply=AsyncMock(return_value=bot_error_status))
    await fur_list.list_handler(user_client, l_err)
    await fur_list.list_bot_handler(bot_client, l_err)
    assert "Не удалось получить реестр" in l_err.edit.call_args.args[0]
    l_err.reply.assert_awaited_once()
    assert "Не удалось получить реестр" in bot_error_status.edit.call_args.args[-1]

    # Callback permission denied + invalid data + module selection + back + version click
    cb_denied = _ns(
        message=_ns(text=""),
        from_user=SimpleNamespace(id=999),
        data="alpha",
        answer=AsyncMock(),
    )
    await fur_list.list_callback(user_client, cb_denied)
    cb_denied.answer.assert_awaited_with("Недостаточно прав.", show_alert=True)

    cb_bad_data = _ns(
        message=_ns(text=""),
        from_user=SimpleNamespace(id=55),
        data=123,
        answer=AsyncMock(),
    )
    await fur_list.list_callback(user_client, cb_bad_data)
    cb_bad_data.answer.assert_awaited_with(
        "Некорректные данные кнопки.", show_alert=True
    )

    cb_msg = _ns(
        id=77,
        text="Модуль: alpha\n...",
        business_connection_id="biz-1",
        edit=AsyncMock(),
        answer=AsyncMock(),
        delete=AsyncMock(),
    )
    await fur_list.list_callback(
        user_client,
        _ns(
            message=cb_msg,
            from_user=SimpleNamespace(id=55),
            data="alpha",
            answer=AsyncMock(),
        ),
    )
    cb_msg.edit.assert_awaited()

    await fur_list.list_callback(
        user_client,
        _ns(
            message=cb_msg,
            from_user=SimpleNamespace(id=55),
            data="b",
            answer=AsyncMock(),
        ),
    )
    list_manager.registry.fetch.assert_awaited()

    await fur_list.list_callback(
        user_client,
        _ns(
            message=cb_msg,
            from_user=SimpleNamespace(id=55),
            data="v:1.2.0",
            answer=AsyncMock(),
        ),
    )
    cb_msg.answer.assert_awaited_with(".fins alpha@1.2.0")
    user_client.delete_business_messages.assert_awaited_once()

    cb_bot_msg = _ns(
        id=88,
        text="Модуль: alpha",
        business_connection_id=None,
        answer=AsyncMock(),
        delete=AsyncMock(),
    )
    await fur_list.list_bot_callback(
        bot_client,
        _ns(
            message=cb_bot_msg,
            from_user=SimpleNamespace(id=55),
            data="v:latest",
            answer=AsyncMock(),
        ),
    )
    cb_bot_msg.delete.assert_awaited_once()


async def test_widget_helper_edges() -> None:
    assert widget._format_uptime(None) == "N/A"
    assert "h " in widget._format_uptime(-5000.0)

    empty_bot = _ns(
        owner_id=777,
        answer_widget_query=AsyncMock(),
        edit_message_widget_data=AsyncMock(),
        fear=SimpleNamespace(
            started_at=None,
            loader=SimpleNamespace(modules=[]),
            module_manager=SimpleNamespace(installed=dict),
        ),
    )
    query = _ns(
        id="q1",
        data=b"modules",
        chat=None,
        message_id=None,
    )
    await widget.widget_query_handler(empty_bot, query)
    empty_bot.answer_widget_query.assert_awaited_once()
    empty_bot.edit_message_widget_data.assert_not_awaited()

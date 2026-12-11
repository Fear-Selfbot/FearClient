from __future__ import annotations

import asyncio
import io
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock

import pytest
from pyrogram import Client
from pyrogram.errors import FloodWait

from config import get_settings
from modules.system.monitoring import SystemMonitor
from modules.system.monitoring.platform_metrics import (
    _cpu_percent,
    _linux_temperature,
    _read_cpu_times,
    _read_meminfo,
)
from src.client.types import FearBot, FearUser
from src.client.utils.botCache import BotTokenCache
from src.client.utils.botFather import BOTFATHER, BotFather
from src.client.utils.botSetup import BOT_DESCRIPTION, BotSetup
from src.client.utils.settings import get_settings as get_client_settings


def _ns(**kwargs: Any) -> Any:
    return cast(Any, SimpleNamespace(**kwargs))


# -------------------- BotTokenCache --------------------


def test_bot_token_cache_lifecycle(tmp_path: Path) -> None:
    cache = BotTokenCache("acc1", ttl=60, cache_dir=tmp_path)
    assert cache.get() is None

    with pytest.raises(ValueError, match="Invalid bot token"):
        cache.set("not-a-token")

    valid_token = "123456:ABCdef_12345-xyz"
    cache.set(valid_token)
    assert cache.get() == valid_token

    # Expired token returns None
    expired = {"token": valid_token, "created_at": time.time() - 120}
    cache.cache_file.write_text(json.dumps(expired), encoding="utf-8")
    assert cache.get() is None

    # Corrupt JSON / bad token payload returns None
    cache.cache_file.write_text("{corrupt", encoding="utf-8")
    assert cache.get() is None
    cache.cache_file.write_text(
        json.dumps({"token": "bad", "created_at": time.time()}), encoding="utf-8"
    )
    assert cache.get() is None

    cache.clear()
    assert not cache.cache_file.exists()


# -------------------- BotFather --------------------


async def test_botfather_token_discovery_and_creation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get_settings.cache_clear()
    monkeypatch.setenv("API_ID", "11")
    monkeypatch.setenv("API_HASH", "h")
    monkeypatch.setenv("PASSWORD", "pw")
    monkeypatch.setenv("PHONE", "+1")
    monkeypatch.setenv("NAME", "t")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SESSIONS_DIR", str(tmp_path / "sessions"))

    try:
        client = _ns(
            name="demo",
            delete_messages=AsyncMock(side_effect=RuntimeError("cleanup failed")),
            start_bot=AsyncMock(),
        )
        waiter = _ns(send_message_wait=AsyncMock())
        bf = BotFather(client, waiter)
        bf.cache = BotTokenCache("demo", cache_dir=tmp_path)
        assert bf.botname == "@FearClientdemo_bot"

        with pytest.raises(ValueError, match="valid bot token"):
            bf.parse_token(_ns(content="no token here"))

        # 1. Cache miss -> /start -> /token ("don't have any bots") -> create_bot -> second attempt succeeds
        valid_token = "99999:AAABBB_111222"
        waiter.send_message_wait.side_effect = [
            _ns(id=1, content="hi"),
            _ns(id=2, reply_markup=None, content="You don't have any bots yet."),
            _ns(id=3, content="Choose name"),
            _ns(id=4, content="Choose username"),
            _ns(id=5, content="Done!"),
            _ns(id=6, content="hi again"),
            _ns(id=7, reply_markup=object(), content="Pick a bot"),
            _ns(id=8, content=f"Here is your token:\n{valid_token}"),
        ]

        token, cached = await bf.get_token()
        assert token == valid_token
        assert cached is False
        client.start_bot.assert_awaited_once_with("@FearClientdemo_bot")
        client.delete_messages.assert_awaited()

        # 2. Cached fast-path returns immediately without messaging BotFather
        waiter.send_message_wait.reset_mock()
        token2, cached2 = await bf.get_token()
        assert token2 == valid_token
        assert cached2 is True
        waiter.send_message_wait.assert_not_awaited()

        # 3. "Invalid bot selected" branch triggers create_bot then succeeds
        bf.cache.clear()
        waiter.send_message_wait.side_effect = [
            _ns(id=11, content="hi"),
            _ns(id=12, reply_markup=object(), content="Pick a bot"),
            _ns(id=13, content="Invalid bot selected."),
            _ns(id=14, content="Choose name"),
            _ns(id=15, content="Choose username"),
            _ns(id=16, content="Done!"),
            _ns(id=17, content="hi2"),
            _ns(id=18, reply_markup=object(), content="Pick a bot"),
            _ns(id=19, content=f"Token:\n{valid_token}"),
        ]
        token3, cached3 = await bf.get_token()
        assert token3 == valid_token and cached3 is False

        # 4. Timeout waiting on BotFather raises TimeoutError
        bf.cache.clear()
        waiter.send_message_wait.side_effect = [None]
        with pytest.raises(TimeoutError, match="BotFather timed out"):
            await bf.get_token()
        assert BOTFATHER == "BotFather"
    finally:
        get_settings.cache_clear()


# -------------------- BotSetup --------------------


async def test_botsetup_runs_steps_and_handles_floodwait(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())

    user = _ns(
        is_connected=False,
        me=SimpleNamespace(username="owner", photo=SimpleNamespace(file_id="p1")),
        download_media=AsyncMock(return_value=io.BytesIO(b"img-bytes")),
    )
    bot = _ns(
        is_connected=True,
        me=SimpleNamespace(full_name="Old Name"),
        set_profile_photo=AsyncMock(),
        set_bot_name=AsyncMock(),
        get_bot_info_description=AsyncMock(return_value="old"),
        set_bot_info_description=AsyncMock(),
        get_bot_info_short_description=AsyncMock(return_value="old"),
        set_bot_info_short_description=AsyncMock(),
    )
    setup = BotSetup(user)
    await setup.setup(bot)  # Skips when user is disconnected
    bot.set_bot_name.assert_not_awaited()

    user.is_connected = True
    await setup.setup(bot)
    bot.set_profile_photo.assert_awaited_once()
    bot.set_bot_name.assert_awaited_once_with("FearClient (owner)")
    bot.set_bot_info_description.assert_awaited_once_with(BOT_DESCRIPTION)
    bot.set_bot_info_short_description.assert_awaited_once_with(BOT_DESCRIPTION)

    # _retry handles FloodWait ("2" -> 2s, None -> 1s) then exhausts on 3rd attempt
    op = AsyncMock(side_effect=[FloodWait(2), FloodWait(None), "ok"])
    assert await setup._retry(op, "test-op") == "ok"

    always_fw = AsyncMock(side_effect=FloodWait("bad"))
    with pytest.raises(FloodWait):
        await setup._retry(always_fw, "fail-op")


# -------------------- client settings, FearUser, FearBot, UserMethods --------------------


def test_client_settings_and_types_and_user_mixins(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get_settings.cache_clear()
    monkeypatch.setenv("API_ID", "11")
    monkeypatch.setenv("API_HASH", "h")
    monkeypatch.setenv("PASSWORD", "pw")
    monkeypatch.setenv("PHONE", "+1")
    monkeypatch.setenv("NAME", "t")
    monkeypatch.setenv("SESSIONS_DIR", str(tmp_path / "sessions"))
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))

    try:
        monkeypatch.setenv("PROXY_HOST", "localhost")
        s_default = get_client_settings("src/client/plugins/user")
        assert s_default["proxy"] is None
        assert s_default["plugins"] == {"root": "src/client/plugins/user"}

        get_settings.cache_clear()
        monkeypatch.setenv("PROXY_HOST", "127.0.0.1")
        monkeypatch.setenv("PROXY_PORT", "8080")
        monkeypatch.setenv("PROXY_TYPE", "socks5")
        s_socks = get_client_settings()
        assert s_socks["proxy"] is not None

        # Patch Client.__init__ / __aenter__ / __aexit__ to test FearUser & FearBot without SQLite
        def fake_client_init(self: Any, **kwargs: Any) -> None:
            self.name = kwargs.get("name", "u")
            self.is_connected = False

        monkeypatch.setattr(Client, "__init__", fake_client_init)
        monkeypatch.setattr(Client, "__aenter__", AsyncMock(return_value=None))
        monkeypatch.setattr(Client, "__aexit__", AsyncMock(return_value=None))

        fear = _ns()
        fu = FearUser(fear, name="acc")
        fb = FearBot(fear, owner_id=42, name="acc_bot")
        assert fu.fear is fear and fb.owner_id == 42
        assert fu.botname == "@FearClientacc_bot"
        assert fu.message_pool is fu.message_waiter.message_pool

        fu.message_waiter.send_videonote_wait = AsyncMock(return_value="vn")
        fu.message_waiter.send_voice_wait = AsyncMock(return_value="vo")
        fu.message_waiter.send_message_wait = AsyncMock(return_value="msg")
        fu.botfather.get_token = AsyncMock(return_value=("tok", True))
        setup_mock = AsyncMock()
        fu.bot_setup.setup = setup_mock

        async def exercise() -> None:
            assert await fu.send_videonote_wait(1, "v.mp4") == "vn"
            assert await fu.send_voice_wait(1, "a.ogg") == "vo"
            assert await fu.send_message_wait(1, "hi") == "msg"
            assert await fu.get_bot_token() == ("tok", True)
            fu.is_connected = True
            assert await fu.get_bot_token() == ("tok", True)
            await fu.setup_bot_settings(fb)
            setup_mock.assert_awaited_once_with(fb)

        asyncio.run(exercise())
    finally:
        get_settings.cache_clear()


# -------------------- platform_metrics & SystemMonitor linux paths --------------------


def test_platform_metrics_and_linux_monitor_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    meminfo = tmp_path / "meminfo"
    meminfo.write_text(
        "MemTotal:        1024 kB\nBadLineWithoutColon\nEmptyVal:\n",
        encoding="ascii",
    )
    parsed_mem = _read_meminfo(meminfo)
    assert parsed_mem["MemTotal"] == 1024 * 1024

    stat_file = tmp_path / "stat"
    stat_file.write_text("cpu  100 0 50 300 50 0 0 0\n", encoding="ascii")
    assert _read_cpu_times(stat_file) == (500, 350)
    assert _cpu_percent((100, 50), (100, 50)) is None
    assert _cpu_percent((100, 80), (200, 70)) is None

    # Mock Linux thermal sysfs + /proc files to test SystemMonitor linux branches
    monkeypatch.setattr(sys, "platform", "linux")
    fake_temp = tmp_path / "temp"
    fake_temp.write_text("45200\n", encoding="ascii")
    bad_temp = tmp_path / "bad_temp"
    bad_temp.write_text("not-int\n", encoding="ascii")

    orig_glob = Path.glob

    def fake_glob(self: Path, pattern: str) -> Any:
        if "thermal" in str(self):
            return [fake_temp, bad_temp]
        if "hwmon" in str(self):
            return []
        return orig_glob(self, pattern)

    monkeypatch.setattr(Path, "glob", fake_glob)
    assert _linux_temperature() == pytest.approx(45.2)

    proc_status = "VmRSS:     2048 kB\nThreads:   4\n"
    proc_uptime = "1234.5 99.0\n"
    orig_read_text = Path.read_text

    def fake_read_text(self: Path, *args: Any, **kwargs: Any) -> str:
        norm = str(self).replace("\\", "/")
        if norm == "/proc/meminfo":
            return "MemTotal: 4096 kB\nMemAvailable: 1024 kB\nSwapTotal: 512 kB\nSwapFree: 256 kB\n"
        if norm == "/proc/stat":
            return "cpu  10 0 10 80 0 0 0 0\n"
        if norm == "/proc/self/status":
            return proc_status
        if norm == "/proc/uptime":
            return proc_uptime
        return orig_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", fake_read_text)
    monkeypatch.setattr(
        "modules.system.monitoring.report.time.sleep",
        lambda _: None,
    )

    fake_client = _ns(
        started_at=0.0,
        loader=SimpleNamespace(
            modules=[],
            last_load_duration=0.1,
            last_load_error=None,
            last_load_at="now",
            module_load_durations={},
        ),
        module_manager=SimpleNamespace(
            installed=dict,
            storage=SimpleNamespace(modules_dir=tmp_path, dependencies_dir=tmp_path),
        ),
    )
    mon = SystemMonitor(fake_client)
    assert "45.2" in mon.render("cpu")
    assert "3.0 MiB / 4.0 MiB" in mon.render("memory")
    assert "Python threads: 4" in mon.render("process")
    assert mon._host_uptime() == pytest.approx(1234.5)

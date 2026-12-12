from __future__ import annotations

import asyncio
import json
import time

from fearModule import ClientType, Command, FearBot, Module
from pyrogram import Client
from pyrogram.handlers import MessageHandler, WidgetQueryHandler
from pyrogram.types import Message, WidgetQuery

from src.client.widgets import (
    owner_widget_filter,
    send_owner_widget,
    validate_widget_data,
)

_PANEL_HTML = """<!doctype html>
<html>
<head>
<meta charset="utf-8">
<style>
  body { margin:0; padding:12px; font-family:system-ui,sans-serif; color:#e6edf3; background:#0d1117; }
  .top { display:flex; justify-content:space-between; align-items:center; margin-bottom:10px; }
  .title { font-weight:700; font-size:15px; }
  .badge { font-size:11px; padding:2px 8px; border-radius:99px; background:#1f6feb33; color:#58a6ff; }
  .grid { display:grid; grid-template-columns:1fr 1fr; gap:8px; margin-bottom:10px; }
  .card { background:#161b22; border:1px solid #30363d; border-radius:8px; padding:8px; }
  .lbl { font-size:11px; color:#8b949e; }
  .val { font-size:15px; font-weight:600; margin-top:2px; }
  .mods { font-size:12px; color:#c9d1d9; background:#161b22; border:1px solid #30363d; border-radius:8px; padding:8px; margin-bottom:10px; white-space:pre-line; }
  .row { display:flex; gap:8px; }
  button { flex:1; border:0; border-radius:8px; padding:8px; font-size:12px; font-weight:600; cursor:pointer; background:#238636; color:#fff; }
  button.sec { background:#21262d; color:#c9d1d9; border:1px solid #30363d; }
</style>
</head>
<body>
  <div class="top"><span class="title">FearClient</span><span class="badge" id="up">...</span></div>
  <div class="grid">
    <div class="card"><div class="lbl">Загружено модулей</div><div class="val" id="loaded">0</div></div>
    <div class="card"><div class="lbl">FUR установлено</div><div class="val" id="fur">0</div></div>
  </div>
  <div class="mods" id="mods">Нажмите «Модули» для списка</div>
  <div class="row">
    <button onclick="act('refresh')">Обновить</button>
    <button class="sec" onclick="act('modules')">Модули</button>
  </div>
  <script>
    function apply(raw) {
      if (!raw) return;
      try {
        var s = JSON.parse(raw);
        if (s.uptime !== undefined) document.getElementById('up').textContent = s.uptime;
        if (s.loaded !== undefined) document.getElementById('loaded').textContent = s.loaded;
        if (s.fur !== undefined) document.getElementById('fur').textContent = s.fur;
        if (s.modules !== undefined) document.getElementById('mods').textContent = s.modules;
      } catch (e) {}
    }
    async function act(cmd) {
      if (typeof TelegramWidget === 'undefined') return;
      var res = await TelegramWidget.request(cmd);
      if (res) apply(res);
    }
    if (typeof TelegramWidget !== 'undefined') apply(TelegramWidget.chatData);
  </script>
</body>
</html>"""


def _format_uptime(started_at: float | None) -> str:
    if not isinstance(started_at, (int, float)):
        return "N/A"
    seconds = max(0, int(time.monotonic() - started_at))
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    return f"{hours}h {minutes}m {secs}s" if hours else f"{minutes}m {secs}s"


def _build_state_payload(
    bot: FearBot,
    installed: dict[str, str],
    *,
    include_modules: bool = False,
) -> str:
    modules = bot.fear.loader.modules
    data: dict[str, str | int] = {
        "uptime": _format_uptime(getattr(bot.fear, "started_at", None)),
        "loaded": len(modules),
        "fur": len(installed),
    }
    if include_modules:
        names = [f"• {m.name} ({m.version})" for m in modules]
        data["modules"] = "\\n".join(names)[:400] if names else "Нет модулей"
    return validate_widget_data(json.dumps(data, ensure_ascii=False)) or "{}"


async def widget_handler(client: Client, message: Message) -> None:
    bot = Module.castBot(client)
    installed = await asyncio.to_thread(bot.fear.module_manager.installed)
    payload = _build_state_payload(bot, installed)
    await send_owner_widget(
        bot,
        _PANEL_HTML,
        chat_data=payload,
        allow_queries=True,
        height=240,
    )


async def widget_query_handler(client: Client, query: WidgetQuery) -> None:
    bot = Module.castBot(client)
    action = (
        query.data.decode("utf-8", errors="ignore")
        if isinstance(query.data, bytes)
        else str(query.data)
    )
    installed = await asyncio.to_thread(bot.fear.module_manager.installed)
    payload = _build_state_payload(
        bot,
        installed,
        include_modules=(action == "modules"),
    )

    await bot.answer_widget_query(query.id, payload)
    if query.chat is not None and query.message_id is not None:
        await bot.edit_message_widget_data(
            chat_id=query.chat.id,
            message_id=query.message_id,
            chat_data=payload,
        )


bot_command = Command(
    "widget",
    "/",
    "Open interactive HTML status widget in bot DM (Currently not working)",
    ClientType.BOT,
)
bot_command.add_handler(
    MessageHandler(widget_handler, bot_command.filter & owner_widget_filter())
)
bot_command.add_handler(WidgetQueryHandler(widget_query_handler, owner_widget_filter()))

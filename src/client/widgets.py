from __future__ import annotations

import zlib

from fearModule.types import FearBot
from pyrogram import filters
from pyrogram.filters import Filter
from pyrogram.types import Message

WIDGET_MAX_RAW_BYTES = 32_768
WIDGET_MAX_COMPRESSED_BYTES = 4_096
WIDGET_MAX_DATA_BYTES = 1_024


def validate_widget_html(html: str) -> bytes:
    """Validate Telegram HTML widget source against Bot API 10.4 / Layer 234 limits."""
    if not html:
        raise ValueError("Widget HTML cannot be empty.")

    if "\x00" in html:
        raise ValueError("Widget HTML cannot contain NUL characters.")

    raw = html.encode("utf-8")
    if len(raw) > WIDGET_MAX_RAW_BYTES:
        raise ValueError(
            f"Widget HTML exceeds {WIDGET_MAX_RAW_BYTES} bytes ({len(raw)} bytes)."
        )

    compressed = zlib.compress(raw, level=9)
    if len(compressed) > WIDGET_MAX_COMPRESSED_BYTES:
        raise ValueError(
            f"Compressed widget HTML exceeds {WIDGET_MAX_COMPRESSED_BYTES} bytes "
            f"({len(compressed)} bytes)."
        )

    return raw


def validate_widget_data(data: str | None) -> str | None:
    """Validate public_data / chat_data payload size (0..1024 UTF-8 bytes)."""
    if data is None:
        return None

    encoded = data.encode("utf-8")
    if len(encoded) > WIDGET_MAX_DATA_BYTES:
        raise ValueError(
            f"Widget data exceeds {WIDGET_MAX_DATA_BYTES} bytes ({len(encoded)} bytes)."
        )

    return data


def owner_widget_filter() -> Filter:
    """Match WidgetQuery / Message updates sent by FearBot's owner."""
    return filters.create(
        lambda _, client, update: (
            getattr(update, "from_user", None) is not None
            and update.from_user.id == getattr(client, "owner_id", None)
        )
    )


async def send_owner_widget(
    bot: FearBot,
    html: str,
    *,
    chat_data: str | None = None,
    public_data: str | None = None,
    caption: str = "",
    allow_queries: bool = True,
    width: int | None = None,
    height: int | None = None,
) -> Message | None:
    """Validate and send an HTML widget to FearBot's owner private chat."""
    if not bot.owner_id:
        raise ValueError("FearBot owner_id is not configured.")

    validate_widget_html(html)
    validate_widget_data(chat_data)
    validate_widget_data(public_data)

    return await bot.send_widget(
        bot.owner_id,
        html=html,
        width=width,
        height=height,
        public_data=public_data,
        chat_data=chat_data,
        caption=caption,
        allow_queries=allow_queries,
    )

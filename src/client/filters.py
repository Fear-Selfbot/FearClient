from __future__ import annotations

from pyrogram import filters
from pyrogram.filters import Filter


def owner_only_filter() -> Filter:
    """Match updates sent by the companion FearBot's owner_id."""
    return filters.create(
        lambda _, client, update: (
            getattr(update, "from_user", None) is not None
            and update.from_user.id == getattr(client, "owner_id", None)
        )
    )

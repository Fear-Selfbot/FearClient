from fearModule import respond as sdk_respond
from fearModule import safe_edit
from pyrogram.types import Message


async def respond(
    message: Message,
    text: str,
    *,
    is_bot: bool,
    status_message: Message | None = None,
) -> Message | None:
    """Edit one status message or create one bot-authored reply."""
    if status_message is not None:
        await safe_edit(status_message, text)
        return status_message
    return await sdk_respond(message, text, is_self=not is_bot)

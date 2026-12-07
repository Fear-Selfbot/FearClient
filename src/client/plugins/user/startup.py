import logging

from pyrogram.enums import ParseMode

from ...types import FearUser

log = logging.getLogger(__name__)


@FearUser.on_start()
async def on_start(client: FearUser):

    if client.fear.startup:
        return

    if not client.fear.restart_message:
        log.info("FearUser started!")
        await client.send_message(
            "me",
            f"**FearUser** started! Loaded **{len(client.fear.loader.modules)}** modules.",
            parse_mode=ParseMode.MARKDOWN,
        )
    else:
        log.info("FearUser reloaded!")

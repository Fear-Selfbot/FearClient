import logging

from ...types import FearBot

log = logging.getLogger(__name__)


@FearBot.on_start()
async def on_start(client: FearBot):
    if client.fear.startup:
        return

    log.info("FearUser started!")

    if client.owner_id:
        await client.send_message(client.owner_id, "FearBot started!")

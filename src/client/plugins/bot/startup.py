import logging

from ...types import FearBot

log = logging.getLogger(__name__)


@FearBot.on_start()
async def on_start(client: FearBot):
    if client.fear.startup:
        return

    if client.owner_id:
        if not client.fear.restart_message:
            log.info("FearBot started!")
            await client.send_message(client.owner_id, "FearBot started!")
        else:
            log.info("FearBot reloaded!")
            await client.send_message(client.owner_id, "FearBot reloaded!")

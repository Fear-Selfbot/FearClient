import logging

from ...types import FearUser

log = logging.getLogger(__name__)


@FearUser.on_start()
async def on_start(client: FearUser):

    if client.fear.startup:
        return

    log.info("FearUser started!")

    if not client.fear.restart_message:
        await client.send_message("me", "FearUser started!")

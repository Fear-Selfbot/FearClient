import asyncio
import logging

from kurigram_utils import install_event_loop

from config import config

# Install custom asyncio event loop
install_event_loop()


from src.client.client import FearClient

log = logging.getLogger(__name__)


async def main():
    log.info("Preparing Fear clients")
    client = FearClient(
        name=config.NAME,
        api_id=config.API_ID,
        api_hash=config.API_HASH,
        phone=config.PHONE,
        password=config.PASSWORD,
    )

    await client.start()


if __name__ == "__main__":
    logging.basicConfig(
        level=getattr(logging, config.LOG_LEVEL),
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # Remove pyrogram INFO & DEBUG logging
    logging.getLogger("pyrogram").setLevel(logging.WARNING)

    loop = asyncio.new_event_loop()
    loop.run_until_complete(main())

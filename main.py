import asyncio
import logging
import signal

from kurigram_utils import install_event_loop

from config import config

# Install custom asyncio event loop
install_event_loop()


from src.client.client import FearClient

log = logging.getLogger(__name__)


async def main() -> None:
    log.info("Preparing Fear clients")
    client = FearClient(
        name=config.NAME,
        api_id=config.API_ID,
        api_hash=config.API_HASH,
        phone=config.PHONE,
    )

    loop = asyncio.get_running_loop()
    shutdown_tasks: set[asyncio.Task[None]] = set()
    shutdown_started = False

    async def shutdown() -> None:
        nonlocal shutdown_started
        if shutdown_started:
            return
        shutdown_started = True
        log.info("Stopping Telegram clients during shutdown")
        try:
            await client.loader.unload_all_async(client)
        except Exception:
            log.exception("Failed to unload modules during shutdown")
        telegram_clients = (
            getattr(client, "_user", None),
            getattr(client, "_bot", None),
        )
        stop_results = await asyncio.gather(
            *(
                telegram_client.stop(block=True, clear_handlers=True)
                for telegram_client in telegram_clients
                if telegram_client is not None and telegram_client.is_connected
            ),
            return_exceptions=True,
        )
        for result in stop_results:
            if isinstance(result, Exception):
                log.error(
                    "Failed to stop a Telegram client during shutdown",
                    exc_info=(type(result), result, result.__traceback__),
                )

    def schedule_shutdown() -> None:
        task = asyncio.create_task(shutdown())
        shutdown_tasks.add(task)
        task.add_done_callback(shutdown_tasks.discard)

    for shutdown_signal in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(shutdown_signal, schedule_shutdown)
        except NotImplementedError, RuntimeError:
            log.warning("Signal handler for %s is unavailable", shutdown_signal)

    try:
        await client.start()
    except asyncio.CancelledError, KeyboardInterrupt:
        pass
    finally:
        await shutdown()
        if shutdown_tasks:
            await asyncio.gather(*tuple(shutdown_tasks), return_exceptions=True)


if __name__ == "__main__":
    logging.basicConfig(
        level=getattr(logging, config.LOG_LEVEL),
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # Remove pyrogram INFO & DEBUG logging
    logging.getLogger("pyrogram").setLevel(logging.WARNING)

    loop = asyncio.new_event_loop()
    try:
        loop.run_until_complete(main())
    except KeyboardInterrupt:
        pass
    finally:
        loop.run_until_complete(loop.shutdown_asyncgens())
        loop.close()

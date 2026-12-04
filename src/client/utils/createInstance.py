import logging
from typing import TYPE_CHECKING

from ..types import FearBot, FearUser
from .settings import get_settings

if TYPE_CHECKING:
    from ..client import FearClient

log = logging.getLogger(__name__)


def create_user(client: FearClient) -> FearUser:
    log.info("Creating User Client")
    return FearUser(
        client=client,
        name=client.name,
        api_id=client.api_id,
        api_hash=client.api_hash,
        phone_number=client.phone,
        **get_settings("src/client/plugins/user"),
    )


def create_bot(client: FearClient) -> FearBot:
    log.info("Creating Bot Client")
    return FearBot(
        client=client,
        owner_id=client._user.me.id if client._user.me else 0,
        bot_token=client.bot_token,
        name=f"{client.name}_bot",
        api_id=client.api_id,
        api_hash=client.api_hash,
        phone_number=client.phone,
        **get_settings("src/client/plugins/bot"),
    )

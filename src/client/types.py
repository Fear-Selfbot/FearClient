from typing import TYPE_CHECKING

from pyrogram import Client

from .mixins.user import UserMethods

if TYPE_CHECKING:
    from .client import FearClient


class FearUser(UserMethods):
    """Self user instance for Fear Client"""

    def __init__(self, client: FearClient, **kwargs):
        self.fear = client
        super().__init__(**kwargs)


class FearBot(Client):
    """Bot instance for Fear Client"""

    def __init__(self, client: FearClient, owner_id: int, **kwargs):
        self.fear = client
        self.owner_id = owner_id
        super().__init__(**kwargs)

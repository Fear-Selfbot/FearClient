from typing import TYPE_CHECKING

from fearModule.types import FearBot as FearBotInterface
from fearModule.types import FearUser as FearUserInterface

from .mixins.user import UserMethods

if TYPE_CHECKING:
    from .client import FearClient


class FearUser(UserMethods, FearUserInterface):
    """Self user instance for Fear Client"""

    def __init__(self, client: FearClient, **kwargs):
        self.fear = client
        super().__init__(**kwargs)


class FearBot(FearBotInterface):
    """Bot instance for Fear Client"""

    def __init__(self, client: FearClient, owner_id: int, **kwargs):
        self.fear = client
        self.owner_id = owner_id
        super().__init__(**kwargs)

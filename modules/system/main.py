from fearModule.client import FearClient
from fearModule.module import Module

from .handlers import fur, help, reload


class System(Module):
    name: str = "System"
    version: str = "1.0.0"
    author: str = "Keva1z"

    def __init__(self, client: FearClient) -> None:
        super().__init__(client)

    def on_load(self) -> None:
        help.user = self.client._user
        fur.list.user = self.client._user
        self.add_commands(
            [
                help.command,
                help.botCommand(),
                reload.command,
                fur.list.command(),
                *fur.commands,
                *fur.bot_commands,
            ]
        )

    def on_unload(self) -> None:
        pass

from fearModule.client import FearClient
from fearModule.module import Module

from .handlers import fur, help, monitoring, reload
from .monitoring import SystemMonitor


class System(Module):
    name: str = "System"
    version: str = "1.0.0"
    author: str = "Keva1z"

    def __init__(self, client: FearClient) -> None:
        super().__init__(client)

    def on_load(self) -> None:
        self.client.system_monitor = SystemMonitor(self.client)
        help.user = self.client._user
        fur.list.user = self.client._user

        helpBot = help.botCommand()
        furList = fur.list.command()

        self.add_commands(
            [
                help.command,
                helpBot,
                reload.command,
                monitoring.command,
                furList,
                *fur.commands,
                *fur.bot_commands,
            ]
        )

    def on_unload(self) -> None:
        self.client.system_monitor = None

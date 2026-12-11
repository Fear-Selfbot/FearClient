from fearModule.client import FearClient
from fearModule.module import Module

from .handlers import fur, help, monitoring, reload, widget
from .monitoring import SystemMonitor


class System(Module):
    name: str = "System"
    version: str = "1.0.0"
    author: str = "Keva1z"

    def __init__(self, client: FearClient) -> None:
        super().__init__(client)

    def on_load(self) -> None:
        monitoring.set_monitor(SystemMonitor(self.client))

        helpBot = help.botCommand()
        furList = fur.list.command()

        self.add_commands(
            [
                help.command,
                helpBot,
                reload.command,
                monitoring.command,
                widget.bot_command,
                furList,
                *fur.commands,
                *fur.bot_commands,
            ]
        )

    def on_unload(self) -> None:
        monitoring.set_monitor(None)

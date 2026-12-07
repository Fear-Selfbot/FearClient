from fearModule.client import FearClient
from fearModule.module import Module

from .handlers import test, test_business, test_wait


class Test(Module):
    name: str = "Test"
    version: str = "1.0.0"
    author: str = "Keva1z"

    def __init__(self, client: FearClient) -> None:
        super().__init__(client)

    def on_load(self) -> None:
        self.add_commands([test.command, test_business.command, test_wait.command])

    def on_unload(self) -> None:
        pass

from fearModule.client import FearClient
from fearModule.module import Module


class System(Module):
    name: str = "System"
    version: str = "1.0.0"
    author: str = "Keva1z"

    def __init__(self, client: FearClient) -> None:
        super().__init__(client)

    

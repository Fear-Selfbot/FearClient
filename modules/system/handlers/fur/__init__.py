from . import install, list, remove, update

__all__ = ["list"]
commands = [install.command, update.command, remove.command]

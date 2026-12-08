from . import install, list, remove, update

__all__ = ["list"]

commands = [
    install.command,
    update.command,
    remove.command,
]

bot_commands = [
    list.bot_command,
    install.bot_command,
    update.bot_command,
    remove.bot_command,
]

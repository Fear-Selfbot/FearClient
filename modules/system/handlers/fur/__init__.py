from . import install, install_url, list, remove, update, upload

__all__ = ["list"]

commands = [
    install.command,
    install_url.command,
    upload.command,
    update.command,
    remove.command,
]

bot_commands = [
    list.bot_command,
    install.bot_command,
    update.bot_command,
    remove.bot_command,
]

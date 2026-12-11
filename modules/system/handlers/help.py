from fearModule.command import Command
from fearModule.module import Module
from fearModule.types import ClientType
from pyrogram import Client, filters
from pyrogram.handlers import MessageHandler
from pyrogram.types import Message


def _owner_filter():
    return filters.create(
        lambda _, client, update: (
            update.from_user is not None
            and update.from_user.id == getattr(client, "owner_id", None)
        )
    )


async def help_handler(client: Client, message: Message) -> None:
    client = Module.castUser(client)

    is_secretary = (
        message.chat is not None
        and message.chat.type is not None
        and message.chat.type.name == "PRIVATE"
        and message.from_user is not None
        and message.from_user.id != message.chat.id
    )

    sections: list[str] = []

    for module in client.fear.loader.modules:
        commands = [module.get_commands(ClientType.USER)]

        if is_secretary:
            secretary_commands = module.get_commands(ClientType.SECRETARY)
            secretary_commands = secretary_commands.replace(f"{module.header}\n", "", 1)
            commands.append(secretary_commands)

        section = "\n".join(filter(None, commands))

        if section:
            sections.append(section)

    await message.edit("\n\n".join(sections) or "Команды отсутствуют.")


async def help_handler_bot(client: Client, message: Message) -> None:
    client = Module.castBot(client)

    sections = [
        commands
        for module in client.fear.loader.modules
        if (commands := module.get_commands(ClientType.BOT))
    ]

    await message.answer("\n\n".join(sections) or "Команды отсутствуют.")


def botCommand() -> Command:
    _botCommand = Command("help", "/", "Returns all commands", ClientType.BOT)
    _botHandler = MessageHandler(
        help_handler_bot,
        _botCommand.filter & _owner_filter(),
    )
    _botCommand.add_handler(_botHandler)
    return _botCommand


command = Command("help", ".", "Returns all commands", ClientType.USER)
handler = MessageHandler(help_handler, command.filter & filters.me)

command.add_handler(handler)

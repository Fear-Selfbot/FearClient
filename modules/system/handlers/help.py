from fearModule import Command, Module
from fearModule.types import ClientType
from pyrogram import Client
from pyrogram.types import Message

from .responses import respond

command = Command.user("help", "Returns all commands")
bot_command = Command.bot("help", "Returns all commands")


@command.on_message(me_only=True)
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


@bot_command.on_message(owner_only=True)
async def help_handler_bot(client: Client, message: Message) -> None:
    client = Module.castBot(client)

    sections = [
        commands
        for module in client.fear.loader.modules
        if (commands := module.get_commands(ClientType.BOT))
    ]

    await respond(
        message,
        "\n\n".join(sections) or "Команды отсутствуют.",
        is_bot=True,
    )

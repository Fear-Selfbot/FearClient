from pyrogram.enums import ClientPlatform

from config import config


def get_settings(plugins_path: str | None = None):
    plugins = {"root": plugins_path} if plugins_path else None
    proxy = None
    if config.proxy.HOST != "localhost":
        proxy = (
            config.proxy.SOCKS5 if config.proxy.TYPE == "socks5" else config.proxy.HTTP
        )
    return {
        "plugins": plugins,
        "proxy": proxy,
        "client_platform": ClientPlatform.DESKTOP,
        "device_model": "Windows Desktop",
        "system_version": "Windows 11 x64",
        "app_version": "7.5.1 x64",
        "lang_pack": "tdesktop",
        "lang_code": "ru",
        "workdir": str(config.SESSIONS_DIR),
    }

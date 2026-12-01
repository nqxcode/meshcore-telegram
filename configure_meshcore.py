import argparse
import asyncio
import hashlib
import os
import time

from meshcore import EventType, MeshCore


def channel_secret(name):
    value = os.getenv("MESHCORE_CHANNEL_KEY")
    if value is None:
        if name.startswith("#"):
            return hashlib.sha256(name.encode()).digest()[:16]
        raise ValueError("Для приватного канала задайте MESHCORE_CHANNEL_KEY")

    if name.startswith("#"):
        raise ValueError("Имя приватного канала должно быть без #")

    if len(value) != 32 or any(char not in "0123456789abcdefABCDEF" for char in value):
        raise ValueError("MESHCORE_CHANNEL_KEY должен содержать 32 шестнадцатеричных символа")

    return bytes.fromhex(value)


async def validate_channel(commands, channel, name, expected_secret):
    result = await commands.get_channel(channel)
    if result is None or result.type != EventType.CHANNEL_INFO or result.payload.get("channel_name") != name:
        raise RuntimeError("На устройстве не настроен канал Telegram-моста")

    secret = result.payload.get("channel_secret")
    if isinstance(secret, str):
        secret = bytes.fromhex(secret)
    if secret != expected_secret:
        raise RuntimeError("Ключ канала MeshCore не совпадает с настройками моста")


async def main(channel_only=False):
    channel = int(os.getenv("MESHCORE_CHANNEL", "1"))
    name = os.getenv("MESHCORE_CHANNEL_NAME", "#tulameshbridge")
    if not 1 <= channel <= 255 or not 1 <= len(name.encode()) <= 31 or "\x00" in name:
        raise ValueError("Неверный индекс или имя канала MeshCore")
    secret = channel_secret(name)

    radio = await MeshCore.create_serial(os.getenv("MESH_PORT", "/dev/ttyACM0"), default_timeout=10)
    if not radio or not radio.self_info:
        raise RuntimeError("MeshCore не отвечает по USB")

    try:
        if channel_only:
            result = await radio.commands.set_channel(channel, name, secret)
            if result is None or result.type != EventType.OK:
                raise RuntimeError("Не удалось записать канал MeshCore")

            await validate_channel(radio.commands, channel, name, secret)
            print("Канал записан и проверен на устройстве", flush=True)
            return

        commands = [
            ("radio", lambda: radio.commands.set_radio(868.731, 62.5, 8, 7)),
            ("name", lambda: radio.commands.set_name("TulaMeshBridge")),
            ("channel", lambda: radio.commands.set_channel(channel, name, secret)),
            ("path hash", lambda: radio.commands.set_path_hash_mode(1)),
            ("time", lambda: radio.commands.set_time(int(time.time()))),
        ]
        for label, command in commands:
            result = await command()
            if result is None or result.type != EventType.OK:
                raise RuntimeError(f"Не удалось настроить {label}: {result}")

            print(label, "OK", flush=True)

        await radio.commands.reboot()
    finally:
        await radio.disconnect()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--channel-only", action="store_true", help="Записать и проверить только канал моста")
    asyncio.run(main(channel_only=parser.parse_args().channel_only))

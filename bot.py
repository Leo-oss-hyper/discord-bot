import os
import asyncio
import logging
from datetime import datetime

import discord
from discord.ext import commands, tasks
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(level=logging.INFO, format="[%(asctime)s] %(levelname)s %(message)s")
log = logging.getLogger("afk-bot")


def require_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


TOKEN = require_env("DISCORD_TOKEN")
GUILD_ID = int(require_env("GUILD_ID"))
VOICE_CHANNEL_ID = int(require_env("VOICE_CHANNEL_ID"))
PREFIX = os.environ.get("PREFIX", "!")
RENDER_PING_URL = os.environ.get("RENDER_PING_URL")
PING_INTERVAL_MINUTES = float(os.environ.get("PING_INTERVAL_MINUTES", "5"))
RECONNECT_DELAY_SECONDS = int(os.environ.get("RECONNECT_DELAY_SECONDS", "5"))
MAX_RECONNECT_ATTEMPTS = int(os.environ.get("MAX_RECONNECT_ATTEMPTS", "10"))

intents = discord.Intents.default()
intents.guilds = True
intents.voice_states = True
intents.message_content = True  # required for prefix commands

bot = commands.Bot(command_prefix=PREFIX, intents=intents)

reconnect_attempts = 0
manual_disconnect = False


async def join_voice_channel(channel_id: int | None = None) -> discord.VoiceClient:
    global reconnect_attempts, manual_disconnect

    target_channel_id = channel_id or VOICE_CHANNEL_ID
    guild = bot.get_guild(GUILD_ID)
    if guild is None:
        raise RuntimeError(f"Bot is not in guild {GUILD_ID}, or guild not cached yet")

    channel = guild.get_channel(target_channel_id)
    if channel is None or not isinstance(channel, (discord.VoiceChannel, discord.StageChannel)):
        raise RuntimeError(f"Channel {target_channel_id} is not a valid voice channel")

    existing = guild.voice_client
    if existing is not None and existing.is_connected():
        if existing.channel.id != channel.id:
            await existing.move_to(channel)
        manual_disconnect = False
        reconnect_attempts = 0
        log.info(f"Moved to voice channel {channel.name} ({channel.id})")
        return existing

    voice_client = await channel.connect(reconnect=True, self_deaf=True)
    manual_disconnect = False
    reconnect_attempts = 0
    log.info(f"Joined voice channel {channel.name} ({channel.id})")
    return voice_client


async def leave_voice_channel():
    global manual_disconnect
    manual_disconnect = True
    guild = bot.get_guild(GUILD_ID)
    if guild is not None and guild.voice_client is not None:
        await guild.voice_client.disconnect(force=True)
        log.info("Left voice channel (manual disconnect)")


async def ensure_connected_loop():
    """Background watchdog: if the bot falls out of voice unexpectedly, rejoin."""
    global reconnect_attempts

    while True:
        await asyncio.sleep(10)
        if manual_disconnect:
            continue

        guild = bot.get_guild(GUILD_ID)
        if guild is None:
            continue

        vc = guild.voice_client
        if vc is not None and vc.is_connected():
            reconnect_attempts = 0
            continue

        if reconnect_attempts >= MAX_RECONNECT_ATTEMPTS:
            log.error(f"Giving up after {reconnect_attempts} reconnect attempts")
            continue

        reconnect_attempts += 1
        log.warning(
            f"Voice not connected, reconnect attempt {reconnect_attempts}/{MAX_RECONNECT_ATTEMPTS}"
        )
        try:
            await asyncio.sleep(RECONNECT_DELAY_SECONDS)
            await join_voice_channel()
        except Exception as exc:
            log.error(f"Reconnect attempt failed: {exc}")


@tasks.loop(minutes=PING_INTERVAL_MINUTES)
async def render_ping_task():
    if not RENDER_PING_URL:
        return
    try:
        import aiohttp

        async with aiohttp.ClientSession() as session:
            async with session.get(RENDER_PING_URL, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                log.info(f"Render ping {resp.status} at {datetime.utcnow().isoformat()}")
    except Exception as exc:
        log.error(f"Render ping failed: {exc}")


@bot.event
async def on_ready():
    log.info(f"Logged in as {bot.user} ({bot.user.id})")

    if RENDER_PING_URL and not render_ping_task.is_running():
        render_ping_task.start()

    if not ensure_connected_loop_task.done():
        pass  # started below, guard against double-start on reconnects

    try:
        await join_voice_channel()
    except Exception as exc:
        log.error(f"Initial voice join failed: {exc}")


@bot.command(name="afk")
async def afk_cmd(ctx: commands.Context, sub: str = None):
    if sub != "voice":
        await ctx.reply(f"Dùng: `{PREFIX}afk voice`")
        return
    try:
        await join_voice_channel()
        await ctx.reply("Đã vào voice.")
    except Exception as exc:
        log.error(f"Join via command failed: {exc}")
        await ctx.reply(f"Lỗi khi vào voice: {exc}")


@bot.command(name="leave")
async def leave_cmd(ctx: commands.Context, sub: str = None):
    if sub != "voice":
        await ctx.reply(f"Dùng: `{PREFIX}leave voice`")
        return
    await leave_voice_channel()
    await ctx.reply("Đã rời voice.")


ensure_connected_loop_task: asyncio.Task | None = None


@bot.event
async def setup_hook():
    global ensure_connected_loop_task
    ensure_connected_loop_task = bot.loop.create_task(ensure_connected_loop())


bot.run(TOKEN)

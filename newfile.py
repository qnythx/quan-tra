import asyncio
import discord
from discord.ext import commands, tasks

# ---------------- CONFIG ----------------

USER_TOKEN = "[REDACTED_DISCORD_TOKEN]"

VOICE_CHANNEL_ID = 1574480035988115639
QUEST_INTERVAL = 300

AUTO_RESPONSES = {
    "hello": "chào bạn 👋",
    "ping": "pong 🏓",
}

# ---------------- BOT ----------------

intents = discord.Intents.default()
intents.message_content = True
intents.guilds = True
intents.voice_states = True

bot = commands.Bot(
    command_prefix="*",
    intents=intents,
    help_command=None,
    self_bot=True,
)

# ---------------- STATE ----------------

voice_client: discord.VoiceClient | None = None
target_voice_channel_id: int | None = None
wanted_voice = False
quest_task: asyncio.Task | None = None
_voice_lock = asyncio.Lock()


# ---------------- HELPERS ----------------

async def get_channel(channel_id: int):
    ch = bot.get_channel(channel_id)
    if ch is None:
        try:
            ch = await bot.fetch_channel(channel_id)
        except Exception as e:
            print(f"[Voice] Không lấy được channel {channel_id}: {e}")
    return ch


async def connect_voice(channel: discord.VoiceChannel):
    global voice_client
    async with _voice_lock:
        try:
            if voice_client and voice_client.is_connected():
                if voice_client.channel.id == channel.id:
                    return
                await voice_client.move_to(channel)
            else:
                voice_client = await channel.connect(
                    self_mute=False,
                    self_deaf=False,
                    reconnect=True,
                )
            print(f"[Voice] Đã treo tại {channel.name} ({channel.id})")
        except Exception as e:
            print(f"[Voice] Lỗi kết nối: {e}")


async def disconnect_voice():
    global voice_client
    async with _voice_lock:
        if voice_client and voice_client.is_connected():
            try:
                await voice_client.disconnect(force=True)
            except Exception:
                pass
        voice_client = None


# ---------------- VOICE KEEP-ALIVE ----------------

@tasks.loop(seconds=15)
async def voice_keep_alive():
    if not wanted_voice or not target_voice_channel_id:
        return

    if voice_client and voice_client.is_connected():
        if voice_client.channel.id == target_voice_channel_id:
            return
        ch = await get_channel(target_voice_channel_id)
        if isinstance(ch, discord.VoiceChannel):
            await connect_voice(ch)
        return

    ch = await get_channel(target_voice_channel_id)
    if isinstance(ch, discord.VoiceChannel):
        await connect_voice(ch)


@bot.event
async def on_voice_state_update(member, before, after):
    if member.id != bot.user.id:
        return
    if not wanted_voice or not target_voice_channel_id:
        return

    if before.channel is not None and after.channel is None:
        print("[Voice] Bị ngắt khỏi voice, thử vào lại...")
        await asyncio.sleep(3)
        ch = await get_channel(target_voice_channel_id)
        if isinstance(ch, discord.VoiceChannel):
            await connect_voice(ch)

    elif after.channel and after.channel.id != target_voice_channel_id:
        print(f"[Voice] Bị chuyển sang {after.channel.name}, kéo về...")
        ch = await get_channel(target_voice_channel_id)
        if isinstance(ch, discord.VoiceChannel):
            await connect_voice(ch)


# ---------------- AUTO QUEST ----------------

async def accept_quests():
    try:
        status, data = await bot.http.request(
            discord.http.Route("GET", "/quests/@me", with_application=True)
        )
    except Exception as e:
        print(f"[Quest] Lỗi lấy danh sách: {e}")
        return

    if status not in (200, 204):
        print(f"[Quest] GET /quests/@me trả {status}: {data}")
        return

    quests = data.get("quests", []) if isinstance(data, dict) else []
    for q in quests:
        qid = q.get("id")
        if not qid:
            continue
        us = q.get("user_status") or {}
        if us.get("claimed_at") or us.get("accepted_at"):
            continue
        try:
            st, _ = await bot.http.request(
                discord.http.Route("POST", "/quests/{qid}/accept", qid=qid)
            )
            if st in (200, 204):
                name = q.get("config", {}).get("application", {}).get("name", qid)
                print(f"[Quest] Đã nhận: {name}")
            else:
                print(f"[Quest] Accept {qid} trả {st}")
        except Exception as e:
            print(f"[Quest] Lỗi nhận {qid}: {e}")
        await asyncio.sleep(1)


async def quest_loop():
    while True:
        try:
            await accept_quests()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[Quest] Lỗi vòng lặp: {e}")
        await asyncio.sleep(QUEST_INTERVAL)


# ---------------- AUTO RESPONSE ----------------

@bot.event
async def on_message(message: discord.Message):
    if message.author.id == bot.user.id:
        return

    content = (message.content or "").lower()
    for keyword, reply in AUTO_RESPONSES.items():
        if keyword in content:
            try:
                await message.channel.send(reply)
                print(f"[AutoReply] {keyword} -> {reply}")
            except Exception as e:
                print(f"[AutoReply] Lỗi: {e}")
            break

    await bot.process_commands(message)


# ---------------- COMMANDS ----------------

@bot.command(name="vao")
async def vao(ctx, channel_id: int = None):
    global target_voice_channel_id, wanted_voice
    cid = channel_id or VOICE_CHANNEL_ID
    ch = await get_channel(cid)
    if not isinstance(ch, discord.VoiceChannel):
        await ctx.send(f"❌ Không tìm thấy voice channel `{cid}`.")
        return
    target_voice_channel_id = cid
    wanted_voice = True
    await connect_voice(ch)
    await ctx.send(f"🔊 Đang treo voice tại **{ch.name}**.")


@bot.command(name="roi")
async def roi(ctx):
    global wanted_voice
    wanted_voice = False
    await disconnect_voice()
    await ctx.send("👋 Đã rời voice và ngừng treo.")


@bot.command(name="questauto")
async def quest_auto(ctx):
    global quest_task
    if quest_task and not quest_task.done():
        await ctx.send("Auto quest đang chạy rồi.")
        return
    quest_task = bot.loop.create_task(quest_loop())
    await ctx.send("✅ Bật auto quest.")


@bot.command(name="queststop")
async def quest_stop(ctx):
    global quest_task
    if not quest_task or quest_task.done():
        await ctx.send("Auto quest không chạy.")
        return
    quest_task.cancel()
    try:
        await quest_task
    except asyncio.CancelledError:
        pass
    quest_task = None
    await ctx.send("⛔ Đã tắt auto quest.")


# ---------------- LIFECYCLE ----------------

@bot.event
async def on_ready():
    global target_voice_channel_id, wanted_voice
    print(f"Self-bot đăng nhập: {bot.user} ({bot.user.id})")
    if VOICE_CHANNEL_ID:
        target_voice_channel_id = VOICE_CHANNEL_ID
        wanted_voice = True
    voice_keep_alive.start()


if __name__ == "__main__":
    try:
        bot.run(USER_TOKEN)
    except KeyboardInterrupt:
        print("Đã dừng.")
import asyncio
import time

import aiohttp
import discord
from discord.ext import commands

USER_TOKEN = "[REDACTED_DISCORD_TOKEN]"

AUTO_RESPONSES = {
    "hello": "chào bạn 👋",
    "ping": "pong 🏓",
}

QUEST_INTERVAL = 300

API = "https://discord.com/api/v10"
HEADERS = {
    "Authorization": USER_TOKEN,
    "Content-Type": "application/json",
    "User-Agent": "Mozilla/5.0",
}


class SelfBot(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.quest_task: asyncio.Task | None = None
        self.voice_client: discord.VoiceClient | None = None
        self._session: aiohttp.ClientSession | None = None
        self._ready = False

    async def cog_load(self):
        self._session = aiohttp.ClientSession()

    async def cog_unload(self):
        if self.quest_task:
            self.quest_task.cancel()
        if self.voice_client and self.voice_client.is_connected():
            await self.voice_client.disconnect()
        if self._session and not self._session.closed:
            await self._session.close()

    async def _api(self, method: str, path: str, **kwargs):
        url = f"{API}{path}"
        async with self._session.request(method, url, headers=HEADERS, **kwargs) as resp:
            try:
                data = await resp.json()
            except Exception:
                data = await resp.text()
            if resp.status >= 400:
                print(f"[API {resp.status}] {method} {path}: {data}")
            return resp.status, data

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.id == self.bot.user.id:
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

    async def _accept_quests(self):
        status, data = await self._api("GET", "/quests/@me?with_application=true")
        if status != 200 or not isinstance(data, dict):
            return 0

        accepted = 0
        for q in data.get("quests", []):
            qid = q.get("id")
            if not qid:
                continue
            user_status = q.get("user_status") or {}
            if user_status.get("claimed_at"):
                continue
            if user_status.get("accepted_at"):
                continue

            st, _ = await self._api("POST", f"/quests/{qid}/accept")
            if st in (200, 204):
                name = (
                    q.get("config", {})
                    .get("application", {})
                    .get("name", qid)
                )
                print(f"[Quest] Đã nhận: {name}")
                accepted += 1
            await asyncio.sleep(1)
        return accepted

    async def _quest_loop(self):
        while True:
            try:
                await self._accept_quests()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                print(f"[Quest] Lỗi: {e}")
            await asyncio.sleep(QUEST_INTERVAL)

    @commands.command(name="questauto")
    async def quest_auto(self, ctx):
        if self.quest_task and not self.quest_task.done():
            await ctx.send("Auto quest đang chạy rồi.")
            return
        self.quest_task = self.bot.loop.create_task(self._quest_loop())
        await ctx.send("✅ Bật auto quest.")

    @commands.command(name="queststop")
    async def quest_stop(self, ctx):
        if not self.quest_task or self.quest_task.done():
            await ctx.send("Auto quest không chạy.")
            return
        self.quest_task.cancel()
        self.quest_task = None
        await ctx.send("⛔ Đã tắt auto quest.")

    @commands.command(name="voice")
    async def voice_join(self, ctx, channel: discord.VoiceChannel | None = None):
        if channel is None:
            await ctx.send("Cần ID hoặc tên voice channel.")
            return

        if self.voice_client and self.voice_client.is_connected():
            if self.voice_client.channel.id == channel.id:
                await ctx.send("Đã ở trong channel này rồi.")
                return
            await self.voice_client.move_to(channel)
            await ctx.send(f"🔁 Đã chuyển sang {channel.name}")
            return

        try:
            self.voice_client = await channel.connect(
                self_mute=False,
                self_deaf=False,
                reconnect=True,
            )
            await ctx.send(f"🔊 Đã treo voice tại {channel.name}")
        except Exception as e:
            await ctx.send(f"❌ Lỗi kết nối voice: {e}")

    @commands.command(name="voiceleave")
    async def voice_leave(self, ctx):
        if not self.voice_client or not self.voice_client.is_connected():
            await ctx.send("Không ở trong voice.")
            return
        await self.voice_client.disconnect()
        self.voice_client = None
        await ctx.send("👋 Đã rời voice.")


async def setup(bot: commands.Bot):
    await bot.add_cog(SelfBot(bot))
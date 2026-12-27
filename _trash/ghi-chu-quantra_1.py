import asyncio
import discord
from discord.ext import commands, tasks

VOICE_CHANNEL_ID = 1574480035988115639   # ID voice channel muốn treo
QUEST_INTERVAL = 300

AUTO_RESPONSES = {
    "hello": "chào bạn 👋",
    "ping": "pong 🏓",
}


class SelfVoice(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.voice_client: discord.VoiceClient | None = None
        self.target_voice_channel_id: int | None = None
        self.wanted_voice = False
        self.quest_task: asyncio.Task | None = None

    async def cog_load(self):
        if VOICE_CHANNEL_ID:
            self.target_voice_channel_id = VOICE_CHANNEL_ID
            self.wanted_voice = True
        self.voice_keep_alive.start()

    async def cog_unload(self):
        self.voice_keep_alive.cancel()
        if self.quest_task:
            self.quest_task.cancel()
        await self._disconnect_voice()

    # ---------------- helpers ----------------

    async def _get_channel(self, channel_id: int):
        ch = self.bot.get_channel(channel_id)
        if ch is None:
            try:
                ch = await self.bot.fetch_channel(channel_id)
            except Exception as e:
                print(f"[Voice] Không lấy được channel {channel_id}: {e}")
        return ch

    async def _connect_voice(self, channel: discord.VoiceChannel):
        try:
            if self.voice_client and self.voice_client.is_connected():
                await self.voice_client.move_to(channel)
            else:
                self.voice_client = await channel.connect(
                    self_mute=False,
                    self_deaf=False,
                    reconnect=True,
                )
            print(f"[Voice] Đã treo tại {channel.name} ({channel.id})")
        except Exception as e:
            print(f"[Voice] Lỗi kết nối: {e}")

    async def _disconnect_voice(self):
        if self.voice_client and self.voice_client.is_connected():
            try:
                await self.voice_client.disconnect(force=True)
            except Exception:
                pass
        self.voice_client = None

    # ---------------- voice keep-alive ----------------

    @tasks.loop(seconds=15)
    async def voice_keep_alive(self):
        if not self.wanted_voice or not self.target_voice_channel_id:
            return

        if self.voice_client and self.voice_client.is_connected():
            if self.voice_client.channel.id == self.target_voice_channel_id:
                return
            ch = await self._get_channel(self.target_voice_channel_id)
            if isinstance(ch, discord.VoiceChannel):
                await self._connect_voice(ch)
            return

        ch = await self._get_channel(self.target_voice_channel_id)
        if isinstance(ch, discord.VoiceChannel):
            await self._connect_voice(ch)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        if member.id != self.bot.user.id:
            return
        if not self.wanted_voice or not self.target_voice_channel_id:
            return

        if before.channel is not None and after.channel is None:
            print("[Voice] Bị ngắt khỏi voice, thử vào lại...")
            await asyncio.sleep(3)
            ch = await self._get_channel(self.target_voice_channel_id)
            if isinstance(ch, discord.VoiceChannel):
                await self._connect_voice(ch)

        elif after.channel and after.channel.id != self.target_voice_channel_id:
            print(f"[Voice] Bị chuyển sang {after.channel.name}, kéo về...")
            ch = await self._get_channel(self.target_voice_channel_id)
            if isinstance(ch, discord.VoiceChannel):
                await self._connect_voice(ch)

    # ---------------- auto quest ----------------

    async def _accept_quests(self):
        try:
            status, data = await self.bot.http.request(
                discord.http.Route("GET", "/quests/@me", with_application="true")
            )
        except Exception as e:
            print(f"[Quest] Lỗi lấy danh sách: {e}")
            return

        quests = data.get("quests", []) if isinstance(data, dict) else []
        for q in quests:
            qid = q.get("id")
            if not qid:
                continue
            user_status = q.get("user_status") or {}
            if user_status.get("claimed_at") or user_status.get("accepted_at"):
                continue

            try:
                st, _ = await self.bot.http.request(
                    discord.http.Route("POST", "/quests/{qid}/accept", qid=qid)
                )
                if st in (200, 204):
                    name = (
                        q.get("config", {})
                        .get("application", {})
                        .get("name", qid)
                    )
                    print(f"[Quest] Đã nhận: {name}")
            except Exception as e:
                print(f"[Quest] Lỗi nhận {qid}: {e}")
            await asyncio.sleep(1)

    async def _quest_loop(self):
        while True:
            try:
                await self._accept_quests()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                print(f"[Quest] Lỗi vòng lặp: {e}")
            await asyncio.sleep(QUEST_INTERVAL)

    # ---------------- auto response ----------------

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

    # ---------------- commands ----------------

    @commands.command(name="vao")
    async def vao(self, ctx, channel_id: int = None):
        cid = channel_id or VOICE_CHANNEL_ID
        ch = await self._get_channel(cid)
        if not isinstance(ch, discord.VoiceChannel):
            await ctx.send(f"❌ Không tìm thấy voice channel `{cid}`.")
            return
        self.target_voice_channel_id = cid
        self.wanted_voice = True
        await self._connect_voice(ch)
        await ctx.send(f"🔊 Đang treo voice tại **{ch.name}**.")

    @commands.command(name="roi")
    async def roi(self, ctx):
        self.wanted_voice = False
        await self._disconnect_voice()
        await ctx.send("👋 Đã rời voice và ngừng treo.")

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


async def setup(bot: commands.Bot):
    await bot.add_cog(SelfVoice(bot))
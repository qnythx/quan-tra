import asyncio
import json
import os
import discord
from discord.ext import commands
from google import genai
from google.genai import types

AI_MEMORY_FILE = "json/ai_memory.json"
MAX_HISTORY_MESSAGES = 30


class AICog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.gemini_api_key = os.getenv("GEMINI_API_KEY", "")
        self.ai_client = genai.Client(api_key=self.gemini_api_key) if self.gemini_api_key else None

        self.system_prompt = (
            "Bạn tên là Quán Trà, một trợ lý Discord thông minh và hiểu biết. "
            "Chủ sở hữu (owner) duy nhất của bạn là <@1278867909229285448>. "
            "Server support chính thức của bạn là https://discord.gg/bF66fabeCU (bắt buộc phải giữ chính xác từng chữ hoa chữ thường của đường link này, tuyệt đối không viết thường toàn bộ đường link). "
            "Hãy luôn xôm xao, ấm áp hoặc hài hước nhẹ nhàng tùy người chat. "
            "Lô là cách chào. "
            "Bạn đừng có nhắc đến các nước."
        )
        self.ai_channel_ids = [1528663379668111482, 1557414985129533481]
        self.history: dict[str, list[dict[str, str]]] = {}
        self._load_memory()

    def _load_memory(self):
        if os.path.exists(AI_MEMORY_FILE):
            try:
                with open(AI_MEMORY_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    self.history = data
            except Exception as e:
                print(f"[ai] load memory error: {e}")

    def _save_memory(self):
        try:
            with open(AI_MEMORY_FILE, "w", encoding="utf-8") as f:
                json.dump(self.history, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"[ai] save memory error: {e}")

    def _get_client(self):
        key = os.getenv("GEMINI_API_KEY", "") or self.gemini_api_key
        if not key:
            return None
        if self.ai_client is None or key != self.gemini_api_key:
            self.gemini_api_key = key
            self.ai_client = genai.Client(api_key=key)
        return self.ai_client

    def _config_for(self, guild_id):
        """Cấu hình Gemini theo ngôn ngữ mặc định của server (t!setlanguage), mặc định tiếng Việt."""
        store = getattr(self.bot, "guild_settings", None)
        lang = store.get_language(guild_id) if (store and guild_id is not None) else "vi"
        prompt = self.system_prompt
        if lang == "en":
            prompt += "\nTrả lời bằng tiếng Anh (English), bất kể người dùng nhắn bằng ngôn ngữ nào."
        return types.GenerateContentConfig(system_instruction=prompt)

    @commands.command(name="forget", aliases=["resetai", "clearai", "quen"])
    async def forget_history(self, ctx: commands.Context):
        """Xóa trí nhớ hội thoại Gemini AI trong kênh hiện tại."""
        key = str(ctx.channel.id)
        if key in self.history:
            self.history.pop(key, None)
            self._save_memory()
        await ctx.send("🧹 Đã xóa trí nhớ hội thoại trong kênh này rồi, bắt đầu cuộc trò chuyện mới nha!")

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot:
            return

        is_in_ai_channel = message.channel.id in self.ai_channel_ids
        is_mentioned = self.bot.user is not None and self.bot.user.mentioned_in(message)
        is_reply_to_bot = (
            message.reference
            and message.reference.resolved
            and isinstance(message.reference.resolved, discord.Message)
            and message.reference.resolved.author == self.bot.user
        )

        if not (is_in_ai_channel or is_mentioned or is_reply_to_bot):
            return

        # Tránh đụng các lệnh prefix nếu người dùng vừa tag bot vừa gọi lệnh
        if message.content.startswith(("t!", "t?", ".")):
            return

        client = self._get_client()
        if client is None:
            return await message.reply("❌ Chưa cấu hình `GEMINI_API_KEY` trong `.env`.")

        content = message.content
        if self.bot.user is not None:
            content = content.replace(f"<@{self.bot.user.id}>", "").replace(f"<@!{self.bot.user.id}>", "")
        content = content.strip() or "lô"

        ch_key = str(message.channel.id)
        ch_hist = self.history.setdefault(ch_key, [])

        user_turn_text = f"[{message.author.display_name}]: {content}"
        contents = [
            types.Content(
                role=item["role"],
                parts=[types.Part.from_text(text=item["text"])],
            )
            for item in ch_hist[-MAX_HISTORY_MESSAGES:]
            if item.get("role") in ("user", "model") and item.get("text")
        ]
        contents.append(
            types.Content(
                role="user",
                parts=[types.Part.from_text(text=user_turn_text)],
            )
        )

        config = self._config_for(message.guild.id if message.guild else None)
        async with message.channel.typing():
            try:
                response = await asyncio.to_thread(
                    client.models.generate_content,
                    model="gemini-3.5-flash-lite",
                    contents=contents,
                    config=config,
                )
                reply_text = (response.text or "").strip() or "..."

                ch_hist.append({"role": "user", "text": user_turn_text})
                ch_hist.append({"role": "model", "text": reply_text})
                if len(ch_hist) > MAX_HISTORY_MESSAGES:
                    self.history[ch_key] = ch_hist[-MAX_HISTORY_MESSAGES:]
                self._save_memory()

                if len(reply_text) > 2000:
                    for i in range(0, len(reply_text), 1900):
                        await message.reply(reply_text[i : i + 1900])
                else:
                    await message.reply(reply_text)
            except Exception as e:
                print(f"Lỗi Gemini AI: {e}")
                await message.reply(f"Lỗi: Không thể kết nối đến bộ não Gemini AI lúc này (`{e}`).")


async def setup(bot):
    await bot.add_cog(AICog(bot))

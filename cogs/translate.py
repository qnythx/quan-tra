from __future__ import annotations

import asyncio

import discord
from discord.ext import commands

try:
    from deep_translator import GoogleTranslator
except ImportError:  # báo rõ ràng nếu chưa cài thư viện
    GoogleTranslator = None

MAX_CHUNK = 1900          # an toàn dưới giới hạn 2000 ký tự/tin của Discord
TRANSLATE_LIMIT = 4500    # giới hạn ký tự gửi cho Google Translate mỗi lần
DEFAULT_TARGET = "vi"
FLAG_EMOJI = "🌐"

# Bí danh tiếng Việt -> mã ngôn ngữ Google Translate
LANG_ALIASES = {
    "viet": "vi", "việt": "vi", "vietnamese": "vi", "vn": "vi",
    "anh": "en", "eng": "en", "english": "en",
    "nhat": "ja", "nhật": "ja", "japanese": "ja", "jp": "ja",
    "han": "ko", "hàn": "ko", "korean": "ko", "kr": "ko",
    "trung": "zh-CN", "hoa": "zh-CN", "chinese": "zh-CN", "cn": "zh-CN", "zh": "zh-CN",
    "phap": "fr", "pháp": "fr", "french": "fr",
    "duc": "de", "đức": "de", "german": "de",
    "nga": "ru", "russian": "ru",
    "tbn": "es", "spanish": "es",
    "thai": "th",
    "lao": "lo",
    "khmer": "km", "campuchia": "km",
}

# Mã chuẩn -> tên hiển thị tiếng Việt
LANG_NAME = {
    "vi": "Tiếng Việt", "en": "Tiếng Anh", "ja": "Tiếng Nhật", "ko": "Tiếng Hàn",
    "zh-CN": "Tiếng Trung", "fr": "Tiếng Pháp", "de": "Tiếng Đức", "ru": "Tiếng Nga",
    "es": "Tiếng Tây Ban Nha", "th": "Tiếng Thái", "lo": "Tiếng Lào", "km": "Tiếng Khmer",
}
VALID_CODES = {c.lower() for c in LANG_NAME} | {"auto"}


def resolve_lang(raw: str) -> str | None:
    """Trả về mã ngôn ngữ chuẩn nếu `raw` là tên/bí danh/ mã hợp lệ, None nếu không nhận ra."""
    key = raw.strip().lower()
    if key in LANG_ALIASES:
        return LANG_ALIASES[key]
    if key in VALID_CODES:
        return "zh-CN" if key == "zh" else key
    return None


def lang_display(code: str) -> str:
    return LANG_NAME.get(code, code)


class TranslateCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    def _default_target(self, guild_id: "int | None") -> str:
        store = getattr(self.bot, "guild_settings", None)
        if store is None or guild_id is None:
            return DEFAULT_TARGET
        return store.get_language(guild_id)

    async def cog_check(self, ctx):
        if GoogleTranslator is None:
            await ctx.send(
                "❌ Chưa cài `deep-translator`. Chạy `pip install -r requirements.txt` rồi khởi động lại bot."
            )
            return False
        return True

    async def _translate(self, text: str, target: str, source: str = "auto") -> str:
        text = text[:TRANSLATE_LIMIT]
        loop = asyncio.get_running_loop()

        def run():
            return GoogleTranslator(source=source, target=target).translate(text)

        return await loop.run_in_executor(None, run)

    async def _send_long(self, ctx, header: str, text: str):
        full = f"{header}\n{text}" if header else text
        if len(full) <= MAX_CHUNK:
            return await ctx.send(full)
        if header:
            await ctx.send(header)
        for i in range(0, len(text), MAX_CHUNK):
            await ctx.send(text[i : i + MAX_CHUNK])

    @commands.hybrid_command(name="translate", aliases=["tr", "dich"])
    @commands.cooldown(1, 3, commands.BucketType.user)
    async def translate(self, ctx, lang: str = None, *, text: str = None):
        """Dịch văn bản. VD: `translate en xin chào` hoặc `translate vi` (trả lời 1 tin nhắn)."""
        target = self._default_target(ctx.guild.id if ctx.guild else None)
        if lang is not None:
            resolved = resolve_lang(lang)
            if resolved is not None:
                target = resolved
            elif text is None:
                # "lang" không phải mã ngôn ngữ hợp lệ -> coi cả cụm đó là văn bản cần dịch
                text = lang
            else:
                text = f"{lang} {text}"

        if text is None and ctx.message.reference:
            ref = ctx.message.reference.resolved
            text = getattr(ref, "content", None) if ref else None

        if not text:
            return await ctx.send(
                "❌ Thiếu nội dung cần dịch. VD: `translate en xin chào`, hoặc trả lời (reply) 1 tin nhắn rồi gõ `translate vi`."
            )

        try:
            result = await self._translate(text, target)
        except Exception as e:  # noqa: BLE001
            return await ctx.send(f"❌ Không dịch được.\nLý do: `{type(e).__name__}: {e}`")

        await self._send_long(ctx, f"🌐 **{lang_display(target)}:**", result)

    @commands.Cog.listener()
    async def on_raw_reaction_add(self, payload: discord.RawReactionActionEvent):
        """Thả reaction 🌐 lên bất kỳ tin nhắn nào để dịch nhanh sang tiếng Việt."""
        if GoogleTranslator is None or str(payload.emoji) != FLAG_EMOJI:
            return
        guild = self.bot.get_guild(payload.guild_id) if payload.guild_id else None
        channel = guild.get_channel(payload.channel_id) if guild else self.bot.get_channel(payload.channel_id)
        if channel is None:
            return
        try:
            message = await channel.fetch_message(payload.message_id)
        except discord.HTTPException:
            return
        if message.author.bot or not message.content:
            return

        target = self._default_target(payload.guild_id)
        try:
            result = await self._translate(message.content, target)
        except Exception as e:  # noqa: BLE001
            print(f"[translate] loi dich qua reaction: {e}")
            return

        if result.strip().lower() == message.content.strip().lower():
            return  # văn bản gốc đã là tiếng Việt (hoặc dịch ra giống hệt) -> khỏi spam

        embed = discord.Embed(description=result[:4000], color=discord.Color.blurple())
        embed.set_author(
            name=f"🌐 Bản dịch tin của {message.author.display_name}",
            icon_url=message.author.display_avatar.url,
        )
        try:
            await message.reply(embed=embed, mention_author=False)
        except discord.HTTPException as e:
            print(f"[translate] khong gui duoc ban dich: {e}")


async def setup(bot):
    await bot.add_cog(TranslateCog(bot))

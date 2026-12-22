from __future__ import annotations

from collections import deque
import datetime

import discord
from discord.ext import commands


class SnipeCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        cache = getattr(bot, "_snipe_cache", None)
        if isinstance(cache, dict):
            self.snipes: dict[int, deque] = cache
        else:
            self.snipes: dict[int, deque] = {}
            bot._snipe_cache = self.snipes

    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        if not message.content and not message.attachments:
            return
        q = self.snipes.setdefault(message.channel.id, deque(maxlen=10))
        q.appendleft({
            "author_name": str(message.author),
            "author_display": message.author.display_name,
            "author_id": message.author.id,
            "author_avatar": str(message.author.display_avatar.url),
            "content": message.content or "*[Không có nội dung chữ]*",
            "attachments": [att.url for att in message.attachments],
            "deleted_at": datetime.datetime.now(datetime.timezone.utc),
            "created_at": message.created_at,
        })

    @commands.hybrid_command(name="snipe")
    async def snipe(self, ctx, index: int = 1):
        """Xem chi tiết tin nhắn đã xóa gần đây nhất trong kênh."""
        q = self.snipes.get(ctx.channel.id)
        if not q:
            return await ctx.send("🔍 Không có tin nhắn nào vừa bị xóa trong kênh này.")
        idx = max(1, min(len(q), index)) - 1
        data = q[idx]
        embed = discord.Embed(
            description=data["content"][:4000],
            color=discord.Color.orange(),
            timestamp=data["deleted_at"],
        )
        embed.set_author(name=f"{data['author_display']} ({data['author_name']})", icon_url=data["author_avatar"])
        embed.add_field(name="🆔 ID người gửi", value=f"`{data['author_id']}`", inline=True)
        embed.add_field(name="🕒 Gửi lúc", value=f"<t:{int(data['created_at'].timestamp())}:R>", inline=True)
        if data["attachments"]:
            embed.add_field(name="📎 Tệp đính kèm", value="\n".join(data["attachments"][:5]), inline=False)
            if any(u.lower().split("?")[0].endswith((".png", ".jpg", ".jpeg", ".gif", ".webp")) for u in data["attachments"]):
                embed.set_image(url=data["attachments"][0])
        embed.set_footer(text=f"Tin xóa #{idx + 1}/{len(q)} • Kênh #{ctx.channel.name}")
        await ctx.send(embed=embed)


async def setup(bot):
    await bot.add_cog(SnipeCog(bot))

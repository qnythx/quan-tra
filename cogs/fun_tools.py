from __future__ import annotations

import io
import random
import re

import aiohttp
import discord
from discord.ext import commands

EMOJI_RE = re.compile(r"<(a?):([a-zA-Z0-9_]+):(\d+)>")


class FunToolsCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_command(name="gayrate", aliases=["gay"])
    async def gayrate(self, ctx, member: discord.Member = None):
        """Đo chỉ số gayrate vui nhộn."""
        target = member or ctx.author
        pct = random.randint(0, 100)
        filled = round(pct / 10)
        bar = "🏳️‍🌈" * filled + "⬛" * (10 - filled)
        embed = discord.Embed(
            title="🏳️‍🌈 Máy Đo Gayrate",
            description=f"**{target.display_name}** đạt mức **{pct}%**\n{bar}",
            color=discord.Color.magenta(),
        )
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="steal", aliases=["stealemoji", "cuopemoji"])
    @commands.has_permissions(manage_emojis=True)
    @commands.guild_only()
    async def steal_emoji(self, ctx, emoji_or_name: str = None, new_name: str = None):
        """(Admin) Cướp emoji từ server khác hoặc ảnh đính kèm về server này."""
        url = None
        name = new_name

        if emoji_or_name:
            m = EMOJI_RE.search(emoji_or_name)
            if m:
                animated, orig_name, eid = m.groups()
                ext = "gif" if animated else "png"
                url = f"https://cdn.discordapp.com/emojis/{eid}.{ext}?size=128"
                name = name or orig_name
            elif emoji_or_name.startswith("http"):
                url = emoji_or_name
                name = name or "stolen_emoji"

        if not url and ctx.message.reference and ctx.message.reference.resolved:
            ref = ctx.message.reference.resolved
            if isinstance(ref, discord.Message):
                m = EMOJI_RE.search(ref.content or "")
                if m:
                    animated, orig_name, eid = m.groups()
                    ext = "gif" if animated else "png"
                    url = f"https://cdn.discordapp.com/emojis/{eid}.{ext}?size=128"
                    name = name or emoji_or_name or orig_name
                elif ref.attachments:
                    url = ref.attachments[0].url
                    name = name or emoji_or_name or "stolen_emoji"

        if not url and ctx.message.attachments:
            url = ctx.message.attachments[0].url
            name = name or emoji_or_name or "stolen_emoji"

        if not url:
            return await ctx.send("❌ Hãy gửi kèm custom emoji, link ảnh, hoặc reply vào tin nhắn có emoji!")

        clean_name = re.sub(r"[^a-zA-Z0-9_]", "_", name or "emoji")[:32] or "emoji"
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                    if resp.status != 200:
                        return await ctx.send("❌ Không tải được ảnh emoji.")
                    img = await resp.read()
            created = await ctx.guild.create_custom_emoji(name=clean_name, image=img, reason=f"Stolen by {ctx.author}")
            await ctx.send(f"✅ Đã thêm emoji {created} với tên `:{created.name}:`!")
        except discord.Forbidden:
            await ctx.send("❌ Bot thiếu quyền **Manage Expressions / Manage Emojis**.")
        except discord.HTTPException as e:
            await ctx.send(f"❌ Không thể thêm emoji (có thể server đã đầy slot emoji): `{e}`")


async def setup(bot):
    await bot.add_cog(FunToolsCog(bot))

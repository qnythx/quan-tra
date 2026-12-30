"""
cogs/shorturl.py — Rút gọn link bằng is.gd (miễn phí, không cần API key).
Lệnh:
- t!short <url> [tên_tùy_chỉnh]  (alias: rutgon, isgd, shorten)
"""
from __future__ import annotations

import aiohttp
import discord
from discord.ext import commands

DARK = 0x2B2D31


class ShortURLCog(commands.Cog, name="ShortURL"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.command(name="short", aliases=["rutgon", "isgd", "shorten"])
    @commands.cooldown(1, 5, commands.BucketType.user)
    async def short(self, ctx: commands.Context, url: str, custom_alias: str | None = None):
        raw = url.strip()
        if not raw.startswith(("http://", "https://")):
            raw = "https://" + raw
        if "." not in raw.split("//", 1)[-1]:
            return await ctx.reply("Link không hợp lệ. Ví dụ: `t!short https://discord.gg/bF66fabeCU`", mention_author=False)

        params = {"format": "json", "url": raw}
        if custom_alias:
            params["shorturl"] = custom_alias.strip().replace("-","_")[:30]

        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as s:
            try:
                async with s.get("https://is.gd/create.php", params=params) as r:
                    data = await r.json(content_type=None)
            except Exception:
                return await ctx.reply("Không kết nối được is.gd lúc này.", mention_author=False)

        short_url = data.get("shorturl")
        if not short_url:
            err = data.get("errormessage") or "Không rút gọn được link này."
            return await ctx.reply(f"Lỗi: {err}", mention_author=False)

        emb = discord.Embed(
            title="Rút gọn link",
            description=f"{short_url}\n`{raw[:200]}`",
            color=DARK,
        )
        await ctx.reply(embed=emb, mention_author=False)


async def setup(bot: commands.Bot):
    await bot.add_cog(ShortURLCog(bot))
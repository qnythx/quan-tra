"""Xem phiên bản package Python đang cài trong Termux (chỉ Owner)."""
from __future__ import annotations

import importlib.metadata as md

import discord
from discord.ext import commands

OWNER_ID = 1278867909229285448
DARK = 0x2B2D31
COMMON = ["discord.py", "aiohttp", "pillow", "qrcode", "google-genai", "pypdf", "python-dotenv", "psutil"]


class OwnerPipCheck(commands.Cog, name="OwnerPipCheck"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_check(self, ctx: commands.Context) -> bool:
        return ctx.author.id == OWNER_ID or await self.bot.is_owner(ctx.author)

    @commands.command(name="pipcheck")
    async def pipcheck(self, ctx: commands.Context, *, query: str = "") -> None:
        """(Owner) Xem phiên bản thư viện Python đang cài: t!pipcheck [tên]."""
        dists = sorted(
            ((d.metadata.get("Name") or "?", d.version) for d in md.distributions()),
            key=lambda x: x[0].lower(),
        )
        q = query.strip().lower()
        if q:
            hits = [(n, v) for n, v in dists if q in n.lower()]
            if not hits:
                return await ctx.reply(f"Không thấy package khớp `{query}`.", mention_author=False)
            lines = [f"`{n}` == `{v}`" for n, v in hits[:25]]
            title = f"pipcheck: {query} ({len(hits)})"
        else:
            lines = []
            for pkg in COMMON:
                try:
                    ver = md.version(pkg)
                    lines.append(f"`{pkg}` == `{ver}`")
                except md.PackageNotFoundError:
                    lines.append(f"`{pkg}` — chưa cài")
            lines.append(f"\nTổng package đang cài: **{len(dists)}**")
            title = "Thư viện chính"
        embed = discord.Embed(title=title, description="\n".join(lines)[:4000], color=DARK)
        await ctx.reply(embed=embed, mention_author=False)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(OwnerPipCheck(bot))

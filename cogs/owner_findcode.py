"""Tìm nhanh chuỗi/hàm/ID trong main.py, cogs/ và web/ (chỉ Owner)."""
from __future__ import annotations

import asyncio
from pathlib import Path

import discord
from discord.ext import commands

OWNER_ID = 1278867909229285448
BASE_DIR = Path(__file__).resolve().parent.parent
DARK = 0x2B2D31
ALLOWED_EXT = {".py", ".html", ".css", ".js"}
SKIP_DIRS = {"__pycache__", "json", ".git", "_cog_bak"}


def _search(query: str, limit: int = 20) -> tuple[list[str], int]:
    q = query.lower()
    hits: list[str] = []
    total = 0
    targets: list[Path] = []
    main_py = BASE_DIR / "main.py"
    if main_py.is_file():
        targets.append(main_py)
    for sub in ("cogs", "web"):
        d = BASE_DIR / sub
        if d.is_dir():
            for p in sorted(d.rglob("*")):
                if p.is_file() and p.suffix.lower() in ALLOWED_EXT and not any(x in SKIP_DIRS for x in p.parts):
                    targets.append(p)
    for p in targets:
        try:
            lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()
        except Exception:
            continue
        rel = p.relative_to(BASE_DIR)
        for i, line in enumerate(lines, start=1):
            if q in line.lower():
                total += 1
                if len(hits) < limit:
                    snip = line.strip()[:90]
                    hits.append(f"`{rel}:{i}` {snip}")
    return hits, total


class OwnerFindCode(commands.Cog, name="OwnerFindCode"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_check(self, ctx: commands.Context) -> bool:
        return ctx.author.id == OWNER_ID or await self.bot.is_owner(ctx.author)

    @commands.command(name="grep")
    async def grep(self, ctx: commands.Context, *, query: str) -> None:
        """(Owner) Tìm nhanh chuỗi/hàm/ID xuyên main.py, cogs/, web/."""
        q = query.strip()
        if len(q) < 2:
            return await ctx.reply("Nhập tối thiểu 2 ký tự.", mention_author=False)
        hits, total = await asyncio.to_thread(_search, q)
        if not hits:
            return await ctx.reply(f"Không thấy `{q}` trong code.", mention_author=False)
        desc = "\n".join(hits)
        if total > len(hits):
            desc += f"\n… (+{total - len(hits)} kết quả khác)"
        embed = discord.Embed(title=f"grep: {q} ({total})", description=desc[:4000], color=DARK)
        await ctx.reply(embed=embed, mention_author=False)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(OwnerFindCode(bot))

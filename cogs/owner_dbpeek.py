"""Soi nhanh các file trong json/ (chỉ Owner)."""
from __future__ import annotations

import json
from pathlib import Path

import discord
from discord.ext import commands

OWNER_ID = 1278867909229285448
JSON_DIR = Path(__file__).resolve().parent.parent / "json"
DARK = 0x2B2D31


def _fmt_size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / (1024 * 1024):.2f} MB"


def _resolve_json(name: str) -> Path | None:
    clean = name.strip().lstrip("/")
    if not clean.endswith(".json"):
        clean += ".json"
    p = (JSON_DIR / clean).resolve()
    root = JSON_DIR.resolve()
    if not str(p).startswith(str(root) + "/") or not p.is_file():
        return None
    return p


class OwnerDbPeek(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_check(self, ctx: commands.Context) -> bool:
        return ctx.author.id == OWNER_ID or await self.bot.is_owner(ctx.author)

    @commands.command(name="dbpeek", aliases=["jpeek"])
    async def dbpeek(self, ctx: commands.Context, filename: str | None = None, key_path: str | None = None) -> None:
        if not filename:
            files = sorted(JSON_DIR.glob("*.json"), key=lambda x: x.stat().st_size, reverse=True)
            lines = [f"`{f.name}` · {_fmt_size(f.stat().st_size)}" for f in files[:25]]
            embed = discord.Embed(
                title=f"json/ ({len(files)} file)",
                description="\n".join(lines) or "Trống.",
                color=DARK,
            )
            return await ctx.reply(embed=embed, mention_author=False)

        p = _resolve_json(filename)
        if p is None:
            return await ctx.reply("Không thấy file đó trong `json/`.", mention_author=False)

        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:
            return await ctx.reply(f"Lỗi đọc JSON: `{e}`", mention_author=False)

        val = data
        if key_path:
            for part in key_path.split("."):
                if isinstance(val, dict) and part in val:
                    val = val[part]
                elif isinstance(val, list) and part.isdigit() and int(part) < len(val):
                    val = val[int(part)]
                else:
                    return await ctx.reply(f"Không có key `{key_path}`.", mention_author=False)

        if isinstance(val, dict) and not key_path:
            keys = list(val.keys())[:25]
            preview = f"dict ({len(val)} key): " + ", ".join(f"`{k}`" for k in keys)
            if len(val) > 25:
                preview += f" ... (+{len(val) - 25})"
            embed = discord.Embed(
                title=f"{p.name} ({_fmt_size(p.stat().st_size)})",
                description=preview[:4000],
                color=DARK,
            )
            return await ctx.reply(embed=embed, mention_author=False)

        body = json.dumps(val, ensure_ascii=False, indent=2)
        if len(body) > 1800:
            body = body[:1800] + "\n... (đã cắt bớt)"
        label = f"{p.name} → {key_path}" if key_path else f"{p.name} ({_fmt_size(p.stat().st_size)})"
        await ctx.reply(f"**{label}**\n```json\n{body}\n```", mention_author=False)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(OwnerDbPeek(bot))

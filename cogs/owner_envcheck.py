"""Kiểm tra khóa .env có/thiếu mà không bao giờ in giá trị thật (chỉ Owner)."""
from __future__ import annotations

import os
from pathlib import Path

import discord
from discord.ext import commands

OWNER_ID = 1278867909229285448
ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
DARK = 0x2B2D31
IMPORTANT_KEYS = [
    "DISCORD_TOKEN",
    "QUANTRA_API_KEY",
    "GEMINI_API_KEY",
    "GITHUB_TOKEN",
    "SMTP_EMAIL",
    "SMTP_PASS",
]


def _env_keys_from_file() -> set[str]:
    keys: set[str] = set()
    if not ENV_PATH.is_file():
        return keys
    try:
        for line in ENV_PATH.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            k, v = s.split("=", 1)
            if v.strip():
                keys.add(k.strip())
    except Exception:
        pass
    return keys


class OwnerEnvCheck(commands.Cog, name="OwnerEnvCheck"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_check(self, ctx: commands.Context) -> bool:
        return ctx.author.id == OWNER_ID or await self.bot.is_owner(ctx.author)

    @commands.command(name="envcheck")
    async def envcheck(self, ctx: commands.Context) -> None:
        """(Owner) Kiểm tra biến .env có/thiếu (không lộ giá trị)."""
        file_keys = _env_keys_from_file()
        all_keys = sorted(set(IMPORTANT_KEYS) | file_keys)
        lines = []
        for k in all_keys:
            in_env = bool(os.environ.get(k, "").strip())
            in_file = k in file_keys
            if in_env and in_file:
                st = "có (RAM + .env)"
            elif in_env:
                st = "có (chỉ RAM)"
            elif in_file:
                st = "có (chỉ .env)"
            else:
                st = "THIẾU"
            lines.append(f"`{k}` — {st}")
        embed = discord.Embed(
            title=f"Kiểm tra .env ({'.env tồn tại' if ENV_PATH.is_file() else 'chưa có .env'})",
            description="\n".join(lines)[:4000],
            color=DARK,
        )
        await ctx.reply(embed=embed, mention_author=False)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(OwnerEnvCheck(bot))

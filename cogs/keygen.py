"""Tạo mật khẩu mạnh, API key hoặc UUID ngẫu nhiên (tự xoá sau 30s)."""
from __future__ import annotations

import secrets
import string
import uuid

from discord.ext import commands


class KeyGenCog(commands.Cog, name="KeyGen"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.command(name="gen", aliases=["genpw", "genkey"])
    async def gen(self, ctx: commands.Context, kind: str = "pw", length: int = 20) -> None:
        """Tạo pw / key / uuid ngẫu nhiên (tự xoá sau 30s): t!gen [pw|key|uuid] [độ_dài]."""
        k = kind.strip().lower()
        n = max(8, min(64, int(length)))
        if k in ("uuid", "id"):
            val = str(uuid.uuid4())
            label = "UUID"
        elif k in ("key", "api", "token", "hex"):
            val = secrets.token_urlsafe(max(12, min(48, n)))
            label = "API Key"
        elif k in ("pin", "num", "so"):
            val = "".join(secrets.choice(string.digits) for _ in range(max(4, min(16, length))))
            label = "PIN"
        else:
            alphabet = string.ascii_letters + string.digits + "!@#$%^&*_-+="
            val = "".join(secrets.choice(alphabet) for _ in range(n))
            label = f"Mật khẩu ({n} ký tự)"

        await ctx.reply(
            f"{label} *(tự xoá sau 30s)*:\n`{val}`",
            mention_author=False,
            delete_after=30,
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(KeyGenCog(bot))

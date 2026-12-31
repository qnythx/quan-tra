"""Để lại lời nhắn cho người khác — khi họ nhắn lại trong server bot tự chuyển lời."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import discord
from discord.ext import commands

VN_TZ = dt.timezone(dt.timedelta(hours=7))
DB_PATH = Path(__file__).resolve().parent.parent / "json" / "tells.json"
MAX_PER_USER = 5


def _load() -> dict:
    try:
        if DB_PATH.exists():
            d = json.loads(DB_PATH.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
    except Exception:
        pass
    return {}


def _save(data: dict) -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = DB_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(DB_PATH)


class TellCog(commands.Cog, name="Tell"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.data = _load()

    @commands.command(name="tell")
    async def tell(self, ctx: commands.Context, target: discord.Member, *, message: str) -> None:
        """Để lại lời nhắn, khi người đó nhắn lại bot tự chuyển lời."""
        if not ctx.guild:
            return
        if target.bot:
            return await ctx.reply("Không nhắn chờ cho bot được.", mention_author=False)
        if target.id == ctx.author.id:
            return await ctx.reply("Tự nhắn cho mình làm gì.", mention_author=False)
        g_key = str(ctx.guild.id)
        u_key = str(target.id)
        bucket = self.data.setdefault(g_key, {}).setdefault(u_key, [])
        if len(bucket) >= MAX_PER_USER:
            return await ctx.reply(f"{target.display_name} đang có quá nhiều lời nhắn chờ ({MAX_PER_USER}).", mention_author=False)
        bucket.append({
            "from_id": ctx.author.id,
            "from_name": ctx.author.display_name,
            "msg": message.strip()[:500],
            "at": dt.datetime.now(VN_TZ).strftime("%d/%m %H:%M"),
        })
        _save(self.data)
        await ctx.reply(f"Đã lưu lời nhắn cho **{target.display_name}**. Khi họ nhắn lại bot sẽ chuyển.", mention_author=False)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or not message.guild:
            return
        g_key = str(message.guild.id)
        u_key = str(message.author.id)
        g_data = self.data.get(g_key)
        if not g_data or u_key not in g_data:
            return
        items = g_data.pop(u_key, [])
        if not g_data:
            self.data.pop(g_key, None)
        _save(self.data)
        if not items:
            return
        lines = [f"- **{x['from_name']}** ({x['at']}): {x['msg']}" for x in items]
        try:
            await message.reply(
                f"Có **{len(items)}** lời nhắn cho {message.author.mention}:\n" + "\n".join(lines),
                mention_author=False,
            )
        except Exception:
            pass


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(TellCog(bot))

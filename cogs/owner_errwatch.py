"""Gom lỗi lệnh trùng nhau kèm bộ đếm & traceback (chỉ Owner)."""
from __future__ import annotations

import datetime as dt
import traceback

import discord
from discord.ext import commands

OWNER_ID = 1278867909229285448
VN_TZ = dt.timezone(dt.timedelta(hours=7))
DARK = 0x2B2D31
IGNORED = (
    commands.CommandNotFound,
    commands.CommandOnCooldown,
    commands.MissingRequiredArgument,
    commands.BadArgument,
    commands.MissingPermissions,
    commands.BotMissingPermissions,
    commands.CheckFailure,
)


class OwnerErrWatch(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.items: dict[str, dict] = {}

    async def cog_check(self, ctx: commands.Context) -> bool:
        return ctx.author.id == OWNER_ID or await self.bot.is_owner(ctx.author)

    @commands.Cog.listener()
    async def on_command_error(self, ctx: commands.Context, error: commands.CommandError) -> None:
        if isinstance(error, IGNORED):
            return
        orig = getattr(error, "original", error)
        cmd_name = ctx.command.qualified_name if ctx.command else "unknown"
        key = f"{cmd_name}:{type(orig).__name__}"
        tb = "".join(traceback.format_exception(type(orig), orig, orig.__traceback__))[-1400:]
        now = dt.datetime.now(VN_TZ).strftime("%d/%m %H:%M")
        entry = self.items.get(key)
        if entry:
            entry["count"] += 1
            entry["last"] = now
            entry["msg"] = str(orig)[:200]
            entry["tb"] = tb
        else:
            self.items[key] = {
                "cmd": cmd_name,
                "type": type(orig).__name__,
                "count": 1,
                "last": now,
                "msg": str(orig)[:200],
                "tb": tb,
            }

    @commands.group(name="errwatch", aliases=["ew"], invoke_without_command=True)
    async def errwatch(self, ctx: commands.Context) -> None:
        """(Owner) Xem danh sách lỗi lệnh đã gom nhóm kèm số lần lặp."""
        if not self.items:
            return await ctx.reply("Chưa ghi nhận lỗi code nào từ lúc nạp cog.", mention_author=False)
        ordered = sorted(self.items.items(), key=lambda kv: kv[1]["count"], reverse=True)[:15]
        lines = [
            f"`x{v['count']}` **{k}** · {v['last']}\n  `{v['msg'][:100]}`"
            for k, v in ordered
        ]
        embed = discord.Embed(
            title=f"Lỗi đã gom ({len(self.items)} nhóm)",
            description="\n".join(lines)[:4000],
            color=DARK,
        )
        embed.set_footer(text="t!errwatch tb <tên_lệnh> · t!errwatch clear")
        await ctx.reply(embed=embed, mention_author=False)

    @errwatch.command(name="tb")
    async def errwatch_tb(self, ctx: commands.Context, *, query: str) -> None:
        """(Owner) Xem traceback gần nhất khớp tên lệnh hoặc lỗi."""
        q = query.lower().strip()
        hit = next(((k, v) for k, v in self.items.items() if q in k.lower()), None)
        if not hit:
            return await ctx.reply(f"Không thấy lỗi khớp `{query}`.", mention_author=False)
        k, v = hit
        await ctx.reply(f"**{k}** (`x{v['count']}`, {v['last']})\n```py\n{v['tb']}\n```", mention_author=False)

    @errwatch.command(name="clear")
    async def errwatch_clear(self, ctx: commands.Context) -> None:
        """(Owner) Xoá bộ nhớ lỗi đã gom."""
        n = len(self.items)
        self.items.clear()
        await ctx.reply(f"Đã xoá {n} nhóm lỗi.", mention_author=False)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(OwnerErrWatch(bot))

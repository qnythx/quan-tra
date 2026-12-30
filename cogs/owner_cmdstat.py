"""Thống kê lượt dùng lệnh & cog ít dùng (chỉ Owner)."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import discord
from discord.ext import commands, tasks

OWNER_ID = 1278867909229285448
VN_TZ = dt.timezone(dt.timedelta(hours=7))
DB_PATH = Path(__file__).resolve().parent.parent / "json" / "cmd_stats.json"
DARK = 0x2B2D31


def _load() -> dict:
    default = {"since": dt.datetime.now(VN_TZ).strftime("%d/%m/%Y"), "cmds": {}, "cogs": {}}
    try:
        if DB_PATH.exists():
            data = json.loads(DB_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                default.update(data)
    except Exception:
        pass
    return default


def _save(data: dict) -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = DB_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(DB_PATH)


class OwnerCmdStat(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.data = _load()
        self._dirty = False
        self._flush_loop.start()

    def cog_unload(self) -> None:
        if self._dirty:
            _save(self.data)
        self._flush_loop.cancel()

    async def cog_check(self, ctx: commands.Context) -> bool:
        return ctx.author.id == OWNER_ID or await self.bot.is_owner(ctx.author)

    @tasks.loop(minutes=5)
    async def _flush_loop(self) -> None:
        if self._dirty:
            _save(self.data)
            self._dirty = False

    @commands.Cog.listener()
    async def on_command_completion(self, ctx: commands.Context) -> None:
        if not ctx.command:
            return
        name = ctx.command.qualified_name
        cog = ctx.command.cog_name or "NoCog"
        cmds = self.data.setdefault("cmds", {})
        cogs = self.data.setdefault("cogs", {})
        cmds[name] = int(cmds.get(name, 0)) + 1
        cogs[cog] = int(cogs.get(cog, 0)) + 1
        self._dirty = True

    @commands.group(name="cmdstat", invoke_without_command=True)
    async def cmdstat(self, ctx: commands.Context) -> None:
        cmds = self.data.get("cmds", {})
        if not cmds:
            return await ctx.reply("Chưa có dữ liệu thống kê.", mention_author=False)
        top = sorted(cmds.items(), key=lambda kv: kv[1], reverse=True)[:15]
        total = sum(cmds.values())
        lines = [f"`{n}` — {k}" for k, n in top]
        embed = discord.Embed(
            title=f"Top lệnh ({total:,} lượt từ {self.data.get('since', '')})",
            description="\n".join(lines),
            color=DARK,
        )
        await ctx.reply(embed=embed, mention_author=False)

    @cmdstat.command(name="dead")
    async def cmdstat_dead(self, ctx: commands.Context) -> None:
        used_cogs = {k for k, v in self.data.get("cogs", {}).items() if v > 0}
        loaded = sorted(self.bot.cogs.keys())
        unused = [c for c in loaded if c not in used_cogs]
        txt = ", ".join(f"`{c}`" for c in unused) if unused else "Không có cog nào 0 lượt."
        embed = discord.Embed(
            title=f"Cog chưa có lượt dùng ({len(unused)}/{len(loaded)})",
            description=txt[:4000],
            color=DARK,
        )
        await ctx.reply(embed=embed, mention_author=False)

    @cmdstat.command(name="reset")
    async def cmdstat_reset(self, ctx: commands.Context) -> None:
        self.data = {"since": dt.datetime.now(VN_TZ).strftime("%d/%m/%Y"), "cmds": {}, "cogs": {}}
        _save(self.data)
        self._dirty = False
        await ctx.reply("Đã reset thống kê lệnh.", mention_author=False)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(OwnerCmdStat(bot))

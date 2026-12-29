"""
cogs/topweek.py — Xếp hạng chat & voice theo tuần (tự reset mỗi thứ 2 giờ VN).
Data: json/weekly_top.json
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timedelta, timezone

import discord
from discord.ext import commands, tasks

DARK = 0x2B2D31
VN_TZ = timezone(timedelta(hours=7))
TOP_FILE = "json/weekly_top.json"


def _week_key() -> str:
    iso = datetime.now(VN_TZ).isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def _load() -> dict:
    if not os.path.exists(TOP_FILE):
        return {}
    try:
        with open(TOP_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
            return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save(data: dict) -> None:
    os.makedirs("json", exist_ok=True)
    with open(TOP_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _fmt_dur(sec: int) -> str:
    sec = int(sec)
    if sec < 60:
        return f"{sec}s"
    h, rem = divmod(sec, 3600)
    return f"{h}h {rem // 60}m" if h else f"{rem // 60}m"


class TopWeekCog(commands.Cog, name="TopWeek"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.data = _load()
        self.voice_join: dict[tuple[int, int], float] = {}
        self._save_loop.start()

    def cog_unload(self):
        self._save_loop.cancel()
        _save(self.data)

    def _gw(self, gid: int) -> dict:
        wk = _week_key()
        g = self.data.setdefault(str(gid), {"week": wk, "chat": {}, "voice": {}})
        if g.get("week") != wk:
            g["week"], g["chat"], g["voice"] = wk, {}, {}
        return g

    @tasks.loop(minutes=5)
    async def _save_loop(self):
        _save(self.data)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        g = self._gw(message.guild.id)
        uid = str(message.author.id)
        g["chat"][uid] = g["chat"].get(uid, 0) + 1

    @commands.Cog.listener()
    async def on_voice_state_update(self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
        if member.bot or not member.guild:
            return
        key = (member.guild.id, member.id)
        now = time.time()
        if before.channel is None and after.channel is not None:
            self.voice_join[key] = now
        elif before.channel is not None and after.channel is None:
            start = self.voice_join.pop(key, None)
            if start and now > start:
                g = self._gw(member.guild.id)
                uid = str(member.id)
                g["voice"][uid] = g["voice"].get(uid, 0) + int(now - start)

    @commands.command(name="topchat", aliases=["toptuan", "topmsg"])
    @commands.cooldown(1, 10, commands.BucketType.user)
    async def topchat(self, ctx: commands.Context):
        if not ctx.guild:
            return
        g = self._gw(ctx.guild.id)
        rows = sorted(g["chat"].items(), key=lambda x: x[1], reverse=True)[:10]
        if not rows:
            return await ctx.reply("Tuần này chưa có dữ liệu chat.", mention_author=False)
        emb = discord.Embed(
            title=f"Top chat · {g['week']}",
            description="\n".join(f"`{i}.` <@{u}> — **{c}** tin" for i, (u, c) in enumerate(rows, 1)),
            color=DARK,
        )
        emb.set_footer(text="Tự reset mỗi thứ 2")
        await ctx.reply(embed=emb, mention_author=False)

    @commands.command(name="topvoice", aliases=["topvc"])
    @commands.cooldown(1, 10, commands.BucketType.user)
    async def topvoice(self, ctx: commands.Context):
        if not ctx.guild:
            return
        g = self._gw(ctx.guild.id)
        rows = sorted(g["voice"].items(), key=lambda x: x[1], reverse=True)[:10]
        if not rows:
            return await ctx.reply("Tuần này chưa có dữ liệu voice.", mention_author=False)
        emb = discord.Embed(
            title=f"Top voice · {g['week']}",
            description="\n".join(f"`{i}.` <@{u}> — **{_fmt_dur(s)}**" for i, (u, s) in enumerate(rows, 1)),
            color=DARK,
        )
        emb.set_footer(text="Tự reset mỗi thứ 2")
        await ctx.reply(embed=emb, mention_author=False)


async def setup(bot: commands.Bot):
    await bot.add_cog(TopWeekCog(bot))

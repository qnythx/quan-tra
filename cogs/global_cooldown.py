"""
cogs/global_cooldown.py — Cooldown dùng chung + whitelist miễn cooldown (json/cooldown_whitelist.json).
- Owner (1278867909229285448) và người trong whitelist được miễn MỌI cooldown (cả global 3s lẫn @commands.cooldown riêng).
- Kênh #yêu-cầu-nhạc (1567155945577119815) chỉ nhận lệnh MusicCog cho tất cả mọi người.
- Lệnh (chỉ Owner): t!cdwl, t!cdwl add @user, t!cdwl del @user
"""
from __future__ import annotations

import json
import os
import time

import discord
from discord.ext import commands

OWNER_ID = 1278867909229285448
MUSIC_ONLY_CH = 1567155945577119815
DEFAULT_CD = 3.0
WL_FILE = "json/cooldown_whitelist.json"
SKIP_COGS = {"Shell", "FileManager", "GitHubSync", "CDN", "BotAdmin", "TeaCode", "GHAutoBackup"}


def _load_wl() -> set[int]:
    if not os.path.exists(WL_FILE):
        os.makedirs("json", exist_ok=True)
        with open(WL_FILE, "w", encoding="utf-8") as f:
            json.dump([OWNER_ID], f, indent=2)
        return {OWNER_ID}
    try:
        with open(WL_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            ids = {int(x) for x in data} if isinstance(data, list) else set()
            ids.add(OWNER_ID)
            return ids
    except Exception:
        return {OWNER_ID}


def _save_wl(ids: set[int]) -> None:
    os.makedirs("json", exist_ok=True)
    with open(WL_FILE, "w", encoding="utf-8") as f:
        json.dump(sorted(ids), f, indent=2)


class GlobalCooldownCog(commands.Cog, name="GlobalCooldown"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._last_used: dict[tuple[int, str], float] = {}
        self.whitelist = _load_wl()
        bot.add_check(self._check_cd)

    def cog_unload(self):
        self.bot.remove_check(self._check_cd)

    def _is_owner(self, user: discord.abc.User) -> bool:
        return user.id == OWNER_ID or (self.bot.owner_id is not None and user.id == self.bot.owner_id)

    async def _check_cd(self, ctx: commands.Context) -> bool:
        if not ctx.command:
            return True

        # Kênh #yêu-cầu-nhạc: chỉ nhận lệnh MusicCog (chặn cứng cho tất cả)
        if ctx.channel.id == MUSIC_ONLY_CH and ctx.command.cog_name not in ("MusicCog","MusicExtras"):
            return False

        # Owner & whitelist: miễn toàn bộ cooldown (reset luôn @commands.cooldown riêng)
        if self._is_owner(ctx.author) or ctx.author.id in self.whitelist:
            try:
                ctx.command.reset_cooldown(ctx)
            except Exception:
                pass
            return True

        if ctx.command.cog_name in SKIP_COGS:
            return True
        if getattr(ctx.command._buckets, "_cooldown", None) is not None:
            return True

        key = (ctx.author.id, ctx.command.qualified_name)
        now = time.time()
        last = self._last_used.get(key, 0.0)
        rem = DEFAULT_CD - (now - last)
        if rem > 0:
            raise commands.CommandOnCooldown(commands.Cooldown(1, DEFAULT_CD), rem, commands.BucketType.user)
        self._last_used[key] = now
        return True

    @commands.group(name="cdwl", aliases=["antichold", "cooldownwl"], invoke_without_command=True, hidden=True)
    async def cdwl(self, ctx: commands.Context):
        if not self._is_owner(ctx.author):
            return
        lines = [f"<@{uid}> (`{uid}`)" for uid in sorted(self.whitelist)]
        await ctx.reply("Whitelist miễn cooldown:\n" + "\n".join(lines), mention_author=False)

    @cdwl.command(name="add", aliases=["them"])
    async def cdwl_add(self, ctx: commands.Context, member: discord.Member):
        if not self._is_owner(ctx.author):
            return
        self.whitelist.add(member.id)
        _save_wl(self.whitelist)
        await ctx.reply(f"Đã thêm {member.mention} vào whitelist miễn cooldown.", mention_author=False)

    @cdwl.command(name="del", aliases=["xoa", "rm"])
    async def cdwl_del(self, ctx: commands.Context, member: discord.Member):
        if not self._is_owner(ctx.author):
            return
        if member.id == OWNER_ID:
            return await ctx.reply("Không gỡ Owner được.", mention_author=False)
        self.whitelist.discard(member.id)
        _save_wl(self.whitelist)
        await ctx.reply(f"Đã gỡ {member.mention} khỏi whitelist miễn cooldown.", mention_author=False)


async def setup(bot: commands.Bot):
    await bot.add_cog(GlobalCooldownCog(bot))
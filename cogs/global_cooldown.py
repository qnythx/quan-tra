"""
cogs/global_cooldown.py — Gắn cooldown dùng chung cho toàn bộ lệnh cogs/ + trả lời bằng hammertime <t:ts:R>.
- Bỏ qua Owner bot (1278867909229285448).
- Giữ nguyên các lệnh đã tự đặt cooldown riêng.
"""
from __future__ import annotations

import time

from discord.ext import commands

OWNER_ID = 1278867909229285448
DEFAULT_CD = 3.0  # giây
SKIP_COGS = {"Shell", "FileManager", "GitHubSync", "CDN", "BotAdmin", "TeaCode"}


class GlobalCooldownCog(commands.Cog, name="GlobalCooldown"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._last_used: dict[tuple[int, str], float] = {}
        bot.add_check(self._check_cd)

    def cog_unload(self):
        self.bot.remove_check(self._check_cd)

    async def _check_cd(self, ctx: commands.Context) -> bool:
        if not ctx.command:
            return True
        if ctx.channel.id == 1567155945577119815 and ctx.command.cog_name != 'MusicCog':
            if ctx.author.id != OWNER_ID:
                return False
        if ctx.author.id == OWNER_ID or (self.bot.owner_id and ctx.author.id == self.bot.owner_id):
            return True
        if ctx.command.cog_name in SKIP_COGS:
            return True
        # Nếu lệnh đã có cooldown riêng thì để discord.py xử lý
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

    @commands.Cog.listener()
    async def on_command_error(self, ctx: commands.Context, error: commands.CommandError):
        if isinstance(error, commands.CommandOnCooldown):
            ready = int(time.time() + error.retry_after)
            try:
                await ctx.reply(f"Chậm lại chút, thử lại <t:{ready}:R>.", mention_author=False)
            except Exception:
                pass


async def setup(bot: commands.Bot):
    await bot.add_cog(GlobalCooldownCog(bot))

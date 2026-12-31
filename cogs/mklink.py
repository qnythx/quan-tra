"""Tạo link mời nhanh kèm giới hạn lượt dùng & thời gian hết hạn."""
from __future__ import annotations

import re

import discord
from discord.ext import commands


def _parse_dur(raw: str) -> int | None:
    s = raw.strip().lower()
    if s in ("0", "inf", "forever", "vinhvien", "vv"):
        return 0
    m = re.fullmatch(r"(\d+)\s*(s|m|p|h|g|d|n)?", s)
    if not m:
        return None
    val = int(m.group(1))
    unit = m.group(2) or "m"
    mult = {"s": 1, "m": 60, "p": 60, "h": 3600, "g": 3600, "d": 86400, "n": 86400}[unit]
    sec = val * mult
    return min(sec, 604800)  # giới hạn tối đa 7 ngày của Discord


def _fmt_dur(sec: int) -> str:
    if sec == 0:
        return "vĩnh viễn"
    if sec >= 86400 and sec % 86400 == 0:
        return f"{sec // 86400} ngày"
    if sec >= 3600 and sec % 3600 == 0:
        return f"{sec // 3600} giờ"
    if sec >= 60 and sec % 60 == 0:
        return f"{sec // 60} phút"
    return f"{sec} giây"


class MkLinkCog(commands.Cog, name="MkLink"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.command(name="mklink")
    @commands.guild_only()
    @commands.has_permissions(create_instant_invite=True)
    async def mklink(self, ctx: commands.Context, max_uses: int = 1, duration: str = "1h") -> None:
        """Tạo link mời nhanh: t!mklink [số_lượt] [thời_gian] (vd: t!mklink 5 1d)."""
        if max_uses < 0 or max_uses > 100:
            return await ctx.reply("Số lượt hợp lệ: `0` (không giới hạn) đến `100`.", mention_author=False)
        sec = _parse_dur(duration)
        if sec is None:
            return await ctx.reply("Thời gian không hợp lệ. Ví dụ: `30m`, `2h`, `1d`, `0` (vĩnh viễn).", mention_author=False)
        try:
            inv = await ctx.channel.create_invite(
                max_age=sec,
                max_uses=max_uses,
                unique=True,
                reason=f"mklink by {ctx.author} ({ctx.author.id})",
            )
        except discord.Forbidden:
            return await ctx.reply("Bot thiếu quyền tạo link mời ở kênh này.", mention_author=False)
        except Exception as e:
            return await ctx.reply(f"Tạo link lỗi: {e}", mention_author=False)
        uses_txt = "không giới hạn" if max_uses == 0 else f"{max_uses} lượt"
        await ctx.reply(f"{inv.url}\n`{uses_txt}` · hết hạn: `{_fmt_dur(sec)}`", mention_author=False)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(MkLinkCog(bot))

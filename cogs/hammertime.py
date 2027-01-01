"""Đổi ngày giờ VN hoặc khoảng tương đối sang đủ kiểu hammertime Discord."""
from __future__ import annotations

import datetime as dt
import re

import discord
from discord.ext import commands

VN_TZ = dt.timezone(dt.timedelta(hours=7))
DARK = 0x2B2D31
STYLES = [
    ("R", "Tương đối"),
    ("F", "Đầy đủ"),
    ("f", "Ngày + giờ"),
    ("D", "Ngày dài"),
    ("d", "Ngày ngắn"),
    ("T", "Giờ + giây"),
    ("t", "Giờ ngắn"),
]


def _parse_input(raw: str | None) -> int | None:
    now = dt.datetime.now(VN_TZ)
    if not raw or not raw.strip():
        return int(now.timestamp())
    s = raw.strip().lower()

    # Unix timestamp
    if re.fullmatch(r"\d{9,11}", s):
        return int(s)

    # Relative: +2h, +1h30m, -15m, 30p, 2g, 1d
    m_rel = re.fullmatch(r"([+-]?)\s*((?:\d+\s*[smphgdn]\s*)+)", s)
    if m_rel:
        sign = -1 if m_rel.group(1) == "-" else 1
        total = 0
        mult = {"s": 1, "m": 60, "p": 60, "h": 3600, "g": 3600, "d": 86400, "n": 86400}
        for num, unit in re.findall(r"(\d+)\s*([smphgdn])", m_rel.group(2)):
            total += int(num) * mult[unit]
        return int(now.timestamp()) + sign * total

    # Time only: HH:MM or HH:MM:SS
    m_time = re.fullmatch(r"(\d{1,2}):(\d{2})(?::(\d{2}))?", s)
    if m_time:
        hh, mm, ss = int(m_time.group(1)), int(m_time.group(2)), int(m_time.group(3) or 0)
        if 0 <= hh <= 23 and 0 <= mm <= 59 and 0 <= ss <= 59:
            return int(now.replace(hour=hh, minute=mm, second=ss, microsecond=0).timestamp())
        return None

    # Full/short date formats (VN timezone)
    fmts = [
        "%d/%m/%Y %H:%M:%S",
        "%d/%m/%Y %H:%M",
        "%d/%m/%Y",
        "%d-%m-%Y %H:%M",
        "%d-%m-%Y",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
        "%d/%m %H:%M",
        "%d/%m",
    ]
    for fmt in fmts:
        try:
            parsed = dt.datetime.strptime(s, fmt)
            if "%Y" not in fmt:
                parsed = parsed.replace(year=now.year)
            parsed = parsed.replace(tzinfo=VN_TZ)
            return int(parsed.timestamp())
        except ValueError:
            continue
    return None


class HammertimeCog(commands.Cog, name="Hammertime"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.command(name="ht", aliases=["hammertime"])
    async def ts(self, ctx: commands.Context, *, when: str | None = None) -> None:
        """Đổi giờ VN hoặc +2h / 31/12 23:59 sang mã hammertime Discord."""
        unix = _parse_input(when)
        if unix is None:
            return await ctx.reply(
                "Không hiểu định dạng. Ví dụ: `t!ht`, `t!ht +2h`, `t!ht 21:30`, `t!ht 31/12/2026 23:59`, `t!ht 31/12 23:59`.",
                mention_author=False,
            )
        lines = [f"`<t:{unix}:{code}>` → <t:{unix}:{code}> *({label})*" for code, label in STYLES]
        lines.append(f"\nUnix: `{unix}`")
        embed = discord.Embed(title="Hammertime", description="\n".join(lines), color=DARK)
        await ctx.reply(embed=embed, mention_author=False)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(HammertimeCog(bot))
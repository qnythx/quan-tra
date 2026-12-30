"""
cogs/music_extras.py — Tiện ích bổ sung cho nhạc (không đụng cogs/music.py gốc).
- t!np               : thẻ ảnh PNG bài đang phát (nền đen tối giản)
- t!sleep <phút|off> : hẹn giờ ngủ tự rời phòng voice (vd: t!sleep 30, t!sleep 1h, t!sleep off)
"""
from __future__ import annotations

import asyncio
import io
import os
import re

import discord
from discord.ext import commands


def _pick_font(size: int, bold: bool = False):
    from PIL import ImageFont
    paths = (
        [
            "/system/fonts/Roboto-Bold.ttf",
            "/system/fonts/DroidSans-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
        if bold
        else [
            "/system/fonts/Roboto-Regular.ttf",
            "/system/fonts/DroidSans.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for p in paths:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _render_np_card(title: str, subtitle: str, progress: float = 0.35) -> bytes:
    from PIL import Image, ImageDraw

    W, H = 880, 210
    bg = (24, 25, 28)
    card = (36, 38, 43)
    bar_bg = (58, 61, 68)
    fg = (242, 243, 245)
    muted = (158, 164, 174)
    accent = (212, 216, 222)

    im = Image.new("RGB", (W, H), bg)
    dr = ImageDraw.Draw(im)
    dr.rounded_rectangle((16, 16, W - 16, H - 16), radius=18, fill=card)

    f_tag = _pick_font(16, bold=True)
    f_title = _pick_font(28, bold=True)
    f_sub = _pick_font(19, bold=False)

    dr.text((44, 42), "ĐANG PHÁT", font=f_tag, fill=muted)
    dr.text((44, 72), title[:44], font=f_title, fill=fg)
    dr.text((44, 114), subtitle[:62], font=f_sub, fill=muted)

    bx, bw, by, bh = 44, W - 88, 158, 10
    dr.rounded_rectangle((bx, by, bx + bw, by + bh), radius=5, fill=bar_bg)
    fw = max(14, int(bw * max(0.05, min(1.0, progress))))
    dr.rounded_rectangle((bx, by, bx + fw, by + bh), radius=5, fill=accent)

    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def _parse_minutes(raw: str) -> int | None:
    m = re.fullmatch(r"(\d+)\s*([mhMH]?)", raw.strip())
    if not m:
        return None
    n = int(m.group(1))
    u = (m.group(2) or "m").lower()
    mins = n * 60 if u == "h" else n
    return mins if 1 <= mins <= 360 else None


class MusicExtrasCog(commands.Cog, name="MusicExtras"):
    """Dùng chung cog_name='MusicCog' để chạy được ngay trong #yêu-cầu-nhạc."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._sleep_tasks: dict[int, asyncio.Task] = {}

    def cog_unload(self):
        for t in self._sleep_tasks.values():
            if not t.done():
                t.cancel()

    def _current_track_info(self, guild: discord.Guild) -> tuple[str, str]:
        mcog = self.bot.get_cog("MusicCog")
        # Lấy trực tiếp từ music.py nếu có
        for attr in ("current", "now_playing", "queues"):
            obj = getattr(mcog, attr, None)
            if isinstance(obj, dict) and guild.id in obj:
                item = obj[guild.id]
                if isinstance(item, dict):
                    return str(item.get("title") or "Đang phát"), str(item.get("uploader") or item.get("channel") or "")
                if hasattr(item, "title"):
                    return str(getattr(item, "title")), str(getattr(item, "author", ""))
        vc = guild.voice_client
        if vc and vc.is_playing():
            return "Đang phát nhạc", f"Phòng: {vc.channel.name}"
        return "", ""

    @commands.command(name="npcard", aliases=["nowcard", "playingcard"])
    async def np_card(self, ctx: commands.Context):
        """Thẻ ảnh PNG bài đang phát."""
        if not ctx.guild:
            return
        title, sub = self._current_track_info(ctx.guild)
        if not title:
            return await ctx.reply("Hiện không có bài nào đang phát.", mention_author=False)
        vc = ctx.guild.voice_client
        if not sub and vc and vc.channel:
            sub = f"Phòng: {vc.channel.name}"
        png = _render_np_card(title, sub or "Quán Trà Music")
        await ctx.reply(file=discord.File(io.BytesIO(png), filename="nowplaying.png"), mention_author=False)

    @commands.command(name="sleep", aliases=["hengio", "sleeptimer"])
    async def sleep_timer(self, ctx: commands.Context, raw: str = "30"):
        """Hẹn giờ tự rời phòng voice (vd: t!sleep 30, t!sleep 1h, t!sleep off)."""
        if not ctx.guild:
            return
        gid = ctx.guild.id
        if raw.lower() in ("off", "stop", "huy", "cancel"):
            t = self._sleep_tasks.pop(gid, None)
            if t and not t.done():
                t.cancel()
                return await ctx.reply("Đã hủy hẹn giờ ngủ.", mention_author=False)
            return await ctx.reply("Không có hẹn giờ ngủ nào đang chạy.", mention_author=False)

        mins = _parse_minutes(raw)
        if not mins:
            return await ctx.reply("Nhập từ `1`–`360` phút (vd: `t!sleep 30`, `t!sleep 1h`).", mention_author=False)
        vc = ctx.guild.voice_client
        if not vc or not vc.is_connected():
            return await ctx.reply("Bot đang không ở trong phòng voice.", mention_author=False)

        old = self._sleep_tasks.pop(gid, None)
        if old and not old.done():
            old.cancel()

        async def _job():
            try:
                await asyncio.sleep(mins * 60)
                v = ctx.guild.voice_client
                if v and v.is_connected():
                    await v.disconnect()
                    await ctx.send(f"Hết {mins} phút rồi, bot rời voice nhé.")
            except asyncio.CancelledError:
                pass
            finally:
                self._sleep_tasks.pop(gid, None)

        self._sleep_tasks[gid] = self.bot.loop.create_task(_job())
        await ctx.reply(f"Sẽ tự rời voice sau **{mins} phút**. Hủy: `t!sleep off`", mention_author=False)


async def setup(bot: commands.Bot):
    await bot.add_cog(MusicExtrasCog(bot))

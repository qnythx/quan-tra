"""
cogs/topweek.py — Xếp hạng chat & voice theo tuần (tự reset mỗi thứ 2 giờ VN).
- t!topchat / t!topvoice : xuất thẻ ảnh PNG bảng xếp hạng nền đen tối giản
- t!topme                : xem hạng, số tin nhắn & giờ voice của bạn tuần này
- t!topset [#kênh] [role] [tc_top1] : cấu hình tự trao thưởng/role mỗi thứ 2 (Admin)
Data: json/weekly_top.json
"""
from __future__ import annotations

import io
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


def _pick_font(size: int, bold: bool = False):
    from PIL import ImageFont
    paths = (
        [
            "/system/fonts/Roboto-Bold.ttf",
            "/system/fonts/DroidSans-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/data/data/com.termux/files/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
        ]
        if bold
        else [
            "/system/fonts/Roboto-Regular.ttf",
            "/system/fonts/DroidSans.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/data/data/com.termux/files/usr/share/fonts/TTF/DejaVuSans.ttf",
        ]
    )
    for p in paths:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _render_top_card(title: str, subtitle: str, rows: list[tuple[str, int, str]]) -> bytes:
    """rows: [(display_name, numeric_value, formatted_value), ...]"""
    from PIL import Image, ImageDraw

    W = 920
    row_h = 54
    H = max(240, 140 + len(rows) * row_h + 24)
    bg = (24, 25, 28)
    card = (36, 38, 43)
    bar_bg = (58, 61, 68)
    fg = (242, 243, 245)
    muted = (158, 164, 174)
    accent = (212, 216, 222)

    im = Image.new("RGB", (W, H), bg)
    dr = ImageDraw.Draw(im)
    dr.rounded_rectangle((20, 20, W - 20, H - 20), radius=18, fill=card)

    f_title = _pick_font(28, bold=True)
    f_sub = _pick_font(17, bold=False)
    f_rank = _pick_font(20, bold=True)
    f_name = _pick_font(20, bold=False)
    f_val = _pick_font(19, bold=True)

    dr.text((48, 44), title, font=f_title, fill=fg)
    dr.text((48, 82), subtitle, font=f_sub, fill=muted)

    max_v = max((v for _, v, _ in rows), default=1) or 1
    y = 124
    bar_x = 48
    bar_w = W - 96
    for idx, (name, val, val_txt) in enumerate(rows, 1):
        nm = name[:28]
        dr.text((bar_x, y), f"#{idx}", font=f_rank, fill=fg if idx <= 3 else muted)
        dr.text((bar_x + 52, y), nm, font=f_name, fill=fg)
        dr.text((W - 48 - len(val_txt) * 10, y), val_txt, font=f_val, fill=fg)
        by = y + 30
        dr.rounded_rectangle((bar_x, by, bar_x + bar_w, by + 10), radius=5, fill=bar_bg)
        fw = max(10, int(bar_w * (val / max_v)))
        dr.rounded_rectangle((bar_x, by, bar_x + fw, by + 10), radius=5, fill=accent if idx <= 3 else muted)
        y += row_h

    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    return buf.getvalue()


class TopWeekCog(commands.Cog, name="TopWeek"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.data = _load()
        self.voice_join: dict[tuple[int, int], float] = {}
        self._save_loop.start()

    def cog_unload(self):
        self._save_loop.cancel()
        _save(self.data)

    def _try_add_tc(self, uid: int, amount: int) -> bool:
        if amount <= 0:
            return False
        eco = self.bot.get_cog("Economy") or self.bot.get_cog("EconomyCog") or self.bot.get_cog("economy")
        if eco is None:
            return False
        for fn in ("add_balance", "add_money", "add_cash"):
            if hasattr(eco, fn):
                try:
                    getattr(eco, fn)(uid, amount)
                    return True
                except Exception:
                    pass
        return False

    def _gw(self, gid: int) -> dict:
        wk = _week_key()
        g = self.data.setdefault(str(gid), {"week": wk, "chat": {}, "voice": {}, "cfg": {}})
        g.setdefault("cfg", {})
        if g.get("week") != wk:
            old_wk = g.get("week")
            old_chat = dict(g.get("chat", {}))
            old_voice = dict(g.get("voice", {}))
            g["week"], g["chat"], g["voice"] = wk, {}, {}
            if old_chat or old_voice:
                self.bot.loop.create_task(self._on_week_reset(gid, old_wk, old_chat, old_voice, dict(g["cfg"])))
        return g

    async def _on_week_reset(self, gid: int, old_wk: str, chat: dict, voice: dict, cfg: dict):
        guild = self.bot.get_guild(gid)
        ch_id = cfg.get("channel_id")
        role_id = cfg.get("role_id")
        tc_top1 = int(cfg.get("tc_top1") or 0)

        top_chat = sorted(chat.items(), key=lambda x: x[1], reverse=True)[:3]
        top_voice = sorted(voice.items(), key=lambda x: x[1], reverse=True)[:3]

        # Thưởng TC cho Top 1-3 chat
        rewards = [tc_top1, tc_top1 // 2, tc_top1 // 3] if tc_top1 > 0 else []
        for i, (uid, _) in enumerate(top_chat):
            if i < len(rewards) and rewards[i] > 0:
                self._try_add_tc(int(uid), rewards[i])

        # Trao role cho Top 1 chat tuần trước
        if guild and role_id and top_chat:
            role = guild.get_role(int(role_id))
            if role:
                for m in list(role.members):
                    try:
                        await m.remove_roles(role, reason="Reset top tuần")
                    except Exception:
                        pass
                winner = guild.get_member(int(top_chat[0][0]))
                if winner:
                    try:
                        await winner.add_roles(role, reason=f"Top 1 tuần {old_wk}")
                    except Exception:
                        pass

        if ch_id:
            ch = self.bot.get_channel(int(ch_id))
            if ch:
                lines = [f"**Tổng kết tuần {old_wk}**"]
                if top_chat:
                    lines.append("Chat: " + " · ".join(f"#{i} <@{u}> (`{c}`)" for i, (u, c) in enumerate(top_chat, 1)))
                if top_voice:
                    lines.append("Voice: " + " · ".join(f"#{i} <@{u}> (`{_fmt_dur(s)}`)" for i, (u, s) in enumerate(top_voice, 1)))
                if tc_top1 > 0 and top_chat:
                    lines.append(f"Thưởng TC Top 1/2/3: `{rewards[0]}` / `{rewards[1]}` / `{rewards[2]}` TC")
                try:
                    await ch.send(embed=discord.Embed(description="\n".join(lines), color=DARK))
                except Exception:
                    pass

    @tasks.loop(minutes=5)
    async def _save_loop(self):
        # Kiểm tra sang tuần mới cho cả server ít chat
        for gid_s in list(self.data.keys()):
            try:
                self._gw(int(gid_s))
            except Exception:
                pass
        _save(self.data)

    @_save_loop.before_loop
    async def _before_save(self):
        await self.bot.wait_until_ready()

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

    def _name_of(self, guild: discord.Guild, uid: str) -> str:
        m = guild.get_member(int(uid))
        return m.display_name if m else f"User {uid[-4:]}"

    @commands.command(name="topchat", aliases=["toptuan", "topmsg"])
    @commands.cooldown(1, 10, commands.BucketType.user)
    async def topchat(self, ctx: commands.Context):
        if not ctx.guild:
            return
        g = self._gw(ctx.guild.id)
        raw = sorted(g["chat"].items(), key=lambda x: x[1], reverse=True)[:10]
        if not raw:
            return await ctx.reply("Tuần này chưa có dữ liệu chat.", mention_author=False)
        rows = [(self._name_of(ctx.guild, u), int(c), f"{c} tin") for u, c in raw]
        png = _render_top_card("TOP CHAT TUẦN", f"Tuần {g['week']} · Tự reset mỗi thứ 2", rows)
        await ctx.reply(file=discord.File(io.BytesIO(png), filename="top_chat.png"), mention_author=False)

    @commands.command(name="topvoice", aliases=["topvc"])
    @commands.cooldown(1, 10, commands.BucketType.user)
    async def topvoice(self, ctx: commands.Context):
        if not ctx.guild:
            return
        g = self._gw(ctx.guild.id)
        raw = sorted(g["voice"].items(), key=lambda x: x[1], reverse=True)[:10]
        if not raw:
            return await ctx.reply("Tuần này chưa có dữ liệu voice.", mention_author=False)
        rows = [(self._name_of(ctx.guild, u), int(s), _fmt_dur(s)) for u, s in raw]
        png = _render_top_card("TOP VOICE TUẦN", f"Tuần {g['week']} · Tự reset mỗi thứ 2", rows)
        await ctx.reply(file=discord.File(io.BytesIO(png), filename="top_voice.png"), mention_author=False)

    @commands.command(name="topme", aliases=["ranktuan"])
    @commands.cooldown(1, 5, commands.BucketType.user)
    async def topme(self, ctx: commands.Context):
        if not ctx.guild:
            return
        g = self._gw(ctx.guild.id)
        uid = str(ctx.author.id)
        chat_sorted = sorted(g["chat"].items(), key=lambda x: x[1], reverse=True)
        voice_sorted = sorted(g["voice"].items(), key=lambda x: x[1], reverse=True)
        c_rank = next((i for i, (u, _) in enumerate(chat_sorted, 1) if u == uid), None)
        v_rank = next((i for i, (u, _) in enumerate(voice_sorted, 1) if u == uid), None)
        c_val = g["chat"].get(uid, 0)
        v_val = g["voice"].get(uid, 0)
        emb = discord.Embed(
            title=f"Thống kê tuần {g['week']}",
            description=(
                f"Chat: **{c_val}** tin" + (f" (hạng #{c_rank})" if c_rank else "") + "\n"
                f"Voice: **{_fmt_dur(v_val)}**" + (f" (hạng #{v_rank})" if v_rank else "")
            ),
            color=DARK,
        )
        await ctx.reply(embed=emb, mention_author=False)

    @commands.command(name="topset")
    @commands.has_permissions(manage_guild=True)
    async def topset(self, ctx: commands.Context, channel: discord.TextChannel | None = None, role: discord.Role | None = None, tc_top1: int = 0):
        """Đặt kênh tổng kết, role Top 1 và thưởng TC mỗi thứ 2."""
        if not ctx.guild:
            return
        g = self._gw(ctx.guild.id)
        cfg = g.setdefault("cfg", {})
        if channel:
            cfg["channel_id"] = channel.id
        if role:
            cfg["role_id"] = role.id
        if tc_top1 >= 0:
            cfg["tc_top1"] = min(tc_top1, 100000)
        _save(self.data)
        ch_txt = f"<#{cfg['channel_id']}>" if cfg.get("channel_id") else "chưa"
        role_txt = f"<@&{cfg['role_id']}>" if cfg.get("role_id") else "chưa"
        await ctx.reply(
            f"Đã lưu · Kênh: {ch_txt} · Role Top 1: {role_txt} · Thưởng Top 1: `{cfg.get('tc_top1', 0)}` TC",
            mention_author=False,
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(TopWeekCog(bot))

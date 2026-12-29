"""
cogs/birthday.py — Lưu & tự nhắc sinh nhật bạn bè theo giờ VN (UTC+7).
Data: json/birthdays.json

Lệnh:
- t!sn                       : xem sinh nhật sắp tới
- t!sn add <dd/mm[/yyyy]> [@ai] [ghi chú] : thêm/cập nhật sinh nhật
- t!sn del [@ai]             : xóa sinh nhật
- t!sn kenh [#kênh]          : đặt kênh tự chúc mừng (Admin/Owner)
- t!sn test [@ai]            : gửi thử tin chúc mừng (Admin/Owner)
"""
from __future__ import annotations

import calendar
import json
import os
import re
from datetime import datetime, timedelta, timezone

import discord
from discord.ext import commands, tasks

DATA_FILE = "json/birthdays.json"
DARK_COLOR = 0x2B2D31
VN_TZ = timezone(timedelta(hours=7))


def _load() -> dict:
    if not os.path.exists(DATA_FILE):
        return {}
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save(data: dict) -> None:
    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _parse_date(raw: str) -> tuple[int, int, int | None] | None:
    m = re.fullmatch(r"(\d{1,2})[/\-](\d{1,2})(?:[/\-](\d{4}))?", raw.strip())
    if not m:
        return None
    d, mo, y_s = int(m.group(1)), int(m.group(2)), m.group(3)
    y = int(y_s) if y_s else None
    if not (1 <= mo <= 12):
        return None
    max_d = calendar.monthrange(y if y else 2024, mo)[1]
    if not (1 <= d <= max_d):
        return None
    if y is not None and not (1920 <= y <= datetime.now(VN_TZ).year):
        return None
    return d, mo, y


def _days_until(day: int, month: int, now: datetime) -> int:
    year = now.year
    for _ in range(2):
        target_day = day
        if month == 2 and day == 29 and not calendar.isleap(year):
            target_day = 28
        try:
            target = datetime(year, month, target_day, tzinfo=VN_TZ).date()
        except ValueError:
            year += 1
            continue
        diff = (target - now.date()).days
        if diff >= 0:
            return diff
        year += 1
    return 365


class BirthdayCog(commands.Cog, name="Birthday"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.data = _load()
        self.wish_loop.start()

    def cog_unload(self):
        self.wish_loop.cancel()

    def _guild_cfg(self, guild_id: int) -> dict:
        gid = str(guild_id)
        if gid not in self.data or not isinstance(self.data[gid], dict):
            self.data[gid] = {"channel_id": None, "users": {}}
        self.data[gid].setdefault("channel_id", None)
        self.data[gid].setdefault("users", {})
        return self.data[gid]

    def _format_wish(self, member_mention: str, info: dict, year_now: int) -> str:
        birth_year = info.get("year")
        age_txt = f" ({year_now - birth_year} tuổi)" if isinstance(birth_year, int) else ""
        note = (info.get("note") or "").strip()
        msg = f"Chúc mừng sinh nhật {member_mention}{age_txt}!"
        if note:
            msg += f"\n{note}"
        return msg

    @tasks.loop(minutes=30)
    async def wish_loop(self):
        now = datetime.now(VN_TZ)
        year_s = str(now.year)
        changed = False

        for gid_s, gcfg in list(self.data.items()):
            if not isinstance(gcfg, dict):
                continue
            ch_id = gcfg.get("channel_id")
            if not ch_id:
                continue
            ch = self.bot.get_channel(int(ch_id))
            if ch is None:
                continue

            users = gcfg.get("users", {})
            for uid_s, info in list(users.items()):
                if info.get("last_wished") == year_s:
                    continue
                d, mo = int(info.get("day", 0)), int(info.get("month", 0))
                match = (mo == now.month and d == now.day) or (
                    mo == 2 and d == 29 and not calendar.isleap(now.year) and now.month == 2 and now.day == 28
                )
                if not match:
                    continue
                try:
                    await ch.send(self._format_wish(f"<@{uid_s}>", info, now.year))
                    info["last_wished"] = year_s
                    changed = True
                except Exception:
                    pass

        if changed:
            _save(self.data)

    @wish_loop.before_loop
    async def before_wish_loop(self):
        await self.bot.wait_until_ready()

    @commands.group(name="sinhnhat", aliases=["sn", "bday", "birthday"], invoke_without_command=True)
    async def sinhnhat(self, ctx: commands.Context):
        if not ctx.guild:
            return await ctx.reply("Dùng trong server nhé.", mention_author=False)
        gcfg = self._guild_cfg(ctx.guild.id)
        users = gcfg["users"]
        if not users:
            return await ctx.reply(
                "Chưa có ai lưu sinh nhật.\nThêm bằng: `t!sn add 25/12 @bạn` hoặc `t!sn add 25/12`",
                mention_author=False,
            )

        now = datetime.now(VN_TZ)
        items = []
        for uid_s, info in users.items():
            d, mo = int(info["day"]), int(info["month"])
            left = _days_until(d, mo, now)
            items.append((left, uid_s, info))
        items.sort(key=lambda x: x[0])

        lines = []
        for left, uid_s, info in items[:20]:
            d, mo, y = info["day"], info["month"], info.get("year")
            date_s = f"{d:02d}/{mo:02d}/{y}" if y else f"{d:02d}/{mo:02d}"
            when = "hôm nay" if left == 0 else f"còn {left} ngày"
            note = f" — {info['note']}" if info.get("note") else ""
            lines.append(f"`{date_s}` · <@{uid_s}> ({when}){note}")

        ch_txt = f"<#{gcfg['channel_id']}>" if gcfg.get("channel_id") else "chưa đặt (`t!sn kenh #kênh`)"
        emb = discord.Embed(
            title="Sinh nhật sắp tới",
            description="\n".join(lines),
            color=DARK_COLOR,
        )
        emb.set_footer(text=f"Kênh chúc: {ch_txt}")
        await ctx.reply(embed=emb, mention_author=False)

    @sinhnhat.command(name="add", aliases=["them", "set"])
    async def sn_add(self, ctx: commands.Context, date_str: str, member: discord.Member | None = None, *, note: str = ""):
        if not ctx.guild:
            return await ctx.reply("Dùng trong server nhé.", mention_author=False)
        parsed = _parse_date(date_str)
        if not parsed:
            return await ctx.reply(
                "Ngày chưa đúng định dạng. Ví dụ: `t!sn add 25/12` hoặc `t!sn add 25/12/2012 @bạn`",
                mention_author=False,
            )
        target = member or ctx.author
        d, mo, y = parsed
        gcfg = self._guild_cfg(ctx.guild.id)
        gcfg["users"][str(target.id)] = {
            "day": d,
            "month": mo,
            "year": y,
            "note": note.strip()[:200],
            "last_wished": "",
        }
        _save(self.data)
        date_out = f"{d:02d}/{mo:02d}/{y}" if y else f"{d:02d}/{mo:02d}"
        await ctx.reply(f"Đã lưu sinh nhật {target.mention}: `{date_out}`", mention_author=False)

    @sinhnhat.command(name="del", aliases=["xoa", "rm", "remove"])
    async def sn_del(self, ctx: commands.Context, member: discord.Member | None = None):
        if not ctx.guild:
            return await ctx.reply("Dùng trong server nhé.", mention_author=False)
        target = member or ctx.author
        is_admin = ctx.author.guild_permissions.manage_guild or await ctx.bot.is_owner(ctx.author)
        if target.id != ctx.author.id and not is_admin:
            return await ctx.reply("Chỉ tự xóa của mình hoặc Admin mới xóa được của người khác.", mention_author=False)
        gcfg = self._guild_cfg(ctx.guild.id)
        if str(target.id) not in gcfg["users"]:
            return await ctx.reply(f"Chưa có sinh nhật của {target.mention}.", mention_author=False)
        gcfg["users"].pop(str(target.id), None)
        _save(self.data)
        await ctx.reply(f"Đã xóa sinh nhật của {target.mention}.", mention_author=False)

    @sinhnhat.command(name="kenh", aliases=["channel", "setchannel"])
    async def sn_channel(self, ctx: commands.Context, channel: discord.TextChannel | None = None):
        if not ctx.guild:
            return await ctx.reply("Dùng trong server nhé.", mention_author=False)
        if not (ctx.author.guild_permissions.manage_guild or await ctx.bot.is_owner(ctx.author)):
            return await ctx.reply("Cần quyền Quản lý server hoặc Owner.", mention_author=False)
        target = channel or ctx.channel
        gcfg = self._guild_cfg(ctx.guild.id)
        gcfg["channel_id"] = target.id
        _save(self.data)
        await ctx.reply(f"Sẽ chúc mừng sinh nhật ở {target.mention}.", mention_author=False)

    @sinhnhat.command(name="test")
    async def sn_test(self, ctx: commands.Context, member: discord.Member | None = None):
        if not ctx.guild:
            return await ctx.reply("Dùng trong server nhé.", mention_author=False)
        if not (ctx.author.guild_permissions.manage_guild or await ctx.bot.is_owner(ctx.author)):
            return await ctx.reply("Cần quyền Quản lý server hoặc Owner.", mention_author=False)
        target = member or ctx.author
        gcfg = self._guild_cfg(ctx.guild.id)
        info = gcfg["users"].get(str(target.id), {"note": ""})
        now = datetime.now(VN_TZ)
        await ctx.send(self._format_wish(target.mention, info, now.year))


async def setup(bot: commands.Bot):
    await bot.add_cog(BirthdayCog(bot))
"""
cogs/giveaway.py — Giveaway bằng nút bấm + chống acc clone cho Admin tự check.
Data: json/giveaways.json
"""
from __future__ import annotations

import json
import os
import random
import re
import time
import uuid
from datetime import datetime, timezone

import discord
from discord.ext import commands, tasks

DARK = 0x2B2D31
GW_FILE = "json/giveaways.json"
OWNER_ID = 1278867909229285448


def _load() -> dict:
    if not os.path.exists(GW_FILE):
        return {}
    try:
        with open(GW_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
            return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save(data: dict) -> None:
    os.makedirs("json", exist_ok=True)
    with open(GW_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _parse_dur(raw: str) -> int | None:
    m = re.fullmatch(r"(\d+)\s*([smhdSMHD]?)", raw.strip())
    if not m:
        return None
    sec = int(m.group(1)) * {"s": 1, "m": 60, "h": 3600, "d": 86400}[(m.group(2) or "m").lower()]
    return sec if 10 <= sec <= 30 * 86400 else None


def _clone_flags(member: discord.Member, now_utc: datetime) -> list[str]:
    flags = []
    acc_days = (now_utc - member.created_at).total_seconds() / 86400
    if acc_days < 7:
        flags.append(f"acc {int(acc_days)}d")
    if member.joined_at:
        join_h = (now_utc - member.joined_at).total_seconds() / 3600
        if join_h < 24:
            flags.append(f"mới vào {int(join_h)}h")
    if member.avatar is None:
        flags.append("không avatar")
    return flags


class GiveawayView(discord.ui.View):
    def __init__(self, cog: "GiveawayCog"):
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(label="Tham gia", style=discord.ButtonStyle.secondary, custom_id="qt_gw:join")
    async def join_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        gw = self.cog._find_by_msg(interaction.message.id)
        if not gw or gw.get("ended"):
            return await interaction.response.send_message("Giveaway này đã kết thúc.", ephemeral=True)
        uid = str(interaction.user.id)
        entries = gw.setdefault("entries", [])
        if uid in gw.get("banned", []):
            return await interaction.response.send_message("Bạn đã bị Admin loại khỏi giveaway này.", ephemeral=True)
        if uid in entries:
            entries.remove(uid)
            _save(self.cog.gws)
            await self.cog._refresh(interaction.message, gw)
            return await interaction.response.send_message("Đã rút khỏi giveaway.", ephemeral=True)
        entries.append(uid)
        if isinstance(interaction.user, discord.Member):
            flags = _clone_flags(interaction.user, datetime.now(timezone.utc))
            if flags:
                gw.setdefault("suspects", {})[uid] = ", ".join(flags)
            else:
                gw.get("suspects", {}).pop(uid, None)
        _save(self.cog.gws)
        await self.cog._refresh(interaction.message, gw)
        await interaction.response.send_message("Đã tham gia giveaway.", ephemeral=True)

    @discord.ui.button(label="Check clone (Admin)", style=discord.ButtonStyle.danger, custom_id="qt_gw:check")
    async def check_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.user.guild_permissions.manage_guild and interaction.user.id != OWNER_ID:
            return await interaction.response.send_message("Chỉ Admin mới xem được.", ephemeral=True)
        gw = self.cog._find_by_msg(interaction.message.id)
        if not gw:
            return await interaction.response.send_message("Không tìm thấy dữ liệu.", ephemeral=True)
        suspects = gw.get("suspects", {})
        if not suspects:
            return await interaction.response.send_message(
                f"Tổng {len(gw.get('entries', []))} người — chưa có acc nào bị gắn cờ.",
                ephemeral=True,
            )
        lines = [f"<@{uid}> (`{uid}`) — {reason}" for uid, reason in list(suspects.items())[:25]]
        await interaction.response.send_message(
            (f"Nghi clone ({len(suspects)}/{len(gw.get('entries', []))}):\n" + "\n".join(lines) + f"\n\nLoại: `t!gw kick {gw['id']} @user`")[:1950],
            ephemeral=True,
        )


class GiveawayCog(commands.Cog, name="Giveaway"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.gws = _load()
        self._loop.start()
        try:
            bot.add_view(GiveawayView(self))
        except Exception:
            pass

    def cog_unload(self):
        self._loop.cancel()

    def _find_by_msg(self, msg_id: int) -> dict | None:
        return next((gw for gw in self.gws.values() if gw.get("message_id") == msg_id), None)

    async def _refresh(self, message: discord.Message, gw: dict):
        end_ts = int(gw["end_at"])
        sn = len(gw.get("suspects", {}))
        emb = discord.Embed(
            title=gw["prize"],
            description=(
                f"Kết thúc: <t:{end_ts}:R> (<t:{end_ts}:t>)\n"
                f"Số giải: **{gw['winners']}** · Tham gia: **{len(gw.get('entries', []))}**"
                + (f"\nNghi clone: **{sn}** (Admin bấm kiểm tra)" if sn else "")
            ),
            color=DARK,
        )
        emb.set_footer(text=f"ID: {gw['id']} · Tạo bởi {gw.get('host_name', 'Admin')}")
        try:
            await message.edit(embed=emb)
        except Exception:
            pass

    async def _end(self, gw: dict):
        gw["ended"] = True
        ch = self.bot.get_channel(int(gw["channel_id"]))
        entries = [u for u in gw.get("entries", []) if u not in gw.get("banned", [])]
        k = min(int(gw.get("winners", 1)), len(entries))
        winners = random.sample(entries, k) if k > 0 else []
        _save(self.gws)
        if not ch:
            return
        try:
            msg = await ch.fetch_message(int(gw["message_id"]))
            win_txt = ", ".join(f"<@{u}>" for u in winners) if winners else "Không có người tham gia."
            emb = discord.Embed(title=f"Đã kết thúc · {gw['prize']}", description=f"Trúng: {win_txt}\nTham gia: **{len(entries)}**", color=DARK)
            emb.set_footer(text=f"ID: {gw['id']}")
            await msg.edit(embed=emb, view=None)
            await ch.send(f"Chúc mừng {win_txt} trúng **{gw['prize']}**!" if winners else f"Giveaway **{gw['prize']}** kết thúc, không có ai tham gia.")
        except Exception:
            pass

    @tasks.loop(seconds=30)
    async def _loop(self):
        now = time.time()
        for gw in list(self.gws.values()):
            if not gw.get("ended") and now >= float(gw.get("end_at", 0)):
                await self._end(gw)

    @_loop.before_loop
    async def _before(self):
        await self.bot.wait_until_ready()

    @commands.group(name="giveaway", aliases=["gw"], invoke_without_command=True)
    async def gw_group(self, ctx: commands.Context):
        await ctx.reply("`t!gw start <thời gian> <số giải> <quà>` · `t!gw kick <id> @user` · `t!gw end <id>` · `t!gw reroll <id>`", mention_author=False)

    @gw_group.command(name="start", aliases=["tao", "create"])
    @commands.has_permissions(manage_guild=True)
    async def gw_start(self, ctx: commands.Context, duration: str, winners: int, *, prize: str):
        sec = _parse_dur(duration)
        if not sec:
            return await ctx.reply("Thời gian 10s–30d (vd: `30m`, `2h`, `1d`).", mention_author=False)
        if not (1 <= winners <= 20):
            return await ctx.reply("Số giải 1–20.", mention_author=False)
        gw_id = uuid.uuid4().hex[:6]
        end_at = int(time.time()) + sec
        emb = discord.Embed(title=prize[:150], description=f"Kết thúc: <t:{end_at}:R> (<t:{end_at}:t>)\nSố giải: **{winners}** · Tham gia: **0**", color=DARK)
        emb.set_footer(text=f"ID: {gw_id} · Tạo bởi {ctx.author.display_name}")
        msg = await ctx.send(embed=emb, view=GiveawayView(self))
        self.gws[gw_id] = {
            "id": gw_id, "guild_id": ctx.guild.id, "channel_id": ctx.channel.id, "message_id": msg.id,
            "prize": prize[:150], "winners": winners, "end_at": end_at, "host_name": ctx.author.display_name,
            "entries": [], "suspects": {}, "banned": [], "ended": False,
        }
        _save(self.gws)

    @gw_group.command(name="kick", aliases=["loai", "ban"])
    @commands.has_permissions(manage_guild=True)
    async def gw_kick(self, ctx: commands.Context, gw_id: str, member: discord.Member):
        gw = self.gws.get(gw_id)
        if not gw:
            return await ctx.reply("Không tìm thấy giveaway.", mention_author=False)
        uid = str(member.id)
        if uid not in gw.setdefault("banned", []):
            gw["banned"].append(uid)
        if uid in gw.get("entries", []):
            gw["entries"].remove(uid)
        gw.get("suspects", {}).pop(uid, None)
        _save(self.gws)
        ch = self.bot.get_channel(int(gw["channel_id"]))
        if ch:
            try:
                await self._refresh(await ch.fetch_message(int(gw["message_id"])), gw)
            except Exception:
                pass
        await ctx.reply(f"Đã loại {member.mention} khỏi `{gw_id}`.", mention_author=False)

    @gw_group.command(name="end", aliases=["ketthuc"])
    @commands.has_permissions(manage_guild=True)
    async def gw_end(self, ctx: commands.Context, gw_id: str):
        gw = self.gws.get(gw_id)
        if not gw or gw.get("ended"):
            return await ctx.reply("Không tìm thấy giveaway đang chạy.", mention_author=False)
        await self._end(gw)
        await ctx.reply(f"Đã kết thúc `{gw_id}`.", mention_author=False)

    @gw_group.command(name="reroll")
    @commands.has_permissions(manage_guild=True)
    async def gw_reroll(self, ctx: commands.Context, gw_id: str):
        gw = self.gws.get(gw_id)
        if not gw:
            return await ctx.reply("Không tìm thấy giveaway.", mention_author=False)
        pool = [u for u in gw.get("entries", []) if u not in gw.get("banned", [])]
        if not pool:
            return await ctx.reply("Không có người hợp lệ.", mention_author=False)
        await ctx.send(f"Reroll **{gw['prize']}**: chúc mừng <@{random.choice(pool)}>!")


async def setup(bot: commands.Bot):
    await bot.add_cog(GiveawayCog(bot))

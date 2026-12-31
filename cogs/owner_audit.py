"""Cảnh báo khi bot vào/rời server hoặc biến động TC bất thường (chỉ Owner)."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import discord
from discord.ext import commands, tasks

OWNER_ID = 1278867909229285448
DEFAULT_LOG_CH = 1557413451469422612
DEFAULT_TC_THRESHOLD = 100_000
VN_TZ = dt.timezone(dt.timedelta(hours=7))
CFG_PATH = Path(__file__).resolve().parent.parent / "json" / "owner_audit.json"
DARK = 0x2B2D31


def _load_cfg() -> dict:
    d = {"log_ch": DEFAULT_LOG_CH, "threshold": DEFAULT_TC_THRESHOLD, "enabled": True}
    try:
        if CFG_PATH.exists():
            x = json.loads(CFG_PATH.read_text(encoding="utf-8"))
            if isinstance(x, dict):
                d.update(x)
    except Exception:
        pass
    return d


def _save_cfg(cfg: dict) -> None:
    CFG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CFG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def _fmt(n: int) -> str:
    return f"{int(n):,}".replace(",", ".")


class OwnerAudit(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.cfg = _load_cfg()
        self._eco_snap: dict[str, int] | None = None
        self._eco_watch.start()

    def cog_unload(self) -> None:
        self._eco_watch.cancel()

    async def cog_check(self, ctx: commands.Context) -> bool:
        return ctx.author.id == OWNER_ID or await self.bot.is_owner(ctx.author)

    def _log_channel(self) -> discord.TextChannel | None:
        cid = self.cfg.get("log_ch") or DEFAULT_LOG_CH
        ch = self.bot.get_channel(int(cid))
        return ch if isinstance(ch, discord.TextChannel) else None

    async def _send_log(self, title: str, desc: str) -> bool:
        if not self.cfg.get("enabled", True):
            return False
        ch = self._log_channel()
        if not ch:
            return False
        embed = discord.Embed(title=title, description=desc[:4000], color=DARK)
        embed.set_footer(text=dt.datetime.now(VN_TZ).strftime("%d/%m/%Y %H:%M:%S"))
        try:
            await ch.send(embed=embed)
            return True
        except Exception:
            return False

    @commands.Cog.listener()
    async def on_guild_join(self, guild: discord.Guild) -> None:
        owner_txt = f"<@{guild.owner_id}> (`{guild.owner_id}`)" if guild.owner_id else "không rõ"
        desc = (
            f"Server: **{guild.name}** (`{guild.id}`)\n"
            f"Thành viên: **{guild.member_count or 0}** · Owner: {owner_txt}\n"
            f"Tổng server hiện tại: **{len(self.bot.guilds)}**"
        )
        await self._send_log("Bot vừa vào server mới", desc)

    @commands.Cog.listener()
    async def on_guild_remove(self, guild: discord.Guild) -> None:
        desc = (
            f"Server: **{guild.name}** (`{guild.id}`)\n"
            f"Thành viên: **{guild.member_count or 0}**\n"
            f"Tổng server còn lại: **{len(self.bot.guilds)}**"
        )
        await self._send_log("Bot vừa rời/bị kick khỏi server", desc)

    @tasks.loop(minutes=2)
    async def _eco_watch(self) -> None:
        eco = getattr(self.bot, "economy", None)
        if not isinstance(eco, dict):
            return
        cur = {}
        for k, v in eco.items():
            try:
                cur[str(k)] = int(v)
            except Exception:
                continue
        if self._eco_snap is None:
            self._eco_snap = cur
            return
        thr = int(self.cfg.get("threshold", DEFAULT_TC_THRESHOLD))
        alerts = []
        for uid, new_v in cur.items():
            old_v = self._eco_snap.get(uid, new_v)
            diff = new_v - old_v
            if abs(diff) >= thr:
                sign = "+" if diff > 0 else ""
                alerts.append(f"<@{uid}> (`{uid}`): **{sign}{_fmt(diff)} TC** ({_fmt(old_v)} → {_fmt(new_v)})")
        self._eco_snap = cur
        if alerts:
            await self._send_log(
                f"Biến động TC lớn (≥ {_fmt(thr)})",
                "\n".join(alerts[:15]),
            )

    @_eco_watch.before_loop
    async def _before_eco(self) -> None:
        await self.bot.wait_until_ready()

    @commands.group(name="oaudit", invoke_without_command=True)
    async def oaudit(self, ctx: commands.Context) -> None:
        """(Owner) Xem trạng thái kênh log server & biến động TC."""
        cid = self.cfg.get("log_ch") or DEFAULT_LOG_CH
        lines = [
            f"Kênh log: <#{cid}> (`{cid}`)",
            f"Trạng thái: **{'bật' if self.cfg.get('enabled', True) else 'tắt'}**",
            f"Ngưỡng cảnh báo TC: **{_fmt(int(self.cfg.get('threshold', DEFAULT_TC_THRESHOLD)))} TC** / 2 phút",
        ]
        embed = discord.Embed(title="Owner Audit", description="\n".join(lines), color=DARK)
        await ctx.reply(embed=embed, mention_author=False)

    @oaudit.command(name="set")
    async def oaudit_set(self, ctx: commands.Context, channel: discord.TextChannel | None = None) -> None:
        """(Owner) Đặt kênh nhận log audit."""
        target = channel or ctx.channel
        self.cfg["log_ch"] = target.id
        _save_cfg(self.cfg)
        await ctx.reply(f"Đã đặt kênh log audit: {target.mention}.", mention_author=False)

    @oaudit.command(name="threshold")
    async def oaudit_thr(self, ctx: commands.Context, amount: int) -> None:
        """(Owner) Đặt ngưỡng cảnh báo biến động TC."""
        if amount < 1000:
            return await ctx.reply("Ngưỡng tối thiểu là 1.000 TC.", mention_author=False)
        self.cfg["threshold"] = amount
        _save_cfg(self.cfg)
        await ctx.reply(f"Đã đặt ngưỡng cảnh báo: **{_fmt(amount)} TC**.", mention_author=False)

    @oaudit.command(name="toggle")
    async def oaudit_toggle(self, ctx: commands.Context) -> None:
        """(Owner) Bật/tắt cảnh báo audit."""
        self.cfg["enabled"] = not bool(self.cfg.get("enabled", True))
        _save_cfg(self.cfg)
        await ctx.reply(f"Owner Audit: **{'bật' if self.cfg['enabled'] else 'tắt'}**.", mention_author=False)

    @oaudit.command(name="test")
    async def oaudit_test(self, ctx: commands.Context) -> None:
        """(Owner) Gửi 1 embed test vào kênh log."""
        ok = await self._send_log("Test Owner Audit", f"Gửi từ {ctx.channel.mention} bởi <@{ctx.author.id}>.")
        await ctx.reply("Đã gửi test vào kênh log." if ok else "Không tìm thấy hoặc không gửi được vào kênh log.", mention_author=False)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(OwnerAudit(bot))

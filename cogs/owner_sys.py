"""Theo dõi máy bảng Termux, bot & cảnh báo pin (chỉ Owner)."""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import os
import shutil
import socket
import time
from pathlib import Path

import discord
from discord.ext import commands, tasks

OWNER_ID = 1278867909229285448
VN_TZ = dt.timezone(dt.timedelta(hours=7))
CFG_PATH = Path(__file__).resolve().parent.parent / "json" / "owner_sys.json"
DARK = 0x2B2D31


def _load_cfg() -> dict:
    d = {"alert_ch": None, "low_pct": 15, "enabled": True}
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


async def _get_battery() -> dict | None:
    if shutil.which("termux-battery-status"):
        try:
            proc = await asyncio.create_subprocess_exec(
                "termux-battery-status",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            out, _ = await asyncio.wait_for(proc.communicate(), timeout=5)
            data = json.loads(out.decode("utf-8", "ignore"))
            if isinstance(data, dict) and "percentage" in data:
                return {
                    "pct": int(data["percentage"]),
                    "status": str(data.get("status", "")),
                    "temp": data.get("temperature"),
                }
        except Exception:
            pass
    for base in Path("/sys/class/power_supply").glob("*"):
        cap = base / "capacity"
        if cap.exists():
            try:
                pct = int(cap.read_text().strip())
                st = (base / "status").read_text().strip() if (base / "status").exists() else ""
                return {"pct": pct, "status": st, "temp": None}
            except Exception:
                continue
    return None


def _get_ram() -> str:
    try:
        info = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            k, v = line.split(":", 1)
            info[k.strip()] = int(v.strip().split()[0])
        total = info.get("MemTotal", 0) / 1024
        avail = info.get("MemAvailable", 0) / 1024
        used = total - avail
        return f"{used:.0f}/{total:.0f} MB ({used / total * 100:.0f}%)" if total else "?"
    except Exception:
        return "?"


def _get_disk() -> str:
    try:
        du = shutil.disk_usage("/storage/emulated/0")
        used = du.used / (1024 ** 3)
        total = du.total / (1024 ** 3)
        return f"{used:.1f}/{total:.1f} GB ({du.used / du.total * 100:.0f}%)"
    except Exception:
        return "?"


def _port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.6):
            return True
    except Exception:
        return False


def _fmt_uptime(sec: float) -> str:
    sec = int(sec)
    h, rem = divmod(sec, 3600)
    m, _ = divmod(rem, 60)
    d, h = divmod(h, 24)
    if d:
        return f"{d}d {h}h {m}m"
    return f"{h}h {m}m"


class OwnerSys(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.cfg = _load_cfg()
        self.started_at = time.time()
        self._last_alert_ts = 0.0
        self._bat_loop.start()

    def cog_unload(self) -> None:
        self._bat_loop.cancel()

    async def cog_check(self, ctx: commands.Context) -> bool:
        return ctx.author.id == OWNER_ID or await self.bot.is_owner(ctx.author)

    @tasks.loop(minutes=10)
    async def _bat_loop(self) -> None:
        if not self.cfg.get("enabled") or not self.cfg.get("alert_ch"):
            return
        bat = await _get_battery()
        if not bat:
            return
        pct = bat["pct"]
        charging = bat["status"].upper() in {"CHARGING", "FULL"}
        if pct <= int(self.cfg.get("low_pct", 15)) and not charging:
            now = time.time()
            if now - self._last_alert_ts < 1800:
                return
            ch = self.bot.get_channel(int(self.cfg["alert_ch"]))
            if isinstance(ch, discord.TextChannel):
                self._last_alert_ts = now
                await ch.send(f"<@{OWNER_ID}> Pin máy bảng còn **{pct}%** (chưa cắm sạc).")

    @_bat_loop.before_loop
    async def _before_bat(self) -> None:
        await self.bot.wait_until_ready()

    @commands.group(name="osys", invoke_without_command=True)
    async def sys_cmd(self, ctx: commands.Context) -> None:
        bat = await _get_battery()
        if bat:
            t_txt = f" · {bat['temp']}°C" if bat.get("temp") is not None else ""
            bat_txt = f"{bat['pct']}% ({bat['status'] or '?'}{t_txt})"
        else:
            bat_txt = "không đọc được (cần termux-api)"

        lat = f"{self.bot.latency * 1000:.0f} ms"
        if getattr(self.bot, "latencies", None):
            lat = ", ".join(f"S{sid}: {ms * 1000:.0f}ms" for sid, ms in self.bot.latencies)

        p8081 = "on" if _port_open(8081) else "off"
        p8083 = "on" if _port_open(8083) else "off"

        lines = [
            f"Pin: **{bat_txt}**",
            f"RAM: {_get_ram()} · Ổ đĩa: {_get_disk()}",
            f"Ping: {lat} · Uptime: {_fmt_uptime(time.time() - self.started_at)}",
            f"Server: {len(self.bot.guilds)} · Cog: {len(self.bot.cogs)} · PID: `{os.getpid()}`",
            f"Web `8081`: **{p8081}** · MCP `8083`: **{p8083}**",
        ]
        embed = discord.Embed(title="Hệ thống", description="\n".join(lines), color=DARK)
        await ctx.reply(embed=embed, mention_author=False)

    @sys_cmd.command(name="alert")
    async def sys_alert(self, ctx: commands.Context, low_pct: int | None = None) -> None:
        self.cfg["alert_ch"] = ctx.channel.id
        if low_pct is not None and 5 <= low_pct <= 50:
            self.cfg["low_pct"] = low_pct
        self.cfg["enabled"] = True
        _save_cfg(self.cfg)
        await ctx.reply(
            f"Đã đặt kênh cảnh báo pin: {ctx.channel.mention} (mức **≤ {self.cfg['low_pct']}%**).",
            mention_author=False,
        )

    @sys_cmd.command(name="off")
    async def sys_off(self, ctx: commands.Context) -> None:
        self.cfg["enabled"] = False
        _save_cfg(self.cfg)
        await ctx.reply("Đã tắt cảnh báo pin.", mention_author=False)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(OwnerSys(bot))
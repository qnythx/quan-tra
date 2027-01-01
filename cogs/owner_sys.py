"""Theo dõi máy bảng Termux, bot & cảnh báo pin yếu / pin đầy / ổ đĩa thấp (chỉ Owner)."""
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
DISK_WARN_GB = 3.0


def _load_cfg() -> dict:
    d = {"alert_ch": None, "low_pct": 15, "high_pct": 95, "disk_gb": DISK_WARN_GB, "enabled": True}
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


def _get_disk_info() -> tuple[str, float | None]:
    try:
        du = shutil.disk_usage("/storage/emulated/0")
        used = du.used / (1024 ** 3)
        free = du.free / (1024 ** 3)
        total = du.total / (1024 ** 3)
        return f"{used:.1f}/{total:.1f} GB (trống {free:.1f} GB)", free
    except Exception:
        return "?", None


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


class OwnerSys(commands.Cog, name="OwnerSys"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.cfg = _load_cfg()
        self.started_at = time.time()
        self._last_low_ts = 0.0
        self._last_high_ts = 0.0
        self._last_disk_ts = 0.0
        self._bat_loop.start()

    def cog_unload(self) -> None:
        self._bat_loop.cancel()

    async def cog_check(self, ctx: commands.Context) -> bool:
        return ctx.author.id == OWNER_ID or await self.bot.is_owner(ctx.author)

    @tasks.loop(minutes=10)
    async def _bat_loop(self) -> None:
        if not self.cfg.get("enabled") or not self.cfg.get("alert_ch"):
            return
        ch = self.bot.get_channel(int(self.cfg["alert_ch"]))
        if not isinstance(ch, discord.TextChannel):
            return
        now = time.time()

        bat = await _get_battery()
        if bat:
            pct = bat["pct"]
            charging = bat["status"].upper() in {"CHARGING", "FULL"}
            if pct <= int(self.cfg.get("low_pct", 15)) and not charging:
                if now - self._last_low_ts >= 1800:
                    self._last_low_ts = now
                    await ch.send(f"<@{OWNER_ID}> Pin máy bảng còn **{pct}%** (chưa cắm sạc).")
            elif pct >= int(self.cfg.get("high_pct", 95)) and charging:
                if now - self._last_high_ts >= 3600:
                    self._last_high_ts = now
                    await ch.send(f"<@{OWNER_ID}> Pin máy bảng đã **{pct}%** — rút sạc cho đỡ chai pin.")

        _, free_gb = _get_disk_info()
        disk_thr = float(self.cfg.get("disk_gb", DISK_WARN_GB))
        if free_gb is not None and free_gb < disk_thr:
            if now - self._last_disk_ts >= 10800:
                self._last_disk_ts = now
                await ch.send(f"<@{OWNER_ID}> Bộ nhớ trống máy bảng chỉ còn **{free_gb:.2f} GB** (< {disk_thr:.1f} GB).")

    @_bat_loop.before_loop
    async def _before_bat(self) -> None:
        await self.bot.wait_until_ready()

    @commands.group(name="osys", invoke_without_command=True)
    async def sys_cmd(self, ctx: commands.Context) -> None:
        """(Owner) Xem pin, sạc, RAM, ổ đĩa, ping shard & cổng 8081/8083."""
        bat = await _get_battery()
        if bat:
            t_txt = f" · {bat['temp']}°C" if bat.get("temp") is not None else ""
            bat_txt = f"{bat['pct']}% ({bat['status'] or '?'}{t_txt})"
        else:
            bat_txt = "không đọc được (cần termux-api)"

        lat = f"{self.bot.latency * 1000:.0f} ms"
        if getattr(self.bot, "latencies", None):
            lat = ", ".join(f"S{sid}: {ms * 1000:.0f}ms" for sid, ms in self.bot.latencies)

        disk_txt, _ = _get_disk_info()
        p8081 = "on" if _port_open(8081) else "off"
        p8083 = "on" if _port_open(8083) else "off"

        lines = [
            f"Pin: **{bat_txt}**",
            f"RAM: {_get_ram()} · Ổ đĩa: {disk_txt}",
            f"Ping: {lat} · Uptime: {_fmt_uptime(time.time() - self.started_at)}",
            f"Server: {len(self.bot.guilds)} · Cog: {len(self.bot.cogs)} · PID: `{os.getpid()}`",
            f"Web `8081`: **{p8081}** · MCP `8083`: **{p8083}**",
            f"Cảnh báo: yếu `≤ {self.cfg.get('low_pct', 15)}%` · đầy `≥ {self.cfg.get('high_pct', 95)}%` · đĩa `< {float(self.cfg.get('disk_gb', DISK_WARN_GB)):.1f} GB`",
        ]
        embed = discord.Embed(title="Hệ thống", description="\n".join(lines), color=DARK)
        await ctx.reply(embed=embed, mention_author=False)

    @sys_cmd.command(name="alert")
    async def sys_alert(self, ctx: commands.Context, low_pct: int | None = None, high_pct: int | None = None) -> None:
        """(Owner) Đặt kênh hiện tại nhận cảnh báo pin yếu / đầy / ổ đĩa thấp."""
        self.cfg["alert_ch"] = ctx.channel.id
        if low_pct is not None and 5 <= low_pct <= 50:
            self.cfg["low_pct"] = low_pct
        if high_pct is not None and 70 <= high_pct <= 100:
            self.cfg["high_pct"] = high_pct
        self.cfg["enabled"] = True
        _save_cfg(self.cfg)
        await ctx.reply(
            f"Đã đặt kênh cảnh báo: {ctx.channel.mention} (pin `≤ {self.cfg['low_pct']}%` / `≥ {self.cfg.get('high_pct', 95)}%`, đĩa `< {float(self.cfg.get('disk_gb', DISK_WARN_GB)):.1f} GB`).",
            mention_author=False,
        )

    @sys_cmd.command(name="off")
    async def sys_off(self, ctx: commands.Context) -> None:
        """(Owner) Tắt toàn bộ cảnh báo hệ thống."""
        self.cfg["enabled"] = False
        _save_cfg(self.cfg)
        await ctx.reply("Đã tắt cảnh báo hệ thống.", mention_author=False)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(OwnerSys(bot))
"""Tự động hóa 100% cho Owner: tự nạp cog rơi, dọn rác định kỳ, chẩn đoán thông minh & báo cáo sáng."""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import time
from pathlib import Path

import discord
from discord.ext import commands, tasks

OWNER_ID = 1278867909229285448
FALLBACK_LOG_CH = 1557413451469422612
VN_TZ = dt.timezone(dt.timedelta(hours=7))
ROOT_DIR = Path(__file__).resolve().parent.parent
COGS_DIR = Path(__file__).resolve().parent
JSON_DIR = ROOT_DIR / "json"
CFG_PATH = JSON_DIR / "owner_autopilot.json"
SYS_CFG_PATH = JSON_DIR / "owner_sys.json"
DARK = 0x2B2D31


def _load_json(path: Path, default: dict) -> dict:
    try:
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                out = dict(default)
                out.update(data)
                return out
    except Exception:
        pass
    return dict(default)


def _save_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _get_log_channel_id(cfg: dict) -> int:
    if cfg.get("log_ch"):
        return int(cfg["log_ch"])
    sys_cfg = _load_json(SYS_CFG_PATH, {})
    if sys_cfg.get("alert_ch"):
        return int(sys_cfg["alert_ch"])
    return FALLBACK_LOG_CH


def _read_ram_pct() -> tuple[str, float | None]:
    try:
        info = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            k, v = line.split(":", 1)
            info[k.strip()] = int(v.strip().split()[0])
        total = info.get("MemTotal", 0)
        avail = info.get("MemAvailable", 0)
        if total <= 0:
            return "?", None
        used_pct = (total - avail) / total * 100
        return f"{(total - avail)/1024:.0f}/{total/1024:.0f} MB ({used_pct:.0f}%)", used_pct
    except Exception:
        return "?", None


def _read_disk_free() -> float | None:
    try:
        target = "/storage/emulated/0" if os.path.exists("/storage/emulated/0") else str(ROOT_DIR)
        du = shutil.disk_usage(target)
        return du.free / (1024 ** 3)
    except Exception:
        return None


def _scan_cog_files() -> list[str]:
    names = []
    for p in sorted(COGS_DIR.glob("*.py")):
        stem = p.stem
        if not p.is_file() or stem.startswith("_"):
            continue
        # Bỏ qua file trùng do upload lỗi có dấu cách hoặc chữ hoa trên Android
        if " " in stem or stem != stem.lower():
            continue
        names.append(stem)
    return names


def _clean_junk_files() -> dict:
    removed_files = 0
    freed_bytes = 0
    # 1. Xóa file .tmp cũ hơn 1 giờ trong json/ và cogs/
    now = time.time()
    for folder in (JSON_DIR, COGS_DIR):
        if not folder.exists():
            continue
        for p in folder.glob("*.tmp"):
            try:
                if now - p.stat().st_mtime > 3600:
                    freed_bytes += p.stat().st_size
                    p.unlink()
                    removed_files += 1
            except Exception:
                pass
    # 2. Xóa __pycache__ trong cogs/ và web/
    for folder in (COGS_DIR / "__pycache__", ROOT_DIR / "web" / "__pycache__"):
        if folder.exists():
            for p in folder.glob("*"):
                try:
                    freed_bytes += p.stat().st_size
                    p.unlink()
                    removed_files += 1
                except Exception:
                    pass
    # 3. Giữ tối đa 3 bản sao lưu tạm cũ (_cog_bak / json_pre_restore_*)
    for pattern in ("_cog_bak*", "json_pre_restore_*"):
        items = sorted(ROOT_DIR.glob(pattern), key=lambda x: x.stat().st_mtime, reverse=True)
        for old in items[3:]:
            try:
                if old.is_dir():
                    for f in old.rglob("*"):
                        if f.is_file():
                            freed_bytes += f.stat().st_size
                    shutil.rmtree(old)
                else:
                    freed_bytes += old.stat().st_size
                    old.unlink()
                removed_files += 1
            except Exception:
                pass
    return {"files": removed_files, "kb": round(freed_bytes / 1024, 1)}


def build_health_report(bot: commands.Bot) -> dict:
    """Tính điểm sức khỏe 0-100 và tạo nhận định thông minh bằng tiếng Việt."""
    score = 100
    notes: list[str] = []

    lat_ms = round(bot.latency * 1000, 1) if bot.latency else 0.0
    if lat_ms > 500:
        score -= 18
        notes.append(f"Ping cao ({lat_ms} ms) — kiểm tra mạng Tailscale/Wi-Fi.")
    elif lat_ms > 300:
        score -= 8
        notes.append(f"Ping hơi cao ({lat_ms} ms).")

    all_cogs = _scan_cog_files()
    unloaded = [c for c in all_cogs if f"cogs.{c}" not in bot.extensions]
    if unloaded:
        score -= min(25, len(unloaded) * 6)
        sample = ", ".join(unloaded[:5])
        notes.append(f"Có {len(unloaded)} cog chưa nạp ({sample}). Autopilot sẽ tự thử nạp.")

    ram_txt, ram_pct = _read_ram_pct()
    if ram_pct is not None and ram_pct >= 88:
        score -= 15
        notes.append(f"RAM máy bảng cao ({ram_pct:.0f}%). Nên dọn app nền hoặc restart bot.")
    elif ram_pct is not None and ram_pct >= 75:
        score -= 6
        notes.append(f"RAM đang dùng khá nhiều ({ram_pct:.0f}%).")

    free_gb = _read_disk_free()
    if free_gb is not None and free_gb < 3.0:
        score -= 20
        notes.append(f"Bộ nhớ trống thấp ({free_gb:.2f} GB < 3 GB). Nên chạy dọn rác.")

    ew = bot.get_cog("OwnerErrWatch")
    err_groups = len(getattr(ew, "items", {})) if ew else 0
    if err_groups > 0:
        score -= min(20, err_groups * 5)
        notes.append(f"Đang ghi nhận {err_groups} nhóm lỗi lệnh (xem `t!ew`).")

    if not notes:
        notes.append("Tất cả chỉ số ổn định, không phát hiện bất thường.")

    score = max(0, min(100, score))
    level = "Tốt" if score >= 85 else ("Cần chú ý" if score >= 60 else "Cảnh báo")
    return {
        "score": score,
        "level": level,
        "latency_ms": lat_ms,
        "ram": ram_txt,
        "disk_free_gb": round(free_gb, 2) if free_gb is not None else None,
        "cogs_loaded": len(all_cogs) - len(unloaded),
        "cogs_total": len(all_cogs),
        "unloaded": unloaded,
        "err_groups": err_groups,
        "notes": notes,
    }


class OwnerAutoPilot(commands.Cog, name="OwnerAutoPilot"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.cfg = _load_json(CFG_PATH, {
            "enabled": True,
            "log_ch": None,
            "auto_heal": True,
            "auto_clean": True,
            "daily_digest": True,
            "digest_hour": 7,
            "digest_min": 30,
            "last_digest_date": "",
        })
        self._fail_cooldown: dict[str, float] = {}
        self.last_clean: dict = {"files": 0, "kb": 0.0, "at": "chưa chạy"}
        self.last_heal: dict = {"loaded": [], "failed": {}, "at": "chưa chạy"}
        self._heal_loop.start()
        self._clean_loop.start()
        self._digest_loop.start()

    def cog_unload(self) -> None:
        self._heal_loop.cancel()
        self._clean_loop.cancel()
        self._digest_loop.cancel()

    async def cog_check(self, ctx: commands.Context) -> bool:
        return ctx.author.id == OWNER_ID or await self.bot.is_owner(ctx.author)

    async def _send_log(self, embed: discord.Embed) -> None:
        cid = _get_log_channel_id(self.cfg)
        ch = self.bot.get_channel(cid)
        if isinstance(ch, discord.TextChannel):
            try:
                await ch.send(embed=embed)
            except Exception:
                pass

    async def run_heal(self, force: bool = False) -> dict:
        loaded: list[str] = []
        failed: dict[str, str] = {}
        now = time.time()
        for name in _scan_cog_files():
            ext = f"cogs.{name}"
            if ext in self.bot.extensions:
                continue
            if not force and now < self._fail_cooldown.get(name, 0):
                continue
            try:
                await self.bot.load_extension(ext)
                loaded.append(name)
                self._fail_cooldown.pop(name, None)
            except Exception as e:
                failed[name] = str(e)[:180]
                self._fail_cooldown[name] = now + 3600  # Tránh spam thử lại 1 giờ
        self.last_heal = {
            "loaded": loaded,
            "failed": failed,
            "at": dt.datetime.now(VN_TZ).strftime("%d/%m %H:%M"),
        }
        return self.last_heal

    def run_clean(self) -> dict:
        res = _clean_junk_files()
        res["at"] = dt.datetime.now(VN_TZ).strftime("%d/%m %H:%M")
        self.last_clean = res
        return res

    @tasks.loop(minutes=5)
    async def _heal_loop(self) -> None:
        if not self.cfg.get("enabled") or not self.cfg.get("auto_heal"):
            return
        res = await self.run_heal(force=False)
        if res["loaded"] or res["failed"]:
            lines = []
            if res["loaded"]:
                lines.append("Đã tự nạp: " + ", ".join(f"`{x}`" for x in res["loaded"]))
            if res["failed"]:
                lines.extend(f"Lỗi `{k}`: `{v[:90]}`" for k, v in list(res["failed"].items())[:5])
            await self._send_log(discord.Embed(
                title="Autopilot · Tự chữa lành cog",
                description="\n".join(lines),
                color=DARK,
            ))

    @_heal_loop.before_loop
    async def _before_heal(self) -> None:
        await self.bot.wait_until_ready()

    @tasks.loop(hours=12)
    async def _clean_loop(self) -> None:
        if not self.cfg.get("enabled") or not self.cfg.get("auto_clean"):
            return
        res = self.run_clean()
        if res["files"] > 0:
            await self._send_log(discord.Embed(
                title="Autopilot · Dọn rác tự động",
                description=f"Đã xoá **{res['files']}** file tạm/cache (giải phóng **{res['kb']} KB**).",
                color=DARK,
            ))

    @_clean_loop.before_loop
    async def _before_clean(self) -> None:
        await self.bot.wait_until_ready()

    @tasks.loop(minutes=1)
    async def _digest_loop(self) -> None:
        if not self.cfg.get("enabled") or not self.cfg.get("daily_digest"):
            return
        now = dt.datetime.now(VN_TZ)
        today = now.strftime("%Y-%m-%d")
        if self.cfg.get("last_digest_date") == today:
            return
        if now.hour == int(self.cfg.get("digest_hour", 7)) and now.minute >= int(self.cfg.get("digest_min", 30)):
            self.cfg["last_digest_date"] = today
            _save_json(CFG_PATH, self.cfg)
            await self._send_log(self._digest_embed())

    @_digest_loop.before_loop
    async def _before_digest(self) -> None:
        await self.bot.wait_until_ready()

    def _digest_embed(self) -> discord.Embed:
        r = build_health_report(self.bot)
        disk_txt = f"{r['disk_free_gb']:.2f} GB" if r["disk_free_gb"] is not None else "?"
        desc = (
            f"Điểm sức khoẻ: **{r['score']}/100** ({r['level']})\n"
            f"Ping: `{r['latency_ms']} ms` · Cog: `{r['cogs_loaded']}/{r['cogs_total']}` · Lỗi gom: `{r['err_groups']}`\n"
            f"RAM: `{r['ram']}` · Đĩa trống: `{disk_txt}`\n\n"
            + "\n".join(f"- {n}" for n in r["notes"])
        )
        embed = discord.Embed(title="Báo cáo sức khoẻ tự động", description=desc, color=DARK)
        embed.set_footer(text=f"Dọn gần nhất: {self.last_clean['at']} · Heal: {self.last_heal['at']}")
        return embed

    @commands.group(name="autopilot", aliases=["ap"], invoke_without_command=True)
    async def autopilot_cmd(self, ctx: commands.Context) -> None:
        """(Owner) Xem trạng thái tự động hoá & điểm sức khoẻ bot."""
        embed = self._digest_embed()
        st = "Bật" if self.cfg.get("enabled") else "Tắt"
        embed.add_field(
            name="Cấu hình",
            value=(
                f"Trạng thái: **{st}** · Kênh log: <#{_get_log_channel_id(self.cfg)}>\n"
                f"Tự nạp cog: `{self.cfg.get('auto_heal')}` · Tự dọn rác: `{self.cfg.get('auto_clean')}` · "
                f"Báo cáo: `{self.cfg.get('digest_hour', 7):02d}:{self.cfg.get('digest_min', 30):02d}`"
            ),
            inline=False,
        )
        embed.set_footer(text="t!autopilot run · digest · on · off · log")
        await ctx.reply(embed=embed, mention_author=False)

    @autopilot_cmd.command(name="run")
    async def ap_run(self, ctx: commands.Context) -> None:
        """(Owner) Chạy tự nạp cog rơi và dọn rác ngay."""
        h = await self.run_heal(force=True)
        c = self.run_clean()
        lines = [
            f"Tự nạp cog: **{len(h['loaded'])}** thành công, **{len(h['failed'])}** lỗi.",
            f"Dọn rác: **{c['files']}** file (**{c['kb']} KB**).",
        ]
        if h["failed"]:
            lines.extend(f"- `{k}`: `{v[:80]}`" for k, v in list(h["failed"].items())[:5])
        await ctx.reply("\n".join(lines), mention_author=False)

    @autopilot_cmd.command(name="digest")
    async def ap_digest(self, ctx: commands.Context) -> None:
        """(Owner) Gửi báo cáo sức khoẻ & nhận định ngay."""
        await ctx.reply(embed=self._digest_embed(), mention_author=False)

    @autopilot_cmd.command(name="log")
    async def ap_log(self, ctx: commands.Context) -> None:
        """(Owner) Đặt kênh hiện tại nhận log Autopilot."""
        self.cfg["log_ch"] = ctx.channel.id
        _save_json(CFG_PATH, self.cfg)
        await ctx.reply(f"Đã đặt kênh log Autopilot: {ctx.channel.mention}", mention_author=False)

    @autopilot_cmd.command(name="on")
    async def ap_on(self, ctx: commands.Context) -> None:
        """(Owner) Bật Autopilot."""
        self.cfg["enabled"] = True
        _save_json(CFG_PATH, self.cfg)
        await ctx.reply("Đã bật Autopilot.", mention_author=False)

    @autopilot_cmd.command(name="off")
    async def ap_off(self, ctx: commands.Context) -> None:
        """(Owner) Tắt Autopilot."""
        self.cfg["enabled"] = False
        _save_json(CFG_PATH, self.cfg)
        await ctx.reply("Đã tắt Autopilot.", mention_author=False)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(OwnerAutoPilot(bot))

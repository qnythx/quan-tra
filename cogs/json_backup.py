"""Backup riêng thư mục json/ vào kênh private (chỉ Owner)."""
from __future__ import annotations

import asyncio
import datetime as dt
import io
import json
import os
import shutil
import zipfile
from pathlib import Path

import discord
from discord.ext import commands, tasks

OWNER_ID = 1278867909229285448
VN_TZ = dt.timezone(dt.timedelta(hours=7))
BASE_DIR = Path(__file__).resolve().parent.parent
JSON_DIR = BASE_DIR / "json"
CFG_PATH = JSON_DIR / "jbak_cfg.json"
MAX_BYTES = 9 * 1024 * 1024  # chừa dư an toàn cho giới hạn upload thường
SKIP_EXT = {".tmp", ".bak", ".log", ".swp", ".pyc"}
DARK = 0x2B2D31


def _load_cfg() -> dict:
    default = {
        "channel_id": None,
        "enabled": True,
        "hour_vn": 23,
        "last_date": "",
        "last_files": 0,
        "last_bytes": 0,
    }
    try:
        if CFG_PATH.exists():
            data = json.loads(CFG_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                default.update(data)
    except Exception:
        pass
    return default


def _save_cfg(cfg: dict) -> None:
    CFG_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = CFG_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(CFG_PATH)


def _is_private_channel(ch: discord.abc.GuildChannel) -> bool:
    if not isinstance(ch, discord.TextChannel):
        return False
    perms = ch.permissions_for(ch.guild.default_role)
    return not perms.view_channel


def _build_zip() -> tuple[bytes, int]:
    buf = io.BytesIO()
    count = 0
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        if JSON_DIR.exists():
            for p in sorted(JSON_DIR.rglob("*")):
                if not p.is_file():
                    continue
                if p.suffix.lower() in SKIP_EXT or "__pycache__" in p.parts:
                    continue
                rel = p.relative_to(JSON_DIR)
                zf.write(p, arcname=str(rel))
                count += 1
    return buf.getvalue(), count


def _fmt_size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / (1024 * 1024):.2f} MB"


class JsonBackup(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.cfg = _load_cfg()
        self._daily_loop.start()

    def cog_unload(self) -> None:
        self._daily_loop.cancel()

    async def cog_check(self, ctx: commands.Context) -> bool:
        if ctx.author.id == OWNER_ID:
            return True
        return await self.bot.is_owner(ctx.author)

    async def _send_backup(
        self,
        channel: discord.TextChannel,
        *,
        auto: bool = False,
    ) -> tuple[bool, str]:
        if not _is_private_channel(channel):
            return False, f"Kênh {channel.mention} chưa khóa `@everyone`. Đặt kênh private trước khi gửi."

        try:
            data, count = await asyncio.to_thread(_build_zip)
        except Exception as e:
            return False, f"Lỗi nén json/: {e}"

        size = len(data)
        if size > MAX_BYTES:
            return False, f"File zip quá lớn ({_fmt_size(size)} > {_fmt_size(MAX_BYTES)})."

        now = dt.datetime.now(VN_TZ)
        fname = f"json_backup_{now.strftime('%Y%m%d_%H%M')}.zip"
        embed = discord.Embed(
            title="Backup json/" + (" (tự động)" if auto else ""),
            description=f"{count} file · {_fmt_size(size)} · {now.strftime('%d/%m/%Y %H:%M')}",
            color=DARK,
        )
        try:
            await channel.send(
                embed=embed,
                file=discord.File(io.BytesIO(data), filename=fname),
            )
        except Exception as e:
            return False, f"Gửi file thất bại: {e}"

        self.cfg["last_date"] = now.strftime("%Y-%m-%d")
        self.cfg["last_files"] = count
        self.cfg["last_bytes"] = size
        _save_cfg(self.cfg)
        return True, f"Đã gửi `{fname}` ({count} file, {_fmt_size(size)}) về {channel.mention}."

    @tasks.loop(minutes=10)
    async def _daily_loop(self) -> None:
        if not self.cfg.get("enabled") or not self.cfg.get("channel_id"):
            return
        now = dt.datetime.now(VN_TZ)
        today = now.strftime("%Y-%m-%d")
        if now.hour != int(self.cfg.get("hour_vn", 23)):
            return
        if self.cfg.get("last_date") == today:
            return
        ch = self.bot.get_channel(int(self.cfg["channel_id"]))
        if isinstance(ch, discord.TextChannel):
            await self._send_backup(ch, auto=True)

    @_daily_loop.before_loop
    async def _before_daily(self) -> None:
        await self.bot.wait_until_ready()

    @commands.group(name="jbak", invoke_without_command=True)
    async def jbak(self, ctx: commands.Context) -> None:
        ch = self.bot.get_channel(int(self.cfg["channel_id"])) if self.cfg.get("channel_id") else None
        if not isinstance(ch, discord.TextChannel):
            ch = ctx.channel if isinstance(ctx.channel, discord.TextChannel) else None
        if ch is None:
            return await ctx.reply("Không xác định được kênh private để gửi backup.", mention_author=False)
        ok, msg = await self._send_backup(ch, auto=False)
        if not ok or ch.id != ctx.channel.id:
            await ctx.reply(msg, mention_author=False)

    @jbak.command(name="set")
    async def jbak_set(self, ctx: commands.Context, channel: discord.TextChannel | None = None) -> None:
        target = channel or ctx.channel
        if not isinstance(target, discord.TextChannel):
            return await ctx.reply("Chỉ hỗ trợ kênh văn bản.", mention_author=False)
        if not _is_private_channel(target):
            return await ctx.reply(
                f"Kênh {target.mention} đang mở cho `@everyone`. Khóa quyền xem trước rồi chạy lại.",
                mention_author=False,
            )
        self.cfg["channel_id"] = target.id
        _save_cfg(self.cfg)
        await ctx.reply(f"Đã đặt kênh nhận backup riêng: {target.mention}.", mention_author=False)

    @jbak.command(name="hour")
    async def jbak_hour(self, ctx: commands.Context, hour: int) -> None:
        if not 0 <= hour <= 23:
            return await ctx.reply("Giờ hợp lệ: 0 đến 23.", mention_author=False)
        self.cfg["hour_vn"] = hour
        _save_cfg(self.cfg)
        await ctx.reply(f"Đã đổi giờ backup tự động: {hour:02d}:00 VN.", mention_author=False)

    @jbak.command(name="toggle")
    async def jbak_toggle(self, ctx: commands.Context) -> None:
        self.cfg["enabled"] = not bool(self.cfg.get("enabled", True))
        _save_cfg(self.cfg)
        state = "bật" if self.cfg["enabled"] else "tắt"
        await ctx.reply(f"Auto backup json/: {state}.", mention_author=False)

    @jbak.command(name="status")
    async def jbak_status(self, ctx: commands.Context) -> None:
        ch_id = self.cfg.get("channel_id")
        ch_txt = f"<#{ch_id}>" if ch_id else "chưa đặt"
        lines = [
            f"Kênh: {ch_txt}",
            f"Tự động: {'bật' if self.cfg.get('enabled') else 'tắt'} · {int(self.cfg.get('hour_vn', 23)):02d}:00 VN",
            f"Loop: {'đang chạy' if self._daily_loop.is_running() else 'đã dừng'}",
            f"Lần cuối: {self.cfg.get('last_date') or 'chưa có'} ({self.cfg.get('last_files', 0)} file, {_fmt_size(int(self.cfg.get('last_bytes', 0)))})",
        ]
        embed = discord.Embed(title="Trạng thái jbak", description="\n".join(lines), color=DARK)
        await ctx.reply(embed=embed, mention_author=False)

    @jbak.command(name="restore")
    async def jbak_restore(self, ctx: commands.Context) -> None:
        att = None
        if ctx.message.attachments:
            att = ctx.message.attachments[0]
        elif ctx.message.reference and isinstance(ctx.message.reference.resolved, discord.Message):
            ref_msg = ctx.message.reference.resolved
            if ref_msg.attachments:
                att = ref_msg.attachments[0]
        if att is None or not att.filename.lower().endswith(".zip"):
            return await ctx.reply("Đính kèm hoặc reply vào file `.zip` backup để khôi phục.", mention_author=False)

        raw = await att.read()

        def _extract(zip_bytes: bytes) -> int:
            stamp = dt.datetime.now(VN_TZ).strftime("%Y%m%d_%H%M%S")
            bak_dir = BASE_DIR / f"json_pre_restore_{stamp}"
            if JSON_DIR.exists():
                shutil.copytree(JSON_DIR, bak_dir, dirs_exist_ok=True)
            JSON_DIR.mkdir(parents=True, exist_ok=True)
            root = JSON_DIR.resolve()
            n = 0
            with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
                for info in zf.infolist():
                    if info.is_dir():
                        continue
                    dest = (root / info.filename).resolve()
                    if not str(dest).startswith(str(root) + os.sep):
                        continue
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(info, "r") as src, open(dest, "wb") as dst:
                        shutil.copyfileobj(src, dst)
                    n += 1
            return n

        try:
            count = await asyncio.to_thread(_extract, raw)
        except Exception as e:
            return await ctx.reply(f"Khôi phục lỗi: {e}", mention_author=False)

        await ctx.reply(
            f"Đã khôi phục {count} file vào `json/` (đã lưu bản cũ tại `json_pre_restore_*`).",
            mention_author=False,
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(JsonBackup(bot))
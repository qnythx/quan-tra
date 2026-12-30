"""Kéo/đẩy file nhanh giữa Discord và thư mục bot (chỉ Owner)."""
from __future__ import annotations

import asyncio
import datetime as dt
import io
import py_compile
import shutil
from pathlib import Path

import discord
from discord.ext import commands

OWNER_ID = 1278867909229285448
VN_TZ = dt.timezone(dt.timedelta(hours=7))
BASE_DIR = Path(__file__).resolve().parent.parent
COGS_DIR = BASE_DIR / "cogs"
BAK_DIR = BASE_DIR / "json" / "_cog_bak"
BLOCK_NAMES = {".env", ".env.local", ".env.prod", "cookies.txt", "token.txt"}
MAX_GET_BYTES = 9 * 1024 * 1024
DARK = 0x2B2D31


def _safe_path(rel: str) -> Path | None:
    target = (BASE_DIR / rel.strip().lstrip("/")).resolve()
    root = BASE_DIR.resolve()
    if target != root and not str(target).startswith(str(root) + "/"):
        return None
    return target


def _is_blocked(p: Path) -> bool:
    name = p.name.lower()
    return name in BLOCK_NAMES or name.startswith(".env")


class OwnerFiles(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_check(self, ctx: commands.Context) -> bool:
        return ctx.author.id == OWNER_ID or await self.bot.is_owner(ctx.author)

    @commands.command(name="fileget", aliases=["fget"])
    async def fileget(self, ctx: commands.Context, *, rel_path: str) -> None:
        p = _safe_path(rel_path)
        if p is None or not p.is_file():
            return await ctx.reply("Không tìm thấy file trong thư mục bot.", mention_author=False)
        if _is_blocked(p):
            return await ctx.reply("Đã chặn tải file nhạy cảm (.env / token).", mention_author=False)
        size = p.stat().st_size
        if size > MAX_GET_BYTES:
            return await ctx.reply(f"File quá lớn ({size / (1024 * 1024):.2f} MB).", mention_author=False)
        data = await asyncio.to_thread(p.read_bytes)
        await ctx.reply(
            f"`{p.relative_to(BASE_DIR)}` ({size:,} B)",
            file=discord.File(io.BytesIO(data), filename=p.name),
            mention_author=False,
        )

    @commands.command(name="fileput", aliases=["fput"])
    async def fileput(self, ctx: commands.Context, cog_name: str | None = None) -> None:
        att = None
        if ctx.message.attachments:
            att = ctx.message.attachments[0]
        elif ctx.message.reference and isinstance(ctx.message.reference.resolved, discord.Message):
            ref = ctx.message.reference.resolved
            if ref.attachments:
                att = ref.attachments[0]
        if att is None or not att.filename.lower().endswith(".py"):
            return await ctx.reply("Đính kèm hoặc reply vào file `.py` để thay cog.", mention_author=False)

        name = (cog_name or att.filename).strip().lower()
        if name.startswith("cogs."):
            name = name[5:]
        if not name.endswith(".py"):
            name += ".py"
        if "/" in name or "\\" in name or ".." in name:
            return await ctx.reply("Tên file cog không hợp lệ.", mention_author=False)

        raw = await att.read()
        stem = name[:-3]
        dest = COGS_DIR / name
        tmp = COGS_DIR / f"._{stem}_tmp.py"
        BAK_DIR.mkdir(parents=True, exist_ok=True)
        bak_path = None

        try:
            await asyncio.to_thread(tmp.write_bytes, raw)
            await asyncio.to_thread(py_compile.compile, str(tmp), doraise=True)
        except Exception as e:
            if tmp.exists():
                tmp.unlink(missing_ok=True)
            return await ctx.reply(f"Lỗi cú pháp, đã hủy ghi đè:\n```{str(e)[:1200]}```", mention_author=False)

        if dest.exists():
            stamp = dt.datetime.now(VN_TZ).strftime("%Y%m%d_%H%M%S")
            bak_path = BAK_DIR / f"{stem}_{stamp}.py"
            await asyncio.to_thread(shutil.copy2, dest, bak_path)

        tmp.replace(dest)
        ext = f"cogs.{stem}"
        try:
            if ext in self.bot.extensions:
                await self.bot.reload_extension(ext)
                action = "Đã thay & reload"
            else:
                await self.bot.load_extension(ext)
                action = "Đã thêm & load"
        except Exception as e:
            note = ""
            if bak_path and bak_path.exists():
                await asyncio.to_thread(shutil.copy2, bak_path, dest)
                note = " (đã trả lại bản cũ)"
            return await ctx.reply(f"Load lỗi{note}:\n```{str(e)[:1200]}```", mention_author=False)

        embed = discord.Embed(
            description=f"{action} `{ext}` ({len(raw):,} B)"
            + (f"\nBackup: `{bak_path.name}`" if bak_path else ""),
            color=DARK,
        )
        await ctx.reply(embed=embed, mention_author=False)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(OwnerFiles(bot))

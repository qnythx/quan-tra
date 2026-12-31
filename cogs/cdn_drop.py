"""Thả ảnh vào 1 kênh riêng để tự upload lên docs/cdn/ trên GitHub (chỉ Owner)."""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

import discord
from discord.ext import commands

OWNER_ID = 1278867909229285448
VN_TZ = dt.timezone(dt.timedelta(hours=7))
CFG_PATH = Path(__file__).resolve().parent.parent / "json" / "cdn_drop.json"
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
MAX_BYTES = 8 * 1024 * 1024
DARK = 0x2B2D31


def _load_cfg() -> dict:
    try:
        if CFG_PATH.exists():
            d = json.loads(CFG_PATH.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
    except Exception:
        pass
    return {}


def _save_cfg(cfg: dict) -> None:
    CFG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CFG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def _safe_name(orig: str) -> str:
    p = Path(orig)
    ext = p.suffix.lower() if p.suffix else ".png"
    stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", p.stem).strip("_")[:40] or "img"
    stamp = dt.datetime.now(VN_TZ).strftime("%Y%m%d_%H%M%S")
    return f"{stamp}_{stem}{ext}"


class CdnDrop(commands.Cog, name="CdnDrop"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.cfg = _load_cfg()

    async def cog_check(self, ctx: commands.Context) -> bool:
        return ctx.author.id == OWNER_ID or await self.bot.is_owner(ctx.author)

    @commands.group(name="cdndrop", invoke_without_command=True)
    async def cdndrop(self, ctx: commands.Context) -> None:
        """(Owner) Xem kênh tự upload ảnh lên GitHub CDN."""
        cid = self.cfg.get("channel_id")
        txt = f"Kênh hiện tại: <#{cid}> (`{cid}`)" if cid else "Chưa đặt kênh. Dùng `t!cdndrop set`."
        await ctx.reply(embed=discord.Embed(title="CDN Drop", description=txt, color=DARK), mention_author=False)

    @cdndrop.command(name="set")
    async def cdndrop_set(self, ctx: commands.Context, channel: discord.TextChannel | None = None) -> None:
        """(Owner) Đặt kênh thả ảnh tự up lên docs/cdn/."""
        target = channel or ctx.channel
        self.cfg["channel_id"] = target.id
        _save_cfg(self.cfg)
        await ctx.reply(f"Đã đặt kênh thả ảnh CDN: {target.mention}.", mention_author=False)

    @cdndrop.command(name="off")
    async def cdndrop_off(self, ctx: commands.Context) -> None:
        """(Owner) Tắt kênh thả ảnh CDN."""
        self.cfg["channel_id"] = None
        _save_cfg(self.cfg)
        await ctx.reply("Đã tắt kênh thả ảnh CDN.", mention_author=False)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or message.author.id != OWNER_ID:
            return
        cid = self.cfg.get("channel_id")
        if not cid or message.channel.id != int(cid) or not message.attachments:
            return
        if message.content.startswith("t!"):
            return

        from cogs import cdn as cdn_mod
        uploader = getattr(cdn_mod, "_gh_upload", None)
        if not uploader:
            return

        urls = []
        errs = []
        for att in message.attachments:
            ext = Path(att.filename).suffix.lower()
            if ext not in IMAGE_EXT or att.size > MAX_BYTES:
                continue
            try:
                raw = await att.read()
                fname = _safe_name(att.filename)
                ok, raw_url, _, err = await uploader(fname, raw, f"cdn drop {fname}")
                if ok:
                    urls.append(raw_url or f"https://raw.githubusercontent.com/qnythx/quan-tra/main/docs/cdn/{fname}")
                else:
                    errs.append(att.filename)
            except Exception as e:
                errs.append(f"{att.filename}: {e}")

        if urls or errs:
            lines = urls + ([f"Lỗi: {', '.join(errs)}"] if errs else [])
            await message.reply("\n".join(lines)[:1900], mention_author=False)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(CdnDrop(bot))

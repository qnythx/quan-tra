"""Chế độ bảo trì toàn bot hoặc từng cog (chỉ Owner vẫn dùng được lệnh)."""
from __future__ import annotations

import json
from pathlib import Path

import discord
from discord.ext import commands

OWNER_ID = 1278867909229285448
CFG_PATH = Path(__file__).resolve().parent.parent / "json" / "owner_maint.json"
DARK = 0x2B2D31


def _load_cfg() -> dict:
    d = {"global": False, "reason": "Bot đang bảo trì ngắn, thử lại sau.", "cogs": {}}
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
    CFG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


class OwnerMaint(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.cfg = _load_cfg()
        self.bot.add_check(self._maint_check)

    def cog_unload(self) -> None:
        try:
            self.bot.remove_check(self._maint_check)
        except Exception:
            pass

    async def cog_check(self, ctx: commands.Context) -> bool:
        return ctx.author.id == OWNER_ID or await self.bot.is_owner(ctx.author)

    async def _maint_check(self, ctx: commands.Context) -> bool:
        if ctx.author.id == OWNER_ID:
            return True
        if self.cfg.get("global"):
            await ctx.reply(str(self.cfg.get("reason") or "Bot đang bảo trì."), mention_author=False, delete_after=8)
            return False
        cog = (ctx.command.cog_name or "").lower() if ctx.command else ""
        blocked = self.cfg.get("cogs", {})
        if cog and cog in blocked:
            msg = blocked[cog] or f"Mục `{cog}` đang bảo trì."
            await ctx.reply(msg, mention_author=False, delete_after=8)
            return False
        return True

    @commands.group(name="maint", invoke_without_command=True)
    async def maint(self, ctx: commands.Context) -> None:
        """(Owner) Xem trạng thái bảo trì toàn bot và từng cog."""
        cogs = self.cfg.get("cogs", {})
        lines = [
            f"Toàn bot: **{'ĐANG BẢO TRÌ' if self.cfg.get('global') else 'bình thường'}**",
            f"Lý do: {self.cfg.get('reason')}",
            f"Cog đang khóa ({len(cogs)}): " + (", ".join(f"`{k}`" for k in cogs) if cogs else "không có"),
        ]
        await ctx.reply(embed=discord.Embed(title="Bảo trì", description="\n".join(lines), color=DARK), mention_author=False)

    @maint.command(name="on")
    async def maint_on(self, ctx: commands.Context, *, reason: str = "Bot đang bảo trì ngắn, thử lại sau.") -> None:
        """(Owner) Bật chế độ bảo trì toàn bot."""
        self.cfg["global"] = True
        self.cfg["reason"] = reason.strip()
        _save_cfg(self.cfg)
        await ctx.reply(f"Đã bật bảo trì toàn bot: {self.cfg['reason']}", mention_author=False)

    @maint.command(name="off")
    async def maint_off(self, ctx: commands.Context) -> None:
        """(Owner) Tắt chế độ bảo trì toàn bot."""
        self.cfg["global"] = False
        _save_cfg(self.cfg)
        await ctx.reply("Đã tắt bảo trì toàn bot.", mention_author=False)

    @maint.command(name="cog")
    async def maint_cog(self, ctx: commands.Context, cog_name: str, *, reason: str = "") -> None:
        """(Owner) Bật/tắt bảo trì riêng cho 1 cog."""
        key = cog_name.strip().lower()
        cogs = self.cfg.setdefault("cogs", {})
        if key in cogs and not reason:
            del cogs[key]
            _save_cfg(self.cfg)
            return await ctx.reply(f"Đã mở lại cog `{key}`.", mention_author=False)
        cogs[key] = reason.strip() or f"Mục `{key}` đang bảo trì."
        _save_cfg(self.cfg)
        await ctx.reply(f"Đã khóa bảo trì cog `{key}`.", mention_author=False)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(OwnerMaint(bot))

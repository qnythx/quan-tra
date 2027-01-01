"""Kiểm tra tính toàn vẹn CRC của file zip backup mới nhất trong #json-backup (chỉ Owner)."""
from __future__ import annotations

import asyncio
import io
import json
import zipfile
from pathlib import Path

import discord
from discord.ext import commands

OWNER_ID = 1278867909229285448
JBAK_CFG = Path(__file__).resolve().parent.parent / "json" / "jbak_cfg.json"
DARK = 0x2B2D31


def _verify_zip(raw: bytes) -> tuple[bool, int, int, str | None]:
    with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
        bad = zf.testzip()
        infos = [i for i in zf.infolist() if not i.is_dir()]
        total_uncomp = sum(i.file_size for i in infos)
        return (bad is None), len(infos), total_uncomp, bad


class OwnerJbakCheck(commands.Cog, name="OwnerJbakCheck"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_check(self, ctx: commands.Context) -> bool:
        return ctx.author.id == OWNER_ID or await self.bot.is_owner(ctx.author)

    @commands.command(name="jbakcheck")
    async def jbakcheck(self, ctx: commands.Context) -> None:
        """(Owner) Kiểm tra file zip backup mới nhất trong #json-backup có lỗi CRC không."""
        cid = None
        try:
            if JBAK_CFG.exists():
                cid = json.loads(JBAK_CFG.read_text(encoding="utf-8")).get("channel_id")
        except Exception:
            pass
        ch = self.bot.get_channel(int(cid)) if cid else None
        if not isinstance(ch, discord.TextChannel):
            return await ctx.reply("Chưa cấu hình kênh `#json-backup` (`t!jbak set`).", mention_author=False)

        target_att = None
        target_msg = None
        async for m in ch.history(limit=30):
            for a in m.attachments:
                if a.filename.lower().endswith(".zip") and "json_backup" in a.filename.lower():
                    target_att = a
                    target_msg = m
                    break
            if target_att:
                break

        if not target_att:
            return await ctx.reply("Không thấy file `json_backup_*.zip` gần đây trong kênh.", mention_author=False)

        raw = await target_att.read()
        try:
            ok, count, uncomp, bad = await asyncio.to_thread(_verify_zip, raw)
        except Exception as e:
            return await ctx.reply(f"File `{target_att.filename}` hỏng không mở được: `{e}`", mention_author=False)

        status = "Toàn vẹn (CRC OK)" if ok else f"HỎNG tại `{bad}`"
        lines = [
            f"File: `{target_att.filename}`",
            f"Trạng thái: **{status}**",
            f"Số file: **{count}** · Nén: **{len(raw)/1024:.1f} KB** · Giải nén: **{uncomp/1024:.1f} KB**",
            f"Gửi lúc: {discord.utils.format_dt(target_msg.created_at, 'R')}" if target_msg else "",
        ]
        embed = discord.Embed(title="Kiểm tra backup", description="\n".join(x for x in lines if x), color=DARK)
        await ctx.reply(embed=embed, mention_author=False)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(OwnerJbakCheck(bot))

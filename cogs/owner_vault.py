"""Kho note / snippet cá nhân theo tag (chỉ Owner)."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import discord
from discord.ext import commands

OWNER_ID = 1278867909229285448
VN_TZ = dt.timezone(dt.timedelta(hours=7))
DB_PATH = Path(__file__).resolve().parent.parent / "json" / "owner_vault.json"
DARK = 0x2B2D31


def _load() -> list[dict]:
    try:
        if DB_PATH.exists():
            data = json.loads(DB_PATH.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return data
    except Exception:
        pass
    return []


def _save(items: list[dict]) -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = DB_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(DB_PATH)


class OwnerVault(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.items = _load()

    async def cog_check(self, ctx: commands.Context) -> bool:
        return ctx.author.id == OWNER_ID or await self.bot.is_owner(ctx.author)

    @commands.group(name="vault", aliases=["vnote"], invoke_without_command=True)
    async def vault(self, ctx: commands.Context, *, query: str | None = None) -> None:
        if query:
            return await self.vault_find(ctx, query=query)
        await self.vault_list(ctx)

    @vault.command(name="add")
    async def vault_add(self, ctx: commands.Context, tag: str, *, text: str) -> None:
        next_id = max((int(x.get("id", 0)) for x in self.items), default=0) + 1
        item = {
            "id": next_id,
            "tag": tag.lower().strip(),
            "text": text.strip(),
            "at": dt.datetime.now(VN_TZ).strftime("%d/%m/%Y %H:%M"),
        }
        self.items.append(item)
        _save(self.items)
        await ctx.reply(f"Đã lưu `#{next_id}` [{item['tag']}].", mention_author=False)

    @vault.command(name="find")
    async def vault_find(self, ctx: commands.Context, *, query: str) -> None:
        q = query.lower().strip()
        hits = [
            x for x in self.items
            if q in str(x.get("tag", "")).lower() or q in str(x.get("text", "")).lower()
        ]
        if not hits:
            return await ctx.reply(f"Không có note nào khớp `{query}`.", mention_author=False)
        lines = [
            f"`#{x['id']}` **{x['tag']}** · {x['text'][:90]}{'...' if len(x['text']) > 90 else ''}"
            for x in hits[-15:]
        ]
        embed = discord.Embed(title=f"Kết quả: {query} ({len(hits)})", description="\n".join(lines), color=DARK)
        await ctx.reply(embed=embed, mention_author=False)

    @vault.command(name="get")
    async def vault_get(self, ctx: commands.Context, item_id: int) -> None:
        item = next((x for x in self.items if int(x.get("id", 0)) == item_id), None)
        if not item:
            return await ctx.reply(f"Không thấy `#{item_id}`.", mention_author=False)
        embed = discord.Embed(
            title=f"#{item['id']} · {item['tag']}",
            description=item["text"][:4000],
            color=DARK,
        )
        embed.set_footer(text=item.get("at", ""))
        await ctx.reply(embed=embed, mention_author=False)

    @vault.command(name="list")
    async def vault_list(self, ctx: commands.Context) -> None:
        if not self.items:
            return await ctx.reply("Kho note đang trống.", mention_author=False)
        lines = [
            f"`#{x['id']}` **{x['tag']}** · {x['text'][:65]}{'...' if len(x['text']) > 65 else ''}"
            for x in self.items[-20:]
        ]
        embed = discord.Embed(title=f"Vault ({len(self.items)} note)", description="\n".join(lines), color=DARK)
        await ctx.reply(embed=embed, mention_author=False)

    @vault.command(name="del")
    async def vault_del(self, ctx: commands.Context, item_id: int) -> None:
        before = len(self.items)
        self.items = [x for x in self.items if int(x.get("id", 0)) != item_id]
        if len(self.items) == before:
            return await ctx.reply(f"Không thấy `#{item_id}`.", mention_author=False)
        _save(self.items)
        await ctx.reply(f"Đã xoá `#{item_id}`.", mention_author=False)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(OwnerVault(bot))

"""Tự động đồng bộ toàn bộ lệnh Owner (t!ohelp) vào #huong-dan-owner (chỉ Owner)."""
from __future__ import annotations

import asyncio
import datetime as dt

import discord
import hashlib
from discord.ext import commands, tasks

OWNER_ID = 1278867909229285448
GUILD_HINT_NAME = "/secret*thx"
CH_NAME = "huong-dan-owner"
CAT_NAME = "QUÁN TRÀ"
VN_TZ = dt.timezone(dt.timedelta(hours=7))
DARK = 0x2B2D31


def _build_owner_embeds(bot: commands.Bot) -> list[discord.Embed]:
    from cogs import help as H

    grouped: dict[str, list[commands.Command]] = {}
    for cmd in sorted(bot.commands, key=lambda c: (c.cog_name or "Khác", c.name)):
        if H._is_owner_cmd(cmd):
            grouped.setdefault(cmd.cog_name or "Khác", []).append(cmd)

    total_cmds = sum(len(v) for v in grouped.values())
    now_str = dt.datetime.now(VN_TZ).strftime("%d/%m/%Y %H:%M")

    sections: list[str] = []
    for cog_name in sorted(grouped.keys()):
        cmds = grouped[cog_name]
        lines = [f"**{cog_name}** ({len(cmds)})"]
        for c in cmds:
            doc = (c.short_doc or "").strip()
            if doc.lower().startswith("(owner)"):
                doc = doc[7:].strip()
            elif doc.lower().startswith("[owner]"):
                doc = doc[7:].strip()
            if doc:
                lines.append(f"`t!{c.name}` — {doc[:90]}")
            else:
                lines.append(f"`t!{c.name}`")
        sections.append("\n".join(lines))

    chunks: list[str] = []
    cur = ""
    for sec in sections:
        block = (cur + "\n\n" + sec) if cur else sec
        if len(block) > 3700:
            if cur:
                chunks.append(cur)
            cur = sec[:3700]
        else:
            cur = block
    if cur:
        chunks.append(cur)

    embeds: list[discord.Embed] = []
    total_pages = len(chunks)
    for idx, body in enumerate(chunks, start=1):
        title = (
            f"Danh sách lệnh Owner ({total_cmds} lệnh · {len(grouped)} cog)"
            if idx == 1
            else f"Danh sách lệnh Owner ({idx}/{total_pages})"
        )
        e = discord.Embed(title=title, description=body, color=DARK)
        if idx == total_pages:
            e.set_footer(text=f"Tự đồng bộ từ t!ohelp · {now_str} · Gõ t!odoc để cập nhật lại")
        embeds.append(e)
    return embeds


async def _find_or_create_ch(bot: commands.Bot, guild: discord.Guild | None = None) -> discord.TextChannel | None:
    target_g = guild
    if not target_g:
        for g in bot.guilds:
            if discord.utils.get(g.text_channels, name=CH_NAME):
                target_g = g
                break
        if not target_g:
            target_g = discord.utils.get(bot.guilds, name=GUILD_HINT_NAME)
    if not target_g:
        return None
    ch = discord.utils.get(target_g.text_channels, name=CH_NAME)
    if ch:
        return ch
    cat = discord.utils.get(target_g.categories, name=CAT_NAME)
    ow = {target_g.default_role: discord.PermissionOverwrite(view_channel=False)}
    return await target_g.create_text_channel(CH_NAME, category=cat, overwrites=ow)


class OwnerDocSync(commands.Cog, name="OwnerDocSync"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._did_boot_sync = False
        self._last_hash = ''
        self._watch.start()


    def cog_unload(self) -> None:
        self._watch.cancel()

    def _owner_sig(self) -> str:
        from cogs import help as H
        rows = sorted(
            f"{c.cog_name}:{c.name}:{(c.short_doc or '').strip()}"
            for c in self.bot.commands if H._is_owner_cmd(c)
        )
        return hashlib.sha1("\n".join(rows).encode("utf-8")).hexdigest()

    @tasks.loop(seconds=30)
    async def _watch(self) -> None:
        if not self.bot.is_ready():
            return
        sig = self._owner_sig()
        if sig != self._last_hash:
            self._last_hash = sig
            await self.sync_channel()

    @_watch.before_loop
    async def _before_watch(self) -> None:
        await self.bot.wait_until_ready()

    async def cog_check(self, ctx: commands.Context) -> bool:
        return ctx.author.id == OWNER_ID or await self.bot.is_owner(ctx.author)

    async def sync_channel(self, guild: discord.Guild | None = None) -> tuple[bool, str]:
        ch = await _find_or_create_ch(self.bot, guild)
        if not ch:
            return False, "Không tìm thấy server / kênh `#huong-dan-owner`."

        # 1. Bỏ ghim toàn bộ tin cũ
        try:
            for pm in await ch.pins():
                try:
                    await pm.unpin()
                except Exception:
                    pass
        except Exception:
            pass

        # 2. Xoá hết tin nhắn cũ trong kênh
        try:
            await ch.purge(limit=200)
        except Exception:
            async for m in ch.history(limit=200):
                try:
                    await m.delete()
                except Exception:
                    pass

        # 3. Gửi bản mới đầy đủ từ t!ohelp
        embeds = _build_owner_embeds(self.bot)
        sent = []
        for e in embeds:
            sent.append(await ch.send(embed=e))

        # 4. Ghim tin đầu tiên
        if sent:
            try:
                await sent[0].pin()
            except Exception:
                pass

        # 5. Xoá thông báo ghim tự động của Discord
        await asyncio.sleep(0.8)
        try:
            async for m in ch.history(limit=10):
                if m.type == discord.MessageType.pins_add:
                    await m.delete()
        except Exception:
            pass

        return True, f"Đã đồng bộ **{len(embeds)}** bảng lệnh Owner vào {ch.mention}."

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        if self._did_boot_sync:
            return
        self._did_boot_sync = True
        await asyncio.sleep(2)
        await self.sync_channel()

    @commands.command(name="odoc")
    async def odoc(self, ctx: commands.Context) -> None:
        """(Owner) Xoá cũ, gửi & ghim lại toàn bộ hướng dẫn lệnh Owner vào #huong-dan-owner."""
        ok, msg = await self.sync_channel(ctx.guild if ctx.guild and ctx.guild.name == GUILD_HINT_NAME else None)
        await ctx.reply(msg, mention_author=False)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(OwnerDocSync(bot))
"""Gửi/sửa tin nhắn bot ở kênh khác từ server riêng (chỉ Owner)."""
from __future__ import annotations

import discord
from discord.ext import commands

OWNER_ID = 1278867909229285448
DARK = 0x2B2D31


class OwnerRelay(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_check(self, ctx: commands.Context) -> bool:
        return ctx.author.id == OWNER_ID or await self.bot.is_owner(ctx.author)

    @commands.group(name="relay", invoke_without_command=True)
    async def relay(self, ctx: commands.Context, channel_id: int, *, content: str) -> None:
        ch = self.bot.get_channel(channel_id)
        if not isinstance(ch, (discord.TextChannel, discord.Thread)):
            return await ctx.reply("Không tìm thấy kênh văn bản/thread đó.", mention_author=False)
        msg = await ch.send(content)
        await ctx.reply(f"Đã gửi → {msg.jump_url}", mention_author=False)

    @relay.command(name="embed")
    async def relay_embed(self, ctx: commands.Context, channel_id: int, *, raw: str) -> None:
        ch = self.bot.get_channel(channel_id)
        if not isinstance(ch, (discord.TextChannel, discord.Thread)):
            return await ctx.reply("Không tìm thấy kênh văn bản/thread đó.", mention_author=False)
        if "|" in raw:
            title, desc = [x.strip() for x in raw.split("|", 1)]
        else:
            title, desc = "", raw.strip()
        embed = discord.Embed(title=title or None, description=desc or None, color=DARK)
        msg = await ch.send(embed=embed)
        await ctx.reply(f"Đã gửi embed → {msg.jump_url}", mention_author=False)

    @relay.command(name="reply")
    async def relay_reply(
        self,
        ctx: commands.Context,
        channel_id: int,
        message_id: int,
        *,
        content: str,
    ) -> None:
        ch = self.bot.get_channel(channel_id)
        if not isinstance(ch, (discord.TextChannel, discord.Thread)):
            return await ctx.reply("Không tìm thấy kênh.", mention_author=False)
        try:
            target = await ch.fetch_message(message_id)
        except Exception:
            return await ctx.reply("Không tìm thấy tin nhắn đó.", mention_author=False)
        msg = await target.reply(content, mention_author=False)
        await ctx.reply(f"Đã reply → {msg.jump_url}", mention_author=False)

    @relay.command(name="edit")
    async def relay_edit(
        self,
        ctx: commands.Context,
        channel_id: int,
        message_id: int,
        *,
        content: str,
    ) -> None:
        ch = self.bot.get_channel(channel_id)
        if not isinstance(ch, (discord.TextChannel, discord.Thread)):
            return await ctx.reply("Không tìm thấy kênh.", mention_author=False)
        try:
            target = await ch.fetch_message(message_id)
        except Exception:
            return await ctx.reply("Không tìm thấy tin nhắn.", mention_author=False)
        if target.author.id != self.bot.user.id:
            return await ctx.reply("Chỉ sửa được tin nhắn do bot gửi.", mention_author=False)
        await target.edit(content=content)
        await ctx.reply(f"Đã sửa → {target.jump_url}", mention_author=False)

    @relay.command(name="del")
    async def relay_del(self, ctx: commands.Context, channel_id: int, message_id: int) -> None:
        ch = self.bot.get_channel(channel_id)
        if not isinstance(ch, (discord.TextChannel, discord.Thread)):
            return await ctx.reply("Không tìm thấy kênh.", mention_author=False)
        try:
            target = await ch.fetch_message(message_id)
            await target.delete()
        except Exception as e:
            return await ctx.reply(f"Xoá lỗi: {e}", mention_author=False)
        await ctx.reply("Đã xoá tin nhắn.", mention_author=False)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(OwnerRelay(bot))

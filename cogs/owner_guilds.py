"""Quản lý danh sách server bot đang tham gia (chỉ Owner)."""
from __future__ import annotations

import discord
from discord.ext import commands

OWNER_ID = 1278867909229285448
DARK = 0x2B2D31


def _list_embed(bot: commands.Bot) -> discord.Embed:
    guilds = sorted(bot.guilds, key=lambda g: g.member_count or 0, reverse=True)
    lines = []
    for i, g in enumerate(guilds, start=1):
        owner_txt = f"<@{g.owner_id}> (`{g.owner_id}`)" if g.owner_id else "không rõ"
        lines.append(
            f"`{i}.` **{g.name}** · {g.member_count or 0} mem\n"
            f"   ID: `{g.id}` · Owner: {owner_txt}"
        )
    embed = discord.Embed(
        title=f"Danh sách server ({len(guilds)})",
        description="\n".join(lines)[:4000] if lines else "Bot chưa ở server nào.",
        color=DARK,
    )
    embed.set_footer(text="Chọn server bên dưới để tạo invite hoặc rời")
    return embed


def _detail_embed(g: discord.Guild) -> discord.Embed:
    owner_txt = f"<@{g.owner_id}> (`{g.owner_id}`)" if g.owner_id else "không rõ"
    me = g.me
    joined = discord.utils.format_dt(me.joined_at, "d") if me and me.joined_at else "?"
    lines = [
        f"ID: `{g.id}`",
        f"Owner: {owner_txt}",
        f"Thành viên: **{g.member_count or 0}**",
        f"Kênh text: {len(g.text_channels)} · Voice: {len(g.voice_channels)}",
        f"Bot vào ngày: {joined}",
    ]
    embed = discord.Embed(title=g.name, description="\n".join(lines), color=DARK)
    if g.icon:
        embed.set_thumbnail(url=g.icon.url)
    return embed


class ConfirmLeaveView(discord.ui.View):
    def __init__(self, author_id: int, guild: discord.Guild, back_view: "GuildsView"):
        super().__init__(timeout=60)
        self.author_id = author_id
        self.guild = guild
        self.back_view = back_view

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return interaction.user.id == self.author_id

    @discord.ui.button(label="Xác nhận rời", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        name = self.guild.name
        try:
            await self.guild.leave()
            await interaction.response.edit_message(
                content=f"Đã rời server **{name}**.",
                embed=_list_embed(self.back_view.bot),
                view=GuildsView(self.back_view.bot, self.author_id),
            )
        except Exception as e:
            await interaction.response.send_message(f"Rời server lỗi: {e}", ephemeral=True)

    @discord.ui.button(label="Hủy", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await interaction.response.edit_message(
            content=None,
            embed=_detail_embed(self.guild),
            view=GuildDetailView(self.back_view.bot, self.author_id, self.guild),
        )


class GuildDetailView(discord.ui.View):
    def __init__(self, bot: commands.Bot, author_id: int, guild: discord.Guild):
        super().__init__(timeout=180)
        self.bot = bot
        self.author_id = author_id
        self.guild = guild

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return interaction.user.id == self.author_id

    @discord.ui.button(label="Tạo invite (1h)", style=discord.ButtonStyle.primary)
    async def make_invite(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        me = self.guild.me
        if not me:
            return await interaction.response.send_message("Không lấy được quyền bot trong server này.", ephemeral=True)
        ch = next(
            (c for c in self.guild.text_channels if c.permissions_for(me).create_instant_invite),
            None,
        )
        if not ch:
            return await interaction.response.send_message("Bot không có quyền tạo invite ở kênh nào.", ephemeral=True)
        try:
            inv = await ch.create_invite(max_age=3600, max_uses=1, reason="Owner check via t!oguilds")
            await interaction.response.send_message(
                f"Invite 1 lần (hết hạn sau 1h) cho **{self.guild.name}**:\n{inv.url}",
                ephemeral=True,
            )
        except Exception as e:
            await interaction.response.send_message(f"Tạo invite lỗi: {e}", ephemeral=True)

    @discord.ui.button(label="Rời server", style=discord.ButtonStyle.danger)
    async def leave_btn(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await interaction.response.edit_message(
            content=f"Chắc chắn cho bot rời **{self.guild.name}** (`{self.guild.id}`)?",
            embed=None,
            view=ConfirmLeaveView(self.author_id, self.guild, GuildsView(self.bot, self.author_id)),
        )

    @discord.ui.button(label="Quay lại", style=discord.ButtonStyle.secondary)
    async def back_btn(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await interaction.response.edit_message(
            content=None,
            embed=_list_embed(self.bot),
            view=GuildsView(self.bot, self.author_id),
        )


class GuildSelect(discord.ui.Select):
    def __init__(self, bot: commands.Bot, author_id: int):
        self.bot = bot
        self.author_id = author_id
        guilds = sorted(bot.guilds, key=lambda g: g.member_count or 0, reverse=True)[:25]
        options = [
            discord.SelectOption(
                label=g.name[:95],
                value=str(g.id),
                description=f"{g.member_count or 0} mem · ID {g.id}"[:95],
            )
            for g in guilds
        ]
        super().__init__(placeholder="Chọn server để xem chi tiết...", options=options)

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.author_id:
            return
        g = self.bot.get_guild(int(self.values[0]))
        if not g:
            return await interaction.response.send_message("Không còn thấy server này.", ephemeral=True)
        await interaction.response.edit_message(
            content=None,
            embed=_detail_embed(g),
            view=GuildDetailView(self.bot, self.author_id, g),
        )


class GuildsView(discord.ui.View):
    def __init__(self, bot: commands.Bot, author_id: int):
        super().__init__(timeout=180)
        self.bot = bot
        self.author_id = author_id
        if bot.guilds:
            self.add_item(GuildSelect(bot, author_id))


class OwnerGuilds(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_check(self, ctx: commands.Context) -> bool:
        return ctx.author.id == OWNER_ID or await self.bot.is_owner(ctx.author)

    @commands.command(name="oguilds")
    async def oguilds(self, ctx: commands.Context) -> None:
        """(Owner) Xem danh sách server bot đang ở, tạo invite hoặc rời server."""
        await ctx.reply(
            embed=_list_embed(self.bot),
            view=GuildsView(self.bot, ctx.author.id),
            mention_author=False,
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(OwnerGuilds(bot))

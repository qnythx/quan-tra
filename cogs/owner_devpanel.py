"""Panel nút + dropdown quản lý toàn bộ cog & restart bot (chỉ Owner)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import discord
from discord.ext import commands

OWNER_ID = 1278867909229285448
COGS_DIR = Path(__file__).resolve().parent
DARK = 0x2B2D31
PER_PAGE = 25


def _all_cog_names() -> list[str]:
    return sorted(
        p.stem for p in COGS_DIR.glob("*.py")
        if p.is_file() and not p.name.startswith("_")
    )


def _panel_embed(bot: commands.Bot, names: list[str], page: int, selected: str | None, note: str = "") -> discord.Embed:
    total_pages = max(1, (len(names) + PER_PAGE - 1) // PER_PAGE)
    loaded = sum(1 for n in names if f"cogs.{n}" in bot.extensions)
    desc = f"Tổng file: **{len(names)}** · Đang nạp: **{loaded}** · Trang **{page + 1}/{total_pages}**"
    if selected:
        st = "đang chạy" if f"cogs.{selected}" in bot.extensions else "chưa nạp"
        desc += f"\nĐang chọn: `cogs.{selected}` ({st})"
    if note:
        desc += f"\n\n{note}"
    return discord.Embed(title="Dev Panel", description=desc, color=DARK)


class CogSelect(discord.ui.Select):
    def __init__(self, view: "DevPanelView", names: list[str]):
        self.panel = view
        start = view.page * PER_PAGE
        chunk = names[start:start + PER_PAGE]
        options = []
        for n in chunk:
            on = f"cogs.{n}" in view.bot.extensions
            options.append(
                discord.SelectOption(
                    label=n[:95],
                    value=n,
                    description="đang chạy" if on else "chưa nạp",
                    default=(n == view.selected),
                )
            )
        if not options:
            options.append(discord.SelectOption(label="Trống", value="__none__"))
        super().__init__(placeholder="Chọn cog để thao tác...", options=options, row=0)

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.panel.author_id:
            return
        if self.values[0] != "__none__":
            self.panel.selected = self.values[0]
        self.panel._rebuild()
        await interaction.response.edit_message(
            embed=_panel_embed(self.panel.bot, self.panel.names, self.panel.page, self.panel.selected),
            view=self.panel,
        )


class RestartConfirmView(discord.ui.View):
    def __init__(self, author_id: int, back: "DevPanelView"):
        super().__init__(timeout=45)
        self.author_id = author_id
        self.back = back

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return interaction.user.id == self.author_id

    @discord.ui.button(label="Xác nhận Restart", style=discord.ButtonStyle.danger)
    async def ok(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await interaction.response.edit_message(content="Đang khởi động lại bot...", embed=None, view=None)
        os.execv(sys.executable, [sys.executable] + sys.argv)

    @discord.ui.button(label="Hủy", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await interaction.response.edit_message(
            content=None,
            embed=_panel_embed(self.back.bot, self.back.names, self.back.page, self.back.selected),
            view=self.back,
        )


class DevPanelView(discord.ui.View):
    def __init__(self, bot: commands.Bot, author_id: int):
        super().__init__(timeout=300)
        self.bot = bot
        self.author_id = author_id
        self.names = _all_cog_names()
        self.page = 0
        self.selected: str | None = self.names[0] if self.names else None
        self._rebuild()

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return interaction.user.id == self.author_id

    def _rebuild(self) -> None:
        self.clear_items()
        self.names = _all_cog_names()
        total_pages = max(1, (len(self.names) + PER_PAGE - 1) // PER_PAGE)
        self.page = max(0, min(self.page, total_pages - 1))
        self.add_item(CogSelect(self, self.names))

        b_prev = discord.ui.Button(label="◀", style=discord.ButtonStyle.secondary, row=1, disabled=self.page == 0)
        b_next = discord.ui.Button(label="▶", style=discord.ButtonStyle.secondary, row=1, disabled=self.page >= total_pages - 1)
        b_reload = discord.ui.Button(label="Reload", style=discord.ButtonStyle.primary, row=1)
        b_load = discord.ui.Button(label="Load", style=discord.ButtonStyle.success, row=1)
        b_unload = discord.ui.Button(label="Unload", style=discord.ButtonStyle.danger, row=1)
        b_restart = discord.ui.Button(label="Restart bot", style=discord.ButtonStyle.danger, row=2)

        b_prev.callback = self._on_prev
        b_next.callback = self._on_next
        b_reload.callback = self._on_reload
        b_load.callback = self._on_load
        b_unload.callback = self._on_unload
        b_restart.callback = self._on_restart

        for b in (b_prev, b_next, b_reload, b_load, b_unload, b_restart):
            self.add_item(b)

    async def _on_prev(self, interaction: discord.Interaction) -> None:
        self.page -= 1
        self._rebuild()
        await interaction.response.edit_message(
            embed=_panel_embed(self.bot, self.names, self.page, self.selected), view=self
        )

    async def _on_next(self, interaction: discord.Interaction) -> None:
        self.page += 1
        self._rebuild()
        await interaction.response.edit_message(
            embed=_panel_embed(self.bot, self.names, self.page, self.selected), view=self
        )

    async def _on_reload(self, interaction: discord.Interaction) -> None:
        if not self.selected:
            return
        ext = f"cogs.{self.selected}"
        try:
            await (self.bot.reload_extension(ext) if ext in self.bot.extensions else self.bot.load_extension(ext))
            note = f"Đã reload `{ext}`."
        except Exception as e:
            note = f"Lỗi reload `{ext}`: `{str(e)[:400]}`"
        self._rebuild()
        await interaction.response.edit_message(
            embed=_panel_embed(self.bot, self.names, self.page, self.selected, note), view=self
        )

    async def _on_load(self, interaction: discord.Interaction) -> None:
        if not self.selected:
            return
        ext = f"cogs.{self.selected}"
        try:
            if ext in self.bot.extensions:
                note = f"`{ext}` đang chạy sẵn."
            else:
                await self.bot.load_extension(ext)
                note = f"Đã load `{ext}`."
        except Exception as e:
            note = f"Lỗi load `{ext}`: `{str(e)[:400]}`"
        self._rebuild()
        await interaction.response.edit_message(
            embed=_panel_embed(self.bot, self.names, self.page, self.selected, note), view=self
        )

    async def _on_unload(self, interaction: discord.Interaction) -> None:
        if not self.selected:
            return
        if self.selected == "owner_devpanel":
            note = "Không tự unload `cogs.owner_devpanel` từ chính panel."
        else:
            ext = f"cogs.{self.selected}"
            try:
                if ext not in self.bot.extensions:
                    note = f"`{ext}` đang tắt sẵn."
                else:
                    await self.bot.unload_extension(ext)
                    note = f"Đã unload `{ext}`."
            except Exception as e:
                note = f"Lỗi unload `{ext}`: `{str(e)[:400]}`"
        self._rebuild()
        await interaction.response.edit_message(
            embed=_panel_embed(self.bot, self.names, self.page, self.selected, note), view=self
        )

    async def _on_restart(self, interaction: discord.Interaction) -> None:
        await interaction.response.edit_message(
            content="Xác nhận khởi động lại toàn bộ bot?",
            embed=None,
            view=RestartConfirmView(self.author_id, self),
        )


class OwnerDevPanel(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_check(self, ctx: commands.Context) -> bool:
        return ctx.author.id == OWNER_ID or await self.bot.is_owner(ctx.author)

    @commands.command(name="devpanel")
    async def devpanel(self, ctx: commands.Context) -> None:
        """(Owner) Mở bảng điều khiển Reload/Load/Unload cog và Restart bot."""
        view = DevPanelView(self.bot, ctx.author.id)
        await ctx.reply(
            embed=_panel_embed(self.bot, view.names, view.page, view.selected),
            view=view,
            mention_author=False,
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(OwnerDevPanel(bot))

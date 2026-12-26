from __future__ import annotations

import asyncio
import json
import os
import shutil

import discord
from discord.ext import commands

STICKY_FILE = "json/sticky_messages.json"


class StickyEditModal(discord.ui.Modal, title="Cấu Hình Sticky Message"):
    title_in = discord.ui.TextInput(label="Tiêu đề Embed (bỏ trống nếu chỉ gửi chữ)", required=False, max_length=120)
    content_in = discord.ui.TextInput(label="Nội dung Sticky Message", style=discord.TextStyle.paragraph, max_length=1500)

    def __init__(self, cog: "StickyCog", channel_id: int, cur_title: str, cur_content: str):
        super().__init__()
        self.cog = cog
        self.channel_id = channel_id
        self.title_in.default = cur_title
        self.content_in.default = cur_content

    async def on_submit(self, interaction: discord.Interaction):
        ch_cfg = self.cog.stickies.setdefault(str(self.channel_id), {})
        ch_cfg["title"] = self.title_in.value.strip()
        ch_cfg["content"] = self.content_in.value.strip()
        ch_cfg["enabled"] = True
        ch_cfg.setdefault("last_msg_id", None)
        self.cog.save()
        await interaction.response.edit_message(
            embed=self.cog.build_setup_embed(interaction.guild, self.channel_id),
            view=StickySetupView(self.cog, interaction.user.id, self.channel_id),
        )
        await self.cog.repost_sticky(interaction.guild.get_channel(self.channel_id))


class StickySetupView(discord.ui.View):
    def __init__(self, cog: "StickyCog", author_id: int, target_channel_id: int):
        super().__init__(timeout=240)
        self.cog = cog
        self.author_id = author_id
        self.target_channel_id = target_channel_id

    async def _guard(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id and not interaction.user.guild_permissions.manage_messages:
            await interaction.response.send_message("❌ Bạn cần quyền **Manage Messages** để chỉnh Sticky.", ephemeral=True)
            return False
        return True

    @discord.ui.select(
        cls=discord.ui.ChannelSelect,
        channel_types=[discord.ChannelType.text],
        placeholder="📌 Chọn kênh gắn Sticky Message...",
        min_values=1,
        max_values=1,
        row=0,
    )
    async def sel_channel(self, interaction: discord.Interaction, select: discord.ui.ChannelSelect):
        if not await self._guard(interaction):
            return
        self.target_channel_id = select.values[0].id
        await interaction.response.edit_message(embed=self.cog.build_setup_embed(interaction.guild, self.target_channel_id), view=self)

    @discord.ui.button(label="Đặt / Sửa Nội Dung", emoji="✏️", style=discord.ButtonStyle.primary, row=1)
    async def btn_edit(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        cur = self.cog.stickies.get(str(self.target_channel_id), {})
        await interaction.response.send_modal(
            StickyEditModal(self.cog, self.target_channel_id, cur.get("title", "📌 Ghim Kênh"), cur.get("content", ""))
        )

    @discord.ui.button(label="Bật / Tắt", emoji="🔘", style=discord.ButtonStyle.success, row=1)
    async def btn_toggle(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        cur = self.cog.stickies.get(str(self.target_channel_id))
        if not cur or not cur.get("content"):
            return await interaction.response.send_message("❌ Hãy đặt nội dung Sticky trước.", ephemeral=True)
        cur["enabled"] = not cur.get("enabled", True)
        self.cog.save()
        await interaction.response.edit_message(embed=self.cog.build_setup_embed(interaction.guild, self.target_channel_id), view=self)
        if cur["enabled"]:
            await self.cog.repost_sticky(interaction.guild.get_channel(self.target_channel_id))

    @discord.ui.button(label="Xóa Sticky Kênh Này", emoji="🗑️", style=discord.ButtonStyle.danger, row=1)
    async def btn_del(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        cur = self.cog.stickies.pop(str(self.target_channel_id), None)
        self.cog.save()
        await interaction.response.edit_message(embed=self.cog.build_setup_embed(interaction.guild, self.target_channel_id), view=self)
        if cur and cur.get("last_msg_id"):
            ch = interaction.guild.get_channel(self.target_channel_id)
            if ch:
                try:
                    m = await ch.fetch_message(cur["last_msg_id"])
                    await m.delete()
                except discord.HTTPException:
                    pass


class StickyCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        cache = getattr(bot, "_sticky_cache", None)
        if isinstance(cache, dict):
            self.stickies: dict[str, dict] = cache
        else:
            self.stickies: dict[str, dict] = {}
            self.load()
            bot._sticky_cache = self.stickies
        self._pending: dict[int, asyncio.Task] = {}

    def load(self):
        if os.path.exists(STICKY_FILE):
            try:
                with open(STICKY_FILE, "r", encoding="utf-8") as f:
                    d = json.load(f)
                if isinstance(d, dict):
                    self.stickies = d
            except Exception:
                self.stickies = {}

    def save(self):
        try:
            if shutil.disk_usage(".").free < 65536:
                return
            self.bot._sticky_cache = self.stickies
            tmp = STICKY_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.stickies, f, indent=2, ensure_ascii=False)
            os.replace(tmp, STICKY_FILE)
        except Exception:
            pass

    async def cog_unload(self):
        self.save()
        for t in self._pending.values():
            t.cancel()

    def build_setup_embed(self, guild: discord.Guild, channel_id: int) -> discord.Embed:
        ch = guild.get_channel(channel_id)
        cur = self.stickies.get(str(channel_id), {})
        embed = discord.Embed(
            title="📌 Menu Setup Sticky Message",
            description=f"Đang cấu hình cho kênh: {ch.mention if ch else f'`{channel_id}`'}",
            color=discord.Color.gold(),
        )
        embed.add_field(name="Trạng thái", value="✅ Đang bật" if cur.get("enabled") else "❌ Đang tắt / Chưa cài", inline=True)
        embed.add_field(name="Tiêu đề", value=cur.get("title") or "`Không có`", inline=True)
        embed.add_field(name="Nội dung", value=(cur.get("content") or "`Chưa đặt`")[:800], inline=False)
        return embed

    async def repost_sticky(self, channel: discord.TextChannel | None):
        if not isinstance(channel, discord.TextChannel):
            return
        cur = self.stickies.get(str(channel.id))
        if not cur or not cur.get("enabled") or not cur.get("content"):
            return
        old_id = cur.get("last_msg_id")
        if old_id:
            try:
                old_msg = await channel.fetch_message(old_id)
                await old_msg.delete()
            except discord.HTTPException:
                pass
        try:
            if cur.get("title"):
                emb = discord.Embed(title=cur["title"][:256], description=cur["content"][:4000], color=discord.Color.gold())
                sent = await channel.send(embed=emb)
            else:
                sent = await channel.send(cur["content"][:2000])
            cur["last_msg_id"] = sent.id
            self.save()
        except discord.HTTPException:
            pass

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        cur = self.stickies.get(str(message.channel.id))
        if not cur or not cur.get("enabled") or not cur.get("content"):
            return
        if message.id == cur.get("last_msg_id"):
            return
        old_t = self._pending.get(message.channel.id)
        if old_t and not old_t.done():
            old_t.cancel()

        async def _debounced():
            await asyncio.sleep(3.0)
            await self.repost_sticky(message.channel)

        self._pending[message.channel.id] = asyncio.create_task(_debounced())

    @commands.hybrid_command(name="stickysetup", aliases=["stickymenu", "sticky"])
    @commands.has_permissions(manage_messages=True)
    @commands.guild_only()
    async def stickysetup(self, ctx):
        """(Admin) Mở menu cài đặt Sticky Message cho các kênh."""
        await ctx.send(embed=self.build_setup_embed(ctx.guild, ctx.channel.id), view=StickySetupView(self, ctx.author.id, ctx.channel.id))


async def setup(bot):
    await bot.add_cog(StickyCog(bot))

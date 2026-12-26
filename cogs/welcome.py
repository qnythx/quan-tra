from __future__ import annotations

import json
import os
import shutil

import discord
from discord.ext import commands

WELCOME_FILE = "json/welcome_config.json"

DEFAULT_CFG = {
    "welcome_enabled": False,
    "welcome_channel_id": None,
    "welcome_title": "👋 Chào Mừng Thành Viên Mới!",
    "welcome_msg": "Chào mừng {user} đã đến với **{server}**! Hiện server có **{membercount}** thành viên.",
    "goodbye_enabled": False,
    "goodbye_channel_id": None,
    "goodbye_title": "👋 Tạm Biệt Thành Viên",
    "goodbye_msg": "Tạm biệt **{username}** đã rời **{server}**. Hẹn gặp lại!",
    "dm_enabled": False,
    "dm_title": "📩 Chào Mừng Đến Với {server}",
    "dm_msg": "Xin chào {user}! Cảm ơn bạn đã tham gia **{server}**. Chúc bạn vui vẻ!",
}


def _fmt_text(tmpl: str, member: discord.Member) -> str:
    return (
        tmpl.replace("{user}", member.mention)
        .replace("{username}", member.display_name)
        .replace("{server}", member.guild.name)
        .replace("{membercount}", str(member.guild.member_count or len(member.guild.members)))
    )


class WelcomeEditModal(discord.ui.Modal, title="Sửa Nội Dung Chào Mừng (Server)"):
    title_in = discord.ui.TextInput(label="Tiêu đề Embed", max_length=120)
    msg_in = discord.ui.TextInput(label="Nội dung ({user}, {server}, {membercount})", style=discord.TextStyle.paragraph, max_length=1000)

    def __init__(self, cog: "WelcomeCog", guild_id: int, cfg: dict):
        super().__init__()
        self.cog = cog
        self.guild_id = guild_id
        self.title_in.default = cfg["welcome_title"]
        self.msg_in.default = cfg["welcome_msg"]

    async def on_submit(self, interaction: discord.Interaction):
        cfg = self.cog.get_cfg(self.guild_id)
        cfg["welcome_title"] = self.title_in.value.strip() or DEFAULT_CFG["welcome_title"]
        cfg["welcome_msg"] = self.msg_in.value.strip() or DEFAULT_CFG["welcome_msg"]
        self.cog.save()
        await interaction.response.edit_message(embed=self.cog.build_embed(interaction.guild, "welcome"))


class GoodbyeEditModal(discord.ui.Modal, title="Sửa Nội Dung Tạm Biệt"):
    title_in = discord.ui.TextInput(label="Tiêu đề Embed", max_length=120)
    msg_in = discord.ui.TextInput(label="Nội dung ({user}, {server}, {membercount})", style=discord.TextStyle.paragraph, max_length=1000)

    def __init__(self, cog: "WelcomeCog", guild_id: int, cfg: dict):
        super().__init__()
        self.cog = cog
        self.guild_id = guild_id
        self.title_in.default = cfg["goodbye_title"]
        self.msg_in.default = cfg["goodbye_msg"]

    async def on_submit(self, interaction: discord.Interaction):
        cfg = self.cog.get_cfg(self.guild_id)
        cfg["goodbye_title"] = self.title_in.value.strip() or DEFAULT_CFG["goodbye_title"]
        cfg["goodbye_msg"] = self.msg_in.value.strip() or DEFAULT_CFG["goodbye_msg"]
        self.cog.save()
        await interaction.response.edit_message(embed=self.cog.build_embed(interaction.guild, "goodbye"))


class DMEditModal(discord.ui.Modal, title="Sửa Nội Dung Chào Mừng DM Riêng"):
    title_in = discord.ui.TextInput(label="Tiêu đề Embed DM", max_length=120)
    msg_in = discord.ui.TextInput(label="Nội dung DM ({user}, {username}, {server})", style=discord.TextStyle.paragraph, max_length=1000)

    def __init__(self, cog: "WelcomeCog", guild_id: int, cfg: dict):
        super().__init__()
        self.cog = cog
        self.guild_id = guild_id
        self.title_in.default = cfg["dm_title"]
        self.msg_in.default = cfg["dm_msg"]

    async def on_submit(self, interaction: discord.Interaction):
        cfg = self.cog.get_cfg(self.guild_id)
        cfg["dm_title"] = self.title_in.value.strip() or DEFAULT_CFG["dm_title"]
        cfg["dm_msg"] = self.msg_in.value.strip() or DEFAULT_CFG["dm_msg"]
        self.cog.save()
        await interaction.response.edit_message(embed=self.cog.build_embed(interaction.guild, "dm"))


class WelcomeSetupView(discord.ui.View):
    def __init__(self, cog: "WelcomeCog", author_id: int, mode: str = "welcome"):
        super().__init__(timeout=300)
        self.cog = cog
        self.author_id = author_id
        self.mode = mode  # "welcome" | "goodbye" | "dm"

    async def _guard(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id and not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("❌ Chỉ Admin mới được chỉnh cài đặt này.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Tab: Chào Mừng", emoji="👋", style=discord.ButtonStyle.primary, row=0)
    async def tab_welcome(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        self.mode = "welcome"
        await interaction.response.edit_message(embed=self.cog.build_embed(interaction.guild, self.mode), view=self)

    @discord.ui.button(label="Tab: Tạm Biệt", emoji="🚪", style=discord.ButtonStyle.primary, row=0)
    async def tab_goodbye(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        self.mode = "goodbye"
        await interaction.response.edit_message(embed=self.cog.build_embed(interaction.guild, self.mode), view=self)

    @discord.ui.button(label="Tab: Welcome DM", emoji="📩", style=discord.ButtonStyle.primary, row=0)
    async def tab_dm(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        self.mode = "dm"
        await interaction.response.edit_message(embed=self.cog.build_embed(interaction.guild, self.mode), view=self)

    @discord.ui.select(
        cls=discord.ui.ChannelSelect,
        channel_types=[discord.ChannelType.text],
        placeholder="📌 Chọn kênh gửi thông báo (cho tab Chào Mừng / Tạm Biệt)...",
        min_values=0,
        max_values=1,
        row=1,
    )
    async def sel_channel(self, interaction: discord.Interaction, select: discord.ui.ChannelSelect):
        if not await self._guard(interaction):
            return
        if self.mode == "dm":
            return await interaction.response.send_message("ℹ️ Tab **Welcome DM** gửi tin nhắn riêng, không cần chọn kênh.", ephemeral=True)
        cfg = self.cog.get_cfg(interaction.guild_id)
        key = "welcome_channel_id" if self.mode == "welcome" else "goodbye_channel_id"
        cfg[key] = select.values[0].id if select.values else None
        self.cog.save()
        await interaction.response.edit_message(embed=self.cog.build_embed(interaction.guild, self.mode), view=self)

    @discord.ui.button(label="Bật / Tắt Mục Này", emoji="🔘", style=discord.ButtonStyle.success, row=2)
    async def btn_toggle(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        cfg = self.cog.get_cfg(interaction.guild_id)
        key = {"welcome": "welcome_enabled", "goodbye": "goodbye_enabled", "dm": "dm_enabled"}[self.mode]
        cfg[key] = not cfg[key]
        self.cog.save()
        await interaction.response.edit_message(embed=self.cog.build_embed(interaction.guild, self.mode), view=self)

    @discord.ui.button(label="Sửa Nội Dung", emoji="✏️", style=discord.ButtonStyle.secondary, row=2)
    async def btn_edit(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        cfg = self.cog.get_cfg(interaction.guild_id)
        if self.mode == "welcome":
            await interaction.response.send_modal(WelcomeEditModal(self.cog, interaction.guild_id, cfg))
        elif self.mode == "goodbye":
            await interaction.response.send_modal(GoodbyeEditModal(self.cog, interaction.guild_id, cfg))
        else:
            await interaction.response.send_modal(DMEditModal(self.cog, interaction.guild_id, cfg))

    @discord.ui.button(label="Chạy Thử", emoji="🧪", style=discord.ButtonStyle.secondary, row=2)
    async def btn_test(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        if self.mode == "welcome":
            await self.cog.dispatch_welcome(interaction.user, force=True)
        elif self.mode == "goodbye":
            await self.cog.dispatch_goodbye(interaction.user, force=True)
        else:
            await self.cog.dispatch_dm(interaction.user, force=True)
        await interaction.followup.send(f"✅ Đã gửi thử thông báo **{self.mode}**!", ephemeral=True)


class WelcomeCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        cache = getattr(bot, "_welcome_cache", None)
        if isinstance(cache, dict):
            self.configs: dict[str, dict] = cache
        else:
            self.configs: dict[str, dict] = {}
            self.load()
            bot._welcome_cache = self.configs

    def load(self):
        if os.path.exists(WELCOME_FILE):
            try:
                with open(WELCOME_FILE, "r", encoding="utf-8") as f:
                    d = json.load(f)
                if isinstance(d, dict):
                    self.configs = d
            except Exception:
                self.configs = {}

    def save(self):
        try:
            if shutil.disk_usage(".").free < 65536:
                return
            self.bot._welcome_cache = self.configs
            tmp = WELCOME_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.configs, f, indent=2, ensure_ascii=False)
            os.replace(tmp, WELCOME_FILE)
        except Exception:
            pass

    async def cog_unload(self):
        self.save()

    def get_cfg(self, guild_id: int) -> dict:
        gid = str(guild_id)
        if gid not in self.configs:
            self.configs[gid] = dict(DEFAULT_CFG)
        else:
            for k, v in DEFAULT_CFG.items():
                self.configs[gid].setdefault(k, v)
        return self.configs[gid]

    def build_embed(self, guild: discord.Guild, mode: str) -> discord.Embed:
        cfg = self.get_cfg(guild.id)
        labels = {"welcome": "👋 Cài Đặt Chào Mừng (Server)", "goodbye": "🚪 Cài Đặt Tạm Biệt", "dm": "📩 Cài Đặt Welcome DM Riêng"}
        embed = discord.Embed(title=labels[mode], color=discord.Color.green() if mode != "goodbye" else discord.Color.orange())
        if mode == "welcome":
            ch = guild.get_channel(cfg["welcome_channel_id"]) if cfg["welcome_channel_id"] else None
            embed.add_field(name="Trạng thái", value="✅ Đang bật" if cfg["welcome_enabled"] else "❌ Đang tắt", inline=True)
            embed.add_field(name="Kênh chào mừng", value=ch.mention if ch else "`Chưa chọn`", inline=True)
            embed.add_field(name="Tiêu đề", value=cfg["welcome_title"], inline=False)
            embed.add_field(name="Nội dung", value=cfg["welcome_msg"], inline=False)
        elif mode == "goodbye":
            ch = guild.get_channel(cfg["goodbye_channel_id"]) if cfg["goodbye_channel_id"] else None
            embed.add_field(name="Trạng thái", value="✅ Đang bật" if cfg["goodbye_enabled"] else "❌ Đang tắt", inline=True)
            embed.add_field(name="Kênh tạm biệt", value=ch.mention if ch else "`Chưa chọn`", inline=True)
            embed.add_field(name="Tiêu đề", value=cfg["goodbye_title"], inline=False)
            embed.add_field(name="Nội dung", value=cfg["goodbye_msg"], inline=False)
        else:
            embed.add_field(name="Trạng thái DM", value="✅ Đang bật" if cfg["dm_enabled"] else "❌ Đang tắt", inline=True)
            embed.add_field(name="Tiêu đề DM", value=cfg["dm_title"], inline=False)
            embed.add_field(name="Nội dung DM", value=cfg["dm_msg"], inline=False)
        embed.set_footer(text="Biến hỗ trợ: {user}, {username}, {server}, {membercount}")
        return embed

    async def dispatch_welcome(self, member: discord.Member, force: bool = False):
        cfg = self.get_cfg(member.guild.id)
        if (not cfg["welcome_enabled"] and not force) or not cfg["welcome_channel_id"]:
            return
        ch = member.guild.get_channel(cfg["welcome_channel_id"])
        if not isinstance(ch, discord.TextChannel):
            return
        emb = discord.Embed(
            title=_fmt_text(cfg["welcome_title"], member)[:256],
            description=_fmt_text(cfg["welcome_msg"], member)[:4000],
            color=discord.Color.green(),
        )
        emb.set_thumbnail(url=member.display_avatar.url)
        try:
            await ch.send(content=member.mention, embed=emb)
        except discord.HTTPException:
            pass

    async def dispatch_goodbye(self, member: discord.Member, force: bool = False):
        cfg = self.get_cfg(member.guild.id)
        if (not cfg["goodbye_enabled"] and not force) or not cfg["goodbye_channel_id"]:
            return
        ch = member.guild.get_channel(cfg["goodbye_channel_id"])
        if not isinstance(ch, discord.TextChannel):
            return
        emb = discord.Embed(
            title=_fmt_text(cfg["goodbye_title"], member)[:256],
            description=_fmt_text(cfg["goodbye_msg"], member)[:4000],
            color=discord.Color.orange(),
        )
        emb.set_thumbnail(url=member.display_avatar.url)
        try:
            await ch.send(embed=emb)
        except discord.HTTPException:
            pass

    async def dispatch_dm(self, member: discord.Member, force: bool = False):
        cfg = self.get_cfg(member.guild.id)
        if not cfg["dm_enabled"] and not force:
            return
        emb = discord.Embed(
            title=_fmt_text(cfg["dm_title"], member)[:256],
            description=_fmt_text(cfg["dm_msg"], member)[:4000],
            color=discord.Color.blurple(),
        )
        if member.guild.icon:
            emb.set_thumbnail(url=member.guild.icon.url)
        try:
            await member.send(embed=emb)
        except (discord.Forbidden, discord.HTTPException):
            pass

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        if member.bot:
            return
        await self.dispatch_welcome(member)
        await self.dispatch_dm(member)

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        if member.bot:
            return
        await self.dispatch_goodbye(member)

    @commands.hybrid_command(name="welcomesetup", aliases=["wsetup", "goodbyesetup"])
    @commands.has_permissions(administrator=True)
    @commands.guild_only()
    async def welcomesetup(self, ctx):
        """(Admin) Mở menu cài đặt riêng cho Chào mừng, Tạm biệt và Welcome DM."""
        await ctx.send(embed=self.build_embed(ctx.guild, "welcome"), view=WelcomeSetupView(self, ctx.author.id, "welcome"))


async def setup(bot):
    await bot.add_cog(WelcomeCog(bot))

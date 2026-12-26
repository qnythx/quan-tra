from __future__ import annotations

import asyncio
import json
import os
from typing import Optional

import discord
from discord.ext import commands

OWNER_ID = 1278867909229285448
CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "json", "announce_channels.json")
CONFIG_FILE = os.path.normpath(CONFIG_FILE)

WEBHOOK_SETUP_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "json", "announce_webhooks.json")
WEBHOOK_SETUP_FILE = os.path.normpath(WEBHOOK_SETUP_FILE)

WAIT_TIMEOUT = 300  # giây chờ owner gõ nội dung cần gửi
CANCEL_WORDS = {"huỷ", "hủy", "cancel", "huy"}
EMBED_DESC_LIMIT = 4000  # dưới giới hạn thật 4096 của Discord cho an toàn

# Loại dựng sẵn: alias -> (khóa chuẩn, tiêu đề hiển thị, màu)
PRESETS = {
    "tos": ("tos", "📜 Điều Khoản Dịch Vụ (TOS)", "blurple"),
    "dieukhoan": ("tos", "📜 Điều Khoản Dịch Vụ (TOS)", "blurple"),
    "terms": ("tos", "📜 Điều Khoản Dịch Vụ (TOS)", "blurple"),
    "rules": ("rules", "📋 Nội Quy Server", "red"),
    "noiquy": ("rules", "📋 Nội Quy Server", "red"),
    "quydinh": ("rules", "📋 Nội Quy Server", "red"),
    "pricing": ("pricing", "💰 Bảng Giá", "gold"),
    "price": ("pricing", "💰 Bảng Giá", "gold"),
    "gia": ("pricing", "💰 Bảng Giá", "gold"),
    "bangGIA": ("pricing", "💰 Bảng Giá", "gold"),
    "privacy": ("privacy", "🔒 Chính Sách Quyền Riêng Tư", "dark_teal"),
    "pricy": ("privacy", "🔒 Chính Sách Quyền Riêng Tư", "dark_teal"),
    "riengtu": ("privacy", "🔒 Chính Sách Quyền Riêng Tư", "dark_teal"),
    "baomat": ("privacy", "🔒 Chính Sách Quyền Riêng Tư", "dark_teal"),
    "quyenriengtu": ("privacy", "🔒 Chính Sách Quyền Riêng Tư", "dark_teal"),
}

COLOR_MAP = {
    "blurple": discord.Color.blurple(),
    "red": discord.Color.red(),
    "green": discord.Color.green(),
    "gold": discord.Color.gold(),
    "orange": discord.Color.orange(),
    "purple": discord.Color.purple(),
    "teal": discord.Color.teal(),
    "dark": discord.Color.dark_theme(),
}


def resolve_type(raw: str) -> tuple[str, str, str]:
    """Trả về (khóa_chuẩn, tiêu_đề, màu). Loại lạ -> dùng chính tên đó, màu mặc định."""
    key = raw.strip().lower()
    if key in PRESETS:
        return PRESETS[key]
    return key, f"📌 {raw.strip().capitalize()}", "blurple"


def make_color(name: str) -> discord.Color:
    key = name.strip().lower()
    if key in COLOR_MAP:
        return COLOR_MAP[key]
    if key.startswith("#") and len(key) == 7:
        try:
            return discord.Color(int(key[1:], 16))
        except ValueError:
            pass
    return getattr(discord.Color, key, discord.Color.blurple)()


def owner_only():
    async def predicate(ctx):
        return ctx.author.id == OWNER_ID

    return commands.check(predicate)


class WebhookSetupModal(discord.ui.Modal, title="⚙️ Setup Webhook Custom"):
    wh_name = discord.ui.TextInput(
        label="Tên Webhook hiển thị",
        placeholder="VD: Quán Trà Thông Báo",
        required=True,
        max_length=80,
    )
    wh_avatar = discord.ui.TextInput(
        label="Link Avatar Webhook (bỏ trống = mặc định)",
        placeholder="https://...",
        required=False,
        max_length=500,
    )
    send_mode = discord.ui.TextInput(
        label="Kiểu gửi (text hoặc embed)",
        placeholder="text hoặc embed",
        required=True,
        max_length=10,
    )
    embed_color = discord.ui.TextInput(
        label="Màu Embed (blurple, red, gold, #ff5500...)",
        placeholder="blurple",
        required=False,
        max_length=20,
    )

    def __init__(self, view: "AnnouncePanelView"):
        super().__init__()
        self.panel_view = view
        self.wh_name.default = view.setup_data.get("webhook_name", "Quán Trà Thông Báo")
        self.wh_avatar.default = view.setup_data.get("webhook_avatar", "")
        self.send_mode.default = view.setup_data.get("send_mode", "text")
        self.embed_color.default = view.setup_data.get("embed_color", "blurple")

    async def on_submit(self, interaction: discord.Interaction):
        mode = self.send_mode.value.strip().lower()
        if mode not in {"text", "embed"}:
            mode = "text"

        avatar_val = self.wh_avatar.value.strip()
        if avatar_val and not (avatar_val.startswith("http://") or avatar_val.startswith("https://")):
            return await interaction.response.send_message(
                "❌ Link avatar phải bắt đầu bằng `http://` hoặc `https://`.",
                ephemeral=True,
            )

        self.panel_view.setup_data["webhook_name"] = self.wh_name.value.strip() or "Quán Trà Thông Báo"
        self.panel_view.setup_data["webhook_avatar"] = avatar_val
        self.panel_view.setup_data["send_mode"] = mode
        self.panel_view.setup_data["embed_color"] = self.embed_color.value.strip() or "blurple"
        self.panel_view.cog.save_webhook_setup(self.panel_view.setup_guild_id, self.panel_view.setup_data)

        await interaction.response.edit_message(embed=self.panel_view.build_embed(), view=self.panel_view)


class CrossServerTargetModal(discord.ui.Modal, title="🌐 Chọn đích xuyên server"):
    target_kind = discord.ui.TextInput(
        label="Loại đích (channel / dm / dmall)",
        placeholder="channel, dm hoặc dmall",
        required=True,
        max_length=10,
    )
    target_id = discord.ui.TextInput(
        label="ID Kênh / ID User / ID Server (cho dmall)",
        placeholder="Nhập ID số...",
        required=True,
        max_length=30,
    )

    def __init__(self, view: "AnnouncePanelView"):
        super().__init__()
        self.panel_view = view
        if view.target_mode == "channel":
            self.target_kind.default = "channel"
            if view.target_channel:
                self.target_id.default = str(view.target_channel.id)
        elif view.dm_all:
            self.target_kind.default = "dmall"
            if view.target_guild:
                self.target_id.default = str(view.target_guild.id)
        else:
            self.target_kind.default = "dm"
            if view.target_user:
                self.target_id.default = str(view.target_user.id)

    async def on_submit(self, interaction: discord.Interaction):
        kind = self.target_kind.value.strip().lower()
        raw_id = self.target_id.value.strip()
        if not raw_id.isdigit():
            return await interaction.response.send_message("❌ ID phải là dãy số hợp lệ.", ephemeral=True)
        num_id = int(raw_id)
        bot = self.panel_view.cog.bot

        if kind in {"channel", "ch", "kenh"}:
            ch = bot.get_channel(num_id)
            if ch is None:
                try:
                    ch = await bot.fetch_channel(num_id)
                except discord.HTTPException:
                    ch = None
            if not isinstance(ch, discord.TextChannel):
                return await interaction.response.send_message(
                    f"❌ Không tìm thấy kênh text `{num_id}` ở các server bot đang ở.",
                    ephemeral=True,
                )
            self.panel_view.target_mode = "channel"
            self.panel_view.target_channel = ch
            self.panel_view.target_guild = ch.guild
            self.panel_view.dm_all = False
            self.panel_view.target_user = None
            return await interaction.response.edit_message(embed=self.panel_view.build_embed(), view=self.panel_view)

        if kind in {"dmall", "all", "server"}:
            g = bot.get_guild(num_id)
            if g is None:
                return await interaction.response.send_message(
                    f"❌ Bot không ở trong server `{num_id}`.",
                    ephemeral=True,
                )
            self.panel_view.target_mode = "dm"
            self.panel_view.target_guild = g
            self.panel_view.dm_all = True
            self.panel_view.target_user = None
            return await interaction.response.edit_message(embed=self.panel_view.build_embed(), view=self.panel_view)

        if kind in {"dm", "user"}:
            u = bot.get_user(num_id)
            if u is None:
                try:
                    u = await bot.fetch_user(num_id)
                except discord.HTTPException:
                    u = None
            if u is None:
                return await interaction.response.send_message(f"❌ Không tìm thấy user `{num_id}`.", ephemeral=True)
            self.panel_view.target_mode = "dm"
            self.panel_view.target_user = u
            self.panel_view.dm_all = False
            return await interaction.response.edit_message(embed=self.panel_view.build_embed(), view=self.panel_view)

        await interaction.response.send_message("❌ Loại đích chỉ nhận `channel`, `dm` hoặc `dmall`.", ephemeral=True)


class AnnounceContentModal(discord.ui.Modal, title="✍️ Soạn nội dung thông báo"):
    msg_title = discord.ui.TextInput(
        label="Tiêu đề (dùng nếu kiểu gửi là embed)",
        placeholder="VD: 🎄 Thông Báo Giáng Sinh",
        required=False,
        max_length=256,
    )
    msg_body = discord.ui.TextInput(
        label="Nội dung thông báo",
        style=discord.TextStyle.paragraph,
        placeholder="Nhập nội dung thông báo (hỗ trợ Markdown, @everyone, @here...)",
        required=True,
        max_length=4000,
    )

    def __init__(self, view: "AnnouncePanelView"):
        super().__init__()
        self.panel_view = view
        self.msg_title.default = view.draft_title
        self.msg_body.default = view.draft_body

    async def on_submit(self, interaction: discord.Interaction):
        self.panel_view.draft_title = self.msg_title.value.strip()
        self.panel_view.draft_body = self.msg_body.value
        await interaction.response.edit_message(embed=self.panel_view.build_embed(), view=self.panel_view)


class AnnounceTargetSelect(discord.ui.ChannelSelect):
    def __init__(self, view: "AnnouncePanelView"):
        super().__init__(
            placeholder="Chọn nhanh kênh ở server hiện tại...",
            channel_types=[discord.ChannelType.text, discord.ChannelType.news],
            min_values=1,
            max_values=1,
        )
        self.panel_view = view

    async def callback(self, interaction: discord.Interaction):
        ch = self.values[0].resolve()
        if ch is None and interaction.guild:
            ch = interaction.guild.get_channel(self.values[0].id)
        if isinstance(ch, discord.TextChannel):
            self.panel_view.target_mode = "channel"
            self.panel_view.target_channel = ch
            self.panel_view.target_guild = ch.guild
            self.panel_view.dm_all = False
        await interaction.response.edit_message(embed=self.panel_view.build_embed(), view=self.panel_view)


class AnnouncePanelView(discord.ui.View):
    def __init__(
        self,
        cog: "AnnounceCog",
        author: discord.abc.User,
        origin_guild: discord.Guild,
        target_mode: str = "channel",
        target_channel: Optional[discord.TextChannel] = None,
        target_guild: Optional[discord.Guild] = None,
        target_user: Optional[discord.abc.User] = None,
        dm_all: bool = False,
    ):
        super().__init__(timeout=600)
        self.cog = cog
        self.author = author
        self.origin_guild = origin_guild
        self.setup_guild_id = origin_guild.id
        self.target_mode = target_mode  # "channel" | "dm"
        self.target_channel = target_channel
        self.target_guild = target_guild or (target_channel.guild if target_channel else origin_guild)
        self.target_user = target_user
        self.dm_all = dm_all

        self.setup_data = cog.get_webhook_setup(self.setup_guild_id)
        self.draft_title = ""
        self.draft_body = ""

        self.add_item(AnnounceTargetSelect(self))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != OWNER_ID:
            await interaction.response.send_message("❌ Chỉ Owner mới bấm được menu này.", ephemeral=True)
            return False
        return True

    def build_embed(self) -> discord.Embed:
        embed = discord.Embed(
            title="📢 Menu Thông Báo Xuyên Server (Webhook / DM)",
            color=make_color(self.setup_data.get("embed_color", "blurple")),
        )
        if self.target_mode == "channel":
            if self.target_channel:
                g_name = self.target_channel.guild.name
                cross = " 🌐" if self.target_channel.guild.id != self.origin_guild.id else ""
                dest_label = f"Kênh (Webhook){cross}: **{g_name}** → {self.target_channel.mention} (`#{self.target_channel.name}`)"
            else:
                dest_label = "⚠️ Chưa chọn kênh"
        else:
            if self.dm_all and self.target_guild:
                cross = " 🌐" if self.target_guild.id != self.origin_guild.id else ""
                dest_label = f"DM toàn bộ thành viên{cross}: **{self.target_guild.name}** (**{self.target_guild.member_count}** mem)"
            elif self.target_user:
                dest_label = f"DM riêng 🌐: {self.target_user.mention} (`{self.target_user.id}`)"
            else:
                dest_label = "⚠️ Chưa chọn người nhận DM"

        wh_name = self.setup_data.get("webhook_name", "Quán Trà Thông Báo")
        wh_avatar = self.setup_data.get("webhook_avatar") or "Mặc định (Bot)"
        send_mode = self.setup_data.get("send_mode", "text").upper()
        color = self.setup_data.get("embed_color", "blurple")

        embed.add_field(name="🎯 Nơi gửi", value=dest_label, inline=False)
        embed.add_field(
            name="⚙️ Setup Webhook Custom",
            value=(
                f"• Tên Webhook: **{wh_name}**\n"
                f"• Avatar: `{wh_avatar}`\n"
                f"• Kiểu gửi: `{send_mode}` • Màu Embed: `{color}`"
            ),
            inline=False,
        )
        if self.draft_body:
            preview = self.draft_body[:500] + ("..." if len(self.draft_body) > 500 else "")
            title_line = f"**Tiêu đề:** {self.draft_title}\n" if self.draft_title else ""
            embed.add_field(name="📝 Nội dung đã soạn", value=f"{title_line}{preview}", inline=False)
        else:
            embed.add_field(name="📝 Nội dung đã soạn", value="*Chưa nhập nội dung — bấm `✍️ Soạn nội dung` bên dưới.*", inline=False)

        embed.set_footer(text="Bấm 🌐 Xuyên Server để nhập ID kênh/user/server bất kỳ, ⚙️ để setup Webhook.")
        return embed

    @discord.ui.button(label="Setup Webhook", style=discord.ButtonStyle.secondary, emoji="⚙️", row=1)
    async def btn_setup(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(WebhookSetupModal(self))

    @discord.ui.button(label="Xuyên Server (ID)", style=discord.ButtonStyle.secondary, emoji="🌐", row=1)
    async def btn_cross_server(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(CrossServerTargetModal(self))

    @discord.ui.button(label="Soạn nội dung", style=discord.ButtonStyle.primary, emoji="✍️", row=1)
    async def btn_compose(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(AnnounceContentModal(self))

    @discord.ui.button(label="Xem trước", style=discord.ButtonStyle.secondary, emoji="👁️", row=2)
    async def btn_preview(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self.draft_body:
            return await interaction.response.send_message("❌ Chưa có nội dung để xem trước.", ephemeral=True)
        mode = self.setup_data.get("send_mode", "text")
        if mode == "embed":
            emb = discord.Embed(
                title=self.draft_title or None,
                description=self.draft_body[:4096],
                color=make_color(self.setup_data.get("embed_color", "blurple")),
            )
            await interaction.response.send_message(content="👁️ **Bản xem trước:**", embed=emb, ephemeral=True)
        else:
            txt = f"**{self.draft_title}**\n{self.draft_body}" if self.draft_title else self.draft_body
            await interaction.response.send_message(content=f"👁️ **Bản xem trước:**\n{txt[:1900]}", ephemeral=True)

    @discord.ui.button(label="Gửi ngay", style=discord.ButtonStyle.success, emoji="🚀", row=2)
    async def btn_send(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self.draft_body:
            return await interaction.response.send_message("❌ Mày chưa soạn nội dung thông báo!", ephemeral=True)

        mode = self.setup_data.get("send_mode", "text")
        color = make_color(self.setup_data.get("embed_color", "blurple"))

        if self.target_mode == "channel":
            ch = self.target_channel
            if ch is None:
                return await interaction.response.send_message("❌ Mày chưa chọn kênh nhận thông báo!", ephemeral=True)
            if not ch.guild.me.guild_permissions.manage_webhooks:
                return await interaction.response.send_message(
                    f"❌ Bot thiếu quyền **Quản lý Webhook** tại server **{ch.guild.name}**.",
                    ephemeral=True,
                )

            await interaction.response.defer(ephemeral=True)
            wh = await self.cog.get_or_create_webhook(ch)
            if wh is None:
                return await interaction.followup.send("❌ Không tạo/lấy được Webhook ở kênh đó.", ephemeral=True)

            wh_name = self.setup_data.get("webhook_name") or self.cog.bot.user.display_name
            wh_avatar = self.setup_data.get("webhook_avatar") or self.cog.bot.user.display_avatar.url

            try:
                if mode == "embed":
                    parts = [self.draft_body[i : i + EMBED_DESC_LIMIT] for i in range(0, len(self.draft_body), EMBED_DESC_LIMIT)]
                    for i, part in enumerate(parts, start=1):
                        t = self.draft_title
                        if t and len(parts) > 1:
                            t = f"{t} ({i}/{len(parts)})"
                        emb = discord.Embed(title=t or None, description=part, color=color)
                        emb.timestamp = discord.utils.utcnow()
                        await wh.send(
                            embed=emb,
                            username=wh_name[:80],
                            avatar_url=wh_avatar,
                            allowed_mentions=discord.AllowedMentions.all(),
                        )
                else:
                    full_text = f"{self.draft_title}\n{self.draft_body}" if self.draft_title else self.draft_body
                    chunks = [full_text[i : i + 2000] for i in range(0, len(full_text), 2000)]
                    for chunk in chunks:
                        await wh.send(
                            content=chunk,
                            username=wh_name[:80],
                            avatar_url=wh_avatar,
                            allowed_mentions=discord.AllowedMentions.all(),
                        )
                await interaction.followup.send(
                    f"✅ Đã gửi thông báo qua Webhook vào **{ch.guild.name}** → {ch.mention}!",
                    ephemeral=True,
                )
            except discord.HTTPException as e:
                await interaction.followup.send(f"❌ Gửi Webhook thất bại: `{e}`", ephemeral=True)
            return

        # DM mode
        await interaction.response.defer(ephemeral=True)
        targets = []
        if self.dm_all and self.target_guild:
            targets = [m for m in self.target_guild.members if not m.bot]
        elif self.target_user:
            targets = [self.target_user]

        if not targets:
            return await interaction.followup.send("❌ Không tìm thấy người nhận DM hợp lệ.", ephemeral=True)

        sent_ok = 0
        sent_fail = 0
        src_name = self.target_guild.name if self.target_guild else self.origin_guild.name
        for member in targets:
            try:
                if mode == "embed":
                    emb = discord.Embed(
                        title=self.draft_title or f"📢 Thông báo từ {src_name}",
                        description=self.draft_body[:4096],
                        color=color,
                    )
                    emb.timestamp = discord.utils.utcnow()
                    await member.send(embed=emb)
                else:
                    full_text = f"**{self.draft_title}**\n{self.draft_body}" if self.draft_title else self.draft_body
                    await member.send(full_text[:2000])
                sent_ok += 1
            except discord.HTTPException:
                sent_fail += 1
            if len(targets) > 1:
                await asyncio.sleep(0.8)

        await interaction.followup.send(
            f"📨 Đã gửi DM xong: thành công **{sent_ok}**, thất bại **{sent_fail}** (do khóa DM).",
            ephemeral=True,
        )


class AnnounceCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.config: dict[str, int] = {}
        self.webhook_setups: dict[str, dict] = {}
        self.load()
        self.load_webhook_setups()

    def load(self):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                self.config = {k: int(v) for k, v in json.load(f).items()}
        except (OSError, ValueError, json.JSONDecodeError):
            self.config = {}

    def save(self):
        try:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(self.config, f, ensure_ascii=False, indent=2)
        except OSError as e:
            print(f"[announce] không lưu được cấu hình kênh: {e}")

    def load_webhook_setups(self):
        try:
            with open(WEBHOOK_SETUP_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    self.webhook_setups = data
        except (OSError, ValueError, json.JSONDecodeError):
            self.webhook_setups = {}

    def save_webhook_setup(self, guild_id: int, setup_data: dict):
        self.webhook_setups[str(guild_id)] = setup_data
        try:
            with open(WEBHOOK_SETUP_FILE, "w", encoding="utf-8") as f:
                json.dump(self.webhook_setups, f, ensure_ascii=False, indent=2)
        except OSError as e:
            print(f"[announce] không lưu được webhook setup: {e}")

    def get_webhook_setup(self, guild_id: int) -> dict:
        default_setup = {
            "webhook_name": self.bot.user.display_name if self.bot.user else "Quán Trà Thông Báo",
            "webhook_avatar": "",
            "send_mode": "text",
            "embed_color": "blurple",
        }
        saved = self.webhook_setups.get(str(guild_id))
        if isinstance(saved, dict):
            return {**default_setup, **saved}
        return default_setup

    async def get_or_create_webhook(self, channel: discord.TextChannel) -> Optional[discord.Webhook]:
        try:
            webhooks = await channel.webhooks()
            for wh in webhooks:
                if wh.user and self.bot.user and wh.user.id == self.bot.user.id:
                    return wh
            return await channel.create_webhook(name="QuanTra Announce", reason="Webhook thông báo cho t!announce")
        except discord.HTTPException:
            return None

    async def _resolve_channel_any_guild(self, ctx: commands.Context, raw: Optional[str]) -> Optional[discord.TextChannel]:
        if raw is None:
            return ctx.channel if isinstance(ctx.channel, discord.TextChannel) else None
        cleaned = raw.strip().lstrip("<#").rstrip(">")
        if cleaned.isdigit():
            cid = int(cleaned)
            ch = self.bot.get_channel(cid)
            if ch is None:
                try:
                    ch = await self.bot.fetch_channel(cid)
                except discord.HTTPException:
                    ch = None
            return ch if isinstance(ch, discord.TextChannel) else None
        try:
            return await commands.TextChannelConverter().convert(ctx, raw)
        except commands.BadArgument:
            return None

    async def cog_command_error(self, ctx, error):
        if isinstance(error, commands.CheckFailure):
            return await ctx.send("❌ Chỉ Owner mới dùng được lệnh này!")
        if isinstance(
            error, (commands.MissingRequiredArgument, commands.BadArgument, commands.ChannelNotFound)
        ):
            return await ctx.send(f"❌ Sai cú pháp hoặc không tìm thấy kênh. Xem `{ctx.prefix}help owner`.")
        original = getattr(error, "original", error)
        await ctx.send(f"❌ Lỗi: `{type(original).__name__}: {original}`")

    @commands.group(name="announce", aliases=["annouce", "anoouce", "thongbao"], invoke_without_command=True)
    @owner_only()
    async def announce_group(self, ctx: commands.Context, channel: Optional[str] = None):
        """(Owner) Mở menu tạo thông báo bằng Webhook (hỗ trợ xuyên server) hoặc DM."""
        if not ctx.guild:
            return await ctx.send("❌ Hãy chạy lệnh này trong 1 server.")
        target_ch = await self._resolve_channel_any_guild(ctx, channel)
        if channel is not None and target_ch is None:
            return await ctx.send(f"❌ Không tìm thấy kênh `{channel}` ở bất kỳ server nào của bot.")
        view = AnnouncePanelView(
            self,
            ctx.author,
            ctx.guild,
            target_mode="channel",
            target_channel=target_ch,
        )
        await ctx.send(embed=view.build_embed(), view=view)

    @announce_group.command(name="setup", aliases=["caidat", "webhook"])
    @owner_only()
    async def announce_setup(self, ctx: commands.Context, *, quick: Optional[str] = None):
        """(Owner) Setup Webhook Custom: t!announce setup hoặc t!announce setup Tên | AvatarURL | text/embed"""
        if not ctx.guild:
            return await ctx.send("❌ Hãy chạy lệnh này trong 1 server.")

        if quick:
            parts = [p.strip() for p in quick.split("|")]
            setup_data = self.get_webhook_setup(ctx.guild.id)
            if parts[0]:
                setup_data["webhook_name"] = parts[0][:80]
            if len(parts) >= 2 and parts[1]:
                if not (parts[1].startswith("http://") or parts[1].startswith("https://")):
                    return await ctx.send("❌ Link avatar phải bắt đầu bằng `http://` hoặc `https://`.")
                setup_data["webhook_avatar"] = parts[1]
            if len(parts) >= 3 and parts[2].lower() in {"text", "embed"}:
                setup_data["send_mode"] = parts[2].lower()
            if len(parts) >= 4 and parts[3]:
                setup_data["embed_color"] = parts[3]
            self.save_webhook_setup(ctx.guild.id, setup_data)

        view = AnnouncePanelView(
            self,
            ctx.author,
            ctx.guild,
            target_mode="channel",
            target_channel=ctx.channel if isinstance(ctx.channel, discord.TextChannel) else None,
        )
        await ctx.send(
            content="⚙️ **Bảng Setup Webhook Custom** — bấm nút `⚙️ Setup Webhook` bên dưới để chỉnh tên, avatar, kiểu gửi:",
            embed=view.build_embed(),
            view=view,
        )

    @announce_group.command(name="channel", aliases=["ch", "kenh"])
    @owner_only()
    async def announce_channel(self, ctx: commands.Context, channel: Optional[str] = None):
        """(Owner) Mở menu gửi thông báo bằng Webhook vào kênh bất kỳ (kể cả server khác theo ID)."""
        if not ctx.guild:
            return await ctx.send("❌ Hãy chạy lệnh này trong 1 server.")
        target_ch = await self._resolve_channel_any_guild(ctx, channel)
        if channel is not None and target_ch is None:
            return await ctx.send(f"❌ Không tìm thấy kênh `{channel}` ở bất kỳ server nào của bot.")
        view = AnnouncePanelView(
            self,
            ctx.author,
            ctx.guild,
            target_mode="channel",
            target_channel=target_ch,
        )
        await ctx.send(embed=view.build_embed(), view=view)

    @announce_group.command(name="dm")
    @owner_only()
    async def announce_dm(self, ctx: commands.Context, target: Optional[str] = None, mode: Optional[str] = None):
        """(Owner) Gửi DM xuyên server: t!announce dm <user_id|@user|all> hoặc t!announce dm <server_id> all."""
        if not ctx.guild:
            return await ctx.send("❌ Hãy chạy lệnh này trong 1 server.")

        dm_all = False
        target_guild = ctx.guild
        target_user = None

        if target and target.lower() in {"all", "everyone", "tatca"}:
            dm_all = True
        elif target and mode and mode.lower() in {"all", "everyone", "tatca"} and target.isdigit():
            g = self.bot.get_guild(int(target))
            if g is None:
                return await ctx.send(f"❌ Bot không ở trong server `{target}`.")
            target_guild = g
            dm_all = True
        elif target:
            cleaned = target.strip().lstrip("<@!").lstrip("<@").rstrip(">")
            if cleaned.isdigit():
                uid = int(cleaned)
                target_user = self.bot.get_user(uid)
                if target_user is None:
                    try:
                        target_user = await self.bot.fetch_user(uid)
                    except discord.HTTPException:
                        target_user = None
            if target_user is None:
                try:
                    target_user = await commands.MemberConverter().convert(ctx, target)
                except commands.BadArgument:
                    return await ctx.send("❌ Không tìm thấy user/server đó. Dùng `t!announce dm <user_id>` hoặc `t!announce dm <server_id> all`.")
        else:
            target_user = ctx.author

        view = AnnouncePanelView(
            self,
            ctx.author,
            ctx.guild,
            target_mode="dm",
            target_guild=target_guild,
            target_user=target_user,
            dm_all=dm_all,
        )
        await ctx.send(embed=view.build_embed(), view=view)

    @commands.command(name="setchannel", aliases=["setkenh"])
    @owner_only()
    async def setchannel(self, ctx, loai: str, channel: discord.TextChannel):
        """(Owner) Gán kênh cho 1 loại nội dung. VD: setchannel tos #tos-server"""
        key, title, _ = resolve_type(loai)
        self.config[key] = channel.id
        self.save()
        await ctx.send(f"✅ Đã gán **{title}** → {channel.mention}")

    @commands.command(name="removechannel", aliases=["xoakenh"])
    @owner_only()
    async def removechannel(self, ctx, loai: str):
        """(Owner) Bỏ gán kênh của 1 loại nội dung."""
        key, title, _ = resolve_type(loai)
        if key not in self.config:
            return await ctx.send(f"❌ **{title}** chưa được gán kênh nào.")
        del self.config[key]
        self.save()
        await ctx.send(f"✅ Đã bỏ gán kênh của **{title}**.")

    @commands.command(name="channels", aliases=["dskenh"])
    @owner_only()
    async def channels(self, ctx):
        """(Owner) Xem danh sách loại nội dung đã gán kênh."""
        if not self.config:
            return await ctx.send(
                f"Chưa gán kênh nào. Dùng `{ctx.prefix}setchannel <loại> <#kênh>` để bắt đầu.\n"
                "Loại dựng sẵn: `tos`, `rules`, `pricing` (hoặc tự đặt tên loại khác)."
            )
        embed = discord.Embed(title="⚙️ Kênh Đã Gán", color=discord.Color.blurple())
        for key, cid in self.config.items():
            channel = ctx.guild.get_channel(cid) if ctx.guild else None
            _, title, _ = resolve_type(key)
            embed.add_field(
                name=title,
                value=channel.mention if channel else f"⚠️ Kênh `{cid}` không còn tồn tại",
                inline=False,
            )
        await ctx.send(embed=embed)

    @commands.command(name="send", aliases=["post", "gui"])
    @owner_only()
    async def send(self, ctx, loai: str):
        """(Owner) Gửi nội dung vào kênh đã gán cho 1 loại. VD: send tos"""
        key, title, color = resolve_type(loai)
        channel_id = self.config.get(key)
        if channel_id is None:
            return await ctx.send(
                f"❌ **{title}** chưa được gán kênh. Dùng `{ctx.prefix}setchannel {loai} <#kênh>` trước."
            )
        channel = ctx.guild.get_channel(channel_id) if ctx.guild else None
        if channel is None:
            return await ctx.send(f"❌ Kênh đã gán cho **{title}** (`{channel_id}`) không còn tồn tại.")

        await ctx.send(
            f"✍️ Gõ nội dung bạn muốn đăng vào {channel.mention} (trong {WAIT_TIMEOUT // 60} phút).\n"
            f"Gõ `huỷ` để hủy."
        )

        def check(m: discord.Message) -> bool:
            return m.author.id == ctx.author.id and m.channel.id == ctx.channel.id

        try:
            reply = await self.bot.wait_for("message", timeout=WAIT_TIMEOUT, check=check)
        except asyncio.TimeoutError:
            return await ctx.send("⌛ Hết thời gian chờ, đã hủy gửi.")

        if reply.content.strip().lower() in CANCEL_WORDS:
            return await ctx.send("🚫 Đã hủy gửi.")

        content = reply.content.strip()
        if not content:
            return await ctx.send("❌ Nội dung trống, đã hủy gửi.")

        parts = [content[i : i + EMBED_DESC_LIMIT] for i in range(0, len(content), EMBED_DESC_LIMIT)] or [content]
        try:
            for i, part in enumerate(parts, start=1):
                embed = discord.Embed(
                    title=title if len(parts) == 1 else f"{title} ({i}/{len(parts)})",
                    description=part,
                    color=make_color(color),
                )
                embed.timestamp = discord.utils.utcnow()
                embed.set_footer(text=f"Đăng bởi {ctx.author.display_name}")
                await channel.send(embed=embed)
        except discord.HTTPException as e:
            return await ctx.send(f"❌ Gửi thất bại: `{e}`")

        await ctx.send(f"✅ Đã đăng **{title}** vào {channel.mention}.")


async def setup(bot):
    await bot.add_cog(AnnounceCog(bot))

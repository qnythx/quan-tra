import json
import os
import re
import time
from typing import Optional

import discord
from discord.ext import commands

GLOBAL_FILE = "json/globalchat_config.json"
WEBHOOK_NAME = "QuanTraGlobalChat"
DEFAULT_CHANNEL_NAME = "🌐・global-chat"
INVITE_RE = re.compile(
    r"(?:https?://)?(?:www\.)?(?:discord\.(?:gg|io|me|li)|discordapp\.com/invite|discord\.com/invite)/\S+",
    re.I,
)


class GlobalCategorySelect(discord.ui.ChannelSelect):
    def __init__(self, view: "GlobalChatSetupView"):
        super().__init__(
            placeholder="Chọn danh mục để tạo kênh mới (bỏ qua = không danh mục)...",
            channel_types=[discord.ChannelType.category],
            min_values=0,
            max_values=1,
            row=0,
        )
        self.setup_view = view

    async def callback(self, interaction: discord.Interaction):
        if self.values:
            cat = self.values[0].resolve() or interaction.guild.get_channel(self.values[0].id)
            self.setup_view.selected_category = cat
        else:
            self.setup_view.selected_category = None
        await interaction.response.edit_message(embed=self.setup_view.build_embed(), view=self.setup_view)


class GlobalExistingChannelSelect(discord.ui.ChannelSelect):
    def __init__(self, view: "GlobalChatSetupView"):
        super().__init__(
            placeholder="Hoặc chọn 1 kênh text có sẵn để gắn luôn...",
            channel_types=[discord.ChannelType.text],
            min_values=1,
            max_values=1,
            row=1,
        )
        self.setup_view = view

    async def callback(self, interaction: discord.Interaction):
        ch = self.values[0].resolve() or interaction.guild.get_channel(self.values[0].id)
        if not isinstance(ch, discord.TextChannel):
            return await interaction.response.send_message("❌ Kênh không hợp lệ.", ephemeral=True)
        await self.setup_view.activate_channel(interaction, ch)


class GlobalChatSetupView(discord.ui.View):
    def __init__(self, cog: "GlobalChatCog", author_id: int, guild: discord.Guild):
        super().__init__(timeout=300)
        self.cog = cog
        self.author_id = author_id
        self.guild = guild
        self.selected_category: Optional[discord.CategoryChannel] = None

        self.add_item(GlobalCategorySelect(self))
        self.add_item(GlobalExistingChannelSelect(self))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if self.cog._is_owner(interaction.user.id):
            return True
        if interaction.user.id == self.author_id and (
            interaction.user.guild_permissions.manage_guild or interaction.user.guild_permissions.administrator
        ):
            return True
        await interaction.response.send_message("❌ Chỉ người gọi lệnh (có quyền Quản lý Server) mới bấm được.", ephemeral=True)
        return False

    def build_embed(self) -> discord.Embed:
        cur_id = self.cog.channels.get(str(self.guild.id))
        cur_txt = f"🟢 Đang nối tại <#{cur_id}>" if cur_id else "🔴 Chưa kết nối"
        cat_txt = self.selected_category.name if self.selected_category else "Không có danh mục (tạo ngoài)"

        embed = discord.Embed(
            title="🌐 Setup Global Chat",
            color=discord.Color.blurple(),
        )
        embed.add_field(name="Trạng thái hiện tại", value=cur_txt, inline=False)
        embed.add_field(name="Danh mục tạo kênh mới", value=f"`{cat_txt}`", inline=False)
        embed.add_field(
            name="Mạng Global Chat",
            value=f"Hiện có **{len(self.cog.channels)}** server đang kết nối.",
            inline=False,
        )
        embed.set_footer(text="Chọn danh mục rồi bấm Tạo & Bật ngay, hoặc chọn kênh có sẵn ở menu thứ 2.")
        return embed

    async def activate_channel(self, interaction: discord.Interaction, channel: discord.TextChannel):
        if not self.guild.me.guild_permissions.manage_webhooks:
            return await interaction.response.send_message(
                "❌ Bot thiếu quyền **Quản lý Webhook (Manage Webhooks)**.",
                ephemeral=True,
            )
        wh = await self.cog._get_webhook(channel)
        if wh is None:
            return await interaction.response.send_message(
                f"❌ Không tạo được Webhook trong {channel.mention}.",
                ephemeral=True,
            )
        self.cog.channels[str(self.guild.id)] = channel.id
        self.cog._save()
        await interaction.response.edit_message(
            content=f"✅ Đã bật **Global Chat** tại {channel.mention} (Tổng `{len(self.cog.channels)}` server đang nối)!",
            embed=self.build_embed(),
            view=self,
        )

    @discord.ui.button(label="Tạo & Bật ngay", style=discord.ButtonStyle.success, emoji="🚀", row=2)
    async def btn_create_and_enable(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self.guild.me.guild_permissions.manage_channels or not self.guild.me.guild_permissions.manage_webhooks:
            return await interaction.response.send_message(
                "❌ Bot cần quyền **Quản lý Kênh** và **Quản lý Webhook**.",
                ephemeral=True,
            )

        existing = discord.utils.find(
            lambda c: "global-chat" in c.name.lower() or "global chat" in c.name.lower(),
            self.guild.text_channels,
        )
        if existing is not None and (self.selected_category is None or existing.category_id == self.selected_category.id):
            return await self.activate_channel(interaction, existing)

        try:
            ch = await self.guild.create_text_channel(
                name=DEFAULT_CHANNEL_NAME,
                category=self.selected_category,
                topic="🌐 Global Chat — Nhắn tin liên server cùng Quán Trà",
                reason=f"Setup Global Chat bởi {interaction.user}",
            )
        except discord.HTTPException as e:
            return await interaction.response.send_message(f"❌ Không tạo được kênh: `{e}`", ephemeral=True)

        await self.activate_channel(interaction, ch)

    @discord.ui.button(label="Tạo ngoài (Không danh mục)", style=discord.ButtonStyle.primary, emoji="🌐", row=2)
    async def btn_create_nocat(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.selected_category = None
        await self.btn_create_and_enable(interaction, button)

    @discord.ui.button(label="Tắt Global Chat", style=discord.ButtonStyle.danger, emoji="🛑", row=2)
    async def btn_disable(self, interaction: discord.Interaction, button: discord.ui.Button):
        removed = self.cog.channels.pop(str(self.guild.id), None)
        if not removed:
            return await interaction.response.send_message("ℹ️ Server này chưa bật Global Chat.", ephemeral=True)
        self.cog._save()
        await interaction.response.edit_message(
            content=f"🛑 Đã tắt **Global Chat** ở <#{removed}>.",
            embed=self.build_embed(),
            view=self,
        )


class GlobalChatCog(commands.Cog, name="GlobalChat"):
    """Chat liên server (Global Chat) qua Webhook với menu tự setup."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.channels: dict[str, int] = {}  # guild_id (str) -> channel_id (int)
        self.banned_users: set[int] = set()
        self._webhook_cache: dict[int, discord.Webhook] = {}
        self._cooldowns: dict[int, float] = {}
        self._load()

    def _load(self):
        if os.path.exists(GLOBAL_FILE):
            try:
                with open(GLOBAL_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self.channels = {str(k): int(v) for k, v in data.get("channels", {}).items()}
                self.banned_users = {int(u) for u in data.get("banned_users", [])}
            except Exception as e:
                print(f"[globalchat] load error: {e}")

    def _save(self):
        try:
            with open(GLOBAL_FILE, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "channels": self.channels,
                        "banned_users": sorted(self.banned_users),
                    },
                    f,
                    indent=2,
                    ensure_ascii=False,
                )
        except Exception as e:
            print(f"[globalchat] save error: {e}")

    def _is_owner(self, user_id: int) -> bool:
        if self.bot.owner_id and user_id == self.bot.owner_id:
            return True
        if self.bot.owner_ids and user_id in self.bot.owner_ids:
            return True
        return False

    def _can_manage(self, ctx: commands.Context) -> bool:
        if self._is_owner(ctx.author.id):
            return True
        return bool(ctx.guild and (ctx.author.guild_permissions.manage_guild or ctx.author.guild_permissions.administrator))

    async def _get_webhook(self, channel: discord.TextChannel) -> Optional[discord.Webhook]:
        cached = self._webhook_cache.get(channel.id)
        if cached is not None:
            return cached
        try:
            webhooks = await channel.webhooks()
            for wh in webhooks:
                if wh.name == WEBHOOK_NAME and wh.token:
                    self._webhook_cache[channel.id] = wh
                    return wh
            wh = await channel.create_webhook(name=WEBHOOK_NAME, reason="Webhook cho Global Chat")
            self._webhook_cache[channel.id] = wh
            return wh
        except discord.HTTPException:
            return None

    @commands.group(name="globalchat", aliases=["global", "gc"], invoke_without_command=True)
    async def globalchat_group(self, ctx: commands.Context):
        """Mở menu tự setup Global Chat cho server."""
        if not ctx.guild:
            return await ctx.send("❌ Lệnh này chỉ dùng trong server thôi nha.")
        if not self._can_manage(ctx):
            ch_id = self.channels.get(str(ctx.guild.id))
            status = f"🟢 Đang bật tại <#{ch_id}>" if ch_id else "🔴 Chưa bật"
            return await ctx.send(f"🌐 **Global Chat** ({status} • Tổng `{len(self.channels)}` server đang nối).")
        view = GlobalChatSetupView(self, ctx.author.id, ctx.guild)
        await ctx.send(embed=view.build_embed(), view=view)

    @globalchat_group.command(name="setup", aliases=["menu"])
    async def gc_setup(self, ctx: commands.Context):
        """Mở menu chọn danh mục / kênh để tự tạo và bật Global Chat."""
        if not self._can_manage(ctx):
            return await ctx.send("❌ Mày cần quyền **Quản lý Server** mới setup được Global Chat.")
        if not ctx.guild:
            return await ctx.send("❌ Lệnh này chỉ dùng trong server.")
        view = GlobalChatSetupView(self, ctx.author.id, ctx.guild)
        await ctx.send(embed=view.build_embed(), view=view)

    @globalchat_group.command(name="set", aliases=["on", "enable", "add"])
    async def gc_set(self, ctx: commands.Context, channel: Optional[discord.TextChannel] = None):
        """Gắn nhanh kênh có sẵn vào Global Chat (bỏ trống sẽ tự mở menu setup)."""
        if not self._can_manage(ctx):
            return await ctx.send("❌ Mày cần quyền **Quản lý Server** mới cài được Global Chat.")
        if not ctx.guild:
            return await ctx.send("❌ Lệnh này chỉ dùng trong server.")
        if channel is None:
            view = GlobalChatSetupView(self, ctx.author.id, ctx.guild)
            return await ctx.send(embed=view.build_embed(), view=view)

        if not ctx.guild.me.guild_permissions.manage_webhooks:
            return await ctx.send("❌ Bot thiếu quyền **Quản lý Webhook (Manage Webhooks)**.")

        wh = await self._get_webhook(channel)
        if wh is None:
            return await ctx.send(f"❌ Không tạo được Webhook trong {channel.mention}.")

        self.channels[str(ctx.guild.id)] = channel.id
        self._save()
        await ctx.send(
            f"✅ Đã kết nối {channel.mention} vào mạng **Global Chat**! "
            f"(Hiện có **{len(self.channels)}** server đang nối với nhau)"
        )

    @globalchat_group.command(name="off", aliases=["remove", "disable", "del"])
    async def gc_off(self, ctx: commands.Context):
        """Ngắt kết nối Global Chat khỏi server hiện tại."""
        if not self._can_manage(ctx):
            return await ctx.send("❌ Mày cần quyền **Quản lý Server** mới tắt được Global Chat.")
        if not ctx.guild:
            return await ctx.send("❌ Lệnh này chỉ dùng trong server.")

        removed = self.channels.pop(str(ctx.guild.id), None)
        if not removed:
            return await ctx.send("ℹ️ Server này chưa bật Global Chat.")
        self._save()
        await ctx.send(f"🛑 Đã tắt **Global Chat** ở <#{removed}>.")

    @globalchat_group.command(name="list", aliases=["ls"])
    async def gc_list(self, ctx: commands.Context):
        """Xem danh sách các server đang nối Global Chat."""
        if not self.channels:
            return await ctx.send("ℹ️ Chưa có server nào kết nối Global Chat.")
        lines = []
        for gid, cid in self.channels.items():
            g = self.bot.get_guild(int(gid))
            gname = g.name if g else f"Server {gid}"
            lines.append(f"• **{gname}** → <#{cid}>")
        embed = discord.Embed(
            title=f"🌐 Mạng Global Chat ({len(self.channels)} server)",
            description="\n".join(lines[:30]),
            color=discord.Color.blurple(),
        )
        await ctx.send(embed=embed)

    @globalchat_group.command(name="ban")
    async def gc_ban(self, ctx: commands.Context, user_id: int):
        """(Owner) Cấm 1 user chat trong Global Chat."""
        if not self._is_owner(ctx.author.id):
            return await ctx.send("❌ Chỉ Owner mới dùng được lệnh này.")
        self.banned_users.add(user_id)
        self._save()
        await ctx.send(f"🔨 Đã cấm `{user_id}` khỏi **Global Chat**.")

    @globalchat_group.command(name="unban")
    async def gc_unban(self, ctx: commands.Context, user_id: int):
        """(Owner) Gỡ cấm 1 user khỏi Global Chat."""
        if not self._is_owner(ctx.author.id):
            return await ctx.send("❌ Chỉ Owner mới dùng được lệnh này.")
        self.banned_users.discard(user_id)
        self._save()
        await ctx.send(f"✅ Đã gỡ cấm `{user_id}` khỏi **Global Chat**.")

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if not message.guild or message.author.bot or message.webhook_id:
            return

        src_ch_id = self.channels.get(str(message.guild.id))
        if not src_ch_id or message.channel.id != src_ch_id:
            return

        prefixes = ["t!"]
        if hasattr(self.bot, "guild_settings"):
            prefixes = self.bot.guild_settings.get_prefixes(message.guild.id)
        if any(message.content.startswith(p) for p in prefixes):
            return

        if message.author.id in self.banned_users:
            return

        if not self._is_owner(message.author.id) and INVITE_RE.search(message.content or ""):
            try:
                await message.delete()
                await message.channel.send(
                    f"⚠️ {message.author.mention} không được gửi link invite trong Global Chat!",
                    delete_after=5,
                )
            except discord.HTTPException:
                pass
            return

        now = time.monotonic()
        if not self._is_owner(message.author.id) and now - self._cooldowns.get(message.author.id, 0) < 2.0:
            return
        self._cooldowns[message.author.id] = now

        parts = []
        if message.reference and message.reference.resolved and isinstance(message.reference.resolved, discord.Message):
            ref = message.reference.resolved
            preview = (ref.content or "[tệp/ảnh]").replace("\n", " ")[:80]
            parts.append(f"> ↩️ **{ref.author.display_name}**: {preview}")

        if message.content:
            parts.append(message.content)

        if message.attachments:
            parts.extend(a.url for a in message.attachments)

        if not parts:
            return

        payload = "\n".join(parts)[:2000]
        wh_username = f"{message.author.display_name} • {message.guild.name}"[:80]
        wh_avatar = message.author.display_avatar.url
        safe_mentions = discord.AllowedMentions.none()

        for gid_str, dst_ch_id in list(self.channels.items()):
            if int(dst_ch_id) == message.channel.id:
                continue
            dst_ch = self.bot.get_channel(int(dst_ch_id))
            if not isinstance(dst_ch, discord.TextChannel):
                continue
            wh = await self._get_webhook(dst_ch)
            if wh is None:
                continue
            try:
                await wh.send(
                    content=payload,
                    username=wh_username,
                    avatar_url=wh_avatar,
                    allowed_mentions=safe_mentions,
                )
            except discord.HTTPException:
                self._webhook_cache.pop(dst_ch.id, None)


async def setup(bot: commands.Bot):
    await bot.add_cog(GlobalChatCog(bot))

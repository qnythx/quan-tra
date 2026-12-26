from __future__ import annotations

import datetime
import json
import os
import shutil

import discord
from discord.ext import commands

HONEYPOT_FILE = "json/honeypot_data.json"

ACTION_LABELS = {
    "ban": "🔨 Ban vĩnh viễn + xóa tin nhắn 24h",
    "softban": "🧹 Softban (Ban rồi Unban để xóa tin 24h)",
    "kick": "👢 Kick khỏi server",
    "timeout": "🔇 Timeout 7 ngày",
}

ACTION_SHORT = {
    "ban": "ban vĩnh viễn",
    "softban": "softban (ban + unban để xóa tin nhắn)",
    "kick": "kick khỏi server",
    "timeout": "timeout 7 ngày",
}

QT_LOGO_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "quantra_logo.png")


class HoneypotWarningView(discord.ui.View):
    def __init__(self, caught_count: int = 0):
        super().__init__(timeout=None)
        self.add_item(
            discord.ui.Button(
                label=f"Đã xử lý: {caught_count}",
                emoji="🍯",
                style=discord.ButtonStyle.secondary,
                disabled=True,
                custom_id="quantra:honeypot_counter",
            )
        )


class HoneypotSetupView(discord.ui.View):
    def __init__(self, cog: "HoneypotCog", author_id: int, current_action: str = "ban"):
        super().__init__(timeout=240)
        self.cog = cog
        self.author_id = author_id
        for opt in self.sel_action.options:
            opt.default = (opt.value == current_action)

    async def _guard(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id and not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("❌ Chỉ Admin mới được chỉnh cài đặt Honeypot.", ephemeral=True)
            return False
        return True

    @discord.ui.select(
        cls=discord.ui.ChannelSelect,
        channel_types=[discord.ChannelType.text],
        placeholder="🍯 Chọn kênh Honeypot (kênh bẫy)...",
        min_values=0,
        max_values=1,
        row=0,
    )
    async def sel_trap_channel(self, interaction: discord.Interaction, select: discord.ui.ChannelSelect):
        if not await self._guard(interaction):
            return
        g = self.cog.get_guild(interaction.guild_id)
        g["channel_id"] = select.values[0].id if select.values else None
        self.cog.save()
        await interaction.response.edit_message(embed=self.cog.build_setup_embed(interaction.guild), view=self)

    @discord.ui.select(
        cls=discord.ui.ChannelSelect,
        channel_types=[discord.ChannelType.text],
        placeholder="📜 Chọn kênh Log báo cáo (tùy chọn)...",
        min_values=0,
        max_values=1,
        row=1,
    )
    async def sel_log_channel(self, interaction: discord.Interaction, select: discord.ui.ChannelSelect):
        if not await self._guard(interaction):
            return
        g = self.cog.get_guild(interaction.guild_id)
        g["log_channel_id"] = select.values[0].id if select.values else None
        self.cog.save()
        await interaction.response.edit_message(embed=self.cog.build_setup_embed(interaction.guild), view=self)

    @discord.ui.select(
        placeholder="⚖️ Chọn hình phạt khi dính bẫy...",
        min_values=1,
        max_values=1,
        options=[
            discord.SelectOption(label="Ban vĩnh viễn", value="ban", emoji="🔨", description="Ban + xóa toàn bộ tin nhắn 24h gần nhất"),
            discord.SelectOption(label="Softban (Quét spam)", value="softban", emoji="🧹", description="Ban rồi Unban ngay để xóa sạch tin nhắn 24h"),
            discord.SelectOption(label="Kick khỏi server", value="kick", emoji="👢", description="Đuổi khỏi server + xóa tin nhắn bẫy"),
            discord.SelectOption(label="Timeout 7 ngày", value="timeout", emoji="🔇", description="Cấm chat/thoại 7 ngày + xóa tin nhắn bẫy"),
        ],
        row=2,
    )
    async def sel_action(self, interaction: discord.Interaction, select: discord.ui.Select):
        if not await self._guard(interaction):
            return
        g = self.cog.get_guild(interaction.guild_id)
        act = select.values[0]
        g["action"] = act
        for opt in select.options:
            opt.default = (opt.value == act)
        self.cog.save()
        await interaction.response.edit_message(embed=self.cog.build_setup_embed(interaction.guild), view=self)
        await self.cog.refresh_warning_card(interaction.guild)

    @discord.ui.button(label="Bật / Tắt", emoji="🔘", style=discord.ButtonStyle.success, row=3)
    async def btn_toggle(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        g = self.cog.get_guild(interaction.guild_id)
        g["enabled"] = not g.get("enabled", False)
        self.cog.save()
        await interaction.response.edit_message(embed=self.cog.build_setup_embed(interaction.guild), view=self)

    @discord.ui.button(label="Gửi Bảng Cảnh Báo", emoji="⚠️", style=discord.ButtonStyle.primary, row=3)
    async def btn_send_warning(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        g = self.cog.get_guild(interaction.guild_id)
        ch_id = g.get("channel_id")
        ch = interaction.guild.get_channel(ch_id) if ch_id else None
        if not ch:
            return await interaction.response.send_message("❌ Bạn chưa chọn kênh Honeypot.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        embed, view, logo_file = self.cog.build_warning_card(interaction.guild)
        try:
            msg = await ch.send(embed=embed, view=view, file=logo_file) if logo_file else await ch.send(embed=embed, view=view)
            g["warning_channel_id"] = ch.id
            g["warning_message_id"] = msg.id
            self.cog.save()
            await interaction.followup.send(f"✅ Đã gửi bảng cảnh báo vào {ch.mention}.", ephemeral=True)
        except discord.HTTPException as e:
            await interaction.followup.send(f"❌ Không gửi được vào {ch.mention}: `{e}`", ephemeral=True)

    @discord.ui.button(label="Reset Kênh", emoji="🗑️", style=discord.ButtonStyle.danger, row=3)
    async def btn_reset(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        g = self.cog.get_guild(interaction.guild_id)
        g["channel_id"] = None
        g["enabled"] = False
        self.cog.save()
        await interaction.response.edit_message(embed=self.cog.build_setup_embed(interaction.guild), view=self)


class HoneypotCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        cache = getattr(bot, "_honeypot_cache", None)
        if isinstance(cache, dict):
            self.data: dict[str, dict] = cache
        else:
            self.data: dict[str, dict] = {}
            self.load()
            bot._honeypot_cache = self.data

    def load(self):
        if os.path.exists(HONEYPOT_FILE):
            try:
                with open(HONEYPOT_FILE, "r", encoding="utf-8") as f:
                    d = json.load(f)
                if isinstance(d, dict):
                    self.data = d
            except Exception:
                self.data = {}

    def save(self):
        try:
            if shutil.disk_usage(".").free < 65536:
                return
            self.bot._honeypot_cache = self.data
            tmp = HONEYPOT_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
            os.replace(tmp, HONEYPOT_FILE)
        except Exception:
            pass

    async def cog_unload(self):
        self.save()

    def get_guild(self, guild_id: int) -> dict:
        gid = str(guild_id)
        if gid not in self.data:
            self.data[gid] = {
                "enabled": False,
                "channel_id": None,
                "log_channel_id": None,
                "action": "ban",
                "whitelist_users": [],
                "whitelist_roles": [],
                "caught_count": 0,
            }
        return self.data[gid]

    def build_warning_card(self, guild: discord.Guild) -> tuple[discord.Embed, HoneypotWarningView, discord.File | None]:
        g = self.get_guild(guild.id)
        act = g.get("action", "ban")
        act_text = ACTION_SHORT.get(act, act)
        embed = discord.Embed(
            title="KHÔNG NHẮN TIN VÀO KÊNH NÀY",
            description=f"Kênh này dùng để bẫy bot spam và tài khoản bị hack. Mọi tin nhắn gửi vào đây sẽ bị **{act_text}** ngay lập tức.",
            color=discord.Color.from_rgb(54, 57, 63),
        )
        logo_file = None
        if os.path.exists(QT_LOGO_FILE):
            logo_file = discord.File(QT_LOGO_FILE, filename="quantra_logo.png")
            embed.set_thumbnail(url="attachment://quantra_logo.png")
        elif guild.icon:
            embed.set_thumbnail(url=guild.icon.url)
        return embed, HoneypotWarningView(int(g.get("caught_count", 0))), logo_file

    async def refresh_warning_card(self, guild: discord.Guild):
        g = self.get_guild(guild.id)
        ch_id = g.get("warning_channel_id")
        msg_id = g.get("warning_message_id")
        if not ch_id or not msg_id:
            return
        ch = guild.get_channel(ch_id)
        if not ch:
            return
        try:
            msg = await ch.fetch_message(msg_id)
            embed, view, logo_file = self.build_warning_card(guild)
            if logo_file:
                await msg.edit(embed=embed, view=view, attachments=[logo_file])
            else:
                await msg.edit(embed=embed, view=view)
        except discord.HTTPException:
            pass

    def build_setup_embed(self, guild: discord.Guild) -> discord.Embed:
        g = self.get_guild(guild.id)
        trap_ch = guild.get_channel(g["channel_id"]) if g.get("channel_id") else None
        log_ch = guild.get_channel(g["log_channel_id"]) if g.get("log_channel_id") else None
        act = g.get("action", "ban")
        embed = discord.Embed(
            title="🍯 Menu Setup Honeypot (Bẫy Spam / Hack)",
            description=(
                "Tài khoản bị hack hoặc bot spam gửi tin nhắn vào kênh Honeypot sẽ bị xử lý tự động ngay lập tức.\n"
                "*Admin, Owner, Quản lý và các đối tượng trong Whitelist luôn được miễn trừ.*"
            ),
            color=discord.Color.gold(),
        )
        embed.add_field(name="Trạng thái", value="✅ Đang bật" if g.get("enabled") else "❌ Đang tắt", inline=True)
        embed.add_field(name="Kênh Honeypot", value=trap_ch.mention if trap_ch else "`Chưa chọn`", inline=True)
        embed.add_field(name="Kênh Log", value=log_ch.mention if log_ch else "`Chưa chọn`", inline=True)
        embed.add_field(name="Hình phạt", value=ACTION_LABELS.get(act, act), inline=False)
        embed.add_field(name="Đã bắt", value=f"**{g.get('caught_count', 0)}** tài khoản", inline=True)
        wl_u = len(g.get("whitelist_users", []))
        wl_r = len(g.get("whitelist_roles", []))
        embed.add_field(name="Whitelist", value=f"{wl_u} user • {wl_r} role", inline=True)
        embed.set_footer(text="Miễn trừ thêm: t!honeypot_wl add/remove @user|@role")
        return embed

    def _is_exempt(self, member: discord.Member, g: dict) -> bool:
        if member.bot:
            return True
        if member.id == member.guild.owner_id:
            return True
        if self.bot.owner_id and member.id == self.bot.owner_id:
            return True
        if self.bot.owner_ids and member.id in self.bot.owner_ids:
            return True
        perms = member.guild_permissions
        if perms.administrator or perms.manage_guild or perms.manage_messages:
            return True
        if member.id in g.get("whitelist_users", []):
            return True
        wl_roles = set(g.get("whitelist_roles", []))
        if wl_roles and any(r.id in wl_roles for r in member.roles):
            return True
        return False

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if not message.guild or not isinstance(message.author, discord.Member):
            return
        g = self.get_guild(message.guild.id)
        if not g.get("enabled") or message.channel.id != g.get("channel_id"):
            return
        if self._is_exempt(message.author, g):
            return

        member = message.author
        guild = message.guild
        content_preview = (message.content or "[Không có chữ / chỉ có ảnh hoặc embed]")[:900]
        action = g.get("action", "ban")
        reason = f"Honeypot: Gửi tin nhắn vào kênh bẫy #{message.channel.name}"

        # Xóa tin nhắn bẫy ngay lập tức
        try:
            await message.delete()
        except discord.HTTPException:
            pass

        # Gửi DM thông báo (tránh trường hợp người thật bấm nhầm hoặc chủ acc bị hack biết)
        if action in ("ban", "kick", "softban"):
            try:
                await member.send(
                    f"⚠️ Bạn đã bị xử lý (**{action}**) tại **{guild.name}** vì gửi tin nhắn vào kênh bẫy chống spam **#{message.channel.name}**.\n"
                    "Nếu tài khoản của bạn vừa bị hack/chiếm quyền, hãy đổi mật khẩu Discord và bật 2FA trước khi xin vào lại."
                )
            except discord.HTTPException:
                pass

        action_result = ""
        try:
            if action == "ban":
                await guild.ban(member, reason=reason, delete_message_seconds=86400)
                action_result = "🔨 Đã **Ban vĩnh viễn** & xóa tin nhắn 24h."
            elif action == "softban":
                await guild.ban(member, reason=reason, delete_message_seconds=86400)
                await guild.unban(member, reason="Honeypot Softban")
                action_result = "🧹 Đã **Softban** (Ban + Unban) & xóa tin nhắn 24h."
            elif action == "kick":
                await member.kick(reason=reason)
                action_result = "👢 Đã **Kick** khỏi server."
            elif action == "timeout":
                until = discord.utils.utcnow() + datetime.timedelta(days=7)
                await member.timeout(until, reason=reason)
                action_result = "🔇 Đã **Timeout 7 ngày**."
        except discord.Forbidden:
            action_result = "❌ Thiếu quyền hoặc role của bot thấp hơn thành viên này."
        except discord.HTTPException as e:
            action_result = f"❌ Lỗi thực thi: `{e}`"

        g["caught_count"] = int(g.get("caught_count", 0)) + 1
        self.save()
        await self.refresh_warning_card(guild)

        log_ch_id = g.get("log_channel_id")
        log_ch = guild.get_channel(log_ch_id) if log_ch_id else None
        if log_ch:
            embed = discord.Embed(
                title="🍯 Phát Hiện Dính Bẫy Honeypot!",
                color=discord.Color.red(),
                timestamp=discord.utils.utcnow(),
            )
            embed.set_thumbnail(url=member.display_avatar.url)
            embed.add_field(name="Thành viên", value=f"{member.mention} (`{member}`)\nID: `{member.id}`", inline=True)
            embed.add_field(name="Kênh bẫy", value=message.channel.mention, inline=True)
            embed.add_field(name="Xử lý", value=action_result, inline=False)
            embed.add_field(name="Nội dung đã gửi", value=f"```{content_preview}```", inline=False)
            try:
                await log_ch.send(embed=embed)
            except discord.HTTPException:
                pass

    @commands.hybrid_command(name="honeypotsetup", aliases=["honeypot", "hpsetup"])
    @commands.has_permissions(administrator=True)
    @commands.guild_only()
    async def honeypotsetup(self, ctx):
        """(Admin) Mở menu cài đặt Honeypot chống spam/hack."""
        g = self.get_guild(ctx.guild.id)
        await ctx.send(
            embed=self.build_setup_embed(ctx.guild),
            view=HoneypotSetupView(self, ctx.author.id, g.get("action", "ban")),
        )

    @commands.command(name="honeypot_wl", aliases=["hpwl"])
    @commands.has_permissions(administrator=True)
    @commands.guild_only()
    async def honeypot_wl(self, ctx, mode: str = None, target: discord.Member | discord.Role = None):
        """(Admin) Thêm/gỡ user hoặc role khỏi whitelist Honeypot: t!honeypot_wl add @role"""
        g = self.get_guild(ctx.guild.id)
        if not mode or mode.lower() not in ("add", "remove", "rm", "del", "list"):
            return await ctx.send("Dùng: `t!honeypot_wl add @user|@role`, `t!honeypot_wl remove @user|@role` hoặc `t!honeypot_wl list`.")

        if mode.lower() == "list":
            users = [f"<@{uid}>" for uid in g.get("whitelist_users", [])]
            roles = [f"<@&{rid}>" for rid in g.get("whitelist_roles", [])]
            return await ctx.send(
                f"🍯 **Whitelist Honeypot:**\n"
                f"• Users: {', '.join(users) if users else '`Trống`'}\n"
                f"• Roles: {', '.join(roles) if roles else '`Trống`'}"
            )

        if target is None:
            return await ctx.send("❌ Hãy tag `@user` hoặc `@role` cần thêm/gỡ.")

        key = "whitelist_roles" if isinstance(target, discord.Role) else "whitelist_users"
        lst = g.setdefault(key, [])
        if mode.lower() == "add":
            if target.id not in lst:
                lst.append(target.id)
                self.save()
            await ctx.send(f"✅ Đã thêm {target.mention} vào whitelist Honeypot.")
        else:
            if target.id in lst:
                lst.remove(target.id)
                self.save()
                await ctx.send(f"🗑️ Đã gỡ {target.mention} khỏi whitelist Honeypot.")
            else:
                await ctx.send(f"ℹ️ {target.mention} không có trong whitelist.")


async def setup(bot):
    await bot.add_cog(HoneypotCog(bot))

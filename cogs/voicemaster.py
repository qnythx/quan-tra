from __future__ import annotations

import json
import os
import shutil

import discord
from discord.ext import commands

VM_FILE = "json/voicemaster.json"


# ---------------------------------------------------------------------------
# Modals (tất cả label <= 45 ký tự theo giới hạn Discord)
# ---------------------------------------------------------------------------
class RenameModal(discord.ui.Modal, title="Đổi tên phòng thoại"):
    name_input = discord.ui.TextInput(
        label="Tên phòng mới",
        placeholder="VD: Phòng chill của Gold",
        max_length=80,
    )

    def __init__(self, cog: "VoiceMasterCog", channel: discord.VoiceChannel):
        super().__init__()
        self.cog = cog
        self.channel = channel

    async def on_submit(self, interaction: discord.Interaction):
        new_name = self.name_input.value.strip()
        if not new_name:
            return await interaction.response.send_message("❌ Tên phòng không được để trống.", ephemeral=True)
        await self.channel.edit(name=new_name)
        self.cog.user_names[str(interaction.user.id)] = new_name
        self.cog._save()
        await interaction.response.send_message(
            f"✅ Đã đổi tên phòng thành **{new_name}** (đã lưu cho lần sau).", ephemeral=True
        )


class LimitModal(discord.ui.Modal, title="Giới hạn số người"):
    limit_input = discord.ui.TextInput(
        label="Số người tối đa (0 = không giới hạn)",
        placeholder="VD: 5",
        max_length=2,
    )

    def __init__(self, channel: discord.VoiceChannel):
        super().__init__()
        self.channel = channel

    async def on_submit(self, interaction: discord.Interaction):
        try:
            val = int(self.limit_input.value.strip())
            if not 0 <= val <= 99:
                raise ValueError
        except ValueError:
            return await interaction.response.send_message("❌ Nhập số từ `0` đến `99`.", ephemeral=True)
        await self.channel.edit(user_limit=val)
        msg = "không giới hạn" if val == 0 else f"**{val}** người"
        await interaction.response.send_message(f"✅ Đã đặt giới hạn phòng: {msg}.", ephemeral=True)


class StatusModal(discord.ui.Modal, title="Đặt trạng thái kênh thoại"):
    status_input = discord.ui.TextInput(
        label="Trạng thái mới (để trống để xóa)",
        placeholder="VD: Đang nghe nhạc / Chơi game...",
        required=False,
        max_length=120,
    )

    def __init__(self, channel: discord.VoiceChannel):
        super().__init__()
        self.channel = channel

    async def on_submit(self, interaction: discord.Interaction):
        st = self.status_input.value.strip() or None
        try:
            await self.channel.edit(status=st)
            await interaction.response.send_message(
                f"💬 Đã đặt trạng thái: **{st}**" if st else "💬 Đã xóa trạng thái phòng.", ephemeral=True
            )
        except Exception as e:
            await interaction.response.send_message(f"❌ Không thể đặt trạng thái: `{e}`", ephemeral=True)


class BitrateModal(discord.ui.Modal, title="Chỉnh chất lượng âm thanh (Bitrate)"):
    bitrate_input = discord.ui.TextInput(
        label="Bitrate (kbps, VD: 64, 96, 128...)",
        placeholder="64",
        max_length=4,
    )

    def __init__(self, channel: discord.VoiceChannel):
        super().__init__()
        self.channel = channel

    async def on_submit(self, interaction: discord.Interaction):
        max_kbps = int(interaction.guild.bitrate_limit // 1000)
        try:
            kbps = int(self.bitrate_input.value.strip())
            if not 8 <= kbps <= max_kbps:
                raise ValueError
        except ValueError:
            return await interaction.response.send_message(
                f"❌ Nhập số từ `8` đến `{max_kbps}` kbps (tùy cấp Boost của server).", ephemeral=True
            )
        await self.channel.edit(bitrate=kbps * 1000)
        await interaction.response.send_message(f"🎚️ Đã chỉnh Bitrate thành **{kbps} kbps**.", ephemeral=True)


# ---------------------------------------------------------------------------
# Ephemeral Sub-Views
# ---------------------------------------------------------------------------
class RegionSelectView(discord.ui.View):
    def __init__(self, channel: discord.VoiceChannel):
        super().__init__(timeout=45)
        self.channel = channel

    @discord.ui.select(
        placeholder="🌐 Chọn khu vực máy chủ thoại...",
        options=[
            discord.SelectOption(label="Tự động (Auto)", value="auto", emoji="🌐"),
            discord.SelectOption(label="Singapore", value="singapore", emoji="🇸🇬"),
            discord.SelectOption(label="Hong Kong", value="hongkong", emoji="🇭🇰"),
            discord.SelectOption(label="Japan (Nhật Bản)", value="japan", emoji="🇯🇵"),
            discord.SelectOption(label="Sydney", value="sydney", emoji="🇦🇺"),
            discord.SelectOption(label="US West", value="us-west", emoji="🇺🇸"),
        ],
    )
    async def sel_region(self, interaction: discord.Interaction, select: discord.ui.Select):
        val = select.values[0]
        rtc = None if val == "auto" else val
        await self.channel.edit(rtc_region=rtc)
        await interaction.response.edit_message(content=f"🌐 Đã đổi khu vực thoại sang **{val}**.", view=None)


class PermitUserView(discord.ui.View):
    def __init__(self, channel: discord.VoiceChannel):
        super().__init__(timeout=45)
        self.channel = channel

    @discord.ui.select(cls=discord.ui.UserSelect, placeholder="✅ Chọn người được phép vào phòng...", max_values=5)
    async def select_users(self, interaction: discord.Interaction, select: discord.ui.UserSelect):
        mentions = []
        for target in select.values:
            if isinstance(target, discord.Member):
                await self.channel.set_permissions(target, connect=True, view_channel=True)
                mentions.append(target.mention)
        await interaction.response.edit_message(
            content=f"✅ Đã cấp quyền vào phòng cho: {', '.join(mentions) or 'Không có'}", view=None
        )


class RejectUserView(discord.ui.View):
    def __init__(self, channel: discord.VoiceChannel):
        super().__init__(timeout=45)
        self.channel = channel

    @discord.ui.select(cls=discord.ui.UserSelect, placeholder="🚫 Chọn người muốn đuổi & chặn...", max_values=5)
    async def select_users(self, interaction: discord.Interaction, select: discord.ui.UserSelect):
        kicked = []
        for target in select.values:
            if not isinstance(target, discord.Member) or target.id == interaction.user.id:
                continue
            await self.channel.set_permissions(target, connect=False)
            if target.voice and target.voice.channel == self.channel:
                try:
                    await target.move_to(None)
                except discord.HTTPException:
                    pass
            kicked.append(target.mention)
        await interaction.response.edit_message(
            content=f"🚫 Đã chặn & đuổi khỏi phòng: {', '.join(kicked) or 'Không có ai hợp lệ'}", view=None
        )


class InviteUserView(discord.ui.View):
    def __init__(self, channel: discord.VoiceChannel):
        super().__init__(timeout=45)
        self.channel = channel

    @discord.ui.select(cls=discord.ui.UserSelect, placeholder="📩 Chọn người muốn gửi link mời vào phòng...")
    async def select_user(self, interaction: discord.Interaction, select: discord.ui.UserSelect):
        target = select.values[0]
        if not isinstance(target, discord.Member):
            return await interaction.response.edit_message(content="❌ Không tìm thấy thành viên.", view=None)
        await self.channel.set_permissions(target, connect=True, view_channel=True)
        inv = await self.channel.create_invite(max_age=3600, max_uses=5)
        try:
            await target.send(f"📩 **{interaction.user.display_name}** mời bạn vào phòng thoại **{self.channel.name}**: {inv.url}")
            await interaction.response.edit_message(content=f"📩 Đã gửi link mời qua DM cho {target.mention}!", view=None)
        except discord.HTTPException:
            await interaction.response.edit_message(
                content=f"⚠️ Không gửi DM được cho {target.mention} (họ khóa DM). Link mời của bạn: {inv.url}", view=None
            )


class TransferOwnerView(discord.ui.View):
    def __init__(self, cog: "VoiceMasterCog", channel: discord.VoiceChannel):
        super().__init__(timeout=45)
        self.cog = cog
        self.channel = channel

    @discord.ui.select(cls=discord.ui.UserSelect, placeholder="👑 Chọn chủ phòng mới...")
    async def select_user(self, interaction: discord.Interaction, select: discord.ui.UserSelect):
        target = select.values[0]
        if not isinstance(target, discord.Member) or target.bot:
            return await interaction.response.edit_message(content="❌ Không thể chuyển quyền cho bot.", view=None)
        if not target.voice or target.voice.channel != self.channel:
            return await interaction.response.edit_message(content="❌ Người này phải đang ở trong phòng của bạn.", view=None)
        self.cog.temp_owners[self.channel.id] = target.id
        await self.channel.set_permissions(target, connect=True, view_channel=True, manage_channels=True, move_members=True)
        await interaction.response.edit_message(content=f"👑 Đã chuyển quyền chủ phòng cho {target.mention}!", view=None)


# ---------------------------------------------------------------------------
# Main Persistent Interface View (2 Dropdowns + Load/Save Settings)
# ---------------------------------------------------------------------------
class VoiceMasterView(discord.ui.View):
    def __init__(self, cog: "VoiceMasterCog"):
        super().__init__(timeout=None)
        self.cog = cog

    async def _check_owner(self, interaction: discord.Interaction, allow_non_owner: bool = False) -> discord.VoiceChannel | None:
        user = interaction.user
        if not isinstance(user, discord.Member) or not user.voice or not user.voice.channel:
            await interaction.response.send_message("❌ Bạn cần ở trong một kênh thoại tạm.", ephemeral=True)
            return None
        ch = user.voice.channel
        owner_id = self.cog.temp_owners.get(ch.id)
        if owner_id is None:
            await interaction.response.send_message("❌ Đây không phải phòng tạm của VoiceMaster.", ephemeral=True)
            return None
        if not allow_non_owner and owner_id != user.id:
            await interaction.response.send_message("❌ Chỉ chủ phòng mới dùng được tính năng này.", ephemeral=True)
            return None
        return ch

    @discord.ui.select(
        placeholder="⚙️ Cài đặt kênh (Change channel settings)",
        custom_id="vm:settings_select",
        min_values=1,
        max_values=1,
        options=[
            discord.SelectOption(label="Name", value="name", emoji="✏️", description="Đổi tên phòng thoại"),
            discord.SelectOption(label="Limit", value="limit", emoji="👥", description="Giới hạn số người (0-99)"),
            discord.SelectOption(label="Status", value="status", emoji="💬", description="Đặt trạng thái cho kênh thoại"),
            discord.SelectOption(label="Game", value="game", emoji="🎮", description="Đổi tên phòng theo game bạn đang chơi"),
            discord.SelectOption(label="Bitrate", value="bitrate", emoji="🎚️", description="Chỉnh chất lượng âm thanh (kbps)"),
            discord.SelectOption(label="Region", value="region", emoji="🌐", description="Đổi khu vực máy chủ thoại"),
            discord.SelectOption(label="NSFW", value="nsfw", emoji="🔞", description="Bật/tắt chế độ kênh 18+"),
            discord.SelectOption(label="Claim", value="claim", emoji="👑", description="Nhận quyền chủ phòng nếu chủ cũ đã thoát"),
        ],
        row=0,
    )
    async def sel_settings(self, interaction: discord.Interaction, select: discord.ui.Select):
        act = select.values[0]
        if act == "claim":
            ch = await self._check_owner(interaction, allow_non_owner=True)
            if not ch:
                return
            owner_id = self.cog.temp_owners.get(ch.id)
            if owner_id == interaction.user.id:
                return await interaction.response.send_message("👑 Bạn đã là chủ phòng rồi.", ephemeral=True)
            if any(m.id == owner_id for m in ch.members):
                return await interaction.response.send_message("❌ Chủ phòng cũ vẫn còn ở trong phòng.", ephemeral=True)
            self.cog.temp_owners[ch.id] = interaction.user.id
            await ch.set_permissions(interaction.user, connect=True, view_channel=True, manage_channels=True, move_members=True)
            return await interaction.response.send_message(f"👑 {interaction.user.mention} đã nhận quyền chủ phòng!", ephemeral=True)

        ch = await self._check_owner(interaction)
        if not ch:
            return

        if act == "name":
            await interaction.response.send_modal(RenameModal(self.cog, ch))
        elif act == "limit":
            await interaction.response.send_modal(LimitModal(ch))
        elif act == "status":
            await interaction.response.send_modal(StatusModal(ch))
        elif act == "game":
            act_obj = interaction.user.activity
            if not act_obj or not getattr(act_obj, "name", None):
                return await interaction.response.send_message("❌ Bạn chưa bật hiển thị game/hoạt động trên Discord.", ephemeral=True)
            new_name = f"🎮 {act_obj.name}"[:80]
            await ch.edit(name=new_name)
            await interaction.response.send_message(f"🎮 Đã đổi tên phòng theo game: **{new_name}**", ephemeral=True)
        elif act == "bitrate":
            await interaction.response.send_modal(BitrateModal(ch))
        elif act == "region":
            await interaction.response.send_message("Chọn khu vực mới cho phòng:", view=RegionSelectView(ch), ephemeral=True)
        elif act == "nsfw":
            new_state = not ch.nsfw
            await ch.edit(nsfw=new_state)
            await interaction.response.send_message(
                "🔞 Đã **bật** chế độ NSFW cho phòng." if new_state else "✅ Đã **tắt** chế độ NSFW.", ephemeral=True
            )

    @discord.ui.select(
        placeholder="🛡️ Quyền hạn kênh (Change channel permissions)",
        custom_id="vm:perms_select",
        min_values=1,
        max_values=1,
        options=[
            discord.SelectOption(label="Lock", value="lock", emoji="🔒", description="Khóa phòng không cho người khác vào"),
            discord.SelectOption(label="Unlock", value="unlock", emoji="🔓", description="Mở khóa phòng cho mọi người"),
            discord.SelectOption(label="Permit", value="permit", emoji="✅", description="Cho phép thành viên chỉ định vào phòng"),
            discord.SelectOption(label="Reject", value="reject", emoji="🚫", description="Đuổi & chặn thành viên khỏi phòng"),
            discord.SelectOption(label="Invite", value="invite", emoji="📩", description="Gửi link mời vào phòng qua DM"),
            discord.SelectOption(label="Ghost", value="ghost", emoji="👻", description="Ẩn phòng khỏi danh sách kênh"),
            discord.SelectOption(label="Unghost", value="unghost", emoji="👁️", description="Hiện lại phòng cho mọi người"),
            discord.SelectOption(label="Transfer", value="transfer", emoji="👑", description="Chuyển quyền chủ phòng cho người khác"),
        ],
        row=1,
    )
    async def sel_perms(self, interaction: discord.Interaction, select: discord.ui.Select):
        ch = await self._check_owner(interaction)
        if not ch:
            return
        act = select.values[0]
        everyone = interaction.guild.default_role

        if act == "lock":
            await ch.set_permissions(everyone, connect=False)
            await interaction.response.send_message("🔒 Đã khóa phòng.", ephemeral=True)
        elif act == "unlock":
            await ch.set_permissions(everyone, connect=None)
            await interaction.response.send_message("🔓 Đã mở khóa phòng.", ephemeral=True)
        elif act == "permit":
            await interaction.response.send_message("Chọn người được phép vào phòng:", view=PermitUserView(ch), ephemeral=True)
        elif act == "reject":
            await interaction.response.send_message("Chọn người muốn đuổi & chặn:", view=RejectUserView(ch), ephemeral=True)
        elif act == "invite":
            await interaction.response.send_message("Chọn người muốn mời vào phòng:", view=InviteUserView(ch), ephemeral=True)
        elif act == "ghost":
            await ch.set_permissions(everyone, view_channel=False)
            await interaction.response.send_message("👻 Đã ẩn phòng.", ephemeral=True)
        elif act == "unghost":
            await ch.set_permissions(everyone, view_channel=None)
            await interaction.response.send_message("👁️ Đã hiện phòng.", ephemeral=True)
        elif act == "transfer":
            await interaction.response.send_message("Chọn chủ phòng mới:", view=TransferOwnerView(self.cog, ch), ephemeral=True)

    @discord.ui.button(label="Load Settings", emoji="⚙️", style=discord.ButtonStyle.primary, custom_id="vm:load_settings", row=2)
    async def btn_load_settings(self, interaction: discord.Interaction, button: discord.ui.Button):
        ch = await self._check_owner(interaction)
        if not ch:
            return
        uid = str(interaction.user.id)
        prof = self.cog.user_profiles.get(uid)
        if not prof and uid not in self.cog.user_names:
            return await interaction.response.send_message(
                "ℹ️ Bạn chưa lưu cấu hình nào. Hãy chỉnh phòng ưng ý rồi bấm **Save Settings**!", ephemeral=True
            )
        kwargs = {}
        if prof:
            if prof.get("name"):
                kwargs["name"] = prof["name"][:80]
            if prof.get("limit") is not None:
                kwargs["user_limit"] = int(prof["limit"])
            if prof.get("bitrate"):
                max_b = int(interaction.guild.bitrate_limit)
                kwargs["bitrate"] = min(int(prof["bitrate"]), max_b)
            if prof.get("nsfw") is not None:
                kwargs["nsfw"] = bool(prof["nsfw"])
        elif uid in self.cog.user_names:
            kwargs["name"] = self.cog.user_names[uid][:80]
        if kwargs:
            await ch.edit(**kwargs)
        await interaction.response.send_message("✅ Đã tải & áp dụng cài đặt phòng đã lưu của bạn!", ephemeral=True)

    @discord.ui.button(label="Save Settings", emoji="💾", style=discord.ButtonStyle.secondary, custom_id="vm:save_settings", row=2)
    async def btn_save_settings(self, interaction: discord.Interaction, button: discord.ui.Button):
        ch = await self._check_owner(interaction)
        if not ch:
            return
        uid = str(interaction.user.id)
        self.cog.user_names[uid] = ch.name
        self.cog.user_profiles[uid] = {
            "name": ch.name,
            "limit": ch.user_limit,
            "bitrate": ch.bitrate,
            "nsfw": ch.nsfw,
        }
        self.cog._save()
        await interaction.response.send_message("💾 Đã lưu cấu hình phòng hiện tại (Tên, Giới hạn, Bitrate, NSFW) cho các lần sau!", ephemeral=True)


# ---------------------------------------------------------------------------
# Cog
# ---------------------------------------------------------------------------
class VoiceMasterCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.creators: dict[str, int] = {}
        self.user_names: dict[str, str] = {}
        self.user_profiles: dict[str, dict] = {}
        self.temp_owners: dict[int, int] = {}
        self._load()

    def _load(self):
        if os.path.exists(VM_FILE):
            try:
                with open(VM_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if "creators" in data or "user_names" in data or "user_profiles" in data:
                    self.creators = {str(k): int(v) for k, v in data.get("creators", {}).items()}
                    self.user_names = {str(k): str(v) for k, v in data.get("user_names", {}).items()}
                    self.user_profiles = dict(data.get("user_profiles", {}))
                else:
                    self.creators = {str(k): int(v) for k, v in data.items()}
            except Exception as e:
                print(f"Lỗi tải {VM_FILE}: {e}")

    def _save(self):
        try:
            if shutil.disk_usage(".").free < 65536:
                return
            tmp = VM_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "creators": self.creators,
                        "user_names": self.user_names,
                        "user_profiles": self.user_profiles,
                    },
                    f,
                    indent=4,
                    ensure_ascii=False,
                )
            os.replace(tmp, VM_FILE)
        except Exception as e:
            print(f"Lỗi lưu {VM_FILE}: {e}")

    async def cog_load(self):
        self.bot.add_view(VoiceMasterView(self))

    def build_interface_embed(self, guild: discord.Guild | None = None) -> discord.Embed:
        embed = discord.Embed(
            title="⚙️ Chào mừng đến với phòng thoại riêng của bạn",
            description=(
                "Điều khiển phòng thoại bằng 2 menu thả xuống bên dưới:\n"
                "• **Cài đặt kênh:** Đổi tên, giới hạn, trạng thái, game, bitrate, khu vực, NSFW, Claim\n"
                "• **Quyền hạn kênh:** Lock, Unlock, Permit, Reject, Invite, Ghost, Unghost, Transfer\n\n"
                "Bấm **Save Settings** để lưu cấu hình phòng ưng ý, lần sau vào phòng mới chỉ cần bấm **Load Settings**!"
            ),
            color=discord.Color.blurple(),
        )
        embed.add_field(name="Channel Settings", value="Dùng menu `⚙️ Cài đặt kênh` bên dưới", inline=False)
        embed.add_field(name="Channel Permissions", value="Dùng menu `🛡️ Quyền hạn kênh` bên dưới", inline=False)
        if guild and guild.icon:
            embed.set_thumbnail(url=guild.icon.url)
        elif self.bot.user and self.bot.user.display_avatar:
            embed.set_thumbnail(url=self.bot.user.display_avatar.url)
        return embed

    @commands.hybrid_command(name="vmsetup")
    @commands.has_permissions(administrator=True)
    async def vmsetup(self, ctx, channel: discord.VoiceChannel = None):
        """Gắn kênh thoại Tạo Phòng (Join-to-Create) giống VoiceMaster."""
        if channel is None:
            cat = ctx.channel.category
            channel = await ctx.guild.create_voice_channel("➕ Tạo Phòng", category=cat)
        self.creators[str(ctx.guild.id)] = channel.id
        self._save()
        await ctx.send(f"✅ Đã đặt kênh tạo phòng VoiceMaster: **{channel.name}** (`{channel.id}`).")

    @commands.hybrid_command(name="vminterface")
    @commands.has_permissions(administrator=True)
    async def vminterface(self, ctx):
        """Gửi bảng điều khiển VoiceMaster vào kênh hiện tại."""
        await ctx.send(embed=self.build_interface_embed(ctx.guild), view=VoiceMasterView(self))

    @commands.Cog.listener()
    async def on_voice_state_update(self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
        if member.bot:
            return

        # 1) Tạo phòng mới khi vào kênh Join-to-Create
        creator_id = self.creators.get(str(member.guild.id))
        if after.channel and creator_id and after.channel.id == creator_id:
            try:
                overwrites = dict(after.channel.overwrites)
                overwrites[member] = discord.PermissionOverwrite(
                    connect=True, view_channel=True, manage_channels=True, move_members=True
                )
                uid = str(member.id)
                prof = self.user_profiles.get(uid, {})
                room_name = prof.get("name") or self.user_names.get(uid) or f"🔊 Phòng của {member.display_name}"
                create_kwargs = {
                    "name": room_name[:90],
                    "category": after.channel.category,
                    "overwrites": overwrites,
                }
                if prof.get("limit") is not None:
                    create_kwargs["user_limit"] = int(prof["limit"])
                if prof.get("bitrate"):
                    create_kwargs["bitrate"] = min(int(prof["bitrate"]), int(member.guild.bitrate_limit))
                if prof.get("nsfw") is not None:
                    create_kwargs["nsfw"] = bool(prof["nsfw"])

                new_ch = await member.guild.create_voice_channel(**create_kwargs)
                self.temp_owners[new_ch.id] = member.id
                await member.move_to(new_ch)
                await new_ch.send(
                    content=member.mention,
                    embed=self.build_interface_embed(member.guild),
                    view=VoiceMasterView(self),
                )
            except Exception as e:
                print(f"[voicemaster] loi tao phong: {e}")

        # 2) Xóa phòng tạm khi trống người
        if before.channel and before.channel.id in self.temp_owners:
            if len(before.channel.members) == 0:
                self.temp_owners.pop(before.channel.id, None)
                try:
                    await before.channel.delete(reason="Phòng tạm VoiceMaster đã trống")
                except Exception:
                    pass


async def setup(bot):
    await bot.add_cog(VoiceMasterCog(bot))

import datetime
import json
import os
import re
from typing import Optional

import discord
from discord.ext import commands

STALK_DATA_FILE = "json/stalk_config.json"
STALK_CATEGORY_NAME = "✧.*stalk server*.✧"
VN_TZ = datetime.timezone(datetime.timedelta(hours=7))


def _vn_time_str(dt: Optional[datetime.datetime] = None) -> str:
    now = dt.astimezone(VN_TZ) if dt else datetime.datetime.now(VN_TZ)
    unix_ts = int(now.timestamp())
    return f"{now.strftime('%H:%M:%S %d/%m/%Y')} (<t:{unix_ts}:R>)"


def _slugify_channel(name: str, guild_id: int) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9\u00C0-\u024F\u1E00-\u1EFF_-]+", "-", name.lower()).strip("-")
    if not cleaned:
        cleaned = "server"
    return f"˙☆₊˙{cleaned[:60]}-{str(guild_id)[-4:]}⋆𐙚₊˙"


class StalkCog(commands.Cog, name="Stalk"):
    """(Owner) Theo dõi toàn bộ kênh text và voice của 1 server dồn về 1 kênh duy nhất."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.configs: dict[str, dict] = {}
        self._webhook_cache: dict[int, discord.Webhook] = {}
        self._load_configs()

    def _load_configs(self):
        if os.path.exists(STALK_DATA_FILE):
            try:
                with open(STALK_DATA_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    self.configs = data
            except Exception as e:
                print(f"[stalk] load error: {e}")

    def _save_configs(self):
        try:
            with open(STALK_DATA_FILE, "w", encoding="utf-8") as f:
                json.dump(self.configs, f, indent=2, ensure_ascii=False)
        except Exception as e:
            print(f"[stalk] save error: {e}")

    def _is_owner(self, user_id: int) -> bool:
        if self.bot.owner_id and user_id == self.bot.owner_id:
            return True
        if self.bot.owner_ids and user_id in self.bot.owner_ids:
            return True
        return False

    async def _get_webhook(self, channel: discord.TextChannel) -> Optional[discord.Webhook]:
        cached = self._webhook_cache.get(channel.id)
        if cached is not None:
            return cached
        try:
            webhooks = await channel.webhooks()
            for wh in webhooks:
                if wh.user and self.bot.user and wh.user.id == self.bot.user.id:
                    self._webhook_cache[channel.id] = wh
                    return wh
            wh = await channel.create_webhook(name="Stalk Star Light", reason="Webhook log cho t!stalk")
            self._webhook_cache[channel.id] = wh
            return wh
        except discord.HTTPException:
            return None

    async def _send_log(
        self,
        target_guild_id: int,
        *,
        username: str,
        avatar_url: Optional[str] = None,
        content: Optional[str] = None,
        embed: Optional[discord.Embed] = None,
    ):
        cfg = self.configs.get(str(target_guild_id))
        if not cfg:
            return

        log_ch_id = cfg.get("log_channel_id")
        if not log_ch_id:
            return

        log_ch = self.bot.get_channel(int(log_ch_id))
        if not isinstance(log_ch, discord.TextChannel):
            return

        wh = await self._get_webhook(log_ch)
        safe_mentions = discord.AllowedMentions.none()
        if wh is not None:
            try:
                await wh.send(
                    content=content[:2000] if content else None,
                    embed=embed,
                    username=username[:80],
                    avatar_url=avatar_url,
                    allowed_mentions=safe_mentions,
                )
                return
            except discord.HTTPException:
                self._webhook_cache.pop(log_ch.id, None)

        try:
            await log_ch.send(
                content=content[:2000] if content else None,
                embed=embed,
                allowed_mentions=safe_mentions,
            )
        except discord.HTTPException:
            pass

    @commands.group(name="stalk", invoke_without_command=True)
    async def stalk_group(self, ctx: commands.Context, server_id: Optional[int] = None):
        """(Owner) Bật theo dõi toàn bộ kênh chat + voice của server_id vào danh mục stalk star light."""
        if not self._is_owner(ctx.author.id):
            return await ctx.send("❌ Lệnh này chỉ dành riêng cho Owner.")
        if not ctx.guild:
            return await ctx.send("❌ Hãy chạy lệnh này trong server mà mày muốn đặt kênh log.")
        if server_id is None:
            return await ctx.send("❌ Nhập ID server cần stalk: `t!stalk <server_id>` (hoặc `t!stalk list`, `t!stalk off <server_id>`).")

        target_guild = self.bot.get_guild(server_id)
        if target_guild is None:
            return await ctx.send(f"❌ Bot chưa có mặt trong server `{server_id}` hoặc ID không đúng.")

        if not ctx.guild.me.guild_permissions.manage_channels or not ctx.guild.me.guild_permissions.manage_webhooks:
            return await ctx.send("❌ Bot cần quyền **Quản lý Kênh** và **Quản lý Webhook** ở server này.")

        msg = await ctx.send(f"⏳ Đang tạo danh mục `{STALK_CATEGORY_NAME}` và kênh log cho **{target_guild.name}**...")

        category = discord.utils.find(
            lambda c: c.name.lower() in {STALK_CATEGORY_NAME.lower(), "stalk star light", "✧.*stalk star light*.✧", "stalk server"},
            ctx.guild.categories,
        )
        if category is not None and category.name != STALK_CATEGORY_NAME:
            try:
                await category.edit(name=STALK_CATEGORY_NAME, reason=f"Đổi style danh mục bởi {ctx.author}")
            except discord.HTTPException:
                pass
        if category is None:
            overwrites = {
                ctx.guild.default_role: discord.PermissionOverwrite(view_channel=False),
                ctx.guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True, manage_webhooks=True),
                ctx.author: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
            }
            try:
                category = await ctx.guild.create_category(
                    name=STALK_CATEGORY_NAME,
                    overwrites=overwrites,
                    reason=f"Stalk setup bởi {ctx.author}",
                )
            except discord.HTTPException as e:
                return await msg.edit(content=f"❌ Không tạo được danh mục: `{e}`")

        existing_cfg = self.configs.get(str(server_id))
        log_channel = None
        if existing_cfg:
            ch = ctx.guild.get_channel(int(existing_cfg.get("log_channel_id", 0)))
            if isinstance(ch, discord.TextChannel):
                log_channel = ch

        if log_channel is None:
            ch_name = _slugify_channel(target_guild.name, target_guild.id)
            overwrites = {
                ctx.guild.default_role: discord.PermissionOverwrite(view_channel=False),
                ctx.guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_webhooks=True),
                ctx.author: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
            }
            try:
                log_channel = await ctx.guild.create_text_channel(
                    name=ch_name,
                    category=category,
                    overwrites=overwrites,
                    topic=f"Stalk all text & voice | Server: {target_guild.name} ({target_guild.id})",
                    reason=f"Stalk setup bởi {ctx.author}",
                )
            except discord.HTTPException as e:
                return await msg.edit(content=f"❌ Không tạo được kênh log: `{e}`")

        wh = await self._get_webhook(log_channel)
        self.configs[str(server_id)] = {
            "target_guild_id": server_id,
            "target_name": target_guild.name,
            "log_guild_id": ctx.guild.id,
            "log_channel_id": log_channel.id,
            "webhook_id": wh.id if wh else None,
            "created_at": _vn_time_str(),
        }
        self._save_configs()

        await msg.edit(
            content=(
                f"✅ Đã bật **stalk** cho server **{target_guild.name}** (`{target_guild.id}`)!\n"
                f"• Danh mục: **{category.name}**\n"
                f"• Kênh gom all text + voice: {log_channel.mention}\n"
                f"• Webhook: {'🟢 Đã gắn' if wh else '⚠️ Dùng bot gửi thường (thiếu webhook)'}"
            )
        )

    @stalk_group.command(name="restyle", aliases=["style", "rename"])
    async def stalk_restyle(self, ctx: commands.Context):
        """(Owner) Đổi tên danh mục và các kênh stalk hiện có sang style ✧.*...*.✧ / ˙☆₊˙...⋆𐙚₊˙."""
        if not self._is_owner(ctx.author.id):
            return await ctx.send("❌ Lệnh này chỉ dành riêng cho Owner.")
        if not ctx.guild:
            return await ctx.send("❌ Hãy chạy lệnh này trong server chứa danh mục stalk.")

        renamed_cat = False
        category = discord.utils.find(
            lambda c: c.name.lower() in {STALK_CATEGORY_NAME.lower(), "stalk star light", "✧.*stalk star light*.✧", "stalk server"},
            ctx.guild.categories,
        )
        if category is not None and category.name != STALK_CATEGORY_NAME:
            try:
                await category.edit(name=STALK_CATEGORY_NAME, reason=f"Restyle stalk bởi {ctx.author}")
                renamed_cat = True
            except discord.HTTPException:
                pass

        renamed_chs = 0
        for gid, cfg in self.configs.items():
            if int(cfg.get("log_guild_id", 0)) != ctx.guild.id:
                continue
            ch = ctx.guild.get_channel(int(cfg.get("log_channel_id", 0)))
            if isinstance(ch, discord.TextChannel):
                target_name = _slugify_channel(cfg.get("target_name", gid), int(gid))
                if ch.name != target_name:
                    try:
                        await ch.edit(name=target_name, reason=f"Restyle stalk bởi {ctx.author}")
                        renamed_chs += 1
                    except discord.HTTPException:
                        pass

        await ctx.send(
            f"✅ Đã cập nhật style xong: danh mục {'đã đổi' if renamed_cat else 'đã chuẩn sẵn'}, "
            f"đổi tên **{renamed_chs}** kênh log."
        )

    @stalk_group.command(name="off", aliases=["stop", "remove", "del"])
    async def stalk_off(self, ctx: commands.Context, server_id: int):
        """(Owner) Tắt theo dõi server_id (không tự xóa kênh log cũ)."""
        if not self._is_owner(ctx.author.id):
            return await ctx.send("❌ Lệnh này chỉ dành riêng cho Owner.")
        removed = self.configs.pop(str(server_id), None)
        if not removed:
            return await ctx.send(f"ℹ️ Server `{server_id}` hiện không nằm trong danh sách stalk.")
        self._save_configs()
        await ctx.send(f"🛑 Đã tắt stalk cho **{removed.get('target_name', server_id)}** (`{server_id}`).")

    @stalk_group.command(name="list", aliases=["ls"])
    async def stalk_list(self, ctx: commands.Context):
        """(Owner) Xem danh sách các server đang được stalk."""
        if not self._is_owner(ctx.author.id):
            return await ctx.send("❌ Lệnh này chỉ dành riêng cho Owner.")
        if not self.configs:
            return await ctx.send("ℹ️ Chưa có server nào đang được stalk.")
        lines = []
        for gid, cfg in self.configs.items():
            lines.append(f"• **{cfg.get('target_name', gid)}** (`{gid}`) → <#{cfg.get('log_channel_id')}>")
        embed = discord.Embed(
            title="👁️ Danh sách Stalk Star Light",
            description="\n".join(lines[:25]),
            color=discord.Color.dark_purple(),
        )
        await ctx.send(embed=embed)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if not message.guild:
            return
        cfg = self.configs.get(str(message.guild.id))
        if not cfg:
            return
        if message.channel.id == cfg.get("log_channel_id"):
            return
        if message.webhook_id and message.webhook_id == cfg.get("webhook_id"):
            return

        ch_label = f"🔊 #{message.channel.name}" if isinstance(message.channel, discord.VoiceChannel) else f"#{message.channel.name}"
        time_str = _vn_time_str(message.created_at)

        parts = [f"-# 📍 {ch_label} • 🕒 {time_str}"]
        if message.reference and message.reference.resolved and isinstance(message.reference.resolved, discord.Message):
            ref_msg = message.reference.resolved
            ref_preview = (ref_msg.content or "[tệp/embed]").replace("\n", " ")[:80]
            parts.append(f"> ↩️ Trả lời **{ref_msg.author.display_name}**: {ref_preview}")

        if message.content:
            parts.append(message.content)

        if message.attachments:
            att_lines = [f"📎 [{a.filename}]({a.url})" for a in message.attachments]
            parts.append("\n".join(att_lines))

        if message.stickers:
            parts.append("🏷️ Sticker: " + ", ".join(s.name for s in message.stickers))

        embed = None
        if message.embeds and not message.content and not message.attachments:
            src_e = message.embeds[0]
            embed = discord.Embed(
                title=src_e.title or "Embed",
                description=(src_e.description or "")[:1500],
                color=src_e.color or discord.Color.blurple(),
            )

        await self._send_log(
            message.guild.id,
            username=f"{message.author.display_name} (@{message.author.name})",
            avatar_url=message.author.display_avatar.url,
            content="\n".join(parts),
            embed=embed,
        )

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message):
        if not after.guild or str(after.guild.id) not in self.configs:
            return
        if before.content == after.content:
            return
        cfg = self.configs[str(after.guild.id)]
        if after.channel.id == cfg.get("log_channel_id"):
            return

        embed = discord.Embed(
            title=f"✏️ Sửa tin nhắn tại #{after.channel.name}",
            color=discord.Color.orange(),
        )
        embed.add_field(name="Trước", value=(before.content or "*trống*")[:1000], inline=False)
        embed.add_field(name="Sau", value=(after.content or "*trống*")[:1000], inline=False)
        embed.set_footer(text=f"ID: {after.author.id}")

        await self._send_log(
            after.guild.id,
            username=f"{after.author.display_name} (@{after.author.name})",
            avatar_url=after.author.display_avatar.url,
            content=f"-# 📍 #{after.channel.name} • 🕒 {_vn_time_str()}",
            embed=embed,
        )

    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message):
        if not message.guild or str(message.guild.id) not in self.configs:
            return
        cfg = self.configs[str(message.guild.id)]
        if message.channel.id == cfg.get("log_channel_id"):
            return

        embed = discord.Embed(
            title=f"🗑️ Xóa tin nhắn tại #{message.channel.name}",
            description=(message.content or "*Không có nội dung text*")[:1500],
            color=discord.Color.red(),
        )
        if message.attachments:
            embed.add_field(
                name="Đính kèm",
                value="\n".join(a.url for a in message.attachments)[:1000],
                inline=False,
            )
        embed.set_footer(text=f"ID: {message.author.id}")

        await self._send_log(
            message.guild.id,
            username=f"{message.author.display_name} (@{message.author.name})",
            avatar_url=message.author.display_avatar.url,
            content=f"-# 📍 #{message.channel.name} • 🕒 {_vn_time_str()}",
            embed=embed,
        )

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ):
        if str(member.guild.id) not in self.configs:
            return

        events = []
        if before.channel is None and after.channel is not None:
            events.append(f"🔊 **Vào voice** {after.channel.mention} (`{after.channel.name}`)")
        elif before.channel is not None and after.channel is None:
            events.append(f"🔇 **Rời voice** `{before.channel.name}`")
        elif before.channel != after.channel and before.channel and after.channel:
            events.append(f"🔀 **Chuyển voice** từ `{before.channel.name}` → {after.channel.mention} (`{after.channel.name}`)")

        if before.self_mute != after.self_mute:
            events.append("🎙️ Tắt mic" if after.self_mute else "🎙️ Bật mic")
        if before.self_deaf != after.self_deaf:
            events.append("🎧 Tắt loa" if after.self_deaf else "🎧 Bật loa")
        if before.self_stream != after.self_stream:
            events.append("📺 Bắt đầu live/stream" if after.self_stream else "📺 Tắt live/stream")
        if before.self_video != after.self_video:
            events.append("📷 Bật camera" if after.self_video else "📷 Tắt camera")

        if not events:
            return

        ch_name = after.channel.name if after.channel else (before.channel.name if before.channel else "Voice")
        await self._send_log(
            member.guild.id,
            username=f"{member.display_name} (@{member.name})",
            avatar_url=member.display_avatar.url,
            content=f"-# 🎙️ Voice: {ch_name} • 🕒 {_vn_time_str()}\n" + " • ".join(events),
        )

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        if str(member.guild.id) not in self.configs:
            return
        await self._send_log(
            member.guild.id,
            username=f"{member.display_name} (@{member.name})",
            avatar_url=member.display_avatar.url,
            content=f"-# 📥 Thành viên mới vào server • 🕒 {_vn_time_str()}\n✅ **{member.mention}** (`{member.id}`) vừa tham gia **{member.guild.name}**.",
        )

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        if str(member.guild.id) not in self.configs:
            return
        await self._send_log(
            member.guild.id,
            username=f"{member.display_name} (@{member.name})",
            avatar_url=member.display_avatar.url,
            content=f"-# 📤 Thành viên rời server • 🕒 {_vn_time_str()}\n❌ **{member.name}** (`{member.id}`) vừa rời **{member.guild.name}**.",
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(StalkCog(bot))

import datetime
import re
from typing import Optional

import discord
from discord.ext import commands


TRIGGER_LABELS = {
    discord.AutoModRuleTriggerType.keyword: "Từ khóa / Link / Regex",
    discord.AutoModRuleTriggerType.spam: "Chống Spam",
    discord.AutoModRuleTriggerType.keyword_preset: "Bộ lọc Discord",
    discord.AutoModRuleTriggerType.mention_spam: "Chống Mention Spam",
}
if hasattr(discord.AutoModRuleTriggerType, "member_profile"):
    TRIGGER_LABELS[discord.AutoModRuleTriggerType.member_profile] = "Tên / Bio thành viên"

EXEMPT_ROLE_NAME = "AutoMod Exempt"


class AutoModCog(commands.Cog, name="AutoMod"):
    """Quản lý và thiết lập Discord AutoMod chuẩn ProBot để bảo vệ server & mở khóa huy hiệu AutoMod."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    def _can_manage(self, ctx: commands.Context) -> bool:
        if ctx.author.id == self.bot.owner_id:
            return True
        return ctx.author.guild_permissions.manage_guild or ctx.author.guild_permissions.administrator

    async def _check_perms(self, ctx: commands.Context) -> bool:
        if not ctx.guild:
            await ctx.send("❌ Lệnh này chỉ dùng trong server thôi nha.")
            return False
        if not self._can_manage(ctx):
            await ctx.send("❌ Mày cần quyền **Quản lý Server (Manage Server)** mới dùng được lệnh này.")
            return False
        if not ctx.guild.me.guild_permissions.manage_guild:
            await ctx.send("❌ Bot đang thiếu quyền **Quản lý Server (Manage Server)** để tạo/sửa AutoMod.")
            return False
        return True

    def _build_actions(
        self,
        log_channel: Optional[discord.TextChannel] = None,
        custom_msg: Optional[str] = None,
        timeout_minutes: int = 0,
    ) -> list[discord.AutoModRuleAction]:
        actions = [
            discord.AutoModRuleAction(
                type=discord.AutoModRuleActionType.block_message,
                custom_message=custom_msg or "Tin nhắn bị chặn bởi AutoMod của Quán Trà.",
            )
        ]
        if log_channel is not None:
            actions.append(
                discord.AutoModRuleAction(
                    type=discord.AutoModRuleActionType.send_alert_message,
                    channel_id=log_channel.id,
                )
            )
        if timeout_minutes > 0:
            actions.append(
                discord.AutoModRuleAction(
                    type=discord.AutoModRuleActionType.timeout,
                    duration=datetime.timedelta(minutes=timeout_minutes),
                )
            )
        return actions

    async def _resolve_target_rules(self, ctx: commands.Context, target: str) -> list[discord.AutoModRule]:
        if target.lower() in {"all", "tatca", "*"}:
            rules = await ctx.guild.fetch_automod_rules()
            return [r for r in rules if r.creator_id == self.bot.user.id or r.name.startswith("[QT]")]
        rule_id = int(target)
        return [await ctx.guild.fetch_automod_rule(rule_id)]

    async def _resolve_exempt_items(
        self, ctx: commands.Context, tokens: tuple[str, ...]
    ) -> tuple[list[discord.Role], list[discord.abc.GuildChannel], list[discord.Member], list[str]]:
        roles: list[discord.Role] = []
        channels: list[discord.abc.GuildChannel] = []
        members: list[discord.Member] = []
        unresolved: list[str] = []

        for raw in tokens:
            token = raw.strip()
            if not token:
                continue

            m_role = re.fullmatch(r"<@&(\d+)>", token)
            m_chan = re.fullmatch(r"<#(\d+)>", token)
            m_user = re.fullmatch(r"<@!?(\d+)>", token)

            if m_role:
                role = ctx.guild.get_role(int(m_role.group(1)))
                if role:
                    roles.append(role)
                else:
                    unresolved.append(token)
                continue

            if m_chan:
                ch = ctx.guild.get_channel(int(m_chan.group(1)))
                if ch:
                    channels.append(ch)
                else:
                    unresolved.append(token)
                continue

            if m_user:
                uid = int(m_user.group(1))
                mem = ctx.guild.get_member(uid)
                if mem is None:
                    try:
                        mem = await ctx.guild.fetch_member(uid)
                    except discord.HTTPException:
                        mem = None
                if mem:
                    members.append(mem)
                else:
                    unresolved.append(token)
                continue

            if token.isdigit():
                num_id = int(token)
                role = ctx.guild.get_role(num_id)
                if role:
                    roles.append(role)
                    continue
                ch = ctx.guild.get_channel(num_id)
                if ch:
                    channels.append(ch)
                    continue
                mem = ctx.guild.get_member(num_id)
                if mem is None:
                    try:
                        mem = await ctx.guild.fetch_member(num_id)
                    except discord.HTTPException:
                        mem = None
                if mem:
                    members.append(mem)
                    continue

            unresolved.append(token)

        return roles, channels, members, unresolved

    async def _get_or_create_exempt_role(self, guild: discord.Guild) -> Optional[discord.Role]:
        role = discord.utils.get(guild.roles, name=EXEMPT_ROLE_NAME)
        if role is not None:
            return role
        if not guild.me.guild_permissions.manage_roles:
            return None
        try:
            return await guild.create_role(
                name=EXEMPT_ROLE_NAME,
                permissions=discord.Permissions.none(),
                reason="Role trung gian miễn trừ AutoMod theo User ID",
            )
        except discord.HTTPException:
            return None

    @commands.group(name="automod", aliases=["am"], invoke_without_command=True)
    async def automod_group(self, ctx: commands.Context):
        """Xem danh sách rule AutoMod trong server."""
        if not await self._check_perms(ctx):
            return
        await self.automod_list(ctx)

    @automod_group.command(name="list", aliases=["ls"])
    async def automod_list(self, ctx: commands.Context):
        """Liệt kê các rule AutoMod hiện có trong server."""
        if not await self._check_perms(ctx):
            return

        try:
            rules = await ctx.guild.fetch_automod_rules()
        except discord.HTTPException as e:
            return await ctx.send(f"❌ Không lấy được danh sách AutoMod: `{e}`")

        embed = discord.Embed(
            title=f"🛡️ AutoMod của {ctx.guild.name}",
            color=discord.Color.blurple(),
        )
        if not rules:
            embed.description = (
                "Server này chưa có rule AutoMod nào.\n"
                "Dùng `t!automod setup [#kenh-log]` để tạo nhanh full bộ rule chuẩn ProBot nha!"
            )
        else:
            lines = []
            bot_rules = 0
            for r in rules:
                is_bot = r.creator_id == self.bot.user.id
                if is_bot:
                    bot_rules += 1
                status = "🟢" if r.enabled else "🔴"
                ttype = TRIGGER_LABELS.get(r.trigger.type, str(r.trigger.type))
                tag = " 🤖" if is_bot else ""
                extras = []
                if r.exempt_role_ids:
                    extras.append(f"{len(r.exempt_role_ids)} role ngoại lệ")
                if r.exempt_channel_ids:
                    extras.append(f"{len(r.exempt_channel_ids)} kênh ngoại lệ")
                allow_cnt = len(r.trigger.allow_list or [])
                if allow_cnt:
                    extras.append(f"{allow_cnt} miễn trừ")
                extra_txt = f" • {', '.join(extras)}" if extras else ""
                lines.append(f"{status} **{r.name}**{tag}\n└ ID: `{r.id}` • Loại: `{ttype}`{extra_txt}")
            embed.description = "\n".join(lines[:20])
            embed.set_footer(text=f"Tổng: {len(rules)} rule • Do bot tạo: {bot_rules} rule")

        await ctx.send(embed=embed)

    @automod_group.command(name="setup")
    async def automod_setup(
        self,
        ctx: commands.Context,
        log_channel: Optional[discord.TextChannel] = None,
    ):
        """Tạo nhanh full bộ rule AutoMod chuẩn y như ProBot (tối đa 9-10 rule/server)."""
        if not await self._check_perms(ctx):
            return

        msg = await ctx.send("⏳ Đang kiểm tra và thiết lập bộ AutoMod chuẩn ProBot cho server...")
        try:
            existing = await ctx.guild.fetch_automod_rules()
        except discord.HTTPException as e:
            return await msg.edit(content=f"❌ Không đọc được AutoMod hiện có: `{e}`")

        existing_names = {r.name for r in existing}
        existing_types = {r.trigger.type for r in existing}

        presets_to_create = [
            (
                "[QT] Chặn spam đề cập",
                discord.AutoModRuleEventType.message_send,
                discord.AutoModTrigger(
                    type=discord.AutoModRuleTriggerType.mention_spam,
                    mention_limit=5,
                    mention_raid_protection=True,
                ),
                self._build_actions(log_channel, "Tag quá nhiều người/vai trò rồi!", timeout_minutes=10),
                True,
            ),
            (
                "[QT] Chặn nội dung nghi ngờ spam",
                discord.AutoModRuleEventType.message_send,
                discord.AutoModTrigger(type=discord.AutoModRuleTriggerType.spam),
                self._build_actions(log_channel, "Đừng spam tin nhắn nha!", timeout_minutes=0),
                True,
            ),
            (
                "[QT] Chặn các từ thường bị gắn cờ",
                discord.AutoModRuleEventType.message_send,
                discord.AutoModTrigger(
                    type=discord.AutoModRuleTriggerType.keyword_preset,
                    presets=discord.AutoModPresets(profanity=True, sexual_content=True, slurs=True),
                ),
                self._build_actions(log_channel, "Tin nhắn chứa từ ngữ không phù hợp.", timeout_minutes=0),
                True,
            ),
            (
                "[QT] Rule Links Spam",
                discord.AutoModRuleEventType.message_send,
                discord.AutoModTrigger(
                    type=discord.AutoModRuleTriggerType.keyword,
                    regex_patterns=[
                        "https?://",
                        "www.",
                    ],
                    allow_list=[
                        "*.gif",
                        "*.jpeg",
                        "*.jpg",
                        "*.png",
                        "*.webp",
                        "http://tenor.com/*",
                        "https://tenor.com/*",
                    ],
                ),
                self._build_actions(log_channel, "Không được gửi link ở kênh này!", timeout_minutes=1440),
                False,
            ),
            (
                "[QT] Rule Invites Spam",
                discord.AutoModRuleEventType.message_send,
                discord.AutoModTrigger(
                    type=discord.AutoModRuleTriggerType.keyword,
                    regex_patterns=[
                        r"(?:https?://)?(?:www\.)?(?:discord\.(?:gg|io|me|li)|discordapp\.com/invite|discord\.com/invite)/[a-zA-Z0-9-]+",
                    ],
                ),
                self._build_actions(log_channel, "Không gửi link mời server Discord khác ở đây!", timeout_minutes=10),
                False,
            ),
            (
                "[QT] Rule Capital Spam",
                discord.AutoModRuleEventType.message_send,
                discord.AutoModTrigger(
                    type=discord.AutoModRuleTriggerType.keyword,
                    regex_patterns=[
                        r"(?-i)^[A-Z\s]+$",
                    ],
                ),
                self._build_actions(log_channel, "Đừng viết IN HOA toàn bộ tin nhắn nha!", timeout_minutes=5),
                False,
            ),
            (
                "[QT] Chặn Từ thô tục VN",
                discord.AutoModRuleEventType.message_send,
                discord.AutoModTrigger(
                    type=discord.AutoModRuleTriggerType.keyword,
                    keyword_filter=[
                        "*địt*",
                        "*đụ*",
                        "*lồn*",
                        "*cặc*",
                        "*buồi*",
                        "*vcl*",
                        "*vkl*",
                        "*đmm*",
                        "*dm*",
                    ],
                ),
                self._build_actions(log_channel, "Giữ văn minh khi chat nha bạn ơi.", timeout_minutes=0),
                False,
            ),
            (
                "[QT] Chặn Scam & Phishing",
                discord.AutoModRuleEventType.message_send,
                discord.AutoModTrigger(
                    type=discord.AutoModRuleTriggerType.keyword,
                    keyword_filter=[
                        "*free nitro*",
                        "*nitro free*",
                        "*claim nitro*",
                        "*gift nitro*",
                        "*steamcommunily*",
                        "*steancommunity*",
                        "*dlscord*",
                        "*discorcl*",
                        "*crypto airdrop*",
                    ],
                ),
                self._build_actions(log_channel, "Phát hiện link/nội dung nghi ngờ lừa đảo!", timeout_minutes=10),
                False,
            ),
            (
                "[QT] Chặn Link 18+",
                discord.AutoModRuleEventType.message_send,
                discord.AutoModTrigger(
                    type=discord.AutoModRuleTriggerType.keyword,
                    keyword_filter=[
                        "*pornhub*",
                        "*xvideos*",
                        "*xnxx*",
                        "*onlyfans*",
                    ],
                ),
                self._build_actions(log_channel, "Không gửi nội dung 18+ trong server!", timeout_minutes=10),
                False,
            ),
        ]

        if hasattr(discord.AutoModRuleTriggerType, "member_profile") and hasattr(discord.AutoModRuleEventType, "member_update"):
            presets_to_create.append(
                (
                    "[QT] Lọc Tên Profile nhạy cảm",
                    discord.AutoModRuleEventType.member_update,
                    discord.AutoModTrigger(
                        type=discord.AutoModRuleTriggerType.member_profile,
                        keyword_filter=[
                            "*discord.gg/*",
                            "*admin*",
                            "*moderator*",
                            "*scam*",
                        ],
                    ),
                    [
                        discord.AutoModRuleAction(
                            type=discord.AutoModRuleActionType.block_member_interactions
                        )
                    ]
                    + (
                        [
                            discord.AutoModRuleAction(
                                type=discord.AutoModRuleActionType.send_alert_message,
                                channel_id=log_channel.id,
                            )
                        ]
                        if log_channel
                        else []
                    ),
                    True,
                )
            )

        created = []
        skipped = []
        failed = []

        for name, event_type, trigger, actions, unique_type in presets_to_create:
            if name in existing_names or (unique_type and trigger.type in existing_types):
                skipped.append(name)
                continue
            try:
                await ctx.guild.create_automod_rule(
                    name=name,
                    event_type=event_type,
                    trigger=trigger,
                    actions=actions,
                    enabled=True,
                    reason=f"AutoMod setup bởi {ctx.author}",
                )
                created.append(name)
            except discord.HTTPException as e:
                err_txt = e.text if hasattr(e, "text") else str(e)
                if trigger.type == getattr(discord.AutoModRuleTriggerType, "member_profile", None) and e.status in (403, 400):
                    skipped.append(f"{name} (cần bật Community)")
                else:
                    failed.append(f"{name} ({err_txt})")

        embed = discord.Embed(
            title="🛡️ Kết quả thiết lập AutoMod",
            color=discord.Color.green() if created else discord.Color.orange(),
        )
        if created:
            embed.add_field(name=f"✅ Đã tạo ({len(created)})", value="\n".join(f"• {x}" for x in created), inline=False)
        if skipped:
            embed.add_field(name=f"⏭️ Đã có sẵn ({len(skipped)})", value="\n".join(f"• {x}" for x in skipped), inline=False)
        if failed:
            embed.add_field(name=f"⚠️ Không tạo được ({len(failed)})", value="\n".join(f"• {x}" for x in failed[:6]), inline=False)
        if log_channel:
            embed.set_footer(text=f"Kênh log cảnh báo: #{log_channel.name}")
        await msg.edit(content=None, embed=embed)

    @automod_group.command(name="addrule", aliases=["newrule", "create"])
    async def automod_addrule(self, ctx: commands.Context, *, payload: str):
        """Tạo 1 rule từ khóa mới theo cú pháp: t!automod addrule Tên rule | từ1, từ2"""
        if not await self._check_perms(ctx):
            return
        if "|" not in payload:
            return await ctx.send("❌ Dùng đúng cú pháp: `t!automod addrule Tên rule | từ1, từ2`")

        name_part, words_part = payload.split("|", 1)
        rule_name = name_part.strip()[:100]
        keywords = [w.strip() for w in words_part.split(",") if w.strip()]
        if not rule_name or not keywords:
            return await ctx.send("❌ Thiếu tên rule hoặc danh sách từ khóa rồi.")

        try:
            rule = await ctx.guild.create_automod_rule(
                name=rule_name,
                event_type=discord.AutoModRuleEventType.message_send,
                trigger=discord.AutoModTrigger(
                    type=discord.AutoModRuleTriggerType.keyword,
                    keyword_filter=keywords[:1000],
                ),
                actions=self._build_actions(custom_msg="Tin nhắn vi phạm quy tắc AutoMod."),
                enabled=True,
                reason=f"Tạo rule mới bởi {ctx.author}",
            )
            await ctx.send(f"✅ Đã tạo rule **{rule.name}** (`{rule.id}`) với `{len(keywords[:1000])}` từ khóa.")
        except discord.HTTPException as e:
            await ctx.send(f"❌ Không tạo được rule (có thể đã đầy slot 6 rule từ khóa): `{e}`")

    @automod_group.command(name="exempt", aliases=["ignore", "ngoaile"])
    async def automod_exempt(self, ctx: commands.Context, target: str, *items: str):
        """Thêm @role, #kênh hoặc @user/user_id vào ngoại lệ cho 1 rule hoặc 'all'."""
        if not await self._check_perms(ctx):
            return
        if not items:
            return await ctx.send(
                "❌ Tag/nhập ít nhất 1 `@role`, `#kênh`, `@user` hoặc `user_id`, ví dụ:\n"
                "`t!automod exempt all @Mod #bot-chat 1278867909229285448`"
            )

        try:
            rules = await self._resolve_target_rules(ctx, target)
        except ValueError:
            return await ctx.send("❌ `<target>` phải là ID rule hoặc `all`.")
        except discord.NotFound:
            return await ctx.send("❌ Không tìm thấy rule có ID đó.")
        except discord.HTTPException as e:
            return await ctx.send(f"❌ Lỗi đọc rule: `{e}`")

        if not rules:
            return await ctx.send("❌ Không có rule nào của bot Quán Trà trong server để cập nhật.")

        add_roles, add_channels, add_members, unresolved = await self._resolve_exempt_items(ctx, items)

        user_notes = []
        if add_members:
            exempt_role = await self._get_or_create_exempt_role(ctx.guild)
            if exempt_role is None:
                user_notes.append("⚠️ Bot thiếu quyền **Quản lý Vai trò (Manage Roles)** nên chưa gắn được role ngoại lệ cho user.")
            else:
                add_roles.append(exempt_role)
                assigned = []
                for mem in add_members:
                    try:
                        if exempt_role not in mem.roles:
                            await mem.add_roles(exempt_role, reason=f"Ngoại lệ AutoMod bởi {ctx.author}")
                        assigned.append(mem.mention)
                    except discord.HTTPException:
                        user_notes.append(f"⚠️ Không gắn được role `{EXEMPT_ROLE_NAME}` cho {mem.mention}.")
                if assigned:
                    user_notes.append(f"👤 Đã gắn role `{EXEMPT_ROLE_NAME}` cho: {', '.join(assigned)}")

        updated = 0
        errors = []
        if add_roles or add_channels:
            for r in rules:
                roles_map = {role.id: role for role in r.exempt_roles}
                for role in add_roles:
                    roles_map[role.id] = role
                chans_map = {ch.id: ch for ch in r.exempt_channels}
                for ch in add_channels:
                    chans_map[ch.id] = ch

                new_roles = list(roles_map.values())
                new_chans = list(chans_map.values())
                if len(new_roles) > 20:
                    errors.append(f"{r.name}: vượt tối đa 20 role ngoại lệ")
                    continue
                if len(new_chans) > 50:
                    errors.append(f"{r.name}: vượt tối đa 50 kênh ngoại lệ")
                    continue

                try:
                    await r.edit(
                        exempt_roles=new_roles,
                        exempt_channels=new_chans,
                        reason=f"Thêm ngoại lệ bởi {ctx.author}",
                    )
                    updated += 1
                except discord.HTTPException as e:
                    errors.append(f"{r.name}: {e.text if hasattr(e, 'text') else e}")

        parts = [f"✅ Đã cập nhật ngoại lệ cho **{updated}/{len(rules)}** rule."]
        if user_notes:
            parts.extend(user_notes)
        if unresolved:
            parts.append(f"⚠️ Không tìm thấy trong server: `{'`, `'.join(unresolved)}`")
        if errors:
            parts.append("⚠️ Lỗi:\n" + "\n".join(f"• {x}" for x in errors[:5]))
        await ctx.send("\n".join(parts))

    @automod_group.command(name="unexempt", aliases=["unignore"])
    async def automod_unexempt(self, ctx: commands.Context, target: str, *items: str):
        """Gỡ @role, #kênh hoặc @user/user_id khỏi danh sách ngoại lệ."""
        if not await self._check_perms(ctx):
            return
        if not items:
            return await ctx.send("❌ Tag/nhập ít nhất 1 `@role`, `#kênh`, `@user` hoặc `user_id` cần gỡ ngoại lệ.")

        try:
            rules = await self._resolve_target_rules(ctx, target)
        except ValueError:
            return await ctx.send("❌ `<target>` phải là ID rule hoặc `all`.")
        except discord.NotFound:
            return await ctx.send("❌ Không tìm thấy rule có ID đó.")
        except discord.HTTPException as e:
            return await ctx.send(f"❌ Lỗi đọc rule: `{e}`")

        rm_roles, rm_channels, rm_members, unresolved = await self._resolve_exempt_items(ctx, items)

        user_notes = []
        if rm_members:
            exempt_role = discord.utils.get(ctx.guild.roles, name=EXEMPT_ROLE_NAME)
            if exempt_role is not None:
                removed_users = []
                for mem in rm_members:
                    try:
                        if exempt_role in mem.roles:
                            await mem.remove_roles(exempt_role, reason=f"Gỡ ngoại lệ AutoMod bởi {ctx.author}")
                        removed_users.append(mem.mention)
                    except discord.HTTPException:
                        user_notes.append(f"⚠️ Không gỡ được role `{EXEMPT_ROLE_NAME}` khỏi {mem.mention}.")
                if removed_users:
                    user_notes.append(f"👤 Đã gỡ role `{EXEMPT_ROLE_NAME}` khỏi: {', '.join(removed_users)}")

        rm_role_ids = {x.id for x in rm_roles}
        rm_chan_ids = {x.id for x in rm_channels}

        updated = 0
        if rm_role_ids or rm_chan_ids:
            for r in rules:
                new_roles = [role for role in r.exempt_roles if role.id not in rm_role_ids]
                new_chans = [ch for ch in r.exempt_channels if ch.id not in rm_chan_ids]
                try:
                    await r.edit(
                        exempt_roles=new_roles,
                        exempt_channels=new_chans,
                        reason=f"Gỡ ngoại lệ bởi {ctx.author}",
                    )
                    updated += 1
                except discord.HTTPException:
                    pass

        parts = [f"🗑️ Đã gỡ ngoại lệ trên **{updated}/{len(rules)}** rule."]
        if user_notes:
            parts.extend(user_notes)
        if unresolved:
            parts.append(f"⚠️ Không tìm thấy trong server: `{'`, `'.join(unresolved)}`")
        await ctx.send("\n".join(parts))

    @automod_group.command(name="allow", aliases=["whitelist"])
    async def automod_allow(self, ctx: commands.Context, rule_id: int, *, words: str):
        """Thêm từ/link vào danh sách miễn trừ (allow_list) của 1 rule từ khóa hoặc bộ lọc."""
        if not await self._check_perms(ctx):
            return

        new_allow = [w.strip() for w in words.split(",") if w.strip()]
        if not new_allow:
            return await ctx.send("❌ Nhập từ/link cần miễn trừ (cách nhau bằng dấu phẩy), ví dụ: `t!automod allow <id> *discord.gg/quantra*`")

        try:
            rule = await ctx.guild.fetch_automod_rule(rule_id)
        except discord.NotFound:
            return await ctx.send("❌ Không tìm thấy rule có ID đó.")
        except discord.HTTPException as e:
            return await ctx.send(f"❌ Lỗi đọc rule: `{e}`")

        if rule.trigger.type not in (
            discord.AutoModRuleTriggerType.keyword,
            discord.AutoModRuleTriggerType.keyword_preset,
        ):
            return await ctx.send("❌ Chỉ rule loại **Từ khóa / Link** hoặc **Bộ lọc Discord** mới hỗ trợ miễn trừ từ khóa.")

        merged = list(dict.fromkeys(list(rule.trigger.allow_list or []) + new_allow))
        if len(merged) > 100:
            return await ctx.send("❌ Vượt quá giới hạn 100 từ miễn trừ của 1 rule Discord rồi.")

        if rule.trigger.type == discord.AutoModRuleTriggerType.keyword:
            new_trigger = discord.AutoModTrigger(
                type=discord.AutoModRuleTriggerType.keyword,
                keyword_filter=rule.trigger.keyword_filter,
                regex_patterns=rule.trigger.regex_patterns,
                allow_list=merged,
            )
        else:
            new_trigger = discord.AutoModTrigger(
                type=discord.AutoModRuleTriggerType.keyword_preset,
                presets=rule.trigger.presets,
                allow_list=merged,
            )

        try:
            await rule.edit(trigger=new_trigger, reason=f"Thêm allow_list bởi {ctx.author}")
            await ctx.send(f"✅ Đã thêm `{len(new_allow)}` mục vào danh sách miễn trừ của **{rule.name}** (tổng `{len(merged)}`).")
        except discord.HTTPException as e:
            await ctx.send(f"❌ Không cập nhật được rule: `{e}`")

    @automod_group.command(name="unallow", aliases=["unwhitelist"])
    async def automod_unallow(self, ctx: commands.Context, rule_id: int, *, words: str):
        """Gỡ từ/link khỏi danh sách miễn trừ (allow_list) của 1 rule."""
        if not await self._check_perms(ctx):
            return

        rm_words = {w.strip().lower() for w in words.split(",") if w.strip()}
        if not rm_words:
            return await ctx.send("❌ Nhập từ/link cần gỡ khỏi danh sách miễn trừ.")

        try:
            rule = await ctx.guild.fetch_automod_rule(rule_id)
        except discord.NotFound:
            return await ctx.send("❌ Không tìm thấy rule có ID đó.")
        except discord.HTTPException as e:
            return await ctx.send(f"❌ Lỗi đọc rule: `{e}`")

        if rule.trigger.type not in (
            discord.AutoModRuleTriggerType.keyword,
            discord.AutoModRuleTriggerType.keyword_preset,
        ):
            return await ctx.send("❌ Rule này không có danh sách miễn trừ từ khóa.")

        remain = [w for w in (rule.trigger.allow_list or []) if w.lower() not in rm_words]
        if rule.trigger.type == discord.AutoModRuleTriggerType.keyword:
            new_trigger = discord.AutoModTrigger(
                type=discord.AutoModRuleTriggerType.keyword,
                keyword_filter=rule.trigger.keyword_filter,
                regex_patterns=rule.trigger.regex_patterns,
                allow_list=remain,
            )
        else:
            new_trigger = discord.AutoModTrigger(
                type=discord.AutoModRuleTriggerType.keyword_preset,
                presets=rule.trigger.presets,
                allow_list=remain,
            )

        try:
            await rule.edit(trigger=new_trigger, reason=f"Gỡ allow_list bởi {ctx.author}")
            await ctx.send(f"🗑️ Đã cập nhật danh sách miễn trừ của **{rule.name}** (còn `{len(remain)}` mục).")
        except discord.HTTPException as e:
            await ctx.send(f"❌ Không cập nhật được rule: `{e}`")

    @automod_group.command(name="addword", aliases=["blockword", "add"])
    async def automod_addword(self, ctx: commands.Context, *, words: str):
        """Thêm từ khóa cần chặn (cách nhau bằng dấu phẩy)."""
        if not await self._check_perms(ctx):
            return

        new_words = [w.strip() for w in words.split(",") if w.strip()]
        if not new_words:
            return await ctx.send("❌ Nhập ít nhất 1 từ khóa đi, ví dụ: `t!automod addword scam, lừa đảo`")

        try:
            rules = await ctx.guild.fetch_automod_rules()
        except discord.HTTPException as e:
            return await ctx.send(f"❌ Lỗi đọc AutoMod: `{e}`")

        target = discord.utils.get(rules, name="[QT] Từ khóa tùy chỉnh")
        if target is not None:
            merged = list(dict.fromkeys(list(target.trigger.keyword_filter or []) + new_words))
            if len(merged) > 1000:
                return await ctx.send("❌ Vượt quá giới hạn 1.000 từ khóa của 1 rule Discord rồi.")
            try:
                await target.edit(
                    trigger=discord.AutoModTrigger(
                        type=discord.AutoModRuleTriggerType.keyword,
                        keyword_filter=merged,
                        allow_list=target.trigger.allow_list,
                        regex_patterns=target.trigger.regex_patterns,
                    ),
                    reason=f"Cập nhật từ khóa bởi {ctx.author}",
                )
                return await ctx.send(f"✅ Đã thêm `{len(new_words)}` từ vào rule **{target.name}** (tổng `{len(merged)}` từ).")
            except discord.HTTPException as e:
                return await ctx.send(f"❌ Không cập nhật được rule: `{e}`")

        try:
            rule = await ctx.guild.create_automod_rule(
                name="[QT] Từ khóa tùy chỉnh",
                event_type=discord.AutoModRuleEventType.message_send,
                trigger=discord.AutoModTrigger(
                    type=discord.AutoModRuleTriggerType.keyword,
                    keyword_filter=new_words,
                ),
                actions=self._build_actions(custom_msg="Tin nhắn chứa từ khóa bị cấm."),
                enabled=True,
                reason=f"Tạo rule từ khóa bởi {ctx.author}",
            )
            await ctx.send(f"✅ Đã tạo rule **{rule.name}** (`{rule.id}`) với `{len(new_words)}` từ khóa.")
        except discord.HTTPException as e:
            await ctx.send(f"❌ Không tạo được rule (có thể server đã đủ slot AutoMod): `{e}`")

    @automod_group.command(name="toggle")
    async def automod_toggle(self, ctx: commands.Context, rule_id: int):
        """Bật hoặc tắt 1 rule AutoMod theo ID."""
        if not await self._check_perms(ctx):
            return
        try:
            rule = await ctx.guild.fetch_automod_rule(rule_id)
            new_state = not rule.enabled
            await rule.edit(enabled=new_state, reason=f"Toggle bởi {ctx.author}")
            await ctx.send(f"{'🟢 Đã bật' if new_state else '🔴 Đã tắt'} rule **{rule.name}** (`{rule.id}`).")
        except discord.NotFound:
            await ctx.send("❌ Không tìm thấy rule có ID đó trong server này.")
        except discord.HTTPException as e:
            await ctx.send(f"❌ Lỗi cập nhật rule: `{e}`")

    @automod_group.command(name="delete", aliases=["del", "rm"])
    async def automod_delete(self, ctx: commands.Context, rule_id: int):
        """Xóa 1 rule AutoMod theo ID."""
        if not await self._check_perms(ctx):
            return
        try:
            rule = await ctx.guild.fetch_automod_rule(rule_id)
            name = rule.name
            await rule.delete(reason=f"Xóa bởi {ctx.author}")
            await ctx.send(f"🗑️ Đã xóa rule **{name}** (`{rule_id}`).")
        except discord.NotFound:
            await ctx.send("❌ Không tìm thấy rule có ID đó trong server này.")
        except discord.HTTPException as e:
            await ctx.send(f"❌ Lỗi xóa rule: `{e}`")

    @automod_group.command(name="clear")
    async def automod_clear(self, ctx: commands.Context, scope: str = "bot"):
        """Xóa rule AutoMod của bot (hoặc gõ 't!automod clear all' để xóa hết kể cả ProBot)."""
        if not await self._check_perms(ctx):
            return
        try:
            rules = await ctx.guild.fetch_automod_rules()
        except discord.HTTPException as e:
            return await ctx.send(f"❌ Lỗi đọc AutoMod: `{e}`")

        wipe_all = scope.lower() in {"all", "tatca", "*"}
        deleted = 0
        for r in rules:
            if wipe_all or r.creator_id == self.bot.user.id or r.name.startswith("[QT]"):
                try:
                    await r.delete(reason=f"Clear AutoMod bởi {ctx.author}")
                    deleted += 1
                except discord.HTTPException:
                    pass
        target_label = "toàn bộ" if wipe_all else "của Quán Trà"
        await ctx.send(f"🗑️ Đã xóa **{deleted}** rule AutoMod ({target_label}) khỏi server này.")

    @automod_group.command(name="count", aliases=["badge", "status"])
    async def automod_count(self, ctx: commands.Context):
        """Đếm tổng số rule AutoMod bot đã tạo trên tất cả server (theo dõi huy hiệu 100 rule)."""
        if ctx.author.id != self.bot.owner_id and not self._can_manage(ctx):
            return await ctx.send("❌ Mày không có quyền xem thống kê này.")

        msg = await ctx.send("⏳ Đang đếm số rule AutoMod trên toàn bộ server của bot...")
        total_bot_rules = 0
        total_all_rules = 0
        guild_ok = 0

        for g in self.bot.guilds:
            if not g.me.guild_permissions.manage_guild:
                continue
            try:
                rules = await g.fetch_automod_rules()
                guild_ok += 1
                total_all_rules += len(rules)
                total_bot_rules += sum(1 for r in rules if r.creator_id == self.bot.user.id)
            except discord.HTTPException:
                continue

        remain = max(0, 100 - total_bot_rules)
        embed = discord.Embed(
            title="🏅 Tiến độ huy hiệu Sử dụng AutoMod",
            color=discord.Color.gold() if total_bot_rules >= 100 else discord.Color.blurple(),
        )
        embed.add_field(name="Rule do bot tạo", value=f"**{total_bot_rules} / 100**", inline=True)
        embed.add_field(name="Server có quyền đọc", value=f"**{guild_ok} / {len(self.bot.guilds)}**", inline=True)
        embed.add_field(name="Tổng rule các server", value=f"**{total_all_rules}**", inline=True)
        embed.description = (
            "🎉 Đủ 100 rule rồi! Discord sẽ tự cấp huy hiệu **Sử dụng AutoMod** (có thể mất vài tiếng đồng bộ)."
            if remain == 0
            else f"Còn thiếu **{remain}** rule nữa do bot tạo trên các server để đủ điều kiện nhận huy hiệu."
        )
        await msg.edit(content=None, embed=embed)


async def setup(bot: commands.Bot):
    await bot.add_cog(AutoModCog(bot))

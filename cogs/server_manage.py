import asyncio
import io
from typing import Literal, Optional

import discord
from discord import app_commands
from discord.ext import commands


class ConfirmSetupView(discord.ui.View):
    def __init__(self, cog: "ServerManageCog", author_id: int):
        super().__init__(timeout=45)
        self.cog = cog
        self.author_id = author_id

    @discord.ui.button(label="✅ Xác nhận Setup Server", style=discord.ButtonStyle.success)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.author_id:
            return await interaction.response.send_message("❌ Chỉ người gọi lệnh mới bấm được.", ephemeral=True)
        await interaction.response.edit_message(content="⏳ Đang setup server (tạo role, danh mục, kênh)...", view=None)
        summary = await self.cog._run_setup(interaction.guild)
        await interaction.followup.send(summary)

    @discord.ui.button(label="❌ Hủy", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.author_id:
            return await interaction.response.send_message("❌ Chỉ người gọi lệnh mới bấm được.", ephemeral=True)
        await interaction.response.edit_message(content="Đã hủy setup server.", view=None)


class ConfirmCloneView(discord.ui.View):
    def __init__(
        self,
        cog: "ServerManageCog",
        author_id: int,
        src: discord.Guild,
        dst: discord.Guild,
        msg_limit: int,
    ):
        super().__init__(timeout=60)
        self.cog = cog
        self.author_id = author_id
        self.src = src
        self.dst = dst
        self.msg_limit = msg_limit

    async def _start(self, interaction: discord.Interaction, wipe: bool, clone_msgs: bool):
        if interaction.user.id != self.author_id:
            return await interaction.response.send_message("❌ Chỉ người gọi lệnh mới bấm được.", ephemeral=True)

        limit = self.msg_limit if (clone_msgs and self.msg_limit > 0) else (50 if clone_msgs else 0)
        mode_txt = "xóa hết rồi clone mới" if wipe else "giữ kênh cũ & clone đè"
        msg_txt = f"kèm tối đa {limit} tin/kênh" if limit > 0 else "không clone tin nhắn"
        await interaction.response.edit_message(
            content=f"⏳ Đang {mode_txt} ({msg_txt}) từ **{self.src.name}** sang **{self.dst.name}**...",
            view=None,
        )
        msg = await interaction.original_response()
        res = await self.cog._execute_and_report(
            self.src,
            self.dst,
            author=interaction.user,
            msg=msg,
            msg_limit=limit,
            wipe=wipe,
        )
        try:
            await msg.edit(content=res)
        except Exception:
            pass

    @discord.ui.button(label="📥 Đè (Không clone tin)", style=discord.ButtonStyle.secondary, row=0)
    async def overwrite_nomsg_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._start(interaction, wipe=False, clone_msgs=False)

    @discord.ui.button(label="🗑️ Xóa hết (Không clone tin)", style=discord.ButtonStyle.danger, row=0)
    async def wipe_nomsg_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._start(interaction, wipe=True, clone_msgs=False)

    @discord.ui.button(label="💬 Đè + Clone tin nhắn", style=discord.ButtonStyle.primary, row=1)
    async def overwrite_msg_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._start(interaction, wipe=False, clone_msgs=True)

    @discord.ui.button(label="🔥 Xóa hết + Clone tin nhắn", style=discord.ButtonStyle.danger, row=1)
    async def wipe_msg_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._start(interaction, wipe=True, clone_msgs=True)

    @discord.ui.button(label="❌ Hủy", style=discord.ButtonStyle.secondary, row=2)
    async def cancel_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.author_id:
            return await interaction.response.send_message("❌ Chỉ người gọi lệnh mới bấm được.", ephemeral=True)
        await interaction.response.edit_message(content="Đã hủy clone server.", view=None)


class ServerManageCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    def _is_bot_owner(self, user_id: int) -> bool:
        if self.bot.owner_id is not None and user_id == self.bot.owner_id:
            return True
        if self.bot.owner_ids is not None and user_id in self.bot.owner_ids:
            return True
        return False

    def _can_setup_server(self, member: discord.Member, guild: discord.Guild) -> bool:
        return (
            self._is_bot_owner(member.id)
            or member.id == guild.owner_id
            or member.guild_permissions.administrator
        )

    async def _run_setup(self, guild: discord.Guild) -> str:
        if not guild.me.guild_permissions.administrator:
            return (
                "❌ Bot cần quyền cao nhất (**Administrator / Quản trị viên**) "
                "để tạo Role, Danh mục và Kênh tự động!"
            )

        roles_spec = [
            ("👑 Admin", discord.Color.red(), discord.Permissions(administrator=True), True),
            ("🛡️ Moderator", discord.Color.blue(), discord.Permissions(manage_messages=True, kick_members=True, moderate_members=True), True),
            ("🎵 DJ", discord.Color.purple(), discord.Permissions(connect=True, speak=True), False),
            ("👤 Member", discord.Color.light_grey(), discord.Permissions(send_messages=True, read_messages=True, connect=True, speak=True), False),
        ]
        created_roles = 0
        existing_role_names = {r.name for r in guild.roles}
        for rname, rcol, rperm, rhoist in roles_spec:
            if rname not in existing_role_names:
                try:
                    await guild.create_role(name=rname, color=rcol, permissions=rperm, hoist=rhoist)
                    created_roles += 1
                    await asyncio.sleep(0.3)
                except Exception:
                    pass

        layout = [
            ("📢 THÔNG TIN", [("text", "luật-lệ"), ("text", "thông-báo"), ("text", "chào-mừng")]),
            ("💬 CỘNG ĐỒNG", [("text", "chat-chung"), ("text", "lệnh-bot"), ("text", "đếm-số")]),
            ("🔊 KÊNH THOẠI", [("voice", "🔊 Phòng Chung"), ("voice", "🎵 Nghe Nhạc"), ("voice", "➕ Tạo Phòng")]),
        ]
        created_cats = 0
        created_chs = 0
        existing_cats = {c.name: c for c in guild.categories}
        for cat_name, channels in layout:
            cat = existing_cats.get(cat_name)
            if cat is None:
                cat = await guild.create_category(cat_name)
                created_cats += 1
                await asyncio.sleep(0.3)
            existing_names = {c.name for c in cat.channels}
            for kind, cname in channels:
                if cname in existing_names:
                    continue
                if kind == "text":
                    await guild.create_text_channel(cname, category=cat)
                else:
                    await guild.create_voice_channel(cname, category=cat)
                created_chs += 1
                await asyncio.sleep(0.3)

        return f"✅ Đã setup xong server **{guild.name}**: tạo mới **{created_roles}** role, **{created_cats}** danh mục, **{created_chs}** kênh."

    @commands.command(name="setupserver", aliases=["setup_server"])
    @commands.guild_only()
    async def setupserver(self, ctx):
        """(Owner / Admin server) Tự động setup role, danh mục và kênh cho server"""
        if not self._can_setup_server(ctx.author, ctx.guild):
            return await ctx.send("❌ Chỉ Chủ server, Admin hoặc Owner bot mới dùng được lệnh này.")
        if not ctx.guild.me.guild_permissions.administrator:
            return await ctx.send(
                "❌ Bot chưa có quyền **Administrator (Quản trị viên)**! "
                "Vui lòng cấp quyền cao nhất cho bot rồi chạy lại `t!setupserver`."
            )
        await ctx.send(
            "⚠️ Lệnh này sẽ tạo các Role và Kênh mẫu vào server hiện tại. Bấm nút để xác nhận:",
            view=ConfirmSetupView(self, ctx.author.id),
        )

    @app_commands.command(name="setupserver", description="Auto-setup roles, categories, and channels (requires Administrator)")
    async def slash_setupserver(self, interaction: discord.Interaction):
        if not isinstance(interaction.user, discord.Member) or not self._can_setup_server(interaction.user, interaction.guild):
            return await interaction.response.send_message("❌ Only Server Owner, Admin, or Bot Owner can use this.", ephemeral=True)
        if not interaction.guild.me.guild_permissions.administrator:
            return await interaction.response.send_message(
                "❌ Bot needs **Administrator** permission first!", ephemeral=True
            )
        await interaction.response.send_message(
            "⚠️ Confirm auto-setup for this server:",
            view=ConfirmSetupView(self, interaction.user.id),
        )

    async def _is_channel_empty(self, ch: discord.TextChannel) -> bool:
        try:
            async for _ in ch.history(limit=1):
                return False
            return True
        except Exception:
            return False

    async def _clone_channel_messages(
        self,
        src_ch: discord.TextChannel,
        dst_ch: discord.TextChannel,
        src_name: str,
        msg_limit: int,
    ) -> int:
        if msg_limit <= 0:
            return 0
        src_perms = src_ch.permissions_for(src_ch.guild.me)
        if not (src_perms.view_channel and src_perms.read_message_history):
            return 0

        try:
            msgs = [m async for m in src_ch.history(limit=msg_limit, oldest_first=False)]
        except Exception:
            return 0
        if not msgs:
            return 0
        msgs.reverse()

        try:
            wh = await dst_ch.create_webhook(name="Quán Trà Clone", reason=f"Clone tin nhắn từ {src_name}")
        except Exception:
            return 0

        max_file_bytes = min(getattr(dst_ch.guild, "filesize_limit", 10 * 1024 * 1024), 10 * 1024 * 1024)
        sent = 0
        try:
            for m in msgs:
                content = m.content or ""
                if m.reference and isinstance(m.reference.resolved, discord.Message):
                    ref = m.reference.resolved
                    ref_preview = (ref.content or "[Embed/File]").replace("\n", " ").strip()[:80]
                    quote = f"> **{ref.author.display_name}**: {ref_preview}\n"
                    content = quote + content

                if len(content) > 2000:
                    content = content[:1997] + "..."

                embeds = list(m.embeds[:10])
                files: list[discord.File] = []
                for att in m.attachments:
                    if att.size <= max_file_bytes:
                        try:
                            data = await att.read()
                            files.append(
                                discord.File(
                                    io.BytesIO(data),
                                    filename=att.filename,
                                    spoiler=att.is_spoiler(),
                                )
                            )
                        except Exception:
                            pass

                if not content and not embeds and not files:
                    continue

                username = (m.author.display_name or m.author.name or "Member").strip()[:80] or "Member"
                lower_name = username.lower()
                if "discord" in lower_name or "clyde" in lower_name:
                    username = "Member"
                avatar_url = m.author.display_avatar.url if m.author.display_avatar else None

                try:
                    await wh.send(
                        content=content or None,
                        username=username,
                        avatar_url=avatar_url,
                        embeds=embeds,
                        files=files,
                        allowed_mentions=discord.AllowedMentions.none(),
                        wait=True,
                    )
                    sent += 1
                except Exception:
                    pass
                await asyncio.sleep(0.55)
        finally:
            try:
                await wh.delete(reason="Clone xong tin nhắn")
            except Exception:
                pass
        return sent

    async def _fast_delete_items(self, items: list, reason: str, concurrency: int = 8) -> int:
        if not items:
            return 0
        sem = asyncio.Semaphore(concurrency)

        async def _del(obj):
            async with sem:
                try:
                    await obj.delete(reason=reason)
                    return 1
                except Exception:
                    return 0

        results = await asyncio.gather(*(_del(item) for item in items))
        return sum(results)

    async def _run_clone(
        self,
        src: discord.Guild,
        dst: discord.Guild,
        msg_limit: int = 50,
        wipe: bool = False,
        progress_cb=None,
    ) -> str:
        if not dst.me.guild_permissions.administrator:
            return "❌ Bot cần quyền **Administrator** ở server đích để clone!"

        msg_limit = max(0, min(int(msg_limit), 500))

        # 0) Nếu chọn chế độ wipe: xóa song song siêu nhanh toàn bộ kênh, danh mục và role xóa được
        deleted_chs = 0
        deleted_roles = 0
        if wipe:
            reason = f"Xóa trước khi clone từ {src.name}"
            non_cats = [c for c in dst.channels if not isinstance(c, discord.CategoryChannel)]
            cats = list(dst.categories)
            top_pos = dst.me.top_role.position
            deletable_roles = [
                r for r in dst.roles
                if not r.is_default() and not r.managed and r.position < top_pos
            ]
            deleted_chs += await self._fast_delete_items(non_cats, reason)
            deleted_chs += await self._fast_delete_items(cats, reason)
            deleted_roles += await self._fast_delete_items(deletable_roles, reason)

        # 1) Clone roles song song siêu nhanh (tái sử dụng role trùng tên nếu đã có)
        role_map: dict[int, discord.Role] = {src.default_role.id: dst.default_role}
        existing_roles = {r.name.strip().casefold(): r for r in dst.roles if not r.is_default() and not r.managed}
        roles_to_clone = [r for r in src.roles if not r.is_default() and not r.managed]
        role_sem = asyncio.Semaphore(6)
        pending_roles = []
        for r in roles_to_clone:
            key = r.name.strip().casefold()
            if key in existing_roles:
                role_map[r.id] = existing_roles[key]
            else:
                pending_roles.append((key, r))

        async def _create_role_task(key: str, r: discord.Role):
            async with role_sem:
                try:
                    nr = await dst.create_role(
                        name=r.name,
                        permissions=r.permissions,
                        color=r.color,
                        hoist=r.hoist,
                        mentionable=r.mentionable,
                        reason=f"Clone từ {src.name}",
                    )
                    return key, r, nr
                except Exception:
                    return key, r, None

        role_results = await asyncio.gather(*(_create_role_task(k, r) for k, r in pending_roles))
        created_roles = 0
        for key, src_r, nr in role_results:
            if nr is not None:
                role_map[src_r.id] = nr
                existing_roles[key] = nr
                created_roles += 1

        # Khôi phục thứ tự role trong 1 request duy nhất
        if created_roles > 1:
            try:
                max_pos = max(1, dst.me.top_role.position - 1)
                pos_map = {}
                for idx, src_r in enumerate(roles_to_clone, start=1):
                    dst_r = role_map.get(src_r.id)
                    if dst_r is not None and not dst_r.is_default() and dst_r.position < dst.me.top_role.position:
                        pos_map[dst_r] = min(idx, max_pos)
                if pos_map:
                    await dst.edit_role_positions(positions=pos_map)
            except Exception:
                pass

        def _map_overwrites(overwrites: dict) -> dict:
            mapped = {}
            for target, ow in overwrites.items():
                if isinstance(target, discord.Role) and target.id in role_map:
                    mapped[role_map[target.id]] = ow
                elif isinstance(target, discord.Member):
                    m = dst.get_member(target.id)
                    if m:
                        mapped[m] = ow
            return mapped

        # 2) Clone categories song song siêu nhanh
        cat_map: dict[int, discord.CategoryChannel] = {}
        existing_cats = {c.name.strip().casefold(): c for c in dst.categories}
        cat_sem = asyncio.Semaphore(8)
        pending_cats = []
        for cat in sorted(src.categories, key=lambda c: c.position):
            key = cat.name.strip().casefold()
            if key in existing_cats:
                cat_map[cat.id] = existing_cats[key]
            else:
                pending_cats.append((key, cat))

        async def _create_cat_task(key: str, cat: discord.CategoryChannel):
            async with cat_sem:
                try:
                    nc = await dst.create_category(
                        name=cat.name,
                        overwrites=_map_overwrites(cat.overwrites),
                        position=cat.position,
                        reason=f"Clone từ {src.name}",
                    )
                    return key, cat, nc
                except Exception:
                    return key, cat, None

        cat_results = await asyncio.gather(*(_create_cat_task(k, c) for k, c in pending_cats))
        created_cats = 0
        for key, src_cat, nc in cat_results:
            if nc is not None:
                cat_map[src_cat.id] = nc
                existing_cats[key] = nc
                created_cats += 1

        # 3) Clone & đè text/voice channels song song siêu nhanh
        existing_scoped_chs: dict[tuple, discord.abc.GuildChannel] = {}
        existing_global_chs: dict[tuple, discord.abc.GuildChannel] = {}
        for dc in dst.channels:
            if isinstance(dc, discord.CategoryChannel):
                continue
            kind = "text" if isinstance(dc, discord.TextChannel) else ("voice" if isinstance(dc, discord.VoiceChannel) else "other")
            cname = dc.name.strip().casefold()
            existing_scoped_chs[(dc.category_id, kind, cname)] = dc
            existing_global_chs[(kind, cname)] = dc

        ch_sem = asyncio.Semaphore(8)
        skipped_chs = 0
        overwrite_tasks = []
        create_tasks = []
        empty_check_candidates: list[tuple[discord.TextChannel, discord.TextChannel]] = []

        for ch in sorted(src.channels, key=lambda c: c.position):
            if isinstance(ch, discord.CategoryChannel):
                continue
            parent = cat_map.get(ch.category_id) if ch.category_id else None
            parent_id = parent.id if parent else None
            cname = ch.name.strip().casefold()

            if isinstance(ch, discord.TextChannel):
                kind = "text"
            elif isinstance(ch, discord.VoiceChannel):
                kind = "voice"
            else:
                continue

            ow = _map_overwrites(ch.overwrites)
            existing_ch = existing_scoped_chs.get((parent_id, kind, cname)) or existing_global_chs.get((kind, cname))
            if existing_ch is not None:
                skipped_chs += 1
                if kind == "text" and msg_limit > 0 and isinstance(existing_ch, discord.TextChannel):
                    empty_check_candidates.append((ch, existing_ch))

                async def _edit_ch(src_c=ch, dst_c=existing_ch, overw=ow):
                    async with ch_sem:
                        try:
                            if isinstance(dst_c, discord.TextChannel):
                                await dst_c.edit(
                                    topic=src_c.topic,
                                    slowmode_delay=src_c.slowmode_delay,
                                    nsfw=src_c.nsfw,
                                    overwrites=overw,
                                    reason=f"Clone đè từ {src.name}",
                                )
                            elif isinstance(dst_c, discord.VoiceChannel):
                                await dst_c.edit(
                                    bitrate=min(src_c.bitrate, dst.bitrate_limit),
                                    user_limit=src_c.user_limit,
                                    overwrites=overw,
                                    reason=f"Clone đè từ {src.name}",
                                )
                        except Exception:
                            pass

                overwrite_tasks.append(_edit_ch())
                continue

            async def _create_ch(src_c=ch, ch_kind=kind, par=parent, overw=ow):
                async with ch_sem:
                    try:
                        if ch_kind == "text":
                            new_ch = await dst.create_text_channel(
                                name=src_c.name,
                                category=par,
                                topic=src_c.topic,
                                slowmode_delay=src_c.slowmode_delay,
                                nsfw=src_c.nsfw,
                                position=src_c.position,
                                overwrites=overw,
                                reason=f"Clone từ {src.name}",
                            )
                            return src_c, new_ch, True
                        elif ch_kind == "voice":
                            new_vc = await dst.create_voice_channel(
                                name=src_c.name,
                                category=par,
                                bitrate=min(src_c.bitrate, dst.bitrate_limit),
                                user_limit=src_c.user_limit,
                                position=src_c.position,
                                overwrites=overw,
                                reason=f"Clone từ {src.name}",
                            )
                            return src_c, new_vc, False
                    except Exception:
                        return src_c, None, False

            create_tasks.append(_create_ch())

        if overwrite_tasks:
            await asyncio.gather(*overwrite_tasks)

        created_chs = 0
        text_pairs: list[tuple[discord.TextChannel, discord.TextChannel]] = []
        if create_tasks:
            ch_results = await asyncio.gather(*create_tasks)
            for src_c, new_c, is_text in ch_results:
                if new_c is not None:
                    created_chs += 1
                    if is_text:
                        text_pairs.append((src_c, new_c))

        if empty_check_candidates:
            async def _check_empty(src_c, dst_c):
                async with ch_sem:
                    return (src_c, dst_c) if await self._is_channel_empty(dst_c) else None

            empty_res = await asyncio.gather(*(_check_empty(s, d) for s, d in empty_check_candidates))
            for pair in empty_res:
                if pair is not None:
                    text_pairs.append(pair)

        # 4) Clone tin nhắn qua webhook cho các kênh text mới tạo hoặc kênh đang trống
        cloned_msgs = 0
        if msg_limit > 0 and text_pairs:
            total_chs = len(text_pairs)
            if progress_cb:
                try:
                    await progress_cb(
                        f"⏳ Đã xong cấu trúc (**{created_roles}** roles, **{created_cats}** danh mục, **{created_chs}** kênh mới, đè/bỏ qua **{skipped_chs}** kênh).\n"
                        f"Đang clone tối đa **{msg_limit}** tin/kênh qua webhook cho **{total_chs}** kênh..."
                    )
                except Exception:
                    pass
            for idx, (src_ch, dst_ch) in enumerate(text_pairs, start=1):
                cloned_msgs += await self._clone_channel_messages(src_ch, dst_ch, src.name, msg_limit)
                if progress_cb and (idx % 5 == 0 or idx == total_chs):
                    try:
                        await progress_cb(
                            f"⏳ Đang clone tin nhắn qua webhook: **{idx}/{total_chs}** kênh (đã gửi **{cloned_msgs}** tin)..."
                        )
                    except Exception:
                        pass

        wipe_note = f"đã xóa **{deleted_chs}** kênh/danh mục & **{deleted_roles}** roles cũ, " if wipe else ""
        return (
            f"✅ Đã clone từ **{src.name}** → **{dst.name}** ({wipe_note}"
            f"**{created_roles}** roles, **{created_cats}** danh mục, **{created_chs}** kênh mới, "
            f"đè/bỏ qua **{skipped_chs}** kênh đã có, **{cloned_msgs}** tin nhắn)."
        )

    async def _execute_and_report(
        self,
        src: discord.Guild,
        dst: discord.Guild,
        author: discord.abc.User,
        msg: Optional[discord.Message],
        msg_limit: int,
        wipe: bool,
    ) -> str:
        async def _progress(text: str):
            if msg is not None:
                await msg.edit(content=text)

        res = await self._run_clone(
            src,
            dst,
            msg_limit=msg_limit,
            wipe=wipe,
            progress_cb=_progress if not wipe else None,
        )

        # Nếu wipe đã xóa mất kênh gốc chứa msg, gửi báo cáo sang kênh text đầu tiên mới tạo + DM
        if wipe:
            sent_in_guild = False
            for ch in dst.text_channels:
                if ch.permissions_for(dst.me).send_messages:
                    try:
                        await ch.send(f"{author.mention} {res}")
                        sent_in_guild = True
                        break
                    except Exception:
                        pass
            if not sent_in_guild:
                try:
                    await author.send(res)
                except Exception:
                    pass
        return res

    @commands.command(name="cloneserver", aliases=["clone_server"])
    @commands.guild_only()
    async def cloneserver(self, ctx, source_guild_id: int, msg_limit: int = 50, mode: Optional[str] = None):
        """(Owner bot) Clone server: chọn đè/xóa hết & có/không clone tin nhắn"""
        if not self._is_bot_owner(ctx.author.id):
            return
        src = self.bot.get_guild(source_guild_id)
        if not src:
            return await ctx.send(f"❌ Bot không ở trong server có ID `{source_guild_id}`.")
        if src.id == ctx.guild.id:
            return await ctx.send("❌ Server nguồn và server đích không được trùng nhau.")
        if not ctx.guild.me.guild_permissions.administrator:
            return await ctx.send("❌ Bot cần quyền **Administrator** ở server đích để clone!")

        if mode is None:
            limit = max(0, min(msg_limit, 500))
            return await ctx.send(
                f"Chọn kiểu clone từ **{src.name}** → **{ctx.guild.name}** (nếu chọn clone tin sẽ lấy tối đa **{limit or 50}** tin/kênh):",
                view=ConfirmCloneView(self, ctx.author.id, src, ctx.guild, limit),
            )

        m = mode.strip().lower()
        if m in ("wipe", "xoa", "delete", "reset", "clean"):
            wipe = True
        elif m in ("overwrite", "de", "merge", "keep"):
            wipe = False
        else:
            return await ctx.send("❌ `mode` không hợp lệ. Dùng `overwrite` (đè) hoặc `wipe` (xóa hết), hoặc bỏ trống để chọn nút.")

        msg = await ctx.send(
            f"⏳ {'Đang xóa nhanh hết kênh, danh mục, role cũ và clone mới' if wipe else 'Đang giữ kênh cũ và clone đè'} từ **{src.name}**..."
        )
        res = await self._execute_and_report(src, ctx.guild, ctx.author, msg, msg_limit, wipe)
        try:
            await msg.edit(content=res)
        except Exception:
            pass

    @app_commands.command(name="cloneserver", description="(Bot Owner) Clone server (choose keep/wipe and with/without messages)")
    @app_commands.choices(
        mode=[
            app_commands.Choice(name="Giữ kênh cũ & Đè (overwrite)", value="overwrite"),
            app_commands.Choice(name="Xóa hết & Clone mới (wipe)", value="wipe"),
        ]
    )
    async def slash_cloneserver(
        self,
        interaction: discord.Interaction,
        source_guild_id: str,
        msg_limit: Optional[app_commands.Range[int, 0, 500]] = 50,
        mode: Optional[Literal["overwrite", "wipe"]] = None,
    ):
        if not self._is_bot_owner(interaction.user.id):
            return await interaction.response.send_message("❌ Bot Owner only.", ephemeral=True)
        try:
            sid = int(source_guild_id.strip())
        except ValueError:
            return await interaction.response.send_message("❌ Invalid `source_guild_id`.", ephemeral=True)
        src = self.bot.get_guild(sid)
        if not src:
            return await interaction.response.send_message(f"❌ Bot is not in server `{sid}`.", ephemeral=True)
        if src.id == interaction.guild.id:
            return await interaction.response.send_message("❌ Source and target servers must differ.", ephemeral=True)
        if not interaction.guild.me.guild_permissions.administrator:
            return await interaction.response.send_message("❌ Bot needs **Administrator** permission on target server!", ephemeral=True)

        limit = 50 if msg_limit is None else msg_limit
        if mode is None:
            return await interaction.response.send_message(
                f"Chọn kiểu clone từ **{src.name}** → **{interaction.guild.name}** (nếu chọn clone tin sẽ lấy tối đa **{limit or 50}** tin/kênh):",
                view=ConfirmCloneView(self, interaction.user.id, src, interaction.guild, limit),
            )

        wipe = mode == "wipe"
        await interaction.response.defer()
        res = await self._execute_and_report(src, interaction.guild, interaction.user, None, limit, wipe)
        try:
            await interaction.followup.send(res)
        except Exception:
            pass

    @commands.command(name="sync")
    async def sync_tree(self, ctx):
        """(Owner bot) Đồng bộ toàn bộ Slash Commands lên Discord"""
        if not self._is_bot_owner(ctx.author.id):
            return
        try:
            synced = await self.bot.tree.sync()
        except discord.HTTPException as e:
            if e.code == 50240:
                remote = await self.bot.tree.fetch_commands()
                for cmd in remote:
                    if getattr(cmd.type, "value", cmd.type) == 4:
                        await self.bot.http.delete_global_command(self.bot.application_id, cmd.id)
                synced = await self.bot.tree.sync()
            else:
                raise
        await ctx.send(f"🔄 Đã đồng bộ **{len(synced)}** Slash Commands lên Discord.")


async def setup(bot):
    await bot.add_cog(ServerManageCog(bot))

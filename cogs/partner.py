from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import time

import discord
from discord.ext import commands, tasks

PARTNER_FILE = "json/partner_data.json"
INVITE_RE = re.compile(r"(https?://)?(discord\.gg|discord\.com/invite|dsc\.gg)/([A-Za-z0-9-]+)", re.I)
VN_TZ = datetime.timezone(datetime.timedelta(hours=7))
WEEKLY_PARTNER_IDS = [1103717241268207636, 1257537453762285590]
WEEKLY_SALARY = 150000


class PartnerAdModal(discord.ui.Modal, title="Sửa Mẫu Ad & Số Thứ Tự"):
    ad_input = discord.ui.TextInput(
        label="Nội dung giới thiệu server của bạn",
        style=discord.TextStyle.paragraph,
        required=False,
        max_length=1500,
        placeholder="Nhập mô tả server + link discord.gg/... để đối tác đăng...",
    )
    counter_input = discord.ui.TextInput(
        label="Số thứ tự Partner hiện tại (VD: 4)",
        required=False,
        max_length=6,
        placeholder="VD: 4 (bài tiếp theo sẽ là 05)",
    )

    def __init__(self, cog: "PartnerCog", guild_id: int, g: dict):
        super().__init__()
        self.cog = cog
        self.guild_id = guild_id
        self.ad_input.default = g.get("server_ad", "")
        self.counter_input.default = str(g.get("total", 0))

    async def on_submit(self, interaction: discord.Interaction):
        g = self.cog.get_guild(self.guild_id)
        if self.ad_input.value is not None:
            g["server_ad"] = self.ad_input.value.strip()
        if self.counter_input.value and self.counter_input.value.strip().isdigit():
            g["total"] = int(self.counter_input.value.strip())
        self.cog.save()
        await interaction.response.edit_message(
            embed=self.cog.build_setup_embed(interaction.guild),
            view=PartnerSetupView(self.cog, interaction.user.id),
        )


class PickManagerRoleView(discord.ui.View):
    def __init__(self, cog: "PartnerCog", panel_msg: discord.Message):
        super().__init__(timeout=120)
        self.cog = cog
        self.panel_msg = panel_msg

    @discord.ui.select(cls=discord.ui.RoleSelect, placeholder="🛡️ Chọn Role Quản Lý Partner (PM)...", min_values=0, max_values=1)
    async def sel_mgr(self, interaction: discord.Interaction, select: discord.ui.RoleSelect):
        g = self.cog.get_guild(interaction.guild_id)
        g["manager_role_id"] = select.values[0].id if select.values else None
        self.cog.save()
        await interaction.response.edit_message(content="✅ Đã cập nhật **Role Quản Lý Partner**.", view=None)
        try:
            await self.panel_msg.edit(embed=self.cog.build_setup_embed(interaction.guild))
        except discord.HTTPException:
            pass


class PickListChannelView(discord.ui.View):
    def __init__(self, cog: "PartnerCog", panel_msg: discord.Message):
        super().__init__(timeout=120)
        self.cog = cog
        self.panel_msg = panel_msg

    @discord.ui.select(cls=discord.ui.ChannelSelect, channel_types=[discord.ChannelType.text], placeholder="📋 Chọn kênh partner-list...", min_values=0, max_values=1)
    async def sel_list(self, interaction: discord.Interaction, select: discord.ui.ChannelSelect):
        g = self.cog.get_guild(interaction.guild_id)
        g["list_channel_id"] = select.values[0].id if select.values else None
        self.cog.save()
        await interaction.response.edit_message(content="✅ Đã cập nhật **Kênh Partner-List**.", view=None)
        try:
            await self.panel_msg.edit(embed=self.cog.build_setup_embed(interaction.guild))
        except discord.HTTPException:
            pass


class PartnerSetupView(discord.ui.View):
    def __init__(self, cog: "PartnerCog", author_id: int):
        super().__init__(timeout=300)
        self.cog = cog
        self.author_id = author_id

    async def _guard(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id and not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("❌ Chỉ Admin mới được chỉnh cài đặt Partner.", ephemeral=True)
            return False
        return True

    @discord.ui.select(
        cls=discord.ui.ChannelSelect,
        channel_types=[discord.ChannelType.text],
        placeholder="📢 Chọn kênh đăng bài Partner (partner-post)...",
        min_values=0,
        max_values=1,
        row=0,
    )
    async def sel_channel(self, interaction: discord.Interaction, select: discord.ui.ChannelSelect):
        if not await self._guard(interaction):
            return
        g = self.cog.get_guild(interaction.guild_id)
        g["channel_id"] = select.values[0].id if select.values else None
        self.cog.save()
        await interaction.response.edit_message(embed=self.cog.build_setup_embed(interaction.guild), view=self)

    @discord.ui.select(
        cls=discord.ui.ChannelSelect,
        channel_types=[discord.ChannelType.text],
        placeholder="📜 Chọn kênh Log Partner (partner-logs)...",
        min_values=0,
        max_values=1,
        row=1,
    )
    async def sel_log(self, interaction: discord.Interaction, select: discord.ui.ChannelSelect):
        if not await self._guard(interaction):
            return
        g = self.cog.get_guild(interaction.guild_id)
        g["log_channel_id"] = select.values[0].id if select.values else None
        self.cog.save()
        await interaction.response.edit_message(embed=self.cog.build_setup_embed(interaction.guild), view=self)

    @discord.ui.select(
        cls=discord.ui.RoleSelect,
        placeholder="🤝 Chọn Role cấp cho đối tác (pặc nơ)...",
        min_values=0,
        max_values=1,
        row=2,
    )
    async def sel_partner_role(self, interaction: discord.Interaction, select: discord.ui.RoleSelect):
        if not await self._guard(interaction):
            return
        g = self.cog.get_guild(interaction.guild_id)
        g["partner_role_id"] = select.values[0].id if select.values else None
        self.cog.save()
        await interaction.response.edit_message(embed=self.cog.build_setup_embed(interaction.guild), view=self)

    @discord.ui.select(
        cls=discord.ui.RoleSelect,
        placeholder="🔔 Chọn Role Ping Thông Báo (notification p / pặc nơ p)...",
        min_values=0,
        max_values=1,
        row=3,
    )
    async def sel_notif_role(self, interaction: discord.Interaction, select: discord.ui.RoleSelect):
        if not await self._guard(interaction):
            return
        g = self.cog.get_guild(interaction.guild_id)
        g["notif_role_id"] = select.values[0].id if select.values else None
        self.cog.save()
        await interaction.response.edit_message(embed=self.cog.build_setup_embed(interaction.guild), view=self)

    @discord.ui.button(label="Role Quản Lý", emoji="🛡️", style=discord.ButtonStyle.secondary, row=4)
    async def btn_mgr(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        await interaction.response.send_message(
            "Chọn **Role Quản Lý Partner** (được phép dùng `t!partner` / `t!unpartner`):",
            view=PickManagerRoleView(self.cog, interaction.message),
            ephemeral=True,
        )

    @discord.ui.button(label="Kênh Partner-List", emoji="📋", style=discord.ButtonStyle.secondary, row=4)
    async def btn_list_ch(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        await interaction.response.send_message(
            "Chọn kênh **partner-list** (tự động ghi theo mẫu `01 - Tên Server`):",
            view=PickListChannelView(self.cog, interaction.message),
            ephemeral=True,
        )

    @discord.ui.button(label="Mẫu Ad & STT", emoji="📝", style=discord.ButtonStyle.primary, row=4)
    async def btn_ad(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        g = self.cog.get_guild(interaction.guild_id)
        await interaction.response.send_modal(PartnerAdModal(self.cog, interaction.guild_id, g))

    @discord.ui.button(label="Bật/Tắt Ping", emoji="🔔", style=discord.ButtonStyle.success, row=4)
    async def btn_ping(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        g = self.cog.get_guild(interaction.guild_id)
        g["ping_role"] = not g.get("ping_role", True)
        self.cog.save()
        await interaction.response.edit_message(embed=self.cog.build_setup_embed(interaction.guild), view=self)


class PartnerCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        cache = getattr(bot, "_partner_cache", None)
        if isinstance(cache, dict):
            self.data: dict[str, dict] = cache
        else:
            self.data: dict[str, dict] = {}
            self.load()
            bot._partner_cache = self.data
        self.weekly_payout_loop.start()

    def load(self):
        if os.path.exists(PARTNER_FILE):
            try:
                with open(PARTNER_FILE, "r", encoding="utf-8") as f:
                    d = json.load(f)
                if isinstance(d, dict):
                    self.data = d
            except Exception:
                self.data = {}

    def save(self):
        try:
            if shutil.disk_usage(".").free < 65536:
                return
            self.bot._partner_cache = self.data
            tmp = PARTNER_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
            os.replace(tmp, PARTNER_FILE)
        except Exception:
            pass

    async def cog_unload(self):
        self.weekly_payout_loop.cancel()
        self.save()

    def _collect_salary_recipients(self) -> set[int]:
        uids: set[int] = set()
        for target_id in WEEKLY_PARTNER_IDS:
            matched_role = False
            for guild in self.bot.guilds:
                role = guild.get_role(target_id)
                if role:
                    matched_role = True
                    for m in role.members:
                        if not m.bot:
                            uids.add(m.id)
            if not matched_role:
                uids.add(target_id)
        return uids

    async def _run_weekly_payout(self, force: bool = False) -> tuple[bool, list[int], str]:
        now = datetime.datetime.now(VN_TZ)
        if not force and now.weekday() != 0:  # 0 = Thứ 2
            return False, [], ""
        week_key = f"{now.isocalendar().year}-W{now.isocalendar().week:02d}"
        meta = self.data.setdefault("_salary_meta", {})
        if not force and meta.get("last_week") == week_key:
            return False, [], week_key

        recipients = sorted(self._collect_salary_recipients())
        if not recipients:
            return False, [], week_key

        for uid in recipients:
            self.bot.economy[uid] = self.bot.economy.get(uid, 100) + WEEKLY_SALARY
        if hasattr(self.bot, "save_data"):
            self.bot.save_data()

        meta["last_week"] = week_key
        meta["last_at"] = int(time.time())
        self.save()

        # Báo vào kênh log nếu có cài
        mentions = ", ".join(f"<@{u}>" for u in recipients[:25])
        for gid, gcfg in self.data.items():
            if not isinstance(gcfg, dict) or gid.startswith("_"):
                continue
            log_id = gcfg.get("log_channel_id")
            if log_id and gid.isdigit():
                guild = self.bot.get_guild(int(gid))
                ch = guild.get_channel(log_id) if guild else None
                if isinstance(ch, discord.TextChannel):
                    emb = discord.Embed(
                        title=f"💰 Phát Lương Partner Tuần ({week_key})",
                        description=f"Đã tự động cộng **{WEEKLY_SALARY:,} qtcoin** cho {len(recipients)} thành viên/Partner:\n{mentions}",
                        color=discord.Color.gold(),
                    )
                    try:
                        await ch.send(embed=emb)
                    except discord.HTTPException:
                        pass
        return True, recipients, week_key

    @tasks.loop(minutes=15)
    async def weekly_payout_loop(self):
        await self._run_weekly_payout(force=False)

    @weekly_payout_loop.before_loop
    async def before_weekly_payout(self):
        await self.bot.wait_until_ready()

    def get_guild(self, guild_id: int) -> dict:
        gid = str(guild_id)
        if gid not in self.data:
            self.data[gid] = {
                "channel_id": None,
                "list_channel_id": None,
                "log_channel_id": None,
                "partner_role_id": None,
                "notif_role_id": None,
                "manager_role_id": None,
                "ping_role": True,
                "server_ad": "",
                "total": 0,
                "staff_counts": {},
                "history": [],
            }
        else:
            self.data[gid].setdefault("list_channel_id", None)
            self.data[gid].setdefault("notif_role_id", None)
        return self.data[gid]

    def _can_manage(self, member: discord.Member, g: dict) -> bool:
        if member.guild_permissions.administrator:
            return True
        if self.bot.owner_id and member.id == self.bot.owner_id:
            return True
        m_role = g.get("manager_role_id")
        return bool(m_role and any(r.id == m_role for r in member.roles))

    def build_setup_embed(self, guild: discord.Guild) -> discord.Embed:
        g = self.get_guild(guild.id)
        ch = guild.get_channel(g["channel_id"]) if g.get("channel_id") else None
        list_ch = guild.get_channel(g["list_channel_id"]) if g.get("list_channel_id") else None
        log_ch = guild.get_channel(g["log_channel_id"]) if g.get("log_channel_id") else None
        p_role = guild.get_role(g["partner_role_id"]) if g.get("partner_role_id") else None
        n_role = guild.get_role(g["notif_role_id"]) if g.get("notif_role_id") else None
        m_role = guild.get_role(g["manager_role_id"]) if g.get("manager_role_id") else None
        embed = discord.Embed(
            title="🤝 Menu Setup Quản Lý Server Partner",
            description="Cài đặt `partner-post`, `partner-list`, `partner-logs`, role đối tác, role thông báo và role PM.",
            color=discord.Color.blurple(),
        )
        embed.add_field(name="📢 Kênh partner-post", value=ch.mention if ch else "`Chưa chọn`", inline=True)
        embed.add_field(name="📋 Kênh partner-list", value=list_ch.mention if list_ch else "`Chưa chọn`", inline=True)
        embed.add_field(name="📜 Kênh partner-logs", value=log_ch.mention if log_ch else "`Chưa chọn`", inline=True)
        embed.add_field(name="🤝 Role đối tác", value=p_role.mention if p_role else "`Chưa chọn`", inline=True)
        embed.add_field(name="🔔 Role thông báo", value=n_role.mention if n_role else "`Chưa chọn`", inline=True)
        embed.add_field(name="🛡️ Role Quản Lý (PM)", value=m_role.mention if m_role else "`Chỉ Admin`", inline=True)
        embed.add_field(name="🔔 Ping khi đăng", value="✅ Bật" if g.get("ping_role", True) else "❌ Tắt", inline=True)
        embed.add_field(name="📊 Số TT hiện tại", value=f"**{g.get('total', 0):02d}**", inline=True)
        ad_preview = (g.get("server_ad") or "`Chưa cài mẫu Ad`")[:300]
        embed.add_field(name="📝 Mẫu bài Ad của server", value=ad_preview, inline=False)
        embed.set_footer(text="Lệnh: t!partner @DaiDien <bài_ad/link> | t!unpartner <STT>")
        return embed

    @commands.hybrid_command(name="partnersetup", aliases=["psetup"])
    @commands.has_permissions(administrator=True)
    @commands.guild_only()
    async def partnersetup(self, ctx):
        """(Admin) Mở menu cài đặt hệ thống Server Partner."""
        await ctx.send(embed=self.build_setup_embed(ctx.guild), view=PartnerSetupView(self, ctx.author.id))

    @commands.hybrid_command(name="partner", aliases=["addpartner"])
    @commands.guild_only()
    async def partner_cmd(self, ctx, rep: discord.Member = None, *, content: str = None):
        """Đăng bài Partner mới và ghi nhận đối tác. VD: t!partner @DaiDien <nội dung / link>"""
        g = self.get_guild(ctx.guild.id)
        if not self._can_manage(ctx.author, g):
            return await ctx.send("❌ Chỉ Admin hoặc Role Quản Lý Partner mới được dùng lệnh này.")
        if not content:
            return await ctx.send(f"ℹ️ Dùng: `{ctx.prefix}partner [@đại_diện] <link mời hoặc bài giới thiệu>`")

        ch = ctx.guild.get_channel(g["channel_id"]) if g.get("channel_id") else None
        if not isinstance(ch, discord.TextChannel):
            return await ctx.send(f"❌ Chưa cài kênh `partner-post`! Admin dùng `{ctx.prefix}partnersetup` để chọn kênh.")

        inv_m = INVITE_RE.search(content)
        inv_url = inv_m.group(0) if inv_m else ""
        if inv_url and not inv_url.startswith("http"):
            inv_url = "https://" + inv_url

        server_name = ""
        if inv_m and "dsc.gg" not in inv_m.group(2).lower():
            try:
                inv_obj = await self.bot.fetch_invite(inv_m.group(3))
                if inv_obj and inv_obj.guild:
                    server_name = inv_obj.guild.name
            except Exception:
                pass
        if not server_name:
            first_line = content.splitlines()[0].strip()
            server_name = (first_line[:45] if not first_line.startswith("http") else (f"Server của {rep.display_name}" if rep else "Partner Server"))

        g["total"] = int(g.get("total", 0)) + 1
        num = g["total"]
        uid = str(ctx.author.id)
        sc = g.setdefault("staff_counts", {})
        sc[uid] = int(sc.get(uid, 0)) + 1

        notif_role = ctx.guild.get_role(g.get("notif_role_id")) if g.get("notif_role_id") else None
        p_role = ctx.guild.get_role(g.get("partner_role_id")) if g.get("partner_role_id") else None
        ping_target = notif_role or p_role
        ping_txt = ping_target.mention if (ping_target and g.get("ping_role", True)) else None

        # 1. Đăng bài vào partner-post
        post_header = f"🤝 **Partner #{num:02d} — {server_name}**"
        if rep:
            post_header += f" | Đại diện: {rep.mention}"
        if ping_txt:
            post_header += f"\n{ping_txt}"
        post_body = f"{post_header}\n\n{content[:1800]}"
        await ch.send(content=post_body)

        # 2. Cấp role đối tác cho đại diện
        role_msg = ""
        if rep and p_role and p_role < ctx.guild.me.top_role:
            try:
                await rep.add_roles(p_role, reason=f"Partner #{num:02d} by {ctx.author}")
                role_msg = f" và đã cấp role {p_role.mention} cho {rep.mention}"
            except discord.HTTPException:
                pass

        # 3. Ghi vào partner-list đúng mẫu 04 - Ten Server
        list_msg_id = None
        list_ch = ctx.guild.get_channel(g.get("list_channel_id")) if g.get("list_channel_id") else None
        if isinstance(list_ch, discord.TextChannel):
            srv_line = inv_url if inv_url else server_name
            ping_line = f"\nPing: {ping_target.mention}" if ping_target else ""
            list_text = (
                f"## {num:02d} - {server_name}\n"
                f"Đại diện: {rep.mention if rep else 'Không rõ'}\n"
                f"Server: {srv_line}{ping_line}"
            )
            try:
                sent_list = await list_ch.send(
                    list_text,
                    allowed_mentions=discord.AllowedMentions(roles=bool(ping_target), users=False, everyone=False),
                )
                list_msg_id = sent_list.id
            except discord.HTTPException:
                pass

        g.setdefault("history", []).insert(0, {
            "num": num,
            "server_name": server_name,
            "rep_id": rep.id if rep else None,
            "staff_id": ctx.author.id,
            "invite": inv_url,
            "list_msg_id": list_msg_id,
            "status": "active",
            "at": int(time.time()),
        })
        g["history"] = g["history"][:100]
        self.save()

        # 4. Ghi log vào partner-logs
        log_ch = ctx.guild.get_channel(g["log_channel_id"]) if g.get("log_channel_id") else None
        if isinstance(log_ch, discord.TextChannel):
            log_emb = discord.Embed(
                title=f"📜 Log Partner #{num:02d} — {server_name}",
                description=f"**Nhân viên (PM):** {ctx.author.mention}\n**Đại diện:** {rep.mention if rep else 'Không rõ'}\n**Link:** {inv_url or 'Không có'}",
                color=discord.Color.blurple(),
            )
            try:
                await log_ch.send(embed=log_emb)
            except discord.HTTPException:
                pass

        await ctx.send(f"✅ Đã đăng Partner **#{num:02d} ({server_name})** vào {ch.mention}{role_msg}!")

    @commands.hybrid_command(name="unpartner", aliases=["huypartner", "delpartner"])
    @commands.guild_only()
    async def unpartner_cmd(self, ctx, num: int, *, reason: str = "Hủy hợp tác"):
        """Hủy hợp tác Partner theo số thứ tự (sửa bài trong partner-list thành 'hủy hợp tác' & gỡ role)."""
        g = self.get_guild(ctx.guild.id)
        if not self._can_manage(ctx.author, g):
            return await ctx.send("❌ Chỉ Admin hoặc Role Quản Lý Partner mới được dùng lệnh này.")
        item = next((x for x in g.get("history", []) if x.get("num") == num), None)
        if not item:
            return await ctx.send(f"❌ Không tìm thấy Partner số `#{num:02d}`.")

        item["status"] = "cancelled"
        self.save()

        list_ch = ctx.guild.get_channel(g.get("list_channel_id")) if g.get("list_channel_id") else None
        if isinstance(list_ch, discord.TextChannel) and item.get("list_msg_id"):
            try:
                m = await list_ch.fetch_message(item["list_msg_id"])
                rep_s = f"<@{item['rep_id']}>" if item.get("rep_id") else "Không rõ"
                await m.edit(content=f"## {num:02d} - {item.get('server_name', 'Server')}\nĐại diện: {rep_s}\nServer: hủy hợp tác ({reason})")
            except discord.HTTPException:
                pass

        p_role = ctx.guild.get_role(g.get("partner_role_id")) if g.get("partner_role_id") else None
        if item.get("rep_id") and p_role:
            rep_m = ctx.guild.get_member(item["rep_id"])
            if rep_m and p_role in rep_m.roles and p_role < ctx.guild.me.top_role:
                try:
                    await rep_m.remove_roles(p_role, reason=f"Unpartner #{num:02d}: {reason}")
                except discord.HTTPException:
                    pass

        log_ch = ctx.guild.get_channel(g.get("log_channel_id")) if g.get("log_channel_id") else None
        if isinstance(log_ch, discord.TextChannel):
            try:
                await log_ch.send(embed=discord.Embed(
                    title=f"💔 Hủy Hợp Tác #{num:02d} — {item.get('server_name', '')}",
                    description=f"**Thực hiện:** {ctx.author.mention}\n**Lý do:** {reason}",
                    color=discord.Color.red(),
                ))
            except discord.HTTPException:
                pass

        await ctx.send(f"✅ Đã hủy hợp tác Partner **#{num:02d}** (`{reason}`).")

    @commands.hybrid_command(name="partnerlist", aliases=["plist"])
    @commands.guild_only()
    async def partner_list(self, ctx):
        """Xem danh sách đối tác Partner gần đây của server."""
        g = self.get_guild(ctx.guild.id)
        hist = g.get("history", [])
        if not hist:
            return await ctx.send("📋 Server chưa ghi nhận đối tác Partner nào.")
        lines = []
        for item in hist[:12]:
            rep_s = f"<@{item['rep_id']}>" if item.get("rep_id") else "N/A"
            st = "❌ Hủy" if item.get("status") == "cancelled" else "✅"
            lines.append(f"{st} `{item['num']:02d} - {item.get('server_name', 'Server')}` • Đại diện: {rep_s} • <t:{item['at']}:R>")
        emb = discord.Embed(
            title=f"🤝 Danh Sách Partner ({g.get('total', 0)} tổng)",
            description="\n".join(lines)[:4000],
            color=discord.Color.green(),
        )
        await ctx.send(embed=emb)

    @commands.hybrid_command(name="partnertop", aliases=["ptop", "partnerbxh"])
    @commands.guild_only()
    async def partner_top(self, ctx):
        """Bảng xếp hạng người kéo Partner nhiều nhất."""
        g = self.get_guild(ctx.guild.id)
        sc = g.get("staff_counts", {})
        if not sc:
            return await ctx.send("🏆 Chưa có ai ghi nhận Partner.")
        top = sorted(sc.items(), key=lambda x: x[1], reverse=True)[:10]
        lines = [f"`#{i}` <@{uid}> — **{cnt} lượt**" for i, (uid, cnt) in enumerate(top, start=1)]
        await ctx.send(embed=discord.Embed(title="🏆 BXH Nhân Viên Partner", description="\n".join(lines), color=discord.Color.gold()))

    @commands.hybrid_command(name="partnerad", aliases=["pad"])
    @commands.guild_only()
    async def partner_ad(self, ctx):
        """Xem mẫu bài giới thiệu (Ad) của server để gửi cho đối tác."""
        g = self.get_guild(ctx.guild.id)
        ad = g.get("server_ad")
        if not ad:
            return await ctx.send(f"ℹ️ Server chưa cài mẫu Ad. Admin dùng `{ctx.prefix}partnersetup` → **Mẫu Ad & STT**.")
        await ctx.send(f"📝 **Mẫu bài giới thiệu của {ctx.guild.name}:**\n```\n{ad[:1900]}\n```")


    @commands.hybrid_command(name="partnerluong", aliases=["partnersalary", "luongpartner"])
    async def partner_luong(self, ctx):
        """Xem thông tin phát lương Partner 150,000 qtcoin mỗi Thứ 2."""
        meta = self.data.get("_salary_meta", {})
        last_w = meta.get("last_week", "Chưa phát lần nào")
        recipients = sorted(self._collect_salary_recipients())
        emb = discord.Embed(
            title="💰 Lương Partner Hàng Tuần (Thứ 2)",
            description=(
                f"• **Mức thưởng:** **{WEEKLY_SALARY:,} qtcoin** / người mỗi Thứ 2 (GMT+7)\n"
                f"• **Partner 1 ID:** `{WEEKLY_PARTNER_IDS[0]}`\n"
                f"• **Partner 2 ID:** `{WEEKLY_PARTNER_IDS[1]}`\n"
                f"• **Số người nhận hiện tại:** **{len(recipients)}**\n"
                f"• **Tuần phát gần nhất:** `{last_w}`"
            ),
            color=discord.Color.gold(),
        )
        await ctx.send(embed=emb)

    @commands.hybrid_command(name="partnerluong_now")
    async def partner_luong_now(self, ctx):
        """(Owner) Phát lương Partner 150,000 qtcoin ngay lập tức."""
        if not (self.bot.owner_id and ctx.author.id == self.bot.owner_id):
            return
        ok, recipients, week_key = await self._run_weekly_payout(force=True)
        if not ok:
            return await ctx.send("❌ Không tìm thấy người nhận hợp lệ.")
        await ctx.send(f"✅ Đã cộng **{WEEKLY_SALARY:,} qtcoin** cho **{len(recipients)}** người (`{week_key}`): " + ", ".join(f"<@{u}>" for u in recipients[:20]))


async def setup(bot):
    await bot.add_cog(PartnerCog(bot))

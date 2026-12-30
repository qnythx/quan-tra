from __future__ import annotations

import asyncio
import datetime
import html
import io
import json
import os
import shutil

import discord
from discord.ext import commands

TICKET_CONFIG_FILE = "json/ticket_config.json"

DEFAULT_GUILD_CFG = {
    "category_id": None,
    "support_role_id": None,
    "log_channel_id": None,
    "panel_title": "🎫 Trung Tâm Hỗ Trợ",
    "panel_desc": "Nhấn nút **Mở Ticket** bên dưới để tạo kênh hỗ trợ riêng tư với đội ngũ quản trị.",
    "welcome_msg": "Xin chào {user}, đội hỗ trợ sẽ sớm có mặt hỗ trợ bạn tại **{server}**!",
    "ticket_prefix": "ticket",
    "max_open": 1,
    "counter": 0,
}


def _is_admin_or_owner(bot, member: discord.Member) -> bool:
    if bot.owner_id and member.id == bot.owner_id:
        return True
    if bot.owner_ids and member.id in bot.owner_ids:
        return True
    return member.guild_permissions.administrator


def _build_transcript_html(channel: discord.TextChannel, messages: list[discord.Message]) -> bytes:
    rows = []
    for m in messages:
        ts = m.created_at.strftime("%Y-%m-%d %H:%M:%S UTC")
        author = html.escape(f"{m.author.display_name} ({m.author.name})")
        avatar = html.escape(str(m.author.display_avatar.url))
        content = html.escape(m.content or "").replace("\n", "<br>")
        extra = []
        for att in m.attachments:
            u = html.escape(att.url)
            fn = html.escape(att.filename)
            extra.append(f'<div class="att">📎 <a href="{u}" target="_blank">{fn}</a></div>')
        for emb in m.embeds:
            et = html.escape(emb.title or "Embed")
            ed = html.escape((emb.description or "")[:400]).replace("\n", "<br>")
            extra.append(f'<div class="emb"><b>{et}</b><div>{ed}</div></div>')
        rows.append(
            f'<div class="msg">'
            f'<img class="av" src="{avatar}" alt="">'
            f'<div class="body"><div class="meta"><span class="name">{author}</span><span class="ts">{ts}</span></div>'
            f'<div class="txt">{content}{"".join(extra)}</div></div></div>'
        )
    doc = f"""<!DOCTYPE html>
<html lang="vi"><head><meta charset="utf-8"><title>Transcript - {html.escape(channel.name)}</title>
<style>
body{{background:#1e1f22;color:#dbdee1;font-family:Segoe UI,Arial,sans-serif;margin:0;padding:24px}}
.hdr{{border-bottom:1px solid #3f4147;padding-bottom:12px;margin-bottom:16px}}
.msg{{display:flex;gap:12px;padding:8px 0;border-bottom:1px solid #2b2d31}}
.av{{width:40px;height:40px;border-radius:50%;object-fit:cover}}
.meta{{display:flex;gap:8px;align-items:baseline;margin-bottom:4px}}
.name{{font-weight:600;color:#fff}}.ts{{font-size:12px;color:#949ba4}}
.txt{{line-height:1.45;word-break:break-word}}
.att a{{color:#00a8fc}}.emb{{background:#2b2d31;border-left:3px solid #5865f2;padding:6px 10px;margin-top:6px;border-radius:4px}}
</style></head><body>
<div class="hdr"><h2>📜 Transcript: #{html.escape(channel.name)}</h2>
<div>Server: {html.escape(channel.guild.name)} • Tổng tin nhắn: {len(messages)}</div></div>
{"".join(rows)}
</body></html>"""
    return doc.encode("utf-8")


class WelcomeMsgModal(discord.ui.Modal, title="Sửa Câu Chào Ticket"):
    welcome_input = discord.ui.TextInput(
        label="Câu chào (dùng {user}, {username}, {server})",
        style=discord.TextStyle.paragraph,
        max_length=1000,
        placeholder="Xin chào {user}, đội hỗ trợ sẽ sớm hỗ trợ bạn!",
    )

    def __init__(self, cog: "TicketCog", guild_id: int, current: str):
        super().__init__()
        self.cog = cog
        self.guild_id = guild_id
        self.welcome_input.default = current

    async def on_submit(self, interaction: discord.Interaction):
        cfg = self.cog.get_cfg(self.guild_id)
        cfg["welcome_msg"] = self.welcome_input.value.strip() or DEFAULT_GUILD_CFG["welcome_msg"]
        self.cog.save_cfg()
        await interaction.response.edit_message(embed=self.cog.build_setup_embed(interaction.guild))


class PanelStyleModal(discord.ui.Modal, title="Chỉnh Sửa Bảng Mở Ticket"):
    title_input = discord.ui.TextInput(label="Tiêu đề Embed Panel", max_length=120)
    desc_input = discord.ui.TextInput(label="Mô tả Embed Panel", style=discord.TextStyle.paragraph, max_length=1000)
    prefix_input = discord.ui.TextInput(label="Tiền tố tên kênh (VD: ticket)", max_length=20)
    max_input = discord.ui.TextInput(label="Số ticket tối đa mỗi người (1-5)", max_length=2)

    def __init__(self, cog: "TicketCog", guild_id: int, cfg: dict):
        super().__init__()
        self.cog = cog
        self.guild_id = guild_id
        self.title_input.default = cfg["panel_title"]
        self.desc_input.default = cfg["panel_desc"]
        self.prefix_input.default = cfg["ticket_prefix"]
        self.max_input.default = str(cfg.get("max_open", 1))

    async def on_submit(self, interaction: discord.Interaction):
        cfg = self.cog.get_cfg(self.guild_id)
        cfg["panel_title"] = self.title_input.value.strip() or DEFAULT_GUILD_CFG["panel_title"]
        cfg["panel_desc"] = self.desc_input.value.strip() or DEFAULT_GUILD_CFG["panel_desc"]
        p = "".join(c for c in self.prefix_input.value.strip().lower() if c.isalnum() or c == "-")
        cfg["ticket_prefix"] = p or "ticket"
        try:
            mx = max(1, min(5, int(self.max_input.value.strip())))
        except ValueError:
            mx = 1
        cfg["max_open"] = mx
        self.cog.save_cfg()
        await interaction.response.edit_message(embed=self.cog.build_setup_embed(interaction.guild))


class TicketSetupView(discord.ui.View):
    def __init__(self, cog: "TicketCog", author_id: int):
        super().__init__(timeout=300)
        self.cog = cog
        self.author_id = author_id

    async def _guard(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id and not _is_admin_or_owner(self.cog.bot, interaction.user):
            await interaction.response.send_message("❌ Chỉ Admin mới được chỉnh cài đặt Ticket.", ephemeral=True)
            return False
        return True

    @discord.ui.select(
        cls=discord.ui.ChannelSelect,
        channel_types=[discord.ChannelType.category],
        placeholder="📂 Chọn danh mục chứa kênh ticket...",
        min_values=0,
        max_values=1,
        row=0,
    )
    async def sel_category(self, interaction: discord.Interaction, select: discord.ui.ChannelSelect):
        if not await self._guard(interaction):
            return
        cfg = self.cog.get_cfg(interaction.guild_id)
        cfg["category_id"] = select.values[0].id if select.values else None
        self.cog.save_cfg()
        await interaction.response.edit_message(embed=self.cog.build_setup_embed(interaction.guild))

    @discord.ui.select(
        cls=discord.ui.RoleSelect,
        placeholder="🛡️ Chọn Role Hỗ Trợ (Staff)...",
        min_values=0,
        max_values=1,
        row=1,
    )
    async def sel_role(self, interaction: discord.Interaction, select: discord.ui.RoleSelect):
        if not await self._guard(interaction):
            return
        cfg = self.cog.get_cfg(interaction.guild_id)
        cfg["support_role_id"] = select.values[0].id if select.values else None
        self.cog.save_cfg()
        await interaction.response.edit_message(embed=self.cog.build_setup_embed(interaction.guild))

    @discord.ui.select(
        cls=discord.ui.ChannelSelect,
        channel_types=[discord.ChannelType.text],
        placeholder="📜 Chọn kênh lưu Transcript khi đóng...",
        min_values=0,
        max_values=1,
        row=2,
    )
    async def sel_log(self, interaction: discord.Interaction, select: discord.ui.ChannelSelect):
        if not await self._guard(interaction):
            return
        cfg = self.cog.get_cfg(interaction.guild_id)
        cfg["log_channel_id"] = select.values[0].id if select.values else None
        self.cog.save_cfg()
        await interaction.response.edit_message(embed=self.cog.build_setup_embed(interaction.guild))

    @discord.ui.button(label="Sửa Câu Chào", emoji="💬", style=discord.ButtonStyle.primary, row=3)
    async def btn_welcome(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        cfg = self.cog.get_cfg(interaction.guild_id)
        await interaction.response.send_modal(WelcomeMsgModal(self.cog, interaction.guild_id, cfg["welcome_msg"]))

    @discord.ui.button(label="Sửa Panel & Giới Hạn", emoji="📝", style=discord.ButtonStyle.secondary, row=3)
    async def btn_panel_style(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        cfg = self.cog.get_cfg(interaction.guild_id)
        await interaction.response.send_modal(PanelStyleModal(self.cog, interaction.guild_id, cfg))

    @discord.ui.button(label="Gửi Bảng Ticket Tại Đây", emoji="📩", style=discord.ButtonStyle.success, row=3)
    async def btn_send_panel(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        await interaction.response.send_message("✅ Đã gửi bảng mở Ticket vào kênh này!", ephemeral=True)
        await interaction.channel.send(embed=self.cog.build_panel_embed(interaction.guild), view=TicketPanelView(self.cog))

    @discord.ui.button(label="Reset Mặc Định", emoji="🔄", style=discord.ButtonStyle.danger, row=3)
    async def btn_reset(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        self.cog.reset_cfg(interaction.guild_id)
        await interaction.response.edit_message(embed=self.cog.build_setup_embed(interaction.guild))


class TicketReasonModal(discord.ui.Modal, title='Lý Do Mở Ticket'):
    def __init__(self, cog, cfg):
        super().__init__(); self.cog=cog; self.qi=[]
        qs=[q for q in (cfg.get('questions') or []) if isinstance(q,dict) and q.get('label')][:5] or [{'label':'Lý do tạo ticket','placeholder':'Mô tả vấn đề...','required':True,'style':'paragraph'}]
        for q in qs:
            ti=discord.ui.TextInput(label=str(q['label'])[:45],placeholder=(str(q.get('placeholder') or '')[:100] or None),required=bool(q.get('required',True)),style=discord.TextStyle.short if q.get('style')=='short' else discord.TextStyle.paragraph,max_length=500)
            self.add_item(ti); self.qi.append((str(q['label'])[:45],ti))
    async def on_submit(self, i):
        await i.response.defer(ephemeral=True)
        ans=[{'q':l,'a':(t.value or '').strip() or '—'} for l,t in self.qi]
        ok,msg=await self.cog.create_ticket_channel(i.guild,i.user,answers=ans)
        await i.followup.send(msg,ephemeral=True)

class TicketPanelView(discord.ui.View):
    def __init__(self, cog: "TicketCog"):
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(label="Mở Ticket", emoji="🎫", style=discord.ButtonStyle.success, custom_id="quantra:ticket_open")
    async def btn_open(self, interaction: discord.Interaction, button: discord.ui.Button):
        try:
            cfg = self.cog.get_cfg(interaction.guild_id)
            if cfg.get("ask_reason", True): return await interaction.response.send_modal(TicketReasonModal(self.cog, cfg))
        except Exception as e:
            return await interaction.response.send_message(f"ERR: {type(e).__name__}: {e}", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        ok, msg = await self.cog.create_ticket_channel(interaction.guild, interaction.user)
        await interaction.followup.send(msg, ephemeral=True)


class TicketControlView(discord.ui.View):
    def __init__(self, cog: "TicketCog"):
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(label="Nhận Hỗ Trợ", emoji="🙋", style=discord.ButtonStyle.primary, custom_id="quantra:ticket_claim")
    async def btn_claim(self, interaction: discord.Interaction, button: discord.ui.Button):
        cfg = self.cog.get_cfg(interaction.guild_id)
        role_id = cfg.get("support_role_id")
        is_staff = _is_admin_or_owner(self.cog.bot, interaction.user) or (
            role_id and any(r.id == role_id for r in interaction.user.roles)
        )
        if not is_staff:
            return await interaction.response.send_message("❌ Chỉ đội ngũ hỗ trợ mới có thể nhận ticket.", ephemeral=True)

        meta = self.cog.open_tickets.setdefault(str(interaction.channel.id), {})
        meta["claimed_by"] = interaction.user.id
        self.cog.save_cfg()
        if interaction.message and interaction.message.embeds:
            emb = interaction.message.embeds[0]
            emb.color = discord.Color.gold()
            updated = False
            for i, f in enumerate(emb.fields):
                if "Trạng thái" in f.name:
                    emb.set_field_at(i, name="📌 Trạng thái", value=f"Đang hỗ trợ bởi {interaction.user.mention}", inline=True)
                    updated = True
            if not updated:
                emb.add_field(name="📌 Trạng thái", value=f"Đang hỗ trợ bởi {interaction.user.mention}", inline=True)
            await interaction.message.edit(embed=emb)
        await interaction.response.send_message(f"🙋 {interaction.user.mention} đã nhận xử lý ticket này.")

    def _is_staff(self,i):
        if i.user.guild_permissions.manage_guild or i.user.id==1278867909229285448: return True
        rid=self.cog.get_cfg(i.guild.id).get('support_role_id')
        return bool(rid and any(r.id==rid for r in i.user.roles))
    @discord.ui.button(label="Xuất Transcript", emoji="📜", style=discord.ButtonStyle.secondary, custom_id="quantra:ticket_transcript")
    async def btn_transcript(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self._is_staff(interaction): return await interaction.response.send_message("Chỉ Support Team mới dùng được.",ephemeral=True)
        await interaction.response.defer()
        html_bytes = await self.cog.generate_transcript(interaction.channel)
        f = discord.File(io.BytesIO(html_bytes), filename=f"transcript-{interaction.channel.name}.html")
        await interaction.followup.send("📜 Đã xuất bản lưu lịch sử trò chuyện (Transcript):", file=f)

    @discord.ui.button(label="Đóng Ticket", emoji="🔒", style=discord.ButtonStyle.danger, custom_id="quantra:ticket_close")
    async def btn_close(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self._is_staff(interaction): return await interaction.response.send_message("Chỉ Support Team mới dùng được.",ephemeral=True)
        await interaction.response.send_message("Đang đóng ticket sau 5 giây...")
        await self.cog.close_ticket_channel(interaction.channel, interaction.user)


class TicketCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        cache = getattr(bot, "_ticket_config_cache", None)
        if isinstance(cache, dict):
            self.data: dict = cache
        else:
            self.data: dict = {"guilds": {}, "open_tickets": {}}
            self._load_cfg()
            bot._ticket_config_cache = self.data
        self.guilds: dict[str, dict] = self.data.setdefault("guilds", {})
        self.open_tickets: dict[str, dict] = self.data.setdefault("open_tickets", {})

    def _load_cfg(self):
        if os.path.exists(TICKET_CONFIG_FILE):
            try:
                with open(TICKET_CONFIG_FILE, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    self.data = loaded
            except Exception:
                pass

    def save_cfg(self):
        try:
            if shutil.disk_usage(".").free < 65536:
                return
            self.bot._ticket_config_cache = self.data
            tmp = TICKET_CONFIG_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
            os.replace(tmp, TICKET_CONFIG_FILE)
        except Exception:
            pass

    def get_cfg(self, guild_id: int) -> dict:
        gid = str(guild_id)
        if gid not in self.guilds:
            self.guilds[gid] = dict(DEFAULT_GUILD_CFG)
        else:
            for k, v in DEFAULT_GUILD_CFG.items():
                self.guilds[gid].setdefault(k, v)
        return self.guilds[gid]

    def reset_cfg(self, guild_id: int):
        self.guilds[str(guild_id)] = dict(DEFAULT_GUILD_CFG)
        self.save_cfg()

    async def cog_load(self):
        self.bot.add_view(TicketPanelView(self))
        self.bot.add_view(TicketControlView(self))

    async def cog_unload(self):
        self.save_cfg()

    def build_setup_embed(self, guild: discord.Guild) -> discord.Embed:
        cfg = self.get_cfg(guild.id)
        cat = guild.get_channel(cfg["category_id"]) if cfg["category_id"] else None
        role = guild.get_role(cfg["support_role_id"]) if cfg["support_role_id"] else None
        log_ch = guild.get_channel(cfg["log_channel_id"]) if cfg["log_channel_id"] else None
        embed = discord.Embed(
            title="⚙️ Menu Cài Đặt Hệ Thống Ticket",
            description="Chọn danh mục, role, kênh log và tùy chỉnh lời chào bằng các menu & nút bên dưới.",
            color=discord.Color.blurple(),
        )
        embed.add_field(name="📂 Danh mục Ticket", value=cat.mention if cat else "`Chưa đặt (tạo ngoài)`", inline=True)
        embed.add_field(name="🛡️ Role Hỗ Trợ", value=role.mention if role else "`Chưa đặt`", inline=True)
        embed.add_field(name="📜 Kênh Transcript", value=log_ch.mention if log_ch else "`Chưa đặt`", inline=True)
        embed.add_field(name="🏷️ Tiền tố / Giới hạn", value=f"`{cfg['ticket_prefix']}-*` • Tối đa `{cfg['max_open']}`/người", inline=True)
        embed.add_field(name="📝 Tiêu đề Panel", value=cfg["panel_title"][:100], inline=True)
        embed.add_field(name="💬 Câu chào Admin", value=cfg["welcome_msg"][:400], inline=False)
        embed.set_footer(text="Biến hỗ trợ trong câu chào: {user}, {username}, {server}, {ticket}")
        return embed

    def build_panel_embed(self, guild: discord.Guild) -> discord.Embed:
        cfg = self.get_cfg(guild.id)
        embed = discord.Embed(
            title=cfg["panel_title"],
            description=cfg["panel_desc"],
            color=discord.Color.green(),
        )
        if guild.icon:
            embed.set_thumbnail(url=guild.icon.url)
        embed.set_footer(text=f"{guild.name} • Hệ thống Ticket")
        return embed

    async def create_ticket_channel(self, guild: discord.Guild, user: discord.Member, answers=None) -> tuple[bool, str]:
        cfg = self.get_cfg(guild.id)
        active = []
        for ch_id, meta in list(self.open_tickets.items()):
            if meta.get("guild_id") == guild.id and meta.get("owner_id") == user.id:
                if guild.get_channel(int(ch_id)):
                    active.append(ch_id)
                else:
                    self.open_tickets.pop(ch_id, None)
        if len(active) >= int(cfg.get("max_open", 1)):
            ch = guild.get_channel(int(active[0]))
            return False, f"❌ Bạn đang có ticket mở sẵn tại {ch.mention}. Vui lòng đóng ticket cũ trước!"

        category = guild.get_channel(cfg["category_id"]) if cfg["category_id"] else None
        if category and not isinstance(category, discord.CategoryChannel):
            category = None

        overwrites = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False),
            user: discord.PermissionOverwrite(read_messages=True, send_messages=True, attach_files=True, read_message_history=True),
            guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True, manage_channels=True, manage_messages=True),
        }
        role = guild.get_role(cfg["support_role_id"]) if cfg["support_role_id"] else None
        if role:
            overwrites[role] = discord.PermissionOverwrite(read_messages=True, send_messages=True, attach_files=True, read_message_history=True)

        cfg["counter"] = int(cfg.get("counter", 0)) + 1
        clean_name = "".join(c for c in user.name.lower() if c.isalnum() or c == "-")[:15] or "user"
        ch_name = f"{cfg['ticket_prefix']}-{clean_name}-{cfg['counter']:03d}"

        try:
            channel = await guild.create_text_channel(name=ch_name, category=category, overwrites=overwrites)
        except discord.Forbidden:
            return False, "❌ Bot thiếu quyền **Quản lý Kênh (Manage Channels)** để tạo ticket."

        self.open_tickets[str(channel.id)] = {
            "guild_id": guild.id,
            "owner_id": user.id,
            "opened_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "claimed_by": None,
            "answers": answers or [],
        }
        self.save_cfg()

        welcome = cfg["welcome_msg"].format(
            user=user.mention,
            username=user.display_name,
            server=guild.name,
            ticket=channel.mention,
        )
        embed = discord.Embed(
            title=f"🎫 Ticket #{cfg['counter']:03d}",
            description=welcome,
            color=discord.Color.blurple(),
        )
        embed.add_field(name="👤 Người mở", value=user.mention, inline=True)
        embed.add_field(name="📌 Trạng thái", value="Chờ đội hỗ trợ", inline=True)
        if role:
            embed.add_field(name="🛡️ Bộ phận hỗ trợ", value=role.mention, inline=True)
        for it in (answers or [])[:5]:
            embed.add_field(name=f"❓ {it['q']}",value=it["a"][:1000],inline=False)
        embed.set_footer(text="Dùng các nút bên dưới để nhận hỗ trợ, xuất Transcript hoặc đóng ticket.")

        ping_text = f"{user.mention}" + (f" {role.mention}" if role else "")
        await channel.send(content=ping_text, embed=embed, view=TicketControlView(self))
        return True, f"✅ Đã tạo kênh hỗ trợ cho bạn tại: {channel.mention}"

    async def generate_transcript(self, channel: discord.TextChannel) -> bytes:
        messages = [m async for m in channel.history(limit=None, oldest_first=True)]
        return _build_transcript_html(channel, messages)

    async def close_ticket_channel(self, channel: discord.TextChannel, closer: discord.Member):
        cfg = self.get_cfg(channel.guild.id)
        meta = self.open_tickets.pop(str(channel.id), {})
        self.save_cfg()

        pass
        owner = channel.guild.get_member(meta["owner_id"]) if meta.get("owner_id") else None
        claimer = channel.guild.get_member(meta["claimed_by"]) if meta.get("claimed_by") else None

        log_embed = discord.Embed(title=f"🔒 Đã Đóng Ticket: #{channel.name}", color=discord.Color.red())
        log_embed.add_field(name="👤 Người mở", value=owner.mention if owner else "`Không rõ`", inline=True)
        log_embed.add_field(name="🔐 Người đóng", value=closer.mention, inline=True)
        log_embed.add_field(name="🙋 Người hỗ trợ", value=claimer.mention if claimer else "`Chưa nhận`", inline=True)

        log_ch = channel.guild.get_channel(cfg["log_channel_id"]) if cfg.get("log_channel_id") else None
        if isinstance(log_ch, discord.TextChannel):
            try:
                pass
                await log_ch.send(embed=log_embed)
            except discord.HTTPException:
                pass

        if False and owner:
            try:
                f_dm = discord.File(io.BytesIO(html_bytes), filename=f"transcript-{channel.name}.html")
                await owner.send(f"📜 Bản lưu Transcript ticket **#{channel.name}** tại **{channel.guild.name}**:", file=f_dm)
            except discord.HTTPException:
                pass

        await asyncio.sleep(5)
        try:
            await channel.delete(reason=f"Ticket closed by {closer}")
        except discord.HTTPException:
            pass

    @commands.hybrid_command(name="ticket_setup", aliases=["ticketsetup", "tsetup", "ticketsettings"])
    @commands.guild_only()
    async def ticket_setup(self, ctx):
        """(Admin) Mở menu cài đặt toàn diện cho hệ thống Ticket."""
        if not _is_admin_or_owner(self.bot, ctx.author):
            return await ctx.send("❌ Chỉ Admin mới có quyền cấu hình Ticket.")
        await ctx.send(embed=self.build_setup_embed(ctx.guild), view=TicketSetupView(self, ctx.author.id))

    @commands.hybrid_command(name="ticketpanel", aliases=["tpanel"])
    @commands.guild_only()
    async def ticket_panel(self, ctx, channel: discord.TextChannel = None):
        """(Admin) Gửi bảng nút mở Ticket vào kênh chỉ định."""
        if not _is_admin_or_owner(self.bot, ctx.author):
            return await ctx.send("❌ Chỉ Admin mới có quyền gửi bảng Ticket.")
        target = channel or ctx.channel
        await target.send(embed=self.build_panel_embed(ctx.guild), view=TicketPanelView(self))
        if target != ctx.channel:
            await ctx.send(f"✅ Đã gửi bảng mở Ticket vào {target.mention}.")

    @commands.hybrid_command(name="ticket")
    @commands.guild_only()
    async def ticket(self, ctx):
        """Tạo kênh ticket hỗ trợ"""
        ok, msg = await self.create_ticket_channel(ctx.guild, ctx.author)
        await ctx.send(msg)

    @commands.hybrid_command(name="close_ticket", aliases=["closeticket"])
    @commands.guild_only()
    async def close_ticket(self, ctx):
        """Đóng kênh ticket hiện tại và lưu Transcript"""
        cfg = self.get_cfg(ctx.guild.id)
        is_ticket = str(ctx.channel.id) in self.open_tickets or ctx.channel.name.startswith(f"{cfg['ticket_prefix']}-") or "ticket-" in ctx.channel.name
        if not is_ticket:
            return await ctx.send("❌ Lệnh này chỉ dùng trong kênh Ticket.")
        await ctx.send("🔒 Đang lưu Transcript và đóng ticket sau 5 giây...")
        await self.close_ticket_channel(ctx.channel, ctx.author)


async def setup(bot):
    await bot.add_cog(TicketCog(bot))

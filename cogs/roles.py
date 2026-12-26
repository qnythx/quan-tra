from __future__ import annotations

import asyncio
import json
import os
import shutil

import discord
from discord.ext import commands

ROLES_FILE = "json/role_panels.json"


class RolePanelModal(discord.ui.Modal, title="Tùy Chỉnh Bảng Nhận Role"):
    title_in = discord.ui.TextInput(label="Tiêu đề Embed", max_length=120)
    desc_in = discord.ui.TextInput(label="Mô tả hướng dẫn", style=discord.TextStyle.paragraph, max_length=1000)

    def __init__(self, cog: "RolesCog", guild_id: int, cfg: dict):
        super().__init__()
        self.cog = cog
        self.guild_id = guild_id
        self.title_in.default = cfg["title"]
        self.desc_in.default = cfg["desc"]

    async def on_submit(self, interaction: discord.Interaction):
        cfg = self.cog.get_guild(self.guild_id)
        cfg["title"] = self.title_in.value.strip() or "🎭 Nhận Role Tự Động"
        cfg["desc"] = self.desc_in.value.strip() or "Nhấn vào các nút bên dưới để nhận hoặc gỡ Role."
        self.cog.save()
        await interaction.response.edit_message(embed=self.cog.build_setup_embed(interaction.guild), view=RoleSetupView(self.cog, interaction.user.id))


class RoleSetupView(discord.ui.View):
    def __init__(self, cog: "RolesCog", author_id: int):
        super().__init__(timeout=300)
        self.cog = cog
        self.author_id = author_id

    async def _guard(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id and not interaction.user.guild_permissions.manage_roles:
            await interaction.response.send_message("❌ Bạn cần quyền **Manage Roles** để chỉnh menu này.", ephemeral=True)
            return False
        return True

    @discord.ui.select(
        cls=discord.ui.RoleSelect,
        placeholder="🎭 Chọn các Role đưa vào bảng nhận role (tối đa 10)...",
        min_values=0,
        max_values=10,
        row=0,
    )
    async def sel_roles(self, interaction: discord.Interaction, select: discord.ui.RoleSelect):
        if not await self._guard(interaction):
            return
        cfg = self.cog.get_guild(interaction.guild_id)
        cfg["role_ids"] = [r.id for r in select.values]
        self.cog.save()
        await interaction.response.edit_message(embed=self.cog.build_setup_embed(interaction.guild), view=self)

    @discord.ui.button(label="Sửa Tiêu Đề & Mô Tả", emoji="📝", style=discord.ButtonStyle.primary, row=1)
    async def btn_edit(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        cfg = self.cog.get_guild(interaction.guild_id)
        await interaction.response.send_modal(RolePanelModal(self.cog, interaction.guild_id, cfg))

    @discord.ui.button(label="Gửi Bảng Nhận Role Tại Đây", emoji="📩", style=discord.ButtonStyle.success, row=1)
    async def btn_send(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        cfg = self.cog.get_guild(interaction.guild_id)
        roles = [interaction.guild.get_role(rid) for rid in cfg.get("role_ids", [])]
        roles = [r for r in roles if r is not None]
        if not roles:
            return await interaction.response.send_message("❌ Hãy chọn ít nhất 1 Role ở menu phía trên trước.", ephemeral=True)
        embed = discord.Embed(title=cfg["title"], description=cfg["desc"], color=discord.Color.blurple())
        embed.add_field(name="Danh sách Role", value="\n".join(f"• {r.mention}" for r in roles), inline=False)
        view = discord.ui.View(timeout=None)
        for r in roles[:25]:
            view.add_item(discord.ui.Button(label=r.name[:80], style=discord.ButtonStyle.secondary, custom_id=f"quantra:role_toggle:{r.id}"))
        await interaction.response.send_message("✅ Đã gửi bảng nhận Role vào kênh này!", ephemeral=True)
        await interaction.channel.send(embed=embed, view=view)

    @discord.ui.button(label="Xóa Danh Sách Role", emoji="🗑️", style=discord.ButtonStyle.danger, row=1)
    async def btn_clear(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        cfg = self.cog.get_guild(interaction.guild_id)
        cfg["role_ids"] = []
        self.cog.save()
        await interaction.response.edit_message(embed=self.cog.build_setup_embed(interaction.guild), view=self)


class RolesCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        cache = getattr(bot, "_roles_panel_cache", None)
        if isinstance(cache, dict):
            self.data: dict[str, dict] = cache
        else:
            self.data: dict[str, dict] = {}
            self.load()
            bot._roles_panel_cache = self.data

    def load(self):
        if os.path.exists(ROLES_FILE):
            try:
                with open(ROLES_FILE, "r", encoding="utf-8") as f:
                    d = json.load(f)
                if isinstance(d, dict):
                    self.data = d
            except Exception:
                self.data = {}

    def save(self):
        try:
            if shutil.disk_usage(".").free < 65536:
                return
            self.bot._roles_panel_cache = self.data
            tmp = ROLES_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
            os.replace(tmp, ROLES_FILE)
        except Exception:
            pass

    async def cog_unload(self):
        self.save()

    def get_guild(self, guild_id: int) -> dict:
        gid = str(guild_id)
        if gid not in self.data:
            self.data[gid] = {
                "title": "🎭 Nhận Role Tự Động",
                "desc": "Nhấn vào nút bên dưới để nhận hoặc gỡ Role tương ứng.",
                "role_ids": [],
            }
        return self.data[gid]

    def build_setup_embed(self, guild: discord.Guild) -> discord.Embed:
        cfg = self.get_guild(guild.id)
        roles = [guild.get_role(rid) for rid in cfg.get("role_ids", [])]
        roles = [r for r in roles if r is not None]
        embed = discord.Embed(title="🎭 Menu Setup Nhận Role", color=discord.Color.blurple())
        embed.add_field(name="Tiêu đề bảng", value=cfg["title"], inline=False)
        embed.add_field(name="Mô tả", value=cfg["desc"][:500], inline=False)
        embed.add_field(
            name=f"Role đã chọn ({len(roles)})",
            value=", ".join(r.mention for r in roles) if roles else "`Chưa chọn role nào`",
            inline=False,
        )
        return embed

    @commands.Cog.listener()
    async def on_interaction(self, interaction: discord.Interaction):
        if interaction.type != discord.InteractionType.component:
            return
        cid = (interaction.data or {}).get("custom_id", "")
        if not cid.startswith("quantra:role_toggle:"):
            return
        try:
            rid = int(cid.split(":")[-1])
        except ValueError:
            return
        role = interaction.guild.get_role(rid) if interaction.guild else None
        if not role:
            return await interaction.response.send_message("❌ Role này không còn tồn tại.", ephemeral=True)
        member = interaction.user
        await interaction.response.defer(ephemeral=True)
        try:
            if role in member.roles:
                await member.remove_roles(role, reason="Self-role toggle")
                await interaction.followup.send(f"➖ Đã gỡ role **{role.name}**.", ephemeral=True)
            else:
                await member.add_roles(role, reason="Self-role toggle")
                await interaction.followup.send(f"➕ Đã nhận role **{role.name}**!", ephemeral=True)
        except discord.Forbidden:
            await interaction.followup.send("❌ Bot không đủ quyền cấp/gỡ role này (hãy kéo role bot lên cao hơn).", ephemeral=True)

    @commands.hybrid_command(name="rolesetup", aliases=["selfrole", "reactionrole"])
    @commands.has_permissions(manage_roles=True)
    @commands.guild_only()
    async def rolesetup(self, ctx):
        """(Admin) Mở menu setup bảng nhận Role tự động."""
        await ctx.send(embed=self.build_setup_embed(ctx.guild), view=RoleSetupView(self, ctx.author.id))

    @commands.group(name="role", invoke_without_command=True)
    @commands.guild_only()
    async def role_group(self, ctx):
        """Quản lý role: `t!role add`, `t!role remove`, `t!role info`."""
        await ctx.send(f"ℹ️ Dùng `{ctx.prefix}role add @user @role`, `{ctx.prefix}role remove @user @role`, hoặc `{ctx.prefix}role info @role`.")

    @role_group.command(name="add")
    @commands.has_permissions(manage_roles=True)
    async def role_add(self, ctx, member: discord.Member, role: discord.Role):
        """(Admin) Cấp role cho 1 thành viên."""
        if role >= ctx.guild.me.top_role:
            return await ctx.send("❌ Role này cao hơn hoặc ngang role của bot.")
        await member.add_roles(role, reason=f"Added by {ctx.author}")
        await ctx.send(f"✅ Đã thêm role {role.mention} cho {member.mention}.")

    @role_group.command(name="remove", aliases=["rm", "del"])
    @commands.has_permissions(manage_roles=True)
    async def role_remove(self, ctx, member: discord.Member, role: discord.Role):
        """(Admin) Gỡ role khỏi 1 thành viên."""
        if role >= ctx.guild.me.top_role:
            return await ctx.send("❌ Role này cao hơn hoặc ngang role của bot.")
        await member.remove_roles(role, reason=f"Removed by {ctx.author}")
        await ctx.send(f"✅ Đã gỡ role {role.mention} khỏi {member.mention}.")

    @role_group.command(name="info")
    async def role_info(self, ctx, role: discord.Role):
        """Xem thông tin chi tiết của một role."""
        emb = discord.Embed(title=f"🏷️ Thông tin Role: {role.name}", color=role.color)
        emb.add_field(name="ID", value=f"`{role.id}`", inline=True)
        emb.add_field(name="Số thành viên", value=str(len(role.members)), inline=True)
        emb.add_field(name="Màu", value=str(role.color), inline=True)
        await ctx.send(embed=emb)

    @commands.hybrid_command(name="roleaddall", aliases=["addroleall"])
    @commands.has_permissions(manage_roles=True)
    @commands.guild_only()
    async def roleaddall(self, ctx, role: discord.Role, mode: str = "all"):
        """(Admin) Cấp role cho toàn bộ thành viên (`all` hoặc `humans`)."""
        if role >= ctx.guild.me.top_role:
            return await ctx.send("❌ Role này cao hơn hoặc ngang role của bot nên không thể cấp.")
        targets = [
            m for m in ctx.guild.members
            if role not in m.roles and (mode.lower() != "humans" or not m.bot)
        ]
        if not targets:
            return await ctx.send("ℹ️ Tất cả thành viên phù hợp đều đã có role này rồi.")
        msg = await ctx.send(f"⏳ Đang cấp role **{role.name}** cho **{len(targets)}** thành viên...")
        ok = 0
        fail = 0
        for m in targets:
            try:
                await m.add_roles(role, reason=f"roleaddall by {ctx.author}")
                ok += 1
            except discord.HTTPException:
                fail += 1
            await asyncio.sleep(0.35)
        await msg.edit(content=f"✅ Hoàn tất! Đã cấp **{role.name}** cho **{ok}** thành viên (lỗi/bỏ qua: {fail}).")


async def setup(bot):
    await bot.add_cog(RolesCog(bot))

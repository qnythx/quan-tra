from __future__ import annotations

import asyncio
import json
import os
import shutil

import discord
from discord.ext import commands

COUNT_FILE = "json/membercount_config.json"


class CountSetupView(discord.ui.View):
    def __init__(self, cog: "MemberCountCog", author_id: int):
        super().__init__(timeout=240)
        self.cog = cog
        self.author_id = author_id

    async def _guard(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id and not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("❌ Chỉ Admin mới được cấu hình bộ đếm.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Tạo Kênh Đếm Tự Động (All / Members / Bots)", emoji="📊", style=discord.ButtonStyle.success)
    async def btn_create(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        ok, msg = await self.cog.setup_channels(interaction.guild)
        await interaction.message.edit(embed=self.cog.build_setup_embed(interaction.guild))
        await interaction.followup.send(msg, ephemeral=True)

    @discord.ui.button(label="Cập Nhật Ngay", emoji="🔄", style=discord.ButtonStyle.primary)
    async def btn_refresh(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        await self.cog.update_guild_counters(interaction.guild)
        await interaction.message.edit(embed=self.cog.build_setup_embed(interaction.guild))
        await interaction.followup.send("✅ Đã cập nhật số liệu mới nhất!", ephemeral=True)

    @discord.ui.button(label="Xóa Kênh Đếm", emoji="🗑️", style=discord.ButtonStyle.danger)
    async def btn_remove(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        await self.cog.remove_counters(interaction.guild)
        await interaction.message.edit(embed=self.cog.build_setup_embed(interaction.guild))
        await interaction.followup.send("🗑️ Đã xóa các kênh đếm thành viên.", ephemeral=True)


class MemberCountCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        cache = getattr(bot, "_membercount_cache", None)
        if isinstance(cache, dict):
            self.configs: dict[str, dict] = cache
        else:
            self.configs: dict[str, dict] = {}
            self.load()
            bot._membercount_cache = self.configs
        self._pending_updates: dict[int, asyncio.Task] = {}

    def load(self):
        if os.path.exists(COUNT_FILE):
            try:
                with open(COUNT_FILE, "r", encoding="utf-8") as f:
                    d = json.load(f)
                if isinstance(d, dict):
                    self.configs = d
            except Exception:
                self.configs = {}

    def save(self):
        try:
            if shutil.disk_usage(".").free < 65536:
                return
            self.bot._membercount_cache = self.configs
            tmp = COUNT_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.configs, f, indent=2, ensure_ascii=False)
            os.replace(tmp, COUNT_FILE)
        except Exception:
            pass

    async def cog_unload(self):
        self.save()
        for t in self._pending_updates.values():
            t.cancel()

    @staticmethod
    def _counts(guild: discord.Guild) -> tuple[int, int, int]:
        total = guild.member_count or len(guild.members)
        bots = sum(1 for m in guild.members if m.bot)
        humans = max(0, total - bots)
        return total, humans, bots

    def build_setup_embed(self, guild: discord.Guild) -> discord.Embed:
        total, humans, bots = self._counts(guild)
        cfg = self.configs.get(str(guild.id), {})
        embed = discord.Embed(
            title="📊 Menu Setup Đếm Thành Viên",
            description=f"**All Members (tính cả bot):** {total}\n**Members (người):** {humans}\n**Bots:** {bots}",
            color=discord.Color.blurple(),
        )
        for label, key in [("Kênh All", "all_id"), ("Kênh Members", "human_id"), ("Kênh Bots", "bot_id")]:
            ch = guild.get_channel(cfg[key]) if cfg.get(key) else None
            embed.add_field(name=label, value=ch.mention if ch else "`Chưa tạo`", inline=True)
        embed.set_footer(text="Discord giới hạn đổi tên kênh tối đa 2 lần / 10 phút mỗi kênh.")
        return embed

    async def setup_channels(self, guild: discord.Guild) -> tuple[bool, str]:
        total, humans, bots = self._counts(guild)
        overwrites = {guild.default_role: discord.PermissionOverwrite(connect=False, view_channel=True)}
        try:
            cat = await guild.create_category("📊 THỐNG KÊ SERVER", position=0)
            ch_all = await guild.create_voice_channel(f"👥 All Members: {total}", category=cat, overwrites=overwrites)
            ch_hum = await guild.create_voice_channel(f"🧑 Members: {humans}", category=cat, overwrites=overwrites)
            ch_bot = await guild.create_voice_channel(f"🤖 Bots: {bots}", category=cat, overwrites=overwrites)
        except discord.Forbidden:
            return False, "❌ Bot thiếu quyền **Manage Channels**."
        except discord.HTTPException as e:
            return False, f"❌ Lỗi tạo kênh: `{e}`"

        self.configs[str(guild.id)] = {"cat_id": cat.id, "all_id": ch_all.id, "human_id": ch_hum.id, "bot_id": ch_bot.id}
        self.save()
        return True, "✅ Đã tạo bộ 3 kênh đếm **All Members**, **Members**, và **Bots**!"

    async def update_guild_counters(self, guild: discord.Guild):
        cfg = self.configs.get(str(guild.id))
        if not cfg:
            return
        total, humans, bots = self._counts(guild)
        targets = [
            (cfg.get("all_id"), f"👥 All Members: {total}"),
            (cfg.get("human_id"), f"🧑 Members: {humans}"),
            (cfg.get("bot_id"), f"🤖 Bots: {bots}"),
        ]
        for cid, name in targets:
            if not cid:
                continue
            ch = guild.get_channel(cid)
            if ch and ch.name != name:
                try:
                    await ch.edit(name=name)
                except discord.HTTPException:
                    pass

    async def remove_counters(self, guild: discord.Guild):
        cfg = self.configs.pop(str(guild.id), None)
        self.save()
        if not cfg:
            return
        for k in ("all_id", "human_id", "bot_id", "cat_id"):
            ch = guild.get_channel(cfg.get(k)) if cfg.get(k) else None
            if ch:
                try:
                    await ch.delete()
                except discord.HTTPException:
                    pass

    def _schedule_update(self, guild: discord.Guild):
        if str(guild.id) not in self.configs:
            return
        old = self._pending_updates.get(guild.id)
        if old and not old.done():
            return

        async def _job():
            await asyncio.sleep(15)
            await self.update_guild_counters(guild)

        self._pending_updates[guild.id] = asyncio.create_task(_job())

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        self._schedule_update(member.guild)

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        self._schedule_update(member.guild)

    @commands.hybrid_command(name="countsetup", aliases=["membercountsetup"])
    @commands.has_permissions(administrator=True)
    @commands.guild_only()
    async def countsetup(self, ctx):
        """(Admin) Mở menu setup kênh đếm All thành viên, Members và Bots."""
        await ctx.send(embed=self.build_setup_embed(ctx.guild), view=CountSetupView(self, ctx.author.id))

    @commands.hybrid_command(name="membercount", aliases=["mc"])
    @commands.guild_only()
    async def membercount(self, ctx):
        """Xem nhanh tổng số thành viên (tính cả bot), người và bot."""
        total, humans, bots = self._counts(ctx.guild)
        embed = discord.Embed(title=f"👥 Thống Kê Thành Viên — {ctx.guild.name}", color=discord.Color.green())
        embed.add_field(name="All Thành Viên (cả bot)", value=f"**{total}**", inline=True)
        embed.add_field(name="Thành Viên (Người)", value=f"**{humans}**", inline=True)
        embed.add_field(name="Bots", value=f"**{bots}**", inline=True)
        await ctx.send(embed=embed)


async def setup(bot):
    await bot.add_cog(MemberCountCog(bot))

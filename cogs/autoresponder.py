from __future__ import annotations

import json
import os
import shutil

import discord
from discord.ext import commands

AR_FILE = "json/autoresponder.json"


class AddARModal(discord.ui.Modal, title="Thêm AutoResponder Mới"):
    trigger_in = discord.ui.TextInput(label="Từ khóa kích hoạt", max_length=100, placeholder="VD: hello")
    reply_in = discord.ui.TextInput(label="Câu bot tự động trả lời ({user} để tag)", style=discord.TextStyle.paragraph, max_length=1000)
    mode_in = discord.ui.TextInput(label="Kiểu khớp (exact hoặc contains)", max_length=10, default="contains")

    def __init__(self, cog: "AutoResponderCog", guild_id: int):
        super().__init__()
        self.cog = cog
        self.guild_id = guild_id

    async def on_submit(self, interaction: discord.Interaction):
        trig = self.trigger_in.value.strip().lower()
        rep = self.reply_in.value.strip()
        mode = "exact" if self.mode_in.value.strip().lower() == "exact" else "contains"
        if not trig or not rep:
            return await interaction.response.send_message("❌ Không được để trống từ khóa hoặc câu trả lời.", ephemeral=True)
        g = self.cog.get_guild(self.guild_id)
        g["rules"][trig] = {"reply": rep, "mode": mode}
        self.cog.save()
        await interaction.response.edit_message(embed=self.cog.build_embed(interaction.guild), view=ARSetupView(self.cog, interaction.user.id))


class DelARModal(discord.ui.Modal, title="Xóa AutoResponder"):
    trigger_in = discord.ui.TextInput(label="Nhập đúng từ khóa cần xóa", max_length=100)

    def __init__(self, cog: "AutoResponderCog", guild_id: int):
        super().__init__()
        self.cog = cog
        self.guild_id = guild_id

    async def on_submit(self, interaction: discord.Interaction):
        trig = self.trigger_in.value.strip().lower()
        g = self.cog.get_guild(self.guild_id)
        if trig not in g["rules"]:
            return await interaction.response.send_message(f"❌ Không tìm thấy từ khóa `{trig}`.", ephemeral=True)
        g["rules"].pop(trig, None)
        self.cog.save()
        await interaction.response.edit_message(embed=self.cog.build_embed(interaction.guild), view=ARSetupView(self.cog, interaction.user.id))


class ARSetupView(discord.ui.View):
    def __init__(self, cog: "AutoResponderCog", author_id: int):
        super().__init__(timeout=240)
        self.cog = cog
        self.author_id = author_id

    async def _guard(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id and not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("❌ Chỉ Admin mới được chỉnh AutoResponder.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Thêm Trigger", emoji="➕", style=discord.ButtonStyle.success)
    async def btn_add(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        await interaction.response.send_modal(AddARModal(self.cog, interaction.guild_id))

    @discord.ui.button(label="Xóa Trigger", emoji="🗑️", style=discord.ButtonStyle.danger)
    async def btn_del(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        await interaction.response.send_modal(DelARModal(self.cog, interaction.guild_id))

    @discord.ui.button(label="Bật / Tắt", emoji="🔘", style=discord.ButtonStyle.primary)
    async def btn_toggle(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        g = self.cog.get_guild(interaction.guild_id)
        g["enabled"] = not g["enabled"]
        self.cog.save()
        await interaction.response.edit_message(embed=self.cog.build_embed(interaction.guild), view=self)


class AutoResponderCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        cache = getattr(bot, "_ar_cache", None)
        if isinstance(cache, dict):
            self.data: dict[str, dict] = cache
        else:
            self.data: dict[str, dict] = {}
            self.load()
            bot._ar_cache = self.data

    def load(self):
        if os.path.exists(AR_FILE):
            try:
                with open(AR_FILE, "r", encoding="utf-8") as f:
                    d = json.load(f)
                if isinstance(d, dict):
                    self.data = d
            except Exception:
                self.data = {}

    def save(self):
        try:
            if shutil.disk_usage(".").free < 65536:
                return
            self.bot._ar_cache = self.data
            tmp = AR_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
            os.replace(tmp, AR_FILE)
        except Exception:
            pass

    async def cog_unload(self):
        self.save()

    def get_guild(self, guild_id: int) -> dict:
        gid = str(guild_id)
        if gid not in self.data:
            self.data[gid] = {"enabled": True, "rules": {}}
        return self.data[gid]

    def build_embed(self, guild: discord.Guild) -> discord.Embed:
        g = self.get_guild(guild.id)
        embed = discord.Embed(
            title="🤖 Menu Setup AutoResponder",
            description=f"Trạng thái: **{'✅ Đang bật' if g['enabled'] else '❌ Đang tắt'}**",
            color=discord.Color.blurple(),
        )
        lines = []
        for trig, info in list(g["rules"].items())[:20]:
            rep = info["reply"][:60].replace("\n", " ")
            lines.append(f"• `{trig}` *({info['mode']})* → {rep}")
        embed.add_field(name=f"Danh sách ({len(g['rules'])})", value="\n".join(lines) if lines else "Chưa có từ khóa nào.", inline=False)
        return embed

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        g = self.get_guild(message.guild.id)
        if not g.get("enabled") or not g.get("rules"):
            return
        low = message.content.strip().lower()
        if not low:
            return
        for trig, info in g["rules"].items():
            matched = (low == trig) if info.get("mode") == "exact" else (trig in low)
            if matched:
                rep = info["reply"].replace("{user}", message.author.mention).replace("{username}", message.author.display_name)
                try:
                    await message.reply(rep[:2000], mention_author=False)
                except discord.HTTPException:
                    pass
                break

    @commands.hybrid_command(name="arsetup", aliases=["autorespondersetup"])
    @commands.has_permissions(administrator=True)
    @commands.guild_only()
    async def arsetup(self, ctx):
        """(Admin) Mở menu cài đặt AutoResponder."""
        await ctx.send(embed=self.build_embed(ctx.guild), view=ARSetupView(self, ctx.author.id))


async def setup(bot):
    await bot.add_cog(AutoResponderCog(bot))

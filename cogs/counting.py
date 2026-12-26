import json
import os
import shutil

import discord
from discord import app_commands
from discord.ext import commands


COUNTING_FILE = "json/counting_data.json"


class CountingCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        cache = getattr(bot, "_counting_cache", None)
        if isinstance(cache, dict):
            self.guilds = cache
        else:
            self.guilds: dict[str, dict] = {}
            self._load()
            bot._counting_cache = self.guilds

    def cog_unload(self):
        self.bot._counting_cache = self.guilds
        self._save()

    def _load(self):
        if os.path.exists(COUNTING_FILE):
            try:
                with open(COUNTING_FILE, "r", encoding="utf-8") as f:
                    self.guilds = json.load(f)
            except Exception as e:
                print(f"[counting] loi tai {COUNTING_FILE}: {e}")

    def _save(self):
        try:
            if shutil.disk_usage(".").free < 65536:
                return
            tmp = COUNTING_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.guilds, f, indent=2, ensure_ascii=False)
            os.replace(tmp, COUNTING_FILE)
        except Exception:
            pass

    def _user_lang(self, user_id: int, guild_id: int | None) -> str:
        ul = getattr(self.bot, "_user_languages_cache", None)
        if isinstance(ul, dict) and str(user_id) in ul:
            return ul[str(user_id)]
        return "vi"

    @commands.command(name="setcounting", aliases=["counting_set"])
    @commands.has_permissions(manage_channels=True)
    @commands.guild_only()
    async def setcounting(self, ctx, channel: discord.TextChannel = None):
        """(Admin/Mod) Đặt kênh đếm số (Counting)"""
        ch = channel or ctx.channel
        gid = str(ctx.guild.id)
        rec = self.guilds.setdefault(gid, {"channel_id": ch.id, "count": 0, "last_user_id": None, "high_score": 0})
        rec["channel_id"] = ch.id
        self._save()
        await ctx.send(f"✅ Đã đặt kênh Counting là {ch.mention}. Số hiện tại: **{rec['count']}** (số tiếp theo: **{rec['count'] + 1}**).")

    @commands.command(name="counting", aliases=["counting_status"])
    @commands.guild_only()
    async def counting_status(self, ctx):
        """Xem trạng thái Counting hiện tại"""
        rec = self.guilds.get(str(ctx.guild.id))
        if not rec or not rec.get("channel_id"):
            return await ctx.send("⚠️ Server chưa cài kênh Counting. Dùng `t!setcounting #kênh` hoặc `/counting_set`.")
        await ctx.send(
            f"🔢 Kênh: <#{rec['channel_id']}>\n"
            f"• Số hiện tại: **{rec.get('count', 0)}** (tiếp theo: **{rec.get('count', 0) + 1}**)\n"
            f"• Kỷ lục cao nhất: **{rec.get('high_score', 0)}**"
        )

    @commands.command(name="resetcounting")
    @commands.has_permissions(manage_channels=True)
    @commands.guild_only()
    async def resetcounting(self, ctx):
        """(Admin/Mod) Đặt lại số Counting về 0"""
        rec = self.guilds.get(str(ctx.guild.id))
        if not rec:
            return await ctx.send("⚠️ Server chưa cài kênh Counting.")
        rec["count"] = 0
        rec["last_user_id"] = None
        self._save()
        await ctx.send("🔄 Đã reset Counting về **0** (số tiếp theo: **1**).")

    @app_commands.command(name="counting_set", description="Set the counting channel for this server")
    @app_commands.checks.has_permissions(manage_channels=True)
    async def slash_counting_set(self, interaction: discord.Interaction, channel: discord.TextChannel = None):
        ch = channel or interaction.channel
        gid = str(interaction.guild_id)
        rec = self.guilds.setdefault(gid, {"channel_id": ch.id, "count": 0, "last_user_id": None, "high_score": 0})
        rec["channel_id"] = ch.id
        self._save()
        await interaction.response.send_message(
            f"✅ Counting channel set to {ch.mention}. Current: **{rec['count']}** (next: **{rec['count'] + 1}**)."
        )

    @app_commands.command(name="counting_status", description="Check the current counting status and high score")
    async def slash_counting_status(self, interaction: discord.Interaction):
        rec = self.guilds.get(str(interaction.guild_id))
        if not rec or not rec.get("channel_id"):
            return await interaction.response.send_message("⚠️ No counting channel set yet. Use `/counting_set`.", ephemeral=True)
        await interaction.response.send_message(
            f"🔢 Channel: <#{rec['channel_id']}>\n"
            f"• Current: **{rec.get('count', 0)}** (next: **{rec.get('count', 0) + 1}**)\n"
            f"• High score: **{rec.get('high_score', 0)}**"
        )

    @app_commands.command(name="counting_reset", description="Reset the counting number back to 0")
    @app_commands.checks.has_permissions(manage_channels=True)
    async def slash_counting_reset(self, interaction: discord.Interaction):
        rec = self.guilds.get(str(interaction.guild_id))
        if not rec:
            return await interaction.response.send_message("⚠️ No counting channel configured.", ephemeral=True)
        rec["count"] = 0
        rec["last_user_id"] = None
        self._save()
        await interaction.response.send_message("🔄 Counting has been reset to **0** (next: **1**).")

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        rec = self.guilds.get(str(message.guild.id))
        if not rec or message.channel.id != rec.get("channel_id"):
            return

        text = message.content.strip()
        if not text.isdigit():
            return

        num = int(text)
        expected = rec.get("count", 0) + 1
        last_uid = rec.get("last_user_id")
        lang = self._user_lang(message.author.id, message.guild.id)

        if last_uid == message.author.id:
            rec["count"] = 0
            rec["last_user_id"] = None
            self._save()
            try:
                await message.add_reaction("❌")
            except Exception:
                pass
            if lang == "en":
                await message.channel.send(
                    f"❌ {message.author.mention} counted twice in a row! Counting reset to **0** (next: **1**)."
                )
            else:
                await message.channel.send(
                    f"❌ {message.author.mention} không được đếm 2 số liên tiếp! Đã reset về **0** (số tiếp theo: **1**)."
                )
            return

        if num != expected:
            rec["count"] = 0
            rec["last_user_id"] = None
            self._save()
            try:
                await message.add_reaction("❌")
            except Exception:
                pass
            if lang == "en":
                await message.channel.send(
                    f"❌ {message.author.mention} entered **{num}** instead of **{expected}**! Counting reset to **0** (next: **1**)."
                )
            else:
                await message.channel.send(
                    f"❌ {message.author.mention} đếm sai số (phải là **{expected}**)! Đã reset về **0** (số tiếp theo: **1**)."
                )
            return

        rec["count"] = num
        rec["last_user_id"] = message.author.id
        if num > rec.get("high_score", 0):
            rec["high_score"] = num
        self._save()
        try:
            await message.add_reaction("💯" if num % 100 == 0 else "✅")
        except Exception:
            pass


async def setup(bot):
    await bot.add_cog(CountingCog(bot))

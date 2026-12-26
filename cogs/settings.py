from __future__ import annotations

import json
import os
import shutil
import sys

import discord
from discord import app_commands
from discord.ext import commands

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.append(_ROOT)
import guild_settings  # noqa: E402


USER_LANG_FILE = "json/user_languages.json"


def _normalize_lang(lang: str) -> str | None:
    k = (lang or "").strip().lower()
    if k in ("vi", "vi-vn", "vn", "vietnamese", "tieng viet"):
        return "vi"
    if k in ("en", "en-us", "en-gb", "english", "tieng anh"):
        return "en"
    return None


class LanguageSelectView(discord.ui.View):
    def __init__(self, cog: "SettingsCog", target_user_id: int):
        super().__init__(timeout=60)
        self.cog = cog
        self.target_user_id = target_user_id

    async def _pick(self, interaction: discord.Interaction, lang: str):
        if interaction.user.id != self.target_user_id:
            return await interaction.response.send_message("❌ Chỉ người gọi lệnh mới được chọn.", ephemeral=True)
        self.cog.set_user_lang(interaction.user.id, lang)
        if lang == "en":
            await interaction.response.edit_message(
                content="✅ Đã lưu ngôn ngữ của bạn thành **English (`en`)**.",
                view=None,
            )
        else:
            await interaction.response.edit_message(
                content="✅ Ngôn ngữ riêng của bạn đã đặt thành **Tiếng Việt (`vi-vn`)**.",
                view=None,
            )

    @discord.ui.button(label="🇻🇳 Tiếng Việt (vi-vn)", style=discord.ButtonStyle.primary)
    async def btn_vi(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._pick(interaction, "vi")

    @discord.ui.button(label="🇺🇸 English (en)", style=discord.ButtonStyle.success)
    async def btn_en(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._pick(interaction, "en")


class SettingsCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        cache = getattr(bot, "_user_languages_cache", None)
        if isinstance(cache, dict):
            self.user_langs: dict[str, str] = cache
        else:
            self.user_langs: dict[str, str] = {}
            self._load_user_langs()
            bot._user_languages_cache = self.user_langs

    @property
    def store(self) -> guild_settings.GuildSettings:
        return self.bot.guild_settings

    def _load_user_langs(self):
        if os.path.exists(USER_LANG_FILE):
            try:
                with open(USER_LANG_FILE, "r", encoding="utf-8") as f:
                    self.user_langs = {str(k): str(v) for k, v in json.load(f).items()}
            except Exception:
                self.user_langs = {}

    def _save_user_langs(self):
        try:
            if shutil.disk_usage(".").free < 65536:
                return
            tmp = USER_LANG_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.user_langs, f, indent=2, ensure_ascii=False)
            os.replace(tmp, USER_LANG_FILE)
        except Exception:
            pass

    def set_user_lang(self, user_id: int, lang: str):
        self.user_langs[str(user_id)] = lang
        self.bot._user_languages_cache = self.user_langs
        self._save_user_langs()

    def get_user_lang(self, user_id: int, guild_id: int | None) -> str:
        if str(user_id) in self.user_langs:
            return self.user_langs[str(user_id)]
        return self.store.get_language(guild_id)

    async def cog_unload(self):
        self.bot._user_languages_cache = self.user_langs
        self._save_user_langs()
        self.bot._before_invoke = None

    @commands.command(name="settings", aliases=["caidat"])
    async def settings_cmd(self, ctx):
        """Xem cài đặt hiện tại của server và ngôn ngữ riêng của bạn"""
        gid = ctx.guild.id if ctx.guild else None
        prefix = self.store.get_prefix(gid)
        srv_lang = self.store.get_language(gid)
        usr_lang = self.get_user_lang(ctx.author.id, gid)
        embed = discord.Embed(title="⚙️ Cài Đặt", color=discord.Color.blurple())
        prefixes_str = ", ".join(f"`{p}`" for p in self.store.get_prefixes(gid))
        embed.add_field(name="Prefix server", value=prefixes_str, inline=True)
        embed.add_field(name="Ngôn ngữ server", value=guild_settings.VALID_LANGUAGES.get(srv_lang, srv_lang), inline=True)
        embed.add_field(name="Ngôn ngữ của bạn", value=guild_settings.VALID_LANGUAGES.get(usr_lang, usr_lang), inline=True)
        embed.set_footer(text=f"Dùng {prefix}setlanguage để đổi ngôn ngữ riêng của bạn.")
        await ctx.send(embed=embed)

    @commands.command(name="setprefix")
    @commands.has_permissions(administrator=True)
    @commands.guild_only()
    async def setprefix(self, ctx, prefix: str):
        """(Admin) Đổi prefix riêng cho server này. VD: setprefix !"""
        if not guild_settings.is_valid_prefix(prefix):
            return await ctx.send(
                f"❌ Prefix không hợp lệ (dài {guild_settings.MIN_PREFIX_LEN}-"
                f"{guild_settings.MAX_PREFIX_LEN} ký tự, không chứa khoảng trắng)."
            )
        self.store.set_prefix(ctx.guild.id, prefix)
        await ctx.send(f"✅ Đã đổi prefix của server thành `{prefix}`. VD: `{prefix}help`")

    @commands.command(name="addprefix", aliases=["them_prefix"])
    @commands.has_permissions(administrator=True)
    @commands.guild_only()
    async def addprefix(self, ctx, prefix: str):
        """(Admin) Thêm prefix mới cho server (hỗ trợ dùng nhiều prefix cùng lúc). VD: addprefix $"""
        if not guild_settings.is_valid_prefix(prefix):
            return await ctx.send(
                f"❌ Prefix không hợp lệ (dài {guild_settings.MIN_PREFIX_LEN}-"
                f"{guild_settings.MAX_PREFIX_LEN} ký tự, không chứa khoảng trắng)."
            )
        plist = self.store.add_prefix(ctx.guild.id, prefix)
        await ctx.send("✅ Danh sách prefix hiện tại của server: " + ", ".join(f"`{p}`" for p in plist))

    @commands.command(name="removeprefix", aliases=["delprefix", "xoaprefix"])
    @commands.has_permissions(administrator=True)
    @commands.guild_only()
    async def removeprefix(self, ctx, prefix: str):
        """(Admin) Xóa bớt một prefix của server (luôn giữ lại ít nhất 1 prefix)."""
        ok, plist = self.store.remove_prefix(ctx.guild.id, prefix)
        if not ok:
            return await ctx.send("❌ Không thể xóa (prefix không tồn tại hoặc đây là prefix duy nhất còn lại).")
        await ctx.send("✅ Đã xóa. Prefix còn lại: " + ", ".join(f"`{p}`" for p in plist))

    @commands.command(name="prefixes", aliases=["prefixlist"])
    async def prefixes_cmd(self, ctx):
        """Xem tất cả prefix đang hoạt động ở server này."""
        gid = ctx.guild.id if ctx.guild else None
        plist = self.store.get_prefixes(gid)
        await ctx.send("🔖 Prefix đang dùng: " + ", ".join(f"`{p}`" for p in plist))

    @commands.command(name="setlanguage", aliases=["setlang"])
    async def setlanguage(self, ctx, lang: str = None):
        """Chọn ngôn ngữ riêng cho bạn (`vi-vn` hoặc `en`)."""
        if not lang:
            return await ctx.send(
                "🌐 Chọn ngôn ngữ riêng cho bạn (`vi-vn` hoặc `en`) / Choose your language:",
                view=LanguageSelectView(self, ctx.author.id),
            )
        norm = _normalize_lang(lang)
        if not norm:
            return await ctx.send("❌ Chỉ hỗ trợ `vi-vn` hoặc `en`. VD: `t!setlanguage en` hoặc `t!setlanguage vi-vn`")
        self.set_user_lang(ctx.author.id, norm)
        if norm == "en":
            await ctx.send("✅ Your personal bot language is set to **English (`en`)**.")
        else:
            await ctx.send("✅ Ngôn ngữ riêng của bạn đã đặt thành **Tiếng Việt (`vi-vn`)**.")

    @app_commands.command(name="setlanguage", description="Set your personal bot language (vi-vn or en)")
    @app_commands.choices(lang=[
        app_commands.Choice(name="Tiếng Việt (vi-vn)", value="vi"),
        app_commands.Choice(name="English (en)", value="en"),
    ])
    async def slash_setlanguage(self, interaction: discord.Interaction, lang: app_commands.Choice[str]):
        self.set_user_lang(interaction.user.id, lang.value)
        if lang.value == "en":
            await interaction.response.send_message("✅ Your personal bot language is set to **English (`en`)**.", ephemeral=True)
        else:
            await interaction.response.send_message("✅ Ngôn ngữ riêng của bạn đã đặt thành **Tiếng Việt (`vi-vn`)**.", ephemeral=True)

    @commands.command(name="resetsettings")
    @commands.has_permissions(administrator=True)
    @commands.guild_only()
    async def resetsettings(self, ctx):
        """(Admin) Đưa prefix/ngôn ngữ về mặc định ban đầu"""
        changed = self.store.reset(ctx.guild.id)
        if changed:
            await ctx.send(
                f"✅ Đã đưa cài đặt về mặc định (prefix `{guild_settings.DEFAULT_PREFIX}`, "
                f"ngôn ngữ {guild_settings.VALID_LANGUAGES[guild_settings.DEFAULT_LANGUAGE]})."
            )
        else:
            await ctx.send("Server này chưa đổi gì, không có gì để đặt lại.")


async def setup(bot):
    await bot.add_cog(SettingsCog(bot))

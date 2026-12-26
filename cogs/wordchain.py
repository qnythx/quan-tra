from __future__ import annotations

import json
import os
import re
import shutil
from urllib.parse import quote

import aiohttp
import discord
from discord.ext import commands

WORDCHAIN_FILE = "json/wordchain_data.json"

VI_VOWELS = "aàáảãạăằắẳẵặâầấẩẫậeèéẻẽẹêềếểễệiìíỉĩịoòóỏõọôồốổỗộơờớởỡợuùúủũụưừứửữựyỳýỷỹỵ"
VI_SYLLABLE_RE = re.compile(
    rf"^(?:ngh|ng|nh|ch|gh|gi|kh|ph|qu|th|tr|[bcdđghklmnprstvx])?[{VI_VOWELS}]{{1,3}}(?:ch|ng|nh|[cmnpt])?$"
)
EN_WORD_RE = re.compile(r"^[a-z]{2,25}$")


class WordChainSetupView(discord.ui.View):
    def __init__(self, cog: "WordChainCog", author_id: int, current_lang: str = "vi"):
        super().__init__(timeout=240)
        self.cog = cog
        self.author_id = author_id
        for opt in self.sel_lang.options:
            opt.default = (opt.value == current_lang)

    async def _guard(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id and not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("❌ Chỉ Admin mới được chỉnh cài đặt Nối Từ.", ephemeral=True)
            return False
        return True

    @discord.ui.select(
        cls=discord.ui.ChannelSelect,
        channel_types=[discord.ChannelType.text],
        placeholder="🔤 Chọn kênh chơi Nối Từ...",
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
        placeholder="🌐 Chọn ngôn ngữ từ vựng...",
        min_values=1,
        max_values=1,
        options=[
            discord.SelectOption(
                label="Tiếng Việt",
                value="vi",
                emoji="🇻🇳",
                description="Chỉ xác nhận từ tiếng Việt hợp lệ",
            ),
            discord.SelectOption(
                label="Tiếng Anh",
                value="en",
                emoji="🇬🇧",
                description="Chỉ xác nhận từ tiếng Anh hợp lệ (1 từ)",
            ),
        ],
        row=1,
    )
    async def sel_lang(self, interaction: discord.Interaction, select: discord.ui.Select):
        if not await self._guard(interaction):
            return
        g = self.cog.get_guild(interaction.guild_id)
        lang = select.values[0]
        g["lang"] = lang
        for opt in select.options:
            opt.default = (opt.value == lang)
        self.cog.save()
        await interaction.response.edit_message(embed=self.cog.build_setup_embed(interaction.guild), view=self)

    @discord.ui.button(label="Bật / Tắt Nối Từ", emoji="🔘", style=discord.ButtonStyle.success, row=2)
    async def btn_toggle(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        g = self.cog.get_guild(interaction.guild_id)
        g["enabled"] = not g["enabled"]
        self.cog.save()
        await interaction.response.edit_message(embed=self.cog.build_setup_embed(interaction.guild), view=self)

    @discord.ui.button(label="Reset Ván Hiện Tại", emoji="🔄", style=discord.ButtonStyle.secondary, row=2)
    async def btn_reset_round(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        self.cog.reset_round(interaction.guild_id)
        await interaction.response.edit_message(embed=self.cog.build_setup_embed(interaction.guild), view=self)
        await interaction.followup.send("🔄 Đã reset ván nối từ hiện tại.", ephemeral=True)

    @discord.ui.button(label="Reset Cả BXH", emoji="🗑️", style=discord.ButtonStyle.danger, row=2)
    async def btn_reset_all(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        self.cog.reset_all(interaction.guild_id)
        await interaction.response.edit_message(embed=self.cog.build_setup_embed(interaction.guild), view=self)
        await interaction.followup.send("🗑️ Đã reset toàn bộ ván và bảng xếp hạng Nối Từ.", ephemeral=True)


class WordChainCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self._http: aiohttp.ClientSession | None = None
        self._vi_cache: dict[str, bool] = {}
        self._en_cache: dict[str, bool] = {}
        cache = getattr(bot, "_wordchain_cache", None)
        if isinstance(cache, dict):
            self.data: dict[str, dict] = cache
        else:
            self.data: dict[str, dict] = {}
            self.load()
            bot._wordchain_cache = self.data

    async def cog_load(self):
        self._http = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=4))

    def load(self):
        if os.path.exists(WORDCHAIN_FILE):
            try:
                with open(WORDCHAIN_FILE, "r", encoding="utf-8") as f:
                    d = json.load(f)
                if isinstance(d, dict):
                    self.data = d
            except Exception:
                self.data = {}

    def save(self):
        try:
            if shutil.disk_usage(".").free < 65536:
                return
            self.bot._wordchain_cache = self.data
            tmp = WORDCHAIN_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
            os.replace(tmp, WORDCHAIN_FILE)
        except Exception:
            pass

    async def cog_unload(self):
        self.save()
        if self._http and not self._http.closed:
            await self._http.close()

    def get_guild(self, guild_id: int) -> dict:
        gid = str(guild_id)
        if gid not in self.data:
            self.data[gid] = {
                "enabled": True,
                "channel_id": None,
                "lang": "vi",
                "last_word": None,
                "last_user": None,
                "used": [],
                "scores": {},
            }
        elif "lang" not in self.data[gid]:
            self.data[gid]["lang"] = "vi"
        return self.data[gid]

    def reset_round(self, guild_id: int):
        g = self.get_guild(guild_id)
        g["last_word"] = None
        g["last_user"] = None
        g["used"] = []
        self.save()

    def reset_all(self, guild_id: int):
        g = self.get_guild(guild_id)
        g["last_word"] = None
        g["last_user"] = None
        g["used"] = []
        g["scores"] = {}
        self.save()

    def build_setup_embed(self, guild: discord.Guild) -> discord.Embed:
        g = self.get_guild(guild.id)
        ch = guild.get_channel(g["channel_id"]) if g.get("channel_id") else None
        lang = g.get("lang", "vi")
        lang_label = "🇻🇳 Tiếng Việt" if lang == "vi" else "🇬🇧 Tiếng Anh"
        embed = discord.Embed(
            title="🔤 Menu Setup Game Nối Từ",
            description="Người chơi nối từ tiếp theo bắt đầu bằng **tiếng cuối** (nếu nhiều tiếng) hoặc **chữ cái cuối** (nếu 1 tiếng) của từ trước.",
            color=discord.Color.teal(),
        )
        embed.add_field(name="Trạng thái", value="✅ Đang bật" if g["enabled"] else "❌ Đang tắt", inline=True)
        embed.add_field(name="Kênh chơi", value=ch.mention if ch else "`Chưa chọn`", inline=True)
        embed.add_field(name="Ngôn ngữ", value=lang_label, inline=True)
        embed.add_field(name="Từ hiện tại", value=f"`{g['last_word']}`" if g.get("last_word") else "`Chưa bắt đầu`", inline=True)
        embed.set_footer(text="Xem BXH: t!noitu_bxh | Reset nhanh: t!resetnoitu")
        return embed

    @staticmethod
    def _is_vi_structure(txt: str) -> bool:
        parts = txt.split()
        if not (1 <= len(parts) <= 4):
            return False
        return all(bool(VI_SYLLABLE_RE.match(p)) for p in parts)

    async def _check_vi_wiktionary(self, word: str) -> bool | None:
        if word in self._vi_cache:
            return self._vi_cache[word]
        if not self._http or self._http.closed:
            return None
        url = f"https://vi.wiktionary.org/w/api.php?action=parse&page={quote(word)}&prop=sections&format=json"
        try:
            async with self._http.get(url) as resp:
                if resp.status != 200:
                    return None
                data = await resp.json()
            if "error" in data:
                self._vi_cache[word] = False
                return False
            sections = data.get("parse", {}).get("sections", [])
            has_vi = any("tiếng việt" in (s.get("line") or "").lower() for s in sections)
            self._vi_cache[word] = has_vi
            return has_vi
        except Exception:
            return None

    async def _is_valid_vi(self, txt: str) -> bool:
        if not self._is_vi_structure(txt):
            return False
        if txt in self._vi_cache:
            return self._vi_cache[txt]
        whole = await self._check_vi_wiktionary(txt)
        if whole is True:
            return True
        parts = txt.split()
        if len(parts) == 1:
            return whole is not False
        # Với cụm 2-4 tiếng: kiểm tra từng tiếng có phải tiếng Việt trên Wiktionary không
        results = []
        for p in parts:
            res = await self._check_vi_wiktionary(p)
            if res is False:
                self._vi_cache[txt] = False
                return False
            results.append(res)
        if all(r is True for r in results):
            self._vi_cache[txt] = True
        return True

    async def _is_valid_en(self, txt: str) -> bool:
        if not EN_WORD_RE.match(txt):
            return False
        if txt in self._en_cache:
            return self._en_cache[txt]
        if not self._http or self._http.closed:
            return True
        url = f"https://api.dictionaryapi.dev/api/v2/entries/en/{quote(txt)}"
        try:
            async with self._http.get(url) as resp:
                if resp.status == 200:
                    self._en_cache[txt] = True
                    return True
                if resp.status == 404:
                    self._en_cache[txt] = False
                    return False
        except Exception:
            pass
        return True

    @staticmethod
    def _match_next(prev_word: str, new_word: str, lang: str = "vi") -> bool:
        if lang == "en":
            return prev_word[-1] == new_word[0]
        p_parts = prev_word.split()
        n_parts = new_word.split()
        if len(p_parts) >= 2 and len(n_parts) >= 2:
            return p_parts[-1] == n_parts[0]
        return prev_word[-1] == new_word[0]

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        g = self.get_guild(message.guild.id)
        if not g.get("enabled") or message.channel.id != g.get("channel_id"):
            return

        txt = " ".join(message.content.strip().lower().split())
        if not txt or len(txt) > 40 or txt.startswith(("t!", "/", "!", ".", "$")):
            return

        lang = g.get("lang", "vi")

        if g.get("last_user") == message.author.id:
            try:
                await message.add_reaction("❌")
                await message.reply("⏳ Bạn vừa nối rồi, nhường người khác nối tiếp nhé!", delete_after=4)
            except discord.HTTPException:
                pass
            return

        if txt in g.get("used", []):
            try:
                await message.add_reaction("❌")
                await message.reply("🔁 Từ này đã được dùng trong ván rồi!", delete_after=4)
            except discord.HTTPException:
                pass
            return

        last_w = g.get("last_word")
        if last_w and not self._match_next(last_w, txt, lang):
            try:
                await message.add_reaction("❌")
            except discord.HTTPException:
                pass
            return

        if lang == "en":
            valid = await self._is_valid_en(txt)
            err_msg = "❌ Chỉ chấp nhận từ **tiếng Anh** hợp lệ (1 từ, không dấu)!"
        else:
            valid = await self._is_valid_vi(txt)
            err_msg = "❌ Chỉ chấp nhận từ **tiếng Việt** hợp lệ!"

        if not valid:
            try:
                await message.add_reaction("❌")
                await message.reply(err_msg, delete_after=4)
            except discord.HTTPException:
                pass
            return

        g["last_word"] = txt
        g["last_user"] = message.author.id
        used = g.setdefault("used", [])
        used.append(txt)
        if len(used) > 500:
            g["used"] = used[-300:]
        scores = g.setdefault("scores", {})
        uid = str(message.author.id)
        scores[uid] = int(scores.get(uid, 0)) + 1
        self.save()
        try:
            await message.add_reaction("✅")
        except discord.HTTPException:
            pass

    @commands.hybrid_command(name="noitusetup", aliases=["wordchainsetup"])
    @commands.has_permissions(administrator=True)
    @commands.guild_only()
    async def noitusetup(self, ctx):
        """(Admin) Mở menu cài đặt game Nối Từ."""
        g = self.get_guild(ctx.guild.id)
        await ctx.send(
            embed=self.build_setup_embed(ctx.guild),
            view=WordChainSetupView(self, ctx.author.id, g.get("lang", "vi")),
        )

    @commands.hybrid_command(name="noitu_bxh", aliases=["topnoitu", "bxhnoitu"])
    @commands.guild_only()
    async def noitu_bxh(self, ctx):
        """Xem bảng xếp hạng Nối Từ của server."""
        g = self.get_guild(ctx.guild.id)
        scores = g.get("scores", {})
        if not scores:
            return await ctx.send("🏆 Chưa có ai ghi điểm Nối Từ trong server này.")
        top = sorted(scores.items(), key=lambda x: x[1], reverse=True)[:10]
        lines = [f"`#{i}` <@{uid}> — **{pts} từ**" for i, (uid, pts) in enumerate(top, start=1)]
        embed = discord.Embed(title="🏆 Bảng Xếp Hạng Nối Từ", description="\n".join(lines), color=discord.Color.gold())
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="resetnoitu")
    @commands.has_permissions(administrator=True)
    @commands.guild_only()
    async def resetnoitu(self, ctx, scope: str = "round"):
        """(Admin) Reset ván nối từ (`t!resetnoitu`) hoặc reset cả BXH (`t!resetnoitu all`)."""
        if scope.lower() in ("all", "bxh", "full"):
            self.reset_all(ctx.guild.id)
            await ctx.send("🗑️ Đã reset toàn bộ ván chơi và bảng xếp hạng Nối Từ.")
        else:
            self.reset_round(ctx.guild.id)
            await ctx.send("🔄 Đã reset ván Nối Từ hiện tại, giữ nguyên BXH.")


async def setup(bot):
    await bot.add_cog(WordChainCog(bot))

from __future__ import annotations

import json
import os
import random
import re
import shutil
import string
import time

import discord
from discord.ext import commands

GIFTCODE_FILE = "json/giftcodes.json"


def _parse_duration(raw: str) -> float | None:
    s = (raw or "").strip().lower()
    if not s or s in ("0", "vinh vien", "vĩnh viễn", "forever", "perm", "none", "khong"):
        return None
    m = re.fullmatch(r"(\d+)\s*(s|sec|giay|m|min|phut|h|hour|gio|d|day|ngay|w|week|tuan|mo|month|thang|y|year|nam)", s)
    if not m:
        return -1.0
    val = int(m.group(1))
    u = m.group(2)
    mult = {
        "s": 1, "sec": 1, "giay": 1,
        "m": 60, "min": 60, "phut": 60,
        "h": 3600, "hour": 3600, "gio": 3600,
        "d": 86400, "day": 86400, "ngay": 86400,
        "w": 604800, "week": 604800, "tuan": 604800,
        "mo": 2592000, "month": 2592000, "thang": 2592000,
        "y": 31536000, "year": 31536000, "nam": 31536000,
    }[u]
    return val * mult


class CreateGiftcodeModal(discord.ui.Modal, title="Tạo Giftcode Mới"):
    code_input = discord.ui.TextInput(label="Mã code (bỏ trống để tự random)", required=False, max_length=32, placeholder="VD: QUANTRA2026")
    reward_input = discord.ui.TextInput(label="Số xu (qtcoin) thưởng", max_length=12, placeholder="VD: 5000")
    uses_input = discord.ui.TextInput(label="Số lượt nhập tối đa (0 = không giới hạn)", max_length=6, default="10")
    duration_input = discord.ui.TextInput(label="Thời hạn (VD: 10m, 2h, 3d, vĩnh viễn)", max_length=20, default="1d")

    def __init__(self, cog: "GiftcodeCog"):
        super().__init__()
        self.cog = cog

    async def on_submit(self, interaction: discord.Interaction):
        code = (self.code_input.value or "").strip().upper()
        if not code:
            code = "QT-" + "".join(random.choices(string.ascii_uppercase + string.digits, k=6))
        try:
            reward = int(self.reward_input.value.strip())
            if reward <= 0:
                raise ValueError
        except ValueError:
            return await interaction.response.send_message("❌ Số xu thưởng phải là số nguyên dương.", ephemeral=True)

        try:
            max_uses = max(0, int(self.uses_input.value.strip()))
        except ValueError:
            return await interaction.response.send_message("❌ Số lượt nhập không hợp lệ.", ephemeral=True)

        dur = _parse_duration(self.duration_input.value)
        if dur == -1.0:
            return await interaction.response.send_message("❌ Thời hạn không hợp lệ (VD: `30m`, `2h`, `7d`, `vĩnh viễn`).", ephemeral=True)

        expires_at = (time.time() + dur) if dur else None
        self.cog.codes[code] = {
            "reward": reward,
            "max_uses": max_uses,
            "used_by": [],
            "expires_at": expires_at,
            "creator_id": interaction.user.id,
            "created_at": time.time(),
        }
        self.cog.save()
        exp_txt = f"<t:{int(expires_at)}:R>" if expires_at else "Vĩnh viễn"
        uses_txt = f"{max_uses} lượt" if max_uses > 0 else "Không giới hạn"
        await interaction.response.edit_message(embed=self.cog.build_menu_embed(), view=GiftcodeMenuView(self.cog, interaction.user.id))
        await interaction.followup.send(
            f"✅ Đã tạo giftcode **`{code}`** — Thưởng: **{reward:,} xu** | Lượt: **{uses_txt}** | Hết hạn: {exp_txt}",
            ephemeral=True,
        )


class DeleteGiftcodeModal(discord.ui.Modal, title="Xóa Giftcode"):
    code_input = discord.ui.TextInput(label="Nhập mã Giftcode cần xóa", max_length=32)

    def __init__(self, cog: "GiftcodeCog"):
        super().__init__()
        self.cog = cog

    async def on_submit(self, interaction: discord.Interaction):
        code = self.code_input.value.strip().upper()
        if code not in self.cog.codes:
            return await interaction.response.send_message(f"❌ Không tìm thấy mã `{code}`.", ephemeral=True)
        self.cog.codes.pop(code, None)
        self.cog.save()
        await interaction.response.edit_message(embed=self.cog.build_menu_embed(), view=GiftcodeMenuView(self.cog, interaction.user.id))


class GiftcodeMenuView(discord.ui.View):
    def __init__(self, cog: "GiftcodeCog", author_id: int):
        super().__init__(timeout=180)
        self.cog = cog
        self.author_id = author_id

    async def _guard(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id and not self.cog._is_admin(interaction.user):
            await interaction.response.send_message("❌ Bạn không có quyền dùng menu này.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Tạo Giftcode Mới", emoji="🎁", style=discord.ButtonStyle.success)
    async def btn_create(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        await interaction.response.send_modal(CreateGiftcodeModal(self.cog))

    @discord.ui.button(label="Xóa Mã", emoji="🗑️", style=discord.ButtonStyle.danger)
    async def btn_delete(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        await interaction.response.send_modal(DeleteGiftcodeModal(self.cog))

    @discord.ui.button(label="Dọn Mã Hết Hạn", emoji="🧹", style=discord.ButtonStyle.secondary)
    async def btn_cleanup(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        removed = self.cog.cleanup_expired()
        await interaction.response.edit_message(embed=self.cog.build_menu_embed(), view=self)
        await interaction.followup.send(f"🧹 Đã dọn **{removed}** giftcode hết hạn/hết lượt.", ephemeral=True)


class GiftcodeCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        cache = getattr(bot, "_giftcodes_cache", None)
        if isinstance(cache, dict):
            self.codes: dict[str, dict] = cache
        else:
            self.codes: dict[str, dict] = {}
            self.load()
            bot._giftcodes_cache = self.codes

    def _is_admin(self, member: discord.Member) -> bool:
        if self.bot.owner_id and member.id == self.bot.owner_id:
            return True
        if self.bot.owner_ids and member.id in self.bot.owner_ids:
            return True
        return isinstance(member, discord.Member) and member.guild_permissions.administrator

    def load(self):
        if os.path.exists(GIFTCODE_FILE):
            try:
                with open(GIFTCODE_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    self.codes = data
            except Exception:
                self.codes = {}

    def save(self):
        try:
            if shutil.disk_usage(".").free < 65536:
                return
            self.bot._giftcodes_cache = self.codes
            tmp = GIFTCODE_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.codes, f, indent=2, ensure_ascii=False)
            os.replace(tmp, GIFTCODE_FILE)
        except Exception:
            pass

    async def cog_unload(self):
        self.save()

    def cleanup_expired(self) -> int:
        now = time.time()
        to_del = []
        for k, v in self.codes.items():
            exp = v.get("expires_at")
            mx = int(v.get("max_uses", 0))
            used = len(v.get("used_by", []))
            if (exp and now >= exp) or (mx > 0 and used >= mx):
                to_del.append(k)
        for k in to_del:
            self.codes.pop(k, None)
        if to_del:
            self.save()
        return len(to_del)

    def build_menu_embed(self) -> discord.Embed:
        now = time.time()
        embed = discord.Embed(
            title="🎁 Quản Lý Giftcode — Quán Trà",
            description="Nhấn nút bên dưới để tạo mã mới, xóa mã hoặc dọn các mã đã hết hạn.",
            color=discord.Color.gold(),
        )
        lines = []
        for code, info in list(self.codes.items())[:15]:
            exp = info.get("expires_at")
            mx = int(info.get("max_uses", 0))
            used = len(info.get("used_by", []))
            status = "✅"
            if exp and now >= exp:
                status = "⌛ Hết hạn"
            elif mx > 0 and used >= mx:
                status = "🚫 Hết lượt"
            uses_s = f"{used}/{mx}" if mx > 0 else f"{used}/∞"
            exp_s = f"<t:{int(exp)}:R>" if exp else "Vĩnh viễn"
            lines.append(f"{status} `{code}` — **{info['reward']:,} xu** • Lượt: `{uses_s}` • Hạn: {exp_s}")
        embed.add_field(
            name=f"Danh sách mã ({len(self.codes)})",
            value="\n".join(lines) if lines else "Chưa có giftcode nào.",
            inline=False,
        )
        embed.set_footer(text="Người chơi dùng lệnh t!giftcode <mã> để nhận thưởng.")
        return embed

    @commands.hybrid_command(name="creategiftcode", aliases=["taogiftcode", "giftmenu"])
    async def creategiftcode(self, ctx):
        """(Admin/Owner) Mở menu tạo và quản lý Giftcode."""
        if not self._is_admin(ctx.author):
            return await ctx.send("❌ Chỉ Admin hoặc Owner mới được tạo Giftcode.")
        await ctx.send(embed=self.build_menu_embed(), view=GiftcodeMenuView(self, ctx.author.id))

    @commands.hybrid_command(name="giftcode", aliases=["redeem", "nhapcode"])
    async def giftcode(self, ctx, code: str = None):
        """Nhập Giftcode để nhận thưởng xu."""
        if not code:
            return await ctx.send(f"🎁 Nhập mã theo cú pháp: `{ctx.prefix}giftcode <mã>`")
        key = code.strip().upper()
        info = self.codes.get(key)
        if not info:
            return await ctx.send("❌ Mã Giftcode không tồn tại hoặc đã bị xóa.")
        exp = info.get("expires_at")
        if exp and time.time() >= exp:
            return await ctx.send("⌛ Mã Giftcode này đã hết hạn sử dụng!")
        used_by = info.setdefault("used_by", [])
        if ctx.author.id in used_by:
            return await ctx.send("❌ Bạn đã nhập mã Giftcode này rồi!")
        mx = int(info.get("max_uses", 0))
        if mx > 0 and len(used_by) >= mx:
            return await ctx.send("🚫 Mã Giftcode này đã hết lượt nhập!")

        reward = int(info.get("reward", 0))
        used_by.append(ctx.author.id)
        self.save()

        self.bot.economy[ctx.author.id] = self.bot.economy.get(ctx.author.id, 0) + reward
        if hasattr(self.bot, "save_data"):
            self.bot.save_data()

        await ctx.send(f"🎉 Chúc mừng {ctx.author.mention}! Bạn đã nhận **{reward:,} qtcoin** từ giftcode `{key}`!")


async def setup(bot):
    await bot.add_cog(GiftcodeCog(bot))

from __future__ import annotations

import json
import os
import re
import shutil
import time

import discord
import env_loader
from discord.ext import commands

BOT_ADMIN_FILE = "json/bot_admin_data.json"


def parse_time_limit(raw: str) -> tuple[float | None, str] | None:
    s = (raw or "").strip().lower()
    if s in ("perm", "permanent", "forever", "vinhvien", "vinh vien", "vĩnh viễn", "vv", "inf"):
        return None, "Vĩnh viễn"
    m = re.fullmatch(r"(\d+)\s*(s|sec|giay|m|min|phut|h|hour|gio|d|day|ngay|w|week|tuan|mo|month|thang|y|year|nam)", s)
    if not m:
        return None
    val = int(m.group(1))
    u = m.group(2)
    units = {
        "s": (1, "giây"), "sec": (1, "giây"), "giay": (1, "giây"),
        "m": (60, "phút"), "min": (60, "phút"), "phut": (60, "phút"),
        "h": (3600, "giờ"), "hour": (3600, "giờ"), "gio": (3600, "giờ"),
        "d": (86400, "ngày"), "day": (86400, "ngày"), "ngay": (86400, "ngày"),
        "w": (604800, "tuần"), "week": (604800, "tuần"), "tuan": (604800, "tuần"),
        "mo": (2592000, "tháng"), "month": (2592000, "tháng"), "thang": (2592000, "tháng"),
        "y": (31536000, "năm"), "year": (31536000, "năm"), "nam": (31536000, "năm"),
    }
    mult, label = units[u]
    return val * mult, f"{val} {label}"


class PremiumSetModal(discord.ui.Modal, title="Cấp / Gia Hạn Premium"):
    user_input = discord.ui.TextInput(label="User ID", max_length=25, placeholder="VD: 1278867909229285448")
    dur_input = discord.ui.TextInput(label="Thời hạn (VD: 30d, 1month, 1year, vĩnh viễn)", max_length=25, default="30d")
    tier_input = discord.ui.TextInput(label="Gói / Ghi chú", max_length=30, default="VIP")

    def __init__(self, cog: "BotAdminCog"):
        super().__init__()
        self.cog = cog

    async def on_submit(self, interaction: discord.Interaction):
        try:
            uid = int(self.user_input.value.strip().strip("<@!>"))
        except ValueError:
            return await interaction.response.send_message("❌ User ID không hợp lệ.", ephemeral=True)
        parsed = parse_time_limit(self.dur_input.value)
        if parsed is None:
            return await interaction.response.send_message("❌ Thời hạn không hợp lệ.", ephemeral=True)
        secs, label = parsed
        exp = (time.time() + secs) if secs else None
        self.cog.premium[str(uid)] = {
            "expires_at": exp,
            "tier": self.tier_input.value.strip() or "VIP",
            "added_by": interaction.user.id,
        }
        self.cog.save()
        await interaction.response.edit_message(embed=self.cog.build_premium_embed(), view=PremiumMenuView(self.cog))


class PremiumRemoveModal(discord.ui.Modal, title="Gỡ Premium Người Dùng"):
    user_input = discord.ui.TextInput(label="User ID cần gỡ", max_length=25)

    def __init__(self, cog: "BotAdminCog"):
        super().__init__()
        self.cog = cog

    async def on_submit(self, interaction: discord.Interaction):
        uid = self.user_input.value.strip().strip("<@!>")
        if uid not in self.cog.premium:
            return await interaction.response.send_message("❌ User này chưa có Premium.", ephemeral=True)
        self.cog.premium.pop(uid, None)
        self.cog.save()
        await interaction.response.edit_message(embed=self.cog.build_premium_embed(), view=PremiumMenuView(self.cog))


class PremiumMenuView(discord.ui.View):
    def __init__(self, cog: "BotAdminCog"):
        super().__init__(timeout=180)
        self.cog = cog

    async def _guard(self, interaction: discord.Interaction) -> bool:
        if not self.cog._is_owner(interaction.user.id):
            await interaction.response.send_message("❌ Chỉ **Owner Bot** mới được dùng menu Premium.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Thêm / Set Premium", emoji="👑", style=discord.ButtonStyle.success)
    async def btn_add(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        await interaction.response.send_modal(PremiumSetModal(self.cog))

    @discord.ui.button(label="Gỡ Premium", emoji="🗑️", style=discord.ButtonStyle.danger)
    async def btn_del(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._guard(interaction):
            return
        await interaction.response.send_modal(PremiumRemoveModal(self.cog))


class BotAdminCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        cache = getattr(bot, "_bot_admin_cache", None)
        if isinstance(cache, dict):
            self.data = cache
        else:
            self.data = {"premium": {}, "bans": {}}
            self.load()
            bot._bot_admin_cache = self.data
        self.premium: dict[str, dict] = self.data.setdefault("premium", {})
        self.bans: dict[str, dict] = self.data.setdefault("bans", {})

    def _is_owner(self, user_id: int) -> bool:
        return (self.bot.owner_id == user_id) or (self.bot.owner_ids is not None and user_id in self.bot.owner_ids)

    def load(self):
        if os.path.exists(BOT_ADMIN_FILE):
            try:
                with open(BOT_ADMIN_FILE, "r", encoding="utf-8") as f:
                    d = json.load(f)
                if isinstance(d, dict):
                    self.data = d
            except Exception:
                pass

    def save(self):
        try:
            if shutil.disk_usage(".").free < 65536:
                return
            self.bot._bot_admin_cache = self.data
            tmp = BOT_ADMIN_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
            os.replace(tmp, BOT_ADMIN_FILE)
        except Exception:
            pass

    def is_banned(self, user_id: int) -> bool:
        if self._is_owner(user_id):
            return False
        info = self.bans.get(str(user_id))
        if not info:
            return False
        exp = info.get("expires_at")
        if exp and time.time() >= float(exp):
            self.bans.pop(str(user_id), None)
            self.save()
            return False
        return True

    def is_premium(self, user_id: int) -> bool:
        info = self.premium.get(str(user_id))
        if not info:
            return False
        exp = info.get("expires_at")
        if exp and time.time() >= float(exp):
            self.premium.pop(str(user_id), None)
            self.save()
            return False
        return True

    async def _global_ban_check(self, ctx: commands.Context) -> bool:
        return not self.is_banned(ctx.author.id)

    async def cog_load(self):
        self.bot.add_check(self._global_ban_check)

    async def cog_unload(self):
        self.bot.remove_check(self._global_ban_check)
        self.save()

    def build_premium_embed(self) -> discord.Embed:
        now = time.time()
        embed = discord.Embed(
            title="👑 Quản Lý Bot Premium",
            description="Menu quản lý Premium. Quyền lợi: **x2 xu `t!work`**, **Huy hiệu `★ PREMIUM VIP` trên `t!profile`**, **Dùng lệnh nhạc `t!24/7`**.",
            color=discord.Color.gold(),
        )
        lines = []
        for uid, info in list(self.premium.items())[:20]:
            exp = info.get("expires_at")
            if exp and now >= exp:
                continue
            exp_s = f"<t:{int(exp)}:R>" if exp else "Vĩnh viễn"
            lines.append(f"• <@{uid}> (`{uid}`) — **{info.get('tier', 'VIP')}** • Hạn: {exp_s}")
        embed.add_field(name=f"Danh sách Premium ({len(lines)})", value="\n".join(lines) if lines else "Chưa có ai.", inline=False)
        embed.set_footer(text="Lệnh nhanh: t!premium set @user <thời_hạn> | t!premiuminfo")
        return embed

    @commands.group(name="premium", invoke_without_command=True)
    async def premium_group(self, ctx):
        """(Owner) Mở menu quản lý Premium."""
        if not self._is_owner(ctx.author.id):
            return await ctx.send("❌ Chỉ **Owner Bot** mới được dùng menu quản lý Premium.")
        await ctx.send(embed=self.build_premium_embed(), view=PremiumMenuView(self))

    @premium_group.command(name="set")
    async def premium_set(self, ctx, user: discord.User, duration: str = "30d", *, tier: str = "VIP"):
        """(Owner) Cấp Premium cho người dùng. VD: t!premium set @user 30d"""
        if not self._is_owner(ctx.author.id):
            return
        parsed = parse_time_limit(duration)
        if parsed is None:
            return await ctx.send("❌ Thời hạn không hợp lệ (VD: `1d`, `7d`, `1month`, `1year`, `vĩnh viễn`).")
        secs, label = parsed
        exp = (time.time() + secs) if secs else None
        self.premium[str(user.id)] = {"expires_at": exp, "tier": tier, "added_by": ctx.author.id}
        self.save()
        exp_s = f"<t:{int(exp)}:F>" if exp else "Vĩnh viễn"
        await ctx.send(f"👑 Đã cấp Premium **{tier}** cho {user.mention} (**{label}**, hết hạn: {exp_s}).")

    @premium_group.command(name="remove", aliases=["del", "rm"])
    async def premium_remove(self, ctx, user: discord.User):
        """(Owner) Gỡ Premium của người dùng."""
        if not self._is_owner(ctx.author.id):
            return
        if str(user.id) not in self.premium:
            return await ctx.send("❌ Người này không có Premium.")
        self.premium.pop(str(user.id), None)
        self.save()
        await ctx.send(f"✅ Đã gỡ Premium của {user.mention}.")

    @commands.command(name="premiuminfo", aliases=["pinfo"])
    async def premium_info(self, ctx, user: discord.User = None):
        """Kiểm tra trạng thái Bot Premium."""
        target = user or ctx.author
        if not self.is_premium(target.id):
            return await ctx.send(f"ℹ️ **{target.display_name}** hiện chưa kích hoạt Bot Premium.")
        info = self.premium[str(target.id)]
        exp = info.get("expires_at")
        exp_s = f"<t:{int(exp)}:R> (<t:{int(exp)}:F>)" if exp else "Vĩnh viễn"
        await ctx.send(f"👑 **{target.display_name}** đang có gói **{info.get('tier', 'VIP')}** — Hết hạn: {exp_s}.")

    @commands.command(name="botban")
    async def cmd_botban(self, ctx, user: discord.User, duration: str = "perm", *, reason: str = "Vi phạm quy định sử dụng bot"):
        """(Owner) Cấm người dùng sử dụng bot (VD: t!botban @user 1d spam / vĩnh viễn)."""
        if not self._is_owner(ctx.author.id):
            return
        if self._is_owner(user.id):
            return await ctx.send("❌ Không thể ban Owner bot.")
        parsed = parse_time_limit(duration)
        if parsed is None:
            return await ctx.send("❌ Thời hạn không hợp lệ. Hỗ trợ: `s`, `min`, `hour`, `day`, `month`, `year`, `vĩnh viễn`.")
        secs, label = parsed
        exp = (time.time() + secs) if secs else None
        self.bans[str(user.id)] = {"expires_at": exp, "reason": reason, "banned_at": time.time()}
        self.save()
        exp_s = f"<t:{int(exp)}:R>" if exp else "Vĩnh viễn"
        await ctx.send(f"🚫 Đã **Bot Ban** {user.mention} (`{user.id}`) — Thời hạn: **{label}** ({exp_s}) | Lý do: **{reason}**")

    @commands.command(name="botunban")
    async def cmd_botunban(self, ctx, user: discord.User):
        """(Owner) Gỡ cấm sử dụng bot cho người dùng."""
        if not self._is_owner(ctx.author.id):
            return
        if str(user.id) not in self.bans:
            return await ctx.send("❌ Người này không bị Bot Ban.")
        self.bans.pop(str(user.id), None)
        self.save()
        await ctx.send(f"✅ Đã gỡ **Bot Ban** cho {user.mention}.")

    @commands.command(name="botbanlist")
    async def cmd_botbanlist(self, ctx):
        """(Owner) Xem danh sách người dùng đang bị Bot Ban."""
        if not self._is_owner(ctx.author.id):
            return
        now = time.time()
        lines = []
        for uid, info in list(self.bans.items()):
            exp = info.get("expires_at")
            if exp and now >= exp:
                self.bans.pop(uid, None)
                continue
            exp_s = f"<t:{int(exp)}:R>" if exp else "Vĩnh viễn"
            lines.append(f"• <@{uid}> (`{uid}`) — {exp_s} | {info.get('reason', '')}")
        self.save()
        await ctx.send("🚫 **Danh sách Bot Ban:**\n" + ("\n".join(lines) if lines else "Trống."))


    @commands.command(name="loadenv", aliases=["reloadenv", "envload"])
    async def cmd_loadenv(self, ctx):
        """(Owner) Nạp lại file .env (hoặc đính kèm file .env mới để cập nhật)."""
        if not self._is_owner(ctx.author.id):
            return
        if ctx.message.attachments:
            att = ctx.message.attachments[0]
            data = await att.read()
            with open(".env", "wb") as f:
                f.write(data)
            try:
                await ctx.message.delete()
            except discord.HTTPException:
                pass
        count = env_loader.load_env(".env", override=True)
        await ctx.send(f"✅ Đã nạp lại `.env` (**{count}** biến môi trường đang hoạt động).")

    @commands.command(name="setenv")
    async def cmd_setenv(self, ctx, key: str, *, value: str):
        """(Owner) Thêm hoặc sửa 1 biến trong .env (tự xóa tin nhắn lệnh để bảo mật)."""
        if not self._is_owner(ctx.author.id):
            return
        env_loader.set_env_var(key, value.strip(), ".env")
        try:
            await ctx.message.delete()
        except discord.HTTPException:
            pass
        await ctx.send(f"✅ Đã lưu và nạp biến `{key.strip()}` vào `.env` (tin nhắn chứa giá trị đã được ẩn/xóa nếu có quyền).")

    @commands.command(name="envlist", aliases=["envs", "getenvs"])
    async def cmd_envlist(self, ctx):
        """(Owner) Kiểm tra các key đang có trong .env (không hiện giá trị bí mật)."""
        if not self._is_owner(ctx.author.id):
            return
        if not os.path.exists(".env"):
            return await ctx.send("⚠️ Chưa có file `.env`. Dùng `t!setenv <KEY> <VALUE>` hoặc gửi file `.env` kèm `t!loadenv`.")
        keys = []
        with open(".env", "r", encoding="utf-8") as f:
            for raw in f:
                s = raw.strip()
                if s and not s.startswith("#") and "=" in s:
                    k = s.split("=", 1)[0].strip()
                    val = os.environ.get(k, "")
                    keys.append(f"• `{k}`: {'🟢 đã nạp' if val else '⚪ trống'}")
        await ctx.send("🔑 **Các biến trong `.env`:**\n" + ("\n".join(keys[:30]) if keys else "Trống."))


async def setup(bot):
    await bot.add_cog(BotAdminCog(bot))

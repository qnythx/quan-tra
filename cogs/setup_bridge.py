from __future__ import annotations

import asyncio
import datetime
import json
import os
import re
import time
from collections import defaultdict, deque

import discord
from discord.ext import commands, tasks

SETUP_FILE = os.path.join("json", "server_setup.json")
INVITE_RE = re.compile(r"(?:discord\.gg|discord(?:app)?\.com/invite)/[A-Za-z0-9-]+", re.I)
LINK_RE = re.compile(r"https?://\S+", re.I)


def _norm_chan(name: str) -> str:
    return str(name or "").strip().lstrip("#").lower()


def _find_channel(guild: discord.Guild, ref: str):
    if not ref:
        return None
    clean = _norm_chan(ref)
    if clean.isdigit():
        return guild.get_channel(int(clean))
    for ch in guild.channels:
        if _norm_chan(ch.name) == clean:
            return ch
    return None


def _find_role(guild: discord.Guild, name: str):
    if not name or name.lower() in ("không cấp", "none"):
        return None
    low = name.strip().lower()
    for r in guild.roles:
        if r.name.lower() == low or str(r.id) == low:
            return r
    return None


class SetupBridgeCog(commands.Cog, name="SetupBridge"):
    """Cầu nối áp dụng trực tiếp mọi cài đặt từ trang web /setup (json/server_setup.json) vào bot."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._cache: dict = {}
        self._mtime: float = 0.0
        self._spam: dict[tuple[int, int], deque[float]] = defaultdict(lambda: deque(maxlen=12))
        self._sticky_last_msg: dict[int, int] = {}
        self._sticky_last_ts: dict[int, float] = {}
        self._counting: dict[int, dict] = {}
        self._wordchain: dict[int, dict] = {}
        self._temp_vcs: set[int] = set()
        self._mc_last_run: dict[int, float] = {}
        self._membercount_loop.start()

    def cog_unload(self):
        self._membercount_loop.cancel()

    def _get_guild_cfg(self, guild_id: int | None) -> dict:
        if guild_id is None:
            return {}
        try:
            if os.path.isfile(SETUP_FILE):
                mt = os.path.getmtime(SETUP_FILE)
                if mt != self._mtime:
                    with open(SETUP_FILE, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    if isinstance(data, dict):
                        self._cache = data
                    self._mtime = mt
        except Exception:
            pass
        val = self._cache.get(str(guild_id), {})
        return val if isinstance(val, dict) else {}

    def _has_ext(self, *names: str) -> bool:
        exts = {k.lower() for k in self.bot.extensions.keys()}
        cogs = {k.lower() for k in self.bot.cogs.keys()}
        for n in names:
            nl = n.lower()
            if f"cogs.{nl}" in exts or nl in exts or nl in cogs:
                return True
        return False

    def _is_on(self, gcfg: dict, mod_id: str) -> bool:
        en = gcfg.get("enabled")
        if isinstance(en, dict) and mod_id in en:
            return bool(en[mod_id])
        return False

    def _is_ignored(self, channel: discord.abc.GuildChannel, ignored_list) -> bool:
        if not ignored_list:
            return False
        norm_set = {_norm_chan(x) for x in ignored_list}
        return _norm_chan(getattr(channel, "name", "")) in norm_set or str(channel.id) in norm_set

    async def _send_log(self, guild: discord.Guild, gcfg: dict, title: str, desc: str, color: int = 0xC7A474):
        if not self._is_on(gcfg, "logging"):
            return
        log_cfg = gcfg.get("logging", {})
        ch = _find_channel(guild, log_cfg.get("channel", ""))
        if not isinstance(ch, discord.TextChannel):
            return
        try:
            embed = discord.Embed(title=title, description=desc[:3900], color=color, timestamp=discord.utils.utcnow())
            await ch.send(embed=embed)
        except discord.HTTPException:
            pass

    @commands.command(name="syncsetup")
    @commands.has_permissions(administrator=True)
    @commands.guild_only()
    async def syncsetup_cmd(self, ctx: commands.Context):
        """Kiểm tra trạng thái các mô-đun đang đồng bộ từ trang /setup."""
        self._mtime = 0.0
        gcfg = self._get_guild_cfg(ctx.guild.id)
        if not gcfg:
            return await ctx.reply("Chưa có dữ liệu `/setup` cho máy chủ này. Hãy mở `/setup` và bấm **Lưu cài đặt**.")
        en = gcfg.get("enabled", {})
        on_mods = [k for k, v in en.items() if v]
        off_mods = [k for k, v in en.items() if not v]
        await ctx.reply(
            f"Đã đồng bộ `/setup` cho **{ctx.guild.name}**.\n"
            f"Đang bật ({len(on_mods)}): `{', '.join(on_mods) or 'không có'}`\n"
            f"Đang tắt ({len(off_mods)}): `{', '.join(off_mods) or 'không có'}`"
        )

    @commands.Cog.listener()
    async def on_command_completion(self, ctx: commands.Context):
        if not ctx.guild:
            return
        gcfg = self._get_guild_cfg(ctx.guild.id)
        gen = gcfg.get("general", {})
        if gen.get("delete_command"):
            try:
                await ctx.message.delete()
            except discord.HTTPException:
                pass

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        gcfg = self._get_guild_cfg(member.guild.id)
        if self._is_on(gcfg, "welcome") and not self._has_ext("welcome", "WelcomeCog", "Welcome"):
            w = gcfg.get("welcome", {})
            ch = _find_channel(member.guild, w.get("welcome_channel", ""))
            msg_tmpl = str(w.get("welcome_message") or "Chào mừng {user} đến với {server}.")
            text = (
                msg_tmpl.replace("{user}", member.mention)
                .replace("{server}", member.guild.name)
                .replace("{membercount}", str(member.guild.member_count or 0))
            )
            if isinstance(ch, discord.TextChannel):
                try:
                    await ch.send(text)
                except discord.HTTPException:
                    pass
            ar = _find_role(member.guild, str(w.get("autorole", "")))
            if ar:
                try:
                    await member.add_roles(ar, reason="Quán Trà /setup autorole")
                except discord.HTTPException:
                    pass
            if w.get("send_dm"):
                try:
                    await member.send(text.replace(member.mention, member.display_name))
                except discord.HTTPException:
                    pass

        if gcfg.get("logging", {}).get("member_join"):
            await self._send_log(
                member.guild, gcfg, "Thành viên tham gia",
                f"{member.mention} (`{member}` / `{member.id}`) đã vào máy chủ.", 0x6E9E82
            )

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        gcfg = self._get_guild_cfg(member.guild.id)
        if self._is_on(gcfg, "welcome") and not self._has_ext("welcome", "WelcomeCog", "Welcome"):
            w = gcfg.get("welcome", {})
            ch = _find_channel(member.guild, w.get("leave_channel", ""))
            msg_tmpl = str(w.get("leave_message") or "{user} đã rời máy chủ.")
            text = msg_tmpl.replace("{user}", f"**{member}**").replace("{server}", member.guild.name)
            if isinstance(ch, discord.TextChannel):
                try:
                    await ch.send(text)
                except discord.HTTPException:
                    pass
        if gcfg.get("logging", {}).get("member_leave"):
            await self._send_log(
                member.guild, gcfg, "Thành viên rời",
                f"**{member}** (`{member.id}`) đã rời máy chủ.", 0xC2665A
            )

    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member):
        if before.roles == after.roles:
            return
        gcfg = self._get_guild_cfg(after.guild.id)
        if not gcfg.get("logging", {}).get("role_update"):
            return
        added = [r.name for r in after.roles if r not in before.roles]
        removed = [r.name for r in before.roles if r not in after.roles]
        parts = []
        if added:
            parts.append("Thêm: " + ", ".join(added))
        if removed:
            parts.append("Gỡ: " + ", ".join(removed))
        if parts:
            await self._send_log(
                after.guild, gcfg, "Thay đổi vai trò",
                f"{after.mention} — {' | '.join(parts)}"
            )

    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message):
        if not message.guild or message.author.bot:
            return
        gcfg = self._get_guild_cfg(message.guild.id)
        if gcfg.get("logging", {}).get("msg_delete"):
            await self._send_log(
                message.guild, gcfg, "Tin nhắn bị xóa",
                f"Kênh: {message.channel.mention} | Người gửi: {message.author.mention}\n"
                f"Nội dung: {message.clean_content[:900] or '(không có chữ)'}",
                0xC2665A,
            )

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message):
        if not after.guild or after.author.bot or before.content == after.content:
            return
        gcfg = self._get_guild_cfg(after.guild.id)
        if gcfg.get("logging", {}).get("msg_edit"):
            await self._send_log(
                after.guild, gcfg, "Tin nhắn chỉnh sửa",
                f"Kênh: {after.channel.mention} | Người gửi: {after.author.mention}\n"
                f"**Trước:** {before.clean_content[:450] or '(trống)'}\n"
                f"**Sau:** {after.clean_content[:450] or '(trống)'}",
            )

    @commands.Cog.listener()
    async def on_voice_state_update(self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
        guild = member.guild
        gcfg = self._get_guild_cfg(guild.id)
        if not self._is_on(gcfg, "voicemaster"):
            return
        vm = gcfg.get("voicemaster", {})

        # Tạo phòng thoại tạm khi vào kênh chờ
        if after.channel and _norm_chan(after.channel.name) == _norm_chan(vm.get("creator_channel", "")):
            cat = None
            cat_name = _norm_chan(vm.get("category", ""))
            if cat_name:
                for c in guild.categories:
                    if _norm_chan(c.name) == cat_name:
                        cat = c
                        break
            tmpl = str(vm.get("name_template") or "Phòng của {user}")
            vc_name = tmpl.replace("{user}", member.display_name)[:95]
            limit = max(0, min(99, int(vm.get("default_limit") or 0)))
            try:
                new_vc = await guild.create_voice_channel(vc_name, category=cat or after.channel.category, user_limit=limit)
                self._temp_vcs.add(new_vc.id)
                await member.move_to(new_vc)
            except discord.HTTPException:
                pass

        # Tự xóa phòng thoại tạm khi trống
        if before.channel and before.channel.id in self._temp_vcs and len(before.channel.members) == 0:
            self._temp_vcs.discard(before.channel.id)
            try:
                await before.channel.delete(reason="Phòng thoại tạm trống")
            except discord.HTTPException:
                pass

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        guild = message.guild
        gcfg = self._get_guild_cfg(guild.id)
        if not gcfg:
            return

        is_admin = isinstance(message.author, discord.Member) and (
            message.author.guild_permissions.administrator or message.author.id == guild.owner_id
        )
        content = message.content or ""

        # 1. Honeypot
        if self._is_on(gcfg, "honeypot") and not is_admin and not self._has_ext("honeypot", "HoneypotCog", "Honeypot"):
            hp = gcfg.get("honeypot", {})
            hp_ch = _find_channel(guild, hp.get("channel", ""))
            if hp_ch and hp_ch.id == message.channel.id:
                action = str(hp.get("action", "ban")).lower()
                del_msg = bool(hp.get("delete_messages", True))
                try:
                    if del_msg:
                        await message.delete()
                    if action == "ban":
                        await message.author.ban(reason="Honeypot spam trap", delete_message_seconds=86400 if del_msg else 0)
                    elif action == "kick":
                        await message.author.kick(reason="Honeypot spam trap")
                    elif action == "timeout":
                        await message.author.timeout(discord.utils.utcnow() + datetime.timedelta(minutes=30), reason="Honeypot")
                except discord.HTTPException:
                    pass
                log_ch = _find_channel(guild, hp.get("log_channel", ""))
                if isinstance(log_ch, discord.TextChannel):
                    try:
                        await log_ch.send(f"Honeypot đã xử lý (`{action}`) tài khoản **{message.author}** (`{message.author.id}`).")
                    except discord.HTTPException:
                        pass
                return

        # 2. AutoMod
        if self._is_on(gcfg, "automod") and not is_admin:
            am = gcfg.get("automod", {})
            if not self._is_ignored(message.channel, am.get("ignored_channels", [])):
                reason = None
                if am.get("anti_invite") and INVITE_RE.search(content):
                    reason = "Liên kết mời Discord không được phép"
                elif am.get("anti_links") and LINK_RE.search(content):
                    reason = "Đường dẫn không được phép"
                elif am.get("anti_caps") and len(content) >= 12:
                    letters = [ch for ch in content if ch.isalpha()]
                    if letters and sum(1 for ch in letters if ch.isupper()) / len(letters) > 0.7:
                        reason = "Chữ in hoa quá mức"
                if not reason and am.get("banned_words"):
                    words = [w.strip().lower() for w in str(am["banned_words"]).split(",") if w.strip()]
                    low = content.lower()
                    for w in words:
                        if w in low:
                            reason = f"Chứa từ khóa cấm"
                            break
                if not reason and am.get("anti_spam"):
                    now = time.time()
                    dq = self._spam[(guild.id, message.author.id)]
                    dq.append(now)
                    limit = max(3, int(am.get("spam_limit") or 5))
                    if len([t for t in dq if now - t <= 5.0]) >= limit:
                        reason = "Gửi tin nhắn quá nhanh (spam)"
                        dq.clear()

                if reason:
                    try:
                        await message.delete()
                    except discord.HTTPException:
                        pass
                    pun = str(am.get("punishment", "delete")).lower()
                    if pun == "timeout":
                        mins = max(1, min(1440, int(am.get("timeout_minutes") or 10)))
                        try:
                            await message.author.timeout(
                                discord.utils.utcnow() + datetime.timedelta(minutes=mins),
                                reason=reason,
                            )
                        except discord.HTTPException:
                            pass
                    try:
                        warn_msg = await message.channel.send(f"{message.author.mention} {reason}.")
                        await asyncio.sleep(5)
                        await warn_msg.delete()
                    except discord.HTTPException:
                        pass
                    if gcfg.get("logging", {}).get("mod_actions"):
                        await self._send_log(guild, gcfg, "Tự kiểm duyệt", f"{message.author.mention} — {reason} (`{pun}`)")
                    return

        # 3. AutoResponder
        if self._is_on(gcfg, "autoresponder") and not self._has_ext("autoresponder", "AutoResponderCog", "AutoResponder"):
            rules = gcfg.get("autoresponder", {}).get("rules", [])
            low = content.strip().lower()
            for r in rules:
                trig = str(r.get("trigger", "")).strip().lower()
                reply = str(r.get("reply", "")).strip()
                match = str(r.get("match", "exact")).lower()
                if not trig or not reply:
                    continue
                if (match == "exact" and low == trig) or (match == "contains" and trig in low):
                    try:
                        await message.reply(reply[:1800], mention_author=False)
                    except discord.HTTPException:
                        pass
                    break

        # 4. Counting
        if self._is_on(gcfg, "counting") and not self._has_ext("counting", "CountingCog", "Counting"):
            cc = gcfg.get("counting", {})
            c_ch = _find_channel(guild, cc.get("channel", ""))
            if c_ch and c_ch.id == message.channel.id:
                st = self._counting.setdefault(guild.id, {"num": 0, "last_user": None})
                stripped = content.strip()
                if stripped.isdigit():
                    val = int(stripped)
                    same_user = st["last_user"] == message.author.id
                    if val == st["num"] + 1 and (cc.get("allow_same_user") or not same_user):
                        st["num"] = val
                        st["last_user"] = message.author.id
                        if cc.get("react_check", True):
                            try:
                                await message.add_reaction("\u2705")
                            except discord.HTTPException:
                                pass
                    else:
                        if cc.get("reset_on_fail", True):
                            st["num"] = 0
                            st["last_user"] = None
                        try:
                            await message.add_reaction("\u274c")
                            await message.reply(
                                "Sai số hoặc trùng người liên tiếp. Đếm lại từ **1**." if cc.get("reset_on_fail", True) else "Chưa đúng lượt.",
                                mention_author=False,
                            )
                        except discord.HTTPException:
                            pass

        # 5. Wordchain
        if self._is_on(gcfg, "wordchain") and not self._has_ext("wordchain", "WordChainCog", "WordChain"):
            wc = gcfg.get("wordchain", {})
            w_ch = _find_channel(guild, wc.get("channel", ""))
            if w_ch and w_ch.id == message.channel.id:
                words = content.strip().lower().split()
                min_len = max(2, min(4, int(wc.get("min_length") or 2)))
                if len(words) == min_len:
                    phrase = " ".join(words)
                    st = self._wordchain.setdefault(guild.id, {"last": None, "used": set()})
                    if wc.get("prevent_repeat", True) and phrase in st["used"]:
                        try:
                            await message.add_reaction("\u274c")
                        except discord.HTTPException:
                            pass
                    elif st["last"] and words[0] != st["last"]:
                        try:
                            await message.add_reaction("\u274c")
                        except discord.HTTPException:
                            pass
                    else:
                        st["last"] = words[-1]
                        st["used"].add(phrase)
                        try:
                            await message.add_reaction("\u2705")
                        except discord.HTTPException:
                            pass

        # 6. Sticky message
        if self._is_on(gcfg, "sticky") and not self._has_ext("sticky", "StickyCog", "Sticky"):
            sk = gcfg.get("sticky", {})
            s_ch = _find_channel(guild, sk.get("channel", ""))
            s_txt = str(sk.get("content", "")).strip()
            delay = max(3, int(sk.get("delay_seconds") or 10))
            if s_ch and s_ch.id == message.channel.id and s_txt:
                now = time.time()
                if now - self._sticky_last_ts.get(s_ch.id, 0) >= delay:
                    self._sticky_last_ts[s_ch.id] = now
                    old_id = self._sticky_last_msg.get(s_ch.id)
                    if old_id:
                        try:
                            old_m = await s_ch.fetch_message(old_id)
                            await old_m.delete()
                        except discord.HTTPException:
                            pass
                    try:
                        nm = await s_ch.send(s_txt[:1900])
                        self._sticky_last_msg[s_ch.id] = nm.id
                    except discord.HTTPException:
                        pass

    @tasks.loop(minutes=5)
    async def _membercount_loop(self):
        now = time.time()
        for guild in self.bot.guilds:
            gcfg = self._get_guild_cfg(guild.id)
            if not self._is_on(gcfg, "membercount") or self._has_ext("membercount", "MemberCountCog", "MemberCount"):
                continue
            mc = gcfg.get("membercount", {})
            mins = max(5, int(mc.get("update_minutes") or 10))
            if now - self._mc_last_run.get(guild.id, 0) < mins * 60:
                continue
            self._mc_last_run[guild.id] = now
            total = guild.member_count or len(guild.members)
            bots = sum(1 for m in guild.members if m.bot)
            users = max(0, total - bots)
            for key, prefix in [("total_channel", "Tổng:"), ("users_channel", "Thành viên:"), ("bots_channel", "Bot:")]:
                tmpl = str(mc.get(key, "")).strip()
                if not tmpl:
                    continue
                new_name = (
                    tmpl.replace("{total}", str(total))
                    .replace("{users}", str(users))
                    .replace("{bots}", str(bots))
                )[:95]
                for ch in guild.voice_channels:
                    if ch.name.startswith(prefix) and ch.name != new_name:
                        try:
                            await ch.edit(name=new_name, reason="Cập nhật membercount")
                        except discord.HTTPException:
                            pass
                        break

    @_membercount_loop.before_loop
    async def _before_mc(self):
        await self.bot.wait_until_ready()


async def setup(bot: commands.Bot):
    await bot.add_cog(SetupBridgeCog(bot))

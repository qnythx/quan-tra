from __future__ import annotations

import json
import os
import shutil
import time

import discord
from discord.ext import commands

AFK_FILE = os.path.join("json", "afk_data.json") if os.path.isdir("json") else "afk_data.json"
SETUP_FILE = os.path.join("json", "server_setup.json")


def _fmt_duration(seconds: float) -> str:
    total = max(1, int(seconds))
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    parts = []
    if days:
        parts.append(f"{days} ngày")
    if hours:
        parts.append(f"{hours} giờ")
    if minutes:
        parts.append(f"{minutes} phút")
    if secs or not parts:
        parts.append(f"{secs} giây")
    return " ".join(parts)


def _load_guild_setup(guild_id: int | None) -> tuple[bool, dict]:
    """Đọc cấu hình AFK thật từ json/server_setup.json theo từng server."""
    defaults = {
        "change_nickname": True,
        "nickname_prefix": "[AFK] ",
        "auto_clear": True,
        "reset_nick_on_return": True,
        "reply_message": "{user} hiện đang vắng mặt ({duration}). Lý do: {reason}",
        "dm_on_mention": False,
        "ignored_channels": [],
        "allowed_roles": [],
    }
    if guild_id is None or not os.path.isfile(SETUP_FILE):
        return True, defaults
    try:
        with open(SETUP_FILE, "r", encoding="utf-8") as f:
            all_cfg = json.load(f)
        gcfg = all_cfg.get(str(guild_id), {}) if isinstance(all_cfg, dict) else {}
        if not isinstance(gcfg, dict):
            return True, defaults
        enabled = bool(gcfg.get("enabled", {}).get("afk", True))
        afk_cfg = gcfg.get("afk", {})
        if isinstance(afk_cfg, dict):
            defaults.update(afk_cfg)
        return enabled, defaults
    except Exception:
        return True, defaults


def _norm_chan(name: str) -> str:
    return str(name or "").strip().lstrip("#").lower()


class AFKCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        cache = getattr(bot, "_afk_cache", None)
        if isinstance(cache, dict):
            self.afk_users: dict[str, dict] = cache
        else:
            self.afk_users: dict[str, dict] = {}
            self._load()
            bot._afk_cache = self.afk_users

    def _load(self):
        path = AFK_FILE if os.path.exists(AFK_FILE) else "afk_data.json"
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    self.afk_users = data
            except Exception:
                self.afk_users = {}

    def _save(self):
        try:
            os.makedirs("json", exist_ok=True)
            if shutil.disk_usage(".").free < 65536:
                return
            target = os.path.join("json", "afk_data.json")
            tmp = target + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.afk_users, f, indent=2, ensure_ascii=False)
            os.replace(tmp, target)
        except Exception:
            pass

    async def cog_unload(self):
        self.bot._afk_cache = self.afk_users
        self._save()

    @commands.hybrid_command(name="afk", aliases=["setafk"])
    async def afk_cmd(self, ctx, *, reason: str = "Không có lý do"):
        """Bật chế độ AFK kèm lý do (đọc trực tiếp cấu hình từ Web Setup)."""
        guild_id = ctx.guild.id if ctx.guild else None
        enabled, cfg = _load_guild_setup(guild_id)
        if not enabled:
            return await ctx.send("Chế độ AFK đang bị tắt trên máy chủ này (bật lại trong trang /setup).")

        # Kiểm tra vai trò được phép nếu có cấu hình
        allowed_roles = [r.strip().lower() for r in (cfg.get("allowed_roles") or []) if str(r).strip()]
        if ctx.guild and allowed_roles and isinstance(ctx.author, discord.Member):
            is_priv = ctx.author.guild_permissions.administrator or ctx.author.id == ctx.guild.owner_id
            member_roles = {r.name.lower() for r in ctx.author.roles}
            if not is_priv and not (member_roles & set(allowed_roles)):
                return await ctx.send("Vai trò của bạn chưa được cấp quyền dùng lệnh AFK.")

        reason = (reason or "Không có lý do").strip()[:200]
        uid = str(ctx.author.id)
        old_nicks = self.afk_users.get(uid, {}).get("old_nicks", {})
        if not isinstance(old_nicks, dict):
            old_nicks = {}

        nick_note = ""
        if ctx.guild and isinstance(ctx.author, discord.Member) and cfg.get("change_nickname", True):
            prefix = str(cfg.get("nickname_prefix") or "[AFK] ")
            cur_name = ctx.author.display_name
            if not cur_name.startswith(prefix):
                old_nicks[str(ctx.guild.id)] = ctx.author.nick
                new_nick = (prefix + cur_name)[:32]
                try:
                    await ctx.author.edit(nick=new_nick, reason="Bật chế độ AFK")
                except discord.Forbidden:
                    nick_note = "\n-# Không đổi được biệt danh (bạn là Owner hoặc role cao hơn bot)."
                except discord.HTTPException:
                    pass

        self.afk_users[uid] = {
            "reason": reason,
            "since": time.time(),
            "old_nicks": old_nicks,
        }
        self.bot._afk_cache = self.afk_users
        self._save()
        await ctx.send(
            f"💤 {ctx.author.mention} đã bật chế độ AFK: **{reason}**{nick_note}",
            allowed_mentions=discord.AllowedMentions(users=[ctx.author]),
        )

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot:
            return

        guild_id = message.guild.id if message.guild else None
        enabled, cfg = _load_guild_setup(guild_id)
        if not enabled:
            return

        # Bỏ qua kênh trong danh sách ignored_channels (nếu có)
        ignored = {_norm_chan(c) for c in (cfg.get("ignored_channels") or [])}
        ch_name = getattr(message.channel, "name", "")
        in_ignored = bool(ch_name and (_norm_chan(ch_name) in ignored or str(message.channel.id) in ignored))

        uid = str(message.author.id)
        entry = self.afk_users.get(uid)
        if entry and cfg.get("auto_clear", True) and not in_ignored:
            elapsed = time.time() - float(entry.get("since", time.time()))
            if elapsed >= 1.5:
                old_nicks = entry.get("old_nicks", {})
                self.afk_users.pop(uid, None)
                self._save()

                if message.guild and isinstance(message.author, discord.Member) and cfg.get("reset_nick_on_return", True):
                    gid_str = str(message.guild.id)
                    if isinstance(old_nicks, dict) and gid_str in old_nicks:
                        try:
                            await message.author.edit(nick=old_nicks[gid_str], reason="Kết thúc AFK")
                        except discord.HTTPException:
                            pass

                dur = _fmt_duration(elapsed)
                reason = entry.get("reason", "Không có lý do")
                try:
                    await message.reply(
                        f"👋 Chào mừng {message.author.mention} quay trở lại! "
                        f"Bạn đã AFK được **{dur}** (Lý do: **{reason}**).",
                        mention_author=False,
                        allowed_mentions=discord.AllowedMentions.none(),
                    )
                except discord.HTTPException:
                    pass

        if not message.mentions or in_ignored:
            return

        tmpl = str(cfg.get("reply_message") or "{user} hiện đang vắng mặt ({duration}). Lý do: {reason}")
        seen = set()
        lines = []
        for m in message.mentions:
            if m.bot or m.id == message.author.id or m.id in seen:
                continue
            seen.add(m.id)
            info = self.afk_users.get(str(m.id))
            if info:
                since = int(info.get("since", time.time()))
                reason = info.get("reason", "Không có lý do")
                dur_str = f"<t:{since}:R>"
                line = (
                    tmpl.replace("{user}", f"**{m.display_name}**")
                    .replace("{reason}", f"**{reason}**")
                    .replace("{duration}", dur_str)
                )
                lines.append(line)
                if cfg.get("dm_on_mention", False):
                    try:
                        await m.send(
                            f"{message.author.display_name} đã nhắc đến bạn trong "
                            f"#{ch_name or 'kênh'}: {message.clean_content[:200]}\n{message.jump_url}"
                        )
                    except discord.HTTPException:
                        pass
        if lines:
            try:
                await message.reply(
                    "\n".join(lines[:5]),
                    mention_author=False,
                    allowed_mentions=discord.AllowedMentions.none(),
                )
            except discord.HTTPException:
                pass


async def setup(bot):
    await bot.add_cog(AFKCog(bot))

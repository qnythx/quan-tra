"""
Smart No-Prefix v2.1 (Sticky Player + Nút bấm sống + Full Quiet React) cho Quán Trà
Lưu cấu hình tại: json/smart_noprefix.json

Chỉ áp dụng cho kênh được bật chế độ `music` (kênh khác phản hồi bình thường):
  1. Dán link nhạc (YouTube, Spotify, SoundCloud, TikTok, .mp3/.m4a/.wav...)
     -> tự phát luôn (không cần gõ `p` / `play`).
  2. Gõ số 0–150 (vd: `50`, `80`, `100%`)
     -> tự chỉnh `volume` và CHỈ react 🔊 (nuốt luôn cả ctx.send / channel.send / message.reply).
  3. Gõ `loop`, `skip`/`s`, `pause`, `resume`, `stop`...
     -> thực thi lệnh nhạc và CHỈ react emoji trên tin nhắn của bạn.
  4. Sticky Now-Playing + 5 nút bấm sống (⏸️ ▶️ ⏭️ 🔁 ⏹️):
     -> tự ghi nhớ embed đang phát của bot; khi bài mới phát sẽ xóa bản cũ,
        khi có tin nhắn khác làm trôi sẽ tự xóa & gửi lại (copy embed + nút bấm sống) xuống cuối kênh.
     -> khi phát xong / hết hàng chờ / dừng phát thì tự xóa sticky.

Lệnh quản lý (Owner hoặc Manage Server):
  t!smartnp music [#kênh]            — bật chế độ kênh nhạc (sticky + quiet mặc định bật)
  t!smartnp sticky on|off [#kênh]    — bật/tắt sticky Now-Playing
  t!smartnp quiet on|off [#kênh]     — bật/tắt chế độ chỉ react (không reply text)
  t!smartnp off [#kênh]              — tắt smart no-prefix cho kênh
  t!smartnp list                     — xem danh sách kênh đang cấu hình
  t!smartnp addcmd <#kênh> <lệnh>    — thêm lệnh không prefix cho kênh
  t!smartnp delcmd <#kênh> <lệnh>    — gỡ lệnh khỏi kênh
"""

from __future__ import annotations

import asyncio
import json
import os
import re
from typing import Dict, List, Optional

import discord
from discord.ext import commands

OWNER_ID = 1278867909229285448
CONFIG_FILE = os.path.join("json", "smart_noprefix.json")

MUSIC_URL_RE = re.compile(
    r"https?://(?:"
    r"(?:www\.|m\.|music\.)?youtube\.com/\S+|"
    r"youtu\.be/\S+|"
    r"open\.spotify\.com/\S+|"
    r"spotify\.link/\S+|"
    r"(?:www\.|m\.)?soundcloud\.com/\S+|"
    r"(?:www\.|vm\.|vt\.)?tiktok\.com/\S+|"
    r"\S+\.(?:mp3|wav|m4a|ogg|flac)(?:\?\S*)?"
    r")",
    re.IGNORECASE,
)

VOLUME_NUM_RE = re.compile(r"^(\d{1,3})\s*%?$")

DEFAULT_MUSIC_ALLOW = [
    "p", "play", "volume", "vol", "v", "loop",
    "skip", "s", "pause", "resume", "stop", "leave", "disconnect",
    "queue", "q", "np", "nowplaying",
]

QUIET_CMD_REACTIONS = {
    "volume": "🔊",
    "vol": "🔊",
    "v": "🔊",
    "loop": "🔁",
    "skip": "⏭️",
    "s": "⏭️",
    "pause": "⏸️",
    "resume": "▶️",
    "stop": "⏹️",
    "leave": "👋",
    "disconnect": "👋",
}

NOW_PLAYING_KEYWORDS = (
    "đang phát", "now playing", "currently playing",
    "playing now", "đang chơi",
)

FINISHED_KEYWORDS = (
    "đã kết thúc", "đã dừng", "hết bài", "không còn bài",
    "queue ended", "queue is empty", "stopped", "disconnected",
    "đã rời khỏi", "đã ngắt kết nối", "left the voice",
)

ERROR_KEYWORDS = (
    "lỗi", "error", "không thể", "không tìm", "vào kênh thoại", "voice",
)


def _load_cfg() -> Dict[str, dict]:
    if not os.path.isfile(CONFIG_FILE):
        return {"channels": {}}
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict) and isinstance(data.get("channels"), dict):
                return data
    except Exception:
        pass
    return {"channels": {}}


def _save_cfg(cfg: Dict[str, dict]) -> None:
    os.makedirs(os.path.dirname(CONFIG_FILE), exist_ok=True)
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def _embed_text(embeds: List[discord.Embed]) -> str:
    parts: List[str] = []
    for em in embeds:
        if em.title:
            parts.append(em.title)
        if em.description:
            parts.append(em.description)
        if em.author and em.author.name:
            parts.append(em.author.name)
        if em.footer and em.footer.text:
            parts.append(em.footer.text)
    return " ".join(parts).lower()


class _QuietState:
    def __init__(self):
        self.replied_error = False


class _QuietContext(commands.Context):
    """Context im lặng: chỉ dùng nội bộ trong kênh nhạc smart no-prefix."""

    def __init__(self, **attrs):
        super().__init__(**attrs)
        self._quiet_state = _QuietState()

    async def send(self, *args, **kwargs):
        txt = str(args[0] if args else kwargs.get("content") or "").lower()
        if any(k in txt for k in ERROR_KEYWORDS):
            self._quiet_state.replied_error = True
        return self.message

    async def reply(self, *args, **kwargs):
        return await self.send(*args, **kwargs)


class _StickyMusicView(discord.ui.View):
    """Thanh 5 nút bấm điều khiển nhạc sống gắn kèm Sticky Embed."""

    def __init__(self, cog: "SmartNoPrefixCog"):
        super().__init__(timeout=None)
        self.cog = cog

    async def _run(self, interaction: discord.Interaction, names: List[str]):
        cmd = self.cog._find_cmd(names)
        if not cmd:
            return await interaction.response.send_message(
                "Không tìm thấy lệnh nhạc tương ứng.", ephemeral=True
            )
        await interaction.response.defer()
        if not interaction.message:
            return
        ctx = await self.cog.bot.get_context(interaction.message, cls=_QuietContext)
        ctx.author = interaction.user
        ctx.command = cmd
        orig_ch_send = interaction.message.channel.send
        orig_msg_reply = interaction.message.reply

        async def _silent_send(*args, **kwargs):
            txt = str(args[0] if args else kwargs.get("content") or "").lower()
            if any(k in txt for k in ERROR_KEYWORDS):
                ctx._quiet_state.replied_error = True
            return interaction.message

        try:
            await self.cog.bot.invoke(ctx)
        except Exception:
            pass
        finally:
            pass

        if names and names[0] in ("stop", "leave") and isinstance(interaction.channel, discord.TextChannel):
            await self.cog._clear_sticky(interaction.channel)

    @discord.ui.button(emoji="⏸️", style=discord.ButtonStyle.secondary, custom_id="qt_snp_pause")
    async def b_pause(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._run(interaction, ["pause"])

    @discord.ui.button(emoji="▶️", style=discord.ButtonStyle.success, custom_id="qt_snp_resume")
    async def b_resume(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._run(interaction, ["resume"])

    @discord.ui.button(emoji="⏭️", style=discord.ButtonStyle.primary, custom_id="qt_snp_skip")
    async def b_skip(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._run(interaction, ["skip", "s"])

    @discord.ui.button(emoji="🔁", style=discord.ButtonStyle.secondary, custom_id="qt_snp_loop")
    async def b_loop(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._run(interaction, ["loop"])

    @discord.ui.button(emoji="⏹️", style=discord.ButtonStyle.danger, custom_id="qt_snp_stop")
    async def b_stop(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._run(interaction, ["stop", "leave"])


class SmartNoPrefixCog(commands.Cog, name="SmartNoPrefix"):
    """No-prefix thông minh + Sticky Now-Playing (có nút) + Full Quiet Reaction."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.cfg: Dict[str, dict] = _load_cfg()
        self._sticky: Dict[int, dict] = {}
        self._sticky_tasks: Dict[int, asyncio.Task] = {}
        self._ignore_msg_ids: set[int] = set()

    def _is_manager(self, ctx: commands.Context) -> bool:
        if ctx.author.id == OWNER_ID or ctx.author.id == getattr(self.bot, "owner_id", None):
            return True
        if ctx.guild and isinstance(ctx.author, discord.Member):
            return ctx.author.guild_permissions.manage_guild or ctx.author.guild_permissions.administrator
        return False

    def _find_cmd(self, names: List[str]) -> Optional[commands.Command]:
        for name in names:
            cmd = self.bot.get_command(name)
            if cmd is not None:
                return cmd
        return None

    def _get_prefix(self, message: discord.Message) -> str:
        pref = self.bot.command_prefix
        if isinstance(pref, str):
            return pref
        if isinstance(pref, (list, tuple)) and pref:
            return pref[0]
        return "t!"

    async def _delete_msg_safe(self, channel: discord.abc.Messageable, msg_id: Optional[int]) -> None:
        if not msg_id:
            return
        try:
            msg = await channel.fetch_message(msg_id)
            await msg.delete()
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            pass

    def _build_original_view(self, guild):
            try:
                from cogs.music import MusicControlView
            except Exception:
                return _StickyMusicView(self)
            mc = self.bot.get_cog("Music")
            if not mc:
                for c in self.bot.cogs.values():
                    if hasattr(c, "players") or hasattr(c, "get_player"):
                        mc = c
                        break
            player = None
            if mc:
                if hasattr(mc, "players") and isinstance(mc.players, dict):
                    player = mc.players.get(guild.id)
                if player is None and hasattr(mc, "get_player"):
                    try:
                        player = mc.get_player(guild)
                    except Exception:
                        pass
            return MusicControlView(player) if player is not None else _StickyMusicView(self)

    def _schedule_sticky_refresh(self, channel: discord.TextChannel) -> None:
        cid = channel.id
        if cid not in self._sticky:
            return
        old_task = self._sticky_tasks.get(cid)
        if old_task and not old_task.done():
            old_task.cancel()

        async def _job():
            try:
                await asyncio.sleep(1.2)
                state = self._sticky.get(cid)
                if not state:
                    return
                old_id = state.get("msg_id")
                embeds = [em.copy() for em in state.get("embeds", [])]
                content = state.get("content") or None
                if not embeds and not content:
                    return

                await self._delete_msg_safe(channel, old_id)

                sent = await channel.send(
                    content=content,
                    embeds=embeds,
                    view=self._build_original_view(channel.guild),
                )
                self._ignore_msg_ids.add(sent.id)
                if len(self._ignore_msg_ids) > 200:
                    self._ignore_msg_ids.clear()
                if cid in self._sticky:
                    self._sticky[cid]["msg_id"] = sent.id
            except asyncio.CancelledError:
                pass
            except (discord.Forbidden, discord.HTTPException):
                pass

        self._sticky_tasks[cid] = asyncio.create_task(_job())

    async def _clear_sticky(self, channel: discord.TextChannel) -> None:
        cid = channel.id
        task = self._sticky_tasks.pop(cid, None)
        if task and not task.done():
            task.cancel()
        state = self._sticky.pop(cid, None)
        if state:
            await self._delete_msg_safe(channel, state.get("msg_id"))

    async def _handle_bot_message(self, message: discord.Message, rule: dict) -> None:
        if not rule.get("sticky", True):
            return
        if message.id in self._ignore_msg_ids:
            return
        if not message.embeds:
            if message.channel.id in self._sticky:
                self._schedule_sticky_refresh(message.channel)
            return

        txt = _embed_text(message.embeds)
        cid = message.channel.id

        if any(k in txt for k in FINISHED_KEYWORDS):
            await self._clear_sticky(message.channel)
            return

        if any(k in txt for k in NOW_PLAYING_KEYWORDS):
            old_state = self._sticky.get(cid)
            if old_state and old_state.get("msg_id") != message.id:
                await self._delete_msg_safe(message.channel, old_state.get("msg_id"))
            self._sticky[cid] = {
                "msg_id": message.id,
                "embeds": [em.copy() for em in message.embeds],
                "content": message.content or "",
            }
            return

        if cid in self._sticky and self._sticky[cid].get("msg_id") != message.id:
            self._schedule_sticky_refresh(message.channel)

    async def _invoke_like_command(
        self,
        message: discord.Message,
        fake_content: str,
        quiet_emoji: Optional[str] = None,
    ) -> bool:
        orig_content = message.content
        try:
            message.content = fake_content
            cls = _QuietContext if quiet_emoji else commands.Context
            ctx = await self.bot.get_context(message, cls=cls)
        finally:
            message.content = orig_content

        if ctx.command is None:
            return False

        orig_ch_send = message.channel.send
        orig_msg_reply = message.reply

        if quiet_emoji and isinstance(ctx, _QuietContext):
            async def _silent_send(*args, **kwargs):
                txt = str(args[0] if args else kwargs.get("content") or "").lower()
                if any(k in txt for k in ERROR_KEYWORDS):
                    ctx._quiet_state.replied_error = True
                return message


        try:
            await self.bot.invoke(ctx)
        except Exception:
            if quiet_emoji:
                try:
                    await message.add_reaction("❌")
                except discord.HTTPException:
                    pass
            return True
        finally:
            pass

        if quiet_emoji:
            has_err = isinstance(ctx, _QuietContext) and ctx._quiet_state.replied_error
            emoji = "❌" if has_err else quiet_emoji
            try:
                await message.add_reaction(emoji)
            except discord.HTTPException:
                pass
        return True

    async def _handle_music_user_message(self, message: discord.Message, rule: dict) -> None:
        raw = message.content.strip()
        if not raw:
            return

        prefix = self._get_prefix(message)
        allow: List[str] = [str(x).lower() for x in rule.get("allow", DEFAULT_MUSIC_ALLOW)]
        quiet_enabled = bool(rule.get("quiet", True))

        url_match = MUSIC_URL_RE.search(raw)
        if url_match:
            play_cmd = self._find_cmd(["play", "p"])
            if play_cmd:
                await self._invoke_like_command(message, f"{prefix}{play_cmd.name} {url_match.group(0)}")
                return

        num_match = VOLUME_NUM_RE.match(raw)
        if num_match:
            val = int(num_match.group(1))
            if 1 <= val <= 150:
                vol_cmd = self._find_cmd(["volume", "vol", "v"])
                if vol_cmd:
                    emoji = QUIET_CMD_REACTIONS.get(vol_cmd.name.lower(), "🔊") if quiet_enabled else None
                    await self._invoke_like_command(message, f"{prefix}{vol_cmd.name} {val}", quiet_emoji=emoji)
                    return

        parts = raw.split(None, 1)
        first = parts[0].lower()
        if first == 's' and len(parts) > 1:
            pc = self._find_cmd(['play', 'p'])
            if pc:
                await self._invoke_like_command(message, f'{prefix}{pc.name} {parts[1].strip()}')
                return
        if first == 'st' and len(parts) == 1:
            sc = self._find_cmd(['stop', 'leave', 'disconnect'])
            if sc:
                await self._invoke_like_command(message, f'{prefix}{sc.name}', quiet_emoji='⏹️' if quiet_enabled else None)
                await self._clear_sticky(message.channel)
                return
        if first == 'j' and len(parts) == 1:
            jc = self._find_cmd(['join', 'j'])
            if jc:
                await self._invoke_like_command(message, f'{prefix}{jc.name}', quiet_emoji='✅' if quiet_enabled else None)
                return
        if first in allow:
            cmd = self.bot.get_command(first)
            if cmd is not None:
                emoji = None
                if quiet_enabled:
                    emoji = QUIET_CMD_REACTIONS.get(first) or QUIET_CMD_REACTIONS.get(cmd.name.lower())
                await self._invoke_like_command(message, f"{prefix}{raw}", quiet_emoji=emoji)
                if first in ("stop", "leave", "disconnect"):
                    await self._clear_sticky(message.channel)
                return



        if rule.get("sticky", True) and message.channel.id in self._sticky:
            self._schedule_sticky_refresh(message.channel)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if not message.guild:
            return
        rule = self.cfg.get("channels", {}).get(str(message.channel.id))
        if not rule:
            return

        if message.author.id == self.bot.user.id:
            if rule.get("mode", "music") == "music":
                await self._handle_bot_message(message, rule)
            return

        if message.author.bot:
            return

        prefix = self._get_prefix(message)
        if message.content.startswith(prefix) or message.content.startswith("t!"):
            if rule.get("mode", "music") == "music" and rule.get("sticky", True):
                if message.channel.id in self._sticky:
                    self._schedule_sticky_refresh(message.channel)
            return

        mode = rule.get("mode", "music")
        if mode == "music":
            await self._handle_music_user_message(message, rule)
        elif mode == "custom":
            raw = message.content.strip()
            if not raw:
                return
            allow = [str(x).lower() for x in rule.get("allow", [])]
            first = raw.split(None, 1)[0].lower()
            if first in allow and self.bot.get_command(first) is not None:
                await self._invoke_like_command(message, f"{prefix}{raw}")

    @commands.group(name="smartnp", aliases=["snp"], invoke_without_command=True)
    async def smartnp_group(self, ctx: commands.Context):
        """Quản lý smart no-prefix theo mục đích kênh."""
        await self.smartnp_list(ctx)

    @smartnp_group.command(name="music")
    async def smartnp_music(self, ctx: commands.Context, channel: Optional[discord.TextChannel] = None):
        """Bật chế độ kênh nhạc (tự phát link, số->volume, sticky embed có nút, chỉ react)."""
        if not self._is_manager(ctx):
            return await ctx.send("Bạn cần quyền **Manage Server** để dùng lệnh này.")
        ch = channel or ctx.channel
        self.cfg.setdefault("channels", {})[str(ch.id)] = {
            "mode": "music",
            "sticky": True,
            "quiet": True,
            "allow": list(DEFAULT_MUSIC_ALLOW),
        }
        _save_cfg(self.cfg)
        await ctx.send(
            f"Đã bật **Smart No-Prefix (Nhạc)** cho {ch.mention}:\n"
            "• Dán link nhạc → tự phát (không cần `p`)\n"
            "• Gõ số `0–150` → chỉnh `volume` + chỉ react 🔊\n"
            "• Gõ `loop` / `skip` / `pause` / `resume` / `stop` → chỉ react emoji (kênh khác phản hồi bình thường)\n"
            "• **Sticky Now-Playing:** tự xóa bài cũ & bám đáy kênh kèm **5 nút bấm sống**"
        )

    @smartnp_group.command(name="sticky")
    async def smartnp_sticky(self, ctx: commands.Context, state: str, channel: Optional[discord.TextChannel] = None):
        """Bật/tắt sticky Now-Playing: t!smartnp sticky on|off [#kênh]."""
        if not self._is_manager(ctx):
            return await ctx.send("Bạn cần quyền **Manage Server** để dùng lệnh này.")
        ch = channel or ctx.channel
        entry = self.cfg.get("channels", {}).get(str(ch.id))
        if not entry:
            return await ctx.send(f"{ch.mention} chưa bật `smartnp music`.")
        on = state.strip().lower() in ("on", "true", "1", "bat", "bật")
        entry["sticky"] = on
        _save_cfg(self.cfg)
        if not on:
            await self._clear_sticky(ch)
        await ctx.send(f"Đã {'**bật**' if on else '**tắt**'} sticky Now-Playing cho {ch.mention}.")

    @smartnp_group.command(name="quiet")
    async def smartnp_quiet(self, ctx: commands.Context, state: str, channel: Optional[discord.TextChannel] = None):
        """Bật/tắt chế độ chỉ react (không reply text): t!smartnp quiet on|off [#kênh]."""
        if not self._is_manager(ctx):
            return await ctx.send("Bạn cần quyền **Manage Server** để dùng lệnh này.")
        ch = channel or ctx.channel
        entry = self.cfg.get("channels", {}).get(str(ch.id))
        if not entry:
            return await ctx.send(f"{ch.mention} chưa bật `smartnp music`.")
        on = state.strip().lower() in ("on", "true", "1", "bat", "bật")
        entry["quiet"] = on
        _save_cfg(self.cfg)
        await ctx.send(f"Đã {'**bật**' if on else '**tắt**'} chế độ chỉ react cho {ch.mention}.")

    @smartnp_group.command(name="off", aliases=["remove", "del", "disable"])
    async def smartnp_off(self, ctx: commands.Context, channel: Optional[discord.TextChannel] = None):
        """Tắt smart no-prefix cho 1 kênh."""
        if not self._is_manager(ctx):
            return await ctx.send("Bạn cần quyền **Manage Server** để dùng lệnh này.")
        ch = channel or ctx.channel
        removed = self.cfg.setdefault("channels", {}).pop(str(ch.id), None)
        await self._clear_sticky(ch)
        if not removed:
            return await ctx.send(f"{ch.mention} chưa bật smart no-prefix.")
        _save_cfg(self.cfg)
        await ctx.send(f"Đã tắt smart no-prefix cho {ch.mention}.")

    @smartnp_group.command(name="addcmd")
    async def smartnp_addcmd(self, ctx: commands.Context, channel: discord.TextChannel, cmd_name: str):
        """Thêm 1 lệnh được phép gõ không prefix trong kênh."""
        if not self._is_manager(ctx):
            return await ctx.send("Bạn cần quyền **Manage Server** để dùng lệnh này.")
        entry = self.cfg.setdefault("channels", {}).setdefault(
            str(channel.id), {"mode": "custom", "allow": []}
        )
        cname = cmd_name.strip().lower()
        if cname not in entry.setdefault("allow", []):
            entry["allow"].append(cname)
        _save_cfg(self.cfg)
        await ctx.send(f"Đã thêm `{cname}` vào {channel.mention}.")

    @smartnp_group.command(name="delcmd")
    async def smartnp_delcmd(self, ctx: commands.Context, channel: discord.TextChannel, cmd_name: str):
        """Gỡ 1 lệnh khỏi danh sách không prefix của kênh."""
        if not self._is_manager(ctx):
            return await ctx.send("Bạn cần quyền **Manage Server** để dùng lệnh này.")
        entry = self.cfg.get("channels", {}).get(str(channel.id))
        cname = cmd_name.strip().lower()
        if not entry or cname not in entry.get("allow", []):
            return await ctx.send(f"Không có `{cname}` trong cấu hình {channel.mention}.")
        entry["allow"].remove(cname)
        _save_cfg(self.cfg)
        await ctx.send(f"Đã gỡ `{cname}` khỏi {channel.mention}.")

    @smartnp_group.command(name="list", aliases=["ls"])
    async def smartnp_list(self, ctx: commands.Context):
        """Xem danh sách kênh đang bật smart no-prefix."""
        channels = self.cfg.get("channels", {})
        if not channels:
            return await ctx.send("Chưa có kênh nào bật smart no-prefix. Dùng `t!smartnp music #kênh` để bật.")
        lines = []
        for cid, rule in channels.items():
            mode = rule.get("mode", "music")
            flags = []
            if mode == "music":
                flags.append("sticky: " + ("bật" if rule.get("sticky", True) else "tắt"))
                flags.append("quiet: " + ("bật" if rule.get("quiet", True) else "tắt"))
            flag_str = f" [{', '.join(flags)}]" if flags else ""
            lines.append(f"• <#{cid}> — **{mode}**{flag_str}")
        em = discord.Embed(
            title="Smart No-Prefix — Quán Trà",
            description="\n".join(lines),
            color=0x6E9E82,
        )
        await ctx.send(embed=em)


async def setup(bot: commands.Bot):
    await bot.add_cog(SmartNoPrefixCog(bot))
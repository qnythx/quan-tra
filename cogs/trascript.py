"""
TràScript — Ngôn ngữ kịch bản tin nhắn & Autoresponder cho Quán Trà
Lấy cảm hứng từ TagScript / message scripting: hỗ trợ placeholder, embed,
nút bấm, dropdown, thêm/gỡ role, gửi sang kênh khác, random, if/else, cooldown.

Lưu dữ liệu tại: json/trascript.json (mỗi server 1 không gian riêng).
Lệnh quản lý (cần quyền Manage Guild hoặc là Owner bot):
  t!ts add <trigger> <script>     (thêm/cập nhật autoresponder)
  t!ts del <trigger>              (xóa trigger)
  t!ts list                       (xem danh sách trigger)
  t!ts show <trigger>             (xem code gốc của trigger)
  t!ts test <script>              (chạy thử không cần lưu)
  t!ts help                       (xem bảng cú pháp nhanh)

Chế độ khớp trigger (ghi ở đầu trigger):
  exact:<từ>      — khớp chính xác (mặc định nếu không ghi)
  contains:<từ>   — tin nhắn chứa từ khóa
  starts:<từ>     — bắt đầu bằng từ khóa
  regex:<mẫu>     — khớp biểu thức chính quy (regex)
"""

from __future__ import annotations

import json
import os
import random
import re
import time
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Optional, Tuple

import discord
from discord.ext import commands

OWNER_ID = 1278867909229285448
DATA_FILE = os.path.join("json", "trascript.json")
VN_TZ = timezone(timedelta(hours=7))

# Bảng màu mặc định Quán Trà
COLOR_CELADON = 0x6E9E82
COLOR_GOLD = 0xC7A474
COLOR_DARK = 0x131715

TAG_RE = re.compile(r"\{([^{}]+)\}")


def _load_data() -> Dict[str, dict]:
    if not os.path.isfile(DATA_FILE):
        return {}
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_data(data: Dict[str, dict]) -> None:
    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _parse_color(raw: str) -> int:
    s = raw.strip().lower().lstrip("#")
    presets = {
        "celadon": COLOR_CELADON,
        "tea": COLOR_CELADON,
        "gold": COLOR_GOLD,
        "dark": COLOR_DARK,
        "green": 0x57F287,
        "red": 0xED4245,
        "blue": 0x5865F2,
        "yellow": 0xFEE75C,
        "pink": 0xEB459E,
    }
    if s in presets:
        return presets[s]
    try:
        return int(s, 16)
    except ValueError:
        return COLOR_CELADON


def _parse_mode(raw_trigger: str) -> Tuple[str, str]:
    t = raw_trigger.strip()
    for mode in ("exact", "contains", "starts", "regex"):
        prefix = f"{mode}:"
        if t.lower().startswith(prefix):
            return mode, t[len(prefix):].strip()
    return "exact", t


def _match_trigger(mode: str, pattern: str, content: str) -> bool:
    if not pattern:
        return False
    low_c = content.strip().lower()
    low_p = pattern.lower()
    if mode == "exact":
        return low_c == low_p
    if mode == "contains":
        return low_p in low_c
    if mode == "starts":
        return low_c.startswith(low_p)
    if mode == "regex":
        try:
            return re.search(pattern, content, flags=re.IGNORECASE) is not None
        except re.error:
            return False
    return False


def _resolve_role(guild: Optional[discord.Guild], raw: str) -> Optional[discord.Role]:
    if not guild:
        return None
    s = raw.strip().replace("<@&", "").replace(">", "")
    if s.isdigit():
        return guild.get_role(int(s))
    return discord.utils.get(guild.roles, name=raw.strip())


def _resolve_channel(guild: Optional[discord.Guild], raw: str) -> Optional[discord.TextChannel]:
    if not guild:
        return None
    s = raw.strip().replace("<#", "").replace(">", "").lstrip("#")
    if s.isdigit():
        ch = guild.get_channel(int(s))
        return ch if isinstance(ch, discord.TextChannel) else None
    return discord.utils.get(guild.text_channels, name=s)


class TraButtonView(discord.ui.View):
    """View chứa các nút bấm được tạo từ TràScript."""

    def __init__(self, buttons: List[dict]):
        super().__init__(timeout=None)
        for idx, b in enumerate(buttons[:25]):
            label = (b.get("label") or "Nút")[:80]
            style_str = (b.get("style") or "secondary").lower()
            action = (b.get("action") or "").strip()

            if style_str == "link" or action.startswith(("http://", "https://")):
                self.add_item(discord.ui.Button(label=label, style=discord.ButtonStyle.link, url=action))
                continue

            style_map = {
                "primary": discord.ButtonStyle.primary,
                "blurple": discord.ButtonStyle.primary,
                "secondary": discord.ButtonStyle.secondary,
                "gray": discord.ButtonStyle.secondary,
                "grey": discord.ButtonStyle.secondary,
                "success": discord.ButtonStyle.success,
                "green": discord.ButtonStyle.success,
                "danger": discord.ButtonStyle.danger,
                "red": discord.ButtonStyle.danger,
            }
            btn = discord.ui.Button(
                label=label,
                style=style_map.get(style_str, discord.ButtonStyle.secondary),
                custom_id=f"ts_btn_{idx}_{abs(hash((label, action))) % 100000}",
            )
            btn.callback = self._make_callback(action)
            self.add_item(btn)

    def _make_callback(self, action: str):
        async def _cb(interaction: discord.Interaction):
            if action.startswith("role:"):
                raw_role = action[5:].strip()
                role = _resolve_role(interaction.guild, raw_role)
                if not role or not isinstance(interaction.user, discord.Member):
                    return await interaction.response.send_message(
                        "Không tìm thấy role này trong server.", ephemeral=True
                    )
                try:
                    if role in interaction.user.roles:
                        await interaction.user.remove_roles(role, reason="TràScript button")
                        return await interaction.response.send_message(
                            f"Đã gỡ role {role.mention}.", ephemeral=True
                        )
                    await interaction.user.add_roles(role, reason="TràScript button")
                    return await interaction.response.send_message(
                        f"Đã thêm role {role.mention}.", ephemeral=True
                    )
                except discord.Forbidden:
                    return await interaction.response.send_message(
                        "Bot thiếu quyền Manage Roles hoặc role cao hơn bot.", ephemeral=True
                    )
            if action.startswith("reply:"):
                return await interaction.response.send_message(action[6:].strip(), ephemeral=True)
            if action:
                return await interaction.response.send_message(action, ephemeral=True)
            return await interaction.response.send_message("Đã ghi nhận!", ephemeral=True)

        return _cb


class TraScriptEngine:
    """Bộ phân tích và thực thi cú pháp TràScript."""

    def __init__(self, message: discord.Message, args: str = ""):
        self.message = message
        self.author = message.author
        self.guild = message.guild
        self.channel = message.channel
        self.args = args
        self.arg_list = args.split() if args else []
        self.vars: Dict[str, str] = {}

        # Kết quả đầu ra sau khi parse
        self.use_embed = False
        self.embed_title = ""
        self.embed_desc = ""
        self.embed_color = COLOR_CELADON
        self.embed_footer = ""
        self.embed_image = ""
        self.embed_thumb = ""
        self.embed_fields: List[Tuple[str, str, bool]] = []
        self.buttons: List[dict] = []
        self.add_roles: List[str] = []
        self.remove_roles: List[str] = []
        self.reactions: List[str] = []
        self.target_channel: Optional[str] = None
        self.send_dm = False
        self.do_reply = False
        self.do_delete = False
        self.cooldown = 0.0
        self.require_roles: List[str] = []

    def _simple_var(self, key: str) -> Optional[str]:
        now = datetime.now(VN_TZ)
        u = self.author
        g = self.guild
        c = self.channel
        mapping = {
            "user": str(u),
            "user.name": u.display_name,
            "user.username": u.name,
            "user.mention": u.mention,
            "user.id": str(u.id),
            "user.avatar": u.display_avatar.url,
            "server": g.name if g else "DM",
            "server.name": g.name if g else "DM",
            "server.id": str(g.id) if g else "0",
            "server.members": str(g.member_count) if g and g.member_count else "0",
            "channel": getattr(c, "name", "dm"),
            "channel.mention": getattr(c, "mention", "DM"),
            "channel.id": str(c.id),
            "date": now.strftime("%d/%m/%Y"),
            "time": now.strftime("%H:%M"),
            "datetime": now.strftime("%d/%m/%Y %H:%M"),
            "args": self.args,
            "nl": "\n",
        }
        if key in mapping:
            return mapping[key]
        if key.isdigit():
            idx = int(key) - 1
            return self.arg_list[idx] if 0 <= idx < len(self.arg_list) else ""
        if key in self.vars:
            return self.vars[key]
        return None

    def _eval_tag(self, inner: str) -> str:
        raw = inner.strip()
        low = raw.lower()

        # Biến đơn giản
        v = self._simple_var(low)
        if v is not None:
            return v

        # Cờ không tham số
        if low == "embed":
            self.use_embed = True
            return ""
        if low == "reply":
            self.do_reply = True
            return ""
        if low == "delete":
            self.do_delete = True
            return ""
        if low == "dm":
            self.send_dm = True
            return ""

        # Thẻ có dạng key:value
        if ":" not in raw:
            return "{" + inner + "}"

        cmd, val = raw.split(":", 1)
        cmd = cmd.strip().lower()
        val = val.strip()

        if cmd == "title":
            self.use_embed = True
            self.embed_title = val
            return ""
        if cmd in ("desc", "description"):
            self.use_embed = True
            self.embed_desc = val
            return ""
        if cmd == "color":
            self.use_embed = True
            self.embed_color = _parse_color(val)
            return ""
        if cmd == "footer":
            self.use_embed = True
            self.embed_footer = val
            return ""
        if cmd == "image":
            self.use_embed = True
            self.embed_image = val
            return ""
        if cmd in ("thumb", "thumbnail"):
            self.use_embed = True
            self.embed_thumb = val
            return ""
        if cmd == "field":
            self.use_embed = True
            parts = val.split("|")
            name = parts[0].strip() if len(parts) > 0 else "-"
            fval = parts[1].strip() if len(parts) > 1 else "-"
            inline = parts[2].strip().lower() in ("true", "1", "yes", "inline") if len(parts) > 2 else False
            self.embed_fields.append((name, fval, inline))
            return ""
        if cmd == "button":
            # {button:Nhãn|style|action} — action có thể là https://..., role:ID, reply:Text
            parts = [p.strip() for p in val.split("|")]
            if len(parts) == 1:
                self.buttons.append({"label": parts[0], "style": "secondary", "action": ""})
            elif len(parts) == 2:
                self.buttons.append({"label": parts[0], "style": "secondary", "action": parts[1]})
            else:
                self.buttons.append({"label": parts[0], "style": parts[1], "action": "|".join(parts[2:])})
            return ""
        if cmd == "addrole":
            self.add_roles.append(val)
            return ""
        if cmd == "removerole":
            self.remove_roles.append(val)
            return ""
        if cmd == "react":
            self.reactions.append(val)
            return ""
        if cmd in ("send", "channel"):
            self.target_channel = val
            return ""
        if cmd == "cooldown":
            try:
                self.cooldown = max(0.0, float(val))
            except ValueError:
                pass
            return ""
        if cmd == "require":
            self.require_roles.append(val)
            return ""
        if cmd in ("random", "choose"):
            opts = [o.strip() for o in val.split("|") if o.strip()]
            return random.choice(opts) if opts else ""
        if cmd == "set":
            if "|" in val:
                k, vv = val.split("|", 1)
                self.vars[k.strip().lower()] = vv.strip()
            return ""
        if cmd == "get":
            return self.vars.get(val.lower(), "")
        if cmd == "if":
            # {if:a==b|đúng|sai} hoặc {if:a!=b|đúng|sai}
            parts = val.split("|")
            if len(parts) >= 2:
                cond = parts[0].strip()
                then_v = parts[1].strip()
                else_v = parts[2].strip() if len(parts) >= 3 else ""
                if "==" in cond:
                    l, r = [x.strip().lower() for x in cond.split("==", 1)]
                    return then_v if l == r else else_v
                if "!=" in cond:
                    l, r = [x.strip().lower() for x in cond.split("!=", 1)]
                    return then_v if l != r else else_v
                return then_v if cond else else_v
            return ""

        return "{" + inner + "}"

    def render(self, script: str) -> str:
        # Giải các thẻ lồng nhau từ trong ra ngoài (tối đa 6 vòng)
        text = script
        for _ in range(6):
            new_text = TAG_RE.sub(lambda m: self._eval_tag(m.group(1)), text)
            if new_text == text:
                break
            text = new_text
        # Dọn khoảng trắng thừa sau khi gỡ thẻ lệnh
        lines = [line.rstrip() for line in text.splitlines()]
        return "\n".join(lines).strip()

    def build_embed(self, fallback_desc: str = "") -> Optional[discord.Embed]:
        if not self.use_embed:
            return None
        desc = self.embed_desc or fallback_desc or None
        em = discord.Embed(
            title=self.embed_title or None,
            description=desc,
            color=self.embed_color,
        )
        if self.embed_footer:
            em.set_footer(text=self.embed_footer)
        if self.embed_thumb.startswith(("http://", "https://")):
            em.set_thumbnail(url=self.embed_thumb)
        if self.embed_image.startswith(("http://", "https://")):
            em.set_image(url=self.embed_image)
        for name, fval, inline in self.embed_fields[:25]:
            em.add_field(name=name[:256] or "-", value=fval[:1024] or "-", inline=inline)
        return em


class TraScriptCog(commands.Cog, name="TraScript"):
    """Autoresponder & Message Scripting kiểu BucketScript cho Quán Trà."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.data: Dict[str, dict] = _load_data()
        self._cooldowns: Dict[Tuple[int, str, int], float] = {}

    def _is_manager(self, ctx: commands.Context) -> bool:
        if ctx.author.id == OWNER_ID or ctx.author.id == getattr(self.bot, "owner_id", None):
            return True
        if ctx.guild and isinstance(ctx.author, discord.Member):
            return ctx.author.guild_permissions.manage_guild or ctx.author.guild_permissions.administrator
        return False

    def _guild_scripts(self, guild_id: int) -> Dict[str, dict]:
        return self.data.setdefault(str(guild_id), {})

    async def _execute_script(self, message: discord.Message, trigger_key: str, script: str, args: str = ""):
        engine = TraScriptEngine(message, args=args)
        content_text = engine.render(script)

        # Kiểm tra cooldown
        if engine.cooldown > 0 and message.guild:
            ck = (message.guild.id, trigger_key, message.author.id)
            now = time.time()
            last = self._cooldowns.get(ck, 0.0)
            if now - last < engine.cooldown:
                return
            self._cooldowns[ck] = now

        # Kiểm tra role yêu cầu
        if engine.require_roles and message.guild and isinstance(message.author, discord.Member):
            for rr in engine.require_roles:
                role = _resolve_role(message.guild, rr)
                if role and role not in message.author.roles:
                    return

        # Thêm / gỡ role
        if message.guild and isinstance(message.author, discord.Member):
            for rr in engine.add_roles:
                role = _resolve_role(message.guild, rr)
                if role:
                    try:
                        await message.author.add_roles(role, reason="TràScript addrole")
                    except discord.Forbidden:
                        pass
            for rr in engine.remove_roles:
                role = _resolve_role(message.guild, rr)
                if role:
                    try:
                        await message.author.remove_roles(role, reason="TràScript removerole")
                    except discord.Forbidden:
                        pass

        # Reaction
        for emoji in engine.reactions[:5]:
            try:
                await message.add_reaction(emoji)
            except discord.HTTPException:
                pass

        # Chuẩn bị nội dung gửi
        embed = engine.build_embed(fallback_desc=content_text if engine.use_embed else "")
        plain = None if (embed and not engine.embed_desc and content_text) else (content_text or None)
        view = TraButtonView(engine.buttons) if engine.buttons else None

        if plain or embed or view:
            target = message.channel
            if engine.send_dm:
                target = message.author
            elif engine.target_channel and message.guild:
                ch = _resolve_channel(message.guild, engine.target_channel)
                if ch:
                    target = ch
            try:
                if engine.do_reply and target == message.channel:
                    await message.reply(content=plain, embed=embed, view=view, mention_author=False)
                else:
                    await target.send(content=plain, embed=embed, view=view)
            except discord.HTTPException:
                pass

        if engine.do_delete:
            try:
                await message.delete()
            except discord.HTTPException:
                pass

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        scripts = self.data.get(str(message.guild.id))
        if not scripts:
            return
        # Tránh tự kích hoạt khi đang gọi lệnh quản lý t!ts
        low = message.content.strip().lower()
        if low.startswith(("t!ts ", "t!trascript ")):
            return

        for key, item in scripts.items():
            mode = item.get("mode", "exact")
            pattern = item.get("pattern", key)
            if _match_trigger(mode, pattern, message.content):
                await self._execute_script(message, key, item.get("script", ""))
                break

    @commands.group(name="trascript", aliases=["ts"], invoke_without_command=True)
    async def ts_group(self, ctx: commands.Context):
        """Quản lý TràScript (autoresponder & message scripting)."""
        await self.ts_help(ctx)

    @ts_group.command(name="add", aliases=["set"])
    async def ts_add(self, ctx: commands.Context, trigger: str, *, script: str):
        """Thêm hoặc cập nhật 1 trigger TràScript."""
        if not self._is_manager(ctx):
            return await ctx.send("Bạn cần quyền **Manage Server** để dùng lệnh này.")
        if not ctx.guild:
            return
        mode, pattern = _parse_mode(trigger)
        scripts = self._guild_scripts(ctx.guild.id)
        key = trigger.strip().lower()
        scripts[key] = {
            "mode": mode,
            "pattern": pattern,
            "script": script,
            "author_id": ctx.author.id,
            "updated_at": int(time.time()),
        }
        _save_data(self.data)
        await ctx.send(f"Đã lưu TràScript `{key}` (chế độ: **{mode}**).")

    @ts_group.command(name="del", aliases=["remove", "rm"])
    async def ts_del(self, ctx: commands.Context, *, trigger: str):
        """Xóa 1 trigger TràScript."""
        if not self._is_manager(ctx):
            return await ctx.send("Bạn cần quyền **Manage Server** để dùng lệnh này.")
        if not ctx.guild:
            return
        scripts = self._guild_scripts(ctx.guild.id)
        key = trigger.strip().lower()
        if key not in scripts:
            return await ctx.send(f"Không tìm thấy trigger `{key}`.")
        del scripts[key]
        _save_data(self.data)
        await ctx.send(f"Đã xóa trigger `{key}`.")

    @ts_group.command(name="list", aliases=["ls"])
    async def ts_list(self, ctx: commands.Context):
        """Xem danh sách trigger TràScript trong server."""
        if not ctx.guild:
            return
        scripts = self.data.get(str(ctx.guild.id), {})
        if not scripts:
            return await ctx.send("Server chưa có trigger TràScript nào. Dùng `t!ts add` để tạo.")
        lines = [f"• `{k}` ({v.get('mode', 'exact')})" for k, v in list(scripts.items())[:30]]
        em = discord.Embed(
            title=f"TràScript — {ctx.guild.name} ({len(scripts)})",
            description="\n".join(lines),
            color=COLOR_CELADON,
        )
        await ctx.send(embed=em)

    @ts_group.command(name="show", aliases=["view", "get"])
    async def ts_show(self, ctx: commands.Context, *, trigger: str):
        """Xem nội dung script gốc của 1 trigger."""
        if not ctx.guild:
            return
        item = self.data.get(str(ctx.guild.id), {}).get(trigger.strip().lower())
        if not item:
            return await ctx.send(f"Không tìm thấy trigger `{trigger}`.")
        code = item.get("script", "")
        await ctx.send(f"**`{trigger}`** ({item.get('mode', 'exact')}):\n```txt\n{code[:1800]}\n```")

    @ts_group.command(name="test", aliases=["preview", "run"])
    async def ts_test(self, ctx: commands.Context, *, script: str):
        """Chạy thử đoạn TràScript ngay tại đây (không lưu)."""
        if not self._is_manager(ctx):
            return await ctx.send("Bạn cần quyền **Manage Server** để dùng lệnh này.")
        await self._execute_script(ctx.message, "__test__", script)

    @ts_group.command(name="help")
    async def ts_help(self, ctx: commands.Context):
        """Hiển thị hướng dẫn cú pháp TràScript."""
        em = discord.Embed(
            title="🍵 TràScript — Hướng dẫn nhanh",
            description=(
                "**Quản lý:** `t!ts add <trigger> <script>` · `t!ts test <script>` · `t!ts list` · `t!ts show <t>` · `t!ts del <t>`\n"
                "**Chế độ trigger:** `exact:chào` · `contains:hello` · `starts:hi` · `regex:^alo+`"
            ),
            color=COLOR_GOLD,
        )
        em.add_field(
            name="Placeholder",
            value="`{user}` `{user.name}` `{user.mention}` `{user.id}` `{user.avatar}` `{server}` `{server.members}` `{channel.mention}` `{date}` `{time}` `{nl}`",
            inline=False,
        )
        em.add_field(
            name="Embed & Nút bấm",
            value=(
                "`{embed}` `{title:...}` `{desc:...}` `{color:celadon|gold|#hex}` `{footer:...}` `{thumb:url}` `{image:url}` `{field:Tên|Giá trị|true}`\n"
                "`{button:Tham gia|link|https://discord.gg/bF66fabeCU}`\n"
                "`{button:Lấy role|success|role:ID}` · `{button:Bấm xem|primary|reply:Xin chào!}`"
            ),
            inline=False,
        )
        em.add_field(
            name="Hành động & Logic",
            value=(
                "`{reply}` `{dm}` `{delete}` `{react:🍵}` `{send:#kênh}` `{addrole:ID}` `{removerole:ID}` `{require:ID}` `{cooldown:5}`\n"
                "`{random:a|b|c}` · `{set:k|v}` `{get:k}` · `{if:a==b|đúng|sai}`"
            ),
            inline=False,
        )
        await ctx.send(embed=em)


async def setup(bot: commands.Bot):
    await bot.add_cog(TraScriptCog(bot))
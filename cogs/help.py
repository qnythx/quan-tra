"""Lệnh help tương tác (chuyển trang + dropdown chọn lệnh, tách riêng Owner) cho Quán Trà."""

from typing import Dict, List, Optional, Tuple

import discord
from discord.ext import commands

OWNER_ID = 1278867909229285448
SUPPORT_URL = "https://discord.gg/bF66fabeCU"
PREFIX = "t!"

GROUP_MAP: Dict[str, Tuple[str, str]] = {
    "mod": ("Quản lý & Kiểm duyệt", "ModerationCog,AutoMod,RolesCog,ServerManageCog,HoneypotCog,StickyCog,WelcomeCog,PartnerCog,TicketCog,MemberCountCog,CountingCog"),
    "voice": ("Voice & Âm nhạc", "MusicCog,MusicExtras,VoiceMasterCog"),
    "eco": ("Kinh tế & Mini game", "EconomyCog,Bank,Quest,GiftcodeCog,MinigamesCog,WordChainCog,Quiz,Giveaway,TopWeek"),
    "fun": ("Giải trí", "FunExtra,FunToolsCog"),
    "life": ("Đời sống", "Life,Birthday,Remind,AFKCog,Tiện ích nhỏ"),
    "util": ("Tiện ích & Hỗ trợ", "UtilityCog,ProfileCog,BioLink,SnipeCog,TranslateCog,ImageGenCog,AICog,HelpCog,SettingsCog,NoPrefix,ShortUrl,Tell,MkLink,QR,Hammertime,NetCheck,KeyGen"),
}

OWNER_COGS = {
    "ShellCog", "FileManagerCog", "GitHubSyncCog", "CDN", "BotAdminCog",
    "Dashboard", "Khac", "BotAPI", "CodeCog", "TeaCode", "PreviewCog",
    "SendMailCog", "SetupBridge", "Shards", "SmartNoPrefix", "Stalk",
    "Status", "GlobalChat", "ForwardCog", "AnnounceCog", "LoggerCog",
    "BDFDCog", "UsernameCog", "Study", "StudyPost", "TKB", "AutoResponderCog",
    "JsonBackup", "OwnerFiles", "OwnerRelay", "OwnerVault", "OwnerCmdStat",
    "OwnerDbPeek", "OwnerSys", "OwnerGuilds", "OwnerAudit", "OwnerErrWatch", "CdnDrop", "OwnerBootLog", "OwnerSnap", "OwnerJbakCheck", "OwnerDocSync", "OwnerPipCheck", "OwnerEnvCheck", "OwnerFindCode", "OwnerMaint", "OwnerDevPanel", "OwnerAutoPilot", "GHAutoBackup", "GlobalCooldown",
}

OWNER_CMD_NAMES = {
    "apply", "updatezip", "autoapply", "applychannel", "setupapply",
    "setapplycat", "applycat", "autoapplyoff", "stopapply", "autoapplystatus",
    "code", "eval", "exec", "reload", "reloadall", "load", "unload",
    "shutdown", "restart", "sync", "noprefix", "noprefixoff", "noprefixlist",
    "add", "remove", "creategiftcode", "glowup", "wakelock", "cogs",
    "sh", "py", "tail", "sys", "shcat", "git", "startall",
    "api", "apiinfo", "apikey", "apitoggle",
    "ghsetup", "ghpush", "ghpull", "ghstatus", "ghcleanjson", "ghauto",
    "dtpinchannel", "phonepinsetup", "statusalert", "stream", "setstatus",
    "jbak", "fileget", "fget", "fileput", "fput", "relay", "vault", "vnote",
    "cmdstat", "dbpeek", "jpeek", "osys", "oguilds", "oaudit", "ew", "cdndrop", "bootlog", "snap", "jbakcheck", "odoc", "pipcheck", "envcheck", "grep", "errwatch", "maint", "devpanel", "autopilot", "ap", "cdwl", "ghbak",
    "ohelp", "ownerhelp", "devhelp",
}

_COG_TO_GROUP: Dict[str, str] = {}
for _gk, (_title, _csv) in GROUP_MAP.items():
    for _cname in _csv.split(","):
        if _cname.strip():
            _COG_TO_GROUP[_cname.strip().lower()] = _gk


def _is_owner_cmd(cmd: commands.Command) -> bool:
    if cmd.name.lower() in OWNER_CMD_NAMES or cmd.qualified_name.lower() in OWNER_CMD_NAMES:
        return True
    if cmd.cog_name in OWNER_COGS or cmd.cog_name is None:
        return True
    cog_low = (cmd.cog_name or "").lower()
    if cog_low in ("bot_admin", "code", "botapi", "github_sync", "githubsync", "filemanager", "codecog"):
        return True
    doc = (cmd.help or cmd.short_doc or "").strip().lower()
    if doc.startswith("(owner)") or doc.startswith("[owner]"):
        return True
    if any("is_owner" in getattr(chk, "__qualname__", "").lower() for chk in cmd.checks):
        return True
    return False


def _get_group_key(cmd: commands.Command) -> str:
    if _is_owner_cmd(cmd):
        return "owner"
    cog_name = cmd.cog_name
    if not cog_name:
        return "util"
    low = cog_name.lower()
    if low in _COG_TO_GROUP:
        return _COG_TO_GROUP[low]
    for k, g in _COG_TO_GROUP.items():
        if k in low or low in k:
            return g
    return "util"


TEA_COLOR = 0x2B2D31
OWNER_COLOR = 0x1E1F22


def _build_home_embed(
    author: discord.abc.User,
    total_cmds: int,
    user_count: int,
    owner_count: int,
    cog_count: int,
    page_count: int,
    prefix: str = PREFIX,
    pages: Optional[List[Tuple[str, str, List[commands.Command]]]] = None,
) -> discord.Embed:
    embed = discord.Embed(
        title="Danh sách lệnh",
        description=(
            f"Tiền tố máy chủ này: **`{prefix}`**  ·  **{user_count}** lệnh trên **{cog_count}** mục.\n"
            f"Tra cứu nhanh: `{prefix}help <tên lệnh hoặc từ khóa>` · "
            f"[Máy chủ hỗ trợ]({SUPPORT_URL})"
        ),
        color=TEA_COLOR,
    )
    if pages:
        for i, (_, title, cmds) in enumerate(pages, start=1):
            embed.add_field(
                name=f"{i}. {title}",
                value=f"{len(cmds)} lệnh",
                inline=True,
            )
    embed.set_footer(text="Quán Trà · Chọn mục bên dưới hoặc dùng nút Trước / Tiếp")
    return embed


def _build_category_embed(
    author: discord.abc.User,
    title: str,
    cmds: List[commands.Command],
    page_idx: int,
    total_pages: int,
    is_owner_cat: bool = False,
    prefix: str = PREFIX,
) -> discord.Embed:
    lines = []
    for c in cmds:
        doc = (c.short_doc or "Chưa có mô tả.").strip()
        lines.append(f"`{prefix}{c.name}` — {doc}")
    desc = "\n".join(lines) if lines else "Chưa có lệnh nào."
    if len(desc) > 3900:
        desc = desc[:3895].rsplit("\n", 1)[0] + "\n…"

    embed = discord.Embed(
        title=f"{title}  ·  {len(cmds)} lệnh",
        description=desc,
        color=OWNER_COLOR if is_owner_cat else TEA_COLOR,
    )
    embed.set_footer(text=f"Quán Trà · Mục {page_idx}/{total_pages}")
    return embed


def _build_cmd_embed(author: discord.abc.User, cmd: commands.Command, prefix: str = PREFIX) -> discord.Embed:
    usage = f"{prefix}{cmd.qualified_name}"
    if cmd.signature:
        usage += f" {cmd.signature}"
    desc = (cmd.help or cmd.short_doc or "Chưa có mô tả.").strip()
    is_own = _is_owner_cmd(cmd)
    embed = discord.Embed(
        title=f"Lệnh `{prefix}{cmd.qualified_name}`" + ("  [Owner]" if is_own else ""),
        description=desc,
        color=OWNER_COLOR if is_own else TEA_COLOR,
    )
    embed.add_field(name="Cú pháp", value=f"`{usage}`", inline=False)
    if cmd.aliases:
        embed.add_field(
            name="Tên gọi khác",
            value=", ".join(f"`{prefix}{a}`" for a in cmd.aliases),
            inline=True,
        )
    if cmd.cog_name:
        embed.add_field(name="Nhóm / Cog", value=f"`{cmd.cog_name}`", inline=True)
    embed.set_footer(text="Quán Trà")
    return embed


class CommandSelect(discord.ui.Select):
    def __init__(self, view: "HelpView", cmds: List[commands.Command]):
        options = [
            discord.SelectOption(
                label="quay lại",
                value="__back__",
                description="trở về danh sách lệnh tổng quát.",
                emoji="↩️",
            )
        ]
        for c in cmds[:24]:
            short = (c.short_doc or "Xem chi tiết lệnh.").strip()[:95]
            options.append(
                discord.SelectOption(
                    label=c.name[:95],
                    value=c.name,
                    description=short or "Xem chi tiết lệnh.",
                )
            )
        super().__init__(
            placeholder="chọn một lệnh để xem chi tiết",
            min_values=1,
            max_values=1,
            options=options,
            row=0,
        )
        self.help_view = view

    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.help_view.author.id:
            return await interaction.response.send_message(
                "Hãy tự gõ `t!help` để mở bảng của bạn nhé.", ephemeral=True
            )
        val = self.values[0]
        if val == "__back__":
            embed = self.help_view.current_embed()
            return await interaction.response.edit_message(embed=embed, view=self.help_view)
        cmd = self.help_view.bot.get_command(val)
        if not cmd:
            return await interaction.response.send_message(
                f"Không tìm thấy lệnh `{val}`.", ephemeral=True
            )
        await interaction.response.edit_message(
            embed=_build_cmd_embed(self.help_view.author, cmd),
            view=self.help_view,
        )


class HelpView(discord.ui.View):
    def __init__(
        self,
        bot: commands.Bot,
        author: discord.abc.User,
        pages: List[Tuple[str, str, List[commands.Command]]],
        total_cmds: int,
        user_count: int,
        owner_count: int,
        start_page: int = 0,
    ):
        super().__init__(timeout=180)
        self.bot = bot
        self.author = author
        self.pages = pages  # list of (key, title, cmds)
        self.total_cmds = total_cmds
        self.user_count = user_count
        self.owner_count = owner_count
        self.page = start_page  # 0 = home, 1..len(pages) = categories
        self._rebuild_components()

    def _rebuild_components(self):
        self.clear_items()
        if self.page > 0 and self.page <= len(self.pages):
            _, _, cmds = self.pages[self.page - 1]
            self.add_item(CommandSelect(self, cmds))

        prev_btn = discord.ui.Button(label="Trước", style=discord.ButtonStyle.secondary, row=1)
        prev_btn.callback = self._on_prev
        home_btn = discord.ui.Button(label="Mục lục", style=discord.ButtonStyle.primary, row=1)
        home_btn.callback = self._on_home
        next_btn = discord.ui.Button(label="Tiếp", style=discord.ButtonStyle.secondary, row=1)
        next_btn.callback = self._on_next

        self.add_item(prev_btn)
        self.add_item(home_btn)
        self.add_item(next_btn)

    def current_embed(self) -> discord.Embed:
        if self.page == 0:
            return _build_home_embed(
                self.author,
                self.total_cmds,
                self.user_count,
                self.owner_count,
                len(self.bot.cogs),
                len(self.pages),
                pages=self.pages,
            )
        gk, title, cmds = self.pages[self.page - 1]
        return _build_category_embed(
            self.author, title, cmds, self.page, len(self.pages), is_owner_cat=(gk == "owner")
        )

    async def _check_user(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author.id:
            await interaction.response.send_message(
                "Hãy tự gõ `t!help` để mở bảng của bạn nhé.", ephemeral=True
            )
            return False
        return True

    async def _on_prev(self, interaction: discord.Interaction):
        if not await self._check_user(interaction):
            return
        total = len(self.pages) + 1
        self.page = (self.page - 1) % total
        self._rebuild_components()
        await interaction.response.edit_message(embed=self.current_embed(), view=self)

    async def _on_home(self, interaction: discord.Interaction):
        if not await self._check_user(interaction):
            return
        self.page = 0
        self._rebuild_components()
        await interaction.response.edit_message(embed=self.current_embed(), view=self)

    async def _on_next(self, interaction: discord.Interaction):
        if not await self._check_user(interaction):
            return
        total = len(self.pages) + 1
        self.page = (self.page + 1) % total
        self._rebuild_components()
        await interaction.response.edit_message(embed=self.current_embed(), view=self)


class HelpCog(commands.Cog, name="HelpCog"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._orig_help = bot.remove_command("help")

    def cog_unload(self):
        if self._orig_help is not None:
            try:
                self.bot.add_command(self._orig_help)
            except Exception:
                pass

    def _collect_pages(self) -> Tuple[List[Tuple[str, str, List[commands.Command]]], int, int, int]:
        groups: Dict[str, List[commands.Command]] = {k: [] for k in GROUP_MAP}
        owner_list: List[commands.Command] = []
        seen = set()
        for cmd in sorted(self.bot.commands, key=lambda c: c.name):
            if cmd.hidden or cmd.name in seen:
                continue
            seen.add(cmd.name)
            gk = _get_group_key(cmd)
            groups.setdefault(gk, []).append(cmd)
        pages = [
            (gk, title, groups.get(gk, []))
            for gk, (title, _) in GROUP_MAP.items()
            if groups.get(gk)
        ]
        total = sum(len(cmds) for _, _, cmds in pages)
        owner_count = len(owner_list)
        return pages, total, total - owner_count, owner_count

    @commands.command(name="help", aliases=["h", "lenh", "commands"])
    async def help_cmd(self, ctx: commands.Context, *, query: Optional[str] = None):
        """Hiển thị toàn bộ hoặc chi tiết một lệnh của bot."""
        pages, total_cmds, user_count, owner_count = self._collect_pages()

        if query:
            raw = query.strip()
            low = raw.lower()
            q = low[len(PREFIX):] if low.startswith(PREFIX) else low

            # 1) Khớp đúng tên lệnh / alias (vd: t!help ping)
            found = self.bot.get_command(q)
            if found and (not _is_owner_cmd(found) or ctx.author.id == OWNER_ID):
                return await ctx.send(embed=_build_cmd_embed(ctx.author, found))

            # 2) Khớp tên nhóm (vd: t!help owner, t!help fun...)
            for idx, (gk, _, _) in enumerate(pages, 1):
                if q == gk:
                    view = HelpView(self.bot, ctx.author, pages, total_cmds, user_count, owner_count, start_page=idx)
                    return await ctx.send(embed=view.current_embed(), view=view)

            # 3) Tự động tìm gần đúng theo tên, alias, mô tả hoặc cog
            matches = [
                c for c in self.bot.commands
                if not c.hidden and (not _is_owner_cmd(c) or ctx.author.id == OWNER_ID) and (
                    q in c.name.lower()
                    or any(q in a.lower() for a in c.aliases)
                    or q in (c.short_doc or "").lower()
                    or q in (c.cog_name or "").lower()
                )
            ]
            if matches:
                lines = [
                    f"• {'👑 ' if _is_owner_cmd(c) else ''}`{PREFIX}{c.name}`"
                    + (f" — {(c.short_doc or '').strip()}" if (c.short_doc or "").strip() else "")
                    for c in sorted(matches, key=lambda x: x.name)[:20]
                ]
                embed = discord.Embed(
                    title=f"Kết quả cho `{raw}` ({len(matches)} lệnh)",
                    description="\n".join(lines)[:4000],
                    color=TEA_COLOR,
                )
                embed.set_footer(text=f"Quán Trà · Xem chi tiết: {PREFIX}help <tên lệnh>")
                return await ctx.send(embed=embed)

            return await ctx.send(
                embed=discord.Embed(
                    title="Không tìm thấy lệnh",
                    description=f"Không tìm thấy `{raw}`. Thử `{PREFIX}hotro {raw}` để hỏi AI nhé.",
                    color=TEA_COLOR,
                )
            )

        view = HelpView(self.bot, ctx.author, pages, total_cmds, user_count, owner_count, start_page=0)
        await ctx.send(embed=view.current_embed(), view=view)


    @commands.command(name="ohelp", aliases=["ownerhelp", "devhelp"], hidden=True)
    async def owner_help(self, ctx: commands.Context):
        """Danh sách lệnh Owner / hệ thống (chỉ Owner)."""
        if ctx.author.id != OWNER_ID and not (self.bot.owner_id and ctx.author.id == self.bot.owner_id):
            return
        grouped: Dict[str, List[str]] = {}
        for cmd in sorted(self.bot.commands, key=lambda c: (c.cog_name or "ZZZ", c.name)):
            if not _is_owner_cmd(cmd):
                continue
            grouped.setdefault(cmd.cog_name or "Khác", []).append(f"`{cmd.name}`")
        lines = [f"**{cg}:** " + ", ".join(cmds) for cg, cmds in grouped.items()]
        chunks: List[str] = []
        buf = ""
        for line in lines:
            if len(buf) + len(line) + 1 > 3800:
                chunks.append(buf)
                buf = line
            else:
                buf = (buf + "\n" + line).strip()
        if buf:
            chunks.append(buf)
        for i, chunk in enumerate(chunks, 1):
            emb = discord.Embed(
                title=f"Owner ({i}/{len(chunks)})" if len(chunks) > 1 else "Owner",
                description=chunk,
                color=OWNER_COLOR,
            )
            await ctx.send(embed=emb)


async def setup(bot: commands.Bot):
    await bot.add_cog(HelpCog(bot))
import asyncio
import io
import json
import os
import subprocess
import textwrap
import time
import traceback

import discord
from discord.ext import commands

OWNER_ID = 1278867909229285448
WORK_DIR = "/storage/emulated/0/quantra"
SENSITIVE_FILES = {
    ".env",
    "json/mail_accounts.json",
    "json/dashboard_config.json",
    "json/oauth_config.json",
    "json/bot_api_config.json",
    "json/github_config.json",
    "json/phone_battery.json",
}


class ShellCog(commands.Cog):
    """Bo lenh Termux & Dev chi danh rieng cho Owner."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._started_at = time.time()

    def _is_owner(self, uid: int) -> bool:
        return uid == OWNER_ID or uid == getattr(self.bot, "owner_id", None)

    async def _run_sh(self, cmd: str, timeout: int = 30) -> str:
        def _exec():
            return subprocess.run(
                cmd,
                shell=True,
                cwd=WORK_DIR,
                capture_output=True,
                text=True,
                timeout=timeout,
            )

        r = await asyncio.to_thread(_exec)
        out = (r.stdout or "") + (r.stderr or "")
        return out.strip() or "(xong, khong co output)"

    async def _send_out(self, ctx: commands.Context, text: str, lang: str = "sh"):
        text = str(text or "(trong)")
        if len(text) <= 1850:
            await ctx.send(f"```{lang}\n{text}\n```")
        else:
            fp = io.BytesIO(text.encode("utf-8", errors="replace"))
            await ctx.send(file=discord.File(fp, filename=f"output.{lang if lang in ('py','json','txt') else 'txt'}"))

    @commands.command(name="sh", aliases=["termux"])
    async def sh_cmd(self, ctx: commands.Context, *, cmd: str):
        """(Owner) Chay lenh bash/Termux trong /storage/emulated/0/quantra."""
        if not self._is_owner(ctx.author.id):
            return
        try:
            out = await self._run_sh(cmd, timeout=30)
        except subprocess.TimeoutExpired:
            out = "Timeout (qua 30s)."
        except Exception as e:
            out = f"Loi: {e}"
        await self._send_out(ctx, out, "sh")

    @commands.command(name="py", aliases=["eval"])
    async def py_cmd(self, ctx: commands.Context, *, code: str):
        """(Owner) Thuc thi Python truc tiep trong bot."""
        if not self._is_owner(ctx.author.id):
            return
        cleaned = code.strip()
        if cleaned.startswith("```") and cleaned.endswith("```"):
            lines = cleaned.splitlines()
            cleaned = "\n".join(lines[1:-1]) if len(lines) >= 2 else ""

        env = {
            "bot": self.bot,
            "ctx": ctx,
            "guild": ctx.guild,
            "channel": ctx.channel,
            "author": ctx.author,
            "discord": discord,
            "os": os,
            "json": json,
            "subprocess": subprocess,
            "asyncio": asyncio,
        }
        buf = io.StringIO()
        wrapped = "async def __qt_eval():\n" + textwrap.indent(cleaned or "return None", "    ")
        try:
            exec(wrapped, env)
            res = await env["__qt_eval"]()
            out = f"Return: {res!r}" if res is not None else "OK (no return value)"
        except Exception:
            out = traceback.format_exc()
        await self._send_out(ctx, out, "py")

    @commands.command(name="tail", aliases=["btail", "botlog"])
    async def tail_cmd(self, ctx: commands.Context, lines: int = 25, logfile: str = "bot.log"):
        """(Owner) Xem N dong cuoi cua bot.log (hoac mcp.log / vscode.log)."""
        if not self._is_owner(ctx.author.id):
            return
        lines = max(5, min(lines, 200))
        safe_log = os.path.basename(logfile)
        path = os.path.join(WORK_DIR, safe_log)
        if not os.path.isfile(path):
            return await ctx.send(f"❌ Khong thay `{safe_log}`.")
        out = await self._run_sh(f"tail -n {lines} {safe_log}")
        await self._send_out(ctx, out, "sh")

    @commands.command(name="sys", aliases=["termuxinfo", "services"])
    async def sys_cmd(self, ctx: commands.Context):
        """(Owner) Xem trang thai dich vu Termux, RAM, o dia, ping bot."""
        if not self._is_owner(ctx.author.id):
            return
        cmd = (
            "echo \"=== DICH VU ===\"; "
            "pgrep -f 'python.*main.py' >/dev/null && echo 'BOT (8081): ON' || echo 'BOT: OFF'; "
            "pgrep -f 'quantra_mcp.py' >/dev/null && echo 'MCP (8083): ON' || echo 'MCP: OFF'; "
            "pgrep -f 'code-server' >/dev/null && echo 'VSCode (8082): ON' || echo 'VSCode: OFF'; "
            "pgrep -x sshd >/dev/null && echo 'SSH (8022): ON' || echo 'SSH: OFF'; "
            "echo \"=== TAI NGUYEN ===\"; "
            "free -h 2>/dev/null | head -n 2; "
            "df -h /storage/emulated/0 2>/dev/null | tail -n 1"
        )
        out = await self._run_sh(cmd, timeout=15)
        up = int(time.time() - self._started_at)
        h, r = divmod(up, 3600)
        m, s = divmod(r, 60)
        ping_ms = round(self.bot.latency * 1000)
        em = discord.Embed(
            title="🖥️ Trạng thái Termux & Quán Trà",
            description=f"```sh\n{out}\n```",
            color=0x6E9E82,
        )
        em.set_footer(text=f"Ping: {ping_ms}ms · Guilds: {len(self.bot.guilds)} · ShellCog uptime: {h}h{m}m{s}s")
        await ctx.send(embed=em)

    @commands.command(name="shcat", aliases=["readf", "viewfile"])
    async def cat_cmd(self, ctx: commands.Context, rel_path: str):
        """(Owner) Doc file trong /storage/emulated/0/quantra."""
        if not self._is_owner(ctx.author.id):
            return
        norm = os.path.normpath(rel_path).replace("\\", "/")
        if norm.startswith("..") or os.path.isabs(norm):
            return await ctx.send("🚫 Chi duoc doc file ben trong thu muc bot.")
        if norm in SENSITIVE_FILES and ctx.guild is not None:
            return await ctx.send("🔒 File nhay cam — hay dung lenh nay trong DM rieng voi bot.")
        fp = os.path.join(WORK_DIR, norm)
        if not os.path.isfile(fp):
            return await ctx.send(f"❌ Khong thay file `{norm}`.")
        with open(fp, "r", encoding="utf-8", errors="replace") as f:
            txt = f.read()
        ext = os.path.splitext(norm)[1].lstrip(".") or "txt"
        await self._send_out(ctx, txt, ext if ext in ("py", "json", "sh", "html") else "txt")

    @commands.command(name="git")
    async def git_cmd(self, ctx: commands.Context, *, args: str = "status -sb"):
        """(Owner) Chay lenh git nhanh trong thu muc bot."""
        if not self._is_owner(ctx.author.id):
            return
        out = await self._run_sh(f"git {args}", timeout=30)
        await self._send_out(ctx, out, "sh")

    @commands.command(name="startall")
    async def startall_cmd(self, ctx: commands.Context):
        """(Owner) Goi start_all.sh de bat lai cac dich vu lo bi tat (MCP/VSCode/Tailscale)."""
        if not self._is_owner(ctx.author.id):
            return
        out = await self._run_sh("bash start_all.sh", timeout=30)
        await self._send_out(ctx, out, "sh")


async def setup(bot: commands.Bot):
    await bot.add_cog(ShellCog(bot))
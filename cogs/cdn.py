"""
cogs/cdn.py — Mini CDN 24/7 trên GitHub Pages cho Quán Trà Bot.
Dùng token + repo sẵn trong `json/github_config.json` để upload ảnh thẳng lên
`docs/cdn/<filename>` trên GitHub và trả link vĩnh viễn 24/7 (không phụ thuộc Termux):
- GitHub Pages: https://<user>.github.io/<repo>/cdn/<filename>
- Raw GitHub  : https://raw.githubusercontent.com/<user>/<repo>/<branch>/docs/cdn/<filename>

Lệnh:
- `t!cdn [tên]`       (đính kèm ảnh hoặc reply tin có ảnh) -> upload & trả link 24/7
- `t!cdn avt [@user]` -> upload avatar Discord hiện tại (link cố định `avt_<id>.<ext>`)
- `t!cdn list`        -> xem các ảnh đang lưu trong docs/cdn/
- `t!cdn del <tên>`   -> xoá ảnh khỏi docs/cdn/ trên GitHub
"""
from __future__ import annotations

import base64
import json
import os
import re
import time
from typing import Any

import aiohttp
import discord
from discord.ext import commands

GH_CFG_PATH = "json/github_config.json"
CDN_FOLDER = "docs/cdn"
COLOR_TEA = 0xC7A474
OWNER_ID = 1278867909229285448


def _load_gh_cfg() -> tuple[str, str, str]:
    cfg = json.load(open(GH_CFG_PATH, "r", encoding="utf-8"))
    repo = str(cfg["repo"]).strip()
    branch = str(cfg.get("branch") or "main").strip()
    token = str(cfg["token"]).strip()
    return repo, branch, token


def _build_urls(repo: str, branch: str, filename: str) -> tuple[str, str]:
    owner, name = repo.split("/", 1)
    pages_url = f"https://{owner}.github.io/{name}/cdn/{filename}"
    raw_url = f"https://raw.githubusercontent.com/{repo}/{branch}/{CDN_FOLDER}/{filename}"
    return pages_url, raw_url


def _safe_name(raw: str, ext: str) -> str:
    ext = ext.lower().lstrip(".")
    if ext not in ("png", "jpg", "jpeg", "gif", "webp"):
        ext = "png"
    base = re.sub(r"[^a-zA-Z0-9_\-]", "", (raw or "").strip()).lower()[:40]
    if not base:
        base = f"img_{int(time.time())}"
    return f"{base}.{ext}"


async def _gh_upload(rel_filename: str, data: bytes, message: str) -> tuple[bool, str, str, str]:
    repo, branch, token = _load_gh_cfg()
    path = f"{CDN_FOLDER}/{rel_filename}"
    api_url = f"https://api.github.com/repos/{repo}/contents/{path}"
    headers = {
        "Authorization": f"token {token}",
        "Accept": "application/vnd.github+json",
    }
    async with aiohttp.ClientSession(headers=headers) as s:
        sha = None
        async with s.get(api_url, params={"ref": branch}) as g:
            if g.status == 200:
                sha = (await g.json()).get("sha")
        payload: dict[str, Any] = {
            "message": message,
            "branch": branch,
            "content": base64.b64encode(data).decode("ascii"),
        }
        if sha:
            payload["sha"] = sha
        async with s.put(api_url, json=payload) as p:
            if p.status not in (200, 201):
                txt = (await p.text())[:160]
                return False, f"HTTP {p.status}: {txt}", "", ""
    pages_url, raw_url = _build_urls(repo, branch, rel_filename)
    return True, rel_filename, pages_url, raw_url


def _is_owner(ctx: commands.Context) -> bool:
    return ctx.author.id == OWNER_ID or ctx.author.id == (ctx.bot.owner_id or 0)


class CDNCog(commands.Cog, name="CDN"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.group(name="cdn", aliases=["imghost", "upanh"], invoke_without_command=True)
    async def cdn(self, ctx: commands.Context, custom_name: str | None = None):
        if not _is_owner(ctx):
            return await ctx.reply("❌ Chỉ chủ bot mới dùng được lệnh `t!cdn`.", mention_author=False)
        msg = ctx.message
        att = next((a for a in msg.attachments if (a.content_type or "").startswith("image/")), None)
        if not att and msg.reference and isinstance(msg.reference.resolved, discord.Message):
            att = next(
                (a for a in msg.reference.resolved.attachments if (a.content_type or "").startswith("image/")),
                None,
            )
        if not att:
            return await ctx.reply(
                "Đính kèm **ảnh** (hoặc reply tin nhắn có ảnh) kèm **`t!cdn [tên]`**.\n"
                "Dùng **`t!cdn avt`** để up avatar Discord của bạn lên GitHub 24/7!",
                mention_author=False,
            )
        if att.size > 8 * 1024 * 1024:
            return await ctx.reply("❌ Ảnh lớn hơn 8MB.", mention_author=False)

        ext = os.path.splitext(att.filename)[1] or ".png"
        fname = _safe_name(custom_name or os.path.splitext(att.filename)[0], ext)
        wait = await ctx.reply(f"⏳ Đang tải **`{fname}`** lên GitHub CDN...", mention_author=False)

        data = await att.read()
        ok, info, pages_url, raw_url = await _gh_upload(fname, data, f"cdn: upload {fname}")
        if not ok:
            return await wait.edit(content=f"❌ Lỗi upload: `{info}`")

        e = discord.Embed(title=f"✅ Đã up lên GitHub CDN — `{fname}`", color=COLOR_TEA)
        e.add_field(name="Link dùng ngay (24/7)", value=f"`{raw_url}`\n[Mở ảnh]({raw_url})", inline=False)
        e.add_field(name="Link GitHub Pages (~30s build)", value=f"`{pages_url}`\n[Mở ảnh]({pages_url})", inline=False)
        e.set_thumbnail(url=raw_url)
        await wait.edit(content=None, embed=e)

    @cdn.command(name="avt", aliases=["avatar"])
    async def cdn_avt(self, ctx: commands.Context, member: discord.Member | discord.User | None = None):
        if not _is_owner(ctx):
            return await ctx.reply("❌ Chỉ chủ bot mới dùng được lệnh `t!cdn`.", mention_author=False)
        target = member or ctx.author
        ext = "gif" if target.display_avatar.is_animated() else "png"
        fname = f"avt_{target.id}.{ext}"
        wait = await ctx.reply(f"⏳ Đang lưu avatar của **{target.display_name}** lên GitHub (`{fname}`)...", mention_author=False)

        data = await target.display_avatar.with_size(512).read()
        ok, info, pages_url, raw_url = await _gh_upload(fname, data, f"cdn: update avatar {target.id}")
        if not ok:
            return await wait.edit(content=f"❌ Lỗi upload: `{info}`")

        e = discord.Embed(title=f"✅ Avatar CDN 24/7 — {target.display_name}", color=COLOR_TEA)
        e.add_field(name="Link Raw (dùng ngay)", value=f"`{raw_url}`\n[Mở ảnh]({raw_url})", inline=False)
        e.add_field(name="Link Pages (đẹp & nhanh)", value=f"`{pages_url}`\n[Mở ảnh]({pages_url})", inline=False)
        e.set_thumbnail(url=raw_url)
        e.set_footer(text="Đổi avatar sau này chỉ cần gõ lại t!cdn avt — link giữ nguyên 100%.")
        await wait.edit(content=None, embed=e)

    @cdn.command(name="list", aliases=["ls"])
    async def cdn_list(self, ctx: commands.Context):
        if not _is_owner(ctx):
            return
        repo, branch, token = _load_gh_cfg()
        headers = {"Authorization": f"token {token}", "Accept": "application/vnd.github+json"}
        async with aiohttp.ClientSession(headers=headers) as s:
            async with s.get(f"https://api.github.com/repos/{repo}/contents/{CDN_FOLDER}", params={"ref": branch}) as r:
                if r.status == 404:
                    return await ctx.reply("Chưa có ảnh nào trong `docs/cdn/`.", mention_author=False)
                if r.status != 200:
                    return await ctx.reply(f"❌ HTTP {r.status}", mention_author=False)
                items = await r.json()
        lines = []
        for it in items[:25]:
            nm = it.get("name", "")
            pu, ru = _build_urls(repo, branch, nm)
            lines.append(f"• **`{nm}`** — [Pages]({pu}) | [Raw]({ru})")
        e = discord.Embed(title=f"🖼️ GitHub CDN ({len(items)} ảnh)", description="\n".join(lines) or "Trống.", color=COLOR_TEA)
        await ctx.reply(embed=e, mention_author=False)

    @cdn.command(name="del", aliases=["rm", "xoa"])
    async def cdn_del(self, ctx: commands.Context, filename: str):
        if not _is_owner(ctx):
            return
        repo, branch, token = _load_gh_cfg()
        api_url = f"https://api.github.com/repos/{repo}/contents/{CDN_FOLDER}/{filename.strip()}"
        headers = {"Authorization": f"token {token}", "Accept": "application/vnd.github+json"}
        async with aiohttp.ClientSession(headers=headers) as s:
            async with s.get(api_url, params={"ref": branch}) as g:
                if g.status != 200:
                    return await ctx.reply(f"Không tìm thấy `{filename}` ({g.status}).", mention_author=False)
                sha = (await g.json())["sha"]
            async with s.delete(api_url, json={"message": f"cdn: delete {filename}", "sha": sha, "branch": branch}) as d:
                await ctx.reply(f"🗑️ Đã xoá **`{filename}`** (`{d.status}`).", mention_author=False)


async def setup(bot: commands.Bot):
    await bot.add_cog(CDNCog(bot))
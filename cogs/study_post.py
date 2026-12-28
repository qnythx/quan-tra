"""
cogs/study_post.py — Lệnh `t!dangbai` đăng tài liệu vào diễn đàn #tài-liệu (1580939776964427868).
- Đính kèm ảnh / PDF / .zip (hoặc reply tin nhắn có file) rồi gõ `t!dangbai`.
- Bot mở form hỏi:
  1. Môn học (dùng làm tiêu đề bài đăng trong #tài-liệu)
  2. Tên / mô tả tài liệu (tuỳ chọn)
- Tự giải nén .zip nếu có ảnh bên trong, up ảnh lên GitHub CDN (`cogs/cdn.py`),
  tạo bài đăng (hoặc gửi vào bài đăng trùng tên môn nếu có), và lưu vào `study_data.json`.
"""
from __future__ import annotations

import io
import os
import uuid
import zipfile
from datetime import datetime, timezone, timedelta

import discord
from discord.ext import commands

FORUM_ID = 1580939776964427868
OWNER_ID = 1278867909229285448
IMG_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif")
COLOR_TEA = 0xC7A474
VN_TZ = timezone(timedelta(hours=7))


def _today_vn() -> str:
    return datetime.now(VN_TZ).strftime("%d/%m/%Y")


class StudyPostModal(discord.ui.Modal, title="Đăng tài liệu học tập"):
    subject = discord.ui.TextInput(
        label="Môn học (tên bài đăng)",
        placeholder="VD: GDCD, Toán, Ngữ văn, Tiếng Anh...",
        max_length=80,
        required=True,
    )
    note = discord.ui.TextInput(
        label="Tên tài liệu / mô tả (tuỳ chọn)",
        placeholder="VD: Bài 1 đến Bài 7 - Ôn tập HK1",
        style=discord.TextStyle.paragraph,
        max_length=1500,
        required=False,
    )

    def __init__(self, bot: commands.Bot, author_id: int, raw_files: list[tuple[str, bytes]], parent_view: "StudyPostView"):
        super().__init__()
        self.bot = bot
        self.author_id = author_id
        self.raw_files = raw_files
        self.parent_view = parent_view

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        subj = str(self.subject.value).strip()[:80]
        note_txt = str(self.note.value or "").strip()

        forum = self.bot.get_channel(FORUM_ID)
        if not isinstance(forum, discord.ForumChannel):
            try:
                forum = await self.bot.fetch_channel(FORUM_ID)
            except Exception:
                return await interaction.followup.send("❌ Không tìm thấy kênh diễn đàn `#tài-liệu`.", ephemeral=True)

        # Upload images to GitHub CDN (if cogs.cdn is loaded)
        cdn_urls: list[str] = []
        discord_files: list[discord.File] = []
        for fname, data in self.raw_files[:10]:
            discord_files.append(discord.File(io.BytesIO(data), filename=fname))
            ext = os.path.splitext(fname)[1].lower()
            if ext in IMG_EXTS and len(data) <= 8 * 1024 * 1024:
                try:
                    from cogs.cdn import _gh_upload, _safe_name
                    base = os.path.splitext(fname)[0]
                    cname = _safe_name(f"study_{subj}_{base}_{uuid.uuid4().hex[:4]}", ext)
                    ok, _, _, raw_url = await _gh_upload(cname, data, f"cdn: {cname}")
                    if ok and raw_url:
                        cdn_urls.append(raw_url)
                except Exception:
                    pass

        content_lines = [f"📚 **{subj}**"]
        if note_txt:
            content_lines.append(note_txt)
        if cdn_urls:
            content_lines.append(f"☁️ Đã lưu **{len(cdn_urls)}** ảnh lên GitHub CDN 24/7.")
        body_text = "\n".join(content_lines)[:1900]

        # Post into existing thread with same subject name (case-insensitive) or create a new one
        target_thread: discord.Thread | None = None
        for th in forum.threads:
            if th.name.strip().lower() == subj.lower():
                target_thread = th
                break

        try:
            if target_thread is not None:
                await target_thread.send(content=body_text, files=discord_files)
                jump_url = target_thread.jump_url
                action_label = "đã thêm vào bài đăng có sẵn"
            else:
                tw = await forum.create_thread(name=subj, content=body_text, files=discord_files)
                target_thread = tw.thread
                jump_url = tw.thread.jump_url
                action_label = "đã tạo bài đăng mới"
        except Exception as e:
            return await interaction.followup.send(f"❌ Lỗi khi đăng vào `#tài-liệu`: `{e}`", ephemeral=True)

        # Save metadata into StudyCog (study_data.json)
        study_cog = self.bot.get_cog("Study")
        if study_cog is not None:
            try:
                ud = study_cog.get_user_data(self.author_id)
                ud["docs"].insert(
                    0,
                    {
                        "id": uuid.uuid4().hex[:8],
                        "title": (note_txt.splitlines()[0][:120] if note_txt else f"{subj} ({len(self.raw_files)} tệp)"),
                        "subject": subj[:50],
                        "term": "Học kì 1",
                        "exam": "Thường xuyên",
                        "kind": "Tự luận",
                        "link": cdn_urls[0] if cdn_urls else jump_url,
                        "content": (note_txt + ("\n" if note_txt and len(cdn_urls) > 1 else "") + "\n".join(cdn_urls[1:])).strip(),
                        "local_files": [],
                        "date": _today_vn(),
                    },
                )
                study_cog.save()
            except Exception:
                pass

        self.parent_view.disable_all()
        await interaction.followup.send(
            f"✅ **{subj}** — {action_label} ({len(discord_files)} tệp, {len(cdn_urls)} ảnh CDN).\n"
            f"👉 Xem bài đăng: {jump_url}",
            ephemeral=True,
        )


class StudyPostView(discord.ui.View):
    def __init__(self, bot: commands.Bot, author_id: int, raw_files: list[tuple[str, bytes]]):
        super().__init__(timeout=300)
        self.bot = bot
        self.author_id = author_id
        self.raw_files = raw_files

    def disable_all(self):
        for item in self.children:
            if isinstance(item, discord.ui.Button):
                item.disabled = True

    @discord.ui.button(label="Điền môn & đăng bài", emoji="📝", style=discord.ButtonStyle.success)
    async def open_modal(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.author_id and interaction.user.id != OWNER_ID:
            return await interaction.response.send_message("❌ Chỉ người gọi lệnh mới bấm được nút này.", ephemeral=True)
        await interaction.response.send_modal(StudyPostModal(self.bot, self.author_id, self.raw_files, self))

    @discord.ui.button(label="Huỷ", emoji="✖️", style=discord.ButtonStyle.secondary)
    async def cancel_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.author_id and interaction.user.id != OWNER_ID:
            return await interaction.response.send_message("❌ Chỉ người gọi lệnh mới bấm được nút này.", ephemeral=True)
        self.disable_all()
        await interaction.response.edit_message(content="Đã huỷ đăng bài.", embed=None, view=self)


class StudyPostCog(commands.Cog, name="StudyPost"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.command(name="dangbai", aliases=["posttl", "tlpost", "dbai"])
    async def dangbai(self, ctx: commands.Context):
        """Đính kèm ảnh/tệp/.zip (hoặc reply tin có tệp) để bot hỏi môn & đăng vào #tài-liệu."""
        atts = list(ctx.message.attachments)
        if not atts and ctx.message.reference and isinstance(ctx.message.reference.resolved, discord.Message):
            atts = list(ctx.message.reference.resolved.attachments)
        if not atts:
            return await ctx.reply(
                "Đính kèm **ảnh / PDF / file `.zip`** (hoặc reply tin có file) rồi gõ **`t!dangbai`** nhé!",
                mention_author=False,
            )

        raw_files: list[tuple[str, bytes]] = []
        for att in atts:
            data = await att.read()
            fn = os.path.basename(att.filename or "file.bin")
            if fn.lower().endswith(".zip"):
                try:
                    with zipfile.ZipFile(io.BytesIO(data)) as z:
                        for name in sorted(z.namelist()):
                            if name.endswith("/") or name.startswith("__MACOSX"):
                                continue
                            base = os.path.basename(name)
                            if base:
                                raw_files.append((base, z.read(name)))
                except Exception:
                    raw_files.append((fn, data))
            else:
                raw_files.append((fn, data))

        if not raw_files:
            return await ctx.reply("❌ Không đọc được tệp hợp lệ nào.", mention_author=False)

        emb = discord.Embed(
            title="📚 Chuẩn bị đăng vào #tài-liệu",
            description=(
                f"Đã nhận **{len(raw_files)}** tệp"
                + (" (tối đa **10 tệp** mỗi lần đăng)." if len(raw_files) > 10 else ".")
                + "\nBấm nút bên dưới để nhập **tên môn** và **mô tả**!"
            ),
            color=COLOR_TEA,
        )
        view = StudyPostView(self.bot, ctx.author.id, raw_files)
        await ctx.reply(embed=emb, view=view, mention_author=False)


async def setup(bot: commands.Bot):
    await bot.add_cog(StudyPostCog(bot))
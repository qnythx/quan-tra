from __future__ import annotations

import io
import os
import re

import discord
from discord.ext import commands

ROOT_DIR = os.path.realpath(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _strip_codeblock(text: str) -> str:
    s = text.strip()
    if s.startswith("```") and s.endswith("```"):
        lines = s.splitlines()
        if len(lines) >= 2:
            return "\n".join(lines[1:-1])
    return text


class ReplaceContentModal(discord.ui.Modal, title="Sửa nội dung file"):
    find_input = discord.ui.TextInput(
        label="Đoạn cũ cần thay (để trống = ghi đè toàn bộ)",
        style=discord.TextStyle.paragraph,
        required=False,
        max_length=1500,
    )
    replace_input = discord.ui.TextInput(
        label="Nội dung mới",
        style=discord.TextStyle.paragraph,
        required=True,
        max_length=2000,
    )

    def __init__(self, cog: "FileManagerCog", full_path: str, rel_path: str):
        super().__init__()
        self.cog = cog
        self.full_path = full_path
        self.rel_path = rel_path

    async def on_submit(self, interaction: discord.Interaction):
        old_part = self.find_input.value
        new_part = self.replace_input.value
        if old_part:
            try:
                with open(self.full_path, "r", encoding="utf-8") as f:
                    content = f.read()
            except Exception as e:
                return await interaction.response.send_message(f"❌ Không đọc được file: `{e}`", ephemeral=True)
            if old_part not in content:
                return await interaction.response.send_message("❌ Không tìm thấy đoạn văn bản cần thay trong file.", ephemeral=True)
            updated = content.replace(old_part, new_part, 1)
            with open(self.full_path, "w", encoding="utf-8") as f:
                f.write(updated)
            await interaction.response.send_message(f"✅ Đã thay thế 1 đoạn trong `{self.rel_path}`.", ephemeral=True)
        else:
            os.makedirs(os.path.dirname(self.full_path) or ROOT_DIR, exist_ok=True)
            with open(self.full_path, "w", encoding="utf-8") as f:
                f.write(new_part)
            await interaction.response.send_message(f"✅ Đã ghi đè toàn bộ nội dung `{self.rel_path}`.", ephemeral=True)


class EditFileLaunchView(discord.ui.View):
    def __init__(self, cog: "FileManagerCog", owner_id: int, full_path: str, rel_path: str):
        super().__init__(timeout=120)
        self.cog = cog
        self.owner_id = owner_id
        self.full_path = full_path
        self.rel_path = rel_path

    @discord.ui.button(label="Mở khung sửa nội dung", emoji="✏️", style=discord.ButtonStyle.primary)
    async def btn_open(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("❌ Chỉ Owner mới dùng được.", ephemeral=True)
        await interaction.response.send_modal(ReplaceContentModal(self.cog, self.full_path, self.rel_path))


class DeleteConfirmView(discord.ui.View):
    def __init__(self, owner_id: int, full_path: str, rel_path: str):
        super().__init__(timeout=45)
        self.owner_id = owner_id
        self.full_path = full_path
        self.rel_path = rel_path

    @discord.ui.button(label="Xác nhận xóa", emoji="🗑️", style=discord.ButtonStyle.danger)
    async def btn_confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("❌ Chỉ Owner mới được xóa.", ephemeral=True)
        if not os.path.exists(self.full_path):
            return await interaction.response.edit_message(content=f"ℹ️ File `{self.rel_path}` không còn tồn tại.", view=None)
        try:
            os.remove(self.full_path)
            await interaction.response.edit_message(content=f"🗑️ Đã xóa vĩnh viễn `{self.rel_path}`.", view=None)
        except Exception as e:
            await interaction.response.edit_message(content=f"❌ Lỗi khi xóa `{self.rel_path}`: `{e}`", view=None)

    @discord.ui.button(label="Hủy", emoji="❌", style=discord.ButtonStyle.secondary)
    async def btn_cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("❌ Chỉ Owner mới dùng được.", ephemeral=True)
        await interaction.response.edit_message(content="❎ Đã hủy thao tác xóa file.", view=None)


class FileManagerCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    def _is_owner(self, ctx) -> bool:
        if self.bot.owner_id is not None and ctx.author.id == self.bot.owner_id:
            return True
        if self.bot.owner_ids is not None and ctx.author.id in self.bot.owner_ids:
            return True
        return False

    @staticmethod
    def _safe_path(rel_path: str) -> tuple[str | None, str]:
        cleaned = rel_path.strip().strip("`\"'").lstrip("/\\")
        if not cleaned:
            return ROOT_DIR, "."
        full = os.path.realpath(os.path.join(ROOT_DIR, cleaned))
        if full != ROOT_DIR and not full.startswith(ROOT_DIR + os.sep):
            return None, cleaned
        rel = os.path.relpath(full, ROOT_DIR).replace("\\", "/")
        return full, rel

    @commands.command(name="ls", aliases=["dir", "files"])
    async def list_files(self, ctx, *, folder: str = "."):
        """(Owner) Liệt kê file và thư mục trong bot."""
        if not self._is_owner(ctx):
            return
        full, rel = self._safe_path(folder)
        if not full or not os.path.isdir(full):
            return await ctx.send(f"❌ Không tìm thấy thư mục `{folder}`.")
        entries = sorted(os.listdir(full))
        dirs = [f"📁 `{e}/`" for e in entries if os.path.isdir(os.path.join(full, e))]
        files = []
        for e in entries:
            fp = os.path.join(full, e)
            if os.path.isfile(fp):
                sz = os.path.getsize(fp)
                s_str = f"{sz / 1024:.1f}KB" if sz >= 1024 else f"{sz}B"
                files.append(f"📄 `{e}` ({s_str})")
        lines = dirs + files
        if not lines:
            return await ctx.send(f"📂 Thư mục `{rel}` đang trống.")
        text = f"📂 **Thư mục `{rel}` ({len(lines)} mục):**\n" + "\n".join(lines[:45])
        if len(lines) > 45:
            text += f"\n... và {len(lines) - 45} mục khác."
        await ctx.send(text)

    @commands.command(name="viewfile", aliases=["cat", "readfile"])
    async def view_file(self, ctx, path: str, start_line: int = 1, end_line: int = 60):
        """(Owner) Xem nội dung file: t!viewfile <đường_dẫn> [từ_dòng] [đến_dòng]"""
        if not self._is_owner(ctx):
            return
        full, rel = self._safe_path(path)
        if not full or not os.path.isfile(full):
            return await ctx.send(f"❌ Không tìm thấy file `{path}`.")
        try:
            with open(full, "r", encoding="utf-8") as f:
                all_lines = f.read().splitlines()
        except Exception:
            return await ctx.send("ℹ️ File nhị phân hoặc không đọc được dạng text. Dùng `t!getfile` để tải về.", file=discord.File(full))

        total = len(all_lines)
        s = max(1, start_line)
        e = min(total, max(s, end_line))
        snippet = "\n".join(f"{idx:>4}: {all_lines[idx - 1]}" for idx in range(s, e + 1))
        if len(snippet) > 1800:
            buf = io.BytesIO(snippet.encode("utf-8"))
            return await ctx.send(
                f"📄 `{rel}` (dòng {s}–{e} / {total}):",
                file=discord.File(buf, filename=f"{os.path.basename(rel)}.txt"),
            )
        await ctx.send(f"📄 **`{rel}`** (dòng {s}–{e} / {total}):\n```py\n{snippet or '(trống)'}\n```")

    @commands.command(name="getfile", aliases=["dlfile"])
    async def get_file(self, ctx, *, path: str):
        """(Owner) Tải file từ bot về Discord."""
        if not self._is_owner(ctx):
            return
        full, rel = self._safe_path(path)
        if not full or not os.path.isfile(full):
            return await ctx.send(f"❌ Không tìm thấy file `{path}`.")
        await ctx.send(f"📎 File `{rel}`:", file=discord.File(full))

    @commands.command(name="addfile", aliases=["createfile", "writefile"])
    async def add_file(self, ctx, path: str, *, content: str = None):
        """(Owner) Thêm/tạo file mới (gõ nội dung hoặc đính kèm file): t!addfile <đường_dẫn> [nội_dung]"""
        if not self._is_owner(ctx):
            return
        full, rel = self._safe_path(path)
        if not full:
            return await ctx.send("❌ Đường dẫn không hợp lệ.")
        os.makedirs(os.path.dirname(full) or ROOT_DIR, exist_ok=True)

        if ctx.message.attachments:
            raw = await ctx.message.attachments[0].read()
            with open(full, "wb") as f:
                f.write(raw)
            return await ctx.send(f"✅ Đã lưu file đính kèm vào `{rel}` ({len(raw)} bytes).")

        text = _strip_codeblock(content or "")
        with open(full, "w", encoding="utf-8") as f:
            f.write(text)
        await ctx.send(f"✅ Đã tạo/ghi file `{rel}` ({len(text)} ký tự).")

    @commands.command(name="appendfile", aliases=["addcontent"])
    async def append_file(self, ctx, path: str, *, content: str = None):
        """(Owner) Thêm nội dung vào cuối file: t!appendfile <đường_dẫn> <nội_dung>"""
        if not self._is_owner(ctx):
            return
        full, rel = self._safe_path(path)
        if not full:
            return await ctx.send("❌ Đường dẫn không hợp lệ.")

        if ctx.message.attachments:
            raw = await ctx.message.attachments[0].read()
            add_text = raw.decode("utf-8", errors="ignore")
        elif content is not None:
            add_text = _strip_codeblock(content)
        else:
            return await ctx.send("❌ Cần nhập nội dung hoặc đính kèm file text để thêm.")

        os.makedirs(os.path.dirname(full) or ROOT_DIR, exist_ok=True)
        prefix = ""
        if os.path.exists(full) and os.path.getsize(full) > 0:
            with open(full, "rb") as f:
                f.seek(-1, os.SEEK_END)
                if f.read(1) != b"\n":
                    prefix = "\n"
        with open(full, "a", encoding="utf-8") as f:
            f.write(prefix + add_text + "\n")
        await ctx.send(f"➕ Đã thêm nội dung vào cuối `{rel}`.")

    @commands.command(name="editfile", aliases=["replacefile"])
    async def edit_file(self, ctx, path: str, *, spec: str = None):
        """(Owner) Sửa file: đính kèm file để thay cả file, hoặc `t!editfile <file> <cũ> ||| <mới>`."""
        if not self._is_owner(ctx):
            return
        full, rel = self._safe_path(path)
        if not full:
            return await ctx.send("❌ Đường dẫn không hợp lệ.")

        if ctx.message.attachments:
            os.makedirs(os.path.dirname(full) or ROOT_DIR, exist_ok=True)
            raw = await ctx.message.attachments[0].read()
            with open(full, "wb") as f:
                f.write(raw)
            return await ctx.send(f"✅ Đã thay thế toàn bộ file `{rel}` bằng file mới ({len(raw)} bytes).")

        if not os.path.isfile(full):
            return await ctx.send(f"❌ Không tìm thấy file `{rel}`.")

        if not spec:
            return await ctx.send(
                f"✏️ Bấm nút bên dưới để sửa `{rel}`, hoặc gõ:\n`t!editfile {rel} đoạn_cũ ||| đoạn_mới`",
                view=EditFileLaunchView(self, ctx.author.id, full, rel),
            )

        clean_spec = _strip_codeblock(spec)
        if "|||" not in clean_spec:
            return await ctx.send("❌ Dùng dấu `|||` để ngăn cách đoạn cũ và mới. VD: `t!editfile a.txt cũ ||| mới`")

        old_part, new_part = clean_spec.split("|||", 1)
        old_part = old_part.strip("\r\n")
        new_part = new_part.strip("\r\n")
        with open(full, "r", encoding="utf-8") as f:
            content = f.read()
        if old_part not in content:
            return await ctx.send(f"❌ Không tìm thấy đoạn cần sửa trong `{rel}`.")
        updated = content.replace(old_part, new_part, 1)
        with open(full, "w", encoding="utf-8") as f:
            f.write(updated)
        await ctx.send(f"✅ Đã sửa nội dung trong `{rel}`.")

    @commands.command(name="delcontent", aliases=["rmcontent", "delline"])
    async def del_content(self, ctx, path: str, *, target: str):
        """(Owner) Xóa nội dung trong file: theo dòng (`10` hoặc `10-20`), `all` (xóa trắng), hoặc chuỗi chữ."""
        if not self._is_owner(ctx):
            return
        full, rel = self._safe_path(path)
        if not full or not os.path.isfile(full):
            return await ctx.send(f"❌ Không tìm thấy file `{path}`.")

        t = _strip_codeblock(target).strip()
        if t.lower() == "all":
            with open(full, "w", encoding="utf-8") as f:
                f.write("")
            return await ctx.send(f"🧹 Đã xóa trắng toàn bộ nội dung của `{rel}`.")

        with open(full, "r", encoding="utf-8") as f:
            raw_text = f.read()

        # Xóa theo số dòng: "5" hoặc "5-12"
        m = re.fullmatch(r"(\d+)(?:\s*-\s*(\d+))?", t)
        if m:
            lines = raw_text.splitlines(keepends=True)
            s = int(m.group(1))
            e = int(m.group(2)) if m.group(2) else s
            if s < 1 or e < s or s > len(lines):
                return await ctx.send(f"❌ Khoảng dòng không hợp lệ (file hiện có {len(lines)} dòng).")
            e = min(e, len(lines))
            kept = lines[: s - 1] + lines[e:]
            with open(full, "w", encoding="utf-8") as f:
                f.writelines(kept)
            return await ctx.send(f"🗑️ Đã xóa dòng **{s}–{e}** trong `{rel}` (còn {len(kept)} dòng).")

        if t not in raw_text:
            return await ctx.send(f"❌ Không tìm thấy đoạn nội dung cần xóa trong `{rel}`.")
        cnt = raw_text.count(t)
        updated = raw_text.replace(t, "")
        with open(full, "w", encoding="utf-8") as f:
            f.write(updated)
        await ctx.send(f"🗑️ Đã xóa **{cnt}** đoạn khớp trong `{rel}`.")

    @commands.command(name="delfile", aliases=["rmfile", "deletefile"])
    async def del_file(self, ctx, *, path: str):
        """(Owner) Xóa file (có nút xác nhận an toàn)."""
        if not self._is_owner(ctx):
            return
        full, rel = self._safe_path(path)
        if not full or not os.path.isfile(full):
            return await ctx.send(f"❌ Không tìm thấy file `{path}`.")
        await ctx.send(
            f"⚠️ Bạn chắc chắn muốn xóa file **`{rel}`**?",
            view=DeleteConfirmView(ctx.author.id, full, rel),
        )


async def setup(bot):
    await bot.add_cog(FileManagerCog(bot))

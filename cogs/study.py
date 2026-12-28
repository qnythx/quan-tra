import asyncio
import base64
import datetime
import io
import json
import os
import uuid
from typing import Optional

import discord
from discord.ext import commands

try:
    from google import genai
except ImportError:
    genai = None

STUDY_FILE = "json/study_data.json"
STUDY_FILES_DIR = "study_files"
DEFAULT_SUBJECTS = [
    "Toán", "Ngữ văn", "Tiếng Anh", "KHTN", "Vật lí", "Hóa học", "Sinh học",
    "Lịch sử & Địa lí", "Lịch sử", "Địa lí", "GDCD", "Tin học", "Công nghệ",
    "Âm nhạc", "Mỹ thuật", "Giáo dục thể chất", "Hoạt động trải nghiệm", "Khác",
]


def _today_str() -> str:
    tz = datetime.timezone(datetime.timedelta(hours=7))
    return datetime.datetime.now(tz).strftime("%Y-%m-%d")


class AddDocModal(discord.ui.Modal, title="📄 Lưu tài liệu / bài học"):
    doc_title = discord.ui.TextInput(label="Tên tài liệu / bài học", placeholder="VD: Tự luận Vật Lý cuối HK1", max_length=120)
    doc_subject = discord.ui.TextInput(label="Môn học", placeholder="Toán, Vật lí, Tiếng Anh...", default="Toán", max_length=50)
    doc_meta = discord.ui.TextInput(
        label="Kì | Đợt | Dạng",
        placeholder="Học kì 1 | Cuối kì | Tự luận",
        default="Học kì 1 | Thường xuyên | Tự luận",
        required=False,
        max_length=100,
    )
    doc_link = discord.ui.TextInput(label="Link tài liệu (nếu có)", placeholder="https://...", required=False, max_length=400)
    doc_content = discord.ui.TextInput(
        label="Nội dung / ghi chú / đề bài / đáp án",
        style=discord.TextStyle.paragraph,
        required=False,
        max_length=2000,
    )

    def __init__(self, view: "StudyHubView"):
        super().__init__()
        self.hub = view

    async def on_submit(self, interaction: discord.Interaction):
        parts = [p.strip() for p in (self.doc_meta.value or "").split("|")]
        term = parts[0] if len(parts) > 0 and parts[0] else "Học kì 1"
        exam = parts[1] if len(parts) > 1 and parts[1] else "Thường xuyên"
        kind = parts[2] if len(parts) > 2 and parts[2] else "Tự luận"

        udata = self.hub.cog.get_user_data(self.hub.user_id)
        udata["docs"].insert(
            0,
            {
                "id": uuid.uuid4().hex[:8],
                "title": self.doc_title.value.strip(),
                "subject": self.doc_subject.value.strip() or "Khác",
                "term": term,
                "exam": exam,
                "kind": kind,
                "link": self.doc_link.value.strip(),
                "content": self.doc_content.value.strip(),
                "local_files": [],
                "date": _today_str(),
            },
        )
        self.hub.cog.save()
        self.hub.refresh_components()
        await interaction.response.edit_message(embed=self.hub.build_embed(), view=self.hub)


class SearchDocModal(discord.ui.Modal, title="🔍 Tìm kiếm / Lọc tài liệu"):
    query = discord.ui.TextInput(
        label="Từ khóa hoặc tên môn (bỏ trống = hiện tất cả)",
        placeholder="VD: Tiếng Anh, Giáng sinh, Vật lí...",
        required=False,
        max_length=100,
    )

    def __init__(self, view: "StudyHubView"):
        super().__init__()
        self.hub = view
        self.query.default = view.search_query

    async def on_submit(self, interaction: discord.Interaction):
        self.hub.search_query = self.query.value.strip()
        self.hub.refresh_components()
        await interaction.response.edit_message(embed=self.hub.build_embed(), view=self.hub)


class AIStudyModal(discord.ui.Modal, title="🤖 Gemini – Dự đoán & hỗ trợ bài học"):
    subject = discord.ui.TextInput(label="Môn học", default="Toán", max_length=50)
    lesson = discord.ui.TextInput(
        label="Bài học cần ôn / phân tích",
        placeholder="VD: Vật lí KHTN lớp 8 - Áp suất",
        style=discord.TextStyle.paragraph,
        max_length=500,
    )

    def __init__(self, view: "StudyHubView"):
        super().__init__()
        self.hub = view

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        res = await self.hub.cog.ask_gemini_study(self.subject.value.strip(), self.lesson.value.strip())
        if len(res) > 1950:
            for i in range(0, len(res), 1900):
                await interaction.followup.send(res[i : i + 1900], ephemeral=True)
        else:
            await interaction.followup.send(res, ephemeral=True)


class AddFlashcardModal(discord.ui.Modal, title="🃏 Thêm Flashcard mới"):
    front = discord.ui.TextInput(label="Mặt trước (câu hỏi / từ vựng)", max_length=300)
    back = discord.ui.TextInput(label="Mặt sau (đáp án / nghĩa)", style=discord.TextStyle.paragraph, max_length=1000)

    def __init__(self, view: "StudyHubView"):
        super().__init__()
        self.hub = view

    async def on_submit(self, interaction: discord.Interaction):
        udata = self.hub.cog.get_user_data(self.hub.user_id)
        udata["flashcards"].append({"front": self.front.value.strip(), "back": self.back.value.strip()})
        self.hub.fc_index = len(udata["flashcards"]) - 1
        self.hub.fc_flipped = False
        self.hub.cog.save()
        self.hub.refresh_components()
        await interaction.response.edit_message(embed=self.hub.build_embed(), view=self.hub)


class AddTodoModal(discord.ui.Modal, title="✅ Thêm việc cần làm"):
    task = discord.ui.TextInput(label="Việc cần làm", placeholder="VD: Ôn bài Hóa, làm đề Toán...", max_length=200)

    def __init__(self, view: "StudyHubView"):
        super().__init__()
        self.hub = view

    async def on_submit(self, interaction: discord.Interaction):
        udata = self.hub.cog.get_user_data(self.hub.user_id)
        udata["todos"].append({"text": self.task.value.strip(), "done": False})
        self.hub.cog.save()
        self.hub.refresh_components()
        await interaction.response.edit_message(embed=self.hub.build_embed(), view=self.hub)


class AddSubjectModal(discord.ui.Modal, title="📚 Thêm môn học mới"):
    subj = discord.ui.TextInput(label="Tên môn học", placeholder="VD: Khoa học máy tính", max_length=50)

    def __init__(self, view: "StudyHubView"):
        super().__init__()
        self.hub = view

    async def on_submit(self, interaction: discord.Interaction):
        udata = self.hub.cog.get_user_data(self.hub.user_id)
        name = self.subj.value.strip()
        if name and name not in udata["subjects"]:
            udata["subjects"].append(name)
            self.hub.cog.save()
        self.hub.refresh_components()
        await interaction.response.edit_message(embed=self.hub.build_embed(), view=self.hub)


class DocSelect(discord.ui.Select):
    def __init__(self, view: "StudyHubView", docs: list[dict]):
        options = [
            discord.SelectOption(
                label=str(d["title"])[:90],
                description=f"{d.get('subject', 'Khác')} • {d.get('term', '')} • {d.get('date', '')}"[:95],
                value=str(d["id"]),
            )
            for d in docs[:25]
        ]
        super().__init__(placeholder="Chọn tài liệu để xem chi tiết...", options=options, row=1)
        self.hub = view

    async def callback(self, interaction: discord.Interaction):
        doc_id = self.values[0]
        udata = self.hub.cog.get_user_data(self.hub.user_id)
        doc = discord.utils.find(lambda d: str(d.get("id")) == str(doc_id), udata["docs"])
        if not doc:
            return await interaction.response.send_message("❌ Không tìm thấy tài liệu này.", ephemeral=True)

        self.hub.selected_doc_id = str(doc_id)
        emb = discord.Embed(
            title=f"📄 {doc['title']}",
            description=(doc.get("content") or "*Không có nội dung text*")[:4000],
            color=discord.Color.blurple(),
        )
        emb.add_field(
            name="Phân loại",
            value=f"`{doc.get('subject', 'Khác')}` • `{doc.get('term', '')}` • `{doc.get('exam', '')}` • `{doc.get('kind', '')}`",
            inline=False,
        )
        if doc.get("link"):
            emb.add_field(name="Link / Tệp", value=doc["link"], inline=False)
            if any(doc["link"].lower().endswith(ext) for ext in (".png", ".jpg", ".jpeg", ".webp", ".gif")):
                emb.set_image(url=doc["link"])

        files_to_send: list[discord.File] = []
        for fpath in doc.get("local_files", []):
            if os.path.exists(fpath):
                fname = os.path.basename(fpath)
                files_to_send.append(discord.File(fpath, filename=fname))
                if any(fname.lower().endswith(ext) for ext in (".png", ".jpg", ".jpeg", ".webp", ".gif")) and not emb.image.url:
                    emb.set_image(url=f"attachment://{fname}")

        emb.set_footer(text=f"Ngày lưu: {doc.get('date', '')} • ID: {doc['id']}")
        if files_to_send:
            await interaction.response.defer(ephemeral=True)
            await interaction.followup.send(embed=emb, files=files_to_send[:10], ephemeral=True)
        else:
            await interaction.response.send_message(embed=emb, ephemeral=True)


class StudyHubView(discord.ui.View):
    def __init__(self, cog: "StudyCog", user_id: int):
        super().__init__(timeout=600)
        self.cog = cog
        self.user_id = user_id
        self.tab = "docs"  # docs | ai | self | settings
        self.search_query = ""
        self.selected_doc_id: Optional[str] = None
        self.fc_index = 0
        self.fc_flipped = False
        self.refresh_components()

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("❌ Đây là Study Hub riêng của người khác. Gõ `t!study` để mở của mày nha!", ephemeral=True)
            return False
        return True

    def _filtered_docs(self) -> list[dict]:
        docs = self.cog.get_user_data(self.user_id)["docs"]
        if not self.search_query:
            return docs
        q = self.search_query.lower()
        return [
            d for d in docs
            if q in str(d.get("title", "")).lower()
            or q in str(d.get("subject", "")).lower()
            or q in str(d.get("content", "")).lower()
            or q in str(d.get("kind", "")).lower()
            or q in str(d.get("exam", "")).lower()
        ]

    def build_embed(self) -> discord.Embed:
        udata = self.cog.get_user_data(self.user_id)
        if self.tab == "docs":
            docs = self._filtered_docs()
            emb = discord.Embed(
                title="📚 Study Hub — Tài liệu",
                color=discord.Color.blurple(),
            )
            if self.search_query:
                emb.description = f"🔎 Đang lọc theo: `{self.search_query}` ({len(docs)} kết quả)\n\n"
            else:
                emb.description = f"Tổng số tài liệu đã lưu: **{len(docs)}**\n\n"
            if not docs:
                emb.description += "*Chưa có tài liệu nào. Bấm `➕ Lưu tài liệu`, dùng `t!study add` hoặc `t!study import` file `shared_studyhub-full.json`!*"
            else:
                lines = []
                for d in docs[:8]:
                    f_cnt = len(d.get("local_files", []))
                    f_tag = f" 📎{f_cnt}" if f_cnt else ""
                    lines.append(f"• **{d['title']}**{f_tag} (`{d.get('subject', 'Khác')}` • `{d.get('exam', '')}` • `{d.get('date', '')}`)")
                emb.description += "\n".join(lines)
            return emb

        if self.tab == "ai":
            emb = discord.Embed(
                title="🤖 Study Hub — Gemini AI",
                description=(
                    "Nhập tên bài học + môn để Gemini tóm tắt ý chính, dự đoán câu hỏi ôn tập và đề tự luận/trắc nghiệm.\n\n"
                    "Bấm **`✨ Phân tích bài học`** bên dưới hoặc gõ nhanh `t!study ai <Môn> | <Bài học>`."
                ),
                color=discord.Color.purple(),
            )
            return emb

        if self.tab == "self":
            pomo_status = self.cog.get_pomo_status(self.user_id)
            cards = udata["flashcards"]
            todos = udata["todos"]
            emb = discord.Embed(title="🎯 Study Hub — Tự học", color=discord.Color.green())
            emb.add_field(name="⏱️ Pomodoro", value=pomo_status, inline=False)

            if cards:
                idx = self.fc_index % len(cards)
                card = cards[idx]
                fc_text = f"**Thẻ {idx + 1}/{len(cards)}**\n❓ {card['front']}"
                if self.fc_flipped:
                    fc_text += f"\n💡 **Đáp án:** {card['back']}"
            else:
                fc_text = "*Chưa có Flashcard nào.*"
            emb.add_field(name="🃏 Flashcard", value=fc_text, inline=False)

            if todos:
                todo_lines = [f"{'✅' if t.get('done') else '⬜'} {i+1}. {t['text']}" for i, t in enumerate(todos[:10])]
                todo_txt = "\n".join(todo_lines)
            else:
                todo_txt = "*Chưa có việc cần làm.*"
            emb.add_field(name="✅ Việc cần làm", value=todo_txt, inline=False)
            return emb

        emb = discord.Embed(
            title="⚙️ Study Hub — Cài đặt",
            description=(
                f"📚 **Danh sách môn học ({len(udata['subjects'])}):**\n"
                + ", ".join(f"`{s}`" for s in udata["subjects"][:25])
            ),
            color=discord.Color.dark_teal(),
        )
        emb.add_field(
            name="💾 Đồng bộ & Sao lưu",
            value="Gửi file `shared_studyhub-full.json` kèm `t!study import` để đồng bộ toàn bộ tài liệu + ảnh vở từ app sang bot, hoặc bấm `📤 Xuất JSON` để sao lưu.",
            inline=False,
        )
        return emb

    def refresh_components(self):
        self.clear_items()

        tabs = [
            ("docs", "Tài liệu", "📄"),
            ("ai", "AI", "🤖"),
            ("self", "Tự học", "🎯"),
            ("settings", "Cài đặt", "⚙️"),
        ]
        for key, label, emo in tabs:
            style = discord.ButtonStyle.primary if self.tab == key else discord.ButtonStyle.secondary
            btn = discord.Button(label=label, emoji=emo, style=style, row=0) if False else discord.ui.Button(label=label, emoji=emo, style=style, row=0)
            btn.callback = self._make_tab_cb(key)
            self.add_item(btn)

        if self.tab == "docs":
            docs = self._filtered_docs()
            if docs:
                self.add_item(DocSelect(self, docs))
            b_add = discord.ui.Button(label="Lưu tài liệu", emoji="➕", style=discord.ButtonStyle.success, row=2)
            b_add.callback = self._cb_add_doc
            b_search = discord.ui.Button(label="Tìm / Lọc", emoji="🔍", style=discord.ButtonStyle.secondary, row=2)
            b_search.callback = self._cb_search_doc
            b_del = discord.ui.Button(label="Xóa tài liệu đầu", emoji="🗑️", style=discord.ButtonStyle.danger, row=2)
            b_del.callback = self._cb_del_doc
            self.add_item(b_add)
            self.add_item(b_search)
            self.add_item(b_del)

        elif self.tab == "ai":
            b_ai = discord.ui.Button(label="Phân tích bài học", emoji="✨", style=discord.ButtonStyle.primary, row=1)
            b_ai.callback = self._cb_ai
            self.add_item(b_ai)

        elif self.tab == "self":
            b_p25 = discord.ui.Button(label="Học 25'", emoji="⏱️", style=discord.ButtonStyle.primary, row=1)
            b_p25.callback = self._make_pomo_cb(25, "học bài")
            b_p5 = discord.ui.Button(label="Nghỉ 5'", emoji="☕", style=discord.ButtonStyle.secondary, row=1)
            b_p5.callback = self._make_pomo_cb(5, "nghỉ ngơi")
            b_stop = discord.ui.Button(label="Dừng", emoji="⏹️", style=discord.ButtonStyle.danger, row=1)
            b_stop.callback = self._cb_pomo_stop
            self.add_item(b_p25)
            self.add_item(b_p5)
            self.add_item(b_stop)

            b_fc_add = discord.ui.Button(label="Thêm thẻ", emoji="➕", style=discord.ButtonStyle.success, row=2)
            b_fc_add.callback = self._cb_fc_add
            b_fc_flip = discord.ui.Button(label="Lật thẻ", emoji="🔄", style=discord.ButtonStyle.primary, row=2)
            b_fc_flip.callback = self._cb_fc_flip
            b_fc_next = discord.ui.Button(label="Thẻ tiếp", emoji="➡️", style=discord.ButtonStyle.secondary, row=2)
            b_fc_next.callback = self._cb_fc_next
            b_fc_del = discord.ui.Button(label="Xóa thẻ", emoji="🗑️", style=discord.ButtonStyle.danger, row=2)
            b_fc_del.callback = self._cb_fc_del
            self.add_item(b_fc_add)
            self.add_item(b_fc_flip)
            self.add_item(b_fc_next)
            self.add_item(b_fc_del)

            b_td_add = discord.ui.Button(label="Thêm việc", emoji="✅", style=discord.ButtonStyle.success, row=3)
            b_td_add.callback = self._cb_td_add
            b_td_done = discord.ui.Button(label="Xong việc #1", emoji="☑️", style=discord.ButtonStyle.secondary, row=3)
            b_td_done.callback = self._cb_td_done
            self.add_item(b_td_add)
            self.add_item(b_td_done)

        elif self.tab == "settings":
            b_sub = discord.ui.Button(label="Thêm môn", emoji="➕", style=discord.ButtonStyle.success, row=1)
            b_sub.callback = self._cb_add_subject
            b_exp = discord.ui.Button(label="Xuất JSON", emoji="📤", style=discord.ButtonStyle.primary, row=1)
            b_exp.callback = self._cb_export
            self.add_item(b_sub)
            self.add_item(b_exp)

    def _make_tab_cb(self, tab_key: str):
        async def cb(interaction: discord.Interaction):
            self.tab = tab_key
            self.refresh_components()
            await interaction.response.edit_message(embed=self.build_embed(), view=self)
        return cb

    async def _cb_add_doc(self, interaction: discord.Interaction):
        await interaction.response.send_modal(AddDocModal(self))

    async def _cb_search_doc(self, interaction: discord.Interaction):
        await interaction.response.send_modal(SearchDocModal(self))

    async def _cb_del_doc(self, interaction: discord.Interaction):
        udata = self.cog.get_user_data(self.user_id)
        docs = self._filtered_docs()
        if not docs:
            return await interaction.response.send_message("❌ Không có tài liệu nào để xóa.", ephemeral=True)
        target = docs[0]
        udata["docs"] = [d for d in udata["docs"] if str(d.get("id")) != str(target["id"])]
        self.cog.save()
        self.refresh_components()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def _cb_ai(self, interaction: discord.Interaction):
        await interaction.response.send_modal(AIStudyModal(self))

    def _make_pomo_cb(self, minutes: int, label: str):
        async def cb(interaction: discord.Interaction):
            self.cog.start_pomodoro(self.user_id, interaction.channel, minutes, label)
            await interaction.response.edit_message(embed=self.build_embed(), view=self)
        return cb

    async def _cb_pomo_stop(self, interaction: discord.Interaction):
        self.cog.stop_pomodoro(self.user_id)
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def _cb_fc_add(self, interaction: discord.Interaction):
        await interaction.response.send_modal(AddFlashcardModal(self))

    async def _cb_fc_flip(self, interaction: discord.Interaction):
        cards = self.cog.get_user_data(self.user_id)["flashcards"]
        if not cards:
            return await interaction.response.send_message("❌ Chưa có Flashcard nào.", ephemeral=True)
        self.fc_flipped = not self.fc_flipped
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def _cb_fc_next(self, interaction: discord.Interaction):
        cards = self.cog.get_user_data(self.user_id)["flashcards"]
        if not cards:
            return await interaction.response.send_message("❌ Chưa có Flashcard nào.", ephemeral=True)
        self.fc_index = (self.fc_index + 1) % len(cards)
        self.fc_flipped = False
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def _cb_fc_del(self, interaction: discord.Interaction):
        cards = self.cog.get_user_data(self.user_id)["flashcards"]
        if not cards:
            return await interaction.response.send_message("❌ Chưa có Flashcard nào để xóa.", ephemeral=True)
        idx = self.fc_index % len(cards)
        cards.pop(idx)
        self.fc_index = 0
        self.fc_flipped = False
        self.cog.save()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def _cb_td_add(self, interaction: discord.Interaction):
        await interaction.response.send_modal(AddTodoModal(self))

    async def _cb_td_done(self, interaction: discord.Interaction):
        todos = self.cog.get_user_data(self.user_id)["todos"]
        if not todos:
            return await interaction.response.send_message("❌ Không có việc nào.", ephemeral=True)
        todos.pop(0)
        self.cog.save()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def _cb_add_subject(self, interaction: discord.Interaction):
        await interaction.response.send_modal(AddSubjectModal(self))

    async def _cb_export(self, interaction: discord.Interaction):
        udata = self.cog.get_user_data(self.user_id)
        raw = json.dumps(udata, indent=2, ensure_ascii=False).encode("utf-8")
        file = discord.File(io.BytesIO(raw), filename="study_hub_backup.json")
        await interaction.response.send_message("📤 File backup dữ liệu **Study Hub** của mày đây:", file=file, ephemeral=True)


class StudyCog(commands.Cog, name="Study"):
    """Study Hub trên Discord: Tài liệu, Gemini AI ôn bài, Pomodoro, Flashcard, Todo."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.data: dict[str, dict] = {}
        self._pomo_tasks: dict[int, tuple[asyncio.Task, float, str]] = {}
        self.load()

    def load(self):
        if os.path.exists(STUDY_FILE):
            try:
                with open(STUDY_FILE, "r", encoding="utf-8") as f:
                    d = json.load(f)
                if isinstance(d, dict):
                    self.data = d
            except Exception as e:
                print(f"[study] load error: {e}")

    def save(self):
        try:
            with open(STUDY_FILE, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
        except Exception as e:
            print(f"[study] save error: {e}")

    def get_user_data(self, user_id: int) -> dict:
        key = str(user_id)
        if key not in self.data:
            self.data[key] = {
                "docs": [],
                "flashcards": [],
                "todos": [],
                "subjects": list(DEFAULT_SUBJECTS),
            }
        u = self.data[key]
        u.setdefault("docs", [])
        u.setdefault("flashcards", [])
        u.setdefault("todos", [])
        u.setdefault("subjects", list(DEFAULT_SUBJECTS))
        return u

    def get_pomo_status(self, user_id: int) -> str:
        info = self._pomo_tasks.get(user_id)
        if not info:
            return "Chưa chạy (bấm `Học 25'` hoặc `Nghỉ 5'`)"
        task, end_ts, label = info
        if task.done():
            return "Chưa chạy"
        return f"⏳ Đang **{label}** — kết thúc <t:{int(end_ts)}:R>"

    def start_pomodoro(self, user_id: int, channel: discord.abc.Messageable, minutes: int, label: str):
        self.stop_pomodoro(user_id)
        end_ts = datetime.datetime.now(datetime.timezone.utc).timestamp() + minutes * 60

        async def _runner():
            try:
                await asyncio.sleep(minutes * 60)
                await channel.send(f"⏰ <@{user_id}> Hết **{minutes} phút {label}** rồi nha!")
            except asyncio.CancelledError:
                pass
            except discord.HTTPException:
                pass
            finally:
                self._pomo_tasks.pop(user_id, None)

        task = asyncio.create_task(_runner())
        self._pomo_tasks[user_id] = (task, end_ts, label)

    def stop_pomodoro(self, user_id: int):
        info = self._pomo_tasks.pop(user_id, None)
        if info and not info[0].done():
            info[0].cancel()

    async def ask_gemini_study(self, subject: str, lesson: str) -> str:
        api_key = os.getenv("GEMINI_API_KEY", "")
        if not api_key or genai is None:
            return "❌ Chưa có `GEMINI_API_KEY` trong `.env` hoặc chưa cài `google-genai`."
        prompt = (
            f"Bạn là trợ lý học tập Study Hub cho học sinh Việt Nam.\n"
            f"Môn: {subject}\nBài học: {lesson}\n\n"
            f"Hãy trình bày gọn, dễ hiểu:\n"
            f"1. Tóm tắt kiến thức trọng tâm\n"
            f"2. Dự đoán 3-5 câu hỏi ôn tập / tự luận / trắc nghiệm có đáp án ngắn."
        )
        try:
            client = genai.Client(api_key=api_key)
            resp = await asyncio.to_thread(
                client.models.generate_content,
                model="gemini-3.5-flash-lite",
                contents=prompt,
            )
            return (resp.text or "").strip() or "⚠️ Gemini không trả về nội dung."
        except Exception as e:
            return f"❌ Lỗi Gemini AI: `{e}`"

    def _import_payload(self, user_id: int, payload: dict) -> tuple[int, int]:
        """Hỗ trợ nhập cả định dạng bot lẫn định dạng shared_studyhub-full.json của app."""
        udata = self.get_user_data(user_id)
        existing_ids = {str(d.get("id")) for d in udata["docs"]}
        added_docs = 0
        saved_files = 0

        # Định dạng Study Hub App: {"data": {...}, "files": {...}}
        app_data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
        files_blob = payload.get("files") if isinstance(payload.get("files"), dict) else {}

        for s in app_data.get("subs", []):
            if isinstance(s, str) and s.strip() and s.strip() not in udata["subjects"]:
                udata["subjects"].append(s.strip())

        for s in app_data.get("subjects", []):
            if isinstance(s, str) and s.strip() and s.strip() not in udata["subjects"]:
                udata["subjects"].append(s.strip())

        user_dir = os.path.join(STUDY_FILES_DIR, str(user_id))
        os.makedirs(user_dir, exist_ok=True)

        for d in app_data.get("docs", []):
            if not isinstance(d, dict):
                continue
            title = str(d.get("t") or d.get("title") or "").strip()
            if not title:
                continue
            doc_id = str(d.get("id") or uuid.uuid4().hex[:8])

            local_paths: list[str] = []
            for fref in d.get("files", []):
                if not isinstance(fref, dict):
                    continue
                fid = str(fref.get("id", ""))
                finfo = files_blob.get(fid)
                if isinstance(finfo, dict) and finfo.get("b64"):
                    safe_name = os.path.basename(str(finfo.get("name") or f"{fid}.webp"))
                    out_path = os.path.join(user_dir, f"{fid}_{safe_name}")
                    try:
                        with open(out_path, "wb") as wf:
                            wf.write(base64.b64decode(finfo["b64"]))
                        local_paths.append(out_path)
                        saved_files += 1
                    except Exception:
                        pass

            doc_obj = {
                "id": doc_id,
                "title": title[:120],
                "subject": str(d.get("sub") or d.get("subject") or "Khác"),
                "term": str(d.get("hk") or d.get("term") or "Học kì 1"),
                "exam": str(d.get("exam") or "Thường xuyên"),
                "kind": str(d.get("type") or d.get("kind") or "Tự luận"),
                "link": str(d.get("link") or ""),
                "content": str(d.get("note") or d.get("content") or ""),
                "local_files": local_paths or d.get("local_files", []),
                "date": str(d.get("date") or _today_str()),
            }
            if doc_id in existing_ids:
                for idx, old in enumerate(udata["docs"]):
                    if str(old.get("id")) == doc_id:
                        udata["docs"][idx] = doc_obj
                        break
            else:
                udata["docs"].append(doc_obj)
                existing_ids.add(doc_id)
                added_docs += 1

        raw_cards = app_data.get("cards", []) + app_data.get("flashcards", [])
        for fc in raw_cards:
            if not isinstance(fc, dict):
                continue
            front = str(fc.get("front") or fc.get("f") or "").strip()
            back = str(fc.get("back") or fc.get("b") or "").strip()
            if front and back:
                udata["flashcards"].append({"front": front, "back": back})

        for td in app_data.get("todos", []):
            if not isinstance(td, dict):
                continue
            text = str(td.get("text") or td.get("t") or "").strip()
            if text:
                udata["todos"].append({"text": text, "done": bool(td.get("done", False))})

        self.save()
        return added_docs, saved_files

    @commands.group(name="study", aliases=["studyhub", "hoc"], invoke_without_command=True)
    async def study_group(self, ctx: commands.Context):
        """Mở bảng Study Hub (Tài liệu, AI, Pomodoro, Flashcard, Việc cần làm)."""
        view = StudyHubView(self, ctx.author.id)
        await ctx.send(embed=view.build_embed(), view=view)

    def _decode_sync_text(self, raw_text: str) -> dict:
        text = raw_text.strip()
        try:
            return json.loads(text)
        except Exception:
            pass
        # Hỗ trợ mã chữ Base64 từ nút "Sao chép mã" trong app Study Hub
        padded = text + "=" * (-len(text) % 4)
        decoded = base64.b64decode(padded).decode("utf-8")
        return json.loads(decoded)

    @study_group.command(name="add")
    async def study_add(self, ctx: commands.Context, *, payload: str):
        """Lưu nhanh tài liệu (kèm ảnh nếu có): t!study add Tên bài | Môn | Nội dung"""
        parts = [p.strip() for p in payload.split("|")]
        title = parts[0] if parts else "Tài liệu mới"
        subject = parts[1] if len(parts) > 1 and parts[1] else "Khác"
        content = parts[2] if len(parts) > 2 else ""
        link = ctx.message.attachments[0].url if ctx.message.attachments else ""

        local_files: list[str] = []
        if ctx.message.attachments:
            user_dir = os.path.join(STUDY_FILES_DIR, str(ctx.author.id))
            os.makedirs(user_dir, exist_ok=True)
            for att in ctx.message.attachments:
                safe_name = os.path.basename(att.filename or f"{uuid.uuid4().hex[:8]}.bin")
                out_path = os.path.join(user_dir, f"{uuid.uuid4().hex[:6]}_{safe_name}")
                try:
                    data_bytes = await att.read()
                    _u = False
                    _e = os.path.splitext(safe_name)[1].lower()
                    if _e in (".png",".jpg",".jpeg",".webp",".gif") and len(data_bytes)<=8388608:
                        try:
                            from cogs.cdn import _gh_upload, _safe_name
                            _c = _safe_name(f"study_{uuid.uuid4().hex[:6]}", _e)
                            _o,_,_,_r = await _gh_upload(_c, data_bytes, f"cdn: {_c}")
                            if _o and _r:
                                link = _r if (not link or "discordapp" in link) else link
                                _u = True
                        except Exception: pass
                    if not _u:
                        with open(out_path, "wb") as wf: wf.write(data_bytes)
                        local_files.append(out_path)
                except Exception:
                    pass

        udata = self.get_user_data(ctx.author.id)
        udata["docs"].insert(
            0,
            {
                "id": uuid.uuid4().hex[:8],
                "title": title[:120],
                "subject": subject[:50],
                "term": "Học kì 1",
                "exam": "Thường xuyên",
                "kind": "Tự luận",
                "link": link,
                "content": content,
                "local_files": local_files,
                "date": _today_str(),
            },
        )
        self.save()
        await ctx.send(f"✅ Đã lưu tài liệu **{title}** (`{subject}`)" + (f" kèm {len(local_files)} ảnh/tệp!" if local_files else "."))

    @study_group.command(name="ai")
    async def study_ai(self, ctx: commands.Context, *, payload: str):
        """Hỏi Gemini tóm tắt & dự đoán đề: t!study ai Môn | Bài học"""
        if "|" in payload:
            subj, lesson = [p.strip() for p in payload.split("|", 1)]
        else:
            subj, lesson = "Tổng hợp", payload.strip()
        msg = await ctx.send(f"🤖 Đang nhờ Gemini phân tích **{lesson}** ({subj})...")
        res = await self.ask_gemini_study(subj, lesson)
        if len(res) > 1950:
            await msg.edit(content=res[:1900])
            for i in range(1900, len(res), 1900):
                await ctx.send(res[i : i + 1900])
        else:
            await msg.edit(content=res)

    @study_group.command(name="import", aliases=["sync", "dongbo"])
    async def study_import(self, ctx: commands.Context, *, raw_text: str = ""):
        """Đồng bộ qua file JSON, reply tin nhắn, hoặc dán mã chữ từ nút 'Sao chép mã'."""
        target_att = ctx.message.attachments[0] if ctx.message.attachments else None
        text_source = raw_text.strip()

        if not target_att and not text_source and ctx.message.reference:
            ref_msg = ctx.message.reference.resolved
            if isinstance(ref_msg, discord.Message):
                if ref_msg.attachments:
                    target_att = ref_msg.attachments[0]
                elif ref_msg.content:
                    text_source = ref_msg.content.strip()

        if not target_att and not text_source:
            return await ctx.send(
                "❌ Gửi kèm file `.json`, reply tin nhắn chứa file/mã, hoặc dán thẳng mã chữ sau lệnh:\n"
                "`t!study import <mã từ nút Sao chép mã>`"
            )

        try:
            if target_att:
                raw = await target_att.read()
                imported = self._decode_sync_text(raw.decode("utf-8"))
            else:
                imported = self._decode_sync_text(text_source)
        except Exception as e:
            return await ctx.send(f"❌ Dữ liệu đồng bộ không hợp lệ: `{e}`")

        added_docs, saved_files = self._import_payload(ctx.author.id, imported)
        await ctx.send(
            f"✅ Đã đồng bộ xong dữ liệu Study Hub!\n"
            f"• Tài liệu mới thêm: **{added_docs}**\n"
            f"• Ảnh/tệp giải mã & lưu: **{saved_files}**\n"
            f"Gõ `t!study` để xem đầy đủ tài liệu và ảnh vở nha!"
        )


    @commands.Cog.listener()
    async def on_message(self, m: discord.Message):
        if m.author.bot or not isinstance(m.channel,discord.Thread) or m.channel.parent_id!=1580939776964427868: return
        t=(m.content or "").strip()
        if t.lower().startswith("t!") or (not t and not m.attachments): return
        ud=self.get_user_data(m.author.id)
        if any(d.get("msg_id")==m.id for d in ud["docs"]): return
        sj=m.channel.name.strip()[:50]
        tl=(t.splitlines()[0] if t else m.attachments[0].filename)[:120]
        lk,us,lf="",[],[]
        for x in m.attachments:
            fn=os.path.basename(x.filename or "f.bin"); e=os.path.splitext(fn)[1].lower(); b=await x.read(); ok=False
            if e in (".png",".jpg",".jpeg",".webp",".gif") and len(b)<=8388608:
                try:
                    from cogs.cdn import _gh_upload,_safe_name
                    cn=_safe_name(f"study_{uuid.uuid4().hex[:6]}",e)
                    ok,_,_,rw=await _gh_upload(cn,b,f"cdn:{cn}")
                    if ok and rw: us.append(rw)
                except Exception: ok=False
            if not ok:
                dr=os.path.join(STUDY_FILES_DIR,str(m.author.id)); os.makedirs(dr,exist_ok=True)
                op=os.path.join(dr,f"{uuid.uuid4().hex[:6]}_{fn}"); open(op,"wb").write(b); lf.append(op)
        if us: lk=us[0]
        bd=t+("\n"+"\n".join(us[1:]) if len(us)>1 else "")
        ud["docs"].insert(0,{"id":uuid.uuid4().hex[:8],"msg_id":m.id,"title":tl,"subject":sj,"term":"Học kì 1","exam":"Thường xuyên","kind":"Tự luận","link":lk,"content":bd,"local_files":lf,"date":_today_str()})
        self.save()
        try: await m.add_reaction("✅")
        except Exception: pass
        await m.reply(f"📚 Đã lưu **{sj}**"+(f" • {len(us)} ảnh CDN" if us else "")+(f" • {len(lf)} file" if lf else "")+(f"\n{lk}" if lk else ""),mention_author=False)

async def setup(bot: commands.Bot):
    await bot.add_cog(StudyCog(bot))

"""
cogs/quiz.py — Quiz nhanh (40 câu, chuỗi streak + nhân thưởng TC, bảng xếp hạng).
Data: json/quiz_stats.json
- t!quiz     : làm 1 câu trắc nghiệm (cooldown 15s, cộng TC theo streak)
- t!quiz top : bảng xếp hạng số câu đúng & streak cao nhất
- t!quiz me  : xem thống kê cá nhân
"""
from __future__ import annotations

import json
import os
import random

import discord
from discord.ext import commands

DARK = 0x2B2D31
STATS_FILE = "json/quiz_stats.json"

# (chủ đề, câu hỏi, [A, B, C, D], đáp_án_index)
QUIZ_BANK = [
    ("Địa lí", "Thủ đô của Nhật Bản là gì?", ["Osaka", "Tokyo", "Kyoto", "Sapporo"], 1),
    ("Hóa học", "H2O là công thức của chất nào?", ["Oxy", "Hydro", "Nước", "Muối"], 2),
    ("Khoa học", "Hành tinh nào lớn nhất Hệ Mặt Trời?", ["Sao Thổ", "Trái Đất", "Sao Mộc", "Sao Hỏa"], 2),
    ("Tiếng Anh", "Từ nào có nghĩa là 'kiên trì'?", ["Persistent", "Temporary", "Fragile", "Random"], 0),
    ("Phổ thông", "Năm nhuận có bao nhiêu ngày?", ["364", "365", "366", "367"], 2),
    ("Vật lí", "Đơn vị đo cường độ dòng điện là?", ["Volt", "Watt", "Ampere", "Ohm"], 2),
    ("Tiếng Anh", "Trái nghĩa với 'confident':", ["Proud", "Shy", "Brave", "Calm"], 1),
    ("Tin học", "1 byte bằng bao nhiêu bit?", ["4", "8", "16", "32"], 1),
    ("Python", "Kiểu dữ liệu nào không thể thay đổi (immutable)?", ["list", "dict", "set", "tuple"], 3),
    ("Tiếng Anh", "'reliable' gần nghĩa nhất với:", ["Trustworthy", "Lazy", "Noisy", "Rude"], 0),
    ("Ngữ văn", "Ai là tác giả 'Dế Mèn phiêu lưu ký'?", ["Nam Cao", "Tô Hoài", "Ngô Tất Tố", "Xuân Diệu"], 1),
    ("Tin học", "HTTP code 404 nghĩa là gì?", ["Lỗi server", "Không có quyền", "Không tìm thấy", "Thành công"], 2),
    ("Toán", "Góc vuông có số đo bao nhiêu độ?", ["45°", "60°", "90°", "180°"], 2),
    ("Tiếng Anh", "'efficient' có nghĩa tiếng Việt là:", ["Hiệu quả", "Tốn kém", "Chậm chạp", "Cũ kỹ"], 0),
    ("Sinh học", "Cơ quan nào bơm máu đi khắp cơ thể?", ["Phổi", "Gan", "Tim", "Thận"], 2),
    ("Toán", "Tổng 3 góc trong 1 tam giác bằng:", ["90°", "120°", "180°", "360°"], 2),
    ("Toán", "Căn bậc hai của 144 là:", ["10", "11", "12", "14"], 2),
    ("Toán", "Số nguyên tố chẵn duy nhất là:", ["0", "2", "4", "6"], 1),
    ("Vật lí", "Ánh sáng truyền trong chân không với vận tốc xấp xỉ:", ["300 km/s", "3.000 km/s", "300.000 km/s", "30.000 km/s"], 2),
    ("Vật lí", "Đơn vị đo công suất là:", ["Joule", "Newton", "Watt", "Pascal"], 2),
    ("Hóa học", "Ký hiệu hóa học của Vàng là:", ["Ag", "Au", "Fe", "Cu"], 1),
    ("Hóa học", "Ký hiệu hóa học của Sắt là:", ["Si", "Sr", "Fe", "Ag"], 2),
    ("Hóa học", "Khí chiếm tỉ lệ lớn nhất trong không khí là:", ["Oxy", "CO2", "Nitơ", "Argon"], 2),
    ("Sinh học", "Quá trình cây xanh tổng hợp chất hữu cơ nhờ ánh sáng gọi là:", ["Hô hấp", "Quang hợp", "Bay hơi", "Lên men"], 1),
    ("Địa lí", "Việt Nam nằm ở múi giờ nào?", ["UTC+6", "UTC+7", "UTC+8", "UTC+9"], 1),
    ("Địa lí", "Đỉnh núi cao nhất Việt Nam là:", ["Bạch Mã", "Fansipan", "Bà Đen", "Langbiang"], 1),
    ("Địa lí", "Đại dương nào lớn nhất thế giới?", ["Ấn Độ Dương", "Đại Tây Dương", "Thái Bình Dương", "Bắc Băng Dương"], 2),
    ("Lịch sử", "Chiến thắng Điện Biên Phủ diễn ra năm nào?", ["1945", "1954", "1968", "1975"], 1),
    ("Tiếng Anh", "Quá khứ đơn (V2) của 'buy' là:", ["Buyed", "Bought", "Brought", "Baught"], 1),
    ("Tiếng Anh", "Quá khứ phân từ (V3) của 'write' là:", ["Wrote", "Writed", "Written", "Writing"], 2),
    ("Tiếng Anh", "'borrow' khác 'lend' ở chỗ 'borrow' nghĩa là:", ["Cho mượn", "Đi mượn", "Trả lại", "Mua"], 1),
    ("Tiếng Anh", "'postpone' đồng nghĩa với:", ["Speed up", "Cancel", "Put off", "Finish"], 2),
    ("Tin học", "Trong Git, lệnh nào để tải code mới từ remote về máy?", ["git init", "git push", "git pull", "git rm"], 2),
    ("Tin học", "RAM là viết tắt của:", ["Read Access Memory", "Random Access Memory", "Rapid App Module", "Run All Memory"], 1),
    ("Tin học", "Cổng (port) mặc định của HTTPS là:", ["80", "22", "443", "8080"], 2),
    ("Tin học", "HTTP code 503 có nghĩa là:", ["Sai mật khẩu", "Không tìm thấy", "Dịch vụ tạm quá tải", "Chuyển hướng"], 2),
    ("Phổ thông", "1 km² bằng bao nhiêu hecta (ha)?", ["10 ha", "100 ha", "1.000 ha", "10.000 ha"], 1),
    ("Phổ thông", "Loại nhạc cụ nào có 88 phím tiêu chuẩn?", ["Guitar", "Piano", "Violin", "Trống"], 1),
    ("Toán", "2^10 bằng bao nhiêu?", ["512", "1000", "1024", "2048"], 2),
    ("Địa lí", "Thủ đô của Hàn Quốc là:", ["Busan", "Incheon", "Seoul", "Daegu"], 2),
]


def _load_stats() -> dict:
    if not os.path.exists(STATS_FILE):
        return {}
    try:
        with open(STATS_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
            return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save_stats(data: dict) -> None:
    os.makedirs("json", exist_ok=True)
    with open(STATS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


class QuizView(discord.ui.View):
    def __init__(self, cog: "QuizCog", author_id: int, options: list[str], answer_idx: int):
        super().__init__(timeout=30)
        self.cog = cog
        self.author_id = author_id
        self.answer_idx = answer_idx
        self.answered = False
        labels = ["A", "B", "C", "D"]
        for i, opt in enumerate(options):
            btn = discord.ui.Button(label=f"{labels[i]}. {opt}"[:80], style=discord.ButtonStyle.secondary)
            btn.callback = self._make_cb(i)
            self.add_item(btn)

    def _make_cb(self, idx: int):
        async def cb(interaction: discord.Interaction):
            if interaction.user.id != self.author_id:
                return await interaction.response.send_message("Câu hỏi này của người khác.", ephemeral=True)
            if self.answered:
                return await interaction.response.send_message("Đã trả lời rồi.", ephemeral=True)
            self.answered = True
            for i, item in enumerate(self.children):
                if isinstance(item, discord.ui.Button):
                    item.disabled = True
                    if i == self.answer_idx:
                        item.style = discord.ButtonStyle.success
                    elif i == idx:
                        item.style = discord.ButtonStyle.danger

            st = self.cog._user_stat(interaction.user.id)
            st["total"] += 1
            if idx == self.answer_idx:
                st["correct"] += 1
                st["streak"] += 1
                if st["streak"] > st["best"]:
                    st["best"] = st["streak"]
                reward = 50 + min(st["streak"] - 1, 5) * 10
                added = self.cog._try_add_tc(interaction.user.id, reward)
                tail = f" (+{reward} TC)" if added else ""
                note = f"Đúng rồi! Chuỗi **{st['streak']}**{tail}."
            else:
                st["streak"] = 0
                note = f"Sai rồi, đáp án là **{['A', 'B', 'C', 'D'][self.answer_idx]}** (reset chuỗi)."
            _save_stats(self.cog.stats)
            await interaction.response.edit_message(content=note, view=self)
        return cb


class QuizCog(commands.Cog, name="Quiz"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.stats = _load_stats()

    def _user_stat(self, uid: int) -> dict:
        return self.stats.setdefault(str(uid), {"correct": 0, "total": 0, "streak": 0, "best": 0})

    def _try_add_tc(self, uid: int, amount: int) -> bool:
        eco = self.bot.get_cog("Economy") or self.bot.get_cog("EconomyCog") or self.bot.get_cog("economy")
        if eco is None:
            return False
        for fn in ("add_balance", "add_money", "add_cash"):
            if hasattr(eco, fn):
                try:
                    getattr(eco, fn)(uid, amount)
                    return True
                except Exception:
                    pass
        return False

    @commands.group(name="quiz", aliases=["cauhoi", "do"], invoke_without_command=True)
    @commands.cooldown(1, 15, commands.BucketType.user)
    async def quiz(self, ctx: commands.Context):
        topic, q, opts, ans = random.choice(QUIZ_BANK)
        await ctx.reply(f"`{topic}` · **{q}**", view=QuizView(self, ctx.author.id, opts, ans), mention_author=False)

    @quiz.command(name="top", aliases=["bxh"])
    @commands.cooldown(1, 10, commands.BucketType.user)
    async def quiz_top(self, ctx: commands.Context):
        rows = sorted(self.stats.items(), key=lambda x: (x[1].get("correct", 0), x[1].get("best", 0)), reverse=True)[:10]
        if not rows:
            return await ctx.reply("Chưa có ai làm quiz.", mention_author=False)
        lines = [
            f"`{i}.` <@{u}> — **{s.get('correct', 0)}/{s.get('total', 0)}** đúng · chuỗi cao nhất `{s.get('best', 0)}`"
            for i, (u, s) in enumerate(rows, 1)
        ]
        emb = discord.Embed(title="Bảng xếp hạng Quiz", description="\n".join(lines), color=DARK)
        await ctx.reply(embed=emb, mention_author=False)

    @quiz.command(name="me", aliases=["stat", "stats"])
    async def quiz_me(self, ctx: commands.Context):
        s = self._user_stat(ctx.author.id)
        pct = round(s["correct"] / s["total"] * 100) if s["total"] else 0
        emb = discord.Embed(
            title="Thành tích Quiz",
            description=(
                f"Đúng: **{s['correct']}/{s['total']}** (`{pct}%`)\n"
                f"Chuỗi hiện tại: **{s['streak']}** · Cao nhất: **{s['best']}**"
            ),
            color=DARK,
        )
        await ctx.reply(embed=emb, mention_author=False)


async def setup(bot: commands.Bot):
    await bot.add_cog(QuizCog(bot))

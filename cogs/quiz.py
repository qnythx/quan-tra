"""
cogs/quiz.py — Quiz nhanh bằng nút bấm A/B/C/D, trả lời đúng cộng TC (nếu Economy hỗ trợ).
Cooldown: 15s (dùng hammertime <t:ts:R>).
"""
from __future__ import annotations

import random

import discord
from discord.ext import commands

QUIZ_BANK = [
    ("Thủ đô của Nhật Bản là gì?", ["Osaka", "Tokyo", "Kyoto", "Sapporo"], 1),
    ("H2O là công thức hóa học của chất nào?", ["Oxy", "Hydro", "Nước", "Muối"], 2),
    ("Hành tinh nào lớn nhất Hệ Mặt Trời?", ["Sao Thổ", "Trái Đất", "Sao Mộc", "Sao Hỏa"], 2),
    ("Từ tiếng Anh nào có nghĩa là 'kiên trì'?", ["Persistent", "Temporary", "Fragile", "Random"], 0),
    ("Năm nhuận có bao nhiêu ngày?", ["364", "365", "366", "367"], 2),
    ("Đơn vị đo cường độ dòng điện là?", ["Volt", "Watt", "Ampere", "Ohm"], 2),
    ("Chọn từ trái nghĩa với 'confident':", ["Proud", "Shy", "Brave", "Calm"], 1),
    ("1 byte bằng bao nhiêu bit?", ["4", "8", "16", "32"], 1),
    ("Trong Python, kiểu dữ liệu nào không thể thay đổi?", ["list", "dict", "set", "tuple"], 3),
    ("Từ 'reliable' gần nghĩa nhất với:", ["Trustworthy", "Lazy", "Noisy", "Rude"], 0),
    ("Ai là tác giả 'Dế Mèn phiêu lưu ký'?", ["Nam Cao", "Tô Hoài", "Ngô Tất Tố", "Xuân Diệu"], 1),
    ("HTTP code 404 nghĩa là gì?", ["Lỗi server", "Không có quyền", "Không tìm thấy", "Thành công"], 2),
    ("Góc vuông có số đo bao nhiêu độ?", ["45°", "60°", "90°", "180°"], 2),
    ("Từ 'efficient' có nghĩa là:", ["Hiệu quả", "Tốn kém", "Chậm chạp", "Cũ kỹ"], 0),
    ("Cơ quan nào bơm máu đi khắp cơ thể?", ["Phổi", "Gan", "Tim", "Thận"], 2),
]


class QuizView(discord.ui.View):
    def __init__(self, author_id: int, options: list[str], answer_idx: int, reward_tc: int, bot: commands.Bot):
        super().__init__(timeout=30)
        self.author_id = author_id
        self.answer_idx = answer_idx
        self.reward_tc = reward_tc
        self.bot = bot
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
            if idx == self.answer_idx:
                added = self._try_add_tc(interaction.user.id, self.reward_tc)
                note = f"Đúng rồi! +{self.reward_tc} TC." if added else "Đúng rồi!"
            else:
                note = f"Sai rồi, đáp án là **{['A', 'B', 'C', 'D'][self.answer_idx]}**."
            await interaction.response.edit_message(content=note, view=self)
        return cb

    def _try_add_tc(self, uid: int, amount: int) -> bool:
        eco = self.bot.get_cog("Economy") or self.bot.get_cog("economy")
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


class QuizCog(commands.Cog, name="Quiz"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.command(name="quiz", aliases=["cauhoi", "do"])
    @commands.cooldown(1, 15, commands.BucketType.user)
    async def quiz(self, ctx: commands.Context):
        q, opts, ans = random.choice(QUIZ_BANK)
        await ctx.reply(f"**{q}**", view=QuizView(ctx.author.id, opts, ans, 50, self.bot), mention_author=False)


async def setup(bot: commands.Bot):
    await bot.add_cog(QuizCog(bot))

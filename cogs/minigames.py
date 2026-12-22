from __future__ import annotations

import asyncio
import random
import re

import discord
from discord.ext import commands

TRUTHS = [
    "Điều xấu hổ nhất bạn từng làm trước mặt người bạn thích là gì?",
    "Bạn đã bao giờ nói dối bạn thân nhất của mình chưa? Về chuyện gì?",
    "Tin nhắn cuối cùng bạn gửi là gì, gửi cho ai?",
    "Bạn sợ điều gì nhất trên đời?",
    "Nếu được chọn lại, bạn có muốn đổi tên mình không? Đổi thành gì?",
    "Bạn đã từng thích thầm ai trong server này chưa?",
    "Thói quen xấu nào bạn khó bỏ nhất?",
    "Lần gần nhất bạn khóc là khi nào, vì chuyện gì?",
    "Bạn có đang giữ bí mật gì với gia đình không?",
    "Ai là người bạn ghét nhất mà vẫn phải tỏ ra thân thiện?",
    "Bạn từng rình xem story/Facebook của ai nhiều nhất?",
    "Nếu có thể nghe được suy nghĩ của 1 người trong server này, bạn chọn ai?",
]

DARES = [
    "Gửi 1 ảnh selfie xấu nhất trong máy bạn vào kênh này.",
    "Đổi nickname thành 'Tôi là gà' trong 10 phút.",
    "Nhắn tin 'tôi là con vịt' cho 3 người khác trong server.",
    "Thả reaction 🤡 vào 5 tin nhắn gần nhất trong kênh này.",
    "Kể 1 câu chuyện cười, nếu không ai cười thì phạt thêm 1 lượt.",
    "Gửi 1 voice message hát 10 giây bất kỳ bài gì.",
    "Đổi avatar Discord trong 15 phút thành hình bất kỳ do người khác chọn.",
    "Viết 1 đoạn thả thính bất kỳ ai online lúc này.",
    "Copy nguyên văn tin nhắn cuối cùng ai đó gửi và đăng lại kèm emoji 😂.",
    "Không dùng dấu cách khi nhắn tin trong 5 phút tới.",
]

RPS_CHOICES = {"keo": "✂️ Kéo", "bua": "🪨 Búa", "bao": "📄 Bao"}
RPS_ALIASES = {
    "keo": "keo", "kéo": "keo", "scissors": "keo", "s": "keo",
    "bua": "bua", "búa": "bua", "rock": "bua", "r": "bua",
    "bao": "bao", "paper": "bao", "p": "bao",
}
RPS_BEATS = {"keo": "bao", "bua": "keo", "bao": "bua"}  # key thắng value

DICE_RE = re.compile(r"^(\d*)d(\d+)$", re.I)
MAX_DICE_COUNT = 20
MAX_DICE_SIDES = 1000

GUESS_TIMEOUT = 60  # giây mỗi lượt đoán


def rps_result(user_choice: str, bot_choice: str) -> str:
    if user_choice == bot_choice:
        return "draw"
    return "win" if RPS_BEATS[user_choice] == bot_choice else "lose"


def parse_dice(raw: str) -> tuple[int, int] | None:
    m = DICE_RE.match(raw.strip())
    if not m:
        return None
    count = int(m.group(1)) if m.group(1) else 1
    sides = int(m.group(2))
    if not (1 <= count <= MAX_DICE_COUNT) or not (1 <= sides <= MAX_DICE_SIDES):
        return None
    return count, sides


def guess_attempts_for(max_number: int) -> int:
    """Số lượt đoán hợp lý theo phạm vi (đủ để đoán nhị phân + vài lượt dư)."""
    import math

    return max(5, int(math.log2(max(2, max_number))) + 3)


class MinigamesCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.active_guess_channels: set[int] = set()

    @commands.hybrid_command(name="truthordare", aliases=["tht", "thathaythach"])
    @commands.cooldown(1, 3, commands.BucketType.user)
    async def truthordare(self, ctx, choice: str = None, target: discord.Member = None):
        """Chơi Thật hay Thách. VD: truthordare, hoặc truthordare thach @ai_đó"""
        key = None
        if choice:
            key = choice.strip().lower()
            if key not in ("that", "thật", "thach", "thách", "truth", "dare"):
                return await ctx.send("❌ Chọn `that` hoặc `thach` (hoặc để trống để bốc ngẫu nhiên).")
            key = "that" if key in ("that", "thật", "truth") else "thach"
        else:
            key = random.choice(["that", "thach"])

        if key == "that":
            title, color, question = "🔵 THẬT", discord.Color.blue(), random.choice(TRUTHS)
        else:
            title, color, question = "🔴 THÁCH", discord.Color.red(), random.choice(DARES)

        embed = discord.Embed(title=title, description=question, color=color)
        prefix = f"{target.mention} " if target else f"{ctx.author.mention} "
        await ctx.send(content=f"{prefix}đến lượt bạn! 🎯", embed=embed)

    @commands.hybrid_command(name="rps", aliases=["kbb", "keobuabao"])
    @commands.cooldown(1, 2, commands.BucketType.user)
    async def rps(self, ctx, choice: str):
        """Kéo Búa Bao với bot. VD: rps keo"""
        key = RPS_ALIASES.get(choice.strip().lower())
        if key is None:
            return await ctx.send("❌ Chọn `keo`, `bua` hoặc `bao`.")

        bot_key = random.choice(list(RPS_CHOICES))
        result = rps_result(key, bot_key)
        lines = {
            "win": ("🎉 Bạn thắng!", discord.Color.green()),
            "lose": ("😢 Bạn thua!", discord.Color.red()),
            "draw": ("🤝 Hòa!", discord.Color.greyple()),
        }
        title, color = lines[result]
        embed = discord.Embed(title=title, color=color)
        embed.add_field(name="Bạn", value=RPS_CHOICES[key], inline=True)
        embed.add_field(name="Bot", value=RPS_CHOICES[bot_key], inline=True)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="roll", aliases=["xucxac", "dice"])
    @commands.cooldown(1, 2, commands.BucketType.user)
    async def roll(self, ctx, dice: str = "1d6"):
        """Tung xúc xắc. VD: roll 2d6"""
        parsed = parse_dice(dice)
        if parsed is None:
            return await ctx.send(
                f"❌ Sai định dạng. VD: `roll 2d6` (tối đa {MAX_DICE_COUNT} xúc xắc, {MAX_DICE_SIDES} mặt)."
            )
        count, sides = parsed
        rolls = [random.randint(1, sides) for _ in range(count)]
        embed = discord.Embed(title=f"🎲 Tung {count}d{sides}", color=discord.Color.gold())
        embed.add_field(name="Kết quả", value=" + ".join(str(r) for r in rolls), inline=False)
        embed.add_field(name="Tổng", value=f"**{sum(rolls)}**", inline=False)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="coinflip", aliases=["txu", "tungxu"])
    @commands.cooldown(1, 2, commands.BucketType.user)
    async def coinflip(self, ctx):
        """Tung đồng xu"""
        result = random.choice(["Ngửa", "Sấp"])
        emoji = "🪙"
        await ctx.send(f"{emoji} Đồng xu rơi vào mặt: **{result}**!")

    @commands.hybrid_command(name="guessnumber", aliases=["doanso"])
    @commands.cooldown(1, 5, commands.BucketType.user)
    async def guessnumber(self, ctx, max_number: int = 100):
        """Đoán số bí mật từ 1 đến max_number (mặc định 100)"""
        if ctx.channel.id in self.active_guess_channels:
            return await ctx.send("⏳ Kênh này đang có 1 ván đoán số chưa xong.")
        if not (10 <= max_number <= 1_000_000):
            return await ctx.send("❌ Phạm vi phải từ 10 đến 1.000.000.")

        self.active_guess_channels.add(ctx.channel.id)
        secret = random.randint(1, max_number)
        attempts = guess_attempts_for(max_number)
        await ctx.send(
            f"🔢 Mình đã chọn 1 số từ **1 đến {max_number}**. Bạn có **{attempts}** lượt đoán, "
            f"mỗi lượt {GUESS_TIMEOUT}s. Gõ số để đoán, gõ `huỷ` để dừng."
        )

        def check(m: discord.Message) -> bool:
            return m.channel.id == ctx.channel.id and not m.author.bot

        try:
            for i in range(1, attempts + 1):
                try:
                    msg = await self.bot.wait_for("message", timeout=GUESS_TIMEOUT, check=check)
                except asyncio.TimeoutError:
                    return await ctx.send(f"⌛ Hết giờ! Số bí mật là **{secret}**.")

                text = msg.content.strip().lower()
                if text in ("huỷ", "hủy", "cancel"):
                    return await ctx.send("🚫 Đã hủy ván đoán số.")
                if not text.lstrip("-").isdigit():
                    continue  # bỏ qua tin nhắn không phải số, không tính lượt

                guess = int(text)
                if guess == secret:
                    return await ctx.send(
                        f"🎉 **{msg.author.mention} đoán đúng!** Số bí mật là **{secret}** "
                        f"(dùng {i}/{attempts} lượt)."
                    )
                hint = "⬆️ Cao hơn nữa!" if guess < secret else "⬇️ Thấp hơn nữa!"
                remaining = attempts - i
                if remaining > 0:
                    await ctx.send(f"{hint} Còn **{remaining}** lượt.")
            await ctx.send(f"💥 Hết lượt! Số bí mật là **{secret}**.")
        finally:
            self.active_guess_channels.discard(ctx.channel.id)


async def setup(bot):
    await bot.add_cog(MinigamesCog(bot))

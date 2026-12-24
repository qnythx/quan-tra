import ast
import asyncio
import operator
import secrets
import string
import urllib.parse

import discord
from discord.ext import commands


_SAFE_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def _safe_eval(node):
    if isinstance(node, ast.Expression):
        return _safe_eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_OPS:
        left = _safe_eval(node.left)
        right = _safe_eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 100:
            raise ValueError("Số mũ quá lớn (tối đa 100).")
        return _SAFE_OPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_OPS:
        return _SAFE_OPS[type(node.op)](_safe_eval(node.operand))
    raise ValueError("Biểu thức không hợp lệ hoặc chứa ký tự không được hỗ trợ.")


class ExtrasCog(commands.Cog, name="Tiện ích nhỏ"):
    """Các lệnh tiện ích & vui linh tinh cho Quán Trà."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._tasks: set[asyncio.Task] = set()

    def cog_unload(self):
        for t in list(self._tasks):
            t.cancel()
        self._tasks.clear()

    @commands.command(name="remind", aliases=["nhacnho"])
    async def remind_cmd(self, ctx: commands.Context, minutes: float, *, text: str):
        """Đặt nhắc hẹn nhanh (tối đa 1440 phút / 24h)."""
        if minutes <= 0 or minutes > 1440:
            return await ctx.reply("⏱️ Số phút phải từ `0.1` đến `1440` (24 giờ).")
        clean = text.strip()[:300]
        await ctx.reply(f"⏰ Đã hẹn nhắc sau **{minutes:g} phút**: {clean}")

        async def _wait_and_ping():
            try:
                await asyncio.sleep(minutes * 60)
                await ctx.channel.send(f"🔔 {ctx.author.mention} **Nhắc hẹn:** {clean}")
            except asyncio.CancelledError:
                pass
            except discord.HTTPException:
                pass

        task = asyncio.create_task(_wait_and_ping())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    @commands.command(name="calc", aliases=["tinh"])
    async def calc_cmd(self, ctx: commands.Context, *, expr: str):
        """Máy tính nhanh an toàn (+ - * / // % **)."""
        raw = expr.replace("×", "*").replace("÷", "/").replace("^", "**").strip()
        if len(raw) > 120:
            return await ctx.reply("⚠️ Biểu thức quá dài (tối đa 120 ký tự).")
        try:
            tree = ast.parse(raw, mode="eval")
            res = _safe_eval(tree)
            if isinstance(res, float) and res.is_integer():
                res = int(res)
            await ctx.reply(f"🧮 `{raw}` = **`{res}`**")
        except ZeroDivisionError:
            await ctx.reply("❌ Không thể chia cho `0`.")
        except Exception as e:
            await ctx.reply(f"❌ {e}")

    @commands.command(name="genpass", aliases=["passgen"])
    async def genpass_cmd(self, ctx: commands.Context, length: int = 16):
        """Tạo mật khẩu ngẫu nhiên an toàn và gửi riêng qua DM."""
        length = max(8, min(64, length))
        alphabet = string.ascii_letters + string.digits + "!@#$%^&*-_=+"
        pw = "".join(secrets.choice(alphabet) for _ in range(length))
        try:
            await ctx.author.send(f"🔐 **Mật khẩu ngẫu nhiên ({length} ký tự):**\n||`{pw}`||\n-# Chỉ mình bạn thấy tin nhắn này.")
            if ctx.guild:
                await ctx.reply("📩 Mình đã gửi mật khẩu riêng qua DM cho bạn rồi.")
        except discord.Forbidden:
            await ctx.reply("⚠️ Bạn đang tắt DM từ server nên mình không gửi riêng được để tránh lộ mật khẩu.")

    @commands.command(name="qr")
    async def qr_cmd(self, ctx: commands.Context, *, content: str):
        """Tạo ảnh mã QR nhanh từ văn bản hoặc đường link."""
        data = content.strip()[:500]
        url = "https://api.qrserver.com/v1/create-qr-code/?size=360x360&data=" + urllib.parse.quote(data)
        embed = discord.Embed(title="📱 Mã QR của bạn", description=f"`{data[:120]}`", color=0x5865F2)
        embed.set_image(url=url)
        await ctx.reply(embed=embed)

    @commands.command(name="dinhdang", aliases=["textinfo"])
    async def dinhdang_cmd(self, ctx: commands.Context, *, text: str):
        """Xem nhanh thông tin & biến đổi văn bản."""
        t = text.strip()[:400]
        words = len(t.split())
        embed = discord.Embed(title="📝 Định dạng văn bản", color=0x22C55E)
        embed.add_field(name="Thống kê", value=f"**{len(t)}** ký tự • **{words}** từ", inline=False)
        embed.add_field(name="IN HOA", value=t.upper()[:200], inline=False)
        embed.add_field(name="chữ thường", value=t.lower()[:200], inline=False)
        embed.add_field(name="Đảo ngược", value=t[::-1][:200], inline=False)
        await ctx.reply(embed=embed)

    @commands.command(name="demnguoc", aliases=["countdown"])
    async def demnguoc_cmd(self, ctx: commands.Context, seconds: int, *, label: str = "Hết giờ!"):
        """Đếm ngược nhanh (1–60 giây)."""
        if seconds < 1 or seconds > 60:
            return await ctx.reply("⏱️ Chỉ hỗ trợ đếm ngược từ `1` đến `60` giây.")
        msg = await ctx.reply(f"⏳ Còn **{seconds}s** — {label[:100]}")
        left = seconds
        while left > 0:
            step = 5 if left > 10 else 1
            await asyncio.sleep(min(step, left))
            left -= min(step, left)
            try:
                if left > 0:
                    await msg.edit(content=f"⏳ Còn **{left}s** — {label[:100]}")
                else:
                    await msg.edit(content=f"🎉 **{label[:100]}** ({ctx.author.mention})")
            except discord.HTTPException:
                break


async def setup(bot: commands.Bot):
    await bot.add_cog(ExtrasCog(bot))

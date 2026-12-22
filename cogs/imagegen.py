from __future__ import annotations

import asyncio
import io
import textwrap

import discord
from discord.ext import commands

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # báo rõ ràng nếu chưa cài thư viện
    Image = None

MAX_CHARS = 300
CARD_WIDTH = 900
PADDING = 60
BG_COLOR = (24, 26, 34)        # xám than, cùng tông với màu Discord dark mode
ACCENT_COLOR = (88, 101, 242)  # blurple
TEXT_COLOR = (235, 235, 240)
NAME_COLOR = (148, 155, 170)

# Thử lần lượt vài đường dẫn font hệ thống phổ biến; không có cái nào thì dùng font mặc định của Pillow.
FONT_CANDIDATES_BOLD = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
]
FONT_CANDIDATES_REGULAR = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
]


def _load_font(candidates: list[str], size: int):
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except (OSError, IOError):
            continue
    return ImageFont.load_default()


def render_quote_card(text: str, author_name: str) -> bytes:
    """Vẽ 1 ảnh PNG kiểu thẻ trích dẫn từ `text`. Trả về bytes PNG. Hàm này chặn (blocking),
    gọi qua run_in_executor để không treo event loop."""
    font_text = _load_font(FONT_CANDIDATES_BOLD, 40)
    font_name = _load_font(FONT_CANDIDATES_REGULAR, 26)

    max_line_chars = 36
    lines = []
    for paragraph in text.splitlines() or [""]:
        wrapped = textwrap.wrap(paragraph, width=max_line_chars) or [""]
        lines.extend(wrapped)

    tmp_img = Image.new("RGB", (10, 10))
    tmp_draw = ImageDraw.Draw(tmp_img)
    line_height = tmp_draw.textbbox((0, 0), "Ag", font=font_text)[3] + 16
    name_height = tmp_draw.textbbox((0, 0), author_name, font=font_name)[3] + 10

    height = PADDING * 2 + line_height * len(lines) + name_height + 20
    width = CARD_WIDTH

    img = Image.new("RGB", (width, height), BG_COLOR)
    draw = ImageDraw.Draw(img)

    # Thanh accent bên trái
    draw.rectangle([0, 0, 10, height], fill=ACCENT_COLOR)

    y = PADDING
    for line in lines:
        draw.text((PADDING, y), line, font=font_text, fill=TEXT_COLOR)
        y += line_height

    draw.text((PADDING, y + 10), f"— {author_name}", font=font_name, fill=NAME_COLOR)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf.getvalue()


class ImageGenCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_check(self, ctx):
        if Image is None:
            await ctx.send("❌ Chưa cài `Pillow`. Chạy `pip install -r requirements.txt` rồi khởi động lại bot.")
            return False
        return True

    @commands.hybrid_command(name="texttoimage", aliases=["tti", "quote"])
    @commands.cooldown(1, 5, commands.BucketType.user)
    async def texttoimage(self, ctx, *, text: str):
        """Biến đoạn chữ thành ảnh thẻ trích dẫn. VD: texttoimage Cố lên nhé!"""
        text = text.strip()
        if not text:
            return await ctx.send("❌ Thiếu nội dung. VD: `texttoimage Cố lên nhé!`")
        if len(text) > MAX_CHARS:
            return await ctx.send(f"❌ Nội dung quá dài (tối đa {MAX_CHARS} ký tự).")

        loop = asyncio.get_running_loop()
        try:
            data = await loop.run_in_executor(None, render_quote_card, text, ctx.author.display_name)
        except Exception as e:  # noqa: BLE001
            return await ctx.send(f"❌ Không tạo được ảnh.\nLý do: `{type(e).__name__}: {e}`")

        await ctx.send(file=discord.File(io.BytesIO(data), filename="quote.png"))


async def setup(bot):
    await bot.add_cog(ImageGenCog(bot))

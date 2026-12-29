"""
cogs/life.py — Tiện ích đời sống cho Quán Trà.
- t!thoitiet [tỉnh/TP]         : Free (Open-Meteo, không cần key, mặc định Cần Thơ)
- t!chiatien <tổng> <người> [%] : Free (hiểu 150k, 1.2tr, 350000)
- t!glowup (alias: t!gu)       : Chỉ Admin / Owner (theo dõi thói quen thay đổi bản thân)
  - t!gu                       : checklist hôm nay + streak
  - t!gu done <số...>          : đánh dấu xong (vd: t!gu done 1 3)
  - t!gu undo <số...>          : bỏ đánh dấu
  - t!gu add <tên thói quen>   : thêm mục mới
  - t!gu del <số>              : xóa mục
  - t!gu note <ghi chú>        : ghi nhanh 1 dòng cho hôm nay
  - t!gu week                  : xem 7 ngày gần nhất
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone

import aiohttp
import discord
from discord.ext import commands

DARK = 0x2B2D31
VN_TZ = timezone(timedelta(hours=7))
GLOWUP_FILE = "json/glowup.json"
DEFAULT_HABITS = [
    "Uống đủ nước",
    "Ngủ sớm",
    "Vận động 20–30 phút",
    "Chăm sóc da / gọn gàng",
    "Học hoặc đọc sách",
]

WMO_VI = {
    0: "Trời quang",
    1: "Ít mây",
    2: "Có mây",
    3: "Nhiều mây",
    45: "Sương mù",
    48: "Sương mù dày",
    51: "Mưa phùn nhẹ",
    53: "Mưa phùn",
    55: "Mưa phùn dày",
    61: "Mưa nhẹ",
    63: "Mưa vừa",
    65: "Mưa to",
    80: "Mưa rào nhẹ",
    81: "Mưa rào",
    82: "Mưa rào mạnh",
    95: "Có dông",
    96: "Dông kèm mưa đá",
    99: "Dông mạnh kèm mưa đá",
}


def _now_vn() -> datetime:
    return datetime.now(VN_TZ)


def _load_gu() -> dict:
    if not os.path.exists(GLOWUP_FILE):
        return {}
    try:
        with open(GLOWUP_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_gu(data: dict) -> None:
    os.makedirs(os.path.dirname(GLOWUP_FILE), exist_ok=True)
    with open(GLOWUP_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _parse_money(raw: str) -> float | None:
    s = raw.strip().lower().replace(" ", "").replace("đ", "").replace("vnd", "")
    m = re.fullmatch(r"(\d+(?:[.,]\d+)?)(k|ng|tr|m)?", s)
    if not m:
        return None
    num = float(m.group(1).replace(",", "."))
    unit = m.group(2)
    if unit in ("k", "ng"):
        num *= 1_000
    elif unit in ("tr", "m"):
        num *= 1_000_000
    return num if num > 0 else None


def _fmt_vnd(amount: float) -> str:
    return f"{round(amount):,}".replace(",", ".") + "đ"


class LifeCog(commands.Cog, name="Life"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.gu_data = _load_gu()

    def _is_admin_or_owner(self, ctx: commands.Context) -> bool:
        if ctx.author.id == 1278867909229285448:
            return True
        if ctx.bot.owner_id and ctx.author.id == ctx.bot.owner_id:
            return True
        if ctx.guild and isinstance(ctx.author, discord.Member):
            return ctx.author.guild_permissions.administrator
        return False

    def _user_gu(self, uid: int) -> dict:
        k = str(uid)
        if k not in self.gu_data or not isinstance(self.gu_data[k], dict):
            self.gu_data[k] = {
                "habits": list(DEFAULT_HABITS),
                "days": {},
                "notes": {},
            }
        u = self.gu_data[k]
        u.setdefault("habits", list(DEFAULT_HABITS))
        u.setdefault("days", {})
        u.setdefault("notes", {})
        return u

    def _calc_streak(self, u: dict) -> int:
        days = u.get("days", {})
        today = _now_vn().date()
        streak = 0
        # Start from today if done at least 1 habit, else check from yesterday
        start_offset = 0 if days.get(today.isoformat()) else 1
        for i in range(start_offset, 366):
            d_key = (today - timedelta(days=i)).isoformat()
            if days.get(d_key):
                streak += 1
            else:
                break
        return streak

    @commands.command(name="thoitiet", aliases=["tt", "weather"])
    async def thoitiet(self, ctx: commands.Context, *, city: str = "Cần Thơ"):
        q = city.strip()
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as s:
            async with s.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": q, "count": 1, "language": "vi", "format": "json"},
            ) as rg:
                if rg.status != 200:
                    return await ctx.reply("Không lấy được dữ liệu địa điểm lúc này.", mention_author=False)
                geo = await rg.json()
            results = geo.get("results") or []
            if not results:
                return await ctx.reply(f"Không tìm thấy `{q}`.", mention_author=False)
            loc = results[0]
            lat, lon = loc["latitude"], loc["longitude"]
            place = loc.get("name", q)
            admin1 = loc.get("admin1") or ""
            label = f"{place}, {admin1}" if admin1 and admin1.lower() != place.lower() else place

            async with s.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "current": "temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m",
                    "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,uv_index_max",
                    "timezone": "Asia/Ho_Chi_Minh",
                    "forecast_days": 1,
                },
            ) as rw:
                if rw.status != 200:
                    return await ctx.reply("Không lấy được dữ liệu thời tiết lúc này.", mention_author=False)
                w = await rw.json()

        cur = w.get("current", {})
        day = w.get("daily", {})
        desc = WMO_VI.get(cur.get("weather_code", -1), "Không rõ")
        t_now = cur.get("temperature_2m", "?")
        t_feel = cur.get("apparent_temperature", "?")
        hum = cur.get("relative_humidity_2m", "?")
        wind = cur.get("wind_speed_10m", "?")
        t_max = (day.get("temperature_2m_max") or ["?"])[0]
        t_min = (day.get("temperature_2m_min") or ["?"])[0]
        rain = (day.get("precipitation_probability_max") or ["?"])[0]
        uv = (day.get("uv_index_max") or ["?"])[0]

        emb = discord.Embed(
            title=f"Thời tiết · {label}",
            description=(
                f"**{t_now}°C** ({desc}) · cảm giác **{t_feel}°C**\n"
                f"Trong ngày: `{t_min}°C` – `{t_max}°C`\n"
                f"Khả năng mưa: `{rain}%` · Độ ẩm: `{hum}%`\n"
                f"Gió: `{wind} km/h` · UV tối đa: `{uv}`"
            ),
            color=DARK,
        )
        emb.set_footer(text="Nguồn: Open-Meteo")
        await ctx.reply(embed=emb, mention_author=False)

    @commands.command(name="chiatien", aliases=["ct", "split"])
    async def chiatien(self, ctx: commands.Context, total_raw: str, people: int, tip_pct: float = 0.0):
        total = _parse_money(total_raw)
        if total is None:
            return await ctx.reply("Số tiền không hợp lệ. Ví dụ: `t!chiatien 240k 4` hoặc `t!chiatien 1.2tr 5 10`", mention_author=False)
        if people < 1 or people > 500:
            return await ctx.reply("Số người phải từ 1 đến 500.", mention_author=False)
        if tip_pct < 0 or tip_pct > 100:
            return await ctx.reply("Phần trăm phụ phí/tip từ 0 đến 100.", mention_author=False)

        grand = total * (1 + tip_pct / 100.0)
        each = grand / people
        each_round = round(each / 1000) * 1000

        lines = [
            f"Tổng: **{_fmt_vnd(total)}**" + (f" (+{tip_pct:g}% = **{_fmt_vnd(grand)}**)" if tip_pct > 0 else ""),
            f"Số người: **{people}**",
            f"Mỗi người: **{_fmt_vnd(each)}**",
        ]
        if abs(each_round - each) >= 1 and people > 1:
            lines.append(f"Làm tròn nghìn: **{_fmt_vnd(each_round)}**")

        emb = discord.Embed(title="Chia tiền", description="\n".join(lines), color=DARK)
        await ctx.reply(embed=emb, mention_author=False)

    @commands.group(name="glowup", aliases=["gu"], invoke_without_command=True)
    async def glowup(self, ctx: commands.Context):
        if not self._is_admin_or_owner(ctx):
            return await ctx.reply("Lệnh này chỉ dành cho Admin / Owner.", mention_author=False)

        u = self._user_gu(ctx.author.id)
        today = _now_vn().date().isoformat()
        done_list = set(u["days"].get(today, []))
        habits = u["habits"]
        streak = self._calc_streak(u)

        lines = []
        for idx, h in enumerate(habits, start=1):
            mark = "[x]" if idx - 1 in done_list else "[ ]"
            lines.append(f"`{mark}` **{idx}.** {h}")

        done_count = sum(1 for i in range(len(habits)) if i in done_list)
        note = (u["notes"].get(today) or "").strip()
        desc = "\n".join(lines) if lines else "Chưa có mục nào. Thêm bằng `t!gu add <tên>`"
        if note:
            desc += f"\n\nGhi chú: {note}"

        emb = discord.Embed(
            title=f"Glow up · {_now_vn().strftime('%d/%m/%Y')}",
            description=desc,
            color=DARK,
        )
        emb.set_footer(text=f"Hoàn thành: {done_count}/{len(habits)} · Chuỗi: {streak} ngày")
        await ctx.reply(embed=emb, mention_author=False)

    @glowup.command(name="done", aliases=["tick", "xong"])
    async def gu_done(self, ctx: commands.Context, *nums: int):
        if not self._is_admin_or_owner(ctx):
            return await ctx.reply("Lệnh này chỉ dành cho Admin / Owner.", mention_author=False)
        if not nums:
            return await ctx.reply("Nhập số mục cần tick. Ví dụ: `t!gu done 1 3`", mention_author=False)
        u = self._user_gu(ctx.author.id)
        today = _now_vn().date().isoformat()
        done = set(u["days"].get(today, []))
        for n in nums:
            if 1 <= n <= len(u["habits"]):
                done.add(n - 1)
        u["days"][today] = sorted(done)
        _save_gu(self.gu_data)
        await ctx.reply(f"Đã tick {len(done)}/{len(u['habits'])} mục hôm nay. Chuỗi: **{self._calc_streak(u)} ngày**.", mention_author=False)

    @glowup.command(name="undo", aliases=["bo"])
    async def gu_undo(self, ctx: commands.Context, *nums: int):
        if not self._is_admin_or_owner(ctx):
            return await ctx.reply("Lệnh này chỉ dành cho Admin / Owner.", mention_author=False)
        u = self._user_gu(ctx.author.id)
        today = _now_vn().date().isoformat()
        done = set(u["days"].get(today, []))
        for n in nums:
            done.discard(n - 1)
        u["days"][today] = sorted(done)
        _save_gu(self.gu_data)
        await ctx.reply(f"Còn {len(done)}/{len(u['habits'])} mục đã xong hôm nay.", mention_author=False)

    @glowup.command(name="add", aliases=["them"])
    async def gu_add(self, ctx: commands.Context, *, habit: str):
        if not self._is_admin_or_owner(ctx):
            return await ctx.reply("Lệnh này chỉ dành cho Admin / Owner.", mention_author=False)
        h = habit.strip()[:100]
        if not h:
            return await ctx.reply("Nhập tên thói quen cần thêm.", mention_author=False)
        u = self._user_gu(ctx.author.id)
        if len(u["habits"]) >= 15:
            return await ctx.reply("Tối đa 15 mục cho gọn thôi.", mention_author=False)
        u["habits"].append(h)
        _save_gu(self.gu_data)
        await ctx.reply(f"Đã thêm mục **{len(u['habits'])}**: {h}", mention_author=False)

    @glowup.command(name="del", aliases=["xoa", "rm"])
    async def gu_del(self, ctx: commands.Context, num: int):
        if not self._is_admin_or_owner(ctx):
            return await ctx.reply("Lệnh này chỉ dành cho Admin / Owner.", mention_author=False)
        u = self._user_gu(ctx.author.id)
        if not (1 <= num <= len(u["habits"])):
            return await ctx.reply("Số mục không tồn tại.", mention_author=False)
        removed = u["habits"].pop(num - 1)
        idx_rm = num - 1
        for d_k, arr in list(u["days"].items()):
            new_arr = [i if i < idx_rm else i - 1 for i in arr if i != idx_rm]
            u["days"][d_k] = new_arr
        _save_gu(self.gu_data)
        await ctx.reply(f"Đã xóa: {removed}", mention_author=False)

    @glowup.command(name="note", aliases=["ghichu"])
    async def gu_note(self, ctx: commands.Context, *, text: str):
        if not self._is_admin_or_owner(ctx):
            return await ctx.reply("Lệnh này chỉ dành cho Admin / Owner.", mention_author=False)
        u = self._user_gu(ctx.author.id)
        today = _now_vn().date().isoformat()
        u["notes"][today] = text.strip()[:300]
        _save_gu(self.gu_data)
        await ctx.reply("Đã lưu ghi chú hôm nay.", mention_author=False)

    @glowup.command(name="week", aliases=["tuan"])
    async def gu_week(self, ctx: commands.Context):
        if not self._is_admin_or_owner(ctx):
            return await ctx.reply("Lệnh này chỉ dành cho Admin / Owner.", mention_author=False)
        u = self._user_gu(ctx.author.id)
        today = _now_vn().date()
        total = max(1, len(u["habits"]))
        lines = []
        for i in range(6, -1, -1):
            d = today - timedelta(days=i)
            done_n = len(u["days"].get(d.isoformat(), []))
            bar = "■" * min(done_n, total) + "□" * max(0, total - done_n)
            lines.append(f"`{d.strftime('%d/%m')}`  {bar}  {done_n}/{total}")
        emb = discord.Embed(
            title="Glow up · 7 ngày gần nhất",
            description="\n".join(lines),
            color=DARK,
        )
        emb.set_footer(text=f"Chuỗi hiện tại: {self._calc_streak(u)} ngày")
        await ctx.reply(embed=emb, mention_author=False)


    def _pick_font(self, size: int, bold: bool = False):
        from PIL import ImageFont
        candidates = (
            [
                "/system/fonts/Roboto-Bold.ttf",
                "/system/fonts/DroidSans-Bold.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                "/data/data/com.termux/files/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
            ]
            if bold
            else [
                "/system/fonts/Roboto-Regular.ttf",
                "/system/fonts/DroidSans.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                "/data/data/com.termux/files/usr/share/fonts/TTF/DejaVuSans.ttf",
            ]
        )
        for path in candidates:
            if os.path.exists(path):
                try:
                    return ImageFont.truetype(path, size)
                except Exception:
                    pass
        return ImageFont.load_default()

    def _render_rate_card(self, data: dict, thumb_bytes: bytes | None = None) -> bytes:
        import io
        from PIL import Image, ImageDraw, ImageOps

        W, H = 960, 560
        bg = (24, 25, 28)
        card = (36, 38, 43)
        bar_bg = (58, 61, 68)
        fg = (242, 243, 245)
        muted = (158, 164, 174)
        accent = (212, 216, 222)

        im = Image.new("RGB", (W, H), bg)
        dr = ImageDraw.Draw(im)
        dr.rounded_rectangle((24, 24, W - 24, H - 24), radius=20, fill=card)

        f_title = self._pick_font(22, bold=True)
        f_big = self._pick_font(62, bold=True)
        f_sub = self._pick_font(18, bold=False)
        f_label = self._pick_font(20, bold=False)
        f_score = self._pick_font(20, bold=True)
        f_tip = self._pick_font(18, bold=False)

        # Thumbnail (top-left)
        x0 = 56
        if thumb_bytes:
            try:
                th = Image.open(io.BytesIO(thumb_bytes))
                th = ImageOps.exif_transpose(th).convert("RGB")
                th = ImageOps.fit(th, (104, 104), method=Image.Resampling.LANCZOS)
                mask = Image.new("L", (104, 104), 0)
                ImageDraw.Draw(mask).ellipse((0, 0, 104, 104), fill=255)
                im.paste(th, (x0, 52), mask)
                x0 = 180
            except Exception:
                pass

        overall = float(data.get("overall", 7.0))
        dr.text((x0, 54), "GLOW UP REPORT", font=f_title, fill=muted)
        dr.text((x0, 82), f"{overall:.1f}", font=f_big, fill=fg)
        dr.text((x0 + 108, 114), "/ 10", font=f_title, fill=muted)

        # Date on top right
        dr.text((W - 180, 56), _now_vn().strftime("%d/%m/%Y"), font=f_sub, fill=muted)

        # Progress bars
        cats = [
            ("Góc chụp & ánh sáng", data.get("angle", 7)),
            ("Tóc & độ gọn gàng", data.get("hair", 7)),
            ("Da mặt & thần thái", data.get("skin", 7)),
            ("Phong cách / trang phục", data.get("style", 7)),
        ]
        y = 192
        bx, bw, bh = 56, W - 112, 14
        for name, val in cats:
            v = max(0.0, min(10.0, float(val)))
            dr.text((bx, y), name, font=f_label, fill=fg)
            dr.text((bx + bw - 54, y), f"{v:.1f}", font=f_score, fill=fg)
            by = y + 32
            dr.rounded_rectangle((bx, by, bx + bw, by + bh), radius=7, fill=bar_bg)
            fw = max(12, int(bw * (v / 10.0)))
            dr.rounded_rectangle((bx, by, bx + fw, by + bh), radius=7, fill=accent)
            y += 62

        # Divider
        dr.line((56, y + 6, W - 56, y + 6), fill=bar_bg, width=2)
        y += 22

        plus = str(data.get("plus") or "").strip()[:120]
        tips = [str(t).strip()[:110] for t in (data.get("tips") or []) if str(t).strip()][:3]

        if plus:
            dr.text((56, y), f"+ {plus}", font=f_tip, fill=fg)
            y += 30
        for t in tips:
            dr.text((56, y), f"- {t}", font=f_tip, fill=muted)
            y += 26

        buf = io.BytesIO()
        im.save(buf, "PNG", optimize=True)
        return buf.getvalue()

    async def _analyze_face_images(self, images: list[tuple[bytes, str]]) -> tuple[dict | None, str | None]:
        import asyncio
        from google import genai
        from google.genai import types

        api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not api_key:
            return None, "Chưa thấy `GEMINI_API_KEY` trong `.env`."

        prompt = (
            "Bạn là một người bạn am hiểu grooming và nhiếp ảnh. Nhận xét ảnh chân dung này bằng tiếng Việt tự nhiên, thẳng thắn nhưng tôn trọng (chỉ đánh giá yếu tố có thể cải thiện như góc chụp, ánh sáng, tóc, độ gọn gàng, thần thái, trang phục; không phán xét ngoại hình bẩm sinh; không văn mẫu AI).\n"
            "Chỉ trả về đúng 1 JSON hợp lệ theo mẫu (không thêm ```json hay chữ ngoài):\n"
            '{"overall":7.5,"angle":7.5,"hair":7.0,"skin":7.5,"style":7.5,"plus":"1 dòng điểm cộng ngắn","tips":["gợi ý 1 ngắn","gợi ý 2 ngắn","gợi ý 3 ngắn"]}'
        )

        contents = [types.Part.from_bytes(data=b, mime_type=m) for b, m in images]
        contents.append(prompt)

        client = genai.Client(api_key=api_key)
        model = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
        last_err = None
        for attempt in range(3):
            try:
                resp = await client.aio.models.generate_content(model=model, contents=contents)
                raw = (resp.text or "").strip()
                raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw).strip()
                m = re.search(r"\{.*\}", raw, re.S)
                if m:
                    parsed = json.loads(m.group(0))
                    return parsed, None
            except Exception as e:
                last_err = e
                if "503" in str(e) or "UNAVAILABLE" in str(e):
                    await asyncio.sleep(2 * (attempt + 1))
                    continue
                break
        return None, f"Chưa chấm được lúc này (`{type(last_err).__name__}`). Thử lại sau xíu nhé."

    @glowup.command(name="rate", aliases=["cham", "face"])
    async def gu_rate(self, ctx: commands.Context):
        """Đính kèm 1–3 ảnh (hoặc reply tin có ảnh) để xuất thẻ ảnh PNG đánh giá."""
        if not self._is_admin_or_owner(ctx):
            return await ctx.reply("Lệnh này chỉ dành cho Admin / Owner.", mention_author=False)

        msg = ctx.message
        atts = [a for a in msg.attachments if (a.content_type or "").startswith("image/")]
        if not atts and msg.reference and isinstance(msg.reference.resolved, discord.Message):
            atts = [a for a in msg.reference.resolved.attachments if (a.content_type or "").startswith("image/")]
        if not atts:
            return await ctx.reply("Đính kèm 1–3 ảnh (hoặc reply tin có ảnh) kèm `t!gu rate` nhé.", mention_author=False)

        wait_msg = await ctx.reply("Đang xem ảnh & xuất thẻ...", mention_author=False)
        imgs: list[tuple[bytes, str]] = []
        for a in atts[:3]:
            if a.size <= 8 * 1024 * 1024:
                imgs.append((await a.read(), a.content_type or "image/jpeg"))
        if not imgs:
            return await wait_msg.edit(content="Ảnh lỗi hoặc lớn quá 8MB.")

        data, err = await self._analyze_face_images(imgs)
        if err or not data:
            return await wait_msg.edit(content=err or "Không phân tích được ảnh.")

        import io
        png = self._render_rate_card(data, imgs[0][0])
        await wait_msg.delete()
        await ctx.reply(
            file=discord.File(io.BytesIO(png), filename="glowup_rate.png"),
            mention_author=False,
        )

    @glowup.command(name="scan", aliases=["quet", "3goc"])
    async def gu_scan(self, ctx: commands.Context):
        """Chế độ hướng dẫn xoay mặt 3 góc ngay trong kênh chat (thay cho cam voice)."""
        if not self._is_admin_or_owner(ctx):
            return await ctx.reply("Lệnh này chỉ dành cho Admin / Owner.", mention_author=False)

        import asyncio, io
        steps = [
            "Bước 1/3: Gửi 1 ảnh **chính diện** (nhìn thẳng, đủ sáng).",
            "Bước 2/3: Xoay mặt **nghiêng trái** rồi gửi 1 ảnh.",
            "Bước 3/3: Xoay mặt **nghiêng phải** (hoặc góc toàn cảnh tóc + áo) rồi gửi 1 ảnh.",
        ]
        imgs: list[tuple[bytes, str]] = []
        to_delete: list[discord.Message] = []

        def check(m: discord.Message) -> bool:
            if m.author.id != ctx.author.id or m.channel.id != ctx.channel.id:
                return False
            if (m.content or "").strip().lower() in ("huy", "huỷ", "cancel"):
                return True
            return any((a.content_type or "").startswith("image/") for a in m.attachments)

        prompt_msg = await ctx.reply(steps[0] + "\n*(Gõ `huy` nếu muốn dừng, chờ tối đa 90s/bước)*", mention_author=False)
        to_delete.append(prompt_msg)

        for idx, step_text in enumerate(steps):
            if idx > 0:
                await prompt_msg.edit(content=step_text + "\n*(Gõ `huy` để dừng)*")
            try:
                reply = await self.bot.wait_for("message", timeout=90.0, check=check)
            except asyncio.TimeoutError:
                await prompt_msg.edit(content="Hết thời gian chờ, hủy phiên scan.")
                return
            if (reply.content or "").strip().lower() in ("huy", "huỷ", "cancel"):
                await prompt_msg.edit(content="Đã hủy phiên scan.")
                return
            att = next(a for a in reply.attachments if (a.content_type or "").startswith("image/"))
            imgs.append((await att.read(), att.content_type or "image/jpeg"))
            to_delete.append(reply)

        await prompt_msg.edit(content="Đã đủ 3 góc, đang chấm & vẽ thẻ đánh giá...")
        data, err = await self._analyze_face_images(imgs)
        if err or not data:
            return await prompt_msg.edit(content=err or "Không phân tích được ảnh.")

        png = self._render_rate_card(data, imgs[0][0])
        await ctx.send(
            content=f"Kết quả của {ctx.author.mention} *(ảnh gốc không lưu lại)*",
            file=discord.File(io.BytesIO(png), filename="glowup_scan.png"),
        )
        for m in to_delete:
            try:
                await m.delete()
            except Exception:
                pass


    # ---------- TODO (Free, json/todo.json) ----------
    def _todo_load(self) -> dict:
        fp = "json/todo.json"
        if not os.path.exists(fp):
            return {}
        try:
            with open(fp, "r", encoding="utf-8") as f:
                d = json.load(f)
                return d if isinstance(d, dict) else {}
        except Exception:
            return {}

    def _todo_save(self, data: dict) -> None:
        os.makedirs("json", exist_ok=True)
        with open("json/todo.json", "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    @commands.group(name="todo", aliases=["viec", "cv"], invoke_without_command=True)
    async def todo(self, ctx: commands.Context):
        data = self._todo_load()
        items = data.get(str(ctx.author.id), [])
        if not items:
            return await ctx.reply("Chưa có việc nào. Thêm bằng `t!todo add <nội dung>`.", mention_author=False)
        lines = [
            f"`{'[x]' if it.get('done') else '[ ]'}` **{i}.** {it.get('text','')}"
            for i, it in enumerate(items, 1)
        ]
        done_n = sum(1 for it in items if it.get("done"))
        emb = discord.Embed(title="Việc cần làm", description="\n".join(lines[:30]), color=DARK)
        emb.set_footer(text=f"Xong: {done_n}/{len(items)}")
        await ctx.reply(embed=emb, mention_author=False)

    @todo.command(name="add", aliases=["them"])
    async def todo_add(self, ctx: commands.Context, *, text: str):
        data = self._todo_load()
        uid = str(ctx.author.id)
        items = data.setdefault(uid, [])
        if len(items) >= 30:
            return await ctx.reply("Tối đa 30 việc thôi, xóa bớt cho gọn nhé.", mention_author=False)
        items.append({"text": text.strip()[:120], "done": False})
        self._todo_save(data)
        await ctx.reply(f"Đã thêm mục **{len(items)}**: {text.strip()[:120]}", mention_author=False)

    @todo.command(name="done", aliases=["xong", "tick"])
    async def todo_done(self, ctx: commands.Context, *nums: int):
        data = self._todo_load()
        items = data.get(str(ctx.author.id), [])
        for n in nums:
            if 1 <= n <= len(items):
                items[n - 1]["done"] = True
        self._todo_save(data)
        done_n = sum(1 for it in items if it.get("done"))
        await ctx.reply(f"Đã tick xong ({done_n}/{len(items)}).", mention_author=False)

    @todo.command(name="del", aliases=["xoa", "rm"])
    async def todo_del(self, ctx: commands.Context, num: int):
        data = self._todo_load()
        items = data.get(str(ctx.author.id), [])
        if not (1 <= num <= len(items)):
            return await ctx.reply("Số mục không tồn tại.", mention_author=False)
        removed = items.pop(num - 1)
        self._todo_save(data)
        await ctx.reply(f"Đã xóa: {removed.get('text','')}", mention_author=False)

    @todo.command(name="clear", aliases=["don"])
    async def todo_clear(self, ctx: commands.Context):
        data = self._todo_load()
        uid = str(ctx.author.id)
        items = data.get(uid, [])
        kept = [it for it in items if not it.get("done")]
        removed_n = len(items) - len(kept)
        data[uid] = kept
        self._todo_save(data)
        await ctx.reply(f"Đã dọn **{removed_n}** mục đã xong.", mention_author=False)

    # ---------- CHI TIÊU (Free, json/expense.json) ----------
    def _exp_load(self) -> dict:
        fp = "json/expense.json"
        if not os.path.exists(fp):
            return {}
        try:
            with open(fp, "r", encoding="utf-8") as f:
                d = json.load(f)
                return d if isinstance(d, dict) else {}
        except Exception:
            return {}

    def _exp_save(self, data: dict) -> None:
        os.makedirs("json", exist_ok=True)
        with open("json/expense.json", "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    @commands.group(name="chi", aliases=["chitieu", "expense"], invoke_without_command=True)
    async def chi(self, ctx: commands.Context, amount_raw: str | None = None, *, note: str = ""):
        data = self._exp_load()
        uid = str(ctx.author.id)
        rows = data.setdefault(uid, [])
        now = _now_vn()
        today_s = now.strftime("%Y-%m-%d")
        month_s = now.strftime("%Y-%m")

        # Quick add: t!chi 35k trà sữa
        if amount_raw is not None:
            amt = _parse_money(amount_raw)
            if amt is None:
                return await ctx.reply("Ví dụ: `t!chi 35k trà sữa` hoặc `t!chi` để xem tổng.", mention_author=False)
            rows.insert(0, {"amount": round(amt), "note": (note.strip() or "Khác")[:80], "date": today_s})
            data[uid] = rows[:300]
            self._exp_save(data)
            today_sum = sum(r["amount"] for r in data[uid] if r.get("date") == today_s)
            return await ctx.reply(
                f"Đã ghi **{_fmt_vnd(amt)}** ({note.strip() or 'Khác'}) · Hôm nay: **{_fmt_vnd(today_sum)}**",
                mention_author=False,
            )

        if not rows:
            return await ctx.reply("Chưa có khoản chi nào. Ghi nhanh: `t!chi 35k trà sữa`", mention_author=False)

        today_sum = sum(r["amount"] for r in rows if r.get("date") == today_s)
        month_sum = sum(r["amount"] for r in rows if str(r.get("date", "")).startswith(month_s))
        recent = [
            f"`{i}.` `{r.get('date','')[5:]}` · **{_fmt_vnd(r.get('amount',0))}** — {r.get('note','')}"
            for i, r in enumerate(rows[:10], 1)
        ]
        emb = discord.Embed(
            title="Chi tiêu gần đây",
            description="\n".join(recent),
            color=DARK,
        )
        emb.set_footer(text=f"Hôm nay: {_fmt_vnd(today_sum)} · Tháng này: {_fmt_vnd(month_sum)}")
        await ctx.reply(embed=emb, mention_author=False)

    @chi.command(name="del", aliases=["xoa", "rm"])
    async def chi_del(self, ctx: commands.Context, num: int = 1):
        data = self._exp_load()
        rows = data.get(str(ctx.author.id), [])
        if not (1 <= num <= len(rows)):
            return await ctx.reply("Số mục không tồn tại.", mention_author=False)
        rm = rows.pop(num - 1)
        self._exp_save(data)
        await ctx.reply(f"Đã xóa: **{_fmt_vnd(rm.get('amount',0))}** — {rm.get('note','')}", mention_author=False)

    # ---------- POMODORO (Free) ----------
    @commands.command(name="pomo", aliases=["pomodoro", "taptrung"])
    async def pomo(self, ctx: commands.Context, work_or_cmd: str = "25", rest_min: int = 5):
        import asyncio
        if not hasattr(self, "_pomo_tasks"):
            self._pomo_tasks = {}
        uid = ctx.author.id
        if work_or_cmd.lower() in ("stop", "dung", "huy", "off"):
            t = self._pomo_tasks.pop(uid, None)
            if t and not t.done():
                t.cancel()
                return await ctx.reply("Đã dừng Pomodoro.", mention_author=False)
            return await ctx.reply("Bạn không có phiên Pomodoro nào đang chạy.", mention_author=False)

        try:
            work_min = int(work_or_cmd)
        except ValueError:
            return await ctx.reply("Dùng: `t!pomo 25 5` (học 25p, nghỉ 5p) hoặc `t!pomo stop`", mention_author=False)
        if not (1 <= work_min <= 180) or not (0 <= rest_min <= 60):
            return await ctx.reply("Giờ học 1–180 phút, giờ nghỉ 0–60 phút.", mention_author=False)

        old = self._pomo_tasks.pop(uid, None)
        if old and not old.done():
            old.cancel()

        async def _run():
            try:
                await asyncio.sleep(work_min * 60)
                if rest_min > 0:
                    await ctx.send(f"{ctx.author.mention} hết **{work_min} phút** rồi, nghỉ mắt **{rest_min} phút** nhé.")
                    await asyncio.sleep(rest_min * 60)
                    await ctx.send(f"{ctx.author.mention} hết giờ nghỉ, quay lại làm tiếp thôi.")
                else:
                    await ctx.send(f"{ctx.author.mention} hết **{work_min} phút** tập trung rồi.")
            except asyncio.CancelledError:
                pass
            finally:
                self._pomo_tasks.pop(uid, None)

        self._pomo_tasks[uid] = self.bot.loop.create_task(_run())
        await ctx.reply(f"Bắt đầu tập trung **{work_min}p**" + (f" → nghỉ **{rest_min}p**" if rest_min else "") + ". Dừng: `t!pomo stop`", mention_author=False)


async def setup(bot: commands.Bot):
    await bot.add_cog(LifeCog(bot))
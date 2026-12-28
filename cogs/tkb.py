"""
cogs/tkb.py — Thời Khóa Biểu (TKB) v2 tự động hoá cho Quán Trà Bot.

Luồng tự động:
1. Gửi ẢNH TKB vào kênh #up-thời-khóa-biểu (1586768010973286533)
   (không cần gõ lệnh, hoặc dùng t!tkb up) -> Gemini 3.5 Flash Lite tự tách T2..T7 (+ CN).
2. Lưu dữ liệu vào `json/tkb_data.json` và tự động gửi bảng TKB đầy đủ sang
   kênh #thời-khóa-biểu (1586892820072112178).
3. Mỗi ngày đúng giờ Việt Nam (UTC+7, từ 06:00 trở đi), tự động báo lịch HÔM NAY
   sang #thời-khóa-biểu và lưu `last_sent_date` vào `json/tkb_state.json` để
   không bao giờ báo trùng ngày (kể cả khi restart bot).
"""
from __future__ import annotations

import datetime
import json
import os
import re
from typing import Any

import discord
from discord.ext import commands, tasks

try:
    from google import genai
    from google.genai import types as genai_types
except Exception:
    genai = None
    genai_types = None

UP_CHANNEL_ID = 1586768010973286533     # #up-thời-khóa-biểu
OUT_CHANNEL_ID = 1586892820072112178    # #thời-khóa-biểu
NOTIFY_HOUR_VN = 6                      # Tự báo từ 06:00 sáng giờ VN

TKB_PATH = "json/tkb_data.json"
STATE_PATH = "json/tkb_state.json"

VN_TZ = datetime.timezone(datetime.timedelta(hours=7))
DAY_KEYS = ("T2", "T3", "T4", "T5", "T6", "T7", "CN")
DAY_NAMES = {
    "T2": "Thứ 2",
    "T3": "Thứ 3",
    "T4": "Thứ 4",
    "T5": "Thứ 5",
    "T6": "Thứ 6",
    "T7": "Thứ 7",
    "CN": "Chủ nhật",
}
COLOR_TEA = 0xC7A474
DEFAULT_MODEL = "gemini-3.5-flash-lite"

_GEMINI_PROMPT = (
    "Đọc thời khóa biểu (TKB) trong dữ liệu này và TRẢ VỀ DUY NHẤT JSON hợp lệ (không markdown, không ```).\n"
    "Cấu trúc bắt buộc:\n"
    '{"T2": ["..."], "T3": ["..."], "T4": ["..."], "T5": ["..."], "T6": ["..."], "T7": ["..."], "CN": []}\n'
    "Mỗi phần tử trong mảng là 1 tiết/môn học giữ gọn (vd: 'Tiết 1: Chào cờ', 'Tiết 6: Toán'). "
    "Nếu ngày nghỉ (vd 'Nghỉ tết') thì để ['Nghỉ tết']. Nếu trống thì để []."
)


def _load_json(path: str) -> dict[str, Any]:
    os.makedirs("json", exist_ok=True)
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
            return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save_json(path: str, data: dict[str, Any]) -> None:
    os.makedirs("json", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _normalize_schedule(raw: dict[str, Any]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for k in DAY_KEYS:
        val = raw.get(k) or raw.get(k.lower()) or []
        if isinstance(val, str):
            val = [x.strip() for x in re.split(r"[\n;]+", val) if x.strip()]
        elif isinstance(val, list):
            val = [str(x).strip() for x in val if str(x).strip()]
        else:
            val = []
        out[k] = val
    return out


def _extract_json(text: str) -> dict[str, Any] | None:
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.I | re.S).strip()
    try:
        obj = json.loads(t)
        return obj if isinstance(obj, dict) else None
    except Exception:
        m = re.search(r"\{.*\}", t, flags=re.S)
        if not m:
            return None
        try:
            obj = json.loads(m.group(0))
            return obj if isinstance(obj, dict) else None
        except Exception:
            return None


def _parse_text_local(text: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {k: [] for k in DAY_KEYS}
    cur: str | None = None
    day_rx = re.compile(
        r"^\s*(?:th[uứ]\s*([2-7])|t([2-7])|(cn|ch[uủ]\s*nh[aậ]t))\s*[:\-–—.]?\s*(.*)$",
        re.I,
    )
    for line in (text or "").splitlines():
        s = line.strip()
        if not s:
            continue
        m = day_rx.match(s)
        if m:
            if m.group(1) or m.group(2):
                cur = f"T{m.group(1) or m.group(2)}"
            else:
                cur = "CN"
            rest = (m.group(4) or "").strip()
            if rest:
                parts = [p.strip() for p in re.split(r"\s*[|;,]\s*", rest) if p.strip()]
                out[cur].extend(parts)
        elif cur:
            out[cur].append(s.lstrip("-•* "))
    return out


def _get_gemini_key() -> str:
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        val = os.environ.get(name, "").strip()
        if val:
            return val
    return ""


async def _parse_with_gemini(img_bytes: bytes | None, mime: str | None, text: str | None) -> dict[str, list[str]] | None:
    if not genai:
        return None
    key = _get_gemini_key()
    if not key:
        return None
    client = genai.Client(api_key=key)
    contents: list[Any] = [_GEMINI_PROMPT]
    if img_bytes and mime and genai_types:
        contents.append(genai_types.Part.from_bytes(data=img_bytes, mime_type=mime))
    if text:
        contents.append(text)
    resp = await client.aio.models.generate_content(
        model=os.environ.get("GEMINI_MODEL", DEFAULT_MODEL),
        contents=contents,
    )
    parsed = _extract_json(getattr(resp, "text", "") or "")
    return _normalize_schedule(parsed) if parsed else None


def _now_vn() -> datetime.datetime:
    return datetime.datetime.now(VN_TZ)


def _today_key(offset_days: int = 0) -> str:
    now = _now_vn() + datetime.timedelta(days=offset_days)
    return DAY_KEYS[now.weekday()]


def _format_week_embed(user: discord.abc.User, sched: dict[str, list[str]]) -> discord.Embed:
    e = discord.Embed(title=f"📅 Thời Khóa Biểu — {user.display_name}", color=COLOR_TEA)
    today = _today_key(0)
    for k in DAY_KEYS:
        items = sched.get(k) or []
        if k == "CN" and not items:
            continue
        val = "\n".join(f"• {x}" for x in items[:15]) if items else "*Nghỉ / chưa có tiết*"
        name = f"**{k}** ({DAY_NAMES[k]})" + (" — Hôm nay" if k == today else "")
        e.add_field(name=name, value=val[:1024], inline=False)
    e.set_footer(text="t!tkb hn (hôm nay) • t!tkb mai • t!tkb T2..T7 • t!tkb up")
    return e


def _format_day_embed(owner_name: str, day_key: str, items: list[str], extra: str = "") -> discord.Embed:
    now = _now_vn()
    if extra == "Hôm nay":
        date_str = now.strftime("%d/%m/%Y")
        title = f"📘 Hôm nay — {day_key} ({DAY_NAMES[day_key]}, {date_str})"
    elif extra == "Ngày mai":
        date_str = (now + datetime.timedelta(days=1)).strftime("%d/%m/%Y")
        title = f"📘 Ngày mai — {day_key} ({DAY_NAMES[day_key]}, {date_str})"
    else:
        title = f"📘 {day_key} — {DAY_NAMES[day_key]}"
    desc = "\n".join(f"• {x}" for x in items) if items else "*Nghỉ / không có tiết học.*"
    e = discord.Embed(title=title, description=desc[:4000], color=COLOR_TEA)
    e.set_footer(text=f"TKB của {owner_name} • Giờ Việt Nam (UTC+7)")
    return e


class TKBCog(commands.Cog, name="TKB"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._daily_task.start()

    def cog_unload(self):
        self._daily_task.cancel()

    def _get_out_channel(self) -> discord.TextChannel | None:
        ch = self.bot.get_channel(OUT_CHANNEL_ID)
        return ch if isinstance(ch, discord.TextChannel) else None

    async def _send_today_announcement(self, force: bool = False) -> bool:
        """Gửi lịch hôm nay sang #thời-khóa-biểu nếu chưa gửi trong ngày."""
        now = _now_vn()
        today_str = now.strftime("%Y-%m-%d")
        state = _load_json(STATE_PATH)
        if not force and state.get("last_sent_date") == today_str:
            return False

        data = _load_json(TKB_PATH)
        if not data:
            return False

        owner_id = str(state.get("active_user_id") or next(iter(data.keys())))
        sched = data.get(owner_id)
        if not sched:
            return False

        out_ch = self._get_out_channel()
        if not out_ch:
            return False

        day_key = _today_key(0)
        items = sched.get(day_key) or []
        owner_name = str(state.get("active_user_name") or "Lớp")
        embed = _format_day_embed(owner_name, day_key, items, "Hôm nay")
        await out_ch.send(content=f"☀️ **Lịch học hôm nay ({DAY_NAMES[day_key]}, {now.strftime('%d/%m/%Y')})**", embed=embed)

        state["last_sent_date"] = today_str
        state["last_sent_at"] = now.isoformat()
        state["last_day_key"] = day_key
        _save_json(STATE_PATH, state)
        return True

    @tasks.loop(minutes=5)
    async def _daily_task(self):
        now = _now_vn()
        if now.hour < NOTIFY_HOUR_VN:
            return
        try:
            await self._send_today_announcement(force=False)
        except Exception as e:
            print(f"[TKB daily_task] {type(e).__name__}: {e}")

    @_daily_task.before_loop
    async def _before_daily(self):
        await self.bot.wait_until_ready()

    async def _process_upload(self, message: discord.Message, img: discord.Attachment | None, raw_text: str):
        status = await message.reply("⏳ Đang đọc và chia thời khóa biểu **T2 → T7**...", mention_author=False)
        sched: dict[str, list[str]] | None = None

        if img:
            img_bytes = await img.read()
            try:
                sched = await _parse_with_gemini(img_bytes, img.content_type or "image/jpeg", raw_text or None)
            except Exception as e:
                return await status.edit(content=f"❌ Lỗi đọc ảnh TKB bằng AI: `{type(e).__name__}: {str(e)[:160]}`")
            if not sched:
                return await status.edit(content="❌ Chưa đọc được ảnh TKB (kiểm tra `GEMINI_API_KEY` trong `.env`).")
        else:
            local = _parse_text_local(raw_text)
            if any(local.values()):
                sched = local
            else:
                try:
                    sched = await _parse_with_gemini(None, None, raw_text)
                except Exception:
                    sched = None
            if not sched or not any(sched.values()):
                return await status.edit(content="❌ Không tách được thứ nào. Thử gửi ảnh TKB hoặc ghi rõ `T2: ...`, `T3: ...`.")

        # Lưu TKB
        data = _load_json(TKB_PATH)
        data[str(message.author.id)] = sched
        _save_json(TKB_PATH, data)

        # Cập nhật state active user & reset cờ nếu muốn báo lại
        now = _now_vn()
        today_str = now.strftime("%Y-%m-%d")
        state = _load_json(STATE_PATH)
        state["active_user_id"] = str(message.author.id)
        state["active_user_name"] = message.author.display_name
        state["updated_at"] = now.isoformat()
        _save_json(STATE_PATH, state)

        week_embed = _format_week_embed(message.author, sched)
        await status.edit(content="✅ Đã lưu TKB và tự chia **T2 → T7**!", embed=week_embed)

        # Tự động gửi sang kênh #thời-khóa-biểu
        out_ch = self._get_out_channel()
        if out_ch:
            await out_ch.send(
                content=f"📌 **Cập nhật Thời Khóa Biểu mới** (từ {message.author.mention})",
                embed=week_embed,
            )
            # Báo luôn lịch hôm nay nếu ngày hôm nay chưa báo (tránh trùng ngày!)
            if state.get("last_sent_date") != today_str:
                await self._send_today_announcement(force=False)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        if message.channel.id != UP_CHANNEL_ID:
            return
        content = (message.content or "").strip()
        # Bỏ qua nếu user đã gõ lệnh t!tkb up (để khỏi chạy 2 lần)
        if content.lower().startswith(("t!tkb", "t!thoikhoabieu")):
            return
        img = next(
            (a for a in message.attachments if (a.content_type or "").startswith("image/")),
            None,
        )
        if img:
            await self._process_upload(message, img, content)

    @commands.group(name="tkb", aliases=["thoikhoabieu"], invoke_without_command=True)
    async def tkb(self, ctx: commands.Context, arg: str | None = None):
        data = _load_json(TKB_PATH)
        sched = data.get(str(ctx.author.id))
        if not sched:
            return await ctx.reply(
                f"Bạn chưa lưu TKB nào. Gửi ảnh TKB vào <#{UP_CHANNEL_ID}> hoặc dùng **`t!tkb up`** nha!",
                mention_author=False,
            )
        if arg:
            a = arg.upper().strip()
            if a in ("HN", "HOMNAY", "TODAY"):
                k = _today_key(0)
                return await ctx.reply(embed=_format_day_embed(ctx.author.display_name, k, sched.get(k, []), "Hôm nay"), mention_author=False)
            if a in ("MAI", "NGAYMAI", "TOMORROW"):
                k = _today_key(1)
                return await ctx.reply(embed=_format_day_embed(ctx.author.display_name, k, sched.get(k, []), "Ngày mai"), mention_author=False)
            if a in DAY_KEYS:
                return await ctx.reply(embed=_format_day_embed(ctx.author.display_name, a, sched.get(a, [])), mention_author=False)
        await ctx.reply(embed=_format_week_embed(ctx.author, sched), mention_author=False)

    @tkb.command(name="up", aliases=["add", "set", "nhap"])
    async def tkb_up(self, ctx: commands.Context, *, raw_text: str = ""):
        img = next(
            (a for a in ctx.message.attachments if (a.content_type or "").startswith("image/")),
            None,
        )
        if not img and not raw_text.strip():
            return await ctx.reply(
                f"Đính kèm **ảnh TKB** (hoặc thả thẳng ảnh vào <#{UP_CHANNEL_ID}>) hay dán chữ theo mẫu `T2: ...` nha!",
                mention_author=False,
            )
        await self._process_upload(ctx.message, img, raw_text)

    @tkb.command(name="guihomnay", aliases=["baohomnay", "push"])
    async def tkb_push_today(self, ctx: commands.Context):
        ok = await self._send_today_announcement(force=True)
        await ctx.reply(
            f"✅ Đã gửi lịch hôm nay sang <#{OUT_CHANNEL_ID}>." if ok else "❌ Chưa có TKB hoặc không tìm thấy kênh đích.",
            mention_author=False,
        )

    @tkb.command(name="xoa", aliases=["clear", "del", "reset"])
    async def tkb_xoa(self, ctx: commands.Context):
        data = _load_json(TKB_PATH)
        if str(ctx.author.id) not in data:
            return await ctx.reply("Bạn chưa có TKB nào để xoá.", mention_author=False)
        del data[str(ctx.author.id)]
        _save_json(TKB_PATH, data)
        await ctx.reply("🗑️ Đã xoá thời khóa biểu của bạn.", mention_author=False)


async def setup(bot: commands.Bot):
    await bot.add_cog(TKBCog(bot))
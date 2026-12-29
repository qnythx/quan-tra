"""
cogs/tkb.py — Quán Trà TKB & Báo Bài (v4 Clean Edition).

Kiến trúc 3 kênh gọn sạch:
1. UP_CHANNEL_ID    = 1586768010973286533  (#up-thời-khóa-biểu)
   -> Thả ảnh TKB vào đây (hoặc gõ `t!tkb up`), AI `gemini-3.5-flash-lite` đọc chữ T2..T7
      và Pillow cắt riêng từng ngày (`json/tkb_crops/T2.png` ... `T7.png`, không chồng mép).
2. WEEK_CHANNEL_ID  = 1586892820072112178  (#thời-khóa-biểu)
   -> CHỈ đăng bản cập nhật TKB đầy đủ (`Cập nhật Thời Khóa Biểu mới`).
      Tự xoá sạch mọi tin cũ (cả user lẫn bot), CHỈ GIỮ 1 tin mới nhất của bot & TỰ GHIM.
3. DAILY_CHANNEL_ID = 1587073742541160488  (#báo-bài)
   -> CHỈ đăng `Báo bài hôm nay` (kèm ảnh cắt riêng đúng ngày hôm đó).
      Tự xoá sạch mọi tin cũ (cả user lẫn bot), CHỈ GIỮ 1 tin mới nhất của bot & TỰ GHIM.

Tự rà soát chống trùng (Dual Check):
- Kiểm tra CẢ `json/tkb_state.json` (`last_sent_date`) LẪN lịch sử thật trên kênh `#báo-bài`.
- Dùng `asyncio.Lock` để không bao giờ gửi trùng khi reload/restart bot.
"""
from __future__ import annotations

import asyncio
import datetime
import io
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

try:
    from PIL import Image
except Exception:
    Image = None

UP_CHANNEL_ID = 1586768010973286533     # #up-thời-khóa-biểu
WEEK_CHANNEL_ID = 1586892820072112178   # #thời-khóa-biểu (cập nhật TKB tuần)
DAILY_CHANNEL_ID = 1587073742541160488  # #báo-bài (lịch học hôm nay)

NOTIFY_HOUR_VN = 17                      # Tự báo bài từ 17:00 chiều giờ VN (UTC+7)
TKB_PATH = "json/tkb_data.json"
STATE_PATH = "json/tkb_state.json"
CROP_DIR = "json/tkb_crops"
DEFAULT_MODEL = "gemini-3.5-flash-lite"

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

_GEMINI_PROMPT = (
    "Đọc thời khóa biểu (TKB) trong ảnh và TRẢ VỀ DUY NHẤT JSON hợp lệ (không markdown, không ```).\n"
    "Cấu trúc bắt buộc:\n"
    "{\n"
    '  "schedule": {"T2": ["..."], "T3": ["..."], "T4": ["..."], "T5": ["..."], "T6": ["..."], "T7": ["..."], "CN": []},\n'
    '  "boxes": {\n'
    '    "PERIODS": [ymin, xmin, ymax, xmax],\n'
    '    "T2": [ymin, xmin, ymax, xmax],\n'
    '    "T3": [ymin, xmin, ymax, xmax],\n'
    '    "T4": [ymin, xmin, ymax, xmax],\n'
    '    "T5": [ymin, xmin, ymax, xmax],\n'
    '    "T6": [ymin, xmin, ymax, xmax],\n'
    '    "T7": [ymin, xmin, ymax, xmax]\n'
    "  }\n"
    "}\n"
    "- Trong `schedule`: mỗi phần tử là 1 tiết/môn giữ gọn (vd 'Tiết 1: Chào cờ'). Ngày nghỉ ghi ['Nghỉ tết'], trống ghi [].\n"
    "- Trong `boxes`: toạ độ chuẩn hoá 0..1000 của từng cột (tính từ dòng tiêu đề T2..T7 đến hết dòng tiết cuối, KHÔNG lấy dòng tên GVCN bên trên).\n"
    "  `PERIODS` là cột nhãn tiết bên trái (S1..C5). Đảm bảo ranh giới các cột KHÔNG chồng lên nhau."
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


def _now_vn() -> datetime.datetime:
    return datetime.datetime.now(VN_TZ)


def _today_key(offset_days: int = 0) -> str:
    return DAY_KEYS[(_now_vn() + datetime.timedelta(days=offset_days)).weekday()]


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
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip(), flags=re.I | re.S).strip()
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
            cur = f"T{m.group(1) or m.group(2)}" if (m.group(1) or m.group(2)) else "CN"
            rest = (m.group(4) or "").strip()
            if rest:
                out[cur].extend([p.strip() for p in re.split(r"\s*[|;,]\s*", rest) if p.strip()])
        elif cur:
            out[cur].append(s.lstrip("-•* "))
    return out


def _get_gemini_key() -> str:
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        val = os.environ.get(name, "").strip()
        if val:
            return val
    return ""


def _valid_box(b: Any) -> tuple[int, int, int, int] | None:
    if not isinstance(b, (list, tuple)) or len(b) != 4:
        return None
    try:
        y1, x1, y2, x2 = (float(v) for v in b)
    except Exception:
        return None
    if x2 <= x1 or y2 <= y1:
        return None
    if max(x1, x2, y1, y2) <= 1.5:
        y1, x1, y2, x2 = y1 * 1000, x1 * 1000, y2 * 1000, x2 * 1000
    return (
        max(0, min(1000, int(y1))),
        max(0, min(1000, int(x1))),
        max(0, min(1000, int(y2))),
        max(0, min(1000, int(x2))),
    )


def _crop_day_images(img_bytes: bytes, boxes: dict[str, Any]) -> list[str]:
    """Cắt ảnh riêng T2..T7 sạch mép, KHÔNG chồng pixel lặp chữ."""
    if not Image or not isinstance(boxes, dict):
        return []
    os.makedirs(CROP_DIR, exist_ok=True)
    for fn in os.listdir(CROP_DIR):
        if fn.endswith(".png"):
            try:
                os.remove(os.path.join(CROP_DIR, fn))
            except OSError:
                pass
    try:
        im = Image.open(io.BytesIO(img_bytes)).convert("RGB")
    except Exception:
        return []

    w, h = im.size
    pbox = _valid_box(boxes.get("PERIODS"))
    saved: list[str] = []
    pad_y = 2

    for dk in ("T2", "T3", "T4", "T5", "T6", "T7"):
        dbox = _valid_box(boxes.get(dk))
        if not dbox:
            continue
        dy1, dx1, dy2, dx2 = dbox
        y1_n = min(dy1, pbox[0]) if pbox else dy1
        y2_n = max(dy2, pbox[2]) if pbox else dy2

        top = max(0, int(y1_n / 1000 * h) - pad_y)
        bot = min(h, int(y2_n / 1000 * h) + pad_y)
        dl = max(0, int(dx1 / 1000 * w))
        dr = min(w, int(dx2 / 1000 * w))
        if dr - dl < 20 or bot - top < 20:
            continue

        day_crop = im.crop((dl, top, dr, bot))

        if pbox:
            pl = max(0, int(pbox[1] / 1000 * w))
            pr = min(dl, int(pbox[3] / 1000 * w))
            if dk == "T2" and abs(dl - pr) <= 18:
                # T2 nằm sát cột PERIODS -> cắt liền 1 khối, không ghép đôi!
                out_img = im.crop((pl, top, dr, bot))
            elif pr - pl >= 16:
                per_crop = im.crop((pl, top, pr, bot))
                canvas = Image.new("RGB", (per_crop.width + day_crop.width, day_crop.height), (255, 255, 255))
                canvas.paste(per_crop, (0, 0))
                canvas.paste(day_crop, (per_crop.width, 0))
                out_img = canvas
            else:
                out_img = day_crop
        else:
            out_img = day_crop

        out_img.save(os.path.join(CROP_DIR, f"{dk}.png"), "PNG")
        saved.append(dk)

    return saved


async def _parse_with_gemini(
    img_bytes: bytes | None, mime: str | None, text: str | None
) -> tuple[dict[str, list[str]] | None, dict[str, Any]]:
    if not genai:
        return None, {}
    key = _get_gemini_key()
    if not key:
        return None, {}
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
    if not parsed:
        return None, {}
    if isinstance(parsed.get("schedule"), dict):
        return _normalize_schedule(parsed["schedule"]), parsed.get("boxes") or {}
    return _normalize_schedule(parsed), parsed.get("boxes") or {}


def _crop_file_for(day_key: str) -> discord.File | None:
    p = os.path.join(CROP_DIR, f"{day_key}.png")
    return discord.File(p, filename=f"{day_key}.png") if os.path.isfile(p) else None


def _format_week_embed(owner_name: str, sched: dict[str, list[str]], cropped: list[str] | None = None) -> discord.Embed:
    e = discord.Embed(title=f"📅 Thời Khóa Biểu — {owner_name}", color=COLOR_TEA)
    today = _today_key(0)
    for k in DAY_KEYS:
        items = sched.get(k) or []
        if k == "CN" and not items:
            continue
        val = "\n".join(f"• {x}" for x in items[:15]) if items else "*Nghỉ / chưa có tiết*"
        name = f"**{k}** ({DAY_NAMES[k]})" + (" — Hôm nay" if k == today else "")
        e.add_field(name=name, value=val[:1024], inline=False)
    foot = f"Cập nhật lúc {_now_vn().strftime('%H:%M %d/%m/%Y')} • Giờ VN"
    if cropped:
        foot = f"Ảnh đã cắt: {', '.join(cropped)} • " + foot
    e.set_footer(text=foot)
    return e


def _format_day_embed(owner_name: str, day_key: str, items: list[str], extra: str = "", has_img: bool = False) -> discord.Embed:
    now = _now_vn()
    if extra == "Hôm nay":
        title = f"📘 Báo bài hôm nay — {day_key} ({DAY_NAMES[day_key]}, {now.strftime('%d/%m/%Y')})"
    elif extra == "Ngày mai":
        date_str = (now + datetime.timedelta(days=1)).strftime("%d/%m/%Y")
        title = f"📘 Báo bài ngày mai — {day_key} ({DAY_NAMES[day_key]}, {date_str})"
    else:
        title = f"📘 {day_key} — {DAY_NAMES[day_key]}"
    desc = "\n".join(f"• {x}" for x in items) if items else "*Nghỉ / không có tiết học.*"
    e = discord.Embed(title=title, description=desc[:4000], color=COLOR_TEA)
    if has_img:
        e.set_image(url=f"attachment://{day_key}.png")
    e.set_footer(text=f"TKB của {owner_name} • Giờ VN ({now.strftime('%H:%M %d/%m/%Y')})")
    return e


class TKBCog(commands.Cog, name="TKB"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._lock = asyncio.Lock()
        self._daily_task.start()

    def cog_unload(self):
        self._daily_task.cancel()

    def _ch(self, cid: int) -> discord.TextChannel | None:
        ch = self.bot.get_channel(cid)
        return ch if isinstance(ch, discord.TextChannel) else None

    async def _clean_channel_keep_latest_bot(self, ch: discord.TextChannel, keep_msg: discord.Message | None = None) -> int:
        """
        Xoá SẠCH mọi tin nhắn (cả người dùng lẫn bot) trong kênh,
        CHỈ GIỮ LẠI đúng 1 tin nhắn mới nhất của bot & TỰ GHIM tin đó.
        """
        if not keep_msg:
            async for m in ch.history(limit=50):
                if m.author.id == self.bot.user.id:
                    keep_msg = m
                    break

        deleted = 0
        async for m in ch.history(limit=200):
            if keep_msg and m.id == keep_msg.id:
                continue
            try:
                await m.delete()
                deleted += 1
            except Exception:
                pass

        if keep_msg:
            try:
                for om in await ch.pins():
                    if om.id != keep_msg.id:
                        try:
                            await om.unpin()
                        except Exception:
                            pass
                if not keep_msg.pinned:
                    await keep_msg.pin()
                    await asyncio.sleep(0.6)
                    async for sm in ch.history(limit=5):
                        if sm.type == discord.MessageType.pins_add:
                            try: await sm.delete()
                            except Exception: pass
            except Exception:
                pass
        return deleted

    async def _find_today_msg_on_discord(self, ch: discord.TextChannel, date_vn: str) -> discord.Message | None:
        """Rà soát lịch sử thật trên kênh #báo-bài xem hôm nay đã có tin báo bài chưa."""
        async for m in ch.history(limit=30):
            if m.author.id != self.bot.user.id:
                continue
            blob = (m.content or "")
            if m.embeds:
                e = m.embeds[0]
                blob += " " + (e.title or "") + " " + (e.footer.text or "")
            if f"Báo bài hôm nay" in blob and date_vn in blob:
                return m
        return None

    async def _send_daily(self, force: bool = False) -> tuple[bool, str]:
        """Gửi `Báo bài hôm nay` sang kênh #báo-bài (có rà soát kép JSON + Discord)."""
        async with self._lock:
            now = _now_vn()
            today_iso = now.strftime("%Y-%m-%d")
            date_vn = (now + datetime.timedelta(days=1)).strftime("%d/%m/%Y")
            state = _load_json(STATE_PATH)
            daily_ch = self._ch(DAILY_CHANNEL_ID)
            if not daily_ch:
                return False, "Không tìm thấy kênh #báo-bài."

            # Rà soát kép: check cả JSON lẫn tin nhắn thật trên Discord
            if not force:
                if state.get("last_sent_date") == today_iso:
                    return False, f"Đã gửi hôm nay rồi ({today_iso})."
                existing = await self._find_today_msg_on_discord(daily_ch, date_vn)
                if existing:
                    state["last_sent_date"] = today_iso
                    state["last_sent_msg_id"] = existing.id
                    state["last_sent_at"] = now.isoformat()
                    _save_json(STATE_PATH, state)
                    await self._clean_channel_keep_latest_bot(daily_ch, existing)
                    return False, f"Phát hiện đã có báo bài {date_vn} trên Discord, đã đồng bộ state."

            data = _load_json(TKB_PATH)
            if not data:
                return False, "Chưa có dữ liệu TKB trong json/tkb_data.json."

            owner_id = str(state.get("active_user_id") or next(iter(data.keys())))
            sched = data.get(owner_id)
            if not sched:
                return False, "Không tìm thấy TKB của user hiện tại."

            day_key = _today_key(1)
            items = sched.get(day_key) or []
            owner_name = str(state.get("active_user_name") or "Lớp")
            f_img = _crop_file_for(day_key)
            embed = _format_day_embed(owner_name, day_key, items, "Ngày mai", has_img=bool(f_img))

            # Gửi tin mới trước, dọn hết tin cũ + ghim tin mới
            kwargs: dict[str, Any] = {
                "content": f"📘 **Báo bài ngày mai — {DAY_NAMES[day_key]} ({date_vn})**",
                "embed": embed,
            }
            if f_img:
                kwargs["file"] = f_img
            sent = await daily_ch.send(**kwargs)

            state["last_sent_date"] = today_iso
            state["last_sent_at"] = now.isoformat()
            state["last_sent_msg_id"] = sent.id
            state["last_day_key"] = day_key
            _save_json(STATE_PATH, state)

            await self._clean_channel_keep_latest_bot(daily_ch, sent)
            return True, f"Đã gửi báo bài {date_vn} (kèm ảnh: {bool(f_img)}) & dọn/ghim kênh."

    @tasks.loop(minutes=5)
    async def _daily_task(self):
        now = _now_vn()
        if now.hour < NOTIFY_HOUR_VN:
            return
        try:
            await self._send_daily(force=False)
        except Exception as e:
            print(f"[TKB daily_task] {type(e).__name__}: {e}")

    @_daily_task.before_loop
    async def _before_daily(self):
        await self.bot.wait_until_ready()
        # Rà soát ngay khi bot vừa online lại
        try:
            if _now_vn().hour >= NOTIFY_HOUR_VN:
                await self._send_daily(force=False)
        except Exception as e:
            print(f"[TKB boot check] {type(e).__name__}: {e}")

    async def _process_upload(self, message: discord.Message, img: discord.Attachment | None, raw_text: str):
        status = await message.reply("⏳ Đang đọc TKB & cắt ảnh từng ngày **T2 → T7**...", mention_author=False)
        sched: dict[str, list[str]] | None = None
        cropped: list[str] = []

        if img:
            img_bytes = await img.read()
            try:
                sched, boxes = await _parse_with_gemini(img_bytes, img.content_type or "image/jpeg", raw_text or None)
            except Exception as e:
                return await status.edit(content=f"❌ Lỗi đọc ảnh TKB: `{type(e).__name__}: {str(e)[:160]}`")
            if not sched:
                return await status.edit(content="❌ Chưa đọc được ảnh TKB (kiểm tra `GEMINI_API_KEY` trong `.env`).")
            if boxes:
                cropped = _crop_day_images(img_bytes, boxes)
        else:
            local = _parse_text_local(raw_text)
            if any(local.values()):
                sched = local
            else:
                try:
                    sched, _ = await _parse_with_gemini(None, None, raw_text)
                except Exception:
                    sched = None
            if not sched or not any(sched.values()):
                return await status.edit(content="❌ Không tách được thứ nào. Thử gửi ảnh TKB hoặc ghi rõ `T2: ...`.")

        data = _load_json(TKB_PATH)
        data[str(message.author.id)] = sched
        _save_json(TKB_PATH, data)

        now = _now_vn()
        state = _load_json(STATE_PATH)
        state["active_user_id"] = str(message.author.id)
        state["active_user_name"] = message.author.display_name
        state["updated_at"] = now.isoformat()
        state["cropped_days"] = cropped
        _save_json(STATE_PATH, state)

        week_embed = _format_week_embed(message.author.display_name, sched, cropped=cropped)
        note = f" (ảnh cắt: **{', '.join(cropped)}**)" if cropped else ""
        await status.edit(content=f"✅ Đã lưu TKB mới{note}! Đang đồng bộ các kênh...", embed=week_embed)

        # 1) Đăng sang #thời-khóa-biểu -> xoá sạch tin cũ + chỉ giữ & ghim 1 tin mới nhất
        week_ch = self._ch(WEEK_CHANNEL_ID)
        if week_ch:
            wm = await week_ch.send(
                content=f"📌 **Cập nhật Thời Khóa Biểu mới** (từ {message.author.mention} • {now.strftime('%d/%m/%Y')})",
                embed=week_embed,
            )
            state["last_week_msg_id"] = wm.id
            _save_json(STATE_PATH, state)
            await self._clean_channel_keep_latest_bot(week_ch, wm)

        # 2) Cập nhật báo bài hôm nay sang #báo-bài (force=True vì vừa up TKB/ảnh cắt mới)
        await self._send_daily(force=True)
        await status.edit(content=f"✅ Hoàn tất! Đã cập nhật <#{WEEK_CHANNEL_ID}> & <#{DAILY_CHANNEL_ID}>{note}.", embed=week_embed)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        if message.channel.id != UP_CHANNEL_ID:
            return
        content = (message.content or "").strip()
        if content.lower().startswith(("t!tkb", "t!thoikhoabieu")):
            return
        img = next((a for a in message.attachments if (a.content_type or "").startswith("image/")), None)
        if img:
            await self._process_upload(message, img, content)

    async def _reply_day(self, ctx: commands.Context, sched: dict[str, list[str]], day_key: str, extra: str = ""):
        f_img = _crop_file_for(day_key)
        e = _format_day_embed(ctx.author.display_name, day_key, sched.get(day_key, []), extra, has_img=bool(f_img))
        if f_img:
            await ctx.reply(embed=e, file=f_img, mention_author=False)
        else:
            await ctx.reply(embed=e, mention_author=False)

    @commands.group(name="tkb", aliases=["thoikhoabieu", "baobai"], invoke_without_command=True)
    async def tkb(self, ctx: commands.Context, arg: str | None = None):
        data = _load_json(TKB_PATH)
        sched = data.get(str(ctx.author.id))
        if not sched:
            return await ctx.reply(f"Chưa có TKB. Thả ảnh TKB vào <#{UP_CHANNEL_ID}> nha!", mention_author=False)
        if arg:
            a = arg.upper().strip()
            if a in ("HN", "HOMNAY", "TODAY"):
                return await self._reply_day(ctx, sched, _today_key(0), "Hôm nay")
            if a in ("MAI", "NGAYMAI", "TOMORROW"):
                return await self._reply_day(ctx, sched, _today_key(1), "Ngày mai")
            if a in DAY_KEYS:
                return await self._reply_day(ctx, sched, a)
        await ctx.reply(embed=_format_week_embed(ctx.author.display_name, sched), mention_author=False)

    @tkb.command(name="up", aliases=["add", "set", "nhap"])
    async def tkb_up(self, ctx: commands.Context, *, raw_text: str = ""):
        img = next((a for a in ctx.message.attachments if (a.content_type or "").startswith("image/")), None)
        if not img and not raw_text.strip():
            return await ctx.reply(f"Đính kèm ảnh TKB (hoặc thả thẳng vào <#{UP_CHANNEL_ID}>).", mention_author=False)
        await self._process_upload(ctx.message, img, raw_text)

    @tkb.command(name="guihomnay", aliases=["baohomnay", "push"])
    async def tkb_push_today(self, ctx: commands.Context):
        ok, info = await self._send_daily(force=True)
        await ctx.reply(f"{'✅' if ok else '❌'} {info}", mention_author=False)

    @tkb.command(name="check", aliases=["status", "rasoat"])
    async def tkb_check(self, ctx: commands.Context):
        now = _now_vn()
        state = _load_json(STATE_PATH)
        crops = sorted(os.listdir(CROP_DIR)) if os.path.isdir(CROP_DIR) else []
        daily_ch = self._ch(DAILY_CHANNEL_ID)
        found = await self._find_today_msg_on_discord(daily_ch, now.strftime("%d/%m/%Y")) if daily_ch else None
        e = discord.Embed(title="🔍 Rà soát TKB & Báo Bài", color=COLOR_TEA)
        e.add_field(name="Giờ hiện tại (VN)", value=now.strftime("%H:%M:%S %d/%m/%Y"), inline=True)
        e.add_field(name="JSON last_sent_date", value=f"`{state.get('last_sent_date') or 'Chưa gửi'}`", inline=True)
        e.add_field(name="Trên kênh #báo-bài", value=f"✅ Đã có (`{found.id}`)" if found else "⏳ Chưa có tin hôm nay", inline=True)
        e.add_field(name="Ảnh cắt sẵn", value=", ".join(crops) if crops else "Không có", inline=False)
        e.add_field(
            name="Kênh đang gắn",
            value=f"• Up: <#{UP_CHANNEL_ID}>\n• TKB tuần: <#{WEEK_CHANNEL_ID}>\n• Báo bài: <#{DAILY_CHANNEL_ID}>",
            inline=False,
        )
        await ctx.reply(embed=e, mention_author=False)

    @tkb.command(name="clean", aliases=["don"])
    @commands.has_permissions(manage_messages=True)
    async def tkb_clean(self, ctx: commands.Context):
        w_ch, d_ch = self._ch(WEEK_CHANNEL_ID), self._ch(DAILY_CHANNEL_ID)
        dw = await self._clean_channel_keep_latest_bot(w_ch) if w_ch else 0
        dd = await self._clean_channel_keep_latest_bot(d_ch) if d_ch else 0
        await ctx.reply(f"🧹 Đã dọn & ghim lại tin mới nhất: `#thời-khóa-biểu` (**-{dw}**), `#báo-bài` (**-{dd}**).", mention_author=False)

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
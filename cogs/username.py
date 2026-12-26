from __future__ import annotations

import asyncio
import io
import json
import os
import re
import sys
import time
from dataclasses import dataclass, field

import aiohttp
import discord
from discord.ext import commands

# username_utils.py có thể nằm cạnh main.py hoặc trong thư mục cogs
_HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (os.path.dirname(_HERE), _HERE):
    if _p not in sys.path:
        sys.path.append(_p)
from username_utils import (  # noqa: E402
    CHARS,
    LETTERS,
    SEMI,
    NameCache,
    expand_pattern,
    is_valid_name,
    parse_names,
    random_names,
)

URL = "https://discord.com/api/v9/unique-username/username-attempt-unauthed"
OWNER_ID = 1278867909229285448

MIN_DELAY = 2.0          # không cho quét nhanh hơn mức này
MAX_FILE_NAMES = 300     # số tên tối đa cho 1 file
MAX_FILE_BYTES = 100_000
MAX_PATTERN_NAMES = 2000


def owner_only():
    async def predicate(ctx):
        return ctx.author.id == OWNER_ID

    return commands.check(predicate)


def progress_bar(done: int, total: int, width: int = 10) -> str:
    ratio = 0 if total <= 0 else min(1.0, done / total)
    filled = int(ratio * width)
    return "▰" * filled + "▱" * (width - filled) + f" {int(ratio * 100)}%"


KIND_LABEL = {"random": "Ngẫu nhiên", "pattern": "Mẫu", "file": "File"}

PRESET_RE = re.compile(r"^([3-5])([cls])$", re.I)
CHARSET_BY_MODE = {"c": CHARS, "l": LETTERS, "s": SEMI}
MODE_LABEL = {"c": "chữ+số+ký tự", "l": "chỉ chữ", "s": "semi (chữ+số)"}

# ---------- Ghi username trống vào chủ đề (topic) kênh tương ứng ----------
TOPIC_CONFIG_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "json", "topic_channels.json")
TOPIC_COOLDOWN = 600  # giây - Discord chỉ cho đổi topic ~2 lần/10 phút/kênh
TOPIC_MAX_NAMES = 20  # giữ topic gọn, dưới giới hạn 1024 ký tự của Discord
TOPIC_RE = re.compile(r"✅ Tên trống: (.*?)(?:\s*—|$)")

# Mặc định theo kênh bạn đã cung cấp, có thể đổi lại bằng lệnh settopicchannel
DEFAULT_TOPIC_CHANNELS = {
    "3c": 1575149507270811739,
    "3s": 1575149599939887197,
    "3l": 1575149659251544146,
    "4c": 1575149715094249546,
    "4s": 1575149765224693930,
    "4l": 1575149825664491620,
    "5c": 1575149825664491620,  # ⚠️ đang trùng ID với 4l, cần kiểm tra lại
    "5s": 1575149928936636447,
    "5l": 1575149981860503743,
}


def fmt_elapsed(seconds: float) -> str:
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def bot_footer_text(bot, author) -> str:
    bot_name = bot.user.name if bot and bot.user else "Quán Trà"
    owner = getattr(author, "display_name", None) or getattr(author, "name", "?")
    return f"{bot_name} • owner: {owner} | {time.strftime('%d/%m/%Y %H:%M')}"


@dataclass
class Job:
    kind: str                 # random | pattern | file
    names: object             # iterable các tên cần check
    total: int
    delay: float
    channel: object
    author: object
    label: "str | None" = None  # tên hiển thị tùy chỉnh cho Mode (VD: "4 ký tự (chỉ chữ)")
    preset_key: "str | None" = None  # VD "4s" - để biết ghi vào kênh topic nào
    started: float = field(default_factory=time.time)
    done: int = 0
    cached_hits: int = 0
    errors: int = 0
    found: list = field(default_factory=list)
    results: list = field(default_factory=list)  # [(tên, True/False/None)]
    notified_until: float = 0.0
    last_update_time: float = field(default_factory=time.time)
    last_update_done: int = 0
    running: asyncio.Event = field(default_factory=asyncio.Event)
    task: "asyncio.Task | None" = None

    def __post_init__(self):
        self.running.set()


class RandomPresetView(discord.ui.View):
    """Menu nút bấm để chọn độ dài + kiểu ký tự trước khi quét ngẫu nhiên."""

    # Mỗi dòng 1 kiểu ký tự: c = chữ+số+ký tự, s = semi (chữ+số), l = chỉ chữ
    PRESETS = [
        (3, "c"), (4, "c"), (5, "c"),
        (3, "s"), (4, "s"), (5, "s"),
        (3, "l"), (4, "l"), (5, "l"),
    ]
    ROW_BY_MODE = {"c": 0, "s": 1, "l": 2}
    STYLE_BY_MODE = {
        "c": "primary",
        "s": "secondary",
        "l": "success",
    }

    def __init__(self, cog: "UsernameCog", ctx, count: int, delay: float):
        super().__init__(timeout=60)
        self.cog = cog
        self.ctx = ctx
        self.count = count
        self.delay = delay
        self.message = None
        for length, mode in self.PRESETS:
            self.add_item(self._make_button(length, mode))

    def _make_button(self, length: int, mode: str) -> discord.ui.Button:
        style = getattr(discord.ButtonStyle, self.STYLE_BY_MODE.get(mode, "primary"))
        button = discord.ui.Button(label=f"{length}{mode}", style=style, row=self.ROW_BY_MODE.get(mode, 0))

        async def callback(interaction: discord.Interaction, length=length, mode=mode):
            if interaction.user.id != self.ctx.author.id:
                return await interaction.response.send_message(
                    "❌ Không phải lượt quét của bạn.", ephemeral=True
                )
            for child in self.children:
                child.disabled = True
            self.stop()
            await interaction.response.edit_message(
                content=f"✅ Đã chọn **{length}{mode}** ({MODE_LABEL.get(mode, mode)}), đang bắt đầu quét...",
                view=self,
            )
            await self.cog._launch_random(self.ctx, length, mode, self.count, self.delay)

        button.callback = callback
        return button

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        if self.message:
            try:
                await self.message.edit(content="⌛ Hết thời gian chọn, gõ lại `findusername` nếu muốn quét.", view=self)
            except discord.HTTPException:
                pass


class UsernameCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.session: aiohttp.ClientSession | None = None
        self.lock = asyncio.Lock()          # chỉ 1 request tại 1 thời điểm
        self.blocked_until = 0.0            # thời điểm (loop time) hết rate limit
        self.last_error = ""                # lý do lỗi gần nhất
        self.cache = NameCache()
        self.job: Job | None = None
        self.topic_channels: dict[str, int] = dict(DEFAULT_TOPIC_CHANNELS)
        self.load_topic_channels()
        self.pending_topic_names: dict[int, list] = {}
        self.last_topic_edit: dict[int, float] = {}
        self.topic_tasks: dict[int, asyncio.Task] = {}
        self.topic_report_channel: dict[int, object] = {}

    def load_topic_channels(self):
        try:
            with open(TOPIC_CONFIG_FILE, "r", encoding="utf-8") as f:
                raw = json.load(f)
            self.topic_channels.update({k: int(v) for k, v in raw.items()})
        except (OSError, ValueError, json.JSONDecodeError):
            pass  # chưa có file tùy chỉnh -> dùng mặc định

    def save_topic_channels(self):
        try:
            with open(TOPIC_CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(self.topic_channels, f, ensure_ascii=False, indent=2)
        except OSError as e:
            print(f"[username] không lưu được topic_channels.json: {e}")

    # ---------- vòng đời ----------
    async def cog_load(self):
        self.session = aiohttp.ClientSession()

    async def cog_unload(self):
        if self.job and self.job.task and not self.job.task.done():
            self.job.task.cancel()
        for task in self.topic_tasks.values():
            if not task.done():
                task.cancel()
        self.cache.save()
        if self.session:
            await self.session.close()

    # ---------- cập nhật chủ đề kênh (có hàng đợi để không bị Discord giới hạn tốc độ) ----------
    def _build_topic(self, old_topic: str, names: list) -> str:
        existing = []
        if old_topic:
            m = TOPIC_RE.search(old_topic)
            if m:
                existing = [n.strip() for n in m.group(1).split(",") if n.strip()]
        combined = list(dict.fromkeys(names + existing))[:TOPIC_MAX_NAMES]
        stamp = time.strftime("%H:%M %d/%m")
        topic = f"✅ Tên trống: {', '.join(combined)} — Cập nhật lúc {stamp}"
        while len(topic) > 1024 and combined:
            combined.pop()
            topic = f"✅ Tên trống: {', '.join(combined)} — Cập nhật lúc {stamp}"
        return topic

    async def _report_topic_error(self, channel_id: int, text: str):
        """Lỗi cập nhật chủ đề kênh không được im lặng nữa: in ra console LẪN báo vào kênh đang quét."""
        print(f"[username] {text}")
        report_to = self.topic_report_channel.get(channel_id)
        if report_to is not None:
            try:
                await report_to.send(f"⚠️ {text}")
            except discord.HTTPException:
                pass

    async def _flush_topic(self, channel_id: int):
        names = self.pending_topic_names.pop(channel_id, [])
        if not names:
            return
        channel = self.bot.get_channel(channel_id)
        if channel is None:
            await self._report_topic_error(
                channel_id,
                f"Không tìm thấy kênh `{channel_id}` để cập nhật chủ đề "
                f"(kiểm tra lại ID bằng `topicchannels`, hoặc bot không ở chung server với kênh đó).",
            )
            return
        new_topic = self._build_topic(channel.topic or "", names)
        try:
            await channel.edit(topic=new_topic)
            self.last_topic_edit[channel_id] = time.time()
        except discord.Forbidden:
            await self._report_topic_error(
                channel_id,
                f"Không sửa được chủ đề kênh {channel.mention if hasattr(channel, 'mention') else channel_id} "
                f"— bot thiếu quyền **Manage Channel** (Quản lý Kênh) ở đó.",
            )
        except discord.HTTPException as e:
            await self._report_topic_error(channel_id, f"Không sửa được chủ đề kênh `{channel_id}`: {e}")

    async def _delayed_flush(self, channel_id: int, wait: float):
        try:
            await asyncio.sleep(wait)
            await self._flush_topic(channel_id)
        finally:
            self.topic_tasks.pop(channel_id, None)

    async def _queue_topic_update(self, preset_key: str, name: str, report_channel=None):
        channel_id = self.topic_channels.get(preset_key)
        if channel_id is None:
            return
        self.pending_topic_names.setdefault(channel_id, []).append(name)
        if report_channel is not None:
            self.topic_report_channel[channel_id] = report_channel

        last = self.last_topic_edit.get(channel_id, 0.0)
        elapsed = time.time() - last
        if elapsed >= TOPIC_COOLDOWN:
            await self._flush_topic(channel_id)
        elif channel_id not in self.topic_tasks:
            wait = TOPIC_COOLDOWN - elapsed
            self.topic_tasks[channel_id] = asyncio.create_task(self._delayed_flush(channel_id, wait))

    async def cog_command_error(self, ctx, error):
        # Cooldown / thiếu tham số / sai tham số đã được main.py xử lý
        if isinstance(error, commands.CheckFailure):
            return await ctx.send("Lỗi: Chỉ Owner mới dùng được lệnh này!")
        if isinstance(
            error,
            (commands.CommandOnCooldown, commands.MissingRequiredArgument, commands.BadArgument),
        ):
            return
        original = getattr(error, "original", error)
        await ctx.send(f"❌ Lỗi trong cog username: `{type(original).__name__}: {original}`")

    # ---------- gọi Discord ----------
    def wait_left(self) -> int:
        return max(0, int(self.blocked_until - asyncio.get_running_loop().time()))

    def wait_ts(self) -> str:
        """Thời gian đếm ngược kiểu Discord (hammertime)."""
        end = int(time.time() + self.wait_left())
        return f"<t:{end}:R> (<t:{end}:T>)"

    async def check_name(self, name: str):
        """True = còn trống, False = đã có người dùng, None = lỗi, "RL" = đang bị rate limit."""
        loop = asyncio.get_running_loop()
        async with self.lock:
            if self.wait_left() > 0:
                return "RL"
            for _ in range(3):
                try:
                    async with self.session.post(
                        URL, json={"username": name}, timeout=aiohttp.ClientTimeout(total=10)
                    ) as r:
                        if r.status == 429:
                            data = await r.json()
                            wait = float(data.get("retry_after", 5))
                            print(f"[username] rate limit {wait}s")
                            if wait > 15:  # chờ lâu -> báo người dùng thay vì treo
                                self.blocked_until = loop.time() + wait
                                return "RL"
                            await asyncio.sleep(wait + 1)
                            continue
                        if r.status != 200:
                            body = (await r.text())[:150].replace("\n", " ")
                            self.last_error = f"HTTP {r.status}: {body}"
                            print(f"[username] {self.last_error}")
                            return None
                        data = await r.json()
                        return not data.get("taken", True)
                except (aiohttp.ClientError, asyncio.TimeoutError) as e:
                    self.last_error = f"{type(e).__name__}: {e}"
                    print(f"[username] loi mang: {self.last_error}")
                    await asyncio.sleep(1)
            return None

    async def query(self, name: str):
        """Check có dùng cache. Trả về (kết quả, lấy_từ_cache)."""
        hit = self.cache.lookup(name)
        if hit is not None:
            return hit, True
        res = await self.check_name(name)
        if isinstance(res, bool):
            self.cache.store(name, res)
        return res, False

    # ---------- lệnh cho mọi người ----------
    @commands.command(name="checkusername", aliases=["check4c", "checkname", "cu"])
    @commands.cooldown(1, 5, commands.BucketType.user)
    async def checkusername(self, ctx, name: str):
        """Kiểm tra 1 username Discord còn trống không"""
        name = name.lower()
        if not is_valid_name(name):
            return await ctx.send(
                "❌ Username chỉ gồm `a-z`, `0-9`, `_`, `.` (2-32 ký tự, không có `..`)."
            )

        msg = await ctx.send(f"⏳ Đang kiểm tra `{name}`...")
        result, cached = await self.query(name)
        if result == "RL":
            return await msg.edit(content=f"⏳ Discord đang giới hạn tốc độ, thử lại {self.wait_ts()}")
        if result is None:
            return await msg.edit(content=f"⚠️ Không kiểm tra được.\nLý do: `{self.last_error or 'không rõ'}`")
        note = " *(từ bộ nhớ đệm)*" if cached else ""
        if result:
            await msg.edit(content=f"✅ `{name}` **còn trống**!{note}")
        else:
            await msg.edit(content=f"❌ `{name}` đã có người dùng.{note}")

    @commands.command(name="checklist")
    @commands.cooldown(1, 30, commands.BucketType.user)
    async def checklist(self, ctx, *names: str):
        """Kiểm tra nhiều username (tối đa 15), cách nhau bằng dấu cách"""
        names = list(dict.fromkeys(n.lower() for n in names))[:15]
        if not names:
            return await ctx.send("Dùng: `checklist abcd efgh ij_k`")

        msg = await ctx.send(f"⏳ Đang kiểm tra {len(names)} username...")
        lines = []
        for n in names:
            if not is_valid_name(n):
                lines.append(f"⚠️ `{n}` — không hợp lệ")
                continue
            res, cached = await self.query(n)
            if res == "RL":
                lines.append(f"⏳ Bị Discord giới hạn tốc độ, thử lại {self.wait_ts()}")
                break
            icon = "✅ còn trống" if res else ("❌ đã có" if res is False else "⚠️ lỗi")
            lines.append(f"`{n}` — {icon}" + (" ♻️" if cached else ""))
            await msg.edit(content="\n".join(lines))
            if not cached:
                await asyncio.sleep(2)
        await msg.edit(content="\n".join(lines))

    # ---------- lệnh Owner: tạo job ----------
    def _job_running(self) -> bool:
        return bool(self.job and self.job.task and not self.job.task.done())

    async def _start_job(self, ctx, kind: str, names, total: int, delay: float, label: str = None, preset_key: str = None):
        if self._job_running():
            await ctx.send("⏳ Đang có 1 lượt quét chạy rồi. Dùng `statususername` để xem hoặc `stopusername` để dừng.")
            return False
        job = Job(kind=kind, names=names, total=total, delay=max(MIN_DELAY, delay),
                  channel=ctx.channel, author=ctx.author, label=label, preset_key=preset_key)
        self.job = job
        job.task = asyncio.create_task(self._run_job(job))
        eta = int(time.time() + total * (job.delay + 0.4))
        await ctx.send(
            f"🔎 Bắt đầu quét **{total}** tên ({label or kind}), mỗi {job.delay:g}s 1 tên.\n"
            f"Dự kiến xong <t:{eta}:R>. Có tên trống mình sẽ báo."
        )
        return True

    @commands.command(name="findusername", aliases=["fu"])
    @owner_only()
    async def findusername(self, ctx, *args: str):
        """(Owner) Quét username ngẫu nhiên. Gõ không kèm gì để chọn độ dài/kiểu ký tự bằng nút bấm.
        VD: findusername 3l 200 3 (3 ký tự, chỉ chữ, 200 tên, 3s/tên) hoặc findusername 500 2 (4 ký tự, mặc định)."""
        rest = list(args)
        length, mode = 4, "c"
        m = PRESET_RE.match(rest[0]) if rest else None
        if m:
            length, mode = int(m.group(1)), m.group(2).lower()
            rest = rest[1:]
        try:
            count = int(rest[0]) if len(rest) >= 1 else 300
            delay = float(rest[1]) if len(rest) >= 2 else 3.0
        except ValueError:
            return await ctx.send("❌ Sai định dạng. VD: `findusername 3l 200 3` hoặc `findusername 500 2`.")

        if not args:
            view = RandomPresetView(self, ctx, count, delay)
            view.message = await ctx.send("🎯 Chọn độ dài + kiểu ký tự muốn quét:", view=view)
            return
        await self._launch_random(ctx, length, mode, count, delay)

    async def _launch_random(self, ctx, length: int, mode: str, count: int, delay: float):
        count = max(1, min(count, 1000))
        charset = CHARSET_BY_MODE.get(mode, CHARS)
        label = f"{length} ký tự ({MODE_LABEL.get(mode, 'chữ+số')})"
        names = random_names(count, length, charset)
        preset_key = f"{length}{mode}"
        await self._start_job(ctx, "random", names, count, delay, label=label, preset_key=preset_key)

    @commands.command(name="findpattern", aliases=["fp"])
    @owner_only()
    async def findpattern(self, ctx, pattern: str, delay: float = 3.0):
        """(Owner) Quét theo mẫu, `?` = 1 ký tự bất kỳ. VD: findpattern a??b"""
        if "?" not in pattern:
            return await ctx.send("❌ Mẫu cần ít nhất 1 dấu `?`. VD: `findpattern a??b`")
        try:
            names = expand_pattern(pattern, MAX_PATTERN_NAMES)
        except ValueError:
            return await ctx.send("❌ Mẫu chỉ gồm `a-z`, `0-9`, `_`, `.` và `?` (2-32 ký tự).")
        if not names:
            return await ctx.send("❌ Mẫu này không tạo ra được tên hợp lệ nào.")
        await self._start_job(ctx, "pattern", names, len(names), delay)

    @commands.command(name="checkfile", aliases=["ckf"])
    @owner_only()
    async def checkfile(self, ctx, delay: float = 3.0):
        """(Owner) Đính kèm file .txt chứa danh sách tên để check hàng loạt"""
        if not ctx.message.attachments:
            return await ctx.send(
                "📎 Đính kèm 1 file `.txt` (mỗi dòng 1 tên, hoặc cách nhau bằng dấu cách/phẩy) "
                "cùng lệnh `checkfile`."
            )
        att = ctx.message.attachments[0]
        if not att.filename.lower().endswith(".txt"):
            return await ctx.send("❌ Chỉ nhận file `.txt`.")
        if att.size > MAX_FILE_BYTES:
            return await ctx.send(f"❌ File quá lớn (tối đa {MAX_FILE_BYTES // 1000}KB).")

        text = (await att.read()).decode("utf-8", errors="ignore")
        all_names = parse_names(text)
        valid = [n for n in all_names if is_valid_name(n)]
        invalid = len(all_names) - len(valid)
        names = valid[:MAX_FILE_NAMES]
        if not names:
            return await ctx.send("❌ Không có tên hợp lệ nào trong file.")
        notes = []
        if invalid:
            notes.append(f"bỏ {invalid} tên không hợp lệ")
        if len(valid) > MAX_FILE_NAMES:
            notes.append(f"chỉ lấy {MAX_FILE_NAMES} tên đầu")
        if notes:
            await ctx.send("ℹ️ " + ", ".join(notes).capitalize() + ".")
        await self._start_job(ctx, "file", names, len(names), delay)

    # ---------- điều khiển job ----------
    @commands.command(name="pauseusername")
    @owner_only()
    async def pauseusername(self, ctx):
        """(Owner) Tạm dừng lượt quét"""
        if not self._job_running():
            return await ctx.send("Không có lượt quét nào đang chạy.")
        self.job.running.clear()
        await ctx.send("⏸️ Đã tạm dừng. Dùng `resumeusername` để tiếp tục.")

    @commands.command(name="resumeusername")
    @owner_only()
    async def resumeusername(self, ctx):
        """(Owner) Tiếp tục lượt quét đã tạm dừng"""
        if not self._job_running():
            return await ctx.send("Không có lượt quét nào đang chạy.")
        self.job.running.set()
        await ctx.send("▶️ Tiếp tục quét.")

    @commands.command(name="stopusername")
    @owner_only()
    async def stopusername(self, ctx):
        """(Owner) Dừng lượt quét đang chạy"""
        if not self._job_running():
            return await ctx.send("Không có lượt quét nào đang chạy.")
        self.job.task.cancel()
        await ctx.send("🛑 Đang dừng quét...")

    @commands.command(name="statususername")
    @owner_only()
    async def statususername(self, ctx):
        """(Owner) Xem tiến độ lượt quét và thống kê"""
        embed = discord.Embed(title="🔎 Trạng thái check username", color=discord.Color.blurple())
        job = self.job
        if self._job_running():
            state = "⏸️ Tạm dừng" if not job.running.is_set() else "▶️ Đang chạy"
            remaining = max(0, job.total - job.done)
            eta = int(time.time() + remaining * (job.delay + 0.4))
            embed.add_field(
                name=f"{state} — {job.kind}",
                value=(
                    f"{progress_bar(job.done, job.total)}\n"
                    f"Đã check: **{job.done}/{job.total}**\n"
                    f"Tên trống: **{len(job.found)}** • Lỗi: {job.errors} • Cache: {job.cached_hits}\n"
                    f"Dự kiến xong: <t:{eta}:R>"
                ),
                inline=False,
            )
        else:
            embed.add_field(name="Lượt quét", value="Không có lượt quét nào đang chạy.", inline=False)

        if self.wait_left() > 0:
            embed.add_field(name="⏳ Rate limit", value=f"Hết giới hạn {self.wait_ts()}", inline=False)
        embed.add_field(
            name="📊 Tổng cộng",
            value=(
                f"Đã check: **{self.cache.checked}** lần\n"
                f"Trong cache: **{len(self.cache.cache)}**\n"
                f"Tên trống đã tìm được: **{len(self.cache.found)}**"
            ),
            inline=False,
        )
        await ctx.send(embed=embed)

    @commands.command(name="foundusername")
    @owner_only()
    async def foundusername(self, ctx):
        """(Owner) Xem các username trống đã tìm được (lưu lại)"""
        found = sorted(self.cache.found.items(), key=lambda kv: kv[1], reverse=True)
        if not found:
            return await ctx.send("Chưa tìm được username trống nào.")
        shown = ", ".join(f"`{n}`" for n, _ in found[:30])
        text = f"✅ Đã tìm được **{len(found)}** tên trống (mới nhất trước):\n{shown}"
        if len(found) > 30:
            body = "\n".join(f"{n}\t<{time.strftime('%d/%m/%Y %H:%M', time.localtime(ts))}>" for n, ts in found)
            return await ctx.send(text, file=discord.File(io.BytesIO(body.encode()), filename="found.txt"))
        await ctx.send(text + "\n*Lưu ý: tên có thể đã bị người khác lấy, hãy check lại trước khi đổi.*")

    @commands.command(name="clearcacheusername")
    @owner_only()
    async def clearcacheusername(self, ctx):
        """(Owner) Xóa bộ nhớ đệm kết quả check (giữ lại danh sách tên trống)"""
        n = len(self.cache.cache)
        self.cache.clear_cache()
        await ctx.send(f"🧹 Đã xóa {n} kết quả trong cache.")

    @commands.command(name="settopicchannel")
    @owner_only()
    async def settopicchannel(self, ctx, preset: str, channel_id: int):
        """(Owner) Gán kênh để tự ghi username trống vào chủ đề (topic). VD: settopicchannel 4s 1575149765224693930"""
        m = PRESET_RE.match(preset.strip())
        if not m:
            return await ctx.send("❌ Preset không hợp lệ. VD: `3c`, `4s`, `5l`.")
        key = f"{m.group(1)}{m.group(2).lower()}"
        self.topic_channels[key] = channel_id
        self.save_topic_channels()
        await ctx.send(f"✅ Đã gán **{key}** → kênh `{channel_id}` để tự cập nhật chủ đề khi tìm thấy tên trống.")

    @commands.command(name="topicchannels")
    @owner_only()
    async def topicchannels(self, ctx):
        """(Owner) Xem danh sách kênh đang nhận cập nhật chủ đề theo preset"""
        embed = discord.Embed(title="📋 Kênh Cập Nhật Chủ Đề Theo Preset", color=discord.Color.blurple())
        seen_ids: dict[int, list] = {}
        for key, cid in sorted(self.topic_channels.items()):
            seen_ids.setdefault(cid, []).append(key)
        for cid, keys in seen_ids.items():
            channel = ctx.guild.get_channel(cid) if ctx.guild else None
            value = channel.mention if channel else f"⚠️ Kênh `{cid}` không còn tồn tại"
            flag = " ⚠️ *(trùng ID với preset khác)*" if len(keys) > 1 else ""
            embed.add_field(name=", ".join(keys), value=value + flag, inline=False)
        await ctx.send(embed=embed)

    # ---------- chạy job ----------
    async def _notify_found(self, job: Job, name: str):
        """Báo có username trống, kèm ping chủ lượt quét để không bị bỏ lỡ."""
        embed = discord.Embed(
            title="🎉 Tìm thấy username trống!",
            description=f"```{name}```",
            color=discord.Color.green(),
        )
        embed.add_field(name="📦 Chế độ", value=job.label or KIND_LABEL.get(job.kind, job.kind), inline=True)
        embed.add_field(name="✅ Đã check", value=f"{job.done}/{job.total}", inline=True)
        if job.preset_key and self.topic_channels.get(job.preset_key) is None:
            embed.add_field(
                name="⚠️ Lưu ý",
                value=f"Preset `{job.preset_key}` chưa gán kênh ghi chủ đề (dùng `settopicchannel`).",
                inline=False,
            )
        embed.set_footer(text=bot_footer_text(self.bot, job.author))
        ping = job.author.mention if job.author is not None else ""
        try:
            await job.channel.send(
                content=f"{ping} có tên trống!" if ping else None,
                embed=embed,
                allowed_mentions=discord.AllowedMentions(users=True, everyone=False, roles=False),
            )
        except discord.HTTPException as e:
            print(f"[username] khong gui duoc thong bao tim thay: {e}")

        if job.preset_key:
            await self._queue_topic_update(job.preset_key, name, report_channel=job.channel)

    async def _send_progress(self, job: Job):
        now, elapsed = time.time(), time.time() - job.started
        window_t = now - job.last_update_time
        window_n = job.done - job.last_update_done
        speed = window_n / window_t if window_t > 0 else 0.0
        job.last_update_time, job.last_update_done = now, job.done

        embed = discord.Embed(title="🔎 Đang quét username...", color=discord.Color.blurple())
        embed.add_field(name="📊 Tiến độ", value=f"{progress_bar(job.done, job.total)}\n{job.done}/{job.total}", inline=False)
        embed.add_field(name="⚡ Speed", value=f"{speed:.1f} rq/s", inline=True)
        embed.add_field(name="⏱️ Elapsed", value=fmt_elapsed(elapsed), inline=True)
        embed.add_field(name="🏆 Tên trống", value=str(len(job.found)), inline=True)
        embed.set_footer(text=bot_footer_text(self.bot, job.author))
        try:
            await job.channel.send(embed=embed)
        except discord.HTTPException as e:
            print(f"[username] khong gui duoc tien do: {e}")

    async def _run_job(self, job: Job):
        stopped, reason, consecutive_err = False, "", 0
        try:
            for name in job.names:
                while True:
                    await job.running.wait()  # đứng chờ nếu đang tạm dừng
                    res, cached = await self.query(name)
                    if res == "RL":
                        wait = self.wait_left()
                        if time.time() > job.notified_until:
                            await job.channel.send(f"⏳ Dính rate limit, quét tiếp {self.wait_ts()}")
                            job.notified_until = time.time() + wait
                        await asyncio.sleep(wait + 1)
                        continue
                    break

                job.done += 1
                job.cached_hits += int(cached)
                job.results.append((name, res))

                if res is None:
                    job.errors += 1
                    consecutive_err += 1
                    if consecutive_err >= 5:
                        reason = f"Lỗi liên tiếp, dừng lại. Lý do gần nhất: `{self.last_error or 'không rõ'}`"
                        break
                else:
                    consecutive_err = 0
                    if res:
                        job.found.append(name)
                        await self._notify_found(job, name)

                if job.done % 50 == 0 and job.done < job.total:
                    await self._send_progress(job)
                if not cached:
                    await asyncio.sleep(job.delay)
        except asyncio.CancelledError:
            stopped = True
        except Exception as e:  # noqa: BLE001
            reason = f"Lỗi: `{type(e).__name__}: {e}`"
        finally:
            self.cache.save()
            await self._finish(job, stopped, reason)

    async def _finish(self, job: Job, stopped: bool, reason: str):
        elapsed = time.time() - job.started
        avg_speed = job.done / elapsed if elapsed > 0 else 0.0

        if stopped:
            title, color, desc = "🛑 Check stopped", discord.Color.orange(), "Đã dừng theo yêu cầu."
        elif reason:
            title, color, desc = "⚠️ Check dừng sớm", discord.Color.red(), reason
        else:
            title, color, desc = "🏁 Check finished", discord.Color.green(), "Finished - every name was checked"

        embed = discord.Embed(title=title, description=desc, color=color)
        embed.add_field(name="📦 Mode", value=f"`{job.label or KIND_LABEL.get(job.kind, job.kind)}`", inline=True)
        embed.add_field(name="🏆 Hits", value=f"`{len(job.found)}`", inline=True)
        embed.add_field(name="✅ Checked", value=f"`{job.done:,} / {job.total:,}`".replace(",", "."), inline=True)
        embed.add_field(name="⚡ Avg speed", value=f"`{avg_speed:.0f} rq/s`", inline=True)
        embed.add_field(name="⏱️ Time", value=f"`{fmt_elapsed(elapsed)}`", inline=True)
        embed.add_field(name="♻️ Cache / ⚠️ Lỗi", value=f"`{job.cached_hits}` / `{job.errors}`", inline=True)
        if job.found:
            shown = ", ".join(f"`{n}`" for n in job.found[:20])
            if len(job.found) > 20:
                shown += f" *(+{len(job.found) - 20} nữa, xem `foundusername`)*"
            embed.add_field(name="✅ Tên trống tìm được", value=shown, inline=False)
        embed.set_footer(text=bot_footer_text(self.bot, job.author))

        file = None
        if job.kind == "file" and job.results:
            label = {True: "TRONG", False: "DA CO", None: "LOI"}
            body = "\n".join(f"{n}\t{label[r]}" for n, r in job.results)
            file = discord.File(io.BytesIO(body.encode()), filename="ketqua.txt")
        try:
            if file:
                await job.channel.send(embed=embed, file=file)
            else:
                await job.channel.send(embed=embed)
        except discord.HTTPException as e:
            print(f"[username] không gửi được tổng kết: {e}")

        # Quét dài thì nhắn riêng cho người chạy để khỏi bỏ lỡ, kèm ping nếu vẫn ở server
        if job.total >= 50 and job.author is not None:
            try:
                await job.author.send(embed=embed)
            except Exception:
                pass


async def setup(bot):
    await bot.add_cog(UsernameCog(bot))

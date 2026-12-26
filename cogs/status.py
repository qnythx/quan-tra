from __future__ import annotations

import asyncio
import json
import os
import platform
import re
import secrets
import shutil
import socket
import time
from typing import Optional

import discord
from aiohttp import web
from discord.ext import commands, tasks

try:
    import psutil  # type: ignore
except ImportError:
    psutil = None

OWNER_ID = 1278867909229285448
LOW_BAT_THRESHOLD = 20
CRIT_BAT_THRESHOLD = 10
FULL_BAT_THRESHOLD = 95
ALERT_COOLDOWN = 1800  # 30 phút giữa các lần cảnh báo cùng mức

PHONE_PORT = int(os.getenv("PHONE_BATTERY_PORT", "8765"))
PHONE_DATA_FILE = "json/phone_battery.json"
PHONE_STALE_SECONDS = 1800  # 30 phút không cập nhật thì báo "dữ liệu cũ"
PRESENCE_FILE = "json/bot_presence.json"
DEFAULT_STREAM_URL = "https://www.twitch.tv/discord"
DEFAULT_STREAM_NAME = "Quán Trà • t!help"

_WEBHOOK_MSG_RE = re.compile(
    r"^\s*(?:PIN\s*[:=]\s*)?(\d{1,3}(?:\.\d+)?)\s*(?:%|\s*\|\s*([a-zA-Z0-9]+)(?:\s*\|\s*(\d+(?:\.\d+)?))?)?\s*$",
    re.IGNORECASE,
)

_SCREEN_MSG_RE = re.compile(
    r"^\s*(?:SCREEN|MH|MANHINH)\s*[:=]\s*(ON|OFF|UNLOCK|UNLOCKED|LOCK|LOCKED|BAT|TAT)\s*(?:\|\s*([a-zA-Z0-9_-]+))?\s*$",
    re.IGNORECASE,
)


def _fmt_duration(seconds: float) -> str:
    total = max(0, int(seconds))
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    parts = []
    if days:
        parts.append(f"{days}d")
    if hours or days:
        parts.append(f"{hours}h")
    if minutes or hours or days:
        parts.append(f"{minutes}m")
    parts.append(f"{secs}s")
    return " ".join(parts)


def _fmt_bytes(num: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(num) < 1024.0:
            return f"{num:.1f} {unit}" if unit not in ("B", "KB") else f"{int(num)} {unit}"
        num /= 1024.0
    return f"{num:.1f} PB"


def _make_bar(percent: float, length: int = 10) -> str:
    pct = max(0.0, min(100.0, float(percent)))
    filled = round(pct / 100.0 * length)
    return "█" * filled + "░" * (length - filled)


def _get_local_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "IP_MAY_TINH_BANG"


def _parse_bool(val) -> bool:
    if isinstance(val, bool):
        return val
    return str(val).strip().lower() in ("1", "true", "yes", "on", "charging", "plugged", "ac", "usb", "sac")


def _parse_phone_text(content: str) -> Optional[dict]:
    """Đọc tin nhắn dạng: '15', '15|true', '15|false|34.5', 'PIN:15|false'."""
    m = _WEBHOOK_MSG_RE.match(content or "")
    if not m:
        return None
    pct = max(0, min(100, int(round(float(m.group(1))))))
    is_charging = _parse_bool(m.group(2)) if m.group(2) is not None else False
    temp_val = float(m.group(3)) if m.group(3) is not None else None
    return {
        "percentage": pct,
        "charging": is_charging,
        "temperature": temp_val,
    }


def _parse_screen_text(content: str) -> Optional[dict]:
    """Đọc tin nhắn dạng: 'SCREEN:ON', 'SCREEN:OFF', 'SCREEN:UNLOCK', 'SCREEN:ON|mtb'."""
    m = _SCREEN_MSG_RE.match(content or "")
    if not m:
        return None
    raw_state = m.group(1).upper()
    if raw_state in ("ON", "BAT"):
        state = "ON"
    elif raw_state in ("UNLOCK", "UNLOCKED"):
        state = "UNLOCKED"
    elif raw_state in ("LOCK", "LOCKED"):
        state = "LOCKED"
    else:
        state = "OFF"
    raw_dev = (m.group(2) or "phone").strip().lower()
    device = "tablet" if raw_dev in ("mtb", "tablet", "tab", "ipad") else "phone"
    return {"state": state, "device": device}


_APP_MSG_RE = re.compile(
    r"^\s*(?:APP|DANGMO|USING)\s*[:=]\s*(.+?)\s*(?:\|\s*([a-zA-Z0-9_-]+))?\s*$",
    re.IGNORECASE,
)


def _parse_app_text(content: str) -> Optional[dict]:
    """Đọc tin nhắn dạng: 'APP:YouTube', 'APP:Discord|mtb', 'APP:NONE'."""
    m = _APP_MSG_RE.match(content or "")
    if not m:
        return None
    app_name = m.group(1).strip()[:80]
    if not app_name:
        return None
    raw_dev = (m.group(2) or "phone").strip().lower()
    device = "tablet" if raw_dev in ("mtb", "tablet", "tab", "ipad") else "phone"
    return {"app": app_name, "device": device}


def _read_proc_meminfo() -> Optional[dict]:
    try:
        if not os.path.exists("/proc/meminfo"):
            return None
        info: dict[str, int] = {}
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                if ":" not in line:
                    continue
                k, v = line.split(":", 1)
                parts = v.strip().split()
                if parts and parts[0].isdigit():
                    info[k] = int(parts[0]) * 1024
        total = info.get("MemTotal", 0)
        if total <= 0:
            return None
        avail = info.get("MemAvailable", info.get("MemFree", 0))
        used = max(0, total - avail)
        return {
            "total": total,
            "used": used,
            "percent": used / total * 100.0,
        }
    except Exception:
        return None


def _read_proc_uptime() -> Optional[float]:
    try:
        if not os.path.exists("/proc/uptime"):
            return None
        with open("/proc/uptime", "r", encoding="utf-8") as f:
            first = f.read().strip().split()[0]
        return float(first)
    except Exception:
        return None


def _read_sysfs_battery() -> Optional[dict]:
    base_dir = "/sys/class/power_supply"
    try:
        if not os.path.isdir(base_dir):
            return None
        entries = os.listdir(base_dir)
    except Exception:
        return None

    for entry in entries:
        p = os.path.join(base_dir, entry)
        cap_file = os.path.join(p, "capacity")
        try:
            if not os.path.isfile(cap_file):
                continue
            with open(cap_file, "r", encoding="utf-8") as f:
                pct = int(f.read().strip())
            status = "UNKNOWN"
            st_file = os.path.join(p, "status")
            if os.path.isfile(st_file):
                with open(st_file, "r", encoding="utf-8") as f:
                    status = f.read().strip().upper()
            temp_c = None
            t_file = os.path.join(p, "temp")
            if os.path.isfile(t_file):
                with open(t_file, "r", encoding="utf-8") as f:
                    raw_t = float(f.read().strip())
                    temp_c = raw_t / 10.0 if raw_t > 100 else raw_t
            return {
                "percentage": pct,
                "status": status,
                "plugged": "CHARGING" if status == "CHARGING" else "UNPLUGGED",
                "temperature": temp_c,
                "health": None,
                "source": "sysfs",
            }
        except Exception:
            continue
    return None


async def _get_battery_info() -> Optional[dict]:
    # 1. Ưu tiên Termux API (chính xác nhất trên Android / máy tính bảng)
    try:
        if shutil.which("termux-battery-status"):
            proc = await asyncio.create_subprocess_exec(
                "termux-battery-status",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=5.0)
            except asyncio.TimeoutError:
                proc.kill()
                stdout = b""
            if proc.returncode == 0 and stdout:
                data = json.loads(stdout.decode("utf-8", errors="ignore"))
                if isinstance(data, dict) and "percentage" in data:
                    data["source"] = "termux"
                    return data
    except Exception:
        pass

    # 2. Fallback: psutil (nếu máy hỗ trợ)
    if psutil is not None and hasattr(psutil, "sensors_battery"):
        try:
            b = psutil.sensors_battery()
            if b is not None:
                return {
                    "percentage": int(round(b.percent)),
                    "status": "CHARGING" if b.power_plugged else "DISCHARGING",
                    "plugged": "PLUGGED_AC" if b.power_plugged else "UNPLUGGED",
                    "temperature": None,
                    "health": None,
                    "source": "psutil",
                }
        except Exception:
            pass

    # 3. Fallback: Linux/Android sysfs (bắt luôn PermissionError)
    return _read_sysfs_battery()


class StatusRefreshView(discord.ui.View):
    def __init__(self, cog: "StatusCog"):
        super().__init__(timeout=300)
        self.cog = cog

    @discord.ui.button(label="Làm mới", style=discord.ButtonStyle.primary, emoji="🔄")
    async def btn_refresh(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer()
        try:
            embed = await self.cog.build_status_embed()
            await interaction.edit_original_response(embed=embed, view=self)
        except Exception as e:
            await interaction.followup.send(f"❌ Lỗi làm mới trạng thái: `{type(e).__name__}: {e}`", ephemeral=True)


class BatteryRefreshView(discord.ui.View):
    def __init__(self, cog: "StatusCog"):
        super().__init__(timeout=300)
        self.cog = cog

    @discord.ui.button(label="Làm mới pin", style=discord.ButtonStyle.success, emoji="🔄")
    async def btn_refresh(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer()
        try:
            embed = await self.cog.build_battery_embed()
            await interaction.edit_original_response(embed=embed, view=self)
        except Exception as e:
            await interaction.followup.send(f"❌ Lỗi làm mới pin: `{type(e).__name__}: {e}`", ephemeral=True)


class PhoneBatteryRefreshView(discord.ui.View):
    def __init__(self, cog: "StatusCog"):
        super().__init__(timeout=300)
        self.cog = cog

    @discord.ui.button(label="Làm mới pin ĐT", style=discord.ButtonStyle.success, emoji="🔄")
    async def btn_refresh(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer()
        try:
            embed = self.cog.build_phone_battery_embed()
            await interaction.edit_original_response(embed=embed, view=self)
        except Exception as e:
            await interaction.followup.send(f"❌ Lỗi làm mới pin điện thoại: `{type(e).__name__}: {e}`", ephemeral=True)


class ScreenRefreshView(discord.ui.View):
    def __init__(self, cog: "StatusCog"):
        super().__init__(timeout=300)
        self.cog = cog

    @discord.ui.button(label="Làm mới", style=discord.ButtonStyle.primary, emoji="🔄")
    async def btn_refresh(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer()
        try:
            embed = self.cog.build_screen_embed()
            await interaction.edit_original_response(embed=embed, view=self)
        except Exception as e:
            await interaction.followup.send(f"❌ Lỗi làm mới màn hình: `{type(e).__name__}: {e}`", ephemeral=True)


class StatusCog(commands.Cog, name="Status"):
    """Theo dõi trạng thái bot (t!status), pin máy tính bảng (t!pin) và pin điện thoại (t!dtpin)."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        if not hasattr(bot, "_start_time"):
            bot._start_time = time.time()
        self.alert_enabled = True
        self._last_alerts: dict[str, float] = {}

        # Lưu trữ token, kênh webhook & dữ liệu pin điện thoại (.json được github_sync bỏ qua hoàn toàn)
        self.phone_token: str = os.getenv("PHONE_BATTERY_TOKEN", "")
        self.webhook_channel_id: Optional[int] = None
        self.phone_data: Optional[dict] = None
        self.screen_data: dict[str, dict] = {}
        self._web_runner: Optional[web.AppRunner] = None
        self._web_error: Optional[str] = None
        self._load_phone_store()
        if not self.phone_token:
            self.phone_token = secrets.token_urlsafe(16)
            self._save_phone_store()

        self.presence_cfg: dict = {
            "mode": "stream",
            "name": DEFAULT_STREAM_NAME,
            "url": DEFAULT_STREAM_URL,
        }
        self._load_presence()
        self.battery_monitor.start()

    def _load_phone_store(self):
        if os.path.exists(PHONE_DATA_FILE):
            try:
                with open(PHONE_DATA_FILE, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                if isinstance(raw, dict):
                    if not self.phone_token and raw.get("token"):
                        self.phone_token = str(raw["token"])
                    ch_id = raw.get("webhook_channel_id")
                    if ch_id:
                        self.webhook_channel_id = int(ch_id)
                    if isinstance(raw.get("latest"), dict):
                        self.phone_data = raw["latest"]
                    if isinstance(raw.get("screen"), dict):
                        self.screen_data = raw["screen"]
            except Exception:
                pass

    def _save_phone_store(self):
        os.makedirs("json", exist_ok=True)
        try:
            if shutil.disk_usage(".").free < 65536:
                return
            payload = {
                "token": self.phone_token,
                "webhook_channel_id": self.webhook_channel_id,
                "latest": self.phone_data,
                "screen": self.screen_data,
            }
            tmp = PHONE_DATA_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2, ensure_ascii=False)
            os.replace(tmp, PHONE_DATA_FILE)
        except Exception:
            pass

    def _update_phone_data(self, pct: int, is_charging: bool, temp_val: Optional[float] = None, name: str = "Điện thoại"):
        self.phone_data = {
            "percentage": max(0, min(100, int(pct))),
            "charging": bool(is_charging),
            "temperature": temp_val,
            "name": (name or "Điện thoại").strip()[:50],
            "updated_at": time.time(),
        }
        self._save_phone_store()

    def _load_presence(self):
        if os.path.exists(PRESENCE_FILE):
            try:
                with open(PRESENCE_FILE, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                if isinstance(raw, dict):
                    self.presence_cfg.update(raw)
            except Exception:
                pass

    def _save_presence(self):
        try:
            if shutil.disk_usage(".").free < 65536:
                return
            tmp = PRESENCE_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.presence_cfg, f, indent=2, ensure_ascii=False)
            os.replace(tmp, PRESENCE_FILE)
        except Exception:
            pass

    async def _apply_presence(self):
        if not self.bot.is_ready():
            return
        mode = str(self.presence_cfg.get("mode", "stream")).lower()
        name = str(self.presence_cfg.get("name") or DEFAULT_STREAM_NAME)[:128]
        url = str(self.presence_cfg.get("url") or DEFAULT_STREAM_URL)
        status = discord.Status.online
        activity = None

        if mode in ("stream", "streaming"):
            if not ("twitch.tv/" in url or "youtube.com/" in url or "youtu.be/" in url):
                url = DEFAULT_STREAM_URL
            activity = discord.Streaming(name=name, url=url)
        elif mode == "playing":
            activity = discord.Game(name=name)
        elif mode == "watching":
            activity = discord.Activity(type=discord.ActivityType.watching, name=name)
        elif mode == "listening":
            activity = discord.Activity(type=discord.ActivityType.listening, name=name)
        elif mode == "idle":
            status = discord.Status.idle
        elif mode == "dnd":
            status = discord.Status.dnd
        elif mode == "invisible":
            status = discord.Status.invisible
        else:
            status = discord.Status.online

        try:
            await self.bot.change_presence(status=status, activity=activity)
        except Exception:
            pass

    @commands.Cog.listener()
    async def on_ready(self):
        await self._apply_presence()

    async def _handle_phone_health(self, request: web.Request) -> web.Response:
        return web.json_response({"ok": True, "service": "quantra-phone-battery"})

    async def _handle_phone_battery(self, request: web.Request) -> web.Response:
        data: dict = dict(request.query)
        if request.method == "POST":
            try:
                if request.content_type and "json" in request.content_type.lower():
                    body = await request.json()
                    if isinstance(body, dict):
                        data.update(body)
                else:
                    form = await request.post()
                    data.update(dict(form))
            except Exception:
                pass

        token = str(data.get("token") or request.headers.get("X-Auth-Token") or "").strip()
        if not token or not secrets.compare_digest(token, self.phone_token):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)

        raw_pct = data.get("level", data.get("percentage", data.get("battery")))
        if raw_pct is None:
            return web.json_response({"ok": False, "error": "missing level"}, status=400)
        try:
            pct = max(0, min(100, int(round(float(raw_pct)))))
        except (TypeError, ValueError):
            return web.json_response({"ok": False, "error": "invalid level"}, status=400)

        is_charging = _parse_bool(data.get("charging", data.get("plugged", False)))
        temp_val = None
        if data.get("temp", data.get("temperature")) not in (None, ""):
            try:
                temp_val = float(data.get("temp", data.get("temperature")))
            except (TypeError, ValueError):
                temp_val = None
        name = str(data.get("name") or "Điện thoại").strip()[:50] or "Điện thoại"

        self._update_phone_data(pct, is_charging, temp_val, name)
        return web.json_response({"ok": True, "percentage": pct, "charging": is_charging})

    async def _start_phone_server(self):
        try:
            app = web.Application()
            app.router.add_get("/health", self._handle_phone_health)
            app.router.add_get("/phone-battery", self._handle_phone_battery)
            app.router.add_post("/phone-battery", self._handle_phone_battery)

            runner = web.AppRunner(app)
            await runner.setup()
            site = web.TCPSite(runner, "0.0.0.0", PHONE_PORT)
            await site.start()
            self._web_runner = runner
            self._web_error = None
        except Exception as e:
            self._web_error = f"{type(e).__name__}: {e}"

    async def cog_load(self):
        await self._start_phone_server()
        if self.bot.is_ready():
            asyncio.create_task(self._apply_presence())

    async def cog_unload(self):
        self.battery_monitor.cancel()
        if self._web_runner is not None:
            try:
                await self._web_runner.cleanup()
            except Exception:
                pass
            self._web_runner = None

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if not self.webhook_channel_id or message.channel.id != self.webhook_channel_id:
            return
        # Chỉ nhận từ Webhook hoặc Owner (bỏ qua chính bot để tránh loop)
        if self.bot.user and message.author.id == self.bot.user.id:
            return
        if message.webhook_id is None and not self._is_owner(message.author.id):
            return

        app_info = _parse_app_text(message.content)
        if app_info:
            raw_app = app_info["app"].strip()
            # Bỏ qua biến MacroDroid chưa được thay thế (ví dụ bấm Test thủ công -> "[app_name]")
            if raw_app.startswith("[") and raw_app.endswith("]"):
                try:
                    await message.delete()
                except discord.HTTPException:
                    pass
                return
            dev = app_info["device"]
            entry = self.screen_data.setdefault(dev, {"state": "ON", "updated_at": time.time()})
            entry["app"] = raw_app
            entry["app_updated_at"] = time.time()
            entry["updated_at"] = time.time()
            if app_info["app"].upper() not in ("NONE", "OFF", "CLOSED"):
                entry["state"] = "ON"
            self._save_phone_store()
            try:
                await message.delete()
            except discord.HTTPException:
                pass
            return

        scr = _parse_screen_text(message.content)
        if scr:
            dev = scr["device"]
            entry = self.screen_data.setdefault(dev, {})
            entry["state"] = scr["state"]
            entry["updated_at"] = time.time()
            if scr["state"] == "OFF":
                entry["app"] = None
            self._save_phone_store()
            try:
                await message.delete()
            except discord.HTTPException:
                pass
            return

        parsed = _parse_phone_text(message.content)
        if not parsed:
            return

        self._update_phone_data(
            parsed["percentage"],
            parsed["charging"],
            parsed["temperature"],
        )
        # Xóa tin nhắn webhook cho sạch kênh (nếu bot có quyền)
        try:
            await message.delete()
        except discord.HTTPException:
            pass

    def _is_owner(self, user_id: int) -> bool:
        if user_id == OWNER_ID:
            return True
        if self.bot.owner_id is not None and user_id == self.bot.owner_id:
            return True
        if self.bot.owner_ids is not None and user_id in self.bot.owner_ids:
            return True
        return False

    async def _send_owner_alert(self, text: str):
        owner_id = self.bot.owner_id or OWNER_ID
        user = self.bot.get_user(owner_id)
        if user is None:
            try:
                user = await self.bot.fetch_user(owner_id)
            except discord.HTTPException:
                return
        try:
            await user.send(text)
        except discord.HTTPException:
            pass

    async def _check_alert(self, key_prefix: str, label: str, pct: int, is_charging: bool):
        now = time.time()
        if not is_charging and pct <= CRIT_BAT_THRESHOLD:
            k = f"{key_prefix}_crit"
            if now - self._last_alerts.get(k, 0) >= ALERT_COOLDOWN:
                self._last_alerts[k] = now
                await self._send_owner_alert(
                    f"🚨 **Pin {label} cực yếu: {pct}%!** (không sạc) — Cắm sạc gấp nha!"
                )
        elif not is_charging and pct <= LOW_BAT_THRESHOLD:
            k = f"{key_prefix}_low"
            if now - self._last_alerts.get(k, 0) >= ALERT_COOLDOWN:
                self._last_alerts[k] = now
                await self._send_owner_alert(
                    f"⚠️ **Pin {label} còn thấp: {pct}%** (chưa cắm sạc). Nhớ cắm sạc nhé!"
                )
        elif is_charging and pct >= FULL_BAT_THRESHOLD:
            k = f"{key_prefix}_full"
            if now - self._last_alerts.get(k, 0) >= ALERT_COOLDOWN * 2:
                self._last_alerts[k] = now
                await self._send_owner_alert(
                    f"🔋 **Pin {label} đã gần/đầy: {pct}%** — có thể rút sạc để đỡ chai pin."
                )

    @tasks.loop(minutes=5)
    async def battery_monitor(self):
        if not self.alert_enabled:
            return

        # 1. Pin máy tính bảng (nơi chạy bot)
        bat = await _get_battery_info()
        if bat:
            pct = int(bat.get("percentage", 0))
            st = str(bat.get("status", "")).upper()
            plugged = str(bat.get("plugged", "")).upper()
            is_charging = st in ("CHARGING", "FULL") or "PLUGGED" in plugged
            await self._check_alert("tablet", "máy tính bảng", pct, is_charging)

        # 2. Pin điện thoại (chỉ cảnh báo khi dữ liệu mới trong 30 phút gần nhất)
        if self.phone_data:
            age = time.time() - float(self.phone_data.get("updated_at", 0))
            if age <= PHONE_STALE_SECONDS:
                p_name = self.phone_data.get("name", "điện thoại")
                await self._check_alert(
                    "phone",
                    p_name,
                    int(self.phone_data.get("percentage", 0)),
                    bool(self.phone_data.get("charging", False)),
                )

    @battery_monitor.before_loop
    async def before_battery_monitor(self):
        await self.bot.wait_until_ready()

    async def build_status_embed(self) -> discord.Embed:
        now = time.time()
        start_time = getattr(self.bot, "_start_time", now)
        bot_uptime = _fmt_duration(now - start_time)
        ping_ms = round(self.bot.latency * 1000)

        embed = discord.Embed(
            title="📊 Trạng thái Bot",
            color=discord.Color.blurple(),
            timestamp=discord.utils.utcnow(),
        )

        total_users = sum((g.member_count or 0) for g in self.bot.guilds)
        embed.add_field(
            name="🤖 Bot",
            value=(
                f"• Uptime: **{bot_uptime}** (<t:{int(start_time)}:R>)\n"
                f"• Ping: `{ping_ms} ms`\n"
                f"• Server: `{len(self.bot.guilds)}` • User: `{total_users}`\n"
                f"• Cog: `{len(self.bot.cogs)}` • Lệnh: `{len(self.bot.commands)}`"
            ),
            inline=False,
        )

        ram_info = None
        if psutil is not None:
            try:
                vm = psutil.virtual_memory()
                ram_info = {"total": vm.total, "used": vm.used, "percent": vm.percent}
            except Exception:
                pass
        if ram_info is None:
            ram_info = _read_proc_meminfo()

        if ram_info:
            embed.add_field(
                name="🧠 RAM",
                value=(
                    f"`{_make_bar(ram_info['percent'])}` **{ram_info['percent']:.1f}%**\n"
                    f"`{_fmt_bytes(ram_info['used'])}` / `{_fmt_bytes(ram_info['total'])}`"
                ),
                inline=True,
            )

        try:
            du = shutil.disk_usage(".")
            disk_pct = (du.used / du.total * 100.0) if du.total > 0 else 0.0
            embed.add_field(
                name="💾 Bộ nhớ",
                value=(
                    f"`{_make_bar(disk_pct)}` **{disk_pct:.1f}%**\n"
                    f"`{_fmt_bytes(du.used)}` / `{_fmt_bytes(du.total)}` (trống `{_fmt_bytes(du.free)}`)"
                ),
                inline=True,
            )
        except Exception:
            pass

        sys_lines = []
        if psutil is not None:
            try:
                cpu_pct = await asyncio.to_thread(psutil.cpu_percent, 0.2)
                sys_lines.append(f"• CPU: `{cpu_pct:.1f}%` ({os.cpu_count() or '?'} nhân)")
            except Exception:
                pass
        elif hasattr(os, "getloadavg"):
            try:
                l1, l5, _ = os.getloadavg()
                sys_lines.append(f"• Load CPU: `{l1:.2f} / {l5:.2f}` ({os.cpu_count() or '?'} nhân)")
            except Exception:
                pass

        dev_up = _read_proc_uptime()
        if dev_up is not None:
            sys_lines.append(f"• Máy chạy: `{_fmt_duration(dev_up)}`")

        sys_lines.append(f"• Hệ thống: `{platform.system()} {platform.machine()}`")
        sys_lines.append(f"• Python: `{platform.python_version()}` • discord.py: `{discord.__version__}`")

        embed.add_field(name="🖥️ Hệ thống", value="\n".join(sys_lines), inline=False)
        embed.set_footer(text="Pin máy tính bảng: t!pin • Pin điện thoại: t!dtpin")
        return embed

    async def build_battery_embed(self) -> discord.Embed:
        bat = await _get_battery_info()
        if not bat:
            embed = discord.Embed(
                title="🔋 Pin máy tính bảng",
                description=(
                    "⚠️ Chưa đọc được thông tin pin.\n\n"
                    "Nếu chạy trên Termux (bản GitHub):\n"
                    "1. Cài APK `Termux:API` bản `github-debug`\n"
                    "2. Chạy `pkg update && pkg install termux-api`\n"
                    "3. Test bằng lệnh `termux-battery-status`"
                ),
                color=discord.Color.orange(),
                timestamp=discord.utils.utcnow(),
            )
            embed.set_footer(text=f"Cảnh báo pin qua DM: {'BẬT' if self.alert_enabled else 'TẮT'} • t!statusalert on/off")
            return embed

        pct = int(bat.get("percentage", 0))
        st = str(bat.get("status", "UNKNOWN")).upper()
        plugged = str(bat.get("plugged", "")).upper()
        is_charging = st in ("CHARGING", "FULL") or "PLUGGED" in plugged

        if not is_charging and pct <= CRIT_BAT_THRESHOLD:
            color = discord.Color.red()
        elif not is_charging and pct <= LOW_BAT_THRESHOLD:
            color = discord.Color.orange()
        else:
            color = discord.Color.green()

        st_map = {
            "CHARGING": "Đang sạc ⚡",
            "DISCHARGING": "Đang dùng pin",
            "FULL": "Pin đầy ✅",
            "NOT_CHARGING": "Không sạc",
        }
        st_label = st_map.get(st, st)
        if "USB" in plugged:
            plug_label = "USB"
        elif "AC" in plugged:
            plug_label = "Adapter (ổ cắm)"
        elif "WIRELESS" in plugged:
            plug_label = "Sạc không dây"
        else:
            plug_label = "Chưa cắm sạc"

        embed = discord.Embed(
            title="🔋 Pin máy tính bảng",
            description=f"`{_make_bar(pct, 14)}` **{pct}%**\nTrạng thái: **{st_label}**",
            color=color,
            timestamp=discord.utils.utcnow(),
        )
        embed.add_field(name="🔌 Nguồn điện", value=plug_label, inline=True)

        temp = bat.get("temperature")
        if temp is not None:
            try:
                embed.add_field(name="🌡️ Nhiệt độ", value=f"`{float(temp):.1f}°C`", inline=True)
            except (TypeError, ValueError):
                pass

        health = bat.get("health")
        if health:
            h_map = {
                "GOOD": "Tốt ✅",
                "OVERHEAT": "Quá nhiệt ⚠️",
                "DEAD": "Hỏng ❌",
                "OVER_VOLTAGE": "Quá áp ⚠️",
                "COLD": "Lạnh",
            }
            embed.add_field(name="❤️ Sức khỏe pin", value=h_map.get(str(health).upper(), str(health)), inline=True)

        current = bat.get("current")
        if current is not None:
            try:
                ma = float(current) / 1000.0 if abs(float(current)) > 10000 else float(current)
                embed.add_field(name="⚡ Dòng điện", value=f"`{ma:.0f} mA`", inline=True)
            except (TypeError, ValueError):
                pass

        p_scr = self.screen_data.get("phone")
        if p_scr:
            st_map = {
                "ON": "🟢 Đang BẬT",
                "UNLOCKED": "🔓 Đã MỞ KHÓA",
                "LOCKED": "🔒 Đang KHÓA",
                "OFF": "⚫ Đang TẮT",
            }
            s_label = st_map.get(p_scr.get("state", "OFF"), p_scr.get("state", "?"))
            s_ts = int(p_scr.get("updated_at", 0))
            val = f"{s_label} (<t:{s_ts}:R>)"
            if p_scr.get("app") and str(p_scr.get("app")).upper() not in ("NONE", "OFF", "CLOSED"):
                val += f"\n• Đang mở: **{p_scr['app']}**"
            embed.add_field(name="📺 Màn hình", value=val, inline=False)

        embed.add_field(
            name="🔔 Cảnh báo DM",
            value=(
                f"**{'BẬT' if self.alert_enabled else 'TẮT'}** "
                f"(yếu ≤ `{LOW_BAT_THRESHOLD}%` • nguy kịch ≤ `{CRIT_BAT_THRESHOLD}%` • đầy ≥ `{FULL_BAT_THRESHOLD}%`)"
            ),
            inline=False,
        )
        embed.set_footer(text=f"Nguồn: {bat.get('source', 'unknown')} • Pin điện thoại: t!dtpin • Bot: t!status")
        return embed

    def build_phone_battery_embed(self) -> discord.Embed:
        if not self.phone_data:
            desc = (
                "Chưa nhận được dữ liệu pin từ điện thoại.\n\n"
                "**Khuyên dùng (chạy mọi mạng, cả 4G):**\n"
                "Dùng **`t!dtpinchannel #kênh-riêng`** — bot sẽ tạo Webhook và gửi link + nội dung JSON vào DM để bạn dán vào MacroDroid (**Yêu cầu HTTP → POST**, bản miễn phí!)."
            )
            embed = discord.Embed(
                title="📱 Pin điện thoại",
                description=desc,
                color=discord.Color.orange(),
                timestamp=discord.utils.utcnow(),
            )
            embed.set_footer(text="Pin máy tính bảng: t!pin • Cách LAN: t!phonepinsetup")
            return embed

        pct = int(self.phone_data.get("percentage", 0))
        is_charging = bool(self.phone_data.get("charging", False))
        name = self.phone_data.get("name", "Điện thoại")
        updated_at = float(self.phone_data.get("updated_at", 0))
        age = time.time() - updated_at
        is_stale = age > PHONE_STALE_SECONDS

        if not is_charging and pct <= CRIT_BAT_THRESHOLD:
            color = discord.Color.red()
        elif is_stale or (not is_charging and pct <= LOW_BAT_THRESHOLD):
            color = discord.Color.orange()
        else:
            color = discord.Color.green()

        st_label = "Đang sạc ⚡" if is_charging else "Đang dùng pin"
        embed = discord.Embed(
            title=f"📱 Pin {name}",
            description=f"`{_make_bar(pct, 14)}` **{pct}%**\nTrạng thái: **{st_label}**",
            color=color,
            timestamp=discord.utils.utcnow(),
        )

        temp = self.phone_data.get("temperature")
        if temp is not None:
            try:
                embed.add_field(name="🌡️ Nhiệt độ", value=f"`{float(temp):.1f}°C`", inline=True)
            except (TypeError, ValueError):
                pass

        upd_txt = f"<t:{int(updated_at)}:R>" if updated_at > 0 else "Chưa rõ"
        if is_stale:
            upd_txt += " ⚠️ *(lâu rồi chưa gửi)*"
        embed.add_field(name="🕒 Cập nhật lần cuối", value=upd_txt, inline=True)

        p_scr = self.screen_data.get("phone")
        if p_scr:
            st_map = {
                "ON": "🟢 Đang BẬT",
                "UNLOCKED": "🔓 Đã MỞ KHÓA",
                "LOCKED": "🔒 Đang KHÓA",
                "OFF": "⚫ Đang TẮT",
            }
            s_label = st_map.get(p_scr.get("state", "OFF"), p_scr.get("state", "?"))
            s_ts = int(p_scr.get("updated_at", 0))
            val = f"{s_label} (<t:{s_ts}:R>)" if s_ts > 0 else s_label
            app_name = p_scr.get("app")
            if app_name and str(app_name).upper() not in ("NONE", "OFF", "CLOSED"):
                app_ts = int(p_scr.get("app_updated_at") or s_ts)
                val += f"\n• Đang mở: **{app_name}**" + (f" (<t:{app_ts}:R>)" if app_ts > 0 else "")
            embed.add_field(name="📺 Màn hình", value=val, inline=False)

        embed.add_field(
            name="🔔 Cảnh báo DM",
            value=(
                f"**{'BẬT' if self.alert_enabled else 'TẮT'}** "
                f"(yếu ≤ `{LOW_BAT_THRESHOLD}%` • nguy kịch ≤ `{CRIT_BAT_THRESHOLD}%` • đầy ≥ `{FULL_BAT_THRESHOLD}%`)"
            ),
            inline=False,
        )
        embed.set_footer(text="Pin máy tính bảng: t!pin • Cấu hình Webhook: t!dtpinchannel #kênh")
        return embed

    @commands.hybrid_command(
        name="status",
        aliases=["botstatus", "sysinfo", "uptime"],
    )
    async def status_cmd(self, ctx: commands.Context):
        """Xem uptime, ping bot và tài nguyên hệ thống (RAM, CPU, bộ nhớ)."""
        try:
            embed = await self.build_status_embed()
            await ctx.send(embed=embed, view=StatusRefreshView(self))
        except Exception as e:
            await ctx.send(f"❌ Lỗi lấy trạng thái: `{type(e).__name__}: {e}`")

    @commands.hybrid_command(
        name="pin",
        aliases=["battery", "bat", "tablet", "maytinhbang"],
    )
    async def pin_cmd(self, ctx: commands.Context):
        """Xem pin, trạng thái sạc, nhiệt độ và sức khỏe pin máy tính bảng chạy bot."""
        try:
            embed = await self.build_battery_embed()
            await ctx.send(embed=embed, view=BatteryRefreshView(self))
        except Exception as e:
            await ctx.send(f"❌ Lỗi đọc pin: `{type(e).__name__}: {e}`")

    @commands.hybrid_command(
        name="dtpin",
        aliases=["phonepin", "pinphone", "pindt", "phone"],
    )
    async def phone_pin_cmd(self, ctx: commands.Context):
        """Xem pin điện thoại (gửi qua Webhook Discord hoặc LAN về bot)."""
        embed = self.build_phone_battery_embed()
        await ctx.send(embed=embed, view=PhoneBatteryRefreshView(self))

    @commands.command(name="dtpinchannel", aliases=["pinwebhook", "dtpinwh"])
    async def dtpin_channel(self, ctx: commands.Context, channel: Optional[discord.TextChannel] = None):
        """(Owner) Gán kênh Discord riêng nhận pin điện thoại qua Webhook (chạy mọi mạng, cả 4G)."""
        if not self._is_owner(ctx.author.id):
            return
        if not ctx.guild:
            return await ctx.send("❌ Hãy chạy lệnh này trong 1 server (kênh riêng tư chỉ mình bạn và bot thấy).")
        target = channel or ctx.channel
        if not isinstance(target, discord.TextChannel):
            return await ctx.send("❌ Hãy chọn 1 kênh văn bản.")

        self.webhook_channel_id = target.id
        self._save_phone_store()

        wh_url = None
        if target.guild.me.guild_permissions.manage_webhooks:
            try:
                existing = await target.webhooks()
                for wh in existing:
                    if wh.user and self.bot.user and wh.user.id == self.bot.user.id and "PhoneBattery" in (wh.name or ""):
                        wh_url = wh.url
                        break
                if not wh_url:
                    wh = await target.create_webhook(name="PhoneBattery", reason="Nhận pin điện thoại cho t!dtpin")
                    wh_url = wh.url
            except discord.HTTPException:
                pass

        body_json = '{"content": "[battery]|false"}'
        dm_lines = [
            f"📱 **Cấu hình gửi pin điện thoại qua Discord Webhook** (chạy mọi nơi: Wi-Fi, 4G, 5G!)",
            f"• Kênh nhận dữ liệu: {target.mention} (`{target.id}`)",
        ]
        if wh_url:
            dm_lines.append(f"• Webhook URL (giữ bí mật):\n```\n{wh_url}\n```")
        else:
            dm_lines.append("• Bot thiếu quyền **Quản lý Webhook** — hãy tự tạo 1 Webhook trong phần Cài đặt kênh đó rồi copy URL.")
        dm_lines.append(
            "**Cài đặt trong MacroDroid (MIỄN PHÍ — KHÔNG cần Pro):**\n"
            "1. Chọn hành động **`Yêu cầu HTTP`** *(không phải nút Webhook Pro)*\n"
            "2. Phương thức: **`POST`**\n"
            "3. URL: dán **Webhook URL** ở trên\n"
            "4. Sang tab **`Nội dung`**: chọn loại nội dung **`application/json`**, dán:\n"
            f"```json\n{body_json}\n```\n"
            "*(Đổi `false` thành `true` khi cắm sạc; muốn gửi nhiệt độ thì viết `[battery]|false|34.5`.)*\n"
            "5. Bấm **`✓`** → **Lưu** → **Test Action** → gõ **`t!dtpin`**!"
        )
        try:
            await ctx.author.send("\n".join(dm_lines))
            await ctx.send(f"✅ Đã gán {target.mention} nhận pin điện thoại! Link Webhook & hướng dẫn đã gửi vào **DM** của bạn.")
        except discord.HTTPException:
            await ctx.send(f"✅ Đã gán {target.mention}, nhưng không gửi được DM — hãy bật cho phép nhận DM từ server.")

    @commands.command(name="phonepinsetup", aliases=["dtpinsetup", "setupdtpin"])
    async def phone_pin_setup(self, ctx: commands.Context, action: Optional[str] = None):
        """(Owner) Nhận link & token kết nối pin điện thoại qua LAN. Dùng 'reset' để đổi token mới."""
        if not self._is_owner(ctx.author.id):
            return

        if action and action.lower() == "reset":
            self.phone_token = secrets.token_urlsafe(16)
            self._save_phone_store()

        ip = _get_local_ip()
        url_example = (
            f"http://{ip}:{PHONE_PORT}/phone-battery"
            f"?token={self.phone_token}&level=[battery]&charging=false"
        )
        msg = (
            f"📱 **Cấu hình gửi pin qua LAN (cùng Wi-Fi)**\n"
            f"• Cổng đang mở: `{PHONE_PORT}` "
            f"({'🟢 đang chạy' if self._web_runner else f'🔴 lỗi: {self._web_error}'})\n"
            f"• Token bí mật: ||`{self.phone_token}`||\n"
            f"• URL MacroDroid (`GET`):\n```\n{url_example}\n```\n"
            f"💡 Nếu Wi-Fi chặn 2 máy thấy nhau hoặc muốn dùng cả 4G, hãy dùng **`t!dtpinchannel #kênh-riêng`**!"
        )
        try:
            await ctx.author.send(msg)
            if ctx.guild:
                await ctx.send("📩 Đã gửi link & token kết nối pin điện thoại vào **DM** của bạn.")
        except discord.HTTPException:
            await ctx.send("❌ Không gửi được DM cho bạn — hãy bật cho phép nhận tin nhắn từ server.")

    @commands.command(name="statusalert", aliases=["pinalert", "batalert"])
    async def status_alert(self, ctx: commands.Context, mode: Optional[str] = None):
        """(Owner) Bật/tắt cảnh báo pin yếu / pin đầy qua DM (cả máy tính bảng & điện thoại)."""
        if not self._is_owner(ctx.author.id):
            return
        if mode is None:
            self.alert_enabled = not self.alert_enabled
        elif mode.lower() in ("on", "bat", "1", "true", "enable"):
            self.alert_enabled = True
        elif mode.lower() in ("off", "tat", "0", "false", "disable"):
            self.alert_enabled = False
        else:
            return await ctx.send("❌ Dùng: `t!statusalert on` hoặc `t!statusalert off`.")

        state = "BẬT" if self.alert_enabled else "TẮT"
        await ctx.send(
            f"🔔 Đã **{state}** cảnh báo pin qua DM "
            f"(yếu ≤ `{LOW_BAT_THRESHOLD}%`, nguy kịch ≤ `{CRIT_BAT_THRESHOLD}%`, đầy ≥ `{FULL_BAT_THRESHOLD}%`)."
        )


    @commands.command(name="stream", aliases=["setstream", "streaming"])
    async def stream_cmd(self, ctx: commands.Context, *, args: Optional[str] = None):
        """(Owner) Đổi trạng thái bot sang Streaming (chấm tím). VD: t!stream Quán Trà | https://twitch.tv/..."""
        if not self._is_owner(ctx.author.id):
            return
        name = self.presence_cfg.get("name") or DEFAULT_STREAM_NAME
        url = self.presence_cfg.get("url") or DEFAULT_STREAM_URL
        if args:
            if "|" in args:
                left, right = args.split("|", 1)
                name = left.strip() or name
                if right.strip().startswith(("http://", "https://")):
                    url = right.strip()
            else:
                name = args.strip()
        if not ("twitch.tv/" in url or "youtube.com/" in url or "youtu.be/" in url):
            return await ctx.send("❌ Discord chỉ hiện chấm tím Streaming với link `twitch.tv/...` hoặc `youtube.com/...`.")

        self.presence_cfg = {"mode": "stream", "name": name[:128], "url": url}
        self._save_presence()
        await self._apply_presence()
        await ctx.send(f"🟣 Đã đổi trạng thái bot sang **Streaming**: **{name[:128]}** (`{url}`)")

    @commands.command(name="setstatus", aliases=["presence", "setpresence"])
    async def set_status_cmd(self, ctx: commands.Context, mode: str, *, name: Optional[str] = None):
        """(Owner) Đổi trạng thái bot: stream / playing / watching / listening / online / idle / dnd."""
        if not self._is_owner(ctx.author.id):
            return
        m = mode.strip().lower()
        valid = {"stream", "streaming", "playing", "watching", "listening", "online", "idle", "dnd", "invisible"}
        if m not in valid:
            return await ctx.send("❌ Chọn 1 trong: `stream`, `playing`, `watching`, `listening`, `online`, `idle`, `dnd`, `invisible`.")
        self.presence_cfg["mode"] = "stream" if m == "streaming" else m
        if name:
            self.presence_cfg["name"] = name.strip()[:128]
        self._save_presence()
        await self._apply_presence()
        extra = f" — **{self.presence_cfg['name']}**" if self.presence_cfg["mode"] in ("stream", "playing", "watching", "listening") else ""
        await ctx.send(f"✅ Đã đổi trạng thái bot sang **`{self.presence_cfg['mode']}`**{extra}.")


    def build_screen_embed(self) -> discord.Embed:
        embed = discord.Embed(
            title="📺 Trạng thái màn hình",
            color=discord.Color.blurple(),
            timestamp=discord.utils.utcnow(),
        )
        if not self.screen_data:
            embed.description = (
                "Chưa nhận được trạng thái màn hình nào.\n\n"
                "**Cách cài trong MacroDroid (dùng luôn Webhook `#pin-dt` đã tạo!):**\n"
                "• Tạo Macro khi **Màn hình bật** → `Yêu cầu HTTP (POST)` gửi:\n"
                '```json\n{"content": "SCREEN:ON"}\n```\n'
                "• Tạo Macro khi **Màn hình tắt** → `Yêu cầu HTTP (POST)` gửi:\n"
                '```json\n{"content": "SCREEN:OFF"}\n```\n'
                "*(Nếu cài trên **máy tính bảng**, thêm `|mtb`: `SCREEN:ON|mtb` hoặc `SCREEN:OFF|mtb`.)*"
            )
            embed.set_footer(text="Xem pin ĐT: t!dtpin • Pin MTB: t!pin")
            return embed

        st_map = {
            "ON": "🟢 Đang BẬT",
            "UNLOCKED": "🔓 Đã MỞ KHÓA",
            "LOCKED": "🔒 Đang KHÓA",
            "OFF": "⚫ Đang TẮT",
        }
        now = time.time()
        for dev_key, dev_label in (("phone", "📱 Điện thoại"), ("tablet", "📟 Máy tính bảng")):
            info = self.screen_data.get(dev_key)
            if not info:
                continue
            state = info.get("state", "OFF")
            ts = float(info.get("updated_at", now))
            dur = _fmt_duration(now - ts)
            val = f"**{st_map.get(state, state)}**\n• Thay đổi: <t:{int(ts)}:R> (`{dur}` trước)"
            app_name = info.get("app")
            if app_name and str(app_name).upper() not in ("NONE", "OFF", "CLOSED"):
                app_ts = int(info.get("app_updated_at", ts))
                val += f"\n• Đang mở: **{app_name}** (<t:{app_ts}:R>)"
            embed.add_field(
                name=dev_label,
                value=val,
                inline=False,
            )
        embed.set_footer(text="MacroDroid: SCREEN:ON | SCREEN:OFF | APP:[app_name] (thêm |mtb cho MTB)")
        return embed

    @commands.hybrid_command(
        name="manhinh",
        aliases=["screen", "mh", "dtscreen"],
    )
    async def screen_cmd(self, ctx: commands.Context):
        """Xem trạng thái màn hình bật/tắt của điện thoại & máy tính bảng."""
        embed = self.build_screen_embed()
        await ctx.send(embed=embed, view=ScreenRefreshView(self))


async def setup(bot: commands.Bot):
    await bot.add_cog(StatusCog(bot))

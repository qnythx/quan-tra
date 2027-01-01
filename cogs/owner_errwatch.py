"""Gom lỗi lệnh trùng nhau, tự cảnh báo & gợi ý nguyên nhân (chỉ Owner)."""
from __future__ import annotations

import datetime as dt
import json
import time
import traceback
from pathlib import Path

import discord
from discord.ext import commands

OWNER_ID = 1278867909229285448
FALLBACK_ALERT_CH = 1557413451469422612
VN_TZ = dt.timezone(dt.timedelta(hours=7))
JSON_DIR = Path(__file__).resolve().parent.parent / "json"
CFG_PATH = JSON_DIR / "owner_errwatch.json"
SYS_CFG_PATH = JSON_DIR / "owner_sys.json"
DARK = 0x2B2D31
ALERT_COOLDOWN = 600  # 10 phút mỗi nhóm lỗi

IGNORED = (
    commands.CommandNotFound,
    commands.CommandOnCooldown,
    commands.MissingRequiredArgument,
    commands.BadArgument,
    commands.MissingPermissions,
    commands.BotMissingPermissions,
    commands.CheckFailure,
)


def _load_json(path: Path, default: dict) -> dict:
    try:
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                out = dict(default)
                out.update(data)
                return out
    except Exception:
        pass
    return dict(default)


def _save_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _diagnose_error(exc: BaseException) -> str:
    name = type(exc).__name__
    msg = str(exc).lower()
    if isinstance(exc, FileNotFoundError):
        return "Thiếu file hoặc sai đường dẫn (kiểm tra chữ hoa/thường trên Android)."
    if isinstance(exc, json.JSONDecodeError):
        return "File JSON bị lỗi cú pháp hoặc rỗng — kiểm tra lại file trong `json/`."
    if isinstance(exc, KeyError):
        return "Thiếu khoá trong dict/JSON (có thể dữ liệu cũ chưa có trường mới)."
    if isinstance(exc, AttributeError):
        return "Đối tượng là `None` hoặc đổi tên hàm/thuộc tính giữa các cog."
    if isinstance(exc, TypeError):
        return "Sai số lượng hoặc kiểu tham số truyền vào hàm."
    if name == "Forbidden" or "missing permissions" in msg or "403" in msg:
        return "Bot thiếu quyền ở kênh/server đó (Gửi tin, Embed, Quản lý kênh/role)."
    if name == "HTTPException" or "429" in msg:
        return "Lỗi Discord API hoặc bị rate-limit tạm thời."
    if isinstance(exc, (ModuleNotFoundError, ImportError)):
        return "Thiếu thư viện hoặc cog chưa reload cache (`importlib.invalidate_caches()`)."
    return "Chưa phân loại tự động — xem `t!ew tb <tên>` để kiểm tra dòng lỗi."


class OwnerErrWatch(commands.Cog, name="OwnerErrWatch"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.items: dict[str, dict] = {}
        self._last_alert_ts: dict[str, float] = {}
        self.cfg = _load_json(CFG_PATH, {"alert_ch": None, "auto_alert": True})

    async def cog_check(self, ctx: commands.Context) -> bool:
        return ctx.author.id == OWNER_ID or await self.bot.is_owner(ctx.author)

    def _alert_channel_id(self) -> int:
        if self.cfg.get("alert_ch"):
            return int(self.cfg["alert_ch"])
        sys_cfg = _load_json(SYS_CFG_PATH, {})
        if sys_cfg.get("alert_ch"):
            return int(sys_cfg["alert_ch"])
        return FALLBACK_ALERT_CH

    @commands.Cog.listener()
    async def on_command_error(self, ctx: commands.Context, error: commands.CommandError) -> None:
        if isinstance(error, IGNORED):
            return
        orig = getattr(error, "original", error)
        cmd_name = ctx.command.qualified_name if ctx.command else "unknown"
        key = f"{cmd_name}:{type(orig).__name__}"
        tb = "".join(traceback.format_exception(type(orig), orig, orig.__traceback__))[-1400:]
        now_dt = dt.datetime.now(VN_TZ).strftime("%d/%m %H:%M")
        hint = _diagnose_error(orig)
        entry = self.items.get(key)
        if entry:
            entry["count"] += 1
            entry["last"] = now_dt
            entry["msg"] = str(orig)[:200]
            entry["tb"] = tb
            entry["hint"] = hint
        else:
            self.items[key] = {
                "cmd": cmd_name,
                "type": type(orig).__name__,
                "count": 1,
                "last": now_dt,
                "msg": str(orig)[:200],
                "tb": tb,
                "hint": hint,
            }

        # Tự động cảnh báo vào kênh log (cooldown 10 phút/nhóm)
        now = time.time()
        if self.cfg.get("auto_alert", True) and now - self._last_alert_ts.get(key, 0) >= ALERT_COOLDOWN:
            self._last_alert_ts[key] = now
            ch = self.bot.get_channel(self._alert_channel_id())
            if isinstance(ch, discord.TextChannel):
                embed = discord.Embed(
                    title=f"Lỗi lệnh · {key}",
                    description=(
                        f"Lặp: `x{self.items[key]['count']}` · `{str(orig)[:180]}`\n"
                        f"Gợi ý: {hint}"
                    ),
                    color=DARK,
                )
                embed.set_footer(text=f"Dùng: t!ew tb {cmd_name}")
                try:
                    await ch.send(embed=embed)
                except Exception:
                    pass

    @commands.group(name="errwatch", aliases=["ew"], invoke_without_command=True)
    async def errwatch(self, ctx: commands.Context) -> None:
        """(Owner) Xem danh sách lỗi lệnh đã gom nhóm kèm gợi ý nguyên nhân."""
        if not self.items:
            return await ctx.reply("Chưa ghi nhận lỗi code nào từ lúc nạp cog.", mention_author=False)
        ordered = sorted(self.items.items(), key=lambda kv: kv[1]["count"], reverse=True)[:12]
        lines = [
            f"`x{v['count']}` **{k}** · {v['last']}\n  `{v['msg'][:90]}`\n  → {v.get('hint', '')}"
            for k, v in ordered
        ]
        embed = discord.Embed(
            title=f"Lỗi đã gom ({len(self.items)} nhóm)",
            description="\n".join(lines)[:4000],
            color=DARK,
        )
        embed.set_footer(text=f"Tự báo: {'Bật' if self.cfg.get('auto_alert') else 'Tắt'} · t!ew tb <tên> · t!ew alert · t!ew clear")
        await ctx.reply(embed=embed, mention_author=False)

    @errwatch.command(name="tb")
    async def errwatch_tb(self, ctx: commands.Context, *, query: str) -> None:
        """(Owner) Xem traceback gần nhất khớp tên lệnh hoặc lỗi."""
        q = query.lower().strip()
        hit = next(((k, v) for k, v in self.items.items() if q in k.lower()), None)
        if not hit:
            return await ctx.reply(f"Không thấy lỗi khớp `{query}`.", mention_author=False)
        k, v = hit
        await ctx.reply(f"**{k}** (`x{v['count']}`, {v['last']})\nGợi ý: {v.get('hint', '')}\n```py\n{v['tb']}\n```", mention_author=False)

    @errwatch.command(name="alert")
    async def errwatch_alert(self, ctx: commands.Context, state: str | None = None) -> None:
        """(Owner) Đặt kênh nhận cảnh báo lỗi tự động (hoặc truyền on/off)."""
        if state and state.lower() in ("on", "off"):
            self.cfg["auto_alert"] = state.lower() == "on"
            _save_json(CFG_PATH, self.cfg)
            return await ctx.reply(f"Đã {'bật' if self.cfg['auto_alert'] else 'tắt'} tự báo lỗi.", mention_author=False)
        self.cfg["alert_ch"] = ctx.channel.id
        self.cfg["auto_alert"] = True
        _save_json(CFG_PATH, self.cfg)
        await ctx.reply(f"Đã đặt kênh tự báo lỗi: {ctx.channel.mention}", mention_author=False)

    @errwatch.command(name="clear")
    async def errwatch_clear(self, ctx: commands.Context) -> None:
        """(Owner) Xoá bộ nhớ lỗi đã gom."""
        n = len(self.items)
        self.items.clear()
        self._last_alert_ts.clear()
        await ctx.reply(f"Đã xoá {n} nhóm lỗi.", mention_author=False)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(OwnerErrWatch(bot))

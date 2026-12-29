"""
cogs/gh_autobackup.py — Tự backup code lên GitHub mỗi 1 tiếng, bỏ qua file nhạy cảm & ghi log chi tiết.
Config: json/gh_autobackup.json
Dùng chung repo/branch/token trong json/github_config.json.

Lệnh (chỉ Owner):
- t!ghlog #kênh   : chọn kênh nhận log backup
- t!ghauto        : xem trạng thái
- t!ghauto on/off : bật hoặc tắt tự backup mỗi 1 tiếng
- t!ghauto now    : chạy backup ngay và gửi log
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone

import aiohttp
import discord
from discord.ext import commands, tasks

OWNER_ID = 1278867909229285448
GH_CONFIG_FILE = "json/github_config.json"
AUTO_CONFIG_FILE = "json/gh_autobackup.json"
DARK = 0x2B2D31
VN_TZ = timezone(timedelta(hours=7))
MAX_FILE_BYTES = 2 * 1024 * 1024  # 2MB

ALLOW_FILES = {".gitignore", ".env.example"}
SKIP_DIRS = {
    "json", "_trash", "__pycache__", ".git", ".pip_tmp",
    ".audio_cache", "music", "study_files", "node_modules", "venv", ".venv",
}
SKIP_FILES = {
    "github_config.json", "cookies.txt", ".env", ".env.local",
    ".env.production", ".env.backup", "get-pip.py",
}
SKIP_PREFIXES = (
    "cookies", ".env", "mail_", "smtp_", "secret", "token",
    "cred", "auth_", "backup_json", "bottt",
)
SKIP_EXTS = (
    ".json", ".pyc", ".pyo", ".tmp", ".log", ".bak",
    ".pem", ".key", ".p12", ".pfx", ".crt", ".cert",
    ".db", ".sqlite", ".sqlite3", ".zip", ".rar", ".7z", ".tar", ".gz",
)
TEXT_EXTS = (".py", ".html", ".htm", ".css", ".js", ".ts", ".md", ".txt", ".sh", ".yml", ".yaml", ".toml")

_SECRET_PATTERNS = [
    ("Discord token", re.compile(r"\b[MN][A-Za-z\d]{23,28}\.[A-Za-z\d_-]{6}\.[A-Za-z\d_-]{27,}\b")),
    ("GitHub token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9_]{30,}|github_pat_[A-Za-z0-9_]{22,})\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    (
        "Mật khẩu / API key gán cứng",
        re.compile(
            r'(?i)\b(BOT_TOKEN|DISCORD_TOKEN|GEMINI_API_KEY|OPENAI_API_KEY|GITHUB_TOKEN|'
            r'SPOTIFY_CLIENT_SECRET|CLIENT_SECRET|SECRET_KEY|SMTP_PASS(?:WORD)?|'
            r'EMAIL_PASS(?:WORD)?|MAIL_PASS(?:WORD)?|APP_PASS(?:WORD)?)\s*=\s*(["\'])(?!YOUR_|REDACTED)([^"\']{8,})\2'
        ),
    ),
]


def _now_vn() -> datetime:
    return datetime.now(VN_TZ)


def _load_json(path: str, default: dict) -> dict:
    if not os.path.exists(path):
        return dict(default)
    try:
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
            return d if isinstance(d, dict) else dict(default)
    except Exception:
        return dict(default)


def _save_json(path: str, data: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _git_blob_sha(data: bytes) -> str:
    header = f"blob {len(data)}\0".encode("utf-8")
    return hashlib.sha1(header + data).hexdigest()


def _should_skip_path(rel_path: str) -> str | None:
    rel_norm = rel_path.replace("\\", "/")
    parts = rel_norm.split("/")
    base = parts[-1]
    base_low = base.lower()

    if base_low in ALLOW_FILES:
        return None
    for part in parts[:-1]:
        if part.lower() in SKIP_DIRS or part.lower().startswith("backup_json"):
            return f"thư mục bị chặn ({part})"
    if base_low in SKIP_FILES:
        return "file nhạy cảm"
    if any(base_low.startswith(p) for p in SKIP_PREFIXES):
        return "tên file nhạy cảm"
    if any(base_low.endswith(e) for e in SKIP_EXTS):
        return "định dạng bị chặn"
    return None


def _scan_secrets(rel_path: str, data: bytes) -> str | None:
    if not rel_path.lower().endswith(TEXT_EXTS):
        return None
    try:
        txt = data.decode("utf-8", errors="ignore")
    except Exception:
        return None
    for label, pat in _SECRET_PATTERNS:
        if pat.search(txt):
            return label
    return None


def _fmt_list(items: list[str], limit: int = 12) -> str:
    if not items:
        return "Không có"
    shown = [f"`{x}`" for x in items[:limit]]
    more = f" (+{len(items) - limit} file)" if len(items) > limit else ""
    return ", ".join(shown) + more


class GHAutoBackupCog(commands.Cog, name="GHAutoBackup"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.cfg = _load_json(AUTO_CONFIG_FILE, {"enabled": True, "log_channel_id": None, "last_run": None})
        self._running = False
        self._auto_loop.start()

    def cog_unload(self):
        self._auto_loop.cancel()

    def _is_owner(self, ctx: commands.Context) -> bool:
        return ctx.author.id == OWNER_ID or (self.bot.owner_id is not None and ctx.author.id == self.bot.owner_id)

    async def _send_log(self, embed: discord.Embed):
        ch_id = self.cfg.get("log_channel_id")
        if not ch_id:
            return
        ch = self.bot.get_channel(int(ch_id))
        if ch is None:
            try:
                ch = await self.bot.fetch_channel(int(ch_id))
            except Exception:
                return
        try:
            await ch.send(embed=embed)
        except Exception:
            pass

    async def run_backup(self, trigger: str = "Tự động 1h") -> discord.Embed:
        if self._running:
            return discord.Embed(title="GitHub Backup", description="Đang có lượt backup khác chạy rồi.", color=DARK)
        self._running = True
        t0 = time.time()
        started = _now_vn().strftime("%d/%m/%Y %H:%M:%S")

        created: list[str] = []
        updated: list[str] = []
        unchanged = 0
        blocked_secret: list[str] = []
        cleaned_json: list[str] = []
        skipped_rule = 0
        errors: list[str] = []
        scanned = 0

        try:
            gh = _load_json(GH_CONFIG_FILE, {})
            repo = str(gh.get("repo") or "").strip()
            branch = str(gh.get("branch") or "main").strip()
            token = str(gh.get("token") or "").strip()
            if not repo or not token:
                raise RuntimeError("Thiếu repo hoặc token trong json/github_config.json")

            headers = {
                "Authorization": f"token {token}",
                "Accept": "application/vnd.github+json",
            }
            root = os.getcwd()

            async with aiohttp.ClientSession(headers=headers, timeout=aiohttp.ClientTimeout(total=25)) as s:
                # 1) Lấy cây file remote 1 lần duy nhất
                remote_shas: dict[str, str] = {}
                tree_url = f"https://api.github.com/repos/{repo}/git/trees/{branch}?recursive=1"
                async with s.get(tree_url) as r:
                    if r.status == 200:
                        js = await r.json()
                        for node in js.get("tree", []):
                            if node.get("type") == "blob":
                                remote_shas[node["path"]] = node["sha"]
                    elif r.status != 404:
                        errors.append(f"tree HTTP {r.status}")

                cleaned_json = []
                for rp, rsha in list(remote_shas.items()):
                    if rp.lower().endswith(".json"):
                        du = f"https://api.github.com/repos/{repo}/contents/{rp}"
                        async with s.delete(du, json={"message": f"auto-clean: {rp}", "sha": rsha, "branch": branch}) as dr:
                            if dr.status in (200, 204):
                                cleaned_json.append(rp); remote_shas.pop(rp, None)
                            else:
                                errors.append(f"clean {rp} (HTTP {dr.status})")

                # 2) Quét file local
                for dirpath, dirnames, filenames in os.walk(root):
                    # Lọc thư mục sớm cho nhanh
                    dirnames[:] = [
                        d for d in dirnames
                        if d.lower() not in SKIP_DIRS and not d.lower().startswith("backup_json")
                    ]
                    for fn in filenames:
                        full = os.path.join(dirpath, fn)
                        rel = os.path.relpath(full, root).replace("\\", "/")
                        scanned += 1

                        if _should_skip_path(rel):
                            skipped_rule += 1
                            continue

                        try:
                            if os.path.getsize(full) > MAX_FILE_BYTES:
                                skipped_rule += 1
                                continue
                            data = open(full, "rb").read()
                        except Exception as e:
                            errors.append(f"{rel}: {type(e).__name__}")
                            continue

                        secret_hit = _scan_secrets(rel, data)
                        if secret_hit:
                            blocked_secret.append(f"{rel} ({secret_hit})")
                            continue

                        local_sha = _git_blob_sha(data)
                        remote_sha = remote_shas.get(rel)
                        if remote_sha == local_sha:
                            unchanged += 1
                            continue

                        # Upload / cập nhật file khác nhau
                        api_url = f"https://api.github.com/repos/{repo}/contents/{rel}"
                        payload = {
                            "message": f"auto-backup: {'update' if remote_sha else 'add'} {rel}",
                            "branch": branch,
                            "content": base64.b64encode(data).decode("ascii"),
                        }
                        if remote_sha:
                            payload["sha"] = remote_sha
                        async with s.put(api_url, json=payload) as pr:
                            if pr.status in (200, 201):
                                (updated if remote_sha else created).append(rel)
                            else:
                                errors.append(f"{rel} (HTTP {pr.status})")

            self.cfg["last_run"] = _now_vn().isoformat()
            _save_json(AUTO_CONFIG_FILE, self.cfg)
        except Exception as e:
            errors.append(f"{type(e).__name__}: {e}")
        finally:
            self._running = False

        elapsed = time.time() - t0
        lines = [
            f"Nguồn chạy: **{trigger}** · Mất `{elapsed:.1f}s`",
            f"Đã quét: **{scanned}** file · Không đổi: **{unchanged}** · Bỏ qua theo luật: **{skipped_rule}**",
            f"Mới tạo ({len(created)}): {_fmt_list(created)}",
            f"Đã cập nhật ({len(updated)}): {_fmt_list(updated)}",
        ]
        if cleaned_json:
            lines.append(f"Đã xóa .json trên GitHub ({len(cleaned_json)}): {_fmt_list(cleaned_json, 8)}")
        if blocked_secret:
            lines.append(f"Bị chặn nghi chứa secret ({len(blocked_secret)}): {_fmt_list(blocked_secret, 8)}")
        if errors:
            lines.append(f"Lỗi ({len(errors)}): {_fmt_list(errors, 8)}")

        emb = discord.Embed(
            title=f"GitHub Backup · {started}",
            description="\n".join(lines)[:4000],
            color=DARK,
        )
        emb.set_footer(text="Quán Trà · Bỏ qua json, .env, smtp, cookie, token, secret")
        return emb

    @tasks.loop(hours=1)
    async def _auto_loop(self):
        if not self.cfg.get("enabled", True):
            return
        emb = await self.run_backup(trigger="Tự động 1h")
        await self._send_log(emb)

    @_auto_loop.before_loop
    async def _before_auto(self):
        await self.bot.wait_until_ready()

    @commands.command(name="ghlog")
    async def ghlog(self, ctx: commands.Context, channel: discord.TextChannel | None = None):
        if not self._is_owner(ctx):
            return
        target = channel or ctx.channel
        self.cfg["log_channel_id"] = target.id
        _save_json(AUTO_CONFIG_FILE, self.cfg)
        await ctx.reply(f"Sẽ gửi log backup GitHub vào {target.mention}.", mention_author=False)

    @commands.group(name="ghauto", invoke_without_command=True)
    async def ghauto(self, ctx: commands.Context):
        if not self._is_owner(ctx):
            return
        ch_id = self.cfg.get("log_channel_id")
        st = "Bật" if self.cfg.get("enabled", True) else "Tắt"
        last = self.cfg.get("last_run") or "Chưa chạy"
        await ctx.reply(
            f"Auto backup 1h: **{st}** · Kênh log: {f'<#{ch_id}>' if ch_id else 'chưa đặt (`t!ghlog #kênh`)'}\nLần cuối: `{last}`",
            mention_author=False,
        )

    @ghauto.command(name="on")
    async def ghauto_on(self, ctx: commands.Context):
        if not self._is_owner(ctx):
            return
        self.cfg["enabled"] = True
        _save_json(AUTO_CONFIG_FILE, self.cfg)
        await ctx.reply("Đã bật tự backup GitHub mỗi 1 tiếng.", mention_author=False)

    @ghauto.command(name="off")
    async def ghauto_off(self, ctx: commands.Context):
        if not self._is_owner(ctx):
            return
        self.cfg["enabled"] = False
        _save_json(AUTO_CONFIG_FILE, self.cfg)
        await ctx.reply("Đã tắt tự backup GitHub.", mention_author=False)

    @ghauto.command(name="now", aliases=["run", "test"])
    async def ghauto_now(self, ctx: commands.Context):
        if not self._is_owner(ctx):
            return
        wait = await ctx.reply("Đang quét & backup lên GitHub...", mention_author=False)
        emb = await self.run_backup(trigger="Chạy tay")
        if ctx.channel.id!=self.cfg.get('log_channel_id'): await self._send_log(emb)
        await wait.edit(content=None, embed=emb)


async def setup(bot: commands.Bot):
    await bot.add_cog(GHAutoBackupCog(bot))
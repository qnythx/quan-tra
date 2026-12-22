import base64
import datetime
import json
import os
import re
import shutil
import traceback

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands, tasks


GH_CONFIG_FILE = os.path.join("json", "github_config.json")
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Không push file nhạy cảm (JSON, token, SMTP/email, cookie, webhook, mật khẩu...) lên GitHub
ALLOW_FILES = {".gitignore", ".env.example"}

SKIP_FILES = {
    "github_config.json",
    "cookies.txt",
    ".env",
    ".env.local",
    ".env.production",
    ".env.backup",
    "get-pip.py",
}

SKIP_PREFIXES = (
    "cookies",
    ".env",
    ".pip_tmp",
    ".audio_cache",
    "__pycache__",
    "music",
    ".git",
    "mail_",
    "smtp_",
    "secret",
    "token",
    "cred",
    "auth_",
    "study_files",
    "bottt",
)

SKIP_EXTENSIONS = (
    ".json",
    ".pyc",
    ".tmp",
    ".log",
    ".bak",
    ".pem",
    ".key",
    ".p12",
    ".pfx",
    ".crt",
    ".cert",
    ".db",
    ".sqlite",
    ".sqlite3",
    ".zip",
    ".rar",
    ".7z",
    ".tar",
    ".gz",
)

# Các mẫu chuỗi bí mật sẽ tự động che trước khi đẩy lên GitHub (bao gồm cả log lỗi)
_SECRET_ASSIGN_KEYS = (
    r"BOT_TOKEN|DISCORD_TOKEN|GEMINI_API_KEY|OPENAI_API_KEY|GITHUB_TOKEN|"
    r"SPOTIFY_CLIENT_SECRET|CLIENT_SECRET|SECRET_KEY|API_KEY|"
    r"SMTP_PASS(?:WORD)?|EMAIL_PASS(?:WORD)?|MAIL_PASS(?:WORD)?|APP_PASS(?:WORD)?"
)

_REDACT_PATTERNS: list[tuple[re.Pattern, str]] = [
    # Gán biến trong Python: KEY = "value" hoặc KEY = 'value'
    (
        re.compile(rf'(?i)\b({_SECRET_ASSIGN_KEYS})\s*=\s*(["\'])(?!YOUR_|REDACTED)(.+?)\2'),
        r'\1 = \2[REDACTED]\2',
    ),
    # Key-value kiểu JSON/dict: "key": "value"
    (
        re.compile(rf'(?i)"({_SECRET_ASSIGN_KEYS})"\s*:\s*"(?!YOUR_|REDACTED)([^"]+)"'),
        r'"\1": "[REDACTED]"',
    ),
    # Discord Bot Token
    (
        re.compile(r'\b[MN][A-Za-z\d]{23,28}\.[A-Za-z\d_-]{6}\.[A-Za-z\d_-]{27,}\b'),
        "[REDACTED_DISCORD_TOKEN]",
    ),
    # GitHub Token
    (
        re.compile(r'\b(?:gh[pousr]_[A-Za-z0-9_]{30,}|github_pat_[A-Za-z0-9_]{22,})\b'),
        "[REDACTED_GITHUB_TOKEN]",
    ),
    # Google / Gemini API Key
    (
        re.compile(r'\bAIza[0-9A-Za-z_-]{35}\b'),
        "[REDACTED_GOOGLE_API_KEY]",
    ),
    # OpenAI / sk- style API Key
    (
        re.compile(r'\bsk-[A-Za-z0-9_-]{20,}\b'),
        "[REDACTED_API_KEY]",
    ),
    # Discord Webhook URL
    (
        re.compile(r'https://(?:ptb\.|canary\.)?discord(?:app)?\.com/api/webhooks/\d+/[A-Za-z0-9_-]+'),
        "[REDACTED_WEBHOOK_URL]",
    ),
]


def _is_sensitive_name(fname: str) -> bool:
    low = fname.lower()
    if low in ALLOW_FILES:
        return False
    if low in SKIP_FILES:
        return True
    if low.startswith(SKIP_PREFIXES):
        return True
    if low.endswith(SKIP_EXTENSIONS):
        return True
    return False


def _sanitize_text(text: str) -> str:
    for pattern, repl in _REDACT_PATTERNS:
        text = pattern.sub(repl, text)
    return text


class GitHubSyncCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.repo: str = os.getenv("GITHUB_REPO", "")
        self.branch: str = os.getenv("GITHUB_BRANCH", "main")
        self.token: str = os.getenv("GITHUB_TOKEN", "")
        self._http: aiohttp.ClientSession | None = None
        self._load_config()
        self.auto_backup_loop.start()

    async def cog_load(self):
        self._http = aiohttp.ClientSession()

    async def cog_unload(self):
        self.auto_backup_loop.cancel()
        if self._http:
            await self._http.close()

    def _is_owner(self, user_id: int) -> bool:
        if self.bot.owner_id is not None and user_id == self.bot.owner_id:
            return True
        if self.bot.owner_ids is not None and user_id in self.bot.owner_ids:
            return True
        return False

    def _load_config(self):
        if os.path.exists(GH_CONFIG_FILE):
            try:
                with open(GH_CONFIG_FILE, "r", encoding="utf-8") as f:
                    cfg = json.load(f)
                self.repo = cfg.get("repo", self.repo)
                self.branch = cfg.get("branch", self.branch) or "main"
                self.token = cfg.get("token", self.token)
            except Exception as e:
                print(f"[github_sync] loi tai {GH_CONFIG_FILE}: {e}")

    def _save_config(self):
        os.makedirs("json", exist_ok=True)
        try:
            if shutil.disk_usage(".").free < 65536:
                return
            with open(GH_CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump({"repo": self.repo, "branch": self.branch, "token": self.token}, f, indent=2)
        except Exception:
            pass

    def _configured(self) -> bool:
        return bool(self.repo and self.token and "/" in self.repo)

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "QuanTraBot",
        }

    async def _gh_put_file(self, rel_path: str, content_bytes: bytes, message: str):
        if not self._http or not self._configured():
            return False, "Chưa cấu hình GitHub"
        api_url = f"https://api.github.com/repos/{self.repo}/contents/{rel_path}"
        headers = self._headers()
        sha = None
        async with self._http.get(
            api_url,
            params={"ref": self.branch},
            headers=headers,
            timeout=aiohttp.ClientTimeout(total=12),
        ) as r:
            if r.status == 200:
                data = await r.json()
                sha = data.get("sha")
                if data.get("encoding") == "base64":
                    remote_b64 = data.get("content", "").replace("\n", "")
                    local_b64 = base64.b64encode(content_bytes).decode()
                    if remote_b64 == local_b64:
                        return True, "unchanged"

        payload = {
            "message": message,
            "content": base64.b64encode(content_bytes).decode(),
            "branch": self.branch,
        }
        if sha:
            payload["sha"] = sha

        async with self._http.put(
            api_url,
            json=payload,
            headers=headers,
            timeout=aiohttp.ClientTimeout(total=20),
        ) as r:
            if r.status in (200, 201):
                return True, "updated"
            body = await r.text()
            return False, f"HTTP {r.status}: {body[:180]}"

    async def _gh_delete_file(self, rel_path: str, sha: str, message: str):
        if not self._http or not self._configured():
            return False, "Chưa cấu hình GitHub"
        api_url = f"https://api.github.com/repos/{self.repo}/contents/{rel_path}"
        payload = {
            "message": message,
            "sha": sha,
            "branch": self.branch,
        }
        async with self._http.delete(
            api_url,
            json=payload,
            headers=self._headers(),
            timeout=aiohttp.ClientTimeout(total=20),
        ) as r:
            if r.status in (200, 204):
                return True, "deleted"
            body = await r.text()
            return False, f"HTTP {r.status}: {body[:180]}"

    async def delete_all_json_on_github(self) -> tuple[int, int, str, list[str]]:
        if not self._http or not self._configured():
            return 0, 0, "Chưa cấu hình GitHub (`t!ghsetup <owner/repo> <branch> <token>`).", []

        tree_url = f"https://api.github.com/repos/{self.repo}/git/trees/{self.branch}"
        async with self._http.get(
            tree_url,
            params={"recursive": "1"},
            headers=self._headers(),
            timeout=aiohttp.ClientTimeout(total=20),
        ) as r:
            if r.status != 200:
                body = await r.text()
                return 0, 1, f"Không đọc được danh sách file trên GitHub (HTTP {r.status}): {body[:180]}", []
            data = await r.json()

        json_items = [
            item for item in data.get("tree", [])
            if item.get("type") == "blob"
            and item.get("path", "").lower().endswith(".json")
            and item.get("sha")
        ]
        if not json_items:
            return 0, 0, "", []

        ok_cnt = 0
        err_cnt = 0
        last_err = ""
        deleted_paths: list[str] = []
        ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

        for item in json_items:
            rel_path = item["path"]
            sha = item["sha"]
            try:
                ok, info = await self._gh_delete_file(
                    rel_path,
                    sha,
                    f"Remove JSON file: {rel_path} ({ts})",
                )
                if ok:
                    ok_cnt += 1
                    deleted_paths.append(rel_path)
                else:
                    err_cnt += 1
                    last_err = f"{rel_path}: {info}"
            except Exception as e:
                err_cnt += 1
                last_err = f"{rel_path}: {e}"

        return ok_cnt, err_cnt, last_err, deleted_paths

    def _collect_project_files(self) -> tuple[list[tuple[str, str]], int]:
        collected = []
        skipped_cnt = 0
        for root, dirs, files in os.walk(ROOT_DIR):
            dirs[:] = [
                d for d in dirs
                if not d.lower().startswith(SKIP_PREFIXES) and d != ".git"
            ]
            for fname in files:
                if _is_sensitive_name(fname):
                    skipped_cnt += 1
                    continue
                low = fname.lower()
                # Chỉ backup mã nguồn và tài liệu (bỏ qua hoàn toàn .json)
                if not low.endswith((".py", ".txt", ".md")) and low not in ALLOW_FILES:
                    continue
                full = os.path.join(root, fname)
                rel = os.path.relpath(full, ROOT_DIR).replace("\\", "/")
                collected.append((rel, full))
        return collected, skipped_cnt

    async def run_full_backup(self, reason: str = "Auto backup") -> tuple[int, int, int, str]:
        if not self._configured():
            return 0, 0, 0, "Chưa cấu hình GitHub (`t!ghsetup <owner/repo> <branch> <token>`)."
        files, skipped_cnt = self._collect_project_files()
        ok_cnt, err_cnt, last_err = 0, 0, ""
        ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        for rel, full in files:
            try:
                with open(full, "rb") as f:
                    data = f.read()
                if rel.lower().endswith((".py", ".txt", ".md")):
                    text = data.decode("utf-8", errors="ignore")
                    text = _sanitize_text(text)
                    data = text.encode("utf-8")
                ok, info = await self._gh_put_file(rel, data, f"{reason}: {rel} ({ts})")
                if ok:
                    ok_cnt += 1
                else:
                    err_cnt += 1
                    last_err = f"{rel}: {info}"
            except Exception as e:
                err_cnt += 1
                last_err = f"{rel}: {e}"
        return ok_cnt, err_cnt, skipped_cnt, last_err

    @tasks.loop(hours=6)
    async def auto_backup_loop(self):
        if self._configured():
            await self.run_full_backup("Scheduled 6h backup")

    @auto_backup_loop.before_loop
    async def before_auto_backup(self):
        await self.bot.wait_until_ready()

    @commands.Cog.listener()
    async def on_command_error(self, ctx, error):
        if not self._configured():
            return
        # Chỉ ghi các lỗi code thực sự (bỏ qua lỗi nhập thiếu tham số / cooldown)
        ignored = (
            commands.CommandNotFound,
            commands.CommandOnCooldown,
            commands.MissingRequiredArgument,
            commands.BadArgument,
            commands.MissingPermissions,
        )
        if isinstance(error, ignored):
            return

        now = datetime.datetime.now(datetime.timezone.utc)
        date_str = now.strftime("%Y-%m-%d")
        rel_path = f"errors/error_{date_str}.log"
        tb_text = _sanitize_text("".join(traceback.format_exception(type(error), error, error.__traceback__)))
        entry = (
            f"\n[{now.isoformat()}] cmd={getattr(ctx.command, 'name', '?')} "
            f"user={ctx.author} ({ctx.author.id}) guild={getattr(ctx.guild, 'id', 'DM')}\n{tb_text}\n"
        )

        # Lấy nội dung log cũ trên GitHub (nếu có) để nối thêm
        existing = ""
        api_url = f"https://api.github.com/repos/{self.repo}/contents/{rel_path}"
        headers = self._headers()
        try:
            async with self._http.get(
                api_url,
                params={"ref": self.branch},
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=10),
            ) as r:
                if r.status == 200:
                    data = await r.json()
                    if data.get("encoding") == "base64":
                        existing = base64.b64decode(data.get("content", "")).decode("utf-8", errors="ignore")
            new_content = _sanitize_text((existing + entry)[-90000:])
            await self._gh_put_file(rel_path, new_content.encode("utf-8"), f"Log error {getattr(ctx.command, 'name', '')}")
        except Exception:
            pass

    @commands.command(name="ghsetup")
    async def ghsetup(self, ctx, repo: str, branch: str, token: str):
        """(Owner bot) Cấu hình repo GitHub để backup & lưu log lỗi.
        VD: t!ghsetup user/my-bot main ghp_xxx
        """
        if not self._is_owner(ctx.author.id):
            return
        try:
            await ctx.message.delete()
        except Exception:
            pass
        self.repo = repo.strip()
        self.branch = branch.strip()
        self.token = token.strip()
        self._save_config()
        await ctx.send(f"✅ Đã lưu cấu hình GitHub: `{self.repo}` (nhánh `{self.branch}`). Tin nhắn chứa token đã được xóa để bảo mật.")

    @commands.command(name="ghbackup", aliases=["backupgh"])
    async def ghbackup(self, ctx):
        """(Owner bot) Đẩy code an toàn lên GitHub (bỏ qua toàn bộ .json, SMTP, token, cookie)"""
        if not self._is_owner(ctx.author.id):
            return
        msg = await ctx.send("⏳ Đang backup code lên GitHub (bỏ qua toàn bộ `.json`, SMTP, token, cookie)...")
        ok, err, skipped, last_err = await self.run_full_backup("Manual backup")
        if ok == 0 and last_err and "Chưa cấu hình" in last_err:
            return await msg.edit(content=f"❌ {last_err}")
        text = (
            f"✅ Backup GitHub hoàn tất (`{self.repo}`): **{ok}** file thành công, "
            f"**{skipped}** file bỏ qua, **{err}** lỗi."
        )
        if last_err:
            text += f"\nLỗi gần nhất: `{last_err}`"
        await msg.edit(content=text)

    @commands.command(name="ghcleanjson", aliases=["ghdeljson", "ghclean"])
    async def ghcleanjson(self, ctx):
        """(Owner bot) Xóa toàn bộ file .json trên nhánh hiện tại của repo GitHub"""
        if not self._is_owner(ctx.author.id):
            return
        msg = await ctx.send(f"⏳ Đang quét và xóa toàn bộ file `.json` trên `{self.repo}` (`{self.branch}`)...")
        ok, err, last_err, deleted = await self.delete_all_json_on_github()
        if ok == 0 and err == 0 and not last_err:
            return await msg.edit(content=f"✅ Không tìm thấy file `.json` nào trên `{self.repo}` (`{self.branch}`).")
        if ok == 0 and last_err and "Chưa cấu hình" in last_err:
            return await msg.edit(content=f"❌ {last_err}")
        text = f"🗑️ Đã xóa **{ok}** file `.json` khỏi `{self.repo}` (`{self.branch}`), **{err}** lỗi."
        if deleted:
            preview = ", ".join(f"`{p}`" for p in deleted[:15])
            if len(deleted) > 15:
                preview += f" ... (+{len(deleted) - 15})"
            text += f"\nĐã xóa: {preview}"
        if last_err:
            text += f"\nLỗi gần nhất: `{last_err}`"
        await msg.edit(content=text)

    @app_commands.command(name="ghbackup", description="(Bot Owner) Backup safe bot code to GitHub (skips all JSON/SMTP/tokens)")
    async def slash_ghbackup(self, interaction: discord.Interaction):
        if not self._is_owner(interaction.user.id):
            return await interaction.response.send_message("❌ Bot Owner only.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        ok, err, skipped, last_err = await self.run_full_backup("Slash backup")
        text = f"✅ Backup GitHub (`{self.repo}`): **{ok}** ok, **{skipped}** skipped, **{err}** errors."
        if last_err:
            text += f"\nLast error: `{last_err}`"
        await interaction.followup.send(text, ephemeral=True)

    @app_commands.command(name="ghcleanjson", description="(Bot Owner) Delete all .json files from the GitHub repository")
    async def slash_ghcleanjson(self, interaction: discord.Interaction):
        if not self._is_owner(interaction.user.id):
            return await interaction.response.send_message("❌ Bot Owner only.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        ok, err, last_err, _ = await self.delete_all_json_on_github()
        if ok == 0 and err == 0 and not last_err:
            return await interaction.followup.send(f"✅ No `.json` files found on `{self.repo}` (`{self.branch}`).", ephemeral=True)
        text = f"🗑️ Deleted **{ok}** `.json` files from `{self.repo}` (`{self.branch}`), **{err}** errors."
        if last_err:
            text += f"\nLast error: `{last_err}`"
        await interaction.followup.send(text, ephemeral=True)


async def setup(bot):
    await bot.add_cog(GitHubSyncCog(bot))

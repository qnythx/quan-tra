import asyncio
import html as html_lib
import json
import os
import re
import secrets
import shutil
import time
from typing import Optional, Tuple

import discord
from aiohttp import web
from discord.ext import commands, tasks

OWNER_IDS = {1278867909229285448}
PUBLIC_BASE_URL = "https://tailscale-termux.tail34c42f.ts.net"
PREVIEW_DIR = "temp_web"

ALLOWED_EXTS = {
    ".html", ".htm", ".svg", ".css", ".js", ".mjs", ".ts", ".jsx", ".tsx",
    ".json", ".md", ".txt", ".xml", ".py", ".sh", ".yaml", ".yml", ".csv",
}
RENDER_EXTS = {".html", ".htm", ".svg"}
MARKDOWN_EXTS = {".md"}

USER_MAX_BYTES = 1 * 1024 * 1024      # 1 MB
USER_MAX_ACTIVE = 3
USER_TTL_SEC = 3600                   # 1 gio
USER_COOLDOWN_SEC = 30

OWNER_MAX_BYTES = 8 * 1024 * 1024     # 8 MB
OWNER_DEFAULT_TTL_SEC = 86400         # 24 gio

MIME_MAP = {
    ".html": "text/html",
    ".htm": "text/html",
    ".svg": "image/svg+xml",
    ".css": "text/css",
    ".js": "application/javascript",
    ".mjs": "application/javascript",
    ".json": "application/json",
    ".xml": "application/xml",
    ".md": "text/plain",
    ".txt": "text/plain",
    ".py": "text/plain",
    ".sh": "text/plain",
    ".ts": "text/plain",
    ".jsx": "text/plain",
    ".tsx": "text/plain",
    ".yaml": "text/plain",
    ".yml": "text/plain",
    ".csv": "text/plain",
}

_TTL_RE = re.compile(r"^(\d+)([mhd])$", re.IGNORECASE)
_CODE_BLOCK_RE = re.compile(r"```([a-zA-Z0-9_+-]*)\s*\n([\s\S]*?)```")
_LANG_EXT = {
    "html": ".html", "htm": ".html", "svg": ".svg", "css": ".css",
    "js": ".js", "javascript": ".js", "ts": ".ts", "jsx": ".jsx",
    "tsx": ".tsx", "json": ".json", "md": ".md", "markdown": ".md",
    "py": ".py", "python": ".py", "sh": ".sh", "bash": ".sh",
    "xml": ".xml", "yaml": ".yaml", "yml": ".yml", "txt": ".txt",
}
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,24}$")


def _safe_filename(name: str) -> str:
    name = os.path.basename(name or "preview.html").strip()
    name = re.sub(r"[^A-Za-z0-9._-]", "_", name)
    return name[:80] or "preview.html"


def _parse_ttl(token: str) -> Optional[int]:
    t = (token or "").strip().lower()
    if t in ("perm", "forever", "vinhvien", "0"):
        return 0  # 0 = khong het han (chi Owner)
    m = _TTL_RE.match(t)
    if not m:
        return None
    val, unit = int(m.group(1)), m.group(2).lower()
    mult = {"m": 60, "h": 3600, "d": 86400}[unit]
    return max(60, min(val * mult, 30 * 86400))


def _fmt_remaining(expires_at: float) -> str:
    if not expires_at:
        return "Vĩnh viễn"
    rem = int(expires_at - time.time())
    if rem <= 0:
        return "Đã hết hạn"
    if rem >= 86400:
        return f"{rem // 86400}d {(rem % 86400) // 3600}h"
    if rem >= 3600:
        return f"{rem // 3600}h {(rem % 3600) // 60}m"
    if rem >= 60:
        return f"{rem // 60}m {rem % 60}s"
    return f"{rem}s"


def _human_size(n: int) -> str:
    if n >= 1024 * 1024:
        return f"{n / (1024 * 1024):.2f} MB"
    if n >= 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n} B"


def _expired_html(msg: str = "Link preview này không tồn tại, đã hết hạn hoặc đã bị xoá.") -> str:
    return f"""<!doctype html>
<html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Quán Trà Preview — Không tìm thấy</title>
<style>
  body{{margin:0;min-height:100vh;display:grid;place-items:center;padding:20px;background:#131715;color:#eef2ef;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}}
  .box{{max-width:440px;width:100%;background:#191f1c;border:1px solid #27312c;border-radius:16px;padding:28px;text-align:center}}
  h1{{margin:0 0 10px;font-size:21px;color:#c7a474}}
  p{{margin:0 0 20px;color:#9aa69f;font-size:14.5px;line-height:1.5}}
  a{{display:inline-block;padding:10px 18px;border-radius:10px;background:#6e9e82;color:#0e1411;text-decoration:none;font-weight:700;font-size:14px}}
</style></head>
<body><div class="box"><h1>🍵 Không tìm thấy Preview</h1><p>{html_lib.escape(msg)}</p><a href="https://discord.gg/bF66fabeCU">Quay về Quán Trà</a></div></body></html>"""


def _viewer_html(meta: dict, raw_text: str, truncated: bool) -> str:
    pid = meta["id"]
    filename = meta["filename"]
    ext = meta["ext"]
    author = meta.get("author_name", "Ẩn danh")
    is_owner_item = bool(meta.get("is_owner"))
    size_txt = _human_size(int(meta.get("size", 0)))
    expires_at = float(meta.get("expires_at") or 0)
    can_render = ext in RENDER_EXTS
    is_md = ext in MARKDOWN_EXTS
    default_mode = "preview" if (can_render or is_md) else "code"

    # Safely embed code inside JSON script tag to avoid CORS & </script> breakout
    safe_code_json = json.dumps(raw_text, ensure_ascii=False).replace("</", "<\\/")
    owner_badge = '<span class="badge-owner">OWNER</span>' if is_owner_item else ""

    return f"""<!doctype html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html_lib.escape(filename)} — Quán Trà Preview</title>
<style>
  :root{{--bg:#131715;--bar:#191f1c;--border:#27312c;--text:#eef2ef;--muted:#9aa69f;--gold:#c7a474;--celadon:#6e9e82;--codebg:#0f1311}}
  *{{box-sizing:border-box}}
  html,body{{margin:0;height:100%;background:var(--bg);color:var(--text);font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;overflow:hidden}}
  .app{{display:flex;flex-direction:column;height:100vh}}
  .bar{{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:8px 12px;background:var(--bar);border-bottom:1px solid var(--border);flex-wrap:wrap}}
  .left,.mid,.right{{display:flex;align-items:center;gap:8px;min-width:0}}
  .logo{{font-weight:700;color:var(--gold);font-size:14px;white-space:nowrap}}
  .fname{{font-size:13.5px;font-weight:600;max-width:210px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}}
  .meta{{font-size:11.5px;color:var(--muted);white-space:nowrap}}
  .badge-owner{{font-size:10px;font-weight:700;padding:2px 6px;border-radius:999px;background:rgba(199,164,116,.16);color:var(--gold);border:1px solid rgba(199,164,116,.4)}}
  .pill{{display:flex;background:#121714;border:1px solid var(--border);border-radius:9px;padding:2px}}
  .btn{{background:transparent;color:var(--muted);border:1px solid transparent;border-radius:7px;padding:5px 10px;font-size:12.5px;font-weight:600;cursor:pointer;text-decoration:none;white-space:nowrap;transition:.12s}}
  .btn:hover{{color:var(--text)}}
  .btn.active{{background:var(--celadon);color:#0e1411}}
  .btn-out{{border-color:var(--border);color:var(--text);background:#1f2723}}
  .btn-out:hover{{border-color:var(--celadon)}}
  .main{{flex:1;display:flex;min-height:0;overflow:hidden;background:#0c0f0d}}
  .pane-preview{{flex:1;display:flex;justify-content:center;align-items:stretch;overflow:auto;background:#0c0f0d;min-width:0}}
  .frame-wrap{{width:100%;height:100%;background:#fff;transition:width .2s}}
  .frame-wrap.mobile{{width:390px;max-width:100%;border-left:1px solid var(--border);border-right:1px solid var(--border);box-shadow:0 0 30px rgba(0,0,0,.5)}}
  iframe{{width:100%;height:100%;border:0;display:block;background:#fff}}
  .md-view{{width:100%;max-width:860px;padding:28px 24px;color:var(--text);line-height:1.65;overflow:auto;background:var(--bg);white-space:pre-wrap;word-break:break-word}}
  .md-view h1,.md-view h2,.md-view h3{{color:var(--gold);margin:14px 0 8px}}
  .md-view code{{background:#222a26;padding:2px 6px;border-radius:5px;font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-size:.92em}}
  .md-view pre{{background:var(--codebg);border:1px solid var(--border);border-radius:10px;padding:12px;overflow:auto}}
  .pane-code{{flex:1;min-width:0;overflow:auto;background:var(--codebg);border-left:1px solid var(--border);padding:14px}}
  .pane-code pre{{margin:0;font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-size:12.5px;line-height:1.55;color:#dbe4de;white-space:pre;tab-size:2}}
  .hidden{{display:none !important}}
  .toast{{position:fixed;bottom:16px;right:16px;background:var(--bar);border:1px solid var(--celadon);color:var(--text);padding:8px 14px;border-radius:10px;font-size:12.5px;opacity:0;pointer-events:none;transition:.2s}}
  .toast.show{{opacity:1}}
  @media(max-width:720px){{
    .meta{{display:none}}
    .main.split{{flex-direction:column}}
    .pane-code{{border-left:0;border-top:1px solid var(--border)}}
  }}
</style>
</head>
<body>
<div class="app">
  <div class="bar">
    <div class="left">
      <span class="logo">🍵 QT Preview</span>
      <span class="fname" title="{html_lib.escape(filename)}">{html_lib.escape(filename)}</span>
      {owner_badge}
      <span class="meta">bởi {html_lib.escape(author)} · {size_txt} · <span id="ttlTxt"></span></span>
    </div>
    <div class="mid">
      <div class="pill">
        <button class="btn" id="mPreview" onclick="setMode('preview')">Preview</button>
        <button class="btn" id="mCode" onclick="setMode('code')">Code</button>
        <button class="btn" id="mSplit" onclick="setMode('split')">Split</button>
      </div>
      <div class="pill" id="vpGroup">
        <button class="btn active" id="vDesk" onclick="setVp('desk')">Desktop</button>
        <button class="btn" id="vMob" onclick="setVp('mob')">Mobile</button>
      </div>
    </div>
    <div class="right">
      <button class="btn btn-out" onclick="copyCode()">Copy</button>
      <a class="btn btn-out" href="/p/{pid}/download">Tải</a>
      <a class="btn btn-out" href="/p/{pid}/raw" target="_blank" rel="noopener">Gốc</a>
    </div>
  </div>
  <div class="main" id="main">
    <div class="pane-preview" id="panePreview"></div>
    <div class="pane-code" id="paneCode"><pre id="codePre"></pre></div>
  </div>
</div>
<div class="toast" id="toast"></div>
<script type="application/json" id="rawCode">{safe_code_json}</script>
<script>
const PID = {json.dumps(pid)};
const CAN_RENDER = {json.dumps(can_render)};
const IS_OWNER = {json.dumps(is_owner_item)};
const IS_MD = {json.dumps(is_md)};
const EXPIRES_AT = {json.dumps(expires_at)};
const TRUNCATED = {json.dumps(truncated)};
const RAW = JSON.parse(document.getElementById("rawCode").textContent);

document.getElementById("codePre").textContent = TRUNCATED ? RAW + "\\n\\n... (chỉ hiển thị 500 KB đầu, bấm 'Tải' để xem bản đầy đủ)" : RAW;

function renderMdSafe(src){{
  const esc = s => s.replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;");
  let s = esc(src);
  s = s.replace(/```[\\w+-]*\\n([\\s\\S]*?)```/g, "<pre><code>$1</code></pre>");
  s = s.replace(/^### (.+)$/gm, "<h3>$1</h3>");
  s = s.replace(/^## (.+)$/gm, "<h2>$1</h2>");
  s = s.replace(/^# (.+)$/gm, "<h1>$1</h1>");
  s = s.replace(/`([^`\\n]+)`/g, "<code>$1</code>");
  s = s.replace(/\\*\\*([^\\n*]+)\\*\\*/g, "<strong>$1</strong>");
  s = s.replace(/\\*([^\\n*]+)\\*/g, "<em>$1</em>");
  return s;
}}

const panePreview = document.getElementById("panePreview");
if (CAN_RENDER) {{
  panePreview.innerHTML = `<div class="frame-wrap" id="frameWrap"><iframe ${{IS_OWNER ? 'allow="camera; microphone; fullscreen"' : 'sandbox="allow-scripts allow-forms allow-modals"'}} src="/p/${{PID}}/raw" referrerpolicy="no-referrer"></iframe></div>`;
}} else if (IS_MD) {{
  panePreview.innerHTML = `<div class="md-view">${{renderMdSafe(RAW)}}</div>`;
}} else {{
  panePreview.innerHTML = `<div class="md-view" style="color:#9aa69f">Định dạng này không render trực tiếp — hãy xem ở tab <strong>Code</strong> hoặc bấm <strong>Tải</strong>.</div>`;
}}

function setMode(m){{
  const p = document.getElementById("panePreview");
  const c = document.getElementById("paneCode");
  const main = document.getElementById("main");
  ["mPreview","mCode","mSplit"].forEach(id => document.getElementById(id).classList.remove("active"));
  main.classList.toggle("split", m === "split");
  p.classList.toggle("hidden", m === "code");
  c.classList.toggle("hidden", m === "preview");
  document.getElementById(m === "preview" ? "mPreview" : m === "code" ? "mCode" : "mSplit").classList.add("active");
  document.getElementById("vpGroup").classList.toggle("hidden", !CAN_RENDER || m === "code");
}}
function setVp(v){{
  const fw = document.getElementById("frameWrap");
  if(!fw) return;
  fw.classList.toggle("mobile", v === "mob");
  document.getElementById("vDesk").classList.toggle("active", v === "desk");
  document.getElementById("vMob").classList.toggle("active", v === "mob");
}}
function toast(t){{
  const el = document.getElementById("toast");
  el.textContent = t;
  el.classList.add("show");
  clearTimeout(window._tt);
  window._tt = setTimeout(()=>el.classList.remove("show"), 1800);
}}
function copyCode(){{
  navigator.clipboard.writeText(RAW).then(()=>toast("Đã copy code!")).catch(()=>toast("Không copy được."));
}}
function tickTtl(){{
  const el = document.getElementById("ttlTxt");
  if(!el) return;
  if(!EXPIRES_AT){{ el.textContent = "Vĩnh viễn"; return; }}
  const rem = Math.max(0, Math.floor(EXPIRES_AT - Date.now()/1000));
  if(rem <= 0){{ el.textContent = "Hết hạn"; return; }}
  const d = Math.floor(rem/86400), h = Math.floor((rem%86400)/3600), m = Math.floor((rem%3600)/60), s = rem%60;
  el.textContent = d ? `Còn ${{d}}d ${{h}}h` : h ? `Còn ${{h}}h ${{m}}m` : `Còn ${{m}}m ${{s}}s`;
}}
setMode({json.dumps(default_mode)});
tickTtl();
setInterval(tickTtl, 1000);
</script>
</body>
</html>"""


class PreviewCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._last_use = {}
        os.makedirs(PREVIEW_DIR, exist_ok=True)
        self._cleanup_loop.start()

    def cog_unload(self):
        self._cleanup_loop.cancel()

    def _is_owner(self, uid: int) -> bool:
        return uid in OWNER_IDS or uid == getattr(self.bot, "owner_id", None)

    def _item_dir(self, pid: str) -> str:
        return os.path.join(PREVIEW_DIR, pid)

    def _load_meta(self, pid: str) -> Optional[dict]:
        if not _SAFE_ID_RE.match(pid or ""):
            return None
        mp = os.path.join(self._item_dir(pid), "meta.json")
        if not os.path.isfile(mp):
            return None
        try:
            with open(mp, "r", encoding="utf-8") as f:
                meta = json.load(f)
            exp = float(meta.get("expires_at") or 0)
            if exp and time.time() >= exp:
                self._delete_item(pid)
                return None
            return meta
        except Exception:
            return None

    def _delete_item(self, pid: str) -> bool:
        d = self._item_dir(pid)
        if os.path.isdir(d):
            shutil.rmtree(d, ignore_errors=True)
            return True
        return False

    def _list_active(self, author_id: Optional[int] = None) -> list:
        out = []
        if not os.path.isdir(PREVIEW_DIR):
            return out
        for name in os.listdir(PREVIEW_DIR):
            meta = self._load_meta(name)
            if not meta:
                continue
            if author_id is not None and int(meta.get("author_id", 0)) != author_id:
                continue
            out.append(meta)
        out.sort(key=lambda x: x.get("created_at", 0), reverse=True)
        return out

    @tasks.loop(minutes=5)
    async def _cleanup_loop(self):
        try:
            self._list_active()  # side effect: removes expired items
        except Exception as e:
            print(f"[PreviewCog] Cleanup error: {e}")

    @_cleanup_loop.before_loop
    async def _before_cleanup(self):
        await self.bot.wait_until_ready()

    def _save_preview(
        self,
        data: bytes,
        filename: str,
        author: discord.abc.User,
        ttl_sec: int,
        is_owner: bool,
    ) -> dict:
        pid = secrets.token_urlsafe(5).replace("_", "x").replace("-", "y")
        while os.path.exists(self._item_dir(pid)):
            pid = secrets.token_urlsafe(5).replace("_", "x").replace("-", "y")
        safe_name = _safe_filename(filename)
        ext = os.path.splitext(safe_name)[1].lower()
        if ext not in ALLOWED_EXTS:
            ext = ".txt"
            safe_name = safe_name + ".txt"

        d = self._item_dir(pid)
        os.makedirs(d, exist_ok=True)
        raw_path = os.path.join(d, "content" + ext)
        with open(raw_path, "wb") as f:
            f.write(data)

        now = time.time()
        expires_at = 0 if (is_owner and ttl_sec == 0) else (now + ttl_sec)
        meta = {
            "id": pid,
            "filename": safe_name,
            "ext": ext,
            "raw_file": "content" + ext,
            "size": len(data),
            "author_id": author.id,
            "author_name": getattr(author, "display_name", str(author)),
            "is_owner": is_owner,
            "created_at": now,
            "expires_at": expires_at,
        }
        with open(os.path.join(d, "meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)
        return meta

    async def _extract_input(self, ctx: commands.Context, raw_args: str) -> Tuple[Optional[bytes], str, Optional[str]]:
        """Tra ve (data_bytes, filename, ttl_token_or_None)."""
        ttl_token = None
        if raw_args:
            first = raw_args.strip().split()[0]
            if _parse_ttl(first) is not None:
                ttl_token = first

        # 1) File dinh kem o tin nhan hien tai
        if ctx.message.attachments:
            att = ctx.message.attachments[0]
            data = await att.read()
            return data, att.filename, ttl_token

        # 2) Khoi code o tin nhan hien tai
        m = _CODE_BLOCK_RE.search(raw_args or "")
        if m:
            lang = (m.group(1) or "").lower()
            code = m.group(2)
            ext = _LANG_EXT.get(lang, ".html" if ("<html" in code.lower() or "<!doctype" in code.lower()) else ".txt")
            return code.encode("utf-8"), f"snippet{ext}", ttl_token

        # 3) Reply vao tin nhan khac co file hoac code block
        if ctx.message.reference and ctx.message.reference.message_id:
            try:
                ref = ctx.message.reference.resolved
                if not isinstance(ref, discord.Message):
                    ref = await ctx.channel.fetch_message(ctx.message.reference.message_id)
                if ref.attachments:
                    att = ref.attachments[0]
                    data = await att.read()
                    return data, att.filename, ttl_token
                m2 = _CODE_BLOCK_RE.search(ref.content or "")
                if m2:
                    lang = (m2.group(1) or "").lower()
                    code = m2.group(2)
                    ext = _LANG_EXT.get(lang, ".html" if ("<html" in code.lower() or "<!doctype" in code.lower()) else ".txt")
                    return code.encode("utf-8"), f"snippet{ext}", ttl_token
                if ref.content and ("<" in ref.content and ">" in ref.content):
                    return ref.content.encode("utf-8"), "snippet.html", ttl_token
            except Exception:
                pass

        return None, "", ttl_token

    @commands.command(name="preview", aliases=["pv", "tempweb", "webpreview"])
    async def preview_cmd(self, ctx: commands.Context, *, args: str = ""):
        """Tạo link web tạm xem trước HTML / SVG / Markdown / Code."""
        is_owner = self._is_owner(ctx.author.id)

        if not is_owner:
            last = self._last_use.get(ctx.author.id, 0)
            wait = int(USER_COOLDOWN_SEC - (time.time() - last))
            if wait > 0:
                return await ctx.send(f"⏳ Chờ **{wait}s** rồi tạo bản preview tiếp nhé.")
            active = self._list_active(ctx.author.id)
            if len(active) >= USER_MAX_ACTIVE:
                return await ctx.send(
                    f"⚠️ Bạn đang có **{len(active)}/{USER_MAX_ACTIVE}** bản preview hoạt động. "
                    f"Xoá bớt bằng `t!delpreview <id>` hoặc chờ hết hạn nhé."
                )

        data, filename, ttl_token = await self._extract_input(ctx, args)
        if data is None:
            return await ctx.send(
                "📌 Gửi **`t!preview`** kèm **file** (`.html`, `.svg`, `.md`, `.css`, `.js`, `.py`, `.json`, `.txt`), "
                "**khối code**, hoặc **reply** vào tin nhắn chứa file/code.\n"
                "-# Thành viên: tối đa 1 MB · 1 giờ · 3 bản cùng lúc. Owner: tối đa 8 MB · tuỳ chọn `1h / 24h / 7d / perm`."
            )

        ext = os.path.splitext(_safe_filename(filename))[1].lower()
        if ext not in ALLOWED_EXTS:
            return await ctx.send(f"❌ Định dạng `{ext or '?'}` chưa hỗ trợ. Hỗ trợ: HTML, SVG, MD, CSS, JS, TS, JSX, JSON, PY, TXT, XML, YAML.")

        max_bytes = OWNER_MAX_BYTES if is_owner else USER_MAX_BYTES
        if len(data) > max_bytes:
            return await ctx.send(f"❌ File quá lớn (`{_human_size(len(data))}`). Giới hạn của bạn: **{_human_size(max_bytes)}**.")

        if is_owner:
            parsed = _parse_ttl(ttl_token) if ttl_token else None
            ttl_sec = OWNER_DEFAULT_TTL_SEC if parsed is None else parsed
        else:
            ttl_sec = USER_TTL_SEC

        meta = self._save_preview(data, filename, ctx.author, ttl_sec, is_owner)
        if not is_owner:
            self._last_use[ctx.author.id] = time.time()

        url = f"{PUBLIC_BASE_URL}/p/{meta['id']}"
        exp_txt = "Vĩnh viễn" if not meta["expires_at"] else f"<t:{int(meta['expires_at'])}:R>"
        em = discord.Embed(
            title="🍵 Đã tạo Temp Web Preview",
            description=(
                f"**File:** `{meta['filename']}` ({_human_size(meta['size'])})\n"
                f"**Link xem:** {url}\n"
                f"**Hết hạn:** {exp_txt}\n"
                f"-# Xoá sớm: `t!delpreview {meta['id']}`"
            ),
            color=0xC7A474 if is_owner else 0x6E9E82,
        )
        await ctx.send(embed=em)

    @commands.command(name="mypreviews", aliases=["pvs"])
    async def mypreviews_cmd(self, ctx: commands.Context):
        """Xem danh sách link preview đang hoạt động."""
        is_owner = self._is_owner(ctx.author.id)
        items = self._list_active(None if is_owner else ctx.author.id)
        if not items:
            return await ctx.send("📭 Hiện chưa có bản preview nào đang chạy.")
        lines = []
        for it in items[:15]:
            exp = "Vĩnh viễn" if not it.get("expires_at") else _fmt_remaining(float(it["expires_at"]))
            who = f" · {it.get('author_name', '')}" if is_owner else ""
            lines.append(f"• `{it['id']}` — **{it['filename']}** ({exp}{who}) → {PUBLIC_BASE_URL}/p/{it['id']}")
        em = discord.Embed(
            title=f"📋 Preview đang chạy ({len(items)})",
            description="\n".join(lines)[:4000],
            color=0x6E9E82,
        )
        await ctx.send(embed=em)

    @commands.command(name="delpreview", aliases=["dpv"])
    async def delpreview_cmd(self, ctx: commands.Context, pid: str = ""):
        """Xoá 1 bản preview tạm."""
        pid = pid.strip()
        if not pid:
            return await ctx.send("Dùng: `t!delpreview <id>`")
        meta = self._load_meta(pid)
        if not meta:
            return await ctx.send("❌ Không tìm thấy ID preview này (hoặc đã hết hạn).")
        if not self._is_owner(ctx.author.id) and int(meta.get("author_id", 0)) != ctx.author.id:
            return await ctx.send("🚫 Bạn chỉ xoá được bản preview do chính bạn tạo.")
        self._delete_item(pid)
        await ctx.send(f"🗑️ Đã xoá preview `{pid}` (`{meta['filename']}`).")

    # ===== aiohttp HTTP handlers (duoc goi tu dashboard.py) =====

    async def ep_preview_page(self, request: web.Request) -> web.Response:
        pid = request.match_info.get("pid", "").strip()
        meta = self._load_meta(pid)
        if not meta:
            return web.Response(text=_expired_html(), content_type="text/html", status=404)
        raw_path = os.path.join(self._item_dir(pid), meta["raw_file"])
        if not os.path.isfile(raw_path):
            return web.Response(text=_expired_html(), content_type="text/html", status=404)
        with open(raw_path, "rb") as f:
            raw_bytes = f.read()
        limit = 500 * 1024
        truncated = len(raw_bytes) > limit
        raw_text = raw_bytes[:limit].decode("utf-8", errors="replace")
        html = _viewer_html(meta, raw_text, truncated)
        return web.Response(
            text=html,
            content_type="text/html",
            headers={"X-Content-Type-Options": "nosniff"},
        )

    async def ep_preview_raw(self, request: web.Request) -> web.Response:
        pid = request.match_info.get("pid", "").strip()
        meta = self._load_meta(pid)
        if not meta:
            return web.Response(text="Not Found", status=404)
        raw_path = os.path.join(self._item_dir(pid), meta["raw_file"])
        if not os.path.isfile(raw_path):
            return web.Response(text="Not Found", status=404)
        with open(raw_path, "rb") as f:
            body = f.read()
        ctype = MIME_MAP.get(meta["ext"], "text/plain")
        return web.Response(
            body=body,
            content_type=ctype,
            charset="utf-8",
            headers={
                # Co lap hoan toan khoi cookie /setup & Dashboard
                "Content-Security-Policy": ("default-src 'self' https: data: blob: 'unsafe-inline' 'unsafe-eval'" if meta.get("is_owner") else "sandbox allow-scripts allow-forms allow-modals; default-src 'self' https: data: blob: 'unsafe-inline' 'unsafe-eval'"),
                "X-Content-Type-Options": "nosniff",
            },
        )

    async def ep_preview_download(self, request: web.Request) -> web.Response:
        pid = request.match_info.get("pid", "").strip()
        meta = self._load_meta(pid)
        if not meta:
            return web.Response(text="Not Found", status=404)
        raw_path = os.path.join(self._item_dir(pid), meta["raw_file"])
        if not os.path.isfile(raw_path):
            return web.Response(text="Not Found", status=404)
        with open(raw_path, "rb") as f:
            body = f.read()
        safe_name = _safe_filename(meta["filename"])
        return web.Response(
            body=body,
            content_type="application/octet-stream",
            headers={
                "Content-Disposition": f'attachment; filename="{safe_name}"',
                "X-Content-Type-Options": "nosniff",
            },
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(PreviewCog(bot))
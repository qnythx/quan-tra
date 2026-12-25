#!/usr/bin/env python3
"""
Tach routes & giao dien /setup tu cogs/dashboard.py song tren Termux
ra thu muc web/ — GIU NGUYEN 100% cac ban va hien co (OAuth/Dash sessions,
goodbye_test, /server, /invite, /p/{pid}, AutoWatch, ...).

Su dung:
    cd /storage/emulated/0/quantra && python3 split_dashboard.py
"""
import base64
import os
import py_compile
import re
import shutil

DASH_PATH = os.path.join("cogs", "dashboard.py")
BACKUP_PATH = os.path.join("cogs", "dashboard.py.bak")
WEB_DIR = "web"

SERVER_INVITE = "https://discord.gg/bF66fabeCU"
BOT_INVITE = (
    "https://discord.com/oauth2/authorize"
    "?client_id=1290897150968074311&permissions=8&scope=bot"
)

INIT_PY = ""

PUBLIC_ROUTES_PY = f'''"""Cac route cong khai: redirect ngan (/server, /invite) & Temp Web Preview (/p/{{pid}})."""
from aiohttp import web

SERVER_INVITE = {SERVER_INVITE!r}
BOT_INVITE = {BOT_INVITE!r}


async def _handle_server(request: web.Request) -> web.Response:
    return web.HTTPFound(SERVER_INVITE)


async def _handle_invite(request: web.Request) -> web.Response:
    return web.HTTPFound(BOT_INVITE)


def _preview_handler(dash, method_name: str):
    async def _inner(request: web.Request) -> web.Response:
        cog = dash.bot.get_cog("PreviewCog")
        if cog is None:
            return web.Response(text="PreviewCog chua nap (chay t!load preview).", status=503)
        return await getattr(cog, method_name)(request)
    return _inner


def setup_public_routes(app: web.Application, dash) -> None:
    r = app.router
    r.add_get("/server", _handle_server)
    r.add_get("/s", _handle_server)
    r.add_get("/invite", _handle_invite)
    r.add_get("/i", _handle_invite)
    r.add_get("/p/{{pid}}", _preview_handler(dash, "ep_preview_page"))
    r.add_get("/p/{{pid}}/raw", _preview_handler(dash, "ep_preview_raw"))
    r.add_get("/p/{{pid}}/download", _preview_handler(dash, "ep_preview_download"))
'''

AUTH_ROUTES_PY = '''"""Cac route xac thuc Discord OAuth2 (/auth/*)."""
from aiohttp import web


def setup_auth_routes(app: web.Application, dash) -> None:
    r = app.router
    r.add_get("/auth/callback", dash.ep_auth_callback)
    r.add_get("/auth/login", dash.ep_auth_login)
    r.add_get("/auth/me", dash.ep_auth_me)
    r.add_post("/auth/logout", dash.ep_auth_logout)
'''

SETUP_ROUTES_PY = '''"""Trang /setup (doc truc tiep tu web/setup.html) va cac API cau hinh server."""
import os
from aiohttp import web

SETUP_HTML_PATH = os.path.join("web", "setup.html")


def setup_setup_routes(app: web.Application, dash) -> None:
    async def _serve_setup(request: web.Request) -> web.Response:
        if os.path.isfile(SETUP_HTML_PATH):
            with open(SETUP_HTML_PATH, "r", encoding="utf-8") as f:
                return web.Response(text=f.read(), content_type="text/html")
        return await dash.ep_setup_page(request)

    r = app.router
    r.add_get("/setup", _serve_setup)
    r.add_get("/setup/api/guild/{guild_id}/config", dash.ep_setup_get_config)
    r.add_post("/setup/api/guild/{guild_id}/config", dash.ep_setup_save_config)
    r.add_post("/setup/api/guild/{guild_id}/action", dash.ep_setup_action)
'''

DASH_API_PY = '''"""Trang quan tri / va toan bo API noi bo /dash/api/*."""
from aiohttp import web


def setup_dash_api_routes(app: web.Application, dash) -> None:
    r = app.router
    r.add_get("/", dash.ep_index)
    r.add_get("/dash/api/state", dash.ep_state)
    r.add_post("/dash/api/power", dash.ep_power)
    r.add_post("/dash/api/wakelock", dash.ep_wakelock)
    r.add_post("/dash/api/sync_slash", dash.ep_sync_slash)
    r.add_post("/dash/api/termux", dash.ep_termux)
    r.add_post("/dash/api/finduser", dash.ep_finduser)
    r.add_post("/dash/api/runcmd", dash.ep_runcmd)
    r.add_post("/dash/api/apply", dash.ep_apply)
    r.add_post("/dash/api/reload", dash.ep_reload)
    r.add_post("/dash/api/cog_action", dash.ep_cog_action)
    r.add_post("/dash/api/presence", dash.ep_presence)
    r.add_post("/dash/api/send", dash.ep_send)
    r.add_get("/dash/api/guild/{guild_id}", dash.ep_guild_detail)
    r.add_post("/dash/api/channel/create", dash.ep_create_channel)
    r.add_post("/dash/api/guild/lockdown", dash.ep_lockdown)
    r.add_get("/dash/api/channel/{channel_id}/messages", dash.ep_messages)
    r.add_delete("/dash/api/channel/{channel_id}/messages/{message_id}", dash.ep_delete_message)
    r.add_post("/dash/api/channel/{channel_id}/purge", dash.ep_purge)
    r.add_post("/dash/api/github/backup", dash.ep_github_backup)
    r.add_post("/dash/api/github/cleanjson", dash.ep_github_cleanjson)
    r.add_post("/dash/api/reset_token", dash.ep_reset_token)
    r.add_get("/dash/api/vscode/status", dash.ep_vscode_status)
    r.add_post("/dash/api/vscode/toggle", dash.ep_vscode_toggle)
    r.add_get("/dash/api/commands", dash.ep_commands)
    r.add_get("/dash/api/json_files", dash.ep_json_files)
    r.add_get("/dash/api/json_file/{name}", dash.ep_json_get)
    r.add_post("/dash/api/json_file/{name}", dash.ep_json_save)
    r.add_get("/dash/api/snapshot/{channel_id}", dash.ep_snapshot)
    r.add_get("/dash/api/img_proxy", dash.ep_img_proxy)
'''

REGISTRY_PY = '''"""Bo dang ky tat ca nhom route cho aiohttp app tren cong 8081."""
from aiohttp import web

from .auth_routes import setup_auth_routes
from .dash_api import setup_dash_api_routes
from .public_routes import setup_public_routes
from .setup_routes import setup_setup_routes


def register_all_routes(app: web.Application, dash) -> None:
    setup_public_routes(app, dash)
    setup_auth_routes(app, dash)
    setup_setup_routes(app, dash)
    setup_dash_api_routes(app, dash)
'''


def main():
    assert os.path.isfile(DASH_PATH), f"Khong tim thay {DASH_PATH}"
    shutil.copy2(DASH_PATH, BACKUP_PATH)
    print(f"[1/4] Da sao luu -> {BACKUP_PATH}")

    src = open(DASH_PATH, "r", encoding="utf-8").read()

    # Tao thu muc web/ va cac file route rieng
    os.makedirs(WEB_DIR, exist_ok=True)
    files = {
        "__init__.py": INIT_PY,
        "public_routes.py": PUBLIC_ROUTES_PY,
        "auth_routes.py": AUTH_ROUTES_PY,
        "setup_routes.py": SETUP_ROUTES_PY,
        "dash_api.py": DASH_API_PY,
        "routes_registry.py": REGISTRY_PY,
    }
    for name, content in files.items():
        fp = os.path.join(WEB_DIR, name)
        with open(fp, "w", encoding="utf-8") as f:
            f.write(content)
        py_compile.compile(fp, doraise=True)
    print(f"[2/4] Da tao & kiem tra cu phap {len(files)} file trong {WEB_DIR}/")

    # Tach _SETUP_PAGE_B64 -> web/setup.html (neu co)
    m = re.search(r'_SETUP_PAGE_B64 = "([^"]*)"', src)
    if m and m.group(1):
        html_bytes = base64.b64decode(m.group(1))
        out_html = os.path.join(WEB_DIR, "setup.html")
        with open(out_html, "wb") as f:
            f.write(html_bytes)
        print(f"[3/4] Da tach giao dien /setup -> {out_html} ({len(html_bytes)} bytes)")
    else:
        print("[3/4] Bo qua tach setup.html (khong thay _SETUP_PAGE_B64)")

    # Thay khoi r.add_get / r.add_post / r.add_delete trong _start_server
    if "register_all_routes(app, self)" in src:
        print("[4/4] cogs/dashboard.py da duoc noi voi web.routes_registry truoc do.")
        return

    pattern = re.compile(
        r'([ \t]+)r = app\.router\r?\n(?:\1r\.add_(?:get|post|delete)\([^\n]*\)\r?\n)+',
        re.MULTILINE,
    )
    m_rt = pattern.search(src)
    assert m_rt, "Khong tim thay khoi dang ky r = app.router ... trong cogs/dashboard.py"
    indent = m_rt.group(1)
    replacement = (
        f"{indent}import importlib, sys\n"
        f"{indent}for _mod in ('web.public_routes','web.auth_routes','web.setup_routes','web.dash_api','web.routes_registry'):\n"
        f"{indent}    if _mod in sys.modules:\n"
        f"{indent}        importlib.reload(sys.modules[_mod])\n"
        f"{indent}from web.routes_registry import register_all_routes\n"
        f"{indent}register_all_routes(app, self)\n"
    )
    new_src = src[:m_rt.start()] + replacement + src[m_rt.end():]

    with open(DASH_PATH, "w", encoding="utf-8") as f:
        f.write(new_src)
    py_compile.compile(DASH_PATH, doraise=True)
    print(f"[4/4] DA NOI XONG {DASH_PATH} -> web/routes_registry.py!")
    print("Buoc tiep: vao Discord go  t!reload dashboard")


if __name__ == "__main__":
    main()
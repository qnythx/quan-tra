"""Cac route cong khai: redirect ngan (/server, /invite) & Temp Web Preview (/p/{pid})."""
from aiohttp import web

SERVER_INVITE = 'https://discord.gg/bF66fabeCU'
BOT_INVITE = 'https://discord.com/oauth2/authorize?client_id=1290897150968074311&permissions=8&scope=bot'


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


async def _handle_bio(q):
    return web.Response(text=open("web/bio.html",encoding="utf-8").read(),content_type="text/html")

async def _handle_bio_studio(q):
        return web.Response(text=open("web/bio_studio.html",encoding="utf-8").read(),content_type="text/html")

def _make_user_bio(dash):
        async def _h(q):
            from cogs.biolink import load_bio, record_view, get_discord_presence, render_bio_html
            slug = q.match_info["slug"].lower()
            prof = load_bio(slug)
            if not prof: return web.Response(text="404",status=404)
            ip = q.headers.get("X-Forwarded-For",q.remote or "").split(",")[0].strip()
            prof = record_view(slug,prof,ip,q.headers.get("User-Agent",""))
            return web.Response(text=render_bio_html(slug,prof,get_discord_presence(getattr(dash,"bot",None),prof)),content_type="text/html")
        return _h

async def _api_bio_get(q):
    from cogs.biolink import load_bio
    slug = q.match_info['slug'].lower().strip()
    prof = load_bio(slug)
    if not prof: return web.json_response({'ok': False, 'error': 'not_found'}, status=404)
    return web.json_response({'ok': True, 'slug': slug, 'profile': prof})

async def _api_bio_post(q):
    from cogs.biolink import load_bio, save_bio
    slug = q.match_info['slug'].lower().strip()
    data = await q.json()
    prof = data.get('profile', data) if isinstance(data, dict) else {}
    old = load_bio(slug) or {}
    for k in ('views', 'unique_views', 'viewers', 'owner_id'):
        if k in old and k not in prof: prof[k] = old[k]
    save_bio(slug, prof)
    return web.json_response({'ok': True, 'slug': slug})
def setup_public_routes(app: web.Application, dash) -> None:
    r = app.router
    r.add_get("/bio", _handle_bio)
    r.add_get("/bio-studio", _handle_bio_studio)
    r.add_get("/api/bio/{slug}", _api_bio_get)
    r.add_post("/api/bio/{slug}", _api_bio_post)
    r.add_get("/u/{slug}", _make_user_bio(dash))
    r.add_get("/server", _handle_server)
    r.add_get("/s", _handle_server)
    r.add_get("/invite", _handle_invite)
    r.add_get("/i", _handle_invite)
    r.add_get("/p/{pid}", _preview_handler(dash, "ep_preview_page"))
    r.add_get("/p/{pid}/raw", _preview_handler(dash, "ep_preview_raw"))
    r.add_get("/p/{pid}/download", _preview_handler(dash, "ep_preview_download"))
    from web.api_routes import setup_api_routes
    setup_api_routes(app, dash)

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

def setup_public_routes(app: web.Application, dash) -> None:
    r = app.router
    r.add_get("/bio", _handle_bio)
    r.add_get("/server", _handle_server)
    r.add_get("/s", _handle_server)
    r.add_get("/invite", _handle_invite)
    r.add_get("/i", _handle_invite)
    r.add_get("/p/{pid}", _preview_handler(dash, "ep_preview_page"))
    r.add_get("/p/{pid}/raw", _preview_handler(dash, "ep_preview_raw"))
    r.add_get("/p/{pid}/download", _preview_handler(dash, "ep_preview_download"))

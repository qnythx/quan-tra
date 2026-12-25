"""Trang /setup (doc truc tiep tu web/setup.html) va cac API cau hinh server."""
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

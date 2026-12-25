"""Bo dang ky tat ca nhom route cho aiohttp app tren cong 8081."""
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

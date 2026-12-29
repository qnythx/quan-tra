"""
Unified /api/ routes for Quán Trà Bot (read-only public + guarded helpers).
Mount in web/routes_registry.py (or web/public_routes.py):
    from web.api_routes import setup_api_routes
    setup_api_routes(app, dash)
"""
from __future__ import annotations

import json
import os
import time
from typing import Any

from aiohttp import web

_BOOT_TS = time.time()
_JSON_DIR = "json"
_API_KEY_ENV = "QUANTRA_API_KEY"


def _read_json(rel_name: str, default: Any = None) -> Any:
    path = os.path.join(_JSON_DIR, rel_name)
    if not os.path.isfile(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _get_bot(dash):
    return getattr(dash, "bot", None)


def _find_member(bot, user_id: int):
    if not bot:
        return None, None
    for g in getattr(bot, "guilds", []):
        m = g.get_member(user_id)
        if m:
            return m, g
    return None, None


def _presence_payload(bot, user_id: int) -> dict[str, Any]:
    m, g = _find_member(bot, user_id)
    if not m:
        return {"ok": False, "error": "member_not_found", "user_id": str(user_id)}
    acts = []
    for a in getattr(m, "activities", []) or []:
        item: dict[str, Any] = {"type": type(a).__name__, "name": getattr(a, "name", "")}
        for field in ("state", "details", "title", "artist", "album", "url"):
            val = getattr(a, field, None)
            if val:
                item[field] = val
        acts.append(item)
    return {
        "ok": True,
        "user_id": str(m.id),
        "username": m.name,
        "display_name": m.display_name,
        "avatar": str(m.display_avatar.url) if m.display_avatar else None,
        "status": str(m.status),
        "guild_id": str(g.id) if g else None,
        "activities": acts,
    }


def _check_api_key(req: web.Request) -> bool:
    key = os.environ.get(_API_KEY_ENV, "").strip()
    if not key:
        return True
    auth = req.headers.get("Authorization", "")
    header_key = req.headers.get("X-API-Key", "")
    return auth == f"Bearer {key}" or header_key == key


def setup_api_routes(app: web.Application, dash) -> None:
    r = app.router

    async def api_index(_q: web.Request):
        bot = _get_bot(dash)
        endpoints = sorted(
            {
                f"{rt.method} {rt.resource.canonical}"
                for rt in app.router.routes()
                if rt.method in ("GET", "POST", "PUT", "DELETE")
                and rt.resource
                and rt.resource.canonical.startswith("/api")
            }
        )
        return web.json_response(
            {
                "ok": True,
                "service": "Quán Trà Bot API",
                "bot_online": bool(bot and bot.is_ready()),
                "count": len(endpoints),
                "endpoints": endpoints,
            }
        )

    async def api_status(_q: web.Request):
        bot = _get_bot(dash)
        if not bot:
            return web.json_response({"ok": False, "error": "bot_unavailable"}, status=503)
        guilds = list(getattr(bot, "guilds", []))
        return web.json_response(
            {
                "ok": True,
                "name": str(bot.user) if bot.user else None,
                "id": str(bot.user.id) if bot.user else None,
                "online": bot.is_ready(),
                "latency_ms": round(bot.latency * 1000, 1) if bot.latency else None,
                "guilds": len(guilds),
                "users": sum((g.member_count or 0) for g in guilds),
                "cogs": len(bot.cogs),
                "shards": getattr(bot, "shard_count", 1),
                "uptime_sec": int(time.time() - _BOOT_TS),
                "intents": {
                    "presences": bool(bot.intents.presences),
                    "members": bool(bot.intents.members),
                    "message_content": bool(bot.intents.message_content),
                },
            }
        )

    async def api_cogs(_q: web.Request):
        bot = _get_bot(dash)
        if not bot:
            return web.json_response({"ok": False, "error": "bot_unavailable"}, status=503)
        items = []
        for name, cog in sorted(bot.cogs.items()):
            items.append(
                {
                    "name": name,
                    "class": type(cog).__name__,
                    "commands": len(cog.get_commands()),
                    "app_commands": len(cog.get_app_commands()),
                }
            )
        return web.json_response({"ok": True, "count": len(items), "cogs": items})

    async def api_commands(_q: web.Request):
        bot = _get_bot(dash)
        if not bot:
            return web.json_response({"ok": False, "error": "bot_unavailable"}, status=503)
        cmds = []
        for c in sorted(bot.commands, key=lambda x: x.qualified_name):
            cmds.append(
                {
                    "name": c.qualified_name,
                    "aliases": list(c.aliases),
                    "cog": c.cog_name,
                    "hidden": bool(c.hidden),
                    "description": (c.short_doc or "").strip(),
                }
            )
        slash = []
        try:
            for c in bot.tree.get_commands():
                slash.append({"name": c.name, "description": (c.description or "").strip()})
        except Exception:
            pass
        return web.json_response({"ok": True, "prefix": cmds, "slash": slash})

    async def api_presence(q: web.Request):
        try:
            uid = int(q.match_info["user_id"])
        except ValueError:
            return web.json_response({"ok": False, "error": "invalid_user_id"}, status=400)
        data = _presence_payload(_get_bot(dash), uid)
        return web.json_response(data, status=200 if data["ok"] else 404)

    async def api_user(q: web.Request):
        bot = _get_bot(dash)
        try:
            uid = int(q.match_info["user_id"])
        except ValueError:
            return web.json_response({"ok": False, "error": "invalid_user_id"}, status=400)
        m, _ = _find_member(bot, uid)
        mutual = [
            {"id": str(g.id), "name": g.name}
            for g in (getattr(bot, "guilds", []) if bot else [])
            if g.get_member(uid)
        ]
        if not m:
            return web.json_response({"ok": False, "error": "not_found", "mutual_guilds": mutual}, status=404)
        return web.json_response(
            {
                "ok": True,
                "user": {
                    "id": str(m.id),
                    "username": m.name,
                    "display_name": m.display_name,
                    "bot": bool(m.bot),
                    "avatar": str(m.display_avatar.url) if m.display_avatar else None,
                    "status": str(m.status),
                    "created_at": m.created_at.isoformat() if m.created_at else None,
                },
                "mutual_guilds": mutual,
            }
        )

    async def api_guilds(_q: web.Request):
        bot = _get_bot(dash)
        if not bot:
            return web.json_response({"ok": False, "error": "bot_unavailable"}, status=503)
        items = [
            {
                "id": str(g.id),
                "name": g.name,
                "member_count": g.member_count,
                "icon": str(g.icon.url) if g.icon else None,
            }
            for g in bot.guilds
        ]
        return web.json_response({"ok": True, "count": len(items), "guilds": items})

    async def api_guild(q: web.Request):
        bot = _get_bot(dash)
        try:
            gid = int(q.match_info["guild_id"])
        except ValueError:
            return web.json_response({"ok": False, "error": "invalid_guild_id"}, status=400)
        g = bot.get_guild(gid) if bot else None
        if not g:
            return web.json_response({"ok": False, "error": "guild_not_found"}, status=404)
        return web.json_response(
            {
                "ok": True,
                "id": str(g.id),
                "name": g.name,
                "member_count": g.member_count,
                "text_channels": len(g.text_channels),
                "voice_channels": len(g.voice_channels),
                "roles": len(g.roles),
                "icon": str(g.icon.url) if g.icon else None,
            }
        )

    async def api_bios(_q: web.Request):
        bios_dir = os.path.join(_JSON_DIR, "bios")
        items = []
        if os.path.isdir(bios_dir):
            for fn in sorted(os.listdir(bios_dir)):
                if not fn.endswith(".json"):
                    continue
                slug = fn[:-5]
                prof = _read_json(os.path.join("bios", fn), {})
                if isinstance(prof, dict):
                    items.append(
                        {
                            "slug": slug,
                            "display_name": prof.get("display_name") or slug,
                            "views": int(prof.get("views", 0)),
                            "unique_views": int(prof.get("unique_views", 0)),
                            "url": f"/u/{slug}",
                        }
                    )
        return web.json_response({"ok": True, "count": len(items), "bios": items})

    async def api_music(q: web.Request):
        bot = _get_bot(dash)
        try:
            gid = int(q.match_info["guild_id"])
        except ValueError:
            return web.json_response({"ok": False, "error": "invalid_guild_id"}, status=400)
        cog = bot.get_cog("MusicCog") if bot else None
        if not cog:
            return web.json_response({"ok": False, "error": "music_cog_unavailable"}, status=503)
        players = getattr(cog, "players", {}) or {}
        player = players.get(gid)
        if not player:
            return web.json_response({"ok": True, "guild_id": str(gid), "playing": False, "current": None, "queue": []})
        cur = getattr(player, "current", None)
        vc = getattr(player, "vc", None)
        def _track(t):
            if not t:
                return None
            if isinstance(t, dict):
                return {"title": t.get("title"), "url": t.get("url") or t.get("webpage_url"), "duration": t.get("duration")}
            return {"title": getattr(t, "title", str(t)), "url": getattr(t, "url", None), "duration": getattr(t, "duration", None)}
        q_items = list(getattr(player, "queue", []) or [])
        return web.json_response(
            {
                "ok": True,
                "guild_id": str(gid),
                "playing": bool(vc and vc.is_playing()),
                "paused": bool(vc and vc.is_paused()),
                "volume": getattr(player, "volume", None),
                "loop": getattr(player, "loop", None),
                "current": _track(cur),
                "queue_size": len(q_items),
                "queue": [_track(t) for t in q_items[:15]],
            }
        )

    async def api_economy_user(q: web.Request):
        uid = q.match_info["user_id"].strip()
        for fname in ("economy.json", "balances.json", "bank.json", "users.json"):
            data = _read_json(fname)
            if isinstance(data, dict) and uid in data:
                return web.json_response({"ok": True, "source": fname, "currency": "TC", "user_id": uid, "data": data[uid]})
        return web.json_response({"ok": False, "error": "not_found", "user_id": uid}, status=404)

    async def api_economy_top(_q: web.Request):
        for fname in ("economy.json", "balances.json", "bank.json"):
            data = _read_json(fname)
            if isinstance(data, dict) and data:
                rows = []
                for uid, val in data.items():
                    if isinstance(val, (int, float)):
                        bal = val
                    elif isinstance(val, dict):
                        bal = float(val.get("balance", 0) or 0) + float(val.get("bank", 0) or 0)
                    else:
                        continue
                    rows.append({"user_id": str(uid), "balance": bal})
                rows.sort(key=lambda x: x["balance"], reverse=True)
                return web.json_response({"ok": True, "source": fname, "currency": "TC", "top": rows[:20]})
        return web.json_response({"ok": False, "error": "no_economy_data"}, status=404)

    async def api_giftcodes(_q: web.Request):
        data = _read_json("giftcodes.json", {})
        if not isinstance(data, dict):
            return web.json_response({"ok": True, "codes": []})
        now = time.time()
        codes = []
        for code, info in data.items():
            if not isinstance(info, dict):
                continue
            exp = info.get("expires_at") or info.get("expire")
            active = True if not exp else float(exp) > now
            codes.append(
                {
                    "code": code,
                    "active": active,
                    "reward": info.get("amount") or info.get("reward"),
                    "expires_at": exp,
                    "used_count": len(info.get("used_by", [])) if isinstance(info.get("used_by"), list) else info.get("uses"),
                }
            )
        return web.json_response({"ok": True, "count": len(codes), "codes": codes})

    async def api_json_module(q: web.Request):
        if not _check_api_key(q):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        module = q.match_info["module"].lower().strip()
        allowed = {
            "afk": "afk_data.json",
            "counting": "counting_data.json",
            "wordchain": "wordchain_data.json",
            "welcome": "welcome_config.json",
            "automod": "automod.json",
            "sticky": "sticky_messages.json",
            "smart_noprefix": "smart_noprefix.json",
            "noprefix": "noprefix_config.json",
            "teacode": "teacode.json",
            "tickets": "ticket_config.json",
            "partner": "partner_data.json",
            "honeypot": "honeypot_data.json",
            "voicemaster": "voicemaster.json",
            "membercount": "membercount_config.json",
            "autoresponder": "autoresponder.json",
        }
        fname = allowed.get(module)
        if not fname:
            return web.json_response({"ok": False, "error": "unknown_module", "available": sorted(allowed)}, status=404)
        data = _read_json(fname)
        if data is None:
            return web.json_response({"ok": False, "error": "file_not_found", "file": fname}, status=404)
        return web.json_response({"ok": True, "module": module, "data": data})

    async def api_study(q: web.Request):
        if not _check_api_key(q):
            return web.json_response({"ok":False,"error":"unauthorized"},status=401)
        d=_read_json("study_data.json",{})
        u=str(q.query.get("user_id") or "1278867909229285448").strip()
        sj=str(q.query.get("subject") or "").strip().lower()
        kw=str(q.query.get("q") or "").strip().lower()
        ds=(d.get(u) or {}).get("docs",[]) if isinstance(d,dict) else []
        sjs=sorted({str(x.get("subject","")).strip() for x in ds if x.get("subject")})
        out=[x for x in ds if (not sj or sj in str(x.get("subject","")).lower()) and (not kw or kw in (str(x.get("title",""))+" "+str(x.get("content",""))).lower())]
        return web.json_response({"ok":True,"user_id":u,"count":len(out),"subjects":sjs,"docs":out})

    # Register routes (skip if path already registered)
    existing = {rt.resource.canonical for rt in app.router.routes() if rt.resource}
    def _get(path: str, handler):
        if path not in existing:
            r.add_get(path, handler)
            existing.add(path)

    _get("/api", api_index)
    _get("/api/index", api_index)
    _get("/api/status", api_status)
    _get("/api/cogs", api_cogs)
    _get("/api/commands", api_commands)
    _get("/api/presence/{user_id}", api_presence)
    _get("/api/user/{user_id}", api_user)
    _get("/api/guilds", api_guilds)
    _get("/api/guild/{guild_id}", api_guild)
    _get("/api/bios", api_bios)
    _get("/api/music/{guild_id}", api_music)
    _get("/api/economy/top", api_economy_top)
    _get("/api/economy/{user_id}", api_economy_user)
    _get("/api/giftcodes", api_giftcodes)
    _get("/api/data/{module}", api_json_module)
    _get("/api/study", api_study)
    async def api_avatar(q: web.Request):
        raw = q.match_info['user_id'].split('.')[0]
        if not raw.isdigit(): return web.json_response({'ok': False, 'error': 'invalid_id'}, status=400)
        uid = int(raw)
        bot = _get_bot(dash)
        if not bot: return web.json_response({'ok': False, 'error': 'bot_unavailable'}, status=503)
        u = bot.get_user(uid)
        if not u:
            try: u = await bot.fetch_user(uid)
            except Exception: return web.json_response({'ok': False, 'error': 'not_found'}, status=404)
        sz = q.query.get('size', '512')
        try: sz = min(2048, max(64, int(sz)))
        except ValueError: sz = 512
        url = u.display_avatar.with_size(sz).url
        raise web.HTTPFound(location=url)

    _get('/api/avatar/{user_id}', api_avatar)

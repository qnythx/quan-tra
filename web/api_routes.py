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
            "afk": "afk.json",
            "counting": "counting.json",
            "wordchain": "wordchain.json",
            "welcome": "welcome.json",
            "automod": "automod.json",
            "sticky": "sticky.json",
            "smart_noprefix": "smart_noprefix.json",
            "noprefix": "noprefix_config.json",
            "teacode": "teacode.json",
            "tickets": "tickets.json",
            "partner": "partners.json",
            "honeypot": "honeypot.json",
            "voicemaster": "voicemaster.json",
            "membercount": "membercount.json",
            "autoresponder": "autoresponder.json",
        }
        fname = allowed.get(module)
        if not fname:
            return web.json_response({"ok": False, "error": "unknown_module", "available": sorted(allowed)}, status=404)
        data = _read_json(fname)
        if data is None:
            return web.json_response({"ok": False, "error": "file_not_found", "file": fname}, status=404)
        return web.json_response({"ok": True, "module": module, "data": data})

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

    def _require_owner_key(req: web.Request) -> bool:
        key = os.environ.get(_API_KEY_ENV, "").strip()
        if not key:
            return False
        auth = req.headers.get("Authorization", "")
        header_key = req.headers.get("X-API-Key", "")
        return auth == f"Bearer {key}" or header_key == key

    async def api_guild_invite(q: web.Request):
        if not _require_owner_key(q):
            return web.json_response({"ok": False, "error": "unauthorized_or_key_unset"}, status=401)
        bot = _get_bot(dash)
        gid = int(q.match_info["guild_id"])
        g = bot.get_guild(gid) if bot else None
        if not g or not g.me:
            return web.json_response({"ok": False, "error": "guild_not_found"}, status=404)
        ch = next((c for c in g.text_channels if c.permissions_for(g.me).create_instant_invite), None)
        if not ch:
            return web.json_response({"ok": False, "error": "no_invite_permission"}, status=403)
        try:
            inv = await ch.create_invite(max_age=3600, max_uses=1, reason="Owner dashboard")
            return web.json_response({"ok": True, "url": inv.url, "guild": g.name})
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=500)

    async def api_guild_leave(q: web.Request):
        if not _require_owner_key(q):
            return web.json_response({"ok": False, "error": "unauthorized_or_key_unset"}, status=401)
        bot = _get_bot(dash)
        gid = int(q.match_info["guild_id"])
        g = bot.get_guild(gid) if bot else None
        if not g:
            return web.json_response({"ok": False, "error": "guild_not_found"}, status=404)
        name = g.name
        try:
            await g.leave()
            return web.json_response({"ok": True, "left": name, "id": str(gid)})
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=500)

    async def owner_guilds_page(_q: web.Request):
        html = """<!doctype html><html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Quán Trà · Server</title>
<style>
body{margin:0;padding:16px;background:#1e1f22;color:#f2f3f5;font:14px/1.45 system-ui,sans-serif}
.top{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:14px}
input{flex:1;min-width:180px;padding:8px 10px;border-radius:8px;border:1px solid #3f4147;background:#2b2d31;color:#fff}
button{padding:7px 11px;border:0;border-radius:8px;background:#3f4147;color:#fff;cursor:pointer;font-size:13px}
button.p{background:#5865f2}button.d{background:#da373c}
.card{background:#2b2d31;border-radius:10px;padding:12px;margin-bottom:10px}
.m{color:#b5bac1;font-size:12px;margin:4px 0 8px}
.row{display:flex;gap:8px;flex-wrap:wrap}
#msg{margin:8px 0;color:#b5bac1;font-size:13px;word-break:break-all}
</style></head><body>
<h3 style="margin:0 0 10px">Quản lý Server</h3>
<div class="top"><input id="k" type="password" placeholder="QUANTRA_API_KEY"><button onclick="saveKey()">Lưu key</button><button onclick="load()">Tải lại</button></div>
<div id="msg"></div><div id="list"></div>
<script>
const K="qt_api_key";
const el=id=>document.getElementById(id);
el("k").value=localStorage.getItem(K)||"";
function saveKey(){localStorage.setItem(K,el("k").value.trim());el("msg").textContent="Đã lưu key.";}
async function act(url,name,ask){
  if(ask && !confirm("Cho bot rời server "+name+"?")) return;
  const r=await fetch(url,{method:"POST",headers:{"X-API-Key":localStorage.getItem(K)||""}});
  const d=await r.json();
  el("msg").textContent=d.ok?(d.url?"Invite: "+d.url:"Đã rời: "+d.left):("Lỗi: "+(d.error||r.status));
  if(d.left) load();
}
async function load(){
  const r=await fetch("/api/guilds");
  const d=await r.json();
  const gs=(d.guilds||[]).sort((a,b)=>(b.member_count||0)-(a.member_count||0));
  el("list").innerHTML=gs.map(g=>`<div class="card"><b>${g.name}</b><div class="m">ID: ${g.id} · ${g.member_count||0} mem · Owner: ${g.owner_id||"?"}</div><div class="row"><button class="p" onclick="act('/api/guild/${g.id}/invite','${g.name.replace(/'/g,"")}',false)">Tạo invite (1h)</button><button class="d" onclick="act('/api/guild/${g.id}/leave','${g.name.replace(/'/g,"")}',true)">Rời server</button></div></div>`).join("");
}
load();
</script></body></html>"""
        return web.Response(text=html, content_type="text/html")

    def _post(path: str, handler):
        if path not in existing:
            r.add_post(path, handler)
            existing.add(path)

    _get("/owner/guilds", owner_guilds_page)
    _post("/api/guild/{guild_id}/invite", api_guild_invite)
    _post("/api/guild/{guild_id}/leave", api_guild_leave)

    def _local_ram_info():
        try:
            info = {}
            with open("/proc/meminfo", "r", encoding="utf-8") as f:
                for line in f:
                    k, v = line.split(":", 1)
                    info[k.strip()] = int(v.strip().split()[0])
            tot = info.get("MemTotal", 0)
            avail = info.get("MemAvailable", 0)
            if tot > 0:
                used = tot - avail
                return {"used_mb": round(used / 1024), "total_mb": round(tot / 1024), "pct": round(used / tot * 100, 1)}
        except Exception:
            pass
        return None

    def _local_disk_info():
        import shutil
        try:
            tgt = "/storage/emulated/0" if os.path.exists("/storage/emulated/0") else "."
            du = shutil.disk_usage(tgt)
            return {
                "used_gb": round(du.used / (1024 ** 3), 2),
                "free_gb": round(du.free / (1024 ** 3), 2),
                "total_gb": round(du.total / (1024 ** 3), 2),
            }
        except Exception:
            return None

    async def api_owner_health(q: web.Request):
        if not _require_owner_key(q):
            return web.json_response({"ok": False, "error": "unauthorized_or_key_unset"}, status=401)
        bot = _get_bot(dash)
        if not bot:
            return web.json_response({"ok": False, "error": "bot_unavailable"}, status=503)

        ap_cog = bot.get_cog("OwnerAutoPilot")
        ew_cog = bot.get_cog("OwnerErrWatch")
        sys_cog = bot.get_cog("OwnerSys")
        guilds = list(getattr(bot, "guilds", []))

        # Scan cogs directory
        cogs_dir = "cogs"
        all_files = []
        if os.path.isdir(cogs_dir):
            all_files = sorted(
                fn[:-3] for fn in os.listdir(cogs_dir)
                if fn.endswith(".py") and not fn.startswith("_") and " " not in fn and fn == fn.lower()
            )
        unloaded = [c for c in all_files if f"cogs.{c}" not in bot.extensions]
        lat_ms = round(bot.latency * 1000, 1) if bot.latency else 0.0
        ram = _local_ram_info()
        disk = _local_disk_info()

        errs = []
        if ew_cog and getattr(ew_cog, "items", None):
            ordered = sorted(ew_cog.items.items(), key=lambda kv: kv[1].get("count", 0), reverse=True)[:10]
            for k, v in ordered:
                errs.append({
                    "key": k,
                    "count": v.get("count", 1),
                    "last": v.get("last", ""),
                    "msg": v.get("msg", "")[:140],
                    "hint": v.get("hint", ""),
                })

        score = 100
        insights = []
        if lat_ms > 500:
            score -= 18
            insights.append(f"Ping cao ({lat_ms} ms) — kiểm tra mạng hoặc Tailscale Funnel.")
        elif lat_ms > 300:
            score -= 8
            insights.append(f"Ping hơi cao ({lat_ms} ms), vẫn hoạt động được.")
        if unloaded:
            score -= min(25, len(unloaded) * 6)
            insights.append(f"Phát hiện {len(unloaded)} cog chưa nạp: {', '.join(unloaded[:5])}. Bấm Tự nạp cog để khôi phục.")
        if ram and ram["pct"] >= 88:
            score -= 15
            insights.append(f"RAM cao ({ram['pct']}%) — nên đóng app nền trên máy bảng hoặc restart bot.")
        elif ram and ram["pct"] >= 75:
            score -= 6
            insights.append(f"RAM đang dùng {ram['pct']}% ({ram['used_mb']}/{ram['total_mb']} MB).")
        if disk and disk["free_gb"] < 3.0:
            score -= 20
            insights.append(f"Bộ nhớ trống thấp ({disk['free_gb']} GB < 3 GB) — bấm Dọn rác ngay.")
        if errs:
            score -= min(20, len(errs) * 5)
            insights.append(f"Có {len(errs)} nhóm lỗi lệnh đang ghi nhận. Xem gợi ý nguyên nhân bên dưới.")
        if not insights:
            insights.append("Mọi chỉ số ổn định. Hệ thống tự động hóa đang vận hành bình thường.")
        score = max(0, min(100, score))

        return web.json_response({
            "ok": True,
            "score": score,
            "level": "Tốt" if score >= 85 else ("Cần chú ý" if score >= 60 else "Cảnh báo"),
            "bot": {
                "name": str(bot.user) if bot.user else None,
                "online": bot.is_ready(),
                "latency_ms": lat_ms,
                "guilds": len(guilds),
                "users": sum((g.member_count or 0) for g in guilds),
                "shards": getattr(bot, "shard_count", 1),
                "uptime_sec": int(time.time() - _BOOT_TS),
            },
            "cogs": {
                "loaded": len(all_files) - len(unloaded),
                "total": len(all_files),
                "unloaded": unloaded,
            },
            "ram": ram,
            "disk": disk,
            "errors": errs,
            "autopilot": {
                "active": bool(ap_cog and ap_cog.cfg.get("enabled")),
                "last_heal": ap_cog.last_heal if ap_cog else None,
                "last_clean": ap_cog.last_clean if ap_cog else None,
            },
            "sys_alert": bool(sys_cog and sys_cog.cfg.get("enabled")) if sys_cog else False,
            "insights": insights,
        })

    async def api_owner_action(q: web.Request):
        if not _require_owner_key(q):
            return web.json_response({"ok": False, "error": "unauthorized_or_key_unset"}, status=401)
        bot = _get_bot(dash)
        if not bot:
            return web.json_response({"ok": False, "error": "bot_unavailable"}, status=503)
        try:
            body = await q.json()
        except Exception:
            body = {}
        act = str(body.get("action", "")).strip()

        if act == "heal_cogs":
            ap_cog = bot.get_cog("OwnerAutoPilot")
            if ap_cog:
                res = await ap_cog.run_heal(force=True)
                return web.json_response({"ok": True, "action": act, "result": res})
            return web.json_response({"ok": False, "error": "autopilot_not_loaded"}, status=404)

        if act == "clean_junk":
            ap_cog = bot.get_cog("OwnerAutoPilot")
            if ap_cog:
                res = ap_cog.run_clean()
                return web.json_response({"ok": True, "action": act, "result": res})
            return web.json_response({"ok": False, "error": "autopilot_not_loaded"}, status=404)

        if act == "clear_errors":
            ew_cog = bot.get_cog("OwnerErrWatch")
            if ew_cog:
                n = len(ew_cog.items)
                ew_cog.items.clear()
                return web.json_response({"ok": True, "action": act, "cleared": n})
            return web.json_response({"ok": False, "error": "errwatch_not_loaded"}, status=404)

        if act == "reload_cog":
            name = str(body.get("cog", "")).strip().lower()
            if not name or "/" in name or ".." in name:
                return web.json_response({"ok": False, "error": "invalid_cog"}, status=400)
            ext = f"cogs.{name}"
            try:
                if ext in bot.extensions:
                    await bot.reload_extension(ext)
                else:
                    await bot.load_extension(ext)
                return web.json_response({"ok": True, "action": act, "cog": name})
            except Exception as e:
                return web.json_response({"ok": False, "error": str(e)}, status=500)

        if act == "restart_bot":
            import asyncio, sys
            async def _do_restart():
                await asyncio.sleep(1.0)
                os.execv(sys.executable, [sys.executable] + sys.argv)
            asyncio.create_task(_do_restart())
            return web.json_response({"ok": True, "action": act, "msg": "Đang khởi động lại..."})

        return web.json_response({"ok": False, "error": "unknown_action"}, status=400)

    async def owner_ai_dashboard(_q: web.Request):
        html = """<!doctype html><html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Quán Trà · Owner AI Panel</title>
<style>
:root{--bg:#1e1f22;--card:#2b2d31;--line:#3b3d44;--txt:#f2f3f5;--mut:#9ca3af;--ok:#22c55e;--warn:#f59e0b;--bad:#ef4444;--acc:#38bdf8}
*{box-sizing:border-box}
body{margin:0;padding:16px;background:var(--bg);color:var(--txt);font:14px/1.45 system-ui,-apple-system,sans-serif}
.wrap{max-width:980px;margin:0 auto}
.top{display:flex;gap:8px;flex-wrap:wrap;align-items:center;justify-content:space-between;margin-bottom:14px}
.auth{display:flex;gap:6px;flex-wrap:wrap;align-items:center;width:100%}
input{flex:1;min-width:160px;padding:8px 10px;border-radius:8px;border:1px solid var(--line);background:var(--card);color:#fff}
button,a.btn{padding:8px 12px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--txt);cursor:pointer;font-size:13px;text-decoration:none;display:inline-flex;align-items:center;gap:6px}
button.p{background:#f2f3f5;color:#1e1f22;border-color:#f2f3f5;font-weight:600}
button.d{color:#fca5a5;border-color:rgba(239,68,68,.4)}
button:hover{filter:brightness(1.08)}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:10px;margin-bottom:12px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px}
.k{font-size:12px;color:var(--mut)}
.v{font-size:22px;font-weight:700;margin-top:4px;font-variant-numeric:tabular-nums}
.sub{font-size:12px;color:var(--mut);margin-top:4px}
.row{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}
.badge{padding:3px 9px;border-radius:999px;font-size:12px;font-weight:600;border:1px solid var(--line)}
.b-ok{color:var(--ok);border-color:rgba(34,197,94,.4)}
.b-warn{color:var(--warn);border-color:rgba(245,158,11,.4)}
.b-bad{color:var(--bad);border-color:rgba(239,68,68,.4)}
ul.ins{margin:8px 0 0;padding-left:18px;color:var(--txt)}
ul.ins li{margin:4px 0}
.err-item{padding:9px 10px;border:1px solid var(--line);border-radius:8px;background:var(--bg);margin-top:8px}
.err-h{font-size:13px;font-weight:600;color:#fca5a5}
.err-m{font-size:12px;color:var(--mut);margin-top:3px;word-break:break-word}
#msg{font-size:12.5px;color:var(--acc);margin:6px 0 10px;min-height:18px}
</style></head><body><div class="wrap">
<div class="top">
  <div><b style="font-size:17px">Owner AI Control</b> <span id="lvl" class="badge">Chưa kết nối</span></div>
  <div class="row" style="margin:0"><a class="btn" href="/owner/music">Nhạc</a><a class="btn" href="/owner/3d">Sơ đồ 3D</a><a class="btn" href="/owner/guilds">Quản lý Server</a><button onclick="load()">Làm mới</button></div>
</div>
<div class="auth">
  <input id="k" type="password" placeholder="Nhập QUANTRA_API_KEY để mở khóa điều khiển">
  <button class="p" onclick="saveKey()">Lưu key</button>
</div>
<div id="msg"></div>

<div class="grid">
  <div class="card"><div class="k">Điểm sức khoẻ</div><div id="sScore" class="v">--</div><div id="sBot" class="sub">--</div></div>
  <div class="card"><div class="k">Ping & Shard</div><div id="sPing" class="v">--</div><div id="sUp" class="sub">--</div></div>
  <div class="card"><div class="k">Cog & Tự động hoá</div><div id="sCog" class="v">--</div><div id="sAp" class="sub">--</div></div>
  <div class="card"><div class="k">RAM & Bộ nhớ</div><div id="sRam" class="v">--</div><div id="sDisk" class="sub">--</div></div>
</div>

<div class="card" style="margin-bottom:12px">
  <div class="k">Phân tích tự động & gợi ý xử lý</div>
  <ul id="insList" class="ins"><li>Nhập key rồi bấm Lưu key để tải dữ liệu live.</li></ul>
  <div class="row">
    <button class="p" onclick="act('heal_cogs')">Tự nạp cog rơi</button>
    <button onclick="act('clean_junk')">Dọn rác tạm</button>
    <button onclick="act('clear_errors')">Xoá bộ đếm lỗi</button>
    <button class="d" onclick="act('restart_bot',true)">Restart bot</button>
  </div>
</div>

<div class="card">
  <div class="k">Lỗi lệnh đã gom gần đây</div>
  <div id="errBox" class="sub" style="margin-top:6px">Chưa có dữ liệu.</div>
</div>
</div>
<script>
const K="qt_api_key";
const el=id=>document.getElementById(id);
el("k").value=localStorage.getItem(K)||"";
function fmtUp(s){const d=Math.floor(s/86400),h=Math.floor((s%86400)/3600),m=Math.floor((s%3600)/60);return (d?d+"d ":"")+h+"h "+m+"m";}
function saveKey(){localStorage.setItem(K,el("k").value.trim());el("msg").textContent="Đã lưu key.";load();}
async function act(action,ask){
  if(ask && !confirm("Khởi động lại toàn bộ bot?")) return;
  el("msg").textContent="Đang chạy "+action+"...";
  const r=await fetch("/api/owner/action",{method:"POST",headers:{"Content-Type":"application/json","X-API-Key":localStorage.getItem(K)||""},body:JSON.stringify({action})});
  const d=await r.json();
  el("msg").textContent=d.ok?("Xong: "+JSON.stringify(d.result||d.cleared||d.msg||"OK")):("Lỗi: "+(d.error||r.status));
  setTimeout(load,800);
}
async function load(){
  const key=localStorage.getItem(K)||"";
  if(!key){return;}
  try{
    const r=await fetch("/api/owner/health",{headers:{"X-API-Key":key}});
    const d=await r.json();
    if(!d.ok){el("lvl").textContent="Sai key";el("lvl").className="badge b-bad";el("msg").textContent="Lỗi: "+(d.error||r.status);return;}
    el("sScore").textContent=d.score+"/100";
    el("lvl").textContent=d.level;
    el("lvl").className="badge "+(d.score>=85?"b-ok":d.score>=60?"b-warn":"b-bad");
    el("sBot").textContent=(d.bot.guilds||0)+" server · "+(d.bot.users||0)+" mem";
    el("sPing").textContent=(d.bot.latency_ms||0)+" ms";
    el("sUp").textContent=(d.bot.shards||1)+" shard · Uptime "+fmtUp(d.bot.uptime_sec||0);
    el("sCog").textContent=d.cogs.loaded+"/"+d.cogs.total;
    el("sAp").textContent="Autopilot: "+(d.autopilot.active?"Bật":"Tắt");
    el("sRam").textContent=d.ram?(d.ram.pct+"%"):"?";
    el("sDisk").textContent=d.disk?("Trống "+d.disk.free_gb+" GB"):"?";
    el("insList").innerHTML=(d.insights||[]).map(x=>"<li>"+x+"</li>").join("");
    el("errBox").innerHTML=(d.errors&&d.errors.length)?d.errors.map(e=>`<div class="err-item"><div class="err-h">x${e.count} · ${e.key} (${e.last})</div><div class="err-m">${e.msg}</div><div class="err-m" style="color:#f2f3f5">→ ${e.hint}</div></div>`).join(""):"Không ghi nhận lỗi code nào.";
  }catch(e){el("msg").textContent="Không kết nối được API.";}
}
load();
setInterval(load,15000);
</script></body></html>"""
        return web.Response(text=html, content_type="text/html")

    _get("/owner/ai", owner_ai_dashboard)
    _get("/api/owner/health", api_owner_health)
    _post("/api/owner/action", api_owner_action)

    _music_sleep_tasks = {}

    async def api_music_control(q: web.Request):
        if not _require_owner_key(q):
            return web.json_response({"ok": False, "error": "unauthorized_or_key_unset"}, status=401)
        bot = _get_bot(dash)
        try:
            gid = int(q.match_info["guild_id"])
        except ValueError:
            return web.json_response({"ok": False, "error": "invalid_guild_id"}, status=400)
        cog = bot.get_cog("MusicCog") if bot else None
        g = bot.get_guild(gid) if bot else None
        if not g:
            return web.json_response({"ok": False, "error": "guild_not_found"}, status=404)
        players = getattr(cog, "players", {}) or {} if cog else {}
        player = players.get(gid)
        vc = getattr(player, "vc", None) if player else g.voice_client

        try:
            body = await q.json()
        except Exception:
            body = {}
        act = str(body.get("action", "")).strip()

        if act == "pause_resume":
            if not vc:
                return web.json_response({"ok": False, "error": "not_in_voice"}, status=400)
            if vc.is_playing():
                vc.pause()
                return web.json_response({"ok": True, "action": act, "paused": True})
            elif vc.is_paused():
                vc.resume()
                return web.json_response({"ok": True, "action": act, "paused": False})
            return web.json_response({"ok": False, "error": "nothing_playing"}, status=400)

        if act == "skip":
            if not vc:
                return web.json_response({"ok": False, "error": "not_in_voice"}, status=400)
            vc.stop()
            return web.json_response({"ok": True, "action": act})

        if act == "stop":
            if player and getattr(player, "queue", None) is not None:
                try:
                    player.queue.clear()
                except Exception:
                    pass
            if vc:
                try:
                    vc.stop()
                except Exception:
                    pass
                if body.get("leave", True):
                    try:
                        await vc.disconnect(force=True)
                    except Exception:
                        pass
            return web.json_response({"ok": True, "action": act})

        if act == "loop":
            if not player:
                return web.json_response({"ok": False, "error": "no_player"}, status=400)
            cur_loop = getattr(player, "loop", False)
            if isinstance(cur_loop, bool):
                new_loop = not cur_loop
            elif str(cur_loop).lower() in ("off", "none", ""):
                new_loop = True
            else:
                new_loop = False
            try:
                player.loop = new_loop
            except Exception as e:
                return web.json_response({"ok": False, "error": str(e)}, status=500)
            return web.json_response({"ok": True, "action": act, "loop": new_loop})

        if act == "shuffle":
            import random
            if not player or not getattr(player, "queue", None):
                return web.json_response({"ok": False, "error": "queue_empty"}, status=400)
            try:
                ql = list(player.queue)
                random.shuffle(ql)
                if hasattr(player.queue, "clear") and hasattr(player.queue, "extend"):
                    player.queue.clear()
                    player.queue.extend(ql)
                else:
                    player.queue = ql
                return web.json_response({"ok": True, "action": act, "queue_size": len(ql)})
            except Exception as e:
                return web.json_response({"ok": False, "error": str(e)}, status=500)

        if act == "volume":
            try:
                vol_pct = max(0, min(150, int(body.get("value", 50))))
            except (TypeError, ValueError):
                return web.json_response({"ok": False, "error": "invalid_volume"}, status=400)
            vol_f = vol_pct / 100.0
            if player is not None:
                try:
                    player.volume = vol_f
                except Exception:
                    pass
            if vc and getattr(vc, "source", None) is not None and hasattr(vc.source, "volume"):
                try:
                    vc.source.volume = vol_f
                except Exception:
                    pass
            return web.json_response({"ok": True, "action": act, "volume_pct": vol_pct})

        if act == "sleep":
            import asyncio
            try:
                mins = int(body.get("minutes", 0))
            except (TypeError, ValueError):
                mins = 0
            old = _music_sleep_tasks.pop(gid, None)
            if old and not old.done():
                old.cancel()
            if mins <= 0:
                return web.json_response({"ok": True, "action": act, "minutes": 0, "msg": "Đã tắt hẹn giờ ngủ"})
            mins = min(360, mins)
            async def _sleep_leave():
                await asyncio.sleep(mins * 60)
                v = g.voice_client
                if v:
                    try:
                        v.stop()
                        await v.disconnect(force=True)
                    except Exception:
                        pass
                _music_sleep_tasks.pop(gid, None)
            _music_sleep_tasks[gid] = asyncio.create_task(_sleep_leave())
            return web.json_response({"ok": True, "action": act, "minutes": mins, "msg": f"Tự tắt sau {mins} phút"})

        return web.json_response({"ok": False, "error": "unknown_action"}, status=400)

    async def owner_music_page(_q: web.Request):
        html = """<!doctype html><html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Quán Trà · Điều khiển Nhạc</title>
<style>
:root{--bg:#1e1f22;--card:#2b2d31;--card2:#232428;--line:#3b3d44;--txt:#f2f3f5;--mut:#9ca3af;--blue:#5865f2;--red:#da373c;--green:#23a55a}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
body{margin:0;padding:16px;background:var(--bg);color:var(--txt);font:14px/1.45 system-ui,-apple-system,sans-serif}
.wrap{max-width:560px;margin:0 auto}
.top{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-bottom:12px}
.nav a{padding:6px 10px;border-radius:8px;border:1px solid var(--line);background:var(--card);color:var(--txt);text-decoration:none;font-size:12.5px}
.row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
select,input[type=password]{flex:1;min-width:140px;padding:9px 10px;border-radius:8px;border:1px solid var(--line);background:var(--card);color:var(--txt);font-size:13.5px}
button{border:1px solid var(--line);background:var(--card);color:var(--txt);padding:9px 13px;border-radius:8px;cursor:pointer;font-size:13px;font-weight:600;transition:transform .08s,filter .12s}
button:active{transform:scale(.95)}
button:hover{filter:brightness(1.1)}
button.blue{background:var(--blue);border-color:var(--blue);color:#fff}
button.red{background:var(--red);border-color:var(--red);color:#fff}
button.green{background:var(--green);border-color:var(--green);color:#fff}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px;margin-top:12px}
.np{border-left:4px solid var(--blue);background:var(--card2);border-radius:8px;padding:12px 14px}
.np-tag{font-size:12px;color:#b5bac1;font-weight:600}
.np-title{font-size:16px;font-weight:700;margin:4px 0 8px;color:#93c5fd;word-break:break-word}
.meta{display:flex;gap:18px;font-size:12.5px;color:#b5bac1;flex-wrap:wrap}
.meta b{display:block;color:var(--txt);font-size:13px;margin-top:2px}
.ctrl-grid{display:grid;grid-template-columns:repeat(5,1fr);gap:8px;margin-top:12px}
.ctrl-grid button{padding:11px 4px;font-size:17px}
.ctrl-row2{display:flex;gap:8px;margin-top:8px;flex-wrap:wrap}
.vol-wrap{margin-top:14px;padding-top:12px;border-top:1px solid var(--line)}
.vol-head{display:flex;justify-content:space-between;font-size:12.5px;color:#b5bac1;margin-bottom:6px}
input[type=range]{width:100%;accent-color:var(--blue);cursor:pointer}
.presets{display:flex;gap:6px;margin-top:8px;flex-wrap:wrap}
.presets button{padding:5px 10px;font-size:12px;background:var(--card2)}
.q-item{padding:7px 9px;border-radius:7px;background:var(--card2);border:1px solid var(--line);margin-top:6px;font-size:12.5px;display:flex;justify-content:space-between;gap:8px}
#msg{font-size:12.5px;color:#93c5fd;min-height:18px;margin-top:8px}
</style></head><body><div class="wrap">
<div class="top">
  <b style="font-size:16px">Điều khiển Nhạc · Quán Trà</b>
  <div class="nav row"><a href="/owner/ai">AI Panel</a><a href="/owner/guilds">Server</a></div>
</div>

<div class="row">
  <select id="guildSel"><option value="">Đang tải server...</option></select>
  <button onclick="loadGuilds()">Tải lại</button>
</div>
<div class="row" style="margin-top:8px">
  <input id="apiKey" type="password" placeholder="QUANTRA_API_KEY">
  <button class="blue" onclick="saveKey()">Lưu key</button>
</div>

<div class="card">
  <div class="np">
    <div class="np-tag" id="npStatus">Đang phát</div>
    <div class="np-title" id="npTitle">Chưa chọn server hoặc không phát nhạc</div>
    <div class="meta">
      <div>Thời lượng<b id="npDur">--:--</b></div>
      <div>Hàng đợi<b id="npQ">0 bài</b></div>
      <div>Loop<b id="npLoop">Tắt</b></div>
    </div>
  </div>

  <div class="ctrl-grid">
    <button class="blue" onclick="ctrl('pause_resume')" title="Phát / Tạm dừng">⏯️</button>
    <button class="blue" onclick="ctrl('skip')" title="Bỏ qua">⏭️</button>
    <button id="btnLoop" onclick="ctrl('loop')" title="Lặp lại">🔁</button>
    <button onclick="ctrl('shuffle')" title="Trộn bài">🔀</button>
    <button class="red" onclick="ctrl('stop')" title="Dừng & rời phòng">⏹️</button>
  </div>

  <div class="ctrl-row2">
    <button onclick="toggleQueue()">📜 Hàng đợi</button>
    <button class="green" onclick="sleepTimer(30)">🌙 Ngủ 30p</button>
    <button onclick="sleepTimer(60)">60p</button>
    <button onclick="sleepTimer(0)">Huỷ hẹn</button>
  </div>

  <div class="vol-wrap">
    <div class="vol-head"><span>Âm lượng</span><b id="volTxt">100%</b></div>
    <input id="volRange" type="range" min="0" max="150" value="100" oninput="el('volTxt').textContent=this.value+'%'" onchange="setVol(this.value)">
    <div class="presets">
      <button onclick="setVol(15)">15% (ngủ)</button>
      <button onclick="setVol(30)">30%</button>
      <button onclick="setVol(50)">50%</button>
      <button onclick="setVol(80)">80%</button>
      <button onclick="setVol(100)">100%</button>
    </div>
  </div>
  <div id="msg"></div>
</div>

<div id="qCard" class="card" style="display:none">
  <div style="font-size:12.5px;font-weight:600;color:#b5bac1">Hàng đợi sắp phát</div>
  <div id="qList" style="margin-top:6px;font-size:12.5px;color:#9ca3af">Trống.</div>
</div>
</div>
<script>
const K="qt_api_key";
const el=id=>document.getElementById(id);
el("apiKey").value=localStorage.getItem(K)||"";
let lastVolDrag=0;
function saveKey(){localStorage.setItem(K,el("apiKey").value.trim());el("msg").textContent="Đã lưu key.";}
function fmtDur(s){if(!s||isNaN(s))return "--:--";s=Math.floor(s);const m=Math.floor(s/60),r=s%60;return m+":"+String(r).padStart(2,"0");}
function toggleQueue(){const c=el("qCard");c.style.display=c.style.display==="none"?"block":"none";}
async function loadGuilds(){
  try{
    const r=await fetch("/api/guilds");
    const d=await r.json();
    const gs=(d.guilds||[]).sort((a,b)=>(b.member_count||0)-(a.member_count||0));
    el("guildSel").innerHTML=gs.map(g=>`<option value="${g.id}">${g.name} (${g.member_count||0} mem)</option>`).join("");
    pollMusic();
  }catch(e){el("msg").textContent="Không tải được danh sách server.";}
}
async function pollMusic(){
  const gid=el("guildSel").value;
  if(!gid)return;
  try{
    const r=await fetch("/api/music/"+gid);
    const d=await r.json();
    if(!d.ok){el("npStatus").textContent="Lỗi";return;}
    el("npStatus").textContent=d.paused?"Tạm dừng":(d.playing?"Đang phát":"Không phát nhạc");
    el("npTitle").textContent=(d.current&&d.current.title)?d.current.title:"Chưa có bài nào đang phát";
    el("npDur").textContent=(d.current&&d.current.duration)?fmtDur(d.current.duration):"--:--";
    el("npQ").textContent=(d.queue_size||0)+" bài";
    const lp=d.loop;
    el("npLoop").textContent=lp?(typeof lp==="boolean"?"Bật":String(lp)):"Tắt";
    el("btnLoop").classList.toggle("blue",!!lp && String(lp).toLowerCase()!=="off");
    if(d.volume!=null && Date.now()-lastVolDrag>1500){
      const vp=d.volume<=2?Math.round(d.volume*100):Math.round(d.volume);
      el("volRange").value=vp;el("volTxt").textContent=vp+"%";
    }
    const qs=d.queue||[];
    el("qList").innerHTML=qs.length?qs.map((t,i)=>`<div class="q-item"><span>${i+1}. ${t.title||"?"}</span><span style="color:#9ca3af">${fmtDur(t.duration)}</span></div>`).join(""):"Hàng đợi trống.";
  }catch(e){}
}
async function ctrl(action,extra){
  const gid=el("guildSel").value;
  if(!gid)return;
  const r=await fetch("/api/music/"+gid+"/control",{method:"POST",headers:{"Content-Type":"application/json","X-API-Key":localStorage.getItem(K)||""},body:JSON.stringify(Object.assign({action},extra||{}))});
  const d=await r.json();
  el("msg").textContent=d.ok?(d.msg||("Đã chạy: "+action)):("Lỗi: "+(d.error||r.status));
  setTimeout(pollMusic,350);
}
function setVol(v){lastVolDrag=Date.now();v=Number(v);el("volRange").value=v;el("volTxt").textContent=v+"%";ctrl("volume",{value:v});}
function sleepTimer(mins){ctrl("sleep",{minutes:mins});}
el("guildSel").addEventListener("change",pollMusic);
loadGuilds();
setInterval(pollMusic,3000);
</script></body></html>"""
        return web.Response(text=html, content_type="text/html")

    _get("/owner/music", owner_music_page)
    _post("/api/music/{guild_id}/control", api_music_control)


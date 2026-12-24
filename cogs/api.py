from __future__ import annotations

import asyncio
import json
import os
import platform
import random
import secrets
import shutil
import socket
import time
from typing import Optional

import discord
from aiohttp import web
from discord import app_commands
from discord.ext import commands

OWNER_ID = 1278867909229285448
API_PORT = int(os.getenv("BOT_API_PORT", "8080"))
API_CONFIG_FILE = os.path.join("json", "bot_api_config.json")

FUN_BOI = [
    "Chắc chắn luôn!",
    "Tỉ lệ thành công cao ngất ngưởng.",
    "Làm đi, không thử sao biết!",
    "Hên xui 50/50, tung đồng xu đi.",
    "Chưa rõ đâu, hỏi lại sau nhé.",
    "Khó đấy, nên cân nhắc kỹ lại.",
    "Không nha, đừng cố chấp kẻo tiếc.",
]

FUN_QUOTES = [
    "Hôm nay làm việc ít thôi, dành sức mai làm tiếp.",
    "Uống một ngụm nước đi rồi làm tiếp cho tỉnh táo.",
    "Cái gì khó quá thì... lưu lại mai tính.",
    "Chậm mà chắc còn hơn nhanh mà lỗi.",
    "Mỗi ngày một commit nhỏ là bot xịn dần thôi.",
]


def _get_local_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def _read_proc_meminfo() -> Optional[dict]:
    try:
        if not os.path.exists("/proc/meminfo"):
            return None
        info: dict[str, int] = {}
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                if ":" not in line:
                    continue
                k, v = line.split(":", 1)
                parts = v.strip().split()
                if parts and parts[0].isdigit():
                    info[k] = int(parts[0]) * 1024
        total = info.get("MemTotal", 0)
        if total <= 0:
            return None
        avail = info.get("MemAvailable", info.get("MemFree", 0))
        used = max(0, total - avail)
        return {
            "total_mb": round(total / (1024 * 1024), 1),
            "used_mb": round(used / (1024 * 1024), 1),
            "percent": round(used / total * 100.0, 1),
        }
    except Exception:
        return None



class APILinkView(discord.ui.View):
    def __init__(self, cog: "BotAPICog"):
        super().__init__(timeout=180)
        self.cog = cog

    @discord.ui.button(label="Xem link API (riêng tư)", emoji="🔑", style=discord.ButtonStyle.primary)
    async def show_link(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self.cog._is_owner(interaction.user.id):
            return await interaction.response.send_message(
                "❌ Chỉ Owner mới xem được link API.", ephemeral=True
            )
        await interaction.response.send_message(
            self.cog._build_private_link_text(), ephemeral=True
        )


class BotAPICog(commands.Cog, name="BotAPI"):
    """REST API đa năng cho bot Quán Trà (bảo vệ bằng API Key)."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        if not hasattr(bot, "_start_time"):
            bot._start_time = time.time()
        self.api_key: str = os.getenv("BOT_API_KEY", "")
        self.enabled: bool = True
        self._runner: Optional[web.AppRunner] = None
        self._error: Optional[str] = None
        self._load_config()
        if not self.api_key:
            self.api_key = secrets.token_urlsafe(24)
            self._save_config()

    def _is_owner(self, user_id: int) -> bool:
        if user_id == OWNER_ID:
            return True
        if self.bot.owner_id is not None and user_id == self.bot.owner_id:
            return True
        if self.bot.owner_ids is not None and user_id in self.bot.owner_ids:
            return True
        return False

    def _load_config(self):
        if os.path.exists(API_CONFIG_FILE):
            try:
                with open(API_CONFIG_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    if not self.api_key and data.get("api_key"):
                        self.api_key = str(data["api_key"])
                    if "enabled" in data:
                        self.enabled = bool(data["enabled"])
            except Exception:
                pass

    def _save_config(self):
        os.makedirs("json", exist_ok=True)
        try:
            if shutil.disk_usage(".").free < 65536:
                return
            tmp = API_CONFIG_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"api_key": self.api_key, "enabled": self.enabled}, f, indent=2)
            os.replace(tmp, API_CONFIG_FILE)
        except Exception:
            pass

    def _extract_key(self, request: web.Request) -> str:
        auth = request.headers.get("Authorization", "")
        if auth.lower().startswith("bearer "):
            return auth[7:].strip()
        x_key = request.headers.get("X-API-Key", "")
        if x_key:
            return x_key.strip()
        return request.query.get("key", "").strip()

    def _check_auth(self, request: web.Request) -> Optional[web.Response]:
        if not self.enabled:
            return web.json_response({"ok": False, "error": "api_disabled"}, status=503)
        provided = self._extract_key(request)
        if not provided or not secrets.compare_digest(provided, self.api_key):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        return None

    async def _read_json(self, request: web.Request) -> dict:
        try:
            body = await request.json()
            return body if isinstance(body, dict) else {}
        except Exception:
            return {}

    def _get_guild(self, gid_raw: str) -> Optional[discord.Guild]:
        if not gid_raw.isdigit():
            return None
        return self.bot.get_guild(int(gid_raw))

    async def _get_channel(self, cid_raw: str):
        if not cid_raw.isdigit():
            return None
        ch = self.bot.get_channel(int(cid_raw))
        if ch is None:
            try:
                ch = await self.bot.fetch_channel(int(cid_raw))
            except discord.HTTPException:
                return None
        return ch

    # ==================== SYSTEM & BOT ====================

    async def ep_health(self, request: web.Request) -> web.Response:
        return web.json_response({
            "ok": True,
            "service": "quantra-bot-api",
            "uptime_seconds": int(time.time() - getattr(self.bot, "_start_time", time.time())),
        })

    async def ep_endpoints(self, request: web.Request) -> web.Response:
        err = self._check_auth(request)
        if err:
            return err
        return web.json_response({
            "ok": True,
            "endpoints": [
                "GET  /api/health",
                "GET  /api/endpoints",
                "GET  /api/status",
                "GET  /api/cogs",
                "GET  /api/commands",
                "POST /api/reload",
                "POST /api/presence",
                "GET  /api/guilds",
                "GET  /api/guilds/{guild_id}",
                "GET  /api/guilds/{guild_id}/channels",
                "GET  /api/guilds/{guild_id}/roles",
                "GET  /api/guilds/{guild_id}/members?limit=50",
                "POST /api/guilds/{guild_id}/kick",
                "POST /api/guilds/{guild_id}/ban",
                "POST /api/guilds/{guild_id}/unban",
                "POST /api/guilds/{guild_id}/role/add",
                "POST /api/guilds/{guild_id}/role/remove",
                "POST /api/channels/create",
                "POST /api/channels/lockdown",
                "GET  /api/channels/{channel_id}/messages?limit=20",
                "DELETE /api/channels/{channel_id}/messages/{message_id}",
                "POST /api/channels/{channel_id}/purge",
                "GET  /api/users/{user_id}",
                "POST /api/send",
                "POST /api/dm",
                "GET  /api/economy/top?limit=10",
                "GET  /api/economy/{user_id}",
                "POST /api/economy/set",
                "POST /api/economy/add",
                "GET  /api/fun/quote",
                "GET  /api/fun/8ball?q=...",
            ],
        })

    async def ep_status(self, request: web.Request) -> web.Response:
        err = self._check_auth(request)
        if err:
            return err
        now = time.time()
        start_time = getattr(self.bot, "_start_time", now)
        du = shutil.disk_usage(".")
        load_avg = list(os.getloadavg()) if hasattr(os, "getloadavg") else None
        return web.json_response({
            "ok": True,
            "bot": {
                "name": str(self.bot.user) if self.bot.user else None,
                "id": str(self.bot.user.id) if self.bot.user else None,
                "uptime_seconds": int(now - start_time),
                "ping_ms": round(self.bot.latency * 1000),
                "guilds": len(self.bot.guilds),
                "users": sum((g.member_count or 0) for g in self.bot.guilds),
                "cogs": len(self.bot.cogs),
                "commands": len(self.bot.commands),
            },
            "system": {
                "os": f"{platform.system()} {platform.machine()}",
                "python": platform.python_version(),
                "discord_py": discord.__version__,
                "ram": _read_proc_meminfo(),
                "disk": {
                    "total_gb": round(du.total / (1024 ** 3), 2),
                    "used_gb": round(du.used / (1024 ** 3), 2),
                    "free_gb": round(du.free / (1024 ** 3), 2),
                    "percent": round(du.used / du.total * 100.0, 1) if du.total else 0.0,
                },
                "load_avg": load_avg,
            },
        })

    async def ep_cogs(self, request: web.Request) -> web.Response:
        err = self._check_auth(request)
        if err:
            return err
        return web.json_response({
            "ok": True,
            "cogs": sorted(self.bot.cogs.keys()),
            "extensions": sorted(self.bot.extensions.keys()),
        })

    async def ep_commands(self, request: web.Request) -> web.Response:
        err = self._check_auth(request)
        if err:
            return err
        cmds = sorted(
            [
                {
                    "name": c.name,
                    "aliases": list(c.aliases),
                    "cog": c.cog_name,
                    "help": (c.short_doc or "").strip(),
                }
                for c in self.bot.commands
            ],
            key=lambda x: x["name"],
        )
        return web.json_response({"ok": True, "count": len(cmds), "commands": cmds})

    async def ep_reload_cog(self, request: web.Request) -> web.Response:
        err = self._check_auth(request)
        if err:
            return err
        body = await self._read_json(request)
        cog_name = str(body.get("cog", "")).strip()
        if not cog_name:
            return web.json_response({"ok": False, "error": "missing_cog"}, status=400)

        if cog_name.lower() == "all":
            ok, fail = [], []
            for ext in list(self.bot.extensions.keys()):
                try:
                    await self.bot.reload_extension(ext)
                    ok.append(ext)
                except Exception as e:
                    fail.append(f"{ext}: {e}")
            return web.json_response({"ok": True, "reloaded": ok, "failed": fail})

        ext = cog_name if cog_name.startswith("cogs.") else f"cogs.{cog_name}"
        try:
            if ext in self.bot.extensions:
                await self.bot.reload_extension(ext)
                return web.json_response({"ok": True, "action": "reloaded", "extension": ext})
            await self.bot.load_extension(ext)
            return web.json_response({"ok": True, "action": "loaded", "extension": ext})
        except Exception as e:
            return web.json_response({"ok": False, "error": f"{type(e).__name__}: {e}"}, status=500)

    async def ep_presence(self, request: web.Request) -> web.Response:
        err = self._check_auth(request)
        if err:
            return err
        body = await self._read_json(request)
        status_raw = str(body.get("status", "online")).lower()
        status_map = {
            "online": discord.Status.online,
            "idle": discord.Status.idle,
            "dnd": discord.Status.dnd,
            "offline": discord.Status.invisible,
        }
        status = status_map.get(status_raw, discord.Status.online)
        act_type = str(body.get("type", "streaming")).lower()
        text = str(body.get("text", "")).strip()
        url = str(body.get("url", "https://www.twitch.tv/discord")).strip()

        activity = None
        if text:
            if act_type == "streaming":
                activity = discord.Streaming(name=text, url=url)
            elif act_type == "listening":
                activity = discord.Activity(type=discord.ActivityType.listening, name=text)
            elif act_type == "watching":
                activity = discord.Activity(type=discord.ActivityType.watching, name=text)
            else:
                activity = discord.Game(name=text)

        try:
            await self.bot.change_presence(status=status, activity=activity)
            return web.json_response({"ok": True, "status": status_raw, "type": act_type, "text": text})
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=500)

    # ==================== GUILDS, CHANNELS, ROLES, USERS ====================

    async def ep_guilds(self, request: web.Request) -> web.Response:
        err = self._check_auth(request)
        if err:
            return err
        items = [
            {
                "id": str(g.id),
                "name": g.name,
                "member_count": g.member_count,
                "owner_id": str(g.owner_id) if g.owner_id else None,
            }
            for g in self.bot.guilds
        ]
        return web.json_response({"ok": True, "count": len(items), "guilds": items})

    async def ep_guild_detail(self, request: web.Request) -> web.Response:
        err = self._check_auth(request)
        if err:
            return err
        g = self._get_guild(request.match_info.get("guild_id", ""))
        if not g:
            return web.json_response({"ok": False, "error": "guild_not_found"}, status=404)
        return web.json_response({
            "ok": True,
            "guild": {
                "id": str(g.id),
                "name": g.name,
                "owner_id": str(g.owner_id) if g.owner_id else None,
                "member_count": g.member_count,
                "channels": len(g.channels),
                "roles": len(g.roles),
                "boost_level": g.premium_tier,
                "boosts": g.premium_subscription_count,
                "created_at": g.created_at.isoformat(),
                "icon_url": g.icon.url if g.icon else None,
            },
        })

    async def ep_guild_channels(self, request: web.Request) -> web.Response:
        err = self._check_auth(request)
        if err:
            return err
        g = self._get_guild(request.match_info.get("guild_id", ""))
        if not g:
            return web.json_response({"ok": False, "error": "guild_not_found"}, status=404)
        items = [
            {
                "id": str(c.id),
                "name": c.name,
                "type": str(c.type),
                "category_id": str(c.category_id) if getattr(c, "category_id", None) else None,
            }
            for c in g.channels
        ]
        return web.json_response({"ok": True, "count": len(items), "channels": items})

    async def ep_guild_roles(self, request: web.Request) -> web.Response:
        err = self._check_auth(request)
        if err:
            return err
        g = self._get_guild(request.match_info.get("guild_id", ""))
        if not g:
            return web.json_response({"ok": False, "error": "guild_not_found"}, status=404)
        items = [
            {
                "id": str(r.id),
                "name": r.name,
                "color": str(r.color),
                "members": len(r.members),
                "position": r.position,
            }
            for r in sorted(g.roles, key=lambda x: x.position, reverse=True)
        ]
        return web.json_response({"ok": True, "count": len(items), "roles": items})

    async def ep_guild_members(self, request: web.Request) -> web.Response:
        err = self._check_auth(request)
        if err:
            return err
        g = self._get_guild(request.match_info.get("guild_id", ""))
        if not g:
            return web.json_response({"ok": False, "error": "guild_not_found"}, status=404)
        try:
            limit = max(1, min(200, int(request.query.get("limit", "50"))))
        except ValueError:
            limit = 50
        items = [
            {
                "id": str(m.id),
                "name": str(m),
                "display_name": m.display_name,
                "bot": m.bot,
                "joined_at": m.joined_at.isoformat() if m.joined_at else None,
            }
            for m in g.members[:limit]
        ]
        return web.json_response({"ok": True, "count": len(items), "members": items})

    async def ep_user_info(self, request: web.Request) -> web.Response:
        err = self._check_auth(request)
        if err:
            return err
        uid_raw = request.match_info.get("user_id", "").strip()
        if not uid_raw.isdigit():
            return web.json_response({"ok": False, "error": "invalid_user_id"}, status=400)
        try:
            u = self.bot.get_user(int(uid_raw)) or await self.bot.fetch_user(int(uid_raw))
            return web.json_response({
                "ok": True,
                "user": {
                    "id": str(u.id),
                    "name": u.name,
                    "display_name": u.display_name,
                    "bot": u.bot,
                    "avatar_url": u.display_avatar.url if u.display_avatar else None,
                    "created_at": u.created_at.isoformat(),
                },
            })
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=404)

    async def ep_create_channel(self, request: web.Request) -> web.Response:
        err = self._check_auth(request)
        if err:
            return err
        body = await self._read_json(request)
        g = self._get_guild(str(body.get("guild_id", "")).strip())
        if not g:
            return web.json_response({"ok": False, "error": "guild_not_found"}, status=404)
        name = str(body.get("name", "")).strip()
        if not name:
            return web.json_response({"ok": False, "error": "missing_name"}, status=400)
        ctype = str(body.get("type", "text")).lower()
        cat_raw = str(body.get("category_id", "")).strip()
        category = g.get_channel(int(cat_raw)) if cat_raw.isdigit() else None
        if category is not None and not isinstance(category, discord.CategoryChannel):
            category = None
        try:
            if ctype == "voice":
                ch = await g.create_voice_channel(name=name, category=category)
            elif ctype == "category":
                ch = await g.create_category(name=name)
            else:
                ch = await g.create_text_channel(name=name, category=category)
            return web.json_response({"ok": True, "id": str(ch.id), "name": ch.name, "type": ctype})
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=500)

    async def ep_lockdown(self, request: web.Request) -> web.Response:
        err = self._check_auth(request)
        if err:
            return err
        body = await self._read_json(request)
        g = self._get_guild(str(body.get("guild_id", "")).strip())
        if not g:
            return web.json_response({"ok": False, "error": "guild_not_found"}, status=404)
        owner_member = g.get_member(OWNER_ID) or (g.get_member(self.bot.owner_id) if self.bot.owner_id else None)
        ok, fail = 0, 0
        for ch in g.channels:
            try:
                ow = ch.overwrites_for(g.default_role)
                ow.view_channel = False
                await ch.set_permissions(g.default_role, overwrite=ow)
                await ch.set_permissions(g.me, view_channel=True)
                if owner_member:
                    await ch.set_permissions(owner_member, view_channel=True)
                ok += 1
            except Exception:
                fail += 1
            await asyncio.sleep(0.25)
        return web.json_response({"ok": True, "locked": ok, "failed": fail})

    # ==================== MESSAGING & MODERATION ====================

    async def ep_send_message(self, request: web.Request) -> web.Response:
        err = self._check_auth(request)
        if err:
            return err
        body = await self._read_json(request)
        ch = await self._get_channel(str(body.get("channel_id", "")).strip())
        content = str(body.get("content", "")).strip()
        if ch is None or not content:
            return web.json_response({"ok": False, "error": "missing_channel_or_content"}, status=400)
        try:
            sent = await ch.send(content[:2000])
            return web.json_response({"ok": True, "message_id": str(sent.id)})
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=500)

    async def ep_send_dm(self, request: web.Request) -> web.Response:
        err = self._check_auth(request)
        if err:
            return err
        body = await self._read_json(request)
        uid_raw = str(body.get("user_id", "")).strip()
        content = str(body.get("content", "")).strip()
        if not uid_raw.isdigit() or not content:
            return web.json_response({"ok": False, "error": "missing_user_id_or_content"}, status=400)
        try:
            user = self.bot.get_user(int(uid_raw)) or await self.bot.fetch_user(int(uid_raw))
            sent = await user.send(content[:2000])
            return web.json_response({"ok": True, "message_id": str(sent.id)})
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=500)

    async def ep_get_messages(self, request: web.Request) -> web.Response:
        err = self._check_auth(request)
        if err:
            return err
        ch = await self._get_channel(request.match_info.get("channel_id", ""))
        if ch is None or not hasattr(ch, "history"):
            return web.json_response({"ok": False, "error": "channel_not_found"}, status=404)
        try:
            limit = max(1, min(100, int(request.query.get("limit", "20"))))
        except ValueError:
            limit = 20
        try:
            msgs = []
            async for m in ch.history(limit=limit):
                msgs.append({
                    "id": str(m.id),
                    "author": str(m.author),
                    "author_id": str(m.author.id),
                    "content": m.content,
                    "created_at": m.created_at.isoformat(),
                })
            return web.json_response({"ok": True, "count": len(msgs), "messages": msgs})
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=500)

    async def ep_delete_message(self, request: web.Request) -> web.Response:
        err = self._check_auth(request)
        if err:
            return err
        ch = await self._get_channel(request.match_info.get("channel_id", ""))
        mid_raw = request.match_info.get("message_id", "").strip()
        if ch is None or not mid_raw.isdigit():
            return web.json_response({"ok": False, "error": "invalid_channel_or_message"}, status=400)
        try:
            msg = await ch.fetch_message(int(mid_raw))
            await msg.delete()
            return web.json_response({"ok": True, "deleted": mid_raw})
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=500)

    async def ep_purge(self, request: web.Request) -> web.Response:
        err = self._check_auth(request)
        if err:
            return err
        ch = await self._get_channel(request.match_info.get("channel_id", ""))
        if ch is None or not hasattr(ch, "purge"):
            return web.json_response({"ok": False, "error": "channel_not_found"}, status=404)
        body = await self._read_json(request)
        try:
            limit = max(1, min(100, int(body.get("limit", 10))))
        except (TypeError, ValueError):
            limit = 10
        try:
            deleted = await ch.purge(limit=limit)
            return web.json_response({"ok": True, "deleted_count": len(deleted)})
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=500)

    async def ep_kick(self, request: web.Request) -> web.Response:
        err = self._check_auth(request)
        if err:
            return err
        g = self._get_guild(request.match_info.get("guild_id", ""))
        body = await self._read_json(request)
        uid_raw = str(body.get("user_id", "")).strip()
        if not g or not uid_raw.isdigit():
            return web.json_response({"ok": False, "error": "invalid_guild_or_user"}, status=400)
        member = g.get_member(int(uid_raw))
        if not member:
            return web.json_response({"ok": False, "error": "member_not_found"}, status=404)
        try:
            await member.kick(reason=str(body.get("reason", "API kick"))[:200])
            return web.json_response({"ok": True, "kicked": uid_raw})
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=500)

    async def ep_ban(self, request: web.Request) -> web.Response:
        err = self._check_auth(request)
        if err:
            return err
        g = self._get_guild(request.match_info.get("guild_id", ""))
        body = await self._read_json(request)
        uid_raw = str(body.get("user_id", "")).strip()
        if not g or not uid_raw.isdigit():
            return web.json_response({"ok": False, "error": "invalid_guild_or_user"}, status=400)
        try:
            user = self.bot.get_user(int(uid_raw)) or await self.bot.fetch_user(int(uid_raw))
            await g.ban(user, reason=str(body.get("reason", "API ban"))[:200])
            return web.json_response({"ok": True, "banned": uid_raw})
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=500)

    async def ep_unban(self, request: web.Request) -> web.Response:
        err = self._check_auth(request)
        if err:
            return err
        g = self._get_guild(request.match_info.get("guild_id", ""))
        body = await self._read_json(request)
        uid_raw = str(body.get("user_id", "")).strip()
        if not g or not uid_raw.isdigit():
            return web.json_response({"ok": False, "error": "invalid_guild_or_user"}, status=400)
        try:
            user = self.bot.get_user(int(uid_raw)) or await self.bot.fetch_user(int(uid_raw))
            await g.unban(user, reason="API unban")
            return web.json_response({"ok": True, "unbanned": uid_raw})
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=500)

    async def _mod_role(self, request: web.Request, add: bool) -> web.Response:
        err = self._check_auth(request)
        if err:
            return err
        g = self._get_guild(request.match_info.get("guild_id", ""))
        body = await self._read_json(request)
        uid_raw = str(body.get("user_id", "")).strip()
        rid_raw = str(body.get("role_id", "")).strip()
        if not g or not uid_raw.isdigit() or not rid_raw.isdigit():
            return web.json_response({"ok": False, "error": "invalid_params"}, status=400)
        member = g.get_member(int(uid_raw))
        role = g.get_role(int(rid_raw))
        if not member or not role:
            return web.json_response({"ok": False, "error": "member_or_role_not_found"}, status=404)
        try:
            if add:
                await member.add_roles(role, reason="API add role")
            else:
                await member.remove_roles(role, reason="API remove role")
            return web.json_response({"ok": True, "action": "added" if add else "removed", "user_id": uid_raw, "role_id": rid_raw})
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=500)

    async def ep_role_add(self, request: web.Request) -> web.Response:
        return await self._mod_role(request, add=True)

    async def ep_role_remove(self, request: web.Request) -> web.Response:
        return await self._mod_role(request, add=False)

    # ==================== ECONOMY ====================

    async def ep_economy_top(self, request: web.Request) -> web.Response:
        err = self._check_auth(request)
        if err:
            return err
        eco = getattr(self.bot, "economy", None)
        if not isinstance(eco, dict):
            return web.json_response({"ok": False, "error": "economy_unavailable"}, status=404)
        try:
            limit = max(1, min(50, int(request.query.get("limit", "10"))))
        except ValueError:
            limit = 10
        items = sorted(
            ((str(k), int(v)) for k, v in eco.items() if isinstance(v, (int, float))),
            key=lambda x: x[1],
            reverse=True,
        )[:limit]
        return web.json_response({"ok": True, "top": [{"user_id": k, "balance": v} for k, v in items]})

    async def ep_economy(self, request: web.Request) -> web.Response:
        err = self._check_auth(request)
        if err:
            return err
        uid_raw = request.match_info.get("user_id", "").strip()
        if not uid_raw.isdigit():
            return web.json_response({"ok": False, "error": "invalid_user_id"}, status=400)
        eco = getattr(self.bot, "economy", None)
        if not isinstance(eco, dict):
            return web.json_response({"ok": False, "error": "economy_unavailable"}, status=404)
        uid = int(uid_raw)
        bal = eco.get(uid, eco.get(str(uid), 0))
        return web.json_response({"ok": True, "user_id": str(uid), "balance": bal})

    async def ep_economy_set(self, request: web.Request) -> web.Response:
        err = self._check_auth(request)
        if err:
            return err
        eco = getattr(self.bot, "economy", None)
        if not isinstance(eco, dict):
            return web.json_response({"ok": False, "error": "economy_unavailable"}, status=404)
        body = await self._read_json(request)
        uid_raw = str(body.get("user_id", "")).strip()
        if not uid_raw.isdigit() or "amount" not in body:
            return web.json_response({"ok": False, "error": "invalid_params"}, status=400)
        try:
            amount = max(0, int(body["amount"]))
        except (TypeError, ValueError):
            return web.json_response({"ok": False, "error": "invalid_amount"}, status=400)
        key = int(uid_raw) if int(uid_raw) in eco else uid_raw
        eco[key] = amount
        return web.json_response({"ok": True, "user_id": uid_raw, "balance": amount})

    async def ep_economy_add(self, request: web.Request) -> web.Response:
        err = self._check_auth(request)
        if err:
            return err
        eco = getattr(self.bot, "economy", None)
        if not isinstance(eco, dict):
            return web.json_response({"ok": False, "error": "economy_unavailable"}, status=404)
        body = await self._read_json(request)
        uid_raw = str(body.get("user_id", "")).strip()
        if not uid_raw.isdigit() or "delta" not in body:
            return web.json_response({"ok": False, "error": "invalid_params"}, status=400)
        try:
            delta = int(body["delta"])
        except (TypeError, ValueError):
            return web.json_response({"ok": False, "error": "invalid_delta"}, status=400)
        key = int(uid_raw) if int(uid_raw) in eco else uid_raw
        new_bal = max(0, int(eco.get(key, eco.get(int(uid_raw), 0))) + delta)
        eco[key] = new_bal
        return web.json_response({"ok": True, "user_id": uid_raw, "delta": delta, "balance": new_bal})

    # ==================== FUN ====================

    async def ep_fun_quote(self, request: web.Request) -> web.Response:
        err = self._check_auth(request)
        if err:
            return err
        return web.json_response({"ok": True, "quote": random.choice(FUN_QUOTES)})

    async def ep_fun_8ball(self, request: web.Request) -> web.Response:
        err = self._check_auth(request)
        if err:
            return err
        q = request.query.get("q", "").strip()
        return web.json_response({"ok": True, "question": q, "answer": random.choice(FUN_BOI)})

    # ==================== SERVER LIFECYCLE ====================

    async def _start_server(self):
        try:
            app = web.Application()
            r = app.router
            # System & bot
            r.add_get("/api/health", self.ep_health)
            r.add_get("/api/endpoints", self.ep_endpoints)
            r.add_get("/api/status", self.ep_status)
            r.add_get("/api/cogs", self.ep_cogs)
            r.add_get("/api/commands", self.ep_commands)
            r.add_post("/api/reload", self.ep_reload_cog)
            r.add_post("/api/presence", self.ep_presence)
            # Guilds, channels, roles, users
            r.add_get("/api/guilds", self.ep_guilds)
            r.add_get("/api/guilds/{guild_id}", self.ep_guild_detail)
            r.add_get("/api/guilds/{guild_id}/channels", self.ep_guild_channels)
            r.add_get("/api/guilds/{guild_id}/roles", self.ep_guild_roles)
            r.add_get("/api/guilds/{guild_id}/members", self.ep_guild_members)
            r.add_post("/api/guilds/{guild_id}/kick", self.ep_kick)
            r.add_post("/api/guilds/{guild_id}/ban", self.ep_ban)
            r.add_post("/api/guilds/{guild_id}/unban", self.ep_unban)
            r.add_post("/api/guilds/{guild_id}/role/add", self.ep_role_add)
            r.add_post("/api/guilds/{guild_id}/role/remove", self.ep_role_remove)
            r.add_post("/api/channels/create", self.ep_create_channel)
            r.add_post("/api/channels/lockdown", self.ep_lockdown)
            r.add_get("/api/channels/{channel_id}/messages", self.ep_get_messages)
            r.add_delete("/api/channels/{channel_id}/messages/{message_id}", self.ep_delete_message)
            r.add_post("/api/channels/{channel_id}/purge", self.ep_purge)
            r.add_get("/api/users/{user_id}", self.ep_user_info)
            # Messaging
            r.add_post("/api/send", self.ep_send_message)
            r.add_post("/api/dm", self.ep_send_dm)
            # Economy (đặt /top trước /{user_id}!)
            r.add_get("/api/economy/top", self.ep_economy_top)
            r.add_get("/api/economy/{user_id}", self.ep_economy)
            r.add_post("/api/economy/set", self.ep_economy_set)
            r.add_post("/api/economy/add", self.ep_economy_add)
            # Fun
            r.add_get("/api/fun/quote", self.ep_fun_quote)
            r.add_get("/api/fun/8ball", self.ep_fun_8ball)

            runner = web.AppRunner(app)
            await runner.setup()
            site = web.TCPSite(runner, "0.0.0.0", API_PORT)
            await site.start()
            self._runner = runner
            self._error = None
        except Exception as e:
            self._error = f"{type(e).__name__}: {e}"

    async def cog_load(self):
        await self._start_server()

    async def cog_unload(self):
        if self._runner is not None:
            try:
                await self._runner.cleanup()
            except Exception:
                pass
            self._runner = None

    # ==================== DISCORD COMMANDS ====================

    @commands.command(name="api", aliases=["apiinfo"])
    async def api_info(self, ctx: commands.Context):
        """(Owner) Xem trạng thái & danh sách endpoint của Bot API."""
        if not self._is_owner(ctx.author.id):
            return
        ip = _get_local_ip()
        status_txt = "🟢 Đang chạy" if (self._runner and self.enabled) else (
            "⏸️ Đang tắt" if not self.enabled else f"🔴 Lỗi: `{self._error}`"
        )
        await ctx.send(
            f"🔌 **Quán Trà Bot API** — {status_txt}\n"
            f"Địa chỉ nội bộ: `http://{ip}:{API_PORT}`\n\n"
            f"• **Bot:** `/api/health`, `/api/endpoints`, `/api/status`, `/api/cogs`, `/api/commands`, `POST /api/reload`, `POST /api/presence`\n"
            f"• **Server & Kênh:** `/api/guilds`, `/api/guilds/{{id}}`, `/channels`, `/roles`, `/members`, `POST /api/channels/create`, `POST /api/channels/lockdown`\n"
            f"• **Tin nhắn & Mod:** `POST /api/send`, `POST /api/dm`, `GET /api/channels/{{id}}/messages`, `DELETE .../messages/{{mid}}`, `POST .../purge`, `POST /kick`, `/ban`, `/unban`, `/role/add`, `/role/remove`\n"
            f"• **User & Economy:** `/api/users/{{id}}`, `/api/economy/top`, `/api/economy/{{id}}`, `POST /api/economy/set`, `POST /api/economy/add`\n"
            f"• **Fun:** `/api/fun/quote`, `/api/fun/8ball?q=...`\n\n"
            f"-# Bấm nút bên dưới hoặc gõ `/apilink` để xem link ghép sẵn IP + port + key (chỉ mình bạn thấy).",
            view=APILinkView(self),
        )

    def _build_private_link_text(self) -> str:
        ip = _get_local_ip()
        base = f"http://{ip}:{API_PORT}"
        k = self.api_key
        return (
            f"🔐 **Link API riêng của bạn** *(chỉ mình bạn thấy)*\n"
            f"• **Base URL:** `{base}`\n"
            f"• **Key:** ||`{k}`||\n\n"
            f"**Link ghép sẵn (bấm/copy mở thẳng):**\n"
            f"• Status: `{base}/api/status?key={k}`\n"
            f"• Full endpoints: `{base}/api/endpoints?key={k}`\n"
            f"• Guilds: `{base}/api/guilds?key={k}`\n"
            f"• Health *(không cần key)*: `{base}/api/health`"
        )

    @app_commands.command(name="apilink", description="Xem link API ghép sẵn IP, port và key (chỉ mình bạn thấy)")
    async def api_link_slash(self, interaction: discord.Interaction):
        if not self._is_owner(interaction.user.id):
            return await interaction.response.send_message(
                "❌ Chỉ Owner mới xem được link API.", ephemeral=True
            )
        await interaction.response.send_message(
            self._build_private_link_text(), ephemeral=True
        )

    @commands.command(name="apikey")
    async def api_key_cmd(self, ctx: commands.Context, action: Optional[str] = None):
        """(Owner) Gửi API Key & lệnh mẫu qua DM. Dùng 'reset' để tạo key mới."""
        if not self._is_owner(ctx.author.id):
            return
        if action and action.lower() == "reset":
            self.api_key = secrets.token_urlsafe(24)
            self._save_config()

        ip = _get_local_ip()
        msg = (
            f"🔑 **Bot API Key** (tuyệt đối không chia sẻ):\n"
            f"||`{self.api_key}`||\n\n"
            f"Xem toàn bộ danh sách API trên trình duyệt:\n"
            f"`http://{ip}:{API_PORT}/api/endpoints?key={self.api_key}`\n"
            f"```bash\n"
            f'curl -H "X-API-Key: {self.api_key}" http://{ip}:{API_PORT}/api/status\n'
            f"```"
        )
        try:
            await ctx.author.send(msg)
            if ctx.guild:
                await ctx.send("📩 Đã gửi **API Key** vào DM của bạn (giữ bí mật nhé!).")
        except discord.HTTPException:
            await ctx.send("❌ Không gửi được DM — hãy bật cho phép nhận DM từ server.")

    @commands.command(name="apitoggle")
    async def api_toggle(self, ctx: commands.Context, mode: Optional[str] = None):
        """(Owner) Bật/tắt xử lý request trên Bot API."""
        if not self._is_owner(ctx.author.id):
            return
        if mode is None:
            self.enabled = not self.enabled
        elif mode.lower() in ("on", "bat", "1", "true"):
            self.enabled = True
        elif mode.lower() in ("off", "tat", "0", "false"):
            self.enabled = False
        self._save_config()
        await ctx.send(f"🔌 Bot API hiện đang **{'BẬT' if self.enabled else 'TẮT'}**.")


async def setup(bot: commands.Bot):
    await bot.add_cog(BotAPICog(bot))

"""Web Frontend Dashboard đa năng cho bot Quán Trà (cổng 8081, bảo vệ bằng token)."""

from __future__ import annotations

import asyncio
import io
import json
import os
import platform
import secrets
import shutil
import socket
import subprocess
import time
import zipfile
from typing import Optional

import discord
from aiohttp import web
from discord import app_commands
from discord.ext import commands

OWNER_ID = 1278867909229285448
DASH_PORT = int(os.getenv("BOT_DASH_PORT", "8081"))
DASH_CONFIG_FILE = os.path.join("json", "dashboard_config.json")

SENSITIVE_FILES = [
    ".env",
    "mail_accounts.json",
    "announce_webhooks.json",
    "github_config.json",
    "bot_api_config.json",
    "dashboard_config.json",
    "phone_battery.json",
    "auto_apply_config.json",
    "noprefix_config.json",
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


def _read_ram() -> Optional[dict]:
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


DASHBOARD_HTML = r"""<!doctype html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Quán Trà • Dashboard</title>
<style>
  :root{
    --bg:#06080e;
    --card:rgba(20,24,36,0.88);
    --border:rgba(255,255,255,0.11);
    --hi:rgba(255,255,255,0.22);
    --text:#eef2ff;
    --muted:rgba(205,214,238,0.68);
    --accent:#6d7bff;
    --ok:#34d399;
    --warn:#fbbf24;
    --bad:#fb7185;
  }
  *{box-sizing:border-box;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;-webkit-tap-highlight-color:transparent}
  body{
    margin:0;min-height:100vh;
    background:
      radial-gradient(600px 380px at 8% -5%, rgba(99,102,241,0.22), transparent 62%),
      radial-gradient(520px 340px at 94% 8%, rgba(14,165,233,0.16), transparent 60%),
      radial-gradient(500px 320px at 50% 96%, rgba(168,85,247,0.14), transparent 60%),
      var(--bg);
    color:var(--text);
    padding:14px 14px 24px;
    max-width:1020px;margin-inline:auto;
  }
  header{
    display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;
    margin-bottom:14px;padding:11px 15px;border-radius:18px;
    background:linear-gradient(145deg,rgba(255,255,255,0.08),rgba(255,255,255,0.025));
    border:1px solid var(--border);
    box-shadow:inset 0 1px 0 var(--hi),0 8px 20px rgba(0,0,0,0.35);
  }
  h1{margin:0;font-size:1.25rem;letter-spacing:.15px}
  .badge{
    padding:4px 11px;border-radius:999px;font-size:.76rem;
    background:rgba(52,211,153,0.15);color:#86efac;
    border:1px solid rgba(52,211,153,0.36);
  }

  .pane{display:none;contain:layout style}
  .pane.active{display:block;animation:paneIn .22s ease-out both}
  @keyframes paneIn{
    from{opacity:0;transform:translateY(8px)}
    to{opacity:1;transform:translateY(0)}
  }

  .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px;margin-bottom:12px}
  .two{display:grid;grid-template-columns:repeat(auto-fit,minmax(285px,1fr));gap:12px;margin-bottom:12px}
  .card{
    background:var(--card);
    border:1px solid var(--border);
    border-radius:18px;padding:14px;margin-bottom:12px;
    box-shadow:inset 0 1px 0 rgba(255,255,255,0.14),0 6px 18px rgba(0,0,0,0.28);
  }
  .two .card{margin-bottom:0}
  .label{color:var(--muted);font-size:.74rem;margin-bottom:3px}
  .val{font-size:1.15rem;font-weight:700}
  h2{margin:0 0 10px;font-size:.97rem;font-weight:650}
  .row{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:8px}

  input,select,textarea{
    flex:1;min-width:120px;border-radius:12px;
    border:1px solid rgba(255,255,255,0.14);
    background:rgba(8,11,18,0.72);color:var(--text);
    padding:9px 11px;font-size:.9rem;outline:none;
  }
  input:focus,select:focus,textarea:focus{border-color:var(--accent)}
  textarea{width:100%;min-height:66px;resize:vertical}

  button{
    border-radius:12px;
    background:linear-gradient(135deg,#6d7bff,#4f46e5);
    border:1px solid rgba(255,255,255,0.22);
    color:#fff;font-weight:600;cursor:pointer;padding:8px 13px;font-size:.85rem;
    transition:transform .12s ease;
  }
  button:active{transform:scale(.95)}
  button.sec{background:rgba(255,255,255,0.09);border-color:rgba(255,255,255,0.14)}
  button.ok{background:linear-gradient(135deg,#10b981,#059669)}
  button.warn{background:linear-gradient(135deg,#f59e0b,#d97706)}
  button.bad{background:linear-gradient(135deg,#f43f5e,#e11d48)}
  button.sm{padding:4px 9px;font-size:.76rem;border-radius:9px}

  .log{margin-top:8px;font-size:.84rem;color:var(--muted);white-space:pre-wrap;line-height:1.45}
  .term{
    background:rgba(5,7,12,0.88);border:1px solid rgba(255,255,255,0.12);
    border-radius:14px;padding:10px;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;
    font-size:.81rem;color:#bbf7d0;white-space:pre-wrap;word-break:break-word;
    max-height:300px;overflow-y:auto;margin-top:8px;
  }
  .item{
    display:flex;justify-content:space-between;align-items:center;gap:8px;
    padding:8px 2px;border-bottom:1px solid rgba(255,255,255,0.07);font-size:.85rem;
  }
  .item:last-child{border-bottom:none}
  .ok-txt{color:#86efac}.warn-txt{color:#fde68a}
  .msg{
    padding:9px;border:1px solid rgba(255,255,255,0.1);border-radius:12px;
    margin-bottom:8px;background:rgba(10,13,22,0.72);font-size:.85rem;
  }
  .msg small{color:var(--muted)}
  .scroll{max-height:300px;overflow-y:auto}

  /* Floating Liquid Glass Bottom Nav (ONLY frosted element -> silky smooth 60fps!) */
  .dock-wrap{
    position:sticky;top:8px;z-index:99;
    display:flex;justify-content:center;align-items:center;gap:10px;
    margin:0 0 14px;padding:0;pointer-events:none;
  }
  .glass-dock::-webkit-scrollbar{display:none}
  .glass-dock{
    pointer-events:auto;
    position:relative;display:flex;align-items:center;
    padding:5px;border-radius:999px;
    background:linear-gradient(180deg,rgba(255,255,255,0.22) 0%,rgba(230,240,255,0.09) 48%,rgba(255,255,255,0.16) 100%);
    border:1px solid rgba(255,255,255,0.44);
    box-shadow:
      inset 0 1px 0.5px rgba(255,255,255,0.78),
      inset 0 -1px 1px rgba(255,255,255,0.22),
      0 10px 28px rgba(0,0,0,0.38);
    backdrop-filter:blur(7px) saturate(140%);
    -webkit-backdrop-filter:blur(7px) saturate(140%);
    max-width:calc(100vw - 74px);overflow-x:auto;scrollbar-width:none;
    touch-action:pan-y;user-select:none;-webkit-user-select:none;
    contain:layout style;
    transform:translate3d(0,0,0);
  }
  .glass-dock::before{
    content:"";position:absolute;left:10px;right:10px;top:1.5px;height:44%;
    border-radius:999px 999px 50% 50%;pointer-events:none;
    background:linear-gradient(180deg,rgba(255,255,255,0.40) 0%,rgba(255,255,255,0) 100%);
  }
  .nav-pill{
    position:absolute;top:5px;left:5px;height:calc(100% - 10px);
    border-radius:999px;
    background:linear-gradient(180deg,rgba(255,255,255,0.52) 0%,rgba(255,255,255,0.18) 52%,rgba(190,220,255,0.34) 100%);
    border:1px solid rgba(255,255,255,0.76);
    box-shadow:
      inset 0 1.5px 1.5px rgba(255,255,255,0.92),
      inset 0 -1.5px 2px rgba(140,195,255,0.35),
      0 3px 10px rgba(0,0,0,0.22);
    transform-origin:center center;
    pointer-events:none;
    will-change:transform;
  }
  .nav-pill.liquid-hold{
    background:linear-gradient(180deg,rgba(255,255,255,0.72) 0%,rgba(220,238,255,0.24) 50%,rgba(170,210,255,0.44) 100%);
    border:1.5px solid rgba(255,255,255,0.95);
    box-shadow:
      inset 0 2px 3px rgba(255,255,255,0.98),
      inset 0 -2px 4px rgba(110,185,255,0.48),
      0 8px 22px rgba(0,0,0,0.30);
  }
  .dock-btn{
    position:relative;z-index:1;
    background:transparent;border:none;box-shadow:none;
    color:rgba(245,248,255,0.84);
    display:flex;flex-direction:column;align-items:center;justify-content:center;
    gap:2px;padding:8px 16px;border-radius:999px;flex:0 0 auto;min-width:96px;
    font-size:.7rem;font-weight:600;white-space:nowrap;cursor:pointer;
    text-shadow:0 1px 1.5px rgba(0,0,0,0.35);
    transition:color .14s ease,transform .18s cubic-bezier(.22,1,.36,1);
  }
  .dock-btn span.ic{font-size:1.05rem;line-height:1}
  .dock-btn.active{color:#fff;font-weight:700}
  .dock-btn.is-holding{color:#fff;transform:scale(1.05)}
  .dock-fab{
    pointer-events:auto;
    width:50px;height:50px;border-radius:50%;padding:0;
    display:flex;align-items:center;justify-content:center;font-size:1.15rem;
    background:linear-gradient(180deg,rgba(255,255,255,0.38) 0%,rgba(220,235,255,0.14) 55%,rgba(255,255,255,0.24) 100%);
    border:1px solid rgba(255,255,255,0.52);
    box-shadow:
      inset 0 1.5px 1.5px rgba(255,255,255,0.82),
      inset 0 -1.5px 2px rgba(135,195,255,0.26),
      0 10px 22px rgba(0,0,0,0.34);
    backdrop-filter:blur(7px) saturate(140%);
    -webkit-backdrop-filter:blur(7px) saturate(140%);
    transform:translate3d(0,0,0);
    transition:transform .16s cubic-bezier(.22,1,.36,1);
  }
  .dock-fab:active{transform:scale(.9)}

  .feat-subtabs{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px}
  .feat-subbtn{padding:7px 14px;border-radius:999px;font-size:.82rem;font-weight:600;background:rgba(255,255,255,0.06);border:1px solid rgba(255,255,255,0.14);color:var(--text)}
  .feat-subbtn.active{background:linear-gradient(135deg,#6366f1,#3b82f6);border-color:rgba(255,255,255,0.3);color:#fff}
  .cmd-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:10px;margin-top:10px}
  .cmd-card{background:rgba(255,255,255,0.045);border:1px solid rgba(255,255,255,0.1);border-radius:14px;padding:11px 12px;display:flex;flex-direction:column;gap:6px}
  .cmd-head{display:flex;justify-content:space-between;align-items:flex-start;gap:6px}
  .cmd-name{font-family:ui-monospace,monospace;font-size:.86rem;font-weight:700;color:#c7d2fe;word-break:break-word}
  .cmd-cog{font-size:.68rem;padding:2px 7px;border-radius:999px;background:rgba(99,102,241,0.18);color:#c7d2fe;border:1px solid rgba(99,102,241,0.3);white-space:nowrap}
  .cmd-desc{font-size:.76rem;color:var(--muted);line-height:1.35}
  .cmd-alias{font-size:.7rem;color:#93c5fd;font-family:ui-monospace,monospace}
  .json-list{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px}
  .json-chip{padding:5px 10px;border-radius:10px;font-size:.75rem;font-family:ui-monospace,monospace;background:rgba(255,255,255,0.06);border:1px solid rgba(255,255,255,0.12);color:var(--text);cursor:pointer}
  .json-chip.active{background:rgba(59,130,246,0.28);border-color:#60a5fa;color:#fff}
  .json-chip.locked{opacity:.55;cursor:not-allowed}


  .dc-shot{background:#313338;border:1px solid rgba(255,255,255,0.12);border-radius:14px;overflow:hidden;font-family:system-ui,-apple-system,sans-serif;color:#dbdee1;margin-top:10px}
  .dc-top{background:#2b2d31;padding:10px 14px;display:flex;justify-content:space-between;align-items:center;gap:8px;border-bottom:1px solid #1e1f22;flex-wrap:wrap}
  .dc-top-title{font-weight:700;font-size:.92rem;color:#f2f3f5}
  .dc-top-meta{font-size:.72rem;color:#949ba4}
  .dc-msgs{padding:12px 14px;display:flex;flex-direction:column;gap:12px;max-height:520px;overflow-y:auto}
  .dc-msg{display:flex;gap:12px;align-items:flex-start}
  .dc-av{width:40px;height:40px;border-radius:50%;flex:0 0 40px;object-fit:cover;background:#5865f2;display:flex;align-items:center;justify-content:center;color:#fff;font-weight:700;font-size:1rem}
  .dc-body{min-width:0;flex:1}
  .dc-reply{font-size:.74rem;color:#949ba4;margin-bottom:2px;display:flex;gap:5px;align-items:center;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .dc-reply::before{content:"↳";color:#4e5058;font-weight:700}
  .dc-head{display:flex;align-items:baseline;gap:6px;flex-wrap:wrap}
  .dc-name{font-weight:600;font-size:.9rem}
  .dc-bot{background:#5865f2;color:#fff;font-size:.6rem;font-weight:700;padding:1px 5px;border-radius:4px;letter-spacing:.3px;align-self:center}
  .dc-time{font-size:.7rem;color:#949ba4}
  .dc-text{font-size:.88rem;line-height:1.38;white-space:pre-wrap;word-break:break-word;margin-top:2px;color:#dbdee1}
  .dc-embed{margin-top:6px;background:#2b2d31;border-left:4px solid #5865f2;border-radius:4px;padding:8px 10px;max-width:460px}
  .dc-embed-t{font-weight:700;font-size:.84rem;color:#f2f3f5;margin-bottom:3px}
  .dc-embed-d{font-size:.8rem;color:#dbdee1;white-space:pre-wrap;word-break:break-word}
  .dc-att-img{margin-top:6px;max-width:100%;max-height:260px;border-radius:8px;border:1px solid #1e1f22;display:block}
  .dc-att-file{margin-top:5px;display:inline-block;background:#2b2d31;border:1px solid #1e1f22;border-radius:6px;padding:5px 9px;font-size:.76rem;color:#00a8fc}
  .dc-reacts{display:flex;flex-wrap:wrap;gap:5px;margin-top:6px}
  .dc-react{background:#2b2d31;border:1px solid #3f4147;border-radius:6px;padding:2px 6px;font-size:.74rem;color:#dbdee1}


  .theme-dots{display:flex;gap:5px;align-items:center}
  .tdot{width:16px;height:16px;border-radius:50%;border:2px solid rgba(255,255,255,0.45);cursor:pointer;padding:0;min-width:0}
  .tdot:hover{transform:scale(1.12)}
  #toast{position:fixed;right:16px;bottom:16px;z-index:200;background:rgba(15,23,42,0.92);border:1px solid rgba(255,255,255,0.22);color:#fff;padding:10px 14px;border-radius:12px;font-size:.82rem;box-shadow:0 8px 24px rgba(0,0,0,0.45);opacity:0;transform:translateY(10px);transition:opacity .2s,transform .2s;pointer-events:none;max-width:300px}
  #toast.show{opacity:1;transform:translateY(0)}
  .act-log{font-family:ui-monospace,monospace;font-size:.74rem;color:var(--muted);max-height:130px;overflow-y:auto;display:flex;flex-direction:column;gap:4px}

</style>
</head>
<body>

<header>
  <h1>🍵 Quán Trà • Dashboard</h1>
  <div class="row" style="margin:0;align-items:center">
    <div class="theme-dots" title="Đổi màu chủ đề">
      <button class="tdot" style="background:#6366f1" onclick="setAccent('#6366f1','#3b82f6')" title="Indigo"></button>
      <button class="tdot" style="background:#10b981" onclick="setAccent('#10b981','#06b6d4')" title="Emerald"></button>
      <button class="tdot" style="background:#f43f5e" onclick="setAccent('#f43f5e','#fb7185')" title="Rose"></button>
      <button class="tdot" style="background:#f59e0b" onclick="setAccent('#f59e0b','#eab308')" title="Amber"></button>
    </div>
    <span class="badge" id="botName">Đang tải...</span>
    <button class="sec" onclick="refresh()" style="padding:5px 10px;font-size:.8rem">🔄</button>
  </div>
</header>

<div class="dock-wrap">
  <nav class="glass-dock" id="glassDock">
    <div class="nav-pill" id="navPill"></div>
    <button class="dock-btn active" data-tab="overview" onclick="openTab('overview',this)"><span class="ic">📊</span><span>Tổng quan</span></button>
    <button class="dock-btn" data-tab="manage" onclick="openTab('manage',this)"><span class="ic">🛠️</span><span>Quản lý Bot</span></button>
    <button class="dock-btn" data-tab="features" onclick="openTab('features',this)"><span class="ic">✨</span><span>Tính năng</span></button>
    <button class="dock-btn" data-tab="tools" onclick="openTab('tools',this)"><span class="ic">🧰</span><span>Lệnh & Tìm User</span></button>
    <button class="dock-btn" data-tab="termux" onclick="openTab('termux',this)"><span class="ic">💻</span><span>Termux</span></button>
    <button class="dock-btn" data-tab="servers" onclick="openTab('servers',this)"><span class="ic">🏠</span><span>Server & Tin nhắn</span></button>
    <button class="dock-btn" data-tab="github" onclick="openTab('github',this)"><span class="ic">🐙</span><span>GitHub & Bảo mật</span></button>
    <button class="dock-btn" data-tab="setup" onclick="location.href='/setup?token='+encodeURIComponent(TOKEN)"><span class="ic">🌐</span><span>Trang Setup</span></button>
  </nav>
  <button class="dock-fab" onclick="refresh()" title="Làm mới">🔄</button>
</div>

<!-- OVERVIEW -->
<div id="pane-overview" class="pane active">
  <div class="grid">
    <div class="card" style="margin:0"><div class="label">Ping</div><div class="val" id="ping">-</div></div>
    <div class="card" style="margin:0"><div class="label">Uptime</div><div class="val" id="uptime">-</div></div>
    <div class="card" style="margin:0"><div class="label">Servers / Kênh</div><div class="val" id="guilds">-</div></div>
    <div class="card" style="margin:0"><div class="label">Users</div><div class="val" id="users">-</div></div>
    <div class="card" style="margin:0"><div class="label">Cogs / Lệnh</div><div class="val" id="cogs">-</div></div>
    <div class="card" style="margin:0"><div class="label">RAM</div><div class="val" id="ram">-</div></div>
    <div class="card" style="margin:0"><div class="label">Ổ đĩa</div><div class="val" id="disk">-</div></div>
    <div class="card" style="margin:0"><div class="label">Shards</div><div class="val" id="shards">-</div></div>
  </div>
  <div class="card">
    <h2>⚡ Điều khiển nhanh</h2>
    <div class="row" style="margin:0">
      <button onclick="quickReloadAll()">🔄 Reload tất cả Cogs</button>
      <button class="sec" onclick="quickReloadData()">💾 Reload Data JSON</button>
      <button class="ok" onclick="syncSlash()">✨ Sync Slash</button>
      <button class="warn" onclick="powerAction('restart')">🔁 Restart Bot</button>
      <button class="bad" onclick="powerAction('shutdown')">🛑 Shutdown Bot</button>
      <button class="sec" onclick="toggleAuto()">⏱ Auto: <span id="autoTxt">BẬT</span></button>
    </div>
    <div class="log" id="quickLog"></div>
  </div>
  <div class="card">
    <h2>ℹ️ Thông tin hệ thống & Shard</h2>
    <div class="log" id="sysDetail" style="margin:0">Đang tải...</div>
  </div>
  <div class="two" style="margin-top:12px">
    <div class="card">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px">
        <h2 style="margin:0">📝 Ghi chú nhanh</h2>
        <button class="sec" style="padding:3px 9px;font-size:.74rem" onclick="clearNote()">Xóa</button>
      </div>
      <textarea id="quickNote" rows="4" placeholder="Lưu nhanh Channel ID, User ID, việc cần làm... (tự lưu trên máy này)" oninput="saveNote()" style="width:100%;font-size:.8rem"></textarea>
    </div>
    <div class="card">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px">
        <h2 style="margin:0">📜 Nhật ký thao tác</h2>
        <button class="sec" style="padding:3px 9px;font-size:.74rem" onclick="clearActLog()">Xóa</button>
      </div>
      <div id="actLog" class="act-log"><div>Chưa có thao tác nào.</div></div>
    </div>
  </div>
</div>

<!-- MANAGE -->
<div id="pane-manage" class="pane">
  <div class="two">
    <div class="card">
      <h2>🔄 Power & Termux Wake-Lock</h2>
      <div class="row">
        <button class="warn" onclick="powerAction('restart')">🔁 Restart Bot</button>
        <button class="bad" onclick="powerAction('shutdown')">🛑 Shutdown Bot</button>
      </div>
      <div class="row">
        <button class="ok" onclick="wakeLock('on')">🔓 Wake-Lock ON</button>
        <button class="sec" onclick="wakeLock('off')">🔒 Wake-Lock OFF</button>
        <button onclick="syncSlash()">✨ Sync Slash</button>
      </div>
      <div class="log" id="powerLog"></div>
    </div>

    <div class="card">
      <h2>🟢 Trạng thái bot (Presence)</h2>
      <div class="row">
        <select id="statusMode">
          <option value="online">Online</option>
          <option value="idle">Idle</option>
          <option value="dnd">DND</option>
        </select>
        <select id="actType">
          <option value="streaming">Streaming</option>
          <option value="playing">Playing</option>
          <option value="listening">Listening</option>
          <option value="watching">Watching</option>
        </select>
      </div>
      <div class="row">
        <input id="actText" placeholder="t!help | /help • Quán Trà">
        <button onclick="setPresence()">Cập nhật</button>
      </div>
      <div class="log" id="presenceLog"></div>
    </div>
  </div>

  <div class="two" style="margin-top:12px">
    <div class="card">
      <h2>💬 Gửi tin nhắn / DM</h2>
      <div class="row">
        <select id="sendTargetType">
          <option value="channel">Kênh (Channel ID)</option>
          <option value="dm">DM (User ID)</option>
        </select>
        <input id="sendTargetId" placeholder="ID kênh hoặc ID user">
      </div>
      <textarea id="msgText" placeholder="Nội dung tin nhắn..."></textarea>
      <div class="row" style="margin-top:8px;margin-bottom:0">
        <button onclick="sendMsg()">Gửi</button>
      </div>
      <div class="log" id="sendLog"></div>
    </div>

    <div class="card">
      <h2>🏗️ Tạo kênh & Khóa server</h2>
      <div class="row"><select id="manageGuildSelect"></select></div>
      <div class="row">
        <input id="newChName" placeholder="Tên kênh mới">
        <select id="newChType" style="max-width:120px">
          <option value="text">Text</option>
          <option value="voice">Voice</option>
          <option value="category">Category</option>
        </select>
      </div>
      <div class="row">
        <input id="newChCat" placeholder="Category ID (tùy chọn)">
        <button onclick="createChannel()">Tạo kênh</button>
      </div>
      <div class="row" style="margin-bottom:0">
        <button class="bad" onclick="lockdownGuild()">🔒 Ẩn toàn bộ kênh khỏi @everyone</button>
      </div>
      <div class="log" id="chLog"></div>
    </div>
  </div>

  <div class="card" style="margin-top:12px">
    <h2>📦 Auto-Apply File (.zip / .py)</h2>
    <div class="row">
      <input type="file" id="applyFile" accept=".zip,.py" multiple>
      <button class="ok" onclick="uploadApply()">⬆️ Upload & Tự Reload</button>
    </div>
    <div class="log" id="applyLog">Chọn 1 hoặc nhiều file .zip / .py — tự giải nén, tự bỏ qua .json và tự reload cog luôn!</div>
  </div>

  <div class="card" style="margin-top:12px">
    <h2>🧩 Quản lý chi tiết từng Cog</h2>
    <div class="row">
      <input id="customCog" placeholder="Nạp cog mới (vd: status, api)">
      <button onclick="loadCustomCog()">Nạp / Reload</button>
      <button class="sec" onclick="quickReloadAll()">Reload tất cả</button>
    </div>
    <div id="cogList" class="scroll"></div>
    <div class="log" id="reloadLog"></div>
  </div>
</div>

<!-- FEATURES: ALL BOT COMMANDS & JSON CONFIGS -->
<div class="pane" id="pane-features">
  <div class="card">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px">
      <h3 style="margin:0">✨ Tất cả tính năng của Bot</h3>
      <span class="badge" id="featStats">Đang chờ tải...</span>
    </div>
    <div class="feat-subtabs">
      <button class="feat-subbtn active" id="subBtnCmds" onclick="switchFeatSub('cmds')">🧩 Tất cả Lệnh & Cog</button>
      <button class="feat-subbtn" id="subBtnJson" onclick="switchFeatSub('json')">📁 Cấu hình JSON (json/)</button>
    </div>

    <!-- SUB: COMMANDS -->
    <div id="featSubCmds">
      <div class="card" style="background:rgba(15,23,42,0.55);margin-bottom:10px">
        <div class="row" style="margin:0;align-items:center">
          <input id="quickCmdIn" placeholder="Chọn lệnh bên dưới hoặc gõ lệnh (vd: status, pin, ship @a @b, help)..." style="flex:2;min-width:200px">
          <input id="quickCmdCh" placeholder="Channel ID (tuỳ chọn)" style="flex:1;min-width:140px">
          <label style="display:flex;align-items:center;gap:5px;font-size:.78rem;white-space:nowrap">
            <input type="checkbox" id="quickCmdReal" style="width:auto"> Gửi thật ra Discord
          </label>
          <button onclick="runQuickCmd()">▶ Chạy</button>
        </div>
        <pre id="quickCmdOut" style="display:none;margin:8px 0 0;max-height:220px;overflow:auto;font-size:.78rem"></pre>
      </div>

      <div class="row" style="margin-bottom:6px">
        <input id="cmdSearch" placeholder="🔍 Tìm lệnh, alias, mô tả hoặc cog..." oninput="renderCmds()" style="flex:2;min-width:190px">
        <select id="cmdCogFilter" onchange="renderCmds()" style="flex:1;min-width:150px">
          <option value="">Tất cả Cogs</option>
        </select>
        <button class="sec" onclick="loadAllCommands(true)">🔄 Đồng bộ</button>
      </div>
      <div id="cmdCount" style="font-size:.76rem;color:var(--muted);margin-bottom:4px"></div>
      <div class="cmd-grid" id="cmdGrid"></div>
    </div>

    <!-- SUB: JSON CONFIGS -->
    <div id="featSubJson" style="display:none">
      <div class="row" style="margin-bottom:8px;align-items:center">
        <span style="font-size:.78rem;color:var(--muted)">Chọn file cấu hình trong <code>json/</code> (tự chặn file chứa mật khẩu/token):</span>
        <button class="sec" onclick="loadJsonList()">🔄 Tải danh sách</button>
      </div>
      <div class="json-list" id="jsonFileList"></div>
      <div id="jsonEditorWrap" style="display:none">
        <div class="row" style="margin-bottom:6px;align-items:center">
          <strong id="jsonCurName" style="font-family:ui-monospace,monospace;font-size:.86rem;color:#c7d2fe"></strong>
          <button class="sec" onclick="formatJsonEditor()">✨ Định dạng</button>
          <button class="sec" onclick="reloadCurrentJson()">↩ Tải lại</button>
          <button onclick="saveCurrentJson()">💾 Lưu cấu hình</button>
        </div>
        <textarea id="jsonEditor" rows="14" style="width:100%;font-family:ui-monospace,monospace;font-size:.78rem;line-height:1.4"></textarea>
        <div id="jsonMsg" style="font-size:.78rem;margin-top:6px;color:var(--muted)"></div>
      </div>
    </div>
  </div>
</div>

<!-- TOOLS: FIND USER & RUN COMMAND -->
<div id="pane-tools" class="pane">
  <div class="two">
    <div class="card">
      <h2>🔎 Tìm User ID (username / ID)</h2>
      <div class="row">
        <input id="findQuery" placeholder="Username, tên hiển thị hoặc ID" onkeydown="if(event.key==='Enter')findUser()">
        <button onclick="findUser()">Tìm</button>
      </div>
      <div id="findOut" class="log">Nhập tên hoặc ID để tra cứu ngay.</div>
    </div>

    <div class="card">
      <h2>🤖 Chạy lệnh bot trên Dashboard</h2>
      <div class="row">
        <input id="cmdInput" placeholder="vd: ping, status, shards, angi, boi ngủ?" onkeydown="if(event.key==='Enter')runBotCmd()">
        <button class="ok" onclick="runBotCmd()">▶ Chạy</button>
      </div>
      <div class="row">
        <button class="sec sm" onclick="quickCmd('ping')">ping</button>
        <button class="sec sm" onclick="quickCmd('status')">status</button>
        <button class="sec sm" onclick="quickCmd('shards')">shards</button>
        <button class="sec sm" onclick="quickCmd('angi')">angi</button>
        <button class="sec sm" onclick="quickCmd('nhanpham')">nhanpham</button>
        <button class="sec sm" onclick="quickCmd('future')">future</button>
      </div>
      <div class="row" style="align-items:center;margin-bottom:4px">
        <input id="cmdChannelId" placeholder="Channel ID (chỉ cần nếu tick gửi thật)">
      </div>
      <label style="font-size:.82rem;color:var(--muted);display:flex;align-items:center;gap:6px;cursor:pointer">
        <input type="checkbox" id="cmdSendReal" style="flex:0;min-width:auto"> Gửi kết quả thật lên kênh Discord
      </label>
      <div class="term" id="cmdOut">Nhập lệnh (có hoặc không có t!) rồi bấm Chạy.</div>
    </div>
  </div>
</div>

<!-- TERMUX -->
<div id="pane-termux" class="pane">
  <div class="card">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
      <div>
        <h3 style="margin:0">💻 VS Code (code-server)</h3>
        <div class="muted" id="vscodeStatus">Đang kiểm tra trạng thái...</div>
      </div>
      <div style="display:flex;gap:8px;flex-wrap:wrap">
        <button class="ok sm" onclick="toggleVscode('start')">▶ Bật VS Code</button>
        <button class="bad sm" onclick="toggleVscode('stop')">■ Tắt VS Code</button>
        <button class="sec sm" onclick="checkVscode()">↻ Kiểm tra</button>
        <a id="vscodeOpen" href="http://127.0.0.1:8082" target="_blank" rel="noopener" style="text-decoration:none"><button class="sec sm" type="button">↗ Mở cổng 8082</button></a>
      </div>
    </div>
  </div>
  <div class="card">
    <h2>💻 Chạy lệnh Termux (Shell)</h2>
    <div class="row">
      <input id="shellCmd" placeholder="Nhập lệnh shell, ví dụ: ls -la" onkeydown="if(event.key==='Enter')runTermux()">
      <button class="ok" onclick="runTermux()">▶ Chạy</button>
      <button class="sec" onclick="document.getElementById('termOut').textContent=''">Xóa log</button>
    </div>
    <div class="row">
      <button class="sec sm" onclick="runQuick('ls -la')">ls -la</button>
      <button class="sec sm" onclick="runQuick('ls -la json/')">ls json/</button>
      <button class="sec sm" onclick="runQuick('free -m')">free -m</button>
      <button class="sec sm" onclick="runQuick('df -h .')">df -h</button>
      <button class="sec sm" onclick="runQuick('termux-battery-status')">pin MTB</button>
      <button class="sec sm" onclick="runQuick('ps aux | head -n 15')">ps</button>
    </div>
    <div class="term" id="termOut">Sẵn sàng. (Timeout 20 giây / lệnh • Chỉ dùng trong mạng nội bộ.)</div>
  </div>
</div>

<!-- SERVERS & MESSAGES -->
<div id="pane-servers" class="pane">
  <div class="two">
    <div class="card">
      <h2>🏠 Danh sách server</h2>
      <div id="guildList" class="scroll">Đang tải...</div>
    </div>
    <div class="card">
      <h2>📺 Kênh & Role của server đang chọn</h2>
      <div id="guildDetail" class="scroll log">Chọn 1 server bên trái để xem.</div>
    </div>
  </div>

  <div class="card" style="margin-top:12px">
    <h2>📨 Xem / Xóa tin nhắn kênh</h2>
    <div class="row">
      <input id="viewChId" placeholder="Channel ID">
      <input id="viewLimit" type="number" value="15" min="1" max="50" style="max-width:90px">
      <button onclick="loadMessages()">Tải tin</button>
      <button onclick="captureSnapshot()" style="background:linear-gradient(135deg,#5865f2,#3b82f6)">📸 Chụp ảnh Discord</button>
      <button class="bad" onclick="purgeMessages()">Xóa hàng loạt</button>
    </div>
    <div id="msgList" class="scroll"></div>
  </div>

  <div class="card" style="margin-top:12px" id="snapCard">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
      <h2 style="margin:0">📸 Ảnh chụp kênh Discord</h2>
      <div class="row" style="margin:0">
        <button class="sec" onclick="captureSnapshot()">🔄 Chụp lại</button>
        <button id="btnDlSnap" onclick="downloadSnapshotPNG()" style="display:none;background:linear-gradient(135deg,#22c55e,#16a34a)">💾 Tải ảnh PNG</button>
      </div>
    </div>
    <div id="snapStatus" style="font-size:.78rem;color:var(--muted);margin-top:6px">Nhập Channel ID phía trên rồi nhấn <b>📸 Chụp ảnh Discord</b> để bot chụp lại tin nhắn, avatar, user và embed.</div>
    <div id="snapPreview"></div>
  </div>
</div>

<!-- GITHUB & SECURITY -->
<div id="pane-github" class="pane">
  <div class="two">
    <div class="card">
      <h2>🐙 GitHub Backup</h2>
      <div class="log" id="ghStatus" style="margin-top:0;margin-bottom:10px">Đang kiểm tra...</div>
      <div class="row">
        <button class="ok" onclick="ghBackup()">⬆️ Push code lên GitHub</button>
        <button class="warn" onclick="ghCleanJson()">🧹 Xóa .json trên GitHub</button>
      </div>
      <div class="log" id="ghLog">An toàn: tự bỏ qua toàn bộ thư mục json/, file .json, SMTP, token, cookie, .env và che secret.</div>
    </div>

    <div class="card">
      <h2>🛡️ Kiểm tra file nhạy cảm cục bộ</h2>
      <div id="secList" class="log">Đang quét...</div>
      <div class="row" style="margin-top:12px;margin-bottom:0">
        <button class="bad" onclick="resetToken()">🔑 Đổi token Dashboard mới</button>
      </div>
    </div>
  </div>
</div>

<div id="toast"></div>
<script>
const TOKEN = new URLSearchParams(location.search).get("token") || "";
let autoOn = true;
const hdr = () => ({"X-Dash-Token": TOKEN, "Content-Type": "application/json"});

let _dockHolding = false;
const _lg = { x:0, tx:0, w:110, tw:110, vx:0, sx:1, sy:1, raf:0, fixedW:132 };

function _rubber(over, maxPull){
  // Smooth Apple-style elastic resistance ("kiểu có ai kéo lại")
  return Math.tanh(over / (maxPull * 1.45)) * maxPull;
}

function _lgStep(){
  const pill = document.getElementById("navPill");
  if(!pill){ _lg.raf = 0; return; }
  const k = _dockHolding ? 0.34 : 0.16;
  const damp = _dockHolding ? 0.56 : 0.72;
  const ax = (_lg.tx - _lg.x) * k;
  _lg.vx = (_lg.vx + ax) * damp;
  _lg.x += _lg.vx;
  _lg.w += (_lg.tw - _lg.w) * (_dockHolding ? 0.30 : 0.18);

  // Subtle stretch on velocity while keeping held glass wide & steady
  const stretch = Math.min(Math.abs(_lg.vx) * 0.008, 0.09);
  const targetSx = (_dockHolding ? 1.04 : 1.0) + stretch;
  const targetSy = (_dockHolding ? 1.15 : 1.0) - stretch * 0.35;
  _lg.sx += (targetSx - _lg.sx) * 0.28;
  _lg.sy += (targetSy - _lg.sy) * 0.28;

  pill.style.width = _lg.w.toFixed(1) + "px";
  pill.style.transform = `translate3d(${_lg.x.toFixed(1)}px,0,0) scale(${_lg.sx.toFixed(3)},${_lg.sy.toFixed(3)})`;

  const moving =
    Math.abs(_lg.tx - _lg.x) > 0.2 ||
    Math.abs(_lg.vx) > 0.08 ||
    Math.abs(_lg.tw - _lg.w) > 0.2 ||
    Math.abs(targetSx - _lg.sx) > 0.003 ||
    Math.abs(targetSy - _lg.sy) > 0.003;
  if(moving || _dockHolding){
    _lg.raf = requestAnimationFrame(_lgStep);
  } else {
    _lg.x = _lg.tx; _lg.w = _lg.tw; _lg.vx = 0; _lg.sx = 1; _lg.sy = 1;
    pill.style.width = _lg.w.toFixed(1) + "px";
    pill.style.transform = `translate3d(${_lg.x.toFixed(1)}px,0,0)`;
    _lg.raf = 0;
  }
}
function _lgKick(){ if(!_lg.raf) _lg.raf = requestAnimationFrame(_lgStep); }

function movePill(btn){
  if(!btn) return;
  _lg.tx = btn.offsetLeft - 5;
  _lg.tw = btn.offsetWidth;
  if(!_lg.raf && _lg.x === 0){
    _lg.x = _lg.tx; _lg.w = _lg.tw;
  }
  _lgKick();
}

(function initLiquidHold(){
  const dock = document.getElementById("glassDock");
  const pill = document.getElementById("navPill");
  if(!dock || !pill) return;
  let holdTimer = null, isDown = false, startX = 0, didDrag = false;
  let dockRect = null, cachedBtns = [], minX = 0, maxX = 0, hoveredBtn = null;
  const MAX_PULL = 22; // Fixed max rubber-band overscroll outside either edge

  function cacheLayout(){
    dockRect = dock.getBoundingClientRect();
    let maxBtnW = 0;
    cachedBtns = [...dock.querySelectorAll(".dock-btn")].map(b=>{
      const x = b.offsetLeft - 5;
      const w = b.offsetWidth;
      if(w > maxBtnW) maxBtnW = w;
      return { btn: b, x, w, cx: x + w / 2 };
    });
    // Fixed wide width while holding & dragging (never resizes per tab!)
    _lg.fixedW = Math.max(128, maxBtnW);
    if(cachedBtns.length){
      minX = cachedBtns[0].x;
      const last = cachedBtns[cachedBtns.length - 1];
      maxX = last.x + last.w;
    }
  }

  function nearestBtn(centerX){
    let best = null, bestD = Infinity;
    for(const it of cachedBtns){
      const d = Math.abs(centerX - it.cx);
      if(d < bestD){ bestD = d; best = it; }
    }
    return best;
  }

  // Free continuous tracking with FIXED width + rubber-band resistance at both ends
  function moveFreeTo(clientX){
    if(!dockRect || !cachedBtns.length) return;
    const localX = (clientX - dockRect.left) + dock.scrollLeft - 5;
    const w = _lg.fixedW;
    let rawX = localX - w / 2;
    const lo = minX;
    const hi = maxX - w;
    if(rawX < lo){
      rawX = lo + _rubber(rawX - lo, MAX_PULL);
    } else if(rawX > hi){
      rawX = hi + _rubber(rawX - hi, MAX_PULL);
    }
    _lg.tx = rawX;
    _lg.tw = w; // Always fixed during hold/drag!
    const near = nearestBtn(Math.max(minX, Math.min(maxX, localX)));
    hoveredBtn = near ? near.btn : null;
    document.querySelectorAll(".dock-btn").forEach(b=>b.classList.remove("is-holding"));
    if(hoveredBtn) hoveredBtn.classList.add("is-holding");
    _lgKick();
  }

  function startHold(clientX, btn){
    if(_dockHolding) return;
    _dockHolding = true;
    pill.classList.add("liquid-hold");
    dock.classList.add("is-holding");
    const w = _lg.fixedW;
    if(btn && !didDrag){
      hoveredBtn = btn;
      const cx = (btn.offsetLeft - 5) + btn.offsetWidth / 2;
      _lg.tx = cx - w / 2;
      _lg.tw = w;
      document.querySelectorAll(".dock-btn").forEach(b=>b.classList.remove("is-holding"));
      btn.classList.add("is-holding");
      _lgKick();
    } else {
      moveFreeTo(clientX);
    }
  }

  function endHold(){
    isDown = false;
    clearTimeout(holdTimer); holdTimer = null;
    if(!_dockHolding) return;
    _dockHolding = false;
    pill.classList.remove("liquid-hold");
    dock.classList.remove("is-holding");
    document.querySelectorAll(".dock-btn").forEach(b=>b.classList.remove("is-holding"));
    if(didDrag && hoveredBtn && hoveredBtn.dataset.tab){
      openTab(hoveredBtn.dataset.tab, hoveredBtn);
    } else {
      const act = document.querySelector(".dock-btn.active");
      if(act) movePill(act);
    }
    didDrag = false;
    hoveredBtn = null;
    _lgKick();
  }

  dock.addEventListener("pointerdown", e=>{
    const btn = e.target.closest(".dock-btn");
    if(!btn) return;
    isDown = true;
    didDrag = false;
    startX = e.clientX;
    hoveredBtn = btn;
    cacheLayout();
    clearTimeout(holdTimer);
    holdTimer = setTimeout(()=>startHold(e.clientX, btn), 95);
  }, { passive: true });

  window.addEventListener("pointermove", e=>{
    if(!isDown) return;
    if(Math.abs(e.clientX - startX) > 6){
      didDrag = true;
      clearTimeout(holdTimer);
      if(!_dockHolding) startHold(e.clientX, null);
    }
    if(_dockHolding && didDrag){
      moveFreeTo(e.clientX);
    }
  }, { passive: true });

  window.addEventListener("pointerup", endHold, { passive: true });
  window.addEventListener("pointercancel", endHold, { passive: true });
})();
async function checkVscode(){
  const el = document.getElementById("vscodeStatus");
  if(!el) return;
  try{
    const d = await api("/dash/api/vscode/status");
    if(d && d.ok){
      el.innerHTML = d.running ? '<span style="color:#4ade80">● Đang chạy tại cổng 8082</span>' : '<span style="color:#f87171">● Đã tắt</span>';
    }
  }catch(e){ el.textContent = "Không kiểm tra được."; }
}
async function toggleVscode(action){
  const el = document.getElementById("vscodeStatus");
  if(el) el.textContent = action === "start" ? "Đang bật code-server..." : "Đang tắt code-server...";
  try{
    const d = await api("/dash/api/vscode/toggle", {method:"POST", body:JSON.stringify({action})});
    if(typeof toast === "function") toast(d.message || (d.ok ? "Xong!" : d.error));
    setTimeout(checkVscode, 400);
  }catch(e){
    if(el) el.textContent = "Lỗi kết nối khi điều khiển VS Code.";
  }
}
function openTab(id, el){
  if(id === "termux") setTimeout(checkVscode, 50);
  document.querySelectorAll(".dock-btn").forEach(t=>t.classList.remove("active"));
  document.querySelectorAll(".pane").forEach(p=>p.classList.remove("active"));
  const targetBtn = el || document.querySelector(`.dock-btn[data-tab="${id}"]`);
  if(targetBtn){ targetBtn.classList.add("active"); movePill(targetBtn); }
  document.getElementById("pane-"+id).classList.add("active");
  if(id==="features" && !window._featLoaded){ window._featLoaded=true; loadAllCommands(false); }
  window.scrollTo({top:0, behavior:"smooth"});
}
window.addEventListener("load", ()=>movePill(document.querySelector(".dock-btn.active")));
window.addEventListener("resize", ()=>movePill(document.querySelector(".dock-btn.active")));
function fmtUp(s){
  const d=Math.floor(s/86400),h=Math.floor((s%86400)/3600),m=Math.floor((s%3600)/60);
  return (d?d+"d ":"")+h+"h "+m+"m";
}
function esc(s){
  return String(s??"").replace(/[&<>"']/g,m=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[m]));
}
async function api(path, opts={}){
  const r = await fetch(path + (path.includes("?")?"&":"?") + "token=" + encodeURIComponent(TOKEN), {
    ...opts, headers: {...hdr(), ...(opts.headers||{})}
  });
  return r.json();
}

async function refresh(){
  const d = await api("/dash/api/state");
  if(!d.ok){document.getElementById("botName").textContent="Token sai";return;}
  document.getElementById("botName").textContent = d.bot.name || "Online";
  document.getElementById("ping").textContent = d.bot.ping_ms + " ms";
  document.getElementById("uptime").textContent = fmtUp(d.bot.uptime_seconds);
  document.getElementById("guilds").textContent = d.bot.guilds + " / " + d.bot.channels;
  document.getElementById("users").textContent = d.bot.users;
  document.getElementById("cogs").textContent = d.bot.cogs + " / " + d.bot.commands;
  document.getElementById("ram").textContent = d.system.ram ? `${d.system.ram.percent}% (${d.system.ram.used_mb}MB)` : "N/A";
  document.getElementById("disk").textContent = `${d.system.disk.percent}% (${d.system.disk.free_gb}GB free)`;
  document.getElementById("shards").textContent = d.bot.shard_count;

  const shTxt = d.bot.shards.map(s=>`Shard #${s.id}: ${s.ping_ms}ms (${s.guilds} sv)`).join(" • ");
  document.getElementById("sysDetail").textContent =
    `OS: ${d.system.os} | Python: ${d.system.python} | discord.py: ${d.system.discord_py}\n` +
    `Chế độ: ${d.bot.sharded ? "AutoShardedBot" : "Bot"} | ${shTxt || "1 kết nối"}`;

  document.getElementById("cogList").innerHTML = d.extensions.map(ext=>
    `<div class="item"><span><code>${esc(ext)}</code></span><div class="row" style="margin:0"><button class="sec sm" onclick="cogAction('${esc(ext)}','reload')">Reload</button><button class="bad sm" onclick="cogAction('${esc(ext)}','unload')">Unload</button></div></div>`
  ).join("");

  const gsel = document.getElementById("manageGuildSelect");
  const curG = gsel.value;
  gsel.innerHTML = d.guilds.map(g=>`<option value="${g.id}">${esc(g.name)} (${g.member_count})</option>`).join("");
  if(curG) gsel.value = curG;

  document.getElementById("guildList").innerHTML = d.guilds.map(g=>
    `<div class="item"><div><strong>${esc(g.name)}</strong><br><small style="color:var(--muted)">${g.id} • ${g.member_count} tv</small></div><button class="sec sm" onclick="inspectGuild('${g.id}')">Xem</button></div>`
  ).join("") || "Không có server.";

  document.getElementById("secList").innerHTML = d.security.map(x=>
    `<div class="item"><span>${esc(x.file)}</span><span class="${x.exists?'warn-txt':'ok-txt'}">${x.exists?'Đang có cục bộ':'Không có'}</span></div>`
  ).join("");

  const gh = d.github;
  document.getElementById("ghStatus").textContent = gh.available
    ? (gh.configured ? `Repo: ${gh.repo} (${gh.branch}) • Sẵn sàng backup` : "GitHubSync đang chạy nhưng chưa cấu hình.")
    : "Chưa nạp cog GitHubSync.";
}

function toggleAuto(){
  autoOn = !autoOn;
  document.getElementById("autoTxt").textContent = autoOn ? "BẬT" : "TẮT";
}

async function powerAction(action){
  const label = action === "restart" ? "Khởi động lại (Restart)" : "Tắt hẳn (Shutdown)";
  if(!confirm(`Bạn chắc chắn muốn ${label} bot?`)) return;
  const d = await api("/dash/api/power", {method:"POST", body:JSON.stringify({action})});
  const txt = d.ok ? `✅ Đã gửi lệnh ${label}...` : `❌ ${d.error}`;
  document.getElementById("quickLog").textContent = txt;
  document.getElementById("powerLog").textContent = txt;
}

async function wakeLock(mode){
  const d = await api("/dash/api/wakelock", {method:"POST", body:JSON.stringify({mode})});
  document.getElementById("powerLog").textContent = d.ok ? `✅ ${d.message}` : `❌ ${d.error}`;
}

async function syncSlash(){
  const d = await api("/dash/api/sync_slash", {method:"POST"});
  const txt = d.ok ? `✅ Đã sync ${d.count} lệnh slash!` : `❌ ${d.error}`;
  document.getElementById("quickLog").textContent = txt;
  document.getElementById("powerLog").textContent = txt;
}

async function quickReloadAll(){
  document.getElementById("quickLog").textContent = "Đang reload tất cả cogs...";
  const d = await api("/dash/api/reload", {method:"POST", body:JSON.stringify({cog:"all"})});
  const txt = d.ok ? `✅ Thành công: ${d.reloaded.length} | Lỗi: ${d.failed.length}` : "❌ " + d.error;
  document.getElementById("quickLog").textContent = txt;
  document.getElementById("reloadLog").textContent = txt;
  refresh();
}

async function quickReloadData(){
  document.getElementById("quickLog").textContent = "Đang nạp lại bot_data.json...";
  const d = await api("/dash/api/reload_data", {method:"POST", body:"{}"});
  const txt = d.ok ? `✅ ${d.message}` : "❌ " + (d.error || "failed");
  document.getElementById("quickLog").textContent = txt;
  refresh();
}

async function cogAction(ext, action){
  const log = document.getElementById("reloadLog");
  const d = await api("/dash/api/cog_action", {method:"POST", body:JSON.stringify({ext, action})});
  log.textContent = d.ok ? `✅ ${action}: ${ext}` : `❌ ${d.error}`;
  refresh();
}

async function loadCustomCog(){
  const c = document.getElementById("customCog").value.trim();
  if(!c) return;
  const d = await api("/dash/api/reload", {method:"POST", body:JSON.stringify({cog:c})});
  document.getElementById("reloadLog").textContent = d.ok ? `✅ Đã nạp/reload: ${d.extension}` : `❌ ${d.error}`;
  refresh();
}

async function setPresence(){
  const d = await api("/dash/api/presence", {
    method:"POST",
    body:JSON.stringify({
      status: document.getElementById("statusMode").value,
      type: document.getElementById("actType").value,
      text: document.getElementById("actText").value.trim()
    })
  });
  document.getElementById("presenceLog").textContent = d.ok ? "✅ Đã cập nhật trạng thái!" : ("❌ " + d.error);
}

async function sendMsg(){
  const t = document.getElementById("sendTargetType").value;
  const id = document.getElementById("sendTargetId").value.trim();
  const content = document.getElementById("msgText").value.trim();
  const d = await api("/dash/api/send", {method:"POST", body:JSON.stringify({target_type:t, target_id:id, content})});
  document.getElementById("sendLog").textContent = d.ok ? "✅ Đã gửi thành công!" : ("❌ " + d.error);
  if(d.ok) document.getElementById("msgText").value = "";
}

async function createChannel(){
  const d = await api("/dash/api/channel/create", {
    method:"POST",
    body:JSON.stringify({
      guild_id: document.getElementById("manageGuildSelect").value,
      name: document.getElementById("newChName").value.trim(),
      type: document.getElementById("newChType").value,
      category_id: document.getElementById("newChCat").value.trim(),
    })
  });
  document.getElementById("chLog").textContent = d.ok ? `✅ Đã tạo #${d.name} (${d.id})` : ("❌ " + d.error);
}

async function lockdownGuild(){
  if(!confirm("Ẩn toàn bộ kênh/voice/danh mục khỏi @everyone trong server này?")) return;
  const d = await api("/dash/api/guild/lockdown", {
    method:"POST",
    body:JSON.stringify({guild_id: document.getElementById("manageGuildSelect").value})
  });
  document.getElementById("chLog").textContent = d.ok ? `🔒 Đã ẩn: ${d.locked} | Lỗi: ${d.failed}` : ("❌ " + d.error);
}

function runQuick(cmd){
  document.getElementById("shellCmd").value = cmd;
  runTermux();
}

async function runTermux(){
  const cmd = document.getElementById("shellCmd").value.trim();
  if(!cmd) return;
  const out = document.getElementById("termOut");
  out.textContent = `$ ${cmd}\n⏳ Đang chạy...`;
  const d = await api("/dash/api/termux", {method:"POST", body:JSON.stringify({cmd})});
  if(!d.ok){ out.textContent = `$ ${cmd}\n❌ ${d.error}`; return; }
  out.textContent = `$ ${cmd}\n[exit ${d.code}]\n${d.output || "(không có output)"}`;
}

async function inspectGuild(gid){
  const el = document.getElementById("guildDetail");
  el.textContent = "Đang tải...";
  const d = await api("/dash/api/guild/" + gid);
  if(!d.ok){el.textContent = "❌ " + d.error; return;}
  el.innerHTML =
    `<strong>${esc(d.name)}</strong> (${d.channels.length} kênh • ${d.roles.length} roles)<br><br>` +
    `<strong>Kênh:</strong><br>` +
    d.channels.map(c=>`• ${esc(c.name)} <small>(${c.type} | ${c.id})</small>`).join("<br>") +
    `<br><br><strong>Roles:</strong><br>` +
    d.roles.slice(0,25).map(r=>`• ${esc(r.name)} <small>(${r.members} tv)</small>`).join("<br>");
}

async function loadMessages(){
  const cid = document.getElementById("viewChId").value.trim();
  const limit = document.getElementById("viewLimit").value || 15;
  const box = document.getElementById("msgList");
  if(!cid) return;
  box.innerHTML = "<div class='log'>Đang tải tin...</div>";
  const d = await api(`/dash/api/channel/${cid}/messages?limit=${limit}`);
  if(!d.ok){box.innerHTML = `<div class='log'>❌ ${esc(d.error)}</div>`; return;}
  box.innerHTML = d.messages.map(m=>
    `<div class="msg"><div style="display:flex;justify-content:space-between;gap:8px"><strong>${esc(m.author)}</strong><button class="bad sm" onclick="delMsg('${cid}','${m.id}')">Xóa</button></div><div style="margin:4px 0">${esc(m.content || "[embed/file]")}</div><small>${m.id}</small></div>`
  ).join("") || "<div class='log'>Trống.</div>";
}
async function delMsg(cid, mid){
  const d = await api(`/dash/api/channel/${cid}/messages/${mid}`, {method:"DELETE"});
  if(d.ok) loadMessages();
}
async function purgeMessages(){
  const cid = document.getElementById("viewChId").value.trim();
  const limit = Number(document.getElementById("viewLimit").value || 10);
  if(!cid || !confirm(`Xóa ${limit} tin nhắn gần nhất trong kênh ${cid}?`)) return;
  const d = await api(`/dash/api/channel/${cid}/purge`, {method:"POST", body:JSON.stringify({limit})});
  if(d.ok) loadMessages();
}

async function ghBackup(){
  const log = document.getElementById("ghLog");
  log.textContent = "⏳ Đang backup code lên GitHub...";
  const d = await api("/dash/api/github/backup", {method:"POST"});
  log.textContent = d.ok ? `✅ Xong! Thành công: ${d.uploaded} | Lỗi: ${d.failed} | Bỏ qua: ${d.skipped}\n${d.note||""}` : ("❌ " + d.error);
}
async function ghCleanJson(){
  if(!confirm("Xóa toàn bộ file .json trên repo GitHub?")) return;
  const log = document.getElementById("ghLog");
  log.textContent = "⏳ Đang xóa file .json trên GitHub...";
  const d = await api("/dash/api/github/cleanjson", {method:"POST"});
  log.textContent = d.ok ? `🧹 Đã xóa: ${d.deleted} | Lỗi: ${d.failed}\n${d.note||""}` : ("❌ " + d.error);
}
async function resetToken(){
  if(!confirm("Đổi token Dashboard mới? Link cũ sẽ hết hiệu lực ngay.")) return;
  const d = await api("/dash/api/reset_token", {method:"POST"});
  if(d.ok) alert("Đã đổi token mới! Gõ t!frontend hoặc /frontend trên Discord để lấy link mới.");
}



async function uploadApply(){
  const input = document.getElementById("applyFile");
  const log = document.getElementById("applyLog");
  if(!input.files || !input.files.length){
    log.textContent = "Chọn ít nhất 1 file .zip hoặc .py trước nhé.";
    return;
  }
  log.textContent = "⏳ Đang upload & auto-apply...";
  const fd = new FormData();
  for(const f of input.files) fd.append("file", f);
  const r = await fetch("/dash/api/apply?token=" + encodeURIComponent(TOKEN), {
    method: "POST",
    headers: {"X-Dash-Token": TOKEN},
    body: fd
  });
  const d = await r.json();
  if(!d.ok){ log.textContent = "❌ " + d.error; return; }
  let lines = [`✅ Cập nhật ${d.saved.length} file: ${d.saved.join(", ") || "Không có"}`];
  if(d.reloaded.length) lines.push(`🔄 Đã reload: ${d.reloaded.join(", ")}`);
  if(d.failed.length) lines.push(`❌ Lỗi: ${d.failed.join(" | ")}`);
  if(d.skipped.length) lines.push(`⏭️ Bỏ qua: ${d.skipped.join(", ")}`);
  log.textContent = lines.join("\n");
  input.value = "";
  refresh();
}

async function findUser(){
  const q = document.getElementById("findQuery").value.trim();
  const box = document.getElementById("findOut");
  if(!q) return;
  box.textContent = "Đang tìm...";
  const d = await api("/dash/api/finduser", {method:"POST", body:JSON.stringify({query:q})});
  if(!d.ok){ box.textContent = "❌ " + d.error; return; }
  if(!d.users || !d.users.length){ box.textContent = "Không tìm thấy user nào khớp với " + q; return; }
  box.innerHTML = d.users.map(u=>
    `<div class="item">
      <div style="display:flex;align-items:center;gap:8px">
        ${u.avatar?`<img src="${esc(u.avatar)}" style="width:32px;height:32px;border-radius:50%">`:""}
        <div>
          <strong>${esc(u.display_name)}</strong> ${u.bot?"🤖":""}<br>
          <small style="color:var(--muted)">@${esc(u.name)} • ID: <code>${u.id}</code>${u.mutual_count!=null?" • "+u.mutual_count+" sv chung":""}</small>
        </div>
      </div>
      <button class="sec sm" onclick="navigator.clipboard.writeText('${u.id}');this.textContent='Đã copy';setTimeout(()=>this.textContent='Copy ID',1200)">Copy ID</button>
    </div>`
  ).join("");
}

function quickCmd(c){
  document.getElementById("cmdInput").value = c;
  runBotCmd();
}

async function runBotCmd(){
  const raw = document.getElementById("cmdInput").value.trim();
  const out = document.getElementById("cmdOut");
  if(!raw) return;
  const send_real = document.getElementById("cmdSendReal").checked;
  const channel_id = document.getElementById("cmdChannelId").value.trim();
  out.textContent = "⏳ Đang chạy: " + raw;
  const d = await api("/dash/api/runcmd", {
    method:"POST",
    body:JSON.stringify({command:raw, send_real, channel_id})
  });
  if(!d.ok){ out.textContent = "❌ " + d.error; return; }
  out.textContent = d.output || "(Lệnh đã chạy nhưng không có nội dung trả về.)";
}

refresh();
setInterval(()=>{ if(autoOn) refresh(); }, 10000);

let _allCmds = [], _allSlash = [], _curJson = "";
function switchFeatSub(which){
  document.getElementById("subBtnCmds").classList.toggle("active", which==="cmds");
  document.getElementById("subBtnJson").classList.toggle("active", which==="json");
  document.getElementById("featSubCmds").style.display = which==="cmds" ? "" : "none";
  document.getElementById("featSubJson").style.display = which==="json" ? "" : "none";
  if(which==="json" && !window._jsonLoaded){ window._jsonLoaded=true; loadJsonList(); }
}
async function loadAllCommands(force){
  const st = document.getElementById("featStats");
  st.textContent = "Đang tải...";
  const d = await api("/dash/api/commands");
  if(!d.ok){ st.textContent = "Lỗi tải lệnh"; return; }
  _allCmds = d.commands || [];
  _allSlash = d.slash_commands || [];
  const cogs = [...new Set(_allCmds.map(c=>c.cog || "Khác"))].sort();
  const sel = document.getElementById("cmdCogFilter");
  const prev = sel.value;
  sel.innerHTML = `<option value="">Tất cả Cogs (${cogs.length})</option>` + cogs.map(g=>`<option value="${esc(g)}">${esc(g)}</option>`).join("");
  if(cogs.includes(prev)) sel.value = prev;
  st.textContent = `${cogs.length} Cogs • ${_allCmds.length} Lệnh • ${_allSlash.length} Slash`;
  renderCmds();
}
function renderCmds(){
  const q = (document.getElementById("cmdSearch").value || "").trim().toLowerCase();
  const cog = document.getElementById("cmdCogFilter").value;
  const list = _allCmds.filter(c=>{
    if(cog && (c.cog||"Khác") !== cog) return false;
    if(!q) return true;
    const hay = [c.name, (c.aliases||[]).join(" "), c.help||"", c.cog||"", c.signature||""].join(" ").toLowerCase();
    return hay.includes(q);
  });
  document.getElementById("cmdCount").textContent = `Hiển thị ${list.length} / ${_allCmds.length} lệnh prefix` + (_allSlash.length ? ` (+${_allSlash.length} slash)` : "");
  const grid = document.getElementById("cmdGrid");
  if(!list.length){ grid.innerHTML = `<div style="color:var(--muted);font-size:.82rem">Không tìm thấy lệnh khớp.</div>`; return; }
  grid.innerHTML = list.map(c=>{
    const sig = c.signature ? " " + c.signature : "";
    const aliases = (c.aliases && c.aliases.length) ? `<div class="cmd-alias">alias: ${esc(c.aliases.join(", "))}</div>` : "";
    const desc = c.help ? esc(c.help.slice(0, 140)) : "Không có mô tả";
    const fillVal = (c.name + (c.signature ? " " : "")).replace(/'/g, "\\'");
    return `<div class="cmd-card">
      <div class="cmd-head">
        <div class="cmd-name">t!${esc(c.name)}${esc(sig)}</div>
        <span class="cmd-cog">${esc(c.cog||"Khác")}</span>
      </div>
      ${aliases}
      <div class="cmd-desc">${desc}</div>
      <div style="margin-top:auto;display:flex;gap:6px">
        <button class="sec" style="padding:4px 10px;font-size:.74rem" onclick="pickQuickCmd('${fillVal}')">Chọn</button>
        <button style="padding:4px 10px;font-size:.74rem" onclick="pickQuickCmd('${fillVal}', true)">▶ Chạy</button>
      </div>
    </div>`;
  }).join("");
}
function pickQuickCmd(cmdStr, runNow=false){
  const inp = document.getElementById("quickCmdIn");
  inp.value = cmdStr;
  inp.focus();
  window.scrollTo({top:0, behavior:"smooth"});
  if(runNow) runQuickCmd();
}
async function runQuickCmd(){
  const raw = document.getElementById("quickCmdIn").value.trim();
  const out = document.getElementById("quickCmdOut");
  if(!raw) return;
  out.style.display = "";
  out.textContent = "Đang chạy lệnh...";
  const d = await api("/dash/api/runcmd", {
    method:"POST",
    body: JSON.stringify({
      command: raw,
      channel_id: document.getElementById("quickCmdCh").value.trim(),
      send_real: document.getElementById("quickCmdReal").checked
    })
  });
  if(!d.ok){ out.textContent = "❌ " + (d.error || "Lỗi chạy lệnh"); return; }
  out.textContent = d.output || d.message || "✅ Đã thực thi lệnh (không có nội dung trả về).";
}
async function loadJsonList(){
  const el = document.getElementById("jsonFileList");
  el.innerHTML = `<span style="font-size:.78rem;color:var(--muted)">Đang tải danh sách...</span>`;
  const d = await api("/dash/api/json_files");
  if(!d.ok){ el.innerHTML = `<span style="color:#f87171">${esc(d.error||"Lỗi")}</span>`; return; }
  el.innerHTML = (d.files||[]).map(f=>{
    const cls = f.sensitive ? "json-chip locked" : ("json-chip" + (f.name===_curJson?" active":""));
    const title = f.sensitive ? "Bị khoá bảo mật" : `${f.size} B`;
    const clk = f.sensitive ? "" : `onclick="openJsonFile('${esc(f.name)}')"`;
    return `<button class="${cls}" title="${esc(title)}" ${clk}>${f.sensitive?"🔒 ":""}${esc(f.name)} <span style="opacity:.65">(${f.size}B)</span></button>`;
  }).join("");
}
async function openJsonFile(name){
  _curJson = name;
  document.getElementById("jsonEditorWrap").style.display = "";
  document.getElementById("jsonCurName").textContent = "json/" + name;
  document.getElementById("jsonMsg").textContent = "Đang đọc...";
  const d = await api("/dash/api/json_file/" + encodeURIComponent(name));
  if(!d.ok){ document.getElementById("jsonMsg").textContent = "❌ " + (d.error||"Không đọc được"); return; }
  document.getElementById("jsonEditor").value = d.content || "{}";
  document.getElementById("jsonMsg").textContent = `Đã tải (${d.size}B). Nhớ nhấn Lưu sau khi sửa.`;
  loadJsonList();
}
function reloadCurrentJson(){ if(_curJson) openJsonFile(_curJson); }
function formatJsonEditor(){
  const ed = document.getElementById("jsonEditor");
  try { ed.value = JSON.stringify(JSON.parse(ed.value), null, 2); document.getElementById("jsonMsg").textContent = "✨ Đã định dạng JSON hợp lệ."; }
  catch(e){ document.getElementById("jsonMsg").textContent = "❌ Lỗi JSON: " + e.message; }
}
async function saveCurrentJson(){
  if(!_curJson) return;
  const content = document.getElementById("jsonEditor").value;
  try { JSON.parse(content); }
  catch(e){ document.getElementById("jsonMsg").textContent = "❌ JSON chưa hợp lệ, chưa lưu: " + e.message; return; }
  const d = await api("/dash/api/json_file/" + encodeURIComponent(_curJson), {
    method:"POST", body: JSON.stringify({content})
  });
  document.getElementById("jsonMsg").textContent = d.ok ? ("✅ Đã lưu json/" + _curJson + " (đã tạo bản sao lưu .bak).") : ("❌ " + (d.error||"Lỗi lưu"));
  if(d.ok) loadJsonList();
}


let _lastSnap = null;
function proxyImg(url){
  if(!url) return "";
  return "/dash/api/img_proxy?url=" + encodeURIComponent(url) + "&token=" + encodeURIComponent(TOKEN);
}
async function captureSnapshot(){
  const cid = (document.getElementById("viewChId").value || "").trim();
  const limit = document.getElementById("viewLimit").value || "15";
  const st = document.getElementById("snapStatus");
  const pv = document.getElementById("snapPreview");
  const dlBtn = document.getElementById("btnDlSnap");
  if(!cid){ st.textContent = "⚠️ Nhập Channel ID trước khi chụp."; return; }
  st.textContent = "📸 Đang chụp tin nhắn từ Discord...";
  pv.innerHTML = "";
  dlBtn.style.display = "none";
  const d = await api(`/dash/api/snapshot/${encodeURIComponent(cid)}?limit=${encodeURIComponent(limit)}`);
  if(!d.ok){ st.textContent = "❌ " + (d.error || "Không chụp được kênh"); return; }
  _lastSnap = d;
  dlBtn.style.display = "";
  st.textContent = `Đã chụp ${d.messages.length} tin nhắn từ #${d.channel.name} (${d.guild.name}) lúc ${d.captured_at}.`;
  renderSnapshotDOM(d);
}
function renderSnapshotDOM(d){
  const pv = document.getElementById("snapPreview");
  const msgsHtml = (d.messages || []).map(m=>{
    const av = m.avatar_url
      ? `<img class="dc-av" src="${esc(proxyImg(m.avatar_url))}" alt="" onerror="this.style.display='none'">`
      : `<div class="dc-av">${esc((m.author_name||"?")[0].toUpperCase())}</div>`;
    const reply = m.reply_to
      ? `<div class="dc-reply"><strong style="color:#dbdee1">${esc(m.reply_to.author)}</strong> ${esc((m.reply_to.content||"").slice(0,90))}</div>`
      : "";
    const botBadge = m.bot ? `<span class="dc-bot">APP</span>` : "";
    const text = m.content ? `<div class="dc-text">${esc(m.content)}</div>` : "";
    const embeds = (m.embeds || []).map(em=>`<div class="dc-embed" style="border-left-color:${esc(em.color||'#5865f2')}">
      ${em.title ? `<div class="dc-embed-t">${esc(em.title)}</div>` : ""}
      ${em.description ? `<div class="dc-embed-d">${esc(em.description)}</div>` : ""}
    </div>`).join("");
    const atts = (m.attachments || []).map(a=> a.is_image
      ? `<img class="dc-att-img" src="${esc(proxyImg(a.url))}" alt="${esc(a.filename)}">`
      : `<div class="dc-att-file">📎 ${esc(a.filename)}</div>`
    ).join("");
    const reacts = (m.reactions && m.reactions.length)
      ? `<div class="dc-reacts">${m.reactions.map(r=>`<span class="dc-react">${esc(r.emoji)} ${r.count}</span>`).join("")}</div>`
      : "";
    return `<div class="dc-msg">${av}<div class="dc-body">${reply}
      <div class="dc-head"><span class="dc-name" style="color:${esc(m.role_color||'#f2f3f5')}">${esc(m.author_name)}</span>${botBadge}<span class="dc-time">${esc(m.timestamp)}</span></div>
      ${text}${embeds}${atts}${reacts}
    </div></div>`;
  }).join("");
  pv.innerHTML = `<div class="dc-shot">
    <div class="dc-top">
      <div class="dc-top-title"># ${esc(d.channel.name)} <span style="font-weight:400;color:#949ba4">• ${esc(d.guild.name)}</span></div>
      <div class="dc-top-meta">Chụp lúc ${esc(d.captured_at)}</div>
    </div>
    <div class="dc-msgs">${msgsHtml || '<div style="color:#949ba4">Kênh chưa có tin nhắn.</div>'}</div>
  </div>`;
}
function _wrapLines(ctx, text, maxW){
  const out = [];
  for(const para of String(text||"").split("\n")){
    if(!para){ out.push(""); continue; }
    const words = para.split(" ");
    let line = "";
    for(const w of words){
      const test = line ? (line + " " + w) : w;
      if(ctx.measureText(test).width > maxW && line){ out.push(line); line = w; }
      else line = test;
    }
    if(line) out.push(line);
  }
  return out;
}
function _loadImg(src){
  return new Promise(res=>{
    if(!src){ res(null); return; }
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.onload = ()=>res(img);
    img.onerror = ()=>res(null);
    img.src = src;
  });
}
async function downloadSnapshotPNG(){
  if(!_lastSnap) return;
  const st = document.getElementById("snapStatus");
  st.textContent = "⏳ Đang xuất ảnh PNG...";
  const d = _lastSnap;
  const W = 820, PAD = 20, AV = 40, TEXT_X = PAD + AV + 14, MAX_W = W - TEXT_X - PAD;
  const tmp = document.createElement("canvas").getContext("2d");
  tmp.font = "15px system-ui,-apple-system,sans-serif";

  // Preload avatars & image attachments
  const items = [];
  let totalH = 60;
  for(const m of (d.messages || [])){
    const avImg = await _loadImg(m.avatar_url ? proxyImg(m.avatar_url) : "");
    const textLines = m.content ? _wrapLines(tmp, m.content, MAX_W) : [];
    const embBlocks = (m.embeds || []).map(em=>{
      tmp.font = "bold 14px system-ui,sans-serif";
      const tl = em.title ? _wrapLines(tmp, em.title, MAX_W - 28) : [];
      tmp.font = "13px system-ui,sans-serif";
      const dl = em.description ? _wrapLines(tmp, em.description, MAX_W - 28) : [];
      return {color: em.color || "#5865f2", tl, dl, h: 16 + tl.length*19 + dl.length*18 + (tl.length&&dl.length?4:0)};
    });
    tmp.font = "15px system-ui,-apple-system,sans-serif";
    const imgAtts = [];
    for(const a of (m.attachments || [])){
      if(a.is_image){
        const im = await _loadImg(proxyImg(a.url));
        if(im){
          const scale = Math.min(1, 380 / im.width, 220 / im.height);
          imgAtts.push({im, w: Math.round(im.width*scale), h: Math.round(im.height*scale)});
        }
      }
    }
    let bh = 22 + textLines.length * 21;
    if(m.reply_to) bh += 18;
    for(const eb of embBlocks) bh += eb.h + 6;
    for(const ia of imgAtts) bh += ia.h + 8;
    bh = Math.max(bh, AV);
    items.push({m, avImg, textLines, embBlocks, imgAtts, bh});
    totalH += bh + 16;
  }
  totalH += 14;

  const canvas = document.createElement("canvas");
  canvas.width = W * 2; canvas.height = totalH * 2;
  const ctx = canvas.getContext("2d");
  ctx.scale(2, 2);

  // Background
  ctx.fillStyle = "#313338"; ctx.fillRect(0, 0, W, totalH);
  // Header bar
  ctx.fillStyle = "#2b2d31"; ctx.fillRect(0, 0, W, 48);
  ctx.fillStyle = "#1e1f22"; ctx.fillRect(0, 48, W, 1);
  ctx.fillStyle = "#f2f3f5"; ctx.font = "bold 16px system-ui,sans-serif";
  ctx.fillText(`# ${d.channel.name}  •  ${d.guild.name}`, PAD, 30);
  ctx.fillStyle = "#949ba4"; ctx.font = "12px system-ui,sans-serif";
  const mt = `Chụp lúc ${d.captured_at}`;
  ctx.fillText(mt, W - PAD - ctx.measureText(mt).width, 29);

  let y = 62;
  for(const it of items){
    const {m, avImg, textLines, embBlocks, imgAtts, bh} = it;
    // Avatar
    ctx.save();
    ctx.beginPath(); ctx.arc(PAD + AV/2, y + AV/2, AV/2, 0, Math.PI*2); ctx.closePath(); ctx.clip();
    if(avImg){ ctx.drawImage(avImg, PAD, y, AV, AV); }
    else {
      ctx.fillStyle = "#5865f2"; ctx.fillRect(PAD, y, AV, AV);
      ctx.fillStyle = "#fff"; ctx.font = "bold 17px system-ui,sans-serif";
      const ch = (m.author_name||"?")[0].toUpperCase();
      ctx.fillText(ch, PAD + AV/2 - ctx.measureText(ch).width/2, y + 26);
    }
    ctx.restore();

    let cy = y;
    if(m.reply_to){
      ctx.fillStyle = "#949ba4"; ctx.font = "12px system-ui,sans-serif";
      ctx.fillText(`↳ ${m.reply_to.author}: ${(m.reply_to.content||"").slice(0,75)}`, TEXT_X, cy + 12);
      cy += 18;
    }
    // Name + BOT + Time
    ctx.fillStyle = m.role_color || "#f2f3f5";
    ctx.font = "bold 15px system-ui,sans-serif";
    ctx.fillText(m.author_name, TEXT_X, cy + 15);
    let nx = TEXT_X + ctx.measureText(m.author_name).width + 7;
    if(m.bot){
      ctx.fillStyle = "#5865f2";
      ctx.fillRect(nx, cy + 3, 30, 14);
      ctx.fillStyle = "#fff"; ctx.font = "bold 9px system-ui,sans-serif";
      ctx.fillText("APP", nx + 5, cy + 13);
      nx += 37;
    }
    ctx.fillStyle = "#949ba4"; ctx.font = "11px system-ui,sans-serif";
    ctx.fillText(m.timestamp, nx, cy + 15);
    cy += 22;

    // Text
    ctx.fillStyle = "#dbdee1"; ctx.font = "15px system-ui,-apple-system,sans-serif";
    for(const line of textLines){ ctx.fillText(line, TEXT_X, cy + 14); cy += 21; }

    // Embeds
    for(const eb of embBlocks){
      ctx.fillStyle = "#2b2d31"; ctx.fillRect(TEXT_X, cy + 2, MAX_W - 10, eb.h);
      ctx.fillStyle = eb.color; ctx.fillRect(TEXT_X, cy + 2, 4, eb.h);
      let ey = cy + 10;
      ctx.fillStyle = "#f2f3f5"; ctx.font = "bold 14px system-ui,sans-serif";
      for(const l of eb.tl){ ctx.fillText(l, TEXT_X + 12, ey + 13); ey += 19; }
      if(eb.tl.length && eb.dl.length) ey += 4;
      ctx.fillStyle = "#dbdee1"; ctx.font = "13px system-ui,sans-serif";
      for(const l of eb.dl){ ctx.fillText(l, TEXT_X + 12, ey + 12); ey += 18; }
      cy += eb.h + 6;
    }

    // Image attachments
    for(const ia of imgAtts){
      ctx.drawImage(ia.im, TEXT_X, cy + 2, ia.w, ia.h);
      cy += ia.h + 8;
    }
    y += bh + 16;
  }

  const a = document.createElement("a");
  a.download = `discord_${d.channel.name}_${Date.now()}.png`;
  a.href = canvas.toDataURL("image/png");
  a.click();
  st.textContent = `✅ Đã tải ảnh PNG (${d.messages.length} tin nhắn từ #${d.channel.name}).`;
}


function showToast(msg){
  const el = document.getElementById("toast");
  if(!el) return;
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(window._toastT);
  window._toastT = setTimeout(()=>el.classList.remove("show"), 2600);
}
function setAccent(c1, c2){
  document.documentElement.style.setProperty("--accent", c1);
  document.documentElement.style.setProperty("--accent2", c2);
  try { localStorage.setItem("qt_accent", JSON.stringify([c1, c2])); } catch(e){}
  showToast("🎨 Đã đổi màu chủ đề.");
}
function saveNote(){
  try { localStorage.setItem("qt_note", document.getElementById("quickNote").value); } catch(e){}
}
function clearNote(){
  document.getElementById("quickNote").value = "";
  saveNote();
  showToast("🧹 Đã xóa ghi chú.");
}
function addActLog(msg){
  const el = document.getElementById("actLog");
  if(!el) return;
  const ts = new Date().toLocaleTimeString("vi-VN", {hour12:false});
  const arr = JSON.parse(sessionStorage.getItem("qt_act") || "[]");
  arr.unshift(`[${ts}] ${msg}`);
  if(arr.length > 25) arr.pop();
  sessionStorage.setItem("qt_act", JSON.stringify(arr));
  el.innerHTML = arr.map(x=>`<div>${esc(x)}</div>`).join("");
}
function clearActLog(){
  sessionStorage.removeItem("qt_act");
  const el = document.getElementById("actLog");
  if(el) el.innerHTML = "<div>Chưa có thao tác nào.</div>";
}
window.addEventListener("load", ()=>{
  try {
    const a = JSON.parse(localStorage.getItem("qt_accent") || "null");
    if(a && a.length===2){
      document.documentElement.style.setProperty("--accent", a[0]);
      document.documentElement.style.setProperty("--accent2", a[1]);
    }
    const n = localStorage.getItem("qt_note");
    if(n !== null && document.getElementById("quickNote")) document.getElementById("quickNote").value = n;
    const arr = JSON.parse(sessionStorage.getItem("qt_act") || "[]");
    if(arr.length && document.getElementById("actLog"))
      document.getElementById("actLog").innerHTML = arr.map(x=>`<div>${esc(x)}</div>`).join("");
  } catch(e){}
  addActLog("Đã mở Dashboard Quán Trà.");
});

</script>
</body>
</html>
"""


class DashLinkView(discord.ui.View):
    def __init__(self, cog: "DashboardCog"):
        super().__init__(timeout=180)
        self.cog = cog

    @discord.ui.button(label="Mở link Frontend (riêng tư)", emoji="🔐", style=discord.ButtonStyle.primary)
    async def open_link(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self.cog._is_owner(interaction.user.id):
            return await interaction.response.send_message("❌ Chỉ Owner mới xem được link.", ephemeral=True)
        await interaction.response.send_message(self.cog._private_url_text(), ephemeral=True)



import base64 as _b64_mod
_SETUP_PAGE_B64 = "PCFET0NUWVBFIGh0bWw+CjxodG1sIGxhbmc9InZpIj4KPGhlYWQ+CjxtZXRhIGNoYXJzZXQ9IlVURi04Ij4KPG1ldGEgbmFtZT0idmlld3BvcnQiIGNvbnRlbnQ9IndpZHRoPWRldmljZS13aWR0aCwgaW5pdGlhbC1zY2FsZT0xLjAiPgo8dGl0bGU+UXXDoW4gVHLDoDwvdGl0bGU+CjxzdHlsZT4KICA6cm9vdHsKICAgIC0tYmc6IzEzMTcxNTsKICAgIC0tc2lkZWJhcjojMTcxYzE5OwogICAgLS1zdXJmYWNlOiMxYzIyMWU7CiAgICAtLXN1cmZhY2UtMjojMjIyOTI1OwogICAgLS1ib3JkZXI6IzJjMzUzMDsKICAgIC0tYm9yZGVyLXN0cm9uZzojMzk0NTNlOwogICAgLS10ZXh0OiNlZGU4ZGY7CiAgICAtLW11dGVkOiM5NmEwOWE7CiAgICAtLWRpbTojNmM3NjcwOwogICAgLS10ZWE6I2M3YTQ3NDsKICAgIC0tdGVhLWRpbTojOGY3NTUwOwogICAgLS10ZWEtYmc6cmdiYSgxOTksMTY0LDExNiwwLjE0KTsKICAgIC0tbWF0Y2hhOiM2ZTllODI7CiAgICAtLW1hdGNoYS1iZzpyZ2JhKDExMCwxNTgsMTMwLDAuMTQpOwogICAgLS1kYW5nZXI6I2MyNjY1YTsKICAgIC0tZGMtYmc6IzMxMzMzODsKICAgIC0tZGMtZW1iZWQ6IzJiMmQzMTsKICAgIC0tZGMtdGV4dDojZGJkZWUxOwogICAgLS1kYy1tdXRlZDojOTQ5YmE0OwogICAgLS1yYWRpdXM6MTBweDsKICAgIC0tcmFkaXVzLXNtOjdweDsKICAgIC0tZm9udDpzeXN0ZW0tdWksLWFwcGxlLXN5c3RlbSwiU2Vnb2UgVUkiLFJvYm90bywiSGVsdmV0aWNhIE5ldWUiLEFyaWFsLHNhbnMtc2VyaWY7CiAgICAtLXNlcmlmOkdlb3JnaWEsIlRpbWVzIE5ldyBSb21hbiIsc2VyaWY7CiAgICAtLW1vbm86dWktbW9ub3NwYWNlLFNGTW9uby1SZWd1bGFyLENvbnNvbGFzLG1vbm9zcGFjZTsKICB9CiAgKntib3gtc2l6aW5nOmJvcmRlci1ib3h9CiAgaHRtbCxib2R5e21hcmdpbjowO3BhZGRpbmc6MDtiYWNrZ3JvdW5kOnZhcigtLWJnKTtjb2xvcjp2YXIoLS10ZXh0KTtmb250LWZhbWlseTp2YXIoLS1mb250KTtmb250LXNpemU6MTRweDtsaW5lLWhlaWdodDoxLjU7LXdlYmtpdC1mb250LXNtb290aGluZzphbnRpYWxpYXNlZH0KICBidXR0b24saW5wdXQsc2VsZWN0LHRleHRhcmVhe2ZvbnQtZmFtaWx5OmluaGVyaXQ7Zm9udC1zaXplOmluaGVyaXQ7Y29sb3I6aW5oZXJpdH0KCiAgLyogQXV0aCAmIFNlcnZlciBQaWNrZXIgKi8KICAuc2NyZWVue21pbi1oZWlnaHQ6MTAwdmg7ZGlzcGxheTpub25lO2ZsZXgtZGlyZWN0aW9uOmNvbHVtbn0KICAuc2NyZWVuLmFjdGl2ZXtkaXNwbGF5OmZsZXh9CiAgLmF1dGgtd3JhcHtmbGV4OjE7ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmNlbnRlcjtqdXN0aWZ5LWNvbnRlbnQ6Y2VudGVyO3BhZGRpbmc6MjRweDtiYWNrZ3JvdW5kOnJhZGlhbC1ncmFkaWVudCg2NDBweCA0MjBweCBhdCA1MCUgMCUscmdiYSgxOTksMTY0LDExNiwwLjA4KSx0cmFuc3BhcmVudCA2NSUpLHZhcigtLWJnKX0KICAuYXV0aC1jYXJke3dpZHRoOjEwMCU7bWF4LXdpZHRoOjQyMHB4O2JhY2tncm91bmQ6dmFyKC0tc3VyZmFjZSk7Ym9yZGVyOjFweCBzb2xpZCB2YXIoLS1ib3JkZXItc3Ryb25nKTtib3JkZXItcmFkaXVzOjE0cHg7cGFkZGluZzozMnB4IDI4cHg7dGV4dC1hbGlnbjpjZW50ZXI7Ym94LXNoYWRvdzowIDI0cHggNjBweCByZ2JhKDAsMCwwLDAuNDIpfQogIC5hdXRoLWxvZ297d2lkdGg6NTJweDtoZWlnaHQ6NTJweDttYXJnaW46MCBhdXRvIDE2cHg7Ym9yZGVyLXJhZGl1czoxMnB4O2JhY2tncm91bmQ6bGluZWFyLWdyYWRpZW50KDE0NWRlZywjMmEzMzJkLCMxZTI1MjEpO2JvcmRlcjoxcHggc29saWQgdmFyKC0tYm9yZGVyLXN0cm9uZyk7ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmNlbnRlcjtqdXN0aWZ5LWNvbnRlbnQ6Y2VudGVyO2NvbG9yOnZhcigtLXRlYSl9CiAgLmF1dGgtY2FyZCBoMXttYXJnaW46MDtmb250LWZhbWlseTp2YXIoLS1zZXJpZik7Zm9udC1zaXplOjI0cHg7Y29sb3I6dmFyKC0tdGV4dCl9CiAgLmF1dGgtY2FyZCBwe21hcmdpbjoxMHB4IDAgMjRweDtmb250LXNpemU6MTMuNXB4O2NvbG9yOnZhcigtLW11dGVkKTtsaW5lLWhlaWdodDoxLjU1fQogIC5idG4tZGlzY29yZHt3aWR0aDoxMDAlO2Rpc3BsYXk6aW5saW5lLWZsZXg7YWxpZ24taXRlbXM6Y2VudGVyO2p1c3RpZnktY29udGVudDpjZW50ZXI7Z2FwOjEwcHg7cGFkZGluZzoxMXB4IDE2cHg7Ym9yZGVyLXJhZGl1czp2YXIoLS1yYWRpdXMtc20pO2JvcmRlcjoxcHggc29saWQgIzZiNzZmODtiYWNrZ3JvdW5kOiM1ODY1ZjI7Y29sb3I6I2ZmZjtmb250LXdlaWdodDo2MDA7Zm9udC1zaXplOjE0cHg7Y3Vyc29yOnBvaW50ZXI7dHJhbnNpdGlvbjpiYWNrZ3JvdW5kIC4xNXN9CiAgLmJ0bi1kaXNjb3JkOmhvdmVye2JhY2tncm91bmQ6IzQ3NTJjNH0KICAuYXV0aC1mb290e21hcmdpbi10b3A6MThweDtwYWRkaW5nLXRvcDoxNHB4O2JvcmRlci10b3A6MXB4IHNvbGlkIHZhcigtLWJvcmRlcik7Zm9udC1zaXplOjEycHg7Y29sb3I6dmFyKC0tZGltKTtsaW5lLWhlaWdodDoxLjV9CgogIC5waWNrZXItdG9we2hlaWdodDo2MHB4O3BhZGRpbmc6MCAyOHB4O2JvcmRlci1ib3R0b206MXB4IHNvbGlkIHZhcigtLWJvcmRlcik7YmFja2dyb3VuZDp2YXIoLS1zaWRlYmFyKTtkaXNwbGF5OmZsZXg7YWxpZ24taXRlbXM6Y2VudGVyO2p1c3RpZnktY29udGVudDpzcGFjZS1iZXR3ZWVuO2dhcDoxMnB4fQogIC5waWNrZXItdXNlcntkaXNwbGF5OmZsZXg7YWxpZ24taXRlbXM6Y2VudGVyO2dhcDoxMHB4O2ZvbnQtc2l6ZToxM3B4O2NvbG9yOnZhcigtLXRleHQpfQogIC5waWNrZXItdXNlciAubWV0YXtjb2xvcjp2YXIoLS1kaW0pO2ZvbnQtc2l6ZToxMS41cHh9CiAgLnBpY2tlci1ib2R5e21heC13aWR0aDo5NjBweDt3aWR0aDoxMDAlO21hcmdpbjowIGF1dG87cGFkZGluZzozNHB4IDI0cHggNjBweH0KICAucGlja2VyLWhlYWR7ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmZsZXgtZW5kO2p1c3RpZnktY29udGVudDpzcGFjZS1iZXR3ZWVuO2dhcDoxNHB4O2ZsZXgtd3JhcDp3cmFwO21hcmdpbi1ib3R0b206MjJweH0KICAucGlja2VyLWhlYWQgaDF7bWFyZ2luOjA7Zm9udC1mYW1pbHk6dmFyKC0tc2VyaWYpO2ZvbnQtc2l6ZToyNnB4fQogIC5waWNrZXItaGVhZCBwe21hcmdpbjo1cHggMCAwO2NvbG9yOnZhcigtLW11dGVkKTtmb250LXNpemU6MTMuNXB4fQogIC5ndWlsZC1ncmlke2Rpc3BsYXk6Z3JpZDtncmlkLXRlbXBsYXRlLWNvbHVtbnM6cmVwZWF0KGF1dG8tZmlsbCxtaW5tYXgoMjcwcHgsMWZyKSk7Z2FwOjE0cHh9CiAgLmd1aWxkLWNhcmR7YmFja2dyb3VuZDp2YXIoLS1zdXJmYWNlKTtib3JkZXI6MXB4IHNvbGlkIHZhcigtLWJvcmRlcik7Ym9yZGVyLXJhZGl1czp2YXIoLS1yYWRpdXMpO3BhZGRpbmc6MThweDtkaXNwbGF5OmZsZXg7ZmxleC1kaXJlY3Rpb246Y29sdW1uO2dhcDoxNHB4O3RyYW5zaXRpb246Ym9yZGVyLWNvbG9yIC4xNXMsYmFja2dyb3VuZCAuMTVzfQogIC5ndWlsZC1jYXJkOmhvdmVye2JvcmRlci1jb2xvcjp2YXIoLS1ib3JkZXItc3Ryb25nKTtiYWNrZ3JvdW5kOiMxZjI2MjJ9CiAgLmd1aWxkLXJvd3tkaXNwbGF5OmZsZXg7YWxpZ24taXRlbXM6Y2VudGVyO2dhcDoxMnB4fQogIC5ndWlsZC1hdnt3aWR0aDo0NnB4O2hlaWdodDo0NnB4O2JvcmRlci1yYWRpdXM6MTFweDtmbGV4OjAgMCA0NnB4O2JhY2tncm91bmQ6IzI2MmUyOTtib3JkZXI6MXB4IHNvbGlkIHZhcigtLWJvcmRlci1zdHJvbmcpO2NvbG9yOnZhcigtLXRlYSk7ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmNlbnRlcjtqdXN0aWZ5LWNvbnRlbnQ6Y2VudGVyO2ZvbnQtZmFtaWx5OnZhcigtLXNlcmlmKTtmb250LXdlaWdodDo3MDA7Zm9udC1zaXplOjE3cHh9CiAgLmd1aWxkLWF2LnVuaW52aXRlZHtjb2xvcjp2YXIoLS1kaW0pO2JhY2tncm91bmQ6IzE5MWUxYn0KICAuZ3VpbGQtbmFtZXtmb250LXdlaWdodDo2MDA7Zm9udC1zaXplOjE1cHg7Y29sb3I6dmFyKC0tdGV4dCl9CiAgLmd1aWxkLXN1Yntmb250LXNpemU6MTJweDtjb2xvcjp2YXIoLS1tdXRlZCk7bWFyZ2luLXRvcDoycHh9CiAgLmd1aWxkLWJhZGdle2Rpc3BsYXk6aW5saW5lLWZsZXg7YWxpZ24taXRlbXM6Y2VudGVyO2dhcDo1cHg7Zm9udC1zaXplOjExLjVweDtjb2xvcjp2YXIoLS1tYXRjaGEpfQogIC5ndWlsZC1iYWRnZS5vZmZ7Y29sb3I6dmFyKC0tZGltKX0KICAuZ3VpbGQtZm9vdHtkaXNwbGF5OmZsZXg7YWxpZ24taXRlbXM6Y2VudGVyO2p1c3RpZnktY29udGVudDpzcGFjZS1iZXR3ZWVuO2dhcDo4cHg7cGFkZGluZy10b3A6MTJweDtib3JkZXItdG9wOjFweCBzb2xpZCB2YXIoLS1ib3JkZXIpfQoKICAvKiBMYXlvdXQgKi8KICAuYXBwe2Rpc3BsYXk6bm9uZTttaW4taGVpZ2h0OjEwMHZofQogIC5hcHAuYWN0aXZle2Rpc3BsYXk6ZmxleH0KICAuc2lkZWJhcnt3aWR0aDoyNDhweDtmbGV4OjAgMCAyNDhweDtiYWNrZ3JvdW5kOnZhcigtLXNpZGViYXIpO2JvcmRlci1yaWdodDoxcHggc29saWQgdmFyKC0tYm9yZGVyKTtkaXNwbGF5OmZsZXg7ZmxleC1kaXJlY3Rpb246Y29sdW1uO3Bvc2l0aW9uOnN0aWNreTt0b3A6MDtoZWlnaHQ6MTAwdmg7b3ZlcmZsb3cteTphdXRvO3otaW5kZXg6NDA7dHJhbnNpdGlvbjp0cmFuc2Zvcm0gLjIycyBlYXNlfQogIC5icmFuZHtwYWRkaW5nOjE4cHggMThweCAxNHB4O2JvcmRlci1ib3R0b206MXB4IHNvbGlkIHZhcigtLWJvcmRlcik7ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmNlbnRlcjtnYXA6MTFweH0KICAuYnJhbmQtbWFya3t3aWR0aDozNHB4O2hlaWdodDozNHB4O2JvcmRlci1yYWRpdXM6OHB4O2JhY2tncm91bmQ6bGluZWFyLWdyYWRpZW50KDE0NWRlZywjMmEzMzJkLCMxZTI1MjEpO2JvcmRlcjoxcHggc29saWQgdmFyKC0tYm9yZGVyLXN0cm9uZyk7ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmNlbnRlcjtqdXN0aWZ5LWNvbnRlbnQ6Y2VudGVyO2NvbG9yOnZhcigtLXRlYSk7ZmxleDowIDAgMzRweH0KICAuYnJhbmQtbmFtZXtmb250LWZhbWlseTp2YXIoLS1zZXJpZik7Zm9udC1zaXplOjE3cHg7Zm9udC13ZWlnaHQ6NzAwO2xldHRlci1zcGFjaW5nOi4ycHg7Y29sb3I6dmFyKC0tdGV4dCk7bGluZS1oZWlnaHQ6MS4xfQogIC5icmFuZC1zdWJ7Zm9udC1zaXplOjExLjVweDtjb2xvcjp2YXIoLS1tdXRlZCk7bWFyZ2luLXRvcDoycHh9CgogIC5zZXJ2ZXItcGlja2Vye3BhZGRpbmc6MTJweCAxNHB4IDZweH0KICAuc2VydmVyLXBpY2tlciBsYWJlbHtkaXNwbGF5OmJsb2NrO2ZvbnQtc2l6ZToxMXB4O3RleHQtdHJhbnNmb3JtOnVwcGVyY2FzZTtsZXR0ZXItc3BhY2luZzouMDhlbTtjb2xvcjp2YXIoLS1kaW0pO21hcmdpbi1ib3R0b206NnB4O3BhZGRpbmctbGVmdDoycHh9CiAgLnNlcnZlci1zZWxlY3R7d2lkdGg6MTAwJTtiYWNrZ3JvdW5kOnZhcigtLXN1cmZhY2UpO2JvcmRlcjoxcHggc29saWQgdmFyKC0tYm9yZGVyKTtib3JkZXItcmFkaXVzOnZhcigtLXJhZGl1cy1zbSk7cGFkZGluZzo4cHggMTBweDtjb2xvcjp2YXIoLS10ZXh0KTtjdXJzb3I6cG9pbnRlcjtvdXRsaW5lOm5vbmV9CiAgLnNlcnZlci1zZWxlY3Q6Zm9jdXN7Ym9yZGVyLWNvbG9yOnZhcigtLXRlYSl9CgogIC5uYXYtZ3JvdXB7cGFkZGluZzoxMHB4IDEwcHggNHB4fQogIC5uYXYtbGFiZWx7Zm9udC1zaXplOjEwLjVweDtmb250LXdlaWdodDo2MDA7dGV4dC10cmFuc2Zvcm06dXBwZXJjYXNlO2xldHRlci1zcGFjaW5nOi4wOWVtO2NvbG9yOnZhcigtLWRpbSk7cGFkZGluZzo2cHggMTBweCA0cHh9CiAgLm5hdi1pdGVte3dpZHRoOjEwMCU7ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmNlbnRlcjtqdXN0aWZ5LWNvbnRlbnQ6c3BhY2UtYmV0d2VlbjtnYXA6OXB4O3BhZGRpbmc6OHB4IDEwcHg7Ym9yZGVyLXJhZGl1czp2YXIoLS1yYWRpdXMtc20pO2JvcmRlcjoxcHggc29saWQgdHJhbnNwYXJlbnQ7YmFja2dyb3VuZDp0cmFuc3BhcmVudDtjb2xvcjp2YXIoLS1tdXRlZCk7Y3Vyc29yOnBvaW50ZXI7dGV4dC1hbGlnbjpsZWZ0O3RyYW5zaXRpb246YmFja2dyb3VuZCAuMTVzLGNvbG9yIC4xNXMsYm9yZGVyLWNvbG9yIC4xNXM7bWFyZ2luLWJvdHRvbToycHh9CiAgLm5hdi1pdGVtOmhvdmVye2JhY2tncm91bmQ6cmdiYSgyNTUsMjU1LDI1NSwwLjAzNSk7Y29sb3I6dmFyKC0tdGV4dCl9CiAgLm5hdi1pdGVtLmFjdGl2ZXtiYWNrZ3JvdW5kOnZhcigtLXN1cmZhY2UtMik7Y29sb3I6dmFyKC0tdGV4dCk7Ym9yZGVyLWNvbG9yOnZhcigtLWJvcmRlci1zdHJvbmcpfQogIC5uYXYtaXRlbSAubGVmdHtkaXNwbGF5OmZsZXg7YWxpZ24taXRlbXM6Y2VudGVyO2dhcDo5cHg7bWluLXdpZHRoOjB9CiAgLm5hdi1pdGVtIHN2Z3t3aWR0aDoxNnB4O2hlaWdodDoxNnB4O2ZsZXg6MCAwIDE2cHg7b3BhY2l0eTouODJ9CiAgLm5hdi1pdGVtLmFjdGl2ZSBzdmd7Y29sb3I6dmFyKC0tdGVhKTtvcGFjaXR5OjF9CiAgLm5hdi1kb3R7d2lkdGg6NnB4O2hlaWdodDo2cHg7Ym9yZGVyLXJhZGl1czo1MCU7YmFja2dyb3VuZDp2YXIoLS1tYXRjaGEpO2ZsZXg6MCAwIDZweH0KICAubmF2LWRvdC5vZmZ7YmFja2dyb3VuZDojNDM0YzQ3fQoKICAuc2lkZWJhci1mb290ZXJ7bWFyZ2luLXRvcDphdXRvO3BhZGRpbmc6MTJweCAxNHB4O2JvcmRlci10b3A6MXB4IHNvbGlkIHZhcigtLWJvcmRlcik7ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmNlbnRlcjtnYXA6MTBweDtmb250LXNpemU6MTJweDtjb2xvcjp2YXIoLS1tdXRlZCl9CiAgLmF2YXRhci1zcXt3aWR0aDozMHB4O2hlaWdodDozMHB4O2JvcmRlci1yYWRpdXM6N3B4O2JhY2tncm91bmQ6IzI2MmUyOTtib3JkZXI6MXB4IHNvbGlkIHZhcigtLWJvcmRlci1zdHJvbmcpO2Rpc3BsYXk6ZmxleDthbGlnbi1pdGVtczpjZW50ZXI7anVzdGlmeS1jb250ZW50OmNlbnRlcjtjb2xvcjp2YXIoLS10ZWEpO2ZvbnQtd2VpZ2h0OjcwMDtmb250LXNpemU6MTJweDtvdmVyZmxvdzpoaWRkZW59CgogIC5tYWlue2ZsZXg6MTttaW4td2lkdGg6MDtkaXNwbGF5OmZsZXg7ZmxleC1kaXJlY3Rpb246Y29sdW1ufQogIC50b3BiYXJ7aGVpZ2h0OjU2cHg7cGFkZGluZzowIDI0cHg7Ym9yZGVyLWJvdHRvbToxcHggc29saWQgdmFyKC0tYm9yZGVyKTtiYWNrZ3JvdW5kOnJnYmEoMTksMjMsMjEsMC45Mik7cG9zaXRpb246c3RpY2t5O3RvcDowO3otaW5kZXg6MzA7ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmNlbnRlcjtqdXN0aWZ5LWNvbnRlbnQ6c3BhY2UtYmV0d2VlbjtnYXA6MTJweH0KICAudG9wYmFyLWxlZnR7ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmNlbnRlcjtnYXA6MTJweDttaW4td2lkdGg6MH0KICAubWVudS1idG57ZGlzcGxheTpub25lO2JhY2tncm91bmQ6dmFyKC0tc3VyZmFjZSk7Ym9yZGVyOjFweCBzb2xpZCB2YXIoLS1ib3JkZXIpO2JvcmRlci1yYWRpdXM6dmFyKC0tcmFkaXVzLXNtKTt3aWR0aDozNHB4O2hlaWdodDozNHB4O2FsaWduLWl0ZW1zOmNlbnRlcjtqdXN0aWZ5LWNvbnRlbnQ6Y2VudGVyO2N1cnNvcjpwb2ludGVyO2NvbG9yOnZhcigtLXRleHQpfQogIC5jcnVtYntmb250LXNpemU6MTMuNXB4O2NvbG9yOnZhcigtLW11dGVkKTt3aGl0ZS1zcGFjZTpub3dyYXA7b3ZlcmZsb3c6aGlkZGVuO3RleHQtb3ZlcmZsb3c6ZWxsaXBzaXN9CiAgLmNydW1iIHN0cm9uZ3tjb2xvcjp2YXIoLS10ZXh0KTtmb250LXdlaWdodDo2MDB9CiAgLnRvcGJhci1yaWdodHtkaXNwbGF5OmZsZXg7YWxpZ24taXRlbXM6Y2VudGVyO2dhcDo4cHh9CiAgLmNsb2NrLXBpbGx7Zm9udC1mYW1pbHk6dmFyKC0tbW9ubyk7Zm9udC1zaXplOjExLjVweDtjb2xvcjp2YXIoLS1tdXRlZCk7cGFkZGluZzo0cHggOXB4O2JvcmRlci1yYWRpdXM6OTk5cHg7YmFja2dyb3VuZDp2YXIoLS1zdXJmYWNlKTtib3JkZXI6MXB4IHNvbGlkIHZhcigtLWJvcmRlcil9CiAgLnN0YXR1cy1waWxse2Rpc3BsYXk6ZmxleDthbGlnbi1pdGVtczpjZW50ZXI7Z2FwOjdweDtmb250LXNpemU6MTJweDtjb2xvcjp2YXIoLS1tdXRlZCk7cGFkZGluZzo1cHggMTBweDtib3JkZXItcmFkaXVzOjk5OXB4O2JhY2tncm91bmQ6dmFyKC0tc3VyZmFjZSk7Ym9yZGVyOjFweCBzb2xpZCB2YXIoLS1ib3JkZXIpfQogIC5zdGF0dXMtcGlsbCAucHVsc2V7d2lkdGg6N3B4O2hlaWdodDo3cHg7Ym9yZGVyLXJhZGl1czo1MCU7YmFja2dyb3VuZDp2YXIoLS1tYXRjaGEpfQoKICAuYnRue2Rpc3BsYXk6aW5saW5lLWZsZXg7YWxpZ24taXRlbXM6Y2VudGVyO2p1c3RpZnktY29udGVudDpjZW50ZXI7Z2FwOjdweDtwYWRkaW5nOjdweCAxM3B4O2JvcmRlci1yYWRpdXM6dmFyKC0tcmFkaXVzLXNtKTtib3JkZXI6MXB4IHNvbGlkIHZhcigtLWJvcmRlci1zdHJvbmcpO2JhY2tncm91bmQ6dmFyKC0tc3VyZmFjZS0yKTtjb2xvcjp2YXIoLS10ZXh0KTtmb250LXdlaWdodDo1MDA7Y3Vyc29yOnBvaW50ZXI7dHJhbnNpdGlvbjpiYWNrZ3JvdW5kIC4xNXMsYm9yZGVyLWNvbG9yIC4xNXMsb3BhY2l0eSAuMTVzfQogIC5idG46aG92ZXJ7YmFja2dyb3VuZDojMjkzMjJkO2JvcmRlci1jb2xvcjojNDY1NDRjfQogIC5idG4tcHJpbWFyeXtiYWNrZ3JvdW5kOnZhcigtLXRlYSk7Y29sb3I6IzE3MTUxMDtib3JkZXItY29sb3I6dmFyKC0tdGVhKTtmb250LXdlaWdodDo2MDB9CiAgLmJ0bi1wcmltYXJ5OmhvdmVye2JhY2tncm91bmQ6I2Q0YjQ4ODtib3JkZXItY29sb3I6I2Q0YjQ4OH0KICAuYnRuLWRhbmdlcntiYWNrZ3JvdW5kOnRyYW5zcGFyZW50O2JvcmRlci1jb2xvcjpyZ2JhKDE5NCwxMDIsOTAsLjQ1KTtjb2xvcjojZTI4YjdmfQogIC5idG4tZGFuZ2VyOmhvdmVye2JhY2tncm91bmQ6cmdiYSgxOTQsMTAyLDkwLC4xMil9CiAgLmJ0bi1naG9zdHtiYWNrZ3JvdW5kOnRyYW5zcGFyZW50O2JvcmRlci1jb2xvcjp0cmFuc3BhcmVudDtjb2xvcjp2YXIoLS1tdXRlZCl9CiAgLmJ0bi1naG9zdDpob3ZlcntiYWNrZ3JvdW5kOnJnYmEoMjU1LDI1NSwyNTUsMC4wNCk7Y29sb3I6dmFyKC0tdGV4dCl9CiAgLmJ0bi1zbXtwYWRkaW5nOjVweCAxMHB4O2ZvbnQtc2l6ZToxMi41cHh9CgogIC5jb250ZW50e3BhZGRpbmc6MjRweDttYXgtd2lkdGg6MTIwMHB4O3dpZHRoOjEwMCU7bWFyZ2luOjAgYXV0byA4OHB4fQogIC5wYWdlLWhlYWR7ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmZsZXgtZW5kO2p1c3RpZnktY29udGVudDpzcGFjZS1iZXR3ZWVuO2dhcDoxNnB4O2ZsZXgtd3JhcDp3cmFwO21hcmdpbi1ib3R0b206MjBweDtwYWRkaW5nLWJvdHRvbToxNnB4O2JvcmRlci1ib3R0b206MXB4IHNvbGlkIHZhcigtLWJvcmRlcil9CiAgLnBhZ2UtaGVhZCBoMXttYXJnaW46MDtmb250LWZhbWlseTp2YXIoLS1zZXJpZik7Zm9udC1zaXplOjI0cHg7Zm9udC13ZWlnaHQ6NzAwO2xldHRlci1zcGFjaW5nOi4xcHh9CiAgLnBhZ2UtaGVhZCBwe21hcmdpbjo1cHggMCAwO2NvbG9yOnZhcigtLW11dGVkKTtmb250LXNpemU6MTMuNXB4O21heC13aWR0aDo2NDBweH0KCiAgLyogU3VtbWFyeSBzdGF0cyAqLwogIC5zdGF0cy1yb3d7ZGlzcGxheTpncmlkO2dyaWQtdGVtcGxhdGUtY29sdW1uczpyZXBlYXQoNCwxZnIpO2dhcDoxMnB4O21hcmdpbi1ib3R0b206MjJweH0KICAuc3RhdHtiYWNrZ3JvdW5kOnZhcigtLXN1cmZhY2UpO2JvcmRlcjoxcHggc29saWQgdmFyKC0tYm9yZGVyKTtib3JkZXItcmFkaXVzOnZhcigtLXJhZGl1cyk7cGFkZGluZzoxNHB4IDE2cHh9CiAgLnN0YXQta3tmb250LXNpemU6MTJweDtjb2xvcjp2YXIoLS1tdXRlZCl9CiAgLnN0YXQtdntmb250LXNpemU6MjJweDtmb250LXdlaWdodDo3MDA7bWFyZ2luLXRvcDo0cHg7Y29sb3I6dmFyKC0tdGV4dCk7Zm9udC12YXJpYW50LW51bWVyaWM6dGFidWxhci1udW1zfQogIC5zdGF0LXYgc3Bhbntmb250LXNpemU6MTIuNXB4O2ZvbnQtd2VpZ2h0OjUwMDtjb2xvcjp2YXIoLS1kaW0pO21hcmdpbi1sZWZ0OjRweH0KCiAgLmZpbHRlci1iYXJ7ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmNlbnRlcjtqdXN0aWZ5LWNvbnRlbnQ6c3BhY2UtYmV0d2VlbjtnYXA6MTJweDtmbGV4LXdyYXA6d3JhcDttYXJnaW4tYm90dG9tOjE0cHh9CiAgLnRhYnN7ZGlzcGxheTpmbGV4O2dhcDo2cHg7ZmxleC13cmFwOndyYXB9CiAgLnRhYntwYWRkaW5nOjZweCAxMnB4O2JvcmRlci1yYWRpdXM6dmFyKC0tcmFkaXVzLXNtKTtib3JkZXI6MXB4IHNvbGlkIHZhcigtLWJvcmRlcik7YmFja2dyb3VuZDp0cmFuc3BhcmVudDtjb2xvcjp2YXIoLS1tdXRlZCk7Zm9udC1zaXplOjEyLjVweDtmb250LXdlaWdodDo1MDA7Y3Vyc29yOnBvaW50ZXJ9CiAgLnRhYjpob3Zlcntjb2xvcjp2YXIoLS10ZXh0KX0KICAudGFiLmFjdGl2ZXtiYWNrZ3JvdW5kOnZhcigtLXN1cmZhY2UtMik7Y29sb3I6dmFyKC0tdGV4dCk7Ym9yZGVyLWNvbG9yOnZhcigtLXRlYS1kaW0pfQogIC5zdWJ0YWJze2Rpc3BsYXk6aW5saW5lLWZsZXg7Z2FwOjRweDtwYWRkaW5nOjRweDtiYWNrZ3JvdW5kOnZhcigtLXN1cmZhY2UpO2JvcmRlcjoxcHggc29saWQgdmFyKC0tYm9yZGVyKTtib3JkZXItcmFkaXVzOjlweDttYXJnaW4tYm90dG9tOjE2cHh9CiAgLnN1YnRhYntwYWRkaW5nOjZweCAxNHB4O2JvcmRlci1yYWRpdXM6NnB4O2JvcmRlcjpub25lO2JhY2tncm91bmQ6dHJhbnNwYXJlbnQ7Y29sb3I6dmFyKC0tbXV0ZWQpO2ZvbnQtd2VpZ2h0OjYwMDtmb250LXNpemU6MTNweDtjdXJzb3I6cG9pbnRlcn0KICAuc3VidGFiLmFjdGl2ZXtiYWNrZ3JvdW5kOnZhcigtLXRlYSk7Y29sb3I6IzE3MTUxMH0KICAuc2VhcmNoLWlucHV0e2JhY2tncm91bmQ6dmFyKC0tc3VyZmFjZSk7Ym9yZGVyOjFweCBzb2xpZCB2YXIoLS1ib3JkZXIpO2JvcmRlci1yYWRpdXM6dmFyKC0tcmFkaXVzLXNtKTtwYWRkaW5nOjdweCAxMXB4O21pbi13aWR0aDoyMTBweDtvdXRsaW5lOm5vbmU7Y29sb3I6dmFyKC0tdGV4dCl9CiAgLnNlYXJjaC1pbnB1dDpmb2N1c3tib3JkZXItY29sb3I6dmFyKC0tdGVhKX0KCiAgLyogTW9kdWxlIGNhcmRzIGdyaWQgKi8KICAubW9kdWxlcy1ncmlke2Rpc3BsYXk6Z3JpZDtncmlkLXRlbXBsYXRlLWNvbHVtbnM6cmVwZWF0KGF1dG8tZmlsbCxtaW5tYXgoMjgwcHgsMWZyKSk7Z2FwOjE0cHh9CiAgLm1vZC1jYXJke2JhY2tncm91bmQ6dmFyKC0tc3VyZmFjZSk7Ym9yZGVyOjFweCBzb2xpZCB2YXIoLS1ib3JkZXIpO2JvcmRlci1yYWRpdXM6dmFyKC0tcmFkaXVzKTtwYWRkaW5nOjE2cHg7ZGlzcGxheTpmbGV4O2ZsZXgtZGlyZWN0aW9uOmNvbHVtbjtnYXA6MTJweDt0cmFuc2l0aW9uOmJvcmRlci1jb2xvciAuMTVzLGJhY2tncm91bmQgLjE1c30KICAubW9kLWNhcmQ6aG92ZXJ7Ym9yZGVyLWNvbG9yOnZhcigtLWJvcmRlci1zdHJvbmcpO2JhY2tncm91bmQ6IzFmMjYyMn0KICAubW9kLXRvcHtkaXNwbGF5OmZsZXg7YWxpZ24taXRlbXM6ZmxleC1zdGFydDtqdXN0aWZ5LWNvbnRlbnQ6c3BhY2UtYmV0d2VlbjtnYXA6MTBweH0KICAubW9kLWljb257d2lkdGg6MzZweDtoZWlnaHQ6MzZweDtib3JkZXItcmFkaXVzOjhweDtiYWNrZ3JvdW5kOnZhcigtLXN1cmZhY2UtMik7Ym9yZGVyOjFweCBzb2xpZCB2YXIoLS1ib3JkZXIpO2Rpc3BsYXk6ZmxleDthbGlnbi1pdGVtczpjZW50ZXI7anVzdGlmeS1jb250ZW50OmNlbnRlcjtjb2xvcjp2YXIoLS10ZWEpO2ZsZXg6MCAwIDM2cHh9CiAgLm1vZC10aXRsZXtmb250LXdlaWdodDo2MDA7Zm9udC1zaXplOjE0LjVweDtjb2xvcjp2YXIoLS10ZXh0KTttYXJnaW46MH0KICAubW9kLWNhdHtmb250LXNpemU6MTEuNXB4O2NvbG9yOnZhcigtLWRpbSk7bWFyZ2luLXRvcDoycHh9CiAgLm1vZC1kZXNje2ZvbnQtc2l6ZToxM3B4O2NvbG9yOnZhcigtLW11dGVkKTttYXJnaW46MDtsaW5lLWhlaWdodDoxLjQ1O2ZsZXg6MX0KICAubW9kLWZvb3R7ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmNlbnRlcjtqdXN0aWZ5LWNvbnRlbnQ6c3BhY2UtYmV0d2VlbjtnYXA6OHB4O3BhZGRpbmctdG9wOjEwcHg7Ym9yZGVyLXRvcDoxcHggc29saWQgdmFyKC0tYm9yZGVyKX0KICAuc3RhdGUtdGV4dHtmb250LXNpemU6MTJweDtjb2xvcjp2YXIoLS1kaW0pfQogIC5zdGF0ZS10ZXh0Lm9ue2NvbG9yOnZhcigtLW1hdGNoYSl9CgogIC8qIFN3aXRjaCAqLwogIC5zd2l0Y2h7cG9zaXRpb246cmVsYXRpdmU7ZGlzcGxheTppbmxpbmUtYmxvY2s7d2lkdGg6NDBweDtoZWlnaHQ6MjJweDtmbGV4OjAgMCA0MHB4O2N1cnNvcjpwb2ludGVyfQogIC5zd2l0Y2ggaW5wdXR7b3BhY2l0eTowO3dpZHRoOjA7aGVpZ2h0OjB9CiAgLnNsaWRlcntwb3NpdGlvbjphYnNvbHV0ZTtpbnNldDowO2JhY2tncm91bmQ6IzMxMzkzNDtib3JkZXI6MXB4IHNvbGlkICM0MjRkNDc7Ym9yZGVyLXJhZGl1czo5OTlweDt0cmFuc2l0aW9uOmJhY2tncm91bmQgLjE4cyxib3JkZXItY29sb3IgLjE4c30KICAuc2xpZGVyOjpiZWZvcmV7Y29udGVudDoiIjtwb3NpdGlvbjphYnNvbHV0ZTt3aWR0aDoxNnB4O2hlaWdodDoxNnB4O2xlZnQ6MnB4O3RvcDoycHg7Ym9yZGVyLXJhZGl1czo1MCU7YmFja2dyb3VuZDojYzljNWJjO3RyYW5zaXRpb246dHJhbnNmb3JtIC4xOHMgZWFzZSxiYWNrZ3JvdW5kIC4xOHN9CiAgLnN3aXRjaCBpbnB1dDpjaGVja2VkICsgLnNsaWRlcntiYWNrZ3JvdW5kOnZhcigtLW1hdGNoYSk7Ym9yZGVyLWNvbG9yOnZhcigtLW1hdGNoYSl9CiAgLnN3aXRjaCBpbnB1dDpjaGVja2VkICsgLnNsaWRlcjo6YmVmb3Jle3RyYW5zZm9ybTp0cmFuc2xhdGVYKDE4cHgpO2JhY2tncm91bmQ6I2ZmZn0KCiAgLyogUGFuZWxzICovCiAgLnBhbmVse2JhY2tncm91bmQ6dmFyKC0tc3VyZmFjZSk7Ym9yZGVyOjFweCBzb2xpZCB2YXIoLS1ib3JkZXIpO2JvcmRlci1yYWRpdXM6dmFyKC0tcmFkaXVzKTttYXJnaW4tYm90dG9tOjE2cHg7b3ZlcmZsb3c6aGlkZGVufQogIC5wYW5lbC1oZWFke3BhZGRpbmc6MTRweCAxOHB4O2JvcmRlci1ib3R0b206MXB4IHNvbGlkIHZhcigtLWJvcmRlcik7ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmNlbnRlcjtqdXN0aWZ5LWNvbnRlbnQ6c3BhY2UtYmV0d2VlbjtnYXA6MTJweH0KICAucGFuZWwtaGVhZCBoMnttYXJnaW46MDtmb250LXNpemU6MTVweDtmb250LXdlaWdodDo2MDB9CiAgLnBhbmVsLWhlYWQgcHttYXJnaW46MnB4IDAgMDtmb250LXNpemU6MTIuNXB4O2NvbG9yOnZhcigtLW11dGVkKX0KICAucGFuZWwtYm9keXtwYWRkaW5nOjE4cHh9CgogIC5zZXR0aW5nLXJvd3tkaXNwbGF5OmZsZXg7YWxpZ24taXRlbXM6ZmxleC1zdGFydDtqdXN0aWZ5LWNvbnRlbnQ6c3BhY2UtYmV0d2VlbjtnYXA6MjBweDtwYWRkaW5nOjE0cHggMDtib3JkZXItYm90dG9tOjFweCBzb2xpZCB2YXIoLS1ib3JkZXIpfQogIC5zZXR0aW5nLXJvdzpmaXJzdC1jaGlsZHtwYWRkaW5nLXRvcDowfQogIC5zZXR0aW5nLXJvdzpsYXN0LWNoaWxke3BhZGRpbmctYm90dG9tOjA7Ym9yZGVyLWJvdHRvbTpub25lfQogIC5zZXR0aW5nLWluZm97ZmxleDoxO21pbi13aWR0aDowfQogIC5zZXR0aW5nLXRpdGxle2ZvbnQtd2VpZ2h0OjYwMDtmb250LXNpemU6MTMuNXB4O2NvbG9yOnZhcigtLXRleHQpfQogIC5zZXR0aW5nLWRlc2N7Zm9udC1zaXplOjEyLjVweDtjb2xvcjp2YXIoLS1tdXRlZCk7bWFyZ2luLXRvcDozcHg7bGluZS1oZWlnaHQ6MS40NX0KICAuc2V0dGluZy1jdHJse2ZsZXg6MCAwIGF1dG87bWluLXdpZHRoOjIyMHB4O21heC13aWR0aDozNjBweDt3aWR0aDo0NCV9CiAgLnNldHRpbmctY3RybC5uYXJyb3d7bWluLXdpZHRoOmF1dG87d2lkdGg6YXV0b30KCiAgLmZpZWxke21hcmdpbi1ib3R0b206MTRweH0KICAuZmllbGQ6bGFzdC1jaGlsZHttYXJnaW4tYm90dG9tOjB9CiAgLmZpZWxkIGxhYmVse2Rpc3BsYXk6ZmxleDthbGlnbi1pdGVtczpjZW50ZXI7anVzdGlmeS1jb250ZW50OnNwYWNlLWJldHdlZW47Zm9udC1zaXplOjEyLjVweDtmb250LXdlaWdodDo2MDA7Y29sb3I6dmFyKC0tdGV4dCk7bWFyZ2luLWJvdHRvbTo2cHh9CiAgLmZpZWxkIC5oaW50e2ZvbnQtc2l6ZToxMS41cHg7Y29sb3I6dmFyKC0tZGltKTttYXJnaW4tdG9wOjVweH0KICAuaW5wdXQsLnNlbGVjdCwudGV4dGFyZWF7d2lkdGg6MTAwJTtiYWNrZ3JvdW5kOnZhcigtLWJnKTtib3JkZXI6MXB4IHNvbGlkIHZhcigtLWJvcmRlcik7Ym9yZGVyLXJhZGl1czp2YXIoLS1yYWRpdXMtc20pO3BhZGRpbmc6OHB4IDExcHg7Y29sb3I6dmFyKC0tdGV4dCk7b3V0bGluZTpub25lO3RyYW5zaXRpb246Ym9yZGVyLWNvbG9yIC4xNXN9CiAgLmlucHV0OmZvY3VzLC5zZWxlY3Q6Zm9jdXMsLnRleHRhcmVhOmZvY3Vze2JvcmRlci1jb2xvcjp2YXIoLS10ZWEpfQogIC50ZXh0YXJlYXttaW4taGVpZ2h0OjkycHg7cmVzaXplOnZlcnRpY2FsO2xpbmUtaGVpZ2h0OjEuNDV9CiAgLmNvbG9yLXdyYXB7ZGlzcGxheTpmbGV4O2dhcDo4cHg7YWxpZ24taXRlbXM6Y2VudGVyfQogIC5jb2xvci13cmFwIGlucHV0W3R5cGU9ImNvbG9yIl17d2lkdGg6NDBweDtoZWlnaHQ6MzZweDtwYWRkaW5nOjJweDtiYWNrZ3JvdW5kOnZhcigtLWJnKTtib3JkZXI6MXB4IHNvbGlkIHZhcigtLWJvcmRlcik7Ym9yZGVyLXJhZGl1czo3cHg7Y3Vyc29yOnBvaW50ZXJ9CgogIC5ncmlkLTJ7ZGlzcGxheTpncmlkO2dyaWQtdGVtcGxhdGUtY29sdW1uczoxZnIgMWZyO2dhcDoxNHB4fQogIC5jaGlwc3tkaXNwbGF5OmZsZXg7ZmxleC13cmFwOndyYXA7Z2FwOjZweDttYXJnaW4tdG9wOjZweH0KICAuY2hpcHtkaXNwbGF5OmlubGluZS1mbGV4O2FsaWduLWl0ZW1zOmNlbnRlcjtnYXA6NXB4O3BhZGRpbmc6NHB4IDlweDtib3JkZXItcmFkaXVzOjZweDtiYWNrZ3JvdW5kOnZhcigtLXN1cmZhY2UtMik7Ym9yZGVyOjFweCBzb2xpZCB2YXIoLS1ib3JkZXItc3Ryb25nKTtmb250LXNpemU6MTJweDtjb2xvcjp2YXIoLS1tdXRlZCk7Y3Vyc29yOnBvaW50ZXI7dXNlci1zZWxlY3Q6bm9uZX0KICAuY2hpcC5zZWxlY3RlZHtiYWNrZ3JvdW5kOnZhcigtLW1hdGNoYS1iZyk7Ym9yZGVyLWNvbG9yOnZhcigtLW1hdGNoYSk7Y29sb3I6dmFyKC0tdGV4dCl9CiAgLmNvZGV7Zm9udC1mYW1pbHk6dmFyKC0tbW9ubyk7Zm9udC1zaXplOjEycHg7YmFja2dyb3VuZDp2YXIoLS1iZyk7Ym9yZGVyOjFweCBzb2xpZCB2YXIoLS1ib3JkZXIpO3BhZGRpbmc6MnB4IDZweDtib3JkZXItcmFkaXVzOjVweDtjb2xvcjp2YXIoLS10ZWEpfQoKICAvKiBTcGxpdCBFZGl0b3IgKyBMaXZlIERpc2NvcmQgUHJldmlldyAqLwogIC5zcGxpdC1lZGl0b3J7ZGlzcGxheTpncmlkO2dyaWQtdGVtcGxhdGUtY29sdW1uczoxLjEyZnIgMC44OGZyO2dhcDoxNnB4O2FsaWduLWl0ZW1zOnN0YXJ0fQogIC5wcmV2aWV3LXN0aWNreXtwb3NpdGlvbjpzdGlja3k7dG9wOjcycHh9CgogIC8qIE1hcmtkb3duIFRvb2xiYXIgKi8KICAubWQtYm94e2JhY2tncm91bmQ6dmFyKC0tYmcpO2JvcmRlcjoxcHggc29saWQgdmFyKC0tYm9yZGVyKTtib3JkZXItcmFkaXVzOnZhcigtLXJhZGl1cy1zbSk7b3ZlcmZsb3c6aGlkZGVufQogIC5tZC1ib3g6Zm9jdXMtd2l0aGlue2JvcmRlci1jb2xvcjp2YXIoLS10ZWEpfQogIC5tZC1iYXJ7ZGlzcGxheTpmbGV4O2ZsZXgtd3JhcDp3cmFwO2FsaWduLWl0ZW1zOmNlbnRlcjtnYXA6M3B4O3BhZGRpbmc6NnB4IDhweDtiYWNrZ3JvdW5kOnZhcigtLXN1cmZhY2UtMik7Ym9yZGVyLWJvdHRvbToxcHggc29saWQgdmFyKC0tYm9yZGVyKX0KICAubWQtYnRue21pbi13aWR0aDoyOXB4O2hlaWdodDoyNnB4O3BhZGRpbmc6MCA3cHg7Ym9yZGVyLXJhZGl1czo2cHg7Ym9yZGVyOjFweCBzb2xpZCB0cmFuc3BhcmVudDtiYWNrZ3JvdW5kOnRyYW5zcGFyZW50O2NvbG9yOnZhcigtLW11dGVkKTtmb250LXNpemU6MTIuNXB4O2ZvbnQtd2VpZ2h0OjcwMDtjdXJzb3I6cG9pbnRlcn0KICAubWQtYnRuOmhvdmVye2JhY2tncm91bmQ6cmdiYSgyNTUsMjU1LDI1NSwwLjA4KTtjb2xvcjp2YXIoLS10ZXh0KX0KICAubWQtc2Vwe3dpZHRoOjFweDtoZWlnaHQ6MTdweDtiYWNrZ3JvdW5kOnZhcigtLWJvcmRlci1zdHJvbmcpO21hcmdpbjowIDRweH0KICAubWQtdmFye2ZvbnQtZmFtaWx5OnZhcigtLW1vbm8pO2ZvbnQtc2l6ZToxMXB4O3BhZGRpbmc6M3B4IDdweDtib3JkZXItcmFkaXVzOjVweDtiYWNrZ3JvdW5kOnZhcigtLXRlYS1iZyk7Y29sb3I6dmFyKC0tdGVhKTtib3JkZXI6MXB4IHNvbGlkIHJnYmEoMTk5LDE2NCwxMTYsLjMpO2N1cnNvcjpwb2ludGVyfQogIC5tZC12YXI6aG92ZXJ7YmFja2dyb3VuZDpyZ2JhKDE5OSwxNjQsMTE2LC4yNCl9CiAgLm1kLWJveCAudGV4dGFyZWF7Ym9yZGVyOm5vbmU7Ym9yZGVyLXJhZGl1czowO2JhY2tncm91bmQ6dHJhbnNwYXJlbnR9CgogIC8qIExpdmUgRGlzY29yZCBQcmV2aWV3ICovCiAgLmRjLXByZXZpZXd7YmFja2dyb3VuZDojMmIyZDMxO2JvcmRlcjoxcHggc29saWQgIzFlMWYyMjtib3JkZXItcmFkaXVzOjhweDtwYWRkaW5nOjE0cHggMTZweDtmb250LXNpemU6MTMuNXB4O2NvbG9yOiNkYmRlZTE7bWFyZ2luLXRvcDoxMHB4fQogIC5kYy13aW5kb3d7YmFja2dyb3VuZDp2YXIoLS1kYy1iZyk7Ym9yZGVyOjFweCBzb2xpZCAjMWUxZjIyO2JvcmRlci1yYWRpdXM6MTFweDtvdmVyZmxvdzpoaWRkZW47Ym94LXNoYWRvdzowIDEycHggMjhweCByZ2JhKDAsMCwwLDAuMzYpfQogIC5kYy10b3B7cGFkZGluZzoxMHB4IDE0cHg7YmFja2dyb3VuZDojMmIyZDMxO2JvcmRlci1ib3R0b206MXB4IHNvbGlkICMxZTFmMjI7ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmNlbnRlcjtqdXN0aWZ5LWNvbnRlbnQ6c3BhY2UtYmV0d2Vlbjtmb250LXNpemU6MTNweDtjb2xvcjojZjJmM2Y1O2ZvbnQtd2VpZ2h0OjYwMH0KICAuZGMtdG9wIC5jaC1oYXNoe2NvbG9yOnZhcigtLWRjLW11dGVkKTttYXJnaW4tcmlnaHQ6NHB4O2ZvbnQtd2VpZ2h0OjcwMH0KICAuZGMtYm9keS13cmFwe3BhZGRpbmc6MTVweH0KICAuZGMtbXNne2Rpc3BsYXk6ZmxleDtnYXA6MTJweDthbGlnbi1pdGVtczpmbGV4LXN0YXJ0fQogIC5kYy1hdnt3aWR0aDozOHB4O2hlaWdodDozOHB4O2JvcmRlci1yYWRpdXM6NTAlO2JhY2tncm91bmQ6bGluZWFyLWdyYWRpZW50KDE0NWRlZywjMmYzYjM0LCMxZTI1MjEpO2JvcmRlcjoxcHggc29saWQgdmFyKC0tYm9yZGVyLXN0cm9uZyk7Y29sb3I6dmFyKC0tdGVhKTtkaXNwbGF5OmZsZXg7YWxpZ24taXRlbXM6Y2VudGVyO2p1c3RpZnktY29udGVudDpjZW50ZXI7Zm9udC1mYW1pbHk6dmFyKC0tc2VyaWYpO2ZvbnQtd2VpZ2h0OjcwMDtmb250LXNpemU6MTNweDtmbGV4OjAgMCAzOHB4fQogIC5kYy1tZXRhe2Rpc3BsYXk6ZmxleDthbGlnbi1pdGVtczpjZW50ZXI7Z2FwOjZweDtmbGV4LXdyYXA6d3JhcH0KICAuZGMtYXV0aG9ye2ZvbnQtd2VpZ2h0OjYwMDtjb2xvcjojZjJmM2Y1O2ZvbnQtc2l6ZToxNHB4fQogIC5kYy10YWd7YmFja2dyb3VuZDojNTg2NWYyO2NvbG9yOiNmZmY7Zm9udC1zaXplOjkuNXB4O2ZvbnQtd2VpZ2h0OjcwMDtwYWRkaW5nOjFweCA0cHg7Ym9yZGVyLXJhZGl1czozcHh9CiAgLmRjLXRpbWV7Zm9udC1zaXplOjExcHg7Y29sb3I6Izk0OWJhNH0KICAuZGMtYm9keXttYXJnaW4tdG9wOjNweDtsaW5lLWhlaWdodDoxLjQyO2NvbG9yOiNkYmRlZTE7d2hpdGUtc3BhY2U6cHJlLXdyYXA7d29yZC1icmVhazpicmVhay13b3JkfQogIC5kYy1ib2R5IGNvZGUsLmRjLWVtLWRlc2MgY29kZXtiYWNrZ3JvdW5kOiMxZTFmMjI7cGFkZGluZzoxcHggNXB4O2JvcmRlci1yYWRpdXM6NHB4O2ZvbnQtZmFtaWx5OnZhcigtLW1vbm8pO2ZvbnQtc2l6ZToxMnB4fQogIC5kYy1tZW50aW9ue2JhY2tncm91bmQ6cmdiYSg4OCwxMDEsMjQyLC4yOCk7Y29sb3I6I2M5Y2RmYjtwYWRkaW5nOjAgM3B4O2JvcmRlci1yYWRpdXM6NHB4O2ZvbnQtd2VpZ2h0OjUwMH0KICAuZGMtZW1iZWR7bWFyZ2luLXRvcDo4cHg7YmFja2dyb3VuZDp2YXIoLS1kYy1lbWJlZCk7Ym9yZGVyLWxlZnQ6NHB4IHNvbGlkIHZhcigtLW1hdGNoYSk7Ym9yZGVyLXJhZGl1czo0cHg7cGFkZGluZzoxMHB4IDEzcHggMTJweDttYXgtd2lkdGg6NDYwcHh9CiAgLmRjLWVtYmVkLWdyaWR7ZGlzcGxheTpmbGV4O2dhcDoxMnB4O2p1c3RpZnktY29udGVudDpzcGFjZS1iZXR3ZWVufQogIC5kYy1lbWJlZC1tYWlue21pbi13aWR0aDowO2ZsZXg6MX0KICAuZGMtZW0tYXV0aG9ye2ZvbnQtc2l6ZToxMnB4O2ZvbnQtd2VpZ2h0OjYwMDtjb2xvcjojZjJmM2Y1O21hcmdpbi1ib3R0b206NHB4fQogIC5kYy1lbS10aXRsZXtmb250LXNpemU6MTVweDtmb250LXdlaWdodDo3MDA7Y29sb3I6I2YyZjNmNTttYXJnaW4tYm90dG9tOjVweDtsaW5lLWhlaWdodDoxLjN9CiAgLmRjLWVtLWRlc2N7Zm9udC1zaXplOjEzLjVweDtjb2xvcjp2YXIoLS1kYy10ZXh0KTtsaW5lLWhlaWdodDoxLjQyO3doaXRlLXNwYWNlOnByZS13cmFwO3dvcmQtYnJlYWs6YnJlYWstd29yZH0KICAuZGMtZW0tdGh1bWJ7d2lkdGg6NjhweDtoZWlnaHQ6NjhweDtib3JkZXItcmFkaXVzOjZweDtvYmplY3QtZml0OmNvdmVyO2ZsZXg6MCAwIDY4cHh9CiAgLmRjLWVtLWltZ3ttYXJnaW4tdG9wOjEwcHg7d2lkdGg6MTAwJTttYXgtaGVpZ2h0OjIxMHB4O29iamVjdC1maXQ6Y292ZXI7Ym9yZGVyLXJhZGl1czo2cHg7ZGlzcGxheTpibG9ja30KICAuZGMtZW0tZm9vdGVye21hcmdpbi10b3A6OHB4O2ZvbnQtc2l6ZToxMS41cHg7Y29sb3I6dmFyKC0tZGMtbXV0ZWQpfQogIC5kYy1uaWNre2Rpc3BsYXk6aW5saW5lLWJsb2NrO21hcmdpbi10b3A6MTBweDtwYWRkaW5nOjZweCAxMHB4O2JvcmRlci1yYWRpdXM6NnB4O2JhY2tncm91bmQ6IzIzMjQyODtib3JkZXI6MXB4IHNvbGlkICMzODNhNDA7Zm9udC1zaXplOjEyLjVweDtjb2xvcjojZjJmM2Y1fQoKICAvKiBQcmVzZXQgY2hpcHMgKi8KICAucHJlc2V0LWxpc3R7ZGlzcGxheTpmbGV4O2ZsZXgtd3JhcDp3cmFwO2dhcDo4cHg7bWFyZ2luLWJvdHRvbToxNHB4fQogIC5wcmVzZXQtY2hpcHtkaXNwbGF5OmlubGluZS1mbGV4O2FsaWduLWl0ZW1zOmNlbnRlcjtnYXA6N3B4O3BhZGRpbmc6N3B4IDEycHg7Ym9yZGVyLXJhZGl1czo4cHg7YmFja2dyb3VuZDp2YXIoLS1zdXJmYWNlKTtib3JkZXI6MXB4IHNvbGlkIHZhcigtLWJvcmRlcik7Y29sb3I6dmFyKC0tbXV0ZWQpO2N1cnNvcjpwb2ludGVyO2ZvbnQtc2l6ZToxM3B4O2ZvbnQtd2VpZ2h0OjYwMH0KICAucHJlc2V0LWNoaXAuYWN0aXZle2JvcmRlci1jb2xvcjp2YXIoLS10ZWEpO2JhY2tncm91bmQ6dmFyKC0tdGVhLWJnKTtjb2xvcjp2YXIoLS10ZXh0KX0KICAucHJlc2V0LXN3YXRjaHt3aWR0aDoxMHB4O2hlaWdodDoxMHB4O2JvcmRlci1yYWRpdXM6NTAlfQoKICAucnVsZS10YWJsZXt3aWR0aDoxMDAlO2JvcmRlci1jb2xsYXBzZTpjb2xsYXBzZTtmb250LXNpemU6MTNweH0KICAucnVsZS10YWJsZSB0aCwucnVsZS10YWJsZSB0ZHtwYWRkaW5nOjlweCAxMHB4O2JvcmRlci1ib3R0b206MXB4IHNvbGlkIHZhcigtLWJvcmRlcik7dGV4dC1hbGlnbjpsZWZ0O3ZlcnRpY2FsLWFsaWduOnRvcH0KICAucnVsZS10YWJsZSB0aHtmb250LXNpemU6MTEuNXB4O3RleHQtdHJhbnNmb3JtOnVwcGVyY2FzZTtsZXR0ZXItc3BhY2luZzouMDZlbTtjb2xvcjp2YXIoLS1kaW0pO2ZvbnQtd2VpZ2h0OjYwMH0KICAucnVsZS10YWJsZSB0cjpsYXN0LWNoaWxkIHRke2JvcmRlci1ib3R0b206bm9uZX0KCiAgLyogU2F2ZSBCYXIgJiBUb2FzdCAqLwogIC5zYXZlLWJhcntwb3NpdGlvbjpmaXhlZDtsZWZ0OjI0OHB4O3JpZ2h0OjA7Ym90dG9tOjA7ei1pbmRleDo1MDtiYWNrZ3JvdW5kOiMxYjIyMWU7Ym9yZGVyLXRvcDoxcHggc29saWQgdmFyKC0tYm9yZGVyLXN0cm9uZyk7cGFkZGluZzoxMnB4IDI0cHg7ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmNlbnRlcjtqdXN0aWZ5LWNvbnRlbnQ6c3BhY2UtYmV0d2VlbjtnYXA6MTJweDt0cmFuc2Zvcm06dHJhbnNsYXRlWSgxMDUlKTt0cmFuc2l0aW9uOnRyYW5zZm9ybSAuMnMgZWFzZTtib3gtc2hhZG93OjAgLThweCAyNHB4IHJnYmEoMCwwLDAsMC4zOCl9CiAgLnNhdmUtYmFyLnNob3d7dHJhbnNmb3JtOnRyYW5zbGF0ZVkoMCl9CiAgLnNhdmUtYmFyIHNwYW57Zm9udC1zaXplOjEzcHg7Y29sb3I6dmFyKC0tdGV4dCl9CiAgLnNhdmUtYmFyIC5hY3Rpb25ze2Rpc3BsYXk6ZmxleDtnYXA6OHB4fQogIC50b2FzdHtwb3NpdGlvbjpmaXhlZDtyaWdodDoyMHB4O2JvdHRvbTo3NnB4O3otaW5kZXg6NjA7YmFja2dyb3VuZDojMjEyOTI0O2JvcmRlcjoxcHggc29saWQgdmFyKC0tbWF0Y2hhKTtjb2xvcjp2YXIoLS10ZXh0KTtwYWRkaW5nOjlweCAxNHB4O2JvcmRlci1yYWRpdXM6dmFyKC0tcmFkaXVzLXNtKTtmb250LXNpemU6MTNweDtvcGFjaXR5OjA7dHJhbnNmb3JtOnRyYW5zbGF0ZVkoOHB4KTtwb2ludGVyLWV2ZW50czpub25lO3RyYW5zaXRpb246b3BhY2l0eSAuMnMsdHJhbnNmb3JtIC4yc30KICAudG9hc3Quc2hvd3tvcGFjaXR5OjE7dHJhbnNmb3JtOnRyYW5zbGF0ZVkoMCl9CiAgLmJhY2tkcm9we2Rpc3BsYXk6bm9uZTtwb3NpdGlvbjpmaXhlZDtpbnNldDowO2JhY2tncm91bmQ6cmdiYSgwLDAsMCwwLjU1KTt6LWluZGV4OjM1fQogIC5iYWNrZHJvcC5zaG93e2Rpc3BsYXk6YmxvY2t9CgogIEBtZWRpYSAobWF4LXdpZHRoOiAxMDIwcHgpewogICAgLnNwbGl0LWVkaXRvcntncmlkLXRlbXBsYXRlLWNvbHVtbnM6MWZyfQogICAgLnByZXZpZXctc3RpY2t5e3Bvc2l0aW9uOnN0YXRpY30KICB9CiAgQG1lZGlhIChtYXgtd2lkdGg6IDkwMHB4KXsKICAgIC5zdGF0cy1yb3d7Z3JpZC10ZW1wbGF0ZS1jb2x1bW5zOnJlcGVhdCgyLDFmcil9CiAgICAuZ3JpZC0ye2dyaWQtdGVtcGxhdGUtY29sdW1uczoxZnJ9CiAgICAuc2V0dGluZy1yb3d7ZmxleC1kaXJlY3Rpb246Y29sdW1ufQogICAgLnNldHRpbmctY3RybHt3aWR0aDoxMDAlO21heC13aWR0aDpub25lO21pbi13aWR0aDowfQogIH0KICBAbWVkaWEgKG1heC13aWR0aDogNzYwcHgpewogICAgLnNpZGViYXJ7cG9zaXRpb246Zml4ZWQ7bGVmdDowO3RvcDowO3RyYW5zZm9ybTp0cmFuc2xhdGVYKC0xMDAlKX0KICAgIC5zaWRlYmFyLm9wZW57dHJhbnNmb3JtOnRyYW5zbGF0ZVgoMCl9CiAgICAubWVudS1idG57ZGlzcGxheTppbmxpbmUtZmxleH0KICAgIC5zYXZlLWJhcntsZWZ0OjB9CiAgICAuY29udGVudHtwYWRkaW5nOjE2cHh9CiAgICAudG9wYmFye3BhZGRpbmc6MCAxNHB4fQogICAgLnN0YXR1cy1waWxsLC5jbG9jay1waWxse2Rpc3BsYXk6bm9uZX0KICB9Cjwvc3R5bGU+CjwvaGVhZD4KPGJvZHk+CjxkaXYgY2xhc3M9ImJhY2tkcm9wIiBpZD0iYmFja2Ryb3AiIG9uY2xpY2s9InRvZ2dsZU1lbnUoZmFsc2UpIj48L2Rpdj4KCjwhLS0gU1RBR0UgMTogRElTQ09SRCBPQVVUSDIgTE9HSU4gLS0+CjxzZWN0aW9uIGNsYXNzPSJzY3JlZW4gYWN0aXZlIiBpZD0ic2NyZWVuLWxvZ2luIj4KICA8ZGl2IGNsYXNzPSJhdXRoLXdyYXAiPgogICAgPGRpdiBjbGFzcz0iYXV0aC1jYXJkIj4KICAgICAgPGRpdiBjbGFzcz0iYXV0aC1sb2dvIiBhcmlhLWhpZGRlbj0idHJ1ZSI+CiAgICAgICAgPHN2ZyB2aWV3Qm94PSIwIDAgMjQgMjQiIHdpZHRoPSIyNiIgaGVpZ2h0PSIyNiIgZmlsbD0ibm9uZSIgc3Ryb2tlPSJjdXJyZW50Q29sb3IiIHN0cm9rZS13aWR0aD0iMS44IiBzdHJva2UtbGluZWNhcD0icm91bmQiIHN0cm9rZS1saW5lam9pbj0icm91bmQiPgogICAgICAgICAgPHBhdGggZD0iTTUgOWgxMXY1YTUgNSAwIDAgMS01IDVIMTBhNSA1IDAgMCAxLTUtNVY5eiIvPgogICAgICAgICAgPHBhdGggZD0iTTE2IDEwaDJhMi41IDIuNSAwIDAgMSAwIDVoLTIiLz4KICAgICAgICAgIDxwYXRoIGQ9Ik04IDVjMCAxLjIgMSAxLjYgMSAyLjhNMTIgNC41YzAgMS4zIDEgMS43IDEgMyIvPgogICAgICAgIDwvc3ZnPgogICAgICA8L2Rpdj4KICAgICAgPGgxPlF1w6FuIFRyw6A8L2gxPgogICAgICA8cD7EkMSDbmcgbmjhuq1wIGLhurFuZyB0w6BpIGtob+G6o24gRGlzY29yZCDEkeG7gyB4ZW0gY8OhYyBtw6F5IGNo4bunIGLhuqFuIGPDsyBxdXnhu4FuIHF14bqjbiBsw70gdsOgIGPhuqV1IGjDrG5oIGJvdCB0cuG7sWMgdGnhur9wIHRyw6puIHdlYi48L3A+CiAgICAgIDxidXR0b24gY2xhc3M9ImJ0bi1kaXNjb3JkIiBvbmNsaWNrPSJzdGFydERpc2NvcmRPQXV0aCgpIj4KICAgICAgICA8c3ZnIHZpZXdCb3g9IjAgMCAyNCAyNCIgd2lkdGg9IjE5IiBoZWlnaHQ9IjE5IiBmaWxsPSJjdXJyZW50Q29sb3IiIGFyaWEtaGlkZGVuPSJ0cnVlIj4KICAgICAgICAgIDxwYXRoIGQ9Ik0yMC4zMTcgNC4zN2ExOS43OTEgMTkuNzkxIDAgMCAwLTQuODg1LTEuNTE1LjA3NC4wNzQgMCAwIDAtLjA3OS4wMzdjLS4yMS4zNzUtLjQ0NC44NjQtLjYwOCAxLjI1YTE4LjI3IDE4LjI3IDAgMCAwLTUuNDg3IDAgMTIuNjQgMTIuNjQgMCAwIDAtLjYxNy0xLjI1LjA3Ny4wNzcgMCAwIDAtLjA3OS0uMDM3QTE5LjczNiAxOS43MzYgMCAwIDAgMy42NzcgNC4zN2EuMDcuMDcgMCAwIDAtLjAzMi4wMjdDLjUzMyA5LjA0Ni0uMzIgMTMuNTguMDk5IDE4LjA1N2EuMDgyLjA4MiAwIDAgMCAuMDMxLjA1NyAxOS45IDE5LjkgMCAwIDAgNS45OTMgMy4wMy4wNzguMDc4IDAgMCAwIC4wODQtLjAyOGMuNDYyLS42My44NzQtMS4yOTUgMS4yMjYtMS45OTQuMDIxLS4wNDEuMDAxLS4wOS0uMDQxLS4xMDZhMTMuMTA3IDEzLjEwNyAwIDAgMS0xLjg3Mi0uODkyLjA3Ny4wNzcgMCAwIDEtLjAwOC0uMTI4IDEwLjIgMTAuMiAwIDAgMCAuMzcyLS4yOTIuMDc0LjA3NCAwIDAgMSAuMDc3LS4wMWMzLjkyOCAxLjc5MyA4LjE4IDEuNzkzIDEyLjA2MiAwYS4wNzQuMDc0IDAgMCAxIC4wNzguMDFjLjEyLjA5OC4yNDYuMTk4LjM3My4yOTJhLjA3Ny4wNzcgMCAwIDEtLjAwNi4xMjcgMTIuMjk5IDEyLjI5OSAwIDAgMS0xLjg3My44OTIuMDc3LjA3NyAwIDAgMC0uMDQxLjEwN2MuMzYuNjk4Ljc3MiAxLjM2MiAxLjIyNSAxLjk5M2EuMDc2LjA3NiAwIDAgMCAuMDg0LjAyOCAxOS44MzkgMTkuODM5IDAgMCAwIDYuMDAyLTMuMDMuMDc3LjA3NyAwIDAgMCAuMDMyLS4wNTRjLjUtNS4xNzctLjgzOC05LjY3NC0zLjU0OS0xMy42NmEuMDYxLjA2MSAwIDAgMC0uMDMxLS4wMjh6TTguMDIgMTUuMzNjLTEuMTgzIDAtMi4xNTctMS4wODUtMi4xNTctMi40MTkgMC0xLjMzMy45NTYtMi40MTkgMi4xNTctMi40MTkgMS4yMSAwIDIuMTc2IDEuMDk2IDIuMTU3IDIuNDIgMCAxLjMzMy0uOTU2IDIuNDE4LTIuMTU3IDIuNDE4em03Ljk3NSAwYy0xLjE4MyAwLTIuMTU3LTEuMDg1LTIuMTU3LTIuNDE5IDAtMS4zMzMuOTU1LTIuNDE5IDIuMTU3LTIuNDE5IDEuMjEgMCAyLjE3NiAxLjA5NiAyLjE1NyAyLjQyIDAgMS4zMzMtLjk0NiAyLjQxOC0yLjE1NyAyLjQxOHoiLz4KICAgICAgICA8L3N2Zz4KICAgICAgICDEkMSDbmcgbmjhuq1wIGLhurFuZyBEaXNjb3JkCiAgICAgIDwvYnV0dG9uPgogICAgICA8ZGl2IGNsYXNzPSJhdXRoLWZvb3QiPgogICAgICAgIFF1eeG7gW4gdHJ1eSBj4bqtcCBPQXV0aDIgY2jhu4kgxJHhu41jOiA8c3BhbiBjbGFzcz0iY29kZSI+aWRlbnRpZnk8L3NwYW4+IHbDoCA8c3BhbiBjbGFzcz0iY29kZSI+Z3VpbGRzPC9zcGFuPi48YnI+CiAgICAgICAgPHNwYW4gaWQ9Im9hdXRoRXJyTm90ZSIgc3R5bGU9ImNvbG9yOnZhcigtLWRhbmdlcikiPjwvc3Bhbj4KICAgICAgPC9kaXY+CiAgICA8L2Rpdj4KICA8L2Rpdj4KPC9zZWN0aW9uPgoKPCEtLSBTVEFHRSAyOiBTRVJWRVIgUElDS0VSIC0tPgo8c2VjdGlvbiBjbGFzcz0ic2NyZWVuIiBpZD0ic2NyZWVuLXBpY2tlciI+CiAgPGhlYWRlciBjbGFzcz0icGlja2VyLXRvcCI+CiAgICA8ZGl2IHN0eWxlPSJkaXNwbGF5OmZsZXg7YWxpZ24taXRlbXM6Y2VudGVyO2dhcDoxMHB4Ij4KICAgICAgPGRpdiBjbGFzcz0iYnJhbmQtbWFyayIgYXJpYS1oaWRkZW49InRydWUiPgogICAgICAgIDxzdmcgdmlld0JveD0iMCAwIDI0IDI0IiB3aWR0aD0iMTgiIGhlaWdodD0iMTgiIGZpbGw9Im5vbmUiIHN0cm9rZT0iY3VycmVudENvbG9yIiBzdHJva2Utd2lkdGg9IjEuOCIgc3Ryb2tlLWxpbmVjYXA9InJvdW5kIiBzdHJva2UtbGluZWpvaW49InJvdW5kIj4KICAgICAgICAgIDxwYXRoIGQ9Ik01IDloMTF2NWE1IDUgMCAwIDEtNSA1SDEwYTUgNSAwIDAgMS01LTVWOXoiLz4KICAgICAgICAgIDxwYXRoIGQ9Ik0xNiAxMGgyYTIuNSAyLjUgMCAwIDEgMCA1aC0yIi8+CiAgICAgICAgICA8cGF0aCBkPSJNOCA1YzAgMS4yIDEgMS42IDEgMi44TTEyIDQuNWMwIDEuMyAxIDEuNyAxIDMiLz4KICAgICAgICA8L3N2Zz4KICAgICAgPC9kaXY+CiAgICAgIDxzcGFuIGNsYXNzPSJicmFuZC1uYW1lIj5RdcOhbiBUcsOgPC9zcGFuPgogICAgPC9kaXY+CiAgICA8ZGl2IGNsYXNzPSJwaWNrZXItdXNlciI+CiAgICAgIDxkaXYgY2xhc3M9ImF2YXRhci1zcSIgaWQ9InBpY2tlckF2Ij5RPC9kaXY+CiAgICAgIDxkaXY+CiAgICAgICAgPGRpdiBpZD0icGlja2VyVXNlck5hbWUiIHN0eWxlPSJmb250LXdlaWdodDo2MDA7bGluZS1oZWlnaHQ6MS4xNSI+cW55dGh4PC9kaXY+CiAgICAgICAgPGRpdiBjbGFzcz0ibWV0YSI+xJDDoyDEkcSDbmcgbmjhuq1wIHF1YSBEaXNjb3JkPC9kaXY+CiAgICAgIDwvZGl2PgogICAgICA8YnV0dG9uIGNsYXNzPSJidG4gYnRuLXNtIGJ0bi1naG9zdCIgb25jbGljaz0ibG9nb3V0KCkiPsSQxINuZyB4deG6pXQ8L2J1dHRvbj4KICAgIDwvZGl2PgogIDwvaGVhZGVyPgoKICA8bWFpbiBjbGFzcz0icGlja2VyLWJvZHkiPgogICAgPGRpdiBjbGFzcz0icGlja2VyLWhlYWQiPgogICAgICA8ZGl2PgogICAgICAgIDxoMT5DaOG7jW4gbcOheSBjaOG7pyDEkeG7gyB0aGnhur90IGzhuq1wPC9oMT4KICAgICAgICA8cD5DaOG7iSBoaeG7g24gdGjhu4sgY8OhYyBtw6F5IGNo4bunIGLhuqFuIGPDsyBxdXnhu4FuIFF14bqjbiB0cuG7iyB2acOqbiBob+G6t2MgUXXhuqNuIGzDvSBtw6F5IGNo4bunLjwvcD4KICAgICAgPC9kaXY+CiAgICAgIDxpbnB1dCBjbGFzcz0ic2VhcmNoLWlucHV0IiBpZD0icGlja2VyU2VhcmNoIiBwbGFjZWhvbGRlcj0iVMOsbSBtw6F5IGNo4bunLi4uIiBvbmlucHV0PSJyZW5kZXJQaWNrZXIoKSI+CiAgICA8L2Rpdj4KICAgIDxkaXYgY2xhc3M9Imd1aWxkLWdyaWQiIGlkPSJndWlsZEdyaWQiPjwvZGl2PgogIDwvbWFpbj4KPC9zZWN0aW9uPgoKPCEtLSBTVEFHRSAzOiBTRVJWRVIgU0VUVVAgREFTSEJPQVJEIC0tPgo8ZGl2IGNsYXNzPSJhcHAiIGlkPSJzY3JlZW4tYXBwIj4KICA8YXNpZGUgY2xhc3M9InNpZGViYXIiIGlkPSJzaWRlYmFyIj4KICAgIDxkaXYgY2xhc3M9ImJyYW5kIj4KICAgICAgPGRpdiBjbGFzcz0iYnJhbmQtbWFyayIgYXJpYS1oaWRkZW49InRydWUiPgogICAgICAgIDxzdmcgdmlld0JveD0iMCAwIDI0IDI0IiB3aWR0aD0iMTgiIGhlaWdodD0iMTgiIGZpbGw9Im5vbmUiIHN0cm9rZT0iY3VycmVudENvbG9yIiBzdHJva2Utd2lkdGg9IjEuOCIgc3Ryb2tlLWxpbmVjYXA9InJvdW5kIiBzdHJva2UtbGluZWpvaW49InJvdW5kIj4KICAgICAgICAgIDxwYXRoIGQ9Ik01IDloMTF2NWE1IDUgMCAwIDEtNSA1SDEwYTUgNSAwIDAgMS01LTVWOXoiLz4KICAgICAgICAgIDxwYXRoIGQ9Ik0xNiAxMGgyYTIuNSAyLjUgMCAwIDEgMCA1aC0yIi8+CiAgICAgICAgICA8cGF0aCBkPSJNOCA1YzAgMS4yIDEgMS42IDEgMi44TTEyIDQuNWMwIDEuMyAxIDEuNyAxIDMiLz4KICAgICAgICA8L3N2Zz4KICAgICAgPC9kaXY+CiAgICAgIDxkaXY+CiAgICAgICAgPGRpdiBjbGFzcz0iYnJhbmQtbmFtZSI+UXXDoW4gVHLDoDwvZGl2PgogICAgICAgIDxkaXYgY2xhc3M9ImJyYW5kLXN1YiI+Q8OgaSDEkeG6t3QgbcOheSBjaOG7pzwvZGl2PgogICAgICA8L2Rpdj4KICAgIDwvZGl2PgoKICAgIDxkaXYgY2xhc3M9InNlcnZlci1waWNrZXIiPgogICAgICA8bGFiZWwgZm9yPSJndWlsZFNlbGVjdCI+TcOheSBjaOG7pyDEkWFuZyBj4bqldSBow6xuaDwvbGFiZWw+CiAgICAgIDxzZWxlY3QgaWQ9Imd1aWxkU2VsZWN0IiBjbGFzcz0ic2VydmVyLXNlbGVjdCIgb25jaGFuZ2U9InN3aXRjaEd1aWxkKHRoaXMudmFsdWUpIj48L3NlbGVjdD4KICAgIDwvZGl2PgoKICAgIDxuYXYgaWQ9InNpZGViYXJOYXYiPjwvbmF2PgoKICAgIDxkaXYgY2xhc3M9InNpZGViYXItZm9vdGVyIj4KICAgICAgPGRpdiBjbGFzcz0iYXZhdGFyLXNxIiBpZD0ic2JBdiI+UTwvZGl2PgogICAgICA8ZGl2IHN0eWxlPSJtaW4td2lkdGg6MCI+CiAgICAgICAgPGRpdiBpZD0ic2JVc2VyIiBzdHlsZT0iY29sb3I6dmFyKC0tdGV4dCk7Zm9udC13ZWlnaHQ6NjAwO3doaXRlLXNwYWNlOm5vd3JhcDtvdmVyZmxvdzpoaWRkZW47dGV4dC1vdmVyZmxvdzplbGxpcHNpcyI+UXXhuqNuIHRy4buLIHZpw6puPC9kaXY+CiAgICAgICAgPGRpdiBzdHlsZT0iZm9udC1zaXplOjExcHg7Y29sb3I6dmFyKC0tZGltKSI+UXV54buBbjogT3duZXIgLyBBZG1pbjwvZGl2PgogICAgICA8L2Rpdj4KICAgIDwvZGl2PgogIDwvYXNpZGU+CgogIDxkaXYgY2xhc3M9Im1haW4iPgogICAgPGhlYWRlciBjbGFzcz0idG9wYmFyIj4KICAgICAgPGRpdiBjbGFzcz0idG9wYmFyLWxlZnQiPgogICAgICAgIDxidXR0b24gY2xhc3M9Im1lbnUtYnRuIiBvbmNsaWNrPSJ0b2dnbGVNZW51KCkiIGFyaWEtbGFiZWw9Ik3hu58gbWVudSI+CiAgICAgICAgICA8c3ZnIHZpZXdCb3g9IjAgMCAyNCAyNCIgd2lkdGg9IjE4IiBoZWlnaHQ9IjE4IiBmaWxsPSJub25lIiBzdHJva2U9ImN1cnJlbnRDb2xvciIgc3Ryb2tlLXdpZHRoPSIxLjgiPjxwYXRoIGQ9Ik00IDZoMTZNNCAxMmgxNk00IDE4aDE2Ii8+PC9zdmc+CiAgICAgICAgPC9idXR0b24+CiAgICAgICAgPGRpdiBjbGFzcz0iY3J1bWIiIGlkPSJicmVhZGNydW1iIj5RdcOhbiBUcsOgIC8gPHN0cm9uZz5U4buVbmcgcXVhbjwvc3Ryb25nPjwvZGl2PgogICAgICA8L2Rpdj4KICAgICAgPGRpdiBjbGFzcz0idG9wYmFyLXJpZ2h0Ij4KICAgICAgICA8c3BhbiBjbGFzcz0iY2xvY2stcGlsbCIgaWQ9ImxpdmVDbG9jayI+LS06LS06LS08L3NwYW4+CiAgICAgICAgPGRpdiBjbGFzcz0ic3RhdHVzLXBpbGwiPjxzcGFuIGNsYXNzPSJwdWxzZSI+PC9zcGFuPkJvdCDEkWFuZyBob+G6oXQgxJHhu5luZzwvZGl2PgogICAgICAgIDxidXR0b24gY2xhc3M9ImJ0biBidG4tc20iIG9uY2xpY2s9ImJhY2tUb1BpY2tlcigpIj7EkOG7lWkgbcOheSBjaOG7pzwvYnV0dG9uPgogICAgICAgIDxidXR0b24gY2xhc3M9ImJ0biBidG4tc20iIG9uY2xpY2s9ImV4cG9ydENvbmZpZygpIj5YdeG6pXQgSlNPTjwvYnV0dG9uPgogICAgICA8L2Rpdj4KICAgIDwvaGVhZGVyPgoKICAgIDxtYWluIGNsYXNzPSJjb250ZW50IiBpZD0idmlld1Jvb3QiPjwvbWFpbj4KICA8L2Rpdj4KPC9kaXY+Cgo8IS0tIFNUSUNLWSBTQVZFIEJBUiAtLT4KPGRpdiBjbGFzcz0ic2F2ZS1iYXIiIGlkPSJzYXZlQmFyIj4KICA8c3Bhbj5C4bqhbiBjw7MgdGhheSDEkeG7lWkgY2jGsGEgbMawdS48L3NwYW4+CiAgPGRpdiBjbGFzcz0iYWN0aW9ucyI+CiAgICA8YnV0dG9uIGNsYXNzPSJidG4gYnRuLWdob3N0IiBvbmNsaWNrPSJkaXNjYXJkQ2hhbmdlcygpIj5Ib8OgbiB0w6FjPC9idXR0b24+CiAgICA8YnV0dG9uIGNsYXNzPSJidG4gYnRuLXByaW1hcnkiIG9uY2xpY2s9InNhdmVDaGFuZ2VzKCkiPkzGsHUgY8OgaSDEkeG6t3Q8L2J1dHRvbj4KICA8L2Rpdj4KPC9kaXY+Cgo8ZGl2IGNsYXNzPSJ0b2FzdCIgaWQ9InRvYXN0Ij48L2Rpdj4KCjxzY3JpcHQ+CmNvbnN0IElDT05TID0gewogIGdyaWQ6ICc8c3ZnIHZpZXdCb3g9IjAgMCAyNCAyNCIgZmlsbD0ibm9uZSIgc3Ryb2tlPSJjdXJyZW50Q29sb3IiIHN0cm9rZS13aWR0aD0iMS43Ij48cmVjdCB4PSIzIiB5PSIzIiB3aWR0aD0iNyIgaGVpZ2h0PSI3IiByeD0iMS41Ii8+PHJlY3QgeD0iMTQiIHk9IjMiIHdpZHRoPSI3IiBoZWlnaHQ9IjciIHJ4PSIxLjUiLz48cmVjdCB4PSIzIiB5PSIxNCIgd2lkdGg9IjciIGhlaWdodD0iNyIgcng9IjEuNSIvPjxyZWN0IHg9IjE0IiB5PSIxNCIgd2lkdGg9IjciIGhlaWdodD0iNyIgcng9IjEuNSIvPjwvc3ZnPicsCiAgc2xpZGVyczogJzxzdmcgdmlld0JveD0iMCAwIDI0IDI0IiBmaWxsPSJub25lIiBzdHJva2U9ImN1cnJlbnRDb2xvciIgc3Ryb2tlLXdpZHRoPSIxLjciPjxwYXRoIGQ9Ik00IDdoMTBNMTggN2gyTTQgMTdoNE0xMiAxN2g4Ii8+PGNpcmNsZSBjeD0iMTYiIGN5PSI3IiByPSIyIi8+PGNpcmNsZSBjeD0iMTAiIGN5PSIxNyIgcj0iMiIvPjwvc3ZnPicsCiAgY2xvY2s6ICc8c3ZnIHZpZXdCb3g9IjAgMCAyNCAyNCIgZmlsbD0ibm9uZSIgc3Ryb2tlPSJjdXJyZW50Q29sb3IiIHN0cm9rZS13aWR0aD0iMS43Ij48Y2lyY2xlIGN4PSIxMiIgY3k9IjEyIiByPSI5Ii8+PHBhdGggZD0iTTEyIDd2NWwzIDIiLz48L3N2Zz4nLAogIGRvb3I6ICc8c3ZnIHZpZXdCb3g9IjAgMCAyNCAyNCIgZmlsbD0ibm9uZSIgc3Ryb2tlPSJjdXJyZW50Q29sb3IiIHN0cm9rZS13aWR0aD0iMS43Ij48cGF0aCBkPSJNMTQgNEg3YTIgMiAwIDAgMC0yIDJ2MTJhMiAyIDAgMCAwIDIgMmg3Ii8+PHBhdGggZD0iTTEwIDEyaDEwTTE3IDlsMyAzLTMgMyIvPjwvc3ZnPicsCiAgc2hpZWxkOiAnPHN2ZyB2aWV3Qm94PSIwIDAgMjQgMjQiIGZpbGw9Im5vbmUiIHN0cm9rZT0iY3VycmVudENvbG9yIiBzdHJva2Utd2lkdGg9IjEuNyI+PHBhdGggZD0iTTEyIDNsNyAzdjVjMCA0LjUtMyA4LjItNyAxMC00LTEuOC03LTUuNS03LTEwVjZsNy0zeiIvPjwvc3ZnPicsCiAgbXNnOiAnPHN2ZyB2aWV3Qm94PSIwIDAgMjQgMjQiIGZpbGw9Im5vbmUiIHN0cm9rZT0iY3VycmVudENvbG9yIiBzdHJva2Utd2lkdGg9IjEuNyI+PHBhdGggZD0iTTQgNmEyIDIgMCAwIDEgMi0yaDEyYTIgMiAwIDAgMSAyIDJ2OWEyIDIgMCAwIDEtMiAySDlsLTUgNFY2eiIvPjwvc3ZnPicsCiAgdGlja2V0OiAnPHN2ZyB2aWV3Qm94PSIwIDAgMjQgMjQiIGZpbGw9Im5vbmUiIHN0cm9rZT0iY3VycmVudENvbG9yIiBzdHJva2Utd2lkdGg9IjEuNyI+PHBhdGggZD0iTTQgOGEyIDIgMCAwIDEgMi0yaDEyYTIgMiAwIDAgMSAyIDJ2Mi41YTEuNSAxLjUgMCAwIDAgMCAzVjE2YTIgMiAwIDAgMS0yIDJINmEyIDIgMCAwIDEtMi0ydi0yLjVhMS41IDEuNSAwIDAgMCAwLTNWOHoiLz48L3N2Zz4nLAogIHBpbjogJzxzdmcgdmlld0JveD0iMCAwIDI0IDI0IiBmaWxsPSJub25lIiBzdHJva2U9ImN1cnJlbnRDb2xvciIgc3Ryb2tlLXdpZHRoPSIxLjciPjxwYXRoIGQ9Ik0xNSA0bDUgNS00IDItNCA0LTIgNS0yLTItNCA0IDQtNC0yLTIgNS0yIDQtNCAyLTR6Ii8+PC9zdmc+JywKICBtaWM6ICc8c3ZnIHZpZXdCb3g9IjAgMCAyNCAyNCIgZmlsbD0ibm9uZSIgc3Ryb2tlPSJjdXJyZW50Q29sb3IiIHN0cm9rZS13aWR0aD0iMS43Ij48cmVjdCB4PSI5IiB5PSIzIiB3aWR0aD0iNiIgaGVpZ2h0PSIxMSIgcng9IjMiLz48cGF0aCBkPSJNNSAxMWE3IDcgMCAwIDAgMTQgME0xMiAxOHYzTTkgMjFoNiIvPjwvc3ZnPicsCiAgaGFzaDogJzxzdmcgdmlld0JveD0iMCAwIDI0IDI0IiBmaWxsPSJub25lIiBzdHJva2U9ImN1cnJlbnRDb2xvciIgc3Ryb2tlLXdpZHRoPSIxLjciPjxwYXRoIGQ9Ik01IDloMTRNNCAxNWgxNE0xMCA0TDggMjBNMTYgNGwtMiAxNiIvPjwvc3ZnPicsCiAgdXNlcnM6ICc8c3ZnIHZpZXdCb3g9IjAgMCAyNCAyNCIgZmlsbD0ibm9uZSIgc3Ryb2tlPSJjdXJyZW50Q29sb3IiIHN0cm9rZS13aWR0aD0iMS43Ij48Y2lyY2xlIGN4PSI5IiBjeT0iOCIgcj0iMyIvPjxwYXRoIGQ9Ik0zIDE5YTYgNiAwIDAgMSAxMiAwIi8+PGNpcmNsZSBjeD0iMTciIGN5PSI5IiByPSIyLjIiLz48cGF0aCBkPSJNMTYgMTQuNWE0LjUgNC41IDAgMCAxIDUgNC41Ii8+PC9zdmc+JywKICBmaWxlOiAnPHN2ZyB2aWV3Qm94PSIwIDAgMjQgMjQiIGZpbGw9Im5vbmUiIHN0cm9rZT0iY3VycmVudENvbG9yIiBzdHJva2Utd2lkdGg9IjEuNyI+PHBhdGggZD0iTTYgM2g4bDQgNHYxNEg2VjN6Ii8+PHBhdGggZD0iTTE0IDN2NGg0TTkgMTJoNk05IDE2aDYiLz48L3N2Zz4nLAogIGFsZXJ0OiAnPHN2ZyB2aWV3Qm94PSIwIDAgMjQgMjQiIGZpbGw9Im5vbmUiIHN0cm9rZT0iY3VycmVudENvbG9yIiBzdHJva2Utd2lkdGg9IjEuNyI+PHBhdGggZD0iTTEyIDRsOSAxNkgzTDEyIDR6Ii8+PHBhdGggZD0iTTEyIDEwdjRNMTIgMTdoLjAxIi8+PC9zdmc+JywKICBsYXllcnM6ICc8c3ZnIHZpZXdCb3g9IjAgMCAyNCAyNCIgZmlsbD0ibm9uZSIgc3Ryb2tlPSJjdXJyZW50Q29sb3IiIHN0cm9rZS13aWR0aD0iMS43Ij48cGF0aCBkPSJNMTIgM2w5IDUtOSA1LTktNSA5LTV6Ii8+PHBhdGggZD0iTTMgMTJsOSA1IDktNU0zIDE2bDkgNSA5LTUiLz48L3N2Zz4nLAogIGJvb2s6ICc8c3ZnIHZpZXdCb3g9IjAgMCAyNCAyNCIgZmlsbD0ibm9uZSIgc3Ryb2tlPSJjdXJyZW50Q29sb3IiIHN0cm9rZS13aWR0aD0iMS43Ij48cGF0aCBkPSJNNCA1LjVBMi41IDIuNSAwIDAgMSA2LjUgM0gyMHYxN0g2LjVBMi41IDIuNSAwIDAgMCA0IDIyVjUuNXoiLz48cGF0aCBkPSJNNCAxOS41QTIuNSAyLjUgMCAwIDEgNi41IDE3SDIwIi8+PC9zdmc+JywKICBzcGFyazogJzxzdmcgdmlld0JveD0iMCAwIDI0IDI0IiBmaWxsPSJub25lIiBzdHJva2U9ImN1cnJlbnRDb2xvciIgc3Ryb2tlLXdpZHRoPSIxLjciPjxwYXRoIGQ9Ik0xMiAzbDIgNiA2IDItNiAyLTIgNi0yLTYtNi0yIDYtMiAyLTZ6Ii8+PC9zdmc+Jwp9OwoKbGV0IENIQU5ORUxTID0gW107CmxldCBST0xFUyA9IFtdOwoKY29uc3QgTU9EVUxFUyA9IFsKICB7IGlkOiJnZW5lcmFsIiwgbmFtZToiQ8OgaSDEkeG6t3QgY2h1bmciLCBjYXQ6IkPGoSBi4bqjbiIsIGljb246InNsaWRlcnMiLCBkZXNjOiJUaeG7gW4gdOG7kSBs4buHbmgsIG5nw7RuIG5n4buvIHBo4bqjbiBo4buTaSwga8Oqbmgga2jDtG5nIGPhuqduIHByZWZpeCB2w6AgdmFpIHRyw7IgcXXhuqNuIHRy4buLIGJvdC4iIH0sCiAgeyBpZDoid2VsY29tZSIsIG5hbWU6IkNow6BvIG3hu6tuZyAmIFLhu51pIiwgY2F0OiJDxqEgYuG6o24iLCBpY29uOiJkb29yIiwgZGVzYzoiR+G7rWkgbOG7nWkgY2jDoG8sIHThuqFtIGJp4buHdCB0aMOgbmggdmnDqm4gbeG7m2kga8OobSBDdXN0b20gRW1iZWQgdsOgIHhlbSB0csaw4bubYyB0cuG7sWMgdGnhur9wIGtp4buDdSBEaXNjb3JkLiIgfSwKICB7IGlkOiJtZW1iZXJjb3VudCIsIG5hbWU6IsSQ4bq/bSB0aMOgbmggdmnDqm4iLCBjYXQ6IkPGoSBi4bqjbiIsIGljb246InVzZXJzIiwgZGVzYzoiSGnhu4NuIHRo4buLIHThu5VuZyBz4buRIHRow6BuaCB2acOqbiwgbmfGsOG7nWkgZMO5bmcgdsOgIGJvdCB0csOqbiB0w6puIGvDqm5oIHRo4buRbmcga8OqLiIgfSwKICB7IGlkOiJhdXRvbW9kIiwgbmFtZToiVOG7sSBraeG7g20gZHV54buHdCIsIGNhdDoiUXXhuqNuIHRy4buLIiwgaWNvbjoic2hpZWxkIiwgZGVzYzoiQ2jhurduIHNwYW0sIGzhu41jIGxpw6puIGvhur90LCB04burIGtow7NhIGPhuqVtLCBpbiBob2EgcXXDoSBt4bupYyB2w6AgdOG7sSDEkeG7mW5nIGPhuqNuaCBjw6FvLiIgfSwKICB7IGlkOiJhdXRvcmVzcG9uZGVyIiwgbmFtZToiUGjhuqNuIGjhu5NpIHThu7EgxJHhu5luZyIsIGNhdDoiUXXhuqNuIHRy4buLIiwgaWNvbjoibXNnIiwgZGVzYzoiVGhp4bq/dCBs4bqtcCB04burIGtow7NhIMSR4buDIGJvdCB04buxIHRy4bqjIGzhu51pIG5n4bqvbiBn4buNbiBob+G6t2MgZ+G7rWkgaMaw4bubbmcgZOG6q24gdHJvbmcga8OqbmguIiB9LAogIHsgaWQ6ImhvbmV5cG90IiwgbmFtZToiS8OqbmggYuG6q3kgc3BhbSIsIGNhdDoiUXXhuqNuIHRy4buLIiwgaWNvbjoiYWxlcnQiLCBkZXNjOiJU4buxIMSR4buZbmcgeOG7rSBsw70gdMOgaSBraG/huqNuIGJvdC9zcGFtIGtoaSBn4butaSB0aW4gbmjhuq9uIHbDoG8ga8OqbmggYuG6q3kuIiB9LAogIHsgaWQ6ImxvZ2dpbmciLCBuYW1lOiJOaOG6rXQga8O9IG3DoXkgY2jhu6ciLCBjYXQ6IlF14bqjbiB0cuG7iyIsIGljb246ImZpbGUiLCBkZXNjOiJHaGkgbOG6oWkgdGluIG5o4bqvbiDEkcOjIHjDs2EsIGNo4buJbmggc+G7rWEsIHRoYXkgxJHhu5VpIHZhaSB0csOyIHbDoCBsxrDhu6N0IHbDoG8gcmEgbcOheSBjaOG7py4iIH0sCiAgeyBpZDoiYW5ub3VuY2UiLCBuYW1lOiJUaMO0bmcgYsOhbyIsIGNhdDoiUXXhuqNuIHRy4buLIiwgaWNvbjoiZmlsZSIsIGRlc2M6IlNv4bqhbiB2w6AgZ+G7rWkgdGjDtG5nIGLDoW8gZOG6oW5nIEVtYmVkIHRy4buxYyBxdWFuIHbhu5tpIExpdmUgUHJldmlldyBuZ2F5IHRyw6puIHdlYi4iIH0sCiAgeyBpZDoiZW1iZWRzdHVkaW8iLCBuYW1lOiJYxrDhu59uZyBFbWJlZCIsIGNhdDoiUXXhuqNuIHRy4buLIiwgaWNvbjoic3BhcmsiLCBkZXNjOiJU4bqhbywgbMawdSB2w6AgeHXhuqV0IG5oaeG7gXUgbeG6q3UgRW1iZWQgdMO5eSBjaOG7iW5oIMSR4buDIHTDoWkgc+G7rSBk4bulbmcgY2hvIGV2ZW50IHbDoCB0aMO0bmcgYsOhby4iIH0sCiAgeyBpZDoiYWZrIiwgbmFtZToiQUZLIiwgY2F0OiJUaeG7h24gw61jaCIsIGljb246ImNsb2NrIiwgZGVzYzoiVOG7sSDEkeG7lWkgYmnhu4d0IGRhbmgga2hpIHbhuq9uZyBt4bq3dCwgZ+G7rWkgbOG7nWkgbmjhuq9uIHThu7EgxJHhu5luZyBraGkgY8OzIG5nxrDhu51pIHRhZyB2w6AgcXXhuqNuIGzDvSBrw6puaCBi4buPIHF1YS4iIH0sCiAgeyBpZDoidGlja2V0IiwgbmFtZToiSOG7lyB0cuG7oyAoVGlja2V0KSIsIGNhdDoiVGnhu4duIMOtY2giLCBpY29uOiJ0aWNrZXQiLCBkZXNjOiJU4bqhbyBrw6puaCBo4buXIHRy4bujIHJpw6puZywgY2jhu41uIGRhbmggbeG7pWMgbMawdSB0cuG7rywgdmFpIHRyw7IgaOG7lyB0cuG7oyB2w6AgZ2hpIGzhuqFpIGzhu4tjaCBz4butLiIgfSwKICB7IGlkOiJzdGlja3kiLCBuYW1lOiJUaW4gbmjhuq9uIGdoaW0gY3Xhu5FpIiwgY2F0OiJUaeG7h24gw61jaCIsIGljb246InBpbiIsIGRlc2M6Ikdp4buvIG3hu5l0IHRpbiBuaOG6r24gdGjDtG5nIGLDoW8gbHXDtG4gbuG6sW0g4bufIGTGsOG7m2kgY8O5bmcgY+G7p2Ega8OqbmggdHLDsiBjaHV54buHbi4iIH0sCiAgeyBpZDoidm9pY2VtYXN0ZXIiLCBuYW1lOiJQaMOybmcgdGhv4bqhaSB04bqhbSIsIGNhdDoiVGnhu4duIMOtY2giLCBpY29uOiJtaWMiLCBkZXNjOiJU4buxIHThuqFvIHBow7JuZyB0aG/huqFpIHJpw6puZyBraGkgdGjDoG5oIHZpw6puIHbDoG8ga8OqbmggY2jhu50gdsOgIHjDs2Ega2hpIHRy4buRbmcuIiB9LAogIHsgaWQ6InJvbGVzIiwgbmFtZToiUGFuZWwgdmFpIHRyw7IiLCBjYXQ6IlRp4buHbiDDrWNoIiwgaWNvbjoibGF5ZXJzIiwgZGVzYzoiQ2hvIHBow6lwIHRow6BuaCB2acOqbiB04buxIG5o4bqtbiB2YWkgdHLDsiB0aMO0bmcgcXVhIG7DunQgYuG6pW0gdHJvbmcga8OqbmguIiB9LAogIHsgaWQ6ImNvdW50aW5nIiwgbmFtZToixJDhur9tIHPhu5EiLCBjYXQ6IkPhu5luZyDEkeG7k25nIiwgaWNvbjoiaGFzaCIsIGRlc2M6IlRyw7IgY2jGoWkgxJHhur9tIHPhu5EgbGnDqm4gdGnhur9wLCBjaOG6t24gZ+G7rWkgdHLDuW5nIG5nxrDhu51pIHbDoCB04buxIHjhu60gbMO9IGtoaSDEkeG6v20gc2FpLiIgfSwKICB7IGlkOiJ3b3JkY2hhaW4iLCBuYW1lOiJO4buRaSB04burIiwgY2F0OiJD4buZbmcgxJHhu5NuZyIsIGljb246ImJvb2siLCBkZXNjOiJLw6puaCBu4buRaSB04burIHRp4bq/bmcgVmnhu4d0LCBraeG7g20gdHJhIHThu6sgbOG6t3AgbOG6oWkgdsOgIGzGsHUga+G7tyBs4bulYyBjaHXhu5dpIGTDoGkgbmjhuqV0LiIgfSwKICB7IGlkOiJwYXJ0bmVyIiwgbmFtZToixJDhu5FpIHTDoWMgKFBhcnRuZXIpIiwgY2F0OiJD4buZbmcgxJHhu5NuZyIsIGljb246InVzZXJzIiwgZGVzYzoiUXXhuqNuIGzDvSBrw6puaCDEkcSDbmcgxJHhu5FpIHTDoWMsIGRhbmggc8OhY2ggcGFydG5lciB2w6AgbeG6q3UgcXXhuqNuZyBjw6FvIGPhu6dhIG3DoXkgY2jhu6cuIiB9LAogIHsgaWQ6Imdsb2JhbGNoYXQiLCBuYW1lOiJDaGF0IGxpw6puIHNlcnZlciIsIGNhdDoiQ+G7mW5nIMSR4buTbmciLCBpY29uOiJtc2ciLCBkZXNjOiJL4bq/dCBu4buRaSBt4buZdCBrw6puaCDEkeG7gyB0csOyIGNodXnhu4duIHh1ecOqbiBzdeG7kXQgZ2nhu69hIGPDoWMgbcOheSBjaOG7pyBjw7MgUXXDoW4gVHLDoC4iIH0KXTsKCmNvbnN0IERFRkFVTFRfRU1CRUQgPSAoY29sb3I9IiM2ZTllODIiLCB0aXRsZT0iIikgPT4gKHsKICBlbmFibGVkOiB0cnVlLCBjb2xvciwgYXV0aG9yOiAiIiwgdGl0bGUsIHRodW1ibmFpbDogIiIsIGltYWdlOiAiIiwgZm9vdGVyOiAiIiwgdGltZXN0YW1wOiB0cnVlCn0pOwoKY29uc3QgREVGQVVMVF9DT05GSUcgPSAoKSA9PiAoewogIGVuYWJsZWQ6IHsKICAgIGdlbmVyYWw6dHJ1ZSwgYWZrOmZhbHNlLCB3ZWxjb21lOmZhbHNlLCBhdXRvbW9kOmZhbHNlLCBhdXRvcmVzcG9uZGVyOmZhbHNlLAogICAgdGlja2V0OmZhbHNlLCBzdGlja3k6ZmFsc2UsIHZvaWNlbWFzdGVyOmZhbHNlLCBob25leXBvdDpmYWxzZSwgbG9nZ2luZzpmYWxzZSwKICAgIG1lbWJlcmNvdW50OmZhbHNlLCByb2xlczpmYWxzZSwgY291bnRpbmc6ZmFsc2UsIHdvcmRjaGFpbjpmYWxzZSwKICAgIHBhcnRuZXI6ZmFsc2UsIGdsb2JhbGNoYXQ6ZmFsc2UsIGFubm91bmNlOmZhbHNlLCBlbWJlZHN0dWRpbzp0cnVlCiAgfSwKICBnZW5lcmFsOiB7IHByZWZpeDoidCEiLCBsYW5ndWFnZToidmkiLCBub3ByZWZpeF9jaGFubmVsczpbXSwgYWRtaW5fcm9sZXM6W10sIGRlbGV0ZV9jb21tYW5kOmZhbHNlIH0sCiAgYWZrOiB7IGNoYW5nZV9uaWNrbmFtZTpmYWxzZSwgbmlja25hbWVfcHJlZml4OiJbQUZLXSAiLCBhdXRvX2NsZWFyOnRydWUsIHJlcGx5X21lc3NhZ2U6IiIsIGRtX29uX21lbnRpb246ZmFsc2UsIGtlZXBfcmVhc29uX2xpbWl0OjEyMCwgaWdub3JlZF9jaGFubmVsczpbXSwgYWxsb3dlZF9yb2xlczpbXSwgcmVzZXRfbmlja19vbl9yZXR1cm46dHJ1ZSB9LAogIHdlbGNvbWU6IHsKICAgIHdlbGNvbWVfY2hhbm5lbDoiIiwgd2VsY29tZV9tZXNzYWdlOiIiLCBsZWF2ZV9jaGFubmVsOiIiLCBsZWF2ZV9tZXNzYWdlOiIiLCBhdXRvcm9sZToiIiwgc2VuZF9kbTpmYWxzZSwKICAgIHdlbGNvbWVfZW1iZWQ6IERFRkFVTFRfRU1CRUQoIiM2ZTllODIiLCAiQ2jDoG8gbeG7q25nIMSR4bq/biB24bubaSB7c2VydmVyfSIpLAogICAgZ29vZGJ5ZV9lbWJlZDogREVGQVVMVF9FTUJFRCgiI2MyNjY1YSIsICJU4bqhbSBiaeG7h3Qge3VzZXJuYW1lfSIpCiAgfSwKICBhdXRvbW9kOiB7IGFudGlfc3BhbTpmYWxzZSwgYW50aV9pbnZpdGU6ZmFsc2UsIGFudGlfbGlua3M6ZmFsc2UsIGFudGlfY2FwczpmYWxzZSwgc3BhbV9saW1pdDo1LCBiYW5uZWRfd29yZHM6IiIsIHB1bmlzaG1lbnQ6InRpbWVvdXQiLCB0aW1lb3V0X21pbnV0ZXM6MTAsIGlnbm9yZWRfY2hhbm5lbHM6W10gfSwKICBhdXRvcmVzcG9uZGVyOiB7IHJ1bGVzOltdIH0sCiAgdGlja2V0OiB7IHBhbmVsX2NoYW5uZWw6IiIsIGNhdGVnb3J5OiIiLCBzdXBwb3J0X3JvbGU6IiIsIHRyYW5zY3JpcHRfY2hhbm5lbDoiIiwgbWF4X29wZW46MSwgY2xvc2VfY29uZmlybTp0cnVlIH0sCiAgc3RpY2t5OiB7IGNoYW5uZWw6IiIsIGRlbGF5X3NlY29uZHM6MTAsIGNvbnRlbnQ6IiIgfSwKICB2b2ljZW1hc3RlcjogeyBjcmVhdG9yX2NoYW5uZWw6IiIsIGNhdGVnb3J5OiIiLCBkZWZhdWx0X2xpbWl0OjUsIG5hbWVfdGVtcGxhdGU6IiIgfSwKICBob25leXBvdDogeyBjaGFubmVsOiIiLCBhY3Rpb246InNvZnRiYW4iLCBkZWxldGVfbWVzc2FnZXM6dHJ1ZSwgbG9nX2NoYW5uZWw6IiIgfSwKICBsb2dnaW5nOiB7IGNoYW5uZWw6IiIsIG1zZ19kZWxldGU6ZmFsc2UsIG1zZ19lZGl0OmZhbHNlLCBtZW1iZXJfam9pbjpmYWxzZSwgbWVtYmVyX2xlYXZlOmZhbHNlLCByb2xlX3VwZGF0ZTpmYWxzZSwgbW9kX2FjdGlvbnM6ZmFsc2UgfSwKICBtZW1iZXJjb3VudDogeyB0b3RhbF9jaGFubmVsOiIiLCB1c2Vyc19jaGFubmVsOiIiLCBib3RzX2NoYW5uZWw6IiIsIHVwZGF0ZV9taW51dGVzOjEwIH0sCiAgcm9sZXM6IHsgcGFuZWxfY2hhbm5lbDoiIiwgdGl0bGU6IiIsIG1vZGU6Im11bHRpcGxlIiwgYXZhaWxhYmxlOltdIH0sCiAgY291bnRpbmc6IHsgY2hhbm5lbDoiIiwgYWxsb3dfc2FtZV91c2VyOmZhbHNlLCByZXNldF9vbl9mYWlsOnRydWUsIHJlYWN0X2NoZWNrOnRydWUgfSwKICB3b3JkY2hhaW46IHsgY2hhbm5lbDoiIiwgcHJldmVudF9yZXBlYXQ6dHJ1ZSwgbWluX2xlbmd0aDoyLCBhdXRvX3Jlc2V0X3JvdW5kOnRydWUgfSwKICBwYXJ0bmVyOiB7IGNoYW5uZWw6IiIsIGxpc3RfY2hhbm5lbDoiIiwgc2VydmVyX2FkOiIiLCB0b3RhbDowIH0sCiAgZ2xvYmFsY2hhdDogeyBjaGFubmVsOiIiIH0sCiAgYW5ub3VuY2U6IHsgY2hhbm5lbDoiIiwgdGl0bGU6IlRow7RuZyBiw6FvIG3DoXkgY2jhu6ciLCBjb250ZW50OiIiLCBjb2xvcjoiI2M3YTQ3NCIsIGF1dGhvcjoiIiwgdGh1bWJuYWlsOiIiLCBpbWFnZToiIiwgZm9vdGVyOiIiLCB0aW1lc3RhbXA6dHJ1ZSB9LAogIGVtYmVkczogWwogICAgeyBpZDoicHJlc2V0LTEiLCBuYW1lOiJ0aG9uZy1iYW8tbWF1IiwgY2hhbm5lbDoiIiwgY29udGVudDoiIiwgY29sb3I6IiNjN2E0NzQiLCBhdXRob3I6IlF1w6FuIFRyw6AiLCB0aXRsZToiVGnDqnUgxJHhu4EgbeG6q3UiLCBkZXNjcmlwdGlvbjoiTmjhuq1wIG7hu5lpIGR1bmcgdOG6oWkgxJHDonkg4oCUIGjhu5cgdHLhu6MgKirEkeG6rW0qKiwgKm5naGnDqm5nKiwgX19n4bqhY2ggY2jDom5fXyB2w6AgeHXhu5FuZyBkw7JuZy4iLCB0aHVtYm5haWw6IiIsIGltYWdlOiIiLCBmb290ZXI6IlF1w6FuIFRyw6AiLCB0aW1lc3RhbXA6dHJ1ZSB9CiAgXQp9KTsKCi8vID09PT09PSBD4bqkVSBIw4xOSCBL4bq+VCBO4buQSSBCQUNLRU5EID09PT09PQpjb25zdCBBUElfQkFTRSA9ICJodHRwczovL3RhaWxzY2FsZS10ZXJtdXgudGFpbDM0YzQyZi50cy5uZXQiOwpjb25zdCBhcGlVcmwgPSAocCkgPT4gKEFQSV9CQVNFID8gQVBJX0JBU0UucmVwbGFjZSgvXC8kLywgIiIpIDogIiIpICsgcDsKLy8gPT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09Cgpjb25zdCBPQVVUSF9DTElFTlRfSUQgPSAiMTI5MDg5NzE1MDk2ODA3NDMxMSI7CmxldCBHVUlMRFMgPSBbXTsKbGV0IHN0b3JlID0geyBndWlsZElkOiAiIiwgZ3VpbGRzOiB7fSB9OwpsZXQgYWN0aXZlUGFnZSA9ICJvdmVydmlldyI7CmxldCBvdmVydmlld0NhdCA9ICJU4bqldCBj4bqjIjsKbGV0IG92ZXJ2aWV3U2VhcmNoID0gIiI7CmxldCB3ZWxjb21lVGFiID0gIndlbGNvbWUiOwpsZXQgYWN0aXZlRW1iZWRJZCA9ICJwcmVzZXQtMSI7CmxldCBkcmFmdCA9IERFRkFVTFRfQ09ORklHKCk7CmxldCBkaXJ0eSA9IGZhbHNlOwpsZXQgYXV0aFVzZXIgPSBudWxsOwoKZnVuY3Rpb24gY2xvbmUobyl7IHJldHVybiBKU09OLnBhcnNlKEpTT04uc3RyaW5naWZ5KG8pKTsgfQpmdW5jdGlvbiBlc2Mocyl7IHJldHVybiBTdHJpbmcocz8/IiIpLnJlcGxhY2UoL1smPD4iJ10vZyxtPT4oeyImIjoiJmFtcDsiLCI8IjoiJmx0OyIsIj4iOiImZ3Q7IiwnIic6IiZxdW90OyIsIiciOiImIzM5OyJ9W21dKSk7IH0KZnVuY3Rpb24gY3VycmVudEd1aWxkKCl7IHJldHVybiBHVUlMRFMuZmluZChnPT5nLmlkPT09c3RvcmUuZ3VpbGRJZCkgfHwgR1VJTERTWzBdIHx8IHsgaWQ6IiIsIG5hbWU6IlF1w6FuIFRyw6AiLCBtZW1iZXJzOjAsIGNoYW5uZWxzOjAgfTsgfQoKZnVuY3Rpb24gbWVyZ2VXaXRoRGVmYXVsdHMocmF3KXsKICBjb25zdCBkZWYgPSBERUZBVUxUX0NPTkZJRygpOwogIGNvbnN0IG91dCA9IE9iamVjdC5hc3NpZ24oZGVmLCByYXcgfHwge30pOwogIG91dC5lbmFibGVkID0gT2JqZWN0LmFzc2lnbihERUZBVUxUX0NPTkZJRygpLmVuYWJsZWQsIChyYXcgJiYgcmF3LmVuYWJsZWQpIHx8IHt9KTsKICBvdXQud2VsY29tZSA9IE9iamVjdC5hc3NpZ24oREVGQVVMVF9DT05GSUcoKS53ZWxjb21lLCAocmF3ICYmIHJhdy53ZWxjb21lKSB8fCB7fSk7CiAgb3V0LndlbGNvbWUud2VsY29tZV9lbWJlZCA9IE9iamVjdC5hc3NpZ24oREVGQVVMVF9FTUJFRCgiIzZlOWU4MiIsICJDaMOgbyBt4burbmcgxJHhur9uIHbhu5tpIHtzZXJ2ZXJ9IiksIG91dC53ZWxjb21lLndlbGNvbWVfZW1iZWQgfHwge30pOwogIG91dC53ZWxjb21lLmdvb2RieWVfZW1iZWQgPSBPYmplY3QuYXNzaWduKERFRkFVTFRfRU1CRUQoIiNjMjY2NWEiLCAiVOG6oW0gYmnhu4d0IHt1c2VybmFtZX0iKSwgb3V0LndlbGNvbWUuZ29vZGJ5ZV9lbWJlZCB8fCB7fSk7CiAgb3V0LmFubm91bmNlID0gT2JqZWN0LmFzc2lnbihERUZBVUxUX0NPTkZJRygpLmFubm91bmNlLCAocmF3ICYmIHJhdy5hbm5vdW5jZSkgfHwge30pOwogIGlmKCFBcnJheS5pc0FycmF5KG91dC5lbWJlZHMpIHx8ICFvdXQuZW1iZWRzLmxlbmd0aCkgb3V0LmVtYmVkcyA9IERFRkFVTFRfQ09ORklHKCkuZW1iZWRzOwogIHJldHVybiBvdXQ7Cn0KCmZ1bmN0aW9uIHNldERpcnR5KHY9dHJ1ZSl7CiAgZGlydHkgPSB2OwogIGRvY3VtZW50LmdldEVsZW1lbnRCeUlkKCJzYXZlQmFyIikuY2xhc3NMaXN0LnRvZ2dsZSgic2hvdyIsIGRpcnR5KTsKfQphc3luYyBmdW5jdGlvbiBzYXZlQ2hhbmdlcygpewogIGNvbnN0IGdpZCA9IHN0b3JlLmd1aWxkSWQ7CiAgdHJ5IHsKICAgIGNvbnN0IHIgPSBhd2FpdCBmZXRjaChhcGlVcmwoYC9zZXR1cC9hcGkvZ3VpbGQvJHtlbmNvZGVVUklDb21wb25lbnQoZ2lkKX0vY29uZmlnYCksIHsKICAgICAgY3JlZGVudGlhbHM6ICJpbmNsdWRlIiwgbWV0aG9kOiAiUE9TVCIsIGhlYWRlcnM6IHsiQ29udGVudC1UeXBlIjogImFwcGxpY2F0aW9uL2pzb24ifSwgYm9keTogSlNPTi5zdHJpbmdpZnkoZHJhZnQpCiAgICB9KTsKICAgIGNvbnN0IGQgPSBhd2FpdCByLmpzb24oKTsKICAgIGlmKCFkLm9rKXsgc2hvd1RvYXN0KCJM4buXaSBsxrB1OiAiICsgKGQuZXJyb3IgfHwgci5zdGF0dXMpKTsgcmV0dXJuOyB9CiAgICBzdG9yZS5ndWlsZHNbZ2lkXSA9IGNsb25lKGRyYWZ0KTsKICAgIHNldERpcnR5KGZhbHNlKTsKICAgIHJlbmRlclNpZGViYXIoKTsKICAgIHNob3dUb2FzdCgixJDDoyBsxrB1IGPDoGkgxJHhurd0IHRo4bqtdCBjaG8gIiArIGN1cnJlbnRHdWlsZCgpLm5hbWUgKyAiLiIpOwogIH0gY2F0Y2goZSl7CiAgICBzaG93VG9hc3QoIktow7RuZyBr4bq/dCBu4buRaSDEkcaw4bujYyBzZXJ2ZXIgxJHhu4MgbMawdS4iKTsKICB9Cn0KZnVuY3Rpb24gZGlzY2FyZENoYW5nZXMoKXsKICBkcmFmdCA9IGNsb25lKHN0b3JlLmd1aWxkc1tzdG9yZS5ndWlsZElkXSB8fCBERUZBVUxUX0NPTkZJRygpKTsKICBzZXREaXJ0eShmYWxzZSk7CiAgcmVuZGVyKCk7CiAgc2hvd1RvYXN0KCLEkMOjIGhvw6BuIHTDoWMgdGhheSDEkeG7lWkuIik7Cn0KZnVuY3Rpb24gc3dpdGNoR3VpbGQoaWQpeyBzZWxlY3RTZXJ2ZXIoaWQpOyB9CmZ1bmN0aW9uIG5hdmlnYXRlKHBhZ2UpewogIGFjdGl2ZVBhZ2UgPSBwYWdlOwogIHRvZ2dsZU1lbnUoZmFsc2UpOwogIHJlbmRlcigpOwogIHdpbmRvdy5zY3JvbGxUbyh7dG9wOjAsIGJlaGF2aW9yOiJzbW9vdGgifSk7Cn0KZnVuY3Rpb24gdG9nZ2xlTWVudShmb3JjZSl7CiAgY29uc3Qgc2IgPSBkb2N1bWVudC5nZXRFbGVtZW50QnlJZCgic2lkZWJhciIpOwogIGNvbnN0IGJkID0gZG9jdW1lbnQuZ2V0RWxlbWVudEJ5SWQoImJhY2tkcm9wIik7CiAgY29uc3Qgb3BlbiA9IHR5cGVvZiBmb3JjZSA9PT0gImJvb2xlYW4iID8gZm9yY2UgOiAhc2IuY2xhc3NMaXN0LmNvbnRhaW5zKCJvcGVuIik7CiAgc2IuY2xhc3NMaXN0LnRvZ2dsZSgib3BlbiIsIG9wZW4pOwogIGJkLmNsYXNzTGlzdC50b2dnbGUoInNob3ciLCBvcGVuKTsKfQpmdW5jdGlvbiBzaG93VG9hc3QobXNnKXsKICBjb25zdCBlbCA9IGRvY3VtZW50LmdldEVsZW1lbnRCeUlkKCJ0b2FzdCIpOwogIGVsLnRleHRDb250ZW50ID0gbXNnOwogIGVsLmNsYXNzTGlzdC5hZGQoInNob3ciKTsKICBjbGVhclRpbWVvdXQod2luZG93Ll90KTsKICB3aW5kb3cuX3QgPSBzZXRUaW1lb3V0KCgpPT5lbC5jbGFzc0xpc3QucmVtb3ZlKCJzaG93IiksIDI0MDApOwp9CmZ1bmN0aW9uIGV4cG9ydENvbmZpZygpewogIGNvbnN0IGJsb2IgPSBuZXcgQmxvYihbSlNPTi5zdHJpbmdpZnkoZHJhZnQsIG51bGwsIDIpXSwge3R5cGU6ImFwcGxpY2F0aW9uL2pzb24ifSk7CiAgY29uc3QgYSA9IGRvY3VtZW50LmNyZWF0ZUVsZW1lbnQoImEiKTsKICBhLmhyZWYgPSBVUkwuY3JlYXRlT2JqZWN0VVJMKGJsb2IpOwogIGEuZG93bmxvYWQgPSBgcXVhbnRyYV8ke3N0b3JlLmd1aWxkSWQgfHwgImNvbmZpZyJ9X2NvbmZpZy5qc29uYDsKICBhLmNsaWNrKCk7CiAgc2hvd1RvYXN0KCLEkMOjIHh14bqldCB04buHcCBj4bqldSBow6xuaCBKU09OLiIpOwp9CgovKiA9PT09PSBNYXJrZG93biAmIERpc2NvcmQgTGl2ZSBQcmV2aWV3IGhlbHBlcnMgPT09PT0gKi8KZnVuY3Rpb24gcmVwbGFjZVZhcnMoc3RyKXsKICBjb25zdCBnID0gY3VycmVudEd1aWxkKCk7CiAgcmV0dXJuIFN0cmluZyhzdHJ8fCIiKQogICAgLnJlcGxhY2VBbGwoInt1c2VyfSIsICJAIiArIChhdXRoVXNlcj8udXNlcm5hbWUgfHwgInFueXRoeCIpKQogICAgLnJlcGxhY2VBbGwoInt1c2VybmFtZX0iLCBhdXRoVXNlcj8udXNlcm5hbWUgfHwgInFueXRoeCIpCiAgICAucmVwbGFjZUFsbCgie3NlcnZlcn0iLCBnLm5hbWUgfHwgIlF1w6FuIFRyw6AiKQogICAgLnJlcGxhY2VBbGwoInttZW1iZXJjb3VudH0iLCBTdHJpbmcoZy5tZW1iZXJzIHx8IDApKTsKfQpmdW5jdGlvbiByZW5kZXJEaXNjb3JkTWQocmF3KXsKICBsZXQgcyA9IGVzYyhyZXBsYWNlVmFycyhyYXcpKTsKICBzID0gcy5yZXBsYWNlKC9gKFteYFxuXSspYC9nLCAiPGNvZGU+JDE8L2NvZGU+Iik7CiAgcyA9IHMucmVwbGFjZSgvX18oW1xzXFNdKz8pX18vZywgIjx1PiQxPC91PiIpOwogIHMgPSBzLnJlcGxhY2UoL1wqXCooW1xzXFNdKz8pXCpcKi9nLCAiPHN0cm9uZz4kMTwvc3Ryb25nPiIpOwogIHMgPSBzLnJlcGxhY2UoL1wqKFteKlxuXSspXCovZywgIjxlbT4kMTwvZW0+Iik7CiAgcyA9IHMucmVwbGFjZSgvfn4oW1xzXFNdKz8pfn4vZywgIjxzPiQxPC9zPiIpOwogIHMgPSBzLnJlcGxhY2UoLyhAZXZlcnlvbmV8QGhlcmV8QFteXHM8XSt8I1teXHM8XSspL2csICc8c3BhbiBjbGFzcz0iZGMtbWVudGlvbiI+JDE8L3NwYW4+Jyk7CiAgcmV0dXJuIHM7Cn0KZnVuY3Rpb24gd3JhcE1kKHRleHRhcmVhSWQsIG9wZW4sIGNsb3NlKXsKICBjb25zdCBlbCA9IGRvY3VtZW50LmdldEVsZW1lbnRCeUlkKHRleHRhcmVhSWQpOwogIGlmKCFlbCkgcmV0dXJuOwogIGNvbnN0IHN0YXJ0ID0gZWwuc2VsZWN0aW9uU3RhcnQsIGVuZCA9IGVsLnNlbGVjdGlvbkVuZDsKICBjb25zdCBzZWwgPSBlbC52YWx1ZS5zbGljZShzdGFydCwgZW5kKSB8fCAibuG7mWkgZHVuZyI7CiAgZWwudmFsdWUgPSBlbC52YWx1ZS5zbGljZSgwLCBzdGFydCkgKyBvcGVuICsgc2VsICsgY2xvc2UgKyBlbC52YWx1ZS5zbGljZShlbmQpOwogIGVsLmZvY3VzKCk7CiAgZWwuc2VsZWN0aW9uU3RhcnQgPSBzdGFydCArIG9wZW4ubGVuZ3RoOwogIGVsLnNlbGVjdGlvbkVuZCA9IHN0YXJ0ICsgb3Blbi5sZW5ndGggKyBzZWwubGVuZ3RoOwogIGVsLmRpc3BhdGNoRXZlbnQobmV3IEV2ZW50KCJpbnB1dCIpKTsKfQpmdW5jdGlvbiBpbnNlcnRWYXIodGV4dGFyZWFJZCwgdG9rZW4pewogIGNvbnN0IGVsID0gZG9jdW1lbnQuZ2V0RWxlbWVudEJ5SWQodGV4dGFyZWFJZCk7CiAgaWYoIWVsKSByZXR1cm47CiAgY29uc3Qgc3RhcnQgPSBlbC5zZWxlY3Rpb25TdGFydDsKICBlbC52YWx1ZSA9IGVsLnZhbHVlLnNsaWNlKDAsIHN0YXJ0KSArIHRva2VuICsgZWwudmFsdWUuc2xpY2UoZWwuc2VsZWN0aW9uRW5kKTsKICBlbC5mb2N1cygpOwogIGVsLnNlbGVjdGlvblN0YXJ0ID0gZWwuc2VsZWN0aW9uRW5kID0gc3RhcnQgKyB0b2tlbi5sZW5ndGg7CiAgZWwuZGlzcGF0Y2hFdmVudChuZXcgRXZlbnQoImlucHV0IikpOwp9CmZ1bmN0aW9uIG1kVG9vbGJhcih0ZXh0YXJlYUlkLCBzaG93VmFycz10cnVlKXsKICByZXR1cm4gYDxkaXYgY2xhc3M9Im1kLWJhciI+CiAgICA8YnV0dG9uIHR5cGU9ImJ1dHRvbiIgY2xhc3M9Im1kLWJ0biIgdGl0bGU9IkluIMSR4bqtbSIgb25jbGljaz0id3JhcE1kKCcke3RleHRhcmVhSWR9JywnKionLCcqKicpIj5CPC9idXR0b24+CiAgICA8YnV0dG9uIHR5cGU9ImJ1dHRvbiIgY2xhc3M9Im1kLWJ0biIgc3R5bGU9ImZvbnQtc3R5bGU6aXRhbGljIiB0aXRsZT0iSW4gbmdoacOqbmciIG9uY2xpY2s9IndyYXBNZCgnJHt0ZXh0YXJlYUlkfScsJyonLCcqJykiPkk8L2J1dHRvbj4KICAgIDxidXR0b24gdHlwZT0iYnV0dG9uIiBjbGFzcz0ibWQtYnRuIiBzdHlsZT0idGV4dC1kZWNvcmF0aW9uOnVuZGVybGluZSIgdGl0bGU9IkfhuqFjaCBjaMOibiIgb25jbGljaz0id3JhcE1kKCcke3RleHRhcmVhSWR9JywnX18nLCdfXycpIj5VPC9idXR0b24+CiAgICA8YnV0dG9uIHR5cGU9ImJ1dHRvbiIgY2xhc3M9Im1kLWJ0biIgc3R5bGU9InRleHQtZGVjb3JhdGlvbjpsaW5lLXRocm91Z2giIHRpdGxlPSJH4bqhY2ggbmdhbmciIG9uY2xpY2s9IndyYXBNZCgnJHt0ZXh0YXJlYUlkfScsJ35+Jywnfn4nKSI+UzwvYnV0dG9uPgogICAgPGJ1dHRvbiB0eXBlPSJidXR0b24iIGNsYXNzPSJtZC1idG4iIHN0eWxlPSJmb250LWZhbWlseTp2YXIoLS1tb25vKSIgdGl0bGU9IkNvZGUiIG9uY2xpY2s9IndyYXBNZCgnJHt0ZXh0YXJlYUlkfScsJ1xgJywnXGAnKSI+Jmx0Oy8mZ3Q7PC9idXR0b24+CiAgICAke3Nob3dWYXJzID8gYDxzcGFuIGNsYXNzPSJtZC1zZXAiPjwvc3Bhbj4KICAgICAgPGJ1dHRvbiB0eXBlPSJidXR0b24iIGNsYXNzPSJtZC12YXIiIG9uY2xpY2s9Imluc2VydFZhcignJHt0ZXh0YXJlYUlkfScsJ3t1c2VyfScpIj57dXNlcn08L2J1dHRvbj4KICAgICAgPGJ1dHRvbiB0eXBlPSJidXR0b24iIGNsYXNzPSJtZC12YXIiIG9uY2xpY2s9Imluc2VydFZhcignJHt0ZXh0YXJlYUlkfScsJ3t1c2VybmFtZX0nKSI+e3VzZXJuYW1lfTwvYnV0dG9uPgogICAgICA8YnV0dG9uIHR5cGU9ImJ1dHRvbiIgY2xhc3M9Im1kLXZhciIgb25jbGljaz0iaW5zZXJ0VmFyKCcke3RleHRhcmVhSWR9Jywne3NlcnZlcn0nKSI+e3NlcnZlcn08L2J1dHRvbj4KICAgICAgPGJ1dHRvbiB0eXBlPSJidXR0b24iIGNsYXNzPSJtZC12YXIiIG9uY2xpY2s9Imluc2VydFZhcignJHt0ZXh0YXJlYUlkfScsJ3ttZW1iZXJjb3VudH0nKSI+e21lbWJlcmNvdW50fTwvYnV0dG9uPmAgOiAiIn0KICA8L2Rpdj5gOwp9CmZ1bmN0aW9uIGJ1aWxkRGlzY29yZFByZXZpZXcob3B0cyl7CiAgY29uc3QgY2ggPSBlc2MoKG9wdHMuY2hhbm5lbCB8fCBDSEFOTkVMU1swXSB8fCAia8OqbmgiKS5yZXBsYWNlKC9eIy8sICIiKSk7CiAgY29uc3Qgbm93U3RyID0gbmV3IERhdGUoKS50b0xvY2FsZVRpbWVTdHJpbmcoInZpLVZOIiwge2hvdXI6IjItZGlnaXQiLCBtaW51dGU6IjItZGlnaXQifSk7CiAgY29uc3QgY29sb3IgPSAvXiNbMC05YS1mQS1GXXs2fSQvLnRlc3Qob3B0cy5jb2xvciB8fCAiIikgPyBvcHRzLmNvbG9yIDogIiM2ZTllODIiOwogIGNvbnN0IGhhc0VtYmVkID0gb3B0cy5lbWJlZEVuYWJsZWQgIT09IGZhbHNlOwogIGNvbnN0IGNvbnRlbnQgPSAob3B0cy5jb250ZW50IHx8ICIiKS50cmltKCk7CiAgcmV0dXJuIGA8ZGl2IGNsYXNzPSJkYy13aW5kb3ciPgogICAgPGRpdiBjbGFzcz0iZGMtdG9wIj4KICAgICAgPHNwYW4+PHNwYW4gY2xhc3M9ImNoLWhhc2giPiM8L3NwYW4+JHtjaH08L3NwYW4+CiAgICAgIDxzcGFuIHN0eWxlPSJmb250LXNpemU6MTFweDtjb2xvcjp2YXIoLS1kYy1tdXRlZCkiPlhlbSB0csaw4bubYyB0cuG7sWMgdGnhur9wPC9zcGFuPgogICAgPC9kaXY+CiAgICA8ZGl2IGNsYXNzPSJkYy1ib2R5LXdyYXAiPgogICAgICA8ZGl2IGNsYXNzPSJkYy1tc2ciPgogICAgICAgIDxkaXYgY2xhc3M9ImRjLWF2Ij5RVDwvZGl2PgogICAgICAgIDxkaXYgc3R5bGU9Im1pbi13aWR0aDowO2ZsZXg6MSI+CiAgICAgICAgICA8ZGl2IGNsYXNzPSJkYy1tZXRhIj48c3BhbiBjbGFzcz0iZGMtYXV0aG9yIj5RdcOhbiBUcsOgPC9zcGFuPjxzcGFuIGNsYXNzPSJkYy10YWciPkFQUDwvc3Bhbj48c3BhbiBjbGFzcz0iZGMtdGltZSI+SMO0bSBuYXkgbMO6YyAke25vd1N0cn08L3NwYW4+PC9kaXY+CiAgICAgICAgICAke2NvbnRlbnQgPyBgPGRpdiBjbGFzcz0iZGMtYm9keSI+JHtyZW5kZXJEaXNjb3JkTWQoY29udGVudCl9PC9kaXY+YCA6ICghaGFzRW1iZWQgPyBgPGRpdiBjbGFzcz0iZGMtYm9keSIgc3R5bGU9ImNvbG9yOnZhcigtLWRjLW11dGVkKSI+KHRy4buRbmcpPC9kaXY+YCA6ICIiKX0KICAgICAgICAgICR7aGFzRW1iZWQgPyBgPGRpdiBjbGFzcz0iZGMtZW1iZWQiIHN0eWxlPSJib3JkZXItbGVmdC1jb2xvcjoke2NvbG9yfSI+CiAgICAgICAgICAgIDxkaXYgY2xhc3M9ImRjLWVtYmVkLWdyaWQiPgogICAgICAgICAgICAgIDxkaXYgY2xhc3M9ImRjLWVtYmVkLW1haW4iPgogICAgICAgICAgICAgICAgJHtvcHRzLmF1dGhvciA/IGA8ZGl2IGNsYXNzPSJkYy1lbS1hdXRob3IiPiR7ZXNjKHJlcGxhY2VWYXJzKG9wdHMuYXV0aG9yKSl9PC9kaXY+YCA6ICIifQogICAgICAgICAgICAgICAgJHtvcHRzLnRpdGxlID8gYDxkaXYgY2xhc3M9ImRjLWVtLXRpdGxlIj4ke2VzYyhyZXBsYWNlVmFycyhvcHRzLnRpdGxlKSl9PC9kaXY+YCA6ICIifQogICAgICAgICAgICAgICAgJHtvcHRzLmRlc2NyaXB0aW9uID8gYDxkaXYgY2xhc3M9ImRjLWVtLWRlc2MiPiR7cmVuZGVyRGlzY29yZE1kKG9wdHMuZGVzY3JpcHRpb24pfTwvZGl2PmAgOiAiIn0KICAgICAgICAgICAgICA8L2Rpdj4KICAgICAgICAgICAgICAke29wdHMudGh1bWJuYWlsID8gYDxpbWcgY2xhc3M9ImRjLWVtLXRodW1iIiBzcmM9IiR7ZXNjKG9wdHMudGh1bWJuYWlsKX0iIG9uZXJyb3I9InRoaXMuc3R5bGUuZGlzcGxheT0nbm9uZSciIGFsdD0iIj5gIDogIiJ9CiAgICAgICAgICAgIDwvZGl2PgogICAgICAgICAgICAke29wdHMuaW1hZ2UgPyBgPGltZyBjbGFzcz0iZGMtZW0taW1nIiBzcmM9IiR7ZXNjKG9wdHMuaW1hZ2UpfSIgb25lcnJvcj0idGhpcy5zdHlsZS5kaXNwbGF5PSdub25lJyIgYWx0PSIiPmAgOiAiIn0KICAgICAgICAgICAgJHsob3B0cy5mb290ZXIgfHwgb3B0cy50aW1lc3RhbXApID8gYDxkaXYgY2xhc3M9ImRjLWVtLWZvb3RlciI+JHtlc2MocmVwbGFjZVZhcnMob3B0cy5mb290ZXIgfHwgIiIpKX0ke29wdHMuZm9vdGVyICYmIG9wdHMudGltZXN0YW1wID8gIiDCtyAiIDogIiJ9JHtvcHRzLnRpbWVzdGFtcCA/IGBIw7RtIG5heSBsw7pjICR7bm93U3RyfWAgOiAiIn08L2Rpdj5gIDogIiJ9CiAgICAgICAgICA8L2Rpdj5gIDogIiJ9CiAgICAgICAgPC9kaXY+CiAgICAgIDwvZGl2PgogICAgPC9kaXY+CiAgPC9kaXY+YDsKfQoKZnVuY3Rpb24gZ2V0V2VsY29tZVByZXZpZXdPcHRzKCl7CiAgY29uc3QgdyA9IGRyYWZ0LndlbGNvbWU7CiAgY29uc3QgaXNXID0gd2VsY29tZVRhYiA9PT0gIndlbGNvbWUiOwogIGNvbnN0IGVtID0gaXNXID8gdy53ZWxjb21lX2VtYmVkIDogdy5nb29kYnllX2VtYmVkOwogIHJldHVybiB7CiAgICBjaGFubmVsOiBpc1cgPyB3LndlbGNvbWVfY2hhbm5lbCA6IHcubGVhdmVfY2hhbm5lbCwKICAgIGNvbnRlbnQ6IGVtLmVuYWJsZWQgPyAiIiA6IChpc1cgPyB3LndlbGNvbWVfbWVzc2FnZSA6IHcubGVhdmVfbWVzc2FnZSksCiAgICBlbWJlZEVuYWJsZWQ6ICEhZW0uZW5hYmxlZCwKICAgIGNvbG9yOiBlbS5jb2xvciwKICAgIGF1dGhvcjogZW0uYXV0aG9yLAogICAgdGl0bGU6IGVtLnRpdGxlLAogICAgZGVzY3JpcHRpb246IGlzVyA/IHcud2VsY29tZV9tZXNzYWdlIDogdy5sZWF2ZV9tZXNzYWdlLAogICAgdGh1bWJuYWlsOiBlbS50aHVtYm5haWwsCiAgICBpbWFnZTogZW0uaW1hZ2UsCiAgICBmb290ZXI6IGVtLmZvb3RlciwKICAgIHRpbWVzdGFtcDogISFlbS50aW1lc3RhbXAKICB9Owp9CmZ1bmN0aW9uIHJlZnJlc2hXZWxjb21lUHJldmlldygpewogIGNvbnN0IGVsID0gZG9jdW1lbnQuZ2V0RWxlbWVudEJ5SWQoIndlbGNvbWVMaXZlUHJldmlldyIpOwogIGlmKGVsKSBlbC5pbm5lckhUTUwgPSBidWlsZERpc2NvcmRQcmV2aWV3KGdldFdlbGNvbWVQcmV2aWV3T3B0cygpKTsKfQpmdW5jdGlvbiB1cGRhdGVXZWxjb21lRW1iZWQoa2V5LCB2YWwpewogIGNvbnN0IHRhcmdldCA9IHdlbGNvbWVUYWIgPT09ICJ3ZWxjb21lIiA/IGRyYWZ0LndlbGNvbWUud2VsY29tZV9lbWJlZCA6IGRyYWZ0LndlbGNvbWUuZ29vZGJ5ZV9lbWJlZDsKICB0YXJnZXRba2V5XSA9IHZhbDsKICBzZXREaXJ0eSh0cnVlKTsKICBpZihrZXkgPT09ICJlbmFibGVkIikgcmVuZGVyVmlldygpOwogIGVsc2UgcmVmcmVzaFdlbGNvbWVQcmV2aWV3KCk7Cn0KZnVuY3Rpb24gcmVmcmVzaEFubm91bmNlUHJldmlldygpewogIGNvbnN0IGVsID0gZG9jdW1lbnQuZ2V0RWxlbWVudEJ5SWQoImFubm91bmNlTGl2ZVByZXZpZXciKTsKICBpZighZWwpIHJldHVybjsKICBjb25zdCBhID0gZHJhZnQuYW5ub3VuY2U7CiAgZWwuaW5uZXJIVE1MID0gYnVpbGREaXNjb3JkUHJldmlldyh7CiAgICBjaGFubmVsOiBhLmNoYW5uZWwsIGNvbnRlbnQ6ICIiLCBlbWJlZEVuYWJsZWQ6IHRydWUsIGNvbG9yOiBhLmNvbG9yIHx8ICIjYzdhNDc0IiwKICAgIGF1dGhvcjogYS5hdXRob3IsIHRpdGxlOiBhLnRpdGxlLCBkZXNjcmlwdGlvbjogYS5jb250ZW50LCB0aHVtYm5haWw6IGEudGh1bWJuYWlsLAogICAgaW1hZ2U6IGEuaW1hZ2UsIGZvb3RlcjogYS5mb290ZXIgfHwgKGN1cnJlbnRHdWlsZCgpLm5hbWUgKyAiIMK3IFF1w6FuIFRyw6AiKSwgdGltZXN0YW1wOiBhLnRpbWVzdGFtcCAhPT0gZmFsc2UKICB9KTsKfQpmdW5jdGlvbiB1cGRhdGVFbWJlZFByZXNldChrZXksIHZhbCl7CiAgY29uc3QgY3VyID0gZHJhZnQuZW1iZWRzLmZpbmQoZT0+ZS5pZD09PWFjdGl2ZUVtYmVkSWQpOwogIGlmKCFjdXIpIHJldHVybjsKICBjdXJba2V5XSA9IHZhbDsKICBzZXREaXJ0eSh0cnVlKTsKICBjb25zdCBlbCA9IGRvY3VtZW50LmdldEVsZW1lbnRCeUlkKCJlbWJlZFN0dWRpb1ByZXZpZXciKTsKICBpZihlbCkgZWwuaW5uZXJIVE1MID0gYnVpbGREaXNjb3JkUHJldmlldyhjdXIpOwp9CmZ1bmN0aW9uIGFkZEVtYmVkUHJlc2V0KCl7CiAgY29uc3QgaWQgPSAicHJlc2V0LSIgKyBEYXRlLm5vdygpOwogIGRyYWZ0LmVtYmVkcy5wdXNoKHsgaWQsIG5hbWU6ImVtYmVkLSIgKyAoZHJhZnQuZW1iZWRzLmxlbmd0aCsxKSwgY2hhbm5lbDpDSEFOTkVMU1swXXx8IiIsIGNvbnRlbnQ6IiIsIGNvbG9yOiIjYzdhNDc0IiwgYXV0aG9yOiJRdcOhbiBUcsOgIiwgdGl0bGU6IlRpw6p1IMSR4buBIG3hu5tpIiwgZGVzY3JpcHRpb246Ik5o4bqtcCBu4buZaSBkdW5nIGVtYmVkIHThuqFpIMSRw6J5LiIsIHRodW1ibmFpbDoiIiwgaW1hZ2U6IiIsIGZvb3RlcjoiUXXDoW4gVHLDoCIsIHRpbWVzdGFtcDp0cnVlIH0pOwogIGFjdGl2ZUVtYmVkSWQgPSBpZDsKICBzZXREaXJ0eSh0cnVlKTsKICByZW5kZXJWaWV3KCk7Cn0KZnVuY3Rpb24gZGVsRW1iZWRQcmVzZXQoKXsKICBpZihkcmFmdC5lbWJlZHMubGVuZ3RoIDw9IDEpIHJldHVybiBzaG93VG9hc3QoIkPhuqduIGdp4buvIMOtdCBuaOG6pXQgMSBt4bqrdSBFbWJlZC4iKTsKICBkcmFmdC5lbWJlZHMgPSBkcmFmdC5lbWJlZHMuZmlsdGVyKGU9PmUuaWQhPT1hY3RpdmVFbWJlZElkKTsKICBhY3RpdmVFbWJlZElkID0gZHJhZnQuZW1iZWRzWzBdLmlkOwogIHNldERpcnR5KHRydWUpOwogIHJlbmRlclZpZXcoKTsKfQpmdW5jdGlvbiBjb3B5SnNvbk9iaihvYmopewogIG5hdmlnYXRvci5jbGlwYm9hcmQud3JpdGVUZXh0KEpTT04uc3RyaW5naWZ5KG9iaiwgbnVsbCwgMikpCiAgICAudGhlbigoKT0+c2hvd1RvYXN0KCLEkMOjIGNvcHkgSlNPTiBFbWJlZC4iKSkKICAgIC5jYXRjaCgoKT0+c2hvd1RvYXN0KCJLaMO0bmcgY29weSDEkcaw4bujYyBKU09OLiIpKTsKfQoKY29uc3QgQUNUSU9OX01PRFVMRSA9IHsKICB3ZWxjb21lX3Rlc3Q6ICJ3ZWxjb21lIiwgZ29vZGJ5ZV90ZXN0OiAid2VsY29tZSIsIHRpY2tldF9wYW5lbDogInRpY2tldCIsIHN0aWNreV9zZW5kOiAic3RpY2t5IiwKICB2b2ljZW1hc3Rlcl9jcmVhdGU6ICJ2b2ljZW1hc3RlciIsIHZvaWNlbWFzdGVyX2ludGVyZmFjZTogInZvaWNlbWFzdGVyIiwKICBob25leXBvdF9wYW5lbDogImhvbmV5cG90Iiwgcm9sZXNfcGFuZWw6ICJyb2xlcyIsIGNvdW50aW5nX2d1aWRlOiAiY291bnRpbmciLAogIHdvcmRjaGFpbl9ndWlkZTogIndvcmRjaGFpbiIsIHBhcnRuZXJfc2VuZDogInBhcnRuZXIiLCBnbG9iYWxjaGF0X2FwcGx5OiAiZ2xvYmFsY2hhdCIsCiAgYW5ub3VuY2Vfc2VuZDogImFubm91bmNlIgp9OwpmdW5jdGlvbiBhY3Rpb25CdG4oYWN0aW9uLCBsYWJlbCwgbW9kSWQsIHByaW1hcnk9dHJ1ZSl7CiAgY29uc3Qgb2ZmID0gZHJhZnQuZW5hYmxlZCAmJiBkcmFmdC5lbmFibGVkW21vZElkXSA9PT0gZmFsc2U7CiAgY29uc3QgY2xzID0gcHJpbWFyeSA/ICJidG4gYnRuLXByaW1hcnkiIDogImJ0biI7CiAgY29uc3Qgc3R5ID0gb2ZmID8gJyBzdHlsZT0ib3BhY2l0eTowLjQ1O2N1cnNvcjpub3QtYWxsb3dlZCIgdGl0bGU9IlTDrW5oIG7Eg25nIMSRYW5nIHThuq90IOKAlCBow6N5IGLhuq10IGPDtG5nIHThuq9jIHRyxrDhu5tjIicgOiAiIjsKICByZXR1cm4gYDxidXR0b24gY2xhc3M9IiR7Y2xzfSIke29mZj8iIGRpc2FibGVkIjoiIn0ke3N0eX0gb25jbGljaz0icnVuU2V0dXBBY3Rpb24oJyR7YWN0aW9ufScpIj4ke2xhYmVsfTwvYnV0dG9uPmA7Cn0KZnVuY3Rpb24gb2ZmSGludChtb2RJZCl7CiAgcmV0dXJuIChkcmFmdC5lbmFibGVkICYmIGRyYWZ0LmVuYWJsZWRbbW9kSWRdID09PSBmYWxzZSkKICAgID8gYDxzcGFuIHN0eWxlPSJjb2xvcjp2YXIoLS1tdXRlZCk7Zm9udC1zaXplOjEyLjVweDthbGlnbi1zZWxmOmNlbnRlciI+xJBhbmcgdOG6r3Qg4oCUIGLhuq10IGPDtG5nIHThuq9jIHBow61hIHRyw6puIMSR4buDIGfhu61pIHbDoG8ga8OqbmguPC9zcGFuPmAgOiAiIjsKfQphc3luYyBmdW5jdGlvbiBydW5TZXR1cEFjdGlvbihhY3Rpb24sIGV4dHJhPXt9KXsKICBjb25zdCBnaWQgPSBzdG9yZS5ndWlsZElkOwogIGlmKCFnaWQpIHJldHVybiBzaG93VG9hc3QoIkNoxrBhIGNo4buNbiBtw6F5IGNo4bunLiIpOwogIGNvbnN0IG1vZElkID0gQUNUSU9OX01PRFVMRVthY3Rpb25dOwogIGlmKG1vZElkICYmIGRyYWZ0LmVuYWJsZWQgJiYgZHJhZnQuZW5hYmxlZFttb2RJZF0gPT09IGZhbHNlKXsKICAgIHJldHVybiBzaG93VG9hc3QoIlTDrW5oIG7Eg25nIG7DoHkgxJFhbmcgdOG6r3QuIEjDo3kgYuG6rXQgY8O0bmcgdOG6r2MgdHLGsOG7m2Mga2hpIGfhu61pIHbDoG8ga8OqbmguIik7CiAgfQogIHNob3dUb2FzdCgixJBhbmcgZ+G7rWkgecOqdSBj4bqndSB04bubaSBEaXNjb3JkLi4uIik7CiAgdHJ5IHsKICAgIGNvbnN0IHIgPSBhd2FpdCBmZXRjaChhcGlVcmwoYC9zZXR1cC9hcGkvZ3VpbGQvJHtlbmNvZGVVUklDb21wb25lbnQoZ2lkKX0vYWN0aW9uYCksIHsKICAgICAgY3JlZGVudGlhbHM6ICJpbmNsdWRlIiwgbWV0aG9kOiAiUE9TVCIsIGhlYWRlcnM6IHsiQ29udGVudC1UeXBlIjogImFwcGxpY2F0aW9uL2pzb24ifSwgYm9keTogSlNPTi5zdHJpbmdpZnkoeyBhY3Rpb24sIGNvbmZpZzogZHJhZnQsIC4uLmV4dHJhIH0pCiAgICB9KTsKICAgIGNvbnN0IGQgPSBhd2FpdCByLmpzb24oKTsKICAgIGlmKCFkLm9rKXsgc2hvd1RvYXN0KCJM4buXaTogIiArIChkLmVycm9yIHx8IHIuc3RhdHVzKSk7IHJldHVybjsgfQogICAgc2hvd1RvYXN0KGQubWVzc2FnZSB8fCAixJDDoyB0aOG7sWMgaGnhu4duIHRow6BuaCBjw7RuZyB0csOqbiBEaXNjb3JkLiIpOwogIH0gY2F0Y2goZSl7CiAgICBzaG93VG9hc3QoIktow7RuZyBr4bq/dCBu4buRaSDEkcaw4bujYyB04bubaSBib3QuIik7CiAgfQp9CgpmdW5jdGlvbiB0b2dnbGVNb2R1bGUoaWQsIGNoZWNrZWQpewogIGRyYWZ0LmVuYWJsZWRbaWRdID0gY2hlY2tlZDsKICBzZXREaXJ0eSh0cnVlKTsKICByZW5kZXJTaWRlYmFyKCk7CiAgcmVuZGVyVmlldygpOwp9CmZ1bmN0aW9uIHVwZGF0ZUZpZWxkKHNlY3Rpb24sIGtleSwgdmFsdWUpewogIGRyYWZ0W3NlY3Rpb25dW2tleV0gPSB2YWx1ZTsKICBzZXREaXJ0eSh0cnVlKTsKICBpZihzZWN0aW9uID09PSAiYWZrIikgcmVmcmVzaEFma1ByZXZpZXcoKTsKICBpZihzZWN0aW9uID09PSAid2VsY29tZSIpIHJlZnJlc2hXZWxjb21lUHJldmlldygpOwogIGlmKHNlY3Rpb24gPT09ICJhbm5vdW5jZSIpIHJlZnJlc2hBbm5vdW5jZVByZXZpZXcoKTsKfQpmdW5jdGlvbiB0b2dnbGVDaGlwKHNlY3Rpb24sIGtleSwgdmFsdWUpewogIGNvbnN0IGFyciA9IGRyYWZ0W3NlY3Rpb25dW2tleV0gfHwgKGRyYWZ0W3NlY3Rpb25dW2tleV0gPSBbXSk7CiAgY29uc3QgaSA9IGFyci5pbmRleE9mKHZhbHVlKTsKICBpZihpID09PSAtMSkgYXJyLnB1c2godmFsdWUpOyBlbHNlIGFyci5zcGxpY2UoaSwgMSk7CiAgc2V0RGlydHkodHJ1ZSk7CiAgcmVuZGVyVmlldygpOwp9CmZ1bmN0aW9uIGFkZFJlc3BvbmRlcigpewogIGNvbnN0IHQgPSBkb2N1bWVudC5nZXRFbGVtZW50QnlJZCgiYXJUcmlnZ2VyIikudmFsdWUudHJpbSgpOwogIGNvbnN0IG0gPSBkb2N1bWVudC5nZXRFbGVtZW50QnlJZCgiYXJNYXRjaCIpLnZhbHVlOwogIGNvbnN0IHIgPSBkb2N1bWVudC5nZXRFbGVtZW50QnlJZCgiYXJSZXBseSIpLnZhbHVlLnRyaW0oKTsKICBpZighdCB8fCAhcikgcmV0dXJuIHNob3dUb2FzdCgiVnVpIGzDsm5nIG5o4bqtcCDEkeG7pyB04burIGtow7NhIHbDoCBu4buZaSBkdW5nLiIpOwogIGRyYWZ0LmF1dG9yZXNwb25kZXIucnVsZXMucHVzaCh7dHJpZ2dlcjp0LCBtYXRjaDptLCByZXBseTpyfSk7CiAgc2V0RGlydHkodHJ1ZSk7CiAgcmVuZGVyVmlldygpOwp9CmZ1bmN0aW9uIGRlbFJlc3BvbmRlcihpZHgpewogIGRyYWZ0LmF1dG9yZXNwb25kZXIucnVsZXMuc3BsaWNlKGlkeCwgMSk7CiAgc2V0RGlydHkodHJ1ZSk7CiAgcmVuZGVyVmlldygpOwp9CgpmdW5jdGlvbiByZW5kZXJHdWlsZFBpY2tlcigpewogIGRvY3VtZW50LmdldEVsZW1lbnRCeUlkKCJndWlsZFNlbGVjdCIpLmlubmVySFRNTCA9IEdVSUxEUy5tYXAoZz0+CiAgICBgPG9wdGlvbiB2YWx1ZT0iJHtnLmlkfSIgJHtnLmlkPT09c3RvcmUuZ3VpbGRJZD8ic2VsZWN0ZWQiOiIifT4ke2VzYyhnLm5hbWUpfSAoJHtnLm1lbWJlcnN9KTwvb3B0aW9uPmAKICApLmpvaW4oIiIpOwp9CmZ1bmN0aW9uIHJlbmRlclNpZGViYXIoKXsKICBjb25zdCBncm91cHMgPSBbCiAgICB7IGxhYmVsOiJC4bqjbmcgxJFp4buBdSBraGnhu4NuIiwgaXRlbXM6W3tpZDoib3ZlcnZpZXciLCBuYW1lOiJU4buVbmcgcXVhbiIsIGljb246ImdyaWQifV0gfSwKICAgIHsgbGFiZWw6IkPGoSBi4bqjbiIsIGl0ZW1zOk1PRFVMRVMuZmlsdGVyKG09Pm0uY2F0PT09IkPGoSBi4bqjbiIpIH0sCiAgICB7IGxhYmVsOiJRdeG6o24gdHLhu4siLCBpdGVtczpNT0RVTEVTLmZpbHRlcihtPT5tLmNhdD09PSJRdeG6o24gdHLhu4siKSB9LAogICAgeyBsYWJlbDoiVGnhu4duIMOtY2giLCBpdGVtczpNT0RVTEVTLmZpbHRlcihtPT5tLmNhdD09PSJUaeG7h24gw61jaCIpIH0sCiAgICB7IGxhYmVsOiJD4buZbmcgxJHhu5NuZyIsIGl0ZW1zOk1PRFVMRVMuZmlsdGVyKG09Pm0uY2F0PT09IkPhu5luZyDEkeG7k25nIikgfQogIF07CiAgZG9jdW1lbnQuZ2V0RWxlbWVudEJ5SWQoInNpZGViYXJOYXYiKS5pbm5lckhUTUwgPSBncm91cHMubWFwKGc9PmAKICAgIDxkaXYgY2xhc3M9Im5hdi1ncm91cCI+CiAgICAgIDxkaXYgY2xhc3M9Im5hdi1sYWJlbCI+JHtnLmxhYmVsfTwvZGl2PgogICAgICAke2cuaXRlbXMubWFwKGl0PT57CiAgICAgICAgY29uc3QgaXNPbiA9IChpdC5pZD09PSJvdmVydmlldyIgfHwgaXQuaWQ9PT0iZW1iZWRzdHVkaW8iKSA/IG51bGwgOiAhIWRyYWZ0LmVuYWJsZWRbaXQuaWRdOwogICAgICAgIHJldHVybiBgPGJ1dHRvbiBjbGFzcz0ibmF2LWl0ZW0gJHthY3RpdmVQYWdlPT09aXQuaWQ/ImFjdGl2ZSI6IiJ9IiBvbmNsaWNrPSJuYXZpZ2F0ZSgnJHtpdC5pZH0nKSI+CiAgICAgICAgICA8c3BhbiBjbGFzcz0ibGVmdCI+JHtJQ09OU1tpdC5pY29uXX08c3Bhbj4ke2VzYyhpdC5uYW1lKX08L3NwYW4+PC9zcGFuPgogICAgICAgICAgJHtpc09uPT09bnVsbCA/ICIiIDogYDxzcGFuIGNsYXNzPSJuYXYtZG90ICR7aXNPbj8iIjoib2ZmIn0iPjwvc3Bhbj5gfQogICAgICAgIDwvYnV0dG9uPmA7CiAgICAgIH0pLmpvaW4oIiIpfQogICAgPC9kaXY+CiAgYCkuam9pbigiIik7Cn0KZnVuY3Rpb24gcmVuZGVyQnJlYWRjcnVtYigpewogIGNvbnN0IGcgPSBjdXJyZW50R3VpbGQoKTsKICBjb25zdCBsYWJlbCA9IGFjdGl2ZVBhZ2U9PT0ib3ZlcnZpZXciID8gIlThu5VuZyBxdWFuIiA6IChNT0RVTEVTLmZpbmQobT0+bS5pZD09PWFjdGl2ZVBhZ2UpPy5uYW1lIHx8IGFjdGl2ZVBhZ2UpOwogIGRvY3VtZW50LmdldEVsZW1lbnRCeUlkKCJicmVhZGNydW1iIikuaW5uZXJIVE1MID0gYCR7ZXNjKGcubmFtZSl9IC8gPHN0cm9uZz4ke2VzYyhsYWJlbCl9PC9zdHJvbmc+YDsKfQpmdW5jdGlvbiBzd1Jvdyh0aXRsZSwgZGVzYywgc2VjdGlvbiwga2V5LCBjaGVja2VkKXsKICByZXR1cm4gYDxkaXYgY2xhc3M9InNldHRpbmctcm93Ij4KICAgIDxkaXYgY2xhc3M9InNldHRpbmctaW5mbyI+PGRpdiBjbGFzcz0ic2V0dGluZy10aXRsZSI+JHt0aXRsZX08L2Rpdj48ZGl2IGNsYXNzPSJzZXR0aW5nLWRlc2MiPiR7ZGVzY308L2Rpdj48L2Rpdj4KICAgIDxkaXYgY2xhc3M9InNldHRpbmctY3RybCBuYXJyb3ciPjxsYWJlbCBjbGFzcz0ic3dpdGNoIj48aW5wdXQgdHlwZT0iY2hlY2tib3giICR7Y2hlY2tlZD8iY2hlY2tlZCI6IiJ9IG9uY2hhbmdlPSJ1cGRhdGVGaWVsZCgnJHtzZWN0aW9ufScsJyR7a2V5fScsdGhpcy5jaGVja2VkKSI+PHNwYW4gY2xhc3M9InNsaWRlciI+PC9zcGFuPjwvbGFiZWw+PC9kaXY+CiAgPC9kaXY+YDsKfQpmdW5jdGlvbiBzZWxlY3RPcHRpb25zKGFyciwgc2VsZWN0ZWQpewogIHJldHVybiBhcnIubWFwKHY9PmA8b3B0aW9uIHZhbHVlPSIke2VzYyh2KX0iICR7dj09PXNlbGVjdGVkPyJzZWxlY3RlZCI6IiJ9PiR7ZXNjKHYpfTwvb3B0aW9uPmApLmpvaW4oIiIpOwp9CmZ1bmN0aW9uIGNoaXBzSHRtbChzZWN0aW9uLCBrZXksIGFsbEl0ZW1zKXsKICBjb25zdCBjdXIgPSBkcmFmdFtzZWN0aW9uXVtrZXldIHx8IFtdOwogIHJldHVybiBgPGRpdiBjbGFzcz0iY2hpcHMiPiR7YWxsSXRlbXMubWFwKGl0ZW09PgogICAgYDxidXR0b24gdHlwZT0iYnV0dG9uIiBjbGFzcz0iY2hpcCAke2N1ci5pbmNsdWRlcyhpdGVtKT8ic2VsZWN0ZWQiOiIifSIgb25jbGljaz0idG9nZ2xlQ2hpcCgnJHtzZWN0aW9ufScsJyR7a2V5fScsJyR7ZXNjKGl0ZW0pfScpIj4ke2VzYyhpdGVtKX08L2J1dHRvbj5gCiAgKS5qb2luKCIiKX08L2Rpdj5gOwp9CmZ1bmN0aW9uIG1vZHVsZUhlYWRlcihtb2QpewogIGNvbnN0IG9uID0gISFkcmFmdC5lbmFibGVkW21vZC5pZF07CiAgcmV0dXJuIGA8ZGl2IGNsYXNzPSJwYWdlLWhlYWQiPgogICAgPGRpdj48aDE+JHtlc2MobW9kLm5hbWUpfTwvaDE+PHA+JHtlc2MobW9kLmRlc2MpfTwvcD48L2Rpdj4KICAgICR7bW9kLmlkPT09ImVtYmVkc3R1ZGlvIiA/ICIiIDogYDxkaXYgc3R5bGU9ImRpc3BsYXk6ZmxleDthbGlnbi1pdGVtczpjZW50ZXI7Z2FwOjEwcHgiPgogICAgICA8c3BhbiBjbGFzcz0ic3RhdGUtdGV4dCAke29uPyJvbiI6IiJ9Ij4ke29uPyLEkGFuZyBi4bqtdCI6IsSQYW5nIHThuq90In08L3NwYW4+CiAgICAgIDxsYWJlbCBjbGFzcz0ic3dpdGNoIj48aW5wdXQgdHlwZT0iY2hlY2tib3giICR7b24/ImNoZWNrZWQiOiIifSBvbmNoYW5nZT0idG9nZ2xlTW9kdWxlKCcke21vZC5pZH0nLHRoaXMuY2hlY2tlZCkiPjxzcGFuIGNsYXNzPSJzbGlkZXIiPjwvc3Bhbj48L2xhYmVsPgogICAgPC9kaXY+YH0KICA8L2Rpdj5gOwp9CmZ1bmN0aW9uIHJlZnJlc2hBZmtQcmV2aWV3KCl7CiAgY29uc3QgbmljayA9IGRvY3VtZW50LmdldEVsZW1lbnRCeUlkKCJhZmtOaWNrUHJldmlldyIpOwogIGNvbnN0IG1zZyA9IGRvY3VtZW50LmdldEVsZW1lbnRCeUlkKCJhZmtNc2dQcmV2aWV3Iik7CiAgaWYoIW5pY2sgfHwgIW1zZykgcmV0dXJuOwogIGNvbnN0IGEgPSBkcmFmdC5hZms7CiAgbmljay50ZXh0Q29udGVudCA9IGEuY2hhbmdlX25pY2tuYW1lID8gYCR7YS5uaWNrbmFtZV9wcmVmaXh9JHthdXRoVXNlcj8udXNlcm5hbWUgfHwgInFueXRoeCJ9YCA6IGAke2F1dGhVc2VyPy51c2VybmFtZSB8fCAicW55dGh4In0gKGdp4buvIG5ndXnDqm4gdMOqbilgOwogIG1zZy50ZXh0Q29udGVudCA9IChhLnJlcGx5X21lc3NhZ2UgfHwgIiIpLnJlcGxhY2VBbGwoInt1c2VyfSIsICJAcW55dGh4IikucmVwbGFjZUFsbCgie3JlYXNvbn0iLCAixJBpIHBoYSB0csOgIikucmVwbGFjZUFsbCgie2R1cmF0aW9ufSIsICIxMiBwaMO6dCB0csaw4bubYyIpOwp9CgpmdW5jdGlvbiByZW5kZXJPdmVydmlldygpewogIGNvbnN0IGcgPSBjdXJyZW50R3VpbGQoKTsKICBjb25zdCBlbmFibGVkQ291bnQgPSBPYmplY3QudmFsdWVzKGRyYWZ0LmVuYWJsZWQpLmZpbHRlcihCb29sZWFuKS5sZW5ndGg7CiAgY29uc3QgY2F0cyA9IFsiVOG6pXQgY+G6oyIsICJDxqEgYuG6o24iLCAiUXXhuqNuIHRy4buLIiwgIlRp4buHbiDDrWNoIiwgIkPhu5luZyDEkeG7k25nIl07CiAgY29uc3QgbGlzdCA9IE1PRFVMRVMuZmlsdGVyKG09PnsKICAgIGlmKG92ZXJ2aWV3Q2F0ICE9PSAiVOG6pXQgY+G6oyIgJiYgbS5jYXQgIT09IG92ZXJ2aWV3Q2F0KSByZXR1cm4gZmFsc2U7CiAgICBpZihvdmVydmlld1NlYXJjaCl7CiAgICAgIGNvbnN0IGhheSA9IChtLm5hbWUgKyAiICIgKyBtLmRlc2MgKyAiICIgKyBtLmNhdCkudG9Mb3dlckNhc2UoKTsKICAgICAgaWYoIWhheS5pbmNsdWRlcyhvdmVydmlld1NlYXJjaC50b0xvd2VyQ2FzZSgpKSkgcmV0dXJuIGZhbHNlOwogICAgfQogICAgcmV0dXJuIHRydWU7CiAgfSk7CiAgcmV0dXJuIGAKICAgIDxkaXYgY2xhc3M9InBhZ2UtaGVhZCI+CiAgICAgIDxkaXY+PGgxPiR7ZXNjKGcubmFtZSl9PC9oMT48cD5RdeG6o24gbMO9IHRvw6BuIGLhu5kgY2jhu6ljIG7Eg25nIHbDoCB0aGnhur90IGzhuq1wIGJvdCBRdcOhbiBUcsOgIGvDqG0gTGl2ZSBQcmV2aWV3IGtp4buDdSBEaXNjb3JkLjwvcD48L2Rpdj4KICAgICAgPGRpdiBzdHlsZT0iZGlzcGxheTpmbGV4O2dhcDo4cHg7ZmxleC13cmFwOndyYXAiPgogICAgICAgIDxidXR0b24gY2xhc3M9ImJ0biIgb25jbGljaz0ibmF2aWdhdGUoJ2VtYmVkc3R1ZGlvJykiPljGsOG7n25nIEVtYmVkPC9idXR0b24+CiAgICAgICAgPGJ1dHRvbiBjbGFzcz0iYnRuIGJ0bi1wcmltYXJ5IiBvbmNsaWNrPSJuYXZpZ2F0ZSgnd2VsY29tZScpIj5DaOG7iW5oIENow6BvIG3hu6tuZyAmIFLhu51pPC9idXR0b24+CiAgICAgIDwvZGl2PgogICAgPC9kaXY+CiAgICA8ZGl2IGNsYXNzPSJzdGF0cy1yb3ciPgogICAgICA8ZGl2IGNsYXNzPSJzdGF0Ij48ZGl2IGNsYXNzPSJzdGF0LWsiPk3DtC3EkXVuIMSRYW5nIGLhuq10PC9kaXY+PGRpdiBjbGFzcz0ic3RhdC12Ij4ke2VuYWJsZWRDb3VudH08c3Bhbj4vICR7TU9EVUxFUy5sZW5ndGh9PC9zcGFuPjwvZGl2PjwvZGl2PgogICAgICA8ZGl2IGNsYXNzPSJzdGF0Ij48ZGl2IGNsYXNzPSJzdGF0LWsiPlRow6BuaCB2acOqbiBtw6F5IGNo4bunPC9kaXY+PGRpdiBjbGFzcz0ic3RhdC12Ij4keyhnLm1lbWJlcnN8fDApLnRvTG9jYWxlU3RyaW5nKCJ2aS1WTiIpfTwvZGl2PjwvZGl2PgogICAgICA8ZGl2IGNsYXNzPSJzdGF0Ij48ZGl2IGNsYXNzPSJzdGF0LWsiPlRp4buBbiB04buRIGhp4buHbiB04bqhaTwvZGl2PjxkaXYgY2xhc3M9InN0YXQtdiI+JHtlc2MoZHJhZnQuZ2VuZXJhbC5wcmVmaXgpfTwvZGl2PjwvZGl2PgogICAgICA8ZGl2IGNsYXNzPSJzdGF0Ij48ZGl2IGNsYXNzPSJzdGF0LWsiPkvDqm5oIHbEg24gYuG6o248L2Rpdj48ZGl2IGNsYXNzPSJzdGF0LXYiPiR7Zy5jaGFubmVscyB8fCBDSEFOTkVMUy5sZW5ndGh9PC9kaXY+PC9kaXY+CiAgICA8L2Rpdj4KICAgIDxkaXYgY2xhc3M9ImZpbHRlci1iYXIiPgogICAgICA8ZGl2IGNsYXNzPSJ0YWJzIj4ke2NhdHMubWFwKGM9PmA8YnV0dG9uIGNsYXNzPSJ0YWIgJHtvdmVydmlld0NhdD09PWM/ImFjdGl2ZSI6IiJ9IiBvbmNsaWNrPSJvdmVydmlld0NhdD0nJHtjfSc7cmVuZGVyVmlldygpIj4ke2N9PC9idXR0b24+YCkuam9pbigiIil9PC9kaXY+CiAgICAgIDxpbnB1dCBjbGFzcz0ic2VhcmNoLWlucHV0IiBwbGFjZWhvbGRlcj0iVMOsbSBtw7QtxJF1bi4uLiIgdmFsdWU9IiR7ZXNjKG92ZXJ2aWV3U2VhcmNoKX0iIG9uaW5wdXQ9Im92ZXJ2aWV3U2VhcmNoPXRoaXMudmFsdWU7cmVuZGVyVmlldygpIj4KICAgIDwvZGl2PgogICAgPGRpdiBjbGFzcz0ibW9kdWxlcy1ncmlkIj4KICAgICAgJHtsaXN0Lm1hcChtPT57CiAgICAgICAgY29uc3Qgb24gPSAhIWRyYWZ0LmVuYWJsZWRbbS5pZF07CiAgICAgICAgcmV0dXJuIGA8ZGl2IGNsYXNzPSJtb2QtY2FyZCI+CiAgICAgICAgICA8ZGl2IGNsYXNzPSJtb2QtdG9wIj4KICAgICAgICAgICAgPGRpdiBzdHlsZT0iZGlzcGxheTpmbGV4O2dhcDoxMXB4O2FsaWduLWl0ZW1zOmZsZXgtc3RhcnQiPgogICAgICAgICAgICAgIDxkaXYgY2xhc3M9Im1vZC1pY29uIj4ke0lDT05TW20uaWNvbl19PC9kaXY+CiAgICAgICAgICAgICAgPGRpdj48aDMgY2xhc3M9Im1vZC10aXRsZSI+JHtlc2MobS5uYW1lKX08L2gzPjxkaXYgY2xhc3M9Im1vZC1jYXQiPiR7ZXNjKG0uY2F0KX08L2Rpdj48L2Rpdj4KICAgICAgICAgICAgPC9kaXY+CiAgICAgICAgICAgICR7bS5pZD09PSJlbWJlZHN0dWRpbyIgPyAiIiA6IGA8bGFiZWwgY2xhc3M9InN3aXRjaCI+PGlucHV0IHR5cGU9ImNoZWNrYm94IiAke29uPyJjaGVja2VkIjoiIn0gb25jaGFuZ2U9InRvZ2dsZU1vZHVsZSgnJHttLmlkfScsdGhpcy5jaGVja2VkKSI+PHNwYW4gY2xhc3M9InNsaWRlciI+PC9zcGFuPjwvbGFiZWw+YH0KICAgICAgICAgIDwvZGl2PgogICAgICAgICAgPHAgY2xhc3M9Im1vZC1kZXNjIj4ke2VzYyhtLmRlc2MpfTwvcD4KICAgICAgICAgIDxkaXYgY2xhc3M9Im1vZC1mb290Ij4KICAgICAgICAgICAgPHNwYW4gY2xhc3M9InN0YXRlLXRleHQgJHtvbj8ib24iOiIifSI+JHttLmlkPT09ImVtYmVkc3R1ZGlvIiA/IGAke2RyYWZ0LmVtYmVkcy5sZW5ndGh9IG3huqt1YCA6IChvbj8ixJBhbmcgaG/huqF0IMSR4buZbmciOiLEkMOjIHThuq90Iil9PC9zcGFuPgogICAgICAgICAgICA8YnV0dG9uIGNsYXNzPSJidG4gYnRuLXNtIiBvbmNsaWNrPSJuYXZpZ2F0ZSgnJHttLmlkfScpIj5D4bqldSBow6xuaDwvYnV0dG9uPgogICAgICAgICAgPC9kaXY+CiAgICAgICAgPC9kaXY+YDsKICAgICAgfSkuam9pbigiIil9CiAgICA8L2Rpdj4KICBgOwp9CgpmdW5jdGlvbiByZW5kZXJNb2R1bGVQYWdlKGlkKXsKICBjb25zdCBtb2QgPSBNT0RVTEVTLmZpbmQobT0+bS5pZD09PWlkKTsKICBjb25zdCBoZWFkID0gbW9kdWxlSGVhZGVyKG1vZCk7CgogIGlmKGlkID09PSAiYWZrIil7CiAgICBjb25zdCBhID0gZHJhZnQuYWZrOwogICAgcmV0dXJuIGhlYWQgKyBgCiAgICAgIDxkaXYgY2xhc3M9InBhbmVsIj4KICAgICAgICA8ZGl2IGNsYXNzPSJwYW5lbC1oZWFkIj48ZGl2PjxoMj5Iw6BuaCB2aSBiaeG7h3QgZGFuaCAmIHRy4bqhbmcgdGjDoWk8L2gyPjxwPlF1eeG6v3QgxJHhu4tuaCBjw6FjaCBib3QgaGnhu4NuIHRo4buLIHTDqm4gdsOgIGfhu6EgdHLhuqFuZyB0aMOhaSBBRksga2hpIHRow6BuaCB2acOqbiBxdWF5IGzhuqFpLjwvcD48L2Rpdj48L2Rpdj4KICAgICAgICA8ZGl2IGNsYXNzPSJwYW5lbC1ib2R5Ij4KICAgICAgICAgICR7c3dSb3coIlThu7EgxJHhu5luZyDEkeG7lWkgYmnhu4d0IGRhbmgiLCAiVGjDqm0gdGnhu4FuIHThu5EgdsOgbyB0w6puIGhp4buDbiB0aOG7iyBraGkgdGjDoG5oIHZpw6puIGLhuq10IEFGSy4iLCAiYWZrIiwgImNoYW5nZV9uaWNrbmFtZSIsIGEuY2hhbmdlX25pY2tuYW1lKX0KICAgICAgICAgIDxkaXYgY2xhc3M9InNldHRpbmctcm93Ij48ZGl2IGNsYXNzPSJzZXR0aW5nLWluZm8iPjxkaXYgY2xhc3M9InNldHRpbmctdGl0bGUiPlRp4buBbiB04buRIGJp4buHdCBkYW5oPC9kaXY+PGRpdiBjbGFzcz0ic2V0dGluZy1kZXNjIj5Ww60gZOG7pTogPHNwYW4gY2xhc3M9ImNvZGUiPltBRktdIDwvc3Bhbj48L2Rpdj48L2Rpdj48ZGl2IGNsYXNzPSJzZXR0aW5nLWN0cmwiPjxpbnB1dCBjbGFzcz0iaW5wdXQiIHZhbHVlPSIke2VzYyhhLm5pY2tuYW1lX3ByZWZpeCl9IiAke2EuY2hhbmdlX25pY2tuYW1lPyIiOiJkaXNhYmxlZCJ9IG9uaW5wdXQ9InVwZGF0ZUZpZWxkKCdhZmsnLCduaWNrbmFtZV9wcmVmaXgnLHRoaXMudmFsdWUpIj48L2Rpdj48L2Rpdj4KICAgICAgICAgICR7c3dSb3coIktow7RpIHBo4bulYyBiaeG7h3QgZGFuaCBjxakiLCAiVOG7sSDEkeG7mW5nIGfhu6EgdGnhu4FuIHThu5Ega2hpIG5nxrDhu51pIGTDuW5nIHF1YXkgbOG6oWkgbmjhuq9uIHRpbi4iLCAiYWZrIiwgInJlc2V0X25pY2tfb25fcmV0dXJuIiwgYS5yZXNldF9uaWNrX29uX3JldHVybil9CiAgICAgICAgICAke3N3Um93KCJU4buxIHThuq90IEFGSyBraGkgbmjhuq9uIHRpbiIsICJYw7NhIHRy4bqhbmcgdGjDoWkgduG6r25nIG3hurd0IG5nYXkga2hpIHRow6BuaCB2acOqbiBn4butaSB0aW4gbmjhuq9uIG3hu5tpLiIsICJhZmsiLCAiYXV0b19jbGVhciIsIGEuYXV0b19jbGVhcil9CiAgICAgICAgICAke3N3Um93KCJH4butaSBETSBraGkgY8OzIG5nxrDhu51pIG5o4bqvYyDEkeG6v24iLCAiVGjDtG5nIGLDoW8gcmnDqm5nIGNobyBuZ8aw4budaSDEkWFuZyBBRksga8OobSBsacOqbiBr4bq/dCB0aW4gbmjhuq9uLiIsICJhZmsiLCAiZG1fb25fbWVudGlvbiIsIGEuZG1fb25fbWVudGlvbil9CiAgICAgICAgPC9kaXY+CiAgICAgIDwvZGl2PgogICAgICA8ZGl2IGNsYXNzPSJwYW5lbCI+CiAgICAgICAgPGRpdiBjbGFzcz0icGFuZWwtaGVhZCI+PGRpdj48aDI+VGluIG5o4bqvbiBwaOG6o24gaOG7k2kgdOG7sSDEkeG7mW5nPC9oMj48L2Rpdj48L2Rpdj4KICAgICAgICA8ZGl2IGNsYXNzPSJwYW5lbC1ib2R5Ij4KICAgICAgICAgIDxkaXYgY2xhc3M9ImZpZWxkIj48bGFiZWw+TeG6q3UgdGluIG5o4bqvbjwvbGFiZWw+PHRleHRhcmVhIGNsYXNzPSJ0ZXh0YXJlYSIgb25pbnB1dD0idXBkYXRlRmllbGQoJ2FmaycsJ3JlcGx5X21lc3NhZ2UnLHRoaXMudmFsdWUpIj4ke2VzYyhhLnJlcGx5X21lc3NhZ2UpfTwvdGV4dGFyZWE+PGRpdiBjbGFzcz0iaGludCI+Qmnhur9uOiA8c3BhbiBjbGFzcz0iY29kZSI+e3VzZXJ9PC9zcGFuPiA8c3BhbiBjbGFzcz0iY29kZSI+e3JlYXNvbn08L3NwYW4+IDxzcGFuIGNsYXNzPSJjb2RlIj57ZHVyYXRpb259PC9zcGFuPjwvZGl2PjwvZGl2PgogICAgICAgICAgPGRpdiBjbGFzcz0iZGMtcHJldmlldyI+PGRpdiBjbGFzcz0iZGMtbXNnIj48ZGl2IGNsYXNzPSJkYy1hdiI+UVQ8L2Rpdj48ZGl2PjxkaXYgY2xhc3M9ImRjLW1ldGEiPjxzcGFuIGNsYXNzPSJkYy1hdXRob3IiPlF1w6FuIFRyw6A8L3NwYW4+PHNwYW4gY2xhc3M9ImRjLXRhZyI+QVBQPC9zcGFuPjxzcGFuIGNsYXNzPSJkYy10aW1lIj5Iw7RtIG5heSBsw7pjIDEyOjA0PC9zcGFuPjwvZGl2PjxkaXYgY2xhc3M9ImRjLWJvZHkiIGlkPSJhZmtNc2dQcmV2aWV3Ij48L2Rpdj48L2Rpdj48L2Rpdj48ZGl2IGNsYXNzPSJkYy1uaWNrIj5CaeG7h3QgZGFuaDogPHN0cm9uZyBpZD0iYWZrTmlja1ByZXZpZXciPjwvc3Ryb25nPjwvZGl2PjwvZGl2PgogICAgICAgIDwvZGl2PgogICAgICA8L2Rpdj4KICAgICAgPGRpdiBjbGFzcz0icGFuZWwiPjxkaXYgY2xhc3M9InBhbmVsLWhlYWQiPjxkaXY+PGgyPkvDqm5oIGLhu48gcXVhICYgcXV54buBbiBz4butIGThu6VuZzwvaDI+PC9kaXY+PC9kaXY+PGRpdiBjbGFzcz0icGFuZWwtYm9keSI+CiAgICAgICAgPGRpdiBjbGFzcz0iZmllbGQiPjxsYWJlbD5Lw6puaCBi4buPIHF1YTwvbGFiZWw+JHtjaGlwc0h0bWwoImFmayIsImlnbm9yZWRfY2hhbm5lbHMiLENIQU5ORUxTKX08L2Rpdj4KICAgICAgICA8ZGl2IGNsYXNzPSJmaWVsZCI+PGxhYmVsPlZhaSB0csOyIMSRxrDhu6NjIHBow6lwIMSR4bq3dCBBRks8L2xhYmVsPiR7Y2hpcHNIdG1sKCJhZmsiLCJhbGxvd2VkX3JvbGVzIixST0xFUyl9PC9kaXY+CiAgICAgIDwvZGl2PjwvZGl2PmA7CiAgfQoKICBpZihpZCA9PT0gImdlbmVyYWwiKXsKICAgIGNvbnN0IGcgPSBkcmFmdC5nZW5lcmFsOwogICAgcmV0dXJuIGhlYWQgKyBgCiAgICAgIDxkaXYgY2xhc3M9InBhbmVsIj48ZGl2IGNsYXNzPSJwYW5lbC1oZWFkIj48ZGl2PjxoMj5D4bqldSBow6xuaCBj4buRdCBsw7VpPC9oMj48L2Rpdj48L2Rpdj48ZGl2IGNsYXNzPSJwYW5lbC1ib2R5Ij4KICAgICAgICA8ZGl2IGNsYXNzPSJncmlkLTIiPgogICAgICAgICAgPGRpdiBjbGFzcz0iZmllbGQiPjxsYWJlbD5UaeG7gW4gdOG7kSBs4buHbmggKFByZWZpeCk8L2xhYmVsPjxpbnB1dCBjbGFzcz0iaW5wdXQiIHZhbHVlPSIke2VzYyhnLnByZWZpeCl9IiBvbmlucHV0PSJ1cGRhdGVGaWVsZCgnZ2VuZXJhbCcsJ3ByZWZpeCcsdGhpcy52YWx1ZSkiPjwvZGl2PgogICAgICAgICAgPGRpdiBjbGFzcz0iZmllbGQiPjxsYWJlbD5OZ8O0biBuZ+G7ryBwaOG6o24gaOG7k2k8L2xhYmVsPjxzZWxlY3QgY2xhc3M9InNlbGVjdCIgb25jaGFuZ2U9InVwZGF0ZUZpZWxkKCdnZW5lcmFsJywnbGFuZ3VhZ2UnLHRoaXMudmFsdWUpIj48b3B0aW9uIHZhbHVlPSJ2aSIgJHtnLmxhbmd1YWdlPT09InZpIj8ic2VsZWN0ZWQiOiIifT5UaeG6v25nIFZp4buHdDwvb3B0aW9uPjxvcHRpb24gdmFsdWU9ImVuIiAke2cubGFuZ3VhZ2U9PT0iZW4iPyJzZWxlY3RlZCI6IiJ9PkVuZ2xpc2g8L29wdGlvbj48L3NlbGVjdD48L2Rpdj4KICAgICAgICA8L2Rpdj4KICAgICAgICAke3N3Um93KCJU4buxIHjDs2EgdGluIG5o4bqvbiBs4buHbmgiLCAiWMOzYSBjw6J1IGzhu4duaCBuZ8aw4budaSBkw7luZyB24burYSBnw7Ugc2F1IGtoaSBib3QgdGjhu7FjIHRoaSB4b25nLiIsICJnZW5lcmFsIiwgImRlbGV0ZV9jb21tYW5kIiwgZy5kZWxldGVfY29tbWFuZCl9CiAgICAgICAgPGRpdiBjbGFzcz0iZmllbGQiIHN0eWxlPSJtYXJnaW4tdG9wOjE0cHgiPjxsYWJlbD5Lw6puaCBraMO0bmcgY+G6p24gdGnhu4FuIHThu5E8L2xhYmVsPiR7Y2hpcHNIdG1sKCJnZW5lcmFsIiwibm9wcmVmaXhfY2hhbm5lbHMiLENIQU5ORUxTKX08L2Rpdj4KICAgICAgICA8ZGl2IGNsYXNzPSJmaWVsZCI+PGxhYmVsPlZhaSB0csOyIHF14bqjbiB0cuG7iyBib3Q8L2xhYmVsPiR7Y2hpcHNIdG1sKCJnZW5lcmFsIiwiYWRtaW5fcm9sZXMiLFJPTEVTKX08L2Rpdj4KICAgICAgPC9kaXY+PC9kaXY+YDsKICB9CgogIGlmKGlkID09PSAid2VsY29tZSIpewogICAgY29uc3QgdyA9IGRyYWZ0LndlbGNvbWU7CiAgICBjb25zdCBpc1cgPSB3ZWxjb21lVGFiID09PSAid2VsY29tZSI7CiAgICBjb25zdCBlbSA9IGlzVyA/IHcud2VsY29tZV9lbWJlZCA6IHcuZ29vZGJ5ZV9lbWJlZDsKICAgIGNvbnN0IG1zZ0tleSA9IGlzVyA/ICJ3ZWxjb21lX21lc3NhZ2UiIDogImxlYXZlX21lc3NhZ2UiOwogICAgY29uc3QgY2hLZXkgPSBpc1cgPyAid2VsY29tZV9jaGFubmVsIiA6ICJsZWF2ZV9jaGFubmVsIjsKICAgIGNvbnN0IHRhSWQgPSBpc1cgPyAid2NfbXNnX3RhIiA6ICJnYl9tc2dfdGEiOwogICAgcmV0dXJuIGhlYWQgKyBgCiAgICAgIDxkaXYgY2xhc3M9InN1YnRhYnMiPgogICAgICAgIDxidXR0b24gY2xhc3M9InN1YnRhYiAke2lzVz8iYWN0aXZlIjoiIn0iIG9uY2xpY2s9IndlbGNvbWVUYWI9J3dlbGNvbWUnO3JlbmRlclZpZXcoKSI+Q2jDoG8gbeG7q25nIChXZWxjb21lKTwvYnV0dG9uPgogICAgICAgIDxidXR0b24gY2xhc3M9InN1YnRhYiAkeyFpc1c/ImFjdGl2ZSI6IiJ9IiBvbmNsaWNrPSJ3ZWxjb21lVGFiPSdmYXJld2VsbCc7cmVuZGVyVmlldygpIj5U4bqhbSBiaeG7h3QgKEZhcmV3ZWxsKTwvYnV0dG9uPgogICAgICA8L2Rpdj4KICAgICAgPGRpdiBjbGFzcz0ic3BsaXQtZWRpdG9yIj4KICAgICAgICA8ZGl2PgogICAgICAgICAgPGRpdiBjbGFzcz0icGFuZWwiPgogICAgICAgICAgICA8ZGl2IGNsYXNzPSJwYW5lbC1oZWFkIj48ZGl2PjxoMj4ke2lzVz8iQ+G6pXUgaMOsbmggQ2jDoG8gbeG7q25nIjoiQ+G6pXUgaMOsbmggVOG6oW0gYmnhu4d0In08L2gyPjxwPkNo4buNbiBrw6puaCB2w6Agc2/huqFuIG7hu5lpIGR1bmcgY8OzIHh14buRbmcgZMOybmcsIGfhuqFjaCBjaMOibiwgYmnhur9uIHThu7EgxJHhu5luZy48L3A+PC9kaXY+PC9kaXY+CiAgICAgICAgICAgIDxkaXYgY2xhc3M9InBhbmVsLWJvZHkiPgogICAgICAgICAgICAgIDxkaXYgY2xhc3M9ImdyaWQtMiI+CiAgICAgICAgICAgICAgICA8ZGl2IGNsYXNzPSJmaWVsZCI+PGxhYmVsPiR7aXNXPyJLw6puaCBjaMOgbyBt4burbmciOiJLw6puaCB0aMO0bmcgYsOhbyBy4budaSJ9PC9sYWJlbD48c2VsZWN0IGNsYXNzPSJzZWxlY3QiIG9uY2hhbmdlPSJ1cGRhdGVGaWVsZCgnd2VsY29tZScsJyR7Y2hLZXl9Jyx0aGlzLnZhbHVlKSI+JHtzZWxlY3RPcHRpb25zKENIQU5ORUxTLHdbY2hLZXldKX08L3NlbGVjdD48L2Rpdj4KICAgICAgICAgICAgICAgICR7aXNXID8gYDxkaXYgY2xhc3M9ImZpZWxkIj48bGFiZWw+VmFpIHRyw7IgdOG7sSDEkeG7mW5nIGPhuqVwPC9sYWJlbD48c2VsZWN0IGNsYXNzPSJzZWxlY3QiIG9uY2hhbmdlPSJ1cGRhdGVGaWVsZCgnd2VsY29tZScsJ2F1dG9yb2xlJyx0aGlzLnZhbHVlKSI+JHtzZWxlY3RPcHRpb25zKFsiS2jDtG5nIGPhuqVwIiwuLi5ST0xFU10sdy5hdXRvcm9sZSl9PC9zZWxlY3Q+PC9kaXY+YCA6IGA8ZGl2IGNsYXNzPSJmaWVsZCI+PGxhYmVsPlhlbSBuaGFuaCBiaeG6v248L2xhYmVsPjxkaXYgY2xhc3M9ImhpbnQiIHN0eWxlPSJtYXJnaW4tdG9wOjhweCI+RMO5bmcgPHNwYW4gY2xhc3M9ImNvZGUiPnt1c2VybmFtZX08L3NwYW4+LCA8c3BhbiBjbGFzcz0iY29kZSI+e3NlcnZlcn08L3NwYW4+LCA8c3BhbiBjbGFzcz0iY29kZSI+e21lbWJlcmNvdW50fTwvc3Bhbj48L2Rpdj48L2Rpdj5gfQogICAgICAgICAgICAgIDwvZGl2PgogICAgICAgICAgICAgIDxkaXYgY2xhc3M9ImZpZWxkIj4KICAgICAgICAgICAgICAgIDxsYWJlbD4ke2lzVz8iTuG7mWkgZHVuZyBjaMOgbyBt4burbmciOiJO4buZaSBkdW5nIGtoaSBy4budaSJ9PC9sYWJlbD4KICAgICAgICAgICAgICAgIDxkaXYgY2xhc3M9Im1kLWJveCI+CiAgICAgICAgICAgICAgICAgICR7bWRUb29sYmFyKHRhSWQsIHRydWUpfQogICAgICAgICAgICAgICAgICA8dGV4dGFyZWEgaWQ9IiR7dGFJZH0iIGNsYXNzPSJ0ZXh0YXJlYSIgb25pbnB1dD0idXBkYXRlRmllbGQoJ3dlbGNvbWUnLCcke21zZ0tleX0nLHRoaXMudmFsdWUpIj4ke2VzYyh3W21zZ0tleV18fCIiKX08L3RleHRhcmVhPgogICAgICAgICAgICAgICAgPC9kaXY+CiAgICAgICAgICAgICAgPC9kaXY+CiAgICAgICAgICAgICAgJHtpc1cgPyBzd1JvdygiR+G7rWkgbOG7nWkgY2jDoG8gcmnDqm5nIHF1YSBETSIsICJH4butaSB0aMOqbSBt4buZdCBi4bqjbiBzYW8gdGluIG5o4bqvbiBjaMOgbyBt4burbmcgdsOgbyBo4buZcCB0aMawIHJpw6puZyBj4bunYSB0aMOgbmggdmnDqm4gbeG7m2kuIiwgIndlbGNvbWUiLCAic2VuZF9kbSIsIHcuc2VuZF9kbSkgOiAiIn0KICAgICAgICAgICAgPC9kaXY+CiAgICAgICAgICA8L2Rpdj4KCiAgICAgICAgICA8ZGl2IGNsYXNzPSJwYW5lbCI+CiAgICAgICAgICAgIDxkaXYgY2xhc3M9InBhbmVsLWhlYWQiPgogICAgICAgICAgICAgIDxkaXY+PGgyPkN1c3RvbSBFbWJlZDwvaDI+PHA+QuG6rXQgxJHhu4MgxJHDs25nIG7hu5lpIGR1bmcgdHLDqm4gdsOgbyB0aOG6uyBFbWJlZCBtw6B1IHTDuXkgY2jhu4luaCBraeG7g3UgRGlzY29yZC48L3A+PC9kaXY+CiAgICAgICAgICAgICAgPGxhYmVsIGNsYXNzPSJzd2l0Y2giPjxpbnB1dCB0eXBlPSJjaGVja2JveCIgJHtlbS5lbmFibGVkPyJjaGVja2VkIjoiIn0gb25jaGFuZ2U9InVwZGF0ZVdlbGNvbWVFbWJlZCgnZW5hYmxlZCcsdGhpcy5jaGVja2VkKSI+PHNwYW4gY2xhc3M9InNsaWRlciI+PC9zcGFuPjwvbGFiZWw+CiAgICAgICAgICAgIDwvZGl2PgogICAgICAgICAgICA8ZGl2IGNsYXNzPSJwYW5lbC1ib2R5IiBzdHlsZT0iJHtlbS5lbmFibGVkPyIiOiJvcGFjaXR5Oi41O3BvaW50ZXItZXZlbnRzOm5vbmUifSI+CiAgICAgICAgICAgICAgPGRpdiBjbGFzcz0iZ3JpZC0yIj4KICAgICAgICAgICAgICAgIDxkaXYgY2xhc3M9ImZpZWxkIj48bGFiZWw+TcOgdSB2aeG7gW48L2xhYmVsPjxkaXYgY2xhc3M9ImNvbG9yLXdyYXAiPjxpbnB1dCB0eXBlPSJjb2xvciIgdmFsdWU9IiR7L14jWzAtOWEtZkEtRl17Nn0kLy50ZXN0KGVtLmNvbG9yfHwiIik/ZW0uY29sb3I6IiM2ZTllODIifSIgb25pbnB1dD0idXBkYXRlV2VsY29tZUVtYmVkKCdjb2xvcicsdGhpcy52YWx1ZSk7dGhpcy5uZXh0RWxlbWVudFNpYmxpbmcudmFsdWU9dGhpcy52YWx1ZSI+PGlucHV0IGNsYXNzPSJpbnB1dCIgdmFsdWU9IiR7ZXNjKGVtLmNvbG9yfHwiIzZlOWU4MiIpfSIgb25pbnB1dD0idXBkYXRlV2VsY29tZUVtYmVkKCdjb2xvcicsdGhpcy52YWx1ZSkiPjwvZGl2PjwvZGl2PgogICAgICAgICAgICAgICAgPGRpdiBjbGFzcz0iZmllbGQiPjxsYWJlbD5Uw6FjIGdp4bqjIChBdXRob3IpPC9sYWJlbD48aW5wdXQgY2xhc3M9ImlucHV0IiB2YWx1ZT0iJHtlc2MoZW0uYXV0aG9yfHwiIil9IiBwbGFjZWhvbGRlcj0iUXXDoW4gVHLDoCIgb25pbnB1dD0idXBkYXRlV2VsY29tZUVtYmVkKCdhdXRob3InLHRoaXMudmFsdWUpIj48L2Rpdj4KICAgICAgICAgICAgICA8L2Rpdj4KICAgICAgICAgICAgICA8ZGl2IGNsYXNzPSJmaWVsZCI+PGxhYmVsPlRpw6p1IMSR4buBIEVtYmVkPC9sYWJlbD48aW5wdXQgY2xhc3M9ImlucHV0IiB2YWx1ZT0iJHtlc2MoZW0udGl0bGV8fCIiKX0iIHBsYWNlaG9sZGVyPSJDaMOgbyBt4burbmcgxJHhur9uIHbhu5tpIHtzZXJ2ZXJ9IiBvbmlucHV0PSJ1cGRhdGVXZWxjb21lRW1iZWQoJ3RpdGxlJyx0aGlzLnZhbHVlKSI+PC9kaXY+CiAgICAgICAgICAgICAgPGRpdiBjbGFzcz0iZ3JpZC0yIj4KICAgICAgICAgICAgICAgIDxkaXYgY2xhc3M9ImZpZWxkIj48bGFiZWw+VVJMIFRodW1ibmFpbDwvbGFiZWw+PGlucHV0IGNsYXNzPSJpbnB1dCIgdmFsdWU9IiR7ZXNjKGVtLnRodW1ibmFpbHx8IiIpfSIgcGxhY2Vob2xkZXI9Imh0dHBzOi8vLi4uIiBvbmlucHV0PSJ1cGRhdGVXZWxjb21lRW1iZWQoJ3RodW1ibmFpbCcsdGhpcy52YWx1ZSkiPjwvZGl2PgogICAgICAgICAgICAgICAgPGRpdiBjbGFzcz0iZmllbGQiPjxsYWJlbD5VUkwgQmFubmVyIC8gSW1hZ2U8L2xhYmVsPjxpbnB1dCBjbGFzcz0iaW5wdXQiIHZhbHVlPSIke2VzYyhlbS5pbWFnZXx8IiIpfSIgcGxhY2Vob2xkZXI9Imh0dHBzOi8vLi4uIiBvbmlucHV0PSJ1cGRhdGVXZWxjb21lRW1iZWQoJ2ltYWdlJyx0aGlzLnZhbHVlKSI+PC9kaXY+CiAgICAgICAgICAgICAgPC9kaXY+CiAgICAgICAgICAgICAgPGRpdiBjbGFzcz0iZ3JpZC0yIj4KICAgICAgICAgICAgICAgIDxkaXYgY2xhc3M9ImZpZWxkIj48bGFiZWw+Q2jDom4gdHJhbmcgKEZvb3Rlcik8L2xhYmVsPjxpbnB1dCBjbGFzcz0iaW5wdXQiIHZhbHVlPSIke2VzYyhlbS5mb290ZXJ8fCIiKX0iIHBsYWNlaG9sZGVyPSJUaMOgbmggdmnDqm4gI3ttZW1iZXJjb3VudH0iIG9uaW5wdXQ9InVwZGF0ZVdlbGNvbWVFbWJlZCgnZm9vdGVyJyx0aGlzLnZhbHVlKSI+PC9kaXY+CiAgICAgICAgICAgICAgICA8ZGl2IGNsYXNzPSJmaWVsZCIgc3R5bGU9ImRpc3BsYXk6ZmxleDthbGlnbi1pdGVtczpmbGV4LWVuZDtwYWRkaW5nLWJvdHRvbTo2cHgiPjxsYWJlbCBzdHlsZT0iZ2FwOjhweDtjdXJzb3I6cG9pbnRlcjttYXJnaW46MCI+PGlucHV0IHR5cGU9ImNoZWNrYm94IiAke2VtLnRpbWVzdGFtcD8iY2hlY2tlZCI6IiJ9IG9uY2hhbmdlPSJ1cGRhdGVXZWxjb21lRW1iZWQoJ3RpbWVzdGFtcCcsdGhpcy5jaGVja2VkKSI+IEhp4buHbiB0aOG7nWkgZ2lhbjwvbGFiZWw+PC9kaXY+CiAgICAgICAgICAgICAgPC9kaXY+CiAgICAgICAgICAgICAgPGRpdiBzdHlsZT0ibWFyZ2luLXRvcDoxMnB4O3BhZGRpbmctdG9wOjEycHg7Ym9yZGVyLXRvcDoxcHggc29saWQgdmFyKC0tYm9yZGVyKTtkaXNwbGF5OmZsZXg7Z2FwOjEwcHg7ZmxleC13cmFwOndyYXAiPgogICAgICAgICAgICAgICAgJHtpc1cgPyBhY3Rpb25CdG4oJ3dlbGNvbWVfdGVzdCcsJ0fhu61pIHRpbiBjaMOgbyBt4burbmcgdGjhu60nLCd3ZWxjb21lJykgOiBhY3Rpb25CdG4oJ2dvb2RieWVfdGVzdCcsJ0fhu61pIHRpbiB04bqhbSBiaeG7h3QgdGjhu60nLCd3ZWxjb21lJyl9JHtvZmZIaW50KCd3ZWxjb21lJyl9CiAgICAgICAgICAgICAgPC9kaXY+CiAgICAgICAgICAgIDwvZGl2PgogICAgICAgICAgPC9kaXY+CiAgICAgICAgPC9kaXY+CiAgICAgICAgPGRpdiBjbGFzcz0icHJldmlldy1zdGlja3kiIGlkPSJ3ZWxjb21lTGl2ZVByZXZpZXciPiR7YnVpbGREaXNjb3JkUHJldmlldyhnZXRXZWxjb21lUHJldmlld09wdHMoKSl9PC9kaXY+CiAgICAgIDwvZGl2PmA7CiAgfQoKICBpZihpZCA9PT0gImFubm91bmNlIil7CiAgICBjb25zdCBhID0gZHJhZnQuYW5ub3VuY2U7CiAgICByZXR1cm4gaGVhZCArIGAKICAgICAgPGRpdiBjbGFzcz0ic3BsaXQtZWRpdG9yIj4KICAgICAgICA8ZGl2IGNsYXNzPSJwYW5lbCI+PGRpdiBjbGFzcz0icGFuZWwtYm9keSI+CiAgICAgICAgICA8ZGl2IGNsYXNzPSJncmlkLTIiPgogICAgICAgICAgICA8ZGl2IGNsYXNzPSJmaWVsZCI+PGxhYmVsPkvDqm5oIGfhu61pIHRow7RuZyBiw6FvPC9sYWJlbD48c2VsZWN0IGNsYXNzPSJzZWxlY3QiIG9uY2hhbmdlPSJ1cGRhdGVGaWVsZCgnYW5ub3VuY2UnLCdjaGFubmVsJyx0aGlzLnZhbHVlKSI+JHtzZWxlY3RPcHRpb25zKENIQU5ORUxTLGEuY2hhbm5lbCl9PC9zZWxlY3Q+PC9kaXY+CiAgICAgICAgICAgIDxkaXYgY2xhc3M9ImZpZWxkIj48bGFiZWw+TcOgdSB2aeG7gW4gRW1iZWQ8L2xhYmVsPjxkaXYgY2xhc3M9ImNvbG9yLXdyYXAiPjxpbnB1dCB0eXBlPSJjb2xvciIgdmFsdWU9IiR7L14jWzAtOWEtZkEtRl17Nn0kLy50ZXN0KGEuY29sb3J8fCIiKT9hLmNvbG9yOiIjYzdhNDc0In0iIG9uaW5wdXQ9InVwZGF0ZUZpZWxkKCdhbm5vdW5jZScsJ2NvbG9yJyx0aGlzLnZhbHVlKTt0aGlzLm5leHRFbGVtZW50U2libGluZy52YWx1ZT10aGlzLnZhbHVlIj48aW5wdXQgY2xhc3M9ImlucHV0IiB2YWx1ZT0iJHtlc2MoYS5jb2xvcnx8IiNjN2E0NzQiKX0iIG9uaW5wdXQ9InVwZGF0ZUZpZWxkKCdhbm5vdW5jZScsJ2NvbG9yJyx0aGlzLnZhbHVlKSI+PC9kaXY+PC9kaXY+CiAgICAgICAgICA8L2Rpdj4KICAgICAgICAgIDxkaXYgY2xhc3M9ImdyaWQtMiI+CiAgICAgICAgICAgIDxkaXYgY2xhc3M9ImZpZWxkIj48bGFiZWw+VMOhYyBnaeG6oyAoQXV0aG9yKTwvbGFiZWw+PGlucHV0IGNsYXNzPSJpbnB1dCIgdmFsdWU9IiR7ZXNjKGEuYXV0aG9yfHwiIil9IiBwbGFjZWhvbGRlcj0iUXXDoW4gVHLDoCIgb25pbnB1dD0idXBkYXRlRmllbGQoJ2Fubm91bmNlJywnYXV0aG9yJyx0aGlzLnZhbHVlKSI+PC9kaXY+CiAgICAgICAgICAgIDxkaXYgY2xhc3M9ImZpZWxkIj48bGFiZWw+VGnDqnUgxJHhu4EgRW1iZWQ8L2xhYmVsPjxpbnB1dCBjbGFzcz0iaW5wdXQiIHZhbHVlPSIke2VzYyhhLnRpdGxlfHwiIil9IiBvbmlucHV0PSJ1cGRhdGVGaWVsZCgnYW5ub3VuY2UnLCd0aXRsZScsdGhpcy52YWx1ZSkiPjwvZGl2PgogICAgICAgICAgPC9kaXY+CiAgICAgICAgICA8ZGl2IGNsYXNzPSJmaWVsZCI+CiAgICAgICAgICAgIDxsYWJlbD5O4buZaSBkdW5nIHRow7RuZyBiw6FvPC9sYWJlbD4KICAgICAgICAgICAgPGRpdiBjbGFzcz0ibWQtYm94Ij4KICAgICAgICAgICAgICAke21kVG9vbGJhcigiYW5uX3RhIiwgdHJ1ZSl9CiAgICAgICAgICAgICAgPHRleHRhcmVhIGlkPSJhbm5fdGEiIGNsYXNzPSJ0ZXh0YXJlYSIgcm93cz0iNiIgcGxhY2Vob2xkZXI9Ik5o4bqtcCBu4buZaSBkdW5nIGPhuqduIGfhu61pLi4uIiBvbmlucHV0PSJ1cGRhdGVGaWVsZCgnYW5ub3VuY2UnLCdjb250ZW50Jyx0aGlzLnZhbHVlKSI+JHtlc2MoYS5jb250ZW50fHwiIil9PC90ZXh0YXJlYT4KICAgICAgICAgICAgPC9kaXY+CiAgICAgICAgICA8L2Rpdj4KICAgICAgICAgIDxkaXYgY2xhc3M9ImdyaWQtMiI+CiAgICAgICAgICAgIDxkaXYgY2xhc3M9ImZpZWxkIj48bGFiZWw+VVJMIFRodW1ibmFpbDwvbGFiZWw+PGlucHV0IGNsYXNzPSJpbnB1dCIgdmFsdWU9IiR7ZXNjKGEudGh1bWJuYWlsfHwiIil9IiBwbGFjZWhvbGRlcj0iaHR0cHM6Ly8uLi4iIG9uaW5wdXQ9InVwZGF0ZUZpZWxkKCdhbm5vdW5jZScsJ3RodW1ibmFpbCcsdGhpcy52YWx1ZSkiPjwvZGl2PgogICAgICAgICAgICA8ZGl2IGNsYXNzPSJmaWVsZCI+PGxhYmVsPlVSTCBCYW5uZXIgLyBJbWFnZTwvbGFiZWw+PGlucHV0IGNsYXNzPSJpbnB1dCIgdmFsdWU9IiR7ZXNjKGEuaW1hZ2V8fCIiKX0iIHBsYWNlaG9sZGVyPSJodHRwczovLy4uLiIgb25pbnB1dD0idXBkYXRlRmllbGQoJ2Fubm91bmNlJywnaW1hZ2UnLHRoaXMudmFsdWUpIj48L2Rpdj4KICAgICAgICAgIDwvZGl2PgogICAgICAgICAgPGRpdiBjbGFzcz0iZmllbGQiPjxsYWJlbD5Gb290ZXI8L2xhYmVsPjxpbnB1dCBjbGFzcz0iaW5wdXQiIHZhbHVlPSIke2VzYyhhLmZvb3Rlcnx8IiIpfSIgcGxhY2Vob2xkZXI9IiR7ZXNjKGN1cnJlbnRHdWlsZCgpLm5hbWUpfSDCtyBRdcOhbiBUcsOgIiBvbmlucHV0PSJ1cGRhdGVGaWVsZCgnYW5ub3VuY2UnLCdmb290ZXInLHRoaXMudmFsdWUpIj48L2Rpdj4KICAgICAgICAgIDxkaXYgc3R5bGU9Im1hcmdpbi10b3A6MTZweDtwYWRkaW5nLXRvcDoxNHB4O2JvcmRlci10b3A6MXB4IHNvbGlkIHZhcigtLWJvcmRlcik7ZGlzcGxheTpmbGV4O2dhcDoxMHB4O2ZsZXgtd3JhcDp3cmFwIj4KICAgICAgICAgICAgJHthY3Rpb25CdG4oJ2Fubm91bmNlX3NlbmQnLCdH4butaSB0aMO0bmcgYsOhbyBuZ2F5JywnYW5ub3VuY2UnKX0ke29mZkhpbnQoJ2Fubm91bmNlJyl9CiAgICAgICAgICA8L2Rpdj4KICAgICAgICA8L2Rpdj48L2Rpdj4KICAgICAgICA8ZGl2IGNsYXNzPSJwcmV2aWV3LXN0aWNreSIgaWQ9ImFubm91bmNlTGl2ZVByZXZpZXciPiR7YnVpbGREaXNjb3JkUHJldmlldyh7IGNoYW5uZWw6YS5jaGFubmVsLCBjb250ZW50OiIiLCBlbWJlZEVuYWJsZWQ6dHJ1ZSwgY29sb3I6YS5jb2xvcnx8IiNjN2E0NzQiLCBhdXRob3I6YS5hdXRob3IsIHRpdGxlOmEudGl0bGUsIGRlc2NyaXB0aW9uOmEuY29udGVudCwgdGh1bWJuYWlsOmEudGh1bWJuYWlsLCBpbWFnZTphLmltYWdlLCBmb290ZXI6YS5mb290ZXJ8fChjdXJyZW50R3VpbGQoKS5uYW1lKyIgwrcgUXXDoW4gVHLDoCIpLCB0aW1lc3RhbXA6YS50aW1lc3RhbXAhPT1mYWxzZSB9KX08L2Rpdj4KICAgICAgPC9kaXY+YDsKICB9CgogIGlmKGlkID09PSAiZW1iZWRzdHVkaW8iKXsKICAgIGNvbnN0IGN1ciA9IGRyYWZ0LmVtYmVkcy5maW5kKGU9PmUuaWQ9PT1hY3RpdmVFbWJlZElkKSB8fCBkcmFmdC5lbWJlZHNbMF07CiAgICByZXR1cm4gaGVhZCArIGAKICAgICAgPGRpdiBzdHlsZT0iZGlzcGxheTpmbGV4O2dhcDo4cHg7ZmxleC13cmFwOndyYXA7anVzdGlmeS1jb250ZW50OnNwYWNlLWJldHdlZW47bWFyZ2luLWJvdHRvbToxMnB4Ij4KICAgICAgICA8ZGl2IGNsYXNzPSJwcmVzZXQtbGlzdCIgc3R5bGU9Im1hcmdpbjowIj4KICAgICAgICAgICR7ZHJhZnQuZW1iZWRzLm1hcChlPT5gPGJ1dHRvbiB0eXBlPSJidXR0b24iIGNsYXNzPSJwcmVzZXQtY2hpcCAke2UuaWQ9PT1jdXIuaWQ/ImFjdGl2ZSI6IiJ9IiBvbmNsaWNrPSJhY3RpdmVFbWJlZElkPScke2UuaWR9JztyZW5kZXJWaWV3KCkiPjxzcGFuIGNsYXNzPSJwcmVzZXQtc3dhdGNoIiBzdHlsZT0iYmFja2dyb3VuZDoke2VzYyhlLmNvbG9yKX0iPjwvc3Bhbj4ke2VzYyhlLm5hbWUpfTwvYnV0dG9uPmApLmpvaW4oIiIpfQogICAgICAgIDwvZGl2PgogICAgICAgIDxkaXYgc3R5bGU9ImRpc3BsYXk6ZmxleDtnYXA6OHB4Ij4KICAgICAgICAgIDxidXR0b24gY2xhc3M9ImJ0biBidG4tc20iIG9uY2xpY2s9ImFkZEVtYmVkUHJlc2V0KCkiPisgVOG6oW8gbeG6q3U8L2J1dHRvbj4KICAgICAgICAgIDxidXR0b24gY2xhc3M9ImJ0biBidG4tZGFuZ2VyIGJ0bi1zbSIgb25jbGljaz0iZGVsRW1iZWRQcmVzZXQoKSI+WMOzYSBt4bqrdTwvYnV0dG9uPgogICAgICAgICAgPGJ1dHRvbiBjbGFzcz0iYnRuIGJ0bi1wcmltYXJ5IGJ0bi1zbSIgb25jbGljaz0iY29weUpzb25PYmooZHJhZnQuZW1iZWRzLmZpbmQoZT0+ZS5pZD09PWFjdGl2ZUVtYmVkSWQpKSI+Q29weSBKU09OPC9idXR0b24+CiAgICAgICAgPC9kaXY+CiAgICAgIDwvZGl2PgogICAgICA8ZGl2IGNsYXNzPSJzcGxpdC1lZGl0b3IiPgogICAgICAgIDxkaXYgY2xhc3M9InBhbmVsIj48ZGl2IGNsYXNzPSJwYW5lbC1ib2R5Ij4KICAgICAgICAgIDxkaXYgY2xhc3M9ImdyaWQtMiI+CiAgICAgICAgICAgIDxkaXYgY2xhc3M9ImZpZWxkIj48bGFiZWw+VMOqbiBt4bqrdSBFbWJlZDwvbGFiZWw+PGlucHV0IGNsYXNzPSJpbnB1dCIgdmFsdWU9IiR7ZXNjKGN1ci5uYW1lKX0iIG9uaW5wdXQ9InVwZGF0ZUVtYmVkUHJlc2V0KCduYW1lJyx0aGlzLnZhbHVlKSI+PC9kaXY+CiAgICAgICAgICAgIDxkaXYgY2xhc3M9ImZpZWxkIj48bGFiZWw+S8OqbmggeGVtIHRyxrDhu5tjPC9sYWJlbD48c2VsZWN0IGNsYXNzPSJzZWxlY3QiIG9uY2hhbmdlPSJ1cGRhdGVFbWJlZFByZXNldCgnY2hhbm5lbCcsdGhpcy52YWx1ZSkiPiR7c2VsZWN0T3B0aW9ucyhDSEFOTkVMUyxjdXIuY2hhbm5lbCl9PC9zZWxlY3Q+PC9kaXY+CiAgICAgICAgICA8L2Rpdj4KICAgICAgICAgIDxkaXYgY2xhc3M9ImZpZWxkIj48bGFiZWw+VGluIG5o4bqvbiBuZ2/DoGkgRW1iZWQgKHTDuXkgY2jhu41uKTwvbGFiZWw+PGlucHV0IGNsYXNzPSJpbnB1dCIgdmFsdWU9IiR7ZXNjKGN1ci5jb250ZW50fHwiIil9IiBwbGFjZWhvbGRlcj0iQGV2ZXJ5b25lIGhv4bq3YyBu4buZaSBkdW5nIG5nb8OgaSBlbWJlZCIgb25pbnB1dD0idXBkYXRlRW1iZWRQcmVzZXQoJ2NvbnRlbnQnLHRoaXMudmFsdWUpIj48L2Rpdj4KICAgICAgICAgIDxkaXYgY2xhc3M9ImdyaWQtMiI+CiAgICAgICAgICAgIDxkaXYgY2xhc3M9ImZpZWxkIj48bGFiZWw+TcOgdSB2aeG7gW48L2xhYmVsPjxkaXYgY2xhc3M9ImNvbG9yLXdyYXAiPjxpbnB1dCB0eXBlPSJjb2xvciIgdmFsdWU9IiR7L14jWzAtOWEtZkEtRl17Nn0kLy50ZXN0KGN1ci5jb2xvcnx8IiIpP2N1ci5jb2xvcjoiI2M3YTQ3NCJ9IiBvbmlucHV0PSJ1cGRhdGVFbWJlZFByZXNldCgnY29sb3InLHRoaXMudmFsdWUpO3RoaXMubmV4dEVsZW1lbnRTaWJsaW5nLnZhbHVlPXRoaXMudmFsdWUiPjxpbnB1dCBjbGFzcz0iaW5wdXQiIHZhbHVlPSIke2VzYyhjdXIuY29sb3J8fCIjYzdhNDc0Iil9IiBvbmlucHV0PSJ1cGRhdGVFbWJlZFByZXNldCgnY29sb3InLHRoaXMudmFsdWUpIj48L2Rpdj48L2Rpdj4KICAgICAgICAgICAgPGRpdiBjbGFzcz0iZmllbGQiPjxsYWJlbD5Uw6FjIGdp4bqjIChBdXRob3IpPC9sYWJlbD48aW5wdXQgY2xhc3M9ImlucHV0IiB2YWx1ZT0iJHtlc2MoY3VyLmF1dGhvcnx8IiIpfSIgb25pbnB1dD0idXBkYXRlRW1iZWRQcmVzZXQoJ2F1dGhvcicsdGhpcy52YWx1ZSkiPjwvZGl2PgogICAgICAgICAgPC9kaXY+CiAgICAgICAgICA8ZGl2IGNsYXNzPSJmaWVsZCI+PGxhYmVsPlRpw6p1IMSR4buBIEVtYmVkPC9sYWJlbD48aW5wdXQgY2xhc3M9ImlucHV0IiB2YWx1ZT0iJHtlc2MoY3VyLnRpdGxlfHwiIil9IiBvbmlucHV0PSJ1cGRhdGVFbWJlZFByZXNldCgndGl0bGUnLHRoaXMudmFsdWUpIj48L2Rpdj4KICAgICAgICAgIDxkaXYgY2xhc3M9ImZpZWxkIj48bGFiZWw+TcO0IHThuqMgRW1iZWQ8L2xhYmVsPjxkaXYgY2xhc3M9Im1kLWJveCI+JHttZFRvb2xiYXIoImVtX3N0dWRpb190YSIsIHRydWUpfTx0ZXh0YXJlYSBpZD0iZW1fc3R1ZGlvX3RhIiBjbGFzcz0idGV4dGFyZWEiIHJvd3M9IjUiIG9uaW5wdXQ9InVwZGF0ZUVtYmVkUHJlc2V0KCdkZXNjcmlwdGlvbicsdGhpcy52YWx1ZSkiPiR7ZXNjKGN1ci5kZXNjcmlwdGlvbnx8IiIpfTwvdGV4dGFyZWE+PC9kaXY+PC9kaXY+CiAgICAgICAgICA8ZGl2IGNsYXNzPSJncmlkLTIiPgogICAgICAgICAgICA8ZGl2IGNsYXNzPSJmaWVsZCI+PGxhYmVsPlVSTCBUaHVtYm5haWw8L2xhYmVsPjxpbnB1dCBjbGFzcz0iaW5wdXQiIHZhbHVlPSIke2VzYyhjdXIudGh1bWJuYWlsfHwiIil9IiBvbmlucHV0PSJ1cGRhdGVFbWJlZFByZXNldCgndGh1bWJuYWlsJyx0aGlzLnZhbHVlKSI+PC9kaXY+CiAgICAgICAgICAgIDxkaXYgY2xhc3M9ImZpZWxkIj48bGFiZWw+VVJMIEJhbm5lciAvIEltYWdlPC9sYWJlbD48aW5wdXQgY2xhc3M9ImlucHV0IiB2YWx1ZT0iJHtlc2MoY3VyLmltYWdlfHwiIil9IiBvbmlucHV0PSJ1cGRhdGVFbWJlZFByZXNldCgnaW1hZ2UnLHRoaXMudmFsdWUpIj48L2Rpdj4KICAgICAgICAgIDwvZGl2PgogICAgICAgICAgPGRpdiBjbGFzcz0iZ3JpZC0yIj4KICAgICAgICAgICAgPGRpdiBjbGFzcz0iZmllbGQiPjxsYWJlbD5Gb290ZXI8L2xhYmVsPjxpbnB1dCBjbGFzcz0iaW5wdXQiIHZhbHVlPSIke2VzYyhjdXIuZm9vdGVyfHwiIil9IiBvbmlucHV0PSJ1cGRhdGVFbWJlZFByZXNldCgnZm9vdGVyJyx0aGlzLnZhbHVlKSI+PC9kaXY+CiAgICAgICAgICAgIDxkaXYgY2xhc3M9ImZpZWxkIiBzdHlsZT0iZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmZsZXgtZW5kO3BhZGRpbmctYm90dG9tOjZweCI+PGxhYmVsIHN0eWxlPSJnYXA6OHB4O2N1cnNvcjpwb2ludGVyO21hcmdpbjowIj48aW5wdXQgdHlwZT0iY2hlY2tib3giICR7Y3VyLnRpbWVzdGFtcD8iY2hlY2tlZCI6IiJ9IG9uY2hhbmdlPSJ1cGRhdGVFbWJlZFByZXNldCgndGltZXN0YW1wJyx0aGlzLmNoZWNrZWQpIj4gSGnhu4duIHRo4budaSBnaWFuPC9sYWJlbD48L2Rpdj4KICAgICAgICAgIDwvZGl2PgogICAgICAgIDwvZGl2PjwvZGl2PgogICAgICAgIDxkaXYgY2xhc3M9InByZXZpZXctc3RpY2t5IiBpZD0iZW1iZWRTdHVkaW9QcmV2aWV3Ij4ke2J1aWxkRGlzY29yZFByZXZpZXcoY3VyKX08L2Rpdj4KICAgICAgPC9kaXY+YDsKICB9CgogIGlmKGlkID09PSAiYXV0b21vZCIpewogICAgY29uc3QgYSA9IGRyYWZ0LmF1dG9tb2Q7CiAgICByZXR1cm4gaGVhZCArIGA8ZGl2IGNsYXNzPSJwYW5lbCI+PGRpdiBjbGFzcz0icGFuZWwtaGVhZCI+PGRpdj48aDI+QuG7mSBs4buNYyB04buxIMSR4buZbmc8L2gyPjwvZGl2PjwvZGl2PjxkaXYgY2xhc3M9InBhbmVsLWJvZHkiPgogICAgICAke3N3Um93KCJDaOG7kW5nIGfhu61pIHRpbiBuaOG6r24gbGnDqm4gdOG7pWMgKFNwYW0pIiwgIlThu7EgeOG7rSBsw70ga2hpIHRow6BuaCB2acOqbiBn4butaSBxdcOhIHPhu5EgdGluIGNobyBwaMOpcCB0cm9uZyA1IGdpw6J5LiIsICJhdXRvbW9kIiwgImFudGlfc3BhbSIsIGEuYW50aV9zcGFtKX0KICAgICAgJHtzd1JvdygiQ2jhurduIGxpw6puIGvhur90IG3hu51pIERpc2NvcmQiLCAiWMOzYSBjw6FjIGxpw6puIGvhur90IG3hu51pIHThu5tpIG3DoXkgY2jhu6cga2jDoWMga2jDtG5nIG7hurFtIHRyb25nIGRhbmggc8OhY2ggY2hvIHBow6lwLiIsICJhdXRvbW9kIiwgImFudGlfaW52aXRlIiwgYS5hbnRpX2ludml0ZSl9CiAgICAgICR7c3dSb3coIkNo4bq3biB0b8OgbiBi4buZIMSRxrDhu51uZyBk4bqrbiIsICJDaOG7iSBnaeG7ryBs4bqhaSB0aW4gbmjhuq9uIHbEg24gYuG6o24gdGjDtG5nIHRoxrDhu51uZyDhu58gY8OhYyBrw6puaCBi4buLIGdp4bubaSBo4bqhbi4iLCAiYXV0b21vZCIsICJhbnRpX2xpbmtzIiwgYS5hbnRpX2xpbmtzKX0KICAgICAgJHtzd1JvdygiR2nhu5tpIGjhuqFuIGNo4buvIGluIGhvYSIsICJD4bqjbmggY8OhbyBraGkgdGluIG5o4bqvbiBkw6BpIGPDsyBoxqFuIDcwJSBrw70gdOG7sSB2aeG6v3QgaG9hLiIsICJhdXRvbW9kIiwgImFudGlfY2FwcyIsIGEuYW50aV9jYXBzKX0KICAgIDwvZGl2PjwvZGl2PgogICAgPGRpdiBjbGFzcz0icGFuZWwiPjxkaXYgY2xhc3M9InBhbmVsLWhlYWQiPjxkaXY+PGgyPlThu6sga2jDs2EgY+G6pW0gJiBow6xuaCB0aOG7qWMgeOG7rSBsw708L2gyPjwvZGl2PjwvZGl2PjxkaXYgY2xhc3M9InBhbmVsLWJvZHkiPgogICAgICA8ZGl2IGNsYXNzPSJmaWVsZCI+PGxhYmVsPlThu6sga2jDs2EgY+G6pW0gKG5nxINuIGPDoWNoIGLhurFuZyBk4bqldSBwaOG6qXkpPC9sYWJlbD48dGV4dGFyZWEgY2xhc3M9InRleHRhcmVhIiBvbmlucHV0PSJ1cGRhdGVGaWVsZCgnYXV0b21vZCcsJ2Jhbm5lZF93b3JkcycsdGhpcy52YWx1ZSkiPiR7ZXNjKGEuYmFubmVkX3dvcmRzKX08L3RleHRhcmVhPjwvZGl2PgogICAgICA8ZGl2IGNsYXNzPSJncmlkLTIiPgogICAgICAgIDxkaXYgY2xhc3M9ImZpZWxkIj48bGFiZWw+SMOsbmggdGjhu6ljIHjhu60gbMO9IG3hurdjIMSR4buLbmg8L2xhYmVsPjxzZWxlY3QgY2xhc3M9InNlbGVjdCIgb25jaGFuZ2U9InVwZGF0ZUZpZWxkKCdhdXRvbW9kJywncHVuaXNobWVudCcsdGhpcy52YWx1ZSkiPjxvcHRpb24gdmFsdWU9ImRlbGV0ZSIgJHthLnB1bmlzaG1lbnQ9PT0iZGVsZXRlIj8ic2VsZWN0ZWQiOiIifT5DaOG7iSB4w7NhIHRpbiBuaOG6r248L29wdGlvbj48b3B0aW9uIHZhbHVlPSJ3YXJuIiAke2EucHVuaXNobWVudD09PSJ3YXJuIj8ic2VsZWN0ZWQiOiIifT5Yw7NhIHbDoCBj4bqjbmggY8Ohbzwvb3B0aW9uPjxvcHRpb24gdmFsdWU9InRpbWVvdXQiICR7YS5wdW5pc2htZW50PT09InRpbWVvdXQiPyJzZWxlY3RlZCI6IiJ9PlThuqFtIGtow7NhIGNoYXQgKFRpbWVvdXQpPC9vcHRpb24+PC9zZWxlY3Q+PC9kaXY+CiAgICAgICAgPGRpdiBjbGFzcz0iZmllbGQiPjxsYWJlbD5UaOG7nWkgZ2lhbiBUaW1lb3V0IChwaMO6dCk8L2xhYmVsPjxpbnB1dCBjbGFzcz0iaW5wdXQiIHR5cGU9Im51bWJlciIgbWluPSIxIiBtYXg9IjE0NDAiIHZhbHVlPSIke2EudGltZW91dF9taW51dGVzfSIgb25pbnB1dD0idXBkYXRlRmllbGQoJ2F1dG9tb2QnLCd0aW1lb3V0X21pbnV0ZXMnLE51bWJlcih0aGlzLnZhbHVlKSkiPjwvZGl2PgogICAgICA8L2Rpdj4KICAgICAgPGRpdiBjbGFzcz0iZmllbGQiPjxsYWJlbD5Lw6puaCBtaeG7hW4ga2nhu4NtIGR1eeG7h3Q8L2xhYmVsPiR7Y2hpcHNIdG1sKCJhdXRvbW9kIiwiaWdub3JlZF9jaGFubmVscyIsQ0hBTk5FTFMpfTwvZGl2PgogICAgPC9kaXY+PC9kaXY+YDsKICB9CgogIGlmKGlkID09PSAiYXV0b3Jlc3BvbmRlciIpewogICAgY29uc3QgcnVsZXMgPSBkcmFmdC5hdXRvcmVzcG9uZGVyLnJ1bGVzOwogICAgcmV0dXJuIGhlYWQgKyBgPGRpdiBjbGFzcz0icGFuZWwiPjxkaXYgY2xhc3M9InBhbmVsLWhlYWQiPjxkaXY+PGgyPlRow6ptIHBo4bqjbiBo4buTaSBt4bubaTwvaDI+PC9kaXY+PC9kaXY+PGRpdiBjbGFzcz0icGFuZWwtYm9keSI+CiAgICAgIDxkaXYgY2xhc3M9ImdyaWQtMiI+CiAgICAgICAgPGRpdiBjbGFzcz0iZmllbGQiPjxsYWJlbD5U4burIGtow7NhIGvDrWNoIGhv4bqhdDwvbGFiZWw+PGlucHV0IGlkPSJhclRyaWdnZXIiIGNsYXNzPSJpbnB1dCIgcGxhY2Vob2xkZXI9IlbDrSBk4bulOiBnaW8tbW8tY3VhIj48L2Rpdj4KICAgICAgICA8ZGl2IGNsYXNzPSJmaWVsZCI+PGxhYmVsPktp4buDdSBraOG7m3A8L2xhYmVsPjxzZWxlY3QgaWQ9ImFyTWF0Y2giIGNsYXNzPSJzZWxlY3QiPjxvcHRpb24gdmFsdWU9ImV4YWN0Ij5LaOG7m3AgY2jDrW5oIHjDoWM8L29wdGlvbj48b3B0aW9uIHZhbHVlPSJjb250YWlucyI+Q2jhu6lhIHThu6sga2jDs2E8L29wdGlvbj48L3NlbGVjdD48L2Rpdj4KICAgICAgPC9kaXY+CiAgICAgIDxkaXYgY2xhc3M9ImZpZWxkIj48bGFiZWw+TuG7mWkgZHVuZyB0cuG6oyBs4budaTwvbGFiZWw+PHRleHRhcmVhIGlkPSJhclJlcGx5IiBjbGFzcz0idGV4dGFyZWEiIHBsYWNlaG9sZGVyPSJOaOG6rXAgbuG7mWkgZHVuZyBib3Qgc+G6vSBn4butaSBs4bqhaS4uLiI+PC90ZXh0YXJlYT48L2Rpdj4KICAgICAgPGJ1dHRvbiBjbGFzcz0iYnRuIGJ0bi1wcmltYXJ5IiBvbmNsaWNrPSJhZGRSZXNwb25kZXIoKSI+VGjDqm0gcXV5IHThuq9jPC9idXR0b24+CiAgICA8L2Rpdj48L2Rpdj4KICAgIDxkaXYgY2xhc3M9InBhbmVsIj48ZGl2IGNsYXNzPSJwYW5lbC1oZWFkIj48ZGl2PjxoMj5EYW5oIHPDoWNoIHF1eSB04bqvYyAoJHtydWxlcy5sZW5ndGh9KTwvaDI+PC9kaXY+PC9kaXY+PGRpdiBjbGFzcz0icGFuZWwtYm9keSIgc3R5bGU9InBhZGRpbmc6MCAxOHB4IDhweCI+CiAgICAgIDx0YWJsZSBjbGFzcz0icnVsZS10YWJsZSI+PHRoZWFkPjx0cj48dGg+VOG7qyBraMOzYTwvdGg+PHRoPktp4buDdTwvdGg+PHRoPk7hu5lpIGR1bmc8L3RoPjx0aD48L3RoPjwvdHI+PC90aGVhZD48dGJvZHk+CiAgICAgICAgJHtydWxlcy5sZW5ndGggPyBydWxlcy5tYXAoKHIsaSk9PmA8dHI+PHRkPjxzcGFuIGNsYXNzPSJjb2RlIj4ke2VzYyhyLnRyaWdnZXIpfTwvc3Bhbj48L3RkPjx0ZCBzdHlsZT0iY29sb3I6dmFyKC0tbXV0ZWQpIj4ke3IubWF0Y2g9PT0iZXhhY3QiPyJDaMOtbmggeMOhYyI6IkNo4bupYSB04burIGtow7NhIn08L3RkPjx0ZD4ke2VzYyhyLnJlcGx5KX08L3RkPjx0ZCBzdHlsZT0idGV4dC1hbGlnbjpyaWdodCI+PGJ1dHRvbiBjbGFzcz0iYnRuIGJ0bi1zbSBidG4tZ2hvc3QiIHN0eWxlPSJjb2xvcjp2YXIoLS1kYW5nZXIpIiBvbmNsaWNrPSJkZWxSZXNwb25kZXIoJHtpfSkiPljDs2E8L2J1dHRvbj48L3RkPjwvdHI+YCkuam9pbigiIikgOiBgPHRyPjx0ZCBjb2xzcGFuPSI0IiBzdHlsZT0iY29sb3I6dmFyKC0tZGltKSI+Q2jGsGEgY8OzIHF1eSB04bqvYyBuw6BvLjwvdGQ+PC90cj5gfQogICAgICA8L3Rib2R5PjwvdGFibGU+CiAgICA8L2Rpdj48L2Rpdj5gOwogIH0KCiAgaWYoaWQgPT09ICJ0aWNrZXQiKXsKICAgIGNvbnN0IHQgPSBkcmFmdC50aWNrZXQ7CiAgICByZXR1cm4gaGVhZCArIGA8ZGl2IGNsYXNzPSJwYW5lbCI+PGRpdiBjbGFzcz0icGFuZWwtYm9keSI+CiAgICAgIDxkaXYgY2xhc3M9ImdyaWQtMiI+CiAgICAgICAgPGRpdiBjbGFzcz0iZmllbGQiPjxsYWJlbD5Lw6puaCDEkeG6t3QgYuG6o25nIG3hu58gaOG7lyB0cuG7ozwvbGFiZWw+PHNlbGVjdCBjbGFzcz0ic2VsZWN0IiBvbmNoYW5nZT0idXBkYXRlRmllbGQoJ3RpY2tldCcsJ3BhbmVsX2NoYW5uZWwnLHRoaXMudmFsdWUpIj4ke3NlbGVjdE9wdGlvbnMoQ0hBTk5FTFMsdC5wYW5lbF9jaGFubmVsKX08L3NlbGVjdD48L2Rpdj4KICAgICAgICA8ZGl2IGNsYXNzPSJmaWVsZCI+PGxhYmVsPlZhaSB0csOyIGjhu5cgdHLhu6M8L2xhYmVsPjxzZWxlY3QgY2xhc3M9InNlbGVjdCIgb25jaGFuZ2U9InVwZGF0ZUZpZWxkKCd0aWNrZXQnLCdzdXBwb3J0X3JvbGUnLHRoaXMudmFsdWUpIj4ke3NlbGVjdE9wdGlvbnMoUk9MRVMsdC5zdXBwb3J0X3JvbGUpfTwvc2VsZWN0PjwvZGl2PgogICAgICAgIDxkaXYgY2xhc3M9ImZpZWxkIj48bGFiZWw+S8OqbmggbMawdSBs4buLY2ggc+G7rSAoVHJhbnNjcmlwdCk8L2xhYmVsPjxzZWxlY3QgY2xhc3M9InNlbGVjdCIgb25jaGFuZ2U9InVwZGF0ZUZpZWxkKCd0aWNrZXQnLCd0cmFuc2NyaXB0X2NoYW5uZWwnLHRoaXMudmFsdWUpIj4ke3NlbGVjdE9wdGlvbnMoQ0hBTk5FTFMsdC50cmFuc2NyaXB0X2NoYW5uZWwpfTwvc2VsZWN0PjwvZGl2PgogICAgICAgIDxkaXYgY2xhc3M9ImZpZWxkIj48bGFiZWw+U+G7kSB0aWNrZXQgdOG7kWkgxJFhIG3hu5dpIG5nxrDhu51pPC9sYWJlbD48aW5wdXQgY2xhc3M9ImlucHV0IiB0eXBlPSJudW1iZXIiIG1pbj0iMSIgbWF4PSI1IiB2YWx1ZT0iJHt0Lm1heF9vcGVufSIgb25pbnB1dD0idXBkYXRlRmllbGQoJ3RpY2tldCcsJ21heF9vcGVuJyxOdW1iZXIodGhpcy52YWx1ZSkpIj48L2Rpdj4KICAgICAgPC9kaXY+CiAgICAgICR7c3dSb3coIlnDqnUgY+G6p3UgeMOhYyBuaOG6rW4gdHLGsOG7m2Mga2hpIMSRw7NuZyIsICJIaeG7g24gdGjhu4sgYsaw4bubYyB4w6FjIG5o4bqtbiB0csOhbmggYuG6pW0gbmjhuqdtIGtoaSDEkcOzbmcga8OqbmggaOG7lyB0cuG7oy4iLCAidGlja2V0IiwgImNsb3NlX2NvbmZpcm0iLCB0LmNsb3NlX2NvbmZpcm0pfQogICAgICA8ZGl2IHN0eWxlPSJtYXJnaW4tdG9wOjE2cHg7cGFkZGluZy10b3A6MTRweDtib3JkZXItdG9wOjFweCBzb2xpZCB2YXIoLS1ib3JkZXIpO2Rpc3BsYXk6ZmxleDtnYXA6MTBweDtmbGV4LXdyYXA6d3JhcCI+JHthY3Rpb25CdG4oJ3RpY2tldF9wYW5lbCcsJ0fhu61pIGLhuqNuZyBt4bufIGjhu5cgdHLhu6MgdsOgbyBrw6puaCcsJ3RpY2tldCcpfSR7b2ZmSGludCgndGlja2V0Jyl9PC9kaXY+CiAgICA8L2Rpdj48L2Rpdj5gOwogIH0KCiAgaWYoaWQgPT09ICJzdGlja3kiKXsKICAgIGNvbnN0IHMgPSBkcmFmdC5zdGlja3k7CiAgICByZXR1cm4gaGVhZCArIGA8ZGl2IGNsYXNzPSJwYW5lbCI+PGRpdiBjbGFzcz0icGFuZWwtYm9keSI+CiAgICAgIDxkaXYgY2xhc3M9ImdyaWQtMiI+CiAgICAgICAgPGRpdiBjbGFzcz0iZmllbGQiPjxsYWJlbD5Lw6puaCDDoXAgZOG7pW5nPC9sYWJlbD48c2VsZWN0IGNsYXNzPSJzZWxlY3QiIG9uY2hhbmdlPSJ1cGRhdGVGaWVsZCgnc3RpY2t5JywnY2hhbm5lbCcsdGhpcy52YWx1ZSkiPiR7c2VsZWN0T3B0aW9ucyhDSEFOTkVMUyxzLmNoYW5uZWwpfTwvc2VsZWN0PjwvZGl2PgogICAgICAgIDxkaXYgY2xhc3M9ImZpZWxkIj48bGFiZWw+xJDhu5kgdHLhu4UgZ+G7rWkgbOG6oWkgKGdpw6J5KTwvbGFiZWw+PGlucHV0IGNsYXNzPSJpbnB1dCIgdHlwZT0ibnVtYmVyIiBtaW49IjMiIG1heD0iMTIwIiB2YWx1ZT0iJHtzLmRlbGF5X3NlY29uZHN9IiBvbmlucHV0PSJ1cGRhdGVGaWVsZCgnc3RpY2t5JywnZGVsYXlfc2Vjb25kcycsTnVtYmVyKHRoaXMudmFsdWUpKSI+PC9kaXY+CiAgICAgIDwvZGl2PgogICAgICA8ZGl2IGNsYXNzPSJmaWVsZCI+PGxhYmVsPk7hu5lpIGR1bmcgdGluIG5o4bqvbiBnaGltPC9sYWJlbD48dGV4dGFyZWEgY2xhc3M9InRleHRhcmVhIiBvbmlucHV0PSJ1cGRhdGVGaWVsZCgnc3RpY2t5JywnY29udGVudCcsdGhpcy52YWx1ZSkiPiR7ZXNjKHMuY29udGVudCl9PC90ZXh0YXJlYT48L2Rpdj4KICAgICAgPGRpdiBzdHlsZT0ibWFyZ2luLXRvcDoxNnB4O3BhZGRpbmctdG9wOjE0cHg7Ym9yZGVyLXRvcDoxcHggc29saWQgdmFyKC0tYm9yZGVyKTtkaXNwbGF5OmZsZXg7Z2FwOjEwcHg7ZmxleC13cmFwOndyYXAiPiR7YWN0aW9uQnRuKCdzdGlja3lfc2VuZCcsJ0fhu61pIHRpbiBnaGltIG5nYXknLCdzdGlja3knKX0ke29mZkhpbnQoJ3N0aWNreScpfTwvZGl2PgogICAgPC9kaXY+PC9kaXY+YDsKICB9CgogIGlmKGlkID09PSAidm9pY2VtYXN0ZXIiKXsKICAgIGNvbnN0IHYgPSBkcmFmdC52b2ljZW1hc3RlcjsKICAgIHJldHVybiBoZWFkICsgYDxkaXYgY2xhc3M9InBhbmVsIj48ZGl2IGNsYXNzPSJwYW5lbC1ib2R5Ij4KICAgICAgPGRpdiBjbGFzcz0iZ3JpZC0yIj4KICAgICAgICA8ZGl2IGNsYXNzPSJmaWVsZCI+PGxhYmVsPlTDqm4ga8OqbmggY2jhu50gdOG6oW8gcGjDsm5nPC9sYWJlbD48aW5wdXQgY2xhc3M9ImlucHV0IiB2YWx1ZT0iJHtlc2Modi5jcmVhdG9yX2NoYW5uZWwpfSIgb25pbnB1dD0idXBkYXRlRmllbGQoJ3ZvaWNlbWFzdGVyJywnY3JlYXRvcl9jaGFubmVsJyx0aGlzLnZhbHVlKSI+PC9kaXY+CiAgICAgICAgPGRpdiBjbGFzcz0iZmllbGQiPjxsYWJlbD5EYW5oIG3hu6VjIGNo4bupYSBwaMOybmc8L2xhYmVsPjxpbnB1dCBjbGFzcz0iaW5wdXQiIHZhbHVlPSIke2VzYyh2LmNhdGVnb3J5KX0iIG9uaW5wdXQ9InVwZGF0ZUZpZWxkKCd2b2ljZW1hc3RlcicsJ2NhdGVnb3J5Jyx0aGlzLnZhbHVlKSI+PC9kaXY+CiAgICAgICAgPGRpdiBjbGFzcz0iZmllbGQiPjxsYWJlbD5N4bqrdSB0w6puIHBow7JuZyBt4bq3YyDEkeG7i25oPC9sYWJlbD48aW5wdXQgY2xhc3M9ImlucHV0IiB2YWx1ZT0iJHtlc2Modi5uYW1lX3RlbXBsYXRlKX0iIG9uaW5wdXQ9InVwZGF0ZUZpZWxkKCd2b2ljZW1hc3RlcicsJ25hbWVfdGVtcGxhdGUnLHRoaXMudmFsdWUpIj48L2Rpdj4KICAgICAgICA8ZGl2IGNsYXNzPSJmaWVsZCI+PGxhYmVsPkdp4bubaSBo4bqhbiB0aMOgbmggdmnDqm4gKDAgPSBraMO0bmcgZ2nhu5tpIGjhuqFuKTwvbGFiZWw+PGlucHV0IGNsYXNzPSJpbnB1dCIgdHlwZT0ibnVtYmVyIiBtaW49IjAiIG1heD0iOTkiIHZhbHVlPSIke3YuZGVmYXVsdF9saW1pdH0iIG9uaW5wdXQ9InVwZGF0ZUZpZWxkKCd2b2ljZW1hc3RlcicsJ2RlZmF1bHRfbGltaXQnLE51bWJlcih0aGlzLnZhbHVlKSkiPjwvZGl2PgogICAgICA8L2Rpdj4KICAgICAgPGRpdiBzdHlsZT0ibWFyZ2luLXRvcDoxNnB4O3BhZGRpbmctdG9wOjE0cHg7Ym9yZGVyLXRvcDoxcHggc29saWQgdmFyKC0tYm9yZGVyKTtkaXNwbGF5OmZsZXg7Z2FwOjEwcHg7ZmxleC13cmFwOndyYXAiPiR7YWN0aW9uQnRuKCd2b2ljZW1hc3Rlcl9jcmVhdGUnLCdU4bqhbyBrw6puaCBjaOG7nSB04bqhbyBwaMOybmcnLCd2b2ljZW1hc3RlcicpfSR7YWN0aW9uQnRuKCd2b2ljZW1hc3Rlcl9pbnRlcmZhY2UnLCdH4butaSBi4bqjbmcgxJFp4buBdSBraGnhu4NuIFZvaWNlTWFzdGVyJywndm9pY2VtYXN0ZXInLGZhbHNlKX0ke29mZkhpbnQoJ3ZvaWNlbWFzdGVyJyl9PC9kaXY+CiAgICA8L2Rpdj48L2Rpdj5gOwogIH0KCiAgaWYoaWQgPT09ICJob25leXBvdCIpewogICAgY29uc3QgaCA9IGRyYWZ0LmhvbmV5cG90OwogICAgcmV0dXJuIGhlYWQgKyBgPGRpdiBjbGFzcz0icGFuZWwiPjxkaXYgY2xhc3M9InBhbmVsLWJvZHkiPgogICAgICA8ZGl2IGNsYXNzPSJncmlkLTIiPgogICAgICAgIDxkaXYgY2xhc3M9ImZpZWxkIj48bGFiZWw+S8OqbmggYuG6q3kgc3BhbTwvbGFiZWw+PHNlbGVjdCBjbGFzcz0ic2VsZWN0IiBvbmNoYW5nZT0idXBkYXRlRmllbGQoJ2hvbmV5cG90JywnY2hhbm5lbCcsdGhpcy52YWx1ZSkiPiR7c2VsZWN0T3B0aW9ucyhDSEFOTkVMUyxoLmNoYW5uZWwpfTwvc2VsZWN0PjwvZGl2PgogICAgICAgIDxkaXYgY2xhc3M9ImZpZWxkIj48bGFiZWw+S8OqbmggZ2hpIG5o4bqtdCBrw708L2xhYmVsPjxzZWxlY3QgY2xhc3M9InNlbGVjdCIgb25jaGFuZ2U9InVwZGF0ZUZpZWxkKCdob25leXBvdCcsJ2xvZ19jaGFubmVsJyx0aGlzLnZhbHVlKSI+JHtzZWxlY3RPcHRpb25zKENIQU5ORUxTLGgubG9nX2NoYW5uZWwpfTwvc2VsZWN0PjwvZGl2PgogICAgICA8L2Rpdj4KICAgICAgPGRpdiBjbGFzcz0iZmllbGQiPjxsYWJlbD5Iw6BuaCDEkeG7mW5nIGtoaSBwaMOhdCBoaeG7h248L2xhYmVsPjxzZWxlY3QgY2xhc3M9InNlbGVjdCIgb25jaGFuZ2U9InVwZGF0ZUZpZWxkKCdob25leXBvdCcsJ2FjdGlvbicsdGhpcy52YWx1ZSkiPjxvcHRpb24gdmFsdWU9InNvZnRiYW4iICR7aC5hY3Rpb249PT0ic29mdGJhbiI/InNlbGVjdGVkIjoiIn0+U29mdGJhbiAoQmFuIHLhu5NpIFVuYmFuIMSR4buDIHjDs2EgdGluIDI0aCk8L29wdGlvbj48b3B0aW9uIHZhbHVlPSJiYW4iICR7aC5hY3Rpb249PT0iYmFuIj8ic2VsZWN0ZWQiOiIifT5CYW4gdsSpbmggdmnhu4VuICsgeMOzYSB0aW4gMjRoPC9vcHRpb24+PG9wdGlvbiB2YWx1ZT0ia2ljayIgJHtoLmFjdGlvbj09PSJraWNrIj8ic2VsZWN0ZWQiOiIifT7EkHXhu5VpIGto4buPaSBtw6F5IGNo4bunIChLaWNrKTwvb3B0aW9uPjxvcHRpb24gdmFsdWU9InRpbWVvdXQiICR7aC5hY3Rpb249PT0idGltZW91dCI/InNlbGVjdGVkIjoiIn0+VGltZW91dCA3IG5nw6B5PC9vcHRpb24+PC9zZWxlY3Q+PC9kaXY+CiAgICAgICR7c3dSb3coIljDs2EgdGluIG5o4bqvbiBn4bqnbiDEkcOieSBj4bunYSB0w6BpIGtob+G6o24iLCAiROG7jW4gc+G6oWNoIHRpbiBuaOG6r24gc3BhbSBn4butaSB0cm9uZyAyNCBnaeG7nSBn4bqnbiBuaOG6pXQuIiwgImhvbmV5cG90IiwgImRlbGV0ZV9tZXNzYWdlcyIsIGguZGVsZXRlX21lc3NhZ2VzKX0KICAgICAgPGRpdiBzdHlsZT0ibWFyZ2luLXRvcDoxNnB4O3BhZGRpbmctdG9wOjE0cHg7Ym9yZGVyLXRvcDoxcHggc29saWQgdmFyKC0tYm9yZGVyKTtkaXNwbGF5OmZsZXg7Z2FwOjEwcHg7ZmxleC13cmFwOndyYXAiPiR7YWN0aW9uQnRuKCdob25leXBvdF9wYW5lbCcsJ0fhu61pIGLhuqNuZyBj4bqjbmggYsOhbyB2w6BvIGvDqm5oJywnaG9uZXlwb3QnKX0ke29mZkhpbnQoJ2hvbmV5cG90Jyl9PC9kaXY+CiAgICA8L2Rpdj48L2Rpdj5gOwogIH0KCiAgaWYoaWQgPT09ICJsb2dnaW5nIil7CiAgICBjb25zdCBsID0gZHJhZnQubG9nZ2luZzsKICAgIHJldHVybiBoZWFkICsgYDxkaXYgY2xhc3M9InBhbmVsIj48ZGl2IGNsYXNzPSJwYW5lbC1ib2R5Ij4KICAgICAgPGRpdiBjbGFzcz0iZmllbGQiPjxsYWJlbD5Lw6puaCBuaOG6rW4gbmjhuq10IGvDvTwvbGFiZWw+PHNlbGVjdCBjbGFzcz0ic2VsZWN0IiBvbmNoYW5nZT0idXBkYXRlRmllbGQoJ2xvZ2dpbmcnLCdjaGFubmVsJyx0aGlzLnZhbHVlKSI+JHtzZWxlY3RPcHRpb25zKENIQU5ORUxTLGwuY2hhbm5lbCl9PC9zZWxlY3Q+PC9kaXY+CiAgICAgICR7c3dSb3coIlRpbiBuaOG6r24gYuG7iyB4w7NhIiwgIkdoaSBs4bqhaSBu4buZaSBkdW5nLCBuZ8aw4budaSBn4butaSB2w6Aga8Oqbmgga2hpIHRpbiBuaOG6r24gYuG7iyB4w7NhLiIsICJsb2dnaW5nIiwgIm1zZ19kZWxldGUiLCBsLm1zZ19kZWxldGUpfQogICAgICAke3N3Um93KCJUaW4gbmjhuq9uIGLhu4sgY2jhu4luaCBz4butYSIsICJMxrB1IGLhuqNuIGfhu5FjIHbDoCBu4buZaSBkdW5nIG3hu5tpIHNhdSBraGkgc+G7rWEuIiwgImxvZ2dpbmciLCAibXNnX2VkaXQiLCBsLm1zZ19lZGl0KX0KICAgICAgJHtzd1JvdygiVGjDoG5oIHZpw6puIHRoYW0gZ2lhIC8gcuG7nWkiLCAiVGhlbyBkw7VpIHRo4budaSDEkWnhu4NtIHTDoGkga2hv4bqjbiB2w6BvIGhv4bq3YyBy4budaSBtw6F5IGNo4bunLiIsICJsb2dnaW5nIiwgIm1lbWJlcl9qb2luIiwgbC5tZW1iZXJfam9pbil9CiAgICAgICR7c3dSb3coIlRoYXkgxJHhu5VpIHZhaSB0csOyIiwgIkdoaSBuaOG6rW4ga2hpIHRow6BuaCB2acOqbiDEkcaw4bujYyB0aMOqbSBob+G6t2MgZ+G7oSB2YWkgdHLDsi4iLCAibG9nZ2luZyIsICJyb2xlX3VwZGF0ZSIsIGwucm9sZV91cGRhdGUpfQogICAgICAke3N3Um93KCJUaGFvIHTDoWMga2nhu4NtIGR1eeG7h3QiLCAiTMawdSBt4buNaSBs4buHbmggY+G6o25oIGPDoW8sIGtpY2ssIGJhbiwgdGltZW91dC4iLCAibG9nZ2luZyIsICJtb2RfYWN0aW9ucyIsIGwubW9kX2FjdGlvbnMpfQogICAgPC9kaXY+PC9kaXY+YDsKICB9CgogIGlmKGlkID09PSAibWVtYmVyY291bnQiKXsKICAgIGNvbnN0IG0gPSBkcmFmdC5tZW1iZXJjb3VudDsKICAgIHJldHVybiBoZWFkICsgYDxkaXYgY2xhc3M9InBhbmVsIj48ZGl2IGNsYXNzPSJwYW5lbC1ib2R5Ij48ZGl2IGNsYXNzPSJncmlkLTIiPgogICAgICA8ZGl2IGNsYXNzPSJmaWVsZCI+PGxhYmVsPk3huqt1IHTDqm4ga8OqbmggdOG7lW5nPC9sYWJlbD48aW5wdXQgY2xhc3M9ImlucHV0IiB2YWx1ZT0iJHtlc2MobS50b3RhbF9jaGFubmVsKX0iIG9uaW5wdXQ9InVwZGF0ZUZpZWxkKCdtZW1iZXJjb3VudCcsJ3RvdGFsX2NoYW5uZWwnLHRoaXMudmFsdWUpIj48L2Rpdj4KICAgICAgPGRpdiBjbGFzcz0iZmllbGQiPjxsYWJlbD5N4bqrdSBrw6puaCBuZ8aw4budaSBkw7luZzwvbGFiZWw+PGlucHV0IGNsYXNzPSJpbnB1dCIgdmFsdWU9IiR7ZXNjKG0udXNlcnNfY2hhbm5lbCl9IiBvbmlucHV0PSJ1cGRhdGVGaWVsZCgnbWVtYmVyY291bnQnLCd1c2Vyc19jaGFubmVsJyx0aGlzLnZhbHVlKSI+PC9kaXY+CiAgICAgIDxkaXYgY2xhc3M9ImZpZWxkIj48bGFiZWw+TeG6q3Uga8OqbmggYm90PC9sYWJlbD48aW5wdXQgY2xhc3M9ImlucHV0IiB2YWx1ZT0iJHtlc2MobS5ib3RzX2NoYW5uZWwpfSIgb25pbnB1dD0idXBkYXRlRmllbGQoJ21lbWJlcmNvdW50JywnYm90c19jaGFubmVsJyx0aGlzLnZhbHVlKSI+PC9kaXY+CiAgICAgIDxkaXYgY2xhc3M9ImZpZWxkIj48bGFiZWw+Q2h1IGvhu7MgY+G6rXAgbmjhuq10IChwaMO6dCk8L2xhYmVsPjxpbnB1dCBjbGFzcz0iaW5wdXQiIHR5cGU9Im51bWJlciIgbWluPSI1IiBtYXg9IjYwIiB2YWx1ZT0iJHttLnVwZGF0ZV9taW51dGVzfSIgb25pbnB1dD0idXBkYXRlRmllbGQoJ21lbWJlcmNvdW50JywndXBkYXRlX21pbnV0ZXMnLE51bWJlcih0aGlzLnZhbHVlKSkiPjwvZGl2PgogICAgPC9kaXY+PC9kaXY+PC9kaXY+YDsKICB9CgogIGlmKGlkID09PSAicm9sZXMiKXsKICAgIGNvbnN0IHIgPSBkcmFmdC5yb2xlczsKICAgIHJldHVybiBoZWFkICsgYDxkaXYgY2xhc3M9InBhbmVsIj48ZGl2IGNsYXNzPSJwYW5lbC1ib2R5Ij4KICAgICAgPGRpdiBjbGFzcz0iZ3JpZC0yIj4KICAgICAgICA8ZGl2IGNsYXNzPSJmaWVsZCI+PGxhYmVsPkvDqm5oIMSR4bq3dCBi4bqjbmcgdmFpIHRyw7I8L2xhYmVsPjxzZWxlY3QgY2xhc3M9InNlbGVjdCIgb25jaGFuZ2U9InVwZGF0ZUZpZWxkKCdyb2xlcycsJ3BhbmVsX2NoYW5uZWwnLHRoaXMudmFsdWUpIj4ke3NlbGVjdE9wdGlvbnMoQ0hBTk5FTFMsci5wYW5lbF9jaGFubmVsKX08L3NlbGVjdD48L2Rpdj4KICAgICAgICA8ZGl2IGNsYXNzPSJmaWVsZCI+PGxhYmVsPkNo4bq/IMSR4buZIGNo4buNbjwvbGFiZWw+PHNlbGVjdCBjbGFzcz0ic2VsZWN0IiBvbmNoYW5nZT0idXBkYXRlRmllbGQoJ3JvbGVzJywnbW9kZScsdGhpcy52YWx1ZSkiPjxvcHRpb24gdmFsdWU9Im11bHRpcGxlIiAke3IubW9kZT09PSJtdWx0aXBsZSI/InNlbGVjdGVkIjoiIn0+Q2jhu41uIG5oaeG7gXUgdmFpIHRyw7I8L29wdGlvbj48b3B0aW9uIHZhbHVlPSJzaW5nbGUiICR7ci5tb2RlPT09InNpbmdsZSI/InNlbGVjdGVkIjoiIn0+Q2jhu4kgY2jhu41uIDEgdmFpIHRyw7I8L29wdGlvbj48L3NlbGVjdD48L2Rpdj4KICAgICAgPC9kaXY+CiAgICAgIDxkaXYgY2xhc3M9ImZpZWxkIj48bGFiZWw+VGnDqnUgxJHhu4EgYuG6o25nPC9sYWJlbD48aW5wdXQgY2xhc3M9ImlucHV0IiB2YWx1ZT0iJHtlc2Moci50aXRsZSl9IiBvbmlucHV0PSJ1cGRhdGVGaWVsZCgncm9sZXMnLCd0aXRsZScsdGhpcy52YWx1ZSkiPjwvZGl2PgogICAgICA8ZGl2IGNsYXNzPSJmaWVsZCI+PGxhYmVsPlZhaSB0csOyIGhp4buDbiB0aOG7izwvbGFiZWw+JHtjaGlwc0h0bWwoInJvbGVzIiwiYXZhaWxhYmxlIixST0xFUyl9PC9kaXY+CiAgICAgIDxkaXYgc3R5bGU9Im1hcmdpbi10b3A6MTZweDtwYWRkaW5nLXRvcDoxNHB4O2JvcmRlci10b3A6MXB4IHNvbGlkIHZhcigtLWJvcmRlcik7ZGlzcGxheTpmbGV4O2dhcDoxMHB4O2ZsZXgtd3JhcDp3cmFwIj4ke2FjdGlvbkJ0bigncm9sZXNfcGFuZWwnLCdH4butaSBi4bqjbmcgY2jhu41uIHZhaSB0csOyIHbDoG8ga8OqbmgnLCdyb2xlcycpfSR7b2ZmSGludCgncm9sZXMnKX08L2Rpdj4KICAgIDwvZGl2PjwvZGl2PmA7CiAgfQoKICBpZihpZCA9PT0gImNvdW50aW5nIil7CiAgICBjb25zdCBjID0gZHJhZnQuY291bnRpbmc7CiAgICByZXR1cm4gaGVhZCArIGA8ZGl2IGNsYXNzPSJwYW5lbCI+PGRpdiBjbGFzcz0icGFuZWwtYm9keSI+CiAgICAgIDxkaXYgY2xhc3M9ImZpZWxkIj48bGFiZWw+S8OqbmggxJHhur9tIHPhu5E8L2xhYmVsPjxzZWxlY3QgY2xhc3M9InNlbGVjdCIgb25jaGFuZ2U9InVwZGF0ZUZpZWxkKCdjb3VudGluZycsJ2NoYW5uZWwnLHRoaXMudmFsdWUpIj4ke3NlbGVjdE9wdGlvbnMoQ0hBTk5FTFMsYy5jaGFubmVsKX08L3NlbGVjdD48L2Rpdj4KICAgICAgJHtzd1JvdygiQ2hvIHBow6lwIDEgbmfGsOG7nWkgxJHhur9tIGxpw6puIHRp4bq/cCIsICJU4bqvdCBu4bq/dSBtdeG7kW4gYuG6r3QgYnXhu5ljIMSR4buVaSBuZ8aw4budaSDhu58gbeG7l2kgbMaw4bujdCBz4buRLiIsICJjb3VudGluZyIsICJhbGxvd19zYW1lX3VzZXIiLCBjLmFsbG93X3NhbWVfdXNlcil9CiAgICAgICR7c3dSb3coIsSQ4bq3dCBs4bqhaSB24buBIDEga2hpIMSR4bq/bSBzYWkiLCAiVOG7sSDEkeG7mW5nIHJlc2V0IGNodeG7l2kga2hpIGPDsyB0aMOgbmggdmnDqm4gZ+G7rWkgc2FpIHPhu5EuIiwgImNvdW50aW5nIiwgInJlc2V0X29uX2ZhaWwiLCBjLnJlc2V0X29uX2ZhaWwpfQogICAgICAke3N3Um93KCJUaOG6oyBk4bqldSB4w6FjIG5o4bqtbiDEkcO6bmciLCAiVOG7sSDEkcOhbmggZOG6pXUgdsOgbyB0aW4gbmjhuq9uIGPDsyBjb24gc+G7kSBo4bujcCBs4buHLiIsICJjb3VudGluZyIsICJyZWFjdF9jaGVjayIsIGMucmVhY3RfY2hlY2spfQogICAgICA8ZGl2IHN0eWxlPSJtYXJnaW4tdG9wOjE2cHg7cGFkZGluZy10b3A6MTRweDtib3JkZXItdG9wOjFweCBzb2xpZCB2YXIoLS1ib3JkZXIpO2Rpc3BsYXk6ZmxleDtnYXA6MTBweDtmbGV4LXdyYXA6d3JhcCI+JHthY3Rpb25CdG4oJ2NvdW50aW5nX2d1aWRlJywnR+G7rWkgaMaw4bubbmcgZOG6q24gxJHhur9tIHPhu5EnLCdjb3VudGluZycpfSR7b2ZmSGludCgnY291bnRpbmcnKX08L2Rpdj4KICAgIDwvZGl2PjwvZGl2PmA7CiAgfQoKICBpZihpZCA9PT0gIndvcmRjaGFpbiIpewogICAgY29uc3QgdyA9IGRyYWZ0LndvcmRjaGFpbjsKICAgIHJldHVybiBoZWFkICsgYDxkaXYgY2xhc3M9InBhbmVsIj48ZGl2IGNsYXNzPSJwYW5lbC1ib2R5Ij4KICAgICAgPGRpdiBjbGFzcz0iZ3JpZC0yIj4KICAgICAgICA8ZGl2IGNsYXNzPSJmaWVsZCI+PGxhYmVsPkvDqm5oIG7hu5FpIHThu6s8L2xhYmVsPjxzZWxlY3QgY2xhc3M9InNlbGVjdCIgb25jaGFuZ2U9InVwZGF0ZUZpZWxkKCd3b3JkY2hhaW4nLCdjaGFubmVsJyx0aGlzLnZhbHVlKSI+JHtzZWxlY3RPcHRpb25zKENIQU5ORUxTLHcuY2hhbm5lbCl9PC9zZWxlY3Q+PC9kaXY+CiAgICAgICAgPGRpdiBjbGFzcz0iZmllbGQiPjxsYWJlbD5T4buRIHRp4bq/bmcgdOG7kWkgdGhp4buDdTwvbGFiZWw+PGlucHV0IGNsYXNzPSJpbnB1dCIgdHlwZT0ibnVtYmVyIiBtaW49IjIiIG1heD0iNCIgdmFsdWU9IiR7dy5taW5fbGVuZ3RofSIgb25pbnB1dD0idXBkYXRlRmllbGQoJ3dvcmRjaGFpbicsJ21pbl9sZW5ndGgnLE51bWJlcih0aGlzLnZhbHVlKSkiPjwvZGl2PgogICAgICA8L2Rpdj4KICAgICAgJHtzd1JvdygiQ2jhurduIGTDuW5nIGzhuqFpIHThu6sgY8WpIiwgIktow7RuZyBjaOG6pXAgbmjhuq1uIHThu6sgxJHDoyB4deG6pXQgaGnhu4duIHRyb25nIGPDuW5nIG3hu5l0IHbDsm5nIGNoxqFpLiIsICJ3b3JkY2hhaW4iLCAicHJldmVudF9yZXBlYXQiLCB3LnByZXZlbnRfcmVwZWF0KX0KICAgICAgJHtzd1JvdygiVOG7sSBt4bufIHbDsm5nIG3hu5tpIGtoaSBr4bq/dCB0aMO6YyIsICJLaOG7n2kgdOG6oW8gbOG6oWkgbMaw4bujdCBjaMahaSBt4bubaSBzYXUga2hpIGtow7RuZyBjw7JuIHThu6sgaOG7o3AgbOG7hy4iLCAid29yZGNoYWluIiwgImF1dG9fcmVzZXRfcm91bmQiLCB3LmF1dG9fcmVzZXRfcm91bmQpfQogICAgICA8ZGl2IHN0eWxlPSJtYXJnaW4tdG9wOjE2cHg7cGFkZGluZy10b3A6MTRweDtib3JkZXItdG9wOjFweCBzb2xpZCB2YXIoLS1ib3JkZXIpO2Rpc3BsYXk6ZmxleDtnYXA6MTBweDtmbGV4LXdyYXA6d3JhcCI+JHthY3Rpb25CdG4oJ3dvcmRjaGFpbl9ndWlkZScsJ0fhu61pIGjGsOG7m25nIGThuqtuIG7hu5FpIHThu6snLCd3b3JkY2hhaW4nKX0ke29mZkhpbnQoJ3dvcmRjaGFpbicpfTwvZGl2PgogICAgPC9kaXY+PC9kaXY+YDsKICB9CgogIGlmKGlkID09PSAicGFydG5lciIpewogICAgY29uc3QgcCA9IGRyYWZ0LnBhcnRuZXIgfHwgeyBjaGFubmVsOiIiLCBsaXN0X2NoYW5uZWw6IiIsIHNlcnZlcl9hZDoiIiwgdG90YWw6MCB9OwogICAgcmV0dXJuIGhlYWQgKyBgPGRpdiBjbGFzcz0icGFuZWwiPjxkaXYgY2xhc3M9InBhbmVsLWJvZHkiPgogICAgICA8ZGl2IGNsYXNzPSJncmlkLTIiPgogICAgICAgIDxkaXYgY2xhc3M9ImZpZWxkIj48bGFiZWw+S8OqbmggxJHEg25nIFBhcnRuZXI8L2xhYmVsPjxzZWxlY3QgY2xhc3M9InNlbGVjdCIgb25jaGFuZ2U9InVwZGF0ZUZpZWxkKCdwYXJ0bmVyJywnY2hhbm5lbCcsdGhpcy52YWx1ZSkiPiR7c2VsZWN0T3B0aW9ucyhDSEFOTkVMUyxwLmNoYW5uZWwpfTwvc2VsZWN0PjwvZGl2PgogICAgICAgIDxkaXYgY2xhc3M9ImZpZWxkIj48bGFiZWw+S8OqbmggZGFuaCBzw6FjaCBQYXJ0bmVyPC9sYWJlbD48c2VsZWN0IGNsYXNzPSJzZWxlY3QiIG9uY2hhbmdlPSJ1cGRhdGVGaWVsZCgncGFydG5lcicsJ2xpc3RfY2hhbm5lbCcsdGhpcy52YWx1ZSkiPiR7c2VsZWN0T3B0aW9ucyhDSEFOTkVMUyxwLmxpc3RfY2hhbm5lbCl9PC9zZWxlY3Q+PC9kaXY+CiAgICAgIDwvZGl2PgogICAgICA8ZGl2IGNsYXNzPSJmaWVsZCI+PGxhYmVsPk3huqt1IHF14bqjbmcgY8OhbyBtw6F5IGNo4bunIChTZXJ2ZXIgQWQpPC9sYWJlbD48dGV4dGFyZWEgY2xhc3M9ImlucHV0IiByb3dzPSI1IiBvbmlucHV0PSJ1cGRhdGVGaWVsZCgncGFydG5lcicsJ3NlcnZlcl9hZCcsdGhpcy52YWx1ZSkiPiR7ZXNjKHAuc2VydmVyX2FkfHwiIil9PC90ZXh0YXJlYT48L2Rpdj4KICAgICAgPGRpdiBzdHlsZT0ibWFyZ2luLXRvcDo4cHg7Y29sb3I6dmFyKC0tbXV0ZWQpO2ZvbnQtc2l6ZToxM3B4Ij5U4buVbmcgc+G7kSDEkeG7kWkgdMOhYyDEkcOjIGdoaSBuaOG6rW46IDxzdHJvbmcgc3R5bGU9ImNvbG9yOnZhcigtLXRleHQpIj4ke051bWJlcihwLnRvdGFsfHwwKX08L3N0cm9uZz48L2Rpdj4KICAgICAgPGRpdiBzdHlsZT0ibWFyZ2luLXRvcDoxNnB4O3BhZGRpbmctdG9wOjE0cHg7Ym9yZGVyLXRvcDoxcHggc29saWQgdmFyKC0tYm9yZGVyKTtkaXNwbGF5OmZsZXg7Z2FwOjEwcHg7ZmxleC13cmFwOndyYXAiPiR7YWN0aW9uQnRuKCdwYXJ0bmVyX3NlbmQnLCdH4butaSBt4bqrdSBxdeG6o25nIGPDoW8gdsOgbyBrw6puaCcsJ3BhcnRuZXInKX0ke29mZkhpbnQoJ3BhcnRuZXInKX08L2Rpdj4KICAgIDwvZGl2PjwvZGl2PmA7CiAgfQoKICBpZihpZCA9PT0gImdsb2JhbGNoYXQiKXsKICAgIGNvbnN0IGcgPSBkcmFmdC5nbG9iYWxjaGF0IHx8IHsgY2hhbm5lbDoiIiB9OwogICAgcmV0dXJuIGhlYWQgKyBgPGRpdiBjbGFzcz0icGFuZWwiPjxkaXYgY2xhc3M9InBhbmVsLWJvZHkiPgogICAgICA8ZGl2IGNsYXNzPSJmaWVsZCI+PGxhYmVsPkvDqm5oIGNoYXQgbGnDqm4gc2VydmVyPC9sYWJlbD48c2VsZWN0IGNsYXNzPSJzZWxlY3QiIG9uY2hhbmdlPSJ1cGRhdGVGaWVsZCgnZ2xvYmFsY2hhdCcsJ2NoYW5uZWwnLHRoaXMudmFsdWUpIj4ke3NlbGVjdE9wdGlvbnMoQ0hBTk5FTFMsZy5jaGFubmVsKX08L3NlbGVjdD48L2Rpdj4KICAgICAgPGRpdiBzdHlsZT0ibWFyZ2luLXRvcDoxNnB4O3BhZGRpbmctdG9wOjE0cHg7Ym9yZGVyLXRvcDoxcHggc29saWQgdmFyKC0tYm9yZGVyKTtkaXNwbGF5OmZsZXg7Z2FwOjEwcHg7ZmxleC13cmFwOndyYXAiPiR7YWN0aW9uQnRuKCdnbG9iYWxjaGF0X2FwcGx5Jywnw4FwIGThu6VuZyBrw6puaCBjaGF0IGxpw6puIHNlcnZlcicsJ2dsb2JhbGNoYXQnKX0ke29mZkhpbnQoJ2dsb2JhbGNoYXQnKX08L2Rpdj4KICAgIDwvZGl2PjwvZGl2PmA7CiAgfQoKICByZXR1cm4gaGVhZDsKfQoKZnVuY3Rpb24gcmVuZGVyVmlldygpewogIGNvbnN0IHJvb3QgPSBkb2N1bWVudC5nZXRFbGVtZW50QnlJZCgidmlld1Jvb3QiKTsKICByb290LmlubmVySFRNTCA9IGFjdGl2ZVBhZ2UgPT09ICJvdmVydmlldyIgPyByZW5kZXJPdmVydmlldygpIDogcmVuZGVyTW9kdWxlUGFnZShhY3RpdmVQYWdlKTsKICBpZihhY3RpdmVQYWdlID09PSAiYWZrIikgcmVmcmVzaEFma1ByZXZpZXcoKTsKfQpmdW5jdGlvbiByZW5kZXIoKXsKICByZW5kZXJHdWlsZFBpY2tlcigpOwogIHJlbmRlclNpZGViYXIoKTsKICByZW5kZXJCcmVhZGNydW1iKCk7CiAgcmVuZGVyVmlldygpOwp9CmZ1bmN0aW9uIHNob3dTY3JlZW4obmFtZSl7CiAgZG9jdW1lbnQuZ2V0RWxlbWVudEJ5SWQoInNjcmVlbi1sb2dpbiIpLmNsYXNzTGlzdC50b2dnbGUoImFjdGl2ZSIsIG5hbWUgPT09ICJsb2dpbiIpOwogIGRvY3VtZW50LmdldEVsZW1lbnRCeUlkKCJzY3JlZW4tcGlja2VyIikuY2xhc3NMaXN0LnRvZ2dsZSgiYWN0aXZlIiwgbmFtZSA9PT0gInBpY2tlciIpOwogIGRvY3VtZW50LmdldEVsZW1lbnRCeUlkKCJzY3JlZW4tYXBwIikuY2xhc3NMaXN0LnRvZ2dsZSgiYWN0aXZlIiwgbmFtZSA9PT0gImFwcCIpOwogIGlmKG5hbWUgIT09ICJhcHAiKSBkb2N1bWVudC5nZXRFbGVtZW50QnlJZCgic2F2ZUJhciIpLmNsYXNzTGlzdC5yZW1vdmUoInNob3ciKTsKfQpmdW5jdGlvbiBzdGFydERpc2NvcmRPQXV0aCgpeyB3aW5kb3cubG9jYXRpb24uaHJlZiA9IGFwaVVybCgiL2F1dGgvbG9naW4iKTsgfQphc3luYyBmdW5jdGlvbiBsb2dvdXQoKXsKICB0cnkgeyBhd2FpdCBmZXRjaChhcGlVcmwoIi9hdXRoL2xvZ291dCIpLCB7bWV0aG9kOiJQT1NUIiwgY3JlZGVudGlhbHM6ImluY2x1ZGUifSk7IH0gY2F0Y2goZSl7fQogIGF1dGhVc2VyID0gbnVsbDsgR1VJTERTID0gW107IHNldERpcnR5KGZhbHNlKTsgc2hvd1NjcmVlbigibG9naW4iKTsKfQpmdW5jdGlvbiBiYWNrVG9QaWNrZXIoKXsKICBpZihkaXJ0eSAmJiAhY29uZmlybSgiQuG6oW4gY8OzIHRoYXkgxJHhu5VpIGNoxrBhIGzGsHUuIFbhuqtuIHF1YXkgbOG6oWkgY2jhu41uIG3DoXkgY2jhu6c/IikpIHJldHVybjsKICBzZXREaXJ0eShmYWxzZSk7IHJlbmRlclBpY2tlcigpOyBzaG93U2NyZWVuKCJwaWNrZXIiKTsKfQphc3luYyBmdW5jdGlvbiBzZWxlY3RTZXJ2ZXIoaWQpewogIHN0b3JlLmd1aWxkSWQgPSBpZDsKICBDSEFOTkVMUyA9IFtdOyBST0xFUyA9IFtdOwogIHRyeSB7CiAgICBjb25zdCByID0gYXdhaXQgZmV0Y2goYXBpVXJsKGAvc2V0dXAvYXBpL2d1aWxkLyR7ZW5jb2RlVVJJQ29tcG9uZW50KGlkKX0vY29uZmlnYCksIHsgY3JlZGVudGlhbHM6ICJpbmNsdWRlIiB9KTsKICAgIGNvbnN0IGQgPSBhd2FpdCByLmpzb24oKTsKICAgIGlmKGQub2spewogICAgICBpZihBcnJheS5pc0FycmF5KGQuY2hhbm5lbHMpKSBDSEFOTkVMUyA9IGQuY2hhbm5lbHM7CiAgICAgIGlmKEFycmF5LmlzQXJyYXkoZC5yb2xlcykpIFJPTEVTID0gZC5yb2xlczsKICAgICAgc3RvcmUuZ3VpbGRzW2lkXSA9IG1lcmdlV2l0aERlZmF1bHRzKGQuY29uZmlnKTsKICAgIH0gZWxzZSB7CiAgICAgIHN0b3JlLmd1aWxkc1tpZF0gPSBERUZBVUxUX0NPTkZJRygpOwogICAgfQogIH0gY2F0Y2goZSl7CiAgICBzdG9yZS5ndWlsZHNbaWRdID0gREVGQVVMVF9DT05GSUcoKTsKICB9CiAgZHJhZnQgPSBjbG9uZShzdG9yZS5ndWlsZHNbaWRdKTsKICBhY3RpdmVFbWJlZElkID0gZHJhZnQuZW1iZWRzWzBdPy5pZCB8fCAicHJlc2V0LTEiOwogIGFjdGl2ZVBhZ2UgPSAib3ZlcnZpZXciOwogIHNldERpcnR5KGZhbHNlKTsKICByZW5kZXIoKTsKICBzaG93U2NyZWVuKCJhcHAiKTsKICB3aW5kb3cuc2Nyb2xsVG8oe3RvcDowfSk7Cn0KZnVuY3Rpb24gaW52aXRlQm90KGd1aWxkSWQpewogIGNvbnN0IHVybCA9IGBodHRwczovL2Rpc2NvcmQuY29tL2FwaS9vYXV0aDIvYXV0aG9yaXplP2NsaWVudF9pZD0ke2VuY29kZVVSSUNvbXBvbmVudChPQVVUSF9DTElFTlRfSUQpfSZwZXJtaXNzaW9ucz04JnNjb3BlPWJvdCUyMGFwcGxpY2F0aW9ucy5jb21tYW5kcyZndWlsZF9pZD0ke2VuY29kZVVSSUNvbXBvbmVudChndWlsZElkKX1gOwogIHdpbmRvdy5vcGVuKHVybCwgIl9ibGFuayIsICJub29wZW5lciIpOwogIHNob3dUb2FzdCgixJDDoyBt4bufIGxpw6puIGvhur90IG3hu51pIGJvdCBRdcOhbiBUcsOgIHbDoG8gbcOheSBjaOG7py4iKTsKfQpmdW5jdGlvbiByZW5kZXJQaWNrZXIoKXsKICBjb25zdCBxID0gKGRvY3VtZW50LmdldEVsZW1lbnRCeUlkKCJwaWNrZXJTZWFyY2giKT8udmFsdWUgfHwgIiIpLnRyaW0oKS50b0xvd2VyQ2FzZSgpOwogIGNvbnN0IGxpc3QgPSBHVUlMRFMuZmlsdGVyKGcgPT4gIXEgfHwgZy5uYW1lLnRvTG93ZXJDYXNlKCkuaW5jbHVkZXMocSkpOwogIGNvbnN0IGVsID0gZG9jdW1lbnQuZ2V0RWxlbWVudEJ5SWQoImd1aWxkR3JpZCIpOwogIGlmKCFlbCkgcmV0dXJuOwogIGlmKCFsaXN0Lmxlbmd0aCl7IGVsLmlubmVySFRNTCA9ICc8ZGl2IHN0eWxlPSJjb2xvcjp2YXIoLS1tdXRlZCk7Zm9udC1zaXplOjEzLjVweCI+S2jDtG5nIHTDrG0gdGjhuqV5IG3DoXkgY2jhu6cgbsOgbyBi4bqhbiBjw7MgcXV54buBbiBxdeG6o24gbMO9LjwvZGl2Pic7IHJldHVybjsgfQogIGVsLmlubmVySFRNTCA9IGxpc3QubWFwKGcgPT4gYDxkaXYgY2xhc3M9Imd1aWxkLWNhcmQiPgogICAgPGRpdiBjbGFzcz0iZ3VpbGQtcm93Ij4KICAgICAgJHtnLmljb25fdXJsID8gYDxpbWcgY2xhc3M9Imd1aWxkLWF2IiBzdHlsZT0ib2JqZWN0LWZpdDpjb3Zlcjtib3JkZXI6bm9uZSIgc3JjPSIke2VzYyhnLmljb25fdXJsKX0iIGFsdD0iIj5gIDogYDxkaXYgY2xhc3M9Imd1aWxkLWF2ICR7Zy5oYXNCb3Q/IiI6InVuaW52aXRlZCJ9Ij4ke2VzYyhnLmluaXRpYWxzKX08L2Rpdj5gfQogICAgICA8ZGl2IHN0eWxlPSJtaW4td2lkdGg6MCI+PGRpdiBjbGFzcz0iZ3VpbGQtbmFtZSI+JHtlc2MoZy5uYW1lKX08L2Rpdj48ZGl2IGNsYXNzPSJndWlsZC1zdWIiPiR7ZXNjKGcucm9sZSl9JHtnLm1lbWJlcnMgPyAiICZtaWRkb3Q7ICIgKyBnLm1lbWJlcnMudG9Mb2NhbGVTdHJpbmcoInZpLVZOIikgKyAiIHRow6BuaCB2acOqbiIgOiAiIn08L2Rpdj48L2Rpdj4KICAgIDwvZGl2PgogICAgPGRpdiBjbGFzcz0iZ3VpbGQtZm9vdCI+CiAgICAgIDxzcGFuIGNsYXNzPSJndWlsZC1iYWRnZSAke2cuaGFzQm90PyIiOiJvZmYifSI+JHtnLmhhc0JvdCA/ICJCb3QgxJHDoyB0aGFtIGdpYSIgOiAiQ2jGsGEgY8OzIGJvdCJ9PC9zcGFuPgogICAgICAke2cuaGFzQm90ID8gYDxidXR0b24gY2xhc3M9ImJ0biBidG4tcHJpbWFyeSBidG4tc20iIG9uY2xpY2s9InNlbGVjdFNlcnZlcignJHtlc2MoZy5pZCl9JykiPlF14bqjbiBsw708L2J1dHRvbj5gIDogYDxidXR0b24gY2xhc3M9ImJ0biBidG4tc20iIG9uY2xpY2s9Imludml0ZUJvdCgnJHtlc2MoZy5pZCl9JykiPk3hu51pIGJvdDwvYnV0dG9uPmB9CiAgICA8L2Rpdj4KICA8L2Rpdj5gKS5qb2luKCIiKTsKfQoKc2V0SW50ZXJ2YWwoKCk9PnsgY29uc3QgYyA9IGRvY3VtZW50LmdldEVsZW1lbnRCeUlkKCJsaXZlQ2xvY2siKTsgaWYoYykgYy50ZXh0Q29udGVudCA9IG5ldyBEYXRlKCkudG9Mb2NhbGVUaW1lU3RyaW5nKCJ2aS1WTiIsIHtob3VyMTI6ZmFsc2V9KTsgfSwgMTAwMCk7CgooYXN5bmMgZnVuY3Rpb24gYm9vdCgpewogIGNvbnN0IHBhcmFtcyA9IG5ldyBVUkxTZWFyY2hQYXJhbXMod2luZG93LmxvY2F0aW9uLnNlYXJjaCk7CiAgY29uc3QgZXJyID0gcGFyYW1zLmdldCgib2F1dGhfZXJyb3IiKTsKICBpZihlcnIpewogICAgY29uc3Qgbm90ZSA9IGRvY3VtZW50LmdldEVsZW1lbnRCeUlkKCJvYXV0aEVyck5vdGUiKTsKICAgIGlmKG5vdGUpIG5vdGUudGV4dENvbnRlbnQgPSAiTOG7l2kgT0F1dGgyOiAiICsgZXJyOwogICAgc2hvd1NjcmVlbigibG9naW4iKTsKICAgIHJldHVybjsKICB9CiAgdHJ5IHsKICAgIGNvbnN0IHIgPSBhd2FpdCBmZXRjaChhcGlVcmwoIi9hdXRoL21lIiksIHsgY3JlZGVudGlhbHM6ICJpbmNsdWRlIiB9KTsKICAgIGlmKCFyLm9rKXsgc2hvd1NjcmVlbigibG9naW4iKTsgcmV0dXJuOyB9CiAgICBjb25zdCBkID0gYXdhaXQgci5qc29uKCk7CiAgICBpZighZC5vayl7IHNob3dTY3JlZW4oImxvZ2luIik7IHJldHVybjsgfQogICAgYXV0aFVzZXIgPSBkLnVzZXI7CiAgICBHVUlMRFMgPSBkLmd1aWxkcyB8fCBbXTsKICAgIGRvY3VtZW50LmdldEVsZW1lbnRCeUlkKCJwaWNrZXJVc2VyTmFtZSIpLnRleHRDb250ZW50ID0gYXV0aFVzZXIudXNlcm5hbWU7CiAgICBkb2N1bWVudC5nZXRFbGVtZW50QnlJZCgic2JVc2VyIikudGV4dENvbnRlbnQgPSBhdXRoVXNlci51c2VybmFtZTsKICAgIGNvbnN0IGF2ID0gZG9jdW1lbnQuZ2V0RWxlbWVudEJ5SWQoInBpY2tlckF2Iik7CiAgICBjb25zdCBzYkF2ID0gZG9jdW1lbnQuZ2V0RWxlbWVudEJ5SWQoInNiQXYiKTsKICAgIGlmKGF1dGhVc2VyLmF2YXRhcl91cmwpewogICAgICBjb25zdCBpbWcgPSBgPGltZyBzcmM9IiR7ZXNjKGF1dGhVc2VyLmF2YXRhcl91cmwpfSIgc3R5bGU9IndpZHRoOjEwMCU7aGVpZ2h0OjEwMCU7b2JqZWN0LWZpdDpjb3ZlciIgYWx0PSIiPmA7CiAgICAgIGF2LmlubmVySFRNTCA9IGltZzsgc2JBdi5pbm5lckhUTUwgPSBpbWc7CiAgICB9IGVsc2UgewogICAgICBjb25zdCBjaCA9IChhdXRoVXNlci51c2VybmFtZSB8fCAiUSIpWzBdLnRvVXBwZXJDYXNlKCk7CiAgICAgIGF2LnRleHRDb250ZW50ID0gY2g7IHNiQXYudGV4dENvbnRlbnQgPSBjaDsKICAgIH0KICAgIHJlbmRlclBpY2tlcigpOwogICAgc2hvd1NjcmVlbigicGlja2VyIik7CiAgfSBjYXRjaChlKXsKICAgIHNob3dTY3JlZW4oImxvZ2luIik7CiAgfQp9KSgpOwo8L3NjcmlwdD4KPC9ib2R5Pgo8L2h0bWw+"

class DashboardCog(commands.Cog, name="Dashboard"):
    """Frontend web nội bộ đa năng (cổng 8081) bảo vệ bằng token riêng."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        if not hasattr(bot, "_start_time"):
            bot._start_time = time.time()
        self.token: str = os.getenv("BOT_DASH_TOKEN", "")
        self._runner: Optional[web.AppRunner] = None
        self._error: Optional[str] = None
        self._load_config()
        if not self.token:
            self.token = secrets.token_urlsafe(20)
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
        if os.path.exists(DASH_CONFIG_FILE):
            try:
                with open(DASH_CONFIG_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if not self.token and data.get("token"):
                    self.token = str(data["token"])
            except Exception:
                pass

    def _save_config(self):
        os.makedirs("json", exist_ok=True)
        try:
            with open(DASH_CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump({"token": self.token}, f, indent=2)
        except Exception:
            pass

    def _issue_otc(self, ttl: int = 60) -> str:
        otc = getattr(self, "_otc", None)
        if otc is None:
            otc = {}
            self._otc = otc
        now = time.time()
        for k in [k for k, exp in otc.items() if exp < now]:
            otc.pop(k, None)
        code = secrets.token_urlsafe(9)
        otc[code] = now + ttl
        return code

    def _check_auth(self, request: web.Request) -> bool:
        sid = request.cookies.get("qt_dash_sid", "")
        sids = self._get_dash_sids()
        if sid and sids.get(sid, 0) > time.time():
            return True
        provided = request.headers.get("X-Dash-Token", "").strip() or request.query.get("token", "").strip()
        return bool(provided) and secrets.compare_digest(provided, self.token)

    _PUBLIC_URL = "https://tailscale-termux.tail34c42f.ts.net"
    _DASH_SESS_FILE = os.path.join("json", "dash_sessions.json")

    def _get_dash_sids(self) -> dict:
        if not hasattr(self, "_dash_sids"):
            self._dash_sids = {}
            if os.path.isfile(self._DASH_SESS_FILE):
                try:
                    with open(self._DASH_SESS_FILE, "r", encoding="utf-8") as f:
                        d = json.load(f)
                    if isinstance(d, dict):
                        now = time.time()
                        self._dash_sids = {k: v for k, v in d.items() if v > now}
                except Exception:
                    pass
        return self._dash_sids

    def _save_dash_sids(self):
        try:
            os.makedirs("json", exist_ok=True)
            with open(self._DASH_SESS_FILE, "w", encoding="utf-8") as f:
                json.dump(self._get_dash_sids(), f)
        except Exception:
            pass

    def _private_url_text(self) -> str:
        ip = _get_local_ip()
        code = self._issue_otc(300)
        return (
            f"🔐 **Link Frontend Dashboard (mã 1 lần — hết hạn sau 5 phút)**\n"
            f"🌐 Vĩnh viễn: {self._PUBLIC_URL}/?code={code}\n"
            f"🏠 Nội bộ: http://{ip}:{DASH_PORT}/?code={code}\n"
            f"🔑 Code: `{code}`\n"
            f"-# Mở xong mã tự hủy và lưu đăng nhập 30 ngày."
        )

    def _get_gh_cog(self):
        return self.bot.get_cog("GitHubSyncCog") or self.bot.get_cog("GitHubSync") or self.bot.get_cog("github_sync")

    async def _read_json(self, request: web.Request) -> dict:
        try:
            body = await request.json()
            return body if isinstance(body, dict) else {}
        except Exception:
            return {}

    async def ep_index(self, request: web.Request) -> web.Response:
        code = request.query.get("code", "").strip()
        if code:
            otc = getattr(self, "_otc", {})
            exp = otc.get(code, 0)
            if exp > time.time():
                sids = getattr(self, "_dash_sids", None)
                if sids is None:
                    sids = {}
                    self._dash_sids = sids
                sid = secrets.token_urlsafe(24)
                sids[sid] = time.time() + 86400 * 3
                resp = web.HTTPFound("/")
                resp.set_cookie("qt_dash_sid", sid, httponly=True, samesite="Lax", max_age=86400 * 30)
                return resp
            return web.Response(text="401 — Mã 1 lần đã hết hạn hoặc đã sử dụng. Gõ t!frontend để lấy mã mới.", status=401)
        if not self._check_auth(request):
            return web.Response(
                text="401 Unauthorized — Lấy link mã 1 lần từ lệnh t!frontend hoặc /frontend.",
                status=401,
            )
        return web.Response(text=DASHBOARD_HTML, content_type="text/html")

    async def ep_state(self, request: web.Request) -> web.Response:
        if not self._check_auth(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        now = time.time()
        du = shutil.disk_usage(".")
        gh_cog = self._get_gh_cog()
        is_sharded = isinstance(self.bot, commands.AutoShardedBot)
        shards_info = []
        if is_sharded:
            lats = dict(getattr(self.bot, "latencies", []) or [])
            counts: dict[int, int] = {}
            for g in self.bot.guilds:
                sid = g.shard_id if g.shard_id is not None else 0
                counts[sid] = counts.get(sid, 0) + 1
            for sid in sorted(set(lats.keys()) | set(counts.keys())):
                shards_info.append({
                    "id": sid,
                    "ping_ms": round(lats.get(sid, 0.0) * 1000),
                    "guilds": counts.get(sid, 0),
                })

        return web.json_response({
            "ok": True,
            "bot": {
                "name": str(self.bot.user) if self.bot.user else None,
                "ping_ms": round(self.bot.latency * 1000),
                "uptime_seconds": int(now - getattr(self.bot, "_start_time", now)),
                "guilds": len(self.bot.guilds),
                "channels": sum(len(g.channels) for g in self.bot.guilds),
                "users": sum((g.member_count or 0) for g in self.bot.guilds),
                "cogs": len(self.bot.cogs),
                "commands": len(self.bot.commands),
                "sharded": is_sharded,
                "shard_count": self.bot.shard_count or 1,
                "shards": shards_info,
            },
            "system": {
                "os": f"{platform.system()} {platform.machine()}",
                "python": platform.python_version(),
                "discord_py": discord.__version__,
                "ram": _read_ram(),
                "disk": {
                    "free_gb": round(du.free / (1024 ** 3), 2),
                    "percent": round(du.used / du.total * 100.0, 1) if du.total else 0.0,
                },
            },
            "guilds": [
                {"id": str(g.id), "name": g.name, "member_count": g.member_count or 0}
                for g in self.bot.guilds
            ],
            "extensions": sorted(self.bot.extensions.keys()),
            "security": [
                {"file": fn, "exists": os.path.exists(fn) or os.path.exists(os.path.join("json", fn))}
                for fn in SENSITIVE_FILES
            ],
            "github": {
                "available": gh_cog is not None,
                "configured": bool(gh_cog and getattr(gh_cog, "_configured", lambda: False)()),
                "repo": getattr(gh_cog, "repo", "") if gh_cog else "",
                "branch": getattr(gh_cog, "branch", "") if gh_cog else "",
            },
        })

    async def ep_power(self, request: web.Request) -> web.Response:
        if not self._check_auth(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        body = await self._read_json(request)
        action = str(body.get("action", "")).lower()
        if action not in ("restart", "shutdown"):
            return web.json_response({"ok": False, "error": "invalid_action"}, status=400)

        async def _do_power():
            await asyncio.sleep(0.8)
            try:
                if hasattr(self.bot, "save_data"):
                    self.bot.save_data()
            except Exception:
                pass
            self.bot._restart_requested = (action == "restart")
            await self.bot.close()

        asyncio.create_task(_do_power())
        return web.json_response({"ok": True, "action": action})

    async def ep_wakelock(self, request: web.Request) -> web.Response:
        if not self._check_auth(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        body = await self._read_json(request)
        mode = str(body.get("mode", "on")).lower()
        cmd_name = "termux-wake-unlock" if mode in ("off", "unlock", "tat") else "termux-wake-lock"
        if not shutil.which(cmd_name):
            return web.json_response({"ok": False, "error": f"Không tìm thấy {cmd_name}"}, status=404)
        try:
            subprocess.run([cmd_name], check=False, timeout=5)
            return web.json_response({"ok": True, "message": f"Đã chạy {cmd_name}"})
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=500)

    async def ep_sync_slash(self, request: web.Request) -> web.Response:
        if not self._check_auth(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        try:
            synced = await self.bot.tree.sync()
            return web.json_response({"ok": True, "count": len(synced)})
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=500)

    async def ep_termux(self, request: web.Request) -> web.Response:
        if not self._check_auth(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        body = await self._read_json(request)
        cmd = str(body.get("cmd", "")).strip()
        if not cmd:
            return web.json_response({"ok": False, "error": "missing_cmd"}, status=400)
        try:
            proc = await asyncio.create_subprocess_shell(
                cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            try:
                stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=20.0)
            except asyncio.TimeoutError:
                proc.kill()
                return web.json_response({"ok": False, "error": "Quá thời gian 20 giây (đã dừng lệnh)."}, status=504)
            text = (stdout or b"").decode("utf-8", errors="replace")[:12000]
            return web.json_response({"ok": True, "code": proc.returncode, "output": text})
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=500)

    async def ep_finduser(self, request: web.Request) -> web.Response:
        if not self._check_auth(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        body = await self._read_json(request)
        raw = str(body.get("query", "")).strip()
        if not raw:
            return web.json_response({"ok": False, "error": "missing_query"}, status=400)

        results = []
        seen = set()

        def _pack(u: discord.abc.User):
            if u.id in seen:
                return
            seen.add(u.id)
            mutual = sum(1 for g in self.bot.guilds if g.get_member(u.id) is not None)
            results.append({
                "id": str(u.id),
                "name": u.name,
                "display_name": u.display_name,
                "bot": u.bot,
                "avatar": u.display_avatar.url if u.display_avatar else "",
                "mutual_count": mutual,
            })

        cleaned = raw.strip("<@!>")
        if cleaned.isdigit():
            u = self.bot.get_user(int(cleaned))
            if u is None:
                try:
                    u = await self.bot.fetch_user(int(cleaned))
                except discord.HTTPException:
                    u = None
            if u:
                _pack(u)
            return web.json_response({"ok": True, "users": results})

        q = raw.lower().lstrip("@")
        exact, partial = [], []
        checked = set()
        for g in self.bot.guilds:
            for m in g.members:
                if m.id in checked:
                    continue
                checked.add(m.id)
                fields = [m.name.lower(), (getattr(m, "global_name", None) or "").lower(), (m.nick or "").lower(), m.display_name.lower()]
                if q in fields:
                    exact.append(m)
                elif any(q in f for f in fields if f):
                    partial.append(m)
        for u in (exact + partial)[:15]:
            _pack(u)
        return web.json_response({"ok": True, "users": results})

    async def ep_runcmd(self, request: web.Request) -> web.Response:
        if not self._check_auth(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        body = await self._read_json(request)
        raw = str(body.get("command", "")).strip()
        if not raw:
            return web.json_response({"ok": False, "error": "missing_command"}, status=400)
        if raw.startswith(("t!", "t?", ".")):
            raw = raw[2:].strip() if raw.startswith(("t!", "t?")) else raw[1:].strip()
        if not raw:
            return web.json_response({"ok": False, "error": "empty_command"}, status=400)

        parts = raw.split(None, 1)
        cmd_name = parts[0].lower()
        cmd = self.bot.get_command(cmd_name)
        if cmd is None:
            return web.json_response({"ok": False, "error": f"Không tìm thấy lệnh '{cmd_name}'."}, status=404)

        send_real = bool(body.get("send_real", False))
        cid_raw = str(body.get("channel_id", "")).strip()
        channel = None
        if cid_raw.isdigit():
            channel = self.bot.get_channel(int(cid_raw))
        if channel is None:
            for g in self.bot.guilds:
                if g.text_channels:
                    channel = g.text_channels[0]
                    break
        if channel is None:
            return web.json_response({"ok": False, "error": "no_channel_available"}, status=404)

        owner_obj = channel.guild.get_member(OWNER_ID) or self.bot.get_user(OWNER_ID)
        if owner_obj is None:
            try:
                owner_obj = await self.bot.fetch_user(OWNER_ID)
            except discord.HTTPException:
                return web.json_response({"ok": False, "error": "owner_not_found"}, status=404)

        captured = []

        class _DashMsg:
            def __init__(self, ch, author, content):
                self.id = 0
                self.channel = ch
                self.guild = getattr(ch, "guild", None)
                self.author = author
                self.content = content
                self.attachments = []
                self.mentions = []
                self.role_mentions = []
                self.channel_mentions = []
                self.mention_everyone = False
                self.reference = None
                self.created_at = discord.utils.utcnow()
                self._state = ch._state

            async def reply(self, content=None, **kwargs):
                return await _capture_send(content, **kwargs)

            async def delete(self, **kwargs):
                return None

            async def add_reaction(self, *args, **kwargs):
                return None

        async def _capture_send(content=None, **kwargs):
            parts_out = []
            if content:
                parts_out.append(str(content))
            emb = kwargs.get("embed")
            if isinstance(emb, discord.Embed):
                if emb.title:
                    parts_out.append(f"[{emb.title}]")
                if emb.description:
                    parts_out.append(emb.description)
                for f in emb.fields:
                    parts_out.append(f"• {f.name}: {f.value}")
            captured.append("\n".join(parts_out))
            if send_real:
                return await channel.send(content=content, **kwargs)
            return _DashMsg(channel, self.bot.user, str(content or ""))

        fake_msg = _DashMsg(channel, owner_obj, f"t!{raw}")
        ctx = await self.bot.get_context(fake_msg)
        ctx.send = _capture_send
        ctx.reply = _capture_send
        ctx.typing = lambda: _NullAsyncCM()

        class _NullAsyncCM:
            async def __aenter__(self):
                return None
            async def __aexit__(self, *args):
                return False

        try:
            await self.bot.invoke(ctx)
        except Exception as e:
            return web.json_response({"ok": False, "error": f"{type(e).__name__}: {e}"}, status=500)

        return web.json_response({"ok": True, "output": "\n\n".join(captured).strip()})

    async def ep_apply(self, request: web.Request) -> web.Response:
        if not self._check_auth(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        reader = await request.multipart()
        saved, reloaded, failed, skipped = [], [], [], []
        while True:
            part = await reader.next()
            if part is None:
                break
            if part.name != "file" or not part.filename:
                continue
            fname = os.path.basename(part.filename)
            raw = await part.read(decode=False)
            low = fname.lower()

            if low.endswith(".zip"):
                try:
                    zf = zipfile.ZipFile(io.BytesIO(raw))
                except Exception as e:
                    failed.append(f"{fname}: zip không hợp lệ ({e})")
                    continue
                with zf:
                    for info in zf.infolist():
                        if info.is_dir():
                            continue
                        rel = os.path.normpath(info.filename).lstrip("/\\")
                        if rel.startswith("..") or os.path.isabs(rel) or rel.lower().endswith(".json"):
                            skipped.append(info.filename)
                            continue
                        os.makedirs(os.path.dirname(rel) or ".", exist_ok=True)
                        with open(rel, "wb") as f:
                            f.write(zf.read(info.filename))
                        saved.append(rel)
                        if rel.startswith("cogs" + os.sep) and rel.endswith(".py"):
                            ext = "cogs." + os.path.splitext(os.path.basename(rel))[0]
                            try:
                                if ext in self.bot.extensions:
                                    await self.bot.reload_extension(ext)
                                else:
                                    await self.bot.load_extension(ext)
                                reloaded.append(ext)
                            except Exception as e:
                                failed.append(f"{ext} ({e})")
            elif low.endswith(".py"):
                rel = os.path.join("cogs", fname)
                os.makedirs("cogs", exist_ok=True)
                with open(rel, "wb") as f:
                    f.write(raw)
                saved.append(rel)
                ext = "cogs." + os.path.splitext(fname)[0]
                try:
                    if ext in self.bot.extensions:
                        await self.bot.reload_extension(ext)
                    else:
                        await self.bot.load_extension(ext)
                    reloaded.append(ext)
                except Exception as e:
                    failed.append(f"{ext} ({e})")
            else:
                skipped.append(fname)

        if not saved and not failed and not skipped:
            return web.json_response({"ok": False, "error": "Chưa nhận được file nào."}, status=400)
        return web.json_response({
            "ok": True,
            "saved": saved,
            "reloaded": reloaded,
            "failed": failed,
            "skipped": skipped,
        })

    async def ep_reload(self, request: web.Request) -> web.Response:
        if not self._check_auth(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        body = await self._read_json(request)
        target = str(body.get("cog", "")).strip()
        if not target:
            return web.json_response({"ok": False, "error": "missing_cog"}, status=400)
        if target.lower() == "all":
            ok, fail = [], []
            for ext in list(self.bot.extensions.keys()):
                try:
                    await self.bot.reload_extension(ext)
                    ok.append(ext)
                except Exception as e:
                    fail.append(f"{ext}: {e}")
            return web.json_response({"ok": True, "reloaded": ok, "failed": fail})
        ext = target if target.startswith("cogs.") else f"cogs.{target}"
        try:
            if ext in self.bot.extensions:
                await self.bot.reload_extension(ext)
            else:
                await self.bot.load_extension(ext)
            return web.json_response({"ok": True, "extension": ext})
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=500)

    def _do_reload_bot_data(self) -> tuple[bool, str]:
        fn = getattr(self.bot, "load_data", None)
        if not callable(fn):
            return False, "bot.load_data() chưa có trên main.py"
        fn()
        eco = getattr(self.bot, "economy", None)
        n_eco = len(eco) if isinstance(eco, dict) else 0
        return True, f"Đã nạp lại bot_data.json ({n_eco} tài khoản economy)."

    async def ep_reload_data(self, request: web.Request) -> web.Response:
        if not self._check_auth(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        try:
            fn = getattr(self.bot, "load_data", None)
            if not callable(fn):
                return web.json_response({"ok": False, "error": "bot.load_data() chưa có trên main.py"}, status=400)
            res = fn()
            if asyncio.iscoroutine(res):
                await res
            eco = getattr(self.bot, "economy", None)
            n_eco = len(eco) if isinstance(eco, dict) else 0
            return web.json_response({
                "ok": True,
                "economy_count": n_eco,
                "message": f"Đã nạp lại bot_data.json ({n_eco} tài khoản economy).",
            })
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=500)

    async def ep_cog_action(self, request: web.Request) -> web.Response:
        if not self._check_auth(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        body = await self._read_json(request)
        ext = str(body.get("ext", "")).strip()
        action = str(body.get("action", "reload")).lower()
        if not ext:
            return web.json_response({"ok": False, "error": "missing_ext"}, status=400)
        if not ext.startswith("cogs."):
            ext = f"cogs.{ext}"
        try:
            if action == "unload":
                await self.bot.unload_extension(ext)
            else:
                await self.bot.reload_extension(ext)
            return web.json_response({"ok": True, "ext": ext, "action": action})
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=500)

    async def ep_presence(self, request: web.Request) -> web.Response:
        if not self._check_auth(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        body = await self._read_json(request)
        st_map = {"online": discord.Status.online, "idle": discord.Status.idle, "dnd": discord.Status.dnd}
        status = st_map.get(str(body.get("status", "online")).lower(), discord.Status.online)
        act_type = str(body.get("type", "streaming")).lower()
        text = str(body.get("text", "")).strip()
        activity = None
        if text:
            if act_type == "streaming":
                activity = discord.Streaming(name=text, url="https://www.twitch.tv/discord")
            elif act_type == "listening":
                activity = discord.Activity(type=discord.ActivityType.listening, name=text)
            elif act_type == "watching":
                activity = discord.Activity(type=discord.ActivityType.watching, name=text)
            else:
                activity = discord.Game(name=text)
        await self.bot.change_presence(status=status, activity=activity)
        return web.json_response({"ok": True})

    async def ep_send(self, request: web.Request) -> web.Response:
        if not self._check_auth(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        body = await self._read_json(request)
        target_type = str(body.get("target_type", "channel")).lower()
        tid = str(body.get("target_id", "")).strip()
        content = str(body.get("content", "")).strip()
        if not tid.isdigit() or not content:
            return web.json_response({"ok": False, "error": "missing_target_or_content"}, status=400)
        try:
            if target_type == "dm":
                u = self.bot.get_user(int(tid)) or await self.bot.fetch_user(int(tid))
                await u.send(content[:2000])
            else:
                ch = self.bot.get_channel(int(tid)) or await self.bot.fetch_channel(int(tid))
                await ch.send(content[:2000])
            return web.json_response({"ok": True})
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=500)

    async def ep_guild_detail(self, request: web.Request) -> web.Response:
        if not self._check_auth(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        gid = request.match_info.get("guild_id", "")
        g = self.bot.get_guild(int(gid)) if gid.isdigit() else None
        if not g:
            return web.json_response({"ok": False, "error": "guild_not_found"}, status=404)
        return web.json_response({
            "ok": True,
            "name": g.name,
            "channels": [{"id": str(c.id), "name": c.name, "type": str(c.type)} for c in g.channels],
            "roles": [
                {"id": str(r.id), "name": r.name, "members": len(r.members)}
                for r in sorted(g.roles, key=lambda x: x.position, reverse=True)
            ],
        })

    async def ep_create_channel(self, request: web.Request) -> web.Response:
        if not self._check_auth(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        body = await self._read_json(request)
        gid = str(body.get("guild_id", "")).strip()
        name = str(body.get("name", "")).strip()
        ctype = str(body.get("type", "text")).lower()
        cat_raw = str(body.get("category_id", "")).strip()
        g = self.bot.get_guild(int(gid)) if gid.isdigit() else None
        if not g or not name:
            return web.json_response({"ok": False, "error": "missing_guild_or_name"}, status=400)
        cat = g.get_channel(int(cat_raw)) if cat_raw.isdigit() else None
        if cat is not None and not isinstance(cat, discord.CategoryChannel):
            cat = None
        try:
            if ctype == "voice":
                ch = await g.create_voice_channel(name=name, category=cat)
            elif ctype == "category":
                ch = await g.create_category(name=name)
            else:
                ch = await g.create_text_channel(name=name, category=cat)
            return web.json_response({"ok": True, "id": str(ch.id), "name": ch.name})
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=500)

    async def ep_lockdown(self, request: web.Request) -> web.Response:
        if not self._check_auth(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        body = await self._read_json(request)
        gid = str(body.get("guild_id", "")).strip()
        g = self.bot.get_guild(int(gid)) if gid.isdigit() else None
        if not g:
            return web.json_response({"ok": False, "error": "guild_not_found"}, status=404)
        owner = g.get_member(OWNER_ID) or (g.get_member(self.bot.owner_id) if self.bot.owner_id else None)
        ok, fail = 0, 0
        for ch in g.channels:
            try:
                ow = ch.overwrites_for(g.default_role)
                ow.view_channel = False
                await ch.set_permissions(g.default_role, overwrite=ow)
                await ch.set_permissions(g.me, view_channel=True)
                if owner:
                    await ch.set_permissions(owner, view_channel=True)
                ok += 1
            except Exception:
                fail += 1
            await asyncio.sleep(0.25)
        return web.json_response({"ok": True, "locked": ok, "failed": fail})

    async def ep_messages(self, request: web.Request) -> web.Response:
        if not self._check_auth(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        cid = request.match_info.get("channel_id", "")
        if not cid.isdigit():
            return web.json_response({"ok": False, "error": "invalid_channel"}, status=400)
        try:
            limit = max(1, min(50, int(request.query.get("limit", "15"))))
        except ValueError:
            limit = 15
        try:
            ch = self.bot.get_channel(int(cid)) or await self.bot.fetch_channel(int(cid))
            msgs = []
            async for m in ch.history(limit=limit):
                msgs.append({"id": str(m.id), "author": str(m.author), "content": m.content})
            return web.json_response({"ok": True, "messages": msgs})
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=500)

    async def ep_delete_message(self, request: web.Request) -> web.Response:
        if not self._check_auth(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        cid = request.match_info.get("channel_id", "")
        mid = request.match_info.get("message_id", "")
        try:
            ch = self.bot.get_channel(int(cid)) or await self.bot.fetch_channel(int(cid))
            msg = await ch.fetch_message(int(mid))
            await msg.delete()
            return web.json_response({"ok": True})
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=500)

    async def ep_purge(self, request: web.Request) -> web.Response:
        if not self._check_auth(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        cid = request.match_info.get("channel_id", "")
        body = await self._read_json(request)
        limit = max(1, min(50, int(body.get("limit", 10))))
        try:
            ch = self.bot.get_channel(int(cid)) or await self.bot.fetch_channel(int(cid))
            deleted = await ch.purge(limit=limit)
            return web.json_response({"ok": True, "deleted": len(deleted)})
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=500)

    async def ep_github_backup(self, request: web.Request) -> web.Response:
        if not self._check_auth(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        gh = self._get_gh_cog()
        if not gh:
            return web.json_response({"ok": False, "error": "github_sync_not_loaded"}, status=404)
        try:
            uploaded, failed, skipped, note = await gh.run_full_backup(reason="Dashboard backup")
            return web.json_response({
                "ok": True, "uploaded": uploaded, "failed": failed, "skipped": skipped, "note": note
            })
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=500)

    async def ep_github_cleanjson(self, request: web.Request) -> web.Response:
        if not self._check_auth(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        gh = self._get_gh_cog()
        if not gh:
            return web.json_response({"ok": False, "error": "github_sync_not_loaded"}, status=404)
        try:
            deleted, failed, note, _ = await gh.delete_all_json_on_github()
            return web.json_response({"ok": True, "deleted": deleted, "failed": failed, "note": note})
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=500)

    def _is_port_open(self, port: int = 8082) -> bool:
        import socket as _sock
        with _sock.socket(_sock.AF_INET, _sock.SOCK_STREAM) as s:
            s.settimeout(0.25)
            return s.connect_ex(("127.0.0.1", port)) == 0

    async def ep_vscode_status(self, request: web.Request) -> web.Response:
        if not self._check_auth(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        running = self._is_port_open(8082)
        return web.json_response({"ok": True, "running": running, "url": "http://127.0.0.1:8082"})

    async def ep_vscode_toggle(self, request: web.Request) -> web.Response:
        if not self._check_auth(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        body = await self._read_json(request)
        action = str(body.get("action", "toggle")).strip().lower()
        running = self._is_port_open(8082)
        if action == "toggle":
            action = "stop" if running else "start"

        import subprocess as _sp
        if action == "start":
            if running:
                return web.json_response({"ok": True, "running": True, "message": "VS Code đang chạy sẵn ở cổng 8082."})
            try:
                cwd = os.getcwd()
                proc = _sp.Popen(
                    ["code-server", "--bind-addr", "127.0.0.1:8082", cwd],
                    stdout=_sp.DEVNULL,
                    stderr=_sp.DEVNULL,
                    start_new_session=True,
                )
                self._vscode_proc = proc
                await asyncio.sleep(1.0)
                ok = self._is_port_open(8082)
                return web.json_response({
                    "ok": True,
                    "running": ok,
                    "message": "Đã bật VS Code tại http://127.0.0.1:8082." if ok else "Đã gửi lệnh bật code-server, chờ vài giây rồi bấm Kiểm tra.",
                })
            except FileNotFoundError:
                return web.json_response({"ok": False, "error": "Chưa cài code-server trên Termux."}, status=400)
            except Exception as e:
                return web.json_response({"ok": False, "error": str(e)}, status=500)

        if action == "stop":
            proc = getattr(self, "_vscode_proc", None)
            if proc is not None and proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=3)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
            self._vscode_proc = None
            if self._is_port_open(8082):
                try:
                    _sp.run(["pkill", "-f", "code-server.*8082"], stdout=_sp.DEVNULL, stderr=_sp.DEVNULL)
                    await asyncio.sleep(0.5)
                except Exception:
                    pass
            return web.json_response({
                "ok": True,
                "running": self._is_port_open(8082),
                "message": "Đã tắt VS Code (code-server) để tiết kiệm RAM và pin.",
            })

        return web.json_response({"ok": False, "error": f"Hành động không hợp lệ: {action}"}, status=400)

    async def ep_reset_token(self, request: web.Request) -> web.Response:
        if not self._check_auth(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        self.token = secrets.token_urlsafe(20)
        self._save_config()
        return web.json_response({"ok": True})

    _SENSITIVE_JSON = {"mail_accounts.json", "dashboard_config.json", "bot_api_config.json", "oauth_config.json"}

    async def ep_commands(self, request: web.Request) -> web.Response:
        if not self._check_auth(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        cmds = []
        for c in sorted(self.bot.commands, key=lambda x: ((x.cog_name or "Khác"), x.name)):
            if not c.enabled:
                continue
            help_txt = (c.short_doc or c.help or "").strip().splitlines()[0] if (c.short_doc or c.help) else ""
            cmds.append({
                "name": c.name,
                "aliases": list(c.aliases),
                "signature": c.signature or "",
                "help": help_txt,
                "cog": c.cog_name or "Khác",
                "hidden": bool(c.hidden),
            })
        slash = []
        try:
            for sc in self.bot.tree.get_commands():
                slash.append({
                    "name": sc.name,
                    "description": getattr(sc, "description", "") or "",
                })
        except Exception:
            pass
        return web.json_response({"ok": True, "commands": cmds, "slash_commands": slash})

    async def ep_json_files(self, request: web.Request) -> web.Response:
        if not self._check_auth(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        json_dir = "json"
        files = []
        if os.path.isdir(json_dir):
            for name in sorted(os.listdir(json_dir)):
                if not name.endswith(".json"):
                    continue
                fp = os.path.join(json_dir, name)
                if not os.path.isfile(fp):
                    continue
                files.append({
                    "name": name,
                    "size": os.path.getsize(fp),
                    "sensitive": name in self._SENSITIVE_JSON,
                })
        return web.json_response({"ok": True, "files": files})

    async def ep_json_get(self, request: web.Request) -> web.Response:
        if not self._check_auth(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        name = os.path.basename(request.match_info.get("name", ""))
        if not name.endswith(".json"):
            return web.json_response({"ok": False, "error": "invalid_name"}, status=400)
        if name in self._SENSITIVE_JSON:
            return web.json_response({"ok": False, "error": "File bảo mật bị khoá không cho xem qua web."}, status=403)
        fp = os.path.join("json", name)
        if not os.path.isfile(fp):
            return web.json_response({"ok": False, "error": "not_found"}, status=404)
        try:
            with open(fp, "r", encoding="utf-8") as f:
                raw = f.read()
            try:
                raw = json.dumps(json.loads(raw), indent=2, ensure_ascii=False)
            except Exception:
                pass
            return web.json_response({"ok": True, "name": name, "content": raw, "size": os.path.getsize(fp)})
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=500)

    async def ep_json_save(self, request: web.Request) -> web.Response:
        if not self._check_auth(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        name = os.path.basename(request.match_info.get("name", ""))
        if not name.endswith(".json"):
            return web.json_response({"ok": False, "error": "invalid_name"}, status=400)
        if name in self._SENSITIVE_JSON:
            return web.json_response({"ok": False, "error": "File bảo mật bị khoá không cho sửa qua web."}, status=403)
        body = await self._read_json(request)
        content = body.get("content", "")
        if not isinstance(content, str):
            return web.json_response({"ok": False, "error": "invalid_content"}, status=400)
        try:
            parsed = json.loads(content)
        except Exception as e:
            return web.json_response({"ok": False, "error": f"JSON lỗi: {e}"}, status=400)
        os.makedirs("json", exist_ok=True)
        fp = os.path.join("json", name)
        try:
            if os.path.isfile(fp):
                shutil.copy2(fp, fp + ".bak")
            with open(fp, "w", encoding="utf-8") as f:
                json.dump(parsed, f, indent=2, ensure_ascii=False)
            return web.json_response({"ok": True, "name": name, "size": os.path.getsize(fp)})
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=500)

    async def ep_snapshot(self, request: web.Request) -> web.Response:
        if not self._check_auth(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        cid = request.match_info.get("channel_id", "")
        if not cid.isdigit():
            return web.json_response({"ok": False, "error": "invalid_channel"}, status=400)
        try:
            limit = max(1, min(40, int(request.query.get("limit", "15"))))
        except ValueError:
            limit = 15
        try:
            ch = self.bot.get_channel(int(cid)) or await self.bot.fetch_channel(int(cid))
            msgs = []
            async for m in ch.history(limit=limit):
                color = "#f2f3f5"
                if isinstance(m.author, discord.Member) and m.author.color and m.author.color.value:
                    color = f"#{m.author.color.value:06x}"
                reply_to = None
                if m.reference and isinstance(m.reference.resolved, discord.Message):
                    rm = m.reference.resolved
                    reply_to = {"author": rm.author.display_name, "content": rm.clean_content[:120]}
                atts = []
                for a in m.attachments:
                    ct = (a.content_type or "").lower()
                    is_img = ct.startswith("image/") or a.filename.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".gif"))
                    atts.append({"url": a.url, "filename": a.filename, "is_image": is_img})
                embeds = []
                for em in m.embeds:
                    ec = f"#{em.color.value:06x}" if (em.color and em.color.value) else "#5865f2"
                    embeds.append({"title": em.title or "", "description": (em.description or "")[:600], "color": ec})
                reacts = [{"emoji": str(r.emoji), "count": r.count} for r in m.reactions[:8]]
                av = m.author.display_avatar.replace(size=128).url if m.author.display_avatar else ""
                msgs.append({
                    "id": str(m.id),
                    "author_name": m.author.display_name,
                    "username": str(m.author),
                    "author_id": str(m.author.id),
                    "bot": bool(m.author.bot),
                    "avatar_url": av,
                    "role_color": color,
                    "timestamp": m.created_at.strftime("%H:%M %d/%m/%Y"),
                    "content": m.clean_content or "",
                    "reply_to": reply_to,
                    "attachments": atts,
                    "embeds": embeds,
                    "reactions": reacts,
                })
            msgs.reverse()
            g = getattr(ch, "guild", None)
            return web.json_response({
                "ok": True,
                "guild": {"name": g.name if g else "DM", "icon": g.icon.url if (g and g.icon) else ""},
                "channel": {"id": str(ch.id), "name": getattr(ch, "name", str(ch.id))},
                "captured_at": time.strftime("%H:%M:%S %d/%m/%Y"),
                "messages": msgs,
            })
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=500)

    async def ep_img_proxy(self, request: web.Request) -> web.Response:
        if not self._check_auth(request):
            return web.Response(status=401, text="unauthorized")
        url = request.query.get("url", "").strip()
        if not url.startswith(("https://cdn.discordapp.com/", "https://media.discordapp.net/")):
            return web.Response(status=403, text="blocked host")
        try:
            import aiohttp
            async with aiohttp.ClientSession() as sess:
                async with sess.get(url, timeout=aiohttp.ClientTimeout(total=8)) as resp:
                    if resp.status != 200:
                        return web.Response(status=resp.status)
                    data = await resp.read()
                    ct = resp.headers.get("Content-Type", "image/png")
                    return web.Response(body=data, content_type=ct.split(";")[0])
        except Exception:
            return web.Response(status=502)

    async def ep_server_page(self,r):
        return web.HTTPFound("https://discord.gg/bF66fabeCU")
    async def ep_invite_page(self,r):
        return web.HTTPFound("https://discord.com/oauth2/authorize?client_id=1290897150968074311&permissions=8&scope=bot")
    async def _pv(self,q,fn):
        c=self.bot.get_cog("PreviewCog")
        return await getattr(c,fn)(q) if c else web.Response(text="PreviewCog off",status=503)

    async def ep_setup_page(self, request: web.Request) -> web.Response:
        """Trang web độc lập /setup trên cùng domain/port với Dashboard."""
        html = _b64_mod.b64decode(_SETUP_PAGE_B64).decode("utf-8")
        return web.Response(text=html, content_type="text/html")

    _OAUTH_CFG_FILE = os.path.join("json", "oauth_config.json")
    _SETUP_CFG_FILE = os.path.join("json", "server_setup.json")
    _DEFAULT_CLIENT_ID = "1290897150968074311"

    _OAUTH_SESS_FILE = os.path.join("json", "oauth_sessions.json")

    def _get_oauth_sessions(self) -> dict:
        if not hasattr(self, "_oauth_sessions"):
            self._oauth_sessions = {}
            if os.path.isfile(self._OAUTH_SESS_FILE):
                try:
                    with open(self._OAUTH_SESS_FILE, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    if isinstance(data, dict):
                        now = time.time()
                        self._oauth_sessions = {k: v for k, v in data.items() if now - v.get("created", 0) < 86400 * 30}
                except Exception:
                    pass
        return self._oauth_sessions

    def _save_oauth_sessions(self):
        try:
            os.makedirs("json", exist_ok=True)
            with open(self._OAUTH_SESS_FILE, "w", encoding="utf-8") as f:
                json.dump(self._get_oauth_sessions(), f, ensure_ascii=False)
        except Exception:
            pass

    def _load_oauth_cfg(self) -> dict:
        cfg = {"client_id": self._DEFAULT_CLIENT_ID, "client_secret": "", "redirect_uri": ""}
        if os.path.isfile(self._OAUTH_CFG_FILE):
            try:
                with open(self._OAUTH_CFG_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    cfg.update(data)
            except Exception:
                pass
        return cfg

    def _redirect_uri_for(self, request: web.Request, cfg: dict) -> str:
        if cfg.get("redirect_uri"):
            return str(cfg["redirect_uri"]).strip()
        proto = request.headers.get("X-Forwarded-Proto") or request.scheme
        if proto not in ("http", "https"):
            proto = request.scheme
        return f"{proto}://{request.host}/auth/callback"

    def _get_session(self, request: web.Request):
        sid = request.cookies.get("qt_setup_sid", "")
        if not sid:
            return None
        return self._get_oauth_sessions().get(sid)

    async def ep_auth_login(self, request: web.Request) -> web.Response:
        cfg = self._load_oauth_cfg()
        redir = self._redirect_uri_for(request, cfg)
        import urllib.parse
        qs = urllib.parse.urlencode({
            "client_id": cfg.get("client_id") or self._DEFAULT_CLIENT_ID,
            "redirect_uri": redir,
            "response_type": "code",
            "scope": "identify guilds",
        })
        return web.HTTPFound("https://discord.com/api/oauth2/authorize?" + qs)

    async def ep_auth_callback(self, request: web.Request) -> web.Response:
        """Đổi mã code OAuth2 lấy token thật, lưu session cookie HttpOnly và chuyển về /setup."""
        err = request.query.get("error", "").strip()
        if err:
            return web.HTTPFound(f"/setup?oauth_error={err}")
        code = request.query.get("code", "").strip()
        if not code:
            return web.HTTPFound("/setup?oauth_error=missing_code")

        cfg = self._load_oauth_cfg()
        client_id = str(cfg.get("client_id") or self._DEFAULT_CLIENT_ID).strip()
        client_secret = str(cfg.get("client_secret") or "").strip()
        if not client_secret:
            return web.HTTPFound("/setup?oauth_error=oauth_not_configured")
        redir = self._redirect_uri_for(request, cfg)

        try:
            import aiohttp
            async with aiohttp.ClientSession() as sess:
                async with sess.post(
                    "https://discord.com/api/oauth2/token",
                    data={
                        "client_id": client_id,
                        "client_secret": client_secret,
                        "grant_type": "authorization_code",
                        "code": code,
                        "redirect_uri": redir,
                    },
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                    timeout=aiohttp.ClientTimeout(total=12),
                ) as tr:
                    tdata = await tr.json()
                    if tr.status != 200 or not tdata.get("access_token"):
                        return web.HTTPFound(f"/setup?oauth_error={tdata.get('error', 'token_exchange_failed')}")
                tok = tdata["access_token"]
                hdrs = {"Authorization": f"Bearer {tok}"}
                async with sess.get("https://discord.com/api/users/@me", headers=hdrs, timeout=aiohttp.ClientTimeout(total=10)) as ur:
                    u = await ur.json()
                async with sess.get("https://discord.com/api/users/@me/guilds", headers=hdrs, timeout=aiohttp.ClientTimeout(total=10)) as gr:
                    raw_guilds = await gr.json()
        except Exception as e:
            return web.HTTPFound(f"/setup?oauth_error={type(e).__name__}")

        if not isinstance(raw_guilds, list):
            raw_guilds = []

        manageable = []
        for g in raw_guilds:
            try:
                perms = int(g.get("permissions", 0))
            except Exception:
                perms = 0
            is_owner = bool(g.get("owner"))
            can_manage = is_owner or ((perms & 0x8) == 0x8) or ((perms & 0x20) == 0x20)
            if not can_manage:
                continue
            gid = str(g.get("id", ""))
            bot_g = self.bot.get_guild(int(gid)) if gid.isdigit() else None
            icon = g.get("icon")
            icon_url = f"https://cdn.discordapp.com/icons/{gid}/{icon}.png?size=128" if icon else ""
            name = g.get("name", "Server")
            initials = "".join([w[0] for w in name.split()[:2]]).upper() or "S"
            manageable.append({
                "id": gid,
                "name": name,
                "initials": initials,
                "icon_url": icon_url,
                "role": "Owner" if is_owner else ("Quản trị viên" if (perms & 0x8) else "Quản lý máy chủ"),
                "members": bot_g.member_count if (bot_g and bot_g.member_count) else 0,
                "channels": len(bot_g.text_channels) if bot_g else 0,
                "hasBot": bot_g is not None,
            })
        manageable.sort(key=lambda x: (not x["hasBot"], x["name"].lower()))

        uid = str(u.get("id", ""))
        uav = u.get("avatar")
        user_info = {
            "id": uid,
            "username": u.get("global_name") or u.get("username") or "User",
            "avatar_url": f"https://cdn.discordapp.com/avatars/{uid}/{uav}.png?size=128" if uav else "",
        }
        sid = secrets.token_urlsafe(32)
        self._get_oauth_sessions()[sid] = {"user": user_info, "guilds": manageable, "created": time.time()}
        self._save_oauth_sessions()
        proto = request.headers.get("X-Forwarded-Proto") or request.scheme
        if proto == "https":
            resp = web.HTTPFound("https://qnythx.github.io/quan-tra/")
            resp.set_cookie("qt_setup_sid", sid, httponly=True, samesite="None", secure=True, max_age=86400 * 30)
        else:
            resp = web.HTTPFound("/setup")
            resp.set_cookie("qt_setup_sid", sid, httponly=True, samesite="Lax", max_age=86400 * 30)
        return resp

    async def ep_auth_me(self, request: web.Request) -> web.Response:
        sess = self._get_session(request)
        if not sess:
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        return web.json_response({"ok": True, "user": sess["user"], "guilds": sess["guilds"]})

    async def ep_auth_logout(self, request: web.Request) -> web.Response:
        sid = request.cookies.get("qt_setup_sid", "")
        if sid:
            self._get_oauth_sessions().pop(sid, None)
            self._save_oauth_sessions()
        resp = web.json_response({"ok": True})
        resp.del_cookie("qt_setup_sid")
        return resp

    def _read_json_safe(self, filename: str):
        for fp in (os.path.join("json", filename), filename):
            if os.path.isfile(fp):
                try:
                    with open(fp, "r", encoding="utf-8") as f:
                        return json.load(f)
                except Exception:
                    continue
        return None

    def _chan_label(self, bot_g, cid) -> str:
        if bot_g is None or not cid:
            return ""
        try:
            ch = bot_g.get_channel(int(cid))
            return f"#{ch.name}" if ch else ""
        except Exception:
            return ""

    def _sync_from_bot_json(self, gid: str, cfg: dict, bot_g):
        """Đồng bộ chiều Discord -> Web từ các file json/ thật của bot."""
        en = cfg.setdefault("enabled", {})
        mapping = [
            ("wordchain", "wordchain_data.json", "channel_id"),
            ("counting", "counting_data.json", "channel_id"),
            ("welcome", "welcome_config.json", "welcome_channel"),
            ("honeypot", "honeypot_data.json", "channel_id"),
            ("ticket", "ticket_config.json", "channel_id"),
            ("voicemaster", "voicemaster.json", "creator_id"),
            ("membercount", "membercount_config.json", None),
            ("sticky", "sticky_messages.json", None),
            ("autoresponder", "autoresponder.json", None),
            ("roles", "role_panels.json", None),
        ]
        for mod_id, fname, ch_key in mapping:
            data = self._read_json_safe(fname)
            if not isinstance(data, dict):
                continue
            gdata = data.get(gid)
            if isinstance(gdata, dict):
                en[mod_id] = bool(gdata.get("enabled", True))
                if ch_key and gdata.get(ch_key):
                    lbl = self._chan_label(bot_g, gdata.get(ch_key))
                    if lbl:
                        cfg.setdefault(mod_id, {})["channel"] = lbl
                if mod_id == "honeypot":
                    if gdata.get("action"):
                        cfg.setdefault("honeypot", {})["action"] = str(gdata["action"]).lower()
                    if gdata.get("log_channel_id"):
                        ll = self._chan_label(bot_g, gdata.get("log_channel_id"))
                        if ll:
                            cfg.setdefault("honeypot", {})["log_channel"] = ll
                elif mod_id == "roles" and bot_g is not None:
                    if gdata.get("title"):
                        cfg.setdefault("roles", {})["title"] = str(gdata["title"])
                    rids = gdata.get("role_ids") or []
                    rnames = []
                    for rid in rids:
                        try:
                            ro = bot_g.get_role(int(rid))
                            if ro is not None and not ro.is_default():
                                rnames.append(ro.name)
                        except (ValueError, TypeError):
                            pass
                    if rnames:
                        cfg.setdefault("roles", {})["available"] = rnames
                elif mod_id == "welcome" and bot_g is not None:
                    wc = cfg.setdefault("welcome", {})
                    if gdata.get("welcome_channel"):
                        wl = self._chan_label(bot_g, gdata.get("welcome_channel"))
                        if wl:
                            wc["welcome_channel"] = wl
                    if gdata.get("goodbye_channel") or gdata.get("leave_channel"):
                        gl = self._chan_label(bot_g, gdata.get("goodbye_channel") or gdata.get("leave_channel"))
                        if gl:
                            wc["leave_channel"] = gl
                    if gdata.get("welcome_msg") and not wc.get("welcome_message"):
                        wc["welcome_message"] = str(gdata["welcome_msg"])
                    if gdata.get("goodbye_msg") and not wc.get("leave_message"):
                        wc["leave_message"] = str(gdata["goodbye_msg"])
                    if gdata.get("autorole_id"):
                        try:
                            aro = bot_g.get_role(int(gdata["autorole_id"]))
                            if aro:
                                wc["autorole"] = aro.name
                        except (ValueError, TypeError):
                            pass
                elif mod_id == "ticket" and bot_g is not None:
                    tk = cfg.setdefault("ticket", {})
                    if gdata.get("category_id"):
                        cat = bot_g.get_channel(int(gdata["category_id"])) if str(gdata["category_id"]).isdigit() else None
                        if cat:
                            tk["category"] = cat.name
                    if gdata.get("staff_role_id"):
                        try:
                            sro = bot_g.get_role(int(gdata["staff_role_id"]))
                            if sro:
                                tk["support_role"] = sro.name
                        except (ValueError, TypeError):
                            pass
                elif mod_id == "autoresponder":
                    rules_map = gdata.get("rules")
                    if isinstance(rules_map, dict):
                        parsed_rules = []
                        for k, v in rules_map.items():
                            if isinstance(v, dict):
                                parsed_rules.append({
                                    "trigger": str(k),
                                    "match": "exact" if str(v.get("mode", "")).lower() == "exact" else "contains",
                                    "reply": str(v.get("reply", "")),
                                })
                            else:
                                parsed_rules.append({"trigger": str(k), "match": "contains", "reply": str(v)})
                        cfg.setdefault("autoresponder", {})["rules"] = parsed_rules
            elif mod_id == "sticky" and bot_g is not None:
                found = [cid for cid in data.keys() if str(cid).isdigit() and bot_g.get_channel(int(cid))]
                if found:
                    cur = data.get(found[0]) if isinstance(data.get(found[0]), dict) else {}
                    en["sticky"] = bool(cur.get("enabled", True))
                    lbl = self._chan_label(bot_g, found[0])
                    if lbl:
                        cfg.setdefault("sticky", {})["channel"] = lbl
                    if cur.get("content"):
                        cfg.setdefault("sticky", {})["content"] = str(cur["content"])
            elif mod_id == "autoresponder" and gid in data and isinstance(data[gid], (dict, list)):
                en["autoresponder"] = bool(data[gid])

        pdata = self._read_json_safe("partner_data.json")
        if isinstance(pdata, dict) and isinstance(pdata.get(gid), dict):
            pg = pdata[gid]
            pc = cfg.setdefault("partner", {})
            if pg.get("channel_id"):
                lbl = self._chan_label(bot_g, pg.get("channel_id"))
                if lbl:
                    pc["channel"] = lbl
                    en["partner"] = True
            if pg.get("list_channel_id"):
                lbl = self._chan_label(bot_g, pg.get("list_channel_id"))
                if lbl:
                    pc["list_channel"] = lbl
            if pg.get("server_ad"):
                pc["server_ad"] = str(pg["server_ad"])
            if "total" in pg:
                pc["total"] = int(pg.get("total") or 0)

        gcdata = self._read_json_safe("globalchat_config.json")
        if isinstance(gcdata, dict):
            gc_ch = (gcdata.get("channels") or {}).get(gid)
            if gc_ch:
                lbl = self._chan_label(bot_g, gc_ch)
                if lbl:
                    cfg.setdefault("globalchat", {})["channel"] = lbl
                    en["globalchat"] = True

        adata = self._read_json_safe("announce_channels.json")
        if isinstance(adata, dict) and bot_g is not None:
            for k, v in adata.items():
                try:
                    ch = bot_g.get_channel(int(v))
                    if ch is not None:
                        cfg.setdefault("announce", {})["channel"] = f"#{ch.name}"
                        en["announce"] = True
                        break
                except (ValueError, TypeError):
                    pass

    def _load_setup_all(self) -> dict:
        if os.path.isfile(self._SETUP_CFG_FILE):
            try:
                with open(self._SETUP_CFG_FILE, "r", encoding="utf-8") as f:
                    d = json.load(f)
                return d if isinstance(d, dict) else {}
            except Exception:
                return {}
        return {}

    async def ep_setup_get_config(self, request: web.Request) -> web.Response:
        sess = self._get_session(request)
        if not sess:
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        gid = request.match_info.get("guild_id", "")
        allowed = {g["id"] for g in sess["guilds"]}
        if gid not in allowed:
            return web.json_response({"ok": False, "error": "forbidden"}, status=403)
        all_cfg = self._load_setup_all()
        cfg = all_cfg.get(gid) or {}
        # Đồng bộ ngược prefix & ngôn ngữ thật đang chạy trên bot
        gs = getattr(self.bot, "guild_settings", None)
        if gs is not None and gid.isdigit():
            try:
                gen = cfg.setdefault("general", {})
                prefixes = gs.get_prefixes(int(gid))
                if prefixes:
                    gen["prefix"] = prefixes[0]
                if hasattr(gs, "get_language"):
                    lang = gs.get_language(int(gid))
                    if lang:
                        gen["language"] = lang
            except Exception:
                pass
        real_channels = []
        real_roles = []
        if gid.isdigit():
            bot_g = self.bot.get_guild(int(gid))
            if bot_g is not None:
                text_chs = sorted(bot_g.text_channels, key=lambda c: c.position)
                real_channels = [f"#{c.name}" for c in text_chs]
                roles_sorted = sorted(
                    [r for r in bot_g.roles if not r.is_default() and not r.managed],
                    key=lambda r: r.position,
                    reverse=True,
                )
                real_roles = [r.name for r in roles_sorted]
        if gid.isdigit():
            try:
                self._sync_from_bot_json(gid, cfg, self.bot.get_guild(int(gid)))
            except Exception:
                pass
        return web.json_response({
            "ok": True,
            "config": cfg,
            "channels": real_channels,
            "roles": real_roles,
        })

    async def ep_setup_save_config(self, request: web.Request) -> web.Response:
        sess = self._get_session(request)
        if not sess:
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        gid = request.match_info.get("guild_id", "")
        allowed = {g["id"] for g in sess["guilds"]}
        if gid not in allowed:
            return web.json_response({"ok": False, "error": "forbidden"}, status=403)
        body = await self._read_json(request)
        os.makedirs("json", exist_ok=True)
        all_cfg = self._load_setup_all()
        all_cfg[gid] = body
        with open(self._SETUP_CFG_FILE, "w", encoding="utf-8") as f:
            json.dump(all_cfg, f, indent=2, ensure_ascii=False)

        # Áp dụng NGAY vào bot đang chạy (prefix & ngôn ngữ) không cần restart
        synced = []
        gs = getattr(self.bot, "guild_settings", None)
        gen = body.get("general") if isinstance(body, dict) else None
        if gs is not None and gid.isdigit() and isinstance(gen, dict):
            new_prefix = str(gen.get("prefix", "")).strip()
            if new_prefix and " " not in new_prefix and 1 <= len(new_prefix) <= 8:
                try:
                    gs.set_prefix(int(gid), new_prefix)
                    synced.append(f"prefix={new_prefix}")
                except Exception:
                    pass
            new_lang = str(gen.get("language", "")).strip().lower()
            if new_lang in ("vi", "en") and hasattr(gs, "set_language"):
                try:
                    gs.set_language(int(gid), new_lang)
                    synced.append(f"language={new_lang}")
                except Exception:
                    pass

        # Đồng bộ ngược Web -> Cog đang chạy trên bot
        if gid.isdigit() and isinstance(body, dict):
            igid = int(gid)
            guild = self.bot.get_guild(igid)
            en_map = body.get("enabled") if isinstance(body.get("enabled"), dict) else {}

            # HoneypotCog: tắt/bật ngay khi bấm Lưu thay đổi
            hp_cog = self.bot.get_cog("HoneypotCog") or self.bot.get_cog("Honeypot")
            if hp_cog is not None and "honeypot" in en_map and hasattr(hp_cog, "get_guild"):
                try:
                    hp_g = hp_cog.get_guild(igid)
                    hp_g["enabled"] = bool(en_map.get("honeypot"))
                    if hasattr(hp_cog, "save"):
                        hp_cog.save()
                    synced.append("honeypot")
                except Exception:
                    pass

            # AutoResponderCog
            ar_cog = self.bot.get_cog("AutoResponderCog")
            if ar_cog is not None and isinstance(body.get("autoresponder"), dict) and hasattr(ar_cog, "get_guild"):
                try:
                    ag = ar_cog.get_guild(igid)
                    ag["enabled"] = bool(en_map.get("autoresponder", ag.get("enabled", True)))
                    rules_list = body["autoresponder"].get("rules")
                    if isinstance(rules_list, list):
                        new_rules = {}
                        for r in rules_list:
                            if isinstance(r, dict):
                                t = str(r.get("trigger", "")).strip().lower()
                                rep = str(r.get("reply", "")).strip()
                                mode = "exact" if str(r.get("match", "")).lower() == "exact" else "contains"
                                if t and rep:
                                    new_rules[t] = {"reply": rep, "mode": mode}
                        ag["rules"] = new_rules
                    if hasattr(ar_cog, "save"):
                        ar_cog.save()
                    synced.append("autoresponder")
                except Exception:
                    pass

            # PartnerCog
            p_cog = self.bot.get_cog("PartnerCog")
            if p_cog is not None and isinstance(body.get("partner"), dict) and hasattr(p_cog, "get_guild") and guild is not None:
                try:
                    pg = p_cog.get_guild(igid)
                    p_in = body["partner"]
                    pch = self._resolve_text_ch(guild, p_in.get("channel", ""))
                    if pch:
                        pg["channel_id"] = pch.id
                    lch = self._resolve_text_ch(guild, p_in.get("list_channel", ""))
                    if lch:
                        pg["list_channel_id"] = lch.id
                    if "server_ad" in p_in:
                        pg["server_ad"] = str(p_in.get("server_ad", ""))
                    if hasattr(p_cog, "save"):
                        p_cog.save()
                    synced.append("partner")
                except Exception:
                    pass

            # GlobalChatCog
            gc_cog = self.bot.get_cog("GlobalChatCog") or self.bot.get_cog("GlobalChat")
            if gc_cog is not None and isinstance(body.get("globalchat"), dict) and hasattr(gc_cog, "channels") and guild is not None:
                try:
                    if not en_map.get("globalchat", False):
                        gc_cog.channels.pop(gid, None)
                    else:
                        gch = self._resolve_text_ch(guild, body["globalchat"].get("channel", ""))
                        if gch:
                            gc_cog.channels[gid] = gch.id
                    if hasattr(gc_cog, "_save"):
                        gc_cog._save()
                    synced.append("globalchat")
                except Exception:
                    pass

            # WelcomeCog
            w_cog = self.bot.get_cog("WelcomeCog")
            if w_cog is not None and isinstance(body.get("welcome"), dict) and hasattr(w_cog, "get_cfg") and guild is not None:
                try:
                    wc = w_cog.get_cfg(igid)
                    w_in = body["welcome"]
                    wch = self._resolve_text_ch(guild, w_in.get("welcome_channel", ""))
                    if wch:
                        wc["welcome_channel"] = wch.id
                    gch = self._resolve_text_ch(guild, w_in.get("leave_channel", ""))
                    if gch:
                        wc["goodbye_channel"] = gch.id
                    if w_in.get("welcome_message"):
                        wc["welcome_msg"] = str(w_in["welcome_message"])
                    if w_in.get("leave_message"):
                        wc["goodbye_msg"] = str(w_in["leave_message"])
                    if "welcome" in en_map:
                        wc["enabled"] = bool(en_map.get("welcome"))
                    if hasattr(w_cog, "save"):
                        w_cog.save()
                    synced.append("welcome")
                except Exception as e:
                    print(f"[Dashboard] Lỗi sync welcome: {e}")

        return web.json_response({"ok": True, "guild_id": gid, "synced": synced})

    def _resolve_text_ch(self, guild: discord.Guild, ref: str):
        clean = str(ref or "").strip().lstrip("#").lower()
        if not clean:
            return None
        if clean.isdigit():
            c = guild.get_channel(int(clean))
            return c if isinstance(c, discord.TextChannel) else None
        for c in guild.text_channels:
            if c.name.strip().lower() == clean:
                return c
        return None

    async def ep_setup_action(self, request: web.Request) -> web.Response:
        sess = self._get_session(request)
        if not sess:
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        gid = request.match_info.get("guild_id", "")
        if gid not in {g["id"] for g in sess["guilds"]} or not gid.isdigit():
            return web.json_response({"ok": False, "error": "forbidden"}, status=403)
        guild = self.bot.get_guild(int(gid))
        if guild is None:
            return web.json_response({"ok": False, "error": "Bot chưa tham gia máy chủ này."}, status=404)

        body = await self._read_json(request)
        action = str(body.get("action", "")).strip()
        cfg = body.get("config") if isinstance(body.get("config"), dict) else {}

        action_mod_map = {
            "welcome_test": "welcome",
            "ticket_panel": "ticket",
            "sticky_send": "sticky",
            "voicemaster_create": "voicemaster",
            "voicemaster_interface": "voicemaster",
            "honeypot_panel": "honeypot",
            "roles_panel": "roles",
            "counting_guide": "counting",
            "wordchain_guide": "wordchain",
            "partner_send": "partner",
            "globalchat_apply": "globalchat",
            "announce_send": "announce",
        }
        mod_key = action_mod_map.get(action)
        if mod_key and cfg.get("enabled", {}).get(mod_key) is False:
            return web.json_response(
                {"ok": False, "error": "Tính năng này đang tắt nên bot sẽ không gửi hay chỉnh sửa kênh."},
                status=400,
            )

        try:
            if action == "honeypot_panel":
                hp = cfg.get("honeypot", {})
                ch = self._resolve_text_ch(guild, hp.get("channel", ""))
                if not ch:
                    return web.json_response({"ok": False, "error": "Không tìm thấy kênh bẫy spam đã chọn."}, status=400)
                log_ch = self._resolve_text_ch(guild, hp.get("log_channel", ""))
                act = str(hp.get("action", "softban")).lower()
                hp_cog = self.bot.get_cog("HoneypotCog") or self.bot.get_cog("Honeypot")
                if hp_cog is not None and hasattr(hp_cog, "build_warning_card") and hasattr(hp_cog, "get_guild"):
                    gdata = hp_cog.get_guild(guild.id)
                    gdata["channel_id"] = ch.id
                    if log_ch:
                        gdata["log_channel_id"] = log_ch.id
                    if act in ("ban", "softban", "kick", "timeout"):
                        gdata["action"] = act
                    gdata["enabled"] = bool(cfg.get("enabled", {}).get("honeypot", True))
                    embed, view, logo_file = hp_cog.build_warning_card(guild)
                    msg = await ch.send(embed=embed, view=view, file=logo_file) if logo_file else await ch.send(embed=embed, view=view)
                    gdata["warning_channel_id"] = ch.id
                    gdata["warning_message_id"] = msg.id
                    if hasattr(hp_cog, "save"):
                        hp_cog.save()
                    return web.json_response({"ok": True, "message": f"Đã gửi đúng bảng cảnh báo gốc vào #{ch.name}."})
                em = discord.Embed(
                    title="KHÔNG NHẮN TIN VÀO KÊNH NÀY",
                    description=f"Kênh này dùng để bẫy bot spam và tài khoản bị hack. Mọi tin nhắn gửi vào đây sẽ bị **{act}** ngay lập tức.",
                    color=discord.Color.from_rgb(54, 57, 63),
                )
                await ch.send(embed=em)
                return web.json_response({"ok": True, "message": f"Đã gửi bảng cảnh báo vào #{ch.name}."})

            if action == "ticket_panel":
                tk = cfg.get("ticket", {})
                ch = self._resolve_text_ch(guild, tk.get("panel_channel", ""))
                if not ch:
                    return web.json_response({"ok": False, "error": "Không tìm thấy kênh đặt bảng Ticket."}, status=400)
                tk_cog = self.bot.get_cog("TicketCog")
                if tk_cog is not None and hasattr(tk_cog, "build_panel_embed") and hasattr(tk_cog, "get_cfg"):
                    tcfg = tk_cog.get_cfg(guild.id)
                    cat_name = str(tk.get("category") or "").strip().lower()
                    if cat_name:
                        cat = discord.utils.find(lambda c: c.name.lower() == cat_name, guild.categories)
                        if cat:
                            tcfg["category_id"] = cat.id
                    if hasattr(tk_cog, "save_cfg"):
                        tk_cog.save_cfg()
                    em = tk_cog.build_panel_embed(guild)
                    view = discord.ui.View(timeout=None)
                    view.add_item(discord.ui.Button(label="Mở Ticket", emoji="🎫", style=discord.ButtonStyle.success, custom_id="quantra:ticket_open"))
                    await ch.send(embed=em, view=view)
                    return web.json_response({"ok": True, "message": f"Đã gửi đúng bảng mở Ticket gốc (có nút bấm) vào #{ch.name}."})
                em = discord.Embed(
                    title="Trung tâm hỗ trợ",
                    description="Nhấn nút bên dưới để mở kênh hỗ trợ riêng với đội ngũ quản trị.",
                    color=discord.Color.green(),
                )
                view = discord.ui.View(timeout=None)
                view.add_item(discord.ui.Button(label="Mở Ticket", emoji="🎫", style=discord.ButtonStyle.success, custom_id="quantra:ticket_open"))
                await ch.send(embed=em, view=view)
                return web.json_response({"ok": True, "message": f"Đã gửi bảng mở Ticket (có nút bấm) vào #{ch.name}."})

            if action == "roles_panel":
                rl = cfg.get("roles", {})
                ch = self._resolve_text_ch(guild, rl.get("panel_channel", ""))
                if not ch:
                    return web.json_response({"ok": False, "error": "Không tìm thấy kênh đặt bảng vai trò."}, status=400)
                avail = rl.get("available") or []
                matched_roles = []
                seen_rids = set()
                for item in avail:
                    target = str(item).strip().lstrip("@")
                    if not target:
                        continue
                    role_obj = None
                    if target.isdigit():
                        role_obj = guild.get_role(int(target))
                    if role_obj is None:
                        tl = target.lower()
                        for gr in guild.roles:
                            if gr.is_default():
                                continue
                            if gr.name == target or gr.name.lower() == tl:
                                role_obj = gr
                                break
                    if role_obj is not None and not role_obj.is_default() and role_obj.id not in seen_rids:
                        seen_rids.add(role_obj.id)
                        matched_roles.append(role_obj)
                if not matched_roles:
                    return web.json_response({"ok": False, "error": "Chưa chọn role hợp lệ nào trong máy chủ để gửi bảng."}, status=400)
                title = str(rl.get("title") or "🎭 Nhận Role").strip()
                desc = str(rl.get("desc") or "Nhấn vào nút bên dưới để nhận hoặc gỡ Role tương ứng.").strip()
                roles_cog = self.bot.get_cog("RolesCog")
                if roles_cog is not None and hasattr(roles_cog, "get_guild"):
                    rcfg = roles_cog.get_guild(guild.id)
                    rcfg["title"] = title
                    rcfg["desc"] = desc
                    rcfg["role_ids"] = [r.id for r in matched_roles]
                    if hasattr(roles_cog, "save"):
                        roles_cog.save()
                em = discord.Embed(title=title, description=desc, color=discord.Color.blurple())
                em.add_field(name="Danh sách Role", value="\n".join(f"• {r.mention}" for r in matched_roles), inline=False)
                view = discord.ui.View(timeout=None)
                for r in matched_roles[:25]:
                    view.add_item(discord.ui.Button(label=r.name[:80], style=discord.ButtonStyle.secondary, custom_id=f"quantra:role_toggle:{r.id}"))
                await ch.send(embed=em, view=view)
                return web.json_response({"ok": True, "message": f"Đã gửi bảng nhận role ({len(matched_roles)} nút bấm) vào #{ch.name}."})

            if action == "sticky_send":
                sk = cfg.get("sticky", {})
                ch = self._resolve_text_ch(guild, sk.get("channel", ""))
                txt = str(sk.get("content", "")).strip()
                if not ch or not txt:
                    return web.json_response({"ok": False, "error": "Thiếu kênh hoặc nội dung tin ghim."}, status=400)
                sk_cog = self.bot.get_cog("StickyCog")
                if sk_cog is not None and hasattr(sk_cog, "stickies"):
                    sk_cog.stickies[str(ch.id)] = {
                        "enabled": bool(cfg.get("enabled", {}).get("sticky", True)),
                        "title": sk.get("title") or "",
                        "content": txt[:1900],
                        "last_msg_id": sk_cog.stickies.get(str(ch.id), {}).get("last_msg_id"),
                    }
                    if hasattr(sk_cog, "save"):
                        sk_cog.save()
                    if hasattr(sk_cog, "repost_sticky"):
                        await sk_cog.repost_sticky(ch)
                    else:
                        await ch.send(txt[:1900])
                    return web.json_response({"ok": True, "message": f"Đã lưu và gửi Sticky Message thật vào #{ch.name}."})
                await ch.send(txt[:1900])
                return web.json_response({"ok": True, "message": f"Đã gửi tin ghim vào #{ch.name}."})

            if action in ("welcome_test", "goodbye_test"):
                is_w = (action == "welcome_test")
                w = cfg.get("welcome", {})
                ch_key = "welcome_channel" if is_w else "leave_channel"
                msg_key = "welcome_message" if is_w else "leave_message"
                em_key = "welcome_embed" if is_w else "goodbye_embed"
                ch = self._resolve_text_ch(guild, w.get(ch_key, ""))
                if not ch:
                    label = "chào mừng" if is_w else "tạm biệt"
                    return web.json_response({"ok": False, "error": f"Không tìm thấy kênh {label}."}, status=400)
                def _fmt(v):
                    return (str(v or "")
                        .replace("{user}", f"**{sess['user']['username']}**")
                        .replace("{username}", sess['user']['username'])
                        .replace("{server}", guild.name)
                        .replace("{membercount}", str(guild.member_count or 0)))
                default_msg = "Chào mừng {user} đến với {server}." if is_w else "Tạm biệt **{username}** đã rời **{server}**."
                text = _fmt(w.get(msg_key) or default_msg)
                em_cfg = w.get(em_key) or {}
                if em_cfg.get("enabled"):
                    raw_col = str(em_cfg.get("color") or ("#6e9e82" if is_w else "#c7a474")).lstrip("#")
                    try:
                        col_int = int(raw_col, 16)
                    except ValueError:
                        col_int = 0x6E9E82 if is_w else 0xC7A474
                    em = discord.Embed(
                        title=_fmt(em_cfg.get("title")) or None,
                        description=text[:4000] if text else None,
                        color=col_int,
                        timestamp=discord.utils.utcnow() if em_cfg.get("timestamp") else None,
                    )
                    if em_cfg.get("author"):
                        em.set_author(name=_fmt(em_cfg.get("author"))[:256])
                    if em_cfg.get("thumbnail"):
                        em.set_thumbnail(url=str(em_cfg.get("thumbnail")).strip())
                    if em_cfg.get("image"):
                        em.set_image(url=str(em_cfg.get("image")).strip())
                    if em_cfg.get("footer"):
                        em.set_footer(text=_fmt(em_cfg.get("footer"))[:2048])
                    await ch.send(content="[Bản thử]", embed=em)
                else:
                    await ch.send(f"[Bản thử] {text[:1900]}")
                label = "chào mừng" if is_w else "tạm biệt"
                return web.json_response({"ok": True, "message": f"Đã gửi tin {label} thử vào #{ch.name}."})

            if action == "voicemaster_create":
                vm = cfg.get("voicemaster", {})
                cname = str(vm.get("creator_channel") or "Tạo phòng mới").strip()
                cat_name = str(vm.get("category") or "").strip().lower()
                cat = discord.utils.find(lambda c: c.name.lower() == cat_name, guild.categories) if cat_name else None
                existing = discord.utils.find(lambda c: c.name.lower() == cname.lower(), guild.voice_channels)
                if existing:
                    return web.json_response({"ok": True, "message": f"Kênh thoại '{existing.name}' đã tồn tại sẵn."})
                vc = await guild.create_voice_channel(cname, category=cat, reason="Tạo từ Quán Trà /setup")
                return web.json_response({"ok": True, "message": f"Đã tạo kênh chờ thoại '{vc.name}'."})

            if action == "counting_guide":
                cc = cfg.get("counting", {})
                ch = self._resolve_text_ch(guild, cc.get("channel", ""))
                if not ch:
                    return web.json_response({"ok": False, "error": "Không tìm thấy kênh đếm số."}, status=400)
                em = discord.Embed(
                    title="Hướng dẫn đếm số",
                    description="Bắt đầu từ **1** và đếm tăng dần từng số.\n"
                                f"Cho phép 1 người đếm liên tiếp: **{'Có' if cc.get('allow_same_user') else 'Không'}**\n"
                                f"Đếm sai sẽ reset về 1: **{'Có' if cc.get('reset_on_fail', True) else 'Không'}**",
                    color=0xC7A474,
                )
                await ch.send(embed=em)
                return web.json_response({"ok": True, "message": f"Đã gửi hướng dẫn đếm số vào #{ch.name}."})

            if action == "wordchain_guide":
                wc = cfg.get("wordchain", {})
                ch = self._resolve_text_ch(guild, wc.get("channel", ""))
                if not ch:
                    return web.json_response({"ok": False, "error": "Không tìm thấy kênh nối từ."}, status=400)
                em = discord.Embed(
                    title="Hướng dẫn nối từ",
                    description=f"Gửi từ ghép tiếng Việt (tối thiểu **{wc.get('min_length', 2)}** tiếng), "
                                "tiếng đầu của từ sau phải trùng tiếng cuối của từ trước.",
                    color=0xC7A474,
                )
                await ch.send(embed=em)
                return web.json_response({"ok": True, "message": f"Đã gửi hướng dẫn nối từ vào #{ch.name}."})

            if action == "voicemaster_interface":
                vm_cog = self.bot.get_cog("VoiceMasterCog")
                target_ch = None
                for c in guild.text_channels:
                    if any(k in c.name.lower() for k in ("voice", "thoai", "phong", "lenh-bot", "bot")):
                        target_ch = c
                        break
                if target_ch is None and guild.text_channels:
                    target_ch = guild.text_channels[0]
                if target_ch is None:
                    return web.json_response({"ok": False, "error": "Không tìm thấy kênh văn bản để gửi bảng điều khiển."}, status=400)
                if vm_cog is not None and hasattr(vm_cog, "build_interface_embed"):
                    em = vm_cog.build_interface_embed(guild)
                    mod_vm = __import__(vm_cog.__module__, fromlist=["VoiceMasterView"])
                    vm_view_cls = getattr(mod_vm, "VoiceMasterView", None)
                    if vm_view_cls is not None:
                        await target_ch.send(embed=em, view=vm_view_cls(vm_cog))
                    else:
                        await target_ch.send(embed=em)
                    return web.json_response({"ok": True, "message": f"Đã gửi bảng điều khiển VoiceMaster gốc vào #{target_ch.name}."})
                return web.json_response({"ok": False, "error": "Chưa nạp cog VoiceMasterCog."}, status=400)

            if action == "partner_send":
                p = cfg.get("partner", {})
                ch = self._resolve_text_ch(guild, p.get("channel", ""))
                ad = str(p.get("server_ad", "")).strip()
                if not ch or not ad:
                    return web.json_response({"ok": False, "error": "Thiếu kênh đăng Partner hoặc mẫu quảng cáo."}, status=400)
                p_cog = self.bot.get_cog("PartnerCog")
                if p_cog is not None and hasattr(p_cog, "get_guild"):
                    pg = p_cog.get_guild(guild.id)
                    pg["channel_id"] = ch.id
                    pg["server_ad"] = ad
                    if hasattr(p_cog, "save"):
                        p_cog.save()
                await ch.send(ad[:1950])
                return web.json_response({"ok": True, "message": f"Đã gửi mẫu quảng cáo Partner vào #{ch.name}."})

            if action == "globalchat_apply":
                gc = cfg.get("globalchat", {})
                ch = self._resolve_text_ch(guild, gc.get("channel", ""))
                if not ch:
                    return web.json_response({"ok": False, "error": "Không tìm thấy kênh chat liên server."}, status=400)
                gc_cog = self.bot.get_cog("GlobalChatCog") or self.bot.get_cog("GlobalChat")
                if gc_cog is not None and hasattr(gc_cog, "channels"):
                    gc_cog.channels[str(guild.id)] = ch.id
                    if hasattr(gc_cog, "_save"):
                        gc_cog._save()
                    return web.json_response({"ok": True, "message": f"Đã gắn kênh chat liên server: #{ch.name}."})
                return web.json_response({"ok": False, "error": "Chưa nạp cog GlobalChatCog."}, status=400)

            if action == "announce_send":
                an = cfg.get("announce", {})
                ch = self._resolve_text_ch(guild, an.get("channel", ""))
                txt = str(an.get("content", "")).strip()
                if not ch or not txt:
                    return web.json_response({"ok": False, "error": "Thiếu kênh nhận hoặc nội dung thông báo."}, status=400)
                title = str(an.get("title") or "Thông báo máy chủ").strip()
                em = discord.Embed(title=title, description=txt[:3800], color=0xC7A474)
                em.set_footer(text=f"{guild.name} · Quán Trà")
                await ch.send(embed=em)
                return web.json_response({"ok": True, "message": f"Đã gửi thông báo vào #{ch.name}."})

            return web.json_response({"ok": False, "error": f"Hành động không hợp lệ: {action}"}, status=400)
        except discord.Forbidden:
            return web.json_response({"ok": False, "error": "Bot thiếu quyền gửi tin hoặc tạo kênh ở mục này."}, status=403)
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=500)

    async def _start_server(self):
        try:
            @web.middleware
            async def _cors_mw(request: web.Request, handler):
                origin = request.headers.get("Origin", "")
                allowed_origin = "https://qnythx.github.io" if origin == "https://qnythx.github.io" else ""
                if request.method == "OPTIONS" and allowed_origin:
                    resp = web.Response(status=204)
                else:
                    resp = await handler(request)
                if allowed_origin:
                    resp.headers["Access-Control-Allow-Origin"] = allowed_origin
                    resp.headers["Access-Control-Allow-Credentials"] = "true"
                    resp.headers["Access-Control-Allow-Methods"] = "GET,POST,OPTIONS"
                    resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
                return resp

            app = web.Application(middlewares=[_cors_mw])
            import importlib, sys
            for _mod in ('web.public_routes','web.auth_routes','web.setup_routes','web.dash_api','web.routes_registry'):
                if _mod in sys.modules:
                    importlib.reload(sys.modules[_mod])
            from web.routes_registry import register_all_routes
            register_all_routes(app, self)

            runner = web.AppRunner(app)
            await runner.setup()
            site = web.TCPSite(runner, "0.0.0.0", DASH_PORT)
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

    @commands.command(name="frontend", aliases=["dashboard", "webui", "panel"])
    async def frontend_cmd(self, ctx: commands.Context):
        """(Owner) Mở giao diện Web Dashboard quản lý bot Quán Trà."""
        if not self._is_owner(ctx.author.id):
            return
        ip = _get_local_ip()
        status_txt = "🟢 Đang chạy" if self._runner else f"🔴 Lỗi: `{self._error}`"
        await ctx.send(
            f"🖥️ **Quán Trà Frontend Dashboard** — {status_txt}\n"
            f"Cổng nội bộ: `http://{ip}:{DASH_PORT}`\n"
            f"-# Bấm nút bên dưới hoặc dùng `/frontend` để lấy link kèm token (chỉ mình bạn thấy).",
            view=DashLinkView(self),
        )

    @commands.command(name="frontendreset")
    async def frontend_reset(self, ctx: commands.Context):
        """(Owner) Tạo lại token truy cập Web Dashboard."""
        if not self._is_owner(ctx.author.id):
            return
        self.token = secrets.token_urlsafe(20)
        self._save_config()
        await ctx.send("✅ Đã đổi token Dashboard mới. Bấm `t!frontend` để lấy link mới.")

    @app_commands.command(name="frontend", description="Lấy link Web Dashboard kèm token (chỉ mình bạn thấy)")
    async def frontend_slash(self, interaction: discord.Interaction):
        if not self._is_owner(interaction.user.id):
            return await interaction.response.send_message("❌ Chỉ Owner mới xem được link.", ephemeral=True)
        await interaction.response.send_message(self._private_url_text(), ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(DashboardCog(bot))

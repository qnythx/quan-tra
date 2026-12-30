"""
cogs/quest.py — Nhiệm vụ ngày tự reset 00:00 giờ VN (chat, quiz, voice -> nhận TC).
Data: json/quests.json
- t!quest       : xem tiến độ nhiệm vụ hôm nay
- t!quest claim : nhận thưởng các nhiệm vụ đã xong
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timedelta, timezone

import discord
from discord.ext import commands

DARK = 0x2B2D31
QUEST_FILE = "json/quests.json"
VN_TZ = timezone(timedelta(hours=7))

QUEST_DEFS = [
    ("chat", "Nhắn 20 tin trong server", 20, 100),
    ("cmd", "Dùng 5 lệnh bot bất kỳ", 5, 80),
    ("voice", "Ở voice 15 phút", 15, 120),
]


def _today() -> str:
    return datetime.now(VN_TZ).strftime("%Y-%m-%d")


def _load() -> dict:
    if not os.path.exists(QUEST_FILE):
        return {}
    try:
        with open(QUEST_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
            return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save(data: dict) -> None:
    os.makedirs("json", exist_ok=True)
    with open(QUEST_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


class QuestCog(commands.Cog, name="Quest"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.data = _load()
        self.voice_join: dict[int, float] = {}

    def _u(self, uid: int) -> dict:
        td = _today()
        k = str(uid)
        u = self.data.get(k)
        if not isinstance(u, dict) or u.get("date") != td:
            u = {"date": td, "prog": {"chat": 0, "cmd": 0, "voice": 0}, "claimed": []}
            self.data[k] = u
        return u

    def _try_add_tc(self, uid: int, amount: int) -> bool:
        if isinstance(getattr(self.bot,'economy',None),dict):
            k = uid if uid in self.bot.economy else (str(uid) if str(uid) in self.bot.economy else uid)
            self.bot.economy[k] = int(self.bot.economy.get(k,100)) + amount; self.bot.save_data(); return True
        eco = self.bot.get_cog("EconomyCog") or self.bot.get_cog("Economy") or self.bot.get_cog("economy")
        if not eco:
            return False
        for fn in ("add_balance", "add_money", "add_cash"):
            if hasattr(eco, fn):
                try:
                    getattr(eco, fn)(uid, amount)
                    return True
                except Exception:
                    pass
        return False

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        u = self._u(message.author.id)
        u["prog"]["chat"] = u["prog"].get("chat", 0) + 1
        if u["prog"]["chat"] in (5, 10, 15, 20):
            _save(self.data)

    @commands.Cog.listener()
    async def on_command(self, ctx: commands.Context):
        if ctx.author.bot:
            return
        u = self._u(ctx.author.id)
        u["prog"]["cmd"] = u["prog"].get("cmd", 0) + 1
        if u["prog"]["cmd"] in (1, 3, 5):
            _save(self.data)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
        if member.bot:
            return
        now = time.time()
        if before.channel is None and after.channel is not None:
            self.voice_join[member.id] = now
        elif before.channel is not None and after.channel is None:
            st = self.voice_join.pop(member.id, None)
            if st and now > st:
                mins = int((now - st) // 60)
                if mins > 0:
                    u = self._u(member.id)
                    u["prog"]["voice"] = u["prog"].get("voice", 0) + mins
                    _save(self.data)

    @commands.group(name="quest", aliases=["nhiemvu", "nv"], invoke_without_command=True)
    async def quest(self, ctx: commands.Context):
        u = self._u(ctx.author.id)
        lines = []
        claimable = 0
        for qid, label, target, reward in QUEST_DEFS:
            cur = min(int(u["prog"].get(qid, 0)), target)
            if qid in u["claimed"]:
                tag = "đã nhận"
            elif cur >= target:
                tag = f"xong · +{reward} TC"
                claimable += reward
            else:
                tag = f"{cur}/{target} · +{reward} TC"
            lines.append(f"**{label}** — `{tag}`")
        emb = discord.Embed(
            title=f"Nhiệm vụ ngày · {_today()}",
            description="\n".join(lines),
            color=DARK,
        )
        foot = f"Gõ t!quest claim để nhận {claimable} TC" if claimable else "Tự reset lúc 00:00 giờ VN"
        emb.set_footer(text=foot)
        await ctx.reply(embed=emb, mention_author=False)

    @quest.command(name="claim", aliases=["nhan"])
    async def quest_claim(self, ctx: commands.Context):
        u = self._u(ctx.author.id)
        total = 0
        done_labels = []
        for qid, label, target, reward in QUEST_DEFS:
            if qid in u["claimed"]:
                continue
            if int(u["prog"].get(qid, 0)) >= target:
                u["claimed"].append(qid)
                total += reward
                done_labels.append(label)
        if total <= 0:
            return await ctx.reply("Chưa có nhiệm vụ nào hoàn thành để nhận thưởng.", mention_author=False)
        ok = self._try_add_tc(ctx.author.id, total)
        _save(self.data)
        msg = f"Đã nhận **{total} TC** từ {len(done_labels)} nhiệm vụ." if ok else f"Hoàn thành {len(done_labels)} nhiệm vụ (**{total} TC** — chưa tìm thấy hàm cộng tiền trong Economy)."
        await ctx.reply(msg, mention_author=False)


async def setup(bot: commands.Bot):
    await bot.add_cog(QuestCog(bot))

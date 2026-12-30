"""
cogs/bank.py — Ngân hàng tiết kiệm TC (lãi theo ngày, chống cướp khi đã gửi).
Data: json/bank.json
Lệnh:
- t!bank                 : xem số dư ngân hàng & tiền lãi tích lũy
- t!bank gui <số|all>    : gửi TC vào ngân hàng
- t!bank rut <số|all>    : rút TC về ví
- t!bank lai             : nhận lãi 2%/ngày (tối đa cộng dồn 7 ngày)
"""
from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timedelta, timezone

import discord
from discord.ext import commands

DARK = 0x2B2D31
BANK_FILE = "json/bank.json"
DAILY_RATE = 0.02
MAX_DAYS = 7
VN_TZ = timezone(timedelta(hours=7))


def _load() -> dict:
    if not os.path.exists(BANK_FILE):
        return {}
    try:
        with open(BANK_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
            return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save(data: dict) -> None:
    os.makedirs("json", exist_ok=True)
    with open(BANK_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _fmt(n: int) -> str:
    return f"{int(n):,}".replace(",", ".") + " TC"


def _parse_amt(raw: str, max_val: int) -> int | None:
    s = raw.strip().lower()
    if s in ("all", "het", "max"):
        return max_val if max_val > 0 else None
    m = re.fullmatch(r"(\d+(?:[.,]\d+)?)(k|m|tr)?", s)
    if not m:
        return None
    v = float(m.group(1).replace(",", "."))
    u = m.group(2)
    if u == "k":
        v *= 1000
    elif u in ("m", "tr"):
        v *= 1_000_000
    iv = int(v)
    return iv if iv > 0 else None


class BankCog(commands.Cog, name="Bank"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.data = _load()

    def _eco(self):
        return self.bot.get_cog("EconomyCog") or self.bot.get_cog("Economy") or self.bot.get_cog("economy")

    def _get_wallet(self, uid: int) -> int | None:
        if isinstance(getattr(self.bot,'economy',None),dict):
            return int(self.bot.economy.get(uid,self.bot.economy.get(str(uid),100)))
        eco = self._eco()
        if not eco:
            return None
        for fn in ("get_balance", "get_money", "get_cash"):
            if hasattr(eco, fn):
                try:
                    return int(getattr(eco, fn)(uid))
                except Exception:
                    pass
        # Fallback reading common economy dicts
        for attr in ("balances", "data", "users"):
            d = getattr(eco, attr, None)
            if isinstance(d, dict):
                v = d.get(str(uid), d.get(uid, 0))
                if isinstance(v, (int, float)):
                    return int(v)
                if isinstance(v, dict):
                    return int(v.get("balance", v.get("money", v.get("cash", 0))) or 0)
        return None

    def _change_wallet(self, uid: int, delta: int) -> bool:
        if isinstance(getattr(self.bot,'economy',None),dict):
            k = uid if uid in self.bot.economy else (str(uid) if str(uid) in self.bot.economy else uid)
            nv = int(self.bot.economy.get(k,100)) + delta
            if nv < 0: return False
            self.bot.economy[k] = nv; self.bot.save_data(); return True
        eco = self._eco()
        if not eco:
            return False
        if delta >= 0:
            for fn in ("add_balance", "add_money", "add_cash"):
                if hasattr(eco, fn):
                    try:
                        getattr(eco, fn)(uid, delta)
                        return True
                    except Exception:
                        pass
        else:
            amt = -delta
            for fn in ("remove_balance", "sub_balance", "remove_money"):
                if hasattr(eco, fn):
                    try:
                        getattr(eco, fn)(uid, amt)
                        return True
                    except Exception:
                        pass
            for fn in ("add_balance", "add_money", "add_cash"):
                if hasattr(eco, fn):
                    try:
                        getattr(eco, fn)(uid, -amt)
                        return True
                    except Exception:
                        pass
        return False

    def _acc(self, uid: int) -> dict:
        k = str(uid)
        if k not in self.data or not isinstance(self.data[k], dict):
            self.data[k] = {"balance": 0, "last_interest": time.time()}
        return self.data[k]

    def _pending_interest(self, acc: dict) -> tuple[int, float]:
        bal = int(acc.get("balance", 0))
        if bal <= 0:
            return 0, 0.0
        elapsed_days = min(MAX_DAYS, max(0.0, (time.time() - float(acc.get("last_interest", time.time()))) / 86400.0))
        interest = int(bal * DAILY_RATE * elapsed_days)
        return interest, elapsed_days

    @commands.group(name="bank", aliases=["nganhang", "nh"], invoke_without_command=True)
    async def bank(self, ctx: commands.Context):
        acc = self._acc(ctx.author.id)
        bal = int(acc["balance"])
        wallet = self._get_wallet(ctx.author.id)
        pending, days = self._pending_interest(acc)
        lines = [
            f"Trong ngân hàng: **{_fmt(bal)}**",
            f"Trong ví: **{_fmt(wallet)}**" if wallet is not None else "Trong ví: *(không đọc được từ EconomyCog)*",
            f"Lãi chờ nhận: **{_fmt(pending)}** ({days:.1f} ngày · `2%/ngày`, tối đa 7 ngày)",
        ]
        emb = discord.Embed(title="Ngân hàng", description="\n".join(lines), color=DARK)
        emb.set_footer(text="t!bank gui <số> · t!bank rut <số> · t!bank lai")
        await ctx.reply(embed=emb, mention_author=False)

    @bank.command(name="gui", aliases=["dep", "deposit"])
    async def bank_dep(self, ctx: commands.Context, raw: str):
        wallet = self._get_wallet(ctx.author.id)
        if wallet is None:
            return await ctx.reply("Chưa kết nối được với hàm số dư của `EconomyCog`.", mention_author=False)
        amt = _parse_amt(raw, wallet)
        if not amt or amt > wallet:
            return await ctx.reply(f"Số dư ví không đủ (hiện có **{_fmt(wallet)}**).", mention_author=False)
        if not self._change_wallet(ctx.author.id, -amt):
            return await ctx.reply("Không trừ được tiền trong ví (`EconomyCog` thiếu hàm trừ).", mention_author=False)
        acc = self._acc(ctx.author.id)
        acc["balance"] = int(acc.get("balance", 0)) + amt
        acc.setdefault("last_interest", time.time())
        _save(self.data)
        await ctx.reply(f"Đã gửi **{_fmt(amt)}** vào ngân hàng. Tổng: **{_fmt(acc['balance'])}**.", mention_author=False)

    @bank.command(name="rut", aliases=["with", "withdraw"])
    async def bank_with(self, ctx: commands.Context, raw: str):
        acc = self._acc(ctx.author.id)
        bal = int(acc.get("balance", 0))
        amt = _parse_amt(raw, bal)
        if not amt or amt > bal:
            return await ctx.reply(f"Trong ngân hàng không đủ (hiện có **{_fmt(bal)}**).", mention_author=False)
        if not self._change_wallet(ctx.author.id, amt):
            return await ctx.reply("Không cộng được tiền vào ví (`EconomyCog` thiếu hàm cộng).", mention_author=False)
        acc["balance"] = bal - amt
        _save(self.data)
        await ctx.reply(f"Đã rút **{_fmt(amt)}** về ví. Còn lại: **{_fmt(acc['balance'])}**.", mention_author=False)

    @bank.command(name="lai", aliases=["claim", "interest"])
    async def bank_interest(self, ctx: commands.Context):
        acc = self._acc(ctx.author.id)
        pending, days = self._pending_interest(acc)
        if pending <= 0:
            return await ctx.reply("Chưa có lãi để nhận (cần gửi TC và chờ tối thiểu vài giờ).", mention_author=False)
        acc["balance"] = int(acc.get("balance", 0)) + pending
        acc["last_interest"] = time.time()
        _save(self.data)
        await ctx.reply(f"Đã nhận **{_fmt(pending)}** tiền lãi ({days:.1f} ngày). Tổng: **{_fmt(acc['balance'])}**.", mention_author=False)


async def setup(bot: commands.Bot):
    await bot.add_cog(BankCog(bot))

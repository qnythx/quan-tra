import ast
import math
import operator
import random
import re

import discord
from discord.ext import commands


_SAFE_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

_SAFE_UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

_SAFE_FUNCS = {
    "abs": abs,
    "round": round,
    "min": min,
    "max": max,
    "pow": pow,
    "sqrt": math.sqrt,
    "int": int,
    "float": float,
}


def _safe_eval_math(expr: str):
    node = ast.parse(expr.strip(), mode="eval").body

    def _eval(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in _SAFE_BIN_OPS:
            return _SAFE_BIN_OPS[type(n.op)](_eval(n.left), _eval(n.right))
        if isinstance(n, ast.UnaryOp) and type(n.op) in _SAFE_UNARY_OPS:
            return _SAFE_UNARY_OPS[type(n.op)](_eval(n.operand))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _SAFE_FUNCS:
            args = [_eval(a) for a in n.args]
            return _SAFE_FUNCS[n.func.id](*args)
        raise ValueError(f"Unsupported math expression: {expr}")

    res = _eval(node)
    if isinstance(res, float) and res.is_integer():
        return int(res)
    return res


def _to_num(val: str):
    s = val.strip()
    try:
        if "." in s or "e" in s.lower():
            f = float(s)
            return int(f) if f.is_integer() else f
        return int(s)
    except ValueError:
        return _safe_eval_math(s)


def _fmt_num(val) -> str:
    if isinstance(val, float) and val.is_integer():
        return str(int(val))
    return str(val)


def _split_top_args(inner: str) -> list[str]:
    args = []
    buf = []
    depth = 0
    for ch in inner:
        if ch == "[":
            depth += 1
            buf.append(ch)
        elif ch == "]":
            if depth > 0:
                depth -= 1
            buf.append(ch)
        elif ch == ";" and depth == 0:
            args.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    args.append("".join(buf))
    return args


class BDFDCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    def _is_owner(self, ctx) -> bool:
        if self.bot.owner_id is not None and ctx.author.id == self.bot.owner_id:
            return True
        if self.bot.owner_ids is not None and ctx.author.id in self.bot.owner_ids:
            return True
        return False

    def _get_var(self, name: str, ctx) -> str | None:
        key = name.lower()
        if key == "authorid":
            return str(ctx.author.id)
        if key == "username":
            return ctx.author.name
        if key == "displayname":
            return ctx.author.display_name
        if key == "botid":
            return str(self.bot.user.id) if self.bot.user else "0"
        if key == "ping":
            return str(round(self.bot.latency * 1000))
        if key == "channelid":
            return str(ctx.channel.id)
        if key == "serverid":
            return str(ctx.guild.id) if ctx.guild else "0"
        if key == "servername":
            return ctx.guild.name if ctx.guild else "DM"
        if key == "membercount":
            return str(ctx.guild.member_count) if ctx.guild else "1"
        if key == "bal":
            return str(self.bot.economy.get(ctx.author.id, 100))
        return None

    async def _eval_func(self, name: str, args: list[str], ctx) -> str:
        fn = name.lower()

        # Math
        if fn in ("calculate", "calc"):
            return _fmt_num(_safe_eval_math(args[0]))
        if fn == "sum":
            nums = [_to_num(a) for a in args if a.strip() != ""]
            return _fmt_num(sum(nums))
        if fn == "sub":
            nums = [_to_num(a) for a in args if a.strip() != ""]
            res = nums[0]
            for x in nums[1:]:
                res -= x
            return _fmt_num(res)
        if fn in ("multi", "mul"):
            nums = [_to_num(a) for a in args if a.strip() != ""]
            res = 1
            for x in nums:
                res *= x
            return _fmt_num(res)
        if fn in ("divide", "div"):
            nums = [_to_num(a) for a in args if a.strip() != ""]
            res = nums[0]
            for x in nums[1:]:
                res /= x
            return _fmt_num(res)
        if fn in ("modulo", "mod"):
            return _fmt_num(_to_num(args[0]) % _to_num(args[1]))
        if fn == "round":
            num = float(_to_num(args[0]))
            digits = int(args[1]) if len(args) > 1 and args[1].strip() else 0
            return _fmt_num(round(num, digits))
        if fn in ("random", "rand"):
            lo = int(_to_num(args[0]))
            hi = int(_to_num(args[1]))
            if lo > hi:
                lo, hi = hi, lo
            return str(random.randint(lo, hi))
        if fn == "min":
            return _fmt_num(min(_to_num(a) for a in args))
        if fn == "max":
            return _fmt_num(max(_to_num(a) for a in args))

        # Text
        if fn == "len":
            return str(len(args[0]))
        if fn == "lower":
            return args[0].lower()
        if fn == "upper":
            return args[0].upper()
        if fn == "replace":
            return args[0].replace(args[1], args[2])

        # Discord & Economy
        if fn == "sendmessage":
            await ctx.send(args[0])
            return ""
        if fn == "dm":
            uid = int(args[0].strip("<@!> "))
            user = await self.bot.fetch_user(uid)
            await user.send(args[1])
            return ""
        if fn == "getuserbal":
            uid = int(args[0].strip("<@!> "))
            return str(self.bot.economy.get(uid, 100))
        if fn == "addbal":
            uid = int(args[0].strip("<@!> "))
            amt = int(_to_num(args[1]))
            self.bot.economy[uid] = self.bot.economy.get(uid, 100) + amt
            self.bot.save_data()
            return str(self.bot.economy[uid])
        if fn == "removebal":
            uid = int(args[0].strip("<@!> "))
            amt = int(_to_num(args[1]))
            self.bot.economy[uid] = max(0, self.bot.economy.get(uid, 100) - amt)
            self.bot.save_data()
            return str(self.bot.economy[uid])

        raise ValueError(f"Unknown BDFD function: ${name}")

    async def _eval_if(self, raw_args: list[str], ctx) -> str:
        cond = (await self._run_bdfd(raw_args[0], ctx)).strip()
        ok = False
        for sym, op in (
            ("==", operator.eq),
            ("!=", operator.ne),
            (">=", operator.ge),
            ("<=", operator.le),
            (">", operator.gt),
            ("<", operator.lt),
        ):
            if sym in cond:
                left, right = cond.split(sym, 1)
                try:
                    ok = op(_to_num(left), _to_num(right))
                except Exception:
                    ok = op(left.strip(), right.strip())
                break
        if ok:
            return await self._run_bdfd(raw_args[1], ctx) if len(raw_args) > 1 else ""
        return await self._run_bdfd(raw_args[2], ctx) if len(raw_args) > 2 else ""

    async def _run_bdfd(self, script: str, ctx) -> str:
        out = []
        i = 0
        n = len(script)
        while i < n:
            if script[i] == "$":
                m = re.match(r"\$([A-Za-z_][A-Za-z0-9_]*)", script[i:])
                if m:
                    name = m.group(1)
                    after = i + len(m.group(0))
                    if after < n and script[after] == "[":
                        depth = 0
                        j = after
                        while j < n:
                            if script[j] == "[":
                                depth += 1
                            elif script[j] == "]":
                                depth -= 1
                                if depth == 0:
                                    break
                            j += 1
                        if depth == 0:
                            inner = script[after + 1 : j]
                            raw_args = _split_top_args(inner)
                            if name.lower() == "if":
                                out.append(await self._eval_if(raw_args, ctx))
                            else:
                                eval_args = [await self._run_bdfd(a, ctx) for a in raw_args]
                                out.append(await self._eval_func(name, eval_args, ctx))
                            i = j + 1
                            continue
                    var_val = self._get_var(name, ctx)
                    if var_val is not None:
                        out.append(var_val)
                        i = after
                        continue
            out.append(script[i])
            i += 1
        return "".join(out)

    @commands.command(name="bdfd", aliases=["bd"])
    async def bdfd(self, ctx, *, script: str = None):
        """Run BDFD-style expressions & actions (Owner only)"""
        if not self._is_owner(ctx):
            return

        if not script or not script.strip():
            return await ctx.send("❌ Missing BDFD script. Example: `t!bdfd $sum[1;2]`")

        try:
            output = await self._run_bdfd(script.strip(), ctx)
        except Exception as e:
            return await ctx.send(f"❌ BDFD Error: `{e}`")

        if output.strip():
            await ctx.send(output[:2000])


async def setup(bot):
    await bot.add_cog(BDFDCog(bot))

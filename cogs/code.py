import ast
import asyncio
import contextlib
import io
import json
import os
import re
import sys
import textwrap
import traceback
import zipfile
from typing import Optional

import discord
from discord.ext import commands

AUTO_APPLY_CONFIG_FILE = os.path.join("json", "auto_apply_config.json")
DEFAULT_OWNER_ID = 1278867909229285448
DEFAULT_CHANNEL_NAME = "auto-apply"


class CodeCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.auto_apply_channel_id: Optional[int] = None
        self.default_category_id: Optional[int] = None
        self._load_config()

    def _load_config(self):
        if not os.path.exists(AUTO_APPLY_CONFIG_FILE):
            return
        try:
            with open(AUTO_APPLY_CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            ch_id = data.get("channel_id")
            cat_id = data.get("category_id")
            self.auto_apply_channel_id = int(ch_id) if ch_id else None
            self.default_category_id = int(cat_id) if cat_id else None
        except Exception:
            pass

    def _save_config(self):
        os.makedirs("json", exist_ok=True)
        try:
            with open(AUTO_APPLY_CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "channel_id": self.auto_apply_channel_id,
                        "category_id": self.default_category_id,
                    },
                    f,
                    ensure_ascii=False,
                    indent=2,
                )
        except Exception:
            pass

    def _is_owner_id(self, user_id: int) -> bool:
        if user_id == DEFAULT_OWNER_ID:
            return True
        if self.bot.owner_id is not None and user_id == self.bot.owner_id:
            return True
        if self.bot.owner_ids is not None and user_id in self.bot.owner_ids:
            return True
        return False

    def _is_owner(self, ctx) -> bool:
        return self._is_owner_id(ctx.author.id)

    @staticmethod
    def _strip_code_block(text: str) -> str:
        stripped = text.strip()
        if stripped.startswith("```") and stripped.endswith("```") and len(stripped) >= 6:
            lines = stripped.splitlines()
            if len(lines) >= 2 and lines[-1].strip() == "```":
                return "\n".join(lines[1:-1]).strip("\n")
        return text

    @staticmethod
    async def _send_output(ctx, content: str, *, code_lang: str = None):
        if code_lang is not None:
            formatted = f"```{code_lang}\n{content}\n```"
        else:
            formatted = content

        if len(formatted) <= 2000:
            await ctx.send(formatted)
        else:
            buf = io.BytesIO(content.encode("utf-8"))
            await ctx.send(file=discord.File(buf, filename="output.txt"))

    async def _reload_ext(self, ext: str):
        if ext in self.bot.extensions:
            await self.bot.reload_extension(ext)
        else:
            await self.bot.load_extension(ext)

    async def _apply_attachment(self, att: discord.Attachment):
        raw = await att.read()
        saved, reloaded, failed, skipped = [], [], [], []
        fname = att.filename
        low = fname.lower()

        if low.endswith(".zip"):
            try:
                zf = zipfile.ZipFile(io.BytesIO(raw))
            except Exception as e:
                return saved, reloaded, [f"{fname}: zip không hợp lệ ({e})"], skipped

            with zf:
                for info in zf.infolist():
                    if info.is_dir():
                        continue
                    rel = os.path.normpath(info.filename).lstrip("/\\")
                    if rel.startswith("..") or os.path.isabs(rel):
                        skipped.append(info.filename)
                        continue
                    if rel.lower().endswith(".json"):
                        skipped.append(rel)
                        continue
                    os.makedirs(os.path.dirname(rel) or ".", exist_ok=True)
                    with open(rel, "wb") as f:
                        f.write(zf.read(info.filename))
                    saved.append(rel)
                    if rel.startswith("cogs" + os.sep) and rel.endswith(".py"):
                        ext = "cogs." + os.path.splitext(os.path.basename(rel))[0]
                        try:
                            await self._reload_ext(ext)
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
                await self._reload_ext(ext)
                reloaded.append(ext)
            except Exception as e:
                failed.append(f"{ext} ({e})")
        else:
            return saved, reloaded, [f"{fname}: chỉ hỗ trợ .zip hoặc .py"], skipped

        return saved, reloaded, failed, skipped

    @staticmethod
    def _format_apply_result(saved, reloaded, failed, skipped) -> str:
        lines = [
            f"✅ Đã cập nhật **{len(saved)}** file: `{'`, `'.join(saved) if saved else 'Không có'}`"
        ]
        if reloaded:
            lines.append(f"🔄 Đã reload: `{'`, `'.join(reloaded)}`")
        if failed:
            lines.append(f"❌ Lỗi reload: `{'; '.join(failed)}`")
        if skipped:
            lines.append(f"⏭️ Bỏ qua: `{'`, `'.join(skipped)}`")
        return "\n".join(lines)

    async def _create_private_apply_channel(
        self,
        guild: discord.Guild,
        category: Optional[discord.CategoryChannel] = None,
        name: str = DEFAULT_CHANNEL_NAME,
    ) -> discord.TextChannel:
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            guild.me: discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True,
                attach_files=True,
                manage_messages=True,
            ),
        }
        owner = guild.get_member(DEFAULT_OWNER_ID) or (
            guild.get_member(self.bot.owner_id) if self.bot.owner_id else None
        )
        if owner:
            overwrites[owner] = discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                attach_files=True,
                read_message_history=True,
            )
        return await guild.create_text_channel(
            name=name,
            category=category,
            overwrites=overwrites,
            topic="Kênh riêng cho Owner: thả file .zip hoặc .py vào đây bot tự cập nhật & reload.",
            reason="Tạo kênh auto-apply cog cho Owner",
        )

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if (message.content or "").lower().lstrip().startswith(("t!fileput", "t!fput")): return
        if not self.auto_apply_channel_id or message.channel.id != self.auto_apply_channel_id:
            return
        if message.author.bot or not self._is_owner_id(message.author.id):
            return
        if not message.attachments:
            return

        # Bỏ qua nếu người dùng đang gõ lệnh t!apply / t!updatezip để tránh chạy 2 lần
        content_low = (message.content or "").strip().lower()
        if any(content_low.startswith(p) for p in ("t!apply", "t!updatezip", "t?apply", ".apply")):
            return

        valid_atts = [
            a for a in message.attachments if a.filename.lower().endswith((".zip", ".py"))
        ]
        if not valid_atts:
            return

        all_saved, all_reloaded, all_failed, all_skipped = [], [], [], []
        for att in valid_atts:
            s, r, f, sk = await self._apply_attachment(att)
            all_saved.extend(s)
            all_reloaded.extend(r)
            all_failed.extend(f)
            all_skipped.extend(sk)

        await message.reply(
            self._format_apply_result(all_saved, all_reloaded, all_failed, all_skipped),
            mention_author=False,
        )

    async def _handle_dm(self, ctx, raw_input: str):
        parts = raw_input.lstrip().split(None, 2)
        if len(parts) < 3:
            return await ctx.send("❌ Thiếu tham số. Cú pháp: `t!code dm <user_id> <message>`")

        user_id_str, dm_message = parts[1], parts[2]
        cleaned_id = user_id_str.strip("<@!>")
        try:
            user_id = int(cleaned_id)
        except ValueError:
            return await ctx.send(f"❌ `user_id` không hợp lệ: `{user_id_str}`")

        try:
            user = await self.bot.fetch_user(user_id)
            await user.send(dm_message)
            await ctx.send(f"✅ Đã gửi DM tới `{user}` (`{user.id}`).")
        except discord.NotFound:
            await ctx.send(f"❌ Không tìm thấy user với ID `{user_id}`.")
        except discord.Forbidden:
            await ctx.send(f"❌ Không thể gửi DM tới `{user_id}` (user chặn DM hoặc không chung server).")
        except Exception as e:
            await ctx.send(f"❌ Lỗi khi gửi DM tới `{user_id}`: `{e}`")

    @commands.command(name="code")
    async def code(self, ctx, *, raw_input: str = None):
        """Thực thi code Python / gửi DM (chỉ Owner)"""
        if not self._is_owner(ctx):
            return

        if not raw_input or not raw_input.strip():
            return await ctx.send("❌ Thiếu đầu vào. Ví dụ: `t!code 1+1` hoặc `t!code dm <user_id> <message>`.")

        first_token = raw_input.lstrip().split(None, 1)[0].lower()
        if first_token == "dm":
            return await self._handle_dm(ctx, raw_input)

        code_text = textwrap.dedent(self._strip_code_block(raw_input)).strip()
        if not code_text:
            return await self._send_output(ctx, raw_input, code_lang="")

        try:
            tree = ast.parse(code_text, mode="exec")
        except SyntaxError:
            if re.search(r"\$[A-Za-z_][A-Za-z0-9_]*", code_text):
                bdfd_cog = self.bot.get_cog("BDFDCog")
                if bdfd_cog is not None:
                    try:
                        bdfd_out = await bdfd_cog._run_bdfd(code_text, ctx)
                    except Exception as e:
                        return await ctx.send(f"❌ BDFD Error: `{e}`")
                    if bdfd_out != code_text or "$" not in bdfd_out:
                        if bdfd_out.strip():
                            return await self._send_output(ctx, bdfd_out)
                        return
            return await self._send_output(ctx, code_text, code_lang="")

        if not tree.body:
            return await self._send_output(ctx, code_text, code_lang="")

        is_single_bare_name = (
            len(tree.body) == 1
            and isinstance(tree.body[0], ast.Expr)
            and isinstance(tree.body[0].value, ast.Name)
        )

        if isinstance(tree.body[-1], ast.Expr):
            tree.body[-1] = ast.Return(value=tree.body[-1].value)

        func_def = ast.AsyncFunctionDef(
            name="__ex",
            args=ast.arguments(
                posonlyargs=[],
                args=[],
                vararg=None,
                kwonlyargs=[],
                kw_defaults=[],
                kwarg=None,
                defaults=[],
            ),
            body=tree.body,
            decorator_list=[],
            returns=None,
        )
        wrapper_module = ast.Module(body=[func_def], type_ignores=[])
        ast.fix_missing_locations(wrapper_module)

        compiled = compile(wrapper_module, filename="<t!code>", mode="exec")

        called_ctx_send = False
        orig_send = ctx.send
        send_patched = False

        async def tracked_send(*args, **kwargs):
            nonlocal called_ctx_send
            called_ctx_send = True
            return await orig_send(*args, **kwargs)

        try:
            ctx.send = tracked_send
            send_patched = True
        except AttributeError:
            send_patched = False

        env = {
            "bot": self.bot,
            "ctx": ctx,
            "discord": discord,
            "commands": commands,
            "channel": ctx.channel,
            "author": ctx.author,
            "guild": ctx.guild,
            "message": ctx.message,
            "asyncio": asyncio,
            "os": os,
            "sys": sys,
            "__builtins__": __builtins__,
        }

        if is_single_bare_name:
            name_id = tree.body[0].value.id
            builtin_dict = __builtins__ if isinstance(__builtins__, dict) else vars(__builtins__)
            if name_id not in env and name_id not in builtin_dict:
                if send_patched and "send" in getattr(ctx, "__dict__", {}):
                    del ctx.send
                return await self._send_output(ctx, code_text, code_lang="")

        stdout_buf = io.StringIO()
        try:
            exec(compiled, env)
            with contextlib.redirect_stdout(stdout_buf):
                result = await env["__ex"]()
        except Exception:
            tb = traceback.format_exc()
            return await self._send_output(ctx, tb, code_lang="py")
        finally:
            if send_patched and "send" in getattr(ctx, "__dict__", {}):
                del ctx.send

        stdout_val = stdout_buf.getvalue()

        if stdout_val:
            await self._send_output(ctx, stdout_val.rstrip("\n"))

        if called_ctx_send or isinstance(result, discord.Message):
            return await self._send_output(ctx, code_text, code_lang="py")

        if result is not None:
            result_str = str(result)
            if result_str == "":
                result_str = repr(result)
            return await self._send_output(ctx, result_str)

        if not stdout_val:
            await ctx.send("✅ Đã thực thi (không có output).")

    @commands.command(name="apply", aliases=["updatezip"])
    async def apply_update(self, ctx):
        """(Owner) Đính kèm file .zip hoặc .py để cập nhật & reload cog trực tiếp trên Discord."""
        if not self._is_owner(ctx):
            return
        if not ctx.message.attachments:
            return await ctx.send("❌ Hãy đính kèm file `.zip` hoặc `.py` cùng với lệnh `t!apply`.")

        all_saved, all_reloaded, all_failed, all_skipped = [], [], [], []
        for att in ctx.message.attachments:
            s, r, f, sk = await self._apply_attachment(att)
            all_saved.extend(s)
            all_reloaded.extend(r)
            all_failed.extend(f)
            all_skipped.extend(sk)

        await ctx.send(self._format_apply_result(all_saved, all_reloaded, all_failed, all_skipped))

    @commands.command(name="autoapply", aliases=["applychannel", "setupapply"])
    async def auto_apply_setup(self, ctx, target: Optional[str] = None, channel_name: Optional[str] = None):
        """(Owner) Tạo hoặc gắn kênh tự động apply + reload file .zip/.py."""
        if not self._is_owner(ctx):
            return
        if not ctx.guild:
            return await ctx.send("❌ Lệnh này chỉ dùng trong server.")

        # Hỗ trợ #kênh có sẵn hoặc ID kênh/danh mục
        if target:
            cleaned = target.strip("<#>").strip()
            if not cleaned.isdigit():
                return await ctx.send(
                    "❌ Sai định dạng. Dùng:\n"
                    "• `t!autoapply` — tự tạo kênh `auto-apply` (trong danh mục đã lưu nếu có)\n"
                    "• `t!autoapply <id_danh_mục> [tên_kênh]` — tự tạo kênh mới trong danh mục đó\n"
                    "• `t!autoapply #kênh` — dùng kênh có sẵn"
                )
            obj_id = int(cleaned)
            obj = ctx.guild.get_channel(obj_id)

            if isinstance(obj, discord.TextChannel):
                self.auto_apply_channel_id = obj.id
                self._save_config()
                return await ctx.send(
                    f"✅ Đã bật auto-apply tại {obj.mention}.\n"
                    f"Từ giờ thả file `.zip` hoặc `.py` vào đó bot sẽ tự cập nhật & reload!"
                )

            if isinstance(obj, discord.CategoryChannel):
                self.default_category_id = obj.id
                name = (channel_name or DEFAULT_CHANNEL_NAME).strip()
                try:
                    ch = await self._create_private_apply_channel(ctx.guild, category=obj, name=name)
                except discord.Forbidden:
                    return await ctx.send("❌ Bot thiếu quyền **Quản lý kênh (Manage Channels)** để tạo kênh.")
                except Exception as e:
                    return await ctx.send(f"❌ Không tạo được kênh: `{e}`")
                self.auto_apply_channel_id = ch.id
                self._save_config()
                return await ctx.send(
                    f"✅ Đã tạo kênh riêng {ch.mention} trong danh mục **{obj.name}** (`{obj.id}`) và bật auto-apply!\n"
                    f"Thả file `.zip` hoặc `.py` vào đó bot tự cập nhật & reload luôn."
                )

            return await ctx.send(f"❌ Không tìm thấy kênh hoặc danh mục có ID `{obj_id}` trong server này.")

        # Không truyền tham số -> tự tạo kênh mới trong danh mục mặc định (nếu có)
        category = None
        if self.default_category_id:
            found = ctx.guild.get_channel(self.default_category_id)
            if isinstance(found, discord.CategoryChannel):
                category = found

        try:
            ch = await self._create_private_apply_channel(
                ctx.guild, category=category, name=DEFAULT_CHANNEL_NAME
            )
        except discord.Forbidden:
            return await ctx.send("❌ Bot thiếu quyền **Quản lý kênh (Manage Channels)** để tạo kênh.")
        except Exception as e:
            return await ctx.send(f"❌ Không tạo được kênh: `{e}`")

        self.auto_apply_channel_id = ch.id
        self._save_config()
        cat_note = f" trong danh mục **{category.name}** (`{category.id}`)" if category else ""
        await ctx.send(
            f"✅ Đã tạo kênh riêng {ch.mention}{cat_note} và bật auto-apply!\n"
            f"Thả file `.zip` hoặc `.py` vào đó bot tự cập nhật & reload luôn."
        )

    @commands.command(name="setapplycat", aliases=["applycat"])
    async def set_apply_category(self, ctx, category_id: str = ""):
        """(Owner) Lưu ID danh mục mặc định để tạo kênh auto-apply."""
        if not self._is_owner(ctx):
            return
        if not ctx.guild:
            return await ctx.send("❌ Lệnh này chỉ dùng trong server.")
        cleaned = category_id.strip()
        if not cleaned.isdigit():
            return await ctx.send("❌ Cách dùng: `t!setapplycat <id_danh_mục>`")
        cat_id = int(cleaned)
        cat = ctx.guild.get_channel(cat_id)
        if not isinstance(cat, discord.CategoryChannel):
            return await ctx.send(f"❌ ID `{cat_id}` không phải là danh mục (Category) trong server này.")
        self.default_category_id = cat.id
        self._save_config()
        await ctx.send(f"✅ Đã lưu danh mục mặc định: **{cat.name}** (`{cat.id}`).")

    @commands.command(name="autoapplyoff", aliases=["stopapply"])
    async def auto_apply_off(self, ctx):
        """(Owner) Tắt chế độ tự động apply file trên kênh."""
        if not self._is_owner(ctx):
            return
        self.auto_apply_channel_id = None
        self._save_config()
        await ctx.send("✅ Đã tắt auto-apply.")

    @commands.command(name="autoapplystatus")
    async def auto_apply_status(self, ctx):
        """(Owner) Xem cấu hình kênh auto-apply hiện tại."""
        if not self._is_owner(ctx):
            return
        ch_txt = f"<#{self.auto_apply_channel_id}> (`{self.auto_apply_channel_id}`)" if self.auto_apply_channel_id else "Chưa bật"
        cat_txt = f"`{self.default_category_id}`" if self.default_category_id else "Chưa đặt"
        await ctx.send(
            f"⚙️ **Trạng thái Auto-Apply:**\n"
            f"• Kênh theo dõi: {ch_txt}\n"
            f"• Danh mục mặc định: {cat_txt}"
        )


async def setup(bot):
    await bot.add_cog(CodeCog(bot))

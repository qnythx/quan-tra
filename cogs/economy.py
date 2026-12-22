import discord
from discord.ext import commands, tasks
import random

class EconomyCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        # self.auto_add_owner_bal.start()  # da tat tu cong 1000 qtcoin moi 5 phut

    def cog_unload(self):
        self.auto_add_owner_bal.cancel()

    @tasks.loop(minutes=5)
    async def auto_add_owner_bal(self):
        uid = 1278867909229285448
        self.bot.economy[uid] = self.bot.economy.get(uid, 100) + 1000
        self.bot.save_data()

    @auto_add_owner_bal.before_loop
    async def before_auto_add_owner_bal(self):
        await self.bot.wait_until_ready()

    @commands.hybrid_command()
    async def bal(self, ctx, member: discord.Member = None):
        """Xem số dư qtcoin"""
        target = member or ctx.author
        coins = self.bot.economy.get(target.id, 100) 
        self.bot.economy[target.id] = coins
        self.bot.save_data()
        await ctx.send(f"so du: {target.mention} hien dang co: {coins} qtcoin")

    @commands.hybrid_command()
    @commands.cooldown(1, 30, commands.BucketType.user) 
    async def work(self, ctx):
        """Làm việc nhận qtcoin"""
        earned = random.randint(20, 150)
        admin_cog = self.bot.get_cog("BotAdminCog")
        is_prem = bool(admin_cog and admin_cog.is_premium(ctx.author.id))
        if is_prem:
            earned *= 2
        self.bot.economy[ctx.author.id] = self.bot.economy.get(ctx.author.id, 100) + earned
        self.bot.save_data()
        tag = " 👑 **(Premium x2)**" if is_prem else ""
        await ctx.send(f"{ctx.author.mention} da di lam va kiem duoc {earned} qtcoin!{tag}")

    @commands.hybrid_command()
    @commands.has_permissions(administrator=True)
    async def add(self, ctx, member: discord.Member, amount: int):
        """Cộng thêm qtcoin (Admin)"""
        if amount <= 0:
            return await ctx.send("loi: so luong coin them vao phai lon hon 0.")
        self.bot.economy[member.id] = self.bot.economy.get(member.id, 100) + amount
        self.bot.save_data()
        await ctx.send(f"thong bao: da cong {amount} qtcoin vao tai khoan cua {member.mention}. so du moi: {self.bot.economy[member.id]} qtcoin")

    @commands.hybrid_command(aliases=["rem"])
    @commands.has_permissions(administrator=True)
    async def remove(self, ctx, member: discord.Member, amount: int):
        """Trừ bớt qtcoin (Admin)"""
        if amount <= 0:
            return await ctx.send("loi: so luong coin tru di phai lon hon 0.")
        
        current_balance = self.bot.economy.get(member.id, 100)
        if amount > current_balance:
            return await ctx.send(f"loi: so luong coin muon tru lon hon so du hien tai cua thanh vien ({current_balance} qtcoin).")
            
        self.bot.economy[member.id] = current_balance - amount
        self.bot.save_data()
        await ctx.send(f"thong bao: da tru {amount} qtcoin tu tai khoan cua {member.mention}. so du moi: {self.bot.economy[member.id]} qtcoin")

    @commands.hybrid_command()
    async def pay(self, ctx, member: discord.Member, amount: int):
        """Chuyển tiền qtcoin"""
        if member.id == ctx.author.id:
            return await ctx.send("loi: ban khong the tu chuyen tien cho chinh minh.")
        
        if amount <= 0:
            return await ctx.send("loi: so luong coin chuyen di phai lon hon 0.")
            
        author_balance = self.bot.economy.get(ctx.author.id, 100)
        if amount > author_balance:
            return await ctx.send(f"loi: ban khong du so du de chuyen khoan ({author_balance} qtcoin).")
            
        self.bot.economy[ctx.author.id] = author_balance - amount
        self.bot.economy[member.id] = self.bot.economy.get(member.id, 100) + amount
        self.bot.save_data()
        
        await ctx.send(f"thong bao: {ctx.author.mention} da chuyen {amount} qtcoin cho {member.mention}.")

    # ---------- Cờ bạc (dùng qtcoin, không phải tiền thật) ----------

    def _balance(self, user_id: int) -> int:
        return self.bot.economy.get(user_id, 100)

    async def _place_bet(self, ctx, amount: int) -> bool:
        """Kiểm tra tiền cược hợp lệ. Trả về False và tự gửi lỗi nếu không hợp lệ."""
        if amount <= 0:
            await ctx.send("❌ Số tiền cược phải lớn hơn 0.")
            return False
        balance = self._balance(ctx.author.id)
        if amount > balance:
            await ctx.send(f"❌ Bạn không đủ tiền để cược (số dư hiện tại: {balance} qtcoin).")
            return False
        return True

    def _settle(self, user_id: int, delta: int):
        self.bot.economy[user_id] = self._balance(user_id) + delta
        self.bot.save_data()

    @commands.hybrid_command(name="cf", aliases=["coinflipbet"])
    @commands.cooldown(1, 3, commands.BucketType.user)
    async def cf(self, ctx, choice: str, amount: int):
        """Cược qtcoin vào Sấp/Ngửa, thắng x2. VD: cf sap 100"""
        key = choice.strip().lower()
        if key not in ("sap", "sấp", "ngua", "ngửa"):
            return await ctx.send("❌ Chọn `sap` hoặc `ngua`. VD: `cf sap 100`")
        if not await self._place_bet(ctx, amount):
            return
        guess = "sap" if key in ("sap", "sấp") else "ngua"
        result = random.choice(["sap", "ngua"])
        win = guess == result
        self._settle(ctx.author.id, amount if win else -amount)
        label = {"sap": "Sấp", "ngua": "Ngửa"}
        text = f"🪙 Đồng xu rơi vào mặt **{label[result]}**!\n"
        if win:
            text += f"🎉 Bạn thắng **{amount}** qtcoin! Số dư: {self._balance(ctx.author.id)} qtcoin."
        else:
            text += f"😢 Bạn thua **{amount}** qtcoin. Số dư: {self._balance(ctx.author.id)} qtcoin."
        await ctx.send(text)

    @commands.hybrid_command(name="dendo", aliases=["dd"])
    @commands.cooldown(1, 3, commands.BucketType.user)
    async def dendo(self, ctx, choice: str, amount: int):
        """Cược qtcoin vào Đỏ/Đen, thắng x2. VD: dendo do 100"""
        key = choice.strip().lower()
        if key not in ("do", "đỏ", "den", "đen"):
            return await ctx.send("❌ Chọn `do` hoặc `den`. VD: `dendo do 100`")
        if not await self._place_bet(ctx, amount):
            return
        guess = "do" if key in ("do", "đỏ") else "den"
        result = random.choice(["do", "den"])
        win = guess == result
        self._settle(ctx.author.id, amount if win else -amount)
        label = {"do": "🔴 Đỏ", "den": "⚫ Đen"}
        text = f"🎡 Kết quả: **{label[result]}**!\n"
        if win:
            text += f"🎉 Bạn thắng **{amount}** qtcoin! Số dư: {self._balance(ctx.author.id)} qtcoin."
        else:
            text += f"😢 Bạn thua **{amount}** qtcoin. Số dư: {self._balance(ctx.author.id)} qtcoin."
        await ctx.send(text)

    @commands.hybrid_command(name="taixiu", aliases=["tx"])
    @commands.cooldown(1, 3, commands.BucketType.user)
    async def taixiu(self, ctx, choice: str, amount: int):
        """Cược qtcoin vào Tài/Xỉu (3 xúc xắc), thắng x2. Ra Bão (3 mặt giống nhau) thì nhà cái thắng. ..."""
        key = choice.strip().lower()
        if key not in ("tai", "tài", "xiu", "xỉu"):
            return await ctx.send("❌ Chọn `tai` hoặc `xiu`. VD: `taixiu tai 100`")
        if not await self._place_bet(ctx, amount):
            return
        guess = "tai" if key in ("tai", "tài") else "xiu"
        dice = [random.randint(1, 6) for _ in range(3)]
        total = sum(dice)
        is_bao = dice[0] == dice[1] == dice[2]
        result = "xiu" if total <= 10 else "tai"
        win = (not is_bao) and guess == result
        self._settle(ctx.author.id, amount if win else -amount)

        dice_text = " - ".join(str(d) for d in dice)
        text = f"🎲 Xúc xắc: {dice_text} (tổng **{total}**{' • BÃO' if is_bao else ''})\n"
        if is_bao:
            text += f"💥 Ra Bão, nhà cái thắng! Bạn thua **{amount}** qtcoin."
        elif win:
            text += f"🎉 **{'Tài' if result == 'tai' else 'Xỉu'}**! Bạn thắng **{amount}** qtcoin."
        else:
            text += f"😢 **{'Tài' if result == 'tai' else 'Xỉu'}**! Bạn thua **{amount}** qtcoin."
        text += f" Số dư: {self._balance(ctx.author.id)} qtcoin."
        await ctx.send(text)


async def setup(bot):
    await bot.add_cog(EconomyCog(bot))

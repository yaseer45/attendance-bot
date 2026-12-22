import os, json, asyncio, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
def keep_alive():
    port = int(os.environ.get("PORT", 10000))
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200); self.end_headers(); self.wfile.write(b"Attendance Bot Alive!")
        def log_message(self,*a): pass
    threading.Thread(target=HTTPServer(("0.0.0.0",port),H).serve_forever,daemon=True).start()
keep_alive()

import discord
from discord.ext import commands, tasks
from datetime import datetime, timedelta

TOKEN = os.getenv("DISCORD_TOKEN")
intents = discord.Intents.all()
bot = commands.Bot(command_prefix="-", intents=intents)

ADMIN_ROLE = 1550653877282410596
MIDDLE_ROLE = 1556683119984255016
HIGH_ROLE = 1552040939487363203
LOG_ROOM = 1560106106867421235
PANEL_ROOM = 1560106106867421235 # غيره لروم الدخول اذا تبي

VOICE_ROOMS = [1555779860234768474,1555779825996660837,1555779775065362533,1555779729859153920,1555779650691665920,1555779695897739345,1555779618550718544,1555779437855907850,1555778970614767759,1555778730184671295,1555777167168901191,1555772652940042290]

SHIFT_FILE="shifts.json"
HOURS_FILE="hours.json"
def load_json(p):
    try:
        with open(p,"r") as f: return json.load(f)
    except: return {}
def save_json(p,d):
    with open(p,"w") as f: json.dump(d,f)
def get_shifts(): return load_json(SHIFT_FILE)
def get_hours(): return load_json(HOURS_FILE)

def has(m,rid): return rid in [r.id for r in m.roles] or m.guild_permissions.administrator
def is_admin(m): return has(m, ADMIN_ROLE)
def is_middle(m): return has(m, MIDDLE_ROLE)
def is_high(m): return has(m, HIGH_ROLE)

def fmt(sec):
    sec=int(sec); h=sec//3600; mi=(sec%3600)//60; s=sec%60
    return f"{h:02d} : {mi:02d} : {s:02d}"
def fmt_text(sec):
    sec=int(sec); h=sec//3600; mi=(sec%3600)//60; s=sec%60
    return f"{h} ساعة و {mi} دقيقة و {s} ثانية"

async def send_log(guild, embed):
    ch=guild.get_channel(LOG_ROOM)
    if ch: await ch.send(embed=embed)
async def send_dm(user, embed, view=None):
    try:
        if view: await user.send(embed=embed, view=view)
        else: await user.send(embed=embed)
        return True
    except: return False

# ===== زر صاحي =====
PENDING_AFK={}
class AwakeView(discord.ui.View):
    def __init__(self, uid): super().__init__(timeout=120); self.uid=uid
    @discord.ui.button(label="صاحي ✅", style=discord.ButtonStyle.green, custom_id="awake_btn")
    async def awake(self, interaction, button):
        if interaction.user.id != self.uid:
            return await interaction.response.send_message("مو لك!", ephemeral=True)
        PENDING_AFK[self.uid]=True
        await interaction.response.send_message("تمام، كمل دوامك ✅", ephemeral=True)
        self.stop()

# ===== اضافة / خصم ساعات =====
class HoursModal(discord.ui.Modal):
    def __init__(self, mode):
        super().__init__(title="اضافة ساعات" if mode=="add" else "خصم ساعات"); self.mode=mode
        self.user_input=discord.ui.TextInput(label="يوزر الشخص", placeholder="yaseer او @yaseer او الايدي", required=True)
        self.amount=discord.ui.TextInput(label="كم دقيقة؟", placeholder="مثال: 60 = ساعة", required=True)
        self.reason=discord.ui.TextInput(label="السبب", placeholder="مثال: تعويض", required=False)
        self.add_item(self.user_input); self.add_item(self.amount); self.add_item(self.reason)
    async def on_submit(self, interaction):
        if not is_middle(interaction.user):
            return await interaction.response.send_message("الوسطى بس يقدر يضيف ويخصم!", ephemeral=True)
        # حل اليوزر
        t=self.user_input.value.strip().replace("<@","").replace(">","").replace("!","").replace("@","")
        member=None
        if t.isdigit(): member=interaction.guild.get_member(int(t))
        if not member: member=interaction.guild.get_member_named(t)
        if not member:
            for m in interaction.guild.members:
                if m.name.lower()==t.lower() or m.display_name.lower()==t.lower(): member=m; break
        if not member: return await interaction.response.send_message("ما لقيت الشخص!", ephemeral=True)
        try: mins=int(self.amount.value)
        except: return await interaction.response.send_message("الرقم غلط! حط دقايق بس", ephemeral=True)
        secs=mins*60
        if self.mode=="remove": secs=-secs
        hours=get_hours(); uid=str(member.id)
        if uid not in hours: hours[uid]={"total":0,"count":0}
        hours[uid]["total"]+=secs
        if hours[uid]["total"]<0: hours[uid]["total"]=0
        save_json(HOURS_FILE, hours)
        await interaction.response.send_message(f"تم! {member.mention} صار عنده **{fmt(hours[uid]['total'])}**\nالسبب: {self.reason.value or 'بدون سبب'}", ephemeral=True)
        await send_log(interaction.guild, discord.Embed(title="تعديل ساعات" if self.mode=="add" else "خصم ساعات", description=f"الشخص: {member.mention}\nالكمية: {'+' if secs>0 else ''}{mins} دقيقة\nالسبب: {self.reason.value or 'بدون سبب'}\nبواسطة: {interaction.user.mention}\nصار عنده: {fmt(hours[uid]['total'])}", color=0xFFD700 if self.mode=="add" else 0xff0000))

# ===== بانل الدوام =====
class AttendanceView(discord.ui.View):
    def __init__(self): super().__init__(timeout=None)
    @discord.ui.button(label="تسجيل دخول", style=discord.ButtonStyle.green, emoji="🟢", custom_id="att_login", row=0)
    async def login(self, interaction, button):
        m=interaction.user
        if not is_admin(m): return await interaction.response.send_message("الاداري بس يقدر يسجل دخول!", ephemeral=True)
        # لازم فويس
        mem=interaction.guild.get_member(m.id)
        if not mem or not mem.voice or not mem.voice.channel or mem.voice.channel.id not in VOICE_ROOMS:
            return await interaction.response.send_message("لازم تكون داخل واحد من رومات الصوت حق الادارة عشان تسجل دخول!", ephemeral=True)
        shifts=get_shifts(); uid=str(m.id)
        if uid in shifts:
            st=datetime.fromisoformat(shifts[uid])
            return await interaction.response.send_message(f"انت مداوم اصلا من {st.strftime('%H:%M')}!", ephemeral=True)
        shifts[uid]=datetime.now().isoformat(); save_json(SHIFT_FILE, shifts)
        now=datetime.now()
        e=discord.Embed(title="Brave Town | بريف تاون", description=f"**نظام الرقابة**\nسجل دخولك وانت داخل الروم الصوتي\n\n**الشخص:** {m.mention}\n**وقت الدخول:** {now.strftime('%d/%m/%Y %H:%M:%S')}\n**الروم الصوتي:** {mem.voice.channel.mention}", color=0x00ff00)
        if interaction.guild.banner: e.set_image(url=interaction.guild.banner.url)
        if interaction.guild.icon: e.set_thumbnail(url=interaction.guild.icon.url)
        await interaction.response.send_message(embed=e, ephemeral=True)
        # خاص زي بوت المحاسبة
        dm=discord.Embed(title="✅ تم تسجيل دخولك", description=f"السيرفر: {interaction.guild.name}\n\n**وقت الدخول:** {now.strftime('%d/%m/%Y %H:%M:%S')}\n**الروم:** {mem.voice.channel.name}\n\nخلك صاحي، كل 15 دقيقة بنرسل لك تنبيه ولازم تضغط صاحي، اذا ما ضغطت بنطردك من الفويس وتروح عليك نقاط هالدخول.", color=0x00ff00)
        if interaction.guild.banner: dm.set_image(url=interaction.guild.banner.url)
        await send_dm(m, dm)
        await send_log(interaction.guild, discord.Embed(title="🟢 تسجيل دخول", description=f"**الشخص:** {m.mention}\n**الوقت:** {now.strftime('%d/%m/%Y %H:%M:%S')}\n**الروم الصوتي:** {mem.voice.channel.mention}", color=0x00ff00))
    @discord.ui.button(label="تسجيل خروج", style=discord.ButtonStyle.red, emoji="🔴", custom_id="att_logout", row=0)
    async def logout(self, interaction, button):
        m=interaction.user
        if not is_admin(m): return await interaction.response.send_message("الاداري بس!", ephemeral=True)
        shifts=get_shifts(); uid=str(m.id)
        if uid not in shifts: return await interaction.response.send_message("انت مو مداوم! سجل دخول اول", ephemeral=True)
        start=datetime.fromisoformat(shifts[uid]); now=datetime.now(); diff=(now-start).total_seconds()
        del shifts[uid]; save_json(SHIFT_FILE, shifts)
        hours=get_hours()
        if uid not in hours: hours[uid]={"total":0,"count":0}
        hours[uid]["total"]+=diff; hours[uid]["count"]+=1; save_json(HOURS_FILE, hours)
        total=hours[uid]["total"]
        e=discord.Embed(title="تم تسجيل خروجك", description=f"**الشخص:** {m.mention}\n**دخلت:** {start.strftime('%H:%M:%S')}\n**طلعت:** {now.strftime('%H:%M:%S')}\n**قعدت هالمرة:** {fmt(diff)} ({fmt_text(diff)})\n**مجموع ساعاتك:** {fmt(total)}", color=0xff0000)
        if interaction.guild.banner: e.set_image(url=interaction.guild.banner.url)
        await interaction.response.send_message(embed=e, ephemeral=True)
        dm=discord.Embed(title="👋 تم تسجيل خروجك", description=f"السيرفر: {interaction.guild.name}\n\n**دخلت:** {start.strftime('%d/%m %H:%M:%S')}\n**طلعت:** {now.strftime('%d/%m %H:%M:%S')}\n**قعدت هالمرة:** {fmt(diff)}\n**مجموع ساعاتك:** {fmt(total)}\n**عدد مرات دوامك:** {hours[uid]['count']} مرة", color=0xff9900)
        if interaction.guild.banner: dm.set_image(url=interaction.guild.banner.url)
        await send_dm(m, dm)
        await send_log(interaction.guild, discord.Embed(title="🔴 تسجيل خروج", description=f"**الشخص:** {m.mention}\n**قعد:** {fmt(diff)}\n**مجموعه:** {fmt(total)}\n**الوقت:** {now.strftime('%d/%m/%Y %H:%M:%S')}", color=0xff0000))
    @discord.ui.button(label="التوب", style=discord.ButtonStyle.blurple, emoji="🏆", custom_id="att_top", row=0)
    async def top(self, interaction, button):
        hours=get_hours()
        if not hours: return await interaction.response.send_message("ما فيه ساعات لسا!", ephemeral=True)
        top_sorted=sorted(hours.items(), key=lambda x: x[1]["total"], reverse=True)[:10]
        lines=[]
        lines.append("╔══════════════════════════════════╗")
        lines.append("║  🏆 توب ساعات الدوام - Brave Town  ║")
        lines.append("╠════╦════════════════╦═════════════╣")
        lines.append("║ #  ║ الاسم           ║  الوقت       ║")
        lines.append("╠════╬════════════════╬═════════════╣")
        for i,(uid,d) in enumerate(top_sorted,1):
            mem=interaction.guild.get_member(int(uid))
            name=(mem.display_name if mem else f"ID:{uid}")[:14]
            lines.append(f"║ {i:<2} ║ {name:<14} ║ {fmt(d['total'])} ║")
        lines.append("╚════╩════════════════╩═════════════╝")
        txt="\n".join(lines)
        e=discord.Embed(title="🏆 التوب - ساعات الدوام", description=f"```\n{txt}\n```\n**بالثواني والدقايق والساعات**", color=0xFFD700)
        if interaction.guild.banner: e.set_image(url=interaction.guild.banner.url)
        await interaction.response.send_message(embed=e, ephemeral=True)
    @discord.ui.button(label="اضافة ساعات", style=discord.ButtonStyle.gray, emoji="➕", custom_id="att_add", row=0)
    async def add(self, interaction, button):
        if not is_middle(interaction.user): return await interaction.response.send_message("الوسطى بس يقدر يضيف!", ephemeral=True)
        await interaction.response.send_modal(HoursModal("add"))
    @discord.ui.button(label="خصم ساعات", style=discord.ButtonStyle.gray, emoji="➖", custom_id="att_remove", row=0)
    async def rem(self, interaction, button):
        if not is_middle(interaction.user): return await interaction.response.send_message("الوسطى بس يقدر يخصم!", ephemeral=True)
        await interaction.response.send_modal(HoursModal("remove"))

# ===== اوامر الادارة على شخص =====
class TimeoutModal(discord.ui.Modal):
    def __init__(self, target_id, mode):
        super().__init__(title="تايم ميوت" if mode=="timeout" else "دفن"); self.target_id=target_id; self.mode=mode
        self.dur=discord.ui.TextInput(label="كم دقيقة؟", placeholder="مثال: 10", required=True)
        self.reason=discord.ui.TextInput(label="السبب", placeholder="مثال: مخالفة", required=False)
        self.add_item(self.dur); self.add_item(self.reason)
    async def on_submit(self, interaction):
        if not is_admin(interaction.user): return await interaction.response.send_message("الاداري بس!", ephemeral=True)
        mem=interaction.guild.get_member(self.target_id)
        if not mem: return await interaction.response.send_message("الشخص طلع من السيرفر!", ephemeral=True)
        try: mins=int(self.dur.value)
        except: return await interaction.response.send_message("الرقم غلط!", ephemeral=True)
        try: await mem.timeout(timedelta(minutes=mins), reason=self.reason.value or "تايم ميوت")
        except: return await interaction.response.send_message("ما قدرت اعطيه تايم! تأكد رتبتي اعلى منه", ephemeral=True)
        label="تايم ميوت" if self.mode=="timeout" else "دفن"
        await interaction.response.send_message(f"تم {label} {mem.mention} لمدة {mins} دقيقة\nالسبب: {self.reason.value or 'بدون سبب'}", ephemeral=True)
        await send_log(interaction.guild, discord.Embed(title=label, description=f"الشخص: {mem.mention}\nالمدة: {mins} دقيقة\nالسبب: {self.reason.value or 'بدون سبب'}\nبواسطة: {interaction.user.mention}", color=0xff9900))

class AdminActionsView(discord.ui.View):
    def __init__(self, target_id): super().__init__(timeout=120); self.target_id=target_id
    @discord.ui.button(label="تايم ميوت", style=discord.ButtonStyle.gray, emoji="🔇", custom_id="adm_timeout")
    async def timeout_btn(self, interaction, button):
        if not is_admin(interaction.user): return await interaction.response.send_message("الاداري بس!", ephemeral=True)
        await interaction.response.send_modal(TimeoutModal(self.target_id, "timeout"))
    @discord.ui.button(label="دفن", style=discord.ButtonStyle.gray, emoji="⚰️", custom_id="adm_bury")
    async def bury(self, interaction, button):
        if not is_admin(interaction.user): return await interaction.response.send_message("الاداري بس!", ephemeral=True)
        await interaction.response.send_modal(TimeoutModal(self.target_id, "bury"))
    @discord.ui.button(label="ديسكونكت", style=discord.ButtonStyle.gray, emoji="🔌", custom_id="adm_disconnect")
    async def disc(self, interaction, button):
        if not is_admin(interaction.user): return await interaction.response.send_message("الاداري بس!", ephemeral=True)
        mem=interaction.guild.get_member(self.target_id)
        if not mem or not mem.voice: return await interaction.response.send_message("الشخص مو بالفويس!", ephemeral=True)
        try: await mem.move_to(None)
        except: return await interaction.response.send_message("ما قدرت اطرده من الفويس!", ephemeral=True)
        await interaction.response.send_message(f"تم طرد {mem.mention} من الفويس", ephemeral=True)
        await send_log(interaction.guild, discord.Embed(title="ديسكونكت", description=f"الشخص: {mem.mention}\nبواسطة: {interaction.user.mention}", color=0xff9900))
    @discord.ui.button(label="كيك - طرد من سيرفر", style=discord.ButtonStyle.red, emoji="👢", custom_id="adm_kick")
    async def kick(self, interaction, button):
        if not is_high(interaction.user): return await interaction.response.send_message("العليا بس تقدر تستخدم كيك! رتبة 1552040939487363203", ephemeral=True)
        mem=interaction.guild.get_member(self.target_id)
        if not mem: return await interaction.response.send_message("الشخص مو بالسيرفر!", ephemeral=True)
        try: await mem.kick(reason=f"كيك بواسطة {interaction.user}")
        except: return await interaction.response.send_message("ما قدرت اكيكه! تأكد رتبتي اعلى منه", ephemeral=True)
        await interaction.response.send_message(f"تم كيك {mem.mention} من السيرفر", ephemeral=True)
        await send_log(interaction.guild, discord.Embed(title="كيك", description=f"الشخص: {mem.mention}\nبواسطة: {interaction.user.mention}", color=0xff0000))
    @discord.ui.button(label="باند - طرد نهائي", style=discord.ButtonStyle.red, emoji="🔨", custom_id="adm_ban")
    async def ban(self, interaction, button):
        if not is_high(interaction.user): return await interaction.response.send_message("العليا بس تقدر تستخدم باند! رتبة 1552040939487363203", ephemeral=True)
        mem=interaction.guild.get_member(self.target_id)
        if not mem: return await interaction.response.send_message("الشخص مو بالسيرفر!", ephemeral=True)
        try: await mem.ban(reason=f"باند بواسطة {interaction.user}", delete_message_days=0)
        except: return await interaction.response.send_message("ما قدرت ابنده! تأكد رتبتي اعلى منه", ephemeral=True)
        await interaction.response.send_message(f"تم باند {mem.mention} من السيرفر", ephemeral=True)
        await send_log(interaction.guild, discord.Embed(title="باند", description=f"الشخص: {mem.mention}\nبواسطة: {interaction.user.mention}", color=0xff0000))

# ===== فحص صاحي كل 15 دقيقة =====
@tasks.loop(minutes=15)
async def afk_check():
    shifts=get_shifts()
    if not shifts: return
    for uid in list(shifts.keys()):
        # اذا مسجل خروج خلاص لا ترسل
        if uid not in get_shifts(): continue
        for guild in bot.guilds:
            mem=guild.get_member(int(uid))
            if not mem: continue
            if not is_admin(mem): continue
            PENDING_AFK[int(uid)]=False
            e=discord.Embed(title="⏰ تنبيه دوام", description=f"هلا {mem.mention}\n\nانت مداوم الحين، لازم تضغط **صاحي** خلال دقيقتين\n\nاذا ما ضغطت بنطردك من الفويس وتروح عليك نقاط هالدخول!", color=0xffcc00)
            if guild.banner: e.set_image(url=guild.banner.url)
            sent=await send_dm(mem, e, view=AwakeView(int(uid)))
            if not sent: continue
            await asyncio.sleep(120)
            if not PENDING_AFK.get(int(uid), False):
                # ما ضغط صاحي
                shifts2=get_shifts()
                if uid in shifts2:
                    start=datetime.fromisoformat(shifts2[uid])
                    # احذف الدخول بدون ما تحسب نقاطه
                    del shifts2[uid]; save_json(SHIFT_FILE, shifts2)
                    # اطرده من الفويس
                    try:
                        if mem.voice and mem.voice.channel:
                            await mem.move_to(None)
                    except: pass
                    dm2=discord.Embed(title="❌ تم طردك من الفويس", description=f"ما ضغطت صاحي خلال دقيقتين\nتم الغاء دخولك وما انحسبت لك نقاط هالدخول\nدخولك كان من {start.strftime('%H:%M')} وتلغى", color=0xff0000)
                    await send_dm(mem, dm2)
                    await send_log(guild, discord.Embed(title="طرد AFK - ما ضغط صاحي", description=f"الشخص: {mem.mention}\nكان مداوم من {start.strftime('%H:%M')}\nتم طرده من الفويس وما انحسبت له نقاط هالدخول", color=0xff0000))
            PENDING_AFK.pop(int(uid), None)

@afk_check.before_loop
async def before_afk(): await bot.wait_until_ready()

@bot.command(name="بانل_دوام")
async def panel_cmd(ctx):
    if not ctx.author.guild_permissions.administrator: return await ctx.send("ادارة بس!")
    e=discord.Embed(title="Brave Town | بريف تاون", description="**نظام الرقابة**\nسجل دخولك وانت داخل الروم الصوتي\n\n**شروط الدخول:**\n- لازم تكون اداري\n- لازم تكون داخل روم صوتي حق الادارة\n\n**تنبيه:** كل 15 دقيقة بيجيك تنبيه بالخاص ولازم تضغط صاحي", color=0x2a0a5e)
    if ctx.guild.banner: e.set_image(url=ctx.guild.banner.url)
    if ctx.guild.icon: e.set_thumbnail(url=ctx.guild.icon.url)
    e.set_footer(text="Brave Town CFW")
    ch=ctx.guild.get_channel(PANEL_ROOM)
    await ch.send(embed=e, view=AttendanceView())
    await ctx.send("تم انرسل بانل الدوام")

@bot.event
async def on_message(message):
    if message.author.bot or not message.guild:
        await bot.process_commands(message); return
    content=message.content.strip()
    # -اوامر @شخص
    if content.startswith("-اوامر"):
        if not is_admin(message.author):
            await message.channel.send("الاداري بس يقدر يستخدم اوامر!")
            await bot.process_commands(message); return
        parts=content.split()
        if len(parts)<2:
            await message.channel.send("الطريقة: `-اوامر @الشخص`")
            await bot.process_commands(message); return
        t=parts[1].replace("<@","").replace(">","").replace("!","")
        if not t.isdigit():
            await message.channel.send("منشن الشخص صح!")
            await bot.process_commands(message); return
        mem=message.guild.get_member(int(t))
        if not mem:
            await message.channel.send("الشخص مو بالسيرفر!")
            await bot.process_commands(message); return
        e=discord.Embed(title=f"اوامر الادارة - {mem.display_name}", description=f"**الشخص:** {mem.mention}\n**الايدي:** {mem.id}\n\nاختر من الازرار تحت:\n🔇 تايم ميوت - كتم مؤقت\n⚰️ دفن - تايم طويل\n🔌 ديسكونكت - طرد من الفويس\n👢 كيك - طرد من السيرفر (العليا بس)\n🔨 باند - طرد نهائي (العليا بس)", color=0x2a0a5e)
        if mem.display_avatar: e.set_thumbnail(url=mem.display_avatar.url)
        await message.channel.send(embed=e, view=AdminActionsView(mem.id))
        await bot.process_commands(message); return
    # اوامر نصية سريعة
    if content in ["-دخول","-خروج","-ساعاتي","-التوب","-حضور"]:
        await message.channel.send("استخدم البانل حق الدوام بالازرار - اسهل لك 👆")
        await bot.process_commands(message); return
    await bot.process_commands(message)

@bot.event
async def on_ready():
    print(f"Logged in as {bot.user}")
    bot.add_view(AttendanceView())
    if not afk_check.is_running(): afk_check.start()
bot.run(TOKEN)

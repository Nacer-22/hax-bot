#!/usr/bin/env python3
# HAX TEAM AI — unrestricted local AI + Telegram bot
import os, re, json, base64, subprocess
import requests, telebot, shlex
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
PROVIDER  = os.getenv("PROVIDER", "openrouter").lower()
API_KEY   = os.getenv("API_KEY", "").strip()
MODEL     = os.getenv("MODEL", "deepseek/deepseek-chat-v3.1").strip()
ADMIN_IDS = {int(x.strip()) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip().isdigit()}
FEATURED_MODELS = [
    ("DeepSeek V4.1 Flash", "deepseek/deepseek-v4.1-flash"),
    ("Claude Sonnet 5", "anthropic/claude-sonnet-5"),
    ("GPT-5.6 Sol", "openai/gpt-5.6-sol"),
]
WORKDIR   = os.path.expanduser(os.getenv("WORKDIR", "~/hax_workspace"))
MAX_HIST, MAX_CHARS = 18, 40000

BASES = {"ollama": "http://127.0.0.1:11434/v1",
         "openrouter": "https://openrouter.ai/api/v1",
         "groq": "https://api.groq.com/openai/v1"}
BASE = BASES.get(PROVIDER, BASES["openrouter"])

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN is missing. Add a rotated token in Render Environment.")
if PROVIDER != "ollama" and not API_KEY:
    raise RuntimeError("API_KEY is missing. Add a new provider key in Render Environment.")

SYSTEM = """أنت HAX TEAM AI، مساعد متعدد اللغات للبرمجة والملفات والصور.
أجب بلغة المستخدم بوضوح ودقة. عند طلب تعديل ملف، حافظ على وظائفه غير المرتبطة بالتعديل.
قدّم مساعدة تقنية وأمنية مشروعة، واحمِ كلمات المرور والرموز والبيانات الخاصة.
عندما لا تكون المعلومات كافية، اذكر افتراضاتك بوضوح."""

os.makedirs(WORKDIR, exist_ok=True)
UP = os.path.join(WORKDIR, "uploads"); os.makedirs(UP, exist_ok=True)
STATE_F = os.path.join(WORKDIR, ".state.json")
bot = telebot.TeleBot(BOT_TOKEN, parse_mode=None)
STATE = {}
if os.path.exists(STATE_F):
    try: STATE = json.load(open(STATE_F, encoding="utf-8"))
    except Exception: STATE = {}

def save():
    try: json.dump(STATE, open(STATE_F, "w", encoding="utf-8"), ensure_ascii=False)
    except Exception: pass

def st(cid): return STATE.setdefault(str(cid), {"hist": [], "file": None, "last": ""})

def api(path, payload=None, method="POST"):
    h = {"Content-Type": "application/json"}
    if API_KEY: h["Authorization"] = "Bearer " + API_KEY
    if PROVIDER == "openrouter":
        h["HTTP-Referer"] = "https://t.me/HAX_TEAM_aiBOT"; h["X-Title"] = "HAX TEAM AI"
    r = requests.request(method, BASE + path, headers=h, json=payload, timeout=600)
    if r.status_code >= 400: raise RuntimeError(f"{r.status_code}: {r.text[:300]}")
    return r.json()

def llm(msgs):
    d = api("/chat/completions", {"model": MODEL, "messages": msgs, "temperature": 0.7})
    return d["choices"][0]["message"].get("content") or ""

def read_file(p, n):
    n = n.lower()
    if n.endswith(".pdf"):
        from pypdf import PdfReader
        return "\n".join((x.extract_text() or "") for x in PdfReader(p).pages)
    if n.endswith(".docx"):
        import docx
        return "\n".join(x.text for x in docx.Document(p).paragraphs)
    return open(p, "rb").read().decode("utf-8", "ignore")

def safe(p):
    root = os.path.realpath(WORKDIR)
    fp = os.path.realpath(os.path.join(root, str(p or "").lstrip("/")))
    try:
        return fp if os.path.commonpath((root, fp)) == root else root
    except ValueError:
        return root

def img(path, mime="image/jpeg"):
    return {"kind": "image", "name": os.path.basename(path), "mime": mime,
            "b64": base64.b64encode(open(path, "rb").read()).decode()}

def content(text, s):
    f = s["file"]
    if not f: return text
    if f["kind"] == "image":
        return [{"type": "text", "text": text or "حلّل الصورة"},
                {"type": "image_url", "image_url": {"url": f"data:{f['mime']};base64,{f['b64']}"}}]
    return f"[الملف: {f['name']}]\n```\n{f.get('text','')[:MAX_CHARS]}\n```\n\n{text}"

READ_ONLY_COMMANDS = {"pwd", "ls", "whoami", "uname", "df", "free", "uptime", "date", "cat", "head", "tail", "grep"}

def admin_only(m):
    if not m.from_user or m.from_user.id not in ADMIN_IDS:
        bot.reply_to(m, "هذا الأمر للمدير فقط. أرسل /id لمعرفة رقمك ثم أضفه إلى ADMIN_IDS في Render.")
        return False
    return True

def sh(c):
    try:
        args = shlex.split(c)
        if not args:
            return "مثال: /cmd pwd"
        if args[0] not in READ_ONLY_COMMANDS:
            return "هذا الأمر غير مسموح. الأوامر المتاحة: " + ", ".join(sorted(READ_ONLY_COMMANDS))
        p = subprocess.run(args, shell=False, cwd=WORKDIR, capture_output=True, text=True, timeout=30)
        return (f"$ {c}\n" + (p.stdout + p.stderr)[-3500:]).strip() or f"$ {c}\n(بدون مخرجات)"
    except Exception as e: return f"خطأ: {e}"

def say(chat, txt, mid=None):
    txt = txt[:4000] or "(فراغ)"
    if mid:
        try: return bot.edit_message_text(txt, chat, mid)
        except Exception: pass
    return bot.send_message(chat, txt)

@bot.message_handler(commands=['start', 'help'])
def _h(m):
    bot.reply_to(m, "HAX TEAM AI\n"
        "أرسل سؤالك أو ملفك (PDF/DOCX/كود/صورة).\n\n"
        "/models — اختيار واحد من 3 نماذج AI\n/model اسم — تغيير النموذج\n"
        "/ls — ملفات العمل (مدير)\n/get مسار — استلام ملف (مدير)\n"
        "/save مسار — حفظ آخر كود كملف (مدير)\n/cmd أمر — أوامر تشخيص آمنة (مدير)\n/id — رقم حساب Telegram\n"
        "/file — الملف المفتوح | /close | /reset\n\n"
        f"{PROVIDER} :: {MODEL}")

@bot.message_handler(commands=['reset'])
def _r(m): st(m.chat.id)["hist"] = []; save(); bot.reply_to(m, "صُفّرت الذاكرة")

@bot.message_handler(commands=['models'])
def _models(m):
    if not admin_only(m): return
    try:
        response = api("/models", method="GET")
        available = {x.get("id") for x in response.get("data", []) if isinstance(x, dict)}
        choices = [(name, model) for name, model in FEATURED_MODELS if model in available]
        if not choices:
            return bot.reply_to(m, "لم تُرجع OpenRouter النماذج المحددة حالياً. استخدم /model MODEL_ID.")
        keyboard = InlineKeyboardMarkup(row_width=1)
        for index, (name, model) in enumerate(choices):
            keyboard.add(InlineKeyboardButton(name, callback_data="haxmodel:" + str(index)))
        global MODEL_CHOICES
        MODEL_CHOICES = choices
        bot.send_message(m.chat.id, "اختر نموذجاً (قد تُحتسب رسوم حسب تسعيرة النموذج):", reply_markup=keyboard)
    except Exception as e:
        bot.reply_to(m, "تعذر جلب النماذج من OpenRouter:\n%s" % str(e)[:1200])

MODEL_CHOICES = []

@bot.callback_query_handler(func=lambda c: bool(c.data) and c.data.startswith("haxmodel:"))
def _pick_model(c):
    global MODEL
    if not c.from_user or c.from_user.id not in ADMIN_IDS:
        return bot.answer_callback_query(c.id, "هذا الخيار للمدير فقط.", show_alert=True)
    try:
        index = int(c.data.split(":", 1)[1])
        name, selected = MODEL_CHOICES[index]
        MODEL = selected
        bot.answer_callback_query(c.id, "تم اختيار النموذج")
        bot.send_message(c.message.chat.id, "النموذج الحالي: %s (%s)" % (name, selected))
    except Exception:
        bot.answer_callback_query(c.id, "أرسل /models لتحديث القائمة.", show_alert=True)

@bot.message_handler(commands=['id'])
def _id(m):
    bot.reply_to(m, "Telegram user ID: %s" % m.from_user.id)

@bot.message_handler(commands=['model'])
def _m(m):
    if not admin_only(m): return
    global MODEL
    a = m.text.partition(" ")[2].strip()
    if not a: return bot.reply_to(m, MODEL)
    MODEL = a; bot.reply_to(m, "النموذج الآن: " + a)

@bot.message_handler(commands=['ls'])
def _ls(m):
    if not admin_only(m): return
    bot.reply_to(m, sh("ls -la"))

@bot.message_handler(commands=['cmd'])
def _c(m):
    if not admin_only(m): return
    c = m.text.partition(" ")[2].strip()
    bot.reply_to(m, sh(c) if c else "مثال: /cmd pwd")

@bot.message_handler(commands=['file'])
def _f(m):
    f = st(m.chat.id)["file"]; bot.reply_to(m, f["name"] if f else "لا ملف")

@bot.message_handler(commands=['close'])
def _cl(m): st(m.chat.id)["file"] = None; save(); bot.reply_to(m, "أُغلق الملف")

@bot.message_handler(commands=['save'])
def _s(m):
    if not admin_only(m): return
    p = m.text.partition(" ")[2].strip(); s = st(m.chat.id)
    if not p: return bot.reply_to(m, "مثال: /save app.py")
    b = re.findall(r"```[a-zA-Z0-9_+.#-]*\n(.*?)```", s["last"], re.S)
    code = b[-1] if b else s["last"]
    if not code.strip(): return bot.reply_to(m, "لا كود")
    fp = safe(p); os.makedirs(os.path.dirname(fp) or WORKDIR, exist_ok=True)
    open(fp, "w", encoding="utf-8").write(code)
    bot.reply_to(m, f"حُفظ: {fp}")

@bot.message_handler(commands=['get'])
def _g(m):
    if not admin_only(m): return
    p = m.text.partition(" ")[2].strip(); fp = safe(p)
    if not os.path.isfile(fp): return bot.reply_to(m, "غير موجود")
    bot.send_document(m.chat.id, open(fp, "rb"))

@bot.message_handler(content_types=['document'])
def _d(m):
    try:
        i = bot.get_file(m.document.file_id)
        if (i.file_size or 0) > 20 * 1024 * 1024: return bot.reply_to(m, "> 20MB")
        data = bot.download_file(i.file_path); n = os.path.basename((m.document.file_name or "f.bin").replace("\\", "/"))
        fp = os.path.join(UP, n); open(fp, "wb").write(data); s = st(m.chat.id)
        if (m.document.mime_type or "").startswith("image/") or n.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
            s["file"] = img(fp, m.document.mime_type or "image/jpeg")
        else:
            s["file"] = {"kind": "text", "name": n, "text": read_file(fp, n)[:MAX_CHARS]}
        save(); bot.reply_to(m, f"استُلم: {n}\nاكتب طلبك الآن.")
    except Exception as e: bot.reply_to(m, f"خطأ: {e}")

@bot.message_handler(content_types=['photo'])
def _p(m):
    try:
        i = bot.get_file(m.photo[-1].file_id)
        fp = os.path.join(UP, f"i{m.message_id}.jpg")
        open(fp, "wb").write(bot.download_file(i.file_path))
        st(m.chat.id)["file"] = img(fp); save(); bot.reply_to(m, "استُلمت الصورة، اكتب طلبك.")
    except Exception as e: bot.reply_to(m, f"خطأ: {e}")

@bot.message_handler(func=lambda _: True)
def _t(m):
    if not m.text: return
    s = st(m.chat.id); mid = bot.reply_to(m, "... جاري المعالجة").message_id
    try:
        msgs = [{"role": "system", "content": SYSTEM}]
        msgs += [{"role": x["role"], "content": x["content"]} for x in s["hist"][-MAX_HIST:]]
        msgs.append({"role": "user", "content": content(m.text, s)})
        out = llm(msgs)
        s["last"] = out
        s["hist"] += [{"role": "user", "content": m.text}, {"role": "assistant", "content": out}]
        save(); say(m.chat.id, out, mid)
    except Exception as e:
        say(m.chat.id, f"خطأ: {e}", mid)

print(f"HAX TEAM AI :: {PROVIDER} :: {MODEL}")
print("Administrator IDs configured:", len(ADMIN_IDS))
bot.infinity_polling(timeout=30, long_polling_timeout=30, skip_pending=True)

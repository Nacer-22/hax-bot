#!/usr/bin/env python3
# HAX TEAM AI — Telegram AI assistant
import os, re, json, base64, subprocess, tempfile
import requests, telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
PROVIDER  = os.getenv("PROVIDER", "openrouter").strip().lower()
API_KEY   = os.getenv("API_KEY", "").strip()
MODEL     = os.getenv("MODEL", "deepseek/deepseek-chat-v3.1").strip()
FEATURED_MODELS = [
    ("DeepSeek V4.1 Flash", "deepseek/deepseek-v4.1-flash"),
    ("Claude Sonnet 5", "anthropic/claude-sonnet-5"),
    ("GPT-5.6 Sol", "openai/gpt-5.6-sol"),
]
def resolve_workdir():
    configured = os.getenv("WORKDIR", "").strip()
    # Try the configured path first, but never let an obsolete/read-only
    # WORKDIR setting prevent startup on hosts with a writable /data volume.
    candidates = []
    if configured:
        candidates.append(os.path.expanduser(configured))
    candidates.extend(["/data/hax_workspace", os.path.expanduser("~/hax_workspace")])
    # Preserve order while avoiding duplicate attempts.
    candidates = list(dict.fromkeys(candidates))
    errors = []
    for candidate in candidates:
        try:
            os.makedirs(candidate, exist_ok=True)
            with tempfile.NamedTemporaryFile(prefix=".hax_write_test_", dir=candidate):
                pass
            return os.path.abspath(candidate)
        except OSError as exc:
            errors.append(f"{candidate}: {exc}")
    raise RuntimeError("No writable work directory. Set WORKDIR to a writable path. " +
                       " | ".join(errors))

WORKDIR = resolve_workdir()
MAX_HIST, MAX_CHARS = 18, 40000

BASES = {"ollama": "http://127.0.0.1:11434/v1",
         "openrouter": "https://openrouter.ai/api/v1",
         "groq": "https://api.groq.com/openai/v1"}
if PROVIDER not in BASES:
    raise RuntimeError("Unsupported PROVIDER. Use openrouter, groq, or ollama.")
BASE = BASES[PROVIDER]

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN is missing. Add it in your hosting Environment Variables.")
if PROVIDER != "ollama" and not API_KEY:
    raise RuntimeError("API_KEY is missing. Add it in your hosting Environment Variables.")

SYSTEM = """أنت HAX TEAM AI، مساعد متعدد اللغات للبرمجة والملفات والصور.
أجب بلغة المستخدم بوضوح ودقة. عند طلب تعديل ملف، حافظ على وظائفه غير المرتبطة بالتعديل.
قدّم مساعدة تقنية وأمنية مشروعة، واحمِ كلمات المرور والرموز والبيانات الخاصة.
عندما لا تكون المعلومات كافية، اذكر افتراضاتك بوضوح."""

UP = os.path.join(WORKDIR, "uploads"); os.makedirs(UP, exist_ok=True)
STATE_F = os.path.join(WORKDIR, ".state.json")
bot = telebot.TeleBot(BOT_TOKEN, parse_mode=None)
STATE = {}
if os.path.exists(STATE_F):
    try: STATE = json.load(open(STATE_F, encoding="utf-8"))
    except Exception: STATE = {}

def save():
    temp_file = STATE_F + ".tmp"
    try:
        with open(temp_file, "w", encoding="utf-8") as handle:
            json.dump(STATE, handle, ensure_ascii=False)
        os.replace(temp_file, STATE_F)
    except Exception as exc:
        print(f"State save failed: {exc}")
        try:
            if os.path.exists(temp_file):
                os.remove(temp_file)
        except OSError:
            pass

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

def sh(c):
    try:
        p = subprocess.run(c, shell=True, cwd=WORKDIR, capture_output=True, text=True, timeout=300)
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
        "/ls — ملفات العمل\n/get مسار — استلام ملف\n"
        "/save مسار — حفظ آخر كود كملف\n/cmd أمر — تنفيذ أمر نظام\n/id — رقم حساب Telegram\n"
        "/file — الملف المفتوح | /close | /reset\n\n"
        f"{PROVIDER} :: {MODEL}")

@bot.message_handler(commands=['reset'])
def _r(m): st(m.chat.id)["hist"] = []; save(); bot.reply_to(m, "صُفّرت الذاكرة")

@bot.message_handler(commands=['models'])
def _models(m):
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
    global MODEL
    a = m.text.partition(" ")[2].strip()
    if not a: return bot.reply_to(m, MODEL)
    MODEL = a; bot.reply_to(m, "النموذج الآن: " + a)

@bot.message_handler(commands=['ls'])
def _ls(m):
    bot.reply_to(m, sh("ls -la"))

@bot.message_handler(commands=['cmd'])
def _c(m):
    c = m.text.partition(" ")[2].strip()
    bot.reply_to(m, sh(c) if c else "مثال: /cmd pwd")

@bot.message_handler(commands=['file'])
def _f(m):
    f = st(m.chat.id)["file"]; bot.reply_to(m, f["name"] if f else "لا ملف")

@bot.message_handler(commands=['close'])
def _cl(m): st(m.chat.id)["file"] = None; save(); bot.reply_to(m, "أُغلق الملف")

@bot.message_handler(commands=['save'])
def _s(m):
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
bot.infinity_polling(timeout=30, long_polling_timeout=30, skip_pending=True)

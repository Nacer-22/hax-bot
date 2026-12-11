#!/usr/bin/env python3
import os, re, json, base64, mimetypes, threading
from pathlib import Path
import requests, telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

BOT_TOKEN=os.getenv("BOT_TOKEN","").strip()
PROVIDER=os.getenv("PROVIDER","openrouter").lower().strip()
API_KEY=os.getenv("API_KEY","").strip()
API_BASE_URL=os.getenv("API_BASE_URL","").strip().rstrip("/")
MODEL=os.getenv("MODEL","deepseek/deepseek-chat-v3.1:free").strip()
ADMIN_IDS={int(x) for x in os.getenv("ADMIN_IDS","").split(",") if x.strip().isdigit()}
WORKDIR=Path(os.getenv("WORKDIR","./hax_workspace")).expanduser().resolve()
MAX_BYTES=int(os.getenv("MAX_FILE_MB","18"))*1024*1024
MAX_TEXT=45000
TIMEOUT=int(os.getenv("REQUEST_TIMEOUT","180"))
BASES={"openrouter":"https://openrouter.ai/api/v1","groq":"https://api.groq.com/openai/v1","ollama":"http://127.0.0.1:11434/v1"}

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN is missing. Add it to your hosting variables.")
if PROVIDER not in BASES and not API_BASE_URL:
    raise RuntimeError("Unknown PROVIDER. Use openrouter, groq, ollama or set API_BASE_URL.")
if not API_BASE_URL:
    API_BASE_URL=BASES[PROVIDER]
if PROVIDER!="ollama" and not API_KEY:
    raise RuntimeError("API_KEY is missing. Add your provider key to hosting variables.")

WORKDIR.mkdir(parents=True,exist_ok=True)
DATA=WORKDIR/"users"
DATA.mkdir(exist_ok=True)
bot=telebot.TeleBot(BOT_TOKEN,parse_mode=None,threaded=True,num_threads=8)
LOCK=threading.RLock()
STATE={}
MODEL_CACHE=[]
SYSTEM=("You are HAX AI, a capable multilingual assistant. Reply in the user's language. "
        "Be accurate and practical. When asked to edit a file, return its complete revised "
        "contents in one fenced code block and preserve unrelated functionality.")

try:
    f=DATA/"state.json"
    if f.exists():
        obj=json.loads(f.read_text(encoding="utf-8"))
        if isinstance(obj,dict): STATE=obj
except Exception:
    STATE={}

def state(cid):
    with LOCK:
        return STATE.setdefault(str(cid),{"history":[],"attachment":None,"last":""})

def persist():
    with LOCK:
        try: (DATA/"state.json").write_text(json.dumps(STATE,ensure_ascii=False),encoding="utf-8")
        except Exception: pass

def userdir(cid):
    p=DATA/str(cid)
    p.mkdir(parents=True,exist_ok=True)
    return p

def admin(m):
    if not ADMIN_IDS or m.from_user.id not in ADMIN_IDS:
        bot.reply_to(m,"هذا الأمر للمدير فقط. أضف Telegram user ID إلى ADMIN_IDS.")
        return False
    return True

def headers():
    h={"Content-Type":"application/json"}
    if API_KEY: h["Authorization"]="Bearer "+API_KEY
    if PROVIDER=="openrouter":
        h["HTTP-Referer"]=os.getenv("OPENROUTER_SITE_URL","https://t.me/")
        h["X-Title"]=os.getenv("OPENROUTER_APP_NAME","HAX BOT")
    return h

def request(method,path,payload=None,timeout=None):
    r=requests.request(method,API_BASE_URL+path,headers=headers(),json=payload,timeout=timeout or TIMEOUT)
    if not r.ok: raise RuntimeError("API HTTP %s: %s"%(r.status_code,r.text[:1200]))
    try: return r.json()
    except ValueError: raise RuntimeError("API returned invalid JSON.")

def models():
    d=request("GET","/models",timeout=45)
    arr=d.get("data",d.get("models",[]))
    result=[]
    for item in arr:
        model_id=item.get("id") or item.get("name") or item.get("model")
        if model_id:
            result.append({"id":model_id,"name":item.get("name") or model_id})
    return result

def complete(msgs,model=None):
    d=request("POST","/chat/completions",{"model":model or MODEL,"messages":msgs,"temperature":0.7})
    choices=d.get("choices") or []
    if not choices: raise RuntimeError("The model returned no choices.")
    value=(choices[0].get("message") or {}).get("content","")
    if isinstance(value,list):
        value="\n".join(x.get("text","") for x in value if isinstance(x,dict))
    if not value: raise RuntimeError("The model returned an empty response.")
    return str(value)

def filename(n):
    n=Path(n or "upload.bin").name
    return re.sub(r"[^A-Za-z0-9._\-\u0600-\u06FF]","_",n)[:120] or "upload.bin"

def extract(path):
    ext=path.suffix.lower()
    if ext in {".txt",".md",".py",".js",".ts",".json",".html",".css",".xml",".yaml",".yml",".toml",".ini",".sql",".sh",".java",".c",".cpp",".h",".go",".rs",".php"}:
        return path.read_text(encoding="utf-8",errors="replace")
    if ext==".pdf":
        from pypdf import PdfReader
        return "\n".join(p.extract_text() or "" for p in PdfReader(str(path)).pages)
    if ext==".docx":
        from docx import Document
        d=Document(str(path))
        return "\n".join([p.text for p in d.paragraphs]+[" | ".join(c.text for c in r.cells) for t in d.tables for r in t.rows])
    if ext==".xlsx":
        from openpyxl import load_workbook
        w=load_workbook(str(path),read_only=True,data_only=True)
        lines=[]
        for sheet in w.worksheets:
            lines.append("SHEET "+sheet.title)
            lines.extend(" | ".join("" if v is None else str(v) for v in row) for row in sheet.iter_rows(values_only=True))
        return "\n".join(lines)
    if ext==".pptx":
        from pptx import Presentation
        p=Presentation(str(path))
        return "\n".join(sh.text for sl in p.slides for sh in sl.shapes if hasattr(sh,"text"))
    try: return path.read_text(encoding="utf-8",errors="replace")
    except Exception: return "[Binary file: text extraction not supported]"

def attachment_content(text,a):
    if not a: return text
    p=Path(a["path"])
    if a["kind"]=="image":
        mime=mimetypes.guess_type(str(p))[0] or "image/jpeg"
        b64=base64.b64encode(p.read_bytes()).decode("ascii")
        return [{"type":"text","text":text or "Analyze this image."},
                {"type":"image_url","image_url":{"url":"data:%s;base64,%s"%(mime,b64)}}]
    return "Attached file: %s\n%s\n\nUser request: %s"%(a["name"],a.get("text","")[:MAX_TEXT],text)

def send_long(chat_id,text,reply=None):
    chunks=[text[i:i+3900] for i in range(0,len(text),3900)] or ["(empty response)"]
    for i,c in enumerate(chunks):
        bot.send_message(chat_id,c,reply_to_message_id=reply if i==0 else None,disable_web_page_preview=True)

def fence_extract(s):
    fence=chr(96)*3
    m=re.search(re.escape(fence)+r"[^\n]*\n(.*?)"+re.escape(fence),s,re.S)
    return m.group(1) if m else s

@bot.message_handler(commands=["start","help"])
def start(m):
    bot.reply_to(m,"HAX BOT AI is online.\n"
      "/models - list and choose models\n/model MODEL_ID - set model\n/reset - clear chat\n"
      "/file - current attachment\n/close - clear attachment\n/id - show your Telegram ID\n"
      "/edit filename | instructions - edit a file (admin)\n/get filename - download file (admin)\n"
      "/save filename - save last answer (admin)\n\nProvider: %s\nModel: %s"%(PROVIDER,MODEL))

@bot.message_handler(commands=["id"])
def show_id(m): bot.reply_to(m,"Your Telegram user ID: %s"%m.from_user.id)

@bot.message_handler(commands=["models"])
def list_models(m):
    global MODEL_CACHE
    try:
        MODEL_CACHE=models()[:40]
        if not MODEL_CACHE: return bot.reply_to(m,"No models were returned by the provider.")
        kb=InlineKeyboardMarkup(row_width=1)
        for i,x in enumerate(MODEL_CACHE):
            kb.add(InlineKeyboardButton((x["name"] or x["id"])[:55],callback_data="mdl:"+str(i)))
        bot.send_message(m.chat.id,"Current model: %s\nChoose a model:"%MODEL,reply_markup=kb)
    except Exception as e: bot.reply_to(m,"Could not load models:\n%s"%str(e)[:2500])

@bot.callback_query_handler(func=lambda c:c.data.startswith("mdl:"))
def pick_model(c):
    global MODEL
    try:
        index=int(c.data.split(":",1)[1])
        MODEL=MODEL_CACHE[index]["id"]
        bot.answer_callback_query(c.id,"Model selected")
        bot.send_message(c.message.chat.id,"Selected model: "+MODEL)
    except Exception:
        bot.answer_callback_query(c.id,"This list expired. Send /models again.",show_alert=True)

@bot.message_handler(commands=["model"])
def set_model(m):
    global MODEL
    value=m.text.partition(" ")[2].strip()
    if not value: return bot.reply_to(m,"Current model: %s\nUse /models to choose."%MODEL)
    MODEL=value
    bot.reply_to(m,"Model selected: "+MODEL)

@bot.message_handler(commands=["reset"])
def reset(m):
    s=state(m.chat.id); s["history"]=[]; s["attachment"]=None; persist()
    bot.reply_to(m,"Conversation context and attachment cleared.")

@bot.message_handler(commands=["file"])
def current_file(m):
    a=state(m.chat.id).get("attachment")
    bot.reply_to(m,"Current file: "+a["name"] if a else "No file attached.")

@bot.message_handler(commands=["close"])
def close_file(m):
    state(m.chat.id)["attachment"]=None; persist()
    bot.reply_to(m,"Attachment cleared.")

@bot.message_handler(commands=["save"])
def save_file(m):
    if not admin(m): return
    name=m.text.partition(" ")[2].strip()
    if not name: return bot.reply_to(m,"Usage: /save output.py")
    answer=state(m.chat.id).get("last","")
    if not answer: return bot.reply_to(m,"There is no previous answer to save.")
    p=userdir(m.chat.id)/filename(name)
    p.write_text(fence_extract(answer),encoding="utf-8")
    bot.reply_to(m,"Saved: "+p.name)

@bot.message_handler(commands=["get"])
def get_file(m):
    if not admin(m): return
    name=m.text.partition(" ")[2].strip()
    p=userdir(m.chat.id)/filename(name)
    if not p.is_file(): return bot.reply_to(m,"File not found.")
    with p.open("rb") as f: bot.send_document(m.chat.id,f)

@bot.message_handler(commands=["edit"])
def edit_file(m):
    if not admin(m): return
    raw=m.text.partition(" ")[2].strip()
    if "|" not in raw: return bot.reply_to(m,"Usage: /edit app.py | fix errors and preserve features")
    name,instruction=[x.strip() for x in raw.split("|",1)]
    p=userdir(m.chat.id)/filename(name)
    if not p.is_file(): return bot.reply_to(m,"Upload the file first; it was not found.")
    try:
        original=p.read_text(encoding="utf-8",errors="replace")
        prompt=("Edit the following file according to the instructions. Return the COMPLETE file "
                "inside one code fence. Preserve unrelated features.\nInstructions: %s\nFile: %s\n%s\n%s\n%s"
                %(instruction,p.name,chr(96)*3+"text",original[:MAX_TEXT],chr(96)*3))
        answer=complete([{"role":"system","content":SYSTEM},{"role":"user","content":prompt}])
        revised=fence_extract(answer).strip()
        if not revised: raise RuntimeError("Model returned an empty file.")
        backup=p.with_name(p.name+".bak")
        backup.write_text(original,encoding="utf-8")
        p.write_text(revised,encoding="utf-8")
        bot.reply_to(m,"File updated. Backup: "+backup.name)
        with p.open("rb") as f: bot.send_document(m.chat.id,f)
    except Exception as e: bot.reply_to(m,"Edit failed:\n%s"%str(e)[:2000])

@bot.message_handler(content_types=["document"])
def document(m):
    try:
        info=bot.get_file(m.document.file_id)
        if info.file_size and info.file_size>MAX_BYTES:
            return bot.reply_to(m,"File exceeds the configured size limit (%s MB)."% (MAX_BYTES//1048576))
        data=bot.download_file(info.file_path)
        name=filename(m.document.file_name)
        p=userdir(m.chat.id)/name
        p.write_bytes(data)
        mime=(m.document.mime_type or "").lower()
        if mime.startswith("image/") or p.suffix.lower() in {".png",".jpg",".jpeg",".webp"}:
            a={"kind":"image","name":name,"path":str(p)}
        else:
            a={"kind":"file","name":name,"path":str(p),"text":extract(p)}
        state(m.chat.id)["attachment"]=a; persist()
        bot.reply_to(m,"Received %s. Send your question or editing instructions now."%name)
    except ImportError as e: bot.reply_to(m,"Missing file reader dependency: %s"%str(e))
    except Exception as e: bot.reply_to(m,"Could not read file: %s"%str(e)[:1600])

@bot.message_handler(content_types=["photo"])
def photo(m):
    try:
        info=bot.get_file(m.photo[-1].file_id)
        p=userdir(m.chat.id)/("image_%s.jpg"%m.message_id)
        p.write_bytes(bot.download_file(info.file_path))
        state(m.chat.id)["attachment"]={"kind":"image","name":p.name,"path":str(p)}
        persist()
        bot.reply_to(m,"Image received. Send a question about it.")
    except Exception as e: bot.reply_to(m,"Could not receive image: %s"%str(e)[:1200])

@bot.message_handler(func=lambda m:bool(m.text) and not m.text.startswith("/"))
def chat(m):
    s=state(m.chat.id)
    status=bot.reply_to(m,"Thinking...")
    try:
        msgs=[{"role":"system","content":SYSTEM}]
        msgs.extend(s.get("history",[])[-16:])
        msgs.append({"role":"user","content":attachment_content(m.text,s.get("attachment"))})
        answer=complete(msgs)
        s["last"]=answer
        s["history"]=(s.get("history",[])+[{"role":"user","content":m.text},{"role":"assistant","content":answer}])[-32:]
        persist()
        try: bot.delete_message(m.chat.id,status.message_id)
        except Exception: pass
        send_long(m.chat.id,answer,m.message_id)
    except requests.Timeout:
        bot.edit_message_text("The AI provider timed out. Try again or choose another model.",m.chat.id,status.message_id)
    except Exception as e:
        bot.edit_message_text("Request failed:\n%s"%str(e)[:2800],m.chat.id,status.message_id)

@bot.message_handler(func=lambda m:bool(m.text) and m.text.startswith("/"))
def unknown(m): bot.reply_to(m,"Unknown command. Send /help.")

print("HAX BOT started | provider=%s | model=%s"%(PROVIDER,MODEL))
bot.infinity_polling(timeout=30,long_polling_timeout=30,skip_pending=True)

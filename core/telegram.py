"""Telegram user-account integration via Telethon. Only one-to-one operator-approved actions."""
import asyncio,json,re
from .config import ROOT,load_settings
SESSION_DIR=ROOT/"sessions"/"telegram"
def _credentials():
    s=load_settings()
    try:api_id=int(s.get("telegram_api_id") or 0)
    except (TypeError,ValueError):api_id=0
    api_hash=str(s.get("telegram_api_hash") or "").strip()
    if not api_id or not api_hash:raise ValueError("Укажите Telegram API ID и API Hash в Настройках.")
    return api_id,api_hash
def _phone(v):
    v=re.sub(r"[^0-9+]","",v or "")
    if not re.fullmatch(r"\+?\d{7,15}",v):raise ValueError("Введите телефон в международном формате.")
    return v
def _session(phone):return SESSION_DIR/(re.sub(r"\D","",phone)+".session")
def _run(coro):return asyncio.run(coro)
async def _close(c):
    try:await c.disconnect()
    except Exception:pass
def send_code(phone):
    phone=_phone(phone);api_id,api_hash=_credentials()
    try:from telethon import TelegramClient
    except ImportError:raise RuntimeError("Telethon не установлен. Переустановите зависимости.") from None
    SESSION_DIR.mkdir(parents=True,exist_ok=True)
    async def work():
        c=TelegramClient(str(_session(phone).with_suffix("")),api_id,api_hash)
        try:
            await c.connect();result=await c.send_code_request(phone)
            _session(phone).with_suffix(".login.json").write_text(json.dumps({"phone":phone,"phone_code_hash":result.phone_code_hash}),encoding="utf-8")
            return {"ok":True,"phone":phone,"message":"Код отправлен Telegram. Проверьте приложение или SMS."}
        finally:await _close(c)
    return _run(work())
def confirm_code(phone,code,password=""):
    phone=_phone(phone);api_id,api_hash=_credentials()
    try:
        from telethon import TelegramClient
        from telethon.errors import SessionPasswordNeededError
    except ImportError:raise RuntimeError("Telethon не установлен. Переустановите зависимости.") from None
    statepath=_session(phone).with_suffix(".login.json")
    if not statepath.exists():raise ValueError("Сначала запросите код входа.")
    state=json.loads(statepath.read_text(encoding="utf-8"))
    async def work():
        c=TelegramClient(str(_session(phone).with_suffix("")),api_id,api_hash)
        try:
            await c.connect()
            try:await c.sign_in(phone=phone,code=code.strip(),phone_code_hash=state["phone_code_hash"])
            except SessionPasswordNeededError:
                if not password:return {"ok":False,"password_required":True,"message":"Включена двухэтапная проверка. Введите пароль Telegram."}
                await c.sign_in(password=password)
            me=await c.get_me();statepath.unlink(missing_ok=True)
            return {"ok":True,"name":" ".join(x for x in (me.first_name,me.last_name) if x),"username":me.username or "","phone":phone}
        finally:await _close(c)
    return _run(work())
def accounts():
    SESSION_DIR.mkdir(parents=True,exist_ok=True)
    try:api_id,api_hash=_credentials()
    except ValueError as e:return {"configured":False,"accounts":[],"error":str(e)}
    try:from telethon import TelegramClient
    except ImportError:return {"configured":False,"accounts":[],"error":"Telethon не установлен."}
    out=[]
    for path in sorted(SESSION_DIR.glob("*.session")):
        async def inspect(p=path):
            c=TelegramClient(str(p.with_suffix("")),api_id,api_hash)
            try:
                await c.connect()
                if not await c.is_user_authorized():return {"phone":p.stem,"authorized":False}
                me=await c.get_me();return {"phone":p.stem,"authorized":True,"name":" ".join(x for x in (me.first_name,me.last_name) if x),"username":me.username or ""}
            finally:await _close(c)
        try:out.append(_run(inspect()))
        except Exception as e:out.append({"phone":path.stem,"authorized":False,"error":type(e).__name__})
    return {"configured":True,"accounts":out}
def remove_account(phone):
    p=_session(_phone(phone));p.unlink(missing_ok=True)
    for suffix in (".session-journal",".session-wal",".login.json"):p.with_suffix(suffix).unlink(missing_ok=True)
    return {"ok":True}
def dialogs(phone,limit=60):
    phone=_phone(phone);api_id,api_hash=_credentials()
    try:from telethon import TelegramClient
    except ImportError:raise RuntimeError("Telethon не установлен.") from None
    session=_session(phone)
    if not session.exists():raise ValueError("Аккаунт ещё не подключён.")
    async def work():
        c=TelegramClient(str(session.with_suffix("")),api_id,api_hash)
        try:
            await c.connect()
            if not await c.is_user_authorized():raise ValueError("Сессия истекла. Подключите аккаунт заново.")
            out=[]
            async for d in c.iter_dialogs(limit=max(1,min(100,int(limit)))):
                e=d.entity;out.append({"id":str(d.id),"title":d.name or "Без имени","username":getattr(e,"username",None) or "","unread":int(d.unread_count or 0),"date":d.date.isoformat() if d.date else ""})
            return out
        finally:await _close(c)
    return _run(work())
def messages(phone,peer_id,limit=40):
    phone=_phone(phone);api_id,api_hash=_credentials()
    try:from telethon import TelegramClient
    except ImportError:raise RuntimeError("Telethon не установлен.") from None
    session=_session(phone)
    async def work():
        c=TelegramClient(str(session.with_suffix("")),api_id,api_hash)
        try:
            await c.connect()
            if not await c.is_user_authorized():raise ValueError("Сессия истекла.")
            entity=await c.get_entity(int(peer_id));rows=[]
            async for m in c.iter_messages(entity,limit=max(1,min(100,int(limit)))):
                sender=await m.get_sender();rows.append({"id":m.id,"text":m.message or "","out":bool(m.out),"date":m.date.isoformat() if m.date else "","sender":getattr(sender,"first_name",None) or getattr(sender,"title",None) or ""})
            return list(reversed(rows))
        finally:await _close(c)
    return _run(work())
def send_message(phone,peer_id,message):
    phone=_phone(phone);message=str(message or "").strip()
    if not message or len(message)>4000:raise ValueError("Сообщение должно содержать 1–4000 символов.")
    api_id,api_hash=_credentials()
    try:from telethon import TelegramClient
    except ImportError:raise RuntimeError("Telethon не установлен.") from None
    session=_session(phone)
    async def work():
        c=TelegramClient(str(session.with_suffix("")),api_id,api_hash)
        try:
            await c.connect()
            if not await c.is_user_authorized():raise ValueError("Сессия истекла.")
            entity=await c.get_entity(int(peer_id));await c.send_message(entity,message);return {"ok":True,"sent":True}
        finally:await _close(c)
    return _run(work())


def search_requests(phone, query, limit=60):
    """Search messages in groups/channels already present in the user's own dialog list."""
    phone=_phone(phone);query=str(query or "").strip()
    if len(query)<2:raise ValueError("Укажите минимум два символа для поиска.")
    api_id,api_hash=_credentials()
    try:
        from telethon import TelegramClient
        from .contacts import PHONE_RE,normalize_phone
    except ImportError:raise RuntimeError("Telethon не установлен.") from None
    session=_session(phone)
    if not session.exists():raise ValueError("Аккаунт ещё не подключён.")
    async def work():
        c=TelegramClient(str(session.with_suffix("")),api_id,api_hash)
        try:
            await c.connect()
            if not await c.is_user_authorized():raise ValueError("Сессия истекла. Подключите аккаунт заново.")
            out=[];max_items=max(1,min(150,int(limit)))
            async for dialog in c.iter_dialogs(limit=50):
                entity=dialog.entity
                if not (getattr(entity,"megagroup",False) or getattr(entity,"broadcast",False) or getattr(entity,"title",None)):
                    continue
                async for msg in c.iter_messages(entity,search=query,limit=20):
                    body=(msg.message or "").strip()
                    if not body:continue
                    phones=[]
                    for raw_phone in PHONE_RE.findall(body):
                        p=normalize_phone(raw_phone)
                        if p and p not in phones:phones.append(p)
                    username=getattr(entity,"username",None)
                    channel_link=(f"https://t.me/{username}/{msg.id}" if username else "")
                    out.append({"name":dialog.name or "Telegram-заявка","category":"Заявка / сообщение Telegram","city":"","address":"","phones":phones,"site":"","vk":[],"tg":[f"https://t.me/{username}"] if username else [],"wa":[],"email":[],"rating":None,"reviews":None,"url":channel_link,"source":"Telegram","description":body[:3000]})
                    if len(out)>=max_items:return out
                await asyncio.sleep(.2)
            return out
        finally:await _close(c)
    return _run(work())

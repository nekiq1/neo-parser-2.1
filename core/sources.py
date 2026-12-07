"""Источники лидов: 2ГИС и публичная карточка Instagram без обхода авторизации."""
import re,random,requests
from urllib.parse import quote,urlparse
from .contacts import PHONE_RE,normalize_phone,classify_links,extract_from_text,merge
from .deep import scan_site
from .yandex import ensure_chromium_installed,StopRequested
class TwoGisParser:
    BASE="https://2gis.ru"
    def __init__(self,settings,log,is_stopped,on_record,progress=None):
        self.s=settings;self.log=log;self.is_stopped=is_stopped;self.on_record=on_record;self.progress=progress or (lambda n:None);self.seen=set();self.found=0
    def _check(self):
        if self.is_stopped():raise StopRequested()
    def run(self,cities,rubrics):
        ensure_chromium_installed(self.log)
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel="chromium",headless=bool(self.s.get("headless",False)),args=["--lang=ru-RU"])
            ctx=browser.new_context(locale="ru-RU",viewport={"width":1366,"height":850},user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36")
            page=ctx.new_page()
            try:
                for city in cities:
                    for rubric in rubrics:self._check();self._pair(page,city,rubric)
            finally:ctx.close();browser.close()
    def _pair(self,page,city,rubric):
        area=str(self.s.get("area") or "").strip();query=f"{rubric} {city}"+(f" {area}" if area else "");limit=int(self.s.get("max_results") or 0);self.log(f"2ГИС: поиск «{query}»")
        try:page.goto(f"{self.BASE}/search/{quote(query)}",wait_until="domcontentloaded",timeout=60000);page.wait_for_timeout(2200)
        except Exception as e:self.log(f"2ГИС: ошибка открытия поиска ({type(e).__name__})");return
        links={};stale=0
        for _ in range(60):
            self._check()
            try:found=page.locator('a[href*="/firm/"],a[href*="/branch/"]').evaluate_all("els=>els.map(a=>a.href)")
            except Exception:found=[]
            before=len(links)
            for u in found:
                m=re.search(r"/(?:firm|branch)/(\d+)",u)
                if m:links.setdefault(m.group(1),u.split("?")[0])
            if limit and len(links)>=limit*2:break
            stale=stale+1 if before==len(links) else 0
            if stale>=5:break
            try:page.mouse.wheel(0,1600);page.wait_for_timeout(900)
            except Exception:break
        count=0
        for ident,url in links.items():
            self._check()
            if ident in self.seen:continue
            if limit and count>=limit:break
            rec=self._card(page,url,city,rubric)
            self.seen.add(ident)
            if not rec:continue
            if self.s.get("no_site_only") and rec.get("site"):
                self.log(f"Режим «Без сайта»: пропуск {rec.get('name','')} — найден официальный сайт")
                continue
            if self.s.get("deep_contact_search") and rec.get("site"):
                try:
                    extra=scan_site(rec["site"]);merge(rec,extra)
                    rec["phones"]+= [p for p in extra.get("phones",[]) if p not in rec["phones"]]
                except Exception:pass
            self.on_record(rec);self.found+=1;count+=1;self.progress(self.found)
            lo=max(1,float(self.s.get("delay_min",1)));hi=max(lo,float(self.s.get("delay_max",2.5)));page.wait_for_timeout(int(random.uniform(lo,hi)*1000))
    def _card(self,page,url,city,rubric):
        try:
            page.goto(url,wait_until="domcontentloaded",timeout=45000);page.wait_for_timeout(800)
            page.locator("h1").first.wait_for(timeout=9000);name=page.locator("h1").first.inner_text(timeout=3000).strip()
            body=page.locator("body").inner_text(timeout=5000);phones=[]
            for raw in PHONE_RE.findall(body):
                p=normalize_phone(raw)
                if p and p not in phones:phones.append(p)
            hrefs=page.locator("a[href]").evaluate_all("els=>els.map(a=>a.href)");links=classify_links([u for u in hrefs if u.startswith("http")])
            rating=None;m=re.search(r"(?:Рейтинг|Оценка)[^\d]{0,20}(\d[.,]\d)",body,re.I)
            if m:rating=float(m.group(1).replace(",","."))
            reviews=None;m=re.search(r"(\d+)\s+(?:оцен\w*|отзыв\w*)",body,re.I)
            if m:reviews=int(m.group(1))
            address=""
            for line in body.splitlines():
                if re.search(r"(улица|проспект|шоссе|переулок|бульвар|набережная|дом)",line,re.I) and len(line)<180:address=line.strip();break
            return {"name":name,"category":rubric,"city":city,"address":address,"phones":phones,"site":links.get("site",""),"vk":links.get("vk",[]),"tg":links.get("tg",[]),"wa":links.get("wa",[]),"email":links.get("email",[]),"rating":rating,"reviews":reviews,"url":url,"source":"2ГИС"}
        except Exception as e:self.log(f"2ГИС: карточка пропущена ({type(e).__name__})");return None
def inspect_instagram_profile(raw_url):
    raw=(raw_url or "").strip()
    if not raw:raise ValueError("Укажите ссылку или username Instagram.")
    if not raw.startswith(("https://","http://")):raw="https://www.instagram.com/"+raw.lstrip("@/")+"/"
    parsed=urlparse(raw)
    if parsed.hostname not in ("instagram.com","www.instagram.com"):raise ValueError("Поддерживаются только ссылки instagram.com.")
    username=parsed.path.strip("/").split("/")[0]
    if not re.fullmatch(r"[A-Za-z0-9._]{1,30}",username):raise ValueError("Не удалось распознать username Instagram.")
    url=f"https://www.instagram.com/{username}/"
    try:r=requests.get(url,headers={"User-Agent":"Mozilla/5.0 (compatible; NeoStudio/2.0)","Accept-Language":"ru-RU,ru;q=0.9,en;q=0.7"},timeout=15,allow_redirects=True)
    except requests.RequestException as e:raise RuntimeError(f"Instagram недоступен: {type(e).__name__}.") from None
    if r.status_code in (401,403,429):raise RuntimeError("Instagram ограничил публичный просмотр. Добавьте профиль вручную или импортируйте CSV.")
    if r.status_code>=400:raise RuntimeError(f"Instagram вернул HTTP {r.status_code}.")
    html=r.text[:1000000]
    def meta(prop):
        pats=[r'<meta[^>]+property=["\']'+re.escape(prop)+r'["\'][^>]+content=["\']([^"\']*)',r'<meta[^>]+content=["\']([^"\']*)["\'][^>]+property=["\']'+re.escape(prop)+r'["\']']
        for p in pats:
            m=re.search(p,html,re.I)
            if m:return m.group(1).replace("&quot;",'"').replace("&amp;","&")
        return ""
    title,description=meta("og:title"),meta("og:description")
    if not title and not description:raise RuntimeError("Instagram не отдал публичные метаданные профиля (возможно, профиль закрыт или нужна авторизация).")
    contacts=extract_from_text(description+"\n"+html[:150000]);clean=re.sub(r"\s*\(@[^)]*\)\s*"," ",title).strip()
    phones=[]
    for raw_phone in PHONE_RE.findall(description+"\n"+html[:150000]):
        phone=normalize_phone(raw_phone)
        if phone and phone not in phones:phones.append(phone)
    external=[]
    for href in re.findall(r'<a[^>]+href=["\']([^"\']+)["\']',html[:250000],re.I):
        if any(host in href.lower() for host in ("taplink.cc","linktr.ee","wa.me","t.me")) and href not in external:external.append(href)
    return {"name":clean or "@"+username,"category":"Instagram / бизнес-профиль","city":"","address":"","phones":phones,"site":"","vk":contacts.get("vk",[]),"tg":contacts.get("tg",[]),"wa":contacts.get("wa",[]),"email":contacts.get("email",[]),"rating":None,"reviews":None,"url":url,"instagram":url,"external":"\n".join(external[:5]),"description":description,"source":"Instagram"}

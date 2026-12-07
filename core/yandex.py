"""Сбор карточек организаций из Яндекс Карт через Playwright.
Селекторы меняются, поэтому используются несколько fallback-вариантов.
"""
import asyncio,os,random,re,sys,subprocess,threading
from pathlib import Path
from urllib.parse import quote
from .contacts import classify_links,normalize_phone,PHONE_RE,merge
from .deep import scan_site
from .config import ROOT
ORG_HREF=re.compile(r"/maps/org/[^/]+/(\d+)")
DISTRICT_SUFFIX=["центр","север","юг","запад","восток"]
_BROWSER_INSTALL_LOCK=threading.Lock()
class StopRequested(Exception):pass
class CaptchaError(Exception):pass
def _browsers_path():
    p=ROOT/"browsers";p.mkdir(parents=True,exist_ok=True);os.environ["PLAYWRIGHT_BROWSERS_PATH"]=str(p);return p
def ensure_chromium_installed(log=None):
    with _BROWSER_INSTALL_LOCK:
        browser_root=_browsers_path()
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw: executable=Path(pw.chromium.executable_path)
        if executable.is_file():return executable
        from playwright._impl._driver import compute_driver_executable
        node,cli=compute_driver_executable()
        if not Path(node).is_file() or not Path(cli).is_file():raise RuntimeError("Не найден установщик Playwright. Переустановите Neo Studio.")
        env=os.environ.copy();env["PLAYWRIGHT_BROWSERS_PATH"]=str(browser_root)
        if log:log("Первый запуск: загружаю Chromium. Это делается один раз.")
        try:result=subprocess.run([node,cli,"install","chromium","--no-shell"],env=env,capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=900,check=False)
        except subprocess.TimeoutExpired:raise RuntimeError("Загрузка Chromium превысила 15 минут. Проверьте сеть и повторите.") from None
        if result.returncode:raise RuntimeError("Не удалось установить Chromium: "+(result.stderr or result.stdout or "ошибка загрузки")[-1000:])
        with sync_playwright() as pw:executable=Path(pw.chromium.executable_path)
        if not executable.is_file():raise RuntimeError("Chromium установщик завершился, но файл браузера не найден.")
        if log:log("Chromium установлен.")
        return executable
def split_list(s):
    items=s if isinstance(s,list) else re.split(r"[\n;,]+",s or "")
    return [x.strip() for x in items if x and x.strip()]
class YandexParser:
    BASE="https://yandex.ru"
    def __init__(self,settings,log,progress,is_stopped,on_record):self.s=settings;self.log=log;self.progress=progress;self.is_stopped=is_stopped;self.on_record=on_record;self.seen=set();self.found=0;self.pair_found=0;self.preknown_site_ids=set()
    def run(self,cities,rubrics,city_meta=None):
        ensure_chromium_installed(self.log)
        if sys.platform=="win32":asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
        asyncio.run(self._run(cities,rubrics,city_meta or {}))
    async def _run(self,cities,rubrics,city_meta):
        from playwright.async_api import async_playwright
        async with async_playwright() as pw:
            browser=await pw.chromium.launch(channel="chromium",headless=bool(self.s["headless"]),args=["--lang=ru-RU"])
            ctx=await browser.new_context(locale="ru-RU",viewport={"width":1366,"height":850},user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36")
            try:
                for city in cities:
                    for rubric in rubrics:
                        self.pair_found=0
                        for query in self._queries(city,rubric,city_meta.get(city,0)):
                            self._check_stop()
                            if self._limit_reached():break
                            await self._collect_query(ctx,city,rubric,query)
            finally:await ctx.close();await browser.close()
    def _queries(self,city,rubric,population):
        area=str(self.s.get("area") or "").strip();base=f"{rubric} {city}"+(f" {area}" if area else "");qs=[base]
        if self.s.get("geo_grid_search") and population>=500000:qs += [f"{base} {d}" for d in DISTRICT_SUFFIX]
        return qs
    def _check_stop(self):
        if self.is_stopped():raise StopRequested()
    def _limit_reached(self):
        m=int(self.s.get("max_results") or 0);return bool(m) and self.pair_found>=m
    async def _pause(self):await asyncio.sleep(random.uniform(float(self.s["delay_min"]),float(self.s["delay_max"])))
    async def _guard_captcha(self,page):
        def blocked():return "captcha" in page.url.lower() or bool(re.search(r"showcaptcha|CheckboxCaptcha|SmartCaptcha",page.url))
        if not blocked():
            try:
                if await page.locator(".CheckboxCaptcha,.AdvancedCaptcha,#js-button").count()==0:return
            except Exception:return
        if self.s["headless"]:raise CaptchaError("Яндекс запросил капчу. Выключите фоновый режим и пройдите проверку вручную.")
        self.log("Яндекс запросил капчу. Пройдите её в открытом окне; ожидаю до 3 минут…")
        for _ in range(90):
            self._check_stop();await asyncio.sleep(2)
            if not blocked() and await page.locator(".CheckboxCaptcha,.AdvancedCaptcha").count()==0:self.log("Проверка пройдена.");return
        raise CaptchaError("Проверка Яндекса не пройдена за 3 минуты.")
    async def _collect_query(self,ctx,city,rubric,query):
        self.log(f"Яндекс Карты: поиск «{query}»");page=await ctx.new_page()
        try:
            await page.goto(f"{self.BASE}/maps/?text={quote(query)}&z=11",wait_until="domcontentloaded",timeout=60000);await self._guard_captcha(page)
            try:await page.wait_for_selector('a[href*="/maps/org/"]',timeout=20000)
            except Exception:self.log("По запросу карточки не найдены.");return
            links=await self._scroll_collect(page)
        finally:await page.close()
        new=[]; skipped_known_sites=0
        for href in links:
            m=ORG_HREF.search(href)
            if not m or m.group(1) in self.seen: continue
            ident=m.group(1);self.seen.add(ident)
            if self.s.get("no_site_only") and ident in self.preknown_site_ids:
                skipped_known_sites+=1
                continue
            new.append((self.BASE+href.split("?")[0]) if href.startswith("/") else href.split("?")[0])
        if skipped_known_sites:
            self.log(f"Режим «Без сайта»: пропущено прямо в выдаче {skipped_known_sites} карточек с указанным сайтом")
        self.log(f"Найдено карточек для проверки: {len(new)} новых")
        q=asyncio.Queue()
        for u in new:q.put_nowait(u)
        workers=[asyncio.create_task(self._worker(ctx,q,city,rubric)) for _ in range(max(1,int(self.s["parallel_workers"])))]
        await asyncio.gather(*workers)
    async def _scroll_collect(self,page):
        collected={};stale=0;limit=int(self.s.get("max_results") or 0)
        for _ in range(300):
            self._check_stop()
            cards=await page.eval_on_selector_all('a[href*="/maps/org/"]', """els=>els.map(a=>{const card=a.closest('.search-snippet-view,.search-business-snippet-view,.business-snippet-view,.search-list-item-view');return {href:a.getAttribute('href'),links:card?[...card.querySelectorAll('a[href]')].map(x=>x.href):[]}})""")
            before=len(collected)
            for item in cards:
                h=item.get("href")
                m=ORG_HREF.search(h or "")
                if m:
                    collected.setdefault(m.group(1),h)
                    if self.s.get("no_site_only") and classify_links(item.get("links") or []).get("site"):
                        self.preknown_site_ids.add(m.group(1))
            if limit and len(collected)>=limit*2:break
            stale=stale+1 if len(collected)==before else 0
            if stale>=6:break
            await page.evaluate("""()=>{const c=document.querySelector('.scroll__container,.search-list-view__list');if(c)c.scrollBy(0,2400);else window.scrollBy(0,2400);const a=document.querySelectorAll('a[href*="/maps/org/"]');if(a.length)a[a.length-1].scrollIntoView()}""")
            await asyncio.sleep(.8);await self._guard_captcha(page)
        return list(collected.values())
    async def _worker(self,ctx,queue,city,rubric):
        page=await ctx.new_page()
        try:
            while not queue.empty():
                self._check_stop()
                if self._limit_reached():return
                try:url=queue.get_nowait()
                except asyncio.QueueEmpty:return
                try:rec=await self._parse_org(page,url,city,rubric)
                except (StopRequested,CaptchaError):raise
                except Exception as e:self.log(f"Карточка пропущена ({type(e).__name__}).");continue
                if rec:
                    if self.s.get("no_site_only") and rec.get("site"):
                        self.log(f"Пропуск с сайтом: {rec.get('name','')}")
                        await self._pause()
                        continue
                    if self.s.get("deep_contact_search") and rec.get("site"):
                        extra=await asyncio.to_thread(scan_site,rec["site"])
                        if extra:
                            merge(rec,extra)
                            rec["phones"] += [p for p in extra.get("phones",[]) if p not in rec["phones"]]
                    self.found+=1;self.pair_found+=1;self.on_record(rec);self.progress(self.found)
                await self._pause()
        finally:await page.close()
    async def _text(self,page,selectors):
        for sel in selectors:
            try:
                loc=page.locator(sel).first
                if await loc.count():
                    value=(await loc.inner_text(timeout=2500)).strip()
                    if value:return value
            except Exception:continue
        return ""
    async def _parse_org(self,page,url,city,rubric):
        await page.goto(url,wait_until="domcontentloaded",timeout=45000);await self._guard_captcha(page)
        try:await page.wait_for_selector("h1",timeout=12000)
        except Exception:return None
        await asyncio.sleep(.5);name=await self._text(page,["h1.orgpage-header-view__header","h1"])
        if not name:return None
        address=await self._text(page,[".business-contacts-view__address-link",".orgpage-header-view__address"])
        category=await self._text(page,[".business-categories-view__category",".orgpage-header-view__category"]) or rubric
        rating_raw=await self._text(page,[".business-rating-badge-view__rating-text",".business-summary-rating-badge-view__rating-text"])
        reviews_raw=await self._text(page,[".business-rating-amount-view",".business-summary-rating-badge-view__rating-count"])
        try:
            btn=page.locator(".card-phones-view__more,.orgpage-phones-view__more").first
            if await btn.count():await btn.click(timeout=1500)
        except Exception:pass
        phones=[]
        try:
            for t in await page.locator(".orgpage-phones-view__phone-number,.card-phones-view__phone-number").all_inner_texts():
                p=normalize_phone(t)
                if p and p not in phones:phones.append(p)
        except Exception:pass
        if not phones:
            body=await page.inner_text("body")
            for m in PHONE_RE.findall(body):
                p=normalize_phone(m)
                if p and p not in phones:phones.append(p)
        hrefs=await page.eval_on_selector_all(".business-card-view a[href],.orgpage-view a[href],.business-contacts-view a[href],.business-urls-view a[href]","els=>els.map(e=>e.getAttribute('href'))")
        links=classify_links([h for h in hrefs if h and not h.startswith("/")]);mr=re.search(r"\d[.,]\d",rating_raw or "");mv=re.search(r"\d+",(reviews_raw or "").replace("\u00a0",""))
        return {"name":name,"category":category,"city":city,"address":address,"phones":phones,"site":links["site"],"vk":links["vk"],"tg":links["tg"],"wa":links["wa"],"email":links["email"],"rating":float(mr.group(0).replace(",",".")) if mr else None,"reviews":int(mv.group(0)) if mv else None,"url":url,"source":"Яндекс Карты"}

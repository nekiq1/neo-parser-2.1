"""Neo Studio — локальная платформа сбора, баз и лёгкой CRM."""
import json, os, sys, threading, time, webbrowser, re
from datetime import datetime
from pathlib import Path
from flask import Flask, jsonify, request, send_from_directory, send_file, abort, Response
from core import config, filters as F, export, mockups, outreach, ai, lead_crm
from core.yandex import YandexParser, StopRequested, CaptchaError, split_list
from core.contacts import normalize_phone
from core.sources import TwoGisParser, inspect_instagram_profile
from core import telegram as TG

if sys.stdout is None: sys.stdout = open(os.devnull, "w")
if sys.stderr is None: sys.stderr = open(os.devnull, "w")
app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 30 * 1024 * 1024
config.ensure_dirs()

class Job:
    def __init__(self):
        self.lock=threading.RLock();self.logs=[];self.reset()
    def reset(self):
        self.running=False;self.stop_flag=False;self.records=[];self.record_keys=set();self.error="";self.last_file="";self.title="neo";self.base="";self.source=""
    def log(self,msg):
        line=f"{datetime.now():%H:%M:%S} {str(msg)[:600]}"
        with self.lock:self.logs=(self.logs+[line])[-500:]
        try:
            with open(config.LOG_FILE,"a",encoding="utf-8") as f:f.write(f"{datetime.now():%Y-%m-%d} {line}\n")
        except OSError:pass
    def add(self,rec):
        with self.lock:
            key=str(rec.get("url") or rec.get("site") or rec.get("name") or "").lower()
            if key and key in self.record_keys:return
            if key:self.record_keys.add(key)
            self.records.append(rec)
JOB=Job()
FALLBACK_CITIES=["Москва","Санкт-Петербург","Новосибирск","Екатеринбург","Казань","Нижний Новгород","Челябинск","Самара","Уфа","Ростов-на-Дону","Краснодар","Воронеж","Пермь","Волгоград","Тюмень","Омск","Красноярск","Сочи","Тула","Ярославль","Иркутск","Калининград","Хабаровск","Владивосток","Саратов","Тверь","Рязань","Курск","Белгород","Ставрополь","Барнаул","Кемерово","Липецк","Ижевск"]
def _load_city_catalog():
    """Restore the full original Neo city list from its public source when online.
    A compact local fallback keeps the application usable offline.
    """
    cache=config.ROOT/"cities-cache.json"
    try:
        cached=json.loads(cache.read_text(encoding="utf-8"))
        if isinstance(cached,dict) and len(cached.get("cities",[]))>=100:return cached["cities"]
    except (OSError,ValueError,TypeError):pass
    try:
        import requests
        response=requests.get("https://raw.githubusercontent.com/nekiq1/neo-parser/main/assets/cities.json",timeout=3)
        if response.ok and len(response.content)<=500_000:
            payload=response.json();items=payload.get("cities",[])
            if isinstance(items,list) and len(items)>=100:
                cache.write_text(json.dumps({"cities":items},ensure_ascii=False),encoding="utf-8")
                return items
    except Exception:pass
    try:
        raw=json.loads((config.ASSETS/"cities.json").read_text(encoding="utf-8"))
        if isinstance(raw,dict) and raw.get("cities"):return raw["cities"]
    except (OSError,ValueError,TypeError):pass
    return [{"name":x,"region":"Россия","population":0} for x in FALLBACK_CITIES]
CITIES=_load_city_catalog()
POP={c["name"]:c.get("population",0) for c in CITIES if isinstance(c,dict) and c.get("name")}

def _run_job(cities,rubrics,settings,source):
    try:
        JOB.log(f"Старт {source}: города={cities}; ниши={rubrics}; лимит на пару={settings.get('max_results') or 'без лимита'}")
        parser=YandexParser(settings,JOB.log,lambda n:None,lambda:JOB.stop_flag,JOB.add) if source=="Яндекс Карты" else TwoGisParser(settings,JOB.log,lambda:JOB.stop_flag,JOB.add,lambda n:None)
        parser.run(cities,rubrics,POP) if source=="Яндекс Карты" else parser.run(cities,rubrics)
        JOB.log(f"Сбор из {source} завершён.")
    except StopRequested:JOB.log("Сбор остановлен пользователем.")
    except CaptchaError as e:JOB.error=str(e);JOB.log(JOB.error)
    except Exception as e:
        msg=str(e)
        if "Executable doesn't exist" in msg or "playwright install" in msg:msg="Chromium не найден. Откройте настройки браузера и повторите проверку."
        elif "net::ERR" in msg:msg="Сетевая ошибка. Проверьте подключение к интернету."
        JOB.error=msg[:400];JOB.log("Ошибка: "+JOB.error)
    finally:
        with JOB.lock:JOB.running=False
        if JOB.records:
            try:
                p=export.save_xlsx(JOB.records,config.DB_DIR,"leads_"+JOB.title);JOB.last_file=p.name;JOB.base=p.name
                JOB.log(f"Сохранено: databases/{p.name} ({len(JOB.records)} лидов)")
            except Exception as e:JOB.log(f"Не удалось сохранить Excel: {type(e).__name__}")

def _safe_base(name):
    name=Path(str(name or "")).name
    p=(config.DB_DIR/name).resolve()
    if p.parent!=config.DB_DIR.resolve() or p.suffix.lower()!=".xlsx" or not p.exists():abort(404)
    return p

def _filtered(args):
    try:flt=F.Filters.from_dict(json.loads(args.get("filters","{}") or "{}"))
    except (ValueError,TypeError):flt=F.Filters()
    tab=F.tab_filter(args.get("tab","all"))
    with JOB.lock:recs=list(JOB.records);base=JOB.base
    enriched=lead_crm.enrich_records(base,recs)
    return recs,enriched,F.apply(F.apply(recs,tab),flt),F.apply(F.apply(enriched,tab),flt)

@app.get("/")
def index():return send_from_directory(config.STATIC,"index.html")
@app.get("/api/cities")
def cities():return jsonify(CITIES)
@app.route("/api/settings",methods=["GET","POST"])
def settings():
    if request.method=="POST":config.save_settings(request.get_json(silent=True) or {})
    return jsonify(config.public_settings())
@app.get("/api/sources")
def sources():return jsonify([{"id":"yandex","name":"Яндекс Карты","state":"ready","detail":"Поиск организаций по городу и нише"},{"id":"2gis","name":"2ГИС","state":"ready","detail":"Публичные карточки компаний"},{"id":"telegram","name":"Telegram","state":"optional","detail":"Поиск и обработка диалогов подключённого аккаунта"},{"id":"instagram","name":"Instagram","state":"public","detail":"Проверка публичных профилей без обхода авторизации"}])
@app.post("/api/start")
def start():
    data=request.get_json(silent=True) or {};cities_=split_list(data.get("cities"));rubrics=split_list(data.get("rubrics"));source="2ГИС" if data.get("source")=="2gis" else "Яндекс Карты"
    if not cities_ or not rubrics:return jsonify(error="Укажите хотя бы один город и одну нишу."),400
    with JOB.lock:
        if JOB.running:return jsonify(error="Сбор уже выполняется."),409
        JOB.reset();JOB.running=True;JOB.source=source;JOB.title=f"{source}_{cities_[0]}_{rubrics[0]}".lower().replace(" ","_")
        s=config.load_settings();s["area"]=str(data.get("area") or "")[:120]
        s["no_site_only"]=bool(data.get("no_site_only", False))
        if s["no_site_only"]:
            # No official site means there is no domain to crawl for contacts.
            s["deep_contact_search"]=False
            JOB.log("Включён режим «Только без сайта»: карточки с найденным сайтом будут пропускаться.")
        if data.get("limit") not in (None,""):
            try:s["max_results"]=max(0,min(100000,int(data["limit"])))
            except (TypeError,ValueError):pass
        JOB.log(f"Запущен источник: {source}")
        threading.Thread(target=_run_job,args=(cities_,rubrics,s,source),daemon=True).start()
    return jsonify(ok=True)
@app.post("/api/stop")
def stop():JOB.stop_flag=True;JOB.log("Запрошена остановка…");return jsonify(ok=True)
@app.get("/api/status")
def status():
    recs,enriched,raw,shown=_filtered(request.args);page=max(0,min(100000,int(request.args.get("page",0))))
    return jsonify(running=JOB.running,error=JOB.error,total=len(recs),shown=len(shown),counters=F.counters(recs),rows=shown[page*100:(page+1)*100],base=JOB.base,source=JOB.source,tail=JOB.logs[-1:] or ["Готов к работе."])
@app.get("/api/export")
def export_now():
    _,_,_,out=_filtered(request.args)
    if not out:return jsonify(error="Нет данных для экспорта."),400
    p=export.save_xlsx(out,config.DB_DIR,f"{JOB.title}_{request.args.get('tab','all')}")
    return send_file(p,as_attachment=True,download_name=p.name)
@app.get("/api/logs")
def logs():return jsonify(lines=JOB.logs[-300:])
@app.post("/api/logs/clear")
def logs_clear():
    with JOB.lock:JOB.logs=[]
    return jsonify(ok=True)
@app.get("/api/logs/file")
def logs_file():return send_file(config.LOG_FILE,as_attachment=True,download_name="neo.log") if config.LOG_FILE.exists() else Response("",mimetype="text/plain")

@app.get("/api/overview")
def overview():
    sent=outreach.load_sent(config.SENT_FILE);bases=[]
    for b in export.list_bases(config.DB_DIR):
        p=config.DB_DIR/b["name"]
        try:
            rows=export.load_base(p);info={"count":len(rows),"ready":sum(bool(r.get("phones")) for r in rows),"no_site":sum(not r.get("site") for r in rows),"vk":sum(bool(r.get("vk")) for r in rows),"tg":sum(bool(r.get("tg")) for r in rows),"wa":sum(bool(r.get("wa")) for r in rows),"hot":sum(lead_crm.score(r)["score"]>=65 for r in rows)}
        except Exception:info={"count":0,"ready":0,"no_site":0,"vk":0,"tg":0,"wa":0,"hot":0}
        bases.append({**b,**info,"mockups":mockups.count(config.SITES_DIR,p.stem),"sent":len(sent.get(b["name"],[]))})
    total={"bases":len(bases),"orgs":sum(x["count"] for x in bases),"mockups":sum(x["mockups"] for x in bases),"sent":sum(x["sent"] for x in bases),"hot":sum(x["hot"] for x in bases)}
    return jsonify(bases=bases,totals=total,crm=lead_crm.report(bases,lambda n:export.load_base(_safe_base(n))))
@app.post("/api/bases/<name>/open")
def open_base(name):
    p=_safe_base(name)
    with JOB.lock:
        if JOB.running:return jsonify(error="Дождитесь окончания сбора."),409
        JOB.records=export.load_base(p);JOB.record_keys={str(r.get("url") or r.get("site") or r.get("name") or "").lower() for r in JOB.records};JOB.title=p.stem;JOB.base=p.name;JOB.source=""
    JOB.log(f"Открыта база {p.name}: {len(JOB.records)} записей")
    return jsonify(ok=True,count=len(JOB.records))
@app.delete("/api/bases/<name>")
def delete_base(name):
    p=_safe_base(name)
    with JOB.lock:
        if JOB.running:return jsonify(error="Нельзя удалять базу во время сбора."),409
        if JOB.base==p.name:JOB.records=[];JOB.record_keys=set();JOB.base="";JOB.title="neo"
    p.unlink();lead_crm.delete_base(p.name)
    sent=outreach.load_sent(config.SENT_FILE);sent.pop(p.name,None);config.SENT_FILE.write_text(json.dumps(sent,ensure_ascii=False),encoding="utf-8")
    for path in (config.SITES_DIR/p.stem,):
        if path.exists():
            import shutil;shutil.rmtree(path,ignore_errors=True)
    return jsonify(ok=True)
@app.post("/api/import")
def import_base():
    with JOB.lock:
        if JOB.running:return jsonify(error="Дождитесь завершения активного сбора перед импортом."),409
    f=request.files.get("file")
    if not f or not f.filename:return jsonify(error="Выберите CSV или XLSX-файл."),400
    suffix=Path(f.filename).suffix.lower()
    if suffix not in (".csv",".xlsx"):return jsonify(error="Поддерживаются только CSV и XLSX."),400
    temp=config.ROOT/"import_temp"/re.sub(r"[^\w.-]","_",Path(f.filename).name)
    temp.parent.mkdir(exist_ok=True);f.save(temp)
    try:rows=export.import_table(temp)
    except Exception as e:return jsonify(error=f"Не удалось прочитать файл: {type(e).__name__}. Проверьте заголовки таблицы."),400
    finally:temp.unlink(missing_ok=True)
    if not rows:return jsonify(error="Не найдено строк с названием компании. Поддерживаемые колонки: Название, Телефоны, Сайт, Telegram, WhatsApp, Email, Город."),400
    p=export.save_xlsx(rows,config.DB_DIR,"import_"+Path(f.filename).stem)
    with JOB.lock:JOB.records=rows;JOB.record_keys={str(r.get("url") or r.get("site") or r.get("name") or "").lower() for r in rows};JOB.base=p.name;JOB.title=p.stem
    JOB.log(f"Импортировано {len(rows)} лидов из {Path(f.filename).name}")
    return jsonify(ok=True,count=len(rows),base=p.name)
@app.post("/api/instagram/inspect")
def instagram_inspect():
    with JOB.lock:
        if JOB.running:return jsonify(error="Дождитесь завершения активного сбора."),409
    data=request.get_json(silent=True) or {}
    try:rec=inspect_instagram_profile(data.get("url",""))
    except Exception as e:return jsonify(error=str(e)[:350]),400
    p=export.save_xlsx([rec],config.DB_DIR,"instagram_"+rec["name"])
    with JOB.lock:JOB.records=[rec];JOB.record_keys={str(rec.get("url") or rec.get("name") or "").lower()};JOB.title="instagram_public_profiles";JOB.base=p.name;JOB.source="Instagram"
    JOB.log(f"Добавлен публичный Instagram-профиль: {rec['name']}")
    return jsonify(ok=True,record=lead_crm.enrich_records(p.name,[rec])[0],base=p.name)

@app.post("/api/crm/state")
def crm_state():
    d=request.get_json(silent=True) or {};base=str(d.get("base") or JOB.base)
    if not base:return jsonify(error="Сначала откройте базу."),400
    _safe_base(base)
    try:out=lead_crm.update_state(base,str(d.get("key") or ""),str(d.get("stage") or "new"),str(d.get("note") or ""))
    except ValueError as e:return jsonify(error=str(e)),400
    return jsonify(ok=True,state=out)
@app.get("/api/crm/events")
def crm_events():
    base=request.args.get("base") or JOB.base;key=request.args.get("key","")
    if not base:return jsonify(events=[])
    _safe_base(base);return jsonify(events=lead_crm.events(base,key))
@app.post("/api/tools/phones")
def check_phones():
    d=request.get_json(silent=True) or {};p=_safe_base(d.get("base",JOB.base));rows=export.load_base(p);occurrences={};invalid=[];total_count=0
    for r in rows:
        for raw in (r.get("phones") or []):
            total_count+=1;value=str(raw).strip();normalized=normalize_phone(value)
            if not normalized:invalid.append({"company":r.get("name",""),"phone":value});continue
            occurrences.setdefault(normalized,[]).append(r.get("name",""))
    normalized_rows=[{"phone":phone,"companies":names,"count":len(names)} for phone,names in sorted(occurrences.items())]
    duplicates=[x for x in normalized_rows if x["count"]>1]
    return jsonify(ok=True,total=total_count,unique=len(occurrences),invalid=len(invalid),duplicates=len(duplicates),rows=normalized_rows,invalid_rows=invalid,duplicate_rows=duplicates)


@app.post("/api/mockups/generate")
def mockups_generate():
    d=request.get_json(silent=True) or {};p=_safe_base(d.get("base",""));res=mockups.generate(export.load_base(p),config.SITES_DIR,p.stem,bool(d.get("overwrite")));JOB.log(f"Макеты: создано {res['made']}, пропущено {res['skipped']}");return jsonify(res)
@app.get("/api/mockups/zip")
def mockups_zip():
    p=_safe_base(request.args.get("base",""))
    if not mockups.count(config.SITES_DIR,p.stem):return jsonify(error="Для этой базы ещё нет макетов."),400
    return Response(mockups.zip_folder(config.SITES_DIR,p.stem),mimetype="application/zip",headers={"Content-Disposition":f"attachment; filename={p.stem}_sites.zip"})
@app.get("/api/outreach")
def outreach_list():
    p=_safe_base(request.args.get("base",JOB.base));ch=request.args.get("channel","tg")
    if ch not in ("tg","wa","vk"):abort(400)
    tpl=request.args.get("template") or config.load_settings()["outreach_template"];sent=set(outreach.load_sent(config.SENT_FILE).get(p.name,[]))
    return jsonify(items=outreach.build(export.load_base(p),ch,tpl,sent))
@app.post("/api/outreach/mark")
def outreach_mark():
    d=request.get_json(silent=True) or {};outreach.mark(config.SENT_FILE,_safe_base(d.get("base",JOB.base)).name,str(d.get("key","")),bool(d.get("done",True)));return jsonify(ok=True)
@app.post("/api/ai")
def ai_ask():
    prompt=(request.get_json(silent=True) or {}).get("prompt","").strip()
    if not prompt:return jsonify(error="Пустой запрос."),400
    try:return jsonify(text=ai.ask(config.load_settings(),prompt))
    except Exception as e:return jsonify(error=str(e)[:350]),502

# Telegram account and CRM inbox; one operator-selected account/dialog at a time.
def _tg_call(fn,*args):
    try:return jsonify(fn(*args))
    except Exception as e:return jsonify(error=str(e)[:350]),400
@app.get("/api/telegram/accounts")
def telegram_accounts():return _tg_call(TG.accounts)
@app.post("/api/telegram/send-code")
def telegram_send_code():
    d=request.get_json(silent=True) or {};return _tg_call(TG.send_code,d.get("phone",""))
@app.post("/api/telegram/confirm")
def telegram_confirm():
    d=request.get_json(silent=True) or {};return _tg_call(TG.confirm_code,d.get("phone",""),d.get("code",""),d.get("password",""))
@app.delete("/api/telegram/accounts/<phone>")
def telegram_remove(phone):return _tg_call(TG.remove_account,phone)
@app.get("/api/telegram/dialogs")
def telegram_dialogs():return _tg_call(TG.dialogs,request.args.get("phone",""),request.args.get("limit",60))
@app.get("/api/telegram/messages")
def telegram_messages():return _tg_call(TG.messages,request.args.get("phone",""),request.args.get("peer_id",""),request.args.get("limit",40))
@app.post("/api/telegram/send")
def telegram_send():
    d=request.get_json(silent=True) or {};return _tg_call(TG.send_message,d.get("phone",""),d.get("peer_id",""),d.get("message",""))
@app.post("/api/telegram/search")
def telegram_search():
    with JOB.lock:
        if JOB.running:return jsonify(error="Дождитесь завершения активного сбора."),409
    d=request.get_json(silent=True) or {}
    try:result=TG.search_requests(d.get("phone",""),d.get("query",""),d.get("limit",60))
    except Exception as e:return jsonify(error=str(e)[:350]),400
    if result:
        p=export.save_xlsx(result,config.DB_DIR,"telegram_requests_"+re.sub(r"[^\w-]","_",str(d.get("query","")))[:30])
        with JOB.lock:JOB.records=result;JOB.record_keys={str(r.get("url") or r.get("name") or "").lower() for r in result};JOB.base=p.name;JOB.title=p.stem;JOB.source="Telegram"
        JOB.log(f"Telegram: найдено сообщений {len(result)}; сохранено {p.name}")
    return jsonify(ok=True,count=len(result),base=p.name if result else "",items=result[:30])
@app.get("/api/check-browser")
def check_browser():
    try:
        from playwright.sync_api import sync_playwright
        from core.yandex import ensure_chromium_installed
        ensure_chromium_installed(JOB.log)
        with sync_playwright() as pw:b=pw.chromium.launch(channel="chromium",headless=True);version=b.version;b.close()
        return jsonify(ok=True,version=version)
    except Exception as e:return jsonify(ok=False,error=str(e)[:350])

def main(port=5057):
    url=f"http://127.0.0.1:{port}"
    threading.Thread(target=lambda:app.run(host="127.0.0.1",port=port,threaded=True,use_reloader=False),daemon=True).start();time.sleep(.8)
    try:
        import webview
        webview.create_window("Neo Studio",url,width=1360,height=900,min_size=(1080,700));webview.start()
    except Exception:
        webbrowser.open(url)
        try:
            while True:time.sleep(3600)
        except KeyboardInterrupt:pass
if __name__=="__main__":
    if "--self-test" in sys.argv:config.ensure_dirs();raise SystemExit(0)
    main()

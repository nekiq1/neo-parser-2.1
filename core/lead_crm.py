"""Локальная CRM: статусы, заметки, события и объяснимая оценка лидов."""
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from .config import ROOT
CRM_DB=ROOT/"neo_crm.sqlite3"
STAGES=("new","contacted","replied","qualified","won","lost")
STAGE_LABELS={"new":"Новый","contacted":"Связались","replied":"Ответил","qualified":"Квалифицирован","won":"Успех","lost":"Закрыт"}
@contextmanager
def _db():
    CRM_DB.parent.mkdir(parents=True,exist_ok=True);con=sqlite3.connect(CRM_DB,timeout=15);con.row_factory=sqlite3.Row
    try:
        con.execute("CREATE TABLE IF NOT EXISTS lead_state(base_name TEXT NOT NULL,lead_key TEXT NOT NULL,stage TEXT NOT NULL DEFAULT 'new',note TEXT NOT NULL DEFAULT '',updated_at TEXT NOT NULL,PRIMARY KEY(base_name,lead_key))")
        con.execute("CREATE TABLE IF NOT EXISTS lead_events(id INTEGER PRIMARY KEY AUTOINCREMENT,base_name TEXT NOT NULL,lead_key TEXT NOT NULL,event_type TEXT NOT NULL,detail TEXT NOT NULL DEFAULT '',created_at TEXT NOT NULL)")
        yield con
        con.commit()
    except Exception:
        con.rollback();raise
    finally:con.close()
def lead_key(r):return str(r.get("url") or r.get("site") or r.get("name") or "").strip().lower()
def score(r):
    pts=0;why=[]
    if r.get("phones"):pts+=30;why.append("есть телефон")
    if not r.get("site"):pts+=25;why.append("нет собственного сайта")
    if r.get("email"):pts+=10;why.append("есть email")
    if r.get("tg") or r.get("wa") or r.get("vk"):pts+=10;why.append("есть канал связи")
    try:rating=float(r.get("rating") or 0)
    except (TypeError,ValueError):rating=0
    if rating>=4.5:pts+=15;why.append("высокий рейтинг")
    elif rating>=4:pts+=10;why.append("хороший рейтинг")
    try:reviews=int(r.get("reviews") or 0)
    except (TypeError,ValueError):reviews=0
    if reviews>=20:pts+=10;why.append("есть отзывы")
    return {"score":min(100,pts),"reasons":why}
def get_state(base,key):
    with _db() as con:row=con.execute("SELECT stage,note,updated_at FROM lead_state WHERE base_name=? AND lead_key=?",(base,key)).fetchone()
    return dict(row) if row else {"stage":"new","note":"","updated_at":""}
def update_state(base,key,stage,note):
    if stage not in STAGES:raise ValueError("Неизвестный статус лида.")
    now=datetime.now().isoformat(timespec="seconds");note=str(note or "")[:4000]
    with _db() as con:
        old=con.execute("SELECT stage,note FROM lead_state WHERE base_name=? AND lead_key=?",(base,key)).fetchone()
        con.execute("INSERT INTO lead_state(base_name,lead_key,stage,note,updated_at) VALUES(?,?,?,?,?) ON CONFLICT(base_name,lead_key) DO UPDATE SET stage=excluded.stage,note=excluded.note,updated_at=excluded.updated_at",(base,key,stage,note,now))
        if not old or old["stage"]!=stage:con.execute("INSERT INTO lead_events(base_name,lead_key,event_type,detail,created_at) VALUES(?,?,?,?,?)",(base,key,"stage",stage,now))
        if not old or old["note"]!=note:con.execute("INSERT INTO lead_events(base_name,lead_key,event_type,detail,created_at) VALUES(?,?,?,?,?)",(base,key,"note","Заметка обновлена",now))
        con.commit()
    return {"stage":stage,"stage_label":STAGE_LABELS[stage],"note":note,"updated_at":now}
def enrich_records(base,records):
    with _db() as con:rows=con.execute("SELECT lead_key,stage,note,updated_at FROM lead_state WHERE base_name=?",(base,)).fetchall()
    states={r["lead_key"]:dict(r) for r in rows};out=[]
    for r in records:
        key=lead_key(r);state=states.get(key,{"stage":"new","note":"","updated_at":""})
        out.append({**r,**score(r),**state,"lead_key":key,"stage_label":STAGE_LABELS.get(state["stage"],"Новый")})
    return out
def report(bases,loader):
    totals={s:0 for s in STAGES};rated=hot=0
    for b in bases:
        try:rows=enrich_records(b["name"],loader(b["name"]))
        except Exception:continue
        for r in rows:totals[r["stage"]]=totals.get(r["stage"],0)+1;rated+=r["score"];hot+=r["score"]>=65
    count=sum(totals.values())
    return {"stages":[{"key":s,"label":STAGE_LABELS[s],"count":totals[s]} for s in STAGES],"hot":hot,"average_score":round(rated/count) if count else 0}
def events(base,key,limit=50):
    with _db() as con:rows=con.execute("SELECT event_type,detail,created_at FROM lead_events WHERE base_name=? AND lead_key=? ORDER BY id DESC LIMIT ?",(base,key,max(1,min(200,int(limit))))).fetchall()
    return [dict(r) for r in rows]


def delete_base(base_name):
    with _db() as con:
        con.execute("DELETE FROM lead_state WHERE base_name=?",(base_name,))
        con.execute("DELETE FROM lead_events WHERE base_name=?",(base_name,))
        con.commit()

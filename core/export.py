"""Импорт и экспорт Excel-баз Neo."""
import re
from datetime import datetime
from pathlib import Path
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
COLUMNS=[("name","Название"),("category","Рубрика"),("city","Город"),("address","Адрес"),("phones","Телефоны"),("site","Сайт"),("vk","VK"),("tg","Telegram"),("wa","WhatsApp"),("email","Email"),("rating","Рейтинг"),("reviews","Отзывы"),("url","Источник"),("source","Платформа"),("instagram","Instagram"),("external","Внешние ссылки"),("description","Описание")]
HEADERS={"название":"name","название компании":"name","компания":"name","name":"name","company":"name","рубрика":"category","категория":"category","город":"city","city":"city","адрес":"address","address":"address","телефоны":"phones","телефон":"phones","phone":"phones","phones":"phones","сайт":"site","website":"site","site":"site","vk":"vk","вконтакте":"vk","telegram":"tg","телеграм":"tg","whatsapp":"wa","email":"email","почта":"email","рейтинг":"rating","rating":"rating","источник":"url","url":"url","платформа":"source","source":"source","instagram":"instagram","внешние ссылки":"external","описание":"description"}
def _cell(v):
    value="\n".join(str(x) for x in v) if isinstance(v,(list,tuple)) else (v if v is not None else "")
    if isinstance(value,str) and value.startswith("="): value="'"+value
    return value
def safe_name(s): return re.sub(r"[^\w\-]+","_",s,flags=re.U).strip("_")[:60] or "base"
def save_xlsx(records,directory:Path,title="neo"):
    directory.mkdir(parents=True,exist_ok=True); wb=Workbook(); ws=wb.active; ws.title="Neo Studio"
    ws.append([h for _,h in COLUMNS])
    for c in ws[1]: c.font=Font(bold=True,color="FFFFFF"); c.fill=PatternFill("solid",fgColor="202B3A")
    for r in records: ws.append([_cell(r.get(k)) for k,_ in COLUMNS])
    widths=[32,22,18,38,24,28,26,26,26,28,10,10,40,16,30,28,45]
    for i,w in enumerate(widths,1): ws.column_dimensions[get_column_letter(i)].width=w
    for row in ws.iter_rows(min_row=2):
        for c in row: c.alignment=Alignment(wrap_text=True,vertical="top")
    ws.freeze_panes="A2"; ws.auto_filter.ref=ws.dimensions
    path=directory/f"{safe_name(title)}_{datetime.now():%Y%m%d_%H%M%S}.xlsx"; wb.save(path); return path
def list_bases(directory:Path):
    return [{"name":p.name,"size":p.stat().st_size,"modified":datetime.fromtimestamp(p.stat().st_mtime).strftime("%d.%m.%Y %H:%M")} for p in sorted(directory.glob("*.xlsx"),key=lambda x:x.stat().st_mtime,reverse=True)]
def load_base(path:Path):
    with Path(path).open("rb") as source:
        wb=load_workbook(source,read_only=True,data_only=True)
        try:
            rows=list(wb.active.iter_rows(values_only=True))
            if not rows:return []
            reverse={h:k for k,h in COLUMNS}; keys=[reverse.get(str(h)) or HEADERS.get(str(h).strip().lower()) for h in rows[0]]; out=[]
            for row in rows[1:]:
                rec={}
                for key,val in zip(keys,row):
                    if not key or val in (None,""):continue
                    if key in ("phones","vk","tg","wa","email"): rec[key]=[x.strip() for x in re.split(r"[\n,;]+",str(val)) if x.strip()]
                    else:rec[key]=val
                if rec:out.append(rec)
            return out
        finally: wb.close()
def import_table(path:Path):
    suffix=path.suffix.lower()
    if suffix==".csv":
        import csv
        for enc in ("utf-8-sig","cp1251"):
            try:
                with path.open("r",encoding=enc,newline="") as f: rows=list(csv.DictReader(f))
                break
            except UnicodeDecodeError: continue
        else: raise ValueError("Не удалось определить кодировку CSV.")
        out=[]
        for row in rows:
            rec={}
            for k,v in row.items():
                key=HEADERS.get((k or "").strip().lower())
                if key and v: rec[key]=[x.strip() for x in re.split(r"[\n,;]+",v) if x.strip()] if key in ("phones","vk","tg","wa","email") else v
            if rec.get("name"):out.append(rec)
        return out
    return load_base(path)

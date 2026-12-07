"""Генерация лёгких HTML-макетов сайтов без внешних ресурсов и AI-зависимостей."""
import html,zipfile,io
from .export import safe_name
from pathlib import Path
TPL='''<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{name}</title><style>*{{box-sizing:border-box}}body{{margin:0;background:#0d121b;color:#eff4ff;font:16px/1.6 system-ui}}header{{padding:72px 20px;text-align:center;background:radial-gradient(ellipse at top,#193650,transparent 70%)}}h1{{font-size:clamp(30px,6vw,58px);margin:0}}main{{max-width:760px;margin:auto;padding:24px}}.card{{padding:20px;margin:14px 0;border:1px solid #29384b;border-radius:16px;background:#141d2a}}a{{color:#70e1c0;margin-right:12px}}.muted{{color:#97a9be}}</style></head><body><header><p class="muted">{category} · {city}</p><h1>{name}</h1>{buttons}</header><main><div class="card"><b>Адрес</b><br>{address}</div><div class="card"><b>Контакты</b><br>{contacts}</div><div class="card"><b>О компании</b><p>Здесь можно добавить описание услуг, преимущества, кейсы и цены.</p>{rating}</div></main></body></html>'''
def _e(x):return html.escape(str(x or ""))
def render(r):
    phones=r.get("phones") or []; links=[]
    links += [f'<a href="tel:{_e(p)}">{_e(p)}</a>' for p in phones[:2]]
    for k,label in (("tg","Telegram"),("wa","WhatsApp"),("vk","ВКонтакте")):
        links += [f'<a href="{_e(u)}">{label}</a>' for u in (r.get(k) or [])[:1]]
    contact="<br>".join(_e(x) for x in phones+(r.get("email") or [])) or "—"
    rating=f'Рейтинг: {_e(r.get("rating"))}' if r.get("rating") else ""
    return TPL.format(name=_e(r.get("name")),category=_e(r.get("category")),city=_e(r.get("city")),buttons="".join(links),address=_e(r.get("address")) or "—",contacts=contact,rating=rating)
def folder(root,stem):return root/safe_name(stem)
def count(root,stem):
    f=folder(root,stem);return len(list(f.glob("*.html"))) if f.exists() else 0
def generate(records,root,stem,overwrite=False):
    out=folder(root,stem);out.mkdir(parents=True,exist_ok=True);made=skipped=0
    for i,r in enumerate(records,1):
        p=out/f"{i:04d}_{safe_name(r.get('name') or 'site')[:40]}.html"
        if p.exists() and not overwrite:skipped+=1;continue
        p.write_text(render(r),encoding="utf-8");made+=1
    return {"made":made,"skipped":skipped,"folder":str(out)}
def zip_folder(root,stem):
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w",zipfile.ZIP_DEFLATED) as z:
        for p in folder(root,stem).glob("*.html"):z.write(p,p.name)
    return buf.getvalue()

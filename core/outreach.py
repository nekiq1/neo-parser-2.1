"""Персонализация и ручная отправка с подтверждением оператора."""
import json,re,random
from urllib.parse import quote
from pathlib import Path
def load_sent(path):
    try:return json.loads(path.read_text(encoding="utf-8"))
    except (OSError,ValueError):return {}
def mark(path,base,key,done=True):
    d=load_sent(path);cur=set(d.get(base,[]));(cur.add if done else cur.discard)(key);d[base]=sorted(cur);path.write_text(json.dumps(d,ensure_ascii=False),encoding="utf-8")
def fill(template,rec):
    text=template or ""
    for key in ("name","city","category","site"):text=text.replace("{"+key+"}",str(rec.get(key) or ""))
    return re.sub(r"\{([^{}|]+\|[^{}]+)\}",lambda m:random.choice(m.group(1).split("|")).strip(),text)
def build(records,channel,template,sent):
    out=[]
    for r in records:
        for u in (r.get(channel) or [])[:1]:
            text=fill(template,r);link=u+("?text="+quote(text) if channel=="wa" else "")
            out.append({"name":r.get("name"),"link":link,"key":u,"text":text,"done":u in sent})
    return out

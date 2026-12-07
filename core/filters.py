"""Комбинируемые фильтры карточек лидов."""
from dataclasses import dataclass
@dataclass
class Filters:
    no_site: bool=False; has_site: bool=False; vk: bool=False; tg: bool=False; wa: bool=False
    messengers_mode: str="any"; has_phone: bool=False; has_email: bool=False
    min_rating: float=0.0; only_no_messengers: bool=False; source: str=""
    @classmethod
    def from_dict(cls,d):
        d=d or {}; f=cls()
        for k in ("no_site","has_site","vk","tg","wa","has_phone","has_email","only_no_messengers"):
            setattr(f,k,bool(d.get(k)))
        f.messengers_mode="all" if d.get("messengers_mode")=="all" else "any"
        try: f.min_rating=float(d.get("min_rating") or 0)
        except (TypeError,ValueError): f.min_rating=0.0
        f.source=str(d.get("source") or "")
        if f.no_site and f.has_site: f.has_site=False
        return f
def match(r,f):
    if f.no_site and r.get("site"): return False
    if f.has_site and not r.get("site"): return False
    if f.has_phone and not r.get("phones"): return False
    if f.has_email and not r.get("email"): return False
    if f.min_rating and (r.get("rating") or 0)<f.min_rating: return False
    if f.only_no_messengers and any(r.get(k) for k in ("vk","tg","wa")): return False
    if f.source and (r.get("source") or "Яндекс Карты") != f.source: return False
    wanted=[k for k in ("vk","tg","wa") if getattr(f,k)]
    if wanted:
        hits=[bool(r.get(k)) for k in wanted]
        if not (all(hits) if f.messengers_mode=="all" else any(hits)): return False
    return True
def apply(records,f): return [r for r in records if match(r,f)]
def counters(records):
    return {"all":len(records),"no_site":sum(not r.get("site") for r in records),"vk":sum(bool(r.get("vk")) for r in records),"tg":sum(bool(r.get("tg")) for r in records),"wa":sum(bool(r.get("wa")) for r in records)}
def tab_filter(tab): return {"no_site":Filters(no_site=True),"vk":Filters(vk=True),"tg":Filters(tg=True),"wa":Filters(wa=True)}.get(tab,Filters())

import json
from pathlib import Path
from core.contacts import normalize_phone, normalize_site, extract_from_text
from core.filters import Filters, apply
from core.outreach import fill, build
from core import export, lead_crm, mockups
from core.deep import _public_url

def test_contacts_and_classification():
    assert normalize_phone("8 (999) 000-00-01") == "+79990000001"
    assert normalize_site("https://vk.com/company") == ""
    assert normalize_site("https://example.ru") == "https://example.ru"
    got=extract_from_text("Напишите на hello@example.ru, Telegram https://t.me/neo_demo и WhatsApp https://wa.me/79990000000")
    assert got["email"] == ["hello@example.ru"]
    assert got["tg"] == ["https://t.me/neo_demo"]
    assert got["wa"] == ["https://wa.me/79990000000"]

def test_filters():
    rows=[{"name":"A","site":"","phones":["+79990000001"],"tg":["https://t.me/a"]},{"name":"B","site":"https://b.ru","phones":[]}]
    assert len(apply(rows,Filters(no_site=True)))==1
    assert len(apply(rows,Filters(tg=True)))==1
    assert len(apply(rows,Filters(has_phone=True)))==1

def test_spintax():
    value=fill("{Здравствуйте|Добрый день}, {name} из {city}",{"name":"Компания X","city":"Казань"})
    assert value in ("Здравствуйте, Компания X из Казань","Добрый день, Компания X из Казань")
    items=build([{"name":"A","tg":["https://t.me/a"]}],"tg","Привет, {name}",set())
    assert items[0]["text"]=="Привет, A"

def test_excel_and_crm(tmp_path,monkeypatch):
    rows=[{"name":"A","city":"Казань","phones":["+79990000001"],"site":"","tg":["https://t.me/a"],"rating":4.8,"reviews":30}]
    file=export.save_xlsx(rows,tmp_path,"base")
    loaded=export.load_base(file)
    assert loaded[0]["name"]=="A" and loaded[0]["phones"]==["+79990000001"]
    monkeypatch.setattr(lead_crm,"CRM_DB",tmp_path/"crm.sqlite3")
    enriched=lead_crm.enrich_records(file.name,loaded)[0]
    assert enriched["score"]==90
    state=lead_crm.update_state(file.name,enriched["lead_key"],"contacted","Перезвонить")
    assert state["stage"]=="contacted"
    enriched2=lead_crm.enrich_records(file.name,loaded)[0]
    assert enriched2["note"]=="Перезвонить" and enriched2["stage"]=="contacted"


def test_csv_import_and_mockups(tmp_path):
    csv_path=tmp_path/"leads.csv"
    csv_path.write_text("Название,Город,Телефоны,Telegram\nКомпания Z,Казань,+79990000002,https://t.me/company_z\n",encoding="utf-8-sig")
    rows=export.import_table(csv_path)
    assert len(rows)==1 and rows[0]["name"]=="Компания Z"
    assert rows[0]["tg"]==["https://t.me/company_z"]
    result=mockups.generate(rows,tmp_path/"websites","import_test")
    assert result["made"]==1
    archive=mockups.zip_folder(tmp_path/"websites","import_test")
    assert archive[:2]==b"PK"


def test_private_networks_are_not_crawled():
    assert _public_url("http://127.0.0.1:5057") is False
    assert _public_url("http://localhost/admin") is False
    assert _public_url("file:///etc/passwd") is False

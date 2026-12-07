"""Подключение DeepSeek / Gemini через пользовательские API-ключи."""
import requests
GEMINI_API_BASE="https://generativelanguage.googleapis.com/v1beta"
def ask(settings,prompt):
    prov=settings.get("ai_provider","DeepSeek")
    if prov=="Gemini":
        key=(settings.get("gemini_api_key") or "").strip();model=(settings.get("gemini_model") or "gemini-3.8-flash").strip()
        if not key:raise ValueError("Не задан ключ Gemini в Настройках.")
        r=requests.post(f"{GEMINI_API_BASE}/models/{model}:generateContent",headers={"x-goog-api-key":key},json={"contents":[{"role":"user","parts":[{"text":prompt}]}],"generationConfig":{"maxOutputTokens":2048}},timeout=60)
        if not r.ok:raise RuntimeError(f"Gemini API HTTP {r.status_code}.")
        payload=r.json();parts=(payload.get("candidates") or [{}])[0].get("content",{}).get("parts",[])
        text="".join(p.get("text","") for p in parts if isinstance(p,dict)).strip()
        if not text:raise RuntimeError("Gemini вернул пустой ответ.")
        return text
    key=settings.get("deepseek_api_key");model=settings.get("deepseek_model","deepseek-chat")
    if not key:raise ValueError("Не задан ключ DeepSeek в Настройках.")
    r=requests.post("https://api.deepseek.com/chat/completions",headers={"Authorization":f"Bearer {key}"},json={"model":model,"messages":[{"role":"user","content":prompt}]},timeout=60);r.raise_for_status()
    try:return r.json()["choices"][0]["message"]["content"]
    except (KeyError,IndexError,TypeError,ValueError):raise RuntimeError("DeepSeek вернул ответ в неожиданном формате.") from None

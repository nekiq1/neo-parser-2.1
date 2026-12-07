"""Пути и безопасное локальное хранение настроек Neo Studio."""
import json, os, sys
from pathlib import Path

APP_NAME = "Neo Studio"
VERSION = "2.2.1"
FROZEN = getattr(sys, "frozen", False)

def app_dir() -> Path:
    if not FROZEN:
        return Path(__file__).resolve().parent.parent
    if sys.platform == "darwin":
        # A macOS .app bundle may be read-only (especially from /Applications).
        # Keep databases, settings, browser downloads and sessions in user space.
        return Path.home() / "Library" / "Application Support" / APP_NAME
    return Path(sys.executable).resolve().parent

ROOT = app_dir()
RES = Path(getattr(sys, "_MEIPASS", ROOT)) if FROZEN else ROOT
DB_DIR, SITES_DIR, LOG_DIR = ROOT / "databases", ROOT / "websites", ROOT / "logs"
SESSION_DIR = ROOT / "sessions"
ASSETS, STATIC = RES / "assets", RES / "static"
SETTINGS_FILE, SENT_FILE, LOG_FILE = ROOT / "settings.json", ROOT / "sent.json", LOG_DIR / "neo.log"
DEFAULTS = {
    "headless": False, "max_results": 0, "parallel_workers": 2,
    "deep_contact_search": True, "geo_grid_search": False, "no_site_only": False,
    "delay_min": 1.0, "delay_max": 2.5,
    "ai_provider": "DeepSeek", "deepseek_api_key": "", "deepseek_model": "deepseek-chat",
    "gemini_api_key": "", "gemini_model": "gemini-3.8-flash",
    "telegram_api_id": 0, "telegram_api_hash": "",
    "outreach_template": "Здравствуйте! Увидел(а) компанию «{name}» в {city}. Подскажите, актуально ли обсудить улучшение вашего сайта?",
}
LIMITS = {"parallel_workers": (1, 4), "max_results": (0, 100000), "delay_min": (0.5, 120.0), "delay_max": (0.5, 180.0)}
SECRET_KEYS = ("deepseek_api_key", "gemini_api_key", "telegram_api_hash")

def load_settings() -> dict:
    s = dict(DEFAULTS)
    try:
        raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        if isinstance(raw, dict): s.update(raw)
    except (OSError, ValueError):
        pass
    return s

def public_settings() -> dict:
    s = load_settings()
    for key in SECRET_KEYS:
        s[key + "_set"] = bool(s.get(key))
        s[key] = ""
    return s

def save_settings(new: dict) -> dict:
    s = load_settings()
    for k, default in DEFAULTS.items():
        if k not in new: continue
        v = new[k]
        if k in SECRET_KEYS and not v: continue
        try:
            if isinstance(default, bool): v = bool(v)
            elif isinstance(default, int): v = int(v)
            elif isinstance(default, float): v = float(v)
            else: v = str(v)[:4000]
        except (TypeError, ValueError):
            continue
        if k in LIMITS:
            lo, hi = LIMITS[k]; v = max(lo, min(hi, v))
        s[k] = v
    if s.get("delay_max", 2.5) < s.get("delay_min", 1.0):
        s["delay_max"] = s["delay_min"]
    tmp = SETTINGS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, SETTINGS_FILE)
    return s

def ensure_dirs():
    for d in (DB_DIR, SITES_DIR, LOG_DIR, SESSION_DIR, ROOT / "browsers"):
        d.mkdir(parents=True, exist_ok=True)

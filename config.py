"""Sozlamalar. Token faqat config.env faylidan (yoki muhit o'zgaruvchisidan) o'qiladi."""
import os
import re
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def _load_env_file():
    path = BASE_DIR / "config.env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_env_file()

# Railway'da Volume ulansa: DB_PATH=/data/bis_english.db deb Variables'ga yozing
DB_PATH = Path(os.environ.get("DB_PATH") or (BASE_DIR / "data" / "bis_english.db"))

BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
TEACHER_IDS = {
    int(x) for x in re.split(r"[,\s]+", os.environ.get("TEACHER_IDS", "")) if x.isdigit()
}

TOPIC_KEYS = {
    "announcements": "📢 Announcements",
    "general": "💬 General Discussion",
    "speaking": "🎤 Speaking",
    "reading": "📖 Reading",
    "listening": "🎧 Listening",
    "writing": "✍️ Writing",
}


def check_config():
    errors = []
    if not BOT_TOKEN or "YOZING" in BOT_TOKEN.upper() or ":" not in BOT_TOKEN:
        errors.append("config.env faylida BOT_TOKEN to'g'ri yozilmagan.")
    if not TEACHER_IDS:
        errors.append("config.env faylida TEACHER_IDS (o'qituvchi Telegram ID raqamlari) yozilmagan.")
    return errors

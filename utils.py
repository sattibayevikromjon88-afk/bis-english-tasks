"""Yordamchi funksiyalar: parol xeshlash, tekshiruvlar, matn bo'lish."""
import hashlib
import hmac
import html
import os
import re
from datetime import datetime

ITERATIONS = 120_000

esc = html.escape


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


# ---------- Parol ----------
def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ITERATIONS)
    return f"pbkdf2${ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, iters, salt, digest = stored.split("$")
        calc = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt), int(iters)
        )
        return hmac.compare_digest(calc.hex(), digest)
    except Exception:
        return False


# ---------- Tekshiruvlar ----------
LOGIN_RE = re.compile(r"^[a-z0-9_]{4,20}$")
NAME_RE = re.compile(r"^[^\W\d_][\w'ʻʼ’` .\-]{2,59}$", re.UNICODE)


def valid_login(text: str) -> bool:
    return bool(LOGIN_RE.match(text))


def valid_name(text: str) -> bool:
    return bool(NAME_RE.match(text))


def valid_password(text: str) -> bool:
    return 6 <= len(text) <= 32 and not any(c.isspace() for c in text)


def parse_score(text: str):
    """0 dan 9 gacha, 0.5 qadam bilan. Noto'g'ri bo'lsa None."""
    try:
        value = float(text.strip().replace(",", "."))
    except ValueError:
        return None
    if value < 0 or value > 9 or (value * 2) != int(value * 2):
        return None
    return value


def parse_questions(text: str):
    """Qator formati: savol | A | B | C | D | to'g'ri harf"""
    questions, errors = [], []
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    for n, line in enumerate(lines, 1):
        parts = [p.strip() for p in line.split("|")]
        if len(parts) != 6:
            errors.append(f"{n}-qator: 6 ta bo'lak bo'lishi kerak (savol | A | B | C | D | harf).")
            continue
        answer = parts[5].upper()
        if answer not in ("A", "B", "C", "D"):
            errors.append(f"{n}-qator: to'g'ri javob A, B, C yoki D bo'lishi kerak.")
            continue
        if not all(parts[:5]):
            errors.append(f"{n}-qator: bo'sh bo'lak bor.")
            continue
        questions.append({"q": parts[0], "o": parts[1:5], "a": "ABCD".index(answer)})
    if not questions and not errors:
        errors.append("Birorta ham savol topilmadi.")
    return questions, errors


def split_text(text: str, limit: int = 3800):
    parts = []
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = text.rfind(" ", 0, limit)
        if cut < limit // 2:
            cut = limit
        parts.append(text[:cut])
        text = text[cut:].lstrip()
    if text:
        parts.append(text)
    return parts


def fmt_score(score, max_score):
    return f"{score:g}/{max_score:g}"

"""Tugmalar va menyular."""
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton

# ----- O'quvchi menyusi -----
BTN_SPEAKING = "🎤 Speaking"
BTN_READING = "📖 Reading"
BTN_LISTENING = "🎧 Listening"
BTN_WRITING = "✍️ Writing"
BTN_RESULTS = "📊 My Results"
BTN_PROFILE = "👤 My Profile"

SECTIONS = {
    BTN_SPEAKING: "speaking",
    BTN_READING: "reading",
    BTN_LISTENING: "listening",
    BTN_WRITING: "writing",
}
ICONS = {"speaking": "🎤", "reading": "📖", "listening": "🎧", "writing": "✍️"}
TYPE_NAMES = {"speaking": "Speaking", "reading": "Reading", "listening": "Listening", "writing": "Writing"}

# ----- O'qituvchi menyusi -----
T_STUDENTS = "👥 O'quvchilar"
T_PENDING = "🆕 Yangi arizalar"
T_ADD = "➕ O'quvchi qo'shish"
T_TASK = "📝 Topshiriq yaratish"
T_CHECK = "📥 Tekshirish"
T_STATS = "📈 Statistika"
T_GROUPS = "🗂 Guruhlar"
T_ANN = "📢 E'lon"
T_SETUP = "⚙️ Guruh sozlash"
T_RESULTS = "📊 Natijalar"

CANCEL_TEXT = "❌ Bekor qilish"


def _reply(rows):
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=t) for t in row] for row in rows], resize_keyboard=True)


def student_menu():
    return _reply([[BTN_SPEAKING, BTN_READING], [BTN_LISTENING, BTN_WRITING],
                   [BTN_RESULTS, BTN_PROFILE]])


def teacher_menu():
    return _reply([[T_STUDENTS, T_PENDING], [T_ADD, T_TASK], [T_CHECK, T_STATS],
                   [T_RESULTS, T_GROUPS], [T_ANN, T_SETUP]])


def ik(*rows):
    """ik([("Matn","data"),...], [...]) -> InlineKeyboardMarkup"""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t, callback_data=d) for t, d in row] for row in rows])


def url_kb(rows):
    """[[("Matn", "https://...")]] -> havola tugmalari"""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t, url=u) for t, u in row] for row in rows])


def groups_kb(groups, prefix):
    return ik(*[[(g["name"], f"{prefix}:{g['id']}")] for g in groups])


def approve_kb(student_id):
    return ik([("✅ Tasdiqlash", f"ap:{student_id}"), ("❌ Rad etish", f"rj:{student_id}")])


def start_kb():
    return ik([("📝 Ro'yxatdan o'tish", "reg_start")], [("🔑 Kirish (login/parol bor)", "login_start")])

"""Umumiy: /start, bekor qilish, ro'yxatdan o'tish, kirish."""
import time

from aiogram import Router, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message, ReplyKeyboardRemove

import config
import database as db
import keyboards as kb
from notify import notify_teachers
from utils import esc, valid_login, valid_name, valid_password

router = Router()
router.message.filter(F.chat.type == "private")

fallback_router = Router()
fallback_router.message.filter(F.chat.type == "private")

WELCOME = "👋 <b>Welcome to Bis English Tasks!</b>\nIELTS tayyorgarlik tizimiga xush kelibsiz."

# Kirishda noto'g'ri parol urinishlari: {telegram_id: [soni, birinchi_vaqt]}
_failed = {}


class Reg(StatesGroup):
    name = State()
    login = State()
    password = State()
    group = State()


class Login(StatesGroup):
    login = State()
    password = State()


def _blocked(uid):
    rec = _failed.get(uid)
    if not rec:
        return False
    if time.time() - rec[1] > 600:
        _failed.pop(uid, None)
        return False
    return rec[0] >= 5


def _fail(uid):
    rec = _failed.get(uid)
    if not rec or time.time() - rec[1] > 600:
        _failed[uid] = [1, time.time()]
    else:
        rec[0] += 1


async def show_home(m: Message):
    uid = m.from_user.id
    if uid in config.TEACHER_IDS:
        db.upsert_teacher(uid, m.from_user.full_name)
        await m.answer("👨‍🏫 <b>O'qituvchi paneli</b>\nKerakli bo'limni tanlang:", reply_markup=kb.teacher_menu())
        return
    s = db.get_student_by_tg(uid)
    if s and s["status"] == "approved":
        await m.answer(f"{WELCOME}\n\nSalom, <b>{esc(s['full_name'])}</b>! Bo'limni tanlang 👇",
                       reply_markup=kb.student_menu())
    elif s and s["status"] == "pending":
        await m.answer("⏳ Arizangiz o'qituvchi tomonidan ko'rib chiqilmoqda. Tasdiqlangach xabar beramiz.",
                       reply_markup=ReplyKeyboardRemove())
    else:
        await m.answer(f"{WELCOME}\n\nBoshlash uchun tanlang:", reply_markup=ReplyKeyboardRemove())
        await m.answer("👇", reply_markup=kb.start_kb())


@router.message(Command("start"))
async def cmd_start(m: Message, state: FSMContext):
    await state.clear()
    await show_home(m)


@router.message(Command("cancel"))
@router.message(F.text == kb.CANCEL_TEXT)
async def cmd_cancel(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("Bekor qilindi.")
    await show_home(m)


# ---------------- Ro'yxatdan o'tish ----------------
@router.callback_query(F.data == "reg_start")
async def reg_start(cb: CallbackQuery, state: FSMContext):
    if cb.from_user.id in config.TEACHER_IDS:
        await cb.answer("Siz o'qituvchisiz.", show_alert=True)
        return
    s = db.get_student_by_tg(cb.from_user.id)
    if s and s["status"] in ("approved", "pending"):
        await cb.answer("Siz allaqachon ro'yxatdan o'tgansiz.", show_alert=True)
        return
    await cb.answer()
    await state.set_state(Reg.name)
    await cb.message.answer("1️⃣ To'liq ismingizni yozing (masalan: <i>Ali Valiyev</i>).\nBekor qilish: /cancel")


@router.message(Reg.name, F.text)
async def reg_name(m: Message, state: FSMContext):
    name = " ".join(m.text.split())
    if not valid_name(name):
        await m.answer("❗ Ism 3–60 belgi bo'lishi va harfdan boshlanishi kerak. Qayta yozing:")
        return
    await state.update_data(name=name)
    await state.set_state(Reg.login)
    await m.answer("2️⃣ O'zingiz uchun <b>login</b> o'ylab toping.\n"
                   "Faqat kichik lotin harflari, raqam va _ (4–20 belgi). Masalan: <code>ali_2024</code>")


@router.message(Reg.login, F.text)
async def reg_login(m: Message, state: FSMContext):
    login = m.text.strip().lower()
    if not valid_login(login):
        await m.answer("❗ Login noto'g'ri. Faqat a-z, 0-9 va _ , 4–20 belgi. Qayta yozing:")
        return
    if db.get_student_by_login(login):
        await m.answer("❗ Bu login band. Boshqasini yozing:")
        return
    await state.update_data(login=login)
    await state.set_state(Reg.password)
    await m.answer("3️⃣ <b>Parol</b> yozing (6–32 belgi, bo'sh joysiz).\n"
                   "🔒 Xabaringiz xavfsizlik uchun darhol o'chiriladi.")


@router.message(Reg.password, F.text)
async def reg_password(m: Message, state: FSMContext):
    password = m.text
    try:
        await m.delete()
    except Exception:
        pass
    if not valid_password(password):
        await m.answer("❗ Parol 6–32 belgi bo'lishi va bo'sh joy bo'lmasligi kerak. Qayta yozing:")
        return
    await state.update_data(password=password)
    groups = db.list_groups()
    await state.set_state(Reg.group)
    await m.answer("4️⃣ Guruhingizni tanlang:", reply_markup=kb.groups_kb(groups, "rg"))


@router.callback_query(Reg.group, F.data.startswith("rg:"))
async def reg_group(cb: CallbackQuery, state: FSMContext):
    group = db.get_group(int(cb.data.split(":")[1]))
    if not group:
        await cb.answer("Guruh topilmadi", show_alert=True)
        return
    data = await state.get_data()
    try:
        sid = db.create_student(data["name"], data["login"], data["password"], group["id"],
                               telegram_id=cb.from_user.id, status="pending")
    except ValueError as e:
        await state.clear()
        await cb.message.answer(f"❗ {e}. /start orqali qaytadan urinib ko'ring.")
        await cb.answer()
        return
    await state.clear()
    await cb.answer()
    await cb.message.edit_text(
        "✅ Ariza yuborildi!\nO'qituvchi tasdiqlagach sizga xabar beramiz. Iltimos, kuting ⏳")
    await notify_teachers(
        cb.bot,
        f"🆕 <b>Yangi ariza</b>\n👤 {esc(data['name'])}\n🔑 Login: <code>{esc(data['login'])}</code>\n"
        f"👥 Guruh: {esc(group['name'])}",
        kb.approve_kb(sid))


# ---------------- Kirish (o'qituvchi yaratgan akkaunt uchun) ----------------
@router.callback_query(F.data == "login_start")
async def login_start(cb: CallbackQuery, state: FSMContext):
    if cb.from_user.id in config.TEACHER_IDS:
        await cb.answer("Siz o'qituvchisiz.", show_alert=True)
        return
    await cb.answer()
    await state.set_state(Login.login)
    await cb.message.answer("🔑 Loginingizni yozing:\nBekor qilish: /cancel")


@router.message(Login.login, F.text)
async def login_login(m: Message, state: FSMContext):
    await state.update_data(login=m.text.strip().lower())
    await state.set_state(Login.password)
    await m.answer("Parolingizni yozing (xabar o'chiriladi):")


@router.message(Login.password, F.text)
async def login_password(m: Message, state: FSMContext):
    uid = m.from_user.id
    password = m.text
    try:
        await m.delete()
    except Exception:
        pass
    if _blocked(uid):
        await state.clear()
        await m.answer("⛔ Juda ko'p noto'g'ri urinish. 10 daqiqadan keyin qayta urinib ko'ring.")
        return
    data = await state.get_data()
    s = db.authenticate(data.get("login", ""), password)
    if not s:
        _fail(uid)
        await state.clear()
        await m.answer("❌ Login yoki parol noto'g'ri. /start ni bosib qayta urinib ko'ring.")
        return
    await state.clear()
    if s["status"] != "approved":
        await m.answer("⏳ Akkauntingiz hali tasdiqlanmagan yoki o'chirilgan. O'qituvchiga murojaat qiling.")
        return
    if s["telegram_id"] and s["telegram_id"] != uid:
        await m.answer("⛔ Bu akkaunt boshqa Telegram'ga bog'langan. O'qituvchiga murojaat qiling.")
        return
    if not db.bind_telegram(s["id"], uid):
        await m.answer("❗ Sizning Telegram'ingiz boshqa akkauntga bog'langan.")
        return
    _failed.pop(uid, None)
    await m.answer(f"✅ Xush kelibsiz, <b>{esc(s['full_name'])}</b>!", reply_markup=kb.student_menu())


# ---------------- Boshqa hamma xabarlar ----------------
@fallback_router.message()
async def fallback(m: Message):
    await m.answer("Menyuni ochish uchun /start ni bosing.")

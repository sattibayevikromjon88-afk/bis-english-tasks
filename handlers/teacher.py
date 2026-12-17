"""O'qituvchi paneli. Faqat config.env dagi TEACHER_IDS ruxsat oladi."""
import json
import re

from aiogram import Router, F
from aiogram.filters import BaseFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

import config
import database as db
import keyboards as kb
from notify import notify_teachers, safe_send, post_to_topic, answer_long
from utils import esc, valid_login, valid_name, valid_password, parse_questions, parse_score, fmt_score

router = Router()


class IsTeacher(BaseFilter):
    async def __call__(self, event) -> bool:
        return event.from_user.id in config.TEACHER_IDS


router.message.filter(F.chat.type == "private", IsTeacher())
router.callback_query.filter(IsTeacher())


class AddStudent(StatesGroup):
    name = State()
    login = State()
    password = State()
    group = State()


class AddGroup(StatesGroup):
    name = State()


class NewTask(StatesGroup):
    media = State()
    wtask = State()
    image = State()
    title = State()
    content = State()
    audio = State()
    questions = State()
    group = State()
    logins = State()


class Grade(StatesGroup):
    score = State()
    comment = State()


class Announce(StatesGroup):
    text = State()


DONE_KB = kb.ik([("✅ Tayyor", "nt_done")])


# ================================================================== O'quvchilar
@router.message(F.text == kb.T_STUDENTS)
async def students_list(m: Message, state: FSMContext):
    await state.clear()
    rows = db.list_students("approved")
    if not rows:
        await m.answer("Hozircha tasdiqlangan o'quvchi yo'q.")
        return
    buttons = [[(f"{s['full_name']} · {s['group_name'] or '—'}", f"st:{s['id']}")] for s in rows]
    await m.answer(f"👥 <b>O'quvchilar</b> ({len(rows)} ta):", reply_markup=kb.ik(*buttons))


@router.callback_query(F.data.startswith("st:"))
async def student_detail(cb: CallbackQuery):
    s = db.get_student(int(cb.data.split(":")[1]))
    if not s:
        await cb.answer("Topilmadi", show_alert=True)
        return
    await cb.answer()
    summary = db.student_summary(s["id"])
    avg = f"{summary['avg']:.0f}%" if summary["avg"] is not None else "—"
    lines = []
    for r in db.student_results(s["id"], 10):
        score = fmt_score(r["score"], r["max_score"]) if r["score"] is not None else "tekshirilmagan"
        lines.append(f"{kb.ICONS[r['type']]} {esc(r['title'][:30])} — {score}")
    text = (f"👤 <b>{esc(s['full_name'])}</b>\nLogin: <code>{esc(s['login'])}</code>\n"
            f"Guruh: {esc(s['group_name'] or '—')}\nTelegram: {'ulangan' if s['telegram_id'] else 'ulanmagan'}\n"
            f"Sana: {s['registered_at']}\n\n📈 Topshirilgan: {summary['count']} · O'rtacha: {avg}\n\n"
            + ("\n".join(lines) if lines else "Natijalar yo'q"))
    await cb.message.answer(text, reply_markup=kb.ik(
        [("🔓 Telegramni uzish", f"unb:{s['id']}"), ("🗑 O'chirish", f"del:{s['id']}")]))


@router.callback_query(F.data.startswith("unb:"))
async def unbind(cb: CallbackQuery):
    db.unbind_telegram(int(cb.data.split(":")[1]))
    await cb.answer("Telegram uzildi. O'quvchi login/parol bilan qayta kiradi.", show_alert=True)


@router.callback_query(F.data.startswith("del:"))
async def delete_ask(cb: CallbackQuery):
    sid = cb.data.split(":")[1]
    await cb.answer()
    await cb.message.answer("❓ Rostdan ham o'chirasizmi? O'quvchi botdan chiqariladi (natijalari saqlanadi).",
                            reply_markup=kb.ik([("✅ Ha, o'chirish", f"dely:{sid}"), ("↩️ Yo'q", "noop")]))


@router.callback_query(F.data == "noop")
async def noop(cb: CallbackQuery):
    await cb.answer("Bekor qilindi")


@router.callback_query(F.data.startswith("dely:"))
async def delete_do(cb: CallbackQuery):
    s = db.get_student(int(cb.data.split(":")[1]))
    if not s:
        await cb.answer("Topilmadi", show_alert=True)
        return
    tg = s["telegram_id"]
    db.set_student_status(s["id"], "removed")
    await cb.answer("O'chirildi")
    await cb.message.edit_text(f"🗑 {esc(s['full_name'])} o'chirildi.")
    if tg:
        await safe_send(cb.bot, tg, "Sizning akkauntingiz o'qituvchi tomonidan o'chirildi.")


# ================================================================== Arizalar
@router.message(F.text == kb.T_PENDING)
async def pending_list(m: Message, state: FSMContext):
    await state.clear()
    rows = db.list_students("pending")
    if not rows:
        await m.answer("🆕 Yangi arizalar yo'q.")
        return
    for s in rows:
        await m.answer(f"🆕 <b>{esc(s['full_name'])}</b>\nLogin: <code>{esc(s['login'])}</code>\n"
                       f"Guruh: {esc(s['group_name'] or '—')}\nSana: {s['registered_at']}",
                       reply_markup=kb.approve_kb(s["id"]))


@router.callback_query(F.data.startswith("ap:") | F.data.startswith("rj:"))
async def decide(cb: CallbackQuery):
    action, sid = cb.data.split(":")
    s = db.get_student(int(sid))
    if not s or s["status"] != "pending":
        await cb.answer("Bu ariza allaqachon ko'rib chiqilgan.", show_alert=True)
        return
    if action == "ap":
        db.set_student_status(s["id"], "approved")
        await cb.answer("Tasdiqlandi")
        await cb.message.edit_text(f"✅ {esc(s['full_name'])} tasdiqlandi.")
        if s["telegram_id"]:
            await safe_send(cb.bot, s["telegram_id"],
                            "🎉 Arizangiz tasdiqlandi!\n<b>Welcome to Bis English Tasks!</b> Bo'limni tanlang 👇",
                            kb.student_menu())
    else:
        tg = s["telegram_id"]
        db.set_student_status(s["id"], "rejected")
        await cb.answer("Rad etildi")
        await cb.message.edit_text(f"❌ {esc(s['full_name'])} arizasi rad etildi.")
        if tg:
            await safe_send(cb.bot, tg, "❌ Afsuski, arizangiz rad etildi. O'qituvchiga murojaat qiling.")


# ================================================================== O'quvchi qo'shish
@router.message(F.text == kb.T_ADD)
async def add_student_start(m: Message, state: FSMContext):
    await state.clear()
    await state.set_state(AddStudent.name)
    await m.answer("➕ Yangi o'quvchining <b>to'liq ismini</b> yozing:\nBekor qilish: /cancel")


@router.message(AddStudent.name, F.text)
async def add_name(m: Message, state: FSMContext):
    name = " ".join(m.text.split())
    if not valid_name(name):
        await m.answer("❗ Ism noto'g'ri. Qayta yozing:")
        return
    await state.update_data(name=name)
    await state.set_state(AddStudent.login)
    await m.answer("Login yozing (a-z, 0-9, _ ; 4–20 belgi):")


@router.message(AddStudent.login, F.text)
async def add_login(m: Message, state: FSMContext):
    login = m.text.strip().lower()
    if not valid_login(login):
        await m.answer("❗ Login noto'g'ri. Qayta yozing:")
        return
    if db.get_student_by_login(login):
        await m.answer("❗ Bu login band. Boshqasini yozing:")
        return
    await state.update_data(login=login)
    await state.set_state(AddStudent.password)
    await m.answer("Parol yozing (6–32 belgi, bo'sh joysiz). Xabar o'chiriladi:")


@router.message(AddStudent.password, F.text)
async def add_password(m: Message, state: FSMContext):
    password = m.text
    try:
        await m.delete()
    except Exception:
        pass
    if not valid_password(password):
        await m.answer("❗ Parol noto'g'ri (6–32 belgi, bo'sh joysiz). Qayta yozing:")
        return
    await state.update_data(password=password)
    await state.set_state(AddStudent.group)
    await m.answer("Guruhni tanlang:", reply_markup=kb.groups_kb(db.list_groups(), "ag"))


@router.callback_query(AddStudent.group, F.data.startswith("ag:"))
async def add_group_chosen(cb: CallbackQuery, state: FSMContext):
    group = db.get_group(int(cb.data.split(":")[1]))
    data = await state.get_data()
    if not group:
        await cb.answer("Guruh topilmadi", show_alert=True)
        return
    try:
        db.create_student(data["name"], data["login"], data["password"], group["id"], status="approved")
    except ValueError as e:
        await state.clear()
        await cb.message.answer(f"❗ {e}")
        await cb.answer()
        return
    await state.clear()
    await cb.answer()
    await cb.message.edit_text(
        f"✅ <b>{esc(data['name'])}</b> qo'shildi.\n\nO'quvchiga ayting:\n"
        f"Login: <code>{esc(data['login'])}</code>\nParol: o'zingiz bergan parol\n"
        "U botda <b>/start → Kirish</b> tugmasini bosib kiradi.")


# ================================================================== Guruhlar
@router.message(F.text == kb.T_GROUPS)
async def groups_menu(m: Message, state: FSMContext):
    await state.clear()
    rows = db.list_groups()
    names = "\n".join(f"• {esc(g['name'])}" for g in rows)
    await m.answer(f"🗂 <b>Guruhlar:</b>\n{names}", reply_markup=kb.ik([("➕ Guruh qo'shish", "grp_add")]))


@router.callback_query(F.data == "grp_add")
async def group_add_start(cb: CallbackQuery, state: FSMContext):
    await cb.answer()
    await state.set_state(AddGroup.name)
    await cb.message.answer("Yangi guruh nomini yozing (masalan: <i>IELTS 6.5 – kechki</i>):")


@router.message(AddGroup.name, F.text)
async def group_add_name(m: Message, state: FSMContext):
    name = " ".join(m.text.split())
    if not 2 <= len(name) <= 40:
        await m.answer("❗ Nom 2–40 belgi bo'lsin. Qayta yozing:")
        return
    try:
        db.add_group(name)
    except ValueError as e:
        await m.answer(f"❗ {e}. Boshqa nom yozing:")
        return
    await state.clear()
    await m.answer(f"✅ Guruh qo'shildi: {esc(name)}")


# ================================================================== Topshiriq yaratish
@router.message(F.text == kb.T_TASK)
async def task_start(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("📝 Qaysi turdagi topshiriq?", reply_markup=kb.ik(
        [("🎤 Speaking", "nt:speaking"), ("📖 Reading", "nt:reading")],
        [("🎧 Listening", "nt:listening"), ("✍️ Writing", "nt:writing")]))


@router.callback_query(F.data.startswith("nt:"))
async def task_type(cb: CallbackQuery, state: FSMContext):
    t = cb.data.split(":")[1]
    await cb.answer()
    await state.clear()
    await state.update_data(type=t, content=[], questions=[])
    if t == "writing":
        await state.set_state(NewTask.wtask)
        await cb.message.answer("✍️ <b>Writing</b> — qaysi bo'lim?\nBekor qilish: /cancel", reply_markup=kb.ik(
            [("📊 Task 1 (grafik / jadval / xat)", "nt_w:1")],
            [("📝 Task 2 (esse)", "nt_w:2")]))
        return
    await state.set_state(NewTask.title)
    await cb.message.answer(f"{kb.ICONS[t]} <b>{kb.TYPE_NAMES[t]}</b>\nTopshiriq <b>nomini</b> yozing. "
                            "Masalan: <i>Part 1 – Hometown</i>\nBekor qilish: /cancel")


@router.callback_query(NewTask.wtask, F.data.startswith("nt_w:"))
async def task_writing_part(cb: CallbackQuery, state: FSMContext):
    part = cb.data.split(":")[1]
    await cb.answer()
    await state.update_data(wtask=part)
    await state.set_state(NewTask.title)
    example = "Line graph – Internet users" if part == "1" else "Printed books"
    await cb.message.edit_text(f"✍️ <b>Writing Task {part}</b>\nTopshiriq <b>qisqa nomini</b> yozing.\n"
                               f"Masalan: <i>{example}</i>\nBekor qilish: /cancel")


def _full_title(data, title):
    part = data.get("wtask")
    if data["type"] == "writing" and part and not title.lower().startswith("task"):
        return f"Task {part} – {title}"
    return title


@router.message(NewTask.title, F.text)
async def task_title(m: Message, state: FSMContext):
    title = " ".join(m.text.split())
    if len(title) < 3:
        await m.answer("❗ Nom kamida 3 belgi bo'lsin. Qayta yozing:")
        return
    data = await state.get_data()
    t = data["type"]
    if len(title) > 80:
        # Uzun matn yuborilgan: uni topshiriq matni sifatida olamiz, nomni qisqartiramiz
        short = _full_title(data, title[:60].rsplit(" ", 1)[0] + "…")
        await state.update_data(title=short, content=[m.text])
        await state.set_state(NewTask.content)
        await m.answer(f"ℹ️ Matn uzun bo'lgani uchun topshiriq matni sifatida qabul qilindi.\n"
                       f"Nomi: <b>{esc(short)}</b>\n\nYana matn qo'shishingiz yoki <b>✅ Tayyor</b> ni bosishingiz mumkin.",
                       reply_markup=DONE_KB)
        return
    await state.update_data(title=_full_title(data, title))
    await state.set_state(NewTask.content)
    prompts = {
        "speaking": "Speaking <b>savol(lar)</b>ini yozing:",
        "writing": "Writing <b>savol matnini</b> yozing:",
        "reading": "Reading <b>matnini (passage)</b> yuboring. Uzun bo'lsa bir necha xabarga bo'lib yuboring.\n"
                   "Matn PDF/HTML faylda bo'lsa, <code>-</code> yozing (faylni keyingi qadamda yuborasiz):",
        "listening": "Ko'rsatma matnini yozing (kerak bo'lmasa <code>-</code> yozing). Audio/video keyingi qadamda:",
    }
    await m.answer(prompts[t] + "\nTugatgach <b>✅ Tayyor</b> tugmasini bosing.", reply_markup=DONE_KB)


@router.message(NewTask.content, F.text)
async def task_content(m: Message, state: FSMContext):
    data = await state.get_data()
    parts = data["content"] + [m.text]
    await state.update_data(content=parts)
    await m.answer(f"📥 Qabul qilindi (jami {sum(len(p) for p in parts)} belgi). Yana yuboring yoki tugating.",
                   reply_markup=DONE_KB)


@router.callback_query(NewTask.content, F.data == "nt_done")
async def task_content_done(cb: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    if not data["content"]:
        await cb.answer("Avval matn yuboring.", show_alert=True)
        return
    await cb.answer()
    t = data["type"]
    if t in ("listening", "reading"):
        await ask_media(cb.message, state, t)
    elif t == "writing":
        await state.set_state(NewTask.image)
        need = "Task 1 uchun grafik / jadval / diagramma" if data.get("wtask") == "1" else "Kerak bo'lsa"
        await cb.message.answer(f"🖼 {need} <b>rasmini</b> yuboring.\nRasm kerak bo'lmasa tugmani bosing:",
                                reply_markup=kb.ik([("⏭ Rasmsiz davom etish", "nt_noimg")]))
    else:
        await ask_target(cb.message, state)


@router.message(NewTask.image, F.photo)
async def task_image(m: Message, state: FSMContext):
    await state.update_data(image_file_id=m.photo[-1].file_id)
    await m.answer("✅ Rasm qabul qilindi.")
    await ask_target(m, state)


@router.message(NewTask.image, F.document)
async def task_image_doc(m: Message, state: FSMContext):
    if not (m.document.mime_type or "").startswith("image/"):
        await m.answer("❗ Bu rasm emas. Rasm (JPG/PNG) yuboring yoki <b>⏭ Rasmsiz davom etish</b> ni bosing.")
        return
    await state.update_data(image_file_id=m.document.file_id, image_kind="document")
    await m.answer("✅ Rasm qabul qilindi.")
    await ask_target(m, state)


@router.callback_query(NewTask.image, F.data == "nt_noimg")
async def task_no_image(cb: CallbackQuery, state: FSMContext):
    await cb.answer()
    await ask_target(cb.message, state)


@router.message(NewTask.image)
async def task_image_wrong(m: Message):
    await m.answer("❗ Iltimos, rasm yuboring yoki <b>⏭ Rasmsiz davom etish</b> ni bosing.")


async def ask_questions(message: Message, state: FSMContext):
    await state.set_state(NewTask.questions)
    await state.update_data(questions=[])
    await message.answer(
        "❓ <b>Test savollarini</b> yuboring. Har bir savol — alohida qatorda:\n\n"
        "<code>savol | A variant | B variant | C variant | D variant | to'g'ri harf</code>\n\n"
        "Masalan:\n<code>Where does Tom live? | London | Paris | Rome | Tashkent | A</code>\n"
        "<code>What is his job? | Doctor | Teacher | Pilot | Driver | B</code>\n\n"
        "Bir necha xabar yuborishingiz mumkin. Tugatgach <b>✅ Tayyor</b> ni bosing.", reply_markup=DONE_KB)


MEDIA_DONE_KB = kb.ik([("✅ Fayllar tayyor", "nt_media_done")])
URL_RE = re.compile(r"^https?://\S+$", re.IGNORECASE)
MEDIA_NAMES = {"audio": "🎵 audio", "voice": "🎙 ovozli xabar", "video": "🎬 video", "video_note": "⏺ dumaloq video",
               "document": "📄 fayl", "photo": "🖼 rasm", "link": "🔗 havola"}


async def ask_media(message: Message, state: FSMContext, t: str):
    await state.set_state(NewTask.media)
    await state.update_data(media=[])
    if t == "listening":
        text = ("🎧 Endi <b>tinglash materialini</b> yuboring:\n"
                "• audio (mp3) yoki ovozli xabar\n• video (mp4)\n• rasm\n"
                "• havola (YouTube va h.k.), masalan <code>https://youtu.be/...</code>\n\n"
                "Bir nechta yuborishingiz mumkin. Tugatgach <b>✅ Fayllar tayyor</b> ni bosing.")
    else:
        text = ("📎 Reading uchun <b>fayl</b> yuboring (ixtiyoriy):\n"
                "• PDF yoki HTML fayl\n• rasm\n• havola, masalan <code>https://...</code>\n\n"
                "Bir nechta yuborishingiz mumkin. Fayl kerak bo'lmasa yoki tugatgach <b>✅ Fayllar tayyor</b> ni bosing.")
    await message.answer(text, reply_markup=MEDIA_DONE_KB)


async def _add_media(m: Message, state: FSMContext, item: dict):
    data = await state.get_data()
    media = data.get("media", [])
    if len(media) >= 10:
        await m.answer("❗ Ko'pi bilan 10 ta fayl/havola qo'shish mumkin. <b>✅ Fayllar tayyor</b> ni bosing.",
                       reply_markup=MEDIA_DONE_KB)
        return
    media.append(item)
    await state.update_data(media=media)
    await m.answer(f"✅ Qabul qilindi: {MEDIA_NAMES[item['kind']]} (jami {len(media)} ta).\n"
                   "Yana yuboring yoki <b>✅ Fayllar tayyor</b> ni bosing.", reply_markup=MEDIA_DONE_KB)


@router.message(NewTask.media, F.audio | F.voice | F.video | F.video_note | F.document | F.photo)
async def task_media_file(m: Message, state: FSMContext):
    data = await state.get_data()
    t = data["type"]
    name = None
    if m.audio:
        kind, fid, name = "audio", m.audio.file_id, m.audio.file_name
    elif m.voice:
        kind, fid = "voice", m.voice.file_id
    elif m.video:
        kind, fid, name = "video", m.video.file_id, m.video.file_name
    elif m.video_note:
        kind, fid = "video_note", m.video_note.file_id
    elif m.photo:
        kind, fid = "photo", m.photo[-1].file_id
    else:
        kind, fid, name = "document", m.document.file_id, m.document.file_name
        mime = (m.document.mime_type or "").lower()
        fname = (name or "").lower()
        if t == "reading" and not (mime in ("application/pdf", "text/html") or mime.startswith("image/")
                                   or fname.endswith((".pdf", ".html", ".htm", ".docx", ".doc", ".txt"))):
            await m.answer("❗ Reading uchun PDF, HTML, Word, TXT fayl yoki rasm yuboring.")
            return
        if t == "listening" and not (mime.startswith("audio/") or mime.startswith("video/")
                                     or fname.endswith((".mp3", ".m4a", ".wav", ".ogg", ".mp4", ".mov", ".pdf"))):
            await m.answer("❗ Listening uchun audio yoki video fayl yuboring.")
            return
    if t == "reading" and kind in ("audio", "voice", "video", "video_note"):
        await m.answer("❗ Reading uchun PDF, HTML fayl, rasm yoki havola yuboring.")
        return
    await _add_media(m, state, {"kind": kind, "file_id": fid, "name": name})


@router.message(NewTask.media, F.text)
async def task_media_link(m: Message, state: FSMContext):
    url = m.text.strip()
    if not URL_RE.match(url) or len(url) > 1000:
        await m.answer("❗ Havola <code>https://</code> bilan boshlanishi kerak. Yoki fayl yuboring.",
                       reply_markup=MEDIA_DONE_KB)
        return
    await _add_media(m, state, {"kind": "link", "url": url})


@router.message(NewTask.media)
async def task_media_wrong(m: Message):
    await m.answer("❗ Bu turdagi xabar qabul qilinmaydi. Fayl, audio, video yoki havola yuboring.",
                   reply_markup=MEDIA_DONE_KB)


@router.callback_query(NewTask.media, F.data == "nt_media_done")
async def task_media_done(cb: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    media = data.get("media", [])
    if data["type"] == "listening" and not media:
        await cb.answer("Listening uchun kamida bitta audio, video yoki havola kerak.", show_alert=True)
        return
    if data["type"] == "reading" and not media and all(p.strip() == "-" for p in data["content"]):
        await cb.answer("Reading uchun matn yoki fayl kerak. Fayl yuboring.", show_alert=True)
        return
    await cb.answer()
    await ask_target(cb.message, state)


@router.message(NewTask.questions, F.text)
async def task_questions(m: Message, state: FSMContext):
    data = await state.get_data()
    chunks = data["questions"] + [m.text]
    await state.update_data(questions=chunks)
    await m.answer(f"📥 Qabul qilindi ({len(chunks)} ta xabar). Yana yuboring yoki tugating.", reply_markup=DONE_KB)


@router.callback_query(NewTask.questions, F.data == "nt_done")
async def task_questions_done(cb: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    if not data["questions"]:
        await cb.answer("Avval savollarni yuboring.", show_alert=True)
        return
    questions, errors = parse_questions("\n".join(data["questions"]))
    if errors:
        await cb.answer()
        await state.update_data(questions=[])
        await cb.message.answer("❗ Xatolar topildi:\n" + "\n".join(errors[:10]) +
                                "\n\nSavollarni to'g'rilab, <b>boshidan</b> yuboring.")
        return
    await cb.answer()
    await state.update_data(parsed=questions)
    await cb.message.answer(f"✅ {len(questions)} ta savol tayyor.")
    await ask_target(cb.message, state)


async def ask_target(message: Message, state: FSMContext):
    await message.answer("👥 Topshiriq kimlarga yuborilsin?", reply_markup=kb.ik(
        [("🌐 Hammaga", "nt_t:all")], [("🗂 Guruhga", "nt_t:group")], [("👤 Tanlanganlarga", "nt_t:selected")]))


@router.callback_query(F.data.startswith("nt_t:"))
async def task_target(cb: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    if "type" not in data:
        await cb.answer("Jarayon tugagan. Qaytadan boshlang.", show_alert=True)
        return
    target = cb.data.split(":")[1]
    await cb.answer()
    if target == "all":
        await publish(cb, state, "all", None, [])
    elif target == "group":
        await state.set_state(NewTask.group)
        await cb.message.answer("Guruhni tanlang:", reply_markup=kb.groups_kb(db.list_groups(), "nt_g"))
    else:
        await state.set_state(NewTask.logins)
        await cb.message.answer("O'quvchilar <b>loginlarini</b> vergul bilan yozing:\n<code>ali_2024, vali_01</code>")


@router.callback_query(NewTask.group, F.data.startswith("nt_g:"))
async def task_group(cb: CallbackQuery, state: FSMContext):
    group = db.get_group(int(cb.data.split(":")[1]))
    if not group:
        await cb.answer("Guruh topilmadi", show_alert=True)
        return
    await cb.answer()
    await publish(cb, state, "group", group, [])


@router.message(NewTask.logins, F.text)
async def task_logins(m: Message, state: FSMContext):
    found, missing = [], []
    for login in {x.strip().lower() for x in m.text.replace("\n", ",").split(",") if x.strip()}:
        s = db.get_student_by_login(login)
        (found if s and s["status"] == "approved" else missing).append(s["id"] if s and s["status"] == "approved" else login)
    if not found:
        await m.answer("❗ Birorta ham tasdiqlangan o'quvchi topilmadi. Loginlarni qayta yozing:")
        return
    if missing:
        await m.answer("⚠️ Topilmadi: " + ", ".join(esc(x) for x in missing))
    await publish(m, state, "selected", None, found)


async def publish(event, state: FSMContext, target, group, student_ids):
    data = await state.get_data()
    t = data["type"]
    message = event.message if isinstance(event, CallbackQuery) else event
    questions = data.get("parsed") if t in ("reading", "listening") else None
    max_score = float(len(questions)) if questions else 9.0
    aid = db.create_assignment(
        t, data["title"], "\n\n".join(data["content"]), event.from_user.id, max_score,
        questions=questions, audio_file_id=data.get("audio_file_id"), audio_kind=data.get("audio_kind"),
        image_file_id=data.get("image_file_id"), image_kind=data.get("image_kind", "photo"),
        media=data.get("media") or None,
        target_type=target, target_group_id=group["id"] if group else None, target_student_ids=student_ids)
    await state.clear()
    a = db.get_assignment(aid)
    sent = 0
    for s in db.recipients_for(a):
        ok = await safe_send(
            message.bot, s["telegram_id"],
            f"📌 <b>Yangi {kb.TYPE_NAMES[t]} topshiriq:</b>\n{esc(a['title'])}",
            kb.ik([("📂 Ochish", f"a:{aid}")]))
        sent += 1 if ok else 0
    # Guruh Topic'iga faqat umumiy xabar (topshiriq javoblari hech qachon ochiq yuborilmaydi)
    posted = False
    if target in ("all", "group"):
        who = "Hamma uchun" if target == "all" else f"Guruh: {esc(group['name'])}"
        posted = await post_to_topic(
            message.bot, t,
            f"📌 <b>Yangi {kb.TYPE_NAMES[t]} topshiriq:</b> {esc(a['title'])}\n👥 {who}\n\n"
            "Bajarish uchun botga kiring 👉 @" + (await message.bot.get_me()).username)
    await message.answer(
        f"✅ Topshiriq yaratildi (№{aid}).\n📨 O'quvchilarga yuborildi: {sent} ta"
        + ("\n📢 Guruh Topic'iga e'lon qilindi." if posted else
           "\nℹ️ Guruh Topic'iga e'lon yuborilmadi (sozlanmagan yoki tanlanganlarga)."))


# ================================================================== Tekshirish
@router.message(F.text == kb.T_CHECK)
async def check_list(m: Message, state: FSMContext):
    await state.clear()
    await _check_types(m)


async def _check_types(msg: Message):
    counts = db.ungraded_counts_by_type()
    if not counts:
        await msg.answer("📥 Hozircha javoblar yo'q.")
        return
    if not any(u for u, _ in counts.values()):
        head = "📥 Tekshirilmagan javob yo'q. 🎉 Tekshirilganlarni ko'rish uchun turni tanlang:"
    else:
        head = f"📥 Tekshirilmagan javoblar: {sum(u for u, _ in counts.values())}. Turini tanlang:"
    buttons = [[(f"{kb.ICONS[t]} {kb.TYPE_NAMES[t]} — 🕐 {counts[t][0]} · ✅ {counts[t][1] - counts[t][0]}",
                 f"ckt:{t}")] for t in ("speaking", "reading", "listening", "writing") if counts.get(t)]
    await msg.answer(head,
                     reply_markup=kb.ik(*buttons))


@router.callback_query(F.data.startswith("ckt:"))
async def check_type(cb: CallbackQuery):
    t = cb.data.split(":")[1]
    rows = db.ungraded_assignments(t)
    await cb.answer()
    if not rows:
        await cb.message.answer("Bu turda javob yo'q.")
        return
    buttons = [[(f"{'🕐' if r['u'] else '✅'} {r['title'][:30]} ({r['u']}/{r['c']})", f"cka:{r['id']}")]
               for r in rows]
    buttons.append([("⬅️ Orqaga", "ckback")])
    await cb.message.answer(f"{kb.ICONS.get(t, '')} {kb.TYPE_NAMES.get(t, t)} — topshiriqni tanlang:",
                            reply_markup=kb.ik(*buttons))


@router.callback_query(F.data == "ckback")
async def check_back(cb: CallbackQuery):
    await cb.answer()
    await _check_types(cb.message)


async def _show_assignment(msg: Message, assignment_id: int):
    rows = db.ungraded_for_assignment(assignment_id)
    if not rows:
        await msg.answer("Bu topshiriqda javob yo'q.")
        return

    def label(r):
        if r["status"] == "submitted" and not r["seen"]:
            return f"🕐 {r['full_name']}"
        sc = f" — {fmt_score(r['score'], r['max_score'])}" if r["score"] is not None else ""
        return f"✅ {r['full_name']}{sc}"
    buttons = [[(label(r), f"ck:{r['id']}")] for r in rows]
    buttons.append([("⬅️ Orqaga", f"ckt:{rows[0]['type']}")])
    n = sum(1 for r in rows if r["status"] == "submitted" and not r["seen"])
    await msg.answer(f"📌 {esc(rows[0]['title'])}\n🕐 tekshirilmagan: {n} · ✅ tekshirilgan: {len(rows) - n}",
                     reply_markup=kb.ik(*buttons))


@router.callback_query(F.data.startswith("cka:"))
async def check_assignment(cb: CallbackQuery):
    await cb.answer()
    await _show_assignment(cb.message, int(cb.data.split(":")[1]))


@router.callback_query(F.data.startswith("ckn:"))
async def check_open_from_notice(cb: CallbackQuery, state: FSMContext):
    """Yangi javob xabaridagi tugma: bosilgach '✅ Tekshirildi' bo'lib qoladi."""
    sid = int(cb.data.split(":")[1])
    try:
        await cb.message.edit_reply_markup(reply_markup=kb.ik([("✅ Tekshirildi", f"ckn:{sid}")]))
    except Exception:
        pass
    await _open_submission(cb, sid)


@router.callback_query(F.data.startswith("ck:"))
async def check_open(cb: CallbackQuery, state: FSMContext):
    await _open_submission(cb, int(cb.data.split(":")[1]))


async def _open_submission(cb: CallbackQuery, sid: int):
    sub = db.get_submission_full(sid)
    if not sub:
        await cb.answer("Topilmadi", show_alert=True)
        return
    await cb.answer()
    db.mark_seen(sub["id"])  # ochilgach "tekshirildi" (✅) hisoblanadi
    head = (f"{kb.ICONS[sub['type']]} <b>{esc(sub['title'])}</b>\n👤 {esc(sub['full_name'])}\n"
            f"🗓 {sub['submitted_at']}")
    if sub["type"] == "speaking":
        await cb.message.answer(head)
        if sub["voice_file_id"]:
            await cb.message.answer_voice(sub["voice_file_id"])
    elif sub["type"] == "writing":
        if sub["image_file_id"]:
            if sub["image_kind"] == "document":
                await cb.message.answer_document(sub["image_file_id"])
            else:
                await cb.message.answer_photo(sub["image_file_id"])
        await answer_long(cb.message, head + f"\n\n❓ <i>{esc(sub['content'][:1500])}</i>\n\n"
                          f"📝 <b>Javob:</b>\n{esc(sub['text_answer'] or '')}")
    elif sub["questions_json"]:  # eski test topshirig'i
        await cb.message.answer(head + f"\n✅ Avto ball: {fmt_score(sub['score'], sub['sc_max'])}")
        return
    else:
        await answer_long(cb.message, head + f"\n\n📝 <b>Javob:</b>\n{esc(sub['text_answer'] or '(matnsiz)')}")
        if sub["answer_file_id"]:
            if sub["answer_kind"] == "parts":
                items = json.loads(sub["answer_file_id"])
            else:
                items = [{"kind": sub["answer_kind"] or "document", "file_id": sub["answer_file_id"]}]
            for it in items:
                send = {"photo": cb.message.answer_photo, "document": cb.message.answer_document,
                        "voice": cb.message.answer_voice, "audio": cb.message.answer_audio,
                        "video": cb.message.answer_video, "video_note": cb.message.answer_video_note
                        }.get(it["kind"], cb.message.answer_document)
                await send(it["file_id"])
    status = f"Hozirgi ball: {fmt_score(sub['score'], sub['sc_max'])}\n" if sub["score"] is not None else ""
    await cb.message.answer(status + "Baholash uchun tugmani bosing:",
                            reply_markup=kb.ik([("✍️ Baho va izoh berish", f"gr:{sub['id']}")]))


@router.callback_query(F.data.startswith("gr:"))
async def grade_start(cb: CallbackQuery, state: FSMContext):
    sub = db.get_submission_full(int(cb.data.split(":")[1]))
    if not sub or sub["questions_json"]:
        await cb.answer("Topilmadi", show_alert=True)
        return
    await cb.answer()
    await state.clear()
    await state.set_state(Grade.score)
    await state.update_data(sub_id=sub["id"])
    await cb.message.answer("🔢 Ballni yozing (0 dan 9 gacha, masalan <code>6.5</code>):\nBekor qilish: /cancel")


@router.message(Grade.score, F.text)
async def grade_score(m: Message, state: FSMContext):
    score = parse_score(m.text)
    if score is None:
        await m.answer("❗ Ball 0 dan 9 gacha, 0.5 qadam bilan bo'lsin (6, 6.5, 7…). Qayta yozing:")
        return
    await state.update_data(score=score)
    await state.set_state(Grade.comment)
    await m.answer("💬 Izoh (feedback) yozing. Izoh kerak bo'lmasa <code>-</code> yozing:")


@router.message(Grade.comment, F.text)
async def grade_comment(m: Message, state: FSMContext):
    data = await state.get_data()
    sub = db.get_submission_full(data["sub_id"])
    comment = None if m.text.strip() == "-" else m.text.strip()[:3000]
    db.grade_submission(sub["id"], m.from_user.id, data["score"], 9.0, comment)
    await state.clear()
    await m.answer(f"✅ Baholandi: {sub['full_name']} — {data['score']:g}/9")
    if sub["st_tg"]:
        text = (f"✅ <b>Natijangiz tayyor!</b>\n{kb.ICONS[sub['type']]} {esc(sub['title'])}\n"
                f"Ball: <b>{data['score']:g}/9</b>")
        if comment:
            text += f"\n\n💬 <b>O'qituvchi izohi:</b>\n{esc(comment)}"
        await safe_send(m.bot, sub["st_tg"], text)


# ================================================================== Natijalar
@router.message(F.text == kb.T_RESULTS)
async def results_list(m: Message, state: FSMContext):
    await state.clear()
    rows = db.assignments_overview()
    if not rows:
        await m.answer("📊 Hozircha topshiriqlar yo'q.")
        return
    buttons = [[(f"{kb.ICONS[r['type']]} {r['title'][:28]} — {r['done']}/{r['total']}", f"res:{r['id']}")]
               for r in rows]
    await m.answer("📊 <b>Natijalar</b>\nTopshiriq — nechta o'quvchi topshirgan / jami o'quvchi.\n"
                   "Batafsil ko'rish uchun topshiriqni tanlang:", reply_markup=kb.ik(*buttons))


@router.callback_query(F.data.startswith("res:"))
async def results_detail(cb: CallbackQuery):
    rep = db.assignment_report(int(cb.data.split(":")[1]))
    await cb.answer()
    if not rep:
        await cb.message.answer("Topshiriq topilmadi.")
        return
    a, subs, missing = rep
    lines = [f"{kb.ICONS[a['type']]} <b>{esc(a['title'])}</b>",
             f"📨 Topshirdi: <b>{len(subs)}/{len(subs) + len(missing)}</b>", ""]
    if subs:
        lines.append("✅ <b>Topshirganlar:</b>")
        for r in subs:
            if r["score"] is not None:
                lines.append(f"  • {esc(r['full_name'])} — {fmt_score(r['score'], r['max_score'])}")
            else:
                lines.append(f"  • {esc(r['full_name'])} — 🕐 tekshirilmagan")
        lines.append("")
    if missing:
        lines.append("❌ <b>Topshirmaganlar:</b>")
        lines += [f"  • {esc(n)}" for n in missing]
    await answer_long(cb.message, "\n".join(lines))


# ================================================================== Statistika
@router.message(F.text == kb.T_STATS)
async def statistics(m: Message, state: FSMContext):
    await state.clear()
    st = db.stats()
    lines = ["📈 <b>Statistika</b>\n",
             f"👥 O'quvchilar: <b>{st['students']}</b> (kutayotgan arizalar: {st['pending']})",
             f"📝 Topshiriqlar: " + (", ".join(f"{kb.TYPE_NAMES[k]} {v}" for k, v in st["assignments"].items()) or "yo'q"),
             f"📨 Topshirilgan javoblar: <b>{st['submissions']}</b>",
             f"⏳ Tekshirilmagan: <b>{st['to_check']}</b>", ""]
    if st["avg"]:
        lines.append("📊 O'rtacha natija:")
        for k, v in st["avg"].items():
            lines.append(f"  {kb.ICONS[k]} {kb.TYPE_NAMES[k]}: {v:.0f}%")
        lines.append("")
    if st["top"]:
        lines.append("🏆 Eng yaxshi o'quvchilar:")
        for i, r in enumerate(st["top"], 1):
            lines.append(f"  {i}. {esc(r['full_name'])} — {r['avg']:.0f}%")
    await m.answer("\n".join(lines))


# ================================================================== E'lon
@router.message(F.text == kb.T_ANN)
async def announce_start(m: Message, state: FSMContext):
    await state.clear()
    await state.set_state(Announce.text)
    await m.answer("📢 E'lon matnini yozing. U guruhdagi <b>Announcements</b> Topic'iga yuboriladi.\n"
                   "Bekor qilish: /cancel")


@router.message(Announce.text, F.text)
async def announce_send(m: Message, state: FSMContext):
    await state.clear()
    ok = await post_to_topic(m.bot, "announcements", f"📢 <b>E'lon</b>\n\n{esc(m.text[:3500])}")
    await m.answer("✅ E'lon yuborildi." if ok else
                   "❗ E'lon yuborilmadi. Guruh sozlanmagan bo'lishi mumkin (⚙️ Guruh sozlash bo'limiga qarang).")


# ================================================================== Guruh sozlash yo'riqnomasi
@router.message(F.text == kb.T_SETUP)
async def setup_help(m: Message, state: FSMContext):
    await state.clear()
    gid = db.get_setting("group_id")
    lines = []
    for key, title in config.TOPIC_KEYS.items():
        lines.append(f"{'✅' if db.get_setting('topic_' + key) is not None else '⬜️'} {title} — <code>/settopic {key}</code>")
    await m.answer(
        "⚙️ <b>Guruhni ulash</b>\n\n"
        "1. Botni supergruppaga qo'shing va <b>admin</b> qiling (xabar yuborish huquqi bilan).\n"
        "2. Har bir Topic ichiga kiring va shu Topic uchun buyruqni yozing:\n\n"
        + "\n".join(lines) +
        f"\n\nGuruh holati: {'ulangan ✅' if gid else 'hali ulanmagan ⬜️'}\n"
        "Buyruqni faqat o'qituvchilar ishlata oladi.")

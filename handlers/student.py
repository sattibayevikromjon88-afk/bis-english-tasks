"""O'quvchi bo'limlari: Speaking, Reading, Listening, Writing, natijalar, profil."""
import json

from aiogram import Router, F
from aiogram.filters import BaseFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

import database as db
import keyboards as kb
from notify import notify_teachers, answer_long
from utils import esc, fmt_score, split_text

router = Router()


class IsStudent(BaseFilter):
    """Faqat tasdiqlangan o'quvchilar o'tadi."""

    async def __call__(self, event) -> bool:
        s = db.get_student_by_tg(event.from_user.id)
        return bool(s and s["status"] == "approved")


router.message.filter(F.chat.type == "private", IsStudent())
router.callback_query.filter(IsStudent())


class Speak(StatesGroup):
    voice = State()


class Write(StatesGroup):
    text = State()


class Quiz(StatesGroup):
    active = State()


def me(event):
    return db.get_student_by_tg(event.from_user.id)


def status_icon(sub):
    if not sub:
        return "⏳"
    return "✅" if sub["status"] == "graded" else "📨"


# ------------------------------------------------------------------ Bo'limlar
@router.message(F.text.in_(kb.SECTIONS.keys()))
async def section_list(m: Message, state: FSMContext):
    await state.clear()
    student = me(m)
    a_type = kb.SECTIONS[m.text]
    rows = db.visible_assignments(student, a_type)
    if not rows:
        await m.answer(f"{kb.ICONS[a_type]} Hozircha {kb.TYPE_NAMES[a_type]} topshiriqlari yo'q.")
        return
    buttons = []
    for a in rows:
        icon = status_icon(db.get_submission(a["id"], student["id"]))
        buttons.append([(f"{icon} {a['title'][:40]}", f"a:{a['id']}")])
    await m.answer(f"{kb.ICONS[a_type]} <b>{kb.TYPE_NAMES[a_type]}</b> topshiriqlari:\n"
                   "⏳ topshirilmagan · 📨 tekshirilmoqda · ✅ baholangan",
                   reply_markup=kb.ik(*buttons))


async def send_audio(message: Message, a):
    if not a["audio_file_id"]:
        return
    fid, kind = a["audio_file_id"], a["audio_kind"]
    if kind == "voice":
        await message.answer_voice(fid)
    elif kind == "document":
        await message.answer_document(fid)
    else:
        await message.answer_audio(fid)


async def send_media(message: Message, a):
    """Topshiriqqa biriktirilgan fayllar va havolalarni yuboradi."""
    keys = a.keys()
    raw = a["media_json"] if "media_json" in keys else None
    if not raw:
        await send_audio(message, a)  # eski topshiriqlar uchun
        return
    links = []
    for item in json.loads(raw):
        kind, fid = item["kind"], item.get("file_id")
        if kind == "link":
            links.append(item["url"])
            continue
        sender = {"audio": message.answer_audio, "voice": message.answer_voice, "video": message.answer_video,
                  "video_note": message.answer_video_note, "photo": message.answer_photo,
                  "document": message.answer_document}[kind]
        await sender(fid)
    if links:
        rows = [[(f"🔗 Havola {i}" if len(links) > 1 else "🔗 Havolani ochish", url)] for i, url in enumerate(links, 1)]
        await message.answer("🔗 Material havolasi:", reply_markup=kb.url_kb(rows))


async def send_image(message: Message, a, caption=None):
    if not a["image_file_id"]:
        return
    if a["image_kind"] == "document":
        await message.answer_document(a["image_file_id"], caption=caption)
    else:
        await message.answer_photo(a["image_file_id"], caption=caption)


def result_text(a, sub):
    lines = []
    if sub["status"] == "graded":
        full = db.get_submission_full(sub["id"])
        lines.append(f"✅ <b>Ball:</b> {fmt_score(full['score'], full['sc_max'])}")
        fb = db.get_feedback(sub["id"])
        if fb:
            lines.append(f"💬 <b>O'qituvchi izohi:</b>\n{esc(fb)}")
    else:
        lines.append("📨 Javobingiz yuborilgan. O'qituvchi tekshirmoqda…")
    return "\n".join(lines)


@router.callback_query(F.data.startswith("a:"))
async def open_assignment(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    student = me(cb)
    a = db.get_assignment(int(cb.data.split(":")[1]))
    if not a or not db.can_access(student, a):
        await cb.answer("Topshiriq topilmadi.", show_alert=True)
        return
    await cb.answer()
    t = a["type"]
    head = f"{kb.ICONS[t]} <b>{esc(a['title'])}</b>"
    sub = db.get_submission(a["id"], student["id"])

    if sub:
        text = head + "\n\n" + result_text(a, sub)
        if t in ("writing", "reading", "listening") and sub["text_answer"]:
            text += f"\n\n📝 <b>Sizning javobingiz:</b>\n{esc(sub['text_answer'][:3000])}"
        markup = None
        if t in ("reading", "listening") and a["questions_json"]:
            markup = kb.ik([("🔍 Xatolarni ko'rish", f"rev:{sub['id']}")])
        await answer_long(cb.message, text, reply_markup=markup)
        return

    if t == "speaking":
        await send_image(cb.message, a)
        await cb.message.answer(f"{head}\n\n{esc(a['content'])}",
                                reply_markup=kb.ik([("🎙 Javob yuborish", f"rec:{a['id']}")]))
    elif t == "writing":
        await send_image(cb.message, a)
        title = a["title"].lower()
        words = "\n\n📏 Kamida 150 so'z yozing, vaqt: 20 daqiqa." if title.startswith("task 1") else (
            "\n\n📏 Kamida 250 so'z yozing, vaqt: 40 daqiqa." if title.startswith("task 2") else "")
        await answer_long(cb.message, f"{head}\n\n{esc(a['content'])}{words}",
                          reply_markup=kb.ik([("✍️ Javob yozish", f"wr:{a['id']}")]))
    elif t in ("reading", "listening"):
        has_text = a["content"] and a["content"].strip() != "-"
        if t == "reading":
            await answer_long(cb.message, f"{head}\n\n{esc(a['content'])}" if has_text else head)
            await send_media(cb.message, a)
        else:
            await cb.message.answer(head)
            await send_media(cb.message, a)
            if has_text:
                await answer_long(cb.message, esc(a["content"]))
        if a["questions_json"]:  # eski, test savollari bor topshiriqlar
            n = len(json.loads(a["questions_json"]))
            await cb.message.answer(f"❓ Savollar soni: {n}.",
                                    reply_markup=kb.ik([("▶️ Savollarni boshlash", f"qs:{a['id']}")]))
        else:
            await cb.message.answer("Bajarib bo'lgach javobingizni o'qituvchiga yuboring 👇",
                                    reply_markup=kb.ik([("📨 Javob yuborish", f"ans:{a['id']}")]))


# ------------------------------------------------------------------ Reading / Listening javobi
class Answer(StatesGroup):
    any = State()


ANS_SEND_KB = kb.ik([("✅ Javobni yuborish", "ans_send")])


@router.callback_query(F.data.startswith("ans:"))
async def answer_start(cb: CallbackQuery, state: FSMContext):
    student = me(cb)
    a = db.get_assignment(int(cb.data.split(":")[1]))
    if not a or a["type"] not in ("reading", "listening") or not db.can_access(student, a):
        await cb.answer("Topshiriq topilmadi.", show_alert=True)
        return
    if db.get_submission(a["id"], student["id"]):
        await cb.answer("Siz allaqachon topshirgansiz.", show_alert=True)
        return
    await cb.answer()
    await state.set_state(Answer.any)
    await state.update_data(aid=a["id"], texts=[], files=[])
    await cb.message.answer(
        "📨 Javobingizni yuboring. Istalgan ko'rinishda bo'lishi mumkin:\n"
        "• harflar: <code>1-A, 2-C, 3-B</code>\n• so'zlar yoki matn\n"
        "• rasm, fayl, ovozli xabar yoki video\n\n"
        "Bir nechta xabar yuborishingiz mumkin. Tugatgach <b>✅ Javobni yuborish</b> ni bosing.\n"
        "Bekor qilish: /cancel")


@router.message(Answer.any)
async def answer_part(m: Message, state: FSMContext):
    data = await state.get_data()
    texts, files = data.get("texts", []), data.get("files", [])
    if m.text:
        if m.text.startswith("/"):
            await m.answer("Javobni tugatish uchun <b>✅ Javobni yuborish</b> ni bosing yoki /cancel.",
                           reply_markup=ANS_SEND_KB)
            return
        texts.append(m.text)
    else:
        item = None
        if m.photo:
            item = {"kind": "photo", "file_id": m.photo[-1].file_id}
        elif m.document:
            item = {"kind": "document", "file_id": m.document.file_id}
        elif m.voice:
            item = {"kind": "voice", "file_id": m.voice.file_id}
        elif m.audio:
            item = {"kind": "audio", "file_id": m.audio.file_id}
        elif m.video:
            item = {"kind": "video", "file_id": m.video.file_id}
        elif m.video_note:
            item = {"kind": "video_note", "file_id": m.video_note.file_id}
        if not item:
            await m.answer("❗ Bu turdagi xabar qabul qilinmaydi. Matn, rasm, fayl, ovoz yoki video yuboring.")
            return
        if len(files) >= 10:
            await m.answer("❗ Ko'pi bilan 10 ta fayl. <b>✅ Javobni yuborish</b> ni bosing.", reply_markup=ANS_SEND_KB)
            return
        files.append(item)
        if m.caption:
            texts.append(m.caption)
    if sum(len(t) for t in texts) > 4000:
        texts.pop()
        await m.answer("❗ Matn juda uzun (4000 belgidan oshdi). Qisqartiring.", reply_markup=ANS_SEND_KB)
        return
    await state.update_data(texts=texts, files=files)
    await m.answer(f"📥 Qabul qilindi ({len(texts)} ta matn, {len(files)} ta fayl). "
                   "Yana yuboring yoki <b>✅ Javobni yuborish</b> ni bosing.", reply_markup=ANS_SEND_KB)


@router.callback_query(Answer.any, F.data == "ans_send")
async def answer_send(cb: CallbackQuery, state: FSMContext):
    student = me(cb)
    data = await state.get_data()
    texts, files = data.get("texts", []), data.get("files", [])
    if not texts and not files:
        await cb.answer("Avval javob yuboring.", show_alert=True)
        return
    a = db.get_assignment(data["aid"])
    if not a or not db.can_access(student, a):
        await state.clear()
        await cb.answer("Topshiriq topilmadi.", show_alert=True)
        return
    try:
        sid = db.create_submission(a["id"], student["id"], text_answer="\n".join(texts)[:4000] or None,
                                   answer_file_id=json.dumps(files) if files else None,
                                   answer_kind="parts" if files else None)
    except ValueError as e:
        await state.clear()
        await cb.answer(str(e), show_alert=True)
        return
    await state.clear()
    await cb.answer()
    await cb.message.answer("✅ Javobingiz yuborildi! O'qituvchi tekshirgach natijani <b>My Results</b> bo'limida ko'rasiz.")
    await notify_teachers(
        cb.bot, f"{kb.ICONS[a['type']]} <b>Yangi {kb.TYPE_NAMES[a['type']]} javob</b>\n"
                f"👤 {esc(student['full_name'])}\n📌 {esc(a['title'])}",
        kb.ik([("📥 Tekshirish", f"ck:{sid}")]))


# ------------------------------------------------------------------ Speaking
@router.callback_query(F.data.startswith("rec:"))
async def speak_start(cb: CallbackQuery, state: FSMContext):
    student = me(cb)
    a = db.get_assignment(int(cb.data.split(":")[1]))
    if not a or a["type"] != "speaking" or not db.can_access(student, a):
        await cb.answer("Topshiriq topilmadi.", show_alert=True)
        return
    if db.get_submission(a["id"], student["id"]):
        await cb.answer("Siz allaqachon topshirgansiz.", show_alert=True)
        return
    await cb.answer()
    await state.set_state(Speak.voice)
    await state.update_data(aid=a["id"])
    await cb.message.answer("🎙 Endi <b>ovozli xabar</b> (voice) yuboring.\nBekor qilish: /cancel")


@router.message(Speak.voice, F.voice)
async def speak_voice(m: Message, state: FSMContext):
    student = me(m)
    data = await state.get_data()
    a = db.get_assignment(data["aid"])
    if not a or not db.can_access(student, a):
        await state.clear()
        await m.answer("Topshiriq topilmadi.")
        return
    if m.voice.duration < 3:
        await m.answer("❗ Ovoz juda qisqa (3 soniyadan kam). Qayta yozib yuboring.")
        return
    try:
        sid = db.create_submission(a["id"], student["id"], voice_file_id=m.voice.file_id)
    except ValueError as e:
        await state.clear()
        await m.answer(str(e))
        return
    await state.clear()
    await m.answer("✅ Javobingiz yuborildi! O'qituvchi tekshirgach natijani <b>My Results</b> bo'limida ko'rasiz.")
    await notify_teachers(
        m.bot, f"🎤 <b>Yangi Speaking javob</b>\n👤 {esc(student['full_name'])}\n📌 {esc(a['title'])}",
        kb.ik([("📥 Tekshirish", f"ck:{sid}")]))


@router.message(Speak.voice)
async def speak_wrong(m: Message):
    await m.answer("❗ Iltimos, mikrofon tugmasini bosib <b>ovozli xabar</b> yuboring.")


# ------------------------------------------------------------------ Writing
@router.callback_query(F.data.startswith("wr:"))
async def write_start(cb: CallbackQuery, state: FSMContext):
    student = me(cb)
    a = db.get_assignment(int(cb.data.split(":")[1]))
    if not a or a["type"] != "writing" or not db.can_access(student, a):
        await cb.answer("Topshiriq topilmadi.", show_alert=True)
        return
    if db.get_submission(a["id"], student["id"]):
        await cb.answer("Siz allaqachon topshirgansiz.", show_alert=True)
        return
    await cb.answer()
    await state.set_state(Write.text)
    await state.update_data(aid=a["id"])
    await cb.message.answer("✍️ Javobingizni <b>bitta xabar</b> qilib yozing (4000 belgigacha).\n"
                            "Bekor qilish: /cancel")


@router.message(Write.text, F.text)
async def write_text(m: Message, state: FSMContext):
    student = me(m)
    data = await state.get_data()
    a = db.get_assignment(data["aid"])
    if not a or not db.can_access(student, a):
        await state.clear()
        await m.answer("Topshiriq topilmadi.")
        return
    words = len(m.text.split())
    if words < 10:
        await m.answer(f"❗ Javob juda qisqa ({words} so'z). Kamida 10 so'z yozing.")
        return
    try:
        sid = db.create_submission(a["id"], student["id"], text_answer=m.text[:4000])
    except ValueError as e:
        await state.clear()
        await m.answer(str(e))
        return
    await state.clear()
    await m.answer(f"✅ Javobingiz yuborildi! ({words} so'z)\nO'qituvchi tekshirgach natijani <b>My Results</b> bo'limida ko'rasiz.")
    await notify_teachers(
        m.bot, f"✍️ <b>Yangi Writing javob</b>\n👤 {esc(student['full_name'])}\n📌 {esc(a['title'])}",
        kb.ik([("📥 Tekshirish", f"ck:{sid}")]))


@router.message(Write.text)
async def write_wrong(m: Message):
    await m.answer("❗ Iltimos, javobni oddiy matn ko'rinishida yozing.")


# ------------------------------------------------------------------ Reading / Listening testi
def render_question(i, total, q):
    opts = "\n".join(f"<b>{'ABCD'[k]})</b> {esc(o)}" for k, o in enumerate(q["o"]))
    return f"<b>Savol {i + 1}/{total}</b>\n\n{esc(q['q'])}\n\n{opts}"


def answer_kb(i):
    return kb.ik([(L, f"qa:{i}:{k}") for k, L in enumerate("ABCD")])


@router.callback_query(F.data.startswith("qs:"))
async def quiz_start(cb: CallbackQuery, state: FSMContext):
    student = me(cb)
    a = db.get_assignment(int(cb.data.split(":")[1]))
    if not a or a["type"] not in ("reading", "listening") or not db.can_access(student, a):
        await cb.answer("Topshiriq topilmadi.", show_alert=True)
        return
    if db.get_submission(a["id"], student["id"]):
        await cb.answer("Siz allaqachon topshirgansiz.", show_alert=True)
        return
    questions = json.loads(a["questions_json"])
    await cb.answer()
    await state.set_state(Quiz.active)
    await state.update_data(aid=a["id"], idx=0, answers=[])
    await cb.message.answer(render_question(0, len(questions), questions[0]), reply_markup=answer_kb(0))


@router.callback_query(Quiz.active, F.data.startswith("qa:"))
async def quiz_answer(cb: CallbackQuery, state: FSMContext):
    student = me(cb)
    _, i, opt = cb.data.split(":")
    data = await state.get_data()
    if int(i) != data["idx"]:
        await cb.answer()
        return
    a = db.get_assignment(data["aid"])
    if not a or not db.can_access(student, a):
        await state.clear()
        await cb.answer("Topshiriq topilmadi.", show_alert=True)
        return
    questions = json.loads(a["questions_json"])
    answers = data["answers"] + [int(opt)]
    idx = data["idx"] + 1
    await cb.answer()
    if idx < len(questions):
        await state.update_data(idx=idx, answers=answers)
        await cb.message.edit_text(render_question(idx, len(questions), questions[idx]),
                                   reply_markup=answer_kb(idx))
        return
    # Test tugadi
    await state.clear()
    correct = sum(1 for q, ans in zip(questions, answers) if q["a"] == ans)
    try:
        sid = db.create_submission(a["id"], student["id"], answers=answers, status="graded")
    except ValueError as e:
        await cb.message.edit_text(str(e))
        return
    db.save_score(sid, correct, len(questions), graded_by=None)
    percent = round(correct * 100 / len(questions))
    await cb.message.edit_text(
        f"🏁 <b>Test tugadi!</b>\n\n✅ To'g'ri: <b>{correct}/{len(questions)}</b> ({percent}%)",
        reply_markup=kb.ik([("🔍 Xatolarni ko'rish", f"rev:{sid}")]) if correct < len(questions) else None)


@router.callback_query(F.data.startswith("rev:"))
async def review_mistakes(cb: CallbackQuery):
    student = me(cb)
    full = db.get_submission_full(int(cb.data.split(":")[1]))
    if not full or full["student_id"] != student["id"] or not full["questions_json"]:
        await cb.answer("Topilmadi.", show_alert=True)
        return
    await cb.answer()
    questions = json.loads(full["questions_json"])
    answers = json.loads(full["answers_json"] or "[]")
    blocks = []
    for n, (q, ans) in enumerate(zip(questions, answers), 1):
        if q["a"] != ans:
            blocks.append(
                f"<b>{n}. {esc(q['q'])}</b>\n❌ Sizning javobingiz: {'ABCD'[ans]}) {esc(q['o'][ans])}\n"
                f"✅ To'g'ri javob: {'ABCD'[q['a']]}) {esc(q['o'][q['a']])}")
    if not blocks:
        await cb.message.answer("🎉 Xato yo'q! Hammasi to'g'ri.")
        return
    await answer_long(cb.message, "🔍 <b>Xatolar ustida ishlash:</b>\n\n" + "\n\n".join(blocks))


# ------------------------------------------------------------------ Natijalar
@router.message(F.text == kb.BTN_RESULTS)
async def my_results(m: Message, state: FSMContext):
    await state.clear()
    student = me(m)
    rows = db.student_results(student["id"])
    if not rows:
        await m.answer("📊 Hozircha natijalar yo'q. Avval topshiriq bajaring.")
        return
    buttons = []
    for r in rows:
        score = fmt_score(r["score"], r["max_score"]) if r["score"] is not None else "tekshirilmoqda"
        buttons.append([(f"{kb.ICONS[r['type']]} {r['title'][:25]} — {score}", f"r:{r['id']}")])
    s = db.student_summary(student["id"])
    avg = f"\n📈 O'rtacha: <b>{s['avg']:.0f}%</b>" if s["avg"] is not None else ""
    await m.answer(f"📊 <b>Mening natijalarim</b>\nTopshirilgan: {s['count']}{avg}", reply_markup=kb.ik(*buttons))


@router.callback_query(F.data.startswith("r:"))
async def result_detail(cb: CallbackQuery):
    student = me(cb)
    full = db.get_submission_full(int(cb.data.split(":")[1]))
    if not full or full["student_id"] != student["id"]:  # boshqaning natijasini ko'ra olmaydi
        await cb.answer("Topilmadi.", show_alert=True)
        return
    await cb.answer()
    t = full["type"]
    text = f"{kb.ICONS[t]} <b>{esc(full['title'])}</b>\n🗓 {full['submitted_at']}\n\n"
    text += result_text(None, full)
    if t in ("writing", "reading", "listening") and full["text_answer"]:
        text += f"\n\n📝 <b>Javobingiz:</b>\n{esc(full['text_answer'][:3000])}"
    markup = kb.ik([("🔍 Xatolarni ko'rish", f"rev:{full['id']}")]) if full["questions_json"] else None
    await answer_long(cb.message, text, reply_markup=markup)


# ------------------------------------------------------------------ Profil
@router.message(F.text == kb.BTN_PROFILE)
async def my_profile(m: Message, state: FSMContext):
    await state.clear()
    s = me(m)
    summary = db.student_summary(s["id"])
    await m.answer(
        "👤 <b>Mening profilim</b>\n\n"
        f"Ism: {esc(s['full_name'])}\nLogin: <code>{esc(s['login'])}</code>\n"
        f"Guruh: {esc(s['group_name'] or '—')}\nTelegram ID: <code>{s['telegram_id']}</code>\n"
        f"Ro'yxatdan o'tgan sana: {s['registered_at']}\nTopshirilgan topshiriqlar: {summary['count']}")

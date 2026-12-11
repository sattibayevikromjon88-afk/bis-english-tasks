"""Guruh (supergroup) buyruqlari: Topic'larni botga ulash."""
from aiogram import Router, F
from aiogram.filters import Command, CommandObject
from aiogram.types import Message

import config
import database as db

router = Router()
router.message.filter(F.chat.type.in_({"group", "supergroup"}))


@router.message(Command("settopic"))
async def set_topic(m: Message, command: CommandObject):
    if not m.from_user or m.from_user.id not in config.TEACHER_IDS:
        return  # o'quvchilarga javob bermaymiz
    key = (command.args or "").strip().lower()
    if key not in config.TOPIC_KEYS:
        await m.reply("Ishlatish: <code>/settopic announcements</code>\nVariantlar: "
                      + ", ".join(config.TOPIC_KEYS))
        return
    db.set_setting("group_id", m.chat.id)
    db.set_setting(f"topic_{key}", m.message_thread_id or 0)
    await m.reply(f"✅ Shu Topic <b>{config.TOPIC_KEYS[key]}</b> sifatida ulandi.")


@router.message(Command("topics"))
async def show_topics(m: Message):
    if not m.from_user or m.from_user.id not in config.TEACHER_IDS:
        return
    lines = [f"{'✅' if db.get_setting('topic_' + k) is not None else '⬜️'} {t}"
             for k, t in config.TOPIC_KEYS.items()]
    await m.reply("Ulangan Topic'lar:\n" + "\n".join(lines))

"""Xabar yuborish yordamchilari: o'qituvchilarga, guruh Topic'lariga."""
import logging

import config
import database as db
from utils import split_text

log = logging.getLogger(__name__)


async def notify_teachers(bot, text, markup=None):
    for tid in config.TEACHER_IDS:
        try:
            await bot.send_message(tid, text, reply_markup=markup)
        except Exception as e:  # o'qituvchi botni hali ishga tushirmagan bo'lishi mumkin
            log.warning("O'qituvchi %s ga xabar bormadi: %s", tid, e)


async def safe_send(bot, chat_id, text, markup=None):
    try:
        await bot.send_message(chat_id, text, reply_markup=markup)
        return True
    except Exception as e:
        log.warning("Xabar bormadi (%s): %s", chat_id, e)
        return False


async def post_to_topic(bot, topic_key, text, markup=None):
    """Guruhdagi tegishli Topic'ga e'lon yuboradi. Muvaffaqiyatli bo'lsa True."""
    group_id = db.get_setting("group_id")
    if not group_id:
        return False
    thread = db.get_setting(f"topic_{topic_key}")
    if thread is None:  # bu Topic ulanmagan: boshqa joyga yubormaymiz
        return False
    thread = int(thread) if int(thread) != 0 else None
    try:
        await bot.send_message(int(group_id), text, message_thread_id=thread, reply_markup=markup)
        return True
    except Exception as e:
        log.warning("Topic'ga yuborib bo'lmadi (%s): %s", topic_key, e)
        return False


async def answer_long(message, text, **kwargs):
    parts = split_text(text)
    for i, part in enumerate(parts):
        extra = kwargs if i == len(parts) - 1 else {}
        await message.answer(part, **extra)

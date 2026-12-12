"""BIS ENGLISH TASKS — ishga tushirish fayli. Pydroid 3 da shu faylni ishga tushiring."""
import asyncio
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

import config
import database as db
from handlers import common, group, student, teacher


async def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    errors = config.check_config()
    if errors:
        print("❌ SOZLAMA XATOSI:")
        for e in errors:
            print("  -", e)
        print("config.env faylini oching va to'ldiring.")
        return

    db.init_db()
    for tid in config.TEACHER_IDS:
        db.upsert_teacher(tid)

    bot = Bot(token=config.BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    # Tartib muhim: guruh -> umumiy -> o'qituvchi -> o'quvchi -> qolgan
    dp.include_router(group.router)
    dp.include_router(common.router)
    dp.include_router(teacher.router)
    dp.include_router(student.router)
    dp.include_router(common.fallback_router)

    import os
    n = db.q("SELECT COUNT(*) c FROM students", one=True)["c"]
    print(f"📁 Baza: {config.DB_PATH} (o'quvchilar: {n})")
    if os.environ.get("RAILWAY_ENVIRONMENT") and not os.environ.get("DB_PATH"):
        print("⚠️ DIQQAT: Railway'da DB_PATH yo'q! Har deploy'da baza o'chadi. Volume ulang va DB_PATH=/data/bis_english.db qo'ying.")
    me = await bot.get_me()
    print(f"✅ Bot ishga tushdi: @{me.username}")
    print("To'xtatish uchun Pydroid'dagi STOP tugmasini bosing.")
    await bot.delete_webhook(drop_pending_updates=True)
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())

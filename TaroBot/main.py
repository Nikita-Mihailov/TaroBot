import asyncio
import logging
import os
import uuid

import httpx
from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from dotenv import load_dotenv

# Импорты из вашего проекта
from core.config import settings
from bot.handlers import register_all_handlers
from bot.handlers.start import TarotStates  # Импортируем состояние из вашего файла start.py
from bot.middlewares.error_handler import ErrorHandlerMiddleware
from bot.handlers.start import cursor, db  # Импортируем базу данных для проверки оплаты

load_dotenv()


# --- ФУНКЦИЯ СОЗДАНИЯ ПЛАТЕЖА В ЮKASSA ---
async def create_yookassa_payment(amount_rub: float, description: str, user_id: int) -> tuple[str, str]:
    """Создаёт платёж и возвращает (url_для_оплаты, payment_id)."""
    shop_id = os.getenv("YOOKASSA_SHOP_ID")
    secret_key = os.getenv("YOOKASSA_SECRET_KEY")

    if not shop_id or not secret_key:
        raise ValueError("Не заданы YOOKASSA_SHOP_ID или YOOKASSA_SECRET_KEY в .env")

    idempotence_key = str(uuid.uuid4())

    async with httpx.AsyncClient() as client:
        response = await client.post(
            "https://api.yookassa.ru/v3/payments",
            auth=(shop_id, secret_key),
            headers={
                "Idempotence-Key": idempotence_key,
                "Content-Type": "application/json"
            },
            json={
                "amount": {"value": f"{amount_rub:.2f}", "currency": "RUB"},
                "confirmation": {
                    "type": "redirect",
                    "return_url": "https://t.me/your_bot_username"  # Замените на ник вашего бота!
                },
                "capture": True,
                "description": description,
                "metadata": {"user_id": str(user_id)}
            },
            timeout=10.0
        )

        data = response.json()
        if response.status_code == 200:
            return data["confirmation"]["confirmation_url"], data["id"]
        else:
            logging.error(f"ЮKassa Error: {data}")
            raise Exception(f"Ошибка ЮKassa: {data}")


# --- ФУНКЦИЯ ПРОВЕРКИ СТАТУСА ПЛАТЕЖА ---
async def check_yookassa_payment(payment_id: str) -> bool:
    shop_id = os.getenv("YOOKASSA_SHOP_ID")
    secret_key = os.getenv("YOOKASSA_SECRET_KEY")

    async with httpx.AsyncClient() as client:
        response = await client.get(
            f"https://api.yookassa.ru/v3/payments/{payment_id}",
            auth=(shop_id, secret_key),
            timeout=10.0
        )
        if response.status_code == 200:
            data = response.json()
            return data.get("status") == "succeeded"
        return False


# --- ОБРАБОТЧИК КНОПКИ "ПРОВЕРИТЬ ОПЛАТУ" ---
# Этот хендлер должен быть зарегистрирован в диспетчере
async def check_payment_callback(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    payment_id = data.get("payment_id")
    user_id = callback.from_user.id

    if not payment_id:
        await callback.answer("Нет активного платежа. Нажмите кнопку оплаты.", show_alert=True)
        return

    await callback.answer("Проверяем оплату...")

    try:
        is_paid = await check_yookassa_payment(payment_id)
        if is_paid:
            # Сохраняем успешную оплату в БД (помечаем, что расклад оплачен)
            cursor.execute("UPDATE users SET free_readings_used = 2 WHERE user_id = ?", (user_id,))
            db.commit()

            await callback.message.edit_text(
                "✨ Оплата успешно получена! Напиши свой вопрос, и я сделаю для тебя расклад."
            )
            await state.set_state(TarotStates.waiting_for_question)
        else:
            await callback.message.answer(
                "❌ Оплата ещё не поступила. Если вы только что оплатили, подождите 10-15 секунд и попробуйте снова."
            )
    except Exception as e:
        logging.error(f"Ошибка проверки платежа: {e}")
        await callback.message.answer("Ошибка при проверке платежа. Попробуйте позже.")


# --- ГЛАВНАЯ ФУНКЦИЯ ---
async def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )

    bot = Bot(
        token=settings.BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML)
    )
    dp = Dispatcher()

    # Middlewares
    dp.message.middleware(ErrorHandlerMiddleware())
    dp.callback_query.middleware(ErrorHandlerMiddleware())

    # Регистрация всех ваших хендлеров из папки bot/handlers
    register_all_handlers(dp)

    # Регистрируем обработчик проверки оплаты (он должен быть в main, чтобы не ломать вашу структуру)
    dp.callback_query.register(check_payment_callback, F.data == "check_payment")

    # Запуск
    logging.info("Bot starting in polling mode...")
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
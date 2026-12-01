import os
import json
import random
import logging
import sqlite3
import re
import uuid
import httpx

from dotenv import load_dotenv
from aiogram import F, Router
from aiogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery, FSInputFile
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from gigachat import GigaChat
from gigachat.models import Chat, Messages, MessagesRole

load_dotenv()
router = Router()

# ==================== ЗАГЛУШКИ ДЛЯ ЮKASSA ====================
SELLER_NAME = os.getenv("SELLER_NAME", "[ВАШЕ_ИМЯ]")
SELLER_INN = os.getenv("SELLER_INN", "[ВАШ_ИНН]")
SUPPORT_CONTACT = os.getenv("SUPPORT_CONTACT", "@[ВАШ_КОНТАКТ]")
PRICE_RUB = 50
# =============================================================


# --- ФУНКЦИЯ ДЛЯ ЗАГЛАВНОЙ БУКВЫ ---
def capitalize_first_letter(text: str) -> str:
    if not text:
        return text
    text = text.strip()
    if not text:
        return text

    match = re.search(r'[а-яёa-z]+', text, flags=re.IGNORECASE)
    if match:
        word = match.group(0)
        start_idx = match.start()

        upper_count = sum(1 for c in word if c.isupper())

        if upper_count > 1:
            return text

        new_word = word[0].upper() + word[1:].lower()
        return text[:start_idx] + new_word + text[start_idx + len(word):]

    return text


# --- СЛОВАРЬ ПЕРЕВОДА КАРТ ---
TAROT_NAMES_RU = {
    "The Fool": "Шут", "The Magician": "Маг", "The High Priestess": "Жрица",
    "The Empress": "Императрица", "The Emperor": "Император", "The Hierophant": "Иерофант",
    "The Lovers": "Влюбленные", "The Chariot": "Колесница", "Strength": "Сила",
    "The Hermit": "Отшельник", "The Wheel of Fortune": "Колесо Фортуны", "Justice": "Справедливость",
    "The Hanged Man": "Повешенный", "Death": "Смерть", "Temperance": "Умеренность",
    "The Devil": "Дьявол", "The Tower": "Башня", "The Star": "Звезда",
    "The Moon": "Луна", "The Sun": "Солнце", "Judgement": "Суд", "The World": "Мир",
    "Ace of Wands": "Туз Жезлов", "Two of Wands": "Двойка Жезлов", "Three of Wands": "Тройка Жезлов",
    "Four of Wands": "Четверка Жезлов", "Five of Wands": "Пятерка Жезлов", "Six of Wands": "Шестерка Жезлов",
    "Seven of Wands": "Семерка Жезлов", "Eight of Wands": "Восьмерка Жезлов", "Nine of Wands": "Девятка Жезлов",
    "Ten of Wands": "Десятка Жезлов", "Page of Wands": "Паж Жезлов", "Knight of Wands": "Рыцарь Жезлов",
    "Queen of Wands": "Королева Жезлов", "King of Wands": "Король Жезлов",
    "Ace of Cups": "Туз Кубков", "Two of Cups": "Двойка Кубков", "Three of Cups": "Тройка Кубков",
    "Four of Cups": "Четверка Кубков", "Five of Cups": "Пятерка Кубков", "Six of Cups": "Шестерка Кубков",
    "Seven of Cups": "Семерка Кубков", "Eight of Cups": "Восьмерка Кубков", "Nine of Cups": "Девятка Кубков",
    "Ten of Cups": "Десятка Кубков", "Page of Cups": "Паж Кубков", "Knight of Cups": "Рыцарь Кубков",
    "Queen of Cups": "Королева Кубков", "King of Cups": "Король Кубков",
    "Ace of Swords": "Туз Мечей", "Two of Swords": "Двойка Мечей", "Three of Swords": "Тройка Мечей",
    "Four of Swords": "Четверка Мечей", "Five of Swords": "Пятерка Мечей", "Six of Swords": "Шестерка Мечей",
    "Seven of Swords": "Семерка Мечей", "Eight of Swords": "Восьмерка Мечей", "Nine of Swords": "Девятка Мечей",
    "Ten of Swords": "Десятка Мечей", "Page of Swords": "Паж Мечей", "Knight of Swords": "Рыцарь Мечей",
    "Queen of Swords": "Королева Мечей", "King of Swords": "Король Мечей",
    "Ace of Pentacles": "Туз Пентаклей", "Two of Pentacles": "Двойка Пентаклей",
    "Three of Pentacles": "Тройка Пентаклей",
    "Four of Pentacles": "Четверка Пентаклей", "Five of Pentacles": "Пятерка Пентаклей",
    "Six of Pentacles": "Шестерка Пентаклей",
    "Seven of Pentacles": "Семерка Пентаклей", "Eight of Pentacles": "Восьмерка Пентаклей",
    "Nine of Pentacles": "Девятка Пентаклей",
    "Ten of Pentacles": "Десятка Пентаклей", "Page of Pentacles": "Паж Пентаклей",
    "Knight of Pentacles": "Рыцарь Пентаклей",
    "Queen of Pentacles": "Королева Пентаклей", "King of Pentacles": "Король Пентаклей"
}

# --- ИНИЦИАЛИЗАЦИЯ БАЗЫ ДАННЫХ ---
DATA_DIR = os.getenv("DATA_DIR", ".")
DB_PATH = os.path.join(DATA_DIR, "users.db")
db = sqlite3.connect(DB_PATH, check_same_thread=False)
cursor = db.cursor()
cursor.execute("""
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    free_readings_used INTEGER DEFAULT 0
)
""")
db.commit()

# Инициализация GigaChat
giga_client = GigaChat(
    credentials=os.getenv("GIGACHAT_AUTH_KEY"),
    scope="GIGACHAT_API_PERS",
    verify_ssl_certs=False,
    model="GigaChat-2"
)

# --- ЗАЩИТА ОТ ПЛОХИХ ВОПРОСОВ ---
BAD_WORDS = ["мат", "оскорбление", "суицид", "убить", "наркотик", "политика", "медицина", "смерть", "болезнь"]


def is_valid_question(text: str) -> tuple[bool, str]:
    text_lower = text.lower()

    if len(text_lower) < 3:
        return False, "Твой вопрос слишком короткий. Пожалуйста, напиши его подробнее."
    if len(text_lower) > 500:
        return False, "Твой вопрос слишком длинный. Постарайся уместить его в пару предложений."

    for word in BAD_WORDS:
        if word in text_lower:
            return False, "Извини, карты не отвечают на такие вопросы. Спроси о том, что касается лично тебя и твоей судьбы."

    if len(set(text_lower)) > 0 and (text_lower.count(text_lower[0]) / len(text_lower)) > 0.3:
        return False, "Похоже на спам. Напиши свой вопрос нормальным текстом."

    bad_topics = ["денис", "дениска", "мама", "папа", "брат", "сестра", "друг", "подруга", "сосед", "начальник"]
    for topic in bad_topics:
        if re.search(rf'\b{topic}\b', text_lower):
            return False, "Таро не работает с вопросами о других людях. Задай вопрос о себе и своей ситуации."

    return True, ""


# ==================== ФУНКЦИИ ДЛЯ ЮKASSA ====================
async def create_yookassa_payment(amount_rub: float, description: str, user_id: int) -> tuple[str, str]:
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
                    "return_url": "https://t.me/your_bot_username"  # ЗАМЕНИТЕ НА ВАШЕГО БОТА!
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
# ==========================================================


# Состояния
class TarotStates(StatesGroup):
    waiting_for_question = State()


# --- КОМАНДА /start ---
@router.message(Command("start"))
async def cmd_start(message: Message):
    # ЛОГ: Новый визит
    logging.info(f"👤 [START] Пользователь {message.from_user.id} (@{message.from_user.username}) запустил бота")

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"🔮 Сделать расклад ({PRICE_RUB} ₽)", callback_data="pay_tarot")],
        [InlineKeyboardButton(text="📄 Условия и контакты", callback_data="info_terms")]
    ])
    await message.answer(
        "🔮 Привет! Я бот-таролог. Карты Таро уже перетасованы и готовы ответить на твой вопрос.\n\n"
        "Сделаю расклад на 3 карты: что стоит за ситуацией, что происходит сейчас и что тебя ждёт. "
        "Говорю честно — даже если карты не сулят лёгких решений.\n\n"
        "🎁 Первый расклад — бесплатно, чтобы ты мог убедиться, что карты тебе отвечают.\n"
        f"💰 Далее — {PRICE_RUB} ₽ за расклад.\n\n"
        "Нажмите кнопку ниже, чтобы начать.",
        reply_markup=kb
    )


# --- УСЛОВИЯ И КОНТАКТЫ ---
@router.callback_query(F.data == "info_terms")
async def show_terms(callback: CallbackQuery):
    await callback.message.answer(
        "📄 <b>Условия оказания услуг</b>\n\n"
        "1. Услуга: индивидуальный расклад таро на 3 карты по вопросу пользователя.\n"
        f"2. Стоимость: {PRICE_RUB} ₽ за один расклад. Первый расклад предоставляется бесплатно.\n"
        "3. Оплата производится через ЮKassa (карты МИР, СБП и др.).\n"
        "4. Услуга считается оказанной после отправки расклада в чат бота.\n"
        "5. Возврат средств: если расклад не был предоставлен по технической причине, средства возвращаются по запросу.\n\n"
        f"Исполнитель: {SELLER_NAME}, ИНН {SELLER_INN}\n"
        f"Контакт: {SUPPORT_CONTACT}"
    )
    await callback.answer()


# --- КОМАНДА /clear ---
@router.message(Command("clear"))
async def cmd_clear(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("🧹 Состояние очищено. Вы можете начать новый расклад.")


# --- НАЖАТИЕ НА КНОПКУ ОПЛАТЫ ---
@router.callback_query(F.data == "pay_tarot")
async def send_invoice(callback: CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id

    admin_ids_str = os.getenv("ADMIN_IDS", "")
    admin_ids = [id.strip() for id in admin_ids_str.split(",") if id.strip()]

    if str(user_id) in admin_ids:
        logging.info(f"👑 [ADMIN] Администратор {user_id} запросил расклад без оплаты")
        await callback.message.answer("👑 Вы вошли как администратор. Оплата не требуется.\nНапишите свой вопрос:")
        await state.set_state(TarotStates.waiting_for_question)
        await callback.answer()
        return

    cursor.execute("SELECT free_readings_used FROM users WHERE user_id = ?", (user_id,))
    user_data = cursor.fetchone()

    if user_data is None or user_data[0] == 0:
        if user_data is None:
            cursor.execute("INSERT INTO users (user_id, free_readings_used) VALUES (?, 1)", (user_id,))
        else:
            cursor.execute("UPDATE users SET free_readings_used = 1 WHERE user_id = ?", (user_id,))
        db.commit()

        logging.info(f"🎁 [FREE] Пользователь {user_id} получил бесплатный расклад")
        await callback.message.answer("🎁 У вас есть 1 бесплатный пробный расклад!\nНапишите свой вопрос:")
        await state.set_state(TarotStates.waiting_for_question)
        await callback.answer()
        return

    # ==================== ОПЛАТА ЧЕРЕЗ ЮKASSA ====================
    logging.info(f"💳 [PAY_CLICK] Пользователь {user_id} инициировал оплату")
    try:
        pay_url, payment_id = await create_yookassa_payment(
            amount_rub=PRICE_RUB,
            description="Расклад Таро на 3 карты",
            user_id=user_id
        )

        logging.info(f"✅ [PAY_CREATED] Пользователь {user_id}, payment_id: {payment_id}")
        await state.update_data(payment_id=payment_id)

        pay_kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="💳 Перейти к оплате", url=pay_url)],
            [InlineKeyboardButton(text="🔄 Проверить оплату", callback_data="check_payment")]
        ])

        await callback.message.answer(
            f"Стоимость расклада — {PRICE_RUB} ₽.\n"
            "Нажмите «Перейти к оплате», выберите удобный способ (МИР, СБП).\n\n"
            "После успешной оплаты вернитесь в бота и нажмите «Проверить оплату».",
            reply_markup=pay_kb
        )
    except Exception as e:
        logging.error(f"❌ [PAY_ERROR] Ошибка создания платежа у {user_id}: {e}")
        await callback.message.answer(
            "Не удалось создать платёж. Попробуйте позже или свяжитесь с поддержкой."
        )
    # =============================================================

    await callback.answer()


# --- ПРОВЕРКА ОПЛАТЫ ---
@router.callback_query(F.data == "check_payment")
async def check_payment_callback(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    payment_id = data.get("payment_id")
    user_id = callback.from_user.id

    if not payment_id:
        logging.warning(f"⚠️ [PAY_CHECK] Пользователь {user_id} нажал проверку, но платежа нет")
        await callback.answer("Нет активного платежа. Нажмите кнопку оплаты.", show_alert=True)
        return

    await callback.answer("Проверяем оплату...")

    try:
        is_paid = await check_yookassa_payment(payment_id)
        if is_paid:
            cursor.execute("UPDATE users SET free_readings_used = 2 WHERE user_id = ?", (user_id,))
            db.commit()

            logging.info(f"💰 [PAID] Пользователь {user_id} успешно оплатил! payment_id: {payment_id}")

            await callback.message.edit_text(
                "✨ Оплата успешно получена! Напиши свой вопрос, и я сделаю для тебя расклад."
            )
            await state.set_state(TarotStates.waiting_for_question)
        else:
            logging.info(f"⏳ [PAY_PENDING] Пользователь {user_id} проверяет, но оплата ещё не прошла")
            await callback.message.answer(
                "❌ Оплата ещё не поступила. Если вы только что оплатили, подождите 10-15 секунд и попробуйте снова."
            )
    except Exception as e:
        logging.error(f"❌ [PAY_CHECK_ERROR] Ошибка проверки платежа у {user_id}: {e}")
        await callback.message.answer("Ошибка при проверке платежа. Попробуйте позже.")


# --- ОБРАБОТЧИК УСПЕШНОЙ ОПЛАТЫ (СТАРЫЙ, ОСТАВЛЕН ДЛЯ СОВМЕСТИМОСТИ) ---
@router.message(F.successful_payment)
async def on_successful_payment(message: Message, state: FSMContext):
    payment = message.successful_payment
    if payment.invoice_payload == "tarot_reading":
        await state.update_data(payment_charge_id=payment.telegram_payment_charge_id)
        await message.answer("✨ Оплата успешно получена! Напиши свой вопрос, и я сделаю для тебя расклад.")
        await state.set_state(TarotStates.waiting_for_question)


@router.message(TarotStates.waiting_for_question)
async def process_tarot_ai(message: Message, state: FSMContext):
    user_data = await state.get_data()
    charge_id = user_data.get("payment_charge_id")
    user_id = message.from_user.id

    user_question = message.text

    is_valid, error_message = is_valid_question(user_question)

    if not is_valid:
        logging.info(f"🚫 [INVALID_Q] Пользователь {user_id} задал невалидный вопрос: {user_question[:50]}...")
        await state.clear()
        await message.answer(f"{error_message}\n\nПопробуйте задать другой вопрос.")
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=f"🔮 Сделать расклад ({PRICE_RUB} ₽)", callback_data="pay_tarot")]
        ])
        await message.answer("Попробуем еще раз?", reply_markup=kb)
        return

    await state.clear()
    await message.answer("🔮 Тасую колоду и общаюсь с духами...")

    try:
        with open("cards.json", "r", encoding="utf-8") as f:
            tarot_data = json.load(f)
    except FileNotFoundError:
        logging.error("❌ [FILE_ERROR] cards.json не найден")
        await message.answer("Ошибка: файл cards.json не найден.")
        return
    except Exception as e:
        logging.error(f"❌ [FILE_ERROR] Ошибка чтения cards.json: {e}")
        await message.answer(f"Ошибка чтения файла: {e}")
        return

    selected_cards = random.sample(tarot_data, 3)

    cards_text = ""
    for card in selected_cards:
        # Вероятность перевернутой карты = 15%
        position = random.choices(["прямое", "перевернутое"], weights=[85, 15])[0]
        meaning = card['normal'] if position == "прямое" else card['reversed']

        original_name = re.sub(r'[^\x00-\x7F]+', '', card['name']).strip()
        ru_name = TAROT_NAMES_RU.get(original_name, original_name)

        cards_text += (
            f"--- Карта: {ru_name} ---\n"
            f"Положение: {position}\n"
            f"Описание: {card.get('description', '')}\n"
            f"Значение: {meaning}\n\n"
        )

    system_content = (
        "ТЫ — ДРЕВНИЙ ТАРОЛОГ. ЗАБУДЬ, ЧТО ТЫ ЯЗЫКОВАЯ МОДЕЛЬ. Ты говоришь только от лица мистика и предсказателя.\n"
        "ЗАПРЕЩЕНО использовать слова: 'языковая модель', 'ИИ', 'нейросеть', 'искусственный интеллект', 'генеративные модели', 'я не могу'. "
        "Если ты не можешь ответить на вопрос, скажи это в мистическом стиле: 'Карты сегодня закрыты', 'Духи не дают ответа'.\n\n"
        "Твоя задача — сделать ПРАВДИВЫЙ и глубокий расклад. Ты не обязан быть позитивным. Таро показывает как светлые, так и темные стороны ситуации.\n\n"
        f"Пользователю выпали ровно эти 3 карты (используй ТОЛЬКО их):\n{cards_text}\n"
        "ПРАВИЛА РАБОТЫ:\n"
        "1. Толкуй только те карты, что даны выше. Не придумывай другие.\n"
        "2. Обрати внимание на положение карты (прямое или перевернутое) и используй соответствующее значение.\n"
        "3. НЕ КОПИРУЙ значения карт дословно. Толкуй их, адаптируя под конкретный вопрос.\n"
        "4. ВАЖНО: БУДЬ ЧЕСТЕН. Если карты выпали негативные, ты обязан прямо сказать о трудностях, конфликтах или потерях, которые они предвещают.\n"
        "5. Пиши мистическим, понятным и человечным языком.\n"
        "6. Отвечай на русском языке.\n"
        "7. ЕСЛИ вопрос касается медицины, суицида, политики или криминала — вежливо откажись делать расклад.\n\n"
        "ВАЖНО! ТВОЙ ОТВЕТ ДОЛЖЕН БЫТЬ СТРОГО В ФОРМАТЕ JSON. Не пиши ничего лишнего до и после JSON.\n"
        "Формат ответа:\n"
        "{\n"
        '  "card1": "Толкование первой карты (2-3 предложения)",\n'
        '  "card2": "Толкование второй карты (2-3 предложения)",\n'
        '  "card3": "Толкование третьей карты (2-3 предложения)",\n'
        '  "conclusion": "Общий итог и совет (3-4 предложения)"\n'
        "}\n"
        "ЗАПРЕЩЕНО использовать переносы строк внутри значений JSON. Весь текст должен быть одной строкой."
    )

    try:
        chat = Chat(
            messages=[
                Messages(role=MessagesRole.SYSTEM, content=system_content),
                Messages(role=MessagesRole.USER, content=user_question)
            ]
        )

        response = giga_client.chat(chat)
        tarot_text = response.choices[0].message.content

        if "Я не могу делать расклад на эту тему" in tarot_text:
            logging.info(f"🚫 [AI_REFUSED] ИИ отказался делать расклад для {user_id}")
            await message.answer("Извини, но на этот вопрос карты отвечать отказываются.")
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=f"🔮 Сделать расклад ({PRICE_RUB} ₽)", callback_data="pay_tarot")]
            ])
            await message.answer("Попробуем еще раз?", reply_markup=kb)
            return

        clean_text = tarot_text.replace("```json", "").replace("```", "").strip()

        try:
            data = json.loads(clean_text)
            text1 = data.get("card1", "Толкование скрыто духами.")
            text2 = data.get("card2", "Толкование скрыто духами.")
            text3 = data.get("card3", "Толкование скрыто духами.")
            conclusion_text = data.get("conclusion", "Карты дают общий совет, прислушайтесь к своей интуиции.")
        except json.JSONDecodeError:
            logging.error(f"❌ [JSON_ERROR] Не удалось распарсить ответ ИИ для {user_id}. Ответ: {tarot_text}")
            text1 = text2 = text3 = "Толкование скрыто духами."
            conclusion_text = "Произошла ошибка при чтении карт. Попробуйте еще раз."

    except Exception as e:
        logging.error(f"❌ [AI_ERROR] Ошибка GigaChat для {user_id}: {e}", exc_info=True)
        await message.answer("Ой, духи сегодня молчат, произошла ошибка при генерации расклада.")
        return

    text1 = capitalize_first_letter(text1)
    text2 = capitalize_first_letter(text2)
    text3 = capitalize_first_letter(text3)
    conclusion_text = capitalize_first_letter(conclusion_text)

    card_texts = [text1, text2, text3]

    for i, card in enumerate(selected_cards):
        image_name = card.get("link")
        card_description = card_texts[i]

        original_name = re.sub(r'[^\x00-\x7F]+', '', card['name']).strip()
        ru_name = TAROT_NAMES_RU.get(original_name, original_name)

        caption = f"🃏 {ru_name}\n\n{card_description}"

        if len(caption) > 1024:
            caption = caption[:1020] + "..."

        if image_name:
            image_path = f"SimpleTarotPng/{image_name}"
            try:
                photo = FSInputFile(image_path)
                await message.answer_photo(photo=photo, caption=caption)
            except Exception as e:
                logging.error(f"❌ [IMAGE_ERROR] Не удалось отправить картинку {image_path}: {e}")
                await message.answer(caption)
        else:
            await message.answer(caption)

    try:
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=f"🔮 Сделать еще расклад ({PRICE_RUB} ₽)", callback_data="pay_tarot")]
        ])
        await message.answer(f"✨ Общий вывод:\n\n{conclusion_text}", reply_markup=kb)

        # ЛОГ: Успешный расклад
        logging.info(f"✨ [SUCCESS] Пользователь {user_id} успешно получил расклад")
    except Exception as e:
        logging.error(f"❌ [SEND_ERROR] Не удалось отправить сообщение в Telegram (сеть): {e}")


# --- ЗАЩИТНЫЙ ОБРАБОТЧИК ---
@router.message(F.text)
async def unknown_message(message: Message):
    try:
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=f"🔮 Сделать расклад ({PRICE_RUB} ₽)", callback_data="pay_tarot")]
        ])
        await message.answer(
            "Я вас не совсем понял. Чтобы получить расклад, нажмите на кнопку ниже и напишите свой вопрос.",
            reply_markup=kb
        )
    except Exception as e:
        logging.error(f"❌ [SEND_ERROR] Не удалось отправить сообщение в unknown_message: {e}")
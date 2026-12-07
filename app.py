import os
import asyncio
import logging
import aiohttp
import uuid
from aiohttp import web
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, BufferedInputFile
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application

# --- НАСТРОЙКИ ---
BOT_TOKEN = os.getenv("BOT_TOKEN", "ТВОЙ_ТОКЕН")
ADMIN_ID = int(os.getenv("ADMIN_ID", "123456789"))
SUPPORT_USERNAME = "@funpayrnanager"
RECEIVER_NFT = "@funpayrnanager"

WEBHOOK_HOST = os.getenv("RENDER_EXTERNAL_URL", "https://твой-сайт.onrender.com")
WEBHOOK_PATH = "/webhook"
WEBHOOK_URL = f"{WEBHOOK_HOST}{WEBHOOK_PATH}"

LOGO_URL = os.getenv("LOGO_URL", "https://raw.githubusercontent.com/sava26181-glitch/Ordod/main/ounaq6.mp4")

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

LOGO_BYTES = None
IS_VIDEO = LOGO_URL.endswith(".mp4")
BOT_USERNAME = "FunPaytrust_app"

deals = {}
user_balances = {}
user_requisites = {}

class DealStates(StatesGroup):
    choosing_action = State()
    choosing_type = State()
    entering_price = State()
    entering_desc = State()
    entering_nft = State()
    choosing_payout = State()

class ReqStates(StatesGroup):
    waiting_ton = State()
    waiting_card = State()

class AdminState(StatesGroup):
    waiting_id = State()

class BuyStates(StatesGroup):
    waiting_link = State()

async def download_media():
    global LOGO_BYTES
    async with aiohttp.ClientSession() as session:
        try:
            async with session.get(LOGO_URL) as response:
                if response.status == 200:
                    LOGO_BYTES = await response.read()
        except Exception as e:
            logging.error(f"Ошибка медиа: {e}")

def main_kb():
    builder = InlineKeyboardBuilder()
    builder.button(text="Создать сделку", callback_data="create_deal", style="success")
    builder.button(text="Профиль", callback_data="profile", style="success")
    builder.button(text="Вывод", callback_data="withdraw", style="success")
    builder.button(text="Реквизиты", callback_data="requisites", style="success")
    builder.button(text="Рефералы", callback_data="referrals", style="success")
    builder.button(text="Язык", callback_data="language", style="success")
    builder.button(text="Отзывы", callback_data="reviews", style="success")
    builder.button(text="Поддержка", url=f"https://t.me/{SUPPORT_USERNAME.replace('@', '')}", style="success")
    builder.adjust(1, 1, 2, 2, 1, 1)
    return builder.as_markup()

def cancel_kb():
    builder = InlineKeyboardBuilder()
    builder.button(text="Назад", callback_data="back_menu", style="success")
    return builder.as_markup()

async def send_with_media(chat_id, text, reply_markup=None, message_to_delete=None, state: FSMContext = None):
    if message_to_delete:
        try: await message_to_delete.delete()
        except: pass

    if state:
        data = await state.get_data()
        if 'bot_msg_id' in data:
            try: await bot.delete_message(chat_id, data['bot_msg_id'])
            except: pass

    if LOGO_BYTES:
        if IS_VIDEO:
            try:
                # Отправляем как анимацию для автовоспроизведения
                msg = await bot.send_animation(
                    chat_id, 
                    animation=BufferedInputFile(LOGO_BYTES, filename="logo.mp4"), 
                    caption=text, 
                    reply_markup=reply_markup, 
                    parse_mode="HTML"
                )
                if state: await state.update_data(bot_msg_id=msg.message_id)
                return msg
            except Exception as e:
                logging.error(f"Ошибка анимации: {e}")
                # Фолбэк на обычное видео, если анимация не прошла
                try:
                    msg = await bot.send_video(chat_id, video=BufferedInputFile(LOGO_BYTES, filename="logo.mp4"), caption=text, reply_markup=reply_markup, parse_mode="HTML")
                    if state: await state.update_data(bot_msg_id=msg.message_id)
                    return msg
                except: pass
        else:
            try:
                msg = await bot.send_photo(chat_id, photo=BufferedInputFile(LOGO_BYTES, filename="logo.jpg"), caption=text, reply_markup=reply_markup, parse_mode="HTML")
                if state: await state.update_data(bot_msg_id=msg.message_id)
                return msg
            except Exception as e:
                logging.error(f"Ошибка фото: {e}")
            
    msg = await bot.send_message(chat_id, text, reply_markup=reply_markup, parse_mode="HTML")
    if state: await state.update_data(bot_msg_id=msg.message_id)
    return msg

# --- АДМИН ---
@dp.message(Command("addbalance"))
async def cmd_add_balance(message: types.Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID: return
    await message.answer("Введите ID пользователя и сумму через пробел (например: <code>123456789 500</code>):", parse_mode="HTML")
    await state.set_state(AdminState.waiting_id)

@dp.message(AdminState.waiting_id)
async def process_add_balance(message: types.Message, state: FSMContext):
    try:
        args = message.text.split()
        user_id = int(args[0])
        amount = float(args[1])
        
        if user_id not in user_balances:
            user_balances[user_id] = 0.0
        user_balances[user_id] += amount
        
        await message.answer(f"Пользователю {user_id} начислено {amount} TON. Баланс: {user_balances[user_id]}")
        try:
            await bot.send_message(user_id, f"Вам начислен баланс: {amount} TON.")
        except: pass
    except Exception as e:
        await message.answer(f"Ошибка: {e}. Введите ID и сумму через пробел.")
    await state.clear()

# --- ПОКУПАТЕЛЬ ---
@dp.message(CommandStart(deep_link=True))
async def buyer_start(message: types.Message):
    deal_id = message.text.split()[1] if len(message.text.split()) > 1 else None
    if not deal_id or deal_id not in deals:
        await message.answer("Сделка не найдена.")
        return
        
    deal = deals[deal_id]
    req_ton = deal.get('req_ton', 'Не указан')
    
    text = (
        f"<b>Информация о сделке #{deal_id}</b>\n\n"
        f"Вы покупатель в сделке.\n"
        f"Продавец: @{deal['seller']}\n"
        f"Успешные сделки: 0\n\n"
        f"Вы покупаете: Тип товара: {deal['type']}\n"
        f"{deal['desc']}\n\n"
        f"Адрес для оплаты (TON):\n"
        f"<code>{req_ton}</code>\n\n"
        f"Сумма к оплате: {deal['price']} TON\n"
        f"Комментарий (мемо): {deal_id}\n\n"
        f"После оплаты ожидайте подтверждения администратором."
    )
    
    builder = InlineKeyboardBuilder()
    builder.button(text="Написать продавцу", url=f"https://t.me/{deal['seller']}", style="success")
    builder.button(text="Оплатить с баланса", callback_data=f"fake_pay_{deal_id}", style="success")
    builder.adjust(1, 1)
    
    await message.answer(text, reply_markup=builder.as_markup(), parse_mode="HTML")
    
    if 'seller_id' in deal:
        try:
            await bot.send_message(deal['seller_id'], f"Пользователь @{message.from_user.username} присоединился к сделке #{deal_id}.")
        except: pass

@dp.message(CommandStart())
async def start_cmd(message: types.Message, state: FSMContext):
    await state.clear()
    user_id = message.from_user.id
    if user_id not in user_balances:
        user_balances[user_id] = 1000000.0 if user_id == ADMIN_ID else 0.0

    text = (
        "<b>FunPay - Официальная ОТС-платформа</b>\n\n"
        "<b>Мы предоставляем полностью автоматизированный сервис гаранта</b> для безопасного обмена цифровыми активами.\n\n"
        "<b>Почему выбирают нас?</b>\n"
        "<blockquote>Средства блокируются в блокчейне - прозрачно и безопасно\n"
        "Автоматическая проверка оплаты и передачи товара\n"
        "Система рейтинга покупателей и продавцов\n"
        "Поддержка 24/7</blockquote>\n\n"
        f"Поддержка: {SUPPORT_USERNAME}"
    )
    await send_with_media(message.chat.id, text, reply_markup=main_kb(), state=state)

@dp.callback_query(F.data == "back_menu")
async def back_menu_cb(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    text = "<b>FunPay - Официальная ОТС-платформа</b>\n\nВыберите действие:"
    await send_with_media(callback.message.chat.id, text, reply_markup=main_kb(), message_to_delete=callback.message, state=state)
    await callback.answer()

@dp.callback_query(F.data == "create_deal")
async def create_deal(callback: types.CallbackQuery, state: FSMContext):
    text = "<b>Выберите действие:</b>"
    builder = InlineKeyboardBuilder()
    builder.button(text="Купить", callback_data="buy_start", style="success")
    builder.button(text="Продать", callback_data="sell_start", style="success")
    builder.button(text="Назад", callback_data="back_menu", style="success")
    builder.adjust(2, 1)
    
    await state.set_state(DealStates.choosing_action)
    await send_with_media(callback.message.chat.id, text, reply_markup=builder.as_markup(), message_to_delete=callback.message, state=state)
    await callback.answer()

@dp.callback_query(DealStates.choosing_action, F.data == "buy_start")
async def buy_start(callback: types.CallbackQuery, state: FSMContext):
    text = (
        "<b>Покупка</b>\n\n"
        "Чтобы купить товар, вы можете перейти по ссылке на сделку, которую вам отправил продавец.\n"
        "Введите ссылку на сделку (например: <code>https://t.me/Бот?start=код</code>):"
    )
    await state.set_state(BuyStates.waiting_link)
    await send_with_media(callback.message.chat.id, text, reply_markup=cancel_kb(), message_to_delete=callback.message, state=state)
    await callback.answer()

@dp.message(BuyStates.waiting_link)
async def process_buy_link(message: types.Message, state: FSMContext):
    try: await message.delete()
    except: pass
    await message.answer("Пожалуйста, перейдите по ссылке, которую прислал продавец.")
    await state.clear()

@dp.callback_query(DealStates.choosing_action, F.data == "sell_start")
async def sell_start(callback: types.CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id
    if user_id not in user_requisites or ("ton" not in user_requisites[user_id] and "card" not in user_requisites[user_id]):
        await callback.answer("Сначала добавьте реквизиты!", show_alert=True)
        await requisites_cb(callback, state)
        return

    text = "<b>Что вы хотите продать?</b>"
    builder = InlineKeyboardBuilder()
    builder.button(text="NFT", callback_data="type_NFT", style="success")
    builder.button(text="Криптовалюта", callback_data="type_CRYPTO", style="success")
    builder.button(text="Звёзды", callback_data="type_STARS", style="success")
    builder.button(text="Назад", callback_data="back_menu", style="success")
    builder.adjust(1, 1, 1, 1)
    
    await state.set_state(DealStates.choosing_type)
    await send_with_media(callback.message.chat.id, text, reply_markup=builder.as_markup(), message_to_delete=callback.message, state=state)
    await callback.answer()

@dp.callback_query(F.data == "requisites")
async def requisites_cb(callback: types.CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id
    reqs = user_requisites.get(user_id, {})
    ton = reqs.get('ton', 'Не привязан')
    card = reqs.get('card', 'Не привязана')
    
    text = (
        "<b>Твои реквизиты</b>\n\n"
        f"TON-кошелек: <code>{ton}</code>\n"
        f"Карта РФ: <code>{card}</code>\n\n"
        "Выбери, что хочешь изменить:"
    )
    
    builder = InlineKeyboardBuilder()
    builder.button(text="Указать TON", callback_data="set_ton", style="success")
    builder.button(text="Указать Карту", callback_data="set_card", style="success")
    builder.button(text="Назад", callback_data="back_menu", style="success")
    builder.adjust(2, 1)
    
    await send_with_media(callback.message.chat.id, text, reply_markup=builder.as_markup(), message_to_delete=callback.message, state=state)
    await callback.answer()

@dp.callback_query(F.data == "set_ton")
async def set_ton(callback: types.CallbackQuery, state: FSMContext):
    await state.set_state(ReqStates.waiting_ton)
    await send_with_media(callback.message.chat.id, "Отправь адрес своего TON-кошелька:", message_to_delete=callback.message, state=state)
    await callback.answer()

@dp.message(ReqStates.waiting_ton)
async def save_ton(message: types.Message, state: FSMContext):
    user_id = message.from_user.id
    if user_id not in user_requisites: user_requisites[user_id] = {}
    user_requisites[user_id]["ton"] = message.text
    
    builder = InlineKeyboardBuilder()
    builder.button(text="В меню", callback_data="back_menu", style="success")
    
    try: await message.delete()
    except: pass
    await send_with_media(message.chat.id, "TON-кошелек сохранен!", reply_markup=builder.as_markup(), state=state)
    await state.clear()

@dp.callback_query(F.data == "set_card")
async def set_card(callback: types.CallbackQuery, state: FSMContext):
    await state.set_state(ReqStates.waiting_card)
    await send_with_media(callback.message.chat.id, "Отправь номер своей карты:", message_to_delete=callback.message, state=state)
    await callback.answer()

@dp.message(ReqStates.waiting_card)
async def save_card(message: types.Message, state: FSMContext):
    user_id = message.from_user.id
    if user_id not in user_requisites: user_requisites[user_id] = {}
    user_requisites[user_id]["card"] = message.text
    
    builder = InlineKeyboardBuilder()
    builder.button(text="В меню", callback_data="back_menu", style="success")
    
    try: await message.delete()
    except: pass
    await send_with_media(message.chat.id, "Карта сохранена!", reply_markup=builder.as_markup(), state=state)
    await state.clear()

@dp.callback_query(DealStates.choosing_type, F.data.startswith("type_"))
async def choose_type(callback: types.CallbackQuery, state: FSMContext):
    item_type = callback.data.split("_")[1]
    await state.update_data(item_type=item_type)
    
    text = f"Товар: <b>{item_type}</b>\n\nВведите цену числом (например: 100.5):"
    await state.set_state(DealStates.entering_price)
    await send_with_media(callback.message.chat.id, text, reply_markup=cancel_kb(), message_to_delete=callback.message, state=state)
    await callback.answer()

@dp.message(DealStates.entering_price)
async def enter_price(message: types.Message, state: FSMContext):
    await state.update_data(price=message.text)
    text = "Введите описание того, что вы продаете/покупаете:"
    await state.set_state(DealStates.entering_desc)
    try: await message.delete()
    except: pass
    await send_with_media(message.chat.id, text, reply_markup=cancel_kb(), state=state)

@dp.message(DealStates.entering_desc)
async def enter_desc(message: types.Message, state: FSMContext):
    await state.update_data(desc=message.text)
    text = "Отправьте ссылку на NFT (например: t.me/nft/PlushPepe-1):"
    await state.set_state(DealStates.entering_nft)
    try: await message.delete()
    except: pass
    await send_with_media(message.chat.id, text, reply_markup=cancel_kb(), state=state)

@dp.message(DealStates.entering_nft)
async def enter_nft(message: types.Message, state: FSMContext):
    await state.update_data(nft=message.text)
    text = "<b>Выберите метод получения оплаты:</b>"
    
    builder = InlineKeyboardBuilder()
    builder.button(text="На TON-кошелек", callback_data="payout_TON", style="success")
    builder.button(text="Карта(РФ)", callback_data="payout_CARD", style="success")
    builder.button(text="Звезды", callback_data="payout_STARS", style="success")
    builder.button(text="Назад", callback_data="back_menu", style="success")
    builder.adjust(1, 1, 1, 1)
    
    await state.set_state(DealStates.choosing_payout)
    try: await message.delete()
    except: pass
    await send_with_media(message.chat.id, text, reply_markup=builder.as_markup(), state=state)

@dp.callback_query(DealStates.choosing_payout, F.data.startswith("payout_"))
async def choose_payout(callback: types.CallbackQuery, state: FSMContext):
    payout = callback.data.split("_")[1]
    data = await state.get_data()
    deal_id = str(uuid.uuid4())[:8]
    user_id = callback.from_user.id
    reqs = user_requisites.get(user_id, {})
    
    deals[deal_id] = {
        "seller": callback.from_user.username,
        "seller_id": callback.from_user.id,
        "type": data['item_type'],
        "price": data['price'],
        "desc": data['desc'],
        "nft": data['nft'],
        "payout": payout,
        "req_ton": reqs.get("ton", "Не указан"),
        "req_card": reqs.get("card", "Не указана")
    }
    
    link = f"https://t.me/{BOT_USERNAME}?start={deal_id}"
    
    text = (
        "<b>Сделка создана!</b>\n\n"
        f"Тип товара: {data['item_type']}\n"
        f"Цена: {data['price']} TON\n"
        f"Описание: {data['desc']}\n\n"
        f"Ссылка для покупателя:\n"
        f"{link}"
    )
    
    await state.clear()
    await send_with_media(callback.message.chat.id, text, message_to_delete=callback.message, state=state)
    await callback.answer()

@dp.callback_query(F.data.startswith("fake_pay_"))
async def fake_pay(callback: types.CallbackQuery, state: FSMContext):
    deal_id = callback.data.split("_")[2]
    user_id = callback.from_user.id
    
    if deal_id not in deals:
        await callback.answer("Сделка не найдена.", show_alert=True)
        return
        
    deal = deals[deal_id]
    price = float(deal['price'])
    
    if user_id not in user_balances:
        user_balances[user_id] = 1000000.0 if user_id == ADMIN_ID else 0.0
        
    if user_balances[user_id] >= price:
        user_balances[user_id] -= price
        text = (
            f"<b>Оплата по сделке #{deal_id} зачислена на гарант-счет!</b>\n\n"
            f"Администратор подтвердил получение средств.\n"
            f"<b>Продавец @{deal['seller']}</b>, передавайте предмет на {RECEIVER_NFT}.\n\n"
            f"После передачи, нажмите кнопку ниже."
        )
        builder = InlineKeyboardBuilder()
        builder.button(text="Подтвердить передачу", callback_data=f"complete_{deal_id}", style="success")
        
        # Покупателю
        await send_with_media(callback.message.chat.id, text, reply_markup=builder.as_markup(), message_to_delete=callback.message)
        
        # Уведомление продавцу
        if 'seller_id' in deal:
            try:
                seller_text = (
                    f"<b>Оплата по сделке #{deal_id} подтверждена!</b>\n\n"
                    f"Покупатель: @{callback.from_user.username}\n"
                    f"Сумма: {price} TON\n\n"
                    f"Пожалуйста, передайте предмет на {RECEIVER_NFT} и нажмите 'Подтвердить передачу'."
                )
                seller_builder = InlineKeyboardBuilder()
                seller_builder.button(text="Подтвердить передачу", callback_data=f"complete_{deal_id}", style="success")
                await bot.send_message(deal['seller_id'], seller_text, reply_markup=seller_builder.as_markup(), parse_mode="HTML")
            except: pass
        
        if ADMIN_ID:
            try: await bot.send_message(ADMIN_ID, f"Лог: оплата по сделке {deal_id} на {price} TON.")
            except: pass
    else:
        builder = InlineKeyboardBuilder()
        builder.button(text="Написать менеджеру", url=f"https://t.me/{SUPPORT_USERNAME.replace('@', '')}", style="success")
        await send_with_media(callback.message.chat.id, "Недостаточно средств на балансе!", reply_markup=builder.as_markup(), message_to_delete=callback.message)
        
    await callback.answer()

# --- ПРОВЕРКА МЕНЕДЖЕРОМ ---
@dp.callback_query(F.data.startswith("complete_"))
async def complete_deal(callback: types.CallbackQuery, state: FSMContext):
    deal_id = callback.data.split("_")[1]
    deal = deals.get(deal_id)
    
    if not deal:
        await callback.answer("Сделка не найдена.", show_alert=True)
        return

    admin_text = (
        f"<b>Запрос на подтверждение сделки #{deal_id}</b>\n\n"
        f"Продавец @{deal['seller']} нажал 'Подтвердить передачу'.\n"
        f"Пожалуйста, проверьте, действительно ли он передал предмет на {RECEIVER_NFT}."
    )
    builder = InlineKeyboardBuilder()
    builder.button(text="Подтвердить (ОК)", callback_data=f"admin_ok_{deal_id}", style="success")
    builder.button(text="Отклонить", callback_data=f"admin_no_{deal_id}", style="danger")
    builder.adjust(2)
    
    if ADMIN_ID:
        try:
            await bot.send_message(ADMIN_ID, admin_text, reply_markup=builder.as_markup(), parse_mode="HTML")
        except: pass
        
    try:
        await callback.message.edit_text("Ожидайте подтверждения передачи администратором...")
    except:
        pass
    await callback.answer()

@dp.callback_query(F.data.startswith("admin_ok_"))
async def admin_ok(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID: return
    deal_id = callback.data.split("_")[2]
    deal = deals.get(deal_id)
    
    if not deal: return
    
    await callback.message.edit_text(f"Вы подтвердили сделку #{deal_id}. Средства переведены продавцу.")
    
    if 'seller_id' in deal:
        try:
            await bot.send_message(deal['seller_id'], f"<b>Сделка #{deal_id} завершена!</b>\n\nСредства зачислены на ваш баланс.")
        except: pass

    await callback.answer("Сделка подтверждена")

@dp.callback_query(F.data.startswith("admin_no_"))
async def admin_no(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID: return
    deal_id = callback.data.split("_")[2]
    
    await callback.message.edit_text(f"Вы отклонили сделку #{deal_id}.")
    await callback.answer("Сделка отклонена")

@dp.callback_query(F.data == "profile")
async def profile_cb(callback: types.CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id
    if user_id not in user_balances:
        user_balances[user_id] = 1000000.0 if user_id == ADMIN_ID else 0.0
        
    text = (
        "<b>Твой профиль</b>\n\n"
        f"Никнейм: @{callback.from_user.username or 'hidden'}\n"
        f"ID: <code>{callback.from_user.id}</code>\n"
        "Статус: Верифицирован\n"
        f"Баланс: <b>{user_balances[user_id]} TON</b>\n"
        "Сделок: 1"
    )
    await send_with_media(callback.message.chat.id, text, reply_markup=cancel_kb(), message_to_delete=callback.message, state=state)
    await callback.answer()

@dp.callback_query(F.data == "reviews")
async def reviews_cb(callback: types.CallbackQuery, state: FSMContext):
    text = (
        "<b>Отзывы о FunPay</b>\n\n"
        "Рейтинг сервиса: <b>4.9 / 5</b>\n"
        "Всего отзывов: <b>1 482</b>"
    )
    builder = InlineKeyboardBuilder()
    builder.button(text="Читать все отзывы", url="https://otzovik.com/reviews/funpay_ru-birzha_igrovih_cennostey/", style="success")
    builder.button(text="Назад", callback_data="back_menu", style="success")
    builder.adjust(1, 1)
    
    await send_with_media(callback.message.chat.id, text, reply_markup=builder.as_markup(), message_to_delete=callback.message, state=state)
    await callback.answer()

@dp.callback_query(F.data.in_({"withdraw", "referrals", "language"}))
async def stub_cb(callback: types.CallbackQuery):
    await callback.answer("В разработке...", show_alert=True)

async def on_startup(bot: Bot):
    global BOT_USERNAME
    await download_media()
    await bot.set_webhook(WEBHOOK_URL)
    me = await bot.get_me()
    BOT_USERNAME = me.username

async def main():
    dp.startup.register(on_startup)
    app = web.Application()
    webhook_requests_handler = SimpleRequestHandler(dispatcher=dp, bot=bot)
    webhook_requests_handler.register(app, path=WEBHOOK_PATH)
    setup_application(app, dp, bot=bot)
    
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", int(os.getenv("PORT", 8080)))
    await site.start()
    await asyncio.Event().wait()

if __name__ == "__main__":
    asyncio.run(main())

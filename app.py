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

WEBHOOK_HOST = os.getenv("RENDER_EXTERNAL_URL", "https://твой-сайт.onrender.com")
WEBHOOK_PATH = "/webhook"
WEBHOOK_URL = f"{WEBHOOK_HOST}{WEBHOOK_PATH}"

LOGO_URL = os.getenv("LOGO_URL", "https://raw.githubusercontent.com/sava26181-glitch/Ordod/main/ounaq6.mp4")

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

LOGO_BYTES = None
IS_VIDEO = LOGO_URL.endswith(".mp4")
BOT_USERNAME = "FunPayofficial_bot"

deals = {}
user_balances = {}
user_requisites = {}

class DealStates(StatesGroup):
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
    builder.button(text="Создать сделку", callback_data="new_deal", style="success")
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
            video = BufferedInputFile(LOGO_BYTES, filename="logo.mp4")
            try:
                msg = await bot.send_video(chat_id, video, caption=text, reply_markup=reply_markup, parse_mode="HTML")
                if state: await state.update_data(bot_msg_id=msg.message_id)
                return msg
            except Exception as e:
                logging.error(f"Ошибка видео: {e}")
        else:
            photo = BufferedInputFile(LOGO_BYTES, filename="logo.jpg")
            try:
                msg = await bot.send_photo(chat_id, photo, caption=text, reply_markup=reply_markup, parse_mode="HTML")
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
    await message.answer("Введите ID пользователя и сумму через пробел (например: `123456789 500`):", parse_mode="Markdown")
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
        
        await message.answer(f"✅ Пользователю {user_id} начислено {amount} TON. Баланс: {user_balances[user_id]}")
        try:
            await bot.send_message(user_id, f"💰 Вам начислен баланс: {amount} TON.")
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
    
    text = (
        f"<b>Информация о сделке #{deal_id}</b>\n\n"
        f"Вы покупатель в сделке.\n"
        f"Продавец: @{deal['seller']}\n"
        f"• Успешные сделки: 0\n\n"
        f"• Вы покупаете: Тип товара: {deal['type']}\n"
        f"{deal['desc']}\n\n"
        f"Адрес для оплаты (TON):\n"
        f"<code>{deal.get('req_ton', 'Не

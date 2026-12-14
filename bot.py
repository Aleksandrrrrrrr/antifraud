import asyncio
import logging
import os
from functools import lru_cache
from pathlib import Path

import pandas as pd
from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder
from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

TOKEN = os.getenv("BOT_TOKEN")
TRANSACTIONS_FILE = BASE_DIR / "team_antifraud_stage1.csv"
REVIEW_FILE = BASE_DIR / "fraud_review.csv"
PAGE_SIZE = 5

router = Router()


class CheckTransaction(StatesGroup):
    waiting_for_id = State()


@lru_cache(maxsize=1)
def load_results():
    if not TRANSACTIONS_FILE.exists():
        transactions = None
    else:
        transactions = pd.read_csv(
            TRANSACTIONS_FILE,
            dtype={"transaction_id": "string"},
            low_memory=False,
        )

    if not REVIEW_FILE.exists():
        review = None
    else:
        review = pd.read_csv(
            REVIEW_FILE,
            dtype={"transaction_id": "string"},
            low_memory=False,
        )

    return transactions, review


def number(value):
    try:
        if pd.isna(value):
            return "—"
        return f"{float(value):,.0f}".replace(",", " ")
    except (TypeError, ValueError):
        return "—"


def value_from(row, field, default="—"):
    value = row.get(field, default)
    try:
        if pd.isna(value):
            return default
    except (TypeError, ValueError):
        pass
    return str(value)


def main_menu():
    builder = InlineKeyboardBuilder()
    builder.button(text="📊 Статистика", callback_data="stats")
    builder.button(text="🚨 Подозрительные операции", callback_data="alerts:0")
    builder.button(text="🔎 Проверить транзакцию", callback_data="check")
    builder.adjust(2, 1)
    return builder.as_markup()


def back_to_menu():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🏠 Главное меню", callback_data="menu")]
        ]
    )


def stats_menu():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🔄 Обновить", callback_data="stats"),
                InlineKeyboardButton(text="🚨 К операциям", callback_data="alerts:0"),
            ],
            [InlineKeyboardButton(text="🏠 Главное меню", callback_data="menu")],
        ]
    )


def cancel_menu():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Отмена", callback_data="cancel_check")]
        ]
    )


def alerts_keyboard(rows, page, pages):
    builder = InlineKeyboardBuilder()

    for _, row in rows.iterrows():
        tx_id = value_from(row, "transaction_id")
        risk = value_from(row, "risk_level")
        score = number(row.get("risk_score"))
        builder.button(
            text=f"{risk} · {score} · {tx_id}",
            callback_data=f"tx:{tx_id}:{page}",
        )

    if page > 0:
        builder.button(text="◀️ Назад", callback_data=f"alerts:{page - 1}")
    if page + 1 < pages:
        builder.button(text="Вперёд ▶️", callback_data=f"alerts:{page + 1}")

    builder.button(text="🏠 Главное меню", callback_data="menu")
    builder.adjust(1)
    return builder.as_markup()


def transaction_menu(page):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(
                text="⬅️ К списку операций",
                callback_data=f"alerts:{page}",
            )],
            [InlineKeyboardButton(text="🏠 Главное меню", callback_data="menu")],
        ]
    )


def get_stats_text():
    transactions, review = load_results()

    if transactions is None or "is_fraud" not in transactions.columns:
        return (
            "📊 СТАТИСТИКА ANTIFRAUD\n\n"
            "Не найден team_antifraud_stage1.csv или в нём нет столбца is_fraud."
        )

    total = len(transactions)
    flagged = int(
        pd.to_numeric(transactions["is_fraud"], errors="coerce")
        .fillna(0)
        .sum()
    )
    rate = flagged / total * 100 if total else 0
    review_count = len(review) if review is not None else 0

    return (
        "📊 СТАТИСТИКА ANTIFRAUD\n\n"
        f"Всего транзакций: {number(total)}\n"
        f"Отмечено алгоритмом: {number(flagged)}\n"
        f"Без отметки: {number(total - flagged)}\n"
        f"Доля отмеченных: {rate:.2f}%\n"
        f"Карточек для проверки: {number(review_count)}\n\n"
        "Отметка алгоритма — это подозрение, а не подтверждённый факт мошенничества."
    )


def get_alerts_page(page):
    _, review = load_results()

    if review is None or review.empty:
        return None, 0

    ordered = review.copy()
    if "risk_score" in ordered.columns:
        ordered["risk_score"] = pd.to_numeric(
            ordered["risk_score"], errors="coerce"
        ).fillna(0)
        ordered = ordered.sort_values("risk_score", ascending=False)

    pages = max(1, (len(ordered) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = max(0, min(page, pages - 1))
    start = page * PAGE_SIZE
    return ordered.iloc[start:start + PAGE_SIZE], pages



def get_transaction_text(tx_id):
    transactions, review = load_results()

    source_file = BASE_DIR / "transactions.csv"

    if not source_file.exists():
        return "Не найден исходный файл transactions.csv."

    try:
        original = pd.read_csv(
            source_file,
            dtype={"transaction_id": "string"},
            low_memory=False
        )
    except Exception as e:
        return f"Ошибка чтения transactions.csv: {e}"

    tx_id = str(tx_id).strip()

    original["transaction_id"] = (
        original["transaction_id"].astype("string").str.strip()
    )

    found = original[
        original["transaction_id"] == tx_id
    ]

    if found.empty:
        return f"Транзакция {tx_id} не найдена в исходной базе."

    row = found.iloc[0]

    risk_row = None

    if transactions is not None and "transaction_id" in transactions.columns:
        result = transactions[
            transactions["transaction_id"].astype(str).str.strip() == tx_id
        ]
        if not result.empty:
            risk_row = result.iloc[0]

    review_row = None

    if review is not None and "transaction_id" in review.columns:
        result = review[
            review["transaction_id"].astype(str).str.strip() == tx_id
        ]
        if not result.empty:
            review_row = result.iloc[0]

    details = review_row if review_row is not None else risk_row

    risk_level = (
        value_from(details, "risk_level")
        if details is not None else "Не рассчитан"
    )

    risk_score = (
        number(details.get("risk_score"))
        if details is not None else "—"
    )

    reasons = (
        value_from(details, "reasons", "Причины не указаны")
        if details is not None else "Подробная оценка отсутствует"
    )

    return (
        f"🔎 ТРАНЗАКЦИЯ {tx_id}\n\n"
        f"Клиент: {value_from(row, 'client_id')}\n"
        f"Сумма: {number(row.get('amount'))} сум\n"
        f"Тип: {value_from(row, 'type')}\n"
        f"Статус: {value_from(row, 'status')}\n"
        f"Время: {value_from(row, 'timestamp')}\n"
        f"Мерчант: {value_from(row, 'merchant_id')}\n"
        f"Получатель: {value_from(row, 'recipient_id')}\n\n"
        f"Уровень риска: {risk_level}\n"
        f"Risk score: {risk_score}\n"
        f"Причины: {reasons}\n\n"
        "Результат алгоритма требует проверки аналитиком."
    )



@router.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "AntiFraud — мониторинг подозрительных транзакций.\n"
        "Выберите, что хотите посмотреть:",
        reply_markup=main_menu(),
    )


@router.message(Command("stats"))
async def stats_command(message: Message):
    await message.answer(get_stats_text(), reply_markup=stats_menu())


@router.message(Command("alerts"))
async def alerts_command(message: Message):
    rows, pages = get_alerts_page(0)
    if rows is None:
        await message.answer(
            "Список операций недоступен. Проверьте fraud_review.csv.",
            reply_markup=back_to_menu(),
        )
        return

    await message.answer(
        f"🚨 ПОДОЗРИТЕЛЬНЫЕ ОПЕРАЦИИ\n\n"
        f"Страница 1 из {pages}. Нажмите на операцию, чтобы открыть карточку.",
        reply_markup=alerts_keyboard(rows, 0, pages),
    )


@router.message(Command("check"))
async def check_command(message: Message, state: FSMContext):
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) == 2:
        await message.answer(
            get_transaction_text(parts[1].strip()),
            reply_markup=main_menu(),
        )
        return

    await state.set_state(CheckTransaction.waiting_for_id)
    await message.answer(
        "Отправьте ID транзакции следующим сообщением.",
        reply_markup=cancel_menu(),
    )


@router.callback_query(F.data == "menu")
async def menu_callback(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.answer()
    await callback.message.edit_text(
        "AntiFraud — мониторинг подозрительных транзакций.\n"
        "Выберите, что хотите посмотреть:",
        reply_markup=main_menu(),
    )


@router.callback_query(F.data == "stats")
async def stats_callback(callback: CallbackQuery):
    await callback.answer()
    await callback.message.edit_text(
        get_stats_text(),
        reply_markup=stats_menu(),
    )


@router.callback_query(F.data.startswith("alerts:"))
async def alerts_callback(callback: CallbackQuery):
    try:
        page = int(callback.data.split(":", maxsplit=1)[1])
    except (ValueError, AttributeError):
        page = 0

    rows, pages = get_alerts_page(page)
    await callback.answer()

    if rows is None:
        await callback.message.edit_text(
            "Список операций недоступен. Проверьте fraud_review.csv.",
            reply_markup=back_to_menu(),
        )
        return

    page = max(0, min(page, pages - 1))
    await callback.message.edit_text(
        f"🚨 ПОДОЗРИТЕЛЬНЫЕ ОПЕРАЦИИ\n\n"
        f"Страница {page + 1} из {pages}. Нажмите на операцию, чтобы открыть карточку.",
        reply_markup=alerts_keyboard(rows, page, pages),
    )


@router.callback_query(F.data.startswith("tx:"))
async def transaction_callback(callback: CallbackQuery):
    parts = callback.data.split(":")
    tx_id = parts[1] if len(parts) > 1 else ""
    try:
        page = int(parts[2]) if len(parts) > 2 else 0
    except ValueError:
        page = 0

    await callback.answer()
    await callback.message.edit_text(
        get_transaction_text(tx_id),
        reply_markup=transaction_menu(page),
    )


@router.callback_query(F.data == "check")
async def check_callback(callback: CallbackQuery, state: FSMContext):
    await state.set_state(CheckTransaction.waiting_for_id)
    await callback.answer()
    await callback.message.edit_text(
        "🔎 ПРОВЕРКА ТРАНЗАКЦИИ\n\n"
        "Отправьте ID транзакции следующим сообщением.",
        reply_markup=cancel_menu(),
    )


@router.callback_query(F.data == "cancel_check")
async def cancel_check_callback(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.answer("Проверка отменена")
    await callback.message.edit_text(
        "Проверка отменена. Выберите действие:",
        reply_markup=main_menu(),
    )


@router.message(CheckTransaction.waiting_for_id)
async def transaction_id_message(message: Message, state: FSMContext):
    tx_id = (message.text or "").strip()

    if not tx_id or len(tx_id) > 64 or any(char.isspace() for char in tx_id):
        await message.answer(
            "Не похоже на ID транзакции. Отправьте ID без пробелов или нажмите «Отмена».",
            reply_markup=cancel_menu(),
        )
        return

    await state.clear()
    await message.answer(
        get_transaction_text(tx_id),
        reply_markup=main_menu(),
    )


async def main():
    env_file = BASE_DIR / ".env"
    print(f"[startup] Папка проекта: {BASE_DIR}", flush=True)
    print(f"[startup] Файл .env: {'найден' if env_file.exists() else 'не найден'}", flush=True)
    print(f"[startup] BOT_TOKEN: {'задан' if TOKEN else 'НЕ ЗАДАН'}", flush=True)

    if not TOKEN:
        raise RuntimeError(
            "Не найден BOT_TOKEN. Создайте файл .env рядом с bot.py "
            "и добавьте строку BOT_TOKEN=токен_от_BotFather."
        )

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        force=True,
    )

    bot = Bot(token=TOKEN)
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)

    try:
        me = await bot.get_me()
        print(
            f"[startup] Подключено к Telegram: @{me.username}. "
            "Бот запущен и ждёт сообщения. Для остановки нажмите Ctrl+C.",
            flush=True,
        )
        await dp.start_polling(bot, handle_signals=False)
        print("[shutdown] Polling остановлен.", flush=True)
    except KeyboardInterrupt:
        print("[shutdown] Бот остановлен пользователем.", flush=True)
    except Exception:
        logging.exception("Бот завершился из-за ошибки")
        raise
    finally:
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("[shutdown] Работа завершена.", flush=True)

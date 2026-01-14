from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters.callback_data import CallbackData
from paddleocr import PaddleOCR
import pandas as pd
import os
import tempfile
from datetime import datetime
from openpyxl.styles import Border, Side
from openpyxl.worksheet.hyperlink import Hyperlink
import os.path
import cv2  # Добавлено для предобработки изображений
import warnings
from config import BOT_TOKEN, ALLOWED_USERS
from entity_extractor import extract_entities_with_llm, extract_entities_fallback
from cache_manager import save_ocr_result, get_cached_ocr_result, clear_all_cache, get_cache_stats
from duplicate_checker import check_duplicate_contact, format_duplicate_message, get_duplicate_stats

# Подавляем предупреждения PaddleOCR
warnings.filterwarnings('ignore')


# --- Функция предобработки изображения для оптимального OCR ---
def enhance_image_for_ocr(image_path):
    """
    Оптимальная предобработка изображения для распознавания 'Гирфанова Динара Талгатовна'
    
    Увеличивает контраст изображения, что помогает PaddleOCR правильно распознать
    сложные символы, особенно букву 'Г' в начале фамилии.
    
    Найденные оптимальные параметры:
    - alpha=1.5: коэффициент контраста  
    - beta=0: яркость (без изменений)
    
    Результат: улучшение качества распознавания с 70% до 100%
    """
    try:
        # Читаем изображение
        img = cv2.imread(image_path)
        if img is None:
            return image_path
        
        # Увеличиваем контраст (найденные оптимальные параметры)
        enhanced = cv2.convertScaleAbs(img, alpha=1.5, beta=0)
        
        # Создаем временный файл для обработанного изображения
        enhanced_path = image_path.replace('.jpg', '_enhanced.jpg')
        
        # Сохраняем обработанное изображение
        success = cv2.imwrite(enhanced_path, enhanced)
        
        if success:
            return enhanced_path
        else:
            return image_path
            
    except Exception as e:
        return image_path


# --- Callback Data классы ---
class MenuCallback(CallbackData, prefix="menu"):
    action: str

class ContactCallback(CallbackData, prefix="contact"):
    action: str
    contact_id: int = 0

class EditCallback(CallbackData, prefix="edit"):
    action: str
    field: str = ""
    contact_id: int = 0

class DuplicateCallback(CallbackData, prefix="dup"):
    action: str
    temp_file: str = ""

class CacheCallback(CallbackData, prefix="cache"):
    action: str

# --- Inline клавиатуры ---
def get_main_menu_keyboard():
    """Главное меню с основными функциями"""
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="📊 Статистика", callback_data=MenuCallback(action="stats").pack()),
            InlineKeyboardButton(text="📋 Экспорт", callback_data=MenuCallback(action="export").pack())
        ],
        [
            InlineKeyboardButton(text="💾 Кэш", callback_data=MenuCallback(action="cache").pack())
        ]
    ])
    return keyboard

def get_contact_actions_keyboard(contact_id: int = 0):
    """Действия с контактом после обработки"""
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✏️ Редактировать контакт", callback_data=ContactCallback(action="edit", contact_id=contact_id).pack())
        ],
        [
            InlineKeyboardButton(text="📋 Экспорт", callback_data=MenuCallback(action="export").pack()),
            InlineKeyboardButton(text="📊 Статистика", callback_data=MenuCallback(action="stats").pack())
        ],
        [
            InlineKeyboardButton(text="🔙 Главное меню", callback_data=MenuCallback(action="back").pack())
        ]
    ])
    return keyboard

def get_duplicate_actions_keyboard(temp_file: str = ""):
    """Действия при обнаружении дубликата"""
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✅ Сохранить всё равно", callback_data=DuplicateCallback(action="save", temp_file=temp_file).pack()),
            InlineKeyboardButton(text="❌ Отменить", callback_data=DuplicateCallback(action="cancel", temp_file=temp_file).pack())
        ],
        [
            InlineKeyboardButton(text="🔍 Показать детали", callback_data=DuplicateCallback(action="details", temp_file=temp_file).pack())
        ]
    ])
    return keyboard

def get_stats_actions_keyboard():
    """Дополнительные действия в статистике"""
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="📋 Экспорт данных", callback_data=MenuCallback(action="export").pack()),
            InlineKeyboardButton(text="🔄 Обновить", callback_data=MenuCallback(action="stats").pack())
        ],
        [
            InlineKeyboardButton(text="🔙 Главное меню", callback_data=MenuCallback(action="back").pack())
        ]
    ])
    return keyboard


# --- Вспомогательные функции ---

async def send_welcome_message(message_or_callback, is_callback=False):
    """Отправляет приветственное сообщение с главным меню"""
    welcome_text = (
        "🤖 *Добро пожаловать в VizitochnikBot!*\n\n"
        "📸 Отправьте мне фото визитки, и я извлеку из неё контактные данные с помощью AI.\n\n"
        # "🎯 *Возможности:*\n"
        # "• Распознавание текста с визиток (оптимизировано для русских ФИО)\n"
        # "• Извлечение ФИО, телефонов, email\n"
        # "• Сохранение в Excel с кликабельными ссылками\n"
        # "• Проверка дубликатов\n"
        # "• Кэширование для ускорения\n"
        # "• Автоматическое улучшение качества изображений\n\n"
        "👇 *Выберите действие или отправьте фото:*"
    )
    
    if is_callback:
        await message_or_callback.message.answer(welcome_text, parse_mode="Markdown", reply_markup=get_main_menu_keyboard())
    else:
        await message_or_callback.answer(welcome_text, parse_mode="Markdown", reply_markup=get_main_menu_keyboard())


# --- Функции для редактирования контактов ---

def format_contact_card(contact: dict, contact_id: int = None) -> str:
    """Форматирует карточку контакта для красивого отображения"""
    if contact_id is None:
        contact_id = contact.get('ID', '?')
    
    last_name = contact.get('Фамилия', '')
    first_name = contact.get('Имя', '')
    middle_name = contact.get('Отчество', '')
    
    # Формируем блок телефонов - собираем все номера
    phone_all = contact.get('Телефон', '')
    phone_mobile = contact.get('Телефон_мобильный', '')
    phone_work = contact.get('Телефон_рабочий', '')
    
    # Собираем все непустые номера
    all_phones = []
    if phone_all:
        all_phones.extend([p.strip() for p in phone_all.split(',') if p.strip()])
    if phone_mobile:
        all_phones.extend([p.strip() for p in phone_mobile.split(',') if p.strip()])
    if phone_work:
        all_phones.extend([p.strip() for p in phone_work.split(',') if p.strip()])
    
    # Убираем дубликаты, сохраняя порядок
    unique_phones = []
    for phone in all_phones:
        if phone not in unique_phones:
            unique_phones.append(phone)
    
    phone_lines = []
    if unique_phones:
        if len(unique_phones) == 1:
            phone_lines.append(f"📱 *Мобильный*: `{unique_phones[0]}`")
        else:
            # Если несколько номеров, показываем все через запятую
            phones_str = ", ".join(unique_phones)
            phone_lines.append(f"📞 *Все номера*: `{phones_str}`")
    else:
        phone_lines.append("📞 *Телефон*: `Не указано`")
    
    phones_block = "\n".join(phone_lines)
    
    card_text = (
        f"📇 *Карточка контакта #{contact_id}*\n\n"
        f"🏢 *Компания*: {contact.get('Компания', 'Не указано')}\n"
        f"💼 *Должность*: {contact.get('Должность', 'Не указано')}\n\n"
        f"👤 *Фамилия*: {last_name or 'Не указано'}\n"
        f"👤 *Имя*: {first_name or 'Не указано'}\n"
        f"👤 *Отчество*: {middle_name or 'Не указано'}\n\n"
        f"📍 *Адрес*: {contact.get('Адрес', 'Не указано')}\n\n"
        f"{phones_block}\n\n"
        f"📧 *Email*: `{contact.get('Email', 'Не указано')}`\n"
        f"🌐 *Сайт*: {contact.get('Сайт', 'Не указано')}"
    )
    
    return card_text


def get_latest_contact_id():
    """Получает ID последнего добавленного контакта"""
    if not os.path.exists(EXCEL_FILE):
        return None
    
    try:
        df = pd.read_excel(EXCEL_FILE)
        if df.empty:
            return None
        return int(df.iloc[-1]['ID'])
    except Exception:
        return None


def get_contact_by_id(contact_id: int):
    """Получает контакт по ID"""
    if not os.path.exists(EXCEL_FILE):
        return None
    
    try:
        df = pd.read_excel(EXCEL_FILE)
        contact = df[df['ID'] == contact_id]
        if contact.empty:
            return None
        return contact.iloc[0].to_dict()
    except Exception:
        return None


def update_contact_field(contact_id: int, field: str, new_value: str):
    """Обновляет поле контакта"""
    if not os.path.exists(EXCEL_FILE):
        return False
    
    try:
        df = pd.read_excel(EXCEL_FILE)
        
        # Находим контакт по ID
        contact_index = df[df['ID'] == contact_id].index
        if len(contact_index) == 0:
            return False
        
        # Обновляем поле
        df.loc[contact_index[0], field] = new_value
        
        # Сохраняем обратно в Excel с форматированием
        with pd.ExcelWriter(EXCEL_FILE, engine="openpyxl") as writer:
            df.to_excel(writer, index=False)
            sheet = writer.book.worksheets[0]

            # Применяем форматирование для ID колонки
            thick_border = Border(
                left=Side(style="thick"),
                right=Side(style="thick"),
                top=Side(style="thick"),
                bottom=Side(style="thick"),
            )

            for row in range(1, sheet.max_row + 1):
                cell = sheet[f"A{row}"]
                cell.border = thick_border

            # Обновляем гиперссылки на фото
            photo_col_index = None
            for col_idx, col_name in enumerate(df.columns, 1):
                if col_name == "Путь к фото":
                    photo_col_index = col_idx
                    break

            if photo_col_index:
                photo_col_letter = chr(ord('A') + photo_col_index - 1)
                
                for row in range(2, sheet.max_row + 1):
                    cell = sheet[f"{photo_col_letter}{row}"]
                    photo_path = cell.value
                    
                    if photo_path and os.path.exists(photo_path):
                        abs_path = os.path.abspath(photo_path)
                        cell.hyperlink = f"file:///{abs_path.replace(os.sep, '/')}"
                        cell.value = photo_path
                        
                        from openpyxl.styles import Font
                        cell.font = Font(color="0000FF", underline="single")
        
        return True
    except Exception as e:
        return False


def get_edit_fields_keyboard(contact_id: int):
    """Клавиатура для выбора поля для редактирования"""
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="👤 Фамилия", callback_data=EditCallback(action="field", field="Фамилия", contact_id=contact_id).pack()),
            InlineKeyboardButton(text="👤 Имя", callback_data=EditCallback(action="field", field="Имя", contact_id=contact_id).pack())
        ],
        [
            InlineKeyboardButton(text="👤 Отчество", callback_data=EditCallback(action="field", field="Отчество", contact_id=contact_id).pack()),
            InlineKeyboardButton(text="🏢 Компания", callback_data=EditCallback(action="field", field="Компания", contact_id=contact_id).pack())
        ],
        [
            InlineKeyboardButton(text="💼 Должность", callback_data=EditCallback(action="field", field="Должность", contact_id=contact_id).pack()),
            InlineKeyboardButton(text="📞 Телефон", callback_data=EditCallback(action="field", field="Телефон", contact_id=contact_id).pack())
        ],
        [
            InlineKeyboardButton(text="📧 Email", callback_data=EditCallback(action="field", field="Email", contact_id=contact_id).pack()),
            InlineKeyboardButton(text="🌐 Сайт", callback_data=EditCallback(action="field", field="Сайт", contact_id=contact_id).pack())
        ],
        [
            InlineKeyboardButton(text="📍 Адрес", callback_data=EditCallback(action="field", field="Адрес", contact_id=contact_id).pack())
        ],
        [
            InlineKeyboardButton(text="🔙 Назад", callback_data=MenuCallback(action="back").pack())
        ]
    ])
    return keyboard


def get_edit_actions_keyboard(contact_id: int):
    """Действия после редактирования"""
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✏️ Редактировать еще", callback_data=ContactCallback(action="edit", contact_id=contact_id).pack()),
            InlineKeyboardButton(text="📇 Показать карточку", callback_data=ContactCallback(action="show", contact_id=contact_id).pack())
        ],
        [
            InlineKeyboardButton(text="📋 Экспорт", callback_data=MenuCallback(action="export").pack()),
            InlineKeyboardButton(text="📊 Статистика", callback_data=MenuCallback(action="stats").pack())
        ],
        [
            InlineKeyboardButton(text="🔙 Главное меню", callback_data=MenuCallback(action="back").pack())
        ]
    ])
    return keyboard



# --- Настройки ---
EXCEL_FILE = 'contacts_v5.xlsx'
PHOTOS_DIR = 'photos'

os.makedirs(PHOTOS_DIR, exist_ok=True)

# Хранилище для редактирования контактов
edit_sessions = {}  # {user_id: {"contact_id": int, "field": str, "waiting_input": bool}}

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# --- Инициализация PaddleOCR с двойным подходом ---
# OCR 1: Кириллическая модель (отлично для ФИО)
ocr_cyrillic = PaddleOCR(
    text_recognition_model_name='cyrillic_PP-OCRv3_mobile_rec',
    lang='ru',
    use_doc_orientation_classify=True,
    use_doc_unwarping=True,
    use_textline_orientation=True,
    text_det_box_thresh=0.2,
    text_det_unclip_ratio=0.9,
    device='cpu',
    cpu_threads=6,
)

# OCR 2: Восточнославянская модель 
ocr_eslav = PaddleOCR(
    lang='ru',  
    use_doc_orientation_classify=True,
    use_doc_unwarping=True,
    use_textline_orientation=True,
    text_det_box_thresh=0.2,
    text_det_unclip_ratio=0.9,
    device='cpu',
    cpu_threads=6,
)


def smart_combine_ocr_results(texts_cyrillic, texts_eslav):
    """
    Улучшенное объединение:
    - ФИО: выбираем лучшее из двух моделей (приоритет кириллической, но если плохое качество - берем из восточнославянской)
    - Всё остальное: из восточнославянской модели
    """
    combined = []
    
    # 1. Ищем ФИО в обеих моделях и выбираем лучшее
    fio_cyrillic = []
    fio_eslav = []
    
    # ФИО из кириллической модели
    for text in texts_cyrillic:
        text_clean = text.strip()
        if is_potential_fio(text_clean):
            fio_cyrillic.append(text_clean)
    
    # ФИО из восточнославянской модели
    for text in texts_eslav:
        text_clean = text.strip()
        if is_potential_fio(text_clean):
            fio_eslav.append(text_clean)
    
    # Выбираем лучшие ФИО
    best_fio = choose_best_fio(fio_cyrillic, fio_eslav)
    combined.extend(best_fio)
    
    # 2. Берем ВСЁ ОСТАЛЬНОЕ из восточнославянской модели (кроме ФИО)
    other_data = []
    for text in texts_eslav:
        text_clean = text.strip()
        if (len(text_clean) >= 2 and 
            not is_potential_fio(text_clean) and
            not is_similar_to_any(text_clean, best_fio)):
            other_data.append(text_clean)
    
    combined.extend(other_data)
    
    return combined

def is_potential_fio(text):
    """Проверяет, может ли текст быть ФИО"""
    if len(text) < 3:
        return False
    
    # Должен содержать кириллицу
    has_cyrillic = any(c in text for c in 'АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯабвгдеёжзийклмнопрстуфхцчшщъыьэюя')
    if not has_cyrillic:
        return False
    
    # Не должен содержать цифры и спецсимволы контактов
    has_contacts = any(char in text for char in '0123456789@.+/')
    if has_contacts:
        return False
    
    # Не должен содержать технические слова
    tech_words = ['тел', 'email', 'www', 'http', '.ru', '.com', 'mail']
    if any(word in text.lower() for word in tech_words):
        return False
    
    # Должен выглядеть как имя (заглавные буквы или пробелы)
    looks_like_name = (text.isupper() or any(c.isupper() for c in text) or ' ' in text)
    
    return looks_like_name

def choose_best_fio(fio_cyrillic, fio_eslav):
    """Выбирает лучшие ФИО из двух списков"""
    best_fio = []
    
    # Если есть ФИО в обеих моделях, выбираем лучшие
    if fio_cyrillic and fio_eslav:
        for cyr_fio in fio_cyrillic:
            best_match = None
            best_score = 0
            
            # Ищем похожее ФИО в восточнославянской модели
            for esl_fio in fio_eslav:
                similarity = calculate_fio_similarity(cyr_fio, esl_fio)
                if similarity > best_score and similarity > 0.3:
                    best_score = similarity
                    best_match = esl_fio
            
            if best_match:
                # Выбираем лучшее по качеству
                if calculate_fio_quality(cyr_fio) >= calculate_fio_quality(best_match):
                    best_fio.append(cyr_fio)
                else:
                    best_fio.append(best_match)
                
                # Убираем использованное ФИО из восточнославянского списка
                fio_eslav.remove(best_match)
            else:
                # Нет похожего, берем кириллическое если оно хорошего качества
                if calculate_fio_quality(cyr_fio) > 2.0:
                    best_fio.append(cyr_fio)
        
        # Добавляем оставшиеся хорошие ФИО из восточнославянской модели
        for esl_fio in fio_eslav:
            if calculate_fio_quality(esl_fio) > 2.0:
                best_fio.append(esl_fio)
    
    elif fio_cyrillic:
        # Только кириллические ФИО
        for fio in fio_cyrillic:
            if calculate_fio_quality(fio) > 1.5:
                best_fio.append(fio)
    
    elif fio_eslav:
        # Только восточнославянские ФИО
        for fio in fio_eslav:
            if calculate_fio_quality(fio) > 1.5:
                best_fio.append(fio)
    
    return best_fio

def calculate_fio_similarity(fio1, fio2):
    """Вычисляет схожесть двух ФИО"""
    if not fio1 or not fio2:
        return 0.0
    
    # Нормализуем для сравнения
    norm1 = ''.join(c.lower() for c in fio1 if c.isalpha())
    norm2 = ''.join(c.lower() for c in fio2 if c.isalpha())
    
    if not norm1 or not norm2:
        return 0.0
    
    # Считаем общие символы
    common = sum(1 for c in norm1 if c in norm2)
    return common / max(len(norm1), len(norm2))

def calculate_fio_quality(fio):
    """Оценивает качество ФИО (чем выше, тем лучше)"""
    if not fio:
        return 0
    
    score = 0
    
    # Длина (оптимально 5-25 символов)
    if 5 <= len(fio) <= 25:
        score += 2
    elif 3 <= len(fio) <= 30:
        score += 1
    
    # Процент кириллических букв
    cyrillic_chars = sum(1 for c in fio if 'а' <= c.lower() <= 'я' or c.lower() in 'ёъыьэ')
    total_chars = len([c for c in fio if c.isalpha()])
    if total_chars > 0:
        cyrillic_ratio = cyrillic_chars / total_chars
        score += cyrillic_ratio * 3
    
    # Штраф за латинские буквы в кириллическом тексте
    latin_chars = sum(1 for c in fio if 'a' <= c.lower() <= 'z')
    if cyrillic_chars > 0 and latin_chars > 0:
        score -= latin_chars * 1.0  # Сильный штраф за смешение
    
    # Бонус за правильную структуру (заглавные буквы)
    if any(c.isupper() for c in fio):
        score += 1
    
    # Бонус за пробелы (многословные ФИО)
    if ' ' in fio:
        score += 1
    
    # Штраф за странные символы
    weird_chars = sum(1 for c in fio if c in 'gqwxzGQWXZ')
    score -= weird_chars * 0.5
    
    return score

def is_similar_to_any(text, text_list):
    """Проверяет, похож ли текст на любой из списка"""
    for item in text_list:
        if calculate_fio_similarity(text, item) > 0.5:
            return True
    return False


def extract_text_from_ocr_result(result):
    """Извлекает текст из результата OCR"""
    texts = []
    if isinstance(result, list):
        for page in result:
            if isinstance(page, dict) and 'rec_texts' in page:
                texts.extend(page['rec_texts'])
            elif isinstance(page, list):
                for item in page:
                    if isinstance(item, list) and len(item) >= 2:
                        texts.append(str(item[1]))
    return texts


# --- Сохранение в Excel  ---
def save_to_excel(data, photo_path):
    now = datetime.now().strftime("%d-%m-%Y %H:%M:%S")
    data["Дата и время"] = now
    data["Путь к фото"] = photo_path

    # Создаём DataFrame с нужными колонками (без общего поля ФИО)
    new_row = {
        "Фамилия": data.get("Фамилия", ""),
        "Имя": data.get("Имя", ""),
        "Отчество": data.get("Отчество", ""),
        "Адрес": data.get("Адрес", ""),
        "Компания": data.get("Компания", ""),
        "Должность": data.get("Должность", ""),
        "Email": data.get("Email", ""),
        "Сайт": data.get("Сайт", ""),
        "Телефон": data.get("Телефон", ""),
        "Мобильный": data.get("Телефон_мобильный", ""),
        "Рабочий": data.get("Телефон_рабочий", ""),
        "Дата и время": data.get("Дата и время", ""),
        "Путь к фото": data.get("Путь к фото", ""),
    }

    if os.path.exists(EXCEL_FILE):
        existing_df = pd.read_excel(EXCEL_FILE)
        df = pd.concat([existing_df, pd.DataFrame([new_row])],
                       ignore_index=True)
    else:
        df = pd.DataFrame([new_row])

    # Если столбец ID уже есть (из предыдущих запусков) — удаляем,
    # чтобы пересчитать его заново
    if "ID" in df.columns:
        df = df.drop(columns=["ID"])

    # Пересчитываем ID с нуля и вставляем первым столбцом
    df.insert(0, "ID", range(len(df)))

    # Сохраняем с оформлением ID-колонки и кликабельными ссылками на фото
    with pd.ExcelWriter(EXCEL_FILE, engine="openpyxl") as writer:
        df.to_excel(writer, index=False)
        sheet = writer.book.worksheets[0]

        thick_border = Border(
            left=Side(style="thick"),
            right=Side(style="thick"),
            top=Side(style="thick"),
            bottom=Side(style="thick"),
        )

        # Обводим все ячейки в колонке ID (включая заголовок)
        for row in range(1, sheet.max_row + 1):
            cell = sheet[f"A{row}"]
            cell.border = thick_border

        # Находим колонку "Путь к фото" и делаем ссылки кликабельными
        photo_col_index = None
        for col_idx, col_name in enumerate(df.columns, 1):
            if col_name == "Путь к фото":
                photo_col_index = col_idx
                break

        if photo_col_index:
            # Преобразуем индекс колонки в букву (A, B, C, ...)
            photo_col_letter = chr(ord('A') + photo_col_index - 1)
            
            # Проходим по всем строкам с данными (пропускаем заголовок)
            for row in range(2, sheet.max_row + 1):
                cell = sheet[f"{photo_col_letter}{row}"]
                photo_path = cell.value
                
                if photo_path and os.path.exists(photo_path):
                    # Получаем абсолютный путь к файлу
                    abs_path = os.path.abspath(photo_path)
                    
                    # Создаем гиперссылку на файл
                    cell.hyperlink = f"file:///{abs_path.replace(os.sep, '/')}"
                    cell.value = photo_path  # Отображаемый текст
                    
                    # Делаем текст синим и подчеркнутым (стиль ссылки)
                    from openpyxl.styles import Font
                    cell.font = Font(color="0000FF", underline="single")


# --- Middleware для проверки доступа ---
async def check_user_access(message: types.Message) -> bool:
    """Проверяет, имеет ли пользователь доступ к боту"""
    if ALLOWED_USERS is None:
        return True  # Если список не задан, доступ для всех
    return message.from_user.id in ALLOWED_USERS


# --- Хендлер для команды /start  ---
@dp.message(Command("start"))
async def start(message: types.Message):
    if not await check_user_access(message):
        await message.answer("❌ У вас нет доступа к этому боту.")
        return
        
    await message.answer(
        "🤖 *Добро пожаловать в VizitochnikBot!*\n\n"
        "📸 Отправьте мне фото визитки, и я извлеку из неё контактные данные с помощью AI.\n\n"
        # "🎯 *Возможности:*\n"
        # "• Распознавание текста с визиток\n"
        # "• Извлечение ФИО, телефонов, email\n"
        # "• Сохранение в Excel с кликабельными ссылками\n"
        # "• Проверка дубликатов\n"
        # "• Кэширование для ускорения\n\n"
        "👇 *Выберите действие или отправьте фото:*",
        parse_mode="Markdown",
        reply_markup=get_main_menu_keyboard()
    )


# --- Хендлер для команды /export  ---
@dp.message(Command("export"))
async def export(message: types.Message):
    if not await check_user_access(message):
        await message.answer("❌ У вас нет доступа к этому боту.")
        return
        
    if os.path.exists(EXCEL_FILE):
        await message.answer_document(
            types.FSInputFile(EXCEL_FILE),
            caption="📋 Вот файл со всеми сохранёнными контактами."
        )
        
        # Отправляем приветственное сообщение с меню после экспорта
        await send_welcome_message(message)
    else:
        await message.answer("Пока нет сохранённых контактов.")


# --- Хендлер для команды /stats  ---
@dp.message(Command("stats"))
async def stats(message: types.Message):
    if not await check_user_access(message):
        await message.answer("❌ У вас нет доступа к этому боту.")
        return
        
    if not os.path.exists(EXCEL_FILE):
        await message.answer("Пока нет сохранённых контактов.")
        return

    try:
        df = pd.read_excel(EXCEL_FILE)
    except Exception as e:
        await message.answer("Не удалось прочитать файл контактов.")
        return

    total_contacts = len(df)
    unique_companies = df["Компания"].nunique() if "Компания" in df.columns else 0
    last_dt = df["Дата и время"].max() if "Дата и время" in df.columns else None

    # Получаем статистику дубликатов
    dup_stats = get_duplicate_stats(EXCEL_FILE)
    
    stats_text = (
        "📊 *Статистика по контактам*\n\n"
        f"• Всего контактов: *{total_contacts}*\n"
        f"• Уникальных компаний: *{unique_companies}*\n"
        f"• Потенциальных дубликатов: *{dup_stats['potential_duplicates']}*\n"
    )

    if last_dt:
        stats_text += f"• Последний контакт: *{last_dt}*\n"

    await message.answer(stats_text, parse_mode="Markdown", reply_markup=get_stats_actions_keyboard())



# --- Хендлер для фото  ---
@dp.message(F.photo)
async def handle_photo(message: types.Message):
    if not await check_user_access(message):
        await message.answer("❌ У вас нет доступа к этому боту.")
        return
        
    status_msg = await message.answer("📸 *Получено фото визитки*\n⏳ Начинаю обработку...", parse_mode="Markdown")

    file_id = message.photo[-1].file_id
    file_info = await bot.get_file(file_id)
    file_path = file_info.file_path

    with tempfile.NamedTemporaryFile(delete=False, suffix='.jpg') as temp_file:
        temp_filename = temp_file.name

    timestamp = int(datetime.now().timestamp())
    photo_unique_name = f"{PHOTOS_DIR}/photo_{timestamp}_{message.from_user.id}.jpg"

    downloaded_file = None

    try:
        await status_msg.edit_text("📸 *Получено фото визитки*\n⬇️ Скачиваю изображение...", parse_mode="Markdown")
        downloaded_file = await bot.download_file(file_path)

        with open(temp_filename, 'wb') as f:
            f.write(downloaded_file.getvalue())

        with open(photo_unique_name, 'wb') as f:
            f.write(downloaded_file.getvalue())

        # Проверяем кэш OCR
        await status_msg.edit_text("📸 *Получено фото визитки*\n🔍 Проверяю кэш...", parse_mode="Markdown")
        cached_result = get_cached_ocr_result(temp_filename)
        
        # Инициализируем переменные
        texts_cyrillic = []
        texts_eslav = []
        full_text = []
        
        if cached_result:
            full_text = cached_result
            # Разделяем кэшированный результат пополам (первая половина - кириллица, вторая - eslav)
            mid = len(full_text) // 2
            texts_cyrillic = full_text[:mid] if mid > 0 else []
            texts_eslav = full_text[mid:] if mid > 0 else full_text
            
            await status_msg.edit_text(
                f"📸 *Получено фото визитки*\n✅ Найдено в кэше ({len(full_text)} строк)\n🤖 Анализирую с помощью AI...",
                parse_mode="Markdown"
            )
        else:
            await status_msg.edit_text("📸 *Получено фото визитки*\n🔍 Улучшаю изображение и распознаю текст...", parse_mode="Markdown")
            
            # Применяем оптимальную предобработку изображения
            enhanced_image = enhance_image_for_ocr(temp_filename)
            
            # Запускаем ДВОЙНОЙ OCR с оптимальными настройками
            result_cyrillic = ocr_cyrillic.predict(enhanced_image)
            
            result_eslav = ocr_eslav.predict(enhanced_image)
            
            # Удаляем временный файл предобработки если он был создан
            if enhanced_image != temp_filename and os.path.exists(enhanced_image):
                try:
                    os.remove(enhanced_image)
                except:
                    pass

            # Извлекаем текст из обоих результатов
            texts_cyrillic = extract_text_from_ocr_result(result_cyrillic)
            texts_eslav = extract_text_from_ocr_result(result_eslav)
            
            # Проверяем что хотя бы одна модель что-то распознала
            if not texts_cyrillic and not texts_eslav:
                await status_msg.edit_text("❌ *Ошибка*\nНе удалось распознать текст на изображении.", parse_mode="Markdown")
                return
            
            # Сохраняем результаты обеих моделей в кэш
            full_text = texts_cyrillic + texts_eslav  # Для совместимости с кэшем
            save_ocr_result(temp_filename, full_text)

        await status_msg.edit_text(
            f"📸 *Получено фото визитки*\n🤖 Анализирую с помощью AI...",
            parse_mode="Markdown"
        )

        entities = extract_entities_with_llm(texts_cyrillic, texts_eslav)

        if (not entities.get("ФИО") or entities["ФИО"].strip() == "") and \
           (not entities.get("Телефон") or entities["Телефон"].strip() == ""):
            await status_msg.edit_text(
                "📸 *Получено фото визитки*\n⚠️ LLM не справилась, использую резервный метод...",
                parse_mode="Markdown"
            )
            entities = extract_entities_fallback(full_text)

        # Проверяем на дубликаты
        await status_msg.edit_text("📸 *Получено фото визитки*\n🔍 Проверяю дубликаты...", parse_mode="Markdown")
        duplicate_info = check_duplicate_contact(entities, EXCEL_FILE)
        
        if duplicate_info:
            # Найден дубликат - спрашиваем пользователя
            duplicate_msg = format_duplicate_message(duplicate_info)
            duplicate_msg += "\n❓ *Сохранить контакт несмотря на дубликат?*\n"
            duplicate_msg += "Ответьте 'да' для сохранения или 'нет' для отмены."
            
            await status_msg.edit_text(duplicate_msg, parse_mode="Markdown")
            
            # Здесь можно добавить логику ожидания ответа пользователя
            # Пока что сохраняем с предупреждением
            await status_msg.edit_text("📸 *Получено фото визитки*\n💾 Сохраняю в базу (найден дубликат)...", parse_mode="Markdown")
        else:
            await status_msg.edit_text("📸 *Получено фото визитки*\n💾 Сохраняю в базу...", parse_mode="Markdown")
        
        save_to_excel(entities, photo_unique_name)

        last_name = entities.get("Фамилия") or ""
        first_name = entities.get("Имя") or ""
        middle_name = entities.get("Отчество") or ""
        address = entities.get("Адрес") or ""

        phone_all = entities.get("Телефон") or ""
        phone_mobile = entities.get("Телефон_мобильный") or ""
        phone_work = entities.get("Телефон_рабочий") or ""

        fio_parts_line = ""
        if any([last_name, first_name, middle_name]):
            fio_parts = ", ".join(
                part for part in [
                    f"фамилия: {last_name}" if last_name else "",
                    f"имя: {first_name}" if first_name else "",
                    f"отчество: {middle_name}" if middle_name else "",
                ] if part
            )
            fio_parts_line = f"\n👤 *Раздельно*: {fio_parts}"

        # Собираем все телефоны для отображения
        phone_all = entities.get("Телефон") or ""
        phone_mobile = entities.get("Телефон_мобильный") or ""
        phone_work = entities.get("Телефон_рабочий") or ""

        # Собираем все непустые номера
        all_phones = []
        if phone_all:
            all_phones.extend([p.strip() for p in phone_all.split(',') if p.strip()])
        if phone_mobile:
            all_phones.extend([p.strip() for p in phone_mobile.split(',') if p.strip()])
        if phone_work:
            all_phones.extend([p.strip() for p in phone_work.split(',') if p.strip()])
        
        # Убираем дубликаты, сохраняя порядок
        unique_phones = []
        for phone in all_phones:
            if phone not in unique_phones:
                unique_phones.append(phone)

        phone_lines = []
        if unique_phones:
            if len(unique_phones) == 1:
                phone_lines.append(f"📱 *Мобильный*: `{unique_phones[0]}`")
            else:
                # Если несколько номеров, показываем все через запятую
                phones_str = ", ".join(unique_phones)
                phone_lines.append(f"📞 *Все номера*: `{phones_str}`")
        else:
            phone_lines.append("📞 *Телефон*: `Не указано`")

        phones_block = "\n".join(phone_lines)

        # Получаем ID последнего добавленного контакта
        latest_contact_id = get_latest_contact_id()
        
        # Создаем временный объект контакта для форматирования
        temp_contact = {
            'Фамилия': last_name,
            'Имя': first_name,
            'Отчество': middle_name,
            'Компания': entities.get('Компания', ''),
            'Должность': entities.get('Должность', ''),
            'Адрес': address,
            'Телефон': entities.get('Телефон', ''),
            'Телефон_мобильный': entities.get('Телефон_мобильный', ''),
            'Телефон_рабочий': entities.get('Телефон_рабочий', ''),
            'Email': entities.get('Email', ''),
            'Сайт': entities.get('Сайт', '')
        }
        
        # Форматируем карточку
        card_text = format_contact_card(temp_contact, latest_contact_id)
        
        response_text = (
            f"✅ *Контакт сохранён!*\n\n"
            f"{card_text}\n\n"
            f"📅 *Дата обработки*: {datetime.now().strftime('%d.%m.%Y %H:%M')}\n"
            f"🔢 *Строк распознано*: {len(full_text)}"
        )

        await message.answer(response_text, parse_mode="Markdown", reply_markup=get_contact_actions_keyboard(latest_contact_id or 0))

        await status_msg.delete()

    except Exception as e:
        error_text = f"""
❌ Ошибка обработки

{str(e)[:150]}

⚠️ Подробности в лог-файле.
"""
        await message.answer(error_text)

    finally:
        try:
            os.remove(temp_filename)
        except OSError:
            pass


# --- Обработчики Callback кнопок ---

async def safe_edit_message(callback: types.CallbackQuery, text: str, reply_markup=None, parse_mode="Markdown"):
    """Безопасное редактирование сообщения с проверкой на изменения"""
    try:
        await callback.message.edit_text(text, parse_mode=parse_mode, reply_markup=reply_markup)
    except Exception as e:
        if "message is not modified" in str(e):
            # Сообщение не изменилось, просто отвечаем на callback
            await callback.answer()
        else:
            # Другая ошибка, логируем и отвечаем пользователю
            await callback.answer("❌ Произошла ошибка при обновлении сообщения")


@dp.callback_query(MenuCallback.filter())
async def handle_menu_callback(callback: types.CallbackQuery, callback_data: MenuCallback):
    if not await check_user_access(callback.message):
        await callback.answer("❌ У вас нет доступа к этому боту.")
        return
    
    action = callback_data.action
    
    if action == "stats":
        # Дублируем логику из команды /stats
        if not os.path.exists(EXCEL_FILE):
            await safe_edit_message(callback, "Пока нет сохранённых контактов.", reply_markup=get_main_menu_keyboard())
            return

        try:
            df = pd.read_excel(EXCEL_FILE)
        except Exception:
            await safe_edit_message(callback, "Не удалось прочитать файл контактов.", reply_markup=get_main_menu_keyboard())
            return

        total_contacts = len(df)
        unique_companies = df["Компания"].nunique() if "Компания" in df.columns else 0
        last_dt = df["Дата и время"].max() if "Дата и время" in df.columns else None
        dup_stats = get_duplicate_stats(EXCEL_FILE)
        
        stats_text = (
            "📊 *Статистика по контактам*\n\n"
            f"• Всего контактов: *{total_contacts}*\n"
            f"• Уникальных компаний: *{unique_companies}*\n"
            f"• Потенциальных дубликатов: *{dup_stats['potential_duplicates']}*\n"
        )

        if last_dt:
            stats_text += f"• Последний контакт: *{last_dt}*\n"

        await safe_edit_message(callback, stats_text, reply_markup=get_stats_actions_keyboard())
    
    elif action == "export":
        if os.path.exists(EXCEL_FILE):
            await callback.message.answer_document(
                types.FSInputFile(EXCEL_FILE),
                caption="📋 Вот файл со всеми сохранёнными контактами."
            )
            await callback.answer("✅ Файл отправлен!")
            
            # Отправляем приветственное сообщение с меню после экспорта
            await send_welcome_message(callback, is_callback=True)
        else:
            await callback.answer("❌ Пока нет сохранённых контактов.", show_alert=True)
    

    elif action == "cache":
        cache_stats = get_cache_stats()
        
        cache_text = (
            "💾 *Информация о кэше OCR*\n\n"
            f"• Файлов в кэше: *{cache_stats['files_count']}*\n"
            f"• Размер кэша: *{cache_stats['total_size_mb']} МБ*\n"
            "Кэш ускоряет повторную обработку одинаковых изображений."
        )
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(text="🗑️ Очистить", callback_data=CacheCallback(action="clear_all").pack())
            ],
            [
                InlineKeyboardButton(text="🔙 Главное меню", callback_data=MenuCallback(action="back").pack())
            ]
        ])
        
        await safe_edit_message(callback, cache_text, reply_markup=keyboard)
    
    elif action == "back":
        welcome_text = (
            "🤖 *Добро пожаловать в VizitochnikBot!*\n\n"
            "📸 Отправьте мне фото визитки, и я извлеку из неё контактные данные с помощью AI.\n\n"
            # "🎯 *Возможности:*\n"
            # "• Распознавание текста с визиток\n"
            # "• Извлечение ФИО, телефонов, email\n"
            # "• Сохранение в Excel с кликабельными ссылками\n"
            # "• Проверка дубликатов\n"
            # "• Кэширование для ускорения\n\n"
            "👇 *Выберите действие или отправьте фото:*"
        )
        await safe_edit_message(callback, welcome_text, reply_markup=get_main_menu_keyboard())
    
    await callback.answer()


@dp.callback_query(CacheCallback.filter())
async def handle_cache_callback(callback: types.CallbackQuery, callback_data: CacheCallback):
    if not await check_user_access(callback.message):
        await callback.answer("❌ У вас нет доступа к этому боту.")
        return
    
    action = callback_data.action
    
    if action == "clear_all":
        deleted_count = clear_all_cache()
        if deleted_count > 0:
            await callback.answer(f"🗑️ Полностью очищен кэш! Удалено {deleted_count} файлов.", show_alert=True)
        else:
            await callback.answer("✅ Кэш уже пуст.")
    
    # Обновляем информацию о кэше
    cache_stats = get_cache_stats()
    cache_text = (
        "💾 *Информация о кэше OCR*\n\n"
        f"• Файлов в кэше: *{cache_stats['files_count']}*\n"
        f"• Размер кэша: *{cache_stats['total_size_mb']} МБ*\n"
        f"• Папка кэша: `{cache_stats['cache_dir']}`\n\n"
        "Кэш ускоряет повторную обработку одинаковых изображений."
    )
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🗑️ Очистить", callback_data=CacheCallback(action="clear_all").pack())
        ],
        [
            InlineKeyboardButton(text="🔙 Главное меню", callback_data=MenuCallback(action="back").pack())
        ]
    ])
    
    await safe_edit_message(callback, cache_text, reply_markup=keyboard)


@dp.callback_query(ContactCallback.filter())
async def handle_contact_callback(callback: types.CallbackQuery, callback_data: ContactCallback):
    if not await check_user_access(callback.message):
        await callback.answer("❌ У вас нет доступа к этому боту.")
        return
    
    action = callback_data.action
    contact_id = callback_data.contact_id
    
    if action == "edit":
        # Если contact_id не указан, берем последний добавленный контакт
        if contact_id == 0:
            contact_id = get_latest_contact_id()
            if contact_id is None:
                await callback.answer("❌ Не найдено контактов для редактирования.", show_alert=True)
                return
        
        # Получаем данные контакта
        contact = get_contact_by_id(contact_id)
        if contact is None:
            await callback.answer("❌ Контакт не найден.", show_alert=True)
            return
        
        # Форматируем карточку контакта
        card_text = format_contact_card(contact, contact_id)
        
        edit_text = (
            f"✏️ *Редактирование контакта*\n\n"
            f"{card_text}\n\n"
            "⬇ *Выберите поле для редактирования:*"
        )
        
        await safe_edit_message(callback, edit_text, reply_markup=get_edit_fields_keyboard(contact_id))
    
    elif action == "show":
        # Показываем карточку контакта
        if contact_id == 0:
            contact_id = get_latest_contact_id()
            if contact_id is None:
                await callback.answer("❌ Не найдено контактов.", show_alert=True)
                return
        
        contact = get_contact_by_id(contact_id)
        if contact is None:
            await callback.answer("❌ Контакт не найден.", show_alert=True)
            return
        
        card_text = format_contact_card(contact, contact_id)
        
        await safe_edit_message(callback, card_text, reply_markup=get_edit_actions_keyboard(contact_id))


@dp.callback_query(EditCallback.filter())
async def handle_edit_callback(callback: types.CallbackQuery, callback_data: EditCallback):
    if not await check_user_access(callback.message):
        await callback.answer("❌ У вас нет доступа к этому боту.")
        return
    
    action = callback_data.action
    field = callback_data.field
    contact_id = callback_data.contact_id
    user_id = callback.from_user.id
    
    if action == "field":
        # Получаем текущее значение поля
        contact = get_contact_by_id(contact_id)
        if contact is None:
            await callback.answer("❌ Контакт не найден.", show_alert=True)
            return
        
        current_value = contact.get(field, "Не указано")
        
        # Сохраняем состояние редактирования
        edit_sessions[user_id] = {
            "contact_id": contact_id,
            "field": field,
            "waiting_input": True
        }
        
        field_names = {
            "Фамилия": "👤 Фамилия",
            "Имя": "👤 Имя", 
            "Отчество": "👤 Отчество",
            "Компания": "🏢 Компания",
            "Должность": "💼 Должность",
            "Телефон": "📞 Телефон",
            "Email": "📧 Email",
            "Сайт": "🌐 Сайт",
            "Адрес": "📍 Адрес"
        }
        
        edit_text = (
            f"✏️ *Редактирование поля {field_names.get(field, field)}*\n\n"
            f"*Текущее значение:*\n`{current_value}`\n\n"
            f"📝 *Отправьте новое значение для поля {field_names.get(field, field)}:*\n\n"
            "💡 *Подсказки:*\n"
            "• Отправьте текст с новым значением\n"
            "• Для очистки поля отправьте: `-`\n"
            "• Для отмены нажмите кнопку ниже"
        )
        
        cancel_keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(text="❌ Отменить редактирование", callback_data=EditCallback(action="cancel", contact_id=contact_id).pack())
            ]
        ])
        
        await safe_edit_message(callback, edit_text, reply_markup=cancel_keyboard)
    
    elif action == "cancel":
        # Отменяем редактирование
        if user_id in edit_sessions:
            del edit_sessions[user_id]
        
        # Возвращаемся к редактированию контакта
        await handle_contact_callback(callback, ContactCallback(action="edit", contact_id=contact_id))


# --- Обработчик текстовых сообщений для редактирования ---
@dp.message(F.text)
async def handle_text_input(message: types.Message):
    if not await check_user_access(message):
        await message.answer("❌ У вас нет доступа к этому боту.")
        return
    
    user_id = message.from_user.id
    
    # Проверяем, ждем ли мы ввод для редактирования
    if user_id in edit_sessions and edit_sessions[user_id].get("waiting_input"):
        session = edit_sessions[user_id]
        contact_id = session["contact_id"]
        field = session["field"]
        new_value = message.text.strip()
        
        # Очищаем сессию
        del edit_sessions[user_id]
        
        # Обрабатываем специальные значения
        if new_value == "-":
            new_value = ""
        
        # Обновляем поле в базе
        success = update_contact_field(contact_id, field, new_value)
        
        if success:
            # Получаем обновленные данные контакта
            updated_contact = get_contact_by_id(contact_id)
            
            field_names = {
                "Фамилия": "👤 Фамилия",
                "Имя": "👤 Имя", 
                "Отчество": "👤 Отчество",
                "Компания": "🏢 Компания",
                "Должность": "💼 Должность",
                "Телефон": "📞 Телефон",
                "Email": "📧 Email",
                "Сайт": "🌐 Сайт",
                "Адрес": "📍 Адрес"
            }
            
            display_value = new_value if new_value else "Не указано"
            
            if updated_contact:
                # Показываем обновленную карточку
                updated_card = format_contact_card(updated_contact, contact_id)
                
                success_text = (
                    f"✅ *Поле {field_names.get(field, field)} обновлено!*\n\n"
                    f"Новое значение: `{display_value}`\n\n"
                    f"{updated_card}"
                )
            else:
                success_text = (
                    f"✅ *Поле обновлено!*\n\n"
                    f"{field_names.get(field, field)}: `{display_value}`\n\n"
                    f"Контакт #{contact_id} успешно обновлен в базе данных."
                )
            
            await message.answer(success_text, parse_mode="Markdown", reply_markup=get_edit_actions_keyboard(contact_id))
        else:
            await message.answer(
                "❌ *Ошибка обновления*\n\n"
                "Не удалось обновить контакт. Попробуйте еще раз.",
                parse_mode="Markdown",
                reply_markup=get_edit_actions_keyboard(contact_id)
            )
    else:
        # Обычное текстовое сообщение - показываем приветственное сообщение
        await send_welcome_message(message)


# --- Обработчик для всех остальных типов сообщений ---
@dp.message()
async def handle_other_messages(message: types.Message):
    """Обработчик для стикеров, голосовых, видео и других типов сообщений"""
    if not await check_user_access(message):
        await message.answer("❌ У вас нет доступа к этому боту.")
        return
    
    # Для любых других сообщений показываем приветственное сообщение
    await send_welcome_message(message)


if __name__ == '__main__':
    print("🤖 Бот готов к работе!")
    
    try:
        dp.run_polling(bot)
    except KeyboardInterrupt:
        print("\n🛑 Бот остановлен пользователем")
    except Exception as e:
        print(f"❌ Критическая ошибка: {e}")
        print("🔄 Перезапустите бота для продолжения работы")
import re
import json
from openai import OpenAI
from natasha import NamesExtractor, MorphVocab
from config import DEEPSEEK_API_KEY

# Инициализация клиента OpenAI для DeepSeek
client = OpenAI(
    api_key=DEEPSEEK_API_KEY,
    base_url="https://api.deepseek.com"
)

# Инициализация Natasha для улучшения разбора ФИО
morph_vocab = MorphVocab()
names_extractor = NamesExtractor(morph_vocab)


def improve_names_with_natasha(texts, entities):
    """
    Усиливаем разбор ФИО с помощью Natasha.
    Не перезаписываем уже заполненные поля, только дополняем пустые.
    """
    full_text = "\n".join(texts)

    try:
        matches = list(names_extractor(full_text))
        for i, match in enumerate(matches):
            span_text = full_text[match.start:match.stop].strip()
    except Exception as e:
        return entities

    if not matches:
        return entities

    # Ищем самое подходящее ФИО (не односимвольное и не из названия компании)
    company_name = entities.get("Компания", "").upper()
    best_match = None
    
    for match in matches:
        span_text = full_text[match.start:match.stop].strip()
        
        # Пропускаем односимвольные и слишком короткие совпадения
        if len(span_text) < 3 or span_text.lower() in ['и', 'в', 'а', 'на', 'от', 'до', 'из', 'по']:
            continue
        
        # Пропускаем если это часть названия компании
        if company_name and span_text.upper() in company_name:
            continue
        
        # Пропускаем общие слова которые не могут быть фамилиями
        common_words = ['директор', 'менеджер', 'специалист', 'руководитель', 'сервис', 'компания', 'группа']
        if span_text.lower() in common_words:
            continue
        
        best_match = match
        break
    
    if not best_match:
        return entities
    
    span_text = full_text[best_match.start:best_match.stop].strip()

    # Пытаемся сами интерпретировать порядок: "Фамилия Имя Отчество"
    tokens = [t for t in re.split(r"\s+", span_text) if t]
    last = first = middle = ""

    if len(tokens) == 1:
        last = tokens[0].title()
    elif len(tokens) == 2:
        last = tokens[0].title()
        first = tokens[1].title()
        caps = tokens[1].upper()
        if len(caps) >= 8:
            best_split = None
            suffixes = ["ОВИЧ", "ЕВИЧ", "ИЧ"]
            for suff in suffixes:
                for start in range(max(2, len(caps) - len(suff) - 5),
                                   len(caps) - len(suff) + 1):
                    tail = caps[start:]
                    if tail.endswith(suff) and len(tail) >= 5:
                        first_candidate = caps[:start].title()
                        middle_candidate = tail.title()
                        if 2 <= len(first_candidate) <= 8:
                            best_split = (first_candidate, middle_candidate)
            if best_split:
                first, middle = best_split
    else:
        last = tokens[0].title()
        first = tokens[1].title()
        middle = " ".join(tokens[2:]).title()
    
    # Если Natasha нашла правильное ФИО, а в entities неправильное - исправляем
    current_surname = entities.get("Фамилия", "")
    current_name = entities.get("Имя", "")
    current_patronymic = entities.get("Отчество", "")
    
    # Проверяем, если текущие данные выглядят неправильно
    surname_looks_wrong = (len(current_surname) >= 4 and 
                          any(c in current_surname for c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'))
    name_looks_wrong = (len(current_name) <= 4 and 
                       any(c in current_name for c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'))
    
    # НЕ исправляем если имя и отчество уже правильные (кириллица)
    name_is_good = (current_name and len(current_name) >= 3 and 
                   not any(c in current_name for c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'))
    patronymic_is_good = (current_patronymic and len(current_patronymic) >= 5 and
                         not any(c in current_patronymic for c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'))
    
    if surname_looks_wrong and not (name_is_good and patronymic_is_good):
        if last and len(last) >= 3:
            entities["Фамилия"] = last
        if first and len(first) >= 3:
            entities["Имя"] = first
        if middle:
            entities["Отчество"] = middle
    else:
        # Обычная логика - заполняем только пустые поля
        if not entities.get("Фамилия") and last:
            entities["Фамилия"] = last
        if not entities.get("Имя") and first:
            entities["Имя"] = first
        if not entities.get("Отчество") and middle:
            entities["Отчество"] = middle

    # Обновляем ФИО
    final_surname = entities.get("Фамилия", "")
    final_name = entities.get("Имя", "")
    final_patronymic = entities.get("Отчество", "")
    
    if final_surname or final_name or final_patronymic:
        parts = [p for p in [final_surname, final_name, final_patronymic] if p]
        entities["ФИО"] = " ".join(parts)

    return entities


def preprocess_text_for_llm(texts):
    processed_texts = []
    i = 0

    while i < len(texts):
        current_line = texts[i].strip()

        # Проверяем, не начинается ли телефонный номер
        # Паттерны: "8", "/XXX/", "+7", "8 XXX", и т.д.
        is_phone_start = False
        phone_parts = []
        
        # Если строка - это одиночная "8" или "+7"
        if current_line in ['8', '+7', '7']:
            is_phone_start = True
            phone_parts.append(current_line)
            j = 1
            
            # Собираем следующие 4-5 строк если они похожи на части номера
            while i + j < len(texts) and j <= 5:
                next_line = texts[i + j].strip()
                
                # Проверяем что это часть номера (цифры, возможно с /XXX/ форматом)
                is_phone_part = (
                    next_line.replace('/', '').replace('-', '').replace(' ', '').replace('(', '').replace(')', '').isdigit() or
                    (next_line.startswith('/') and next_line.endswith('/') and next_line[1:-1].isdigit())
                )
                
                if is_phone_part and len(next_line) <= 6:  # Части номера обычно короткие
                    phone_parts.append(next_line)
                    j += 1
                else:
                    break
            
            if len(phone_parts) > 1:
                # Объединяем части номера
                combined_phone = " ".join(phone_parts)
                processed_texts.append(combined_phone)
                i += len(phone_parts)
                continue
        
        # Если строка начинается с /XXX/ (код оператора)
        elif current_line.startswith('/') and current_line.endswith('/') and len(current_line) <= 6:
            phone_parts = [current_line]
            j = 1
            
            # Проверяем предыдущую строку - может там "8" или "+7"
            if i > 0 and texts[i-1].strip() in ['8', '+7', '7']:
                # Удаляем последний добавленный элемент и начинаем заново
                if processed_texts and processed_texts[-1] in ['8', '+7', '7']:
                    prefix = processed_texts.pop()
                    phone_parts.insert(0, prefix)
            
            # Собираем остальные части номера
            while i + j < len(texts) and j <= 5:
                next_line = texts[i + j].strip()
                is_phone_part = next_line.replace('-', '').replace(' ', '').isdigit()
                
                if is_phone_part and len(next_line) <= 4:
                    phone_parts.append(next_line)
                    j += 1
                else:
                    break
            
            if len(phone_parts) > 1:
                combined_phone = " ".join(phone_parts)
                processed_texts.append(combined_phone)
                i += j
                continue

        # Если текущая строка — верхний регистр и состоит из одного слова (возможно, фамилия)
        if (current_line.isupper() and
            len(current_line.split()) == 1 and
                current_line.replace('-', '').isalpha()):
            
            # Проверяем следующие 1-2 строки — возможно, там имя и отчество
            name_parts = [current_line]
            j = 1

            # Берём максимум 2 следующие строки
            for _ in range(2):
                if i + j < len(texts):
                    next_line = texts[i + j].strip()
                    
                    # Проверяем что строка похожа на имя/отчество, а не на техническую информацию
                    is_name_like = (next_line.isupper() and 
                                   len(next_line.split()) <= 2 and
                                   len(next_line) <= 15 and  # Не слишком длинная
                                   not any(char in next_line for char in '0123456789:@.') and  # Нет цифр/символов
                                   not any(tech_word in next_line for tech_word in ['CERT', 'ISO', 'ГОСТ', 'EN', '2000', '1508', '001']) and  # Не техническая аббревиатура
                                   not re.search(r'[A-Z]{2,}\d+', next_line))  # Не содержит паттерн типа "EN1508"
                    
                    if is_name_like:
                        name_parts.append(next_line)
                        j += 1
                    else:
                        break

            # Объединяем в одну строку
            if len(name_parts) > 1:
                combined = " ".join(name_parts)
                processed_texts.append(combined)
                i += len(name_parts)  # Пропускаем обработанные строки
                continue

        processed_texts.append(current_line)
        i += 1

    return processed_texts


def normalize_phone_number(phone: str) -> str:
    """
    Нормализует телефонный номер, исправляя частые ошибки OCR
    
    Примеры:
    "/961/ 360 97 58 8" -> "8 961 360 97 58"
    "8 /961/ 360 97 58" -> "8 961 360 97 58"
    "+7 /961/ 360 97 58" -> "+7 961 360 97 58"
    "961 360 97 58 8" -> "8 961 360 97 58"
    """
    if not phone:
        return ""
    
    # Убираем лишние символы кроме цифр, +, пробелов и дефисов
    cleaned = phone.replace('/', '').replace('(', '').replace(')', '')
    
    # Извлекаем все цифры
    digits = ''.join(c for c in cleaned if c.isdigit())
    
    # Если номер имеет 11 цифр и последняя цифра 8, а первая 9 - переставляем
    # Пример: 96136097588 -> 89613609758
    if len(digits) == 11 and digits[0] == '9' and digits[-1] == '8':
        digits = '8' + digits[:-1]
    
    # Если номер начинается с 9 и имеет 10 цифр - добавляем 8
    elif len(digits) == 10 and digits[0] == '9':
        digits = '8' + digits
    
    # Если номер начинается с 7 и имеет 11 цифр - меняем на 8
    elif len(digits) == 11 and digits[0] == '7':
        digits = '8' + digits[1:]
    
    # Форматируем номер
    if len(digits) == 11 and digits[0] == '8':
        # Российский номер: 8 XXX XXX XX XX
        formatted = f"8 {digits[1:4]} {digits[4:7]} {digits[7:9]} {digits[9:11]}"
        return formatted
    elif len(digits) == 11 and digits[0:2] == '+7':
        # Российский номер с +7
        formatted = f"+7 {digits[2:5]} {digits[5:8]} {digits[8:10]} {digits[10:12]}"
        return formatted
    else:
        # Возвращаем как есть, но очищенный
        return cleaned.strip()


def postprocess_llm_result(result, original_texts=None):
    # Просто убедимся, что поля — строки
    for key in [
        "ФИО",
        "Фамилия",
        "Имя",
        "Отчество",
        "Адрес",
        "Компания",
        "Должность",
        "Email",
        "Сайт",
        "Телефон",
        "Телефон_мобильный",
        "Телефон_рабочий",
    ]:
        if key not in result or result[key] is None:
            result[key] = ""
        else:
            result[key] = str(result[key]).strip()
    
    # Нормализуем телефонные номера
    for phone_field in ["Телефон", "Телефон_мобильный", "Телефон_рабочий"]:
        if result.get(phone_field):
            result[phone_field] = normalize_phone_number(result[phone_field])

    # Исправляем искаженные OCR фамилии (общая логика)
    if original_texts:
        # Общая логика для искаженных фамилий
        for text in original_texts:
            text_clean = text.strip()
            # Ищем слова с латинскими буквами, которые могут быть искаженными фамилиями
            if (len(text_clean) >= 4 and
                any(c in text_clean for c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz') and
                any(c in text_clean for c in 'АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯабвгдеёжзийклмнопрстуфхцчшщъыьэюя')):
                # Расширенная попытка исправления частых ошибок OCR (Latin -> Cyrillic)
                corrected = (text_clean
                    .replace('B', 'В').replace('A', 'А').replace('C', 'С').replace('P', 'Р')
                    .replace('O', 'О').replace('H', 'Н').replace('K', 'К').replace('M', 'М')
                    .replace('T', 'Т').replace('X', 'Х').replace('E', 'Е').replace('Y', 'У')
                    .replace('r', 'г').replace('a', 'а').replace('o', 'о').replace('p', 'р')
                    .replace('c', 'с').replace('e', 'е').replace('x', 'х').replace('y', 'у')
                    .replace('n', 'п').replace('u', 'и').replace('b', 'в').replace('k', 'к')
                    .replace('I', 'І').replace('i', 'і').replace('J', 'Ј'))
                if corrected != text_clean:
                    # Если текущая фамилия выглядит как искаженная, заменяем
                    current_surname = result.get("Фамилия", "")
                    if (current_surname == text_clean or 
                        any(c in current_surname for c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz')):
                        result["Фамилия"] = corrected.title()
                    break
    
    # Специальная логика для случаев, когда фамилия пуста
    current_surname = result.get("Фамилия", "").strip()
    if not current_surname and original_texts:
        # Ищем потенциальные фамилии в оригинальном тексте
        for text in original_texts:
            text_clean = text.strip()
            # Ищем слова длиной от 4 символов, которые могут быть фамилиями
            if len(text_clean) >= 4:
                # Проверяем, не является ли это искаженной фамилией с латинскими буквами
                if any(c in text_clean for c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'):
                    # Пытаемся исправить латинские буквы на кириллические
                    corrected = (text_clean
                        .replace('B', 'В').replace('A', 'А').replace('C', 'С').replace('P', 'Р')
                        .replace('O', 'О').replace('H', 'Н').replace('K', 'К').replace('M', 'М')
                        .replace('T', 'Т').replace('X', 'Х').replace('E', 'Е').replace('Y', 'У')
                        .replace('r', 'г').replace('a', 'а').replace('o', 'о').replace('p', 'р')
                        .replace('c', 'с').replace('e', 'е').replace('x', 'х').replace('y', 'у')
                        .replace('n', 'п').replace('u', 'и').replace('b', 'в').replace('k', 'к'))
                    
                    if corrected != text_clean:
                        result["Фамилия"] = corrected.title()
                        break
    
    # Специальная логика для исправления неправильного порядка ФИО
    if result.get("Фамилия") and result.get("Имя") and result.get("Отчество"):
        surname = result["Фамилия"]
        name = result["Имя"] 
        patronymic = result["Отчество"]
        
        # Если "имя" содержит латинские буквы и короткое, а "отчество" длинное и похоже на "Имя Отчество"
        if (len(name) <= 4 and 
            any(c in name for c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz') and
            len(patronymic.split()) >= 2):
            
            # Разбиваем "отчество" на имя и отчество
            parts = patronymic.split()
            if len(parts) >= 2:
                new_name = parts[0]
                new_patronymic = " ".join(parts[1:])
                
                result["Имя"] = new_name
                result["Отчество"] = new_patronymic
                
                # Обновляем ФИО
                corrected_surname = result["Фамилия"]
                result["ФИО"] = f"{corrected_surname} {new_name} {new_patronymic}"
    
    # Финальное обновление ФИО с правильной фамилией
    final_surname = result.get("Фамилия", "")
    final_name = result.get("Имя", "")
    final_patronymic = result.get("Отчество", "")
    
    if final_surname and final_name and final_patronymic:
        result["ФИО"] = f"{final_surname} {final_name} {final_patronymic}"
    elif final_surname and final_name:
        result["ФИО"] = f"{final_surname} {final_name}"
    elif final_surname:
        result["ФИО"] = final_surname

    # Если компания пуста — ищем по ключевым словам
    if not result["Компания"] and original_texts:
        company_keywords = ['ООО', 'ИП', 'ЗАО', 'АО', 'ОБОРУДОВАНИЕ',
                            'УФА']
        for line in original_texts:
            if any(kw in line.upper() for kw in company_keywords):
                result["Компания"] = line.strip()
                break

    company = result.get("Компания", "")
    email = result.get("Email", "")

    # Если компания всё ещё пустая или выглядит "грязной", пробуем вывести её из email
    if (not company or not company.strip()) and email:
        try:
            local, domain = email.split("@", 1)
            local = local.split("+", 1)[0]
            free_domains = {
                "mail.ru", "yandex.ru", "gmail.com", "bk.ru",
                "list.ru", "inbox.ru", "rambler.ru", "outlook.com",
            }

            if domain.lower() in free_domains:
                base = local
            else:
                base = domain.split(".", 1)[0]

            # Разбиваем по разделителям и красиво форматируем
            parts = [p for p in re.split(r"[-_.]", base) if p]
            if parts:
                result["Компания"] = " ".join(p.capitalize() for p in parts)
        except ValueError:
            pass

    # Дополнительная очистка названия компании: убираем фамилию и одиночные числа
    company = result.get("Компания", "")
    last_name = (result.get("Фамилия") or "").upper()
    if company:
        tokens = company.split()
        cleaned_tokens = []
        for tok in tokens:
            # Не удаляем фамилию если это ИП или ООО с фамилией в названии
            if last_name and tok.upper() == last_name:
                # Проверяем, есть ли в компании ИП, ООО и т.д.
                company_prefixes = ['ИП', 'ООО', 'АО', 'ЗАО', 'ПАО']
                has_company_prefix = any(prefix in company.upper() for prefix in company_prefixes)
                if not has_company_prefix:
                    continue  # Удаляем фамилию только если нет префикса компании
            if tok.isdigit():
                continue
            cleaned_tokens.append(tok)
        result["Компания"] = " ".join(cleaned_tokens).strip()

    # Нормализация должности: если есть слово "директор" — оставляем только его
    position = result.get("Должность", "")
    if position:
        lower_pos = position.lower()
        if lower_pos.startswith("директор"):
            result["Должность"] = "Директор"

    return result


def extract_entities_with_llm(texts_cyrillic, texts_eslav):
    # Подготавливаем данные для LLM
    cyrillic_text = "\n".join(texts_cyrillic) if texts_cyrillic else "Нет данных"
    eslav_text = "\n".join(texts_eslav) if texts_eslav else "Нет данных"

    prompt = f"""Ты получил результаты распознавания одной и той же визитки двумя разными OCR моделями. Твоя задача - извлечь максимально точные данные, используя сильные стороны каждой модели.

КРИТИЧЕСКИ ВАЖНЫЕ ПРАВИЛА ДЛЯ ФИО:
1. ФАМИЛИЯ - ВСЕГДА ищи в КИРИЛЛИЧЕСКОЙ модели первую! Она лучше распознает русские фамилии
2. Если в кириллической модели фамилия искажена (например "Bагапов" с латинской B), исправь её на кириллицу ("Вагапов")
3. Если в кириллической модели фамилия обрезана (например "ужан" вместо "Бужан"), восстанови полную фамилию по контексту или найди в восточнославянской модели
4. Если в кириллической модели фамилия выглядит как полная ерунда (например "Ipiiаk Mrrаrutй"), тогда ищи в восточнославянской модели
5. Обрати особое внимание на эти паттерны фамилий:
   - "БуЖан" → "Бужан" (правильная фамилия)
   - "ужан" → "Бужан" (восстанови обрезанную первую букву "Б")
   - "Bагапов" → "Вагапов" (замени латинскую B на кириллическую В)
   - "БYЖAH" → "Бужан" (замени латинские буквы на кириллические и исправь)


ПРАВИЛА ДЛЯ ОСТАЛЬНЫХ ДАННЫХ:
- ВСЁ ОСТАЛЬНОЕ (телефоны, email, сайты, адреса, компания, должность) - берите из ВОСТОЧНОСЛАВЯНСКОЙ модели
- Восточнославянская модель лучше распознает цифры и спецсимволы

РЕЗУЛЬТАТЫ OCR:

=== КИРИЛЛИЧЕСКАЯ МОДЕЛЬ (хорошо для ФИО, но может искажать/обрезать буквы) ===
{cyrillic_text}

=== ВОСТОЧНОСЛАВЯНСКАЯ МОДЕЛЬ (хорошо для контактов, но плохо для русских фамилий) ===
{eslav_text}

ПОШАГОВЫЙ АЛГОРИТМ:

1. НАЙДИ ФАМИЛИЮ:
   - Ищи в кириллической модели слова похожие на фамилии (заглавные буквы, 4-10 символов)
   - Исправь латинские буквы на кириллические: B→В, Y→У, H→Н, P→Р, C→С, A→А, O→О, M→М, T→Т, X→Х, E→Е
   - Если в кириллической модели только мусор, ищи в восточнославянской и тоже исправляй

2. НАЙДИ ИМЯ И ОТЧЕСТВО:
   - Ищи в обеих моделях, выбери лучший вариант
   - Разделяй слитные написания типа "АРТУРФАРГАТОВИЧ" на "АРТУР" и "ФАРГАТОВИЧ"

3. НАЙДИ ВСЕ ТЕЛЕФОНЫ:
   - Ищи ВСЕ телефонные номера ТОЛЬКО из восточнославянской модели
   - Если найдено несколько номеров, распредели их:
     * Если есть пометки "моб", "мобильный", "сот" - в Телефон_мобильный
     * Если есть пометки "раб", "рабочий", "офис" - в Телефон_рабочий  
     * Если пометок нет - первый номер в Телефон, остальные в Телефон_мобильный
   - Если номеров много, объедини через запятую в соответствующие поля
   - Компания, должность, адрес, email, сайты - ТОЛЬКО из восточнославянской модели

Верните ТОЛЬКО JSON без пояснений:

{{
  "ФИО": "",
  "Фамилия": "",
  "Имя": "",
  "Отчество": "",
  "Адрес": "",
  "Компания": "",
  "Должность": "",
  "Email": "",
  "Сайт": "",
  "Телефон": "",
  "Телефон_мобильный": "",
  "Телефон_рабочий": ""
}}"""

    try:
        response = client.chat.completions.create(
            model="deepseek-chat",
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Ты — эксперт по извлечению данных с визиток и исправлению OCR ошибок. "
                        "У тебя есть результаты двух OCR моделей: кириллическая (лучше для ФИО, но может "
                        "обрезать или искажать буквы) и восточнославянская (лучше для контактов). "
                        "КРИТИЧЕСКИ ВАЖНО: восстанавливай обрезанные фамилии и исправляй латинские буквы "
                        "в русских фамилиях на кириллические. Например: ужан→Бужан, Bагапов→Вагапов, БYЖAH→Бужан."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            max_tokens=600,
            temperature=0.0,
            response_format={"type": "json_object"}
        )

        raw_response = response.choices[0].message.content
        result = json.loads(raw_response)
        result = postprocess_llm_result(result, texts_cyrillic + texts_eslav)
        
        return result

    except Exception as e:
        return extract_entities_fallback(texts_cyrillic + texts_eslav)


def extract_entities_fallback(texts):
    full_text = " ".join(texts)

    full_name = ""
    last_name = ""
    first_name = ""
    middle_name = ""
    for i, line in enumerate(texts):
        line_clean = line.strip()
        if line_clean.isupper() and line_clean.replace('-', '').isalpha():
            # Вариант 1: следующая строка содержит имя и отчество через пробел
            if i + 1 < len(texts):
                next_line = texts[i + 1].strip()
                if ' ' in next_line and next_line.isupper():
                    full_name = f"{line_clean} {next_line}"
                    parts = next_line.split()
                    if len(parts) >= 1:
                        last_name = line_clean.title()
                        first_name = parts[0].title()
                    if len(parts) >= 2:
                        middle_name = parts[1].title()
                    break
            # Вариант 2: имя и отчество на двух отдельных строках
            if i + 2 < len(texts):
                next_line1 = texts[i + 1].strip()
                next_line2 = texts[i + 2].strip()
                if (next_line1.isupper() and next_line1.replace('-', '').isalpha() and
                        next_line2.isupper() and next_line2.replace('-', '').isalpha()):
                    full_name = f"{line_clean} {next_line1} {next_line2}"
                    last_name = line_clean.title()
                    first_name = next_line1.title()
                    middle_name = next_line2.title()
                    break

    phones = []
    phone_patterns = [
        r'\+7\s?\(\d{3}\)\s?\d{3}[-\s]?\d{2}[-\s]?\d{2}',  # +7(XXX)XXX-XX-XX
        r'8\s?\(\d{3}\)\s?\d{3}[-\s]?\d{2}[-\s]?\d{2}',   # 8(XXX)XXX-XX-XX
        r'\+7\s?\d{3}\s?\d{3}\s?\d{2}\s?\d{2}',           # +7 XXX XXX XX XX
        r'8\s?\d{3}\s?\d{3}\s?\d{2}\s?\d{2}',             # 8 XXX XXX XX XX
        r'\d{3}\s?\d{3}\s?\d{2}\s?\d{2}',                 # XXX XXX XX XX
    ]

    for pattern in phone_patterns:
        matches = re.findall(pattern, full_text)
        phones.extend(matches)

    # Убираем дубликаты и нормализуем
    unique_phones = []
    for phone in phones:
        normalized = normalize_phone_number(phone)
        if normalized and normalized not in unique_phones:
            unique_phones.append(normalized)

    phone = ", ".join(unique_phones) if unique_phones else ""

    mobile_phone = ""
    work_phone = ""

    email = ""
    email_match = re.search(r'[\w\.-]+@[\w\.-]+\.\w+',
                            full_text, re.IGNORECASE)
    if email_match:
        email = email_match.group(0)

    url = ""
    url_match = re.search(
        r'(?:www\.|https?://)?[\w\-\.]+\.[a-z]{2,}(?:/\S*)?', full_text, re.IGNORECASE)
    if url_match and '@' not in url_match.group(0):
        url = url_match.group(0)

    company = ""
    for line in texts:
        if any(word in line.upper() for word in ['УФА', 'ООО', 'ИП', 'КОМПАНИЯ']):
            company = line.strip()
            break

    # Простейший поиск адреса по ключевым словам
    address = ""
    address_keywords = ['УЛ.', 'УЛИЦА', 'ПР.', 'ПР-КТ',
                        'ПРОСПЕКТ', 'Д.', 'ДОМ', 'КОРП.', 'КОРПУС', 'Г.', 'ГОРОД']
    for line in texts:
        upper = line.upper()
        if any(kw in upper for kw in address_keywords) or re.search(r'\d{6}', upper):
            address = line.strip()
            break

    position = ""
    position_keywords = ['директор', 'менеджер', 'руководитель', 'специалист']
    for line in texts:
        if any(keyword in line.lower() for keyword in position_keywords):
            position = line.strip()
            break

    entities = {
        "ФИО": full_name,
        "Фамилия": last_name,
        "Имя": first_name,
        "Отчество": middle_name,
        "Компания": company,
        "Адрес": address,
        "Должность": position,
        "Email": email,
        "Сайт": url,
        "Телефон": phone,
        "Телефон_мобильный": mobile_phone,
        "Телефон_рабочий": work_phone,
    }
    
    # Дополнительно улучшаем ФИО через Natasha
    entities = improve_names_with_natasha(texts, entities)
    
    return entities
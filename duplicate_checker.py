import pandas as pd
import os
from difflib import SequenceMatcher
from typing import Dict, List, Tuple, Optional

def normalize_phone(phone: str) -> str:
    """Нормализует номер телефона для сравнения"""
    if not phone:
        return ""
    # Убираем все символы кроме цифр
    digits = ''.join(filter(str.isdigit, phone))
    # Приводим к единому формату (убираем 8 в начале, заменяем на 7)
    if digits.startswith('8') and len(digits) == 11:
        digits = '7' + digits[1:]
    return digits


def normalize_email(email: str) -> str:
    """Нормализует email для сравнения"""
    if not email:
        return ""
    return email.lower().strip()


def normalize_name(name: str) -> str:
    """Нормализует имя для сравнения"""
    if not name:
        return ""
    return name.lower().strip().replace('ё', 'е')


def similarity_ratio(str1: str, str2: str) -> float:
    """Возвращает коэффициент схожести строк (0-1)"""
    if not str1 or not str2:
        return 0.0
    return SequenceMatcher(None, str1.lower(), str2.lower()).ratio()


def check_duplicate_contact(new_contact: Dict, excel_file: str, 
                          similarity_threshold: float = 0.85) -> Optional[Dict]:
    """
    Проверяет, есть ли дубликат контакта в базе
    
    Args:
        new_contact: Новый контакт для проверки
        excel_file: Путь к Excel файлу с контактами
        similarity_threshold: Порог схожести (0-1)
    
    Returns:
        Словарь с информацией о дубликате или None
    """
    if not os.path.exists(excel_file):
        return None
    
    try:
        df = pd.read_excel(excel_file)
    except Exception:
        return None
    
    if df.empty:
        return None
    
    # Нормализуем данные нового контакта
    new_phone = normalize_phone(new_contact.get("Телефон", ""))
    new_email = normalize_email(new_contact.get("Email", ""))
    new_last_name = normalize_name(new_contact.get("Фамилия", ""))
    new_first_name = normalize_name(new_contact.get("Имя", ""))
    new_company = normalize_name(new_contact.get("Компания", ""))
    
    for index, row in df.iterrows():
        # Проверяем точные совпадения
        existing_phone = normalize_phone(str(row.get("Телефон", "")))
        existing_email = normalize_email(str(row.get("Email", "")))
        
        # Точное совпадение по телефону или email
        if (new_phone and existing_phone and new_phone == existing_phone) or \
           (new_email and existing_email and new_email == existing_email):
            return {
                "type": "exact_match",
                "field": "phone" if new_phone == existing_phone else "email",
                "row_id": int(row.get("ID", index)),
                "existing_contact": row.to_dict(),
                "confidence": 1.0
            }
        
        # Проверяем схожесть по ФИО + компании
        existing_last_name = normalize_name(str(row.get("Фамилия", "")))
        existing_first_name = normalize_name(str(row.get("Имя", "")))
        existing_company = normalize_name(str(row.get("Компания", "")))
        
        # Считаем схожесть
        name_similarity = 0.0
        if new_last_name and existing_last_name:
            name_similarity = max(name_similarity, 
                                similarity_ratio(new_last_name, existing_last_name))
        
        if new_first_name and existing_first_name:
            name_similarity = max(name_similarity,
                                similarity_ratio(new_first_name, existing_first_name))
        
        company_similarity = 0.0
        if new_company and existing_company:
            company_similarity = similarity_ratio(new_company, existing_company)
        
        # Общая схожесть (взвешенная)
        overall_similarity = (name_similarity * 0.7 + company_similarity * 0.3)
        
        if overall_similarity >= similarity_threshold:
            return {
                "type": "similar_match",
                "field": "name_company",
                "row_id": int(row.get("ID", index)),
                "existing_contact": row.to_dict(),
                "confidence": round(overall_similarity, 2),
                "name_similarity": round(name_similarity, 2),
                "company_similarity": round(company_similarity, 2)
            }
    
    return None


def format_duplicate_message(duplicate_info: Dict) -> str:
    """Форматирует сообщение о найденном дубликате"""
    existing = duplicate_info["existing_contact"]
    confidence = duplicate_info["confidence"]
    
    if duplicate_info["type"] == "exact_match":
        field_name = "телефону" if duplicate_info["field"] == "phone" else "email"
        message = f"⚠️ *Найден точный дубликат по {field_name}!*\n\n"
    else:
        message = f"⚠️ *Найден похожий контакт* (схожесть: {confidence*100:.0f}%)\n\n"
    
    message += f"*Существующий контакт (ID: {duplicate_info['row_id']}):*\n"
    message += f"👤 {existing.get('Фамилия', '')} {existing.get('Имя', '')} {existing.get('Отчество', '')}\n"
    message += f"🏢 {existing.get('Компания', 'Не указано')}\n"
    message += f"📞 {existing.get('Телефон', 'Не указано')}\n"
    message += f"📧 {existing.get('Email', 'Не указано')}\n"
    
    if existing.get('Дата и время'):
        message += f"📅 Добавлен: {existing.get('Дата и время')}\n"
    
    return message


def get_duplicate_stats(excel_file: str) -> Dict:
    """Возвращает статистику по дубликатам в базе"""
    if not os.path.exists(excel_file):
        return {"total_contacts": 0, "potential_duplicates": 0, "duplicate_groups": []}
    
    try:
        df = pd.read_excel(excel_file)
    except Exception:
        return {"total_contacts": 0, "potential_duplicates": 0, "duplicate_groups": []}
    
    if df.empty:
        return {"total_contacts": 0, "potential_duplicates": 0, "duplicate_groups": []}
    
    total_contacts = len(df)
    duplicate_groups = []
    processed_indices = set()
    
    for i, row1 in df.iterrows():
        if i in processed_indices:
            continue
            
        group = [i]
        phone1 = normalize_phone(str(row1.get("Телефon", "")))
        email1 = normalize_email(str(row1.get("Email", "")))
        
        for j, row2 in df.iterrows():
            if j <= i or j in processed_indices:
                continue
                
            phone2 = normalize_phone(str(row2.get("Телефон", "")))
            email2 = normalize_email(str(row2.get("Email", "")))
            
            # Проверяем на дубликаты
            is_duplicate = False
            if (phone1 and phone2 and phone1 == phone2) or \
               (email1 and email2 and email1 == email2):
                is_duplicate = True
            
            if is_duplicate:
                group.append(j)
                processed_indices.add(j)
        
        if len(group) > 1:
            duplicate_groups.append(group)
            processed_indices.update(group)
    
    potential_duplicates = sum(len(group) for group in duplicate_groups)
    
    return {
        "total_contacts": total_contacts,
        "potential_duplicates": potential_duplicates,
        "duplicate_groups_count": len(duplicate_groups),
        "duplicate_groups": duplicate_groups[:5]  # Показываем только первые 5 групп
    }
import hashlib
import json
import os
from datetime import datetime, timedelta
from typing import Optional, List

CACHE_DIR = "ocr_cache"
CACHE_EXPIRY_DAYS = 30  # Кэш действителен 30 дней

os.makedirs(CACHE_DIR, exist_ok=True)


def get_file_hash(file_path: str) -> str:
    """Получает хэш файла для использования как ключ кэша"""
    hasher = hashlib.md5()
    with open(file_path, 'rb') as f:
        # Читаем файл блоками для экономии памяти
        for chunk in iter(lambda: f.read(4096), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def get_cache_path(file_hash: str) -> str:
    """Возвращает путь к файлу кэша"""
    return os.path.join(CACHE_DIR, f"{file_hash}.json")


def save_ocr_result(file_path: str, ocr_result: List[str]) -> None:
    """Сохраняет результат OCR в кэш"""
    try:
        file_hash = get_file_hash(file_path)
        cache_path = get_cache_path(file_hash)
        
        cache_data = {
            "timestamp": datetime.now().isoformat(),
            "file_path": file_path,
            "ocr_result": ocr_result,
            "file_size": os.path.getsize(file_path)
        }
        
        with open(cache_path, 'w', encoding='utf-8') as f:
            json.dump(cache_data, f, ensure_ascii=False, indent=2)
            
    except Exception as e:
        print(f"Ошибка сохранения в кэш: {e}")


def get_cached_ocr_result(file_path: str) -> Optional[List[str]]:
    """Получает результат OCR из кэша, если он актуален"""
    try:
        file_hash = get_file_hash(file_path)
        cache_path = get_cache_path(file_hash)
        
        if not os.path.exists(cache_path):
            return None
            
        with open(cache_path, 'r', encoding='utf-8') as f:
            cache_data = json.load(f)
        
        # Проверяем актуальность кэша
        cache_time = datetime.fromisoformat(cache_data["timestamp"])
        if datetime.now() - cache_time > timedelta(days=CACHE_EXPIRY_DAYS):
            os.remove(cache_path)  # Удаляем устаревший кэш
            return None
            
        # Проверяем, что размер файла не изменился
        if cache_data.get("file_size") != os.path.getsize(file_path):
            os.remove(cache_path)  # Файл изменился
            return None
            
        return cache_data["ocr_result"]
        
    except Exception as e:
        print(f"Ошибка чтения кэша: {e}")
        return None


def clear_old_cache() -> int:
    """Очищает устаревший кэш, возвращает количество удаленных файлов"""
    deleted_count = 0
    try:
        for filename in os.listdir(CACHE_DIR):
            if filename.endswith('.json'):
                cache_path = os.path.join(CACHE_DIR, filename)
                try:
                    with open(cache_path, 'r', encoding='utf-8') as f:
                        cache_data = json.load(f)
                    
                    cache_time = datetime.fromisoformat(cache_data["timestamp"])
                    if datetime.now() - cache_time > timedelta(days=CACHE_EXPIRY_DAYS):
                        os.remove(cache_path)
                        deleted_count += 1
                        
                except Exception:
                    # Если файл поврежден, удаляем его
                    os.remove(cache_path)
                    deleted_count += 1
                    
    except Exception as e:
        print(f"Ошибка очистки кэша: {e}")
        
    return deleted_count


def clear_all_cache() -> int:
    """Полностью очищает весь кэш, возвращает количество удаленных файлов"""
    deleted_count = 0
    try:
        for filename in os.listdir(CACHE_DIR):
            if filename.endswith('.json'):
                cache_path = os.path.join(CACHE_DIR, filename)
                try:
                    os.remove(cache_path)
                    deleted_count += 1
                except Exception:
                    pass
                    
    except Exception as e:
        print(f"Ошибка полной очистки кэша: {e}")
        
    return deleted_count


def get_cache_stats() -> dict:
    """Возвращает статистику кэша"""
    try:
        cache_files = [f for f in os.listdir(CACHE_DIR) if f.endswith('.json')]
        total_size = sum(
            os.path.getsize(os.path.join(CACHE_DIR, f)) 
            for f in cache_files
        )
        
        return {
            "files_count": len(cache_files),
            "total_size_mb": round(total_size / (1024 * 1024), 2),
            "cache_dir": CACHE_DIR
        }
    except Exception:
        return {"files_count": 0, "total_size_mb": 0, "cache_dir": CACHE_DIR}
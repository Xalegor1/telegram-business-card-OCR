import os
from dotenv import load_dotenv

# Загружаем переменные окружения из .env файла
load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY")

# Проверяем, что ключи загружены
if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN не найден в переменных окружения")
if not DEEPSEEK_API_KEY:
    raise ValueError("DEEPSEEK_API_KEY не найден в переменных окружения")

# Опционально: список разрешенных пользователей
ALLOWED_USERS = os.getenv("ALLOWED_USERS")
if ALLOWED_USERS:
    ALLOWED_USERS = [int(user_id.strip()) for user_id in ALLOWED_USERS.split(",")]
else:
    ALLOWED_USERS = None



# Скрипт для запуска Telegram бота
# Решает проблему с кириллицей в имени пользователя (Егор)

# Устанавливаем временную папку пользователя без кириллицы
$env:USERPROFILE = "C:\temp_home"

# Переходим в папку скрипта (на случай запуска из другого места)
$scriptPath = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $scriptPath

Write-Host "🤖 Запускаю VizitochnikBot с двойным OCR..." -ForegroundColor Green
Write-Host "📝 Используется кириллическая модель для ФИО" -ForegroundColor Yellow
Write-Host "📞 Используется восточнославянская модель для контактов" -ForegroundColor Yellow
Write-Host ""
Write-Host "⚠️  Для остановки бота нажмите Ctrl+C" -ForegroundColor Red
Write-Host ""

# Запускаем бота
python .\bot.py
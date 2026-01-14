$env:USERPROFILE = "C:\temp_home"

# Переходим в папку скрипта (на случай запуска из другого места)
$scriptPath = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $scriptPath

python .\test_ocr.py

Read-Host -Prompt "Нажмите Enter для выхода..."
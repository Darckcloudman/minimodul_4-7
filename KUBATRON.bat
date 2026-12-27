@echo off
title KUBATRON
cd /d "%~dp0"

rem --- проверка Python ---
where python >nul 2>nul
if errorlevel 1 (
    echo [ОШИБКА] Python не найден. Установите Python 3.8+ и добавьте его в PATH.
    pause
    exit /b 1
)

rem --- проверка и установка зависимостей ---
python -c "import numpy, matplotlib" >nul 2>nul
if errorlevel 1 (
    echo Зависимости не найдены, устанавливаю...
    python -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [ОШИБКА] Не удалось установить зависимости.
        pause
        exit /b 1
    )
)

rem --- запуск приложения ---
echo Запуск KUBATRON...
python main.py
if errorlevel 1 (
    echo [ОШИБКА] Приложение завершилось с ошибкой.
    pause
)
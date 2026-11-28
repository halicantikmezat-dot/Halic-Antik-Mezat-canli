@echo off
chcp 65001 >nul
title HALIC ANTIK MEZAT SISTEMI

cd /d "%~dp0"

echo =======================================================
echo           HALIC ANTIK MEZAT - TEK TIK CANLI YAYIN MOTORU
echo =======================================================
echo.
echo [*] Sistemler baslatiliyor, lutfen bekleyin...
echo.

:: Tarayicilar paneldeki Sosyal Orkestrator ile acilir (Facebook 9223, Instagram 9224).

:: 1. Flask Web Sunucusu (Port 5000)
echo [1/2] Flask Sunucu Baslatiliyor...
start "1. FLASK SUNUCU" cmd /k "python app.py"
timeout /t 3 >nul

:: 2. Ana Ses ve Pey Motoru (Port 5005)
echo [2/2] Ana Ses ve Pey Motoru Baslatiliyor...
start "2. CANLI BOT (AHMET USTA)" cmd /k "python canli_bot.py halicantikmezat34"
timeout /t 3 >nul

echo.
echo =======================================================
echo           TUM SISTEMLER BASARIYLA DEVREYE ALINDI!
echo =======================================================
timeout /t 3 >nul
exit
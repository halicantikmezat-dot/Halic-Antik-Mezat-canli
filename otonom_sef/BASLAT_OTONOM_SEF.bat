@echo off
chcp 65001 >nul
title OTONOM SEF - Chrome 9222 Canli Yayin Gozcusu
cd /d "%~dp0"

echo ========================================================
echo   HAMIDOCANLI OTONOM SEF BASLATILIYOR (Port 9222)
echo ========================================================

netstat -ano | findstr ":9222 " >nul
if errorlevel 1 (
    echo [1/3] Chrome uzaktan hata ayiklama modu ^(9222^) aciliyor...
    set "CHROME_EXE=%ProgramFiles%\Google\Chrome\Application\chrome.exe"
    if not exist "%CHROME_EXE%" set "CHROME_EXE=%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"
    if not exist "%CHROME_EXE%" set "CHROME_EXE=%LocalAppData%\Google\Chrome\Application\chrome.exe"

    if exist "%CHROME_EXE%" (
        start "" "%CHROME_EXE%" --remote-debugging-port=9222 --user-data-dir="%~dp0chrome_profil" --no-first-run "https://hamidocanli.com/admin"
        timeout /t 3 /nobreak >nul
    ) else (
        echo [UYARI] chrome.exe bulunamadi. Chrome'u elle --remote-debugging-port=9222 ile acin.
    )
) else (
    echo [1/3] Chrome 9222 zaten acik.
)

if not exist "node_modules" (
    echo [2/3] Node.js paketleri kuruluyor...
    call npm install --no-audit --no-fund
) else (
    echo [2/3] Node.js paketleri hazir.
)

echo [3/3] Otonom Sef Gozcusu baslatiliyor...
node otonom_sef.js
pause

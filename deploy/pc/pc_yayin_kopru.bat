@echo off
REM ============================================================================
REM  PC destekli yayin koprusu (SABLON - kendi degerlerinizle doldurun):
REM    Iriun/kamera (PC'de sanal kamera) -> PC ffmpeg -> VDS RTMP (live/yayin)  [VDS tum hedeflere -c copy dagitir]
REM    Istege bagli: ayni ffmpeg ayni anda PC'den DOGRUDAN bir hedefe de basar (PC_DIREKT_URL, ornek TikTok/Instagram).
REM  Kopma olursa 3 sn sonra otomatik yeniden baglanir (sonsuz dongu degil: Ctrl+C ile cikilir).
REM  Kamera/mikrofon adlarini gormek icin:  ffmpeg -list_devices true -f dshow -i dummy
REM  NOT: PC_DIREKT_URL kullanirsaniz VDS .env dosyasinda VDS_PC_DIREKT_HEDEFLER ile o hedefi VDS dagitiminda kapatin
REM       (aksi halde ayni hedefe iki kez basilir).
REM ============================================================================
setlocal

set "VDS_IP=VDS_IP_ADRESI"
set "PC_PAROLASI=DEGISTIR_PC_PAROLASI"
set "KAMERA=Iriun Webcam"
set "MIKROFON=Mikrofon (Realtek(R) Audio)"
set "VIDEO_KBPS=2500"
set "FPS=30"
REM Bos birakirsaniz sadece VDS'ye basar. Ornek: rtmps://sunucu/uygulama/ANAHTAR
set "PC_DIREKT_URL="

set /a GOP=%FPS%*2
set "VDS_RTMP=rtmp://%VDS_IP%:1935/live/yayin?user=pc&pass=%PC_PAROLASI%"
set "CIKIS=[f=flv:flvflags=no_duration_filesize]%VDS_RTMP%"
if defined PC_DIREKT_URL set "CIKIS=%CIKIS%|[f=flv:flvflags=no_duration_filesize:onfail=ignore]%PC_DIREKT_URL%"

:dongu
echo [%date% %time%] Kopru baslatiliyor -^> %VDS_IP%
ffmpeg -hide_banner -loglevel warning -f dshow -rtbufsize 150M -framerate %FPS% -i video="%KAMERA%":audio="%MIKROFON%" ^
  -c:v libx264 -preset veryfast -tune zerolatency -pix_fmt yuv420p -b:v %VIDEO_KBPS%k -maxrate %VIDEO_KBPS%k -bufsize %VIDEO_KBPS%k ^
  -g %GOP% -keyint_min %GOP% -sc_threshold 0 -c:a aac -b:a 128k -ar 44100 ^
  -map 0:v -map 0:a -f tee "%CIKIS%"
echo [%date% %time%] Baglanti koptu (kod %ERRORLEVEL%). 3 sn sonra yeniden denenecek. Cikis: Ctrl+C
timeout /t 3 /nobreak >nul
goto dongu

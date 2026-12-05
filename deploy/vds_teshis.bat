@echo off
setlocal EnableExtensions
REM ============================================================================
REM  VDS (94.102.2.52) SALT-OKUNUR TESHIS
REM
REM  Varsayilan calisma HICBIR SEY DEGISTIRMEZ. Yalnizca okur:
REM    - halic-medya ve halic-rtmp unit dosyalari (+ EnvironmentFile, betik ozeti)
REM    - son loglar (journalctl) ve son 2 saatteki hata/500 satirlari
REM    - port durumu (1935 RTMP, 8090 medya alicisi, 9997), RTMP baglanti sayisi, ffmpeg surecleri
REM    - yerel ingest saglik yaniti, ffmpeg/encoder durumu, /etc/halic env durumu (yalniz anahtar adlari)
REM  Gizli degerler (token, secret, parola, anahtar, yayin anahtari) ekrana ***
REM  olarak maskelenmis yazilir. Sonunda kisa bir OZET verir.
REM
REM  TEK DEGISTIREN SECENEK:
REM    vds_teshis.bat geri-ac
REM      Eski halic-medya servisini geri acar (enable --now). 8090 icin yarismasin diye
REM      halic-yayin (depodaki yeni servis) calisiyorsa durdurur ve acilista kapatir.
REM      Onay sorar. Baska hicbir servise ve dosyaya dokunmaz.
REM
REM  Kullanim:  deploy\vds_teshis.bat            (cift tikla veya cmd'den)
REM  Ortam degiskenleri (istege bagli):
REM    VDS_IP (varsayilan 94.102.2.52), VDS_KULLANICI (root), VDS_SSH_PORT (22),
REM    VDS_SESSIZ=1 (onay sorma), VDS_PAUSE=0 (sonunda bekleme)
REM
REM  NOT: Sifre en fazla 2 kez sorulur (kopyalama + calistirma). Yazarken gorunmez.
REM  NOT: Bu dosya ASCII'dir ve Windows 10+ ile gelen ssh ve scp kullanir.
REM  NOT: "::SH:" ile baslayan satirlar VDS'te calisan betiktir; dosyanin sonunda
REM       durur ve Windows tarafindan okunmaz (exit /b sonrasi).
REM ============================================================================

if not defined VDS_IP set "VDS_IP=94.102.2.52"
if not defined VDS_KULLANICI set "VDS_KULLANICI=root"
if not defined VDS_SSH_PORT set "VDS_SSH_PORT=22"
set "GERI_AC=0"
set "SONUC=1"
set "BETIK=%~nx0"
set "BETIK_DIZIN=%~dp0"
for %%A in (%*) do (
  if /I "%%~A"=="geri-ac" set "GERI_AC=1"
)

echo.
echo ================================================================
echo   VDS TESHIS ^(salt-okunur^)  -  %VDS_KULLANICI%@%VDS_IP%:%VDS_SSH_PORT%
if "%GERI_AC%"=="1" echo   SECENEK: geri-ac  ^(halic-medya geri acilacak^)
echo ================================================================

for %%C in (ssh scp) do (
  where %%C >nul 2>&1
  if errorlevel 1 (
    echo [HATA] %%C bulunamadi. Windows ayarlari - Istege bagli ozellikler - "OpenSSH Istemcisi" ekleyin.
    goto :son
  )
)

if not exist "%BETIK_DIZIN%%BETIK%" (
  echo [HATA] Betik dosyasi bulunamadi: %BETIK_DIZIN%%BETIK%
  goto :son
)

if "%GERI_AC%"=="1" if /I not "%VDS_SESSIZ%"=="1" (
  echo.
  echo UYARI: halic-medya yeniden acilacak; halic-yayin calisiyorsa durdurulup kapatilacak.
  choice /C EH /N /M "Devam edilsin mi? [E/H]: "
  if errorlevel 2 (
    echo Iptal edildi.
    set "SONUC=0"
    goto :son
  )
)

set "SSH_OPT=-o StrictHostKeyChecking=accept-new -o ServerAliveInterval=15 -o ServerAliveCountMax=8 -o ConnectTimeout=20"

echo.
echo [1/2] Teshis betigi VDS'e kopyalaniyor ^(sifre sorulursa VDS sifresini yazin^)...
pushd "%BETIK_DIZIN%"
scp -P %VDS_SSH_PORT% %SSH_OPT% "%BETIK%" %VDS_KULLANICI%@%VDS_IP%:/tmp/halic_teshis.bat
set "SCP_KOD=%ERRORLEVEL%"
popd
if not "%SCP_KOD%"=="0" (
  echo [HATA] Kopyalama basarisiz ^(scp kod %SCP_KOD%^). IP, kullanici, sifre ve 22 portunu kontrol edin.
  goto :son
)

echo.
echo [2/2] VDS'te okuma adimlari calistiriliyor ^(sifre tekrar sorulabilir^)...
echo ----------------------------------------------------------------
set "UZAK=sed -n 's/^::SH://p' /tmp/halic_teshis.bat | tr -d '\r' > /tmp/halic_teshis.sh && test -s /tmp/halic_teshis.sh && GERI_AC=%GERI_AC% bash /tmp/halic_teshis.sh"
ssh -p %VDS_SSH_PORT% %SSH_OPT% %VDS_KULLANICI%@%VDS_IP% "%UZAK%"
set "SONUC=%ERRORLEVEL%"
echo ----------------------------------------------------------------

echo.
if "%SONUC%"=="0" (
  echo SONUC: TESHIS TAMAMLANDI. Yukaridaki OZET bolumunu kopyalayip paylasin.
) else (
  echo SONUC: ISLEM TAMAMLANAMADI ^(kod %SONUC%^). Yukaridaki satirlara bakin.
)

:son
echo.
if /I not "%VDS_PAUSE%"=="0" pause
exit /b %SONUC%

::SH:#!/bin/bash
::SH:# VDS tarafi betigi: deploy/vds_teshis.bat icinden ayiklanip calistirilir.
::SH:# Varsayilan: SALT-OKUNUR. Yalnizca GERI_AC=1 iken halic-medya'yi geri acar.
::SH:export LC_ALL=C
::SH:SELF=$(readlink -f "$0")
::SH:GERI_AC="${GERI_AC:-0}"
::SH:
::SH:if [ "$(id -u)" != "0" ]; then
::SH:  if command -v sudo >/dev/null 2>&1; then
::SH:    exec sudo -n env GERI_AC="$GERI_AC" bash "$SELF"
::SH:  fi
::SH:  echo "[HATA] root yetkisi gerekli (VDS_KULLANICI=root kullanin)."
::SH:  exit 1
::SH:fi
::SH:
::SH:OZET=()
::SH:ozet_ekle() { OZET+=("$*"); }
::SH:baslik() { echo; echo "== $* =="; }
::SH:girin() { sed 's/^/    /'; }
::SH:port_pid() { ss -ltnp "sport = :$1" 2>/dev/null | grep -o 'pid=[0-9]*' | head -1 | cut -d= -f2; }
::SH:pid_unit() { grep -o '[^/]*\.service' "/proc/$1/cgroup" 2>/dev/null | tail -1; }
::SH:tanimli() { systemctl cat "$1.service" >/dev/null 2>&1; }
::SH:
::SH:# ------------------------------------------------ gizli deger maskeleme
::SH:MASKE=/tmp/halic_maske.py
::SH:cat > "$MASKE" <<'PY'
::SH:import re, sys
::SH:KEY = r"[A-Za-z0-9_.\-]*(?:token|secret|pass|parol|key|anahtar|auth|credential|jeton)[A-Za-z0-9_.\-]*"
::SH:r1 = re.compile(r"(?i)(\b" + KEY + r"[\"']?\s*[=:]\s*[\"']?)([^\"'\s,;}&]+)")
::SH:r2 = re.compile(r"(?i)([?&](?:pass|password|token|key|secret|auth)=)[^&\s\"']+")
::SH:r3 = re.compile(r"(?i)(bearer\s+)\S+")
::SH:r4 = re.compile(r"(?i)(rtmps?://[^\s\"']*?/)([A-Za-z0-9_.\-]{16,})(?=[\s\"'?&]|$)")
::SH:r5 = re.compile(r"\b[A-Za-z0-9_\-]{32,}\b")
::SH:r6 = re.compile(r"(?i)(--?[A-Za-z0-9_\-]*(?:token|secret|pass|parol|key|anahtar|auth)[A-Za-z0-9_\-]*\s+)(?!-)(\S+)")
::SH:for satir in sys.stdin:
::SH:    satir = r3.sub(lambda m: m.group(1) + "***", satir)
::SH:    satir = r6.sub(lambda m: m.group(1) + "***", satir)
::SH:    satir = r1.sub(lambda m: m.group(1) + "***", satir)
::SH:    satir = r2.sub(lambda m: m.group(1) + "***", satir)
::SH:    satir = r4.sub(lambda m: m.group(1) + "***", satir)
::SH:    satir = r5.sub("***", satir)
::SH:    sys.stdout.write(satir)
::SH:PY
::SH:if command -v python3 >/dev/null 2>&1; then
::SH:  mk() { python3 "$MASKE"; }
::SH:else
::SH:  mk() { sed -E 's/(([Tt][Oo][Kk][Ee][Nn]|[Ss][Ee][Cc][Rr][Ee][Tt]|[Pp][Aa][Ss][Ss]|[Kk][Ee][Yy])[A-Za-z0-9_]*[=:][ ]*)[^ ]+/\1***/g; s#(rtmps?://[^ ]*/)[A-Za-z0-9_.-]{16,}#\1***#g'; }
::SH:fi
::SH:
::SH:# ------------------------------------------------ ingest saglik yoklamasi (yalniz GET)
::SH:PROBE=/tmp/halic_probe.py
::SH:cat > "$PROBE" <<'PY'
::SH:import sys, urllib.request, urllib.error
::SH:for yol in ("/ingest/saglik", "/"):
::SH:    url = "http://127.0.0.1:8090" + yol
::SH:    try:
::SH:        yanit = urllib.request.urlopen(urllib.request.Request(url), timeout=4)
::SH:        kod = yanit.status
::SH:        govde = yanit.read(400).decode("utf-8", "replace")
::SH:    except urllib.error.HTTPError as e:
::SH:        kod = e.code
::SH:        try:
::SH:            govde = e.read(400).decode("utf-8", "replace")
::SH:        except Exception:
::SH:            govde = ""
::SH:    except Exception as e:
::SH:        print("GET %s -> baglanti yok (%s)" % (yol, str(e)[:100]))
::SH:        continue
::SH:    print("GET %s -> HTTP %s : %s" % (yol, kod, " ".join(govde.split())[:300]))
::SH:PY
::SH:ingest_yokla() {
::SH:  if command -v python3 >/dev/null 2>&1; then
::SH:    python3 "$PROBE" 2>&1 | mk | girin
::SH:  else
::SH:    echo "    (python3 yok, yoklama atlandi)"
::SH:  fi
::SH:}
::SH:
::SH:# ---------------------------------------------------------------- 1
::SH:baslik "1/6 Sunucu"
::SH:echo "  $(. /etc/os-release 2>/dev/null; echo "${PRETTY_NAME:-linux}") / $(uname -m) / acik: $(uptime -p 2>/dev/null)"
::SH:free -m 2>/dev/null | sed -n '1,2p' | girin
::SH:df -h / 2>/dev/null | sed -n '1,2p' | girin
::SH:
::SH:# ---------------------------------------------------------------- 2
::SH:baslik "2/6 Servis durumlari"
::SH:for u in halic-medya halic-rtmp halic-yayin halic-mediamtx; do
::SH:  if tanimli "$u"; then
::SH:    A=$(systemctl is-active "$u" 2>/dev/null); E=$(systemctl is-enabled "$u" 2>/dev/null)
::SH:    echo "  $u: aktif=$A, acilista=$E"
::SH:    ozet_ekle "$u: aktif=$A, acilista=$E"
::SH:    case "$u" in
::SH:      halic-medya) A_MEDYA="$A" ;;
::SH:      halic-rtmp) A_RTMP="$A" ;;
::SH:      halic-yayin) A_YAYIN="$A"; E_YAYIN="$E" ;;
::SH:    esac
::SH:  else
::SH:    echo "  $u: (tanimli degil)"
::SH:    ozet_ekle "$u: tanimli degil"
::SH:  fi
::SH:done
::SH:bilgi_liste=$(systemctl list-unit-files --type=service --no-legend 2>/dev/null | grep -Ei 'halic|vds|ingest|mediamtx|rtmp|nginx' | awk '{print $1" ("$2")"}')
::SH:echo "  Ilgili tum servisler:"
::SH:echo "${bilgi_liste:-(yok)}" | girin
::SH:
::SH:# ---------------------------------------------------------------- 3
::SH:baslik "3/6 Unit dosyalari (gizli degerler maskeli)"
::SH:for u in halic-medya halic-rtmp; do
::SH:  echo
::SH:  echo "  ### $u.service"
::SH:  if ! tanimli "$u"; then echo "    (tanimli degil)"; continue; fi
::SH:  systemctl cat "$u.service" 2>&1 | mk | girin
::SH:  WD=$(systemctl show -p WorkingDirectory "$u.service" 2>/dev/null | cut -d= -f2-)
::SH:  for ef in $(systemctl cat "$u.service" 2>/dev/null | grep -E '^EnvironmentFile=' | sed -E 's/^EnvironmentFile=-?//'); do
::SH:    echo "  -- EnvironmentFile: $ef"
::SH:    if [ -r "$ef" ]; then grep -vE '^[[:space:]]*(#|$)' "$ef" | mk | girin; else echo "    (okunamadi veya yok)"; fi
::SH:  done
::SH:  for s in $(systemctl cat "$u.service" 2>/dev/null | grep -E '^ExecStart' | grep -oE '[^ =]+\.(py|sh|js)' | sort -u); do
::SH:    case "$s" in /*) yol="$s" ;; *) yol="${WD:-.}/$s" ;; esac
::SH:    if [ -r "$yol" ]; then
::SH:      echo "  -- Betik: $yol ($(wc -l < "$yol") satir, degisim: $(date -r "$yol" '+%Y-%m-%d %H:%M'))"
::SH:      echo "     [ilgili satirlar]"
::SH:      grep -nEi 'rtmp://|rtmps://|/ingest|route\(|environ|PORT|ffmpeg|1935|8090|X-Vds|Popen' "$yol" | head -40 | cut -c1-200 | mk | girin
::SH:    else
::SH:      echo "  -- Betik okunamadi: $yol"
::SH:    fi
::SH:  done
::SH:done
::SH:
::SH:# ---------------------------------------------------------------- 4
::SH:baslik "4/6 Son loglar (maskeli)"
::SH:for cfg in "halic-medya 40" "halic-rtmp 25" "halic-yayin 25"; do
::SH:  set -- $cfg
::SH:  echo
::SH:  echo "  ### $1 (son $2 satir)"
::SH:  if ! tanimli "$1"; then echo "    (tanimli degil)"; continue; fi
::SH:  journalctl -u "$1" -n "$2" --no-pager -o short-iso 2>&1 | cut -c1-260 | mk | girin
::SH:done
::SH:echo
::SH:echo "  ### Son 2 saatte hata/500 izi (halic-medya, halic-rtmp)"
::SH:for u in halic-medya halic-rtmp; do
::SH:  tanimli "$u" || continue
::SH:  SATIRLAR=$(journalctl -u "$u" --since "2 hours ago" --no-pager -o short-iso 2>/dev/null | grep -Ei 'error|traceback|exception|500|broken pipe|failed|refused' | tail -n 8 | cut -c1-260 | mk)
::SH:  echo "    [$u]"
::SH:  if [ -n "$SATIRLAR" ]; then echo "$SATIRLAR" | sed 's/^/      /'; else echo "      (iz yok)"; fi
::SH:done
::SH:
::SH:# ---------------------------------------------------------------- 5
::SH:baslik "5/6 Port, RTMP ve ingest durumu"
::SH:for p in 1935 8090 9997; do
::SH:  PID=$(port_pid "$p")
::SH:  if [ -n "$PID" ]; then
::SH:    U=$(pid_unit "$PID"); C=$(ps -p "$PID" -o comm= 2>/dev/null)
::SH:    echo "  :$p dinleniyor -> pid $PID ($C), unit: ${U:-yok}"
::SH:    ozet_ekle ":$p -> ${U:-surec $C}"
::SH:    [ "$p" = 1935 ] && U_1935="$U"
::SH:    [ "$p" = 8090 ] && U_8090="$U"
::SH:  else
::SH:    echo "  :$p dinlenmiyor"
::SH:    ozet_ekle ":$p dinlenmiyor"
::SH:  fi
::SH:done
::SH:echo "  Dinleme adresleri:"
::SH:ss -ltn 2>/dev/null | grep -E ':(1935|8090|9997)[[:space:]]' | awk '{print "    "$4}'
::SH:for p in 1935 8090; do
::SH:  if timeout 2 bash -c "exec 3<>/dev/tcp/127.0.0.1/$p" 2>/dev/null; then echo "  TCP 127.0.0.1:$p baglanti: ACIK"; else echo "  TCP 127.0.0.1:$p baglanti: KAPALI"; fi
::SH:done
::SH:N1935=$(ss -tn state established '( sport = :1935 )' 2>/dev/null | tail -n +2 | wc -l)
::SH:echo "  1935 uzerindeki kurulmus RTMP baglanti sayisi: $N1935 (yayin basan + okuyan)"
::SH:ozet_ekle "RTMP kurulmus baglanti: $N1935"
::SH:echo "  ffmpeg surecleri (hedef adresleri maskeli):"
::SH:FF=$(pgrep -af ffmpeg 2>/dev/null | grep -v pgrep | cut -c1-220 | mk)
::SH:if [ -n "$FF" ]; then echo "$FF" | sed 's/^/    /'; else echo "    (calisan ffmpeg yok)"; fi
::SH:ozet_ekle "ffmpeg sureci: $(pgrep -c ffmpeg 2>/dev/null || true)"
::SH:if command -v ffmpeg >/dev/null 2>&1; then
::SH:  ENC=$(ffmpeg -hide_banner -encoders 2>/dev/null)
::SH:  X264=yok; echo "$ENC" | grep -q libx264 && X264=var
::SH:  AAC=yok; echo "$ENC" | grep -q ' aac ' && AAC=var
::SH:  echo "  ffmpeg: $(ffmpeg -version 2>/dev/null | head -1 | cut -c1-50) | libx264=$X264 | aac=$AAC"
::SH:  ozet_ekle "ffmpeg: libx264=$X264 aac=$AAC"
::SH:else
::SH:  echo "  ffmpeg: YOK"
::SH:  ozet_ekle "ffmpeg: YOK"
::SH:fi
::SH:if [ -n "$(port_pid 9997)" ] && command -v python3 >/dev/null 2>&1; then
::SH:  echo "  9997 (MediaMTX API?) yoklamasi:"
::SH:  python3 -c 'import urllib.request as u; print(u.urlopen("http://127.0.0.1:9997/v3/paths/list", timeout=3).read(600).decode("utf-8", "replace"))' 2>&1 | mk | cut -c1-300 | girin
::SH:fi
::SH:echo "  Ingest (8090) yerel GET yoklamasi:"
::SH:ingest_yokla
::SH:if command -v ufw >/dev/null 2>&1; then
::SH:  echo "  Guvenlik duvari (ufw):"
::SH:  ufw status 2>/dev/null | head -14 | girin
::SH:fi
::SH:
::SH:# ---------------------------------------------------------------- 6
::SH:baslik "6/6 Depodaki yeni duzen: /opt/halic ve /etc/halic"
::SH:if [ -d /opt/halic ]; then echo "  /opt/halic: mevcut"; else echo "  /opt/halic: YOK"; fi
::SH:if [ -f /opt/halic/moduller/yayin_koprusu/vds_aktarici.py ]; then
::SH:  if grep -q ingest_ffmpeg /opt/halic/moduller/yayin_koprusu/vds_aktarici.py; then echo "  vds_aktarici.py: yeni surum yuklu"; else echo "  vds_aktarici.py: ESKI surum"; fi
::SH:else
::SH:  echo "  vds_aktarici.py: yok"
::SH:fi
::SH:echo "  Yedek klasorleri: $(ls -1 /opt/halic/yedek 2>/dev/null | tail -3 | tr '\n' ' ')"
::SH:if [ -f /etc/halic/halic-yayin.env ]; then
::SH:  echo "  /etc/halic/halic-yayin.env: mevcut (degerler maskeli)"
::SH:  grep -vE '^[[:space:]]*(#|$)' /etc/halic/halic-yayin.env | mk | girin
::SH:  if grep -Eq 'DEGISTIR|ORNEK-ALAN|VDS_IP_ADRESI' /etc/halic/halic-yayin.env; then
::SH:    echo "  >> env icinde SABLON degerleri var (doldurulmamis)"
::SH:    ozet_ekle "halic-yayin.env: SABLON degerleri duruyor"
::SH:  else
::SH:    ozet_ekle "halic-yayin.env: dolu gorunuyor"
::SH:  fi
::SH:else
::SH:  echo "  /etc/halic/halic-yayin.env: YOK"
::SH:  ozet_ekle "halic-yayin.env: yok"
::SH:fi
::SH:id halic >/dev/null 2>&1 && echo "  halic kullanicisi: var" || echo "  halic kullanicisi: yok"
::SH:
::SH:# ---------------------------------------------------------------- GERI ACMA (tek degistiren secenek)
::SH:if [ "$GERI_AC" = "1" ]; then
::SH:  baslik "GERI ACMA: halic-medya"
::SH:  if ! tanimli halic-medya; then
::SH:    echo "  [HATA] halic-medya.service tanimli degil; geri acilamaz."
::SH:    ozet_ekle "GERI AC: halic-medya tanimli degil (yapilamadi)"
::SH:  else
::SH:    if tanimli halic-yayin; then
::SH:      if systemctl is-active --quiet halic-yayin || systemctl is-enabled --quiet halic-yayin 2>/dev/null; then
::SH:        systemctl disable --now halic-yayin >/dev/null 2>&1 && echo "  halic-yayin durduruldu ve acilista kapatildi (8090 cakismasin diye)"
::SH:        ozet_ekle "GERI AC: halic-yayin durduruldu ve kapatildi"
::SH:      fi
::SH:    fi
::SH:    PX=$(port_pid 8090)
::SH:    if [ -n "$PX" ] && [ "$(pid_unit "$PX")" != "halic-medya.service" ]; then
::SH:      echo "  [UYARI] 8090 portunu baska surec tutuyor (pid $PX, unit: $(pid_unit "$PX")); dokunulmadi."
::SH:      ozet_ekle "GERI AC: 8090 baska surecte (dokunulmadi)"
::SH:    fi
::SH:    [ "${A_RTMP:-}" = "active" ] || echo "  [UYARI] halic-rtmp aktif degil; halic-medya buna baglanir (bu betik onu BASLATMAZ)."
::SH:    systemctl reset-failed halic-medya >/dev/null 2>&1
::SH:    if systemctl enable --now halic-medya; then echo "  halic-medya enable --now: tamam"; else echo "  [HATA] halic-medya baslatilamadi"; fi
::SH:    sleep 4
::SH:    if systemctl is-active --quiet halic-medya; then
::SH:      echo "  halic-medya: calisiyor"
::SH:      ozet_ekle "GERI AC: halic-medya calisiyor"
::SH:    else
::SH:      echo "  [HATA] halic-medya calismiyor; son loglar:"
::SH:      journalctl -u halic-medya -n 20 --no-pager -o short-iso 2>&1 | cut -c1-260 | mk | girin
::SH:      ozet_ekle "GERI AC: halic-medya BASLAMADI"
::SH:    fi
::SH:    PY8=$(port_pid 8090)
::SH:    if [ -n "$PY8" ]; then echo "  :8090 -> $(pid_unit "$PY8")"; U_8090="$(pid_unit "$PY8")"; else echo "  :8090 hala dinlenmiyor"; fi
::SH:    echo "  Ingest yoklamasi (geri acma sonrasi):"
::SH:    ingest_yokla
::SH:  fi
::SH:fi
::SH:
::SH:# ---------------------------------------------------------------- OZET
::SH:echo
::SH:echo "=================== OZET ==================="
::SH:for s in "${OZET[@]}"; do echo " $s"; done
::SH:echo " ----------------------------------------"
::SH:if [ -z "$(port_pid 8090)" ]; then
::SH:  if [ "${A_MEDYA:-}" != "active" ]; then
::SH:    echo " >> 8090'i kimse dinlemiyor ve halic-medya KAPALI: Render'in parcalari bos gidiyor."
::SH:    echo "    Eski alicayi geri acmak icin: vds_teshis.bat geri-ac"
::SH:  else
::SH:    echo " >> halic-medya 'active' ama 8090 dinlenmiyor: loglara bakin (4/6)."
::SH:  fi
::SH:elif [ "${U_8090:-}" = "halic-medya.service" ]; then
::SH:  echo " >> 8090'i eski alici (halic-medya) tutuyor."
::SH:elif [ "${U_8090:-}" = "halic-yayin.service" ]; then
::SH:  echo " >> 8090'i yeni alici (halic-yayin) tutuyor."
::SH:fi
::SH:if [ "${A_YAYIN:-}" = "active" ] && [ "${A_MEDYA:-}" = "active" ]; then
::SH:  echo " >> UYARI: halic-yayin ve halic-medya birlikte aktif; 8090 icin yarisirlar."
::SH:fi
::SH:if [ -z "$(port_pid 1935)" ]; then
::SH:  echo " >> 1935 (RTMP) dinlenmiyor: ffmpeg yayin basamaz."
::SH:fi
::SH:if [ "$GERI_AC" = "1" ]; then
::SH:  echo " >> Bu calismada YALNIZCA halic-medya (ve gerekirse halic-yayin) durumu degistirildi."
::SH:else
::SH:  echo " >> Bu calisma salt-okunurdu; hicbir sey degistirilmedi."
::SH:fi
::SH:echo "============================================"
::SH:rm -f /tmp/halic_teshis.bat "$MASKE" "$PROBE" "$SELF"
::SH:exit 0

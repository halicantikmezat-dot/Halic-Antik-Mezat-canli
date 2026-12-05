@echo off
setlocal EnableExtensions
REM ============================================================================
REM  VDS (94.102.2.52) SALT-OKUNUR halic-yayin TESHISI  -  8090 neden acilmiyor?
REM
REM  VDS'te hicbir servisi baslatmaz, durdurmaz, hicbir ayari degistirmez; yalnizca okur ve
REM  ekrana yazar (VDS'te tek iz: gecici /tmp dosyalari, cikista silinir):
REM    1. halic-yayin servis durumu: aktif mi, son cikis kodu, yeniden baslama sayisi, unit ve drop-in.
REM    2. Son journal satirlari ve /var/log/halic-yayin kayitlari (gizli degerler maskelenir).
REM    3. /usr/bin/python3 surumu (3.7'den eskiyse ThreadingHTTPServer yoktur) ve PATH'teki python3.
REM    4. halic kullanicisi: var mi, /opt/halic ve deploy dosyalarini okuyabiliyor mu, dizin izinleri.
REM    5. halic kullanicisi ve root icin /usr/bin/python3 ile flask, requests ve vds_aktarici
REM       ice aktarma denemesi (sunucu BASLATILMAZ, 8090'a dokunulmaz).
REM    6. 8090/1935 portlarinin sahibi, halic-medya/halic-rtmp durumu, halic-yayin.env durumu (maskeli).
REM    Sonunda OZET ve OLASI NEDEN satirlari yazilir.
REM
REM  Kullanim:  deploy\vds_yayin_log.bat           (cift tikla veya cmd'den)
REM  Secenek (cmd'den):
REM    vds_yayin_log.bat uzun     journal icin 300 satir (varsayilan 80)
REM  Ortam degiskenleri (istege bagli):
REM    VDS_IP (varsayilan 94.102.2.52), VDS_KULLANICI (root), VDS_SSH_PORT (22),
REM    VDS_LOG_SATIR (journal satir sayisi), VDS_PAUSE=0 (sonunda bekleme)
REM
REM  NOT: Sifre 2 kez sorulur (kopyalama + calistirma). Canli yayin acikken de guvenle calisir.
REM  NOT: Bu dosya ASCII'dir ve Windows 10+ ile gelen ssh ve scp kullanir.
REM  NOT: "::SH:" ile baslayan satirlar VDS'te calisan betiktir; dosyanin sonunda
REM       durur ve Windows tarafindan okunmaz (exit /b sonrasi).
REM ============================================================================

if not defined VDS_IP set "VDS_IP=94.102.2.52"
if not defined VDS_KULLANICI set "VDS_KULLANICI=root"
if not defined VDS_SSH_PORT set "VDS_SSH_PORT=22"
if not defined VDS_LOG_SATIR set "VDS_LOG_SATIR=80"
set "SONUC=1"
set "BETIK=%~nx0"
set "BETIK_DIZIN=%~dp0"
for %%A in (%*) do (
  if /I "%%~A"=="uzun" set "VDS_LOG_SATIR=300"
)

echo.
echo ================================================================
echo   VDS halic-yayin TESHIS ^(salt-okunur^)  -  %VDS_KULLANICI%@%VDS_IP%:%VDS_SSH_PORT%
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

set "SSH_OPT=-o StrictHostKeyChecking=accept-new -o ServerAliveInterval=15 -o ServerAliveCountMax=8 -o ConnectTimeout=20"

echo.
echo [1/2] Teshis betigi VDS'e kopyalaniyor ^(sifre sorulursa VDS sifresini yazin^)...
pushd "%BETIK_DIZIN%"
scp -P %VDS_SSH_PORT% %SSH_OPT% "%BETIK%" %VDS_KULLANICI%@%VDS_IP%:/tmp/halic_yayin_log.bat
set "SCP_KOD=%ERRORLEVEL%"
popd
if not "%SCP_KOD%"=="0" (
  echo [HATA] Kopyalama basarisiz ^(scp kod %SCP_KOD%^). IP, kullanici, sifre ve 22 portunu kontrol edin.
  goto :son
)

echo.
echo [2/2] VDS'te okuma adimlari calistiriliyor ^(sifre tekrar sorulabilir^)...
echo ----------------------------------------------------------------
set "UZAK=sed -n 's/^::SH://p' /tmp/halic_yayin_log.bat | tr -d '\r' > /tmp/halic_yayin_log.sh && test -s /tmp/halic_yayin_log.sh && LOG_SATIR=%VDS_LOG_SATIR% bash /tmp/halic_yayin_log.sh"
ssh -t -p %VDS_SSH_PORT% %SSH_OPT% %VDS_KULLANICI%@%VDS_IP% "%UZAK%"
set "SONUC=%ERRORLEVEL%"
echo ----------------------------------------------------------------

echo.
if "%SONUC%"=="0" (
  echo SONUC: TESHIS TAMAMLANDI. Yukaridaki OZET ve OLASI NEDEN bolumunu paylasin.
  echo        Jeton ve parolalar maskelidir; yine de paylasmadan once goz atin.
) else (
  echo SONUC: ISLEM TAMAMLANAMADI ^(kod %SONUC%^). Yukaridaki satirlara bakin.
)

:son
echo.
if /I not "%VDS_PAUSE%"=="0" pause
exit /b %SONUC%

::SH:#!/bin/bash
::SH:# VDS tarafi betigi: deploy/vds_yayin_log.bat icinden ayiklanip calistirilir. SALT-OKUNUR.
::SH:# Servis baslatmaz/durdurmaz, dosya degistirmez. Cikis kodu: 0 = teshis tamam.
::SH:export LC_ALL=C
::SH:umask 077
::SH:SELF=$(readlink -f "$0")
::SH:LOG_SATIR="${LOG_SATIR:-80}"
::SH:case "$LOG_SATIR" in ''|*[!0-9]*) LOG_SATIR=80 ;; esac
::SH:[ "$LOG_SATIR" -gt 400 ] && LOG_SATIR=400
::SH:[ "$LOG_SATIR" -lt 10 ] && LOG_SATIR=10
::SH:
::SH:if [ "$(id -u)" != "0" ] && [ -z "$H_SUDO_DENENDI" ] && command -v sudo >/dev/null 2>&1 && sudo -n true 2>/dev/null; then
::SH:  exec sudo -n env H_SUDO_DENENDI=1 LOG_SATIR="$LOG_SATIR" bash "$SELF"
::SH:fi
::SH:KOK=0; [ "$(id -u)" = "0" ] && KOK=1
::SH:
::SH:BIRIM=halic-yayin
::SH:HEDEF="${H_HEDEF:-/opt/halic}"
::SH:ETC=/etc/halic
::SH:ENVD=$ETC/halic-yayin.env
::SH:PY="${H_PY:-/usr/bin/python3}"
::SH:OZET=()
::SH:NEDENLER=()
::SH:
::SH:ok()     { echo "  [OK]    $*"; OZET+=("OK     $*"); }
::SH:bilgi()  { echo "  [BILGI] $*"; }
::SH:uyari()  { echo "  [UYARI] $*"; OZET+=("UYARI  $*"); }
::SH:hata()   { echo "  [HATA]  $*"; OZET+=("HATA   $*"); }
::SH:baslik() { echo; echo "== $* =="; }
::SH:girin()  { sed 's/^/    /'; }
::SH:port_pid()  { ss -ltnp "sport = :$1" 2>/dev/null | grep -o 'pid=[0-9]*' | head -1 | cut -d= -f2; }
::SH:pid_unit()  { [ -n "$1" ] && grep -o '[^/]*\.service' "/proc/$1/cgroup" 2>/dev/null | tail -1; }
::SH:neden()  { NEDENLER+=("$*"); }
::SH:
::SH:temizle() { rm -f /tmp/halic_yayin_log.bat /tmp/halic_ylog_maske.py "$SELF"; }
::SH:trap temizle EXIT
::SH:
::SH:# ------------------------------------------------ gizli deger maskeleme
::SH:cat > /tmp/halic_ylog_maske.py <<'PY'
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
::SH:  mk() { python3 /tmp/halic_ylog_maske.py; }
::SH:else
::SH:  mk() { sed -E 's/(([Tt][Oo][Kk][Ee][Nn]|[Ss][Ee][Cc][Rr][Ee][Tt]|[Pp][Aa][Ss][Ss]|[Kk][Ee][Yy])[A-Za-z0-9_]*[=:][ ]*)[^ ]+/\1***/g; s#(rtmps?://[^ ]*/)[A-Za-z0-9_.-]{16,}#\1***#g'; }
::SH:fi
::SH:
::SH:# systemd cikis kodu aciklamasi
::SH:kod_acikla() {
::SH:  case "$1" in
::SH:    0)   echo "temiz cikis (0)" ;;
::SH:    1)   echo "uygulama hatasi (python istisnasi); journal satirlarina bakin" ;;
::SH:    2)   echo "komut/arguman hatasi (2)" ;;
::SH:    200) echo "CHDIR: WorkingDirectory (/opt/halic) acilamadi; dizin yok veya halic girilemiyor" ;;
::SH:    203) echo "EXEC: ExecStart calistirilamadi; /usr/bin/python3 veya vds_baslat.py yok/yetkisiz" ;;
::SH:    205) echo "LIMITS/STDIN: kaynak siniri hatasi (205)" ;;
::SH:    206) echo "OOM_ADJUST hatasi (206)" ;;
::SH:    214) echo "SETSID hatasi (214)" ;;
::SH:    216) echo "GROUP: halic grubu yok (216)" ;;
::SH:    217) echo "USER: halic kullanicisi yok (217)" ;;
::SH:    226) echo "NAMESPACE: ProtectSystem/PrivateTmp kurulamadi (226)" ;;
::SH:    *)   echo "kod $1" ;;
::SH:  esac
::SH:}
::SH:
::SH:echo "================================================================"
::SH:echo " VDS halic-yayin teshis (SALT-OKUNUR)  -  $(date '+%Y-%m-%d %H:%M:%S')  -  $(hostname 2>/dev/null)"
::SH:echo "================================================================"
::SH:[ "$KOK" = 1 ] || uyari "root degilim: bazi okumalar (journal, /etc/halic) eksik kalabilir"
::SH:
::SH:# ---------------------------------------------------------------- 1
::SH:baslik "1/6 halic-yayin servis durumu"
::SH:MAINST=""; RESULT=""; ACT=""
::SH:if ! command -v systemctl >/dev/null 2>&1; then
::SH:  hata "systemctl bulunamadi"
::SH:elif ! systemctl cat "$BIRIM.service" >/dev/null 2>&1; then
::SH:  hata "$BIRIM.service tanimli degil (unit kurulmamis)"
::SH:  neden "halic-yayin unit dosyasi kurulu degil; once vds_guncelle.bat ile unit'lerin kurulmasi gerekir."
::SH:else
::SH:  ACT=$(systemctl is-active "$BIRIM" 2>&1)
::SH:  ENB=$(systemctl is-enabled "$BIRIM" 2>&1)
::SH:  PROPS=$(systemctl show "$BIRIM" --no-pager -p ActiveState -p SubState -p Result -p ExecMainStatus -p ExecMainCode -p NRestarts -p MainPID -p User -p Slice -p FragmentPath -p DropInPaths -p ExecMainStartTimestamp -p ExecMainExitTimestamp 2>&1)
::SH:  MAINST=$(echo "$PROPS" | sed -n 's/^ExecMainStatus=//p')
::SH:  RESULT=$(echo "$PROPS" | sed -n 's/^Result=//p')
::SH:  NRES=$(echo "$PROPS" | sed -n 's/^NRestarts=//p')
::SH:  echo "$PROPS" | girin
::SH:  case "$ACT" in
::SH:    active)     ok "halic-yayin aktif (acilista: $ENB)" ;;
::SH:    activating) hata "halic-yayin 'activating' (otomatik yeniden baslama dongusu, NRestarts=${NRES:-?}); servis calisip cokuyor" ;;
::SH:    failed)     hata "halic-yayin 'failed' (Result=$RESULT)" ;;
::SH:    *)          uyari "halic-yayin durumu: $ACT (acilista: $ENB)" ;;
::SH:  esac
::SH:  if [ -n "$MAINST" ] && [ "$MAINST" != "0" ]; then
::SH:    AC=$(kod_acikla "$MAINST")
::SH:    hata "son ana surec cikisi: $AC"
::SH:    case "$MAINST" in
::SH:      200) neden "WorkingDirectory=/opt/halic acilamiyor (CHDIR 200): dizin yok ya da halic kullanicisi giremiyor." ;;
::SH:      203) neden "ExecStart calistirilamiyor (EXEC 203): /usr/bin/python3 veya /opt/halic/deploy/vds_baslat.py yok ya da halic erisemiyor." ;;
::SH:      216|217) neden "User=halic / Group=halic tanimsiz (status $MAINST): halic kullanicisi yok." ;;
::SH:      226) neden "systemd sandbox ayari uygulanamadi (NAMESPACE 226): eski cekirdek/systemd olabilir." ;;
::SH:    esac
::SH:  fi
::SH:  [ "$RESULT" = "oom-kill" ] && neden "servis bellek yetersizliginden oldurulmus (oom-kill)."
::SH:  [ "$RESULT" = "start-limit-hit" ] && uyari "baslatma siniri asilmis (start-limit-hit)"
::SH:  echo
::SH:  echo "  -- unit dosyasi ve drop-in'ler (systemctl cat) --"
::SH:  systemctl cat "$BIRIM.service" 2>&1 | mk | cut -c1-300 | girin
::SH:  echo
::SH:  echo "  -- systemctl status (maskeli) --"
::SH:  systemctl status "$BIRIM" --no-pager -l -n 0 2>&1 | mk | cut -c1-300 | girin
::SH:fi
::SH:
::SH:# ---------------------------------------------------------------- 2
::SH:baslik "2/6 Son journal ve log satirlari (son $LOG_SATIR satir, maskeli)"
::SH:if command -v journalctl >/dev/null 2>&1; then
::SH:  JR=$(journalctl -u "$BIRIM" --no-pager -n "$LOG_SATIR" -o short-iso 2>&1) || JR=$(journalctl -u "$BIRIM" --no-pager -n "$LOG_SATIR" 2>&1)
::SH:  if [ -z "$JR" ]; then
::SH:    uyari "journal bos veya okunamadi"
::SH:  else
::SH:    echo "$JR" | mk | cut -c1-400 | girin
::SH:  fi
::SH:  echo
::SH:  if echo "$JR" | grep -qE "ModuleNotFoundError|ImportError"; then
::SH:    MODSATIR=$(echo "$JR" | grep -E "ModuleNotFoundError|ImportError" | tail -1 | cut -c1-200)
::SH:    hata "journal: $MODSATIR"
::SH:    neden "Python modulu bulunamiyor: $(echo "$MODSATIR" | sed 's/^.*\(ModuleNotFoundError\|ImportError\)/\1/')"
::SH:  fi
::SH:  if echo "$JR" | grep -qE "Address already in use|Errno 98"; then
::SH:    hata "journal: 8090 baska surec tarafindan tutuluyor (Address already in use)"
::SH:    neden "8090 portu baska surecte; port sahibi bolum 6'da yazilidir."
::SH:  fi
::SH:  if echo "$JR" | grep -qE "Permission denied|PermissionError"; then
::SH:    hata "journal: izin hatasi (Permission denied)"
::SH:    neden "Dosya/dizin izin hatasi: bolum 4'teki halic okuma sonuclarina bakin."
::SH:  fi
::SH:  if echo "$JR" | grep -qE "SyntaxError"; then
::SH:    hata "journal: SyntaxError (Python surumu koda uygun degil olabilir)"
::SH:    neden "SyntaxError: VDS'teki python3 surumu vds_aktarici.py icin cok eski olabilir."
::SH:  fi
::SH:else
::SH:  uyari "journalctl bulunamadi"
::SH:fi
::SH:echo "  -- /var/log/halic-yayin --"
::SH:if [ -d /var/log/halic-yayin ]; then
::SH:  ls -la /var/log/halic-yayin 2>&1 | girin
::SH:  SON=$(ls -t /var/log/halic-yayin 2>/dev/null | head -1)
::SH:  if [ -n "$SON" ] && [ -f "/var/log/halic-yayin/$SON" ]; then
::SH:    echo "    -- en yeni dosya: $SON (son 15 satir) --"
::SH:    tail -n 15 "/var/log/halic-yayin/$SON" 2>&1 | mk | cut -c1-300 | girin
::SH:  else
::SH:    bilgi "log klasoru bos"
::SH:  fi
::SH:else
::SH:  bilgi "/var/log/halic-yayin yok (servis hic baslamamis olabilir)"
::SH:fi
::SH:
::SH:# ---------------------------------------------------------------- 3
::SH:baslik "3/6 Python surumu"
::SH:PYV=""; PYESKI=0
::SH:if [ -x "$PY" ]; then
::SH:  PYV=$("$PY" -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])' 2>&1)
::SH:  bilgi "$PY -> $(readlink -f "$PY")  surum: $PYV"
::SH:  if "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 7) else 1)' 2>/dev/null; then
::SH:    ok "$PY surumu $PYV (3.7+ tamam; ThreadingHTTPServer mevcut)"
::SH:  else
::SH:    PYESKI=1
::SH:    hata "$PY surumu $PYV: 3.7'den eski; ThreadingHTTPServer yok, vds_aktarici baslamaz"
::SH:    neden "Python $PYV cok eski (3.7+ gerekir): vds_aktarici.py ThreadingHTTPServer ice aktariyor."
::SH:  fi
::SH:else
::SH:  hata "$PY yok veya calistirilabilir degil"
::SH:  neden "$PY bulunamadi: unit ExecStart'i bu yolu kullaniyor (203/EXEC)."
::SH:fi
::SH:PP=$(command -v python3 2>/dev/null)
::SH:if [ -n "$PP" ]; then
::SH:  bilgi "PATH'teki python3: $PP -> $(readlink -f "$PP")  ($("$PP" --version 2>&1))"
::SH:  if [ -x "$PY" ] && [ "$(readlink -f "$PP")" != "$(readlink -f "$PY")" ]; then
::SH:    uyari "PATH'teki python3 ile $PY FARKLI: paketler yanlis python'a kurulmus olabilir"
::SH:  fi
::SH:fi
::SH:echo "  -- diger python surumleri --"
::SH:ls -1 /usr/bin/python3* /usr/local/bin/python3* 2>/dev/null | girin
::SH:ls /usr/lib/python3*/EXTERNALLY-MANAGED >/dev/null 2>&1 && bilgi "sistem python'u 'externally-managed' (pip ile sistem geneline kurulum engellenir; apt python3-flask python3-requests gerekir)"
::SH:echo "  -- dpkg paketleri --"
::SH:dpkg -l python3-flask python3-requests 2>&1 | grep -E '^(ii|un|rc|dpkg)' | cut -c1-120 | girin
::SH:
::SH:# ---------------------------------------------------------------- 4
::SH:baslik "4/6 halic kullanicisi ve izinler"
::SH:HVAR=0; HHOME=/
::SH:if id halic >/dev/null 2>&1; then
::SH:  HVAR=1
::SH:  HHOME=$(getent passwd halic | cut -d: -f6)
::SH:  ok "halic kullanicisi var: $(id halic)"
::SH:  bilgi "ev dizini: ${HHOME:-?}  kabuk: $(getent passwd halic | cut -d: -f7)"
::SH:else
::SH:  hata "halic kullanicisi YOK (unit User=halic)"
::SH:  neden "halic kullanicisi/grubu yok (status 217/USER): useradd -r halic gerekir."
::SH:fi
::SH:echo "  -- sahip ve izinler --"
::SH:for p in "$HEDEF" "$HEDEF/deploy" "$HEDEF/deploy/vds_baslat.py" "$HEDEF/moduller" "$HEDEF/moduller/yayin_koprusu/vds_aktarici.py" "$HEDEF/moduller/sosyal_havuz/durum_deposu.py" "$HEDEF/moduller/sosyal_havuz/yayin_hedefleri.py" "$ETC" "$ENVD" /var/log/halic-yayin; do
::SH:  if [ -e "$p" ]; then ls -ld "$p" 2>&1 | girin; else echo "    YOK: $p"; fi
::SH:done
::SH:command -v namei >/dev/null 2>&1 && [ -e "$HEDEF/deploy/vds_baslat.py" ] && { echo "  -- yol zinciri izinleri (namei) --"; namei -mo "$HEDEF/deploy/vds_baslat.py" 2>&1 | girin; }
::SH:
::SH:if command -v runuser >/dev/null 2>&1; then
::SH:  AS_HALIC() { runuser -u halic -- "$@"; }
::SH:elif command -v sudo >/dev/null 2>&1; then
::SH:  AS_HALIC() { sudo -n -u halic "$@"; }
::SH:else
::SH:  AS_HALIC() { return 99; }
::SH:fi
::SH:if [ "$HVAR" = 1 ] && [ "$KOK" = 1 ]; then
::SH:  echo "  -- halic olarak okuma denemesi --"
::SH:  AS_HALIC true 2>/dev/null; HKOD=$?
::SH:  if [ "$HKOD" != 0 ]; then
::SH:    uyari "halic olarak komut calistirilamadi (runuser/sudo yok veya basarisiz, kod $HKOD); okuma denemesi atlandi"
::SH:  else
::SH:    HOKUNAMAYAN=0
::SH:    for d in "$HEDEF" "$HEDEF/deploy" "$HEDEF/moduller"; do
::SH:      if [ -d "$d" ]; then
::SH:        if AS_HALIC test -x "$d" 2>/dev/null; then ok "halic dizine girebilir: $d"; else hata "halic dizine GIREMIYOR: $d"; HOKUNAMAYAN=1; fi
::SH:      fi
::SH:    done
::SH:    for f in "$HEDEF/deploy/vds_baslat.py" "$HEDEF/moduller/yayin_koprusu/vds_aktarici.py" "$HEDEF/moduller/sosyal_havuz/durum_deposu.py" "$HEDEF/moduller/sosyal_havuz/yayin_hedefleri.py"; do
::SH:      if [ -f "$f" ]; then
::SH:        if AS_HALIC test -r "$f" 2>/dev/null; then ok "halic okuyabilir: $f"; else hata "halic OKUYAMIYOR: $f"; HOKUNAMAYAN=1; fi
::SH:      else
::SH:        hata "dosya YOK: $f"; HOKUNAMAYAN=1
::SH:      fi
::SH:    done
::SH:    [ "$HOKUNAMAYAN" = 1 ] && neden "halic kullanicisi /opt/halic dosyalarini okuyamiyor veya dosya eksik: sahiplik (chown -R halic:halic /opt/halic) ve dosya varligi kontrol edilmeli."
::SH:  fi
::SH:fi
::SH:
::SH:# ---------------------------------------------------------------- 5
::SH:baslik "5/6 flask / requests / vds_aktarici ice aktarma denemesi (sunucu BASLATILMAZ)"
::SH:cat > /tmp/halic_ylog_deneme.py <<'PY'
::SH:import sys, types, traceback
::SH:kok = sys.argv[1]
::SH:print("python=%s  exe=%s" % (sys.version.split()[0], sys.executable))
::SH:sys.path.insert(0, kok)
::SH:for ad, alt in (("moduller", ""), ("moduller.sosyal_havuz", "/sosyal_havuz"), ("moduller.yayin_koprusu", "/yayin_koprusu")):
::SH:    p = types.ModuleType(ad)
::SH:    p.__path__ = [kok + "/moduller" + alt]
::SH:    sys.modules[ad] = p
::SH:
::SH:def surum(ad):
::SH:    try:
::SH:        from importlib.metadata import version
::SH:        return version(ad)
::SH:    except Exception:
::SH:        return getattr(sys.modules.get(ad), "__version__", "?")
::SH:
::SH:kod = 0
::SH:for ad in ("flask", "requests"):
::SH:    try:
::SH:        m = __import__(ad)
::SH:        print("OK    %s %s  (%s)" % (ad, surum(ad), getattr(m, "__file__", "?")))
::SH:    except Exception as e:
::SH:        print("HATA  %s: %s: %s" % (ad, type(e).__name__, e))
::SH:        kod = 3
::SH:try:
::SH:    from http.server import ThreadingHTTPServer
::SH:    print("OK    http.server.ThreadingHTTPServer")
::SH:except Exception as e:
::SH:    print("HATA  ThreadingHTTPServer: %s: %s" % (type(e).__name__, e))
::SH:    kod = 3
::SH:if kod == 0:
::SH:    try:
::SH:        __import__("moduller.yayin_koprusu.vds_aktarici")
::SH:        print("OK    vds_aktarici ice aktarildi (sunucu baslatilmadi)")
::SH:    except BaseException:
::SH:        print("HATA  vds_aktarici ice aktarilamadi:")
::SH:        traceback.print_exc(file=sys.stdout)
::SH:        kod = 4
::SH:sys.exit(kod)
::SH:PY
::SH:chmod 644 /tmp/halic_ylog_deneme.py
::SH:temizle() { rm -f /tmp/halic_yayin_log.bat /tmp/halic_ylog_maske.py /tmp/halic_ylog_deneme.py "$SELF"; }
::SH:
::SH:KOD_HALIC=""; KOD_ROOT=""
::SH:if [ -x "$PY" ] && [ -d "$HEDEF/moduller" ]; then
::SH:  if [ "$HVAR" = 1 ] && [ "$KOK" = 1 ]; then
::SH:    echo "  -- halic kullanicisi ile ($PY, unit ile ayni) --"
::SH:    HOUT=$(cd / && AS_HALIC env HOME="$HHOME" PYTHONDONTWRITEBYTECODE=1 "$PY" /tmp/halic_ylog_deneme.py "$HEDEF" 2>&1); KOD_HALIC=$?
::SH:    echo "$HOUT" | mk | cut -c1-300 | girin
::SH:    case "$KOD_HALIC" in
::SH:      0)  ok "halic ile: flask, requests ve vds_aktarici ice aktarma tamam" ;;
::SH:      99) uyari "halic ile deneme yapilamadi (runuser/sudo yok)" ;;
::SH:      3)  hata "halic ile: flask/requests/ThreadingHTTPServer ice aktarilamadi" ;;
::SH:      4)  hata "halic ile: vds_aktarici ice aktarilamadi (traceback yukarida)" ;;
::SH:      *)  hata "halic ile deneme kod $KOD_HALIC dondurdu" ;;
::SH:    esac
::SH:  else
::SH:    uyari "halic ile deneme atlandi (halic yok veya root degilim)"
::SH:  fi
::SH:  echo "  -- root ile (karsilastirma, $PY) --"
::SH:  ROUT=$(cd / && env PYTHONDONTWRITEBYTECODE=1 "$PY" /tmp/halic_ylog_deneme.py "$HEDEF" 2>&1); KOD_ROOT=$?
::SH:  echo "$ROUT" | mk | cut -c1-300 | girin
::SH:  if [ "$KOD_ROOT" = 0 ]; then ok "mevcut kullanici ile ice aktarma tamam"; else hata "mevcut kullanici ile de ice aktarma basarisiz (kod $KOD_ROOT)"; fi
::SH:  if [ "$KOD_ROOT" = 0 ] && [ -n "$KOD_HALIC" ] && [ "$KOD_HALIC" != 0 ] && [ "$KOD_HALIC" != 99 ]; then
::SH:    neden "root ile ice aktarma TAMAM ama halic ile basarisiz: paketler halic'in goremedigi yere kurulmus (ornegin /root/.local) veya halic dosya izni eksik."
::SH:  elif [ "$KOD_ROOT" = 3 ]; then
::SH:    neden "flask/requests $PY icin kurulu degil (pip baska python'a kurmus olabilir). Cozum: apt install python3-flask python3-requests."
::SH:  elif [ "$KOD_ROOT" = 4 ] || [ "$KOD_HALIC" = 4 ]; then
::SH:    neden "vds_aktarici.py ice aktarma hatasi: traceback satirlari yukaridadir (ornegin eksik dosya veya surum uyumsuzlugu)."
::SH:  fi
::SH:else
::SH:  uyari "ice aktarma denemesi atlandi ($PY veya $HEDEF/moduller yok)"
::SH:fi
::SH:
::SH:# ---------------------------------------------------------------- 6
::SH:baslik "6/6 Portlar, diger servisler ve halic-yayin.env"
::SH:P8090=$(port_pid 8090); P1935=$(port_pid 1935)
::SH:if [ -n "$P8090" ]; then
::SH:  UX=$(pid_unit "$P8090")
::SH:  bilgi "8090 DINLENIYOR: pid $P8090 unit: ${UX:-bilinmiyor}"
::SH:  if [ "$UX" = "halic-yayin.service" ]; then ok "8090'i halic-yayin tutuyor"; else uyari "8090'i halic-yayin DEGIL, ${UX:-baska surec} tutuyor"; fi
::SH:else
::SH:  hata "8090 dinlenmiyor (kimse bagli degil)"
::SH:fi
::SH:if [ -n "$P1935" ]; then bilgi "1935 DINLENIYOR: pid $P1935 unit: $(pid_unit "$P1935")"; else uyari "1935 dinlenmiyor"; fi
::SH:for u in halic-medya halic-rtmp halic-mediamtx halic-yayin; do
::SH:  bilgi "$u: aktif=$(systemctl is-active "$u" 2>/dev/null)  acilista=$(systemctl is-enabled "$u" 2>/dev/null)"
::SH:done
::SH:echo "  -- halic-yayin.env (yalniz anahtar adlari ve durum; degerler yazdirilmaz) --"
::SH:if [ -f "$ENVD" ]; then
::SH:  if [ -r "$ENVD" ]; then
::SH:    ANAHTARLAR=$(grep -E '^[A-Za-z_][A-Za-z0-9_]*=' "$ENVD" | cut -d= -f1 | tr '\n' ' ')
::SH:    echo "    anahtarlar: $ANAHTARLAR"
::SH:    TOK=$(sed -n 's/^VDS_SYNC_TOKEN=//p' "$ENVD" | head -1 | tr -d '"' | tr -d "'" | tr -d '\r')
::SH:    if [ -z "$TOK" ]; then hata "VDS_SYNC_TOKEN bos"
::SH:    elif echo "$TOK" | grep -q 'DEGISTIR'; then hata "VDS_SYNC_TOKEN hala sablon degerinde"
::SH:    else ok "VDS_SYNC_TOKEN dolu (${#TOK} karakter; deger gosterilmez)"; fi
::SH:    echo "    VDS_INGEST_PORT=$(sed -n 's/^VDS_INGEST_PORT=//p' "$ENVD" | head -1 | tr -d '\r')  VDS_IP=$(sed -n 's/^VDS_IP=//p' "$ENVD" | head -1 | tr -d '\r')"
::SH:    GECERSIZ=$(grep -nvE '^[[:space:]]*(#.*)?$|^[A-Za-z_][A-Za-z0-9_]*=' "$ENVD" | wc -l)
::SH:    [ "$GECERSIZ" -gt 0 ] && uyari "env dosyasinda anahtar=deger bicimine uymayan $GECERSIZ satir var (satir no: $(grep -nvE '^[[:space:]]*(#.*)?$|^[A-Za-z_][A-Za-z0-9_]*=' "$ENVD" | cut -d: -f1 | tr '\n' ' '))"
::SH:    grep -q $'\r' "$ENVD" && uyari "env dosyasinda CRLF (Windows satir sonu) var; degerlere gizli CR eklenir"
::SH:  else
::SH:    uyari "env dosyasi okunamadi (root degilim)"
::SH:  fi
::SH:else
::SH:  hata "$ENVD yok"
::SH:fi
::SH:
::SH:# ---------------------------------------------------------------- OZET
::SH:echo
::SH:echo "=================== OZET ==================="
::SH:for s in "${OZET[@]}"; do echo " $s"; done
::SH:echo " ----------------------------------------"
::SH:echo " OLASI NEDEN:"
::SH:if [ "${#NEDENLER[@]}" -gt 0 ]; then
::SH:  for s in "${NEDENLER[@]}"; do echo "  * $s"; done
::SH:else
::SH:  if [ "$ACT" = "active" ] && [ -n "$P8090" ]; then
::SH:    echo "  * Servis su an calisiyor ve 8090 dinleniyor; sorun gecici veya onar betigindeki dogrulamayla ilgili olabilir."
::SH:  else
::SH:    echo "  * Otomatik tespit edilemedi. Bolum 2'deki journal satirlarini ve bolum 5'teki ice aktarma ciktisini paylasin."
::SH:  fi
::SH:fi
::SH:echo "============================================"
::SH:echo " Bu betik hicbir seyi degistirmedi (yalnizca okudu)."
::SH:exit 0

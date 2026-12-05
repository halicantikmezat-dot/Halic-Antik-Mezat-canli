@echo off
setlocal EnableExtensions
REM ============================================================================
REM  VDS (94.102.2.52) TEK TIK GUNCELLEME
REM
REM  Ne yapar (OpenSSH ile, VDS'e elle komut yazmaniz gerekmez):
REM    1. PC'deki su dosyalari paketler ve VDS'e kopyalar:
REM         moduller\yayin_koprusu\vds_aktarici.py
REM         moduller\sosyal_havuz\durum_deposu.py
REM         moduller\sosyal_havuz\yayin_hedefleri.py
REM         deploy\  (systemd, mediamtx.yml, env ornegi, vds_baslat.py, ...)
REM    2. VDS'te /opt/halic, python/flask/requests, ffmpeg (libx264+aac) ve
REM       mediamtx durumunu kontrol eder; eksik paketleri apt ile kurmayi dener.
REM    3. Eski dosyalari /opt/halic/yedek/TARIH-SAAT klasorune yedekler.
REM    4. halic-mediamtx ve halic-yayin servislerini yeniden baslatir,
REM       http://127.0.0.1:8090/ingest/saglik ile yeni surumu dogrular, kisa ozet verir.
REM
REM  Kullanim:  deploy\vds_guncelle.bat           (cift tikla veya cmd'den)
REM  Secenekler (cmd'den):
REM    vds_guncelle.bat mediamtx-kur   MediaMTX yoksa GitHub'dan indirip kurar
REM    vds_guncelle.bat eskiyi-koru    8090'i tutan eski sureci DURDURMA
REM  Ortam degiskenleri (istege bagli):
REM    VDS_IP (varsayilan 94.102.2.52), VDS_KULLANICI (root), VDS_SSH_PORT (22),
REM    VDS_SESSIZ=1 (onay sorma), VDS_PAUSE=0 (sonunda bekleme)
REM
REM  NOT: Sifre en fazla 2 kez sorulur (kopyalama + calistirma). Yazarken gorunmez.
REM  NOT: Gercek /etc/halic/halic-yayin.env ve /etc/halic/mediamtx.yml ASLA ezilmez;
REM       yalnizca yoksa sablon kopyalanir ve sizi uyarir.
REM  NOT: Bu dosya ASCII'dir ve Windows 10+ ile gelen ssh, scp, tar kullanir.
REM  NOT: "::SH:" ile baslayan satirlar VDS'te calisan betiktir; bu dosyanin sonunda
REM       durur ve Windows tarafindan okunmaz (exit /b sonrasi).
REM ============================================================================

cd /d "%~dp0.."
if not defined VDS_IP set "VDS_IP=94.102.2.52"
if not defined VDS_KULLANICI set "VDS_KULLANICI=root"
if not defined VDS_SSH_PORT set "VDS_SSH_PORT=22"
set "ESKI_DURDUR=1"
set "MTX_KUR=0"
set "SONUC=1"
for %%A in (%*) do (
  if /I "%%~A"=="eskiyi-koru" set "ESKI_DURDUR=0"
  if /I "%%~A"=="mediamtx-kur" set "MTX_KUR=1"
)

echo.
echo ================================================================
echo   VDS GUNCELLEME  -  %VDS_KULLANICI%@%VDS_IP%:%VDS_SSH_PORT%
echo ================================================================

for %%C in (ssh scp tar) do (
  where %%C >nul 2>&1
  if errorlevel 1 (
    echo [HATA] %%C bulunamadi. Windows ayarlari - Istege bagli ozellikler - "OpenSSH Istemcisi" ekleyin.
    goto :son
  )
)

for %%F in ("moduller\yayin_koprusu\vds_aktarici.py" "moduller\sosyal_havuz\durum_deposu.py" "moduller\sosyal_havuz\yayin_hedefleri.py" "deploy\vds_baslat.py" "deploy\vds_guncelle.bat") do (
  if not exist %%F (
    echo [HATA] Dosya bulunamadi: %%~F
    goto :son
  )
)

if /I not "%VDS_SESSIZ%"=="1" (
  echo.
  echo UYARI: Servis yeniden baslatilirken canli yayin aktarimi kisa sure kesilebilir.
  choice /C EH /N /M "Devam edilsin mi? [E/H]: "
  if errorlevel 2 (
    echo Iptal edildi.
    set "SONUC=0"
    goto :son
  )
)

set "SSH_OPT=-o StrictHostKeyChecking=accept-new -o ServerAliveInterval=15 -o ServerAliveCountMax=8 -o ConnectTimeout=20"
set "PAKET_AD=halic_vds_paket.tar"

echo.
echo [1/3] Paket hazirlaniyor...
if exist "%TEMP%\%PAKET_AD%" del /q "%TEMP%\%PAKET_AD%"
tar -cf "%TEMP%\%PAKET_AD%" --exclude=__pycache__ --exclude=*.pyc moduller/yayin_koprusu/vds_aktarici.py moduller/sosyal_havuz/durum_deposu.py moduller/sosyal_havuz/yayin_hedefleri.py deploy
if errorlevel 1 (
  echo [HATA] Paket olusturulamadi ^(tar^).
  goto :son
)

echo.
echo [2/3] VDS'e kopyalaniyor ^(sifre sorulursa VDS sifresini yazin^)...
pushd "%TEMP%"
scp -P %VDS_SSH_PORT% %SSH_OPT% "%PAKET_AD%" %VDS_KULLANICI%@%VDS_IP%:/tmp/halic_paket.tar
set "SCP_KOD=%ERRORLEVEL%"
popd
if not "%SCP_KOD%"=="0" (
  echo [HATA] Kopyalama basarisiz ^(scp kod %SCP_KOD%^). IP, kullanici, sifre ve 22 portunu kontrol edin.
  goto :son
)

echo.
echo [3/3] VDS'te kontrol, kurulum ve yeniden baslatma ^(sifre tekrar sorulabilir^)...
echo ----------------------------------------------------------------
set "UZAK=cd /tmp && rm -rf halic_up && mkdir halic_up && tar -xf halic_paket.tar -C halic_up && sed -n 's/^::SH://p' halic_up/deploy/vds_guncelle.bat | tr -d '\r' > halic_uzak.sh && test -s halic_uzak.sh && ESKI_DURDUR=%ESKI_DURDUR% MTX_KUR=%MTX_KUR% bash halic_uzak.sh"
ssh -p %VDS_SSH_PORT% %SSH_OPT% %VDS_KULLANICI%@%VDS_IP% "%UZAK%"
set "SONUC=%ERRORLEVEL%"
echo ----------------------------------------------------------------

if exist "%TEMP%\%PAKET_AD%" del /q "%TEMP%\%PAKET_AD%"

echo.
if "%SONUC%"=="0" (
  echo SONUC: GUNCELLEME TAMAMLANDI.
  echo Siradaki adim: yonetici panelinde /api/vds/saglik adresini acin.
  echo "vds" bolumunde ingest_ffmpeg alani gorunmeli ve saglik "iyi" olmali.
) else (
  echo SONUC: SORUN VAR ^(kod %SONUC%^). Yukaridaki OZET ve [HATA]/[UYARI] satirlarina bakin.
)

:son
if defined PAKET_AD if exist "%TEMP%\%PAKET_AD%" del /q "%TEMP%\%PAKET_AD%"
echo.
if /I not "%VDS_PAUSE%"=="0" pause
exit /b %SONUC%

::SH:#!/bin/bash
::SH:# VDS tarafi betigi: deploy/vds_guncelle.bat icinden ayiklanip calistirilir.
::SH:export DEBIAN_FRONTEND=noninteractive
::SH:SELF=$(readlink -f "$0")
::SH:ESKI_DURDUR="${ESKI_DURDUR:-1}"
::SH:MTX_KUR="${MTX_KUR:-0}"
::SH:
::SH:if [ "$(id -u)" != "0" ]; then
::SH:  if command -v sudo >/dev/null 2>&1; then
::SH:    exec sudo -n env ESKI_DURDUR="$ESKI_DURDUR" MTX_KUR="$MTX_KUR" bash "$SELF"
::SH:  fi
::SH:  echo "[HATA] root yetkisi gerekli (VDS_KULLANICI=root kullanin)."
::SH:  exit 1
::SH:fi
::SH:
::SH:KAYNAK=/tmp/halic_up
::SH:HEDEF=/opt/halic
::SH:ETC=/etc/halic
::SH:UNIT=/etc/systemd/system
::SH:MTXBIN=/usr/local/bin/mediamtx
::SH:SIMDI=$(date +%Y%m%d-%H%M%S)
::SH:YEDEK=$HEDEF/yedek/$SIMDI
::SH:PY_DOSYALAR="moduller/yayin_koprusu/vds_aktarici.py moduller/sosyal_havuz/durum_deposu.py moduller/sosyal_havuz/yayin_hedefleri.py"
::SH:OZET=()
::SH:KOTU=0
::SH:
::SH:ok()     { echo "  [OK]    $*"; OZET+=("OK     $*"); }
::SH:bilgi()  { echo "  [BILGI] $*"; }
::SH:uyari()  { echo "  [UYARI] $*"; OZET+=("UYARI  $*"); }
::SH:hata()   { echo "  [HATA]  $*"; OZET+=("HATA   $*"); KOTU=1; }
::SH:baslik() { echo; echo "== $* =="; }
::SH:port_pid()  { ss -ltnp "sport = :$1" 2>/dev/null | grep -o 'pid=[0-9]*' | head -1 | cut -d= -f2; }
::SH:pid_unit()  { grep -o '[^/]*\.service' "/proc/$1/cgroup" 2>/dev/null | tail -1; }
::SH:ozet() {
::SH:  echo
::SH:  echo "=================== OZET ==================="
::SH:  for s in "${OZET[@]}"; do echo " $s"; done
::SH:  [ "$KOTU" = 0 ] && echo " >> Sorun yok." || echo " >> HATA var: yukaridaki [HATA] satirlarini giderin."
::SH:  echo "============================================"
::SH:  rm -rf /tmp/halic_up /tmp/halic_paket.tar /tmp/halic_ast.err /tmp/halic_saglik.txt "$SELF"
::SH:}
::SH:
::SH:# ---------------------------------------------------------------- 1
::SH:baslik "1/8 Sunucu"
::SH:echo "  $(. /etc/os-release 2>/dev/null; echo "${PRETTY_NAME:-linux}") / $(uname -m)"
::SH:if ! command -v systemctl >/dev/null 2>&1; then hata "systemd (systemctl) yok; bu betik systemd gerektirir"; ozet; exit 1; fi
::SH:for y in $PY_DOSYALAR deploy/vds_baslat.py deploy/systemd/halic-yayin.service; do
::SH:  [ -f "$KAYNAK/$y" ] || hata "Pakette dosya eksik: $y"
::SH:done
::SH:[ "$KOTU" = 0 ] || { ozet; exit 1; }
::SH:ok "Paket eksiksiz geldi"
::SH:
::SH:# ---------------------------------------------------------------- 2
::SH:baslik "2/8 /opt/halic"
::SH:if [ -d "$HEDEF" ]; then
::SH:  ok "$HEDEF mevcut"
::SH:else
::SH:  mkdir -p "$HEDEF" && uyari "$HEDEF yoktu, olusturuldu (ilk kurulum)"
::SH:fi
::SH:mkdir -p "$ETC" "$HEDEF/moduller/yayin_koprusu" "$HEDEF/moduller/sosyal_havuz" "$HEDEF/deploy" "$YEDEK"
::SH:if ! id halic >/dev/null 2>&1; then
::SH:  if useradd -r -d "$HEDEF" -s /usr/sbin/nologin halic 2>/dev/null; then uyari "halic kullanicisi yoktu, olusturuldu"; else hata "halic kullanicisi olusturulamadi"; fi
::SH:fi
::SH:MEVCUT="$HEDEF/moduller/yayin_koprusu/vds_aktarici.py"
::SH:if [ -f "$MEVCUT" ]; then
::SH:  if grep -q "ingest_ffmpeg" "$MEVCUT"; then bilgi "VDS'teki eski vds_aktarici.py zaten yeni surum"; else uyari "VDS'teki vds_aktarici.py ESKI surumdu (simdi guncelleniyor)"; fi
::SH:else
::SH:  bilgi "VDS'te vds_aktarici.py yoktu"
::SH:fi
::SH:bilgi "Ilgili servis dosyalari:"
::SH:systemctl list-unit-files --type=service --no-legend 2>/dev/null | grep -Ei 'halic|vds|ingest|mediamtx|rtmp' | sed 's/^/          /'
::SH:
::SH:# ---------------------------------------------------------------- 3
::SH:baslik "3/8 Yedek ve dosya kopyalama"
::SH:( cd "$HEDEF" && for y in $PY_DOSYALAR deploy; do [ -e "$y" ] && cp -a --parents "$y" "$YEDEK"/; done )
::SH:bilgi "Yedek klasoru: $YEDEK"
::SH:for y in $PY_DOSYALAR; do
::SH:  if install -D -m 0644 "$KAYNAK/$y" "$HEDEF/$y" && sed -i 's/\r$//' "$HEDEF/$y"; then ok "Kopyalandi: $y"; else hata "Kopyalanamadi: $y"; fi
::SH:done
::SH:if cp -a "$KAYNAK/deploy/." "$HEDEF/deploy/" && find "$HEDEF/deploy" -type f ! -name '*.bat' -exec sed -i 's/\r$//' {} +; then
::SH:  chmod +x "$HEDEF/deploy/vds_baslat.py" 2>/dev/null
::SH:  ok "Kopyalandi: deploy/ (CRLF satir sonlari temizlendi)"
::SH:else
::SH:  hata "deploy/ kopyalanamadi"
::SH:fi
::SH:id halic >/dev/null 2>&1 && chown -R halic:halic "$HEDEF"
::SH:
::SH:# ---------------------------------------------------------------- 4
::SH:baslik "4/8 Bagimliliklar (python, flask, requests, ffmpeg)"
::SH:APT=0; command -v apt-get >/dev/null 2>&1 && APT=1
::SH:APT_GUNCEL=0
::SH:apt_kur() {
::SH:  [ "$APT" = 1 ] || return 1
::SH:  if [ "$APT_GUNCEL" = 0 ]; then apt-get update -qq >/dev/null 2>&1; APT_GUNCEL=1; fi
::SH:  apt-get install -y -qq "$@" >/dev/null 2>&1
::SH:}
::SH:if ! command -v python3 >/dev/null 2>&1; then apt_kur python3; fi
::SH:if command -v python3 >/dev/null 2>&1; then
::SH:  ok "python3 $(python3 -V 2>&1 | cut -d' ' -f2)"
::SH:  if python3 -c 'import flask, requests' 2>/dev/null; then
::SH:    ok "flask + requests kurulu"
::SH:  else
::SH:    apt_kur python3-flask python3-requests
::SH:    python3 -c 'import flask, requests' 2>/dev/null || python3 -m pip install -q flask requests >/dev/null 2>&1
::SH:    if python3 -c 'import flask, requests' 2>/dev/null; then uyari "flask/requests eksikti, kuruldu"; else hata "flask/requests kurulamadi (elle: apt install python3-flask python3-requests)"; fi
::SH:  fi
::SH:  for y in $PY_DOSYALAR deploy/vds_baslat.py; do
::SH:    if python3 -c 'import ast,sys; ast.parse(open(sys.argv[1], encoding="utf-8").read())' "$HEDEF/$y" 2>/tmp/halic_ast.err; then
::SH:      ok "Sozdizimi gecerli: $y"
::SH:    else
::SH:      hata "Sozdizimi hatasi: $y ($(tail -1 /tmp/halic_ast.err))"
::SH:    fi
::SH:  done
::SH:else
::SH:  hata "python3 yok ve kurulamadi"
::SH:fi
::SH:if ! command -v ffmpeg >/dev/null 2>&1; then apt_kur ffmpeg && uyari "ffmpeg yoktu, kuruldu"; fi
::SH:if command -v ffmpeg >/dev/null 2>&1; then
::SH:  ok "ffmpeg: $(ffmpeg -version 2>/dev/null | head -1 | cut -c1-60)"
::SH:  ENC=$(ffmpeg -hide_banner -encoders 2>/dev/null)
::SH:  if echo "$ENC" | grep -q libx264; then ok "ffmpeg libx264 encoder var"; else hata "ffmpeg libx264 encoder YOK (ingest video kodlayamaz -> HTTP 500)"; fi
::SH:  if echo "$ENC" | grep -q ' aac '; then ok "ffmpeg aac encoder var"; else hata "ffmpeg aac encoder YOK (ingest ses kodlayamaz -> HTTP 500)"; fi
::SH:else
::SH:  hata "ffmpeg yok ve kurulamadi (elle: apt install ffmpeg) -> HTTP 500 sebebi"
::SH:fi
::SH:
::SH:# ---------------------------------------------------------------- 5
::SH:baslik "5/8 Yapilandirma (/etc/halic) - mevcut dosyalar ezilmez"
::SH:ENVD="$ETC/halic-yayin.env"
::SH:if [ ! -f "$ENVD" ]; then
::SH:  cp "$HEDEF/deploy/halic-yayin.env.ornek" "$ENVD" && chmod 600 "$ENVD"
::SH:  hata "$ENVD yoktu; SABLON kopyalandi. VDS_SYNC_TOKEN, RENDER_API_URL ve VDS_IP degerlerini doldurmadan Render VDS'e erisemez"
::SH:else
::SH:  ok "$ENVD mevcut (degistirilmedi)"
::SH:  TOKEN=$(grep -E '^VDS_SYNC_TOKEN=' "$ENVD" | tail -1 | cut -d= -f2- | tr -d "\"' \r")
::SH:  if [ -z "$TOKEN" ]; then
::SH:    uyari "VDS_SYNC_TOKEN bos: ingest yalnizca localhost'tan istek kabul eder (Render erisemez)"
::SH:  elif echo "$TOKEN" | grep -q DEGISTIR; then
::SH:    hata "VDS_SYNC_TOKEN hala sablon degerinde; Render'daki ile AYNI jetonu yazin"
::SH:  else
::SH:    ok "VDS_SYNC_TOKEN tanimli (${#TOKEN} karakter; Render'daki ile ayni olmali)"
::SH:  fi
::SH:  if grep -Eq '^(RENDER_API_URL|VDS_IP|VDS_GLOBAL_RTMP)=.*(ORNEK-ALAN|VDS_IP_ADRESI)' "$ENVD"; then
::SH:    uyari "env icinde sablon degerleri var (RENDER_API_URL / VDS_IP / VDS_GLOBAL_RTMP) - gercek degerleri yazin"
::SH:  fi
::SH:fi
::SH:TOKEN=$(grep -E '^VDS_SYNC_TOKEN=' "$ENVD" 2>/dev/null | tail -1 | cut -d= -f2- | tr -d "\"' \r")
::SH:MTXC="$ETC/mediamtx.yml"
::SH:if [ ! -f "$MTXC" ]; then
::SH:  cp "$HEDEF/deploy/mediamtx.yml" "$MTXC"
::SH:  chgrp halic "$MTXC" 2>/dev/null; chmod 640 "$MTXC"
::SH:  uyari "$MTXC yoktu; sablon kopyalandi (PC parolasi DEGISTIR_PC_PAROLASI; PC'den yayin yapacaksaniz degistirin)"
::SH:elif cmp -s "$HEDEF/deploy/mediamtx.yml" "$MTXC"; then
::SH:  ok "$MTXC guncel"
::SH:else
::SH:  bilgi "$MTXC repodaki sablondan farkli: KORUNDU (kendi parolaniz olabilir). Yeni sablon: $HEDEF/deploy/mediamtx.yml"
::SH:fi
::SH:
::SH:# ---------------------------------------------------------------- 6
::SH:baslik "6/8 MediaMTX (RTMP sunucusu, port 1935)"
::SH:if [ ! -x "$MTXBIN" ] && [ "$MTX_KUR" = 1 ]; then
::SH:  SURUM="${MEDIAMTX_SURUM:-v1.9.3}"
::SH:  case "$(uname -m)" in x86_64|amd64) MA=amd64;; aarch64|arm64) MA=arm64v8;; *) MA="";; esac
::SH:  if [ -n "$MA" ] && command -v curl >/dev/null 2>&1; then
::SH:    URL="https://github.com/bluenviron/mediamtx/releases/download/$SURUM/mediamtx_${SURUM}_linux_$MA.tar.gz"
::SH:    if curl -fsSL "$URL" -o /tmp/mediamtx.tgz && tar -xzf /tmp/mediamtx.tgz -C /tmp mediamtx && install -m 0755 /tmp/mediamtx "$MTXBIN"; then
::SH:      uyari "MediaMTX $SURUM indirildi ve $MTXBIN konumuna kuruldu"
::SH:    else
::SH:      hata "MediaMTX indirilemedi/kurulamadi ($URL)"
::SH:    fi
::SH:    rm -f /tmp/mediamtx.tgz /tmp/mediamtx
::SH:  else
::SH:    hata "MediaMTX otomatik kurulamadi (mimari/curl). Elle kurun: $MTXBIN"
::SH:  fi
::SH:fi
::SH:if [ -x "$MTXBIN" ]; then
::SH:  ok "mediamtx: $("$MTXBIN" --version 2>&1 | head -1)"
::SH:elif command -v mediamtx >/dev/null 2>&1; then
::SH:  bilgi "mediamtx baska yolda: $(command -v mediamtx) (halic-mediamtx.service $MTXBIN bekler)"
::SH:fi
::SH:MTXMODE=kendi
::SH:P1935=$(port_pid 1935)
::SH:if [ -n "$P1935" ]; then
::SH:  U1935=$(pid_unit "$P1935")
::SH:  if [ "$U1935" = "halic-mediamtx.service" ]; then
::SH:    ok "1935 portunu halic-mediamtx dinliyor"
::SH:  else
::SH:    MTXMODE=baska
::SH:    uyari "1935 (RTMP) portunu baska surec tutuyor (unit: ${U1935:-yok}, pid $P1935); MediaMTX'e dokunulmayacak"
::SH:  fi
::SH:elif [ ! -x "$MTXBIN" ]; then
::SH:  hata "1935 kapali ve MediaMTX kurulu degil -> ffmpeg RTMP'ye baglanamaz, HTTP 500 surer (cozum: vds_guncelle.bat mediamtx-kur)"
::SH:fi
::SH:
::SH:# ---------------------------------------------------------------- 7
::SH:baslik "7/8 Servisler"
::SH:UNITLER="halic-yayin.service halic-yayin.slice"
::SH:[ -x "$MTXBIN" ] && UNITLER="$UNITLER halic-mediamtx.service"
::SH:MTX_UNIT_DEGISTI=0
::SH:for u in $UNITLER; do
::SH:  if ! cmp -s "$HEDEF/deploy/systemd/$u" "$UNIT/$u"; then
::SH:    [ -f "$UNIT/$u" ] && cp -a "$UNIT/$u" "$YEDEK/$u"
::SH:    if install -m 0644 "$HEDEF/deploy/systemd/$u" "$UNIT/$u"; then
::SH:      bilgi "unit guncellendi: $u"
::SH:      [ "$u" = "halic-mediamtx.service" ] && MTX_UNIT_DEGISTI=1
::SH:    else
::SH:      hata "unit yazilamadi: $u"
::SH:    fi
::SH:  fi
::SH:done
::SH:systemctl daemon-reload
::SH:
::SH:P8090=$(port_pid 8090)
::SH:if [ -n "$P8090" ]; then
::SH:  U8090=$(pid_unit "$P8090")
::SH:  if [ "$U8090" = "halic-yayin.service" ]; then
::SH:    bilgi "8090 su an halic-yayin tarafindan kullaniliyor (yeniden baslatilacak)"
::SH:  else
::SH:    KOMUT=$(tr '\0' ' ' < "/proc/$P8090/cmdline" 2>/dev/null)
::SH:    uyari "8090 portunu baska surec tutuyor (pid $P8090, unit: ${U8090:-yok}): ${KOMUT:0:100}"
::SH:    if [ "$ESKI_DURDUR" = 1 ] && echo "$KOMUT" | grep -Eqi 'python|vds|ingest|halic'; then
::SH:      if [ -n "$U8090" ]; then
::SH:        systemctl disable --now "$U8090" >/dev/null 2>&1 && bilgi "eski servis durduruldu ve devre disi birakildi: $U8090"
::SH:      else
::SH:        kill "$P8090" 2>/dev/null; sleep 2; kill -0 "$P8090" 2>/dev/null && kill -9 "$P8090" 2>/dev/null
::SH:        bilgi "eski surec sonlandirildi (pid $P8090)"
::SH:      fi
::SH:      sleep 1
::SH:    else
::SH:      hata "8090 serbest birakilamadi (eskiyi-koru secili veya surec python/vds degil); elle mudahale gerekir"
::SH:    fi
::SH:  fi
::SH:fi
::SH:
::SH:if [ -x "$MTXBIN" ] && [ "$MTXMODE" = kendi ]; then
::SH:  systemctl enable halic-mediamtx >/dev/null 2>&1
::SH:  if ! systemctl is-active --quiet halic-mediamtx; then
::SH:    systemctl start halic-mediamtx && bilgi "halic-mediamtx baslatildi"
::SH:  elif [ "$MTX_UNIT_DEGISTI" = 1 ]; then
::SH:    systemctl restart halic-mediamtx && bilgi "halic-mediamtx yeniden baslatildi (unit degisti)"
::SH:  else
::SH:    bilgi "halic-mediamtx zaten calisiyor; yayin kesilmesin diye yeniden baslatilmadi"
::SH:  fi
::SH:  sleep 2
::SH:fi
::SH:systemctl enable halic-yayin >/dev/null 2>&1
::SH:systemctl restart halic-yayin
::SH:sleep 5
::SH:
::SH:# ---------------------------------------------------------------- 8
::SH:baslik "8/8 Dogrulama"
::SH:if [ -x "$MTXBIN" ] && [ "$MTXMODE" = kendi ]; then
::SH:  if systemctl is-active --quiet halic-mediamtx; then ok "halic-mediamtx: calisiyor"; else hata "halic-mediamtx calismiyor (journalctl -u halic-mediamtx -n 30)"; journalctl -u halic-mediamtx -n 15 --no-pager 2>/dev/null | sed 's/^/          /'; fi
::SH:fi
::SH:if systemctl is-active --quiet halic-yayin; then
::SH:  ok "halic-yayin: calisiyor"
::SH:else
::SH:  hata "halic-yayin calismiyor"
::SH:  journalctl -u halic-yayin -n 25 --no-pager 2>/dev/null | sed 's/^/          /'
::SH:fi
::SH:if ss -ltn 2>/dev/null | grep -qE ':8090[[:space:]]'; then ok "8090 (ingest) dinleniyor"; else hata "8090 dinlenmiyor"; fi
::SH:if ss -ltn 2>/dev/null | grep -qE ':1935[[:space:]]'; then ok "1935 (RTMP) dinleniyor"; else hata "1935 dinlenmiyor -> ingest ffmpeg RTMP'ye basamaz (HTTP 500)"; fi
::SH:python3 - "$TOKEN" > /tmp/halic_saglik.txt 2>&1 <<'PY'
::SH:import json, sys, time, urllib.request
::SH:t = sys.argv[1] if len(sys.argv) > 1 else ""
::SH:url = "http://127.0.0.1:8090/ingest/saglik"
::SH:veri = None
::SH:son = ""
::SH:for _ in range(4):
::SH:    try:
::SH:        r = urllib.request.Request(url, headers={"X-Vds-Token": t} if t else {})
::SH:        veri = json.loads(urllib.request.urlopen(r, timeout=5).read().decode("utf-8", "replace"))
::SH:        break
::SH:    except Exception as e:
::SH:        son = str(e)[:120]
::SH:        time.sleep(2)
::SH:if veri is None:
::SH:    print("SONUC=YOK " + son)
::SH:    sys.exit(2)
::SH:print("SONUC=" + ("YENI" if "ingest_ffmpeg" in veri else "ESKI"))
::SH:for k in ("saglik", "rtmp_acik", "kaynak_canli", "ingest_ffmpeg", "ingest_son_hata"):
::SH:    print("  %s=%s" % (k, veri.get(k)))
::SH:print("  sorunlar=" + ",".join(veri.get("sorunlar") or []))
::SH:PY
::SH:sed 's/^/          /' /tmp/halic_saglik.txt
::SH:if grep -q 'SONUC=YENI' /tmp/halic_saglik.txt; then
::SH:  ok "VDS ingest YENI surumle calisiyor (/ingest/saglik)"
::SH:  grep -q 'saglik=dusuk' /tmp/halic_saglik.txt && uyari "ingest saglik 'dusuk': sorunlar satirina bakin (rtmp_kapali vb.)"
::SH:elif grep -q 'SONUC=ESKI' /tmp/halic_saglik.txt; then
::SH:  hata "VDS hala ESKI surum yanit veriyor (baska bir surec 8090'a servis veriyor olabilir)"
::SH:else
::SH:  hata "ingest saglik yaniti alinamadi (token/servis kontrolu: yukaridaki SONUC satiri)"
::SH:fi
::SH:
::SH:ozet
::SH:exit "$KOTU"

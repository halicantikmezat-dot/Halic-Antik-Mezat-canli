@echo off
setlocal EnableExtensions
REM ============================================================================
REM  VDS (94.102.2.52) "diger" odasi INSTAGRAM UYUM MODU  -  tek tik kurulum, test ve geri alma
REM
REM  Ne yapar (OpenSSH ile, VDS'e elle komut yazmaniz gerekmez):
REM    1. On kontrol: yeni vds_aktarici.py ve diger_ig_uyum.py derlenir, mantik denenir.
REM    2. YEDEK: vds_aktarici.py, diger_ig_uyum.py ve halic-yayin.env, /opt/halic/yedek/ig-uyum-TARIH-SAAT.
REM    3. Iki dosyayi /opt/halic/moduller/yayin_koprusu altina kurar ve halic-yayin.env icine
REM       DIGER_IG_UYUM=oto yazar (oto: yalnizca hedefler arasinda Instagram varsa devreye girer).
REM    4. halic-yayin'i yeniden baslatir, kararli kalmasini bekler.
REM    5. 9 saniyelik yatay (640x360) test akisi gonderir ve yerel RTMP'yi okuyup dogrular:
REM       dikey 9:16 cozunurluk, anahtar kare araligi (2 sn) ve kodlayici komut satiri.
REM    6. HATA olursa: dosyalar ve env eski haline doner, halic-yayin eski durumuna alinir.
REM  Bayrak YOKKEN kodlayici komutu BUGUNKUYLE AYNIDIR; diger odalar ve varsayilan akis degismez.
REM
REM  Kullanim:  deploy\vds_ig_uyum.bat            (cift tikla veya cmd'den)
REM  Secenekler (cmd'den, birlikte yazilabilir):
REM    kapat     Uyum modunu KAPATIR (env satirini siler, halic-yayin'i yeniden baslatir)
REM    hep       DIGER_IG_UYUM=1: her zaman acik (YouTube vb. hedefler de dikey olur)
REM    pad       Kirpmak yerine siyah bantla sigdirir (DIGER_IG_KADRAJ=pad)
REM    testsiz   Test akisini GONDERME (yalniz kurulum ve servis kontrolu)
REM  Ortam degiskenleri (istege bagli):
REM    VDS_IP (varsayilan 94.102.2.52), VDS_KULLANICI (root), VDS_SSH_PORT (22),
REM    VDS_SESSIZ=1 (onay sorma), VDS_PAUSE=0 (sonunda bekleme)
REM
REM  ONEMLI: Canli yayin KAPALIYKEN calistirin; halic-yayin yeniden baslarken aktarim kesilir.
REM  NOT: Sifre 2 kez sorulur (kopyalama + calistirma).
REM  NOT: Bu dosya ASCII'dir ve Windows 10+ ile gelen ssh ve scp kullanir.
REM  NOT: "::SH:" ile baslayan satirlar VDS'te calisan betiktir; dosyanin sonunda
REM       durur ve Windows tarafindan okunmaz (exit /b sonrasi).
REM ============================================================================

if not defined VDS_IP set "VDS_IP=94.102.2.52"
if not defined VDS_KULLANICI set "VDS_KULLANICI=root"
if not defined VDS_SSH_PORT set "VDS_SSH_PORT=22"
set "SKIP_TEST=0"
set "KAPAT=0"
set "MOD=oto"
set "KADRAJ=kirp"
set "SONUC=1"
set "BETIK=%~nx0"
set "BETIK_DIZIN=%~dp0"
set "KAYNAK_DIZIN=%~dp0..\moduller\yayin_koprusu\"
for %%A in (%*) do (
  if /I "%%~A"=="testsiz" set "SKIP_TEST=1"
  if /I "%%~A"=="kapat" set "KAPAT=1"
  if /I "%%~A"=="hep" set "MOD=1"
  if /I "%%~A"=="pad" set "KADRAJ=pad"
)

echo.
echo ================================================================
if "%KAPAT%"=="1" (
  echo   VDS INSTAGRAM UYUM MODU: KAPATMA  -  %VDS_KULLANICI%@%VDS_IP%:%VDS_SSH_PORT%
) else (
  echo   VDS INSTAGRAM UYUM MODU: KURULUM + TEST  -  %VDS_KULLANICI%@%VDS_IP%:%VDS_SSH_PORT%
  echo   Mod: DIGER_IG_UYUM=%MOD%   Kadraj: %KADRAJ%
)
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
for %%F in (vds_aktarici.py diger_ig_uyum.py) do (
  if not exist "%KAYNAK_DIZIN%%%F" (
    echo [HATA] Gerekli dosya bulunamadi: %KAYNAK_DIZIN%%%F
    goto :son
  )
)

if /I not "%VDS_SESSIZ%"=="1" (
  echo.
  echo UYARI: Canli yayin KAPALI olmali. halic-yayin yeniden baslatilirken aktarim kesilir.
  echo        Hata olursa dosyalar ve ayar otomatik eski haline doner.
  choice /C EH /N /M "Devam edilsin mi? [E/H]: "
  if errorlevel 2 (
    echo Iptal edildi.
    set "SONUC=0"
    goto :son
  )
)

set "SSH_OPT=-o StrictHostKeyChecking=accept-new -o ServerAliveInterval=15 -o ServerAliveCountMax=8 -o ConnectTimeout=20"

echo.
echo [1/2] Betik ve kodlayici dosyalari VDS'e kopyalaniyor ^(sifre sorulursa VDS sifresini yazin^)...
pushd "%BETIK_DIZIN%"
scp -P %VDS_SSH_PORT% %SSH_OPT% "%BETIK%" "%KAYNAK_DIZIN%vds_aktarici.py" "%KAYNAK_DIZIN%diger_ig_uyum.py" %VDS_KULLANICI%@%VDS_IP%:/tmp/
set "SCP_KOD=%ERRORLEVEL%"
popd
if not "%SCP_KOD%"=="0" (
  echo [HATA] Kopyalama basarisiz ^(scp kod %SCP_KOD%^). IP, kullanici, sifre ve 22 portunu kontrol edin.
  goto :son
)

echo.
echo [2/2] VDS'te calistiriliyor ^(sifre tekrar sorulabilir^)...
echo ----------------------------------------------------------------
set "UZAK=sed -n 's/^::SH://p' /tmp/%BETIK% | tr -d '\r' > /tmp/halic_ig_uyum.sh && test -s /tmp/halic_ig_uyum.sh && SKIP_TEST=%SKIP_TEST% KAPAT=%KAPAT% MOD=%MOD% KADRAJ=%KADRAJ% BETIK_AD=%BETIK% bash /tmp/halic_ig_uyum.sh"
ssh -t -p %VDS_SSH_PORT% %SSH_OPT% %VDS_KULLANICI%@%VDS_IP% "%UZAK%"
set "SONUC=%ERRORLEVEL%"
echo ----------------------------------------------------------------

echo.
if "%SONUC%"=="0" (
  if "%KAPAT%"=="1" (
    echo SONUC: UYUM MODU KAPATILDI. Kodlayici eski varsayilan ayarlarla calisiyor.
  ) else (
    echo SONUC: UYUM MODU ACIK. Instagram hedefli ilk yayinda ffmpeg komutunda -g 60 ve dikey cikis gorunmeli.
    echo        Geri almak icin: vds_ig_uyum.bat kapat
  )
) else if "%SONUC%"=="2" (
  echo SONUC: KURULUM BASARISIZ; eski haline donuldu. Yukaridaki OZET ve [HATA] satirlarini paylasin.
) else (
  echo SONUC: ISLEM TAMAMLANAMADI ^(kod %SONUC%^). Yukaridaki OZET ve [HATA] satirlarina bakin.
)

:son
echo.
if /I not "%VDS_PAUSE%"=="0" pause
exit /b %SONUC%

::SH:#!/bin/bash
::SH:# VDS tarafi betigi: deploy/vds_ig_uyum.bat icinden ayiklanip calistirilir.
::SH:# Cikis kodlari: 0 = tamam, 2 = basarisiz (geri alma denendi), 1 = degisiklik yapilamadi.
::SH:export LC_ALL=C
::SH:umask 077
::SH:SELF=$(readlink -f "$0")
::SH:SKIP_TEST="${SKIP_TEST:-0}"
::SH:KAPAT="${KAPAT:-0}"
::SH:MOD="${MOD:-oto}"
::SH:KADRAJ="${KADRAJ:-kirp}"
::SH:BETIK_AD="${BETIK_AD:-vds_ig_uyum.bat}"
::SH:
::SH:if [ "$(id -u)" != "0" ]; then
::SH:  if command -v sudo >/dev/null 2>&1; then
::SH:    exec sudo -n env SKIP_TEST="$SKIP_TEST" KAPAT="$KAPAT" MOD="$MOD" KADRAJ="$KADRAJ" BETIK_AD="$BETIK_AD" bash "$SELF"
::SH:  fi
::SH:  echo "[HATA] root yetkisi gerekli (VDS_KULLANICI=root kullanin)."
::SH:  exit 1
::SH:fi
::SH:
::SH:HEDEF=/opt/halic
::SH:ETC=/etc/halic
::SH:ENVD=$ETC/halic-yayin.env
::SH:MODDIZIN=$HEDEF/moduller/yayin_koprusu
::SH:VA=$MODDIZIN/vds_aktarici.py
::SH:IGM=$MODDIZIN/diger_ig_uyum.py
::SH:PY=/usr/bin/python3
::SH:SIMDI=$(date +%Y%m%d-%H%M%S)
::SH:YEDEK=$HEDEF/yedek/ig-uyum-$SIMDI
::SH:OZET=()
::SH:DEGISTI=0
::SH:ONCE_AKTIF="bilinmiyor"
::SH:
::SH:ok()     { echo "  [OK]    $*"; OZET+=("OK     $*"); }
::SH:bilgi()  { echo "  [BILGI] $*"; }
::SH:uyari()  { echo "  [UYARI] $*"; OZET+=("UYARI  $*"); }
::SH:hata()   { echo "  [HATA]  $*"; OZET+=("HATA   $*"); }
::SH:baslik() { echo; echo "== $* =="; }
::SH:girin()  { sed 's/^/    /'; }
::SH:port_pid()  { ss -ltnp "sport = :$1" 2>/dev/null | grep -o 'pid=[0-9]*' | head -1 | cut -d= -f2; }
::SH:pid_unit()  { [ -n "$1" ] && grep -o '[^/]*\.service' "/proc/$1/cgroup" 2>/dev/null | tail -1; }
::SH:
::SH:temizle() { rm -f "/tmp/$BETIK_AD" /tmp/vds_aktarici.py /tmp/diger_ig_uyum.py /tmp/halic_igu_maske.py /tmp/halic_igu_deneme.py /tmp/halic_igu_yokla.py "$SELF"; }
::SH:trap temizle EXIT
::SH:
::SH:bitir() {
::SH:  KOD="${1:-0}"
::SH:  echo
::SH:  echo "=================== OZET ==================="
::SH:  for s in "${OZET[@]}"; do echo " $s"; done
::SH:  echo " ----------------------------------------"
::SH:  case "$KOD" in
::SH:    0) echo " >> SONUC: ISLEM TAMAM." ;;
::SH:    2) echo " >> SONUC: BASARISIZ; eski hale donuldu. [HATA] satirlarini paylasin." ;;
::SH:    *) echo " >> SONUC: ISLEM YAPILAMADI (hicbir sey degistirilmedi). [HATA] satirlarina bakin." ;;
::SH:  esac
::SH:  [ -d "$YEDEK" ] && echo " Yedek: $YEDEK"
::SH:  echo "============================================"
::SH:  exit "$KOD"
::SH:}
::SH:
::SH:# ------------------------------------------------ gizli deger maskeleme
::SH:cat > /tmp/halic_igu_maske.py <<'PY'
::SH:import re, sys
::SH:KEY = r"[A-Za-z0-9_.\-]*(?:token|secret|pass|parol|key|anahtar|auth|credential|jeton)[A-Za-z0-9_.\-]*"
::SH:r1 = re.compile(r"(?i)(\b" + KEY + r"[\"']?\s*[=:]\s*[\"']?)([^\"'\s,;}&]+)")
::SH:r3 = re.compile(r"(?i)(bearer\s+)\S+")
::SH:r4 = re.compile(r"(?i)(rtmps?://[^\s\"']*?/)([A-Za-z0-9_.\-]{12,})(?=[\s\"'?&:]|$)")
::SH:r5 = re.compile(r"\b[A-Za-z0-9_\-]{32,}\b")
::SH:for satir in sys.stdin:
::SH:    satir = r3.sub(lambda m: m.group(1) + "***", satir)
::SH:    satir = r1.sub(lambda m: m.group(1) + "***", satir)
::SH:    satir = r4.sub(lambda m: m.group(1) + "***", satir)
::SH:    satir = r5.sub("***", satir)
::SH:    sys.stdout.write(satir)
::SH:PY
::SH:mk() { python3 /tmp/halic_igu_maske.py 2>/dev/null || cat; }
::SH:
::SH:# ------------------------------------------------ env satiri ayarla (bos deger = satiri sil)
::SH:env_ayarla() {
::SH:  sed -i "/^$1=/d" "$ENVD"
::SH:  [ -n "$2" ] || return 0
::SH:  [ -z "$(tail -c1 "$ENVD" 2>/dev/null)" ] || echo >> "$ENVD"
::SH:  printf '%s=%s\n' "$1" "$2" >> "$ENVD"
::SH:}
::SH:
::SH:# ------------------------------------------------ geri alma
::SH:geri_al() {
::SH:  echo "  -- geri aliniyor --"
::SH:  if [ -f "$YEDEK/vds_aktarici.py" ]; then cp -p "$YEDEK/vds_aktarici.py" "$VA"; fi
::SH:  if [ -f "$YEDEK/diger_ig_uyum.py" ]; then cp -p "$YEDEK/diger_ig_uyum.py" "$IGM"; elif [ -f "$YEDEK/diger_ig_uyum.YOK" ]; then rm -f "$IGM"; fi
::SH:  if [ -f "$YEDEK/halic-yayin.env" ]; then cat "$YEDEK/halic-yayin.env" > "$ENVD"; fi
::SH:  if [ "$ONCE_AKTIF" = "active" ]; then
::SH:    systemctl restart halic-yayin >/dev/null 2>&1
::SH:    sleep 4
::SH:    if systemctl is-active --quiet halic-yayin; then ok "geri alindi: halic-yayin eski kodla yeniden calisiyor"; else hata "geri alindi ama halic-yayin aktif degil: journalctl -u halic-yayin -n 30"; fi
::SH:  else
::SH:    systemctl stop halic-yayin >/dev/null 2>&1
::SH:    ok "geri alindi: halic-yayin onceki (aktif olmayan) durumunda birakildi"
::SH:  fi
::SH:}
::SH:kurtar() {
::SH:  hata "$*"
::SH:  if [ "$DEGISTI" = 1 ]; then geri_al; bitir 2; else bitir 1; fi
::SH:}
::SH:
::SH:# ---------------------------------------------------------------- 1
::SH:baslik "1/6 On kontrol"
::SH:command -v systemctl >/dev/null 2>&1 || { hata "systemd (systemctl) yok"; bitir 1; }
::SH:systemctl cat halic-yayin.service >/dev/null 2>&1 || { hata "halic-yayin.service tanimli degil"; bitir 1; }
::SH:[ -f "$ENVD" ] || { hata "$ENVD yok (once vds_onar.bat calistirin)"; bitir 1; }
::SH:[ -f "$VA" ] || { hata "$VA yok (once vds_guncelle.bat / vds_onar.bat)"; bitir 1; }
::SH:ONCE_AKTIF=$(systemctl is-active halic-yayin 2>/dev/null)
::SH:bilgi "halic-yayin su an: $ONCE_AKTIF; Python: $($PY --version 2>&1)"
::SH:if [ "$KAPAT" = 1 ]; then
::SH:  ok "kapatma modu: dosyalara dokunulmaz, yalniz env satirlari silinir"
::SH:else
::SH:  [ -f /tmp/vds_aktarici.py ] && [ -f /tmp/diger_ig_uyum.py ] || { hata "yeni dosyalar /tmp icinde yok (kopyalama eksik)"; bitir 1; }
::SH:  chmod 644 /tmp/vds_aktarici.py /tmp/diger_ig_uyum.py
::SH:  cat > /tmp/halic_igu_deneme.py <<'PY'
::SH:import io, os, sys, traceback
::SH:asama = sys.argv[1]
::SH:try:
::SH:    for ad in ("vds_aktarici.py", "diger_ig_uyum.py"):
::SH:        with io.open(os.path.join(asama, ad), encoding="utf-8") as f:
::SH:            compile(f.read(), ad, "exec")
::SH:    sys.path.insert(0, asama)
::SH:    import diger_ig_uyum as m
::SH:    ig = [{"id": "ig-ana", "ad": "Instagram Ana Kanal", "hedef_url": "rtmps://live-upload.instagram.com:443/rtmp/ABCDEFGHIJKLMNOP"}]
::SH:    yt = [{"id": "yt", "ad": "YouTube", "hedef_url": "rtmp://a.rtmp.youtube.com/live2/abcd-efgh-ijkl"}]
::SH:    os.environ.pop("DIGER_IG_UYUM", None)
::SH:    assert m.ffmpeg_argumanlari(ig) == [], "bayrak yokken bos olmali"
::SH:    os.environ["DIGER_IG_UYUM"] = "oto"
::SH:    assert m.ffmpeg_argumanlari(yt) == [], "oto + Instagram yok: bos olmali"
::SH:    a = m.ffmpeg_argumanlari(ig)
::SH:    assert a[a.index("-g") + 1] == "60" and "-keyint_min" in a, "oto + Instagram: -g 60 olmali"
::SH:    os.environ["DIGER_IG_UYUM"] = "1"
::SH:    assert m.ffmpeg_argumanlari(yt), "1: her zaman dolu olmali"
::SH:    print("OK    derleme ve mantik denemesi tamam (Python %s)" % sys.version.split()[0])
::SH:except BaseException:
::SH:    print("HATA  deneme basarisiz:")
::SH:    traceback.print_exc(file=sys.stdout)
::SH:    sys.exit(5)
::SH:PY
::SH:  chmod 644 /tmp/halic_igu_deneme.py
::SH:  DENEME=$(cd / && PYTHONDONTWRITEBYTECODE=1 "$PY" /tmp/halic_igu_deneme.py /tmp 2>&1); DKOD=$?
::SH:  if [ "$DKOD" = 0 ]; then ok "yeni dosyalar derleniyor ve mantik denemesi gecti ($($PY --version 2>&1))"; else echo "$DENEME" | mk | cut -c1-300 | girin; hata "yeni dosyalar Python'da calismiyor; hicbir sey degistirilmedi"; bitir 1; fi
::SH:fi
::SH:
::SH:# ---------------------------------------------------------------- 2
::SH:baslik "2/6 Yedek"
::SH:mkdir -p "$HEDEF/yedek" "$YEDEK"
::SH:chmod 700 "$HEDEF/yedek" "$YEDEK"
::SH:cp -p "$VA" "$YEDEK/vds_aktarici.py"
::SH:if [ -f "$IGM" ]; then cp -p "$IGM" "$YEDEK/diger_ig_uyum.py"; else touch "$YEDEK/diger_ig_uyum.YOK"; fi
::SH:cp -p "$ENVD" "$YEDEK/halic-yayin.env"
::SH:chmod -R go-rwx "$YEDEK"
::SH:ok "Yedek alindi: $YEDEK (vds_aktarici.py, diger_ig_uyum.py, halic-yayin.env)"
::SH:
::SH:# ---------------------------------------------------------------- 3
::SH:baslik "3/6 Kurulum ve env"
::SH:DEGISTI=1
::SH:if [ "$KAPAT" = 1 ]; then
::SH:  env_ayarla DIGER_IG_UYUM ""
::SH:  env_ayarla DIGER_IG_KADRAJ ""
::SH:  chown root:root "$ENVD" 2>/dev/null; chmod 600 "$ENVD"
::SH:  ok "env: DIGER_IG_UYUM ve DIGER_IG_KADRAJ satirlari silindi (kodlayici varsayilan ayarlara doner)"
::SH:else
::SH:  if id halic >/dev/null 2>&1; then YSAH="halic:halic"; else YSAH="root:root"; fi
::SH:  if install -m 644 /tmp/diger_ig_uyum.py "$IGM" && install -m 644 /tmp/vds_aktarici.py "$VA"; then
::SH:    chown "$YSAH" "$IGM" "$VA" 2>/dev/null
::SH:    command -v restorecon >/dev/null 2>&1 && restorecon "$IGM" "$VA" >/dev/null 2>&1
::SH:    ok "dosyalar kuruldu: $VA, $IGM"
::SH:  else
::SH:    kurtar "dosyalar $MODDIZIN altina yazilamadi"
::SH:  fi
::SH:  env_ayarla DIGER_IG_UYUM "$MOD"
::SH:  if [ "$KADRAJ" = "pad" ]; then env_ayarla DIGER_IG_KADRAJ pad; else env_ayarla DIGER_IG_KADRAJ ""; fi
::SH:  chown root:root "$ENVD" 2>/dev/null; chmod 600 "$ENVD"
::SH:  ok "env: DIGER_IG_UYUM=$MOD, kadraj=$KADRAJ"
::SH:fi
::SH:
::SH:# ---------------------------------------------------------------- 4
::SH:baslik "4/6 halic-yayin yeniden baslatma"
::SH:if [ "$ONCE_AKTIF" = "active" ]; then
::SH:  systemctl restart halic-yayin
::SH:  AKTIF=0
::SH:  for i in $(seq 1 15); do
::SH:    if systemctl is-active --quiet halic-yayin && [ "$(pid_unit "$(port_pid 8090)")" = "halic-yayin.service" ]; then AKTIF=1; break; fi
::SH:    sleep 1
::SH:  done
::SH:  [ "$AKTIF" = 1 ] || kurtar "halic-yayin 15 sn icinde 8090'i dinlemeye baslamadi"
::SH:  NR1=$(systemctl show -p NRestarts halic-yayin 2>/dev/null | cut -d= -f2)
::SH:  sleep 6
::SH:  NR2=$(systemctl show -p NRestarts halic-yayin 2>/dev/null | cut -d= -f2)
::SH:  if systemctl is-active --quiet halic-yayin && [ -n "$(port_pid 8090)" ] && [ "$NR1" = "$NR2" ]; then
::SH:    ok "halic-yayin kararli: aktif, 8090 dinleniyor"
::SH:  else
::SH:    kurtar "halic-yayin kararsiz (yeniden basliyor veya port kapandi)"
::SH:  fi
::SH:else
::SH:  uyari "halic-yayin aktif degildi ($ONCE_AKTIF); yeniden baslatilmadi. Ayar halic-yayin baslayinca gecerli olur (vds_onar.bat)."
::SH:  if [ "$KAPAT" != 1 ]; then SKIP_TEST=1; fi
::SH:fi
::SH:
::SH:# ---------------------------------------------------------------- 5
::SH:baslik "5/6 Dogrulama (9 sn yatay test akisi -> dikey 9:16 ve 2 sn anahtar kare)"
::SH:cat > /tmp/halic_igu_yokla.py <<'PY'
::SH:import base64, json, os, re, select, subprocess, sys, time, urllib.request, urllib.error
::SH:TOKEN = os.environ.get("H_TOKEN", "")
::SH:BASE = "http://127.0.0.1:8090"
::SH:
::SH:def istek(yol, veri=None, taban=BASE, ust_ek=None):
::SH:    ust = {"Content-Type": "application/json"}
::SH:    if TOKEN:
::SH:        ust["X-Vds-Token"] = TOKEN
::SH:    if ust_ek:
::SH:        ust.update(ust_ek)
::SH:    govde = json.dumps(veri).encode("utf-8") if veri is not None else None
::SH:    req = urllib.request.Request(taban + yol, data=govde, headers=ust, method=("POST" if veri is not None else "GET"))
::SH:    try:
::SH:        y = urllib.request.urlopen(req, timeout=15)
::SH:        ham = y.read(300000).decode("utf-8", "replace")
::SH:        try:
::SH:            return y.status, json.loads(ham or "{}")
::SH:        except ValueError:
::SH:            return y.status, {"ham": ham[:200]}
::SH:    except urllib.error.HTTPError as e:
::SH:        return e.code, {"ham": e.read(500).decode("utf-8", "replace")}
::SH:    except Exception as e:
::SH:        return 0, {"hata": "%s: %s" % (type(e).__name__, e)}
::SH:
::SH:mod = sys.argv[1] if len(sys.argv) > 1 else "saglik"
::SH:
::SH:if mod == "saglik":
::SH:    k, v = istek("/ingest/saglik")
::SH:    print("HTTP=%s" % k)
::SH:    print("INGEST_FFMPEG=%s" % v.get("ingest_ffmpeg"))
::SH:    print("RTMP_ACIK=%s" % v.get("rtmp_acik"))
::SH:    sys.exit(0 if k == 200 else 4)
::SH:
::SH:if mod == "render":
::SH:    k, v = istek("/api/vds/hedefler", None, os.environ.get("H_RENDER", "https://hamidocanli.com").rstrip("/"))
::SH:    print("HTTP=%s" % k)
::SH:    print("AKTIF=%s" % v.get("aktif"))
::SH:    sys.exit(0 if k == 200 else 4)
::SH:
::SH:# ---- mod == canli: yatay test akisi gonder, yerel RTMP'yi oku ve dogrula
::SH:SURE = 9
::SH:gen = subprocess.Popen(
::SH:    ["ffmpeg", "-v", "error", "-re", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=25",
::SH:     "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100", "-t", str(SURE),
::SH:     "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency", "-g", "25",
::SH:     "-c:a", "aac", "-f", "matroska", "pipe:1"],
::SH:    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
::SH:hedefler = [{"id": "ig-test", "ad": "Instagram test", "hedef_url": "rtmps://live-upload.instagram.com:443/rtmp/TESTTESTTESTTEST", "tls_verify": False}]
::SH:ilk = True
::SH:bitti = False
::SH:probe = None
::SH:basla = None
::SH:hata_kodu = 0
::SH:komut_satiri = ""
::SH:try:
::SH:    while not bitti:
::SH:        veri = b""
::SH:        son = time.time() + 1.0
::SH:        while time.time() < son:
::SH:            r, _, _ = select.select([gen.stdout], [], [], max(0.0, son - time.time()))
::SH:            if r:
::SH:                d = os.read(gen.stdout.fileno(), 1 << 20)
::SH:                if not d:
::SH:                    bitti = True
::SH:                    break
::SH:                veri += d
::SH:        if veri:
::SH:            k, v = istek("/ingest/parca", {"parca": base64.b64encode(veri).decode("ascii"), "baslik": ilk, "mime": "video/x-matroska", "hedefler": hedefler})
::SH:            if k != 200:
::SH:                print("HATA: /ingest/parca HTTP %s %s" % (k, str(v)[:200]))
::SH:                hata_kodu = 6
::SH:                break
::SH:            if ilk:
::SH:                ilk = False
::SH:                basla = time.time()
::SH:        if basla and probe is None and time.time() - basla >= 3.0:
::SH:            try:
::SH:                ps = subprocess.Popen(["ps", "-eo", "args"], stdout=subprocess.PIPE)
::SH:                cikti = ps.communicate()[0].decode("utf-8", "replace")
::SH:                for s in cikti.splitlines():
::SH:                    if "ffmpeg" in s and "-i pipe:0" in s:
::SH:                        komut_satiri = s.strip()
::SH:            except Exception:
::SH:                pass
::SH:            probe = subprocess.Popen(
::SH:                ["ffmpeg", "-hide_banner", "-v", "info", "-rw_timeout", "8000000", "-i", "rtmp://127.0.0.1:1935/live/yayin",
::SH:                 "-t", "4", "-map", "0:v:0", "-vf", "showinfo", "-f", "null", "-"],
::SH:                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
::SH:finally:
::SH:    try:
::SH:        gen.kill()
::SH:    except Exception:
::SH:        pass
::SH:
::SH:probe_metin = ""
::SH:if probe is not None:
::SH:    try:
::SH:        probe_metin = probe.communicate(timeout=25)[1].decode("utf-8", "replace")
::SH:    except Exception:
::SH:        try:
::SH:            probe.kill()
::SH:        except Exception:
::SH:            pass
::SH:istek("/ingest/durdur", {})
::SH:if hata_kodu:
::SH:    sys.exit(hata_kodu)
::SH:
::SH:print("INGEST_FFMPEG_KOMUT=%s" % (komut_satiri[:600] if komut_satiri else "(yakalanamadi)"))
::SH:uyum_acik = ("-g 60" in komut_satiri) and ("-keyint_min 60" in komut_satiri)
::SH:print("KOMUTTA_G60=%s" % uyum_acik)
::SH:m = re.search(r"Video: ([A-Za-z0-9]+)(?: \(([^)]*)\))?.*?, (\d+)x(\d+)", probe_metin)
::SH:genislik = yukseklik = 0
::SH:if m:
::SH:    genislik, yukseklik = int(m.group(3)), int(m.group(4))
::SH:    print("AKIS=%s profil=%s %dx%d" % (m.group(1), m.group(2), genislik, yukseklik))
::SH:else:
::SH:    print("AKIS=okunamadi")
::SH:fp = re.search(r"(\d+(?:\.\d+)?) fps", probe_metin)
::SH:print("FPS=%s" % (fp.group(1) if fp else "?"))
::SH:anahtar = [int(x.group(1)) for x in re.finditer(r"n:\s*(\d+)\b.*?iskey:1", probe_metin)]
::SH:fark = [b - a for a, b in zip(anahtar, anahtar[1:])]
::SH:print("ANAHTAR_KARE_ARALIGI_KARE=%s" % (fark[:6] if fark else "olculemedi"))
::SH:dikey = bool(genislik and yukseklik > genislik)
::SH:gop_tamam = bool(fark) and all(50 <= f <= 70 for f in fark)
::SH:print("DIKEY=%s  GOP_2SN=%s" % (dikey, gop_tamam))
::SH:sys.exit(0 if (uyum_acik and dikey and gop_tamam) else 7)
::SH:PY
::SH:if [ "$KAPAT" = 1 ]; then
::SH:  bilgi "kapatma modunda dogrulama testi yapilmaz"
::SH:elif [ "$SKIP_TEST" = 1 ]; then
::SH:  uyari "test atlandi (testsiz secenegi veya halic-yayin aktif degil)"
::SH:else
::SH:  TOKEN=$(sed -n 's/^VDS_SYNC_TOKEN=//p' "$ENVD" | head -1 | tr -d '"' | tr -d "'" | tr -d '\r')
::SH:  RENDER_URL=$(sed -n 's/^RENDER_API_URL=//p' "$ENVD" | head -1 | tr -d '"' | tr -d "'" | tr -d '\r')
::SH:  SAG=$(H_TOKEN="$TOKEN" python3 /tmp/halic_igu_yokla.py saglik 2>&1); SKOD=$?
::SH:  RND=$(H_TOKEN="$TOKEN" H_RENDER="${RENDER_URL:-https://hamidocanli.com}" python3 /tmp/halic_igu_yokla.py render 2>&1); RKOD=$?
::SH:  N1935=$(ss -tn state established '( sport = :1935 )' 2>/dev/null | tail -n +2 | wc -l)
::SH:  if [ "$SKOD" != 0 ]; then
::SH:    uyari "test atlandi: /ingest/saglik okunamadi ($(echo "$SAG" | tr '\n' ' ' | mk | cut -c1-160))"
::SH:  elif echo "$SAG" | grep -q 'INGEST_FFMPEG=True'; then
::SH:    uyari "test atlandi: kodlayici su an calisiyor (canli yayin olabilir)"
::SH:  elif [ "$N1935" != "0" ]; then
::SH:    uyari "test atlandi: 1935'e bagli istemci var (canli yayin olabilir)"
::SH:  elif [ "$RKOD" != 0 ] || ! echo "$RND" | grep -q 'AKTIF=False'; then
::SH:    uyari "test atlandi: Render'in 'yayin aktif degil' dedigi dogrulanamadi ($(echo "$RND" | tr '\n' ' ' | mk | cut -c1-120))"
::SH:  elif ! command -v ffmpeg >/dev/null 2>&1; then
::SH:    uyari "test atlandi: ffmpeg yok"
::SH:  else
::SH:    TEST=$(H_TOKEN="$TOKEN" python3 /tmp/halic_igu_yokla.py canli 2>&1); TKOD=$?
::SH:    echo "$TEST" | mk | cut -c1-400 | girin
::SH:    case "$TKOD" in
::SH:      0) ok "dogrulama BASARILI: komutta -g 60/-keyint_min 60, cikis dikey, anahtar kare ~2 sn" ;;
::SH:      6) kurtar "test akisi kodlayici tarafindan reddedildi (/ingest/parca HTTP hatasi)" ;;
::SH:      *) uyari "test calisti ama tum olcutler dogrulanamadi (kod $TKOD); yukaridaki satirlara bakin. Servis calisiyor, geri alinmadi." ;;
::SH:    esac
::SH:  fi
::SH:fi
::SH:
::SH:# ---------------------------------------------------------------- 6
::SH:baslik "6/6 Son durum"
::SH:echo "  halic-yayin: $(systemctl is-active halic-yayin 2>/dev/null) | DIGER_IG_UYUM satiri: $(grep -c '^DIGER_IG_UYUM=' "$ENVD") | degerler: $(grep -E '^DIGER_IG_(UYUM|KADRAJ)=' "$ENVD" | tr '\n' ' ')"
::SH:bitir 0

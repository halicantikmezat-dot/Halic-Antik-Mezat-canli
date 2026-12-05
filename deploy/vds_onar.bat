@echo off
setlocal EnableExtensions
REM ============================================================================
REM  VDS (94.102.2.52) TEK TIK ONARIM  -  halic-yayin / halic-mediamtx / halic-medya cakismasi
REM
REM  Sirayla (OpenSSH ile, VDS'e elle komut yazmaniz gerekmez):
REM    0. Python 3.6 UYUMU: VDS'teki /usr/bin/python3 3.6.8 ise ThreadingHTTPServer yoktur ve halic-yayin
REM       cokar. Bu betik yanindaki vds_py36_uyum.py ve vds_baslat.py dosyalarini VDS'e kopyalar,
REM       once halic kullanicisiyle deneyip (hicbir sey degismeden), sonra /opt/halic/deploy icine kurar.
REM    1. On kontrol: halic-yayin, vds_aktarici.py (yeni surum), python/flask/requests, ffmpeg, 1935.
REM    2. YEDEK: /etc/halic + ilgili unit dosyalari ve drop-in'ler, /opt/halic/yedek/onar-TARIH-SAAT klasorune
REM       (gizli bilgi icerir, yalnizca root okur).
REM    3. Eski halic-medya ayarlarindan VDS_SYNC_TOKEN ve VDS_RTMP_KAYNAK degerlerini okur.
REM       Jeton bulunamazsa YALNIZCA onu ister (yazarken gorunmez). Render'a gelip gelmedigini dener.
REM    4. halic-mediamtx'i durdurur ve kapatir (1935'i halic-rtmp tutuyor).
REM       halic-yayin icin drop-in yazar: eski After ve Wants silinir; After halic-rtmp.service olur.
REM    5. /etc/halic/halic-yayin.env dosyasina VDS_SYNC_TOKEN, VDS_RTMP_KAYNAK, VDS_IP=94.102.2.52,
REM       RENDER_API_URL=https://hamidocanli.com yazar (dosyadaki diger satirlar korunur).
REM    6. halic-yayin'i baslatir, kararli kalmasini bekler; 2 saniyelik test parcasini /ingest/parca
REM       adresine gonderip /ingest/saglik'i kontrol eder (canli yayin aciksa test atlanir).
REM    7. HATA olursa: halic-yayin kapatilir, halic-medya geri acilir. Sonunda maskeli kisa OZET.
REM
REM  Kullanim:  deploy\vds_onar.bat           (cift tikla veya cmd'den)
REM  Secenek (cmd'den):
REM    vds_onar.bat testsiz      2 saniyelik test parcasini GONDERME (yalniz servis ve saglik kontrolu)
REM  Ortam degiskenleri (istege bagli):
REM    VDS_IP (varsayilan 94.102.2.52), VDS_KULLANICI (root), VDS_SSH_PORT (22),
REM    VDS_SESSIZ=1 (onay sorma), VDS_PAUSE=0 (sonunda bekleme)
REM
REM  ONEMLI: Canli yayin KAPALIYKEN calistirin; servis yeniden baslarken aktarim kesilir.
REM  NOT: Sifre 2 kez sorulur (kopyalama + calistirma). Jeton gerekirse ucuncu bir soru gelir.
REM  NOT: Bu dosya ASCII'dir ve Windows 10+ ile gelen ssh ve scp kullanir.
REM  NOT: "::SH:" ile baslayan satirlar VDS'te calisan betiktir; dosyanin sonunda
REM       durur ve Windows tarafindan okunmaz (exit /b sonrasi).
REM ============================================================================

if not defined VDS_IP set "VDS_IP=94.102.2.52"
if not defined VDS_KULLANICI set "VDS_KULLANICI=root"
if not defined VDS_SSH_PORT set "VDS_SSH_PORT=22"
set "SKIP_TEST=0"
set "SONUC=1"
set "BETIK=%~nx0"
set "BETIK_DIZIN=%~dp0"
set "YAMA1=vds_py36_uyum.py"
set "YAMA2=vds_baslat.py"
for %%A in (%*) do (
  if /I "%%~A"=="testsiz" set "SKIP_TEST=1"
)

echo.
echo ================================================================
echo   VDS ONARIM  -  %VDS_KULLANICI%@%VDS_IP%:%VDS_SSH_PORT%
if "%SKIP_TEST%"=="1" echo   SECENEK: testsiz  ^(test parcasi gonderilmeyecek^)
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

for %%F in (%YAMA1% %YAMA2%) do (
  if not exist "%BETIK_DIZIN%%%F" (
    echo [HATA] Gerekli dosya bulunamadi: %BETIK_DIZIN%%%F
    echo        deploy klasorundeki vds_py36_uyum.py ve vds_baslat.py dosyalari birlikte durmali.
    goto :son
  )
)

if /I not "%VDS_SESSIZ%"=="1" (
  echo.
  echo UYARI: Canli yayin KAPALI olmali. Servisler yeniden baslatilirken aktarim kesilir.
  echo        Hata olursa eski halic-medya servisi otomatik geri acilir.
  choice /C EH /N /M "Devam edilsin mi? [E/H]: "
  if errorlevel 2 (
    echo Iptal edildi.
    set "SONUC=0"
    goto :son
  )
)

set "SSH_OPT=-o StrictHostKeyChecking=accept-new -o ServerAliveInterval=15 -o ServerAliveCountMax=8 -o ConnectTimeout=20"

echo.
echo [1/2] Onarim betigi ve Python 3.6 uyum dosyalari VDS'e kopyalaniyor ^(sifre sorulursa VDS sifresini yazin^)...
pushd "%BETIK_DIZIN%"
scp -P %VDS_SSH_PORT% %SSH_OPT% "%BETIK%" "%YAMA1%" "%YAMA2%" %VDS_KULLANICI%@%VDS_IP%:/tmp/
set "SCP_KOD=%ERRORLEVEL%"
popd
if not "%SCP_KOD%"=="0" (
  echo [HATA] Kopyalama basarisiz ^(scp kod %SCP_KOD%^). IP, kullanici, sifre ve 22 portunu kontrol edin.
  goto :son
)

echo.
echo [2/2] VDS'te onarim calistiriliyor ^(sifre tekrar sorulabilir; jeton gerekirse sorulur^)...
echo ----------------------------------------------------------------
set "UZAK=sed -n 's/^::SH://p' /tmp/%BETIK% | tr -d '\r' > /tmp/halic_onar.sh && test -s /tmp/halic_onar.sh && SKIP_TEST=%SKIP_TEST% BETIK_AD=%BETIK% bash /tmp/halic_onar.sh"
ssh -t -p %VDS_SSH_PORT% %SSH_OPT% %VDS_KULLANICI%@%VDS_IP% "%UZAK%"
set "SONUC=%ERRORLEVEL%"
echo ----------------------------------------------------------------

echo.
if "%SONUC%"=="0" (
  echo SONUC: ONARIM TAMAMLANDI. Siradaki adim: yonetici panelinde /api/vds/saglik adresini acin.
  echo "vds" bolumunde ingest_ffmpeg alani gorunmeli; sonra "diger" odasinda kisa test yayini deneyin.
) else if "%SONUC%"=="2" (
  echo SONUC: ONARIM BASARISIZ. Eski duzen ^(halic-medya^) geri acilmaya calisildi.
  echo Yukaridaki OZET ve [HATA] satirlarini paylasin.
) else (
  echo SONUC: ISLEM TAMAMLANAMADI ^(kod %SONUC%^). Yukaridaki OZET ve [HATA] satirlarina bakin.
)

:son
echo.
if /I not "%VDS_PAUSE%"=="0" pause
exit /b %SONUC%

::SH:#!/bin/bash
::SH:# VDS tarafi betigi: deploy/vds_onar.bat icinden ayiklanip calistirilir.
::SH:# Cikis kodlari: 0 = onarim tamam, 2 = onarim basarisiz (geri alma denendi), 1 = degisiklik yapilamadi.
::SH:export LC_ALL=C
::SH:umask 077
::SH:SELF=$(readlink -f "$0")
::SH:SKIP_TEST="${SKIP_TEST:-0}"
::SH:BETIK_AD="${BETIK_AD:-vds_onar.bat}"
::SH:
::SH:if [ "$(id -u)" != "0" ]; then
::SH:  if command -v sudo >/dev/null 2>&1; then
::SH:    exec sudo -n env SKIP_TEST="$SKIP_TEST" BETIK_AD="$BETIK_AD" bash "$SELF"
::SH:  fi
::SH:  echo "[HATA] root yetkisi gerekli (VDS_KULLANICI=root kullanin)."
::SH:  exit 1
::SH:fi
::SH:
::SH:HEDEF=/opt/halic
::SH:ETC=/etc/halic
::SH:UNITD=/etc/systemd/system
::SH:ENVD=$ETC/halic-yayin.env
::SH:SIMDI=$(date +%Y%m%d-%H%M%S)
::SH:YEDEK=$HEDEF/yedek/onar-$SIMDI
::SH:RENDER_URL="https://hamidocanli.com"
::SH:VDS_IP_DEGER="94.102.2.52"
::SH:OZET=()
::SH:DEGISTI=0
::SH:TOKEN=""
::SH:TOKEN_KAYNAK=""
::SH:RTMP=""
::SH:RTMP_KAYNAK=""
::SH:RENDER_AKTIF="bilinmiyor"
::SH:
::SH:ok()     { echo "  [OK]    $*"; OZET+=("OK     $*"); }
::SH:bilgi()  { echo "  [BILGI] $*"; }
::SH:uyari()  { echo "  [UYARI] $*"; OZET+=("UYARI  $*"); }
::SH:hata()   { echo "  [HATA]  $*"; OZET+=("HATA   $*"); }
::SH:baslik() { echo; echo "== $* =="; }
::SH:girin()  { sed 's/^/    /'; }
::SH:port_pid()  { ss -ltnp "sport = :$1" 2>/dev/null | grep -o 'pid=[0-9]*' | head -1 | cut -d= -f2; }
::SH:pid_unit()  { [ -n "$1" ] && grep -o '[^/]*\.service' "/proc/$1/cgroup" 2>/dev/null | tail -1; }
::SH:tanimli()   { systemctl cat "$1.service" >/dev/null 2>&1; }
::SH:
::SH:temizle() { rm -f "/tmp/$BETIK_AD" /tmp/vds_py36_uyum.py /tmp/vds_baslat.py /tmp/halic_onar_deneme.py /tmp/halic_maske.py /tmp/halic_kesif.py /tmp/halic_kesif.txt /tmp/halic_envyaz.py /tmp/halic_render.py /tmp/halic_yokla.py "$SELF"; }
::SH:trap temizle EXIT
::SH:
::SH:bitir() {
::SH:  KOD="${1:-0}"
::SH:  echo
::SH:  echo "=================== OZET ==================="
::SH:  for s in "${OZET[@]}"; do echo " $s"; done
::SH:  echo " ----------------------------------------"
::SH:  case "$KOD" in
::SH:    0) echo " >> SONUC: ONARIM TAMAM. halic-yayin yeni alici olarak 8090'da calisiyor." ;;
::SH:    2) echo " >> SONUC: ONARIM BASARISIZ; eski duzen (halic-medya) geri acildi/denendi. [HATA] ve log satirlarini paylasin." ;;
::SH:    *) echo " >> SONUC: ISLEM YAPILAMADI (hicbir sey degistirilmedi veya on kontrol basarisiz). [HATA] satirlarina bakin." ;;
::SH:  esac
::SH:  [ -d "$YEDEK" ] && echo " Yedek: $YEDEK (gizli bilgi icerir, yalniz root okur)"
::SH:  echo "============================================"
::SH:  exit "$KOD"
::SH:}
::SH:
::SH:# ------------------------------------------------ gizli deger maskeleme
::SH:cat > /tmp/halic_maske.py <<'PY'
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
::SH:  mk() { python3 /tmp/halic_maske.py; }
::SH:else
::SH:  mk() { sed -E 's/(([Tt][Oo][Kk][Ee][Nn]|[Ss][Ee][Cc][Rr][Ee][Tt]|[Pp][Aa][Ss][Ss]|[Kk][Ee][Yy])[A-Za-z0-9_]*[=:][ ]*)[^ ]+/\1***/g; s#(rtmps?://[^ ]*/)[A-Za-z0-9_.-]{16,}#\1***#g'; }
::SH:fi
::SH:
::SH:# ------------------------------------------------ eski halic-medya ayarlarindan jeton ve RTMP kaynagi bulma
::SH:cat > /tmp/halic_kesif.py <<'PY'
::SH:import os, re, subprocess
::SH:
::SH:def calistir(*a):
::SH:    try:
::SH:        p = subprocess.Popen(list(a), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
::SH:        cikti = p.communicate(timeout=10)[0]
::SH:        return cikti.decode("utf-8", "replace")
::SH:    except Exception:
::SH:        return ""
::SH:
::SH:def oku(yol, sinir=300000):
::SH:    try:
::SH:        with open(yol, "r", encoding="utf-8", errors="replace") as f:
::SH:            return f.read(sinir)
::SH:    except Exception:
::SH:        return ""
::SH:
::SH:birim = "halic-medya.service"
::SH:unit = calistir("systemctl", "cat", birim)
::SH:env_gor = calistir("systemctl", "show", "-p", "Environment", birim)
::SH:kaynaklar = [("medya unit/Environment", unit + "\n" + env_gor)]
::SH:for ef in re.findall(r"^EnvironmentFile=-?(\S+)", unit, re.M):
::SH:    kaynaklar.append(("medya env dosyasi", oku(ef)))
::SH:kaynaklar.append(("mevcut halic-yayin.env", oku("/etc/halic/halic-yayin.env")))
::SH:wd = calistir("systemctl", "show", "-p", "WorkingDirectory", birim).strip().split("=", 1)[-1]
::SH:gorulen = set()
::SH:betikler = []
::SH:for satir in unit.splitlines():
::SH:    if not satir.startswith("ExecStart"):
::SH:        continue
::SH:    for s in re.findall(r"[^\s=]+\.(?:py|sh|js)\b", satir):
::SH:        yol = s if s.startswith("/") else os.path.join(wd or ".", s)
::SH:        if yol not in gorulen:
::SH:            gorulen.add(yol)
::SH:            betikler.append(("medya betigi", oku(yol)))
::SH:kaynaklar.extend(betikler)
::SH:
::SH:SIRA = ["VDS_SYNC_TOKEN", "ENTEGRASYON_TOKEN", "MEZAT_API_KEY", "VDS_TOKEN", "SYNC_TOKEN"]
::SH:ENV_RE = re.compile(r"""(?:^|[\s"'=])(VDS_SYNC_TOKEN|ENTEGRASYON_TOKEN|MEZAT_API_KEY|VDS_TOKEN|SYNC_TOKEN)=["']?([^"'\s]+)""", re.M)
::SH:BETIK_RE = re.compile(r"""(VDS_SYNC_TOKEN|ENTEGRASYON_TOKEN|MEZAT_API_KEY|VDS_TOKEN|SYNC_TOKEN|TOKEN|API_KEY)["']?\s*[:=,)]\s*["']([A-Za-z0-9_\-\.]{12,})["']""")
::SH:
::SH:def gecerli(v):
::SH:    return len(v) >= 8 and not re.search(r"(?i)degistir|ornek|xxxx|changeme|your|buraya", v)
::SH:
::SH:adaylar = []
::SH:for i, (ad, metin) in enumerate(kaynaklar):
::SH:    for m in ENV_RE.finditer(metin):
::SH:        if gecerli(m.group(2)):
::SH:            adaylar.append((SIRA.index(m.group(1)), i, m.group(2), ad))
::SH:    if ad == "medya betigi":
::SH:        for m in BETIK_RE.finditer(metin):
::SH:            if gecerli(m.group(2)):
::SH:                adaylar.append((10, i, m.group(2), ad))
::SH:adaylar.sort(key=lambda x: (x[0], x[1]))
::SH:token, token_kaynak = ("", "")
::SH:if adaylar:
::SH:    token, token_kaynak = adaylar[0][2], adaylar[0][3]
::SH:
::SH:RTMP_ENV = re.compile(r"""(?:^|[\s"'=])(VDS_RTMP_KAYNAK|RTMP_URL|RTMP_KAYNAK|RTMP_HEDEF|RTMP_TARGET|RTMP_ADDR|RTMP)=["']?(rtmp://[^"'\s]+)""", re.M)
::SH:RTMP_HER = re.compile(r"""rtmp://[^\s"'`)\],;]+""")
::SH:
::SH:def temiz_rtmp(u):
::SH:    u = u.rstrip(".,;)")
::SH:    if re.search(r"[%{}$<>]", u):
::SH:        return ""
::SH:    if u.count("/") < 4:
::SH:        return ""
::SH:    return u.replace("rtmp://94.102.2.52", "rtmp://127.0.0.1", 1)
::SH:
::SH:rtmp, rtmp_kaynak = ("", "")
::SH:for ad, metin in kaynaklar:
::SH:    if ad == "mevcut halic-yayin.env":
::SH:        continue
::SH:    for m in RTMP_ENV.finditer(metin):
::SH:        u = temiz_rtmp(m.group(2))
::SH:        if u:
::SH:            rtmp, rtmp_kaynak = u, ad + " (" + m.group(1) + ")"
::SH:            break
::SH:    if rtmp:
::SH:        break
::SH:if not rtmp:
::SH:    yerel = []
::SH:    diger = []
::SH:    for ad, metin in kaynaklar:
::SH:        if ad == "mevcut halic-yayin.env":
::SH:            continue
::SH:        for m in RTMP_HER.finditer(metin):
::SH:            u = temiz_rtmp(m.group(0))
::SH:            if not u:
::SH:                continue
::SH:            (yerel if ("127.0.0.1" in u or "localhost" in u) else diger).append((u, ad))
::SH:    secim = (yerel or diger or [("", "")])[0]
::SH:    rtmp, rtmp_kaynak = secim[0], secim[1]
::SH:
::SH:with open("/tmp/halic_kesif.txt", "w") as f:
::SH:    f.write("TOKEN=%s\n" % token)
::SH:    f.write("TOKEN_KAYNAK=%s\n" % token_kaynak)
::SH:    f.write("RTMP=%s\n" % rtmp)
::SH:    f.write("RTMP_KAYNAK=%s\n" % rtmp_kaynak)
::SH:os.chmod("/tmp/halic_kesif.txt", 0o600)
::SH:PY
::SH:
::SH:# ------------------------------------------------ Render'a erisim ve jeton dogrulama (yalniz GET)
::SH:cat > /tmp/halic_render.py <<'PY'
::SH:import json, os, urllib.request, urllib.error
::SH:url = os.environ["H_RENDER"].rstrip("/") + "/api/vds/hedefler"
::SH:r = urllib.request.Request(url, headers={"X-Vds-Token": os.environ.get("H_TOKEN", ""), "User-Agent": "halic-vds-onar"})
::SH:try:
::SH:    y = urllib.request.urlopen(r, timeout=10)
::SH:    veri = json.loads(y.read(200000).decode("utf-8", "replace"))
::SH:    hedefler = veri.get("hedefler") or []
::SH:    print("KOD=%s" % y.status)
::SH:    print("AKTIF=%s" % veri.get("aktif"))
::SH:    print("HEDEF_SAYISI=%s" % len(hedefler))
::SH:    print("HEDEF_IDLER=" + ",".join(str(h.get("id")) for h in hedefler if isinstance(h, dict)))
::SH:except urllib.error.HTTPError as e:
::SH:    print("KOD=%s" % e.code)
::SH:except Exception as e:
::SH:    print("KOD=0")
::SH:    print("HATA=" + str(e)[:120])
::SH:PY
::SH:render_kontrol() { H_TOKEN="$1" H_RENDER="$RENDER_URL" python3 /tmp/halic_render.py 2>&1; }
::SH:
::SH:# ------------------------------------------------ env dosyasina yazma (diger satirlar korunur)
::SH:cat > /tmp/halic_envyaz.py <<'PY'
::SH:import os, re
::SH:yol = os.environ.get("H_ENV_YOL", "/etc/halic/halic-yayin.env")
::SH:sablon = os.environ.get("H_SABLON", "/opt/halic/deploy/halic-yayin.env.ornek")
::SH:kaynak = yol if os.path.exists(yol) else sablon
::SH:with open(kaynak, "r", encoding="utf-8", errors="replace") as f:
::SH:    satirlar = f.read().replace("\r", "").split("\n")
::SH:ip = os.environ["H_IP"]
::SH:yeni = [
::SH:    ("VDS_SYNC_TOKEN", os.environ["H_TOKEN"]),
::SH:    ("RENDER_API_URL", os.environ["H_RENDER"]),
::SH:    ("VDS_IP", ip),
::SH:    ("VDS_INGEST_PORT", "8090"),
::SH:    ("VDS_RTMP_KAYNAK", os.environ["H_RTMP"]),
::SH:    ("VDS_GLOBAL_RTMP", "rtmp://%s:1935/live/yayin" % ip),
::SH:    ("VDS_KAYNAK_DURUM_URL", os.environ.get("H_DURUM", "")),
::SH:]
::SH:
::SH:def deger_yaz(v):
::SH:    if re.fullmatch(r"[A-Za-z0-9_:/.?&=%@+,\-]*", v):
::SH:        return v
::SH:    return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'
::SH:
::SH:for ad, deger in yeni:
::SH:    satir_yeni = "%s=%s" % (ad, deger_yaz(deger))
::SH:    bulundu = False
::SH:    for i, s in enumerate(satirlar):
::SH:        if re.match(r"^\s*" + re.escape(ad) + r"\s*=", s):
::SH:            satirlar[i] = satir_yeni
::SH:            bulundu = True
::SH:            break
::SH:    if not bulundu:
::SH:        for i, s in enumerate(satirlar):
::SH:            if re.match(r"^\s*#\s*" + re.escape(ad) + r"\s*=", s):
::SH:                satirlar[i] = satir_yeni
::SH:                bulundu = True
::SH:                break
::SH:    if not bulundu:
::SH:        satirlar.append(satir_yeni)
::SH:metin = "\n".join(satirlar).rstrip("\n") + "\n"
::SH:gecici = yol + ".tmp"
::SH:with open(gecici, "w", encoding="utf-8") as f:
::SH:    f.write(metin)
::SH:os.chmod(gecici, 0o600)
::SH:os.replace(gecici, yol)
::SH:PY
::SH:
::SH:# ------------------------------------------------ ingest yoklama ve test parcasi
::SH:cat > /tmp/halic_yokla.py <<'PY'
::SH:import base64, json, os, subprocess, sys, time, urllib.request, urllib.error
::SH:mod = sys.argv[1] if len(sys.argv) > 1 else "saglik"
::SH:tok = os.environ.get("H_TOKEN", "")
::SH:base = "http://127.0.0.1:8090"
::SH:
::SH:def istek(yol, veri=None):
::SH:    basl = {"Content-Type": "application/json"}
::SH:    if tok:
::SH:        basl["X-Vds-Token"] = tok
::SH:    data = json.dumps(veri).encode("utf-8") if veri is not None else None
::SH:    r = urllib.request.Request(base + yol, data=data, headers=basl, method="POST" if data is not None else "GET")
::SH:    try:
::SH:        y = urllib.request.urlopen(r, timeout=15)
::SH:        return y.status, y.read(4000).decode("utf-8", "replace")
::SH:    except urllib.error.HTTPError as e:
::SH:        try:
::SH:            return e.code, e.read(4000).decode("utf-8", "replace")
::SH:        except Exception:
::SH:            return e.code, ""
::SH:    except Exception as e:
::SH:        return 0, str(e)[:150]
::SH:
::SH:def saglik():
::SH:    kod, govde = istek("/ingest/saglik")
::SH:    try:
::SH:        veri = json.loads(govde)
::SH:    except Exception:
::SH:        veri = {}
::SH:    return kod, veri
::SH:
::SH:def yaz(veri):
::SH:    for k in ("saglik", "rtmp_acik", "kaynak_canli", "ingest_ffmpeg", "ingest_son_hata"):
::SH:        print("  %s=%s" % (k, veri.get(k)))
::SH:    print("  sorunlar=" + ",".join(veri.get("sorunlar") or []))
::SH:
::SH:if mod == "saglik":
::SH:    kod, veri = saglik()
::SH:    print("GET /ingest/saglik -> HTTP %s" % kod)
::SH:    if kod == 200 and "ingest_ffmpeg" in veri:
::SH:        yaz(veri)
::SH:        print("SONUC=OK")
::SH:        sys.exit(0)
::SH:    print("SONUC=HATA (yanit yeni surum degil veya HTTP %s)" % kod)
::SH:    sys.exit(4)
::SH:
::SH:# mod == "parca": 2 saniyelik test videosu uretip iki parca halinde gonder
::SH:cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error",
::SH:       "-f", "lavfi", "-i", "testsrc=size=320x240:rate=15",
::SH:       "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100",
::SH:       "-t", "2", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
::SH:       "-c:a", "aac", "-f", "matroska", "pipe:1"]
::SH:p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
::SH:ham, hata = p.communicate(timeout=40)
::SH:if p.returncode != 0 or len(ham) < 1000:
::SH:    print("TEST parcasi uretilemedi: " + hata.decode("utf-8", "replace")[:200])
::SH:    print("SONUC=HATA")
::SH:    sys.exit(3)
::SH:print("Test parcasi: %d bayt (2 sn, matroska h264+aac)" % len(ham))
::SH:kesim = int(len(ham) * 0.6)
::SH:basari = True
::SH:try:
::SH:    k1, g1 = istek("/ingest/parca", {"parca": base64.b64encode(ham[:kesim]).decode("ascii"), "baslik": True, "mime": "video/x-matroska", "hedefler": []})
::SH:    print("POST /ingest/parca (1/2, baslikli) -> HTTP %s %s" % (k1, g1[:160].replace("\n", " ")))
::SH:    if k1 != 200:
::SH:        basari = False
::SH:    time.sleep(1.0)
::SH:    k2, g2 = istek("/ingest/parca", {"parca": base64.b64encode(ham[kesim:]).decode("ascii"), "baslik": False, "mime": "video/x-matroska", "hedefler": []})
::SH:    print("POST /ingest/parca (2/2) -> HTTP %s %s" % (k2, g2[:160].replace("\n", " ")))
::SH:    if k2 != 200:
::SH:        basari = False
::SH:    time.sleep(3.0)
::SH:    kod, veri = saglik()
::SH:    print("GET /ingest/saglik -> HTTP %s" % kod)
::SH:    yaz(veri)
::SH:    if kod != 200 or not veri.get("ingest_ffmpeg"):
::SH:        print("  >> ingest ffmpeg parcadan sonra calismiyor (RTMP'ye basamiyor olabilir)")
::SH:        basari = False
::SH:    if veri.get("rtmp_acik") is False:
::SH:        basari = False
::SH:finally:
::SH:    istek("/ingest/durdur", {"durdur": True})
::SH:print("SONUC=" + ("OK" if basari else "HATA"))
::SH:sys.exit(0 if basari else 4)
::SH:PY
::SH:
::SH:jeton_sor() {
::SH:  local mesaj="$1"
::SH:  local girilen=""
::SH:  printf "  %s (gorunmez, yapistirip Enter): " "$mesaj"
::SH:  if ! { read -rs girilen < /dev/tty; } 2>/dev/null; then echo; echo "  (etkilesimli terminal yok; jeton istenemedi)"; return 1; fi
::SH:  echo
::SH:  girilen=$(printf '%s' "$girilen" | tr -d '\r\n \t')
::SH:  if echo "$girilen" | grep -Eq '^[A-Za-z0-9_.:@+/=-]{8,}$'; then TOKEN="$girilen"; return 0; fi
::SH:  echo "  (jeton bicimi gecersiz: en az 8 karakter, bosluksuz)"
::SH:  return 1
::SH:}
::SH:
::SH:geri_al() {
::SH:  baslik "GERI ALMA: halic-yayin kapatiliyor, halic-medya geri aciliyor"
::SH:  echo "  halic-yayin son loglar (maskeli):"
::SH:  journalctl -u halic-yayin -n 30 --no-pager -o short-iso 2>&1 | cut -c1-260 | mk | girin
::SH:  systemctl disable --now halic-yayin >/dev/null 2>&1
::SH:  uyari "halic-yayin durduruldu ve acilista kapatildi"
::SH:  if tanimli halic-medya; then
::SH:    systemctl reset-failed halic-medya >/dev/null 2>&1
::SH:    PX=$(port_pid 8090)
::SH:    [ -n "$PX" ] && uyari "8090 hala dolu (pid $PX, unit: $(pid_unit "$PX")); halic-medya baslamayabilir"
::SH:    systemctl enable --now halic-medya >/dev/null 2>&1
::SH:    sleep 4
::SH:    if systemctl is-active --quiet halic-medya; then
::SH:      ok "halic-medya geri acildi (eski duzen)"
::SH:    else
::SH:      hata "halic-medya acilamadi; son loglar:"
::SH:      journalctl -u halic-medya -n 20 --no-pager -o short-iso 2>&1 | cut -c1-260 | mk | girin
::SH:    fi
::SH:  else
::SH:    hata "halic-medya.service tanimli degil; geri acilamadi"
::SH:  fi
::SH:}
::SH:kurtar() {
::SH:  hata "$*"
::SH:  if [ "$DEGISTI" = 1 ]; then geri_al; bitir 2; fi
::SH:  bitir 1
::SH:}
::SH:
::SH:# ---------------------------------------------------------------- 1
::SH:baslik "1/7 On kontrol"
::SH:echo "  $(. /etc/os-release 2>/dev/null; echo "${PRETTY_NAME:-linux}") / $(uname -m)"
::SH:command -v systemctl >/dev/null 2>&1 || { hata "systemd (systemctl) yok"; bitir 1; }
::SH:tanimli halic-yayin || { hata "halic-yayin.service tanimli degil (once vds_guncelle.bat calistirin)"; bitir 1; }
::SH:if [ -f "$HEDEF/deploy/vds_baslat.py" ] && [ -f "$HEDEF/moduller/yayin_koprusu/vds_aktarici.py" ]; then
::SH:  ok "$HEDEF dosyalari mevcut"
::SH:else
::SH:  hata "$HEDEF/deploy/vds_baslat.py veya vds_aktarici.py yok (once vds_guncelle.bat)"; bitir 1
::SH:fi
::SH:if grep -q ingest_ffmpeg "$HEDEF/moduller/yayin_koprusu/vds_aktarici.py"; then ok "vds_aktarici.py yeni surum"; else hata "vds_aktarici.py ESKI surum (once vds_guncelle.bat)"; bitir 1; fi
::SH:APT_GUNCEL=0
::SH:apt_kur() {
::SH:  command -v apt-get >/dev/null 2>&1 || return 1
::SH:  if [ "$APT_GUNCEL" = 0 ]; then DEBIAN_FRONTEND=noninteractive apt-get update -qq >/dev/null 2>&1; APT_GUNCEL=1; fi
::SH:  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "$@" >/dev/null 2>&1
::SH:}
::SH:command -v python3 >/dev/null 2>&1 || apt_kur python3
::SH:command -v python3 >/dev/null 2>&1 || { hata "python3 yok ve kurulamadi"; bitir 1; }
::SH:if ! python3 -c 'import flask, requests' 2>/dev/null; then
::SH:  apt_kur python3-flask python3-requests
::SH:  python3 -c 'import flask, requests' 2>/dev/null || python3 -m pip install -q flask requests >/dev/null 2>&1
::SH:  if python3 -c 'import flask, requests' 2>/dev/null; then uyari "flask/requests eksikti, kuruldu"; else hata "flask/requests kurulamadi: halic-yayin bu yuzden cokuyor olabilir"; bitir 1; fi
::SH:else
::SH:  ok "python3, flask ve requests hazir"
::SH:fi
::SH:
::SH:# --- Python surumu ve Python 3.6 uyum yamasi (VDS'te 3.6.8: ThreadingHTTPServer yok) ---
::SH:PYV=$(/usr/bin/python3 -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])' 2>/dev/null)
::SH:[ -n "$PYV" ] || { hata "/usr/bin/python3 calistirilamadi (unit ExecStart bu yolu kullaniyor)"; bitir 1; }
::SH:bilgi "/usr/bin/python3 surumu: $PYV"
::SH:if [ -f /tmp/vds_py36_uyum.py ] && [ -f /tmp/vds_baslat.py ]; then
::SH:  chmod 644 /tmp/vds_py36_uyum.py /tmp/vds_baslat.py
::SH:  ok "uyum dosyalari VDS'e ulasti (vds_py36_uyum.py, vds_baslat.py)"
::SH:else
::SH:  hata "vds_py36_uyum.py / vds_baslat.py /tmp icinde yok (kopyalama eksik)"; bitir 1
::SH:fi
::SH:cat > /tmp/halic_onar_deneme.py <<'PY'
::SH:import io, sys, types, traceback
::SH:asama, kok = sys.argv[1], sys.argv[2]
::SH:print("python=%s" % sys.version.split()[0])
::SH:sys.path.insert(0, asama)
::SH:try:
::SH:    with io.open(asama + "/vds_baslat.py", encoding="utf-8") as f:
::SH:        compile(f.read(), "vds_baslat.py", "exec")
::SH:    import vds_py36_uyum
::SH:    from http.server import ThreadingHTTPServer
::SH:    print("OK    uyum yamasi yuklendi, ThreadingHTTPServer mevcut")
::SH:except BaseException:
::SH:    print("HATA  uyum yamasi/baslatici yuklenemedi:")
::SH:    traceback.print_exc(file=sys.stdout)
::SH:    sys.exit(5)
::SH:kod = 0
::SH:for ad in ("flask", "requests"):
::SH:    try:
::SH:        __import__(ad)
::SH:        print("OK    %s" % ad)
::SH:    except Exception as e:
::SH:        print("HATA  %s: %s: %s" % (ad, type(e).__name__, e))
::SH:        kod = 3
::SH:if kod == 0:
::SH:    sys.path.insert(0, kok)
::SH:    for ad, alt in (("moduller", ""), ("moduller.sosyal_havuz", "/sosyal_havuz"), ("moduller.yayin_koprusu", "/yayin_koprusu")):
::SH:        p = types.ModuleType(ad)
::SH:        p.__path__ = [kok + "/moduller" + alt]
::SH:        sys.modules[ad] = p
::SH:    try:
::SH:        __import__("moduller.yayin_koprusu.vds_aktarici")
::SH:        print("OK    vds_aktarici ice aktarildi (sunucu baslatilmadi)")
::SH:    except BaseException:
::SH:        print("HATA  vds_aktarici ice aktarilamadi:")
::SH:        traceback.print_exc(file=sys.stdout)
::SH:        kod = 4
::SH:sys.exit(kod)
::SH:PY
::SH:chmod 644 /tmp/halic_onar_deneme.py
::SH:if id halic >/dev/null 2>&1 && command -v runuser >/dev/null 2>&1; then
::SH:  DKIM=halic
::SH:  HHOME=$(getent passwd halic | cut -d: -f6)
::SH:  DENEME=$(cd / && runuser -u halic -- env HOME="${HHOME:-/}" PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 /tmp/halic_onar_deneme.py /tmp "$HEDEF" 2>&1); DKOD=$?
::SH:else
::SH:  DKIM=root
::SH:  uyari "halic kullanicisi/runuser yok; yama denemesi root ile yapiliyor"
::SH:  DENEME=$(cd / && env PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 /tmp/halic_onar_deneme.py /tmp "$HEDEF" 2>&1); DKOD=$?
::SH:fi
::SH:if [ "$DKOD" = 0 ]; then
::SH:  ok "$DKIM ile deneme: yama + flask + requests + vds_aktarici ice aktarma tamam (Python $PYV)"
::SH:else
::SH:  echo "$DENEME" | mk | cut -c1-300 | girin
::SH:  hata "$DKIM ile ice aktarma basarisiz (kod $DKOD): halic-yayin bu haliyle calismaz; hicbir sey degistirilmedi"
::SH:  bitir 1
::SH:fi
::SH:
::SH:command -v ffmpeg >/dev/null 2>&1 || apt_kur ffmpeg
::SH:if command -v ffmpeg >/dev/null 2>&1; then
::SH:  ENC=$(ffmpeg -hide_banner -encoders 2>/dev/null)
::SH:  echo "$ENC" | grep -q libx264 || { hata "ffmpeg libx264 encoder yok"; bitir 1; }
::SH:  echo "$ENC" | grep -q ' aac ' || { hata "ffmpeg aac encoder yok"; bitir 1; }
::SH:  ok "ffmpeg (libx264 + aac) hazir"
::SH:else
::SH:  hata "ffmpeg yok ve kurulamadi"; bitir 1
::SH:fi
::SH:if tanimli halic-medya; then ok "halic-medya tanimli (jeton kaynagi ve geri alma icin)"; else uyari "halic-medya tanimli degil: jeton kaynagi ve geri alma yok"; fi
::SH:P1935=$(port_pid 1935)
::SH:if [ -n "$P1935" ]; then
::SH:  ok "1935 dinleniyor (unit: $(pid_unit "$P1935"))"
::SH:else
::SH:  hata "1935 (RTMP) dinlenmiyor: halic-rtmp calismiyor; ingest yayin basamaz"; bitir 1
::SH:fi
::SH:for u in halic-medya halic-rtmp halic-yayin halic-mediamtx; do
::SH:  tanimli "$u" && bilgi "$u: aktif=$(systemctl is-active "$u" 2>/dev/null) acilista=$(systemctl is-enabled "$u" 2>/dev/null)"
::SH:done
::SH:
::SH:# ---------------------------------------------------------------- 2
::SH:baslik "2/7 Yedek"
::SH:mkdir -p "$HEDEF/yedek" "$YEDEK"
::SH:chmod 700 "$HEDEF/yedek" "$YEDEK"
::SH:[ -d "$ETC" ] && tar -czf "$YEDEK/etc_halic.tgz" -C / etc/halic 2>/dev/null
::SH:for u in halic-yayin halic-mediamtx halic-medya halic-rtmp; do
::SH:  FP=$(systemctl show -p FragmentPath "$u.service" 2>/dev/null | cut -d= -f2-)
::SH:  [ -n "$FP" ] && [ -f "$FP" ] && cp -a --parents "$FP" "$YEDEK"/
::SH:  for d in $(systemctl show -p DropInPaths "$u.service" 2>/dev/null | cut -d= -f2-); do
::SH:    [ -f "$d" ] && cp -a --parents "$d" "$YEDEK"/
::SH:  done
::SH:done
::SH:[ -f "$UNITD/halic-yayin.slice" ] && cp -a --parents "$UNITD/halic-yayin.slice" "$YEDEK"/
::SH:mkdir -p "$YEDEK/opt_halic_deploy"
::SH:for f in vds_baslat.py vds_py36_uyum.py; do
::SH:  [ -f "$HEDEF/deploy/$f" ] && cp -a "$HEDEF/deploy/$f" "$YEDEK/opt_halic_deploy/"
::SH:done
::SH:{
::SH:  for u in halic-medya halic-rtmp halic-yayin halic-mediamtx; do
::SH:    echo "$u: aktif=$(systemctl is-active "$u" 2>/dev/null) acilista=$(systemctl is-enabled "$u" 2>/dev/null)"
::SH:  done
::SH:  echo "1935 sahibi: $(pid_unit "$(port_pid 1935)")"
::SH:  echo "8090 sahibi: $(pid_unit "$(port_pid 8090)")"
::SH:} > "$YEDEK/onceki_durum.txt" 2>&1
::SH:chmod -R go-rwx "$YEDEK"
::SH:ok "Yedek alindi: $YEDEK (etc_halic.tgz, unit dosyalari, drop-in'ler, onceki_durum.txt)"
::SH:
::SH:# ---------------------------------------------------------------- 3
::SH:baslik "3/7 Eski halic-medya ayarlarindan jeton ve RTMP kaynagi"
::SH:python3 /tmp/halic_kesif.py 2>/dev/null
::SH:TOKEN=$(sed -n 's/^TOKEN=//p' /tmp/halic_kesif.txt 2>/dev/null)
::SH:TOKEN_KAYNAK=$(sed -n 's/^TOKEN_KAYNAK=//p' /tmp/halic_kesif.txt 2>/dev/null)
::SH:RTMP=$(sed -n 's/^RTMP=//p' /tmp/halic_kesif.txt 2>/dev/null)
::SH:RTMP_KAYNAK=$(sed -n 's/^RTMP_KAYNAK=//p' /tmp/halic_kesif.txt 2>/dev/null)
::SH:if [ -n "$TOKEN" ]; then
::SH:  ok "VDS_SYNC_TOKEN bulundu (${#TOKEN} karakter; kaynak: $TOKEN_KAYNAK)"
::SH:else
::SH:  uyari "Eski ayarlarda VDS_SYNC_TOKEN bulunamadi"
::SH:  if jeton_sor "Render panelindeki VDS_SYNC_TOKEN degerini girin"; then TOKEN_KAYNAK="elle girildi"; ok "Jeton girildi (${#TOKEN} karakter)"; else hata "Jeton alinamadi; degisiklik yapilmadi"; bitir 1; fi
::SH:fi
::SH:if [ -n "$RTMP" ]; then
::SH:  ok "VDS_RTMP_KAYNAK bulundu: $(echo "$RTMP" | mk) (kaynak: $RTMP_KAYNAK)"
::SH:else
::SH:  RTMP="rtmp://127.0.0.1:1935/live/yayin"
::SH:  uyari "Eski ayarlarda RTMP adresi bulunamadi; varsayilan kullanilacak: $RTMP"
::SH:fi
::SH:RH=$(echo "$RTMP" | sed -E 's#^rtmps?://([^/:]+)(:([0-9]+))?/.*#\1 \3#')
::SH:RHOST=${RH%% *}; RPORT=${RH##* }; [ "$RPORT" = "$RHOST" ] || [ -z "$RPORT" ] && RPORT=1935
::SH:if timeout 2 bash -c "exec 3<>/dev/tcp/$RHOST/$RPORT" 2>/dev/null; then ok "RTMP sunucusuna TCP baglanti acik ($RHOST:$RPORT)"; else uyari "RTMP sunucusuna TCP baglanti kurulamadi ($RHOST:$RPORT)"; fi
::SH:SON=$(render_kontrol "$TOKEN")
::SH:KOD=$(echo "$SON" | sed -n 's/^KOD=//p')
::SH:if [ "$KOD" = "403" ]; then
::SH:  uyari "Bulunan jeton Render tarafindan reddedildi (HTTP 403)"
::SH:  if jeton_sor "Render panelindeki VDS_SYNC_TOKEN degerini girin"; then
::SH:    TOKEN_KAYNAK="elle girildi"
::SH:    SON=$(render_kontrol "$TOKEN"); KOD=$(echo "$SON" | sed -n 's/^KOD=//p')
::SH:  fi
::SH:  [ "$KOD" = "403" ] && { hata "Render jetonu reddediyor (403): degerin Render'daki VDS_SYNC_TOKEN ile ayni olmasi gerekir; degisiklik yapilmadi"; bitir 1; }
::SH:fi
::SH:if [ "$KOD" = "200" ]; then
::SH:  RENDER_AKTIF=$(echo "$SON" | sed -n 's/^AKTIF=//p')
::SH:  ok "Render erisimi ve jeton dogru (HTTP 200; yayin aktif=$RENDER_AKTIF; hedef sayisi=$(echo "$SON" | sed -n 's/^HEDEF_SAYISI=//p'); idler: $(echo "$SON" | sed -n 's/^HEDEF_IDLER=//p' | mk))"
::SH:else
::SH:  uyari "Render dogrulanamadi (kod ${KOD:-?} $(echo "$SON" | sed -n 's/^HATA=//p' | mk)); jeton dogrulanmadan devam ediliyor"
::SH:fi
::SH:
::SH:# ---------------------------------------------------------------- 4
::SH:baslik "4/7 halic-mediamtx kapatma ve halic-yayin drop-in"
::SH:DEGISTI=1
::SH:systemctl stop halic-yayin >/dev/null 2>&1
::SH:if id halic >/dev/null 2>&1; then YSAH="halic:halic"; else YSAH="root:root"; fi
::SH:if install -m 644 /tmp/vds_py36_uyum.py "$HEDEF/deploy/vds_py36_uyum.py" && install -m 755 /tmp/vds_baslat.py "$HEDEF/deploy/vds_baslat.py"; then
::SH:  chown "$YSAH" "$HEDEF/deploy/vds_py36_uyum.py" "$HEDEF/deploy/vds_baslat.py" 2>/dev/null
::SH:  command -v restorecon >/dev/null 2>&1 && restorecon "$HEDEF/deploy/vds_py36_uyum.py" "$HEDEF/deploy/vds_baslat.py" >/dev/null 2>&1
::SH:  ok "Python 3.6 uyum dosyalari kuruldu: $HEDEF/deploy/vds_py36_uyum.py ve vds_baslat.py (onceki surum yedekte: $YEDEK/opt_halic_deploy)"
::SH:else
::SH:  kurtar "uyum dosyalari $HEDEF/deploy icine yazilamadi"
::SH:fi
::SH:if tanimli halic-mediamtx; then
::SH:  systemctl disable --now halic-mediamtx >/dev/null 2>&1
::SH:  systemctl reset-failed halic-mediamtx >/dev/null 2>&1
::SH:  if systemctl is-active --quiet halic-mediamtx; then uyari "halic-mediamtx hala aktif gorunuyor"; else ok "halic-mediamtx durduruldu ve acilista kapatildi"; fi
::SH:else
::SH:  bilgi "halic-mediamtx tanimli degil (atlandi)"
::SH:fi
::SH:DI_DIZIN="$UNITD/halic-yayin.service.d"
::SH:mkdir -p "$DI_DIZIN"
::SH:cat > "$DI_DIZIN/onar-rtmp.conf" <<'EOF'
::SH:[Unit]
::SH:Wants=
::SH:After=
::SH:Wants=network-online.target
::SH:After=network-online.target halic-rtmp.service
::SH:EOF
::SH:chmod 644 "$DI_DIZIN/onar-rtmp.conf"
::SH:ok "Drop-in yazildi: $DI_DIZIN/onar-rtmp.conf (Wants temizlendi, After=halic-rtmp.service)"
::SH:
::SH:# ---------------------------------------------------------------- 5
::SH:baslik "5/7 /etc/halic/halic-yayin.env"
::SH:mkdir -p "$ETC"
::SH:DURUM_URL=""
::SH:if [ -n "$(port_pid 9997)" ] && python3 -c 'import urllib.request as u; u.urlopen("http://127.0.0.1:9997/v3/paths/list", timeout=3)' 2>/dev/null; then
::SH:  DURUM_URL="http://127.0.0.1:9997/v3/paths/get/live/yayin"
::SH:  bilgi "9997 MediaMTX API yanit veriyor: VDS_KAYNAK_DURUM_URL ayarlanacak"
::SH:else
::SH:  bilgi "9997 API yok: VDS_KAYNAK_DURUM_URL bos birakilacak (kaynak denetimi kapali)"
::SH:fi
::SH:if H_TOKEN="$TOKEN" H_RENDER="$RENDER_URL" H_IP="$VDS_IP_DEGER" H_RTMP="$RTMP" H_DURUM="$DURUM_URL" python3 /tmp/halic_envyaz.py; then
::SH:  chown root:root "$ENVD" 2>/dev/null; chmod 600 "$ENVD"
::SH:  ok "$ENVD guncellendi (VDS_SYNC_TOKEN, RENDER_API_URL=$RENDER_URL, VDS_IP=$VDS_IP_DEGER, VDS_RTMP_KAYNAK; degerler maskeli)"
::SH:  grep -E '^(VDS_SYNC_TOKEN|RENDER_API_URL|VDS_IP|VDS_RTMP_KAYNAK|VDS_GLOBAL_RTMP|VDS_KAYNAK_DURUM_URL|VDS_INGEST_PORT)=' "$ENVD" | mk | girin
::SH:else
::SH:  kurtar "env dosyasi yazilamadi"
::SH:fi
::SH:systemctl daemon-reload
::SH:
::SH:# ---------------------------------------------------------------- 6
::SH:baslik "6/7 halic-yayin baslatma ve dogrulama"
::SH:PX=$(port_pid 8090)
::SH:if [ -n "$PX" ]; then
::SH:  UX=$(pid_unit "$PX")
::SH:  uyari "8090 portunu su an baska surec tutuyor (pid $PX, unit: ${UX:-yok})"
::SH:  if [ "$UX" != "halic-yayin.service" ] && [ "$UX" != "halic-medya.service" ]; then kurtar "8090 serbest degil: bilinmeyen surec tutuyor"; fi
::SH:  if [ "$UX" = "halic-medya.service" ]; then systemctl stop halic-medya >/dev/null 2>&1; bilgi "halic-medya gecici olarak durduruldu (8090 icin)"; sleep 1; fi
::SH:fi
::SH:N1935=$(ss -tn state established '( sport = :1935 )' 2>/dev/null | tail -n +2 | wc -l)
::SH:systemctl reset-failed halic-yayin >/dev/null 2>&1
::SH:systemctl enable halic-yayin >/dev/null 2>&1
::SH:systemctl restart halic-yayin
::SH:AKTIF=0
::SH:for i in $(seq 1 15); do
::SH:  if systemctl is-active --quiet halic-yayin && [ "$(pid_unit "$(port_pid 8090)")" = "halic-yayin.service" ]; then AKTIF=1; break; fi
::SH:  sleep 1
::SH:done
::SH:[ "$AKTIF" = 1 ] || kurtar "halic-yayin 15 sn icinde 8090'i dinlemeye baslamadi (servis cokuyor olabilir)"
::SH:NR1=$(systemctl show -p NRestarts halic-yayin 2>/dev/null | cut -d= -f2)
::SH:sleep 6
::SH:NR2=$(systemctl show -p NRestarts halic-yayin 2>/dev/null | cut -d= -f2)
::SH:if systemctl is-active --quiet halic-yayin && [ -n "$(port_pid 8090)" ] && [ "$NR1" = "$NR2" ]; then
::SH:  ok "halic-yayin kararli: aktif, 8090 dinleniyor, yeniden baslama yok"
::SH:else
::SH:  kurtar "halic-yayin kararsiz (yeniden basliyor veya port kapandi)"
::SH:fi
::SH:SAG=$(H_TOKEN="$TOKEN" python3 /tmp/halic_yokla.py saglik 2>&1); SKOD=$?
::SH:echo "$SAG" | mk | girin
::SH:if [ "$SKOD" = 0 ]; then
::SH:  ok "/ingest/saglik: yeni surum yanit veriyor"
::SH:  echo "$SAG" | grep -q 'saglik=dusuk' && uyari "ingest saglik 'dusuk': sorunlar satirina bakin"
::SH:else
::SH:  kurtar "/ingest/saglik beklenen yaniti vermedi"
::SH:fi
::SH:if [ "$SKIP_TEST" = 1 ]; then
::SH:  uyari "Test parcasi gonderilmedi (testsiz secenegi)"
::SH:elif [ "$N1935" != "0" ]; then
::SH:  uyari "Test parcasi atlandi: 1935 uzerinde $N1935 kurulmus baglanti var (canli yayin acik olabilir)"
::SH:elif [ "$RENDER_AKTIF" = "True" ]; then
::SH:  uyari "Test parcasi atlandi: Render yayini AKTIF gorunuyor (test yayina karismasin)"
::SH:else
::SH:  echo "  2 saniyelik test parcasi gonderiliyor (yalnizca yerel RTMP'ye, dagitim hedeflerine degil)..."
::SH:  TEST=$(H_TOKEN="$TOKEN" python3 /tmp/halic_yokla.py parca 2>&1); TKOD=$?
::SH:  echo "$TEST" | mk | girin
::SH:  if [ "$TKOD" = 0 ]; then
::SH:    ok "Test parcasi: /ingest/parca HTTP 200 (2/2 parca) ve ingest ffmpeg RTMP'ye basiyor"
::SH:  else
::SH:    kurtar "Test parcasi basarisiz: ingest HTTP 500/ffmpeg sorunu surdu (yukaridaki satirlar)"
::SH:  fi
::SH:fi
::SH:
::SH:# ---------------------------------------------------------------- 7
::SH:baslik "7/7 Son durum"
::SH:for u in halic-yayin halic-mediamtx halic-medya halic-rtmp; do
::SH:  tanimli "$u" && echo "  $u: aktif=$(systemctl is-active "$u" 2>/dev/null) acilista=$(systemctl is-enabled "$u" 2>/dev/null)"
::SH:done
::SH:ok "halic-yayin 8090'da (halic-medya kapali tutuluyor; geri donmek icin vds_teshis.bat geri-ac)"
::SH:bitir 0

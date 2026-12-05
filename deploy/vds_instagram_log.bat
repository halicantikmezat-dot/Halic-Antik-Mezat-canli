@echo off
setlocal EnableExtensions
REM ============================================================================
REM  VDS (94.102.2.52) SALT-OKUNUR Instagram RTMPS / "End of file" / trailer HATA TESHISI
REM
REM  VDS'te hicbir servisi baslatmaz, durdurmaz, hicbir dosyayi degistirmez; yalnizca okur ve
REM  ekrana yazar (VDS'te tek iz: gecici /tmp dosyalari, cikista silinir). Yayin anahtarlari,
REM  jetonlar ve parolalar maskelenir.
REM    1. Servisler: halic-rtmp, halic-yayin (yeni alici), halic-medya (eski alici), halic-mediamtx:
REM       durum, baslama/durma zamani, yeniden baslama sayisi, cikis kodu.
REM    2. Komut satirlari: her servisin ExecStart satiri, calisan surecler ve ffmpeg komutlari
REM       (hangi servise ait, ne kadar suredir calisiyor), 443/1935 baglantilari.
REM    3. halic-rtmp ayari (nginx rtmp veya MediaMTX) ve eski alicinin ffmpeg komutu
REM       (betikteki ilgili satirlar); kodlayicida keyframe/GOP ayari var mi?
REM    4. /var/log/halic-yayin/*.log icindeki Instagram RTMPS, End of file, Error writing trailer
REM       ve benzeri hatalar (hedef basina).
REM    5. Journal (son 3 gun): halic-yayin, halic-medya, halic-rtmp, halic-mediamtx hatalari,
REM       baslama/durma/cokme olaylari; nginx hata kaydi; cekirdek OOM kayitlari.
REM    6. Son kopma zamanlari (tum kaynaklar birlesik, zaman sirali) ve yerel /ingest/saglik.
REM    7. OZET ve GOZLEMLER.
REM
REM  Kullanim:  deploy\vds_instagram_log.bat           (cift tikla veya cmd'den)
REM  Secenek (cmd'den):
REM    vds_instagram_log.bat uzun     her kaynaktan daha fazla hata satiri (150; varsayilan 40)
REM  Ortam degiskenleri (istege bagli):
REM    VDS_IP (varsayilan 94.102.2.52), VDS_KULLANICI (root), VDS_SSH_PORT (22),
REM    VDS_LOG_SATIR (hata satiri sayisi), VDS_PAUSE=0 (sonunda bekleme)
REM
REM  NOT: Sifre 2 kez sorulur (kopyalama + calistirma). Canli yayin acikken de guvenle calisir.
REM  NOT: Bu dosya ASCII'dir ve Windows 10+ ile gelen ssh ve scp kullanir.
REM  NOT: "::SH:" ile baslayan satirlar VDS'te calisan betiktir; dosyanin sonunda
REM       durur ve Windows tarafindan okunmaz (exit /b sonrasi).
REM ============================================================================

if not defined VDS_IP set "VDS_IP=94.102.2.52"
if not defined VDS_KULLANICI set "VDS_KULLANICI=root"
if not defined VDS_SSH_PORT set "VDS_SSH_PORT=22"
if not defined VDS_LOG_SATIR set "VDS_LOG_SATIR=40"
set "SONUC=1"
set "BETIK=%~nx0"
set "BETIK_DIZIN=%~dp0"
for %%A in (%*) do (
  if /I "%%~A"=="uzun" set "VDS_LOG_SATIR=150"
)

echo.
echo ================================================================
echo   VDS Instagram RTMPS TESHIS ^(salt-okunur^)  -  %VDS_KULLANICI%@%VDS_IP%:%VDS_SSH_PORT%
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
scp -P %VDS_SSH_PORT% %SSH_OPT% "%BETIK%" %VDS_KULLANICI%@%VDS_IP%:/tmp/halic_instagram_log.bat
set "SCP_KOD=%ERRORLEVEL%"
popd
if not "%SCP_KOD%"=="0" (
  echo [HATA] Kopyalama basarisiz ^(scp kod %SCP_KOD%^). IP, kullanici, sifre ve 22 portunu kontrol edin.
  goto :son
)

echo.
echo [2/2] VDS'te okuma adimlari calistiriliyor ^(sifre tekrar sorulabilir^)...
echo ----------------------------------------------------------------
set "UZAK=sed -n 's/^::SH://p' /tmp/halic_instagram_log.bat | tr -d '\r' > /tmp/halic_instagram_log.sh && test -s /tmp/halic_instagram_log.sh && LOG_SATIR=%VDS_LOG_SATIR% bash /tmp/halic_instagram_log.sh"
ssh -t -p %VDS_SSH_PORT% %SSH_OPT% %VDS_KULLANICI%@%VDS_IP% "%UZAK%"
set "SONUC=%ERRORLEVEL%"
echo ----------------------------------------------------------------

echo.
if "%SONUC%"=="0" (
  echo SONUC: TESHIS TAMAMLANDI. Yukaridaki OZET, GOZLEMLER ve SON KOPMA ZAMANLARI bolumlerini paylasin.
  echo        Yayin anahtarlari maskelidir; yine de paylasmadan once goz atin.
) else (
  echo SONUC: ISLEM TAMAMLANAMADI ^(kod %SONUC%^). Yukaridaki satirlara bakin.
)

:son
echo.
if /I not "%VDS_PAUSE%"=="0" pause
exit /b %SONUC%

::SH:#!/bin/bash
::SH:# VDS tarafi betigi: deploy/vds_instagram_log.bat icinden ayiklanip calistirilir. SALT-OKUNUR.
::SH:# Servis baslatmaz/durdurmaz, dosya degistirmez. Cikis kodu: 0 = teshis tamam.
::SH:export LC_ALL=C
::SH:umask 077
::SH:SELF=$(readlink -f "$0")
::SH:LOG_SATIR="${LOG_SATIR:-40}"
::SH:case "$LOG_SATIR" in ''|*[!0-9]*) LOG_SATIR=40 ;; esac
::SH:[ "$LOG_SATIR" -gt 300 ] && LOG_SATIR=300
::SH:[ "$LOG_SATIR" -lt 10 ] && LOG_SATIR=10
::SH:
::SH:if [ "$(id -u)" != "0" ] && [ -z "$H_SUDO_DENENDI" ] && command -v sudo >/dev/null 2>&1 && sudo -n true 2>/dev/null; then
::SH:  exec sudo -n env H_SUDO_DENENDI=1 LOG_SATIR="$LOG_SATIR" bash "$SELF"
::SH:fi
::SH:KOK=0; [ "$(id -u)" = "0" ] && KOK=1
::SH:
::SH:LOGD="${H_LOGD:-/var/log/halic-yayin}"
::SH:HEDEF="${H_HEDEF:-/opt/halic}"
::SH:ENVD=/etc/halic/halic-yayin.env
::SH:BIRIMLER="halic-rtmp halic-yayin halic-medya halic-mediamtx"
::SH:JOURNAL_SURE="3 days ago"
::SH:OZET=()
::SH:GOZLEM=()
::SH:KOPMA=""
::SH:
::SH:ok()     { echo "  [OK]    $*"; OZET+=("OK     $*"); }
::SH:bilgi()  { echo "  [BILGI] $*"; }
::SH:uyari()  { echo "  [UYARI] $*"; OZET+=("UYARI  $*"); }
::SH:hata()   { echo "  [HATA]  $*"; OZET+=("HATA   $*"); }
::SH:gozlem() { GOZLEM+=("$*"); }
::SH:baslik() { echo; echo "== $* =="; }
::SH:girin()  { sed 's/^/    /'; }
::SH:tanimli() { systemctl cat "$1.service" >/dev/null 2>&1; }
::SH:pid_unit() { [ -n "$1" ] && grep -o '[^/]*\.service' "/proc/$1/cgroup" 2>/dev/null | tail -1; }
::SH:
::SH:temizle() { rm -f /tmp/halic_instagram_log.bat /tmp/halic_ilog_maske.py /tmp/halic_ilog_saglik.py "$SELF"; }
::SH:trap temizle EXIT
::SH:
::SH:# ------------------------------------------------ gizli deger maskeleme (yayin anahtari dahil)
::SH:cat > /tmp/halic_ilog_maske.py <<'PY'
::SH:import re, sys
::SH:KEY = r"[A-Za-z0-9_.\-]*(?:token|secret|pass|parol|key|anahtar|auth|credential|jeton)[A-Za-z0-9_.\-]*"
::SH:r1 = re.compile(r"(?i)(\b" + KEY + r"[\"']?\s*[=:]\s*[\"']?)([^\"'\s,;}&]+)")
::SH:r2 = re.compile(r"(?i)([?&](?:pass|password|token|key|secret|auth|s_sw|s_bl|s_psm|a|sk)=)[^&\s\"':]+")
::SH:r3 = re.compile(r"(?i)(bearer\s+)\S+")
::SH:r4 = re.compile(r"(?i)(rtmps?://[^\s\"']*?/)([A-Za-z0-9_.\-]{12,})(?=[\s\"'?&:]|$)")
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
::SH:  mk() { python3 /tmp/halic_ilog_maske.py; }
::SH:else
::SH:  mk() { sed -E 's/(([Tt][Oo][Kk][Ee][Nn]|[Ss][Ee][Cc][Rr][Ee][Tt]|[Pp][Aa][Ss][Ss]|[Kk][Ee][Yy])[A-Za-z0-9_]*[=:][ ]*)[^ ]+/\1***/g; s#(rtmps?://[^ ]*/)[A-Za-z0-9_.-]{12,}#\1***#g'; }
::SH:fi
::SH:
::SH:# hata benzeri satirlar (ffmpeg / RTMP / TLS)
::SH:KALIP='Error writing trailer|End of file|Broken pipe|Connection reset|Connection timed out|Connection refused|av_interleaved_write_frame|Immediate exit|Conversion failed|Error while|Could not write|Input/output error|Server returned|handshake|TLS|SSL|Non-monotonic|Past duration|Too many packets|Application provided invalid|Invalid data|Unable to|Failed to|failed|keyframe|GOP'
::SH:KOPMA_KALIP='Error writing trailer|End of file|Broken pipe|Connection reset|Connection timed out|Immediate exit|Main process exited|Failed with result|Scheduled restart|start-limit|Stopped |killed'
::SH:
::SH:echo "================================================================"
::SH:echo " VDS Instagram RTMPS teshis (SALT-OKUNUR)  -  $(date '+%Y-%m-%d %H:%M:%S %Z')  -  $(hostname 2>/dev/null)"
::SH:echo "================================================================"
::SH:[ "$KOK" = 1 ] || uyari "root degilim: journal ve bazi dosyalar okunamayabilir"
::SH:
::SH:# ---------------------------------------------------------------- 1
::SH:baslik "1/7 Servis durumlari ve zamanlari"
::SH:AKTIF_ALICI=""
::SH:for u in $BIRIMLER; do
::SH:  if ! tanimli "$u"; then bilgi "$u: tanimli degil"; continue; fi
::SH:  P=$(systemctl show "$u" --no-pager -p ActiveState -p SubState -p Result -p NRestarts -p ExecMainStatus -p MainPID -p ActiveEnterTimestamp -p InactiveEnterTimestamp -p ExecMainStartTimestamp -p ExecMainExitTimestamp 2>&1)
::SH:  AS=$(echo "$P" | sed -n 's/^ActiveState=//p'); SS=$(echo "$P" | sed -n 's/^SubState=//p')
::SH:  NR=$(echo "$P" | sed -n 's/^NRestarts=//p'); MS=$(echo "$P" | sed -n 's/^ExecMainStatus=//p')
::SH:  echo "  -- $u: $AS/$SS  (acilista: $(systemctl is-enabled "$u" 2>/dev/null))"
::SH:  echo "$P" | grep -E 'Timestamp|Result|NRestarts|ExecMainStatus|MainPID' | girin
::SH:  if [ "$AS" = "active" ]; then ok "$u aktif (NRestarts=${NR:-?})"; else uyari "$u durumu: $AS/$SS (son cikis kodu ${MS:-?})"; fi
::SH:  [ "$AS" = "active" ] && { [ "$u" = "halic-yayin" ] || [ "$u" = "halic-medya" ]; } && AKTIF_ALICI="$AKTIF_ALICI $u"
::SH:  case "$NR" in ''|0) ;; *) gozlem "$u $NR kez yeniden baslamis (otomatik yeniden baslama): akis her seferinde kopar." ;; esac
::SH:done
::SH:case "$AKTIF_ALICI" in
::SH:  *halic-yayin*halic-medya*|*halic-medya*halic-yayin*) uyari "IKI alici birden aktif gorunuyor:$AKTIF_ALICI (ayni 8090/1935 icin cakisma olabilir)"; gozlem "halic-yayin ve halic-medya ikisi de aktif; biri digerinin akisini bozabilir." ;;
::SH:  "") uyari "Aktif alici yok (halic-yayin ve halic-medya ikisi de aktif degil)" ;;
::SH:  *) bilgi "AKTIF ALICI:$AKTIF_ALICI" ;;
::SH:esac
::SH:
::SH:# ---------------------------------------------------------------- 2
::SH:baslik "2/7 Komut satirlari (ExecStart, calisan surecler, ffmpeg)"
::SH:for u in $BIRIMLER; do
::SH:  tanimli "$u" || continue
::SH:  echo "  -- $u ExecStart --"
::SH:  systemctl show "$u" --no-pager -p ExecStart -p WorkingDirectory -p User -p EnvironmentFiles 2>&1 | mk | cut -c1-400 | girin
::SH:  PID=$(systemctl show "$u" -p MainPID 2>/dev/null | cut -d= -f2)
::SH:  if [ -n "$PID" ] && [ "$PID" != "0" ] && [ -r "/proc/$PID/cmdline" ]; then
::SH:    echo "    calisan ana surec (pid $PID): $(tr '\0' ' ' < /proc/$PID/cmdline | mk | cut -c1-400)"
::SH:  fi
::SH:done
::SH:echo "  -- calisan ffmpeg surecleri --"
::SH:FFP=$(pgrep -x ffmpeg 2>/dev/null)
::SH:if [ -z "$FFP" ]; then
::SH:  bilgi "su an calisan ffmpeg sureci yok (Instagram'a aktif cikis yok)"
::SH:  gozlem "Teshis aninda calisan ffmpeg yok: Instagram'a cikis o an acik degil (daha once koptu veya hic baslamadi)."
::SH:else
::SH:  for p in $FFP; do
::SH:    echo "    pid $p  birim: $(pid_unit "$p")  sure: $(ps -o etime= -p "$p" 2>/dev/null | tr -d ' ')"
::SH:    echo "      $(tr '\0' ' ' < /proc/$p/cmdline 2>/dev/null | mk | cut -c1-500)"
::SH:  done
::SH:fi
::SH:echo "  -- ffmpeg agi baglantilari (443 = Instagram RTMPS, 1935 = yerel RTMP) --"
::SH:ss -tnp state established 2>/dev/null | grep -E 'ffmpeg|:1935|:443' | grep -E 'ffmpeg|:1935' | cut -c1-200 | girin
::SH:echo "  -- ilgili sistem surecleri (nginx / mediamtx / alici) --"
::SH:ps -eo pid,user,etime,args 2>/dev/null | grep -E '[n]ginx|[m]ediamtx|[v]ds_alici|[v]ds_baslat|[r]tmp' | mk | cut -c1-300 | girin
::SH:
::SH:# ---------------------------------------------------------------- 3
::SH:baslik "3/7 halic-rtmp ayari ve alicilarin ffmpeg/kodlayici komutlari"
::SH:RTMP_EX=$(systemctl show halic-rtmp -p ExecStart 2>/dev/null)
::SH:CONFLAR=$(echo "$RTMP_EX" | grep -oE '/[A-Za-z0-9_./-]+\.(conf|yml|yaml)' | sort -u)
::SH:if echo "$RTMP_EX" | grep -qi nginx; then
::SH:  bilgi "halic-rtmp: nginx-rtmp gorunuyor"
::SH:  for f in /etc/nginx/nginx.conf /usr/local/nginx/conf/nginx.conf $(grep -rlE '^[[:space:]]*rtmp[[:space:]]*\{' /etc/nginx /usr/local/nginx/conf 2>/dev/null); do
::SH:    [ -f "$f" ] && CONFLAR="$CONFLAR
::SH:$f"
::SH:  done
::SH:elif echo "$RTMP_EX" | grep -qi mediamtx; then
::SH:  bilgi "halic-rtmp: MediaMTX gorunuyor"
::SH:else
::SH:  bilgi "halic-rtmp programi ExecStart satirindan anlasilamadi (yukaridaki satira bakin)"
::SH:fi
::SH:for f in $(echo "$CONFLAR" | sort -u); do
::SH:  [ -f "$f" ] || continue
::SH:  echo "  -- $f (ilgili satirlar, maskeli) --"
::SH:  grep -nE 'rtmp[[:space:]]*\{|listen|chunk_size|application|live[[:space:]]+on|push|exec|record|drop_idle|idle_streams|play_restart|wait_key|wait_video|interleave|sync|publish|allow|deny|max_connections|timeout|rtmpAddress|readTimeout|writeTimeout|writeQueueSize|runOnPublish|runOnReady|paths|source|ping|buflen' "$f" 2>/dev/null | mk | cut -c1-220 | head -60 | girin
::SH:done
::SH:[ -z "$(echo "$CONFLAR" | tr -d '[:space:]')" ] && bilgi "halic-rtmp icin ayar dosyasi yolu bulunamadi"
::SH:
::SH:KODLAYICI_GOP_VAR=0
::SH:echo "  -- alicilarin betikleri: ffmpeg/RTMP ile ilgili satirlar --"
::SH:for u in halic-medya halic-yayin; do
::SH:  tanimli "$u" || continue
::SH:  WD=$(systemctl show "$u" -p WorkingDirectory 2>/dev/null | cut -d= -f2)
::SH:  EX=$(systemctl show "$u" -p ExecStart 2>/dev/null)
::SH:  for yol in $(echo "$EX" | grep -oE '[A-Za-z0-9_./-]+\.(py|sh)' | sort -u); do
::SH:    case "$yol" in /*) F="$yol" ;; *) F="$WD/$yol" ;; esac
::SH:    [ -f "$F" ] || continue
::SH:    echo "    [$u] $F  (degisim: $(stat -c '%y' "$F" | cut -c1-19))"
::SH:    grep -nE 'ffmpeg|libx264|-g\b|keyint|-r\b|tls_verify|-f.*flv|-bsf|-c.copy|-c:v|-c:a|-b:v|-maxrate|-bufsize|-preset|-profile|-vf|scale|rw_timeout|-re\b|rtmp' "$F" 2>/dev/null | mk | cut -c1-200 | head -45 | girin
::SH:    grep -qE 'keyint|"-g"|-g[[:space:]]' "$F" 2>/dev/null && KODLAYICI_GOP_VAR=1
::SH:  done
::SH:done
::SH:VA="$HEDEF/moduller/yayin_koprusu/vds_aktarici.py"
::SH:if [ -f "$VA" ]; then
::SH:  if grep -qE '"-g"|keyint|-force_key_frames' "$VA"; then
::SH:    ok "vds_aktarici.py kodlayicisinda keyframe/GOP ayari var"
::SH:  else
::SH:    uyari "vds_aktarici.py kodlayicisinda keyframe/GOP ayari YOK (-g/-keyint_min yok; x264 varsayilani ~250 kare)"
::SH:    gozlem "Yeni alici (vds_aktarici.py) libx264 icin -g/-keyint_min vermiyor: 30 fps'te anahtar kare araligi ~8 sn. Instagram canli yayin icin en fazla 2-4 sn bekler; -c copy ile bu deger aynen Instagram'a gider."
::SH:  fi
::SH:  grep -qE '"-vf"|scale=|"-s"' "$VA" || gozlem "Yeni alici kodlayicisinda olcekleme/dikey (9:16) donusumu yok: goruntu kamera boyutu/yonuyle gider. Instagram canli yayin dikey 9:16 bekler."
::SH:else
::SH:  bilgi "$VA yok"
::SH:fi
::SH:
::SH:# ---------------------------------------------------------------- 4
::SH:baslik "4/7 /var/log/halic-yayin/*.log hata taramasi (hedef basina)"
::SH:T_LOG=0
::SH:if ls "$LOGD"/*.log >/dev/null 2>&1; then
::SH:  for f in "$LOGD"/*.log; do
::SH:    AD=$(basename "$f")
::SH:    ICE=$(tail -n 5000 "$f" 2>/dev/null)
::SH:    TOPLAM=$(printf '%s\n' "$ICE" | grep -c .)
::SH:    HIT=$(printf '%s\n' "$ICE" | grep -aEi "$KALIP")
::SH:    N=$(printf '%s\n' "$HIT" | grep -c .)
::SH:    TR=$(printf '%s\n' "$HIT" | grep -aEic 'Error writing trailer|End of file')
::SH:    IG=$(printf '%s\n' "$ICE" | grep -aEic 'instagram|rtmps://')
::SH:    echo "  -- $AD  boyut=$(stat -c %s "$f")  son_yazim=$(stat -c %y "$f" | cut -c1-19)  satir=$TOPLAM  hata_benzeri=$N  EOF/trailer=$TR  instagram/rtmps_satiri=$IG"
::SH:    if [ "$N" -gt 0 ]; then
::SH:      printf '%s\n' "$HIT" | tail -n "$LOG_SATIR" | mk | cut -c1-300 | sed 's/^/      /'
::SH:      while IFS= read -r l; do
::SH:        KOPMA="$KOPMA
::SH:$(printf '%s | log:%s | %s' "${l:0:19}" "$AD" "${l:20:110}")"
::SH:      done < <(printf '%s\n' "$HIT" | grep -aEi "$KOPMA_KALIP" | tail -n 15)
::SH:    else
::SH:      echo "      (hata benzeri satir yok)"
::SH:    fi
::SH:    echo "      son 5 satir:"
::SH:    printf '%s\n' "$ICE" | tail -n 5 | mk | cut -c1-250 | sed 's/^/        /'
::SH:    T_LOG=$((T_LOG + TR))
::SH:  done
::SH:  if [ "$T_LOG" -gt 0 ]; then hata "hedef loglarinda toplam $T_LOG adet 'End of file / Error writing trailer' satiri"; else ok "hedef loglarinda End of file / trailer satiri yok"; fi
::SH:else
::SH:  bilgi "$LOGD icinde .log yok (yeni alici hic hedef acmamis olabilir; halic-yayin calismiyorsa beklenir)"
::SH:  gozlem "$LOGD bos/yok: hedef basina ffmpeg kaydi tutan yeni alici (halic-yayin) bu sunucuda hic hedef acmamis. Instagram hatasi eski alicidan geliyor olabilir (bolum 5)."
::SH:fi
::SH:
::SH:# ---------------------------------------------------------------- 5
::SH:baslik "5/7 Journal (son 3 gun), nginx hata kaydi ve cekirdek OOM"
::SH:T_JR=0
::SH:if command -v journalctl >/dev/null 2>&1; then
::SH:  for u in $BIRIMLER; do
::SH:    tanimli "$u" || continue
::SH:    JR=$(journalctl -u "$u" --no-pager -o short-iso --since "$JOURNAL_SURE" 2>&1)
::SH:    TOPLAM=$(printf '%s\n' "$JR" | grep -c .)
::SH:    HIT=$(printf '%s\n' "$JR" | grep -aEi "$KALIP")
::SH:    N=$(printf '%s\n' "$HIT" | grep -c .)
::SH:    TR=$(printf '%s\n' "$HIT" | grep -aEic 'Error writing trailer|End of file')
::SH:    echo "  -- $u: journal_satiri=$TOPLAM  hata_benzeri=$N  EOF/trailer=$TR"
::SH:    if [ "$N" -gt 0 ]; then
::SH:      printf '%s\n' "$HIT" | tail -n "$LOG_SATIR" | mk | cut -c1-300 | sed 's/^/      /'
::SH:    fi
::SH:    echo "      durum degisimleri (Started/Stopped/exited/Failed/restart), son 12:"
::SH:    printf '%s\n' "$JR" | grep -aE 'Started |Stopped |Stopping |Main process exited|Failed with result|Deactivated|killed|start-limit|Scheduled restart' | tail -n 12 | mk | cut -c1-200 | sed 's/^/        /'
::SH:    while IFS= read -r l; do
::SH:      T=${l:0:19}; T=${T/T/ }
::SH:      KOPMA="$KOPMA
::SH:$(printf '%s | journal:%s | %s' "$T" "$u" "${l:25:110}")"
::SH:    done < <(printf '%s\n' "$JR" | grep -aEi "$KOPMA_KALIP" | tail -n 15)
::SH:    T_JR=$((T_JR + TR))
::SH:  done
::SH:  if [ "$T_JR" -gt 0 ]; then hata "journal'da toplam $T_JR adet 'End of file / Error writing trailer' satiri"; else ok "journal'da End of file / trailer satiri yok"; fi
::SH:else
::SH:  uyari "journalctl bulunamadi"
::SH:fi
::SH:for NL in /var/log/nginx/error.log /var/log/nginx/rtmp_error.log; do
::SH:  if [ -r "$NL" ]; then
::SH:    echo "  -- $NL (son 3 gun degil, dosyanin son 2000 satiri; rtmp/publish/disconnect/error)"
::SH:    tail -n 2000 "$NL" | grep -aEi 'rtmp|publish|disconnect|drop|timeout|reset|error' | tail -n "$LOG_SATIR" | mk | cut -c1-260 | sed 's/^/      /'
::SH:  fi
::SH:done
::SH:echo "  -- cekirdek OOM / oldurulen surec kayitlari --"
::SH:OOM=$( (dmesg -T 2>/dev/null; journalctl -k --no-pager --since "$JOURNAL_SURE" 2>/dev/null) | grep -aiE 'out of memory|killed process|oom-kill|oom_reaper' | tail -n 8)
::SH:if [ -n "$OOM" ]; then
::SH:  echo "$OOM" | mk | cut -c1-250 | girin
::SH:  hata "cekirdek OOM kaydi var (ffmpeg/alici bellek yuzunden oldurulmus olabilir)"
::SH:  gozlem "Cekirdek OOM kaydi var: bellek yetmediginde ffmpeg olur ve Instagram baglantisi kesilir (End of file)."
::SH:else
::SH:  ok "OOM kaydi yok"
::SH:fi
::SH:
::SH:# ---------------------------------------------------------------- 6
::SH:baslik "6/7 SON KOPMA ZAMANLARI (tum kaynaklar, zaman sirali, son 25)"
::SH:if [ -n "$(printf '%s' "$KOPMA" | tr -d '[:space:]')" ]; then
::SH:  printf '%s\n' "$KOPMA" | grep -E '^[0-9]{4}-[0-9]{2}-[0-9]{2} ' | sort | tail -n 25 | mk | girin
::SH:  SONKOP=$(printf '%s\n' "$KOPMA" | grep -E '^[0-9]{4}-[0-9]{2}-[0-9]{2} ' | grep -aEi 'End of file|trailer' | sort | tail -1 | cut -c1-19)
::SH:  [ -n "$SONKOP" ] && { bilgi "en son 'End of file/trailer' kopmasi: $SONKOP (VDS saati: $(date '+%Y-%m-%d %H:%M:%S'))"; OZET+=("BILGI  en son EOF/trailer kopmasi: $SONKOP"); }
::SH:else
::SH:  bilgi "kopma/EOF/trailer olayi kaydi bulunamadi"
::SH:fi
::SH:cat > /tmp/halic_ilog_saglik.py <<'PY'
::SH:import json, os, sys, urllib.request, urllib.error
::SH:ust = {"X-Vds-Token": os.environ.get("H_TOKEN", "")} if os.environ.get("H_TOKEN") else {}
::SH:try:
::SH:    y = urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8090/ingest/saglik", headers=ust), timeout=5)
::SH:    kod, ham = y.status, y.read(20000).decode("utf-8", "replace")
::SH:except urllib.error.HTTPError as e:
::SH:    kod, ham = e.code, e.read(2000).decode("utf-8", "replace")
::SH:except Exception as e:
::SH:    print("ULASILAMADI: %s: %s" % (type(e).__name__, e)); sys.exit(3)
::SH:print("HTTP %s" % kod)
::SH:try:
::SH:    v = json.loads(ham)
::SH:    for k in ("saglik", "sorunlar", "rtmp_acik", "kaynak_canli", "ingest_ffmpeg", "ingest_mime", "ingest_son_hata", "ingest_yas_sn", "dagitim"):
::SH:        if k in v:
::SH:            print("%s=%s" % (k, json.dumps(v[k], ensure_ascii=False)[:300]))
::SH:except Exception:
::SH:    print(ham[:300])
::SH:PY
::SH:echo "  -- yerel /ingest/saglik (8090) --"
::SH:if command -v python3 >/dev/null 2>&1; then
::SH:  TOK=""
::SH:  [ -r "$ENVD" ] && TOK=$(sed -n 's/^VDS_SYNC_TOKEN=//p' "$ENVD" | head -1 | tr -d '"' | tr -d "'" | tr -d '\r')
::SH:  H_TOKEN="$TOK" python3 /tmp/halic_ilog_saglik.py 2>&1 | mk | cut -c1-350 | girin
::SH:fi
::SH:
::SH:# ---------------------------------------------------------------- 7
::SH:baslik "7/7 Sonuc"
::SH:echo
::SH:echo "=================== OZET ==================="
::SH:for s in "${OZET[@]}"; do echo " $s"; done
::SH:echo " ----------------------------------------"
::SH:echo " GOZLEMLER:"
::SH:if [ "$((T_LOG + T_JR))" -gt 0 ]; then
::SH:  echo "  * 'End of file / Error writing trailer' toplam $((T_LOG + T_JR)) kez kayitli (hedef loglari: $T_LOG, journal: $T_JR): Instagram (uzak uc) baglantiyi kapatiyor; ffmpeg yazamayinca 'Error writing trailer ... End of file' verir."
::SH:fi
::SH:if [ "${#GOZLEM[@]}" -gt 0 ]; then
::SH:  for s in "${GOZLEM[@]}"; do echo "  * $s"; done
::SH:fi
::SH:if [ "$((T_LOG + T_JR))" -eq 0 ] && [ "${#GOZLEM[@]}" -eq 0 ]; then
::SH:  echo "  * Otomatik tespit yok. Bolum 2-5'teki komut satirlarini ve hata satirlarini paylasin."
::SH:fi
::SH:echo " Not: Hata satirlarinin zamanini 'SON KOPMA ZAMANLARI' ile Instagram'da 'Canli videon kesintiye ugradi' uyarisinin gorundugu saati karsilastirin."
::SH:echo "============================================"
::SH:echo " Bu betik hicbir seyi degistirmedi (yalnizca okudu)."
::SH:exit 0

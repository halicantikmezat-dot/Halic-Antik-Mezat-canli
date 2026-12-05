@echo off
setlocal EnableExtensions
REM ============================================================================
REM  "diger" odasi icin PC Instagram yorum hatti: Chrome 9224 (instagram_profile) + sosyal_isci.py
REM
REM  Ne yapar:
REM    1. Python, requests, selenium, Chrome ve sosyal_isci.py varligini kontrol eder.
REM    2. Eksik degiskenleri EKRANDA SORAR (dosyaya yazmaz, diske kaydetmez, yalniz bu pencerede gecerli):
REM         HAVUZ_API_URL     Render sitenizin adresi (ornek https://alanadiniz.com, sonunda / olmadan)
REM         WEBHOOK_SECRET    Render - Environment - WEBHOOK_SECRET satirinin degeri (yazarken gizli)
REM         ENTEGRASYON_TOKEN Render'da ENTEGRASYON_TOKEN satiri varsa degeri, yoksa Enter ile gecin
REM         Hedef             "diger" odasinin Instagram canli yayin linki veya hesap adi
REM       (Ortamda zaten tanimli olan degiskenler tekrar sorulmaz.)
REM    3. Render'a ulasir, anahtari zararsiz bos bir istekle sinar (yorum EKLENMEZ) ve
REM       Render'da aktif odayi gosterir; aktif oda "diger" degilse onay ister.
REM    4. python sosyal_isci.py --platform instagram ... komutunu baslatir. 9224'te Chrome yoksa
REM       isci instagram_profile ile kendisi acar, aciksa ona baglanir.
REM    5. Durumu (baglaniyor, bagli, hata, oturum gerekli) ve son yorum zamanini ekrana yazar.
REM
REM  Kullanim:
REM    deploy\pc\diger_instagram_isci.bat        hatti baslatir (Ctrl+C ile durur)
REM    deploy\pc\diger_instagram_isci.bat dur    calisan iscinin durmasini ister
REM
REM  Notlar:
REM    - sosyal_isci.py ve diger projedeki hicbir dosya degismez; yorumlar Render'in
REM      mevcut meta-webhook kapisina birakilir, oda secimini sunucu yapar.
REM    - Ilk calistirmada acilan Chrome'da Instagram'a giris gerekebilir.
REM    - instagram_profile baska bir Chrome penceresinde aciksa once o pencereyi kapatin.
REM    - Selenium surucuyu otomatik indirir, internet gerekir.
REM    - Durum dosyalari: %LOCALAPPDATA%\halic_isci\diger_instagram
REM    - ISCI_PAUSE=0 ayari sonunda beklemeyi kapatir.
REM  NOT: Bu dosya ASCII'dir. "::PS:" ile baslayan satirlar PowerShell betigidir; dosyanin
REM       sonunda durur ve exit /b sonrasi Windows tarafindan okunmaz.
REM ============================================================================

set "SONUC=1"
set "ISCI_BAT=%~f0"
set "ISCI_KOK=%~dp0..\.."
set "ISCI_MOD=calis"
if /I "%~1"=="dur" set "ISCI_MOD=dur"

where powershell >nul 2>&1
if errorlevel 1 (
  echo [HATA] PowerShell bulunamadi.
  goto :son
)

set "PS_KOMUT=& ([scriptblock]::Create((Get-Content -LiteralPath $env:ISCI_BAT | Where-Object { $_ -like '::PS:*' } | ForEach-Object { $_.Substring(5) } | Out-String))) -Mod $env:ISCI_MOD -Kok $env:ISCI_KOK"
powershell -NoProfile -ExecutionPolicy Bypass -Command "%PS_KOMUT%"
set "SONUC=%ERRORLEVEL%"

:son
echo.
if /I not "%ISCI_PAUSE%"=="0" pause
exit /b %SONUC%

::PS:param([string]$Mod = "calis", [string]$Kok = "")
::PS:$ErrorActionPreference = "Continue"
::PS:try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch {}
::PS:
::PS:function Yaz($metin, $renk = "Gray") { Write-Host $metin -ForegroundColor $renk }
::PS:function Hata($metin) { Write-Host ("[HATA]  " + $metin) -ForegroundColor Red }
::PS:function Tamam($metin) { Write-Host ("[OK]    " + $metin) -ForegroundColor Green }
::PS:function Uyari($metin) { Write-Host ("[UYARI] " + $metin) -ForegroundColor Yellow }
::PS:function Temizle($m) { return ([string]$m).Trim().Trim('"').Trim("'").Trim() }
::PS:function GizliSor($etiket) {
::PS:    $s = Read-Host -Prompt $etiket -AsSecureString
::PS:    $b = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($s)
::PS:    try { return (Temizle ([Runtime.InteropServices.Marshal]::PtrToStringAuto($b))) }
::PS:    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($b) }
::PS:}
::PS:function PortAcik($port) {
::PS:    $c = New-Object Net.Sockets.TcpClient
::PS:    try {
::PS:        $iar = $c.BeginConnect("127.0.0.1", $port, $null, $null)
::PS:        if ($iar.AsyncWaitHandle.WaitOne(500) -and $c.Connected) { return $true }
::PS:        return $false
::PS:    } catch { return $false } finally { $c.Close() }
::PS:}
::PS:function Istek($yontem, $adres, $baslik, $govde) {
::PS:    try {
::PS:        $a = @{ UseBasicParsing = $true; Uri = $adres; Method = $yontem; TimeoutSec = 25; ErrorAction = "Stop" }
::PS:        if ($baslik) { $a.Headers = $baslik }
::PS:        if ($govde) { $a.Body = $govde; $a.ContentType = "application/json" }
::PS:        $r = Invoke-WebRequest @a
::PS:        return @{ Kod = [int]$r.StatusCode; Icerik = [string]$r.Content; Hata = "" }
::PS:    } catch {
::PS:        $k = 0
::PS:        if ($_.Exception.Response) { try { $k = [int]$_.Exception.Response.StatusCode } catch {} }
::PS:        return @{ Kod = $k; Icerik = ""; Hata = $_.Exception.Message }
::PS:    }
::PS:}
::PS:
::PS:# ------------------------------------------------ yollar
::PS:try { $Kok = (Resolve-Path -LiteralPath $Kok -ErrorAction Stop).Path } catch { Hata "Proje klasoru bulunamadi: $Kok"; exit 1 }
::PS:$Isci = Join-Path $Kok "sosyal_isci.py"
::PS:$Dizin = Join-Path $env:LOCALAPPDATA "halic_isci\diger_instagram"
::PS:$Durum = Join-Path $Dizin "durum.json"
::PS:$Dur = Join-Path $Dizin "dur.flag"
::PS:New-Item -ItemType Directory -Force -Path $Dizin | Out-Null
::PS:
::PS:Yaz ""
::PS:Yaz "================================================================" "Cyan"
::PS:Yaz "  DIGER ODASI: PC INSTAGRAM YORUM HATTI (Chrome 9224 + sosyal_isci.py)" "Cyan"
::PS:Yaz "================================================================" "Cyan"
::PS:
::PS:if ($Mod -eq "dur") {
::PS:    Set-Content -LiteralPath $Dur -Value "dur" -Encoding ASCII
::PS:    Tamam "Durdurma istegi birakildi: $Dur (isci birkac saniye icinde kapanir)"
::PS:    exit 0
::PS:}
::PS:
::PS:# ------------------------------------------------ 1. on kontrol
::PS:Yaz ""
::PS:Yaz "== 1/4 On kontrol ==" "White"
::PS:if (-not (Test-Path -LiteralPath $Isci)) { Hata "sosyal_isci.py bulunamadi: $Isci"; exit 1 }
::PS:Tamam "sosyal_isci.py bulundu"
::PS:$py = $null; $pyArg = @()
::PS:foreach ($ad in @("python", "py")) {
::PS:    $c = Get-Command $ad -ErrorAction SilentlyContinue
::PS:    if ($c) { $py = $c.Source; if ($ad -eq "py") { $pyArg = @("-3") }; break }
::PS:}
::PS:if (-not $py) { Hata "Python bulunamadi (python.org'dan kurun ve 'Add to PATH' secin)."; exit 1 }
::PS:& $py @pyArg -c "import requests, selenium" 2>$null
::PS:if ($LASTEXITCODE -ne 0) {
::PS:    Hata "requests veya selenium kurulu degil. Su komutu bir kez calistirin:  python -m pip install requests selenium"
::PS:    exit 1
::PS:}
::PS:Tamam "Python hazir, requests ve selenium var"
::PS:$chrome = ""
::PS:foreach ($y in @($env:CHROME_PATH, "C:\Program Files\Google\Chrome\Application\chrome.exe", "C:\Program Files (x86)\Google\Chrome\Application\chrome.exe")) {
::PS:    if ($y -and (Test-Path -LiteralPath $y)) { $chrome = $y; break }
::PS:}
::PS:if ($chrome) { Tamam "Chrome bulundu" } else { Uyari "Chrome standart yollarda yok; isci kendisi arayacak, bulamazsa CHROME_PATH ortam degiskenini ayarlayin." }
::PS:if (PortAcik 9224) { Tamam "9224 zaten acik: isci mevcut Chrome'a baglanacak" } else { Yaz "  [BILGI] 9224 kapali: isci instagram_profile ile Chrome'u kendisi acacak" "Gray" }
::PS:
::PS:# ------------------------------------------------ 2. degiskenler (ekranda sorulur)
::PS:Yaz ""
::PS:Yaz "== 2/4 Degiskenler (dosyaya yazilmaz, yalniz bu pencerede gecerli) ==" "White"
::PS:$url = Temizle $env:HAVUZ_API_URL
::PS:if ($url) { Yaz "  HAVUZ_API_URL ortamdan alindi" } else {
::PS:    for ($i = 0; $i -lt 3 -and -not $url; $i++) { $url = Temizle (Read-Host "HAVUZ_API_URL  (Render adresi, ornek https://alanadiniz.com)") }
::PS:}
::PS:$url = $url.TrimEnd("/")
::PS:if ($url -notmatch '^https?://[^\s/]+') { Hata "HAVUZ_API_URL gecersiz (http:// veya https:// ile baslamali)."; exit 1 }
::PS:$sir = Temizle $env:WEBHOOK_SECRET
::PS:if ($sir) { Yaz "  WEBHOOK_SECRET ortamdan alindi (gosterilmez)" } else {
::PS:    for ($i = 0; $i -lt 3 -and -not $sir; $i++) { $sir = GizliSor "WEBHOOK_SECRET  (Render - Environment, yazarken gorunmez)" }
::PS:}
::PS:if (-not $sir) { Hata "WEBHOOK_SECRET girilmedi."; exit 1 }
::PS:$tok = Temizle $env:ENTEGRASYON_TOKEN
::PS:if ($tok) { Yaz "  ENTEGRASYON_TOKEN ortamdan alindi (gosterilmez)" } else {
::PS:    $tok = GizliSor "ENTEGRASYON_TOKEN  (yoksa Enter'a basin)"
::PS:}
::PS:$hedef = ""
::PS:for ($i = 0; $i -lt 3 -and -not $hedef; $i++) { $hedef = Temizle (Read-Host "Hedef  ('diger' odasinin Instagram canli yayin linki veya hesap adi)") }
::PS:if (-not $hedef) { Hata "Hedef girilmedi."; exit 1 }
::PS:$env:HAVUZ_API_URL = $url
::PS:$env:WEBHOOK_SECRET = $sir
::PS:if ($tok) { $env:ENTEGRASYON_TOKEN = $tok } else { Remove-Item Env:ENTEGRASYON_TOKEN -ErrorAction SilentlyContinue }
::PS:Tamam "Degiskenler hazir (HAVUZ_API_URL=$url, WEBHOOK_SECRET girildi, ENTEGRASYON_TOKEN $(if ($tok) { 'girildi' } else { 'bos' }))"
::PS:
::PS:# ------------------------------------------------ 3. Render kontrolu
::PS:Yaz ""
::PS:Yaz "== 3/4 Render kontrolu (yorum eklenmez) ==" "White"
::PS:$r = Istek "GET" ($url + "/api/canli-yayin/durum") $null $null
::PS:if ($r.Kod -ne 200) { Hata ("Render'a ulasilamadi (HTTP " + $r.Kod + ") " + $r.Hata); exit 1 }
::PS:Tamam "Render erisimi tamam (HTTP 200)"
::PS:$oda = ""
::PS:try { $oda = ([string]((($r.Icerik | ConvertFrom-Json).aktif_dukkan))).Trim().ToLower() } catch {}
::PS:$baslik = @{ "X-Webhook-Secret" = $sir }
::PS:if ($tok) { $baslik["X-Entegrasyon-Token"] = $tok }
::PS:$t = Istek "POST" ($url + "/api/canli-havuz/meta-webhook") $baslik "{}"
::PS:if ($t.Kod -eq 401 -or $t.Kod -eq 403) {
::PS:    Hata "Anahtar Render tarafindan REDDEDILDI (HTTP $($t.Kod)). WEBHOOK_SECRET (veya ENTEGRASYON_TOKEN) Render Environment ile ayni olmali."
::PS:    exit 1
::PS:} elseif ($t.Kod -eq 0) {
::PS:    Hata ("Anahtar denemesi baglanti hatasi verdi: " + $t.Hata); exit 1
::PS:} else {
::PS:    Tamam "Anahtar reddedilmedi (deneme yaniti HTTP $($t.Kod))"
::PS:}
::PS:if (-not $oda) {
::PS:    Uyari "Render'da su an aktif canli oda yok; yorumlar yayin acilinca akisa duser."
::PS:} elseif ($oda -eq "diger") {
::PS:    Tamam "Render aktif oda: diger"
::PS:} else {
::PS:    Uyari "Render'da su an aktif oda 'diger' DEGIL: '$oda'. Instagram yorumlari o odanin akisina dusebilir."
::PS:    $cevap = Read-Host "Yine de baslatilsin mi? (e/H)"
::PS:    if ($cevap -notmatch '^(e|E|evet|EVET|y|Y)$') { Yaz "Iptal edildi."; exit 0 }
::PS:}
::PS:
::PS:# ------------------------------------------------ 4. hatti baslat
::PS:Yaz ""
::PS:Yaz "== 4/4 Hat baslatiliyor (durdurmak icin Ctrl+C veya baska pencerede: diger_instagram_isci.bat dur) ==" "White"
::PS:Remove-Item -LiteralPath $Dur -ErrorAction SilentlyContinue
::PS:Remove-Item -LiteralPath $Durum -ErrorAction SilentlyContinue
::PS:Set-Location -LiteralPath $Kok
::PS:$q = { param($x) '"' + ($x -replace '"', '') + '"' }
::PS:$argListe = @("-u", (& $q $Isci), "--platform", "instagram", "--hedef", (& $q $hedef), "--durum", (& $q $Durum), "--dur", (& $q $Dur))
::PS:if ($pyArg.Count -gt 0) { $argListe = $pyArg + $argListe }
::PS:$p = Start-Process -FilePath $py -ArgumentList $argListe -NoNewWindow -PassThru
::PS:$null = $p.Handle
::PS:$son = ""
::PS:try {
::PS:    while (-not $p.HasExited) {
::PS:        Start-Sleep -Seconds 3
::PS:        if (-not (Test-Path -LiteralPath $Durum)) { continue }
::PS:        try { $j = Get-Content -Raw -LiteralPath $Durum | ConvertFrom-Json } catch { continue }
::PS:        $satir = "{0} | {1} | son yorum: {2}" -f $j.durum, $j.mesaj, $(if ($j.son_yorum) { $j.son_yorum } else { "-" })
::PS:        if ($satir -ne $son) {
::PS:            $renk = "Gray"
::PS:            if ($j.durum -eq "bagli") { $renk = "Green" } elseif ($j.durum -eq "hata") { $renk = "Yellow" }
::PS:            Yaz ("  [" + (Get-Date -Format "HH:mm:ss") + "] " + $satir) $renk
::PS:            if ($j.durum -eq "hata" -and ([string]$j.mesaj) -like "*oturum*") {
::PS:                Yaz "          -> Acilan Chrome penceresinde Instagram'a giris yapin; hat kendiliginden devam eder." "Yellow"
::PS:            }
::PS:            $son = $satir
::PS:        }
::PS:    }
::PS:    Yaz ("Isci kapandi (cikis kodu " + $p.ExitCode + "). Son durum dosyasi: " + $Durum) "Gray"
::PS:} finally {
::PS:    if (-not $p.HasExited) {
::PS:        Set-Content -LiteralPath $Dur -Value "dur" -Encoding ASCII
::PS:        if (-not $p.WaitForExit(8000)) { try { $p.Kill() } catch {} }
::PS:        Yaz "Isci durduruldu." "Gray"
::PS:    }
::PS:}
::PS:exit 0

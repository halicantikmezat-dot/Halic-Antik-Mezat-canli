"""Tek platform işçisi. Her süreç bir platformdur; başka platformun portuna bağlanmaz.

Yorumlar bu süreçte veritabanına yazılmaz. Mevcut havuz kapısına HTTP ile bırakılır.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from collections import deque

KOK = os.path.dirname(os.path.abspath(__file__))
FLASK_PORT = int(os.environ.get("PORT") or os.environ.get("FLASK_PORT") or 5000)
BOT_PORT = int(os.environ.get("BOT_PORT") or 5005)

TARAYICI = {
    "facebook": {"port": 9223, "profil": "fb_profile"},
    "instagram": {"port": 9224, "profil": "instagram_profile"},
}

_DURUM_YOL = ""
_DUR_YOL = ""
_KILIT = threading.Lock()
_KALICI = threading.Event()
_SON = {"durum": "baglaniyor", "mesaj": "", "son_yorum": "", "isci_pid": os.getpid()}
CHROME_YOK_METIN = "Sunucuda Chrome yok (Yerel PC veya VDS köprüsü gerekir)"


class ChromeYok(RuntimeError):
    """Bu sunucuda Chrome veya Chromium yok. Gözetçi yeniden başlatmasın."""


def _simdi():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _durum_dok():
    if not _DURUM_YOL:
        return
    with _KILIT:
        if _KALICI.is_set() and not _SON.get("kalici"):
            return
        paket = dict(_SON)
    gecici = _DURUM_YOL + ".tmp"
    try:
        os.makedirs(os.path.dirname(_DURUM_YOL), exist_ok=True)
        with _KILIT:
            if _KALICI.is_set() and not _SON.get("kalici"):
                return
            paket = dict(_SON)
        with open(gecici, "w", encoding="utf-8") as dosya:
            json.dump(paket, dosya, ensure_ascii=False)
        os.replace(gecici, _DURUM_YOL)
    except Exception:
        pass


def durum_yaz(durum, mesaj="", **ek):
    with _KILIT:
        _SON["durum"] = durum
        _SON["mesaj"] = str(mesaj or "")[:240]
        _SON["nabiz"] = time.time()
        _SON["isci_pid"] = os.getpid()
        _SON.update(ek)
        if ek.get("kalici"):
            _KALICI.set()
    _durum_dok()


def dur_istendi():
    return bool(_DUR_YOL and os.path.exists(_DUR_YOL))


def _bekle(saniye):
    son = time.time() + float(saniye)
    while time.time() < son:
        if dur_istendi():
            return True
        time.sleep(0.2)
    return dur_istendi()


def _kalp():
    while not dur_istendi():
        aktif_dukkani_yenile()
        with _KILIT:
            if _SON.get("kalici"):
                return
            _SON["nabiz"] = time.time()
            _SON["isci_pid"] = os.getpid()
        _durum_dok()
        time.sleep(2)


def havuz_api_url():
    """Tanımlıysa yorum ve pey bu köke gider. Yoksa yerel kapı kalır."""
    adres = (os.environ.get("HAVUZ_API_URL") or "").strip().rstrip("/")
    if adres.startswith("http://") or adres.startswith("https://"):
        return adres
    return ""


def _havuz_koku():
    return havuz_api_url() or ("http://127.0.0.1:%s" % FLASK_PORT)


_POST_BEKLE = 20.0
_POST_SEMAFOR = threading.BoundedSemaphore(64)
_AKTIF_DUKKAN_ARALIK = 10.0
_AKTIF_DUKKAN_SON = 0.0
_AKTIF_DUKKAN = ""
_DUKKAN_KOD = re.compile(r"^[a-z]{3,20}$")


def _hafif_paketler():
    """İşçi sürecinde ağır `__init__` zincirini (Flask uygulaması, DB) yüklemeden alt modülleri açar.

    `moduller.*` paketlerinin `__init__` dosyaları tüm çekirdeği içe aktarır. İşçi yalnızca
    saf yardımcıları (tekil_pey, meta_ve_dinleyici, instagram_bridge) kullanır; bu yüzden üst
    paketler yalnızca bu süreçte boş yer tutucu olarak tanıtılır. Gerçek paket yüklüyse dokunulmaz.
    """
    import types

    for ad, parcalar in (
        ("moduller", ("moduller",)),
        ("moduller.sosyal_havuz", ("moduller", "sosyal_havuz")),
        ("moduller.sosyal_uyelik_kilidi", ("moduller", "sosyal_uyelik_kilidi")),
    ):
        if ad in sys.modules:
            continue
        yol = os.path.join(KOK, *parcalar)
        if not os.path.isdir(yol):
            continue
        paket = types.ModuleType(ad)
        paket.__path__ = [yol]
        sys.modules[ad] = paket


def aktif_dukkani_yenile():
    """Yorum yolunu bekletmez. Nabız, canlı odanın kodunu bellekte tutar."""
    global _AKTIF_DUKKAN, _AKTIF_DUKKAN_SON
    # Oda kodu yalnızca yerel bot kapısı için kullanılır; uzak havuzda sorguya gerek yok.
    if havuz_api_url():
        return
    simdi = time.time()
    if simdi - _AKTIF_DUKKAN_SON < _AKTIF_DUKKAN_ARALIK:
        return
    _AKTIF_DUKKAN_SON = simdi
    try:
        import requests

        yanit = requests.get(_havuz_koku() + "/api/canli-yayin/durum", timeout=0.4)
        if int(getattr(yanit, "status_code", 0) or 0) != 200:
            return
        veri = yanit.json()
    except Exception:
        return
    if not isinstance(veri, dict):
        return
    kod = str(veri.get("aktif_dukkan") or "").strip().lower()
    if kod and not _DUKKAN_KOD.fullmatch(kod):
        return
    with _KILIT:
        _AKTIF_DUKKAN = kod


def aktif_dukkan():
    with _KILIT:
        return _AKTIF_DUKKAN


def _post(url, payload):
    baslik = {}
    token = (os.environ.get("ENTEGRASYON_TOKEN") or "").strip()
    if token:
        baslik["X-Entegrasyon-Token"] = token
    sir = (os.environ.get("WEBHOOK_SECRET") or "").strip()
    if sir:
        baslik["X-Webhook-Secret"] = sir
    if not _POST_SEMAFOR.acquire(blocking=False):
        print("[ISCI] POST kuyrugu dolu, atlandi: %s" % url, flush=True)
        return

    def _gonder():
        try:
            import requests

            for deneme in (1, 2):
                try:
                    yanit = requests.post(url, json=payload, headers=baslik or None, timeout=_POST_BEKLE)
                except (requests.Timeout, requests.ConnectionError) as hata:
                    if deneme == 1:
                        print("[ISCI] POST yeniden denenecek (%s): %s" % (url, str(hata)[:140]), flush=True)
                        time.sleep(1.0)
                        continue
                    print("[ISCI] POST basarisiz (%s): %s" % (url, str(hata)[:140]), flush=True)
                    return
                kod = int(getattr(yanit, "status_code", 0) or 0)
                if kod in (502, 503, 504) and deneme == 1:
                    print("[ISCI] POST %s, yeniden denenecek (%s)" % (kod, url), flush=True)
                    time.sleep(1.0)
                    continue
                if kod >= 400:
                    print("[ISCI] POST hata %s (%s)" % (kod, url), flush=True)
                return
        except Exception as hata:
            print("[ISCI] POST hatasi (%s): %s" % (url, str(hata)[:140]), flush=True)
        finally:
            _POST_SEMAFOR.release()

    threading.Thread(target=_gonder, daemon=True).start()


def _tiktok_adlari(user):
    """Önce değişmeyen kullanıcı adı, yoksa görünen ad."""
    unique = ""
    gorunen = ""
    if user is not None:
        unique = str(
            getattr(user, "unique_id", None) or getattr(user, "uniqueId", None) or ""
        ).strip()
        gorunen = str(
            getattr(user, "nickname", None) or getattr(user, "nickName", None) or ""
        ).strip()
    birincil = unique or gorunen or "TikTok"
    return birincil, gorunen if gorunen and gorunen != birincil else ""


def yorum_birak(platform, kullanici, metin, yedek_ad=""):
    """Yorumu havuz kapısına bırakır. HAVUZ_API_URL varsa uzak sunucuya POST atar."""
    from moduller.sosyal_uyelik_kilidi.tekil_pey import yalin_alim_mi

    metin = str(metin or "").strip()
    kullanici = str(kullanici or "İzleyici").strip()[:80] or "İzleyici"
    yedek = str(yedek_ad or "").strip()[:80]
    if len(metin) < 2:
        return
    kok = _havuz_koku()
    ek = {"gorunen_ad": yedek} if yedek else {}
    if yalin_alim_mi(metin):
        govde = {"platform": platform, "username": kullanici}
        govde.update(ek)
        _post(kok + "/api/hemen-al-tetikle", govde)
        durum_yaz(_SON.get("durum") or "bagli", _SON.get("mesaj") or "", son_yorum=_simdi())
        return
    anahtar = str(platform or "").strip().lower()
    if anahtar in ("facebook", "instagram"):
        govde = {"platform": anahtar, "kullanici": kullanici, "mesaj": metin[:500]}
        govde.update(ek)
        _post(kok + "/api/canli-havuz/meta-webhook", govde)
    else:
        govde = {"platform": anahtar, "kullanici": kullanici, "mesaj": metin[:500]}
        govde.update(ek)
        _post(kok + "/api/canli-yayin/webhook-yorum", govde)
    if not havuz_api_url():
        bot_govde = {
            "platform": platform,
            "user": kullanici,
            "comment": metin[:500],
            "tekil_on_ek": "spiker",
        }
        kod = aktif_dukkan()
        if kod:
            bot_govde["dukkan"] = kod
        bot_govde.update(ek)
        _post("http://127.0.0.1:%s/canli_yorum" % BOT_PORT, bot_govde)
    durum_yaz(_SON.get("durum") or "bagli", _SON.get("mesaj") or "", son_yorum=_simdi())


def _taze_mi(hafiza, kume, kimlik):
    if kimlik in kume:
        return False
    if len(hafiza) >= 2500:
        kume.discard(hafiza.popleft())
    hafiza.append(kimlik)
    kume.add(kimlik)
    return True


def _chrome_yolu():
    adaylar = [
        os.environ.get("CHROME_PATH") or "",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        "/usr/bin/google-chrome",
        "/usr/bin/google-chrome-stable",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
        "/snap/bin/chromium",
    ]
    for yol in adaylar:
        if yol and os.path.isfile(yol):
            return yol
    for ad in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome"):
        yer = shutil.which(ad)
        if yer:
            return yer
    return ""


def _port_acik(port):
    import socket

    bag = socket.socket()
    bag.settimeout(0.4)
    try:
        bag.connect(("127.0.0.1", int(port)))
        return True
    except OSError:
        return False
    finally:
        bag.close()


def _adres(platform, hedef):
    metin = str(hedef or "").strip()
    if metin.lower().startswith("http://") or metin.lower().startswith("https://"):
        return metin
    temiz = metin.lstrip("@").strip("/")
    if platform == "facebook":
        return "https://www.facebook.com/" + temiz
    if platform == "instagram":
        return "https://www.instagram.com/" + temiz + "/"
    return metin


def _oturum_yok(driver, platform):
    try:
        adres = str(driver.current_url or "").lower()
    except Exception:
        return False
    if platform == "instagram":
        return "accounts/login" in adres or "/accounts/login" in adres
    if platform == "facebook":
        return "/login" in adres or "checkpoint" in adres
    return False


def chrome_hazirla(platform, hedef):
    """Yalnızca bu platformun profilini ve debug kapısını açar. Sekme gezmez."""
    ayar = TARAYICI[platform]
    port = int(ayar["port"])
    if port == 9222:
        raise RuntimeError("Ortak 9222 kapısı kullanılmaz.")
    profil = os.path.join(KOK, ayar["profil"])
    os.makedirs(profil, exist_ok=True)
    adres = _adres(platform, hedef)
    bizim = False
    chrome_pid = 0
    if not _port_acik(port):
        yol = _chrome_yolu()
        if not yol:
            raise ChromeYok(CHROME_YOK_METIN)
        gunluk = open(
            os.path.join(os.path.dirname(_DURUM_YOL), platform + "-chrome.log"),
            "ab",
        )
        surec = subprocess.Popen(
            [
                yol,
                "--remote-debugging-port=%s" % port,
                "--remote-debugging-address=127.0.0.1",
                "--user-data-dir=%s" % profil,
                "--remote-allow-origins=*",
                "--no-first-run",
                "--no-default-browser-check",
                "--new-window",
                adres,
            ],
            stdout=gunluk,
            stderr=subprocess.STDOUT,
        )
        bizim = True
        chrome_pid = int(surec.pid or 0)
        durum_yaz("baglaniyor", "Chrome açılıyor", chrome_pid=chrome_pid, chrome_bizim=True, port=port)
        acildi = False
        for _ in range(40):
            if dur_istendi():
                return None
            if _port_acik(port):
                acildi = True
                break
            if surec.poll() is not None:
                break
            time.sleep(0.5)
        if not acildi:
            raise RuntimeError(
                "Chrome açılmadı. %s başka bir penceredeyse o profili kullanan Chrome'u kapatın."
                % ayar["profil"]
            )
    else:
        durum_yaz("baglaniyor", "Mevcut pencereye bağlanılıyor", port=port, chrome_bizim=False)

    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options

    secenek = Options()
    secenek.add_experimental_option("debuggerAddress", "127.0.0.1:%s" % port)
    driver = webdriver.Chrome(options=secenek)
    try:
        driver.set_page_load_timeout(45)
    except Exception:
        pass
    try:
        driver.get(adres)
    except Exception as hata:
        durum_yaz("baglaniyor", "Sayfa yenileniyor: " + str(hata)[:120], chrome_pid=chrome_pid, chrome_bizim=bizim, port=port)
    durum_yaz(
        "baglaniyor",
        "Sayfa açıldı",
        chrome_pid=chrome_pid,
        chrome_bizim=bizim,
        port=port,
    )
    return driver


def _facebook_yorumlari(driver):
    from selenium.webdriver.common.by import By

    gecersiz = {
        "yanıtla", "gizle", "sabitle", "beğen", "paylaş", "yorumlar", "yorum yaz...",
        "özellik kontrol listesi", "en alakalı", "tüm yorumlar", "top comments",
        "canlı videoyu öne çıkar", "videodan bir klip oluştur", "soru", "şıklar",
        "canlı", "istatistikler", "paneli gör", "canlı gösterge paneli",
        "hedefleri hedefler", "etkileşimi artırmak", "görüldü", "kurallar",
    }
    satirlar = driver.find_elements(By.XPATH, "//div[@role='article'] | //div[@role='feed']//div")
    if not satirlar:
        satirlar = driver.find_elements(
            By.XPATH,
            "//div[contains(@aria-label, 'Yorumlar') or contains(@aria-label, 'Comments')]//div[@dir='auto']",
        )
    bulunan = []
    for satir in satirlar:
        metin = (satir.text or "").strip()
        if not metin or len(metin) < 2:
            continue
        parcalar = [
            p.strip()
            for p in metin.split("\n")
            if p.strip()
            and p.strip().lower() not in gecersiz
            and not re.match(r"^\d+\s*(?:d|sn|s|dk|m|h)$", p.strip().lower())
        ]
        kullanici = ""
        mesaj = ""
        if len(parcalar) >= 2:
            kullanici = parcalar[0]
            aday = [
                x
                for x in parcalar[1:]
                if x.lower() not in gecersiz and not re.match(r"^\d+\s*(?:d|sn|s|dk|m|h)$", x.lower())
            ]
            if aday:
                mesaj = " ".join(aday)
        elif len(parcalar) == 1 and ":" in parcalar[0]:
            kullanici, mesaj = [parca.strip() for parca in parcalar[0].split(":", 1)]
        if not kullanici or not mesaj:
            continue
        if "haliç antik" in kullanici.lower() or "facebook" in kullanici.lower():
            continue
        bulunan.append((kullanici, mesaj))
    return bulunan


_IG_JS = r"""
let sonuclar = [];
let yanitlar = Array.from(document.querySelectorAll('*')).filter(
    el => el.children.length === 0 && (el.innerText || '').trim().toLowerCase() === 'yanıtla'
);
for (let y of yanitlar) {
    let blok = y.parentElement;
    for (let i = 0; i < 4; i++) {
        if (blok && blok.parentElement) {
            let metin = blok.parentElement.innerText || '';
            let sayi = (metin.match(/Yanıtla/g) || []).length;
            if (sayi > 1) break;
            blok = blok.parentElement;
        }
    }
    if (blok) {
        let hamSatir = (blok.innerText || '').split('\n').map(s => s.trim()).filter(
            s => s.length > 0 && s.toLowerCase() !== 'yanıtla' && s !== '...' && s !== '…'
        );
        if (hamSatir.length > 0) sonuclar.push(hamSatir.join('\n'));
    }
}
return sonuclar;
"""


_IG_SON_KOMUT = re.compile(
    r"^(?:\d[\d.,\s]*|ald[ıi]m|ald[ıi]k|benim|hemen\s*al|hemenal)$",
    re.IGNORECASE,
)
_IG_YAZI_TUTAR = re.compile(r"(?:^|\s)(?:bin|yüz|yuz|milyon)(?:\s|$)", re.IGNORECASE)
_IG_ARAYUZ = {
    "yanıtla",
    "yanitla",
    "beğen",
    "begen",
    "beğeni",
    "sabitlendi",
    "sabitle",
}
_IG_ZAMAN = re.compile(
    r"^(?:şimdi|simdi|\d+\s*(?:saniye|saat|dakika|gün|gun|sn|dk|sa|gn|h|g|s)(?:\s*önce|\s*once)?)$",
    re.IGNORECASE,
)


def instagram_satir_arayuz_mu(satir):
    metin = str(satir or "").strip()
    if not metin or metin in ("...", "…"):
        return True
    return metin.casefold() in _IG_ARAYUZ or _IG_ZAMAN.match(metin) is not None


def instagram_satirlari_ayikla(metin):
    """Buton ve saat satırını tutardan ayırır. Ayşe / 1500 / Beğen -> Ayşe, 1500."""
    bulunan = []
    for parca in str(metin or "").splitlines():
        s = parca.strip()
        if not s or instagram_satir_arayuz_mu(s):
            continue
        bulunan.append(s)
    return bulunan


def instagram_son_satir_tutar_mi(satir):
    metin = str(satir or "").strip()
    if not metin or instagram_satir_arayuz_mu(metin):
        return False
    if _IG_SON_KOMUT.match(metin):
        return True
    if re.search(r"\d", metin):
        return True
    return _IG_YAZI_TUTAR.search(metin) is not None


def instagram_cok_satir_birlestir(metin):
    """Ad üstte, tutar veya komut altta ise son satırı ada bağlar. Ayşe\\n1500 -> Ayşe 1500."""
    satirlar = instagram_satirlari_ayikla(metin)
    if len(satirlar) >= 2 and instagram_son_satir_tutar_mi(satirlar[-1]):
        return " ".join(satirlar[:-1]) + " " + satirlar[-1]
    return satirlar[0] if satirlar else ""


def _instagram_yorumlari(driver):
    ham = driver.execute_script(_IG_JS) or []
    bulunan = []
    for satir in ham:
        metin = instagram_cok_satir_birlestir(satir)
        if len(metin) < 2:
            continue
        from moduller.sosyal_havuz.instagram_bridge import instagram_satir_ayir

        ayrilan = instagram_satir_ayir(metin)
        if not ayrilan:
            continue
        kullanici, mesaj = ayrilan
        mesaj = re.sub(r"[\s\.\…]+$", "", mesaj).strip()
        if not mesaj:
            continue
        if any(ign in kullanici.lower() for ign in ("halic", "haliç", "hamdullah", "moderatör", "canlı")):
            continue
        if mesaj.lower() in (".", "..", "...", "…", "yanıtla", "katıldı"):
            continue
        bulunan.append((kullanici, mesaj))
    return bulunan


def tarayici_dongu(platform, hedef):
    hafiza = deque()
    kume = set()
    driver = chrome_hazirla(platform, hedef)
    if driver is None:
        return
    okuyucu = _facebook_yorumlari if platform == "facebook" else _instagram_yorumlari
    hata_sayisi = 0
    try:
        while not dur_istendi():
            try:
                if _oturum_yok(driver, platform):
                    durum_yaz("hata", "oturum gerekli")
                    hata_sayisi = 0
                    if _bekle(2):
                        break
                    continue
                if _SON.get("durum") != "bagli":
                    durum_yaz("bagli", "Sohbet bağlı")
                for kullanici, mesaj in okuyucu(driver):
                    if dur_istendi():
                        break
                    if _taze_mi(hafiza, kume, kullanici + ":" + mesaj):
                        yorum_birak(platform, kullanici, mesaj)
                hata_sayisi = 0
                if _bekle(0.5):
                    break
            except Exception as hata:
                hata_sayisi += 1
                durum_yaz("hata", str(hata)[:180])
                if hata_sayisi >= 8:
                    raise
                if _bekle(1):
                    break
    finally:
        try:
            driver.quit()
        except Exception:
            pass


def _cozum(ad, ham):
    try:
        from moduller.sosyal_havuz import meta_ve_dinleyici as havuz

        return getattr(havuz, ad)(ham)
    except Exception:
        return ""


def _youtube_api_anahtari():
    return (os.environ.get("YOUTUBE_API_KEY") or "").strip()


def _youtube_json(yol, params):
    import requests

    yanit = requests.get(
        "https://www.googleapis.com/youtube/v3/" + yol,
        params=params,
        timeout=5,
    )
    try:
        veri = yanit.json()
    except Exception:
        veri = {}
    if yanit.status_code >= 400:
        hata = veri.get("error") if isinstance(veri, dict) else {}
        mesaj = ""
        if isinstance(hata, dict):
            mesaj = str(hata.get("message") or "")
            nedenler = hata.get("errors") or []
            if nedenler and isinstance(nedenler[0], dict):
                neden = str(nedenler[0].get("reason") or "")
                if neden and neden not in mesaj:
                    mesaj = (neden + " " + mesaj).strip()
        raise RuntimeError(mesaj or ("HTTP %s" % yanit.status_code))
    return veri if isinstance(veri, dict) else {}


def _youtube_sohbet_bitti(metin):
    kucuk = str(metin or "").lower()
    return any(
        iz in kucuk
        for iz in ("livechatended", "livechatdisabled", "no longer live", "not found", "video not found")
    )


def _youtube_api_dongu(video, anahtar):
    """Resmi Data API v3. Herkese açık ve liste dışı canlı sohbeti ortak havuza bırakır."""
    hafiza = deque()
    kume = set()
    sohbet_id = ""
    sayfa = ""
    while not dur_istendi():
        try:
            if not sohbet_id:
                durum_yaz("baglaniyor", "YouTube Data API bağlanıyor")
                detay = _youtube_json(
                    "videos",
                    {"part": "liveStreamingDetails", "id": video, "key": anahtar},
                )
                ogeler = detay.get("items") or []
                canli = (ogeler[0].get("liveStreamingDetails") or {}) if ogeler else {}
                sohbet_id = str(canli.get("activeLiveChatId") or "").strip()
                sayfa = ""
                if not sohbet_id:
                    durum_yaz("baglaniyor", "Canlı sohbet kimliği bekleniyor")
                    if _bekle(5):
                        return
                    continue
                durum_yaz("bagli", "Sohbet bağlı")
            params = {
                "liveChatId": sohbet_id,
                "part": "snippet,authorDetails",
                "key": anahtar,
                "maxResults": "200",
            }
            if sayfa:
                params["pageToken"] = sayfa
            veri = _youtube_json("liveChat/messages", params)
            bitti = False
            for oge in veri.get("items") or []:
                kimlik = str(oge.get("id") or "")
                if kimlik and not _taze_mi(hafiza, kume, kimlik):
                    continue
                snippet = oge.get("snippet") if isinstance(oge.get("snippet"), dict) else {}
                if str(snippet.get("type") or "") == "chatEndedEvent":
                    bitti = True
                    break
                yazar = oge.get("authorDetails") if isinstance(oge.get("authorDetails"), dict) else {}
                metin = str(snippet.get("displayMessage") or "").strip()
                if not metin:
                    ayrinti = snippet.get("textMessageDetails")
                    if isinstance(ayrinti, dict):
                        metin = str(ayrinti.get("messageText") or "").strip()
                ad = str(yazar.get("displayName") or "YouTube").strip() or "YouTube"
                if metin:
                    yorum_birak("youtube", ad, metin)
            if bitti:
                sohbet_id = ""
                sayfa = ""
                durum_yaz("hata", "YouTube yayını veya sohbeti kapalı")
                if _bekle(5):
                    return
                continue
            sayfa = str(veri.get("nextPageToken") or "")
            try:
                bekle_sn = max(1.0, min(15.0, float(veri.get("pollingIntervalMillis") or 2000) / 1000.0))
            except (TypeError, ValueError):
                bekle_sn = 2.0
            if _bekle(bekle_sn):
                return
        except Exception as hata:
            metin = str(hata)[:160]
            durum_yaz("hata", "YouTube API: " + metin)
            if _youtube_sohbet_bitti(metin):
                sohbet_id = ""
                sayfa = ""
            if _bekle(8):
                return


def _youtube_pytchat_dongu(video):
    try:
        import pytchat
    except ImportError:
        durum_yaz("hata", "pytchat kurulu değil")
        while not dur_istendi():
            _bekle(2)
        return
    while not dur_istendi():
        sohbet = None
        try:
            durum_yaz("baglaniyor", "YouTube bağlanıyor")
            sohbet = pytchat.create(video_id=video)
            durum_yaz("bagli", "Sohbet bağlı")
            while not dur_istendi():
                if hasattr(sohbet, "is_alive") and not sohbet.is_alive():
                    durum_yaz("hata", "YouTube yayını veya sohbeti kapalı")
                    break
                demet = sohbet.get()
                ogeler = demet.sync_items() if hasattr(demet, "sync_items") else []
                for satir in ogeler:
                    yazar = getattr(satir, "author", None)
                    ad = getattr(yazar, "name", None) or "YouTube"
                    yorum_birak("youtube", ad, getattr(satir, "message", "") or "")
                if _bekle(1):
                    break
        except Exception as hata:
            durum_yaz("hata", "YouTube: " + str(hata)[:160])
        finally:
            if sohbet is not None:
                for metod in ("terminate", "stop"):
                    fn = getattr(sohbet, metod, None)
                    if callable(fn):
                        try:
                            fn()
                            break
                        except Exception:
                            pass
        if dur_istendi() or _bekle(8):
            break


def youtube_dongu(hedef):
    video = _cozum("_youtube_video_id", hedef) or str(hedef or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video):
        eslesen = re.search(r"([A-Za-z0-9_-]{11})", video)
        video = eslesen.group(1) if eslesen else ""
    if not video:
        durum_yaz("hata", "YouTube video kimliği ayıklanamadı")
        while not dur_istendi():
            _bekle(2)
        return
    anahtar = _youtube_api_anahtari()
    if anahtar:
        _youtube_api_dongu(video, anahtar)
        return
    _youtube_pytchat_dongu(video)


def tiktok_dongu(hedef):
    kullanici = _cozum("_tiktok_kullanici", hedef) or str(hedef or "").strip().lstrip("@")
    if not kullanici:
        durum_yaz("hata", "TikTok kullanıcı adı ayıklanamadı")
        while not dur_istendi():
            _bekle(2)
        return
    try:
        from TikTokLive import TikTokLiveClient
    except ImportError:
        durum_yaz("hata", "TikTokLive kurulu değil")
        while not dur_istendi():
            _bekle(2)
        return
    while not dur_istendi():
        try:
            istemci = TikTokLiveClient(unique_id=kullanici)
        except Exception as hata:
            durum_yaz("hata", "TikTok: " + str(hata)[:160])
            if _bekle(8):
                break
            continue

        def _izle(aktif=istemci):
            while not dur_istendi():
                time.sleep(0.4)
            for ad in ("disconnect", "stop", "close"):
                fn = getattr(aktif, ad, None)
                if callable(fn):
                    try:
                        fn()
                    except Exception:
                        pass
                    break

        threading.Thread(target=_izle, daemon=True).start()
        try:
            from TikTokLive.events import CommentEvent, ConnectEvent

            async def _bagli(_olay):
                durum_yaz("bagli", "Sohbet bağlı")

            async def _yorum(olay):
                birincil, yedek = _tiktok_adlari(getattr(olay, "user", None))
                yorum_birak("tiktok", birincil, getattr(olay, "comment", None) or "", yedek)

            istemci.on(ConnectEvent)(_bagli)
            istemci.on(CommentEvent)(_yorum)
        except Exception:
            def _bagli(_olay):
                durum_yaz("bagli", "Sohbet bağlı")

            def _yorum(olay):
                birincil, yedek = _tiktok_adlari(getattr(olay, "user", None))
                yorum_birak("tiktok", birincil, getattr(olay, "comment", None) or "", yedek)

            istemci.on("connect")(_bagli)
            istemci.on("comment")(_yorum)
        durum_yaz("baglaniyor", "TikTok bağlanıyor")
        try:
            istemci.run()
        except Exception as hata:
            durum_yaz("hata", "TikTok: " + str(hata)[:160])
        if dur_istendi() or _bekle(8):
            break


def _ws():
    from moduller.sosyal_havuz import meta_ve_dinleyici as havuz

    return havuz


def twitch_dongu(hedef):
    kanal = (_cozum("_twitch_kanal", hedef) or str(hedef or "").strip().lstrip("@")).lower()
    if not kanal:
        durum_yaz("hata", "Twitch kanalı ayıklanamadı")
        while not dur_istendi():
            _bekle(2)
        return
    havuz = _ws()
    import hashlib

    parmak = int(hashlib.sha1(kanal.encode("utf-8")).hexdigest()[:6], 16)
    nick = "justinfan" + str(10000 + (parmak % 80000))
    while not dur_istendi():
        bag = None
        try:
            durum_yaz("baglaniyor", "Twitch bağlanıyor")
            bag = havuz._ws_baglan("irc-ws.chat.twitch.tv", 443, "/")
            bag.yazi("PASS SCHMOOPIIE\r\nNICK " + nick + "\r\nJOIN #" + kanal + "\r\n")
            while not dur_istendi():
                try:
                    metin = bag.oku(1.0)
                except TimeoutError:
                    durum_yaz("bagli", "Sohbet bağlı")
                    continue
                if metin is None:
                    durum_yaz("hata", "Twitch sohbeti kapandı")
                    break
                for satir in str(metin).split("\r\n"):
                    if satir.startswith("PING"):
                        bag.yazi("PONG :tmi.twitch.tv\r\n")
                        continue
                    if " 001 " in satir or (" join #" + kanal) in satir.lower():
                        durum_yaz("bagli", "Sohbet bağlı")
                    eslesen = re.match(r":([^! ]+)![^\r\n]* PRIVMSG #[^\s]+ :(.*)$", satir)
                    if eslesen:
                        yorum_birak("twitch", eslesen.group(1), eslesen.group(2))
        except Exception as hata:
            durum_yaz("hata", "Twitch: " + str(hata)[:160])
        finally:
            if bag is not None:
                try:
                    bag.kapat()
                except Exception:
                    pass
        if dur_istendi() or _bekle(8):
            break


def kick_dongu(hedef):
    slug = (_cozum("_kick_kanal", hedef) or str(hedef or "").strip().lstrip("@")).lower()
    if not slug:
        durum_yaz("hata", "Kick kanalı ayıklanamadı")
        while not dur_istendi():
            _bekle(2)
        return
    havuz = _ws()
    yol = "/app/32cbd69e4b950bf97679?protocol=7&client=js&version=7.6.0&flash=false"
    while not dur_istendi():
        bag = None
        try:
            durum_yaz("baglaniyor", "Kick bağlanıyor")
            chat_id = havuz._kick_sohbet_id(slug)
            if not chat_id:
                durum_yaz("hata", "Kick sohbet odası bulunamadı")
                if _bekle(8):
                    break
                continue
            bag = havuz._ws_baglan("ws-us2.pusher.com", 443, yol)
            abone = False
            abonelik = json.dumps(
                {"event": "pusher:subscribe", "data": {"auth": "", "channel": "chatrooms." + chat_id + ".v2"}}
            )
            while not dur_istendi():
                try:
                    metin = bag.oku(1.0)
                except TimeoutError:
                    continue
                if metin is None:
                    durum_yaz("hata", "Kick sohbeti kapandı")
                    break
                if not metin:
                    continue
                try:
                    paket = json.loads(metin)
                except ValueError:
                    continue
                if not isinstance(paket, dict):
                    continue
                olay = str(paket.get("event") or "")
                if olay == "pusher:ping":
                    bag.yazi(json.dumps({"event": "pusher:pong", "data": {}}))
                    continue
                if not abone and olay == "pusher:connection_established":
                    bag.yazi(abonelik)
                    abone = True
                    durum_yaz("bagli", "Sohbet bağlı")
                    continue
                if "ChatMessage" not in olay:
                    continue
                ham = paket.get("data")
                if isinstance(ham, str):
                    try:
                        ham = json.loads(ham)
                    except ValueError:
                        continue
                if not isinstance(ham, dict):
                    continue
                gonderen = ham.get("sender") if isinstance(ham.get("sender"), dict) else {}
                ad = gonderen.get("username") or gonderen.get("slug") or "Kick"
                yorum_birak("kick", ad, ham.get("content") or ham.get("message") or "")
        except Exception as hata:
            durum_yaz("hata", "Kick: " + str(hata)[:160])
        finally:
            if bag is not None:
                try:
                    bag.kapat()
                except Exception:
                    pass
        if dur_istendi() or _bekle(8):
            break


_DONGU = {
    "facebook": tarayici_dongu,
    "instagram": tarayici_dongu,
    "youtube": youtube_dongu,
    "tiktok": tiktok_dongu,
    "twitch": twitch_dongu,
    "kick": kick_dongu,
}


def main():
    global _DURUM_YOL, _DUR_YOL
    ayraci = argparse.ArgumentParser()
    ayraci.add_argument("--platform", required=True)
    ayraci.add_argument("--hedef", default="")
    ayraci.add_argument("--durum", required=True)
    ayraci.add_argument("--dur", required=True)
    arg = ayraci.parse_args()
    platform = str(arg.platform or "").strip().lower()
    if platform not in _DONGU:
        print("Platform tanınmadı", flush=True)
        return 2
    os.chdir(KOK)
    _DURUM_YOL = os.path.abspath(arg.durum)
    _DUR_YOL = os.path.abspath(arg.dur)
    if os.path.exists(_DUR_YOL):
        try:
            os.remove(_DUR_YOL)
        except Exception:
            pass
    _hafif_paketler()
    durum_yaz("baglaniyor", "İşçi başladı", hedef=str(arg.hedef or "")[:500])
    aktif_dukkani_yenile()
    threading.Thread(target=_kalp, daemon=True).start()
    try:
        _DONGU[platform](platform, arg.hedef) if platform in TARAYICI else _DONGU[platform](arg.hedef)
    except ChromeYok as hata:
        durum_yaz("hata", str(hata)[:200], kalici="chrome_yok")
        return 1
    except Exception as hata:
        durum_yaz("hata", str(hata)[:200])
        return 1
    durum_yaz("kapali", "Durduruldu")
    return 0


if __name__ == "__main__":
    sys.exit(main())

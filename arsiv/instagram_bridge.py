from collections import deque
import os
import re
import threading
import time
import requests
from selenium import webdriver
from selenium.webdriver.chrome.options import Options

# ==========================================================
# HALİÇ ANTİK MEZAT - INSTAGRAM KÖPRÜSÜ (NOKTA ATIŞI AYRIŞTIRICI)
# ==========================================================

MAX_YORUM_HAFIZA = 2500
okunan_yorumlar = deque()
okunan_yorumlar_set = set()


def havuz_api_url():
    """Tanımlıysa yorum ve pey bu köke gider. Yoksa yerel kapı kalır."""
    adres = (os.environ.get("HAVUZ_API_URL") or "").strip().rstrip("/")
    if adres.startswith("http://") or adres.startswith("https://"):
        return adres
    return ""


def _havuz_koku():
    return havuz_api_url() or "http://127.0.0.1:5000"


def _arka_plan_post(url, payload):
    baslik = {}
    token = (os.environ.get("ENTEGRASYON_TOKEN") or "").strip()
    if token:
        baslik["X-Entegrasyon-Token"] = token
    sir = (os.environ.get("WEBHOOK_SECRET") or "").strip()
    if sir:
        baslik["X-Webhook-Secret"] = sir
    bekle = min(5, 3 if havuz_api_url() else 0.8)

    def _gonder():
        try:
            requests.post(url, json=payload, headers=baslik or None, timeout=bekle)
        except Exception:
            pass
    threading.Thread(target=_gonder, daemon=True).start()


def _havuza_birak(platform, user, text):
    """Yorumu havuz kapısına bırakır. HAVUZ_API_URL varsa uzak sunucuya POST atar."""
    if not havuz_api_url():
        try:
            import canli_yayin_havuzu as havuz

            if getattr(havuz, "_HAZIR", False):
                sonuc = havuz.yerel_kopru_yorumu(platform, user, text)
                return bool(isinstance(sonuc, dict) and sonuc.get("success"))
        except Exception:
            pass
    _arka_plan_post(
        _havuz_koku() + "/api/canli-havuz/meta-webhook",
        {"platform": platform, "kullanici": user, "mesaj": text},
    )
    return True


def _instagram_adres(hedef):
    metin = str(hedef or "").strip()
    if not metin:
        return ""
    if metin.lower().startswith("http://") or metin.lower().startswith("https://"):
        return metin
    return "https://www.instagram.com/" + metin.lstrip("@").strip("/") + "/"


def konsol_ve_sunucu_test(platform, user, text):
    """Yorumları ekrana basar, havuz kapısına ve mezat sunucusuna iletir."""
    print(f"💬 [{platform}] {user}: {text}")
    temiz_kucuk = text.lower()

    # 1. Hemen Al Kontrolü
    if any(h in temiz_kucuk for h in ["hemen al", "aldım", "aldim", "aldık"]):
        _arka_plan_post(
            _havuz_koku() + "/api/hemen-al-tetikle",
            {"platform": platform, "username": user},
        )
        return

    # 2. Canlı havuz
    if not _havuza_birak(platform, user, text):
        _arka_plan_post(
            _havuz_koku() + "/api/tiktok-web-chat",
            {"platform": platform, "username": user, "message": text},
        )

    # 3. Yerel spiker kuyruğu. Uzak havuzda pey, havuz kapısında işlenir.
    if not havuz_api_url():
        _arka_plan_post(
            "http://127.0.0.1:5005/canli_yorum",
            {"platform": platform, "user": user, "comment": text},
        )


def chrome_baglan():
    options = Options()
    options.add_experimental_option("debuggerAddress", "127.0.0.1:9224")
    try:
        return webdriver.Chrome(options=options)
    except Exception as e:
        print(f"❌ Chrome bağlantı hatası (Port 9224 açık mı?): {e}")
        return None


def start_listening(callback_func, hedef="", dur=None, hazir=None):
    driver = chrome_baglan()
    if not driver:
        print("⚠️ Instagram Chrome portu 9224 bulunamadı. Pencereyi Sosyal Orkestratör açar.")
        return False

    adres = _instagram_adres(hedef)
    if adres:
        try:
            driver.get(adres)
        except Exception as hata:
            print(f"⚠️ Instagram adresi açılmadı: {hata}")
    if hazir:
        try:
            hazir()
        except Exception:
            pass

    print("=" * 60)
    print("🚀 [Instagram Scraper] Chrome'a bağlandı!")
    print(f"✅ Sekme: {driver.title}")
    print("👉 Canlı sohbet taranıyor...")
    print("=" * 60)

    # Instagram'ın iç HTML yapısından [Kullanıcı, Mesaj] ikilisini çözen JS
    js_cekici = """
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
            let hamSatir = (blok.innerText || '')
                .split('\\n')
                .map(s => s.trim())
                .filter(s => s.length > 0 && s.toLowerCase() !== 'yanıtla' && s !== '...' && s !== '…');

            if (hamSatir.length > 0) {
                sonuclar.push(hamSatir[0]);
            }
        }
    }
    return sonuclar;
    """

    while dur is None or not dur.is_set():
        try:
            ham_satirlar = driver.execute_script(js_cekici)
            if not ham_satirlar:
                ham_satirlar = []

            for satir in ham_satirlar:
                metin = satir.strip()
                if not metin or len(metin) < 2:
                    continue

                eslesme = re.match(r"^([a-zA-Z0-9_\.]+)[\s:]+(.+)$", metin)
                if eslesme:
                    kullanici = eslesme.group(1).strip()
                    mesaj = eslesme.group(2).strip()
                else:
                    parcalar = metin.split(maxsplit=1)
                    if len(parcalar) == 2:
                        kullanici, mesaj = parcalar[0].strip(), parcalar[1].strip()
                    else:
                        continue

                mesaj = re.sub(r"[\s\.\…]+$", "", mesaj).strip()
                if not mesaj:
                    continue

                u_low = kullanici.lower()
                m_low = mesaj.lower()

                if any(ign in u_low for ign in ["halic", "haliç", "hamdullah", "moderatör", "canlı"]):
                    continue
                if m_low in [".", "..", "...", "…", "yanıtla", "katıldı"]:
                    continue

                kimlik = f"{kullanici}:{mesaj}"

                if kimlik not in okunan_yorumlar_set:
                    if len(okunan_yorumlar) >= MAX_YORUM_HAFIZA:
                        eski = okunan_yorumlar.popleft()
                        okunan_yorumlar_set.discard(eski)
                    okunan_yorumlar.append(kimlik)
                    okunan_yorumlar_set.add(kimlik)

                    if callback_func:
                        callback_func("Instagram", kullanici, mesaj)

            if dur is not None:
                if dur.wait(0.5):
                    break
            else:
                time.sleep(0.5)

        except KeyboardInterrupt:
            print("\n🛑 Instagram dinleyici durduruldu.")
            break
        except Exception:
            if dur is not None and dur.wait(1.0):
                break
            if dur is None:
                time.sleep(1.0)
    return True


if __name__ == "__main__":
    start_listening(konsol_ve_sunucu_test)
"""Instagram canlı yayın yorum köprüsü (modüler sürüm)."""

from collections import deque
import os
import re
import threading
import time
import requests
from selenium import webdriver
from selenium.webdriver.chrome.options import Options

MAX_YORUM_HAFIZA = 2500
okunan_yorumlar = deque()
okunan_yorumlar_set = set()
_IG_TOKEN = r"[0-9A-Za-zçğıöşüÇĞİÖŞÜ_.]+"
_IG_SON_KELIME = re.compile(
    r"\s+(?:ald[ıi]m|ald[ıi]k|hemenal|hemen\s+al)\s*$",
    re.IGNORECASE,
)


def instagram_satir_ayir(metin):
    """Görünen ad ile sondaki tutarı ayırır. Ayşe Can 1500 -> (Ayşe Can, 1500)."""
    satir = str(metin or "").strip()
    if len(satir) < 2:
        return None
    tutar = re.match(r"^(.+?)\s+(\d[\d.,]*)$", satir)
    if tutar:
        ad = _IG_SON_KELIME.sub("", tutar.group(1)).strip()
        mesaj = tutar.group(2).strip()
        if ad and mesaj and re.fullmatch(rf"{_IG_TOKEN}(?:\s+{_IG_TOKEN})*", ad):
            return ad, mesaj
    duz = re.match(rf"^({_IG_TOKEN})[\s:]+(.+)$", satir)
    if duz:
        return duz.group(1).strip(), duz.group(2).strip()
    return None


def havuz_api_url():
    adres = (os.environ.get("HAVUZ_API_URL") or "").strip().rstrip("/")
    return adres if (adres.startswith("http://") or adres.startswith("https://")) else ""


def _havuz_koku():
    return havuz_api_url() or "http://127.0.0.1:5000"


_POST_BEKLE = 20.0
_POST_SEMAFOR = threading.BoundedSemaphore(64)


def _arka_plan_post(url, payload):
    baslik = {}
    token = (os.environ.get("ENTEGRASYON_TOKEN") or "").strip()
    if token:
        baslik["X-Entegrasyon-Token"] = token
    sir = (os.environ.get("WEBHOOK_SECRET") or "").strip()
    if sir:
        baslik["X-Webhook-Secret"] = sir
    if not _POST_SEMAFOR.acquire(blocking=False):
        print(f"[IG KOPRU] POST kuyrugu dolu, atlandi: {url}", flush=True)
        return

    def _gonder():
        try:
            for deneme in (1, 2):
                try:
                    yanit = requests.post(url, json=payload, headers=baslik or None, timeout=_POST_BEKLE)
                except (requests.Timeout, requests.ConnectionError) as hata:
                    if deneme == 1:
                        print(f"[IG KOPRU] POST yeniden denenecek ({url}): {str(hata)[:140]}", flush=True)
                        time.sleep(1.0)
                        continue
                    print(f"[IG KOPRU] POST basarisiz ({url}): {str(hata)[:140]}", flush=True)
                    return
                kod = int(getattr(yanit, "status_code", 0) or 0)
                if kod in (502, 503, 504) and deneme == 1:
                    print(f"[IG KOPRU] POST {kod}, yeniden denenecek ({url})", flush=True)
                    time.sleep(1.0)
                    continue
                if kod >= 400:
                    print(f"[IG KOPRU] POST hata {kod} ({url})", flush=True)
                return
        except Exception as hata:
            print(f"[IG KOPRU] POST hatasi ({url}): {str(hata)[:140]}", flush=True)
        finally:
            _POST_SEMAFOR.release()

    threading.Thread(target=_gonder, daemon=True).start()


def _havuza_birak(platform, user, text):
    if not havuz_api_url():
        try:
            from moduller.sosyal_havuz import durum_deposu as D
            from moduller.sosyal_havuz.canli_durum_ve_pey import yerel_kopru_yorumu

            if getattr(D, "HAZIR", False):
                sonuc = yerel_kopru_yorumu(platform, user, text)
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
    print(f"💬 [{platform}] {user}: {text}")
    from moduller.sosyal_uyelik_kilidi.tekil_pey import yalin_alim_mi

    if yalin_alim_mi(text):
        _arka_plan_post(_havuz_koku() + "/api/hemen-al-tetikle", {"platform": platform, "username": user})
        return
    if not _havuza_birak(platform, user, text):
        _arka_plan_post(
            _havuz_koku() + "/api/tiktok-web-chat",
            {"platform": platform, "username": user, "message": text},
        )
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
            if (hamSatir.length > 0) sonuclar.push(hamSatir.join('\\n'));
        }
    }
    return sonuclar;
    """
    while dur is None or not dur.is_set():
        try:
            ham_satirlar = driver.execute_script(js_cekici) or []
            for satir in ham_satirlar:
                metin = satir.strip()
                if not metin or len(metin) < 2:
                    continue
                try:
                    from sosyal_isci import instagram_cok_satir_birlestir

                    metin = instagram_cok_satir_birlestir(metin)
                except Exception:
                    pass
                if not metin or len(metin) < 2:
                    continue
                ayrilan = instagram_satir_ayir(metin)
                if not ayrilan:
                    continue
                kullanici, mesaj = ayrilan
                mesaj = re.sub(r"[\s\.\…]+$", "", mesaj).strip()
                if not mesaj:
                    continue
                if any(ign in kullanici.lower() for ign in ["halic", "haliç", "hamdullah", "moderatör", "canlı"]):
                    continue
                if mesaj.lower() in [".", "..", "...", "…", "yanıtla", "katıldı"]:
                    continue
                kimlik = f"{kullanici}:{mesaj}"
                if kimlik not in okunan_yorumlar_set:
                    if len(okunan_yorumlar) >= MAX_YORUM_HAFIZA:
                        okunan_yorumlar_set.discard(okunan_yorumlar.popleft())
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
            break
        except Exception:
            if dur is not None and dur.wait(1.0):
                break
            if dur is None:
                time.sleep(1.0)
    return True

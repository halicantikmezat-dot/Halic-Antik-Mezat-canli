"""Facebook canlı yayın yorum köprüsü (modüler sürüm)."""

from collections import deque
import os
import re
import threading
import time
import requests
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By

MAX_YORUM_HAFIZA = 2500
okunan_yorumlar = deque()
okunan_yorumlar_set = set()


def havuz_api_url():
    adres = (os.environ.get("HAVUZ_API_URL") or "").strip().rstrip("/")
    return adres if (adres.startswith("http://") or adres.startswith("https://")) else ""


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


def _facebook_adres(hedef):
    metin = str(hedef or "").strip()
    if not metin:
        return ""
    if metin.lower().startswith("http://") or metin.lower().startswith("https://"):
        return metin
    return "https://www.facebook.com/" + metin.lstrip("@").strip("/")


def konsol_ve_sunucu_test(platform, user, text):
    print(f"💬 [{platform}] {user}: {text}")
    temiz_kucuk = text.lower()
    if any(h in temiz_kucuk for h in ["hemen al", "aldım", "aldim", "aldık"]):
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
    options.add_experimental_option("debuggerAddress", "127.0.0.1:9223")
    try:
        return webdriver.Chrome(options=options)
    except Exception as e:
        print(f"❌ Chrome bağlantı hatası (Port 9223 açık mı?): {e}")
        return None


def start_listening(callback_func, video_id=None, token=None, hedef="", dur=None, hazir=None):
    driver = chrome_baglan()
    if not driver:
        return False
    adres = _facebook_adres(hedef or video_id or "")
    if adres:
        try:
            driver.get(adres)
        except Exception as hata:
            print(f"⚠️ Facebook adresi açılmadı: {hata}")
    if hazir:
        try:
            hazir()
        except Exception:
            pass
    gecersiz_kelimeler = {
        "yanıtla", "gizle", "sabitle", "beğen", "paylaş", "yorumlar", "yorum yaz...",
        "özellik kontrol listesi", "en alakalı", "tüm yorumlar", "top comments",
        "canlı videoyu öne çıkar", "videodan bir klip oluştur", "soru", "şıklar",
        "canlı", "istatistikler", "paneli gör", "canlı gösterge paneli",
        "hedefleri hedefler", "etkileşimi artırmak", "görüldü", "kurallar",
    }
    while dur is None or not dur.is_set():
        try:
            satirlar = driver.find_elements(By.XPATH, "//div[@role='article'] | //div[@role='feed']//div")
            if not satirlar:
                satirlar = driver.find_elements(
                    By.XPATH,
                    "//div[contains(@aria-label, 'Yorumlar') or contains(@aria-label, 'Comments')]//div[@dir='auto']",
                )
            for satir in satirlar:
                metin = satir.text.strip()
                if not metin or len(metin) < 2:
                    continue
                parcalar = [
                    p.strip()
                    for p in metin.split("\n")
                    if p.strip()
                    and p.strip().lower() not in gecersiz_kelimeler
                    and not re.match(r"^\d+\s*(?:d|sn|s|dk|m|h)$", p.strip().lower())
                ]
                kullanici = None
                mesaj = None
                if len(parcalar) >= 2:
                    kullanici = parcalar[0]
                    mesaj_adaylari = [
                        x
                        for x in parcalar[1:]
                        if x.lower() not in gecersiz_kelimeler
                        and not re.match(r"^\d+\s*(?:d|sn|s|dk|m|h)$", x.lower())
                    ]
                    if mesaj_adaylari:
                        mesaj = " ".join(mesaj_adaylari)
                elif len(parcalar) == 1 and ":" in parcalar[0]:
                    kullanici, mesaj = parcalar[0].split(":", 1)
                    kullanici, mesaj = kullanici.strip(), mesaj.strip()
                if not kullanici or not mesaj:
                    continue
                if "haliç antik" in kullanici.lower() or "facebook" in kullanici.lower():
                    continue
                if any(y in mesaj.lower() for y in ("hedefleri hedefler", "yayında olduğuna göre", "istatistiklerini görebilir", "canlı yayın ayarları")):
                    continue
                kimlik = f"{kullanici}:{mesaj}"
                if kimlik not in okunan_yorumlar_set:
                    if len(okunan_yorumlar) >= MAX_YORUM_HAFIZA:
                        okunan_yorumlar_set.discard(okunan_yorumlar.popleft())
                    okunan_yorumlar.append(kimlik)
                    okunan_yorumlar_set.add(kimlik)
                    if callback_func:
                        callback_func("Facebook", kullanici, mesaj)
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

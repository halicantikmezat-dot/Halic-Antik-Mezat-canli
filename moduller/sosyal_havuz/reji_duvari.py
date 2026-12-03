"""Canlı yayın dinamik reji platform duvarı."""

import hashlib
import re
import threading
import time

from flask import jsonify, request, session

from moduller.sosyal_havuz import durum_deposu as D

REJI_TURLER = (
    "youtube",
    "tiktok",
    "instagram",
    "facebook",
    "kick",
    "x",
    "telegram",
    "ozel",
)
REJI_TUR_ETIKET = {
    "youtube": "YouTube",
    "tiktok": "TikTok",
    "instagram": "Instagram",
    "facebook": "Facebook",
    "kick": "Kick",
    "x": "X",
    "telegram": "Telegram",
    "ozel": "Özel",
}


def _reji_varsayilan():
    sablon = (
        ("yt-ana", "YouTube Ana Kanal", "youtube"),
        ("tt-ana", "TikTok Ana Kanal", "tiktok"),
        ("ig-ana", "Instagram Ana Kanal", "instagram"),
        ("fb-ana", "Facebook Ana Kanal", "facebook"),
        ("kk-ana", "Kick Ana Kanal", "kick"),
    )
    return [
        {
            "id": kim,
            "ad": ad,
            "tur": tur,
            "yayin_url": "",
            "sohbet_id": "",
            "aktif": True,
            "son_akis": [],
        }
        for kim, ad, tur in sablon
    ]


def _reji_yeni_id():
    ham = str(time.time_ns()) + ":" + str(threading.get_ident())
    return "rp" + hashlib.sha1(ham.encode("utf-8")).hexdigest()[:12]


def _reji_kimlik(ham):
    kim = re.sub(r"[^a-z0-9_-]", "", str(ham or "").strip().lower())
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{1,39}", kim or ""):
        return ""
    return kim


def _reji_tur_coz(ham):
    temiz = str(ham or "").strip().strip("[]").strip().lower()
    if temiz == "twitter":
        return "x"
    if temiz in REJI_TURLER:
        return temiz
    for tur, etiket in D.PLATFORM_AD.items():
        if str(etiket or "").strip().lower() != temiz:
            continue
        if tur == "twitter":
            return "x"
        if tur in REJI_TURLER:
            return tur
    return ""


def _reji_akis_satiri(ham):
    if not isinstance(ham, dict):
        return None
    metin = str(ham.get("mesaj") or "").strip()[:500]
    if not metin:
        return None
    return {
        "zaman": str(ham.get("zaman") or "")[:16],
        "kullanici": str(ham.get("kullanici") or "İzleyici").strip()[:80] or "İzleyici",
        "mesaj": metin,
        "pey": bool(ham.get("pey")),
        "tutar": str(ham.get("tutar") or "")[:24],
        "yanit": bool(ham.get("yanit")),
    }


def _reji_url(deger):
    adres = str(deger or "").strip()
    if adres and not adres.startswith("http://") and not adres.startswith("https://"):
        if " " not in adres and "." in adres:
            adres = "https://" + adres
    return D.guvenli_url(adres)


def _reji_platform_temizle(ham):
    if not isinstance(ham, dict):
        return None
    kim = _reji_kimlik(ham.get("id"))
    if not kim:
        return None
    tur = str(ham.get("tur") or "ozel").strip().lower()
    if tur not in REJI_TURLER:
        tur = "ozel"
    ad = str(ham.get("ad") or "").strip()[:80]
    if not ad:
        return None
    aktif = ham.get("aktif")
    if isinstance(aktif, str):
        aktif = aktif.strip().lower() not in ("0", "false", "hayir", "pasif", "kapali", "")
    else:
        aktif = True if aktif is None else bool(aktif)
    akis = []
    for satir in list(ham.get("son_akis") or [])[-40:]:
        temiz = _reji_akis_satiri(satir)
        if temiz:
            akis.append(temiz)
    return {
        "id": kim,
        "ad": ad,
        "tur": tur,
        "yayin_url": _reji_url(ham.get("yayin_url") or ""),
        "sohbet_id": str(ham.get("sohbet_id") or "").strip()[:120],
        "aktif": bool(aktif),
        "son_akis": akis,
    }


def _reji_listesi_temizle(ham):
    if not isinstance(ham, list):
        return []
    temiz = []
    gorulen = set()
    for oge in ham:
        kayit = _reji_platform_temizle(oge)
        if not kayit or kayit["id"] in gorulen:
            continue
        gorulen.add(kayit["id"])
        temiz.append(kayit)
        if len(temiz) >= 200:
            break
    return temiz


def _reji_akisa_yaz(kim, satir):
    temiz = _reji_akis_satiri(satir)
    if not temiz:
        return False
    with D.KILIT:
        for platform in D.BELLEK.get("reji_platformlari") or []:
            if isinstance(platform, dict) and platform.get("id") == kim:
                akis = list(platform.get("son_akis") or [])
                akis.append(temiz)
                platform["son_akis"] = akis[-40:]
                return True
    return False


def _reji_duvar_satiri_yayinla(dukkan, platform, kullanici, mesaj, ekstra=None):
    if D.socketio is None:
        return
    ek = ekstra if isinstance(ekstra, dict) else {}
    platform_id = _reji_kimlik(ek.get("platform_id"))
    tur = str(ek.get("tur") or "").strip().lower()
    if tur not in REJI_TURLER:
        tur = _reji_tur_coz(platform)
    if platform_id:
        idler = [platform_id]
    elif tur:
        idler = [
            kayit.get("id")
            for kayit in (D.kopya().get("reji_platformlari") or [])
            if kayit.get("aktif") and kayit.get("tur") == tur and kayit.get("id")
        ]
    else:
        idler = []
    D.socketio.emit(
        "reji_duvar_satiri",
        {
            "platform": platform,
            "kullanici": kullanici,
            "mesaj": mesaj,
            "zaman": str(ek.get("zaman") or time.strftime("%H:%M:%S"))[:16],
            "dukkan": dukkan,
            "havuz": True,
            "tur": tur,
            "reji_idler": idler,
            "platform_id": platform_id,
            "yanit": bool(ek.get("yanit")),
            "pey": bool(ek.get("pey")),
        },
        room="admin_room",
    )


def _reji_paket(mesaj):
    from moduller.sosyal_havuz.kalici_depo_ve_push import _kalici_yaz

    with D.KILIT:
        anlik = D.damgali_anlik()
    _kalici_yaz(anlik)
    return {
        "success": True,
        "mesaj": mesaj,
        "reji_platformlari": _reji_listesi_temizle(anlik.get("reji_platformlari") or []),
    }


def _reji_bul(kim):
    for platform in D.kopya().get("reji_platformlari") or []:
        if platform.get("id") == kim:
            return platform
    return None


def _reji_ekle(veri):
    taslak = {
        "id": _reji_yeni_id(),
        "ad": (veri or {}).get("ad"),
        "tur": (veri or {}).get("tur") or "ozel",
        "yayin_url": (veri or {}).get("yayin_url"),
        "sohbet_id": (veri or {}).get("sohbet_id"),
        "aktif": (veri or {}).get("aktif", True),
        "son_akis": [],
    }
    temiz = _reji_platform_temizle(taslak)
    if not temiz:
        return {"success": False, "kod": 400, "mesaj": "Platform adı gerekli."}
    with D.KILIT:
        liste = list(D.BELLEK.get("reji_platformlari") or [])
        if len(liste) >= 200:
            return {"success": False, "kod": 400, "mesaj": "Platform listesi dolu."}
        liste.append(temiz)
        D.BELLEK["reji_platformlari"] = liste
    return _reji_paket(temiz["ad"] + " eklendi.")


def _reji_duzenle(veri):
    kim = _reji_kimlik((veri or {}).get("id"))
    if not kim or not _reji_bul(kim):
        return {"success": False, "kod": 404, "mesaj": "Platform bulunamadı."}
    temiz = _reji_platform_temizle(
        {
            "id": kim,
            "ad": (veri or {}).get("ad"),
            "tur": (veri or {}).get("tur") or "ozel",
            "yayin_url": (veri or {}).get("yayin_url"),
            "sohbet_id": (veri or {}).get("sohbet_id"),
            "aktif": (veri or {}).get("aktif", True),
            "son_akis": [],
        }
    )
    if not temiz:
        return {"success": False, "kod": 400, "mesaj": "Platform adı gerekli."}
    with D.KILIT:
        bulundu = False
        for platform in D.BELLEK.get("reji_platformlari") or []:
            if not isinstance(platform, dict) or platform.get("id") != kim:
                continue
            platform["ad"] = temiz["ad"]
            platform["tur"] = temiz["tur"]
            platform["yayin_url"] = temiz["yayin_url"]
            platform["sohbet_id"] = temiz["sohbet_id"]
            platform["aktif"] = temiz["aktif"]
            bulundu = True
            break
    if not bulundu:
        return {"success": False, "kod": 404, "mesaj": "Platform bulunamadı."}
    return _reji_paket(temiz["ad"] + " güncellendi.")


def _reji_sil(veri):
    kim = _reji_kimlik((veri or {}).get("id"))
    if not kim:
        return {"success": False, "kod": 400, "mesaj": "Platform kimliği gerekli."}
    with D.KILIT:
        liste = [
            platform
            for platform in (D.BELLEK.get("reji_platformlari") or [])
            if not (isinstance(platform, dict) and platform.get("id") == kim)
        ]
        if len(liste) == len(D.BELLEK.get("reji_platformlari") or []):
            return {"success": False, "kod": 404, "mesaj": "Platform bulunamadı."}
        D.BELLEK["reji_platformlari"] = liste
    return _reji_paket("Platform silindi.")


def _reji_aktif_yaz(veri, islem):
    kim = _reji_kimlik((veri or {}).get("id"))
    kayit = _reji_bul(kim) if kim else None
    if not kayit:
        return {"success": False, "kod": 404, "mesaj": "Platform bulunamadı."}
    if islem == "pasif":
        aktif = False
    elif "aktif" in (veri or {}):
        gelen = veri.get("aktif")
        if isinstance(gelen, str):
            aktif = gelen.strip().lower() not in ("0", "false", "hayir", "pasif", "kapali", "")
        else:
            aktif = bool(gelen)
    else:
        aktif = not bool(kayit.get("aktif"))
    with D.KILIT:
        for platform in D.BELLEK.get("reji_platformlari") or []:
            if isinstance(platform, dict) and platform.get("id") == kim:
                platform["aktif"] = bool(aktif)
                break
    return _reji_paket("Platform açıldı." if aktif else "Platform pasife alındı.")


def _reji_cevap(veri):
    from moduller.sosyal_havuz.canli_durum_ve_pey import _yorum_yayinla

    kim = _reji_kimlik((veri or {}).get("id"))
    kayit = _reji_bul(kim) if kim else None
    metin = str((veri or {}).get("mesaj") or "").strip()[:500]
    if not kayit:
        return {"success": False, "kod": 404, "mesaj": "Platform bulunamadı."}
    if not metin:
        return {"success": False, "kod": 400, "mesaj": "Yanıt metni gerekli."}
    zaman = time.strftime("%H:%M:%S")
    if not _reji_akisa_yaz(
        kim,
        {
            "zaman": zaman,
            "kullanici": "Yönetici",
            "mesaj": metin,
            "pey": False,
            "tutar": "",
            "yanit": True,
        },
    ):
        return {"success": False, "kod": 404, "mesaj": "Platform kaydına yazılamadı."}
    kod = str(D.kopya().get("aktif_dukkan") or "") or D.SABIT_CANLI_DUKKAN
    _yorum_yayinla(
        kod,
        kayit.get("ad") or REJI_TUR_ETIKET.get(kayit.get("tur") or "", "Özel"),
        "Yönetici",
        metin,
        {
            "platform_id": kim,
            "tur": kayit.get("tur") or "ozel",
            "yanit": True,
            "zaman": zaman,
        },
    )
    return _reji_paket("Yanıt ortak havuza ve platform kaydına düştü.")


def _reji_islem(islem, veri):
    if islem in ("liste", "listele", ""):
        return {
            "success": True,
            "reji_platformlari": _reji_listesi_temizle(D.kopya().get("reji_platformlari") or []),
        }
    if islem in ("platform_ekle", "ekle"):
        return _reji_ekle(veri)
    if islem in ("platform_duzenle", "duzenle"):
        return _reji_duzenle(veri)
    if islem in ("platform_sil", "sil"):
        return _reji_sil(veri)
    if islem in ("platform_aktif", "aktif", "pasif"):
        return _reji_aktif_yaz(veri, islem)
    if islem in ("platform_cevap", "cevap"):
        return _reji_cevap(veri)
    return {"success": False, "kod": 400, "mesaj": "Geçersiz platform işlemi."}


def dinleyici_hedefini_ekle(platform, ad, hedef):
    from moduller.sosyal_havuz.kalici_depo_ve_push import _kalici_yaz
    from moduller.sosyal_havuz.meta_ve_dinleyici import (
        _kanallari_temizle,
        platform_dinleyici_baslat,
    )

    hedef = str(hedef or "").strip()[:500]
    ad = str(ad or hedef or "Kanal").strip()[:80]
    if not hedef or not ad:
        return
    tur = _reji_tur_coz(platform) or "ozel"
    if tur not in REJI_TURLER:
        tur = "ozel"
    baslat = False
    with D.KILIT:
        liste = [kayit for kayit in (D.BELLEK.get("reji_platformlari") or []) if isinstance(kayit, dict)]
        bulundu = False
        for kayit in liste:
            ayni_tur = str(kayit.get("tur") or "") == tur
            ayni_hedef = str(kayit.get("sohbet_id") or "") == hedef
            if ayni_tur and ayni_hedef:
                kayit["aktif"] = True
                kayit["ad"] = ad
                bulundu = True
                break
        if not bulundu and len(liste) < 200:
            taslak = _reji_platform_temizle(
                {
                    "id": _reji_yeni_id(),
                    "ad": ad,
                    "tur": tur,
                    "yayin_url": hedef if hedef.startswith("http://") or hedef.startswith("https://") else "",
                    "sohbet_id": hedef,
                    "aktif": True,
                    "son_akis": [],
                }
            )
            if taslak:
                liste.append(taslak)
        D.BELLEK["reji_platformlari"] = liste
        if tur in D.KANALLAR:
            kanallar = dict(D.BELLEK.get("kanallar") or {})
            if not str(kanallar.get(tur) or "").strip():
                aday = (_kanallari_temizle({tur: hedef}).get(tur) or "").strip()
                if aday:
                    kanallar[tur] = aday
                    D.BELLEK["kanallar"] = _kanallari_temizle(kanallar)
                    baslat = True
        kopya = D.damgali_anlik()
    _kalici_yaz(kopya)
    if baslat and not D.anlik_bayat_mi(kopya):
        try:
            platform_dinleyici_baslat(kopya)
        except Exception as hata:
            print(f"[CANLI YAYIN] ek dinleyici atlandi: {hata}", flush=True)


def dinleyici_hedefini_kapat(platform, hedef):
    from moduller.sosyal_havuz.kalici_depo_ve_push import _kalici_yaz

    hedef = str(hedef or "").strip()
    if not hedef:
        return
    tur = _reji_tur_coz(platform) or ""
    with D.KILIT:
        for kayit in D.BELLEK.get("reji_platformlari") or []:
            if not isinstance(kayit, dict):
                continue
            if str(kayit.get("sohbet_id") or "") != hedef:
                continue
            if tur and str(kayit.get("tur") or "") != tur:
                continue
            kayit["aktif"] = False
        kopya = D.damgali_anlik()
    _kalici_yaz(kopya)


def _yonetici_mi():
    try:
        return session.get("is_admin") is True and session.get("admin_2fa_ok") is True
    except Exception:
        return False


def reji_platform_yaniti():
    if not _yonetici_mi():
        return jsonify({"success": False, "mesaj": "Yetki yok."}), 403
    veri = request.get_json(silent=True) or {}
    if not isinstance(veri, dict):
        veri = {}
    islem = str(veri.get("islem") or "liste").strip().lower()
    sonuc = _reji_islem(islem, veri)
    kod = 200 if sonuc.get("success") else int(sonuc.get("kod") or 400)
    govde = {anahtar: deger for anahtar, deger in sonuc.items() if anahtar != "kod"}
    return jsonify(govde), kod


def _reji_ilk_sablon():
    with D.KILIT:
        if not D.BELLEK.get("reji_platformlari"):
            D.BELLEK["reji_platformlari"] = _reji_varsayilan()


_reji_ilk_sablon()

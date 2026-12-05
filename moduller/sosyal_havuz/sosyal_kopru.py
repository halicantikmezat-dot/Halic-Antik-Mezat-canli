"""Çoklu sosyal kanal ve yorum köprüsü havuzu (`moduller/sosyal_havuz/sosyal_kopru.py`)."""

import json
import os
import re
import threading
import time
from datetime import datetime, timezone
from functools import wraps
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from flask import Blueprint, current_app, jsonify, request
from sqlalchemy import text

bp = Blueprint("sosyal_kopru_havuzu", __name__)

_PLATFORMLAR = {
    "tiktok": "TikTok",
    "instagram": "Instagram",
    "facebook": "Facebook",
    "youtube": "YouTube",
    "kick": "Kick",
    "twitch": "Twitch",
    "x": "X",
    "telegram": "Telegram",
}
_YAYINDAKI = "yayindaki"
_SEMA_HAZIR = False
_KONTROL = re.compile(r"[\x00-\x1f\x7f]")
_OZET_KILIT = threading.Lock()
_KOPRU_OZET_BELLEK = {"platformlar": {}, "sayilar": {}}


def aktif_kopru_ozeti():
    with _OZET_KILIT:
        return {
            "platformlar": dict(_KOPRU_OZET_BELLEK.get("platformlar") or {}),
            "sayilar": dict(_KOPRU_OZET_BELLEK.get("sayilar") or {}),
        }


_SATIR_ONBELLEK = {"zaman": 0.0, "satirlar": None}
_SATIR_ONBELLEK_KILIT = threading.Lock()
_SATIR_ONBELLEK_SN = 3.0
_SON_ETKINLIK_YAZILDI = {}
_SON_ETKINLIK_ARALIK = 15.0


def _onbellek_temizle():
    with _SATIR_ONBELLEK_KILIT:
        _SATIR_ONBELLEK["satirlar"] = None


def _satirlar_onbellekli():
    """Yorum yolunda her yorumda tüm kanal tablosunu okumamak için kısa süreli (3 sn) bellek kopyası.
    Yazma işlemleri `_ozet_senkronize` ile önbelleği hemen sıfırlar."""
    simdi = time.monotonic()
    with _SATIR_ONBELLEK_KILIT:
        onbellek = _SATIR_ONBELLEK["satirlar"]
        if onbellek is not None and simdi - _SATIR_ONBELLEK["zaman"] < _SATIR_ONBELLEK_SN:
            return onbellek
    taze = [dict(satir) for satir in _satirlar()]
    with _SATIR_ONBELLEK_KILIT:
        _SATIR_ONBELLEK["satirlar"] = taze
        _SATIR_ONBELLEK["zaman"] = time.monotonic()
    return taze


def _ozet_senkronize(satirlar=None, yayinla=False):
    _onbellek_temizle()
    if satirlar is None:
        satirlar = _satirlar()
    plat = {}
    sayilar = {}
    for satir in satirlar or []:
        if int(satir.get("aktif") or 0) != 1:
            continue
        p = str(satir.get("platform") or "").strip().lower()
        if not p:
            continue
        plat[p] = True
        sayilar[p] = int(sayilar.get(p) or 0) + 1
    with _OZET_KILIT:
        _KOPRU_OZET_BELLEK["platformlar"] = plat
        _KOPRU_OZET_BELLEK["sayilar"] = sayilar
    if yayinla:
        try:
            from moduller.sosyal_havuz.meta_ve_dinleyici import _olcum_yayinla

            _olcum_yayinla(True)
        except Exception:
            pass


def _db():
    eklenti = current_app.extensions.get("sqlalchemy")
    if eklenti is not None:
        return eklenti
    from moduller.cekirdek import db

    return db


def _dukkan_haritasi():
    ozel = current_app.config.get("SOSYAL_KOPRU_DUKKANLAR")
    if isinstance(ozel, dict) and ozel:
        return ozel
    from moduller.cekirdek import DUKKANLAR

    return DUKKANLAR


def _simdi():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _temiz_metin(ham, sinir):
    metin = _KONTROL.sub(" ", str(ham or ""))
    return " ".join(metin.split())[:sinir]


def hesap_anahtari(ham):
    kod = _temiz_metin(ham, 200).lstrip("@")
    return kod.casefold()


def etiket_metni(platform_adi, sayfa_adi=""):
    try:
        from moduller.sosyal_havuz.durum_deposu import kisa_rozet

        return kisa_rozet(platform_adi or sayfa_adi)
    except Exception:
        return "[WEB]"


def _semayi_hazirla():
    global _SEMA_HAZIR
    if _SEMA_HAZIR:
        return
    db = _db()
    uri = str(current_app.config.get("SQLALCHEMY_DATABASE_URI") or "")
    kimlik = "id INTEGER PRIMARY KEY AUTOINCREMENT" if "sqlite" in uri else "id SERIAL PRIMARY KEY"
    try:
        db.session.execute(
            text(
                f"""
                CREATE TABLE IF NOT EXISTS sosyal_kanallar (
                    {kimlik},
                    platform VARCHAR(32) NOT NULL,
                    sayfa_adi VARCHAR(120) NOT NULL,
                    hesap_kodu VARCHAR(200) NOT NULL,
                    hedef_dukkan VARCHAR(40) NOT NULL,
                    aktif INTEGER NOT NULL DEFAULT 0,
                    durum VARCHAR(40) NOT NULL DEFAULT 'durduruldu',
                    son_etkinlik VARCHAR(40),
                    olusturma_tarihi VARCHAR(40) NOT NULL
                )
                """
            )
        )
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    _SEMA_HAZIR = True


def _satirlar():
    _semayi_hazirla()
    return (
        _db()
        .session.execute(
            text(
                """
                SELECT id, platform, sayfa_adi, hesap_kodu, hedef_dukkan,
                       aktif, durum, son_etkinlik, olusturma_tarihi
                FROM sosyal_kanallar
                ORDER BY id ASC
                """
            )
        )
        .mappings()
        .all()
    )


def _kanal_bul(ham_kod, taze=False):
    aranan = hesap_anahtari(ham_kod)
    if not aranan:
        return None
    for satir in (_satirlar() if taze else _satirlar_onbellekli()):
        if hesap_anahtari(satir.get("hesap_kodu")) == aranan:
            return satir
    return None


def hesap_kayitli_mi(ham_kod):
    """Hesap, havuzda (sosyal_kanallar) aktif bir kanal olarak kayıtlı mı?"""
    aranan = hesap_anahtari(ham_kod)
    if not aranan:
        return False
    for satir in _satirlar_onbellekli():
        if hesap_anahtari(satir.get("hesap_kodu")) == aranan and int(satir.get("aktif") or 0) == 1:
            return True
    return False


def hesap_hedef_odasi(ham_kod, platform=""):
    aranan = hesap_anahtari(ham_kod)
    if not aranan:
        return ""
    platform_kodu = str(platform or "").strip().lower()
    adaylar = []
    for satir in _satirlar_onbellekli():
        if hesap_anahtari(satir.get("hesap_kodu")) != aranan:
            continue
        if int(satir.get("aktif") or 0) != 1:
            continue
        adaylar.append(satir)
    if platform_kodu:
        for satir in adaylar:
            if str(satir.get("platform") or "") == platform_kodu:
                return _oda_kodu(satir.get("hedef_dukkan")) or ""
    if len(adaylar) == 1:
        return _oda_kodu(adaylar[0].get("hedef_dukkan")) or ""
    return ""


def _dukkan_secenekleri():
    harita = _dukkan_haritasi()
    secenekler = [{"kod": _YAYINDAKI, "ad": "O An Yayındaki Dükkan"}]
    for kod, bilgi in harita.items():
        ad = str((bilgi or {}).get("ad") or kod)
        secenekler.append({"kod": str(kod), "ad": ad})
    return secenekler


def _hedef_gecerli(kod):
    temiz = str(kod or "").strip().lower()
    if temiz == _YAYINDAKI or temiz in _dukkan_haritasi():
        return temiz
    return ""


def _dukkan_adi(kod):
    if kod == _YAYINDAKI:
        return "O An Yayındaki Dükkan"
    bilgi = _dukkan_haritasi().get(kod) or {}
    return str(bilgi.get("ad") or kod or "")


def _kayit(satir):
    hedef = str(satir.get("hedef_dukkan") or "")
    aktif = int(satir.get("aktif") or 0) == 1
    return {
        "id": int(satir.get("id") or 0),
        "platform": satir.get("platform") or "",
        "platform_adi": _PLATFORMLAR.get(str(satir.get("platform") or ""), satir.get("platform") or ""),
        "sayfa_adi": satir.get("sayfa_adi") or "",
        "hesap_kodu": satir.get("hesap_kodu") or "",
        "hedef_dukkan": hedef,
        "hedef_adi": _dukkan_adi(hedef),
        "aktif": aktif,
        "durum": "canli" if aktif else "durduruldu",
        "son_etkinlik": satir.get("son_etkinlik") or "",
        "olusturma_tarihi": satir.get("olusturma_tarihi") or "",
    }


def meta_erisim_tokeni():
    return (os.environ.get("META_ACCESS_TOKEN") or os.environ.get("META_SYSTEM_USER_TOKEN") or "").strip()


def meta_hesap_yardimi(hesap_kodu):
    if not meta_erisim_tokeni():
        return None
    try:
        from moduller.sosyal_havuz.meta_ve_dinleyici import (
            meta_hesap_dogrula,
            meta_sayfa_tokeni,
            meta_yorumlari_cek,
        )

        if not meta_sayfa_tokeni(hesap_kodu):
            return {"hesap": None, "yorumlar": []}
        return {
            "hesap": meta_hesap_dogrula(hesap_kodu),
            "yorumlar": meta_yorumlari_cek(hesap_kodu),
        }
    except Exception as hata:
        print(f"[SOSYAL KOPRU] meta yardim atlandi: {hata}", flush=True)
        return None


def _meta_dogrulama_notu(platform, hesap):
    if str(platform or "") not in ("facebook", "instagram"):
        return ""
    paket = meta_hesap_yardimi(hesap)
    if paket is None:
        return ""
    if not paket.get("hesap"):
        return "Meta hesabı doğrulanamadı; webhook eşlemesi hesap kodu ile sürer."
    return ""


def _hesabi_yayina_al(kayit, rtmp_url, stream_key):
    notlar = []
    ad = str((kayit or {}).get("sayfa_adi") or "").strip()
    url = str(rtmp_url or "").strip()
    anahtar = str(stream_key or "").strip()
    try:
        from moduller.sosyal_havuz import yayin_hedefleri as havuz

        if url or anahtar:
            sonuc = havuz.hesabi_ac(ad, url, anahtar)
            if not sonuc.get("success"):
                notlar.append(str(sonuc.get("mesaj") or "RTMP eklenemedi."))
        elif ad:
            havuz.hesabi_dahil_ad(ad, True)
    except Exception as hata:
        notlar.append("RTMP havuzu atlandı.")
        print(f"[SOSYAL KOPRU] rtmp atlandi: {hata}", flush=True)
    try:
        from moduller.sosyal_havuz.reji_duvari import dinleyici_hedefini_ekle

        dinleyici_hedefini_ekle((kayit or {}).get("platform"), ad, (kayit or {}).get("hesap_kodu"))
    except Exception as hata:
        print(f"[SOSYAL KOPRU] dinleyici atlandi: {hata}", flush=True)
    try:
        from moduller.sosyal_havuz import orkestrator

        # Yayın kesin kapalıysa işçi/Chrome açma; yayın açılınca orkestratör gözetçisi aktif hesapları bağlar.
        if orkestrator.yayin_durumu() is not False:
            orkestrator.bos_slotu_doldur((kayit or {}).get("platform"), (kayit or {}).get("hesap_kodu"))
    except Exception as hata:
        print(f"[SOSYAL KOPRU] orkestrator atlandi: {hata}", flush=True)
    return notlar


def _hesabi_yayindan_cikar(kayit):
    ad = str((kayit or {}).get("sayfa_adi") or "").strip()
    try:
        from moduller.sosyal_havuz import yayin_hedefleri as havuz

        if ad:
            havuz.hesabi_dahil_ad(ad, False)
    except Exception as hata:
        print(f"[SOSYAL KOPRU] rtmp kapatma atlandi: {hata}", flush=True)
    try:
        from moduller.sosyal_havuz.reji_duvari import dinleyici_hedefini_kapat

        dinleyici_hedefini_kapat((kayit or {}).get("platform"), (kayit or {}).get("hesap_kodu"))
    except Exception as hata:
        print(f"[SOSYAL KOPRU] dinleyici kapatma atlandi: {hata}", flush=True)
    try:
        from moduller.sosyal_havuz import orkestrator

        orkestrator.hedefi_birak((kayit or {}).get("platform"), (kayit or {}).get("hesap_kodu"))
    except Exception as hata:
        print(f"[SOSYAL KOPRU] orkestrator kapatma atlandi: {hata}", flush=True)


def kanal_ekle(platform, sayfa_adi, hesap_kodu, hedef_dukkan, rtmp_url="", stream_key=""):
    platform_kodu = str(platform or "").strip().lower()
    if platform_kodu not in _PLATFORMLAR:
        return None, "Platform tanınmadı."
    ad = _temiz_metin(sayfa_adi, 120)
    kod = _temiz_metin(hesap_kodu, 200)
    if not ad:
        return None, "Sayfa görünen adı gerekli."
    if not hesap_anahtari(kod):
        return None, "Kullanıcı adı veya sayfa kodu gerekli."
    hedef = _hedef_gecerli(hedef_dukkan)
    if not hedef:
        return None, "Hedef dükkan tanınmadı."
    if _kanal_bul(kod, taze=True) is not None:
        return None, "Bu sayfa kodu zaten kayıtlı."
    db = _db()
    olusan = _simdi()
    satir = db.session.execute(
        text(
            """
            INSERT INTO sosyal_kanallar
                (platform, sayfa_adi, hesap_kodu, hedef_dukkan, aktif, durum, son_etkinlik, olusturma_tarihi)
            VALUES
                (:platform, :sayfa_adi, :hesap_kodu, :hedef_dukkan, 1, 'canli', '', :olusturma)
            RETURNING id, platform, sayfa_adi, hesap_kodu, hedef_dukkan, aktif, durum, son_etkinlik, olusturma_tarihi
            """
        ),
        {
            "platform": platform_kodu,
            "sayfa_adi": ad,
            "hesap_kodu": kod,
            "hedef_dukkan": hedef,
            "olusturma": olusan,
        },
    ).mappings().first()
    db.session.commit()
    kayit = _kayit(satir)
    notlar = _hesabi_yayina_al(kayit, rtmp_url, stream_key)
    meta_not = _meta_dogrulama_notu(platform_kodu, kod)
    if meta_not:
        notlar.append(meta_not)
    if notlar:
        kayit["uyari"] = " ".join(notlar)
    _ozet_senkronize(yayinla=True)
    return kayit, ""


def kanal_durumu(kanal_id, aktif):
    db = _db()
    bayrak = 1 if aktif else 0
    durum = "canli" if aktif else "durduruldu"
    sonuc = db.session.execute(
        text("UPDATE sosyal_kanallar SET aktif = :aktif, durum = :durum WHERE id = :id"),
        {"aktif": bayrak, "durum": durum, "id": int(kanal_id)},
    )
    db.session.commit()
    oldu = int(sonuc.rowcount or 0) > 0
    if oldu:
        satirlar = _satirlar()
        satir = next((a for a in satirlar if int(a.get("id") or 0) == int(kanal_id)), None)
        if satir is not None:
            kayit = _kayit(satir)
            if aktif:
                _hesabi_yayina_al(kayit, "", "")
            else:
                _hesabi_yayindan_cikar(kayit)
        _ozet_senkronize(satirlar, yayinla=True)
    return oldu


def _tum_kanallari_yaz(aktif):
    db = _db()
    db.session.execute(
        text("UPDATE sosyal_kanallar SET aktif = :aktif, durum = :durum"),
        {"aktif": 1 if aktif else 0, "durum": "canli" if aktif else "durduruldu"},
    )
    db.session.commit()
    _ozet_senkronize(yayinla=True)


def _tum_kanallari_uygula(aktif):
    for satir in _satirlar():
        try:
            kayit = _kayit(satir)
            if aktif:
                _hesabi_yayina_al(kayit, "", "")
            else:
                _hesabi_yayindan_cikar(kayit)
        except Exception as hata:
            print(f"[SOSYAL KOPRU] kanal izole: {hata}", flush=True)


def tum_kanallar(aktif):
    _tum_kanallari_yaz(aktif)
    _tum_kanallari_uygula(aktif)


def kanal_sil(kanal_id):
    db = _db()
    satir = next((a for a in _satirlar() if int(a.get("id") or 0) == int(kanal_id)), None)
    sonuc = db.session.execute(text("DELETE FROM sosyal_kanallar WHERE id = :id"), {"id": int(kanal_id)})
    db.session.commit()
    oldu = int(sonuc.rowcount or 0) > 0
    if oldu and satir is not None:
        _hesabi_yayindan_cikar(_kayit(satir))
    if oldu:
        _ozet_senkronize(yayinla=True)
    return oldu


def _yayindaki_kod():
    try:
        from moduller.sosyal_havuz.canli_durum_ve_pey import aktif_dukkan_hafif

        return aktif_dukkan_hafif().strip().lower()
    except Exception as hata:
        print(f"[SOSYAL KOPRU] yayindaki dukkan okunamadi: {hata}", flush=True)
        return ""


def _oda_kodu(hedef):
    return _yayindaki_kod() if str(hedef or "") == _YAYINDAKI else str(hedef or "").strip().lower()


def _yorum_alanlari(veri):
    govde = veri if isinstance(veri, dict) else {}
    hesap = govde.get("hesap_kodu") or govde.get("sayfa_kodu") or govde.get("page_id") or ""
    kullanici = govde.get("kullanici") or govde.get("username") or govde.get("user") or ""
    mesaj = govde.get("mesaj")
    if mesaj is None:
        mesaj = govde.get("message")
    if mesaj is None:
        mesaj = govde.get("comment")
    if mesaj is None:
        mesaj = govde.get("text")
    if isinstance(mesaj, dict):
        if not kullanici:
            kullanici = mesaj.get("kullanici") or mesaj.get("username") or mesaj.get("user") or ""
        mesaj = mesaj.get("mesaj") or mesaj.get("message") or mesaj.get("text") or mesaj.get("comment") or ""
    return hesap, kullanici, mesaj


def _son_etkinlik(kanal_id):
    # Yorum başına DB yazımı yerine kanal başına en fazla 15 sn'de bir güncelle.
    anahtar = int(kanal_id)
    son = _SON_ETKINLIK_YAZILDI.get(anahtar)
    if son is not None and time.monotonic() - son < _SON_ETKINLIK_ARALIK:
        return
    db = _db()
    db.session.execute(
        text("UPDATE sosyal_kanallar SET son_etkinlik = :an WHERE id = :id"),
        {"an": _simdi(), "id": anahtar},
    )
    db.session.commit()
    _SON_ETKINLIK_YAZILDI[anahtar] = time.monotonic()


def _sohbete_yaz(oda, platform_adi, sayfa_adi, kullanici, mesaj):
    socketio = current_app.extensions.get("socketio")
    if socketio is None:
        return False
    etiket = etiket_metni(platform_adi, sayfa_adi)
    socketio.emit(
        "yeni_canli_yorum",
        {
            "platform": platform_adi,
            "kullanici": kullanici,
            "mesaj": mesaj,
            "zaman": datetime.now().strftime("%H:%M:%S"),
            "dukkan": oda,
            "havuz": True,
            "rozet": etiket,
        },
        room=oda,
    )
    return True


def coklu_yorum_isle(veri):
    hesap, kullanici, mesaj = _yorum_alanlari(veri)
    kanal = _kanal_bul(hesap)
    if kanal is None:
        return {"success": False, "kod": 404, "mesaj": "Kanal bulunamadı."}
    if int(kanal.get("aktif") or 0) != 1:
        return {"success": False, "kod": 409, "mesaj": "Kanal durdurulmuş."}
    ad = _temiz_metin(kullanici, 80) or "İzleyici"
    metin = _temiz_metin(mesaj, 500)
    if not metin:
        return {"success": False, "kod": 400, "mesaj": "Boş yorum işlenmez."}
    oda = _oda_kodu(kanal.get("hedef_dukkan"))
    if not oda:
        return {"success": False, "kod": 409, "mesaj": "Aktif canlı yayın yok."}
    platform_kodu = str(kanal.get("platform") or "")
    platform_adi = _PLATFORMLAR.get(platform_kodu, platform_kodu)
    if current_app.extensions.get("socketio") is None:
        return {"success": False, "kod": 503, "mesaj": "Sohbet hattı hazır değil."}
    from moduller.sosyal_havuz.canli_durum_ve_pey import havuz_yorumu_isle

    sonuc = havuz_yorumu_isle(
        oda,
        platform_kodu,
        ad,
        metin,
        yerel_kopru=True,
        hedef_zorunlu=True,
    )
    if not sonuc.get("success"):
        return {
            "success": False,
            "kod": int(sonuc.get("kod") or 400),
            "mesaj": sonuc.get("mesaj") or "Yorum işlenemedi.",
        }
    if sonuc.get("tip") == "mukerrer":
        return {"success": True, "kod": 200, "tip": "mukerrer", "dukkan": oda, "mesaj": "Mükerrer yorum yutuldu."}
    try:
        _son_etkinlik(kanal.get("id"))
    except Exception as hata:
        print(f"[SOSYAL KOPRU] son etkinlik yazilamadi: {hata}", flush=True)
        try:
            _db().session.rollback()
        except Exception:
            pass
    return {
        "success": True,
        "kod": 200,
        "tip": sonuc.get("tip") or "yorum",
        "pey": bool(sonuc.get("pey")),
        "tutar": sonuc.get("tutar"),
        "dukkan": sonuc.get("dukkan") or oda,
        "kanal_id": int(kanal.get("id") or 0),
        "rozet": etiket_metni(platform_adi, kanal.get("sayfa_adi") or ""),
    }


def _yonetici(fn):
    @wraps(fn)
    def sarmal(*args, **kwargs):
        from moduller.cekirdek import admin_required

        return admin_required(fn)(*args, **kwargs)

    return sarmal


def havuz_api_url():
    adres = (os.environ.get("HAVUZ_API_URL") or "").strip().rstrip("/")
    return adres if (adres.startswith("http://") or adres.startswith("https://")) else ""


def _webhook_adresi():
    uzak = havuz_api_url()
    return (uzak + "/api/canli_havuz/coklu_yorum") if uzak else (request.host_url.rstrip("/") + "/api/canli_havuz/coklu_yorum")


def _havuza_ilet(adres, veri):
    govde = json.dumps(veri if isinstance(veri, dict) else {}, ensure_ascii=False).encode("utf-8")
    baslik = {"Content-Type": "application/json"}
    token = (os.environ.get("ENTEGRASYON_TOKEN") or "").strip()
    if token:
        baslik["X-Entegrasyon-Token"] = token
    sir = (os.environ.get("WEBHOOK_SECRET") or "").strip()
    if sir:
        baslik["X-Webhook-Secret"] = sir
    istek = Request(adres, data=govde, headers=baslik, method="POST")
    try:
        with urlopen(istek, timeout=3) as yanit:
            ham = yanit.read().decode("utf-8", "replace")
            kod = int(getattr(yanit, "status", 200) or 200)
    except HTTPError as hata:
        ham = hata.read().decode("utf-8", "replace")
        kod = int(hata.code or 502)
    except Exception as hata:
        print(f"[SOSYAL KOPRU] uzak havuz atlandi: {hata}", flush=True)
        return jsonify({"success": False, "mesaj": "Uzak havuza iletilemedi."}), 502
    try:
        paket = json.loads(ham) if ham else {"success": True}
    except Exception:
        paket = {"success": kod < 400, "mesaj": ham[:240]}
    if not isinstance(paket, dict):
        paket = {"success": kod < 400}
    return jsonify(paket), kod


def _panel_govdesi():
    satirlar = _satirlar()
    _ozet_senkronize(satirlar, yayinla=False)
    dinleyiciler = {}
    try:
        from moduller.sosyal_havuz.meta_ve_dinleyici import _dinleyici_ozet

        dinleyiciler = _dinleyici_ozet()
    except Exception:
        dinleyiciler = {}
    return {
        "success": True,
        "kanallar": [_kayit(satir) for satir in satirlar],
        "dukkanlar": _dukkan_secenekleri(),
        "platformlar": [{"kod": kod, "ad": ad} for kod, ad in _PLATFORMLAR.items()],
        "webhook_url": _webhook_adresi(),
        "dinleyiciler": dinleyiciler,
    }


@bp.record_once
def _kayitta_hazirla(state):
    try:
        with state.app.app_context():
            _semayi_hazirla()
            _ozet_senkronize(yayinla=False)
        print("[SOSYAL KOPRU] coklu kanal havuzu hazir", flush=True)
    except Exception as hata:
        print(f"[SOSYAL KOPRU] tablo atlandi: {hata}", flush=True)


@bp.route("/admin/sosyal-kopru/durum", methods=["GET"])
@_yonetici
def durum():
    try:
        return jsonify(_panel_govdesi())
    except Exception:
        try:
            _db().session.rollback()
        except Exception:
            pass
        return jsonify({"success": False, "mesaj": "Kanal listesi okunamadı."}), 500


@bp.route("/admin/sosyal-kopru/ekle", methods=["POST"])
@_yonetici
def ekle():
    veri = request.get_json(silent=True) or {}
    try:
        kayit, hata = kanal_ekle(
            veri.get("platform"),
            veri.get("sayfa_adi"),
            veri.get("hesap_kodu"),
            veri.get("hedef_dukkan"),
            veri.get("rtmp_url") or "",
            veri.get("stream_key") or veri.get("yayin_anahtari") or "",
        )
    except Exception as hata:
        try:
            _db().session.rollback()
        except Exception:
            pass
        print(f"[SOSYAL KOPRU] ekleme hatasi: {hata}", flush=True)
        return jsonify({"success": False, "mesaj": "Kanal kaydedilemedi."}), 500
    if kayit is None:
        return jsonify({"success": False, "mesaj": hata}), 400
    mesaj = "Sayfa eklendi ve yayına alındı."
    if kayit.get("uyari"):
        mesaj = "Sayfa eklendi. " + str(kayit.get("uyari"))
    return jsonify({"success": True, "kanal": kayit, "mesaj": mesaj})


@bp.route("/admin/sosyal-kopru/durum-ayarla", methods=["POST"])
@_yonetici
def durum_ayarla():
    veri = request.get_json(silent=True) or {}
    try:
        kanal_id = int(veri.get("id"))
    except (TypeError, ValueError):
        return jsonify({"success": False, "mesaj": "Kanal bulunamadı."}), 404
    aktif = bool(veri.get("aktif"))
    try:
        if not kanal_durumu(kanal_id, aktif):
            return jsonify({"success": False, "mesaj": "Kanal bulunamadı."}), 404
    except Exception as hata:
        try:
            _db().session.rollback()
        except Exception:
            pass
        print(f"[SOSYAL KOPRU] durum hatasi: {hata}", flush=True)
        return jsonify({"success": False, "mesaj": "Durum güncellenemedi."}), 500
    return jsonify({"success": True, "mesaj": "Kanal başlatıldı." if aktif else "Kanal durduruldu."})


@bp.route("/admin/sosyal-kopru/tumunu-baslat", methods=["POST"])
@_yonetici
def tumunu_baslat():
    try:
        _tum_kanallari_yaz(True)
    except Exception as hata:
        try:
            _db().session.rollback()
        except Exception:
            pass
        print(f"[SOSYAL KOPRU] toplu baslatma hatasi: {hata}", flush=True)
        return jsonify({"success": False, "mesaj": "Kanallar başlatılamadı."}), 500
    from hata_izolasyonu import arkaplanda

    uygulama = current_app._get_current_object()

    def _baslat_isi():
        with uygulama.app_context():
            try:
                _tum_kanallari_uygula(True)
            finally:
                try:
                    _db().session.remove()
                except Exception:
                    pass

    arkaplanda("kopru-baslat", _baslat_isi)
    return jsonify({"success": True, "mesaj": "Kanallar arka planda başlatılıyor."})


@bp.route("/admin/sosyal-kopru/tumunu-durdur", methods=["POST"])
@_yonetici
def tumunu_durdur():
    try:
        _tum_kanallari_yaz(False)
    except Exception as hata:
        try:
            _db().session.rollback()
        except Exception:
            pass
        print(f"[SOSYAL KOPRU] toplu durdurma hatasi: {hata}", flush=True)
        return jsonify({"success": False, "mesaj": "Kanallar durdurulamadı."}), 500
    from hata_izolasyonu import arkaplanda

    uygulama = current_app._get_current_object()

    def _durdur_isi():
        with uygulama.app_context():
            try:
                _tum_kanallari_uygula(False)
            finally:
                try:
                    _db().session.remove()
                except Exception:
                    pass

    arkaplanda("kopru-durdur", _durdur_isi)
    return jsonify({"success": True, "mesaj": "Kanallar arka planda durduruluyor."})


@bp.route("/admin/sosyal-kopru/sil", methods=["POST"])
@_yonetici
def sil():
    veri = request.get_json(silent=True) or {}
    try:
        kanal_id = int(veri.get("id"))
    except (TypeError, ValueError):
        return jsonify({"success": False, "mesaj": "Kanal bulunamadı."}), 404
    try:
        if not kanal_sil(kanal_id):
            return jsonify({"success": False, "mesaj": "Kanal bulunamadı."}), 404
    except Exception as hata:
        try:
            _db().session.rollback()
        except Exception:
            pass
        print(f"[SOSYAL KOPRU] silme hatasi: {hata}", flush=True)
        return jsonify({"success": False, "mesaj": "Kanal silinemedi."}), 500
    return jsonify({"success": True, "mesaj": "Kanal silindi."})


@bp.route("/api/canli_havuz/coklu_yorum", methods=["POST"])
def coklu_yorum():
    veri = request.get_json(silent=True) or {}
    try:
        from moduller.sosyal_havuz.meta_ve_dinleyici import webhook_kabul
    except Exception:
        webhook_kabul = None
    if not callable(webhook_kabul) or not webhook_kabul(veri):
        return jsonify({"success": False, "mesaj": "Webhook anahtarı veya oturum gerekli."}), 401
    uzak = havuz_api_url()
    yerel = request.host_url.rstrip("/").lower()
    if uzak and yerel != uzak.lower():
        return _havuza_ilet(uzak + "/api/canli_havuz/coklu_yorum", veri)
    try:
        sonuc = coklu_yorum_isle(veri)
    except Exception as hata:
        try:
            _db().session.rollback()
        except Exception:
            pass
        print(f"[SOSYAL KOPRU] yorum hatasi: {hata}", flush=True)
        return jsonify({"success": False, "mesaj": "Yorum işlenemedi."}), 500
    kod = int(sonuc.get("kod") or (200 if sonuc.get("success") else 400))
    govde = {anahtar: deger for anahtar, deger in sonuc.items() if anahtar != "kod"}
    return jsonify(govde), kod

"""Dinleyici kapısı. Şalter kapalıysa veya şema hazır değilse eski akışa bırakır."""

import json
import re

from moduller.sosyal_uyelik_kilidi import depo

_ALIM = ("hemen al", "hemenal", "aldım", "aldim", "aldık", "aldik", "benim")
_KOD_RE = re.compile(r"(?<![A-Z0-9])([A-HJ-NP-Z2-9]{5})(?![A-Z0-9])")
_TUTAR_COZ = None
_TUTAR_BAKILDI = False


def _tutar_cozucu():
    global _TUTAR_COZ, _TUTAR_BAKILDI
    if not _TUTAR_BAKILDI:
        _TUTAR_BAKILDI = True
        try:
            from moduller.sosyal_havuz.canli_durum_ve_pey import yorumdan_pey_coz

            _TUTAR_COZ = yorumdan_pey_coz
        except Exception:
            _TUTAR_COZ = None
    return _TUTAR_COZ


def _kaba_tutar(mesaj):
    adaylar = re.findall(r"(?<!\d)(\d{2,7})(?!\d)", str(mesaj or ""))
    if not adaylar:
        return None
    try:
        deger = float(adaylar[-1])
    except ValueError:
        return None
    return deger if deger > 0 else None


def _pey_tutari(mesaj):
    coz = _tutar_cozucu()
    if coz is not None:
        try:
            deger = coz(mesaj)
        except Exception:
            deger = None
        try:
            sayi = float(deger) if deger else 0
        except (TypeError, ValueError):
            sayi = 0
        if sayi > 0:
            return sayi
    return _kaba_tutar(mesaj)


def kodlari_ayikla(mesaj):
    ham = str(mesaj or "").upper()
    bulunan = []
    for aday in _KOD_RE.findall(ham):
        if depo.kod_gecerli_mi(aday):
            bulunan.append(aday)
    return bulunan


def alim_mi(mesaj):
    kucuk = str(mesaj or "").casefold()
    return any(parca in kucuk for parca in _ALIM)


def _kod_disi_tutar(mesaj, kodlar):
    kalan = str(mesaj or "")
    for kod in kodlar:
        kalan = re.sub(re.escape(kod), " ", kalan, flags=re.IGNORECASE)
    return _pey_tutari(kalan)


def _eski():
    return {"dur": "eski"}


OZEL_ODA = "diger"


def ozel_oda_kapsaminda_mi(dukkan):
    """Kilit yalnızca Özel Oda (Diğer) canlı yayını açıkken çalışır."""
    if str(dukkan or "").strip().lower() != OZEL_ODA:
        return False
    try:
        from moduller.sosyal_havuz.canli_durum_ve_pey import ozel_yayin_acik_mi

        return bool(ozel_yayin_acik_mi())
    except Exception:
        return False


def havuz_karari(platform, nick, mesaj, dukkan=""):
    """Eşleşme varsa üye kimliğini, yoksa sessiz reddi döndürür."""
    if not ozel_oda_kapsaminda_mi(dukkan):
        return _eski()
    if not depo.kilit_aktif_mi() or not depo.sema_hazir_mi():
        return _eski()
    anahtar = depo.platform_anahtari(platform)
    if not anahtar:
        return _eski()
    kodlar = kodlari_ayikla(mesaj)
    for kod in kodlar:
        try:
            depo.bagla_nik(anahtar, nick, kod)
        except Exception:
            try:
                from moduller.cekirdek import db

                db.session.rollback()
            except Exception:
                pass
    if alim_mi(mesaj):
        uye = depo.uye_bul(anahtar, nick)
        if not uye:
            depo.deneme_yaz(anahtar, nick, mesaj, dukkan)
            return {"dur": "sessiz"}
        return {"dur": "hemen_al", "uye_id": uye["id"], "ad": uye["ad"]}
    tutar = _kod_disi_tutar(mesaj, kodlar)
    if tutar:
        uye = depo.uye_bul(anahtar, nick)
        if not uye:
            depo.deneme_yaz(anahtar, nick, mesaj, dukkan)
            return {"dur": "sessiz", "tutar": tutar}
        return {"dur": "pey", "uye_id": uye["id"], "ad": uye["ad"], "tutar": tutar}
    if kodlar:
        return {"dur": "baglandi"}
    return _eski()


def satis_karari(platform, nick, dukkan=""):
    if not ozel_oda_kapsaminda_mi(dukkan):
        return _eski()
    if not depo.kilit_aktif_mi() or not depo.sema_hazir_mi():
        return _eski()
    anahtar = depo.platform_anahtari(platform)
    if not anahtar:
        return _eski()
    uye = depo.uye_bul(anahtar, nick)
    if not uye:
        depo.deneme_yaz(anahtar, nick, "hemen al", dukkan)
        return {"dur": "sessiz"}
    return {"dur": "hemen_al", "uye_id": uye["id"], "ad": uye["ad"]}


def hemen_al_ilet(platform, nick):
    """Mevcut hemen-al satış kapısını, eşleşen nik için yeniden çağırır."""
    from moduller.cekirdek import app
    from moduller.yayin_koprusu.canli_rotalar import api_hemen_al_tetikle

    govde = json.dumps({"platform": platform, "username": nick, "mesaj": "hemen al"})
    with app.test_request_context(
        "/api/hemen-al-tetikle",
        method="POST",
        data=govde,
        content_type="application/json",
    ):
        return api_hemen_al_tetikle()

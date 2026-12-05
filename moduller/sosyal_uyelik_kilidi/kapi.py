"""Dinleyici kapısı. Şalter kapalıysa eski akışa bırakır.

Özel Oda yayını ve kilit açıkken şema yoksa veya kapı hata verirse
kayıtsız pey yazılmaz; karar sessiz kalır.
"""

import json
import re

from moduller.sosyal_uyelik_kilidi import depo
from moduller.sosyal_uyelik_kilidi.tekil_pey import yalin_alim_mi
_KOD_RE = re.compile(r"(?<![A-Z0-9])([A-HJ-NP-Z2-9]{5})(?![A-Z0-9])")
_TUTAR_COZ = None
_TUTAR_BAKILDI = False
_YAZILI_COZ = None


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


def _yazili_tutar_cozucu():
    """Havuzla aynı yazı çözücü. '5 bin' ve 'beş bin' kapıda rakamlı pey gibi görünür."""
    global _YAZILI_COZ
    if callable(_YAZILI_COZ):
        return _YAZILI_COZ
    try:
        from moduller.sosyal_havuz.canli_durum_ve_pey import D

        aday = getattr(D, "tutar_coz", None)
        if callable(aday):
            _YAZILI_COZ = aday
            return _YAZILI_COZ
    except Exception:
        pass
    try:
        from moduller.yayin_koprusu.mezat_motoru import turkce_tutar_coz

        _YAZILI_COZ = turkce_tutar_coz
    except Exception:
        return None
    return _YAZILI_COZ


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
            deger = coz(mesaj, _yazili_tutar_cozucu())
        except TypeError:
            try:
                deger = coz(mesaj)
            except Exception:
                deger = None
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
    return yalin_alim_mi(mesaj)


def _kod_disi_tutar(mesaj, kodlar):
    kalan = str(mesaj or "")
    for kod in kodlar:
        kalan = re.sub(re.escape(kod), " ", kalan, flags=re.IGNORECASE)
    return _pey_tutari(kalan)


def _eski():
    return {"dur": "eski"}


def _sessiz(tutar=None):
    paket = {"dur": "sessiz"}
    if tutar:
        paket["tutar"] = tutar
    return paket


OZEL_ODA = "diger"


def _baglanti_onayi_yayinla(dukkan, kod):
    """Yalnızca taze eşleşmede, yalnızca Özel Oda sohbetine kısa onay bırakır."""
    if str(dukkan or "").strip().lower() != OZEL_ODA or not kod:
        return
    metin = f"✅ [{kod}] Üye hesabı bağlandı — artık pey verebilirsiniz"
    try:
        import time

        from moduller.sosyal_havuz.canli_durum_ve_pey import D

        if D.socketio is None:
            return
        paket = {
            "platform": "Sistem",
            "kullanici": "Sistem",
            "mesaj": metin,
            "zaman": time.strftime("%H:%M:%S"),
            "dukkan": OZEL_ODA,
            "havuz": True,
            "tur": "baglanti",
            "bant": False,
            "rozet": "BAĞ",
        }
        D.socketio.emit("yeni_canli_yorum", paket, room=OZEL_ODA)
        D.socketio.emit("yeni_canli_yorum", paket, room="admin_room")
    except Exception:
        pass


def ozel_oda_kapsaminda_mi(dukkan):
    """Kilit yalnızca Özel Oda (Diğer) canlı yayını açıkken çalışır."""
    if str(dukkan or "").strip().lower() != OZEL_ODA:
        return False
    try:
        from moduller.sosyal_havuz.canli_durum_ve_pey import ozel_yayin_acik_mi

        return bool(ozel_yayin_acik_mi())
    except Exception:
        return True


def _uye_ya_da_sessiz(anahtar, nick, yedek_nik, mesaj, dukkan, tutar=None):
    uye = depo.uye_bul(anahtar, nick, yedek_nik)
    if not uye:
        depo.deneme_yaz(anahtar, nick, mesaj, dukkan)
        paket = {"dur": "sessiz"}
        if tutar:
            paket["tutar"] = tutar
        return paket
    return uye


def _kilitsiz_karar(mesaj):
    """Şema hazır değil veya kapı hata verdi: yalnızca pey/alım/kod içeren mesaj sessiz kalır.

    Düz yorum eski akışla (kutuya düşen) devam eder; kilit sadece pey ve alımı durdurur.
    """
    try:
        if kodlari_ayikla(mesaj) or alim_mi(mesaj) or _pey_tutari(mesaj):
            return _sessiz()
        return _eski()
    except Exception:
        return _sessiz()


def havuz_karari(platform, nick, mesaj, dukkan="", yedek_nik=""):
    """Eşleşme varsa üye kimliğini, yoksa sessiz reddi döndürür."""
    if not ozel_oda_kapsaminda_mi(dukkan):
        return _eski()
    if not depo.kilit_aktif_mi():
        return _eski()
    if not depo.sema_hazir_mi():
        try:
            depo.arka_planda_hazirla()
        except Exception:
            pass
        return _kilitsiz_karar(mesaj)
    try:
        return _havuz_karari_kilitli(platform, nick, mesaj, dukkan, yedek_nik)
    except Exception:
        return _kilitsiz_karar(mesaj)


def _havuz_karari_kilitli(platform, nick, mesaj, dukkan="", yedek_nik=""):
    kodlar = kodlari_ayikla(mesaj)
    tutar = _kod_disi_tutar(mesaj, kodlar)
    anahtar = depo.platform_anahtari(platform)
    if not anahtar:
        if tutar or alim_mi(mesaj):
            depo.deneme_yaz(platform, nick, mesaj, dukkan)
            paket = {"dur": "sessiz"}
            if tutar:
                paket["tutar"] = tutar
            return paket
        return _eski()
    baglanan_kod = ""
    for kod in kodlar:
        try:
            sonuc = depo.bagla_nik(anahtar, nick, kod)
        except Exception:
            try:
                from moduller.cekirdek import db

                db.session.rollback()
            except Exception:
                pass
            sonuc = None
        if isinstance(sonuc, dict) and sonuc.get("oldu") and sonuc.get("neden") == "Nik bağlandı.":
            baglanan_kod = depo.norm_kod(kod) or str(kod or "")
    if baglanan_kod:
        _baglanti_onayi_yayinla(dukkan, baglanan_kod)
    if tutar:
        bulunan = _uye_ya_da_sessiz(anahtar, nick, yedek_nik, mesaj, dukkan, tutar)
        if bulunan.get("dur") == "sessiz":
            return bulunan
        return {"dur": "pey", "uye_id": bulunan["id"], "ad": bulunan["ad"], "tutar": tutar}
    if alim_mi(mesaj):
        bulunan = _uye_ya_da_sessiz(anahtar, nick, yedek_nik, mesaj, dukkan)
        if bulunan.get("dur") == "sessiz":
            return bulunan
        return {"dur": "hemen_al", "uye_id": bulunan["id"], "ad": bulunan["ad"]}
    if kodlar:
        return {"dur": "baglandi"}
    return _eski()


def satis_karari(platform, nick, dukkan="", yedek_nik=""):
    if not ozel_oda_kapsaminda_mi(dukkan):
        return _eski()
    if not depo.kilit_aktif_mi():
        return _eski()
    if not depo.sema_hazir_mi():
        return _sessiz()
    try:
        return _satis_karari_kilitli(platform, nick, dukkan, yedek_nik)
    except Exception:
        return _sessiz()


def _satis_karari_kilitli(platform, nick, dukkan="", yedek_nik=""):
    anahtar = depo.platform_anahtari(platform)
    if not anahtar:
        depo.deneme_yaz(platform, nick, "hemen al", dukkan)
        return {"dur": "sessiz"}
    uye = depo.uye_bul(anahtar, nick, yedek_nik)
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

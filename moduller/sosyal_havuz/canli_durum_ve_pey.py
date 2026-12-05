"""Canlı yayın durum/kontrol API'si, ortak yorum/pey akışı ve VDS-izole yayın kapısı.

NOT: Render üzerinde ASLA yerel FFmpeg süreci açılmaz ve Render başlarken VDS kapatılmaz.
"""

import os
import re
import threading
import time
from datetime import datetime, timezone

from flask import Response, jsonify, request, session

from moduller.sosyal_havuz import durum_deposu as D
from moduller.sosyal_havuz import kalici_depo_ve_push as K
from moduller.sosyal_havuz import meta_ve_dinleyici as M
from moduller.sosyal_havuz import reji_duvari as R
from moduller.sosyal_havuz import yayin_hedefleri as YH


def _yonetici_mi():
    try:
        return session.get("is_admin") is True and session.get("admin_2fa_ok") is True
    except Exception:
        return False


def _os_isci(fn, ad):
    def _sar():
        try:
            fn()
        except Exception as hata:
            print(f"[CANLI YAYIN] {ad}: {hata}", flush=True)

    try:
        from gevent.monkey import get_original

        Thread = get_original("threading", "Thread")
    except Exception:
        Thread = threading.Thread
    Thread(target=_sar, name=ad, daemon=True).start()


def _hub_isci(fn, ad):
    def _sar():
        try:
            fn()
        except Exception as hata:
            print(f"[CANLI YAYIN] {ad}: {hata}", flush=True)

    try:
        import gevent

        gevent.spawn(_sar)
    except Exception:
        _os_isci(_sar, ad)


def _komut_nesli_al():
    with D.KILIT:
        D.KOMUT_NESLI += 1
        return D.KOMUT_NESLI


def _komut_guncel(nesil):
    with D.KILIT:
        return int(D.KOMUT_NESLI) == int(nesil or 0)


def aktif_dukkan_hafif():
    """Yorum başına JSON kopyası (D.kopya) yerine yalnızca aktif dükkan kodunu kilit altında okur."""
    with D.KILIT:
        return str(D.BELLEK.get("aktif_dukkan") or "")


def _sade_dukkan_adi(ham):
    kat = str(ham or "").strip().lower()
    for eski, yeni in (("ı", "i"), ("ş", "s"), ("ğ", "g"), ("ü", "u"), ("ö", "o"), ("ç", "c")):
        kat = kat.replace(eski, yeni)
    temiz = []
    cizgi = False
    for harf in kat:
        if ("a" <= harf <= "z") or ("0" <= harf <= "9"):
            temiz.append(harf)
            cizgi = False
        elif not cizgi:
            temiz.append("-")
            cizgi = True
    return "".join(temiz).strip("-")


def _dukkan_kodu(ham):
    if _sade_dukkan_adi(ham) in ("diger", "dukkan-diger", "diger-her-sey", "her-sey"):
        return D.SABIT_CANLI_DUKKAN
    if D.dukkan_dogrula is None:
        return ""
    try:
        kod = D.dukkan_dogrula(ham)
    except Exception:
        return ""
    if not kod or kod not in D.dukkanlar:
        return ""
    gelen = str(ham or "").strip().lower()
    if not gelen or gelen not in D.dukkanlar:
        return ""
    return kod


def _hedef_dukkan(istenen):
    kod = _dukkan_kodu(istenen) if str(istenen or "").strip() else ""
    if kod:
        return kod
    return aktif_dukkan_hafif()


def _platform_coz(ham):
    temiz = str(ham or "").strip().strip("[]").strip().lower()
    return D.PLATFORM_AD.get(temiz)


def _duyuru_hazir(kayit, kod):
    ozel = str((kayit or {}).get("duyuru_metni") or "").strip()
    ad = D.dukkan_adi(kod)
    link = D.SITE + "/?dukkan=" + (kod or D.SABIT_CANLI_DUKKAN)
    if ozel:
        return ozel.replace("{dukkan_adi}", ad).replace("{dukkan}", kod or "").replace("{link}", link)
    return (
        "🔴 CANLI MEZAT BAŞLADI! "
        + ad
        + " Dükkanında Şu An Canlı Yayın Var — Hemen Katıl\n"
        + link
        + "\nPey vermek için sohbete yalnızca tutarı yazın."
    )


def _stream_key_maskele(deger):
    metin = str(deger or "").strip()
    if not metin:
        return ""
    if len(metin) <= 8:
        return "****"
    return "****" + metin[-4:]


def _maskeli_anahtar_mi(deger):
    metin = str(deger or "").strip()
    return metin.startswith("****")


def _ayarlar_paketi():
    kayit = D.kopya()
    kod = str(kayit.get("aktif_dukkan") or "")
    ham_anahtar = kayit.get("restream_stream_key") or ""
    return {
        "kanallar": M._kanallar(kayit),
        "webhook_url": kayit.get("webhook_url") or "",
        "webhook_env": bool(D.guvenli_url(os.environ.get("MAKE_N8N_WEBHOOK_URL") or "")),
        "duyuru_metni": kayit.get("duyuru_metni") or "",
        "duyuru_hazir": _duyuru_hazir(kayit, kod or D.SABIT_CANLI_DUKKAN),
        "taslaklar": kayit.get("taslaklar") or {},
        "restream_rtmp_url": kayit.get("restream_rtmp_url") or "",
        "restream_stream_key": _stream_key_maskele(ham_anahtar),
        "restream_stream_key_tanimli": bool(str(ham_anahtar).strip()),
        "restream_video_id": kayit.get("restream_video_id") or "",
        "restream_audio_id": kayit.get("restream_audio_id") or "",
        "restream_imza": D.restream_imza(kayit),
        "reji_platformlari": R._reji_listesi_temizle(kayit.get("reji_platformlari") or []),
    }


def _mutlak(yol):
    adres = str(yol or "").strip()
    if not adres:
        return D.SITE + "/static/img/varsayilan_urun.png"
    if adres.startswith("http://") or adres.startswith("https://"):
        return adres
    if not adres.startswith("/"):
        adres = "/" + adres
    return D.SITE + adres


def _fiyat_json(sayi):
    try:
        deger = float(sayi or 0)
    except (TypeError, ValueError):
        return 0
    return int(deger) if deger.is_integer() else round(deger, 2)


def _sahne_urun_ozeti(dukkan):
    bos = {
        "urun_baslik": "",
        "urun_lot": "",
        "guncel_fiyat": 0,
        "urun_gorsel_url": D.SITE + "/static/img/varsayilan_urun.png",
    }
    oda = (D.odalar or {}).get(dukkan) or {}
    try:
        fiyat = float((oda.get("durum") or {}).get("pey") or 0)
    except (TypeError, ValueError):
        fiyat = 0.0
    urun_id = oda.get("aktif_urun_id")
    if not urun_id or D.app is None or D.db is None or D.urun_model is None:
        if fiyat > 0:
            bos["guncel_fiyat"] = _fiyat_json(fiyat)
        return bos
    with D.app.app_context():
        try:
            urun = D.db.session.get(D.urun_model, urun_id)
            if urun is None:
                bos["guncel_fiyat"] = _fiyat_json(fiyat)
                return bos
            if fiyat <= 0:
                try:
                    fiyat = float(getattr(urun, "guncel_fiyat", 0) or 0)
                except (TypeError, ValueError):
                    fiyat = 0.0
            fotolar = list(getattr(urun, "fotograflar", None) or [])
            gorsel = str(fotolar[0] or "") if fotolar else str(getattr(urun, "video", "") or "")
            return {
                "urun_baslik": str(getattr(urun, "urun_adi", "") or "")[:180],
                "urun_lot": getattr(urun, "lot_no", "") or "",
                "guncel_fiyat": _fiyat_json(fiyat),
                "urun_gorsel_url": _mutlak(gorsel),
            }
        except Exception as hata:
            print(f"[CANLI YAYIN] sahne ozeti atlandi: {hata}", flush=True)
            try:
                D.db.session.rollback()
            except Exception:
                pass
            return bos
        finally:
            try:
                D.db.session.remove()
            except Exception:
                pass


def _aktif_gorsel(dukkan):
    oda = (D.odalar or {}).get(dukkan) or {}
    urun_id = oda.get("aktif_urun_id")
    if not urun_id or D.app is None or D.db is None or D.urun_model is None:
        return ""
    with D.app.app_context():
        try:
            urun = D.db.session.get(D.urun_model, urun_id)
            if urun is None:
                return ""
            fotolar = list(getattr(urun, "fotograflar", None) or [])
            if fotolar:
                return str(fotolar[0] or "")
            return str(getattr(urun, "video", "") or "")
        except Exception:
            try:
                D.db.session.rollback()
            except Exception:
                pass
            return ""
        finally:
            try:
                D.db.session.remove()
            except Exception:
                pass


def _hazir_paylasim_metni(baslik, urun_baslik, lot, fiyat, link):
    sahne = urun_baslik or "Sıradaki eser"
    lot_yazi = (" · LOT " + str(lot)) if lot not in (None, "") else ""
    return (
        "🔴 CANLI MEZAT BAŞLADI\n"
        "Diğer - Her Şey\n"
        + baslik
        + "\n"
        + sahne
        + lot_yazi
        + " — "
        + str(fiyat)
        + " TL\n"
        "Facebook, Instagram, X ve Telegram için katıl:\n"
        + link
        + "\n#canlimezat #halicantik"
    )


def _paylasim_paketi(kayit):
    kod = D.SABIT_CANLI_DUKKAN
    sahne = _sahne_urun_ozeti(kod)
    baslik = str((kayit or {}).get("yayin_basligi") or "").strip()[:180] or "Diğer - Her Şey Canlı Mezat"
    link = D.SITE + "/?dukkan=" + kod
    gorsel = sahne.get("urun_gorsel_url") or (D.SITE + "/static/img/varsayilan_urun.png")
    fiyat = _fiyat_json(sahne.get("guncel_fiyat"))
    lot = sahne.get("urun_lot") if sahne.get("urun_lot") not in (None, "") else ""
    urun_baslik = str(sahne.get("urun_baslik") or "")
    return {
        "event": "live_auction_started",
        "dukkan_kodu": kod,
        "dukkan_adi": "Diğer - Her Şey",
        "yayin_basligi": baslik,
        "urun_baslik": urun_baslik,
        "urun_lot": lot,
        "guncel_fiyat": fiyat,
        "urun_gorsel_url": gorsel,
        "katilim_linki": link,
        "hazir_metin": _hazir_paylasim_metni(baslik, urun_baslik, lot, fiyat, link),
        "gorsel": gorsel,
        "link": link,
        "dukkan": kod,
        "yayin_url": (kayit or {}).get("yayin_url") or "",
    }


def _webhook_gonder(adres, paket):
    try:
        import requests

        yanit = requests.post(adres, json=paket, timeout=5)
        if 200 <= int(getattr(yanit, "status_code", 0) or 0) < 300:
            M._webhook_son_yaz(True)
            return
        M._webhook_son_yaz(False)
    except Exception as hata:
        M._webhook_son_yaz(False)
        print(f"[CANLI YAYIN] webhook gonderilemedi: {hata}", flush=True)


def _otomasyon_sinyali(kayit):
    if str((kayit or {}).get("aktif_dukkan") or "") != D.SABIT_CANLI_DUKKAN:
        return
    adres = M._webhook_adresi(kayit)
    if adres:
        K._arkaplanda(_webhook_gonder, adres, _paylasim_paketi(kayit))


def _webhook_test():
    if not _yonetici_mi():
        return {"success": False, "mesaj": "Yetki yok."}
    kayit = D.kopya()
    adres = M._webhook_adresi(kayit)
    if not adres:
        return {
            "success": False,
            "mesaj": "Webhook URL tanımlı değil. Panel alanını veya MAKE_N8N_WEBHOOK_URL değerini doldurun.",
        }
    paket = _paylasim_paketi(kayit)
    paket["test"] = True
    K._arkaplanda(_webhook_gonder, adres, paket)
    cevap = herkese_acik_durum()
    cevap["success"] = True
    cevap["ayarlar"] = _ayarlar_paketi()
    cevap["mesaj"] = "Test webhook gönderimi başladı."
    return cevap


def _olay_yayinla(kayit):
    if D.anlik_bayat_mi(kayit) or D.socketio is None:
        return
    kod = str(kayit.get("aktif_dukkan") or "")
    D.socketio.emit(
        "aktif_canli_yayin",
        {
            "aktif": bool(kod),
            "aktif_dukkan": kod,
            "dukkan_adi": D.dukkan_adi(kod) if kod else "",
            "yayin_basligi": kayit.get("yayin_basligi") or "",
            "yayin_url": kayit.get("yayin_url") or "",
            "platformlar": M._kanallar(kayit),
            "baslangic_zamani": kayit.get("baslangic_zamani") or "",
            "dinleyiciler": M._dinleyici_ozet(kayit),
            "push_public_key": K._vapid_public() or "",
        },
        namespace="/",
    )


def _yorum_yayinla(dukkan, platform, kullanici, mesaj, reji_ek=None, sadece_yonetici=False):
    if D.socketio is None:
        return
    paket = {
        "platform": platform,
        "kullanici": kullanici,
        "mesaj": mesaj,
        "zaman": time.strftime("%H:%M:%S"),
        "dukkan": dukkan,
        "havuz": True,
        "rozet": D.kisa_rozet(platform),
    }
    if (reji_ek or {}).get("yanit"):
        paket["bant"] = False
    if sadece_yonetici:
        D.socketio.emit("yeni_canli_yorum", paket, room="admin_room")
        return
    D.socketio.emit("yeni_canli_yorum", paket, room=dukkan)
    if dukkan != "admin_room":
        D.socketio.emit("yeni_canli_yorum", paket, room="admin_room")
    try:
        R._reji_duvar_satiri_yayinla(dukkan, platform, kullanici, mesaj, reji_ek)
    except Exception as hata:
        print(f"[CANLI YAYIN] reji duvari atlandi: {hata}", flush=True)


def _kalp_yayinla(dukkan, platform):
    if D.socketio is not None:
        D.socketio.emit("canli_kalp", {"dukkan": dukkan, "platform": platform}, room=dukkan)


def _tutar_parcasi_yeterli(parca):
    kucuk = str(parca or "").casefold()
    if re.search(r"(?:tl|lira|₺|yüz|yuz|bin|milyon)", kucuk):
        return True
    if re.search(r"\d{1,3}(?:\.\d{3})+", parca or ""):
        return True
    if re.search(r"\d{3,}", parca or ""):
        return True
    return False


def _cumle_ici_tutar(metin, tutar_coz):
    if tutar_coz is None:
        return None
    son = None
    for eslesen in D.YAZI_TUTAR_KALIP.finditer(str(metin or "")):
        parca = str(eslesen.group(1) or "").strip()
        if not _tutar_parcasi_yeterli(parca):
            continue
        try:
            deger = D.sayiya(tutar_coz(parca))
        except Exception:
            deger = None
        if deger and deger > 0:
            son = deger
    return son


def yorumdan_pey_coz(mesaj, tutar_coz=None):
    metin = str(mesaj or "").strip()
    if not metin:
        return None
    if tutar_coz is not None:
        try:
            tam = tutar_coz(metin)
        except Exception:
            tam = None
        deger = D.sayiya(tam)
        if deger and deger > 0:
            return deger
    tl_aday = re.findall(
        r"(?<!\d)(\d{1,3}(?:[.\s]\d{3})+|\d{2,7})\s*(?:tl|lira|₺)\b",
        metin,
        flags=re.IGNORECASE,
    )
    if tl_aday:
        return D.sayiya(tl_aday[-1])
    adaylar = re.findall(r"(?<!\d)(\d{1,3}(?:[.\s]\d{3})+|\d{3,7})(?!\d)", metin)
    if adaylar:
        return D.sayiya(adaylar[-1])
    return _cumle_ici_tutar(metin, tutar_coz)


def mukerrer_kapisi(platform, kullanici, mesaj):
    platform_adi = _platform_coz(platform) or str(platform or "").strip()
    ad = str(kullanici or "").strip().lstrip("@")[:80].casefold()
    metin = " ".join(str(mesaj or "").split())[:500].casefold()
    if not platform_adi or not metin:
        return False
    anahtar = platform_adi.casefold() + "\n" + ad + "\n" + metin
    simdi = time.time()
    with D.KILIT:
        # Süresi dolanları her yorumda taramak yerine yalnızca tablo şişince temizle (kontrol zaten süreyi denetler).
        if len(D.MUKERRER_YORUM) > 60:
            for k in [k for k, an in D.MUKERRER_YORUM.items() if simdi - an >= 10]:
                D.MUKERRER_YORUM.pop(k, None)
        son = D.MUKERRER_YORUM.get(anahtar)
        if son is not None and simdi - son < 10:
            return True
        D.MUKERRER_YORUM[anahtar] = simdi
        if len(D.MUKERRER_YORUM) > 400:
            sirali = sorted(D.MUKERRER_YORUM.items(), key=lambda cift: cift[1])
            for k, _an in sirali[: len(D.MUKERRER_YORUM) - 300]:
                D.MUKERRER_YORUM.pop(k, None)
    return False


def _yorum_hizi_uygun(platform, kullanici):
    anahtar = platform + ":" + kullanici.casefold()
    simdi = time.time()
    with D.KILIT:
        pencere = [an for an in D.YORUM_ZAMANLARI.get(anahtar, []) if simdi - an < 10]
        if len(pencere) >= 8:
            D.YORUM_ZAMANLARI[anahtar] = pencere
            return False
        pencere.append(simdi)
        D.YORUM_ZAMANLARI[anahtar] = pencere
    return True


def bellek_kovalarini_temizle(ttl_sn=600):
    esik = time.time() - float(ttl_sn)
    with D.KILIT:
        for anahtar, pencere in list(D.YORUM_ZAMANLARI.items()):
            kalan = [an for an in pencere if an > esik]
            if kalan:
                D.YORUM_ZAMANLARI[anahtar] = kalan
            else:
                D.YORUM_ZAMANLARI.pop(anahtar, None)
        simdi = time.time()
        for anahtar, an in list(D.MUKERRER_YORUM.items()):
            if simdi - an >= 10:
                D.MUKERRER_YORUM.pop(anahtar, None)


def _kopru_platformu_mu(platform):
    return str(platform or "").strip().strip("[]").strip().lower() in D.KOPRU_PLATFORMLARI


def _aktif_sayac_odasi():
    try:
        from moduller.yayin_koprusu.mezat_motoru import _aktif_yayin_dukkani

        aday = _aktif_yayin_dukkani()
        anahtar_aday = str(aday or "").strip().lower()
        if anahtar_aday and (not D.dukkanlar or anahtar_aday in D.dukkanlar):
            return anahtar_aday
    except Exception:
        pass
    odalar = D.odalar if isinstance(D.odalar, dict) else {}
    urunlu = ""
    for kod, oda in list(odalar.items()):
        if not isinstance(oda, dict):
            continue
        anahtar = str(kod or "").strip().lower()
        if D.dukkanlar and anahtar not in D.dukkanlar:
            continue
        if not oda.get("aktif_urun_id"):
            continue
        if oda.get("sayac_aktif"):
            return anahtar
        if not urunlu:
            urunlu = anahtar
    return urunlu or D.SABIT_CANLI_DUKKAN


def _pey_yaz(dukkan, oda, urun, platform, kullanici, tutar, urun_id, uye_id=None, uye_ad=None):
    etiket = (D.kisa_rozet(platform) + " " + str(kullanici or "")).strip()[:100]
    kazanan_kim = None
    if uye_id:
        try:
            kazanan_kim = int(uye_id)
        except (TypeError, ValueError):
            kazanan_kim = None
        aday = str(uye_ad or "").strip()
        if kazanan_kim and aday:
            etiket = aday[:100]
    with D.oda_kilitleri[dukkan]:
        if oda.get("aktif_urun_id") != urun_id:
            return {"uygulandi": False, "neden": "Sahne değişti."}
        mevcut = float((oda.get("durum") or {}).get("pey") or 0)
        olur, uyari = D.pey_kabul(oda, urun, tutar, mevcut)
        if not olur:
            return {"uygulandi": False, "neden": uyari or "Teklif mevcut fiyata uymuyor."}
        oda["durum"]["pey"] = tutar
        oda["durum"]["kazanan"] = etiket
        oda["durum"]["kazanan_id"] = kazanan_kim
        urun_adi = getattr(urun, "urun_adi", "") if urun is not None else ""
        if urun is not None and D.db is not None:
            urun.guncel_fiyat = tutar
            urun.kazanan_adi = etiket
            urun.kazanan_id = kazanan_kim
            D.db.session.add(urun)
            if D.teklif_model is not None:
                D.db.session.add(
                    D.teklif_model(
                        dukkan_kodu=dukkan,
                        urun_id=urun.id,
                        musteri_id=kazanan_kim,
                        musteri_adi=etiket,
                        tutar=tutar,
                    )
                )
            D.db.session.commit()
        if oda.get("mevat_asama") == "karar":
            oda["karar_pey_geldi"] = True
        elif D.gizli_esik is not None and D.erken_sat is not None and D.gizli_esik(oda, tutar):
            D.erken_sat(dukkan, oda, urun, etiket, kazanan_kim, tutar, kullanici)
            return {"uygulandi": True, "neden": ""}
        if D.pey_duyur is not None:
            D.pey_duyur(
                dukkan,
                {
                    "urun_id": urun_id,
                    "pey": tutar,
                    "kazanan": etiket,
                    "kazanan_id": kazanan_kim,
                    "platform": platform,
                    "ad": kullanici,
                },
            )
        if (
            oda.get("mevat_asama") == "karar"
            and oda.get("sayac_aktif")
            and not oda.get("gizli_pazarlik_aktif")
            and 0 < int(oda.get("sayac_kalan") or 0) <= 15
            and D.iki_oda is not None
        ):
            oda["sayac_kalan"] = 15
            oda["sayac_uzatma_nesli"] = int(oda.get("sayac_uzatma_nesli") or 0) + 1
            oda["durum"]["sure_bitis"] = time.time() + 15
            D.iki_oda(
                "sayac_uzatildi",
                {
                    "dukkan": dukkan,
                    "kalan": 15,
                    "kalan_sure": 15,
                    "asama": "karar",
                    "sayac_gorunsun": True,
                    "mesaj": "Son 15 saniye yenilendi",
                },
                dukkan,
            )
            D.iki_oda(
                "sayac_guncelle",
                {
                    "dukkan": dukkan,
                    "kalan": 15,
                    "kalan_sure": 15,
                    "sayac_gorunsun": True,
                    "asama": "karar",
                },
                dukkan,
            )
    if D.nabiz is not None:
        try:
            D.nabiz(dukkan)
        except Exception:
            pass
    try:
        if D.sicak_soguk is None or not D.sicak_soguk(dukkan, oda, kullanici, tutar):
            if D.pey_ses is not None:
                acilis = D.acilis_tabani(oda, urun) if D.acilis_tabani is not None else 0
                hemen = float(getattr(urun, "hemen_al_fiyati", 0) or 0) if urun is not None else 0
                aciklama = getattr(urun, "tanitim_yazisi", "") if urun is not None else ""
                D.pey_ses(dukkan, kullanici, tutar, urun_adi, acilis, hemen, aciklama)
    except Exception as hata:
        print(f"[CANLI YAYIN] pey sesi atlandi: {hata}", flush=True)
    return {"uygulandi": True, "neden": ""}


def _pey_karsilastir_ve_uygula(dukkan, platform, kullanici, tutar, uye_id=None, uye_ad=None):
    if D.odalar is None or D.pey_kabul is None or D.oda_kilitleri is None:
        return {"uygulandi": False, "neden": "Pey kapısı bağlı değil."}
    oda = D.odalar.get(dukkan) or {}
    urun_id = oda.get("aktif_urun_id")
    if not urun_id:
        return {"uygulandi": False, "neden": "Sahnede ürün yok."}
    if D.app is None or D.db is None or D.urun_model is None:
        return _pey_yaz(dukkan, oda, None, platform, kullanici, tutar, urun_id, uye_id=uye_id, uye_ad=uye_ad)
    with D.app.app_context():
        try:
            urun = D.db.session.get(D.urun_model, urun_id)
            mevcut = float((oda.get("durum") or {}).get("pey") or 0)
            olur, uyari = D.pey_kabul(oda, urun, tutar, mevcut)
            if not olur:
                return {"uygulandi": False, "neden": uyari or "Teklif mevcut fiyata uymuyor."}
            return _pey_yaz(dukkan, oda, urun, platform, kullanici, tutar, urun_id, uye_id=uye_id, uye_ad=uye_ad)
        except Exception as hata:
            print(f"[CANLI YAYIN] pey kapisi: {hata}", flush=True)
            try:
                D.db.session.rollback()
            except Exception:
                pass
            return {"uygulandi": False, "neden": "Pey işlenemedi."}
        finally:
            try:
                D.db.session.remove()
            except Exception:
                pass


def _ozel_kilit_sessiz_zorunlu(dukkan):
    """Kilitli Özel Oda'da kapı hatası eski akışa düşmesin. Diğer salon False döner."""
    if str(dukkan or "").strip().lower() != "diger":
        return False
    try:
        from moduller.sosyal_uyelik_kilidi.kapi import ozel_oda_kapsaminda_mi
        from moduller.sosyal_uyelik_kilidi import depo

        if not ozel_oda_kapsaminda_mi(dukkan):
            return False
        return bool(depo.kilit_aktif_mi())
    except Exception:
        return True


def oda_kodu_coz(dukkan="", platform="", hedef_zorunlu=False, yerel_kopru=False):
    """Yorum gönderimi ve dinleme tarafı için tek oda kuralı.

    Sıra: açık hedef oda, canlı yayın odası, köprü platformunda aktif sahne odası,
    istenen/aktif dükkan, yerel köprüde sabit canlı dükkan.
    """
    kod = _dukkan_kodu(dukkan) if hedef_zorunlu and str(dukkan or "").strip() else ""
    if kod:
        return kod
    if aktif_dukkan_hafif() == D.SABIT_CANLI_DUKKAN:
        return D.SABIT_CANLI_DUKKAN
    if _kopru_platformu_mu(platform):
        return _aktif_sayac_odasi()
    kod = _hedef_dukkan(dukkan)
    if not kod and yerel_kopru:
        kod = D.SABIT_CANLI_DUKKAN
    return kod


def havuz_yorumu_isle(dukkan, platform, kullanici, mesaj, yerel_kopru=False, hedef_zorunlu=False, yedek_nik=""):
    platform_adi = _platform_coz(platform)
    if not platform_adi:
        return {"success": False, "kod": 400, "mesaj": "Platform tanınmadı."}
    ad = str(kullanici or "İzleyici").strip()[:80] or "İzleyici"
    metin = str(mesaj or "").strip()[:500]
    if not metin:
        return {"success": False, "kod": 400, "mesaj": "Boş yorum işlenmez."}
    kod = oda_kodu_coz(dukkan, platform, hedef_zorunlu, yerel_kopru)
    if not kod:
        return {"success": False, "kod": 409, "mesaj": "Aktif canlı yayın yok."}
    if mukerrer_kapisi(platform_adi, ad, metin):
        return {"success": True, "tip": "mukerrer", "pey": False, "dukkan": kod, "mesaj": "Mükerrer yorum yutuldu."}
    if not _yorum_hizi_uygun(platform_adi, ad):
        return {"success": False, "kod": 429, "mesaj": "Yorumlar çok hızlı geliyor."}
    karar = None
    try:
        from moduller.sosyal_uyelik_kilidi.kapi import havuz_karari

        karar = havuz_karari(platform_adi, ad, metin, kod, yedek_nik)
    except Exception as hata:
        print(f"[SOSYAL UYELIK] kapi atlandi: {hata}", flush=True)
        karar = {"dur": "sessiz"} if _ozel_kilit_sessiz_zorunlu(kod) else None
    dur = karar.get("dur") if isinstance(karar, dict) else "eski"
    if dur in ("sessiz", "baglandi", "hemen_al"):
        # Kilit yalnızca pey/alımı durdurur; düz yorum kutuya düşmeye devam eder.
        # Bağlantı kodu içeren mesaj izleyici odasına değil yalnızca yönetici kutusuna gider.
        try:
            _yorum_yayinla(kod, platform_adi, ad, metin, sadece_yonetici=(dur == "baglandi"))
        except Exception as hata:
            print(f"[CANLI YAYIN] kilitli yorum yayini atlandi: {hata}", flush=True)
    if dur in ("sessiz", "baglandi"):
        return {"success": True, "tip": "yorum", "pey": False, "dukkan": kod, "mesaj": ""}
    if dur == "hemen_al":
        oldu = False
        try:
            from moduller.sosyal_uyelik_kilidi.kapi import hemen_al_ilet

            yanit = hemen_al_ilet(platform_adi, ad)
            govde = yanit.get_json(silent=True) if hasattr(yanit, "get_json") else None
            oldu = bool(isinstance(govde, dict) and govde.get("fiyat"))
        except Exception as hata:
            print(f"[SOSYAL UYELIK] hemen al atlandi: {hata}", flush=True)
        return {
            "success": True,
            "tip": "pey" if oldu else "yorum",
            "pey": oldu,
            "dukkan": kod,
            "mesaj": "",
        }
    uye_id = karar.get("uye_id") if dur == "pey" else None
    uye_ad = karar.get("ad") if dur == "pey" else None
    _yorum_yayinla(kod, platform_adi, ad, metin)
    _kalp_yayinla(kod, platform_adi)
    tutar = yorumdan_pey_coz(metin, D.tutar_coz)
    if not tutar or tutar <= 0:
        M._olcum_artir(False)
        return {"success": True, "tip": "yorum", "pey": False, "dukkan": kod}
    try:
        from moduller.sosyal_uyelik_kilidi.tekil_pey import pey_tekrari_mi

        if pey_tekrari_mi(platform_adi, ad, metin):
            return {
                "success": True,
                "tip": "mukerrer",
                "pey": False,
                "dukkan": kod,
                "mesaj": "Mükerrer pey yutuldu.",
            }
    except Exception:
        pass
    pey = _pey_karsilastir_ve_uygula(kod, platform_adi, ad, float(tutar), uye_id=uye_id, uye_ad=uye_ad)
    uygulandi = bool(pey.get("uygulandi"))
    M._olcum_artir(uygulandi)
    return {
        "success": True,
        "tip": "pey" if uygulandi else "yorum",
        "pey": uygulandi,
        "tutar": float(tutar),
        "dukkan": kod,
        "mesaj": pey.get("neden") or "",
    }


def yerel_kopru_yorumu(platform, kullanici, mesaj, dukkan=""):
    if D.app is None:
        return havuz_yorumu_isle(dukkan, platform, kullanici, mesaj, yerel_kopru=True)
    with D.app.app_context():
        try:
            return havuz_yorumu_isle(dukkan, platform, kullanici, mesaj, yerel_kopru=True)
        finally:
            try:
                if D.db is not None:
                    D.db.session.remove()
            except Exception:
                pass


def _otonom_pas_uygula(pas):
    if callable(D.otonom_pas):
        try:
            D.otonom_pas(bool(pas))
        except Exception as hata:
            print(f"[CANLI YAYIN] otonom pas atlandi: {hata}", flush=True)


def _restream_istek_guncelle():
    kayit = D.kopya()
    canli = str(kayit.get("aktif_dukkan") or "") == D.SABIT_CANLI_DUKKAN
    hedef = D.restream_hedef(kayit.get("restream_rtmp_url"), kayit.get("restream_stream_key")) if canli else ""
    with D.RESTREAM_KILIT:
        D.RESTREAM_HEDEF = hedef
        D.RESTREAM_ISTEK = bool(hedef)
    YH.yayin_kapisi(canli)


def _restream_kopru_durdur():
    with D.RESTREAM_KILIT:
        D.RESTREAM_ISTEK = False
        D.RESTREAM_HEDEF = ""
        D.RESTREAM_BASLIK = ""
        D.RESTREAM_MIME = ""
    YH.yayin_kapisi(False)
    YH.vds_durum_temizle()
    try:
        from moduller.yayin_koprusu.vds_aktarici import vds_yayini_durdur

        vds_yayini_durdur()
    except Exception:
        pass


def _restream_yayin_acik_mi():
    """Parça yolu için ucuz canlılık denetimi: önce bellek; kapalı görünürse Redis'li tam denetim. Belirsizse açık say."""
    if aktif_dukkan_hafif() == D.SABIT_CANLI_DUKKAN:
        return True
    try:
        return bool(ozel_yayin_acik_mi())
    except Exception:
        return True


def _restream_parca_al(veri):
    """Tarayıcı kamera/mikrofon parçasını Render'da FFmpeg açmadan doğrudan VDS (94.102.2.52) alıcısına iletir."""
    if not _yonetici_mi():
        return {"success": False, "mesaj": "Yetki yok."}
    if not _restream_yayin_acik_mi():
        # Yayın kapalıyken VDS'ye parça/ffmpeg zorlama (tarayıcı kaydı durdurup yayın açılınca yeniden başlatır).
        return {
            "success": False,
            "restream": False,
            "vds": True,
            "vds_canli": False,
            "vds_izole": True,
            "hedef_sayisi": 0,
            "yayin_kapali": True,
            "mesaj": "Canlı yayın kapalı; parça alınmadı.",
        }
    veri = veri if isinstance(veri, dict) else {}
    parca = str(veri.get("parca") or "")
    baslik = bool(veri.get("baslik"))
    mime = str(veri.get("mime") or "")
    try:
        from moduller.yayin_koprusu.vds_aktarici import _tum_aktif_vds_hedefleri, vds_parca_ilet

        hedefler = _tum_aktif_vds_hedefleri()
        sonuc = vds_parca_ilet(parca, baslik=baslik, mime=mime, hedefler=hedefler)
        return {
            "success": bool(sonuc.get("success")),
            "restream": bool(sonuc.get("canli")),
            "vds": True,
            "vds_canli": bool(sonuc.get("canli")),
            "vds_izole": True,
            "hedef_sayisi": int(sonuc.get("hedef_sayisi") or 0),
            "hesaplar": YH.liste(),
            "mesaj": sonuc.get("mesaj") or "",
        }
    except Exception as hata:
        return {
            "success": False,
            "restream": False,
            "vds": True,
            "vds_canli": False,
            "vds_izole": True,
            "hesaplar": YH.liste(),
            "mesaj": f"VDS aktarımı başlatılamadı: {hata}",
        }


def _alanlari_isle(kayit, veri, kod):
    if isinstance(veri.get("kanallar"), dict):
        kayit["kanallar"] = M._kanallari_temizle(veri.get("kanallar"))
    elif isinstance(veri.get("platformlar"), dict):
        kayit["kanallar"] = M._kanallari_temizle(veri.get("platformlar"))
    if "webhook_url" in veri:
        kayit["webhook_url"] = D.guvenli_url(veri.get("webhook_url") or "")
    if "duyuru_metni" in veri:
        kayit["duyuru_metni"] = str(veri.get("duyuru_metni") or "").strip()[:2000]
    if "restream_rtmp_url" in veri or "restream_stream_key" in veri:
        if "restream_stream_key" in veri and not _maskeli_anahtar_mi(veri.get("restream_stream_key")):
            gelen_anahtar = veri.get("restream_stream_key")
        else:
            gelen_anahtar = kayit.get("restream_stream_key")
        if "restream_rtmp_url" in veri and not str(veri.get("restream_rtmp_url") or "").strip():
            url = ""
            anahtar = D.restream_anahtar_temizle(gelen_anahtar)
        else:
            gelen_url = (
                veri.get("restream_rtmp_url") if "restream_rtmp_url" in veri else kayit.get("restream_rtmp_url")
            )
            url, anahtar = D.restream_url_ve_anahtar(gelen_url, gelen_anahtar)
        kayit["restream_rtmp_url"] = url or ""
        kayit["restream_stream_key"] = anahtar
    if "restream_video_id" in veri:
        kayit["restream_video_id"] = str(veri.get("restream_video_id") or "").strip()[:256]
    if "restream_audio_id" in veri:
        kayit["restream_audio_id"] = str(veri.get("restream_audio_id") or "").strip()[:256]
    if kod and not str(kayit.get("aktif_dukkan") or ""):
        taslak = (kayit.get("taslaklar") or {}).get(kod) or {}
        if "yayin_basligi" not in veri and taslak.get("yayin_basligi"):
            kayit["yayin_basligi"] = taslak.get("yayin_basligi") or ""
        if "yayin_url" not in veri and taslak.get("yayin_url"):
            kayit["yayin_url"] = taslak.get("yayin_url") or ""


def _baslat(veri):
    kod = _dukkan_kodu(veri.get("dukkan"))
    if kod != D.SABIT_CANLI_DUKKAN:
        return {"success": False, "mesaj": "Özel canlı yayın yalnızca Diğer - Her Şey dükkanında başlatılır."}
    esle = False
    with D.KILIT:
        kayit = D.kopya()
        if D.BASLAT_SURUYOR or str(kayit.get("aktif_dukkan") or "") == D.SABIT_CANLI_DUKKAN:
            zaten = True
            anlik = None
            nesil = D.KOMUT_NESLI
            esle = not D.BASLAT_SURUYOR  # yayın zaten açık (başlatma sürmüyor): tek tuşla toparlama
        else:
            zaten = False
            D.BASLAT_SURUYOR = True
            nesil = _komut_nesli_al()
            _alanlari_isle(kayit, veri, kod)
            taslak = dict((kayit.get("taslaklar") or {}).get(kod) or {})
            kayit["aktif_dukkan"] = kod
            kayit["yayin_basligi"] = str(veri.get("yayin_basligi") or taslak.get("yayin_basligi") or "").strip()[:180]
            kayit["yayin_url"] = D.guvenli_url(veri.get("yayin_url") or taslak.get("yayin_url") or "")
            kayit["baslangic_zamani"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            taslaklar = dict(kayit.get("taslaklar") or {})
            taslaklar[kod] = {"yayin_basligi": kayit["yayin_basligi"], "yayin_url": kayit["yayin_url"]}
            kayit["taslaklar"] = taslaklar
            kayit["son_durdurma_ts"] = ""
            D.BELLEK.update(kayit)
            anlik = D.damgali_anlik()
    if zaten:
        if esle:
            # Yayın açıkken Başlat'a tekrar basmak düşmüş dinleyici/aktarım bayraklarını idempotent biçimde eşler.
            try:
                _restream_istek_guncelle()
                _hub_isci(
                    lambda: M.platform_dinleyici_baslat(None, nesil) if _komut_guncel(nesil) else None,
                    "canli-dinleyici",
                )
            except Exception as hata:
                print(f"[CANLI YAYIN] yeniden esleme atlandi: {hata}", flush=True)
        paket = herkese_acik_durum()
        paket["success"] = True
        paket["ayarlar"] = _ayarlar_paketi()
        paket["mesaj"] = "Diğer - Her Şey canlı yayını zaten açık."
        return paket
    try:
        if D.anlik_bayat_mi(anlik) and aktif_dukkan_hafif() != D.SABIT_CANLI_DUKKAN:
            paket = herkese_acik_durum()
            paket["success"] = True
            paket["ayarlar"] = _ayarlar_paketi()
            paket["mesaj"] = "Canlı yayın durduruldu. Diğer - Her Şey normal mezat düzenine döndü."
            return paket
        K._kalici_yaz(anlik)
        M._olcum_sifirla()
        _hub_isci(lambda: M.platform_dinleyici_baslat(anlik, nesil) if _komut_guncel(nesil) else None, "canli-dinleyici")
        _olay_yayinla(anlik)
        _otomasyon_sinyali(anlik)
        try:
            K._push_yayin_basladi(anlik)
        except Exception as hata:
            print(f"[CANLI YAYIN] web push atlandi: {hata}", flush=True)
        _otonom_pas_uygula(True)
        hala = aktif_dukkan_hafif() == D.SABIT_CANLI_DUKKAN
        if not hala:
            _hub_isci(lambda: M.platform_dinleyici_durdur(nesil) if _komut_guncel(nesil) else None, "canli-dinleyici-kapat")
            _restream_kopru_durdur()
            paket = herkese_acik_durum()
            paket["success"] = True
            paket["ayarlar"] = _ayarlar_paketi()
            paket["mesaj"] = "Canlı yayın durduruldu. Diğer - Her Şey normal mezat düzenine döndü."
            return paket
        _restream_istek_guncelle()
        paket = herkese_acik_durum()
        paket["success"] = True
        paket["ayarlar"] = _ayarlar_paketi()
        paket["mesaj"] = D.dukkan_adi(kod) + " dükkanında canlı yayın başladı."
        return paket
    finally:
        with D.KILIT:
            D.BASLAT_SURUYOR = False


def _durdur(veri):
    kod = _dukkan_kodu(veri.get("dukkan")) if veri.get("dukkan") else ""
    with D.KILIT:
        kayit = D.kopya()
        aktif = str(kayit.get("aktif_dukkan") or "")
        if kod and kod != D.SABIT_CANLI_DUKKAN and kod != aktif:
            return {"success": False, "mesaj": "Özel canlı yayın yalnızca Diğer - Her Şey dükkanına aittir."}
        if aktif:
            taslaklar = dict(kayit.get("taslaklar") or {})
            taslaklar[aktif] = {"yayin_basligi": kayit.get("yayin_basligi") or "", "yayin_url": kayit.get("yayin_url") or ""}
            kayit["taslaklar"] = taslaklar
        D.DURDUR_SURUYOR = True
        D.DURDUR_AN = time.time()
        nesil = _komut_nesli_al()
        kayit["aktif_dukkan"] = ""
        kayit["baslangic_zamani"] = ""
        kayit["son_durdurma_ts"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        D.BELLEK.update(kayit)
        anlik = D.damgali_anlik()
    try:
        K._kalici_yaz(anlik)
        _hub_isci(lambda: M.platform_dinleyici_durdur(nesil) if _komut_guncel(nesil) else None, "canli-dinleyici-kapat")
        _olay_yayinla(anlik)
        _otonom_pas_uygula(False)
        _restream_kopru_durdur()
    finally:
        D.DURDUR_SURUYOR = False
        D.DURDUR_AN = time.time()
    paket = herkese_acik_durum()
    paket["aktif"] = False
    paket["aktif_dukkan"] = ""
    paket["baslangic_zamani"] = ""
    paket["success"] = True
    paket["ayarlar"] = _ayarlar_paketi()
    paket["mesaj"] = "Canlı yayın durduruldu. Diğer - Her Şey normal mezat düzenine döndü."
    return paket


def _ayar_kaydet(veri):
    kod = _dukkan_kodu(veri.get("dukkan")) if veri.get("dukkan") else ""
    with D.KILIT:
        kayit = D.kopya()
        _alanlari_isle(kayit, veri, kod)
        if kod:
            taslaklar = dict(kayit.get("taslaklar") or {})
            taslak = dict(taslaklar.get(kod) or {})
            if "yayin_basligi" in veri:
                taslak["yayin_basligi"] = str(veri.get("yayin_basligi") or "").strip()[:180]
            if "yayin_url" in veri:
                taslak["yayin_url"] = D.guvenli_url(veri.get("yayin_url") or "")
            if str(kayit.get("aktif_dukkan") or "") == kod:
                kayit["yayin_basligi"] = taslak.get("yayin_basligi") or ""
                kayit["yayin_url"] = taslak.get("yayin_url") or ""
            taslaklar[kod] = taslak
            kayit["taslaklar"] = taslaklar
        elif "yayin_basligi" in veri or "yayin_url" in veri:
            if "yayin_basligi" in veri:
                kayit["yayin_basligi"] = str(veri.get("yayin_basligi") or "").strip()[:180]
            if "yayin_url" in veri:
                kayit["yayin_url"] = D.guvenli_url(veri.get("yayin_url") or "")
        D.BELLEK.update(kayit)
        anlik = D.damgali_anlik()
    K._kalici_yaz(anlik)
    if str(anlik.get("aktif_dukkan") or "") and not D.anlik_bayat_mi(anlik):
        _hub_isci(lambda: M.platform_dinleyici_baslat(anlik), "canli-dinleyici")
        _olay_yayinla(anlik)
    _restream_istek_guncelle()
    paket = herkese_acik_durum()
    paket["success"] = True
    paket["ayarlar"] = _ayarlar_paketi()
    paket["mesaj"] = "Canlı yayın ayarları kaydedildi."
    return paket


def herkese_acik_durum():
    kayit = D.kopya()
    kod = str(kayit.get("aktif_dukkan") or "")
    return {
        "success": True,
        "aktif": bool(kod),
        "aktif_dukkan": kod,
        "dukkan_adi": D.dukkan_adi(kod) if kod else "",
        "yayin_basligi": kayit.get("yayin_basligi") or "",
        "yayin_url": kayit.get("yayin_url") or "",
        "platformlar": M._kanallar(kayit),
        "baslangic_zamani": kayit.get("baslangic_zamani") or "",
        "dinleyiciler": M._dinleyici_ozet(kayit),
        "push_public_key": K._vapid_public() or "",
        "ice_servers": K.buz_sunuculari(),
    }


def _durdur_korumasi_acik():
    if D.DURDUR_SURUYOR:
        return True
    an = float(D.DURDUR_AN or 0)
    return bool(an) and (time.time() - an) < D.DURDUR_PENCERE


def ozel_yayin_acik_mi():
    if _durdur_korumasi_acik():
        return aktif_dukkan_hafif() == D.SABIT_CANLI_DUKKAN
    yerel = aktif_dukkan_hafif()
    if D.REDIS is not None:
        uzak = K._redis_oku()
        if isinstance(uzak, dict):
            norm = K._kaydi_normallestir(uzak)
            kod = str(norm.get("aktif_dukkan") or "")
            if K._durdurma_kaydi_kapali(norm):
                kod = ""
            if kod != yerel:
                with D.KILIT:
                    if _durdur_korumasi_acik():
                        return str(D.BELLEK.get("aktif_dukkan") or "") == D.SABIT_CANLI_DUKKAN
                    guncel = str(D.BELLEK.get("aktif_dukkan") or "")
                    if (not str(guncel or "").strip()) and kod == D.SABIT_CANLI_DUKKAN:
                        return False
                    if kod:
                        D.BELLEK.update(norm)
                    else:
                        D.BELLEK["aktif_dukkan"] = ""
                        D.BELLEK["baslangic_zamani"] = ""
                        if norm.get("son_durdurma_ts"):
                            D.BELLEK["son_durdurma_ts"] = norm.get("son_durdurma_ts") or ""
                    kod = str(D.BELLEK.get("aktif_dukkan") or "")
            return kod == D.SABIT_CANLI_DUKKAN
    return yerel == D.SABIT_CANLI_DUKKAN


def durum_yaniti():
    paket = herkese_acik_durum()
    if _yonetici_mi():
        paket["ayarlar"] = _ayarlar_paketi()
    yanit = jsonify(paket)
    yanit.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    yanit.headers["Pragma"] = "no-cache"
    return yanit


def kontrol_yaniti():
    veri = request.get_json(silent=True) or {}
    islem = str(veri.get("islem") or "").strip().lower()
    if islem in ("baslat", "ac", "start"):
        return jsonify(_baslat(veri))
    if islem in ("durdur", "kapat", "stop"):
        return jsonify(_durdur(veri))
    if islem in ("ayar", "ayar_kaydet", "kaydet"):
        return jsonify(_ayar_kaydet(veri))
    if islem in ("webhook_test", "webhook_dene"):
        return jsonify(_webhook_test())
    if islem == "restream_parca":
        return jsonify(_restream_parca_al(veri))
    if islem in (
        "sosyal_havuz_liste",
        "sosyal_havuz_ekle",
        "sosyal_havuz_guncelle",
        "sosyal_havuz_anahtar_goster",
        "sosyal_havuz_sil",
        "sosyal_havuz_dahil",
    ):
        if not _yonetici_mi():
            return jsonify({"success": False, "mesaj": "Yetki yok."})
        return jsonify(YH.api(islem, veri))
    if islem in ("kopru", "kopru_baslat", "kopru_durdur"):
        return jsonify(M._kopru_yonet(veri, islem))
    return jsonify({"success": False, "mesaj": "Geçersiz canlı yayın işlemi."}), 400


def meta_webhook_yaniti():
    if request.method == "GET":
        return M._meta_dogrulama_yaniti()
    if not M._meta_post_kabul():
        return jsonify({"success": False, "mesaj": "Köprü anahtarı geçersiz."}), 401
    veri = request.get_json(silent=True) or {}
    satirlar = M._meta_satirlari(veri)
    if not satirlar:
        challenge = M._meta_ping_challenge(veri)
        if challenge is not None:
            return Response(challenge, mimetype="text/plain")
        return jsonify({"success": False, "mesaj": "Yorum bulunamadı."}), 400
    yerel = M._yerel_istek_mi() or not _hedef_dukkan("")
    sonuclar = []
    for satir in satirlar[:20]:
        kayitli_hesap, oda = M._meta_hedef_oda_ayrintili(satir)
        if kayitli_hesap and not oda and aktif_dukkan_hafif() != D.SABIT_CANLI_DUKKAN:
            # Havuza kayıtlı hesap, "O An Yayındaki Dükkan" hedefli ama Diğer yayında değil:
            # yorum başka bir sayaç odasına (ör. gumus) kaymasın.
            sonuclar.append({"success": False, "kod": 409, "mesaj": "Aktif canlı yayın yok."})
            continue
        arguman = (
            satir.get("platform") or satir.get("kaynak") or "",
            satir.get("kullanici") or satir.get("username") or satir.get("user") or "",
            satir.get("mesaj") or satir.get("message") or satir.get("comment") or "",
        )
        yedek_ad = satir.get("gorunen_ad") or satir.get("nickname") or satir.get("display_name") or ""
        if oda:
            sonuclar.append(
                havuz_yorumu_isle(
                    oda,
                    *arguman,
                    yerel_kopru=yerel and (M._yerel_istek_mi() or M._meta_kanal_aktif()),
                    hedef_zorunlu=True,
                    yedek_nik=yedek_ad,
                )
            )
        else:
            sonuclar.append(
                havuz_yorumu_isle(
                    "",
                    *arguman,
                    yerel_kopru=yerel and (M._yerel_istek_mi() or M._meta_kanal_aktif()),
                    yedek_nik=yedek_ad,
                )
            )
    kabul = [oge for oge in sonuclar if oge.get("success")]
    govdeler = [{anahtar: deger for anahtar, deger in oge.items() if anahtar != "kod"} for oge in sonuclar]
    if kabul:
        M._meta_not("Son yorum alındı", True)
        return jsonify({"success": True, "adet": len(kabul), "sonuclar": govdeler})
    kodlar = [int(oge.get("kod") or 400) for oge in sonuclar]
    kod = 409 if 409 in kodlar else (429 if 429 in kodlar else 400)
    return jsonify({"success": False, "adet": 0, "sonuclar": govdeler}), kod


def webhook_yorum_yaniti():
    veri = request.get_json(silent=True) or {}
    if not (M._yerel_istek_mi() or M.webhook_kabul(veri)):
        return jsonify({"success": False, "mesaj": "Köprü anahtarı geçersiz."}), 401
    if isinstance(veri, list):
        sonuclar = []
        for oge in veri[:20]:
            if not isinstance(oge, dict):
                continue
            sonuclar.append(
                havuz_yorumu_isle(
                    str(oge.get("dukkan") or oge.get("shop") or "").strip(),
                    oge.get("platform") or oge.get("kaynak") or "",
                    oge.get("kullanici") or oge.get("username") or oge.get("user") or "",
                    oge.get("mesaj") or oge.get("message") or oge.get("comment") or "",
                    yedek_nik=oge.get("gorunen_ad") or oge.get("nickname") or oge.get("display_name") or "",
                )
            )
        govdeler = [{anahtar: deger for anahtar, deger in oge.items() if anahtar != "kod"} for oge in sonuclar]
        if any(oge.get("success") for oge in sonuclar):
            return jsonify({"success": True, "adet": len([o for o in sonuclar if o.get("success")]), "sonuclar": govdeler})
        kodlar = [int(oge.get("kod") or 400) for oge in sonuclar]
        return jsonify({"success": False, "adet": 0, "sonuclar": govdeler}), (409 if 409 in kodlar else (429 if 429 in kodlar else 400))
    if not isinstance(veri, dict):
        return jsonify({"success": False, "mesaj": "Geçersiz yük."}), 400
    dukkan = str(veri.get("dukkan") or veri.get("shop") or "").strip()
    platform = veri.get("platform") or veri.get("kaynak") or ""
    kullanici = veri.get("kullanici") or veri.get("username") or veri.get("user") or ""
    mesaj = veri.get("mesaj") or veri.get("message") or veri.get("comment") or ""
    yedek = veri.get("gorunen_ad") or veri.get("nickname") or veri.get("display_name") or ""
    sonuc = havuz_yorumu_isle(dukkan, platform, kullanici, mesaj, yedek_nik=yedek)
    kod = 200 if sonuc.get("success") else int(sonuc.get("kod") or 400)
    govde = {anahtar: deger for anahtar, deger in sonuc.items() if anahtar != "kod"}
    return jsonify(govde), kod


def hafif_bagla(
    app,
    db,
    socketio,
    dukkanlar,
    odalar,
    oda_kilitleri,
    dukkan_dogrula,
    urun_model,
    teklif_model,
    tutar_coz,
    pey_kabul,
    gizli_esik,
    erken_sat,
    iki_oda,
    nabiz,
    pey_duyur,
    pey_ses,
    sicak_soguk=None,
    acilis_tabani=None,
    kopru_kabul=None,
    otonom_pas=None,
):
    """Ağ ve arka plan dinleyicisi açmadan geri çağrıları ve VAPID anahtarını hemen bağlar."""
    D.app = app
    D.db = db
    D.socketio = socketio
    D.dukkanlar = dukkanlar or {}
    D.odalar = odalar
    D.oda_kilitleri = oda_kilitleri
    D.dukkan_dogrula = dukkan_dogrula
    D.urun_model = urun_model
    D.teklif_model = teklif_model
    D.tutar_coz = tutar_coz
    D.pey_kabul = pey_kabul
    D.gizli_esik = gizli_esik
    D.erken_sat = erken_sat
    D.iki_oda = iki_oda
    D.nabiz = nabiz
    D.pey_duyur = pey_duyur
    D.pey_ses = pey_ses
    D.sicak_soguk = sicak_soguk
    D.acilis_tabani = acilis_tabani
    D.kopru_kabul = kopru_kabul
    D.otonom_pas = otonom_pas
    if D.VAPID is None:
        K._vapid_hazirla()
    YH.kalici_bagla(K._sosyal_depo_oku, K._sosyal_depo_yaz)
    D.HAZIR = True


def bagla(
    app,
    db,
    socketio,
    dukkanlar,
    odalar,
    oda_kilitleri,
    dukkan_dogrula,
    urun_model,
    teklif_model,
    tutar_coz,
    pey_kabul,
    gizli_esik,
    erken_sat,
    iki_oda,
    nabiz,
    pey_duyur,
    pey_ses,
    sicak_soguk=None,
    acilis_tabani=None,
    kopru_kabul=None,
    otonom_pas=None,
):
    D.app = app
    D.db = db
    D.socketio = socketio
    D.dukkanlar = dukkanlar or {}
    D.odalar = odalar
    D.oda_kilitleri = oda_kilitleri
    D.dukkan_dogrula = dukkan_dogrula
    D.urun_model = urun_model
    D.teklif_model = teklif_model
    D.tutar_coz = tutar_coz
    D.pey_kabul = pey_kabul
    D.gizli_esik = gizli_esik
    D.erken_sat = erken_sat
    D.iki_oda = iki_oda
    D.nabiz = nabiz
    D.pey_duyur = pey_duyur
    D.pey_ses = pey_ses
    D.sicak_soguk = sicak_soguk
    D.acilis_tabani = acilis_tabani
    D.kopru_kabul = kopru_kabul
    D.otonom_pas = otonom_pas
    import gevent

    try:
        K._push_kalici_sil._hub = gevent.get_hub()
    except AttributeError:
        pass
    K._redis_bagla()
    gevent.sleep(0.05)
    try:
        with app.app_context():
            K._semayi_hazirla()
            gevent.sleep(0.05)
            K._bellege_yukle()
            gevent.sleep(0.05)
            M._olcum_yukle()
            gevent.sleep(0.05)
            K._vapid_hazirla()
            gevent.sleep(0.05)
            K._push_yukle()
    except Exception as hata:
        print(f"[CANLI YAYIN] kalici yukleme atlandi: {hata}", flush=True)
        if D.VAPID is None:
            K._vapid_hazirla()
    D.HAZIR = True
    gevent.sleep(0.05)
    try:
        if str(D.kopya().get("aktif_dukkan") or ""):
            M.platform_dinleyici_baslat()
            gevent.sleep(0.05)
            _otonom_pas_uygula(True)
    except Exception as hata:
        print(f"[CANLI YAYIN] dinleyici acilisi atlandi: {hata}", flush=True)
    gevent.sleep(0.05)
    # Render yeniden başlasa dahi VDS yayınını kapatmayız; yalnızca durum bayrağı eşlenir.
    try:
        YH.kalici_bagla(K._sosyal_depo_oku, K._sosyal_depo_yaz)
        kayit = D.kopya()
        if str(kayit.get("aktif_dukkan") or "") == D.SABIT_CANLI_DUKKAN:
            _restream_istek_guncelle()
    except Exception as hata:
        print(f"[SOSYAL HAVUZ] acilis esleme atlandi: {hata}", flush=True)
    print(
        "[CANLI YAYIN] pytchat="
        + ("acik" if D.PYTCHAT_VAR else "pasif")
        + " tiktoklive="
        + ("acik" if D.TIKTOK_VAR else "pasif")
        + " (VDS izole modu)",
        flush=True,
    )

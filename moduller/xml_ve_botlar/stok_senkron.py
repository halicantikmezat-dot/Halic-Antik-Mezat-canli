"""RAM önbellekli otomatik XML stok ve fiyat senkronizasyonu + manuel kâr yönetimi."""

import hashlib
import json
import os
import re
import time
import uuid
from datetime import datetime, timedelta, timezone

from flask import jsonify, request
from gevent.lock import BoundedSemaphore
from sqlalchemy import func, or_

from moduller.cekirdek import (
    _oturumu_birak,
    admin_required,
    app,
    db,
    gevent_dongu_nefes,
    gevent_nefes_al,
    kategori_ad_temizle,
    odalar,
    socketio,
    suan_utc,
)
from moduller.web_panel.modeller import Ayar, OnTeklif, Urun
from moduller.xml_ve_botlar.xml_laboratuvar import (
    _XML_OTOMATIK_HARIC,
    _XML_URUN_ETIKETLERI,
    _XmlHtmlAtlandi,
    _XmlKotaAsildi,
    _xml_ayri_is,
    _xml_bloktan_urun,
    _xml_dagitim_dukkani,
    _xml_eleman_stok_adedi,
    _xml_etiket_temizle,
    _xml_fiyat_oku,
    _xml_gorsel_listesi,
    _xml_govde_urun_icerir,
    _xml_kaynagi_indir,
    _xml_kota_yaniti_mi,
    _xml_kural_listesi,
    _xml_metin_onar,
    _xml_metin_sade,
    _xml_yerel_ad,
)

XML_STOK_CACHE = {}
XML_STOK_CACHE_META = {"url": "", "zaman": "", "hazir": False}
_XML_STOK_CACHE_KILIT = BoundedSemaphore(1)
_XML_STOK_ARALIK_SANIYE = 15 * 60
_XML_STOK_AYAR_URL = "xml_stok_senkron_url"
_XML_STOK_AYAR_ZAMAN = "xml_stok_son_guncelleme"
_XML_STOK_AYAR_LISTE = "xml_toptanci_listesi"
STOK_TUKENDI_MESAJI = "Bu ürünün stoğu tükenmiştir. Satışı nazikçe durdurduk; stoğu yenilendiğinde vitrine dönecek."
_XML_STOK_ZAMANLAYICI_BASLADI = False


def _ayar_degeri(anahtar):
    satir = Ayar.query.filter_by(anahtar=anahtar).first()
    return satir.deger if satir is not None else ""


def _ayar_yaz(anahtar, deger):
    satir = Ayar.query.filter_by(anahtar=anahtar).first()
    metin = "" if deger is None else str(deger)
    if satir is None:
        db.session.add(Ayar(anahtar=anahtar, deger=metin))
    else:
        satir.deger = metin


def _stok_zaman_metni():
    an = datetime.now(timezone.utc).astimezone(timezone(timedelta(hours=3)))
    return an.strftime("%d.%m.%Y %H:%M")


def _xml_hemen_al_fiyati(acilis):
    try:
        fiyat = float(acilis or 0)
    except (TypeError, ValueError):
        return 0.0
    if fiyat <= 0:
        return 0.0
    return float(int(round(fiyat * 1.5)))


def _xml_kar_sayisi(ham):
    try:
        oran = float(ham or 0)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, min(1000.0, oran))


def _xml_kar_orani(url):
    hedef = str(url or "").strip()[:500]
    if not hedef:
        return 0.0
    for kayit in _xml_toptanci_listesi_oku():
        if kayit.get("url") == hedef:
            return _xml_kar_sayisi(kayit.get("kar_orani"))
    return 0.0


def _xml_satis_fiyati(baz, kar_orani):
    try:
        fiyat = float(baz or 0)
        oran = _xml_kar_sayisi(kar_orani)
    except (TypeError, ValueError):
        return None
    if fiyat <= 0:
        return None
    return float(int(round(fiyat * (1 + oran / 100.0))))


def xml_hemen_al_bosluklarini_doldur():
    kayitlar = Urun.query.filter(
        Urun.kaynak_tipi == "xml",
        or_(Urun.hemen_al_fiyati.is_(None), Urun.hemen_al_fiyati <= 0),
        Urun.acilis_fiyati > 0,
        or_(Urun.silindi_mi.is_(False), Urun.silindi_mi.is_(None)),
    ).all()
    doldu = 0
    for idx, urun in enumerate(kayitlar, 1):
        gevent_dongu_nefes(idx, 50)
        if (urun.durum or "") in ("Satıldı", "satildi", "Pasif"):
            continue
        urun.hemen_al_fiyati = _xml_hemen_al_fiyati(urun.acilis_fiyati)
        doldu += 1
        if doldu % 50 == 0:
            db.session.commit()
            gevent_nefes_al()
    if doldu % 50 != 0:
        db.session.commit()
        gevent_nefes_al()


def _stok_onbellek_anahtari(ad, url=""):
    ad_k = _xml_metin_sade(ad)
    url_k = str(url or "").strip()
    if not ad_k:
        return ""
    return f"{url_k}\n{ad_k}" if url_k else ad_k


def _onbellek_stok_oku(ad, url=""):
    anahtar = _stok_onbellek_anahtari(ad, url)
    url_k = str(url or "").strip()
    onek = f"{url_k}\n" if url_k else ""
    _XML_STOK_CACHE_KILIT.acquire()
    try:
        if anahtar and anahtar in XML_STOK_CACHE:
            return XML_STOK_CACHE[anahtar].get("stok")
        if onek and any(str(kayit).startswith(onek) for kayit in XML_STOK_CACHE):
            return 0
        return None
    finally:
        _XML_STOK_CACHE_KILIT.release()


def _onbellek_stok_yaz(ad, adet, url=""):
    if not XML_STOK_CACHE_META.get("hazir"):
        return
    anahtar = _stok_onbellek_anahtari(ad, url)
    if not anahtar:
        return
    _XML_STOK_CACHE_KILIT.acquire()
    try:
        kayit = XML_STOK_CACHE.get(anahtar)
        if isinstance(kayit, dict):
            kayit["stok"] = adet
    finally:
        _XML_STOK_CACHE_KILIT.release()


def _onbellege_yukle(url, zaman, harita):
    global XML_STOK_CACHE
    url_k = str(url or "").strip()
    yeni_girdiler = {}
    for idx, paket in enumerate(harita.values(), 1):
        gevent_dongu_nefes(idx, 50)
        anahtar = _stok_onbellek_anahtari(paket.get("ad") or paket.get("anahtar"), url_k)
        if anahtar:
            yeni_girdiler[anahtar] = paket
    _XML_STOK_CACHE_KILIT.acquire()
    try:
        onek = url_k + "\n"
        kalan = {a: k for a, k in XML_STOK_CACHE.items() if not str(a).startswith(onek)}
        kalan.update(yeni_girdiler)
        XML_STOK_CACHE = kalan
        XML_STOK_CACHE_META["url"] = url_k
        XML_STOK_CACHE_META["zaman"] = zaman
        XML_STOK_CACHE_META["hazir"] = True
    finally:
        _XML_STOK_CACHE_KILIT.release()
    gevent_nefes_al()


def stok_satisa_uygun_mu(urun, haric_musteri_id=None):
    if urun is None or urun.silindi_mi:
        return False, STOK_TUKENDI_MESAJI
    if (urun.durum or "") in ("Satıldı", "satildi", "Pasif"):
        return False, STOK_TUKENDI_MESAJI
    try:
        adet = int(urun.stok_adedi if urun.stok_adedi is not None else 1)
    except (TypeError, ValueError):
        adet = 1
    if (getattr(urun, "kaynak_tipi", None) or "manuel") == "xml" and XML_STOK_CACHE_META.get("hazir"):
        onbellek = _onbellek_stok_oku(urun.urun_adi, getattr(urun, "xml_kaynak_url", "") or "")
        if onbellek is not None:
            adet = min(adet, int(onbellek))
    if adet <= 0:
        return False, STOK_TUKENDI_MESAJI
    return True, ""


def stok_satis_sonrasi_dus(urun):
    if urun is None:
        return
    try:
        adet = int(urun.stok_adedi if urun.stok_adedi is not None else 1)
    except (TypeError, ValueError):
        adet = 1
    adet = 0 if adet <= 0 else adet - 1
    urun.stok_adedi = adet
    urun.durum = "Aktif" if adet > 0 else "Satıldı"
    if (getattr(urun, "kaynak_tipi", None) or "manuel") == "xml":
        _onbellek_stok_yaz(urun.urun_adi, adet, getattr(urun, "xml_kaynak_url", "") or "")


def _xml_stok_kayitlarini_oku(ham):
    import xml.etree.ElementTree as ET

    metin = ham.decode("utf-8-sig", errors="replace") if isinstance(ham, (bytes, bytearray)) else str(ham or "")
    metin = _xml_metin_onar(metin)
    kurallar = _xml_kural_listesi()
    elemanlar = []
    try:
        kok = ET.fromstring(metin)
    except Exception:
        kok = None
    if kok is not None:
        for idx_k, eleman in enumerate(kok.iter(), 1):
            gevent_dongu_nefes(idx_k, 50)
            if _xml_yerel_ad(eleman.tag) not in _XML_URUN_ETIKETLERI:
                continue
            if any(_xml_yerel_ad(cocuk.tag) in _XML_URUN_ETIKETLERI for cocuk in list(eleman)):
                continue
            elemanlar.append(eleman)
    if not elemanlar:
        parcalar = re.findall(r"<(?:item|urun|product|entry|offer)\b[\s\S]*?</(?:item|urun|product|entry|offer)>", metin or "", flags=re.IGNORECASE)
        for idx_b, blok in enumerate(parcalar, 1):
            gevent_dongu_nefes(idx_b, 50)
            try:
                elemanlar.append(ET.fromstring(blok))
            except Exception:
                continue
    kayitlar = []
    for idx_e, eleman in enumerate(elemanlar, 1):
        gevent_dongu_nefes(idx_e, 50)
        paket = _xml_bloktan_urun(eleman, kurallar)
        if not paket:
            continue
        paket = dict(paket)
        paket["stok"] = _xml_eleman_stok_adedi(eleman)
        paket["anahtar"] = _xml_metin_sade(paket.get("ad"))
        if paket["anahtar"]:
            kayitlar.append(paket)
    return kayitlar


def _acik_teklif_var(urun, on_teklif_idler):
    if urun.id in on_teklif_idler:
        return True
    if (urun.durum or "") in ("Satıldı", "satildi", "Pasif"):
        return False
    kazanan = (urun.kazanan_adi or "").strip().casefold()
    if kazanan and kazanan not in {"", "yok", "kimse", "none", "-"}:
        return True
    try:
        acilis = float(urun.acilis_fiyati or 0)
        guncel = float(urun.guncel_fiyat if urun.guncel_fiyat is not None else acilis)
    except (TypeError, ValueError):
        return False
    return guncel > acilis + 0.009


def _stok_senkron_dokunulmaz(urun, on_teklif_idler):
    if _acik_teklif_var(urun, on_teklif_idler):
        return True
    oda = odalar.get(urun.dukkan_kodu or "")
    return bool(oda and oda.get("aktif_urun_id") == urun.id and oda.get("sayac_aktif"))


def _xml_cop_kutusuna(urun, simdi):
    urun.stok_adedi = 0
    urun.silindi_mi = True
    urun.silinme_tarihi = simdi
    if (urun.durum or "") not in ("Satıldı", "satildi"):
        urun.durum = "Pasif"
    dukkan = urun.dukkan_kodu or ""
    oda = odalar.get(dukkan)
    if oda and oda.get("aktif_urun_id") == urun.id and not oda.get("sayac_aktif"):
        from moduller.yayin_koprusu.mezat_motoru import _sahneyi_bosa_al

        _sahneyi_bosa_al(dukkan, "stok", sesi_kes=False)


def _xml_stok_veritabanina_uygula(url, harita):
    simdi = suan_utc()
    hedef_url = (url or "").strip()[:500]
    kar_orani = _xml_kar_orani(hedef_url)
    xml_urunler = Urun.query.filter(Urun.kaynak_tipi == "xml", Urun.xml_kaynak_url == hedef_url).all()
    gevent_nefes_al()
    indeks = {}
    for idx_i, urun in enumerate(xml_urunler, 1):
        gevent_dongu_nefes(idx_i, 50)
        indeks.setdefault(_xml_metin_sade(urun.urun_adi), []).append(urun)
    on_teklif_idler = {satir[0] for satir in db.session.query(OnTeklif.urun_id).distinct() if satir[0]}
    gevent_nefes_al()
    manuel_adlar = set()
    for idx_m, (ad_metin, dukkan_kodu) in enumerate(
        db.session.query(Urun.urun_adi, Urun.dukkan_kodu).filter(
            or_(Urun.kaynak_tipi.is_(None), Urun.kaynak_tipi != "xml"),
            or_(Urun.silindi_mi.is_(False), Urun.silindi_mi.is_(None)),
        ),
        1,
    ):
        gevent_dongu_nefes(idx_m, 50)
        manuel_adlar.add((_xml_metin_sade(ad_metin), dukkan_kodu or "gumus"))
    lot_sayaclari = {}
    islem = 0

    def sonraki_lot(dukkan):
        if dukkan not in lot_sayaclari:
            en_yuksek = db.session.query(func.max(Urun.lot_no)).filter(Urun.dukkan_kodu == dukkan, Urun.silindi_mi.is_(False)).scalar()
            lot_sayaclari[dukkan] = int(en_yuksek or 0)
        lot_sayaclari[dukkan] += 1
        return lot_sayaclari[dukkan]

    def kaydet():
        nonlocal islem
        islem += 1
        if islem % 50 == 0:
            db.session.commit()
            gevent_nefes_al()

    for idx_p, paket in enumerate(harita.values(), 1):
        gevent_dongu_nefes(idx_p, 50)
        try:
            ad = _xml_etiket_temizle(paket.get("ad"))[:200]
            anahtar = paket.get("anahtar")
            if not ad or not anahtar:
                continue
            dukkan = _xml_dagitim_dukkani(paket.get("dukkan"))
            stok = paket.get("stok")
            fiyat = _xml_fiyat_oku(paket.get("fiyat"))
            adaylar = indeks.get(anahtar) or []
            if not adaylar:
                if stok == 0 or not paket.get("kayda_uygun") or fiyat is None:
                    continue
                if (anahtar, dukkan) in manuel_adlar:
                    continue
                satis = _xml_satis_fiyati(fiyat, kar_orani)
                if satis is None:
                    continue
                yeni_stok = stok if isinstance(stok, int) and stok > 0 else 1
                yeni_urun = Urun(
                    dukkan_kodu=dukkan, lot_no=sonraki_lot(dukkan), urun_adi=ad,
                    kategori=kategori_ad_temizle(paket.get("kategori") or "Genel"),
                    acilis_fiyati=satis, guncel_fiyat=satis, hemen_al_fiyati=_xml_hemen_al_fiyati(satis),
                    tanitim_yazisi=_xml_etiket_temizle(paket.get("aciklama"))[:4000],
                    fotograflar=_xml_gorsel_listesi(paket.get("gorseller")),
                    video="", ses_dosyasi="", durum="Aktif", silindi_mi=False,
                    kaynak_tipi="xml", stok_adedi=yeni_stok, xml_kaynak_url=hedef_url,
                )
                if hasattr(yeni_urun, "eklenme_tarihi") and getattr(yeni_urun, "eklenme_tarihi", None) is None:
                    yeni_urun.eklenme_tarihi = datetime.now(timezone.utc)
                db.session.add(yeni_urun)
                indeks.setdefault(anahtar, []).append(yeni_urun)
                kaydet()
                continue
            for aday in adaylar:
                if (aday.dukkan_kodu or "") in _XML_OTOMATIK_HARIC:
                    continue
                if (getattr(aday, "kaynak_tipi", None) or "manuel") != "xml":
                    continue
                if _stok_senkron_dokunulmaz(aday, on_teklif_idler):
                    continue
                if stok == 0:
                    if (aday.durum or "") in ("Satıldı", "satildi"):
                        continue
                    _xml_cop_kutusuna(aday, simdi)
                    kaydet()
                    continue
                yeni_stok = stok if isinstance(stok, int) and stok > 0 else max(int(aday.stok_adedi or 1), 1)
                eski_durum = aday.durum or ""
                if eski_durum in ("Satıldı", "satildi", "Pasif") or aday.silindi_mi:
                    aday.durum = "Aktif"
                    aday.kazanan_adi = "Yok"
                    aday.kazanan_id = None
                    aday.guncel_fiyat = float(aday.acilis_fiyati or 0)
                aday.silindi_mi = False
                aday.silinme_tarihi = None
                aday.stok_adedi = yeni_stok
                aday.xml_kaynak_url = hedef_url
                if fiyat is not None:
                    satis = _xml_satis_fiyati(fiyat, kar_orani)
                    if satis is None:
                        continue
                    aday.acilis_fiyati = satis
                    aday.guncel_fiyat = satis
                    aday.hemen_al_fiyati = _xml_hemen_al_fiyati(satis)
                elif not float(aday.hemen_al_fiyati or 0):
                    aday.hemen_al_fiyati = _xml_hemen_al_fiyati(aday.acilis_fiyati)
                kaydet()
        except Exception as hata:
            db.session.rollback()
            print(f"XML stok satırı atlandı: {hata}")

    for idx_u, urun in enumerate(xml_urunler, 1):
        gevent_dongu_nefes(idx_u, 50)
        try:
            if (urun.dukkan_kodu or "") in _XML_OTOMATIK_HARIC:
                continue
            if (getattr(urun, "kaynak_tipi", None) or "manuel") != "xml":
                continue
            if urun.silindi_mi or (urun.durum or "") in ("Satıldı", "satildi"):
                continue
            if _xml_metin_sade(urun.urun_adi) in harita:
                continue
            if _stok_senkron_dokunulmaz(urun, on_teklif_idler):
                continue
            _xml_cop_kutusuna(urun, simdi)
            kaydet()
        except Exception as hata:
            db.session.rollback()
            print(f"XML stok düşümü atlandı: {hata}")
    db.session.commit()
    gevent_nefes_al()


def _xml_kota_kalan_saniye(kaynak):
    try:
        bitis = float((kaynak or {}).get("kota_bitis") or 0)
    except (TypeError, ValueError):
        return 0
    kalan = int(bitis - time.time())
    return kalan if kalan > 0 else 0


def _xml_kota_bekleme_yazisi(saniye):
    saniye = max(0, int(saniye or 0))
    saat, dakika = saniye // 3600, (saniye % 3600) // 60
    return f"{saat} sa {dakika} dk" if saat else f"{max(1, dakika)} dk"


def _xml_kota_baslat(kaynak):
    kaynak["kota_bitis"] = time.time() + (3 * 60 * 60)
    kaynak["son_hata"] = "Kota aşıldı. Yeniden deneme için kalan süre: " + _xml_kota_bekleme_yazisi(3 * 60 * 60)


def _xml_toptanci_listesi_oku():
    ham = _ayar_degeri(_XML_STOK_AYAR_LISTE)
    if not ham:
        return []
    try:
        veri = json.loads(ham)
    except (TypeError, ValueError):
        return []
    if not isinstance(veri, list):
        return []
    temiz, gorulen = [], set()
    for kayit in veri:
        if not isinstance(kayit, dict):
            continue
        url = str(kayit.get("url") or "").strip()[:500]
        if not url.lower().startswith(("http://", "https://")) or url in gorulen:
            continue
        gorulen.add(url)
        ad = str(kayit.get("ad") or "Toptancı").strip()[:80] or "Toptancı"
        try:
            kota_bitis = float(kayit.get("kota_bitis") or 0)
        except (TypeError, ValueError):
            kota_bitis = 0
        temiz.append({
            "id": str(kayit.get("id") or uuid.uuid4().hex)[:40],
            "ad": ad, "url": url, "aktif": bool(kayit.get("aktif", True)),
            "kar_orani": _xml_kar_sayisi(kayit.get("kar_orani")),
            "son_senkron": str(kayit.get("son_senkron") or "").strip()[:40],
            "son_hata": str(kayit.get("son_hata") or "").strip()[:240],
            "kota_bitis": kota_bitis,
        })
        kalan = _xml_kota_kalan_saniye(temiz[-1])
        temiz[-1]["kota_bitis"] = float(temiz[-1]["kota_bitis"] or 0) if kalan else 0
        temiz[-1]["kota_kalan"] = _xml_kota_bekleme_yazisi(kalan) if kalan else ""
        if kalan:
            temiz[-1]["son_hata"] = "Kota aşıldı. Yeniden deneme için kalan süre: " + temiz[-1]["kota_kalan"]
    return temiz


def _xml_toptanci_listesi_yaz(liste):
    _ayar_yaz(_XML_STOK_AYAR_LISTE, json.dumps(liste, ensure_ascii=False))


def _xml_kaynaksiz_urunleri_bagla(url):
    hedef = str(url or "").strip()[:500]
    if not hedef.lower().startswith(("http://", "https://")):
        return
    Urun.query.filter(Urun.kaynak_tipi == "xml", or_(Urun.xml_kaynak_url.is_(None), Urun.xml_kaynak_url == "")).update(
        {Urun.xml_kaynak_url: hedef}, synchronize_session=False
    )


def _xml_toptanci_listesini_hazirla():
    liste = _xml_toptanci_listesi_oku()
    if liste:
        return liste
    eski = (_ayar_degeri(_XML_STOK_AYAR_URL) or "").strip()[:500]
    if not eski.lower().startswith(("http://", "https://")):
        return []
    liste = [{"id": "keskin-hediyelik", "ad": "Keskin Hediyelik", "url": eski, "aktif": True, "kar_orani": 0.0, "son_senkron": (_ayar_degeri(_XML_STOK_AYAR_ZAMAN) or "").strip()[:40], "son_hata": ""}]
    _xml_toptanci_listesi_yaz(liste)
    _xml_kaynaksiz_urunleri_bagla(eski)
    db.session.commit()
    return liste


def _xml_toptanci_ekle(ad, url, kar_orani=None):
    url = str(url or "").strip()[:500]
    if not url.lower().startswith(("http://", "https://")):
        raise ValueError("XML linki http veya https olmalı.")
    liste = _xml_toptanci_listesini_hazirla()
    ad = str(ad or "").strip()[:80]
    for kayit in liste:
        if kayit["url"] == url:
            if ad:
                kayit["ad"] = ad
            kayit["aktif"] = True
            if kar_orani is not None:
                kayit["kar_orani"] = _xml_kar_sayisi(kar_orani)
            _xml_toptanci_listesi_yaz(liste)
            db.session.commit()
            return liste
    if not ad:
        ad = "Keskin Hediyelik" if not liste else "Toptancı"
    liste.append({"id": uuid.uuid4().hex, "ad": ad, "url": url, "aktif": True, "kar_orani": _xml_kar_sayisi(kar_orani), "son_senkron": "", "son_hata": ""})
    _xml_toptanci_listesi_yaz(liste)
    if len(liste) == 1:
        _ayar_yaz(_XML_STOK_AYAR_URL, url)
        _xml_kaynaksiz_urunleri_bagla(url)
    db.session.commit()
    return liste


def _xml_hata_kisa(hata):
    import traceback

    metin = "".join(traceback.format_exception_only(type(hata), hata)).strip()
    kareler = traceback.extract_tb(hata.__traceback__)
    if kareler:
        son = kareler[-1]
        metin = "%s:%s %s %s" % (os.path.basename(son.filename), son.lineno, son.name, metin)
    return metin.replace("\n", " ")[:240]


_XML_STOK_CALISIYOR = False
_XML_STOK_BASLAMA = 0.0
_XML_STOK_NESIL = 0
_XML_STOK_GOVDE_OZET = {}


def _xml_govde_ozeti(ham):
    veri = ham.encode("utf-8") if isinstance(ham, str) else bytes(ham or b"")
    return hashlib.sha256(veri).hexdigest()


def xml_stok_senkron_calistir(yalniz_id=None, zorla=False):
    global _XML_STOK_CALISIYOR, _XML_STOK_BASLAMA, _XML_STOK_NESIL
    simdi = time.time()
    if _XML_STOK_CALISIYOR and simdi - _XML_STOK_BASLAMA < 480:
        print("XML stok senkronu zaten çalışıyor.", flush=True)
        return
    _XML_STOK_NESIL += 1
    nesil = _XML_STOK_NESIL
    _XML_STOK_CALISIYOR = True
    _XML_STOK_BASLAMA = simdi
    try:
        with app.app_context():
            try:
                liste = _xml_toptanci_listesini_hazirla()
                secilen = [k for k in liste if k.get("id") == yalniz_id] if yalniz_id else [k for k in liste if k.get("aktif")]
                if not secilen:
                    return
                for kaynak in secilen:
                    try:
                        url = kaynak["url"]
                        kalan = _xml_kota_kalan_saniye(kaynak)
                        if kalan and not zorla:
                            kaynak["son_hata"] = "Kota aşıldı. Yeniden deneme için kalan süre: " + _xml_kota_bekleme_yazisi(kalan)
                            print("[XML] kota beklemesi, istek atılmadı: " + kaynak["son_hata"], flush=True)
                            continue
                        if zorla and kalan:
                            kaynak["kota_bitis"] = 0
                        _oturumu_birak()
                        gevent_nefes_al()
                        ham = _xml_ayri_is(lambda: _xml_kaynagi_indir(url), 45)
                        gevent_nefes_al()
                        if not _xml_govde_urun_icerir(ham):
                            raise ValueError("İndirilen gövdede ürün kaydı yok.")
                        kayitlar = _xml_ayri_is(lambda: _xml_stok_kayitlarini_oku(ham), 60)
                        gevent_nefes_al()
                        if not kayitlar:
                            raise ValueError("XML indirildi ama ürün satırı ayıklanamadı.")
                        harita = {}
                        for idx_h, p in enumerate(kayitlar, 1):
                            gevent_dongu_nefes(idx_h, 50)
                            if p.get("anahtar"):
                                harita[p["anahtar"]] = p
                        if not harita:
                            raise ValueError("XML ürün adları ayıklanamadı.")
                        zaman = _stok_zaman_metni()
                        ozet = _xml_ayri_is(lambda: _xml_govde_ozeti(ham), 15)
                        _onbellege_yukle(url, zaman, harita)
                        if not zorla and _XML_STOK_GOVDE_OZET.get(url) == ozet:
                            kaynak["son_senkron"] = zaman
                            kaynak["son_hata"] = ""
                            kaynak["kota_bitis"] = 0
                            print(f"XML stok değişmedi, veritabanı yazımı atlandı: {len(harita)} ürün.", flush=True)
                        else:
                            _xml_stok_veritabanina_uygula(url, harita)
                            _XML_STOK_GOVDE_OZET[url] = ozet
                            kaynak["son_senkron"] = zaman
                            kaynak["son_hata"] = ""
                            kaynak["kota_bitis"] = 0
                            print(f"XML stok önbelleği güncellendi: {len(harita)} ürün.", flush=True)
                    except _XmlHtmlAtlandi as hata:
                        db.session.rollback()
                        kaynak["son_hata"] = str(hata).replace("\n", " ")[:240]
                    except _XmlKotaAsildi:
                        db.session.rollback()
                        _xml_kota_baslat(kaynak)
                    except Exception as hata:
                        if _xml_kota_yaniti_mi(hata):
                            db.session.rollback()
                            _xml_kota_baslat(kaynak)
                            continue
                        db.session.rollback()
                        kaynak["son_hata"] = _xml_hata_kisa(hata)
                _xml_toptanci_listesi_yaz(liste)
                if liste:
                    _ayar_yaz(_XML_STOK_AYAR_URL, liste[0]["url"])
                    if liste[0].get("son_senkron"):
                        _ayar_yaz(_XML_STOK_AYAR_ZAMAN, liste[0]["son_senkron"])
                db.session.commit()
            except Exception as hata:
                db.session.rollback()
                print(f"XML stok senkronu atlandı: {hata}", flush=True)
            finally:
                db.session.remove()
    except Exception as hata:
        print(f"XML stok senkronu izole edildi: {hata}", flush=True)
    finally:
        if nesil == _XML_STOK_NESIL:
            _XML_STOK_CALISIYOR = False


def _xml_stok_zaman_dongusu():
    socketio.sleep(30)
    while True:
        try:
            xml_stok_senkron_calistir()
        except Exception as hata:
            print(f"XML stok senkronu atlandı: {hata}")
        socketio.sleep(_XML_STOK_ARALIK_SANIYE)


def xml_stok_zamanlayiciyi_baslat():
    global _XML_STOK_ZAMANLAYICI_BASLADI
    if _XML_STOK_ZAMANLAYICI_BASLADI:
        return
    _XML_STOK_ZAMANLAYICI_BASLADI = True
    socketio.start_background_task(_xml_stok_zaman_dongusu)


def _xml_toptanci_yaniti(liste, mesaj=""):
    ilk = liste[0] if liste else {}
    cevap = {"success": True, "toptancilar": liste, "url": ilk.get("url") or "", "aktif": bool(ilk.get("aktif")), "son_guncelleme": ilk.get("son_senkron") or ""}
    if mesaj:
        cevap["mesaj"] = mesaj
    return jsonify(cevap)


def _xml_toptanci_senkronu_baslat(kaynak_id=None):
    socketio.start_background_task(xml_stok_senkron_calistir, kaynak_id, True)


@app.route("/api/xml-toptancilar", methods=["GET", "POST"])
@admin_required
def xml_toptancilar_api():
    try:
        if request.method == "GET":
            return _xml_toptanci_yaniti(_xml_toptanci_listesini_hazirla())
        veri = request.get_json(silent=True) or {}
        liste = _xml_toptanci_listesini_hazirla()
        kaynak_id = str(veri.get("id") or "").strip()
        if veri.get("sil") and kaynak_id:
            liste = [k for k in liste if k.get("id") != kaynak_id]
            _xml_toptanci_listesi_yaz(liste)
            db.session.commit()
            return _xml_toptanci_yaniti(liste, "Toptancı XML kaydı silindi.")
        if kaynak_id and "kar_orani" in veri and not veri.get("url") and not veri.get("senkron") and not veri.get("sil"):
            oran = _xml_kar_sayisi(veri.get("kar_orani"))
            for kaynak in liste:
                if kaynak.get("id") == kaynak_id:
                    kaynak["kar_orani"] = oran
                    _XML_STOK_GOVDE_OZET.pop(kaynak.get("url"), None)
            _xml_toptanci_listesi_yaz(liste)
            db.session.commit()
            return _xml_toptanci_yaniti(liste, f"Kâr oranı %{oran:g} kaydedildi. Önbellek temizlendi; fiyat bir sonraki senkronda yenilenir.")
        if kaynak_id and "aktif" in veri and not veri.get("url") and not veri.get("senkron"):
            for kaynak in liste:
                if kaynak.get("id") == kaynak_id:
                    kaynak["aktif"] = bool(veri.get("aktif"))
            _xml_toptanci_listesi_yaz(liste)
            db.session.commit()
            return _xml_toptanci_yaniti(liste, "Toptancı durumu güncellendi.")
        if veri.get("senkron") and kaynak_id:
            _xml_toptanci_senkronu_baslat(kaynak_id)
            return _xml_toptanci_yaniti(liste, "Bu toptancı için senkron başlatıldı.")
        url = str(veri.get("url") or "").strip()
        if not url:
            return jsonify({"success": False, "mesaj": "XML linki gerekli."})
        liste = _xml_toptanci_ekle(veri.get("ad"), url, veri.get("kar_orani"))
        _xml_toptanci_senkronu_baslat()
        return _xml_toptanci_yaniti(liste, "Toptancı XML listesine kaydedildi. Arka planda senkron başlayacak.")
    except ValueError as hata:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": str(hata)})
    except Exception as hata:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": f"Toptancı listesi kaydedilemedi: {hata}"}), 500


@app.route("/api/xml-stok-senkron", methods=["GET", "POST"])
@admin_required
def xml_stok_senkron_api():
    try:
        if request.method == "GET":
            return _xml_toptanci_yaniti(_xml_toptanci_listesini_hazirla())
        veri = request.get_json(silent=True) or {}
        liste = _xml_toptanci_ekle(veri.get("ad"), veri.get("url"), veri.get("kar_orani"))
        _xml_toptanci_senkronu_baslat()
        return _xml_toptanci_yaniti(liste, "Otomatik stok senkronizasyonu kaydedildi. Arka planda çalışacak.")
    except ValueError as hata:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": str(hata)})
    except Exception as hata:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": f"Stok senkronu kaydedilemedi: {hata}"}), 500


_MANUEL_FIYAT_YEDEK = "manuel_fiyat_yedek"


def _manuel_fiyata_oran(deger, carpan):
    try:
        sayi = float(deger or 0)
    except (TypeError, ValueError):
        return 0.0
    if sayi <= 0:
        return 0.0
    return float(int(round(sayi * carpan)))


@app.route("/api/manuel-kar", methods=["POST"])
@admin_required
def manuel_kar_api():
    veri = request.get_json(silent=True) or {}
    try:
        if veri.get("geri_al"):
            ham = _ayar_degeri(_MANUEL_FIYAT_YEDEK)
            try:
                yedek = json.loads(ham) if ham else {}
            except (TypeError, ValueError):
                yedek = {}
            satirlar = yedek.get("urunler") if isinstance(yedek, dict) else None
            if not satirlar:
                return jsonify({"success": False, "mesaj": "Geri alınacak fiyat kaydı yok."})
            donen = 0
            for idx_g, kayit in enumerate(satirlar, 1):
                gevent_dongu_nefes(idx_g, 50)
                if not isinstance(kayit, dict):
                    continue
                try:
                    urun = db.session.get(Urun, int(kayit.get("id")))
                except (TypeError, ValueError):
                    urun = None
                if urun is None or (getattr(urun, "kaynak_tipi", None) or "manuel") != "manuel":
                    continue
                urun.acilis_fiyati = float(kayit.get("acilis") or 0)
                urun.guncel_fiyat = float(kayit.get("guncel") or 0)
                urun.hemen_al_fiyati = float(kayit.get("hemen_al") or 0)
                donen += 1
                if donen % 50 == 0:
                    db.session.commit()
                    gevent_nefes_al()
            _ayar_yaz(_MANUEL_FIYAT_YEDEK, "")
            db.session.commit()
            return jsonify({"success": True, "mesaj": f"Son fiyat artışı geri alındı. {donen} manuel ürün eski fiyatına döndü."})

        oran = _xml_kar_sayisi(veri.get("oran"))
        if oran <= 0:
            return jsonify({"success": False, "mesaj": "Uygulanacak kâr oranı 0'dan büyük olmalı."})
        carpan = 1 + oran / 100.0
        on_teklif_idler = {s[0] for s in db.session.query(OnTeklif.urun_id).distinct() if s[0]}
        urunler = Urun.query.filter(Urun.kaynak_tipi == "manuel", or_(Urun.silindi_mi.is_(False), Urun.silindi_mi.is_(None))).all()
        yedek, uygulanan, atlanan = [], 0, 0
        for idx_mk, urun in enumerate(urunler, 1):
            gevent_dongu_nefes(idx_mk, 50)
            if (urun.durum or "") in ("Satıldı", "satildi", "Pasif"):
                continue
            if _stok_senkron_dokunulmaz(urun, on_teklif_idler):
                atlanan += 1
                continue
            acilis = float(urun.acilis_fiyati or 0)
            if acilis <= 0:
                continue
            guncel = float(urun.guncel_fiyat if urun.guncel_fiyat is not None else acilis)
            hemen = float(urun.hemen_al_fiyati or 0)
            yedek.append({"id": urun.id, "acilis": acilis, "guncel": guncel, "hemen_al": hemen})
            urun.acilis_fiyati = _manuel_fiyata_oran(acilis, carpan)
            urun.guncel_fiyat = _manuel_fiyata_oran(guncel, carpan)
            urun.hemen_al_fiyati = _manuel_fiyata_oran(hemen, carpan) if hemen > 0 else _xml_hemen_al_fiyati(urun.acilis_fiyati)
            uygulanan += 1
            if uygulanan % 50 == 0:
                db.session.commit()
                gevent_nefes_al()
        if not yedek:
            return jsonify({"success": False, "mesaj": "Fiyat uygulanacak manuel ürün yok. XML ürünlerine dokunulmadı."})
        _ayar_yaz(_MANUEL_FIYAT_YEDEK, json.dumps({"oran": oran, "zaman": _stok_zaman_metni(), "urunler": yedek}, ensure_ascii=False))
        db.session.commit()
        mesaj = f"Kendi ürünlerinize %{oran:g} uygulandı. {uygulanan} manuel ürün güncellendi."
        if atlanan:
            mesaj += f" Açık teklifi olan {atlanan} ürün atlandı."
        mesaj += " XML ürünleri değişmedi. Yanlışsa Son Fiyat Artışını Geri Al kullanılabilir."
        return jsonify({"success": True, "mesaj": mesaj, "uygulanan": uygulanan, "atlanan": atlanan})
    except Exception as hata:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": f"Manuel kâr işlemi tamamlanamadı: {hata}"}), 500

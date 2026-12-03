"""XML Laboratuvarı: XML/Excel/CSV tarama, sınıflandırma kuralları, önizleme, dağıtım ve temizlik rotaları."""

import html
import json
import os
import re
from datetime import datetime

import requests
import urllib3
from flask import jsonify, request
from sqlalchemy import and_, func, or_

from moduller.cekirdek import (
    DUKKANLAR,
    _oturumu_birak,
    admin_required,
    app,
    basedir,
    db,
    kategori_ad_temizle,
    socketio,
    suan_utc,
)
from moduller.web_panel.modeller import Urun
from moduller.web_panel.yonetim_ve_lojistik import _bos_rapor_yaz, _rapor_yolu

_xml_besleme = {"link": "", "kuyruk": []}

_XML_ONIZLEME = 100
_XML_LAB_BAYT = 40 * 1024 * 1024
_XML_URUN_ETIKETLERI = {"item", "urun", "product", "entry", "offer"}
_XML_AD_ETIKETLERI = {
    "title", "name", "ad", "baslik", "urunadi", "urun_adi", "productname", "product_name",
}
_XML_ACIKLAMA_ETIKETLERI = {
    "description", "aciklama", "tanitim", "tanitim_yazisi", "detail", "summary", "long_description",
}
_XML_KATEGORI_ETIKETLERI = {
    "category", "kategori", "product_type", "google_product_category", "kategoriler",
}
_XML_FIYAT_ONCELIK = (
    "fiyat", "fiyat1", "fiyat2", "satisfiyati", "bayifiyati", "psf",
    "listefiyati", "price", "saleprice", "regularprice", "tutar",
    "birimfiyat", "kdvdahilfiyat", "kdvharicfiyat", "genelfiyat",
    "urunfiyati", "fiyattl", "pricewithvat",
)
_XML_STOK_ONCELIK = (
    "stok", "stock", "stokadedi", "stokadet", "quantity", "qty", "miktar", "adet",
)
_XML_GORSEL_ETIKETLERI = {
    "image", "image_link", "gorsel", "picture", "img", "foto", "fotograf",
    "image_url", "resim", "additional_image_link", "resim_url",
}
_XML_AD_BASLIKLARI = {
    "ad", "urun", "urun adi", "urunadi", "name", "title", "baslik",
    "product", "product name", "productname",
}
_XML_ACIKLAMA_BASLIKLARI = {
    "aciklama", "description", "tanitim", "tanitim yazisi", "detay", "detail",
}
_XML_KATEGORI_BASLIKLARI = {"kategori", "category", "product type", "producttype"}
_XML_FIYAT_BASLIKLARI = _XML_FIYAT_ONCELIK
_XML_GORSEL_BASLIKLARI = {
    "gorsel", "resim", "image", "image link", "foto", "fotograf",
    "picture", "resim url", "image url",
}
_XML_MODELARABA_IFADELER = (
    "klasik araba", "model araba", "diecast", "maket araba", "koleksiyon araba",
    "metal araba", "vosvos", "1:18", "1:24", "1:32", "1:43", "1:64",
    "hot wheels", "matchbox",
)
_XML_VARSAYILAN_KURALLAR = (
    ("modelaraba", _XML_MODELARABA_IFADELER),
    ("plak", ("plak", "pikap", "kaset", "cd")),
    ("retro", (
        "retro", "nostalji", "hediyelik", "biblo", "küre", "kar küresi",
        "müzik kutusu", "nostaljik", "çerçeve", "kupa", "termos", "anahtarlık",
    )),
    ("evyasam", (
        "mobilya", "avize", "lamba", "mutfak", "salon", "dekor", "dekorasyon",
        "aydınlatma", "abajur", "masa", "sandalye", "organizer", "düzenleyici",
        "banyo", "havlu",
    )),
    ("tekstil", ("tekstil", "nevresim", "halı", "kilim", "giyim")),
    ("gumus", ("gumus", "925", "telkari")),
    ("bakir", ("bakir", "pirinc", "sahan", "ibrik", "maden", "bronz")),
    ("porselen", ("porselen", "seramik", "cini", "fincan", "tabak", "vazo")),
    ("elektronik", (
        "elektrik", "elektronik", "radyo", "pikap", "plak", "kamera", "saat",
        "şarj", "kablo", "kulaklık", "hoparlör", "bluetooth", "powerbank",
        "akıllı saat", "led", "adaptör", "usb",
    )),
    ("hirdavat", (
        "hirdavat", "nalbur", "alet", "matkap", "anahtar", "tornavida", "pense",
        "anahtar takımı", "ölçü", "metre", "tamir", "el aletleri", "yapıştırıcı", "bant",
    )),
    ("kozmetik", ("kozmetik", "parfum", "bakim", "krem")),
    ("bijuteri", ("bijuteri", "kolye", "kupe", "bileklik", "yuzuk")),
    ("antika", ("antika", "osmanli", "koleksiyon", "eski")),
    ("tasarim", ("tasarim", "dekoratif", "retro", "vintage", "lamba", "aydinlatma")),
    ("toptan", ("toptan", "koli", "seri")),
    ("karma", (
        "oyuncak", "peluş", "bebek", "lego", "puzzle", "yapboz",
        "figür", "kutu oyunu", "çocuk", "eğitici",
    )),
)
_XML_OTOMATIK_HARIC = frozenset({"diger"})
_XML_MODELARABA_YALIN = frozenset({"model", "modeller", "modelleri", "araba"})
_XML_MODELARABA_ENGEL = (
    "kerata", "çekecek", "elbise", "kıyafet", "tişört", "gömlek", "pantolon",
    "bebek arabası", "pazar arabası", "alışveriş arabası",
)


def _havuzda_calistir(islem, zaman_asimi):
    import gevent

    try:
        return gevent.get_hub().threadpool.spawn(islem).get(timeout=zaman_asimi)
    except gevent.Timeout as hata:
        raise TimeoutError("XML havuzu zaman asimi") from hata


def _xml_kural_yolu():
    if os.path.isdir("/var/data"):
        os.makedirs("/var/data", exist_ok=True)
        kalici = "/var/data/xml_laboratuvar_kurallar.json"
        if os.path.isfile(kalici):
            return kalici
        yerel = os.path.join(basedir, "instance", "xml_laboratuvar_kurallar.json")
        if os.path.isfile(yerel):
            try:
                import shutil
                shutil.copy2(yerel, kalici)
            except OSError:
                return yerel
        return kalici
    os.makedirs(os.path.join(basedir, "instance"), exist_ok=True)
    return os.path.join(basedir, "instance", "xml_laboratuvar_kurallar.json")


def _xml_metin_sade(metin):
    s = html.unescape(str(metin or "")).casefold()
    s = s.replace("i\u0307", "i")
    s = s.translate(str.maketrans({
        "ı": "i", "ş": "s", "ğ": "g", "ü": "u", "ö": "o", "ç": "c",
        "â": "a", "î": "i", "û": "u",
    }))
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split())


def _xml_etiket_temizle(metin):
    duz = re.sub(r"<[^>]+>", " ", html.unescape(str(metin or "")))
    return " ".join(duz.split())


def _xml_kural_listesi():
    yol = _xml_kural_yolu()
    if not os.path.isfile(yol):
        return []
    try:
        with open(yol, "r", encoding="utf-8") as dosya:
            ham = json.load(dosya)
    except (OSError, ValueError, TypeError):
        return []
    if not isinstance(ham, list):
        return []
    temiz = []
    gorulen = set()
    for kayit in ham:
        if not isinstance(kayit, dict):
            continue
        kelime = _xml_metin_sade(kayit.get("kelime"))
        dukkan = str(kayit.get("dukkan") or "").strip().lower()
        if (
            not kelime
            or dukkan not in DUKKANLAR
            or dukkan in _XML_OTOMATIK_HARIC
            or (dukkan == "modelaraba" and not _xml_modelaraba_adayi_kabul("modelaraba", kelime, False))
            or kelime in gorulen
        ):
            continue
        gorulen.add(kelime)
        temiz.append({"kelime": kelime, "dukkan": dukkan})
    return temiz


def _xml_kural_yaz(kurallar):
    yol = _xml_kural_yolu()
    with open(yol, "w", encoding="utf-8") as dosya:
        json.dump(kurallar, dosya, ensure_ascii=False, indent=2)


def _xml_kelime_var(metin, kelime):
    hedef = _xml_metin_sade(kelime)
    if not hedef or not metin:
        return False
    return f" {hedef} " in f" {metin} "


_XML_MODELARABA_IZIN = frozenset(_xml_metin_sade(kelime) for kelime in _XML_MODELARABA_IFADELER)


def _xml_kategori_karma_mi(kategori):
    metin = _xml_metin_sade(kategori)
    if not metin:
        return False
    if "oyuncak" in metin:
        return True
    return "ahsap egitici" in metin


def _xml_modelaraba_baslik_engelli(ad):
    baslik = _xml_metin_sade(ad)
    if not baslik:
        return False
    for kelime in _XML_MODELARABA_ENGEL:
        if _xml_kelime_var(baslik, kelime):
            return True
    return False


def _xml_modelaraba_adayi_kabul(dukkan, kelime, baslik_engelli):
    if dukkan != "modelaraba":
        return True
    if baslik_engelli:
        return False
    sade = _xml_metin_sade(kelime)
    if not sade or sade in _XML_MODELARABA_YALIN:
        return False
    return sade in _XML_MODELARABA_IZIN


def _xml_dagitim_dukkani(kod):
    kod = str(kod or "").strip().lower()
    if kod in DUKKANLAR and kod not in _XML_OTOMATIK_HARIC:
        return kod
    return "karma"


def _xml_varsayilan_kural_listesi():
    liste = []
    for dukkan, kelimeler in _XML_VARSAYILAN_KURALLAR:
        if dukkan in _XML_OTOMATIK_HARIC:
            continue
        for kelime in kelimeler:
            liste.append({"kelime": kelime, "dukkan": dukkan, "yerlesik": True})
    return liste


def _xml_dukkan_siniflandir(ad, aciklama="", kategori="", kurallar=None):
    if _xml_kategori_karma_mi(kategori):
        return "karma"
    metin = _xml_metin_sade(" ".join([str(ad or ""), str(aciklama or ""), str(kategori or "")]))
    baslik_engelli = _xml_modelaraba_baslik_engelli(ad)
    if kurallar is None:
        kurallar = _xml_kural_listesi()
    for kural in kurallar:
        hedef = str(kural.get("dukkan") or "").strip().lower()
        if hedef in _XML_OTOMATIK_HARIC:
            continue
        if not _xml_modelaraba_adayi_kabul(hedef, kural.get("kelime"), baslik_engelli):
            continue
        if _xml_kelime_var(metin, kural.get("kelime")):
            return _xml_dagitim_dukkani(hedef)
    for dukkan, kelimeler in _XML_VARSAYILAN_KURALLAR:
        if dukkan in _XML_OTOMATIK_HARIC:
            continue
        for kelime in kelimeler:
            if not _xml_modelaraba_adayi_kabul(dukkan, kelime, baslik_engelli):
                continue
            if _xml_kelime_var(metin, kelime):
                return _xml_dagitim_dukkani(dukkan)
    return "karma"


def _xml_fiyat_oku(ham):
    if ham is None:
        return None
    try:
        if ham != ham:
            return None
    except Exception:
        pass
    if isinstance(ham, bool):
        return None
    if isinstance(ham, (int, float)):
        sayi = float(ham)
        return sayi if sayi > 0 else None
    metin = re.sub(r"[^\d,.\-]", "", str(ham).strip())
    if not metin or metin in {"-", ".", ",", "-."}:
        return None
    if "," in metin and "." in metin:
        if metin.rfind(",") > metin.rfind("."):
            metin = metin.replace(".", "").replace(",", ".")
        else:
            metin = metin.replace(",", "")
    elif "," in metin:
        parcalar = metin.split(",")
        if len(parcalar[-1]) == 3 and len(parcalar) > 1 and all(p.isdigit() for p in parcalar):
            metin = "".join(parcalar)
        else:
            metin = metin.replace(".", "").replace(",", ".")
    elif "." in metin:
        parcalar = metin.split(".")
        if len(parcalar[-1]) == 3 and len(parcalar) > 1 and all(p.isdigit() for p in parcalar):
            metin = "".join(parcalar)
    try:
        sayi = float(metin)
    except (TypeError, ValueError):
        return None
    return sayi if sayi > 0 else None


def _xml_gorsel_listesi(ham):
    if ham is None:
        return []
    parcalar = list(ham) if isinstance(ham, (list, tuple)) else re.split(r"[\s,;|]+", str(ham))
    adresler = []
    for parca in parcalar:
        adres = str(parca or "").strip()
        if adres.lower().startswith(("http://", "https://")) and adres not in adresler:
            adresler.append(adres[:1000])
        if len(adresler) >= 8:
            break
    return adresler


def _xml_yerel_ad(etiket):
    return str(etiket or "").rsplit("}", 1)[-1].strip().lower()


def _xml_etiket_anahtari(etiket):
    s = _xml_yerel_ad(etiket).casefold().replace("i\u0307", "i")
    s = s.translate(str.maketrans({
        "ı": "i", "ş": "s", "ğ": "g", "ü": "u", "ö": "o", "ç": "c",
        "â": "a", "î": "i", "û": "u",
    }))
    return re.sub(r"[^a-z0-9]", "", s)


def _xml_stok_sayisi(ham):
    if ham is None:
        return None
    metin = str(ham).strip()
    if not metin:
        return None
    deger = _xml_fiyat_oku(metin)
    if deger is not None:
        return deger
    rakam = re.sub(r"[^\d]", "", re.sub(r"[^\d,.\-]", "", metin))
    if rakam and set(rakam) == {"0"}:
        return 0.0
    return None


def _xml_alan_metinleri(eleman, anahtarlar):
    bulunan = {}
    for cocuk in eleman.iter():
        if cocuk is eleman:
            continue
        anahtar = _xml_etiket_anahtari(cocuk.tag)
        if anahtar not in anahtarlar or anahtar in bulunan:
            continue
        if any(_xml_yerel_ad(alt.tag) in _XML_URUN_ETIKETLERI for alt in list(cocuk)):
            continue
        metin = " ".join(cocuk.itertext()).strip()
        if metin:
            bulunan[anahtar] = metin
    return bulunan


def _xml_eleman_stok_adedi(eleman):
    try:
        bulunan = _xml_alan_metinleri(eleman, set(_XML_STOK_ONCELIK))
    except Exception:
        return None
    for anahtar in _XML_STOK_ONCELIK:
        if anahtar not in bulunan:
            continue
        adet = _xml_stok_sayisi(bulunan[anahtar])
        if adet is None:
            continue
        try:
            return max(0, int(float(adet)))
        except (TypeError, ValueError):
            continue
    return None


def _xml_kayit_paketle(ad, aciklama, kategori, fiyat, gorseller, kurallar=None, stok_sifir=False, stok=None):
    ad = _xml_etiket_temizle(ad)[:200]
    if not ad:
        return None
    aciklama = _xml_etiket_temizle(aciklama)[:4000]
    kategori = _xml_etiket_temizle(kategori)[:100]
    try:
        fiyat = _xml_fiyat_oku(fiyat)
    except Exception:
        fiyat = None
    try:
        gorseller = _xml_gorsel_listesi(gorseller)
    except Exception:
        gorseller = []
    stok_adet = None
    if stok is not None:
        try:
            sayi = stok if isinstance(stok, (int, float)) and not isinstance(stok, bool) else _xml_stok_sayisi(stok)
            if sayi is not None:
                stok_adet = max(0, int(float(sayi)))
        except (TypeError, ValueError):
            stok_adet = None
    if stok_adet == 0:
        stok_sifir = True
    nedenler = []
    if stok_sifir:
        nedenler.append("stok 0")
    elif fiyat is None:
        nedenler.append("fiyat yok")
    return {
        "ad": ad, "aciklama": aciklama, "kategori": kategori or "Genel",
        "fiyat": fiyat, "stok": stok_adet, "gorseller": gorseller,
        "dukkan": _xml_dukkan_siniflandir(ad, aciklama, kategori, kurallar),
        "kayda_uygun": not nedenler, "neden": ", ".join(nedenler),
    }


def _xml_fiyat_bul(eleman):
    bulunan = _xml_alan_metinleri(eleman, set(_XML_FIYAT_ONCELIK))
    for anahtar in _XML_FIYAT_ONCELIK:
        if anahtar not in bulunan:
            continue
        fiyat = _xml_fiyat_oku(bulunan[anahtar])
        if fiyat is not None:
            return fiyat
    return None


def _xml_stok_sifir_mi(eleman):
    bulunan = _xml_alan_metinleri(eleman, set(_XML_STOK_ONCELIK))
    for anahtar in _XML_STOK_ONCELIK:
        if anahtar not in bulunan:
            continue
        if _xml_stok_sayisi(bulunan[anahtar]) == 0:
            return True
    return False


def _xml_eleman_metinleri(eleman, etiketler):
    bulunan = []
    for cocuk in eleman.iter():
        if cocuk is eleman:
            continue
        if _xml_yerel_ad(cocuk.tag) not in etiketler:
            continue
        if any(_xml_yerel_ad(alt.tag) in _XML_URUN_ETIKETLERI for alt in list(cocuk)):
            continue
        metin = " ".join(cocuk.itertext()).strip()
        if metin:
            bulunan.append(metin)
    return bulunan


def _xml_bloktan_urun(eleman, kurallar):
    try:
        adlar = _xml_eleman_metinleri(eleman, _XML_AD_ETIKETLERI)
        if not adlar:
            return None
        aciklamalar = _xml_eleman_metinleri(eleman, _XML_ACIKLAMA_ETIKETLERI)
        kategoriler = _xml_eleman_metinleri(eleman, _XML_KATEGORI_ETIKETLERI)
        gorseller = []
        for metin in _xml_eleman_metinleri(eleman, _XML_GORSEL_ETIKETLERI):
            gorseller.extend(_xml_gorsel_listesi(metin))
        return _xml_kayit_paketle(
            adlar[0], " ".join(aciklamalar), " ".join(kategoriler),
            _xml_fiyat_bul(eleman), gorseller, kurallar,
            stok_sifir=_xml_stok_sifir_mi(eleman), stok=_xml_eleman_stok_adedi(eleman),
        )
    except Exception:
        return None


def _xml_metinden_urunler(metin, kurallar):
    import xml.etree.ElementTree as ET

    metin = _xml_metin_onar(metin)
    urunler = []
    try:
        kok = ET.fromstring(metin)
    except Exception:
        kok = None
    if kok is not None:
        for eleman in kok.iter():
            if _xml_yerel_ad(eleman.tag) not in _XML_URUN_ETIKETLERI:
                continue
            if any(_xml_yerel_ad(cocuk.tag) in _XML_URUN_ETIKETLERI for cocuk in list(eleman)):
                continue
            paket = _xml_bloktan_urun(eleman, kurallar)
            if paket:
                urunler.append(paket)
        if urunler:
            return urunler
    parcalar = re.findall(r"<(?:item|urun|product|entry|offer)\b[\s\S]*?</(?:item|urun|product|entry|offer)>", metin or "", flags=re.IGNORECASE)
    for blok in parcalar:
        try:
            parca = ET.fromstring(blok)
        except Exception:
            continue
        paket = _xml_bloktan_urun(parca, kurallar)
        if paket:
            urunler.append(paket)
    return urunler


def _xml_tablo_alani(basliklar, kayit, hedefler):
    for baslik in basliklar:
        if _xml_metin_sade(baslik) in hedefler:
            return kayit.get(baslik)
    return None


def _xml_tablo_oncelikli(basliklar, kayit, oncelik):
    harita = {}
    for baslik in basliklar:
        anahtar = re.sub(r"[^a-z0-9]", "", _xml_metin_sade(baslik))
        if anahtar and anahtar not in harita:
            harita[anahtar] = baslik
    for anahtar in oncelik:
        if anahtar in harita:
            return kayit.get(harita[anahtar])
    return None


def _xml_tablodan_urunler(ham, uzanti, kurallar):
    import io
    import pandas as pd

    if uzanti == ".csv":
        son_hata = None
        tablo = None
        for ayirac in (",", ";", "\t"):
            try:
                aday = pd.read_csv(io.BytesIO(ham), sep=ayirac, dtype=str)
            except Exception as hata:
                son_hata = hata
                continue
            tablo = aday
            if len(aday.columns) > 1:
                break
        if tablo is None:
            raise ValueError(f"CSV okunamadı: {son_hata}")
    else:
        tablo = pd.read_excel(io.BytesIO(ham), dtype=str)
    tablo = tablo.where(pd.notnull(tablo), None)
    basliklar = list(tablo.columns)
    urunler = []
    for _, satir in tablo.iterrows():
        kayit = satir.to_dict()
        try:
            stok_ham = _xml_tablo_oncelikli(basliklar, kayit, _XML_STOK_ONCELIK)
            paket = _xml_kayit_paketle(
                _xml_tablo_alani(basliklar, kayit, _XML_AD_BASLIKLARI),
                _xml_tablo_alani(basliklar, kayit, _XML_ACIKLAMA_BASLIKLARI),
                _xml_tablo_alani(basliklar, kayit, _XML_KATEGORI_BASLIKLARI),
                _xml_tablo_oncelikli(basliklar, kayit, _XML_FIYAT_ONCELIK),
                _xml_tablo_alani(basliklar, kayit, _XML_GORSEL_BASLIKLARI),
                kurallar, stok_sifir=_xml_stok_sayisi(stok_ham) == 0, stok=stok_ham,
            )
        except Exception:
            paket = None
        if paket:
            urunler.append(paket)
    return urunler


def _xml_kaynagi_coz(ham, uzanti):
    kurallar = _xml_kural_listesi()
    if uzanti in {".xlsx", ".xls", ".csv"}:
        return _xml_tablodan_urunler(ham, uzanti, kurallar)
    metin = ham.decode("utf-8-sig", errors="replace") if isinstance(ham, (bytes, bytearray)) else str(ham or "")
    return _xml_metinden_urunler(metin, kurallar)


def _xml_dagilim_metni(urunler):
    sayilar = {kod: 0 for kod in DUKKANLAR}
    for urun in urunler:
        kod = _xml_dagitim_dukkani(urun.get("dukkan"))
        sayilar[kod] = sayilar.get(kod, 0) + 1
    parcalar = [f"{kod}: {adet} ürün" for kod, adet in sayilar.items() if adet]
    return ", ".join(parcalar), {kod: adet for kod, adet in sayilar.items() if adet}


def _xml_onizleme(urunler):
    return [
        {
            "ad": urun.get("ad") or "",
            "dukkan": _xml_dagitim_dukkani(urun.get("dukkan")),
            "dukkan_ad": (DUKKANLAR.get(_xml_dagitim_dukkani(urun.get("dukkan"))) or {}).get("ad") or "",
            "fiyat": urun.get("fiyat"),
            "gorsel": bool(urun.get("gorseller")),
            "kayda_uygun": bool(urun.get("kayda_uygun")),
            "neden": urun.get("neden") or "",
        }
        for urun in urunler[:_XML_ONIZLEME]
    ]


def _xml_tarama_yaniti(urunler, kaynak):
    dagilim_metni, dagilim = _xml_dagilim_metni(urunler)
    uygun = sum(1 for urun in urunler if urun.get("kayda_uygun"))
    atlanan = len(urunler) - uygun
    ornek = min(_XML_ONIZLEME, len(urunler))
    return {
        "success": True,
        "mesaj": (
            f"{len(urunler)} ürün tarandı, veritabanına yazılmadı. "
            f"{dagilim_metni or 'dağılım yok'}. Kayda uygun: {uygun}, atlanan: {atlanan}. "
            f"Tabloda ilk {ornek} satır örnek; sayaç ve aktarım tüm listeyi kullanır."
        ),
        "kaynak": kaynak, "toplam": len(urunler), "kayda_uygun": uygun,
        "atlanan": atlanan, "dagilim": dagilim, "onizleme": _xml_onizleme(urunler),
    }


def _xml_metin_onar(metin):
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(metin or "").lstrip("\ufeff"))


def _xml_govde_urun_icerir(ham):
    ornek = bytes(ham[:65536]).decode("utf-8-sig", "replace") if isinstance(ham, (bytes, bytearray)) else str(ham or "")[:65536]
    kucuk = ornek.lower()
    return any(parca in kucuk for parca in ("<urun", "<product", "<item", "<offer", "<entry"))


def _xml_govde_html_mi(ham):
    ornek = bytes(ham[:65536]).decode("utf-8-sig", "replace") if isinstance(ham, (bytes, bytearray)) else str(ham or "")[:65536]
    kucuk = ornek.lower()
    return "<html" in kucuk or "<!doctype" in kucuk


class _XmlHtmlAtlandi(Exception):
    pass


class _XmlKotaAsildi(Exception):
    pass


def _xml_ham_soket_sinifi():
    try:
        from gevent.monkey import get_original, is_module_patched

        if is_module_patched("socket"):
            orig_socket = get_original("socket", "socket")
            orig_coz = get_original("socket", "getaddrinfo")
            if callable(orig_socket) and callable(orig_coz):
                return orig_socket, orig_coz
    except Exception:
        pass
    import socket

    return socket.socket, socket.getaddrinfo


def _xml_ham_baglan(adres, zaman):
    orig_socket, orig_coz = _xml_ham_soket_sinifi()
    host, port = adres[0], int(adres[1])
    sure = 5 if not zaman else float(zaman)
    son = None
    try:
        kayitlar = orig_coz(host, port, 0, 1)
    except Exception as hata:
        son = hata
        kayitlar = []
    for res in kayitlar:
        af, socktype, proto, _canon, sa = res
        sock = None
        try:
            sock = orig_socket(af, socktype, proto)
            try:
                sock.settimeout(sure)
            except Exception:
                pass
            sock.connect(sa)
            return sock
        except Exception as hata:
            son = hata
            if sock is not None:
                try:
                    sock.close()
                except Exception:
                    pass
    if son:
        raise son
    raise OSError("XML soketi açılamadı.")


def _xml_orijinal_baglan():
    def _bagla(adres, zaman):
        def _ac():
            return _xml_ham_baglan(adres, zaman)

        try:
            import gevent

            yesil = type(gevent.getcurrent()).__name__ == "Greenlet"
        except Exception:
            yesil = False
        if not yesil:
            return _ac()
        try:
            return gevent.get_hub().threadpool.spawn(_ac).get(timeout=max(1.0, float(zaman or 5) + 1.0))
        except BaseException as hata:
            if type(hata).__name__ == "Timeout":
                raise TimeoutError("XML soketi zaman aşımı") from hata
            raise

    return _bagla


class _XmlSslSoket:
    def __init__(self, sslobj, ham):
        self._ssl = sslobj
        self._ham = ham

    def recv(self, boyut):
        return self._ssl.read(boyut)

    def sendall(self, veri):
        kalan = veri
        while kalan:
            yazilan = self._ssl.write(kalan)
            if not yazilan:
                raise OSError("XML soketine yazılamadı.")
            kalan = kalan[yazilan:]

    def close(self):
        try:
            self._ssl.shutdown()
        except Exception:
            pass
        try:
            self._ham.close()
        except Exception:
            pass


def _xml_tls_sar(sock, host):
    import _ssl
    import ssl

    ctx = _ssl._SSLContext(ssl.PROTOCOL_TLS)
    ctx.check_hostname = False
    ctx.verify_mode = _ssl.CERT_NONE
    try:
        sslobj = ctx._wrap_socket(sock, False, host, owner=sock, session=None)
    except TypeError:
        sslobj = ctx._wrap_socket(sock, False, host)
    sslobj.do_handshake()
    return _XmlSslSoket(sslobj, sock)


def _xml_parcacik_coz(ham):
    parcalar = []
    yer = 0
    while yer < len(ham):
        satir = ham.find(b"\r\n", yer)
        if satir < 0:
            break
        try:
            boyut = int(ham[yer:satir].split(b";", 1)[0].strip() or b"0", 16)
        except ValueError:
            break
        if boyut == 0:
            break
        bas = satir + 2
        parcalar.append(ham[bas:bas + boyut])
        yer = bas + boyut + 2
    return b"".join(parcalar)


def _xml_soket_govdesi(sock, sinir):
    veri = b""
    while b"\r\n\r\n" not in veri:
        parca = sock.recv(65536)
        if not parca:
            break
        veri += parca
        if len(veri) > sinir:
            raise ValueError("XML yanıtı 40 MB sınırını aşıyor.")
    if b"\r\n\r\n" not in veri:
        raise ValueError("XML yanıt başlığı okunamadı.")
    baslik_ham, govde = veri.split(b"\r\n\r\n", 1)
    satirlar = baslik_ham.decode("iso-8859-1", "replace").split("\r\n")
    try:
        kod = int(satirlar[0].split(" ", 2)[1])
    except (IndexError, ValueError):
        kod = 0
    basliklar = {}
    for satir in satirlar[1:]:
        if ":" not in satir:
            continue
        ad, deger = satir.split(":", 1)
        basliklar[ad.strip().lower()] = deger.strip()
    uzunluk = basliklar.get("content-length", "")
    if uzunluk.isdigit():
        hedef = int(uzunluk)
        while len(govde) < hedef:
            parca = sock.recv(65536)
            if not parca:
                break
            govde += parca
            if len(baslik_ham) + 4 + len(govde) > sinir:
                raise ValueError("XML yanıtı 40 MB sınırını aşıyor.")
        govde = govde[:hedef]
    else:
        while True:
            parca = sock.recv(65536)
            if not parca:
                break
            govde += parca
            if len(govde) > sinir:
                raise ValueError("XML yanıtı 40 MB sınırını aşıyor.")
    if "chunked" in basliklar.get("transfer-encoding", "").lower():
        govde = _xml_parcacik_coz(govde)
    kodlama = basliklar.get("content-encoding", "").lower()
    if "gzip" in kodlama:
        import gzip

        govde = gzip.decompress(govde)
    elif "deflate" in kodlama:
        import zlib

        try:
            govde = zlib.decompress(govde)
        except zlib.error:
            govde = zlib.decompress(govde, -zlib.MAX_WBITS)
    if len(govde) > sinir:
        raise ValueError("XML yanıtı 40 MB sınırını aşıyor.")
    return kod, basliklar, govde


def _xml_soketle_indir(url, sinir):
    from urllib.parse import urljoin, urlsplit

    bagla = _xml_orijinal_baglan()
    adres = str(url)
    for _adim in range(6):
        parca = urlsplit(adres)
        if parca.scheme not in ("http", "https") or not parca.hostname:
            raise ValueError("XML linki http veya https olmalı.")
        yol = parca.path or "/"
        if parca.query:
            yol = yol + "?" + parca.query
        port = parca.port or (443 if parca.scheme == "https" else 80)
        sock = bagla((parca.hostname, port), 10)
        try:
            sock.settimeout(25)
        except Exception:
            pass
        try:
            if parca.scheme == "https":
                sock = _xml_tls_sar(sock, parca.hostname)
            host = parca.hostname if parca.port in (None, 80, 443) else "%s:%s" % (parca.hostname, parca.port)
            istek = (
                "GET %s HTTP/1.1\r\nHost: %s\r\n"
                "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36\r\n"
                "Accept: application/xml,text/xml,application/octet-stream,*/*;q=0.8\r\n"
                "Accept-Encoding: gzip, deflate\r\nConnection: close\r\n\r\n"
            ) % (yol, host)
            sock.sendall(istek.encode("ascii", "ignore"))
            kod, basliklar, govde = _xml_soket_govdesi(sock, sinir)
        finally:
            try:
                sock.close()
            except Exception:
                pass
        if kod in (301, 302, 303, 307, 308):
            yer = basliklar.get("location") or ""
            if not yer:
                raise ValueError("HTTP %s yönlendirme adresi yok." % kod)
            adres = urljoin(adres, yer)
            continue
        if kod >= 400 or kod < 200:
            raise ValueError("HTTP %s" % kod)
        if len(govde) < 32:
            raise ValueError("XML gövdesi boş.")
        return govde
    raise ValueError("XML yönlendirmesi çok uzun.")


def _xml_govde_denetle(ham):
    if len(ham) > _XML_LAB_BAYT:
        raise ValueError("XML yanıtı 40 MB sınırını aşıyor.")
    if len(ham) < 32:
        raise ValueError("XML gövdesi boş.")
    return ham


def _xml_kota_yaniti_mi(ham):
    metin = bytes(ham[:12000]).decode("utf-8", "replace") if isinstance(ham, (bytes, bytearray)) else str(ham or "")[:12000]
    sade = metin.casefold().replace("i\u0307", "i")
    for eski, yeni in (("ı", "i"), ("ş", "s"), ("ğ", "g"), ("ü", "u"), ("ö", "o"), ("ç", "c")):
        sade = sade.replace(eski, yeni)
    return "istek sayisi asildi" in sade


def _xml_kisa_bekle(saniye):
    try:
        from gevent.monkey import get_original

        uyu = get_original("time", "sleep")
    except Exception:
        uyu = None
    if callable(uyu):
        uyu(saniye)


def _xml_kaynagi_indir(url):
    if not str(url or "").lower().startswith(("http://", "https://")):
        raise ValueError("XML linki http veya https olmalı.")
    urllib3.disable_warnings()
    iz = {"kod": "", "adres": str(url)}

    def _sayfa_uyarisi(ham):
        metin = bytes(ham[:8000]).decode("utf-8", "replace") if isinstance(ham, (bytes, bytearray)) else str(ham or "")[:8000]
        eslesme = re.search(r"<title[^>]*>(.*?)</title>", metin, flags=re.IGNORECASE | re.DOTALL)
        ozet = re.sub(r"\s+", " ", eslesme.group(1)).strip() if eslesme else re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", metin)).strip()
        return "HTTP %s | %s | %s" % (iz.get("kod") or "?", iz.get("adres") or str(url), (ozet or "boş yanıt")[:120])

    def _requests_ile():
        yanit = requests.get(
            str(url), verify=False, timeout=(10, 25), allow_redirects=True,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                "Accept": "application/xml,text/xml,application/octet-stream,*/*;q=0.8",
            },
        )
        iz["kod"] = yanit.status_code
        iz["adres"] = str(getattr(yanit, "url", None) or url)
        govde = yanit.content or b""
        if _xml_kota_yaniti_mi(govde) or _xml_kota_yaniti_mi(yanit.text or ""):
            raise _XmlKotaAsildi("XML istek sayısı aşıldı. Daha sonra tekrar deneyiniz.")
        if yanit.status_code >= 400:
            raise ValueError(("HTTP %s %s" % (yanit.status_code, (yanit.text or "").replace("\n", " ")[:180])).strip())
        return _xml_govde_denetle(govde)

    def _bir_kez():
        try:
            return _requests_ile()
        except ValueError:
            raise
        except Exception as hata:
            try:
                return _xml_soketle_indir(str(url), _XML_LAB_BAYT)
            except Exception as yedek:
                raise ValueError("XML indirilemedi: %s | yedek: %s" % (hata, yedek)) from yedek

    son_hata = None
    for deneme in range(2):
        try:
            ham = _bir_kez()
            if _xml_kota_yaniti_mi(ham):
                raise _XmlKotaAsildi("XML istek sayısı aşıldı. Daha sonra tekrar deneyiniz.")
            if _xml_govde_urun_icerir(ham):
                return ham
            if _xml_govde_html_mi(ham):
                uyari = "Kaynak ürün XML'i yerine HTML döndürdü. " + _sayfa_uyarisi(ham)
                print("[XML] " + uyari, flush=True)
                raise _XmlHtmlAtlandi(uyari)
            son_hata = ValueError("Kaynak ürün XML'i yerine başka bir sayfa döndürdü. " + _sayfa_uyarisi(ham))
        except (_XmlHtmlAtlandi, _XmlKotaAsildi):
            raise
        except ValueError as hata:
            if _xml_kota_yaniti_mi(hata):
                raise _XmlKotaAsildi("XML istek sayısı aşıldı. Daha sonra tekrar deneyiniz.") from hata
            if "40 MB" in str(hata):
                raise
            son_hata = hata
        except Exception as hata:
            if _xml_kota_yaniti_mi(hata):
                raise _XmlKotaAsildi("XML istek sayısı aşıldı. Daha sonra tekrar deneyiniz.") from hata
            son_hata = hata
        if deneme < 1:
            try:
                import gevent

                gevent.sleep(2)
            except Exception:
                _xml_kisa_bekle(2)
    raise (son_hata or ValueError("XML indirilemedi."))


def _xml_ayri_is(islem, zaman_asimi):
    return _havuzda_calistir(islem, zaman_asimi)


def _xml_kaynagini_ayikla(ham, uzanti):
    return _havuzda_calistir(lambda: _xml_kaynagi_coz(ham, uzanti), 180)


@app.route("/excel-rapor-sil", methods=["POST"])
@admin_required
def excel_rapor_sil():
    yol = _rapor_yolu()
    if os.path.isfile(yol):
        os.remove(yol)
    return jsonify({"success": True, "mesaj": "Excel raporu silindi."})


@app.route("/excel-rapor-sifirla", methods=["POST"])
@admin_required
def excel_rapor_sifirla():
    _bos_rapor_yaz(_rapor_yolu())
    return jsonify({"success": True, "mesaj": "Excel raporu sıfırlandı."})


@app.route("/excel-rapor-yukle", methods=["POST"])
@admin_required
def excel_rapor_yukle():
    dosya = request.files.get("dosya")
    if not dosya or not dosya.filename:
        return jsonify({"success": False, "mesaj": "Excel dosyası seçilmedi."})
    dosya.save(_rapor_yolu())
    return jsonify({"success": True, "mesaj": "Excel raporu yeni dosyayla güncellendi."})


@app.route("/xml-link-temizle", methods=["POST"])
@admin_required
def xml_link_temizle():
    _xml_besleme["link"] = ""
    _xml_besleme["kuyruk"] = []
    return jsonify({"success": True, "mesaj": "XML linki ve laboratuvar kuyruğu temizlendi."})


@app.route("/api/xml-laboratuvar-kurallar", methods=["GET", "POST"])
@admin_required
def xml_laboratuvar_kurallar():
    try:
        if request.method == "GET":
            return jsonify({"success": True, "kurallar": _xml_kural_listesi(), "varsayilan": _xml_varsayilan_kural_listesi()})
        veri = request.get_json(silent=True) or {}
        kurallar = _xml_kural_listesi()
        silinen = _xml_metin_sade(veri.get("sil"))
        if silinen:
            kurallar = [k for k in kurallar if k["kelime"] != silinen]
            _xml_kural_yaz(kurallar)
            return jsonify({"success": True, "kurallar": kurallar, "mesaj": "Kural silindi."})
        kelime = _xml_metin_sade(veri.get("kelime"))
        dukkan = str(veri.get("dukkan") or "").strip().lower()
        if not kelime:
            return jsonify({"success": False, "mesaj": "Kelime gerekli."})
        if dukkan == "modelaraba" and not _xml_modelaraba_adayi_kabul("modelaraba", kelime, False):
            return jsonify({"success": False, "mesaj": "Klasik Arabalar yalnız net araba ifadesiyle eşleşir. model, modeller ve modelleri kullanılamaz."})
        if dukkan in _XML_OTOMATIK_HARIC:
            return jsonify({"success": False, "mesaj": "Diğer - Her Şey otomatik dağıtımın dışındadır."})
        if dukkan not in DUKKANLAR:
            return jsonify({"success": False, "mesaj": "Dükkan kodu geçersiz."})
        kurallar = [k for k in kurallar if k["kelime"] != kelime]
        kurallar.append({"kelime": kelime, "dukkan": dukkan})
        _xml_kural_yaz(kurallar)
        return jsonify({"success": True, "kurallar": kurallar, "mesaj": f"{kelime}={dukkan} kuralı kaydedildi."})
    except Exception as hata:
        return jsonify({"success": False, "mesaj": str(hata)}), 500


@app.route("/toplu-urun-yukle", methods=["POST"])
@admin_required
def toplu_urun_yukle():
    try:
        _oturumu_birak()
        dosya = request.files.get("dosya")
        url = (request.form.get("xml_url") or "").strip()
        if dosya and getattr(dosya, "filename", ""):
            uzanti = os.path.splitext(dosya.filename)[1].lower()
            if uzanti not in {".xml", ".xlsx", ".xls", ".csv"}:
                return jsonify({"success": False, "mesaj": "Dosya .xml, .xlsx, .xls veya .csv olmalı."})
            ham = dosya.read(_XML_LAB_BAYT + 1)
            if not ham:
                return jsonify({"success": False, "mesaj": "Dosya boş."})
            if len(ham) > _XML_LAB_BAYT:
                return jsonify({"success": False, "mesaj": "Dosya 40 MB sınırını aşıyor."})
            urunler = _xml_kaynagini_ayikla(ham, uzanti)
            kaynak = dosya.filename
            _xml_besleme["link"] = ""
        elif url:
            ham = _havuzda_calistir(lambda: _xml_kaynagi_indir(url), 60)
            urunler = _xml_kaynagini_ayikla(ham, ".xml")
            kaynak = url
            _xml_besleme["link"] = url
        else:
            return jsonify({"success": False, "mesaj": "XML linki veya dosya yok."})
        if not urunler:
            return jsonify({"success": False, "mesaj": "Taranan kaynakta ürün satırı bulunamadı."})
        _xml_besleme["kuyruk"] = urunler
        return jsonify(_xml_tarama_yaniti(urunler, kaynak))
    except Exception as hata:
        return jsonify({"success": False, "mesaj": f"Tarama tamamlanamadı: {hata}"})


@app.route("/api/xml-dagitimi-onayla", methods=["POST"])
@admin_required
def xml_dagitimi_onayla():
    from moduller.xml_ve_botlar.stok_senkron import _xml_hemen_al_fiyati, _xml_kar_orani, _xml_satis_fiyati

    kuyruk = list(_xml_besleme.get("kuyruk") or [])
    if not kuyruk:
        return jsonify({"success": False, "mesaj": "Onaylanacak tarama yok. Önce laboratuvarda analiz edin."})
    lot_sayaclari = {}
    eklenen, guncellenen, korunan, atlanan = [], [], [], []

    def sonraki_lot(dukkan):
        if dukkan not in lot_sayaclari:
            en_yuksek = db.session.query(func.max(Urun.lot_no)).filter(Urun.dukkan_kodu == dukkan, Urun.silindi_mi.is_(False)).scalar()
            lot_sayaclari[dukkan] = int(en_yuksek or 0)
        lot_sayaclari[dukkan] += 1
        return lot_sayaclari[dukkan]

    try:
        dagitim_kari = _xml_kar_orani(_xml_besleme.get("link"))
        for sira, urun in enumerate(kuyruk, start=1):
            try:
                if not isinstance(urun, dict) or not urun.get("kayda_uygun"):
                    atlanan.append({"sira": sira, "ad": (urun or {}).get("ad") if isinstance(urun, dict) else "", "neden": (urun or {}).get("neden") if isinstance(urun, dict) else "bozuk satır"})
                    continue
                dukkan = _xml_dagitim_dukkani(urun.get("dukkan"))
                fiyat = _xml_fiyat_oku(urun.get("fiyat"))
                gorseller = _xml_gorsel_listesi(urun.get("gorseller"))
                ad = _xml_etiket_temizle(urun.get("ad"))[:200]
                if fiyat is None or not ad:
                    atlanan.append({"sira": sira, "ad": ad, "neden": "fiyat eksik"})
                    continue
                try:
                    stok_adet = int(urun.get("stok")) if urun.get("stok") is not None else 1
                except (TypeError, ValueError):
                    stok_adet = 1
                if stok_adet <= 0:
                    stok_adet = 1
                satis = _xml_satis_fiyati(fiyat, dagitim_kari)
                if satis is None:
                    atlanan.append({"sira": sira, "ad": ad, "neden": "fiyat eksik"})
                    continue
                adaylar = Urun.query.filter(Urun.dukkan_kodu == dukkan, Urun.urun_adi == ad, Urun.durum == "Aktif", Urun.silindi_mi.is_(False)).order_by(Urun.id.asc()).all()
                kisisel = [a for a in adaylar if (getattr(a, "kaynak_tipi", None) or "manuel") != "xml"]
                if kisisel:
                    korunan.append({"sira": sira, "ad": ad, "dukkan": dukkan})
                    continue
                if adaylar:
                    hedef = adaylar[0]
                    eski_acilis = float(hedef.acilis_fiyati or 0)
                    eski_guncel = float(hedef.guncel_fiyat if hedef.guncel_fiyat is not None else eski_acilis)
                    kazanan = (hedef.kazanan_adi or "").strip()
                    acik_pey = kazanan not in ("", "Yok") or eski_guncel > eski_acilis
                    hedef.acilis_fiyati = satis
                    if not acik_pey:
                        hedef.guncel_fiyat = satis
                    hedef.fotograflar = gorseller
                    hedef.tanitim_yazisi = _xml_etiket_temizle(urun.get("aciklama"))[:4000]
                    hedef.kaynak_tipi = "xml"
                    hedef.stok_adedi = stok_adet
                    hedef.hemen_al_fiyati = _xml_hemen_al_fiyati(satis)
                    if _xml_besleme.get("link"):
                        hedef.xml_kaynak_url = str(_xml_besleme.get("link"))[:500]
                    db.session.commit()
                    guncellenen.append({"dukkan": dukkan, "lot_no": hedef.lot_no, "ad": ad})
                    if (len(eklenen) + len(guncellenen)) % 25 == 0:
                        _oturumu_birak()
                        socketio.sleep(0)
                    continue
                lot_no = sonraki_lot(dukkan)
                yeni_urun = Urun(
                    dukkan_kodu=dukkan, lot_no=lot_no, urun_adi=ad,
                    kategori=kategori_ad_temizle(urun.get("kategori") or "Genel"),
                    acilis_fiyati=satis, guncel_fiyat=satis, hemen_al_fiyati=_xml_hemen_al_fiyati(satis),
                    tanitim_yazisi=_xml_etiket_temizle(urun.get("aciklama"))[:4000],
                    fotograflar=gorseller, video="", ses_dosyasi="",
                    durum="Aktif", silindi_mi=False, kaynak_tipi="xml", stok_adedi=stok_adet,
                    xml_kaynak_url=(str(_xml_besleme.get("link") or "")[:500] or None),
                )
                if hasattr(yeni_urun, "eklenme_tarihi") and getattr(yeni_urun, "eklenme_tarihi", None) is None:
                    yeni_urun.eklenme_tarihi = datetime.now()
                db.session.add(yeni_urun)
                db.session.commit()
                eklenen.append({"dukkan": dukkan, "lot_no": lot_no, "ad": ad})
                if (len(eklenen) + len(guncellenen)) % 25 == 0:
                    _oturumu_birak()
                    socketio.sleep(0)
            except Exception as hata:
                db.session.rollback()
                atlanan.append({"sira": sira, "ad": str((urun or {}).get("ad") if isinstance(urun, dict) else "")[:200], "neden": str(hata)})
        if not eklenen and not guncellenen and not korunan:
            db.session.rollback()
            return jsonify({"success": False, "mesaj": "Kayda uygun ürün yok. Eksik fiyatlı veya görselsiz satırlar atlandı.", "eklendi": 0, "guncellendi": 0, "korundu": 0, "kaydedilen": 0, "atlanan": len(atlanan), "hatalar": atlanan[:20]})
        db.session.commit()
        _xml_besleme["kuyruk"] = []
        ozet = {}
        for kayit in eklenen:
            ozet[kayit["dukkan"]] = ozet.get(kayit["dukkan"], 0) + 1
        return jsonify({
            "success": True,
            "mesaj": f"Yeni eklenen: {len(eklenen)}. Güncellenen XML ürünü: {len(guncellenen)}. Korunan kişisel ürün: {len(korunan)}. Atlanan: {len(atlanan)}.",
            "eklendi": len(eklenen), "guncellendi": len(guncellenen), "korundu": len(korunan),
            "kaydedilen": len(eklenen), "atlanan": len(atlanan), "dagilim": ozet, "hatalar": atlanan[:20],
        })
    except Exception as hata:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": f"Aktarım tamamlanamadı: {hata}"}), 500


_SATILDI_DURUMLARI = ("Satıldı", "satıldı", "SATILDI", "satildi", "Satildi")


def _vitrindeki_satilmamis(sorgu):
    return sorgu.filter(
        or_(Urun.silindi_mi.is_(False), Urun.silindi_mi.is_(None)),
        or_(Urun.durum.is_(None), Urun.durum == "", ~Urun.durum.in_(_SATILDI_DURUMLARI)),
    )


def _xml_kaynakli_urun_kosulu():
    kosullar = [
        func.lower(func.coalesce(Urun.kaynak_tipi, "")) == "xml",
        func.length(func.coalesce(Urun.xml_kaynak_url, "")) > 0,
    ]
    kod_kolonu = getattr(Urun, "xml_kodu", None)
    if kod_kolonu is not None:
        kosullar.append(func.length(func.coalesce(kod_kolonu, "")) > 0)
    return and_(
        or_(*kosullar),
        Urun.tedarikci_id.is_(None),
        ~func.lower(func.coalesce(Urun.kaynak_tipi, "")).like("tedarikci:%"),
    )


@app.route("/api/xml-urunleri-temizle", methods=["POST"])
@admin_required
def xml_urunleri_temizle():
    try:
        simdi = suan_utc()
        temizlenen = _vitrindeki_satilmamis(Urun.query.filter(_xml_kaynakli_urun_kosulu())).update(
            {Urun.silindi_mi: True, Urun.silinme_tarihi: simdi}, synchronize_session=False,
        )
        db.session.commit()
        adet = int(temizlenen or 0)
        return jsonify({"success": True, "temizlenen": adet, "mesaj": f"{adet} eski XML ürünü çöp kutusuna alındı. Kendi manuel ürünleriniz ve satılmış kayıtlar duruyor."})
    except Exception as hata:
        db.session.rollback()
        return jsonify({"success": False, "temizlenen": 0, "mesaj": "Temizlik işlemi tamamlanamadı.", "error": str(hata)}), 500


@app.route("/api/dukkan-katalog-temizle", methods=["POST"])
@admin_required
def dukkan_katalog_temizle():
    try:
        veri = request.get_json(silent=True) or {}
        ham = veri.get("dukkan_id", None)
        if ham is None:
            ham = veri.get("dukkan", None)
        if ham is None:
            ham = request.form.get("dukkan_id") or request.form.get("dukkan")
        kod = str(ham or "").strip().lower()
        if kod not in DUKKANLAR:
            return jsonify({"success": False, "mesaj": "Seçili dükkan bulunamadı."}), 400
        kayitlar = _vitrindeki_satilmamis(Urun.query.filter(Urun.dukkan_kodu == kod)).all()
        simdi = suan_utc()
        for urun in kayitlar:
            urun.silindi_mi = True
            urun.silinme_tarihi = simdi
        db.session.commit()
        dukkan_ad = (DUKKANLAR.get(kod) or {}).get("ad") or kod
        return jsonify({"success": True, "temizlenen": len(kayitlar), "dukkan": kod, "mesaj": f"{dukkan_ad} dükkanında {len(kayitlar)} satılmamış aktif ürün çöp kutusuna alındı. Satılmış kayıtlar ve diğer dükkanlar duruyor."})
    except Exception as hata:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": f"Dükkan kataloğu temizlenemedi: {hata}"}), 500

"""Mezat sahne yönetimi, pey/pazarlık kuralları, geri sayım ve 7/24 otonom motor (`moduller/yayin_koprusu`)."""

import math
import os
import re
import threading
import time
import traceback
from datetime import datetime, timezone

from flask import request, session
from gevent.lock import BoundedSemaphore
from sqlalchemy import or_, text
from sqlalchemy.exc import DBAPIError, OperationalError

import diger_canli_kapi
import diger_canli_sahne
try:
    import gevent as _gevent
except Exception:
    _gevent = None
from moduller.cekirdek import (
    DUKKANLAR,
    _oturumu_birak,
    _sabit_esit,
    _yerel_adres_mi,
    anasayfa_onbellek_sil,
    app,
    bota_haber_ver,
    db,
    dukkan_dogrula,
    dukkan_kalici_durum,
    gevent_nefes_al,
    oda_kilitleri,
    odalar,
    socketio,
)
from moduller.web_panel.modeller import (
    Kullanici,
    OnTeklif,
    Urun,
    UrunTakip,
    _urun_kolon_adlari,
    kurumsal_bilgileri_oku,
    urunu_kazanana_sepete_ekle,
)
from moduller.xml_ve_botlar.stok_senkron import stok_satis_sonrasi_dus
from moduller.yayin_koprusu.spiker_ses import (
    _hazir_secere,
    _iki_odayi,
    _sahne_sesini_kes,
    ahmet_kisa_acilis_seslendir,
    ahmet_satis_cumlesi,
    ahmet_secere_metni,
    ahmet_usta_anons_yap,
    ahmet_zaferi_seslendir,
)

if dukkan_kalici_durum is None:
    try:
        import dukkan_kalici_durum as _dukkan_kalici_durum

        dukkan_kalici_durum = _dukkan_kalici_durum
    except Exception:
        dukkan_kalici_durum = None

_canli_otorite = set()
_otonom_sahipleri = set()
_son_otonom_hata = {}
_otonom_dongu_calisiyor = {}
_otonom_toplu_islem = False
_otonom_toplu_nesil = 0

_SON_ONBES_MESAJ = "Son 15 saniye yenilendi"
_SESSIZLIK_KALIPLARI = (
    "Burada mısınız dostlar, salon çok sessiz kaldı! {eser} {pey} lirada duruyor, bu fiyata bu parça kaçmaz, kim artırıyor?",
    "Ayıp oluyor ama uyandınız mı? {eser} {pey} lirada naz yapıyor, bir el kalksın da ben de nefes alayım.",
    "Mikrofon bende, salon uykuda. {eser} için {pey} lira konuşuluyor, sadece bakanlar değil alanlar kazansın!",
    "Dostlar çay soğumadan bir pey gelsin. {eser} {pey} lirada bekliyor, kaçırırsanız sonra bana bakmayın.",
)
_sessizlik_sira = 0

_TUTAR_BIRLER = {
    "bir": 1, "iki": 2, "üç": 3, "uc": 3, "dört": 4, "dort": 4,
    "beş": 5, "bes": 5, "altı": 6, "alti": 6, "yedi": 7, "sekiz": 8, "dokuz": 9,
    "sıfır": 0, "sifir": 0,
}
_TUTAR_ONLAR = {
    "on": 10, "yirmi": 20, "otuz": 30, "kırk": 40, "kirk": 40, "elli": 50,
    "altmış": 60, "altmis": 60, "yetmiş": 70, "yetmis": 70, "seksen": 80, "doksan": 90,
}

_KUMBARA_CAPRAZ = []
_KUMBARA_CAPRAZ_KILIT = BoundedSemaphore(1)
_KUMBARA_CAPRAZ_SIRA = 9000000
_KUMBARA_CAPRAZ_YUKLENDI = False
_KUMBARA_CAPRAZ_TAVAN = 500

_SATIS_KAPI_KILIT = threading.Lock()
_SATIS_TUR_KAYIT = {}
_SATIS_MUSTERI_KAYIT = {}
_SATIS_DEFTERI = []
_SATIS_TUR_OMUR_SN = 600.0
_SATIS_MUSTERI_PENCERE_SN = 10.0
_SATIS_REDIS_LUA = """
if redis.call('EXISTS', KEYS[1]) == 1 then return 0 end
if ARGV[1] == '1' and redis.call('EXISTS', KEYS[2]) == 1 then return 0 end
redis.call('SET', KEYS[1], '1', 'EX', 600)
if ARGV[1] == '1' then redis.call('SET', KEYS[2], '1', 'EX', 10) end
return 1
"""


def _urun_duz_alanlar(urun):
    """commit() öncesi ORM alanlarını düz int/str değerlerine kopyalar."""
    bos = {
        "urun_id": None,
        "lot_no": "",
        "baslik": "",
        "guncel_fiyat": 0.0,
        "stok_adedi": 0,
        "kazanan_id": None,
        "kazanan_ad": "",
        "dukkan": "",
    }
    if urun is None:
        return bos

    def _metin(deger):
        return "" if deger is None else str(deger)

    def _sayi(deger):
        try:
            return float(deger or 0)
        except (TypeError, ValueError):
            return 0.0

    def _tam(deger):
        try:
            if deger in (None, ""):
                return 0
            return int(deger)
        except (TypeError, ValueError):
            return 0

    kazanan_id = getattr(urun, "kazanan_id", None)
    if kazanan_id in ("", "None"):
        kazanan_id = None
    lot = getattr(urun, "lot_no", "")
    if lot is None:
        lot = ""
    urun_id = _tam(getattr(urun, "id", None))
    return {
        "urun_id": urun_id or None,
        "lot_no": lot,
        "baslik": _metin(getattr(urun, "urun_adi", "") or getattr(urun, "baslik", "")),
        "guncel_fiyat": _sayi(getattr(urun, "guncel_fiyat", 0)),
        "stok_adedi": _tam(getattr(urun, "stok_adedi", 0)),
        "kazanan_id": kazanan_id,
        "kazanan_ad": _metin(getattr(urun, "kazanan_adi", "") or getattr(urun, "kazanan_ad", "")),
        "dukkan": _metin(getattr(urun, "dukkan_kodu", "") or getattr(urun, "dukkan", "")),
    }


def _eskimis_urunu_tazele(urun, urun_id):
    """Ayrılmış Urun yerine oturuma bağlı taze satırı döndürür."""
    if not urun_id:
        return urun
    try:
        from sqlalchemy import inspect as sa_inspect
        from sqlalchemy.orm.exc import DetachedInstanceError
    except Exception:
        return urun
    try:
        if urun is None:
            return db.session.get(Urun, int(urun_id))
        bilgi = sa_inspect(urun)
        if bool(getattr(bilgi, "detached", False)) or getattr(bilgi, "session", None) is None:
            return db.session.get(Urun, int(urun_id))
        return urun
    except DetachedInstanceError:
        return db.session.get(Urun, int(urun_id))
    except Exception:
        return urun


def _commit_sonrasi_taze_urun(urun_id):
    if not urun_id:
        return None
    try:
        return db.session.get(Urun, int(urun_id))
    except Exception:
        return None


def _satis_turu(oda, gorev_id=None):
    if oda is not None and oda.get("satis_tur") not in (None, ""):
        try:
            return int(oda.get("satis_tur"))
        except (TypeError, ValueError):
            pass
    if gorev_id not in (None, ""):
        try:
            return int(gorev_id)
        except (TypeError, ValueError):
            return 0
    if oda is not None:
        try:
            return int(oda.get("sayac_gorev_id") or 0)
        except (TypeError, ValueError):
            return 0
    return 0


def _satis_musteri_parcasi(kazanan_id, kazanan_ad):
    if kazanan_id not in (None, "", "None"):
        try:
            return "id-%d" % int(kazanan_id)
        except (TypeError, ValueError):
            return "id-%s" % re.sub(r"\s+", "-", str(kazanan_id))[:40]
    ad = str(kazanan_ad or "").strip().casefold()
    if not ad or ad in ("yok", "kimse", "none", "-"):
        return ""
    return "ad-%s" % re.sub(r"[^a-z0-9çğıöşü]+", "-", ad)[:60]


def _satis_redis():
    try:
        from moduller.redis_havuzu import redis_istemci_al

        return redis_istemci_al()
    except Exception:
        return None


def _satis_redis_kapi(tur_anahtar, musteri_anahtar):
    r = _satis_redis()
    if r is None:
        return None
    aktif = "1" if musteri_anahtar else "0"
    try:
        return int(r.eval(_SATIS_REDIS_LUA, 2, tur_anahtar, musteri_anahtar or "yok", aktif))
    except Exception as hata:
        try:
            if musteri_anahtar and r.exists(musteri_anahtar):
                return 0
            if not r.set(tur_anahtar, "1", nx=True, ex=int(_SATIS_TUR_OMUR_SN)):
                return 0
            if musteri_anahtar and not r.set(musteri_anahtar, "1", nx=True, ex=int(_SATIS_MUSTERI_PENCERE_SN)):
                try:
                    r.delete(tur_anahtar)
                except Exception:
                    pass
                return 0
            return 1
        except Exception:
            print(f"[SATIS] redis kilit atlandi: {hata}", flush=True)
            return None


def _satis_redis_birak(tur_anahtar, musteri_anahtar):
    r = _satis_redis()
    if r is None:
        return
    try:
        r.delete(tur_anahtar)
        if musteri_anahtar:
            r.delete(musteri_anahtar)
    except Exception:
        pass


def _satis_kapi_anahtarlari(dukkan, urun_id, tur, kazanan_id, kazanan_ad):
    dukkan = str(dukkan or "").strip() or "gumus"
    urun_id = int(urun_id)
    tur = int(tur or 0)
    musteri = _satis_musteri_parcasi(kazanan_id, kazanan_ad)
    tur_anahtar = (dukkan, urun_id, tur)
    musteri_anahtar = (urun_id, musteri) if musteri else None
    redis_tur = "mezat:satis:tur:%s:%s:%s" % (dukkan, urun_id, tur)
    redis_musteri = "mezat:satis:musteri:%s:%s" % (urun_id, musteri) if musteri else ""
    return tur_anahtar, musteri_anahtar, redis_tur, redis_musteri


def _satis_kayitlarini_budama(simdi):
    eski_tur = [k for k, an in _SATIS_TUR_KAYIT.items() if simdi - an > _SATIS_TUR_OMUR_SN]
    for k in eski_tur:
        _SATIS_TUR_KAYIT.pop(k, None)
    eski_musteri = [k for k, an in _SATIS_MUSTERI_KAYIT.items() if simdi - an > _SATIS_MUSTERI_PENCERE_SN]
    for k in eski_musteri:
        _SATIS_MUSTERI_KAYIT.pop(k, None)


def _satis_kapisini_gec(dukkan, urun_id, tur, kazanan_id=None, kazanan_ad=None):
    """Aynı dükkan+ürün+tur veya 10 sn içinde aynı müşteriye aynı ürün için ikinci satışı reddeder."""
    try:
        urun_id = int(urun_id)
    except (TypeError, ValueError):
        return False
    if urun_id <= 0:
        return False
    try:
        tur_anahtar, musteri_anahtar, redis_tur, redis_musteri = _satis_kapi_anahtarlari(
            dukkan, urun_id, tur, kazanan_id, kazanan_ad,
        )
    except (TypeError, ValueError):
        return False
    simdi = time.monotonic()
    with _SATIS_KAPI_KILIT:
        _satis_kayitlarini_budama(simdi)
        if tur_anahtar in _SATIS_TUR_KAYIT:
            return False
        if musteri_anahtar is not None and musteri_anahtar in _SATIS_MUSTERI_KAYIT:
            return False
        redis_sonuc = _satis_redis_kapi(redis_tur, redis_musteri)
        if redis_sonuc == 0:
            return False
        _SATIS_TUR_KAYIT[tur_anahtar] = simdi
        if musteri_anahtar is not None:
            _SATIS_MUSTERI_KAYIT[musteri_anahtar] = simdi
        return True


def _satis_kapisini_birak(dukkan, urun_id, tur, kazanan_id=None, kazanan_ad=None):
    """Satış commit edilmeden düşerse tur kilidini geri verir."""
    try:
        tur_anahtar, musteri_anahtar, redis_tur, redis_musteri = _satis_kapi_anahtarlari(
            dukkan, urun_id, tur, kazanan_id, kazanan_ad,
        )
    except (TypeError, ValueError):
        return
    with _SATIS_KAPI_KILIT:
        _SATIS_TUR_KAYIT.pop(tur_anahtar, None)
        if musteri_anahtar is not None:
            _SATIS_MUSTERI_KAYIT.pop(musteri_anahtar, None)
    _satis_redis_birak(redis_tur, redis_musteri)


def _satis_defterine_yaz(kayit):
    with _SATIS_KAPI_KILIT:
        _SATIS_DEFTERI.append(dict(kayit))
        if len(_SATIS_DEFTERI) > 200:
            del _SATIS_DEFTERI[: len(_SATIS_DEFTERI) - 200]


def _satisi_tamamla(dukkan, urun, kazanan_adi, kazanan_id, fiyat, tur=0, teklif=None):
    """Tek turda tek satış yazar. Mükerrer çağrı hiçbir kayıt bırakmaz.

    Dönüş: (yazildi, duz_alanlar, taze_urun).
    commit() sonrası ayrılmış Urun alanlarına dokunulmaz.
    """
    alan = _urun_duz_alanlar(urun)
    urun_id = alan["urun_id"]
    try:
        tur = int(tur or 0)
    except (TypeError, ValueError):
        tur = 0
    try:
        tutar = float(fiyat or 0)
    except (TypeError, ValueError):
        tutar = 0.0
    dukkan_adi = str(dukkan or alan["dukkan"] or "").strip() or "gumus"
    if not _satis_kapisini_gec(dukkan_adi, urun_id, tur, kazanan_id, kazanan_adi):
        print(
            f"[SATIS] mukerrer reddedildi dukkan={dukkan_adi} urun={urun_id} tur={tur}",
            flush=True,
        )
        return False, alan, None
    try:
        _satisi_kesinlestir(urun, kazanan_adi, kazanan_id, tutar)
        if urun_id:
            OnTeklif.query.filter_by(urun_id=int(urun_id)).delete(synchronize_session=False)
        if teklif is not None:
            db.session.add(teklif)
        if urun is not None:
            db.session.add(urun)
        db.session.commit()
    except Exception:
        _satis_kapisini_birak(dukkan_adi, urun_id, tur, kazanan_id, kazanan_adi)
        try:
            db.session.rollback()
        except Exception:
            pass
        raise
    taze = _commit_sonrasi_taze_urun(urun_id)
    if taze is not None:
        try:
            alan = _urun_duz_alanlar(taze)
        except Exception:
            pass
    alan["guncel_fiyat"] = tutar
    alan["kazanan_id"] = kazanan_id
    alan["kazanan_ad"] = str(kazanan_adi or "").strip()
    alan["dukkan"] = dukkan_adi
    _satis_defterine_yaz({
        "urun_id": urun_id,
        "lot_no": alan.get("lot_no"),
        "baslik": alan.get("baslik") or "",
        "guncel_fiyat": tutar,
        "stok_adedi": alan.get("stok_adedi") or 0,
        "kazanan_id": kazanan_id,
        "kazanan_ad": alan["kazanan_ad"],
        "dukkan": dukkan_adi,
        "tur": tur,
    })
    return True, alan, taze


def turkce_tutar_coz(metin):
    """Mesajın tamamı bir tutarsa rakama çevirir. 'yedi bin' -> 7000, '2 buçuk bin' -> 2500."""
    if not metin:
        return None
    ham = str(metin).lower().replace("₺", " ")
    for cop in ("liradır", "liradir", "lira", "tl", "peydir", "pey"):
        ham = re.sub(rf"\b{cop}\b", " ", ham)
    ham = ham.replace("yedibin", "yedi bin").replace("sekizyuz", "sekiz yüz").replace("sekizyüz", "sekiz yüz")
    ham = ham.replace("buçukbin", "buçuk bin").replace("bucukbin", "bucuk bin")
    ham = re.sub(r"([a-zçğıöşü])(milyon|bin|yüz|yuz)\b", r"\1 \2", ham)
    ham = re.sub(r"(\d+)\s*bu([cç])uk\s*bin\b", r"\1 bu\2uk bin", ham)
    ham = re.sub(r"(\d+)\s*bin\b", lambda m: str(int(m.group(1)) * 1000), ham)
    ham = re.sub(r"(\d+)\s*yüz\b", lambda m: str(int(m.group(1)) * 100), ham)
    ham = re.sub(r"(\d+)\s*yuz\b", lambda m: str(int(m.group(1)) * 100), ham)
    ham = re.sub(r"\s+", " ", ham).strip()
    if not ham:
        return None
    if re.fullmatch(r"[\d.,\s]+", ham):
        birlesik = re.sub(r"[^\d]", "", ham)
        return float(birlesik) if birlesik else None

    toplam, gecici = 0, 0
    yarim = False
    for k in re.findall(r"[a-zçğıöşü0-9]+", ham):
        if k in ("buçuk", "bucuk"):
            if yarim:
                return None
            yarim = True
            continue
        if k.isdigit():
            if yarim:
                return None
            gecici += int(k)
        elif k in _TUTAR_BIRLER:
            if yarim:
                return None
            gecici += _TUTAR_BIRLER[k]
        elif k in _TUTAR_ONLAR:
            if yarim:
                return None
            gecici += _TUTAR_ONLAR[k]
        elif k in ("yüz", "yuz"):
            taban = ((gecici or 0) + 0.5) if yarim else (gecici or 1)
            gecici = taban * 100
            yarim = False
        elif k == "bin":
            taban = ((gecici or 0) + 0.5) if yarim else (gecici or 1)
            toplam += taban * 1000
            gecici = 0
            yarim = False
        elif k == "milyon":
            taban = ((gecici or 0) + 0.5) if yarim else (gecici or 1)
            toplam += taban * 1_000_000
            gecici = 0
            yarim = False
        else:
            return None
    if yarim:
        return None
    sonuc = toplam + gecici
    return float(sonuc) if sonuc > 0 else None


def lira_okunusu(tutar):
    n = int(round(float(tutar or 0)))
    if n >= 1000:
        binler, kalan = divmod(n, 1000)
        if kalan:
            return f"{binler} bin {kalan}"
        return f"{binler} bin"
    return str(n)


def minimum_pey_tabani(mevcut_fiyat):
    """+%10 Artır ile aynı taban. ceil(fiyat * 1.10) ve en az +1 TL."""
    mevcut = float(mevcut_fiyat or 0)
    if mevcut <= 0:
        return 1
    taban = int(math.ceil(mevcut * 1.10))
    return max(taban, int(mevcut) + 1)


def kademeli_min_artis(fiyat, dukkan="gumus"):
    f = float(fiyat or 0)
    taban = DUKKANLAR.get(dukkan, {}).get("min_artis", 50.0)
    if f < 1000:
        return taban
    if f < 2000:
        return max(taban, 100.0)
    if f < 5000:
        return max(taban, 250.0)
    return max(taban, 500.0)


def _dukkan_etiketi(dukkan):
    ad = (DUKKANLAR.get(dukkan) or {}).get("ad") or str(dukkan or "")
    return "[" + ad.upper() + "]"


def _reji_hedef_listesi(ham):
    kod = str(ham or "").strip().lower()
    if kod in ("tumu", "hepsi", "tum", "*"):
        return list(DUKKANLAR.keys())
    return [dukkan_dogrula(kod or "gumus")]


def _yerel_canli_mi(oda):
    """Canlılık kuralı: sahnede ürün var ve durumu Satıldı değil."""
    if not oda:
        return False
    sahne = str((oda.get("durum") or {}).get("durum") or "")
    if sahne == "Satıldı":
        return False
    return bool(oda.get("aktif_urun_id"))


def _gizli_pazarligi_kapat(oda):
    oda["gizli_pazarlik_aktif"] = False
    oda["gizli_taban_fiyat"] = None
    if oda.get("mevat_asama") == "pazarlik":
        oda["mevat_asama"] = ""


def _pey_duyur(dukkan, paket):
    """Pey hem dükkan sahnesine hem yönetici odasına gider."""
    anasayfa_onbellek_sil()
    govde = dict(paket or {})
    govde["dukkan"] = dukkan
    govde["dukkan_etiket"] = _dukkan_etiketi(dukkan)
    socketio.emit("pey_guncellendi", govde, room=dukkan)
    socketio.emit("pey_guncellendi", govde, room="admin_room")


def dukkan_otonom_mu(kod):
    """Otonom bayrağının tek kaynağı kalıcı kayıttır."""
    if dukkan_kalici_durum is not None:
        try:
            return bool(dukkan_kalici_durum.otonom_mu(kod))
        except Exception:
            pass
    return bool((odalar.get(kod) or {}).get("otonom_aktif"))


def dukkan_canli_mi(kod):
    """Yerel sahne bu sürecin otoritesindeyse o esastır; değilse kalıcı kayıt."""
    oda = odalar.get(kod) or {}
    if kod in _canli_otorite:
        return _yerel_canli_mi(oda)
    if _yerel_canli_mi(oda):
        _canli_otorite.add(kod)
        return True
    if dukkan_kalici_durum is None:
        return False
    try:
        return bool(dukkan_kalici_durum.canli_mi(kod))
    except Exception:
        return False


_son_yazilan_canli_harita = {}


def _db_baglanti_hatasi_temizle(hata):
    """PostgreSQL OperationalError / SSL SYSCALL hatasında oturumu ve bozuk havuzu anında sıfırlar."""
    if dukkan_kalici_durum is not None and hasattr(dukkan_kalici_durum, "havuzu_temizle"):
        dukkan_kalici_durum.havuzu_temizle(hata)
        return
    try:
        db.session.rollback()
    except Exception:
        pass
    try:
        db.session.remove()
    except Exception:
        pass
    metin = str(hata or "").lower()
    if (
        isinstance(hata, OperationalError)
        or (isinstance(hata, DBAPIError) and getattr(hata, "connection_invalidated", False))
        or "ssl syscall" in metin
        or "eof detected" in metin
        or "server closed the connection" in metin
    ):
        try:
            db.engine.dispose()
            print("[DB HAVUZ] Bozuk SSL/baglanti havuzu temizlendi (dispose)", flush=True)
        except Exception:
            pass


def _dukkan_canli_haritasi():
    harita = {}
    toplu = None
    if dukkan_kalici_durum is not None:
        try:
            toplu = dukkan_kalici_durum.toplu_oku()
        except Exception as hata:
            _db_baglanti_hatasi_temizle(hata)
            toplu = None
    for kod in odalar:
        oda = odalar.get(kod) or {}
        if kod in _canli_otorite:
            harita[kod] = _yerel_canli_mi(oda)
        elif _yerel_canli_mi(oda):
            _canli_otorite.add(kod)
            harita[kod] = True
        elif toplu is not None:
            harita[kod] = bool((toplu.get(kod) or {}).get("canli_durum"))
        else:
            harita[kod] = dukkan_canli_mi(kod)
        gevent_nefes_al()
    return harita


def _dukkan_canli_yayinla():
    harita = _dukkan_canli_haritasi()
    if dukkan_kalici_durum is not None and not _otonom_toplu_islem:
        for kod, canli in harita.items():
            if _son_yazilan_canli_harita.get(kod) == canli:
                continue
            try:
                dukkan_kalici_durum.kaydet(kod, canli_durum=canli)
                _son_yazilan_canli_harita[kod] = canli
            except Exception as hata:
                _db_baglanti_hatasi_temizle(hata)
                print(f"[DUKKAN DURUM] canli yazilamadi {kod}: {hata}", flush=True)
            finally:
                _oturumu_birak()
            gevent_nefes_al()
    paket = {"dukkanlar": harita}
    socketio.emit("dukkan_canli_durumu", paket)
    socketio.emit("dukkan_canli_durumu", paket, room="admin_room")


def _son_satisi_yaz(oda, kazanan, fiyat, urun_id=None):
    ad = str(kazanan or "").strip()
    if not ad or ad.lower() in ("yok", "kimse", "none", "-", ""):
        return
    try:
        tutar = float(fiyat or 0)
    except (TypeError, ValueError):
        tutar = 0
    oda["son_satis"] = {"kazanan": ad, "fiyat": tutar, "urun_id": urun_id}


def _satis_kapanisini_isaretle(dukkan, oda):
    oda["satis_tebrik_bekleniyor"] = True
    if oda.get("otonom_aktif"):
        oda["lot_kapanis"] = "satildi"
    else:
        oda["lot_kapanis"] = ""


def _satis_tebrik_bitti(dukkan):
    oda = odalar.get(dukkan)
    if oda is None or not oda.get("satis_tebrik_bekleniyor"):
        return
    oda["satis_tebrik_bekleniyor"] = False


def _satis_tebrik_bitisini_bekle(dukkan, saniye=15):
    oda = odalar.get(dukkan)
    sinir = time.time() + float(saniye)
    while time.time() < sinir:
        if oda is None or not oda.get("satis_tebrik_bekleniyor"):
            return
        if not oda.get("otonom_aktif"):
            return
        _oturumu_birak()
        socketio.sleep(0.3)
    if oda is not None:
        oda["satis_tebrik_bekleniyor"] = False


def _otonom_disi_satisi_bosalt(dukkan, oda):
    if oda.get("otonom_aktif"):
        return
    _sahneyi_bosa_al(dukkan, "satildi", sesi_kes=False)


def _gizli_taban_fiyati(urun, oda):
    """Hemen al fiyatının %82'si. Yalnızca oda belleğinde durur, istemciye yazılmaz."""
    hemen_al = float(getattr(urun, "hemen_al_fiyati", 0) or 0) if urun is not None else 0.0
    if hemen_al <= 0:
        return None
    return int(round(hemen_al * 0.82))


def _gizli_esige_vardi(oda, tutar):
    if not oda.get("gizli_pazarlik_aktif"):
        return False
    taban = oda.get("gizli_taban_fiyat")
    if taban is None:
        return False
    try:
        return float(tutar) >= float(taban)
    except (TypeError, ValueError):
        return False


def _serbest_pey_modu(oda):
    return oda.get("mevat_asama") == "pazarlik" or bool(oda.get("gizli_pazarlik_aktif"))


def _pazarlik_modu(oda):
    return oda.get("mevat_asama") == "pazarlik" or bool(oda.get("gizli_pazarlik_aktif"))


def _acilis_tabani(oda, urun=None):
    taban = float(oda.get("acilis_tabani") or 0)
    if taban <= 0 and urun is not None:
        taban = float(getattr(urun, "acilis_fiyati", 0) or 0)
    return taban


def _pey_kabul_mu(oda, urun, tutar, mevcut):
    try:
        tutar = float(tutar or 0)
        mevcut = float(mevcut or 0)
    except (TypeError, ValueError):
        return False, "Geçersiz teklif."
    acilis = _acilis_tabani(oda, urun)
    try:
        from diger_canli_sahne import asgari_pey as _canli_asgari_pey
        from diger_canli_sahne import hizli_adimlar as _canli_adimlar
        from diger_canli_sahne import kaynak_mi as _canli_kaynak_mi
    except Exception:
        _canli_kaynak_mi = None
        _canli_adimlar = None
    canli_urun = _canli_kaynak_mi is not None and _canli_kaynak_mi(urun)
    if mevcut > 0 and tutar > mevcut * 5:
        adim_payi = 0
        if canli_urun and _canli_adimlar is not None:
            _a1, _a2 = _canli_adimlar(
                getattr(urun, "hemen_al_fiyati", 0),
                getattr(urun, "acilis_fiyati", 0),
            )
            adim_payi = _a2
        if not (canli_urun and (tutar - mevcut) <= adim_payi + 0.5):
            return False, "Güvenlik kilidi: teklif mevcut fiyatın 5 katını aşıyor. Lütfen tutarı kontrol edin."
    if canli_urun:
        if acilis > 0 and tutar < acilis:
            return False, f"Teklif açılış fiyatının ({int(acilis)} TL) altına inemez."
        if mevcut > 0:
            gereken = _canli_asgari_pey(mevcut, urun)
            if tutar < gereken:
                return False, f"Geçersiz Teklif! Bu canlı üründe minimum {gereken} TL verebilirsiniz."
        if tutar <= mevcut:
            return False, f"Teklif mevcut fiyattan ({int(mevcut)} TL) yüksek olmalıdır!"
        return True, ""
    if _serbest_pey_modu(oda):
        if acilis > 0 and tutar < acilis:
            return False, f"Teklif açılış fiyatının ({int(acilis)} TL) altına inemez."
        if tutar <= mevcut:
            return False, f"Teklif mevcut fiyattan ({int(mevcut)} TL) yüksek olmalıdır!"
        return True, ""
    if mevcut > 0:
        gereken = minimum_pey_tabani(mevcut)
        if tutar < gereken:
            return False, f"Geçersiz Teklif! En az %10 artışla minimum {gereken} TL verebilirsiniz."
    if tutar <= mevcut:
        return False, f"Teklif mevcut fiyattan ({int(mevcut)} TL) yüksek olmalıdır!"
    return True, ""


def _pazarligi_hazirla(oda, urun):
    acilis = float(getattr(urun, "acilis_fiyati", 0) or 0) if urun is not None else 0.0
    oda["acilis_tabani"] = acilis
    oda["mevat_asama"] = "pazarlik"
    oda["gizli_pazarlik_aktif"] = True
    oda["gizli_taban_fiyat"] = _gizli_taban_fiyati(urun, oda)
    oda["karar_pey_geldi"] = False
    oda["durum"]["durum"] = "Sayim"
    oda["durum"]["sure_bitis"] = time.time() + 180
    oda["sayac_gorev_id"] += 1
    oda["satis_tur"] = int(oda["sayac_gorev_id"])
    oda["sayac_aktif"] = True
    return oda["sayac_gorev_id"]


def _karar_gecisi_bozuldu_mu(oda, gorev_id, urun_id):
    if gorev_id is not None and oda.get("sayac_gorev_id") != gorev_id:
        return True
    if not oda.get("sayac_aktif"):
        return True
    if oda["durum"].get("durum") == "Satıldı":
        return True
    return oda.get("aktif_urun_id") != urun_id


def _fiyati_acilisa_cek(
    dukkan,
    oda,
    gorev_id=None,
    kilit_hazir=False,
    pey_beklenti=None,
    kazanan_beklenti=None,
):
    """60 sn kararının başında güncel pey açılış fiyatına döner."""

    def _uygula():
        urun_id = oda.get("aktif_urun_id")
        if _karar_gecisi_bozuldu_mu(oda, gorev_id, urun_id):
            return None
        try:
            pey_simdi = float(oda["durum"].get("pey") or 0)
        except (TypeError, ValueError):
            pey_simdi = 0.0
        kazanan_simdi = oda["durum"].get("kazanan")
        yeni_pey = False
        if pey_beklenti is not None:
            try:
                yeni_pey = float(pey_simdi) != float(pey_beklenti)
            except (TypeError, ValueError):
                yeni_pey = True
        if kazanan_beklenti is not None and (kazanan_simdi or "") != (kazanan_beklenti or ""):
            yeni_pey = True
        if yeni_pey:
            oda["mevat_asama"] = "karar"
            oda["gizli_pazarlik_aktif"] = False
            oda["gizli_taban_fiyat"] = None
            oda["karar_pey_geldi"] = True
            oda["durum"]["durum"] = "Sayim"
            oda["durum"]["sure_bitis"] = time.time() + int(oda.get("sayac_kalan") or 0)
            return {
                "tur": "korundu",
                "pey": pey_simdi,
                "kazanan": kazanan_simdi,
                "urun_id": urun_id,
            }
        acilis = float(oda.get("acilis_tabani") or 0)
        with app.app_context():
            urun = db.session.get(Urun, urun_id) if urun_id else None
            if _karar_gecisi_bozuldu_mu(oda, gorev_id, urun_id):
                return None
            if urun is not None and acilis <= 0:
                acilis = float(urun.acilis_fiyati or 0)
            if urun is not None:
                urun.guncel_fiyat = acilis
                urun.kazanan_adi = "Yok"
                urun.kazanan_id = None
                db.session.add(urun)
                db.session.commit()
            _oturumu_birak()
        oda["acilis_tabani"] = acilis
        oda["durum"]["pey"] = acilis
        oda["durum"]["kazanan"] = "Yok"
        oda["durum"]["kazanan_id"] = None
        oda["son_teklif_veren_id"] = None
        oda["karar_pey_geldi"] = False
        oda["mevat_asama"] = "karar"
        oda["gizli_pazarlik_aktif"] = False
        oda["gizli_taban_fiyat"] = None
        oda["durum"]["durum"] = "Sayim"
        oda["durum"]["sure_bitis"] = time.time() + int(oda.get("sayac_kalan") or 0)
        return {"tur": "acilis", "pey": acilis, "kazanan": "Yok", "urun_id": urun_id}

    if kilit_hazir:
        paket = _uygula()
    else:
        with oda_kilitleri[dukkan]:
            paket = _uygula()
    if not paket:
        return None
    duyuru = "Pazarlık bitti, son karar süresi başladı"
    _pey_duyur(
        dukkan,
        {
            "urun_id": paket["urun_id"],
            "pey": paket["pey"],
            "kazanan": paket["kazanan"] or "Yok",
            "kazanan_id": None,
        },
    )
    _iki_odayi(
        "pazarlik_kapandi",
        {
            "dukkan": dukkan,
            "mesaj": duyuru,
            "pey": paket["pey"],
            "kazanan": paket["kazanan"] or "Yok",
        },
        dukkan,
    )
    ahmet_usta_anons_yap(dukkan, duyuru, tur="sayac")
    if paket["tur"] == "korundu":
        return "pey_korundu"
    return paket["pey"]


def _satisi_kesinlestir(urun, kazanan_adi, kazanan_id, fiyat):
    if urun is None:
        return None
    alan = _urun_duz_alanlar(urun)
    try:
        tutar = float(fiyat or 0)
    except (TypeError, ValueError):
        tutar = 0.0
    ad = str(kazanan_adi or "").strip() or "Yok"
    an = datetime.now(timezone.utc)
    urun_id = alan["urun_id"]

    urun.kazanan_adi = ad
    urun.kazanan_id = kazanan_id
    urun.guncel_fiyat = tutar
    stok_satis_sonrasi_dus(urun)
    urun = _eskimis_urunu_tazele(urun, urun_id)
    if urun is None:
        return alan
    try:
        kalan_stok = int(getattr(urun, "stok_adedi", 0) or 0)
    except (TypeError, ValueError):
        kalan_stok = int(alan["stok_adedi"] or 0)
    urun.durum = "Aktif" if kalan_stok > 0 else "Satıldı"
    if urun_id and "satis_tarihi" in _urun_kolon_adlari():
        db.session.execute(
            text("UPDATE urun SET satis_tarihi = :an WHERE id = :id"),
            {"an": an, "id": int(urun_id)},
        )
    try:
        from tedarikci_havuzu import tedarikci_satis_senkronla

        tedarikci_satis_senkronla(
            urun,
            kazanan_adi=ad,
            kazanan_id=kazanan_id,
            satis_fiyati=tutar,
            commit=False,
        )
    except Exception as hata:
        print(f"[TEDARIKCI] satis kesinlestirme senkronu atlandi: {hata}", flush=True)
    return alan


def _satis_olay_alanlari(urun, kazanan_adi, kazanan_id, fiyat, urun_adi=None, lot_no=None):
    try:
        from diger_canli_sahne import satis_kimligi

        return satis_kimligi(
            urun, kazanan_adi, kazanan_id, fiyat, urun_adi=urun_adi, lot_no=lot_no,
        )
    except Exception:
        try:
            tutar = float(fiyat or 0)
        except (TypeError, ValueError):
            tutar = 0.0
        ad = str(kazanan_adi or "").strip() or "Yok"
        ad_urun = str(urun_adi or getattr(urun, "urun_adi", "") or "Eser").strip() or "Eser"
        lot = lot_no if lot_no not in (None, "") else getattr(urun, "lot_no", "")
        if lot is None:
            lot = ""
        return {
            "kazanan_id": kazanan_id,
            "kazanan_adi": ad,
            "urun_adi": ad_urun[:200],
            "lot_no": lot,
            "son_fiyat": tutar,
        }


def _kumbara_capraz_kaydet(urun, kazanan_adi, fiyat, urun_adi=None, lot_no=None, platform=None):
    global _KUMBARA_CAPRAZ_SIRA, _KUMBARA_CAPRAZ_YUKLENDI
    try:
        from diger_canli_sahne import _donem_tarihi, kazanan_ayir
    except Exception:
        return
    try:
        kimlik = int(getattr(urun, "id", 0) or 0)
    except (TypeError, ValueError):
        kimlik = 0
    lot = getattr(urun, "lot_no", "") if lot_no in (None, "") and urun is not None else (lot_no or "")
    if lot != "":
        try:
            lot = int(lot)
        except (TypeError, ValueError):
            lot = str(lot)[:40]
    try:
        tutar = float(fiyat or 0)
    except (TypeError, ValueError):
        tutar = 0.0
    ad, rozet = kazanan_ayir(kazanan_adi, platform)
    if not ad or ad == "Yok":
        return
    simdi = time.time()
    ad_urun = urun_adi if urun_adi not in (None, "") else getattr(urun, "urun_adi", "")
    with _KUMBARA_CAPRAZ_KILIT:
        if not _KUMBARA_CAPRAZ_YUKLENDI:
            try:
                from diger_canli_sahne import kumbara_son_id_oku

                en_yuksek = kumbara_son_id_oku(min_id=9000000)
                if en_yuksek > _KUMBARA_CAPRAZ_SIRA:
                    _KUMBARA_CAPRAZ_SIRA = en_yuksek
                _KUMBARA_CAPRAZ_YUKLENDI = True
            except Exception:
                pass
        for eski in reversed(_KUMBARA_CAPRAZ):
            if simdi - eski["an"] > 25:
                break
            if kimlik > 0 and eski["urun_id"] == kimlik:
                return
        _KUMBARA_CAPRAZ_SIRA += 1
        _KUMBARA_CAPRAZ.append({
            "id": _KUMBARA_CAPRAZ_SIRA,
            "urun_id": kimlik,
            "lot_no": lot,
            "urun_adi": str(ad_urun or "Eser").strip()[:200] or "Eser",
            "son_fiyat": tutar,
            "kazanan_adi": ad,
            "kazanan_platform": rozet,
            "telefon": "",
            "saat": time.strftime("%H:%M:%S"),
            "durum": "Ödeme Bekliyor",
            "donem": _donem_tarihi(simdi),
            "an": simdi,
        })
        if len(_KUMBARA_CAPRAZ) > _KUMBARA_CAPRAZ_TAVAN:
            del _KUMBARA_CAPRAZ[: len(_KUMBARA_CAPRAZ) - _KUMBARA_CAPRAZ_TAVAN]
        kalici = dict(_KUMBARA_CAPRAZ[-1])
    try:
        from diger_canli_sahne import kumbara_depo_yaz

        kumbara_depo_yaz(kalici, "capraz")
    except Exception as hata:
        print(f"[KUMBARA] capraz kayit kalici yazilamadi: {hata}", flush=True)


def _kumbara_capraz_kayitlari():
    with _KUMBARA_CAPRAZ_KILIT:
        return [dict(kayit) for kayit in _KUMBARA_CAPRAZ]


def _diger_canli_satis_kaydet(
    dukkan, urun, kazanan_adi, kazanan_id, fiyat, urun_adi=None, lot_no=None, platform=None,
):
    if str(dukkan or "") != "diger":
        _kumbara_capraz_kaydet(
            urun, kazanan_adi, fiyat, urun_adi=urun_adi, lot_no=lot_no, platform=platform,
        )
        return
    try:
        from diger_canli_sahne import satis_kaydi_ekle
    except Exception:
        return
    telefon = ""
    if kazanan_id not in (None, "", "None"):
        try:
            kisi = db.session.get(Kullanici, int(kazanan_id))
            if kisi is not None:
                telefon = str(getattr(kisi, "telefon", "") or "")
        except Exception:
            telefon = ""
    ad_urun = urun_adi if urun_adi not in (None, "") else getattr(urun, "urun_adi", "")
    lot = lot_no if lot_no not in (None, "") else getattr(urun, "lot_no", "")
    try:
        satis_kaydi_ekle(
            urun_id=getattr(urun, "id", None),
            lot_no=lot,
            urun_adi=ad_urun,
            son_fiyat=fiyat,
            kazanan_adi=kazanan_adi,
            platform=platform,
            telefon=telefon,
        )
    except Exception as hata:
        print(f"[DIGER SATIS] kayit yazilamadi: {hata}", flush=True)


def _pazarlik_erken_sat(dukkan, oda, urun, etiket_ad, kullanici_id, tutar, konusma_adi):
    """Kilidi çağıran tutar. Gizli eşik hiçbir yayına konmaz."""
    tur = _satis_turu(oda)
    if urun is None:
        return False
    yazildi, alan, taze = _satisi_tamamla(
        dukkan, urun, etiket_ad, kullanici_id, tutar, tur=tur,
    )
    if not yazildi:
        return False
    biten_id = alan.get("urun_id")
    oda["sayac_aktif"] = False
    oda["sayac_gorev_id"] += 1
    oda["sayac_kalan"] = 0
    _gizli_pazarligi_kapat(oda)
    oda["durum"]["durum"] = "Satıldı"
    oda["durum"]["sure_bitis"] = 0
    oda["durum"]["kazanan"] = etiket_ad
    oda["durum"]["kazanan_id"] = kullanici_id
    oda["durum"]["pey"] = float(tutar)
    _satis_kapanisini_isaretle(dukkan, oda)
    if oda.get("aktif_urun_id"):
        biten_id = oda.get("aktif_urun_id")
    oda["aktif_urun_id"] = None
    _son_satisi_yaz(oda, etiket_ad, tutar, biten_id)
    _havuz_kaynagini_dusur(taze, etiket_ad, kullanici_id, tutar)
    urunu_kazanana_sepete_ekle(alan["urun_id"], etiket_ad, kullanici_id)

    _diger_canli_satis_kaydet(
        dukkan, taze, etiket_ad, kullanici_id, tutar,
        urun_adi=alan.get("baslik"), lot_no=alan.get("lot_no"),
    )
    _pey_duyur(
        dukkan,
        {
            "urun_id": alan.get("urun_id") or biten_id,
            "pey": float(tutar),
            "kazanan": etiket_ad,
            "kazanan_id": kullanici_id,
        },
    )
    _erken_paket = {
        "dukkan": dukkan,
        "urun_id": biten_id,
        "kazanan": etiket_ad,
        "fiyat": float(tutar),
        "mesaj": "Tebrikler! Gizli pazarlık tabanı aşıldı, ürün sahibini buldu!",
    }
    _erken_paket.update(_satis_olay_alanlari(
        None, etiket_ad, kullanici_id, tutar,
        urun_adi=alan.get("baslik"), lot_no=alan.get("lot_no"),
    ))
    _iki_odayi("urun_satildi_erken", _erken_paket, dukkan)
    bota_haber_ver("satis_bitti", {"dukkan": dukkan, "kazanan": etiket_ad, "fiyat": float(tutar)})
    ahmet_zaferi_seslendir(dukkan, konusma_adi or etiket_ad)
    _otonom_disi_satisi_bosalt(dukkan, oda)
    bota_haber_ver("ahmet_sifirla", {"dukkan": dukkan})
    _admin_satisi_duyur(dukkan, biten_id, etiket_ad, tutar, "esik")
    return True


def _sayac_saniye_dus(dukkan, oda, gorev_id, nesil):
    with oda_kilitleri[dukkan]:
        if not (oda["sayac_aktif"] and oda["sayac_gorev_id"] == gorev_id):
            return
        if int(oda.get("sayac_uzatma_nesli") or 0) != int(nesil):
            return
        oda["sayac_kalan"] -= 1


def _sayac_uzatma_nesli_artir(oda):
    oda["sayac_uzatma_nesli"] = int(oda.get("sayac_uzatma_nesli") or 0) + 1


def _son_onbes_saniyeyi_yenile(dukkan, oda):
    if not (
        oda.get("sayac_aktif")
        and not oda.get("gizli_pazarlik_aktif")
        and oda.get("mevat_asama") == "karar"
        and 0 < int(oda.get("sayac_kalan") or 0) <= 15
    ):
        return False
    oda["sayac_kalan"] = 15
    oda["durum"]["sure_bitis"] = time.time() + 15
    _sayac_uzatma_nesli_artir(oda)
    paket = {
        "dukkan": dukkan,
        "kalan": 15,
        "kalan_sure": 15,
        "asama": "karar",
        "sayac_gorunsun": True,
        "mesaj": _SON_ONBES_MESAJ,
    }
    _iki_odayi("sayac_uzatildi", paket, dukkan)
    _iki_odayi(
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
    return True


def _uc_dakikalik_pazarlik(dukkan, gorev_id):
    oda = odalar[dukkan]
    oda["sayac_kalan"] = 180
    oda["sayac_aktif"] = True
    oda["mevat_asama"] = "pazarlik"
    oda["gizli_pazarlik_aktif"] = True

    socketio.emit(
        "tanitim_basladi",
        {"dukkan": dukkan, "sure": 180, "sayac_gorunsun": False, "pazarlik": True},
        room=dukkan,
    )

    son_uyari_yapildi = False
    while oda["sayac_aktif"] and oda["sayac_gorev_id"] == gorev_id and oda["sayac_kalan"] > 0:
        kalan = int(oda["sayac_kalan"])
        if kalan <= 60 and oda.get("mevat_asama") == "pazarlik":
            try:
                pey_beklenti = float(oda["durum"].get("pey") or 0)
            except (TypeError, ValueError):
                pey_beklenti = 0.0
            sonuc = _fiyati_acilisa_cek(
                dukkan,
                oda,
                gorev_id=gorev_id,
                pey_beklenti=pey_beklenti,
                kazanan_beklenti=oda["durum"].get("kazanan"),
            )
            if sonuc is None:
                return False
        asama = "karar" if oda.get("mevat_asama") == "karar" else "pazarlik"
        if asama == "karar" and kalan == 15 and not son_uyari_yapildi:
            son_uyari_yapildi = True
            bota_haber_ver("geri_sayim_uyari", {"dukkan": dukkan, "kalan_saniye": 15})
            ahmet_usta_anons_yap(dukkan, "Son 15 saniye dostlar, eser elden gidiyor!")
        elif kalan > 15:
            son_uyari_yapildi = False
        _iki_odayi(
            "sayac_guncelle",
            {
                "dukkan": dukkan,
                "kalan": kalan,
                "kalan_sure": kalan,
                "toplam": 180,
                "sayac_gorunsun": True,
                "asama": asama,
            },
            dukkan,
        )
        _oturumu_birak()
        with oda_kilitleri[dukkan]:
            nesil = int(oda.get("sayac_uzatma_nesli") or 0)
        socketio.sleep(1)
        _sayac_saniye_dus(dukkan, oda, gorev_id, nesil)

    if not (oda["sayac_aktif"] and oda["sayac_gorev_id"] == gorev_id):
        return False
    if oda["durum"].get("durum") == "Satıldı":
        return False
    return True


def _dukkan_geri_sayim_ic(dukkan, gorev_id, akis="standart"):
    oda = odalar[dukkan]

    if akis == "pazarlik":
        if not _uc_dakikalik_pazarlik(dukkan, gorev_id):
            return
        _gorunur_karar_sayaci(dukkan, gorev_id, giris="pazarlik", yalniz_kapat=True)
        return

    if akis == "karar":
        _gizli_pazarligi_kapat(oda)
        _gorunur_karar_sayaci(dukkan, gorev_id, giris="karar")
        return

    oda["sayac_kalan"] = 180
    oda["sayac_aktif"] = True

    socketio.emit(
        "tanitim_basladi",
        {"dukkan": dukkan, "sure": 120, "sayac_gorunsun": False},
        room=dukkan,
    )

    gizli_sayac = 120
    while oda["sayac_aktif"] and oda["sayac_gorev_id"] == gorev_id and gizli_sayac > 0:
        socketio.emit(
            "tanitim_sayac",
            {"dukkan": dukkan, "kalan": gizli_sayac, "sayac_gorunsun": False},
            room=dukkan,
        )
        _oturumu_birak()
        socketio.sleep(1)
        with oda_kilitleri[dukkan]:
            gizli_sayac -= 1
            oda["sayac_kalan"] = 60 + gizli_sayac

    if not (oda["sayac_aktif"] and oda["sayac_gorev_id"] == gorev_id):
        return

    _gorunur_karar_sayaci(dukkan, gorev_id)


def _gorunur_karar_sayaci(dukkan, gorev_id, giris="tanitim", yalniz_kapat=False):
    oda = odalar[dukkan]

    if not yalniz_kapat:
        oda["sayac_kalan"] = 60
        bota_haber_ver("son_dakika_basladi", {"dukkan": dukkan})

        guncel_tutar = int(oda["durum"]["pey"])
        if giris in ("pazarlik", "karar"):
            karar_metni = ""
        else:
            karar_metni = (
                f"Tanıtım bitti. Mezat sayacı açıldı. Son 60 saniye! Güncel teklif {guncel_tutar} lira, satıyorum!"
            )
        if karar_metni:
            ahmet_usta_anons_yap(dukkan, karar_metni, tur="sayac")

        socketio.emit(
            "sayac_baslat",
            {"dukkan": dukkan, "kalan": 60, "sayac_gorunsun": True},
            room=dukkan,
        )

        son_uyari_yapildi = False
        while oda["sayac_aktif"] and oda["sayac_gorev_id"] == gorev_id:
            if oda["sayac_kalan"] <= 0:
                break

            if oda["sayac_kalan"] > 15:
                son_uyari_yapildi = False

            if oda["sayac_kalan"] == 15 and not son_uyari_yapildi:
                son_uyari_yapildi = True
                bota_haber_ver("geri_sayim_uyari", {"dukkan": dukkan, "kalan_saniye": 15})
                ahmet_usta_anons_yap(dukkan, "Son 15 saniye dostlar, eser elden gidiyor!")

            _iki_odayi(
                "sayac_guncelle",
                {"dukkan": dukkan, "kalan": oda["sayac_kalan"], "sayac_gorunsun": True},
                dukkan,
            )
            _oturumu_birak()
            with oda_kilitleri[dukkan]:
                nesil = int(oda.get("sayac_uzatma_nesli") or 0)
            socketio.sleep(1)
            _sayac_saniye_dus(dukkan, oda, gorev_id, nesil)

    kapanis = None
    with oda_kilitleri[dukkan]:
        if oda["sayac_aktif"] and oda["sayac_gorev_id"] == gorev_id:
            oda["sayac_aktif"] = False
            oda["durum"]["sure_bitis"] = 0
            biten_urun_id = oda["aktif_urun_id"]
            oda["aktif_urun_id"] = None
            karar_mi = oda.get("mevat_asama") == "karar"
            if karar_mi:
                pey_var_mi = bool(oda.get("karar_pey_geldi"))
            else:
                pey_var_mi = (
                    oda["durum"]["kazanan"] not in ["Yok", "Kimse", None, "", "-"]
                    and float(oda["durum"]["pey"]) > 0
                )
            kapanis = {
                "biten_urun_id": biten_urun_id,
                "pey_var_mi": pey_var_mi,
                "karar_mi": karar_mi,
                "kazanan": oda["durum"]["kazanan"],
                "kazanan_id": oda["durum"].get("kazanan_id"),
                "pey": oda["durum"]["pey"],
            }
    if kapanis is None:
        return
    biten_urun_id = kapanis["biten_urun_id"]
    pey_var_mi = kapanis["pey_var_mi"]
    satis_lot = ""
    satis_ad = "Eser"
    with app.app_context():
        if biten_urun_id:
            urun = db.session.get(Urun, biten_urun_id)
            if urun:
                satis_lot = urun.lot_no
                satis_ad = urun.urun_adi or "Eser"
                if pey_var_mi:
                    yazildi, alan, taze = _satisi_tamamla(
                        dukkan,
                        urun,
                        kapanis["kazanan"],
                        kapanis["kazanan_id"],
                        kapanis["pey"],
                        tur=_satis_turu(oda, gorev_id),
                    )
                    if not yazildi:
                        return
                    if alan.get("lot_no") not in (None, ""):
                        satis_lot = alan.get("lot_no")
                    if alan.get("baslik"):
                        satis_ad = alan.get("baslik")
                    _havuz_kaynagini_dusur(
                        taze,
                        kapanis["kazanan"],
                        kapanis["kazanan_id"],
                        kapanis["pey"],
                    )
                    urunu_kazanana_sepete_ekle(
                        alan.get("urun_id") or biten_urun_id,
                        kapanis["kazanan"],
                        kapanis["kazanan_id"],
                    )
                    _diger_canli_satis_kaydet(
                        dukkan,
                        taze,
                        kapanis["kazanan"],
                        kapanis["kazanan_id"],
                        kapanis["pey"],
                        urun_adi=satis_ad,
                        lot_no=satis_lot,
                    )
                    oda["durum"]["durum"] = "Satıldı"
                    _son_satisi_yaz(
                        oda,
                        kapanis["kazanan"],
                        kapanis["pey"],
                        biten_urun_id,
                    )
                else:
                    urun.durum = "Pas" if kapanis["karar_mi"] else "Aktif"
                    urun.kazanan_adi = "Yok"
                    urun.kazanan_id = None
                    db.session.add(urun)
                    db.session.commit()
                    oda["durum"]["durum"] = "Pas"
                    if dukkan == "diger":
                        _havuz_odunc_pas(biten_urun_id)

    _kapanis_paket = {
        "dukkan": dukkan,
        "urun_id": biten_urun_id,
        "mesaj": "Süre doldu!",
        "satildi_mi": pey_var_mi,
        "kazanan": kapanis["kazanan"] if pey_var_mi else "Yok",
        "kazanan_id": kapanis["kazanan_id"] if pey_var_mi else None,
        "fiyat": kapanis["pey"] if pey_var_mi else 0,
    }
    _kapanis_paket.update(_satis_olay_alanlari(
        None,
        _kapanis_paket["kazanan"],
        _kapanis_paket["kazanan_id"],
        _kapanis_paket["fiyat"],
        urun_adi=satis_ad,
        lot_no=satis_lot,
    ))
    _iki_odayi("sayac_bitti", _kapanis_paket, dukkan)

    bota_haber_ver(
        "satis_bitti",
        {
            "dukkan": dukkan,
            "kazanan": kapanis["kazanan"] if pey_var_mi else "Yok",
            "fiyat": kapanis["pey"] if pey_var_mi else 0,
        },
    )

    if pey_var_mi:
        _satis_kapanisini_isaretle(dukkan, oda)
        ahmet_usta_anons_yap(
            dukkan,
            ahmet_satis_cumlesi(satis_lot, satis_ad, kapanis["kazanan"]),
            tur="satis",
        )
        _otonom_disi_satisi_bosalt(dukkan, oda)
    else:
        oda["lot_kapanis"] = "pas"
        _sahneyi_bosa_al(dukkan, "pas")
        if kapanis["karar_mi"]:
            ahmet_usta_anons_yap(
                dukkan,
                "Süre doldu, pey gelmedi. Ürün geri çekildi, pas geçildi.",
                tur="sayac",
                kesinti=True,
            )
        else:
            ahmet_usta_anons_yap(
                dukkan,
                f"{DUKKANLAR[dukkan]['ad']} reyonunda süre doldu, pey gelmediği için eser ayrılmıştır.",
                kesinti=True,
            )

    bota_haber_ver("ahmet_sifirla", {"dukkan": dukkan})
    if pey_var_mi:
        _admin_satisi_duyur(dukkan, biten_urun_id, kapanis["kazanan"], kapanis["pey"], "sure")


def _sayac_gorevini_birak(dukkan, gorev_id):
    oda = odalar.get(dukkan)
    if oda is None or oda.get("sayac_gorev_id") != gorev_id:
        return
    if not oda.get("sayac_aktif"):
        return
    oda["sayac_aktif"] = False
    oda["sayac_gorev_id"] = int(gorev_id) + 1


def dukkan_geri_sayim_gorevi(dukkan, gorev_id, akis="standart"):
    try:
        with app.app_context():
            _dukkan_geri_sayim_ic(dukkan, gorev_id, akis)
    except Exception as hata:
        print(f"[SAYAC] {dukkan} gorev {gorev_id}: {hata}", flush=True)
        _sayac_gorevini_birak(dukkan, gorev_id)
        try:
            with app.app_context():
                _otonom_hatayi_bildir(dukkan, hata)
        except Exception as bildirim:
            print(f"[SAYAC] hata bildirilemedi: {bildirim}", flush=True)
    finally:
        oda = odalar.get(dukkan)
        if oda is not None and oda.get("sayac_gorev_id") == gorev_id and oda.get("sayac_aktif"):
            _sayac_gorevini_birak(dukkan, gorev_id)
            try:
                with app.app_context():
                    _otonom_hatayi_bildir(dukkan, "Sayaç görevi kapanmadan düştü.")
            except Exception as bildirim:
                print(f"[SAYAC] kapanis bildirilemedi: {bildirim}", flush=True)
        try:
            db.session.remove()
        except Exception:
            pass


def _admin_satisi_duyur(dukkan, urun_id, kazanan, fiyat, neden):
    try:
        tutar = float(fiyat or 0)
    except (TypeError, ValueError):
        tutar = 0
    socketio.emit(
        "admin_satis_guncelle",
        {
            "dukkan": dukkan,
            "urun_id": urun_id,
            "kazanan": kazanan or "",
            "fiyat": tutar,
            "neden": neden,
        },
        room="admin_room",
    )


def _nabiz_dokun(dukkan):
    oda = odalar.get(dukkan)
    if oda is not None:
        oda["son_hareket"] = time.time()


def _sessizlik_anonsu(dukkan):
    return


def _sessizlik_dongusu():
    """Sessizlik anonsu devre dışıyken gereksiz arkaplan görevi üretmez."""
    return


def _otonom_urun_satildi(urun):
    if urun is None or urun.silindi_mi is True:
        return True
    yazi = str(urun.durum or "").strip().casefold().replace("ı", "i")
    return yazi == "satildi"


def _otonom_satilmamis_lotlar(dukkan):
    gevent_nefes_al()
    adaylar = (
        Urun.query.filter(
            Urun.dukkan_kodu == dukkan,
            or_(Urun.silindi_mi.is_(False), Urun.silindi_mi.is_(None)),
            or_(Urun.durum.is_(None), Urun.durum.notin_(["Satıldı", "satildi", "SATILDI"])),
            or_(Urun.kaynak_tipi.is_(None), Urun.kaynak_tipi != "canli_yayin"),
        )
        .order_by(Urun.lot_no.asc(), Urun.id.asc())
        .all()
    )
    gevent_nefes_al()
    try:
        from diger_canli_sahne import odunc_mu as _odunc_mu
    except Exception:
        _odunc_mu = None
    sonuc = []
    for idx_u, urun in enumerate(adaylar):
        if idx_u and idx_u % 25 == 0:
            gevent_nefes_al()
        if (
            not _otonom_urun_satildi(urun)
            and str(getattr(urun, "kaynak_tipi", "") or "") != "canli_yayin"
            and not (_odunc_mu(urun.id) if _odunc_mu else False)
        ):
            sonuc.append(urun)
    return sonuc


def _otonom_secere_oku(dukkan, urun, acilis):
    ad = (urun.urun_adi or "Eser").strip()
    aciklama = urun.tanitim_yazisi or ""
    metin = (ahmet_secere_metni(ad, aciklama, acilis) or "").strip()
    if not metin:
        metin = _hazir_secere(urun, acilis)
    if metin:
        ahmet_usta_anons_yap(dukkan, metin, tur="tanitim")


def _otonom_sayaci_baslat(dukkan, urun):
    oda = odalar[dukkan]
    with oda_kilitleri[dukkan]:
        if not oda.get("otonom_aktif") or oda.get("sayac_aktif"):
            return False
        oda["aktif_urun_id"] = urun.id
        gorev = _pazarligi_hazirla(oda, urun)
    socketio.start_background_task(dukkan_geri_sayim_gorevi, dukkan, gorev, "pazarlik")
    return True


def _otonom_hatayi_bildir(dukkan, hata):
    metin = str(hata)
    simdi = time.time()
    onceki = _son_otonom_hata.get(dukkan)
    print(f"[OTONOM] {dukkan}: {metin}", flush=True)
    if onceki and onceki[0] == metin and simdi - onceki[1] < 30:
        return
    _son_otonom_hata[dukkan] = (metin, simdi)
    if dukkan_kalici_durum is not None:
        try:
            dukkan_kalici_durum.kaydet(dukkan, son_hata=metin)
        except Exception as yazma_hata:
            print(f"[OTONOM] hata kaydi yazilamadi: {yazma_hata}", flush=True)
    paket = {"dukkan": dukkan, "mesaj": metin}
    socketio.emit("otonom_hata", paket, room=dukkan)
    socketio.emit("otonom_hata", paket, room="admin_room")


def _otonom_musait_lot(dukkan, oda):
    if oda.get("aktif_urun_id"):
        sahnedeki = db.session.get(Urun, oda.get("aktif_urun_id"))
        if not _otonom_urun_satildi(sahnedeki):
            return sahnedeki.lot_no
    urun = (
        Urun.query.filter(
            Urun.dukkan_kodu == dukkan,
            or_(Urun.silindi_mi.is_(False), Urun.silindi_mi.is_(None)),
            Urun.durum.notin_(["Satıldı", "satildi", "SATILDI"]),
        )
        .order_by(Urun.lot_no.asc(), Urun.id.asc())
        .first()
    )
    return None if urun is None else urun.lot_no


def _otonom_durum_duyur(dukkan, aktif):
    paket = {"dukkan": dukkan, "aktif": bool(aktif)}
    socketio.emit("otonom_durum_degisti", paket, room=dukkan)
    socketio.emit("otonom_durum_degisti", paket, room="admin_room")


def _otonom_sahneyi_indir(dukkan):
    oda = odalar.get(dukkan)
    if oda is not None:
        with oda_kilitleri[dukkan]:
            oda["otonom_aktif"] = False
            oda["sayac_aktif"] = False
            oda["sayac_gorev_id"] += 1
            oda["sayac_kalan"] = 0
            _gizli_pazarligi_kapat(oda)
    _canli_otorite.add(dukkan)
    if dukkan_kalici_durum is not None:
        dukkan_kalici_durum.kaydet(dukkan, otonom_aktif=False, canli_durum=False)
    _sahneyi_bosa_al(dukkan, "durduruldu", sesi_kes=True)
    _otonom_durum_duyur(dukkan, False)


def _otonom_siradaki_sec(dukkan, son_biten_id):
    oda = odalar[dukkan]
    yeniden_sahne = True
    secilen_urun = None
    acilis_fiyati = 0
    kazanan = "Yok"
    kazanan_id = None

    if oda.get("aktif_urun_id") and not oda.get("sayac_aktif"):
        sahnedeki = db.session.get(Urun, oda["aktif_urun_id"])
        if not _otonom_urun_satildi(sahnedeki):
            secilen_urun = sahnedeki
            acilis_fiyati = float(oda["durum"].get("pey") or sahnedeki.acilis_fiyati or 0)
            kazanan = oda["durum"].get("kazanan") or "Yok"
            kazanan_id = oda["durum"].get("kazanan_id")
            yeniden_sahne = False
        else:
            oda["aktif_urun_id"] = None

    if secilen_urun is None:
        en_iyi_ot = OnTeklif.query.filter_by(dukkan_kodu=dukkan).order_by(OnTeklif.id.asc()).first()
        try:
            from diger_canli_sahne import odunc_idleri as _odunc_idleri
            from diger_canli_sahne import odunc_mu as _odunc_mu
        except Exception:
            _odunc_mu = None
            _odunc_idleri = None
        if en_iyi_ot and _odunc_mu and _odunc_idleri and _odunc_mu(en_iyi_ot.urun_id):
            haric = _odunc_idleri()
            en_iyi_ot = (
                OnTeklif.query.filter(
                    OnTeklif.dukkan_kodu == dukkan,
                    ~OnTeklif.urun_id.in_(haric),
                )
                .order_by(OnTeklif.id.asc())
                .first()
                if haric
                else None
            )
        if en_iyi_ot:
            on_urun = db.session.get(Urun, en_iyi_ot.urun_id)
            if not _otonom_urun_satildi(on_urun) and on_urun.id != son_biten_id:
                secilen_urun = on_urun
                acilis_fiyati = float(en_iyi_ot.teklif)
                kazanan = en_iyi_ot.musteri_adi
                kazanan_id = en_iyi_ot.musteri_id
            elif _otonom_urun_satildi(on_urun):
                db.session.delete(en_iyi_ot)
                db.session.commit()

    if secilen_urun is None:
        aciklar = _otonom_satilmamis_lotlar(dukkan)
        if son_biten_id and len(aciklar) > 1:
            biten = next((u for u in aciklar if u.id == son_biten_id), None)
            diger = [u for u in aciklar if u.id != son_biten_id]
            esik = int(biten.lot_no or 0) if biten is not None else -1
            secilen_urun = next(
                (u for u in diger if int(u.lot_no or 0) > esik),
                diger[0] if diger else None,
            )
        elif aciklar:
            secilen_urun = aciklar[0]
        if secilen_urun is not None and acilis_fiyati == 0 and kazanan == "Yok":
            acilis_fiyati = float(secilen_urun.acilis_fiyati or 0)

    if secilen_urun is None:
        return None
    return secilen_urun, acilis_fiyati, kazanan, kazanan_id, yeniden_sahne


def _otonom_secileni_yayinla(dukkan, secilen_urun, acilis_fiyati, kazanan, kazanan_id):
    oda = odalar[dukkan]
    with oda_kilitleri[dukkan]:
        if not oda.get("otonom_aktif") or oda.get("sayac_aktif"):
            return False
        oda["aktif_urun_id"] = secilen_urun.id
        oda["durum"]["durum"] = "Bekliyor"
        oda["durum"]["pey"] = acilis_fiyati
        oda["durum"]["kazanan"] = kazanan
        oda["durum"]["kazanan_id"] = kazanan_id
        oda["durum"]["sure_bitis"] = 0
        oda["lot_kapanis"] = ""
        oda["satildi"] = False
        oda["satis_tebrik_bekleniyor"] = False
        oda["karar_pey_geldi"] = False
        oda["sayac_aktif"] = False
        oda["sayac_kalan"] = 180
        oda["son_hareket"] = time.time()
        oda["son_sessizlik"] = 0
        secilen_urun.guncel_fiyat = acilis_fiyati
        secilen_urun.durum = "Aktif"
        secilen_urun.kazanan_adi = kazanan
        secilen_urun.kazanan_id = kazanan_id
        paket = secilen_urun.to_dict()
        lot_no = secilen_urun.lot_no
        baslik = secilen_urun.urun_adi
        hemen_al = secilen_urun.hemen_al_fiyati or 0
        tanitim = secilen_urun.tanitim_yazisi or ""
        urun_id = secilen_urun.id
        db.session.add(secilen_urun)
        db.session.commit()
    for idx_t, _takip in enumerate(UrunTakip.query.filter_by(urun_id=urun_id).all()):
        if idx_t and idx_t % 20 == 0:
            gevent_nefes_al()
        _iki_odayi(
            "urun_takip_bildirimi",
            {
                "dukkan": dukkan,
                "urun_id": urun_id,
                "mesaj": f"Takip ettiğiniz Lot #{lot_no} ({baslik}) sahneye alındı!",
            },
            dukkan,
        )
    sahneyi_herkese_yayinla(
        dukkan,
        paket,
        {
            "dukkan": dukkan,
            "urun_id": urun_id,
            "pey": acilis_fiyati,
            "kazanan": kazanan,
            "kazanan_id": kazanan_id,
        },
        yeni_urun=True,
    )
    bota_haber_ver(
        "urun_sahneye_aldi",
        {
            "dukkan": dukkan,
            "lot": lot_no,
            "baslik": baslik,
            "acilis": acilis_fiyati,
            "guncel_fiyat": acilis_fiyati,
            "hemen_al": hemen_al,
            "tanitim_yazisi": tanitim,
        },
    )
    _iki_odayi(
        "sayac_guncelle",
        {
            "dukkan": dukkan,
            "kalan": 180,
            "kalan_sure": 180,
            "toplam": 180,
            "sayac_gorunsun": True,
            "sayac_aktif": False,
            "asama": "bekliyor",
        },
        dukkan,
    )
    return True


def _otonom_donguyu_garantile(dukkan):
    if _otonom_dongu_calisiyor.get(dukkan):
        return
    if dukkan_kalici_durum is not None and not dukkan_kalici_durum.lider_ol(dukkan):
        return
    _otonom_sahipleri.add(dukkan)
    _otonom_dongu_calisiyor[dukkan] = True
    socketio.start_background_task(dukkan_otonom_dongusu, dukkan)


def _otonomu_baslat(dukkan):
    oda = odalar[dukkan]
    if dukkan_kalici_durum is not None:
        dukkan_kalici_durum.lider_ol(dukkan, zorla=True)
        dukkan_kalici_durum.kaydet(dukkan, otonom_aktif=True, son_hata="")
    oda["otonom_aktif"] = True
    lot = _otonom_musait_lot(dukkan, oda)
    if not (oda.get("aktif_urun_id") and oda.get("sayac_aktif")):
        secim = _otonom_siradaki_sec(dukkan, None)
        if secim is not None:
            secilen_urun, acilis_fiyati, kazanan, kazanan_id, _yeniden = secim
            secilen_lot = getattr(secilen_urun, "lot_no", None)
            if _otonom_secileni_yayinla(dukkan, secilen_urun, acilis_fiyati, kazanan, kazanan_id):
                lot = secilen_lot
    _otonom_donguyu_garantile(dukkan)
    _otonom_durum_duyur(dukkan, True)
    return lot


def _otonom_bayraklarini_kapat(kodlar):
    """Otonom bayrağını PostgreSQL + Redis + bellekte aynı anda kapatır (eski önbellek yazımı atlatamaz)."""
    kodlar = [k for k in (kodlar or []) if k in odalar]
    if not kodlar:
        return
    for kod in kodlar:
        if _otonom_dongu_calisiyor.get(kod):
            _otonom_sahipleri.add(kod)  # sahne indirme sorumluluğu kaybolmasın
        odalar[kod]["otonom_aktif"] = False
        _otonom_dongu_calisiyor[kod] = False
    if dukkan_kalici_durum is None:
        return
    onbellek = getattr(dukkan_kalici_durum, "_BELLEK_CACHE", None)
    for kod in kodlar:
        if isinstance(onbellek, dict):
            onbellek.pop(kod, None)
        try:
            dukkan_kalici_durum.kaydet(kod, otonom_aktif=False)
        except Exception as hata:
            _db_baglanti_hatasi_temizle(hata)
            print(f"[OTONOM] {kod} kalici kapatma hatasi: {hata}", flush=True)
    try:
        from sqlalchemy import bindparam

        db.session.execute(
            text("UPDATE dukkan_durum SET otonom_aktif = :kapali WHERE dukkan_kodu IN :kodlar AND otonom_aktif = :acik")
            .bindparams(bindparam("kodlar", expanding=True)),
            {"kapali": False, "acik": True, "kodlar": kodlar},
        )
        db.session.commit()
    except Exception as hata:
        _db_baglanti_hatasi_temizle(hata)
        print(f"[OTONOM] dukkan_durum dogrudan kapatma atlandi: {hata}", flush=True)
    try:
        anasayfa_onbellek_sil()
    except Exception:
        pass


def _otonomu_durdur(dukkan):
    dongu_vardi = bool(_otonom_dongu_calisiyor.get(dukkan))
    _otonom_bayraklarini_kapat([dukkan])
    oda = odalar.get(dukkan)
    if oda is not None:
        oda["otonom_aktif"] = False
    sahip = dukkan in _otonom_sahipleri or dongu_vardi
    if sahip or (oda is not None and (oda.get("aktif_urun_id") or oda.get("sayac_aktif")) and dukkan in _canli_otorite):
        _otonom_sahipleri.discard(dukkan)
        _otonom_sahneyi_indir(dukkan)
        return
    _otonom_durum_duyur(dukkan, False)


def _diger_ozel_yayinda():
    """Özel yayın kaydı Diğer dükkanını otonom sırasından düşürür."""
    try:
        from moduller.sosyal_havuz.canli_durum_ve_pey import ozel_yayin_acik_mi

        return bool(ozel_yayin_acik_mi())
    except Exception:
        return False


def _diger_sahneyi_ozel_yayina_birak(dukkan, oda):
    if dukkan != "diger" or oda is None:
        return
    bosalt = False
    with oda_kilitleri[dukkan]:
        if oda.get("sayac_aktif"):
            oda["sayac_aktif"] = False
            oda["sayac_gorev_id"] = int(oda.get("sayac_gorev_id") or 0) + 1
            oda["sayac_kalan"] = 0
            _gizli_pazarligi_kapat(oda)
            bosalt = True
        if oda.get("aktif_urun_id"):
            bosalt = True
    if bosalt:
        _sahneyi_bosa_al(dukkan, "ozel_yayin", sesi_kes=True)


def diger_otonom_pas_gec(pas):
    """Özel yayın açılınca Diğer dükkanını sıradan çıkarır, kapanınca aynı döngüye alır."""
    kod = "diger"
    oda = odalar.get(kod)
    if oda is None:
        return
    if pas:
        sahip = (
            kod in _otonom_sahipleri
            or bool(_otonom_dongu_calisiyor.get(kod))
            or kod in _canli_otorite
        )
        if sahip:
            _diger_sahneyi_ozel_yayina_birak(kod, oda)
        return
    if oda.get("otonom_aktif"):
        _otonom_donguyu_garantile(kod)


def otonom_acilista_kurtar():
    """Sunucu yeniden başladığında 7/24 Otonom Mezat açık ama sahnesi boş kalan
    salonlarda eski sürecin bayat lider kilidini devralıp ilk uygun ürünü sahneye sürer.
    """
    with app.app_context():
        try:
            toplu = None
            if dukkan_kalici_durum is not None:
                try:
                    toplu = dukkan_kalici_durum.toplu_oku()
                except Exception as toplu_hata:
                    _db_baglanti_hatasi_temizle(toplu_hata)
                    toplu = None
            for kod in list(DUKKANLAR.keys()):
                gevent_nefes_al()
                oda = odalar.get(kod)
                if oda is None:
                    continue
                try:
                    if toplu is not None:
                        aktif = bool((toplu.get(kod) or {}).get("otonom_aktif"))
                    else:
                        aktif = (
                            dukkan_kalici_durum.otonom_mu(kod)
                            if dukkan_kalici_durum is not None
                            else bool(oda.get("otonom_aktif"))
                        )
                    oda["otonom_aktif"] = bool(aktif)
                    if not aktif:
                        continue
                    if kod == "diger" and _diger_ozel_yayinda():
                        continue
                    if dukkan_kalici_durum is not None and kod not in _otonom_sahipleri:
                        dukkan_kalici_durum.lider_ol(kod, zorla=True)
                    gevent_nefes_al()
                    if not oda.get("aktif_urun_id"):
                        secim = _otonom_siradaki_sec(kod, None)
                        gevent_nefes_al()
                        if secim is not None:
                            secilen_urun, acilis_fiyati, kazanan, kazanan_id, _yeniden = secim
                            if _otonom_secileni_yayinla(
                                kod, secilen_urun, acilis_fiyati, kazanan, kazanan_id
                            ):
                                print(
                                    f"[BOOT] otonom sahne kurtarildi: {kod} -> Lot #{secilen_urun.lot_no} (id={secilen_urun.id})",
                                    flush=True,
                                )
                    _otonom_donguyu_garantile(kod)
                except Exception as dukkan_hata:
                    _db_baglanti_hatasi_temizle(dukkan_hata)
                    print(f"[OTONOM] {kod} acilis kurtarma atlandi: {dukkan_hata}", flush=True)
                finally:
                    _oturumu_birak()
                    gevent_nefes_al()
        except Exception as hata:
            _db_baglanti_hatasi_temizle(hata)
            print(f"[OTONOM] acilis kurtarma hatasi: {hata}", flush=True)
        finally:
            db.session.remove()


def _otonom_gozcusu():
    otonom_acilista_kurtar()
    with app.app_context():
        while True:
            try:
                if dukkan_kalici_durum is not None:
                    toplu = dukkan_kalici_durum.toplu_oku()
                    for kod in list(DUKKANLAR.keys()):
                        gevent_nefes_al()
                        aktif = bool((toplu.get(kod) or {}).get("otonom_aktif"))
                        oda = odalar.get(kod)
                        if oda is not None and bool(oda.get("otonom_aktif")) != aktif:
                            oda["otonom_aktif"] = aktif
                        if aktif:
                            _otonom_donguyu_garantile(kod)
            except Exception as hata:
                _db_baglanti_hatasi_temizle(hata)
                print(f"[OTONOM] gozcu: {hata}", flush=True)
            finally:
                db.session.remove()
            socketio.sleep(2)


def dukkan_otonom_dongusu(dukkan):
    with app.app_context():
        _dukkan_otonom_dongusu_ic(dukkan)


def _dukkan_otonom_dongusu_ic(dukkan):
    oda = odalar[dukkan]
    kural = DUKKANLAR[dukkan]
    _otonom_dongu_calisiyor[dukkan] = True
    _otonom_sahipleri.add(dukkan)
    son_biten_id = None
    liderlik_dustu = False
    print(f"🤖 [{kural['ad']}] 3 Dakikalık Otonom Mezat Başlatıldı...")
    try:
        while oda.get("otonom_aktif"):
            gevent_nefes_al()
            with app.app_context():
                try:
                    if dukkan_kalici_durum is not None:
                        if not dukkan_kalici_durum.otonom_mu(dukkan):
                            oda["otonom_aktif"] = False
                            break
                        if not dukkan_kalici_durum.lider_ol(dukkan):
                            liderlik_dustu = True
                            break
                        _oturumu_birak()
                        gevent_nefes_al()
                    if dukkan == "diger" and _diger_ozel_yayinda():
                        _diger_sahneyi_ozel_yayina_birak(dukkan, oda)
                        _oturumu_birak()
                        socketio.sleep(1)
                        continue
                    if oda.get("aktif_urun_id") and oda.get("sayac_aktif"):
                        pass
                    else:
                        secim = _otonom_siradaki_sec(dukkan, son_biten_id)
                        gevent_nefes_al()
                        if secim is None:
                            if oda.get("otonom_bos_uyari") != "bekliyor":
                                oda["otonom_bos_uyari"] = "bekliyor"
                                _otonom_hatayi_bildir(dukkan, "Bekleyen satılmamış ürün yok; yeni ürün eklenene kadar bekleniyor.")
                            _oturumu_birak()
                            socketio.sleep(15)
                            continue
                        oda.pop("otonom_bos_uyari", None)
                        secilen_urun, acilis_fiyati, kazanan, kazanan_id, yeniden_sahne = secim
                        try:
                            secilen_id = int(secilen_urun.id) if secilen_urun is not None else None
                        except Exception:
                            secilen_id = None
                        if yeniden_sahne and not _otonom_secileni_yayinla(
                            dukkan, secilen_urun, acilis_fiyati, kazanan, kazanan_id
                        ):
                            _oturumu_birak()
                            socketio.sleep(0.5)
                            continue
                        gevent_nefes_al()
                        if secilen_id:
                            bagli_urun = db.session.get(Urun, secilen_id)
                            if bagli_urun is not None:
                                secilen_urun = bagli_urun
                        _otonom_secere_oku(dukkan, secilen_urun, acilis_fiyati)
                        _otonom_sayaci_baslat(dukkan, secilen_urun)
                        son_biten_id = secilen_id
                        _oturumu_birak()

                    son_lider_ts = time.monotonic()
                    while oda.get("otonom_aktif") and oda.get("aktif_urun_id") and oda.get("sayac_aktif"):
                        if dukkan_kalici_durum is not None:
                            simdi_mon = time.monotonic()
                            if (simdi_mon - son_lider_ts) >= 12.0:
                                son_lider_ts = simdi_mon
                                if not dukkan_kalici_durum.lider_ol(dukkan):
                                    liderlik_dustu = True
                                    break
                            if not dukkan_kalici_durum.otonom_mu(dukkan):
                                oda["otonom_aktif"] = False
                                oda["sayac_aktif"] = False
                                oda["sayac_gorev_id"] += 1
                                break
                        if dukkan == "diger" and _diger_ozel_yayinda():
                            break
                        _oturumu_birak()
                        socketio.sleep(1)
                    if dukkan == "diger" and oda.get("otonom_aktif") and not liderlik_dustu and _diger_ozel_yayinda():
                        _diger_sahneyi_ozel_yayina_birak(dukkan, oda)
                        _oturumu_birak()
                        socketio.sleep(1)
                        continue
                    if liderlik_dustu or not oda.get("otonom_aktif"):
                        break
                    if oda.pop("lot_kapanis", "") == "satildi":
                        _satis_tebrik_bitisini_bekle(dukkan)
                        _sahneyi_bosa_al(dukkan, "satildi", sesi_kes=False)
                        _oturumu_birak()
                        socketio.sleep(2.5)
                    else:
                        _oturumu_birak()
                        socketio.sleep(1.5)
                except Exception as hata:
                    _db_baglanti_hatasi_temizle(hata)
                    _otonom_hatayi_bildir(dukkan, hata)
                    _oturumu_birak()
                    socketio.sleep(3)
    finally:
        _otonom_dongu_calisiyor[dukkan] = False
        if liderlik_dustu:
            _otonom_sahipleri.discard(dukkan)
        else:
            try:
                with app.app_context():
                    if dukkan_kalici_durum is not None:
                        dukkan_kalici_durum.lider_birak(dukkan)
                        if not dukkan_kalici_durum.otonom_mu(dukkan):
                            _otonom_sahipleri.discard(dukkan)
                            _otonom_sahneyi_indir(dukkan)
            except Exception as hata:
                _otonom_hatayi_bildir(dukkan, hata)
        try:
            db.session.remove()
        except Exception:
            pass


def _otonom_salonlari_uygula(durum, nesil):
    """17 salonu arka planda gevent döngüsünü kilitlemeden açar veya kapatır."""
    global _otonom_toplu_islem
    with app.app_context():
        _otonom_toplu_islem = True
        try:
            for indeks, d in enumerate(list(DUKKANLAR.keys())):
                if nesil != _otonom_toplu_nesil:
                    break
                try:
                    if indeks > 0:
                        _oturumu_birak()
                        socketio.sleep(0.05)
                    if nesil != _otonom_toplu_nesil:
                        break
                    if durum:
                        _otonomu_baslat(d)
                    else:
                        _otonomu_durdur(d)
                except Exception as hata:
                    print(f"[OTONOM] {d} iz:\n{traceback.format_exc()}", flush=True)
                    _db_baglanti_hatasi_temizle(hata)
                    _otonom_hatayi_bildir(d, hata)
                finally:
                    try:
                        db.session.remove()
                    except Exception:
                        pass
        finally:
            sahibi = nesil == _otonom_toplu_nesil
            if sahibi:
                _otonom_toplu_islem = False
                try:
                    _dukkan_canli_yayinla()
                except Exception as hata:
                    print(f"[OTONOM] canli harita: {hata}", flush=True)
            try:
                db.session.remove()
            except Exception:
                pass


def otonom_toplu_tetikle(durum):
    global _otonom_toplu_nesil
    _otonom_toplu_nesil += 1
    if not durum:
        try:
            _otonom_bayraklarini_kapat(list(DUKKANLAR.keys()))
        except Exception as hata:
            print(f"[OTONOM] toplu kalici kapatma hatasi: {hata}", flush=True)
    socketio.start_background_task(_otonom_salonlari_uygula, bool(durum), _otonom_toplu_nesil)
    return _otonom_toplu_nesil


def _sahneyi_bosa_al(dukkan, neden, sesi_kes=True):
    """Ürün satılınca veya geri çekilince sahneyi boşalt."""
    _canli_otorite.add(dukkan)
    oda = odalar.get(dukkan)
    if dukkan == "diger" and oda is not None and oda.get("aktif_urun_id"):
        try:
            biten = db.session.get(Urun, oda.get("aktif_urun_id"))
            if diger_canli_sahne.kaynak_mi(biten):
                diger_canli_sahne.taramayi_sil()
                oda["canli_secere"] = ""
                _iki_odayi(
                    "diger_canli_sahne",
                    {
                        "canli_yayin": False,
                        "secere": "",
                        "tarandi": False,
                        "urun_adi": "",
                        "ai": False,
                    },
                    dukkan,
                )
        except Exception:
            db.session.rollback()
    if oda is not None:
        oda["aktif_urun_id"] = None
        oda["durum"]["durum"] = "bosta"
        if neden != "satildi":
            oda.pop("son_satis", None)
    if sesi_kes:
        _sahne_sesini_kes(dukkan)
    mesaj = (
        "Sıradaki ürün hazırlanıyor..."
        if neden == "satildi"
        else "Yeni ürün sahneye bekleniyor..."
    )
    _iki_odayi(
        "sahne_bosta",
        {"dukkan": dukkan, "neden": neden, "mesaj": mesaj, "sesi_koru": not sesi_kes},
        dukkan,
    )
    _dukkan_canli_yayinla()


def _diger_canli_sahneyi_birak():
    """Özel yayın kapanınca yalnız geçici canlı ürünü sahneden indirir."""
    dukkan = "diger"
    oda = odalar.get(dukkan)
    if oda is None or not oda.get("aktif_urun_id"):
        return
    urun = db.session.get(Urun, oda.get("aktif_urun_id"))
    if not diger_canli_sahne.kaynak_mi(urun):
        return
    with oda_kilitleri[dukkan]:
        oda["sayac_aktif"] = False
        oda["sayac_gorev_id"] = int(oda.get("sayac_gorev_id") or 0) + 1
        oda["durum"]["pey"] = 0
        oda["durum"]["kazanan"] = "Yok"
        oda["durum"]["kazanan_id"] = None
        oda["aktif_urun_id"] = None
        _gizli_pazarligi_kapat(oda)
    _sahneyi_bosa_al(dukkan, "bekleme")


def sahneyi_herkese_yayinla(dukkan, urun_paket, pey_paket=None, yeni_urun=False):
    """Sahne değişimini ilgili dükkân odasına bir kez duyurur."""
    oda = odalar.get(dukkan)
    if oda is not None and urun_paket:
        oda.pop("son_satis", None)
    yayin = dict(urun_paket) if urun_paket else urun_paket
    if yayin:
        yayin["dukkan"] = dukkan
        yayin["sahne_dukkan"] = dukkan
    if yeni_urun:
        _sahne_sesini_kes(dukkan)
        socketio.emit(
            "yeni_urun_sahneye_alindi",
            {"dukkan": dukkan, "urun_id": (yayin or {}).get("id")},
            room=dukkan,
        )
    socketio.emit("yeni_sahne_urunu", yayin, room=dukkan)
    if yayin:
        socketio.emit("yeni_sahne_urunu", yayin, room="admin_room")
    if pey_paket:
        _pey_duyur(dukkan, pey_paket)
    _dukkan_canli_yayinla()


def _sahne_asamasi(oda):
    asama = (oda or {}).get("mevat_asama") or (oda or {}).get("asama") or ""
    if asama in ("pazarlik", "karar"):
        return asama
    if (oda or {}).get("sayac_aktif"):
        return "karar" if int((oda or {}).get("sayac_kalan") or 0) <= 60 else "pazarlik"
    return "bekliyor"


def _sahne_durumu_paketi(dukkan):
    """Odadaki canlı lotu, görseli, peyi ve sayaç aşamasını tek pakette toplar."""
    oda = odalar.get(dukkan) or {}
    durum = oda.get("durum") or {}
    asama = _sahne_asamasi(oda)
    try:
        ham = max(0, int(oda.get("sayac_kalan") or 0))
    except (TypeError, ValueError):
        ham = 0
    toplam = 180 if asama == "pazarlik" else (60 if asama == "karar" else 0)
    aktif = None
    urun_id = oda.get("aktif_urun_id")
    try:
        if urun_id:
            urun = db.session.get(Urun, urun_id)
            if urun and not urun.silindi_mi:
                aktif = urun.to_dict()
    finally:
        _oturumu_birak()
    gorseller = (aktif or {}).get("fotograflar") or []
    return {
        "dukkan": dukkan,
        "aktif_urun": aktif,
        "aktif_urun_id": urun_id,
        "pey": durum.get("pey") or 0,
        "kazanan": durum.get("kazanan") or "Yok",
        "kazanan_id": durum.get("kazanan_id"),
        "acilis_fiyati": (aktif or {}).get("fiyat") or 0,
        "gorsel": gorseller[0] if gorseller else ((aktif or {}).get("video") or ""),
        "kalan": ham,
        "kalan_sure": ham,
        "ham_kalan": ham,
        "toplam": toplam,
        "asama": asama,
        "durum": durum.get("durum") or "Bekliyor",
        "sayac_aktif": bool(oda.get("sayac_aktif")),
        "sayac_gorunsun": bool(oda.get("sayac_aktif")),
    }


def _sahne_anlik_yayinla(dukkan):
    try:
        paket = _sahne_durumu_paketi(dukkan)
    except Exception as hata:
        print(f"[SAHNE] anlik durum: {hata}", flush=True)
        return
    _iki_odayi("sahne_durumu", paket, dukkan)


def _sahne_urun_bilgisi(dukkan):
    oda = odalar.get(dukkan) or {}
    urun_id = oda.get("aktif_urun_id")
    urun = db.session.get(Urun, urun_id) if urun_id else None
    try:
        pey = float((oda.get("durum") or {}).get("pey") or 0)
    except (TypeError, ValueError):
        pey = 0
    acilis = float(getattr(urun, "acilis_fiyati", 0) or 0) if urun else 0
    guncel = pey if pey > 0 else acilis
    ad = (getattr(urun, "urun_adi", None) or "Eser").strip() if urun else ""
    aciklama = (getattr(urun, "tanitim_yazisi", None) or "").strip() if urun else ""
    return urun, ad, aciklama, int(round(acilis)), int(round(guncel))


def _sayaci_tetikle(dukkan):
    oda = odalar[dukkan]
    if not oda.get("aktif_urun_id"):
        return False
    with oda_kilitleri[dukkan]:
        urun = db.session.get(Urun, oda["aktif_urun_id"])
        gorev = _pazarligi_hazirla(oda, urun)
    socketio.start_background_task(dukkan_geri_sayim_gorevi, dukkan, gorev, "pazarlik")
    socketio.emit("mezat_basladi_muzik", room=dukkan)
    return True


def _kopru_kabul():
    """Boş token dış köprüyü reddeder. Aynı sunucu, geçerli token veya yönetici oturumu geçer."""
    if session.get("is_admin") is True and session.get("admin_2fa_ok") is True:
        return True
    if _yerel_adres_mi(request.remote_addr):
        return True
    beklenen = (os.environ.get("ENTEGRASYON_TOKEN") or "").strip()
    if not beklenen:
        return False
    veri = request.get_json(silent=True) or {}
    gelen = (
        request.headers.get("X-Entegrasyon-Token")
        or request.headers.get("X-Mezat-Key")
        or str(veri.get("token") or "")
    )
    return _sabit_esit(str(gelen or "").strip(), beklenen)


def _aktif_yayin_dukkani(istenen=None):
    if istenen:
        kod = dukkan_dogrula(istenen)
        if (odalar.get(kod) or {}).get("aktif_urun_id"):
            return kod
    for kod, oda in odalar.items():
        if oda.get("aktif_urun_id") and oda.get("sayac_aktif"):
            return kod
    for kod, oda in odalar.items():
        if oda.get("aktif_urun_id"):
            return kod
    return None


def _havuz_gorsel(urun):
    for foto in list(getattr(urun, "fotograflar", None) or []):
        adres = str(foto or "").strip()
        if adres:
            return adres
    return str(getattr(urun, "video", None) or "").strip()


def _havuz_ham_satir(urun, teklif=None, sira_id=0):
    return {
        "urun_id": urun.id,
        "lot": urun.lot_no,
        "dukkan": urun.dukkan_kodu or "gumus",
        "baslik": urun.urun_adi or "",
        "aciklama": urun.tanitim_yazisi or "",
        "gorsel": _havuz_gorsel(urun),
        "acilis_fiyat": float(urun.acilis_fiyati or 0),
        "hemen_al_fiyat": float(urun.hemen_al_fiyati or 0),
        "on_teklif": float(teklif.teklif) if teklif is not None else 0,
        "teklif_veren": (teklif.musteri_adi if teklif is not None else "") or "",
        "teklif_id": int(sira_id or (teklif.id if teklif is not None else 0) or 0),
    }


def _aktif_on_teklif_haritasi():
    gevent_nefes_al()
    ham = OnTeklif.query.order_by(OnTeklif.id.desc()).all()
    if not ham:
        return {}
    gevent_nefes_al()
    urunler = {
        kayit.id: kayit
        for kayit in Urun.query.filter(Urun.id.in_({satir.urun_id for satir in ham})).all()
    }
    gevent_nefes_al()
    harita = {}
    for idx_ot, teklif in enumerate(ham):
        if idx_ot and idx_ot % 25 == 0:
            gevent_nefes_al()
        urun = urunler.get(teklif.urun_id)
        if (
            urun is None
            or urun.silindi_mi
            or _otonom_urun_satildi(urun)
            or (urun.dukkan_kodu or "") not in DUKKANLAR
            or str(getattr(urun, "kaynak_tipi", "") or "") == "canli_yayin"
        ):
            continue
        kutu = harita.get(urun.id)
        if kutu is None:
            harita[urun.id] = {"urun": urun, "teklif": teklif, "yeni_id": teklif.id}
            continue
        kutu["yeni_id"] = max(int(kutu["yeni_id"]), int(teklif.id))
        onceki = kutu["teklif"]
        if float(teklif.teklif or 0) > float(onceki.teklif or 0) or (
            float(teklif.teklif or 0) == float(onceki.teklif or 0) and teklif.id > onceki.id
        ):
            kutu["teklif"] = teklif
    return harita


def _havuz_kaynagini_dusur(sahne_urun, kazanan_adi="", kazanan_id=None, satis_fiyati=None):
    try:
        from diger_canli_sahne import odunc_birak, odunc_sahne_mi
    except Exception:
        return
    if sahne_urun is None or not odunc_sahne_mi(getattr(sahne_urun, "id", None)):
        return
    kaynak_id = odunc_birak()
    if not kaynak_id:
        return
    try:
        kaynak = db.session.get(Urun, int(kaynak_id))
        if kaynak is None or kaynak.silindi_mi or _otonom_urun_satildi(kaynak):
            return
        ad = str(kazanan_adi or "").strip() or "Yok"
        kaynak.kazanan_adi = ad
        kaynak.kazanan_id = kazanan_id
        if satis_fiyati not in (None, "", 0, 0.0):
            try:
                kaynak.guncel_fiyat = float(satis_fiyati)
            except (TypeError, ValueError):
                pass
        stok_satis_sonrasi_dus(kaynak)
        try:
            kalan_stok = int(getattr(kaynak, "stok_adedi", 0) or 0)
        except (TypeError, ValueError):
            kalan_stok = 0
        kaynak.durum = "Aktif" if kalan_stok > 0 else "Satıldı"
        OnTeklif.query.filter_by(urun_id=kaynak.id).delete(synchronize_session=False)
        try:
            from tedarikci_havuzu import tedarikci_satis_senkronla

            tedarikci_satis_senkronla(
                kaynak,
                kazanan_adi=ad,
                kazanan_id=kazanan_id,
                satis_fiyati=satis_fiyati or getattr(kaynak, "guncel_fiyat", None),
                commit=False,
            )
        except Exception as hata:
            print(f"[TEDARIKCI] odunc kaynak senkronu atlandi: {hata}", flush=True)
        db.session.add(kaynak)
        db.session.commit()
    except Exception:
        db.session.rollback()


def _havuz_odunc_pas(urun_id):
    try:
        from diger_canli_sahne import odunc_birak, odunc_sahne_mi
    except Exception:
        return
    if odunc_sahne_mi(urun_id):
        odunc_birak()


def _sahne_kuyrugunu_yayinla():
    from diger_canli_sahne import kuyruk_listesi

    _iki_odayi(
        "sahne_kuyrugu_guncellendi",
        {"dukkan": "diger", "siradaki_urunler": kuyruk_listesi()},
        "diger",
    )


def _diger_katalog_sahneye_al(urun_id, istenen_dukkan=""):
    from diger_canli_sahne import hazirla as _diger_canli_hazirla
    from diger_canli_sahne import odunc_birak, odunc_yaz

    try:
        urun = db.session.get(Urun, urun_id)
        if (
            urun is None
            or urun.silindi_mi
            or _otonom_urun_satildi(urun)
            or str(getattr(urun, "kaynak_tipi", "") or "") == "canli_yayin"
        ):
            return {"success": False, "mesaj": "Ürün katalogda yok."}, 404
        kaynak = urun.dukkan_kodu or "gumus"
        if kaynak not in DUKKANLAR:
            return {"success": False, "mesaj": "Kaynak dükkan bulunamadı."}, 400
        istenen = str(istenen_dukkan or "").strip().lower()
        if istenen and istenen != kaynak:
            return {"success": False, "mesaj": "Kaynak dükkan ürünle eşleşmiyor."}, 400
        for kod, kaynak_oda in odalar.items():
            if kod != "diger" and kaynak_oda.get("aktif_urun_id") == urun.id:
                return {"success": False, "mesaj": "Bu ürün kendi dükkanının canlı sahnesinde."}, 409
        en_yuksek = (
            OnTeklif.query.filter_by(urun_id=urun.id)
            .order_by(OnTeklif.teklif.desc(), OnTeklif.id.desc())
            .first()
        )
        if en_yuksek is not None:
            baslangic = float(en_yuksek.teklif or 0)
            kazanan = en_yuksek.musteri_adi or "Yok"
            kazanan_id = en_yuksek.musteri_id
        else:
            baslangic = float(urun.acilis_fiyati or 0)
            kazanan = "Yok"
            kazanan_id = None
        try:
            odunc_birak()
            yer = _diger_canli_hazirla(db, Urun, baslangic, urun.hemen_al_fiyati)
            if yer is None:
                return {"success": False, "mesaj": "Canlı sahne açılamadı."}, 500
            yer.urun_adi = (urun.urun_adi or "Ürün")[:200]
            yer.tanitim_yazisi = (urun.tanitim_yazisi or "")[:1500]
            yer.fotograflar = list(urun.fotograflar or [])
            yer.video = urun.video or ""
            yer.kategori = urun.kategori or "Genel"
            yer.hemen_al_fiyati = float(urun.hemen_al_fiyati or 0)
            yer.acilis_fiyati = baslangic
            yer.guncel_fiyat = baslangic
            yer.kazanan_adi = kazanan
            yer.kazanan_id = kazanan_id
            yer.durum = "Aktif"
            yer.stok_adedi = 1
            yer.silindi_mi = False
            yer.lot_no = int(urun.lot_no or 1)
            yer.kaynak_tipi = "canli_yayin"
            db.session.add(yer)
            db.session.commit()
            odunc_yaz(urun.id, yer.id)
            oda = odalar["diger"]
            with oda_kilitleri["diger"]:
                oda["sayac_aktif"] = False
                oda["sayac_gorev_id"] += 1
                oda["sayac_kalan"] = 0
                _gizli_pazarligi_kapat(oda)
                oda["aktif_urun_id"] = yer.id
                oda["canli_secere"] = (yer.tanitim_yazisi or "")[:1500]
                gorev = _pazarligi_hazirla(oda, yer)
                oda["sayac_kalan"] = 180
                oda["durum"]["pey"] = baslangic
                oda["durum"]["kazanan"] = kazanan
                oda["durum"]["kazanan_id"] = kazanan_id
                oda["son_teklif_veren_id"] = kazanan_id
                oda["lot_kapanis"] = ""
                oda["satildi"] = False
                oda["satis_tebrik_bekleniyor"] = False
                oda["karar_pey_geldi"] = False
                oda["son_hareket"] = time.time()
            paket = yer.to_dict()
            socketio.start_background_task(dukkan_geri_sayim_gorevi, "diger", gorev, "pazarlik")
            sahneyi_herkese_yayinla(
                "diger",
                paket,
                {
                    "dukkan": "diger",
                    "urun_id": yer.id,
                    "pey": baslangic,
                    "kazanan": kazanan,
                    "kazanan_id": kazanan_id,
                },
                yeni_urun=True,
            )
            _iki_odayi(
                "diger_canli_sahne",
                {
                    "dukkan": "diger",
                    "canli_yayin": True,
                    "secere": yer.tanitim_yazisi or "",
                    "tarandi": bool((yer.tanitim_yazisi or "").strip()),
                    "ai": False,
                    "urun_adi": yer.urun_adi,
                    "ad": yer.urun_adi,
                    "lot": yer.lot_no,
                },
                "diger",
            )
            socketio.emit("mezat_basladi_muzik", room="diger")
            ahmet_kisa_acilis_seslendir("diger", yer.urun_adi or "", baslangic, yer.lot_no or "")
            _sahne_anlik_yayinla("diger")
            return {
                "success": True,
                "mesaj": "Ürün Diğer sahnesine alındı. 180 saniyelik sayaç başladı.",
                "urun_id": urun.id,
                "kaynak_dukkan": kaynak,
                "baslangic": baslangic,
                "kazanan": kazanan,
            }, 200
        except Exception as hata:
            db.session.rollback()
            try:
                odunc_birak()
            except Exception:
                pass
            return {"success": False, "mesaj": "Sahneye alınamadı: " + str(hata)}, 500
    finally:
        db.session.remove()


def _sahne_kuyruk_karti(urun):
    en_yuksek = (
        OnTeklif.query.filter_by(urun_id=urun.id)
        .order_by(OnTeklif.teklif.desc(), OnTeklif.id.desc())
        .first()
    )
    baslangic = float(en_yuksek.teklif or 0) if en_yuksek is not None else float(urun.acilis_fiyati or 0)
    return {
        "urun_id": int(urun.id),
        "lot_no": int(urun.lot_no or 0),
        "baslik": urun.urun_adi or "",
        "gorsel": _havuz_gorsel(urun),
        "kaynak_dukkan": urun.dukkan_kodu or "",
        "baslangic_fiyati": baslangic,
        "hemen_al": float(urun.hemen_al_fiyati or 0),
    }


def _sahne_kuyruguna_uygun_urun(urun_id):
    from diger_canli_sahne import odunc_mu

    urun = db.session.get(Urun, urun_id)
    if (
        urun is None
        or urun.silindi_mi
        or _otonom_urun_satildi(urun)
        or str(getattr(urun, "kaynak_tipi", "") or "") == "canli_yayin"
    ):
        return None, "Ürün katalogda yok.", 404
    kaynak = urun.dukkan_kodu or ""
    if kaynak not in DUKKANLAR:
        return None, "Kaynak dükkan bulunamadı.", 400
    if odunc_mu(urun.id):
        return None, "Bu ürün şu an Diğer canlı sahnesinde.", 409
    for kod, kaynak_oda in odalar.items():
        if kod != "diger" and kaynak_oda.get("aktif_urun_id") == urun.id:
            return None, "Bu ürün kendi dükkanının canlı sahnesinde.", 409
    return urun, "", 200


def _kurumsal_satiri_var(deger):
    metin = str(deger or "").strip()
    if not metin or "girilecek" in metin.casefold():
        return ""
    sade = metin.replace(" ", "")
    if sade.upper().startswith("TR") and set(sade[2:]) <= {"0"}:
        return ""
    return metin


def _tl_yazi(tutar):
    try:
        sayi = float(tutar or 0)
    except (TypeError, ValueError):
        sayi = 0.0
    if sayi == int(sayi):
        return str(int(sayi))
    return str(sayi)


def _diger_satis_mesaji(kayit, sepet=None, kayitlar=None, kurumsal=None):
    from diger_canli_sahne import kumbara_hesapla

    if kurumsal is None:
        try:
            kurumsal = kurumsal_bilgileri_oku() or {}
        except Exception:
            kurumsal = {}
    if not sepet:
        sepet = kumbara_hesapla(kayit.get("son_fiyat"))
        sepet["kayit_idler"] = [kayit.get("id")]
        sepet["urun_sayisi"] = 1
    idler = set(sepet.get("kayit_idler") or [])
    urunler = [satir for satir in reversed(list(kayitlar)) if satir.get("id") in idler] if (kayitlar and idler) else []
    if not urunler:
        urunler = [kayit]
    satirlar = [
        "Sayın {ad},".format(ad=(sepet.get("kazanan_adi") or kayit.get("kazanan_adi") or "kazanan")),
        "Kazandığınız ürünler:",
    ]
    for urun in urunler:
        satirlar.append(
            "• Lot #{lot} — {ad} — {tutar} TL".format(
                lot=urun.get("lot_no") if urun.get("lot_no") not in (None, "") else "-",
                ad=urun.get("urun_adi") or "Eser",
                tutar=_tl_yazi(urun.get("son_fiyat")),
            )
        )
    satirlar.extend([
        "Toplam Tutar: {0} TL".format(_tl_yazi(sepet.get("toplam_tutar"))),
        "Kargo Ücreti: {0} TL".format(_tl_yazi(sepet.get("kargo_ucreti"))),
        "{etiket}: {tutar} TL".format(
            etiket=sepet.get("kargo_destek_etiket") or "Paylaşım ve beğeni kargo desteği (kargo bedeli)",
            tutar=_tl_yazi(sepet.get("kargo_destegi")),
        ),
        "Ödenecek Net Tutar: {0} TL".format(_tl_yazi(sepet.get("net_odenecek"))),
        "Otomatik kargo desteği yoktur. Paylaşım, beğeni ve etkileşim hak edişi varsa indirim yalnız kargo ücretinden düşülür: 750 TL altı sepette %10, 750 TL ve üzerinde %20. Komisyon %15 veya %25 değilse hak olsa da destek 0 TL'dir.",
        "7 gün ücretsiz tek koli birleştirme. Kargo çıkışı öncesi adres teyidi WhatsApp ile alınır.",
        "Ödemeniz bekleniyor. Havale/EFT açıklamasına adınızı ve lot numarasını yazınız.",
    ])
    for etiket, alan in (("Banka", "bankaAdi"), ("Alıcı", "aliciAdi"), ("IBAN", "iban"), ("WhatsApp", "telefon")):
        deger = _kurumsal_satiri_var(kurumsal.get(alan))
        if deger:
            satirlar.append(f"{etiket}: {deger}")
    return "\n".join(satirlar)


def _diger_satis_paketle(kayitlar_ham):
    from diger_canli_sahne import sepet_gruplari

    try:
        kurumsal = kurumsal_bilgileri_oku() or {}
    except Exception:
        kurumsal = {}
    sepetler = sepet_gruplari(kayitlar_ham)
    harita = {}
    for sepet in sepetler:
        for kayit_id in sepet.get("kayit_idler") or []:
            harita[kayit_id] = sepet
    kayitlar = []
    for idx_k, kayit in enumerate(kayitlar_ham):
        if idx_k and idx_k % 25 == 0:
            gevent_nefes_al()
        satir = dict(kayit)
        sepet = harita.get(satir.get("id"))
        if sepet:
            satir["sepet"] = sepet
        satir["mesaj"] = _diger_satis_mesaji(satir, sepet, kayitlar_ham, kurumsal=kurumsal)
        kayitlar.append(satir)
    return kayitlar, sepetler


def _diger_taramayi_uygula(ad, secere, ai):
    from diger_canli_sahne import AD as _YEDEK_AD
    from diger_canli_sahne import kaynak_mi as _canli_kaynak_mi
    from diger_canli_sahne import taramayi_yaz as _taramayi_yaz

    _taramayi_yaz(ad, secere, ai)
    oda = odalar.get("diger")
    if oda is None:
        return None
    if ai and secere:
        oda["canli_secere"] = secere
    urun_id = oda.get("aktif_urun_id")
    if not urun_id:
        return None
    urun = db.session.get(Urun, int(urun_id))
    if not _canli_kaynak_mi(urun):
        return None
    if ai or not (urun.urun_adi or "").strip() or urun.urun_adi == _YEDEK_AD:
        urun.urun_adi = (ad or _YEDEK_AD)[:200]
        if secere:
            urun.tanitim_yazisi = secere[:1500]
        db.session.add(urun)
        db.session.commit()
    return urun


__all__ = [
    "diger_canli_kapi",
    "diger_canli_sahne",
    "dukkan_kalici_durum",
    "dukkan_otonom_mu",
    "dukkan_canli_mi",
    "turkce_tutar_coz",
    "lira_okunusu",
    "minimum_pey_tabani",
    "kademeli_min_artis",
    "_dukkan_etiketi",
    "_reji_hedef_listesi",
    "_yerel_canli_mi",
    "_gizli_pazarligi_kapat",
    "_pey_duyur",
    "_dukkan_canli_haritasi",
    "_dukkan_canli_yayinla",
    "_son_satisi_yaz",
    "_satis_kapanisini_isaretle",
    "_satis_tebrik_bitti",
    "_satis_tebrik_bitisini_bekle",
    "_otonom_disi_satisi_bosalt",
    "_gizli_taban_fiyati",
    "_gizli_esige_vardi",
    "_serbest_pey_modu",
    "_pazarlik_modu",
    "_acilis_tabani",
    "_pey_kabul_mu",
    "_pazarligi_hazirla",
    "_fiyati_acilisa_cek",
    "_urun_duz_alanlar",
    "_satis_turu",
    "_satis_kapisini_gec",
    "_satisi_tamamla",
    "_satisi_kesinlestir",
    "_satis_olay_alanlari",
    "_kumbara_capraz_kaydet",
    "_kumbara_capraz_kayitlari",
    "_diger_canli_satis_kaydet",
    "_pazarlik_erken_sat",
    "_sayac_uzatma_nesli_artir",
    "_son_onbes_saniyeyi_yenile",
    "dukkan_geri_sayim_gorevi",
    "_admin_satisi_duyur",
    "_nabiz_dokun",
    "_sessizlik_dongusu",
    "_otonom_urun_satildi",
    "_otonomu_baslat",
    "_otonomu_durdur",
    "diger_otonom_pas_gec",
    "_otonom_gozcusu",
    "dukkan_otonom_dongusu",
    "otonom_toplu_tetikle",
    "_sahneyi_bosa_al",
    "_diger_canli_sahneyi_birak",
    "sahneyi_herkese_yayinla",
    "_sahne_asamasi",
    "_sahne_durumu_paketi",
    "_sahne_anlik_yayinla",
    "_sahne_urun_bilgisi",
    "_sayaci_tetikle",
    "_kopru_kabul",
    "_aktif_yayin_dukkani",
    "_havuz_gorsel",
    "_havuz_ham_satir",
    "_aktif_on_teklif_haritasi",
    "_havuz_kaynagini_dusur",
    "_havuz_odunc_pas",
    "_sahne_kuyrugunu_yayinla",
    "_diger_katalog_sahneye_al",
    "_sahne_kuyruk_karti",
    "_sahne_kuyruguna_uygun_urun",
    "_diger_satis_mesaji",
    "_diger_satis_paketle",
    "_diger_taramayi_uygula",
]

"""Çoklu sosyal medya yayın hedefleri ve VDS kayıt havuzu.

Render sunucusu üzerinde ASLA ağır FFmpeg/video kodlama süreci başlatmaz.
Yayın hedefleri (uzun 1500 karaktere kadar Instagram RTMPS anahtarları dahil)
veritabanı/Redis üzerinde güvenle saklanır; video dağıtımı yalnızca VDS
(94.102.2.52) tarafından yapılır.
"""

import json
import os
import re
import secrets
import threading

_KOK = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_YEREL_DOSYA = os.path.join(_KOK, "instance", "sosyal_yayin_havuzu.json")
_KALICI_DOSYA = "/var/data/sosyal_yayin_havuzu.json"
_DOSYA = _KALICI_DOSYA if os.path.isdir("/var/data") else _YEREL_DOSYA
_KILIT = threading.RLock()
_YAYIN = False
_UST_SINIR = 100
_KALICI_OKU = None
_KALICI_YAZ = None

_VARSAYILAN_VDS_RTMP = "rtmp://94.102.2.52:1935/live/yayin"
_VDS_HOST = "94.102.2.52"
_VDS_SLOT_DURUMLAR = {}

# Birleşik rtmps://.../rtmp/<1500_karakter_key> dahil 2000 karaktere kadar yol kabul edilir.
_URL = re.compile(
    r"^(rtmps?)://([A-Za-z0-9._-]{1,253})(?::\d{2,5})?(/[^\s\"'\\]{0,2000})?$",
    re.IGNORECASE,
)
_EBML = b"\x1a\x45\xdf\xa3"


def _ebml_mi(paket):
    veri = bytes(paket or b"")
    return len(veri) >= 4 and veri[:4] == _EBML


def _mp4_mi(paket):
    veri = bytes(paket or b"")
    if len(veri) >= 8 and veri[4:8] == b"ftyp":
        return True
    return len(veri) >= 4 and veri[:4] == b"ftyp"


def medya_basligi_mi(paket, mime=""):
    if _ebml_mi(paket) or _mp4_mi(paket):
        return True
    tur = str(mime or "").lower()
    return ("mp4" in tur or "webm" in tur) and len(bytes(paket or b"")) >= 8


def mime_norm(mime, paket=b""):
    if "mp4" in str(mime or "").lower() or _mp4_mi(paket):
        return "video/mp4"
    if mime:
        return str(mime)
    if _ebml_mi(paket):
        return "video/webm"
    return ""


def sureci_hemen_kapat(_proc):
    """Render FFmpeg izolasyonu nedeniyle yerel süreç tutulmaz."""
    return None


def popen_sureli(*_args, **_kwargs):
    """Render üzerinde FFmpeg alt süreci açılmaz (OOM/SIGKILL izolasyonu)."""
    return None


def _proc_poll(_proc):
    return 0


def _stdin_yaz(*_args, **_kwargs):
    return False


def _flv_bayraklari(hedef):
    bayrak = ["-f", "flv", "-flvflags", "no_duration_filesize"]
    zaman = _cikis_rw_timeout(hedef)
    if zaman:
        bayrak.extend(["-rw_timeout", zaman])
    if str(hedef).lower().startswith("rtmps://"):
        bayrak.extend(["-tls_verify", "0"])
    bayrak.append(str(hedef))
    return bayrak


def _kopya_cikis_bayraklari(hedef):
    zaman = _cikis_rw_timeout(hedef) or "15000000"
    bayrak = ["-f", "flv", "-flvflags", "no_duration_filesize", "-rw_timeout", zaman]
    if str(hedef).lower().startswith("rtmps://"):
        bayrak.extend(["-tls_verify", "0"])
    bayrak.append(str(hedef))
    return bayrak


def _giris_argumanlari(mime="video/webm"):
    bicim = "mp4" if "mp4" in str(mime or "").lower() else "matroska"
    return [
        "-hide_banner",
        "-loglevel",
        "warning",
        "-fflags",
        "+genpts+nobuffer+igndts",
        "-flags",
        "low_delay",
        "-use_wallclock_as_timestamps",
        "1",
        "-probesize",
        "5000000",
        "-analyzeduration",
        "100000",
        "-f",
        bicim,
        "-i",
        "pipe:0",
    ]


def _kod_argumanlari():
    return ["-c:v", "copy", "-c:a", "copy"]


def kalici_bagla(oku, yaz):
    """Veritabanı veya Redis varsa JSON yedeğinin önüne geçer."""
    global _KALICI_OKU, _KALICI_YAZ
    _KALICI_OKU = oku
    _KALICI_YAZ = yaz
    try:
        with _KILIT:
            depo = _depo_oku()
            if depo is None or depo.get("kayitli"):
                return
            yerel = _json_oku()
            if yerel and _depo_yaz(yerel):
                print("[SOSYAL HAVUZ] json kaydi kalici depoya tasindi", flush=True)
    except Exception as hata:
        print(f"[SOSYAL HAVUZ] kalici aktarim atlandi: {hata}", flush=True)


def vds_rtmp_adresi():
    """VDS RTMP ingest adresi. Varsayılan rtmp://94.102.2.52:1935/live/yayin."""
    url = (os.environ.get("VDS_RTMP_URL") or "").strip().rstrip("/")
    if not url:
        host = (os.environ.get("VDS_HOST") or "").strip()
        port = (os.environ.get("VDS_RTMP_PORT") or "").strip()
        if host and re.fullmatch(r"\d{2,5}", port):
            url = f"rtmp://{host}:{port}/live"
    if not url or not _URL.fullmatch(url):
        url = _VARSAYILAN_VDS_RTMP
    if not _URL.fullmatch(url):
        return ""
    return url


def _cikis_rw_timeout(hedef):
    adres = str(hedef or "").strip().lower()
    if _VDS_HOST in adres:
        return "4000000"
    if adres.startswith("rtmps://"):
        return "15000000"
    return "15000000"


def yayin_kapisi(acik):
    """Render tarafında yalnızca durum bayrağını günceller; FFmpeg açmaz, VDS'yi kapatmaz."""
    global _YAYIN
    acik = bool(acik)
    with _KILIT:
        _YAYIN = acik
    if acik:
        print(
            f"[SOSYAL HAVUZ] Render VDS izole kontrol acildi (FFmpeg yalniz VDS: {vds_rtmp_adresi()})",
            flush=True,
        )
    else:
        print("[SOSYAL HAVUZ] Render kontrol kapisi pasif (VDS yayin surecleri izole)", flush=True)


def parca_yaz(paket, baslik, mime):
    """Render Worker üzerinde video byte'ı işlemez / FFmpeg açmaz."""
    if not paket:
        return {"adet": 0, "yeniden": False, "vds": bool(vds_rtmp_adresi()), "vds_izole": True}
    hedefler = vds_icin_hedefler(yalniz_dahil=True)
    return {
        "adet": len(hedefler) + (1 if vds_rtmp_adresi() else 0),
        "yeniden": False,
        "vds": bool(vds_rtmp_adresi()),
        "vds_izole": True,
    }


def api(islem, veri):
    veri = veri if isinstance(veri, dict) else {}
    if islem == "sosyal_havuz_liste":
        return {"success": True, "hesaplar": liste()}
    if islem == "sosyal_havuz_ekle":
        anahtar = veri.get("yayin_anahtari") if "yayin_anahtari" in veri else veri.get("stream_key")
        return _ekle(veri.get("ad"), veri.get("rtmp_url"), anahtar)
    if islem == "sosyal_havuz_guncelle":
        anahtar = veri.get("yayin_anahtari") if "yayin_anahtari" in veri else veri.get("stream_key")
        return _guncelle(veri.get("id"), anahtar, veri.get("rtmp_url"))
    if islem == "sosyal_havuz_anahtar_goster":
        return _anahtar_goster(veri.get("id"))
    if islem == "sosyal_havuz_sil":
        return _sil(veri.get("id"))
    if islem == "sosyal_havuz_dahil":
        return _dahil(veri.get("id"), veri.get("dahil"))
    return {"success": False, "mesaj": "Geçersiz havuz işlemi."}


def vds_durum_temizle():
    with _KILIT:
        _VDS_SLOT_DURUMLAR.clear()


def vds_durum_guncelle(durum_haritasi):
    """VDS üzerindeki halic-yayin servisinin raporladığı slot durumlarını işler."""
    if not isinstance(durum_haritasi, dict):
        return
    with _KILIT:
        for kim, bilgi in durum_haritasi.items():
            if not isinstance(bilgi, dict):
                continue
            durum = str(bilgi.get("durum") or "bekliyor").strip().lower()
            if durum not in ("pasif", "bekliyor", "yayinda", "hata"):
                durum = "bekliyor"
            _VDS_SLOT_DURUMLAR[str(kim)] = {
                "durum": durum,
                "hata": _maske(bilgi.get("hata") or "")[:240],
            }


def _anahtar_maskele(deger):
    metin = str(deger or "").strip()
    if not metin:
        return ""
    if len(metin) <= 8:
        return "****"
    return "****" + metin[-4:]


def liste():
    with _KILIT:
        yayin = _YAYIN
        hesaplar = _oku()
        vds_durumlar = dict(_VDS_SLOT_DURUMLAR)
    cikti = []
    for kayit in hesaplar:
        durum = "pasif"
        hata = ""
        if kayit.get("dahil"):
            vds_kayit = vds_durumlar.get(kayit["id"]) or vds_durumlar.get("vds")
            if vds_kayit and vds_kayit.get("durum") in ("bekliyor", "yayinda", "hata"):
                durum = vds_kayit["durum"]
                hata = vds_kayit.get("hata") or "" if durum == "hata" else ""
            elif yayin:
                durum = "bekliyor"
        ham_key = str(kayit.get("stream_key") or "").strip()
        son6 = ham_key[-6:] if len(ham_key) >= 6 else ham_key
        uzunluk = len(ham_key)
        cikti.append(
            {
                "id": kayit["id"],
                "ad": kayit["ad"],
                "rtmp_url": kayit["rtmp_url"],
                "stream_key": "",
                "stream_key_tanimli": bool(ham_key),
                "stream_key_son6": son6,
                "stream_key_uzunluk": uzunluk,
                "stream_key_ozet": f"...{son6} ({uzunluk} karakter)" if ham_key else "Anahtar tanımlı değil",
                "dahil": bool(kayit.get("dahil")),
                "durum": durum,
                "hata": hata,
                "son_hata": hata,
                "vds_izole": True,
            }
        )
    return cikti


def vds_icin_hedefler(yalniz_dahil=True):
    """VDS FFmpeg dağıtıcısı için birleşik rtmps://.../rtmp/KEY ve -tls_verify 0 hedefleri.

    Instagram dahil tüm aktif hedefler, 1500 karaktere kadar anahtarla eksiksiz döner.
    """
    with _KILIT:
        hesaplar = _oku()
    cikti = []
    for kayit in hesaplar:
        if yalniz_dahil and not kayit.get("dahil"):
            continue
        hedef = _hedef_url(kayit)
        if not hedef:
            continue
        rtmps_mi = hedef.lower().startswith("rtmps://")
        cikti.append(
            {
                "id": kayit["id"],
                "ad": kayit["ad"],
                "platform": "instagram" if _instagram_adresi(hedef) else "rtmp",
                "rtmp_url": kayit["rtmp_url"],
                "stream_key": kayit["stream_key"],
                "hedef_url": hedef,
                "dahil": bool(kayit.get("dahil")),
                "tls_verify": 0 if rtmps_mi else 1,
                "ffmpeg_cikis_bayraklari": _kopya_cikis_bayraklari(hedef),
            }
        )
    return cikti


def _url_ve_anahtar_ayikla(url, anahtar):
    """Ayrı URL + 1500 char key veya tek birleşik rtmps://.../rtmp/KEY biçimini normalize eder."""
    temiz_url = _url_temizle(url)
    temiz_anahtar = _anahtar_temizle(anahtar)
    if not temiz_url:
        return "", ""
    if temiz_anahtar:
        # Kullanıcı tam birleşik URL + key birlikte verdiyse tekrar etmesin:
        if temiz_url.rstrip("/").endswith("/" + temiz_anahtar):
            base = temiz_url.rstrip("/")[: -(len(temiz_anahtar) + 1)]
            return base or temiz_url.rstrip("/"), temiz_anahtar
        return temiz_url.rstrip("/"), temiz_anahtar
    # Anahtar boş bırakılıp doğrudan birleşik rtmps://.../rtmp/KEY yapıştırıldıysa ayıkla:
    temiz_cihaz = temiz_url.rstrip("/")
    if temiz_cihaz.count("/") >= 4:
        taban, yol_parca = temiz_cihaz.rsplit("/", 1)
        yol_anahtar = _anahtar_temizle(yol_parca)
        if taban and yol_anahtar:
            return taban, yol_anahtar
    return "", ""


def _ekle(ad, url, anahtar):
    temiz_ad = _ad_temizle(ad)
    temiz_url, temiz_anahtar = _url_ve_anahtar_ayikla(url, anahtar)
    if not temiz_ad:
        return {"success": False, "mesaj": "Hesap adı gerekli."}
    if not temiz_url:
        return {"success": False, "mesaj": "Geçerli bir RTMP/RTMPS sunucu URL'si girin."}
    if not temiz_anahtar:
        return {"success": False, "mesaj": "Yayın anahtarı geçersiz (4–1500 karakter)."}
    with _KILIT:
        hesaplar = _oku()
        if len(hesaplar) >= _UST_SINIR:
            return {"success": False, "mesaj": "Havuz üst sınıra ulaştı."}
        hesaplar.append(
            {
                "id": _yeni_id(hesaplar),
                "ad": temiz_ad,
                "rtmp_url": temiz_url,
                "stream_key": temiz_anahtar,
                "dahil": False,
            }
        )
        _yaz(hesaplar)
    return {"success": True, "mesaj": "Hesap listeye eklendi.", "hesaplar": liste()}


def hesabi_ac(ad, url, anahtar):
    """Aynı ad ve adresi yeniden eklemeden havuza dahil eder."""
    temiz_ad = _ad_temizle(ad)
    temiz_url, temiz_anahtar = _url_ve_anahtar_ayikla(url, anahtar)
    if not temiz_ad or not temiz_url or not temiz_anahtar:
        return {"success": False, "mesaj": "RTMP adresi veya yayın anahtarı geçersiz."}
    with _KILIT:
        hesaplar = _oku()
        bulunan = None
        for kayit in hesaplar:
            if kayit["ad"] == temiz_ad and kayit["rtmp_url"].rstrip("/") == temiz_url.rstrip("/"):
                kayit["stream_key"] = temiz_anahtar
                kayit["dahil"] = True
                bulunan = kayit
                break
        if bulunan is None:
            if len(hesaplar) >= _UST_SINIR:
                return {"success": False, "mesaj": "Havuz üst sınıra ulaştı."}
            bulunan = {
                "id": _yeni_id(hesaplar),
                "ad": temiz_ad,
                "rtmp_url": temiz_url,
                "stream_key": temiz_anahtar,
                "dahil": True,
            }
            hesaplar.append(bulunan)
        _yaz(hesaplar)
    return {"success": True, "mesaj": "Hesap VDS yayınına dahil edildi.", "hesaplar": liste()}


def hesabi_dahil_ad(ad, dahil):
    temiz_ad = _ad_temizle(ad)
    if not temiz_ad:
        return {"success": False, "mesaj": "Hesap adı gerekli."}
    secili = bool(dahil)
    with _KILIT:
        hesaplar = _oku()
        bulunan = None
        for kayit in hesaplar:
            if kayit["ad"] != temiz_ad:
                continue
            kayit["dahil"] = secili
            bulunan = kayit
        if bulunan is None:
            return {"success": True, "mesaj": "RTMP kaydı yok."}
        _yaz(hesaplar)
    return {"success": True, "mesaj": "Yayın seçimi kaydedildi.", "hesaplar": liste()}


def _anahtar_goster(kim):
    kim = _kimlik(kim)
    if not kim:
        return {"success": False, "mesaj": "Hesap bulunamadı."}
    with _KILIT:
        hesaplar = _oku()
        for kayit in hesaplar:
            if kayit["id"] == kim:
                anahtar = str(kayit.get("stream_key") or "").strip()
                return {
                    "success": True,
                    "id": kim,
                    "rtmp_url": kayit.get("rtmp_url") or "",
                    "stream_key": anahtar,
                    "stream_key_uzunluk": len(anahtar),
                    "stream_key_son6": anahtar[-6:] if len(anahtar) >= 6 else anahtar,
                }
    return {"success": False, "mesaj": "Hesap bulunamadı."}


def _guncelle(kim, anahtar=None, rtmp_url=None):
    kim = _kimlik(kim)
    if not kim:
        return {"success": False, "mesaj": "Hesap bulunamadı."}
    ham_anahtar = str(anahtar or "").strip()
    ham_url = str(rtmp_url or "").strip()
    maskeli_mi = ham_anahtar.startswith("****") or ham_anahtar.startswith("••")
    if maskeli_mi:
        ham_anahtar = ""
    with _KILIT:
        hesaplar = _oku()
        bulunan = None
        for kayit in hesaplar:
            if kayit["id"] == kim:
                bulunan = kayit
                break
        if bulunan is None:
            return {"success": False, "mesaj": "Hesap bulunamadı."}

        yeni_url = bulunan["rtmp_url"]
        yeni_anahtar = bulunan["stream_key"]

        if ham_url:
            if ham_anahtar:
                ayik_url, ayik_key = _url_ve_anahtar_ayikla(ham_url, ham_anahtar)
                if not ayik_url:
                    return {"success": False, "mesaj": "Geçerli bir RTMP/RTMPS sunucu URL'si girin."}
                if not ayik_key:
                    return {"success": False, "mesaj": "Yayın anahtarı geçersiz (4–1500 karakter)."}
                yeni_url, yeni_anahtar = ayik_url, ayik_key
            else:
                temiz_u = _url_temizle(ham_url)
                if not temiz_u:
                    return {"success": False, "mesaj": "Geçerli bir RTMP/RTMPS sunucu URL'si girin."}
                yeni_url = temiz_u.rstrip("/")
        elif ham_anahtar:
            temiz_k = _anahtar_temizle(ham_anahtar)
            if not temiz_k:
                return {"success": False, "mesaj": "Yayın anahtarı geçersiz (4–1500 karakter)."}
            yeni_anahtar = temiz_k
        else:
            return {
                "success": True,
                "mesaj": f"Mevcut yayın anahtarı korundu (...{yeni_anahtar[-6:]} · {len(yeni_anahtar)} karakter).",
                "hesaplar": liste(),
            }

        bulunan["rtmp_url"] = yeni_url
        bulunan["stream_key"] = yeni_anahtar
        _yaz(hesaplar)
    son6 = yeni_anahtar[-6:] if len(yeni_anahtar) >= 6 else yeni_anahtar
    return {
        "success": True,
        "mesaj": f"Yayın bilgileri kaydedildi (...{son6} · {len(yeni_anahtar)} karakter).",
        "hesaplar": liste(),
    }


def _sil(kim):
    kim = _kimlik(kim)
    if not kim:
        return {"success": False, "mesaj": "Hesap bulunamadı."}
    with _KILIT:
        hesaplar = _oku()
        kalan = [kayit for kayit in hesaplar if kayit["id"] != kim]
        if len(kalan) == len(hesaplar):
            return {"success": False, "mesaj": "Hesap bulunamadı."}
        _VDS_SLOT_DURUMLAR.pop(kim, None)
        _yaz(kalan)
    return {"success": True, "mesaj": "Hesap silindi.", "hesaplar": liste()}


def _dahil(kim, ham):
    kim = _kimlik(kim)
    if not kim:
        return {"success": False, "mesaj": "Hesap bulunamadı."}
    secili = _bool(ham)
    with _KILIT:
        hesaplar = _oku()
        bulunan = None
        for kayit in hesaplar:
            if kayit["id"] == kim:
                kayit["dahil"] = secili
                bulunan = kayit
                break
        if bulunan is None:
            return {"success": False, "mesaj": "Hesap bulunamadı."}
        if not secili:
            _VDS_SLOT_DURUMLAR.pop(kim, None)
        _yaz(hesaplar)
    return {"success": True, "mesaj": "Yayın seçimi kaydedildi.", "hesaplar": liste()}


def _oku():
    depo = _depo_oku()
    if depo is not None and depo.get("kayitli"):
        return depo["hesaplar"]
    return _json_oku()


def _yaz(hesaplar):
    oldu = _depo_yaz(hesaplar)
    try:
        _json_yaz(hesaplar)
    except Exception as hata:
        print(f"[SOSYAL HAVUZ] json yedek yazilamadi: {hata}", flush=True)
    if not oldu:
        print("[KALICILIK] sosyal_yayin_havuzu tabloya yazilamadi", flush=True)
    return oldu


def _depo_oku():
    if not callable(_KALICI_OKU):
        return None
    try:
        gelen = _KALICI_OKU()
    except Exception as hata:
        print(f"[SOSYAL HAVUZ] depo okunamadi: {hata}", flush=True)
        return None
    if gelen is None:
        return None
    if isinstance(gelen, dict):
        kayitli = bool(gelen.get("kayitli"))
        satirlar = gelen.get("hesaplar")
    elif isinstance(gelen, list):
        kayitli = True
        satirlar = gelen
    else:
        return None
    if not isinstance(satirlar, list):
        return {"kayitli": kayitli, "hesaplar": []}
    return {"kayitli": kayitli, "hesaplar": _liste_temizle(satirlar)}


def _depo_yaz(hesaplar):
    if not callable(_KALICI_YAZ):
        return False
    try:
        return bool(_KALICI_YAZ(hesaplar))
    except Exception as hata:
        print(f"[SOSYAL HAVUZ] depo yazilamadi: {hata}", flush=True)
        return False


def _dosya_yollari():
    yollar = []
    if os.path.isdir("/var/data"):
        yollar.append(_KALICI_DOSYA)
    if _YEREL_DOSYA not in yollar:
        yollar.append(_YEREL_DOSYA)
    return yollar


def _json_oku():
    for yol in _dosya_yollari():
        try:
            with open(yol, "r", encoding="utf-8") as dosya:
                ham = json.load(dosya)
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            print(f"[SOSYAL HAVUZ] kayit okunamadi: {yol}", flush=True)
            continue
        satirlar = ham.get("hesaplar") if isinstance(ham, dict) else None
        if isinstance(satirlar, list):
            return _liste_temizle(satirlar)
    return []


def _tek_dosyaya_yaz(yol, hesaplar):
    klasor = os.path.dirname(yol)
    os.makedirs(klasor, exist_ok=True)
    gecici = yol + ".tmp"
    with open(gecici, "w", encoding="utf-8") as dosya:
        json.dump({"hesaplar": hesaplar}, dosya, ensure_ascii=False, indent=2)
        dosya.flush()
        os.fsync(dosya.fileno())
    os.replace(gecici, yol)


def _json_yaz(hesaplar):
    son_hata = None
    for yol in _dosya_yollari():
        try:
            _tek_dosyaya_yaz(yol, hesaplar)
        except OSError as hata:
            son_hata = hata
    if son_hata is not None:
        raise son_hata


def _liste_temizle(satirlar):
    cikti = []
    for ham_kayit in satirlar:
        kayit = _kayit_temizle(ham_kayit)
        if kayit:
            cikti.append(kayit)
    return cikti


def _kayit_temizle(ham):
    if not isinstance(ham, dict):
        return None
    kim = _kimlik(ham.get("id"))
    ad = _ad_temizle(ham.get("ad"))
    url, anahtar = _url_ve_anahtar_ayikla(ham.get("rtmp_url"), ham.get("stream_key"))
    if not kim or not ad or not url or not anahtar:
        return None
    return {
        "id": kim,
        "ad": ad,
        "rtmp_url": url,
        "stream_key": anahtar,
        "dahil": bool(ham.get("dahil")),
    }


def _instagram_adresi(url):
    adres = str(url or "").lower()
    return "fbcdn.net" in adres or "instagram.com" in adres


def _hedef_url(hesap):
    url = str((hesap or {}).get("rtmp_url") or "").rstrip("/")
    anahtar = str((hesap or {}).get("stream_key") or "").strip()
    if not url or not anahtar:
        return ""
    if url.endswith("/" + anahtar):
        return url
    return url + "/" + anahtar


def _ad_temizle(deger):
    ad = re.sub(r"\s+", " ", str(deger or "")).strip()
    ad = re.sub(r"[\x00-\x1f]", "", ad)
    return ad[:80]


def _url_temizle(deger):
    adres = str(deger or "").strip()
    if not _URL.fullmatch(adres):
        return ""
    return adres


def _anahtar_temizle(deger):
    anahtar = str(deger or "").strip()
    if len(anahtar) < 4 or len(anahtar) > 1500:
        return ""
    if re.search(r"[\s\"'\\]", anahtar) or ".." in anahtar:
        return ""
    return anahtar


def _kimlik(deger):
    kim = str(deger or "").strip().lower()
    if re.fullmatch(r"sy[a-f0-9]{16}", kim):
        return kim
    return ""


def _yeni_id(hesaplar):
    var_olan = {kayit["id"] for kayit in hesaplar}
    for _ in range(8):
        kim = "sy" + secrets.token_hex(8)
        if kim not in var_olan:
            return kim
    return "sy" + secrets.token_hex(8)


def _bool(deger):
    if isinstance(deger, bool):
        return deger
    return str(deger or "").strip().lower() in ("1", "true", "evet", "on", "dahil")


def _maske(metin):
    satir = str(metin or "").replace("\n", " ").strip()
    satir = re.sub(r"(rtmps?://)\S+", r"\1***", satir, flags=re.IGNORECASE)
    return satir

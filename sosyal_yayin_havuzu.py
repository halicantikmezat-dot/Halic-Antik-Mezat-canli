"""Çoklu sosyal medya RTMP havuzu.

Tek hedef kendi FFmpeg sürecine yazılır. İki ve daha fazla hedef tek
H.264/AAC kodundan kopyalanır. Bir hedefin kopması diğerlerini durdurmaz.
Kalıcı kayıt veritabanı ve Redis'tedir. JSON yalnız depo yoksa kullanılır.
"""

import json
import os
import queue
import re
import secrets
import shutil
import subprocess
import threading
import time

_DOSYA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "instance", "sosyal_yayin_havuzu.json")
_KILIT = threading.RLock()
_YAYIN = False
_SLOTLAR = {}
_FFMPEG = ""
_BASLIK = b""
_MIME = ""
_UST_SINIR = 100
_KALICI_OKU = None
_KALICI_YAZ = None
_ORTAK = None
_ORTAK_KILIT = threading.Lock()
_VARSAYILAN_VDS_RTMP = "rtmp://94.102.2.52:1935/live/yayin"
_VDS_HOST = "94.102.2.52"
_VDS_SOCKET_SANIYE = 4
_VDS_RW_TIMEOUT = "4000000"


def _yerel(modul, ad):
    """Gevent yamasından önceki sınıf. FFmpeg işi yeşil hattı bekletmez."""
    try:
        from gevent.monkey import get_original

        orijinal = get_original(modul, ad)
        if orijinal is not None:
            return orijinal
    except Exception:
        pass
    return getattr(__import__(modul), ad)


def _yerel_kilit():
    return _yerel("threading", "Lock")()


def _yerel_olay():
    return _yerel("threading", "Event")()


def _isci_baslat(target, args=(), name="ffmpeg-isci"):
    """Gerçek işletim sistemi ipliği. daemon=True. Hub bu işte durmaz."""
    Thread = _yerel("threading", "Thread")
    isci = Thread(target=target, args=tuple(args), name=name, daemon=True)
    isci.start()
    return isci


class _Boru:
    """Yeşil hat ile gerçek iplik arasında gevent kilidi kullanmaz."""

    def __init__(self, maxsize):
        self._max = int(maxsize)
        self._dq = __import__("collections").deque()
        self._kilit = _yerel_kilit()

    def put_nowait(self, oge):
        with self._kilit:
            if len(self._dq) >= self._max:
                raise queue.Full
            self._dq.append(oge)

    def get(self, timeout=0.5):
        bitis = time.monotonic() + float(timeout)
        while True:
            with self._kilit:
                if self._dq:
                    return self._dq.popleft()
            kalan = bitis - time.monotonic()
            if kalan <= 0:
                raise queue.Empty
            time.sleep(min(0.05, kalan))


def _yesil_hatta_mi():
    try:
        import gevent

        return type(gevent.getcurrent()).__name__ == "Greenlet"
    except Exception:
        return False

_URL = re.compile(
    r"^(rtmps?)://([A-Za-z0-9._-]{1,253})(?::\d{2,5})?(/[^\s\"'\\]{0,420})?$",
    re.IGNORECASE,
)
_EBML = b"\x1a\x45\xdf\xa3"


def _ebml_mi(paket):
    """MediaRecorder WebM başlığı EBML imzasıyla başlar."""
    veri = bytes(paket or b"")
    return len(veri) >= 4 and veri[:4] == _EBML


def _mp4_mi(paket):
    """Safari MediaRecorder parçası ftyp kutusuyla başlar."""
    veri = bytes(paket or b"")
    if len(veri) >= 8 and veri[4:8] == b"ftyp":
        return True
    return len(veri) >= 4 and veri[:4] == b"ftyp"


def medya_basligi_mi(paket, mime=""):
    """WebM ve MP4 başlığını kabul eder. Diğer parçalar beklemeye alınır."""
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


def _giris_bicimi(mime):
    """Parçalı WebM matroska, iOS parçası mp4 demuxer ile okunur."""
    if "mp4" in str(mime or "").lower():
        return "mp4"
    return "matroska"


def _giris_argumanlari(mime):
    """Varsayılan 5 sn analyzeduration, canlı WebM'i probe sonunda düşürür.

    Sıfır değer FFmpeg'te 'ayarsız' sayılır ve yine 5 saniyeye döner.
    """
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
        _giris_bicimi(mime),
        "-i",
        "pipe:0",
    ]


def _qr_yolu():
    kok = os.path.dirname(os.path.abspath(__file__))
    adaylar = (
        os.path.join(kok, "static", "img", "qr_halicantik.png"),
        os.path.join(kok, "static", "img", "qr_halicantik.jpg"),
        os.path.join(kok, "static", "qr_halicantik.png"),
    )
    for yol in adaylar:
        try:
            if not os.path.isfile(yol) or os.path.getsize(yol) < 32:
                continue
            with open(yol, "rb") as dosya:
                imza = dosya.read(8)
        except OSError:
            continue
        if imza.startswith(b"\x89PNG") or imza.startswith(b"\xff\xd8"):
            return yol
    return ""


def _yazi_fontu():
    adaylar = []
    if os.name == "nt":
        windir = os.environ.get("WINDIR") or r"C:\Windows"
        adaylar.append(os.path.join(windir, "Fonts", "arial.ttf"))
        adaylar.append(os.path.join(windir, "Fonts", "segoeui.ttf"))
    adaylar.extend(
        (
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/TTF/DejaVuSans.ttf",
            "/usr/share/fonts/dejavu/DejaVuSans.ttf",
        )
    )
    for yol in adaylar:
        if os.path.isfile(yol):
            return yol
    return ""


def _video_katmani():
    """QR varsa sağ alta basar. Yoksa font varsa site adresini yazar.

    Görsel ve font yoksa yalnız ölçek kalır; yayın düşmez.
    """
    try:
        qr = _qr_yolu()
        if qr:
            filtre = (
                "[0:v]scale=1280:-2[taban];"
                "[1:v]scale=140:-1[qr];"
                "[taban][qr]overlay=W-w-16:H-h-16[v]"
            )
            return (
                ["-i", qr],
                ["-filter_complex", filtre, "-map", "[v]", "-map", "0:a:0?"],
            )
        font = _yazi_fontu()
        if font:
            guvenli = font.replace("\\", "/").replace(":", "\\:")
            vf = (
                "scale=1280:-2,drawtext="
                "fontfile='%s':text='hamidocanli.com':"
                "x=w-tw-16:y=h-th-16:fontsize=18:"
                "fontcolor=white@0.85:box=1:boxcolor=black@0.45:boxborderw=6"
            ) % guvenli
            return ([], ["-map", "0:v:0", "-map", "0:a:0?", "-vf", vf])
    except Exception as hata:
        print(f"[SOSYAL HAVUZ] katman atlandi: {hata}", flush=True)
    return ([], ["-map", "0:v:0", "-map", "0:a:0?", "-vf", "scale=1280:-2"])


def _kod_argumanlari():
    ek_girdi, video = _video_katmani()
    return [
        *ek_girdi,
        *video,
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-tune",
        "zerolatency",
        "-pix_fmt",
        "yuv420p",
        "-r",
        "25",
        "-g",
        "50",
        "-keyint_min",
        "50",
        "-b:v",
        "2200k",
        "-maxrate",
        "2200k",
        "-bufsize",
        "4400k",
        "-c:a",
        "aac",
        "-ar",
        "44100",
        "-ac",
        "2",
        "-b:a",
        "128k",
        "-max_interleave_delta",
        "0",
        "-max_muxing_queue_size",
        "1024",
    ]


def _flv_bayraklari(hedef):
    bayrak = ["-f", "flv", "-flvflags", "no_duration_filesize"]
    zaman = _cikis_rw_timeout(hedef)
    if zaman:
        bayrak.extend(["-rw_timeout", zaman])
    if str(hedef).startswith("rtmps://"):
        bayrak.extend(["-tls_verify", "0"])
    bayrak.append(str(hedef))
    return bayrak


def _kopya_cikis_bayraklari(hedef):
    """Her hedefin kendi RTMP zaman aşımı. Ortak kodlayıcıyı düşürmez."""
    zaman = _cikis_rw_timeout(hedef) or "15000000"
    bayrak = ["-f", "flv", "-flvflags", "no_duration_filesize", "-rw_timeout", zaman]
    if str(hedef).startswith("rtmps://"):
        bayrak.extend(["-tls_verify", "0"])
    bayrak.append(str(hedef))
    return bayrak


def _parca_uyarisi_mi(metin):
    """MediaRecorder dilimleri ffmpeg'in beklediği tam dosya değildir. Boruyu tıkayan spam sayılmaz."""
    satir = str(metin or "").lower()
    return (
        "invalid data found when processing input" in satir
        or "error while decoding" in satir
    )


def _onemli_satir(metin):
    if _parca_uyarisi_mi(metin):
        return False
    satir = str(metin or "").lower()
    return any(
        iz in satir
        for iz in (
            "error",
            "invalid",
            "failed",
            "timed out",
            "timeout",
            "cannot",
            "refused",
            "broken pipe",
            "no such",
            "denied",
            "unreachable",
            "could not",
            "conversion failed",
        )
    )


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
    """VDS köprü adresi. Ortam boşsa sabit yayın adresine basılır.

    VDS_RTMP_URL veya VDS_HOST tanımlıysa o adres kullanılır.
    İkisi de yoksa rtmp://94.102.2.52:1935/live/yayin her yayında açıktır.
    """
    url = (os.environ.get("VDS_RTMP_URL") or "").strip().rstrip("/")
    if not url:
        host = (os.environ.get("VDS_HOST") or "").strip()
        port = (os.environ.get("VDS_RTMP_PORT") or "").strip()
        if host and re.fullmatch(r"\d{2,5}", port):
            url = "rtmp://%s:%s/live" % (host, port)
    if not url or not _URL.fullmatch(url):
        url = _VARSAYILAN_VDS_RTMP
    if not _URL.fullmatch(url):
        return ""
    return url


def _vds_hedefi_mi(url):
    """Render'ın VDS köprüsüne giden RTMP adresi. Yalnız bu hedefe kısa soket süresi uygulanır."""
    eslesen = _URL.fullmatch(str(url or "").strip())
    if not eslesen:
        return False
    host = (eslesen.group(2) or "").lower()
    if host == _VDS_HOST:
        return True
    kendi = _URL.fullmatch(vds_rtmp_adresi() or "")
    if not kendi:
        return False
    return host == (kendi.group(2) or "").lower()


def _cikis_rw_timeout(hedef):
    """VDS soketi en fazla 4 saniye. Diğer RTMPS hedefler eski 15 saniye sınırında kalır."""
    if _vds_hedefi_mi(hedef):
        return _VDS_RW_TIMEOUT
    if str(hedef).startswith("rtmps://"):
        return "15000000"
    return ""


def _yayin_hedefleri():
    """VDS köprüsü ve panelde dahil işaretli her RTMP hedefini birlikte döndürür."""
    hedefler = []
    vds = vds_rtmp_adresi()
    if vds:
        hedefler.append({"id": "vds", "hedef": vds})
    for kayit in _oku():
        if not kayit.get("dahil"):
            continue
        if _instagram_adresi(kayit.get("rtmp_url")):
            continue
        hedef = _hedef_url(kayit)
        if hedef:
            hedefler.append({"id": kayit["id"], "hedef": hedef})
    return hedefler, bool(vds)


def yayin_kapisi(acik):
    """Diğer yayını açılınca havuzu beklemeye alır, kapanınca süreçleri sonlandırır."""
    global _YAYIN, _BASLIK, _MIME
    acik = bool(acik)
    _ortak_kapat()
    with _KILIT:
        _YAYIN = acik
        if not acik:
            slotlar = list(_SLOTLAR.values())
            _SLOTLAR.clear()
        else:
            slotlar = []
    if not acik:
        _baslik_sil()
    for slot in slotlar:
        _slot_sonlandir(slot)
    if acik:
        print(
            "[SOSYAL HAVUZ] yayin kapisi acildi, VDS hedefi hazir: %s" % vds_rtmp_adresi(),
            flush=True,
        )
    else:
        print("[SOSYAL HAVUZ] yayin kapisi kapandi, ffmpeg surecleri sonlandirildi", flush=True)


def parca_yaz(paket, baslik, mime):
    """Aynı parçayı VDS köprüsüne ve dahil RTMP hedeflerine birlikte basar.

    İki veya daha fazla adres tek kodlayıcıdan mpegts kopyasıyla gider.
    VDS yoksa yalnız paneldeki aktif liste kullanılır.
    """
    global _BASLIK, _MIME
    if not paket:
        return {"adet": 0, "yeniden": False}
    with _KILIT:
        if not _YAYIN:
            return {"adet": 0, "yeniden": False}
        if baslik:
            if not medya_basligi_mi(paket, mime):
                return {"adet": 0, "yeniden": True}
            _baslik_yaz(paket, mime_norm(mime, paket))
        hedefler, vds_var = _yayin_hedefleri()
    if not hedefler:
        _ortak_kapat()
        return {"adet": 0, "yeniden": False, "vds": False}
    if len(hedefler) >= 2:
        sonuc = _ortak_dagit(hedefler, paket, baslik, mime)
        sonuc["vds"] = vds_var
        return sonuc
    _ortak_kapat()
    _ortak_bayrak([], False)
    satir = hedefler[0]
    hedef = satir["hedef"]
    slot = _slot_hazirla(satir["id"], hedef)
    with slot["kilit"]:
        slot["ortak"] = False
        if slot["durum"] == "hata" and not baslik:
            return {"adet": 0, "yeniden": False, "vds": vds_var}
        if slot["hedef"] != hedef:
            slot["hedef"] = hedef
            slot["nesil"] = slot.get("nesil", 0) + 1
            _proc_birak(slot)
            slot["durum"] = "bekliyor"
            slot["hata"] = ""
    try:
        slot["kuyruk"].put_nowait((bytes(paket), bool(baslik), str(mime or "")))
    except queue.Full:
        with slot["kilit"]:
            slot["durum"] = "hata"
            slot["hata"] = "Hedef yanıt vermedi"
            _proc_birak(slot)
        return {"adet": 0, "yeniden": False, "vds": vds_var}
    return {"adet": 1, "yeniden": False, "vds": vds_var}


def api(islem, veri):
    veri = veri if isinstance(veri, dict) else {}
    if islem == "sosyal_havuz_liste":
        return {"success": True, "hesaplar": liste()}
    if islem == "sosyal_havuz_ekle":
        return _ekle(veri.get("ad"), veri.get("rtmp_url"), veri.get("stream_key"))
    if islem == "sosyal_havuz_guncelle":
        return _guncelle(veri.get("id"), veri.get("stream_key"))
    if islem == "sosyal_havuz_sil":
        return _sil(veri.get("id"))
    if islem == "sosyal_havuz_dahil":
        return _dahil(veri.get("id"), veri.get("dahil"))
    return {"success": False, "mesaj": "Geçersiz havuz işlemi."}


def liste():
    with _KILIT:
        yayin = _YAYIN
        hesaplar = _oku()
        slotlar = {
            kim: {"durum": slot.get("durum") or "bekliyor", "hata": slot.get("hata") or ""}
            for kim, slot in _SLOTLAR.items()
        }
    cikti = []
    for kayit in hesaplar:
        durum = "pasif"
        hata = ""
        vds_yansisi = yayin and _instagram_adresi(kayit.get("rtmp_url"))
        if vds_yansisi:
            slot = slotlar.get("vds")
            if slot is None or slot["durum"] == "pasif":
                durum = "bekliyor"
            else:
                durum = slot["durum"] if slot["durum"] in ("bekliyor", "yayinda", "hata") else "bekliyor"
                hata = slot["hata"] if durum == "hata" else ""
        elif kayit.get("dahil") and yayin:
            slot = slotlar.get(kayit["id"])
            if slot is None or slot["durum"] == "pasif":
                durum = "bekliyor"
            else:
                durum = slot["durum"] if slot["durum"] in ("bekliyor", "yayinda", "hata") else "bekliyor"
                hata = slot["hata"] if durum == "hata" else ""
        cikti.append(
            {
                "id": kayit["id"],
                "ad": kayit["ad"],
                "rtmp_url": kayit["rtmp_url"],
                "stream_key": kayit["stream_key"],
                "dahil": bool(kayit.get("dahil")),
                "durum": durum,
                "hata": hata,
                "son_hata": hata,
            }
        )
    return cikti


def _ekle(ad, url, anahtar):
    temiz_ad = _ad_temizle(ad)
    temiz_url = _url_temizle(url)
    temiz_anahtar = _anahtar_temizle(anahtar)
    if not temiz_ad:
        return {"success": False, "mesaj": "Hesap adı gerekli."}
    if not temiz_url:
        return {"success": False, "mesaj": "Geçerli bir RTMP sunucu URL'si girin."}
    if not temiz_anahtar:
        return {"success": False, "mesaj": "Yayın anahtarı geçersiz."}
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
    temiz_url = _url_temizle(url)
    temiz_anahtar = _anahtar_temizle(anahtar)
    if not temiz_ad or not temiz_url or not temiz_anahtar:
        return {"success": False, "mesaj": "RTMP adresi veya yayın anahtarı geçersiz."}
    with _KILIT:
        hesaplar = _oku()
        bulunan = None
        for kayit in hesaplar:
            if kayit["ad"] == temiz_ad and kayit["rtmp_url"] == temiz_url:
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
        kim = bulunan["id"]
        hedef = _hedef_url(bulunan)
    if _YAYIN and hedef:
        _isci_baslat(lambda: _slot_hazirla(kim, hedef), name="ffmpeg-hazirla")
    return {"success": True, "mesaj": "Hesap yayına dahil edildi.", "hesaplar": liste()}


def hesabi_dahil_ad(ad, dahil):
    """Kayıtlı hesabın yayın seçimini ada göre açar veya kapatır."""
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
        slot = _SLOTLAR.get(bulunan["id"])
        if not secili and slot is not None:
            _SLOTLAR.pop(bulunan["id"], None)
        hedef = _hedef_url(bulunan)
        kim = bulunan["id"]
    if not secili and slot is not None:
        _isci_baslat(lambda: _slot_sonlandir(slot), name="ffmpeg-kapat")
    elif secili and _YAYIN and hedef:
        _isci_baslat(lambda: _slot_hazirla(kim, hedef), name="ffmpeg-hazirla")
    return {"success": True, "mesaj": "Yayın seçimi kaydedildi.", "hesaplar": liste()}


def _guncelle(kim, anahtar):
    kim = _kimlik(kim)
    temiz = _anahtar_temizle(anahtar)
    if not kim:
        return {"success": False, "mesaj": "Hesap bulunamadı."}
    if not temiz:
        return {"success": False, "mesaj": "Yayın anahtarı geçersiz."}
    with _KILIT:
        hesaplar = _oku()
        bulunan = None
        for kayit in hesaplar:
            if kayit["id"] == kim:
                kayit["stream_key"] = temiz
                bulunan = kayit
                break
        if bulunan is None:
            return {"success": False, "mesaj": "Hesap bulunamadı."}
        _yaz(hesaplar)
        slot = _SLOTLAR.get(kim)
        hedef = _hedef_url(bulunan)
        yayinda = bool(_YAYIN and bulunan.get("dahil"))
    if slot is not None:
        def _slotu_yenile():
            with slot["kilit"]:
                slot["hedef"] = hedef
                slot["nesil"] = slot.get("nesil", 0) + 1
                slot["durum"] = "bekliyor" if yayinda else "pasif"
                slot["hata"] = ""
                _proc_birak(slot)

        _isci_baslat(_slotu_yenile, name="ffmpeg-guncelle")
    return {"success": True, "mesaj": "Yayın anahtarı güncellendi.", "hesaplar": liste()}


def _sil(kim):
    kim = _kimlik(kim)
    if not kim:
        return {"success": False, "mesaj": "Hesap bulunamadı."}
    with _KILIT:
        hesaplar = _oku()
        kalan = [kayit for kayit in hesaplar if kayit["id"] != kim]
        if len(kalan) == len(hesaplar):
            return {"success": False, "mesaj": "Hesap bulunamadı."}
        _yaz(kalan)
        slot = _SLOTLAR.pop(kim, None)
    if slot is not None:
        _isci_baslat(lambda: _slot_sonlandir(slot), name="ffmpeg-kapat")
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
        _yaz(hesaplar)
        slot = _SLOTLAR.get(kim)
        if not secili and slot is not None:
            _SLOTLAR.pop(kim, None)
        kimlik = bulunan["id"]
        hedef = _hedef_url(bulunan)
    if not secili and slot is not None:
        _isci_baslat(lambda: _slot_sonlandir(slot), name="ffmpeg-kapat")
    elif secili and _YAYIN:
        _isci_baslat(lambda: _slot_hazirla(kimlik, hedef), name="ffmpeg-hazirla")
    return {"success": True, "mesaj": "Yayın seçimi kaydedildi.", "hesaplar": liste()}


def _slot_hazirla(kim, hedef):
    with _KILIT:
        slot = _SLOTLAR.get(kim)
        if slot is None:
            slot = {
                "id": kim,
                "hedef": hedef,
                "kilit": _yerel_kilit(),
                "kuyruk": _Boru(8),
                "proc": None,
                "durum": "bekliyor",
                "hata": "",
                "nesil": 0,
                "dur": _yerel_olay(),
                "son_satir": "",
                "ortak": False,
            }
            _SLOTLAR[kim] = slot
            _isci_baslat(_isci, (slot,), "ffmpeg-slot")
            return slot
    with slot["kilit"]:
        if slot["hedef"] != hedef:
            slot["hedef"] = hedef
            slot["nesil"] = slot.get("nesil", 0) + 1
            _proc_birak(slot)
            slot["durum"] = "bekliyor"
            slot["hata"] = ""
    return slot


def _slot_sonlandir(slot):
    if slot is None:
        return
    slot["dur"].set()
    try:
        slot["kuyruk"].put_nowait(None)
    except queue.Full:
        pass
    with slot["kilit"]:
        proc = slot.get("proc")
        slot["proc"] = None
        slot["durum"] = "pasif"
    if proc is not None:
        _proc_kapat(proc)


def _isci(slot):
    while not slot["dur"].is_set():
        try:
            paket = slot["kuyruk"].get(timeout=0.5)
        except queue.Empty:
            try:
                _proc_dustu_mu(slot)
            except Exception as hata:
                print(f"[SOSYAL HAVUZ] ffmpeg isci: {hata}", flush=True)
                try:
                    _hata_isaretle(slot, "Yayın koptu")
                except Exception:
                    pass
                slot["dur"].wait(0.5)
            continue
        except Exception as hata:
            print(f"[SOSYAL HAVUZ] ffmpeg isci: {hata}", flush=True)
            try:
                _hata_isaretle(slot, "Yayın koptu")
            except Exception:
                pass
            slot["dur"].wait(0.5)
            continue
        if paket is None or slot["dur"].is_set():
            break
        govde, baslik, mime = paket
        try:
            _slot_yaz(slot, govde, baslik, mime)
        except Exception as hata:
            print(f"[SOSYAL HAVUZ] ffmpeg isci: {hata}", flush=True)
            _hata_isaretle(slot, "Yayın koptu")


def _slot_yaz(slot, paket, baslik, mime):
    if slot.get("ortak"):
        return
    if baslik and not medya_basligi_mi(paket, mime):
        with slot["kilit"]:
            if slot.get("proc") is None:
                slot["durum"] = "bekliyor"
                slot["hata"] = ""
        return
    nesil = 0
    kapanan = None
    dustu = False
    on_ek = b""
    stdin = None
    proc = None
    acilacak = False
    hedef = ""
    with slot["kilit"]:
        if slot.get("ortak") or slot["dur"].is_set():
            return
        nesil = slot.get("nesil", 0)
        proc = slot.get("proc")
        hedef = slot.get("hedef") or ""
    oldu = _proc_poll(proc) if proc is not None else None
    with slot["kilit"]:
        if slot.get("ortak") or slot["dur"].is_set():
            return
        if slot.get("proc") is not proc or slot.get("nesil", 0) != nesil:
            return
        if proc is not None and oldu is not None:
            slot["proc"] = None
            kapanan = proc
            proc = None
            if not baslik:
                _hata_kilit_icinde(slot, slot.get("son_hata") or slot.get("son_satir") or "Yayın koptu")
                dustu = True
        elif proc is not None and baslik:
            slot["proc"] = None
            slot["nesil"] = nesil + 1
            nesil = slot["nesil"]
            kapanan = proc
            proc = None
        if not dustu and proc is None:
            if not baslik:
                on_ek, on_mime = _baslik_kopya()
                if not on_ek:
                    slot["durum"] = "bekliyor"
                    slot["hata"] = ""
                    dustu = True
                else:
                    mime = mime or on_mime
            elif not medya_basligi_mi(paket, mime):
                slot["durum"] = "bekliyor"
                slot["hata"] = ""
                dustu = True
            else:
                mime = mime_norm(mime, paket)
            if not dustu:
                acilacak = True
        if proc is not None:
            stdin = proc.stdin
    if kapanan is not None:
        _proc_kapat(kapanan)
    if acilacak:
        proc = _surec_ac(hedef, mime, slot)
        with slot["kilit"]:
            if slot["dur"].is_set() or slot.get("nesil") != nesil or slot.get("proc") is not None:
                if proc is not None:
                    _proc_kapat(proc)
                return
            if proc is None:
                _hata_kilit_icinde(slot, "FFmpeg açılamadı")
                return
            slot["proc"] = proc
            stdin = proc.stdin
    if dustu or stdin is None:
        return
    try:
        if on_ek and not _stdin_yaz(stdin, on_ek):
            return
        if not _stdin_yaz(stdin, paket):
            return
    except Exception:
        _hata_isaretle(slot, "Yayın koptu", nesil)
        return
    with slot["kilit"]:
        if slot.get("proc") is proc and not slot["dur"].is_set():
            slot["durum"] = "yayinda"
            slot["hata"] = ""


def _hata_isaretle(slot, metin, nesil=None):
    with slot["kilit"]:
        if nesil is not None and slot.get("nesil") != nesil:
            return
        if slot["dur"].is_set():
            _proc_birak(slot)
            return
        _proc_birak(slot)
        _hata_kilit_icinde(slot, metin)


def _hata_kilit_icinde(slot, metin):
    slot["durum"] = "hata"
    slot["hata"] = _maske(metin)[:240] or "Yayın koptu"


_BASLIK_KILIT = _yerel_kilit()


def _baslik_kopya():
    with _BASLIK_KILIT:
        if not medya_basligi_mi(_BASLIK, _MIME):
            return b"", ""
        return _BASLIK, _MIME


def _baslik_yaz(paket, mime):
    global _BASLIK, _MIME
    with _BASLIK_KILIT:
        _BASLIK = bytes(paket)
        _MIME = mime


def _baslik_sil():
    global _BASLIK, _MIME
    with _BASLIK_KILIT:
        _BASLIK = b""
        _MIME = ""


_STDIN_YAZILIYOR = {}


def _stdin_yaz(stdin, paket, zaman_asimi=0.2):
    """True: yazıldı. False: boru dolu, süreç yaşar ve parça düşer. OSError: süreç kapalı."""
    if stdin is None or getattr(stdin, "closed", False):
        raise OSError("ffmpeg stdin kapandi")
    veri = bytes(paket or b"")
    if not veri:
        return True
    try:
        os.set_blocking(stdin.fileno(), False)
        bloklamaz = True
    except Exception:
        bloklamaz = False
    if not bloklamaz:
        return _stdin_yaz_havuz(stdin, veri, zaman_asimi)
    kalan = veri
    bitis = time.monotonic() + float(zaman_asimi)
    while kalan:
        try:
            yazilan = stdin.write(kalan)
        except BlockingIOError:
            yazilan = 0
        except (BrokenPipeError, OSError, ValueError):
            raise OSError("ffmpeg stdin kapandi")
        if not yazilan:
            if time.monotonic() >= bitis:
                return False
            if _yesil_hatta_mi():
                try:
                    import gevent

                    gevent.sleep(0.01)
                except Exception:
                    return False
            else:
                time.sleep(0.01)
            continue
        kalan = kalan[yazilan:]
    try:
        stdin.flush()
    except BlockingIOError:
        return False
    except (BrokenPipeError, OSError, ValueError):
        raise OSError("ffmpeg stdin kapandi")
    return True


def _stdin_yaz_havuz(stdin, veri, zaman_asimi):
    """Boru non-blocking yapılamazsa yazma gerçek iplikte kalır, hub beklemez."""
    if not _yesil_hatta_mi():
        kalan = veri
        bitis = time.monotonic() + float(zaman_asimi)
        while kalan:
            if time.monotonic() >= bitis:
                return False
            yazilan = stdin.write(kalan)
            if not yazilan:
                time.sleep(0.01)
                continue
            kalan = kalan[yazilan:]
        stdin.flush()
        return True
    anahtar = id(stdin)
    if _STDIN_YAZILIYOR.get(anahtar):
        return False
    _STDIN_YAZILIYOR[anahtar] = True
    try:
        import gevent
        from gevent.event import AsyncResult
    except Exception:
        _STDIN_YAZILIYOR.pop(anahtar, None)
        raise OSError("ffmpeg stdin kapandi")
    kutu = AsyncResult()

    def _is():
        try:
            kalan = veri
            while kalan:
                yazilan = stdin.write(kalan)
                if not yazilan:
                    raise OSError("ffmpeg stdin kapandi")
                kalan = kalan[yazilan:]
            stdin.flush()
            kutu.set(True)
        except Exception as hata:
            kutu.set(hata)
        finally:
            _STDIN_YAZILIYOR.pop(anahtar, None)

    try:
        _isci_baslat(_is, name="ffmpeg-stdin")
        sonuc = kutu.get(timeout=min(_VDS_SOCKET_SANIYE, float(zaman_asimi)))
    except Exception as hata:
        if type(hata).__name__ == "Timeout":
            return False
        raise OSError("ffmpeg stdin kapandi")
    if isinstance(sonuc, Exception):
        raise OSError("ffmpeg stdin kapandi")
    return True


def _thread_ile(islem, zaman, etiket):
    """Popen ve poll hub havuzuna girmez. Takılırsa en fazla 4 saniye beklenir."""
    kutu = {}

    def _sar():
        try:
            kutu["sonuc"] = islem()
        except BaseException as hata:
            kutu["hata"] = hata

    isci = _isci_baslat(_sar, name="ffmpeg-sure")
    isci.join(min(_VDS_SOCKET_SANIYE, max(0.05, float(zaman))))
    if "hata" in kutu:
        raise kutu["hata"]
    if "sonuc" not in kutu:
        print("[SOSYAL HAVUZ] %s zaman asimi" % etiket, flush=True)
        return None
    return kutu["sonuc"]


def _yesilde_calistir(islem, zaman, etiket):
    """Yeşil hat hub threadpool'unu doldurmaz. Süre dolunca None döner."""
    sure = min(_VDS_SOCKET_SANIYE, max(0.05, float(zaman)))
    if not _yesil_hatta_mi():
        return _thread_ile(islem, sure, etiket)
    try:
        import gevent
        from gevent.event import AsyncResult
    except Exception:
        _isci_baslat(lambda: _thread_ile(islem, sure, etiket), name="ffmpeg-arkaplan")
        print("[SOSYAL HAVUZ] %s ana istekte beklenmedi" % etiket, flush=True)
        return None
    kutu = AsyncResult()

    def _sar():
        try:
            kutu.set(("tamam", islem()))
        except BaseException as hata:
            kutu.set(("hata", hata))

    _isci_baslat(_sar, name="ffmpeg-sure")
    try:
        durum, sonuc = kutu.get(timeout=sure)
    except BaseException as hata:
        if type(hata).__name__ == "Timeout":
            print("[SOSYAL HAVUZ] %s zaman asimi" % etiket, flush=True)
            return None
        raise
    if durum == "hata":
        raise sonuc
    return sonuc


def _orijinal_popen():
    """Gevent yamasından önceki CPython Popen. Çocuk izleyicisi kurmaz."""
    try:
        from gevent.monkey import get_original

        if getattr(subprocess, "_fork_exec", None) is None:
            try:
                orig_fork = get_original("subprocess", "_fork_exec")
            except Exception:
                orig_fork = None
            if callable(orig_fork):
                subprocess._fork_exec = orig_fork
        return get_original("subprocess", "Popen")
    except Exception:
        return subprocess.Popen


def _proc_poll(proc):
    if proc is None:
        return None

    def _is():
        return getattr(proc, "poll")()

    return _yesilde_calistir(_is, 1, "ffmpeg poll")


def _proc_wait(proc, zaman=0.05):
    if proc is None:
        return None

    def _is():
        return proc.wait(timeout=zaman)

    return _yesilde_calistir(_is, max(1, zaman + 0.5), "ffmpeg wait")


def _proc_sinyal(proc, adim):
    if proc is None:
        return

    def _is():
        getattr(proc, adim)()

    _yesilde_calistir(_is, 1, "ffmpeg " + adim)


def popen_sureli(komut, ayar, zaman=3):
    """ffmpeg açılışı en fazla 4 saniye. İstek yeşil hattı ve hub havuzu beklemez."""
    Popen = _orijinal_popen()
    return _yesilde_calistir(
        lambda: Popen(komut, **ayar),
        min(_VDS_SOCKET_SANIYE, float(zaman)),
        "ffmpeg acilisi",
    )


def _sureci_dogrudan_kapat(proc):
    """Yamasız Popen. Yalnız daemon iplik çağırır; hub stdin.close beklemez."""
    try:
        if proc.stdin and not proc.stdin.closed:
            proc.stdin.close()
    except Exception:
        pass
    try:
        if proc.poll() is not None:
            return
    except Exception:
        return
    for adim in ("terminate", "kill"):
        try:
            getattr(proc, adim)()
        except Exception:
            pass
        try:
            proc.wait(timeout=0.05)
        except Exception:
            pass
        try:
            if proc.poll() is not None:
                return
        except Exception:
            return


def sureci_hemen_kapat(proc):
    """terminate ardından kill. Kapanış hub greenlet'ine dönmez."""
    if proc is None:
        return
    _isci_baslat(_sureci_dogrudan_kapat, (proc,), "ffmpeg-kapat")


def _proc_dustu_mu(slot):
    with slot["kilit"]:
        proc = slot.get("proc")
        if proc is None or _proc_poll(proc) is None:
            return
        _proc_birak(slot)
        _hata_kilit_icinde(slot, slot.get("son_hata") or slot.get("son_satir") or "Yayın koptu")


def _proc_birak(slot):
    proc = slot.get("proc")
    slot["proc"] = None
    if proc is not None:
        _proc_kapat(proc)


def _proc_kapat(proc):
    sureci_hemen_kapat(proc)


def _surec_ac(hedef, mime, slot):
    if not (str(hedef).startswith("rtmp://") or str(hedef).startswith("rtmps://")):
        return None
    komut = [_ffmpeg_yolu(), *_giris_argumanlari(mime), *_kod_argumanlari(), *_flv_bayraklari(hedef)]
    ayar = {}
    if os.name == "nt":
        bayrak = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        if bayrak:
            ayar["creationflags"] = bayrak
    try:
        proc = popen_sureli(
            komut,
            {
                "stdin": subprocess.PIPE,
                "stdout": subprocess.DEVNULL,
                "stderr": subprocess.PIPE,
                **ayar,
            },
            3,
        )
    except Exception as hata:
        print(f"[SOSYAL HAVUZ] ffmpeg acilamadi: {hata}", flush=True)
        return None
    if proc is None:
        return None
    _isci_baslat(_stderr_oku, (slot, proc), "ffmpeg-stderr")
    if str(hedef).rstrip("/") == vds_rtmp_adresi().rstrip("/"):
        print(
            "[SOSYAL HAVUZ] video akisi basildi: %s" % vds_rtmp_adresi(),
            flush=True,
        )
    return proc


def _stderr_oku(slot, proc):
    try:
        akis = proc.stderr
        if akis is None:
            return
        for satir in iter(akis.readline, b""):
            if not satir:
                break
            metin = _maske(satir.decode("utf-8", "replace")).strip()
            if not metin:
                continue
            if _parca_uyarisi_mi(metin):
                if not slot.get("_parca_uyari"):
                    slot["_parca_uyari"] = True
                    print("[SOSYAL HAVUZ] beklenen parca uyarisi yoksayildi", flush=True)
                continue
            with slot["kilit"]:
                slot["son_satir"] = metin[:240]
                if _onemli_satir(metin):
                    slot["son_hata"] = metin[:240]
                    print(f"[SOSYAL HAVUZ] ffmpeg: {metin[:240]}", flush=True)
    except Exception:
        return


def _ortak_bayrak(hedefler, acik):
    secili = {satir["id"] for satir in hedefler} if acik else set()
    with _KILIT:
        for kim, slot in list(_SLOTLAR.items()):
            slot["ortak"] = kim in secili


def _ortak_kapat():
    global _ORTAK
    with _ORTAK_KILIT:
        ortak = _ORTAK
        _ORTAK = None
    if ortak is None:
        return
    ortak["dur"].set()
    try:
        ortak["giris"].put_nowait(None)
    except queue.Full:
        pass
    with ortak["kilit"]:
        proc = ortak.get("proc")
        ortak["proc"] = None
        kopyalar = list(ortak["kopyalar"].values())
        ortak["kopyalar"].clear()
    _proc_kapat(proc)
    for kopya in kopyalar:
        _kopya_sonlandir(kopya)


def _ortak_getir():
    global _ORTAK
    with _ORTAK_KILIT:
        if _ORTAK is not None and not _ORTAK["dur"].is_set():
            return _ORTAK
        ortak = {
            "dur": _yerel_olay(),
            "kilit": _yerel_kilit(),
            "giris": _Boru(12),
            "proc": None,
            "nesil": 0,
            "hedefler": {},
            "kopyalar": {},
            "son_satir": "",
        }
        _ORTAK = ortak
        _isci_baslat(_ortak_giris_isci, (ortak,), "ffmpeg-kodlayici")
        return ortak


def _ortak_dagit(hedefler, paket, baslik, mime):
    """İki ve daha fazla hedef: tek kodlama, her hedefe -c copy."""
    _ortak_bayrak(hedefler, True)
    for satir in hedefler:
        slot = _slot_hazirla(satir["id"], satir["hedef"])
        slot["ortak"] = True
        with slot["kilit"]:
            if slot.get("proc") is not None:
                _proc_birak(slot)
    ortak = _ortak_getir()
    with ortak["kilit"]:
        ortak["hedefler"] = {satir["id"]: satir["hedef"] for satir in hedefler}
    try:
        ortak["giris"].put_nowait((bytes(paket), bool(baslik), str(mime or "")))
    except queue.Full:
        return {"adet": 0, "yeniden": False}
    return {"adet": len(hedefler), "yeniden": False}


def _ortak_giris_isci(ortak):
    while not ortak["dur"].is_set():
        try:
            islem = ortak["giris"].get(timeout=0.5)
        except queue.Empty:
            continue
        except Exception as hata:
            print(f"[SOSYAL HAVUZ] kodlayici isci: {hata}", flush=True)
            try:
                _encoder_hata(ortak, "Kodlayıcı koptu")
            except Exception:
                pass
            ortak["dur"].wait(0.5)
            continue
        if islem is None or ortak["dur"].is_set():
            break
        try:
            paket, baslik, mime = islem
            _encoder_yaz(ortak, paket, baslik, mime)
        except Exception as hata:
            print(f"[SOSYAL HAVUZ] kodlayici isci: {hata}", flush=True)
            _encoder_hata(ortak, "Kodlayıcı koptu")


def _encoder_yaz(ortak, paket, baslik, mime):
    if baslik and not medya_basligi_mi(paket, mime):
        with ortak["kilit"]:
            proc = ortak.get("proc")
        calisiyor = proc is not None and _proc_poll(proc) is None
        if not calisiyor:
            _ortak_hedef_durumu(ortak, "bekliyor", "")
        return
    if baslik:
        _ortak_hatalari_sil(ortak)
    on_ek = b""
    baslik_ek, baslik_mime = (b"", "")
    if not baslik:
        baslik_ek, baslik_mime = _baslik_kopya()
    kapanan = None
    eski_kopyalar = []
    durdu = False
    yeni = False
    nesil = 0
    metin = "Kodlayıcı koptu"
    stdin = None
    acilacak = False
    with ortak["kilit"]:
        if ortak["dur"].is_set():
            return
        proc = ortak.get("proc")
    dustu = proc is not None and _proc_poll(proc) is not None
    with ortak["kilit"]:
        if ortak["dur"].is_set() or ortak.get("proc") is not proc:
            return
        if dustu:
            ortak["proc"] = None
            kapanan = proc
            proc = None
            durdu = not baslik
            if durdu:
                metin = (ortak.get("son_hata") or ortak.get("son_satir") or "Kodlayıcı koptu")
        elif proc is not None and baslik:
            ortak["proc"] = None
            kapanan = proc
            proc = None
            eski_kopyalar = list(ortak["kopyalar"].values())
            ortak["kopyalar"].clear()
        if proc is None and not durdu:
            if not baslik:
                if not baslik_ek:
                    durdu = "bekliyor"
                else:
                    on_ek = baslik_ek
                    mime = mime or baslik_mime
            elif not medya_basligi_mi(paket, mime):
                durdu = "bekliyor"
            else:
                mime = mime_norm(mime, paket)
            if proc is None and durdu is not True and durdu != "bekliyor":
                if ortak["kopyalar"]:
                    eski_kopyalar.extend(list(ortak["kopyalar"].values()))
                    ortak["kopyalar"].clear()
                acilacak = True
        elif proc is not None:
            nesil = ortak["nesil"]
            stdin = proc.stdin
    if acilacak:
        proc = _encoder_ac(mime)
        with ortak["kilit"]:
            if ortak["dur"].is_set() or ortak.get("proc") is not None:
                if proc is not None:
                    _proc_kapat(proc)
                proc = None
                durdu = "bekliyor"
            elif proc is None:
                durdu = "acilamadi"
            else:
                ortak["proc"] = proc
                ortak["nesil"] = int(ortak.get("nesil") or 0) + 1
                nesil = ortak["nesil"]
                yeni = True
                olay = _yerel_olay()
                ortak["stderr_bitti"] = olay
                ortak["son_hata"] = ""
                ortak["son_satir"] = ""
                stdin = proc.stdin
                _isci_baslat(_cikis_isci, (ortak, proc, nesil), "ffmpeg-cikis")
                _isci_baslat(_stderr_ortak, (ortak, proc, olay), "ffmpeg-stderr")
    if kapanan is not None:
        _proc_kapat(kapanan)
    for kopya in eski_kopyalar:
        _kopya_sonlandir(kopya)
    if durdu is True:
        print(f"[SOSYAL HAVUZ] kodlayici kapandi: {metin}", flush=True)
        _ortak_hedef_durumu(ortak, "hata", "")
        return
    if durdu == "bekliyor":
        _ortak_hedef_durumu(ortak, "bekliyor", "")
        return
    if durdu == "acilamadi":
        _ortak_hedef_durumu(ortak, "hata", "FFmpeg açılamadı")
        return
    if not yeni:
        _kopyalari_ac(ortak, False)
    try:
        if on_ek and not _stdin_yaz(stdin, on_ek):
            return
        if not _stdin_yaz(stdin, paket):
            return
    except Exception:
        _encoder_hata(ortak, "Kodlayıcı koptu", nesil)


def _encoder_ac(mime):
    komut = [
        _ffmpeg_yolu(),
        *_giris_argumanlari(mime),
        *_kod_argumanlari(),
        "-f",
        "mpegts",
        "-muxdelay",
        "0",
        "-muxpreload",
        "0",
        "pipe:1",
    ]
    try:
        return _surec_baslat(komut, subprocess.PIPE)
    except Exception as hata:
        print(f"[SOSYAL HAVUZ] ortak ffmpeg acilamadi: {hata}", flush=True)
        return None


def _kopyalari_ac(ortak, zorla=False):
    with ortak["kilit"]:
        istenen = dict(ortak.get("hedefler") or {})
        mevcut = dict(ortak.get("kopyalar") or {})
        dusen = [kim for kim in mevcut if kim not in istenen]
        ayrilan = [ortak["kopyalar"].pop(kim) for kim in dusen if kim in ortak["kopyalar"]]
    for kopya in ayrilan:
        _kopya_sonlandir(kopya)
    for kim, hedef in istenen.items():
        slot = _SLOTLAR.get(kim)
        if not zorla and slot is not None and slot.get("durum") == "hata":
            continue
        kopya = mevcut.get(kim)
        proc = kopya.get("proc") if kopya is not None else None
        if (
            kopya is not None
            and not kopya["dur"].is_set()
            and kopya.get("hedef") == hedef
            and proc is not None
            and _proc_poll(proc) is None
        ):
            continue
        _kopya_yenile(ortak, kim, hedef)


def _kopya_yenile(ortak, kim, hedef):
    eski = None
    with ortak["kilit"]:
        eski = ortak["kopyalar"].pop(kim, None)
    if eski is not None:
        _kopya_sonlandir(eski)
    if not (str(hedef).startswith("rtmp://") or str(hedef).startswith("rtmps://")):
        _slot_durum(kim, "hata", "Geçersiz yayın adresi")
        return
    komut = [
        _ffmpeg_yolu(),
        "-hide_banner",
        "-loglevel",
        "warning",
        "-fflags",
        "+genpts+igndts",
        "-f",
        "mpegts",
        "-probesize",
        "32768",
        "-analyzeduration",
        "15000000",
        "-i",
        "pipe:0",
        "-c",
        "copy",
        *_kopya_cikis_bayraklari(hedef),
    ]
    try:
        proc = _surec_baslat(komut, subprocess.DEVNULL)
    except Exception as hata:
        print(f"[SOSYAL HAVUZ] kopya ffmpeg acilamadi: {hata}", flush=True)
        _slot_durum(kim, "hata", "FFmpeg açılamadı")
        return
    kopya = {
        "id": kim,
        "hedef": hedef,
        "proc": proc,
        "kuyruk": _Boru(24),
        "dur": _yerel_olay(),
        "son_satir": "",
        "stderr_bitti": _yerel_olay(),
    }
    _isci_baslat(_stderr_kopya, (kopya, proc), "ffmpeg-kopya-stderr")
    _isci_baslat(_kopya_isci, (ortak, kopya), "ffmpeg-kopya")
    if str(hedef).rstrip("/") == vds_rtmp_adresi().rstrip("/"):
        print(
            "[SOSYAL HAVUZ] video akisi basildi: %s" % vds_rtmp_adresi(),
            flush=True,
        )
    with ortak["kilit"]:
        if ortak["dur"].is_set() or ortak["hedefler"].get(kim) != hedef:
            _kopya_sonlandir(kopya)
            return
        ortak["kopyalar"][kim] = kopya
    _slot_durum(kim, "bekliyor", "")


def _kopya_isci(ortak, kopya):
    while not kopya["dur"].is_set() and not ortak["dur"].is_set():
        try:
            blok = kopya["kuyruk"].get(timeout=0.5)
        except queue.Empty:
            try:
                proc = kopya.get("proc")
                if proc is not None and _proc_poll(proc) is not None:
                    _kopya_hata(ortak, kopya, kopya.get("son_satir") or "Yayın koptu")
                    return
            except Exception as hata:
                print(f"[SOSYAL HAVUZ] kopya isci: {hata}", flush=True)
                try:
                    _kopya_hata(ortak, kopya, "Yayın koptu")
                except Exception:
                    pass
            continue
        except Exception as hata:
            print(f"[SOSYAL HAVUZ] kopya isci: {hata}", flush=True)
            try:
                _kopya_hata(ortak, kopya, "Yayın koptu")
            except Exception:
                pass
            return
        if blok is None or kopya["dur"].is_set():
            return
        proc = kopya.get("proc")
        if proc is None or proc.stdin is None:
            return
        try:
            if not _stdin_yaz(proc.stdin, blok):
                return
        except Exception:
            _kopya_hata(ortak, kopya, kopya.get("son_satir") or "Yayın koptu")
            return
        _slot_durum(kopya["id"], "yayinda", "")


def _cikis_isci(ortak, proc, nesil):
    try:
        while not ortak["dur"].is_set():
            with ortak["kilit"]:
                if ortak.get("nesil") != nesil or ortak.get("proc") is not proc:
                    return
            blok = proc.stdout.read(32768)
            if not blok:
                break
            with ortak["kilit"]:
                if ortak.get("nesil") != nesil:
                    return
                ilk_paket = ortak.get("beslenen_nesil") != nesil
            if ilk_paket:
                _kopyalari_ac(ortak, True)
                with ortak["kilit"]:
                    if ortak.get("nesil") != nesil:
                        return
                    ortak["beslenen_nesil"] = nesil
            with ortak["kilit"]:
                if ortak.get("nesil") != nesil:
                    return
                kopyalar = [kopya for kopya in ortak["kopyalar"].values() if not kopya["dur"].is_set()]
            for kopya in kopyalar:
                try:
                    kopya["kuyruk"].put_nowait(blok)
                except queue.Full:
                    _kopya_hata(ortak, kopya, "Hedef yanıt vermedi")
    except Exception as hata:
        print(f"[SOSYAL HAVUZ] cikis isci: {hata}", flush=True)
        try:
            _encoder_hata(ortak, "Kodlayıcı koptu", nesil)
        except Exception:
            pass
        return
    if ortak["dur"].is_set():
        return
    with ortak["kilit"]:
        gecerli = ortak.get("proc") is proc and ortak.get("nesil") == nesil
        if gecerli:
            ortak["proc"] = None
    if gecerli:
        _encoder_hata(ortak, "Kodlayıcı koptu", nesil)


def _kopya_hata(ortak, kopya, metin):
    if kopya is None or kopya["dur"].is_set():
        return
    with ortak["kilit"]:
        if ortak["kopyalar"].get(kopya["id"]) is kopya:
            ortak["kopyalar"].pop(kopya["id"], None)
    _kopya_sonlandir(kopya)
    _kopya_sonucu_yaz(kopya, metin)


def _kopya_satiri(kopya):
    if kopya is None:
        return ""
    olay = kopya.get("stderr_bitti")
    proc = kopya.get("proc")
    if olay is not None and (proc is None or _proc_poll(proc) is not None):
        olay.wait(timeout=0.8)
    return (kopya.get("son_hata") or kopya.get("son_satir") or "").strip()


def _kopya_saglam(kopya):
    if kopya is None or kopya["dur"].is_set():
        return False
    proc = kopya.get("proc")
    return proc is not None and _proc_poll(proc) is None


def _kopya_sonucu_yaz(kopya, yedek=""):
    """Yalnız bu kopyanın stderr satırı yazılır. Sağlam hedeflere dokunulmaz."""
    goster = _kopya_satiri(kopya) or str(yedek or "").strip()
    if not goster:
        _slot_durum(kopya["id"], "bekliyor", "")
        return
    print(f"[SOSYAL HAVUZ] hedef koptu: {goster}", flush=True)
    _slot_durum(kopya["id"], "hata", goster)


def _kopya_sonlandir(kopya):
    if kopya is None:
        return
    kopya["dur"].set()
    try:
        kopya["kuyruk"].put_nowait(None)
    except queue.Full:
        pass
    _proc_kapat(kopya.get("proc"))
    kopya["proc"] = None


def _encoder_hata(ortak, metin, nesil=None):
    with ortak["kilit"]:
        if ortak["dur"].is_set():
            return
        if nesil is not None and ortak.get("nesil") != nesil:
            return
        proc = ortak.get("proc")
        ortak["proc"] = None
        kopyalar = list(ortak["kopyalar"].values())
        ortak["kopyalar"].clear()
    bitti = None
    with ortak["kilit"]:
        bitti = ortak.get("stderr_bitti")
    _proc_kapat(proc)
    if bitti is not None:
        bitti.wait(timeout=1)
    with ortak["kilit"]:
        gercek = (ortak.get("son_hata") or ortak.get("son_satir") or "").strip()
    goster = gercek or metin or "Kodlayıcı koptu"
    print(f"[SOSYAL HAVUZ] kodlayici kapandi: {goster}", flush=True)
    ayrilan = []
    for kopya in kopyalar:
        saglam = _kopya_saglam(kopya)
        kopya["dur"].set()
        ayrilan.append((kopya, saglam))
    for kopya, saglam in ayrilan:
        _kopya_sonlandir(kopya)
        if saglam:
            _slot_durum(kopya["id"], "bekliyor", "")
            continue
        _kopya_sonucu_yaz(kopya, "")


def _ortak_hatalari_sil(ortak):
    with ortak["kilit"]:
        kimler = list(ortak.get("hedefler") or {})
    for kim in kimler:
        slot = _SLOTLAR.get(kim)
        if slot is None:
            continue
        with slot["kilit"]:
            if slot.get("durum") == "hata":
                slot["durum"] = "bekliyor"
                slot["hata"] = ""


def _ortak_hedef_durumu(ortak, durum, metin):
    with ortak["kilit"]:
        kimler = list(ortak.get("hedefler") or {})
        kopyalar = dict(ortak.get("kopyalar") or {})
    if durum == "hata":
        for kim in kimler:
            kopya = kopyalar.get(kim)
            if _kopya_saglam(kopya):
                continue
            ozel = _kopya_satiri(kopya) if kopya is not None else ""
            if ozel:
                _slot_durum(kim, "hata", ozel)
            elif kopya is not None:
                _slot_durum(kim, "bekliyor", "")
            elif metin == "FFmpeg açılamadı":
                _slot_durum(kim, "hata", metin)
        return
    for kim in kimler:
        if durum == "bekliyor":
            if _kopya_saglam(kopyalar.get(kim)):
                continue
            slot = _SLOTLAR.get(kim)
            if slot is not None and slot.get("durum") == "hata":
                continue
        _slot_durum(kim, durum, metin)


def _slot_durum(kim, durum, hata):
    slot = _SLOTLAR.get(kim)
    if slot is None:
        return
    with slot["kilit"]:
        if slot["dur"].is_set():
            return
        slot["durum"] = durum
        slot["hata"] = _maske(hata)[:240] if hata else ""


def _stderr_ortak(ortak, proc, bitti=None):
    try:
        akis = proc.stderr
        if akis is None:
            return
        for satir in iter(akis.readline, b""):
            if not satir:
                break
            metin = _maske(satir.decode("utf-8", "replace")).strip()
            if not metin:
                continue
            if _parca_uyarisi_mi(metin):
                if not ortak.get("_parca_uyari"):
                    ortak["_parca_uyari"] = True
                    print("[SOSYAL HAVUZ] beklenen parca uyarisi yoksayildi", flush=True)
                continue
            with ortak["kilit"]:
                ortak["son_satir"] = metin[:240]
                if _onemli_satir(metin):
                    ortak["son_hata"] = metin[:240]
                    print(f"[SOSYAL HAVUZ] ffmpeg: {metin[:240]}", flush=True)
    except Exception:
        return
    finally:
        if bitti is not None:
            bitti.set()


def _stderr_kopya(kopya, proc):
    try:
        akis = proc.stderr
        if akis is None:
            return
        for satir in iter(akis.readline, b""):
            if not satir:
                break
            metin = _maske(satir.decode("utf-8", "replace")).strip()
            if not metin:
                continue
            if _parca_uyarisi_mi(metin):
                if not kopya.get("_parca_uyari"):
                    kopya["_parca_uyari"] = True
                    print("[SOSYAL HAVUZ] beklenen parca uyarisi yoksayildi", flush=True)
                continue
            kopya["son_satir"] = metin[:240]
            if _onemli_satir(metin):
                kopya["son_hata"] = metin[:240]
                print(f"[SOSYAL HAVUZ] hedef: {metin[:240]}", flush=True)
    except Exception:
        return
    finally:
        olay = kopya.get("stderr_bitti")
        if olay is not None:
            olay.set()


def _surec_baslat(komut, stdout):
    ayar = {
        "stdin": subprocess.PIPE,
        "stdout": stdout,
        "stderr": subprocess.PIPE,
    }
    if os.name == "nt":
        bayrak = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        if bayrak:
            ayar["creationflags"] = bayrak
    proc = popen_sureli(komut, ayar, 3)
    if proc is None:
        raise TimeoutError("ffmpeg açılışı zaman aşımı")
    return proc


def _ffmpeg_yolu():
    global _FFMPEG
    if _FFMPEG:
        return _FFMPEG
    yer = ""
    try:
        yer = shutil.which("ffmpeg") or ""
    except Exception:
        yer = ""
    if not yer:
        try:
            import imageio_ffmpeg

            yer = str(imageio_ffmpeg.get_ffmpeg_exe() or "")
        except Exception as hata:
            print(f"[SOSYAL HAVUZ] imageio-ffmpeg atlandi: {hata}", flush=True)
            yer = ""
    _FFMPEG = yer or "ffmpeg"
    return _FFMPEG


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


def _json_oku():
    try:
        with open(_DOSYA, "r", encoding="utf-8") as dosya:
            ham = json.load(dosya)
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        print("[SOSYAL HAVUZ] kayit okunamadi", flush=True)
        return []
    satirlar = ham.get("hesaplar") if isinstance(ham, dict) else None
    if not isinstance(satirlar, list):
        return []
    return _liste_temizle(satirlar)


def _json_yaz(hesaplar):
    klasor = os.path.dirname(_DOSYA)
    os.makedirs(klasor, exist_ok=True)
    gecici = _DOSYA + ".tmp"
    with open(gecici, "w", encoding="utf-8") as dosya:
        json.dump({"hesaplar": hesaplar}, dosya, ensure_ascii=False, indent=2)
        dosya.flush()
        os.fsync(dosya.fileno())
    os.replace(gecici, _DOSYA)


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
    url = _url_temizle(ham.get("rtmp_url"))
    anahtar = _anahtar_temizle(ham.get("stream_key"))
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
    anahtar = str((hesap or {}).get("stream_key") or "")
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

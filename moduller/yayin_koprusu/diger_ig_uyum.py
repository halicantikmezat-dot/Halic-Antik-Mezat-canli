"""VDS kodlayıcısı için "diger" odası Instagram canlı yayın uyum modu (bağımsız, bağımlılığı yok).

Yalnızca VDS ortam değişkeniyle açılır; değişken yoksa `ffmpeg_argumanlari` boş liste döner ve
kodlayıcı komutu hiç değişmez (varsayılan akış ve diğer odalar etkilenmez).

DIGER_IG_UYUM:
  (boş/0)  kapalı
  oto      yalnızca yayın hedefleri arasında Instagram/Facebook RTMPS hedefi varsa açık
  1        her zaman açık (tüm hedefler dikey 9:16 görüntü alır)

Açıkken eklenen ayarlar (Instagram canlı: dikey 9:16, 30 fps, 2 sn anahtar kare, main profil, ~3.5 Mbps):
  DIGER_IG_GENISLIK=720  DIGER_IG_YUKSEKLIK=1280  DIGER_IG_FPS=30  DIGER_IG_GOP_SN=2
  DIGER_IG_BITRATE_K=3500  DIGER_IG_KADRAJ=kirp|pad  (kirp: ortadan kırp, ekranı doldur)
"""
import os
from urllib.parse import urlparse

_ACIK_DEGERLER = ("1", "true", "evet", "acik", "on", "yes")
_INSTAGRAM_IZLERI = ("instagram", "fbcdn", "facebook", "fb.com", "fb.me")


def _sayi(ad, varsayilan, kucuk, buyuk):
    try:
        deger = int(str(os.environ.get(ad) or "").strip() or varsayilan)
    except ValueError:
        return varsayilan
    return max(kucuk, min(buyuk, deger))


def _cift(deger):
    return deger - (deger % 2)


def mod():
    """'' (kapalı), 'oto' veya 'hep'."""
    ham = str(os.environ.get("DIGER_IG_UYUM") or "").strip().lower()
    if ham == "oto":
        return "oto"
    if ham in _ACIK_DEGERLER:
        return "hep"
    return ""


def _hedef_instagram_mi(hedef):
    if not isinstance(hedef, dict):
        return False
    url = str(hedef.get("hedef_url") or hedef.get("url") or hedef.get("rtmp_birlesik") or "").strip().lower()
    try:
        sunucu = (urlparse(url).hostname or "").lower()
    except ValueError:
        sunucu = ""
    if any(iz in sunucu for iz in _INSTAGRAM_IZLERI):
        return True
    kimlik = (str(hedef.get("ad") or "") + " " + str(hedef.get("id") or "")).lower()
    return "instagram" in kimlik or kimlik.strip().startswith("ig-") or " ig-" in kimlik


def aktif_mi(hedefler=None):
    secim = mod()
    if secim == "hep":
        return True
    if secim == "oto":
        return any(_hedef_instagram_mi(h) for h in (hedefler or []))
    return False


def ffmpeg_argumanlari(hedefler=None):
    """Çıkış (flv) seçeneklerine eklenecek argümanlar; kapalıysa []. Çıkış URL'sinden ÖNCE eklenir."""
    if not aktif_mi(hedefler):
        return []
    genislik = _cift(_sayi("DIGER_IG_GENISLIK", 720, 240, 1080))
    yukseklik = _cift(_sayi("DIGER_IG_YUKSEKLIK", 1280, 426, 1920))
    fps = _sayi("DIGER_IG_FPS", 30, 15, 60)
    gop_sn = _sayi("DIGER_IG_GOP_SN", 2, 1, 4)
    bitrate = _sayi("DIGER_IG_BITRATE_K", 3500, 800, 8000)
    gop = fps * gop_sn
    kadraj = str(os.environ.get("DIGER_IG_KADRAJ") or "kirp").strip().lower()
    boyut = "%d:%d" % (genislik, yukseklik)
    if kadraj == "pad":
        sigdir = "scale=%s:force_original_aspect_ratio=decrease,pad=%s:(ow-iw)/2:(oh-ih)/2:black" % (boyut, boyut)
    else:
        sigdir = "scale=%s:force_original_aspect_ratio=increase,crop=%s" % (boyut, boyut)
    return [
        "-vf",
        "fps=%d,%s,setsar=1" % (fps, sigdir),
        "-g",
        str(gop),
        "-keyint_min",
        str(gop),
        "-sc_threshold",
        "0",
        "-profile:v",
        "main",
        "-level:v",
        "4.0",
        "-b:v",
        "%dk" % bitrate,
        "-maxrate",
        "%dk" % bitrate,
        "-bufsize",
        "%dk" % (bitrate * 2),
        "-ac",
        "2",
    ]

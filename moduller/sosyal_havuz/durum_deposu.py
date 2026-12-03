"""Canlı yayın havuzu ortak bellek durumu ve yapılandırma sabitleri."""

import json
import re
import threading

try:
    import pytchat  # noqa: F401
    PYTCHAT_VAR = True
except ImportError:
    pytchat = None
    PYTCHAT_VAR = False

try:
    from TikTokLive import TikTokLiveClient  # noqa: F401
    TIKTOK_VAR = True
except ImportError:
    TikTokLiveClient = None
    TIKTOK_VAR = False

KILIT = threading.RLock()
BELLEK = {
    "aktif_dukkan": "",
    "yayin_basligi": "",
    "yayin_url": "",
    "baslangic_zamani": "",
    "kanallar": {},
    "webhook_url": "",
    "duyuru_metni": "",
    "taslaklar": {},
    "restream_rtmp_url": "",
    "restream_stream_key": "",
    "restream_video_id": "",
    "restream_audio_id": "",
    "reji_platformlari": [],
    "son_durdurma_ts": "",
}
THREADPOOL = None
REDIS = None
HAZIR = False

app = None
db = None
socketio = None
dukkanlar = {}
dukkan_dogrula = None
tutar_coz = None
odalar = None
oda_kilitleri = None
urun_model = None
teklif_model = None
pey_kabul = None
pey_duyur = None
gizli_esik = None
erken_sat = None
nabiz = None
iki_oda = None
sicak_soguk = None
pey_ses = None
acilis_tabani = None
kopru_kabul = None
otonom_pas = None

KANALLAR = (
    "youtube",
    "instagram",
    "facebook",
    "tiktok",
    "kick",
    "twitch",
    "x",
    "telegram",
)
KANAL_ETIKET = {
    "youtube": "YouTube",
    "instagram": "Instagram",
    "facebook": "Facebook",
    "tiktok": "TikTok",
    "kick": "Kick",
    "twitch": "Twitch",
    "x": "X",
    "telegram": "Telegram",
}
PLATFORM_AD = {
    "youtube": "YouTube",
    "instagram": "Instagram",
    "facebook": "Facebook",
    "tiktok": "TikTok",
    "kick": "Kick",
    "twitch": "Twitch",
    "x": "X",
    "twitter": "X",
    "telegram": "Telegram",
}
SITE = "https://hamidocanli.com"
SABIT_CANLI_DUKKAN = "diger"
KOPRU_PLATFORMLARI = {"youtube", "tiktok", "twitch", "kick", "facebook", "instagram"}
YENIDEN_BAGLAN_SANIYE = 8

YAZI_TUTAR_PARCA = (
    r"(?:bir|iki|üç|uc|dört|dort|beş|bes|altı|alti|yedi|sekiz|dokuz|"
    r"on|yirmi|otuz|kırk|kirk|elli|altmış|altmis|yetmiş|yetmis|seksen|doksan|"
    r"yüz|yuz|bin|milyon|\d{1,3}(?:\.\d{3})+|\d+)"
)
YAZI_TUTAR_KALIP = re.compile(
    r"(?i)(?<![0-9a-zçğıöşü])("
    + YAZI_TUTAR_PARCA
    + r"(?:\s+"
    + YAZI_TUTAR_PARCA
    + r")*(?:\s*(?:tl|lira|₺))?)(?![0-9a-zçğıöşü])"
)

REDIS_ANAHTAR = "halic:canli_yayin:durum"
DURDUR_PENCERE = 8.0
DURDUR_SURUYOR = False
DURDUR_AN = 0.0
DURUM_SURUM = 0
DINLEYICI_ANAHTAR = "halic:canli_yayin:dinleyici"
VAPID_ANAHTAR = "halic:canli_yayin:vapid"
PUSH_ANAHTAR = "halic:canli_yayin:push"
TABLO = "canli_yayin_havuz"
PUSH_TABLO = "canli_yayin_push"
SOSYAL_DB_ANAHTAR = "sosyal_havuz"
SOSYAL_REDIS = "halic:canli_yayin:sosyal_havuz"

DINLEYICI_KILIT = threading.RLock()
DINLEYICI_ADLAR = ("youtube", "tiktok", "twitch", "kick", "meta", "instagram", "facebook")
DINLEYICI_DURUM = {ad: "kapali" for ad in DINLEYICI_ADLAR}
DINLEYICI_MESAJ = {ad: "" for ad in DINLEYICI_ADLAR}
DINLEYICI_HEDEF = {ad: "" for ad in DINLEYICI_ADLAR}
DINLEYICI_DUKKAN = {ad: "" for ad in DINLEYICI_ADLAR}
DINLEYICI_DUR = {ad: None for ad in DINLEYICI_ADLAR}
DINLEYICI_IS = {ad: None for ad in DINLEYICI_ADLAR}
DINLEYICI_ISTEMCI = {ad: None for ad in DINLEYICI_ADLAR}
ORK_DEVIR = {}
OLCUM = {"toplam_yorum": 0, "otomatik_pey": 0}
WEBHOOK_SON = {"basarili": False, "zaman": ""}
SON_OLCUM_YAYIN = 0.0

PUSH = {}
PUSH_KILIT = threading.RLock()
VAPID = None

BASLAT_SURUYOR = False
KOMUT_NESLI = 0

RESTREAM_KILIT = threading.RLock()
RESTREAM_ISTEK = False
RESTREAM_HEDEF = ""
RESTREAM_SON_HATA = ""
RESTREAM_BASLIK = ""
RESTREAM_MIME = ""
MUKERRER_YORUM = {}
YORUM_ZAMANLARI = {}

_KISA_ROZET = {
    "web": "WEB",
    "site": "WEB",
    "mezat": "WEB",
    "facebook": "FB",
    "fb": "FB",
    "instagram": "IG",
    "ig": "IG",
    "tiktok": "TT",
    "tt": "TT",
    "youtube": "YT",
    "yt": "YT",
}


def kisa_rozet(platform):
    """Ortak yorum ve pey etiketini kısa koda çevirir."""
    temiz = str(platform or "").strip().strip("[]").strip().lower()
    kok = temiz.split("-")[0].split(":")[0].strip()
    kod = _KISA_ROZET.get(kok) or _KISA_ROZET.get(temiz)
    if not kod:
        if "facebook" in temiz:
            kod = "FB"
        elif "instagram" in temiz:
            kod = "IG"
        elif "tiktok" in temiz:
            kod = "TT"
        elif "youtube" in temiz:
            kod = "YT"
        elif kok in ("web", "site", "mezat", ""):
            kod = "WEB"
        else:
            return "[" + str(platform or "WEB").strip().strip("[]")[:12] + "]"
    return "[" + kod + "]"


def kopya():
    with KILIT:
        return json.loads(json.dumps(BELLEK, ensure_ascii=False))


def durum_surumu_artir():
    global DURUM_SURUM
    DURUM_SURUM += 1
    return DURUM_SURUM


def damgali_anlik():
    surum = durum_surumu_artir()
    veri = json.loads(json.dumps(BELLEK, ensure_ascii=False))
    veri["_surum"] = surum
    return veri


def anlik_bayat_mi(kayit):
    if not isinstance(kayit, dict) or "_surum" not in kayit:
        return True
    try:
        surum = int(kayit.get("_surum"))
    except (TypeError, ValueError):
        return True
    with KILIT:
        return surum < DURUM_SURUM


def dukkan_adi(kod):
    bilgi = dukkanlar.get(kod) or {}
    ad = str(bilgi.get("ad") or "")
    if ad:
        return ad
    if kod == SABIT_CANLI_DUKKAN:
        return "Diğer - Her Şey"
    return str(kod or "")


def guvenli_url(deger):
    adres = str(deger or "").strip()
    if not adres:
        return ""
    if adres.startswith("https://") or adres.startswith("http://"):
        return adres[:500]
    return ""


def sayiya(deger):
    if deger is None:
        return None
    if isinstance(deger, (int, float)):
        sayi = float(deger)
        return sayi if sayi > 0 else None
    rakam = re.sub(r"[^\d]", "", str(deger))
    if not rakam:
        return None
    try:
        sayi = float(rakam)
    except ValueError:
        return None
    return sayi if sayi > 0 else None


def restream_anahtar_temizle(deger):
    """Restream / VDS yayın anahtarı (1500 karaktere kadar)."""
    anahtar = str(deger or "").strip()
    if len(anahtar) < 4 or len(anahtar) > 1500:
        return ""
    if re.search(r"[\s\"'\\]", anahtar) or ".." in anahtar:
        return ""
    return anahtar


def restream_url_ve_anahtar(url, anahtar):
    """Restream, VDS ve özel rtmp/rtmps yayın adresi ile yayın anahtarını çözer."""
    adres = str(url or "").strip()
    temiz_anahtar = restream_anahtar_temizle(anahtar)
    if not adres or ".." in adres:
        return "", temiz_anahtar
    eslesme = re.fullmatch(
        r"(rtmps?)://([a-z0-9.-]+(?::(\d{1,5}))?)(/[^\s\"'\\?#]*)?",
        adres,
        flags=re.IGNORECASE,
    )
    if not eslesme:
        return "", temiz_anahtar
    sema = "rtmps" if eslesme.group(1).lower() == "rtmps" else "rtmp"
    host = eslesme.group(2).lower()
    port_ham = eslesme.group(3)
    if port_ham is not None:
        port_sayi = int(port_ham)
        if port_sayi < 1 or port_sayi > 65535:
            return "", temiz_anahtar
    yol = (eslesme.group(4) or "").rstrip("/")
    restream_eslesme = re.fullmatch(
        r"/live(?:/([^\s\"'\\]{4,1500}))?",
        yol,
        flags=re.IGNORECASE,
    )
    if host == "live.restream.io":
        if not restream_eslesme:
            return "", temiz_anahtar
        yol_anahtar = restream_anahtar_temizle(restream_eslesme.group(1) or "")
        if not temiz_anahtar and yol_anahtar:
            temiz_anahtar = yol_anahtar
        return f"{sema}://live.restream.io/live", temiz_anahtar
    if not temiz_anahtar and yol:
        parcalar = [p for p in yol.split("/") if p]
        if len(parcalar) >= 2:
            aday_anahtar = restream_anahtar_temizle(parcalar[-1])
            if aday_anahtar:
                temiz_anahtar = aday_anahtar
                yol = "/" + "/".join(parcalar[:-1])
    return f"{sema}://{host}{yol}", temiz_anahtar


def restream_hedef(url, anahtar):
    govde, temiz = restream_url_ve_anahtar(url, anahtar)
    if not govde or not temiz:
        return ""
    return govde.rstrip("/") + "/" + temiz


def restream_imza(kayit):
    import hashlib

    if str((kayit or {}).get("aktif_dukkan") or "") != SABIT_CANLI_DUKKAN:
        return ""
    hedef = restream_hedef(
        (kayit or {}).get("restream_rtmp_url"),
        (kayit or {}).get("restream_stream_key"),
    )
    if not hedef:
        return ""
    return hashlib.sha256(hedef.encode("utf-8")).hexdigest()[:16]


"""Meta Graph API, kanal adresi ayrıştırma, webhook güvenlik kapısı ve dinleyici yönlendirme."""

import base64
import hashlib
import hmac
import json
import os
import re
import socket
import ssl
import threading
import time
from urllib.parse import parse_qs, unquote, urlparse

from flask import Response, request

from moduller.sosyal_havuz import durum_deposu as D

_META_SAYFA_KILIT = threading.RLock()
_META_SAYFA_BELLEK = {"imza": "", "zaman": 0.0, "sayfalar": {}, "ig": {}}
_META_SAYFA_OMUR = 900.0
_PASIF_UYARI = set()


def _kisa_durum(metin):
    return " ".join(str(metin or "").split())[:160]


def _sakin_platform_metni(ad, metin):
    ham = _kisa_durum(metin)
    kucuk = ham.casefold()
    if ad == "tiktok" and ("useroffline" in kucuk or "user offline" in kucuk or "çevrimdışı" in kucuk):
        return "Yayın Bekleniyor (Çevrimdışı)"
    if ad in ("facebook", "instagram") and (
        "chrome yok" in kucuk or "chrome bulunamad" in kucuk or "sunucuda chrome yok" in kucuk
    ):
        return "Webhook / Yerel Köprü Hazır"
    return ham


def _hata_ozeti(hata):
    ad = type(hata).__name__
    metin = _kisa_durum(hata)
    birlesik = (ad + " " + metin).lower()
    if "offline" in birlesik or "not online" in birlesik or "is offline" in birlesik:
        return "Yayın şu an kapalı"
    if "no module" in birlesik or "not installed" in birlesik or "modulenotfound" in birlesik:
        return "Gerekli paket kurulu değil"
    return metin or ad[:160]


def _youtube_video_id(*adaylar):
    for ham in adaylar:
        metin = unquote(str(ham or "").strip())
        if not metin:
            continue
        if re.fullmatch(r"[A-Za-z0-9_-]{11}", metin):
            return metin
        try:
            parca = urlparse(metin if "://" in metin else "https://" + metin)
        except ValueError:
            parca = None
        if parca is not None:
            for anahtar in ("v", "vi"):
                for deger in parse_qs(parca.query).get(anahtar) or []:
                    if re.fullmatch(r"[A-Za-z0-9_-]{11}", deger):
                        return deger
            yol = unquote(parca.path or "")
            eslesen_yol = re.search(
                r"/(?:live|embed|shorts|v|e)/([A-Za-z0-9_-]{11})(?:[/?#]|$)",
                yol,
                flags=re.IGNORECASE,
            )
            if eslesen_yol:
                return eslesen_yol.group(1)
            if "youtu.be" in (parca.netloc or "").lower():
                aday = yol.strip("/").split("/")[0]
                if re.fullmatch(r"[A-Za-z0-9_-]{11}", aday):
                    return aday
        eslesen = re.search(
            r"(?:[?&]v=|[?&]vi=|youtu\.be/|youtube\.com/(?:live|embed|shorts|v|e)/)([A-Za-z0-9_-]{11})",
            metin,
            flags=re.IGNORECASE,
        )
        if eslesen:
            return eslesen.group(1)
    return ""


def _youtube_kaynak(deger):
    metin = str(deger or "").strip()
    if not metin:
        return ""
    if not metin.lower().startswith("http"):
        return _youtube_video_id(metin)
    return D.guvenli_url(metin)


def _tiktok_kullanici(ham):
    metin = unquote(str(ham or "").strip())
    if not metin:
        return ""
    metin = metin.split("?")[0].split("#")[0].strip()
    eslesen = re.search(r"tiktok\.com/@([A-Za-z0-9._]{2,32})(?:/|$)", metin, flags=re.IGNORECASE)
    if eslesen:
        return eslesen.group(1)
    sade = metin.rstrip("/").split("/")[0].strip()
    if re.fullmatch(r"@?[A-Za-z0-9._]{2,32}", sade):
        return sade.lstrip("@")
    return ""


def _tiktok_kaynak(deger):
    metin = str(deger or "").strip()
    if not metin:
        return ""
    if metin.lower().startswith("http"):
        return D.guvenli_url(metin)
    return _tiktok_kullanici(metin)


def _profil_kaynak(deger):
    metin = str(deger or "").strip()
    if not metin:
        return ""
    if metin.lower().startswith("http://") or metin.lower().startswith("https://"):
        return D.guvenli_url(metin)
    return metin.lstrip("@")[:120]


def _twitch_kanal(ham):
    metin = unquote(str(ham or "").strip())
    if not metin:
        return ""
    if re.search(r"twitch\.tv/(?:videos|directory|settings)(?:/|$)", metin, flags=re.IGNORECASE):
        return ""
    eslesen = re.search(r"twitch\.tv/([A-Za-z0-9_]{3,25})(?:[/?#]|$)", metin, flags=re.IGNORECASE)
    if eslesen:
        return eslesen.group(1).lower()
    sade = metin.split("?")[0].split("#")[0].rstrip("/").split("/")[-1].strip()
    if re.fullmatch(r"@?[A-Za-z0-9_]{3,25}", sade):
        return sade.lstrip("@").lower()
    return ""


def _twitch_kaynak(deger):
    metin = str(deger or "").strip()
    if not metin:
        return ""
    if metin.lower().startswith("http"):
        return D.guvenli_url(metin)
    return _twitch_kanal(metin)


def _kick_kanal(ham):
    metin = unquote(str(ham or "").strip())
    if not metin:
        return ""
    eslesen = re.search(r"kick\.com/([A-Za-z0-9_\-]{2,25})(?:[/?#]|$)", metin, flags=re.IGNORECASE)
    if eslesen:
        return eslesen.group(1).lower()
    sade = metin.split("?")[0].split("#")[0].rstrip("/").split("/")[-1].strip()
    if re.fullmatch(r"@?[A-Za-z0-9_\-]{2,25}", sade):
        return sade.lstrip("@").lower()
    return ""


def _kick_kaynak(deger):
    metin = str(deger or "").strip()
    if not metin:
        return ""
    if metin.lower().startswith("http"):
        return D.guvenli_url(metin)
    return _kick_kanal(metin)


def _kanallari_temizle(ham):
    temiz = {}
    for anahtar in D.KANALLAR:
        deger = (ham or {}).get(anahtar)
        if deger is None:
            deger = (ham or {}).get(D.KANAL_ETIKET[anahtar])
        if anahtar == "youtube":
            temiz[anahtar] = _youtube_kaynak(deger)
        elif anahtar == "tiktok":
            temiz[anahtar] = _tiktok_kaynak(deger)
        elif anahtar == "twitch":
            temiz[anahtar] = _twitch_kaynak(deger)
        elif anahtar == "kick":
            temiz[anahtar] = _kick_kaynak(deger)
        elif anahtar in ("instagram", "facebook"):
            temiz[anahtar] = _profil_kaynak(deger)
        else:
            temiz[anahtar] = D.guvenli_url(deger or "")
    return temiz


def _kanallar(kayit):
    return _kanallari_temizle((kayit or {}).get("kanallar") or {})


def _hafif_kayit():
    """Salt-okunur kullanım için D.kopya() yerine sığ kopya (JSON dump/load maliyeti yok)."""
    with D.KILIT:
        return dict(D.BELLEK)


def _webhook_adresi(kayit):
    kayitli = D.guvenli_url((kayit or {}).get("webhook_url") or "")
    if kayitli:
        return kayitli
    return D.guvenli_url(os.environ.get("MAKE_N8N_WEBHOOK_URL") or "")


def _webhook_son_yaz(basarili):
    with D.DINLEYICI_KILIT:
        D.WEBHOOK_SON["basarili"] = bool(basarili)
        D.WEBHOOK_SON["zaman"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    _olcum_yayinla(True)


def _webhook_rozet(kayit):
    if not _webhook_adresi(kayit):
        return "kapali"
    with D.DINLEYICI_KILIT:
        return "aktif" if bool(D.WEBHOOK_SON.get("basarili")) else "kapali"


def _meta_not(metin, bagli):
    with D.DINLEYICI_KILIT:
        D.DINLEYICI_DURUM["meta"] = "bagli" if bagli else "kapali"
        D.DINLEYICI_MESAJ["meta"] = _kisa_durum(metin) if bagli else ""
    _olcum_yayinla(True)


def _yerel_istek_mi():
    try:
        deger = str(request.remote_addr or "").strip().lower()
    except Exception:
        return False
    if deger.startswith("::ffff:"):
        deger = deger[7:]
    return deger in ("127.0.0.1", "::1", "localhost")


def _sabit_esit_metin(gelen, beklenen):
    a = str(gelen or "").strip().encode("utf-8")
    b = str(beklenen or "").strip().encode("utf-8")
    if not a or not b or len(a) != len(b):
        return False
    return hmac.compare_digest(a, b)


def _webhook_anahtarlari():
    bulunan = []
    for ad in (
        "WEBHOOK_SECRET",
        "META_WEBHOOK_VERIFY_TOKEN",
        "ENTEGRASYON_TOKEN",
        "MAKE_N8N_TOKEN",
        "WEBHOOK_VERIFY_TOKEN",
    ):
        deger = (os.environ.get(ad) or "").strip()
        if deger and deger not in bulunan:
            bulunan.append(deger)
    return bulunan


def _meta_imza_gecerli():
    secret = (os.environ.get("META_APP_SECRET") or os.environ.get("FACEBOOK_APP_SECRET") or "").strip()
    imza = str(request.headers.get("X-Hub-Signature-256") or "").strip()
    if not secret or not imza.startswith("sha256="):
        return False
    beklenen = "sha256=" + hmac.new(
        secret.encode("utf-8"),
        request.get_data(cache=True) or b"",
        hashlib.sha256,
    ).hexdigest()
    if len(beklenen) != len(imza):
        return False
    return hmac.compare_digest(beklenen, imza)


def _webhook_anahtari_gecerli(veri=None):
    if _meta_imza_gecerli():
        return True
    anahtarlar = _webhook_anahtarlari()
    if not anahtarlar:
        return False
    govde = veri if isinstance(veri, dict) else {}
    adaylar = [
        request.headers.get("X-Webhook-Secret"),
        request.headers.get("X-Entegrasyon-Token"),
        request.headers.get("X-Mezat-Key"),
        request.headers.get("X-Webhook-Token"),
        request.headers.get("X-Make-Apikey"),
        request.args.get("hub.verify_token"),
        request.args.get("token"),
        govde.get("token"),
        govde.get("verify_token"),
        govde.get("hub.verify_token"),
    ]
    for aday in adaylar:
        for beklenen in anahtarlar:
            if _sabit_esit_metin(aday, beklenen):
                return True
    return False


def _meta_kanal_aktif():
    with D.DINLEYICI_KILIT:
        if D.DINLEYICI_DURUM.get("instagram") == "bagli":
            return True
        if D.DINLEYICI_DURUM.get("facebook") == "bagli":
            return True
        if D.DINLEYICI_DURUM.get("meta") == "bagli":
            mesaj = D.DINLEYICI_MESAJ.get("meta") or ""
            if mesaj and mesaj != "Son yorum alındı":
                return True
    kayit = _hafif_kayit()
    if not str(kayit.get("aktif_dukkan") or ""):
        return False
    kanallar = _kanallar(kayit)
    return bool(str(kanallar.get("instagram") or "").strip() or str(kanallar.get("facebook") or "").strip())


def webhook_kabul(veri=None):
    try:
        if D.kopru_kabul is not None and D.kopru_kabul():
            return True
    except Exception as hata:
        print(f"[CANLI YAYIN] kopru kabul atlandi: {hata}", flush=True)
    govde = veri if isinstance(veri, dict) else {}
    return _webhook_anahtari_gecerli(govde)


def _meta_sir_sunuldu_mu(veri=None):
    govde = veri if isinstance(veri, dict) else {}
    adaylar = (
        request.headers.get("X-Webhook-Secret"),
        request.headers.get("X-Entegrasyon-Token"),
        request.headers.get("X-Mezat-Key"),
        request.headers.get("X-Webhook-Token"),
        request.headers.get("X-Make-Apikey"),
        request.args.get("hub.verify_token"),
        request.args.get("token"),
        govde.get("token"),
        govde.get("verify_token"),
        govde.get("hub.verify_token"),
    )
    return any(str(aday or "").strip() for aday in adaylar)


def _meta_post_kabul():
    veri = request.get_json(silent=True) or {}
    if webhook_kabul(veri):
        return True
    # Meta özel başlık gönderemez. İmza sırrı (META_APP_SECRET) hiç tanımlı değilse,
    # yanlış bir sır sunulmamışsa ve yorum kanalı açıksa kabul edilir.
    if (os.environ.get("META_APP_SECRET") or os.environ.get("FACEBOOK_APP_SECRET") or "").strip():
        return False
    if _meta_sir_sunuldu_mu(veri):
        return False
    return bool(_meta_kanal_aktif())


def _meta_ping_challenge(veri):
    if not isinstance(veri, dict):
        return None
    challenge = veri.get("challenge")
    if challenge is None:
        challenge = veri.get("hub.challenge")
    if challenge is None and isinstance(veri.get("hub"), dict):
        challenge = veri.get("hub").get("challenge")
    if challenge is None:
        return None
    metin = str(challenge).strip()
    return metin or None


def _meta_dogrulama_yaniti():
    mode = str(request.args.get("hub.mode") or "")
    token = str(request.args.get("hub.verify_token") or "")
    challenge = str(request.args.get("hub.challenge") or "")
    if mode == "subscribe" and challenge and any(_sabit_esit_metin(token, b) for b in _webhook_anahtarlari()):
        return Response(challenge, mimetype="text/plain")
    return Response("forbidden", status=403, mimetype="text/plain")


def _meta_platform(ham):
    temiz = str(ham or "").strip().lower()
    if temiz in ("ig", "insta", "instagram"):
        return "instagram"
    if temiz in ("fb", "facebook"):
        return "facebook"
    return ""


def _meta_hedef_oda_ayrintili(satir):
    """(havuzda kayıtlı mı, hedef oda) döndürür. Kayıtlı hesabın odası çözülemezse oda boş gelir."""
    hesap = str((satir or {}).get("hesap_kodu") or "").strip()
    if not hesap:
        return False, ""
    try:
        from moduller.sosyal_havuz.sosyal_kopru import hesap_hedef_odasi, hesap_kayitli_mi

        platform = (satir or {}).get("platform") or ""
        oda = str(hesap_hedef_odasi(hesap, platform) or "")
        return (bool(oda) or bool(hesap_kayitli_mi(hesap))), oda
    except Exception as hata:
        print(f"[CANLI YAYIN] meta oda eslesmedi: {hata}", flush=True)
        return False, ""


def _meta_hedef_oda(satir):
    return _meta_hedef_oda_ayrintili(satir)[1]


def _meta_duz_satir(veri):
    metin = veri.get("mesaj") or veri.get("message") or veri.get("comment") or ""
    if not str(metin or "").strip():
        return None
    platform = _meta_platform(veri.get("platform") or veri.get("kaynak"))
    if not platform:
        return None
    return {
        "platform": platform,
        "kullanici": veri.get("kullanici") or veri.get("username") or veri.get("user") or "",
        "mesaj": metin,
        "hesap_kodu": veri.get("hesap_kodu") or veri.get("page_id") or veri.get("entry_id") or "",
    }


def _meta_alan_platformu(alan):
    temiz = str(alan or "").strip().lower()
    if temiz in ("comments", "live_comments", "mentions"):
        return "instagram"
    if temiz in ("feed", "live_videos"):
        return "facebook"
    return ""


def _meta_deger_satiri(value, nesne, sayfa, alan=""):
    """`value` nesnesinden tek yorum satırı çıkarır. Yorum yoksa None."""
    if not isinstance(value, dict):
        return None
    metin = value.get("message") or value.get("text") or value.get("comment") or ""
    if isinstance(metin, dict):
        metin = metin.get("message") or metin.get("text") or ""
    if not str(metin or "").strip():
        return None
    gonderen = value.get("from") if isinstance(value.get("from"), dict) else {}
    platform = (
        _meta_platform(value.get("platform") or value.get("item"))
        or nesne
        or _meta_alan_platformu(alan)
        or "facebook"
    )
    return {
        "platform": platform,
        "kullanici": gonderen.get("username") or gonderen.get("name") or value.get("username") or platform,
        "mesaj": metin,
        "hesap_kodu": sayfa or str(value.get("page_id") or "").strip(),
    }


def _meta_satirlari(veri):
    # Kök dizi: her öğe ayrı payload gibi işlenir.
    if isinstance(veri, list):
        toplam = []
        for oge in veri[:50]:
            if isinstance(oge, dict):
                toplam.extend(_meta_satirlari(oge))
        return toplam
    if not isinstance(veri, dict):
        return []
    duz = _meta_duz_satir(veri)
    if duz:
        return [duz]
    nesne = _meta_platform(veri.get("object"))
    kok_sayfa = str(veri.get("hesap_kodu") or veri.get("page_id") or veri.get("entry_id") or "").strip()
    satirlar = []

    def _ekle(value, sayfa, alan):
        satir = _meta_deger_satiri(value, nesne, sayfa or kok_sayfa, alan)
        if satir:
            satirlar.append(satir)

    # Kök: {"field": ..., "value": {...}} ve {"changes": [...]}
    if isinstance(veri.get("value"), dict):
        _ekle(veri.get("value"), "", veri.get("field"))
    for change in veri.get("changes") or []:
        if isinstance(change, dict):
            _ekle(change.get("value"), "", change.get("field"))
    for entry in veri.get("entry") or []:
        if not isinstance(entry, dict):
            continue
        sayfa = str(entry.get("id") or "").strip()
        # Entry üzerinde doğrudan field/value
        if isinstance(entry.get("value"), dict):
            _ekle(entry.get("value"), sayfa, entry.get("field"))
        for change in entry.get("changes") or []:
            if isinstance(change, dict):
                _ekle(change.get("value"), sayfa, change.get("field"))
    return satirlar


def meta_erisim_tokeni():
    return (os.environ.get("META_ACCESS_TOKEN") or os.environ.get("META_SYSTEM_USER_TOKEN") or "").strip()


def _meta_graph_ham(yol, parametre, token):
    if not token:
        return None
    try:
        from urllib.parse import urlencode
        from urllib.request import Request, urlopen

        sorgu = dict(parametre or {})
        sorgu["access_token"] = token
        adres = "https://graph.facebook.com/v21.0/" + str(yol or "").lstrip("/")
        istek = Request(adres + "?" + urlencode(sorgu), headers={"Accept": "application/json"})
        with urlopen(istek, timeout=8) as yanit:
            ham = yanit.read().decode("utf-8", "replace")
        veri = json.loads(ham) if ham else None
        if not isinstance(veri, dict) or veri.get("error"):
            return None
        return veri
    except Exception as hata:
        print(f"[CANLI YAYIN] meta graph atlandi: {hata}", flush=True)
        return None


def _meta_ig_kodu(hesap):
    ig = (hesap or {}).get("instagram_business_account")
    if isinstance(ig, dict):
        return str(ig.get("id") or "").strip()
    if isinstance(ig, str):
        return ig.strip()
    return ""


def _meta_sayfalari_cek(token):
    sayfalar = {}
    ig_indeks = {}
    imlec = ""
    for _tur in range(20):
        sorgu = {"fields": "id,name,access_token,instagram_business_account", "limit": "100"}
        if imlec:
            sorgu["after"] = imlec
        veri = _meta_graph_ham("me/accounts", sorgu, token)
        if not isinstance(veri, dict):
            if sayfalar:
                break
            return None
        for oge in veri.get("data") or []:
            if not isinstance(oge, dict):
                continue
            kod = str(oge.get("id") or "").strip()
            anahtar = str(oge.get("access_token") or "").strip()
            if not kod or not anahtar:
                continue
            ig = _meta_ig_kodu(oge)
            sayfalar[kod] = {
                "id": kod,
                "name": str(oge.get("name") or "").strip(),
                "access_token": anahtar,
                "instagram_business_id": ig,
            }
            if ig:
                ig_indeks[ig] = kod
        paging = veri.get("paging") if isinstance(veri.get("paging"), dict) else {}
        imlecler = paging.get("cursors") if isinstance(paging.get("cursors"), dict) else {}
        sonraki = str(imlecler.get("after") or "").strip() if paging.get("next") else ""
        if not sonraki or sonraki == imlec:
            break
        imlec = sonraki
    return sayfalar, ig_indeks


def _meta_sayfa_bellegi():
    token = meta_erisim_tokeni()
    if not token:
        return {}, {}
    simdi = time.time()
    with _META_SAYFA_KILIT:
        bellek = _META_SAYFA_BELLEK
        taze = (
            bellek.get("imza") == token
            and bellek.get("sayfalar")
            and (simdi - float(bellek.get("zaman") or 0)) < _META_SAYFA_OMUR
        )
        if taze:
            return bellek["sayfalar"], bellek["ig"]
        paket = _meta_sayfalari_cek(token)
        if paket is None:
            if bellek.get("imza") == token and bellek.get("sayfalar"):
                return bellek["sayfalar"], bellek["ig"]
            return {}, {}
        sayfalar, ig_indeks = paket
        bellek["imza"] = token
        bellek["zaman"] = simdi
        bellek["sayfalar"] = sayfalar
        bellek["ig"] = ig_indeks
        return sayfalar, ig_indeks


def _meta_sayfa_kaydi(hesap_kodu):
    kod = str(hesap_kodu or "").strip().lstrip("@")
    if not kod:
        return None
    sayfalar, ig_indeks = _meta_sayfa_bellegi()
    kayit = sayfalar.get(kod)
    if kayit:
        return kayit
    sayfa = ig_indeks.get(kod)
    if sayfa:
        return sayfalar.get(sayfa)
    return None


def meta_sayfa_tokeni(hesap_kodu):
    kayit = _meta_sayfa_kaydi(hesap_kodu)
    return str(kayit.get("access_token") or "").strip() if kayit else ""


def _meta_istek_tokeni(yol, hesap_kodu=None):
    kod = str(hesap_kodu or "").strip().lstrip("@")
    if not kod:
        parca = str(yol or "").strip().lstrip("/").split("/", 1)[0]
        if parca and parca != "me":
            kod = parca
    if not kod or kod == "me":
        return meta_erisim_tokeni()
    return meta_sayfa_tokeni(kod)


def _meta_graph_oku(yol, parametre=None, hesap_kodu=None):
    token = _meta_istek_tokeni(yol, hesap_kodu)
    return _meta_graph_ham(yol, parametre, token) if token else None


def meta_hesap_dogrula(hesap_kodu):
    kod = str(hesap_kodu or "").strip().lstrip("@")
    if not kod or not meta_erisim_tokeni() or not meta_sayfa_tokeni(kod):
        return None
    return _meta_graph_oku(kod, {"fields": "id,name,username"}, kod)


def meta_yorumlari_cek(hesap_kodu, limit=20):
    kod = str(hesap_kodu or "").strip().lstrip("@")
    if not kod or not meta_erisim_tokeni() or not meta_sayfa_tokeni(kod):
        return []
    try:
        sinir = max(1, min(int(limit or 20), 50))
    except (TypeError, ValueError):
        sinir = 20
    veri = _meta_graph_oku(
        kod + "/comments",
        {"fields": "id,message,text,from,created_time", "limit": str(sinir)},
        kod,
    )
    if not isinstance(veri, dict):
        veri = _meta_graph_oku(
            kod + "/feed",
            {"fields": "id,message,comments.limit(5){message,from,created_time}", "limit": "5"},
            kod,
        )
    if not isinstance(veri, dict):
        return []
    ham = veri.get("data") if isinstance(veri.get("data"), list) else []
    satirlar = []
    for oge in ham:
        if not isinstance(oge, dict):
            continue
        if not str(oge.get("message") or oge.get("text") or "").strip() and isinstance(oge.get("comments"), dict):
            for alt in oge.get("comments").get("data") or []:
                if isinstance(alt, dict):
                    satirlar.append(alt)
            continue
        satirlar.append(oge)
    return satirlar[:sinir]


def _dinleyici_anlik():
    with D.DINLEYICI_KILIT:
        return {
            "youtube": D.DINLEYICI_DURUM.get("youtube") or "kapali",
            "tiktok": D.DINLEYICI_DURUM.get("tiktok") or "kapali",
            "twitch": D.DINLEYICI_DURUM.get("twitch") or "kapali",
            "kick": D.DINLEYICI_DURUM.get("kick") or "kapali",
            "meta": D.DINLEYICI_DURUM.get("meta") or "kapali",
            "instagram": D.DINLEYICI_DURUM.get("instagram") or "kapali",
            "facebook": D.DINLEYICI_DURUM.get("facebook") or "kapali",
            "youtube_mesaj": D.DINLEYICI_MESAJ.get("youtube") or "",
            "tiktok_mesaj": _sakin_platform_metni("tiktok", D.DINLEYICI_MESAJ.get("tiktok") or ""),
            "twitch_mesaj": D.DINLEYICI_MESAJ.get("twitch") or "",
            "kick_mesaj": D.DINLEYICI_MESAJ.get("kick") or "",
            "meta_mesaj": D.DINLEYICI_MESAJ.get("meta") or "",
            "instagram_mesaj": _sakin_platform_metni("instagram", D.DINLEYICI_MESAJ.get("instagram") or ""),
            "facebook_mesaj": _sakin_platform_metni("facebook", D.DINLEYICI_MESAJ.get("facebook") or ""),
            "toplam_yorum": int(D.OLCUM.get("toplam_yorum") or 0),
            "otomatik_pey": int(D.OLCUM.get("otomatik_pey") or 0),
        }


_KISA_ONBELLEK = {}
_KISA_ONBELLEK_KILIT = threading.Lock()


def _kisa_onbellek(anahtar, saniye, uretici):
    """Sık durum sorgularında aynı DB/dosya okumasını birkaç saniye bellekte tutar."""
    simdi = time.time()
    with _KISA_ONBELLEK_KILIT:
        kayit = _KISA_ONBELLEK.get(anahtar)
        if kayit is not None and simdi - kayit[0] < saniye:
            return kayit[1]
    deger = uretici()
    with _KISA_ONBELLEK_KILIT:
        _KISA_ONBELLEK[anahtar] = (time.time(), deger)
    return deger


def _orkestrator_platform_durumu(ad):
    ork = _orkestrator_al()
    if ork is None:
        return None
    try:
        kayit = _kisa_onbellek("ork_hedef", 2.0, ork._hedefleri_oku)
        kart = ork._kart(ad, kayit)
        durum = str((kart or {}).get("durum") or "kapali").strip().lower()
        if durum in ("bagli", "baglaniyor", "kapali", "hata"):
            return "kapali" if durum == "hata" else durum
    except Exception:
        pass
    return None


def _dinleyici_ozet(kayit=None):
    from moduller.sosyal_havuz.kalici_depo_ve_push import _push_sayisi

    if kayit is None:
        kayit = _hafif_kayit()
    anlik = _dinleyici_anlik()

    try:
        from moduller.sosyal_havuz.sosyal_kopru import aktif_kopru_ozeti

        kopru_ozet = _kisa_onbellek("kopru_ozet", 2.0, aktif_kopru_ozeti)
    except Exception:
        kopru_ozet = {}

    with D.DINLEYICI_KILIT:
        ork_devir = dict(D.ORK_DEVIR)

    def _durum(ad):
        deger = str(anlik.get(ad) or "kapali").strip().lower()
        if ad in ork_devir or deger in ("bagli", "baglaniyor"):
            ork_durum = _orkestrator_platform_durumu(ad)
            if ork_durum in ("bagli", "baglaniyor"):
                return ork_durum
            if ad in ork_devir:
                return ork_durum or "kapali"
        if deger == "bagli":
            isci = D.DINLEYICI_IS.get(ad)
            if isci is not None and getattr(isci, "is_alive", lambda: False)():
                return "bagli"
            return "kapali"
        if deger == "baglaniyor":
            return "baglaniyor"
        return "kapali"

    meta_durum = "bagli" if str(anlik.get("meta") or "") == "bagli" else "kapali"

    return {
        "pytchat": D.PYTCHAT_VAR,
        "tiktoklive": D.TIKTOK_VAR,
        "youtube": _durum("youtube"),
        "tiktok": _durum("tiktok"),
        "twitch": _durum("twitch"),
        "kick": _durum("kick"),
        "meta": meta_durum,
        "instagram": _durum("instagram"),
        "facebook": _durum("facebook"),
        "youtube_mesaj": anlik.get("youtube_mesaj") or "",
        "tiktok_mesaj": anlik.get("tiktok_mesaj") or "",
        "twitch_mesaj": anlik.get("twitch_mesaj") or "",
        "kick_mesaj": anlik.get("kick_mesaj") or "",
        "meta_mesaj": anlik.get("meta_mesaj") or "",
        "instagram_mesaj": anlik.get("instagram_mesaj") or "",
        "facebook_mesaj": anlik.get("facebook_mesaj") or "",
        "coklu_sayfalar": kopru_ozet.get("sayilar") or {},
        "webhook": _webhook_rozet(kayit),
        "push_abone": _kisa_onbellek("push_sayisi", 5.0, _push_sayisi),
        "toplam_yorum": anlik["toplam_yorum"],
        "otomatik_pey": anlik["otomatik_pey"],
    }


def _dinleyici_kalici():
    from moduller.sosyal_havuz.kalici_depo_ve_push import _db_satir_yaz

    anlik = _dinleyici_anlik()
    if D.REDIS is not None:
        try:
            D.REDIS.set(D.DINLEYICI_ANAHTAR, json.dumps(anlik, ensure_ascii=False))
        except Exception as hata:
            print(f"[CANLI YAYIN] dinleyici redis: {hata}", flush=True)
    try:
        import gevent

        gevent.sleep(0)
    except Exception:
        pass
    if D.app is None or D.db is None:
        return
    with D.app.app_context():
        try:
            _db_satir_yaz("dinleyici", anlik)
        except Exception as hata:
            print(f"[CANLI YAYIN] dinleyici veritabani: {hata}", flush=True)
            try:
                D.db.session.rollback()
            except Exception:
                pass


def _olcum_yayinla(zorla):
    simdi = time.time()
    if not zorla and simdi - D.SON_OLCUM_YAYIN < 1.5:
        return
    D.SON_OLCUM_YAYIN = simdi
    if D.socketio is None:
        return
    try:
        D.socketio.emit("canli_havuz_olcum", _dinleyici_ozet())
    except Exception as hata:
        print(f"[CANLI YAYIN] olcum yayini: {hata}", flush=True)


_OLCUM_KALICI_AN = 0.0
_OLCUM_KALICI_BEKLIYOR = False
_OLCUM_KALICI_ARALIK = 3.0


def _olcum_kalici_yaz_gecikmeli():
    global _OLCUM_KALICI_AN, _OLCUM_KALICI_BEKLIYOR
    _OLCUM_KALICI_BEKLIYOR = False
    _OLCUM_KALICI_AN = time.time()
    try:
        _dinleyici_kalici()
    except Exception as hata:
        print(f"[CANLI YAYIN] olcum kalici yazim: {hata}", flush=True)


def _olcum_kalici_hafif():
    """Yorum başına DB/Redis yazmaz. En fazla 3 sn'de bir yazar, aradaki son değer tek seferlik gecikmeli yazılır."""
    global _OLCUM_KALICI_AN, _OLCUM_KALICI_BEKLIYOR
    simdi = time.time()
    kalan = _OLCUM_KALICI_ARALIK - (simdi - _OLCUM_KALICI_AN)
    if kalan <= 0:
        _OLCUM_KALICI_AN = simdi
        _dinleyici_kalici()
        return
    if _OLCUM_KALICI_BEKLIYOR:
        return
    _OLCUM_KALICI_BEKLIYOR = True
    try:
        import gevent

        gevent.spawn_later(kalan, _olcum_kalici_yaz_gecikmeli)
    except Exception:
        timer = threading.Timer(kalan, _olcum_kalici_yaz_gecikmeli)
        timer.daemon = True
        timer.start()


def _olcum_artir(pey):
    with D.DINLEYICI_KILIT:
        D.OLCUM["toplam_yorum"] = int(D.OLCUM.get("toplam_yorum") or 0) + 1
        if pey:
            D.OLCUM["otomatik_pey"] = int(D.OLCUM.get("otomatik_pey") or 0) + 1
    _olcum_kalici_hafif()
    _olcum_yayinla(False)


def _olcum_sifirla():
    with D.DINLEYICI_KILIT:
        D.OLCUM["toplam_yorum"] = 0
        D.OLCUM["otomatik_pey"] = 0
    _dinleyici_kalici()
    _olcum_yayinla(True)


def _olcum_yukle():
    from moduller.sosyal_havuz.kalici_depo_ve_push import _db_oku, _redis_json

    veri = _redis_json(D.DINLEYICI_ANAHTAR)
    if not isinstance(veri, dict) and D.app is not None and D.db is not None:
        with D.app.app_context():
            try:
                veri = _db_oku("dinleyici")
            except Exception:
                veri = None
    if not isinstance(veri, dict):
        return
    with D.DINLEYICI_KILIT:
        D.OLCUM["toplam_yorum"] = int(veri.get("toplam_yorum") or 0)
        D.OLCUM["otomatik_pey"] = int(veri.get("otomatik_pey") or 0)


def _dinleyici_durum_yaz(ad, durum):
    with D.DINLEYICI_KILIT:
        bagli = durum == "bagli"
        D.DINLEYICI_DURUM[ad] = "bagli" if bagli else "kapali"
        if bagli:
            D.DINLEYICI_MESAJ[ad] = "Sohbet bağlı"
    _dinleyici_kalici()
    _olcum_yayinla(True)


def _dinleyici_mesaj_yaz(ad, metin, hedef=None):
    kisa = _kisa_durum(metin)
    with D.DINLEYICI_KILIT:
        if hedef is not None and (D.DINLEYICI_HEDEF.get(ad) or "") != hedef:
            return
        D.DINLEYICI_MESAJ[ad] = kisa
        D.DINLEYICI_DURUM[ad] = "kapali"
    if kisa:
        print(f"[CANLI YAYIN] {ad}: {kisa}", flush=True)
    _dinleyici_kalici()
    _olcum_yayinla(True)


def _istemci_kapat(client):
    if client is None:
        return
    for ad in ("stop", "disconnect", "close"):
        fn = getattr(client, ad, None)
        if not callable(fn):
            continue
        try:
            sonuc = fn()
        except Exception:
            continue
        if hasattr(sonuc, "__await__"):
            try:
                import asyncio

                loop = getattr(client, "loop", None)
                if loop is not None and loop.is_running():
                    asyncio.run_coroutine_threadsafe(sonuc, loop)
                else:
                    sonuc.close()
            except Exception:
                try:
                    sonuc.close()
                except Exception:
                    pass
        return


def _dinleyici_yenile(ad, hedef, dukkan, fn):
    eski_istemci = None
    baslatilacak = None
    with D.DINLEYICI_KILIT:
        eski_dur = D.DINLEYICI_DUR.get(ad)
        eski_isci = D.DINLEYICI_IS.get(ad)
        ayni = (
            bool(hedef)
            and D.DINLEYICI_HEDEF.get(ad) == hedef
            and D.DINLEYICI_DUKKAN.get(ad) == dukkan
            and eski_isci is not None
            and getattr(eski_isci, "is_alive", lambda: False)()
        )
        if ayni:
            return
        if eski_dur is not None:
            eski_dur.set()
        eski_istemci = D.DINLEYICI_ISTEMCI.get(ad)
        D.DINLEYICI_HEDEF[ad] = hedef or ""
        D.DINLEYICI_DUKKAN[ad] = dukkan or ""
        if not hedef or fn is None:
            D.DINLEYICI_DURUM[ad] = "kapali"
            D.DINLEYICI_MESAJ[ad] = ""
            D.DINLEYICI_IS[ad] = None
            D.DINLEYICI_DUR[ad] = None
        else:
            dur = threading.Event()
            D.DINLEYICI_DUR[ad] = dur
            D.DINLEYICI_DURUM[ad] = "kapali"
            D.DINLEYICI_MESAJ[ad] = "Bağlanıyor"

            def govde(hedef=hedef, dukkan=dukkan, dur=dur, fn=fn, ad=ad):
                try:
                    fn(hedef, dukkan, dur)
                except Exception as hata:
                    _dinleyici_mesaj_yaz(ad, _hata_ozeti(hata), hedef)
                finally:
                    yayinla = False
                    with D.DINLEYICI_KILIT:
                        if D.DINLEYICI_HEDEF.get(ad) == hedef and D.DINLEYICI_DUR.get(ad) is dur:
                            if D.DINLEYICI_DURUM.get(ad) == "bagli":
                                D.DINLEYICI_DURUM[ad] = "kapali"
                                if (D.DINLEYICI_MESAJ.get(ad) or "") == "Sohbet bağlı":
                                    D.DINLEYICI_MESAJ[ad] = "Dinleyici kapandı"
                                yayinla = True
                            else:
                                D.DINLEYICI_DURUM[ad] = "kapali"
                    _dinleyici_kalici()
                    if yayinla:
                        _olcum_yayinla(zorla=True)

            isci = threading.Thread(target=govde, name="canli-" + ad, daemon=True)
            D.DINLEYICI_IS[ad] = isci
            baslatilacak = isci
    if eski_istemci is not None:
        _istemci_kapat(eski_istemci)
    if baslatilacak is not None:
        baslatilacak.start()
    _dinleyici_kalici()


def _orkestrator_adaylari(kayit):
    kanallar = _kanallar(kayit)
    yt_ham = str(kanallar.get("youtube") or "")
    tt_ham = str(kanallar.get("tiktok") or "")
    tw_ham = str(kanallar.get("twitch") or "")
    kk_ham = str(kanallar.get("kick") or "")
    ig_ham = str(kanallar.get("instagram") or "")
    fb_ham = str(kanallar.get("facebook") or "")
    return (
        ("youtube", _youtube_video_id(yt_ham, kayit.get("yayin_url") or ""), yt_ham or str(kayit.get("yayin_url") or ""), "YouTube video kimliği ayıklanamadı"),
        ("tiktok", _tiktok_kullanici(tt_ham), tt_ham, "TikTok kullanıcı adı ayıklanamadı"),
        ("twitch", _twitch_kanal(tw_ham), tw_ham, "Twitch kullanıcı adı ayıklanamadı"),
        ("kick", _kick_kanal(kk_ham), kk_ham, "Kick kullanıcı adı ayıklanamadı"),
        ("instagram", _profil_kaynak(ig_ham), ig_ham, "Instagram kullanıcı adı veya yayın adresi ayıklanamadı"),
        ("facebook", _profil_kaynak(fb_ham), fb_ham, "Facebook kullanıcı adı veya yayın adresi ayıklanamadı"),
    )


def _orkestrator_al():
    try:
        from moduller.sosyal_havuz import orkestrator

        return orkestrator
    except Exception as hata:
        print(f"[CANLI YAYIN] orkestrator acilamadi: {hata}", flush=True)
        return None


def _orkestrator_birak(sahip):
    if not sahip:
        return
    orkestrator = _orkestrator_al()
    if orkestrator is None:
        return
    for ad, hedef in sahip.items():
        try:
            orkestrator.hedefi_birak(ad, hedef)
        except Exception as hata:
            print(f"[CANLI YAYIN] {ad} orkestrator: {hata}", flush=True)


def _orkestrator_not(ad, metin, bagli=False, durum=None):
    _dinleyici_mesaj_yaz(ad, metin)
    hedef_durum = str(durum or ("bagli" if bagli else "kapali")).strip().lower()
    if hedef_durum not in ("bagli", "baglaniyor", "kapali"):
        hedef_durum = "bagli" if bagli else "kapali"
    if hedef_durum == "kapali":
        return
    with D.DINLEYICI_KILIT:
        D.DINLEYICI_DURUM[ad] = hedef_durum
    _olcum_yayinla(zorla=True)


def _komut_guncel(nesil):
    with D.KILIT:
        return int(D.KOMUT_NESLI) == int(nesil or 0)


def _kisa_nefes(saniye):
    try:
        import gevent

        if type(gevent.getcurrent()).__name__ == "Greenlet":
            gevent.sleep(saniye)
            return
    except Exception:
        pass
    time.sleep(saniye)


def _orkestratore_devret(kayit, nesil=None):
    orkestrator = _orkestrator_al()
    with D.DINLEYICI_KILIT:
        eski = dict(D.ORK_DEVIR)
    yeni = {}
    birak = {}
    for ad, hedef, ham, hata_metin in _orkestrator_adaylari(kayit):
        if nesil is not None and not _komut_guncel(nesil):
            return
        _kisa_nefes(0.05)
        if nesil is not None and not _komut_guncel(nesil):
            return
        _dinleyici_yenile(ad, "", "", None)
        onceki = eski.get(ad) or ""
        if not hedef:
            if onceki:
                birak[ad] = onceki
            if str(ham or "").strip():
                _orkestrator_not(ad, hata_metin)
            continue
        if orkestrator is None:
            _orkestrator_not(ad, "Orkestratör açılamadı")
            continue
        if onceki and onceki != hedef:
            _orkestrator_birak({ad: onceki})
        if nesil is not None and not _komut_guncel(nesil):
            return
        try:
            durum, _mesaj = orkestrator.bos_slotu_doldur(ad, hedef)
        except Exception as hata:
            print(f"[CANLI YAYIN] {ad} orkestrator: {hata}", flush=True)
            _orkestrator_not(ad, "Orkestratör açılamadı")
            continue
        if durum in ("baglaniyor", "bagli"):
            not_metni = "Orkestratör dinliyor" if durum == "bagli" else "Orkestratör bağlanıyor"
            _orkestrator_not(ad, not_metni, bagli=(durum == "bagli"), durum=durum)
            if durum == "baglaniyor" or onceki == hedef:
                yeni[ad] = hedef
        elif durum == "dolu":
            _orkestrator_not(ad, "Orkestratör başka hesabı dinliyor")
        else:
            _orkestrator_not(ad, "Orkestratör açılamadı")
    with D.DINLEYICI_KILIT:
        D.ORK_DEVIR.clear()
        D.ORK_DEVIR.update(yeni)
    _orkestrator_birak(birak)


def platform_dinleyici_baslat(kayit=None, nesil=None):
    if nesil is not None and not _komut_guncel(nesil):
        return _dinleyici_ozet(kayit or _hafif_kayit())
    kayit = kayit or _hafif_kayit()
    kod = str(kayit.get("aktif_dukkan") or "")
    if not kod:
        platform_dinleyici_durdur(nesil)
        return _dinleyici_ozet(kayit)
    _orkestratore_devret(kayit, nesil)
    if nesil is not None and not _komut_guncel(nesil):
        return _dinleyici_ozet(kayit)
    _meta_not("Yorum ucu açık", True)
    return _dinleyici_ozet(kayit)


def platform_dinleyici_durdur(nesil=None):
    if nesil is not None and not _komut_guncel(nesil):
        return
    with D.DINLEYICI_KILIT:
        sahip = dict(D.ORK_DEVIR)
        D.ORK_DEVIR.clear()
    for p in ("youtube", "tiktok", "twitch", "kick", "instagram", "facebook"):
        _dinleyici_yenile(p, "", "", None)
    _orkestrator_birak(sahip)
    # Havuz hesaplarından (sosyal_kanallar) açılmış işçi/Chrome'lar da yayın kapanınca temiz kapansın.
    ork = _orkestrator_al()
    if ork is not None:
        try:
            ork.yayin_kapandi_temizle()
        except Exception as hata:
            print(f"[CANLI YAYIN] orkestrator temizligi: {hata}", flush=True)
    _meta_not("", False)


def _tarayici_kopru_dongu(ad, alt_modul, hedef, _dukkan, dur):
    try:
        if alt_modul == "instagram_bridge":
            from moduller.sosyal_havuz import instagram_bridge as modul
        elif alt_modul == "facebook_bridge":
            from moduller.sosyal_havuz import facebook_bridge as modul
        else:
            modul = __import__(alt_modul)
    except Exception as hata:
        _dinleyici_mesaj_yaz(ad, "Köprü yüklenemedi: " + _hata_ozeti(hata), hedef)
        return

    def _hazir():
        _dinleyici_durum_yaz(ad, "bagli")

    try:
        baglandi = modul.start_listening(modul.konsol_ve_sunucu_test, hedef=hedef, dur=dur, hazir=_hazir)
    except Exception as hata:
        _dinleyici_mesaj_yaz(ad, _hata_ozeti(hata), hedef)
        return
    if baglandi is False and not (dur is not None and dur.is_set()):
        _dinleyici_mesaj_yaz(ad, "İzole Chrome kapısı açık değil", hedef)


def _instagram_kopru_dongu(hedef, dukkan, dur):
    _tarayici_kopru_dongu("instagram", "instagram_bridge", hedef, dukkan, dur)


def _facebook_kopru_dongu(hedef, dukkan, dur):
    _tarayici_kopru_dongu("facebook", "facebook_bridge", hedef, dukkan, dur)


def _kanal_yaz(anahtar, deger):
    from moduller.sosyal_havuz.kalici_depo_ve_push import _kalici_yaz

    with D.KILIT:
        kayit = D.kopya()
        kanallar = dict(kayit.get("kanallar") or {})
        kanallar[anahtar] = deger
        kayit["kanallar"] = _kanallari_temizle(kanallar)
        D.BELLEK.update(kayit)
        anlik = D.damgali_anlik()
    _kalici_yaz(anlik)
    return anlik


def _kopru_yonet(veri, islem):
    from moduller.sosyal_havuz.canli_durum_ve_pey import _ayarlar_paketi, herkese_acik_durum

    def _paket(mesaj):
        paket = herkese_acik_durum()
        paket["success"] = True
        paket["ayarlar"] = _ayarlar_paketi()
        paket["mesaj"] = mesaj
        return paket

    platform = str((veri or {}).get("platform") or "").strip().lower()
    if platform not in ("tiktok", "instagram", "facebook"):
        return {"success": False, "mesaj": "Köprü platformu tanınmadı."}
    komut = str((veri or {}).get("komut") or "").strip().lower()
    if islem == "kopru_durdur" or komut in ("durdur", "stop", "kapat"):
        if platform == "tiktok":
            kullanici = _tiktok_kullanici(
                str((veri or {}).get("hedef") or "") or str((_kanallar(D.kopya()).get("tiktok")) or "")
            )
            with D.DINLEYICI_KILIT:
                sahip = D.ORK_DEVIR.pop("tiktok", "")
            if kullanici:
                _orkestrator_birak({"tiktok": kullanici})
            elif sahip:
                _orkestrator_birak({"tiktok": sahip})
        _dinleyici_yenile(platform, "", "", None)
        return _paket(D.KANAL_ETIKET[platform] + " köprüsü durduruldu.")

    hedef = str((veri or {}).get("hedef") or "").strip()
    guncel_kayit = _hafif_kayit()
    if not hedef:
        hedef = str((_kanallar(guncel_kayit).get(platform)) or "").strip()
    kod = str(guncel_kayit.get("aktif_dukkan") or "") or D.SABIT_CANLI_DUKKAN
    if platform == "tiktok":
        kullanici = _tiktok_kullanici(hedef)
        if not kullanici:
            return {"success": False, "mesaj": "TikTok kullanıcı adı veya linki gerekli."}
        _kanal_yaz("tiktok", _tiktok_kaynak(hedef))
        orkestrator = _orkestrator_al()
        durum = "hata"
        if orkestrator is not None:
            try:
                durum, _mesaj = orkestrator.bos_slotu_doldur("tiktok", kullanici)
            except Exception as hata:
                print(f"[CANLI YAYIN] tiktok orkestrator: {hata}", flush=True)
        _dinleyici_yenile("tiktok", "", "", None)
        if durum == "baglaniyor":
            with D.DINLEYICI_KILIT:
                D.ORK_DEVIR["tiktok"] = kullanici
        _orkestrator_not(
            "tiktok",
            "Orkestratör dinliyor" if durum == "bagli" else "Orkestratör bağlanıyor",
            bagli=(durum == "bagli"),
            durum=durum,
        )
        return _paket("@" + kullanici + " TikTok orkestratörde dinleniyor.")
    if platform == "instagram":
        kayit = _profil_kaynak(hedef)
        if not kayit:
            return {"success": False, "mesaj": "Instagram kullanıcı adı veya yayın adresi gerekli."}
        _kanal_yaz("instagram", kayit)
        _dinleyici_yenile("instagram", kayit, kod, _instagram_kopru_dongu)
        return _paket("Instagram köprüsü başlatıldı.")
    kayit = _profil_kaynak(hedef)
    if not kayit:
        return {"success": False, "mesaj": "Facebook kullanıcı adı veya yayın adresi gerekli."}
    _kanal_yaz("facebook", kayit)
    _dinleyici_yenile("facebook", kayit, kod, _facebook_kopru_dongu)
    return _paket("Facebook köprüsü başlatıldı.")


def _kick_sohbet_id(slug):
    try:
        import requests

        yanit = requests.get(
            "https://kick.com/api/v2/channels/" + str(slug),
            headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
            timeout=5,
        )
        if int(getattr(yanit, "status_code", 0) or 0) >= 400:
            return ""
        veri = yanit.json() if hasattr(yanit, "json") else {}
    except Exception as hata:
        print(f"[CANLI YAYIN] kick oda: {hata}", flush=True)
        return ""
    oda = veri.get("chatroom") if isinstance(veri, dict) else None
    if isinstance(oda, dict) and oda.get("id"):
        return str(oda.get("id"))
    return ""


class _WsBag:
    def __init__(self, sock):
        self.sock = sock
        self._tampon = ""

    def yazi(self, metin):
        _ws_gonder(self.sock, 0x1, str(metin or "").encode("utf-8"))

    def oku(self, zaman):
        self.sock.settimeout(zaman)
        try:
            gelen = _ws_al(self.sock)
        except socket.timeout:
            raise TimeoutError("websocket zaman")
        if gelen is None:
            return None
        fin, opcode, veri = gelen
        if opcode == 0x9:
            _ws_gonder(self.sock, 0xA, veri)
            return ""
        if opcode == 0x8:
            return None
        if opcode == 0xA:
            return ""
        if opcode in (0x0, 0x1):
            self._tampon += veri.decode("utf-8", "replace")
            if fin:
                metin = self._tampon
                self._tampon = ""
                return metin
            return ""
        return ""

    def kapat(self):
        try:
            _ws_gonder(self.sock, 0x8, b"")
        except Exception:
            pass
        try:
            self.sock.close()
        except Exception:
            pass

    def close(self):
        self.kapat()


def _ws_baglan(host, port, yol):
    ham = socket.create_connection((host, int(port)), timeout=5)
    sock = ssl.create_default_context().wrap_socket(ham, server_hostname=host)
    anahtar = base64.b64encode(os.urandom(16)).decode("ascii")
    istek = (
        "GET "
        + (yol or "/")
        + " HTTP/1.1\r\n"
        "Host: " + host + "\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        "Sec-WebSocket-Key: " + anahtar + "\r\n"
        "Sec-WebSocket-Version: 13\r\n"
        "User-Agent: HalicAntikCanli/1.0\r\n\r\n"
    )
    sock.sendall(istek.encode("ascii"))
    sock.settimeout(12)
    baslik = b""
    while b"\r\n\r\n" not in baslik and len(baslik) < 8192:
        parca = sock.recv(1024)
        if not parca:
            break
        baslik += parca
    ilk = baslik.split(b"\r\n", 1)[0]
    if b" 101 " not in ilk:
        try:
            sock.close()
        except Exception:
            pass
        raise ConnectionError("websocket el sikismasi basarisiz")
    return _WsBag(sock)


def _ws_gonder(sock, opcode, veri):
    veri = veri or b""
    if len(veri) > 65535:
        veri = veri[:65535]
    bas = bytearray([0x80 | (opcode & 0x0F)])
    n = len(veri)
    if n < 126:
        bas.append(0x80 | n)
    else:
        bas.append(0x80 | 126)
        bas.extend(n.to_bytes(2, "big"))
    maske = os.urandom(4)
    bas.extend(maske)
    govde = bytes(bayt ^ maske[i % 4] for i, bayt in enumerate(veri))
    sock.sendall(bytes(bas) + govde)


def _ws_al(sock):
    def tam(adet):
        buf = b""
        while len(buf) < adet:
            parca = sock.recv(adet - len(buf))
            if not parca:
                raise ConnectionError("websocket kapandi")
            buf += parca
        return buf

    ilk = tam(2)
    fin = bool(ilk[0] & 0x80)
    opcode = ilk[0] & 0x0F
    uzun = ilk[1] & 0x7F
    if uzun == 126:
        uzun = int.from_bytes(tam(2), "big")
    elif uzun == 127:
        uzun = int.from_bytes(tam(8), "big")
    if uzun > 1000000:
        raise ConnectionError("websocket cercevesi buyuk")
    maskeli = bool(ilk[1] & 0x80)
    maske = tam(4) if maskeli else b""
    veri = tam(uzun) if uzun else b""
    if maskeli:
        veri = bytes(bayt ^ maske[i % 4] for i, bayt in enumerate(veri))
    return fin, opcode, veri



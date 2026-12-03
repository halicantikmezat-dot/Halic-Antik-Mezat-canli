"""Yalnızca Diğer - Her Şey dükkanı için geçici canlı sahne ürünü."""

import math
import threading
import time

from sqlalchemy import bindparam, text

DUKKAN = "diger"
AD = "Canlı Yayın Ürünü"
KAYNAK = "canli_yayin"
VARSAYILAN_ACILIS = 10.0
VARSAYILAN_TANITIM = "Canlı yayın sahnesindeki eser."
_TARAMA = {"urun_adi": "", "secere": "", "ai": False}


def kaynak_mi(urun):
    if urun is None:
        return False
    return (
        str(getattr(urun, "dukkan_kodu", "") or "") == DUKKAN
        and str(getattr(urun, "kaynak_tipi", "") or "") == KAYNAK
    )


def _tl(deger):
    if deger is None or deger == "":
        return None
    try:
        sayi = float(str(deger).replace(",", ".").strip())
    except (TypeError, ValueError):
        return None
    if sayi != sayi or sayi <= 0:
        return None
    return float(int(math.floor(sayi + 0.5)))


def coz_fiyatlar(acilis, hemen_al):
    """Açılış boş veya 10 TL altındaysa 10 TL. Hemen al boşsa kapalı (0)."""
    acilis_sayi = _tl(acilis)
    if acilis_sayi is None or acilis_sayi < VARSAYILAN_ACILIS:
        acilis_sayi = VARSAYILAN_ACILIS
    hemen_sayi = _tl(hemen_al)
    if hemen_sayi is None or hemen_sayi < 1:
        hemen_sayi = 0.0
    return acilis_sayi, hemen_sayi


def _js_yuvarla(sayi):
    """Tarayıcı Math.round ile aynı yarım-yukarı yuvarlama."""
    try:
        deger = float(sayi)
    except (TypeError, ValueError):
        return 0
    if deger >= 0:
        return int(math.floor(deger + 0.5))
    return int(math.ceil(deger - 0.5))


def hizli_adimlar(hemen_al, acilis):
    """2. buton hemen al (yoksa açılış) %10, 1. buton onun yarısı."""
    hemen = _tl(hemen_al) or 0
    baz = hemen if hemen > 0 else (_tl(acilis) or 0)
    adim2 = max(1, _js_yuvarla(baz * 0.10))
    adim1 = max(1, _js_yuvarla(adim2 / 2.0))
    return adim1, adim2


def asgari_pey(mevcut, urun=None):
    """Canlı üründe taban, hemen al fiyatının %5'idir. Eski çağrı %10 kalır."""
    taban = float(mevcut or 0)
    if urun is not None:
        adim1, _adim2 = hizli_adimlar(
            getattr(urun, "hemen_al_fiyati", 0),
            getattr(urun, "acilis_fiyati", 0),
        )
        if taban <= 0:
            return adim1
        return _js_yuvarla(taban + adim1)
    if taban <= 0:
        return 1
    return int(math.ceil(round(taban * 1.10, 6)))


def hazirla(db, Urun, acilis_fiyati=None, hemen_al_fiyati=None):
    """Boş sahnede yeniden kullanılabilir canlı ürünü açar. Diğer dükkanlara yazmaz."""
    if acilis_fiyati is None and hemen_al_fiyati is None:
        acilis, hemen = 0.0, 0.0
    else:
        acilis, hemen = coz_fiyatlar(acilis_fiyati, hemen_al_fiyati)
    urun = (
        Urun.query.filter(Urun.dukkan_kodu == DUKKAN, Urun.kaynak_tipi == KAYNAK)
        .order_by(Urun.id.desc())
        .first()
    )
    if urun is None:
        urun = Urun(
            dukkan_kodu=DUKKAN,
            lot_no=1,
            urun_adi=AD,
            kategori="Canlı Yayın",
            acilis_fiyati=acilis,
            guncel_fiyat=acilis,
            hemen_al_fiyati=hemen,
            tanitim_yazisi="Canlı yayın sahnesindeki eser.",
            fotograflar=[],
            durum="Aktif",
            kazanan_adi="Yok",
            kazanan_id=None,
            kaynak_tipi=KAYNAK,
            stok_adedi=1,
            silindi_mi=False,
        )
    else:
        urun.lot_no = 1
        urun.urun_adi = AD
        urun.durum = "Aktif"
        urun.silindi_mi = False
        urun.acilis_fiyati = acilis
        urun.guncel_fiyat = acilis
        urun.hemen_al_fiyati = hemen
        urun.kazanan_adi = "Yok"
        urun.kazanan_id = None
        urun.stok_adedi = 1
        urun.kaynak_tipi = KAYNAK
    urun.tanitim_yazisi = VARSAYILAN_TANITIM
    if _TARAMA.get("ai") and (_TARAMA.get("secere") or "").strip():
        urun.urun_adi = (_TARAMA.get("urun_adi") or AD)[:200]
        urun.tanitim_yazisi = _TARAMA["secere"][:1500]
    db.session.add(urun)
    db.session.commit()
    return urun


def taramayi_yaz(urun_adi, secere, ai):
    _TARAMA["urun_adi"] = (urun_adi or AD).strip()[:200] or AD
    _TARAMA["secere"] = (secere or "").strip()[:1500]
    _TARAMA["ai"] = bool(ai and _TARAMA["secere"])


def taramayi_sil():
    _TARAMA["urun_adi"] = ""
    _TARAMA["secere"] = ""
    _TARAMA["ai"] = False


def tarama_ozeti():
    return {
        "urun_adi": _TARAMA.get("urun_adi") or "",
        "secere": _TARAMA.get("secere") or "",
        "ai": bool(_TARAMA.get("ai")),
        "tarandi": bool(_TARAMA.get("ai") and _TARAMA.get("secere")),
    }


def secere_gosterilir(metin):
    temiz = (metin or "").strip()
    return bool(temiz) and temiz != VARSAYILAN_TANITIM


def kare_bayti(ham):
    import base64
    import re

    metin = str(ham or "").strip()
    if not metin:
        return b""
    if "," in metin and metin.lower().startswith("data:"):
        metin = metin.split(",", 1)[1]
    metin = re.sub(r"\s+", "", metin)
    try:
        veri = base64.b64decode(metin, validate=False)
    except Exception:
        return b""
    if not veri or len(veri) > 4 * 1024 * 1024:
        return b""
    return veri


def _json_ayikla(ham):
    import json
    import re

    metin = (ham or "").strip()
    if metin.startswith("```"):
        metin = re.sub(r"^```(?:json)?", "", metin, flags=re.I).strip()
        metin = re.sub(r"```$", "", metin).strip()
    try:
        veri = json.loads(metin)
    except (TypeError, ValueError):
        eslesen = re.search(r"\{.*\}", metin, re.S)
        if not eslesen:
            return {}
        try:
            veri = json.loads(eslesen.group(0))
        except (TypeError, ValueError):
            return {}
    return veri if isinstance(veri, dict) else {}


def _openai_anahtari():
    import os

    anahtar = (os.environ.get("OPENAI_API_KEY") or "").strip()
    if anahtar:
        return anahtar
    try:
        from config import Config
        return (getattr(Config, "OPENAI_API_KEY", "") or "").strip()
    except Exception:
        return ""


def urunu_analiz_et(ham_kare):
    """Iriun karesinden ad ve secere. Anahtar veya hata varsa yedek adla döner."""
    import base64
    import re

    import requests

    yedek = {"urun_adi": AD, "secere": "", "ai": False}
    bayt = kare_bayti(ham_kare)
    anahtar = _openai_anahtari()
    if not bayt or not anahtar:
        taramayi_yaz(AD, "", False)
        return yedek
    govde = {
        "model": "gpt-4o-mini",
        "temperature": 0.4,
        "max_tokens": 500,
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "system",
                "content": (
                    "Sen HAMİDOCANLI'ın kıdemli antikacısısın. "
                    "Canlı kamera karesindeki tek ürünü mezat için tanı. "
                    "Yalnızca JSON döndür. Anahtarlar: urun_adi, secere. "
                    "urun_adi kısa ve çarpıcı bir antikacı/mezat ürün adıdır. "
                    "secere malzeme, tahmini dönem, işçilik ve koleksiyon değerini "
                    "anlatan 3 veya 4 cümlelik akıcı sunumdur. "
                    "Emin olmadığın dönemi kesin tarih gibi yazma."
                ),
            },
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Bu karedeki canlı yayın ürününü tanıt."},
                    {
                        "type": "image_url",
                        "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(bayt).decode("ascii")},
                    },
                ],
            },
        ],
    }
    try:
        yanit = requests.post(
            "https://api.openai.com/v1/chat/completions",
            headers={
                "Authorization": "Bearer " + anahtar,
                "Accept": "application/json",
            },
            json=govde,
            timeout=30,
        )
        if yanit.status_code != 200:
            raise RuntimeError("vision")
        cozulen = yanit.json()
        secim = (cozulen.get("choices") or [{}])[0]
        icerik = (secim.get("message") or {}).get("content") or ""
        ayik = _json_ayikla(icerik)
    except Exception:
        taramayi_yaz(AD, "", False)
        return yedek
    ad = re.sub(r"\s+", " ", str(ayik.get("urun_adi") or "")).strip()[:200] or AD
    secere = re.sub(r"\s+", " ", str(ayik.get("secere") or "")).strip()[:1500]
    ai = bool(secere)
    taramayi_yaz(ad, secere, ai)
    return {"urun_adi": ad, "secere": secere, "ai": ai}


_ODUNC = {}


def _odunc_anahtar(urun_id):
    try:
        return int(urun_id)
    except (TypeError, ValueError):
        return 0


def odunc_yaz(kaynak_id, sahne_id):
    """Kaynak katalog kaydı sahnedeyken otonomun aynı ürünü seçmemesi için."""
    kaynak = _odunc_anahtar(kaynak_id)
    sahne = _odunc_anahtar(sahne_id)
    if not kaynak or not sahne:
        return
    _ODUNC.clear()
    _ODUNC[kaynak] = sahne


def odunc_mu(urun_id):
    return _odunc_anahtar(urun_id) in _ODUNC


def odunc_idleri():
    return list(_ODUNC.keys())


def odunc_sahne_mi(urun_id):
    sahne = _odunc_anahtar(urun_id)
    return bool(sahne) and sahne in _ODUNC.values()


def odunc_birak():
    """Satışta veya pas geçişte bağı koparır. Kaynak satırı buradan değiştirilmez."""
    if not _ODUNC:
        return 0
    kaynak = next(iter(_ODUNC))
    _ODUNC.pop(kaynak, None)
    return kaynak


def satis_kimligi(urun, kazanan_adi, kazanan_id, fiyat, urun_adi=None, lot_no=None):
    """Satış kapanış yayını için kazanan özeti. Sahne, AI, havuz ve mini pencereye dokunmaz."""
    try:
        tutar = float(fiyat or 0)
    except (TypeError, ValueError):
        tutar = 0.0
    ad = str(kazanan_adi or "").strip() or "Yok"
    if kazanan_id in (None, "", "None"):
        kimlik = None
    else:
        try:
            kimlik = int(kazanan_id)
        except (TypeError, ValueError):
            kimlik = kazanan_id
    ad_urun = str(urun_adi or "").strip()
    if not ad_urun:
        ad_urun = str(getattr(urun, "urun_adi", "") or "").strip() or AD
    if lot_no in (None, ""):
        lot = getattr(urun, "lot_no", "")
    else:
        lot = lot_no
    if lot in (None,):
        lot = ""
    else:
        try:
            lot = int(lot)
        except (TypeError, ValueError):
            lot = str(lot)
    return {
        "kazanan_id": kimlik,
        "kazanan_adi": ad,
        "urun_adi": ad_urun[:200],
        "lot_no": lot,
        "son_fiyat": tutar,
    }


# Yalnızca Diğer canlı odasının "Az Sonra Sahnede" sırası. Diğer dükkanlara yazılmaz.
KUYRUK_TAVAN = 5
_KUYRUK = []
_KUYRUK_KILIT = threading.Lock()


def _kuyruk_karti(kart):
    if not isinstance(kart, dict):
        return None
    try:
        urun_id = int(kart.get("urun_id") or 0)
    except (TypeError, ValueError):
        return None
    if urun_id <= 0:
        return None
    try:
        lot_no = int(kart.get("lot_no") or 0)
    except (TypeError, ValueError):
        lot_no = 0
    try:
        baslangic = float(kart.get("baslangic_fiyati") or 0)
    except (TypeError, ValueError):
        baslangic = 0.0
    try:
        hemen_al = float(kart.get("hemen_al") or 0)
    except (TypeError, ValueError):
        hemen_al = 0.0
    return {
        "urun_id": urun_id,
        "lot_no": lot_no,
        "baslik": str(kart.get("baslik") or "")[:200],
        "gorsel": str(kart.get("gorsel") or "")[:2000],
        "kaynak_dukkan": str(kart.get("kaynak_dukkan") or "")[:30],
        "baslangic_fiyati": baslangic,
        "hemen_al": hemen_al,
    }


def kuyruk_listesi():
    with _KUYRUK_KILIT:
        return [dict(kart) for kart in _KUYRUK]


def kuyruk_ekle(kart):
    """Sıraya en fazla 5 ürün. Aynı ürün ikinci kez girmez."""
    temiz = _kuyruk_karti(kart)
    if temiz is None:
        return False, "Geçersiz ürün.", kuyruk_listesi()
    with _KUYRUK_KILIT:
        for kayit in _KUYRUK:
            if kayit.get("urun_id") == temiz["urun_id"]:
                return False, "Bu ürün zaten sırada.", [dict(x) for x in _KUYRUK]
        if len(_KUYRUK) >= KUYRUK_TAVAN:
            return False, "Sırada en fazla 5 ürün olabilir.", [dict(x) for x in _KUYRUK]
        _KUYRUK.append(temiz)
        return True, "Sıraya eklendi.", [dict(x) for x in _KUYRUK]


def kuyruktan_dus(urun_id):
    try:
        hedef = int(urun_id or 0)
    except (TypeError, ValueError):
        return False
    if hedef <= 0:
        return False
    with _KUYRUK_KILIT:
        once = len(_KUYRUK)
        _KUYRUK[:] = [kart for kart in _KUYRUK if kart.get("urun_id") != hedef]
        return len(_KUYRUK) != once


def kuyruk_ilkini_cikar():
    with _KUYRUK_KILIT:
        if not _KUYRUK:
            return None
        return dict(_KUYRUK.pop(0))


def kuyruk_basa_koy(kart):
    temiz = _kuyruk_karti(kart)
    if temiz is None:
        return kuyruk_listesi()
    with _KUYRUK_KILIT:
        _KUYRUK[:] = [kayit for kayit in _KUYRUK if kayit.get("urun_id") != temiz["urun_id"]]
        _KUYRUK.insert(0, temiz)
        return [dict(x) for x in _KUYRUK]


# Diğer canlı sahnesinin satış listesi. Kuyruğa, sahneye ve diğer dükkanlara yazılmaz.
_SATIS_KILIT = threading.Lock()
_SATISLAR = []
_SATIS_SIRA = 0
_SATIS_SIRA_YUKLENDI = False
_SATIS_TAVAN = 80
_DEPO = None
_DEPO_HAZIR = False
_DEPO_KILIT = threading.Lock()
_PLATFORMLAR = {
    "web": "Web",
    "tiktok": "TikTok",
    "instagram": "Instagram",
    "facebook": "Facebook",
}


def _platform_adi(ham):
    return _PLATFORMLAR.get(str(ham or "").strip().casefold(), "")


def kazanan_ayir(kazanan_adi, platform=None):
    """[TikTok] Ayşe gibi etiketleri ad ve rozet olarak ayırır."""
    ham = str(kazanan_adi or "").strip()
    secilen = _platform_adi(platform)
    ad = ham
    if ham.startswith("[") and "]" in ham:
        etiket, kalan = ham[1:].split("]", 1)
        if not secilen:
            secilen = _platform_adi(etiket)
        ad = kalan.strip() or ham
    if not ad:
        ad = "Yok"
    return ad[:80], (secilen or "Web")


def _satis_herkese(kayit):
    return {
        "id": kayit["id"],
        "urun_id": kayit["urun_id"],
        "lot_no": kayit["lot_no"],
        "urun_adi": kayit["urun_adi"],
        "son_fiyat": kayit["son_fiyat"],
        "kazanan_adi": kayit["kazanan_adi"],
        "kazanan_platform": kayit["kazanan_platform"],
        "telefon": kayit["telefon"],
        "saat": kayit["saat"],
        "durum": kayit["durum"],
        "donem": kayit.get("donem") or "",
    }


def kumbara_son_id_oku(min_id=None, max_id=None):
    if not _depo_hazir():
        return 0
    try:
        kosullar = []
        param = {}
        if min_id is not None:
            kosullar.append("id >= :min_id")
            param["min_id"] = int(min_id)
        if max_id is not None:
            kosullar.append("id < :max_id")
            param["max_id"] = int(max_id)
        where_sql = (" WHERE " + " AND ".join(kosullar)) if kosullar else ""
        with _DEPO.engine.connect() as baglanti:
            sonuc = baglanti.execute(text("SELECT COALESCE(MAX(id), 0) FROM kumbara_gece" + where_sql), param).scalar()
            return int(sonuc or 0)
    except Exception as hata:
        print(f"[KUMBARA] son id okunamadi: {hata}", flush=True)
        return 0


def satis_kaydi_ekle(
    urun_id,
    lot_no,
    urun_adi,
    son_fiyat,
    kazanan_adi,
    platform=None,
    telefon="",
):
    """Aynı ürün kısa aralıkta ikinci kez düşerse yeni satır açmaz."""
    global _SATIS_SIRA, _SATIS_SIRA_YUKLENDI
    try:
        kimlik = int(urun_id or 0)
    except (TypeError, ValueError):
        kimlik = 0
    if lot_no in (None, ""):
        lot = ""
    else:
        try:
            lot = int(lot_no)
        except (TypeError, ValueError):
            lot = str(lot_no)[:40]
    try:
        tutar = float(son_fiyat or 0)
    except (TypeError, ValueError):
        tutar = 0.0
    ad, rozet = kazanan_ayir(kazanan_adi, platform)
    simdi = time.time()
    with _SATIS_KILIT:
        if not _SATIS_SIRA_YUKLENDI:
            en_yuksek = kumbara_son_id_oku(max_id=9000000)
            if en_yuksek > _SATIS_SIRA:
                _SATIS_SIRA = en_yuksek
            if _depo_hazir():
                _SATIS_SIRA_YUKLENDI = True
        for eski in reversed(_SATISLAR):
            if simdi - eski["an"] > 25:
                break
            ayni_urun = kimlik > 0 and eski["urun_id"] == kimlik
            ayni_lot = (
                kimlik <= 0
                and eski["lot_no"] == lot
                and eski["kazanan_adi"] == ad
                and eski["son_fiyat"] == tutar
            )
            if ayni_urun or ayni_lot:
                return _satis_herkese(eski)
        _SATIS_SIRA += 1
        kayit = {
            "id": _SATIS_SIRA,
            "urun_id": kimlik,
            "lot_no": lot,
            "urun_adi": str(urun_adi or AD).strip()[:200] or AD,
            "son_fiyat": tutar,
            "kazanan_adi": ad,
            "kazanan_platform": rozet,
            "telefon": str(telefon or "").strip()[:40],
            "saat": time.strftime("%H:%M:%S"),
            "durum": "Ödeme Bekliyor",
            "donem": _donem_tarihi(simdi),
            "an": simdi,
        }
        _SATISLAR.append(kayit)
        if len(_SATISLAR) > _SATIS_TAVAN:
            del _SATISLAR[: len(_SATISLAR) - _SATIS_TAVAN]
        kalici = dict(kayit)
    kumbara_depo_yaz(kalici, "diger")
    return _satis_herkese(kalici)


def satis_kayitlari():
    with _SATIS_KILIT:
        return [_satis_herkese(kayit) for kayit in reversed(_SATISLAR)]


def satis_odendi_isaretle(kayit_id):
    try:
        hedef = int(kayit_id)
    except (TypeError, ValueError):
        return None
    with _SATIS_KILIT:
        for kayit in _SATISLAR:
            if kayit["id"] == hedef:
                kayit["durum"] = "Ödendi"
                kopya = _satis_herkese(kayit)
                break
        else:
            kopya = None
    if kopya is None:
        return kumbara_depo_durum(hedef, "Ödendi")
    kumbara_depo_durum(hedef, "Ödendi")
    return kopya


# Kargo desteği yalnız hesaplanan kargo ücretinden iner. Ürün cirosundan düşülmez.
KARGO_UCRET_SABIT = 150.0
KARGO_WEB_ORAN = 0.10
KARGO_PUAN_ORAN = 0.10
KARGO_PUAN_LIMIT = 750.0
KARGO_ACIK_BAREMLER = (15.0, 20.0, 25.0)


def _donem_tarihi(an=None):
    """Türkiye saatiyle 06:00'da yenilenen gece/dönem anahtarı."""
    if an is None:
        an = time.time()
    return time.strftime("%Y-%m-%d", time.gmtime(float(an) + 3 * 3600 - 6 * 3600))


def _ad_anahtar(ad):
    metin = str(ad or "").strip()
    metin = metin.translate(str.maketrans({
        "İ": "i", "I": "ı", "Ş": "ş", "Ğ": "ğ", "Ü": "ü", "Ö": "ö", "Ç": "ç",
    }))
    return metin.casefold()


def bagla(db):
    """Gece sepeti deposunu mevcut SQLAlchemy örneğine bağlar."""
    global _DEPO
    _DEPO = db


def _depo_hazir():
    global _DEPO_HAZIR
    if _DEPO is None:
        return False
    if _DEPO_HAZIR:
        return True
    with _DEPO_KILIT:
        if _DEPO_HAZIR:
            return True
        try:
            with _DEPO.engine.begin() as baglanti:
                baglanti.execute(text(
                    """
                    CREATE TABLE IF NOT EXISTS kumbara_gece (
                        id INTEGER PRIMARY KEY,
                        urun_id INTEGER,
                        lot_no VARCHAR(40),
                        urun_adi VARCHAR(200),
                        son_fiyat FLOAT,
                        kazanan_adi VARCHAR(120),
                        kazanan_platform VARCHAR(40),
                        telefon VARCHAR(40),
                        saat VARCHAR(16),
                        durum VARCHAR(40),
                        donem VARCHAR(16),
                        an FLOAT,
                        kaynak VARCHAR(20)
                    )
                    """
                ))
                baglanti.execute(text(
                    "CREATE INDEX IF NOT EXISTS ix_kumbara_gece_donem "
                    "ON kumbara_gece (donem)"
                ))
            _DEPO_HAZIR = True
        except Exception as hata:
            print(f"[KUMBARA] depo acilamadi: {hata}", flush=True)
            return False
    return True


def _depo_satiri(satir):
    return {
        "id": int(satir[0]),
        "urun_id": int(satir[1] or 0),
        "lot_no": satir[2] if satir[2] not in (None, "") else "",
        "urun_adi": satir[3] or "",
        "son_fiyat": float(satir[4] or 0),
        "kazanan_adi": satir[5] or "",
        "kazanan_platform": satir[6] or "Web",
        "telefon": satir[7] or "",
        "saat": satir[8] or "",
        "durum": satir[9] or "Ödeme Bekliyor",
        "donem": satir[10] or "",
        "an": float(satir[11] or 0),
    }


_DEPO_SUTUNLAR = (
    "id, urun_id, lot_no, urun_adi, son_fiyat, kazanan_adi, "
    "kazanan_platform, telefon, saat, durum, donem, an"
)


def kumbara_depo_yaz(kayit, kaynak):
    """Gece satışını tabloya ekler. Aynı kimlik varsa ikinci satır açmaz."""
    if not isinstance(kayit, dict) or not _depo_hazir():
        return
    try:
        kimlik = int(kayit.get("id") or 0)
    except (TypeError, ValueError):
        return
    if kimlik <= 0:
        return
    try:
        urun_id = int(kayit.get("urun_id") or 0)
    except (TypeError, ValueError):
        urun_id = 0
    try:
        tutar = float(kayit.get("son_fiyat") or 0)
    except (TypeError, ValueError):
        tutar = 0.0
    try:
        an = float(kayit.get("an") or 0)
    except (TypeError, ValueError):
        an = 0.0
    lot = kayit.get("lot_no")
    parametre = {
        "id": kimlik,
        "urun_id": urun_id,
        "lot_no": "" if lot is None else str(lot)[:40],
        "urun_adi": str(kayit.get("urun_adi") or "")[:200],
        "son_fiyat": tutar,
        "kazanan_adi": str(kayit.get("kazanan_adi") or "")[:120],
        "kazanan_platform": str(kayit.get("kazanan_platform") or "Web")[:40],
        "telefon": str(kayit.get("telefon") or "")[:40],
        "saat": str(kayit.get("saat") or "")[:16],
        "durum": str(kayit.get("durum") or "Ödeme Bekliyor")[:40],
        "donem": str(kayit.get("donem") or "")[:16],
        "an": an,
        "kaynak": str(kaynak or "")[:20],
    }
    for deneme in range(2):
        try:
            with _DEPO.engine.begin() as baglanti:
                baglanti.execute(
                    text(
                        """
                        INSERT INTO kumbara_gece (
                            id, urun_id, lot_no, urun_adi, son_fiyat, kazanan_adi,
                            kazanan_platform, telefon, saat, durum, donem, an, kaynak
                        ) VALUES (
                            :id, :urun_id, :lot_no, :urun_adi, :son_fiyat, :kazanan_adi,
                            :kazanan_platform, :telefon, :saat, :durum, :donem, :an, :kaynak
                        )
                        """
                    ),
                    parametre,
                )
            return
        except Exception as hata:
            metin = str(hata).casefold()
            if "unique" in metin or "integrity" in metin or "duplicate" in metin:
                if deneme == 0:
                    mevcut_tavan = kumbara_son_id_oku(
                        min_id=(9000000 if parametre["kaynak"] == "capraz" else None),
                        max_id=(None if parametre["kaynak"] == "capraz" else 9000000),
                    )
                    yeni_id = max(mevcut_tavan, 9000000 if parametre["kaynak"] == "capraz" else 0) + 1
                    parametre["id"] = yeni_id
                    if isinstance(kayit, dict):
                        kayit["id"] = yeni_id
                    continue
                return
            print(f"[KUMBARA] depo yazilamadi: {hata}", flush=True)
            return


def kumbara_depo_oku(donem):
    """Bu gecenin kalıcı satışları. Bellek tavanı bu listeyi kırpmaz."""
    if not _depo_hazir():
        return []
    try:
        with _DEPO.engine.connect() as baglanti:
            satirlar = baglanti.execute(
                text(
                    "SELECT " + _DEPO_SUTUNLAR +
                    " FROM kumbara_gece WHERE donem = :donem ORDER BY an ASC, id ASC"
                ),
                {"donem": str(donem or "")[:16]},
            ).fetchall()
    except Exception as hata:
        print(f"[KUMBARA] depo okunamadi: {hata}", flush=True)
        return []
    return [_depo_satiri(satir) for satir in satirlar]


def kumbara_depo_durum(kayit_id, durum):
    if not _depo_hazir():
        return None
    try:
        hedef = int(kayit_id)
    except (TypeError, ValueError):
        return None
    try:
        with _DEPO.engine.begin() as baglanti:
            baglanti.execute(
                text("UPDATE kumbara_gece SET durum = :durum WHERE id = :id"),
                {"durum": str(durum or "")[:40], "id": hedef},
            )
            satir = baglanti.execute(
                text(
                    "SELECT " + _DEPO_SUTUNLAR + " FROM kumbara_gece WHERE id = :id"
                ),
                {"id": hedef},
            ).fetchone()
    except Exception as hata:
        print(f"[KUMBARA] depo durumu yazilamadi: {hata}", flush=True)
        return None
    if satir is None:
        return None
    return _depo_satiri(satir)


def kumbara_gece_birlestir(ram_kayitlari, donem=None):
    """Kalıcı gece kayıtları ile bellekteki taze satışları tek listede toplar."""
    aktif = donem or _donem_tarihi()
    gorulen = set()
    sonuc = []
    for kayit in list(kumbara_depo_oku(aktif)) + list(ram_kayitlari or []):
        if not isinstance(kayit, dict):
            continue
        kayit_donem = str(kayit.get("donem") or "")
        if kayit_donem and kayit_donem != aktif:
            continue
        try:
            kimlik = int(kayit.get("id") or 0)
        except (TypeError, ValueError):
            kimlik = 0
        if kimlik and kimlik in gorulen:
            continue
        if kimlik:
            gorulen.add(kimlik)
        sonuc.append(kayit)
    return sonuc


def _barem_acik(oran):
    """Platform kargo desteği %15 ve %20+ (%20, %25 dahil) komisyonda açıktır."""
    try:
        deger = float(oran)
    except (TypeError, ValueError):
        return False
    if deger >= 19.95:
        return True
    for hedef in KARGO_ACIK_BAREMLER:
        if abs(deger - hedef) < 0.05:
            return True
    return False


def barem_kargo_destegi_acik(komisyon_oranlari):
    """Listedeki her ürün %15 veya %20+ değilse destek kapalıdır. %5 ve %10 altı 0 TL."""
    if not komisyon_oranlari:
        return False
    for oran in komisyon_oranlari:
        if not _barem_acik(oran):
            return False
    return True


def komisyon_oranlarini_oku(urun_idler):
    """Ürün kimliklerinin tedarikçi komisyon oranları. Bilinmeyen satır None döner."""
    sirali = []
    for ham in urun_idler or []:
        try:
            sayi = int(ham or 0)
        except (TypeError, ValueError):
            sayi = 0
        sirali.append(sayi if sayi > 0 else 0)
    if not sirali or not any(sirali) or not _depo_hazir():
        return [None for _ in sirali]
    aranan = sorted({kimlik for kimlik in sirali if kimlik})
    try:
        with _DEPO.engine.connect() as baglanti:
            urunler = baglanti.execute(
                text(
                    "SELECT id, tedarikci_id FROM urun WHERE id IN :idler"
                ).bindparams(bindparam("idler", expanding=True)),
                {"idler": aranan},
            ).fetchall()
            ted_idler = sorted({
                int(satir[1]) for satir in urunler if satir[1] not in (None, "")
            })
            tedarikciler = {}
            if ted_idler:
                ted_satirlar = baglanti.execute(
                    text(
                        "SELECT id, komisyon_orani FROM tedarikci WHERE id IN :idler"
                    ).bindparams(bindparam("idler", expanding=True)),
                    {"idler": ted_idler},
                ).fetchall()
                for satir in ted_satirlar:
                    tedarikciler[int(satir[0])] = satir[1]
    except Exception as hata:
        print(f"[KUMBARA] komisyon okunamadi: {hata}", flush=True)
        return [None for _ in sirali]
    urun_ted = {}
    for satir in urunler:
        try:
            urun_ted[int(satir[0])] = int(satir[1] or 0)
        except (TypeError, ValueError):
            continue
    sonuc = []
    for kimlik in sirali:
        tid = urun_ted.get(kimlik) or 0
        if not tid or tid not in tedarikciler:
            sonuc.append(None)
            continue
        sonuc.append(tedarikciler[tid])
    return sonuc


def kargo_destek_etiketi(yuzde):
    try:
        oran = int(yuzde or 0)
    except (TypeError, ValueError):
        oran = 0
    if oran >= 20:
        return "Paylaşım ve beğeni kargo desteği (kargo bedelinin %20)"
    if oran >= 10:
        return "Paylaşım ve beğeni kargo desteği (kargo bedelinin %10)"
    return "Paylaşım ve beğeni kargo desteği (kargo bedeli)"


def _kullanici_id_addan(ad):
    metin = str(ad or "").strip()
    if not metin or not _depo_hazir():
        return 0
    try:
        with _DEPO.engine.connect() as baglanti:
            satirlar = baglanti.execute(
                text("SELECT id FROM kullanici WHERE ad_soyad = :a"),
                {"a": metin[:120]},
            ).fetchall()
    except Exception:
        return 0
    if len(satirlar) != 1:
        return 0
    try:
        return int(satirlar[0][0] or 0)
    except (TypeError, ValueError):
        return 0


def kargo_hak_edisi_var(kullanici_id):
    """Paylaşım, beğeni ve etkileşim birlikte tamamlandıysa hak vardır. Yoksa destek kapalıdır."""
    try:
        kimlik = int(kullanici_id or 0)
    except (TypeError, ValueError):
        return False
    if kimlik <= 0 or not _depo_hazir():
        return False
    try:
        with _DEPO.engine.connect() as baglanti:
            puan_satir = baglanti.execute(
                text(
                    """
                    SELECT COALESCE(SUM(puan), 0), COALESCE(SUM(kalp), 0),
                           COALESCE(MAX(raunt), 1)
                    FROM fanus_raunt WHERE kullanici_id = :i
                    """
                ),
                {"i": kimlik},
            ).fetchone()
            paylasim = baglanti.execute(
                text(
                    """
                    SELECT 1
                    FROM fanus_gelen AS g
                    INNER JOIN fanus_davet AS d ON d.kod = g.kod
                    WHERE d.kullanici_id = :i
                    LIMIT 1
                    """
                ),
                {"i": kimlik},
            ).fetchone()
    except Exception as hata:
        print(f"[KUMBARA] hak edisi okunamadi: {hata}", flush=True)
        return False
    if not puan_satir or not paylasim:
        return False
    try:
        puan = float(puan_satir[0] or 0)
        kalp = float(puan_satir[1] or 0)
        raunt = float(puan_satir[2] or 1)
    except (TypeError, ValueError):
        return False
    begeni = kalp > 0
    etkilesim = puan > 0 or raunt > 1
    return begeni and etkilesim


def kumbara_hesapla(toplam, kargo_ucreti=None, komisyon_oranlari=None, hak_edis=False):
    """Hak ediş varsa kargo ücretinin %10'u, sepet 750 TL ve üzerinde %20'si.

    Otomatik web desteği yoktur. Komisyon %15 veya %25 değilse hak olsa da destek 0 TL'dir.
    İndirim ürün satış fiyatından düşülmez ve kargo ücretini aşamaz.
    """
    try:
        tutar = float(toplam or 0)
    except (TypeError, ValueError):
        tutar = 0.0
    if tutar < 0:
        tutar = 0.0
    tutar = float(_js_yuvarla(tutar))
    if kargo_ucreti is None:
        kargo = float(KARGO_UCRET_SABIT) if tutar > 0 else 0.0
    else:
        try:
            kargo = float(kargo_ucreti or 0)
        except (TypeError, ValueError):
            kargo = 0.0
    if kargo < 0:
        kargo = 0.0
    kargo = float(_js_yuvarla(kargo))
    uygun = barem_kargo_destegi_acik(komisyon_oranlari)
    hak = bool(hak_edis) and uygun
    web = 0.0
    if hak and kargo > 0 and tutar >= KARGO_PUAN_LIMIT:
        oran = KARGO_WEB_ORAN + KARGO_PUAN_ORAN
    elif hak and kargo > 0:
        oran = KARGO_WEB_ORAN
    else:
        oran = 0.0
    puan = float(_js_yuvarla(kargo * oran))
    tavan = float(_js_yuvarla(kargo * (KARGO_WEB_ORAN + KARGO_PUAN_ORAN)))
    if puan > tavan:
        puan = tavan
    if puan > kargo:
        puan = kargo
    destek = puan
    kargo_net = kargo - destek
    if tutar <= 0:
        kalan = float(KARGO_PUAN_LIMIT)
    elif tutar >= KARGO_PUAN_LIMIT:
        kalan = 0.0
    else:
        kalan = float(KARGO_PUAN_LIMIT - tutar)
    if hak and kargo > 0:
        sonraki = float(_js_yuvarla(kargo * (KARGO_WEB_ORAN + KARGO_PUAN_ORAN)))
        if sonraki > kargo:
            sonraki = kargo
    else:
        sonraki = 0.0
    if puan > 0 and tutar >= KARGO_PUAN_LIMIT:
        yuzde = 20
    elif puan > 0:
        yuzde = 10
    else:
        yuzde = 0
    return {
        "toplam_tutar": tutar,
        "kargo_ucreti": kargo,
        "kargo_net": kargo_net,
        "kargo_destegi": destek,
        "web_kargo_destegi": web,
        "puan_kargo_destegi": puan,
        "kargo_destek_yuzde": yuzde,
        "kargo_destek_etiket": kargo_destek_etiketi(yuzde),
        "kargo_destek_acik": hak,
        "kargo_hak_edisi": bool(hak_edis),
        "net_odenecek": float(_js_yuvarla(tutar + kargo_net)),
        "sonraki_baraj_kalan": kalan,
        "sonraki_kargo_destegi": sonraki,
    }


def _aktif_donem(kayit, donem):
    kayit_donem = str(kayit.get("donem") or "")
    if not kayit_donem:
        return donem == _donem_tarihi()
    return kayit_donem == donem


def sepet_gruplari(kayitlar, donem=None):
    """Aynı gece, aynı ad ve platform satışlarını tek müşteri sepetinde birleştirir."""
    if donem is None:
        donem = _donem_tarihi()
    gruplar = {}
    sira = []
    for kayit in kayitlar or []:
        if not isinstance(kayit, dict) or not _aktif_donem(kayit, donem):
            continue
        ad = str(kayit.get("kazanan_adi") or "").strip()
        if not ad or _ad_anahtar(ad) in ("yok", "none", "-", "kimse"):
            continue
        platform = str(kayit.get("kazanan_platform") or "Web").strip() or "Web"
        anahtar = (_ad_anahtar(ad), platform.casefold())
        if anahtar not in gruplar:
            gruplar[anahtar] = {
                "kazanan_adi": ad,
                "kazanan_platform": platform,
                "urunler": [],
            }
            sira.append(anahtar)
        gruplar[anahtar]["urunler"].append(kayit)
    sonuc = []
    for anahtar in sira:
        grup = gruplar[anahtar]
        toplam = 0.0
        for urun in grup["urunler"]:
            try:
                toplam += float(urun.get("son_fiyat") or 0)
            except (TypeError, ValueError):
                continue
        oranlar = komisyon_oranlarini_oku(
            [urun.get("urun_id") for urun in grup["urunler"]]
        )
        hak = kargo_hak_edisi_var(_kullanici_id_addan(grup.get("kazanan_adi")))
        ozet = kumbara_hesapla(toplam, komisyon_oranlari=oranlar, hak_edis=hak)
        ozet["kazanan_adi"] = grup["kazanan_adi"]
        ozet["kazanan_platform"] = grup["kazanan_platform"]
        ozet["urun_sayisi"] = len(grup["urunler"])
        ozet["kayit_idler"] = [urun.get("id") for urun in grup["urunler"]]
        ozet["donem"] = donem
        sonuc.append(ozet)
    return sonuc


def musteri_sepeti_bul(kayitlar, isim, platform=None, donem=None):
    """İsim (ve varsa platform) ile bu gecenin sepetini ve tekil satışlarını döndürür."""
    ham = str(isim or "").strip()
    onek_var = ham.startswith("[") and "]" in ham
    ad, rozet = kazanan_ayir(ham, platform)
    if platform or onek_var:
        hedef_platform = rozet
    else:
        hedef_platform = "Web"
    bos = kumbara_hesapla(0)
    bos.update({
        "kazanan_adi": ad if ad != "Yok" else "",
        "kazanan_platform": hedef_platform,
        "urun_sayisi": 0,
        "kayit_idler": [],
        "donem": donem or _donem_tarihi(),
    })
    if not ad or _ad_anahtar(ad) in ("yok", "none", "-", "kimse"):
        return [], bos, []
    sepetler = sepet_gruplari(kayitlar, donem)
    eslesen = [
        sepet for sepet in sepetler
        if _ad_anahtar(sepet.get("kazanan_adi")) == _ad_anahtar(ad)
        and str(sepet.get("kazanan_platform") or "").casefold() == hedef_platform.casefold()
    ]
    if not eslesen:
        return [], bos, []
    secilen = eslesen[0]
    idler = set(secilen.get("kayit_idler") or [])
    tekil = [kayit for kayit in (kayitlar or []) if kayit.get("id") in idler]
    return tekil, secilen, eslesen

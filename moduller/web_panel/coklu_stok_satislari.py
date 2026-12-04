"""Çoklu stoklu (stok_adedi > 1) ürünlerin mezat satışlarını Müşteri Dosyaları'na taşır.

Çoklu stoklu ürün satılınca `Urun.durum` "Aktif" kalır (stok 1 düşer), bu yüzden
`durum == "Satıldı"` sorgusu bu satışları göremez. Gerçek satış izi şu üç yerdedir:

* `kumbara_gece` (kaynak = "capraz"): her satışın ürün, kazanan adı, tutarı ve zamanı.
* `SepetItem`: müşterinin sepetine düşen kalem (iptal / dosya silme bunu temizler).
* `Urun.kazanan_id` + `Urun.guncel_fiyat`: son satışın kopyası.

Bir satış yalnızca sepette hâlâ duruyorsa listelenir; böylece admin iptali ve
"Tüm Dosyayı Sil" bu liste ile uyumlu kalır. Yeni tablo veya model eklenmez.
"""

from datetime import datetime, timezone

from sqlalchemy import or_, text

from moduller.cekirdek import db, odalar
from moduller.web_panel.modeller import Kullanici, SepetItem, Urun

_SATILDI = ("Satıldı", "satildi")
_SATIR_TAVANI = 2000


def _ad_anahtari(ad):
    try:
        from diger_canli_sahne import _ad_anahtar

        return _ad_anahtar(ad)
    except Exception:
        return str(ad or "").strip().casefold()


def _kumbara_satirlari():
    """Çapraz (diger dışı) dükkan satışları, eskiden yeniye."""
    try:
        import diger_canli_sahne as dcs

        if not dcs._depo_hazir():
            return []
        with dcs._DEPO.engine.connect() as baglanti:
            ham = baglanti.execute(
                text(
                    "SELECT id, urun_id, son_fiyat, kazanan_adi, an FROM ("
                    "SELECT id, urun_id, son_fiyat, kazanan_adi, an FROM kumbara_gece "
                    "WHERE kaynak = 'capraz' AND urun_id > 0 ORDER BY an DESC, id DESC LIMIT :tavan"
                    ") son ORDER BY an ASC, id ASC"
                ),
                {"tavan": _SATIR_TAVANI},
            ).fetchall()
    except Exception as hata:
        print(f"[COKLU STOK] kumbara okunamadi: {hata}", flush=True)
        return []
    return [
        {
            "id": int(s[0]),
            "urun_id": int(s[1] or 0),
            "fiyat": float(s[2] or 0),
            "ad": str(s[3] or ""),
            "an": float(s[4] or 0),
        }
        for s in ham
    ]


def _an_tarihi(an):
    try:
        return datetime.fromtimestamp(float(an), tz=timezone.utc) if an else None
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def coklu_stok_satislari(satilan_urunler, dukkan=None):
    """Müşteri Dosyaları'nda görünmeyen (Urun.durum hâlâ aktif) mezat satışlarını döndürür.

    `satilan_urunler`: aynı yanıtta zaten listelenen "Satıldı" ürünleri. Bu ürünlerin
    son satışı o listede olduğundan burada yeniden sayılmaz (mükerrer sayım yok).
    `dukkan`: verilirse yalnızca o dükkanın ürünleri; boşsa mevcut dosya mantığı gibi tüm dükkanlar.
    Her kalem: {"urun", "kullanici", "fiyat", "an", "kayit_id"}.
    """
    haric = {int(u.id) for u in (satilan_urunler or [])}
    satirlar = _kumbara_satirlari()

    son_satir = {}
    for satir in satirlar:
        if satir["urun_id"] in haric:
            son_satir[satir["urun_id"]] = satir["id"]

    urun_idleri = {s["urun_id"] for s in satirlar if s["urun_id"] not in haric}

    # Yedek yol: kumbara kaydı olmasa da sepetteki mezat kazanımı (kazanan_id eşleşir).
    yedek_sorgu = (
        db.session.query(SepetItem, Urun)
        .join(Urun, Urun.id == SepetItem.urun_id)
        .filter(
            Urun.kazanan_id.isnot(None),
            Urun.kazanan_id == SepetItem.musteri_id,
            or_(Urun.silindi_mi.is_(False), Urun.silindi_mi.is_(None)),
            or_(Urun.durum.is_(None), ~Urun.durum.in_(_SATILDI + ("Pasif",))),
            Urun.kaynak_tipi != "canli_yayin",
        )
    )
    if dukkan:
        yedek_sorgu = yedek_sorgu.filter(Urun.dukkan_kodu == dukkan)
    yedekler = yedek_sorgu.all()
    for _sepet, urun in yedekler:
        urun_idleri.add(int(urun.id))

    if not urun_idleri:
        return []

    urunler = {
        u.id: u
        for u in Urun.query.filter(Urun.id.in_(list(urun_idleri))).all()
        if not u.silindi_mi and (u.kaynak_tipi or "") != "canli_yayin"
    }
    sepetler = {}
    for kalem in SepetItem.query.filter(SepetItem.urun_id.in_(list(urunler.keys()) or [0])).all():
        sepetler.setdefault(int(kalem.urun_id), set()).add(int(kalem.musteri_id))
    musteri_idleri = {m for grup in sepetler.values() for m in grup}
    kullanicilar = {}
    if musteri_idleri:
        kullanicilar = {
            k.id: k
            for k in Kullanici.query.filter(Kullanici.id.in_(list(musteri_idleri))).all()
            if not k.silindi_mi
        }

    sonuc = []
    eslesen = set()  # (kullanici_id, urun_id) kumbara satırıyla karşılananlar
    for satir in satirlar:
        urun_id = satir["urun_id"]
        if urun_id in haric and son_satir.get(urun_id) == satir["id"]:
            continue
        urun = urunler.get(urun_id)
        if urun is None or (dukkan and (urun.dukkan_kodu or "") != dukkan):
            continue
        anahtar = _ad_anahtari(satir["ad"])
        sahip = None
        for musteri_id in sepetler.get(urun_id, ()):
            kisi = kullanicilar.get(musteri_id)
            if kisi is not None and anahtar and _ad_anahtari(kisi.ad_soyad) == anahtar:
                sahip = kisi
                break
        if sahip is None:
            continue
        eslesen.add((sahip.id, urun_id))
        sonuc.append(
            {
                "urun": urun,
                "kullanici": sahip,
                "fiyat": satir["fiyat"] if satir["fiyat"] > 0 else float(urun.guncel_fiyat or urun.acilis_fiyati or 0),
                "an": _an_tarihi(satir["an"]),
                "kayit_id": satir["id"],
            }
        )

    sahnedekiler = {
        oda.get("aktif_urun_id") for oda in odalar.values() if oda.get("aktif_urun_id")
    }
    for _sepet, urun_ham in yedekler:
        urun = urunler.get(int(urun_ham.id))
        kisi = kullanicilar.get(int(urun_ham.kazanan_id))
        if urun is None or kisi is None or (urun.id in haric) or (urun.id in sahnedekiler):
            continue
        if (kisi.id, urun.id) in eslesen:
            continue
        eslesen.add((kisi.id, urun.id))
        sonuc.append(
            {
                "urun": urun,
                "kullanici": kisi,
                "fiyat": float(urun.guncel_fiyat if (urun.guncel_fiyat and urun.guncel_fiyat > 0) else (urun.acilis_fiyati or 0)),
                "an": None,
                "kayit_id": None,
            }
        )
    return sonuc


def coklu_stok_geri_al(kalemler):
    """Dosya silinirken çoklu stoklu satışların stoğunu havuza geri verir (kalem başına +1)."""
    iade = 0
    for kalem in kalemler or []:
        urun = kalem.get("urun")
        if urun is None:
            continue
        try:
            urun.stok_adedi = int(urun.stok_adedi or 0) + 1
        except (TypeError, ValueError):
            urun.stok_adedi = 1
        urun.durum = "Aktif"
        db.session.add(urun)
        iade += 1
    return iade

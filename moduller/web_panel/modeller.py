"""Veritabanı modelleri (`db.Model`), kurumsal ayarlar, rehber/kural maddeleri ve şema onarımı.

NOT: Mevcut tablo yapıları ve sütun adları birebir korunur.
"""

import json
import os
import re
import threading
import time
from datetime import datetime

from sqlalchemy import text

from moduller.cekirdek import (
    IS_SQLITE,
    app,
    basedir,
    db,
    get_client_ip,
    saf_isim_temizle,
    socketio,
    suan_utc,
)


class Kullanici(db.Model):
    __tablename__ = "kullanici"
    id = db.Column(db.Integer, primary_key=True)
    ad_soyad = db.Column(db.String(100), nullable=False, index=True)
    telefon = db.Column(db.String(20), nullable=True, index=True)
    email = db.Column(db.String(100), nullable=True)
    adres = db.Column(db.Text, nullable=True)
    sifre_hash = db.Column(db.String(255), nullable=True)
    bonus = db.Column(db.Float, default=0.0)
    puan = db.Column(db.Float, default=100.0)
    onayli_mi = db.Column(db.Boolean, default=False)
    is_verified = db.Column(db.Boolean, default=False)
    dogrulama_kodu = db.Column(db.String(6), nullable=True)
    otp_code = db.Column(db.String(6), nullable=True)
    otp_bitis = db.Column(db.DateTime, nullable=True)
    is_banned = db.Column(db.Boolean, default=False, index=True)
    durum = db.Column(db.String(20), default="bekliyor", index=True)
    sozlesme_onay = db.Column(db.Boolean, default=True)
    ip_adresi = db.Column(db.String(50), nullable=True)
    cihaz_kodu = db.Column(db.String(64), nullable=True)
    kayit_tarihi = db.Column(db.DateTime, default=suan_utc)
    silindi_mi = db.Column(db.Boolean, default=False, index=True)
    silinme_tarihi = db.Column(db.DateTime, nullable=True)


class KaraListe(db.Model):
    __tablename__ = "kara_liste"
    id = db.Column(db.Integer, primary_key=True)
    telefon = db.Column(db.String(20), nullable=True, index=True)
    email = db.Column(db.String(100), nullable=True, index=True)
    cihaz_kodu = db.Column(db.String(64), nullable=True, index=True)
    ip_adresi = db.Column(db.String(50), nullable=True, index=True)
    kaynak_id = db.Column(db.Integer, nullable=True)
    tarih = db.Column(db.DateTime, default=suan_utc)


class Urun(db.Model):
    __tablename__ = "urun"
    id = db.Column(db.Integer, primary_key=True)
    dukkan_kodu = db.Column(db.String(30), default="gumus", index=True)
    lot_no = db.Column(db.Integer, nullable=False, index=True)
    urun_adi = db.Column(db.String(200), nullable=False, index=True)
    kategori = db.Column(db.String(100), default="Genel", index=True)
    acilis_fiyati = db.Column(db.Float, nullable=False, default=0.0)
    guncel_fiyat = db.Column(db.Float, nullable=False, default=0.0)
    hemen_al_fiyati = db.Column(db.Float, nullable=True, default=0.0)
    tanitim_yazisi = db.Column(db.Text, nullable=True)
    fotograflar = db.Column(db.JSON, default=list)
    video = db.Column(db.Text, nullable=True, default="")
    ses_dosyasi = db.Column(db.Text, nullable=True, default="")
    durum = db.Column(db.String(20), default="Aktif", index=True)
    kazanan_adi = db.Column(db.String(100), nullable=True, default="Yok")
    kazanan_id = db.Column(db.Integer, db.ForeignKey("kullanici.id"), nullable=True, index=True)
    tedarikci_id = db.Column(db.Integer, nullable=True, index=True)
    kaynak_tipi = db.Column(db.String(50), nullable=False, default="manuel")
    stok_adedi = db.Column(db.Integer, nullable=False, default=1)
    xml_kaynak_url = db.Column(db.String(500), nullable=True)
    siparis_durumu = db.Column(db.String(30), default="Odeme_Bekliyor")
    kargo_takip_no = db.Column(db.String(100), nullable=True)
    kargo_firmasi = db.Column(db.String(50), default="Yurtiçi Kargo")
    kargo_barkod_url = db.Column(db.Text, nullable=True, default="")
    silindi_mi = db.Column(db.Boolean, default=False, index=True)
    silinme_tarihi = db.Column(db.DateTime, nullable=True)

    def to_dict(self, hafif=False):
        fiyat_val = float(self.acilis_fiyati or 0.0)
        guncel_val = float(self.guncel_fiyat if self.guncel_fiyat is not None else fiyat_val)
        hemen_val = float(self.hemen_al_fiyati or 0.0)
        foto_listesi = list(self.fotograflar or [])
        if not foto_listesi and self.video:
            foto_listesi = [self.video]
        if hafif:
            return {
                "id": self.id,
                "dukkan": self.dukkan_kodu or "gumus",
                "lot": self.lot_no,
                "ad": self.urun_adi,
                "kategori": self.kategori or "Genel",
                "fiyat": fiyat_val,
                "guncel_fiyat": guncel_val,
                "hemen_al_fiyat": hemen_val,
                "fotograflar": foto_listesi[:1],
                "video": self.video or "",
                "durum": self.durum or "Aktif",
                "tedarikci_id": getattr(self, "tedarikci_id", None),
                "stok_adedi": int(self.stok_adedi if self.stok_adedi is not None else 1),
                "kaynak_tipi": self.kaynak_tipi or "manuel",
            }
        return {
            "id": self.id,
            "dukkan": self.dukkan_kodu or "gumus",
            "lot": self.lot_no,
            "ad": self.urun_adi,
            "kategori": self.kategori or "Genel",
            "fiyat": fiyat_val,
            "guncel_fiyat": guncel_val,
            "hemen_al_fiyat": hemen_val,
            "hemen_al_fiyati": hemen_val,
            "tanitim_yazisi": self.tanitim_yazisi or "",
            "fotograflar": foto_listesi,
            "video": self.video or "",
            "ses": self.ses_dosyasi or "",
            "durum": self.durum or "Aktif",
            "kazanan": self.kazanan_adi or "Yok",
            "kazanan_id": self.kazanan_id,
            "tedarikci_id": getattr(self, "tedarikci_id", None),
            "silindi_mi": bool(self.silindi_mi),
            "stok_adedi": int(self.stok_adedi if self.stok_adedi is not None else 1),
            "kaynak_tipi": self.kaynak_tipi or "manuel",
        }


class OnTeklif(db.Model):
    __tablename__ = "on_teklif"
    id = db.Column(db.Integer, primary_key=True)
    dukkan_kodu = db.Column(db.String(30), default="gumus", index=True)
    urun_id = db.Column(db.Integer, db.ForeignKey("urun.id"), nullable=False, index=True)
    musteri_id = db.Column(db.Integer, db.ForeignKey("kullanici.id"), nullable=True)
    musteri_adi = db.Column(db.String(100), nullable=False)
    teklif = db.Column(db.Float, nullable=False)
    zaman = db.Column(db.String(20), default=lambda: time.strftime("%H:%M:%S"))


class Teklif(db.Model):
    __tablename__ = "teklif"
    id = db.Column(db.Integer, primary_key=True)
    dukkan_kodu = db.Column(db.String(30), default="gumus", index=True)
    urun_id = db.Column(db.Integer, db.ForeignKey("urun.id"), nullable=False, index=True)
    musteri_id = db.Column(db.Integer, db.ForeignKey("kullanici.id"), nullable=True)
    musteri_adi = db.Column(db.String(100), nullable=False)
    tutar = db.Column(db.Float, nullable=False)
    ip_adresi = db.Column(db.String(50), nullable=True)
    tarih = db.Column(db.DateTime, default=suan_utc)


class SikayetOneri(db.Model):
    __tablename__ = "sikayet_oneri"
    id = db.Column(db.Integer, primary_key=True)
    musteri_adi = db.Column(db.String(100), nullable=True)
    tur = db.Column(db.String(50), default="Görüş / Tavsiye")
    konu = db.Column(db.String(200), nullable=False)
    mesaj = db.Column(db.Text, nullable=False)
    durum = db.Column(db.String(20), default="Yeni")
    ip_adresi = db.Column(db.String(50), nullable=True)
    tarih = db.Column(db.DateTime, default=suan_utc)


class Elestiri(db.Model):
    __tablename__ = "elestiriler"
    id = db.Column(db.Integer, primary_key=True)
    musteri_adi = db.Column(db.String(100), nullable=True)
    hedef = db.Column(db.String(40), default="Mezat")
    mesaj = db.Column(db.Text, nullable=False)
    durum = db.Column(db.String(20), default="Yeni")
    ip_adresi = db.Column(db.String(50), nullable=True)
    dukkan_kodu = db.Column(db.String(30), default="gumus")
    tarih = db.Column(db.DateTime, default=suan_utc)


class Muzik(db.Model):
    __tablename__ = "muzik"
    id = db.Column(db.Integer, primary_key=True)
    url = db.Column(db.String(300), nullable=False)


class SepetItem(db.Model):
    __tablename__ = "sepet_item"
    id = db.Column(db.Integer, primary_key=True)
    musteri_id = db.Column(db.Integer, db.ForeignKey("kullanici.id"), nullable=False, index=True)
    urun_id = db.Column(db.Integer, db.ForeignKey("urun.id"), nullable=False, index=True)
    eklenme_tarihi = db.Column(db.DateTime, default=suan_utc)


class UrunTakip(db.Model):
    __tablename__ = "urun_takip"
    id = db.Column(db.Integer, primary_key=True)
    musteri_id = db.Column(db.Integer, db.ForeignKey("kullanici.id"), nullable=False, index=True)
    urun_id = db.Column(db.Integer, db.ForeignKey("urun.id"), nullable=False, index=True)
    tarih = db.Column(db.DateTime, default=suan_utc)


class UrunAlimSozlesmesi(db.Model):
    __tablename__ = "urun_alim_sozlesmesi"
    id = db.Column(db.Integer, primary_key=True)
    sozlesme_no = db.Column(db.String(50), unique=True, nullable=False)
    teslim_eden_ad = db.Column(db.String(120), nullable=False)
    teslim_eden_tc = db.Column(db.String(20), nullable=False)
    teslim_eden_tel = db.Column(db.String(30), nullable=False)
    teslim_eden_iban = db.Column(db.String(40), nullable=True)
    teslim_eden_adres = db.Column(db.Text, nullable=True)
    urun_adi = db.Column(db.String(200), nullable=False)
    kategori = db.Column(db.String(100), default="Antika")
    ekspertiz_notu = db.Column(db.Text, nullable=True)
    tahmini_deger = db.Column(db.Float, default=0.0)
    komisyon_orani = db.Column(db.Float, default=15.0)
    yasal_taahhut = db.Column(db.Boolean, default=True)
    olusturma_tarihi = db.Column(db.DateTime, default=suan_utc)


class Ayar(db.Model):
    __tablename__ = "ayar"
    id = db.Column(db.Integer, primary_key=True)
    anahtar = db.Column(db.String(80), unique=True, nullable=False, index=True)
    deger = db.Column(db.Text, nullable=False, default="")


class IcerikMaddesi(db.Model):
    __tablename__ = "icerik_maddesi"
    id = db.Column(db.Integer, primary_key=True)
    tur = db.Column(db.String(30), nullable=False, index=True)
    sira = db.Column(db.Integer, nullable=False, default=1)
    baslik = db.Column(db.String(200), nullable=False, default="")
    metin = db.Column(db.Text, nullable=False, default="")


_ESKI_VARSAYILAN_REHBER = (
    ("1) Dükkan Seçimi", "Üst menüden Antika, Gümüş, Bijuteri, Saat/Tesbih veya diğer dükkanlar arasında tek dokunuşla geçiş yapın."),
    ("2) Canlı Mezatta Pey Verme", "Sahnedeki ürüne +%10, +%25 hızlı artış butonlarıyla veya kendi belirlediğiniz tutarla anında teklif verin."),
    ("3) Hemen Al & Sepet", "Süre bitimini beklemeden ürünü Hemen Al ile doğrudan kazanabilir veya Vitrin sayfasından ürünleri kıyaslayıp sepetinize ekleyebilirsiniz."),
    ("4) Ses & Müzik Kontrolü", "Sağ üst ve sahne kontrollerinden canlı sunucu anlatımını açabilir, dilerseniz arka plan müziğini değiştirebilirsiniz."),
    ("5) Güvenli Ödeme & Kargo", "Kazandığınız veya sepete eklediğiniz ürünler için sipariş formunu doldurun; ekibimiz WhatsApp üzerinden onay ve kargo takip kodunu iletir."),
)

_VARSAYILAN_REHBER = (
    ("🏛️ 17 CANLI SALON", "Üst şeritten veya ☰ Menü > Dükkanlar üzerinden 17 salona sayfa yenilemeden anında geçin (CANLI rozetli salonlarda aktif yayın vardır)."),
    ("🎵 SES & 4 İSTASYON RADYO", "Ekrana bir kez dokunarak yapay zeka sunucusunu dinleyin. Sağ üst 🎵 Müzik panelinden Taş Plak, Türk Sanat Müziği, Akustik veya Dinlendirici Fon seçin; anons sırasında müzik otomatik kısılır."),
    ("🟢 +%10 ARTIR", "Rekabet anında hesap yapmadan güncel fiyata tek dokunuşla %10 ekleyerek teklif verin (ilk teklifte e-posta doğrulamalı 30 saniyelik hızlı kayıt yapılır)."),
    ("🔵 SERBEST PEY & %XX GİZLİ EŞİK", 'İlk 2 dakikalık PAZARLIK turunda bütçenize özel teklif yazın. Hemen Al değerinin %XX gizli eşiğini yakalayan ilk koleksiyoner "Tam 12\'den Vurdunuz" sürpriziyle eseri anında kazanır!'),
    ("⚡ HEMEN AL & SON 60 SN", "Süreyi beklemeden Hemen Al ile eseri kapatın. Son 60 saniye karar turunda fiyat açılışa döner ve %10 artış zorunlu olur; son 10 saniyede gelen her pey süreyi +15 saniye uzatır."),
    ("🛒 SEPET, VİTRİN & ÖN TEKLİF", "Kazandığınız eserler Sepet'inize düşer (%20 KDV). Paylaşım, beğeni ve etkileşim hak edişi ile kazanılan kargo bedeli desteği (%15 ve %25 komisyonlu ürünlerde, 150 TL kargo bedeli üzerinden %10 / %20) uygulanır; ürün fiyatı üzerinden kargo indirimi yoktur. IBAN Kopyala veya 3D Secure POS ile ödeyin. Vitrin ve Katalog'dan ürün kıyaslayabilir, Ön Teklif bırakabilir, Eleştiri Odası'ndan doğrudan yönetime yazabilirsiniz."),
)

_VARSAYILAN_KURALLAR = (
    ("1. İşletmeci Sorumluluğu", "HAMİDOCANLI, 6563 sayılı kanun kapsamında Aracı Hizmet Sağlayıcıdır; ürünlerin mülkiyeti satıcıya/tedarikçiye aittir."),
    ("2. Tedarikçi Taahhüdü ve Cezai Şart", "Yayına ürün veren tedarikçi, ürünü mezat bitimine kadar rezerve etmekle yükümlüdür. Ürünü haricen satan, teslim etmeyen, kırık veya fotoğraftakinden farklı gönderen tedarikçiye son satış tutarı üzerinden %20 cezai şart fatura edilir ve sistemden süresiz men edilir."),
    ("3. Kargo ve Hasar Güvencesi", "Tedarikçi ürünü kargo taşımacılığına uygun darbe emici korumayla paketlemek zorundadır. Alıcı, kargo teslim anında paketi açarken kesintisiz video kaydı almakla yükümlüdür; videosuz hasar bildirimleri işleme alınmaz."),
    ("4. Güvenli Havuz Sistemi", "Alıcının ödediği bedel, ürün teslim edilip alıcı onay verene kadar HAMİDOCANLI havuz hesabında güvende tutulur."),
)


def icerik_maddesi_sozlugu(satir):
    return {"id": satir.id, "tur": satir.tur, "sira": satir.sira, "baslik": satir.baslik or "", "metin": satir.metin or ""}


_icerik_kilit = threading.Lock()
_ICERIK_TABLO_HAZIR = False
_ICERIK_RAM_TTL = 30.0
_icerik_ram_cache = {}


def icerik_maddeleri_onbellek_sil():
    with _icerik_kilit:
        _icerik_ram_cache.clear()


def icerik_maddelerini_hazirla():
    global _ICERIK_TABLO_HAZIR
    with _icerik_kilit:
        if not _ICERIK_TABLO_HAZIR:
            IcerikMaddesi.__table__.create(bind=db.engine, checkfirst=True)
            _ICERIK_TABLO_HAZIR = True
        if IcerikMaddesi.query.count() == 0:
            for sira, (baslik, metin) in enumerate(_VARSAYILAN_REHBER, start=1):
                db.session.add(IcerikMaddesi(tur="rehber", sira=sira, baslik=baslik, metin=metin))
            for sira, (baslik, metin) in enumerate(_VARSAYILAN_KURALLAR, start=1):
                db.session.add(IcerikMaddesi(tur="kural", sira=sira, baslik=baslik, metin=metin))
            db.session.commit()
            _icerik_ram_cache.clear()
            return
        rehber = (
            IcerikMaddesi.query.filter_by(tur="rehber")
            .order_by(IcerikMaddesi.sira.asc(), IcerikMaddesi.id.asc())
            .all()
        )
        mevcut = [(satir.baslik or "", satir.metin or "") for satir in rehber]
        if mevcut != list(_ESKI_VARSAYILAN_REHBER):
            return
        for satir in rehber:
            db.session.delete(satir)
        for sira, (baslik, metin) in enumerate(_VARSAYILAN_REHBER, start=1):
            db.session.add(IcerikMaddesi(tur="rehber", sira=sira, baslik=baslik, metin=metin))
        db.session.commit()
        _icerik_ram_cache.clear()


def icerik_maddelerini_oku(tur):
    simdi = time.monotonic()
    with _icerik_kilit:
        onbellek = _icerik_ram_cache.get(tur)
        if onbellek and (simdi - onbellek["ts"]) < _ICERIK_RAM_TTL:
            return [dict(m) for m in onbellek["veri"]]
    try:
        if not _ICERIK_TABLO_HAZIR:
            icerik_maddelerini_hazirla()
        satirlar = (
            IcerikMaddesi.query.filter_by(tur=tur)
            .order_by(IcerikMaddesi.sira.asc(), IcerikMaddesi.id.asc())
            .all()
        )
        sonuc = [icerik_maddesi_sozlugu(satir) for satir in satirlar]
        with _icerik_kilit:
            _icerik_ram_cache[tur] = {"ts": time.monotonic(), "veri": sonuc}
        return [dict(m) for m in sonuc]
    except Exception:
        db.session.rollback()
        yedek = _VARSAYILAN_REHBER if tur == "rehber" else _VARSAYILAN_KURALLAR
        return [{"id": 0, "tur": tur, "sira": sira, "baslik": baslik, "metin": metin} for sira, (baslik, metin) in enumerate(yedek, start=1)]


_TR_KUCUK_HARITA = str.maketrans("Iİ", "ıi")


def _tr_kucuk_ad(metin):
    temiz = re.sub(r"\[.*?\]", "", str(metin or "")).strip()
    temiz = " ".join(temiz.split())
    return temiz.translate(_TR_KUCUK_HARITA).lower()


def _tr_kullanici_bul_model(ham_ad):
    hedef = _tr_kucuk_ad(ham_ad)
    if not hedef:
        return None
    duz = " ".join(re.sub(r"\[.*?\]", "", str(ham_ad or "")).split())
    kayit = Kullanici.query.filter(
        Kullanici.silindi_mi.is_(False),
        Kullanici.ad_soyad == duz,
    ).first()
    if kayit is not None:
        return kayit
    for sat_id, sat_ad in db.session.query(Kullanici.id, Kullanici.ad_soyad).filter(
        Kullanici.silindi_mi.is_(False)
    ).all():
        if _tr_kucuk_ad(sat_ad) == hedef:
            return db.session.get(Kullanici, sat_id)
    return None


def urunu_kazanana_sepete_ekle(urun_id, kazanan_adi, kazanan_id=None):
    if not kazanan_adi or kazanan_adi in ["Yok", "None", "-", ""]:
        return
    if isinstance(kazanan_id, str):
        kazanan_id = kazanan_id.strip()
        kazanan_id = int(kazanan_id) if kazanan_id.isdigit() else None
    hedef_kullanici = db.session.get(Kullanici, kazanan_id) if kazanan_id else None
    if not hedef_kullanici:
        hedef_kullanici = _tr_kullanici_bul_model(kazanan_adi)
    urun = db.session.get(Urun, urun_id)
    if urun is not None:
        try:
            from tedarikci_havuzu import tedarikci_satis_senkronla

            tedarikci_satis_senkronla(
                urun,
                kazanan_adi=kazanan_adi,
                kazanan_id=hedef_kullanici.id if hedef_kullanici else kazanan_id,
                satis_fiyati=float(urun.guncel_fiyat or urun.acilis_fiyati or 0),
                kullanici=hedef_kullanici,
                commit=True,
            )
        except Exception as hata:
            print(f"[TEDARIKCI] sepet senkronu atlandi: {hata}", flush=True)
    if hedef_kullanici:
        var_mi = SepetItem.query.filter_by(musteri_id=hedef_kullanici.id, urun_id=urun_id).first()
        if not var_mi:
            db.session.add(SepetItem(musteri_id=hedef_kullanici.id, urun_id=urun_id))
            db.session.commit()
        if urun:
            from bizimhesap_service import bizimhesap_siparis_aktar

            satis_tutari = float(urun.guncel_fiyat or urun.acilis_fiyati or 0)
            socketio.start_background_task(
                bizimhesap_siparis_aktar,
                alici_ad=hedef_kullanici.ad_soyad,
                telefon=hedef_kullanici.telefon,
                email=hedef_kullanici.email,
                adres=hedef_kullanici.adres,
                urun_adi=urun.urun_adi,
                lot_no=urun.lot_no,
                satis_fiyati=satis_tutari,
                dukkan_kodu=urun.dukkan_kodu or "diger",
                urun_id=urun.id,
            )


_KURUMSAL_ALANLAR = (
    "sirketUnvani",
    "vergiDairesi",
    "mersisNo",
    "bankaAdi",
    "aliciAdi",
    "iban",
    "acikAdres",
    "haritaUrl",
    "telefon",
    "eposta",
)
_KURUMSAL_VARSAYILAN = {
    "sirketUnvani": "HAMİDOCANLI MEZAT (Şirket Resmi Ünvanı Girilecek)",
    "vergiDairesi": "Vergi Dairesi ve VKN Girilecek",
    "mersisNo": "MERSİS No Girilecek",
    "bankaAdi": "Banka Adı Girilecek",
    "aliciAdi": "Resmi Hesap Sahibi Ünvanı Girilecek",
    "iban": "TR00 0000 0000 0000 0000 0000 00",
    "acikAdres": "Açık Şirket / Galeri Adresi Girilecek, İstanbul",
    "haritaUrl": "https://maps.google.com/?q=Istanbul",
    "telefon": "+90 (5XX) XXX XX XX",
    "eposta": "info@hamidocanli.com",
}
_KURUMSAL_KILIT = threading.Lock()
_KURUMSAL_ANAHTAR = "kurumsal_bilgiler"
_KURUMSAL_TABLO_HAZIR = False
_KURUMSAL_RAM_TTL = 30.0
_KURUMSAL_RAM_CACHE = {"ts": 0.0, "veri": None}


def _kurumsal_bilgi_dosyasi():
    if os.path.isdir("/var/data"):
        os.makedirs("/var/data", exist_ok=True)
        return "/var/data/kurumsal_bilgiler.json"
    return os.path.join(basedir, "instance", "kurumsal_bilgiler.json")


def _kurumsal_kaydi_normallestir(gelen):
    kayit = dict(_KURUMSAL_VARSAYILAN)
    if not isinstance(gelen, dict):
        return kayit
    for alan in _KURUMSAL_ALANLAR:
        if gelen.get(alan) is None:
            continue
        metin = str(gelen.get(alan)).strip()
        if metin:
            kayit[alan] = metin
    return kayit


def _kurumsal_json_oku():
    try:
        with open(_kurumsal_bilgi_dosyasi(), "r", encoding="utf-8") as f:
            gelen = json.load(f)
    except (OSError, ValueError):
        gelen = {}
    return _kurumsal_kaydi_normallestir(gelen)


def kurumsal_bilgileri_oku():
    global _KURUMSAL_TABLO_HAZIR
    with _KURUMSAL_KILIT:
        if (
            _KURUMSAL_RAM_CACHE["veri"] is not None
            and (time.monotonic() - _KURUMSAL_RAM_CACHE["ts"]) < _KURUMSAL_RAM_TTL
        ):
            return dict(_KURUMSAL_RAM_CACHE["veri"])
        try:
            if not _KURUMSAL_TABLO_HAZIR:
                Ayar.__table__.create(bind=db.engine, checkfirst=True)
                _KURUMSAL_TABLO_HAZIR = True
            satir = Ayar.query.filter_by(anahtar=_KURUMSAL_ANAHTAR).first()
            if satir and str(satir.deger or "").strip():
                try:
                    sonuc = _kurumsal_kaydi_normallestir(json.loads(satir.deger))
                    _KURUMSAL_RAM_CACHE["veri"] = dict(sonuc)
                    _KURUMSAL_RAM_CACHE["ts"] = time.monotonic()
                    return sonuc
                except ValueError:
                    pass
            tasinan = _kurumsal_json_oku()
            metin = json.dumps(tasinan, ensure_ascii=False)
            if satir is None:
                db.session.add(Ayar(anahtar=_KURUMSAL_ANAHTAR, deger=metin))
            else:
                satir.deger = metin
            db.session.commit()
            _KURUMSAL_RAM_CACHE["veri"] = dict(tasinan)
            _KURUMSAL_RAM_CACHE["ts"] = time.monotonic()
            return tasinan
        except Exception as hata:
            db.session.rollback()
            print(f"[KURUMSAL] Veritabanı okunamadı, yedek dosyaya düşüldü: {hata}")
            return _kurumsal_json_oku()


def _iban_denetim_yaz(onceki, sonraki):
    izlenen = ("iban", "bankaAdi", "aliciAdi")
    if all((onceki.get(alan) or "") == (sonraki.get(alan) or "") for alan in izlenen):
        return
    if os.path.isdir("/var/data"):
        os.makedirs("/var/data", exist_ok=True)
        yol = "/var/data/iban_audit.log"
    else:
        os.makedirs(os.path.join(basedir, "instance"), exist_ok=True)
        yol = os.path.join(basedir, "instance", "iban_audit.log")
    satir = {
        "zaman": datetime.now().isoformat(timespec="seconds"),
        "ip": get_client_ip(),
        "once": {
            "unvan": onceki.get("sirketUnvani") or "",
            "banka": onceki.get("bankaAdi") or "",
            "alici": onceki.get("aliciAdi") or "",
            "iban": onceki.get("iban") or "",
        },
        "sonra": {
            "unvan": sonraki.get("sirketUnvani") or "",
            "banka": sonraki.get("bankaAdi") or "",
            "alici": sonraki.get("aliciAdi") or "",
            "iban": sonraki.get("iban") or "",
        },
    }
    with open(yol, "a", encoding="utf-8") as dosya:
        dosya.write(json.dumps(satir, ensure_ascii=False) + "\n")


def kurumsal_bilgileri_yaz(kayit):
    global _KURUMSAL_TABLO_HAZIR
    temiz = _kurumsal_kaydi_normallestir(kayit)
    metin = json.dumps(temiz, ensure_ascii=False)
    with _KURUMSAL_KILIT:
        if not _KURUMSAL_TABLO_HAZIR:
            Ayar.__table__.create(bind=db.engine, checkfirst=True)
            _KURUMSAL_TABLO_HAZIR = True
        satir = Ayar.query.filter_by(anahtar=_KURUMSAL_ANAHTAR).first()
        if satir is None:
            db.session.add(Ayar(anahtar=_KURUMSAL_ANAHTAR, deger=metin))
        else:
            satir.deger = metin
        db.session.commit()
        _KURUMSAL_RAM_CACHE["veri"] = dict(temiz)
        _KURUMSAL_RAM_CACHE["ts"] = time.monotonic()


def _kullanici_kolonu_var_mi(kolon):
    if IS_SQLITE:
        satirlar = db.session.execute(text("PRAGMA table_info(kullanici)")).fetchall()
        return any(str(satir[1]) == kolon for satir in satirlar)
    bulunan = db.session.execute(
        text(
            "SELECT 1 FROM information_schema.columns "
            "WHERE table_name = 'kullanici' AND column_name = :kolon"
        ),
        {"kolon": kolon},
    ).first()
    return bulunan is not None


def kullanici_ve_kara_liste_onar():
    KaraListe.__table__.create(bind=db.engine, checkfirst=True)
    zorunlu = (
        ("sozlesme_onay", "BOOLEAN DEFAULT TRUE"),
        ("otp_code", "VARCHAR(6)"),
        ("otp_bitis", "TIMESTAMP"),
        ("dogrulama_kodu", "VARCHAR(6)"),
        ("is_verified", "BOOLEAN DEFAULT FALSE"),
        ("cihaz_kodu", "VARCHAR(64)"),
        ("ip_adresi", "VARCHAR(50)"),
    )
    for kolon, tip in zorunlu:
        if _kullanici_kolonu_var_mi(kolon):
            continue
        db.session.execute(text(f"ALTER TABLE kullanici ADD COLUMN {kolon} {tip}"))
        db.session.commit()


def _urun_kolon_adlari():
    if IS_SQLITE:
        satirlar = db.session.execute(text("PRAGMA table_info(urun)")).fetchall()
        return {str(satir[1]) for satir in satirlar}
    bulunan = db.session.execute(
        text("SELECT column_name FROM information_schema.columns WHERE table_name = 'urun'")
    ).fetchall()
    return {str(satir[0]) for satir in bulunan}


def urun_vitrin_indekslerini_hazirla():
    kolonlar = _urun_kolon_adlari()
    adaylar = []
    if {"dukkan_kodu", "id"} <= kolonlar:
        adaylar.append("CREATE INDEX IF NOT EXISTS ix_urun_dukkan_id ON urun (dukkan_kodu, id)")
    if {"dukkan_kodu", "lot_no"} <= kolonlar:
        adaylar.append("CREATE INDEX IF NOT EXISTS ix_urun_dukkan_lot ON urun (dukkan_kodu, lot_no)")
    if {"dukkan_kodu", "durum", "lot_no"} <= kolonlar:
        adaylar.append(
            "CREATE INDEX IF NOT EXISTS ix_urun_dukkan_durum_lot ON urun (dukkan_kodu, durum, lot_no)"
        )
    if "kategori" in kolonlar:
        adaylar.append("CREATE INDEX IF NOT EXISTS ix_urun_kategori_arama ON urun (kategori)")
    for sql in adaylar:
        db.session.execute(text(sql))
    if adaylar:
        db.session.commit()


def _pg_kilit_suresi_ayarla(lock_ms=2500, stmt_ms=8000):
    if IS_SQLITE:
        return
    try:
        db.session.execute(text(f"SET LOCAL lock_timeout = '{int(lock_ms)}ms'"))
        db.session.execute(text(f"SET LOCAL statement_timeout = '{int(stmt_ms)}ms'"))
    except Exception:
        try:
            db.session.rollback()
        except Exception:
            pass


def _tablo_kolon_adlari(tablo):
    try:
        if IS_SQLITE:
            satirlar = db.session.execute(text(f"PRAGMA table_info({tablo})")).fetchall()
            return {str(s[1]).lower() for s in satirlar}
        satirlar = db.session.execute(
            text("SELECT column_name FROM information_schema.columns WHERE table_name = :t"),
            {"t": tablo},
        ).fetchall()
        return {str(s[0]).lower() for s in satirlar}
    except Exception:
        try:
            db.session.rollback()
        except Exception:
            pass
        return set()


def _kolon_tipi_text_mi(tablo, kolon):
    if IS_SQLITE:
        return True
    try:
        tip = db.session.execute(
            text(
                "SELECT data_type FROM information_schema.columns "
                "WHERE table_name = :t AND column_name = :k"
            ),
            {"t": tablo, "k": kolon},
        ).scalar()
        return str(tip or "").lower() == "text"
    except Exception:
        try:
            db.session.rollback()
        except Exception:
            pass
        return True


def veritabani_tablolari_onar():
    print("[BOOT] veritabani onarimi basladi", flush=True)
    with app.app_context():
        try:
            print("[BOOT] db.create_all basliyor", flush=True)
            _pg_kilit_suresi_ayarla()
            db.create_all()
            db.session.commit()
            print("[BOOT] db.create_all bitti", flush=True)
            db.session.remove()

            kullanici_ve_kara_liste_onar()
            db.session.remove()

            ek_kullanici_kolonlari = [
                ("kullanici", "is_verified", "BOOLEAN DEFAULT FALSE"),
                ("kullanici", "dogrulama_kodu", "VARCHAR(6)"),
                ("kullanici", "otp_code", "VARCHAR(6)"),
                ("kullanici", "otp_bitis", "TIMESTAMP"),
                ("kullanici", "is_banned", "BOOLEAN DEFAULT FALSE"),
            ]
            kolonlar = ek_kullanici_kolonlari + [
                ("kullanici", "ip_adresi", "VARCHAR(50)"),
                ("kullanici", "cihaz_kodu", "VARCHAR(64)"),
                ("kullanici", "sifre_hash", "VARCHAR(255)"),
                ("kullanici", "email", "VARCHAR(100)"),
                ("kullanici", "puan", "FLOAT DEFAULT 100.0"),
                ("kullanici", "bonus", "FLOAT DEFAULT 0.0"),
                ("kullanici", "durum", "VARCHAR(20) DEFAULT 'bekliyor'"),
                ("kullanici", "onayli_mi", "BOOLEAN DEFAULT FALSE"),
                ("kullanici", "sozlesme_onay", "BOOLEAN DEFAULT TRUE"),
                ("kullanici", "kayit_tarihi", "TIMESTAMP DEFAULT CURRENT_TIMESTAMP"),
                ("kullanici", "silindi_mi", "BOOLEAN DEFAULT FALSE"),
                ("kullanici", "silinme_tarihi", "TIMESTAMP"),
                ("urun", "dukkan_kodu", "VARCHAR(30) DEFAULT 'gumus'"),
                ("urun", "hemen_al_fiyati", "FLOAT DEFAULT 0.0"),
                ("urun", "kazanan_adi", "VARCHAR(100) DEFAULT 'Yok'"),
                ("urun", "kazanan_id", "INTEGER"),
                ("urun", "guncel_fiyat", "FLOAT DEFAULT 0.0"),
                ("urun", "tedarikci_id", "INTEGER"),
                ("urun", "kaynak_tipi", "VARCHAR(50) DEFAULT 'manuel'"),
                ("urun", "stok_adedi", "INTEGER DEFAULT 1"),
                ("urun", "xml_kaynak_url", "VARCHAR(500)"),
                ("urun", "siparis_durumu", "VARCHAR(30) DEFAULT 'Odeme_Bekliyor'"),
                ("urun", "kargo_takip_no", "VARCHAR(100)"),
                ("urun", "kargo_firmasi", "VARCHAR(50) DEFAULT 'Yurtiçi Kargo'"),
                ("urun", "kargo_barkod_url", "TEXT"),
                ("urun", "silindi_mi", "BOOLEAN DEFAULT FALSE"),
                ("urun", "silinme_tarihi", "TIMESTAMP"),
                ("urun", "satis_tarihi", "TIMESTAMP"),
                ("on_teklif", "dukkan_kodu", "VARCHAR(30) DEFAULT 'gumus'"),
                ("on_teklif", "musteri_id", "INTEGER"),
                ("teklif", "dukkan_kodu", "VARCHAR(30) DEFAULT 'gumus'"),
                ("teklif", "musteri_id", "INTEGER"),
                ("teklif", "ip_adresi", "VARCHAR(50)"),
                ("sikayet_oneri", "ip_adresi", "VARCHAR(50)"),
            ]
            mevcut_kolon_haritasi = {}
            eklenen_kolon_sayisi = 0
            for tablo, kolon, tip in kolonlar:
                if tablo not in mevcut_kolon_haritasi:
                    mevcut_kolon_haritasi[tablo] = _tablo_kolon_adlari(tablo)
                if kolon.lower() in mevcut_kolon_haritasi[tablo]:
                    continue
                try:
                    _pg_kilit_suresi_ayarla()
                    if IS_SQLITE:
                        db.session.execute(text(f"ALTER TABLE {tablo} ADD COLUMN {kolon} {tip}"))
                    else:
                        db.session.execute(text(f"ALTER TABLE {tablo} ADD COLUMN IF NOT EXISTS {kolon} {tip}"))
                    db.session.commit()
                    mevcut_kolon_haritasi[tablo].add(kolon.lower())
                    eklenen_kolon_sayisi += 1
                except Exception:
                    db.session.rollback()
            db.session.remove()

            if eklenen_kolon_sayisi > 0:
                for upd in (
                    "UPDATE kullanici SET is_verified = TRUE WHERE onayli_mi = TRUE AND (is_verified IS NULL OR is_verified = FALSE)",
                    "UPDATE kullanici SET is_banned = TRUE WHERE durum = 'engellendi' AND (is_banned IS NULL OR is_banned = FALSE)",
                    "UPDATE urun SET kaynak_tipi = 'manuel' WHERE kaynak_tipi IS NULL OR kaynak_tipi = ''",
                ):
                    try:
                        _pg_kilit_suresi_ayarla()
                        db.session.execute(text(upd))
                        db.session.commit()
                    except Exception:
                        db.session.rollback()
                db.session.remove()

            try:
                from moduller.xml_ve_botlar.stok_senkron import xml_hemen_al_bosluklarini_doldur

                xml_hemen_al_bosluklarini_doldur()
            except Exception:
                db.session.rollback()
            finally:
                db.session.remove()

            if not IS_SQLITE:
                for kolon_adi in ("video", "ses_dosyasi"):
                    if not _kolon_tipi_text_mi("urun", kolon_adi):
                        try:
                            _pg_kilit_suresi_ayarla()
                            db.session.execute(text(f"ALTER TABLE urun ALTER COLUMN {kolon_adi} TYPE TEXT"))
                            db.session.commit()
                        except Exception:
                            db.session.rollback()
                db.session.remove()
        except Exception as hata:
            db.session.rollback()
            print(f"[BOOT] veritabani onarim hatasi: {hata}", flush=True)
        finally:
            db.session.remove()
        try:
            icerik_maddelerini_hazirla()
        except Exception:
            try:
                db.session.rollback()
            except Exception:
                pass
        finally:
            db.session.remove()
        try:
            _pg_kilit_suresi_ayarla()
            urun_vitrin_indekslerini_hazirla()
            from moduller.web_panel.guvenlik import ban_kalintilarini_temizle

            ban_kalintilarini_temizle()
            print("[BOOT] veritabani onarimi bitti", flush=True)
        except Exception:
            try:
                db.session.rollback()
            except Exception:
                pass
        finally:
            try:
                db.session.remove()
            except Exception:
                pass


_veritabani_onarim_kilit = threading.Lock()
_veritabani_onarim_basladi = False


def veritabani_onarimini_bir_kez_baslat():
    global _veritabani_onarim_basladi
    with _veritabani_onarim_kilit:
        if _veritabani_onarim_basladi:
            return
        _veritabani_onarim_basladi = True

    def _calistir():
        try:
            veritabani_tablolari_onar()
        except Exception as hata:
            print(f"[BOOT] veritabani onarimi tamamlanamadi: {hata}", flush=True)

    print("[BOOT] veritabani onarimi zamanlandi", flush=True)
    socketio.start_background_task(_calistir)

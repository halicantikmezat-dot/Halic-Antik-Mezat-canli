"""Bağlantı kodu, platform slotu ve kayıtsız pey günlüğü.

Üye tablosu `kullanici`dir. Yeni alanlar modele yazılmaz; okuma ve yazma
doğrudan SQL ile yapılır. Mevcut sütunlara DROP, RENAME veya tip değişikliği yok.
"""

import os
import secrets
import threading
import time

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from moduller.cekirdek import IS_SQLITE, app, basedir, db

ANAHTAR = "sosyal_uyelik_kilidi_aktif"
BAYRAK_DOSYASI = os.path.join(basedir, "instance", "sosyal_uyelik_kilidi.flag")
HARFLER = "ABCDEFGHJKLMNPQRSTUVWXYZ"
RAKAMLAR = "23456789"
ALFABE = HARFLER + RAKAMLAR
KOLONLAR = {
    "tiktok": "tiktok_nik",
    "instagram": "instagram_nik",
    "youtube": "youtube_nik",
    "facebook": "facebook_nik",
    "kick": "kick_nik",
}
PLATFORM_ADLARI = (
    ("tiktok", "TikTok"),
    ("instagram", "Instagram"),
    ("youtube", "YouTube"),
    ("facebook", "Facebook"),
    ("kick", "Kick"),
)
_KOD_SUTUNLARI = (
    ("uye_baglanti_kodu", "VARCHAR(10)"),
    ("tiktok_nik", "VARCHAR(80)"),
    ("instagram_nik", "VARCHAR(80)"),
    ("youtube_nik", "VARCHAR(80)"),
    ("facebook_nik", "VARCHAR(80)"),
    ("kick_nik", "VARCHAR(80)"),
)
_INDEKSLER = (
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_kullanici_uye_baglanti_kodu ON kullanici (uye_baglanti_kodu)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_kullanici_tiktok_nik ON kullanici (tiktok_nik)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_kullanici_instagram_nik ON kullanici (instagram_nik)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_kullanici_youtube_nik ON kullanici (youtube_nik)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_kullanici_facebook_nik ON kullanici (facebook_nik)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_kullanici_kick_nik ON kullanici (kick_nik)",
)

_KILIT = threading.Lock()
_SEMA_HAZIR = False
_ARKA_PLAN_BASLADI = False
_SON_HAZIRLIK_HATA = 0.0
_BAYRAK = True
_BAYRAK_MTIME = None
_LOG_SON = {}
_LOG_KILIT = threading.Lock()


def sema_hazir_mi():
    return _SEMA_HAZIR


def kod_uret():
    """0, O, 1 ve I olmadan, en az bir harf ve bir rakam içeren 5 haneli kod."""
    parcalar = [secrets.choice(HARFLER), secrets.choice(RAKAMLAR)]
    parcalar.extend(secrets.choice(ALFABE) for _ in range(3))
    secrets.SystemRandom().shuffle(parcalar)
    return "".join(parcalar)


def kod_gecerli_mi(kod):
    metin = str(kod or "").strip().upper()
    if len(metin) != 5:
        return False
    if any(harf not in ALFABE for harf in metin):
        return False
    return any(harf in HARFLER for harf in metin) and any(harf in RAKAMLAR for harf in metin)


def platform_anahtari(ham):
    temiz = str(ham or "").strip().strip("[]").strip().lower()
    return {
        "tiktok": "tiktok",
        "instagram": "instagram",
        "insta": "instagram",
        "ig": "instagram",
        "youtube": "youtube",
        "you tube": "youtube",
        "facebook": "facebook",
        "fb": "facebook",
        "kick": "kick",
    }.get(temiz, "")


def _eski_nik(ham):
    """Eski casefold kaydı. Yalnızca geriye dönük arama için."""
    metin = str(ham or "").replace("\u200b", "").strip()
    if metin.startswith("@"):
        metin = metin[1:].strip()
    metin = " ".join(metin.split())
    return metin.casefold()[:80]


def _nik_govdesi(ham):
    metin = str(ham or "").replace("\u200b", "").replace("\ufeff", "").strip()
    metin = metin.lstrip("@").strip()
    metin = " ".join(metin.split()).strip(".,!?").strip()
    return metin


def norm_nik(ham):
    from moduller.sosyal_uyelik_kilidi.tekil_pey import turkce_kucuk

    metin = turkce_kucuk(_nik_govdesi(ham))
    metin = " ".join(metin.split()).strip(".,!?").strip()
    return metin[:80]


def _ascii_nik(ham):
    from moduller.sosyal_uyelik_kilidi.tekil_pey import ascii_kucuk

    metin = ascii_kucuk(_nik_govdesi(ham))
    metin = " ".join(metin.split()).strip(".,!?").strip()
    return metin[:80]


def nik_bicimleri(ham):
    """Türkçe (ı) ve ASCII (i) katları birlikte aranır. ISMAIL ile ismail aynı kişidir."""
    bulunan = []
    adaylar = [norm_nik(ham), _ascii_nik(ham), _eski_nik(ham)]
    for ad in list(adaylar):
        if not ad:
            continue
        adaylar.append(ad.replace("ı", "i"))
        adaylar.append(ad.replace("i", "ı"))
    for ad in adaylar:
        temiz = str(ad or "")[:80]
        if temiz and temiz not in bulunan:
            bulunan.append(temiz)
    return bulunan


def norm_kod(ham):
    metin = str(ham or "").strip().upper().replace("[", "").replace("]", "")
    metin = "".join(metin.split())
    return metin if kod_gecerli_mi(metin) else ""


def kilit_aktif_mi():
    """Dosya damgası değişmediyse bellekten döner. Kapalı şalter bir sonraki yorumda eski akışa bırakır."""
    global _BAYRAK, _BAYRAK_MTIME
    try:
        mtime = os.stat(BAYRAK_DOSYASI).st_mtime_ns
    except OSError:
        return True
    if mtime != _BAYRAK_MTIME:
        _BAYRAK_MTIME = mtime
        try:
            with open(BAYRAK_DOSYASI, "r", encoding="utf-8") as dosya:
                _BAYRAK = dosya.read().strip() not in ("0", "false", "hayir", "kapali")
        except OSError:
            _BAYRAK = True
    return _BAYRAK


def _dosyaya_yaz(aktif):
    global _BAYRAK, _BAYRAK_MTIME
    os.makedirs(os.path.dirname(BAYRAK_DOSYASI), exist_ok=True)
    with open(BAYRAK_DOSYASI, "w", encoding="utf-8") as dosya:
        dosya.write("1" if aktif else "0")
    _BAYRAK = bool(aktif)
    try:
        _BAYRAK_MTIME = os.stat(BAYRAK_DOSYASI).st_mtime_ns
    except OSError:
        _BAYRAK_MTIME = None


def _ayara_yaz(aktif):
    from moduller.web_panel.modeller import Ayar

    deger = "1" if aktif else "0"
    satir = Ayar.query.filter_by(anahtar=ANAHTAR).first()
    if satir is None:
        db.session.add(Ayar(anahtar=ANAHTAR, deger=deger))
    else:
        satir.deger = deger
    db.session.commit()


def kilidi_kaydet(aktif):
    _dosyaya_yaz(bool(aktif))
    _ayara_yaz(bool(aktif))
    return bool(aktif)


def bayragi_yukle():
    aktif = True
    try:
        from moduller.web_panel.modeller import Ayar

        satir = Ayar.query.filter_by(anahtar=ANAHTAR).first()
        if satir is not None:
            aktif = str(satir.deger or "").strip() not in ("0", "false", "hayir", "kapali")
        else:
            _ayara_yaz(True)
            aktif = True
    except Exception as hata:
        print(f"[SOSYAL UYELIK] salter okunamadi, acik kaldi: {hata}", flush=True)
        try:
            db.session.rollback()
        except Exception:
            pass
        aktif = True
    try:
        _dosyaya_yaz(aktif)
    except Exception as hata:
        print(f"[SOSYAL UYELIK] salter dosyasi yazilamadi: {hata}", flush=True)
    return aktif


def _silinmemis_sarti():
    if IS_SQLITE:
        return "(silindi_mi IS NULL OR silindi_mi = 0)"
    return "(silindi_mi IS NULL OR silindi_mi = FALSE)"


def _kolon_var_mi(kolon):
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


def _kolon_ekle(kolon, tip):
    if kolon not in {ad for ad, _tip in _KOD_SUTUNLARI}:
        return
    sql = f"ALTER TABLE kullanici ADD COLUMN IF NOT EXISTS {kolon} {tip} DEFAULT NULL"
    try:
        db.session.execute(text(sql))
        db.session.commit()
        return
    except Exception:
        db.session.rollback()
    if _kolon_var_mi(kolon):
        return
    db.session.execute(text(f"ALTER TABLE kullanici ADD COLUMN {kolon} {tip} DEFAULT NULL"))
    db.session.commit()


def _gunlugu_kur():
    if IS_SQLITE:
        sql = (
            "CREATE TABLE IF NOT EXISTS kayitsiz_pey_denemesi ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT,"
            "platform VARCHAR(40),"
            "nik VARCHAR(80),"
            "mesaj VARCHAR(500),"
            "dukkan VARCHAR(40),"
            "olusturma TIMESTAMP DEFAULT CURRENT_TIMESTAMP,"
            "baglandi_mi INTEGER DEFAULT 0,"
            "baglanan_uye_id INTEGER)"
        )
    else:
        sql = (
            "CREATE TABLE IF NOT EXISTS kayitsiz_pey_denemesi ("
            "id BIGSERIAL PRIMARY KEY,"
            "platform VARCHAR(40),"
            "nik VARCHAR(80),"
            "mesaj VARCHAR(500),"
            "dukkan VARCHAR(40),"
            "olusturma TIMESTAMP DEFAULT CURRENT_TIMESTAMP,"
            "baglandi_mi INTEGER DEFAULT 0,"
            "baglanan_uye_id INTEGER)"
        )
    db.session.execute(text(sql))
    db.session.commit()


def semayi_hazirla():
    """Yeni sütun, indeks ve günlük tablosu. Mevcut sütunlara dokunmaz."""
    global _SEMA_HAZIR
    if IS_SQLITE:
        try:
            db.session.execute(text("PRAGMA busy_timeout = 3000"))
        except Exception:
            db.session.rollback()
    for kolon, tip in _KOD_SUTUNLARI:
        _kolon_ekle(kolon, tip)
    for sql in _INDEKSLER:
        try:
            db.session.execute(text(sql))
            db.session.commit()
        except Exception as hata:
            db.session.rollback()
            print(f"[SOSYAL UYELIK] indeks atlandi: {hata}", flush=True)
    _gunlugu_kur()
    _SEMA_HAZIR = True
    return True


def arka_planda_hazirla(flask_app=None):
    global _ARKA_PLAN_BASLADI, _SON_HAZIRLIK_HATA
    with _KILIT:
        if _ARKA_PLAN_BASLADI:
            # Şema hazırlığı hata verdiyse en fazla 30 sn'de bir yeniden denenir.
            if _SEMA_HAZIR or not _SON_HAZIRLIK_HATA or (time.time() - _SON_HAZIRLIK_HATA) < 30:
                return
            _SON_HAZIRLIK_HATA = time.time()
        _ARKA_PLAN_BASLADI = True
    uygulama = flask_app or app

    def _calis():
        global _SON_HAZIRLIK_HATA
        with uygulama.app_context():
            try:
                semayi_hazirla()
                bayragi_yukle()
                bos_kodlari_doldur()
            except Exception as hata:
                print(f"[SOSYAL UYELIK] hazirlik atlandi: {hata}", flush=True)
                if not _SEMA_HAZIR:
                    _SON_HAZIRLIK_HATA = time.time()
                try:
                    db.session.rollback()
                except Exception:
                    pass
            finally:
                try:
                    db.session.remove()
                except Exception:
                    pass

    threading.Thread(target=_calis, name="sosyal-uyelik-hazirlik", daemon=True).start()


def kodlari_getir(uye_idler):
    if not uye_idler or (not _SEMA_HAZIR and not _kolon_var_mi("uye_baglanti_kodu")):
        return {}
    temiz = []
    for ham in uye_idler:
        try:
            sayi = int(ham)
        except (TypeError, ValueError):
            continue
        if sayi > 0:
            temiz.append(sayi)
    if not temiz:
        return {}
    yerler = ",".join(str(int(sayi)) for sayi in temiz)
    satirlar = db.session.execute(
        text(f"SELECT id, uye_baglanti_kodu FROM kullanici WHERE id IN ({yerler})")
    ).fetchall()
    return {int(satir[0]): str(satir[1] or "") for satir in satirlar}


def uye_sosyal_ozeti(uye_idler):
    """Bağlantı kodu ve dolu platform nikleri. Şema dar ise yalnızca kod döner."""
    if not uye_idler or (not _SEMA_HAZIR and not _kolon_var_mi("uye_baglanti_kodu")):
        return {}
    temiz = []
    for ham in uye_idler:
        try:
            sayi = int(ham)
        except (TypeError, ValueError):
            continue
        if sayi > 0:
            temiz.append(sayi)
    if not temiz:
        return {}
    yerler = ",".join(str(int(sayi)) for sayi in temiz)
    kolonlar = ", ".join(KOLONLAR[anahtar] for anahtar, _ad in PLATFORM_ADLARI)
    try:
        satirlar = db.session.execute(
            text(
                f"SELECT id, uye_baglanti_kodu, {kolonlar} "
                f"FROM kullanici WHERE id IN ({yerler})"
            )
        ).fetchall()
    except Exception:
        db.session.rollback()
        return {
            kimlik: {"kod": kod, "nikler": {}}
            for kimlik, kod in kodlari_getir(temiz).items()
        }
    ozet = {}
    for satir in satirlar:
        nikler = {}
        for sira, (anahtar, _ad) in enumerate(PLATFORM_ADLARI):
            deger = str(satir[2 + sira] or "").strip()
            if deger:
                nikler[KOLONLAR[anahtar]] = deger
        ozet[int(satir[0])] = {"kod": str(satir[1] or "").strip(), "nikler": nikler}
    return ozet


def _uye_satiri(kolon, ad, birlesik=False):
    if birlesik:
        sorgu = (
            f"SELECT id, ad_soyad FROM kullanici WHERE REPLACE({kolon}, :birlesik, '') = :nik "
            f"AND {_silinmemis_sarti()} LIMIT 1"
        )
        parametre = {"nik": ad, "birlesik": "\u0307"}
    else:
        sorgu = (
            f"SELECT id, ad_soyad FROM kullanici WHERE {kolon} = :nik "
            f"AND {_silinmemis_sarti()} LIMIT 1"
        )
        parametre = {"nik": ad}
    satir = db.session.execute(text(sorgu), parametre).first()
    if satir is None:
        return None
    return {"id": int(satir[0]), "ad": str(satir[1] or "").strip()}


def uye_bul(platform, nik, yedek_nik=""):
    """Önce birincil nik, eşleşmezse yedek (TikTok görünen ad) aranır."""
    anahtar = platform_anahtari(platform)
    kolon = KOLONLAR.get(anahtar)
    if not kolon or not _SEMA_HAZIR:
        return None
    bicimler = []
    for ham in (nik, yedek_nik):
        for ad in nik_bicimleri(ham):
            if ad not in bicimler:
                bicimler.append(ad)
    if not bicimler:
        return None
    for ad in bicimler:
        bulunan = _uye_satiri(kolon, ad)
        if bulunan:
            return bulunan
    for ad in bicimler:
        bulunan = _uye_satiri(kolon, ad, birlesik=True)
        if bulunan:
            return bulunan
    return None


def _kod_sahibi(kod):
    satir = db.session.execute(
        text(
            f"SELECT id, ad_soyad FROM kullanici WHERE uye_baglanti_kodu = :kod AND {_silinmemis_sarti()} LIMIT 1"
        ),
        {"kod": kod},
    ).first()
    if satir is None:
        return None
    return {"id": int(satir[0]), "ad": str(satir[1] or "").strip()}


def bagla_nik(platform, nik, kod):
    """Slot boşsa bir kez bağlar. Dolu slotun üzerine yazmaz."""
    anahtar = platform_anahtari(platform)
    kolon = KOLONLAR.get(anahtar)
    ad = norm_nik(nik)
    temiz_kod = norm_kod(kod)
    if not kolon or not ad or not temiz_kod:
        return {"oldu": False, "neden": "Platform, nik veya kod geçersiz."}
    sahip = _kod_sahibi(temiz_kod)
    if sahip is None:
        return {"oldu": False, "neden": "Kod bulunamadı."}
    mevcut = db.session.execute(
        text(f"SELECT {kolon} FROM kullanici WHERE id = :id"),
        {"id": sahip["id"]},
    ).scalar()
    mevcut_nik = norm_nik(mevcut or "")
    if mevcut_nik:
        if mevcut_nik == ad:
            return {"oldu": True, "neden": "Bu nik zaten bu üyeye kilitli.", "uye_id": sahip["id"], "ad": sahip["ad"]}
        return {"oldu": False, "neden": "Bu platform slotu kilitli.", "uye_id": sahip["id"]}
    for aday in nik_bicimleri(nik):
        baska = db.session.execute(
            text(
                f"SELECT id FROM kullanici WHERE ({kolon} = :nik OR REPLACE({kolon}, :birlesik, '') = :nik) "
                "AND id != :id LIMIT 1"
            ),
            {"nik": aday, "id": sahip["id"], "birlesik": "\u0307"},
        ).first()
        if baska is not None:
            return {"oldu": False, "neden": "Bu nik başka bir üyeye kilitli."}
    sonuc = db.session.execute(
        text(
            f"UPDATE kullanici SET {kolon} = :nik WHERE id = :id AND {kolon} IS NULL"
        ),
        {"nik": ad, "id": sahip["id"]},
    )
    db.session.commit()
    if not sonuc.rowcount:
        return {"oldu": False, "neden": "Bu platform slotu kilitli.", "uye_id": sahip["id"]}
    return {"oldu": True, "neden": "Nik bağlandı.", "uye_id": sahip["id"], "ad": sahip["ad"], "platform": anahtar}


def slotu_sifirla(uye_id, platform):
    anahtar = platform_anahtari(platform)
    kolon = KOLONLAR.get(anahtar)
    try:
        kimlik = int(uye_id)
    except (TypeError, ValueError):
        return False
    if not kolon or kimlik <= 0:
        return False
    db.session.execute(
        text(f"UPDATE kullanici SET {kolon} = NULL WHERE id = :id"),
        {"id": kimlik},
    )
    db.session.commit()
    return True


def nik_elle_yaz(uye_id, platform, ham):
    """Profil ve yönetim ekranından nik yazar. Baştaki @ ve fazla boşluk düşer."""
    anahtar = platform_anahtari(platform)
    kolon = KOLONLAR.get(anahtar)
    try:
        kimlik = int(uye_id)
    except (TypeError, ValueError):
        return {"oldu": False, "mesaj": "Üye bulunamadı."}
    if not kolon or kimlik <= 0:
        return {"oldu": False, "mesaj": "Platform tanınmadı."}
    ad = norm_nik(ham)
    if not ad:
        return {"oldu": False, "mesaj": "Kullanıcı adı boş olamaz."}
    var = db.session.execute(
        text(f"SELECT id FROM kullanici WHERE id = :id AND {_silinmemis_sarti()}"),
        {"id": kimlik},
    ).first()
    if var is None:
        return {"oldu": False, "mesaj": "Üye bulunamadı."}
    for aday in nik_bicimleri(ham):
        baska = db.session.execute(
            text(
                f"SELECT id FROM kullanici WHERE ({kolon} = :nik OR REPLACE({kolon}, :birlesik, '') = :nik) "
                "AND id != :id LIMIT 1"
            ),
            {"nik": aday, "id": kimlik, "birlesik": "\u0307"},
        ).first()
        if baska is not None:
            return {
                "oldu": False,
                "cakisma": True,
                "mesaj": "Bu sosyal medya hesabı başka bir üyeye bağlı.",
            }
    try:
        db.session.execute(
            text(f"UPDATE kullanici SET {kolon} = :nik WHERE id = :id"),
            {"nik": ad, "id": kimlik},
        )
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return {
            "oldu": False,
            "cakisma": True,
            "mesaj": "Bu sosyal medya hesabı başka bir üyeye bağlı.",
        }
    except Exception:
        db.session.rollback()
        return {"oldu": False, "mesaj": "Sosyal hesap kaydedilemedi."}
    return {"oldu": True, "mesaj": f"Bağlı: @{ad}", "platform": anahtar, "nik": ad}


def kodu_garanti_et(uye_id):
    """Yalnızca kodu boş olan kayda yazar."""
    try:
        kimlik = int(uye_id)
    except (TypeError, ValueError):
        return ""
    if kimlik <= 0:
        return ""
    var_olan = db.session.execute(
        text("SELECT uye_baglanti_kodu FROM kullanici WHERE id = :id"),
        {"id": kimlik},
    ).scalar()
    if str(var_olan or "").strip():
        return str(var_olan).strip()
    for _deneme in range(12):
        kod = kod_uret()
        try:
            sonuc = db.session.execute(
                text(
                    "UPDATE kullanici SET uye_baglanti_kodu = :kod "
                    "WHERE id = :id AND uye_baglanti_kodu IS NULL"
                ),
                {"kod": kod, "id": kimlik},
            )
            db.session.commit()
        except Exception:
            db.session.rollback()
            continue
        if sonuc.rowcount:
            return kod
        var_olan = db.session.execute(
            text("SELECT uye_baglanti_kodu FROM kullanici WHERE id = :id"),
            {"id": kimlik},
        ).scalar()
        if str(var_olan or "").strip():
            return str(var_olan).strip()
    return ""


def bos_kodlari_doldur(limit=50000):
    """Kodu boş kayıtlara tek seferlik kod verir. Dolu kodlara dokunmaz."""
    if not _kolon_var_mi("uye_baglanti_kodu"):
        return 0
    verilen = 0
    while verilen < limit:
        satirlar = db.session.execute(
            text(
                "SELECT id FROM kullanici WHERE uye_baglanti_kodu IS NULL "
                f"AND {_silinmemis_sarti()} ORDER BY id ASC LIMIT 100"
            )
        ).fetchall()
        if not satirlar:
            break
        for satir in satirlar:
            if kodu_garanti_et(satir[0]):
                verilen += 1
        if len(satirlar) < 100:
            break
    return verilen


def kodu_yenile(uye_id):
    try:
        kimlik = int(uye_id)
    except (TypeError, ValueError):
        return ""
    var_mi = db.session.execute(
        text(f"SELECT id FROM kullanici WHERE id = :id AND {_silinmemis_sarti()}"),
        {"id": kimlik},
    ).first()
    if var_mi is None:
        return ""
    for _deneme in range(12):
        kod = kod_uret()
        try:
            db.session.execute(
                text("UPDATE kullanici SET uye_baglanti_kodu = :kod WHERE id = :id"),
                {"kod": kod, "id": kimlik},
            )
            db.session.commit()
            return kod
        except Exception:
            db.session.rollback()
    return ""


def kodu_aktar(kod, hedef_id):
    """Kodu eski sahibinden temizler, hedefe çakışmasız işler, eskiye yeni kod verir."""
    temiz = norm_kod(kod)
    try:
        hedef = int(hedef_id)
    except (TypeError, ValueError):
        return {"oldu": False, "neden": "Hedef üye geçersiz."}
    if not temiz or hedef <= 0:
        return {"oldu": False, "neden": "Kod veya hedef üye geçersiz."}
    hedef_var = db.session.execute(
        text(f"SELECT id FROM kullanici WHERE id = :id AND {_silinmemis_sarti()}"),
        {"id": hedef},
    ).first()
    if hedef_var is None:
        return {"oldu": False, "neden": "Hedef üye bulunamadı."}
    sahip = _kod_sahibi(temiz)
    kaynak_id = sahip["id"] if sahip else None
    if kaynak_id == hedef:
        return {"oldu": True, "neden": "Kod zaten bu üyede.", "kod": temiz, "uye_id": hedef}
    try:
        if kaynak_id:
            db.session.execute(
                text(
                    "UPDATE kullanici SET uye_baglanti_kodu = NULL "
                    "WHERE id = :id AND uye_baglanti_kodu = :kod"
                ),
                {"id": kaynak_id, "kod": temiz},
            )
        db.session.execute(
            text("UPDATE kullanici SET uye_baglanti_kodu = NULL WHERE id = :id"),
            {"id": hedef},
        )
        sonuc = db.session.execute(
            text(
                "UPDATE kullanici SET uye_baglanti_kodu = :kod "
                "WHERE id = :id AND uye_baglanti_kodu IS NULL"
            ),
            {"kod": temiz, "id": hedef},
        )
        if not sonuc.rowcount:
            db.session.rollback()
            return {"oldu": False, "neden": "Kod hedefe yazılamadı."}
        db.session.commit()
    except Exception:
        db.session.rollback()
        return {"oldu": False, "neden": "Kod aktarılamadı."}
    if kaynak_id:
        kodu_garanti_et(kaynak_id)
    return {"oldu": True, "neden": "Kod aktarıldı.", "kod": temiz, "uye_id": hedef, "eski_uye_id": kaynak_id}


def profil_paketi(uye_id, kod_yoksa_uret=True):
    try:
        kimlik = int(uye_id)
    except (TypeError, ValueError):
        return None
    if kod_yoksa_uret:
        kodu_garanti_et(kimlik)
    kolonlar = [KOLONLAR[anahtar] for anahtar, _ad in PLATFORM_ADLARI]
    kolon_sql = ", ".join(["uye_baglanti_kodu"] + kolonlar)
    satir = db.session.execute(
        text(f"SELECT id, ad_soyad, {kolon_sql} FROM kullanici WHERE id = :id"),
        {"id": kimlik},
    ).first()
    if satir is None:
        return None
    kod = str(satir[2] or "").strip()
    slotlar = []
    for sira, (anahtar, ad) in enumerate(PLATFORM_ADLARI):
        nik = str(satir[3 + sira] or "").strip()
        slotlar.append({
            "platform": anahtar,
            "ad": ad,
            "nik": nik,
            "bagli": bool(nik),
        })
    return {
        "uye_id": int(satir[0]),
        "ad_soyad": str(satir[1] or ""),
        "kod": kod,
        "gorunen": f"[{kod}]" if kod else "",
        "platformlar": slotlar,
    }


def uyeleri_listele(limit=400):
    kolonlar = ", ".join(KOLONLAR.values())
    satirlar = db.session.execute(
        text(
            "SELECT id, ad_soyad, telefon, email, uye_baglanti_kodu, "
            f"{kolonlar} FROM kullanici WHERE {_silinmemis_sarti()} "
            "ORDER BY id DESC LIMIT :n"
        ),
        {"n": int(limit)},
    ).fetchall()
    liste = []
    for satir in satirlar:
        kod = str(satir[4] or "").strip()
        ad = str(satir[1] or "").strip()
        liste.append({
            "id": int(satir[0]),
            "ad_soyad": ad,
            "gorunen": f"[{kod}] {ad}".strip() if kod else ad,
            "telefon": str(satir[2] or ""),
            "email": str(satir[3] or ""),
            "baglanti_kodu": kod,
            "tiktok_nik": str(satir[5] or ""),
            "instagram_nik": str(satir[6] or ""),
            "youtube_nik": str(satir[7] or ""),
            "facebook_nik": str(satir[8] or ""),
            "kick_nik": str(satir[9] or ""),
        })
    return liste


def deneme_yaz(platform, nik, mesaj, dukkan=""):
    anahtar = platform_anahtari(platform) or str(platform or "")[:40]
    ad = norm_nik(nik)[:80]
    metin = " ".join(str(mesaj or "").split())[:500]
    simdi = time.time()
    imza = anahtar + "\n" + ad + "\n" + metin.casefold()
    with _LOG_KILIT:
        if simdi - _LOG_SON.get(imza, 0) < 10:
            return
        _LOG_SON[imza] = simdi
        if len(_LOG_SON) > 400:
            eski = sorted(_LOG_SON.items(), key=lambda cift: cift[1])[:100]
            for anahtar_eski, _an in eski:
                _LOG_SON.pop(anahtar_eski, None)
    try:
        db.session.execute(
            text(
                "INSERT INTO kayitsiz_pey_denemesi (platform, nik, mesaj, dukkan, baglandi_mi) "
                "VALUES (:platform, :nik, :mesaj, :dukkan, 0)"
            ),
            {
                "platform": anahtar[:40],
                "nik": ad,
                "mesaj": metin,
                "dukkan": str(dukkan or "")[:40],
            },
        )
        db.session.commit()
    except Exception as hata:
        db.session.rollback()
        print(f"[SOSYAL UYELIK] kayitsiz pey gunlugu atlandi: {hata}", flush=True)


def denemeleri_listele(limit=100):
    satirlar = db.session.execute(
        text(
            "SELECT id, platform, nik, mesaj, dukkan, olusturma, baglandi_mi, baglanan_uye_id "
            "FROM kayitsiz_pey_denemesi ORDER BY id DESC LIMIT :n"
        ),
        {"n": int(limit)},
    ).fetchall()
    liste = []
    for satir in satirlar:
        olusturma = satir[5]
        liste.append({
            "id": int(satir[0]),
            "platform": str(satir[1] or ""),
            "nik": str(satir[2] or ""),
            "mesaj": str(satir[3] or ""),
            "dukkan": str(satir[4] or ""),
            "olusturma": olusturma.strftime("%d.%m.%Y %H:%M:%S") if hasattr(olusturma, "strftime") else str(olusturma or ""),
            "baglandi_mi": bool(satir[6]),
            "baglanan_uye_id": satir[7],
        })
    return liste


def denemeyi_bagla(deneme_id, uye_id):
    try:
        kayit_id = int(deneme_id)
        kimlik = int(uye_id)
    except (TypeError, ValueError):
        return {"oldu": False, "neden": "Kayıt veya üye geçersiz."}
    satir = db.session.execute(
        text("SELECT platform, nik FROM kayitsiz_pey_denemesi WHERE id = :id"),
        {"id": kayit_id},
    ).first()
    if satir is None:
        return {"oldu": False, "neden": "Deneme bulunamadı."}
    kod = db.session.execute(
        text("SELECT uye_baglanti_kodu FROM kullanici WHERE id = :id"),
        {"id": kimlik},
    ).scalar()
    kod = str(kod or "").strip() or kodu_garanti_et(kimlik)
    sonuc = bagla_nik(satir[0], satir[1], kod)
    if not sonuc.get("oldu"):
        return sonuc
    if int(sonuc.get("uye_id") or 0) != kimlik:
        return {"oldu": False, "neden": "Kod başka üyeye ait."}
    db.session.execute(
        text(
            "UPDATE kayitsiz_pey_denemesi SET baglandi_mi = 1, baglanan_uye_id = :uye WHERE id = :id"
        ),
        {"uye": kimlik, "id": kayit_id},
    )
    db.session.commit()
    return sonuc

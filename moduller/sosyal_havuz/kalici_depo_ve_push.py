"""Kalıcı Redis/DB deposu, WebPush (VAPID), ICE sunucuları ve XML canlı alan ekleme.

Tüm DB erişimleri ve rollback çağrıları güvenli biçimde app_context içinde yürür.
"""

import base64
import hashlib
import html
import json
import os
import re
import time
from datetime import datetime, timezone

from flask import jsonify, request
from sqlalchemy import text

from moduller.sosyal_havuz import durum_deposu as D

_REDIS_RAM_TTL = 3.0
_DURUM_REDIS_CACHE = {"ts": 0.0, "veri": None, "dolu": False}
_SOSYAL_REDIS_CACHE = {"ts": 0.0, "veri": None, "dolu": False}


def _arkaplanda(fn, *args):
    try:
        from gevent.threadpool import ThreadPool

        if D.THREADPOOL is None:
            D.THREADPOOL = ThreadPool(2)
        D.THREADPOOL.spawn(fn, *args)
        return
    except Exception as hata:
        print(f"[CANLI YAYIN] threadpool atlandi: {hata}", flush=True)
    try:
        import gevent

        gevent.spawn(fn, *args)
    except Exception as hata:
        print(f"[CANLI YAYIN] arka plan baslamadi: {hata}", flush=True)


def _durdurma_kaydi_kapali(kayit):
    if str((kayit or {}).get("aktif_dukkan") or "") != D.SABIT_CANLI_DUKKAN:
        return False
    damga = str((kayit or {}).get("son_durdurma_ts") or "")
    if not damga:
        return False
    baslangic = str((kayit or {}).get("baslangic_zamani") or "")
    if not baslangic:
        return True
    return damga >= baslangic


def _redis_bagla():
    D.REDIS = None
    try:
        from moduller.redis_havuzu import redis_istemci_al

        D.REDIS = redis_istemci_al()
        if D.REDIS is not None:
            print("[CANLI YAYIN] Merkezi Redis havuzu baglandi", flush=True)
    except Exception as hata:
        D.REDIS = None
        print(f"[CANLI YAYIN] Redis atlandi: {hata}", flush=True)


def _semayi_hazirla():
    D.db.session.execute(
        text(
            f"""
            CREATE TABLE IF NOT EXISTS {D.TABLO} (
                anahtar VARCHAR(64) PRIMARY KEY,
                icerik TEXT NOT NULL,
                guncelleme VARCHAR(40)
            )
            """
        )
    )
    D.db.session.execute(
        text(
            f"""
            CREATE TABLE IF NOT EXISTS {D.PUSH_TABLO} (
                anahtar VARCHAR(64) PRIMARY KEY,
                icerik TEXT NOT NULL,
                guncelleme VARCHAR(40)
            )
            """
        )
    )
    D.db.session.commit()


def _kaydi_normallestir(ham):
    from moduller.sosyal_havuz.meta_ve_dinleyici import _kanallari_temizle
    from moduller.sosyal_havuz.reji_duvari import _reji_listesi_temizle, _reji_varsayilan

    kayit = {
        "aktif_dukkan": str(ham.get("aktif_dukkan") or ""),
        "yayin_basligi": str(ham.get("yayin_basligi") or "")[:180],
        "yayin_url": D.guvenli_url(ham.get("yayin_url") or ""),
        "baslangic_zamani": str(ham.get("baslangic_zamani") or ""),
        "kanallar": _kanallari_temizle(ham.get("kanallar") or {}),
        "webhook_url": D.guvenli_url(ham.get("webhook_url") or ""),
        "duyuru_metni": str(ham.get("duyuru_metni") or "")[:2000],
        "taslaklar": ham.get("taslaklar") if isinstance(ham.get("taslaklar"), dict) else {},
    }
    url, anahtar = D.restream_url_ve_anahtar(
        ham.get("restream_rtmp_url") or "",
        ham.get("restream_stream_key") or "",
    )
    kayit["restream_rtmp_url"] = url
    kayit["restream_stream_key"] = anahtar
    kayit["restream_video_id"] = str(ham.get("restream_video_id") or "")[:256]
    kayit["restream_audio_id"] = str(ham.get("restream_audio_id") or "")[:256]
    kayit["son_durdurma_ts"] = str(ham.get("son_durdurma_ts") or "")[:40]
    if "reji_platformlari" in ham:
        kayit["reji_platformlari"] = _reji_listesi_temizle(ham.get("reji_platformlari"))
    else:
        kayit["reji_platformlari"] = _reji_varsayilan()
    if kayit["aktif_dukkan"] != D.SABIT_CANLI_DUKKAN:
        kayit["aktif_dukkan"] = ""
        kayit["baslangic_zamani"] = ""
    elif kayit["aktif_dukkan"] not in D.dukkanlar:
        kayit["aktif_dukkan"] = ""
        kayit["baslangic_zamani"] = ""
    return kayit


def _bellege_yukle():
    uzak = _redis_oku()
    if uzak is None:
        uzak = _db_oku()
        if uzak is not None and D.REDIS is not None:
            _redis_yaz(uzak)
    if not uzak:
        return
    norm = _kaydi_normallestir(uzak)
    if _durdurma_kaydi_kapali(norm):
        norm["aktif_dukkan"] = ""
        norm["baslangic_zamani"] = ""
    with D.KILIT:
        D.BELLEK.update(norm)
        anlik = D.damgali_anlik()
    eski = str(uzak.get("aktif_dukkan") or "")
    if eski and eski != D.SABIT_CANLI_DUKKAN:
        _kalici_yaz(anlik)
    elif _durdurma_kaydi_kapali(_kaydi_normallestir(uzak)):
        _kalici_yaz(anlik)


def _kalici_yaz(kayit):
    if D.anlik_bayat_mi(kayit):
        return
    paket = dict(kayit)
    paket.pop("_surum", None)
    try:
        _redis_yaz(paket)
    except Exception as hata:
        print(f"[CANLI YAYIN] Redis yazilamadi: {hata}", flush=True)
    try:
        import gevent

        gevent.sleep(0)
    except Exception:
        pass
    if D.app is not None and D.db is not None:
        with D.app.app_context():
            try:
                _db_yaz(paket)
            except Exception as hata:
                print(f"[CANLI YAYIN] veritabani yazilamadi: {hata}", flush=True)
                try:
                    D.db.session.rollback()
                except Exception:
                    pass


def _redis_oku(zorla=False):
    if D.REDIS is None:
        return None
    simdi = time.monotonic()
    if not zorla and _DURUM_REDIS_CACHE["dolu"] and (simdi - _DURUM_REDIS_CACHE["ts"]) < _REDIS_RAM_TTL:
        veri = _DURUM_REDIS_CACHE["veri"]
        return dict(veri) if isinstance(veri, dict) else None
    try:
        ham = D.REDIS.get(D.REDIS_ANAHTAR)
    except Exception as hata:
        print(f"[CANLI YAYIN] Redis okunamadi: {hata}", flush=True)
        return None
    if not ham:
        _DURUM_REDIS_CACHE["ts"] = simdi
        _DURUM_REDIS_CACHE["veri"] = None
        _DURUM_REDIS_CACHE["dolu"] = True
        return None
    try:
        veri = json.loads(ham)
    except ValueError:
        return None
    if isinstance(veri, dict):
        _DURUM_REDIS_CACHE["ts"] = simdi
        _DURUM_REDIS_CACHE["veri"] = dict(veri)
        _DURUM_REDIS_CACHE["dolu"] = True
        return veri
    return None


def _redis_yaz(kayit):
    _DURUM_REDIS_CACHE["ts"] = time.monotonic()
    _DURUM_REDIS_CACHE["veri"] = dict(kayit) if isinstance(kayit, dict) else None
    _DURUM_REDIS_CACHE["dolu"] = True
    if D.REDIS is None:
        return
    D.REDIS.set(D.REDIS_ANAHTAR, json.dumps(kayit, ensure_ascii=False))


def _redis_json(anahtar):
    if D.REDIS is None:
        return None
    try:
        ham = D.REDIS.get(anahtar)
    except Exception as hata:
        print(f"[CANLI YAYIN] Redis okunamadi: {hata}", flush=True)
        return None
    if not ham:
        return None
    try:
        return json.loads(ham)
    except ValueError:
        return None


def _db_oku(anahtar="durum"):
    satir = D.db.session.execute(
        text(f"SELECT icerik FROM {D.TABLO} WHERE anahtar = :anahtar"),
        {"anahtar": anahtar},
    ).first()
    if satir is None:
        return None
    try:
        veri = json.loads(satir[0] or "{}")
    except ValueError:
        return None
    return veri if isinstance(veri, dict) else None


def _db_yaz(kayit):
    _db_satir_yaz("durum", kayit)


def _db_satir_yaz(anahtar, kayit):
    D.db.session.execute(
        text(
            f"""
            INSERT INTO {D.TABLO} (anahtar, icerik, guncelleme)
            VALUES (:anahtar, :icerik, :an)
            ON CONFLICT(anahtar) DO UPDATE SET
                icerik = excluded.icerik,
                guncelleme = excluded.guncelleme
            """
        ),
        {
            "anahtar": anahtar,
            "icerik": json.dumps(kayit, ensure_ascii=False),
            "an": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        },
    )
    D.db.session.commit()


def _sosyal_depo_var_mi():
    return D.REDIS is not None or (D.app is not None and D.db is not None)


def _ayar_oku(anahtar):
    from moduller.web_panel.modeller import Ayar

    satir = Ayar.query.filter_by(anahtar=anahtar).first()
    if satir is None or not str(satir.deger or "").strip():
        return None
    ham = json.loads(satir.deger)
    return ham if isinstance(ham, dict) else None


def _ayar_yansit(anahtar, paket):
    from moduller.web_panel.modeller import Ayar

    metin = json.dumps(paket, ensure_ascii=False)
    satir = Ayar.query.filter_by(anahtar=anahtar).first()
    if satir is None:
        D.db.session.add(Ayar(anahtar=anahtar, deger=metin))
    else:
        satir.deger = metin
    D.db.session.commit()


def _sosyal_depo_oku(zorla=False):
    """Depo yoksa None. Kayıt varsa kayitli=True, depo boşsa kayitli=False."""
    if not _sosyal_depo_var_mi():
        return None
    simdi = time.monotonic()
    if not zorla and _SOSYAL_REDIS_CACHE["dolu"] and (simdi - _SOSYAL_REDIS_CACHE["ts"]) < _REDIS_RAM_TTL:
        onb = _SOSYAL_REDIS_CACHE["veri"]
        if isinstance(onb, dict):
            return {"kayitli": bool(onb.get("kayitli")), "hesaplar": list(onb.get("hesaplar") or [])}
    if D.REDIS is not None:
        try:
            ham = D.REDIS.get(D.SOSYAL_REDIS)
        except Exception as hata:
            print(f"[SOSYAL HAVUZ] Redis okunamadi: {hata}", flush=True)
            ham = None
        if ham:
            try:
                veri = json.loads(ham)
            except ValueError:
                veri = None
            if isinstance(veri, dict) and isinstance(veri.get("hesaplar"), list):
                sonuc = {"kayitli": True, "hesaplar": veri["hesaplar"]}
                _SOSYAL_REDIS_CACHE["ts"] = simdi
                _SOSYAL_REDIS_CACHE["veri"] = {"kayitli": True, "hesaplar": list(veri["hesaplar"])}
                _SOSYAL_REDIS_CACHE["dolu"] = True
                return sonuc
    if D.app is not None and D.db is not None:
        uzak = None
        with D.app.app_context():
            try:
                uzak = _db_oku(D.SOSYAL_DB_ANAHTAR)
            except Exception as hata:
                print(f"[SOSYAL HAVUZ] veritabani okunamadi: {hata}", flush=True)
                try:
                    D.db.session.rollback()
                except Exception:
                    pass
                uzak = None
        if isinstance(uzak, dict) and isinstance(uzak.get("hesaplar"), list):
            if D.REDIS is not None:
                try:
                    D.REDIS.set(D.SOSYAL_REDIS, json.dumps(uzak, ensure_ascii=False))
                except Exception as hata:
                    print(f"[SOSYAL HAVUZ] Redis yazilamadi: {hata}", flush=True)
            _SOSYAL_REDIS_CACHE["ts"] = simdi
            _SOSYAL_REDIS_CACHE["veri"] = {"kayitli": True, "hesaplar": list(uzak["hesaplar"])}
            _SOSYAL_REDIS_CACHE["dolu"] = True
            return {"kayitli": True, "hesaplar": uzak["hesaplar"]}
        yedek = None
        with D.app.app_context():
            try:
                yedek = _ayar_oku("sosyal_yayin_havuzu")
            except Exception as hata:
                print(f"[KALICILIK] sosyal_yayin_havuzu okunamadi: {hata}", flush=True)
                try:
                    D.db.session.rollback()
                except Exception:
                    pass
                yedek = None
        if isinstance(yedek, dict) and isinstance(yedek.get("hesaplar"), list):
            _SOSYAL_REDIS_CACHE["ts"] = simdi
            _SOSYAL_REDIS_CACHE["veri"] = {"kayitli": True, "hesaplar": list(yedek["hesaplar"])}
            _SOSYAL_REDIS_CACHE["dolu"] = True
            return {"kayitli": True, "hesaplar": yedek["hesaplar"]}
    _SOSYAL_REDIS_CACHE["ts"] = simdi
    _SOSYAL_REDIS_CACHE["veri"] = {"kayitli": False, "hesaplar": []}
    _SOSYAL_REDIS_CACHE["dolu"] = True
    return {"kayitli": False, "hesaplar": []}


def _sosyal_depo_yaz(hesaplar):
    if not _sosyal_depo_var_mi():
        return False
    paket = {"hesaplar": list(hesaplar or [])}
    _SOSYAL_REDIS_CACHE["ts"] = time.monotonic()
    _SOSYAL_REDIS_CACHE["veri"] = {"kayitli": True, "hesaplar": list(paket["hesaplar"])}
    _SOSYAL_REDIS_CACHE["dolu"] = True
    if D.REDIS is not None:
        try:
            D.REDIS.set(D.SOSYAL_REDIS, json.dumps(paket, ensure_ascii=False))
        except Exception as hata:
            print(f"[SOSYAL HAVUZ] Redis yazilamadi: {hata}", flush=True)
    yazildi = False
    if D.app is not None and D.db is not None:
        with D.app.app_context():
            try:
                _db_satir_yaz(D.SOSYAL_DB_ANAHTAR, paket)
                _ayar_yansit("sosyal_yayin_havuzu", paket)
                yazildi = True
            except Exception as hata:
                print(f"[KALICILIK] sosyal_yayin_havuzu tabloya yazilamadi: {hata}", flush=True)
                try:
                    D.db.session.rollback()
                except Exception:
                    pass
                try:
                    _ayar_yansit("sosyal_yayin_havuzu", paket)
                    yazildi = True
                except Exception as yedek_hata:
                    print(
                        f"[KALICILIK] sosyal_yayin_havuzu ayar satiri yazilamadi: {yedek_hata}",
                        flush=True,
                    )
    if not yazildi:
        print("[KALICILIK] sosyal_yayin_havuzu veritabaninda kalici degil", flush=True)
    return yazildi


def buz_sunuculari():
    sunucular = [{"urls": "stun:stun.l.google.com:19302"}]
    ham = (os.environ.get("TURN_URLS") or os.environ.get("TURN_URL") or "").strip()
    adresler = [parca.strip() for parca in ham.split(",") if parca.strip()]
    kullanici = (os.environ.get("TURN_USERNAME") or "").strip()
    sifre = (os.environ.get("TURN_CREDENTIAL") or "").strip()
    if adresler:
        giris = {"urls": adresler if len(adresler) > 1 else adresler[0]}
        if kullanici and sifre:
            giris["username"] = kullanici
            giris["credential"] = sifre
        sunucular.append(giris)
        return sunucular
    sunucular.append({"urls": "stun:stun1.l.google.com:19302"})
    for adres in (
        "turn:openrelay.metered.ca:80",
        "turn:openrelay.metered.ca:443",
        "turn:openrelay.metered.ca:443?transport=tcp",
    ):
        sunucular.append(
            {
                "urls": adres,
                "username": "openrelayproject",
                "credential": "openrelayproject",
            }
        )
    return sunucular


def xml_ciktisina_canli_ekle(govde, sahneler):
    """Mevcut urun etiketlerini olduğu gibi bırakıp aktif sahneyi ekler."""
    metin = str(govde or "")
    if "</urunler>" not in metin or "<canli_yayin_durumu>" in metin:
        return metin
    liste = []
    for sahne in sahneler or []:
        if not isinstance(sahne, dict):
            continue
        kod = _xml_dukkan_kodu(sahne.get("dukkan"))
        if kod:
            liste.append(sahne)
    if not liste:
        return metin
    kullanilan = set()

    def degistir(eslesen):
        blok = eslesen.group(0)
        dukkan = _xml_etiket(blok, "dukkan")
        baslik = _xml_etiket(blok, "baslik")
        for sira, sahne in enumerate(liste):
            if sira in kullanilan:
                continue
            if _xml_esit(sahne.get("dukkan"), dukkan) and baslik and _xml_esit(sahne.get("baslik"), baslik):
                kullanilan.add(sira)
                return blok.replace("</urun>", _xml_canli_etiketleri(sahne) + "</urun>", 1)
        return blok

    metin = re.sub(r"<urun>.*?</urun>", degistir, metin, flags=re.DOTALL)
    ek = [_xml_canli_sahne(sahne) for sira, sahne in enumerate(liste) if sira not in kullanilan]
    if ek:
        metin = metin.replace("</urunler>", "\n".join(ek) + "\n</urunler>", 1)
    return metin


def _xml_dukkan_kodu(ham):
    kod = str(ham or "").strip().lower()
    if re.fullmatch(r"[a-z0-9_-]{1,32}", kod):
        return kod
    return ""


def _xml_etiket(blok, ad):
    eslesen = re.search(r"<" + re.escape(ad) + r">(.*)</" + re.escape(ad) + r">", blok, flags=re.DOTALL)
    if not eslesen:
        return ""
    return html.unescape(eslesen.group(1)).strip()


def _xml_esit(sol, sag):
    return " ".join(str(sol or "").split()).casefold() == " ".join(str(sag or "").split()).casefold()


def _xml_canli_etiketleri(sahne):
    kod = _xml_dukkan_kodu(sahne.get("dukkan"))
    link = D.SITE + "/?dukkan=" + kod
    return (
        "    <canli_yayin_durumu>aktif</canli_yayin_durumu>\n"
        "    <dukkan_linki>" + html.escape(link, quote=True) + "</dukkan_linki>\n"
        "  "
    )


def _xml_canli_sahne(sahne):
    kod = _xml_dukkan_kodu(sahne.get("dukkan"))
    link = D.SITE + "/?dukkan=" + kod
    return (
        "  <canli_sahne>\n"
        "    <canli_yayin_durumu>aktif</canli_yayin_durumu>\n"
        "    <baslik>" + html.escape(str(sahne.get("baslik") or ""), quote=True) + "</baslik>\n"
        "    <lot>" + html.escape(str(sahne.get("lot") or ""), quote=True) + "</lot>\n"
        "    <dukkan>" + html.escape(kod, quote=True) + "</dukkan>\n"
        "    <dukkan_linki>" + html.escape(link, quote=True) + "</dukkan_linki>\n"
        "  </canli_sahne>"
    )


def _vapid_public():
    kayit = D.VAPID or {}
    return str(kayit.get("public_b64") or "")


def _vapid_kaydi():
    return dict(D.VAPID or {})


def _vapid_hazirla():
    public = (os.environ.get("VAPID_PUBLIC_KEY") or "").strip()
    private = (os.environ.get("VAPID_PRIVATE_KEY") or "").strip()
    if public or private:
        try:
            if not public or not private:
                raise ValueError("VAPID anahtar cifti eksik")
            aday = {
                "public_b64": _vapid_public_norm(public),
                "private_pem": _vapid_private_norm(private),
            }
            _vapid_private_gecerli(aday["private_pem"])
            if not aday.get("public_b64"):
                raise ValueError("VAPID acik anahtar eksik")
            D.VAPID = aday
            return
        except Exception:
            D.VAPID = None
            print("[CANLI YAYIN] web push yedekte: VAPID anahtari gecersiz veya eksik", flush=True)
            return
    kayitli = _vapid_oku()
    if isinstance(kayitli, dict) and kayitli.get("public_b64") and kayitli.get("private_pem"):
        try:
            _vapid_private_gecerli(kayitli["private_pem"])
            D.VAPID = {"public_b64": kayitli["public_b64"], "private_pem": kayitli["private_pem"]}
            return
        except Exception as hata:
            print(f"[CANLI YAYIN] VAPID kayitli anahtar bozuk: {hata}", flush=True)
    try:
        uretilen = _vapid_uret()
    except Exception as hata:
        print(f"[CANLI YAYIN] VAPID uretilemedi: {hata}", flush=True)
        D.VAPID = None
        return
    D.VAPID = uretilen
    _vapid_yaz(uretilen)
    print("[CANLI YAYIN] VAPID anahtari uretildi", flush=True)


def _vapid_oku():
    redis_kayit = _redis_json(D.VAPID_ANAHTAR)
    if isinstance(redis_kayit, dict) and redis_kayit.get("public_b64") and redis_kayit.get("private_pem"):
        return redis_kayit
    if D.app is None or D.db is None:
        return None
    with D.app.app_context():
        try:
            return _db_oku("vapid")
        except Exception as hata:
            print(f"[CANLI YAYIN] VAPID okunamadi: {hata}", flush=True)
            try:
                D.db.session.rollback()
            except Exception:
                pass
            return None


def _vapid_yaz(kayit):
    if D.REDIS is not None:
        try:
            D.REDIS.set(D.VAPID_ANAHTAR, json.dumps(kayit))
        except Exception as hata:
            print(f"[CANLI YAYIN] VAPID redis: {hata}", flush=True)
    if D.app is None or D.db is None:
        return
    with D.app.app_context():
        try:
            _db_satir_yaz("vapid", kayit)
        except Exception as hata:
            print(f"[CANLI YAYIN] VAPID veritabani: {hata}", flush=True)
            try:
                D.db.session.rollback()
            except Exception:
                pass


def _vapid_uret():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    anahtar = ec.generate_private_key(ec.SECP256R1())
    private_pem = anahtar.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("ascii")
    public = anahtar.public_key().public_bytes(
        encoding=serialization.Encoding.X962,
        format=serialization.PublicFormat.UncompressedPoint,
    )
    return {
        "private_pem": private_pem,
        "public_b64": base64.urlsafe_b64encode(public).decode("ascii").rstrip("="),
    }


def _b64url_coz(deger):
    metin = str(deger or "").strip()
    if not metin:
        return None
    ek = "=" * ((4 - len(metin) % 4) % 4)
    try:
        return base64.urlsafe_b64decode(metin + ek)
    except Exception:
        return None


def _vapid_public_norm(deger):
    metin = str(deger or "").strip().strip('"')
    if "BEGIN" not in metin:
        return metin
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.serialization import load_pem_public_key

    anahtar = load_pem_public_key(metin.encode("utf-8"))
    ham = anahtar.public_bytes(
        encoding=serialization.Encoding.X962,
        format=serialization.PublicFormat.UncompressedPoint,
    )
    return base64.urlsafe_b64encode(ham).decode("ascii").rstrip("=")


def _vapid_private_gecerli(pem):
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    metin = str(pem or "").strip()
    if "BEGIN" not in metin or "END" not in metin:
        raise ValueError("VAPID ozel anahtar PEM degil")
    anahtar = load_pem_private_key(metin.encode("utf-8"), password=None)
    if not isinstance(anahtar, ec.EllipticCurvePrivateKey):
        raise ValueError("VAPID ozel anahtar EC degil")
    if anahtar.curve.name != "secp256r1":
        raise ValueError("VAPID egrisi P-256 degil")


def _vapid_private_norm(deger):
    metin = str(deger or "").strip().strip('"').replace("\\n", "\n")
    if "BEGIN" in metin:
        return metin
    ham = _b64url_coz(metin)
    if not ham or len(ham) != 32:
        raise ValueError("VAPID ozel anahtar PEM veya 32 bayt ham EC olmali")
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    sayi = int.from_bytes(ham, "big")
    anahtar = ec.derive_private_key(sayi, ec.SECP256R1())
    return anahtar.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("ascii")


def _push_endpoint(veri):
    adres = str((veri or {}).get("endpoint") or "").strip()
    if not adres.startswith("https://") or len(adres) > 1800:
        return ""
    return adres


def _push_ayikla(veri):
    adres = _push_endpoint(veri)
    anahtarlar = (veri or {}).get("keys") or {}
    p256 = str(anahtarlar.get("p256dh") or (veri or {}).get("p256dh") or "").strip()
    auth = str(anahtarlar.get("auth") or (veri or {}).get("auth") or "").strip()
    if not adres or not p256 or not auth or len(p256) > 300 or len(auth) > 200:
        return None
    return {"endpoint": adres, "keys": {"p256dh": p256, "auth": auth}}


def _push_anahtar(endpoint):
    return hashlib.sha256(endpoint.encode("utf-8")).hexdigest()[:40]


def _push_sayisi():
    with D.PUSH_KILIT:
        return len(D.PUSH)


def _push_liste():
    with D.PUSH_KILIT:
        return list(D.PUSH.values())


def _push_kaydet(abone):
    with D.PUSH_KILIT:
        if len(D.PUSH) >= 5000 and abone["endpoint"] not in D.PUSH:
            ilk = next(iter(D.PUSH))
            _push_sil_kilit_disi(ilk)
        D.PUSH[abone["endpoint"]] = abone
    _push_kalici(abone)


def _push_sil(endpoint):
    if not endpoint:
        return
    with D.PUSH_KILIT:
        D.PUSH.pop(endpoint, None)
    _push_kalici_sil(endpoint)


def _push_sil_kilit_disi(endpoint):
    D.PUSH.pop(endpoint, None)
    _push_kalici_sil(endpoint)


def _push_kalici(abone):
    anahtar = _push_anahtar(abone["endpoint"])
    govde = json.dumps(abone, ensure_ascii=False)
    if D.REDIS is not None:
        try:
            D.REDIS.hset(D.PUSH_ANAHTAR, anahtar, govde)
        except Exception as hata:
            print(f"[CANLI YAYIN] push redis: {hata}", flush=True)
    if D.app is None or D.db is None:
        return
    with D.app.app_context():
        try:
            D.db.session.execute(
                text(
                    f"""
                    INSERT INTO {D.PUSH_TABLO} (anahtar, icerik, guncelleme)
                    VALUES (:anahtar, :icerik, :an)
                    ON CONFLICT(anahtar) DO UPDATE SET
                        icerik = excluded.icerik,
                        guncelleme = excluded.guncelleme
                    """
                ),
                {
                    "anahtar": anahtar,
                    "icerik": govde,
                    "an": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                },
            )
            D.db.session.commit()
        except Exception as hata:
            print(f"[CANLI YAYIN] push veritabani: {hata}", flush=True)
            try:
                D.db.session.rollback()
            except Exception:
                pass


def _push_redis_sil(anahtar):
    if D.REDIS is None:
        return
    try:
        D.REDIS.hdel(D.PUSH_ANAHTAR, anahtar)
    except Exception as hata:
        print(f"[CANLI YAYIN] push redis sil: {hata}", flush=True)


def _push_kalici_sil(endpoint):
    anahtar = _push_anahtar(endpoint)
    try:
        import gevent

        try:
            yesil = type(gevent.getcurrent()).__name__ == "Greenlet"
        except AttributeError:
            yesil = False
        if yesil:
            try:
                _push_kalici_sil._hub = gevent.get_hub()
            except AttributeError:
                pass
            else:
                gevent.spawn(_push_redis_sil, anahtar)
        else:
            hub = getattr(_push_kalici_sil, "_hub", None)
            if hub is not None:
                try:
                    hub.loop.run_callback_threadsafe(_push_redis_sil, anahtar)
                except AttributeError:
                    pass
    except AttributeError:
        pass
    except Exception as hata:
        print(f"[CANLI YAYIN] push redis sil atlandi: {hata}", flush=True)
    if D.app is None or D.db is None:
        return
    with D.app.app_context():
        try:
            D.db.session.execute(
                text(f"DELETE FROM {D.PUSH_TABLO} WHERE anahtar = :anahtar"),
                {"anahtar": anahtar},
            )
            D.db.session.commit()
        except Exception as hata:
            print(f"[CANLI YAYIN] push silinemedi: {hata}", flush=True)
            try:
                D.db.session.rollback()
            except Exception:
                pass


def _push_yukle():
    yuklenen = {}
    if D.REDIS is not None:
        try:
            ham = D.REDIS.hgetall(D.PUSH_ANAHTAR) or {}
            import gevent

            for deger in ham.values():
                kayit = json.loads(deger)
                if isinstance(kayit, dict) and kayit.get("endpoint"):
                    yuklenen[kayit["endpoint"]] = kayit
                gevent.sleep(0.05)
        except Exception as hata:
            print(f"[CANLI YAYIN] push redis okuma: {hata}", flush=True)
    if not yuklenen and D.app is not None and D.db is not None:
        with D.app.app_context():
            try:
                satirlar = D.db.session.execute(text(f"SELECT icerik FROM {D.PUSH_TABLO}")).fetchall()
                import gevent

                for satir in satirlar:
                    kayit = json.loads(satir[0] or "{}")
                    if isinstance(kayit, dict) and kayit.get("endpoint"):
                        yuklenen[kayit["endpoint"]] = kayit
                    gevent.sleep(0.05)
            except Exception as hata:
                print(f"[CANLI YAYIN] push veritabani okuma: {hata}", flush=True)
                try:
                    D.db.session.rollback()
                except Exception:
                    pass
    with D.PUSH_KILIT:
        D.PUSH.clear()
        D.PUSH.update(yuklenen)


def _push_yayin_basladi(kayit):
    _arkaplanda(_push_dagit, dict(kayit or {}))


def _push_dagit(kayit):
    kod = str((kayit or {}).get("aktif_dukkan") or "")
    if not kod:
        return
    ad = D.dukkan_adi(kod) or kod
    paket = {
        "title": "🔴 Canlı Mezat Başladı!",
        "body": "🔴 Canlı Mezat Başladı! " + ad + " yayında, hemen katıl!",
        "url": D.SITE + "/?dukkan=" + kod,
    }
    anahtar = _vapid_kaydi()
    try:
        _vapid_private_gecerli((anahtar or {}).get("private_pem"))
    except Exception:
        print("[CANLI YAYIN] web push yedekte: VAPID anahtari gecersiz veya eksik", flush=True)
        return
    try:
        from pywebpush import WebPushException, webpush
    except ImportError:
        print("[CANLI YAYIN] pywebpush kurulu degil, push gonderilmedi", flush=True)
        return
    konu = (os.environ.get("VAPID_SUBJECT") or "mailto:destek@hamidocanli.com").strip()
    for abone in _push_liste():
        try:
            webpush(
                subscription_info={"endpoint": abone["endpoint"], "keys": abone["keys"]},
                data=json.dumps(paket, ensure_ascii=False),
                vapid_private_key=anahtar["private_pem"],
                vapid_claims={"sub": konu},
                ttl=180,
            )
        except WebPushException as hata:
            kod_hata = getattr(getattr(hata, "response", None), "status_code", None)
            if kod_hata in (404, 410):
                _push_sil(abone.get("endpoint") or "")
            else:
                print(f"[CANLI YAYIN] push gonderilemedi: {hata}", flush=True)
        except Exception as hata:
            metin = str(hata).lower()
            if "deserialize" in metin or "asn.1" in metin or "asn1" in metin:
                print("[CANLI YAYIN] web push yedekte: VAPID anahtari gecersiz veya eksik", flush=True)
                return
            print(f"[CANLI YAYIN] push gonderilemedi: {hata}", flush=True)


def push_abone_yaniti():
    veri = request.get_json(silent=True) or {}
    if str(veri.get("islem") or "").strip().lower() in ("sil", "cik", "unsubscribe"):
        adres = _push_endpoint(veri)
        if adres:
            _push_sil(adres)
        return jsonify({"success": True, "abone": _push_sayisi()})
    abone = _push_ayikla(veri)
    if not abone:
        return jsonify({"success": False, "mesaj": "Abonelik eksik."}), 400
    _push_kaydet(abone)
    return jsonify({"success": True, "abone": _push_sayisi()})

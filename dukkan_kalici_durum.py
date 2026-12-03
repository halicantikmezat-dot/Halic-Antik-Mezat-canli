"""Dükkan otonom ve canlı bayraklarını veritabanında, tanımlıysa Redis'te tutar."""

import json
import os
import time
import uuid

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, OperationalError

_db = None
_redis = None
_kilit_sure = 45
INSTANCE_UUID = uuid.uuid4().hex[:8]
_BELLEK_CACHE = {}
_BELLEK_TS = 0.0
_ANAHTAR_TS = {}
_BELLEK_TTL = 4.0
_REDIS_TOPLU_ANAHTAR = "halic:dukkan_durum:toplu"
_KAYITLI_KODLAR = []


def _ssl_baglanti_hatasi_mi(hata):
    """PostgreSQL SSL kopması veya OperationalError olup olmadığını tespit eder."""
    if isinstance(hata, OperationalError):
        return True
    if isinstance(hata, DBAPIError) and getattr(hata, "connection_invalidated", False):
        return True
    metin = str(hata or "").lower()
    return any(
        iz in metin
        for iz in (
            "ssl syscall",
            "eof detected",
            "server closed the connection",
            "connection already closed",
            "terminating connection",
            "could not receive data",
            "bad record mac",
            "decryption failed",
        )
    )


def havuzu_temizle(hata=None):
    """Bozuk SSL/PostgreSQL oturumunu ve bağlantı havuzunu anında temizler."""
    if _db is None:
        return
    try:
        _db.session.rollback()
    except Exception:
        pass
    try:
        _db.session.remove()
    except Exception:
        pass
    if hata is None or _ssl_baglanti_hatasi_mi(hata):
        try:
            _db.engine.dispose()
            print("[DB HAVUZ] Bozuk SSL/baglanti havuzu temizlendi (dispose)", flush=True)
        except Exception as disp_hata:
            print(f"[DB HAVUZ] dispose atlandi: {disp_hata}", flush=True)


def _redis_al():
    """Merkezi Redis istemcisini döndürür; başta yoksa yeniden bağlanmayı dener."""
    global _redis
    if _redis is not None:
        return _redis
    try:
        from moduller.redis_havuzu import redis_istemci_al

        _redis = redis_istemci_al()
    except Exception:
        _redis = None
    return _redis


def bagla(db):
    """Şemayı açar ve merkezi Redis havuzu varsa aynı bayrakları Redis'e de yazar."""
    global _db, _redis
    _db = db
    _redis = None
    try:
        from moduller.redis_havuzu import redis_istemci_al

        _redis = redis_istemci_al()
        if _redis is not None:
            print("[DUKKAN DURUM] Merkezi Redis havuzu baglandi", flush=True)
    except Exception as hata:
        _redis = None
        print(f"[DUKKAN DURUM] Redis atlandi: {hata}", flush=True)
    semayi_hazirla()


def _oturum():
    if _db is None:
        raise RuntimeError("Dükkan durum deposu bağlı değil.")
    return _db.session


def _sqlite_mi():
    try:
        return _db.engine.dialect.name == "sqlite"
    except Exception:
        return True


def _kolon_adlari():
    if _sqlite_mi():
        satirlar = _oturum().execute(text("PRAGMA table_info(dukkan_durum)")).fetchall()
        return {str(satir[1]) for satir in satirlar}
    satirlar = _oturum().execute(
        text(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'dukkan_durum'"
        )
    ).fetchall()
    return {str(satir[0]) for satir in satirlar}


def semayi_hazirla():
    """Tablo yoksa kurar, sonradan eklenen kolonları eksikse tamamlar.

    Tablo ve tüm kolonlar zaten mevcutsa sıfır DDL ile döner (PostgreSQL kilidi almaz).
    """
    ekler = {
        "otonom_aktif": "BOOLEAN NOT NULL DEFAULT FALSE",
        "canli_durum": "BOOLEAN NOT NULL DEFAULT FALSE",
        "son_hata": "TEXT",
        "lider_pid": "VARCHAR(40)",
        "lider_nabiz": "FLOAT",
        "guncelleme": "VARCHAR(40)",
    }
    try:
        varolan = _kolon_adlari()
    except Exception:
        try:
            _oturum().rollback()
        except Exception:
            pass
        varolan = set()
    if varolan and all(ad in varolan for ad in ekler):
        return
    try:
        _oturum().execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS dukkan_durum (
                    dukkan_kodu VARCHAR(30) PRIMARY KEY,
                    otonom_aktif BOOLEAN NOT NULL DEFAULT FALSE,
                    canli_durum BOOLEAN NOT NULL DEFAULT FALSE,
                    son_hata TEXT,
                    lider_pid VARCHAR(40),
                    lider_nabiz FLOAT,
                    guncelleme VARCHAR(40)
                )
                """
            )
        )
        _oturum().commit()
        varolan = _kolon_adlari()
        for ad, tip in ekler.items():
            if ad in varolan:
                continue
            _oturum().execute(text(f"ALTER TABLE dukkan_durum ADD COLUMN {ad} {tip}"))
        _oturum().commit()
    except Exception as hata:
        try:
            _oturum().rollback()
        except Exception:
            pass
        print(f"[DUKKAN DURUM] sema hazirlama atlandi: {hata}", flush=True)


def _bool(deger):
    if isinstance(deger, str):
        return deger.strip().lower() in ("1", "true", "t", "evet", "yes")
    return bool(deger)


def _bos():
    return {
        "otonom_aktif": False,
        "canli_durum": False,
        "son_hata": "",
        "lider_pid": "",
        "lider_nabiz": 0.0,
    }


def _redis_anahtar(dukkan):
    return f"halic:dukkan_durum:{dukkan}"


def _redis_kayit_normallestir(veri):
    return {
        "otonom_aktif": _bool(veri.get("otonom_aktif")),
        "canli_durum": _bool(veri.get("canli_durum")),
        "son_hata": str(veri.get("son_hata") or ""),
        "lider_pid": "",
        "lider_nabiz": 0.0,
    }


def _redis_oku(dukkan):
    r = _redis_al()
    if r is None:
        return None
    try:
        veri = r.hgetall(_redis_anahtar(dukkan))
    except Exception as hata:
        print(f"[DUKKAN DURUM] Redis okunamadi: {hata}", flush=True)
        return None
    if not veri:
        return None
    return _redis_kayit_normallestir(veri)


def _redis_yaz(dukkan, kayit):
    r = _redis_al()
    if r is None:
        return
    temiz = {
        "otonom_aktif": bool(kayit.get("otonom_aktif")),
        "canli_durum": bool(kayit.get("canli_durum")),
        "son_hata": str(kayit.get("son_hata") or "")[:500],
    }
    try:
        r.hset(
            _redis_anahtar(dukkan),
            mapping={
                "otonom_aktif": "1" if temiz["otonom_aktif"] else "0",
                "canli_durum": "1" if temiz["canli_durum"] else "0",
                "son_hata": temiz["son_hata"],
            },
        )
        r.hset(
            _REDIS_TOPLU_ANAHTAR,
            key=str(dukkan),
            value=json.dumps(temiz, ensure_ascii=False),
        )
    except Exception as hata:
        print(f"[DUKKAN DURUM] Redis yazilamadi: {hata}", flush=True)


def _redis_toplu_yaz(sonuc):
    r = _redis_al()
    if r is None or not sonuc:
        return
    harita = {}
    for kod, kayit in sonuc.items():
        if not kod:
            continue
        harita[str(kod)] = json.dumps(
            {
                "otonom_aktif": bool(kayit.get("otonom_aktif")),
                "canli_durum": bool(kayit.get("canli_durum")),
                "son_hata": str(kayit.get("son_hata") or "")[:500],
            },
            ensure_ascii=False,
        )
    if not harita:
        return
    try:
        r.hset(_REDIS_TOPLU_ANAHTAR, mapping=harita)
    except Exception as hata:
        print(f"[DUKKAN DURUM] Redis toplu yazilamadi: {hata}", flush=True)


def _redis_toplu_oku():
    """Tüm dükkan durumlarını PostgreSQL'e gitmeden doğrudan Redis'ten okur."""
    r = _redis_al()
    if r is None:
        return None
    try:
        ham = r.hgetall(_REDIS_TOPLU_ANAHTAR)
    except Exception as hata:
        print(f"[DUKKAN DURUM] Redis toplu okunamadi: {hata}", flush=True)
        return None
    if ham:
        sonuc = {}
        for kod, deger in ham.items():
            kod_str = str(kod or "").strip()
            if not kod_str:
                continue
            try:
                veri = json.loads(deger) if isinstance(deger, str) else (deger or {})
            except Exception:
                veri = {}
            sonuc[kod_str] = _redis_kayit_normallestir(veri)
        if sonuc:
            return sonuc
    if _KAYITLI_KODLAR:
        sonuc = {}
        for kod in _KAYITLI_KODLAR:
            kayit = _redis_oku(kod)
            if kayit is not None:
                sonuc[kod] = kayit
        if sonuc:
            _redis_toplu_yaz(sonuc)
            return sonuc
    return None


def _db_oku(dukkan):
    try:
        satir = _oturum().execute(
            text(
                "SELECT otonom_aktif, canli_durum, son_hata, lider_pid, lider_nabiz "
                "FROM dukkan_durum WHERE dukkan_kodu = :kod"
            ),
            {"kod": dukkan},
        ).mappings().first()
    except Exception as hata:
        havuzu_temizle(hata)
        print(f"[DUKKAN DURUM] tekil okuma atlandi ({dukkan}): {hata}", flush=True)
        return dict(_BELLEK_CACHE.get(dukkan) or _bos())
    if satir is None:
        return _bos()
    return {
        "otonom_aktif": _bool(satir.get("otonom_aktif")),
        "canli_durum": _bool(satir.get("canli_durum")),
        "son_hata": satir.get("son_hata") or "",
        "lider_pid": satir.get("lider_pid") or "",
        "lider_nabiz": float(satir.get("lider_nabiz") or 0),
    }


def _bellek_guncelle(sonuc, simdi):
    global _BELLEK_TS
    _BELLEK_CACHE.clear()
    _BELLEK_CACHE.update(sonuc)
    _BELLEK_TS = simdi
    _ANAHTAR_TS.clear()
    for kod in sonuc:
        _ANAHTAR_TS[kod] = simdi


def tumunu_oku(zorla=False, db_zorla=False):
    """Tüm dükkan durumlarını öncelikle RAM/Redis'ten okur; Redis varken PostgreSQL'e SELECT atmaz."""
    simdi = time.monotonic()
    if not zorla and not db_zorla and _BELLEK_CACHE and (simdi - _BELLEK_TS) < _BELLEK_TTL:
        return dict(_BELLEK_CACHE)
    if not db_zorla:
        redis_sonuc = _redis_toplu_oku()
        if redis_sonuc is not None:
            _bellek_guncelle(redis_sonuc, simdi)
            return dict(redis_sonuc)
    try:
        satirlar = _oturum().execute(
            text(
                "SELECT dukkan_kodu, otonom_aktif, canli_durum, son_hata, lider_pid, lider_nabiz "
                "FROM dukkan_durum"
            )
        ).mappings().all()
    except Exception as hata:
        havuzu_temizle(hata)
        print(f"[DUKKAN DURUM] toplu okuma atlandi: {hata}", flush=True)
        return dict(_BELLEK_CACHE)
    sonuc = {}
    for satir in satirlar:
        kod = str(satir.get("dukkan_kodu") or "").strip()
        if not kod:
            continue
        sonuc[kod] = {
            "otonom_aktif": _bool(satir.get("otonom_aktif")),
            "canli_durum": _bool(satir.get("canli_durum")),
            "son_hata": satir.get("son_hata") or "",
            "lider_pid": satir.get("lider_pid") or "",
            "lider_nabiz": float(satir.get("lider_nabiz") or 0),
        }
    _bellek_guncelle(sonuc, simdi)
    if sonuc:
        _redis_toplu_yaz(sonuc)
    return dict(sonuc)


toplu_oku = tumunu_oku


def oku(dukkan):
    """Önce kısa RAM önbelleği, sonra merkezi Redis, yoksa veritabanı."""
    simdi = time.monotonic()
    if _BELLEK_CACHE and (simdi - _BELLEK_TS) < _BELLEK_TTL:
        if dukkan in _BELLEK_CACHE:
            return dict(_BELLEK_CACHE[dukkan])
        return _bos()
    if dukkan in _BELLEK_CACHE and (simdi - _ANAHTAR_TS.get(dukkan, 0.0)) < _BELLEK_TTL:
        return dict(_BELLEK_CACHE[dukkan])
    onbellek = _redis_oku(dukkan)
    if onbellek is not None:
        _BELLEK_CACHE[dukkan] = dict(onbellek)
        _ANAHTAR_TS[dukkan] = simdi
        return onbellek
    redis_toplu = _redis_toplu_oku()
    if redis_toplu is not None:
        _bellek_guncelle(redis_toplu, simdi)
        return dict(redis_toplu.get(dukkan) or _bos())
    kayit = _db_oku(dukkan)
    _BELLEK_CACHE[dukkan] = dict(kayit)
    _ANAHTAR_TS[dukkan] = simdi
    _redis_yaz(dukkan, kayit)
    return kayit


def kaydet(dukkan, otonom_aktif=None, canli_durum=None, son_hata=None):
    """Verilen alanları günceller, gönderilmeyenleri yerinde bırakır.

    Durum değişmediyse PostgreSQL'e gereksiz yazım yapmaz.
    """
    global _BELLEK_TS
    onbellekten = False
    if dukkan in _BELLEK_CACHE:
        mevcut = dict(_BELLEK_CACHE[dukkan])
        onbellekten = True
    else:
        r_kayit = _redis_oku(dukkan)
        if r_kayit is not None:
            mevcut = dict(r_kayit)
            onbellekten = True
        else:
            mevcut = _db_oku(dukkan)

    yeni = dict(mevcut)
    if otonom_aktif is not None:
        yeni["otonom_aktif"] = bool(otonom_aktif)
    if canli_durum is not None:
        yeni["canli_durum"] = bool(canli_durum)
    if son_hata is not None:
        yeni["son_hata"] = str(son_hata or "")[:500]

    degisti = (
        not onbellekten
        or bool(yeni.get("otonom_aktif")) != bool(mevcut.get("otonom_aktif"))
        or bool(yeni.get("canli_durum")) != bool(mevcut.get("canli_durum"))
        or str(yeni.get("son_hata") or "") != str(mevcut.get("son_hata") or "")
    )
    simdi = time.monotonic()
    if not degisti:
        _BELLEK_CACHE[dukkan] = dict(yeni)
        _ANAHTAR_TS[dukkan] = simdi
        return yeni

    def _db_yaz():
        _oturum().execute(
            text(
                """
                INSERT INTO dukkan_durum
                    (dukkan_kodu, otonom_aktif, canli_durum, son_hata, lider_pid, lider_nabiz, guncelleme)
                VALUES
                    (:kod, :otonom, :canli, :hata, :lider, :nabiz, :an)
                ON CONFLICT(dukkan_kodu) DO UPDATE SET
                    otonom_aktif = excluded.otonom_aktif,
                    canli_durum = excluded.canli_durum,
                    son_hata = excluded.son_hata,
                    guncelleme = excluded.guncelleme
                """
            ),
            {
                "kod": dukkan,
                "otonom": bool(yeni["otonom_aktif"]),
                "canli": bool(yeni["canli_durum"]),
                "hata": yeni["son_hata"],
                "lider": yeni.get("lider_pid") or "",
                "nabiz": float(yeni.get("lider_nabiz") or 0),
                "an": time.strftime("%Y-%m-%dT%H:%M:%S"),
            },
        )
        _oturum().commit()

    try:
        _db_yaz()
    except Exception as hata:
        havuzu_temizle(hata)
        if _ssl_baglanti_hatasi_mi(hata):
            try:
                _db_yaz()
            except Exception as ikinci_hata:
                havuzu_temizle(ikinci_hata)
                raise
        else:
            raise

    _BELLEK_CACHE[dukkan] = dict(yeni)
    _ANAHTAR_TS[dukkan] = simdi
    if _BELLEK_TS:
        _BELLEK_TS = simdi
    _redis_yaz(dukkan, yeni)
    return yeni


def otonom_mu(dukkan):
    return bool(oku(dukkan).get("otonom_aktif"))


def canli_mi(dukkan):
    return bool(oku(dukkan).get("canli_durum"))


def acilista_toplu_yukle(kodlar):
    """Açılışta tüm dükkanların otonom bayrağını tek sorguda okur, canlılık bayrağını tek UPDATE ile sıfırlar."""
    global _BELLEK_TS
    _KAYITLI_KODLAR[:] = [str(k).strip() for k in (kodlar or []) if str(k).strip()]
    mevcut = tumunu_oku(zorla=True, db_zorla=True)
    otonom_harita = {}
    toplu_kayit = {}
    for kod in kodlar:
        kayit = dict(mevcut.get(kod) or _bos())
        otonom = bool(kayit.get("otonom_aktif"))
        kayit["canli_durum"] = False
        kayit["son_hata"] = ""
        otonom_harita[kod] = otonom
        toplu_kayit[kod] = kayit
        _BELLEK_CACHE[kod] = kayit
        _redis_yaz(kod, kayit)
    _redis_toplu_yaz(toplu_kayit)
    _BELLEK_TS = time.monotonic()
    try:
        _oturum().execute(
            text(
                "UPDATE dukkan_durum SET canli_durum = FALSE, son_hata = '' "
                "WHERE canli_durum = TRUE OR COALESCE(son_hata, '') <> ''"
            )
        )
        _oturum().commit()
    except Exception as hata:
        havuzu_temizle(hata)
        print(f"[DUKKAN DURUM] acilis toplu sifirlama atlandi: {hata}", flush=True)
    return otonom_harita


def acilista_yukle(dukkan):
    """Yeniden açılışta otonom bayrağını korur. Sahne belleği boş olduğu için canlılık sıfırlanır."""
    kayit = oku(dukkan)
    otonom = bool(kayit.get("otonom_aktif"))
    kaydet(dukkan, otonom_aktif=otonom, canli_durum=False, son_hata="")
    return otonom


def _lider_db_al(dukkan, pid, simdi, zorla, pencere):
    """Veritabanı lider satırını alır. zorla=True takılı kilidi bu sürece devreder."""
    if zorla:
        sorgu = """
            UPDATE dukkan_durum
            SET lider_pid = :pid, lider_nabiz = :simdi
            WHERE dukkan_kodu = :kod
        """
        parametre = {"pid": pid, "simdi": simdi, "kod": dukkan}
    else:
        sorgu = """
            UPDATE dukkan_durum
            SET lider_pid = :pid, lider_nabiz = :simdi
            WHERE dukkan_kodu = :kod
              AND (
                lider_pid IS NULL OR lider_pid = '' OR lider_pid = :pid
                OR lider_nabiz IS NULL OR lider_nabiz < :esik
              )
        """
        parametre = {
            "pid": pid,
            "simdi": simdi,
            "kod": dukkan,
            "esik": simdi - float(pencere),
        }
    try:
        sonuc = _oturum().execute(text(sorgu), parametre)
        _oturum().commit()
        if int(sonuc.rowcount or 0) == 1:
            return True
        if not zorla:
            return False
        _oturum().execute(
            text(
                """
                INSERT INTO dukkan_durum
                    (dukkan_kodu, otonom_aktif, canli_durum, son_hata, lider_pid, lider_nabiz, guncelleme)
                VALUES
                    (:kod, :otonom, :canli, :hata, :pid, :simdi, :an)
                ON CONFLICT(dukkan_kodu) DO UPDATE SET
                    lider_pid = excluded.lider_pid,
                    lider_nabiz = excluded.lider_nabiz
                """
            ),
            {
                "kod": dukkan,
                "otonom": False,
                "canli": False,
                "hata": "",
                "pid": pid,
                "simdi": simdi,
                "an": time.strftime("%Y-%m-%dT%H:%M:%S"),
            },
        )
        _oturum().commit()
        return True
    except Exception as hata:
        havuzu_temizle(hata)
        raise


def lider_ol(dukkan, sure=None, zorla=False):
    """Döngüyü tek süreç yürütür. Kilit süresi dolunca başka işçi devralabilir.

    zorla=True: "17 Salonu Başlat" takılı kalmış lider kilidini bu sürece devreder.
    """
    pid = f"{os.getpid()}:{INSTANCE_UUID}"
    simdi = time.time()
    pencere = float(sure or _kilit_sure)
    r = _redis_al()
    if r is not None:
        try:
            anahtar = f"halic:dukkan:lider:{dukkan}"
            sahip = r.get(anahtar)
            if zorla or sahip in (None, "", pid):
                r.set(anahtar, pid, ex=int(pencere))
                if r.get(anahtar) == pid:
                    if zorla:
                        try:
                            _lider_db_al(dukkan, pid, simdi, True, pencere)
                        except Exception as hata:
                            print(f"[DUKKAN DURUM] lider devralma yazilamadi: {hata}", flush=True)
                    return True
            return False
        except Exception as hata:
            print(f"[DUKKAN DURUM] Redis lider atlandi: {hata}", flush=True)
    return _lider_db_al(dukkan, pid, simdi, zorla, pencere)


def lider_birak(dukkan):
    pid = f"{os.getpid()}:{INSTANCE_UUID}"
    r = _redis_al()
    if r is not None:
        try:
            anahtar = f"halic:dukkan:lider:{dukkan}"
            if r.get(anahtar) == pid:
                r.delete(anahtar)
        except Exception as hata:
            print(f"[DUKKAN DURUM] Redis lider birakilamadi: {hata}", flush=True)
    try:
        _oturum().execute(
            text(
                """
                UPDATE dukkan_durum
                SET lider_pid = '', lider_nabiz = 0
                WHERE dukkan_kodu = :kod AND lider_pid = :pid
                """
            ),
            {"kod": dukkan, "pid": pid},
        )
        _oturum().commit()
    except Exception as hata:
        havuzu_temizle(hata)
        print(f"[DUKKAN DURUM] lider birakma atlandi ({dukkan}): {hata}", flush=True)

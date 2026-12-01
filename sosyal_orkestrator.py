"""Platform başına ayrı süreç. Bir işçinin hatası diğerlerinin kaydını değiştirmez.

Canlı yayın, sayaç ve pey motoruna bağlanmaz. Yorumu işçi, mevcut havuz kapısına bırakır.
"""

import json
import os
import socket
import subprocess
import sys
import threading
import time
from contextlib import contextmanager

from flask import Blueprint, jsonify, request

bp = Blueprint("sosyal_orkestrator", __name__)

KOK = os.path.dirname(os.path.abspath(__file__))
KLASOR = os.path.join(KOK, "instance", "sosyal_orkestrator")
HEDEF_DOSYA = os.path.join(KLASOR, "hedefler.json")
LIDER_PORT = 47321
ILK_BEKLEME = 8
TAVAN_BEKLEME = 60
CHROME_YOK_METIN = "Sunucuda Chrome yok (Yerel PC veya VDS köprüsü gerekir)"
KOPRU_HAZIR_METIN = "Webhook / Yerel Köprü Hazır"
TIKTOK_CEVRIMDISI_METIN = "Yayın Bekleniyor (Çevrimdışı)"

PLATFORMLAR = (
    ("facebook", "Facebook"),
    ("instagram", "Instagram"),
    ("youtube", "YouTube"),
    ("tiktok", "TikTok"),
    ("twitch", "Twitch"),
    ("kick", "Kick"),
)
_AD = {kod: ad for kod, ad in PLATFORMLAR}

_KILIT = threading.Lock()
_IS = {}
_BEKLEME = {}
_YENIDEN = {}
_NESIL = {}
_LIDER = None
_GOZETCI = False


def _yonetici(fn):
    from functools import wraps

    @wraps(fn)
    def sarmal(*args, **kwargs):
        from app import admin_required

        return admin_required(fn)(*args, **kwargs)

    return sarmal


def _klasor():
    os.makedirs(KLASOR, exist_ok=True)


def _kisa_bekle():
    """Kilit denemesi hub'ı çekirdekte tutmasın."""
    try:
        import gevent

        gevent.sleep(0.02)
    except Exception:
        time.sleep(0.02)


def _karar_kilit_al(fh):
    """LOCK_NB ile en fazla 3 saniye dener. Meşgul kilit hub'ı dondurmaz."""
    son = time.monotonic() + 3
    while True:
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except OSError as hata:
            mesgul = isinstance(hata, BlockingIOError) or getattr(hata, "errno", None) in (11, 13, 35, 36)
            if not mesgul or time.monotonic() >= son:
                if mesgul:
                    print("[SOSYAL ORKESTRATOR] karar kilidi alinamadi", flush=True)
                    raise TimeoutError("karar kilidi alinamadi") from hata
                raise
            _kisa_bekle()


@contextmanager
def _karar():
    _klasor()
    yol = os.path.join(KLASOR, "karar.lock")
    fh = open(yol, "a+b")
    try:
        if os.path.getsize(yol) == 0:
            fh.write(b"\0")
            fh.flush()
        fh.seek(0)
        _karar_kilit_al(fh)
        yield
    finally:
        try:
            fh.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        except Exception:
            pass
        fh.close()


_HEDEF_AYAR = "sosyal_orkestrator_hedefler"
_DOSYA_AKTARILDI = False
_HAVUZ_BAYRAGI = threading.local()


def _hubu_bekletmeden(islem, zaman):
    """Sorgu ve alt süreç hub'ı 120 sn kilitlemesin. İç içe çağrı aynı iplikte kalır."""
    if getattr(_HAVUZ_BAYRAGI, "icinde", False):
        return islem()

    def _sar():
        _HAVUZ_BAYRAGI.icinde = True
        try:
            return islem()
        finally:
            _HAVUZ_BAYRAGI.icinde = False

    try:
        import gevent

        yesil = type(gevent.getcurrent()).__name__ == "Greenlet"
    except Exception:
        yesil = False
    if not yesil:
        return _sar()
    try:
        return gevent.get_hub().threadpool.spawn(_sar).get(timeout=zaman)
    except AttributeError:
        return _sar()
    except BaseException as hata:
        if type(hata).__name__ == "Timeout":
            print("[SOSYAL ORKESTRATOR] zaman asimi", flush=True)
            return None
        raise


def _hedef_temizle(ham):
    if not isinstance(ham, dict):
        ham = {}
    temiz = {}
    for kod, _ad in PLATFORMLAR:
        satir = ham.get(kod) if isinstance(ham.get(kod), dict) else {}
        temiz[kod] = {
            "hedef": str(satir.get("hedef") or "")[:500],
            "istenen": bool(satir.get("istenen")),
        }
    return temiz


def _dosya_ham_oku():
    try:
        with open(HEDEF_DOSYA, "r", encoding="utf-8") as dosya:
            ham = json.load(dosya)
    except Exception:
        ham = {}
    return ham if isinstance(ham, dict) else {}


def _db_hedef_oku():
    """Kalıcı kayıt ayar tablosunda. Dosya yalnızca yedek. Hub'ı bekletmez."""

    def _govde():
        try:
            from app import app, db, Ayar
        except Exception:
            return None
        try:
            with app.app_context():
                satir = Ayar.query.filter_by(anahtar=_HEDEF_AYAR).first()
                if satir is None or not str(satir.deger or "").strip():
                    return None
                ham = json.loads(satir.deger)
                return ham if isinstance(ham, dict) else None
        except Exception as hata:
            print("[SOSYAL ORKESTRATOR] hedef okunamadi: %s" % hata, flush=True)
            try:
                from app import db

                db.session.rollback()
            except Exception:
                pass
            return None

    return _hubu_bekletmeden(_govde, 5)


def _db_hedef_oturumu_geri_al():
    try:
        from app import db

        db.session.rollback()
    except Exception:
        pass


def _db_hedef_yaz_govde(kayit):
    from app import app, db, Ayar

    metin = json.dumps(kayit, ensure_ascii=False)
    with app.app_context():
        try:
            satir = Ayar.query.filter_by(anahtar=_HEDEF_AYAR).first()
            if satir is None:
                db.session.add(Ayar(anahtar=_HEDEF_AYAR, deger=metin))
            else:
                satir.deger = metin
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise


def _db_hedef_yaz(kayit):
    """SQL commit hub greenlet'inde beklemez. Hata olursa oturum geri alınır."""

    def _dene():
        global _DOSYA_AKTARILDI
        son = None
        for _deneme in range(2):
            try:
                _db_hedef_yaz_govde(kayit)
                _DOSYA_AKTARILDI = True
                return
            except Exception as hata:
                son = hata
                _db_hedef_oturumu_geri_al()
                time.sleep(0.2)
        print(
            "[KALICILIK] sosyal_orkestrator_hedefler tabloya yazilamadi: %s" % son,
            flush=True,
        )

    if getattr(_HAVUZ_BAYRAGI, "yaziyor", False):
        _db_hedef_yaz_govde(kayit)
        return

    def _sar():
        _HAVUZ_BAYRAGI.yaziyor = True
        try:
            _dene()
        finally:
            _HAVUZ_BAYRAGI.yaziyor = False

    threading.Thread(target=_sar, name="orkestrator-hedef-yaz", daemon=True).start()


def _hedefleri_oku():
    global _DOSYA_AKTARILDI
    ham = _db_hedef_oku()
    dosyadan = not isinstance(ham, dict)
    if dosyadan:
        ham = _dosya_ham_oku()
    temiz = _hedef_temizle(ham)
    if dosyadan and not _DOSYA_AKTARILDI:
        _DOSYA_AKTARILDI = True
        _db_hedef_yaz(temiz)
    return temiz


def _hedefleri_yaz(kayit):
    """Dosya anında yazılır. Tablo commit'i arka plandadır, hub beklemez."""
    _klasor()
    gecici = HEDEF_DOSYA + ".tmp"
    with open(gecici, "w", encoding="utf-8") as dosya:
        json.dump(kayit, dosya, ensure_ascii=False, indent=2)
    os.replace(gecici, HEDEF_DOSYA)
    _db_hedef_yaz(kayit)


def _durum_yol(kod):
    return os.path.join(KLASOR, kod + ".json")


def _dur_yol(kod):
    return os.path.join(KLASOR, kod + ".dur")


def _durum_oku(kod):
    try:
        with open(_durum_yol(kod), "r", encoding="utf-8") as dosya:
            ham = json.load(dosya)
    except Exception:
        ham = {}
    return ham if isinstance(ham, dict) else {}


def _durum_not(kod, durum, mesaj, kalici=None):
    paket = _durum_oku(kod)
    paket["durum"] = durum
    paket["mesaj"] = str(mesaj or "")[:240]
    paket["nabiz"] = time.time()
    if kalici:
        paket["kalici"] = kalici
    else:
        paket.pop("kalici", None)
    gecici = _durum_yol(kod) + ".tmp"
    try:
        _klasor()
        with open(gecici, "w", encoding="utf-8") as dosya:
            json.dump(paket, dosya, ensure_ascii=False)
        os.replace(gecici, _durum_yol(kod))
    except Exception:
        pass


def _pid_calisiyor(pid):
    try:
        pid = int(pid or 0)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        erisim = 0x1000
        tutamac = ctypes.windll.kernel32.OpenProcess(erisim, False, pid)
        if not tutamac:
            return False
        kod = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(tutamac, ctypes.byref(kod))
        ctypes.windll.kernel32.CloseHandle(tutamac)
        return int(kod.value) == 259
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _pid_bitir(pid):
    if not _pid_calisiyor(pid):
        return
    if os.name == "nt":
        def _kes():
            try:
                subprocess.run(
                    ["taskkill", "/PID", str(int(pid)), "/T", "/F"],
                    capture_output=True,
                    timeout=5,
                )
            except Exception as hata:
                print("[SOSYAL ORKESTRATOR] pid kapanmadi: %s" % hata, flush=True)

        threading.Thread(target=_kes, name="sosyal-pid-bitir", daemon=True).start()
        return
    try:
        os.kill(int(pid), 15)
    except OSError:
        pass


def _isci_pid(kod):
    with _KILIT:
        surec = _IS.get(kod)
    if surec is not None and surec.poll() is None:
        return int(surec.pid)
    return int(_durum_oku(kod).get("isci_pid") or 0)


def havuz_api_url():
    """İşçinin yorum bırakacağı uzak havuz. Tanımsızsa boş."""
    adres = (os.environ.get("HAVUZ_API_URL") or "").strip().rstrip("/")
    if adres.startswith("http://") or adres.startswith("https://"):
        return adres
    return ""


def _isci_ortami():
    ortam = os.environ.copy()
    adres = havuz_api_url()
    if adres:
        ortam["HAVUZ_API_URL"] = adres
    return ortam


def _istek_no(kod):
    with _KILIT:
        _NESIL[kod] = int(_NESIL.get(kod) or 0) + 1
        return _NESIL[kod]


def _istek_guncel(kod, no):
    with _KILIT:
        return _NESIL.get(kod) == no


def _orijinal_popen():
    """Gevent yamasından önceki CPython Popen. Çocuk izleyicisi hub'ı beklemez."""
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


def _baslat_bir(kod, hedef, no=None):
    """Tek platform. İstisna bu fonksiyonun içinde kalır."""
    hedef = str(hedef or "").strip()[:500]
    if kod not in _AD:
        return "hata", "Platform tanınmadı."
    if not hedef:
        return "bos", "Hedef yok."
    try:
        with _karar():
            if no is not None and not _istek_guncel(kod, no):
                return "atlandi", "İstek güncellendi."
            kayit = _hedefleri_oku()
            ayni = (
                _pid_calisiyor(_isci_pid(kod))
                and str(kayit[kod].get("hedef") or "") == hedef
            )
            kayit[kod]["hedef"] = hedef
            kayit[kod]["istenen"] = True
            _hedefleri_yaz(kayit)
            if ayni:
                return "bagli", "Zaten çalışıyor."
            _durdur_kilit_icinde(kod, istenen_sil=False)
            dur = _dur_yol(kod)
            if os.path.exists(dur):
                try:
                    os.remove(dur)
                except Exception:
                    pass
            _durum_not(kod, "baglaniyor", "Süreç açılıyor")
            if no is not None and not _istek_guncel(kod, no):
                kayit = _hedefleri_oku()
                kayit[kod]["istenen"] = False
                _hedefleri_yaz(kayit)
                return "atlandi", "İstek güncellendi."
            gunluk_yol = os.path.join(KLASOR, kod + ".log")
            gunluk = open(gunluk_yol, "a", encoding="utf-8")
            gunluk.write("\n--- %s ---\n" % time.strftime("%Y-%m-%d %H:%M:%S"))
            gunluk.flush()
            Popen = _orijinal_popen()
            surec = Popen(
                [
                    sys.executable,
                    "-u",
                    os.path.join(KOK, "sosyal_isci.py"),
                    "--platform",
                    kod,
                    "--hedef",
                    hedef,
                    "--durum",
                    _durum_yol(kod),
                    "--dur",
                    dur,
                ],
                cwd=KOK,
                stdout=gunluk,
                stderr=subprocess.STDOUT,
                env=_isci_ortami(),
                creationflags=0x08000000 if os.name == "nt" else 0,
            )
            with _KILIT:
                eski = _IS.get(kod)
                _IS[kod] = surec
                _BEKLEME[kod] = ILK_BEKLEME
                _YENIDEN[kod] = 0
            if eski is not None:
                try:
                    eski.wait(timeout=0)
                except Exception:
                    pass
        return "baglaniyor", "Bağlanıyor."
    except Exception as hata:
        _durum_not(kod, "hata", str(hata)[:180])
        return "hata", str(hata)[:180]


def _durdur_kilit_icinde(kod, istenen_sil):
    if istenen_sil:
        kayit = _hedefleri_oku()
        kayit[kod]["istenen"] = False
        _hedefleri_yaz(kayit)
    try:
        with open(_dur_yol(kod), "w", encoding="utf-8") as dosya:
            dosya.write("1")
    except Exception:
        pass
    durum = _durum_oku(kod)
    pid = _isci_pid(kod)
    _pid_bitir(pid)
    if durum.get("chrome_bizim"):
        _pid_bitir(durum.get("chrome_pid"))
    with _KILIT:
        _IS.pop(kod, None)
        _YENIDEN[kod] = 0
    _durum_not(kod, "kapali", "Durduruldu")


def bos_slotu_doldur(platform, hedef):
    """Platform işçisi boşsa bu hesabı bağlar. Doluysa çalışan hedefi değiştirmez."""
    kod = str(platform or "").strip().lower()
    if kod not in _AD:
        return "atlandi", "Platform işçisi yok."
    hedef = str(hedef or "").strip()[:500]
    if not hedef:
        return "bos", "Hedef yok."
    kayit = _hedefleri_oku()
    mevcut = str((kayit.get(kod) or {}).get("hedef") or "").strip()
    if mevcut and mevcut != hedef:
        return "dolu", "Mevcut dinleyici duruyor."
    if mevcut == hedef and _pid_calisiyor(_isci_pid(kod)):
        return "bagli", "Zaten çalışıyor."
    no = _istek_no(kod)
    with _KILIT:
        _YENIDEN[kod] = time.time() + 15
    _durum_not(kod, "baglaniyor", "Arka planda bağlanıyor")
    from hata_izolasyonu import arkaplanda

    arkaplanda(kod, lambda: _baslat_bir(kod, hedef, no), lambda metin: _durum_not(kod, "hata", metin))
    return "baglaniyor", "Arka planda bağlanıyor."


def hedefi_birak(platform, hedef):
    """Yalnızca bu hesabın işçisini durdurur. SQL ve kilit hub'da beklenmez."""
    kod = str(platform or "").strip().lower()
    hedef = str(hedef or "").strip()
    if kod not in _AD or not hedef:
        return False

    def _is():
        try:
            with _karar():
                kayit = _hedefleri_oku()
                if str((kayit.get(kod) or {}).get("hedef") or "").strip() != hedef:
                    return
                kayit[kod]["istenen"] = False
                _hedefleri_yaz(kayit)
            _istek_no(kod)
            _durum_not(kod, "kapali", "Durduruluyor")
            _durdur_bir(kod)
        except Exception as hata:
            print("[SOSYAL ORKESTRATOR] hedef birakilamadi: %s" % hata, flush=True)
            _db_hedef_oturumu_geri_al()

    threading.Thread(target=_is, name="orkestrator-birak", daemon=True).start()
    return True


def _durdur_bir(kod):
    if kod not in _AD:
        return False
    with _karar():
        _durdur_kilit_icinde(kod, istenen_sil=True)
    return True


def _chrome_yok_mu(durum):
    if str((durum or {}).get("kalici") or "") == "chrome_yok":
        return True
    mesaj = str((durum or {}).get("mesaj") or "").lower()
    return "chrome bulunamadı" in mesaj or "sunucuda chrome yok" in mesaj


def _chrome_kalici_dur(kod):
    """Chrome yoksa işçiyi kapatır. Facebook ve Instagram kartı sakin köprü durumunda kalır."""
    with _karar():
        kayit = _hedefleri_oku()
        satir = kayit.get(kod)
        if isinstance(satir, dict) and satir.get("istenen"):
            satir["istenen"] = False
            _hedefleri_yaz(kayit)
        with _KILIT:
            _IS.pop(kod, None)
            _YENIDEN[kod] = 0
            _BEKLEME[kod] = ILK_BEKLEME
    if kod in ("facebook", "instagram"):
        _durum_not(kod, KOPRU_HAZIR_METIN, KOPRU_HAZIR_METIN, kalici="chrome_yok")
        return
    _durum_not(kod, "hata", CHROME_YOK_METIN, kalici="chrome_yok")


def _tiktok_cevrimdisi_mi(durum):
    mesaj = str((durum or {}).get("mesaj") or "").lower()
    return "useroffline" in mesaj or "user offline" in mesaj


def _kart(kod, kayit=None):
    kayit = kayit or _hedefleri_oku()
    satir = kayit.get(kod) or {"hedef": "", "istenen": False}
    durum = _durum_oku(kod)
    calisiyor = _pid_calisiyor(_isci_pid(kod))
    gorunen = str(durum.get("durum") or "kapali")
    mesaj = str(durum.get("mesaj") or "")
    if kod in ("facebook", "instagram") and _chrome_yok_mu(durum) and not calisiyor:
        return {
            "kod": kod,
            "ad": _AD[kod],
            "hedef": satir.get("hedef") or "",
            "istenen": bool(satir.get("istenen")),
            "durum": KOPRU_HAZIR_METIN,
            "mesaj": KOPRU_HAZIR_METIN,
            "son_yorum": str(durum.get("son_yorum") or ""),
            "port": durum.get("port") or "",
            "calisiyor": False,
        }
    if kod == "tiktok" and _tiktok_cevrimdisi_mi(durum):
        return {
            "kod": kod,
            "ad": _AD[kod],
            "hedef": satir.get("hedef") or "",
            "istenen": bool(satir.get("istenen")),
            "durum": TIKTOK_CEVRIMDISI_METIN,
            "mesaj": TIKTOK_CEVRIMDISI_METIN,
            "son_yorum": str(durum.get("son_yorum") or ""),
            "port": durum.get("port") or "",
            "calisiyor": calisiyor,
        }
    if satir.get("istenen") and not calisiyor:
        gorunen = "baglaniyor"
        if not mesaj or gorunen == "kapali":
            mesaj = "Yeniden bağlanacak"
    elif not satir.get("istenen") and not calisiyor:
        gorunen = "kapali"
    if gorunen not in ("bagli", "baglaniyor", "hata", "kapali"):
        gorunen = "hata"
    return {
        "kod": kod,
        "ad": _AD[kod],
        "hedef": satir.get("hedef") or "",
        "istenen": bool(satir.get("istenen")),
        "durum": gorunen,
        "mesaj": mesaj,
        "son_yorum": str(durum.get("son_yorum") or ""),
        "port": durum.get("port") or "",
        "calisiyor": calisiyor,
    }


def _govde():
    kayit = _hedefleri_oku()
    return {
        "success": True,
        "platformlar": [_kart(kod, kayit) for kod, _ad in PLATFORMLAR],
    }


def _gelen_hedefler(veri):
    ham = (veri or {}).get("hedefler")
    if not isinstance(ham, dict):
        ham = {}
    kayit = _hedefleri_oku()
    for kod, _ad in PLATFORMLAR:
        if kod in ham:
            kayit[kod]["hedef"] = str(ham.get(kod) or "").strip()[:500]
        elif kod in (veri or {}) and kod != "hedefler":
            kayit[kod]["hedef"] = str((veri or {}).get(kod) or "").strip()[:500]
    return kayit


def _gozetci_dongu():
    while True:
        time.sleep(3)
        try:
            _hubu_bekletmeden(_gozetci_turu, 8)
        except Exception as hata:
            print("[SOSYAL ORKESTRATOR] gozetci: %s" % hata, flush=True)


def _gozetci_turu():
    simdi = time.time()
    kayit = _hedefleri_oku()
    for kod, _ad in PLATFORMLAR:
      try:
        satir = kayit.get(kod) or {}
        if not satir.get("istenen") or not str(satir.get("hedef") or "").strip():
            continue
        if _chrome_yok_mu(_durum_oku(kod)) and not _pid_calisiyor(_isci_pid(kod)):
            _chrome_kalici_dur(kod)
            continue
        if _pid_calisiyor(_isci_pid(kod)):
            nabiz = float(_durum_oku(kod).get("nabiz") or 0)
            if nabiz and simdi - nabiz > 90:
                with _karar():
                    if _hedefleri_oku()[kod].get("istenen"):
                        _durdur_kilit_icinde(kod, istenen_sil=False)
                        _durum_not(kod, "baglaniyor", "Nabız kesildi, yeniden bağlanacak")
                        with _KILIT:
                            _YENIDEN[kod] = simdi + _BEKLEME.get(kod, ILK_BEKLEME)
            else:
                if str(_durum_oku(kod).get("durum") or "") == "bagli":
                    with _KILIT:
                        _BEKLEME[kod] = ILK_BEKLEME
            continue
        with _KILIT:
            zaman = _YENIDEN.get(kod) or 0
        if zaman and simdi < zaman:
            continue
        _durum_not(kod, "baglaniyor", "Kopan işçi yeniden bağlanıyor")
        kod_sonuc, _mesaj = _baslat_bir(kod, satir.get("hedef") or "")
        with _KILIT:
            bekleme = min(TAVAN_BEKLEME, max(ILK_BEKLEME, _BEKLEME.get(kod, ILK_BEKLEME) * 2))
            if kod_sonuc == "hata":
                _BEKLEME[kod] = bekleme
                _YENIDEN[kod] = time.time() + bekleme
            else:
                _YENIDEN[kod] = time.time() + _BEKLEME.get(kod, ILK_BEKLEME)
      except Exception as hata:
        _durum_not(kod, "hata", str(hata)[:180])
        print("[SOSYAL ORKESTRATOR] %s gozetci: %s" % (kod, hata), flush=True)


def _gozetci_baslat():
    global _LIDER, _GOZETCI
    if _GOZETCI:
        return
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", LIDER_PORT))
        sock.listen(1)
    except OSError:
        sock.close()
        return
    _LIDER = sock
    _GOZETCI = True
    threading.Thread(target=_gozetci_dongu, name="sosyal-orkestrator-gozetci", daemon=True).start()


@bp.record_once
def _kayitta(state):
    try:
        _klasor()
        _gozetci_baslat()
        print("[SOSYAL ORKESTRATOR] hazir", flush=True)
    except Exception as hata:
        print("[SOSYAL ORKESTRATOR] baslangic atlandi: %s" % hata, flush=True)


@bp.route("/admin/sosyal-orkestrator/durum", methods=["GET"])
@_yonetici
def durum():
    _gozetci_baslat()
    return jsonify(_govde())


@bp.route("/admin/sosyal-orkestrator/hedef-kaydet", methods=["POST"])
@_yonetici
def hedef_kaydet():
    """Kullanıcı adı / yayın adresini işçiyi başlatmadan kalıcı yazar."""
    veri = request.get_json(silent=True) or {}
    kod = str(veri.get("platform") or "").strip().lower()
    if kod not in _AD:
        return jsonify({"success": False, "mesaj": "Platform tanınmadı."}), 400
    hedef = str(veri.get("hedef") if "hedef" in veri else "").strip()[:500]
    with _karar():
        kayit = _hedefleri_oku()
        kayit[kod]["hedef"] = hedef
        _hedefleri_yaz(kayit)
    govde = _govde()
    govde["mesaj"] = _AD[kod] + " adresi kaydedildi."
    return jsonify(govde)


@bp.route("/admin/sosyal-orkestrator/baglan", methods=["POST"])
@_yonetici
def baglan():
    _gozetci_baslat()
    veri = request.get_json(silent=True) or {}
    kod = str(veri.get("platform") or "").strip().lower()
    hedef = str(veri.get("hedef") or "").strip()
    if kod not in _AD:
        return jsonify({"success": False, "mesaj": "Platform tanınmadı."}), 400
    if not hedef:
        return jsonify({"success": False, "mesaj": _AD[kod] + " için yayın adresi veya kullanıcı adı gerekli.", "platform": kod}), 400
    no = _istek_no(kod)
    with _KILIT:
        _YENIDEN[kod] = time.time() + 15
    with _karar():
        kayit = _hedefleri_oku()
        kayit[kod]["hedef"] = hedef
        kayit[kod]["istenen"] = True
        _hedefleri_yaz(kayit)
    _durum_not(kod, "baglaniyor", "Arka planda bağlanıyor")
    from hata_izolasyonu import arkaplanda

    arkaplanda(kod, lambda: _baslat_bir(kod, hedef, no), lambda metin: _durum_not(kod, "hata", metin))
    govde = _govde()
    govde["mesaj"] = _AD[kod] + " bağlantısı arka planda başlatıldı."
    govde["success"] = True
    return jsonify(govde)


@bp.route("/admin/sosyal-orkestrator/durdur", methods=["POST"])
@_yonetici
def durdur():
    veri = request.get_json(silent=True) or {}
    kod = str(veri.get("platform") or "").strip().lower()
    if kod not in _AD:
        return jsonify({"success": False, "mesaj": "Platform tanınmadı."}), 400
    with _karar():
        kayit = _hedefleri_oku()
        kayit[kod]["istenen"] = False
        _hedefleri_yaz(kayit)
    _istek_no(kod)
    _durum_not(kod, "kapali", "Durduruluyor")
    from hata_izolasyonu import arkaplanda

    arkaplanda(kod + "-dur", lambda: _durdur_bir(kod), lambda metin: _durum_not(kod, "hata", metin))
    govde = _govde()
    govde["mesaj"] = _AD[kod] + " durduruluyor."
    govde["success"] = True
    return jsonify(govde)


@bp.route("/admin/sosyal-orkestrator/tumunu-bagla", methods=["POST"])
@_yonetici
def tumunu_bagla():
    """Dolu hedefleri peş peşe sürece verir. Biri hata verirse döngü sürer."""
    _gozetci_baslat()
    veri = request.get_json(silent=True) or {}
    kayit = _gelen_hedefler(veri)
    with _karar():
        mevcut = _hedefleri_oku()
        for kod, _ad in PLATFORMLAR:
            mevcut[kod]["hedef"] = kayit[kod]["hedef"]
            mevcut[kod]["istenen"] = bool(kayit[kod]["hedef"])
        _hedefleri_yaz(mevcut)
    nolar = {kod: _istek_no(kod) for kod, _ad in PLATFORMLAR}
    for kod, _ad in PLATFORMLAR:
        if kayit[kod]["hedef"]:
            _durum_not(kod, "baglaniyor", "Arka planda bağlanıyor")
    from hata_izolasyonu import arkaplanda

    arkaplanda("tumunu-bagla", lambda: _tumunu_bagla_is(kayit, nolar))
    govde = _govde()
    if not any(kayit[kod]["hedef"] for kod, _ad in PLATFORMLAR):
        govde["mesaj"] = "Bağlanacak platform yok. Kartlara yayın adresi veya kullanıcı adı yazın."
    else:
        govde["mesaj"] = "Bağlantılar arka planda başlatıldı."
    govde["success"] = True
    return jsonify(govde)


def _tumunu_bagla_is(kayit, nolar):
    for kod, ad in PLATFORMLAR:
        try:
            hedef = kayit[kod]["hedef"]
            if not hedef:
                _durdur_bir(kod)
                continue
            sonuc, mesaj = _baslat_bir(kod, hedef, nolar.get(kod))
            if sonuc == "hata":
                _durum_not(kod, "hata", mesaj)
                print("[SOSYAL ORKESTRATOR] %s: %s" % (ad, mesaj), flush=True)
        except Exception as hata:
            _durum_not(kod, "hata", str(hata)[:180])
            print("[SOSYAL ORKESTRATOR] %s: %s" % (ad, hata), flush=True)


def _tumunu_durdur_is():
    for kod, ad in PLATFORMLAR:
        try:
            _durdur_bir(kod)
        except Exception as hata:
            _durum_not(kod, "hata", str(hata)[:180])
            print("[SOSYAL ORKESTRATOR] %s: %s" % (ad, hata), flush=True)


@bp.route("/admin/sosyal-orkestrator/tumunu-durdur", methods=["POST"])
@_yonetici
def tumunu_durdur():
    with _karar():
        kayit = _hedefleri_oku()
        for kod, _ad in PLATFORMLAR:
            kayit[kod]["istenen"] = False
        _hedefleri_yaz(kayit)
    for kod, _ad in PLATFORMLAR:
        _istek_no(kod)
    for kod, _ad in PLATFORMLAR:
        _durum_not(kod, "kapali", "Durduruluyor")
    from hata_izolasyonu import arkaplanda

    arkaplanda("tumunu-durdur", _tumunu_durdur_is)
    govde = _govde()
    govde["mesaj"] = "Tüm işçiler arka planda durduruluyor."
    govde["success"] = True
    return jsonify(govde)

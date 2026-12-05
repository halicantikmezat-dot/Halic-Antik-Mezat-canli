"""Platform başına üst kutu ve hesap başına ek işçi (`moduller/sosyal_havuz/orkestrator.py`)."""

import hashlib
import json
import os
import socket
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from functools import wraps

from flask import Blueprint, jsonify, request

bp = Blueprint("sosyal_orkestrator", __name__)

KOK = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_YEREL_KLASOR = os.path.join(KOK, "instance", "sosyal_orkestrator")
KLASOR = "/var/data/sosyal_orkestrator" if os.path.isdir("/var/data") else _YEREL_KLASOR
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
_TARAYICI_PLATFORMLAR = ("facebook", "instagram")

_KILIT = threading.Lock()
_IS = {}
_BEKLEME = {}
_YENIDEN = {}
_NESIL = {}
_LIDER = None
_GOZETCI = False

_HEDEF_AYAR = "sosyal_orkestrator_hedefler"
_DOSYA_AKTARILDI = False
_HAVUZ_BAYRAGI = threading.local()


def _yonetici(fn):
    @wraps(fn)
    def sarmal(*args, **kwargs):
        from moduller.cekirdek import admin_required

        return admin_required(fn)(*args, **kwargs)

    return sarmal


def _klasor():
    os.makedirs(KLASOR, exist_ok=True)


def _kisa_bekle():
    try:
        import gevent

        gevent.sleep(0.02)
    except Exception:
        time.sleep(0.02)


def _karar_kilit_al(fh):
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


def _gozetci_devre_disi_mi():
    bayrak = (os.environ.get("RENDER_FFMPEG_KAPALI") or "").strip().lower()
    if bayrak in ("1", "true", "evet", "yes", "on"):
        return True
    if bayrak in ("0", "false", "hayir", "no", "off"):
        return False
    return bool((os.environ.get("RENDER") or "").strip())


def _yesil_hatta_mi():
    try:
        import gevent

        return isinstance(gevent.getcurrent(), gevent.Greenlet)
    except Exception:
        return False


def _hubu_bekletmeden(islem, _zaman=None):
    if getattr(_HAVUZ_BAYRAGI, "icinde", False):
        return islem()
    _HAVUZ_BAYRAGI.icinde = True
    try:
        return islem()
    finally:
        _HAVUZ_BAYRAGI.icinde = False


def _slot_anahtar(platform, hedef):
    platform = str(platform or "").strip().lower()
    hesap = str(hedef or "").strip()[:500].casefold()
    ozet = hashlib.sha1(hesap.encode("utf-8")).hexdigest()[:12]
    return platform + "__" + ozet


def _coklu_temizle(ham):
    if not isinstance(ham, dict):
        return {}
    temiz = {}
    for _anahtar, satir in ham.items():
        if not isinstance(satir, dict):
            continue
        platform = str(satir.get("platform") or "").strip().lower()
        hedef = str(satir.get("hedef") or "").strip()[:500]
        if platform not in _AD or not hedef:
            continue
        temiz[_slot_anahtar(platform, hedef)] = {
            "platform": platform,
            "hedef": hedef,
            "istenen": bool(satir.get("istenen")),
            "mod": "kopru" if str(satir.get("mod") or "") == "kopru" else "isci",
        }
    return temiz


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
    temiz["coklu"] = _coklu_temizle(ham.get("coklu"))
    return temiz


def _dosya_ham_oku():
    try:
        with open(HEDEF_DOSYA, "r", encoding="utf-8") as dosya:
            ham = json.load(dosya)
    except Exception:
        ham = {}
    return ham if isinstance(ham, dict) else {}


def _db_hedef_oku():
    def _govde():
        try:
            from moduller.cekirdek import app, db
            from moduller.web_panel.modeller import Ayar
        except Exception:
            return None
        with app.app_context():
            try:
                satir = Ayar.query.filter_by(anahtar=_HEDEF_AYAR).first()
                if satir is None or not str(satir.deger or "").strip():
                    return None
                ham = json.loads(satir.deger)
                return ham if isinstance(ham, dict) else None
            except Exception as hata:
                print("[SOSYAL ORKESTRATOR] hedef okunamadi: %s" % hata, flush=True)
                try:
                    db.session.rollback()
                except Exception:
                    pass
                return None
            finally:
                try:
                    db.session.remove()
                except Exception:
                    pass

    return _hubu_bekletmeden(_govde, 3)


def _db_hedef_oturumu_geri_al():
    try:
        from moduller.cekirdek import app, db

        with app.app_context():
            db.session.rollback()
    except Exception:
        pass


def _db_hedef_yaz_govde(kayit):
    from moduller.cekirdek import app, db
    from moduller.web_panel.modeller import Ayar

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
        finally:
            try:
                db.session.remove()
            except Exception:
                pass


def _db_hedef_yaz(kayit):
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
                if _yesil_hatta_mi():
                    import gevent

                    gevent.sleep(0.2)
                else:
                    time.sleep(0.2)
        print("[KALICILIK] sosyal_orkestrator_hedefler tabloya yazilamadi: %s" % son, flush=True)

    if getattr(_HAVUZ_BAYRAGI, "yaziyor", False):
        _db_hedef_yaz_govde(kayit)
        return

    def _sar():
        _HAVUZ_BAYRAGI.yaziyor = True
        try:
            _dene()
        finally:
            _HAVUZ_BAYRAGI.yaziyor = False

    if _yesil_hatta_mi():
        import gevent

        gevent.spawn(_sar)
        return
    _sar()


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

        tutamac = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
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
                subprocess.run(["taskkill", "/PID", str(int(pid)), "/T", "/F"], capture_output=True, timeout=5)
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
    adres = (os.environ.get("HAVUZ_API_URL") or "").strip().rstrip("/")
    return adres if (adres.startswith("http://") or adres.startswith("https://")) else ""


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
            ayni = _pid_calisiyor(_isci_pid(kod)) and str(kayit[kod].get("hedef") or "") == hedef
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
                [sys.executable, "-u", os.path.join(KOK, "sosyal_isci.py"), "--platform", kod, "--hedef", hedef, "--durum", _durum_yol(kod), "--dur", dur],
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
    _pid_bitir(_isci_pid(kod))
    if durum.get("chrome_bizim"):
        _pid_bitir(durum.get("chrome_pid"))
    with _KILIT:
        _IS.pop(kod, None)
        _YENIDEN[kod] = 0
    _durum_not(kod, "kapali", "Durduruldu")


def _coklu_yaz(platform, hedef, mod):
    anahtar = _slot_anahtar(platform, hedef)
    with _karar():
        kayit = _hedefleri_oku()
        kayit.setdefault("coklu", {})[anahtar] = {
            "platform": platform,
            "hedef": hedef,
            "istenen": True,
            "mod": "kopru" if mod == "kopru" else "isci",
        }
        _hedefleri_yaz(kayit)
    return anahtar


def _tarayici_mesgul(platform, haric=""):
    if platform not in _TARAYICI_PLATFORMLAR:
        return False
    kayit = _hedefleri_oku()
    ust = kayit.get(platform) or {}
    if _pid_calisiyor(_isci_pid(platform)) or (ust.get("istenen") and str(ust.get("hedef") or "").strip()):
        return True
    for anahtar, satir in (kayit.get("coklu") or {}).items():
        if anahtar == haric or str(satir.get("platform") or "") != platform or str(satir.get("mod") or "isci") == "kopru":
            continue
        if satir.get("istenen") or _pid_calisiyor(_isci_pid(anahtar)):
            return True
    return False


def _durdur_slot(anahtar, istenen_sil):
    if istenen_sil:
        kayit = _hedefleri_oku()
        satir = (kayit.get("coklu") or {}).get(anahtar)
        if isinstance(satir, dict):
            satir["istenen"] = False
            _hedefleri_yaz(kayit)
    try:
        with open(_dur_yol(anahtar), "w", encoding="utf-8") as dosya:
            dosya.write("1")
    except Exception:
        pass
    durum = _durum_oku(anahtar)
    _pid_bitir(_isci_pid(anahtar))
    if durum.get("chrome_bizim"):
        _pid_bitir(durum.get("chrome_pid"))
    with _KILIT:
        _IS.pop(anahtar, None)
        _YENIDEN[anahtar] = 0
    _durum_not(anahtar, "kapali", "Durduruldu")


def _baslat_coklu(platform, hedef, no=None):
    hedef = str(hedef or "").strip()[:500]
    if platform not in _AD:
        return "hata", "Platform tanınmadı."
    if not hedef:
        return "bos", "Hedef yok."
    anahtar = _slot_anahtar(platform, hedef)
    try:
        with _karar():
            if no is not None and not _istek_guncel(anahtar, no):
                return "atlandi", "İstek güncellendi."
            if platform in _TARAYICI_PLATFORMLAR and _tarayici_mesgul(platform, haric=anahtar):
                kayit = _hedefleri_oku()
                kayit.setdefault("coklu", {})[anahtar] = {"platform": platform, "hedef": hedef, "istenen": True, "mod": "kopru"}
                _hedefleri_yaz(kayit)
                _durum_not(anahtar, KOPRU_HAZIR_METIN, KOPRU_HAZIR_METIN)
                return "bagli", KOPRU_HAZIR_METIN
            kayit = _hedefleri_oku()
            once = (kayit.get("coklu") or {}).get(anahtar) or {}
            ayni = _pid_calisiyor(_isci_pid(anahtar)) and str(once.get("hedef") or "") == hedef and str(once.get("mod") or "isci") == "isci"
            kayit.setdefault("coklu", {})[anahtar] = {"platform": platform, "hedef": hedef, "istenen": True, "mod": "isci"}
            _hedefleri_yaz(kayit)
            if ayni:
                return "bagli", "Zaten çalışıyor."
            _durdur_slot(anahtar, istenen_sil=False)
            dur = _dur_yol(anahtar)
            if os.path.exists(dur):
                try:
                    os.remove(dur)
                except Exception:
                    pass
            _durum_not(anahtar, "baglaniyor", "Süreç açılıyor")
            if no is not None and not _istek_guncel(anahtar, no):
                kayit = _hedefleri_oku()
                satir = (kayit.get("coklu") or {}).get(anahtar)
                if isinstance(satir, dict):
                    satir["istenen"] = False
                    _hedefleri_yaz(kayit)
                return "atlandi", "İstek güncellendi."
            gunluk_yol = os.path.join(KLASOR, anahtar + ".log")
            gunluk = open(gunluk_yol, "a", encoding="utf-8")
            gunluk.write("\n--- %s ---\n" % time.strftime("%Y-%m-%d %H:%M:%S"))
            gunluk.flush()
            Popen = _orijinal_popen()
            surec = Popen(
                [sys.executable, "-u", os.path.join(KOK, "sosyal_isci.py"), "--platform", platform, "--hedef", hedef, "--durum", _durum_yol(anahtar), "--dur", dur],
                cwd=KOK,
                stdout=gunluk,
                stderr=subprocess.STDOUT,
                env=_isci_ortami(),
                creationflags=0x08000000 if os.name == "nt" else 0,
            )
            with _KILIT:
                eski = _IS.get(anahtar)
                _IS[anahtar] = surec
                _BEKLEME[anahtar] = ILK_BEKLEME
                _YENIDEN[anahtar] = 0
            if eski is not None:
                try:
                    eski.wait(timeout=0)
                except Exception:
                    pass
        return "baglaniyor", "Bağlanıyor."
    except Exception as hata:
        _durum_not(anahtar, "hata", str(hata)[:180])
        return "hata", str(hata)[:180]


def _coklu_slotu_doldur(platform, hedef):
    anahtar = _slot_anahtar(platform, hedef)
    kayit = _hedefleri_oku()
    satir = (kayit.get("coklu") or {}).get(anahtar) or {}
    if str(satir.get("hedef") or "") == hedef and satir.get("istenen"):
        if str(satir.get("mod") or "") == "kopru":
            return "bagli", KOPRU_HAZIR_METIN
        if _pid_calisiyor(_isci_pid(anahtar)):
            return "bagli", "Zaten çalışıyor."
    if platform in _TARAYICI_PLATFORMLAR and _tarayici_mesgul(platform, haric=anahtar):
        _coklu_yaz(platform, hedef, "kopru")
        _durum_not(anahtar, KOPRU_HAZIR_METIN, KOPRU_HAZIR_METIN)
        return "bagli", KOPRU_HAZIR_METIN
    no = _istek_no(anahtar)
    with _KILIT:
        _YENIDEN[anahtar] = time.time() + 15
    _durum_not(anahtar, "baglaniyor", "Arka planda bağlanıyor")
    _coklu_yaz(platform, hedef, "isci")
    from hata_izolasyonu import arkaplanda

    arkaplanda(anahtar, lambda: _baslat_coklu(platform, hedef, no), lambda metin: _durum_not(anahtar, "hata", metin))
    return "baglaniyor", "Arka planda bağlanıyor."


def _coklu_hedefi_birak(platform, hedef):
    anahtar = _slot_anahtar(platform, hedef)
    with _karar():
        kayit = _hedefleri_oku()
        satir = (kayit.get("coklu") or {}).get(anahtar)
        if not isinstance(satir, dict) or str(satir.get("hedef") or "").strip() != hedef:
            return False
        satir["istenen"] = False
        _hedefleri_yaz(kayit)
    _istek_no(anahtar)
    _durum_not(anahtar, "kapali", "Durduruluyor")
    with _karar():
        _durdur_slot(anahtar, istenen_sil=True)
    return True


def bos_slotu_doldur(platform, hedef):
    kod = str(platform or "").strip().lower()
    if kod not in _AD:
        return "atlandi", "Platform işçisi yok."
    hedef = str(hedef or "").strip()[:500]
    if not hedef:
        return "bos", "Hedef yok."
    kayit = _hedefleri_oku()
    mevcut = str((kayit.get(kod) or {}).get("hedef") or "").strip()
    if mevcut and mevcut != hedef:
        return _coklu_slotu_doldur(kod, hedef)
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
    kod = str(platform or "").strip().lower()
    hedef = str(hedef or "").strip()[:500]
    if kod not in _AD or not hedef:
        return False

    def _is():
        try:
            _coklu_hedefi_birak(kod, hedef)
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
        return {"kod": kod, "ad": _AD[kod], "hedef": satir.get("hedef") or "", "istenen": bool(satir.get("istenen")), "durum": KOPRU_HAZIR_METIN, "mesaj": KOPRU_HAZIR_METIN, "son_yorum": str(durum.get("son_yorum") or ""), "port": durum.get("port") or "", "calisiyor": False}
    if kod == "tiktok" and _tiktok_cevrimdisi_mi(durum):
        return {"kod": kod, "ad": _AD[kod], "hedef": satir.get("hedef") or "", "istenen": bool(satir.get("istenen")), "durum": TIKTOK_CEVRIMDISI_METIN, "mesaj": TIKTOK_CEVRIMDISI_METIN, "son_yorum": str(durum.get("son_yorum") or ""), "port": durum.get("port") or "", "calisiyor": calisiyor}
    if satir.get("istenen") and not calisiyor:
        gorunen = "baglaniyor"
        if not mesaj:
            mesaj = "Yeniden bağlanacak"
    elif not satir.get("istenen") and not calisiyor:
        gorunen = "kapali"
    if gorunen not in ("bagli", "baglaniyor", "hata", "kapali"):
        gorunen = "hata"
    return {"kod": kod, "ad": _AD[kod], "hedef": satir.get("hedef") or "", "istenen": bool(satir.get("istenen")), "durum": gorunen, "mesaj": mesaj, "son_yorum": str(durum.get("son_yorum") or ""), "port": durum.get("port") or "", "calisiyor": calisiyor}


def _govde():
    kayit = _hedefleri_oku()
    return {"success": True, "platformlar": [_kart(kod, kayit) for kod, _ad in PLATFORMLAR]}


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


_YAYIN = {"zaman": 0.0, "durum": None, "acik_goruldu": False, "kapali_tur": 0}
_YAYIN_ONBELLEK_SN = 4.0


def _uzak_yayin_aktif(uzak):
    """PC destekli mod: gerçek yayın durumu ana sunucudadır (HAVUZ_API_URL). Okunamazsa None."""
    from urllib.request import Request, urlopen

    try:
        with urlopen(Request(uzak + "/api/canli-yayin/durum", headers={"Accept": "application/json"}), timeout=1.5) as yanit:
            if int(getattr(yanit, "status", 200) or 200) != 200:
                return None
            veri = json.loads(yanit.read(65536).decode("utf-8", "replace"))
    except Exception:
        return None
    if not isinstance(veri, dict):
        return None
    return bool(str(veri.get("aktif_dukkan") or "").strip())


def yayin_durumu(taze=False):
    """True: "diger" yayını açık, False: kesin kapalı, None: bilinmiyor (bilinmiyorsa mevcut davranış korunur).

    Yerelde bellekten (kilitsiz, ucuz), HAVUZ_API_URL varsa ana sunucudan 4 sn önbellekli okunur.
    """
    simdi = time.time()
    if not taze and simdi - _YAYIN["zaman"] < _YAYIN_ONBELLEK_SN:
        return _YAYIN["durum"]
    durum = None
    try:
        uzak = havuz_api_url()
        if uzak:
            durum = _uzak_yayin_aktif(uzak)
        else:
            from moduller.sosyal_havuz import durum_deposu as D

            durum = bool(str(D.BELLEK.get("aktif_dukkan") or "").strip())
    except Exception:
        durum = None
    _YAYIN["zaman"] = simdi
    _YAYIN["durum"] = durum
    return durum


def _yayin_gecisini_isle(durum):
    """Açık görülen yayın kesin kapalı görülünce (3 tur ~15 sn) açık kalan işçileri bir kez temizler."""
    if durum is True:
        _YAYIN["acik_goruldu"] = True
        _YAYIN["kapali_tur"] = 0
    elif durum is False:
        _YAYIN["kapali_tur"] += 1
        if _YAYIN["acik_goruldu"] and _YAYIN["kapali_tur"] >= 3:
            _YAYIN["acik_goruldu"] = False
            yayin_kapandi_temizle()


def yayin_kapandi_temizle():
    """Yayın kapanınca tüm platform ve çoklu hesap işçilerini (Chrome dahil) arka planda temiz kapatır.

    Hedef adresleri saklı kalır; yayın yeniden açılınca bağlanma eskisi gibi çalışır.
    Yayın bu arada yeniden açıldıysa (yarış) hiçbir şey yapmaz. Render'da işçi olmadığından atlanır.
    """
    if _gozetci_devre_disi_mi():
        return False

    def _is():
        try:
            if yayin_durumu(taze=True) is True:
                return
            with _karar():
                if yayin_durumu() is True:
                    return
                kayit = _hedefleri_oku()
                for kod, _ad in PLATFORMLAR:
                    kayit[kod]["istenen"] = False
                coklu = kayit.get("coklu") or {}
                for satir in coklu.values():
                    if isinstance(satir, dict):
                        satir["istenen"] = False
                _hedefleri_yaz(kayit)
            anahtarlar = list(coklu.keys())
            for kod, _ad in PLATFORMLAR:
                _istek_no(kod)
            for anahtar in anahtarlar:
                _istek_no(anahtar)
            for kod, _ad in PLATFORMLAR:
                try:
                    _durdur_bir(kod)
                except Exception as hata:
                    print("[SOSYAL ORKESTRATOR] %s kapatilamadi: %s" % (kod, hata), flush=True)
            for anahtar in anahtarlar:
                try:
                    with _karar():
                        _durdur_slot(anahtar, istenen_sil=True)
                except Exception as hata:
                    print("[SOSYAL ORKESTRATOR] slot kapatilamadi: %s" % hata, flush=True)
        except Exception as hata:
            print("[SOSYAL ORKESTRATOR] yayin kapandi temizligi: %s" % hata, flush=True)
            _db_hedef_oturumu_geri_al()

    threading.Thread(target=_is, name="orkestrator-yayin-kapandi", daemon=True).start()
    return True


def _gozetci_dongu():
    try:
        from gevent.monkey import get_original

        _uyut = get_original("time", "sleep")
    except Exception:
        _uyut = time.sleep
    while True:
        _uyut(5)
        try:
            _gozetci_turu()
        except Exception as hata:
            print("[SOSYAL ORKESTRATOR] gozetci: %s" % hata, flush=True)


def _gozetci_turu():
    simdi = time.time()
    yayin = yayin_durumu()
    _yayin_gecisini_isle(yayin)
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
                elif str(_durum_oku(kod).get("durum") or "") == "bagli":
                    with _KILIT:
                        _BEKLEME[kod] = ILK_BEKLEME
                continue
            with _KILIT:
                zaman = _YENIDEN.get(kod) or 0
            if zaman and simdi < zaman:
                continue
            if yayin is False:
                continue  # yayın kapalı: kopan işçiyi/Chrome'u yeniden açma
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
    try:
        _gozetci_coklu(simdi, yayin)
    except Exception as hata:
        print("[SOSYAL ORKESTRATOR] coklu gozetci: %s" % hata, flush=True)
    try:
        _havuz_aktiflerini_bagla()
    except Exception as hata:
        print("[SOSYAL ORKESTRATOR] havuz baglanamadi: %s" % hata, flush=True)


def _gozetci_coklu(simdi, yayin=None):
    kayit = _hedefleri_oku()
    for anahtar, satir in list((kayit.get("coklu") or {}).items()):
        try:
            if not satir.get("istenen"):
                continue
            platform = str(satir.get("platform") or "")
            hedef = str(satir.get("hedef") or "")
            if str(satir.get("mod") or "") == "kopru":
                continue
            if platform in _TARAYICI_PLATFORMLAR and _tarayici_mesgul(platform, haric=anahtar):
                with _karar():
                    if _pid_calisiyor(_isci_pid(anahtar)):
                        _durdur_slot(anahtar, istenen_sil=False)
                    kayit_son = _hedefleri_oku()
                    kayit_son.setdefault("coklu", {})[anahtar] = {"platform": platform, "hedef": hedef, "istenen": True, "mod": "kopru"}
                    _hedefleri_yaz(kayit_son)
                _durum_not(anahtar, KOPRU_HAZIR_METIN, KOPRU_HAZIR_METIN)
                continue
            if _chrome_yok_mu(_durum_oku(anahtar)) and not _pid_calisiyor(_isci_pid(anahtar)):
                _coklu_yaz(platform, hedef, "kopru")
                _durum_not(anahtar, KOPRU_HAZIR_METIN, KOPRU_HAZIR_METIN, kalici="chrome_yok")
                continue
            if _pid_calisiyor(_isci_pid(anahtar)):
                nabiz = float(_durum_oku(anahtar).get("nabiz") or 0)
                if nabiz and simdi - nabiz > 90:
                    with _karar():
                        guncel = (_hedefleri_oku().get("coklu") or {}).get(anahtar) or {}
                        if guncel.get("istenen"):
                            _durdur_slot(anahtar, istenen_sil=False)
                            _durum_not(anahtar, "baglaniyor", "Nabız kesildi, yeniden bağlanacak")
                            with _KILIT:
                                _YENIDEN[anahtar] = simdi + _BEKLEME.get(anahtar, ILK_BEKLEME)
                elif str(_durum_oku(anahtar).get("durum") or "") == "bagli":
                    with _KILIT:
                        _BEKLEME[anahtar] = ILK_BEKLEME
                continue
            with _KILIT:
                zaman = _YENIDEN.get(anahtar) or 0
            if zaman and simdi < zaman:
                continue
            if yayin is False:
                continue  # yayın kapalı: kopan hesap işçisini yeniden açma
            _durum_not(anahtar, "baglaniyor", "Kopan işçi yeniden bağlanıyor")
            kod_sonuc, _mesaj = _baslat_coklu(platform, hedef)
            with _KILIT:
                bekleme = min(TAVAN_BEKLEME, max(ILK_BEKLEME, _BEKLEME.get(anahtar, ILK_BEKLEME) * 2))
                if kod_sonuc == "hata":
                    _BEKLEME[anahtar] = bekleme
                    _YENIDEN[anahtar] = time.time() + bekleme
                else:
                    _YENIDEN[anahtar] = time.time() + _BEKLEME.get(anahtar, ILK_BEKLEME)
        except Exception as hata:
            _durum_not(anahtar, "hata", str(hata)[:180])
            print("[SOSYAL ORKESTRATOR] %s gozetci: %s" % (anahtar, hata), flush=True)


def _havuz_aktiflerini_bagla():
    if yayin_durumu() is False:
        return  # yayın kapalı: ne DB sorgusu ne yeni işçi/Chrome (yayın açılınca gözetçi bağlar)

    def _satirlari_oku():
        try:
            from moduller.cekirdek import app, db
            from moduller.sosyal_havuz import sosyal_kopru as kopru
        except Exception:
            return []
        with app.app_context():
            try:
                return list(kopru._satirlar())
            except Exception as hata:
                print("[SOSYAL ORKESTRATOR] kanallar okunamadi: %s" % hata, flush=True)
                return []
            finally:
                try:
                    db.session.remove()
                except Exception:
                    pass

    satirlar = _hubu_bekletmeden(_satirlari_oku, 3) or []
    kart_alindi = set()
    for satir in satirlar:
        if int(satir.get("aktif") or 0) != 1:
            continue
        platform = str(satir.get("platform") or "").strip().lower()
        hedef = str(satir.get("hesap_kodu") or "").strip()[:500]
        if platform not in _AD or not hedef:
            continue
        kayit = _hedefleri_oku()
        mevcut = str((kayit.get(platform) or {}).get("hedef") or "").strip()
        if mevcut == hedef:
            continue
        anahtar = _slot_anahtar(platform, hedef)
        coklu = (kayit.get("coklu") or {}).get(anahtar) or {}
        if coklu.get("istenen"):
            continue
        if not mevcut and platform not in kart_alindi:
            with _karar():
                guncel = _hedefleri_oku()
                if not str((guncel.get(platform) or {}).get("hedef") or "").strip():
                    guncel[platform]["hedef"] = hedef
                    guncel[platform]["istenen"] = True
                    _hedefleri_yaz(guncel)
            kart_alindi.add(platform)
            bos_slotu_doldur(platform, hedef)
            continue
        _coklu_slotu_doldur(platform, hedef)


def _gozetci_baslat():
    global _LIDER, _GOZETCI
    if _gozetci_devre_disi_mi():
        return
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
    try:
        from gevent.monkey import get_original

        Thread = get_original("threading", "Thread")
    except Exception:
        Thread = threading.Thread
    Thread(target=_gozetci_dongu, name="sosyal-orkestrator-gozetci", daemon=True).start()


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
    govde["mesaj"] = "Bağlanacak platform yok. Kartlara yayın adresi veya kullanıcı adı yazın." if not any(kayit[kod]["hedef"] for kod, _ad in PLATFORMLAR) else "Bağlantılar arka planda başlatıldı."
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

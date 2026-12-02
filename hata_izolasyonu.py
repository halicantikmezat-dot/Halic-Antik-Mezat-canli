"""Hata izolasyonu.

Sosyal bağlantı HTTP isteğinin dışında çalışır. Dış çağrı 5 saniyede kesilir.
Bir modülün hatası yalnız o modülün durumuna yazılır.
"""

import threading

DIS_SURE = 5


def dis_sure():
    return DIS_SURE


def arkaplanda(ad, fn, durum_yaz=None):
    """İşi Gunicorn yeşil hattının dışında başlatır. Çağıran istek beklemez."""

    def _sar():
        try:
            fn()
        except Exception as hata:
            metin = str(hata)[:180]
            print("[IZOLASYON] %s: %s" % (ad, metin), flush=True)
            if durum_yaz is not None:
                try:
                    durum_yaz(metin)
                except Exception:
                    pass

    try:
        from gevent.monkey import get_original

        Thread = get_original("threading", "Thread")
    except Exception:
        Thread = threading.Thread
    Thread(target=_sar, name="izolasyon-" + str(ad)[:48], daemon=True).start()

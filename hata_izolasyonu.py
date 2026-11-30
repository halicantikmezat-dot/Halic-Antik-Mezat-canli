"""Hata izolasyonu.

Sosyal bağlantı HTTP isteğinin dışında çalışır. Dış çağrı 5 saniyede kesilir.
Bir modülün hatası yalnız o modülün durumuna yazılır.
"""

import threading

DIS_SURE = 5


def dis_sure():
    return DIS_SURE


def arkaplanda(ad, fn, durum_yaz=None):
    """İşi yeşil hatta bırakır. Çağıran istek beklemez."""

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
        import gevent

        gevent.spawn(_sar)
        return
    except Exception:
        pass
    threading.Thread(target=_sar, name="izolasyon-" + str(ad)[:48], daemon=True).start()

"""Merkezi Redis bağlantı havuzu ve TLS (`rediss://`) event-loop koruması.

`gevent.monkey.patch_all(ssl=False)` etkin olduğunda `rediss://` bağlantıları
native SSL soketleri üzerinden senkron I/O yapar ve ana gevent event loop'unu
dondurabilir. Bu modül tek bir `ConnectionPool` yönetir ve TLS bağlantılarında
tüm Redis çağrılarını katı zaman aşımıyla `gevent` threadpool'una taşır.
"""

import os
import threading
import time

_KILIT = threading.Lock()
_HAVUZ = None
_ISTEMCI = None
_PROXY = None
_URL = ""
_TLS_MI = False
_SON_HATA_TS = 0.0
_HATA_BEKLEME_SN = 30.0
_VARSAYILAN_ZAMAN_ASIMI = 2.0


def _havuzda_calistir(islem, zaman_asimi=_VARSAYILAN_ZAMAN_ASIMI):
    """TLS (`rediss://`) çağrılarını ana gevent döngüsünü bloklamadan çalıştırır."""
    sure = max(0.5, min(float(zaman_asimi or _VARSAYILAN_ZAMAN_ASIMI), 5.0))
    try:
        import gevent

        return gevent.get_hub().threadpool.spawn(islem).get(timeout=sure)
    except ImportError:
        return islem()
    except Exception as hata:
        try:
            import gevent

            if isinstance(hata, gevent.Timeout):
                raise TimeoutError("Redis TLS havuzu zaman asimi") from hata
        except ImportError:
            pass
        raise


def redis_calistir(islem, zaman_asimi=_VARSAYILAN_ZAMAN_ASIMI, tls_zorla=False):
    """Verilen Redis işlemini TLS aktifse threadpool içinde, değilse doğrudan çalıştırır."""
    if _TLS_MI or tls_zorla:
        return _havuzda_calistir(islem, zaman_asimi=zaman_asimi)
    return islem()


def tls_aktif_mi():
    return bool(_TLS_MI)


class _GuvenliRedisProxy:
    """`redis.Redis` istemcisini sarar; TLS (`rediss://`) varsa her çağrıyı izole eder."""

    def __init__(self, istemci, tls_mi=False):
        self._istemci = istemci
        self._tls_mi = bool(tls_mi)

    def _cagir(self, ad, *args, **kwargs):
        zaman_asimi = kwargs.pop("_pool_timeout", _VARSAYILAN_ZAMAN_ASIMI)
        metod = getattr(self._istemci, ad)
        if self._tls_mi:
            return _havuzda_calistir(lambda: metod(*args, **kwargs), zaman_asimi=zaman_asimi)
        return metod(*args, **kwargs)

    def ping(self):
        return self._cagir("ping", _pool_timeout=2.0)

    def get(self, name):
        return self._cagir("get", name)

    def set(self, name, value, *args, **kwargs):
        return self._cagir("set", name, value, *args, **kwargs)

    def delete(self, *names):
        return self._cagir("delete", *names)

    def hgetall(self, name):
        return self._cagir("hgetall", name)

    def hset(self, name, key=None, value=None, mapping=None, items=None):
        return self._cagir("hset", name, key=key, value=value, mapping=mapping, items=items)

    def hdel(self, name, *keys):
        return self._cagir("hdel", name, *keys)

    def __getattr__(self, ad):
        hedef = getattr(self._istemci, ad)
        if not callable(hedef) or not self._tls_mi:
            return hedef

        def _sar(*args, **kwargs):
            return _havuzda_calistir(lambda: hedef(*args, **kwargs))

        return _sar


def redis_istemci_al(zorla=False):
    """Ortak `ConnectionPool` kullanan merkezi Redis proxy istemcisini döndürür."""
    global _HAVUZ, _ISTEMCI, _PROXY, _URL, _TLS_MI, _SON_HATA_TS

    adres = (os.environ.get("REDIS_URL") or "").strip()
    if not adres:
        return None

    simdi = time.monotonic()
    with _KILIT:
        if not zorla and _PROXY is not None and _URL == adres:
            return _PROXY
        if not zorla and _SON_HATA_TS and (simdi - _SON_HATA_TS) < _HATA_BEKLEME_SN:
            return None

        tls_mi = adres.lower().startswith("rediss://")
        try:
            import redis

            havuz = redis.ConnectionPool.from_url(
                adres,
                max_connections=10,
                decode_responses=True,
                socket_timeout=1.5,
                socket_connect_timeout=1.5,
                retry_on_timeout=False,
                health_check_interval=30,
            )
            istemci = redis.Redis(connection_pool=havuz)
            proxy = _GuvenliRedisProxy(istemci, tls_mi=tls_mi)
            proxy.ping()
            _HAVUZ = havuz
            _ISTEMCI = istemci
            _PROXY = proxy
            _URL = adres
            _TLS_MI = tls_mi
            _SON_HATA_TS = 0.0
            print(
                f"[REDIS HAVUZ] Merkezi havuz baglandi (tls={'evet' if tls_mi else 'hayir'})",
                flush=True,
            )
            return _PROXY
        except Exception as hata:
            _HAVUZ = None
            _ISTEMCI = None
            _PROXY = None
            _URL = ""
            _TLS_MI = False
            _SON_HATA_TS = time.monotonic()
            print(f"[REDIS HAVUZ] Baglanti atlandi: {hata}", flush=True)
            return None

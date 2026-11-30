import os

# Dinleme soketi, uygulama modulu yuklenmeden acilir.
# Render start komutunda --preload verilmemelidir.
preload_app = False
bind = "0.0.0.0:" + (os.environ.get("PORT", "10000") or "10000")


def _tam_sayi(ad, varsayilan):
    try:
        return int(os.environ.get(ad, varsayilan))
    except (TypeError, ValueError):
        return int(varsayilan)


# Sahne sozlugu ve Socket.IO odalari yalniz bu surecte yasar.
# WEB_CONCURRENCY sureci cogaltip yonetici ile izleyiciyi ayri belleklere dusurmesin.
workers = 1
worker_class = "geventwebsocket.gunicorn.workers.GeventWebSocketWorker"
worker_connections = _tam_sayi("GUNICORN_WORKER_CONNECTIONS", 1000)
# 0: canlı sayaç sırasında işçi kendini yeniden başlatmaz.
max_requests = 0
max_requests_jitter = 250
timeout = 120
graceful_timeout = 30
keepalive = 5


def _gevent_ssl_kapali():
    """GeventWebSocketWorker.patch() da patch_all() cagirir. ssl her zaman kapali."""
    from gevent import monkey

    gercek = getattr(monkey.patch_all, "_halic_gercek", monkey.patch_all)

    def _ssl_kapali(*args, **kwargs):
        if len(args) >= 7:
            args = list(args)
            args[6] = False
            args = tuple(args)
        else:
            kwargs["ssl"] = False
        return gercek(*args, **kwargs)

    _ssl_kapali._halic_gercek = gercek
    monkey.patch_all = _ssl_kapali
    return _ssl_kapali


_gevent_ssl_kapali()


def post_fork(server, worker):
    """Sema ve indeks DDL'i burada calismaz.

    Uygulama yuklenmeden gevent yamasi vurulur. eventlet secilmez;
    thread ve contextvars acik kalir ki arka plan yesil ipligi
    SQLAlchemy app_context kaydini uyku sirasinda dusurmesin.
    ssl kapali: SSLContext.minimum_version sonsuz donguye girer.
    """
    import requests  # noqa: F401
    import ssl  # noqa: F401
    import urllib3  # noqa: F401

    _gevent_ssl_kapali()(thread=True, contextvars=True, ssl=False)
    os.environ["GUNICORN_WORKER_PID"] = str(worker.pid)
    worker.log.info("worker %s gevent baglami hazir ssl=0", worker.pid)

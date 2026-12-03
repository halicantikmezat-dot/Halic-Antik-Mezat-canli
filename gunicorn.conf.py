import os

from gevent import monkey

# Dinleme soketi, uygulama modulu yuklenmeden acilir.
# Render start komutunda --preload verilmemelidir.
preload_app = False
bind = f"0.0.0.0:{os.environ.get('PORT', '10000')}"

# Sahne sozlugu ve Socket.IO odalari yalniz bu surecte yasar.
# WEB_CONCURRENCY sureci cogaltip yonetici ile izleyiciyi ayri belleklere dusurmesin.
workers = 1
worker_class = "geventwebsocket.gunicorn.workers.GeventWebSocketWorker"
worker_connections = 1000
# 0: canlı sayaç sırasında işçi kendini yeniden başlatmaz.
max_requests = 0
max_requests_jitter = 250
# Canlı yayın ve veritabanı yoklaması işçiyi 120 sn'de düşürmesin.
timeout = 300
graceful_timeout = 30
keepalive = 5


def _tek_gevent_yamasi(*_args, **_kwargs):
    """GeventWebSocketWorker.patch() bunu bir kez çağırır. Sonraki çağrılar boş döner.

    ssl kapalı kalır: SSLContext.minimum_version sonsuz döngüye girer.
    İkinci yama wsgi.websocket anahtarını boş bırakır.
    """
    if getattr(monkey, "_halic_yama_yapildi", False):
        return None
    sonuc = _tek_gevent_yamasi._gercek(thread=True, contextvars=True, ssl=False)
    monkey._halic_yama_yapildi = True
    return sonuc


if not getattr(monkey.patch_all, "_halic_tek", False):
    _tek_gevent_yamasi._gercek = monkey.patch_all
    _tek_gevent_yamasi._halic_tek = True
    monkey.patch_all = _tek_gevent_yamasi


def post_fork(server, worker):
    """Yamayı tekrarlama. ssl, urllib3 ve requests gerçek halleriyle yüklensin.

    psycogreen, uygulama modülünden önce uygulanır. pool_pre_ping SELECT 1
    yeşil hatta kalır; yabancı iplik havuz kilidini beklemez.
    """
    import requests  # noqa: F401
    import ssl  # noqa: F401
    import urllib3  # noqa: F401

    try:
        from psycogreen.gevent import patch_psycopg

        patch_psycopg()
        worker.log.info("psycogreen: pool_pre_ping gevent ile uyumlu")
    except Exception as hata:
        worker.log.warning("psycogreen atlandi: %s", hata)

    os.environ["GUNICORN_WORKER_PID"] = str(worker.pid)
    worker.log.info("worker %s gevent yamasi tek sefer ssl=0 timeout=300", worker.pid)


def post_worker_init(worker):
    """İçe aktarma sırasında açılmış bağlantıları bırak.

    pool_pre_ping, fork öncesi veya yama öncesi soketi yoklamasın.
    """
    try:
        from app import app, db

        with app.app_context():
            db.session.remove()
            db.engine.dispose()
        worker.log.info("veritabani havuzu worker icinde sifirlandi pool_pre_ping=1")
    except Exception as hata:
        worker.log.warning("havuz sifirlama atlandi: %s", hata)

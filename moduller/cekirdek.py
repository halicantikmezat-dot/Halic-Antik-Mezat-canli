"""Ortak uygulama çekirdeği (Flask, SQLAlchemy, SocketIO, güvenlik ve oda durumu).

Döngüsel importları (from app import ...) önlemek için tüm alt modüller
bu çekirdek modülü kullanır. Mevcut DB şeması, admin şifresi (1453) ve
Socket.IO olay adları değiştirilmez.
"""

import base64
import collections
import functools
import gzip
import hashlib
import hmac
import logging
import os
import re
import secrets
import sys
import threading
import time
import uuid
from datetime import datetime, timezone

import pyotp
import requests
try:
    import gevent as _gevent
except Exception:
    _gevent = None
from flask import (
    Flask,
    Response,
    jsonify,
    redirect,
    request,
    session,
    url_for,
)


def gevent_nefes_al():
    """Tek worker event loop'un uzun döngü ve sıkıştırmalarda kilitlenmesini önler."""
    if _gevent is not None:
        try:
            _gevent.sleep(0)
        except Exception:
            pass


def gevent_dongu_nefes(indeks, adim=50):
    """Uzun döngülerde her `adim` öğede bir event loop'a nefes aldırır."""
    if indeks and adim > 0 and indeks % adim == 0:
        gevent_nefes_al()
from flask_socketio import SocketIO
from flask_sqlalchemy import SQLAlchemy
from gevent.lock import BoundedSemaphore
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

from config import Config

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
basedir = KOK
if KOK not in sys.path:
    sys.path.insert(0, KOK)

UPLOADS_DIR = os.path.join(KOK, "static", "uploads")
os.makedirs(UPLOADS_DIR, exist_ok=True)
SESLER_DIR = os.path.join(KOK, "static", "sesler")
os.makedirs(SESLER_DIR, exist_ok=True)

logging.getLogger("werkzeug").setLevel(logging.ERROR)

app = Flask(
    "app",
    root_path=KOK,
    template_folder=os.path.join(KOK, "templates"),
    static_folder=os.path.join(KOK, "static"),
)


@app.before_request
def static_py_indirilmesin():
    """Deneme betikleri static altından HTTP ile inmesin."""
    yol = (request.path or "").split("?", 1)[0].lower()
    if yol.startswith("/static/") and yol.endswith(".py"):
        return Response("Not Found", status=404, mimetype="text/plain")


_KANONIK_HOSTLAR = frozenset({"hamidocanli.com", "www.hamidocanli.com"})


def _istek_hostu():
    """Porttan arındırılmış host. IPv6 köşeli parantezi düşer."""
    ham = (request.host or "").strip().lower()
    if ham.startswith("["):
        return ham.split("]", 1)[0].lstrip("[")
    return ham.split(":", 1)[0]


@app.before_request
def kanonik_alan_yonlendir():
    """hamidocanli.com ve www dışındaki hostu, yol ve sorgu ile kalıcı yönlendir."""
    host = _istek_hostu()
    if host in _KANONIK_HOSTLAR:
        return None
    if host in ("localhost", "127.0.0.1", "::1") or host.endswith(".onrender.com"):
        return None
    yol = request.full_path or "/"
    if yol.endswith("?") and not request.query_string:
        yol = yol[:-1]
    return redirect("https://hamidocanli.com" + yol, code=301)


_ONBELLEK_SILME_HARIC = frozenset({
    "/api/chat/mesaj-gonder",
    "/api/tiktok-web-chat",
    "/api/canli-yayin/webhook-yorum",
    "/api/canli-yayin/push-abone",
    "/api/canli_havuz/coklu_yorum",
    "/api/fanus/tepki",
    "/api/fanus/davet",
    "/api/fanus/davet-kodu",
    "/api/fanus/kazan",
    "/api/diger/izleyici-ayril",
    "/api/diger/izleyici-nabiz",
    "/api/tts",
})

_ONBELLEK_SILEN_MUTASYON_YOLLARI = frozenset({
    "/pey-ver",
    "/api/hemen-al-tetikle",
    "/sahneye-al",
    "/mezat-baslat",
    "/satis-bitir",
    "/son-peyi-iptal-et",
    "/tek-urun-iptal-et",
    "/urun-ekle",
    "/urun-guncelle",
    "/urun-sil",
    "/api/otomatik-urun-ekle",
    "/toplu-urun-yukle",
    "/cop-kutusundan-geri-yukle",
    "/cop-kutusundan-kalici-sil",
    "/cop-kutusunu-kalici-bosalt",
    "/api/admin/otonom-mezat-kontrol",
    "/api/admin/yeni-urun-cikar",
    "/api/admin/muzik-link-guncelle",
    "/api/manuel-kar",
    "/api/xml-dagitimi-onayla",
    "/api/xml-urunleri-temizle",
    "/api/dukkan-katalog-temizle",
    "/api/diger/havuzdan-sahneye-al",
    "/api/diger/sahne-kuyrugu/sahneye-al",
    "/api/diger/urun-tanit",
    "/api/diger/kameradan-tara",
    "/admin/kurumsal-bilgiler",
    "/admin/icerik-madde-kaydet",
    "/admin/icerik-madde-sil",
    "/admin/icerik-madde-sirala",
    "/api/canli-yayin/reji-platform",
    "/api/studyo/transfer",
    "/on-teklif-ver",
    "/on-teklif-guncelle",
    "/on-teklif-sil",
})

_ONBELLEK_SILEN_MUTASYON_ONEKLERI = (
    "/api/tedarikci/admin/urun/",
    "/api/katalog-havuzu/",
)

_CANLI_YAYIN_MUTASYON_ISLEMLERI = frozenset({
    "baslat",
    "ac",
    "start",
    "durdur",
    "kapat",
    "stop",
    "ayar",
    "ayar_kaydet",
    "kaydet",
})

_STATIC_V = (os.environ.get("RENDER_GIT_COMMIT") or "").strip()[:8] or str(int(time.time()))


@app.context_processor
def _statik_surum_enjekte():
    return {"static_v": _STATIC_V}


def _onbellek_temizlenmeli_mi(yol):
    yol = str(yol or "").split("?", 1)[0].rstrip("/") or "/"
    if yol in _ONBELLEK_SILME_HARIC:
        return False
    if yol == "/api/canli-yayin/kontrol":
        veri = request.get_json(silent=True) or {}
        islem = str(veri.get("islem") or "").strip().lower()
        return islem in _CANLI_YAYIN_MUTASYON_ISLEMLERI
    if yol in _ONBELLEK_SILEN_MUTASYON_YOLLARI:
        return True
    for onek in _ONBELLEK_SILEN_MUTASYON_ONEKLERI:
        if yol.startswith(onek):
            return True
    return False


@app.after_request
def ek_guvenlik_ve_cors_ekle(response):
    response.headers["ngrok-skip-browser-warning"] = "true"
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Headers"] = "*"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS, PUT, DELETE"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    yol = request.path or ""
    if yol.startswith("/static/"):
        response.headers["Cache-Control"] = "public, max-age=86400"
    if yol.startswith("/socket.io"):
        return response
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and 200 <= response.status_code < 400:
        if _onbellek_temizlenmeli_mi(yol):
            anasayfa_onbellek_sil()
    _yaniti_gzip_sikistir(response)
    return response


_GZIP_MIMELER = frozenset({
    "text/html",
    "application/json",
    "text/css",
    "application/javascript",
    "text/javascript",
    "image/svg+xml",
})


def _yaniti_gzip_sikistir(response):
    """1 KB üstü HTML, JSON, CSS, JS ve SVG. Medya/akan yanıt olduğu gibi kalır."""
    if response.headers.get("Content-Encoding"):
        return response
    if response.status_code < 200 or response.status_code >= 300:
        return response
    mime = (response.mimetype or "").split(";", 1)[0].strip().lower()
    if mime not in _GZIP_MIMELER:
        return response
    if "gzip" not in (request.headers.get("Accept-Encoding") or "").lower():
        return response
    if getattr(response, "direct_passthrough", False):
        if mime in ("text/css", "application/javascript", "text/javascript", "image/svg+xml"):
            response.direct_passthrough = False
        else:
            return response
    try:
        ham = response.get_data()
    except Exception:
        return response
    if not ham or len(ham) < 1024:
        return response
    gevent_nefes_al()
    sikismis = gzip.compress(ham, compresslevel=6)
    gevent_nefes_al()
    response.set_data(sikismis)
    response.headers["Content-Encoding"] = "gzip"
    response.headers["Content-Length"] = str(len(sikismis))
    vary = response.headers.get("Vary", "")
    if "accept-encoding" not in vary.lower():
        response.headers["Vary"] = (vary + ", Accept-Encoding").strip(", ")
    return response


# ==========================================
# DÜKKAN KODLARI VE KURALLARI
# ==========================================
DUKKANLAR = {
    "gumus": {"ad": "Gümüş", "sure": 60, "min_artis": 50.0},
    "antika": {"ad": "Antika", "sure": 60, "min_artis": 100.0},
    "toptan": {"ad": "Toptan", "sure": 45, "min_artis": 100.0},
    "kozmetik": {"ad": "Kozmetik", "sure": 30, "min_artis": 20.0},
    "bijuteri": {"ad": "Bijuteri", "sure": 30, "min_artis": 20.0},
    "hirdavat": {"ad": "Hırdavat & Yapı", "sure": 45, "min_artis": 50.0},
    "tasarim": {"ad": "Tasarım", "sure": 60, "min_artis": 100.0},
    "modelaraba": {"ad": "Klasik Arabalar", "sure": 45, "min_artis": 50.0},
    "karma": {"ad": "Oyuncaklar", "sure": 45, "min_artis": 50.0},
    "diger": {"ad": "Diğer - Her Şey", "sure": 30, "min_artis": 25.0},
    "porselen": {"ad": "Porselen / Seramik", "sure": 60, "min_artis": 50.0},
    "bakir": {"ad": "Bakır / Pirinç / Madenler", "sure": 60, "min_artis": 50.0},
    "elektronik": {"ad": "Elektronik", "sure": 45, "min_artis": 50.0},
    "plak": {"ad": "Plak / Kaset", "sure": 45, "min_artis": 50.0},
    "retro": {"ad": "Hediyelik & Retro", "sure": 45, "min_artis": 50.0},
    "evyasam": {"ad": "Ev & Yaşam", "sure": 60, "min_artis": 100.0},
    "tekstil": {"ad": "Tekstil", "sure": 45, "min_artis": 50.0},
}


# ==========================================
# VERİTABANI VE UYGULAMA YAPILANDIRMASI
# ==========================================
database_url = os.environ.get("DATABASE_URL")
if database_url and database_url.strip():
    database_url = database_url.strip()
    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql://", 1)
    db_url = database_url
else:
    os.makedirs(os.path.join(basedir, "instance"), exist_ok=True)
    sqlite_yol = os.path.join(basedir, "instance", "halic_mezat.db").replace("\\", "/")
    db_url = "sqlite:///" + sqlite_yol

IS_SQLITE = db_url.startswith("sqlite")
print(
    "[BOOT] veritabani hedefi " + ("sqlite" if IS_SQLITE else "postgresql"),
    flush=True,
)
if not (os.environ.get("DATABASE_URL") or "").strip():
    print(
        "[KALICILIK] DATABASE_URL yok. Uygulama SQLite dosyasina dusuyor. "
        "Render yeniden basladiginda veya deploy aldiginda bu dosya silinirse "
        "sosyal_yayin_havuzu ve sosyal_orkestrator_hedefler kaybolur. "
        "PostgreSQL DATABASE_URL veya kalici disk baglayin.",
        flush=True,
    )

_ADMIN_PAROLA_ORTAMDA = bool((os.environ.get("ADMIN_PASSWORD") or "").strip())
_ADMIN_OZET_ORTAMDA = bool((os.environ.get("ADMIN_PASSWORD_HASH") or "").strip())
if _ADMIN_OZET_ORTAMDA:
    ADMIN_PASSWORD_HASH = os.environ["ADMIN_PASSWORD_HASH"]
elif _ADMIN_PAROLA_ORTAMDA:
    ADMIN_PASSWORD_HASH = generate_password_hash(os.environ["ADMIN_PASSWORD"].strip())
else:
    ADMIN_PASSWORD_HASH = generate_password_hash("1453")
ADMIN_2FA_SECRET = os.environ.get("ADMIN_2FA_SECRET") or ""


def admin_sifre_hash_oku():
    return ADMIN_PASSWORD_HASH


def admin_sifre_hash_yaz(yeni_hash):
    global ADMIN_PASSWORD_HASH
    ADMIN_PASSWORD_HASH = yeni_hash


app.config["SECRET_KEY"] = (os.environ.get("SECRET_KEY") or "").strip() or secrets.token_hex(32)
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SQLALCHEMY_DATABASE_URI"] = db_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
_motor_secenekleri = dict(Config.SQLALCHEMY_ENGINE_OPTIONS or {})
_motor_secenekleri["pool_size"] = 6
_motor_secenekleri["max_overflow"] = 6
_motor_secenekleri["pool_recycle"] = 120
_motor_secenekleri["pool_pre_ping"] = True
_motor_secenekleri["pool_timeout"] = 5
_baglanti_arg = dict(_motor_secenekleri.get("connect_args") or {})
if IS_SQLITE:
    _baglanti_arg["timeout"] = 5
else:
    _baglanti_arg["connect_timeout"] = 5
    _baglanti_arg["keepalives"] = 1
    _baglanti_arg["keepalives_idle"] = 15
    _baglanti_arg["keepalives_interval"] = 5
    _baglanti_arg["keepalives_count"] = 3
    _baglanti_arg["options"] = "-c lock_timeout=3000 -c statement_timeout=8000"
_motor_secenekleri["connect_args"] = _baglanti_arg
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = _motor_secenekleri
_havuz = app.config["SQLALCHEMY_ENGINE_OPTIONS"]
print(
    "[BOOT] veritabani havuzu size="
    + str(_havuz.get("pool_size"))
    + " overflow="
    + str(_havuz.get("max_overflow"))
    + " recycle="
    + str(_havuz.get("pool_recycle"))
    + " pool_timeout="
    + str(_havuz.get("pool_timeout")),
    flush=True,
)

app.config["MAX_CONTENT_LENGTH"] = 250 * 1024 * 1024

if os.path.exists("/var/data"):
    UPLOAD_FOLDER = "/var/data/uploads"
else:
    UPLOAD_FOLDER = os.path.join(KOK, "static", "uploads")

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

print("[BOOT] sqlalchemy kuruluyor", flush=True)
db = SQLAlchemy()
db.init_app(app)


def _sqlite_baglanti_kilidini_ayarlar(dbapi_connection, _connection_record):
    """Yerel dosyada kilit beklemesi 5 sn ile sınırlandırılır; WAL okuma ile yazmayı ayırır."""
    imlec = dbapi_connection.cursor()
    try:
        imlec.execute("PRAGMA journal_mode=WAL")
        imlec.execute("PRAGMA synchronous=NORMAL")
        imlec.execute("PRAGMA busy_timeout=5000")
    finally:
        imlec.close()


if IS_SQLITE:
    from sqlalchemy import event

    with app.app_context():
        event.listen(db.engine, "connect", _sqlite_baglanti_kilidini_ayarlar)
    print("[BOOT] sqlite WAL ve 5sn kilit beklemesi acik", flush=True)

try:
    import diger_canli_sahne as _kumbara_deposu

    _kumbara_deposu.bagla(db)
except Exception as hata:
    print(f"[BOOT] kumbara deposu baglanamadi: {hata}", flush=True)

print("[BOOT] socketio kuruluyor", flush=True)
socketio = SocketIO(
    app,
    cors_allowed_origins="*",
    async_mode="gevent",
    manage_session=False,
    ping_timeout=60,
    ping_interval=25,
    max_http_buffer_size=8000000,
)
print(f"[BOOT] socketio hazir async={socketio.async_mode}", flush=True)
# Socket.IO sarmalından sonra tek vekil. x_for=1 gerçek müşteri IP'sini okur.
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)


def _ortam_uyarilarini_yaz():
    """Eksik anahtar mezati durdurmaz; yalniz ilgili entegrasyon yedegine duser."""
    kontroller = (
        ("ELEVENLABS_API_KEY", "ELEVENLABS_API_KEY"),
        ("OPENAI_API_KEY", "OPENAI_API_KEY"),
        ("REDIS_URL", "REDIS_URL"),
        ("DATABASE_URL", "DATABASE_URL"),
        ("BIZIMHESAP_TOKEN", "BIZIMHESAP_TOKEN"),
        ("CLOUDINARY_CLOUD_NAME", "CLOUDINARY_CLOUD_NAME"),
        ("CLOUDINARY_API_KEY", "CLOUDINARY_API_KEY"),
        ("CLOUDINARY_API_SECRET", "CLOUDINARY_API_SECRET"),
        ("GELIVER_API_TOKEN", "GELIVER_API_TOKEN"),
        ("GELIVER_SENDER_ADDRESS_ID", "GELIVER_SENDER_ADDRESS_ID"),
        ("SMTP_HOST", "SMTP_HOST"),
        ("SMTP_USER", "SMTP_USER"),
        ("SMTP_PASSWORD", "SMTP_PASSWORD"),
    )
    eksikler = [etiket for ad, etiket in kontroller if not (os.environ.get(ad) or "").strip()]
    if not eksikler:
        print("[ORTAM] Kritik anahtarlar tanimli.", flush=True)
        return
    print(
        "[ORTAM] Eksik anahtar, ilgili ozellik yedekte kalir, mezat surer: "
        + ", ".join(eksikler),
        flush=True,
    )


_ortam_uyarilarini_yaz()

try:
    totp = pyotp.TOTP(ADMIN_2FA_SECRET) if ADMIN_2FA_SECRET else None
except Exception:
    totp = None
BOT_API_ENABLED = (os.environ.get("BOT_API_ENABLED") or "").strip().lower() in ("1", "true", "yes", "on")
BOT_API_URL = (os.environ.get("BOT_API_URL") or "http://127.0.0.1:5005").strip()


# ==========================================
# ORTAK ODA DURUMU VE İZLEYİCİ TAKİBİ
# ==========================================
odalar = {}
oda_kilitleri = {}
for _kod in DUKKANLAR.keys():
    odalar[_kod] = {
        "aktif_urun_id": None,
        "sayac_kalan": 0,
        "sayac_aktif": False,
        "sayac_gorev_id": 0,
        "otonom_aktif": False,
        "izleyici_sayisi": 0,
        "son_teklif_veren_id": None,
        "gizli_pazarlik_aktif": False,
        "gizli_taban_fiyat": None,
        "mevat_asama": "",
        "acilis_tabani": 0,
        "karar_pey_geldi": False,
        "lot_kapanis": "",
        "satis_tebrik_bekleniyor": False,
        "durum": {
            "durum": "Bekliyor",
            "sure_bitis": 0,
            "pey": 0,
            "kazanan": "Yok",
            "kazanan_id": None,
        },
    }
    oda_kilitleri[_kod] = BoundedSemaphore(1)

try:
    import dukkan_kalici_durum

    with app.app_context():
        try:
            dukkan_kalici_durum.bagla(db)
            _otonom_harita = dukkan_kalici_durum.acilista_toplu_yukle(list(DUKKANLAR.keys()))
            for _kod in DUKKANLAR:
                odalar[_kod]["otonom_aktif"] = bool(_otonom_harita.get(_kod, False))
        finally:
            db.session.remove()
    print("[BOOT] dukkan durumlari veritabanindan yuklendi", flush=True)
except Exception as _dukkan_durum_hata:
    dukkan_kalici_durum = None
    print(f"[BOOT] dukkan durum deposu atlandi: {_dukkan_durum_hata}", flush=True)

kullanici_soketleri = {}
aktif_izleyiciler = set()
izleyici_adlari = {}
_izleyici_kilit = threading.Lock()
_sid_kimlikler = {}
_kimlik_sid = {}
_sid_zaman = {}


def bota_haber_ver(endpoint, payload):
    if not BOT_API_ENABLED:
        return

    def _gonder():
        try:
            requests.post(f"{BOT_API_URL}/{endpoint}", json=payload, timeout=1.0)
        except Exception:
            pass

    socketio.start_background_task(_gonder)


def suan_utc():
    return datetime.now(timezone.utc)


@app.teardown_appcontext
def shutdown_session(exception=None):
    db.session.remove()


def _oturumu_birak():
    """Sorgu bittiyse bağlantıyı havuza geri ver. Ses beklemesi açık oturum tutmasın."""
    try:
        db.session.remove()
    except Exception:
        pass


# ==========================================
# GÜVENLİK VE YARDIMCI FONKSİYONLAR
# ==========================================
_ENTEGRASYON_YOLLARI = {
    "/api/bizimhesap/siparisler.xml",
    "/wp-json/wc/v3/orders",
    "/admin/bizimhesap-aktarim-excel",
}


def _sabit_esit(gelen, beklenen):
    a = str(gelen or "")
    b = str(beklenen or "")
    if not a or not b or len(a) != len(b):
        return False
    return hmac.compare_digest(a, b)


def _entegrasyon_tokeni_gecerli():
    """BizimHesap ve WooCommerce çekimleri yönetici oturumu yokken token ile girebilir."""
    if request.path not in _ENTEGRASYON_YOLLARI:
        return False
    beklenenler = []
    for ad in ("BIZIMHESAP_TOKEN", "ENTEGRASYON_TOKEN"):
        deger = (os.environ.get(ad) or "").strip()
        if deger:
            beklenenler.append(deger)
    if not beklenenler:
        return False
    gelenler = []
    for baslik in ("X-BizimHesap-Token", "X-Entegrasyon-Token", "token"):
        deger = (request.headers.get(baslik) or "").strip()
        if deger:
            gelenler.append(deger)
    yetki = (request.headers.get("Authorization") or "").strip()
    if yetki.lower().startswith("bearer "):
        gelenler.append(yetki[7:].strip())
    elif yetki.lower().startswith("basic "):
        try:
            cozulen = base64.b64decode(yetki.split(" ", 1)[1]).decode("utf-8", "ignore")
            kullanici, _, sifre = cozulen.partition(":")
            if kullanici:
                gelenler.append(kullanici)
            if sifre:
                gelenler.append(sifre)
        except Exception:
            pass
    for parametre in ("token", "consumer_key", "consumer_secret"):
        deger = (request.args.get(parametre) or "").strip()
        if deger:
            gelenler.append(deger)
    for gelen in gelenler:
        for beklenen in beklenenler:
            if _sabit_esit(gelen, beklenen):
                return True
    return False


_rate_kovalar = {}


def _rate_limit_kontrol(anahtar, limit, pencere_sn, kaydet=True):
    """Pencere doluysa False. kaydet True ise izin verilen isteği de sayar."""
    simdi = time.time()
    kova = _rate_kovalar.get(anahtar)
    if kova is None:
        kova = collections.deque()
        _rate_kovalar[anahtar] = kova
    sinir = simdi - float(pencere_sn)
    while kova and kova[0] <= sinir:
        kova.popleft()
    if len(kova) >= int(limit):
        return False
    if kaydet:
        kova.append(simdi)
    elif not kova:
        _rate_kovalar.pop(anahtar, None)
    return True


def _rate_limit_sifirla(anahtar):
    _rate_kovalar.pop(anahtar, None)


def _iki_asama_acik():
    """2FA yalnız dolu sır ve çalışan TOTP ile kapı olur. Boş sır giriş ekranında kilitlemez."""
    sir = (os.environ.get("ADMIN_2FA_SECRET") or "").strip()
    return bool(sir) and totp is not None


def _yerel_adres_mi(adres):
    deger = str(adres or "").strip().lower()
    if deger.startswith("::ffff:"):
        deger = deger[7:]
    return deger in ("127.0.0.1", "::1", "localhost")


def _dis_agda_varsayilan_sifre_kapali():
    """1453 yalniz yerel agda kalir. Dis ag ADMIN_PASSWORD veya ozet ister."""
    if _ADMIN_PAROLA_ORTAMDA or _ADMIN_OZET_ORTAMDA:
        return False
    return not _yerel_adres_mi(request.remote_addr)


def _dis_ag_sifre_reddi():
    if not _dis_agda_varsayilan_sifre_kapali():
        return None
    if (
        request.is_json
        or request.path.startswith("/api/")
        or request.method == "POST"
    ):
        return (
            jsonify({
                "success": False,
                "mesaj": "Dış ağdan yönetici işlemi için ADMIN_PASSWORD tanımlanmalıdır.",
            }),
            403,
        )
    return redirect(url_for("admin_login_ekrani"))


def admin_required(f):
    @functools.wraps(f)
    def decorated_function(*args, **kwargs):
        if _entegrasyon_tokeni_gecerli():
            return f(*args, **kwargs)
        if session.get("is_admin") is True and session.get("admin_2fa_ok") is True:
            return f(*args, **kwargs)
        red = _dis_ag_sifre_reddi()
        if red is not None:
            return red

        req_auth_header = request.headers.get("X-Admin-Password")
        req_json_pass = (
            request.json.get("sifre")
            if request.is_json and request.json
            else None
        )
        incoming_pass = req_auth_header or req_json_pass
        guncel_hash = admin_sifre_hash_oku()

        if incoming_pass and check_password_hash(guncel_hash, str(incoming_pass)):
            if _iki_asama_acik() and session.get("admin_2fa_ok") is not True:
                session["admin_sifre_ok"] = True
                return (
                    jsonify({
                        "success": False,
                        "mesaj": "İki aşamalı doğrulama gerekli. 2FA tamamlanmadan işlem yapılamaz.",
                    }),
                    403,
                )
            return f(*args, **kwargs)

        if (
            request.is_json
            or request.path.startswith("/api/")
            or request.method == "POST"
        ):
            return (
                jsonify({
                    "success": False,
                    "mesaj": "Yetkisiz erişim! Yönetici girişi yapınız.",
                }),
                403,
            )

        req_pass = request.args.get("sifre")
        if req_pass and check_password_hash(guncel_hash, req_pass):
            if _iki_asama_acik():
                session["admin_sifre_ok"] = True
                return redirect(url_for("admin_2fa_ekrani"))
            session["is_admin"] = True
            session["admin_2fa_ok"] = True
            session.pop("admin_sifre_ok", None)
            return f(*args, **kwargs)

        return redirect(url_for("admin_login_ekrani"))

    return decorated_function


def get_client_ip():
    if request.headers.getlist("X-Forwarded-For"):
        return request.headers.getlist("X-Forwarded-For")[0].split(",")[0].strip()
    return request.remote_addr or "127.0.0.1"


def get_device_fingerprint():
    ip = get_client_ip()
    user_agent = request.headers.get("User-Agent", "")
    accept_lang = request.headers.get("Accept-Language", "")
    raw_str = f"{ip}-{user_agent}-{accept_lang}"
    return hashlib.sha256(raw_str.encode("utf-8")).hexdigest()


_VIDEO_UZANTILARI = {".mp4", ".mov", ".webm", ".m4v", ".ogg", ".mkv", ".avi", ".3gp"}
_YUKLEME_MIME = {
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
    ".ogg": "video/ogg",
    ".mkv": "video/x-matroska",
    ".avi": "video/x-msvideo",
    ".3gp": "video/3gpp",
}


def _dosya_uzantisi(ad):
    return os.path.splitext(str(ad or "").lower())[1]


def kaydet_guvenli_dosya(dosya):
    if not dosya or not dosya.filename:
        return None, None
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    orijinal_uzanti = _dosya_uzantisi(dosya.filename)
    temiz_ad = secure_filename(dosya.filename)
    if orijinal_uzanti and _dosya_uzantisi(temiz_ad) != orijinal_uzanti:
        kok = os.path.splitext(temiz_ad)[0] or "dosya"
        temiz_ad = kok + orijinal_uzanti
    if not temiz_ad:
        temiz_ad = "dosya" + orijinal_uzanti
    benzersiz_ad = f"{uuid.uuid4().hex[:10]}_{temiz_ad}"
    dosya_yolu = os.path.join(app.config["UPLOAD_FOLDER"], benzersiz_ad)
    dosya.save(dosya_yolu)
    if not os.path.isfile(dosya_yolu) or os.path.getsize(dosya_yolu) <= 0:
        return None, None
    return f"/static/uploads/{benzersiz_ad}", benzersiz_ad


class MedyaYuklemeHatasi(Exception):
    """Cloudinary yüklemesi yapılamadı. Yerel diske yazılmaz."""


def _bulut_anahtari_var():
    return all(
        (os.environ.get(ad) or "").strip()
        for ad in ("CLOUDINARY_CLOUD_NAME", "CLOUDINARY_API_KEY", "CLOUDINARY_API_SECRET")
    )


def _temiz_medya_adi(dosya):
    orijinal_uzanti = _dosya_uzantisi(dosya.filename)
    temiz_ad = secure_filename(dosya.filename)
    if orijinal_uzanti and _dosya_uzantisi(temiz_ad) != orijinal_uzanti:
        kok = os.path.splitext(temiz_ad)[0] or "dosya"
        temiz_ad = kok + orijinal_uzanti
    if not temiz_ad:
        temiz_ad = "dosya" + orijinal_uzanti
    return temiz_ad


def medyayi_kaydet(dosya):
    """Ürün fotoğrafı ve videosu. Cloudinary REST; SDK ve yerel disk yok."""
    if not dosya or not getattr(dosya, "filename", None):
        return None, None
    if not _bulut_anahtari_var():
        raise MedyaYuklemeHatasi(
            "Cloudinary anahtarları eksik. CLOUDINARY_CLOUD_NAME, "
            "CLOUDINARY_API_KEY ve CLOUDINARY_API_SECRET tanımlı olmalı. "
            "Dosya yerel diske kaydedilmedi."
        )
    temiz_ad = _temiz_medya_adi(dosya)
    cloud_name = (os.environ.get("CLOUDINARY_CLOUD_NAME") or "").strip()
    api_key = (os.environ.get("CLOUDINARY_API_KEY") or "").strip()
    api_secret = (os.environ.get("CLOUDINARY_API_SECRET") or "").strip()
    timestamp = int(time.time())
    imza = hashlib.sha1(
        f"folder=halic-antik&timestamp={timestamp}{api_secret}".encode("utf-8")
    ).hexdigest()
    try:
        akis = getattr(dosya, "stream", dosya)
        try:
            akis.seek(0)
        except Exception:
            pass
        icerik = akis.read()
        if not icerik:
            raise MedyaYuklemeHatasi(
                "Yüklenecek dosya boş. Dosya yerel diske kaydedilmedi."
            )
        yanit = requests.post(
            f"https://api.cloudinary.com/v1_1/{cloud_name}/auto/upload",
            data={
                "api_key": api_key,
                "timestamp": str(timestamp),
                "folder": "halic-antik",
                "signature": imza,
            },
            files={"file": (temiz_ad, icerik)},
            timeout=120,
        )
        if yanit.status_code >= 400:
            raise MedyaYuklemeHatasi(
                f"Cloudinary yüklemesi başarısız (HTTP {yanit.status_code}). "
                "Dosya yerel diske kaydedilmedi."
            )
        sonuc = yanit.json()
    except MedyaYuklemeHatasi:
        raise
    except Exception as hata:
        raise MedyaYuklemeHatasi(
            f"Cloudinary yüklemesi başarısız: {hata}. Dosya yerel diske kaydedilmedi."
        ) from hata
    adres = str((sonuc or {}).get("secure_url") or "").strip()
    if not adres.startswith("https://res.cloudinary.com/"):
        raise MedyaYuklemeHatasi(
            "Cloudinary güvenli adres döndürmedi. Dosya yerel diske kaydedilmedi."
        )
    return adres, temiz_ad


def saf_isim_temizle(isim):
    if not isim:
        return ""
    temiz = re.sub(r"\[.*?\]", "", str(isim)).strip()
    temiz = (
        temiz.replace("I", "ı")
        .replace("İ", "i")
        .replace("ş", "s")
        .replace("Ş", "s")
        .replace("ğ", "g")
        .replace("Ğ", "g")
        .replace("ü", "u")
        .replace("Ü", "u")
        .replace("ö", "o")
        .replace("Ö", "o")
        .replace("ç", "c")
        .replace("Ç", "c")
        .lower()
    )
    return " ".join(temiz.split())


def kategori_ad_temizle(kat):
    if not kat:
        return "Genel"
    temiz = str(kat).strip()
    temiz = re.sub(r"^kategorilerimiz\s*[»>]\s*", "", temiz, flags=re.IGNORECASE)
    temiz = re.sub(r"^kategoriler\s*[»>]\s*", "", temiz, flags=re.IGNORECASE).strip()
    return temiz.title() if temiz.lower() == "diğer herşey" else temiz


def dukkan_dogrula(kod):
    k = (kod or "").lower().strip()
    return k if k in DUKKANLAR else "diger"


# ==========================================
# ANASAYFA ÖNBELLEK YARDIMCILARI
# ==========================================
_ANASAYFA_TTL_SANIYE = 1.5
_anasayfa_onbellek = {}
_anasayfa_nesil = 0
_anasayfa_kilit = threading.Lock()
_anasayfa_dukkan_kilitleri = {}


def anasayfa_onbellek_sil():
    """Yeni pey, ürün değişimi veya yazma isteği ana sayfa kabuğunu hemen düşürür."""
    global _anasayfa_nesil
    with _anasayfa_kilit:
        _anasayfa_nesil += 1
        _anasayfa_onbellek.clear()


def _anasayfa_dukkan_kilidi(dukkan):
    with _anasayfa_kilit:
        kilit = _anasayfa_dukkan_kilitleri.get(dukkan)
        if kilit is None:
            kilit = threading.Lock()
            _anasayfa_dukkan_kilitleri[dukkan] = kilit
        return kilit


def _anasayfa_kaydi_al(dukkan):
    simdi = time.time()
    with _anasayfa_kilit:
        kayit = _anasayfa_onbellek.get(dukkan)
        if not kayit or kayit["bitis"] <= simdi:
            return None
        return kayit


def _anasayfa_yaniti(kayit):
    gzip_ister = "gzip" in (request.headers.get("Accept-Encoding") or "").lower()
    if gzip_ister and kayit.get("gzip"):
        yanit = Response(kayit["gzip"], mimetype="text/html; charset=utf-8")
        yanit.headers["Content-Encoding"] = "gzip"
    else:
        yanit = Response(kayit["html"], mimetype="text/html; charset=utf-8")
    yanit.headers["Vary"] = "Accept-Encoding"
    yanit.headers["Cache-Control"] = "private, no-store"
    return yanit


def anasayfa_nesil_al():
    with _anasayfa_kilit:
        return _anasayfa_nesil


def anasayfa_kaydi_yaz(dukkan, nesil_baslangic, html_metin):
    sikismis = gzip.compress(html_metin.encode("utf-8"), compresslevel=6)
    with _anasayfa_kilit:
        if _anasayfa_nesil == nesil_baslangic:
            _anasayfa_onbellek[dukkan] = {
                "html": html_metin,
                "gzip": sikismis,
                "bitis": time.time() + _ANASAYFA_TTL_SANIYE,
            }

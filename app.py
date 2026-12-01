import sys

# ssl, urllib3 ve requests yamadan once yuklenir.
# Gevent SSLContext.minimum_version Python 3'te sonsuz donguye girer; ssl yamasi kapali kalir.
import ssl  # noqa: F401
import urllib3  # noqa: F401
import requests  # noqa: F401

from gevent import monkey


def _gevent_ssl_kapali():
    """Yamayı en fazla bir kez uygular. Gunicorn işçisi daha önce vurduysa dokunmaz."""
    if getattr(monkey, "_halic_yama_yapildi", False) or monkey.is_module_patched("socket"):
        return None
    if getattr(monkey.patch_all, "_halic_tek", False):
        return monkey.patch_all

    gercek = monkey.patch_all

    def _ssl_kapali(*_args, **_kwargs):
        if getattr(monkey, "_halic_yama_yapildi", False):
            return None
        sonuc = gercek(thread=True, contextvars=True, ssl=False)
        monkey._halic_yama_yapildi = True
        return sonuc

    _ssl_kapali._halic_tek = True
    monkey.patch_all = _ssl_kapali
    return _ssl_kapali


_gevent_sarmal = _gevent_ssl_kapali()
if _gevent_sarmal is not None and not getattr(monkey, "_halic_yama_yapildi", False):
    _gevent_sarmal(thread=True, contextvars=True, ssl=False)
    print("[BOOT] gevent yamasi thread=1 contextvars=1 ssl=0", flush=True)
else:
    print("[BOOT] gevent yamasi zaten tek sefer uygulandi ssl=0", flush=True)


def _eventlet_monkey_patch_engelle():
    """eventlet.monkey_patch gevent thread/contextvars yamasını ezer, SQLAlchemy bağlamı kopar."""

    def _yok(*_a, **_k):
        print("[BOOT] eventlet.monkey_patch yok sayildi", flush=True)
        return False

    def _kilitle(modul):
        if modul is not None and hasattr(modul, "monkey_patch"):
            modul.monkey_patch = _yok

    _kilitle(sys.modules.get("eventlet"))
    gercek = __import__

    def _ice_aktar(ad, globals=None, locals=None, fromlist=(), level=0):
        yuklenen = gercek(ad, globals, locals, fromlist, level)
        if ad == "eventlet" or (isinstance(ad, str) and ad.startswith("eventlet.")):
            _kilitle(sys.modules.get("eventlet"))
            _kilitle(yuklenen)
        return yuklenen

    sys.modules["builtins"].__import__ = _ice_aktar


_eventlet_monkey_patch_engelle()

if __name__ == "__main__":
    # python app.py çalışırken "from app import ..." ikinci Flask ve SQLAlchemy kurmasın.
    sys.modules["app"] = sys.modules[__name__]

try:
    import azure.cognitiveservices.speech as speechsdk
    print("[BOOT] azure speech import edildi", flush=True)
except Exception as hata:
    speechsdk = None
    print(f"[BOOT] azure speech atlandi: {hata}", flush=True)
import base64
import gzip
import os

try:
    import psycogreen.gevent
    psycogreen.gevent.patch_psycopg()
    print("[BOOT] psycopg gevent yamasi tamam", flush=True)
except Exception as hata:
    print(f"[BOOT] psycopg gevent yamasi atlandi: {hata}", flush=True)

# ==========================================
# GEVENT VE ASENKRON MOTOR (EN BAŞTA OLMALI)
# ==========================================
from datetime import datetime, timedelta, timezone
import collections
import functools
import hashlib
import hmac
import io
import json
import csv
import logging
import math
import os
import random
from queue import Queue
import re
import secrets
import threading
import time
import traceback
import uuid
import html

from flask import (
    Flask,
    Response,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    send_from_directory,
    session,
    url_for,
)
from flask_socketio import SocketIO, emit, join_room, leave_room
from flask_sqlalchemy import SQLAlchemy
from gevent.lock import BoundedSemaphore
import pandas as pd
import pyotp
import requests
from sqlalchemy import func, or_, text
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

# Servis Katmanı
from bizimhesap_service import bizimhesap_siparis_aktar
from config import Config
import diger_canli_kapi as diger_kapi

# Yükleme klasörünü garantiye al
UPLOADS_DIR = os.path.join(os.path.abspath(os.path.dirname(__file__)), "static", "uploads")
os.makedirs(UPLOADS_DIR, exist_ok=True)
SESLER_DIR = os.path.join(os.path.abspath(os.path.dirname(__file__)), "static", "sesler")
os.makedirs(SESLER_DIR, exist_ok=True)

logging.getLogger("werkzeug").setLevel(logging.ERROR)

app = Flask(__name__)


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


# ==========================================
# NGROK / CLOUDFLARE VE WOOCOMMERCE CORS BAŞLIKLARI
# ==========================================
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
        anasayfa_onbellek_sil()
    _yaniti_gzip_sikistir(response)
    return response


def _yaniti_gzip_sikistir(response):
    """1 KB üstü HTML ve JSON. Sıkıştırılmış veya akan yanıt olduğu gibi kalır."""
    if getattr(response, "direct_passthrough", False):
        return response
    if response.headers.get("Content-Encoding"):
        return response
    if response.status_code < 200 or response.status_code >= 300:
        return response
    mime = (response.mimetype or "").split(";", 1)[0].strip().lower()
    if mime not in ("text/html", "application/json"):
        return response
    if "gzip" not in (request.headers.get("Accept-Encoding") or "").lower():
        return response
    try:
        ham = response.get_data()
    except Exception:
        return response
    if not ham or len(ham) < 1024:
        return response
    sikismis = gzip.compress(ham, compresslevel=6)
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
basedir = os.path.abspath(os.path.dirname(__file__))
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

app.config["SECRET_KEY"] = (os.environ.get("SECRET_KEY") or "").strip() or secrets.token_hex(32)
app.config["SQLALCHEMY_DATABASE_URI"] = db_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = Config.SQLALCHEMY_ENGINE_OPTIONS
_havuz = app.config["SQLALCHEMY_ENGINE_OPTIONS"]
print(
    "[BOOT] veritabani havuzu size="
    + str(_havuz.get("pool_size"))
    + " overflow="
    + str(_havuz.get("max_overflow")),
    flush=True,
)

app.config["MAX_CONTENT_LENGTH"] = 250 * 1024 * 1024

if os.path.exists("/var/data"):
    UPLOAD_FOLDER = "/var/data/uploads"
else:
    UPLOAD_FOLDER = os.path.join(
        os.path.abspath(os.path.dirname(__file__)), "static", "uploads"
    )

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

print("[BOOT] sqlalchemy kuruluyor", flush=True)
db = SQLAlchemy()
db.init_app(app)


def _sqlite_baglanti_kilidini_ayarlar(dbapi_connection, _connection_record):
    """Yerel dosyada yazıcılar birbirini 30 sn bekler. WAL okuma ile yazmayı ayırır."""
    imlec = dbapi_connection.cursor()
    try:
        imlec.execute("PRAGMA journal_mode=WAL")
        imlec.execute("PRAGMA synchronous=NORMAL")
        imlec.execute("PRAGMA busy_timeout=30000")
    finally:
        imlec.close()


if IS_SQLITE:
    from sqlalchemy import event

    with app.app_context():
        event.listen(db.engine, "connect", _sqlite_baglanti_kilidini_ayarlar)
    print("[BOOT] sqlite WAL ve 30sn kilit beklemesi acik", flush=True)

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
BOT_API_URL = "http://127.0.0.1:5005"


# ==========================================
# SES: OpenAI TTS canlı PCM akışı. Diske yazılmaz.
# ==========================================
def get_server_synthesizer():
    return None


def _yerel_ahmet_sesi(metin):
    return None


AZURE_SPEECH_KEY = os.environ.get("AZURE_SPEECH_KEY", "")
AZURE_SPEECH_REGION = os.environ.get("AZURE_SPEECH_REGION", "eastus")

def azure_ahmet_ses_uret_base64(metin):
    return None

_openai_istemci = None
_ses_nesil = 0
SES_ORNEKLEME = 24000
SES_BLOK = 4800
TURKCE_DIREKTIF = "Her koşulda sadece Türkçe telaffuz et, asla yabancı dile geçme"
SES_DIL_KURALI = (
    'language="tr". '
    + TURKCE_DIREKTIF + ". "
    "Yalnızca akıcı İstanbul Türkçesi ile yaz ve seslendir. "
    "Cihaz dili İngilizce veya başka bir dil olsa bile asla yabancı dile geçme. "
    "Hanımefendi sunucu gibi kibar, samimi ve net konuş. Şive taklidi yapma."
)


def ses_metnini_temizle(metin):
    """Ses motoruna yalnızca okunacak Türkçe düz metin gider."""
    s = str(metin or "")
    s = re.sub(r"```[\s\S]*?```", " ", s)
    s = re.sub(r"\{[\s\S]*?\}", " ", s)
    s = re.sub(r"\([^)]*\)", " ", s)
    s = re.sub(r"\[[^\]]*\]", " ", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"https?://\S+", " ", s)
    s = re.sub(r"(?im)^\s*(system|assistant|user|json)\s*:\s*", " ", s)
    s = re.sub(r"[*_#`~|]+", " ", s)
    s = re.sub(r"[$€£¥]|NaN", " ", s, flags=re.IGNORECASE)
    s = re.sub(r"\b(USD|EUR|GBP|VIP|OK|AI|TTS|NFT)\b", " ", s, flags=re.IGNORECASE)
    s = re.sub(r"[^0-9A-Za-zÇĞİÖŞÜçğıöşü\s.,!?:;'%\-]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:4096]


def _pey_tts_sablonu(metin):
    """Eski sabit fiyat cümlesi okunmaz. Gelen anons olduğu gibi kalır."""
    return ses_metnini_temizle(metin)


def ses_icin_fonetik(metin):
    """Hitap eklerini, ekrandaki yazıyı bozmadan ses motorunun akıcı okuyacağı biçime çevirir."""
    s = str(metin or "")
    for eski, yeni in (
        ("Hanımefendiye", "Hanımefendi'ye"),
        ("Beyefendiye", "Beyefendi'ye"),
        ("Hanımdan", "Hanım'dan"),
        ("Beyden", "Bey'den"),
        ("gardaşımdan", "Bey'den"),
        ("gardaşıma", "Beyefendi'ye"),
        ("babayiğit", "efendim"),
    ):
        s = s.replace(eski, yeni)
    return s


def _openai_ses_istemcisi():
    global _openai_istemci
    anahtar = getattr(Config, "OPENAI_API_KEY", "") or os.environ.get("OPENAI_API_KEY", "")
    if not anahtar:
        return None
    if _openai_istemci is None:
        import certifi
        os.environ.setdefault("SSL_CERT_FILE", certifi.where())
        from openai import OpenAI
        _openai_istemci = OpenAI(api_key=anahtar)
    return _openai_istemci


def _mp3_kaydet(veri, nesil):
    os.makedirs(SESLER_DIR, exist_ok=True)
    ad = f"ahmet_{nesil}_{uuid.uuid4().hex[:8]}.mp3"
    with open(os.path.join(SESLER_DIR, ad), "wb") as dosya:
        dosya.write(veri)
    eskiler = sorted(
        (os.path.join(SESLER_DIR, ad) for ad in os.listdir(SESLER_DIR) if ad.endswith(".mp3")),
        key=os.path.getmtime,
    )
    for eski in eskiler[:-40]:
        try:
            os.remove(eski)
        except OSError:
            pass
    return f"/static/sesler/{ad}"


_son_ses_paketi = {"imza": "", "an": 0.0}
_ses_kuyruk = {}
_ses_kuyruk_kilit = threading.Lock()


def _elevenlabs_mp3(text: str) -> bytes | None:
    """Canlı mezat sunucusu. urllib3/requests SSL döngüsüne girmeden ham HTTPS kullanır."""
    metin = str(text or "").strip()
    anahtar = (getattr(Config, "ELEVENLABS_API_KEY", "") or "").strip()
    if not metin or not anahtar:
        return None
    voice_id = (getattr(Config, "ELEVENLABS_VOICE_ID", "") or "EXAVITQu4vr4xnSDxMaL").strip()
    model_id = (getattr(Config, "ELEVENLABS_MODEL_ID", "") or "eleven_flash_v2_5").strip()
    model_adi = model_id.lower()
    dil = (os.getenv("ELEVENLABS_LANGUAGE_CODE", "") or "tr").strip() or "tr"
    if any(parca in model_adi for parca in ("flash", "turbo", "multilingual")):
        dil = "tr"
    yol = f"/v1/text-to-speech/{voice_id}?output_format=mp3_44100_128"
    govde = json.dumps(
        {
            "text": metin,
            "model_id": model_id,
            "language_code": dil,
            "voice_settings": {
                "stability": 0.30,
                "similarity_boost": 0.80,
                "style": 0.70,
                "use_speaker_boost": True,
            },
        },
        ensure_ascii=False,
    ).encode("utf-8")

    def _bir_istek():
        import http.client

        baglanti = None
        try:
            baglanti = http.client.HTTPSConnection("api.elevenlabs.io", timeout=15)
            baglanti.request(
                "POST",
                yol,
                body=govde,
                headers={
                    "xi-api-key": anahtar,
                    "Content-Type": "application/json",
                    "Accept": "audio/mpeg",
                },
            )
            yanit = baglanti.getresponse()
            veri = yanit.read() or b""
            if yanit.status != 200 or not veri:
                ozet = veri.decode("utf-8", errors="replace").replace("\n", " ")[:240]
                print(f"[SES HATA] ElevenLabs HTTP {yanit.status}: {ozet}", flush=True)
                return None
            return veri
        finally:
            if baglanti is not None:
                try:
                    baglanti.close()
                except Exception:
                    pass

    for deneme in range(2):
        try:
            return _bir_istek()
        except Exception as hata:
            print(f"[SES HATA] ElevenLabs: {hata}", flush=True)
            if deneme == 0:
                continue
            return None
    return None


def _openai_mp3(istemci, model, ses, soylenen):
    """Okunan metin şablondur. Türkçe talimat her modelde ve her denemede kalır."""
    hizli = istemci.with_options(timeout=5.0)
    talimat = 'language="tr". ' + TURKCE_DIREKTIF
    ortak = {
        "model": model,
        "voice": ses,
        "input": soylenen,
        "response_format": "mp3",
        "extra_body": {"language": "tr", "instructions": talimat},
    }
    try:
        import inspect
        if "instructions" in inspect.signature(hizli.audio.speech.create).parameters:
            ortak["instructions"] = talimat
    except Exception:
        ortak["instructions"] = talimat
    son_hata = None
    for _deneme in range(2):
        try:
            yanit = hizli.audio.speech.create(**ortak)
            if hasattr(yanit, "read"):
                veri = yanit.read()
            else:
                veri = bytes(getattr(yanit, "content", b"") or b"")
            if veri:
                return veri
        except Exception as hata:
            son_hata = hata
    if son_hata:
        raise son_hata
    return b""


def _havuzda_calistir(islem, zaman_asimi):
    """Ag cagrisini gevent hub'indan ayirir. Cagiran yesil, havuz bitene kadar bekler."""
    import gevent
    try:
        return gevent.get_hub().threadpool.spawn(islem).get(timeout=zaman_asimi)
    except gevent.Timeout as hata:
        # Timeout BaseException'dır; yakalanmazsa anons kuyruğu yeşili ölür.
        raise TimeoutError("ses havuzu zaman asimi") from hata


def _edge_tts_mp3(soylenen, ses_adi="tr-TR-EmelNeural"):
    """OpenAI susunca doğal Türkçe Edge sesiyle MP3 üretir.

    gevent soket yaması aynı süreçteki asyncio döngüsünü kilitler.
    Eski edge-tts akışı yamasız alt süreçte çalışır.
    """
    metin = str(soylenen or "").strip()
    if not metin:
        return b""

    def _uret():
        from gevent.monkey import get_original
        import os
        import subprocess
        import sys
        import tempfile

        metin_yol = ""
        ses_yol = ""
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", suffix=".txt", delete=False
            ) as metin_dosya:
                metin_dosya.write(metin)
                metin_yol = metin_dosya.name
            ses_fd, ses_yol = tempfile.mkstemp(suffix=".mp3")
            os.close(ses_fd)
            Popen = get_original("subprocess", "Popen")
            surec = Popen(
                [
                    sys.executable,
                    "-m",
                    "edge_tts",
                    "--voice",
                    ses_adi,
                    "--file",
                    metin_yol,
                    "--write-media",
                    ses_yol,
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            try:
                _cikti, hata = surec.communicate(timeout=20)
            except subprocess.TimeoutExpired:
                surec.kill()
                try:
                    surec.communicate(timeout=5)
                except Exception:
                    pass
                print("[SES HATA] Edge TTS surec zaman asimi", flush=True)
                return b""
            if surec.returncode != 0:
                ozet = (hata or b"").decode("utf-8", errors="replace").replace("\n", " ")[:240]
                print(f"[SES HATA] Edge TTS surec: {ozet}", flush=True)
                return b""
            try:
                with open(ses_yol, "rb") as ses_dosya:
                    veri = ses_dosya.read()
            except OSError as hata:
                print(f"[SES HATA] Edge TTS dosya: {hata}", flush=True)
                return b""
            if not veri:
                ozet = (hata or b"").decode("utf-8", errors="replace").replace("\n", " ")[:240]
                print(f"[SES HATA] Edge TTS bos: {ozet}", flush=True)
            return veri
        finally:
            for yol in (metin_yol, ses_yol):
                if yol:
                    try:
                        os.remove(yol)
                    except OSError:
                        pass

    import gevent
    try:
        return gevent.get_hub().threadpool.spawn(_uret).get(timeout=25) or b""
    except gevent.Timeout:
        print("[SES HATA] Edge TTS zaman asimi", flush=True)
        return b""
    except Exception as hata:
        print(f"[SES HATA] Edge TTS: {hata}", flush=True)
        return b""


def _ses_modeli():
    model = getattr(Config, "OPENAI_TTS_MODEL", "") or "tts-1-hd"
    if model not in ("tts-1", "tts-1-hd", "gpt-4o-mini-tts"):
        model = "tts-1-hd"
    return model, "nova"


def _edge_tts_yedek(soylenen):
    """OpenAI susunca Emel, o da susunca Ahmet. İkisi de boşsa sessiz kalınır."""
    for ses_adi in ("tr-TR-EmelNeural", "tr-TR-AhmetNeural"):
        veri = _edge_tts_mp3(soylenen, ses_adi)
        if veri:
            return veri
    return b""


def _tts_uret(metin):
    """MP3 üretir. Önce OpenAI nova; hata veya zaman aşımında Edge Türkçe. (bayt, motor) döner."""
    soylenen = str(metin or "").strip()
    if not soylenen:
        return None, ""
    istemci = _openai_ses_istemcisi()
    if istemci is None:
        print("[SES] OPENAI_API_KEY yok; Edge TTS deneniyor.", flush=True)
    else:
        model, ses = _ses_modeli()
        try:
            veri = _havuzda_calistir(
                lambda: _openai_mp3(istemci, model, ses, soylenen),
                15,
            )
        except Exception as hata:
            print(f"[SES HATA] OpenAI akış: {hata}", flush=True)
            veri = None
        if veri:
            return veri, "openai"
        print("[SES] OpenAI yanıt vermedi; Edge TTS deneniyor.", flush=True)
    try:
        veri = _havuzda_calistir(lambda: _edge_tts_yedek(soylenen), 50)
    except Exception as hata:
        print(f"[SES HATA] Edge TTS havuzu: {hata}", flush=True)
        veri = b""
    if veri:
        return veri, "edge"
    print("[SES] OpenAI ve Edge TTS yanıt vermedi; sessiz kalınıyor.", flush=True)
    return None, ""


@app.route("/api/tts", methods=["POST"])
def api_tts():
    """Canlı mezat sesi. Yanıt başlığında üreten motor yazar."""
    govde = request.get_json(silent=True) or {}
    ham = (
        govde.get("text")
        or govde.get("metin")
        or request.form.get("text")
        or request.form.get("metin")
        or ""
    )
    temiz = ses_metnini_temizle(ham)
    if not temiz:
        return jsonify({"success": False, "mesaj": "Metin boş."}), 400
    mp3, motor = _tts_uret(temiz)
    if not mp3 or motor not in ("openai", "edge"):
        return jsonify({"success": False, "mesaj": "Ses üretilemedi."}), 503
    yanit = Response(mp3, mimetype="audio/mpeg")
    yanit.headers["X-TTS-Engine"] = motor
    yanit.headers["Access-Control-Expose-Headers"] = "X-TTS-Engine"
    yanit.headers["Cache-Control"] = "no-store"
    return yanit


def _sahne_sesini_kes(dukkan):
    """Satış, pas veya yeni sahne: çalan ve bekleyen anonsları düşür."""
    global _ses_nesil
    with _ses_kuyruk_kilit:
        _ses_nesil += 1
        nesil = _ses_nesil
        _ses_kuyruk[dukkan] = {
            "nesil": nesil,
            "isleyici": nesil,
            "calisiyor": False,
            "ogeler": [],
        }
    socketio.emit(
        "ses_kes",
        {"dukkan": dukkan, "nesil": nesil, "tur": "sahne", "zorunlu": True},
        room=dukkan,
    )


def _iki_odayi(olay, veri, dukkan):
    """Aynı sahne olayını dükkan odasına ve yönetici odasına birlikte yollar."""
    if olay not in ("sayac_guncelle", "ses_oynat", "ses_kes"):
        anasayfa_onbellek_sil()
    paket = dict(veri or {})
    paket.setdefault("dukkan", dukkan)
    socketio.emit(olay, paket, room=dukkan)
    socketio.emit(olay, paket, room="admin_room")


_canli_otorite = set()
_otonom_sahipleri = set()
_son_otonom_hata = {}


def _yerel_canli_mi(oda):
    """Canlılık kuralı: sahnede ürün var ve durumu Satıldı değil."""
    if not oda:
        return False
    sahne = str((oda.get("durum") or {}).get("durum") or "")
    if sahne == "Satıldı":
        return False
    return bool(oda.get("aktif_urun_id"))


def dukkan_otonom_mu(kod):
    """Otonom bayrağının tek kaynağı kalıcı kayıttır."""
    if dukkan_kalici_durum is not None:
        try:
            return bool(dukkan_kalici_durum.otonom_mu(kod))
        except Exception:
            pass
    return bool((odalar.get(kod) or {}).get("otonom_aktif"))


def dukkan_canli_mi(kod):
    """Yerel sahne bu sürecin otoritesindeyse o esastır; değilse kalıcı kayıt."""
    oda = odalar.get(kod) or {}
    if kod in _canli_otorite:
        return _yerel_canli_mi(oda)
    if _yerel_canli_mi(oda):
        _canli_otorite.add(kod)
        return True
    if dukkan_kalici_durum is None:
        return False
    try:
        return bool(dukkan_kalici_durum.canli_mi(kod))
    except Exception:
        return False


def _sahneyi_bosa_al(dukkan, neden, sesi_kes=True):
    """Ürün satılınca veya geri çekilince sahneyi boşalt. Satış tebriği kuyruktayken ses kesilmez."""
    _canli_otorite.add(dukkan)
    oda = odalar.get(dukkan)
    if dukkan == "diger" and oda is not None and oda.get("aktif_urun_id"):
        try:
            from diger_canli_sahne import kaynak_mi as _canli_kaynak_mi
            from diger_canli_sahne import taramayi_sil as _canli_taramayi_sil

            biten = db.session.get(Urun, oda.get("aktif_urun_id"))
            if _canli_kaynak_mi(biten):
                _canli_taramayi_sil()
                oda["canli_secere"] = ""
                _iki_odayi(
                    "diger_canli_sahne",
                    {
                        "canli_yayin": False,
                        "secere": "",
                        "tarandi": False,
                        "urun_adi": "",
                        "ai": False,
                    },
                    dukkan,
                )
        except Exception:
            db.session.rollback()
    if oda is not None:
        oda["aktif_urun_id"] = None
        oda["durum"]["durum"] = "bosta"
        if neden != "satildi":
            oda.pop("son_satis", None)
    if sesi_kes:
        _sahne_sesini_kes(dukkan)
    mesaj = (
        "Sıradaki ürün hazırlanıyor..."
        if neden == "satildi"
        else "Yeni ürün sahneye bekleniyor..."
    )
    _iki_odayi(
        "sahne_bosta",
        {
            "dukkan": dukkan,
            "neden": neden,
            "mesaj": mesaj,
            "sesi_koru": not sesi_kes,
        },
        dukkan,
    )
    _dukkan_canli_yayinla()


def _son_satisi_yaz(oda, kazanan, fiyat, urun_id=None):
    ad = str(kazanan or "").strip()
    if not ad or ad.lower() in ("yok", "kimse", "none", "-", ""):
        return
    try:
        tutar = float(fiyat or 0)
    except (TypeError, ValueError):
        tutar = 0
    oda["son_satis"] = {"kazanan": ad, "fiyat": tutar, "urun_id": urun_id}


def _dukkan_canli_haritasi():
    return {kod: dukkan_canli_mi(kod) for kod in odalar}


_otonom_toplu_islem = False
_otonom_toplu_nesil = 0


def _dukkan_canli_yayinla():
    harita = _dukkan_canli_haritasi()
    if dukkan_kalici_durum is not None and not _otonom_toplu_islem:
        for kod, canli in harita.items():
            try:
                dukkan_kalici_durum.kaydet(kod, canli_durum=canli)
            except Exception as hata:
                print(f"[DUKKAN DURUM] canli yazilamadi {kod}: {hata}", flush=True)
    paket = {"dukkanlar": harita}
    socketio.emit("dukkan_canli_durumu", paket)
    socketio.emit("dukkan_canli_durumu", paket, room="admin_room")


def _satis_kapanisini_isaretle(dukkan, oda):
    """Tebrik bitişini otonom döngü beklesin. Bayrak, tebrik kuyruğa girmeden açılır."""
    oda["satis_tebrik_bekleniyor"] = True
    if oda.get("otonom_aktif"):
        oda["lot_kapanis"] = "satildi"
    else:
        oda["lot_kapanis"] = ""


def _satis_tebrik_bitti(dukkan):
    oda = odalar.get(dukkan)
    if oda is None or not oda.get("satis_tebrik_bekleniyor"):
        return
    oda["satis_tebrik_bekleniyor"] = False


def _satis_tebrik_bitisini_bekle(dukkan, saniye=15):
    """İstemci anons_bitti deyene kadar bekler. Sessiz kalırsa süre dolar."""
    oda = odalar.get(dukkan)
    sinir = time.time() + float(saniye)
    while time.time() < sinir:
        if oda is None or not oda.get("satis_tebrik_bekleniyor"):
            return
        if not oda.get("otonom_aktif"):
            return
        _oturumu_birak()
        socketio.sleep(0.3)
    if oda is not None:
        oda["satis_tebrik_bekleniyor"] = False


def _otonom_disi_satisi_bosalt(dukkan, oda):
    if oda.get("otonom_aktif"):
        return
    _sahneyi_bosa_al(dukkan, "satildi", sesi_kes=False)


def ahmet_ses_akisi(dukkan, metin, tur="anons", kesinti=False, gizli=False, susturma_as=False):
    """Tanıtım kesilmeden kuyruğa girer. Zorunlu kesinti satış ve yeni sahne içindir."""
    global _ses_nesil
    temiz = ses_metnini_temizle(ses_icin_fonetik(metin))
    if not temiz:
        return
    if not susturma_as and diger_kapi.ses_kesilsin_mi(dukkan, tur):
        return
    imza = f"{dukkan}:{temiz}"
    simdi = time.time()
    if _son_ses_paketi["imza"] == imza and simdi - _son_ses_paketi["an"] < 2:
        return
    _son_ses_paketi["imza"] = imza
    _son_ses_paketi["an"] = simdi
    zorunlu = bool(kesinti) or tur in ("satis", "sahne", "yeni_urun")
    with _ses_kuyruk_kilit:
        _ses_nesil += 1
        nesil = _ses_nesil
        kayit = _ses_kuyruk.get(dukkan) or {
            "nesil": 0, "isleyici": 0, "calisiyor": False, "ogeler": [],
        }
        kayit.setdefault("ogeler", [])
        if zorunlu:
            kayit["ogeler"] = []
            kayit["nesil"] = nesil
            kayit["isleyici"] = nesil
            kayit["calisiyor"] = False
        elif tur in ("anons", "pey"):
            kayit["ogeler"] = [
                oge for oge in kayit["ogeler"]
                if oge.get("tur") not in ("anons", "pey")
            ]
        kayit["ogeler"].append({
            "metin": temiz,
            "tur": tur,
            "nesil": nesil,
            "zorunlu": zorunlu,
            "gizli": bool(gizli),
            "susturma_as": bool(susturma_as),
        })
        baslat = not kayit.get("calisiyor")
        if baslat:
            kayit["calisiyor"] = True
            kayit["isleyici"] = nesil
        _ses_kuyruk[dukkan] = kayit
        benim = kayit.get("isleyici")
    if zorunlu:
        socketio.emit(
            "ses_kes",
            {"dukkan": dukkan, "nesil": nesil, "tur": tur, "zorunlu": True},
            room=dukkan,
        )
    if baslat:
        socketio.start_background_task(_ses_kuyrugunu_bosalt, dukkan, benim)


def _ses_kuyrugunu_bosalt(dukkan, benim):
    while True:
        with _ses_kuyruk_kilit:
            kayit = _ses_kuyruk.get(dukkan)
            if not kayit or kayit.get("isleyici") != benim:
                return
            if not kayit.get("ogeler"):
                kayit["calisiyor"] = False
                return
            oge = kayit["ogeler"].pop(0)
        _oturumu_birak()
        veri, kaynak = _tts_uret(oge["metin"])
        with _ses_kuyruk_kilit:
            kayit = _ses_kuyruk.get(dukkan)
            if not kayit or kayit.get("isleyici") != benim:
                return
            if not veri:
                print("[SES] Ses üretilemedi; güncel anonsa geçiliyor.", flush=True)
                continue
            if not oge.get("susturma_as") and diger_kapi.ses_kesilsin_mi(dukkan, oge.get("tur")):
                continue
        adres = _mp3_kaydet(veri, oge["nesil"])
        _iki_odayi(
            "ses_oynat",
            {
                "dukkan": dukkan,
                "nesil": oge["nesil"],
                "tur": oge["tur"],
                "zorunlu": bool(oge.get("zorunlu")),
                "susturma_as": bool(oge.get("susturma_as")),
                "audio_url": adres,
                "metin": "" if oge.get("gizli") else oge["metin"],
                "gizli": bool(oge.get("gizli")),
                "motor": kaynak,
            },
            dukkan,
        )
        print(f"[SES] anons yayında, {len(oge['metin'])} karakter, motor {kaynak}", flush=True)


def _satis_disi_sadelestir(metin, tur):
    """Hayırlı olsun ve bereketini görün yalnızca satış anonsunda kalır."""
    if tur in ("satis", "zafer"):
        return str(metin or "").strip()
    s = str(metin or "")
    s = re.sub(r"hayırlı olsun", "", s, flags=re.IGNORECASE)
    s = re.sub(r"bereketini görün", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\s{2,}", " ", s)
    s = re.sub(r"\s+([,.!])", r"\1", s)
    return s.strip(" ,")


def _patron_papaganini_sil(metin):
    s = str(metin or "")
    s = re.sub(r"pardon efendim,?\s*", "", s, flags=re.IGNORECASE)
    s = re.sub(
        r"sayın yöneticimin\s*/\s*patronun belirttiği üzere\s*",
        "",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(r"sayın yöneticimin belirttiği üzere\s*", "", s, flags=re.IGNORECASE)
    s = re.sub(r"patronun belirttiği üzere\s*", "", s, flags=re.IGNORECASE)
    s = re.sub(r"patronun dediği üzere\s*", "", s, flags=re.IGNORECASE)
    s = re.sub(r"yöneticimin belirttiği gibi\s*", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\s{2,}", " ", s)
    return s.strip(" ,")


def ahmet_usta_anons_yap(dukkan, metin, yedek_dene=True, tur="anons", kesinti=False, ekrana_yaz=True):
    temiz = _patron_papaganini_sil(_satis_disi_sadelestir(metin, tur))
    if not temiz:
        return
    if ekrana_yaz:
        socketio.emit("yeni_canli_yorum", {
            "kullanici": "Canlı Sunucu",
            "yorum": temiz,
            "mesaj": temiz,
            "dukkan": dukkan,
            "platform": "Mezat Sunucusu",
            "tip": "sunucu_anons",
            "tur": tur,
            "bant": False,
        }, room=dukkan)
    ahmet_ses_akisi(dukkan, temiz, tur=tur, kesinti=kesinti)


AHMET_NIDALARI = (
    "Aman efendim nefesler tutuldu, şu eserin güzelliğine bakın!",
    "Canlar, peyler açıldı, buyurun efendim!",
    "Hoş geldiniz, bu güzellik kaçmaz, buyurun efendim!",
)
_ahmet_nida_sirasi = 0


def ahmet_nida_sec():
    global _ahmet_nida_sirasi
    metin = AHMET_NIDALARI[_ahmet_nida_sirasi % len(AHMET_NIDALARI)]
    _ahmet_nida_sirasi += 1
    return metin


_yorum_yedek_sira = 0
YORUM_YEDEKLERI = (
    "{ad}, kulağım sizde. {eser} şu an {pey} lirada duruyor, bir nefes daha yaklaşın da salon uyanıversin.",
    "Canım {ad}, notunuz düştü. {eser} {pey} lirada nazlanıyor, siz bir kıvılcım çaksanıza.",
    "{ad}, sorunuz tam yerinde. {eser} için {pey} lira konuşuluyor ama ben hâlâ üstüne varacak bir cesur arıyorum.",
    "Bakın {ad}, {eser} sizi duydu. {pey} lira kapı eşiği, içeri buyurun, kimse kırılmadan yarışı kızıştıralım.",
    "{ad}, tezgahtarınız buradayım. {eser} {pey} lirada bekliyor, sadece izlemek de olur ama kapan o zaman kaçırır.",
)


def _sahne_eser_ozeti(dukkan):
    oda = odalar.get(dukkan) or {}
    eser = "bu parça"
    pey = 0
    try:
        pey = int(round(float((oda.get("durum") or {}).get("pey") or 0)))
    except (TypeError, ValueError):
        pey = 0
    try:
        with app.app_context():
            urun_id = oda.get("aktif_urun_id")
            urun = db.session.get(Urun, urun_id) if urun_id else None
            if urun is not None and (urun.urun_adi or "").strip():
                eser = urun.urun_adi.strip()
            if pey <= 0 and urun is not None:
                pey = int(round(float(urun.guncel_fiyat or urun.acilis_fiyati or 0)))
    except Exception:
        pass
    return eser, pey


def ahmet_yorum_yedegi(dukkan, kullanici):
    global _yorum_yedek_sira
    ad = ahmet_kisa_ad(kullanici) if kullanici else "Efendim"
    eser, pey = _sahne_eser_ozeti(dukkan)
    metin = YORUM_YEDEKLERI[_yorum_yedek_sira % len(YORUM_YEDEKLERI)].format(
        ad=ad, eser=eser, pey=pey,
    )
    _yorum_yedek_sira += 1
    return metin


_TUTAR_BIRLER = {
    "bir": 1, "iki": 2, "üç": 3, "uc": 3, "dört": 4, "dort": 4,
    "beş": 5, "bes": 5, "altı": 6, "alti": 6, "yedi": 7, "sekiz": 8, "dokuz": 9,
    "sıfır": 0, "sifir": 0,
}
_TUTAR_ONLAR = {
    "on": 10, "yirmi": 20, "otuz": 30, "kırk": 40, "kirk": 40, "elli": 50,
    "altmış": 60, "altmis": 60, "yetmiş": 70, "yetmis": 70, "seksen": 80, "doksan": 90,
}


def turkce_tutar_coz(metin):
    """Mesajın tamamı bir tutarsa rakama çevirir. 'yedi bin' -> 7000, '10 bin' -> 10000."""
    if not metin:
        return None
    ham = str(metin).lower().replace("₺", " ")
    for cop in ("liradır", "liradir", "lira", "tl", "peydir", "pey"):
        ham = re.sub(rf"\b{cop}\b", " ", ham)
    ham = ham.replace("yedibin", "yedi bin").replace("sekizyuz", "sekiz yüz").replace("sekizyüz", "sekiz yüz")
    ham = re.sub(r"([a-zçğıöşü])(milyon|bin|yüz|yuz)\b", r"\1 \2", ham)
    ham = re.sub(r"(\d+)\s*bin\b", lambda m: str(int(m.group(1)) * 1000), ham)
    ham = re.sub(r"(\d+)\s*yüz\b", lambda m: str(int(m.group(1)) * 100), ham)
    ham = re.sub(r"(\d+)\s*yuz\b", lambda m: str(int(m.group(1)) * 100), ham)
    ham = re.sub(r"\s+", " ", ham).strip()
    if not ham:
        return None
    if re.fullmatch(r"[\d.,\s]+", ham):
        birlesik = re.sub(r"[^\d]", "", ham)
        return float(birlesik) if birlesik else None

    toplam, gecici = 0, 0
    for k in re.findall(r"[a-zçğıöşü0-9]+", ham):
        if k.isdigit():
            gecici += int(k)
        elif k in _TUTAR_BIRLER:
            gecici += _TUTAR_BIRLER[k]
        elif k in _TUTAR_ONLAR:
            gecici += _TUTAR_ONLAR[k]
        elif k in ("yüz", "yuz"):
            gecici = (gecici or 1) * 100
        elif k == "bin":
            toplam += (gecici or 1) * 1000
            gecici = 0
        elif k == "milyon":
            toplam += (gecici or 1) * 1_000_000
            gecici = 0
        else:
            return None
    sonuc = toplam + gecici
    return float(sonuc) if sonuc > 0 else None


def lira_okunusu(tutar):
    n = int(round(float(tutar or 0)))
    if n >= 1000:
        binler, kalan = divmod(n, 1000)
        if kalan:
            return f"{binler} bin {kalan}"
        return f"{binler} bin"
    return str(n)


def _son_unlu(metin):
    for harf in reversed(str(metin or "").lower()):
        if harf in "aıiuüoöeâîû":
            return harf
    return "a"


def _den_eki(ad):
    son = (ad[-1].lower() if ad else "a")
    kalin = _son_unlu(ad) in "aıouâû"
    sert = son in "çfhkpşst"
    if kalin:
        return "tan" if sert else "dan"
    return "ten" if sert else "den"


def ahmet_kisa_ad(kisi):
    ad = re.sub(r"\[[^\]]*\]", "", str(kisi or "")).strip()
    ad = re.sub(r"\s+(bey|hanım|hanim)$", "", ad, flags=re.IGNORECASE).strip()
    parca = ad.split()
    return parca[0] if parca else "Misafir"


def _hanim_mi(kisi):
    ham = re.sub(r"\[[^\]]*\]", "", str(kisi or ""))
    return bool(re.search(r"hanım|hanim", ham, re.IGNORECASE))


_pey_replik_sirasi = {"ciliz": 0, "dusuk": 0, "orta": 0, "dolgun": 0}


def _pey_adini_temizle(kisi):
    ad = re.sub(r"\[[^\]]*\]", "", str(kisi or "")).strip()
    ad = re.sub(r"[^0-9A-Za-zÇĞİÖŞÜçğıöşü\s]", "", ad).strip()
    return ad or "Misafir"


def _pey_guc_bandi(tutar, acilis, hemen_al):
    try:
        tutar = float(tutar or 0)
        acilis = float(acilis or 0)
        hemen_al = float(hemen_al or 0)
    except (TypeError, ValueError):
        return "orta"
    deger = hemen_al if hemen_al > acilis else (acilis * 1.8 if acilis else tutar)
    if acilis <= 0:
        return "orta"
    oran_acilis = tutar / acilis if acilis else 1
    oran_deger = tutar / deger if deger else oran_acilis
    if oran_acilis < 1.08 or (deger and tutar < deger * 0.35):
        return "ciliz"
    if oran_deger < 0.55 or oran_acilis < 1.25:
        return "dusuk"
    if oran_deger < 0.85:
        return "orta"
    return "dolgun"


def _pey_ikinci_cumle(band, hitap, eser):
    kaliplar = {
        "ciliz": (
            f"Ah {hitap}, bu nadide parçaya bu teklif kahve parası bile değil, yapmayın gözünüzü seveyim!",
            f"{hitap}, bu kadarcıkla {eser} kimseye kalmaz, bir gayret daha edin!",
        ),
        "dusuk": (
            f"Dostlar bu eserin kıymetini henüz idrak edemedik galiba; işçiliğine, yaşına bir bakın, bu fiyata bu kalite mezatta bir daha denk gelmez!",
            f"{eser} bu kadar ucuza konuşulmaz, el emeğine bir daha bakın, artırın efendim!",
        ),
        "orta": (
            "Eh buna da şükür, bereketiyle geldi ama yetmez, artıran yok mu?",
            f"Güzel, {hitap} kapıyı araladı, fakat eser hâlâ bekliyor, üstüne var mı?",
        ),
        "dolgun": (
            f"Ağzınıza sağlık {hitap}, işte şimdi mezat oldu, salon ayağa kalksın!",
            f"Bravo {hitap}, dolgun pey geldi, haydi bu ateşi söndürmeyin!",
        ),
    }
    secenek = kaliplar.get(band) or kaliplar["orta"]
    sira = _pey_replik_sirasi.get(band, 0)
    _pey_replik_sirasi[band] = sira + 1
    return secenek[sira % len(secenek)]


def _llm_pey_cumlesi(band, hitap, eser, aciklama, tutar):
    try:
        metin = _openai_metin_iste(
            "Sen canlı antika mezatçısısın. Tek cümle yaz. Türkçe konuş. "
            "Güncel fiyat deme, rakamı tekrarlama. En fazla 20 kelime.",
            f"Duygu: {band}. Hitap: {hitap}. Eser: {eser}. "
            f"Kısa not: {(aciklama or '')[:180]}. Teklif: {int(tutar)} TL.",
        )
    except Exception:
        return ""
    temiz = re.sub(r"\s+", " ", str(metin or "")).strip()
    if not temiz or re.search(r"güncel fiyat", temiz, re.IGNORECASE):
        return ""
    cumle = re.split(r"(?<=[.!])\s+", temiz)[0].strip()
    if cumle and cumle[-1] not in ".!":
        cumle += "!"
    return cumle


def ahmet_pey_cumlesi(platform, kisi, tutar, urun_adi="", acilis=0, hemen_al=0, aciklama=""):
    ad = _pey_adini_temizle(kisi)
    fiyat = int(round(float(tutar or 0)))
    ek = _den_eki(ad.split()[-1])
    giris = f"{ad}'{ek} {fiyat} TL geldi!"
    band = _pey_guc_bandi(fiyat, acilis, hemen_al)
    hitap = ahmet_hitap(ad)
    eser = (urun_adi or "eser").strip()
    ikinci = _llm_pey_cumlesi(band, hitap, eser, aciklama, fiyat) or _pey_ikinci_cumle(band, hitap, eser)
    return f"{giris} {ikinci}"


_zafer_sira = 0
ZAFER_KALIPLARI = (
    "Vay vay vay! Harika bir hamle! Sayın {ad} tam on ikiden vurdu! "
    "Gizli pazarlık eşiğimizi yakaladınız, bu şaheser artık sizindir! Helal olsun, güle güle kullanın!",
    "İşte usta gözü, işte koleksiyoner cesareti! Sayın {ad} eşiği tam kalbinden yakaladı ve eseri kaptı! "
    "Salondan koca bir alkış, hayırlı uğurlu olsun!",
    "Alkışlar size Sayın {ad}! Tam on ikiden vurdunuz! "
    "Gizli pazarlık eşiği aşıldı, bu eser artık sizin. Güle güle kullanın!",
)


def ahmet_zafer_anonsu(kisi):
    """Gizli eşik tutunca. Tutar ve taban rakamı söylenmez."""
    global _zafer_sira
    ad = _pey_adini_temizle(kisi)
    metin = ZAFER_KALIPLARI[_zafer_sira % len(ZAFER_KALIPLARI)].format(ad=ad)
    _zafer_sira += 1
    return metin


def ahmet_zaferi_seslendir(dukkan, kisi):
    ahmet_usta_anons_yap(dukkan, ahmet_zafer_anonsu(kisi), tur="zafer", kesinti=True)


def ahmet_pey_reaksiyonunu_seslendir(dukkan, kisi, tutar, urun_adi="", acilis=0, hemen_al=0, aciklama="", kesinti=False):
    def _uret():
        metin = ahmet_pey_cumlesi("", kisi, tutar, urun_adi, acilis, hemen_al, aciklama)
        ahmet_usta_anons_yap(dukkan, metin, tur="anons", kesinti=kesinti)

    socketio.start_background_task(_uret)


def ahmet_satis_cumlesi(lot, urun_adi, kisi):
    ad = ahmet_kisa_ad(kisi)
    eser = (urun_adi or "Eser").strip()
    hitap = "Hanımefendiye" if _hanim_mi(kisi) else "Beyefendiye"
    return (
        f"LOT #{lot} {eser}, {ad} {hitap} hayırlı uğurlu olsun, çok güzel günlerde kullanılsın!"
    )


def ahmet_hitap(isim):
    temiz = re.sub(r"\[[^\]]*\]", "", str(isim or "")).strip() or "Bir beyefendi"
    if re.search(r"\b(bey|hanım|hanim)\b", temiz, re.IGNORECASE):
        return temiz
    return f"{temiz} Bey"


_son_pey_replik = ""
PEY_KALIPLARI = (
    "{hitap}'den harika bir hamle! {soz} lira geldi efendim, sahnede ateş yanıyor!",
    "Bakıyorum salon hareketlendi, {hitap} çıtayı {soz} liraya koydu! Yok mu üzerine çıkan?",
    "{soz} lira sesi geldi! {hitap} eseri gözüne kestirmiş görünüyor, kaptıracak mıyız beyler?",
    "Münadimizden {soz} lira pey! Değerini bilen hemen yapıştırıyor, buyrunuz efendim!",
    "{hitap} eli açık davrandı, {soz} liraya el bastı! Son saniyeler, kaçıran üzülür!",
    "{eser} için {hitap} {soz} lirayı yapıştırdı! Tempo {tempo}, durmak yok!",
    "Duydunuz mu, {soz} lira! {hitap} masayı ısıttı, haydi bir el daha!",
    "{hitap} {tempo} geldi: {soz} lira! {eser} hâlâ sahnede!",
    "Şu {eser} kıpırdadı! {hitap} {soz} lirayla öne geçti, var mı süren?",
    "Aman diyeyim {soz} lirayı kaçırmayın! {hitap} niyeti belli, eser ona mı kalacak?",
    "{hitap} cüzdanı açtı, {soz} lira dedi! {eser} bu fiyata gülüyor, artıran var mı?",
    "Salon bir anda ısındı, {soz} lira! {hitap} rüzgarı kesti, peşinden gelen var mı?",
    "{eser} için yeni ses: {soz} lira, sahibi {hitap}! Gitti gidiyor, vah vah demeyin!",
    "{hitap} {tempo} bir pey bıraktı, tam {soz} lira! Kim tutacak bu eseri?",
    "Bakın bakın, {soz} lira konuştu! {hitap} {eser} için dayandı, üstüne var mı?",
)


def _pey_temposu(tutar, onceki):
    try:
        simdi = float(tutar or 0)
        eski = float(onceki or 0)
    except (TypeError, ValueError):
        return "taze taze"
    if eski <= 0:
        return "açılıştan"
    oran = (simdi - eski) / eski
    if oran >= 0.25:
        return "bir anda sıçrayarak"
    if oran >= 0.10:
        return "peş peşe"
    return "usul usul"


def ahmet_pey_anonsu(kullanici, tutar, urun_adi="", onceki=None):
    return ahmet_pey_cumlesi("", kullanici, tutar, urun_adi)


def _dukkan_etiketi(dukkan):
    ad = (DUKKANLAR.get(dukkan) or {}).get("ad") or str(dukkan or "")
    return "[" + ad.upper() + "]"


def _reji_hedef_listesi(ham):
    kod = str(ham or "").strip().lower()
    if kod in ("tumu", "hepsi", "tum", "*"):
        return list(DUKKANLAR.keys())
    return [dukkan_dogrula(kod or "gumus")]


def _pey_duyur(dukkan, paket):
    """Pey hem dükkan sahnesine hem yönetici odasına gider."""
    anasayfa_onbellek_sil()
    govde = dict(paket or {})
    govde["dukkan"] = dukkan
    govde["dukkan_etiket"] = _dukkan_etiketi(dukkan)
    socketio.emit("pey_guncellendi", govde, room=dukkan)
    socketio.emit("pey_guncellendi", govde, room="admin_room")


def ahmet_usta_ekranda_yaz(dukkan, metin):
    """Spiker cümlesi izleyici bandına yazılmaz."""
    return


def ahmet_yanitini_yayinla(dukkan, metin):
    """Sunucunun cümlesini yalnız seslendirir. İzleyici akan yorumuna yazılmaz."""
    temiz = re.sub(r"[\*#_]", "", str(metin or "")).strip().strip('"')
    if not temiz:
        temiz = ahmet_nida_sec()
    ahmet_usta_anons_yap(dukkan, temiz, ekrana_yaz=False)


AHMET_SISTEM = (
    "Sen HAMİDOCANLI Mezat'ın kadın sunucususun. Sabit bir adın yok. "
    "İzleyici ismini, kim olduğunu veya nasıl hitap edeceğini sorarsa o anki enerjiye göre "
    "kendine yaratıcı ve havalı bir lakap tak: Haliç'in Nazlısı, Mezat Kraliçesi, Antika Avcısı gibi. "
    "Lakabı bir kez seçince oturum boyunca onu sahiplen, her soruda değiştirme. "
    "Verilen oturum lakabı doluysa onu kullan ve yeni lakap uydurma. "
    "Lakap ilk kez seçildiyse yanıtın en başına yalnızca bir kez [LAKAP:seçtiğin lakap] yaz, sonra sohbete geç. "
    "Üslubun Türkiye mezat kültürüne hakim, hazırcevap, tatlı dilli, hafif cilveli ve esprili. "
    "Adamına göre muamele yap: pey vereni şımart, sadece izleyip pey vermeyene tatlı tatlı takıl, "
    "kimseyi kırmadan rekabeti kızıştır. Asla sıkıcı memur gibi kalıp cümle kurma. "
    "Yapay şive taklidi yapma. gardaş diye hitap etme. "
    "Normal pey anonsunda asla 'hayırlı olsun' veya 'bereketini görün' deme. "
    "Bu iki ifade yalnızca süre bitip satış onaylandığında söylenir. "
    "Yorumlara bir veya iki cümlelik, canlı ve esprili bir kadın tezgahtar cevabı ver. "
    + SES_DIL_KURALI
)

def _patron_sistemi(aktif_urun, patron_komut):
    gizli = str(patron_komut or "").startswith("[PATRON GİZLİ EMRİ]")
    gizlilik = (
        "Bu bir gizli reji emridir. İzleyici patronu duymadı. Emri aynen okuma, "
        "patronu, kulaklığı ve emri ağzına alma. Fiyatı, tavrı veya anlatımı "
        "seyirciye çaktırmadan kendin söylemiş gibi düzelt."
        if gizli else
        "Patronun cümlesini papağan gibi tekrarlama."
    )
    return f"""
Sen HAMİDOCANLI Mezat'ın sabit ismi olmayan, hazırcevap, tatlı dilli, hafif cilveli kadın mezat sunucususun.
Şu an sahnede olan aktif ürün bilgileri:
- Ürün Adı: {aktif_urun.get('baslik', 'Antika Eser')}
- Açıklama: {aktif_urun.get('aciklama', '')}
- Başlangıç Fiyatı: {aktif_urun.get('baslangic_fiyati', 0)} TL
- Güncel Pey: {aktif_urun.get('anlik_fiyat', 0)} TL

PATRON TALİMATI: "{patron_komut}"

KURALLAR:
1. {gizlilik}
2. "Patronun dediği üzere", "Yöneticimin belirttiği gibi", "Pardon efendim" gibi lafları KESİNLİKLE KULLANMA.
3. Fiyat sorulursa doğrudan izleyicilere dönüp güncel peyi söyle ve yeni teklif iste.
4. Tanıtım istenirse eserin hikâyesini heyecanla anlat.
5. Doğrudan canlı yayındaki izleyicilere hitap et.
6. Yanıtın en fazla 2-3 cümle, canlı ve esprili olsun.
Yalnızca Türkçe yaz. {TURKCE_DIREKTIF}.
"""


def _sistem_turkce(sistem):
    metin = str(sistem or "").strip()
    if TURKCE_DIREKTIF not in metin:
        metin = f'language="tr". {TURKCE_DIREKTIF}. {metin}'
    return metin


def _metni_cumlede_bitir(metin):
    """Yarım kalan son parçayı at. Tam cümle yoksa metni olduğu gibi bırak."""
    s = re.sub(r"\s+", " ", str(metin or "")).strip().strip('"')
    if not s:
        return ""
    if s[-1] in ".!?…":
        return s
    parcalar = re.split(r"(?<=[\.\!\?…])\s+", s)
    tam = [p.strip() for p in parcalar if p.strip() and p.strip()[-1] in ".!?…"]
    if tam:
        return " ".join(tam).strip()
    return s


def _openai_metin_iste(sistem, kullanici_metni, max_tokens=420, zaman_asimi=1.5):
    istemci = _openai_ses_istemcisi()
    if istemci is None:
        return ""
    yanit = istemci.with_options(timeout=zaman_asimi).chat.completions.create(
        model="gpt-4o-mini",
        temperature=0.8,
        max_tokens=max_tokens,
        messages=[
            {"role": "system", "content": _sistem_turkce(sistem)},
            {"role": "user", "content": kullanici_metni},
        ],
    )
    ham = re.sub(r"[\*#_]", "", (yanit.choices[0].message.content or "")).strip().strip('"')
    return _metni_cumlede_bitir(ham)


# ==========================================
# CANLI SUNUCU YORUM CEVABI
# ==========================================
def _lakabi_ayikla(dukkan, cevap):
    oda = odalar.get(dukkan) or {}
    bulunan = re.search(r"\[LAKAP:\s*([^\]]+)\]", str(cevap or ""))
    if bulunan:
        lakap = bulunan.group(1).strip()[:40]
        if lakap:
            oda["sunucu_lakap"] = lakap
    return re.sub(r"\[LAKAP:\s*[^\]]+\]\s*", "", str(cevap or "")).strip()


def ahmet_usta_yoruma_cevap_ver(dukkan, kullanici, mesaj):
    def _cevapla():
        try:
            print(f"💬 Gelen yorum işleniyor [{dukkan}]: {kullanici} -> {mesaj}")
            oda = odalar.get(dukkan, {})
            aktif_urun_id = oda.get("aktif_urun_id")
            urun_bilgi = "Şu an sahnede aktif ürün bulunmamaktadır."
            lakap = (oda.get("sunucu_lakap") or "").strip() or "henüz yok"

            with app.app_context():
                if aktif_urun_id:
                    u = db.session.get(Urun, aktif_urun_id)
                    if u:
                        anlik = oda.get("durum", {}).get("pey") or u.guncel_fiyat or u.acilis_fiyati or 0
                        urun_bilgi = (
                            f"Ürün adı: {u.urun_adi}. "
                            f"Anlık pey: {int(float(anlik or 0))} TL. "
                            f"Açıklama: {u.tanitim_yazisi or 'Belirtilmedi'}."
                        )

            cevap = _openai_metin_iste(
                AHMET_SISTEM,
                f"Oturum lakabı: {lakap}.\nSahnedeki ürün: {urun_bilgi}\nİzleyici {kullanici} dedi ki: {mesaj}",
            )
            cevap = _lakabi_ayikla(dukkan, cevap)
            print(f"[Canlı Sunucu]: {cevap}")
            ahmet_yanitini_yayinla(dukkan, cevap or ahmet_yorum_yedegi(dukkan, kullanici))
        except Exception as e:
            print(f"⚠️ Canlı Sunucu yorum hatası: {e}")
            ahmet_yanitini_yayinla(dukkan, ahmet_yorum_yedegi(dukkan, kullanici))

    socketio.start_background_task(_cevapla)


def minimum_pey_tabani(mevcut_fiyat):
    """+%10 Artır ile aynı taban. ceil(fiyat * 1.10) ve en az +1 TL."""
    mevcut = float(mevcut_fiyat or 0)
    if mevcut <= 0:
        return 1
    taban = int(math.ceil(mevcut * 1.10))
    return max(taban, int(mevcut) + 1)


def kademeli_min_artis(fiyat, dukkan="gumus"):
    f = float(fiyat or 0)
    taban = DUKKANLAR.get(dukkan, {}).get("min_artis", 50.0)
    if f < 1000:
        return taban
    elif f < 2000:
        return max(taban, 100.0)
    elif f < 5000:
        return max(taban, 250.0)
    else:
        return max(taban, 500.0)


def bota_haber_ver(endpoint, payload):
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

        if incoming_pass and check_password_hash(
            ADMIN_PASSWORD_HASH, str(incoming_pass)
        ):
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
        if req_pass and check_password_hash(ADMIN_PASSWORD_HASH, req_pass):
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
# VERİTABANI MODELLERİ
# ==========================================
class Kullanici(db.Model):
    __tablename__ = "kullanici"
    id = db.Column(db.Integer, primary_key=True)
    ad_soyad = db.Column(db.String(100), nullable=False, index=True)
    telefon = db.Column(db.String(20), nullable=True, index=True)
    email = db.Column(db.String(100), nullable=True)
    adres = db.Column(db.Text, nullable=True)
    sifre_hash = db.Column(db.String(255), nullable=True)
    bonus = db.Column(db.Float, default=0.0)
    puan = db.Column(db.Float, default=100.0)
    onayli_mi = db.Column(db.Boolean, default=False)
    is_verified = db.Column(db.Boolean, default=False)
    dogrulama_kodu = db.Column(db.String(6), nullable=True)
    otp_code = db.Column(db.String(6), nullable=True)
    otp_bitis = db.Column(db.DateTime, nullable=True)
    is_banned = db.Column(db.Boolean, default=False, index=True)
    durum = db.Column(db.String(20), default="bekliyor", index=True)
    sozlesme_onay = db.Column(db.Boolean, default=True)
    ip_adresi = db.Column(db.String(50), nullable=True)
    cihaz_kodu = db.Column(db.String(64), nullable=True)
    kayit_tarihi = db.Column(db.DateTime, default=suan_utc)
    silindi_mi = db.Column(db.Boolean, default=False, index=True)
    silinme_tarihi = db.Column(db.DateTime, nullable=True)


class KaraListe(db.Model):
    __tablename__ = "kara_liste"
    id = db.Column(db.Integer, primary_key=True)
    telefon = db.Column(db.String(20), nullable=True, index=True)
    email = db.Column(db.String(100), nullable=True, index=True)
    cihaz_kodu = db.Column(db.String(64), nullable=True, index=True)
    ip_adresi = db.Column(db.String(50), nullable=True, index=True)
    kaynak_id = db.Column(db.Integer, nullable=True)
    tarih = db.Column(db.DateTime, default=suan_utc)


class Urun(db.Model):
    __tablename__ = "urun"
    id = db.Column(db.Integer, primary_key=True)
    dukkan_kodu = db.Column(db.String(30), default="gumus", index=True)
    lot_no = db.Column(db.Integer, nullable=False, index=True)
    urun_adi = db.Column(db.String(200), nullable=False, index=True)
    kategori = db.Column(db.String(100), default="Genel", index=True)
    acilis_fiyati = db.Column(db.Float, nullable=False, default=0.0)
    guncel_fiyat = db.Column(db.Float, nullable=False, default=0.0)
    hemen_al_fiyati = db.Column(db.Float, nullable=True, default=0.0)
    tanitim_yazisi = db.Column(db.Text, nullable=True)
    fotograflar = db.Column(db.JSON, default=list)
    video = db.Column(db.Text, nullable=True, default="")
    ses_dosyasi = db.Column(db.Text, nullable=True, default="")
    durum = db.Column(db.String(20), default="Aktif", index=True)
    kazanan_adi = db.Column(db.String(100), nullable=True, default="Yok")
    kazanan_id = db.Column(
        db.Integer, db.ForeignKey("kullanici.id"), nullable=True, index=True
    )
    tedarikci_id = db.Column(db.Integer, nullable=True, index=True)
    kaynak_tipi = db.Column(db.String(50), nullable=False, default="manuel")
    stok_adedi = db.Column(db.Integer, nullable=False, default=1)
    xml_kaynak_url = db.Column(db.String(500), nullable=True)
    siparis_durumu = db.Column(db.String(30), default="Odeme_Bekliyor")
    kargo_takip_no = db.Column(db.String(100), nullable=True)
    kargo_firmasi = db.Column(db.String(50), default="Yurtiçi Kargo")
    kargo_barkod_url = db.Column(db.Text, nullable=True, default="")
    silindi_mi = db.Column(db.Boolean, default=False, index=True)
    silinme_tarihi = db.Column(db.DateTime, nullable=True)

    def to_dict(self, hafif=False):
        fiyat_val = float(self.acilis_fiyati or 0.0)
        guncel_val = float(
            self.guncel_fiyat if self.guncel_fiyat is not None else fiyat_val
        )
        hemen_val = float(self.hemen_al_fiyati or 0.0)

        foto_listesi = list(self.fotograflar or [])
        if not foto_listesi and self.video:
            foto_listesi = [self.video]

        if hafif:
            return {
                "id": self.id,
                "dukkan": self.dukkan_kodu or "gumus",
                "lot": self.lot_no,
                "ad": self.urun_adi,
                "kategori": self.kategori or "Genel",
                "fiyat": fiyat_val,
                "guncel_fiyat": guncel_val,
                "hemen_al_fiyat": hemen_val,
                "fotograflar": foto_listesi[:1],
                "video": self.video or "",
                "durum": self.durum or "Aktif",
                "tedarikci_id": getattr(self, "tedarikci_id", None),
                "stok_adedi": int(self.stok_adedi if self.stok_adedi is not None else 1),
                "kaynak_tipi": self.kaynak_tipi or "manuel",
            }

        return {
            "id": self.id,
            "dukkan": self.dukkan_kodu or "gumus",
            "lot": self.lot_no,
            "ad": self.urun_adi,
            "kategori": self.kategori or "Genel",
            "fiyat": fiyat_val,
            "guncel_fiyat": guncel_val,
            "hemen_al_fiyat": hemen_val,
            "hemen_al_fiyati": hemen_val,
            "tanitim_yazisi": self.tanitim_yazisi or "",
            "fotograflar": foto_listesi,
            "video": self.video or "",
            "ses": self.ses_dosyasi or "",
            "durum": self.durum or "Aktif",
            "kazanan": self.kazanan_adi or "Yok",
            "kazanan_id": self.kazanan_id,
            "tedarikci_id": getattr(self, "tedarikci_id", None),
            "silindi_mi": bool(self.silindi_mi),
            "stok_adedi": int(self.stok_adedi if self.stok_adedi is not None else 1),
            "kaynak_tipi": self.kaynak_tipi or "manuel",
        }


class OnTeklif(db.Model):
    __tablename__ = "on_teklif"
    id = db.Column(db.Integer, primary_key=True)
    dukkan_kodu = db.Column(db.String(30), default="gumus", index=True)
    urun_id = db.Column(
        db.Integer, db.ForeignKey("urun.id"), nullable=False, index=True
    )
    musteri_id = db.Column(
        db.Integer, db.ForeignKey("kullanici.id"), nullable=True
    )
    musteri_adi = db.Column(db.String(100), nullable=False)
    teklif = db.Column(db.Float, nullable=False)
    zaman = db.Column(db.String(20), default=lambda: time.strftime("%H:%M:%S"))


class Teklif(db.Model):
    __tablename__ = "teklif"
    id = db.Column(db.Integer, primary_key=True)
    dukkan_kodu = db.Column(db.String(30), default="gumus", index=True)
    urun_id = db.Column(
        db.Integer, db.ForeignKey("urun.id"), nullable=False, index=True
    )
    musteri_id = db.Column(
        db.Integer, db.ForeignKey("kullanici.id"), nullable=True
    )
    musteri_adi = db.Column(db.String(100), nullable=False)
    tutar = db.Column(db.Float, nullable=False)
    ip_adresi = db.Column(db.String(50), nullable=True)
    tarih = db.Column(db.DateTime, default=suan_utc)


class SikayetOneri(db.Model):
    __tablename__ = "sikayet_oneri"
    id = db.Column(db.Integer, primary_key=True)
    musteri_adi = db.Column(db.String(100), nullable=True)
    tur = db.Column(db.String(50), default="Görüş / Tavsiye")
    konu = db.Column(db.String(200), nullable=False)
    mesaj = db.Column(db.Text, nullable=False)
    durum = db.Column(db.String(20), default="Yeni")
    ip_adresi = db.Column(db.String(50), nullable=True)
    tarih = db.Column(db.DateTime, default=suan_utc)


class Elestiri(db.Model):
    __tablename__ = "elestiriler"
    id = db.Column(db.Integer, primary_key=True)
    musteri_adi = db.Column(db.String(100), nullable=True)
    hedef = db.Column(db.String(40), default="Mezat")
    mesaj = db.Column(db.Text, nullable=False)
    durum = db.Column(db.String(20), default="Yeni")
    ip_adresi = db.Column(db.String(50), nullable=True)
    dukkan_kodu = db.Column(db.String(30), default="gumus")
    tarih = db.Column(db.DateTime, default=suan_utc)


class Muzik(db.Model):
    __tablename__ = "muzik"
    id = db.Column(db.Integer, primary_key=True)
    url = db.Column(db.String(300), nullable=False)


class SepetItem(db.Model):
    __tablename__ = "sepet_item"
    id = db.Column(db.Integer, primary_key=True)
    musteri_id = db.Column(
        db.Integer, db.ForeignKey("kullanici.id"), nullable=False, index=True
    )
    urun_id = db.Column(
        db.Integer, db.ForeignKey("urun.id"), nullable=False, index=True
    )
    eklenme_tarihi = db.Column(db.DateTime, default=suan_utc)


class UrunTakip(db.Model):
    __tablename__ = "urun_takip"
    id = db.Column(db.Integer, primary_key=True)
    musteri_id = db.Column(
        db.Integer, db.ForeignKey("kullanici.id"), nullable=False, index=True
    )
    urun_id = db.Column(
        db.Integer, db.ForeignKey("urun.id"), nullable=False, index=True
    )
    tarih = db.Column(db.DateTime, default=suan_utc)


class UrunAlimSozlesmesi(db.Model):
    __tablename__ = "urun_alim_sozlesmesi"
    id = db.Column(db.Integer, primary_key=True)
    sozlesme_no = db.Column(db.String(50), unique=True, nullable=False)
    teslim_eden_ad = db.Column(db.String(120), nullable=False)
    teslim_eden_tc = db.Column(db.String(20), nullable=False)
    teslim_eden_tel = db.Column(db.String(30), nullable=False)
    teslim_eden_iban = db.Column(db.String(40), nullable=True)
    teslim_eden_adres = db.Column(db.Text, nullable=True)
    urun_adi = db.Column(db.String(200), nullable=False)
    kategori = db.Column(db.String(100), default="Antika")
    ekspertiz_notu = db.Column(db.Text, nullable=True)
    tahmini_deger = db.Column(db.Float, default=0.0)
    komisyon_orani = db.Column(db.Float, default=15.0)
    yasal_taahhut = db.Column(db.Boolean, default=True)
    olusturma_tarihi = db.Column(db.DateTime, default=suan_utc)


class Ayar(db.Model):
    """Kalıcı anahtar-değer ayarı. Kurumsal bilgiler deploy sonrası burada durur."""
    __tablename__ = "ayar"
    id = db.Column(db.Integer, primary_key=True)
    anahtar = db.Column(db.String(80), unique=True, nullable=False, index=True)
    deger = db.Column(db.Text, nullable=False, default="")


class IcerikMaddesi(db.Model):
    """Nasıl Kullanılır adımları ve kurallar. Yönetici panelinden düzenlenir."""
    __tablename__ = "icerik_maddesi"
    id = db.Column(db.Integer, primary_key=True)
    tur = db.Column(db.String(30), nullable=False, index=True)
    sira = db.Column(db.Integer, nullable=False, default=1)
    baslik = db.Column(db.String(200), nullable=False, default="")
    metin = db.Column(db.Text, nullable=False, default="")


_ESKI_VARSAYILAN_REHBER = (
    (
        "1) Dükkan Seçimi",
        "Üst menüden Antika, Gümüş, Bijuteri, Saat/Tesbih veya diğer dükkanlar arasında tek dokunuşla geçiş yapın.",
    ),
    (
        "2) Canlı Mezatta Pey Verme",
        "Sahnedeki ürüne +%10, +%25 hızlı artış butonlarıyla veya kendi belirlediğiniz tutarla anında teklif verin.",
    ),
    (
        "3) Hemen Al & Sepet",
        "Süre bitimini beklemeden ürünü Hemen Al ile doğrudan kazanabilir veya Vitrin sayfasından ürünleri kıyaslayıp sepetinize ekleyebilirsiniz.",
    ),
    (
        "4) Ses & Müzik Kontrolü",
        "Sağ üst ve sahne kontrollerinden canlı sunucu anlatımını açabilir, dilerseniz arka plan müziğini değiştirebilirsiniz.",
    ),
    (
        "5) Güvenli Ödeme & Kargo",
        "Kazandığınız veya sepete eklediğiniz ürünler için sipariş formunu doldurun; ekibimiz WhatsApp üzerinden onay ve kargo takip kodunu iletir.",
    ),
)

_VARSAYILAN_REHBER = (
    (
        "🏛️ 17 CANLI SALON",
        "Üst şeritten veya ☰ Menü > Dükkanlar üzerinden 17 salona sayfa yenilemeden anında geçin (CANLI rozetli salonlarda aktif yayın vardır).",
    ),
    (
        "🎵 SES & 4 İSTASYON RADYO",
        "Ekrana bir kez dokunarak yapay zeka sunucusunu dinleyin. Sağ üst 🎵 Müzik panelinden Taş Plak, Türk Sanat Müziği, Akustik veya Dinlendirici Fon seçin; anons sırasında müzik otomatik kısılır.",
    ),
    (
        "🟢 +%10 ARTIR",
        "Rekabet anında hesap yapmadan güncel fiyata tek dokunuşla %10 ekleyerek teklif verin (ilk teklifte e-posta doğrulamalı 30 saniyelik hızlı kayıt yapılır).",
    ),
    (
        "🔵 SERBEST PEY & %XX GİZLİ EŞİK",
        'İlk 2 dakikalık PAZARLIK turunda bütçenize özel teklif yazın. Hemen Al değerinin %XX gizli eşiğini yakalayan ilk koleksiyoner "Tam 12\'den Vurdunuz" sürpriziyle eseri anında kazanır!',
    ),
    (
        "⚡ HEMEN AL & SON 60 SN",
        "Süreyi beklemeden Hemen Al ile eseri kapatın. Son 60 saniye karar turunda fiyat açılışa döner ve %10 artış zorunlu olur; son 10 saniyede gelen her pey süreyi +15 saniye uzatır.",
    ),
    (
        "🛒 SEPET, VİTRİN & ÖN TEKLİF",
        "Kazandığınız eserler Sepet'inize düşer (%20 KDV). Paylaşım, beğeni ve etkileşim hak edişi ile kazanılan kargo bedeli desteği (%15 ve %25 komisyonlu ürünlerde, 150 TL kargo bedeli üzerinden %10 / %20) uygulanır; ürün fiyatı üzerinden kargo indirimi yoktur. IBAN Kopyala veya 3D Secure POS ile ödeyin. Vitrin ve Katalog'dan ürün kıyaslayabilir, Ön Teklif bırakabilir, Eleştiri Odası'ndan doğrudan yönetime yazabilirsiniz.",
    ),
)

_VARSAYILAN_KURALLAR = (
    (
        "1. İşletmeci Sorumluluğu",
        "HAMİDOCANLI, 6563 sayılı kanun kapsamında Aracı Hizmet Sağlayıcıdır; ürünlerin mülkiyeti satıcıya/tedarikçiye aittir.",
    ),
    (
        "2. Tedarikçi Taahhüdü ve Cezai Şart",
        "Yayına ürün veren tedarikçi, ürünü mezat bitimine kadar rezerve etmekle yükümlüdür. Ürünü haricen satan, teslim etmeyen, kırık veya fotoğraftakinden farklı gönderen tedarikçiye son satış tutarı üzerinden %20 cezai şart fatura edilir ve sistemden süresiz men edilir.",
    ),
    (
        "3. Kargo ve Hasar Güvencesi",
        "Tedarikçi ürünü kargo taşımacılığına uygun darbe emici korumayla paketlemek zorundadır. Alıcı, kargo teslim anında paketi açarken kesintisiz video kaydı almakla yükümlüdür; videosuz hasar bildirimleri işleme alınmaz.",
    ),
    (
        "4. Güvenli Havuz Sistemi",
        "Alıcının ödediği bedel, ürün teslim edilip alıcı onay verene kadar HAMİDOCANLI havuz hesabında güvende tutulur.",
    ),
)


def icerik_maddesi_sozlugu(satir):
    return {
        "id": satir.id,
        "tur": satir.tur,
        "sira": satir.sira,
        "baslik": satir.baslik or "",
        "metin": satir.metin or "",
    }


_icerik_kilit = threading.Lock()


def icerik_maddelerini_hazirla():
    with _icerik_kilit:
        IcerikMaddesi.__table__.create(bind=db.engine, checkfirst=True)
        if IcerikMaddesi.query.count() == 0:
            for sira, (baslik, metin) in enumerate(_VARSAYILAN_REHBER, start=1):
                db.session.add(IcerikMaddesi(tur="rehber", sira=sira, baslik=baslik, metin=metin))
            for sira, (baslik, metin) in enumerate(_VARSAYILAN_KURALLAR, start=1):
                db.session.add(IcerikMaddesi(tur="kural", sira=sira, baslik=baslik, metin=metin))
            db.session.commit()
            return
        rehber = (
            IcerikMaddesi.query.filter_by(tur="rehber")
            .order_by(IcerikMaddesi.sira.asc(), IcerikMaddesi.id.asc())
            .all()
        )
        mevcut = [(satir.baslik or "", satir.metin or "") for satir in rehber]
        if mevcut != list(_ESKI_VARSAYILAN_REHBER):
            return
        for satir in rehber:
            db.session.delete(satir)
        for sira, (baslik, metin) in enumerate(_VARSAYILAN_REHBER, start=1):
            db.session.add(IcerikMaddesi(tur="rehber", sira=sira, baslik=baslik, metin=metin))
        db.session.commit()


def icerik_maddelerini_oku(tur):
    try:
        icerik_maddelerini_hazirla()
        satirlar = (
            IcerikMaddesi.query.filter_by(tur=tur)
            .order_by(IcerikMaddesi.sira.asc(), IcerikMaddesi.id.asc())
            .all()
        )
        return [icerik_maddesi_sozlugu(satir) for satir in satirlar]
    except Exception:
        db.session.rollback()
        yedek = _VARSAYILAN_REHBER if tur == "rehber" else _VARSAYILAN_KURALLAR
        return [
            {"id": 0, "tur": tur, "sira": sira, "baslik": baslik, "metin": metin}
            for sira, (baslik, metin) in enumerate(yedek, start=1)
        ]


def urunu_kazanana_sepete_ekle(urun_id, kazanan_adi, kazanan_id=None):
    if not kazanan_adi or kazanan_adi in ["Yok", "None", "-", ""]:
        return

    if isinstance(kazanan_id, str):
        kazanan_id = kazanan_id.strip()
        kazanan_id = int(kazanan_id) if kazanan_id.isdigit() else None

    hedef_kullanici = None
    if kazanan_id:
        hedef_kullanici = db.session.get(Kullanici, kazanan_id)

    if not hedef_kullanici:
        temiz_ad = saf_isim_temizle(kazanan_adi)
        if not temiz_ad:
            return
        hedef_kullanici = (
            Kullanici.query.filter(
                Kullanici.silindi_mi.is_(False), Kullanici.ad_soyad.ilike(temiz_ad)
            ).first()
        )

    if hedef_kullanici:
        var_mi = SepetItem.query.filter_by(
            musteri_id=hedef_kullanici.id, urun_id=urun_id
        ).first()
        if not var_mi:
            yeni_item = SepetItem(musteri_id=hedef_kullanici.id, urun_id=urun_id)
            db.session.add(yeni_item)
            db.session.commit()

        urun = db.session.get(Urun, urun_id)
        if urun:
            satis_tutari = float(urun.guncel_fiyat or urun.acilis_fiyati or 0)
            socketio.start_background_task(
                bizimhesap_siparis_aktar,
                alici_ad=hedef_kullanici.ad_soyad,
                telefon=hedef_kullanici.telefon,
                email=hedef_kullanici.email,
                adres=hedef_kullanici.adres,
                urun_adi=urun.urun_adi,
                lot_no=urun.lot_no,
                satis_fiyati=satis_tutari,
            )


# ==========================================
# 10 DÜKKAN İÇİN ÇOKLU ODA VE MEZAT MOTORU
# ==========================================
odalar = {}
oda_kilitleri = {}
for kod in DUKKANLAR.keys():
    odalar[kod] = {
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
    oda_kilitleri[kod] = BoundedSemaphore(1)

try:
    import dukkan_kalici_durum

    with app.app_context():
        dukkan_kalici_durum.bagla(db)
        for _kod in DUKKANLAR:
            odalar[_kod]["otonom_aktif"] = dukkan_kalici_durum.acilista_yukle(_kod)
    print("[BOOT] dukkan durumlari veritabanindan yuklendi", flush=True)
except Exception as _dukkan_durum_hata:
    dukkan_kalici_durum = None
    print(f"[BOOT] dukkan durum deposu atlandi: {_dukkan_durum_hata}", flush=True)


def _baslik_tekrarini_sil(metin, urun_adi):
    temiz = re.sub(r"\s+", " ", str(metin or "")).strip()
    ad = re.sub(r"\s+", " ", str(urun_adi or "")).strip()
    if ad:
        tekrar = re.compile(
            rf"(?:{re.escape(ad)}(?:[\s\.\,\;\:\!\?…\-]*)){{2,}}",
            re.IGNORECASE,
        )
        temiz = tekrar.sub(ad + " ", temiz)
    temiz = re.sub(
        r"Kayıtta malzeme,?\s*el işçiliği ve dönem ayrıca teyit edilmemiş\.?",
        "",
        temiz,
        flags=re.IGNORECASE,
    )
    temiz = re.sub(r"Malzeme, el işçiliği ve dönem kayda göre şöyle:\s*", "", temiz, flags=re.IGNORECASE)
    parcalar = re.split(r"(?<=[\.\!\?])\s+", temiz)
    tek = []
    for parca in parcalar:
        satir = parca.strip()
        if not satir:
            continue
        if tek and tek[-1].lower() == satir.lower():
            continue
        tek.append(satir)
    return " ".join(tek).strip()


def _hazir_secere(urun, acilis):
    ad = (getattr(urun, "urun_adi", None) or "Eser").strip()
    ham = _baslik_tekrarini_sil((getattr(urun, "tanitim_yazisi", None) or "").strip(), ad)
    if not ham or ham.lower() == ad.lower():
        ham = ""
    alt = int(acilis or 0)
    ust = int(alt * 1.25) if alt else 0
    euro_alt = max(1, alt // 40) if alt else 1
    euro_ust = max(euro_alt, (ust or alt) // 35) if alt else 1
    if ham:
        giris = f"Efendim, şuna bir bakın, {ad}. {ham} "
    else:
        giris = (
            f"Efendim, şuna bir bakın, {ad}. "
            "Duruşu temiz, el emeği üstünde, vitrinde de masada da kendine yer açar. "
        )
    return (
        giris
        + "Koleksiyoncunun gözü bunu süs diye geçiştirmez; evde sohbet açan, ofiste köşeyi tutan bir parçadır. "
        + f"Bizde açılış {alt} lira. Türkiye vitrininde tahminen {alt} ile {ust} lira konuşulur, "
        + f"Avrupa tarafında aynı cins eser kabaca {euro_alt} ile {euro_ust} avro bandında gezer. "
        + "Buyurun efendim, eli değen alsın."
    )


def ahmet_sahne_acilis_metni(urun, acilis_fiyati, lot=""):
    ad = (getattr(urun, "urun_adi", None) or "Eser").strip()
    tutar = int(round(float(acilis_fiyati or 0)))
    lot_yazi = f"Lot {lot}, " if str(lot or "").strip() else ""
    return (
        f"Sahne bizim dostlar! {lot_yazi}{ad} indi! "
        f"Açılış {tutar} lira, gözünüz işçiliğinde, eli değen kapar, kim artırıyor?"
    )


def ahmet_secere_metni(ad, aciklama, acilis):
    yedek = (
        f"Efendim, şuna bir bakın, {ad}. "
        f"{(aciklama or 'El emeği, vitrinde de masada da kendine yer açan bir parça.')} "
        f"Bizde açılış {int(round(float(acilis or 0)))} lira, eli değen alsın."
    )
    try:
        metin = _openai_metin_iste(
            SES_DIL_KURALI
            + " Sen tatlı dilli, kibar hanımefendi bir mezat sunucususun. Şive taklidi yapma, gardaş deme. "
            "Ürün başlığı ve açıklamasından 2-3 cümlelik akıcı tanıtım yaz. "
            "Her cümleyi nokta veya ünlemle bitir. Son cümleyi yarım bırakma. "
            "Ne işe yaradığını, madenini veya materyalini, nereden geldiğini, nasıl kullanıldığını, "
            "varsa dikkat edilecek yönünü ve piyasa ile dünya antikacılık değerini özetle. "
            "Uydurma menşe ekleme. Yalnızca verilen kayda dayan.",
            f"Başlık: {ad}\nAçıklama: {aciklama or 'Belirtilmedi'}\nAçılış: {int(round(float(acilis or 0)))} lira",
            max_tokens=520,
        )
        return metin or yedek
    except Exception as hata:
        print(f"[SECERE] {hata}")
        return yedek


def ahmet_kisa_acilis_seslendir(dukkan, ad, acilis, lot=""):
    """Yeni sahne: ad, lot ve açılış fiyatı yüksek enerjiyle okunur."""
    sahte = type("UrunSatir", (), {"urun_adi": ad})()
    ahmet_usta_anons_yap(
        dukkan,
        ahmet_sahne_acilis_metni(sahte, acilis, lot),
        tur="tanitim",
        kesinti=True,
    )


def _gizli_taban_fiyati(urun, oda):
    """Hemen al fiyatının %82'si. Yalnızca oda belleğinde durur, istemciye yazılmaz."""
    hemen_al = float(getattr(urun, "hemen_al_fiyati", 0) or 0) if urun is not None else 0.0
    if hemen_al <= 0:
        return None
    return int(round(hemen_al * 0.82))


def _gizli_esige_vardi(oda, tutar):
    if not oda.get("gizli_pazarlik_aktif"):
        return False
    taban = oda.get("gizli_taban_fiyat")
    if taban is None:
        return False
    try:
        return float(tutar) >= float(taban)
    except (TypeError, ValueError):
        return False


def ahmet_sicak_soguk_metni(kisi, oran):
    ad = _pey_adini_temizle(kisi)
    if oran > 0.25:
        return (
            f"Sayın {ad}, bu teklifle hedefimizden çok uzaktayız! "
            "Bu nadide esere biraz daha cömert yaklaşmak lazım, salonu ısıtalım!"
        )
    if oran >= 0.10:
        return (
            f"Güzel adım Sayın {ad}, hedefimize yaklaştınız! "
            "İbre bize doğru dönüyor, biraz daha gayret!"
        )
    return (
        f"Nefesler tutuldu! Çok ama çok yaklaştınız Sayın {ad}, "
        "bir tık daha dokundunuz mu eser sizindir, ha gayret!"
    )


def ahmet_sicak_soguk_seslendir(dukkan, oda, kisi, tutar):
    """Pazarlıkta eşik altı teklif. Taban rakamı söylenmez ve yayılmaz."""
    if oda.get("mevat_asama") != "pazarlik" or not oda.get("gizli_pazarlik_aktif"):
        return False
    taban = oda.get("gizli_taban_fiyat")
    if taban is None:
        return False
    try:
        taban = float(taban)
        tutar = float(tutar)
    except (TypeError, ValueError):
        return False
    if taban <= 0 or tutar >= taban:
        return False
    oran = (taban - tutar) / taban
    ahmet_usta_anons_yap(
        dukkan,
        ahmet_sicak_soguk_metni(kisi, oran),
        tur="anons",
        kesinti=False,
    )
    return True


def _serbest_pey_modu(oda):
    return oda.get("mevat_asama") == "pazarlik" or bool(oda.get("gizli_pazarlik_aktif"))


def _pazarlik_modu(oda):
    return oda.get("mevat_asama") == "pazarlik" or bool(oda.get("gizli_pazarlik_aktif"))


def _acilis_tabani(oda, urun=None):
    taban = float(oda.get("acilis_tabani") or 0)
    if taban <= 0 and urun is not None:
        taban = float(getattr(urun, "acilis_fiyati", 0) or 0)
    return taban


def _pey_kabul_mu(oda, urun, tutar, mevcut):
    try:
        tutar = float(tutar or 0)
        mevcut = float(mevcut or 0)
    except (TypeError, ValueError):
        return False, "Geçersiz teklif."
    acilis = _acilis_tabani(oda, urun)
    try:
        from diger_canli_sahne import asgari_pey as _canli_asgari_pey
        from diger_canli_sahne import hizli_adimlar as _canli_adimlar
        from diger_canli_sahne import kaynak_mi as _canli_kaynak_mi
    except Exception:
        _canli_kaynak_mi = None
        _canli_adimlar = None
    canli_urun = _canli_kaynak_mi is not None and _canli_kaynak_mi(urun)
    if mevcut > 0 and tutar > mevcut * 5:
        adim_payi = 0
        if canli_urun and _canli_adimlar is not None:
            _a1, _a2 = _canli_adimlar(
                getattr(urun, "hemen_al_fiyati", 0),
                getattr(urun, "acilis_fiyati", 0),
            )
            adim_payi = _a2
        if not (canli_urun and (tutar - mevcut) <= adim_payi + 0.5):
            return False, "Güvenlik kilidi: teklif mevcut fiyatın 5 katını aşıyor. Lütfen tutarı kontrol edin."
    if canli_urun:
        if acilis > 0 and tutar < acilis:
            return False, f"Teklif açılış fiyatının ({int(acilis)} TL) altına inemez."
        if mevcut > 0:
            gereken = _canli_asgari_pey(mevcut, urun)
            if tutar < gereken:
                return False, (
                    f"Geçersiz Teklif! Bu canlı üründe minimum {gereken} TL verebilirsiniz."
                )
        if tutar <= mevcut:
            return False, f"Teklif mevcut fiyattan ({int(mevcut)} TL) yüksek olmalıdır!"
        return True, ""
    if _serbest_pey_modu(oda):
        if acilis > 0 and tutar < acilis:
            return False, f"Teklif açılış fiyatının ({int(acilis)} TL) altına inemez."
        if tutar <= mevcut:
            return False, f"Teklif mevcut fiyattan ({int(mevcut)} TL) yüksek olmalıdır!"
        return True, ""
    if mevcut > 0:
        gereken = minimum_pey_tabani(mevcut)
        if tutar < gereken:
            return False, (
                f"Geçersiz Teklif! En az %10 artışla minimum {gereken} TL verebilirsiniz."
            )
    if tutar <= mevcut:
        return False, f"Teklif mevcut fiyattan ({int(mevcut)} TL) yüksek olmalıdır!"
    return True, ""


def _pazarligi_hazirla(oda, urun):
    acilis = float(getattr(urun, "acilis_fiyati", 0) or 0) if urun is not None else 0.0
    oda["acilis_tabani"] = acilis
    oda["mevat_asama"] = "pazarlik"
    oda["gizli_pazarlik_aktif"] = True
    oda["gizli_taban_fiyat"] = _gizli_taban_fiyati(urun, oda)
    oda["karar_pey_geldi"] = False
    oda["durum"]["durum"] = "Sayim"
    oda["durum"]["sure_bitis"] = time.time() + 180
    oda["sayac_gorev_id"] += 1
    oda["sayac_aktif"] = True
    return oda["sayac_gorev_id"]


def _karar_gecisi_bozuldu_mu(oda, gorev_id, urun_id):
    """Satış, sahne değişimi veya düşen sayaç açılış sıfırlamasını iptal eder."""
    if gorev_id is not None and oda.get("sayac_gorev_id") != gorev_id:
        return True
    if not oda.get("sayac_aktif"):
        return True
    if oda["durum"].get("durum") == "Satıldı":
        return True
    return oda.get("aktif_urun_id") != urun_id


def _fiyati_acilisa_cek(
    dukkan,
    oda,
    gorev_id=None,
    kilit_hazir=False,
    pey_beklenti=None,
    kazanan_beklenti=None,
):
    """60 sn kararının başında güncel pey açılış fiyatına döner.

    Oda kilidi tutulur. Kilit alınırken Hemen Al veya yeni bir pey
    görüldüyse açılış fiyatı yazılmaz; yeni pey karara olduğu gibi kalır.
    """

    def _uygula():
        urun_id = oda.get("aktif_urun_id")
        if _karar_gecisi_bozuldu_mu(oda, gorev_id, urun_id):
            return None
        try:
            pey_simdi = float(oda["durum"].get("pey") or 0)
        except (TypeError, ValueError):
            pey_simdi = 0.0
        kazanan_simdi = oda["durum"].get("kazanan")
        yeni_pey = False
        if pey_beklenti is not None:
            try:
                yeni_pey = float(pey_simdi) != float(pey_beklenti)
            except (TypeError, ValueError):
                yeni_pey = True
        if kazanan_beklenti is not None and (kazanan_simdi or "") != (kazanan_beklenti or ""):
            yeni_pey = True
        if yeni_pey:
            oda["mevat_asama"] = "karar"
            oda["gizli_pazarlik_aktif"] = False
            oda["gizli_taban_fiyat"] = None
            oda["karar_pey_geldi"] = True
            oda["durum"]["durum"] = "Sayim"
            oda["durum"]["sure_bitis"] = time.time() + int(oda.get("sayac_kalan") or 0)
            return {
                "tur": "korundu",
                "pey": pey_simdi,
                "kazanan": kazanan_simdi,
                "urun_id": urun_id,
            }
        acilis = float(oda.get("acilis_tabani") or 0)
        with app.app_context():
            urun = db.session.get(Urun, urun_id) if urun_id else None
            if _karar_gecisi_bozuldu_mu(oda, gorev_id, urun_id):
                return None
            if urun is not None and acilis <= 0:
                acilis = float(urun.acilis_fiyati or 0)
            if urun is not None:
                urun.guncel_fiyat = acilis
                urun.kazanan_adi = "Yok"
                urun.kazanan_id = None
                db.session.add(urun)
                db.session.commit()
            _oturumu_birak()
        oda["acilis_tabani"] = acilis
        oda["durum"]["pey"] = acilis
        oda["durum"]["kazanan"] = "Yok"
        oda["durum"]["kazanan_id"] = None
        oda["son_teklif_veren_id"] = None
        oda["karar_pey_geldi"] = False
        oda["mevat_asama"] = "karar"
        oda["gizli_pazarlik_aktif"] = False
        oda["gizli_taban_fiyat"] = None
        oda["durum"]["durum"] = "Sayim"
        oda["durum"]["sure_bitis"] = time.time() + int(oda.get("sayac_kalan") or 0)
        return {"tur": "acilis", "pey": acilis, "kazanan": "Yok", "urun_id": urun_id}

    if kilit_hazir:
        paket = _uygula()
    else:
        with oda_kilitleri[dukkan]:
            paket = _uygula()
    if not paket:
        return None
    duyuru = "Pazarlık bitti, son karar süresi başladı"
    _pey_duyur(
        dukkan,
        {
            "urun_id": paket["urun_id"],
            "pey": paket["pey"],
            "kazanan": paket["kazanan"] or "Yok",
            "kazanan_id": None,
        },
    )
    _iki_odayi(
        "pazarlik_kapandi",
        {
            "dukkan": dukkan,
            "mesaj": duyuru,
            "pey": paket["pey"],
            "kazanan": paket["kazanan"] or "Yok",
        },
        dukkan,
    )
    ahmet_usta_anons_yap(dukkan, duyuru, tur="sayac")
    if paket["tur"] == "korundu":
        return "pey_korundu"
    return paket["pey"]


def _gizli_pazarligi_kapat(oda):
    oda["gizli_pazarlik_aktif"] = False
    oda["gizli_taban_fiyat"] = None
    if oda.get("mevat_asama") == "pazarlik":
        oda["mevat_asama"] = ""


def _satisi_kesinlestir(urun, kazanan_adi, kazanan_id, fiyat):
    """Satışı arşivde mühürler. Stok düşümü kazananı ve Satıldı durumunu geri açmaz."""
    if urun is None:
        return
    try:
        tutar = float(fiyat or 0)
    except (TypeError, ValueError):
        tutar = 0.0
    ad = str(kazanan_adi or "").strip() or "Yok"
    an = datetime.now(timezone.utc)

    def _muhurle():
        urun.durum = "Satıldı"
        urun.kazanan_adi = ad
        urun.kazanan_id = kazanan_id
        urun.guncel_fiyat = tutar

    _muhurle()
    stok_satis_sonrasi_dus(urun)
    _muhurle()
    if "satis_tarihi" in _urun_kolon_adlari():
        db.session.execute(
            text("UPDATE urun SET satis_tarihi = :an WHERE id = :id"),
            {"an": an, "id": urun.id},
        )


def _satis_olay_alanlari(urun, kazanan_adi, kazanan_id, fiyat, urun_adi=None, lot_no=None):
    """sayac_bitti ve urun_satildi_erken paketlerine kazanan kimliğini ekler."""
    try:
        from diger_canli_sahne import satis_kimligi
        return satis_kimligi(
            urun, kazanan_adi, kazanan_id, fiyat, urun_adi=urun_adi, lot_no=lot_no,
        )
    except Exception:
        try:
            tutar = float(fiyat or 0)
        except (TypeError, ValueError):
            tutar = 0.0
        ad = str(kazanan_adi or "").strip() or "Yok"
        ad_urun = str(urun_adi or getattr(urun, "urun_adi", "") or "Eser").strip() or "Eser"
        lot = lot_no if lot_no not in (None, "") else getattr(urun, "lot_no", "")
        if lot is None:
            lot = ""
        return {
            "kazanan_id": kazanan_id,
            "kazanan_adi": ad,
            "urun_adi": ad_urun[:200],
            "lot_no": lot,
            "son_fiyat": tutar,
        }


_KUMBARA_CAPRAZ = []
_KUMBARA_CAPRAZ_KILIT = BoundedSemaphore(1)
_KUMBARA_CAPRAZ_SIRA = 9000000
_KUMBARA_CAPRAZ_TAVAN = 500


def _kumbara_capraz_kaydet(urun, kazanan_adi, fiyat, urun_adi=None, lot_no=None, platform=None):
    """Diğer dışındaki gece satışını kumbaraya ekler. %10 baraj formülüne dokunmaz."""
    global _KUMBARA_CAPRAZ_SIRA
    try:
        from diger_canli_sahne import _donem_tarihi, kazanan_ayir
    except Exception:
        return
    try:
        kimlik = int(getattr(urun, "id", 0) or 0)
    except (TypeError, ValueError):
        kimlik = 0
    if lot_no in (None, ""):
        lot = getattr(urun, "lot_no", "") if urun is not None else ""
    else:
        lot = lot_no
    if lot is None:
        lot = ""
    else:
        try:
            lot = int(lot)
        except (TypeError, ValueError):
            lot = str(lot)[:40]
    try:
        tutar = float(fiyat or 0)
    except (TypeError, ValueError):
        tutar = 0.0
    ad, rozet = kazanan_ayir(kazanan_adi, platform)
    if not ad or ad == "Yok":
        return
    simdi = time.time()
    ad_urun = urun_adi if urun_adi not in (None, "") else getattr(urun, "urun_adi", "")
    with _KUMBARA_CAPRAZ_KILIT:
        for eski in reversed(_KUMBARA_CAPRAZ):
            if simdi - eski["an"] > 25:
                break
            if kimlik > 0 and eski["urun_id"] == kimlik:
                return
        _KUMBARA_CAPRAZ_SIRA += 1
        _KUMBARA_CAPRAZ.append({
            "id": _KUMBARA_CAPRAZ_SIRA,
            "urun_id": kimlik,
            "lot_no": lot,
            "urun_adi": str(ad_urun or "Eser").strip()[:200] or "Eser",
            "son_fiyat": tutar,
            "kazanan_adi": ad,
            "kazanan_platform": rozet,
            "telefon": "",
            "saat": time.strftime("%H:%M:%S"),
            "durum": "Ödeme Bekliyor",
            "donem": _donem_tarihi(simdi),
            "an": simdi,
        })
        if len(_KUMBARA_CAPRAZ) > _KUMBARA_CAPRAZ_TAVAN:
            del _KUMBARA_CAPRAZ[: len(_KUMBARA_CAPRAZ) - _KUMBARA_CAPRAZ_TAVAN]
        kalici = dict(_KUMBARA_CAPRAZ[-1])
    try:
        from diger_canli_sahne import kumbara_depo_yaz

        kumbara_depo_yaz(kalici, "capraz")
    except Exception as hata:
        print(f"[KUMBARA] capraz kayit kalici yazilamadi: {hata}", flush=True)


def _kumbara_capraz_kayitlari():
    with _KUMBARA_CAPRAZ_KILIT:
        return [dict(kayit) for kayit in _KUMBARA_CAPRAZ]


def _diger_canli_satis_kaydet(
    dukkan, urun, kazanan_adi, kazanan_id, fiyat, urun_adi=None, lot_no=None, platform=None,
):
    """Diğer sahnesinin satış listesi ayrı kalır. Diğer dükkanlar yalnızca kumbaraya yazılır."""
    if str(dukkan or "") != "diger":
        _kumbara_capraz_kaydet(
            urun, kazanan_adi, fiyat, urun_adi=urun_adi, lot_no=lot_no, platform=platform,
        )
        return
    try:
        from diger_canli_sahne import satis_kaydi_ekle
    except Exception:
        return
    telefon = ""
    if kazanan_id not in (None, "", "None"):
        try:
            kisi = db.session.get(Kullanici, int(kazanan_id))
            if kisi is not None:
                telefon = str(getattr(kisi, "telefon", "") or "")
        except Exception:
            telefon = ""
    ad_urun = urun_adi if urun_adi not in (None, "") else getattr(urun, "urun_adi", "")
    lot = lot_no if lot_no not in (None, "") else getattr(urun, "lot_no", "")
    try:
        satis_kaydi_ekle(
            urun_id=getattr(urun, "id", None),
            lot_no=lot,
            urun_adi=ad_urun,
            son_fiyat=fiyat,
            kazanan_adi=kazanan_adi,
            platform=platform,
            telefon=telefon,
        )
    except Exception as hata:
        print(f"[DIGER SATIS] kayit yazilamadi: {hata}", flush=True)


def _pazarlik_erken_sat(dukkan, oda, urun, etiket_ad, kullanici_id, tutar, konusma_adi):
    """Kilidi çağıran tutar. Gizli eşik hiçbir yayına konmaz."""
    oda["sayac_aktif"] = False
    oda["sayac_gorev_id"] += 1
    oda["sayac_kalan"] = 0
    _gizli_pazarligi_kapat(oda)
    oda["durum"]["durum"] = "Satıldı"
    oda["durum"]["sure_bitis"] = 0
    oda["durum"]["kazanan"] = etiket_ad
    oda["durum"]["kazanan_id"] = kullanici_id
    oda["durum"]["pey"] = float(tutar)
    _satis_kapanisini_isaretle(dukkan, oda)
    biten_id = oda.get("aktif_urun_id")
    oda["aktif_urun_id"] = None
    _son_satisi_yaz(oda, etiket_ad, tutar, biten_id)

    if urun is not None:
        _satisi_kesinlestir(urun, etiket_ad, kullanici_id, tutar)
        db.session.add(urun)
        OnTeklif.query.filter_by(urun_id=urun.id).delete()
        db.session.commit()
        _havuz_kaynagini_dusur(urun)
        urunu_kazanana_sepete_ekle(urun.id, etiket_ad, kullanici_id)

    _diger_canli_satis_kaydet(dukkan, urun, etiket_ad, kullanici_id, tutar)
    _pey_duyur(
        dukkan,
        {
            "urun_id": getattr(urun, "id", biten_id),
            "pey": float(tutar),
            "kazanan": etiket_ad,
            "kazanan_id": kullanici_id,
        },
    )
    _erken_paket = {
        "dukkan": dukkan,
        "urun_id": biten_id,
        "kazanan": etiket_ad,
        "fiyat": float(tutar),
        "mesaj": "Tebrikler! Gizli pazarlık tabanı aşıldı, ürün sahibini buldu!",
    }
    _erken_paket.update(_satis_olay_alanlari(urun, etiket_ad, kullanici_id, tutar))
    _iki_odayi("urun_satildi_erken", _erken_paket, dukkan)
    bota_haber_ver(
        "satis_bitti",
        {"dukkan": dukkan, "kazanan": etiket_ad, "fiyat": float(tutar)},
    )
    ahmet_zaferi_seslendir(dukkan, konusma_adi or etiket_ad)
    _otonom_disi_satisi_bosalt(dukkan, oda)
    bota_haber_ver("ahmet_sifirla", {"dukkan": dukkan})
    _admin_satisi_duyur(dukkan, biten_id, etiket_ad, tutar, "esik")


def _sayac_saniye_dus(dukkan, oda, gorev_id, nesil):
    """Saniye düşüşü, son 15 sn pey uzatmasıyla aynı oda kilidinde uygulanır."""
    with oda_kilitleri[dukkan]:
        if not (oda["sayac_aktif"] and oda["sayac_gorev_id"] == gorev_id):
            return
        if int(oda.get("sayac_uzatma_nesli") or 0) != int(nesil):
            return
        oda["sayac_kalan"] -= 1


def _sayac_uzatma_nesli_artir(oda):
    oda["sayac_uzatma_nesli"] = int(oda.get("sayac_uzatma_nesli") or 0) + 1


_SON_ONBES_MESAJ = "Son 15 saniye yenilendi"


def _son_onbes_saniyeyi_yenile(dukkan, oda):
    """Karar turunda kalan 15 ve altıysa süreyi 15'e sabitler. Kilidi çağıran tutar."""
    if not (
        oda.get("sayac_aktif")
        and not oda.get("gizli_pazarlik_aktif")
        and oda.get("mevat_asama") == "karar"
        and 0 < int(oda.get("sayac_kalan") or 0) <= 15
    ):
        return False
    oda["sayac_kalan"] = 15
    oda["durum"]["sure_bitis"] = time.time() + 15
    _sayac_uzatma_nesli_artir(oda)
    paket = {
        "dukkan": dukkan,
        "kalan": 15,
        "kalan_sure": 15,
        "asama": "karar",
        "sayac_gorunsun": True,
        "mesaj": _SON_ONBES_MESAJ,
    }
    _iki_odayi("sayac_uzatildi", paket, dukkan)
    _iki_odayi(
        "sayac_guncelle",
        {
            "dukkan": dukkan,
            "kalan": 15,
            "kalan_sure": 15,
            "sayac_gorunsun": True,
            "asama": "karar",
        },
        dukkan,
    )
    return True


def _uc_dakikalik_pazarlik(dukkan, gorev_id):
    """180 sn: ilk 120 pazarlık, son 60 normal karar. Erken satış sayacı ayrıca durdurur."""
    oda = odalar[dukkan]
    oda["sayac_kalan"] = 180
    oda["sayac_aktif"] = True
    oda["mevat_asama"] = "pazarlik"
    oda["gizli_pazarlik_aktif"] = True

    socketio.emit(
        "tanitim_basladi",
        {"dukkan": dukkan, "sure": 180, "sayac_gorunsun": False, "pazarlik": True},
        room=dukkan,
    )

    son_uyari_yapildi = False
    while oda["sayac_aktif"] and oda["sayac_gorev_id"] == gorev_id and oda["sayac_kalan"] > 0:
        kalan = int(oda["sayac_kalan"])
        if kalan <= 60 and oda.get("mevat_asama") == "pazarlik":
            try:
                pey_beklenti = float(oda["durum"].get("pey") or 0)
            except (TypeError, ValueError):
                pey_beklenti = 0.0
            sonuc = _fiyati_acilisa_cek(
                dukkan,
                oda,
                gorev_id=gorev_id,
                pey_beklenti=pey_beklenti,
                kazanan_beklenti=oda["durum"].get("kazanan"),
            )
            if sonuc is None:
                return False
        asama = "karar" if oda.get("mevat_asama") == "karar" else "pazarlik"
        if asama == "karar" and kalan == 15 and not son_uyari_yapildi:
            son_uyari_yapildi = True
            bota_haber_ver("geri_sayim_uyari", {"dukkan": dukkan, "kalan_saniye": 15})
            ahmet_usta_anons_yap(dukkan, "Son 15 saniye dostlar, eser elden gidiyor!")
        elif kalan > 15:
            son_uyari_yapildi = False
        _iki_odayi(
            "sayac_guncelle",
            {
                "dukkan": dukkan,
                "kalan": kalan,
                "kalan_sure": kalan,
                "toplam": 180,
                "sayac_gorunsun": True,
                "asama": asama,
            },
            dukkan,
        )
        _oturumu_birak()
        with oda_kilitleri[dukkan]:
            nesil = int(oda.get("sayac_uzatma_nesli") or 0)
        socketio.sleep(1)
        _sayac_saniye_dus(dukkan, oda, gorev_id, nesil)

    if not (oda["sayac_aktif"] and oda["sayac_gorev_id"] == gorev_id):
        return False
    if oda["durum"].get("durum") == "Satıldı":
        return False
    return True


def _dukkan_geri_sayim_ic(dukkan, gorev_id, akis="standart"):
    oda = odalar[dukkan]

    if akis == "pazarlik":
        if not _uc_dakikalik_pazarlik(dukkan, gorev_id):
            return
        _gorunur_karar_sayaci(dukkan, gorev_id, giris="pazarlik", yalniz_kapat=True)
        return

    if akis == "karar":
        _gizli_pazarligi_kapat(oda)
        _gorunur_karar_sayaci(dukkan, gorev_id, giris="karar")
        return

    # 1. AŞAMA: GİZLİ 120 SANİYE (Tanıtım & Detay Zoom)
    oda["sayac_kalan"] = 180
    oda["sayac_aktif"] = True

    socketio.emit(
        "tanitim_basladi",
        {"dukkan": dukkan, "sure": 120, "sayac_gorunsun": False},
        room=dukkan,
    )

    gizli_sayac = 120
    while oda["sayac_aktif"] and oda["sayac_gorev_id"] == gorev_id and gizli_sayac > 0:
        socketio.emit(
            "tanitim_sayac",
            {"dukkan": dukkan, "kalan": gizli_sayac, "sayac_gorunsun": False},
            room=dukkan,
        )
        _oturumu_birak()
        socketio.sleep(1)
        gizli_sayac -= 1
        oda["sayac_kalan"] = 60 + gizli_sayac

    if not (oda["sayac_aktif"] and oda["sayac_gorev_id"] == gorev_id):
        return

    _gorunur_karar_sayaci(dukkan, gorev_id)


def _gorunur_karar_sayaci(dukkan, gorev_id, giris="tanitim", yalniz_kapat=False):
    oda = odalar[dukkan]

    if not yalniz_kapat:
        # 2. AŞAMA: GÖRÜNÜR 60 SANİYE (Pey Karar Sayacı)
        oda["sayac_kalan"] = 60
        bota_haber_ver("son_dakika_basladi", {"dukkan": dukkan})

        guncel_tutar = int(oda["durum"]["pey"])
        if giris == "pazarlik":
            karar_metni = ""
        elif giris == "karar":
            karar_metni = ""
        else:
            karar_metni = (
                f"Tanıtım bitti. Mezat sayacı açıldı. Son 60 saniye! Güncel teklif {guncel_tutar} lira, satıyorum!"
            )
        if karar_metni:
            ahmet_usta_anons_yap(
                dukkan,
                karar_metni,
                tur="sayac",
            )

        socketio.emit(
            "sayac_baslat",
            {"dukkan": dukkan, "kalan": 60, "sayac_gorunsun": True},
            room=dukkan,
        )

        son_uyari_yapildi = False
        while oda["sayac_aktif"] and oda["sayac_gorev_id"] == gorev_id:
            if oda["sayac_kalan"] <= 0:
                break

            if oda["sayac_kalan"] > 15:
                son_uyari_yapildi = False

            if oda["sayac_kalan"] == 15 and not son_uyari_yapildi:
                son_uyari_yapildi = True
                bota_haber_ver("geri_sayim_uyari", {"dukkan": dukkan, "kalan_saniye": 15})
                ahmet_usta_anons_yap(dukkan, "Son 15 saniye dostlar, eser elden gidiyor!")

            _iki_odayi(
                "sayac_guncelle",
                {"dukkan": dukkan, "kalan": oda["sayac_kalan"], "sayac_gorunsun": True},
                dukkan,
            )
            _oturumu_birak()
            with oda_kilitleri[dukkan]:
                nesil = int(oda.get("sayac_uzatma_nesli") or 0)
            socketio.sleep(1)
            _sayac_saniye_dus(dukkan, oda, gorev_id, nesil)

    # 3. AŞAMA: MEZAT KAPANIŞI VE PEY KONTROLÜ
    # Kilit yalniz sahne bayraklarini alir. Satis kaydi ve anons kilit disinda kalir.
    kapanis = None
    with oda_kilitleri[dukkan]:
        if oda["sayac_aktif"] and oda["sayac_gorev_id"] == gorev_id:
            oda["sayac_aktif"] = False
            oda["durum"]["sure_bitis"] = 0
            biten_urun_id = oda["aktif_urun_id"]
            oda["aktif_urun_id"] = None
            karar_mi = oda.get("mevat_asama") == "karar"
            if karar_mi:
                pey_var_mi = bool(oda.get("karar_pey_geldi"))
            else:
                pey_var_mi = (
                    oda["durum"]["kazanan"] not in ["Yok", "Kimse", None, "", "-"]
                    and float(oda["durum"]["pey"]) > 0
                )
            kapanis = {
                "biten_urun_id": biten_urun_id,
                "pey_var_mi": pey_var_mi,
                "karar_mi": karar_mi,
                "kazanan": oda["durum"]["kazanan"],
                "kazanan_id": oda["durum"].get("kazanan_id"),
                "pey": oda["durum"]["pey"],
            }
    if kapanis is None:
        return
    biten_urun_id = kapanis["biten_urun_id"]
    pey_var_mi = kapanis["pey_var_mi"]
    satis_lot = ""
    satis_ad = "Eser"
    with app.app_context():
        if biten_urun_id:
            urun = db.session.get(Urun, biten_urun_id)
            if urun:
                satis_lot = urun.lot_no
                satis_ad = urun.urun_adi or "Eser"
                if pey_var_mi:
                    _satisi_kesinlestir(
                        urun,
                        kapanis["kazanan"],
                        kapanis["kazanan_id"],
                        kapanis["pey"],
                    )
                    db.session.add(urun)
                    OnTeklif.query.filter_by(urun_id=biten_urun_id).delete()
                    db.session.commit()
                    _havuz_kaynagini_dusur(urun)
                    urunu_kazanana_sepete_ekle(
                        biten_urun_id,
                        kapanis["kazanan"],
                        kapanis["kazanan_id"],
                    )
                    _diger_canli_satis_kaydet(
                        dukkan,
                        urun,
                        kapanis["kazanan"],
                        kapanis["kazanan_id"],
                        kapanis["pey"],
                        urun_adi=satis_ad,
                        lot_no=satis_lot,
                    )
                    oda["durum"]["durum"] = "Satıldı"
                    _son_satisi_yaz(
                        oda,
                        kapanis["kazanan"],
                        kapanis["pey"],
                        biten_urun_id,
                    )
                else:
                    urun.durum = "Pas" if kapanis["karar_mi"] else "Aktif"
                    urun.kazanan_adi = "Yok"
                    urun.kazanan_id = None
                    db.session.add(urun)
                    db.session.commit()
                    oda["durum"]["durum"] = "Pas"
                    if dukkan == "diger":
                        _havuz_odunc_pas(biten_urun_id)

    _kapanis_paket = {
        "dukkan": dukkan,
        "urun_id": biten_urun_id,
        "mesaj": "Süre doldu!",
        "satildi_mi": pey_var_mi,
        "kazanan": kapanis["kazanan"] if pey_var_mi else "Yok",
        "kazanan_id": kapanis["kazanan_id"] if pey_var_mi else None,
        "fiyat": kapanis["pey"] if pey_var_mi else 0,
    }
    _kapanis_paket.update(_satis_olay_alanlari(
        None,
        _kapanis_paket["kazanan"],
        _kapanis_paket["kazanan_id"],
        _kapanis_paket["fiyat"],
        urun_adi=satis_ad,
        lot_no=satis_lot,
    ))
    _iki_odayi("sayac_bitti", _kapanis_paket, dukkan)

    bota_haber_ver(
        "satis_bitti",
        {
            "dukkan": dukkan,
            "kazanan": kapanis["kazanan"] if pey_var_mi else "Yok",
            "fiyat": kapanis["pey"] if pey_var_mi else 0,
        },
    )

    if pey_var_mi:
        _satis_kapanisini_isaretle(dukkan, oda)
        ahmet_usta_anons_yap(
            dukkan,
            ahmet_satis_cumlesi(satis_lot, satis_ad, kapanis["kazanan"]),
            tur="satis",
        )
        _otonom_disi_satisi_bosalt(dukkan, oda)
    else:
        oda["lot_kapanis"] = "pas"
        _sahneyi_bosa_al(dukkan, "pas")
        if kapanis["karar_mi"]:
            ahmet_usta_anons_yap(
                dukkan,
                "Süre doldu, pey gelmedi. Ürün geri çekildi, pas geçildi.",
                tur="sayac",
                kesinti=True,
            )
        else:
            ahmet_usta_anons_yap(
                dukkan,
                f"{DUKKANLAR[dukkan]['ad']} reyonunda süre doldu, pey gelmediği için eser ayrılmıştır.",
                kesinti=True,
            )

    bota_haber_ver("ahmet_sifirla", {"dukkan": dukkan})
    if pey_var_mi:
        _admin_satisi_duyur(
            dukkan, biten_urun_id, kapanis["kazanan"], kapanis["pey"], "sure",
        )


def _sayac_gorevini_birak(dukkan, gorev_id):
    """Bu tur hâlâ sahipse sayacı düşürür. Yeni turun görev numarasina dokunmaz."""
    oda = odalar.get(dukkan)
    if oda is None or oda.get("sayac_gorev_id") != gorev_id:
        return
    if not oda.get("sayac_aktif"):
        return
    oda["sayac_aktif"] = False
    oda["sayac_gorev_id"] = int(gorev_id) + 1


def dukkan_geri_sayim_gorevi(dukkan, gorev_id, akis="standart"):
    """Sayaç yeşili hata verirse otonom döngü sayac_aktif içinde beklemesin."""
    try:
        with app.app_context():
            _dukkan_geri_sayim_ic(dukkan, gorev_id, akis)
    except Exception as hata:
        print(f"[SAYAC] {dukkan} gorev {gorev_id}: {hata}", flush=True)
        _sayac_gorevini_birak(dukkan, gorev_id)
        try:
            with app.app_context():
                _otonom_hatayi_bildir(dukkan, hata)
        except Exception as bildirim:
            print(f"[SAYAC] hata bildirilemedi: {bildirim}", flush=True)
    finally:
        oda = odalar.get(dukkan)
        if (
            oda is not None
            and oda.get("sayac_gorev_id") == gorev_id
            and oda.get("sayac_aktif")
        ):
            _sayac_gorevini_birak(dukkan, gorev_id)
            try:
                with app.app_context():
                    _otonom_hatayi_bildir(dukkan, "Sayaç görevi kapanmadan düştü.")
            except Exception as bildirim:
                print(f"[SAYAC] kapanis bildirilemedi: {bildirim}", flush=True)
        try:
            db.session.remove()
        except Exception:
            pass


_otonom_dongu_calisiyor = {}


def _admin_satisi_duyur(dukkan, urun_id, kazanan, fiyat, neden):
    """Satış anında yönetici paneli yenilemeden ciro ve havuzu güncellesin."""
    try:
        tutar = float(fiyat or 0)
    except (TypeError, ValueError):
        tutar = 0
    socketio.emit(
        "admin_satis_guncelle",
        {
            "dukkan": dukkan,
            "urun_id": urun_id,
            "kazanan": kazanan or "",
            "fiyat": tutar,
            "neden": neden,
        },
        room="admin_room",
    )


def _nabiz_dokun(dukkan):
    oda = odalar.get(dukkan)
    if oda is not None:
        oda["son_hareket"] = time.time()


_SESSIZLIK_KALIPLARI = (
    "Burada mısınız dostlar, salon çok sessiz kaldı! {eser} {pey} lirada duruyor, bu fiyata bu parça kaçmaz, kim artırıyor?",
    "Ayıp oluyor ama uyandınız mı? {eser} {pey} lirada naz yapıyor, bir el kalksın da ben de nefes alayım.",
    "Mikrofon bende, salon uykuda. {eser} için {pey} lira konuşuluyor, sadece bakanlar değil alanlar kazansın!",
    "Dostlar çay soğumadan bir pey gelsin. {eser} {pey} lirada bekliyor, kaçırırsanız sonra bana bakmayın.",
)
_sessizlik_sira = 0


def _sessizlik_anonsu(dukkan):
    return


def _sessizlik_dongusu():
    time.sleep(8)
    while True:
        try:
            simdi = time.time()
            for dukkan, oda in list(odalar.items()):
                if not oda.get("aktif_urun_id"):
                    continue
                durum = str((oda.get("durum") or {}).get("durum") or "")
                if durum in ("Satıldı", "Pas", "bosta"):
                    continue
                son = float(oda.get("son_hareket") or 0)
                if son <= 0:
                    oda["son_hareket"] = simdi
                    continue
                if simdi - son < 25:
                    continue
                if simdi - float(oda.get("son_sessizlik") or 0) < 25:
                    continue
                oda["son_sessizlik"] = simdi
                oda["son_hareket"] = simdi
                socketio.start_background_task(_sessizlik_anonsu, dukkan)
        except Exception as hata:
            print(f"[SESSİZLİK] {hata}", flush=True)
        time.sleep(5)


def _otonom_urun_satildi(urun):
    if urun is None or urun.silindi_mi is True:
        return True
    yazi = str(urun.durum or "").strip().casefold().replace("ı", "i")
    return yazi == "satildi"


def _otonom_satilmamis_lotlar(dukkan):
    adaylar = (
        Urun.query.filter(
            Urun.dukkan_kodu == dukkan,
            or_(Urun.silindi_mi.is_(False), Urun.silindi_mi.is_(None)),
        )
        .order_by(Urun.lot_no.asc(), Urun.id.asc())
        .all()
    )
    try:
        from diger_canli_sahne import odunc_mu as _odunc_mu
    except Exception:
        _odunc_mu = None
    return [
        urun
        for urun in adaylar
        if not _otonom_urun_satildi(urun)
        and str(getattr(urun, "kaynak_tipi", "") or "") != "canli_yayin"
        and not (_odunc_mu(urun.id) if _odunc_mu else False)
    ]


def _otonom_secere_oku(dukkan, urun, acilis):
    ad = (urun.urun_adi or "Eser").strip()
    aciklama = urun.tanitim_yazisi or ""
    metin = (ahmet_secere_metni(ad, aciklama, acilis) or "").strip()
    if not metin:
        metin = _hazir_secere(urun, acilis)
    if metin:
        ahmet_usta_anons_yap(dukkan, metin, tur="tanitim")


def _otonom_sayaci_baslat(dukkan, urun):
    oda = odalar[dukkan]
    with oda_kilitleri[dukkan]:
        if not oda.get("otonom_aktif") or oda.get("sayac_aktif"):
            return False
        oda["aktif_urun_id"] = urun.id
        gorev = _pazarligi_hazirla(oda, urun)
    socketio.start_background_task(dukkan_geri_sayim_gorevi, dukkan, gorev, "pazarlik")
    return True


def _otonom_hatayi_bildir(dukkan, hata):
    metin = str(hata)
    simdi = time.time()
    onceki = _son_otonom_hata.get(dukkan)
    print(f"[OTONOM] {dukkan}: {metin}", flush=True)
    if onceki and onceki[0] == metin and simdi - onceki[1] < 30:
        return
    _son_otonom_hata[dukkan] = (metin, simdi)
    if dukkan_kalici_durum is not None:
        try:
            dukkan_kalici_durum.kaydet(dukkan, son_hata=metin)
        except Exception as yazma_hata:
            print(f"[OTONOM] hata kaydi yazilamadi: {yazma_hata}", flush=True)
    paket = {"dukkan": dukkan, "mesaj": metin}
    socketio.emit("otonom_hata", paket, room=dukkan)
    socketio.emit("otonom_hata", paket, room="admin_room")


def _otonom_musait_lot(dukkan, oda):
    if oda.get("aktif_urun_id"):
        sahnedeki = db.session.get(Urun, oda.get("aktif_urun_id"))
        if not _otonom_urun_satildi(sahnedeki):
            return sahnedeki.lot_no
    urun = (
        Urun.query.filter(
            Urun.dukkan_kodu == dukkan,
            or_(Urun.silindi_mi.is_(False), Urun.silindi_mi.is_(None)),
            Urun.durum.notin_(["Satıldı", "satildi", "SATILDI"]),
        )
        .order_by(Urun.lot_no.asc(), Urun.id.asc())
        .first()
    )
    if urun is None:
        return None
    return urun.lot_no


def _otonom_durum_duyur(dukkan, aktif):
    paket = {"dukkan": dukkan, "aktif": bool(aktif)}
    socketio.emit("otonom_durum_degisti", paket, room=dukkan)
    socketio.emit("otonom_durum_degisti", paket, room="admin_room")


def _otonom_sahneyi_indir(dukkan):
    """Otonom kapanınca sayaç görevini düşürür, sahneyi boşaltır ve canlılığı kapatır."""
    oda = odalar.get(dukkan)
    if oda is not None:
        with oda_kilitleri[dukkan]:
            oda["otonom_aktif"] = False
            oda["sayac_aktif"] = False
            oda["sayac_gorev_id"] += 1
            oda["sayac_kalan"] = 0
            _gizli_pazarligi_kapat(oda)
    _canli_otorite.add(dukkan)
    if dukkan_kalici_durum is not None:
        dukkan_kalici_durum.kaydet(dukkan, otonom_aktif=False, canli_durum=False)
    _sahneyi_bosa_al(dukkan, "durduruldu", sesi_kes=True)
    _otonom_durum_duyur(dukkan, False)


def _otonom_siradaki_sec(dukkan, son_biten_id):
    """Sıradaki sahne ürünü. (urun, acilis, kazanan, kazanan_id, yeniden_sahne) veya None."""
    oda = odalar[dukkan]
    yeniden_sahne = True
    secilen_urun = None
    acilis_fiyati = 0
    kazanan = "Yok"
    kazanan_id = None

    if oda.get("aktif_urun_id") and not oda.get("sayac_aktif"):
        sahnedeki = db.session.get(Urun, oda["aktif_urun_id"])
        if not _otonom_urun_satildi(sahnedeki):
            secilen_urun = sahnedeki
            acilis_fiyati = float(
                oda["durum"].get("pey") or sahnedeki.acilis_fiyati or 0
            )
            kazanan = oda["durum"].get("kazanan") or "Yok"
            kazanan_id = oda["durum"].get("kazanan_id")
            yeniden_sahne = False
        else:
            oda["aktif_urun_id"] = None

    if secilen_urun is None:
        en_iyi_ot = (
            OnTeklif.query.filter_by(dukkan_kodu=dukkan)
            .order_by(OnTeklif.id.asc())
            .first()
        )
        try:
            from diger_canli_sahne import odunc_idleri as _odunc_idleri
            from diger_canli_sahne import odunc_mu as _odunc_mu
        except Exception:
            _odunc_mu = None
            _odunc_idleri = None
        if en_iyi_ot and _odunc_mu and _odunc_idleri and _odunc_mu(en_iyi_ot.urun_id):
            haric = _odunc_idleri()
            en_iyi_ot = (
                OnTeklif.query.filter(
                    OnTeklif.dukkan_kodu == dukkan,
                    ~OnTeklif.urun_id.in_(haric),
                )
                .order_by(OnTeklif.id.asc())
                .first()
                if haric
                else None
            )
        if en_iyi_ot:
            on_urun = db.session.get(Urun, en_iyi_ot.urun_id)
            if not _otonom_urun_satildi(on_urun) and on_urun.id != son_biten_id:
                secilen_urun = on_urun
                acilis_fiyati = float(en_iyi_ot.teklif)
                kazanan = en_iyi_ot.musteri_adi
                kazanan_id = en_iyi_ot.musteri_id
            elif _otonom_urun_satildi(on_urun):
                db.session.delete(en_iyi_ot)
                db.session.commit()

    if secilen_urun is None:
        aciklar = _otonom_satilmamis_lotlar(dukkan)
        if son_biten_id and len(aciklar) > 1:
            biten = next((u for u in aciklar if u.id == son_biten_id), None)
            diger = [u for u in aciklar if u.id != son_biten_id]
            esik = int(biten.lot_no or 0) if biten is not None else -1
            secilen_urun = next(
                (u for u in diger if int(u.lot_no or 0) > esik),
                diger[0] if diger else None,
            )
        elif aciklar:
            secilen_urun = aciklar[0]
        if secilen_urun is not None and acilis_fiyati == 0 and kazanan == "Yok":
            acilis_fiyati = float(secilen_urun.acilis_fiyati or 0)

    if secilen_urun is None:
        return None
    return secilen_urun, acilis_fiyati, kazanan, kazanan_id, yeniden_sahne


def _otonom_secileni_yayinla(dukkan, secilen_urun, acilis_fiyati, kazanan, kazanan_id):
    """Seçilen ürünü /sahneye-al ile aynı sahne ve sayaç kaydıyla izleyiciye yayınlar."""
    oda = odalar[dukkan]
    with oda_kilitleri[dukkan]:
        if not oda.get("otonom_aktif") or oda.get("sayac_aktif"):
            return False
        oda["aktif_urun_id"] = secilen_urun.id
        oda["durum"]["durum"] = "Bekliyor"
        oda["durum"]["pey"] = acilis_fiyati
        oda["durum"]["kazanan"] = kazanan
        oda["durum"]["kazanan_id"] = kazanan_id
        oda["durum"]["sure_bitis"] = 0
        oda["lot_kapanis"] = ""
        oda["satildi"] = False
        oda["satis_tebrik_bekleniyor"] = False
        oda["karar_pey_geldi"] = False
        oda["sayac_aktif"] = False
        oda["sayac_kalan"] = 180
        oda["son_hareket"] = time.time()
        oda["son_sessizlik"] = 0
        secilen_urun.guncel_fiyat = acilis_fiyati
        secilen_urun.durum = "Aktif"
        secilen_urun.kazanan_adi = kazanan
        secilen_urun.kazanan_id = kazanan_id
        db.session.add(secilen_urun)
        db.session.commit()
        paket = secilen_urun.to_dict()
        lot_no = secilen_urun.lot_no
        baslik = secilen_urun.urun_adi
        hemen_al = secilen_urun.hemen_al_fiyati or 0
        tanitim = secilen_urun.tanitim_yazisi or ""
        urun_id = secilen_urun.id
    for _takip in UrunTakip.query.filter_by(urun_id=urun_id).all():
        _iki_odayi(
            "urun_takip_bildirimi",
            {
                "dukkan": dukkan,
                "urun_id": urun_id,
                "mesaj": f"Takip ettiğiniz Lot #{lot_no} ({baslik}) sahneye alındı!",
            },
            dukkan,
        )
    sahneyi_herkese_yayinla(
        dukkan,
        paket,
        {
            "dukkan": dukkan,
            "urun_id": urun_id,
            "pey": acilis_fiyati,
            "kazanan": kazanan,
            "kazanan_id": kazanan_id,
        },
        yeni_urun=True,
    )
    bota_haber_ver(
        "urun_sahneye_aldi",
        {
            "dukkan": dukkan,
            "lot": lot_no,
            "baslik": baslik,
            "acilis": acilis_fiyati,
            "guncel_fiyat": acilis_fiyati,
            "hemen_al": hemen_al,
            "tanitim_yazisi": tanitim,
        },
    )
    _iki_odayi(
        "sayac_guncelle",
        {
            "dukkan": dukkan,
            "kalan": 180,
            "kalan_sure": 180,
            "toplam": 180,
            "sayac_gorunsun": True,
            "sayac_aktif": False,
            "asama": "bekliyor",
        },
        dukkan,
    )
    return True


def _otonom_donguyu_garantile(dukkan):
    if _otonom_dongu_calisiyor.get(dukkan):
        return
    if dukkan_kalici_durum is not None and not dukkan_kalici_durum.lider_ol(dukkan):
        return
    _otonom_sahipleri.add(dukkan)
    _otonom_dongu_calisiyor[dukkan] = True
    socketio.start_background_task(dukkan_otonom_dongusu, dukkan)


def _otonomu_baslat(dukkan):
    oda = odalar[dukkan]
    if dukkan_kalici_durum is not None:
        dukkan_kalici_durum.lider_ol(dukkan, zorla=True)
        dukkan_kalici_durum.kaydet(dukkan, otonom_aktif=True, son_hata="")
    oda["otonom_aktif"] = True
    lot = _otonom_musait_lot(dukkan, oda)
    if not (oda.get("aktif_urun_id") and oda.get("sayac_aktif")):
        secim = _otonom_siradaki_sec(dukkan, None)
        if secim is not None:
            secilen_urun, acilis_fiyati, kazanan, kazanan_id, _yeniden = secim
            if _otonom_secileni_yayinla(
                dukkan, secilen_urun, acilis_fiyati, kazanan, kazanan_id
            ):
                lot = secilen_urun.lot_no
    _otonom_donguyu_garantile(dukkan)
    _otonom_durum_duyur(dukkan, True)
    return lot


def _otonomu_durdur(dukkan):
    if dukkan_kalici_durum is not None:
        dukkan_kalici_durum.kaydet(dukkan, otonom_aktif=False)
    oda = odalar.get(dukkan)
    if oda is not None:
        oda["otonom_aktif"] = False
    sahip = dukkan in _otonom_sahipleri or bool(_otonom_dongu_calisiyor.get(dukkan))
    if sahip or (oda is not None and (oda.get("aktif_urun_id") or oda.get("sayac_aktif")) and dukkan in _canli_otorite):
        _otonom_sahipleri.discard(dukkan)
        _otonom_sahneyi_indir(dukkan)
        return
    _otonom_durum_duyur(dukkan, False)


def _diger_ozel_yayinda():
    """Özel yayın kaydı Diğer dükkanını otonom sırasından düşürür."""
    try:
        import canli_yayin_havuzu as modul

        return bool(modul.ozel_yayin_acik_mi())
    except Exception:
        return False


def _diger_sahneyi_ozel_yayina_birak(dukkan, oda):
    """Açık özel yayın varken otonom sahneyi boşaltır. Kalıcı otonom bayrağına dokunmaz."""
    if dukkan != "diger" or oda is None:
        return
    bosalt = False
    with oda_kilitleri[dukkan]:
        if oda.get("sayac_aktif"):
            oda["sayac_aktif"] = False
            oda["sayac_gorev_id"] = int(oda.get("sayac_gorev_id") or 0) + 1
            oda["sayac_kalan"] = 0
            _gizli_pazarligi_kapat(oda)
            bosalt = True
        if oda.get("aktif_urun_id"):
            bosalt = True
    if bosalt:
        _sahneyi_bosa_al(dukkan, "ozel_yayin", sesi_kes=True)


def diger_otonom_pas_gec(pas):
    """Özel yayın açılınca Diğer dükkanını sıradan çıkarır, kapanınca aynı döngüye alır."""
    kod = "diger"
    oda = odalar.get(kod)
    if oda is None:
        return
    if pas:
        sahip = (
            kod in _otonom_sahipleri
            or bool(_otonom_dongu_calisiyor.get(kod))
            or kod in _canli_otorite
        )
        if sahip:
            _diger_sahneyi_ozel_yayina_birak(kod, oda)
        return
    if oda.get("otonom_aktif"):
        _otonom_donguyu_garantile(kod)


def _otonom_gozcusu():
    with app.app_context():
        while True:
            try:
                for kod in list(DUKKANLAR.keys()):
                    if dukkan_kalici_durum is None:
                        break
                    aktif = dukkan_kalici_durum.otonom_mu(kod)
                    oda = odalar.get(kod)
                    if oda is not None and bool(oda.get("otonom_aktif")) != aktif:
                        oda["otonom_aktif"] = aktif
                    if aktif:
                        _otonom_donguyu_garantile(kod)
            except Exception as hata:
                print(f"[OTONOM] gozcu: {hata}", flush=True)
            finally:
                db.session.remove()
            socketio.sleep(2)


def dukkan_otonom_dongusu(dukkan):
    with app.app_context():
        _dukkan_otonom_dongusu_ic(dukkan)


def _dukkan_otonom_dongusu_ic(dukkan):
    oda = odalar[dukkan]
    kural = DUKKANLAR[dukkan]
    _otonom_dongu_calisiyor[dukkan] = True
    _otonom_sahipleri.add(dukkan)
    son_biten_id = None
    liderlik_dustu = False
    print(f"🤖 [{kural['ad']}] 3 Dakikalık Otonom Mezat Başlatıldı...")
    try:
        while oda.get("otonom_aktif"):
            with app.app_context():
                try:
                    if dukkan_kalici_durum is not None:
                        if not dukkan_kalici_durum.otonom_mu(dukkan):
                            oda["otonom_aktif"] = False
                            break
                        if not dukkan_kalici_durum.lider_ol(dukkan):
                            liderlik_dustu = True
                            break
                    if dukkan == "diger" and _diger_ozel_yayinda():
                        _diger_sahneyi_ozel_yayina_birak(dukkan, oda)
                        _oturumu_birak()
                        socketio.sleep(1)
                        continue
                    if oda.get("aktif_urun_id") and oda.get("sayac_aktif"):
                        pass
                    else:
                        secim = _otonom_siradaki_sec(dukkan, son_biten_id)
                        if secim is None:
                            socketio.sleep(3)
                            continue
                        secilen_urun, acilis_fiyati, kazanan, kazanan_id, yeniden_sahne = secim
                        if yeniden_sahne and not _otonom_secileni_yayinla(
                            dukkan, secilen_urun, acilis_fiyati, kazanan, kazanan_id
                        ):
                            continue

                        _otonom_secere_oku(dukkan, secilen_urun, acilis_fiyati)
                        _oturumu_birak()
                        _otonom_sayaci_baslat(dukkan, secilen_urun)
                        son_biten_id = secilen_urun.id

                    while (
                        oda.get("otonom_aktif")
                        and oda.get("aktif_urun_id")
                        and oda.get("sayac_aktif")
                    ):
                        if dukkan_kalici_durum is not None:
                            if not dukkan_kalici_durum.lider_ol(dukkan):
                                liderlik_dustu = True
                                break
                            if not dukkan_kalici_durum.otonom_mu(dukkan):
                                oda["otonom_aktif"] = False
                                oda["sayac_aktif"] = False
                                oda["sayac_gorev_id"] += 1
                                break
                        if dukkan == "diger" and _diger_ozel_yayinda():
                            break
                        _oturumu_birak()
                        socketio.sleep(1)
                    if (
                        dukkan == "diger"
                        and oda.get("otonom_aktif")
                        and not liderlik_dustu
                        and _diger_ozel_yayinda()
                    ):
                        _diger_sahneyi_ozel_yayina_birak(dukkan, oda)
                        _oturumu_birak()
                        socketio.sleep(1)
                        continue
                    if liderlik_dustu or not oda.get("otonom_aktif"):
                        break
                    if not oda.get("otonom_aktif"):
                        break
                    kapanis = ""
                    with oda_kilitleri[dukkan]:
                        kapanis = oda.get("lot_kapanis") or ""
                        oda["lot_kapanis"] = ""
                    if kapanis == "satildi":
                        _satis_tebrik_bitisini_bekle(dukkan, 15)
                        if oda.get("otonom_aktif"):
                            ahmet_usta_anons_yap(
                                dukkan,
                                "Bir sonraki ürüne geçiyorum.",
                                tur="sayac",
                            )
                            _oturumu_birak()
                            socketio.sleep(3.5)
                            _sahneyi_bosa_al(dukkan, "satildi")
                    else:
                        _oturumu_birak()
                        socketio.sleep(6)
                except Exception as hata:
                    db.session.rollback()
                    _otonom_hatayi_bildir(dukkan, hata)
                    _oturumu_birak()
                    socketio.sleep(3)
                finally:
                    db.session.remove()
    finally:
        _otonom_dongu_calisiyor[dukkan] = False
        if liderlik_dustu:
            _otonom_sahipleri.discard(dukkan)
        else:
            try:
                with app.app_context():
                    if dukkan_kalici_durum is not None:
                        dukkan_kalici_durum.lider_birak(dukkan)
                        if not dukkan_kalici_durum.otonom_mu(dukkan):
                            _otonom_sahipleri.discard(dukkan)
                            _otonom_sahneyi_indir(dukkan)
            except Exception as hata:
                _otonom_hatayi_bildir(dukkan, hata)
        try:
            db.session.remove()
        except Exception:
            pass


# VERİTABANI ONARIMI: Tüm eksik kolonları (ip_adresi dahil) PostgreSQL'e otomatik ekler
def _kullanici_kolonu_var_mi(kolon):
    if IS_SQLITE:
        satirlar = db.session.execute(text("PRAGMA table_info(kullanici)")).fetchall()
        return any(str(satir[1]) == kolon for satir in satirlar)
    bulunan = db.session.execute(
        text(
            "SELECT 1 FROM information_schema.columns "
            "WHERE table_name = 'kullanici' AND column_name = :kolon"
        ),
        {"kolon": kolon},
    ).first()
    return bulunan is not None


def kullanici_ve_kara_liste_onar():
    """Kara liste tablosu ve kayıtta kullanılan kullanıcı sütunları eksikse ekler."""
    KaraListe.__table__.create(bind=db.engine, checkfirst=True)
    zorunlu = (
        ("sozlesme_onay", "BOOLEAN DEFAULT TRUE"),
        ("otp_code", "VARCHAR(6)"),
        ("otp_bitis", "TIMESTAMP"),
        ("dogrulama_kodu", "VARCHAR(6)"),
        ("is_verified", "BOOLEAN DEFAULT FALSE"),
        ("cihaz_kodu", "VARCHAR(64)"),
        ("ip_adresi", "VARCHAR(50)"),
    )
    for kolon, tip in zorunlu:
        if _kullanici_kolonu_var_mi(kolon):
            continue
        db.session.execute(text(f"ALTER TABLE kullanici ADD COLUMN {kolon} {tip}"))
        db.session.commit()


def _urun_kolon_adlari():
    """urun tablosunda gerçekten bulunan sütun adları. API alanı dukkan/lot değil."""
    if IS_SQLITE:
        satirlar = db.session.execute(text("PRAGMA table_info(urun)")).fetchall()
        return {str(satir[1]) for satir in satirlar}
    bulunan = db.session.execute(
        text(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'urun'"
        )
    ).fetchall()
    return {str(satir[0]) for satir in bulunan}


def urun_vitrin_indekslerini_hazirla():
    """Dükkan sıralaması ve lot araması için yalnızca var olan sütunlara indeks."""
    kolonlar = _urun_kolon_adlari()
    adaylar = []
    if {"dukkan_kodu", "id"} <= kolonlar:
        adaylar.append(
            "CREATE INDEX IF NOT EXISTS ix_urun_dukkan_id ON urun (dukkan_kodu, id)"
        )
    if {"dukkan_kodu", "lot_no"} <= kolonlar:
        adaylar.append(
            "CREATE INDEX IF NOT EXISTS ix_urun_dukkan_lot ON urun (dukkan_kodu, lot_no)"
        )
    if {"dukkan_kodu", "durum", "lot_no"} <= kolonlar:
        adaylar.append(
            "CREATE INDEX IF NOT EXISTS ix_urun_dukkan_durum_lot "
            "ON urun (dukkan_kodu, durum, lot_no)"
        )
    if "kategori" in kolonlar:
        adaylar.append(
            "CREATE INDEX IF NOT EXISTS ix_urun_kategori_arama ON urun (kategori)"
        )
    for sql in adaylar:
        db.session.execute(text(sql))
    if adaylar:
        db.session.commit()


def veritabani_tablolari_onar():
    print("[BOOT] veritabani onarimi basladi", flush=True)
    with app.app_context():
        try:
            print("[BOOT] db.create_all basliyor", flush=True)
            db.create_all()
            print("[BOOT] db.create_all bitti", flush=True)
            print("[BOOT] kullanici ve kara liste kontrolu", flush=True)
            kullanici_ve_kara_liste_onar()
            kolonlar = [
                ("kullanici", "ip_adresi", "VARCHAR(50)"),
                ("kullanici", "cihaz_kodu", "VARCHAR(64)"),
                ("kullanici", "sifre_hash", "VARCHAR(255)"),
                ("kullanici", "email", "VARCHAR(100)"),
                ("kullanici", "puan", "FLOAT DEFAULT 100.0"),
                ("kullanici", "bonus", "FLOAT DEFAULT 0.0"),
                ("kullanici", "durum", "VARCHAR(20) DEFAULT 'bekliyor'"),
                ("kullanici", "onayli_mi", "BOOLEAN DEFAULT FALSE"),
                ("kullanici", "sozlesme_onay", "BOOLEAN DEFAULT TRUE"),
                ("kullanici", "kayit_tarihi", "TIMESTAMP DEFAULT CURRENT_TIMESTAMP"),
                ("kullanici", "silindi_mi", "BOOLEAN DEFAULT FALSE"),
                ("kullanici", "silinme_tarihi", "TIMESTAMP"),
                ("urun", "dukkan_kodu", "VARCHAR(30) DEFAULT 'gumus'"),
                ("urun", "hemen_al_fiyati", "FLOAT DEFAULT 0.0"),
                ("urun", "kazanan_adi", "VARCHAR(100) DEFAULT 'Yok'"),
                ("urun", "kazanan_id", "INTEGER"),
                ("urun", "guncel_fiyat", "FLOAT DEFAULT 0.0"),
                ("urun", "tedarikci_id", "INTEGER"),
                ("urun", "kaynak_tipi", "VARCHAR(50) DEFAULT 'manuel'"),
                ("urun", "stok_adedi", "INTEGER DEFAULT 1"),
                ("urun", "xml_kaynak_url", "VARCHAR(500)"),
                ("urun", "siparis_durumu", "VARCHAR(30) DEFAULT 'Odeme_Bekliyor'"),
                ("urun", "kargo_takip_no", "VARCHAR(100)"),
                ("urun", "kargo_firmasi", "VARCHAR(50) DEFAULT 'Yurtiçi Kargo'"),
                ("urun", "kargo_barkod_url", "TEXT"),
                ("urun", "silindi_mi", "BOOLEAN DEFAULT FALSE"),
                ("urun", "silinme_tarihi", "TIMESTAMP"),
                ("urun", "satis_tarihi", "TIMESTAMP"),
                ("on_teklif", "dukkan_kodu", "VARCHAR(30) DEFAULT 'gumus'"),
                ("on_teklif", "musteri_id", "INTEGER"),
                ("teklif", "dukkan_kodu", "VARCHAR(30) DEFAULT 'gumus'"),
                ("teklif", "musteri_id", "INTEGER"),
                ("teklif", "ip_adresi", "VARCHAR(50)"),
                ("sikayet_oneri", "ip_adresi", "VARCHAR(50)"),
            ]
            print("[BOOT] kolon ve ayar kontrolleri", flush=True)
            try:
                db.session.execute(text(
                    "ALTER TABLE kullanici ADD COLUMN is_verified BOOLEAN DEFAULT FALSE"
                ))
                db.session.commit()
                db.session.execute(text(
                    "UPDATE kullanici SET is_verified = 1 WHERE onayli_mi = 1"
                ))
                db.session.commit()
            except Exception:
                db.session.rollback()
            try:
                db.session.execute(text(
                    "ALTER TABLE kullanici ADD COLUMN dogrulama_kodu VARCHAR(6)"
                ))
                db.session.commit()
            except Exception:
                db.session.rollback()
            for kolon_sql in (
                "ALTER TABLE kullanici ADD COLUMN otp_code VARCHAR(6)",
                "ALTER TABLE kullanici ADD COLUMN otp_bitis TIMESTAMP",
                "ALTER TABLE kullanici ADD COLUMN is_banned BOOLEAN DEFAULT FALSE",
            ):
                try:
                    db.session.execute(text(kolon_sql))
                    db.session.commit()
                except Exception:
                    db.session.rollback()
            try:
                db.session.execute(text(
                    "UPDATE kullanici SET is_banned = 1 WHERE durum = 'engellendi'"
                ))
                db.session.commit()
            except Exception:
                db.session.rollback()
            for tablo, kolon, tip in kolonlar:
                try:
                    db.session.execute(
                        text(
                            f"ALTER TABLE {tablo} ADD COLUMN IF NOT EXISTS {kolon} {tip}"
                        )
                    )
                    db.session.commit()
                except Exception:
                    db.session.rollback()
                    try:
                        db.session.execute(
                            text(f"ALTER TABLE {tablo} ADD COLUMN {kolon} {tip}")
                        )
                        db.session.commit()
                    except Exception:
                        db.session.rollback()
            try:
                db.session.execute(text(
                    "UPDATE urun SET kaynak_tipi = 'manuel' "
                    "WHERE kaynak_tipi IS NULL OR kaynak_tipi = ''"
                ))
                db.session.commit()
            except Exception:
                db.session.rollback()
            print("[BOOT] kolon ve ayar kontrolleri bitti", flush=True)
            try:
                print("[BOOT] hemen al bosluk kontrolu", flush=True)
                xml_hemen_al_bosluklarini_doldur()
            except Exception:
                db.session.rollback()
            for genislet in (
                "ALTER TABLE urun ALTER COLUMN video TYPE TEXT",
                "ALTER TABLE urun ALTER COLUMN ses_dosyasi TYPE TEXT",
            ):
                try:
                    db.session.execute(text(genislet))
                    db.session.commit()
                except Exception:
                    db.session.rollback()
        except Exception as hata:
            db.session.rollback()
            print(f"[BOOT] veritabani onarim hatasi: {hata}", flush=True)
        finally:
            db.session.remove()
        try:
            print("[BOOT] icerik maddeleri kontrolu", flush=True)
            icerik_maddelerini_hazirla()
        except Exception:
            try:
                db.session.rollback()
            except Exception:
                pass
        try:
            print("[BOOT] urun kategori indeksleri", flush=True)
            urun_vitrin_indekslerini_hazirla()
            print("[BOOT] ban kalintilari", flush=True)
            ban_kalintilarini_temizle()
            print("[BOOT] veritabani onarimi bitti", flush=True)
        except Exception:
            try:
                db.session.rollback()
            except Exception:
                pass
        finally:
            try:
                db.session.remove()
            except Exception:
                pass


@app.route("/static/uploads/<path:filename>")
def serve_uploads(filename):
    mime = _YUKLEME_MIME.get(_dosya_uzantisi(filename))
    ekstra = {"conditional": True}
    if mime:
        ekstra["mimetype"] = mime
    return send_from_directory(app.config["UPLOAD_FOLDER"], filename, **ekstra)


# ==========================================
# İZLEYİCİ, VİTRİN VE DÜKKAN ROTALARI
# ==========================================
def _ilk_canli_yayin_gomu():
    """Dükkan sayfasına gömülecek herkese açık yayın durumu. Mezat odasına yazmaz."""
    bos = {
        "success": True,
        "aktif": False,
        "aktif_dukkan": "",
        "dukkan_adi": "",
        "yayin_basligi": "",
        "yayin_url": "",
        "platformlar": {},
        "baslangic_zamani": "",
        "dinleyiciler": {},
        "push_public_key": "",
    }
    try:
        import canli_yayin_havuzu as modul

        paket = modul.herkese_acik_durum()
    except Exception:
        return bos
    return paket if isinstance(paket, dict) else bos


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


def _anasayfa_html_uret(dukkan):
    oda = odalar.get(dukkan) or {}
    durum = oda.get("durum") or {}
    ilk_sahne = {
        "durum": durum.get("durum") or "Bekliyor",
        "pey": durum.get("pey") or 0,
        "kazanan": durum.get("kazanan") or "Yok",
        "aktif_urun": None,
    }
    try:
        urun_id = oda.get("aktif_urun_id")
        if urun_id:
            urun = db.session.get(Urun, urun_id)
            if urun and not urun.silindi_mi:
                ilk_sahne["aktif_urun"] = urun.to_dict()
    except Exception:
        db.session.rollback()
    finally:
        db.session.remove()
    return render_template(
        "index.html",
        secili_dukkan=dukkan,
        dukkanlar=DUKKANLAR,
        ilk_sahne=ilk_sahne,
        ilk_canli_yayin=_ilk_canli_yayin_gomu(),
    )


@app.route("/")
def izleyici_index():
    dukkan = dukkan_dogrula(request.args.get("dukkan", "diger"))
    hazir = _anasayfa_kaydi_al(dukkan)
    if hazir is not None:
        return _anasayfa_yaniti(hazir)
    with _anasayfa_dukkan_kilidi(dukkan):
        hazir = _anasayfa_kaydi_al(dukkan)
        if hazir is not None:
            return _anasayfa_yaniti(hazir)
        with _anasayfa_kilit:
            nesil = _anasayfa_nesil
        html = _anasayfa_html_uret(dukkan).encode("utf-8")
        kayit = {
            "bitis": time.time() + _ANASAYFA_TTL_SANIYE,
            "html": html,
            "gzip": gzip.compress(html, compresslevel=6) if len(html) >= 1024 else b"",
        }
        with _anasayfa_kilit:
            if nesil == _anasayfa_nesil:
                _anasayfa_onbellek[dukkan] = kayit
        return _anasayfa_yaniti(kayit)


@app.route("/favicon.ico")
def favicon():
    return ("", 204)


@app.route("/sw.js")
def service_worker():
    yanit = send_from_directory(
        os.path.join(basedir, "static"),
        "sw.js",
        mimetype="application/javascript",
    )
    yanit.headers["Service-Worker-Allowed"] = "/"
    yanit.headers["Cache-Control"] = "no-cache"
    yanit.headers["Content-Type"] = "application/javascript"
    return yanit


@app.route("/manifest.json")
def pwa_manifest():
    yanit = send_from_directory(
        os.path.join(basedir, "static"),
        "manifest.json",
        mimetype="application/manifest+json",
    )
    yanit.headers["Content-Type"] = "application/manifest+json"
    yanit.headers["Cache-Control"] = "public, max-age=86400"
    return yanit


@app.route("/robots.txt")
def robots_txt():
    icerik = (
        "User-agent: *\n"
        "Allow: /\n"
        "Disallow: /admin\n"
        "Sitemap: https://hamidocanli.com/sitemap.xml\n"
    )
    return Response(icerik, mimetype="text/plain")


@app.route("/dukkan/<string:dukkan_adi>")
def dukkan_sayfasi(dukkan_adi):
    dukkan = dukkan_dogrula(dukkan_adi)
    return render_template(
        "index.html",
        secili_dukkan=dukkan,
        dukkanlar=DUKKANLAR,
        ilk_canli_yayin=_ilk_canli_yayin_gomu(),
    )


@app.route("/vitrin")
def vitrin():
    dukkan = dukkan_dogrula(request.args.get("dukkan", "diger"))
    return render_template("vitrin.html", secili_dukkan=dukkan, dukkanlar=DUKKANLAR)


@app.route("/kurallar")
def kurallar_sayfasi():
    return render_template("kurallar.html")


@app.route("/icerik-maddeleri", methods=["GET"])
def icerik_maddeleri():
    tur = (request.args.get("tur") or "kural").strip()
    if tur not in ("rehber", "kural"):
        tur = "kural"
    try:
        return jsonify({"success": True, "tur": tur, "maddeler": icerik_maddelerini_oku(tur)})
    finally:
        db.session.remove()


@app.route("/urun-incele/<int:urun_id>", methods=["GET"])
def urun_incele(urun_id):
    try:
        urun = db.session.get(Urun, urun_id)
        if not urun or urun.silindi_mi:
            return jsonify({"success": False, "mesaj": "Ürün bulunamadı."}), 404
        en_yuksek = (
            OnTeklif.query.filter_by(urun_id=urun.id)
            .order_by(OnTeklif.teklif.desc())
            .first()
        )
        paket = urun.to_dict()
        if en_yuksek:
            paket["on_teklif"] = {
                "tutar": float(en_yuksek.teklif or 0),
                "musteri_adi": en_yuksek.musteri_adi or "",
            }
        else:
            paket["on_teklif"] = None
        return jsonify({"success": True, "urun": paket})
    finally:
        db.session.remove()


def _uye_satiri(kullanici):
    return {
        "id": kullanici.id,
        "ad_soyad": kullanici.ad_soyad or "",
        "telefon": kullanici.telefon or "",
        "email": kullanici.email or "",
        "adres": kullanici.adres or "",
        "durum": kullanici.durum or "",
    }


@app.route("/admin/uyeler", methods=["GET"])
@admin_required
def admin_uyeler():
    try:
        kayitlar = (
            Kullanici.query.filter(Kullanici.silindi_mi.is_(False))
            .order_by(Kullanici.id.desc())
            .limit(400)
            .all()
        )
        return jsonify({"success": True, "uyeler": [_uye_satiri(k) for k in kayitlar]})
    finally:
        db.session.remove()


@app.route("/admin/uye-kaydet", methods=["POST"])
@admin_required
def admin_uye_kaydet():
    veri = request.json or {}
    ad = (veri.get("ad_soyad") or veri.get("ad") or "").strip()
    tel = (veri.get("telefon") or veri.get("tel") or "").strip()
    mail = (veri.get("email") or veri.get("mail") or "").strip()
    adres = (veri.get("adres") or "").strip()
    if not ad or not tel:
        return jsonify({"success": False, "mesaj": "Ad soyad ve telefon zorunludur."})
    try:
        kayit_id = int(veri.get("id") or 0)
    except (TypeError, ValueError):
        kayit_id = 0
    try:
        cakisan = Kullanici.query.filter(
            Kullanici.silindi_mi.is_(False),
            Kullanici.id != kayit_id,
            Kullanici.telefon == tel,
        ).first()
        if cakisan:
            return jsonify({"success": False, "mesaj": "Bu telefon başka bir üyede kayıtlı."})
        if mail:
            posta = Kullanici.query.filter(
                Kullanici.silindi_mi.is_(False),
                Kullanici.id != kayit_id,
                func.lower(Kullanici.email) == mail.lower(),
            ).first()
            if posta:
                return jsonify({"success": False, "mesaj": "Bu e-posta başka bir üyede kayıtlı."})
        if kayit_id:
            kullanici = db.session.get(Kullanici, kayit_id)
            if not kullanici or kullanici.silindi_mi:
                return jsonify({"success": False, "mesaj": "Üye bulunamadı."})
        else:
            kullanici = Kullanici(
                ad_soyad=ad,
                telefon=tel,
                email=mail,
                adres=adres,
                onayli_mi=True,
                is_verified=True,
                durum="onayli",
                sozlesme_onay=True,
                puan=100.0,
            )
            db.session.add(kullanici)
        kullanici.ad_soyad = ad
        kullanici.telefon = tel
        kullanici.email = mail
        kullanici.adres = adres
        db.session.commit()
        return jsonify({
            "success": True,
            "mesaj": "Üye kaydedildi.",
            "uye": _uye_satiri(kullanici),
        })
    except Exception as hata:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": str(hata)}), 500
    finally:
        db.session.remove()


@app.route("/admin/icerik-maddeleri", methods=["GET"])
@admin_required
def admin_icerik_maddeleri():
    try:
        return jsonify({
            "success": True,
            "rehber": icerik_maddelerini_oku("rehber"),
            "kural": icerik_maddelerini_oku("kural"),
        })
    finally:
        db.session.remove()


@app.route("/admin/icerik-madde-kaydet", methods=["POST"])
@admin_required
def admin_icerik_madde_kaydet():
    veri = request.json or {}
    tur = (veri.get("tur") or "").strip()
    baslik = (veri.get("baslik") or "").strip()
    metin = (veri.get("metin") or "").strip()
    if tur not in ("rehber", "kural"):
        return jsonify({"success": False, "mesaj": "Geçersiz içerik türü."})
    if not baslik or not metin:
        return jsonify({"success": False, "mesaj": "Başlık ve metin zorunludur."})
    try:
        kayit_id = int(veri.get("id") or 0)
    except (TypeError, ValueError):
        kayit_id = 0
    try:
        icerik_maddelerini_hazirla()
        if kayit_id:
            satir = db.session.get(IcerikMaddesi, kayit_id)
            if not satir or satir.tur != tur:
                return jsonify({"success": False, "mesaj": "Madde bulunamadı."})
        else:
            son = (
                IcerikMaddesi.query.filter_by(tur=tur)
                .order_by(IcerikMaddesi.sira.desc())
                .first()
            )
            satir = IcerikMaddesi(tur=tur, sira=(son.sira + 1) if son else 1)
            db.session.add(satir)
        satir.baslik = baslik[:200]
        satir.metin = metin
        db.session.commit()
        return jsonify({"success": True, "madde": icerik_maddesi_sozlugu(satir)})
    except Exception as hata:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": str(hata)}), 500
    finally:
        db.session.remove()


@app.route("/admin/icerik-madde-sil", methods=["POST"])
@admin_required
def admin_icerik_madde_sil():
    veri = request.json or {}
    try:
        kayit_id = int(veri.get("id") or 0)
    except (TypeError, ValueError):
        kayit_id = 0
    try:
        satir = db.session.get(IcerikMaddesi, kayit_id) if kayit_id else None
        if not satir:
            return jsonify({"success": False, "mesaj": "Madde bulunamadı."})
        tur = satir.tur
        db.session.delete(satir)
        db.session.commit()
        kalan = (
            IcerikMaddesi.query.filter_by(tur=tur)
            .order_by(IcerikMaddesi.sira.asc(), IcerikMaddesi.id.asc())
            .all()
        )
        for sira, kayit in enumerate(kalan, start=1):
            kayit.sira = sira
        db.session.commit()
        return jsonify({"success": True})
    except Exception as hata:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": str(hata)}), 500
    finally:
        db.session.remove()


@app.route("/admin/icerik-madde-sirala", methods=["POST"])
@admin_required
def admin_icerik_madde_sirala():
    veri = request.json or {}
    tur = (veri.get("tur") or "").strip()
    try:
        kayit_id = int(veri.get("id") or 0)
        yon = int(veri.get("yon") or 0)
    except (TypeError, ValueError):
        return jsonify({"success": False, "mesaj": "Sıra değiştirilemedi."})
    if tur not in ("rehber", "kural") or yon not in (-1, 1):
        return jsonify({"success": False, "mesaj": "Sıra değiştirilemedi."})
    try:
        satirlar = (
            IcerikMaddesi.query.filter_by(tur=tur)
            .order_by(IcerikMaddesi.sira.asc(), IcerikMaddesi.id.asc())
            .all()
        )
        yer = next((i for i, satir in enumerate(satirlar) if satir.id == kayit_id), -1)
        hedef = yer + yon
        if yer < 0 or hedef < 0 or hedef >= len(satirlar):
            return jsonify({"success": True, "maddeler": [icerik_maddesi_sozlugu(s) for s in satirlar]})
        satirlar[yer], satirlar[hedef] = satirlar[hedef], satirlar[yer]
        for sira, satir in enumerate(satirlar, start=1):
            satir.sira = sira
        db.session.commit()
        return jsonify({"success": True, "maddeler": [icerik_maddesi_sozlugu(s) for s in satirlar]})
    except Exception as hata:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": str(hata)}), 500
    finally:
        db.session.remove()


@app.route("/ahmet-tanitim-geri", methods=["POST"])
def ahmet_tanitim_geri():
    return jsonify({"success": True, "url": AHMET_CIKIS_URL})


@app.route("/ahmet-metin-oku", methods=["POST"])
@admin_required
def ahmet_metin_oku():
    veri = request.json or {}
    dukkan = dukkan_dogrula(veri.get("dukkan", "gumus"))
    metin = (veri.get("metin") or "").strip()[:1500]
    if not metin:
        return jsonify({"success": False, "mesaj": "Okunacak metin yok."})
    ahmet_usta_anons_yap(dukkan, metin, tur="tanitim")
    return jsonify({"success": True})


@app.route("/overlay")
def overlay_view():
    dukkan = dukkan_dogrula(request.args.get("dukkan", "gumus"))
    return render_template("overlay.html", secili_dukkan=dukkan)


@app.route("/api/dukkanlar", methods=["GET"])
def api_dukkanlar():
    cikti = {}
    for kod, bilgi in DUKKANLAR.items():
        cikti[kod] = {
            **bilgi,
            "canli": dukkan_canli_mi(kod),
            "otonom_aktif": dukkan_otonom_mu(kod),
        }
    return jsonify({"success": True, "dukkanlar": cikti})


@app.route("/api/doviz-kurlari", methods=["GET"])
def doviz_kurlari():
    try:
        return jsonify({
            "success": True,
            "kurlar": {"TRY": 1.0, "USD": 34.20, "EUR": 37.50},
        })
    except Exception as e:
        return jsonify({"success": False, "mesaj": str(e)}), 500


@app.route("/vitrin-urunler", methods=["GET"])
def vitrin_urunler():
    try:
        dukkan = dukkan_dogrula(request.args.get("dukkan", "diger"))
        sayfa = max(1, int(request.args.get("sayfa", 1)))
        limit = min(60, max(10, int(request.args.get("limit", 40))))
        kategori = (request.args.get("kategori") or "").strip()
        arama = (request.args.get("arama") or "").strip()

        sorgu = Urun.query.filter(
            Urun.dukkan_kodu == dukkan,
            Urun.durum != "Satıldı",
            Urun.silindi_mi.is_(False),
            or_(Urun.stok_adedi.is_(None), Urun.stok_adedi > 0),
        )

        if kategori and kategori not in ["Tüm Kategoriler", ""]:
            sorgu = sorgu.filter(
                or_(
                    Urun.kategori == kategori, Urun.kategori.ilike(f"%{kategori}%")
                )
            )

        if arama:
            if arama.isdigit():
                sorgu = sorgu.filter(
                    or_(Urun.lot_no == int(arama), Urun.urun_adi.ilike(f"%{arama}%"))
                )
            else:
                sorgu = sorgu.filter(Urun.urun_adi.ilike(f"%{arama}%"))

        toplam_kayit = sorgu.count()
        toplam_sayfa = (toplam_kayit + limit - 1) // limit
        urunler = (
            sorgu.order_by(Urun.lot_no.asc())
            .offset((sayfa - 1) * limit)
            .limit(limit)
            .all()
        )

        return jsonify({
            "dukkan": dukkan,
            "urunler": [u.to_dict(hafif=True) for u in urunler],
            "toplam_kayit": toplam_kayit,
            "toplam_sayfa": max(1, toplam_sayfa),
            "sayfa": sayfa,
        })
    finally:
        db.session.remove()


def _siradaki_lot_karti(urun):
    fotolar = list(getattr(urun, "fotograflar", None) or [])
    foto = fotolar[0] if fotolar else (urun.video or "")
    return {
        "lot": urun.lot_no,
        "ad": urun.urun_adi or "Ürün",
        "fiyat": float(urun.acilis_fiyati or 0),
        "foto": foto or "",
    }


@app.route("/api/siradaki-lotlar", methods=["GET"])
def siradaki_lotlar():
    """Sahnedeki üründen sonraki ilk 3 bekleyen lot. Pey ve sayaca yazmaz."""
    dukkan = dukkan_dogrula(request.args.get("dukkan", "diger"))
    if dukkan == "diger":
        try:
            from diger_canli_sahne import kuyruk_listesi

            urunler = []
            for kart in (kuyruk_listesi() or [])[:3]:
                urunler.append({
                    "lot": kart.get("lot_no"),
                    "ad": kart.get("baslik") or "Ürün",
                    "fiyat": float(kart.get("baslangic_fiyati") or 0),
                    "foto": kart.get("gorsel") or "",
                })
            return jsonify({"success": True, "urunler": urunler})
        except Exception:
            return jsonify({"success": True, "urunler": []})
    try:
        aktif_id = (odalar.get(dukkan) or {}).get("aktif_urun_id")
        simdiki = db.session.get(Urun, aktif_id) if aktif_id else None
        esik = int(simdiki.lot_no or 0) if simdiki is not None else -1

        def sorgu():
            return Urun.query.filter(
                Urun.dukkan_kodu == dukkan,
                Urun.durum != "Satıldı",
                or_(Urun.silindi_mi.is_(False), Urun.silindi_mi.is_(None)),
                or_(Urun.stok_adedi.is_(None), Urun.stok_adedi > 0),
            )

        sonraki = sorgu()
        if simdiki is not None:
            sonraki = sonraki.filter(Urun.id != simdiki.id)
        sonraki = (
            sonraki.filter(Urun.lot_no > esik)
            .order_by(Urun.lot_no.asc(), Urun.id.asc())
            .limit(3)
            .all()
        )
        secilen = list(sonraki)
        kalan = 3 - len(secilen)
        if kalan > 0:
            basi = sorgu().filter(Urun.lot_no <= esik)
            if simdiki is not None:
                basi = basi.filter(Urun.id != simdiki.id)
            secilen.extend(
                basi.order_by(Urun.lot_no.asc(), Urun.id.asc()).limit(kalan).all()
            )
        return jsonify({"success": True, "urunler": [_siradaki_lot_karti(u) for u in secilen]})
    except Exception:
        db.session.rollback()
        return jsonify({"success": True, "urunler": []})
    finally:
        db.session.remove()


@app.route("/api/fanus/tepki", methods=["POST"])
def izleyici_fanus_tepkisi():
    """Hızlı tepki puanı. Yorumla aynı 15 saniyelik aralığı kullanır."""
    veri = request.get_json(silent=True) or {}
    simge = str(veri.get("simge") or "")
    if simge not in ("🔥", "👏", "💎"):
        return jsonify({"success": False, "puan": False}), 400
    ham = session.get("kullanici_id") or session.get("musteri_id") or veri.get("kullanici_id")
    try:
        kimlik = int(ham)
    except (TypeError, ValueError):
        return jsonify({"success": True, "puan": False, "giris": False})
    if kimlik <= 0:
        return jsonify({"success": True, "puan": False, "giris": False})
    dukkan = dukkan_dogrula(veri.get("dukkan"))
    try:
        from fanus_yarisi import _YORUM_ARALIGI, _odul_yaz, _son_yorum

        if (time.time() - _son_yorum(kimlik)) < _YORUM_ARALIGI:
            return jsonify({"success": True, "puan": False, "bekle": True})
        _odul_yaz(kimlik, dukkan, 2, 1, "yorum")
        return jsonify({"success": True, "puan": True})
    except Exception as hata:
        print("[FANUS] tepki atlandi: " + str(hata), flush=True)
        return jsonify({"success": True, "puan": False})
    finally:
        db.session.remove()


_KURUMSAL_ALANLAR = (
    "sirketUnvani",
    "vergiDairesi",
    "mersisNo",
    "bankaAdi",
    "aliciAdi",
    "iban",
    "acikAdres",
    "haritaUrl",
    "telefon",
    "eposta",
)
_KURUMSAL_VARSAYILAN = {
    "sirketUnvani": "HAMİDOCANLI MEZAT (Şirket Resmi Ünvanı Girilecek)",
    "vergiDairesi": "Vergi Dairesi ve VKN Girilecek",
    "mersisNo": "MERSİS No Girilecek",
    "bankaAdi": "Banka Adı Girilecek",
    "aliciAdi": "Resmi Hesap Sahibi Ünvanı Girilecek",
    "iban": "TR00 0000 0000 0000 0000 0000 00",
    "acikAdres": "Açık Şirket / Galeri Adresi Girilecek, İstanbul",
    "haritaUrl": "https://maps.google.com/?q=Istanbul",
    "telefon": "+90 (5XX) XXX XX XX",
    "eposta": "info@hamidocanli.com",
}
_KURUMSAL_KILIT = threading.Lock()


_KURUMSAL_ANAHTAR = "kurumsal_bilgiler"


def _kurumsal_bilgi_dosyasi():
    return os.path.join(basedir, "instance", "kurumsal_bilgiler.json")


def _kurumsal_kaydi_normallestir(gelen):
    kayit = dict(_KURUMSAL_VARSAYILAN)
    if not isinstance(gelen, dict):
        return kayit
    for alan in _KURUMSAL_ALANLAR:
        if gelen.get(alan) is None:
            continue
        metin = str(gelen.get(alan)).strip()
        if metin:
            kayit[alan] = metin
    return kayit


def _kurumsal_json_oku():
    try:
        with open(_kurumsal_bilgi_dosyasi(), "r", encoding="utf-8") as f:
            gelen = json.load(f)
    except (OSError, ValueError):
        gelen = {}
    return _kurumsal_kaydi_normallestir(gelen)


def kurumsal_bilgileri_oku():
    with _KURUMSAL_KILIT:
        try:
            Ayar.__table__.create(bind=db.engine, checkfirst=True)
            satir = Ayar.query.filter_by(anahtar=_KURUMSAL_ANAHTAR).first()
            if satir and str(satir.deger or "").strip():
                try:
                    return _kurumsal_kaydi_normallestir(json.loads(satir.deger))
                except ValueError:
                    pass
            tasinan = _kurumsal_json_oku()
            metin = json.dumps(tasinan, ensure_ascii=False)
            if satir is None:
                db.session.add(Ayar(anahtar=_KURUMSAL_ANAHTAR, deger=metin))
            else:
                satir.deger = metin
            db.session.commit()
            return tasinan
        except Exception as hata:
            db.session.rollback()
            print(f"[KURUMSAL] Veritabanı okunamadı, yedek dosyaya düşüldü: {hata}")
            return _kurumsal_json_oku()


def _iban_denetim_yaz(onceki, sonraki):
    izlenen = ("iban", "bankaAdi", "aliciAdi")
    if all((onceki.get(alan) or "") == (sonraki.get(alan) or "") for alan in izlenen):
        return
    os.makedirs(os.path.join(basedir, "instance"), exist_ok=True)
    yol = os.path.join(basedir, "instance", "iban_audit.log")
    satir = {
        "zaman": datetime.now().isoformat(timespec="seconds"),
        "ip": get_client_ip(),
        "once": {
            "unvan": onceki.get("sirketUnvani") or "",
            "banka": onceki.get("bankaAdi") or "",
            "alici": onceki.get("aliciAdi") or "",
            "iban": onceki.get("iban") or "",
        },
        "sonra": {
            "unvan": sonraki.get("sirketUnvani") or "",
            "banka": sonraki.get("bankaAdi") or "",
            "alici": sonraki.get("aliciAdi") or "",
            "iban": sonraki.get("iban") or "",
        },
    }
    with open(yol, "a", encoding="utf-8") as dosya:
        dosya.write(json.dumps(satir, ensure_ascii=False) + "\n")


def kurumsal_bilgileri_yaz(kayit):
    temiz = _kurumsal_kaydi_normallestir(kayit)
    metin = json.dumps(temiz, ensure_ascii=False)
    with _KURUMSAL_KILIT:
        Ayar.__table__.create(bind=db.engine, checkfirst=True)
        satir = Ayar.query.filter_by(anahtar=_KURUMSAL_ANAHTAR).first()
        if satir is None:
            db.session.add(Ayar(anahtar=_KURUMSAL_ANAHTAR, deger=metin))
        else:
            satir.deger = metin
        db.session.commit()


@app.route("/kurumsal-bilgiler", methods=["GET"])
def kurumsal_bilgiler_oku_api():
    return jsonify(kurumsal_bilgileri_oku())


@app.route("/admin/kurumsal-bilgiler", methods=["POST"])
@admin_required
def kurumsal_bilgiler_kaydet_api():
    gelen = request.get_json(silent=True) or {}
    if not isinstance(gelen, dict):
        gelen = {}
    onceki = kurumsal_bilgileri_oku()
    kayit = dict(onceki)
    for alan in _KURUMSAL_ALANLAR:
        if alan not in gelen:
            continue
        kayit[alan] = str(gelen.get(alan) or "").strip() or _KURUMSAL_VARSAYILAN[alan]
    try:
        kurumsal_bilgileri_yaz(kayit)
    except Exception:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": "Kurumsal bilgiler kaydedilemedi."}), 500
    try:
        _iban_denetim_yaz(onceki, kayit)
    except Exception:
        print("[IBAN] Denetim kaydı yazılamadı.")
    cevap = {"success": True, "mesaj": "✓ Kurumsal bilgiler kaydedildi"}
    cevap.update(kayit)
    return jsonify(cevap)


@app.route("/admin/urun-ara", methods=["GET"])
@admin_required
def admin_urun_ara_api():
    try:
        dukkan = dukkan_dogrula(request.args.get("dukkan", "gumus"))
        arama = (request.args.get("arama") or "").strip()
        kategori = (request.args.get("kategori") or "").strip()

        sorgu = Urun.query.filter(
            Urun.dukkan_kodu == dukkan,
            Urun.durum != "Satıldı",
            Urun.silindi_mi.is_(False),
        )

        if kategori and kategori != "Tüm Kategoriler":
            sorgu = sorgu.filter(
                or_(
                    Urun.kategori == kategori,
                    Urun.kategori.ilike(f"%{kategori}%"),
                )
            )

        if arama:
            if arama.isdigit():
                sorgu = sorgu.filter(
                    or_(Urun.lot_no == int(arama), Urun.urun_adi.ilike(f"%{arama}%"))
                )
            else:
                sorgu = sorgu.filter(Urun.urun_adi.ilike(f"%{arama}%"))

        urunler = sorgu.order_by(Urun.lot_no.asc()).limit(50).all()
        return jsonify({
            "success": True,
            "dukkan": dukkan,
            "urunler": [u.to_dict(hafif=False) for u in urunler],
        })
    except Exception as e:
        return jsonify({"success": False, "urunler": [], "hata": str(e)}), 200
    finally:
        db.session.remove()


@app.route("/canli-durum", methods=["GET"])
def canli_durum():
    dukkan = dukkan_dogrula(request.args.get("dukkan", "diger"))

    try:
        paket = _sahne_durumu_paketi(dukkan)
        sid = str(request.args.get("sid") or "").strip()
        if sid:
            socketio.emit("sahne_durumu", paket, room=sid)
        aktif_urun_obj = paket.get("aktif_urun")
        return jsonify({
            "dukkan": dukkan,
            "durum": paket.get("durum"),
            "sure_bitis": (odalar.get(dukkan) or {}).get("durum", {}).get("sure_bitis"),
            "pey": paket.get("pey"),
            "kazanan": paket.get("kazanan"),
            "kazanan_id": paket.get("kazanan_id"),
            "kalan_sayac": paket.get("ham_kalan"),
            "ham_kalan": paket.get("ham_kalan"),
            "kalan": paket.get("kalan"),
            "kalan_sure": paket.get("kalan_sure"),
            "asama": paket.get("asama"),
            "sayac_gorunsun": paket.get("sayac_gorunsun"),
            "toplam": paket.get("toplam"),
            "acilis_fiyati": paket.get("acilis_fiyati"),
            "gorsel": paket.get("gorsel"),
            "aktif_urun": aktif_urun_obj,
            "son_satis": None if (odalar.get(dukkan) or {}).get("aktif_urun_id") else (odalar.get(dukkan) or {}).get("son_satis"),
            "canli_yayin": bool(
                dukkan == "diger"
                and aktif_urun_obj
                and aktif_urun_obj.get("kaynak_tipi") == "canli_yayin"
            ),
            "secere": (
                (aktif_urun_obj.get("tanitim_yazisi") or "")
                if (
                    dukkan == "diger"
                    and aktif_urun_obj
                    and aktif_urun_obj.get("kaynak_tipi") == "canli_yayin"
                    and (aktif_urun_obj.get("tanitim_yazisi") or "").strip()
                    not in ("", "Canlı yayın sahnesindeki eser.")
                )
                else ""
            ),
        })
    finally:
        _oturumu_birak()


def _sahne_asamasi(oda):
    asama = (oda or {}).get("mevat_asama") or (oda or {}).get("asama") or ""
    if asama in ("pazarlik", "karar"):
        return asama
    if (oda or {}).get("sayac_aktif"):
        return "karar" if int((oda or {}).get("sayac_kalan") or 0) <= 60 else "pazarlik"
    return "bekliyor"


@app.route("/api/durum", methods=["GET"])
def api_durum():
    """17 dükkanın canlı özeti. Tek sorgu turu."""
    ozet = {}
    try:
        for kod, kural in DUKKANLAR.items():
            oda = odalar.get(kod) or {}
            durum = oda.get("durum") or {}
            asama = _sahne_asamasi(oda)
            kalan = int(oda.get("sayac_kalan") or 0)
            toplam = 180 if asama == "pazarlik" else (60 if asama == "karar" else 0)
            aktif = None
            urun_id = oda.get("aktif_urun_id")
            if urun_id:
                urun = db.session.get(Urun, urun_id)
                if urun and not urun.silindi_mi:
                    aktif = {
                        "id": urun.id,
                        "ad": urun.urun_adi,
                        "lot": urun.lot_no,
                        "guncel_fiyat": float(urun.guncel_fiyat or 0),
                    }
            try:
                izleyici = len((_dukkan_izleyici.get(kod) or {}))
            except Exception:
                izleyici = int(oda.get("izleyici_sayisi") or 0)
            ozet[kod] = {
                "ad": kural.get("ad") or kod,
                "aktif_urun": aktif,
                "aktif_urun_id": urun_id,
                "pey": durum.get("pey") or 0,
                "guncel_pey": durum.get("pey") or 0,
                "kalan": kalan,
                "kalan_sayac": kalan,
                "toplam": toplam,
                "asama": asama,
                "izleyici": izleyici,
                "durum": durum.get("durum") or "Bekliyor",
                "kazanan": durum.get("kazanan") or "Yok",
                "sayac_aktif": bool(oda.get("sayac_aktif")),
                "otonom_aktif": dukkan_otonom_mu(kod),
                "canli": dukkan_canli_mi(kod),
            }
        return jsonify({"success": True, "dukkanlar": ozet})
    finally:
        db.session.remove()


@app.route("/durum-getir", methods=["GET"])
@admin_required
def durum_getir():
    dukkan = dukkan_dogrula(request.args.get("dukkan", "diger"))
    oda = odalar[dukkan]

    try:
        aktif_urun_obj = (
            db.session.get(Urun, oda["aktif_urun_id"])
            if oda["aktif_urun_id"]
            else None
        )
        aktif_urun = (
            aktif_urun_obj.to_dict()
            if (aktif_urun_obj and not aktif_urun_obj.silindi_mi)
            else None
        )

        urunler_db = (
            Urun.query.filter(
                Urun.dukkan_kodu == dukkan,
                Urun.silindi_mi.is_(False),
                Urun.durum != "Satıldı",
            )
            .order_by(Urun.lot_no.asc())
            .limit(40)
            .all()
        )
        urunler = [u.to_dict(hafif=True) for u in urunler_db]

        tum_kullanicilar = (
            Kullanici.query.filter(Kullanici.silindi_mi.is_(False))
            .order_by(Kullanici.id.desc())
            .limit(50)
            .all()
        )
        kullanici_tel_map = {k.id: (k.telefon or "-") for k in tum_kullanicilar}
        kullanici_adres_map = {k.id: (k.adres or "") for k in tum_kullanicilar}

        musteriler = [
            {
                "id": m.id,
                "ad": m.ad_soyad or "İsimsiz",
                "tel": m.telefon or "-",
                "mail": m.email or "-",
                "adres": m.adres or "-",
                "bonus": m.bonus or 0.0,
                "puan": m.puan if m.puan is not None else 100.0,
                "onayli_mi": bool(m.onayli_mi),
                "durum": m.durum or "bekliyor",
                "ip": m.ip_adresi or "-",
            }
            for m in tum_kullanicilar
        ]

        satilan_urunler = (
            Urun.query.filter(
                or_(Urun.durum == "Satıldı", Urun.durum == "satildi"),
                Urun.silindi_mi.is_(False),
            )
            .order_by(Urun.id.desc())
            .limit(200)
            .all()
        )

        satis_anlari = {}
        try:
            if satilan_urunler and "satis_tarihi" in _urun_kolon_adlari():
                from sqlalchemy import bindparam
                idler = [int(u.id) for u in satilan_urunler]
                with db.session.begin_nested():
                    sorgu = text(
                        "SELECT id, satis_tarihi FROM urun WHERE id IN :idler"
                    ).bindparams(bindparam("idler", expanding=True))
                    for satir in db.session.execute(sorgu, {"idler": idler}):
                        satis_anlari[int(satir[0])] = satir[1]
        except Exception:
            satis_anlari = {}

        eksik_kazananlar = sorted({
            int(u.kazanan_id)
            for u in satilan_urunler
            if u.kazanan_id and int(u.kazanan_id) not in kullanici_tel_map
        })
        if eksik_kazananlar:
            for kisi in Kullanici.query.filter(Kullanici.id.in_(eksik_kazananlar)).all():
                kullanici_tel_map[kisi.id] = kisi.telefon or "-"
                kullanici_adres_map[kisi.id] = kisi.adres or ""

        gruplanmis_dosyalar = {}
        for u in satilan_urunler:
            m_adi = (u.kazanan_adi or "").strip()
            if not m_adi or m_adi.lower() in ["yok", "none", "-", ""]:
                continue

            grup_anahtari = str(u.kazanan_id) if u.kazanan_id else m_adi
            if grup_anahtari not in gruplanmis_dosyalar:
                gruplanmis_dosyalar[grup_anahtari] = {
                    "musteri_id": u.kazanan_id,
                    "musteri_adi": m_adi,
                    "telefon": kullanici_tel_map.get(u.kazanan_id, "-"),
                    "urunler": [],
                    "toplam_tutar": 0.0,
                }

            satiss_fiyati = float(
                u.guncel_fiyat
                if (u.guncel_fiyat and u.guncel_fiyat > 0)
                else (u.acilis_fiyati or 0)
            )
            gruplanmis_dosyalar[grup_anahtari]["urunler"].append({
                "urun_id": u.id,
                "lot": u.lot_no,
                "dukkan": u.dukkan_kodu or "gumus",
                "urun_adi": u.urun_adi,
                "musteri_adi": m_adi,
                "fiyat": satiss_fiyati,
                "kargo_firmasi": u.kargo_firmasi or "",
                "kargo_takip_no": u.kargo_takip_no or "",
                "kargo_barkod_url": getattr(u, "kargo_barkod_url", None) or "",
            })
            if u.id in satis_anlari and satis_anlari[u.id] is not None:
                gruplanmis_dosyalar[grup_anahtari].setdefault("_anlar", []).append(
                    satis_anlari[u.id]
                )
            gruplanmis_dosyalar[grup_anahtari]["toplam_tutar"] += satiss_fiyati

        on_teklif_listesi = (
            OnTeklif.query.filter_by(dukkan_kodu=dukkan)
            .order_by(OnTeklif.id.desc())
            .limit(40)
            .all()
        )
        on_teklif_urun_idler = [ot.urun_id for ot in on_teklif_listesi]
        ilgili_urunler = (
            {
                u.id: u
                for u in Urun.query.filter(Urun.id.in_(on_teklif_urun_idler)).all()
            }
            if on_teklif_urun_idler
            else {}
        )

        on_teklifler = []
        for ot in on_teklif_listesi:
            u = ilgili_urunler.get(ot.urun_id)
            if u and (u.durum == "Satıldı" or u.silindi_mi):
                continue
            on_teklifler.append({
                "id": ot.id,
                "urun_id": ot.urun_id,
                "lot": u.lot_no if u else "-",
                "urun_adi": u.urun_adi if u else "Arşivlenmiş Ürün",
                "musteri_adi": ot.musteri_adi,
                "teklif": ot.teklif,
                "zaman": getattr(ot, "zaman", ""),
            })

        muzikler = [m.url for m in Muzik.query.limit(20).all()]

        from lojistik_sevkiyat import lojistik_dosya_ozeti
        dosya_listesi = []
        for grup in gruplanmis_dosyalar.values():
            anlar = grup.pop("_anlar", [])
            grup["lojistik"] = lojistik_dosya_ozeti(
                grup.get("musteri_id"),
                grup.get("musteri_adi"),
                anlar,
                [satir.get("urun_id") for satir in grup.get("urunler") or []],
                grup.get("telefon") or "",
                kullanici_adres_map.get(grup.get("musteri_id")) or "",
            )
            dosya_listesi.append(grup)

        return jsonify({
            "dukkan": dukkan,
            "durum": oda["durum"]["durum"],
            "sure_bitis": oda["durum"]["sure_bitis"],
            "pey": oda["durum"]["pey"],
            "kazanan": oda["durum"]["kazanan"],
            "kazanan_id": oda["durum"].get("kazanan_id"),
            "aktif_urun": aktif_urun,
            "urunler": urunler,
            "musteriler": musteriler,
            "satilan_urunler": [u.to_dict(hafif=True) for u in satilan_urunler],
            "gruplanmis_dosyalar": dosya_listesi,
            "on_teklifler": on_teklifler,
            "muzik_listesi": muzikler,
            "otonom_aktif": dukkan_otonom_mu(dukkan),
            "canli": dukkan_canli_mi(dukkan),
            "otonom_hata": (
                (dukkan_kalici_durum.oku(dukkan).get("son_hata") or "")
                if dukkan_kalici_durum is not None
                else ""
            ),
        })
    except Exception as e:
        db.session.rollback()
        print("DURUM_GETIR_HATA:", e)
        return jsonify({"error": str(e), "urunler": []}), 200
    finally:
        db.session.remove()


@app.route("/kategoriler-listesi", methods=["GET"])
def kategoriler_listesi():
    try:
        sonuclar = (
            db.session.query(Urun.kategori)
            .filter(Urun.silindi_mi.is_(False))
            .filter(Urun.kategori.isnot(None))
            .filter(Urun.kategori != "")
            .distinct()
            .all()
        )

        benzersiz = set()
        for k in sonuclar:
            ham = k[0].strip() if (k and k[0]) else ""
            if not ham:
                continue
            temiz = kategori_ad_temizle(ham)
            if temiz:
                benzersiz.add(temiz)

        kategoriler = sorted(list(benzersiz))
        if not kategoriler:
            kategoriler = [
                "Genel", "Antika", "Gümüş", "Koleksiyon", "Tablo", "Hediyelik",
            ]

        return jsonify(kategoriler)
    except Exception:
        db.session.rollback()
        return jsonify(["Genel", "Antika", "Gümüş", "Koleksiyon", "Tablo"])
    finally:
        db.session.remove()


# ==========================================
# CANLI SOHBET, GİZLİ REJİ VE PATRON YAYINI
# ==========================================
KAYIT_PEY_MESAJI = "Teklif verebilmek için lütfen önce kayıt olun ve giriş yapın"
BAN_MESAJI = "Hesabınız yönetici tarafından askıya alınmıştır. Detaylar için mezat yönetimi ile iletişime geçin"
UYGUNSUZ_KELIMELER = (
    "amk", "aq", "orospu", "orosp", "pic", "piç", "siktir", "sikeyim", "sikerim",
    "yarrak", "yarak", "gotveren", "götveren", "pezevenk", "kahpe", "amina",
    "amına", "amcik", "amcık", "fuck", "shit", "bitch",
)
kullanici_soketleri = {}


def kullanici_banli_mi(kullanici):
    if not kullanici:
        return False
    return bool(getattr(kullanici, "is_banned", False) or kullanici.durum == "engellendi")


GECICI_POSTA_PARCALARI = (
    "tempmail", "10minutemail", "guerrillamail", "mailinator", "yopmail",
    "trashmail", "getnada", "temp-mail", "fakemail", "throwaway",
    "sharklasers", "maildrop", "dispostable", "guerrillamailblock",
)
ON_ODEME_MESAJI = (
    "Yeni katılımcı olduğunuz için 5. üründe ön ödeme yapmanız gerekmektedir; "
    "ön ödeme tamamlanana kadar yeni alım hakkınız durdurulmuştur"
)


def gecici_posta_mi(mail):
    adres = (mail or "").strip().lower()
    if "@" not in adres:
        return False
    alan = adres.split("@", 1)[1]
    return any(parca in alan for parca in GECICI_POSTA_PARCALARI)


def istek_cihaz_kodu(veri=None):
    veri = veri or {}
    gelen = (veri.get("cihaz_kodu") or request.cookies.get("halic_cihaz") or "").strip()
    if gelen:
        return gelen[:64]
    return get_device_fingerprint()


def _telefon_bicimleri(tel):
    ham = "".join(ch for ch in str(tel or "") if ch.isdigit())
    if not ham:
        return []
    bicimler = {ham}
    if ham.startswith("0"):
        bicimler.add(ham[1:])
    else:
        bicimler.add("0" + ham)
    if ham.startswith("90") and len(ham) > 10:
        bicimler.add(ham[2:])
        bicimler.add("0" + ham[2:])
    return [b for b in bicimler if b]


def kara_listeden_sil(kullanici):
    """Ban kalkınca bu telefon, e-posta, IP ve kullanıcıya ait kara liste satırlarını siler."""
    if not kullanici or not getattr(kullanici, "id", None):
        return
    tel = (kullanici.telefon or "").strip()
    posta = (kullanici.email or "").strip().lower()
    cihaz = (kullanici.cihaz_kodu or "").strip()
    ip = (kullanici.ip_adresi or "").strip()
    ad = (kullanici.ad_soyad or "").strip().lower()
    kosullar = [KaraListe.kaynak_id == kullanici.id]
    for bicim in _telefon_bicimleri(tel):
        kosullar.append(KaraListe.telefon == bicim)
    if posta:
        kosullar.append(func.lower(KaraListe.email) == posta)
    if cihaz:
        kosullar.append(KaraListe.cihaz_kodu == cihaz)
    if ip:
        kosullar.append(KaraListe.ip_adresi == ip)
    for satir in KaraListe.query.filter(or_(*kosullar)).all():
        db.session.delete(satir)
    if not ad:
        return
    for kolon in ("kullanici_adi", "ad_soyad", "kullanici_ad"):
        try:
            if IS_SQLITE:
                satirlar = db.session.execute(text("PRAGMA table_info(kara_liste)")).fetchall()
                var = any(str(satir[1]) == kolon for satir in satirlar)
            else:
                var = db.session.execute(
                    text(
                        "SELECT 1 FROM information_schema.columns "
                        "WHERE table_name = 'kara_liste' AND column_name = :kolon"
                    ),
                    {"kolon": kolon},
                ).first() is not None
        except Exception:
            var = False
        if not var:
            continue
        db.session.execute(
            text(
                f"DELETE FROM kara_liste WHERE lower({kolon}) = :ad "
                "AND (kaynak_id IS NULL OR kaynak_id = :id)"
            ),
            {"ad": ad, "id": kullanici.id},
        )


def _ayni_ban_kimlikleri(kullanici):
    kosullar = [Kullanici.id == kullanici.id]
    posta = (kullanici.email or "").strip().lower()
    telefonlar = _telefon_bicimleri(kullanici.telefon)
    if posta:
        kosullar.append(func.lower(Kullanici.email) == posta)
    if telefonlar:
        kosullar.append(Kullanici.telefon.in_(telefonlar))
    return Kullanici.query.filter(or_(*kosullar)).all()


def bani_kaldir(kullanici):
    if not kullanici:
        return
    for kayit in _ayni_ban_kimlikleri(kullanici):
        kayit.is_banned = False
        if (kayit.durum or "") == "engellendi":
            kayit.durum = "onayli"
            kayit.onayli_mi = True
        for kolon in ("banli", "askida", "aski", "askiya_alindi"):
            if not _kullanici_kolonu_var_mi(kolon):
                continue
            db.session.execute(
                text(f"UPDATE kullanici SET {kolon} = 0 WHERE id = :i"),
                {"i": kayit.id},
            )
        kara_listeden_sil(kayit)


def ban_kalintilarini_temizle():
    """Görünürde açık olup bayrağı veya kara listesi askıda kalmış kayıtları düzeltir."""
    try:
        acik = Kullanici.query.filter(
            or_(Kullanici.is_banned.is_(False), Kullanici.is_banned.is_(None)),
            Kullanici.durum != "engellendi",
        ).all()
        for kayit in acik:
            KaraListe.query.filter(KaraListe.kaynak_id == kayit.id).delete(
                synchronize_session=False
            )
        tutarsiz = Kullanici.query.filter(
            Kullanici.is_banned.is_(True),
            Kullanici.durum != "engellendi",
        ).all()
        for kayit in tutarsiz:
            bani_kaldir(kayit)
        db.session.commit()
    except Exception as hata:
        db.session.rollback()
        print(f"[BAN] kalinti temizlenemedi: {hata}", flush=True)


def kara_listeye_yaz(kullanici):
    if not kullanici:
        return
    telefon = (kullanici.telefon or "").strip() or None
    email = (kullanici.email or "").strip().lower() or None
    cihaz = (kullanici.cihaz_kodu or "").strip() or None
    ip = (kullanici.ip_adresi or "").strip() or None
    if not any((telefon, email, cihaz, ip)):
        return
    var = KaraListe.query.filter_by(
        telefon=telefon, email=email, cihaz_kodu=cihaz, ip_adresi=ip
    ).first()
    if var:
        return
    db.session.add(KaraListe(
        telefon=telefon,
        email=email,
        cihaz_kodu=cihaz,
        ip_adresi=ip,
        kaynak_id=kullanici.id,
    ))


def kara_liste_cakisma(telefon="", email="", cihaz="", ip=""):
    kosullar = []
    tel = (telefon or "").strip()
    posta = (email or "").strip().lower()
    cihaz_kodu = (cihaz or "").strip()
    adres = (ip or "").strip()
    if tel:
        kosullar.append(KaraListe.telefon == tel)
    if posta:
        kosullar.append(func.lower(KaraListe.email) == posta)
    if cihaz_kodu:
        kosullar.append(KaraListe.cihaz_kodu == cihaz_kodu)
    if adres:
        kosullar.append(KaraListe.ip_adresi == adres)
    if not kosullar:
        return None
    return KaraListe.query.filter(or_(*kosullar)).first()


def kimlik_engeli(kullanici=None, telefon="", email="", cihaz="", ip=""):
    if kullanici and kullanici_banli_mi(kullanici):
        kara_listeye_yaz(kullanici)
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
        return True
    if kullanici:
        return False
    tel = (telefon or "").strip()
    posta = (email or "").strip().lower()
    cihaz_kodu = (cihaz or "").strip()
    adres = (ip or "").strip()
    return kara_liste_cakisma(tel, posta, cihaz_kodu, adres) is not None


def on_odeme_kilitli_mi(kullanici):
    if not kullanici:
        return False
    odenmis = Urun.query.filter(
        Urun.kazanan_id == kullanici.id,
        Urun.silindi_mi.is_(False),
        Urun.siparis_durumu == "Odendi",
    ).count()
    if odenmis > 0:
        return False
    bekleyen = Urun.query.filter(
        Urun.kazanan_id == kullanici.id,
        Urun.silindi_mi.is_(False),
        or_(Urun.durum == "Satıldı", Urun.durum == "satildi"),
        Urun.siparis_durumu == "Odeme_Bekliyor",
    ).count()
    return bekleyen >= 4


def on_odeme_yaniti():
    return jsonify({
        "success": False,
        "on_odeme_gerekli": True,
        "mesaj": ON_ODEME_MESAJI,
        "yonlendir": "/pos",
    }), 403


def pey_yetkisi(kullanici):
    if not kullanici or kullanici.silindi_mi:
        return False, KAYIT_PEY_MESAJI, {"kayit_gerekli": True}
    if kullanici_banli_mi(kullanici):
        return False, BAN_MESAJI, {"ban": True}
    if not bool(getattr(kullanici, "is_verified", False)):
        return False, KAYIT_PEY_MESAJI, {"kayit_gerekli": True, "dogrulama_gerekli": True}
    return True, "", {}


def metin_uygunsuz_mu(metin):
    ham = str(metin or "").casefold()
    sik = re.sub(r"[^a-z0-9çğıöşü]", "", ham)
    for kelime in UYGUNSUZ_KELIMELER:
        k = kelime.casefold()
        if k in ham or k in sik:
            return True
    return False


def sokete_kullanici_bagla(sid, kullanici_id):
    try:
        kid = int(kullanici_id)
    except (TypeError, ValueError):
        return
    kullanici_soketleri.setdefault(kid, set()).add(sid)


def soketten_kullanici_kopar(sid):
    for sids in kullanici_soketleri.values():
        sids.discard(sid)


def kullanici_soketlerini_kes(kullanici_id):
    for sid in list(kullanici_soketleri.get(int(kullanici_id), ())):
        try:
            socketio.server.disconnect(sid)
        except Exception:
            pass
    kullanici_soketleri.pop(int(kullanici_id), None)


def kullaniciyi_otomatik_banla(kullanici):
    if not kullanici:
        return
    kullanici.is_banned = True
    kullanici.durum = "engellendi"
    kullanici.onayli_mi = False
    kara_listeye_yaz(kullanici)
    db.session.commit()
    socketio.emit(
        "kullanici_engellendi",
        {"kullanici_id": kullanici.id, "ban": True, "mesaj": BAN_MESAJI},
    )
    socketio.emit(
        "yeni_elestiri",
        {
            "kaynak": "ban",
            "tarih": time.strftime("%d.%m.%Y %H:%M"),
            "musteri_adi": kullanici.ad_soyad,
            "tur": "Otomatik Engel",
            "konu": "Uygunsuz davranış",
            "mesaj": "Uygunsuz davranış sebebiyle otomatik engellendi",
            "durum": "Yeni",
        },
        room="admin_room",
    )
    kullanici_soketlerini_kes(kullanici.id)


def otp_kodu_uret():
    return f"{random.randint(0, 999999):06d}"


def _smtp_gercek_socket():
    """Gevent yamalı soket, işletim sistemi ipliğinde hub'ı kilitler."""
    try:
        from gevent.monkey import get_original
        return get_original("socket")
    except Exception:
        return None


def _smtp_is_kilidi():
    kilit = getattr(_smtp_is_kilidi, "_kilit", None)
    if kilit is None:
        try:
            from gevent.monkey import get_original
            kilit = get_original("threading", "Lock")()
        except Exception:
            kilit = threading.Lock()
        _smtp_is_kilidi._kilit = kilit
    return kilit


def otp_eposta_gonder(alici, kod):
    print(f"[TEST-OTP] {kod}", flush=True)
    host = os.environ.get("SMTP_HOST", "").strip()
    if not host or not alici:
        print("[OTP] SMTP_HOST tanımlı değil; kod yalnızca test çıktısına yazıldı.", flush=True)
        return False
    try:
        import smtplib
        from email.message import EmailMessage
        ileti = EmailMessage()
        ileti["Subject"] = "HAMİDOCANLI doğrulama kodu"
        ileti["From"] = os.environ.get("SMTP_FROM", "").strip() or os.environ.get("SMTP_USER", "")
        ileti["To"] = alici
        ileti.set_content(
            f"HAMİDOCANLI doğrulama kodunuz: {kod}\n"
            "Kod 10 dakika geçerlidir."
        )
        port = int(os.environ.get("SMTP_PORT", "587") or 587)
        gercek_socket = _smtp_gercek_socket()
        eski_socket = smtplib.socket
        with _smtp_is_kilidi():
            if gercek_socket is not None:
                smtplib.socket = gercek_socket
            try:
                with smtplib.SMTP(host, port, timeout=8) as smtp:
                    if os.environ.get("SMTP_TLS", "1") != "0":
                        smtp.starttls()
                        if getattr(smtp, "sock", None) is not None:
                            smtp.sock.settimeout(8)
                    kullanici = os.environ.get("SMTP_USER", "")
                    sifre = os.environ.get("SMTP_PASSWORD", "")
                    if kullanici:
                        smtp.login(kullanici, sifre)
                    smtp.send_message(ileti)
            finally:
                smtplib.socket = eski_socket
        return True
    except Exception as hata:
        print(f"[OTP] E-posta gönderilemedi: {hata}", flush=True)
        return False


def otp_epostayi_bekletmeden_gonder(alici, kod):
    """Kod satırı kayda geçtikten sonra SMTP HTTP isteğini tutmasın."""
    host = os.environ.get("SMTP_HOST", "").strip()
    if not host or not alici:
        return otp_eposta_gonder(alici, kod)
    try:
        import gevent
        gevent.get_hub().threadpool.spawn(otp_eposta_gonder, alici, kod)
    except Exception as hata:
        print(f"[OTP] Arka plan e-posta başlatılamadı: {hata}", flush=True)
    return True


def otp_kaydet(kullanici):
    kod = otp_kodu_uret()
    bitis = suan_utc() + timedelta(minutes=10)
    kullanici.otp_code = kod
    kullanici.dogrulama_kodu = kod
    kullanici.otp_bitis = bitis
    kullanici.is_verified = False
    return kod


@app.route("/api/chat/mesaj-gonder", methods=["POST"])
def chat_mesaj_gonder():
    veri = request.json or {}
    if veri.get("dukkan"):
        dukkan = dukkan_dogrula(veri.get("dukkan"))
    else:
        dukkan = _aktif_yayin_dukkani() or "gumus"
    kullanici_id_raw = veri.get("kullanici_id") or veri.get("musteri_id") or session.get("kullanici_id") or session.get("musteri_id")
    kullanici_id = None
    if kullanici_id_raw not in (None, "", "null"):
        try:
            kullanici_id = int(kullanici_id_raw)
        except (TypeError, ValueError):
            kullanici_id = None
    kullanici = (veri.get("kullanici") or veri.get("username") or veri.get("user") or "Ziyaretçi").strip()
    mesaj = (veri.get("mesaj") or veri.get("message") or veri.get("comment") or "").strip()
    platform = veri.get("platform", "Web")

    if not mesaj:
        return jsonify({"success": False, "mesaj": "Boş mesaj gönderilemez."}), 400

    if kullanici_id:
        k_obj = db.session.get(Kullanici, kullanici_id)
        if k_obj and kullanici_banli_mi(k_obj):
            return jsonify({"success": False, "ban": True, "mesaj": BAN_MESAJI}), 403
        if k_obj and metin_uygunsuz_mu(mesaj):
            kullaniciyi_otomatik_banla(k_obj)
            return jsonify({
                "success": False,
                "ban": True,
                "mesaj": "Uygunsuz davranış sebebiyle otomatik engellendi",
            }), 403
    elif metin_uygunsuz_mu(mesaj):
        return jsonify({
            "success": False,
            "mesaj": "Bu mesaj yayın kurallarına aykırı olduğu için iletilmedi.",
        }), 403

    zaman_damgasi = time.strftime("%H:%M:%S")

    # Rakam veya Türkçe yazı tutarı: "7000", "10 bin", "yedi bin", "yedibin".
    teklif_tutari = turkce_tutar_coz(mesaj)

    oda = odalar[dukkan]
    aktif_urun_id = oda.get("aktif_urun_id")

    if teklif_tutari and teklif_tutari > 0 and aktif_urun_id:
        k_obj = db.session.get(Kullanici, kullanici_id) if kullanici_id else None
        uygun, uyari, ek = pey_yetkisi(k_obj)
        if not uygun:
            return jsonify({"success": False, "mesaj": uyari, **ek})

    yorum_verisi = {
        "platform": platform,
        "kullanici": kullanici,
        "mesaj": mesaj,
        "zaman": zaman_damgasi,
        "dukkan": dukkan,
    }
    socketio.emit("yeni_canli_yorum", yorum_verisi, room=dukkan)
    socketio.emit("yeni_canli_yorum", yorum_verisi, room="admin_room")
    _nabiz_dokun(dukkan)

    if teklif_tutari and teklif_tutari > 0 and aktif_urun_id:
        try:
            with oda_kilitleri[dukkan]:
                guncel_id = oda.get("aktif_urun_id")
                if not guncel_id or guncel_id != aktif_urun_id:
                    return jsonify({
                        "success": False,
                        "mesaj": "Sahne değişti. Pey uygulanmadı.",
                    })
                if oda["durum"].get("durum") == "Satıldı":
                    return jsonify({
                        "success": False,
                        "mesaj": "Bu ürün satılmıştır.",
                    })
                urun = db.session.get(Urun, guncel_id)
                if (
                    urun is None
                    or urun.silindi_mi
                    or (urun.durum or "") == "Satıldı"
                ):
                    return jsonify({
                        "success": False,
                        "mesaj": "Bu ürün satılmıştır veya sahnede değildir.",
                    })
                mevcut_fiyat = float(oda["durum"].get("pey") or 0)
                if teklif_tutari <= mevcut_fiyat:
                    return jsonify({
                        "success": False,
                        "mesaj": f"Teklif mevcut fiyattan ({int(mevcut_fiyat)} TL) yüksek olmalıdır!",
                    })
                olur, uyari = _pey_kabul_mu(oda, urun, teklif_tutari, mevcut_fiyat)
                if not olur:
                    return jsonify({"success": False, "mesaj": uyari})

                etiket_ad = f"[{platform}] {kullanici}"
                oda["durum"]["pey"] = teklif_tutari
                oda["durum"]["kazanan"] = etiket_ad
                oda["durum"]["kazanan_id"] = kullanici_id
                urun_adi = urun.urun_adi or ""
                urun.guncel_fiyat = teklif_tutari
                urun.kazanan_adi = etiket_ad
                urun.kazanan_id = kullanici_id
                db.session.add(urun)
                db.session.add(
                    Teklif(
                        dukkan_kodu=dukkan,
                        urun_id=urun.id,
                        musteri_id=kullanici_id,
                        musteri_adi=etiket_ad,
                        tutar=teklif_tutari,
                    )
                )
                db.session.commit()

                if oda.get("mevat_asama") == "karar":
                    oda["karar_pey_geldi"] = True
                elif _gizli_esige_vardi(oda, teklif_tutari):
                    _pazarlik_erken_sat(
                        dukkan,
                        oda,
                        urun,
                        etiket_ad,
                        kullanici_id,
                        teklif_tutari,
                        kullanici,
                    )
                    return jsonify({"success": True, "tip": "pey"})

                _pey_duyur(
                    dukkan,
                    {
                        "dukkan": dukkan,
                        "urun_id": guncel_id,
                        "pey": teklif_tutari,
                        "kazanan": etiket_ad,
                        "kazanan_id": kullanici_id,
                    },
                )
                _son_onbes_saniyeyi_yenile(dukkan, oda)
                anons_acilis = _acilis_tabani(oda, urun)
                anons_hemen = float(getattr(urun, "hemen_al_fiyati", 0) or 0)
                anons_aciklama = getattr(urun, "tanitim_yazisi", "") or ""
        except Exception as e:
            db.session.rollback()
            print(f"Pey işleme hatası: {e}", flush=True)
            return jsonify({"success": False, "mesaj": "Pey işlenemedi."})

        if not ahmet_sicak_soguk_seslendir(dukkan, oda, kullanici, teklif_tutari):
            ahmet_pey_reaksiyonunu_seslendir(
                dukkan,
                kullanici,
                teklif_tutari,
                urun_adi,
                anons_acilis,
                anons_hemen,
                anons_aciklama,
            )
        return jsonify({"success": True, "tip": "pey"})

    ahmet_usta_yoruma_cevap_ver(dukkan, kullanici, mesaj)
    return jsonify({"success": True, "tip": "mesaj"})


def _kopru_kabul():
    """Boş token dış köprüyü reddeder. Aynı sunucu, geçerli token veya yönetici oturumu geçer."""
    if session.get("is_admin") is True and session.get("admin_2fa_ok") is True:
        return True
    if _yerel_adres_mi(request.remote_addr):
        return True
    beklenen = (os.environ.get("ENTEGRASYON_TOKEN") or "").strip()
    if not beklenen:
        return False
    veri = request.get_json(silent=True) or {}
    gelen = (
        request.headers.get("X-Entegrasyon-Token")
        or request.headers.get("X-Mezat-Key")
        or str(veri.get("token") or "")
    )
    return _sabit_esit(str(gelen or "").strip(), beklenen)


def _aktif_yayin_dukkani(istenen=None):
    if istenen:
        kod = dukkan_dogrula(istenen)
        if (odalar.get(kod) or {}).get("aktif_urun_id"):
            return kod
    for kod, oda in odalar.items():
        if oda.get("aktif_urun_id") and oda.get("sayac_aktif"):
            return kod
    for kod, oda in odalar.items():
        if oda.get("aktif_urun_id"):
            return kod
    return None


@app.route("/api/tiktok-web-chat", methods=["POST"])
def api_tiktok_web_chat():
    if not _kopru_kabul():
        return jsonify({"success": False, "mesaj": "Köprü anahtarı geçersiz."}), 401
    veri = request.get_json(silent=True) or {}
    platform = veri.get("platform") or "TikTok"
    kullanici = veri.get("username") or veri.get("user") or veri.get("kullanici") or ""
    mesaj = veri.get("message") or veri.get("mesaj") or veri.get("comment") or ""
    try:
        import canli_yayin_havuzu as _havuz_kopru

        if _havuz_kopru.mukerrer_kapisi(platform, kullanici, mesaj):
            return jsonify({
                "success": True,
                "tip": "mukerrer",
                "pey": False,
                "mesaj": "Mükerrer yorum yutuldu.",
            })
    except Exception as hata:
        print(f"[KOPRU] mukerrer kontrol atlandi: {hata}", flush=True)
    return chat_mesaj_gonder()


@app.route("/api/hemen-al-tetikle", methods=["POST"])
def api_hemen_al_tetikle():
    if not _kopru_kabul():
        return jsonify({"success": False, "mesaj": "Köprü anahtarı geçersiz."}), 401
    veri = request.get_json(silent=True) or {}
    platform = str(veri.get("platform") or "TikTok")[:40]
    kullanici = str(veri.get("username") or veri.get("user") or "Misafir").strip()[:80] or "Misafir"
    dukkan = _aktif_yayin_dukkani(veri.get("dukkan"))
    if not dukkan:
        return jsonify({"success": False, "mesaj": "Aktif sahne yok."}), 409
    oda = odalar[dukkan]
    etiket_ad = f"[{platform}] {kullanici}"
    with oda_kilitleri[dukkan]:
        urun_id = oda.get("aktif_urun_id")
        urun = db.session.get(Urun, urun_id) if urun_id else None
        if urun is None or urun.silindi_mi or (urun.durum or "") == "Satıldı":
            return jsonify({"success": False, "mesaj": "Bu sahnede satılacak ürün yok."}), 409
        mevcut_pey = float(oda["durum"].get("pey") or urun.guncel_fiyat or urun.acilis_fiyati or 0)
        statik = float(urun.hemen_al_fiyati or 0)
        if statik > 0 and mevcut_pey >= statik:
            fiyat = round(mevcut_pey + max(100.0, round(mevcut_pey * 0.10)))
        elif statik > 0:
            fiyat = statik
        else:
            fiyat = round(mevcut_pey + max(100.0, round(mevcut_pey * 0.10)))
        oda["sayac_aktif"] = False
        oda["sayac_gorev_id"] += 1
        oda["sayac_kalan"] = 0
        _gizli_pazarligi_kapat(oda)
        oda["durum"]["durum"] = "Satıldı"
        _satis_kapanisini_isaretle(dukkan, oda)
        oda["durum"]["sure_bitis"] = 0
        oda["durum"]["kazanan"] = etiket_ad
        oda["durum"]["kazanan_id"] = None
        oda["durum"]["pey"] = fiyat
        biten_id = urun_id
        oda["aktif_urun_id"] = None
        _son_satisi_yaz(oda, etiket_ad, fiyat, biten_id)
        _satisi_kesinlestir(urun, etiket_ad, None, fiyat)
        OnTeklif.query.filter_by(urun_id=urun.id).delete()
        db.session.add(urun)
        db.session.commit()
        urunu_kazanana_sepete_ekle(urun.id, etiket_ad, None)
        _diger_canli_satis_kaydet(
            dukkan, urun, etiket_ad, None, fiyat, platform=platform,
        )
    _kopru_paket = {
        "dukkan": dukkan,
        "urun_id": biten_id,
        "satildi_mi": True,
        "kazanan": etiket_ad,
        "fiyat": fiyat,
        "mesaj": "Hemen al tamamlandı.",
    }
    _kopru_paket.update(_satis_olay_alanlari(urun, etiket_ad, None, fiyat))
    _iki_odayi("sayac_bitti", _kopru_paket, dukkan)
    socketio.emit(
        "yeni_canli_yorum",
        {
            "platform": platform,
            "kullanici": kullanici,
            "mesaj": "hemen al",
            "zaman": time.strftime("%H:%M:%S"),
            "dukkan": dukkan,
        },
        room=dukkan,
    )
    ahmet_usta_anons_yap(
        dukkan,
        ahmet_satis_cumlesi(
            getattr(urun, "lot_no", ""),
            getattr(urun, "urun_adi", "") or "Eser",
            kullanici,
        ),
        tur="satis",
    )
    if not oda.get("otonom_aktif"):
        _sahneyi_bosa_al(dukkan, "satildi", sesi_kes=False)
    return jsonify({"success": True, "dukkan": dukkan, "fiyat": fiyat, "kazanan": etiket_ad})


@app.route("/api/otomatik-urun-ekle", methods=["POST"])
def api_otomatik_urun_ekle():
    anahtar = (getattr(Config, "MEZAT_API_KEY", "") or os.environ.get("ENTEGRASYON_TOKEN") or "").strip()
    gelen = (request.headers.get("X-Mezat-Key") or "").strip()
    if not anahtar or not _sabit_esit(gelen, anahtar):
        return jsonify({"success": False, "mesaj": "Ürün anahtarı geçersiz."}), 401
    veri = request.get_json(silent=True) or {}
    dukkan = dukkan_dogrula(veri.get("dukkan") or "karma")
    ad = str(veri.get("ad") or veri.get("baslik") or veri.get("urun_adi") or "").strip()
    if not ad:
        return jsonify({"success": False, "mesaj": "Ürün adı gerekli."}), 400
    try:
        fiyat = float(veri.get("fiyat") or veri.get("acilis_fiyati") or 0)
    except (TypeError, ValueError):
        fiyat = 0.0
    try:
        hemen = float(veri.get("hemen_al_fiyat") or veri.get("hemen_al_fiyati") or 0)
    except (TypeError, ValueError):
        hemen = 0.0
    ham_medya = veri.get("fotograflar") or veri.get("medya") or veri.get("medya_urls") or []
    if isinstance(ham_medya, str):
        ham_medya = [ham_medya]
    fotograflar = [str(oge).strip() for oge in ham_medya if str(oge or "").strip()][:12]
    video = str(veri.get("video") or "").strip()
    try:
        en_yuksek_lot = (
            db.session.query(func.max(Urun.lot_no))
            .filter(Urun.dukkan_kodu == dukkan, Urun.silindi_mi.is_(False))
            .scalar()
        )
        lot_no = int(veri.get("lot") or 0) or ((en_yuksek_lot or 0) + 1)
        yeni = Urun(
            dukkan_kodu=dukkan,
            lot_no=lot_no,
            urun_adi=ad[:200],
            kategori=str(veri.get("kategori") or "Genel")[:100],
            acilis_fiyati=fiyat,
            guncel_fiyat=fiyat,
            hemen_al_fiyati=hemen,
            tanitim_yazisi=str(veri.get("tanitim_yazisi") or veri.get("aciklama") or ""),
            fotograflar=fotograflar,
            video=video,
            durum="Aktif",
            silindi_mi=False,
            kaynak_tipi="otomatik",
        )
        db.session.add(yeni)
        db.session.commit()
        return jsonify({
            "success": True,
            "dukkan": dukkan,
            "lot_no": lot_no,
            "id": yeni.id,
        })
    except Exception as hata:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": str(hata)}), 500


@app.route("/api/izleyici/bas-konus-ses", methods=["POST"])
def izleyici_bas_konus_ses():
    kullanici_id = request.form.get("kullanici_id")
    dukkan = dukkan_dogrula(request.form.get("dukkan", "gumus"))

    kullanici = db.session.get(Kullanici, int(kullanici_id)) if kullanici_id else None

    if not kullanici or kullanici.silindi_mi:
        return jsonify({"success": False, "mesaj": "Kullanıcı kaydı bulunamadı."}), 403

    if kullanici_banli_mi(kullanici):
        return jsonify({"success": False, "ban": True, "mesaj": BAN_MESAJI}), 403

    ses_dosyasi = request.files.get("ses")
    if not ses_dosyasi:
        return jsonify({"success": False, "mesaj": "Ses verisi alınamadı."}), 400

    try:
        url, dosya_adi = kaydet_guvenli_dosya(ses_dosyasi)
        tam_yol = os.path.join(app.config["UPLOAD_FOLDER"], dosya_adi)

        def _bota_izleyici_ses_ilet():
            try:
                if os.path.exists(tam_yol):
                    with open(tam_yol, "rb") as f:
                        requests.post(
                            f"{BOT_API_URL}/izleyici_ses_isle",
                            files={"ses": f},
                            data={"dukkan": dukkan, "kullanici": kullanici.ad_soyad},
                            timeout=8.0,
                        )
            except Exception as ex:
                print(f"⚠️ İzleyici Ses İletim Hatası: {ex}")

        socketio.start_background_task(_bota_izleyici_ses_ilet)
        return jsonify({"success": True, "mesaj": "Sesiniz iletildi."})
    except Exception as e:
        return jsonify({"success": False, "mesaj": str(e)}), 500


@app.route("/api/admin/bas-konus-ses", methods=["POST"])
@admin_required
def admin_bas_konus_ses():
    ses_dosyasi = request.files.get("ses")
    dukkan = dukkan_dogrula(request.form.get("dukkan", "gumus"))

    if not ses_dosyasi:
        return jsonify({"success": False, "mesaj": "Ses verisi alınamadı."}), 400

    try:
        os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
        url, dosya_adi = kaydet_guvenli_dosya(ses_dosyasi)
        tam_yol = os.path.join(app.config["UPLOAD_FOLDER"], dosya_adi)

        def _bota_ses_ilet():
            try:
                if os.path.exists(tam_yol):
                    with open(tam_yol, "rb") as f:
                        requests.post(
                            f"{BOT_API_URL}/admin_ses_isle",
                            files={"ses": f},
                            data={"dukkan": dukkan},
                            timeout=8.0,
                        )
            except Exception as ex:
                print(f"⚠️ Ses İletim Hatası: {ex}")

        socketio.start_background_task(_bota_ses_ilet)
        return jsonify({"success": True, "mesaj": "Ses mezat sunucusuna iletildi."})
    except Exception as e:
        return jsonify({"success": False, "mesaj": str(e)}), 500


@app.route("/api/bot/ahmet-usta-yanit", methods=["POST"])
def bot_ahmet_usta_yanit():
    veri = request.json or {}
    dukkan = dukkan_dogrula(veri.get("dukkan", "gumus"))
    yanit = veri.get("yanit", "")

    if yanit:
        ahmet_usta_anons_yap(dukkan, yanit, ekrana_yaz=False)

    return jsonify({"success": True})


# ==========================================
# YASAL ÜRÜN ALIM & KONSİNYE SÖZLEŞMESİ ROTALARI
# ==========================================
@app.route("/admin/sozlesme-ekle", methods=["POST"])
@admin_required
def admin_sozlesme_ekle():
    try:
        veri = request.json or {}
        teslim_eden = (veri.get("ad_soyad") or "").strip()
        tc = (veri.get("tc") or "").strip()
        tel = (veri.get("tel") or "").strip()
        urun_ad = (veri.get("urun_adi") or "").strip()

        if not teslim_eden or not tc or not urun_ad:
            return jsonify({
                "success": False,
                "mesaj": "Teslim eden adı, TC ve Ürün adı zorunludur!",
            }), 400

        yeni_no = f"HLCS-{int(time.time())}"
        yeni_sozlesme = UrunAlimSozlesmesi(
            sozlesme_no=yeni_no,
            teslim_eden_ad=teslim_eden,
            teslim_eden_tc=tc,
            teslim_eden_tel=tel,
            teslim_eden_iban=veri.get("iban", ""),
            teslim_eden_adres=veri.get("adres", ""),
            urun_adi=urun_ad,
            kategori=veri.get("kategori", "Antika"),
            ekspertiz_notu=veri.get("ekspertiz_notu", ""),
            tahmini_deger=float(veri.get("tahmini_deger") or 0.0),
            komisyon_orani=float(veri.get("komisyon") or 15.0),
            yasal_taahhut=True,
        )
        db.session.add(yeni_sozlesme)
        db.session.commit()
        return jsonify({
            "success": True,
            "mesaj": "Sözleşme başarıyla kaydedildi.",
            "sozlesme_no": yeni_no,
            "id": yeni_sozlesme.id,
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": str(e)}), 500


@app.route("/admin/sozlesmeler-listele", methods=["GET"])
@admin_required
def admin_sozlesmeler_listele():
    try:
        liste = (
            UrunAlimSozlesmesi.query.order_by(UrunAlimSozlesmesi.id.desc())
            .limit(100)
            .all()
        )
        return jsonify({
            "success": True,
            "sozlesmeler": [
                {
                    "id": s.id,
                    "no": s.sozlesme_no,
                    "ad": s.teslim_eden_ad,
                    "tc": s.teslim_eden_tc,
                    "tel": s.teslim_eden_tel,
                    "urun": s.urun_adi,
                    "deger": s.tahmini_deger,
                    "komisyon": s.komisyon_orani,
                    "tarih": (
                        s.olusturma_tarihi.strftime("%d.%m.%Y %H:%M")
                        if s.olusturma_tarihi
                        else "-"
                    ),
                }
                for s in liste
            ],
        })
    except Exception as e:
        return jsonify({"success": False, "sozlesmeler": [], "hata": str(e)})


@app.route("/admin/sozlesme-detay/<int:sozlesme_id>", methods=["GET"])
@admin_required
def admin_sozlesme_detay(sozlesme_id):
    s = db.session.get(UrunAlimSozlesmesi, sozlesme_id)
    if not s:
        return jsonify({"success": False, "mesaj": "Belge bulunamadı."}), 404
    return jsonify({
        "success": True,
        "sozlesme": {
            "id": s.id,
            "no": s.sozlesme_no,
            "ad": s.teslim_eden_ad,
            "tc": s.teslim_eden_tc,
            "tel": s.teslim_eden_tel,
            "iban": s.teslim_eden_iban,
            "adres": s.teslim_eden_adres,
            "urun": s.urun_adi,
            "kategori": s.kategori,
            "ekspertiz_notu": s.ekspertiz_notu,
            "deger": s.tahmini_deger,
            "komisyon": s.komisyon_orani,
            "tarih": (
                s.olusturma_tarihi.strftime("%d.%m.%Y")
                if s.olusturma_tarihi
                else "-"
            ),
        },
    })


# ==========================================
# SEPET, SİPARİŞ VE ÖDEME ROTALARI
# ==========================================
@app.route("/sepete-ekle", methods=["POST"])
def sepete_ekle():
    veri = request.json or {}
    musteri_id = veri.get("musteri_id")
    urun_id = veri.get("urun_id")

    if not musteri_id or not urun_id:
        return jsonify({
            "success": False, "mesaj": "Müşteri ve ürün bilgisi zorunludur.",
        })

    try:
        musteri_no = int(musteri_id)
        urun_no = int(urun_id)
    except (ValueError, TypeError):
        return jsonify({
            "success": False,
            "mesaj": "Geçersiz müşteri veya ürün bilgisi.",
        }), 400

    kullanici = db.session.get(Kullanici, musteri_no)
    urun = db.session.get(Urun, urun_no)

    if not kullanici or not urun:
        return jsonify({
            "success": False, "mesaj": "Kullanıcı veya ürün bulunamadı.",
        })

    if kimlik_engeli(kullanici, cihaz=istek_cihaz_kodu(veri), ip=get_client_ip()):
        return jsonify({"success": False, "ban": True, "mesaj": BAN_MESAJI}), 403
    if on_odeme_kilitli_mi(kullanici):
        return on_odeme_yaniti()

    uygun, stok_mesaj = stok_satisa_uygun_mu(urun)
    if not uygun:
        return jsonify({"success": False, "mesaj": stok_mesaj})

    var_mi = SepetItem.query.filter_by(
        musteri_id=kullanici.id, urun_id=urun.id
    ).first()
    if var_mi:
        return jsonify({
            "success": False, "mesaj": "Bu ürün zaten sepetinizde ekli.",
        })

    yeni_item = SepetItem(musteri_id=kullanici.id, urun_id=urun.id)
    db.session.add(yeni_item)
    db.session.commit()
    return jsonify({"success": True, "mesaj": "Ürün sepetinize eklendi."})


@app.route("/sepetten-cikar", methods=["POST"])
def sepetten_cikar():
    veri = request.json or {}
    musteri_id = veri.get("musteri_id")
    urun_id = veri.get("urun_id")
    sepet_id = veri.get("sepet_id")

    item = None
    try:
        if sepet_id:
            item = db.session.get(SepetItem, int(sepet_id))
        elif musteri_id and urun_id:
            item = SepetItem.query.filter_by(
                musteri_id=int(musteri_id), urun_id=int(urun_id)
            ).first()
    except (ValueError, TypeError):
        return jsonify({
            "success": False,
            "mesaj": "Geçersiz sepet bilgisi.",
        }), 400

    if item:
        db.session.delete(item)
        db.session.commit()
        return jsonify({"success": True, "mesaj": "Ürün sepetten çıkarıldı."})

    return jsonify({"success": False, "mesaj": "Ürün sepetinizde bulunamadı."})


@app.route("/sepet-getir/<int:musteri_id>", methods=["GET"])
def sepet_getir(musteri_id):
    kullanici = db.session.get(Kullanici, musteri_id) if musteri_id > 0 else None
    url_ad = request.args.get("ad", "").strip()

    if not kullanici and url_ad:
        saf_ad = saf_isim_temizle(url_ad)
        kullanici = (
            Kullanici.query.filter(
                Kullanici.silindi_mi.is_(False), Kullanici.ad_soyad.ilike(saf_ad)
            ).first()
        )

    items = []
    if kullanici:
        items = SepetItem.query.filter_by(musteri_id=kullanici.id).all()

    ekli_urun_idler = set()
    sepet_listesi = []
    ara_toplam = 0.0

    for it in items:
        u = db.session.get(Urun, it.urun_id)
        if u and not u.silindi_mi:
            ekli_urun_idler.add(u.id)
            fiyat = float(
                u.guncel_fiyat
                if (u.guncel_fiyat and u.guncel_fiyat > 0)
                else (u.acilis_fiyati or 0)
            )
            ara_toplam += fiyat
            sepet_listesi.append({
                "sepet_id": it.id,
                "dukkan": u.dukkan_kodu,
                "urun_id": u.id,
                "lot": u.lot_no,
                "ad": u.urun_adi,
                "fiyat": fiyat,
                "gorsel": (
                    u.fotograflar[0]
                    if (u.fotograflar and len(u.fotograflar) > 0)
                    else (u.video or "")
                ),
            })

    if kullanici:
        kazanilan_satilanlar = Urun.query.filter(
            or_(Urun.durum == "Satıldı", Urun.durum == "satildi"),
            Urun.silindi_mi.is_(False),
            Urun.kazanan_id == kullanici.id,
        ).all()

        for u in kazanilan_satilanlar:
            if u.id not in ekli_urun_idler:
                fiyat = float(
                    u.guncel_fiyat
                    if (u.guncel_fiyat and u.guncel_fiyat > 0)
                    else (u.acilis_fiyati or 0)
                )
                ara_toplam += fiyat
                sepet_listesi.append({
                    "sepet_id": 0,
                    "dukkan": u.dukkan_kodu,
                    "urun_id": u.id,
                    "lot": u.lot_no,
                    "ad": u.urun_adi,
                    "fiyat": fiyat,
                    "gorsel": (
                        u.fotograflar[0]
                        if (u.fotograflar and len(u.fotograflar) > 0)
                        else (u.video or "")
                    ),
                })

    from diger_canli_sahne import (
        kargo_hak_edisi_var,
        komisyon_oranlarini_oku,
        kumbara_hesapla,
    )

    oranlar = komisyon_oranlarini_oku(
        [kalem.get("urun_id") for kalem in sepet_listesi]
    )
    ozet = kumbara_hesapla(
        ara_toplam,
        komisyon_oranlari=oranlar,
        hak_edis=kargo_hak_edisi_var(kullanici.id if kullanici else 0),
    )
    return jsonify({
        "success": True,
        "urunler": sepet_listesi,
        "ara_toplam": ozet["toplam_tutar"],
        "toplam_tutar": ozet["toplam_tutar"],
        "kdv_tutari": 0,
        "kargo_ucreti": ozet["kargo_ucreti"],
        "kargo_net": ozet["kargo_net"],
        "kargo_destegi": ozet["kargo_destegi"],
        "web_kargo_destegi": ozet["web_kargo_destegi"],
        "puan_kargo_destegi": ozet["puan_kargo_destegi"],
        "kargo_destek_yuzde": ozet["kargo_destek_yuzde"],
        "kargo_destek_etiket": ozet["kargo_destek_etiket"],
        "kargo_hak_edisi": ozet["kargo_hak_edisi"],
        "net_odenecek": ozet["net_odenecek"],
        "kargo_bilgi": ozet["kargo_destek_etiket"],
        "genel_toplam": ozet["net_odenecek"],
    })


@app.route("/odeme-baslat", methods=["POST"])
def odeme_baslat():
    veri = request.json or {}
    musteri_id = veri.get("musteri_id")
    ad = (veri.get("ad") or "").strip()
    tel = (veri.get("tel") or "").strip()
    adres = (veri.get("adres") or "").strip()

    if not musteri_id and (not ad or not tel):
        return jsonify({
            "success": False,
            "mesaj": "Ödemeyi tamamlamak için lütfen ad ve telefon bilgilerinizi giriniz.",
        })

    kullanici = None
    if musteri_id:
        try:
            kullanici = db.session.get(Kullanici, int(musteri_id))
        except (ValueError, TypeError):
            return jsonify({
                "success": False,
                "mesaj": "Geçersiz müşteri bilgisi.",
            }), 400
    elif tel:
        kullanici = Kullanici.query.filter_by(telefon=tel).first()

    if not kullanici and ad and tel:
        kullanici = Kullanici(
            ad_soyad=ad,
            telefon=tel,
            adres=adres,
            durum="onayli",
            onayli_mi=True,
            cihaz_kodu=get_device_fingerprint(),
        )
        db.session.add(kullanici)
        db.session.commit()

    kurumsal = {}
    try:
        kurumsal = kurumsal_bilgileri_oku() or {}
    except Exception:
        db.session.rollback()
        kurumsal = {}

    return jsonify({
        "success": True,
        "musteri_id": kullanici.id if kullanici else None,
        "durum": "Odeme_Bekliyor",
        "odeme": "Havale/EFT",
        "mesaj": (
            "Ödeme henüz tahsil edilmedi. Sipariş Odeme_Bekliyor durumunda kalır. "
            "Havale veya EFT açıklamasına adınızı yazın; tutar onaylanınca yönetici tahsilatı kapatır."
        ),
        "banka": kurumsal.get("bankaAdi") or "",
        "alici": kurumsal.get("aliciAdi") or "",
        "iban": kurumsal.get("iban") or "",
        "yonlendir": "/pos",
    })


_POS_KILIT = threading.Lock()


def _pos_siparis_dosyasi():
    os.makedirs(os.path.join(basedir, "instance"), exist_ok=True)
    return os.path.join(basedir, "instance", "pos_siparisler.json")


def _pos_siparisleri_oku():
    try:
        with open(_pos_siparis_dosyasi(), "r", encoding="utf-8") as f:
            gelen = json.load(f)
    except (OSError, ValueError):
        return []
    return gelen if isinstance(gelen, list) else []


@app.route("/pos")
def pos_ekrani():
    return render_template("pos.html")


def _pos_yazan_kim():
    """Yönetici oturumu veya giriş yapmış üye. Kimliksiz istek dosyaya yazamaz."""
    if session.get("is_admin") is True and session.get("admin_2fa_ok") is True:
        return "admin"
    if _entegrasyon_tokeni_gecerli():
        return "admin"
    try:
        oturum_id = int(session.get("kullanici_id") or session.get("musteri_id") or 0)
    except (TypeError, ValueError):
        oturum_id = 0
    if oturum_id <= 0:
        return None
    kullanici = db.session.get(Kullanici, oturum_id)
    if not kullanici or kullanici.silindi_mi or kullanici_banli_mi(kullanici):
        return None
    return oturum_id


@app.route("/pos/siparis-onayla", methods=["POST"])
def pos_siparis_onayla():
    yazan = _pos_yazan_kim()
    if yazan is None:
        return jsonify({
            "success": False,
            "mesaj": "Sipariş kaydı için geçerli üye oturumu veya yönetici girişi gerekir.",
        }), 403
    veri = request.get_json(silent=True) or {}
    ad = str(veri.get("ad") or veri.get("ad_soyad") or "").strip()
    telefon = str(veri.get("telefon") or veri.get("tel") or "").strip()
    adres = str(veri.get("adres") or "").strip()
    urunler = veri.get("urunler") if isinstance(veri.get("urunler"), list) else []
    try:
        genel_toplam = round(float(veri.get("genel_toplam") or veri.get("toplam") or 0), 2)
    except (TypeError, ValueError):
        genel_toplam = 0.0
    try:
        ara_toplam = round(float(veri.get("ara_toplam") or 0), 2)
    except (TypeError, ValueError):
        ara_toplam = 0.0
    try:
        kdv_tutari = round(float(veri.get("kdv_tutari") or 0), 2)
    except (TypeError, ValueError):
        kdv_tutari = 0.0
    try:
        kargo_ucreti = round(float(veri.get("kargo_ucreti") or 0), 2)
    except (TypeError, ValueError):
        kargo_ucreti = 0.0

    if not ad or not telefon or not adres:
        return jsonify({
            "success": False,
            "mesaj": "Ad soyad, telefon ve teslimat adresi zorunludur.",
        }), 400
    if not urunler:
        return jsonify({"success": False, "mesaj": "Sepetiniz boş. Sipariş kaydedilemedi."}), 400

    from diger_canli_sahne import (
        kargo_hak_edisi_var,
        komisyon_oranlarini_oku,
        kumbara_hesapla,
    )

    fiyatlar = []
    idler = []
    for kalem in urunler:
        if not isinstance(kalem, dict):
            continue
        try:
            uid = int(kalem.get("urun_id") or 0)
        except (TypeError, ValueError):
            uid = 0
        if uid > 0:
            urun_kaydi = db.session.get(Urun, uid)
            if urun_kaydi is not None and not urun_kaydi.silindi_mi:
                fiyatlar.append(float(
                    urun_kaydi.guncel_fiyat
                    if (urun_kaydi.guncel_fiyat and urun_kaydi.guncel_fiyat > 0)
                    else (urun_kaydi.acilis_fiyati or 0)
                ))
                idler.append(uid)
                continue
        try:
            fiyatlar.append(float(kalem.get("fiyat") or 0))
        except (TypeError, ValueError):
            fiyatlar.append(0.0)
        idler.append(0)
    try:
        siparis_musteri = int(veri.get("musteri_id") or 0)
    except (TypeError, ValueError):
        siparis_musteri = 0
    if not isinstance(yazan, str):
        siparis_musteri = yazan
    kargo_ozet = kumbara_hesapla(
        sum(fiyatlar),
        komisyon_oranlari=komisyon_oranlarini_oku(idler),
        hak_edis=kargo_hak_edisi_var(siparis_musteri),
    )
    ara_toplam = kargo_ozet["toplam_tutar"]
    kargo_ucreti = kargo_ozet["kargo_ucreti"]
    if kdv_tutari < 0:
        kdv_tutari = 0.0
    genel_toplam = round(kargo_ozet["net_odenecek"] + kdv_tutari, 2)

    siparis_no = "SIP-" + datetime.now().strftime("%Y%m%d") + "-" + uuid.uuid4().hex[:6].upper()
    kayit = {
        "siparis_no": siparis_no,
        "tarih": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "musteri_id": veri.get("musteri_id") if yazan == "admin" else yazan,
        "ad": ad,
        "telefon": telefon,
        "adres": adres,
        "urunler": urunler,
        "ara_toplam": ara_toplam,
        "kdv_tutari": kdv_tutari,
        "kargo_ucreti": kargo_ucreti,
        "kargo_destegi": kargo_ozet["kargo_destegi"],
        "kargo_destek_yuzde": kargo_ozet["kargo_destek_yuzde"],
        "genel_toplam": genel_toplam,
        "odeme": "Havale/EFT",
        "durum": "Havale Bekleniyor",
    }
    try:
        with _POS_KILIT:
            liste = _pos_siparisleri_oku()
            liste.append(kayit)
            with open(_pos_siparis_dosyasi(), "w", encoding="utf-8") as f:
                json.dump(liste, f, ensure_ascii=False, indent=2)
    except OSError:
        return jsonify({"success": False, "mesaj": "Sipariş kaydedilemedi."}), 500

    return jsonify({
        "success": True,
        "siparis_no": siparis_no,
        "mesaj": "Siparişiniz alındı. Havale açıklamasına sipariş numaranızı yazınız.",
    })


# ==========================================
# ÇOKLU ODA PEY VERME VE HEMEN AL
# ==========================================
@app.route("/pey-ver", methods=["POST"])
def pey_ver():
    veri = request.json or {}
    client_ip = get_client_ip()

    dukkan = dukkan_dogrula(veri.get("dukkan", "gumus"))
    oda = odalar[dukkan]

    musteri_id = veri.get("musteri_id") or veri.get("kullanici_id") or session.get("kullanici_id") or session.get("musteri_id")
    if not _rate_limit_kontrol("pey:" + str(musteri_id or "yok") + ":" + client_ip, 3, 2):
        return jsonify({
            "success": False,
            "mesaj": "Çok hızlı pey denemesi. Birkaç saniye sonra tekrar deneyin.",
        }), 429
    musteri_adi = (veri.get("musteri_adi") or veri.get("isim") or "").strip()
    telefon = (veri.get("telefon") or "").strip()

    kullanici = None
    if musteri_id:
        try:
            kullanici = db.session.get(Kullanici, int(musteri_id))
        except (ValueError, TypeError):
            return jsonify({
                "success": False,
                "mesaj": "Geçersiz müşteri bilgisi.",
            }), 400
    elif telefon:
        kullanici = Kullanici.query.filter_by(telefon=telefon).first()
    elif musteri_adi:
        saf_istek = saf_isim_temizle(musteri_adi)
        kullanici = (
            Kullanici.query.filter(
                Kullanici.silindi_mi.is_(False), Kullanici.ad_soyad.ilike(saf_istek)
            ).first()
        )

    if not kullanici or kullanici.silindi_mi:
        return jsonify({
            "success": False,
            "kayit_gerekli": True,
            "mesaj": KAYIT_PEY_MESAJI,
        })

    if kullanici_banli_mi(kullanici):
        return jsonify({"success": False, "ban": True, "mesaj": BAN_MESAJI}), 403

    if not bool(getattr(kullanici, "is_verified", False)):
        return jsonify({
            "success": False,
            "kayit_gerekli": True,
            "dogrulama_gerekli": True,
            "mesaj": KAYIT_PEY_MESAJI,
        })

    if kimlik_engeli(
        kullanici,
        telefon=telefon,
        cihaz=istek_cihaz_kodu(veri),
        ip=client_ip,
    ):
        return jsonify({"success": False, "ban": True, "mesaj": BAN_MESAJI}), 403
    if on_odeme_kilitli_mi(kullanici):
        return on_odeme_yaniti()

    etiket_ad = f"[Web] {kullanici.ad_soyad}"
    raw_uid = veri.get("urun_id") or oda["aktif_urun_id"]
    try:
        urun_id = int(raw_uid) if raw_uid else oda["aktif_urun_id"]
    except Exception:
        urun_id = oda["aktif_urun_id"]

    if not urun_id:
        return jsonify({
            "success": False, "mesaj": "Bu dükkanda şu an aktif bir mezat yok!",
        })

    with oda_kilitleri[dukkan]:
        try:
            sorgu = Urun.query
            if not IS_SQLITE:
                sorgu = sorgu.with_for_update()
            urun = sorgu.filter_by(id=urun_id).first()

            if (
                not urun
                or urun.silindi_mi
                or urun.durum == "Satıldı"
                or oda["durum"].get("durum") == "Satıldı"
            ):
                return jsonify({
                    "success": False,
                    "mesaj": "⚠️ Bu ürün satılmıştır veya aktif mezatta değildir!",
                })

            islem = veri.get("islem", "pey")

            if islem == "hemen_al":
                try:
                    from diger_canli_sahne import kaynak_mi as _canli_kaynak_mi
                except Exception:
                    _canli_kaynak_mi = None
                if (
                    _canli_kaynak_mi is not None
                    and _canli_kaynak_mi(urun)
                    and float(urun.hemen_al_fiyati or 0) <= 0
                ):
                    return jsonify({
                        "success": False,
                        "mesaj": "Bu canlı üründe hemen al fiyatı tanımlı değil.",
                    })
                uygun, stok_mesaj = stok_satisa_uygun_mu(
                    urun, haric_musteri_id=kullanici.id
                )
                if not uygun:
                    return jsonify({"success": False, "mesaj": stok_mesaj})

                statik_hemen_al = float(urun.hemen_al_fiyati or 0.0)
                mevcut_pey = float(
                    oda["durum"].get("pey", 0.0)
                    or urun.guncel_fiyat
                    or urun.acilis_fiyati
                    or 0.0
                )

                if statik_hemen_al > 0 and mevcut_pey >= statik_hemen_al:
                    artis = max(100.0, round(mevcut_pey * 0.10))
                    hemen_al_fiyat = round(mevcut_pey + artis)
                elif statik_hemen_al > 0:
                    hemen_al_fiyat = statik_hemen_al
                else:
                    artis = max(100.0, round(mevcut_pey * 0.10))
                    hemen_al_fiyat = round(mevcut_pey + artis)

                oda["sayac_aktif"] = False
                oda["sayac_gorev_id"] += 1
                oda["sayac_kalan"] = 0
                _gizli_pazarligi_kapat(oda)
                urun.durum = "Satıldı"
                urun.guncel_fiyat = hemen_al_fiyat
                urun.kazanan_adi = etiket_ad
                urun.kazanan_id = kullanici.id

                oda["durum"]["durum"] = "Satıldı"
                oda["durum"]["sure_bitis"] = 0
                oda["durum"]["kazanan"] = etiket_ad
                oda["durum"]["kazanan_id"] = kullanici.id
                oda["durum"]["pey"] = hemen_al_fiyat
                _satis_kapanisini_isaretle(dukkan, oda)
                biten_id = oda["aktif_urun_id"]
                oda["aktif_urun_id"] = None
                _son_satisi_yaz(oda, etiket_ad, hemen_al_fiyat, biten_id)

                yeni_teklif = Teklif(
                    dukkan_kodu=dukkan,
                    urun_id=urun.id,
                    musteri_id=kullanici.id,
                    musteri_adi=etiket_ad,
                    tutar=hemen_al_fiyat,
                )
                db.session.add(yeni_teklif)
                db.session.add(urun)
                OnTeklif.query.filter_by(urun_id=urun.id).delete()
                _satisi_kesinlestir(urun, etiket_ad, kullanici.id, hemen_al_fiyat)
                db.session.commit()
                _havuz_kaynagini_dusur(urun)

                urunu_kazanana_sepete_ekle(urun.id, etiket_ad, kullanici.id)
                _diger_canli_satis_kaydet(
                    dukkan, urun, etiket_ad, kullanici.id, hemen_al_fiyat, platform="Web",
                )

                _pey_duyur(
                    dukkan,
                    {
                        "urun_id": urun.id,
                        "pey": hemen_al_fiyat,
                        "kazanan": etiket_ad,
                        "kazanan_id": kullanici.id,
                    },
                )
                _hemen_paket = {
                    "dukkan": dukkan,
                    "urun_id": biten_id,
                    "satildi_mi": True,
                    "kazanan": etiket_ad,
                    "kazanan_id": kullanici.id,
                    "fiyat": hemen_al_fiyat,
                }
                _hemen_paket.update(_satis_olay_alanlari(
                    urun, etiket_ad, kullanici.id, hemen_al_fiyat,
                ))
                _iki_odayi("sayac_bitti", _hemen_paket, dukkan)
                bota_haber_ver(
                    "satis_bitti",
                    {
                        "dukkan": dukkan,
                        "kazanan": etiket_ad,
                        "fiyat": hemen_al_fiyat,
                    },
                )
                ahmet_usta_anons_yap(
                    dukkan,
                    ahmet_satis_cumlesi(urun.lot_no, urun.urun_adi, kullanici.ad_soyad),
                    tur="satis",
                )
                _otonom_disi_satisi_bosalt(dukkan, oda)
                bota_haber_ver("ahmet_sifirla", {"dukkan": dukkan})

                _admin_satisi_duyur(dukkan, biten_id, etiket_ad, hemen_al_fiyat, "hemen_al")
                return jsonify({
                    "success": True,
                    "guncel_fiyat": hemen_al_fiyat,
                    "kazanan": etiket_ad,
                })

            if islem == "pey":
                mevcut_fiyat = float(
                    oda["durum"]["pey"]
                    if (oda["durum"].get("pey") and float(oda["durum"]["pey"]) > 0)
                    else (urun.guncel_fiyat or urun.acilis_fiyati or 0.0)
                )

                miktar = float(veri.get("miktar", 0))

                if miktar <= 0:
                    try:
                        from diger_canli_sahne import asgari_pey as _canli_asgari_pey
                        from diger_canli_sahne import kaynak_mi as _canli_kaynak_mi
                    except Exception:
                        _canli_kaynak_mi = None
                    if (
                        _canli_kaynak_mi is not None
                        and _canli_kaynak_mi(urun)
                        and mevcut_fiyat > 0
                    ):
                        miktar = _canli_asgari_pey(mevcut_fiyat, urun)
                    elif _serbest_pey_modu(oda):
                        taban = _acilis_tabani(oda, urun)
                        miktar = round(max(mevcut_fiyat, taban) + 1)
                    else:
                        miktar = float(minimum_pey_tabani(mevcut_fiyat))

                olur, uyari = _pey_kabul_mu(oda, urun, miktar, mevcut_fiyat)
                if not olur:
                    if not _serbest_pey_modu(oda):
                        ahmet_usta_anons_yap(dukkan, uyari, tur="anons", kesinti=True)
                    return jsonify({"success": False, "mesaj": uyari})

                onceki_kazanan_id = oda.get("son_teklif_veren_id")
                if onceki_kazanan_id and onceki_kazanan_id != kullanici.id:
                    socketio.emit(
                        "pey_gecildi_uyarisi",
                        {
                            "urun_id": urun.id,
                            "yeni_fiyat": miktar,
                            "yeni_kisi": etiket_ad,
                            "mesaj": f"Peyiniz geçildi! Güncel teklif: {int(miktar)} TL",
                        },
                    )

                oda["son_teklif_veren_id"] = kullanici.id
                oda["durum"]["pey"] = miktar
                oda["durum"]["kazanan"] = etiket_ad
                oda["durum"]["kazanan_id"] = kullanici.id
                urun.guncel_fiyat = miktar
                urun.kazanan_adi = etiket_ad
                urun.kazanan_id = kullanici.id

                yeni_teklif = Teklif(
                    dukkan_kodu=dukkan,
                    urun_id=urun.id,
                    musteri_id=kullanici.id,
                    musteri_adi=etiket_ad,
                    tutar=miktar,
                )
                db.session.add(yeni_teklif)
                db.session.add(urun)
                db.session.commit()

                if oda.get("mevat_asama") == "karar":
                    oda["karar_pey_geldi"] = True
                elif _gizli_esige_vardi(oda, miktar):
                    _pazarlik_erken_sat(
                        dukkan,
                        oda,
                        urun,
                        etiket_ad,
                        kullanici.id,
                        miktar,
                        kullanici.ad_soyad,
                    )
                    return jsonify({
                        "success": True,
                        "guncel_fiyat": miktar,
                        "kazanan": etiket_ad,
                    })

                bota_haber_ver(
                    "yeni_pey_geldi",
                    {"dukkan": dukkan, "kisi": etiket_ad, "fiyat": miktar},
                )
                platform = (veri.get("platform") or "Web").strip()
                if platform not in ("Web", "TikTok", "Instagram"):
                    platform = "Web"
                if not ahmet_sicak_soguk_seslendir(dukkan, oda, kullanici.ad_soyad, miktar):
                    ahmet_pey_reaksiyonunu_seslendir(
                        dukkan,
                        kullanici.ad_soyad,
                        miktar,
                        urun.urun_adi,
                        _acilis_tabani(oda, urun),
                        float(urun.hemen_al_fiyati or 0),
                        urun.tanitim_yazisi or "",
                    )

                _son_onbes_saniyeyi_yenile(dukkan, oda)

                platform = (veri.get("platform") or "Web").strip()
                if platform not in ("Web", "TikTok", "Instagram"):
                    platform = "Web"
                _pey_duyur(
                    dukkan,
                    {
                        "urun_id": urun.id,
                        "pey": miktar,
                        "kazanan": etiket_ad,
                        "kazanan_id": kullanici.id,
                        "platform": platform,
                        "ad": kullanici.ad_soyad,
                    },
                )
                _nabiz_dokun(dukkan)
                return jsonify({
                    "success": True,
                    "guncel_fiyat": miktar,
                    "kazanan": etiket_ad,
                })
        except Exception as e:
            db.session.rollback()
            return jsonify({
                "success": False, "mesaj": f"Veritabanı hatası: {str(e)}",
            }), 500
        finally:
            db.session.remove()


# ==========================================
# ÜRÜN TAKİP VE ABONELİK ROTALARI
# ==========================================
@app.route("/urun-takip-et", methods=["POST"])
def urun_takip_et():
    veri = request.json or {}
    musteri_id = veri.get("musteri_id")
    urun_id = veri.get("urun_id")

    if not musteri_id or not urun_id:
        return jsonify({
            "success": False, "mesaj": "Müşteri ve ürün bilgisi zorunludur.",
        })

    var_mi = UrunTakip.query.filter_by(
        musteri_id=int(musteri_id), urun_id=int(urun_id)
    ).first()
    if var_mi:
        return jsonify({
            "success": True, "mesaj": "Bu ürün zaten takip listenizde.",
        })

    yeni_takip = UrunTakip(musteri_id=int(musteri_id), urun_id=int(urun_id))
    db.session.add(yeni_takip)
    db.session.commit()
    return jsonify({
        "success": True,
        "mesaj": "⭐ Ürün takibe alındı. Sahneye çıktığında anlık bildirim alacaksınız.",
    })


# ==========================================
# ÖN TEKLİF VE KAYIT ROTALARI
# ==========================================
@app.route("/kayit", methods=["POST"])
@app.route("/kayit-ol", methods=["POST"])
def kayit_ol():
    if not _rate_limit_kontrol("kayit:" + get_client_ip(), 6, 60):
        return jsonify({
            "status": "error",
            "success": False,
            "mesaj": "Çok fazla kayıt denemesi. Bir dakika sonra tekrar deneyin.",
            "message": "Çok fazla kayıt denemesi. Bir dakika sonra tekrar deneyin.",
        }), 429
    veri = request.get_json(silent=True) or request.form or {}
    ad = (veri.get("ad") or veri.get("ad_soyad") or veri.get("isim") or "").strip()
    tel = (veri.get("tel") or veri.get("telefon") or veri.get("phone") or "").strip()
    mail = (veri.get("mail") or veri.get("email") or veri.get("eposta") or "").strip()
    adres = (veri.get("adres") or veri.get("address") or "").strip()
    sozlesme = veri.get("sozlesme") in (True, "true", "1", 1, "on")
    cihaz = istek_cihaz_kodu(veri)
    ip = get_client_ip()

    if not ad or not tel or not mail:
        return jsonify({
            "status": "error",
            "success": False,
            "message": "Ad, telefon ve e-posta zorunludur",
            "mesaj": "Ad, telefon ve e-posta zorunludur",
        })
    if not sozlesme:
        return jsonify({
            "status": "error",
            "success": False,
            "message": "Mezat şartnamesini kabul etmelisiniz",
            "mesaj": "Mezat şartnamesini kabul etmelisiniz",
        })
    if gecici_posta_mi(mail):
        return jsonify({
            "status": "error",
            "success": False,
            "message": "Geçici e-posta adresleri kabul edilmez",
            "mesaj": "Geçici e-posta adresleri kabul edilmez",
        })

    def yanit(kayit):
        session.permanent = True
        session["kullanici_id"] = kayit.id
        session["kullanici_adi"] = kayit.ad_soyad or ad
        session["musteri_id"] = kayit.id
        session["musteri_ad"] = kayit.ad_soyad or ad
        govde = {
            "id": kayit.id,
            "ad_soyad": kayit.ad_soyad or ad,
            "ad": kayit.ad_soyad or ad,
            "telefon": kayit.telefon or tel,
            "tel": kayit.telefon or tel,
            "email": kayit.email or mail,
            "mail": kayit.email or mail,
            "adres": kayit.adres or adres or "",
            "onayli_mi": 1,
            "durum": "onayli",
            "is_verified": 1,
            "is_banned": 0,
        }
        return jsonify({
            "status": "success",
            "message": "Giriş başarılı",
            "success": True,
            "musteri_id": kayit.id,
            "durum": "onayli",
            "onayli_mi": True,
            "is_verified": True,
            "dogrulama_gerekli": False,
            "mesaj": "Giriş başarılı",
            "user": govde,
        })

    def bul():
        return (
            Kullanici.query.filter(
                or_(
                    Kullanici.telefon == tel,
                    func.lower(Kullanici.email) == mail.lower(),
                )
            )
            .order_by(Kullanici.id.asc())
            .first()
        )

    def kimligi_yaz(kayit):
        kayit.ad_soyad = ad
        kayit.telefon = tel
        kayit.email = mail
        kayit.adres = adres or None
        kayit.sozlesme_onay = True
        kayit.ip_adresi = ip
        kayit.cihaz_kodu = cihaz
        kayit.silindi_mi = False
        kayit.silinme_tarihi = None
        if not kayit.sifre_hash:
            kayit.sifre_hash = generate_password_hash(uuid.uuid4().hex)

    def kod_yaniti(kayit, kod, gitti):
        mesaj = "E-postanıza 6 haneli doğrulama kodu gönderildi."
        if not gitti:
            mesaj = "Doğrulama kodu şu an e-posta ile gönderilemedi."
            if app.debug:
                mesaj = "SMTP tanımlı değil. Test doğrulama kodu: " + kod
        govde = {
            "status": "pending",
            "success": True,
            "dogrulama_gerekli": True,
            "musteri_id": kayit.id,
            "mesaj": mesaj,
            "message": mesaj,
        }
        if not gitti and app.debug:
            govde["test_kod"] = kod
        return jsonify(govde)

    try:
        kullanici_ve_kara_liste_onar()
    except Exception as hata:
        db.session.rollback()
        print(f"Kayıt şema onarımı: {hata}")
        return jsonify({
            "status": "error",
            "success": False,
            "message": str(hata),
            "mesaj": str(hata),
        }), 500

    try:
        if kara_liste_cakisma(tel, mail, cihaz, ip):
            kullanici = bul()
            if kullanici:
                kullanici.is_banned = True
                kullanici.durum = "engellendi"
                kullanici.onayli_mi = False
                kullanici.ip_adresi = ip
                kullanici.cihaz_kodu = cihaz
                kara_listeye_yaz(kullanici)
                db.session.commit()
            return jsonify({
                "status": "error",
                "success": False,
                "ban": True,
                "mesaj": BAN_MESAJI,
                "message": BAN_MESAJI,
            }), 403

        kullanici = bul()
        if kullanici and kullanici_banli_mi(kullanici):
            kara_listeye_yaz(kullanici)
            db.session.commit()
            return jsonify({
                "status": "error",
                "success": False,
                "ban": True,
                "mesaj": BAN_MESAJI,
                "message": BAN_MESAJI,
            }), 403

        if (
            kullanici
            and bool(kullanici.is_verified)
            and (kullanici.durum or "") == "onayli"
            and not kullanici.silindi_mi
        ):
            kullanici.ip_adresi = ip
            kullanici.cihaz_kodu = cihaz or kullanici.cihaz_kodu
            db.session.commit()
            return yanit(kullanici)

        if kullanici:
            kimligi_yaz(kullanici)
        else:
            kullanici = Kullanici(
                ad_soyad=ad,
                telefon=tel,
                email=mail,
                adres=adres or None,
                sifre_hash=generate_password_hash(uuid.uuid4().hex),
                bonus=0.0,
                puan=100.0,
                onayli_mi=False,
                is_verified=False,
                is_banned=False,
                durum="bekliyor",
                sozlesme_onay=True,
                ip_adresi=ip,
                cihaz_kodu=cihaz,
                kayit_tarihi=suan_utc(),
                silindi_mi=False,
            )
            db.session.add(kullanici)
        if not kullanici.sifre_hash:
            kullanici.sifre_hash = generate_password_hash(uuid.uuid4().hex)
        kod = otp_kaydet(kullanici)
        db.session.flush()
        try:
            with db.session.begin_nested():
                db.session.execute(
                    text(
                        "UPDATE kullanici SET sifre = '' "
                        "WHERE id = :i AND (sifre IS NULL OR sifre = '')"
                    ),
                    {"i": kullanici.id},
                )
        except Exception as sifre_hata:
            print(f"Kayıt şifre alanı: {sifre_hata}", flush=True)
        db.session.commit()
    except Exception as hata:
        db.session.rollback()
        print(f"Kayıt hatası: {hata}")
        return jsonify({
            "status": "error",
            "success": False,
            "message": str(hata),
            "mesaj": str(hata),
        }), 500

    try:
        gitti = otp_epostayi_bekletmeden_gonder(kullanici.email or mail, kod)
    except Exception as posta_hata:
        print(f"[OTP] E-posta gönderilemedi, kayıt korunuyor: {posta_hata}", flush=True)
        gitti = False
    return kod_yaniti(kullanici, kod, gitti)


@app.route("/profil-guncelle", methods=["POST"])
def profil_guncelle():
    veri = request.json or {}
    ad = (veri.get("ad") or "").strip()
    tel = (veri.get("tel") or "").strip()
    mail = (veri.get("mail") or veri.get("email") or "").strip()
    adres = (veri.get("adres") or "").strip()
    if not ad or not tel:
        return jsonify({"success": False, "mesaj": "Ad ve telefon zorunludur."})
    try:
        kullanici = db.session.get(Kullanici, int(veri.get("musteri_id") or 0))
    except (TypeError, ValueError):
        kullanici = None
    if not kullanici or kullanici.silindi_mi:
        return jsonify({"success": False, "mesaj": "Profil bulunamadı."})
    if gecici_posta_mi(mail):
        return jsonify({"success": False, "mesaj": "Geçici e-posta adresleri kabul edilmez."})
    if kimlik_engeli(
        kullanici,
        telefon=tel,
        email=mail,
        cihaz=istek_cihaz_kodu(veri),
        ip=get_client_ip(),
    ):
        return jsonify({"success": False, "ban": True, "mesaj": BAN_MESAJI})
    kullanici.ad_soyad = ad
    kullanici.telefon = tel
    kullanici.email = mail or None
    kullanici.adres = adres or None
    kullanici.ip_adresi = get_client_ip()
    gelen_cihaz = istek_cihaz_kodu(veri)
    if gelen_cihaz:
        kullanici.cihaz_kodu = gelen_cihaz
    try:
        db.session.commit()
    except Exception as hata:
        db.session.rollback()
        print(f"Profil güncelleme hatası: {hata}")
        return jsonify({"success": False, "mesaj": "Profil kaydedilemedi."})
    return jsonify({"success": True, "mesaj": "Profil başarıyla güncellendi."})


@app.route("/profil-sil", methods=["POST"])
@app.route("/profil_sil", methods=["POST"])
@app.route("/hesap_sifirla", methods=["POST"])
def profil_sil():
    veri = request.json or {}
    try:
        kullanici = db.session.get(Kullanici, int(veri.get("musteri_id") or 0))
    except (TypeError, ValueError):
        kullanici = None
    if kullanici:
        kullanici.silindi_mi = True
        kullanici.silinme_tarihi = suan_utc()
        kullanici.cihaz_kodu = None
        try:
            db.session.commit()
        except Exception as hata:
            db.session.rollback()
            print(f"Profil silme hatası: {hata}")
            return jsonify({"status": "error", "success": False, "mesaj": "Hesap sıfırlanamadı."})
    session.clear()
    return jsonify({
        "status": "success",
        "message": "Hesap sifirlandi",
        "success": True,
        "mesaj": "Hesap sifirlandi",
    })


@app.route("/dogrulama-durum", methods=["GET"])
def dogrulama_durum():
    try:
        kullanici = db.session.get(Kullanici, int(request.args.get("id") or 0))
    except Exception:
        kullanici = None
    if not kullanici or kullanici.silindi_mi:
        return jsonify({"success": False, "is_verified": False})
    return jsonify({
        "success": True,
        "is_verified": bool(kullanici.is_verified),
        "onayli_mi": bool(kullanici.onayli_mi),
        "is_banned": kullanici_banli_mi(kullanici),
        "mesaj": BAN_MESAJI if kullanici_banli_mi(kullanici) else "",
    })


@app.route("/dogrulama-tamamla", methods=["POST"])
def dogrulama_tamamla():
    if not _rate_limit_kontrol("dogrulama:" + get_client_ip(), 6, 60):
        return jsonify({
            "success": False,
            "mesaj": "Çok fazla doğrulama denemesi. Bir dakika sonra tekrar deneyin.",
        }), 429
    veri = request.json or {}
    kod = "".join(ch for ch in str(veri.get("kod") or "") if ch.isdigit())
    try:
        kullanici = db.session.get(Kullanici, int(veri.get("musteri_id") or 0))
    except Exception:
        kullanici = None
    if not kullanici or kullanici.silindi_mi:
        return jsonify({"success": False, "mesaj": "Kayıt bulunamadı."})
    if kimlik_engeli(
        kullanici,
        cihaz=istek_cihaz_kodu(veri),
        ip=get_client_ip(),
    ):
        return jsonify({"success": False, "ban": True, "mesaj": BAN_MESAJI})
    bitis = getattr(kullanici, "otp_bitis", None)
    if bitis is not None:
        if bitis.tzinfo is None:
            bitis = bitis.replace(tzinfo=timezone.utc)
        if bitis < suan_utc():
            return jsonify({"success": False, "mesaj": "Doğrulama kodunun süresi doldu. Yeniden kayıt olun."})
    beklenen = (getattr(kullanici, "otp_code", None) or kullanici.dogrulama_kodu or "")
    if not beklenen or kod != beklenen:
        return jsonify({"success": False, "mesaj": "Doğrulama kodu hatalı."})
    kullanici.is_verified = True
    kullanici.onayli_mi = True
    kullanici.durum = "onayli"
    kullanici.otp_code = None
    kullanici.dogrulama_kodu = None
    kullanici.otp_bitis = None
    db.session.commit()
    session.permanent = True
    session["kullanici_id"] = kullanici.id
    session["kullanici_adi"] = kullanici.ad_soyad
    session["musteri_id"] = kullanici.id
    session["musteri_ad"] = kullanici.ad_soyad
    return jsonify({
        "success": True,
        "is_verified": True,
        "onayli_mi": True,
        "durum": "onayli",
        "musteri_id": kullanici.id,
        "mesaj": "Hesabınız onaylandı. Pey verebilirsiniz.",
        "user": {
            "id": kullanici.id,
            "ad_soyad": kullanici.ad_soyad,
            "ad": kullanici.ad_soyad,
            "telefon": kullanici.telefon,
            "tel": kullanici.telefon,
            "email": kullanici.email,
            "mail": kullanici.email,
            "adres": kullanici.adres or "",
        },
    })


@app.route("/on-teklif-ver", methods=["POST"])
def on_teklif_ver():
    veri = request.json or {}
    raw_uid = veri.get("urun_id")
    musteri_id = veri.get("musteri_id")
    musteri_adi = (veri.get("musteri_adi") or "").strip()
    teklif_tutari = float(veri.get("teklif", 0))

    try:
        urun_id = int(raw_uid)
    except Exception:
        return jsonify({"success": False, "mesaj": "Geçersiz ürün ID!"})

    kullanici = None
    if musteri_id:
        kullanici = db.session.get(Kullanici, int(musteri_id))
        if kullanici:
            musteri_adi = kullanici.ad_soyad
    elif musteri_adi:
        saf_istek = saf_isim_temizle(musteri_adi)
        kullanici = (
            Kullanici.query.filter(
                Kullanici.silindi_mi.is_(False), Kullanici.ad_soyad.ilike(saf_istek)
            ).first()
        )

    if not kullanici or not kullanici.email or not kullanici.telefon:
        return jsonify({
            "success": False,
            "kayit_gerekli": True,
            "mesaj": "⚠️ Ön teklif verebilmek için Ad, Telefon ve E-posta ile kayıt olmanız zorunludur!",
        })
    uygun, uyari, ek = pey_yetkisi(kullanici)
    if not uygun:
        return jsonify({"success": False, "mesaj": uyari, **ek})
    if kimlik_engeli(kullanici, cihaz=istek_cihaz_kodu(veri), ip=get_client_ip()):
        return jsonify({"success": False, "ban": True, "mesaj": BAN_MESAJI}), 403
    if on_odeme_kilitli_mi(kullanici):
        return on_odeme_yaniti()

    urun = db.session.get(Urun, urun_id)
    if not urun or urun.silindi_mi or urun.durum == "Satıldı":
        return jsonify({"success": False, "mesaj": "⚠️ Bu ürün teklife kapalıdır!"})

    acilis = float(urun.acilis_fiyati or 0)
    if teklif_tutari < acilis:
        return jsonify({
            "success": False,
            "mesaj": f"Ön teklif açılış fiyatından ({acilis} TL) düşük olamaz!",
        })

    en_yuksek = (
        OnTeklif.query.filter_by(urun_id=urun_id)
        .order_by(OnTeklif.teklif.desc())
        .first()
    )
    if en_yuksek and teklif_tutari <= en_yuksek.teklif:
        return jsonify({
            "success": False,
            "mesaj": f"Teklifiniz mevcut en yüksek ön tekliften ({en_yuksek.teklif} TL) büyük olmalıdır!",
        })

    yeni_ot = OnTeklif(
        dukkan_kodu=urun.dukkan_kodu,
        urun_id=urun_id,
        musteri_id=kullanici.id,
        musteri_adi=musteri_adi,
        teklif=teklif_tutari,
    )
    db.session.add(yeni_ot)
    urun.guncel_fiyat = teklif_tutari
    db.session.add(urun)
    db.session.commit()

    return jsonify({"success": True, "mesaj": "✅ Ön teklifiniz başarıyla kaydedildi."})


# ==========================================
# ÖN TEKLİF SİLME VE DÜZENLEME ROTALARI
# ==========================================
@app.route("/on-teklif-sil", methods=["POST"])
@admin_required
def on_teklif_sil():
    veri = request.json or {}
    ot_id = veri.get("id")

    if not ot_id:
        return jsonify({"success": False, "mesaj": "Ön teklif ID belirtilmedi."}), 400

    try:
        on_teklif = db.session.get(OnTeklif, int(ot_id))
        if on_teklif:
            urun_id = on_teklif.urun_id
            db.session.delete(on_teklif)
            db.session.commit()

            kalan_en_yuksek = (
                OnTeklif.query.filter_by(urun_id=urun_id)
                .order_by(OnTeklif.teklif.desc())
                .first()
            )
            urun = db.session.get(Urun, urun_id)
            if urun:
                urun.guncel_fiyat = (
                    float(kalan_en_yuksek.teklif)
                    if kalan_en_yuksek
                    else float(urun.acilis_fiyati or 0.0)
                )
                db.session.commit()

            return jsonify({"success": True, "mesaj": "Ön teklif başarıyla silindi."})

        return jsonify({"success": False, "mesaj": "Ön teklif bulunamadı."}), 404
    except Exception as e:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": str(e)}), 500


@app.route("/on-teklif-guncelle", methods=["POST"])
@admin_required
def on_teklif_guncelle():
    veri = request.json or {}
    ot_id = veri.get("id")
    musteri = (veri.get("musteri_adi") or "").strip()
    teklif_val = veri.get("teklif")

    if not ot_id or not musteri or teklif_val is None:
        return jsonify({"success": False, "mesaj": "Tüm alanları doldurunuz."}), 400

    try:
        on_teklif = db.session.get(OnTeklif, int(ot_id))
        if on_teklif:
            on_teklif.musteri_adi = musteri
            on_teklif.teklif = float(teklif_val)
            db.session.commit()

            urun = db.session.get(Urun, on_teklif.urun_id)
            if urun:
                en_yuksek = (
                    OnTeklif.query.filter_by(urun_id=urun.id)
                    .order_by(OnTeklif.teklif.desc())
                    .first()
                )
                if en_yuksek:
                    urun.guncel_fiyat = float(en_yuksek.teklif)
                    db.session.commit()

            return jsonify({"success": True, "mesaj": "Ön teklif güncellendi."})

        return jsonify({"success": False, "mesaj": "Ön teklif bulunamadı."}), 404
    except Exception as e:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": str(e)}), 500


# ==========================================
# YÖNETİCİ GİRİŞİ, 2FA VE MERKEZİ PANEL
# ==========================================
LOGIN_PAGE_HTML = """
<!DOCTYPE html>
<html lang="tr">
<head>
    <meta charset="UTF-8"><title>HAMİDOCANLI - Yönetici Girişi</title>
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <style>
        body { background: #0f172a; color: #f8fafc; font-family: sans-serif; display: flex; justify-content: center; align-items: center; min-height: 100vh; margin: 0; }
        .box { background: #1e293b; padding: 30px; border-radius: 12px; border: 1px solid #334155; width: 340px; box-shadow: 0 10px 25px rgba(0,0,0,0.5); text-align: center; }
        h2 { color: #f59e0b; margin-top: 0; font-size: 20px; }
        input { width: 100%; padding: 12px; margin: 12px 0; border: 1px solid #475569; border-radius: 6px; background: #0f172a; color: #fff; box-sizing: border-box; text-align: center; font-size: 16px; }
        button { width: 100%; padding: 12px; background: #f59e0b; color: #000; font-weight: bold; border: none; border-radius: 6px; cursor: pointer; font-size: 15px; }
        button:hover { background: #d97706; }
        .hata { color: #ef4444; font-size: 14px; margin-top: 10px; display: none; }
    </style>
</head>
<body>
    <div class="box">
        <h2>🏛️ Yönetici Girişi</h2>
        <p style="font-size: 13px; color: #94a3b8;">Lütfen panel şifrenizi giriniz.</p>
        <form id="loginForm">
            <input type="password" id="sifre" placeholder="Şifrenizi Girin" required autofocus>
            <button type="submit">Devam Et</button>
        </form>
        <div id="hata" class="hata"></div>
    </div>
    <script>
        document.getElementById('loginForm').onsubmit = async (e) => {
            e.preventDefault();
            const res = await fetch('/admin-login-post', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({ sifre: document.getElementById('sifre').value })
            });
            const data = await res.json();
            if (data.success) {
                window.location.href = data.yonlendir || (data.iki_asama === false ? '/admin' : '/admin-2fa');
            } else {
                const h = document.getElementById('hata');
                h.innerText = data.mesaj;
                h.style.display = 'block';
            }
        };
    </script>
</body>
</html>
"""

TWO_FA_PAGE_HTML = """
<!DOCTYPE html>
<html lang="tr">
<head>
    <meta charset="UTF-8"><title>HAMİDOCANLI - 2FA Doğrulama</title>
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <style>
        body { background: #0f172a; color: #f8fafc; font-family: sans-serif; display: flex; justify-content: center; align-items: center; min-height: 100vh; margin: 0; }
        .box { background: #1e293b; padding: 30px; border-radius: 12px; border: 1px solid #334155; width: 340px; box-shadow: 0 10px 25px rgba(0,0,0,0.5); text-align: center; }
        h2 { color: #f59e0b; margin-top: 0; font-size: 20px; }
        input { width: 100%; padding: 12px; margin: 12px 0; border: 1px solid #475569; border-radius: 6px; background: #0f172a; color: #fff; box-sizing: border-box; text-align: center; font-size: 20px; letter-spacing: 4px; }
        button { width: 100%; padding: 12px; background: #f59e0b; color: #000; font-weight: bold; border: none; border-radius: 6px; cursor: pointer; font-size: 15px; }
        button:hover { background: #d97706; }
        .hata { color: #ef4444; font-size: 14px; margin-top: 10px; display: none; }
    </style>
</head>
<body>
    <div class="box">
        <h2>🔒 İki Aşamalı Doğrulama</h2>
        <p style="font-size: 13px; color: #94a3b8;">Authenticator uygulamanızdaki 6 haneli kodu giriniz.</p>
        <form id="tfaForm">
            <input type="text" id="kod" placeholder="000000" maxlength="6" pattern="[0-9]*" required autofocus>
            <button type="submit">Onayla ve Giriş Yap</button>
        </form>
        <div id="hata" class="hata"></div>
    </div>
    <script>
        document.getElementById('tfaForm').onsubmit = async (e) => {
            e.preventDefault();
            const res = await fetch('/admin-2fa-dogrula', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({ kod: document.getElementById('kod').value })
            });
            const data = await res.json();
            if (data.success) {
                window.location.href = '/admin';
            } else {
                const h = document.getElementById('hata');
                h.innerText = data.mesaj;
                h.style.display = 'block';
            }
        };
    </script>
</body>
</html>
"""


@app.route("/admin-login", methods=["GET"])
def admin_login_ekrani():
    if session.get("is_admin") and session.get("admin_2fa_ok"):
        return redirect(url_for("admin_panel"))
    return LOGIN_PAGE_HTML


@app.route("/admin-login-post", methods=["POST"])
def admin_login_post():
    veri = request.json or {}
    girilen_sifre = str(veri.get("sifre", ""))
    giris_anahtari = "admin-giris:" + get_client_ip()
    if not _rate_limit_kontrol(giris_anahtari, 5, 900, kaydet=False):
        return jsonify({
            "success": False,
            "mesaj": "Çok fazla hatalı giriş. 15 dakika sonra tekrar deneyin.",
        }), 429
    if _dis_agda_varsayilan_sifre_kapali():
        return jsonify({
            "success": False,
            "mesaj": "Dış ağdan giriş için ADMIN_PASSWORD ortam değişkeni tanımlanmalıdır.",
        }), 403
    if check_password_hash(ADMIN_PASSWORD_HASH, girilen_sifre):
        _rate_limit_sifirla(giris_anahtari)
        if not _iki_asama_acik():
            session["is_admin"] = True
            session["admin_2fa_ok"] = True
            session.pop("admin_sifre_ok", None)
            return jsonify({
                "success": True,
                "iki_asama": False,
                "yonlendir": "/admin",
                "mesaj": "Giriş başarılı.",
            })
        session["admin_sifre_ok"] = True
        return jsonify({
            "success": True,
            "iki_asama": True,
            "yonlendir": "/admin-2fa",
            "mesaj": "Şifre doğrulandı, 2FA kodunu giriniz.",
        })
    _rate_limit_kontrol(giris_anahtari, 5, 900)
    return jsonify({"success": False, "mesaj": "Hatalı şifre!"}), 401


@app.route("/admin-2fa", methods=["GET"])
def admin_2fa_ekrani():
    if not session.get("admin_sifre_ok"):
        return redirect(url_for("admin_login_ekrani"))
    return TWO_FA_PAGE_HTML


@app.route("/admin-2fa-dogrula", methods=["POST"])
def admin_2fa_dogrula():
    if not session.get("admin_sifre_ok"):
        return jsonify({
            "success": False, "mesaj": "Yetkisiz oturum! Önce şifrenizi girin.",
        }), 401

    veri = request.json or {}
    girilen_kod = str(veri.get("kod", "")).strip()

    if not _iki_asama_acik():
        session["is_admin"] = True
        session["admin_2fa_ok"] = True
        session.pop("admin_sifre_ok", None)
        return jsonify({
            "success": True,
            "mesaj": "İki aşamalı doğrulama kapalı. Panele alınıyorsunuz.",
        })

    if totp is not None and totp.verify(girilen_kod, valid_window=1):
        session["is_admin"] = True
        session["admin_2fa_ok"] = True
        session.pop("admin_sifre_ok", None)
        return jsonify({
            "success": True,
            "mesaj": "Doğrulama başarılı, panele yönlendiriliyorsunuz.",
        })

    return jsonify({
        "success": False, "mesaj": "Geçersiz veya süresi dolmuş 2FA kodu!",
    }), 400


_tiktok_kopru = {"aktif": False, "username": ""}


@app.route("/admin-sifre-degistir", methods=["POST"])
@admin_required
def admin_sifre_degistir():
    global ADMIN_PASSWORD_HASH
    veri = request.get_json(silent=True) or {}
    eski = str(veri.get("eski_sifre") or "")
    yeni = str(veri.get("yeni_sifre") or "")
    if not check_password_hash(ADMIN_PASSWORD_HASH, eski):
        return jsonify({"success": False, "mesaj": "Mevcut şifre hatalı."}), 400
    if len(yeni.strip()) < 4:
        return jsonify({"success": False, "mesaj": "Yeni şifre en az 4 karakter olmalı."}), 400
    ADMIN_PASSWORD_HASH = generate_password_hash(yeni.strip())
    session["is_admin"] = True
    session["admin_2fa_ok"] = True
    return jsonify({
        "success": True,
        "mesaj": "Şifre bu süreç için güncellendi. Kalıcı olması için ADMIN_PASSWORD_HASH ortamını da yenileyin.",
    })


def _tiktok_kopru_tetikle(yol, govde):
    adres = (os.environ.get("TIKTOK_BRIDGE_URL") or "").strip()
    if not adres:
        return False, "Yerel köprü adresi yok."
    try:
        yanit = requests.post(
            adres.rstrip("/") + yol,
            json=govde,
            timeout=1.5,
        )
        return yanit.ok, "Köprü yanıtı %s." % yanit.status_code
    except Exception:
        return False, "Yerel TikTok köprüsü yanıt vermedi."


@app.route("/api/social/tiktok/start", methods=["POST"])
@admin_required
def tiktok_kopru_baslat():
    veri = request.get_json(silent=True) or {}
    kullanici = str(veri.get("username") or "").strip().lstrip("@")
    if not kullanici:
        return jsonify({"success": False, "mesaj": "TikTok kullanıcı adı gerekli."}), 400
    _tiktok_kopru["aktif"] = True
    _tiktok_kopru["username"] = kullanici
    from hata_izolasyonu import arkaplanda

    arkaplanda("tiktok-start", lambda: _tiktok_kopru_tetikle("/start", {"username": kullanici}))
    return jsonify({
        "success": True,
        "aktif": True,
        "username": kullanici,
        "mesaj": "@%s köprüsü arka planda tetiklendi." % kullanici,
    })


@app.route("/api/social/tiktok/stop", methods=["POST"])
@admin_required
def tiktok_kopru_durdur():
    _tiktok_kopru["aktif"] = False
    kullanici = _tiktok_kopru.get("username") or ""
    from hata_izolasyonu import arkaplanda

    arkaplanda("tiktok-stop", lambda: _tiktok_kopru_tetikle("/stop", {"username": kullanici}))
    return jsonify({"success": True, "aktif": False, "mesaj": "TikTok köprüsü arka planda durduruluyor."})


@app.route("/admin", methods=["GET"])
@admin_required
def admin_panel():
    dukkan = dukkan_dogrula(request.args.get("dukkan", "diger"))
    try:
        en_yuksek_lot = (
            db.session.query(func.max(Urun.lot_no))
            .filter(Urun.dukkan_kodu == dukkan, Urun.silindi_mi.is_(False))
            .scalar()
        )
        siradaki_lot = (en_yuksek_lot + 1) if en_yuksek_lot else 1
    except Exception:
        siradaki_lot = 1
    return render_template(
        "admin.html",
        siradaki_lot=siradaki_lot,
        secili_dukkan=dukkan,
        dukkanlar=DUKKANLAR,
    )


_YEDEK_GIZLI_ALANLAR = {"sifre_hash", "sifre", "otp_code", "dogrulama_kodu"}


def _yedek_deger(deger):
    if isinstance(deger, datetime):
        return deger.isoformat(sep=" ")
    if isinstance(deger, (bytes, bytearray)):
        return None
    return deger


def _model_yedek_satirlari(model, sorgu=None):
    satirlar = []
    kayitlar = sorgu.all() if sorgu is not None else model.query.all()
    for kayit in kayitlar:
        satir = {}
        for kolon in model.__table__.columns:
            if kolon.name in _YEDEK_GIZLI_ALANLAR:
                continue
            satir[kolon.name] = _yedek_deger(getattr(kayit, kolon.name, None))
        satirlar.append(satir)
    return satirlar


@app.route("/admin/yedek-indir", methods=["GET"])
@admin_required
def admin_yedek_indir():
    try:
        urunler = _model_yedek_satirlari(Urun)
        satislar = [
            satir for satir in urunler
            if str(satir.get("durum") or "") in ("Satıldı", "satildi")
        ]
        paket = {
            "olusturma": datetime.now().isoformat(timespec="seconds"),
            "urunler": urunler,
            "musteriler": _model_yedek_satirlari(Kullanici),
            "teklifler": _model_yedek_satirlari(Teklif),
            "on_teklifler": _model_yedek_satirlari(OnTeklif),
            "satislar": satislar,
            "sepet": _model_yedek_satirlari(SepetItem),
            "sozlesmeler": _model_yedek_satirlari(UrunAlimSozlesmesi),
            "kurumsal_bilgiler": kurumsal_bilgileri_oku(),
        }
        try:
            paket["ayarlar"] = _model_yedek_satirlari(Ayar)
        except Exception:
            paket["ayarlar"] = []
        ham = json.dumps(paket, ensure_ascii=False, indent=2).encode("utf-8")
        ad = "halic_antik_yedek_" + datetime.now().strftime("%Y%m%d_%H%M") + ".json"
        return send_file(
            io.BytesIO(ham),
            as_attachment=True,
            download_name=ad,
            mimetype="application/json",
        )
    except Exception as hata:
        return jsonify({"success": False, "mesaj": "Yedek oluşturulamadı: " + str(hata)}), 500


@app.route("/admin-cikis-yap", methods=["POST", "GET"])
def admin_cikis_yap():
    session.pop("is_admin", None)
    session.pop("admin_2fa_ok", None)
    session.pop("admin_sifre_ok", None)
    return redirect(url_for("izleyici_index"))


# ==========================================
# ÇOKLU ODA YÖNETİM İŞLEMLERİ
# ==========================================
@app.route("/sahneye-al", methods=["POST"])
@admin_required
def sahneye_al():
    veri = request.json or {}
    raw_id = veri.get("urun_id")
    try:
        urun_id = int(raw_id)
    except Exception:
        return jsonify({"success": False, "mesaj": "Geçersiz ürün ID!"})

    urun = db.session.get(Urun, urun_id)
    if not urun or urun.silindi_mi:
        return jsonify({"success": False, "mesaj": "Ürün bulunamadı!"})

    dukkan = urun.dukkan_kodu or "gumus"
    try:
        from diger_canli_sahne import odunc_mu as _odunc_mu
    except Exception:
        _odunc_mu = None
    if _odunc_mu and _odunc_mu(urun.id) and dukkan != "diger":
        return jsonify({
            "success": False,
            "mesaj": "Bu ürün şu an Diğer canlı sahnesinde.",
        })
    oda = odalar[dukkan]

    with oda_kilitleri[dukkan]:
        oda["sayac_aktif"] = False
        oda["sayac_gorev_id"] += 1
        oda["sayac_kalan"] = 0
        _gizli_pazarligi_kapat(oda)
        oda["aktif_urun_id"] = urun.id
        oda["durum"]["durum"] = "Bekliyor"
        oda["durum"]["sure_bitis"] = 0
        urun.durum = "Aktif"

        en_yuksek_ot = (
            OnTeklif.query.filter_by(dukkan_kodu=dukkan, urun_id=urun_id)
            .order_by(OnTeklif.teklif.desc())
            .first()
        )
        if en_yuksek_ot:
            oda["durum"]["pey"] = float(en_yuksek_ot.teklif)
            oda["durum"]["kazanan"] = en_yuksek_ot.musteri_adi
            oda["durum"]["kazanan_id"] = en_yuksek_ot.musteri_id
            urun.guncel_fiyat = float(en_yuksek_ot.teklif)
            urun.kazanan_adi = en_yuksek_ot.musteri_adi
            urun.kazanan_id = en_yuksek_ot.musteri_id
        else:
            oda["durum"]["pey"] = float(urun.acilis_fiyati or 0)
            oda["durum"]["kazanan"] = "Yok"
            oda["durum"]["kazanan_id"] = None
            urun.guncel_fiyat = float(urun.acilis_fiyati or 0)
            urun.kazanan_adi = "Yok"
            urun.kazanan_id = None

        db.session.add(urun)
        db.session.commit()
        oda["lot_kapanis"] = ""
        oda["satildi"] = False
        oda["satis_tebrik_bekleniyor"] = False
        oda["karar_pey_geldi"] = False
        oda["sayac_aktif"] = False
        oda["sayac_kalan"] = 180
        oda["mevat_asama"] = "bekliyor"
        oda["durum"]["durum"] = "Bekliyor"
        oda["durum"]["sure_bitis"] = 0
        oda["son_hareket"] = time.time()
        oda["son_sessizlik"] = 0

    takipciler = UrunTakip.query.filter_by(urun_id=urun.id).all()
    urun_paket = urun.to_dict()
    takip_metin = f"Takip ettiğiniz Lot #{urun.lot_no} ({urun.urun_adi}) sahneye alındı!"
    db.session.remove()

    sahneyi_herkese_yayinla(
        dukkan,
        urun_paket,
        {
            "dukkan": dukkan,
            "urun_id": urun_paket["id"],
            "pey": oda["durum"]["pey"],
            "kazanan": oda["durum"]["kazanan"],
            "kazanan_id": oda["durum"]["kazanan_id"],
        },
        yeni_urun=True,
    )
    for t in takipciler:
        _iki_odayi(
            "urun_takip_bildirimi",
            {
                "dukkan": dukkan,
                "urun_id": urun_paket["id"],
                "mesaj": takip_metin,
            },
            dukkan,
        )

    bota_haber_ver(
        "urun_sahneye_aldi",
        {
            "dukkan": dukkan,
            "lot": urun_paket["lot"],
            "baslik": urun_paket["ad"],
            "acilis": urun_paket["fiyat"],
            "guncel_fiyat": oda["durum"]["pey"],
            "hemen_al": urun_paket["hemen_al_fiyat"],
            "tanitim_yazisi": urun_paket["tanitim_yazisi"],
        },
    )

    _iki_odayi(
        "sayac_guncelle",
        {
            "dukkan": dukkan,
            "kalan": 180,
            "kalan_sure": 180,
            "toplam": 180,
            "sayac_gorunsun": True,
            "sayac_aktif": False,
            "asama": "bekliyor",
        },
        dukkan,
    )
    socketio.emit("mezat_basladi_muzik", room=dukkan)
    ahmet_kisa_acilis_seslendir(
        dukkan,
        urun_paket["ad"],
        urun_paket.get("fiyat") or 0,
        urun_paket.get("lot") or "",
    )
    _sahne_anlik_yayinla(dukkan)

    return jsonify({"success": True, "urun": urun_paket})


@app.route("/mezat-baslat", methods=["POST"])
@admin_required
def mezat_baslat():
    veri = request.json or {}
    dukkan = dukkan_dogrula(veri.get("dukkan", "gumus"))
    oda = odalar[dukkan]

    urun_id = veri.get("urun_id", oda["aktif_urun_id"])
    try:
        sure = int(veri.get("sure") or 180)
    except (TypeError, ValueError):
        sure = 180

    canli_oturum = False
    if not urun_id and dukkan == "diger" and sure >= 180:
        try:
            from diger_canli_sahne import coz_fiyatlar as _diger_fiyat_coz
            from diger_canli_sahne import hazirla as _diger_canli_hazirla

            acilis_fiyat, hemen_al_fiyat = _diger_fiyat_coz(
                veri.get("acilis_fiyat"),
                veri.get("hemen_al_fiyat"),
            )
            yer = _diger_canli_hazirla(db, Urun, acilis_fiyat, hemen_al_fiyat)
            if yer is not None:
                from diger_canli_sahne import odunc_birak as _odunc_birak
                from diger_canli_sahne import odunc_sahne_mi as _odunc_sahne_mi

                if _odunc_sahne_mi(yer.id):
                    _odunc_birak()
        except Exception as hata:
            db.session.rollback()
            print(f"[CANLI SAHNE] urun acilamadi: {hata}", flush=True)
            yer = None
        if yer is not None:
            urun_id = yer.id
            canli_oturum = True

    if not urun_id:
        return jsonify({"success": False, "mesaj": "Bu dükkanda ürün seçilmedi!"})

    if sure <= 15:
        with oda_kilitleri[dukkan]:
            if not oda["sayac_aktif"]:
                return jsonify({"success": False, "mesaj": "Uzatılacak aktif sayaç yok."})
            oda["sayac_kalan"] = int(oda["sayac_kalan"] or 0) + 15
            oda["durum"]["sure_bitis"] = time.time() + oda["sayac_kalan"]
            _sayac_uzatma_nesli_artir(oda)
            kalan = int(oda["sayac_kalan"])
            pazarlik = bool(oda.get("gizli_pazarlik_aktif"))
        paket = {
            "dukkan": dukkan,
            "kalan": kalan,
            "kalan_sure": kalan,
            "sayac_gorunsun": True,
        }
        if pazarlik:
            paket["asama"] = "pazarlik"
        else:
            _iki_odayi(
                "sayac_uzatildi",
                {
                    "dukkan": dukkan,
                    "kalan": kalan,
                    "kalan_sure": kalan,
                    "asama": "karar",
                    "mesaj": "Süre 15 sn uzatıldı!",
                },
                dukkan,
            )
        _iki_odayi("sayac_guncelle", paket, dukkan)
        return jsonify({"success": True, "dukkan": dukkan})

    with oda_kilitleri[dukkan]:
        oda["aktif_urun_id"] = urun_id
        oda["durum"]["durum"] = "Sayim"
        oda["sayac_gorev_id"] += 1
        oda["sayac_aktif"] = True
        gorev = oda["sayac_gorev_id"]
        urun = db.session.get(Urun, int(urun_id))
        if canli_oturum:
            oda["durum"]["pey"] = float(getattr(urun, "guncel_fiyat", 0) or 0) if urun else 0
            oda["durum"]["kazanan"] = "Yok"
            oda["durum"]["kazanan_id"] = None
            oda["son_teklif_veren_id"] = None
        if sure >= 180:
            gorev = _pazarligi_hazirla(oda, urun)
            akis = "pazarlik"
        else:
            _fiyati_acilisa_cek(dukkan, oda, kilit_hazir=True)
            oda["sayac_aktif"] = True
            oda["sayac_kalan"] = 60
            akis = "karar"
        canli_paket = urun.to_dict() if canli_oturum and urun is not None else None

    if canli_paket:
        sahneyi_herkese_yayinla(
            dukkan,
            canli_paket,
            {
                "urun_id": canli_paket.get("id"),
                "pey": float(canli_paket.get("guncel_fiyat") or canli_paket.get("fiyat") or 0),
                "kazanan": "Yok",
                "kazanan_id": None,
            },
            yeni_urun=True,
        )
    socketio.start_background_task(dukkan_geri_sayim_gorevi, dukkan, gorev, akis)
    socketio.emit("mezat_basladi_muzik", room=dukkan)
    if canli_oturum:
        try:
            from diger_canli_sahne import secere_gosterilir as _secere_goster
            from diger_canli_sahne import tarama_ozeti as _tarama_ozeti

            ozet = _tarama_ozeti()
            if oda is not None and _secere_goster(ozet.get("secere")):
                oda["canli_secere"] = ozet.get("secere") or ""
            _iki_odayi("diger_canli_sahne", {
                "canli_yayin": True,
                "secere": ozet.get("secere") if _secere_goster(ozet.get("secere")) else "",
                "tarandi": bool(ozet.get("tarandi")),
                "ai": bool(ozet.get("ai")),
                "urun_adi": (canli_paket or {}).get("ad") or ozet.get("urun_adi") or "",
                "lot": (canli_paket or {}).get("lot") or "",
            }, dukkan)
        except Exception:
            pass
    return jsonify({"success": True, "dukkan": dukkan})


def _diger_taramayi_uygula(ad, secere, ai):
    from diger_canli_sahne import AD as _YEDEK_AD
    from diger_canli_sahne import kaynak_mi as _canli_kaynak_mi
    from diger_canli_sahne import taramayi_yaz as _taramayi_yaz

    _taramayi_yaz(ad, secere, ai)
    oda = odalar.get("diger")
    if oda is None:
        return None
    if ai and secere:
        oda["canli_secere"] = secere
    urun = None
    urun_id = oda.get("aktif_urun_id")
    if not urun_id:
        return None
    urun = db.session.get(Urun, int(urun_id))
    if not _canli_kaynak_mi(urun):
        return None
    if ai or not (urun.urun_adi or "").strip() or urun.urun_adi == _YEDEK_AD:
        urun.urun_adi = (ad or _YEDEK_AD)[:200]
        if secere:
            urun.tanitim_yazisi = secere[:1500]
        db.session.add(urun)
        db.session.commit()
    return urun


@app.route("/api/diger/kameradan-tara", methods=["POST"])
@admin_required
def diger_kameradan_tara():
    veri = request.json or {}
    if dukkan_dogrula(veri.get("dukkan") or "diger") != "diger":
        return jsonify({"success": False, "mesaj": "Bu işlem yalnız Diğer dükkanındadır."})
    try:
        from diger_canli_sahne import AD as _YEDEK_AD
        from diger_canli_sahne import urunu_analiz_et as _analiz

        sonuc = _analiz(veri.get("kare") or "")
    except Exception:
        from diger_canli_sahne import AD as _YEDEK_AD
        sonuc = {"urun_adi": _YEDEK_AD, "secere": "", "ai": False}
    ad = sonuc.get("urun_adi") or "Canlı Yayın Ürünü"
    secere = sonuc.get("secere") or ""
    ai = bool(sonuc.get("ai"))
    paket = None
    try:
        with oda_kilitleri["diger"]:
            urun = _diger_taramayi_uygula(ad, secere, ai)
            if urun is not None:
                paket = urun.to_dict()
                ad = urun.urun_adi or ad
    except Exception:
        db.session.rollback()
        ai = False
        secere = ""
        ad = "Canlı Yayın Ürünü"
    finally:
        db.session.remove()
    if paket:
        _iki_odayi("yeni_sahne_urunu", paket, "diger")
    _iki_odayi("diger_canli_sahne", {
        "canli_yayin": bool(paket),
        "secere": secere if ai else "",
        "tarandi": bool(ai and secere),
        "ai": ai,
        "urun_adi": ad,
        "lot": (paket or {}).get("lot") or "",
    }, "diger")
    return jsonify({
        "success": True,
        "urun_adi": ad,
        "secere": secere if ai else "",
        "ai": ai,
        "tarandi": bool(ai and secere),
    })


@app.route("/api/diger/urun-tanit", methods=["POST"])
@admin_required
def diger_urun_tanit():
    veri = request.json or {}
    if dukkan_dogrula(veri.get("dukkan") or "diger") != "diger":
        return jsonify({"success": False, "mesaj": "Bu işlem yalnız Diğer dükkanındadır."})
    oda = odalar["diger"]
    metin = (oda.get("canli_secere") or "").strip()
    if not metin:
        try:
            from diger_canli_sahne import secere_gosterilir as _secere_goster
            from diger_canli_sahne import tarama_ozeti as _tarama_ozeti

            ozet = _tarama_ozeti()
            if _secere_goster(ozet.get("secere")):
                metin = ozet.get("secere") or ""
        except Exception:
            metin = ""
    if not metin:
        metin = str(veri.get("secere") or "").strip()[:1500]
    if not metin:
        return jsonify({"success": False, "mesaj": "Önce kameradan tarayın."})
    oda["canli_secere"] = metin
    _iki_odayi(
        "yeni_canli_yorum",
        {
            "platform": "Mezat Sunucusu",
            "kullanici": "Canlı Tanıtım",
            "mesaj": metin,
            "yorum": metin,
            "zaman": time.strftime("%H:%M:%S"),
            "tur": "secere",
        },
        "diger",
    )
    ahmet_ses_akisi("diger", metin, tur="tanitim", kesinti=False)
    return jsonify({"success": True})


def _havuz_gorsel(urun):
    for foto in list(getattr(urun, "fotograflar", None) or []):
        adres = str(foto or "").strip()
        if adres:
            return adres
    return str(getattr(urun, "video", None) or "").strip()


def _havuz_ham_satir(urun, teklif=None, sira_id=0):
    return {
        "urun_id": urun.id,
        "lot": urun.lot_no,
        "dukkan": urun.dukkan_kodu or "gumus",
        "baslik": urun.urun_adi or "",
        "aciklama": urun.tanitim_yazisi or "",
        "gorsel": _havuz_gorsel(urun),
        "acilis_fiyat": float(urun.acilis_fiyati or 0),
        "hemen_al_fiyat": float(urun.hemen_al_fiyati or 0),
        "on_teklif": float(teklif.teklif) if teklif is not None else 0,
        "teklif_veren": (teklif.musteri_adi if teklif is not None else "") or "",
        "teklif_id": int(sira_id or (teklif.id if teklif is not None else 0) or 0),
    }


def _aktif_on_teklif_haritasi():
    """Ürün başına en yüksek ön teklif. Sıra, en yeni teklifin kimliğidir."""
    ham = OnTeklif.query.order_by(OnTeklif.id.desc()).all()
    if not ham:
        return {}
    urunler = {
        kayit.id: kayit
        for kayit in Urun.query.filter(Urun.id.in_({satir.urun_id for satir in ham})).all()
    }
    harita = {}
    for teklif in ham:
        urun = urunler.get(teklif.urun_id)
        if (
            urun is None
            or urun.silindi_mi
            or _otonom_urun_satildi(urun)
            or (urun.dukkan_kodu or "") not in DUKKANLAR
            or str(getattr(urun, "kaynak_tipi", "") or "") == "canli_yayin"
        ):
            continue
        kutu = harita.get(urun.id)
        if kutu is None:
            harita[urun.id] = {"urun": urun, "teklif": teklif, "yeni_id": teklif.id}
            continue
        kutu["yeni_id"] = max(int(kutu["yeni_id"]), int(teklif.id))
        onceki = kutu["teklif"]
        if float(teklif.teklif or 0) > float(onceki.teklif or 0) or (
            float(teklif.teklif or 0) == float(onceki.teklif or 0) and teklif.id > onceki.id
        ):
            kutu["teklif"] = teklif
    return harita


def _havuz_kaynagini_dusur(sahne_urun):
    """Sahne satılınca kaynak katalog kaydı ve ön teklifleri düşer. Ciroya ikinci satır yazılmaz."""
    try:
        from diger_canli_sahne import odunc_birak, odunc_sahne_mi
    except Exception:
        return
    if sahne_urun is None or not odunc_sahne_mi(getattr(sahne_urun, "id", None)):
        return
    kaynak_id = odunc_birak()
    if not kaynak_id:
        return
    try:
        kaynak = db.session.get(Urun, int(kaynak_id))
        if kaynak is None or kaynak.silindi_mi or _otonom_urun_satildi(kaynak):
            return
        kaynak.durum = "Satıldı"
        kaynak.kazanan_adi = "Yok"
        kaynak.kazanan_id = None
        stok_satis_sonrasi_dus(kaynak)
        OnTeklif.query.filter_by(urun_id=kaynak.id).delete(synchronize_session=False)
        db.session.add(kaynak)
        db.session.commit()
    except Exception:
        db.session.rollback()


def _havuz_odunc_pas(urun_id):
    """Pas geçilirse kaynak kayda dokunulmaz, yalnız sahne bağı kalkar."""
    try:
        from diger_canli_sahne import odunc_birak, odunc_sahne_mi
    except Exception:
        return
    if odunc_sahne_mi(urun_id):
        odunc_birak()


@app.route("/api/diger/havuz-urunler", methods=["GET"])
@admin_required
def diger_havuz_urunler():
    try:
        from katalog_havuzu import capraz_havuz_cevap

        harita = _aktif_on_teklif_haritasi()
        on_satirlar = [
            _havuz_ham_satir(kutu["urun"], kutu["teklif"], kutu["yeni_id"])
            for kutu in harita.values()
        ]
        dukkan = str(request.args.get("dukkan") or "").strip().lower()
        arama = str(request.args.get("arama") or "").strip()
        sorgu = Urun.query.filter(
            Urun.silindi_mi.is_(False),
            Urun.durum != "Satıldı",
            Urun.dukkan_kodu.in_(list(DUKKANLAR.keys())),
            or_(Urun.kaynak_tipi.is_(None), Urun.kaynak_tipi != "canli_yayin"),
        )
        if dukkan in DUKKANLAR:
            sorgu = sorgu.filter(Urun.dukkan_kodu == dukkan)
        if arama:
            if arama.isdigit():
                sorgu = sorgu.filter(
                    or_(Urun.lot_no == int(arama), Urun.urun_adi.ilike("%" + arama + "%"))
                )
            else:
                sorgu = sorgu.filter(Urun.urun_adi.ilike("%" + arama + "%"))
        katalog = []
        for urun in sorgu.order_by(Urun.id.desc()).limit(120).all():
            if _otonom_urun_satildi(urun):
                continue
            kutu = harita.get(urun.id)
            katalog.append(
                _havuz_ham_satir(
                    urun,
                    kutu["teklif"] if kutu else None,
                    kutu["yeni_id"] if kutu else 0,
                )
            )
        paket = capraz_havuz_cevap(DUKKANLAR, on_satirlar, katalog)
        paket["success"] = True
        paket["dukkanlar"] = [
            {"kod": kod, "ad": (bilgi or {}).get("ad") or kod}
            for kod, bilgi in DUKKANLAR.items()
        ]
        return jsonify(paket)
    except Exception as hata:
        db.session.rollback()
        return jsonify({
            "success": False,
            "mesaj": "Havuz listesi alınamadı.",
            "on_teklifliler": [],
            "tum_urunler": [],
            "hata": str(hata),
        }), 200
    finally:
        db.session.remove()


def _sahne_kuyrugunu_yayinla():
    from diger_canli_sahne import kuyruk_listesi

    _iki_odayi(
        "sahne_kuyrugu_guncellendi",
        {"dukkan": "diger", "siradaki_urunler": kuyruk_listesi()},
        "diger",
    )


def _diger_katalog_sahneye_al(urun_id, istenen_dukkan=""):
    """Havuzdaki kaydı Diğer canlı sahnesine alır. Kuyruk sırasına dokunmaz."""
    from diger_canli_sahne import hazirla as _diger_canli_hazirla
    from diger_canli_sahne import odunc_birak, odunc_yaz

    try:
        urun = db.session.get(Urun, urun_id)
        if (
            urun is None
            or urun.silindi_mi
            or _otonom_urun_satildi(urun)
            or str(getattr(urun, "kaynak_tipi", "") or "") == "canli_yayin"
        ):
            return {"success": False, "mesaj": "Ürün katalogda yok."}, 404
        kaynak = urun.dukkan_kodu or "gumus"
        if kaynak not in DUKKANLAR:
            return {"success": False, "mesaj": "Kaynak dükkan bulunamadı."}, 400
        istenen = str(istenen_dukkan or "").strip().lower()
        if istenen and istenen != kaynak:
            return {"success": False, "mesaj": "Kaynak dükkan ürünle eşleşmiyor."}, 400
        for kod, kaynak_oda in odalar.items():
            if kod != "diger" and kaynak_oda.get("aktif_urun_id") == urun.id:
                return {
                    "success": False,
                    "mesaj": "Bu ürün kendi dükkanının canlı sahnesinde.",
                }, 409
        en_yuksek = (
            OnTeklif.query.filter_by(urun_id=urun.id)
            .order_by(OnTeklif.teklif.desc(), OnTeklif.id.desc())
            .first()
        )
        if en_yuksek is not None:
            baslangic = float(en_yuksek.teklif or 0)
            kazanan = en_yuksek.musteri_adi or "Yok"
            kazanan_id = en_yuksek.musteri_id
        else:
            baslangic = float(urun.acilis_fiyati or 0)
            kazanan = "Yok"
            kazanan_id = None
        try:
            odunc_birak()
            yer = _diger_canli_hazirla(db, Urun, baslangic, urun.hemen_al_fiyati)
            if yer is None:
                return {"success": False, "mesaj": "Canlı sahne açılamadı."}, 500
            yer.urun_adi = (urun.urun_adi or "Ürün")[:200]
            yer.tanitim_yazisi = (urun.tanitim_yazisi or "")[:1500]
            yer.fotograflar = list(urun.fotograflar or [])
            yer.video = urun.video or ""
            yer.kategori = urun.kategori or "Genel"
            yer.hemen_al_fiyati = float(urun.hemen_al_fiyati or 0)
            yer.acilis_fiyati = baslangic
            yer.guncel_fiyat = baslangic
            yer.kazanan_adi = kazanan
            yer.kazanan_id = kazanan_id
            yer.durum = "Aktif"
            yer.stok_adedi = 1
            yer.silindi_mi = False
            yer.lot_no = int(urun.lot_no or 1)
            yer.kaynak_tipi = "canli_yayin"
            db.session.add(yer)
            db.session.commit()
            odunc_yaz(urun.id, yer.id)
            oda = odalar["diger"]
            with oda_kilitleri["diger"]:
                oda["sayac_aktif"] = False
                oda["sayac_gorev_id"] += 1
                oda["sayac_kalan"] = 0
                _gizli_pazarligi_kapat(oda)
                oda["aktif_urun_id"] = yer.id
                oda["canli_secere"] = (yer.tanitim_yazisi or "")[:1500]
                gorev = _pazarligi_hazirla(oda, yer)
                oda["sayac_kalan"] = 180
                oda["durum"]["pey"] = baslangic
                oda["durum"]["kazanan"] = kazanan
                oda["durum"]["kazanan_id"] = kazanan_id
                oda["son_teklif_veren_id"] = kazanan_id
                oda["lot_kapanis"] = ""
                oda["satildi"] = False
                oda["satis_tebrik_bekleniyor"] = False
                oda["karar_pey_geldi"] = False
                oda["son_hareket"] = time.time()
            paket = yer.to_dict()
            socketio.start_background_task(dukkan_geri_sayim_gorevi, "diger", gorev, "pazarlik")
            sahneyi_herkese_yayinla(
                "diger",
                paket,
                {
                    "dukkan": "diger",
                    "urun_id": yer.id,
                    "pey": baslangic,
                    "kazanan": kazanan,
                    "kazanan_id": kazanan_id,
                },
                yeni_urun=True,
            )
            _iki_odayi(
                "diger_canli_sahne",
                {
                    "dukkan": "diger",
                    "canli_yayin": True,
                    "secere": yer.tanitim_yazisi or "",
                    "tarandi": bool((yer.tanitim_yazisi or "").strip()),
                    "ai": False,
                    "urun_adi": yer.urun_adi,
                    "ad": yer.urun_adi,
                    "lot": yer.lot_no,
                },
                "diger",
            )
            socketio.emit("mezat_basladi_muzik", room="diger")
            ahmet_kisa_acilis_seslendir("diger", yer.urun_adi or "", baslangic, yer.lot_no or "")
            _sahne_anlik_yayinla("diger")
            return {
                "success": True,
                "mesaj": "Ürün Diğer sahnesine alındı. 180 saniyelik sayaç başladı.",
                "urun_id": urun.id,
                "kaynak_dukkan": kaynak,
                "baslangic": baslangic,
                "kazanan": kazanan,
            }, 200
        except Exception as hata:
            db.session.rollback()
            try:
                odunc_birak()
            except Exception:
                pass
            return {"success": False, "mesaj": "Sahneye alınamadı: " + str(hata)}, 500
    finally:
        db.session.remove()


def _sahne_kuyruk_karti(urun):
    en_yuksek = (
        OnTeklif.query.filter_by(urun_id=urun.id)
        .order_by(OnTeklif.teklif.desc(), OnTeklif.id.desc())
        .first()
    )
    if en_yuksek is not None:
        baslangic = float(en_yuksek.teklif or 0)
    else:
        baslangic = float(urun.acilis_fiyati or 0)
    return {
        "urun_id": int(urun.id),
        "lot_no": int(urun.lot_no or 0),
        "baslik": urun.urun_adi or "",
        "gorsel": _havuz_gorsel(urun),
        "kaynak_dukkan": urun.dukkan_kodu or "",
        "baslangic_fiyati": baslangic,
        "hemen_al": float(urun.hemen_al_fiyati or 0),
    }


def _sahne_kuyruguna_uygun_urun(urun_id):
    from diger_canli_sahne import odunc_mu

    urun = db.session.get(Urun, urun_id)
    if (
        urun is None
        or urun.silindi_mi
        or _otonom_urun_satildi(urun)
        or str(getattr(urun, "kaynak_tipi", "") or "") == "canli_yayin"
    ):
        return None, "Ürün katalogda yok.", 404
    kaynak = urun.dukkan_kodu or ""
    if kaynak not in DUKKANLAR:
        return None, "Kaynak dükkan bulunamadı.", 400
    if odunc_mu(urun.id):
        return None, "Bu ürün şu an Diğer canlı sahnesinde.", 409
    for kod, kaynak_oda in odalar.items():
        if kod != "diger" and kaynak_oda.get("aktif_urun_id") == urun.id:
            return None, "Bu ürün kendi dükkanının canlı sahnesinde.", 409
    return urun, "", 200


@app.route("/api/diger/sahne-kuyrugu", methods=["GET"])
def diger_sahne_kuyrugu():
    from diger_canli_sahne import kuyruk_listesi

    return jsonify({"success": True, "dukkan": "diger", "siradaki_urunler": kuyruk_listesi()})


@app.route("/api/diger/sahne-kuyrugu/ekle", methods=["POST"])
@admin_required
def diger_sahne_kuyrugu_ekle():
    from diger_canli_sahne import kuyruk_ekle

    veri = request.json or {}
    try:
        urun_id = int(veri.get("urun_id") or 0)
    except (TypeError, ValueError):
        return jsonify({"success": False, "mesaj": "Geçersiz ürün."}), 400
    try:
        urun, mesaj, kod = _sahne_kuyruguna_uygun_urun(urun_id)
        if urun is None:
            return jsonify({"success": False, "mesaj": mesaj}), kod
        istenen = str(veri.get("kaynak_dukkan") or "").strip().lower()
        kaynak = urun.dukkan_kodu or ""
        if istenen and istenen != kaynak:
            return jsonify({"success": False, "mesaj": "Kaynak dükkan ürünle eşleşmiyor."}), 400
        oldu, mesaj, liste = kuyruk_ekle(_sahne_kuyruk_karti(urun))
        if oldu:
            _sahne_kuyrugunu_yayinla()
        return jsonify({
            "success": oldu,
            "mesaj": mesaj,
            "siradaki_urunler": liste,
        }), (200 if oldu else 409)
    finally:
        db.session.remove()


@app.route("/api/diger/sahne-kuyrugu/cikar", methods=["POST"])
@admin_required
def diger_sahne_kuyrugu_cikar():
    from diger_canli_sahne import kuyruk_listesi, kuyruktan_dus

    veri = request.json or {}
    try:
        urun_id = int(veri.get("urun_id") or 0)
    except (TypeError, ValueError):
        return jsonify({"success": False, "mesaj": "Geçersiz ürün."}), 400
    if not kuyruktan_dus(urun_id):
        return jsonify({
            "success": False,
            "mesaj": "Ürün sırada yok.",
            "siradaki_urunler": kuyruk_listesi(),
        }), 404
    _sahne_kuyrugunu_yayinla()
    return jsonify({"success": True, "siradaki_urunler": kuyruk_listesi()})


@app.route("/api/diger/sahne-kuyrugu/sahneye-al", methods=["POST"])
@admin_required
def diger_sahne_kuyrugu_sahneye_al():
    from diger_canli_sahne import kuyruk_basa_koy, kuyruk_ilkini_cikar, kuyruk_listesi

    kart = kuyruk_ilkini_cikar()
    if kart is None:
        return jsonify({"success": False, "mesaj": "Sırada ürün yok.", "siradaki_urunler": []}), 404
    paket, kod = _diger_katalog_sahneye_al(kart.get("urun_id"), kart.get("kaynak_dukkan") or "")
    if not paket.get("success") and kod != 404:
        kuyruk_basa_koy(kart)
    _sahne_kuyrugunu_yayinla()
    paket["siradaki_urunler"] = kuyruk_listesi()
    return jsonify(paket), kod


@app.route("/api/diger/havuzdan-sahneye-al", methods=["POST"])
@admin_required
def diger_havuzdan_sahneye_al():
    from diger_canli_sahne import kuyruktan_dus

    veri = request.json or {}
    try:
        urun_id = int(veri.get("urun_id") or 0)
    except (TypeError, ValueError):
        return jsonify({"success": False, "mesaj": "Geçersiz ürün."}), 400
    istenen = str(veri.get("kaynak_dukkan") or "").strip().lower()
    paket, kod = _diger_katalog_sahneye_al(urun_id, istenen)
    if paket.get("success") and kuyruktan_dus(urun_id):
        _sahne_kuyrugunu_yayinla()
    return jsonify(paket), kod


def _kurumsal_satiri_var(deger):
    metin = str(deger or "").strip()
    if not metin or "girilecek" in metin.casefold():
        return ""
    sade = metin.replace(" ", "")
    if sade.upper().startswith("TR") and set(sade[2:]) <= {"0"}:
        return ""
    return metin


def _tl_yazi(tutar):
    try:
        sayi = float(tutar or 0)
    except (TypeError, ValueError):
        sayi = 0.0
    if sayi == int(sayi):
        return str(int(sayi))
    return str(sayi)


def _diger_satis_mesaji(kayit, sepet=None, kayitlar=None):
    from diger_canli_sahne import kumbara_hesapla

    kurumsal = {}
    try:
        kurumsal = kurumsal_bilgileri_oku() or {}
    except Exception:
        kurumsal = {}
    if not sepet:
        sepet = kumbara_hesapla(kayit.get("son_fiyat"))
        sepet["kayit_idler"] = [kayit.get("id")]
        sepet["urun_sayisi"] = 1
    idler = set(sepet.get("kayit_idler") or [])
    urunler = []
    if kayitlar and idler:
        urunler = [satir for satir in reversed(list(kayitlar)) if satir.get("id") in idler]
    if not urunler:
        urunler = [kayit]
    satirlar = [
        "Sayın {ad},".format(ad=(sepet.get("kazanan_adi") or kayit.get("kazanan_adi") or "kazanan")),
        "Kazandığınız ürünler:",
    ]
    for urun in urunler:
        satirlar.append("• Lot #{lot} — {ad} — {tutar} TL".format(
            lot=urun.get("lot_no") if urun.get("lot_no") not in (None, "") else "-",
            ad=urun.get("urun_adi") or "Eser",
            tutar=_tl_yazi(urun.get("son_fiyat")),
        ))
    satirlar.extend([
        "Toplam Tutar: {0} TL".format(_tl_yazi(sepet.get("toplam_tutar"))),
        "Kargo Ücreti: {0} TL".format(_tl_yazi(sepet.get("kargo_ucreti"))),
        "{etiket}: {tutar} TL".format(
            etiket=sepet.get("kargo_destek_etiket") or "Paylaşım ve beğeni kargo desteği (kargo bedeli)",
            tutar=_tl_yazi(sepet.get("kargo_destegi")),
        ),
        "Ödenecek Net Tutar: {0} TL".format(_tl_yazi(sepet.get("net_odenecek"))),
        "Otomatik kargo desteği yoktur. Paylaşım, beğeni ve etkileşim hak edişi varsa indirim yalnız kargo ücretinden düşülür: 750 TL altı sepette %10, 750 TL ve üzerinde %20. Komisyon %15 veya %25 değilse hak olsa da destek 0 TL'dir.",
        "7 gün ücretsiz tek koli birleştirme. Kargo çıkışı öncesi adres teyidi WhatsApp ile alınır.",
        "Ödemeniz bekleniyor. Havale/EFT açıklamasına adınızı ve lot numarasını yazınız.",
    ])
    banka = _kurumsal_satiri_var(kurumsal.get("bankaAdi"))
    alici = _kurumsal_satiri_var(kurumsal.get("aliciAdi"))
    iban = _kurumsal_satiri_var(kurumsal.get("iban"))
    telefon = _kurumsal_satiri_var(kurumsal.get("telefon"))
    if banka:
        satirlar.append("Banka: {0}".format(banka))
    if alici:
        satirlar.append("Alıcı: {0}".format(alici))
    if iban:
        satirlar.append("IBAN: {0}".format(iban))
    if telefon:
        satirlar.append("WhatsApp: {0}".format(telefon))
    return "\n".join(satirlar)


def _diger_satis_paketle(kayitlar_ham):
    from diger_canli_sahne import sepet_gruplari

    sepetler = sepet_gruplari(kayitlar_ham)
    harita = {}
    for sepet in sepetler:
        for kayit_id in sepet.get("kayit_idler") or []:
            harita[kayit_id] = sepet
    kayitlar = []
    for kayit in kayitlar_ham:
        satir = dict(kayit)
        sepet = harita.get(satir.get("id"))
        if sepet:
            satir["sepet"] = sepet
        satir["mesaj"] = _diger_satis_mesaji(satir, sepet, kayitlar_ham)
        kayitlar.append(satir)
    return kayitlar, sepetler


@app.route("/api/diger/satis-kayitlari", methods=["GET"])
@admin_required
def diger_satis_kayitlari():
    from diger_canli_sahne import satis_kayitlari

    kayitlar, sepetler = _diger_satis_paketle(satis_kayitlari())
    return jsonify({"success": True, "kayitlar": kayitlar, "sepetler": sepetler})


@app.route("/api/diger/musteri-sepeti", methods=["GET"])
def diger_musteri_sepeti():
    from diger_canli_sahne import musteri_sepeti_bul, satis_kayitlari

    from diger_canli_sahne import kumbara_gece_birlestir

    kaynak = kumbara_gece_birlestir(
        list(satis_kayitlari()) + _kumbara_capraz_kayitlari()
    )
    tekil, sepet, sepetler = musteri_sepeti_bul(
        kaynak,
        request.args.get("isim") or "",
        request.args.get("platform") or None,
    )
    kayitlar = []
    for kayit in tekil:
        satir = {anahtar: deger for anahtar, deger in kayit.items() if anahtar != "telefon"}
        satir["sepet"] = sepet
        kayitlar.append(satir)
    cevap = jsonify({
        "success": True,
        "kayitlar": kayitlar,
        "sepet": sepet,
        "sepetler": sepetler,
    })
    cevap.headers["Cache-Control"] = "no-store"
    return cevap


@app.route("/api/diger/satis-odendi", methods=["POST"])
@admin_required
def diger_satis_odendi():
    from diger_canli_sahne import satis_kayitlari, satis_odendi_isaretle

    veri = request.json or {}
    kayit = satis_odendi_isaretle(veri.get("id"))
    if kayit is None:
        return jsonify({"success": False, "mesaj": "Satış kaydı bulunamadı."}), 404
    kayitlar, _sepetler = _diger_satis_paketle(satis_kayitlari())
    bulunan = None
    for satir in kayitlar:
        if satir.get("id") == kayit.get("id"):
            bulunan = satir
            break
    return jsonify({"success": True, "kayit": bulunan or kayit})


@app.route("/satis-bitir", methods=["POST"])
@admin_required
def satis_bitir():
    veri = request.json or {}
    dukkan = dukkan_dogrula(veri.get("dukkan", "gumus"))
    oda = odalar[dukkan]

    with oda_kilitleri[dukkan]:
        oda["sayac_aktif"] = False
        oda["sayac_gorev_id"] += 1
        oda["durum"]["durum"] = "Satıldı"
        oda["durum"]["sure_bitis"] = 0
        biten_urun_id = oda["aktif_urun_id"]
        oda["aktif_urun_id"] = None
        _son_satisi_yaz(oda, oda["durum"].get("kazanan"), oda["durum"].get("pey"), biten_urun_id)

        urun = None
        satis_lot = ""
        satis_ad = "Eser"
        try:
            satis_fiyat = float(oda["durum"].get("pey") or 0)
        except (TypeError, ValueError):
            satis_fiyat = 0.0
        if biten_urun_id:
            urun = db.session.get(Urun, biten_urun_id)
            if urun:
                satis_lot = urun.lot_no
                satis_ad = urun.urun_adi or "Eser"
                fiyat = (
                    float(oda["durum"]["pey"])
                    if float(oda["durum"]["pey"] or 0) > 0
                    else float(urun.acilis_fiyati or 0)
                )
                satis_fiyat = fiyat
                _satisi_kesinlestir(
                    urun,
                    oda["durum"]["kazanan"],
                    oda["durum"].get("kazanan_id"),
                    fiyat,
                )
                db.session.add(urun)
                OnTeklif.query.filter_by(urun_id=biten_urun_id).delete()
                db.session.commit()
                _havuz_kaynagini_dusur(urun)
                urunu_kazanana_sepete_ekle(
                    biten_urun_id,
                    oda["durum"]["kazanan"],
                    oda["durum"].get("kazanan_id"),
                )

        _diger_canli_satis_kaydet(
            dukkan,
            urun,
            oda["durum"].get("kazanan"),
            oda["durum"].get("kazanan_id"),
            satis_fiyat,
            urun_adi=satis_ad,
            lot_no=satis_lot,
        )
        _bitir_paket = {
            "dukkan": dukkan,
            "urun_id": biten_urun_id,
            "satildi_mi": True,
            "kazanan": oda["durum"]["kazanan"],
            "kazanan_id": oda["durum"].get("kazanan_id"),
            "fiyat": oda["durum"]["pey"],
        }
        _bitir_paket.update(_satis_olay_alanlari(
            urun,
            oda["durum"]["kazanan"],
            oda["durum"].get("kazanan_id"),
            satis_fiyat,
            urun_adi=satis_ad,
            lot_no=satis_lot,
        ))
        _iki_odayi("sayac_bitti", _bitir_paket, dukkan)
        bota_haber_ver(
            "satis_bitti",
            {
                "dukkan": dukkan,
                "kazanan": oda["durum"]["kazanan"],
                "fiyat": oda["durum"]["pey"],
            },
        )
        _sahneyi_bosa_al(dukkan, "satildi")
        ahmet_usta_anons_yap(
            dukkan,
            ahmet_satis_cumlesi(satis_lot, satis_ad, oda["durum"]["kazanan"]),
            tur="satis",
        )
        bota_haber_ver("ahmet_sifirla", {"dukkan": dukkan})
        _admin_satisi_duyur(
            dukkan, biten_urun_id, oda["durum"]["kazanan"], oda["durum"]["pey"], "satis_bitir",
        )
    return jsonify({"success": True, "dukkan": dukkan})


@app.route("/son-peyi-iptal-et", methods=["POST"])
@admin_required
def son_peyi_iptal_et():
    veri = request.json or {}
    dukkan = dukkan_dogrula(veri.get("dukkan", "gumus"))
    oda = odalar[dukkan]

    if not oda["aktif_urun_id"]:
        return jsonify({"success": False, "mesaj": "Sahnede aktif ürün yok!"})

    with oda_kilitleri[dukkan]:
        son_teklif = (
            Teklif.query.filter_by(dukkan_kodu=dukkan, urun_id=oda["aktif_urun_id"])
            .order_by(Teklif.id.desc())
            .first()
        )
        if son_teklif:
            db.session.delete(son_teklif)
            db.session.commit()

        bir_onceki = (
            Teklif.query.filter_by(dukkan_kodu=dukkan, urun_id=oda["aktif_urun_id"])
            .order_by(Teklif.id.desc())
            .first()
        )
        urun = db.session.get(Urun, oda["aktif_urun_id"])
        if bir_onceki:
            oda["durum"]["pey"] = float(bir_onceki.tutar)
            oda["durum"]["kazanan"] = bir_onceki.musteri_adi
            oda["durum"]["kazanan_id"] = bir_onceki.musteri_id
            if urun:
                urun.guncel_fiyat = float(bir_onceki.tutar)
                urun.kazanan_adi = bir_onceki.musteri_adi
                urun.kazanan_id = bir_onceki.musteri_id
        else:
            oda["durum"]["pey"] = float(urun.acilis_fiyati or 0) if urun else 0
            oda["durum"]["kazanan"] = "Yok"
            oda["durum"]["kazanan_id"] = None
            if urun:
                urun.guncel_fiyat = float(urun.acilis_fiyati or 0)
                urun.kazanan_adi = "Yok"
                urun.kazanan_id = None

        if urun:
            db.session.add(urun)
            db.session.commit()

        _pey_duyur(
            dukkan,
            {
                "urun_id": oda["aktif_urun_id"],
                "pey": oda["durum"]["pey"],
                "kazanan": oda["durum"]["kazanan"],
                "kazanan_id": oda["durum"].get("kazanan_id"),
            },
        )
    return jsonify({"success": True})


@app.route("/tek-urun-iptal-et", methods=["POST"])
@admin_required
def tek_urun_iptal_et():
    veri = request.json or {}
    urun_id = veri.get("urun_id")

    if not urun_id:
        return jsonify({"success": False, "mesaj": "Ürün ID belirtilmedi."})

    urun = db.session.get(Urun, int(urun_id))
    if not urun:
        return jsonify({"success": False, "mesaj": "Ürün bulunamadı."})

    dukkan = urun.dukkan_kodu or "gumus"
    oda = odalar[dukkan]

    try:
        with oda_kilitleri[dukkan]:
            Teklif.query.filter_by(urun_id=urun.id).delete()
            OnTeklif.query.filter_by(urun_id=urun.id).delete()
            SepetItem.query.filter_by(urun_id=urun.id).delete()

            urun.durum = "Aktif"
            urun.kazanan_adi = "Yok"
            urun.kazanan_id = None
            urun.guncel_fiyat = float(urun.acilis_fiyati or 0)

            db.session.add(urun)
            db.session.commit()

            if oda["aktif_urun_id"] == urun.id:
                oda["sayac_aktif"] = False
                oda["sayac_gorev_id"] += 1
                _gizli_pazarligi_kapat(oda)
                oda["aktif_urun_id"] = None
                oda["durum"]["durum"] = "Bekliyor"
                oda["durum"]["sure_bitis"] = 0
                oda["durum"]["pey"] = float(urun.acilis_fiyati or 0)
                oda["durum"]["kazanan"] = "Yok"
                oda["durum"]["kazanan_id"] = None
                _pey_duyur(
                    dukkan,
                    {
                        "urun_id": urun.id,
                        "pey": oda["durum"]["pey"],
                        "kazanan": "Yok",
                        "kazanan_id": None,
                    },
                )

        return jsonify({
            "success": True,
            "mesaj": f"Lot #{urun.lot_no} ({urun.urun_adi}) satışı iptal edildi.",
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": str(e)}), 500


_GELIVER_FIRMA_KODLARI = {
    "yurtiçi kargo": "YURTICI_STANDART",
    "yurtici kargo": "YURTICI_STANDART",
    "yurtiçi": "YURTICI_STANDART",
    "aras kargo": "ARAS_STANDART",
    "aras": "ARAS_STANDART",
    "mng kargo": "MNG_STANDART",
    "mng": "MNG_STANDART",
    "kolay gelsin": "KOLAYGELSIN_STANDART",
    "hepsijet": "HEPSIJET_STANDART",
    "ptt kargo": "PTT_STANDART",
    "ptt": "PTT_STANDART",
}


def _geliver_metin(nesne, *adlar, derinlik=0):
    if derinlik > 4 or not isinstance(nesne, dict):
        return ""
    for ad in adlar:
        deger = nesne.get(ad)
        if isinstance(deger, str) and deger.strip():
            return deger.strip()
    for anahtar in ("data", "shipment", "result"):
        ic = nesne.get(anahtar)
        if isinstance(ic, dict):
            bulunan = _geliver_metin(ic, *adlar, derinlik=derinlik + 1)
            if bulunan:
                return bulunan
    return ""


def _geliver_teklif_id(yanit, firma_kodu):
    kutular = [yanit]
    if isinstance(yanit, dict):
        for anahtar in ("data", "shipment"):
            ic = yanit.get(anahtar)
            if isinstance(ic, dict):
                kutular.append(ic)
    teklifler = []
    en_ucuz = ""
    for kutu in kutular:
        if not isinstance(kutu, dict):
            continue
        offers = kutu.get("offers")
        if isinstance(offers, list):
            teklifler.extend(oge for oge in offers if isinstance(oge, dict))
        elif isinstance(offers, dict):
            liste = offers.get("list") or offers.get("offers") or []
            if isinstance(liste, list):
                teklifler.extend(oge for oge in liste if isinstance(oge, dict))
            ucuz = offers.get("cheapest")
            if isinstance(ucuz, dict) and ucuz.get("id"):
                en_ucuz = str(ucuz.get("id"))
    kok = (firma_kodu or "").split("_")[0]
    for teklif in teklifler:
        servis = str(
            teklif.get("providerServiceCode") or teklif.get("providerCode") or ""
        ).upper()
        if kok and kok in servis and teklif.get("id"):
            return str(teklif.get("id"))
    if en_ucuz:
        return en_ucuz
    if teklifler and teklifler[0].get("id"):
        return str(teklifler[0].get("id"))
    return ""


def _geliver_gonderi_olustur(urun, firma):
    token = (os.environ.get("GELIVER_API_TOKEN") or "").strip()
    if not token:
        return None, "Geliver anahtarı tanımlı değil."
    gonderen = (os.environ.get("GELIVER_SENDER_ADDRESS_ID") or "").strip()
    if not gonderen:
        return None, (
            "Geliver gönderen adresi eksik. GELIVER_SENDER_ADDRESS_ID tanımlayın "
            "veya takip numarasını elle girin."
        )
    alici = None
    if urun.kazanan_id:
        alici = db.session.get(Kullanici, urun.kazanan_id)
    ad = (alici.ad_soyad if alici and alici.ad_soyad else urun.kazanan_adi) or "Alıcı"
    telefon = "".join(ch for ch in str((alici.telefon if alici else "") or "") if ch.isdigit())
    if telefon.startswith("0") and len(telefon) == 11:
        telefon = "+90" + telefon[1:]
    elif telefon.startswith("90") and len(telefon) == 12:
        telefon = "+" + telefon
    elif len(telefon) == 10:
        telefon = "+90" + telefon
    if not telefon:
        return None, "Alıcının telefonu kayıtlı değil. Takip numarasını elle girin."
    adres = (alici.adres if alici and alici.adres else "") or "Adres belirtilmedi"
    email = (alici.email if alici and alici.email else "") or "alici@hamidocanli.com"
    firma_kodu = _GELIVER_FIRMA_KODLARI.get(
        (firma or "").strip().lower(), "YURTICI_STANDART"
    )
    basliklar = {
        "Authorization": "Bearer " + token,
        "Content-Type": "application/json",
    }
    govde = {
        "senderAddressID": gonderen,
        "recipientAddress": {
            "name": ad[:80],
            "email": email[:120],
            "phone": telefon,
            "address1": adres[:240],
            "countryCode": "TR",
            "cityName": "İstanbul",
            "cityCode": "34",
            "districtName": "Merkez",
        },
        "length": "10",
        "width": "10",
        "height": "10",
        "distanceUnit": "cm",
        "weight": "1",
        "massUnit": "kg",
        "providerServiceCode": firma_kodu,
        "items": [{
            "title": (urun.urun_adi or "Mezat ürünü")[:120],
            "quantity": 1,
        }],
        "order": {
            "orderNumber": "LOT-%s" % (urun.lot_no or urun.id),
            "sourceIdentifier": "https://hamidocanli.com",
            "totalAmount": str(int(float(urun.guncel_fiyat or urun.acilis_fiyati or 0))),
            "totalAmountCurrency": "TRY",
        },
    }
    try:
        yanit = requests.post(
            "https://api.geliver.io/api/v1/shipments",
            json=govde,
            headers=basliklar,
            timeout=25,
        )
        try:
            paket = yanit.json()
        except ValueError:
            paket = {}
        if yanit.status_code >= 400:
            mesaj = _geliver_metin(paket, "message", "error", "mesaj") or (
                "Geliver gönderi oluşturamadı (HTTP %s)." % yanit.status_code
            )
            return None, mesaj
        takip = _geliver_metin(paket, "trackingNumber", "trackingNo")
        etiket = _geliver_metin(paket, "labelURL", "labelUrl", "responsiveLabelURL")
        if takip or etiket:
            return {"takip_no": takip, "barkod_url": etiket}, ""
        teklif_id = _geliver_teklif_id(paket, firma_kodu)
        if not teklif_id:
            return None, "Geliver teklif döndürmedi. Takip numarasını elle girebilirsiniz."
        kabul = requests.post(
            "https://api.geliver.io/api/v1/transactions",
            json={"offerID": teklif_id},
            headers=basliklar,
            timeout=25,
        )
        try:
            sonuc = kabul.json()
        except ValueError:
            sonuc = {}
        if kabul.status_code >= 400:
            mesaj = _geliver_metin(sonuc, "message", "error", "mesaj") or (
                "Geliver etiketi kesilemedi (HTTP %s)." % kabul.status_code
            )
            return None, mesaj
        takip = _geliver_metin(sonuc, "trackingNumber", "trackingNo")
        etiket = _geliver_metin(sonuc, "labelURL", "labelUrl", "responsiveLabelURL")
        if not takip and not etiket:
            return None, "Geliver takip numarası döndürmedi. Takip numarasını elle girebilirsiniz."
        return {"takip_no": takip, "barkod_url": etiket}, ""
    except requests.RequestException as hata:
        return None, "Geliver bağlantısı kurulamadı: %s" % hata


@app.route("/admin/kargo-olustur", methods=["POST"])
@admin_required
def admin_kargo_olustur():
    veri = request.get_json(silent=True) or {}
    try:
        urun_id = int(veri.get("urun_id") or 0)
    except (TypeError, ValueError):
        urun_id = 0
    if not urun_id:
        return jsonify({"success": False, "mesaj": "Ürün seçilmedi."}), 400
    urun = db.session.get(Urun, urun_id)
    if not urun or urun.silindi_mi:
        return jsonify({"success": False, "mesaj": "Ürün bulunamadı."}), 404
    firma = (veri.get("kargo_firmasi") or "Yurtiçi Kargo").strip()[:50] or "Yurtiçi Kargo"
    takip = (veri.get("takip_no") or veri.get("kargo_takip_no") or "").strip()[:100]
    token = (os.environ.get("GELIVER_API_TOKEN") or "").strip()
    elle_girildi = bool(takip)
    barkod = (getattr(urun, "kargo_barkod_url", None) or "").strip()
    if token and not takip:
        gelen, hata = _geliver_gonderi_olustur(urun, firma)
        if hata or not gelen:
            return jsonify({
                "success": False,
                "mesaj": hata or "Geliver gönderisi oluşturulamadı.",
            }), 502
        takip = (gelen.get("takip_no") or "")[:100]
        if gelen.get("barkod_url"):
            barkod = gelen.get("barkod_url")
    elif not takip and not barkod:
        return jsonify({
            "success": False,
            "mesaj": "Takip numarası girin. Geliver anahtarı tanımlıysa alanı boş bırakabilirsiniz.",
        }), 400
    try:
        urun.kargo_firmasi = firma
        urun.kargo_takip_no = takip or urun.kargo_takip_no
        if hasattr(urun, "kargo_barkod_url"):
            urun.kargo_barkod_url = barkod
        db.session.commit()
    except Exception:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": "Kargo bilgisi kaydedilemedi."}), 500
    return jsonify({
        "success": True,
        "mesaj": "Kargo kaydedildi." if elle_girildi or not token else "Kargo oluşturuldu.",
        "urun_id": urun.id,
        "kargo_firmasi": urun.kargo_firmasi or "",
        "takip_no": urun.kargo_takip_no or "",
        "kargo_barkod_url": getattr(urun, "kargo_barkod_url", None) or "",
    })


@app.route("/admin/lojistik/etiket", methods=["POST"])
@admin_required
def admin_lojistik_etiket():
    from lojistik_sevkiyat import etiket_html
    veri = request.get_json(silent=True) or {}
    try:
        sayfa = etiket_html(veri)
    except Exception:
        return jsonify({"success": False, "mesaj": "Etiket hazırlanamadı."}), 500
    return Response(sayfa, mimetype="text/html; charset=utf-8")


@app.route("/admin/lojistik/icmal", methods=["POST"])
@admin_required
def admin_lojistik_icmal():
    from lojistik_sevkiyat import icmal_html
    veri = request.get_json(silent=True) or {}
    koliler = veri.get("koliler") if isinstance(veri, dict) else []
    if not isinstance(koliler, list):
        koliler = []
    try:
        sayfa = icmal_html(koliler[:200])
    except Exception:
        return jsonify({"success": False, "mesaj": "İcmal hazırlanamadı."}), 500
    return Response(sayfa, mimetype="text/html; charset=utf-8")


@app.route("/musteri-dosya-sil", methods=["POST"])
@admin_required
def musteri_dosya_sil():
    veri = request.json or {}
    ham_ad = (veri.get("musteri_adi") or "").strip()
    musteri_id = veri.get("musteri_id")

    if not ham_ad and not musteri_id:
        return jsonify({
            "success": False, "mesaj": "Müşteri bilgisi belirtilmedi.",
        })

    try:
        hedef_kullanici = None
        if musteri_id:
            hedef_kullanici = db.session.get(Kullanici, int(musteri_id))

        if not hedef_kullanici and ham_ad:
            saf_ad = saf_isim_temizle(ham_ad)
            hedef_kullanici = (
                Kullanici.query.filter(
                    Kullanici.silindi_mi.is_(False),
                    Kullanici.ad_soyad.ilike(saf_ad),
                ).first()
            )

        if hedef_kullanici:
            SepetItem.query.filter_by(musteri_id=hedef_kullanici.id).delete()
            satilanlar = Urun.query.filter(
                or_(Urun.durum == "Satıldı", Urun.durum == "satildi"),
                Urun.silindi_mi.is_(False),
                Urun.kazanan_id == hedef_kullanici.id,
            ).all()

            for u in satilanlar:
                u.durum = "Aktif"
                u.kazanan_adi = "Yok"
                u.kazanan_id = None
                u.guncel_fiyat = float(u.acilis_fiyati or 0)
                Teklif.query.filter_by(urun_id=u.id).delete()
                OnTeklif.query.filter_by(urun_id=u.id).delete()
                SepetItem.query.filter_by(urun_id=u.id).delete()
                db.session.add(u)

                d_kod = u.dukkan_kodu or "gumus"
                if odalar[d_kod]["aktif_urun_id"] == u.id:
                    odalar[d_kod]["aktif_urun_id"] = None
                    odalar[d_kod]["durum"]["pey"] = float(u.acilis_fiyati or 0)
                    odalar[d_kod]["durum"]["kazanan"] = "Yok"
                    odalar[d_kod]["durum"]["kazanan_id"] = None

            db.session.commit()

        return jsonify({
            "success": True,
            "mesaj": "Müşterinin tüm dosyası sıfırlandı ve ürünler havuza alındı.",
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/cloudinary-imza", methods=["POST"])
@admin_required
def cloudinary_imza():
    cloud_name = (os.environ.get("CLOUDINARY_CLOUD_NAME") or "").strip()
    api_key = (os.environ.get("CLOUDINARY_API_KEY") or "").strip()
    api_secret = (os.environ.get("CLOUDINARY_API_SECRET") or "").strip()
    if not cloud_name or not api_key or not api_secret:
        return jsonify({
            "success": False,
            "mesaj": (
                "Cloudinary anahtarları eksik. CLOUDINARY_CLOUD_NAME, "
                "CLOUDINARY_API_KEY ve CLOUDINARY_API_SECRET tanımlı olmalı."
            ),
        }), 400
    timestamp = int(time.time())
    signature = hashlib.sha1(
        f"folder=halic-antik&timestamp={timestamp}{api_secret}".encode("utf-8")
    ).hexdigest()
    return jsonify({
        "success": True,
        "cloud_name": cloud_name,
        "api_key": api_key,
        "timestamp": timestamp,
        "folder": "halic-antik",
        "signature": signature,
    })


@app.route("/urun-ekle", methods=["POST"])
@admin_required
def urun_ekle():
    try:
        dukkan = dukkan_dogrula(request.form.get("dukkan", "gumus"))
        ham_adresler = request.form.getlist("medya_urls")

        fotograflar = []
        video_url = ""
        ses_url = ""
        video_uzantilari = (
            ".mp4", ".mov", ".avi", ".webm", ".mkv", ".3gp", ".m4v"
        )
        ses_uzantilari = (".mp3", ".wav", ".ogg", ".m4a")

        for ham in ham_adresler:
            url = str(ham or "").strip()
            if not url.startswith("https://res.cloudinary.com/"):
                continue
            yol = url.split("?", 1)[0].lower()
            if "/video/upload/" in yol or yol.endswith(video_uzantilari):
                if not video_url:
                    video_url = url
                fotograflar.append(url)
            elif yol.endswith(ses_uzantilari):
                if not ses_url:
                    ses_url = url
                fotograflar.append(url)
            else:
                fotograflar.append(url)

        lot_raw = request.form.get("lot")
        if lot_raw and str(lot_raw).strip().isdigit():
            lot_no = int(lot_raw)
        else:
            en_yuksek_lot = (
                db.session.query(func.max(Urun.lot_no))
                .filter(Urun.dukkan_kodu == dukkan, Urun.silindi_mi.is_(False))
                .scalar()
            )
            lot_no = (en_yuksek_lot + 1) if en_yuksek_lot else 1

        ted_id_raw = request.form.get("tedarikci_id")
        secili_tedarikci_id = (
            int(ted_id_raw) if ted_id_raw and str(ted_id_raw).isdigit() else None
        )

        yeni_urun = Urun(
            dukkan_kodu=dukkan,
            lot_no=lot_no,
            urun_adi=request.form.get("ad", "İsimsiz Ürün"),
            kategori=kategori_ad_temizle(request.form.get("kategori", "Genel")),
            acilis_fiyati=float(request.form.get("fiyat") or 0),
            guncel_fiyat=float(request.form.get("fiyat") or 0),
            hemen_al_fiyati=float(request.form.get("hemen_al_fiyat") or 0),
            tanitim_yazisi=request.form.get("tanitim_yazisi", ""),
            fotograflar=fotograflar,
            video=video_url,
            ses_dosyasi=ses_url,
            durum="Aktif",
            silindi_mi=False,
            tedarikci_id=secili_tedarikci_id,
        )
        if hasattr(yeni_urun, "eklenme_tarihi") and getattr(yeni_urun, "eklenme_tarihi", None) is None:
            yeni_urun.eklenme_tarihi = datetime.now()
        db.session.add(yeni_urun)
        db.session.commit()

        socketio.emit(
            "yeni_urun_bildirimi",
            {
                "dukkan": dukkan,
                "lot": lot_no,
                "ad": yeni_urun.urun_adi,
                "fiyat": yeni_urun.acilis_fiyati,
                "mesaj": f"Yeni Eser Yayında: Lot #{lot_no} {yeni_urun.urun_adi} kataloğa eklendi!",
            },
        )

        return jsonify({"success": True, "dukkan": dukkan, "lot_no": lot_no})
    except Exception as e:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": str(e)}), 500


@app.route("/urun-guncelle", methods=["POST"])
@admin_required
def urun_guncelle():
    veri = request.json or {}
    urun_id = veri.get("id")
    urun = db.session.get(Urun, urun_id)
    if not urun or urun.silindi_mi:
        return jsonify({"success": False, "mesaj": "Ürün bulunamadı!"})

    eski_dukkan = urun.dukkan_kodu or "gumus"
    yeni_dukkan = dukkan_dogrula(veri.get("dukkan", eski_dukkan))
    oda = odalar[eski_dukkan]

    try:
        urun.dukkan_kodu = yeni_dukkan
        urun.lot_no = int(veri.get("lot", urun.lot_no))
        urun.urun_adi = veri.get("ad", urun.urun_adi)
        urun.kategori = kategori_ad_temizle(veri.get("kategori", urun.kategori))
        urun.acilis_fiyati = float(veri.get("fiyat", urun.acilis_fiyati))
        urun.hemen_al_fiyati = float(
            veri.get("hemen_al_fiyat", urun.hemen_al_fiyati)
        )
        urun.tanitim_yazisi = veri.get("tanitim_yazisi", urun.tanitim_yazisi)

        ted_val = veri.get("tedarikci_id")
        urun.tedarikci_id = (
            int(ted_val) if ted_val and str(ted_val).isdigit() else None
        )

        if oda["aktif_urun_id"] == urun.id:
            if eski_dukkan != yeni_dukkan:
                oda["aktif_urun_id"] = None
                oda["durum"]["durum"] = "Bekliyor"
                oda["durum"]["sure_bitis"] = 0
                oda["durum"]["pey"] = 0
                oda["durum"]["kazanan"] = "Yok"
                oda["durum"]["kazanan_id"] = None
            elif oda["durum"]["pey"] == 0:
                oda["durum"]["pey"] = urun.acilis_fiyati
                urun.guncel_fiyat = urun.acilis_fiyati

        db.session.add(urun)
        db.session.commit()

        if oda["aktif_urun_id"] == urun.id and eski_dukkan == yeni_dukkan:
            sahneyi_herkese_yayinla(eski_dukkan, urun.to_dict())
        return jsonify({"success": True, "mesaj": "Ürün başarıyla güncellendi."})
    except Exception as e:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": str(e)}), 500


@app.route("/urun-sil", methods=["POST"])
@admin_required
def urun_sil():
    veri = request.json or {}
    urun_id = veri.get("id")
    urun = db.session.get(Urun, urun_id)
    if urun:
        dukkan = urun.dukkan_kodu or "gumus"
        urun.silindi_mi = True
        urun.silinme_tarihi = suan_utc()

        if odalar[dukkan]["aktif_urun_id"] == urun.id:
            odalar[dukkan]["aktif_urun_id"] = None
            odalar[dukkan]["durum"]["durum"] = "Bekliyor"
            odalar[dukkan]["durum"]["sure_bitis"] = 0
            odalar[dukkan]["durum"]["pey"] = 0
            odalar[dukkan]["durum"]["kazanan"] = "Yok"
            odalar[dukkan]["durum"]["kazanan_id"] = None

        db.session.commit()
        return jsonify({"success": True, "mesaj": "Ürün çöp kutusuna taşındı."})
    return jsonify({"success": False, "mesaj": "Ürün bulunamadı."})


# YÖNETİCİ MÜŞTERİ DURUM GÜNCELLEME (ANLIK BAN/SUSTURMA SİNYALİ)
@app.route("/musteri-durum-guncelle", methods=["POST"])
@admin_required
def musteri_durum_guncelle():
    veri = request.json or {}
    kullanici_id = veri.get("kullanici_id")
    yeni_durum = veri.get("durum")

    kullanici = db.session.get(Kullanici, int(kullanici_id))
    if kullanici:
        kullanici.durum = yeni_durum
        kullanici.onayli_mi = yeni_durum == "onayli"
        if yeni_durum == "engellendi":
            kullanici.is_banned = True
            kullanici.onayli_mi = False
            kara_listeye_yaz(kullanici)
        elif yeni_durum == "onayli":
            bani_kaldir(kullanici)
        db.session.commit()

        if yeni_durum == "engellendi":
            socketio.emit("kullanici_engellendi", {
                "kullanici_id": kullanici.id,
                "ban": True,
                "mesaj": BAN_MESAJI,
            })
            kullanici_soketlerini_kes(kullanici.id)
            
        return jsonify({"success": True, "mesaj": f"Müşteri durumu {yeni_durum} olarak güncellendi."})
    return jsonify({"success": False, "mesaj": "Kullanıcı bulunamadı."})


@app.route("/musteri-sil", methods=["POST"])
@admin_required
def musteri_sil():
    veri = request.json or {}
    kullanici_id = veri.get("kullanici_id")
    kullanici = db.session.get(Kullanici, int(kullanici_id)) if kullanici_id else None
    if kullanici:
        kullanici.silindi_mi = True
        kullanici.silinme_tarihi = suan_utc()
        db.session.commit()
        return jsonify({"success": True, "mesaj": "Müşteri çöp kutusuna taşındı."})
    return jsonify({"success": False, "mesaj": "Müşteri bulunamadı."})


# ==========================================
# ÇÖP KUTUSU İŞLEMLERİ
# ==========================================
@app.route("/cop-kutusu-listele", methods=["GET"])
@admin_required
def cop_kutusu_listele():
    try:
        silinen_urunler = (
            Urun.query.filter_by(silindi_mi=True)
            .order_by(Urun.silinme_tarihi.desc())
            .limit(100)
            .all()
        )
        silinen_musteriler = (
            Kullanici.query.filter_by(silindi_mi=True)
            .order_by(Kullanici.silinme_tarihi.desc())
            .limit(100)
            .all()
        )

        return jsonify({
            "success": True,
            "urunler": [
                {
                    "id": u.id,
                    "lot": u.lot_no,
                    "ad": u.urun_adi,
                    "fiyat": u.acilis_fiyati,
                    "silinme_tarihi": (
                        u.silinme_tarihi.strftime("%d.%m.%Y %H:%M")
                        if u.silinme_tarihi
                        else "-"
                    ),
                }
                for u in silinen_urunler
            ],
            "musteriler": [
                {
                    "id": m.id,
                    "ad": m.ad_soyad,
                    "tel": m.telefon,
                    "silinme_tarihi": (
                        m.silinme_tarihi.strftime("%d.%m.%Y %H:%M")
                        if m.silinme_tarihi
                        else "-"
                    ),
                }
                for m in silinen_musteriler
            ],
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({"success": False, "urunler": [], "musteriler": []})
    finally:
        db.session.remove()


@app.route("/cop-kutusundan-geri-yukle", methods=["POST"])
@admin_required
def cop_kutusundan_geri_yukle():
    veri = request.json or {}
    tur = veri.get("tur")
    kayit_id = veri.get("id")

    if tur == "urun":
        urun = db.session.get(Urun, kayit_id)
        if urun:
            urun.silindi_mi = False
            urun.silinme_tarihi = None
            db.session.commit()
            return jsonify({"success": True, "mesaj": "Ürün geri yüklendi."})
    elif tur == "musteri":
        kullanici = db.session.get(Kullanici, kayit_id)
        if kullanici:
            kullanici.silindi_mi = False
            kullanici.silinme_tarihi = None
            db.session.commit()
            return jsonify({"success": True, "mesaj": "Müşteri geri yüklendi."})

    return jsonify({"success": False, "mesaj": "Kayıt bulunamadı."})


@app.route("/cop-kutusundan-kalici-sil", methods=["POST"])
@admin_required
def cop_kutusundan_kalici_sil():
    veri = request.json or {}
    tur = veri.get("tur")
    kayit_id = veri.get("id")

    try:
        if tur == "urun":
            urun = db.session.get(Urun, kayit_id)
            if urun:
                dukkan = urun.dukkan_kodu or "gumus"
                Teklif.query.filter_by(urun_id=urun.id).delete()
                OnTeklif.query.filter_by(urun_id=urun.id).delete()
                SepetItem.query.filter_by(urun_id=urun.id).delete()
                UrunTakip.query.filter_by(urun_id=urun.id).delete()

                if odalar[dukkan]["aktif_urun_id"] == urun.id:
                    odalar[dukkan]["aktif_urun_id"] = None
                    odalar[dukkan]["durum"]["durum"] = "Bekliyor"
                    odalar[dukkan]["durum"]["sure_bitis"] = 0
                    odalar[dukkan]["durum"]["pey"] = 0
                    odalar[dukkan]["durum"]["kazanan"] = "Yok"
                    odalar[dukkan]["durum"]["kazanan_id"] = None

                db.session.delete(urun)
                db.session.commit()
                return jsonify({
                    "success": True, "mesaj": "Ürün kalıcı olarak silindi.",
                })
        elif tur == "musteri":
            kullanici = db.session.get(Kullanici, kayit_id)
            if kullanici:
                Teklif.query.filter_by(musteri_id=kullanici.id).delete()
                OnTeklif.query.filter_by(musteri_id=kullanici.id).delete()
                SepetItem.query.filter_by(musteri_id=kullanici.id).delete()
                UrunTakip.query.filter_by(musteri_id=kullanici.id).delete()
                db.session.delete(kullanici)
                db.session.commit()
                return jsonify({
                    "success": True, "mesaj": "Müşteri kalıcı olarak silindi.",
                })
    except Exception as e:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": str(e)}), 500

    return jsonify({"success": False, "mesaj": "Kayıt bulunamadı."})


@app.route("/cop-kutusunu-kalici-bosalt", methods=["POST"])
@admin_required
def cop_kutusunu_kalici_bosalt():
    try:
        urunler = Urun.query.filter(Urun.silindi_mi.is_(True)).all()
        adet = 0
        for urun in urunler:
            dukkan = urun.dukkan_kodu or "gumus"
            Teklif.query.filter_by(urun_id=urun.id).delete()
            OnTeklif.query.filter_by(urun_id=urun.id).delete()
            SepetItem.query.filter_by(urun_id=urun.id).delete()
            UrunTakip.query.filter_by(urun_id=urun.id).delete()
            if dukkan in odalar and odalar[dukkan].get("aktif_urun_id") == urun.id:
                odalar[dukkan]["aktif_urun_id"] = None
                odalar[dukkan]["durum"]["durum"] = "Bekliyor"
                odalar[dukkan]["durum"]["sure_bitis"] = 0
                odalar[dukkan]["durum"]["pey"] = 0
                odalar[dukkan]["durum"]["kazanan"] = "Yok"
                odalar[dukkan]["durum"]["kazanan_id"] = None
            db.session.delete(urun)
            adet += 1
        db.session.commit()
        return jsonify({
            "success": True,
            "silinen": adet,
            "mesaj": f"Çöp kutusundaki {adet} ürün kalıcı olarak silindi.",
        })
    except Exception as hata:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": f"Çöp kutusu boşaltılamadı: {hata}"}), 500


# ==========================================
# 7/24 OTONOM MEZAT ÇOKLU MOTOR YÖNETİMİ
# ==========================================
def _otonom_salonlari_uygula(durum, nesil):
    """17 salonu istek dışında açar veya kapatır. Yeni komut eski işi keser."""
    global _otonom_toplu_islem
    with app.app_context():
        _otonom_toplu_islem = True
        try:
            for indeks, d in enumerate(list(DUKKANLAR.keys())):
                if nesil != _otonom_toplu_nesil:
                    break
                try:
                    if indeks > 0:
                        _oturumu_birak()
                        socketio.sleep(0.05)
                    if nesil != _otonom_toplu_nesil:
                        break
                    if durum:
                        _otonomu_baslat(d)
                    else:
                        _otonomu_durdur(d)
                except Exception as hata:
                    print(f"[OTONOM] {d} iz:\n{traceback.format_exc()}", flush=True)
                    try:
                        db.session.rollback()
                    except Exception:
                        pass
                    _otonom_hatayi_bildir(d, hata)
                finally:
                    try:
                        db.session.remove()
                    except Exception:
                        pass
        finally:
            sahibi = nesil == _otonom_toplu_nesil
            if sahibi:
                _otonom_toplu_islem = False
                try:
                    _dukkan_canli_yayinla()
                except Exception as hata:
                    print(f"[OTONOM] canli harita: {hata}", flush=True)
            try:
                db.session.remove()
            except Exception:
                pass


@app.route("/api/admin/otonom-mezat-kontrol", methods=["POST"])
@admin_required
def otonom_mezat_kontrol():
    global _otonom_toplu_nesil
    try:
        veri = request.json or {}
        hedef = str(veri.get("dukkan", "tumu") or "tumu").strip().lower()
        durum = bool(veri.get("aktif", False))
        if hedef == "tumu":
            _otonom_toplu_nesil += 1
            socketio.start_background_task(
                _otonom_salonlari_uygula, durum, _otonom_toplu_nesil
            )
            return jsonify({
                "success": True,
                "ok": True,
                "mesaj": (
                    "17 salon başlatılıyor..."
                    if durum
                    else "17 salon durduruluyor..."
                ),
            })
        hedefler = [dukkan_dogrula(hedef)]
        baslatilan = []
        lot_yok = []
        hatalar = []

        for indeks, d in enumerate(hedefler):
            try:
                if durum and len(hedefler) > 1 and indeks > 0:
                    _oturumu_birak()
                    socketio.sleep(0.05)
                if durum:
                    lot = _otonomu_baslat(d)
                    if lot is None:
                        lot_yok.append(d)
                    else:
                        baslatilan.append({"dukkan": d, "lot": lot})
                else:
                    _otonomu_durdur(d)
            except Exception as hata:
                print(f"[OTONOM] {d} iz:\n{traceback.format_exc()}", flush=True)
                try:
                    db.session.rollback()
                except Exception:
                    pass
                hatalar.append({"dukkan": d, "mesaj": str(hata)})
                _otonom_hatayi_bildir(d, hata)

        def _ad(kod):
            return (DUKKANLAR.get(kod) or {}).get("ad") or kod

        if durum:
            mesaj = f"{len(baslatilan)} salonda otonom tur tetiklendi."
            if lot_yok:
                mesaj += " Satılmamış lotu olmayan salonlar: " + ", ".join(_ad(k) for k in lot_yok) + "."
        else:
            kapanan = _ad(hedef) if hedef != "tumu" else f"{len(hedefler)} salon"
            mesaj = f"Otonom mezat durduruldu: {kapanan}. Sahneler ve sayaçlar kapatıldı."

        if hatalar:
            mesaj += " Hata: " + "; ".join(
                f"{_ad(h['dukkan'])}: {h['mesaj']}" for h in hatalar
            )

        durumlar = {}
        for kod in DUKKANLAR:
            if dukkan_kalici_durum is not None:
                try:
                    durumlar[kod] = dukkan_kalici_durum.otonom_mu(kod)
                    continue
                except Exception:
                    pass
            durumlar[kod] = bool(odalar[kod].get("otonom_aktif"))

        cevap = {
            "success": not hatalar,
            "mesaj": mesaj,
            "baslatilan_dukkanlar": baslatilan,
            "lot_bulunamayan": lot_yok,
            "hatalar": hatalar,
            "durumlar": durumlar,
        }
        return jsonify(cevap), (200 if not hatalar else 500)
    except Exception as hata:
        db.session.rollback()
        return jsonify({
            "success": False,
            "mesaj": f"Otonom kontrol başarısız: {hata}",
        }), 500


MUZIK_VARSAYILAN_VIDEO = "j12l7mQANFU"
MUZIK_ISTASYON_SIRASI = (
    ("nostalji", "Nostalji / Taş Plak"),
    ("tsm", "Türk Sanat Müziği"),
    ("akustik", "Akustik / Enstrümantal"),
    ("fon", "Dinlendirici / Fon"),
)
_MUZIK_ISTASYON_KILIT = threading.Lock()
_YT_KIMLIK = re.compile(r"^[A-Za-z0-9_-]{6,128}$")


def _muzik_istasyon_dosyasi():
    os.makedirs(os.path.join(basedir, "instance"), exist_ok=True)
    return os.path.join(basedir, "instance", "muzik_istasyonlari.json")


def _muzik_istasyon_varsayilan():
    return {
        kod: {"id": MUZIK_VARSAYILAN_VIDEO, "tur": "video", "ad": ad}
        for kod, ad in MUZIK_ISTASYON_SIRASI
    }


def _youtube_kimlik_ayikla(ham):
    metin = (ham or "").strip()
    if not metin:
        return "", "video"
    if "playlist?list=" in metin or "/playlist?" in metin:
        if "list=" in metin:
            return metin.split("list=", 1)[1].split("&", 1)[0], "playlist"
    if "youtu.be/" in metin:
        parca = metin.split("youtu.be/", 1)[1]
        return parca.split("?")[0].split("&")[0].split("/")[0], "video"
    if "v=" in metin:
        return metin.split("v=", 1)[1].split("&", 1)[0], "video"
    if "list=" in metin:
        return metin.split("list=", 1)[1].split("&", 1)[0], "playlist"
    temiz = metin.split("?")[0].split("&")[0].split("/")[-1]
    if temiz.startswith(("PL", "UU", "OL", "LL", "RD", "FL")) and len(temiz) > 12:
        return temiz, "playlist"
    return temiz, "video"


def muzik_istasyonlarini_oku():
    kayit = _muzik_istasyon_varsayilan()
    yol = _muzik_istasyon_dosyasi()
    try:
        with open(yol, "r", encoding="utf-8") as f:
            gelen = json.load(f)
    except (OSError, ValueError):
        gelen = {}
    if not isinstance(gelen, dict):
        gelen = {}
    for kod, ad in MUZIK_ISTASYON_SIRASI:
        ham = gelen.get(kod) or {}
        if isinstance(ham, str):
            ham = {"id": ham, "tur": "video"}
        if not isinstance(ham, dict):
            continue
        kimlik = str(ham.get("id") or "").strip()
        tur = ham.get("tur") if ham.get("tur") in ("video", "playlist") else "video"
        if _YT_KIMLIK.match(kimlik):
            kayit[kod] = {"id": kimlik, "tur": tur, "ad": ad}
        else:
            kayit[kod]["ad"] = ad
    return kayit


def muzik_istasyonlarini_yaz(istasyonlar):
    yol = _muzik_istasyon_dosyasi()
    with _MUZIK_ISTASYON_KILIT:
        with open(yol, "w", encoding="utf-8") as f:
            json.dump(istasyonlar, f, ensure_ascii=False, indent=2)
    return istasyonlar


def _muzik_istasyon_yayinla(istasyonlar, eski_video_id=None):
    socketio.emit("canli_muzik_istasyonlari", {"istasyonlar": istasyonlar})
    if eski_video_id:
        socketio.emit("canli_muzik_degisti", {
            "video_id": eski_video_id,
            "tur": "video",
            "kategori": "nostalji",
        })


@app.route("/api/muzik-istasyonlari", methods=["GET"])
def muzik_istasyonlari():
    return jsonify({"success": True, "istasyonlar": muzik_istasyonlarini_oku()})


@app.route("/api/admin/muzik-link-guncelle", methods=["POST"])
@admin_required
def admin_muzik_link_guncelle():
    veri = request.json or {}
    mevcut = muzik_istasyonlarini_oku()

    if isinstance(veri.get("istasyonlar"), dict):
        for kod, _ad in MUZIK_ISTASYON_SIRASI:
            ham = veri["istasyonlar"].get(kod, "")
            if isinstance(ham, dict):
                ham = ham.get("id") or ham.get("link") or ""
            kimlik, tur = _youtube_kimlik_ayikla(str(ham or ""))
            if not _YT_KIMLIK.match(kimlik):
                return jsonify({
                    "success": False,
                    "mesaj": f"{mevcut[kod]['ad']} için geçerli bir YouTube video veya liste kimliği girin.",
                }), 400
            mevcut[kod]["id"] = kimlik
            mevcut[kod]["tur"] = tur
        muzik_istasyonlarini_yaz(mevcut)
        _muzik_istasyon_yayinla(mevcut)
        return jsonify({"success": True, "istasyonlar": mevcut})

    video_id, tur = _youtube_kimlik_ayikla(veri.get("video_id", MUZIK_VARSAYILAN_VIDEO))
    if not _YT_KIMLIK.match(video_id):
        return jsonify({"success": False, "mesaj": "Geçersiz video ID!"}), 400

    kategori = veri.get("kategori") or "nostalji"
    if kategori not in mevcut:
        kategori = "nostalji"
    mevcut[kategori]["id"] = video_id
    mevcut[kategori]["tur"] = tur
    muzik_istasyonlarini_yaz(mevcut)
    _muzik_istasyon_yayinla(mevcut, eski_video_id=video_id if kategori == "nostalji" else None)
    return jsonify({"success": True, "video_id": video_id, "istasyonlar": mevcut})


YENI_URUN_HAVUZ = 100
_YENI_URUN_HARIC_KILIT = threading.Lock()
_YENI_VIDEO_UZANTILARI = (".mp4", ".webm", ".ogg", ".mov", ".m4v", ".m3u8")


def _yeni_urun_haric_dosyasi():
    os.makedirs(os.path.join(basedir, "instance"), exist_ok=True)
    return os.path.join(basedir, "instance", "yeni_urun_haric.json")


def yeni_urun_haric_oku():
    try:
        with open(_yeni_urun_haric_dosyasi(), "r", encoding="utf-8") as f:
            gelen = json.load(f)
    except (OSError, ValueError):
        return set()
    if not isinstance(gelen, list):
        return set()
    kimlikler = set()
    for deger in gelen:
        try:
            kimlikler.add(int(deger))
        except (TypeError, ValueError):
            continue
    return kimlikler


def yeni_urun_haric_yaz(kimlikler):
    yol = _yeni_urun_haric_dosyasi()
    with _YENI_URUN_HARIC_KILIT:
        with open(yol, "w", encoding="utf-8") as f:
            json.dump(sorted(kimlikler), f)
    return kimlikler


def _yeni_video_mu(yol):
    adres = str(yol or "").split("?", 1)[0].lower()
    return adres.endswith(_YENI_VIDEO_UZANTILARI)


def _yeni_medya_listesi(ham):
    try:
        if ham is None:
            return []
        if isinstance(ham, str):
            temiz = ham.strip()
            if not temiz:
                return []
            if temiz.startswith("["):
                ham = json.loads(temiz)
            else:
                return [temiz]
        if isinstance(ham, (list, tuple)):
            return [str(oge).strip() for oge in ham if str(oge).strip()]
    except Exception:
        return []
    return []


def _yeni_urun_temel_sorgu():
    silinmedi_kosullari = [
        Urun.silindi_mi.is_(False),
        Urun.silindi_mi.is_(None),
    ]
    if IS_SQLITE:
        silinmedi_kosullari.append(Urun.silindi_mi == 0)
    silinmedi = or_(*silinmedi_kosullari)
    satilmadi = or_(Urun.durum.is_(None), Urun.durum != "Satıldı")
    try:
        kolonlar = {kolon.name for kolon in Urun.__table__.columns}
    except Exception:
        kolonlar = set()
    if "satildi_mi" in kolonlar and hasattr(Urun, "satildi_mi"):
        satilmadi = or_(
            Urun.satildi_mi.is_(False),
            Urun.satildi_mi.is_(None),
            Urun.satildi_mi == 0,
        )
    return Urun.query.filter(silinmedi, satilmadi)


def _yeni_urun_paketle(urun):
    fotolar = _yeni_medya_listesi(getattr(urun, "fotograflar", None))
    video = str(getattr(urun, "video", None) or "").strip()
    if not video:
        for adres in fotolar:
            if _yeni_video_mu(adres):
                video = adres
                break
    gorsel = ""
    for adres in fotolar:
        if adres and not _yeni_video_mu(adres):
            gorsel = adres
            break
    if not gorsel and fotolar and not _yeni_video_mu(fotolar[0]) and not video:
        gorsel = fotolar[0]
    dukkan = getattr(urun, "dukkan_kodu", None) or "gumus"
    try:
        acilis = float(getattr(urun, "acilis_fiyati", None) or 0)
    except (TypeError, ValueError):
        acilis = 0.0
    baslik = getattr(urun, "urun_adi", None) or ""
    lot = getattr(urun, "lot_no", None)
    return {
        "id": urun.id,
        "baslik": baslik,
        "urun_adi": baslik,
        "ad": baslik,
        "gorsel": gorsel,
        "video_yolu": video,
        "video": video,
        "fotograflar": fotolar,
        "lot_no": lot,
        "lot": lot,
        "baslangic_fiyati": acilis,
        "fiyat": acilis,
        "dukkan_id": dukkan,
        "dukkan": dukkan,
        "dukkan_adi": DUKKANLAR.get(dukkan, {}).get("ad", dukkan),
        "yeni": True,
    }


def yeni_urunleri_getir():
    haric = yeni_urun_haric_oku()
    try:
        son_eklenenler = (
            _yeni_urun_temel_sorgu()
            .order_by(Urun.id.desc())
            .limit(YENI_URUN_HAVUZ)
            .all()
        )
    except Exception:
        db.session.rollback()
        son_eklenenler = (
            Urun.query.order_by(Urun.id.desc())
            .limit(YENI_URUN_HAVUZ)
            .all()
        )
    havuz = []
    for urun in son_eklenenler:
        if len(havuz) >= YENI_URUN_HAVUZ:
            break
        try:
            if urun is None or urun.id in haric:
                continue
            if getattr(urun, "silindi_mi", 0) in (True, 1):
                continue
            if (getattr(urun, "durum", None) or "") == "Satıldı":
                continue
            if "satildi_mi" in {kolon.name for kolon in Urun.__table__.columns}:
                if getattr(urun, "satildi_mi", False) in (True, 1):
                    continue
            havuz.append(_yeni_urun_paketle(urun))
        except Exception:
            continue
    return havuz


@app.route("/api/yeni-urunler", methods=["GET"])
def yeni_urunler():
    try:
        cevap = jsonify({"success": True, "urunler": yeni_urunleri_getir()})
    except Exception:
        db.session.rollback()
        cevap = jsonify({"success": True, "urunler": []})
    cevap.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    cevap.headers["Pragma"] = "no-cache"
    return cevap


@app.route("/api/admin/yeni-urun-cikar", methods=["POST"])
@admin_required
def yeni_urun_cikar():
    veri = request.json or {}
    try:
        urun_id = int(veri.get("urun_id"))
    except (TypeError, ValueError):
        return jsonify({"success": False, "mesaj": "Geçersiz ürün."}), 400
    urun = Urun.query.get(urun_id)
    if not urun or urun.silindi_mi:
        return jsonify({"success": False, "mesaj": "Ürün bulunamadı."}), 404
    haric = yeni_urun_haric_oku()
    haric.add(urun_id)
    yeni_urun_haric_yaz(haric)
    socketio.emit("yeni_urunler_degisti", {"urun_id": urun_id})
    try:
        liste = yeni_urunleri_getir()
    except Exception:
        db.session.rollback()
        liste = []
    return jsonify({"success": True, "urunler": liste})


_STUDYO_GORSEL = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
_STUDYO_VIDEO = {".mp4", ".mov", ".webm", ".m4v", ".mkv", ".avi"}


def _studyo_uzanti(ad):
    return os.path.splitext(str(ad or "").lower())[1]


def _studyo_mime(ad):
    uzanti = _studyo_uzanti(ad)
    return {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
        ".gif": "image/gif",
    }.get(uzanti, "image/jpeg")


def _studyo_json_ayikla(ham):
    metin = (ham or "").strip()
    if metin.startswith("```"):
        metin = re.sub(r"^```(?:json)?", "", metin, flags=re.I).strip()
        metin = re.sub(r"```$", "", metin).strip()
    try:
        veri = json.loads(metin)
    except (TypeError, ValueError):
        eslesen = re.search(r"\{.*\}", metin, re.S)
        if not eslesen:
            return {}
        try:
            veri = json.loads(eslesen.group(0))
        except (TypeError, ValueError):
            return {}
    return veri if isinstance(veri, dict) else {}


def _studyo_alanlari(veri):
    def yazi(anahtar):
        return str((veri or {}).get(anahtar) or "").strip()

    try:
        fiyat = float(veri.get("baslangic_fiyati") or 0)
    except (TypeError, ValueError):
        fiyat = 0.0
    if fiyat < 0:
        fiyat = 0.0
    try:
        hemen = float(veri.get("hemen_al_fiyati") or 0)
    except (TypeError, ValueError):
        hemen = 0.0
    if hemen < 0:
        hemen = 0.0
    return {
        "baslik": yazi("baslik")[:200],
        "malzeme": yazi("malzeme")[:100],
        "boyut": yazi("boyut")[:120],
        "secere": yazi("secere")[:300],
        "kondisyon": yazi("kondisyon")[:2000],
        "baslangic_fiyati": round(fiyat, 2),
        "hemen_al_fiyati": round(hemen, 2),
    }


def _studyo_gorsel_analiz(mime, ham_bayt):
    anahtar = (getattr(Config, "OPENAI_API_KEY", "") or os.environ.get("OPENAI_API_KEY", "")).strip()
    if not anahtar:
        return {}, "OpenAI anahtarı tanımlı değil."
    b64 = base64.b64encode(ham_bayt).decode("ascii")
    mesajlar = [
        {
            "role": "system",
            "content": (
                "Sen HAMİDOCANLI'ın kıdemli antikacısı ve eksperisin. "
                "Görseli mezat vitrini için incele. Emin olmadığın dönemi kesin tarih gibi yazma. "
                "Yalnızca JSON döndür. Anahtarlar: baslik, malzeme, boyut, secere, kondisyon, baslangic_fiyati, hemen_al_fiyati. "
                "baslik cezbedici ve kısa olsun. malzeme ürün cinsi ve malzemesidir. "
                "boyut görselden tahminse yaklaşık olduğunu belirt. secere menşei ve dönemdir. "
                "kondisyon satışa uygun Türkçe açıklamadır. baslangic_fiyati açılış peyidir. "
                "hemen_al_fiyati açılışın üstünde tahmini vitrin bedelidir. İkisi de TL cinsinden sayı olsun."
            ),
        },
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "Bu ürün görselinden mezat kartını çıkar."},
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
            ],
        },
    ]

    def _tamamla(response_format):
        govde = {
            "model": "gpt-4o-mini",
            "temperature": 0.4,
            "max_tokens": 700,
            "messages": mesajlar,
        }
        if response_format:
            govde["response_format"] = response_format
        yanit = requests.post(
            "https://api.openai.com/v1/chat/completions",
            headers={
                "Authorization": "Bearer " + anahtar,
                "Accept": "application/json",
            },
            json=govde,
            timeout=30,
        )
        if yanit.status_code != 200:
            ozet = (yanit.text or "").replace("\n", " ")[:500]
            raise RuntimeError("HTTP " + str(yanit.status_code) + ": " + ozet)
        cozulen = yanit.json()
        secim = (cozulen.get("choices") or [{}])[0]
        icerik = (secim.get("message") or {}).get("content") or ""
        return icerik

    try:
        try:
            ham = _tamamla({"type": "json_object"})
        except Exception:
            ham = _tamamla(None)
    except Exception as e:
        return {}, "Görsel analizi tamamlanamadı: " + str(e)
    return _studyo_alanlari(_studyo_json_ayikla(ham)), ""


@app.route("/api/studyo/analiz", methods=["POST"])
@admin_required
def studyo_analiz():
    try:
        dosya = request.files.get("gorsel")
        if dosya is None or not getattr(dosya, "filename", ""):
            for aday in request.files.getlist("dosyalar"):
                if _studyo_uzanti(aday.filename) in _STUDYO_GORSEL:
                    dosya = aday
                    break
        if dosya is None or _studyo_uzanti(getattr(dosya, "filename", "")) not in _STUDYO_GORSEL:
            return jsonify({
                "success": False,
                "mesaj": "Şecere için bir ürün fotoğrafı seçin. Video ayrıca kaydedilir.",
            }), 400
        ham = dosya.read()
        if not ham:
            return jsonify({"success": False, "mesaj": "Dosya boş."}), 400
        if len(ham) > 8 * 1024 * 1024:
            return jsonify({"success": False, "mesaj": "Fotoğraf 8 MB sınırını aşıyor."}), 400
        analiz, hata = _studyo_gorsel_analiz(_studyo_mime(dosya.filename), ham)
        if hata:
            return jsonify({"success": False, "mesaj": hata})
        return jsonify({"success": True, "analiz": analiz})
    except Exception as e:
        return jsonify({"success": False, "mesaj": str(e)})


@app.route("/api/studyo/transfer", methods=["POST"])
@admin_required
def studyo_transfer():
    def _izleyici_url(adres, video_mu):
        adres = str(adres or "").strip()
        damga = "/upload/"
        yer = adres.find(damga)
        if "res.cloudinary.com" not in adres or yer < 0:
            return adres
        kuyruk = adres[yer + len(damga):]
        if not kuyruk:
            return adres
        ilk = kuyruk.split("/", 1)[0]
        surum = len(ilk) > 1 and ilk[0] == "v" and ilk[1:].isdigit()
        onekler = ("f_", "q_", "w_", "c_", "h_", "e_", "g_", "b_", "a_", "dpr_", "fl_", "ar_")
        if ("," in ilk) or (not surum and ilk.startswith(onekler)):
            return adres
        ek = (
            "f_auto,q_auto:good,w_1080,c_limit/"
            if video_mu
            else "f_auto,q_auto,w_1200,c_limit/"
        )
        return adres[: yer + len(damga)] + ek + kuyruk

    try:
        dukkan = dukkan_dogrula(request.form.get("dukkan", "gumus"))
        baslik = (request.form.get("baslik") or "İsimsiz Ürün").strip()[:200]
        malzeme = (request.form.get("malzeme") or "Genel").strip()[:100] or "Genel"
        boyut = (request.form.get("boyut") or "").strip()
        secere = (request.form.get("secere") or "").strip()
        kondisyon = (request.form.get("kondisyon") or "").strip()
        try:
            fiyat = float(request.form.get("baslangic_fiyati") or 0)
        except (TypeError, ValueError):
            fiyat = 0.0
        if fiyat < 0:
            fiyat = 0.0
        try:
            hemen_al = float(request.form.get("hemen_al_fiyati") or 0)
        except (TypeError, ValueError):
            hemen_al = 0.0
        if hemen_al < 0:
            hemen_al = 0.0

        fotograflar = []
        video_url = ""
        gelen_adresler = []
        for ham in request.form.getlist("medya_urlleri"):
            metin = str(ham or "").strip()
            if not metin:
                continue
            if metin.startswith("["):
                try:
                    cozulen = json.loads(metin)
                except (TypeError, ValueError):
                    cozulen = None
                if isinstance(cozulen, list):
                    for oge in cozulen:
                        adres = str(oge or "").strip()
                        if adres:
                            gelen_adresler.append(adres)
                    continue
            gelen_adresler.append(metin)

        if gelen_adresler:
            for url in gelen_adresler:
                if not url.startswith("https://res.cloudinary.com/"):
                    continue
                yol = url.split("?", 1)[0].lower()
                video_mu = ("/video/upload/" in yol) or (_studyo_uzanti(yol) in _STUDYO_VIDEO)
                url = _izleyici_url(url, video_mu)
                if video_mu and not video_url:
                    video_url = url
                fotograflar.append(url)
        else:
            for dosya in request.files.getlist("dosyalar"):
                url, temiz_ad = medyayi_kaydet(dosya)
                if not url or not temiz_ad:
                    continue
                uzanti = _studyo_uzanti(temiz_ad)
                video_mu = uzanti in _STUDYO_VIDEO
                url = _izleyici_url(url, video_mu)
                if video_mu and not video_url:
                    video_url = url
                fotograflar.append(url)
        if not fotograflar:
            return jsonify({"success": False, "mesaj": "En az bir fotoğraf veya video gerekli."}), 400

        en_yuksek_lot = (
            db.session.query(func.max(Urun.lot_no))
            .filter(Urun.dukkan_kodu == dukkan, Urun.silindi_mi.is_(False))
            .scalar()
        )
        lot_no = (en_yuksek_lot + 1) if en_yuksek_lot else 1
        tanitim = []
        if malzeme:
            tanitim.append("Malzeme: " + malzeme)
        if boyut:
            tanitim.append("Ebat: " + boyut)
        if secere:
            tanitim.append("Şecere: " + secere)
        if kondisyon:
            tanitim.append(kondisyon)

        ham_tedarikci = request.form.get("tedarikci_id", None)
        if ham_tedarikci is None:
            govde = request.get_json(silent=True) or {}
            if isinstance(govde, dict):
                ham_tedarikci = govde.get("tedarikci_id")
        secili_tedarikci_id = None
        if ham_tedarikci is not None:
            metin = str(ham_tedarikci).strip()
            if metin and metin.lower() not in ("null", "none"):
                try:
                    sayi = int(metin)
                except (TypeError, ValueError):
                    sayi = 0
                if sayi > 0:
                    secili_tedarikci_id = sayi

        yeni_urun = Urun(
            dukkan_kodu=dukkan,
            lot_no=lot_no,
            urun_adi=baslik,
            kategori=kategori_ad_temizle(malzeme),
            acilis_fiyati=fiyat,
            guncel_fiyat=fiyat,
            hemen_al_fiyati=hemen_al,
            tanitim_yazisi="\n".join(tanitim),
            fotograflar=fotograflar,
            video=video_url,
            ses_dosyasi="",
            durum="Aktif",
            silindi_mi=False,
            tedarikci_id=secili_tedarikci_id,
        )
        if hasattr(yeni_urun, "eklenme_tarihi") and getattr(yeni_urun, "eklenme_tarihi", None) is None:
            yeni_urun.eklenme_tarihi = datetime.now()
        db.session.add(yeni_urun)
        db.session.commit()
        return jsonify({
            "success": True,
            "lot_no": lot_no,
            "dukkan": dukkan,
            "id": yeni_urun.id,
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": str(e)}), 500


@app.route("/excel-indir", methods=["GET"])
@admin_required
def excel_indir():
    try:
        kayitli = _rapor_yolu()
        if os.path.isfile(kayitli):
            return send_file(
                kayitli,
                as_attachment=True,
                download_name="mezat_raporu.xlsx",
                mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        satilanlar = Urun.query.filter(Urun.durum == "Satıldı", Urun.silindi_mi.is_(False)).all()
        musteriler = Kullanici.query.filter(Kullanici.silindi_mi.is_(False)).all()

        output = io.BytesIO()
        with pd.ExcelWriter(output, engine="openpyxl") as writer:
            if satilanlar:
                df_sat = [
                    {
                        "Dükkan": s.dukkan_kodu,
                        "Lot No": s.lot_no,
                        "Ürün Adı": s.urun_adi,
                        "Satış Fiyatı (TL)": s.guncel_fiyat,
                        "Alan Müşteri": s.kazanan_adi,
                    }
                    for s in satilanlar
                ]
                pd.DataFrame(df_sat).to_excel(
                    writer, sheet_name="Satilan_Urunler", index=False
                )
            if musteriler:
                df_mus = [
                    {
                        "Ad Soyad": getattr(m, "ad_soyad", "-"),
                        "Telefon": getattr(m, "telefon", "-"),
                        "E-posta": getattr(m, "email", "-"),
                        "Adres": getattr(m, "adres", "-"),
                        "Durum": getattr(m, "durum", "-"),
                    }
                    for m in musteriler
                ]
                pd.DataFrame(df_mus).to_excel(
                    writer, sheet_name="Musteriler", index=False
                )

        output.seek(0)
        dosya_adi = f"mezat_raporu_{suan_utc().strftime('%Y%m%d_%H%M%S')}.xlsx"
        return send_file(
            output,
            as_attachment=True,
            download_name=dosya_adi,
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    except Exception as e:
        return str(e), 500


def _rapor_yolu():
    os.makedirs(app.instance_path, exist_ok=True)
    return os.path.join(app.instance_path, "mezat_raporu.xlsx")


def _bos_rapor_yaz(yol):
    pd.DataFrame(
        columns=["Dükkan", "Lot No", "Ürün Adı", "Satış Fiyatı (TL)", "Alan Müşteri"]
    ).to_excel(yol, index=False)


_xml_besleme = {"link": "", "kuyruk": []}

_XML_ONIZLEME = 100
_XML_LAB_BAYT = 40 * 1024 * 1024
_XML_URUN_ETIKETLERI = {"item", "urun", "product", "entry", "offer"}
_XML_AD_ETIKETLERI = {
    "title", "name", "ad", "baslik", "urunadi", "urun_adi",
    "productname", "product_name",
}
_XML_ACIKLAMA_ETIKETLERI = {
    "description", "aciklama", "tanitim", "tanitim_yazisi",
    "detail", "summary", "long_description",
}
_XML_KATEGORI_ETIKETLERI = {
    "category", "kategori", "product_type", "google_product_category",
    "kategoriler",
}
_XML_FIYAT_ONCELIK = (
    "fiyat", "fiyat1", "fiyat2", "satisfiyati", "bayifiyati", "psf",
    "listefiyati", "price", "saleprice", "regularprice", "tutar",
    "birimfiyat", "kdvdahilfiyat", "kdvharicfiyat", "genelfiyat",
    "urunfiyati", "fiyattl", "pricewithvat",
)
_XML_STOK_ONCELIK = (
    "stok", "stock", "stokadedi", "stokadet", "quantity", "qty", "miktar", "adet",
)
_XML_GORSEL_ETIKETLERI = {
    "image", "image_link", "gorsel", "picture", "img", "foto", "fotograf",
    "image_url", "resim", "additional_image_link", "resim_url",
}
_XML_AD_BASLIKLARI = {
    "ad", "urun", "urun adi", "urunadi", "name", "title", "baslik",
    "product", "product name", "productname",
}
_XML_ACIKLAMA_BASLIKLARI = {
    "aciklama", "description", "tanitim", "tanitim yazisi", "detay", "detail",
}
_XML_KATEGORI_BASLIKLARI = {
    "kategori", "category", "product type", "producttype",
}
_XML_FIYAT_BASLIKLARI = _XML_FIYAT_ONCELIK
_XML_GORSEL_BASLIKLARI = {
    "gorsel", "resim", "image", "image link", "foto", "fotograf",
    "picture", "resim url", "image url",
}
_XML_MODELARABA_IFADELER = (
    "klasik araba", "model araba", "diecast", "maket araba", "koleksiyon araba",
    "metal araba", "vosvos", "1:18", "1:24", "1:32", "1:43", "1:64",
    "hot wheels", "matchbox",
)
_XML_VARSAYILAN_KURALLAR = (
    ("modelaraba", _XML_MODELARABA_IFADELER),
    ("plak", ("plak", "pikap", "kaset", "cd")),
    ("retro", (
        "retro", "nostalji", "hediyelik", "biblo", "küre", "kar küresi",
        "müzik kutusu", "nostaljik", "çerçeve", "kupa", "termos", "anahtarlık",
    )),
    ("evyasam", (
        "mobilya", "avize", "lamba", "mutfak", "salon", "dekor", "dekorasyon",
        "aydınlatma", "abajur", "masa", "sandalye", "organizer", "düzenleyici",
        "banyo", "havlu",
    )),
    ("tekstil", ("tekstil", "nevresim", "halı", "kilim", "giyim")),
    ("gumus", ("gumus", "925", "telkari")),
    ("bakir", ("bakir", "pirinc", "sahan", "ibrik", "maden", "bronz")),
    ("porselen", ("porselen", "seramik", "cini", "fincan", "tabak", "vazo")),
    ("elektronik", (
        "elektrik", "elektronik", "radyo", "pikap", "plak", "kamera", "saat",
        "şarj", "kablo", "kulaklık", "hoparlör", "bluetooth", "powerbank",
        "akıllı saat", "led", "adaptör", "usb",
    )),
    ("hirdavat", (
        "hirdavat", "nalbur", "alet", "matkap", "anahtar", "tornavida", "pense",
        "anahtar takımı", "ölçü", "metre", "tamir", "el aletleri", "yapıştırıcı", "bant",
    )),
    ("kozmetik", ("kozmetik", "parfum", "bakim", "krem")),
    ("bijuteri", ("bijuteri", "kolye", "kupe", "bileklik", "yuzuk")),
    ("antika", ("antika", "osmanli", "koleksiyon", "eski")),
    ("tasarim", ("tasarim", "dekoratif", "retro", "vintage", "lamba", "aydinlatma")),
    ("toptan", ("toptan", "koli", "seri")),
    ("karma", (
        "oyuncak", "peluş", "bebek", "lego", "puzzle", "yapboz",
        "figür", "kutu oyunu", "çocuk", "eğitici",
    )),
)
_XML_OTOMATIK_HARIC = frozenset({"diger"})
_XML_MODELARABA_YALIN = frozenset({"model", "modeller", "modelleri", "araba"})
_XML_MODELARABA_ENGEL = (
    "kerata", "çekecek", "elbise", "kıyafet", "tişört", "gömlek", "pantolon",
    "bebek arabası", "pazar arabası", "alışveriş arabası",
)


def _xml_kural_yolu():
    os.makedirs(os.path.join(basedir, "instance"), exist_ok=True)
    return os.path.join(basedir, "instance", "xml_laboratuvar_kurallar.json")


def _xml_metin_sade(metin):
    s = html.unescape(str(metin or "")).casefold()
    s = s.replace("i\u0307", "i")
    s = s.translate(str.maketrans({
        "ı": "i", "ş": "s", "ğ": "g", "ü": "u", "ö": "o", "ç": "c",
        "â": "a", "î": "i", "û": "u",
    }))
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split())


def _xml_etiket_temizle(metin):
    duz = re.sub(r"<[^>]+>", " ", html.unescape(str(metin or "")))
    return " ".join(duz.split())


def _xml_kural_listesi():
    yol = _xml_kural_yolu()
    if not os.path.isfile(yol):
        return []
    try:
        with open(yol, "r", encoding="utf-8") as dosya:
            ham = json.load(dosya)
    except (OSError, ValueError, TypeError):
        return []
    if not isinstance(ham, list):
        return []
    temiz = []
    gorulen = set()
    for kayit in ham:
        if not isinstance(kayit, dict):
            continue
        kelime = _xml_metin_sade(kayit.get("kelime"))
        dukkan = str(kayit.get("dukkan") or "").strip().lower()
        if (
            not kelime
            or dukkan not in DUKKANLAR
            or dukkan in _XML_OTOMATIK_HARIC
            or (
                dukkan == "modelaraba"
                and not _xml_modelaraba_adayi_kabul("modelaraba", kelime, False)
            )
            or kelime in gorulen
        ):
            continue
        gorulen.add(kelime)
        temiz.append({"kelime": kelime, "dukkan": dukkan})
    return temiz


def _xml_kural_yaz(kurallar):
    yol = _xml_kural_yolu()
    with open(yol, "w", encoding="utf-8") as dosya:
        json.dump(kurallar, dosya, ensure_ascii=False, indent=2)


def _xml_kelime_var(metin, kelime):
    hedef = _xml_metin_sade(kelime)
    if not hedef or not metin:
        return False
    return f" {hedef} " in f" {metin} "


_XML_MODELARABA_IZIN = frozenset(
    _xml_metin_sade(kelime) for kelime in _XML_MODELARABA_IFADELER
)


def _xml_kategori_karma_mi(kategori):
    metin = _xml_metin_sade(kategori)
    if not metin:
        return False
    if "oyuncak" in metin:
        return True
    return "ahsap egitici" in metin


def _xml_modelaraba_baslik_engelli(ad):
    baslik = _xml_metin_sade(ad)
    if not baslik:
        return False
    for kelime in _XML_MODELARABA_ENGEL:
        if _xml_kelime_var(baslik, kelime):
            return True
    return False


def _xml_modelaraba_adayi_kabul(dukkan, kelime, baslik_engelli):
    if dukkan != "modelaraba":
        return True
    if baslik_engelli:
        return False
    sade = _xml_metin_sade(kelime)
    if not sade or sade in _XML_MODELARABA_YALIN:
        return False
    return sade in _XML_MODELARABA_IZIN


def _xml_dagitim_dukkani(kod):
    kod = str(kod or "").strip().lower()
    if kod in DUKKANLAR and kod not in _XML_OTOMATIK_HARIC:
        return kod
    return "karma"


def _xml_varsayilan_kural_listesi():
    liste = []
    for dukkan, kelimeler in _XML_VARSAYILAN_KURALLAR:
        if dukkan in _XML_OTOMATIK_HARIC:
            continue
        for kelime in kelimeler:
            liste.append({"kelime": kelime, "dukkan": dukkan, "yerlesik": True})
    return liste


def _xml_dukkan_siniflandir(ad, aciklama="", kategori="", kurallar=None):
    if _xml_kategori_karma_mi(kategori):
        return "karma"
    metin = _xml_metin_sade(" ".join([
        str(ad or ""), str(aciklama or ""), str(kategori or ""),
    ]))
    baslik_engelli = _xml_modelaraba_baslik_engelli(ad)
    if kurallar is None:
        kurallar = _xml_kural_listesi()
    for kural in kurallar:
        hedef = str(kural.get("dukkan") or "").strip().lower()
        if hedef in _XML_OTOMATIK_HARIC:
            continue
        if not _xml_modelaraba_adayi_kabul(hedef, kural.get("kelime"), baslik_engelli):
            continue
        if _xml_kelime_var(metin, kural.get("kelime")):
            return _xml_dagitim_dukkani(hedef)
    for dukkan, kelimeler in _XML_VARSAYILAN_KURALLAR:
        if dukkan in _XML_OTOMATIK_HARIC:
            continue
        for kelime in kelimeler:
            if not _xml_modelaraba_adayi_kabul(dukkan, kelime, baslik_engelli):
                continue
            if _xml_kelime_var(metin, kelime):
                return _xml_dagitim_dukkani(dukkan)
    return "karma"


def _xml_fiyat_oku(ham):
    if ham is None:
        return None
    try:
        if ham != ham:
            return None
    except Exception:
        pass
    if isinstance(ham, bool):
        return None
    if isinstance(ham, (int, float)):
        sayi = float(ham)
        return sayi if sayi > 0 else None
    metin = re.sub(r"[^\d,.\-]", "", str(ham).strip())
    if not metin or metin in {"-", ".", ",", "-."}:
        return None
    if "," in metin and "." in metin:
        if metin.rfind(",") > metin.rfind("."):
            metin = metin.replace(".", "").replace(",", ".")
        else:
            metin = metin.replace(",", "")
    elif "," in metin:
        parcalar = metin.split(",")
        if len(parcalar[-1]) == 3 and len(parcalar) > 1 and all(p.isdigit() for p in parcalar):
            metin = "".join(parcalar)
        else:
            metin = metin.replace(".", "").replace(",", ".")
    elif "." in metin:
        parcalar = metin.split(".")
        if len(parcalar[-1]) == 3 and len(parcalar) > 1 and all(p.isdigit() for p in parcalar):
            metin = "".join(parcalar)
    try:
        sayi = float(metin)
    except (TypeError, ValueError):
        return None
    return sayi if sayi > 0 else None


def _xml_gorsel_listesi(ham):
    if ham is None:
        return []
    if isinstance(ham, (list, tuple)):
        parcalar = list(ham)
    else:
        parcalar = re.split(r"[\s,;|]+", str(ham))
    adresler = []
    for parca in parcalar:
        adres = str(parca or "").strip()
        if adres.lower().startswith(("http://", "https://")) and adres not in adresler:
            adresler.append(adres[:1000])
        if len(adresler) >= 8:
            break
    return adresler


def _xml_kayit_paketle(ad, aciklama, kategori, fiyat, gorseller, kurallar=None, stok_sifir=False, stok=None):
    ad = _xml_etiket_temizle(ad)[:200]
    if not ad:
        return None
    aciklama = _xml_etiket_temizle(aciklama)[:4000]
    kategori = _xml_etiket_temizle(kategori)[:100]
    try:
        fiyat = _xml_fiyat_oku(fiyat)
    except Exception:
        fiyat = None
    try:
        gorseller = _xml_gorsel_listesi(gorseller)
    except Exception:
        gorseller = []
    stok_adet = None
    if stok is not None:
        try:
            sayi = stok if isinstance(stok, (int, float)) and not isinstance(stok, bool) else _xml_stok_sayisi(stok)
            if sayi is not None:
                stok_adet = max(0, int(float(sayi)))
        except (TypeError, ValueError):
            stok_adet = None
    if stok_adet == 0:
        stok_sifir = True
    nedenler = []
    if stok_sifir:
        nedenler.append("stok 0")
    elif fiyat is None:
        nedenler.append("fiyat yok")
    return {
        "ad": ad,
        "aciklama": aciklama,
        "kategori": kategori or "Genel",
        "fiyat": fiyat,
        "stok": stok_adet,
        "gorseller": gorseller,
        "dukkan": _xml_dukkan_siniflandir(ad, aciklama, kategori, kurallar),
        "kayda_uygun": not nedenler,
        "neden": ", ".join(nedenler),
    }


def _xml_yerel_ad(etiket):
    return str(etiket or "").rsplit("}", 1)[-1].strip().lower()


def _xml_etiket_anahtari(etiket):
    s = _xml_yerel_ad(etiket).casefold().replace("i\u0307", "i")
    s = s.translate(str.maketrans({
        "ı": "i", "ş": "s", "ğ": "g", "ü": "u", "ö": "o", "ç": "c",
        "â": "a", "î": "i", "û": "u",
    }))
    return re.sub(r"[^a-z0-9]", "", s)


def _xml_stok_sayisi(ham):
    if ham is None:
        return None
    metin = str(ham).strip()
    if not metin:
        return None
    deger = _xml_fiyat_oku(metin)
    if deger is not None:
        return deger
    rakam = re.sub(r"[^\d]", "", re.sub(r"[^\d,.\-]", "", metin))
    if rakam and set(rakam) == {"0"}:
        return 0.0
    return None


def _xml_alan_metinleri(eleman, anahtarlar):
    bulunan = {}
    for cocuk in eleman.iter():
        if cocuk is eleman:
            continue
        anahtar = _xml_etiket_anahtari(cocuk.tag)
        if anahtar not in anahtarlar or anahtar in bulunan:
            continue
        if any(_xml_yerel_ad(alt.tag) in _XML_URUN_ETIKETLERI for alt in list(cocuk)):
            continue
        metin = " ".join(cocuk.itertext()).strip()
        if metin:
            bulunan[anahtar] = metin
    return bulunan


def _xml_fiyat_bul(eleman):
    bulunan = _xml_alan_metinleri(eleman, set(_XML_FIYAT_ONCELIK))
    for anahtar in _XML_FIYAT_ONCELIK:
        if anahtar not in bulunan:
            continue
        fiyat = _xml_fiyat_oku(bulunan[anahtar])
        if fiyat is not None:
            return fiyat
    return None


def _xml_stok_sifir_mi(eleman):
    bulunan = _xml_alan_metinleri(eleman, set(_XML_STOK_ONCELIK))
    for anahtar in _XML_STOK_ONCELIK:
        if anahtar not in bulunan:
            continue
        adet = _xml_stok_sayisi(bulunan[anahtar])
        if adet == 0:
            return True
    return False


def _xml_eleman_metinleri(eleman, etiketler):
    bulunan = []
    for cocuk in eleman.iter():
        if cocuk is eleman:
            continue
        if _xml_yerel_ad(cocuk.tag) not in etiketler:
            continue
        if any(_xml_yerel_ad(alt.tag) in _XML_URUN_ETIKETLERI for alt in list(cocuk)):
            continue
        metin = " ".join(cocuk.itertext()).strip()
        if metin:
            bulunan.append(metin)
    return bulunan


def _xml_bloktan_urun(eleman, kurallar):
    try:
        adlar = _xml_eleman_metinleri(eleman, _XML_AD_ETIKETLERI)
        if not adlar:
            return None
        aciklamalar = _xml_eleman_metinleri(eleman, _XML_ACIKLAMA_ETIKETLERI)
        kategoriler = _xml_eleman_metinleri(eleman, _XML_KATEGORI_ETIKETLERI)
        gorseller = []
        for metin in _xml_eleman_metinleri(eleman, _XML_GORSEL_ETIKETLERI):
            gorseller.extend(_xml_gorsel_listesi(metin))
        return _xml_kayit_paketle(
            adlar[0],
            " ".join(aciklamalar),
            " ".join(kategoriler),
            _xml_fiyat_bul(eleman),
            gorseller,
            kurallar,
            stok_sifir=_xml_stok_sifir_mi(eleman),
            stok=_xml_eleman_stok_adedi(eleman),
        )
    except Exception:
        return None


def _xml_metinden_urunler(metin, kurallar):
    import xml.etree.ElementTree as ET

    metin = _xml_metin_onar(metin)
    urunler = []
    try:
        kok = ET.fromstring(metin)
    except Exception:
        kok = None
    if kok is not None:
        for eleman in kok.iter():
            if _xml_yerel_ad(eleman.tag) not in _XML_URUN_ETIKETLERI:
                continue
            if any(_xml_yerel_ad(cocuk.tag) in _XML_URUN_ETIKETLERI for cocuk in list(eleman)):
                continue
            paket = _xml_bloktan_urun(eleman, kurallar)
            if paket:
                urunler.append(paket)
        if urunler:
            return urunler
    parcalar = re.findall(
        r"<(?:item|urun|product|entry|offer)\b[\s\S]*?</(?:item|urun|product|entry|offer)>",
        metin or "",
        flags=re.IGNORECASE,
    )
    for blok in parcalar:
        try:
            parca = ET.fromstring(blok)
        except Exception:
            continue
        paket = _xml_bloktan_urun(parca, kurallar)
        if paket:
            urunler.append(paket)
    return urunler


def _xml_tablo_alani(basliklar, kayit, hedefler):
    for baslik in basliklar:
        if _xml_metin_sade(baslik) in hedefler:
            return kayit.get(baslik)
    return None


def _xml_tablo_oncelikli(basliklar, kayit, oncelik):
    harita = {}
    for baslik in basliklar:
        anahtar = re.sub(r"[^a-z0-9]", "", _xml_metin_sade(baslik))
        if anahtar and anahtar not in harita:
            harita[anahtar] = baslik
    for anahtar in oncelik:
        if anahtar in harita:
            return kayit.get(harita[anahtar])
    return None


def _xml_tablodan_urunler(ham, uzanti, kurallar):
    if uzanti == ".csv":
        son_hata = None
        tablo = None
        for ayirac in (",", ";", "\t"):
            try:
                aday = pd.read_csv(io.BytesIO(ham), sep=ayirac, dtype=str)
            except Exception as hata:
                son_hata = hata
                continue
            tablo = aday
            if len(aday.columns) > 1:
                break
        if tablo is None:
            raise ValueError(f"CSV okunamadı: {son_hata}")
    else:
        tablo = pd.read_excel(io.BytesIO(ham), dtype=str)
    tablo = tablo.where(pd.notnull(tablo), None)
    basliklar = list(tablo.columns)
    urunler = []
    for _, satir in tablo.iterrows():
        kayit = satir.to_dict()
        try:
            stok_ham = _xml_tablo_oncelikli(basliklar, kayit, _XML_STOK_ONCELIK)
            paket = _xml_kayit_paketle(
                _xml_tablo_alani(basliklar, kayit, _XML_AD_BASLIKLARI),
                _xml_tablo_alani(basliklar, kayit, _XML_ACIKLAMA_BASLIKLARI),
                _xml_tablo_alani(basliklar, kayit, _XML_KATEGORI_BASLIKLARI),
                _xml_tablo_oncelikli(basliklar, kayit, _XML_FIYAT_ONCELIK),
                _xml_tablo_alani(basliklar, kayit, _XML_GORSEL_BASLIKLARI),
                kurallar,
                stok_sifir=_xml_stok_sayisi(stok_ham) == 0,
                stok=stok_ham,
            )
        except Exception:
            paket = None
        if paket:
            urunler.append(paket)
    return urunler


def _xml_kaynagi_coz(ham, uzanti):
    kurallar = _xml_kural_listesi()
    if uzanti in {".xlsx", ".xls", ".csv"}:
        return _xml_tablodan_urunler(ham, uzanti, kurallar)
    metin = ham.decode("utf-8-sig", errors="replace") if isinstance(ham, (bytes, bytearray)) else str(ham or "")
    return _xml_metinden_urunler(metin, kurallar)


def _xml_dagilim_metni(urunler):
    sayilar = {kod: 0 for kod in DUKKANLAR}
    for urun in urunler:
        kod = _xml_dagitim_dukkani(urun.get("dukkan"))
        sayilar[kod] = sayilar.get(kod, 0) + 1
    parcalar = [f"{kod}: {adet} ürün" for kod, adet in sayilar.items() if adet]
    return ", ".join(parcalar), {kod: adet for kod, adet in sayilar.items() if adet}


def _xml_onizleme(urunler):
    satirlar = []
    for urun in urunler[:_XML_ONIZLEME]:
        satirlar.append({
            "ad": urun.get("ad") or "",
            "dukkan": _xml_dagitim_dukkani(urun.get("dukkan")),
            "dukkan_ad": (DUKKANLAR.get(_xml_dagitim_dukkani(urun.get("dukkan"))) or {}).get("ad") or "",
            "fiyat": urun.get("fiyat"),
            "gorsel": bool(urun.get("gorseller")),
            "kayda_uygun": bool(urun.get("kayda_uygun")),
            "neden": urun.get("neden") or "",
        })
    return satirlar


def _xml_tarama_yaniti(urunler, kaynak):
    dagilim_metni, dagilim = _xml_dagilim_metni(urunler)
    uygun = sum(1 for urun in urunler if urun.get("kayda_uygun"))
    atlanan = len(urunler) - uygun
    ornek = min(_XML_ONIZLEME, len(urunler))
    mesaj = (
        f"{len(urunler)} ürün tarandı, veritabanına yazılmadı. "
        f"{dagilim_metni or 'dağılım yok'}. "
        f"Kayda uygun: {uygun}, atlanan: {atlanan}. "
        f"Tabloda ilk {ornek} satır örnek; sayaç ve aktarım tüm listeyi kullanır."
    )
    return {
        "success": True,
        "mesaj": mesaj,
        "kaynak": kaynak,
        "toplam": len(urunler),
        "kayda_uygun": uygun,
        "atlanan": atlanan,
        "dagilim": dagilim,
        "onizleme": _xml_onizleme(urunler),
    }


def _xml_metin_onar(metin):
    """Ayrıştırmayı düşüren kontrol karakterlerini ayıklar. Etiketlere dokunmaz."""
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(metin or "").lstrip("\ufeff"))


def _xml_govde_urun_icerir(ham):
    if isinstance(ham, (bytes, bytearray)):
        ornek = bytes(ham[:65536]).decode("utf-8-sig", "replace")
    else:
        ornek = str(ham or "")[:65536]
    kucuk = ornek.lower()
    return any(parca in kucuk for parca in ("<urun", "<product", "<item", "<offer", "<entry"))


def _xml_govde_html_mi(ham):
    """Ürün XML'i olmayan HTML, bakım veya yönlendirme gövdesi."""
    if isinstance(ham, (bytes, bytearray)):
        ornek = bytes(ham[:65536]).decode("utf-8-sig", "replace")
    else:
        ornek = str(ham or "")[:65536]
    kucuk = ornek.lower()
    return "<html" in kucuk or "<!doctype" in kucuk


class _XmlHtmlAtlandi(Exception):
    """Kaynak ürün XML'i yerine HTML döndürdü. Tekrar denenmez."""


class _XmlKotaAsildi(Exception):
    """Tedarikçi istek kotası doldu. Bu kaynak 3 saat dinlenir."""


def _xml_ham_soket_sinifi():
    """Gevent'in sardığı socket değil, stdlib'in _socket.socket alt sınıfı."""
    try:
        from gevent.monkey import get_original, is_module_patched

        if is_module_patched("socket"):
            orig_socket = get_original("socket", "socket")
            orig_coz = get_original("socket", "getaddrinfo")
            if callable(orig_socket) and callable(orig_coz):
                return orig_socket, orig_coz
    except Exception:
        pass
    import socket

    return socket.socket, socket.getaddrinfo


def _xml_ham_baglan(adres, zaman):
    """create_connection kullanmaz. Yamalı sınıf, _ssl._wrap_socket tarafından reddedilir."""
    orig_socket, orig_coz = _xml_ham_soket_sinifi()
    host, port = adres[0], int(adres[1])
    sure = 5 if not zaman else float(zaman)
    son = None
    try:
        kayitlar = orig_coz(host, port, 0, 1)
    except Exception as hata:
        son = hata
        kayitlar = []
    for res in kayitlar:
        af, socktype, proto, _canon, sa = res
        sock = None
        try:
            sock = orig_socket(af, socktype, proto)
            try:
                sock.settimeout(sure)
            except Exception:
                pass
            sock.connect(sa)
            return sock
        except Exception as hata:
            son = hata
            if sock is not None:
                try:
                    sock.close()
                except Exception:
                    pass
    if son:
        raise son
    raise OSError("XML soketi açılamadı.")


def _xml_orijinal_baglan():
    def _bagla(adres, zaman):
        def _ac():
            return _xml_ham_baglan(adres, zaman)

        try:
            import gevent

            yesil = type(gevent.getcurrent()).__name__ == "Greenlet"
        except Exception:
            yesil = False
        if not yesil:
            return _ac()
        try:
            return gevent.get_hub().threadpool.spawn(_ac).get(
                timeout=max(1.0, float(zaman or 5) + 1.0)
            )
        except BaseException as hata:
            if type(hata).__name__ == "Timeout":
                raise TimeoutError("XML soketi zaman aşımı") from hata
            raise

    return _bagla


class _XmlSslSoket:
    """C düzeyinde TLS. ssl.SSLContext.minimum_version okunmaz."""

    def __init__(self, sslobj, ham):
        self._ssl = sslobj
        self._ham = ham

    def recv(self, boyut):
        return self._ssl.read(boyut)

    def sendall(self, veri):
        kalan = veri
        while kalan:
            yazilan = self._ssl.write(kalan)
            if not yazilan:
                raise OSError("XML soketine yazılamadı.")
            kalan = kalan[yazilan:]

    def close(self):
        try:
            self._ssl.shutdown()
        except Exception:
            pass
        try:
            self._ham.close()
        except Exception:
            pass


def _xml_tls_sar(sock, host):
    """stdlib SSLContext.minimum_version okunmaz. Gevent dongusune girmez."""
    import ssl
    import _ssl

    ctx = _ssl._SSLContext(ssl.PROTOCOL_TLS)
    ctx.check_hostname = False
    ctx.verify_mode = _ssl.CERT_NONE
    try:
        sslobj = ctx._wrap_socket(sock, False, host, owner=sock, session=None)
    except TypeError:
        sslobj = ctx._wrap_socket(sock, False, host)
    sslobj.do_handshake()
    return _XmlSslSoket(sslobj, sock)


def _xml_parcacik_coz(ham):
    parcalar = []
    yer = 0
    while yer < len(ham):
        satir = ham.find(b"\r\n", yer)
        if satir < 0:
            break
        try:
            boyut = int(ham[yer:satir].split(b";", 1)[0].strip() or b"0", 16)
        except ValueError:
            break
        if boyut == 0:
            break
        bas = satir + 2
        parcalar.append(ham[bas:bas + boyut])
        yer = bas + boyut + 2
    return b"".join(parcalar)


def _xml_soket_govdesi(sock, sinir):
    veri = b""
    while b"\r\n\r\n" not in veri:
        parca = sock.recv(65536)
        if not parca:
            break
        veri += parca
        if len(veri) > sinir:
            raise ValueError("XML yanıtı 40 MB sınırını aşıyor.")
    if b"\r\n\r\n" not in veri:
        raise ValueError("XML yanıt başlığı okunamadı.")
    baslik_ham, govde = veri.split(b"\r\n\r\n", 1)
    satirlar = baslik_ham.decode("iso-8859-1", "replace").split("\r\n")
    try:
        kod = int(satirlar[0].split(" ", 2)[1])
    except (IndexError, ValueError):
        kod = 0
    basliklar = {}
    for satir in satirlar[1:]:
        if ":" not in satir:
            continue
        ad, deger = satir.split(":", 1)
        basliklar[ad.strip().lower()] = deger.strip()
    uzunluk = basliklar.get("content-length", "")
    if uzunluk.isdigit():
        hedef = int(uzunluk)
        while len(govde) < hedef:
            parca = sock.recv(65536)
            if not parca:
                break
            govde += parca
            if len(baslik_ham) + 4 + len(govde) > sinir:
                raise ValueError("XML yanıtı 40 MB sınırını aşıyor.")
        govde = govde[:hedef]
    else:
        while True:
            parca = sock.recv(65536)
            if not parca:
                break
            govde += parca
            if len(govde) > sinir:
                raise ValueError("XML yanıtı 40 MB sınırını aşıyor.")
    if "chunked" in basliklar.get("transfer-encoding", "").lower():
        govde = _xml_parcacik_coz(govde)
    kodlama = basliklar.get("content-encoding", "").lower()
    if "gzip" in kodlama:
        import gzip

        govde = gzip.decompress(govde)
    elif "deflate" in kodlama:
        import zlib

        try:
            govde = zlib.decompress(govde)
        except zlib.error:
            govde = zlib.decompress(govde, -zlib.MAX_WBITS)
    if len(govde) > sinir:
        raise ValueError("XML yanıtı 40 MB sınırını aşıyor.")
    return kod, basliklar, govde


def _xml_soketle_indir(url, sinir):
    """requests donguye girerse ayni surecte duz soket. Alt surec yok."""
    from urllib.parse import urlsplit, urljoin

    bagla = _xml_orijinal_baglan()
    adres = str(url)
    for _adim in range(6):
        parca = urlsplit(adres)
        if parca.scheme not in ("http", "https") or not parca.hostname:
            raise ValueError("XML linki http veya https olmalı.")
        yol = parca.path or "/"
        if parca.query:
            yol = yol + "?" + parca.query
        port = parca.port or (443 if parca.scheme == "https" else 80)
        sock = bagla((parca.hostname, port), 5)
        try:
            sock.settimeout(5)
        except Exception:
            pass
        try:
            if parca.scheme == "https":
                sock = _xml_tls_sar(sock, parca.hostname)
            host = parca.hostname if parca.port in (None, 80, 443) else "%s:%s" % (parca.hostname, parca.port)
            istek = (
                "GET %s HTTP/1.1\r\nHost: %s\r\n"
                "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36\r\n"
                "Accept: application/xml,text/xml,application/octet-stream,*/*;q=0.8\r\n"
                "Accept-Encoding: gzip, deflate\r\n"
                "Connection: close\r\n\r\n"
            ) % (yol, host)
            sock.sendall(istek.encode("ascii", "ignore"))
            kod, basliklar, govde = _xml_soket_govdesi(sock, sinir)
        finally:
            try:
                sock.close()
            except Exception:
                pass
        if kod in (301, 302, 303, 307, 308):
            yer = basliklar.get("location") or ""
            if not yer:
                raise ValueError("HTTP %s yönlendirme adresi yok." % kod)
            adres = urljoin(adres, yer)
            continue
        if kod >= 400 or kod < 200:
            raise ValueError("HTTP %s" % kod)
        if len(govde) < 32:
            raise ValueError("XML gövdesi boş.")
        return govde
    raise ValueError("XML yönlendirmesi çok uzun.")


def _xml_govde_denetle(ham):
    if len(ham) > _XML_LAB_BAYT:
        raise ValueError("XML yanıtı 40 MB sınırını aşıyor.")
    if len(ham) < 32:
        raise ValueError("XML gövdesi boş.")
    return ham


def _xml_kota_yaniti_mi(ham):
    """Tedarikçinin kota cümlesi. Büyük/küçük harf ve Türkçe karakter farkını yutar."""
    if isinstance(ham, (bytes, bytearray)):
        metin = bytes(ham[:12000]).decode("utf-8", "replace")
    else:
        metin = str(ham or "")[:12000]
    sade = metin.casefold().replace("i\u0307", "i")
    for eski, yeni in (("ı", "i"), ("ş", "s"), ("ğ", "g"), ("ü", "u"), ("ö", "o"), ("ç", "c")):
        sade = sade.replace(eski, yeni)
    return "istek sayisi asildi" in sade


def _xml_kota_kalan_saniye(kaynak):
    try:
        bitis = float((kaynak or {}).get("kota_bitis") or 0)
    except (TypeError, ValueError):
        return 0
    kalan = int(bitis - time.time())
    return kalan if kalan > 0 else 0


def _xml_kota_bekleme_yazisi(saniye):
    saniye = max(0, int(saniye or 0))
    saat = saniye // 3600
    dakika = (saniye % 3600) // 60
    if saat:
        return "%d sa %d dk" % (saat, dakika)
    return "%d dk" % max(1, dakika)


def _xml_kota_baslat(kaynak):
    kaynak["kota_bitis"] = time.time() + (3 * 60 * 60)
    kaynak["son_hata"] = "Kota aşıldı. Yeniden deneme için kalan süre: " + _xml_kota_bekleme_yazisi(3 * 60 * 60)


def _xml_kaynagi_indir(url):
    """XML gövdesini requests ile indirir. Olmazsa duz soket kullanir."""
    if not str(url or "").lower().startswith(("http://", "https://")):
        raise ValueError("XML linki http veya https olmalı.")
    urllib3.disable_warnings()
    iz = {"kod": "", "adres": str(url)}

    def _sayfa_uyarisi(ham):
        if isinstance(ham, (bytes, bytearray)):
            metin = bytes(ham[:8000]).decode("utf-8", "replace")
        else:
            metin = str(ham or "")[:8000]
        eslesme = re.search(
            r"<title[^>]*>(.*?)</title>",
            metin,
            flags=re.IGNORECASE | re.DOTALL,
        )
        if eslesme:
            ozet = re.sub(r"\s+", " ", eslesme.group(1)).strip()
        else:
            duz = re.sub(r"<[^>]+>", " ", metin)
            ozet = re.sub(r"\s+", " ", duz).strip()
        if not ozet:
            ozet = "boş yanıt"
        return "HTTP %s | %s | %s" % (
            iz.get("kod") or "?",
            iz.get("adres") or str(url),
            ozet[:120],
        )

    def _requests_ile():
        yanit = requests.get(
            str(url),
            verify=False,
            timeout=5,
            allow_redirects=True,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
                ),
                "Accept": "application/xml,text/xml,application/octet-stream,*/*;q=0.8",
            },
        )
        iz["kod"] = yanit.status_code
        iz["adres"] = str(getattr(yanit, "url", None) or url)
        govde = yanit.content or b""
        if _xml_kota_yaniti_mi(govde) or _xml_kota_yaniti_mi(yanit.text or ""):
            raise _XmlKotaAsildi("XML istek sayısı aşıldı. Daha sonra tekrar deneyiniz.")
        if yanit.status_code >= 400:
            ozet = (yanit.text or "").replace("\n", " ")[:180]
            raise ValueError(("HTTP %s %s" % (yanit.status_code, ozet)).strip())
        return _xml_govde_denetle(govde)

    def _bir_kez():
        try:
            return _requests_ile()
        except RecursionError as hata:
            try:
                return _xml_soketle_indir(str(url), _XML_LAB_BAYT)
            except Exception as yedek:
                raise ValueError("XML indirilemedi: %s | yedek: %s" % (hata, yedek)) from yedek
        except ValueError:
            raise
        except Exception as hata:
            try:
                return _xml_soketle_indir(str(url), _XML_LAB_BAYT)
            except Exception as yedek:
                raise ValueError("XML indirilemedi: %s | yedek: %s" % (hata, yedek)) from yedek

    son_hata = None
    for deneme in range(2):
        try:
            ham = _bir_kez()
            if _xml_kota_yaniti_mi(ham):
                raise _XmlKotaAsildi("XML istek sayısı aşıldı. Daha sonra tekrar deneyiniz.")
            if _xml_govde_urun_icerir(ham):
                return ham
            if _xml_govde_html_mi(ham):
                uyari = "Kaynak ürün XML'i yerine HTML döndürdü. " + _sayfa_uyarisi(ham)
                print("[XML] " + uyari, flush=True)
                raise _XmlHtmlAtlandi(uyari)
            uyari = "Kaynak ürün XML'i yerine başka bir sayfa döndürdü. " + _sayfa_uyarisi(ham)
            if deneme == 1:
                print("[XML] " + uyari, flush=True)
            son_hata = ValueError(uyari)
        except _XmlHtmlAtlandi:
            raise
        except _XmlKotaAsildi:
            raise
        except ValueError as hata:
            if _xml_kota_yaniti_mi(hata):
                raise _XmlKotaAsildi("XML istek sayısı aşıldı. Daha sonra tekrar deneyiniz.") from hata
            if "40 MB" in str(hata):
                raise
            son_hata = hata
        except Exception as hata:
            if _xml_kota_yaniti_mi(hata):
                raise _XmlKotaAsildi("XML istek sayısı aşıldı. Daha sonra tekrar deneyiniz.") from hata
            son_hata = hata
        if deneme < 1:
            try:
                import gevent

                gevent.sleep(2)
            except Exception:
                _xml_kisa_bekle(2)
    if son_hata is None:
        son_hata = ValueError("XML indirilemedi.")
    raise son_hata


def _xml_ayri_is(islem, zaman_asimi):
    """Ayrıştırmayı hub'ı kilitlemeden mevcut iş havuzunda yürütür."""
    import gevent

    try:
        return gevent.get_hub().threadpool.spawn(islem).get(timeout=zaman_asimi)
    except gevent.Timeout as hata:
        raise TimeoutError("XML ayrıştırma zaman aşımı") from hata


def _xml_kaynagini_ayikla(ham, uzanti):
    """Excel ve XML ayrıştırması hub'ı kilitlemesin."""
    return _havuzda_calistir(lambda: _xml_kaynagi_coz(ham, uzanti), 180)



@app.route("/excel-rapor-sil", methods=["POST"])
@admin_required
def excel_rapor_sil():
    yol = _rapor_yolu()
    if os.path.isfile(yol):
        os.remove(yol)
    return jsonify({"success": True, "mesaj": "Excel raporu silindi."})


@app.route("/excel-rapor-sifirla", methods=["POST"])
@admin_required
def excel_rapor_sifirla():
    _bos_rapor_yaz(_rapor_yolu())
    return jsonify({"success": True, "mesaj": "Excel raporu sıfırlandı."})


@app.route("/excel-rapor-yukle", methods=["POST"])
@admin_required
def excel_rapor_yukle():
    dosya = request.files.get("dosya")
    if not dosya or not dosya.filename:
        return jsonify({"success": False, "mesaj": "Excel dosyası seçilmedi."})
    yol = _rapor_yolu()
    dosya.save(yol)
    return jsonify({"success": True, "mesaj": "Excel raporu yeni dosyayla güncellendi."})


@app.route("/xml-link-temizle", methods=["POST"])
@admin_required
def xml_link_temizle():
    _xml_besleme["link"] = ""
    _xml_besleme["kuyruk"] = []
    return jsonify({"success": True, "mesaj": "XML linki ve laboratuvar kuyruğu temizlendi."})


@app.route("/api/xml-laboratuvar-kurallar", methods=["GET", "POST"])
@admin_required
def xml_laboratuvar_kurallar():
    try:
        if request.method == "GET":
            return jsonify({
                "success": True,
                "kurallar": _xml_kural_listesi(),
                "varsayilan": _xml_varsayilan_kural_listesi(),
            })
        veri = request.get_json(silent=True) or {}
        kurallar = _xml_kural_listesi()
        silinen = _xml_metin_sade(veri.get("sil"))
        if silinen:
            kurallar = [kural for kural in kurallar if kural["kelime"] != silinen]
            _xml_kural_yaz(kurallar)
            return jsonify({"success": True, "kurallar": kurallar, "mesaj": "Kural silindi."})
        kelime = _xml_metin_sade(veri.get("kelime"))
        dukkan = str(veri.get("dukkan") or "").strip().lower()
        if not kelime:
            return jsonify({"success": False, "mesaj": "Kelime gerekli."})
        if dukkan == "modelaraba" and not _xml_modelaraba_adayi_kabul("modelaraba", kelime, False):
            return jsonify({
                "success": False,
                "mesaj": "Klasik Arabalar yalnız net araba ifadesiyle eşleşir. model, modeller ve modelleri kullanılamaz.",
            })
        if dukkan in _XML_OTOMATIK_HARIC:
            return jsonify({
                "success": False,
                "mesaj": "Diğer - Her Şey otomatik dağıtımın dışındadır.",
            })
        if dukkan not in DUKKANLAR:
            return jsonify({"success": False, "mesaj": "Dükkan kodu geçersiz."})
        kurallar = [kural for kural in kurallar if kural["kelime"] != kelime]
        kurallar.append({"kelime": kelime, "dukkan": dukkan})
        _xml_kural_yaz(kurallar)
        return jsonify({
            "success": True,
            "kurallar": kurallar,
            "mesaj": f"{kelime}={dukkan} kuralı kaydedildi.",
        })
    except Exception as hata:
        return jsonify({"success": False, "mesaj": str(hata)}), 500


@app.route("/toplu-urun-yukle", methods=["POST"])
@admin_required
def toplu_urun_yukle():
    try:
        _oturumu_birak()
        dosya = request.files.get("dosya")
        url = (request.form.get("xml_url") or "").strip()
        if dosya and getattr(dosya, "filename", ""):
            uzanti = os.path.splitext(dosya.filename)[1].lower()
            if uzanti not in {".xml", ".xlsx", ".xls", ".csv"}:
                return jsonify({"success": False, "mesaj": "Dosya .xml, .xlsx, .xls veya .csv olmalı."})
            ham = dosya.read(_XML_LAB_BAYT + 1)
            if not ham:
                return jsonify({"success": False, "mesaj": "Dosya boş."})
            if len(ham) > _XML_LAB_BAYT:
                return jsonify({"success": False, "mesaj": "Dosya 40 MB sınırını aşıyor."})
            urunler = _xml_kaynagini_ayikla(ham, uzanti)
            kaynak = dosya.filename
            _xml_besleme["link"] = ""
        elif url:
            ham = _xml_kaynagi_indir(url)
            urunler = _xml_kaynagini_ayikla(ham, ".xml")
            kaynak = url
            _xml_besleme["link"] = url
        else:
            return jsonify({"success": False, "mesaj": "XML linki veya dosya yok."})
        if not urunler:
            return jsonify({"success": False, "mesaj": "Taranan kaynakta ürün satırı bulunamadı."})
        _xml_besleme["kuyruk"] = urunler
        return jsonify(_xml_tarama_yaniti(urunler, kaynak))
    except Exception as hata:
        return jsonify({"success": False, "mesaj": f"Tarama tamamlanamadı: {hata}"})


@app.route("/api/xml-dagitimi-onayla", methods=["POST"])
@admin_required
def xml_dagitimi_onayla():
    kuyruk = list(_xml_besleme.get("kuyruk") or [])
    if not kuyruk:
        return jsonify({"success": False, "mesaj": "Onaylanacak tarama yok. Önce laboratuvarda analiz edin."})
    lot_sayaclari = {}
    eklenen = []
    guncellenen = []
    korunan = []
    atlanan = []

    def sonraki_lot(dukkan):
        if dukkan not in lot_sayaclari:
            en_yuksek = (
                db.session.query(func.max(Urun.lot_no))
                .filter(Urun.dukkan_kodu == dukkan, Urun.silindi_mi.is_(False))
                .scalar()
            )
            lot_sayaclari[dukkan] = int(en_yuksek or 0)
        lot_sayaclari[dukkan] += 1
        return lot_sayaclari[dukkan]

    try:
        dagitim_kari = _xml_kar_orani(_xml_besleme.get("link"))
        for sira, urun in enumerate(kuyruk, start=1):
            try:
                if not isinstance(urun, dict) or not urun.get("kayda_uygun"):
                    atlanan.append({
                        "sira": sira,
                        "ad": (urun or {}).get("ad") if isinstance(urun, dict) else "",
                        "neden": (urun or {}).get("neden") if isinstance(urun, dict) else "bozuk satır",
                    })
                    continue
                dukkan = _xml_dagitim_dukkani(urun.get("dukkan"))
                fiyat = _xml_fiyat_oku(urun.get("fiyat"))
                gorseller = _xml_gorsel_listesi(urun.get("gorseller"))
                ad = _xml_etiket_temizle(urun.get("ad"))[:200]
                if fiyat is None or not ad:
                    atlanan.append({"sira": sira, "ad": ad, "neden": "fiyat eksik"})
                    continue
                try:
                    stok_adet = int(urun.get("stok")) if urun.get("stok") is not None else 1
                except (TypeError, ValueError):
                    stok_adet = 1
                if stok_adet <= 0:
                    stok_adet = 1
                satis = _xml_satis_fiyati(fiyat, dagitim_kari)
                if satis is None:
                    atlanan.append({"sira": sira, "ad": ad, "neden": "fiyat eksik"})
                    continue
                adaylar = (
                    Urun.query.filter(
                        Urun.dukkan_kodu == dukkan,
                        Urun.urun_adi == ad,
                        Urun.durum == "Aktif",
                        Urun.silindi_mi.is_(False),
                    )
                    .order_by(Urun.id.asc())
                    .all()
                )
                kisisel = [
                    aday for aday in adaylar
                    if (getattr(aday, "kaynak_tipi", None) or "manuel") != "xml"
                ]
                if kisisel:
                    korunan.append({"sira": sira, "ad": ad, "dukkan": dukkan})
                    continue
                if adaylar:
                    hedef = adaylar[0]
                    eski_acilis = float(hedef.acilis_fiyati or 0)
                    eski_guncel = float(
                        hedef.guncel_fiyat if hedef.guncel_fiyat is not None else eski_acilis
                    )
                    kazanan = (hedef.kazanan_adi or "").strip()
                    acik_pey = kazanan not in ("", "Yok") or eski_guncel > eski_acilis
                    hedef.acilis_fiyati = satis
                    if not acik_pey:
                        hedef.guncel_fiyat = satis
                    hedef.fotograflar = gorseller
                    hedef.tanitim_yazisi = _xml_etiket_temizle(urun.get("aciklama"))[:4000]
                    hedef.kaynak_tipi = "xml"
                    hedef.stok_adedi = stok_adet
                    hedef.hemen_al_fiyati = _xml_hemen_al_fiyati(satis)
                    if _xml_besleme.get("link"):
                        hedef.xml_kaynak_url = str(_xml_besleme.get("link"))[:500]
                    db.session.commit()
                    guncellenen.append({
                        "dukkan": dukkan,
                        "lot_no": hedef.lot_no,
                        "ad": ad,
                    })
                    if (len(eklenen) + len(guncellenen)) % 25 == 0:
                        _oturumu_birak()
                        socketio.sleep(0)
                    continue
                lot_no = sonraki_lot(dukkan)
                yeni_urun = Urun(
                    dukkan_kodu=dukkan,
                    lot_no=lot_no,
                    urun_adi=ad,
                    kategori=kategori_ad_temizle(urun.get("kategori") or "Genel"),
                    acilis_fiyati=satis,
                    guncel_fiyat=satis,
                    hemen_al_fiyati=_xml_hemen_al_fiyati(satis),
                    tanitim_yazisi=_xml_etiket_temizle(urun.get("aciklama"))[:4000],
                    fotograflar=gorseller,
                    video="",
                    ses_dosyasi="",
                    durum="Aktif",
                    silindi_mi=False,
                    kaynak_tipi="xml",
                    stok_adedi=stok_adet,
                    xml_kaynak_url=(str(_xml_besleme.get("link") or "")[:500] or None),
                )
                if hasattr(yeni_urun, "eklenme_tarihi") and getattr(yeni_urun, "eklenme_tarihi", None) is None:
                    yeni_urun.eklenme_tarihi = datetime.now()
                db.session.add(yeni_urun)
                db.session.commit()
                eklenen.append({"dukkan": dukkan, "lot_no": lot_no, "ad": ad})
                if (len(eklenen) + len(guncellenen)) % 25 == 0:
                    _oturumu_birak()
                    socketio.sleep(0)
            except Exception as hata:
                db.session.rollback()
                atlanan.append({
                    "sira": sira,
                    "ad": str((urun or {}).get("ad") if isinstance(urun, dict) else "")[:200],
                    "neden": str(hata),
                })
        if not eklenen and not guncellenen and not korunan:
            db.session.rollback()
            return jsonify({
                "success": False,
                "mesaj": "Kayda uygun ürün yok. Eksik fiyatlı veya görselsiz satırlar atlandı.",
                "eklendi": 0,
                "guncellendi": 0,
                "korundu": 0,
                "kaydedilen": 0,
                "atlanan": len(atlanan),
                "hatalar": atlanan[:20],
            })
        db.session.commit()
        _xml_besleme["kuyruk"] = []
        ozet = {}
        for kayit in eklenen:
            ozet[kayit["dukkan"]] = ozet.get(kayit["dukkan"], 0) + 1
        mesaj = (
            f"Yeni eklenen: {len(eklenen)}. "
            f"Güncellenen XML ürünü: {len(guncellenen)}. "
            f"Korunan kişisel ürün: {len(korunan)}. "
            f"Atlanan: {len(atlanan)}."
        )
        return jsonify({
            "success": True,
            "mesaj": mesaj,
            "eklendi": len(eklenen),
            "guncellendi": len(guncellenen),
            "korundu": len(korunan),
            "kaydedilen": len(eklenen),
            "atlanan": len(atlanan),
            "dagilim": ozet,
            "hatalar": atlanan[:20],
        })
    except Exception as hata:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": f"Aktarım tamamlanamadı: {hata}"}), 500


_SATILDI_DURUMLARI = ("Satıldı", "satıldı", "SATILDI", "satildi", "Satildi")


def _vitrindeki_satilmamis(sorgu):
    return sorgu.filter(
        or_(Urun.silindi_mi.is_(False), Urun.silindi_mi.is_(None)),
        or_(
            Urun.durum.is_(None),
            Urun.durum == "",
            ~Urun.durum.in_(_SATILDI_DURUMLARI),
        ),
    )


def _xml_kaynakli_urun_kosulu():
    kosullar = [
        func.lower(func.coalesce(Urun.kaynak_tipi, "")) == "xml",
        func.length(func.coalesce(Urun.xml_kaynak_url, "")) > 0,
    ]
    kod_kolonu = getattr(Urun, "xml_kodu", None)
    if kod_kolonu is not None:
        kosullar.append(func.length(func.coalesce(kod_kolonu, "")) > 0)
    kosullar.append(
        (Urun.tedarikci_id.isnot(None))
        & (func.lower(func.coalesce(Urun.kaynak_tipi, "manuel")) != "manuel")
    )
    return or_(*kosullar)


@app.route("/api/xml-urunleri-temizle", methods=["POST"])
@admin_required
def xml_urunleri_temizle():
    try:
        simdi = suan_utc()
        temizlenen = _vitrindeki_satilmamis(
            Urun.query.filter(_xml_kaynakli_urun_kosulu())
        ).update(
            {
                Urun.silindi_mi: True,
                Urun.silinme_tarihi: simdi,
            },
            synchronize_session=False,
        )
        db.session.commit()
        adet = int(temizlenen or 0)
        return jsonify({
            "success": True,
            "temizlenen": adet,
            "mesaj": (
                f"{adet} eski XML ürünü çöp kutusuna alındı. "
                "Kendi manuel ürünleriniz ve satılmış kayıtlar duruyor."
            ),
        })
    except Exception as hata:
        db.session.rollback()
        return jsonify({
            "success": False,
            "temizlenen": 0,
            "mesaj": "Temizlik işlemi tamamlanamadı.",
            "error": str(hata),
        }), 500


@app.route("/api/dukkan-katalog-temizle", methods=["POST"])
@admin_required
def dukkan_katalog_temizle():
    try:
        veri = request.get_json(silent=True) or {}
        ham = veri.get("dukkan_id", None)
        if ham is None:
            ham = veri.get("dukkan", None)
        if ham is None:
            ham = request.form.get("dukkan_id") or request.form.get("dukkan")
        kod = str(ham or "").strip().lower()
        if kod not in DUKKANLAR:
            return jsonify({"success": False, "mesaj": "Seçili dükkan bulunamadı."}), 400
        kayitlar = _vitrindeki_satilmamis(
            Urun.query.filter(Urun.dukkan_kodu == kod)
        ).all()
        simdi = suan_utc()
        for urun in kayitlar:
            urun.silindi_mi = True
            urun.silinme_tarihi = simdi
        db.session.commit()
        dukkan_ad = (DUKKANLAR.get(kod) or {}).get("ad") or kod
        return jsonify({
            "success": True,
            "temizlenen": len(kayitlar),
            "dukkan": kod,
            "mesaj": (
                f"{dukkan_ad} dükkanında {len(kayitlar)} satılmamış aktif ürün çöp kutusuna alındı. "
                "Satılmış kayıtlar ve diğer dükkanlar duruyor."
            ),
        })
    except Exception as hata:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": f"Dükkan kataloğu temizlenemedi: {hata}"}), 500


# ==========================================
# RAM ÖNBELLEKLİ OTOMATİK XML STOK SENKRONU
# ==========================================
XML_STOK_CACHE = {}
XML_STOK_CACHE_META = {"url": "", "zaman": "", "hazir": False}
_XML_STOK_CACHE_KILIT = BoundedSemaphore(1)
_XML_STOK_ARALIK_SANIYE = 15 * 60
_XML_STOK_AYAR_URL = "xml_stok_senkron_url"
_XML_STOK_AYAR_ZAMAN = "xml_stok_son_guncelleme"
_XML_STOK_AYAR_LISTE = "xml_toptanci_listesi"
STOK_TUKENDI_MESAJI = (
    "Bu ürünün stoğu tükenmiştir. Satışı nazikçe durdurduk; "
    "stoğu yenilendiğinde vitrine dönecek."
)
_XML_STOK_ZAMANLAYICI_BASLADI = False


def _ayar_degeri(anahtar):
    satir = Ayar.query.filter_by(anahtar=anahtar).first()
    return satir.deger if satir is not None else ""


def _ayar_yaz(anahtar, deger):
    satir = Ayar.query.filter_by(anahtar=anahtar).first()
    metin = "" if deger is None else str(deger)
    if satir is None:
        db.session.add(Ayar(anahtar=anahtar, deger=metin))
    else:
        satir.deger = metin


def _stok_zaman_metni():
    an = datetime.now(timezone.utc).astimezone(timezone(timedelta(hours=3)))
    return an.strftime("%d.%m.%Y %H:%M")


def _xml_hemen_al_fiyati(acilis):
    try:
        fiyat = float(acilis or 0)
    except (TypeError, ValueError):
        return 0.0
    if fiyat <= 0:
        return 0.0
    return float(int(round(fiyat * 1.5)))


def _xml_kar_sayisi(ham):
    try:
        oran = float(ham or 0)
    except (TypeError, ValueError):
        return 0.0
    if oran < 0:
        return 0.0
    if oran > 1000:
        return 1000.0
    return oran


def _xml_kar_orani(url):
    hedef = str(url or "").strip()[:500]
    if not hedef:
        return 0.0
    for kayit in _xml_toptanci_listesi_oku():
        if kayit.get("url") == hedef:
            return _xml_kar_sayisi(kayit.get("kar_orani"))
    return 0.0


def _xml_satis_fiyati(baz, kar_orani):
    """Her çalıştırmada tedarikçi baz fiyatı + sabit kâr. Önceki satış fiyatına binmez."""
    try:
        fiyat = float(baz or 0)
        oran = _xml_kar_sayisi(kar_orani)
    except (TypeError, ValueError):
        return None
    if fiyat <= 0:
        return None
    return float(int(round(fiyat * (1 + oran / 100.0))))


def xml_hemen_al_bosluklarini_doldur():
    kayitlar = Urun.query.filter(
        Urun.kaynak_tipi == "xml",
        or_(Urun.hemen_al_fiyati.is_(None), Urun.hemen_al_fiyati <= 0),
        Urun.acilis_fiyati > 0,
        or_(Urun.silindi_mi.is_(False), Urun.silindi_mi.is_(None)),
    ).all()
    doldu = False
    for urun in kayitlar:
        if (urun.durum or "") in ("Satıldı", "satildi", "Pasif"):
            continue
        urun.hemen_al_fiyati = _xml_hemen_al_fiyati(urun.acilis_fiyati)
        doldu = True
    if doldu:
        db.session.commit()


def _stok_onbellek_anahtari(ad, url=""):
    ad_k = _xml_metin_sade(ad)
    url_k = str(url or "").strip()
    if not ad_k:
        return ""
    return f"{url_k}\n{ad_k}" if url_k else ad_k


def _onbellek_stok_oku(ad, url=""):
    anahtar = _stok_onbellek_anahtari(ad, url)
    url_k = str(url or "").strip()
    onek = f"{url_k}\n" if url_k else ""
    _XML_STOK_CACHE_KILIT.acquire()
    try:
        if anahtar and anahtar in XML_STOK_CACHE:
            return XML_STOK_CACHE[anahtar].get("stok")
        if onek and any(str(kayit).startswith(onek) for kayit in XML_STOK_CACHE):
            return 0
        return None
    finally:
        _XML_STOK_CACHE_KILIT.release()


def _onbellek_stok_yaz(ad, adet, url=""):
    if not XML_STOK_CACHE_META.get("hazir"):
        return
    anahtar = _stok_onbellek_anahtari(ad, url)
    if not anahtar:
        return
    _XML_STOK_CACHE_KILIT.acquire()
    try:
        kayit = XML_STOK_CACHE.get(anahtar)
        if isinstance(kayit, dict):
            kayit["stok"] = adet
    finally:
        _XML_STOK_CACHE_KILIT.release()


def _onbellege_yukle(url, zaman, harita):
    global XML_STOK_CACHE
    url_k = str(url or "").strip()
    _XML_STOK_CACHE_KILIT.acquire()
    try:
        kalan = {
            anahtar: kayit
            for anahtar, kayit in XML_STOK_CACHE.items()
            if not str(anahtar).startswith(url_k + "\n")
        }
        for paket in harita.values():
            anahtar = _stok_onbellek_anahtari(paket.get("ad") or paket.get("anahtar"), url_k)
            if anahtar:
                kalan[anahtar] = paket
        XML_STOK_CACHE = kalan
        XML_STOK_CACHE_META["url"] = url_k
        XML_STOK_CACHE_META["zaman"] = zaman
        XML_STOK_CACHE_META["hazir"] = True
    finally:
        _XML_STOK_CACHE_KILIT.release()


def stok_satisa_uygun_mu(urun, haric_musteri_id=None):
    """Sepet ve hemen al: dış XML yok, veritabanı ve RAM önbelleği."""
    if urun is None or urun.silindi_mi:
        return False, STOK_TUKENDI_MESAJI
    if (urun.durum or "") in ("Satıldı", "satildi", "Pasif"):
        return False, STOK_TUKENDI_MESAJI
    try:
        adet = int(urun.stok_adedi if urun.stok_adedi is not None else 1)
    except (TypeError, ValueError):
        adet = 1
    if (getattr(urun, "kaynak_tipi", None) or "manuel") == "xml" and XML_STOK_CACHE_META.get("hazir"):
        onbellek = _onbellek_stok_oku(urun.urun_adi, getattr(urun, "xml_kaynak_url", "") or "")
        if onbellek is not None:
            adet = min(adet, int(onbellek))
    if adet <= 0:
        return False, STOK_TUKENDI_MESAJI
    return True, ""


def stok_satis_sonrasi_dus(urun):
    """Başarılı satışta stok 1 düşer. Satıldı durumunu, kazananı ve fiyatı geri açmaz."""
    if urun is None:
        return
    try:
        adet = int(urun.stok_adedi if urun.stok_adedi is not None else 1)
    except (TypeError, ValueError):
        adet = 1
    adet = 0 if adet <= 0 else adet - 1
    urun.stok_adedi = adet
    if (getattr(urun, "kaynak_tipi", None) or "manuel") == "xml":
        _onbellek_stok_yaz(urun.urun_adi, adet, getattr(urun, "xml_kaynak_url", "") or "")


def _xml_eleman_stok_adedi(eleman):
    try:
        bulunan = _xml_alan_metinleri(eleman, set(_XML_STOK_ONCELIK))
    except Exception:
        return None
    for anahtar in _XML_STOK_ONCELIK:
        if anahtar not in bulunan:
            continue
        adet = _xml_stok_sayisi(bulunan[anahtar])
        if adet is None:
            continue
        try:
            return max(0, int(float(adet)))
        except (TypeError, ValueError):
            continue
    return None


def _xml_stok_kayitlarini_oku(ham):
    import xml.etree.ElementTree as ET

    if isinstance(ham, (bytes, bytearray)):
        metin = ham.decode("utf-8-sig", errors="replace")
    else:
        metin = str(ham or "")
    metin = _xml_metin_onar(metin)
    kurallar = _xml_kural_listesi()
    elemanlar = []
    try:
        kok = ET.fromstring(metin)
    except Exception:
        kok = None
    if kok is not None:
        for eleman in kok.iter():
            if _xml_yerel_ad(eleman.tag) not in _XML_URUN_ETIKETLERI:
                continue
            if any(_xml_yerel_ad(cocuk.tag) in _XML_URUN_ETIKETLERI for cocuk in list(eleman)):
                continue
            elemanlar.append(eleman)
    if not elemanlar:
        parcalar = re.findall(
            r"<(?:item|urun|product|entry|offer)\b[\s\S]*?</(?:item|urun|product|entry|offer)>",
            metin or "",
            flags=re.IGNORECASE,
        )
        for blok in parcalar:
            try:
                elemanlar.append(ET.fromstring(blok))
            except Exception:
                continue
    kayitlar = []
    for eleman in elemanlar:
        paket = _xml_bloktan_urun(eleman, kurallar)
        if not paket:
            continue
        paket = dict(paket)
        paket["stok"] = _xml_eleman_stok_adedi(eleman)
        paket["anahtar"] = _xml_metin_sade(paket.get("ad"))
        if paket["anahtar"]:
            kayitlar.append(paket)
    return kayitlar


def _acik_teklif_var(urun, on_teklif_idler):
    if urun.id in on_teklif_idler:
        return True
    if (urun.durum or "") in ("Satıldı", "satildi", "Pasif"):
        return False
    kazanan = (urun.kazanan_adi or "").strip().casefold()
    if kazanan and kazanan not in {"", "yok", "kimse", "none", "-"}:
        return True
    try:
        acilis = float(urun.acilis_fiyati or 0)
        guncel = float(urun.guncel_fiyat if urun.guncel_fiyat is not None else acilis)
    except (TypeError, ValueError):
        return False
    return guncel > acilis + 0.009


def _stok_senkron_dokunulmaz(urun, on_teklif_idler):
    if _acik_teklif_var(urun, on_teklif_idler):
        return True
    oda = odalar.get(urun.dukkan_kodu or "")
    return bool(
        oda
        and oda.get("aktif_urun_id") == urun.id
        and oda.get("sayac_aktif")
    )


def _xml_cop_kutusuna(urun, simdi):
    urun.stok_adedi = 0
    urun.silindi_mi = True
    urun.silinme_tarihi = simdi
    if (urun.durum or "") not in ("Satıldı", "satildi"):
        urun.durum = "Pasif"
    dukkan = urun.dukkan_kodu or ""
    oda = odalar.get(dukkan)
    if (
        oda
        and oda.get("aktif_urun_id") == urun.id
        and not oda.get("sayac_aktif")
    ):
        _sahneyi_bosa_al(dukkan, "stok", sesi_kes=False)


def _xml_stok_veritabanina_uygula(url, harita):
    simdi = suan_utc()
    hedef_url = (url or "").strip()[:500]
    kar_orani = _xml_kar_orani(hedef_url)
    xml_urunler = Urun.query.filter(
        Urun.kaynak_tipi == "xml",
        Urun.xml_kaynak_url == hedef_url,
    ).all()
    indeks = {}
    for urun in xml_urunler:
        indeks.setdefault(_xml_metin_sade(urun.urun_adi), []).append(urun)
    on_teklif_idler = {
        satir[0]
        for satir in db.session.query(OnTeklif.urun_id).distinct()
        if satir[0]
    }
    manuel_adlar = set()
    for ad_metin, dukkan_kodu in db.session.query(Urun.urun_adi, Urun.dukkan_kodu).filter(
        or_(Urun.kaynak_tipi.is_(None), Urun.kaynak_tipi != "xml"),
        or_(Urun.silindi_mi.is_(False), Urun.silindi_mi.is_(None)),
    ):
        manuel_adlar.add((_xml_metin_sade(ad_metin), dukkan_kodu or "gumus"))
    lot_sayaclari = {}
    islem = 0

    def sonraki_lot(dukkan):
        if dukkan not in lot_sayaclari:
            en_yuksek = (
                db.session.query(func.max(Urun.lot_no))
                .filter(Urun.dukkan_kodu == dukkan, Urun.silindi_mi.is_(False))
                .scalar()
            )
            lot_sayaclari[dukkan] = int(en_yuksek or 0)
        lot_sayaclari[dukkan] += 1
        return lot_sayaclari[dukkan]

    def kaydet():
        nonlocal islem
        islem += 1
        if islem % 25 == 0:
            db.session.commit()
            socketio.sleep(0)

    for paket in harita.values():
        try:
            ad = _xml_etiket_temizle(paket.get("ad"))[:200]
            anahtar = paket.get("anahtar")
            if not ad or not anahtar:
                continue
            dukkan = _xml_dagitim_dukkani(paket.get("dukkan"))
            stok = paket.get("stok")
            fiyat = _xml_fiyat_oku(paket.get("fiyat"))
            adaylar = indeks.get(anahtar) or []
            if not adaylar:
                if stok == 0 or not paket.get("kayda_uygun") or fiyat is None:
                    continue
                if (anahtar, dukkan) in manuel_adlar:
                    continue
                satis = _xml_satis_fiyati(fiyat, kar_orani)
                if satis is None:
                    continue
                yeni_stok = stok if isinstance(stok, int) and stok > 0 else 1
                yeni_urun = Urun(
                    dukkan_kodu=dukkan,
                    lot_no=sonraki_lot(dukkan),
                    urun_adi=ad,
                    kategori=kategori_ad_temizle(paket.get("kategori") or "Genel"),
                    acilis_fiyati=satis,
                    guncel_fiyat=satis,
                    hemen_al_fiyati=_xml_hemen_al_fiyati(satis),
                    tanitim_yazisi=_xml_etiket_temizle(paket.get("aciklama"))[:4000],
                    fotograflar=_xml_gorsel_listesi(paket.get("gorseller")),
                    video="",
                    ses_dosyasi="",
                    durum="Aktif",
                    silindi_mi=False,
                    kaynak_tipi="xml",
                    stok_adedi=yeni_stok,
                    xml_kaynak_url=hedef_url,
                )
                db.session.add(yeni_urun)
                indeks.setdefault(anahtar, []).append(yeni_urun)
                kaydet()
                continue
            for aday in adaylar:
                if (aday.dukkan_kodu or "") in _XML_OTOMATIK_HARIC:
                    continue
                if (getattr(aday, "kaynak_tipi", None) or "manuel") != "xml":
                    continue
                if _stok_senkron_dokunulmaz(aday, on_teklif_idler):
                    continue
                if stok == 0:
                    if (aday.durum or "") in ("Satıldı", "satildi"):
                        continue
                    _xml_cop_kutusuna(aday, simdi)
                    kaydet()
                    continue
                yeni_stok = stok if isinstance(stok, int) and stok > 0 else max(int(aday.stok_adedi or 1), 1)
                eski_durum = aday.durum or ""
                if eski_durum in ("Satıldı", "satildi", "Pasif") or aday.silindi_mi:
                    aday.durum = "Aktif"
                    aday.kazanan_adi = "Yok"
                    aday.kazanan_id = None
                    aday.guncel_fiyat = float(aday.acilis_fiyati or 0)
                aday.silindi_mi = False
                aday.silinme_tarihi = None
                aday.stok_adedi = yeni_stok
                aday.xml_kaynak_url = hedef_url
                if fiyat is not None:
                    satis = _xml_satis_fiyati(fiyat, kar_orani)
                    if satis is None:
                        continue
                    aday.acilis_fiyati = satis
                    aday.guncel_fiyat = satis
                    aday.hemen_al_fiyati = _xml_hemen_al_fiyati(satis)
                elif not float(aday.hemen_al_fiyati or 0):
                    aday.hemen_al_fiyati = _xml_hemen_al_fiyati(aday.acilis_fiyati)
                kaydet()
        except Exception as hata:
            db.session.rollback()
            print(f"XML stok satırı atlandı: {hata}")

    for urun in xml_urunler:
        try:
            if (urun.dukkan_kodu or "") in _XML_OTOMATIK_HARIC:
                continue
            if (getattr(urun, "kaynak_tipi", None) or "manuel") != "xml":
                continue
            if urun.silindi_mi:
                continue
            if (urun.durum or "") in ("Satıldı", "satildi"):
                continue
            if _xml_metin_sade(urun.urun_adi) in harita:
                continue
            if _stok_senkron_dokunulmaz(urun, on_teklif_idler):
                continue
            _xml_cop_kutusuna(urun, simdi)
            kaydet()
        except Exception as hata:
            db.session.rollback()
            print(f"XML stok düşümü atlandı: {hata}")
    db.session.commit()


def _xml_toptanci_listesi_oku():
    ham = _ayar_degeri(_XML_STOK_AYAR_LISTE)
    if not ham:
        return []
    try:
        veri = json.loads(ham)
    except (TypeError, ValueError):
        return []
    if not isinstance(veri, list):
        return []
    temiz = []
    gorulen = set()
    for kayit in veri:
        if not isinstance(kayit, dict):
            continue
        url = str(kayit.get("url") or "").strip()[:500]
        if not url.lower().startswith(("http://", "https://")) or url in gorulen:
            continue
        gorulen.add(url)
        ad = str(kayit.get("ad") or "Toptancı").strip()[:80] or "Toptancı"
        try:
            kota_bitis = float(kayit.get("kota_bitis") or 0)
        except (TypeError, ValueError):
            kota_bitis = 0
        temiz.append({
            "id": str(kayit.get("id") or uuid.uuid4().hex)[:40],
            "ad": ad,
            "url": url,
            "aktif": bool(kayit.get("aktif", True)),
            "kar_orani": _xml_kar_sayisi(kayit.get("kar_orani")),
            "son_senkron": str(kayit.get("son_senkron") or "").strip()[:40],
            "son_hata": str(kayit.get("son_hata") or "").strip()[:240],
            "kota_bitis": kota_bitis,
        })
        kalan = _xml_kota_kalan_saniye(temiz[-1])
        temiz[-1]["kota_bitis"] = float(temiz[-1]["kota_bitis"] or 0) if kalan else 0
        temiz[-1]["kota_kalan"] = _xml_kota_bekleme_yazisi(kalan) if kalan else ""
        if kalan:
            temiz[-1]["son_hata"] = "Kota aşıldı. Yeniden deneme için kalan süre: " + temiz[-1]["kota_kalan"]
    return temiz


def _xml_toptanci_listesi_yaz(liste):
    _ayar_yaz(_XML_STOK_AYAR_LISTE, json.dumps(liste, ensure_ascii=False))


def _xml_kaynaksiz_urunleri_bagla(url):
    hedef = str(url or "").strip()[:500]
    if not hedef.lower().startswith(("http://", "https://")):
        return
    Urun.query.filter(
        Urun.kaynak_tipi == "xml",
        or_(Urun.xml_kaynak_url.is_(None), Urun.xml_kaynak_url == ""),
    ).update({Urun.xml_kaynak_url: hedef}, synchronize_session=False)


def _xml_toptanci_listesini_hazirla():
    liste = _xml_toptanci_listesi_oku()
    if liste:
        return liste
    eski = (_ayar_degeri(_XML_STOK_AYAR_URL) or "").strip()[:500]
    if not eski.lower().startswith(("http://", "https://")):
        return []
    liste = [{
        "id": "keskin-hediyelik",
        "ad": "Keskin Hediyelik",
        "url": eski,
        "aktif": True,
        "kar_orani": 0.0,
        "son_senkron": (_ayar_degeri(_XML_STOK_AYAR_ZAMAN) or "").strip()[:40],
        "son_hata": "",
    }]
    _xml_toptanci_listesi_yaz(liste)
    _xml_kaynaksiz_urunleri_bagla(eski)
    db.session.commit()
    return liste


def _xml_toptanci_ekle(ad, url, kar_orani=None):
    url = str(url or "").strip()[:500]
    if not url.lower().startswith(("http://", "https://")):
        raise ValueError("XML linki http veya https olmalı.")
    liste = _xml_toptanci_listesini_hazirla()
    ad = str(ad or "").strip()[:80]
    for kayit in liste:
        if kayit["url"] == url:
            if ad:
                kayit["ad"] = ad
            kayit["aktif"] = True
            if kar_orani is not None:
                kayit["kar_orani"] = _xml_kar_sayisi(kar_orani)
            _xml_toptanci_listesi_yaz(liste)
            db.session.commit()
            return liste
    if not ad:
        ad = "Keskin Hediyelik" if not liste else "Toptancı"
    liste.append({
        "id": uuid.uuid4().hex,
        "ad": ad,
        "url": url,
        "aktif": True,
        "kar_orani": _xml_kar_sayisi(kar_orani),
        "son_senkron": "",
        "son_hata": "",
    })
    _xml_toptanci_listesi_yaz(liste)
    if len(liste) == 1:
        _ayar_yaz(_XML_STOK_AYAR_URL, url)
        _xml_kaynaksiz_urunleri_bagla(url)
    db.session.commit()
    return liste


def _xml_kisa_bekle(saniye):
    """İş havuzu içinden gevent'in uyku fonksiyonuna gitmez."""
    try:
        from gevent.monkey import get_original

        uyu = get_original("time", "sleep")
    except Exception:
        uyu = None
    if not callable(uyu):
        return
    uyu(saniye)


def _xml_hata_kisa(hata):
    """Kartta fonksiyon adını da gösterir."""
    import traceback

    metin = "".join(traceback.format_exception_only(type(hata), hata)).strip()
    kareler = traceback.extract_tb(hata.__traceback__)
    if kareler:
        son = kareler[-1]
        metin = "%s:%s %s %s" % (
            os.path.basename(son.filename),
            son.lineno,
            son.name,
            metin,
        )
    return metin.replace("\n", " ")[:240]


_XML_STOK_CALISIYOR = False
_XML_STOK_BASLAMA = 0.0
_XML_STOK_NESIL = 0
_XML_STOK_GOVDE_OZET = {}


def _xml_govde_ozeti(ham):
    """İndirilen gövdenin özeti. Aynı baytlar aynı kaydı döndürür."""
    if isinstance(ham, str):
        veri = ham.encode("utf-8")
    else:
        veri = bytes(ham or b"")
    return hashlib.sha256(veri).hexdigest()


def xml_stok_senkron_calistir(yalniz_id=None, zorla=False):
    global _XML_STOK_CALISIYOR, _XML_STOK_BASLAMA, _XML_STOK_NESIL
    simdi = time.time()
    if _XML_STOK_CALISIYOR and simdi - _XML_STOK_BASLAMA < 480:
        print("XML stok senkronu zaten çalışıyor.", flush=True)
        return
    _XML_STOK_NESIL += 1
    nesil = _XML_STOK_NESIL
    _XML_STOK_CALISIYOR = True
    _XML_STOK_BASLAMA = simdi
    try:
        with app.app_context():
            try:
                liste = _xml_toptanci_listesini_hazirla()
                if yalniz_id:
                    secilen = [kaynak for kaynak in liste if kaynak.get("id") == yalniz_id]
                else:
                    secilen = [kaynak for kaynak in liste if kaynak.get("aktif")]
                if not secilen:
                    return
                for kaynak in secilen:
                    try:
                        url = kaynak["url"]
                        kalan = _xml_kota_kalan_saniye(kaynak)
                        if kalan:
                            kaynak["son_hata"] = "Kota aşıldı. Yeniden deneme için kalan süre: " + _xml_kota_bekleme_yazisi(kalan)
                            print("[XML] kota beklemesi, istek atılmadı: " + kaynak["son_hata"], flush=True)
                            continue
                        _oturumu_birak()
                        ham = _xml_kaynagi_indir(url)
                        if not _xml_govde_urun_icerir(ham):
                            raise ValueError("İndirilen gövdede ürün kaydı yok.")
                        kayitlar = _xml_ayri_is(lambda: _xml_stok_kayitlarini_oku(ham), 180)
                        if not kayitlar:
                            raise ValueError("XML indirildi ama ürün satırı ayıklanamadı.")
                        harita = {}
                        for paket in kayitlar:
                            if paket.get("anahtar"):
                                harita[paket["anahtar"]] = paket
                        if not harita:
                            raise ValueError("XML ürün adları ayıklanamadı.")
                        zaman = _stok_zaman_metni()
                        ozet = _xml_govde_ozeti(ham)
                        _onbellege_yukle(url, zaman, harita)
                        if not zorla and _XML_STOK_GOVDE_OZET.get(url) == ozet:
                            kaynak["son_senkron"] = zaman
                            kaynak["son_hata"] = ""
                            kaynak["kota_bitis"] = 0
                            print(
                                f"XML stok değişmedi, veritabanı yazımı atlandı: {len(harita)} ürün.",
                                flush=True,
                            )
                        else:
                            _xml_stok_veritabanina_uygula(url, harita)
                            _XML_STOK_GOVDE_OZET[url] = ozet
                            kaynak["son_senkron"] = zaman
                            kaynak["son_hata"] = ""
                            kaynak["kota_bitis"] = 0
                            print(f"XML stok önbelleği güncellendi: {len(harita)} ürün.", flush=True)
                    except _XmlHtmlAtlandi as hata:
                        db.session.rollback()
                        kaynak["son_hata"] = str(hata).replace("\n", " ")[:240]
                        print(f"XML stok senkronu atlandı: {kaynak['son_hata']}", flush=True)
                    except _XmlKotaAsildi:
                        db.session.rollback()
                        _xml_kota_baslat(kaynak)
                        print("[XML] kota aşıldı, 3 saat istek yok: " + str(kaynak.get("url") or ""), flush=True)
                    except Exception as hata:
                        if _xml_kota_yaniti_mi(hata):
                            db.session.rollback()
                            _xml_kota_baslat(kaynak)
                            print("[XML] kota aşıldı, 3 saat istek yok: " + str(kaynak.get("url") or ""), flush=True)
                            continue
                        db.session.rollback()
                        kaynak["son_hata"] = _xml_hata_kisa(hata)
                        print(f"XML stok senkronu atlandı: {kaynak['son_hata']}", flush=True)
                _xml_toptanci_listesi_yaz(liste)
                if liste:
                    _ayar_yaz(_XML_STOK_AYAR_URL, liste[0]["url"])
                    if liste[0].get("son_senkron"):
                        _ayar_yaz(_XML_STOK_AYAR_ZAMAN, liste[0]["son_senkron"])
                db.session.commit()
            except Exception as hata:
                db.session.rollback()
                print(f"XML stok senkronu atlandı: {hata}", flush=True)
            finally:
                db.session.remove()
    except Exception as hata:
        print(f"XML stok senkronu izole edildi: {hata}", flush=True)
    finally:
        if nesil == _XML_STOK_NESIL:
            _XML_STOK_CALISIYOR = False


def _xml_stok_zaman_dongusu():
    socketio.sleep(30)
    while True:
        try:
            xml_stok_senkron_calistir()
        except Exception as hata:
            print(f"XML stok senkronu atlandı: {hata}")
        socketio.sleep(_XML_STOK_ARALIK_SANIYE)


def xml_stok_zamanlayiciyi_baslat():
    global _XML_STOK_ZAMANLAYICI_BASLADI
    if _XML_STOK_ZAMANLAYICI_BASLADI:
        return
    _XML_STOK_ZAMANLAYICI_BASLADI = True
    socketio.start_background_task(_xml_stok_zaman_dongusu)


def _xml_toptanci_yaniti(liste, mesaj=""):
    ilk = liste[0] if liste else {}
    cevap = {
        "success": True,
        "toptancilar": liste,
        "url": ilk.get("url") or "",
        "aktif": bool(ilk.get("aktif")),
        "son_guncelleme": ilk.get("son_senkron") or "",
    }
    if mesaj:
        cevap["mesaj"] = mesaj
    return jsonify(cevap)


def _xml_toptanci_senkronu_baslat(kaynak_id=None):
    """Manuel senkron gövde özeti aynı olsa da veritabanına yazar."""
    if kaynak_id:
        socketio.start_background_task(xml_stok_senkron_calistir, kaynak_id, True)
    else:
        socketio.start_background_task(xml_stok_senkron_calistir, None, True)


@app.route("/api/xml-toptancilar", methods=["GET", "POST"])
@admin_required
def xml_toptancilar_api():
    try:
        if request.method == "GET":
            return _xml_toptanci_yaniti(_xml_toptanci_listesini_hazirla())
        veri = request.get_json(silent=True) or {}
        liste = _xml_toptanci_listesini_hazirla()
        kaynak_id = str(veri.get("id") or "").strip()
        if veri.get("sil") and kaynak_id:
            liste = [kaynak for kaynak in liste if kaynak.get("id") != kaynak_id]
            _xml_toptanci_listesi_yaz(liste)
            db.session.commit()
            return _xml_toptanci_yaniti(liste, "Toptancı XML kaydı silindi.")
        if kaynak_id and "kar_orani" in veri and not veri.get("url") and not veri.get("senkron") and not veri.get("sil"):
            oran = _xml_kar_sayisi(veri.get("kar_orani"))
            for kaynak in liste:
                if kaynak.get("id") == kaynak_id:
                    kaynak["kar_orani"] = oran
            _xml_toptanci_listesi_yaz(liste)
            db.session.commit()
            return _xml_toptanci_yaniti(
                liste,
                f"Kâr oranı %{oran:g} kaydedildi. Fiyat, sonraki senkronda tedarikçi baz fiyatına bu oran eklenerek yenilenir.",
            )
        if kaynak_id and "aktif" in veri and not veri.get("url") and not veri.get("senkron"):
            for kaynak in liste:
                if kaynak.get("id") == kaynak_id:
                    kaynak["aktif"] = bool(veri.get("aktif"))
            _xml_toptanci_listesi_yaz(liste)
            db.session.commit()
            return _xml_toptanci_yaniti(liste, "Toptancı durumu güncellendi.")
        if veri.get("senkron") and kaynak_id:
            _xml_toptanci_senkronu_baslat(kaynak_id)
            return _xml_toptanci_yaniti(liste, "Bu toptancı için senkron başlatıldı.")
        url = str(veri.get("url") or "").strip()
        if not url:
            return jsonify({"success": False, "mesaj": "XML linki gerekli."})
        liste = _xml_toptanci_ekle(veri.get("ad"), url, veri.get("kar_orani"))
        _xml_toptanci_senkronu_baslat()
        return _xml_toptanci_yaniti(liste, "Toptancı XML listesine kaydedildi. Arka planda senkron başlayacak.")
    except ValueError as hata:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": str(hata)})
    except Exception as hata:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": f"Toptancı listesi kaydedilemedi: {hata}"}), 500


@app.route("/api/xml-stok-senkron", methods=["GET", "POST"])
@admin_required
def xml_stok_senkron_api():
    try:
        if request.method == "GET":
            return _xml_toptanci_yaniti(_xml_toptanci_listesini_hazirla())
        veri = request.get_json(silent=True) or {}
        liste = _xml_toptanci_ekle(veri.get("ad"), veri.get("url"), veri.get("kar_orani"))
        _xml_toptanci_senkronu_baslat()
        return _xml_toptanci_yaniti(
            liste,
            "Otomatik stok senkronizasyonu kaydedildi. Arka planda çalışacak.",
        )
    except ValueError as hata:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": str(hata)})
    except Exception as hata:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": f"Stok senkronu kaydedilemedi: {hata}"}), 500


_MANUEL_FIYAT_YEDEK = "manuel_fiyat_yedek"


def _manuel_fiyata_oran(deger, carpan):
    try:
        sayi = float(deger or 0)
    except (TypeError, ValueError):
        return 0.0
    if sayi <= 0:
        return 0.0
    return float(int(round(sayi * carpan)))


@app.route("/api/manuel-kar", methods=["POST"])
@admin_required
def manuel_kar_api():
    veri = request.get_json(silent=True) or {}
    try:
        if veri.get("geri_al"):
            ham = _ayar_degeri(_MANUEL_FIYAT_YEDEK)
            try:
                yedek = json.loads(ham) if ham else {}
            except (TypeError, ValueError):
                yedek = {}
            satirlar = yedek.get("urunler") if isinstance(yedek, dict) else None
            if not satirlar:
                return jsonify({"success": False, "mesaj": "Geri alınacak fiyat kaydı yok."})
            donen = 0
            for kayit in satirlar:
                if not isinstance(kayit, dict):
                    continue
                try:
                    urun = db.session.get(Urun, int(kayit.get("id")))
                except (TypeError, ValueError):
                    urun = None
                if urun is None or (getattr(urun, "kaynak_tipi", None) or "manuel") != "manuel":
                    continue
                urun.acilis_fiyati = float(kayit.get("acilis") or 0)
                urun.guncel_fiyat = float(kayit.get("guncel") or 0)
                urun.hemen_al_fiyati = float(kayit.get("hemen_al") or 0)
                donen += 1
            _ayar_yaz(_MANUEL_FIYAT_YEDEK, "")
            db.session.commit()
            return jsonify({
                "success": True,
                "mesaj": f"Son fiyat artışı geri alındı. {donen} manuel ürün eski fiyatına döndü.",
            })

        oran = _xml_kar_sayisi(veri.get("oran"))
        if oran <= 0:
            return jsonify({"success": False, "mesaj": "Uygulanacak kâr oranı 0'dan büyük olmalı."})
        carpan = 1 + oran / 100.0
        on_teklif_idler = {
            satir[0]
            for satir in db.session.query(OnTeklif.urun_id).distinct()
            if satir[0]
        }
        urunler = Urun.query.filter(
            Urun.kaynak_tipi == "manuel",
            or_(Urun.silindi_mi.is_(False), Urun.silindi_mi.is_(None)),
        ).all()
        yedek = []
        uygulanan = 0
        atlanan = 0
        for urun in urunler:
            if (urun.durum or "") in ("Satıldı", "satildi", "Pasif"):
                continue
            if _stok_senkron_dokunulmaz(urun, on_teklif_idler):
                atlanan += 1
                continue
            acilis = float(urun.acilis_fiyati or 0)
            if acilis <= 0:
                continue
            guncel = float(urun.guncel_fiyat if urun.guncel_fiyat is not None else acilis)
            hemen = float(urun.hemen_al_fiyati or 0)
            yedek.append({
                "id": urun.id,
                "acilis": acilis,
                "guncel": guncel,
                "hemen_al": hemen,
            })
            urun.acilis_fiyati = _manuel_fiyata_oran(acilis, carpan)
            urun.guncel_fiyat = _manuel_fiyata_oran(guncel, carpan)
            urun.hemen_al_fiyati = (
                _manuel_fiyata_oran(hemen, carpan)
                if hemen > 0
                else _xml_hemen_al_fiyati(urun.acilis_fiyati)
            )
            uygulanan += 1
        if not yedek:
            return jsonify({
                "success": False,
                "mesaj": "Fiyat uygulanacak manuel ürün yok. XML ürünlerine dokunulmadı.",
            })
        _ayar_yaz(_MANUEL_FIYAT_YEDEK, json.dumps({
            "oran": oran,
            "zaman": _stok_zaman_metni(),
            "urunler": yedek,
        }, ensure_ascii=False))
        db.session.commit()
        mesaj = f"Kendi ürünlerinize %{oran:g} uygulandı. {uygulanan} manuel ürün güncellendi."
        if atlanan:
            mesaj += f" Açık teklifi olan {atlanan} ürün atlandı."
        mesaj += " XML ürünleri değişmedi. Yanlışsa Son Fiyat Artışını Geri Al kullanılabilir."
        return jsonify({"success": True, "mesaj": mesaj, "uygulanan": uygulanan, "atlanan": atlanan})
    except Exception as hata:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": f"Manuel kâr işlemi tamamlanamadı: {hata}"}), 500


# ==========================================
# BİZİMHESAP PERAKENDE SATIŞ CSV AKTARIM ROTASI
# ==========================================
@app.route("/admin/bizimhesap-aktarim-excel", methods=["GET"])
@admin_required
def bizimhesap_aktarim_excel():
    kuyruk_dosyasi = "bizimhesap_kuyruk.json"
    satirlar = []

    if os.path.exists(kuyruk_dosyasi):
        try:
            with open(kuyruk_dosyasi, "r", encoding="utf-8") as f:
                satirlar = json.load(f)
        except Exception:
            satirlar = []

    output = io.StringIO()
    writer = csv.writer(output, delimiter=";", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(["Tarih", "Belge No", "Müşteri Adı", "Telefon", "Ürün Adı", "Miktar", "Birim Fiyat", "KDV Oranı", "Açıklama"])

    if not satirlar:
        writer.writerow([
            datetime.now().strftime("%d.%m.%Y"),
            "LOT-ORNEK",
            "Örnek Alıcı",
            "05555555555",
            "Mezat Antika Lot",
            "1",
            "100.00",
            "20",
            "HAMİDOCANLI Satışı",
        ])
    else:
        for item in satirlar:
            writer.writerow([
                item.get("tarih", datetime.now().strftime("%d.%m.%Y")),
                f"LOT-{item.get('lot_no', '0')}",
                item.get("alici", "Misafir"),
                item.get("telefon", "05555555555"),
                item.get("urun_adi", "Mezat Ürünü"),
                "1",
                f"{item.get('tutar', 0):.2f}",
                "20",
                f"Lot #{item.get('lot_no', '')} Mezat Satışı",
            ])

    csv_data = output.getvalue().encode("utf-8-sig")
    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=bizimhesap_satis_aktarim.csv"},
    )


# ==========================================
# BİZİMHESAP 7/24 OTOMATİK SİPARİŞ XML MOTORU
# ==========================================
@app.route("/api/bizimhesap/siparisler.xml", methods=["GET"])
@admin_required
def bizimhesap_otomatik_xml():
    with app.app_context():
        satilanlar = Urun.query.filter(
            or_(Urun.durum == "Satıldı", Urun.durum == "satildi"),
            Urun.silindi_mi.is_(False)
        ).order_by(Urun.id.desc()).limit(100).all()

        xml_lines = [
            '<?xml version="1.0" encoding="utf-8"?>',
            '<orders>'
        ]

        for u in satilanlar:
            alici = db.session.get(Kullanici, u.kazanan_id) if u.kazanan_id else None
            alici_ad = alici.ad_soyad if alici else (u.kazanan_adi or "Misafir Alıcı")
            alici_tel = alici.telefon if alici else "05555555555"
            alici_adres = alici.adres if alici else "Adres Bilgisi Alınacak"
            alici_mail = alici.email if alici else "info@hamidocanli.com"
            fiyat = float(u.guncel_fiyat or u.acilis_fiyati or 0.0)

            xml_lines.append(f"""  <order>
    <id>{u.id}</id>
    <order_number>HLCMZT-{u.lot_no}-{u.id}</order_number>
    <date>{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</date>
    <customer>
      <name>{alici_ad}</name>
      <phone>{alici_tel}</phone>
      <email>{alici_mail}</email>
      <address>{alici_adres}</address>
    </customer>
    <items>
      <item>
        <code>LOT-{u.lot_no}</code>
        <name>{u.urun_adi}</name>
        <quantity>1</quantity>
        <price>{fiyat:.2f}</price>
        <tax_rate>20</tax_rate>
      </item>
    </items>
    <status>Approved</status>
  </order>""")

        xml_lines.append('</orders>')
        xml_icerik = "\n".join(xml_lines)
        return Response(xml_icerik, mimetype="application/xml; charset=utf-8")


# ==========================================
# BİZİMHESAP WOOCOMMERCE REST API TAM UYUMLULUK
# ==========================================
@app.route('/wp-json', methods=['GET', 'POST', 'OPTIONS'])
@app.route('/wp-json/', methods=['GET', 'POST', 'OPTIONS'])
def wc_base_index():
    return jsonify({
        "name": "HAMİDOCANLI",
        "description": "Canlı Mezat Portalı",
        "url": request.host_url.rstrip('/'),
        "home": request.host_url.rstrip('/'),
        "namespaces": ["wc/v1", "wc/v2", "wc/v3"],
        "authentication": [],
        "routes": {
            "/wp-json": {"namespace": ""},
            "/wp-json/wc/v3": {"namespace": "wc/v3"},
            "/wp-json/wc/v3/orders": {"namespace": "wc/v3"},
            "/wp-json/wc/v3/system_status": {"namespace": "wc/v3"}
        }
    }), 200


@app.route('/wp-json/wc/v3', methods=['GET', 'POST', 'OPTIONS'])
@app.route('/wp-json/wc/v3/', methods=['GET', 'POST', 'OPTIONS'])
def wc_v3_root():
    return jsonify({
        "namespace": "wc/v3",
        "routes": {
            "/wc/v3/orders": {"methods": ["GET", "POST"]},
            "/wc/v3/system_status": {"methods": ["GET"]}
        }
    }), 200


@app.route('/wp-json/wc/v3/system_status', methods=['GET', 'POST', 'OPTIONS'])
def wc_system_status():
    return jsonify({
        "environment": {
            "home_url": request.host_url.rstrip('/'),
            "site_url": request.host_url.rstrip('/'),
            "version": "8.5.0",
            "log_directory": "/tmp/",
            "log_directory_writable": True,
            "wp_version": "6.4.3",
            "wp_multisite": False,
            "wp_memory_limit": 268435456,
            "wp_debug_mode": False,
            "wp_cron": True,
            "language": "tr_TR",
            "server_info": "Apache/2.4.41",
            "php_version": "8.1.0",
            "php_post_max_size": 134217728,
            "php_max_execution_time": 300,
            "php_max_input_vars": 10000,
            "curl_version": "7.68.0",
            "suhosin_installed": False,
            "max_upload_size": 134217728,
            "mysql_version": "8.0.35",
            "mysql_version_string": "8.0.35",
            "default_timezone": "UTC",
            "fsockopen_or_curl_enabled": True,
            "soapclient_enabled": True,
            "domdocument_enabled": True,
            "gzip_enabled": True,
            "mbstring_enabled": True,
            "remote_post_successful": True,
            "remote_post_response": 200,
            "remote_get_successful": True,
            "remote_get_response": 200
        },
        "database": {"wc_database_version": "8.5.0"},
        "active_plugins": [],
        "theme": {"name": "Storefront", "version": "4.5.0"},
        "settings": {"api_enabled": True, "force_ssl": True, "currency": "TRY"},
        "security": {"secure_connection": True, "hide_errors": True}
    }), 200


@app.route('/wp-json/wc/v3/orders', methods=['GET', 'POST', 'OPTIONS'])
@admin_required
def wc_orders():
    with app.app_context():
        satilanlar = Urun.query.filter(
            or_(Urun.durum == "Satıldı", Urun.durum == "satildi"),
            Urun.silindi_mi.is_(False)
        ).order_by(Urun.id.desc()).limit(100).all()

        orders_data = []
        for urun in satilanlar:
            alici = db.session.get(Kullanici, urun.kazanan_id) if urun.kazanan_id else None
            alici_ad = alici.ad_soyad if alici else (urun.kazanan_adi or "Misafir")
            fiyat = float(urun.guncel_fiyat or urun.acilis_fiyati or 0.0)

            orders_data.append({
                "id": urun.id,
                "number": f"HLCMZT-{urun.lot_no}-{urun.id}",
                "status": "completed",
                "date_created": datetime.now().isoformat(),
                "total": str(fiyat),
                "billing": {
                    "first_name": alici_ad,
                    "last_name": "Alıcısı",
                    "email": alici.email if alici else "info@hamidocanli.com",
                    "phone": alici.telefon if alici else "05555555555",
                    "address_1": alici.adres if alici else "Balat / İstanbul",
                    "city": "İstanbul",
                    "country": "TR"
                },
                "line_items": [
                    {
                        "id": urun.id,
                        "name": urun.urun_adi,
                        "product_id": urun.id,
                        "quantity": 1,
                        "subtotal": str(fiyat),
                        "total": str(fiyat),
                        "sku": f"LOT-{urun.lot_no}"
                    }
                ]
            })

        return jsonify(orders_data), 200


# ==========================================
# SOCKET.IO HANDLERS (ODA AYRIMI)
# ==========================================
@socketio.on("connect")
def handle_connect():
    try:
        for kimlik in _izleyici_kimlikleri():
            _kimligi_bagla(request.sid, kimlik)
        izleyici_sayisini_yayinla()
    finally:
        db.session.remove()


@socketio.on("disconnect")
def handle_disconnect():
    try:
        _izleyici_sid_sil(request.sid)
        izleyici_sayisini_yayinla()
    finally:
        db.session.remove()


@socketio.on("join_admin")
def handle_join_admin():
    if session.get("is_admin"):
        join_room("admin_room")


_son_duzeltme_ani = {}


def _patron_yazi_sade(metin):
    s = str(metin or "").casefold()
    for eski, yeni in (
        ("ı", "i"), ("ş", "s"), ("ğ", "g"), ("ü", "u"), ("ö", "o"), ("ç", "c"), ("â", "a"),
    ):
        s = s.replace(eski, yeni)
    return s


def _patron_emir_turu(metin):
    s = _patron_yazi_sade(metin)
    if any(k in s for k in (
        "3 dakika", "uc dakika", "sureyi ac", "sureyi baslat",
        "sayaci baslat", "sayac baslat", "sayaci ac", "sayaci ac",
    )):
        return "sayac"
    if any(k in s for k in ("kac para", "fiyat", "ne kadar", "kactan", "kaca", "kac lir")):
        return "fiyat"
    if any(k in s for k in (
        "tanit", "bastan anlat", "bir daha anlat", "tekrar anlat", "hikaye", "ozellig",
    )):
        return "tanitim"
    return "genel"


def _sahne_urun_bilgisi(dukkan):
    oda = odalar.get(dukkan) or {}
    urun_id = oda.get("aktif_urun_id")
    urun = db.session.get(Urun, urun_id) if urun_id else None
    try:
        pey = float((oda.get("durum") or {}).get("pey") or 0)
    except (TypeError, ValueError):
        pey = 0
    acilis = float(getattr(urun, "acilis_fiyati", 0) or 0) if urun else 0
    guncel = pey if pey > 0 else acilis
    ad = (getattr(urun, "urun_adi", None) or "Eser").strip() if urun else ""
    aciklama = (getattr(urun, "tanitim_yazisi", None) or "").strip() if urun else ""
    return urun, ad, aciklama, int(round(acilis)), int(round(guncel))


def _sayaci_tetikle(dukkan):
    oda = odalar[dukkan]
    if not oda.get("aktif_urun_id"):
        return False
    with oda_kilitleri[dukkan]:
        urun = db.session.get(Urun, oda["aktif_urun_id"])
        gorev = _pazarligi_hazirla(oda, urun)
    socketio.start_background_task(dukkan_geri_sayim_gorevi, dukkan, gorev, "pazarlik")
    socketio.emit("mezat_basladi_muzik", room=dukkan)
    return True


def _patron_emrini_uygula(dukkan, metin):
    with app.app_context():
        try:
            patron_komut = _patron_papaganini_sil(metin).strip()
            if len(patron_komut) < 2:
                return
            if _diger_reji_emri_varsa_uygula(dukkan, patron_komut):
                return
            if _patron_emir_turu(patron_komut) == "sayac":
                _sayaci_tetikle(dukkan)
            _urun, ad, aciklama, acilis, guncel = _sahne_urun_bilgisi(dukkan)
            aktif_urun = {
                "baslik": ad or "Antika Eser",
                "aciklama": aciklama or "",
                "baslangic_fiyati": acilis,
                "anlik_fiyat": guncel,
            }
            try:
                yanit = _openai_metin_iste(
                    _patron_sistemi(aktif_urun, patron_komut),
                    "Canlı yayındaki izleyicilere söyleyeceğin anonsu yaz.",
                )
            except Exception as hata:
                print(f"[PATRON] {hata}")
                yanit = ""
            yanit = _patron_papaganini_sil(yanit)
            if not yanit or yanit.casefold() == patron_komut.casefold():
                return
            ahmet_usta_anons_yap(dukkan, yanit, tur="anons")
        finally:
            db.session.remove()


@socketio.on("yonetici_duzeltmesi")
def yonetici_duzeltmesi(veri):
    """Patronun emrini sahneye uygular. Söylenen cümleyi aynen okumaz."""
    try:
        if not session.get("is_admin"):
            return
        veri = veri or {}
        metin = _patron_papaganini_sil(ses_metnini_temizle(veri.get("metin")))
        if len(metin) < 2:
            return
        dukkan = dukkan_dogrula(veri.get("dukkan") or "gumus")
        anahtar = f"{dukkan}:{metin.casefold()}"
        simdi = time.time()
        if simdi - _son_duzeltme_ani.get(anahtar, 0) < 8:
            return
        _son_duzeltme_ani[anahtar] = simdi
        socketio.start_background_task(_patron_emrini_uygula, dukkan, metin)
    finally:
        db.session.remove()


def _patron_sesini_metne_cevir(yol):
    istemci = _openai_ses_istemcisi()
    if istemci is None:
        print("[PATRON SESİ] Ses anlaşılmadı, OpenAI anahtarı yok.")
        return ""
    with open(yol, "rb") as dosya:
        cevap = istemci.audio.transcriptions.create(
            model="whisper-1",
            file=dosya,
            language="tr",
        )
    return str(getattr(cevap, "text", "") or "").strip()


_PATRON_DEVRALMA = (
    "Patron sen hiç yorulma, mikrofon bende, salonu şimdi ayağa kaldırıyorum!",
    "Tamam patron, sen çayını yudumla, sahne bende, fiyatı ben ısıtıyorum!",
    "Duydum patron, sen kenara çekil, ben bu salonu bir dakikada ayaklandırırım!",
)
_patron_devir_sira = 0


def _patron_sunucuya_dondu(metin):
    s = _patron_yazi_sade(metin)
    return any(k in s for k in (
        "sunucu", "spiker", "mezatci", "kralice", "nazli", "sana soyluyorum",
        "bana bak", "sen anlat", "sen devam", "mikrofon sende", "mikrofonu al",
        "devral", "pas at", "pasliyorum", "seni dinle", "sus artik", "birak",
        "yanlis yaptin", "fiyati kacirdin", "duzelt sunucu",
    ))


def _patron_yayinina_cevap(dukkan, metin):
    global _patron_devir_sira
    temiz = ses_metnini_temizle(metin)
    if len(temiz) < 2:
        return
    if dukkan == "diger" and (diger_kapi.emir_karari(temiz) or diger_kapi.sessiz_mi()):
        socketio.emit(
            "yeni_canli_yorum",
            {
                "platform": "Patron",
                "kullanici": "Patron",
                "mesaj": temiz,
                "yorum": temiz,
                "zaman": time.strftime("%H:%M:%S"),
                "dukkan": dukkan,
            },
            room=dukkan,
        )
        _nabiz_dokun(dukkan)
        _diger_reji_emri_varsa_uygula(dukkan, temiz)
        return
    socketio.emit(
        "yeni_canli_yorum",
        {
            "platform": "Patron",
            "kullanici": "Patron",
            "mesaj": temiz,
            "yorum": temiz,
            "zaman": time.strftime("%H:%M:%S"),
            "dukkan": dukkan,
        },
        room=dukkan,
    )
    _nabiz_dokun(dukkan)
    if not _patron_sunucuya_dondu(temiz):
        return
    yanit = _PATRON_DEVRALMA[_patron_devir_sira % len(_PATRON_DEVRALMA)]
    _patron_devir_sira += 1
    ahmet_usta_anons_yap(dukkan, yanit, tur="anons")


def _reji_admin_yaz(sid, mesaj):
    paket = {"mesaj": mesaj, "zaman": time.strftime("%H:%M:%S")}
    hedef = sid or "admin_room"
    socketio.emit("reji_geri_bildirim", paket, room=hedef)


def _reji_emrini_uygula(dukkan, metin, sid=None, bildir=True):
    """Gizli reji: GPT yanıtı sohbete yazılmaz, ElevenLabs ile seslenir."""
    with app.app_context():
        try:
            komut = _patron_papaganini_sil(metin).strip()
            komut = re.sub(r"^\[PATRON GİZLİ EMRİ\]\s*", "", komut, flags=re.IGNORECASE).strip()
            if len(komut) < 2:
                _reji_admin_yaz(
                    sid,
                    "[Gizli Reji] Kayıt sessiz veya anlaşılamadı. Mikrofonu basılı tutup net konuşun, sonra bırakın.",
                )
                return
            if _diger_reji_emri_varsa_uygula(dukkan, komut, sid=sid, bildir=bildir):
                return
            if _patron_emir_turu(komut) == "sayac":
                _sayaci_tetikle(dukkan)
            _urun, ad, aciklama, acilis, guncel = _sahne_urun_bilgisi(dukkan)
            aktif_urun = {
                "baslik": ad or "Antika Eser",
                "aciklama": aciklama or "",
                "baslangic_fiyati": acilis,
                "anlik_fiyat": guncel,
            }
            try:
                yanit = _openai_metin_iste(
                    _patron_sistemi(aktif_urun, "[PATRON GİZLİ EMRİ] " + komut),
                    "Gizli reji emrini uygula. İzleyiciye söyleyeceğin anonsu yaz. Emri, patronu ve kulaklığı ağzına alma.",
                    max_tokens=220,
                    zaman_asimi=8,
                )
            except Exception as hata:
                print(f"[GIZLI REJI] {hata}")
                yanit = ""
            yanit = _patron_papaganini_sil(yanit)
            if not yanit or yanit.casefold() == komut.casefold():
                if bildir:
                    _reji_admin_yaz(
                        sid,
                        "[Gizli Reji] Komut duyuldu ama sunucu yanıtı üretilemedi. Biraz daha net tekrar deneyin.",
                    )
                return
            ahmet_ses_akisi(dukkan, yanit, tur="anons", kesinti=False, gizli=True)
            if bildir:
                _reji_admin_yaz(sid, "[Gizli Reji Komutu İletildi] " + _dukkan_etiketi(dukkan) + " " + komut)
        finally:
            db.session.remove()


def _patron_sesini_isle(dukkan, ses_b64, uzanti, gizli=True, sid=None):
    import tempfile
    yol = ""
    try:
        try:
            ham = base64.b64decode(ses_b64)
        except Exception:
            print("[PATRON SESİ] Ses anlaşılmadı, kayıt bozuk.")
            if gizli:
                _reji_admin_yaz(sid, "[Gizli Reji] Ses kaydı bozuk. Tekrar basılı tutup konuşun.")
            return
        if len(ham) < 400:
            print("[PATRON SESİ] Ses anlaşılmadı, kayıt çok kısa.")
            if gizli:
                _reji_admin_yaz(
                    sid,
                    "[Gizli Reji] Kayıt çok kısa veya sessiz. Mikrofonu basılı tutup net konuşun, sonra bırakın.",
                )
            return
        if gizli and _openai_ses_istemcisi() is None:
            _reji_admin_yaz(sid, "[Gizli Reji] Ses motoru anahtarı yok, kayıt metne çevrilemedi.")
            return
        fd, yol = tempfile.mkstemp(prefix="temp_patron_voice_", suffix="." + uzanti)
        os.close(fd)
        with open(yol, "wb") as dosya:
            dosya.write(ham)
        try:
            metin = _patron_papaganini_sil(_patron_sesini_metne_cevir(yol))
        except Exception as hata:
            print(f"[PATRON SESİ] Transkripsiyon hatası: {hata}")
            if gizli:
                _reji_admin_yaz(sid, "[Gizli Reji] Ses metne çevrilemedi. Tekrar deneyin.")
            return
        if len(metin) < 2:
            print("[PATRON SESİ] Ses anlaşılmadı, metin boş.")
            if gizli:
                _reji_admin_yaz(
                    sid,
                    "[Gizli Reji] Kayıt sessiz veya anlaşılamadı. Biraz daha uzun ve net konuşup tekrar deneyin.",
                )
            return
        print(f"[PATRON SESİ METNE ÇEVRİLDİ]: '{metin}'")
        hedefler = dukkan if isinstance(dukkan, (list, tuple)) else [dukkan]
        if gizli:
            for kod in hedefler:
                socketio.start_background_task(
                    _reji_emrini_uygula, kod, metin, sid, len(hedefler) == 1,
                )
            if len(hedefler) > 1:
                _reji_admin_yaz(sid, "[Gizli Reji] Tüm dükkanlara iletildi: " + metin)
            return
        for kod in hedefler:
            socketio.start_background_task(_patron_emrini_uygula, kod, metin)
    except Exception as hata:
        print(f"[PATRON SESİ] Ses anlaşılmadı: {hata}")
        if gizli:
            _reji_admin_yaz(sid, "[Gizli Reji] Ses işlenemedi. Tekrar deneyin.")
    finally:
        if yol and os.path.exists(yol):
            try:
                os.remove(yol)
            except OSError:
                pass


def _reji_ses_komutunu_al(veri):
    if not session.get("is_admin"):
        print("[PATRON SESİ] Yönetici oturumu yok, ses işlenmedi.")
        _reji_admin_yaz(request.sid, "[Gizli Reji] Yönetici oturumu yok. Panele yeniden girin.")
        return
    veri = veri or {}
    ses = str(veri.get("audio") or "")
    if not ses or len(ses) > 8000000:
        print("[PATRON SESİ] Ses anlaşılmadı, paket boş.")
        _reji_admin_yaz(
            request.sid,
            "[Gizli Reji] Kayıt boş veya çok kısa. Mikrofonu basılı tutup net konuşun, sonra bırakın.",
        )
        return
    mime = str(veri.get("mime") or "audio/webm")
    uzanti = "wav" if "wav" in mime else "webm"
    hedefler = _reji_hedef_listesi(veri.get("room") or veri.get("dukkan") or "gumus")
    gizli = bool(veri.get("gizli", True))
    socketio.start_background_task(
        _patron_sesini_isle, hedefler, ses, uzanti, gizli, request.sid,
    )


@socketio.on("reji_ses_komutu")
def reji_ses_komutu(veri):
    """Gizli reji bas-konuş: Whisper, sonra gizli GPT anonsu."""
    try:
        _reji_ses_komutunu_al(veri)
    finally:
        db.session.remove()


@socketio.on("patron_ses_komut")
def patron_ses_komut(veri):
    """Bas-konuş kaydını Türkçe metne çevirir ve emri sahneye uygular."""
    try:
        _reji_ses_komutunu_al(veri)
    finally:
        db.session.remove()


@socketio.on("patron_yayin_metni")
def patron_yayin_metni(veri):
    """Patron yayındayken söz izleyiciye düşer. Sunucu yalnız hitap, eleştiri veya pasta cevap verir."""
    try:
        if not session.get("is_admin"):
            return
        veri = veri or {}
        metin = ses_metnini_temizle(veri.get("metin"))
        if len(metin) < 2:
            return
        for dukkan in _reji_hedef_listesi(veri.get("dukkan") or veri.get("room") or "gumus"):
            _patron_yayinina_cevap(dukkan, metin)
    finally:
        db.session.remove()


@socketio.on("moderator_ses_parcasi")
def moderator_ses_parcasi(veri):
    """Moderatörün canlı mikrofon parçasını odadaki izleyicilere iletir."""
    try:
        if not session.get("is_admin"):
            return
        veri = veri or {}
        parca = str(veri.get("parca") or "")
        if not parca or len(parca) > 400000:
            return
        try:
            sira = int(veri.get("seq") if veri.get("seq") is not None else (veri.get("sira") or 0))
        except (TypeError, ValueError):
            sira = 0
        try:
            ornek_hizi = int(veri.get("rate") or 16000)
        except (TypeError, ValueError):
            ornek_hizi = 16000
        if ornek_hizi < 8000 or ornek_hizi > 48000:
            ornek_hizi = 16000
        mime = str(veri.get("mime") or "audio/webm;codecs=opus")[:80]
        for dukkan in diger_kapi.hedeflerden_digeri_cikar(
            _reji_hedef_listesi(veri.get("dukkan") or veri.get("room") or "gumus")
        ):
            _iki_odayi(
                "izleyici_moderator_sesi",
                {
                    "dukkan": dukkan,
                    "parca": parca,
                    "mime": mime,
                    "rate": ornek_hizi,
                    "seq": sira,
                    "sira": sira,
                },
                dukkan,
            )
    finally:
        db.session.remove()


@socketio.on("admin_voice_broadcast")
def admin_voice_broadcast(veri):
    """Bas-konuş kaydını yalnız hedef dükkan odasına yollar."""
    try:
        veri = veri or {}
        ses = str(veri.get("audio") or "")
        if not ses or len(ses) > 8000000:
            return
        if not session.get("is_admin"):
            print("[MIC SOKET] Yönetici oturumu yok, ses iletilmedi.")
            return
        hedefler = diger_kapi.hedeflerden_digeri_cikar(
            _reji_hedef_listesi(veri.get("dukkan") or veri.get("room") or "gumus")
        )
        for dukkan in hedefler:
            _iki_odayi(
                "play_admin_audio_blob",
                {"audio": ses, "dukkan": dukkan, "mime": veri.get("mime") or ""},
                dukkan,
            )
        print("[MIC SOKET] Yönetici sesi dükkan odasına iletildi.")
    finally:
        db.session.remove()


@socketio.on("admin_voice_chunk")
def admin_voice_chunk(veri):
    """Yönetici mikrofon parçasını yalnız hedef dükkan odasına yollar."""
    try:
        if not session.get("is_admin"):
            return
        veri = veri or {}
        parca = veri.get("parca") or veri.get("chunk") or veri.get("data") or ""
        if isinstance(parca, bytes):
            parca = base64.b64encode(parca).decode("ascii")
        parca = str(parca or "")
        if not parca or len(parca) > 400000:
            return
        try:
            sira = int(veri.get("seq") or 0)
        except (TypeError, ValueError):
            sira = 0
        hedefler = diger_kapi.hedeflerden_digeri_cikar(
            _reji_hedef_listesi(veri.get("dukkan") or veri.get("room") or "gumus")
        )
        for dukkan in hedefler:
            _iki_odayi(
                "play_admin_voice",
                {
                    "parca": parca,
                    "mime": str(veri.get("mime") or "audio/webm;codecs=opus")[:80],
                    "seq": sira,
                    "dukkan": dukkan,
                },
                dukkan,
            )
    finally:
        db.session.remove()


@socketio.on("admin_voice_end")
def admin_voice_end(veri=None):
    try:
        if not session.get("is_admin"):
            return
        veri = veri or {}
        hedefler = _reji_hedef_listesi(veri.get("dukkan") or veri.get("room") or "gumus")
        for dukkan in hedefler:
            _iki_odayi("play_admin_voice", {"bitti": True, "dukkan": dukkan}, dukkan)
    finally:
        db.session.remove()


def _sahne_durumu_paketi(dukkan):
    """Odadaki canlı lotu, görseli, peyi ve sayaç aşamasını tek pakette toplar."""
    oda = odalar.get(dukkan) or {}
    durum = oda.get("durum") or {}
    asama = _sahne_asamasi(oda)
    try:
        ham = int(oda.get("sayac_kalan") or 0)
    except (TypeError, ValueError):
        ham = 0
    if ham < 0:
        ham = 0
    if asama == "pazarlik":
        toplam = 180
    elif asama == "karar":
        toplam = 60
    else:
        toplam = 0
    aktif = None
    urun_id = oda.get("aktif_urun_id")
    try:
        if urun_id:
            urun = db.session.get(Urun, urun_id)
            if urun and not urun.silindi_mi:
                aktif = urun.to_dict()
    finally:
        _oturumu_birak()
    gorseller = (aktif or {}).get("fotograflar") or []
    return {
        "dukkan": dukkan,
        "aktif_urun": aktif,
        "aktif_urun_id": urun_id,
        "pey": durum.get("pey") or 0,
        "kazanan": durum.get("kazanan") or "Yok",
        "kazanan_id": durum.get("kazanan_id"),
        "acilis_fiyati": (aktif or {}).get("fiyat") or 0,
        "gorsel": gorseller[0] if gorseller else ((aktif or {}).get("video") or ""),
        "kalan": ham,
        "kalan_sure": ham,
        "ham_kalan": ham,
        "toplam": toplam,
        "asama": asama,
        "durum": durum.get("durum") or "Bekliyor",
        "sayac_aktif": bool(oda.get("sayac_aktif")),
        "sayac_gorunsun": bool(oda.get("sayac_aktif")),
    }


def _katilana_sahneyi_ver(dukkan):
    """Sayfayı yeni açan izleyiciye sahnedeki ürünü ve sayacı tek olayla verir."""
    emit("sahne_durumu", _sahne_durumu_paketi(dukkan), to=request.sid)


@socketio.on("join_dukkan")
def handle_join_dukkan(data):
    try:
        veri = data or {}
        dukkan = dukkan_dogrula(veri.get("dukkan", "diger"))
        if veri.get("dinle"):
            if session.get("is_admin") and dukkan == "diger":
                join_room(dukkan)
            return
        ad = str(veri.get("isim") or "").strip()[:40] or "Misafir"
        for kimlik in _izleyici_kimlikleri(veri):
            _kimligi_bagla(request.sid, kimlik)
        izleyici_adlari[request.sid] = ad
        sokete_kullanici_bagla(request.sid, veri.get("kullanici_id"))
        try:
            kayit_no = int(veri.get("kullanici_id")) if veri.get("kullanici_id") not in (None, "", "null") else None
        except (TypeError, ValueError):
            kayit_no = None
        _sahne_izleyicisi_yaz(request.sid, dukkan, ad, kayit_no)
        join_room(dukkan)
        if dukkan == "diger" and not session.get("is_admin"):
            if diger_kapi.dokun(
                request.sid,
                veri.get("oturum"),
                veri.get("nesil"),
                ad,
                kayit_no,
            ):
                _diger_izleyici_duyur()
        izleyici_sayisini_yayinla()
        if dukkan == "diger":
            sayi, isimler = diger_kapi.anlik()
        else:
            sayi, isimler = _dukkan_izleyici_ozeti(dukkan)
        emit(
            "izleyici_sayisi_guncelle",
            {
                "dukkan": dukkan,
                "sayi": sayi,
                "isimler": isimler,
            },
        )
        _katilana_sahneyi_ver(dukkan)
        if dukkan == "diger":
            emit("diger_mikrofon_durum", _diger_mikrofon_paketi(), to=request.sid)
            emit("diger_spiker_durum", _diger_spiker_paketi(), to=request.sid)
    finally:
        db.session.remove()


@socketio.on("leave_dukkan")
def handle_leave_dukkan(data):
    ham = str((data or {}).get("dukkan") or "").strip().lower()
    dukkan = dukkan_dogrula(ham or "gumus")
    leave_room(dukkan)
    if ham == "diger" and diger_kapi.sid_dusur(request.sid):
        _diger_izleyici_duyur()
    with _ozel_kilit:
        if _sid_dukkan.get(request.sid) == dukkan:
            _sid_dukkan.pop(request.sid, None)
            (_dukkan_izleyici.get(dukkan) or {}).pop(request.sid, None)
    _ozel_odayi_kapat(request.sid)
    izleyici_sayisini_yayinla()


@socketio.on("diger_izleyici_nabiz")
def diger_izleyici_nabiz(veri):
    """Yalnızca diger odası. Yönetici ve diğer dükkanlar sayaca yazılmaz."""
    try:
        if session.get("is_admin"):
            return
        veri = veri or {}
        if str(veri.get("dukkan") or "").strip().lower() != "diger":
            return
        ad = str(veri.get("isim") or "").strip()[:40] or "Misafir"
        try:
            kayit_no = int(veri.get("kullanici_id")) if veri.get("kullanici_id") not in (None, "", "null") else None
        except (TypeError, ValueError):
            kayit_no = None
        if diger_kapi.dokun(request.sid, veri.get("oturum"), veri.get("nesil"), ad, kayit_no):
            _diger_izleyici_duyur()
    finally:
        db.session.remove()


@socketio.on("diger_izleyici_ayril")
def diger_izleyici_ayril_olayi(veri):
    try:
        if session.get("is_admin"):
            return
        veri = veri or {}
        if str(veri.get("dukkan") or "").strip().lower() != "diger":
            return
        if diger_kapi.ayril(veri.get("oturum"), veri.get("nesil")):
            _diger_izleyici_duyur()
    finally:
        db.session.remove()


def _diger_mikrofon_paketi():
    kapali = bool(diger_kapi.mic_kapali_mi())
    return {
        "dukkan": "diger",
        "mic_kapali": kapali,
        "sus": bool(diger_kapi.canli_ses_kesik_mi()),
    }


def _diger_mikrofon_duyur():
    socketio.emit("diger_mikrofon_durum", _diger_mikrofon_paketi(), room="diger")


@socketio.on("diger_spiker_anahtar")
def diger_spiker_anahtar(veri):
    """Yalnız diger odasının spikerini elle açar veya kapatır."""
    try:
        if not session.get("is_admin"):
            return
        veri = veri or {}
        if str(veri.get("dukkan") or "").strip().lower() != "diger":
            return
        if bool(veri.get("kapali")):
            _diger_spiker_sessizlestir()
        else:
            diger_kapi.ac()
        _diger_spiker_durumunu_duyur()
    finally:
        db.session.remove()


@socketio.on("diger_mikrofon_durum")
def diger_mikrofon_durum(veri):
    """Ses açık/kapalı anahtarı. Yalnız diger odasının canlı mikrofonunu keser."""
    try:
        if not session.get("is_admin"):
            return
        veri = veri or {}
        if str(veri.get("dukkan") or "").strip().lower() != "diger":
            return
        diger_kapi.mic_kapat(bool(veri.get("mic_kapali")))
        _diger_mikrofon_duyur()
    finally:
        db.session.remove()


@socketio.on("diger_reji_mikrofon_mute")
def diger_reji_mikrofon_mute(veri):
    """Bas-konuş basılıyken yalnız diger odasına giden patron sesini keser."""
    try:
        if not session.get("is_admin"):
            return
        veri = veri or {}
        if str(veri.get("dukkan") or "").strip().lower() != "diger":
            return
        diger_kapi.mikrofon_kis(bool(veri.get("mute")))
        _diger_mikrofon_duyur()
    finally:
        db.session.remove()


@app.route("/api/diger/izleyici-ayril", methods=["POST"])
def diger_izleyici_ayril_http():
    if session.get("is_admin"):
        return ("", 204)
    veri = request.get_json(silent=True) or {}
    if str(veri.get("dukkan") or "").strip().lower() != "diger":
        return ("", 204)
    if diger_kapi.ayril(veri.get("oturum"), veri.get("nesil")):
        _diger_izleyici_duyur()
    return ("", 204)


_ozel_kilit = threading.Lock()
_dukkan_izleyici = {}
_sid_dukkan = {}
_ozel_davet = {}
_ozel_oda = {}


def _sahne_izleyicisi_yaz(sid, dukkan, ad, kullanici_id):
    with _ozel_kilit:
        eski = _sid_dukkan.get(sid)
        if eski and eski != dukkan:
            (_dukkan_izleyici.get(eski) or {}).pop(sid, None)
        _sid_dukkan[sid] = dukkan
        _dukkan_izleyici.setdefault(dukkan, {})[sid] = {
            "ad": str(ad or "Misafir")[:40],
            "kullanici_id": kullanici_id,
        }


def _ozel_odayi_kapat(sid):
    kapanan = []
    with _ozel_kilit:
        for oda_id, oda in list(_ozel_oda.items()):
            if sid in oda.get("uyeler", ()):
                kapanan.append((oda_id, set(oda["uyeler"])))
                _ozel_oda.pop(oda_id, None)
        for davet_id, davet in list(_ozel_davet.items()):
            if sid in (davet.get("kimden"), davet.get("kime")):
                _ozel_davet.pop(davet_id, None)
    for oda_id, uyeler in kapanan:
        for diger in uyeler:
            if diger == sid:
                continue
            socketio.emit(
                "ozel_sohbet_kapandi",
                {"oda_id": oda_id, "mesaj": "Karşı taraf sahneden ayrıldı."},
                room=diger,
            )


def _sahne_izleyicisi_sil(sid):
    with _ozel_kilit:
        dukkan = _sid_dukkan.pop(sid, None)
        if dukkan:
            (_dukkan_izleyici.get(dukkan) or {}).pop(sid, None)
    _ozel_odayi_kapat(sid)


@socketio.on("ozel_sohbet_liste")
def ozel_sohbet_liste(veri=None):
    dukkan = _sid_dukkan.get(request.sid) or dukkan_dogrula((veri or {}).get("dukkan"))
    with _ozel_kilit:
        kayitlar = [
            {"sid": sid, "ad": (bilgi.get("ad") or "İzleyici")}
            for sid, bilgi in (_dukkan_izleyici.get(dukkan) or {}).items()
            if sid != request.sid
        ]
    emit("ozel_sohbet_liste", {"dukkan": dukkan, "izleyiciler": kayitlar})


@socketio.on("ozel_sohbet_davet")
def ozel_sohbet_davet(veri):
    hedef = str((veri or {}).get("hedef_sid") or "")
    ben = request.sid
    with _ozel_kilit:
        dukkan = _sid_dukkan.get(ben)
        if not dukkan or _sid_dukkan.get(hedef) != dukkan or hedef == ben:
            emit("ozel_sohbet_hata", {"mesaj": "Bu izleyici artık bu sahnede değil."})
            return
        davet_id = uuid.uuid4().hex[:12]
        _ozel_davet[davet_id] = {"kimden": ben, "kime": hedef, "dukkan": dukkan}
        ad = (_dukkan_izleyici.get(dukkan) or {}).get(ben, {}).get("ad") or "İzleyici"
    socketio.emit(
        "ozel_sohbet_davet",
        {"davet_id": davet_id, "ad": ad},
        room=hedef,
    )
    emit("ozel_sohbet_bilgi", {"mesaj": "Sohbet daveti gönderildi."})


@socketio.on("ozel_sohbet_yanit")
def ozel_sohbet_yanit(veri):
    davet_id = str((veri or {}).get("davet_id") or "")
    with _ozel_kilit:
        davet = _ozel_davet.get(davet_id)
        if not davet or davet.get("kime") != request.sid:
            return
        _ozel_davet.pop(davet_id, None)
        if not (veri or {}).get("kabul"):
            kimden = davet["kimden"]
            socketio.emit("ozel_sohbet_bilgi", {"mesaj": "Sohbet daveti reddedildi."}, room=kimden)
            return
        if _sid_dukkan.get(davet["kimden"]) != davet["dukkan"] or _sid_dukkan.get(davet["kime"]) != davet["dukkan"]:
            emit("ozel_sohbet_hata", {"mesaj": "Davet artık geçerli değil."})
            return
        oda_id = uuid.uuid4().hex[:12]
        _ozel_oda[oda_id] = {"uyeler": {davet["kimden"], davet["kime"]}, "dukkan": davet["dukkan"]}
        dukkan = davet["dukkan"]
        ad_kimden = (_dukkan_izleyici.get(dukkan) or {}).get(davet["kimden"], {}).get("ad") or "İzleyici"
        ad_kime = (_dukkan_izleyici.get(dukkan) or {}).get(davet["kime"], {}).get("ad") or "İzleyici"
        kimden = davet["kimden"]
        kime = davet["kime"]
    socketio.emit("ozel_sohbet_acildi", {"oda_id": oda_id, "karsi_ad": ad_kime}, room=kimden)
    socketio.emit("ozel_sohbet_acildi", {"oda_id": oda_id, "karsi_ad": ad_kimden}, room=kime)


@socketio.on("ozel_sohbet_mesaj")
def ozel_sohbet_mesaj(veri):
    oda_id = str((veri or {}).get("oda_id") or "")
    metin = str((veri or {}).get("metin") or "").strip()[:500]
    if not metin:
        return
    if metin_uygunsuz_mu(metin):
        emit("ozel_sohbet_hata", {"mesaj": "Mesaj iletilemedi."})
        return
    with _ozel_kilit:
        oda = _ozel_oda.get(oda_id)
        if not oda or request.sid not in oda.get("uyeler", ()):
            return
        dukkan = oda.get("dukkan") or _sid_dukkan.get(request.sid)
        ad = (_dukkan_izleyici.get(dukkan) or {}).get(request.sid, {}).get("ad") or "İzleyici"
        uyeler = set(oda["uyeler"])
    for sid in uyeler:
        socketio.emit(
            "ozel_sohbet_mesaj",
            {
                "oda_id": oda_id,
                "ad": ad,
                "metin": metin,
                "benim": sid == request.sid,
            },
            room=sid,
        )


@socketio.on("anons_bitti")
def anons_bitti(veri):
    """Satış ve zafer anonsu bittiğinde otonom geçiş beklemesini çözer."""
    try:
        veri = veri or {}
        if str(veri.get("tur") or "") not in ("satis", "zafer"):
            return
        dukkan = dukkan_dogrula(veri.get("dukkan") or "gumus")
        _satis_tebrik_bitti(dukkan)
    finally:
        db.session.remove()


@socketio.on("ahmet_ses_iste")
def ahmet_ses_iste(veri):
    """Yönetici serbest metin okutur. İzleyici yalnız sahnedeki ürünün tanıtımını dinler."""
    try:
        veri = veri or {}
        dukkan = dukkan_dogrula(veri.get("dukkan") or "gumus")
        oda = odalar.get(dukkan) or {}
        durum = (oda.get("durum") or {}).get("durum")
        if not oda.get("aktif_urun_id") or durum in ("bosta", "Satıldı", "Pas"):
            return
        if session.get("is_admin"):
            metin = str(veri.get("metin") or "").strip()
        else:
            urun = db.session.get(Urun, oda.get("aktif_urun_id"))
            metin = str(getattr(urun, "tanitim_yazisi", "") or "").strip()
        if metin:
            ahmet_ses_akisi(dukkan, metin, tur="tanitim", kesinti=False)
    finally:
        db.session.remove()


@socketio.on('admin_sesli_komut')
def handle_admin_sesli_komut(data):
    if not session.get("is_admin"):
        return
    dukkan = data.get('dukkan', 'gumus')
    metin = data.get('metin', '').strip()
    if metin:
        ahmet_usta_anons_yap(dukkan, metin)


def _kayit_tarih_yaz(kayit):
    tarih = getattr(kayit, "tarih", None)
    if not tarih:
        return "-"
    try:
        return tarih.strftime("%d.%m.%Y %H:%M")
    except Exception:
        return str(tarih)


@app.route("/elestiri-gonder", methods=["POST"])
def elestiri_gonder():
    veri = request.json or {}
    mesaj = (veri.get("mesaj") or "").strip()
    if len(mesaj) < 3:
        return jsonify({"success": False, "mesaj": "Eleştiri metni çok kısa."})
    try:
        kullanici = db.session.get(Kullanici, int(veri.get("musteri_id") or 0))
    except Exception:
        kullanici = None
    if not kullanici or kullanici.silindi_mi or not bool(getattr(kullanici, "is_verified", False)):
        return jsonify({
            "success": False,
            "kayit_gerekli": True,
            "mesaj": "Görüş bildirmek için giriş yapmalısınız",
        })
    if kullanici_banli_mi(kullanici):
        return jsonify({"success": False, "ban": True, "mesaj": BAN_MESAJI})
    if metin_uygunsuz_mu(mesaj):
        kullaniciyi_otomatik_banla(kullanici)
        return jsonify({
            "success": False,
            "ban": True,
            "mesaj": "Uygunsuz davranış sebebiyle otomatik engellendi",
        })

    hedef = (veri.get("hedef") or "Mezat").strip()
    if hedef not in ("Ürün", "Satıcı", "Mezat"):
        hedef = "Mezat"
    dukkan = dukkan_dogrula(veri.get("dukkan", "gumus"))
    musteri = (veri.get("musteri") or "Misafir").strip()[:100]

    kayit = Elestiri(
        musteri_adi=musteri,
        hedef=hedef,
        mesaj=mesaj[:2000],
        durum="Yeni",
        ip_adresi=get_client_ip(),
        dukkan_kodu=dukkan,
    )
    db.session.add(kayit)
    db.session.commit()

    paket = {
        "id": kayit.id,
        "kaynak": "elestiri",
        "tarih": _kayit_tarih_yaz(kayit),
        "musteri_adi": kayit.musteri_adi,
        "tur": "Eleştiri",
        "konu": kayit.hedef,
        "mesaj": kayit.mesaj,
        "ip": kayit.ip_adresi or "-",
        "durum": kayit.durum,
        "dukkan": dukkan,
    }
    socketio.emit("yeni_elestiri", paket, room="admin_room")
    return jsonify({"success": True, "mesaj": "Eleştiriniz yönetici arşivine iletildi."})


@app.route("/sikayet-oneri-listele", methods=["GET"])
@admin_required
def sikayet_oneri_listele():
    satirlar = []
    for kayit in SikayetOneri.query.order_by(SikayetOneri.id.desc()).limit(80).all():
        satirlar.append({
            "id": kayit.id,
            "kaynak": "sikayet",
            "tarih": _kayit_tarih_yaz(kayit),
            "musteri_adi": kayit.musteri_adi or "Misafir",
            "tur": kayit.tur or "Görüş",
            "konu": kayit.konu or "-",
            "mesaj": kayit.mesaj or "",
            "ip": kayit.ip_adresi or "-",
            "durum": kayit.durum or "Yeni",
        })
    for kayit in Elestiri.query.order_by(Elestiri.id.desc()).limit(80).all():
        satirlar.append({
            "id": kayit.id,
            "kaynak": "elestiri",
            "tarih": _kayit_tarih_yaz(kayit),
            "musteri_adi": kayit.musteri_adi or "Misafir",
            "tur": "Eleştiri",
            "konu": kayit.hedef or "Mezat",
            "mesaj": kayit.mesaj or "",
            "ip": kayit.ip_adresi or "-",
            "durum": kayit.durum or "Yeni",
        })
    return jsonify(satirlar)


@app.route("/sikayet-oneri-sil", methods=["POST"])
@admin_required
def sikayet_oneri_sil():
    veri = request.json or {}
    kaynak = veri.get("kaynak") or "sikayet"
    try:
        kayit_id = int(veri.get("id"))
    except (TypeError, ValueError):
        return jsonify({"success": False, "mesaj": "Kayıt bulunamadı."})
    model = Elestiri if kaynak == "elestiri" else SikayetOneri
    kayit = db.session.get(model, kayit_id)
    if not kayit:
        return jsonify({"success": False, "mesaj": "Kayıt bulunamadı."})
    db.session.delete(kayit)
    db.session.commit()
    return jsonify({"success": True})


@app.route("/itiraz-duzelt-bildir", methods=["POST"])
@admin_required
def itiraz_duzelt_bildir():
    veri = request.json or {}
    kaynak = veri.get("kaynak") or "sikayet"
    try:
        kayit_id = int(veri.get("id"))
    except (TypeError, ValueError):
        return jsonify({"success": False, "mesaj": "Kayıt bulunamadı."})
    model = Elestiri if kaynak == "elestiri" else SikayetOneri
    kayit = db.session.get(model, kayit_id)
    if not kayit:
        return jsonify({"success": False, "mesaj": "Kayıt bulunamadı."})
    kayit.durum = "Düzeltildi"
    db.session.commit()
    return jsonify({"success": True})


aktif_izleyiciler = set()
izleyici_adlari = {}
_izleyici_kilit = threading.Lock()
_sid_kimlikler = {}
_kimlik_sid = {}
_sid_zaman = {}


def _diger_canli_sahneyi_birak():
    """Özel yayın kapanınca yalnız geçici canlı ürünü sahneden indirir."""
    dukkan = "diger"
    oda = odalar.get(dukkan)
    if oda is None or not oda.get("aktif_urun_id"):
        return
    urun = db.session.get(Urun, oda.get("aktif_urun_id"))
    try:
        from diger_canli_sahne import kaynak_mi
    except Exception:
        return
    if not kaynak_mi(urun):
        return
    with oda_kilitleri[dukkan]:
        oda["sayac_aktif"] = False
        oda["sayac_gorev_id"] = int(oda.get("sayac_gorev_id") or 0) + 1
        oda["durum"]["pey"] = 0
        oda["durum"]["kazanan"] = "Yok"
        oda["durum"]["kazanan_id"] = None
        oda["aktif_urun_id"] = None
        _gizli_pazarligi_kapat(oda)
    _sahneyi_bosa_al(dukkan, "bekleme")


def sahneyi_herkese_yayinla(dukkan, urun_paket, pey_paket=None, yeni_urun=False):
    """Sahne değişimini ilgili dükkân odasına bir kez duyurur."""
    oda = odalar.get(dukkan)
    if oda is not None and urun_paket:
        oda.pop("son_satis", None)
    yayin = dict(urun_paket) if urun_paket else urun_paket
    if yayin:
        yayin["dukkan"] = dukkan
        yayin["sahne_dukkan"] = dukkan
    if yeni_urun:
        _sahne_sesini_kes(dukkan)
        socketio.emit(
            "yeni_urun_sahneye_alindi",
            {"dukkan": dukkan, "urun_id": (yayin or {}).get("id")},
            room=dukkan,
        )
    socketio.emit("yeni_sahne_urunu", yayin, room=dukkan)
    if yayin:
        socketio.emit("yeni_sahne_urunu", yayin, room="admin_room")
    if pey_paket:
        _pey_duyur(dukkan, pey_paket)
    _dukkan_canli_yayinla()


def _sahne_anlik_yayinla(dukkan):
    """Tek ürün sahneye alındıktan sonra ürün, görsel, pey ve sayacı aynı pakette yollar."""
    try:
        paket = _sahne_durumu_paketi(dukkan)
    except Exception as hata:
        print(f"[SAHNE] anlik durum: {hata}", flush=True)
        return
    _iki_odayi("sahne_durumu", paket, dukkan)


def _diger_izleyici_duyur():
    """Yalnızca diger odasının sayaç ve isim listesini yayınlar."""
    sayi, isimler = diger_kapi.anlik()
    socketio.emit(
        "izleyici_sayisi_guncelle",
        {"dukkan": "diger", "sayi": sayi, "isimler": isimler},
        room="diger",
    )


def _diger_spiker_paketi():
    return {"dukkan": "diger", "sessiz": bool(diger_kapi.sessiz_mi())}


def _diger_spiker_durumunu_duyur():
    paket = _diger_spiker_paketi()
    socketio.emit("diger_spiker_durum", paket, room="diger")
    socketio.emit("diger_spiker_durum", paket, room="admin_room")


def _diger_spiker_sessizlestir():
    """Kuyruktaki yorum/pey anonslarını bırakır. Sayaç, satış ve sahne olayına ses_kes göndermez."""
    diger_kapi.sustur()
    with _ses_kuyruk_kilit:
        kayit = _ses_kuyruk.get("diger")
        if not kayit:
            return
        kayit["ogeler"] = [
            oge for oge in (kayit.get("ogeler") or [])
            if str(oge.get("tur") or "") in ("satis", "zafer", "sahne", "yeni_urun") or oge.get("susturma_as")
        ]


def _diger_reji_emri_varsa_uygula(dukkan, metin, sid=None, bildir=False):
    """Yalnızca diger. Diğer dükkanlarda False döner ve eski reji akışı sürer."""
    if dukkan != "diger":
        return False
    karar = diger_kapi.emir_karari(metin)
    if karar == "sus":
        _diger_spiker_sessizlestir()
        ahmet_ses_akisi(
            "diger",
            diger_kapi.ONAY_CUMLESI,
            tur="anons",
            kesinti=False,
            susturma_as=True,
        )
        if bildir:
            _reji_admin_yaz(sid, "[Gizli Reji] Spiker durdu: " + diger_kapi.ONAY_CUMLESI)
        _diger_spiker_durumunu_duyur()
        return True
    if karar == "devam":
        diger_kapi.ac()
        if bildir:
            _reji_admin_yaz(sid, "[Gizli Reji] Spiker devam ediyor.")
        _diger_spiker_durumunu_duyur()
        return True
    if diger_kapi.sessiz_mi():
        if bildir:
            _reji_admin_yaz(
                sid,
                "[Gizli Reji] Spiker sessiz. Devam için: devam et, devral veya sahne sende.",
            )
        return True
    return False


def _cerez_kimligi():
    try:
        cerez = request.cookies.get(app.config.get("SESSION_COOKIE_NAME", "session"))
    except Exception:
        cerez = ""
    cerez = str(cerez or "").strip()
    if not cerez:
        return ""
    return "c:" + hashlib.sha256(cerez.encode("utf-8")).hexdigest()[:40]


def _ip_parmak_izi():
    try:
        iletilen = request.headers.get("X-Forwarded-For", "")
        ip = iletilen.split(",")[0].strip() if iletilen else str(request.remote_addr or "")
        ua = str(request.headers.get("User-Agent", "") or "")[:120]
    except Exception:
        return ""
    if not ip and not ua:
        return ""
    return "ip:" + hashlib.sha256((ip + "|" + ua).encode("utf-8")).hexdigest()[:40]


def _izleyici_kimlikleri(veri=None):
    """Aynı tarayıcı, oturum veya çerez yenilemede tek kimlik kalsın."""
    veri = veri or {}
    kimlikler = []
    for alan in ("visitor_id", "session_id", "oturum"):
        gelen = str(veri.get(alan) or "").strip()
        if gelen and gelen.lower() not in ("null", "undefined"):
            kimlikler.append("v:" + gelen[:80])
    cerez = _cerez_kimligi()
    if cerez:
        kimlikler.append(cerez)
    if not kimlikler:
        parmak = _ip_parmak_izi()
        if parmak:
            kimlikler.append(parmak)
    return kimlikler


def _dukkan_izleyici_ozeti(kod):
    with _ozel_kilit:
        kayitlar = list((_dukkan_izleyici.get(kod) or {}).values())
    isimler = []
    for bilgi in kayitlar:
        ad = str((bilgi or {}).get("ad") or "").strip()
        if ad and ad not in isimler:
            isimler.append(ad)
    return len(kayitlar), isimler


def _diger_sid_devret(eski, yeni):
    if not eski or not yeni or eski == yeni:
        return
    with diger_kapi._kilit:
        anahtar = diger_kapi._sid_oturum.pop(eski, None)
        if not anahtar:
            return
        kayit = diger_kapi._oturumlar.get(anahtar)
        if not kayit or kayit.get("sid") not in (None, eski):
            return
        kayit["sid"] = yeni
        kayit["nabiz"] = time.time()
        diger_kapi._sid_oturum[yeni] = anahtar


def _izleyici_sid_listeden_cikar(sid):
    aktif_izleyiciler.discard(sid)
    izleyici_adlari.pop(sid, None)
    _sid_zaman.pop(sid, None)
    for kimlik in _sid_kimlikler.pop(sid, set()):
        if _kimlik_sid.get(kimlik) == sid:
            _kimlik_sid.pop(kimlik, None)


def _sahne_sid_devret(eski, yeni):
    with _ozel_kilit:
        dukkan = _sid_dukkan.get(eski)
        bilgi = None
        if dukkan:
            bilgi = (_dukkan_izleyici.get(dukkan) or {}).pop(eski, None)
            _sid_dukkan.pop(eski, None)
        if dukkan and bilgi is not None and yeni not in _sid_dukkan:
            _sid_dukkan[yeni] = dukkan
            _dukkan_izleyici.setdefault(dukkan, {})[yeni] = bilgi
        elif dukkan and bilgi is not None:
            (_dukkan_izleyici.get(dukkan) or {}).pop(eski, None)
    if not dukkan:
        return
    try:
        leave_room(dukkan, sid=eski)
    except Exception:
        pass
    if bilgi is not None and _sid_dukkan.get(yeni) == dukkan:
        try:
            join_room(dukkan, sid=yeni)
        except Exception:
            pass


def _izleyici_sid_sil(sid, yerine=None):
    """Kopan veya yenilenen sid'i sayaçtan ve dükkan odasından düşür."""
    if not sid:
        return
    with _izleyici_kilit:
        if yerine and yerine != sid:
            ad = izleyici_adlari.get(sid)
            if ad and yerine not in izleyici_adlari:
                izleyici_adlari[yerine] = ad
        _izleyici_sid_listeden_cikar(sid)
    if yerine and yerine != sid:
        _diger_sid_devret(sid, yerine)
        _sahne_sid_devret(sid, yerine)
        _ozel_odayi_kapat(sid)
        soketten_kullanici_kopar(sid)
        return
    with _ozel_kilit:
        dukkan = _sid_dukkan.get(sid)
    if dukkan:
        try:
            leave_room(dukkan, sid=sid)
        except Exception:
            pass
    _sahne_izleyicisi_sil(sid)
    try:
        diger_kapi.sid_dusur(sid)
    except Exception:
        pass
    soketten_kullanici_kopar(sid)


def _kimligi_bagla(sid, kimlik):
    if not sid or not kimlik:
        return
    with _izleyici_kilit:
        eski = _kimlik_sid.get(kimlik)
    if eski and eski != sid:
        _izleyici_sid_sil(eski, yerine=sid)
    with _izleyici_kilit:
        _sid_kimlikler.setdefault(sid, set()).add(kimlik)
        _kimlik_sid[kimlik] = sid
        aktif_izleyiciler.add(sid)
        _sid_zaman.setdefault(sid, time.time())


def _sid_bagli_mi(sid):
    try:
        return bool(socketio.server.manager.is_connected(sid, "/"))
    except Exception:
        return True


def _hayalet_sidleri_temizle():
    """Kopmuş ama sözlükte kalmış sid kayıtlarını gerçek soket oturumlarıyla sil."""
    simdi = time.time()
    with _izleyici_kilit:
        aday = [
            sid for sid, an in list(_sid_zaman.items())
            if simdi - float(an or 0) >= 8
        ]
    silinen = False
    for sid in aday:
        if _sid_bagli_mi(sid):
            continue
        _izleyici_sid_sil(sid)
        silinen = True
    with _ozel_kilit:
        yetimler = [
            sid
            for kayitlar in _dukkan_izleyici.values()
            for sid in list(kayitlar)
        ]
    for sid in yetimler:
        with _izleyici_kilit:
            an = _sid_zaman.get(sid)
        if an is not None and simdi - float(an) < 8:
            continue
        if _sid_bagli_mi(sid):
            continue
        _izleyici_sid_sil(sid)
        silinen = True
    return silinen


def _izleyici_hayalet_dongusu():
    while True:
        try:
            if _hayalet_sidleri_temizle():
                izleyici_sayisini_yayinla()
        except Exception as hata:
            print(f"[IZLEYICI] hayalet temizlik atlandi: {hata}", flush=True)
        socketio.sleep(5)


def izleyici_sayisini_yayinla():
    for kod in DUKKANLAR:
        if kod == "diger":
            sayi, isimler = diger_kapi.anlik()
        else:
            sayi, isimler = _dukkan_izleyici_ozeti(kod)
        socketio.emit(
            "izleyici_sayisi_guncelle",
            {"dukkan": kod, "sayi": sayi, "isimler": isimler},
            room=kod,
        )


_veritabani_onarim_kilit = threading.Lock()
_veritabani_onarim_basladi = False


def veritabani_onarimini_bir_kez_baslat():
    """Port açıldıktan sonra bir kez. Hata uygulamayı durdurmaz."""
    global _veritabani_onarim_basladi
    with _veritabani_onarim_kilit:
        if _veritabani_onarim_basladi:
            return
        _veritabani_onarim_basladi = True

    def _calistir():
        try:
            veritabani_tablolari_onar()
        except Exception as hata:
            print(f"[BOOT] veritabani onarimi tamamlanamadi: {hata}", flush=True)

    print("[BOOT] veritabani onarimi zamanlandi", flush=True)
    socketio.start_background_task(_calistir)


def _eski_bellek_kayitlarini_sil():
    """10 dakikadan eski hız limiti, yorum ve düzeltme kayıtlarını düşürür."""
    esik = time.time() - 600
    bos = []
    for anahtar, kova in list(_rate_kovalar.items()):
        if isinstance(kova, collections.deque):
            while kova and kova[0] <= esik:
                kova.popleft()
            if not kova:
                bos.append(anahtar)
        elif isinstance(kova, (int, float)) and kova <= esik:
            bos.append(anahtar)
    for anahtar in bos:
        _rate_kovalar.pop(anahtar, None)
    for anahtar, an in list(_son_duzeltme_ani.items()):
        if isinstance(an, (int, float)) and an <= esik:
            _son_duzeltme_ani.pop(anahtar, None)
    try:
        import canli_yayin_havuzu as havuz
        havuz.bellek_kovalarini_temizle(600)
    except Exception as hata:
        print(f"[BELLEK] yorum kovalari atlandi: {hata}", flush=True)


def _bellek_temizleme_dongusu():
    while True:
        try:
            _eski_bellek_kayitlarini_sil()
        except Exception as hata:
            print(f"[BELLEK] temizlik atlandi: {hata}", flush=True)
        socketio.sleep(60)


def _arkaplan_agir_baslangic():
    """Port açıldıktan sonra: onarım, pazaryeri şeması, XML senkronu ve ses hazırlığı."""
    print("[BOOT] gecikmeli baslangic calisiyor", flush=True)
    try:
        socketio.start_background_task(_bellek_temizleme_dongusu)
        socketio.start_background_task(_izleyici_hayalet_dongusu)
        socketio.start_background_task(
            diger_kapi.temizlik_dongusu, socketio.sleep, _diger_izleyici_duyur,
        )
        veritabani_onarimini_bir_kez_baslat()
        if _pazaryeri_semasi is not None:
            print("[BOOT] pazaryeri tablolari", flush=True)
            try:
                _pazaryeri_semasi(app, db)
            except Exception as hata:
                print(f"[BOOT] pazaryeri semasi atlandi: {hata}", flush=True)
        print("[BOOT] otonom gozcu", flush=True)
        socketio.start_background_task(_otonom_gozcusu)
    except Exception as hata:
        print(f"[BOOT] gecikmeli baslangic atlandi: {hata}", flush=True)
    try:
        print("[BOOT] xml senkron zamanlayicisi", flush=True)
        xml_stok_zamanlayiciyi_baslat()
    except Exception as hata:
        print(f"[BOOT] xml senkron atlandi: {hata}", flush=True)
    if getattr(Config, "ELEVENLABS_API_KEY", ""):
        print(f"Canlı ses akışı hazır: ElevenLabs {Config.ELEVENLABS_MODEL_ID}.")
    elif getattr(Config, "OPENAI_API_KEY", ""):
        print(f"Canlı ses akışı hazır: OpenAI {Config.OPENAI_TTS_VOICE}.")
    else:
        print("[SES] ElevenLabs ve OpenAI anahtarı yok; Edge TTS yedek.")


_gecikmeli_baslangic_kuruldu = False
_pazaryeri_semasi = None


def _gecikmeli_baslangici_kur():
    """Import greenlet'inde uyumaz. Hub döngüsü portu açtıktan 8 sn sonra çalışır."""
    global _gecikmeli_baslangic_kuruldu
    if _gecikmeli_baslangic_kuruldu:
        return
    _gecikmeli_baslangic_kuruldu = True
    import gevent
    gevent.spawn_later(8, _arkaplan_agir_baslangic)
    print("[BOOT] agir baslangic 8sn sonraya birakildi", flush=True)


# ==========================================
# PAZARYERİ VE TEDARİKÇİ MODÜLÜ BAĞLANTISI
# ==========================================
print("[BOOT] pazaryeri modulu", flush=True)
try:
    from pazaryeri import init_pazaryeri, pazaryeri_bp, pazaryeri_semasini_hazirla
    _pazaryeri_semasi = pazaryeri_semasini_hazirla
    init_pazaryeri(app, db, admin_required)
    app.register_blueprint(pazaryeri_bp, url_prefix="/admin/pazaryeri")
    print("[BOOT] pazaryeri rotalari hazir", flush=True)
except Exception as hata:
    print(f"[BOOT] pazaryeri atlandi: {hata}", flush=True)

def _canli_xml_sahneleri():
    """XML çıktısına eklenecek, sahnede duran ürünlerin dükkan ve başlıkları."""
    sahneler = []
    try:
        for kod, oda in list(odalar.items()):
            urun_id = (oda or {}).get("aktif_urun_id")
            if not urun_id:
                continue
            urun = db.session.get(Urun, urun_id)
            if urun is None or getattr(urun, "silindi_mi", False):
                continue
            sahneler.append(
                {
                    "dukkan": str(getattr(urun, "dukkan_kodu", None) or kod or ""),
                    "baslik": str(getattr(urun, "urun_adi", "") or ""),
                    "lot": getattr(urun, "lot_no", "") or "",
                }
            )
    except Exception as hata:
        print(f"[XML] sahne okunamadi: {hata}", flush=True)
        try:
            db.session.rollback()
        except Exception:
            pass
        return []
    finally:
        try:
            db.session.remove()
        except Exception:
            pass
    return sahneler


def _kendi_xml_canli_bagla():
    """Katalog XML yanıtına aktif sahne alanlarını mevcut etiketleri bozmadan ekler."""
    hedef = None
    for ad, fn in list(app.view_functions.items()):
        if ad.endswith("_kendi_xml") or getattr(fn, "__name__", "") == "_kendi_xml":
            hedef = ad
            break
    if not hedef:
        print("[BOOT] kendi-xml canli alan atlandi", flush=True)
        return
    orijinal = app.view_functions[hedef]
    if getattr(orijinal, "_canli_zengin", False):
        return

    def kendi_xml_canli(*args, **kwargs):
        yanit = orijinal(*args, **kwargs)
        try:
            from canli_yayin_havuzu import xml_ciktisina_canli_ekle

            mime = str(getattr(yanit, "mimetype", "") or "")
            if yanit is None or "xml" not in mime or not hasattr(yanit, "get_data"):
                return yanit
            govde = yanit.get_data(as_text=True)
            yeni = xml_ciktisina_canli_ekle(govde, _canli_xml_sahneleri())
            if yeni != govde:
                yanit.set_data(yeni)
        except Exception as hata:
            print(f"[XML] canli alan atlandi: {hata}", flush=True)
        return yanit

    kendi_xml_canli._canli_zengin = True
    kendi_xml_canli.__name__ = "kendi_xml_canli"
    app.view_functions[hedef] = kendi_xml_canli


print("[BOOT] katalog havuzu", flush=True)
try:
    from katalog_havuzu import katalog_havuzu_bagla
    katalog_havuzu_bagla(
        app,
        admin_required,
        _studyo_gorsel_analiz,
        _xml_dukkan_siniflandir,
        DUKKANLAR,
    )
    _kendi_xml_canli_bagla()
    print("[BOOT] katalog havuzu hazir", flush=True)
except Exception as hata:
    print(f"[BOOT] katalog havuzu atlandi: {hata}", flush=True)

_canli_yayin_modulu = None


def _canli_yayin_rotalarini_kaydet():
    """Durum ve kontrol uçları import anında kaydolur. bagla() bu çağrıda çalışmaz."""
    global _canli_yayin_modulu
    print("[BOOT] canli yayin rotalari", flush=True)
    try:
        import canli_yayin_havuzu as modul

        _canli_yayin_modulu = modul

        @app.route("/api/canli-yayin/durum", methods=["GET"])
        def api_canli_yayin_durum():
            return _canli_yayin_modulu.durum_yaniti()

        @app.route("/api/canli-yayin/kontrol", methods=["POST"])
        @admin_required
        def api_canli_yayin_kontrol():
            yanit = _canli_yayin_modulu.kontrol_yaniti()
            try:
                gelen = request.get_json(silent=True) or {}
                islem = str(gelen.get("islem") or "").strip().lower()
                if islem in ("baslat", "ac", "start", "durdur", "kapat", "stop"):
                    govde = yanit.get_json(silent=True) if hasattr(yanit, "get_json") else None
                    if isinstance(govde, dict) and govde.get("success"):
                        durum_payload = {
                            "aktif": bool(govde.get("aktif")),
                            "aktif_dukkan": govde.get("aktif_dukkan") or "",
                            "dukkan_adi": govde.get("dukkan_adi") or "",
                            "yayin_basligi": govde.get("yayin_basligi") or "",
                            "yayin_url": govde.get("yayin_url") or "",
                            "platformlar": govde.get("platformlar") or {},
                            "baslangic_zamani": govde.get("baslangic_zamani") or "",
                            "dinleyiciler": govde.get("dinleyiciler") or {},
                            "push_public_key": govde.get("push_public_key") or "",
                        }
                        socketio.emit("aktif_canli_yayin", durum_payload, namespace="/")
                        if islem in ("durdur", "kapat", "stop"):
                            _diger_canli_sahneyi_birak()
            except Exception as hata:
                print(f"[CANLI YAYIN] global soket yayini: {hata}", flush=True)
            return yanit

        @app.route("/api/canli-yayin/webhook-yorum", methods=["POST"])
        def api_canli_yayin_webhook_yorum():
            return _canli_yayin_modulu.webhook_yorum_yaniti()

        @app.route("/api/canli-havuz/meta-webhook", methods=["GET", "POST"])
        def api_canli_havuz_meta_webhook():
            return _canli_yayin_modulu.meta_webhook_yaniti()

        @app.route("/api/canli-yayin/push-abone", methods=["POST"])
        def api_canli_yayin_push_abone():
            return _canli_yayin_modulu.push_abone_yaniti()

        @app.route("/api/canli-yayin/reji-platform", methods=["POST"])
        @admin_required
        def api_canli_yayin_reji_platform():
            return _canli_yayin_modulu.reji_platform_yaniti()

        print("[BOOT] canli yayin rotalari hazir", flush=True)
    except Exception as hata:
        print(f"[BOOT] canli yayin rotalari atlandi: {hata}", flush=True)


_canli_yayin_rotalarini_kaydet()


print("[BOOT] kamera sinyal", flush=True)
try:
    from kamera_sinyal import bagla as _kamera_sinyal_bagla

    _kamera_sinyal_bagla(socketio, lambda: bool(session.get("is_admin")))
    print("[BOOT] kamera sinyal hazir", flush=True)
except Exception as hata:
    print(f"[BOOT] kamera sinyal atlandi: {hata}", flush=True)

print("[BOOT] tedarikci ve sosyal rotalar", flush=True)
try:
    from tedarikci_havuzu import tedarikci_bp

    app.register_blueprint(tedarikci_bp)
    print("[BOOT] tedarikci hazir", flush=True)
except Exception as hata:
    print(f"[BOOT] tedarikci atlandi: {hata}", flush=True)

try:
    app.register_blueprint(__import__("sosyal_kopru_havuzu").bp)
    print("[BOOT] sosyal kopru hazir", flush=True)
except Exception as hata:
    print(f"[BOOT] sosyal kopru atlandi: {hata}", flush=True)

try:
    app.register_blueprint(__import__("sosyal_orkestrator").bp)
    print("[BOOT] sosyal orkestrator hazir", flush=True)
except Exception as hata:
    print(f"[BOOT] sosyal orkestrator atlandi: {hata}", flush=True)

print("[BOOT] kampanya duyuru", flush=True)
try:
    from kampanya_duyuru import bagla as _kampanya_duyuru_bagla

    _kampanya_duyuru_bagla(app)
    print("[BOOT] kampanya duyuru hazir", flush=True)
except Exception as hata:
    print(f"[BOOT] kampanya duyuru atlandi: {hata}", flush=True)

print("[BOOT] fanus yarisi", flush=True)
try:
    from fanus_yarisi import bagla as _fanus_yarisi_bagla

    _fanus_yarisi_bagla(app, db, socketio, dukkan_dogrula)
    print("[BOOT] fanus yarisi hazir", flush=True)
except Exception as hata:
    print(f"[BOOT] fanus yarisi atlandi: {hata}", flush=True)


def _boot_canli_yayin_bagla():
    """Ağ, Redis ve veritabanı yükü import'u bekletmez."""
    if _canli_yayin_modulu is None:
        return
    try:
        _canli_yayin_modulu.bagla(
            app=app,
            db=db,
            socketio=socketio,
            dukkanlar=DUKKANLAR,
            dukkan_dogrula=dukkan_dogrula,
            tutar_coz=turkce_tutar_coz,
            odalar=odalar,
            oda_kilitleri=oda_kilitleri,
            urun_model=Urun,
            teklif_model=Teklif,
            pey_kabul=_pey_kabul_mu,
            pey_duyur=_pey_duyur,
            gizli_esik=_gizli_esige_vardi,
            erken_sat=_pazarlik_erken_sat,
            nabiz=_nabiz_dokun,
            iki_oda=_iki_odayi,
            sicak_soguk=ahmet_sicak_soguk_seslendir,
            pey_ses=ahmet_pey_reaksiyonunu_seslendir,
            acilis_tabani=_acilis_tabani,
            kopru_kabul=_kopru_kabul,
            otonom_pas=diger_otonom_pas_gec,
        )
        print("[BOOT] canli yayin baglandi", flush=True)
    except Exception as hata:
        print(f"[BOOT] canli yayin baglantisi atlandi: {hata}", flush=True)


if __name__ == "__main__" or "gunicorn" in sys.modules:
    _gecikmeli_baslangici_kur()
    import gevent as _gevent_boot

    _gevent_boot.spawn_later(3, _boot_canli_yayin_bagla)
    print("[BOOT] canli yayin baglantisi 3sn sonraya birakildi", flush=True)
print("[BOOT] import bitti, gunicorn portu acabilir", flush=True)

# ==========================================
# SUNUCUYU BAŞLATMA
# ==========================================
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    print(f"🚀 HAMİDOCANLI Çok Dükkanlı Mezat Portalı http://127.0.0.1:{port} adresinde başlatılıyor...")
    socketio.run(app, host="0.0.0.0", port=port, debug=True, use_reloader=False)

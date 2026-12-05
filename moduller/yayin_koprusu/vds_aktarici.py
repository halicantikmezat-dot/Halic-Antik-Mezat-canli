"""VDS (94.102.2.52) FFmpeg aktarım API'si ve Render-izole bağımsız VDS dağıtıcı servisi.

- Render üzerinde HİÇBİR FFmpeg alt süreci başlatılmaz (SIGKILL/OOM izolasyonu).
- Render yeniden başlasa veya ulaşılamaz olsa bile VDS üzerindeki aktif yayın kesilmez.
- Instagram 1500 karaktere kadar yayın anahtarları ve birleşik `rtmps://.../rtmp/KEY` adresleri
  `-tls_verify 0` ile eksiksiz aktarılır.
"""

import base64
import hmac
import json
import os
import re
import signal
import socket
import subprocess
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import requests
from flask import Blueprint, jsonify, request, session

from moduller.sosyal_havuz import durum_deposu as D
from moduller.sosyal_havuz import yayin_hedefleri as YH

vds_bp = Blueprint("vds_aktarici", __name__)

VDS_IP = os.environ.get("VDS_IP", "94.102.2.52")
VDS_RTMP_KAYNAK = os.environ.get("VDS_RTMP_KAYNAK", "rtmp://127.0.0.1:1935/live/yayin")
VDS_GLOBAL_RTMP = os.environ.get("VDS_GLOBAL_RTMP", f"rtmp://{VDS_IP}:1935/live/yayin")
VDS_INGEST_PORT = int(os.environ.get("VDS_INGEST_PORT", "8090") or 8090)
VDS_INGEST_HTTP_URL = (
    os.environ.get("VDS_INGEST_HTTP_URL") or f"http://{VDS_IP}:{VDS_INGEST_PORT}/ingest/parca"
).strip()
VDS_INGEST_DURDUR_URL = (
    os.environ.get("VDS_INGEST_DURDUR_URL") or f"http://{VDS_IP}:{VDS_INGEST_PORT}/ingest/durdur"
).strip()
_VDS_HTTP_OTURUM = requests.Session()


def _ortam_sayi(ad, varsayilan):
    try:
        return float(os.environ.get(ad) or varsayilan)
    except (TypeError, ValueError):
        return float(varsayilan)


VDS_INGEST_SAGLIK_URL = (
    os.environ.get("VDS_INGEST_SAGLIK_URL") or VDS_INGEST_HTTP_URL.rsplit("/ingest/", 1)[0] + "/ingest/saglik"
).strip()
# Opsiyonel: yerel RTMP sunucusunun (MediaMTX) API adresi. Boşsa kaynak denetimi yapılmaz (eski davranış).
# Örn: http://127.0.0.1:9997/v3/paths/get/live/yayin
VDS_KAYNAK_DURUM_URL = (os.environ.get("VDS_KAYNAK_DURUM_URL") or "").strip()
VDS_LOG_KLASOR = (
    os.environ.get("VDS_LOG_KLASOR")
    or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "instance", "vds_log")
)
VDS_LOG_AZAMI_BAYT = int(_ortam_sayi("VDS_LOG_AZAMI_BAYT", 2 * 1024 * 1024))
VDS_PASIF_TOLERANS_SN = _ortam_sayi("VDS_PASIF_TOLERANS_SN", 20)  # Render yeniden başlarken anlık "pasif" cevabına karşı
VDS_BACKOFF_ILK_SN = _ortam_sayi("VDS_BACKOFF_ILK_SN", 2)
VDS_BACKOFF_TAVAN_SN = _ortam_sayi("VDS_BACKOFF_TAVAN_SN", 120)
VDS_KARARLI_SN = _ortam_sayi("VDS_KARARLI_SN", 60)  # bu kadar çalışıp düşen hedefte hata sayacı sıfırlanır
# PC-direkt hedefler (ör. "tiktok,instagram"): VDS bu hedefleri açmaz, PC köprüsü doğrudan basar.
_PC_DIREKT_HEDEFLER = {
    x.strip().lower() for x in (os.environ.get("VDS_PC_DIREKT_HEDEFLER") or "").split(",") if x.strip()
}

# Dağıtım döngüsünün anlık özeti (aynı süreçteki ingest sağlık uç noktası okur).
_DAGITIM_DURUM = {
    "pasif": False,
    "hedef_sayisi": 0,
    "calisan": 0,
    "hatali": 0,
    "kaynak_canli": None,
    "guncelleme": 0.0,
    "hedef_durum": {},
}


def _surec_oldur(proc, sure=3.0, senkron=False):
    """terminate -> sure içinde çıkmazsa kill -> wait. Varsayılan arka planda çalışır (çağıranı bloklamaz)."""
    if proc is None:
        return
    try:
        if proc.poll() is not None:
            return
    except Exception:
        return
    try:
        proc.terminate()
    except Exception:
        pass

    def _bekle():
        try:
            proc.wait(timeout=sure)
        except subprocess.TimeoutExpired:
            try:
                proc.kill()
            except Exception:
                pass
            try:
                proc.wait(timeout=2)
            except Exception:
                pass
        except Exception:
            pass

    if senkron:
        _bekle()
    else:
        threading.Thread(target=_bekle, name="vds-kapat", daemon=True).start()


def _url_maskele(url):
    metin = str(url or "")
    if "://" not in metin:
        return "***"
    taban = metin.rstrip("/").rpartition("/")[0]
    return f"{taban}/***"


def _stderr_toplayici(proc, kod, hedef_url, halka):
    """ffmpeg stderr'ini boşaltır (pipe dolup süreci kilitlemesin), yayın anahtarını maskeler,
    son satırları halkada tutar ve boyut sınırlı log dosyasına yazar."""
    anahtar = str(hedef_url).rstrip("/").rsplit("/", 1)[-1]
    maske = _url_maskele(hedef_url)
    dosya = None
    yazilan = 0
    try:
        os.makedirs(VDS_LOG_KLASOR, exist_ok=True)
        yol = os.path.join(VDS_LOG_KLASOR, re.sub(r"[^A-Za-z0-9_.-]", "_", str(kod))[:60] + ".log")
        boyut = os.path.getsize(yol) if os.path.exists(yol) else 0
        dosya = open(yol, "w" if boyut > VDS_LOG_AZAMI_BAYT else "a", encoding="utf-8", errors="replace")
    except Exception:
        dosya = None
    try:
        for ham in iter(proc.stderr.readline, b""):
            satir = ham.decode("utf-8", "replace").strip()
            if not satir:
                continue
            satir = satir.replace(str(hedef_url), maske)
            if len(anahtar) >= 8:
                satir = satir.replace(anahtar, "***")
            satir = satir[:300]
            halka.append(satir)
            if dosya is not None and yazilan < VDS_LOG_AZAMI_BAYT:
                try:
                    dosya.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} [{kod}] {satir}\n")
                    dosya.flush()
                    yazilan += len(satir) + 30
                except Exception:
                    dosya = None
    except Exception:
        pass
    finally:
        for nesne in (dosya, proc.stderr):
            try:
                if nesne is not None:
                    nesne.close()
            except Exception:
                pass


def _pc_direkt_mi(kod, hedef):
    """PC'nin doğrudan bastığı hedefler VDS dağıtımında atlanır (esnek PC destekli akış)."""
    if isinstance(hedef, dict) and (hedef.get("pc_direkt") or str(hedef.get("dagitim") or "").lower() == "pc"):
        return True
    if not _PC_DIREKT_HEDEFLER:
        return False
    adaylar = {str(kod).lower()}
    if isinstance(hedef, dict):
        adaylar.update(str(hedef.get(a) or "").lower() for a in ("id", "platform", "ad"))
    return bool(adaylar & _PC_DIREKT_HEDEFLER)


def _tcp_acik(host, port, sure=0.5):
    try:
        with socket.create_connection((host, int(port)), timeout=sure):
            return True
    except Exception:
        return False


def _kaynak_canli_mi():
    """Yerel RTMP kaynağında yayın var mı? True/False; belirlenemezse None (None => engelleme yapılmaz)."""
    if not VDS_KAYNAK_DURUM_URL:
        return None
    try:
        yanit = requests.get(VDS_KAYNAK_DURUM_URL, timeout=(0.5, 1.0))
        if yanit.status_code == 404:
            return False
        if yanit.status_code != 200:
            return None
        veri = yanit.json()
        if isinstance(veri, dict) and "ready" in veri:
            return bool(veri.get("ready"))
        return None
    except Exception:
        return None


def _bellek_ozeti():
    """Linux /proc üzerinden bellek özeti; ölçülemezse alanlar None (hata fırlatmaz)."""
    sonuc = {"toplam_mb": None, "musait_mb": None, "kullanim_yuzde": None, "surec_rss_mb": None, "yuk_1dk": None}
    try:
        deger = {}
        with open("/proc/meminfo", "r", encoding="ascii", errors="ignore") as f:
            for satir in f.read().splitlines()[:60]:
                ad, _, geri = satir.partition(":")
                parcalar = geri.split()
                if parcalar:
                    deger[ad.strip()] = int(parcalar[0])
        toplam = deger["MemTotal"]
        musait = deger.get("MemAvailable", deger.get("MemFree", 0))
        sonuc["toplam_mb"] = toplam // 1024
        sonuc["musait_mb"] = musait // 1024
        sonuc["kullanim_yuzde"] = round(100.0 * (toplam - musait) / toplam, 1)
    except Exception:
        pass
    try:
        with open("/proc/self/status", "r", encoding="ascii", errors="ignore") as f:
            for satir in f:
                if satir.startswith("VmRSS:"):
                    sonuc["surec_rss_mb"] = int(satir.split()[1]) // 1024
                    break
    except Exception:
        pass
    try:
        sonuc["yuk_1dk"] = round(os.getloadavg()[0], 2)
    except Exception:
        pass
    return sonuc


def _saglik_paketi(ingest_durum=None):
    """VDS üzerinde gerçek sağlık ölçümü: RTMP portu, ingest ffmpeg, dağıtım süreçleri, bellek. Asla istisna fırlatmaz."""
    ingest_durum = ingest_durum or {}
    try:
        proc = ingest_durum.get("proc")
        ingest_calisiyor = bool(proc is not None and proc.poll() is None)
        ayrik = urlparse(VDS_RTMP_KAYNAK)
        rtmp_acik = _tcp_acik(ayrik.hostname or "127.0.0.1", ayrik.port or 1935)
        kaynak = _kaynak_canli_mi()
        bellek = _bellek_ozeti()
        dagitim = {k: v for k, v in _DAGITIM_DURUM.items() if k != "hedef_durum"}
        sorunlar = []
        if not rtmp_acik:
            sorunlar.append("rtmp_kapali")
        if bellek.get("kullanim_yuzde") is not None and bellek["kullanim_yuzde"] >= 90:
            sorunlar.append("bellek_yuksek")
        if dagitim["hedef_sayisi"] and dagitim["hatali"] >= dagitim["hedef_sayisi"]:
            sorunlar.append("tum_hedefler_hatali")
        return {
            "saglik": "dusuk" if sorunlar else "iyi",
            "sorunlar": sorunlar,
            "rtmp_acik": rtmp_acik,
            "kaynak_canli": kaynak,
            "ingest_ffmpeg": ingest_calisiyor,
            "ingest_mime": ingest_durum.get("mime") or "",
            "ingest_son_hata": str(ingest_durum.get("son_hata") or "")[:200],
            "ingest_yas_sn": int(time.time() - ingest_durum["basla"]) if ingest_calisiyor and ingest_durum.get("basla") else 0,
            "dagitim": dagitim,
            "bellek": bellek,
        }
    except Exception as hata:
        return {"saglik": "dusuk", "sorunlar": ["olcum_hatasi"], "hata": str(hata)[:200]}


_SAGLIK_ONBELLEK = {"zaman": 0.0, "veri": None}


def _vds_saglik_olc():
    """Render tarafı: VDS ingest sağlık uç noktasını kısa zaman aşımıyla sorgular (5 sn önbellek, asla bloklamaz/fırlatmaz)."""
    simdi = time.monotonic()
    onbellek = _SAGLIK_ONBELLEK["veri"]
    if onbellek is not None and simdi - _SAGLIK_ONBELLEK["zaman"] < 5.0:
        return onbellek
    sonuc = {"erisilebilir": False, "saglik": "yok", "hata": "", "vds": {}}
    try:
        yanit = _VDS_HTTP_OTURUM.get(VDS_INGEST_SAGLIK_URL, headers=_vds_istek_basliklari(), timeout=(1.0, 1.5))
        if yanit.status_code == 200:
            veri = yanit.json()
            sonuc.update({
                "erisilebilir": True,
                "saglik": str(veri.get("saglik") or "bilinmiyor"),  # eski VDS sürümü bu alanı döndürmez
                "vds": veri if isinstance(veri, dict) else {},
            })
        else:
            sonuc["hata"] = f"VDS sağlık uç noktası HTTP {yanit.status_code} döndürdü."
    except requests.exceptions.RequestException as hata:
        sonuc["hata"] = f"VDS'e ({VDS_IP}:{VDS_INGEST_PORT}) erişilemedi: {type(hata).__name__}"
    except Exception as hata:
        sonuc["hata"] = f"VDS sağlık ölçümü başarısız: {str(hata)[:120]}"
    _SAGLIK_ONBELLEK["zaman"] = simdi
    _SAGLIK_ONBELLEK["veri"] = sonuc
    return sonuc


def _vds_yetkili_mi():
    if session.get("is_admin") is True and session.get("admin_2fa_ok") is True:
        return True
    beklenen = [
        (os.environ.get(ad) or "").strip()
        for ad in ("VDS_SYNC_TOKEN", "ENTEGRASYON_TOKEN", "MEZAT_API_KEY")
        if (os.environ.get(ad) or "").strip()
    ]
    if not beklenen:
        return False
    gelenler = [
        (request.headers.get(h) or "").strip()
        for h in ("X-Vds-Token", "X-Entegrasyon-Token", "X-Mezat-Key")
        if (request.headers.get(h) or "").strip()
    ]
    auth = (request.headers.get("Authorization") or "").strip()
    if auth.lower().startswith("bearer "):
        gelenler.append(auth[7:].strip())
    param_tok = (request.args.get("token") or "").strip()
    if param_tok:
        gelenler.append(param_tok)
    for g in gelenler:
        for b in beklenen:
            if len(g) == len(b) and hmac.compare_digest(g, b):
                return True
    return False


def _hedef_adresi(hedef):
    if not isinstance(hedef, dict):
        return ""
    return str(
        hedef.get("hedef_url") or hedef.get("url") or hedef.get("rtmp_birlesik") or ""
    ).strip()


def _birlesik_rtmp_url(url, anahtar):
    temiz_url, temiz_anahtar = YH._url_ve_anahtar_ayikla(url, anahtar)
    if not temiz_url or not temiz_anahtar:
        return ""
    return YH._hedef_url({"rtmp_url": temiz_url, "stream_key": temiz_anahtar})


def _tum_aktif_vds_hedefleri():
    """Hem yayin_hedefleri hem D.BELLEK['kanallar'] hem de Restream ayarları üzerinden birleşik VDS listesi üretir."""
    sonuc = YH.vds_icin_hedefler(yalniz_dahil=True)
    mevcut_adresler = {_hedef_adresi(h) for h in sonuc if _hedef_adresi(h)}

    with D.KILIT:
        kanallar = dict(D.BELLEK.get("kanallar") or {})
        restream_url = str(D.BELLEK.get("restream_rtmp_url") or "").strip()
        restream_key = str(D.BELLEK.get("restream_stream_key") or "").strip()

    for kod, veri in list(kanallar.items()):
        birlesik = ""
        ad = str(kod)
        if isinstance(veri, dict):
            if not veri.get("dahil"):
                continue
            ad = str(veri.get("ad") or kod)
            birlesik = _birlesik_rtmp_url(
                veri.get("yayin_url") or veri.get("rtmp_url") or "",
                veri.get("yayin_anahtari") or veri.get("stream_key") or "",
            )
        elif isinstance(veri, str) and veri.strip().lower().startswith(("rtmp://", "rtmps://")):
            birlesik = _birlesik_rtmp_url(veri.strip(), "")
        if not birlesik or birlesik in mevcut_adresler:
            continue
        mevcut_adresler.add(birlesik)
        tls_yok = birlesik.lower().startswith("rtmps://") or kod == "instagram"
        sonuc.append(
            {
                "id": kod,
                "platform": kod,
                "ad": ad,
                "hedef_url": birlesik,
                "url": birlesik,
                "rtmp_birlesik": birlesik,
                "tls_verify": not tls_yok,
                "ffmpeg_args": (["-tls_verify", "0"] if tls_yok else []) + ["-c", "copy", "-f", "flv", birlesik],
            }
        )

    restream_hedef = D.restream_hedef(restream_url, restream_key)
    if restream_hedef and restream_hedef not in mevcut_adresler:
        mevcut_adresler.add(restream_hedef)
        tls_yok = restream_hedef.lower().startswith("rtmps://")
        sonuc.append(
            {
                "id": "restream",
                "platform": "restream",
                "ad": "Restream",
                "rtmp_url": restream_url,
                "stream_key": restream_key,
                "hedef_url": restream_hedef,
                "url": restream_hedef,
                "rtmp_birlesik": restream_hedef,
                "tls_verify": not tls_yok,
                "ffmpeg_args": (["-tls_verify", "0"] if tls_yok else []) + ["-c", "copy", "-f", "flv", restream_hedef],
            }
        )
    return sonuc


@vds_bp.route("/api/vds/saglik", methods=["GET"])
def vds_saglik():
    olcum = _vds_saglik_olc()
    govde = {
        "success": bool(olcum["erisilebilir"]),
        "vds_ip": VDS_IP,
        "kaynak_rtmp": VDS_RTMP_KAYNAK,
        "global_rtmp": VDS_GLOBAL_RTMP,
        "render_ffmpeg": False,
        "izole": True,
        "erisilebilir": bool(olcum["erisilebilir"]),
        "saglik": olcum["saglik"],
    }
    if not olcum["erisilebilir"]:
        govde["hata"] = olcum["hata"]
    if _vds_yetkili_mi():
        govde["vds"] = olcum["vds"]
    return jsonify(govde), (200 if olcum["erisilebilir"] else 503)


@vds_bp.route("/api/vds/hedefler", methods=["GET"])
@vds_bp.route("/api/yayin/vds-hedefler", methods=["GET"])
def vds_hedefler_get():
    if not _vds_yetkili_mi():
        return jsonify({"success": False, "mesaj": "Yetkisiz erişim."}), 403
    hedefler = _tum_aktif_vds_hedefleri()
    with D.KILIT:
        aktif_dukkan = str(D.BELLEK.get("aktif_dukkan") or "")
    return jsonify({
        "success": True,
        "aktif": bool(aktif_dukkan),
        "aktif_dukkan": aktif_dukkan,
        "vds_ip": VDS_IP,
        "kaynak_rtmp": VDS_RTMP_KAYNAK,
        "global_rtmp": VDS_GLOBAL_RTMP,
        "render_ffmpeg": False,
        "hedefler": hedefler,
    })


@vds_bp.route("/api/vds/durum", methods=["POST"])
@vds_bp.route("/api/yayin/vds-durum", methods=["POST"])
def vds_durum_post():
    if not _vds_yetkili_mi():
        return jsonify({"success": False, "mesaj": "Yetkisiz erişim."}), 403
    veri = request.get_json(silent=True) or {}
    if isinstance(veri.get("hedefler"), dict):
        durum_haritasi = {}
        for kod, bilgi in veri["hedefler"].items():
            if isinstance(bilgi, dict):
                aktif = bool(bilgi.get("calisiyor") or bilgi.get("aktif"))
                hata = str(bilgi.get("hata") or "")
                durum = str(bilgi.get("durum") or ("yayinda" if aktif else ("hata" if hata else "pasif")))
                durum_haritasi[kod] = {"aktif": aktif, "durum": durum, "hata": hata}
        if durum_haritasi:
            YH.vds_durum_guncelle(durum_haritasi)
    elif veri.get("platform"):
        kod = str(veri.get("platform"))
        aktif = bool(veri.get("calisiyor") or veri.get("aktif"))
        hata = str(veri.get("hata") or "")
        durum = str(veri.get("durum") or ("yayinda" if aktif else ("hata" if hata else "pasif")))
        YH.vds_durum_guncelle({kod: {"aktif": aktif, "durum": durum, "hata": hata}})
    return jsonify({"success": True})


def _vds_istek_basliklari():
    token = (
        os.environ.get("VDS_SYNC_TOKEN")
        or os.environ.get("ENTEGRASYON_TOKEN")
        or os.environ.get("MEZAT_API_KEY")
        or ""
    ).strip()
    baslik = {"Content-Type": "application/json"}
    if token:
        baslik["X-Vds-Token"] = token
    return baslik


def vds_parca_ilet(parca_b64, baslik=False, mime="", hedefler=None):
    """Tarayıcı MediaRecorder parçasını Render'da FFmpeg açmadan doğrudan VDS (94.102.2.52) alıcısına iletir."""
    hedef_listesi = list(hedefler) if hedefler is not None else _tum_aktif_vds_hedefleri()
    if not hedef_listesi:
        return {
            "success": True,
            "canli": False,
            "hedef_sayisi": 0,
            "mesaj": "Yayına dahil edilmiş sosyal medya hedefi yok.",
        }
    if not parca_b64:
        return {
            "success": False,
            "canli": False,
            "hedef_sayisi": len(hedef_listesi),
            "mesaj": "Boş medya parçası.",
        }
    paket = {
        "parca": str(parca_b64),
        "baslik": bool(baslik),
        "mime": str(mime or ""),
        "hedefler": [
            {
                "id": h.get("id"),
                "ad": h.get("ad"),
                "hedef_url": _hedef_adresi(h),
                "tls_verify": bool(h.get("tls_verify", True)),
            }
            for h in hedef_listesi
            if _hedef_adresi(h)
        ],
    }
    try:
        yanit = _VDS_HTTP_OTURUM.post(
            VDS_INGEST_HTTP_URL,
            json=paket,
            headers=_vds_istek_basliklari(),
            timeout=(2.5, 4.0),
        )
        if yanit.status_code == 200:
            try:
                veri = yanit.json()
            except ValueError:
                veri = {}
            if isinstance(veri.get("hedefler"), dict) and veri["hedefler"]:
                YH.vds_durum_guncelle(veri["hedefler"])
            else:
                YH.vds_durum_guncelle(
                    {
                        str(h.get("id")): {"durum": "yayinda", "hata": ""}
                        for h in hedef_listesi
                        if h.get("id")
                    }
                )
            return {
                "success": True,
                "canli": True,
                "hedef_sayisi": len(hedef_listesi),
                "mesaj": veri.get("mesaj")
                or f"VDS ({VDS_IP}) üzerinden {len(hedef_listesi)} hedefe canlı yayın aktarılıyor.",
            }
        hata_metin = f"VDS alıcısı HTTP {yanit.status_code} döndürdü."
    except requests.exceptions.RequestException as hata:
        hata_metin = f"VDS medya alıcısına ({VDS_IP}:{VDS_INGEST_PORT}) erişilemedi: {type(hata).__name__}"
    except Exception as hata:
        hata_metin = f"VDS aktarım hatası: {hata}"

    YH.vds_durum_guncelle(
        {
            str(h.get("id")): {"durum": "hata", "hata": hata_metin}
            for h in hedef_listesi
            if h.get("id")
        }
    )
    return {
        "success": False,
        "canli": False,
        "hedef_sayisi": len(hedef_listesi),
        "mesaj": hata_metin,
    }


def vds_yayini_durdur():
    """VDS üzerindeki tarayıcı medya alıcısına durdurma sinyali yollar (non-blocking en iyi çaba)."""
    try:
        _VDS_HTTP_OTURUM.post(
            VDS_INGEST_DURDUR_URL,
            json={"durdur": True},
            headers=_vds_istek_basliklari(),
            timeout=(1.5, 2.0),
        )
    except Exception:
        pass


def ffmpeg_komutu_olustur(hedef, kaynak_rtmp=VDS_RTMP_KAYNAK):
    """Tek hedef için VDS üzerinde çalıştırılacak FFmpeg komut satırını üretir.

    Instagram/RTMPS çıkışlarında `-tls_verify 0` ve birleşik `rtmps://.../rtmp/KEY` kullanır.
    """
    cikis_url = _hedef_adresi(hedef)
    tls_yok = (not bool(hedef.get("tls_verify", True))) or cikis_url.lower().startswith("rtmps://")
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "warning",
        "-rw_timeout",
        "15000000",
        "-i",
        kaynak_rtmp,
    ]
    if tls_yok:
        cmd.extend(["-tls_verify", "0"])
    cmd.extend(["-c", "copy", "-f", "flv", cikis_url])
    return cmd


def vds_dagitim_dongusu():
    """Yalnızca VDS (94.102.2.52) üzerinde çalışır!

    Render yeniden başlasa veya geçici 502/timeout verse bile mevcut çalışan yayınları
    KESİNLİKLE kapatmaz; son bilinen hedefleri korur.
    """
    render_url = (os.environ.get("RENDER_API_URL") or "https://hamidocanli.com").rstrip("/")
    token = (os.environ.get("VDS_SYNC_TOKEN") or os.environ.get("ENTEGRASYON_TOKEN") or "").strip()
    kaynak = os.environ.get("VDS_RTMP_KAYNAK", VDS_RTMP_KAYNAK)
    surecler = {}
    son_bilinen_hedefler = {}
    bekleme = {}  # hedef başına geri çekilme: {"hata": n, "sonraki": ts, "son_hata": str}
    pasif_baslangic = None
    pasif_bildirildi = False
    basliklar = {"X-Vds-Token": token} if token else {}

    def _hedefi_kapat(kod):
        eski = surecler.pop(kod, None)
        if eski:
            _surec_oldur(eski.get("proc"))

    def _sigterm(*_a):
        raise SystemExit(0)

    try:
        signal.signal(signal.SIGTERM, _sigterm)
    except (ValueError, OSError, AttributeError):
        pass  # ana thread değilse sinyal kaydı atlanır

    print(f"[VDS-AKTARICI] Başlatıldı. Render={render_url} Kaynak={kaynak}", flush=True)
    try:
        while True:
            simdi = time.time()
            render_aktif = None  # None: Render'dan geçerli cevap alınamadı (durum korunur)
            try:
                yanit = requests.get(f"{render_url}/api/vds/hedefler", headers=basliklar, timeout=8)
                if yanit.status_code == 200:
                    paket = yanit.json()
                    if paket.get("success") and isinstance(paket.get("hedefler"), list):
                        render_aktif = bool(paket.get("aktif", True))
                        yeni_harita = {str(h.get("id")): h for h in paket["hedefler"] if _hedef_adresi(h)}
                        son_bilinen_hedefler = yeni_harita
                        for kod in list(surecler.keys()):
                            eski = surecler[kod]
                            yeni = yeni_harita.get(kod)
                            if not yeni or _hedef_adresi(yeni) != eski.get("url"):
                                _hedefi_kapat(kod)
                                bekleme.pop(kod, None)
            except Exception as hata:
                print(f"[VDS-AKTARICI] Render geçici erişilemez ({hata}); aktif yayınlar korunuyor.", flush=True)

            for kod in list(bekleme.keys()):
                if kod not in son_bilinen_hedefler:
                    bekleme.pop(kod, None)

            # Yayın yoksa dağıtım yok: Render "pasif" derse tolerans süresi sonunda tüm hedefler kapatılır.
            if render_aktif is True:
                pasif_baslangic = None
                pasif_bildirildi = False
            elif render_aktif is False and pasif_baslangic is None:
                pasif_baslangic = simdi
            pasif = pasif_baslangic is not None and (simdi - pasif_baslangic) >= VDS_PASIF_TOLERANS_SN

            if pasif:
                kapananlar = list(surecler.keys())
                for kod in kapananlar:
                    _hedefi_kapat(kod)
                bekleme.clear()
                if kapananlar and not pasif_bildirildi:
                    print(f"[VDS-AKTARICI] Yayın pasif; {len(kapananlar)} hedef kapatıldı.", flush=True)
                if not pasif_bildirildi and token and kapananlar:
                    try:
                        requests.post(
                            f"{render_url}/api/vds/durum",
                            headers=basliklar,
                            json={"hedefler": {k: {"calisiyor": False, "durum": "pasif", "hata": ""} for k in kapananlar}},
                            timeout=5,
                        )
                    except Exception:
                        pass
                pasif_bildirildi = True
                _DAGITIM_DURUM.update(
                    pasif=True, hedef_sayisi=len(son_bilinen_hedefler), calisan=0, hatali=0,
                    kaynak_canli=None, guncelleme=simdi, hedef_durum={},
                )
                time.sleep(5)
                continue

            kaynak_canli = _kaynak_canli_mi()

            for kod, hedef in list(son_bilinen_hedefler.items()):
                if _pc_direkt_mi(kod, hedef):
                    _hedefi_kapat(kod)
                    continue
                mevcut = surecler.get(kod)
                if mevcut is not None:
                    if mevcut["proc"].poll() is None:
                        continue
                    # Süreç kendiliğinden kapandı (poll() zombiyi toplar): neden + geri çekilme kaydı
                    neden = mevcut["halka"][-1] if mevcut["halka"] else f"ffmpeg çıkış kodu {mevcut['proc'].returncode}"
                    surecler.pop(kod, None)
                    gecikme = _backoff_kaydet(bekleme, kod, simdi - mevcut["baslangic"], neden, simdi)
                    print(f"[VDS-AKTARICI] Hedef düştü [{kod}]: {neden} (yeniden deneme {int(gecikme)} sn sonra)", flush=True)
                if render_aktif is False or kaynak_canli is False:
                    continue  # yayın yok (pasif/kaynak boş): yeni ffmpeg açma; çalışanlar tolerans süresince kalır
                b = bekleme.get(kod)
                if b and simdi < b["sonraki"]:
                    continue
                hedef_url = _hedef_adresi(hedef)
                if not hedef_url:
                    continue
                komut = ffmpeg_komutu_olustur(hedef, kaynak)
                try:
                    proc = subprocess.Popen(
                        komut, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE
                    )
                    halka = deque(maxlen=20)
                    threading.Thread(
                        target=_stderr_toplayici, args=(proc, kod, hedef_url, halka), name=f"vds-log-{kod}", daemon=True
                    ).start()
                    surecler[kod] = {"proc": proc, "url": hedef_url, "baslangic": simdi, "halka": halka}
                    print(f"[VDS-AKTARICI] Başlatıldı [{kod}] -> {len(hedef_url)} karakter hedef", flush=True)
                except Exception as hata:
                    gecikme = _backoff_kaydet(bekleme, kod, 0, f"FFmpeg başlatılamadı: {hata}", simdi)
                    print(f"[VDS-AKTARICI] FFmpeg başlatılamadı [{kod}]: {hata} ({int(gecikme)} sn sonra tekrar)", flush=True)

            # Gerçek durum haritası: yayinda / bekliyor / hata
            durum_map = {}
            for kod, hedef in son_bilinen_hedefler.items():
                if _pc_direkt_mi(kod, hedef):
                    continue
                s = surecler.get(kod)
                b = bekleme.get(kod)
                if s is not None and s["proc"].poll() is None:
                    yayinda = (simdi - s["baslangic"]) >= 5
                    durum_map[kod] = {"calisiyor": yayinda, "durum": "yayinda" if yayinda else "bekliyor", "hata": ""}
                elif b:
                    bekle_sn = max(0, int(b["sonraki"] - simdi))
                    durum_map[kod] = {
                        "calisiyor": False,
                        "durum": "hata",
                        "hata": f"{b['son_hata']} (yeniden deneme {bekle_sn} sn)"[:300],
                    }
                else:
                    durum_map[kod] = {
                        "calisiyor": False,
                        "durum": "bekliyor",
                        "hata": "Yayın kaynağı bekleniyor." if kaynak_canli is False else "",
                    }
            _DAGITIM_DURUM.update(
                pasif=False,
                hedef_sayisi=len(durum_map),
                calisan=sum(1 for v in durum_map.values() if v["calisiyor"]),
                hatali=sum(1 for v in durum_map.values() if v["durum"] == "hata"),
                kaynak_canli=kaynak_canli,
                guncelleme=simdi,
                hedef_durum={k: {"durum": v["durum"], "hata": v["hata"]} for k, v in durum_map.items()},
            )
            try:
                if durum_map and token:
                    requests.post(f"{render_url}/api/vds/durum", headers=basliklar, json={"hedefler": durum_map}, timeout=5)
            except Exception:
                pass

            time.sleep(5)
    finally:
        # Servis durdurulurken zombi/yetim ffmpeg bırakma
        for kod in list(surecler.keys()):
            eski = surecler.pop(kod, None)
            if eski:
                _surec_oldur(eski.get("proc"), sure=3.0, senkron=True)


def _backoff_kaydet(bekleme, kod, calisma_sn, neden, simdi):
    """Hedef başına üstel geri çekilme (ilk,2x,...,tavan). Uzun süre kararlı çalışıp düşen hedefte sayaç sıfırlanır."""
    b = bekleme.setdefault(kod, {"hata": 0, "sonraki": 0.0, "son_hata": ""})
    if calisma_sn >= VDS_KARARLI_SN:
        b["hata"] = 0
    b["hata"] += 1
    gecikme = min(VDS_BACKOFF_TAVAN_SN, VDS_BACKOFF_ILK_SN * (2 ** min(b["hata"] - 1, 10)))
    b["sonraki"] = simdi + gecikme
    b["son_hata"] = str(neden or "")[:240]
    return gecikme


def _vds_ingest_sunucusu_baslat(kaynak_rtmp=VDS_RTMP_KAYNAK, port=VDS_INGEST_PORT):
    """Yalnızca VDS üzerinde çalışır: tarayıcıdan gelen WebM/MP4 parçalarını yerel RTMP'ye basar."""
    kilit = threading.Lock()
    durum = {"proc": None, "mime": "", "son_hata": "", "basla": 0.0}

    def _kapat():
        proc = durum.get("proc")
        durum["proc"] = None
        if proc is not None:
            try:
                if proc.stdin:
                    proc.stdin.close()
            except Exception:
                pass
            _surec_oldur(proc)  # terminate -> wait(3 sn) -> kill (arka planda, zombi bırakmaz)

    def _baslat(mime, hedefler=None):
        _kapat()
        bicim = "mp4" if "mp4" in str(mime or "").lower() else "matroska"
        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "warning",
            "-fflags",
            "+genpts+nobuffer+igndts",
            "-flags",
            "low_delay",
            "-use_wallclock_as_timestamps",
            "1",
            "-f",
            bicim,
            "-i",
            "pipe:0",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-tune",
            "zerolatency",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-ar",
            "44100",
            "-b:a",
            "128k",
            "-f",
            "flv",
            "-flvflags",
            "no_duration_filesize",
            kaynak_rtmp,
        ]
        try:  # "diger" Instagram uyum modu (DIGER_IG_UYUM); kapalıyken boş liste, komut değişmez
            from moduller.yayin_koprusu.diger_ig_uyum import ffmpeg_argumanlari

            ig_ek = ffmpeg_argumanlari(hedefler)
        except Exception:
            ig_ek = []
        if ig_ek:
            cmd[-1:-1] = ig_ek
            print("[VDS-INGEST] Instagram uyum modu aktif (dikey 9:16, 2 sn anahtar kare).", flush=True)
        durum["proc"] = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        durum["mime"] = mime or ""
        durum["son_hata"] = ""
        durum["basla"] = time.time()

    beklenen_token = (
        os.environ.get("VDS_SYNC_TOKEN")
        or os.environ.get("ENTEGRASYON_TOKEN")
        or os.environ.get("MEZAT_API_KEY")
        or ""
    ).strip()

    class _Isleyici(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            return

        def _yetkili(self):
            istemci_ip = str((self.client_address or ("",))[0]).strip().lower()
            if istemci_ip.startswith("::ffff:"):
                istemci_ip = istemci_ip[7:]
            if not beklenen_token:
                return istemci_ip in ("127.0.0.1", "::1", "localhost")
            gelen = (self.headers.get("X-Vds-Token") or "").strip()
            return len(gelen) == len(beklenen_token) and hmac.compare_digest(gelen, beklenen_token)

        def _json_don(self, kod, veri):
            govde = json.dumps(veri, ensure_ascii=False).encode("utf-8")
            self.send_response(kod)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(govde)))
            self.end_headers()
            self.wfile.write(govde)

        def do_GET(self):
            # Sağlık uç noktası ingest kilidini (kilit) KULLANMAZ: yayın akışını asla bekletmez.
            if self.path.split("?", 1)[0].rstrip("/") != "/ingest/saglik":
                self._json_don(404, {"success": False, "mesaj": "Bulunamadı."})
                return
            if not self._yetkili():
                self._json_don(403, {"success": False, "mesaj": "Yetkisiz."})
                return
            self._json_don(200, _saglik_paketi(durum))

        def do_POST(self):
            if not self._yetkili():
                self._json_don(403, {"success": False, "mesaj": "Yetkisiz."})
                return
            uzunluk = int(self.headers.get("Content-Length") or 0)
            ham = self.rfile.read(min(uzunluk, 8 * 1024 * 1024)) if uzunluk > 0 else b"{}"
            try:
                veri = json.loads(ham.decode("utf-8", "replace"))
            except ValueError:
                veri = {}
            if self.path.rstrip("/") == "/ingest/durdur":
                with kilit:
                    _kapat()
                self._json_don(200, {"success": True, "mesaj": "VDS alıcısı durduruldu."})
                return
            if self.path.rstrip("/") != "/ingest/parca":
                self._json_don(404, {"success": False, "mesaj": "Bulunamadı."})
                return
            parca_b64 = str(veri.get("parca") or "")
            if not parca_b64:
                self._json_don(400, {"success": False, "mesaj": "Boş parça."})
                return
            try:
                bayt = base64.b64decode(parca_b64)
            except Exception:
                self._json_don(400, {"success": False, "mesaj": "Geçersiz base64."})
                return
            mime = str(veri.get("mime") or "")
            baslik = bool(veri.get("baslik"))
            hedefler = veri.get("hedefler") if isinstance(veri.get("hedefler"), list) else []
            with kilit:
                proc = durum.get("proc")
                if baslik or proc is None or proc.poll() is not None:
                    try:
                        _baslat(mime, hedefler)
                        proc = durum.get("proc")
                    except Exception as hata:
                        durum["son_hata"] = str(hata)
                        self._json_don(500, {"success": False, "mesaj": f"FFmpeg başlatılamadı: {hata}"})
                        return
                try:
                    proc.stdin.write(bayt)
                    proc.stdin.flush()
                except Exception as hata:
                    durum["son_hata"] = str(hata)
                    _kapat()
                    self._json_don(500, {"success": False, "mesaj": f"FFmpeg akışı kesildi: {hata}"})
                    return
            gercek = _DAGITIM_DURUM.get("hedef_durum") or {}
            harita = {
                str(h.get("id")): (gercek.get(str(h.get("id"))) or {"durum": "yayinda", "hata": ""})
                for h in hedefler
                if isinstance(h, dict) and h.get("id")
            }
            self._json_don(200, {"success": True, "canli": True, "hedefler": harita})

    sunucu = ThreadingHTTPServer(("0.0.0.0", int(port)), _Isleyici)
    t = threading.Thread(target=sunucu.serve_forever, daemon=True)
    t.start()
    print(f"[VDS-INGEST] HTTP medya alıcısı 0.0.0.0:{port} üzerinde hazır -> {kaynak_rtmp}", flush=True)
    return sunucu


if __name__ == "__main__":
    _vds_ingest_sunucusu_baslat()
    vds_dagitim_dongusu()

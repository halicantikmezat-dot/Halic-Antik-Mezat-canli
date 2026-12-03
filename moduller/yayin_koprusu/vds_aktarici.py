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
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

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
    return jsonify({
        "success": True,
        "vds_ip": VDS_IP,
        "kaynak_rtmp": VDS_RTMP_KAYNAK,
        "global_rtmp": VDS_GLOBAL_RTMP,
        "render_ffmpeg": False,
        "izole": True,
    })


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
    basliklar = {"X-Vds-Token": token} if token else {}

    print(f"[VDS-AKTARICI] Başlatıldı. Render={render_url} Kaynak={kaynak}", flush=True)
    while True:
        try:
            yanit = requests.get(f"{render_url}/api/vds/hedefler", headers=basliklar, timeout=8)
            if yanit.status_code == 200:
                paket = yanit.json()
                if paket.get("success") and isinstance(paket.get("hedefler"), list):
                    yeni_harita = {str(h.get("id")): h for h in paket["hedefler"] if _hedef_adresi(h)}
                    son_bilinen_hedefler = yeni_harita
                    for kod in list(surecler.keys()):
                        eski = surecler[kod]
                        yeni = yeni_harita.get(kod)
                        if not yeni or _hedef_adresi(yeni) != eski.get("url"):
                            try:
                                eski["proc"].terminate()
                            except Exception:
                                pass
                            surecler.pop(kod, None)
        except Exception as hata:
            print(f"[VDS-AKTARICI] Render geçici erişilemez ({hata}); aktif yayınlar korunuyor.", flush=True)

        for kod, hedef in list(son_bilinen_hedefler.items()):
            mevcut = surecler.get(kod)
            if mevcut and mevcut["proc"].poll() is None:
                continue
            hedef_url = _hedef_adresi(hedef)
            if not hedef_url:
                continue
            komut = ffmpeg_komutu_olustur(hedef, kaynak)
            try:
                proc = subprocess.Popen(komut, stdin=subprocess.DEVNULL)
                surecler[kod] = {"proc": proc, "url": hedef_url}
                print(f"[VDS-AKTARICI] Başlatıldı [{kod}] -> {len(hedef_url)} karakter hedef", flush=True)
            except Exception as hata:
                print(f"[VDS-AKTARICI] FFmpeg başlatılamadı [{kod}]: {hata}", flush=True)

        try:
            durum_map = {kod: {"calisiyor": (s["proc"].poll() is None), "hata": ""} for kod, s in surecler.items()}
            if durum_map and token:
                requests.post(f"{render_url}/api/vds/durum", headers=basliklar, json={"hedefler": durum_map}, timeout=5)
        except Exception:
            pass

        time.sleep(5)


def _vds_ingest_sunucusu_baslat(kaynak_rtmp=VDS_RTMP_KAYNAK, port=VDS_INGEST_PORT):
    """Yalnızca VDS üzerinde çalışır: tarayıcıdan gelen WebM/MP4 parçalarını yerel RTMP'ye basar."""
    kilit = threading.Lock()
    durum = {"proc": None, "mime": "", "son_hata": ""}

    def _kapat():
        proc = durum.get("proc")
        durum["proc"] = None
        if proc is not None:
            try:
                if proc.stdin:
                    proc.stdin.close()
            except Exception:
                pass
            try:
                proc.terminate()
            except Exception:
                pass

    def _baslat(mime):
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
        durum["proc"] = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        durum["mime"] = mime or ""
        durum["son_hata"] = ""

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
                        _baslat(mime)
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
            harita = {
                str(h.get("id")): {"durum": "yayinda", "hata": ""}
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

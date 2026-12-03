"""VDS (94.102.2.52) FFmpeg aktarım API'si ve Render-izole bağımsız VDS dağıtıcı servisi.

- Render üzerinde HİÇBİR FFmpeg alt süreci başlatılmaz (SIGKILL/OOM izolasyonu).
- Render yeniden başlasa veya ulaşılamaz olsa bile VDS üzerindeki aktif yayın kesilmez.
- Instagram 1500 karaktere kadar yayın anahtarları ve birleşik `rtmps://.../rtmp/KEY` adresleri
  `-tls_verify 0` ile eksiksiz aktarılır.
"""

import hmac
import os
import subprocess
import time

import requests
from flask import Blueprint, jsonify, request, session

from moduller.sosyal_havuz import durum_deposu as D
from moduller.sosyal_havuz import yayin_hedefleri as YH

vds_bp = Blueprint("vds_aktarici", __name__)

VDS_IP = os.environ.get("VDS_IP", "94.102.2.52")
VDS_RTMP_KAYNAK = os.environ.get("VDS_RTMP_KAYNAK", "rtmp://127.0.0.1:1935/live/yayin")
VDS_GLOBAL_RTMP = os.environ.get("VDS_GLOBAL_RTMP", f"rtmp://{VDS_IP}:1935/live/yayin")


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


if __name__ == "__main__":
    vds_dagitim_dongusu()

"""Bot köprüsü, otomatik ürün alımı ve katalog XML canlı sahne zenginleştirme yardımcıları."""

import os

import requests
from flask import jsonify, request
from sqlalchemy import func

from moduller.cekirdek import (
    Config,
    DUKKANLAR,
    _sabit_esit,
    admin_required,
    app,
    db,
    dukkan_dogrula,
    odalar,
    socketio,
)
from moduller.web_panel.modeller import Urun
from moduller.web_panel.yonetim_ve_lojistik import _studyo_gorsel_analiz
from moduller.xml_ve_botlar.xml_laboratuvar import _xml_dukkan_siniflandir

BOT_API_ENABLED = (os.environ.get("BOT_API_ENABLED") or "").strip().lower() in ("1", "true", "yes", "on")
BOT_API_URL = (os.environ.get("BOT_API_URL") or "http://127.0.0.1:5005").strip()


def bota_haber_ver(endpoint, payload):
    if not BOT_API_ENABLED:
        return

    def _gonder():
        try:
            requests.post(f"{BOT_API_URL}/{endpoint}", json=payload, timeout=1.0)
        except Exception:
            pass

    socketio.start_background_task(_gonder)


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
        en_yuksek_lot = db.session.query(func.max(Urun.lot_no)).filter(Urun.dukkan_kodu == dukkan, Urun.silindi_mi.is_(False)).scalar()
        lot_no = int(veri.get("lot") or 0) or ((en_yuksek_lot or 0) + 1)
        yeni = Urun(
            dukkan_kodu=dukkan, lot_no=lot_no, urun_adi=ad[:200],
            kategori=str(veri.get("kategori") or "Genel")[:100],
            acilis_fiyati=fiyat, guncel_fiyat=fiyat, hemen_al_fiyati=hemen,
            tanitim_yazisi=str(veri.get("tanitim_yazisi") or veri.get("aciklama") or ""),
            fotograflar=fotograflar, video=video, durum="Aktif", silindi_mi=False, kaynak_tipi="otomatik",
        )
        db.session.add(yeni)
        db.session.commit()
        return jsonify({"success": True, "dukkan": dukkan, "lot_no": lot_no, "id": yeni.id})
    except Exception as hata:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": str(hata)}), 500


def _canli_xml_sahneleri():
    sahneler = []
    try:
        for kod, oda in list(odalar.items()):
            urun_id = (oda or {}).get("aktif_urun_id")
            if not urun_id:
                continue
            urun = db.session.get(Urun, urun_id)
            if urun is None or getattr(urun, "silindi_mi", False):
                continue
            sahneler.append({
                "dukkan": str(getattr(urun, "dukkan_kodu", None) or kod or ""),
                "baslik": str(getattr(urun, "urun_adi", "") or ""),
                "lot": getattr(urun, "lot_no", "") or "",
            })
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
            from moduller.sosyal_havuz.kalici_depo_ve_push import xml_ciktisina_canli_ekle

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


def katalog_havuzunu_bagla():
    try:
        from katalog_havuzu import katalog_havuzu_bagla

        katalog_havuzu_bagla(app, admin_required, _studyo_gorsel_analiz, _xml_dukkan_siniflandir, DUKKANLAR)
        _kendi_xml_canli_bagla()
    except Exception as hata:
        print(f"[BOOT] katalog havuzu atlandi: {hata}", flush=True)

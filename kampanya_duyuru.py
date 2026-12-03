"""Dinamik mezat duyurusu. Veri JSON dosyasındadır; mevcut tablolara yazılmaz."""

import json
import os
import re
import uuid
from datetime import datetime

from flask import Blueprint, current_app, jsonify, request, session

bp = Blueprint("kampanya_duyuru", __name__)

_KOK = os.path.dirname(os.path.abspath(__file__))
_YEREL_JSON = os.path.join(_KOK, "data", "active_campaign.json")
_JSON = "/var/data/active_campaign.json" if os.path.isdir("/var/data") else _YEREL_JSON
_UZANTILAR = {".jpg", ".jpeg", ".png", ".webp"}
_DURUMLAR = {"draft", "published", "archived"}
_KONTROL = re.compile(r"[\x00-\x1f\x7f]")
_DOSYA_AD = re.compile(r"^[A-Za-z0-9._-]+$")
_AZAMI_GORSEL = 5 * 1024 * 1024
_ESER_SAYISI = 5


def bos_kayit():
    return {
        "baslik": "",
        "alt_baslik": "",
        "auction_datetime": "",
        "durum": "draft",
        "eserler": [],
        "updated_at": "",
    }


def _metin(ham, sinir):
    metin = _KONTROL.sub(" ", str(ham or ""))
    return " ".join(metin.split())[:sinir]


def _tarih(ham):
    s = _metin(ham, 40)
    if not s:
        return ""
    try:
        datetime.fromisoformat(s)
    except ValueError:
        return ""
    return s


def _durum(ham):
    s = _metin(ham, 20).lower()
    return s if s in _DURUMLAR else "draft"


def _simdi():
    return datetime.now().replace(microsecond=0).isoformat()


def _damga(ham):
    s = _metin(ham, 40)
    if not s:
        return ""
    try:
        datetime.fromisoformat(s)
    except ValueError:
        return ""
    return s


def _gorsel_klasoru():
    kok = ""
    try:
        kok = str(current_app.config.get("UPLOAD_FOLDER") or "")
    except Exception:
        kok = ""
    if not kok:
        kok = "/var/data/uploads" if os.path.isdir("/var/data") else os.path.join(_KOK, "static", "uploads")
    klasor = os.path.join(kok, "campaigns")
    os.makedirs(klasor, exist_ok=True)
    return klasor


def _web_yol(ad):
    return "/static/uploads/campaigns/" + ad


def _eski_gorsel(ham):
    parca = str(ham or "").replace("\\", "/").split("/")[-1].strip()
    if not parca or not _DOSYA_AD.fullmatch(parca):
        return ""
    if os.path.splitext(parca.lower())[1] not in _UZANTILAR:
        return ""
    try:
        tam = os.path.join(_gorsel_klasoru(), parca)
    except Exception:
        return ""
    if os.path.isfile(tam):
        return _web_yol(parca)
    return ""


def _imza_uygun(bas, uzanti):
    if uzanti in {".jpg", ".jpeg"}:
        return bas.startswith(b"\xff\xd8\xff")
    if uzanti == ".png":
        return bas.startswith(b"\x89PNG\r\n\x1a\n")
    if uzanti == ".webp":
        return len(bas) >= 12 and bas[:4] == b"RIFF" and bas[8:12] == b"WEBP"
    return False


def _gorsel_kaydet(dosya):
    if dosya is None or not getattr(dosya, "filename", ""):
        return ""
    uzanti = os.path.splitext(str(dosya.filename).lower())[1]
    if uzanti not in _UZANTILAR:
        raise ValueError("Yalnızca jpg, jpeg, png veya webp yüklenebilir.")
    akis = dosya.stream
    bas = akis.read(16)
    if not _imza_uygun(bas, uzanti):
        raise ValueError("Görsel dosyası bozuk veya türü uyumsuz.")
    govde = bas
    while len(govde) <= _AZAMI_GORSEL:
        parca = akis.read(64 * 1024)
        if not parca:
            break
        govde += parca
    if len(govde) > _AZAMI_GORSEL:
        raise ValueError("Görsel 5 MB sınırını aşıyor.")
    ad = uuid.uuid4().hex + uzanti
    klasor = _gorsel_klasoru()
    hedef = os.path.join(klasor, ad)
    gecici = hedef + ".tmp"
    with open(gecici, "wb") as cikti:
        cikti.write(govde)
    os.replace(gecici, hedef)
    return _web_yol(ad)


def _eser(ham):
    if not isinstance(ham, dict):
        return None
    eser = {
        "lot_no": _metin(ham.get("lot_no"), 32),
        "eser_adi": _metin(ham.get("eser_adi"), 120),
        "hikaye": _metin(ham.get("hikaye"), 500),
        "gorsel": _eski_gorsel(ham.get("gorsel")),
    }
    if not any(eser.values()):
        return None
    return eser


def _normalize(ham):
    if not isinstance(ham, dict):
        return bos_kayit()
    eserler = []
    for satir in ham.get("eserler") or []:
        eser = _eser(satir)
        if eser:
            eserler.append(eser)
        if len(eserler) >= _ESER_SAYISI:
            break
    return {
        "baslik": _metin(ham.get("baslik"), 140),
        "alt_baslik": _metin(ham.get("alt_baslik"), 300),
        "auction_datetime": _tarih(ham.get("auction_datetime")),
        "durum": _durum(ham.get("durum")),
        "eserler": eserler,
        "updated_at": _damga(ham.get("updated_at")),
    }


def oku():
    try:
        kaynak = _JSON if os.path.isfile(_JSON) else (_YEREL_JSON if os.path.isfile(_YEREL_JSON) else "")
        if not kaynak:
            return bos_kayit()
        with open(kaynak, "r", encoding="utf-8") as dosya:
            return _normalize(json.load(dosya))
    except Exception:
        return bos_kayit()


def _yaz(kayit):
    os.makedirs(os.path.dirname(_JSON), exist_ok=True)
    gecici = _JSON + ".tmp"
    with open(gecici, "w", encoding="utf-8") as dosya:
        json.dump(kayit, dosya, ensure_ascii=False, indent=2)
    os.replace(gecici, _JSON)


def _mutlak(yol):
    if not yol:
        return ""
    if yol.startswith("http://") or yol.startswith("https://"):
        return yol
    try:
        kok = request.url_root.rstrip("/")
    except Exception:
        kok = "https://hamidocanli.com"
    if not yol.startswith("/"):
        yol = "/" + yol
    return kok + yol


def _aciklama(kayit):
    metin = kayit.get("alt_baslik") or ""
    if not metin:
        for eser in kayit.get("eserler") or []:
            if eser.get("hikaye"):
                metin = eser["hikaye"]
                break
    return _metin(metin, 180)


def _duyuru_metni(kayit):
    satirlar = ["HAMİDOCANLI Mezat"]
    if kayit.get("baslik"):
        satirlar.append(kayit["baslik"])
    if kayit.get("alt_baslik"):
        satirlar.append(kayit["alt_baslik"])
    if kayit.get("auction_datetime"):
        satirlar.append("Mezat: " + kayit["auction_datetime"].replace("T", " "))
    if kayit.get("eserler"):
        satirlar.append("")
        satirlar.append("Öne çıkan eserler:")
        for eser in kayit["eserler"]:
            ad = eser.get("eser_adi") or "Eser"
            lot = eser.get("lot_no") or "-"
            satirlar.append(f"LOT {lot} — {ad}")
            if eser.get("hikaye"):
                satirlar.append(eser["hikaye"])
    satirlar.append("")
    satirlar.append("https://hamidocanli.com")
    return "\n".join(satirlar)


def gorunum(kayit=None, yayinda_zorunlu=False):
    kayit = kayit if isinstance(kayit, dict) else bos_kayit()
    yayinda = kayit.get("durum") == "published"
    if yayinda_zorunlu and not yayinda:
        kayit = bos_kayit()
        yayinda = False
    gorsel = ""
    for eser in kayit.get("eserler") or []:
        if eser.get("gorsel"):
            gorsel = _mutlak(eser["gorsel"])
            break
    return {
        "success": True,
        "yayinda": yayinda,
        "baslik": kayit.get("baslik") or "",
        "alt_baslik": kayit.get("alt_baslik") or "",
        "aciklama": _aciklama(kayit) if yayinda or not yayinda_zorunlu else "",
        "auction_datetime": kayit.get("auction_datetime") or "",
        "durum": kayit.get("durum") or "draft",
        "eserler": kayit.get("eserler") or [],
        "gorsel": gorsel if (yayinda or not yayinda_zorunlu) else "",
        "duyuru_metni": _duyuru_metni(kayit),
        "updated_at": kayit.get("updated_at") or "",
    }


def _admin_oturumu():
    try:
        return session.get("is_admin") is True and session.get("admin_2fa_ok") is True
    except Exception:
        return False


def _formdan():
    eserler = []
    for i in range(_ESER_SAYISI):
        gorsel = _eski_gorsel(request.form.get(f"eser_gorsel_yol_{i}"))
        dosya = request.files.get(f"eser_gorsel_{i}")
        if dosya and dosya.filename:
            gorsel = _gorsel_kaydet(dosya)
        eser = _eser({
            "lot_no": request.form.get(f"eser_lot_{i}"),
            "eser_adi": request.form.get(f"eser_ad_{i}"),
            "hikaye": request.form.get(f"eser_hikaye_{i}"),
            "gorsel": gorsel,
        })
        if eser:
            eserler.append(eser)
    return _normalize({
        "baslik": request.form.get("baslik"),
        "alt_baslik": request.form.get("alt_baslik"),
        "auction_datetime": request.form.get("auction_datetime"),
        "durum": request.form.get("durum"),
        "eserler": eserler,
    })


@bp.route("/api/campaign/active", methods=["GET"])
def aktif():
    try:
        kayit = oku()
        if not _admin_oturumu() and kayit.get("durum") != "published":
            return jsonify(gorunum(bos_kayit(), yayinda_zorunlu=True))
        return jsonify(gorunum(kayit))
    except Exception:
        return jsonify(gorunum(bos_kayit(), yayinda_zorunlu=True))


@bp.route("/admin/campaign/save", methods=["POST"])
def kaydet():
    from moduller.cekirdek import admin_required

    @admin_required
    def _ic():
        try:
            kayit = _formdan()
            kayit["updated_at"] = _simdi()
            _yaz(kayit)
            return jsonify(gorunum(kayit))
        except ValueError as hata:
            return jsonify({"success": False, "mesaj": str(hata)}), 400
        except Exception:
            return jsonify({
                "success": False,
                "mesaj": "Kampanya kaydedilemedi. Mevcut yayın aynen duruyor.",
            }), 500

    return _ic()


def bagla(app):
    app.register_blueprint(bp)

    @app.context_processor
    def _kampanya_baglam():
        try:
            kayit = oku()
            if kayit.get("durum") != "published":
                return {"aktif_kampanya": gorunum(bos_kayit(), yayinda_zorunlu=True)}
            return {"aktif_kampanya": gorunum(kayit)}
        except Exception:
            return {"aktif_kampanya": gorunum(bos_kayit(), yayinda_zorunlu=True)}

"""Üye profili ve yönetici şalteri. Canlı pey rotasına burada dokunulmaz."""

from flask import Blueprint, jsonify, request, session

from moduller.cekirdek import admin_required
from moduller.sosyal_uyelik_kilidi import depo

bp = Blueprint("sosyal_uyelik_kilidi", __name__)


def _oturum_uye_id():
    try:
        return int(session.get("kullanici_id") or session.get("musteri_id") or 0)
    except (TypeError, ValueError):
        return 0


@bp.route("/api/sosyal-uyelik/yorum-izni", methods=["POST"])
def yorum_izni():
    """Yerel spiker süreci sorar. Dış ağda eski akış cevabı verilir, üye aranmaz."""
    from moduller.cekirdek import _yerel_adres_mi

    if not _yerel_adres_mi(getattr(request, "remote_addr", "")):
        return jsonify({"success": True, "dur": "eski", "izin": True})
    veri = request.get_json(silent=True) or {}
    try:
        from moduller.sosyal_uyelik_kilidi.kapi import havuz_karari

        karar = havuz_karari(
            veri.get("platform") or "",
            veri.get("kullanici") or veri.get("username") or "",
            veri.get("mesaj") or veri.get("message") or "",
            veri.get("dukkan") or veri.get("shop") or "",
            veri.get("gorunen_ad") or veri.get("nickname") or veri.get("display_name") or "",
        )
    except Exception:
        return jsonify({"success": True, "dur": "eski", "izin": True})
    dur = karar.get("dur") if isinstance(karar, dict) else "eski"
    return jsonify({"success": True, "dur": dur, "izin": dur not in ("sessiz", "baglandi")})


@bp.route("/api/uyelik-baglanti", methods=["GET"])
def uyelik_baglanti():
    kimlik = _oturum_uye_id()
    if kimlik <= 0:
        return jsonify({"success": False, "oturum_gerekli": True, "mesaj": "Üye girişi gerekli."}), 401
    try:
        if not depo.sema_hazir_mi():
            depo.semayi_hazirla()
        paket = depo.profil_paketi(kimlik)
    except Exception as hata:
        from moduller.cekirdek import db

        db.session.rollback()
        return jsonify({"success": False, "mesaj": "Bağlantı kodu okunamadı."}), 500
    if not paket:
        return jsonify({"success": False, "mesaj": "Üye bulunamadı."}), 404
    paket["success"] = True
    return jsonify(paket)


@bp.route("/api/uyelik-baglanti/sifirla", methods=["POST"])
def uyelik_slot_sifirla():
    kimlik = _oturum_uye_id()
    if kimlik <= 0:
        return jsonify({"success": False, "oturum_gerekli": True, "mesaj": "Üye girişi gerekli."}), 401
    veri = request.get_json(silent=True) or {}
    platform = veri.get("platform") or ""
    if not depo.platform_anahtari(platform):
        return jsonify({"success": False, "mesaj": "Platform tanınmadı."}), 400
    try:
        depo.slotu_sifirla(kimlik, platform)
        paket = depo.profil_paketi(kimlik, kod_yoksa_uret=False)
    except Exception:
        from moduller.cekirdek import db

        db.session.rollback()
        return jsonify({"success": False, "mesaj": "Bağlantı sıfırlanamadı."}), 500
    return jsonify({"success": True, "mesaj": "Platform bağlantısı sıfırlandı.", "profil": paket})


@bp.route("/api/uyelik-baglanti/kaydet", methods=["POST"])
def uyelik_nik_kaydet():
    kimlik = _oturum_uye_id()
    if kimlik <= 0:
        return jsonify({"success": False, "oturum_gerekli": True, "mesaj": "Üye girişi gerekli."}), 401
    veri = request.get_json(silent=True) or {}
    if not depo.platform_anahtari(veri.get("platform") or ""):
        return jsonify({"success": False, "mesaj": "Platform tanınmadı."}), 400
    try:
        if not depo.sema_hazir_mi():
            depo.semayi_hazirla()
        sonuc = depo.nik_elle_yaz(kimlik, veri.get("platform") or "", veri.get("nik") or "")
        paket = depo.profil_paketi(kimlik, kod_yoksa_uret=False) if sonuc.get("oldu") else None
    except Exception:
        from moduller.cekirdek import db

        db.session.rollback()
        return jsonify({"success": False, "mesaj": "Sosyal hesap kaydedilemedi."}), 500
    if not sonuc.get("oldu"):
        return jsonify({"success": False, "mesaj": sonuc.get("mesaj") or "Kayıt yapılamadı."}), (
            409 if sonuc.get("cakisma") else 400
        )
    return jsonify({"success": True, "mesaj": sonuc.get("mesaj") or "Bağlandı.", "profil": paket})


@bp.route("/admin/sosyal-uyelik/durum", methods=["GET"])
@admin_required
def yonetici_durum():
    return jsonify({"success": True, "aktif": depo.kilit_aktif_mi(), "anahtar": depo.ANAHTAR})


@bp.route("/admin/sosyal-uyelik/anahtar", methods=["POST"])
@admin_required
def yonetici_anahtar():
    veri = request.get_json(silent=True) or {}
    ham = veri.get("aktif", veri.get("sosyal_uyelik_kilidi_aktif", True))
    aktif = ham in (True, 1, "1", "true", "evet", "acik", "açık")
    try:
        depo.kilidi_kaydet(aktif)
    except Exception:
        from moduller.cekirdek import db

        db.session.rollback()
        return jsonify({"success": False, "mesaj": "Şalter kaydedilemedi."}), 500
    return jsonify({
        "success": True,
        "aktif": depo.kilit_aktif_mi(),
        "mesaj": "Sosyal üyelik kilidi açık." if aktif else "Sosyal üyelik kilidi kapalı. Dinleyici eski akışta.",
    })


@bp.route("/admin/sosyal-uyelik/uyeler", methods=["GET"])
@admin_required
def yonetici_uyeler():
    try:
        if not depo.sema_hazir_mi():
            depo.semayi_hazirla()
        return jsonify({"success": True, "uyeler": depo.uyeleri_listele()})
    except Exception:
        from moduller.cekirdek import db

        db.session.rollback()
        return jsonify({"success": False, "uyeler": [], "mesaj": "Üyeler okunamadı."}), 500


@bp.route("/admin/sosyal-uyelik/yeni-kod", methods=["POST"])
@admin_required
def yonetici_yeni_kod():
    veri = request.get_json(silent=True) or {}
    try:
        kod = depo.kodu_yenile(veri.get("uye_id") or veri.get("id"))
    except Exception:
        from moduller.cekirdek import db

        db.session.rollback()
        return jsonify({"success": False, "mesaj": "Yeni kod üretilemedi."}), 500
    if not kod:
        return jsonify({"success": False, "mesaj": "Üye bulunamadı."}), 404
    return jsonify({"success": True, "kod": kod, "gorunen": f"[{kod}]", "mesaj": "Yeni kod üretildi."})


@bp.route("/admin/sosyal-uyelik/aktar", methods=["POST"])
@admin_required
def yonetici_aktar():
    veri = request.get_json(silent=True) or {}
    try:
        sonuc = depo.kodu_aktar(veri.get("kod") or "", veri.get("hedef_uye_id") or veri.get("uye_id"))
    except Exception:
        from moduller.cekirdek import db

        db.session.rollback()
        return jsonify({"success": False, "mesaj": "Kod aktarılamadı."}), 500
    sonuc["success"] = bool(sonuc.get("oldu"))
    if not sonuc["success"]:
        sonuc["mesaj"] = sonuc.get("neden") or "Kod aktarılamadı."
        return jsonify(sonuc), 400
    sonuc["mesaj"] = sonuc.get("neden") or "Kod aktarıldı."
    return jsonify(sonuc)


@bp.route("/admin/sosyal-uyelik/denemeler", methods=["GET"])
@admin_required
def yonetici_denemeler():
    try:
        return jsonify({"success": True, "denemeler": depo.denemeleri_listele()})
    except Exception:
        from moduller.cekirdek import db

        db.session.rollback()
        return jsonify({"success": False, "denemeler": [], "mesaj": "Günlük okunamadı."}), 500


@bp.route("/admin/sosyal-uyelik/deneme-bagla", methods=["POST"])
@admin_required
def yonetici_deneme_bagla():
    veri = request.get_json(silent=True) or {}
    try:
        sonuc = depo.denemeyi_bagla(veri.get("deneme_id") or veri.get("id"), veri.get("uye_id"))
    except Exception:
        from moduller.cekirdek import db

        db.session.rollback()
        return jsonify({"success": False, "mesaj": "Bağlama yapılamadı."}), 500
    sonuc["success"] = bool(sonuc.get("oldu"))
    sonuc["mesaj"] = sonuc.get("neden") or ("Nik bağlandı." if sonuc["success"] else "Bağlama yapılamadı.")
    return jsonify(sonuc), (200 if sonuc["success"] else 400)


def _yonetici_nik_sonucu(uye_id, sonuc):
    if not sonuc.get("oldu"):
        return jsonify({"success": False, "mesaj": sonuc.get("mesaj") or "İşlem yapılamadı."}), (
            409 if sonuc.get("cakisma") else 400
        )
    paket = depo.profil_paketi(uye_id, kod_yoksa_uret=False)
    return jsonify({"success": True, "mesaj": sonuc.get("mesaj") or "Kaydedildi.", "profil": paket})


@bp.route("/admin/sosyal-uyelik/nik-kaydet", methods=["POST"])
@admin_required
def yonetici_nik_kaydet():
    veri = request.get_json(silent=True) or {}
    try:
        uye_id = int(veri.get("uye_id") or veri.get("id") or 0)
    except (TypeError, ValueError):
        uye_id = 0
    if uye_id <= 0:
        return jsonify({"success": False, "mesaj": "Üye bulunamadı."}), 404
    if not depo.platform_anahtari(veri.get("platform") or ""):
        return jsonify({"success": False, "mesaj": "Platform tanınmadı."}), 400
    try:
        if not depo.sema_hazir_mi():
            depo.semayi_hazirla()
        sonuc = depo.nik_elle_yaz(uye_id, veri.get("platform") or "", veri.get("nik") or "")
    except Exception:
        from moduller.cekirdek import db

        db.session.rollback()
        return jsonify({"success": False, "mesaj": "Sosyal hesap kaydedilemedi."}), 500
    return _yonetici_nik_sonucu(uye_id, sonuc)


@bp.route("/admin/sosyal-uyelik/nik-sil", methods=["POST"])
@admin_required
def yonetici_nik_sil():
    veri = request.get_json(silent=True) or {}
    try:
        uye_id = int(veri.get("uye_id") or veri.get("id") or 0)
    except (TypeError, ValueError):
        uye_id = 0
    if uye_id <= 0 or not depo.platform_anahtari(veri.get("platform") or ""):
        return jsonify({"success": False, "mesaj": "Üye veya platform tanınmadı."}), 400
    try:
        if not depo.slotu_sifirla(uye_id, veri.get("platform") or ""):
            return jsonify({"success": False, "mesaj": "Bağlantı kaldırılamadı."}), 400
        paket = depo.profil_paketi(uye_id, kod_yoksa_uret=False)
    except Exception:
        from moduller.cekirdek import db

        db.session.rollback()
        return jsonify({"success": False, "mesaj": "Bağlantı kaldırılamadı."}), 500
    return jsonify({"success": True, "mesaj": "Sosyal hesap kaldırıldı.", "profil": paket})

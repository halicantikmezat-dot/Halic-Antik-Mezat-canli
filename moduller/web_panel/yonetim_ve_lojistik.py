"""Yönetici paneli CRUD, kargo/Geliver, Cloudinary imza, çöp kutusu, müzik, yeni ürünler, AI Stüdyo, Excel ve BizimHesap/WooCommerce."""

import base64
import csv
import hashlib
import io
import json
import os
import re
import threading
import time
from datetime import datetime

import requests
try:
    import gevent as _gevent
except Exception:
    _gevent = None
from flask import Response, jsonify, render_template, request, send_file, session
from sqlalchemy import func, or_, text

from moduller.cekirdek import (
    Config,
    DUKKANLAR,
    IS_SQLITE,
    admin_required,
    app,
    basedir,
    db,
    dukkan_dogrula,
    gevent_dongu_nefes,
    gevent_nefes_al,
    kategori_ad_temizle,
    medyayi_kaydet,
    odalar,
    saf_isim_temizle,
    socketio,
    suan_utc,
)
from moduller.web_panel.guvenlik import (
    BAN_MESAJI,
    bani_kaldir,
    kara_listeye_yaz,
    kullanici_soketleri,
    kullanici_soketlerini_kes,
)


def _tc_maskele(deger):
    metin = "".join(ch for ch in str(deger or "") if ch.isdigit())
    if not metin:
        return "-"
    if len(metin) <= 4:
        return "***"
    return metin[:2] + ("*" * (len(metin) - 4)) + metin[-2:]


def _iban_maskele(deger):
    metin = str(deger or "").replace(" ", "").upper()
    if not metin:
        return "-"
    if len(metin) <= 8:
        return "****"
    return metin[:4] + ("*" * (len(metin) - 8)) + metin[-4:]


_TR_KUCUK_HARITA = str.maketrans("Iİ", "ıi")


def _tr_kucuk(metin):
    temiz = re.sub(r"\[.*?\]", "", str(metin or "")).strip()
    temiz = " ".join(temiz.split())
    return temiz.translate(_TR_KUCUK_HARITA).lower()


def _tr_kullanici_bul(ham_ad):
    hedef = _tr_kucuk(ham_ad)
    if not hedef:
        return None
    ad_duz = " ".join(re.sub(r"\[.*?\]", "", str(ham_ad or "")).split())
    kayit = Kullanici.query.filter(
        Kullanici.silindi_mi.is_(False),
        Kullanici.ad_soyad == ad_duz,
    ).first()
    if kayit is not None:
        return kayit
    for idx_k, (sat_id, sat_ad) in enumerate(
        db.session.query(Kullanici.id, Kullanici.ad_soyad)
        .filter(Kullanici.silindi_mi.is_(False))
        .all()
    ):
        if idx_k and idx_k % 50 == 0:
            gevent_nefes_al()
        if _tr_kucuk(sat_ad) == hedef:
            return db.session.get(Kullanici, sat_id)
    return None


def _tedarikci_ve_katalog_senkronla(urun, silindi=False):
    kaynak = str(getattr(urun, "kaynak_tipi", "") or "")
    if not kaynak.startswith("tedarikci:"):
        return
    try:
        t_id = int(kaynak.split(":", 1)[1])
    except (TypeError, ValueError):
        return
    try:
        import tedarikci_havuzu as _th

        _th._sema_emin_ol()
        satir = db.session.get(_th.TedarikciUrunleri, t_id)
        if satir is None:
            return
        if silindi:
            if not bool(getattr(satir, "hakedis_odendi", False)):
                satir.durum = "silindi"
            oge_id = str(getattr(satir, "katalog_oge_id", "") or "")
            if oge_id:
                import katalog_havuzu as katalog

                with katalog._KILIT:
                    kayitlar = katalog._havuz()
                    kalan = [k for k in kayitlar if str(k.get("id") or "") != oge_id]
                    if len(kalan) != len(kayitlar):
                        katalog._yaz(katalog._HAVUZ_YOL, kalan)
                satir.katalog_oge_id = ""
        else:
            satir.urun_adi = str(urun.urun_adi or satir.urun_adi or "")[:200]
            satir.taban_fiyat = float(urun.acilis_fiyati or 0)
            satir.satis_fiyati = float(urun.hemen_al_fiyati or 0)
            satir.hedef_kategori = str(urun.dukkan_kodu or satir.hedef_kategori or "")[:120]
            oge_id = str(getattr(satir, "katalog_oge_id", "") or "")
            if oge_id:
                import katalog_havuzu as katalog

                with katalog._KILIT:
                    kayitlar = katalog._havuz()
                    degisti = False
                    for kayit in kayitlar:
                        if str(kayit.get("id") or "") == oge_id:
                            kayit["ad"] = satir.urun_adi
                            kayit["baslangic_fiyati"] = float(satir.taban_fiyat or 0)
                            kayit["hemen_al_fiyati"] = float(satir.satis_fiyati or 0)
                            kayit["dukkan"] = satir.hedef_kategori
                            degisti = True
                            break
                    if degisti:
                        katalog._yaz(katalog._HAVUZ_YOL, kayitlar)
    except Exception as hata:
        print(f"[SENKRON] tedarikci/katalog guncelleme atlandi: {hata}", flush=True)
from moduller.web_panel.modeller import (
    Ayar,
    Elestiri,
    IcerikMaddesi,
    Kullanici,
    Muzik,
    OnTeklif,
    SepetItem,
    SikayetOneri,
    Teklif,
    Urun,
    UrunAlimSozlesmesi,
    UrunTakip,
    _KURUMSAL_ALANLAR,
    _KURUMSAL_VARSAYILAN,
    _iban_denetim_yaz,
    _urun_kolon_adlari,
    icerik_maddeleri_onbellek_sil,
    icerik_maddelerini_hazirla,
    icerik_maddelerini_oku,
    icerik_maddesi_sozlugu,
    kurumsal_bilgileri_oku,
    kurumsal_bilgileri_yaz,
)


def _uye_satiri(kullanici):
    return {
        "id": kullanici.id,
        "ad_soyad": kullanici.ad_soyad or "",
        "telefon": kullanici.telefon or "",
        "email": kullanici.email or "",
        "adres": kullanici.adres or "",
        "durum": kullanici.durum or "",
    }


@app.route("/admin", methods=["GET"])
@admin_required
def admin_panel():
    t0 = time.perf_counter()
    dukkan = dukkan_dogrula(request.args.get("dukkan", "diger"))
    t_dukkan = time.perf_counter()
    oturum_bilgisi = {
        "is_admin": bool(session.get("is_admin")),
        "admin_2fa_ok": bool(session.get("admin_2fa_ok")),
    }
    t_oturum = time.perf_counter()
    gevent_nefes_al()
    html_icerik = render_template(
        "admin.html",
        siradaki_lot=1,
        secili_dukkan=dukkan,
        dukkanlar=DUKKANLAR,
        oturum_bilgisi=oturum_bilgisi,
    )
    t_render = time.perf_counter()
    dukkan_ms = (t_dukkan - t0) * 1000.0
    oturum_ms = (t_oturum - t_dukkan) * 1000.0
    render_ms = (t_render - t_oturum) * 1000.0
    toplam_ms = (t_render - t0) * 1000.0
    if toplam_ms > 50.0:
        print(
            f"[ADMIN_PERF] GET /admin yavas: toplam={toplam_ms:.2f}ms "
            f"(dukkan={dukkan_ms:.2f}ms oturum={oturum_ms:.2f}ms render={render_ms:.2f}ms)",
            flush=True,
        )
    yanit = Response(html_icerik, mimetype="text/html; charset=utf-8")
    yanit.headers["Cache-Control"] = "private, no-store"
    yanit.headers["X-Admin-Render-Ms"] = f"{toplam_ms:.2f}"
    yanit.headers["Server-Timing"] = (
        f"dukkan;dur={dukkan_ms:.2f}, oturum;dur={oturum_ms:.2f}, "
        f"render;dur={render_ms:.2f}, total;dur={toplam_ms:.2f}"
    )
    return yanit


@app.route("/api/admin/siradaki-lot", methods=["GET"])
@admin_required
def admin_siradaki_lot_api():
    """Sıradaki lot numarasını 1.5 sn zaman aşımı korumasıyla asenkron döner."""
    t0 = time.perf_counter()
    dukkan = dukkan_dogrula(request.args.get("dukkan", "diger"))
    siradaki_lot = 1
    zaman_asimi = _gevent.Timeout(1.5, False) if _gevent is not None else None
    if zaman_asimi is not None:
        zaman_asimi.start()
    try:
        if not IS_SQLITE:
            db.session.execute(text("SET LOCAL lock_timeout = '1000ms'"))
            db.session.execute(text("SET LOCAL statement_timeout = '1200ms'"))
        en_yuksek_lot = (
            db.session.query(func.max(Urun.lot_no))
            .filter(Urun.dukkan_kodu == dukkan, Urun.silindi_mi.is_(False))
            .scalar()
        )
        siradaki_lot = (int(en_yuksek_lot) + 1) if en_yuksek_lot else 1
    except BaseException as hata:
        try:
            db.session.rollback()
        except Exception:
            pass
        print(f"[ADMIN_PERF] siradaki-lot yedek=1 ({dukkan}): {hata}", flush=True)
        siradaki_lot = 1
    finally:
        if zaman_asimi is not None:
            zaman_asimi.cancel()
        try:
            db.session.remove()
        except Exception:
            pass
    sure_ms = (time.perf_counter() - t0) * 1000.0
    return jsonify({
        "success": True,
        "dukkan": dukkan,
        "siradaki_lot": siradaki_lot,
        "sure_ms": round(sure_ms, 2),
    })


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
    for idx_y, kayit in enumerate(kayitlar):
        if idx_y and idx_y % 50 == 0:
            gevent_nefes_al()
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
        satislar = [satir for satir in urunler if str(satir.get("durum") or "") in ("Satıldı", "satildi")]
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
        return send_file(io.BytesIO(ham), as_attachment=True, download_name=ad, mimetype="application/json")
    except Exception as hata:
        print(f"[ADMIN] yedek hatasi: {hata}", flush=True)
        return jsonify({"success": False, "mesaj": "Yedek oluşturulamadı."}), 500


@app.route("/admin/uyeler", methods=["GET"])
@admin_required
def admin_uyeler():
    try:
        if not IS_SQLITE:
            db.session.execute(text("SET LOCAL lock_timeout = '1500ms'"))
            db.session.execute(text("SET LOCAL statement_timeout = '3000ms'"))
        kayitlar = Kullanici.query.filter(Kullanici.silindi_mi.is_(False)).order_by(Kullanici.id.desc()).limit(400).all()
        return jsonify({"success": True, "uyeler": [_uye_satiri(k) for k in kayitlar]})
    except Exception as hata:
        db.session.rollback()
        print(f"[ADMIN] uye listeleme hatasi: {hata}", flush=True)
        return jsonify({"success": False, "uyeler": [], "mesaj": "Veritabanı şu an meşgul, lütfen yeniden deneyin."}), 200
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
        if Kullanici.query.filter(Kullanici.silindi_mi.is_(False), Kullanici.id != kayit_id, Kullanici.telefon == tel).first():
            return jsonify({"success": False, "mesaj": "Bu telefon başka bir üyede kayıtlı."})
        if mail and Kullanici.query.filter(Kullanici.silindi_mi.is_(False), Kullanici.id != kayit_id, func.lower(Kullanici.email) == mail.lower()).first():
            return jsonify({"success": False, "mesaj": "Bu e-posta başka bir üyede kayıtlı."})
        if kayit_id:
            kullanici = db.session.get(Kullanici, kayit_id)
            if not kullanici or kullanici.silindi_mi:
                return jsonify({"success": False, "mesaj": "Üye bulunamadı."})
        else:
            kullanici = Kullanici(ad_soyad=ad, telefon=tel, email=mail, adres=adres, onayli_mi=True, is_verified=True, durum="onayli", sozlesme_onay=True, puan=100.0)
            db.session.add(kullanici)
        kullanici.ad_soyad = ad
        kullanici.telefon = tel
        kullanici.email = mail
        kullanici.adres = adres
        db.session.commit()
        return jsonify({"success": True, "mesaj": "Üye kaydedildi.", "uye": _uye_satiri(kullanici)})
    except Exception as hata:
        db.session.rollback()
        print(f"[ADMIN] uye kaydet hatasi: {hata}", flush=True)
        return jsonify({"success": False, "mesaj": "Üye kaydedilemedi."}), 500
    finally:
        db.session.remove()


@app.route("/admin/icerik-maddeleri", methods=["GET"])
@admin_required
def admin_icerik_maddeleri():
    try:
        return jsonify({"success": True, "rehber": icerik_maddelerini_oku("rehber"), "kural": icerik_maddelerini_oku("kural")})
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
            son = IcerikMaddesi.query.filter_by(tur=tur).order_by(IcerikMaddesi.sira.desc()).first()
            satir = IcerikMaddesi(tur=tur, sira=(son.sira + 1) if son else 1)
            db.session.add(satir)
        satir.baslik = baslik[:200]
        satir.metin = metin
        db.session.commit()
        icerik_maddeleri_onbellek_sil()
        return jsonify({"success": True, "madde": icerik_maddesi_sozlugu(satir)})
    except Exception as hata:
        db.session.rollback()
        print(f"[ADMIN] icerik kaydet hatasi: {hata}", flush=True)
        return jsonify({"success": False, "mesaj": "İçerik maddesi kaydedilemedi."}), 500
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
        kalan = IcerikMaddesi.query.filter_by(tur=tur).order_by(IcerikMaddesi.sira.asc(), IcerikMaddesi.id.asc()).all()
        for sira, kayit in enumerate(kalan, start=1):
            kayit.sira = sira
        db.session.commit()
        icerik_maddeleri_onbellek_sil()
        return jsonify({"success": True})
    except Exception as hata:
        db.session.rollback()
        print(f"[ADMIN] icerik sil hatasi: {hata}", flush=True)
        return jsonify({"success": False, "mesaj": "İçerik maddesi silinemedi."}), 500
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
        satirlar = IcerikMaddesi.query.filter_by(tur=tur).order_by(IcerikMaddesi.sira.asc(), IcerikMaddesi.id.asc()).all()
        yer = next((i for i, satir in enumerate(satirlar) if satir.id == kayit_id), -1)
        hedef = yer + yon
        if yer < 0 or hedef < 0 or hedef >= len(satirlar):
            return jsonify({"success": True, "maddeler": [icerik_maddesi_sozlugu(s) for s in satirlar]})
        satirlar[yer], satirlar[hedef] = satirlar[hedef], satirlar[yer]
        for sira, satir in enumerate(satirlar, start=1):
            satir.sira = sira
        db.session.commit()
        icerik_maddeleri_onbellek_sil()
        return jsonify({"success": True, "maddeler": [icerik_maddesi_sozlugu(s) for s in satirlar]})
    except Exception as hata:
        db.session.rollback()
        print(f"[ADMIN] icerik sirala hatasi: {hata}", flush=True)
        return jsonify({"success": False, "mesaj": "Sıralama güncellenemedi."}), 500
    finally:
        db.session.remove()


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
        if not IS_SQLITE:
            db.session.execute(text("SET LOCAL lock_timeout = '1500ms'"))
            db.session.execute(text("SET LOCAL statement_timeout = '3000ms'"))
        dukkan = dukkan_dogrula(request.args.get("dukkan", "gumus"))
        arama = (request.args.get("arama") or "").strip()
        kategori = (request.args.get("kategori") or "").strip()
        try:
            limit = max(1, min(100, int(request.args.get("limit", 100) or 100)))
        except (TypeError, ValueError):
            limit = 100
        try:
            sayfa = max(1, int(request.args.get("sayfa", 1) or 1))
        except (TypeError, ValueError):
            sayfa = 1
        offset = (sayfa - 1) * limit
        sorgu = Urun.query.filter(
            Urun.dukkan_kodu == dukkan,
            or_(Urun.silindi_mi.is_(False), Urun.silindi_mi.is_(None)),
            or_(Urun.durum.is_(None), ~Urun.durum.in_(("Satıldı", "satildi"))),
        )
        if kategori and kategori != "Tüm Kategoriler":
            sorgu = sorgu.filter(or_(Urun.kategori == kategori, Urun.kategori.ilike(f"%{kategori}%")))
        if arama:
            if arama.isdigit():
                sorgu = sorgu.filter(or_(Urun.lot_no == int(arama), Urun.urun_adi.ilike(f"%{arama}%")))
            else:
                sorgu = sorgu.filter(Urun.urun_adi.ilike(f"%{arama}%"))
        urunler = sorgu.order_by(Urun.lot_no.asc(), Urun.id.asc()).offset(offset).limit(limit).all()
        gevent_nefes_al()
        cikti = []
        for idx_u, u in enumerate(urunler, 1):
            gevent_dongu_nefes(idx_u, 50)
            cikti.append(u.to_dict(hafif=False))
        return jsonify({
            "success": True,
            "dukkan": dukkan,
            "sayfa": sayfa,
            "limit": limit,
            "urunler": cikti,
        })
    except Exception as e:
        db.session.rollback()
        print(f"[VITRIN_API] katalog listeleme hatasi: {e}", flush=True)
        return jsonify({"success": False, "urunler": [], "hata": "Ürünler yüklenemedi."}), 200
    finally:
        db.session.remove()


@app.route("/durum-getir", methods=["GET"])
@admin_required
def durum_getir():
    from moduller.yayin_koprusu.mezat_motoru import dukkan_canli_mi, dukkan_kalici_durum, dukkan_otonom_mu

    dukkan = dukkan_dogrula(request.args.get("dukkan", "diger"))
    oda = odalar[dukkan]
    try:
        if not IS_SQLITE:
            db.session.execute(text("SET LOCAL lock_timeout = '1500ms'"))
            db.session.execute(text("SET LOCAL statement_timeout = '3000ms'"))
        aktif_urun_obj = db.session.get(Urun, oda["aktif_urun_id"]) if oda["aktif_urun_id"] else None
        aktif_urun = aktif_urun_obj.to_dict() if (aktif_urun_obj and not aktif_urun_obj.silindi_mi) else None
        gevent_nefes_al()
        urunler_db = (
            Urun.query.filter(Urun.dukkan_kodu == dukkan, Urun.silindi_mi.is_(False), Urun.durum != "Satıldı")
            .order_by(Urun.lot_no.asc()).limit(40).all()
        )
        urunler = [u.to_dict(hafif=True) for u in urunler_db]
        gevent_nefes_al()
        tum_kullanicilar = Kullanici.query.filter(Kullanici.silindi_mi.is_(False)).order_by(Kullanici.id.desc()).limit(50).all()
        baglanti_ozeti = {}
        try:
            from moduller.sosyal_uyelik_kilidi.depo import uye_sosyal_ozeti

            baglanti_ozeti = uye_sosyal_ozeti(k.id for k in tum_kullanicilar)
        except Exception:
            db.session.rollback()
            baglanti_ozeti = {}
        kullanici_tel_map = {k.id: (k.telefon or "-") for k in tum_kullanicilar}
        kullanici_adres_map = {k.id: (k.adres or "") for k in tum_kullanicilar}
        def _ip_maskele(ip_deger):
            metin = str(ip_deger or "").strip()
            return "***.***.***" if metin and metin != "-" else "-"

        musteriler = [
            {
                "id": m.id, "ad": m.ad_soyad or "İsimsiz",
                "baglanti_kodu": (baglanti_ozeti.get(m.id) or {}).get("kod") or "",
                "sosyal": (baglanti_ozeti.get(m.id) or {}).get("nikler") or {},
                "tel": m.telefon or "-",
                "mail": m.email or "-", "adres": m.adres or "-", "bonus": m.bonus or 0.0,
                "puan": m.puan if m.puan is not None else 100.0, "onayli_mi": bool(m.onayli_mi),
                "durum": m.durum or "bekliyor", "ip": _ip_maskele(m.ip_adresi),
            }
            for m in tum_kullanicilar
        ]
        gevent_nefes_al()
        satilan_urunler = (
            Urun.query.filter(or_(Urun.durum == "Satıldı", Urun.durum == "satildi"), Urun.silindi_mi.is_(False))
            .order_by(Urun.id.desc()).limit(200).all()
        )
        gevent_nefes_al()
        satis_anlari = {}
        try:
            if satilan_urunler and "satis_tarihi" in _urun_kolon_adlari():
                from sqlalchemy import bindparam

                idler = [int(u.id) for u in satilan_urunler]
                with db.session.begin_nested():
                    sorgu = text("SELECT id, satis_tarihi FROM urun WHERE id IN :idler").bindparams(bindparam("idler", expanding=True))
                    for satir in db.session.execute(sorgu, {"idler": idler}):
                        satis_anlari[int(satir[0])] = satir[1]
        except Exception:
            satis_anlari = {}
        eksik_kazananlar = sorted({int(u.kazanan_id) for u in satilan_urunler if u.kazanan_id and int(u.kazanan_id) not in kullanici_tel_map})
        if eksik_kazananlar:
            for kisi in Kullanici.query.filter(Kullanici.id.in_(eksik_kazananlar)).all():
                kullanici_tel_map[kisi.id] = kisi.telefon or "-"
                kullanici_adres_map[kisi.id] = kisi.adres or ""
        gruplanmis_dosyalar = {}
        for idx_s, u in enumerate(satilan_urunler):
            if idx_s and idx_s % 25 == 0:
                gevent_nefes_al()
            m_adi = (u.kazanan_adi or "").strip()
            if not m_adi or m_adi.lower() in ["yok", "none", "-", ""]:
                continue
            grup_anahtari = str(u.kazanan_id) if u.kazanan_id else m_adi
            if grup_anahtari not in gruplanmis_dosyalar:
                gruplanmis_dosyalar[grup_anahtari] = {
                    "musteri_id": u.kazanan_id, "musteri_adi": m_adi,
                    "telefon": kullanici_tel_map.get(u.kazanan_id, "-"), "urunler": [], "toplam_tutar": 0.0,
                }
            satiss_fiyati = float(u.guncel_fiyat if (u.guncel_fiyat and u.guncel_fiyat > 0) else (u.acilis_fiyati or 0))
            gruplanmis_dosyalar[grup_anahtari]["urunler"].append({
                "urun_id": u.id, "lot": u.lot_no, "dukkan": u.dukkan_kodu or "gumus",
                "urun_adi": u.urun_adi, "musteri_adi": m_adi, "fiyat": satiss_fiyati,
                "kargo_firmasi": u.kargo_firmasi or "", "kargo_takip_no": u.kargo_takip_no or "",
                "kargo_barkod_url": getattr(u, "kargo_barkod_url", None) or "",
            })
            if u.id in satis_anlari and satis_anlari[u.id] is not None:
                gruplanmis_dosyalar[grup_anahtari].setdefault("_anlar", []).append(satis_anlari[u.id])
            gruplanmis_dosyalar[grup_anahtari]["toplam_tutar"] += satiss_fiyati
        try:
            from moduller.web_panel.coklu_stok_satislari import coklu_stok_satislari

            with db.session.begin_nested():
                coklu_kalemler = coklu_stok_satislari(satilan_urunler)
        except Exception as hata:
            coklu_kalemler = []
            print(f"[DURUM_GETIR] coklu stok satislari okunamadi: {hata}", flush=True)
        for kalem in coklu_kalemler:
            kisi = kalem["kullanici"]
            u = kalem["urun"]
            grup_anahtari = str(kisi.id)
            if grup_anahtari not in gruplanmis_dosyalar:
                kullanici_tel_map.setdefault(kisi.id, kisi.telefon or "-")
                kullanici_adres_map.setdefault(kisi.id, kisi.adres or "")
                gruplanmis_dosyalar[grup_anahtari] = {
                    "musteri_id": kisi.id, "musteri_adi": kisi.ad_soyad or "İsimsiz",
                    "telefon": kisi.telefon or "-", "urunler": [], "toplam_tutar": 0.0,
                }
            gruplanmis_dosyalar[grup_anahtari]["urunler"].append({
                "urun_id": u.id, "lot": u.lot_no, "dukkan": u.dukkan_kodu or "gumus",
                "urun_adi": u.urun_adi, "musteri_adi": kisi.ad_soyad or "", "fiyat": float(kalem["fiyat"]),
                "kargo_firmasi": u.kargo_firmasi or "", "kargo_takip_no": u.kargo_takip_no or "",
                "kargo_barkod_url": getattr(u, "kargo_barkod_url", None) or "",
                "coklu_stok": True, "satis_kayit_id": kalem.get("kayit_id"),
            })
            if kalem.get("an") is not None:
                gruplanmis_dosyalar[grup_anahtari].setdefault("_anlar", []).append(kalem["an"])
            gruplanmis_dosyalar[grup_anahtari]["toplam_tutar"] += float(kalem["fiyat"])
        toplam_ciro = round(sum(float(g.get("toplam_tutar") or 0) for g in gruplanmis_dosyalar.values()), 2)
        on_teklif_listesi = OnTeklif.query.filter_by(dukkan_kodu=dukkan).order_by(OnTeklif.id.desc()).limit(40).all()
        on_teklif_urun_idler = [ot.urun_id for ot in on_teklif_listesi]
        ilgili_urunler = {u.id: u for u in Urun.query.filter(Urun.id.in_(on_teklif_urun_idler)).all()} if on_teklif_urun_idler else {}
        on_teklifler = []
        for ot in on_teklif_listesi:
            u = ilgili_urunler.get(ot.urun_id)
            if u and (u.durum == "Satıldı" or u.silindi_mi):
                continue
            on_teklifler.append({
                "id": ot.id, "urun_id": ot.urun_id, "lot": u.lot_no if u else "-",
                "urun_adi": u.urun_adi if u else "Arşivlenmiş Ürün",
                "musteri_adi": ot.musteri_adi, "teklif": ot.teklif, "zaman": getattr(ot, "zaman", ""),
            })
        muzikler = [m.url for m in Muzik.query.limit(20).all()]
        from lojistik_sevkiyat import lojistik_dosya_ozeti

        gevent_nefes_al()
        dosya_listesi = []
        for idx_g, grup in enumerate(gruplanmis_dosyalar.values()):
            if idx_g and idx_g % 15 == 0:
                gevent_nefes_al()
            anlar = grup.pop("_anlar", [])
            grup["lojistik"] = lojistik_dosya_ozeti(
                grup.get("musteri_id"), grup.get("musteri_adi"), anlar,
                [satir.get("urun_id") for satir in grup.get("urunler") or []],
                grup.get("telefon") or "", kullanici_adres_map.get(grup.get("musteri_id")) or "",
            )
            dosya_listesi.append(grup)
        satilan_hafif = []
        for idx_sh, u in enumerate(satilan_urunler):
            if idx_sh and idx_sh % 25 == 0:
                gevent_nefes_al()
            satilan_hafif.append(u.to_dict(hafif=True))
        _oturumu_kapat = db.session.remove
        _oturumu_kapat()
        gevent_nefes_al()
        return jsonify({
            "dukkan": dukkan, "durum": oda["durum"]["durum"], "sure_bitis": oda["durum"]["sure_bitis"],
            "pey": oda["durum"]["pey"], "kazanan": oda["durum"]["kazanan"], "kazanan_id": oda["durum"].get("kazanan_id"),
            "aktif_urun": aktif_urun, "urunler": urunler, "musteriler": musteriler,
            "satilan_urunler": satilan_hafif,
            "gruplanmis_dosyalar": dosya_listesi, "toplam_ciro": toplam_ciro, "on_teklifler": on_teklifler, "muzik_listesi": muzikler,
            "otonom_aktif": dukkan_otonom_mu(dukkan), "canli": dukkan_canli_mi(dukkan),
            "otonom_hata": (dukkan_kalici_durum.oku(dukkan).get("son_hata") or "") if dukkan_kalici_durum is not None else "",
        })
    except Exception as e:
        db.session.rollback()
        print("DURUM_GETIR_HATA:", e)
        return jsonify({"error": "Durum yüklenemedi.", "urunler": []}), 200
    finally:
        db.session.remove()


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
            return jsonify({"success": False, "mesaj": "Teslim eden adı, TC ve Ürün adı zorunludur!"}), 400
        yeni_no = f"HLCS-{int(time.time())}"
        yeni_sozlesme = UrunAlimSozlesmesi(
            sozlesme_no=yeni_no, teslim_eden_ad=teslim_eden, teslim_eden_tc=tc, teslim_eden_tel=tel,
            teslim_eden_iban=veri.get("iban", ""), teslim_eden_adres=veri.get("adres", ""),
            urun_adi=urun_ad, kategori=veri.get("kategori", "Antika"),
            ekspertiz_notu=veri.get("ekspertiz_notu", ""),
            tahmini_deger=float(veri.get("tahmini_deger") or 0.0),
            komisyon_orani=float(veri.get("komisyon") or 15.0), yasal_taahhut=True,
        )
        db.session.add(yeni_sozlesme)
        db.session.commit()
        return jsonify({"success": True, "mesaj": "Sözleşme başarıyla kaydedildi.", "sozlesme_no": yeni_no, "id": yeni_sozlesme.id})
    except Exception as e:
        db.session.rollback()
        print(f"[SOZLESME] ekleme hatasi: {e}", flush=True)
        return jsonify({"success": False, "mesaj": "Sözleşme kaydedilemedi."}), 500


@app.route("/admin/sozlesmeler-listele", methods=["GET"])
@admin_required
def admin_sozlesmeler_listele():
    try:
        liste = UrunAlimSozlesmesi.query.order_by(UrunAlimSozlesmesi.id.desc()).limit(100).all()
        return jsonify({
            "success": True,
            "sozlesmeler": [
                {
                    "id": s.id, "no": s.sozlesme_no, "ad": s.teslim_eden_ad, "tc": _tc_maskele(s.teslim_eden_tc),
                    "tel": s.teslim_eden_tel, "urun": s.urun_adi, "deger": s.tahmini_deger,
                    "komisyon": s.komisyon_orani,
                    "tarih": s.olusturma_tarihi.strftime("%d.%m.%Y %H:%M") if s.olusturma_tarihi else "-",
                }
                for s in liste
            ],
        })
    except Exception as e:
        print(f"[SOZLESME] listeleme hatasi: {e}", flush=True)
        return jsonify({"success": False, "sozlesmeler": [], "hata": "Sözleşmeler listelenemedi."})


@app.route("/admin/sozlesme-detay/<int:sozlesme_id>", methods=["GET"])
@admin_required
def admin_sozlesme_detay(sozlesme_id):
    s = db.session.get(UrunAlimSozlesmesi, sozlesme_id)
    if not s:
        return jsonify({"success": False, "mesaj": "Belge bulunamadı."}), 404
    return jsonify({
        "success": True,
        "sozlesme": {
            "id": s.id, "no": s.sozlesme_no, "ad": s.teslim_eden_ad, "tc": _tc_maskele(s.teslim_eden_tc),
            "tel": s.teslim_eden_tel, "iban": _iban_maskele(s.teslim_eden_iban), "adres": s.teslim_eden_adres,
            "urun": s.urun_adi, "kategori": s.kategori, "ekspertiz_notu": s.ekspertiz_notu,
            "deger": s.tahmini_deger, "komisyon": s.komisyon_orani,
            "tarih": s.olusturma_tarihi.strftime("%d.%m.%Y") if s.olusturma_tarihi else "-",
        },
    })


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
            kalan_en_yuksek = OnTeklif.query.filter_by(urun_id=urun_id).order_by(OnTeklif.teklif.desc()).first()
            urun = db.session.get(Urun, urun_id)
            if urun:
                urun.guncel_fiyat = float(kalan_en_yuksek.teklif) if kalan_en_yuksek else float(urun.acilis_fiyati or 0.0)
                db.session.commit()
            return jsonify({"success": True, "mesaj": "Ön teklif başarıyla silindi."})
        return jsonify({"success": False, "mesaj": "Ön teklif bulunamadı."}), 404
    except Exception as e:
        db.session.rollback()
        print(f"[ON_TEKLIF] silme hatasi: {e}", flush=True)
        return jsonify({"success": False, "mesaj": "Ön teklif silinemedi."}), 500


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
                en_yuksek = OnTeklif.query.filter_by(urun_id=urun.id).order_by(OnTeklif.teklif.desc()).first()
                if en_yuksek:
                    urun.guncel_fiyat = float(en_yuksek.teklif)
                    db.session.commit()
            return jsonify({"success": True, "mesaj": "Ön teklif güncellendi."})
        return jsonify({"success": False, "mesaj": "Ön teklif bulunamadı."}), 404
    except Exception as e:
        db.session.rollback()
        print(f"[ON_TEKLIF] guncelleme hatasi: {e}", flush=True)
        return jsonify({"success": False, "mesaj": "Ön teklif güncellenemedi."}), 500


_GELIVER_FIRMA_KODLARI = {
    "yurtiçi kargo": "YURTICI_STANDART", "yurtici kargo": "YURTICI_STANDART", "yurtiçi": "YURTICI_STANDART",
    "aras kargo": "ARAS_STANDART", "aras": "ARAS_STANDART",
    "mng kargo": "MNG_STANDART", "mng": "MNG_STANDART",
    "kolay gelsin": "KOLAYGELSIN_STANDART", "hepsijet": "HEPSIJET_STANDART",
    "ptt kargo": "PTT_STANDART", "ptt": "PTT_STANDART",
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
        servis = str(teklif.get("providerServiceCode") or teklif.get("providerCode") or "").upper()
        if kok and kok in servis and teklif.get("id"):
            return str(teklif.get("id"))
    if en_ucuz:
        return en_ucuz
    if teklifler and teklifler[0].get("id"):
        return str(teklifler[0].get("id"))
    return ""


_TR_ILLER = (
    ("01", "Adana"), ("02", "Adıyaman"), ("03", "Afyonkarahisar"), ("04", "Ağrı"),
    ("05", "Amasya"), ("06", "Ankara"), ("07", "Antalya"), ("08", "Artvin"),
    ("09", "Aydın"), ("10", "Balıkesir"), ("11", "Bilecik"), ("12", "Bingöl"),
    ("13", "Bitlis"), ("14", "Bolu"), ("15", "Burdur"), ("16", "Bursa"),
    ("17", "Çanakkale"), ("18", "Çankırı"), ("19", "Çorum"), ("20", "Denizli"),
    ("21", "Diyarbakır"), ("22", "Edirne"), ("23", "Elazığ"), ("24", "Erzincan"),
    ("25", "Erzurum"), ("26", "Eskişehir"), ("27", "Gaziantep"), ("28", "Giresun"),
    ("29", "Gümüşhane"), ("30", "Hakkari"), ("31", "Hatay"), ("32", "Isparta"),
    ("33", "Mersin"), ("34", "İstanbul"), ("35", "İzmir"), ("36", "Kars"),
    ("37", "Kastamonu"), ("38", "Kayseri"), ("39", "Kırklareli"), ("40", "Kırşehir"),
    ("41", "Kocaeli"), ("42", "Konya"), ("43", "Kütahya"), ("44", "Malatya"),
    ("45", "Manisa"), ("46", "Kahramanmaraş"), ("47", "Mardin"), ("48", "Muğla"),
    ("49", "Muş"), ("50", "Nevşehir"), ("51", "Niğde"), ("52", "Ordu"),
    ("53", "Rize"), ("54", "Sakarya"), ("55", "Samsun"), ("56", "Siirt"),
    ("57", "Sinop"), ("58", "Sivas"), ("59", "Tekirdağ"), ("60", "Tokat"),
    ("61", "Trabzon"), ("62", "Tunceli"), ("63", "Şanlıurfa"), ("64", "Uşak"),
    ("65", "Van"), ("66", "Yozgat"), ("67", "Zonguldak"), ("68", "Aksaray"),
    ("69", "Bayburt"), ("70", "Karaman"), ("71", "Kırıkkale"), ("72", "Batman"),
    ("73", "Şırnak"), ("74", "Bartın"), ("75", "Ardahan"), ("76", "Iğdır"),
    ("77", "Yalova"), ("78", "Karabük"), ("79", "Kilis"), ("80", "Osmaniye"),
    ("81", "Düzce"),
)


def _tr_norm(metin):
    return (
        (metin or "")
        .replace("İ", "i")
        .replace("I", "i")
        .replace("ı", "i")
        .replace("Ş", "s")
        .replace("ş", "s")
        .replace("Ğ", "g")
        .replace("ğ", "g")
        .replace("Ü", "u")
        .replace("ü", "u")
        .replace("Ö", "o")
        .replace("ö", "o")
        .replace("Ç", "c")
        .replace("ç", "c")
        .lower()
        .strip()
    )


_TR_IL_HARITA = {_tr_norm(ad): (plaka, ad) for plaka, ad in _TR_ILLER}
_TR_IL_HARITA.update({"afyon": ("03", "Afyonkarahisar"), "icel": ("33", "Mersin"), "maras": ("46", "Kahramanmaraş"), "urfa": ("63", "Şanlıurfa"), "antep": ("27", "Gaziantep")})


def _adresten_il_ilce_coz(adres, fallback_il="İstanbul", fallback_plaka="34", fallback_ilce="Merkez"):
    ham = (adres or "").strip()
    if not ham:
        return fallback_il, fallback_plaka, fallback_ilce
    parcalar = [p.strip() for p in re.split(r"[/,\-\n|]+", ham) if p.strip()]
    bulunan_il = None
    bulunan_plaka = None
    bulunan_idx = -1
    for i in range(len(parcalar) - 1, -1, -1):
        norm = _tr_norm(parcalar[i])
        if norm in _TR_IL_HARITA:
            bulunan_plaka, bulunan_il = _TR_IL_HARITA[norm]
            bulunan_idx = i
            break
        for kelime in reversed(norm.split()):
            if kelime in _TR_IL_HARITA:
                bulunan_plaka, bulunan_il = _TR_IL_HARITA[kelime]
                bulunan_idx = i
                break
        if bulunan_il:
            break
    if not bulunan_il:
        return fallback_il, fallback_plaka, fallback_ilce
    ilce = fallback_ilce
    if bulunan_idx > 0:
        aday = parcalar[bulunan_idx - 1].strip()
        if aday and _tr_norm(aday) != _tr_norm(bulunan_il) and not aday.isdigit():
            kelimeler = aday.split()
            if len(kelimeler) > 2 or any(ch.isdigit() or ch in ".:;" for ch in aday):
                son_kelime = kelimeler[-1].strip(".,;:")
                if son_kelime and not son_kelime.isdigit():
                    aday = son_kelime
            if aday and len(aday) <= 40:
                ilce = aday[:40]
    return bulunan_il, bulunan_plaka, ilce


def _urun_belge_no(urun):
    dukkan = (getattr(urun, "dukkan_kodu", None) or "diger").strip().lower()
    lot_no = getattr(urun, "lot_no", None) or 0
    uid = getattr(urun, "id", None) or 0
    return f"HLCMZT-{dukkan}-{lot_no}-{uid}"


def _urun_satis_tarihi(urun):
    satis_dt = getattr(urun, "satis_tarihi", None)
    if isinstance(satis_dt, datetime):
        return satis_dt
    try:
        son_teklif = Teklif.query.filter_by(urun_id=urun.id).order_by(Teklif.id.desc()).first()
        if son_teklif and getattr(son_teklif, "tarih", None):
            return son_teklif.tarih
    except Exception:
        pass
    try:
        kolonlar = _urun_kolon_adlari()
        if "satis_tarihi" in kolonlar:
            deger = db.session.execute(text("SELECT satis_tarihi FROM urun WHERE id = :uid"), {"uid": urun.id}).scalar()
            if isinstance(deger, datetime):
                return deger
            if isinstance(deger, str) and deger.strip():
                for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
                    try:
                        return datetime.strptime(deger.strip()[:19], fmt)
                    except ValueError:
                        continue
    except Exception:
        pass
    return datetime.now()


def _geliver_gonderi_olustur(urun, firma):
    token = (os.environ.get("GELIVER_API_TOKEN") or "").strip()
    if not token:
        return None, "Geliver anahtarı tanımlı değil."
    gonderen = (os.environ.get("GELIVER_SENDER_ADDRESS_ID") or "").strip()
    if not gonderen:
        return None, "Geliver gönderen adresi eksik. GELIVER_SENDER_ADDRESS_ID tanımlayın veya takip numarasını elle girin."
    alici = db.session.get(Kullanici, urun.kazanan_id) if urun.kazanan_id else None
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
    il_adi, il_kodu, ilce_adi = _adresten_il_ilce_coz(adres)
    email = (alici.email if alici and alici.email else "") or "alici@hamidocanli.com"
    firma_kodu = _GELIVER_FIRMA_KODLARI.get((firma or "").strip().lower(), "YURTICI_STANDART")
    basliklar = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
    govde = {
        "senderAddressID": gonderen,
        "recipientAddress": {
            "name": ad[:80],
            "email": email[:120],
            "phone": telefon,
            "address1": adres[:240],
            "countryCode": "TR",
            "cityName": il_adi,
            "cityCode": il_kodu,
            "districtName": ilce_adi,
        },
        "length": "10", "width": "10", "height": "10", "distanceUnit": "cm", "weight": "1", "massUnit": "kg",
        "providerServiceCode": firma_kodu,
        "items": [{"title": (urun.urun_adi or "Mezat ürünü")[:120], "quantity": 1}],
        "order": {"orderNumber": _urun_belge_no(urun), "sourceIdentifier": "https://hamidocanli.com", "totalAmount": str(int(float(urun.guncel_fiyat or urun.acilis_fiyati or 0))), "totalAmountCurrency": "TRY"},
    }
    try:
        yanit = requests.post("https://api.geliver.io/api/v1/shipments", json=govde, headers=basliklar, timeout=25)
        try:
            paket = yanit.json()
        except ValueError:
            paket = {}
        if yanit.status_code >= 400:
            return None, _geliver_metin(paket, "message", "error", "mesaj") or ("Geliver gönderi oluşturamadı (HTTP %s)." % yanit.status_code)
        takip = _geliver_metin(paket, "trackingNumber", "trackingNo")
        etiket = _geliver_metin(paket, "labelURL", "labelUrl", "responsiveLabelURL")
        if takip or etiket:
            return {"takip_no": takip, "barkod_url": etiket}, ""
        teklif_id = _geliver_teklif_id(paket, firma_kodu)
        if not teklif_id:
            return None, "Geliver teklif döndürmedi. Takip numarasını elle girebilirsiniz."
        kabul = requests.post("https://api.geliver.io/api/v1/transactions", json={"offerID": teklif_id}, headers=basliklar, timeout=25)
        try:
            sonuc = kabul.json()
        except ValueError:
            sonuc = {}
        if kabul.status_code >= 400:
            return None, _geliver_metin(sonuc, "message", "error", "mesaj") or ("Geliver etiketi kesilemedi (HTTP %s)." % kabul.status_code)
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
            return jsonify({"success": False, "mesaj": hata or "Geliver gönderisi oluşturulamadı."}), 502
        takip = (gelen.get("takip_no") or "")[:100]
        if gelen.get("barkod_url"):
            barkod = gelen.get("barkod_url")
    elif not takip and not barkod:
        return jsonify({"success": False, "mesaj": "Takip numarası girin. Geliver anahtarı tanımlıysa alanı boş bırakabilirsiniz."}), 400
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
        "urun_id": urun.id, "kargo_firmasi": urun.kargo_firmasi or "",
        "takip_no": urun.kargo_takip_no or "", "kargo_barkod_url": getattr(urun, "kargo_barkod_url", None) or "",
    })


@app.route("/admin/lojistik/etiket", methods=["POST"])
@admin_required
def admin_lojistik_etiket():
    from lojistik_sevkiyat import etiket_html

    veri = request.get_json(silent=True) or {}
    try:
        return Response(etiket_html(veri), mimetype="text/html; charset=utf-8")
    except Exception:
        return jsonify({"success": False, "mesaj": "Etiket hazırlanamadı."}), 500


@app.route("/admin/lojistik/icmal", methods=["POST"])
@admin_required
def admin_lojistik_icmal():
    from lojistik_sevkiyat import icmal_html

    veri = request.get_json(silent=True) or {}
    koliler = veri.get("koliler") if isinstance(veri, dict) else []
    if not isinstance(koliler, list):
        koliler = []
    try:
        return Response(icmal_html(koliler[:200]), mimetype="text/html; charset=utf-8")
    except Exception:
        return jsonify({"success": False, "mesaj": "İcmal hazırlanamadı."}), 500


@app.route("/musteri-dosya-sil", methods=["POST"])
@admin_required
def musteri_dosya_sil():
    veri = request.json or {}
    ham_ad = (veri.get("musteri_adi") or "").strip()
    musteri_id = veri.get("musteri_id")
    if not ham_ad and not musteri_id:
        return jsonify({"success": False, "mesaj": "Müşteri bilgisi belirtilmedi."})
    try:
        hedef_kullanici = db.session.get(Kullanici, int(musteri_id)) if musteri_id else None
        if not hedef_kullanici and ham_ad:
            hedef_kullanici = _tr_kullanici_bul(ham_ad)
        if hedef_kullanici:
            try:
                from moduller.web_panel.coklu_stok_satislari import coklu_stok_geri_al, coklu_stok_satislari

                satilan_haric = (
                    Urun.query.filter(or_(Urun.durum == "Satıldı", Urun.durum == "satildi"), Urun.silindi_mi.is_(False))
                    .order_by(Urun.id.desc()).limit(200).all()
                )
                # Çoklu stoklu satışlar sepet silinmeden önce stoğa iade edilir.
                coklu_stok_geri_al(
                    [k for k in coklu_stok_satislari(satilan_haric) if k["kullanici"].id == hedef_kullanici.id]
                )
            except Exception as hata:
                print(f"[ADMIN] coklu stok iadesi atlandi: {hata}", flush=True)
            SepetItem.query.filter_by(musteri_id=hedef_kullanici.id).delete()
            satilanlar = Urun.query.filter(or_(Urun.durum == "Satıldı", Urun.durum == "satildi"), Urun.silindi_mi.is_(False), Urun.kazanan_id == hedef_kullanici.id).all()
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
        return jsonify({"success": True, "mesaj": "Müşterinin tüm dosyası sıfırlandı ve ürünler havuza alındı."})
    except Exception as e:
        db.session.rollback()
        print(f"[ADMIN] musteri dosya sifirlama hatasi: {e}", flush=True)
        return jsonify({"success": False, "error": "İşlem tamamlanamadı."}), 500


@app.route("/api/cloudinary-imza", methods=["POST"])
@admin_required
def cloudinary_imza():
    cloud_name = (os.environ.get("CLOUDINARY_CLOUD_NAME") or "").strip()
    api_key = (os.environ.get("CLOUDINARY_API_KEY") or "").strip()
    api_secret = (os.environ.get("CLOUDINARY_API_SECRET") or "").strip()
    if not cloud_name or not api_key or not api_secret:
        return jsonify({"success": False, "mesaj": "Cloudinary anahtarları eksik. CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY ve CLOUDINARY_API_SECRET tanımlı olmalı."}), 400
    timestamp = int(time.time())
    signature = hashlib.sha1(f"folder=halic-antik&timestamp={timestamp}{api_secret}".encode("utf-8")).hexdigest()
    return jsonify({"success": True, "cloud_name": cloud_name, "api_key": api_key, "timestamp": timestamp, "folder": "halic-antik", "signature": signature})


@app.route("/urun-ekle", methods=["POST"])
@admin_required
def urun_ekle():
    try:
        dukkan = dukkan_dogrula(request.form.get("dukkan", "gumus"))
        ham_adresler = request.form.getlist("medya_urls")
        fotograflar = []
        video_url = ""
        ses_url = ""
        video_uzantilari = (".mp4", ".mov", ".avi", ".webm", ".mkv", ".3gp", ".m4v")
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
            en_yuksek_lot = db.session.query(func.max(Urun.lot_no)).filter(Urun.dukkan_kodu == dukkan, Urun.silindi_mi.is_(False)).scalar()
            lot_no = (en_yuksek_lot + 1) if en_yuksek_lot else 1
        ted_id_raw = request.form.get("tedarikci_id")
        secili_tedarikci_id = int(ted_id_raw) if ted_id_raw and str(ted_id_raw).isdigit() else None
        yeni_urun = Urun(
            dukkan_kodu=dukkan, lot_no=lot_no, urun_adi=request.form.get("ad", "İsimsiz Ürün"),
            kategori=kategori_ad_temizle(request.form.get("kategori", "Genel")),
            acilis_fiyati=float(request.form.get("fiyat") or 0), guncel_fiyat=float(request.form.get("fiyat") or 0),
            hemen_al_fiyati=float(request.form.get("hemen_al_fiyat") or 0), tanitim_yazisi=request.form.get("tanitim_yazisi", ""),
            fotograflar=fotograflar, video=video_url, ses_dosyasi=ses_url, durum="Aktif", silindi_mi=False, tedarikci_id=secili_tedarikci_id,
        )
        if hasattr(yeni_urun, "eklenme_tarihi") and getattr(yeni_urun, "eklenme_tarihi", None) is None:
            yeni_urun.eklenme_tarihi = datetime.now()
        db.session.add(yeni_urun)
        db.session.commit()
        socketio.emit("yeni_urun_bildirimi", {"dukkan": dukkan, "lot": lot_no, "ad": yeni_urun.urun_adi, "fiyat": yeni_urun.acilis_fiyati, "mesaj": f"Yeni Eser Yayında: Lot #{lot_no} {yeni_urun.urun_adi} kataloğa eklendi!"})
        return jsonify({"success": True, "dukkan": dukkan, "lot_no": lot_no})
    except Exception as e:
        db.session.rollback()
        print(f"[URUN] ekleme hatasi: {e}", flush=True)
        return jsonify({"success": False, "mesaj": "Ürün eklenemedi."}), 500


@app.route("/urun-guncelle", methods=["POST"])
@admin_required
def urun_guncelle():
    veri = request.json or {}
    urun = db.session.get(Urun, veri.get("id"))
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
        urun.hemen_al_fiyati = float(veri.get("hemen_al_fiyat", urun.hemen_al_fiyati))
        urun.tanitim_yazisi = veri.get("tanitim_yazisi", urun.tanitim_yazisi)
        ted_val = veri.get("tedarikci_id")
        urun.tedarikci_id = int(ted_val) if ted_val and str(ted_val).isdigit() else None
        if oda["aktif_urun_id"] == urun.id:
            if eski_dukkan != yeni_dukkan:
                oda["aktif_urun_id"] = None
                oda["durum"].update({"durum": "Bekliyor", "sure_bitis": 0, "pey": 0, "kazanan": "Yok", "kazanan_id": None})
            elif oda["durum"]["pey"] == 0:
                oda["durum"]["pey"] = urun.acilis_fiyati
                urun.guncel_fiyat = urun.acilis_fiyati
        db.session.add(urun)
        _tedarikci_ve_katalog_senkronla(urun, silindi=False)
        db.session.commit()
        if oda["aktif_urun_id"] == urun.id and eski_dukkan == yeni_dukkan:
            from moduller.yayin_koprusu.mezat_motoru import sahneyi_herkese_yayinla

            sahneyi_herkese_yayinla(eski_dukkan, urun.to_dict())
        return jsonify({"success": True, "mesaj": "Ürün başarıyla güncellendi."})
    except Exception as e:
        db.session.rollback()
        print(f"[URUN] guncelleme hatasi: {e}", flush=True)
        return jsonify({"success": False, "mesaj": "Ürün güncellenemedi."}), 500


@app.route("/urun-sil", methods=["POST"])
@admin_required
def urun_sil():
    veri = request.json or {}
    urun = db.session.get(Urun, veri.get("id"))
    if urun:
        dukkan = urun.dukkan_kodu or "gumus"
        urun.silindi_mi = True
        urun.silinme_tarihi = suan_utc()
        if odalar[dukkan]["aktif_urun_id"] == urun.id:
            odalar[dukkan]["aktif_urun_id"] = None
            odalar[dukkan]["durum"].update({"durum": "Bekliyor", "sure_bitis": 0, "pey": 0, "kazanan": "Yok", "kazanan_id": None})
        _tedarikci_ve_katalog_senkronla(urun, silindi=True)
        db.session.commit()
        return jsonify({"success": True, "mesaj": "Ürün çöp kutusuna taşındı."})
    return jsonify({"success": False, "mesaj": "Ürün bulunamadı."})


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
            socketio.emit("kullanici_engellendi", {"kullanici_id": kullanici.id, "ban": True, "mesaj": BAN_MESAJI})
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


@app.route("/cop-kutusu-listele", methods=["GET"])
@admin_required
def cop_kutusu_listele():
    try:
        silinen_urunler = Urun.query.filter_by(silindi_mi=True).order_by(Urun.silinme_tarihi.desc()).limit(100).all()
        silinen_musteriler = Kullanici.query.filter_by(silindi_mi=True).order_by(Kullanici.silinme_tarihi.desc()).limit(100).all()
        return jsonify({
            "success": True,
            "urunler": [{"id": u.id, "lot": u.lot_no, "ad": u.urun_adi, "fiyat": u.acilis_fiyati, "silinme_tarihi": u.silinme_tarihi.strftime("%d.%m.%Y %H:%M") if u.silinme_tarihi else "-"} for u in silinen_urunler],
            "musteriler": [{"id": m.id, "ad": m.ad_soyad, "tel": m.telefon, "silinme_tarihi": m.silinme_tarihi.strftime("%d.%m.%Y %H:%M") if m.silinme_tarihi else "-"} for m in silinen_musteriler],
        })
    except Exception:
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
                    odalar[dukkan]["durum"].update({"durum": "Bekliyor", "sure_bitis": 0, "pey": 0, "kazanan": "Yok", "kazanan_id": None})
                _tedarikci_ve_katalog_senkronla(urun, silindi=True)
                db.session.delete(urun)
                db.session.commit()
                return jsonify({"success": True, "mesaj": "Ürün kalıcı olarak silindi."})
        elif tur == "musteri":
            kullanici = db.session.get(Kullanici, kayit_id)
            if kullanici:
                Teklif.query.filter_by(musteri_id=kullanici.id).delete()
                OnTeklif.query.filter_by(musteri_id=kullanici.id).delete()
                SepetItem.query.filter_by(musteri_id=kullanici.id).delete()
                UrunTakip.query.filter_by(musteri_id=kullanici.id).delete()
                db.session.delete(kullanici)
                db.session.commit()
                return jsonify({"success": True, "mesaj": "Müşteri kalıcı olarak silindi."})
    except Exception as e:
        db.session.rollback()
        print(f"[COP] kalici silme hatasi: {e}", flush=True)
        return jsonify({"success": False, "mesaj": "Kayıt silinemedi."}), 500
    return jsonify({"success": False, "mesaj": "Kayıt bulunamadı."})


@app.route("/cop-kutusunu-kalici-bosalt", methods=["POST"])
@admin_required
def cop_kutusunu_kalici_bosalt():
    try:
        urunler = Urun.query.filter(Urun.silindi_mi.is_(True)).all()
        adet = 0
        for urun in urunler:
            if adet and adet % 50 == 0:
                db.session.commit()
                gevent_nefes_al()
            dukkan = urun.dukkan_kodu or "gumus"
            Teklif.query.filter_by(urun_id=urun.id).delete()
            OnTeklif.query.filter_by(urun_id=urun.id).delete()
            SepetItem.query.filter_by(urun_id=urun.id).delete()
            UrunTakip.query.filter_by(urun_id=urun.id).delete()
            if dukkan in odalar and odalar[dukkan].get("aktif_urun_id") == urun.id:
                odalar[dukkan]["aktif_urun_id"] = None
                odalar[dukkan]["durum"].update({"durum": "Bekliyor", "sure_bitis": 0, "pey": 0, "kazanan": "Yok", "kazanan_id": None})
            _tedarikci_ve_katalog_senkronla(urun, silindi=True)
            db.session.delete(urun)
            adet += 1
        db.session.commit()
        return jsonify({"success": True, "silinen": adet, "mesaj": f"Çöp kutusundaki {adet} ürün kalıcı olarak silindi."})
    except Exception as hata:
        db.session.rollback()
        print(f"[COP] bosaltma hatasi: {hata}", flush=True)
        return jsonify({"success": False, "mesaj": "Çöp kutusu boşaltılamadı."}), 500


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
    if os.path.isdir("/var/data"):
        os.makedirs("/var/data", exist_ok=True)
        return "/var/data/muzik_istasyonlari.json"
    os.makedirs(os.path.join(basedir, "instance"), exist_ok=True)
    return os.path.join(basedir, "instance", "muzik_istasyonlari.json")


def _muzik_istasyon_varsayilan():
    return {kod: {"id": MUZIK_VARSAYILAN_VIDEO, "tur": "video", "ad": ad} for kod, ad in MUZIK_ISTASYON_SIRASI}


def _youtube_kimlik_ayikla(ham):
    metin = (ham or "").strip()
    if not metin:
        return "", "video"
    if ("playlist?list=" in metin or "/playlist?" in metin) and "list=" in metin:
        return metin.split("list=", 1)[1].split("&", 1)[0], "playlist"
    if "youtu.be/" in metin:
        return metin.split("youtu.be/", 1)[1].split("?")[0].split("&")[0].split("/")[0], "video"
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
    try:
        with open(_muzik_istasyon_dosyasi(), "r", encoding="utf-8") as f:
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
    with _MUZIK_ISTASYON_KILIT:
        with open(_muzik_istasyon_dosyasi(), "w", encoding="utf-8") as f:
            json.dump(istasyonlar, f, ensure_ascii=False, indent=2)
    return istasyonlar


def _muzik_istasyon_yayinla(istasyonlar, eski_video_id=None):
    socketio.emit("canli_muzik_istasyonlari", {"istasyonlar": istasyonlar})
    if eski_video_id:
        socketio.emit("canli_muzik_degisti", {"video_id": eski_video_id, "tur": "video", "kategori": "nostalji"})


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
                return jsonify({"success": False, "mesaj": f"{mevcut[kod]['ad']} için geçerli bir YouTube video veya liste kimliği girin."}), 400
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
    if os.path.isdir("/var/data"):
        os.makedirs("/var/data", exist_ok=True)
        return "/var/data/yeni_urun_haric.json"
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
    with _YENI_URUN_HARIC_KILIT:
        with open(_yeni_urun_haric_dosyasi(), "w", encoding="utf-8") as f:
            json.dump(sorted(kimlikler), f)
    return kimlikler


def _yeni_video_mu(yol):
    return str(yol or "").split("?", 1)[0].lower().endswith(_YENI_VIDEO_UZANTILARI)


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
    silinmedi_kosullari = [Urun.silindi_mi.is_(False), Urun.silindi_mi.is_(None)]
    if IS_SQLITE:
        silinmedi_kosullari.append(Urun.silindi_mi == 0)
    silinmedi = or_(*silinmedi_kosullari)
    satilmadi = or_(Urun.durum.is_(None), Urun.durum != "Satıldı")
    try:
        kolonlar = {kolon.name for kolon in Urun.__table__.columns}
    except Exception:
        kolonlar = set()
    if "satildi_mi" in kolonlar and hasattr(Urun, "satildi_mi"):
        satilmadi = or_(Urun.satildi_mi.is_(False), Urun.satildi_mi.is_(None), Urun.satildi_mi == 0)
    return Urun.query.filter(silinmedi, satilmadi)


def _yeni_urun_paketle(urun):
    fotolar = _yeni_medya_listesi(getattr(urun, "fotograflar", None))
    video = str(getattr(urun, "video", None) or "").strip()
    if not video:
        video = next((a for a in fotolar if _yeni_video_mu(a)), "")
    gorsel = next((a for a in fotolar if a and not _yeni_video_mu(a)), "")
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
        "id": urun.id, "baslik": baslik, "urun_adi": baslik, "ad": baslik, "gorsel": gorsel,
        "video_yolu": video, "video": video, "fotograflar": fotolar, "lot_no": lot, "lot": lot,
        "baslangic_fiyati": acilis, "fiyat": acilis, "dukkan_id": dukkan, "dukkan": dukkan,
        "dukkan_adi": DUKKANLAR.get(dukkan, {}).get("ad", dukkan), "yeni": True,
    }


def yeni_urunleri_getir():
    haric = yeni_urun_haric_oku()
    try:
        son_eklenenler = _yeni_urun_temel_sorgu().order_by(Urun.id.desc()).limit(YENI_URUN_HAVUZ).all()
    except Exception:
        db.session.rollback()
        son_eklenenler = Urun.query.order_by(Urun.id.desc()).limit(YENI_URUN_HAVUZ).all()
    havuz = []
    for idx_yu, urun in enumerate(son_eklenenler):
        if idx_yu and idx_yu % 25 == 0:
            gevent_nefes_al()
        if len(havuz) >= YENI_URUN_HAVUZ:
            break
        try:
            if urun is None or urun.id in haric or getattr(urun, "silindi_mi", 0) in (True, 1):
                continue
            if (getattr(urun, "durum", None) or "") == "Satıldı":
                continue
            if "satildi_mi" in {k.name for k in Urun.__table__.columns} and getattr(urun, "satildi_mi", False) in (True, 1):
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
    return {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif"}.get(_studyo_uzanti(ad), "image/jpeg")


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
        fiyat = max(0.0, float(veri.get("baslangic_fiyati") or 0))
    except (TypeError, ValueError):
        fiyat = 0.0
    try:
        hemen = max(0.0, float(veri.get("hemen_al_fiyati") or 0))
    except (TypeError, ValueError):
        hemen = 0.0
    return {
        "baslik": yazi("baslik")[:200], "malzeme": yazi("malzeme")[:100], "boyut": yazi("boyut")[:120],
        "secere": yazi("secere")[:300], "kondisyon": yazi("kondisyon")[:2000],
        "baslangic_fiyati": round(fiyat, 2), "hemen_al_fiyati": round(hemen, 2),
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
        govde = {"model": "gpt-4o-mini", "temperature": 0.4, "max_tokens": 700, "messages": mesajlar}
        if response_format:
            govde["response_format"] = response_format
        yanit = requests.post("https://api.openai.com/v1/chat/completions", headers={"Authorization": "Bearer " + anahtar, "Accept": "application/json"}, json=govde, timeout=30)
        if yanit.status_code != 200:
            raise RuntimeError("HTTP " + str(yanit.status_code) + ": " + (yanit.text or "").replace("\n", " ")[:500])
        secim = (yanit.json().get("choices") or [{}])[0]
        return (secim.get("message") or {}).get("content") or ""

    try:
        try:
            ham = _tamamla({"type": "json_object"})
        except Exception:
            ham = _tamamla(None)
    except Exception as e:
        print(f"[STUDYO] gorsel analiz hatasi: {e}", flush=True)
        return {}, "Görsel analizi tamamlanamadı."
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
            return jsonify({"success": False, "mesaj": "Şecere için bir ürün fotoğrafı seçin. Video ayrıca kaydedilir."}), 400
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
        print(f"[STUDYO] analiz istegi hatasi: {e}", flush=True)
        return jsonify({"success": False, "mesaj": "Görsel analizi yapılamadı."})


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
        return adres[: yer + len(damga)] + ("f_auto,q_auto:good,w_1080,c_limit/" if video_mu else "f_auto,q_auto,w_1200,c_limit/") + kuyruk

    try:
        dukkan = dukkan_dogrula(request.form.get("dukkan", "gumus"))
        baslik = (request.form.get("baslik") or "İsimsiz Ürün").strip()[:200]
        malzeme = (request.form.get("malzeme") or "Genel").strip()[:100] or "Genel"
        boyut = (request.form.get("boyut") or "").strip()
        secere = (request.form.get("secere") or "").strip()
        kondisyon = (request.form.get("kondisyon") or "").strip()
        try:
            fiyat = max(0.0, float(request.form.get("baslangic_fiyati") or 0))
        except (TypeError, ValueError):
            fiyat = 0.0
        try:
            hemen_al = max(0.0, float(request.form.get("hemen_al_fiyati") or 0))
        except (TypeError, ValueError):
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
                    gelen_adresler.extend(str(o or "").strip() for o in cozulen if str(o or "").strip())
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
                video_mu = _studyo_uzanti(temiz_ad) in _STUDYO_VIDEO
                url = _izleyici_url(url, video_mu)
                if video_mu and not video_url:
                    video_url = url
                fotograflar.append(url)
        if not fotograflar:
            return jsonify({"success": False, "mesaj": "En az bir fotoğraf veya video gerekli."}), 400
        en_yuksek_lot = db.session.query(func.max(Urun.lot_no)).filter(Urun.dukkan_kodu == dukkan, Urun.silindi_mi.is_(False)).scalar()
        lot_no = (en_yuksek_lot + 1) if en_yuksek_lot else 1
        tanitim = [s for s in ("Malzeme: " + malzeme if malzeme else "", "Ebat: " + boyut if boyut else "", "Şecere: " + secere if secere else "", kondisyon) if s]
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
            dukkan_kodu=dukkan, lot_no=lot_no, urun_adi=baslik, kategori=kategori_ad_temizle(malzeme),
            acilis_fiyati=fiyat, guncel_fiyat=fiyat, hemen_al_fiyati=hemen_al,
            tanitim_yazisi="\n".join(tanitim), fotograflar=fotograflar, video=video_url, ses_dosyasi="",
            durum="Aktif", silindi_mi=False, tedarikci_id=secili_tedarikci_id,
        )
        if hasattr(yeni_urun, "eklenme_tarihi") and getattr(yeni_urun, "eklenme_tarihi", None) is None:
            yeni_urun.eklenme_tarihi = datetime.now()
        db.session.add(yeni_urun)
        db.session.commit()
        return jsonify({"success": True, "lot_no": lot_no, "dukkan": dukkan, "id": yeni_urun.id})
    except Exception as e:
        db.session.rollback()
        print(f"[STUDYO] transfer hatasi: {e}", flush=True)
        return jsonify({"success": False, "mesaj": "Ürün stüdyodan aktarılamadı."}), 500


def _rapor_yolu():
    os.makedirs(app.instance_path, exist_ok=True)
    return os.path.join(app.instance_path, "mezat_raporu.xlsx")


def _bos_rapor_yaz(yol):
    import pandas as pd

    pd.DataFrame(columns=["Dükkan", "Lot No", "Ürün Adı", "Satış Fiyatı (TL)", "Alan Müşteri"]).to_excel(yol, index=False)


@app.route("/excel-indir", methods=["GET"])
@admin_required
def excel_indir():
    try:
        kayitli = _rapor_yolu()
        if os.path.isfile(kayitli):
            return send_file(kayitli, as_attachment=True, download_name="mezat_raporu.xlsx", mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        import pandas as pd

        satilanlar = Urun.query.filter(Urun.durum == "Satıldı", Urun.silindi_mi.is_(False)).all()
        gevent_nefes_al()
        musteriler = Kullanici.query.filter(Kullanici.silindi_mi.is_(False)).all()
        gevent_nefes_al()
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine="openpyxl") as writer:
            if satilanlar:
                satis_satirlari = []
                for idx_s, s in enumerate(satilanlar, 1):
                    gevent_dongu_nefes(idx_s, 50)
                    satis_satirlari.append({"Dükkan": s.dukkan_kodu, "Lot No": s.lot_no, "Ürün Adı": s.urun_adi, "Satış Fiyatı (TL)": s.guncel_fiyat, "Alan Müşteri": s.kazanan_adi})
                pd.DataFrame(satis_satirlari).to_excel(writer, sheet_name="Satilan_Urunler", index=False)
            if musteriler:
                musteri_satirlari = []
                for idx_m, m in enumerate(musteriler, 1):
                    gevent_dongu_nefes(idx_m, 50)
                    musteri_satirlari.append({"Ad Soyad": getattr(m, "ad_soyad", "-"), "Telefon": getattr(m, "telefon", "-"), "E-posta": getattr(m, "email", "-"), "Adres": getattr(m, "adres", "-"), "Durum": getattr(m, "durum", "-")})
                pd.DataFrame(musteri_satirlari).to_excel(writer, sheet_name="Musteriler", index=False)
        output.seek(0)
        return send_file(output, as_attachment=True, download_name=f"mezat_raporu_{suan_utc().strftime('%Y%m%d_%H%M%S')}.xlsx", mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    except Exception as e:
        print(f"[EXCEL] rapor hatasi: {e}", flush=True)
        return "Excel raporu oluşturulamadı.", 500


@app.route("/admin/bizimhesap-aktarim-excel", methods=["GET"])
@admin_required
def bizimhesap_aktarim_excel():
    kuyruk_dosyasi = (
        "/var/data/bizimhesap_kuyruk.json"
        if os.path.isdir("/var/data") and os.path.isfile("/var/data/bizimhesap_kuyruk.json")
        else "bizimhesap_kuyruk.json"
    )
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
        writer.writerow([datetime.now().strftime("%d.%m.%Y"), "LOT-ORNEK", "Örnek Alıcı", "05555555555", "Mezat Antika Lot", "1", "100.00", "20", "HAMİDOCANLI Satışı"])
    else:
        for item in satirlar:
            belge_no = item.get("belge_no") or f"LOT-{item.get('lot_no', '0')}"
            writer.writerow([item.get("tarih", datetime.now().strftime("%d.%m.%Y")), belge_no, item.get("alici", "Misafir"), item.get("telefon", "05555555555"), item.get("urun_adi", "Mezat Ürünü"), "1", f"{item.get('tutar', 0):.2f}", "20", f"Lot #{item.get('lot_no', '')} Mezat Satışı"])
    return Response(output.getvalue().encode("utf-8-sig"), mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=bizimhesap_satis_aktarim.csv"})


@app.route("/api/bizimhesap/siparisler.xml", methods=["GET"])
@admin_required
def bizimhesap_otomatik_xml():
    from xml.sax.saxutils import escape as xml_escape

    with app.app_context():
        satilanlar = Urun.query.filter(or_(Urun.durum == "Satıldı", Urun.durum == "satildi"), Urun.silindi_mi.is_(False)).order_by(Urun.id.desc()).limit(100).all()
        xml_lines = ['<?xml version="1.0" encoding="utf-8"?>', "<orders>"]
        for u in satilanlar:
            alici = db.session.get(Kullanici, u.kazanan_id) if u.kazanan_id else None
            alici_ad = xml_escape(str(alici.ad_soyad if alici and alici.ad_soyad else (u.kazanan_adi or "Misafir Alıcı")))
            alici_tel = xml_escape(str(alici.telefon if alici and alici.telefon else "05555555555"))
            alici_adres = xml_escape(str(alici.adres if alici and alici.adres else "Adres Bilgisi Alınacak"))
            alici_mail = xml_escape(str(alici.email if alici and alici.email else "info@hamidocanli.com"))
            urun_adi_xml = xml_escape(str(u.urun_adi or "Mezat Ürünü"))
            belge_no = xml_escape(_urun_belge_no(u))
            siparis_tarihi = _urun_satis_tarihi(u).strftime("%Y-%m-%d %H:%M:%S")
            fiyat = float(u.guncel_fiyat or u.acilis_fiyati or 0.0)
            xml_lines.append(
                f"""  <order>
    <id>{u.id}</id>
    <order_number>{belge_no}</order_number>
    <date>{siparis_tarihi}</date>
    <customer>
      <name>{alici_ad}</name>
      <phone>{alici_tel}</phone>
      <email>{alici_mail}</email>
      <address>{alici_adres}</address>
    </customer>
    <items>
      <item>
        <code>{belge_no}</code>
        <name>{urun_adi_xml}</name>
        <quantity>1</quantity>
        <price>{fiyat:.2f}</price>
        <tax_rate>20</tax_rate>
      </item>
    </items>
    <status>Approved</status>
  </order>"""
            )
        xml_lines.append("</orders>")
        return Response("\n".join(xml_lines), mimetype="application/xml; charset=utf-8")


@app.route("/wp-json", methods=["GET", "POST", "OPTIONS"])
@app.route("/wp-json/", methods=["GET", "POST", "OPTIONS"])
def wc_base_index():
    return jsonify({
        "name": "HAMİDOCANLI", "description": "Canlı Mezat Portalı",
        "url": request.host_url.rstrip("/"), "home": request.host_url.rstrip("/"),
        "namespaces": ["wc/v1", "wc/v2", "wc/v3"], "authentication": [],
        "routes": {"/wp-json": {"namespace": ""}, "/wp-json/wc/v3": {"namespace": "wc/v3"}, "/wp-json/wc/v3/orders": {"namespace": "wc/v3"}, "/wp-json/wc/v3/system_status": {"namespace": "wc/v3"}},
    }), 200


@app.route("/wp-json/wc/v3", methods=["GET", "POST", "OPTIONS"])
@app.route("/wp-json/wc/v3/", methods=["GET", "POST", "OPTIONS"])
def wc_v3_root():
    return jsonify({"namespace": "wc/v3", "routes": {"/wc/v3/orders": {"methods": ["GET", "POST"]}, "/wc/v3/system_status": {"methods": ["GET"]}}}), 200


@app.route("/wp-json/wc/v3/system_status", methods=["GET", "POST", "OPTIONS"])
def wc_system_status():
    return jsonify({
        "environment": {
            "home_url": request.host_url.rstrip("/"), "site_url": request.host_url.rstrip("/"),
            "version": "8.5.0", "log_directory": "/tmp/", "log_directory_writable": True,
            "wp_version": "6.4.3", "wp_multisite": False, "wp_memory_limit": 268435456, "wp_debug_mode": False,
            "wp_cron": True, "language": "tr_TR", "server_info": "Apache/2.4.41", "php_version": "8.1.0",
            "php_post_max_size": 134217728, "php_max_execution_time": 300, "php_max_input_vars": 10000,
            "curl_version": "7.68.0", "suhosin_installed": False, "max_upload_size": 134217728,
            "mysql_version": "8.0.35", "mysql_version_string": "8.0.35", "default_timezone": "UTC",
            "fsockopen_or_curl_enabled": True, "soapclient_enabled": True, "domdocument_enabled": True,
            "gzip_enabled": True, "mbstring_enabled": True, "remote_post_successful": True,
            "remote_post_response": 200, "remote_get_successful": True, "remote_get_response": 200,
        },
        "database": {"wc_database_version": "8.5.0"}, "active_plugins": [],
        "theme": {"name": "Storefront", "version": "4.5.0"},
        "settings": {"api_enabled": True, "force_ssl": True, "currency": "TRY"},
        "security": {"secure_connection": True, "hide_errors": True},
    }), 200


@app.route("/wp-json/wc/v3/orders", methods=["GET", "POST", "OPTIONS"])
@admin_required
def wc_orders():
    with app.app_context():
        satilanlar = Urun.query.filter(or_(Urun.durum == "Satıldı", Urun.durum == "satildi"), Urun.silindi_mi.is_(False)).order_by(Urun.id.desc()).limit(100).all()
        orders_data = []
        for urun in satilanlar:
            alici = db.session.get(Kullanici, urun.kazanan_id) if urun.kazanan_id else None
            alici_ad = alici.ad_soyad if alici else (urun.kazanan_adi or "Misafir")
            alici_adres = alici.adres if alici and alici.adres else "Balat / İstanbul"
            il_adi, _, _ = _adresten_il_ilce_coz(alici_adres)
            fiyat = float(urun.guncel_fiyat or urun.acilis_fiyati or 0.0)
            belge_no = _urun_belge_no(urun)
            orders_data.append({
                "id": urun.id, "number": belge_no, "status": "completed",
                "date_created": _urun_satis_tarihi(urun).isoformat(), "total": str(fiyat),
                "billing": {
                    "first_name": alici_ad, "last_name": "Alıcısı",
                    "email": alici.email if alici else "info@hamidocanli.com",
                    "phone": alici.telefon if alici else "05555555555",
                    "address_1": alici_adres,
                    "city": il_adi, "country": "TR",
                },
                "line_items": [{"id": urun.id, "name": urun.urun_adi, "product_id": urun.id, "quantity": 1, "subtotal": str(fiyat), "total": str(fiyat), "sku": belge_no}],
            })
        return jsonify(orders_data), 200


def _kayit_tarih_yaz(kayit):
    tarih = getattr(kayit, "tarih", None)
    if not tarih:
        return "-"
    try:
        return tarih.strftime("%d.%m.%Y %H:%M")
    except Exception:
        return str(tarih)


@app.route("/sikayet-oneri-listele", methods=["GET"])
@admin_required
def sikayet_oneri_listele():
    satirlar = []
    for kayit in SikayetOneri.query.order_by(SikayetOneri.id.desc()).limit(80).all():
        satirlar.append({
            "id": kayit.id, "kaynak": "sikayet", "tarih": _kayit_tarih_yaz(kayit),
            "musteri_adi": kayit.musteri_adi or "Misafir", "tur": kayit.tur or "Görüş",
            "konu": kayit.konu or "-", "mesaj": kayit.mesaj or "", "ip": kayit.ip_adresi or "-", "durum": kayit.durum or "Yeni",
        })
    for kayit in Elestiri.query.order_by(Elestiri.id.desc()).limit(80).all():
        satirlar.append({
            "id": kayit.id, "kaynak": "elestiri", "tarih": _kayit_tarih_yaz(kayit),
            "musteri_adi": kayit.musteri_adi or "Misafir", "tur": "Eleştiri",
            "konu": kayit.hedef or "Mezat", "mesaj": kayit.mesaj or "", "ip": kayit.ip_adresi or "-", "durum": kayit.durum or "Yeni",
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
    ham_musteri = re.sub(r"\[.*?\]", "", str(getattr(kayit, "musteri_adi", "") or "")).strip()
    kullanici = _tr_kullanici_bul(ham_musteri) if ham_musteri else None
    bildirim = {
        "id": kayit.id,
        "kaynak": kaynak,
        "musteri_id": kullanici.id if kullanici else None,
        "musteri_adi": (kullanici.ad_soyad if kullanici else ham_musteri) or (getattr(kayit, "musteri_adi", "") or ""),
        "mesaj": "İtirazınız incelendi ve yönetici tarafından düzeltildi.",
    }
    bildirildi = False
    if kullanici is not None:
        socketio.emit("itiraz_duzeltildi", bildirim, room=f"kullanici_{kullanici.id}")
        bildirildi = True
        if not kullanici_soketleri.get(kullanici.id):
            hedef_dukkan = str(getattr(kayit, "dukkan_kodu", "") or "").strip()
            if hedef_dukkan:
                socketio.emit("itiraz_duzeltildi", bildirim, room=hedef_dukkan)
    else:
        hedef_dukkan = str(getattr(kayit, "dukkan_kodu", "") or "").strip()
        if hedef_dukkan:
            socketio.emit("itiraz_duzeltildi", bildirim, room=hedef_dukkan)
            bildirildi = True
    return jsonify({"success": True, "bildirildi": bildirildi})


@app.route("/admin/sms-gonder", methods=["POST"])
@admin_required
def admin_sms_gonder():
    import smtplib
    from email.mime.text import MIMEText
    from moduller.web_panel.guvenlik import _smtp_gercek_socket, _smtp_is_kilidi

    veri = request.json or {}
    musteri_adi = re.sub(r"\[.*?\]", "", str(veri.get("musteri_adi") or veri.get("musteri") or "")).strip()
    urunler_metni = str(veri.get("urunler_metni") or veri.get("urunler") or "").strip()[:500]
    try:
        tutar = round(float(veri.get("tutar") or 0), 2)
    except (TypeError, ValueError):
        tutar = 0.0
    try:
        musteri_id = int(veri.get("musteri_id") or 0)
    except (TypeError, ValueError):
        musteri_id = 0
    kullanici = db.session.get(Kullanici, musteri_id) if musteri_id > 0 else None
    if kullanici is None and musteri_adi:
        kullanici = _tr_kullanici_bul(musteri_adi)
    if kullanici is None:
        return jsonify({"success": False, "mesaj": "Müşteri kaydı bulunamadı."}), 404

    mesaj_metni = (
        f"Sayın {kullanici.ad_soyad}, mezat borç bakiyeniz {tutar:g} TL"
        + (f" ({urunler_metni})" if urunler_metni else "")
        + ". Ödeme ve kargo adımlarınızı sepetinizden tamamlayabilirsiniz."
    )
    kanallar = []

    # 1) Aktif canlı oturum bildirimi (Socket.IO)
    aktif_soketler = kullanici_soketleri.get(kullanici.id) or set()
    socketio.emit(
        "musteri_bildirimi",
        {
            "musteri_id": kullanici.id,
            "musteri_adi": kullanici.ad_soyad,
            "tutar": tutar,
            "urunler": urunler_metni,
            "mesaj": mesaj_metni,
        },
        room=f"kullanici_{kullanici.id}",
    )
    if aktif_soketler:
        kanallar.append("Canlı Bildirim")

    # 2) Harici SMS webhook varsa gerçek gönderim
    sms_webhook = (os.environ.get("SMS_WEBHOOK_URL") or "").strip()
    if sms_webhook and kullanici.telefon:
        try:
            r = requests.post(
                sms_webhook,
                json={"telefon": kullanici.telefon, "ad": kullanici.ad_soyad, "mesaj": mesaj_metni, "tutar": tutar},
                timeout=6,
            )
            if 200 <= r.status_code < 300:
                kanallar.append("SMS")
        except Exception as hata:
            print(f"[BILDIRIM] SMS webhook hatasi: {hata}", flush=True)

    # 3) E-posta (SMTP tanımlıysa)
    smtp_host = (os.environ.get("SMTP_HOST") or "").strip()
    smtp_port = int(os.environ.get("SMTP_PORT") or 587)
    smtp_user = (os.environ.get("SMTP_USER") or "").strip()
    smtp_pass = (os.environ.get("SMTP_PASSWORD") or os.environ.get("SMTP_PASS") or "").strip()
    if smtp_host and kullanici.email:
        try:
            msg = MIMEText(mesaj_metni, "plain", "utf-8")
            msg["Subject"] = "HAMİDOCANLI Mezat Ödeme Hatırlatması"
            msg["From"] = (os.environ.get("SMTP_FROM") or "").strip() or smtp_user or "no-reply@hamidocanli.com"
            msg["To"] = kullanici.email
            gercek_socket = _smtp_gercek_socket()
            eski_socket = smtplib.socket
            with _smtp_is_kilidi():
                if gercek_socket is not None:
                    smtplib.socket = gercek_socket
                try:
                    with smtplib.SMTP(smtp_host, smtp_port, timeout=8) as s:
                        s.ehlo()
                        if os.environ.get("SMTP_TLS", "1") != "0":
                            try:
                                s.starttls()
                                if getattr(s, "sock", None) is not None:
                                    s.sock.settimeout(8)
                            except Exception:
                                pass
                        if smtp_user and smtp_pass:
                            s.login(smtp_user, smtp_pass)
                        s.send_message(msg)
                finally:
                    smtplib.socket = eski_socket
            kanallar.append("E-posta")
        except Exception as hata:
            print(f"[BILDIRIM] SMTP hatasi: {hata}", flush=True)

    print(f"[BILDIRIM] {kullanici.ad_soyad} -> kanallar={kanallar or ['Oda Kuyruğu']}", flush=True)
    if not kanallar:
        return jsonify({
            "success": True,
            "kanallar": [],
            "mesaj": f"{kullanici.ad_soyad} şu an çevrimdışı ve harici SMS/SMTP tanımlı değil; bildirim kullanıcı odasına yayınlandı.",
        })
    return jsonify({
        "success": True,
        "kanallar": kanallar,
        "mesaj": f"Bildirim gönderildi ({', '.join(kanallar)}): {kullanici.ad_soyad}",
    })

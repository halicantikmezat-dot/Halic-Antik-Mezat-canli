"""İzleyici vitrini, statik/PWA rotaları, sepet, POS, ön teklif ve izleyici geri bildirim rotaları."""

import gzip
import json
import os
import re
import threading
import time
import uuid
from datetime import datetime

from flask import Response, jsonify, render_template, request, send_from_directory, session
from sqlalchemy import or_, text

from moduller.cekirdek import (
    DUKKANLAR,
    IS_SQLITE,
    _ANASAYFA_TTL_SANIYE,
    _YUKLEME_MIME,
    _anasayfa_dukkan_kilidi,
    _anasayfa_kaydi_al,
    _anasayfa_yaniti,
    _dosya_uzantisi,
    _entegrasyon_tokeni_gecerli,
    anasayfa_kaydi_yaz,
    anasayfa_nesil_al,
    anasayfa_onbellek_sil,
    app,
    basedir,
    db,
    dukkan_dogrula,
    get_client_ip,
    get_device_fingerprint,
    kategori_ad_temizle,
    odalar,
    saf_isim_temizle,
    socketio,
)
from moduller.web_panel.guvenlik import (
    BAN_MESAJI,
    istek_cihaz_kodu,
    kimlik_engeli,
    kullanici_banli_mi,
    kullaniciyi_otomatik_banla,
    metin_uygunsuz_mu,
    on_odeme_kilitli_mi,
    on_odeme_yaniti,
    pey_yetkisi,
)
from moduller.web_panel.modeller import (
    Elestiri,
    Kullanici,
    OnTeklif,
    SepetItem,
    SikayetOneri,
    Urun,
    UrunTakip,
    icerik_maddelerini_oku,
    kurumsal_bilgileri_oku,
)


_TR_KUCUK_HARITA = str.maketrans("Iİ", "ıi")


def _tr_kucuk(metin):
    temiz = re.sub(r"\[.*?\]", "", str(metin or "")).strip()
    temiz = " ".join(temiz.split())
    return temiz.translate(_TR_KUCUK_HARITA).lower()


def _tr_kullanici_bul(ham_ad):
    hedef = _tr_kucuk(ham_ad)
    if not hedef:
        return None
    duz = " ".join(re.sub(r"\[.*?\]", "", str(ham_ad or "")).split())
    kayit = Kullanici.query.filter(
        Kullanici.silindi_mi.is_(False),
        Kullanici.ad_soyad == duz,
    ).first()
    if kayit is not None:
        return kayit
    for sat_id, sat_ad in db.session.query(Kullanici.id, Kullanici.ad_soyad).filter(
        Kullanici.silindi_mi.is_(False)
    ).all():
        if _tr_kucuk(sat_ad) == hedef:
            return db.session.get(Kullanici, sat_id)
    return None


def _yetkili_musteri_kim(hedef_id=0):
    if session.get("is_admin") is True and session.get("admin_2fa_ok") is True:
        return "admin", int(hedef_id or 0)
    if _entegrasyon_tokeni_gecerli():
        return "admin", int(hedef_id or 0)
    try:
        oturum_id = int(session.get("kullanici_id") or session.get("musteri_id") or 0)
    except (TypeError, ValueError):
        oturum_id = 0
    if oturum_id <= 0:
        return None, 0
    try:
        hedef = int(hedef_id or 0)
    except (TypeError, ValueError):
        hedef = 0
    if hedef > 0 and hedef != oturum_id:
        return "yasak", oturum_id
    return "kullanici", oturum_id


@app.route("/static/uploads/<path:filename>")
def serve_uploads(filename):
    mime = _YUKLEME_MIME.get(_dosya_uzantisi(filename))
    ekstra = {"conditional": True}
    if mime:
        ekstra["mimetype"] = mime
    return send_from_directory(app.config["UPLOAD_FOLDER"], filename, **ekstra)


def _ilk_canli_yayin_gomu():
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
        from moduller.sosyal_havuz.canli_durum_ve_pey import herkese_acik_durum

        paket = herkese_acik_durum()
    except Exception:
        return bos
    return paket if isinstance(paket, dict) else bos


def _anasayfa_html_uret(dukkan):
    oda = odalar.get(dukkan) or {}
    aktif_urun_dict = None
    try:
        urun = None
        urun_id = oda.get("aktif_urun_id")
        if urun_id:
            urun = db.session.get(Urun, urun_id)
            if urun and (urun.silindi_mi or (urun.durum or "") in ("Satıldı", "satildi", "Pasif")):
                urun = None
        # GET / sahneye ürün sürmez; sahne boşsa boş kalır.
        if urun and not urun.silindi_mi:
            aktif_urun_dict = urun.to_dict()
    except Exception:
        db.session.rollback()
    finally:
        db.session.remove()
    oda = odalar.get(dukkan) or {}
    durum = oda.get("durum") or {}
    ilk_sahne = {
        "durum": durum.get("durum") or "Bekliyor",
        "pey": durum.get("pey") or (aktif_urun_dict.get("guncel_fiyat") if aktif_urun_dict else 0),
        "kazanan": durum.get("kazanan") or (aktif_urun_dict.get("kazanan") if aktif_urun_dict else "Yok"),
        "aktif_urun": aktif_urun_dict,
    }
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
        nesil = anasayfa_nesil_al()
        html_metin = _anasayfa_html_uret(dukkan)
        anasayfa_kaydi_yaz(dukkan, nesil, html_metin)
        hazir = _anasayfa_kaydi_al(dukkan)
        if hazir is not None:
            return _anasayfa_yaniti(hazir)
        return Response(html_metin.encode("utf-8"), mimetype="text/html; charset=utf-8")


@app.route("/favicon.ico")
def favicon():
    return ("", 204)


@app.route("/sw.js")
def service_worker():
    yanit = send_from_directory(os.path.join(basedir, "static"), "sw.js", mimetype="application/javascript")
    yanit.headers["Service-Worker-Allowed"] = "/"
    yanit.headers["Cache-Control"] = "no-cache"
    yanit.headers["Content-Type"] = "application/javascript"
    return yanit


@app.route("/manifest.json")
def pwa_manifest():
    yanit = send_from_directory(os.path.join(basedir, "static"), "manifest.json", mimetype="application/manifest+json")
    yanit.headers["Content-Type"] = "application/manifest+json"
    yanit.headers["Cache-Control"] = "public, max-age=86400"
    return yanit


@app.route("/robots.txt")
def robots_txt():
    icerik = "User-agent: *\nAllow: /\nDisallow: /admin\nSitemap: https://hamidocanli.com/sitemap.xml\n"
    return Response(icerik, mimetype="text/plain")


@app.route("/dukkan/<string:dukkan_adi>")
def dukkan_sayfasi(dukkan_adi):
    dukkan = dukkan_dogrula(dukkan_adi)
    return _anasayfa_html_uret(dukkan)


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
        en_yuksek = OnTeklif.query.filter_by(urun_id=urun.id).order_by(OnTeklif.teklif.desc()).first()
        paket = urun.to_dict()
        paket["on_teklif"] = (
            {"tutar": float(en_yuksek.teklif or 0), "musteri_adi": en_yuksek.musteri_adi or ""}
            if en_yuksek
            else None
        )
        return jsonify({"success": True, "urun": paket})
    finally:
        db.session.remove()


@app.route("/overlay")
def overlay_view():
    dukkan = dukkan_dogrula(request.args.get("dukkan", "gumus"))
    return render_template("overlay.html", secili_dukkan=dukkan)


@app.route("/api/doviz-kurlari", methods=["GET"])
def doviz_kurlari():
    try:
        return jsonify({"success": True, "kurlar": {"TRY": 1.0, "USD": 34.20, "EUR": 37.50}})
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
            sorgu = sorgu.filter(or_(Urun.kategori == kategori, Urun.kategori.ilike(f"%{kategori}%")))
        if arama:
            if arama.isdigit():
                sorgu = sorgu.filter(or_(Urun.lot_no == int(arama), Urun.urun_adi.ilike(f"%{arama}%")))
            else:
                sorgu = sorgu.filter(Urun.urun_adi.ilike(f"%{arama}%"))

        toplam_kayit = sorgu.count()
        toplam_sayfa = (toplam_kayit + limit - 1) // limit
        urunler = sorgu.order_by(Urun.lot_no.asc()).offset((sayfa - 1) * limit).limit(limit).all()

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
    return {"lot": urun.lot_no, "ad": urun.urun_adi or "Ürün", "fiyat": float(urun.acilis_fiyati or 0), "foto": foto or ""}


@app.route("/api/siradaki-lotlar", methods=["GET"])
def siradaki_lotlar():
    dukkan = dukkan_dogrula(request.args.get("dukkan", "diger"))
    if dukkan == "diger":
        try:
            from diger_canli_sahne import kuyruk_listesi

            urunler = [
                {
                    "lot": kart.get("lot_no"),
                    "ad": kart.get("baslik") or "Ürün",
                    "fiyat": float(kart.get("baslangic_fiyati") or 0),
                    "foto": kart.get("gorsel") or "",
                }
                for kart in (kuyruk_listesi() or [])[:3]
            ]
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
        secilen = list(sonraki.filter(Urun.lot_no > esik).order_by(Urun.lot_no.asc(), Urun.id.asc()).limit(3).all())
        kalan = 3 - len(secilen)
        if kalan > 0:
            basi = sorgu().filter(Urun.lot_no <= esik)
            if simdiki is not None:
                basi = basi.filter(Urun.id != simdiki.id)
            secilen.extend(basi.order_by(Urun.lot_no.asc(), Urun.id.asc()).limit(kalan).all())
        return jsonify({"success": True, "urunler": [_siradaki_lot_karti(u) for u in secilen]})
    except Exception:
        db.session.rollback()
        return jsonify({"success": True, "urunler": []})
    finally:
        db.session.remove()


@app.route("/api/fanus/tepki", methods=["POST"])
def izleyici_fanus_tepkisi():
    veri = request.get_json(silent=True) or {}
    simge = str(veri.get("simge") or "")
    if simge not in ("🔥", "👏", "💎"):
        return jsonify({"success": False, "puan": False}), 400
    try:
        oturum_kid = int(session.get("kullanici_id") or session.get("musteri_id") or 0)
    except (TypeError, ValueError):
        oturum_kid = 0
    try:
        istenen_kid = int(veri.get("kullanici_id") or 0)
    except (TypeError, ValueError):
        istenen_kid = 0
    if oturum_kid <= 0:
        return jsonify({"success": False, "puan": False, "giris": False, "oturum_gerekli": True}), 401
    if istenen_kid > 0 and istenen_kid != oturum_kid:
        return jsonify({"success": False, "puan": False, "mesaj": "Başka bir üye adına işlem yapılamaz."}), 403
    kimlik = oturum_kid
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


@app.route("/kurumsal-bilgiler", methods=["GET"])
def kurumsal_bilgiler_oku_api():
    return jsonify(kurumsal_bilgileri_oku())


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
        kategoriler = sorted(list(benzersiz)) or ["Genel", "Antika", "Gümüş", "Koleksiyon", "Tablo", "Hediyelik"]
        return jsonify(kategoriler)
    except Exception:
        db.session.rollback()
        return jsonify(["Genel", "Antika", "Gümüş", "Koleksiyon", "Tablo"])
    finally:
        db.session.remove()


@app.route("/sepete-ekle", methods=["POST"])
def sepete_ekle():
    veri = request.json or {}
    musteri_id = veri.get("musteri_id") or session.get("kullanici_id") or session.get("musteri_id")
    urun_id = veri.get("urun_id")
    if not musteri_id or not urun_id:
        return jsonify({"success": False, "mesaj": "Müşteri ve ürün bilgisi zorunludur."})
    try:
        musteri_no = int(musteri_id)
        urun_no = int(urun_id)
    except (ValueError, TypeError):
        return jsonify({"success": False, "mesaj": "Geçersiz müşteri veya ürün bilgisi."}), 400
    kim, oturum_id = _yetkili_musteri_kim(musteri_no)
    if kim is None:
        return jsonify({"success": False, "oturum_gerekli": True, "mesaj": "Sepete eklemek için üye girişi yapmalısınız."}), 401
    if kim == "yasak":
        return jsonify({"success": False, "mesaj": "Başka bir müşterinin sepetine erişemezsiniz."}), 403
    if kim == "kullanici":
        musteri_no = oturum_id
    kullanici = db.session.get(Kullanici, musteri_no)
    urun = db.session.get(Urun, urun_no)
    if not kullanici or not urun:
        return jsonify({"success": False, "mesaj": "Kullanıcı veya ürün bulunamadı."})
    if kimlik_engeli(kullanici, cihaz=istek_cihaz_kodu(veri), ip=get_client_ip()):
        return jsonify({"success": False, "ban": True, "mesaj": BAN_MESAJI}), 403
    if on_odeme_kilitli_mi(kullanici):
        return on_odeme_yaniti()
    from moduller.xml_ve_botlar.stok_senkron import stok_satisa_uygun_mu

    uygun, stok_mesaj = stok_satisa_uygun_mu(urun)
    if not uygun:
        return jsonify({"success": False, "mesaj": stok_mesaj})
    if SepetItem.query.filter_by(musteri_id=kullanici.id, urun_id=urun.id).first():
        return jsonify({"success": False, "mesaj": "Bu ürün zaten sepetinizde ekli."})
    db.session.add(SepetItem(musteri_id=kullanici.id, urun_id=urun.id))
    db.session.commit()
    return jsonify({"success": True, "mesaj": "Ürün sepetinize eklendi."})


@app.route("/sepetten-cikar", methods=["POST"])
def sepetten_cikar():
    veri = request.json or {}
    musteri_id = veri.get("musteri_id")
    urun_id = veri.get("urun_id")
    sepet_id = veri.get("sepet_id")
    try:
        hedef_mid = int(musteri_id or 0)
    except (ValueError, TypeError):
        return jsonify({"success": False, "mesaj": "Geçersiz sepet bilgisi."}), 400
    kim, oturum_id = _yetkili_musteri_kim(hedef_mid)
    if kim is None:
        return jsonify({"success": False, "oturum_gerekli": True, "mesaj": "Sepet işlemi için giriş yapmalısınız."}), 401
    if kim == "yasak":
        return jsonify({"success": False, "mesaj": "Başka bir müşterinin sepetine erişemezsiniz."}), 403
    item = None
    try:
        if sepet_id:
            item = db.session.get(SepetItem, int(sepet_id))
        elif (hedef_mid or oturum_id) and urun_id:
            sorgu_mid = hedef_mid if kim == "admin" and hedef_mid > 0 else oturum_id
            item = SepetItem.query.filter_by(musteri_id=sorgu_mid, urun_id=int(urun_id)).first()
    except (ValueError, TypeError):
        return jsonify({"success": False, "mesaj": "Geçersiz sepet bilgisi."}), 400
    if item:
        if kim == "kullanici" and int(item.musteri_id) != oturum_id:
            return jsonify({"success": False, "mesaj": "Başka bir müşterinin sepetine erişemezsiniz."}), 403
        db.session.delete(item)
        db.session.commit()
        return jsonify({"success": True, "mesaj": "Ürün sepetten çıkarıldı."})
    return jsonify({"success": False, "mesaj": "Ürün sepetinizde bulunamadı."})


@app.route("/sepet-getir/<int:musteri_id>", methods=["GET"])
def sepet_getir(musteri_id):
    kim, oturum_id = _yetkili_musteri_kim(musteri_id)
    if kim is None:
        return jsonify({"success": False, "oturum_gerekli": True, "mesaj": "Sepetinizi görmek için üye girişi yapmalısınız.", "urunler": []}), 401
    if kim == "yasak":
        return jsonify({"success": False, "mesaj": "Başka bir müşterinin sepetine erişemezsiniz.", "urunler": []}), 403
    hedef_id = musteri_id if (kim == "admin" and musteri_id > 0) else oturum_id
    kullanici = db.session.get(Kullanici, hedef_id) if hedef_id > 0 else None
    url_ad = request.args.get("ad", "").strip()
    if kim == "admin" and not kullanici and url_ad:
        kullanici = _tr_kullanici_bul(url_ad)
    items = SepetItem.query.filter_by(musteri_id=kullanici.id).all() if kullanici else []
    ekli_urun_idler = set()
    sepet_listesi = []
    ara_toplam = 0.0
    for it in items:
        u = db.session.get(Urun, it.urun_id)
        if u and not u.silindi_mi:
            ekli_urun_idler.add(u.id)
            fiyat = float(u.guncel_fiyat if (u.guncel_fiyat and u.guncel_fiyat > 0) else (u.acilis_fiyati or 0))
            ara_toplam += fiyat
            sepet_listesi.append({
                "sepet_id": it.id, "dukkan": u.dukkan_kodu, "urun_id": u.id, "lot": u.lot_no,
                "ad": u.urun_adi, "fiyat": fiyat,
                "gorsel": u.fotograflar[0] if (u.fotograflar and len(u.fotograflar) > 0) else (u.video or ""),
            })
    if kullanici:
        kazanilan_satilanlar = Urun.query.filter(
            or_(Urun.durum == "Satıldı", Urun.durum == "satildi"),
            Urun.silindi_mi.is_(False),
            Urun.kazanan_id == kullanici.id,
            or_(Urun.siparis_durumu.is_(None), Urun.siparis_durumu == "", Urun.siparis_durumu == "Odeme_Bekliyor"),
        ).all()
        for u in kazanilan_satilanlar:
            if u.id not in ekli_urun_idler:
                fiyat = float(u.guncel_fiyat if (u.guncel_fiyat and u.guncel_fiyat > 0) else (u.acilis_fiyati or 0))
                ara_toplam += fiyat
                sepet_listesi.append({
                    "sepet_id": 0, "dukkan": u.dukkan_kodu, "urun_id": u.id, "lot": u.lot_no,
                    "ad": u.urun_adi, "fiyat": fiyat,
                    "gorsel": u.fotograflar[0] if (u.fotograflar and len(u.fotograflar) > 0) else (u.video or ""),
                })
    from diger_canli_sahne import kargo_hak_edisi_var, komisyon_oranlarini_oku, kumbara_hesapla

    oranlar = komisyon_oranlarini_oku([kalem.get("urun_id") for kalem in sepet_listesi])
    ozet = kumbara_hesapla(ara_toplam, komisyon_oranlari=oranlar, hak_edis=kargo_hak_edisi_var(kullanici.id if kullanici else 0))
    return jsonify({
        "success": True, "urunler": sepet_listesi, "ara_toplam": ozet["toplam_tutar"],
        "toplam_tutar": ozet["toplam_tutar"], "kdv_tutari": 0, "kargo_ucreti": ozet["kargo_ucreti"],
        "kargo_net": ozet["kargo_net"], "kargo_destegi": ozet["kargo_destegi"],
        "web_kargo_destegi": ozet["web_kargo_destegi"], "puan_kargo_destegi": ozet["puan_kargo_destegi"],
        "kargo_destek_yuzde": ozet["kargo_destek_yuzde"], "kargo_destek_etiket": ozet["kargo_destek_etiket"],
        "kargo_hak_edisi": ozet["kargo_hak_edisi"], "net_odenecek": ozet["net_odenecek"],
        "kargo_bilgi": ozet["kargo_destek_etiket"], "genel_toplam": ozet["net_odenecek"],
        "sepet": ozet,
    })


@app.route("/siparis-gecmisi/<int:musteri_id>", methods=["GET"])
def siparis_gecmisi(musteri_id):
    kim, oturum_id = _yetkili_musteri_kim(musteri_id)
    if kim is None:
        return jsonify({"success": False, "oturum_gerekli": True, "mesaj": "Sipariş geçmişini görmek için üye girişi yapmalısınız.", "urunler": [], "siparisler": []}), 401
    if kim == "yasak":
        return jsonify({"success": False, "mesaj": "Başka bir müşterinin sipariş geçmişine erişemezsiniz.", "urunler": [], "siparisler": []}), 403
    hedef_id = musteri_id if (kim == "admin" and musteri_id > 0) else oturum_id
    kullanici = db.session.get(Kullanici, hedef_id) if hedef_id > 0 else None
    if not kullanici or kullanici.silindi_mi:
        return jsonify({"success": True, "urunler": [], "siparisler": [], "ara_toplam": 0.0, "toplam_harcama": 0.0})

    siparisler = []
    gorulen_urunler = set()
    tamamlanan_db = Urun.query.filter(
        Urun.kazanan_id == kullanici.id,
        Urun.silindi_mi.is_(False),
        or_(Urun.durum == "Satıldı", Urun.durum == "satildi"),
        Urun.siparis_durumu.isnot(None),
        Urun.siparis_durumu.notin_(("", "Odeme_Bekliyor", "Iptal")),
    ).order_by(Urun.id.desc()).all()
    for u in tamamlanan_db:
        gorulen_urunler.add(u.id)
        fiyat = float(u.guncel_fiyat if (u.guncel_fiyat and u.guncel_fiyat > 0) else (u.acilis_fiyati or 0))
        siparisler.append({
            "urun_id": u.id,
            "lot": u.lot_no,
            "ad": u.urun_adi,
            "fiyat": fiyat,
            "durum": u.siparis_durumu or "Odendi",
            "siparis_no": f"LOT-{u.lot_no}-{u.id}",
            "kargo_firmasi": u.kargo_firmasi or "",
            "kargo_takip_no": u.kargo_takip_no or "",
            "tarih": "-",
        })

    for pos_kayit in reversed(_pos_siparisleri_oku()):
        try:
            pos_mid = int(pos_kayit.get("musteri_id") or 0)
        except (TypeError, ValueError):
            pos_mid = 0
        if pos_mid != kullanici.id:
            continue
        pos_tarih = pos_kayit.get("tarih") or "-"
        pos_no = pos_kayit.get("siparis_no") or "-"
        pos_durum = pos_kayit.get("durum") or "Havale Bekleniyor"
        for kalem in (pos_kayit.get("urunler") or []):
            if not isinstance(kalem, dict):
                continue
            try:
                uid = int(kalem.get("urun_id") or 0)
            except (TypeError, ValueError):
                uid = 0
            if uid > 0 and uid in gorulen_urunler:
                for satir in siparisler:
                    if satir.get("urun_id") == uid and satir.get("tarih") == "-":
                        satir["tarih"] = pos_tarih
                        satir["siparis_no"] = pos_no
                continue
            if uid > 0:
                gorulen_urunler.add(uid)
            try:
                fiyat = float(kalem.get("fiyat") or 0)
            except (TypeError, ValueError):
                fiyat = 0.0
            siparisler.append({
                "urun_id": uid,
                "lot": kalem.get("lot") or "-",
                "ad": kalem.get("ad") or "Eser",
                "fiyat": fiyat,
                "durum": pos_durum,
                "siparis_no": pos_no,
                "kargo_firmasi": "",
                "kargo_takip_no": "",
                "tarih": pos_tarih,
            })

    toplam_harcama = round(sum(float(s.get("fiyat") or 0) for s in siparisler), 2)
    return jsonify({
        "success": True,
        "urunler": siparisler,
        "siparisler": siparisler,
        "ara_toplam": toplam_harcama,
        "toplam_harcama": toplam_harcama,
    })


@app.route("/odeme-baslat", methods=["POST"])
def odeme_baslat():
    veri = request.json or {}
    musteri_id = veri.get("musteri_id")
    try:
        hedef_mid = int(musteri_id or 0)
    except (ValueError, TypeError):
        return jsonify({"success": False, "mesaj": "Geçersiz müşteri bilgisi."}), 400
    kim, oturum_id = _yetkili_musteri_kim(hedef_mid)
    if kim is None:
        return jsonify({"success": False, "oturum_gerekli": True, "mesaj": "Ödemeyi başlatmak için lütfen üye girişi yapınız."}), 401
    if kim == "yasak":
        return jsonify({"success": False, "mesaj": "Başka bir müşterinin ödemesini başlatamazsınız."}), 403
    kullanici = db.session.get(Kullanici, hedef_mid if (kim == "admin" and hedef_mid > 0) else oturum_id)
    if not kullanici or kullanici.silindi_mi:
        return jsonify({"success": False, "mesaj": "Kullanıcı kaydı bulunamadı."}), 404
    if kullanici_banli_mi(kullanici):
        return jsonify({"success": False, "ban": True, "mesaj": BAN_MESAJI}), 403
    try:
        kurumsal = kurumsal_bilgileri_oku() or {}
    except Exception:
        db.session.rollback()
        kurumsal = {}
    return jsonify({
        "success": True,
        "musteri_id": kullanici.id,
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
_POS_TABLO_KILIT = threading.Lock()
_POS_TABLO_HAZIR = False


def _pos_siparis_dosyasi():
    if os.path.isdir("/var/data"):
        os.makedirs("/var/data", exist_ok=True)
        return "/var/data/pos_siparisler.json"
    os.makedirs(os.path.join(basedir, "instance"), exist_ok=True)
    return os.path.join(basedir, "instance", "pos_siparisler.json")


def _pos_tabloyu_hazirla():
    global _POS_TABLO_HAZIR
    if _POS_TABLO_HAZIR:
        return
    with _POS_TABLO_KILIT:
        if _POS_TABLO_HAZIR:
            return
        try:
            if IS_SQLITE:
                var = db.session.execute(
                    text("SELECT name FROM sqlite_master WHERE type='table' AND name='pos_siparisler'")
                ).first()
                if var is not None:
                    _POS_TABLO_HAZIR = True
                    return
            else:
                var = db.session.execute(text("SELECT to_regclass('public.pos_siparisler')")).scalar()
                if var is not None:
                    _POS_TABLO_HAZIR = True
                    return
        except Exception:
            try:
                db.session.rollback()
            except Exception:
                pass
        kimlik = "id INTEGER PRIMARY KEY AUTOINCREMENT" if IS_SQLITE else "id SERIAL PRIMARY KEY"
        try:
            db.session.execute(
                text(
                    f"""
                    CREATE TABLE IF NOT EXISTS pos_siparisler (
                        {kimlik},
                        siparis_no VARCHAR(64) UNIQUE NOT NULL,
                        tarih VARCHAR(32) NOT NULL,
                        musteri_id INTEGER,
                        ad VARCHAR(160) NOT NULL,
                        telefon VARCHAR(40) NOT NULL,
                        adres TEXT NOT NULL,
                        urunler_json TEXT NOT NULL,
                        ara_toplam DOUBLE PRECISION NOT NULL DEFAULT 0,
                        kdv_tutari DOUBLE PRECISION NOT NULL DEFAULT 0,
                        kargo_ucreti DOUBLE PRECISION NOT NULL DEFAULT 0,
                        kargo_destegi DOUBLE PRECISION NOT NULL DEFAULT 0,
                        kargo_destek_yuzde INTEGER NOT NULL DEFAULT 0,
                        genel_toplam DOUBLE PRECISION NOT NULL DEFAULT 0,
                        odeme VARCHAR(40) NOT NULL DEFAULT 'Havale/EFT',
                        durum VARCHAR(64) NOT NULL DEFAULT 'Havale Bekleniyor'
                    )
                    """
                )
            )
            db.session.commit()
            _POS_TABLO_HAZIR = True
        except Exception as hata:
            try:
                db.session.rollback()
            except Exception:
                pass
            print(f"[POS] tablo hazirlama atlandi: {hata}", flush=True)


def _pos_siparis_db_kaydet(kayit):
    try:
        _pos_tabloyu_hazirla()
        db.session.execute(
            text(
                """
                INSERT INTO pos_siparisler (
                    siparis_no, tarih, musteri_id, ad, telefon, adres, urunler_json,
                    ara_toplam, kdv_tutari, kargo_ucreti, kargo_destegi,
                    kargo_destek_yuzde, genel_toplam, odeme, durum
                ) VALUES (
                    :siparis_no, :tarih, :musteri_id, :ad, :telefon, :adres, :urunler_json,
                    :ara_toplam, :kdv_tutari, :kargo_ucreti, :kargo_destegi,
                    :kargo_destek_yuzde, :genel_toplam, :odeme, :durum
                )
                """
            ),
            {
                "siparis_no": str(kayit.get("siparis_no") or "")[:64],
                "tarih": str(kayit.get("tarih") or "")[:32],
                "musteri_id": int(kayit.get("musteri_id") or 0) or None,
                "ad": str(kayit.get("ad") or "")[:160],
                "telefon": str(kayit.get("telefon") or "")[:40],
                "adres": str(kayit.get("adres") or ""),
                "urunler_json": json.dumps(kayit.get("urunler") or [], ensure_ascii=False),
                "ara_toplam": float(kayit.get("ara_toplam") or 0),
                "kdv_tutari": float(kayit.get("kdv_tutari") or 0),
                "kargo_ucreti": float(kayit.get("kargo_ucreti") or 0),
                "kargo_destegi": float(kayit.get("kargo_destegi") or 0),
                "kargo_destek_yuzde": int(kayit.get("kargo_destek_yuzde") or 0),
                "genel_toplam": float(kayit.get("genel_toplam") or 0),
                "odeme": str(kayit.get("odeme") or "Havale/EFT")[:40],
                "durum": str(kayit.get("durum") or "Havale Bekleniyor")[:64],
            },
        )
        db.session.commit()
        return True
    except Exception as hata:
        try:
            db.session.rollback()
        except Exception:
            pass
        print(f"[POS] DB siparis kaydi atlandi: {hata}", flush=True)
        return False


def _pos_siparisleri_oku():
    kayitlar = []
    gorulen = set()
    try:
        _pos_tabloyu_hazirla()
        satirlar = (
            db.session.execute(
                text(
                    "SELECT siparis_no, tarih, musteri_id, ad, telefon, adres, urunler_json, "
                    "ara_toplam, kdv_tutari, kargo_ucreti, kargo_destegi, "
                    "kargo_destek_yuzde, genel_toplam, odeme, durum "
                    "FROM pos_siparisler ORDER BY id ASC"
                )
            )
            .mappings()
            .all()
        )
        for s in satirlar:
            try:
                urunler = json.loads(s["urunler_json"] or "[]")
            except (TypeError, ValueError):
                urunler = []
            no = s["siparis_no"]
            gorulen.add(no)
            kayitlar.append({
                "siparis_no": no,
                "tarih": s["tarih"],
                "musteri_id": s["musteri_id"],
                "ad": s["ad"],
                "telefon": s["telefon"],
                "adres": s["adres"],
                "urunler": urunler if isinstance(urunler, list) else [],
                "ara_toplam": float(s["ara_toplam"] or 0),
                "kdv_tutari": float(s["kdv_tutari"] or 0),
                "kargo_ucreti": float(s["kargo_ucreti"] or 0),
                "kargo_destegi": float(s["kargo_destegi"] or 0),
                "kargo_destek_yuzde": int(s["kargo_destek_yuzde"] or 0),
                "genel_toplam": float(s["genel_toplam"] or 0),
                "odeme": s["odeme"],
                "durum": s["durum"],
            })
    except Exception:
        try:
            db.session.rollback()
        except Exception:
            pass
    adaylar = [_pos_siparis_dosyasi()]
    yerel = os.path.join(basedir, "instance", "pos_siparisler.json")
    if yerel not in adaylar:
        adaylar.append(yerel)
    for yol in adaylar:
        try:
            with open(yol, "r", encoding="utf-8") as f:
                gelen = json.load(f)
        except (OSError, ValueError):
            gelen = []
        if not isinstance(gelen, list):
            continue
        for kayit in gelen:
            if not isinstance(kayit, dict):
                continue
            no = str(kayit.get("siparis_no") or "")
            if no and no in gorulen:
                continue
            if no:
                gorulen.add(no)
            kayitlar.append(kayit)
    return kayitlar


@app.route("/pos")
def pos_ekrani():
    return render_template("pos.html")


def _pos_yazan_kim():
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
        return jsonify({"success": False, "oturum_gerekli": True, "mesaj": "Sipariş kaydı için geçerli üye oturumu veya yönetici girişi gerekir."}), 401
    veri = request.get_json(silent=True) or {}
    if yazan != "admin" and veri.get("musteri_id") not in (None, "", 0, "0"):
        try:
            hedef_mid = int(veri.get("musteri_id"))
        except (TypeError, ValueError):
            hedef_mid = -1
        if hedef_mid != yazan:
            return jsonify({"success": False, "mesaj": "Başka bir müşteri adına sipariş verilemez."}), 403
    ad = str(veri.get("ad") or veri.get("ad_soyad") or "").strip()
    telefon = str(veri.get("telefon") or veri.get("tel") or "").strip()
    adres = str(veri.get("adres") or "").strip()
    urunler = veri.get("urunler") if isinstance(veri.get("urunler"), list) else []
    kdv_tutari = 0.0
    if not ad or not telefon or not adres:
        return jsonify({"success": False, "mesaj": "Ad soyad, telefon ve teslimat adresi zorunludur."}), 400
    if not urunler:
        return jsonify({"success": False, "mesaj": "Sepetiniz boş. Sipariş kaydedilemedi."}), 400
    from diger_canli_sahne import kargo_hak_edisi_var, komisyon_oranlarini_oku, kumbara_hesapla
    from moduller.xml_ve_botlar.stok_senkron import stok_satis_sonrasi_dus, stok_satisa_uygun_mu

    try:
        siparis_musteri = int(veri.get("musteri_id") or 0)
    except (TypeError, ValueError):
        siparis_musteri = 0
    if not isinstance(yazan, str):
        siparis_musteri = yazan

    fiyatlar = []
    idler = []
    temiz_urunler = []
    vitrin_dusulecek_idler = set()
    # Mezat kazanımı olarak sepete düşen kalemlerin stoğu satış anında zaten düşürüldü; ödemede tekrar düşülmez.
    mezat_kazanimlari = set()
    if siparis_musteri > 0:
        try:
            from moduller.web_panel.coklu_stok_satislari import mezat_kazanim_urun_idleri

            sepet_idleri = []
            for kalem in urunler:
                try:
                    sepet_idleri.append(int((kalem or {}).get("urun_id") or 0))
                except (TypeError, ValueError, AttributeError):
                    continue
            mezat_kazanimlari = mezat_kazanim_urun_idleri(siparis_musteri, sepet_idleri)
        except Exception as hata:
            print(f"[POS] mezat kazanimi tespiti atlandi: {hata}", flush=True)
    for kalem in urunler:
        if not isinstance(kalem, dict):
            return jsonify({"success": False, "mesaj": "Geçersiz sepet satırı."}), 400
        try:
            uid = int(kalem.get("urun_id") or 0)
        except (TypeError, ValueError):
            uid = 0
        if uid <= 0:
            return jsonify({"success": False, "mesaj": "Geçersiz ürün kimliği (urun_id <= 0) içeren sipariş onaylanamaz."}), 400
        urun_kaydi = db.session.get(Urun, uid)
        if urun_kaydi is None or urun_kaydi.silindi_mi:
            return jsonify({"success": False, "mesaj": f"Sepetteki ürün (#{uid}) bulunamadı veya kaldırılmış."}), 400
        zaten_kazanmis = (
            (urun_kaydi.durum or "") in ("Satıldı", "satildi")
            and (yazan == "admin" or (siparis_musteri > 0 and urun_kaydi.kazanan_id == siparis_musteri))
        ) or uid in mezat_kazanimlari
        if not zaten_kazanmis:
            uygun, stok_mesaj = stok_satisa_uygun_mu(urun_kaydi)
            if not uygun:
                return jsonify({"success": False, "mesaj": stok_mesaj}), 400
            vitrin_dusulecek_idler.add(uid)
        gercek_fiyat = float(
            urun_kaydi.guncel_fiyat
            if (urun_kaydi.guncel_fiyat and urun_kaydi.guncel_fiyat > 0)
            else (urun_kaydi.acilis_fiyati or 0)
        )
        fiyatlar.append(gercek_fiyat)
        idler.append(uid)
        temiz_kalem = dict(kalem)
        temiz_kalem["urun_id"] = uid
        temiz_kalem["fiyat"] = gercek_fiyat
        temiz_kalem.setdefault("lot", urun_kaydi.lot_no)
        temiz_kalem.setdefault("ad", urun_kaydi.urun_adi)
        temiz_urunler.append(temiz_kalem)

    if not idler:
        return jsonify({"success": False, "mesaj": "Sepetinizde geçerli ürün yok."}), 400

    kargo_ozet = kumbara_hesapla(sum(fiyatlar), komisyon_oranlari=komisyon_oranlarini_oku(idler), hak_edis=kargo_hak_edisi_var(siparis_musteri))
    siparis_no = "SIP-" + datetime.now().strftime("%Y%m%d") + "-" + uuid.uuid4().hex[:6].upper()
    kayit = {
        "siparis_no": siparis_no,
        "tarih": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "musteri_id": veri.get("musteri_id") if yazan == "admin" else yazan,
        "ad": ad, "telefon": telefon, "adres": adres, "urunler": temiz_urunler,
        "ara_toplam": kargo_ozet["toplam_tutar"], "kdv_tutari": kdv_tutari,
        "kargo_ucreti": kargo_ozet["kargo_ucreti"], "kargo_destegi": kargo_ozet["kargo_destegi"],
        "kargo_destek_yuzde": kargo_ozet["kargo_destek_yuzde"],
        "genel_toplam": round(kargo_ozet["net_odenecek"] + kdv_tutari, 2),
        "odeme": "Havale/EFT", "durum": "Havale Bekleniyor",
    }
    db_kaydedildi = _pos_siparis_db_kaydet(kayit)
    dosya_kaydedildi = False
    try:
        with _POS_KILIT:
            try:
                with open(_pos_siparis_dosyasi(), "r", encoding="utf-8") as f:
                    liste = json.load(f)
                if not isinstance(liste, list):
                    liste = []
            except (OSError, ValueError):
                liste = []
            liste.append(kayit)
            with open(_pos_siparis_dosyasi(), "w", encoding="utf-8") as f:
                json.dump(liste, f, ensure_ascii=False, indent=2)
        dosya_kaydedildi = True
    except OSError:
        pass
    if not db_kaydedildi and not dosya_kaydedildi:
        return jsonify({"success": False, "mesaj": "Sipariş kaydedilemedi."}), 500
    try:
        hedef_idler = sorted({uid for uid in idler if uid > 0})
        if hedef_idler:
            for urun_kaydi in Urun.query.filter(Urun.id.in_(hedef_idler)).all():
                if urun_kaydi.silindi_mi:
                    continue
                # Stok yalnızca doğrudan vitrin alımında düşer; mezat kazanımı satış anında zaten düşmüştü.
                vitrin_alimi = (
                    urun_kaydi.id in vitrin_dusulecek_idler
                    and (urun_kaydi.durum or "") not in ("Satıldı", "satildi")
                )
                if vitrin_alimi:
                    stok_satis_sonrasi_dus(urun_kaydi)
                # Stokta kalan çoklu ürünün "kazananı" vitrin alıcısı yapılmaz (mezat kazanımı sanılmasın).
                vitrin_stok_kaldi = vitrin_alimi and (urun_kaydi.durum or "") not in ("Satıldı", "satildi")
                if yazan == "admin" or urun_kaydi.kazanan_id in (None, siparis_musteri):
                    if urun_kaydi.kazanan_id is None and siparis_musteri > 0 and not vitrin_stok_kaldi:
                        urun_kaydi.kazanan_id = siparis_musteri
                    if (not urun_kaydi.kazanan_adi or urun_kaydi.kazanan_adi == "Yok") and not vitrin_stok_kaldi:
                        urun_kaydi.kazanan_adi = ad
                    if (urun_kaydi.siparis_durumu or "Odeme_Bekliyor") in ("", "Odeme_Bekliyor"):
                        urun_kaydi.siparis_durumu = "Havale_Bekleniyor"
            if siparis_musteri > 0:
                SepetItem.query.filter(
                    SepetItem.musteri_id == siparis_musteri,
                    SepetItem.urun_id.in_(hedef_idler),
                ).delete(synchronize_session=False)
        elif siparis_musteri > 0:
            SepetItem.query.filter_by(musteri_id=siparis_musteri).delete(synchronize_session=False)
        db.session.commit()
    except Exception as hata:
        db.session.rollback()
        print(f"[POS] DB siparis guncelleme atlandi: {hata}", flush=True)
    return jsonify({"success": True, "siparis_no": siparis_no, "mesaj": "Siparişiniz alındı. Havale açıklamasına sipariş numaranızı yazınız."})


@app.route("/urun-takip-et", methods=["POST"])
def urun_takip_et():
    veri = request.json or {}
    musteri_id = veri.get("musteri_id") or session.get("kullanici_id") or session.get("musteri_id")
    urun_id = veri.get("urun_id")
    if not musteri_id or not urun_id:
        return jsonify({"success": False, "mesaj": "Müşteri ve ürün bilgisi zorunludur."})
    try:
        musteri_no = int(musteri_id)
        urun_no = int(urun_id)
    except (ValueError, TypeError):
        return jsonify({"success": False, "mesaj": "Geçersiz müşteri veya ürün bilgisi."}), 400
    kim, oturum_id = _yetkili_musteri_kim(musteri_no)
    if kim is None:
        return jsonify({"success": False, "oturum_gerekli": True, "mesaj": "Ürün takibi için üye girişi yapmalısınız."}), 401
    if kim == "yasak":
        return jsonify({"success": False, "mesaj": "Başka bir müşterinin takip listesine erişemezsiniz."}), 403
    if kim == "kullanici":
        musteri_no = oturum_id
    if UrunTakip.query.filter_by(musteri_id=musteri_no, urun_id=urun_no).first():
        return jsonify({"success": True, "mesaj": "Bu ürün zaten takip listenizde."})
    db.session.add(UrunTakip(musteri_id=musteri_no, urun_id=urun_no))
    db.session.commit()
    return jsonify({"success": True, "mesaj": "⭐ Ürün takibe alındı. Sahneye çıktığında anlık bildirim alacaksınız."})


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
    try:
        hedef_mid = int(musteri_id or 0)
    except (TypeError, ValueError):
        hedef_mid = 0
    kim, oturum_id = _yetkili_musteri_kim(hedef_mid)
    if kim is None:
        return jsonify({"success": False, "oturum_gerekli": True, "kayit_gerekli": True, "mesaj": "⚠️ Ön teklif verebilmek için üye girişi yapmanız zorunludur!"}), 401
    if kim == "yasak":
        return jsonify({"success": False, "mesaj": "Başka bir üye adına ön teklif verilemez."}), 403
    kullanici = None
    if kim == "admin":
        if hedef_mid > 0:
            kullanici = db.session.get(Kullanici, hedef_mid)
        elif musteri_adi:
            kullanici = _tr_kullanici_bul(musteri_adi)
    else:
        kullanici = db.session.get(Kullanici, oturum_id)
    if kullanici:
        musteri_adi = kullanici.ad_soyad
    if not kullanici or not kullanici.email or not kullanici.telefon:
        return jsonify({"success": False, "kayit_gerekli": True, "mesaj": "⚠️ Ön teklif verebilmek için Ad, Telefon ve E-posta ile kayıt olmanız zorunludur!"})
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
        return jsonify({"success": False, "mesaj": f"Ön teklif açılış fiyatından ({acilis} TL) düşük olamaz!"})
    en_yuksek = OnTeklif.query.filter_by(urun_id=urun_id).order_by(OnTeklif.teklif.desc()).first()
    if en_yuksek and teklif_tutari <= en_yuksek.teklif:
        return jsonify({"success": False, "mesaj": f"Teklifiniz mevcut en yüksek ön tekliften ({en_yuksek.teklif} TL) büyük olmalıdır!"})
    db.session.add(OnTeklif(dukkan_kodu=urun.dukkan_kodu, urun_id=urun_id, musteri_id=kullanici.id, musteri_adi=musteri_adi, teklif=teklif_tutari))
    urun.guncel_fiyat = teklif_tutari
    db.session.add(urun)
    db.session.commit()
    return jsonify({"success": True, "mesaj": "✅ Ön teklifiniz başarıyla kaydedildi."})


@app.route("/elestiri-gonder", methods=["POST"])
def elestiri_gonder():
    veri = request.json or {}
    mesaj = (veri.get("mesaj") or "").strip()
    if len(mesaj) < 3:
        return jsonify({"success": False, "mesaj": "Eleştiri metni çok kısa."})
    try:
        istenen_id = int(veri.get("musteri_id") or 0)
    except (ValueError, TypeError):
        istenen_id = 0
    kim, oturum_id = _yetkili_musteri_kim(istenen_id)
    if kim is None:
        return jsonify({"success": False, "kayit_gerekli": True, "mesaj": "Görüş bildirmek için giriş yapmalısınız"}), 401
    if kim == "yasak":
        return jsonify({"success": False, "mesaj": "Yetkisiz kullanıcı kimliği."}), 403
    kullanici = db.session.get(Kullanici, istenen_id if (kim == "admin" and istenen_id > 0) else oturum_id)
    if not kullanici or kullanici.silindi_mi or not bool(getattr(kullanici, "is_verified", False)):
        return jsonify({"success": False, "kayit_gerekli": True, "mesaj": "Görüş bildirmek için giriş yapmalısınız"})
    if kullanici_banli_mi(kullanici):
        return jsonify({"success": False, "ban": True, "mesaj": BAN_MESAJI})
    if metin_uygunsuz_mu(mesaj):
        kullaniciyi_otomatik_banla(kullanici)
        return jsonify({"success": False, "ban": True, "mesaj": "Uygunsuz davranış sebebiyle otomatik engellendi"})
    hedef = (veri.get("hedef") or "Mezat").strip()
    if hedef not in ("Ürün", "Satıcı", "Mezat"):
        hedef = "Mezat"
    dukkan = dukkan_dogrula(veri.get("dukkan", "gumus"))
    musteri = (kullanici.ad_soyad or veri.get("musteri") or "Misafir").strip()[:100]
    kayit = Elestiri(musteri_adi=musteri, hedef=hedef, mesaj=mesaj[:2000], durum="Yeni", ip_adresi=get_client_ip(), dukkan_kodu=dukkan)
    db.session.add(kayit)
    db.session.commit()
    tarih_yazi = kayit.tarih.strftime("%d.%m.%Y %H:%M") if getattr(kayit, "tarih", None) else "-"
    socketio.emit(
        "yeni_elestiri",
        {
            "id": kayit.id, "kaynak": "elestiri", "tarih": tarih_yazi,
            "musteri_adi": kayit.musteri_adi, "tur": "Eleştiri", "konu": kayit.hedef,
            "mesaj": kayit.mesaj, "ip": kayit.ip_adresi or "-", "durum": kayit.durum, "dukkan": dukkan,
        },
        room="admin_room",
    )
    return jsonify({"success": True, "mesaj": "Eleştiriniz yönetici arşivine iletildi."})


@app.route("/sikayet-gonder", methods=["POST"])
def sikayet_gonder():
    veri = request.json or {}
    tur = str(veri.get("tur") or "Şikayet").strip()[:50] or "Şikayet"
    konu = str(veri.get("konu") or "").strip()[:150]
    mesaj = str(veri.get("mesaj") or "").strip()[:2000]
    if not konu or len(mesaj) < 3:
        return jsonify({"success": False, "mesaj": "Lütfen konu ve mesaj alanlarını eksiksiz doldurun."}), 400
    try:
        istenen_id = int(veri.get("kullanici_id") or veri.get("musteri_id") or 0)
    except (ValueError, TypeError):
        istenen_id = 0
    kim, oturum_id = _yetkili_musteri_kim(istenen_id)
    if kim is None:
        return jsonify({"success": False, "kayit_gerekli": True, "mesaj": "Bildirim göndermek için giriş yapmalısınız."}), 401
    if kim == "yasak":
        return jsonify({"success": False, "mesaj": "Yetkisiz kullanıcı kimliği."}), 403
    kullanici = db.session.get(Kullanici, istenen_id if (kim == "admin" and istenen_id > 0) else oturum_id)
    if not kullanici or kullanici.silindi_mi or not bool(getattr(kullanici, "is_verified", False)):
        return jsonify({"success": False, "kayit_gerekli": True, "mesaj": "Bildirim göndermek için giriş yapmalısınız."}), 401
    if kullanici_banli_mi(kullanici):
        return jsonify({"success": False, "ban": True, "mesaj": BAN_MESAJI}), 403
    if metin_uygunsuz_mu(konu) or metin_uygunsuz_mu(mesaj):
        kullaniciyi_otomatik_banla(kullanici)
        return jsonify({"success": False, "ban": True, "mesaj": "Uygunsuz davranış sebebiyle otomatik engellendi"}), 403
    musteri = (kullanici.ad_soyad or veri.get("kullanici") or "Misafir").strip()[:100]
    kayit = SikayetOneri(
        musteri_adi=musteri,
        tur=tur,
        konu=konu,
        mesaj=mesaj,
        durum="Yeni",
        ip_adresi=get_client_ip(),
    )
    db.session.add(kayit)
    db.session.commit()
    tarih_yazi = kayit.tarih.strftime("%d.%m.%Y %H:%M") if getattr(kayit, "tarih", None) else "-"
    socketio.emit(
        "yeni_elestiri",
        {
            "id": kayit.id,
            "kaynak": "sikayet",
            "tarih": tarih_yazi,
            "musteri_adi": kayit.musteri_adi,
            "tur": kayit.tur,
            "konu": kayit.konu,
            "mesaj": kayit.mesaj,
            "ip": kayit.ip_adresi or "-",
            "durum": kayit.durum,
        },
        room="admin_room",
    )
    return jsonify({"success": True, "id": kayit.id, "mesaj": "Bildiriminiz mezat yönetimine iletildi."})

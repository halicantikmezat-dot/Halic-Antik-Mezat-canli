"""Canlı sahne, pey, 17 dükkan durumu, sohbet, ses ve Diğer sahne havuzu rotaları (`moduller/yayin_koprusu`)."""

import hmac
import os
import re
import time
import traceback

import requests
import diger_canli_kapi
from flask import Blueprint, jsonify, request, session
from sqlalchemy import or_

from moduller.cekirdek import (
    BOT_API_URL,
    Config,
    DUKKANLAR,
    IS_SQLITE,
    _entegrasyon_tokeni_gecerli,
    _oturumu_birak,
    _rate_limit_kontrol,
    admin_required,
    app,
    bota_haber_ver,
    db,
    dukkan_dogrula,
    dukkan_kalici_durum,
    get_client_ip,
    kaydet_guvenli_dosya,
    oda_kilitleri,
    odalar,
    saf_isim_temizle,
    socketio,
)
from moduller.web_panel.guvenlik import (
    BAN_MESAJI,
    KAYIT_PEY_MESAJI,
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
    Kullanici,
    OnTeklif,
    SepetItem,
    Teklif,
    Urun,
    UrunTakip,
    urunu_kazanana_sepete_ekle,
)
from moduller.xml_ve_botlar.stok_senkron import stok_satisa_uygun_mu
from moduller.yayin_koprusu.mezat_motoru import (
    _acilis_tabani,
    _admin_satisi_duyur,
    _aktif_on_teklif_haritasi,
    _aktif_yayin_dukkani,
    _diger_canli_satis_kaydet,
    _diger_katalog_sahneye_al,
    _diger_satis_paketle,
    _diger_taramayi_uygula,
    _fiyati_acilisa_cek,
    _gizli_esige_vardi,
    _gizli_pazarligi_kapat,
    _havuz_ham_satir,
    _havuz_kaynagini_dusur,
    _havuz_odunc_pas,
    _kopru_kabul,
    _kumbara_capraz_kayitlari,
    _nabiz_dokun,
    _otonom_dongu_calisiyor,
    _otonom_donguyu_garantile,
    _otonom_urun_satildi,
    _otonomu_baslat,
    _otonomu_durdur,
    _pazarlik_erken_sat,
    _pazarligi_hazirla,
    _pey_duyur,
    _pey_kabul_mu,
    _sahne_anlik_yayinla,
    _sahne_asamasi,
    _sahne_durumu_paketi,
    _sahne_kuyruk_karti,
    _sahne_kuyrugunu_yayinla,
    _sahne_kuyruguna_uygun_urun,
    _sahneyi_bosa_al,
    _satis_kapanisini_isaretle,
    _satis_olay_alanlari,
    _satis_turu,
    _satisi_tamamla,
    _sayac_uzatma_nesli_artir,
    _serbest_pey_modu,
    _son_onbes_saniyeyi_yenile,
    _son_satisi_yaz,
    dukkan_canli_mi,
    dukkan_geri_sayim_gorevi,
    dukkan_otonom_mu,
    minimum_pey_tabani,
    otonom_toplu_tetikle,
    sahneyi_herkese_yayinla,
    turkce_tutar_coz,
)
from moduller.yayin_koprusu.reji_ve_soket import (
    _diger_izleyici_duyur,
    dukkan_izleyici_sayisi,
)
from moduller.yayin_koprusu.spiker_ses import (
    _iki_odayi,
    ahmet_kisa_acilis_seslendir,
    ahmet_pey_reaksiyonunu_seslendir,
    ahmet_satis_cumlesi,
    ahmet_ses_akisi,
    ahmet_sicak_soguk_seslendir,
    ahmet_usta_anons_yap,
    ahmet_usta_yoruma_cevap_ver,
)

bp = Blueprint("canli_rotalar", __name__)

_tiktok_kopru = {"aktif": False, "username": ""}


def _tiktok_kopru_tetikle(yol, govde):
    adres = (os.environ.get("TIKTOK_BRIDGE_URL") or "").strip()
    if not adres:
        return False, "Yerel köprü adresi yok."
    try:
        yanit = requests.post(adres.rstrip("/") + yol, json=govde, timeout=1.5)
        return yanit.ok, "Köprü yanıtı %s." % yanit.status_code
    except Exception:
        return False, "Yerel TikTok köprüsü yanıt vermedi."


@bp.route("/api/dukkanlar", methods=["GET"])
def api_dukkanlar():
    cikti = {}
    try:
        if dukkan_kalici_durum is not None:
            try:
                dukkan_kalici_durum.tumunu_oku()
            except Exception:
                pass
        for kod, bilgi in DUKKANLAR.items():
            try:
                canli = dukkan_canli_mi(kod)
            except Exception:
                canli = bool((odalar.get(kod) or {}).get("aktif_urun_id"))
            try:
                otonom = dukkan_otonom_mu(kod)
            except Exception:
                otonom = bool((odalar.get(kod) or {}).get("otonom_aktif"))
            cikti[kod] = {
                **bilgi,
                "canli": canli,
                "otonom_aktif": otonom,
            }
        return jsonify({"success": True, "dukkanlar": cikti})
    finally:
        _oturumu_birak()


def sahneye_siradaki_urunu_hazirla(dukkan):
    """Sahne boşsa o dükkandaki sıradaki aktif ürünü (sayacı tetiklemeden) sahneye alır."""
    dukkan = dukkan_dogrula(dukkan)
    oda = odalar.get(dukkan)
    if not oda:
        return None
    mevcut_id = oda.get("aktif_urun_id")
    if mevcut_id:
        mevcut = db.session.get(Urun, mevcut_id)
        if mevcut and not mevcut.silindi_mi and (mevcut.durum or "") not in ("Satıldı", "satildi", "Pasif"):
            return mevcut
    if oda.get("sayac_aktif"):
        return None
    kilit = oda_kilitleri.get(dukkan)
    if kilit is None:
        return None
    with kilit:
        mevcut_id = oda.get("aktif_urun_id")
        if mevcut_id:
            mevcut = db.session.get(Urun, mevcut_id)
            if mevcut and not mevcut.silindi_mi and (mevcut.durum or "") not in ("Satıldı", "satildi", "Pasif"):
                return mevcut
        if oda.get("sayac_aktif"):
            return None
        adaylar = (
            Urun.query.filter(
                Urun.dukkan_kodu == dukkan,
                or_(Urun.silindi_mi.is_(False), Urun.silindi_mi.is_(None)),
                or_(Urun.durum.is_(None), ~Urun.durum.in_(("Satıldı", "satildi", "Pasif"))),
            )
            .order_by(Urun.lot_no.asc(), Urun.id.asc())
            .limit(10)
            .all()
        )
        secilen = None
        for aday in adaylar:
            uygun, _ = stok_satisa_uygun_mu(aday)
            if uygun:
                secilen = aday
                break
        if secilen is None and adaylar:
            secilen = adaylar[0]
        if secilen is None:
            return None
        acilis = float(secilen.acilis_fiyati or 0.0)
        guncel = float(secilen.guncel_fiyat if secilen.guncel_fiyat is not None else acilis)
        if guncel <= 0 and acilis > 0:
            guncel = acilis
        oda["aktif_urun_id"] = secilen.id
        oda["durum"] = {
            "durum": "Bekliyor",
            "sure_bitis": 0,
            "pey": guncel,
            "kazanan": secilen.kazanan_adi or "Yok",
            "kazanan_id": secilen.kazanan_id,
        }
        return secilen


@bp.route("/canli-durum", methods=["GET"])
def canli_durum():
    dukkan = dukkan_dogrula(request.args.get("dukkan", "diger"))
    try:
        # GET isteği otonomu başlatmaz ve sahneye ürün sürmez; yalnızca mevcut durumu okur.
        paket = _sahne_durumu_paketi(dukkan)
        aktif_urun_obj = paket.get("aktif_urun")
        try:
            otonom_aktif = bool(dukkan_otonom_mu(dukkan))
        except Exception:
            otonom_aktif = bool((odalar.get(dukkan) or {}).get("otonom_aktif"))
        return jsonify({
            "dukkan": dukkan,
            "otonom_aktif": otonom_aktif,
            "dukkanlar": [{"kod": k, "ad": v.get("ad", k)} for k, v in DUKKANLAR.items()],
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
            "son_satis": (
                None
                if (odalar.get(dukkan) or {}).get("aktif_urun_id")
                else (odalar.get(dukkan) or {}).get("son_satis")
            ),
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


@bp.route("/api/durum", methods=["GET"])
def api_durum():
    """17 dükkanın canlı özeti."""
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
            izleyici = dukkan_izleyici_sayisi(kod)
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


@bp.route("/api/social/tiktok/start", methods=["POST"])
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


@bp.route("/api/social/tiktok/stop", methods=["POST"])
@admin_required
def tiktok_kopru_durdur():
    _tiktok_kopru["aktif"] = False
    kullanici = _tiktok_kopru.get("username") or ""
    from hata_izolasyonu import arkaplanda

    arkaplanda("tiktok-stop", lambda: _tiktok_kopru_tetikle("/stop", {"username": kullanici}))
    return jsonify({"success": True, "aktif": False, "mesaj": "TikTok köprüsü arka planda durduruluyor."})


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


def _bot_ses_servisi_kapali_mi():
    adres = str(BOT_API_URL or "").strip().lower()
    if not adres:
        return True
    if os.environ.get("RENDER_FFMPEG_KAPALI") == "1" and (
        "127.0.0.1" in adres or "localhost" in adres
    ):
        return True
    return False


def _bot_istegi_yetkili_mi():
    if session.get("is_admin") is True and session.get("admin_2fa_ok") is True:
        return True
    if _entegrasyon_tokeni_gecerli():
        return True
    beklenen = str(
        os.environ.get("MEZAT_API_KEY") or getattr(Config, "MEZAT_API_KEY", "") or ""
    ).strip()
    if not beklenen:
        return False
    auth = str(request.headers.get("Authorization") or "").strip()
    bearer = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
    gelen = str(
        request.headers.get("X-Mezat-Key")
        or request.headers.get("X-Api-Key")
        or request.headers.get("X-Entegrasyon-Token")
        or bearer
        or ""
    ).strip()
    return bool(gelen) and hmac.compare_digest(gelen, beklenen)


@bp.route("/api/chat/mesaj-gonder", methods=["POST"])
def chat_mesaj_gonder():
    veri = request.json or {}
    if veri.get("dukkan"):
        dukkan = dukkan_dogrula(veri.get("dukkan"))
    else:
        dukkan = _aktif_yayin_dukkani()
        if not dukkan:
            # Diğer - Her Şey canlı yayındaysa ve sahnede ürün yoksa yorum "gumus"a kaymasın.
            try:
                from moduller.sosyal_havuz.canli_durum_ve_pey import aktif_dukkan_hafif

                dukkan = "diger" if aktif_dukkan_hafif() == "diger" else ""
            except Exception:
                dukkan = ""
        dukkan = dukkan or "gumus"
    platform = str(veri.get("platform", "Web") or "Web").strip()
    try:
        oturum_kid = int(session.get("kullanici_id") or session.get("musteri_id") or 0) or None
    except (TypeError, ValueError):
        oturum_kid = None
    govde_ham = veri.get("kullanici_id") or veri.get("musteri_id")
    govde_kid = None
    if govde_ham not in (None, "", "null"):
        try:
            govde_kid = int(govde_ham)
        except (TypeError, ValueError):
            govde_kid = None
    web_yetkili = (
        (session.get("is_admin") is True and session.get("admin_2fa_ok") is True)
        or _entegrasyon_tokeni_gecerli()
    )
    kopru_yetkili = web_yetkili or (
        _kopru_kabul() and not request.headers.get("X-Forwarded-For")
    )
    if platform.lower() in ("web", ""):
        if oturum_kid:
            if govde_kid and govde_kid != oturum_kid and not web_yetkili:
                return jsonify({"success": False, "mesaj": "Başka bir üye adına işlem yapılamaz."}), 403
            kullanici_id = oturum_kid
        elif govde_kid and not web_yetkili:
            return jsonify({"success": False, "oturum_gerekli": True, "mesaj": "Oturumunuz sona erdi, lütfen tekrar giriş yapın."}), 401
        else:
            kullanici_id = govde_kid if web_yetkili else None
    else:
        if kopru_yetkili:
            kullanici_id = govde_kid if (web_yetkili or not govde_kid) else None
        else:
            if govde_kid and (not oturum_kid or govde_kid != oturum_kid):
                return jsonify({"success": False, "oturum_gerekli": True, "mesaj": "Yetkisiz kullanıcı kimliği."}), 401
            kullanici_id = oturum_kid
    kullanici = (veri.get("kullanici") or veri.get("username") or veri.get("user") or "Ziyaretçi").strip()
    mesaj = (veri.get("mesaj") or veri.get("message") or veri.get("comment") or "").strip()

    if not mesaj:
        return jsonify({"success": False, "mesaj": "Boş mesaj gönderilemez."}), 400

    if kullanici_id:
        k_obj = db.session.get(Kullanici, kullanici_id)
        if k_obj and not web_yetkili and platform.lower() in ("web", ""):
            kullanici = (k_obj.ad_soyad or kullanici).strip()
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
    teklif_tutari = turkce_tutar_coz(mesaj)
    oda = odalar[dukkan]
    aktif_urun_id = oda.get("aktif_urun_id")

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
        k_obj = db.session.get(Kullanici, kullanici_id) if kullanici_id else None
        uygun, uyari, ek = pey_yetkisi(k_obj)
        if not uygun:
            if kullanici_id is None:
                return jsonify({
                    "success": True,
                    "tip": "yorum",
                    "pey": False,
                    "mesaj": "Yorum yayınlandı; sosyal medya yorumundan otomatik pey işlenmedi.",
                })
            return jsonify({"success": False, "mesaj": uyari, **ek})

    if teklif_tutari and teklif_tutari > 0 and aktif_urun_id:
        try:
            with oda_kilitleri[dukkan]:
                guncel_id = oda.get("aktif_urun_id")
                if not guncel_id or guncel_id != aktif_urun_id:
                    return jsonify({"success": False, "mesaj": "Sahne değişti. Pey uygulanmadı."})
                if oda["durum"].get("durum") == "Satıldı":
                    return jsonify({"success": False, "mesaj": "Bu ürün satılmıştır."})
                urun = db.session.get(Urun, guncel_id)
                if urun is None or urun.silindi_mi or (urun.durum or "") == "Satıldı":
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
                anons_acilis = _acilis_tabani(oda, urun)
                anons_hemen = float(getattr(urun, "hemen_al_fiyati", 0) or 0)
                anons_aciklama = getattr(urun, "tanitim_yazisi", "") or ""
                pey_urun_id = int(urun.id)
                urun.guncel_fiyat = teklif_tutari
                urun.kazanan_adi = etiket_ad
                urun.kazanan_id = kullanici_id
                db.session.add(urun)
                db.session.add(
                    Teklif(
                        dukkan_kodu=dukkan,
                        urun_id=pey_urun_id,
                        musteri_id=kullanici_id,
                        musteri_adi=etiket_ad,
                        tutar=teklif_tutari,
                    )
                )
                db.session.commit()
                taze = db.session.get(Urun, pey_urun_id)
                if taze is not None:
                    urun = taze

                if oda.get("mevat_asama") == "karar":
                    oda["karar_pey_geldi"] = True
                elif _gizli_esige_vardi(oda, teklif_tutari):
                    _pazarlik_erken_sat(
                        dukkan, oda, urun, etiket_ad, kullanici_id, teklif_tutari, kullanici,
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
        except Exception as e:
            db.session.rollback()
            print(f"Pey işleme hatası: {e}", flush=True)
            return jsonify({"success": False, "mesaj": "Pey işlenemedi."})

        if not ahmet_sicak_soguk_seslendir(dukkan, oda, kullanici, teklif_tutari):
            ahmet_pey_reaksiyonunu_seslendir(
                dukkan, kullanici, teklif_tutari, urun_adi, anons_acilis, anons_hemen, anons_aciklama,
            )
        return jsonify({"success": True, "tip": "pey"})

    ahmet_usta_yoruma_cevap_ver(dukkan, kullanici, mesaj)
    return jsonify({"success": True, "tip": "mesaj"})


@bp.route("/api/tiktok-web-chat", methods=["POST"])
def api_tiktok_web_chat():
    if not _kopru_kabul():
        return jsonify({"success": False, "mesaj": "Köprü anahtarı geçersiz."}), 401
    veri = request.get_json(silent=True) or {}
    platform = veri.get("platform") or "TikTok"
    kullanici = veri.get("username") or veri.get("user") or veri.get("kullanici") or ""
    mesaj = veri.get("message") or veri.get("mesaj") or veri.get("comment") or ""
    try:
        from moduller.sosyal_uyelik_kilidi.kapi import havuz_karari, hemen_al_ilet

        hedef = _aktif_yayin_dukkani(veri.get("dukkan")) or ""
        karar = havuz_karari(
            platform,
            kullanici,
            mesaj,
            hedef,
            veri.get("gorunen_ad") or veri.get("nickname") or veri.get("display_name") or "",
        )
    except Exception as hata:
        print(f"[SOSYAL UYELIK] tiktok kapisi atlandi: {hata}", flush=True)
        karar = None
    dur = karar.get("dur") if isinstance(karar, dict) else "eski"
    if dur in ("sessiz", "baglandi"):
        return jsonify({"success": True, "tip": "yorum", "pey": False, "mesaj": ""})
    if dur == "hemen_al":
        try:
            hemen_al_ilet(platform, kullanici)
        except Exception as hata:
            print(f"[SOSYAL UYELIK] tiktok hemen al atlandi: {hata}", flush=True)
        return jsonify({"success": True, "tip": "pey", "pey": True})
    if dur == "pey":
        try:
            from moduller.sosyal_havuz.canli_durum_ve_pey import havuz_yorumu_isle

            sonuc = havuz_yorumu_isle("", platform, kullanici, mesaj)
            govde = {anahtar: deger for anahtar, deger in sonuc.items() if anahtar != "kod"}
            return jsonify(govde), (200 if sonuc.get("success") else int(sonuc.get("kod") or 400))
        except Exception as hata:
            print(f"[SOSYAL UYELIK] tiktok pey atlandi: {hata}", flush=True)
    try:
        from moduller.sosyal_havuz.canli_durum_ve_pey import mukerrer_kapisi

        if mukerrer_kapisi(platform, kullanici, mesaj):
            return jsonify({
                "success": True,
                "tip": "mukerrer",
                "pey": False,
                "mesaj": "Mükerrer yorum yutuldu.",
            })
    except Exception as hata:
        print(f"[KOPRU] mukerrer kontrol hatasi: {hata}", flush=True)
    return chat_mesaj_gonder()


@bp.route("/api/hemen-al-tetikle", methods=["POST"])
def api_hemen_al_tetikle():
    if not _kopru_kabul():
        return jsonify({"success": False, "mesaj": "Köprü anahtarı geçersiz."}), 401
    veri = request.get_json(silent=True) or {}
    platform = str(veri.get("platform") or "TikTok")[:40]
    kullanici = str(veri.get("username") or veri.get("user") or "Misafir").strip()[:80] or "Misafir"
    dukkan = _aktif_yayin_dukkani(veri.get("dukkan"))
    etiket_ad = f"[{platform}] {kullanici}"
    kazanan_kim = None
    try:
        from moduller.sosyal_uyelik_kilidi.kapi import satis_karari

        karar = satis_karari(
            platform,
            kullanici,
            dukkan or "",
            veri.get("gorunen_ad") or veri.get("nickname") or veri.get("display_name") or "",
        )
    except Exception as hata:
        print(f"[SOSYAL UYELIK] satis kapisi atlandi: {hata}", flush=True)
        karar = None
    if isinstance(karar, dict) and karar.get("dur") == "sessiz":
        return jsonify({"success": True, "pey": False})
    if isinstance(karar, dict) and karar.get("uye_id"):
        try:
            kazanan_kim = int(karar["uye_id"])
        except (TypeError, ValueError):
            kazanan_kim = None
        if karar.get("ad"):
            etiket_ad = str(karar["ad"]).strip()[:100]
    if not dukkan:
        return jsonify({"success": False, "mesaj": "Aktif sahne yok."}), 409
    oda = odalar[dukkan]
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
        yazildi, alan, taze = _satisi_tamamla(
            dukkan, urun, etiket_ad, kazanan_kim, fiyat, tur=_satis_turu(oda),
        )
        if not yazildi:
            return jsonify({"success": False, "mesaj": "Bu ürün bu turda zaten satıldı."}), 409
        oda["sayac_aktif"] = False
        oda["sayac_gorev_id"] += 1
        oda["sayac_kalan"] = 0
        _gizli_pazarligi_kapat(oda)
        oda["durum"]["durum"] = "Satıldı"
        _satis_kapanisini_isaretle(dukkan, oda)
        oda["durum"]["sure_bitis"] = 0
        oda["durum"]["kazanan"] = etiket_ad
        oda["durum"]["kazanan_id"] = kazanan_kim
        oda["durum"]["pey"] = fiyat
        biten_id = alan.get("urun_id") or urun_id
        oda["aktif_urun_id"] = None
        _son_satisi_yaz(oda, etiket_ad, fiyat, biten_id)
        _havuz_kaynagini_dusur(taze, etiket_ad, kazanan_kim, fiyat)
        urunu_kazanana_sepete_ekle(alan.get("urun_id"), etiket_ad, kazanan_kim)
        _diger_canli_satis_kaydet(
            dukkan, taze, etiket_ad, kazanan_kim, fiyat,
            urun_adi=alan.get("baslik"), lot_no=alan.get("lot_no"), platform=platform,
        )
    _kopru_paket = {
        "dukkan": dukkan,
        "urun_id": biten_id,
        "satildi_mi": True,
        "kazanan": etiket_ad,
        "fiyat": fiyat,
        "mesaj": "Hemen al tamamlandı.",
    }
    _kopru_paket.update(_satis_olay_alanlari(
        None, etiket_ad, kazanan_kim, fiyat, urun_adi=alan.get("baslik"), lot_no=alan.get("lot_no"),
    ))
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
        ahmet_satis_cumlesi(alan.get("lot_no"), alan.get("baslik") or "Eser", kullanici),
        tur="satis",
    )
    if not oda.get("otonom_aktif"):
        _sahneyi_bosa_al(dukkan, "satildi", sesi_kes=False)
    return jsonify({"success": True, "dukkan": dukkan, "fiyat": fiyat, "kazanan": etiket_ad})


@bp.route("/api/izleyici/bas-konus-ses", methods=["POST"])
def izleyici_bas_konus_ses():
    dukkan = dukkan_dogrula(request.form.get("dukkan", "gumus"))
    yonetici = session.get("is_admin") is True and session.get("admin_2fa_ok") is True
    try:
        oturum_kid = int(session.get("kullanici_id") or session.get("musteri_id") or 0) or None
    except (TypeError, ValueError):
        oturum_kid = None
    ham_kid = request.form.get("kullanici_id")
    istenen_kid = None
    if ham_kid not in (None, "", "null", "undefined"):
        try:
            istenen_kid = int(ham_kid)
        except (TypeError, ValueError):
            return jsonify({"success": False, "mesaj": "Geçersiz kullanıcı kimliği."}), 400
    if not yonetici:
        if not oturum_kid:
            return jsonify({"success": False, "oturum_gerekli": True, "mesaj": "Ses göndermek için üye girişi gereklidir."}), 401
        if istenen_kid and istenen_kid != oturum_kid:
            return jsonify({"success": False, "mesaj": "Başka bir kullanıcı adına ses gönderilemez."}), 403
        kullanici_id = oturum_kid
    else:
        kullanici_id = istenen_kid or oturum_kid
    kullanici = db.session.get(Kullanici, kullanici_id) if kullanici_id else None
    if not kullanici or kullanici.silindi_mi:
        return jsonify({"success": False, "mesaj": "Kullanıcı kaydı bulunamadı."}), 403
    if kullanici_banli_mi(kullanici):
        return jsonify({"success": False, "ban": True, "mesaj": BAN_MESAJI}), 403
    ses_dosyasi = request.files.get("ses")
    if not ses_dosyasi:
        return jsonify({"success": False, "mesaj": "Ses verisi alınamadı."}), 400
    if _bot_ses_servisi_kapali_mi():
        return jsonify({"success": True, "fallback": True, "mesaj": "Sesli komut servisi şu an pasif."})
    tam_yol = ""
    try:
        _url, dosya_adi = kaydet_guvenli_dosya(ses_dosyasi)
        tam_yol = os.path.join(app.config["UPLOAD_FOLDER"], dosya_adi)

        def _bota_izleyici_ses_ilet(yol=tam_yol):
            try:
                if os.path.exists(yol):
                    with open(yol, "rb") as f:
                        requests.post(
                            f"{BOT_API_URL}/izleyici_ses_isle",
                            files={"ses": f},
                            data={"dukkan": dukkan, "kullanici": kullanici.ad_soyad},
                            timeout=3.0,
                        )
            except requests.exceptions.RequestException:
                pass
            except Exception as ex:
                print(f"⚠️ İzleyici Ses İletim Hatası: {ex}", flush=True)
            finally:
                if yol and os.path.exists(yol):
                    try:
                        os.remove(yol)
                    except OSError:
                        pass

        socketio.start_background_task(_bota_izleyici_ses_ilet)
        return jsonify({"success": True, "mesaj": "Sesiniz iletildi."})
    except Exception as e:
        print(f"⚠️ İzleyici Ses Kayıt Hatası: {e}", flush=True)
        if tam_yol and os.path.exists(tam_yol):
            try:
                os.remove(tam_yol)
            except OSError:
                pass
        return jsonify({"success": False, "mesaj": "Ses iletilemedi."}), 500


@bp.route("/api/admin/bas-konus-ses", methods=["POST"])
@admin_required
def admin_bas_konus_ses():
    ses_dosyasi = request.files.get("ses")
    dukkan = dukkan_dogrula(request.form.get("dukkan", "gumus"))
    if not ses_dosyasi:
        return jsonify({"success": False, "mesaj": "Ses verisi alınamadı."}), 400
    if _bot_ses_servisi_kapali_mi():
        return jsonify({"success": True, "fallback": True, "mesaj": "Yerel ses köprüsü pasif."})
    tam_yol = ""
    try:
        os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
        _url, dosya_adi = kaydet_guvenli_dosya(ses_dosyasi)
        tam_yol = os.path.join(app.config["UPLOAD_FOLDER"], dosya_adi)

        def _bota_ses_ilet(yol=tam_yol):
            try:
                if os.path.exists(yol):
                    with open(yol, "rb") as f:
                        requests.post(
                            f"{BOT_API_URL}/admin_ses_isle",
                            files={"ses": f},
                            data={"dukkan": dukkan},
                            timeout=3.0,
                        )
            except requests.exceptions.RequestException:
                pass
            except Exception as ex:
                print(f"⚠️ Ses İletim Hatası: {ex}", flush=True)
            finally:
                if yol and os.path.exists(yol):
                    try:
                        os.remove(yol)
                    except OSError:
                        pass

        socketio.start_background_task(_bota_ses_ilet)
        return jsonify({"success": True, "mesaj": "Ses mezat sunucusuna iletildi."})
    except Exception as e:
        print(f"⚠️ Admin Ses Kayıt Hatası: {e}", flush=True)
        if tam_yol and os.path.exists(tam_yol):
            try:
                os.remove(tam_yol)
            except OSError:
                pass
        return jsonify({"success": False, "mesaj": "Ses mezat sunucusuna iletilemedi."}), 500


@bp.route("/api/bot/ahmet-usta-yanit", methods=["POST"])
def bot_ahmet_usta_yanit():
    if not _bot_istegi_yetkili_mi():
        return jsonify({"success": False, "mesaj": "Yetkisiz erişim."}), 403
    veri = request.json or {}
    dukkan = dukkan_dogrula(veri.get("dukkan", "gumus"))
    yanit = veri.get("yanit", "")
    if yanit:
        ahmet_usta_anons_yap(dukkan, yanit, ekrana_yaz=False)
    return jsonify({"success": True})


@bp.route("/pey-ver", methods=["POST"])
def pey_ver():
    veri = request.json or {}
    client_ip = get_client_ip()
    dukkan = dukkan_dogrula(veri.get("dukkan", "gumus"))
    oda = odalar[dukkan]

    yetkili_istek = (
        (session.get("is_admin") is True and session.get("admin_2fa_ok") is True)
        or _entegrasyon_tokeni_gecerli()
    )
    try:
        oturum_kid = int(session.get("kullanici_id") or session.get("musteri_id") or 0) or None
    except (TypeError, ValueError):
        oturum_kid = None
    govde_ham = veri.get("musteri_id") or veri.get("kullanici_id")
    govde_kid = None
    if govde_ham not in (None, "", "null"):
        try:
            govde_kid = int(govde_ham)
        except (ValueError, TypeError):
            return jsonify({"success": False, "mesaj": "Geçersiz müşteri bilgisi."}), 400

    if not yetkili_istek:
        if not oturum_kid:
            return jsonify({
                "success": False,
                "oturum_gerekli": True,
                "kayit_gerekli": True,
                "mesaj": KAYIT_PEY_MESAJI,
            }), 401
        if govde_kid and govde_kid != oturum_kid:
            return jsonify({"success": False, "mesaj": "Başka bir üye adına pey verilemez."}), 403
        musteri_id = oturum_kid
    else:
        musteri_id = govde_kid or oturum_kid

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
            return jsonify({"success": False, "mesaj": "Geçersiz müşteri bilgisi."}), 400
    elif yetkili_istek and telefon:
        kullanici = Kullanici.query.filter_by(telefon=telefon).first()
    elif yetkili_istek and musteri_adi:
        kullanici = _tr_kullanici_bul(musteri_adi)

    if not kullanici or kullanici.silindi_mi:
        return jsonify({"success": False, "kayit_gerekli": True, "mesaj": KAYIT_PEY_MESAJI})
    if kullanici_banli_mi(kullanici):
        return jsonify({"success": False, "ban": True, "mesaj": BAN_MESAJI}), 403
    if not bool(getattr(kullanici, "is_verified", False)):
        return jsonify({
            "success": False,
            "kayit_gerekli": True,
            "dogrulama_gerekli": True,
            "mesaj": KAYIT_PEY_MESAJI,
        })
    if kimlik_engeli(kullanici, telefon=telefon, cihaz=istek_cihaz_kodu(veri), ip=client_ip):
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
        return jsonify({"success": False, "mesaj": "Bu dükkanda şu an aktif bir mezat yok!"})

    with oda_kilitleri[dukkan]:
        try:
            sorgu = Urun.query
            if not IS_SQLITE:
                sorgu = sorgu.with_for_update()
            urun = sorgu.filter_by(id=urun_id).first()
            aktif_sahne_id = oda.get("aktif_urun_id")
            sahnedeki_urun_mu = bool(aktif_sahne_id and int(aktif_sahne_id) == int(urun_id))
            if (
                not urun
                or urun.silindi_mi
                or urun.durum == "Satıldı"
                or (sahnedeki_urun_mu and oda["durum"].get("durum") == "Satıldı")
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
                uygun, stok_mesaj = stok_satisa_uygun_mu(urun, haric_musteri_id=kullanici.id)
                if not uygun:
                    return jsonify({"success": False, "mesaj": stok_mesaj})

                statik_hemen_al = float(urun.hemen_al_fiyati or 0.0)
                mevcut_pey = (
                    float(oda["durum"].get("pey", 0.0) or urun.guncel_fiyat or urun.acilis_fiyati or 0.0)
                    if sahnedeki_urun_mu
                    else float(urun.guncel_fiyat or urun.acilis_fiyati or 0.0)
                )
                if statik_hemen_al > 0 and mevcut_pey >= statik_hemen_al:
                    hemen_al_fiyat = round(mevcut_pey + max(100.0, round(mevcut_pey * 0.10)))
                elif statik_hemen_al > 0:
                    hemen_al_fiyat = statik_hemen_al
                else:
                    hemen_al_fiyat = round(mevcut_pey + max(100.0, round(mevcut_pey * 0.10)))

                tur = _satis_turu(oda)
                teklif = Teklif(
                    dukkan_kodu=dukkan,
                    urun_id=int(urun.id),
                    musteri_id=kullanici.id,
                    musteri_adi=etiket_ad,
                    tutar=hemen_al_fiyat,
                )
                yazildi, alan, taze = _satisi_tamamla(
                    dukkan, urun, etiket_ad, kullanici.id, hemen_al_fiyat, tur=tur, teklif=teklif,
                )
                if not yazildi:
                    return jsonify({
                        "success": False,
                        "mesaj": "Bu ürün bu turda zaten satıldı.",
                    }), 409

                if not sahnedeki_urun_mu:
                    _havuz_kaynagini_dusur(taze, etiket_ad, kullanici.id, hemen_al_fiyat)
                    urunu_kazanana_sepete_ekle(alan.get("urun_id"), etiket_ad, kullanici.id)
                    _diger_canli_satis_kaydet(
                        dukkan, taze, etiket_ad, kullanici.id, hemen_al_fiyat,
                        urun_adi=alan.get("baslik"), lot_no=alan.get("lot_no"), platform="Web",
                    )
                    _admin_satisi_duyur(
                        dukkan, alan.get("urun_id"), etiket_ad, hemen_al_fiyat, "vitrin_hemen_al",
                    )
                    return jsonify({
                        "success": True,
                        "guncel_fiyat": hemen_al_fiyat,
                        "kazanan": etiket_ad,
                        "vitrin_satis": True,
                    })

                oda["sayac_aktif"] = False
                oda["sayac_gorev_id"] += 1
                oda["sayac_kalan"] = 0
                _gizli_pazarligi_kapat(oda)
                oda["durum"]["durum"] = "Satıldı"
                oda["durum"]["sure_bitis"] = 0
                oda["durum"]["kazanan"] = etiket_ad
                oda["durum"]["kazanan_id"] = kullanici.id
                oda["durum"]["pey"] = hemen_al_fiyat
                _satis_kapanisini_isaretle(dukkan, oda)
                biten_id = alan.get("urun_id") or oda.get("aktif_urun_id")
                oda["aktif_urun_id"] = None
                _son_satisi_yaz(oda, etiket_ad, hemen_al_fiyat, biten_id)
                _havuz_kaynagini_dusur(taze, etiket_ad, kullanici.id, hemen_al_fiyat)
                urunu_kazanana_sepete_ekle(alan.get("urun_id"), etiket_ad, kullanici.id)
                _diger_canli_satis_kaydet(
                    dukkan, taze, etiket_ad, kullanici.id, hemen_al_fiyat,
                    urun_adi=alan.get("baslik"), lot_no=alan.get("lot_no"), platform="Web",
                )
                _pey_duyur(
                    dukkan,
                    {
                        "urun_id": alan.get("urun_id"),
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
                    None, etiket_ad, kullanici.id, hemen_al_fiyat,
                    urun_adi=alan.get("baslik"), lot_no=alan.get("lot_no"),
                ))
                _iki_odayi("sayac_bitti", _hemen_paket, dukkan)
                bota_haber_ver(
                    "satis_bitti",
                    {"dukkan": dukkan, "kazanan": etiket_ad, "fiyat": hemen_al_fiyat},
                )
                ahmet_usta_anons_yap(
                    dukkan,
                    ahmet_satis_cumlesi(alan.get("lot_no"), alan.get("baslik") or "Eser", kullanici.ad_soyad),
                    tur="satis",
                )
                from moduller.yayin_koprusu.mezat_motoru import _otonom_disi_satisi_bosalt

                _otonom_disi_satisi_bosalt(dukkan, oda)
                bota_haber_ver("ahmet_sifirla", {"dukkan": dukkan})
                _admin_satisi_duyur(dukkan, biten_id, etiket_ad, hemen_al_fiyat, "hemen_al")
                return jsonify({"success": True, "guncel_fiyat": hemen_al_fiyat, "kazanan": etiket_ad})

            if islem == "pey":
                if not sahnedeki_urun_mu:
                    return jsonify({
                        "success": False,
                        "mesaj": "⚠️ Bu ürün şu an canlı mezat sahnesinde değildir!",
                    })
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
                    if _canli_kaynak_mi is not None and _canli_kaynak_mi(urun) and mevcut_fiyat > 0:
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
                            "dukkan": dukkan,
                            "urun_id": urun.id,
                            "yeni_fiyat": miktar,
                            "yeni_kisi": etiket_ad,
                            "mesaj": f"Peyiniz geçildi! Güncel teklif: {int(miktar)} TL",
                        },
                        room=dukkan,
                    )
                oda["son_teklif_veren_id"] = kullanici.id
                oda["durum"]["pey"] = miktar
                oda["durum"]["kazanan"] = etiket_ad
                oda["durum"]["kazanan_id"] = kullanici.id
                pey_urun_id = int(urun.id)
                anons_ad = urun.urun_adi
                anons_acilis = _acilis_tabani(oda, urun)
                anons_hemen = float(urun.hemen_al_fiyati or 0)
                anons_aciklama = urun.tanitim_yazisi or ""
                urun.guncel_fiyat = miktar
                urun.kazanan_adi = etiket_ad
                urun.kazanan_id = kullanici.id
                db.session.add(
                    Teklif(
                        dukkan_kodu=dukkan,
                        urun_id=pey_urun_id,
                        musteri_id=kullanici.id,
                        musteri_adi=etiket_ad,
                        tutar=miktar,
                    )
                )
                db.session.add(urun)
                db.session.commit()
                taze = db.session.get(Urun, pey_urun_id)
                if taze is not None:
                    urun = taze

                if oda.get("mevat_asama") == "karar":
                    oda["karar_pey_geldi"] = True
                elif _gizli_esige_vardi(oda, miktar):
                    _pazarlik_erken_sat(
                        dukkan, oda, urun, etiket_ad, kullanici.id, miktar, kullanici.ad_soyad,
                    )
                    return jsonify({"success": True, "guncel_fiyat": miktar, "kazanan": etiket_ad})

                bota_haber_ver("yeni_pey_geldi", {"dukkan": dukkan, "kisi": etiket_ad, "fiyat": miktar})
                if not ahmet_sicak_soguk_seslendir(dukkan, oda, kullanici.ad_soyad, miktar):
                    ahmet_pey_reaksiyonunu_seslendir(
                        dukkan,
                        kullanici.ad_soyad,
                        miktar,
                        anons_ad,
                        anons_acilis,
                        anons_hemen,
                        anons_aciklama,
                    )
                _pey_duyur(
                    dukkan,
                    {
                        "urun_id": pey_urun_id,
                        "pey": miktar,
                        "kazanan": etiket_ad,
                        "kazanan_id": kullanici.id,
                    },
                )
                _son_onbes_saniyeyi_yenile(dukkan, oda)
                _nabiz_dokun(dukkan)
                return jsonify({"success": True, "guncel_fiyat": miktar, "kazanan": etiket_ad})

            return jsonify({"success": False, "mesaj": "Geçersiz işlem."}), 400
        except Exception as e:
            db.session.rollback()
            print(f"[PEY] islem hatasi: {e}", flush=True)
            return jsonify({"success": False, "mesaj": "Teklif işlenemedi."}), 500


@bp.route("/sahneye-al", methods=["POST"])
@admin_required
def sahneye_al():
    veri = request.json or {}
    try:
        urun_id = int(veri.get("urun_id"))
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
        return jsonify({"success": False, "mesaj": "Bu ürün şu an Diğer canlı sahnesinde."})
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
    for _t in takipciler:
        _iki_odayi(
            "urun_takip_bildirimi",
            {"dukkan": dukkan, "urun_id": urun_paket["id"], "mesaj": takip_metin},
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
        dukkan, urun_paket["ad"], urun_paket.get("fiyat") or 0, urun_paket.get("lot") or "",
    )
    _sahne_anlik_yayinla(dukkan)
    return jsonify({"success": True, "urun": urun_paket})


@bp.route("/mezat-baslat", methods=["POST"])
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
                veri.get("acilis_fiyat"), veri.get("hemen_al_fiyat"),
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
        paket = {"dukkan": dukkan, "kalan": kalan, "kalan_sure": kalan, "sayac_gorunsun": True}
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
            _iki_odayi(
                "diger_canli_sahne",
                {
                    "canli_yayin": True,
                    "secere": ozet.get("secere") if _secere_goster(ozet.get("secere")) else "",
                    "tarandi": bool(ozet.get("tarandi")),
                    "ai": bool(ozet.get("ai")),
                    "urun_adi": (canli_paket or {}).get("ad") or ozet.get("urun_adi") or "",
                    "lot": (canli_paket or {}).get("lot") or "",
                },
                dukkan,
            )
        except Exception:
            pass
    return jsonify({"success": True, "dukkan": dukkan})


@bp.route("/satis-bitir", methods=["POST"])
@admin_required
def satis_bitir():
    veri = request.json or {}
    dukkan = dukkan_dogrula(veri.get("dukkan", "gumus"))
    oda = odalar[dukkan]

    with oda_kilitleri[dukkan]:
        oda["sayac_aktif"] = False
        oda["sayac_gorev_id"] += 1
        oda["durum"]["sure_bitis"] = 0
        biten_urun_id = oda["aktif_urun_id"]
        oda["aktif_urun_id"] = None

        kazanan = str(oda["durum"].get("kazanan") or "").strip()
        kazanan_id = oda["durum"].get("kazanan_id")
        try:
            satis_fiyat = float(oda["durum"].get("pey") or 0)
        except (TypeError, ValueError):
            satis_fiyat = 0.0
        satis_gecerli = bool(
            kazanan
            and kazanan not in ("Yok", "Kimse", "None", "-")
            and (satis_fiyat > 0 or kazanan_id is not None)
        )

        urun = None
        satis_lot = ""
        satis_ad = "Eser"
        if biten_urun_id:
            urun = db.session.get(Urun, biten_urun_id)
            if urun:
                satis_lot = urun.lot_no
                satis_ad = urun.urun_adi or "Eser"
                if satis_gecerli:
                    fiyat = (
                        satis_fiyat
                        if satis_fiyat > 0
                        else float(urun.acilis_fiyati or 0)
                    )
                    satis_fiyat = fiyat
                    yazildi, alan, taze = _satisi_tamamla(
                        dukkan, urun, kazanan, kazanan_id, fiyat, tur=_satis_turu(oda),
                    )
                    if not yazildi:
                        return jsonify({
                            "success": False,
                            "mesaj": "Bu ürün bu turda zaten satıldı.",
                        }), 409
                    if alan.get("lot_no") not in (None, ""):
                        satis_lot = alan.get("lot_no")
                    if alan.get("baslik"):
                        satis_ad = alan.get("baslik")
                    _havuz_kaynagini_dusur(taze, kazanan, kazanan_id, fiyat)
                    urunu_kazanana_sepete_ekle(alan.get("urun_id") or biten_urun_id, kazanan, kazanan_id)
                    urun = taze
                else:
                    urun.durum = "Aktif"
                    urun.kazanan_adi = "Yok"
                    urun.kazanan_id = None
                    db.session.add(urun)
                    db.session.commit()
                    urun = None
                    if dukkan == "diger":
                        _havuz_odunc_pas(biten_urun_id)
            elif not satis_gecerli and dukkan == "diger":
                _havuz_odunc_pas(biten_urun_id)

        if satis_gecerli:
            oda["durum"]["durum"] = "Satıldı"
            _son_satisi_yaz(oda, kazanan, satis_fiyat, biten_urun_id)
            _diger_canli_satis_kaydet(
                dukkan,
                None,
                kazanan,
                kazanan_id,
                satis_fiyat,
                urun_adi=satis_ad,
                lot_no=satis_lot,
            )
            _bitir_paket = {
                "dukkan": dukkan,
                "urun_id": biten_urun_id,
                "satildi_mi": True,
                "kazanan": kazanan,
                "kazanan_id": kazanan_id,
                "fiyat": satis_fiyat,
            }
            _bitir_paket.update(
                _satis_olay_alanlari(
                    None,
                    kazanan,
                    kazanan_id,
                    satis_fiyat,
                    urun_adi=satis_ad,
                    lot_no=satis_lot,
                )
            )
            _iki_odayi("sayac_bitti", _bitir_paket, dukkan)
            bota_haber_ver(
                "satis_bitti",
                {"dukkan": dukkan, "kazanan": kazanan, "fiyat": satis_fiyat},
            )
            _sahneyi_bosa_al(dukkan, "satildi")
            ahmet_usta_anons_yap(
                dukkan, ahmet_satis_cumlesi(satis_lot, satis_ad, kazanan), tur="satis",
            )
            bota_haber_ver("ahmet_sifirla", {"dukkan": dukkan})
            _admin_satisi_duyur(
                dukkan, biten_urun_id, kazanan, satis_fiyat, "satis_bitir",
            )
        else:
            oda["durum"]["durum"] = "Pas"
            oda["durum"]["kazanan"] = "Yok"
            oda["durum"]["kazanan_id"] = None
            oda["durum"]["pey"] = 0
            _bitir_paket = {
                "dukkan": dukkan,
                "urun_id": biten_urun_id,
                "satildi_mi": False,
                "kazanan": "Yok",
                "kazanan_id": None,
                "fiyat": 0,
                "mesaj": "Mezat satılmadan sonlandırıldı.",
            }
            _bitir_paket.update(
                _satis_olay_alanlari(
                    urun,
                    "Yok",
                    None,
                    0,
                    urun_adi=satis_ad,
                    lot_no=satis_lot,
                )
            )
            _iki_odayi("sayac_bitti", _bitir_paket, dukkan)
            bota_haber_ver(
                "satis_bitti",
                {"dukkan": dukkan, "kazanan": "Yok", "fiyat": 0},
            )
            _sahneyi_bosa_al(dukkan, "pas")
            ahmet_usta_anons_yap(
                dukkan,
                "Mezat tamamlandı, alıcı çıkmadığı için ürün ayrılmıştır.",
                tur="sayac",
                kesinti=True,
            )
            bota_haber_ver("ahmet_sifirla", {"dukkan": dukkan})
    return jsonify({"success": True, "dukkan": dukkan})


@bp.route("/son-peyi-iptal-et", methods=["POST"])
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


@bp.route("/tek-urun-iptal-et", methods=["POST"])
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
    diger_sahipler = []
    try:
        # Çoklu stoklu satışta yalnızca ilgili müşterinin kalemi iptal edilir, stok +1 iade edilir.
        from moduller.web_panel.coklu_stok_satislari import coklu_stok_tekil_iptal

        with oda_kilitleri[dukkan]:
            coklu = coklu_stok_tekil_iptal(
                urun, veri.get("musteri_id"), veri.get("musteri_adi"), veri.get("satis_kayit_id"),
            )
        if coklu.get("durum") == "tamam":
            return jsonify({
                "success": True,
                "coklu_stok": True,
                "kalan_stok": coklu.get("kalan_stok"),
                "mesaj": (
                    f"Lot #{urun.lot_no} ({urun.urun_adi}) satışı {coklu['kullanici'].ad_soyad} dosyasından "
                    f"iptal edildi. Stok 1 iade edildi (kalan: {coklu.get('kalan_stok')})."
                ),
            })
        if coklu.get("durum") == "belirsiz":
            return jsonify({"success": False, "mesaj": "Bu ürün birden fazla müşteride var. Sayfayı yenileyip müşterinin kalemini tekrar seçin."})
        diger_sahipler = list(coklu.get("diger_sahipler") or [])
    except Exception as hata:
        db.session.rollback()
        print(f"[SATIS IPTAL] coklu stok iptali atlandi: {hata}", flush=True)
    try:
        with oda_kilitleri[dukkan]:
            Teklif.query.filter_by(urun_id=urun.id).delete()
            OnTeklif.query.filter_by(urun_id=urun.id).delete()
            sepet_sorgu = SepetItem.query.filter_by(urun_id=urun.id)
            if diger_sahipler:
                # Aynı ürünü mezatta kazanmış diğer müşterilerin sepeti korunur; stok 1 iade edilir.
                sepet_sorgu = sepet_sorgu.filter(~SepetItem.musteri_id.in_(diger_sahipler))
                if int(urun.stok_adedi or 0) <= 0:
                    urun.stok_adedi = 1
            sepet_sorgu.delete(synchronize_session=False)
            eski_kazanan = urun.kazanan_adi
            urun.durum = "Aktif"
            urun.kazanan_adi = "Yok"
            urun.kazanan_id = None
            urun.guncel_fiyat = float(urun.acilis_fiyati or 0)
            db.session.add(urun)
            db.session.commit()
            try:
                from moduller.web_panel.coklu_stok_satislari import kumbara_kayitlarini_sil

                kumbara_kayitlarini_sil(urun.id, ad=(eski_kazanan if diger_sahipler else None))
            except Exception as hata:
                print(f"[SATIS IPTAL] kumbara temizligi atlandi: {hata}", flush=True)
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
                    {"urun_id": urun.id, "pey": oda["durum"]["pey"], "kazanan": "Yok", "kazanan_id": None},
                )
        return jsonify({"success": True, "mesaj": f"Lot #{urun.lot_no} ({urun.urun_adi}) satışı iptal edildi."})
    except Exception as e:
        db.session.rollback()
        print(f"[SATIS IPTAL] {e}", flush=True)
        return jsonify({"success": False, "mesaj": "Satış iptal edilemedi."}), 500


@bp.route("/api/admin/otonom-mezat-kontrol", methods=["POST"])
@admin_required
def otonom_mezat_kontrol():
    try:
        veri = request.json or {}
        hedef = str(veri.get("dukkan", "tumu") or "tumu").strip().lower()
        durum = bool(veri.get("aktif", False))
        if hedef == "tumu":
            otonom_toplu_tetikle(durum)
            return jsonify({
                "success": True,
                "ok": True,
                "mesaj": "17 salon başlatılıyor..." if durum else "17 salon durduruluyor...",
            })
        hedefler = [dukkan_dogrula(hedef)]
        baslatilan = []
        lot_yok = []
        hatalar = []
        for d in hedefler:
            try:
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
                hatalar.append({"dukkan": d, "mesaj": "Otonom işlem hatası."})

        def _ad(kod):
            return (DUKKANLAR.get(kod) or {}).get("ad") or kod

        if durum:
            mesaj = f"{len(baslatilan)} salonda otonom tur tetiklendi."
            if lot_yok:
                mesaj += " Satılmamış lotu olmayan salonlar: " + ", ".join(_ad(k) for k in lot_yok) + "."
        else:
            mesaj = f"Otonom mezat durduruldu: {_ad(hedef)}. Sahneler ve sayaçlar kapatıldı."
        if hatalar:
            mesaj += " Hata: " + "; ".join(f"{_ad(h['dukkan'])}: {h['mesaj']}" for h in hatalar)

        durumlar = {}
        for kod in DUKKANLAR:
            if dukkan_kalici_durum is not None:
                try:
                    durumlar[kod] = dukkan_kalici_durum.otonom_mu(kod)
                    continue
                except Exception:
                    pass
            durumlar[kod] = bool(odalar[kod].get("otonom_aktif"))
        return jsonify({
            "success": not hatalar,
            "mesaj": mesaj,
            "baslatilan_dukkanlar": baslatilan,
            "lot_bulunamayan": lot_yok,
            "hatalar": hatalar,
            "durumlar": durumlar,
        }), (200 if not hatalar else 500)
    except Exception as hata:
        db.session.rollback()
        print(f"[OTONOM KONTROL] {hata}", flush=True)
        return jsonify({"success": False, "mesaj": "Otonom kontrol başarısız."}), 500


@bp.route("/api/diger/kameradan-tara", methods=["POST"])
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
    _iki_odayi(
        "diger_canli_sahne",
        {
            "canli_yayin": bool(paket),
            "secere": secere if ai else "",
            "tarandi": bool(ai and secere),
            "ai": ai,
            "urun_adi": ad,
            "lot": (paket or {}).get("lot") or "",
        },
        "diger",
    )
    return jsonify({
        "success": True,
        "urun_adi": ad,
        "secere": secere if ai else "",
        "ai": ai,
        "tarandi": bool(ai and secere),
    })


@bp.route("/api/diger/urun-tanit", methods=["POST"])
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


@bp.route("/api/diger/havuz-urunler", methods=["GET"])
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
        print(f"[HAVUZ] liste alinamadi: {hata}", flush=True)
        return jsonify({
            "success": False,
            "mesaj": "Havuz listesi alınamadı.",
            "on_teklifliler": [],
            "tum_urunler": [],
        }), 200
    finally:
        db.session.remove()


@bp.route("/api/diger/sahne-kuyrugu", methods=["GET"])
def diger_sahne_kuyrugu():
    from diger_canli_sahne import kuyruk_listesi

    return jsonify({"success": True, "dukkan": "diger", "siradaki_urunler": kuyruk_listesi()})


@bp.route("/api/diger/sahne-kuyrugu/ekle", methods=["POST"])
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
        return jsonify({"success": oldu, "mesaj": mesaj, "siradaki_urunler": liste}), (200 if oldu else 409)
    finally:
        db.session.remove()


@bp.route("/api/diger/sahne-kuyrugu/cikar", methods=["POST"])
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


@bp.route("/api/diger/sahne-kuyrugu/sahneye-al", methods=["POST"])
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


@bp.route("/api/diger/havuzdan-sahneye-al", methods=["POST"])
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


@bp.route("/api/diger/satis-kayitlari", methods=["GET"])
@admin_required
def diger_satis_kayitlari():
    from diger_canli_sahne import satis_kayitlari

    kayitlar, sepetler = _diger_satis_paketle(satis_kayitlari())
    return jsonify({"success": True, "kayitlar": kayitlar, "sepetler": sepetler})


@bp.route("/api/diger/musteri-sepeti", methods=["GET"])
def diger_musteri_sepeti():
    from diger_canli_sahne import kumbara_gece_birlestir, musteri_sepeti_bul, satis_kayitlari

    yonetici = session.get("is_admin") is True and session.get("admin_2fa_ok") is True
    try:
        oturum_id = int(session.get("kullanici_id") or session.get("musteri_id") or 0)
    except (TypeError, ValueError):
        oturum_id = 0
    istenen_isim = (request.args.get("isim") or "").strip()
    if not yonetici:
        if oturum_id <= 0:
            return jsonify({
                "success": False,
                "oturum_gerekli": True,
                "mesaj": "Sepet bilgisi için üye girişi gereklidir.",
                "kayitlar": [],
                "sepet": {"toplam_tutar": 0.0, "kargo_ucreti": 0.0, "kargo_destegi": 0.0, "net_odenecek": 0.0},
            }), 401
        oturum_kullanici = db.session.get(Kullanici, oturum_id)
        if not oturum_kullanici or oturum_kullanici.silindi_mi:
            return jsonify({"success": False, "oturum_gerekli": True, "mesaj": "Oturum geçersiz.", "kayitlar": []}), 401
        kendi_adi = _tr_kucuk(oturum_kullanici.ad_soyad or "")
        if istenen_isim and _tr_kucuk(istenen_isim) != kendi_adi:
            return jsonify({"success": False, "mesaj": "Başka bir müşterinin sepet bilgisine erişemezsiniz."}), 403
        istenen_isim = oturum_kullanici.ad_soyad or ""

    kaynak = kumbara_gece_birlestir(list(satis_kayitlari()) + _kumbara_capraz_kayitlari())
    tekil, sepet, sepetler = musteri_sepeti_bul(
        kaynak, istenen_isim, request.args.get("platform") or None,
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


@bp.route("/api/diger/satis-odendi", methods=["POST"])
@admin_required
def diger_satis_odendi():
    from diger_canli_sahne import satis_kayitlari, satis_odendi_isaretle

    veri = request.json or {}
    kayit = satis_odendi_isaretle(veri.get("id"))
    if kayit is None:
        return jsonify({"success": False, "mesaj": "Satış kaydı bulunamadı."}), 404
    kayitlar, _sepetler = _diger_satis_paketle(satis_kayitlari())
    bulunan = next((satir for satir in kayitlar if satir.get("id") == kayit.get("id")), None)
    return jsonify({"success": True, "kayit": bulunan or kayit})


@bp.route("/api/diger/izleyici-ayril", methods=["POST"])
def diger_izleyici_ayril_http():
    if session.get("is_admin"):
        return ("", 204)
    veri = request.get_json(silent=True) or {}
    if str(veri.get("dukkan") or "").strip().lower() != "diger":
        return ("", 204)
    if diger_canli_kapi.ayril(veri.get("oturum"), veri.get("nesil")):
        _diger_izleyici_duyur()
    return ("", 204)


__all__ = ["bp"]

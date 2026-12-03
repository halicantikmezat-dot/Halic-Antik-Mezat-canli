"""Güvenlik, kimlik doğrulama, OTP, kara liste, otomatik ban ve yönetici 2FA/giriş kapıları."""

import hmac
import os
import random
import re
import threading
import time
import uuid
from datetime import timedelta, timezone

from flask import jsonify, redirect, request, session, url_for
from sqlalchemy import func, or_, text
from werkzeug.security import check_password_hash, generate_password_hash

from moduller.cekirdek import (
    IS_SQLITE,
    _dis_agda_varsayilan_sifre_kapali,
    _iki_asama_acik,
    _rate_limit_kontrol,
    _rate_limit_sifirla,
    admin_required,
    admin_sifre_hash_oku,
    admin_sifre_hash_yaz,
    app,
    db,
    get_client_ip,
    get_device_fingerprint,
    socketio,
    suan_utc,
    totp,
)
from moduller.web_panel.modeller import (
    KaraListe,
    Kullanici,
    Urun,
    _kullanici_kolonu_var_mi,
    kullanici_ve_kara_liste_onar,
)

KAYIT_PEY_MESAJI = "Teklif verebilmek için lütfen önce kayıt olun ve giriş yapın"
BAN_MESAJI = "Hesabınız yönetici tarafından askıya alınmıştır. Detaylar için mezat yönetimi ile iletişime geçin"
UYGUNSUZ_KELIMELER = (
    "amk", "aq", "orospu", "orosp", "pic", "piç", "siktir", "sikeyim", "sikerim",
    "yarrak", "yarak", "gotveren", "götveren", "pezevenk", "kahpe", "amina",
    "amına", "amcik", "amcık", "fuck", "shit", "bitch",
)
kullanici_soketleri = {}

GECICI_POSTA_PARCALARI = (
    "tempmail", "10minutemail", "guerrillamail", "mailinator", "yopmail",
    "trashmail", "getnada", "temp-mail", "fakemail", "throwaway",
    "sharklasers", "maildrop", "dispostable", "guerrillamailblock",
)
ON_ODEME_MESAJI = (
    "Yeni katılımcı olduğunuz için 5. üründe ön ödeme yapmanız gerekmektedir; "
    "ön ödeme tamamlanana kadar yeni alım hakkınız durdurulmuştur"
)


def kullanici_banli_mi(kullanici):
    if not kullanici:
        return False
    return bool(getattr(kullanici, "is_banned", False) or kullanici.durum == "engellendi")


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
                var = (
                    db.session.execute(
                        text(
                            "SELECT 1 FROM information_schema.columns "
                            "WHERE table_name = 'kara_liste' AND column_name = :kolon"
                        ),
                        {"kolon": kolon},
                    ).first()
                    is not None
                )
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
            db.session.execute(text(f"UPDATE kullanici SET {kolon} = FALSE WHERE id = :i"), {"i": kayit.id})
        kara_listeden_sil(kayit)


def ban_kalintilarini_temizle():
    try:
        acik = Kullanici.query.filter(
            or_(Kullanici.is_banned.is_(False), Kullanici.is_banned.is_(None)),
            Kullanici.durum != "engellendi",
        ).all()
        for kayit in acik:
            KaraListe.query.filter(KaraListe.kaynak_id == kayit.id).delete(synchronize_session=False)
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
    if KaraListe.query.filter_by(telefon=telefon, email=email, cihaz_kodu=cihaz, ip_adresi=ip).first():
        return
    db.session.add(KaraListe(telefon=telefon, email=email, cihaz_kodu=cihaz, ip_adresi=ip, kaynak_id=kullanici.id))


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
    return kara_liste_cakisma((telefon or "").strip(), (email or "").strip().lower(), (cihaz or "").strip(), (ip or "").strip()) is not None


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
    return jsonify({"success": False, "on_odeme_gerekli": True, "mesaj": ON_ODEME_MESAJI, "yonlendir": "/pos"}), 403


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
    socketio.emit("kullanici_engellendi", {"kullanici_id": kullanici.id, "ban": True, "mesaj": BAN_MESAJI})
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
    host = os.environ.get("SMTP_HOST", "").strip()
    if not host or not alici:
        print("[OTP] SMTP_HOST tanımlı değil; e-posta gönderilemedi.", flush=True)
        return False
    try:
        import smtplib
        from email.message import EmailMessage

        ileti = EmailMessage()
        ileti["Subject"] = "HAMİDOCANLI doğrulama kodu"
        ileti["From"] = os.environ.get("SMTP_FROM", "").strip() or os.environ.get("SMTP_USER", "")
        ileti["To"] = alici
        ileti.set_content(f"HAMİDOCANLI doğrulama kodunuz: {kod}\nKod 10 dakika geçerlidir.")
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
        return jsonify({"status": "error", "success": False, "message": "Ad, telefon ve e-posta zorunludur", "mesaj": "Ad, telefon ve e-posta zorunludur"})
    if not sozlesme:
        return jsonify({"status": "error", "success": False, "message": "Mezat şartnamesini kabul etmelisiniz", "mesaj": "Mezat şartnamesini kabul etmelisiniz"})
    if gecici_posta_mi(mail):
        return jsonify({"status": "error", "success": False, "message": "Geçici e-posta adresleri kabul edilmez", "mesaj": "Geçici e-posta adresleri kabul edilmez"})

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
        return jsonify({"status": "success", "message": "Giriş başarılı", "success": True, "musteri_id": kayit.id, "durum": "onayli", "onayli_mi": True, "is_verified": True, "dogrulama_gerekli": False, "mesaj": "Giriş başarılı", "user": govde})

    def bul():
        return Kullanici.query.filter(or_(Kullanici.telefon == tel, func.lower(Kullanici.email) == mail.lower())).order_by(Kullanici.id.asc()).first()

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
        govde = {"status": "pending", "success": True, "dogrulama_gerekli": True, "musteri_id": kayit.id, "mesaj": mesaj, "message": mesaj}
        if not gitti and app.debug:
            govde["test_kod"] = kod
        return jsonify(govde)

    try:
        kullanici_ve_kara_liste_onar()
    except Exception as hata:
        db.session.rollback()
        return jsonify({"status": "error", "success": False, "message": str(hata), "mesaj": str(hata)}), 500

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
            return jsonify({"status": "error", "success": False, "ban": True, "mesaj": BAN_MESAJI, "message": BAN_MESAJI}), 403

        kullanici = bul()
        if kullanici and kullanici_banli_mi(kullanici):
            kara_listeye_yaz(kullanici)
            db.session.commit()
            return jsonify({"status": "error", "success": False, "ban": True, "mesaj": BAN_MESAJI, "message": BAN_MESAJI}), 403

        if kullanici and bool(kullanici.is_verified) and (kullanici.durum or "") == "onayli" and not kullanici.silindi_mi:
            kullanici.ip_adresi = ip
            kullanici.cihaz_kodu = cihaz or kullanici.cihaz_kodu
            db.session.commit()
            return yanit(kullanici)

        if kullanici:
            kimligi_yaz(kullanici)
        else:
            kullanici = Kullanici(
                ad_soyad=ad, telefon=tel, email=mail, adres=adres or None,
                sifre_hash=generate_password_hash(uuid.uuid4().hex),
                bonus=0.0, puan=100.0, onayli_mi=False, is_verified=False,
                is_banned=False, durum="bekliyor", sozlesme_onay=True,
                ip_adresi=ip, cihaz_kodu=cihaz, kayit_tarihi=suan_utc(), silindi_mi=False,
            )
            db.session.add(kullanici)
        if not kullanici.sifre_hash:
            kullanici.sifre_hash = generate_password_hash(uuid.uuid4().hex)
        kod = otp_kaydet(kullanici)
        db.session.flush()
        try:
            with db.session.begin_nested():
                db.session.execute(text("UPDATE kullanici SET sifre = '' WHERE id = :i AND (sifre IS NULL OR sifre = '')"), {"i": kullanici.id})
        except Exception:
            pass
        db.session.commit()
    except Exception as hata:
        db.session.rollback()
        return jsonify({"status": "error", "success": False, "message": str(hata), "mesaj": str(hata)}), 500

    try:
        gitti = otp_epostayi_bekletmeden_gonder(kullanici.email or mail, kod)
    except Exception:
        gitti = False
    return kod_yaniti(kullanici, kod, gitti)


@app.route("/profil-guncelle", methods=["POST"])
def profil_guncelle():
    veri = request.json or {}
    yonetici = session.get("is_admin") is True and session.get("admin_2fa_ok") is True
    try:
        oturum_id = int(session.get("kullanici_id") or session.get("musteri_id") or 0)
    except (TypeError, ValueError):
        oturum_id = 0
    try:
        hedef_id = int(veri.get("musteri_id") or veri.get("id") or oturum_id or 0)
    except (TypeError, ValueError):
        hedef_id = 0
    if not yonetici:
        if oturum_id <= 0:
            return jsonify({"success": False, "oturum_gerekli": True, "mesaj": "Profil güncelleme için üye girişi gereklidir."}), 401
        if hedef_id > 0 and hedef_id != oturum_id:
            return jsonify({"success": False, "mesaj": "Başka bir müşterinin profilini güncelleyemezsiniz."}), 403
        hedef_id = oturum_id
    ad = (veri.get("ad") or veri.get("ad_soyad") or "").strip()
    tel = (veri.get("tel") or veri.get("telefon") or "").strip()
    mail = (veri.get("mail") or veri.get("email") or "").strip()
    adres = (veri.get("adres") or "").strip()
    if not ad or not tel:
        return jsonify({"success": False, "mesaj": "Ad ve telefon zorunludur."})
    kullanici = db.session.get(Kullanici, hedef_id) if hedef_id > 0 else None
    if not kullanici or kullanici.silindi_mi:
        return jsonify({"success": False, "mesaj": "Profil bulunamadı."})
    if gecici_posta_mi(mail):
        return jsonify({"success": False, "mesaj": "Geçici e-posta adresleri kabul edilmez."})
    if kimlik_engeli(kullanici, telefon=tel, email=mail, cihaz=istek_cihaz_kodu(veri), ip=get_client_ip()):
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
    except Exception:
        db.session.rollback()
        return jsonify({"success": False, "mesaj": "Profil kaydedilemedi."})
    return jsonify({"success": True, "mesaj": "Profil başarıyla güncellendi."})


@app.route("/profil-sil", methods=["POST"])
@app.route("/profil_sil", methods=["POST"])
@app.route("/hesap_sifirla", methods=["POST"])
def profil_sil():
    veri = request.json or {}
    yonetici = session.get("is_admin") is True and session.get("admin_2fa_ok") is True
    try:
        oturum_id = int(session.get("kullanici_id") or session.get("musteri_id") or 0)
    except (TypeError, ValueError):
        oturum_id = 0
    try:
        hedef_id = int(veri.get("musteri_id") or veri.get("id") or oturum_id or 0)
    except (TypeError, ValueError):
        hedef_id = 0
    if not yonetici:
        if oturum_id <= 0:
            return jsonify({"success": False, "oturum_gerekli": True, "mesaj": "Hesap sıfırlama için üye girişi gereklidir."}), 401
        if hedef_id > 0 and hedef_id != oturum_id:
            return jsonify({"success": False, "mesaj": "Başka bir müşterinin hesabını silemezsiniz."}), 403
        hedef_id = oturum_id
    kullanici = db.session.get(Kullanici, hedef_id) if hedef_id > 0 else None
    if kullanici:
        kullanici.silindi_mi = True
        kullanici.silinme_tarihi = suan_utc()
        kullanici.cihaz_kodu = None
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            return jsonify({"status": "error", "success": False, "mesaj": "Hesap sıfırlanamadı."})
    session.clear()
    return jsonify({"status": "success", "message": "Hesap sifirlandi", "success": True, "mesaj": "Hesap sifirlandi"})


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
        return jsonify({"success": False, "mesaj": "Çok fazla doğrulama denemesi. Bir dakika sonra tekrar deneyin."}), 429
    veri = request.json or {}
    kod = "".join(ch for ch in str(veri.get("kod") or "") if ch.isdigit())
    try:
        kullanici = db.session.get(Kullanici, int(veri.get("musteri_id") or 0))
    except Exception:
        kullanici = None
    if not kullanici or kullanici.silindi_mi:
        return jsonify({"success": False, "mesaj": "Kayıt bulunamadı."})
    if kimlik_engeli(kullanici, cihaz=istek_cihaz_kodu(veri), ip=get_client_ip()):
        return jsonify({"success": False, "ban": True, "mesaj": BAN_MESAJI})
    bitis = getattr(kullanici, "otp_bitis", None)
    if bitis is not None:
        if bitis.tzinfo is None:
            bitis = bitis.replace(tzinfo=timezone.utc)
        if bitis < suan_utc():
            return jsonify({"success": False, "mesaj": "Doğrulama kodunun süresi doldu. Yeniden kayıt olun."})
    beklenen = getattr(kullanici, "otp_code", None) or kullanici.dogrulama_kodu or ""
    if not beklenen or not kod or not hmac.compare_digest(str(kod), str(beklenen)):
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
        return jsonify({"success": False, "mesaj": "Çok fazla hatalı giriş. 15 dakika sonra tekrar deneyin."}), 429
    if _dis_agda_varsayilan_sifre_kapali():
        return jsonify({"success": False, "mesaj": "Dış ağdan giriş için ADMIN_PASSWORD ortam değişkeni tanımlanmalıdır."}), 403
    if check_password_hash(admin_sifre_hash_oku(), girilen_sifre):
        _rate_limit_sifirla(giris_anahtari)
        if not _iki_asama_acik():
            session["is_admin"] = True
            session["admin_2fa_ok"] = True
            session.pop("admin_sifre_ok", None)
            return jsonify({"success": True, "iki_asama": False, "yonlendir": "/admin", "mesaj": "Giriş başarılı."})
        session["admin_sifre_ok"] = True
        return jsonify({"success": True, "iki_asama": True, "yonlendir": "/admin-2fa", "mesaj": "Şifre doğrulandı, 2FA kodunu giriniz."})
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
        return jsonify({"success": False, "mesaj": "Yetkisiz oturum! Önce şifrenizi girin."}), 401
    veri = request.json or {}
    girilen_kod = str(veri.get("kod", "")).strip()
    if not _iki_asama_acik():
        session["is_admin"] = True
        session["admin_2fa_ok"] = True
        session.pop("admin_sifre_ok", None)
        return jsonify({"success": True, "mesaj": "İki aşamalı doğrulama kapalı. Panele alınıyorsunuz."})
    if totp is not None and totp.verify(girilen_kod, valid_window=1):
        session["is_admin"] = True
        session["admin_2fa_ok"] = True
        session.pop("admin_sifre_ok", None)
        return jsonify({"success": True, "mesaj": "Doğrulama başarılı, panele yönlendiriliyorsunuz."})
    return jsonify({"success": False, "mesaj": "Geçersiz veya süresi dolmuş 2FA kodu!"}), 400


@app.route("/admin-sifre-degistir", methods=["POST"])
@admin_required
def admin_sifre_degistir():
    veri = request.get_json(silent=True) or {}
    eski = str(veri.get("eski_sifre") or "")
    yeni = str(veri.get("yeni_sifre") or "")
    if not check_password_hash(admin_sifre_hash_oku(), eski):
        return jsonify({"success": False, "mesaj": "Mevcut şifre hatalı."}), 400
    if len(yeni.strip()) < 4:
        return jsonify({"success": False, "mesaj": "Yeni şifre en az 4 karakter olmalı."}), 400
    admin_sifre_hash_yaz(generate_password_hash(yeni.strip()))
    session["is_admin"] = True
    session["admin_2fa_ok"] = True
    return jsonify({
        "success": True,
        "mesaj": "Şifre bu süreç için güncellendi. Kalıcı olması için ADMIN_PASSWORD_HASH ortamını da yenileyin.",
    })


@app.route("/admin-cikis-yap", methods=["POST", "GET"])
def admin_cikis_yap():
    session.pop("is_admin", None)
    session.pop("admin_2fa_ok", None)
    session.pop("admin_sifre_ok", None)
    return redirect(url_for("izleyici_index"))

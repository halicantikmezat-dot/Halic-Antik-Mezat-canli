"""Socket.IO olayları, izleyici/hayalet temizliği, gizli reji ve patron mikrofonu (`moduller/yayin_koprusu`)."""

import base64
import collections
import hashlib
import os
import re
import threading
import time
import uuid

from flask import request, session
from flask_socketio import emit, join_room, leave_room

import diger_canli_kapi
from moduller.cekirdek import (
    DUKKANLAR,
    _izleyici_kilit,
    _kimlik_sid,
    _oturumu_birak,
    _rate_kovalar,
    _sid_kimlikler,
    _sid_zaman,
    aktif_izleyiciler,
    app,
    db,
    dukkan_dogrula,
    izleyici_adlari,
    oda_kilitleri,
    odalar,
    socketio,
)
from moduller.web_panel.guvenlik import (
    metin_uygunsuz_mu,
    sokete_kullanici_bagla,
    soketten_kullanici_kopar,
)
from moduller.web_panel.modeller import Urun
from moduller.yayin_koprusu.mezat_motoru import (
    _dukkan_etiketi,
    _nabiz_dokun,
    _reji_hedef_listesi,
    _sahne_durumu_paketi,
    _sahne_urun_bilgisi,
    _satis_tebrik_bitti,
    _sayaci_tetikle,
)
from moduller.yayin_koprusu.spiker_ses import (
    _diger_spiker_durumunu_duyur,
    _diger_spiker_paketi,
    _diger_spiker_sessizlestir,
    _havuzda_calistir,
    _iki_odayi,
    _openai_metin_iste,
    _openai_ses_istemcisi,
    _patron_papaganini_sil,
    _patron_sistemi,
    ahmet_ses_akisi,
    ahmet_usta_anons_yap,
    ses_metnini_temizle,
)

_ozel_kilit = threading.Lock()
_dukkan_izleyici = {}
_sid_dukkan = {}
_ozel_davet = {}
_ozel_oda = {}
_son_duzeltme_ani = {}

_PATRON_DEVRALMA = (
    "Patron sen hiç yorulma, mikrofon bende, salonu şimdi ayağa kaldırıyorum!",
    "Tamam patron, sen çayını yudumla, sahne bende, fiyatı ben ısıtıyorum!",
    "Duydum patron, sen kenara çekil, ben bu salonu bir dakikada ayaklandırırım!",
)
_patron_devir_sira = 0
_SOKETLER_BAGLI = False


def dukkan_izleyici_sayisi(kod):
    with _ozel_kilit:
        return len(_dukkan_izleyici.get(kod) or {})


def _patron_yazi_sade(metin):
    s = str(metin or "").casefold()
    for eski, yeni in (
        ("ı", "i"), ("ş", "s"), ("ğ", "g"), ("ü", "u"), ("ö", "o"), ("ç", "c"), ("â", "a"),
    ):
        s = s.replace(eski, yeni)
    return s


def _patron_emir_turu(metin):
    s = _patron_yazi_sade(metin)
    if any(
        k in s
        for k in (
            "3 dakika",
            "uc dakika",
            "sureyi ac",
            "sureyi baslat",
            "sayaci baslat",
            "sayac baslat",
            "sayaci ac",
        )
    ):
        return "sayac"
    if any(k in s for k in ("kac para", "fiyat", "ne kadar", "kactan", "kaca", "kac lir")):
        return "fiyat"
    if any(
        k in s
        for k in ("tanit", "bastan anlat", "bir daha anlat", "tekrar anlat", "hikaye", "ozellig")
    ):
        return "tanitim"
    return "genel"


def _patron_emrini_uygula(dukkan, metin):
    with app.app_context():
        try:
            patron_komut = _patron_papaganini_sil(metin).strip()
            if len(patron_komut) < 2:
                return
            if _diger_reji_emri_varsa_uygula(dukkan, patron_komut):
                return
            if _patron_emir_turu(patron_komut) == "sayac":
                _sayaci_tetikle(dukkan)
            _urun, ad, aciklama, acilis, guncel = _sahne_urun_bilgisi(dukkan)
            aktif_urun = {
                "baslik": ad or "Antika Eser",
                "aciklama": aciklama or "",
                "baslangic_fiyati": acilis,
                "anlik_fiyat": guncel,
            }
            try:
                yanit = _openai_metin_iste(
                    _patron_sistemi(aktif_urun, patron_komut),
                    "Canlı yayındaki izleyicilere söyleyeceğin anonsu yaz.",
                )
            except Exception as hata:
                print(f"[PATRON] {hata}", flush=True)
                yanit = ""
            yanit = _patron_papaganini_sil(yanit)
            if not yanit or yanit.casefold() == patron_komut.casefold():
                return
            ahmet_usta_anons_yap(dukkan, yanit, tur="anons")
        finally:
            db.session.remove()


def _patron_sesini_metne_cevir(yol):
    istemci = _openai_ses_istemcisi()
    if istemci is None:
        print("[PATRON SESİ] Ses anlaşılmadı, OpenAI anahtarı yok.", flush=True)
        return ""

    def _cevir():
        with open(yol, "rb") as dosya:
            return istemci.with_options(timeout=7.5).audio.transcriptions.create(
                model="whisper-1",
                file=dosya,
                language="tr",
            )

    cevap = _havuzda_calistir(_cevir, 8.0)
    return str(getattr(cevap, "text", "") or "").strip()


def _patron_sunucuya_dondu(metin):
    s = _patron_yazi_sade(metin)
    return any(
        k in s
        for k in (
            "sunucu",
            "spiker",
            "mezatci",
            "kralice",
            "nazli",
            "sana soyluyorum",
            "bana bak",
            "sen anlat",
            "sen devam",
            "mikrofon sende",
            "mikrofonu al",
            "devral",
            "pas at",
            "pasliyorum",
            "seni dinle",
            "sus artik",
            "birak",
            "yanlis yaptin",
            "fiyati kacirdin",
            "duzelt sunucu",
        )
    )


def _patron_yayinina_cevap(dukkan, metin):
    global _patron_devir_sira
    temiz = ses_metnini_temizle(metin)
    if len(temiz) < 2:
        return
    if dukkan == "diger" and (diger_canli_kapi.emir_karari(temiz) or diger_canli_kapi.sessiz_mi()):
        socketio.emit(
            "yeni_canli_yorum",
            {
                "platform": "Patron",
                "kullanici": "Patron",
                "mesaj": temiz,
                "yorum": temiz,
                "zaman": time.strftime("%H:%M:%S"),
                "dukkan": dukkan,
            },
            room=dukkan,
        )
        _nabiz_dokun(dukkan)
        _diger_reji_emri_varsa_uygula(dukkan, temiz)
        return
    socketio.emit(
        "yeni_canli_yorum",
        {
            "platform": "Patron",
            "kullanici": "Patron",
            "mesaj": temiz,
            "yorum": temiz,
            "zaman": time.strftime("%H:%M:%S"),
            "dukkan": dukkan,
        },
        room=dukkan,
    )
    _nabiz_dokun(dukkan)
    if not _patron_sunucuya_dondu(temiz):
        return
    yanit = _PATRON_DEVRALMA[_patron_devir_sira % len(_PATRON_DEVRALMA)]
    _patron_devir_sira += 1
    ahmet_usta_anons_yap(dukkan, yanit, tur="anons")


def _reji_admin_yaz(sid, mesaj):
    paket = {"mesaj": mesaj, "zaman": time.strftime("%H:%M:%S")}
    hedef = sid or "admin_room"
    socketio.emit("reji_geri_bildirim", paket, room=hedef)


def _reji_emrini_uygula(dukkan, metin, sid=None, bildir=True):
    """Gizli reji: GPT yanıtı sohbete yazılmaz, seslenir."""
    with app.app_context():
        try:
            komut = _patron_papaganini_sil(metin).strip()
            komut = re.sub(r"^\[PATRON GİZLİ EMRİ\]\s*", "", komut, flags=re.IGNORECASE).strip()
            if len(komut) < 2:
                _reji_admin_yaz(
                    sid,
                    "[Gizli Reji] Kayıt sessiz veya anlaşılamadı. Mikrofonu basılı tutup net konuşun, sonra bırakın.",
                )
                return
            if _diger_reji_emri_varsa_uygula(dukkan, komut, sid=sid, bildir=bildir):
                return
            if _patron_emir_turu(komut) == "sayac":
                _sayaci_tetikle(dukkan)
            _urun, ad, aciklama, acilis, guncel = _sahne_urun_bilgisi(dukkan)
            aktif_urun = {
                "baslik": ad or "Antika Eser",
                "aciklama": aciklama or "",
                "baslangic_fiyati": acilis,
                "anlik_fiyat": guncel,
            }
            try:
                yanit = _openai_metin_iste(
                    _patron_sistemi(aktif_urun, "[PATRON GİZLİ EMRİ] " + komut),
                    "Gizli reji emrini uygula. İzleyiciye söyleyeceğin anonsu yaz. Emri, patronu ve kulaklığı ağzına alma.",
                    max_tokens=220,
                    zaman_asimi=8,
                )
            except Exception as hata:
                print(f"[GIZLI REJI] {hata}", flush=True)
                yanit = ""
            yanit = _patron_papaganini_sil(yanit)
            if not yanit or yanit.casefold() == komut.casefold():
                if bildir:
                    _reji_admin_yaz(
                        sid,
                        "[Gizli Reji] Komut duyuldu ama sunucu yanıtı üretilemedi. Biraz daha net tekrar deneyin.",
                    )
                return
            ahmet_ses_akisi(dukkan, yanit, tur="anons", kesinti=False, gizli=True)
            if bildir:
                _reji_admin_yaz(
                    sid, "[Gizli Reji Komutu İletildi] " + _dukkan_etiketi(dukkan) + " " + komut
                )
        finally:
            db.session.remove()


def _patron_sesini_isle(dukkan, ses_b64, uzanti, gizli=True, sid=None):
    import tempfile

    yol = ""
    try:
        try:
            ham = base64.b64decode(ses_b64)
        except Exception:
            if gizli:
                _reji_admin_yaz(sid, "[Gizli Reji] Ses kaydı bozuk. Tekrar basılı tutup konuşun.")
            return
        if len(ham) < 400:
            if gizli:
                _reji_admin_yaz(
                    sid,
                    "[Gizli Reji] Kayıt çok kısa veya sessiz. Mikrofonu basılı tutup net konuşun, sonra bırakın.",
                )
            return
        if gizli and _openai_ses_istemcisi() is None:
            _reji_admin_yaz(sid, "[Gizli Reji] Ses motoru anahtarı yok, kayıt metne çevrilemedi.")
            return
        fd, yol = tempfile.mkstemp(prefix="temp_patron_voice_", suffix="." + uzanti)
        os.close(fd)
        with open(yol, "wb") as dosya:
            dosya.write(ham)
        try:
            metin = _patron_papaganini_sil(_patron_sesini_metne_cevir(yol))
        except Exception as hata:
            print(f"[PATRON SESİ] Transkripsiyon hatası: {hata}", flush=True)
            if gizli:
                _reji_admin_yaz(sid, "[Gizli Reji] Ses metne çevrilemedi. Tekrar deneyin.")
            return
        if len(metin) < 2:
            if gizli:
                _reji_admin_yaz(
                    sid,
                    "[Gizli Reji] Kayıt sessiz veya anlaşılamadı. Biraz daha uzun ve net konuşup tekrar deneyin.",
                )
            return
        hedefler = dukkan if isinstance(dukkan, (list, tuple)) else [dukkan]
        if gizli:
            for kod in hedefler:
                socketio.start_background_task(
                    _reji_emrini_uygula, kod, metin, sid, len(hedefler) == 1,
                )
            if len(hedefler) > 1:
                _reji_admin_yaz(sid, "[Gizli Reji] Tüm dükkanlara iletildi: " + metin)
            return
        for kod in hedefler:
            socketio.start_background_task(_patron_emrini_uygula, kod, metin)
    except Exception as hata:
        print(f"[PATRON SESİ] Ses anlaşılmadı: {hata}", flush=True)
        if gizli:
            _reji_admin_yaz(sid, "[Gizli Reji] Ses işlenemedi. Tekrar deneyin.")
    finally:
        if yol and os.path.exists(yol):
            try:
                os.remove(yol)
            except OSError:
                pass


def _reji_yetkili_mi():
    return session.get("is_admin") is True and session.get("admin_2fa_ok") is True


def _reji_ses_komutunu_al(veri):
    if not _reji_yetkili_mi():
        _reji_admin_yaz(request.sid, "[Gizli Reji] Yönetici 2FA oturumu gerekli. Panele yeniden girin.")
        return
    veri = veri or {}
    ses = str(veri.get("audio") or "")
    if not ses or len(ses) > 8000000:
        _reji_admin_yaz(
            request.sid,
            "[Gizli Reji] Kayıt boş veya çok kısa. Mikrofonu basılı tutup net konuşun, sonra bırakın.",
        )
        return
    mime = str(veri.get("mime") or "audio/webm")
    uzanti = "wav" if "wav" in mime else "webm"
    hedefler = _reji_hedef_listesi(veri.get("room") or veri.get("dukkan") or "gumus")
    gizli = bool(veri.get("gizli", True))
    socketio.start_background_task(
        _patron_sesini_isle, hedefler, ses, uzanti, gizli, request.sid,
    )


def _katilana_sahneyi_ver(dukkan):
    emit("sahne_durumu", _sahne_durumu_paketi(dukkan), to=request.sid)


def _diger_izleyici_duyur():
    sayi, isimler = diger_canli_kapi.anlik()
    socketio.emit(
        "izleyici_sayisi_guncelle",
        {"dukkan": "diger", "sayi": sayi, "isimler": isimler},
        room="diger",
    )


def _diger_mikrofon_paketi():
    kapali = bool(diger_canli_kapi.mic_kapali_mi())
    return {
        "dukkan": "diger",
        "mic_kapali": kapali,
        "sus": bool(diger_canli_kapi.canli_ses_kesik_mi()),
    }


def _diger_mikrofon_duyur():
    socketio.emit("diger_mikrofon_durum", _diger_mikrofon_paketi(), room="diger")


def _diger_reji_emri_varsa_uygula(dukkan, metin, sid=None, bildir=False):
    if dukkan != "diger":
        return False
    karar = diger_canli_kapi.emir_karari(metin)
    if karar == "sus":
        _diger_spiker_sessizlestir()
        ahmet_ses_akisi(
            "diger",
            diger_canli_kapi.ONAY_CUMLESI,
            tur="anons",
            kesinti=False,
            susturma_as=True,
        )
        if bildir:
            _reji_admin_yaz(sid, "[Gizli Reji] Spiker durdu: " + diger_canli_kapi.ONAY_CUMLESI)
        _diger_spiker_durumunu_duyur()
        return True
    if karar == "devam":
        diger_canli_kapi.ac()
        if bildir:
            _reji_admin_yaz(sid, "[Gizli Reji] Spiker devam ediyor.")
        _diger_spiker_durumunu_duyur()
        return True
    if diger_canli_kapi.sessiz_mi():
        if bildir:
            _reji_admin_yaz(
                sid,
                "[Gizli Reji] Spiker sessiz. Devam için: devam et, devral veya sahne sende.",
            )
        return True
    return False


def _cerez_kimligi():
    try:
        cerez = request.cookies.get(app.config.get("SESSION_COOKIE_NAME", "session"))
    except Exception:
        cerez = ""
    cerez = str(cerez or "").strip()
    if not cerez:
        return ""
    return "c:" + hashlib.sha256(cerez.encode("utf-8")).hexdigest()[:40]


def _ip_parmak_izi():
    try:
        iletilen = request.headers.get("X-Forwarded-For", "")
        ip = iletilen.split(",")[0].strip() if iletilen else str(request.remote_addr or "")
        ua = str(request.headers.get("User-Agent", "") or "")[:120]
    except Exception:
        return ""
    if not ip and not ua:
        return ""
    return "ip:" + hashlib.sha256((ip + "|" + ua).encode("utf-8")).hexdigest()[:40]


def _izleyici_kimlikleri(veri=None):
    veri = veri or {}
    kimlikler = []
    for alan in ("visitor_id", "session_id", "oturum"):
        gelen = str(veri.get(alan) or "").strip()
        if gelen and gelen.lower() not in ("null", "undefined"):
            kimlikler.append("v:" + gelen[:80])
    cerez = _cerez_kimligi()
    if cerez:
        kimlikler.append(cerez)
    if not kimlikler:
        parmak = _ip_parmak_izi()
        if parmak:
            kimlikler.append(parmak)
    return kimlikler


def _dukkan_izleyici_ozeti(kod):
    with _ozel_kilit:
        kayitlar = list((_dukkan_izleyici.get(kod) or {}).values())
    isimler = []
    for bilgi in kayitlar:
        ad = str((bilgi or {}).get("ad") or "").strip()
        if ad and ad not in isimler:
            isimler.append(ad)
    return len(kayitlar), isimler


def _sahne_izleyicisi_yaz(sid, dukkan, ad, kullanici_id):
    with _ozel_kilit:
        eski = _sid_dukkan.get(sid)
        if eski and eski != dukkan:
            (_dukkan_izleyici.get(eski) or {}).pop(sid, None)
        _sid_dukkan[sid] = dukkan
        _dukkan_izleyici.setdefault(dukkan, {})[sid] = {
            "ad": str(ad or "Misafir")[:40],
            "kullanici_id": kullanici_id,
        }


def _ozel_odayi_kapat(sid):
    kapanan = []
    with _ozel_kilit:
        for oda_id, oda in list(_ozel_oda.items()):
            if sid in oda.get("uyeler", ()):
                kapanan.append((oda_id, set(oda["uyeler"])))
                _ozel_oda.pop(oda_id, None)
        for davet_id, davet in list(_ozel_davet.items()):
            if sid in (davet.get("kimden"), davet.get("kime")):
                _ozel_davet.pop(davet_id, None)
    for oda_id, uyeler in kapanan:
        for diger in uyeler:
            if diger == sid:
                continue
            socketio.emit(
                "ozel_sohbet_kapandi",
                {"oda_id": oda_id, "mesaj": "Karşı taraf sahneden ayrıldı."},
                room=diger,
            )


def _sahne_izleyicisi_sil(sid):
    with _ozel_kilit:
        dukkan = _sid_dukkan.pop(sid, None)
        if dukkan:
            (_dukkan_izleyici.get(dukkan) or {}).pop(sid, None)
    _ozel_odayi_kapat(sid)


def _diger_sid_devret(eski, yeni):
    if not eski or not yeni or eski == yeni:
        return
    with diger_canli_kapi._kilit:
        anahtar = diger_canli_kapi._sid_oturum.pop(eski, None)
        if not anahtar:
            return
        kayit = diger_canli_kapi._oturumlar.get(anahtar)
        if not kayit or kayit.get("sid") not in (None, eski):
            return
        kayit["sid"] = yeni
        kayit["nabiz"] = time.time()
        diger_canli_kapi._sid_oturum[yeni] = anahtar


def _izleyici_sid_listeden_cikar(sid):
    aktif_izleyiciler.discard(sid)
    izleyici_adlari.pop(sid, None)
    _sid_zaman.pop(sid, None)
    for kimlik in _sid_kimlikler.pop(sid, set()):
        if _kimlik_sid.get(kimlik) == sid:
            _kimlik_sid.pop(kimlik, None)


def _sahne_sid_devret(eski, yeni):
    with _ozel_kilit:
        dukkan = _sid_dukkan.get(eski)
        bilgi = None
        if dukkan:
            bilgi = (_dukkan_izleyici.get(dukkan) or {}).pop(eski, None)
            _sid_dukkan.pop(eski, None)
        if dukkan and bilgi is not None and yeni not in _sid_dukkan:
            _sid_dukkan[yeni] = dukkan
            _dukkan_izleyici.setdefault(dukkan, {})[yeni] = bilgi
        elif dukkan and bilgi is not None:
            (_dukkan_izleyici.get(dukkan) or {}).pop(eski, None)
    if not dukkan:
        return
    try:
        leave_room(dukkan, sid=eski)
    except Exception:
        pass
    if bilgi is not None and _sid_dukkan.get(yeni) == dukkan:
        try:
            join_room(dukkan, sid=yeni)
        except Exception:
            pass


def _izleyici_sid_sil(sid, yerine=None):
    if not sid:
        return
    with _izleyici_kilit:
        if yerine and yerine != sid:
            ad = izleyici_adlari.get(sid)
            if ad and yerine not in izleyici_adlari:
                izleyici_adlari[yerine] = ad
        _izleyici_sid_listeden_cikar(sid)
    if yerine and yerine != sid:
        _diger_sid_devret(sid, yerine)
        _sahne_sid_devret(sid, yerine)
        _ozel_odayi_kapat(sid)
        soketten_kullanici_kopar(sid)
        return
    with _ozel_kilit:
        dukkan = _sid_dukkan.get(sid)
    if dukkan:
        try:
            leave_room(dukkan, sid=sid)
        except Exception:
            pass
    _sahne_izleyicisi_sil(sid)
    try:
        diger_canli_kapi.sid_dusur(sid)
    except Exception:
        pass
    soketten_kullanici_kopar(sid)


def _kimligi_bagla(sid, kimlik):
    if not sid or not kimlik:
        return
    with _izleyici_kilit:
        eski = _kimlik_sid.get(kimlik)
    if eski and eski != sid:
        _izleyici_sid_sil(eski, yerine=sid)
    with _izleyici_kilit:
        _sid_kimlikler.setdefault(sid, set()).add(kimlik)
        _kimlik_sid[kimlik] = sid
        aktif_izleyiciler.add(sid)
        _sid_zaman.setdefault(sid, time.time())


def _sid_bagli_mi(sid):
    try:
        return bool(socketio.server.manager.is_connected(sid, "/"))
    except Exception:
        return True


def _hayalet_sidleri_temizle():
    simdi = time.time()
    with _izleyici_kilit:
        aday = [
            sid for sid, an in list(_sid_zaman.items())
            if simdi - float(an or 0) >= 8
        ]
    silinen = False
    for sid in aday:
        if _sid_bagli_mi(sid):
            continue
        _izleyici_sid_sil(sid)
        silinen = True
    with _ozel_kilit:
        yetimler = [
            sid for kayitlar in _dukkan_izleyici.values() for sid in list(kayitlar)
        ]
    for sid in yetimler:
        with _izleyici_kilit:
            an = _sid_zaman.get(sid)
        if an is not None and simdi - float(an) < 8:
            continue
        if _sid_bagli_mi(sid):
            continue
        _izleyici_sid_sil(sid)
        silinen = True
    return silinen


def _izleyici_hayalet_dongusu():
    while True:
        try:
            if _hayalet_sidleri_temizle():
                izleyici_sayisini_yayinla()
        except Exception as hata:
            print(f"[IZLEYICI] hayalet temizlik atlandi: {hata}", flush=True)
        socketio.sleep(5)


def izleyici_sayisini_yayinla():
    for kod in DUKKANLAR:
        if kod == "diger":
            sayi, isimler = diger_canli_kapi.anlik()
        else:
            sayi, isimler = _dukkan_izleyici_ozeti(kod)
        socketio.emit(
            "izleyici_sayisi_guncelle",
            {"dukkan": kod, "sayi": sayi, "isimler": isimler},
            room=kod,
        )


def _eski_bellek_kayitlarini_sil():
    esik = time.time() - 600
    bos = []
    for anahtar, kova in list(_rate_kovalar.items()):
        if isinstance(kova, collections.deque):
            while kova and kova[0] <= esik:
                kova.popleft()
            if not kova:
                bos.append(anahtar)
        elif isinstance(kova, (int, float)) and kova <= esik:
            bos.append(anahtar)
    for anahtar in bos:
        _rate_kovalar.pop(anahtar, None)
    for anahtar, an in list(_son_duzeltme_ani.items()):
        if isinstance(an, (int, float)) and an <= esik:
            _son_duzeltme_ani.pop(anahtar, None)
    try:
        from moduller.sosyal_havuz.canli_durum_ve_pey import bellek_kovalarini_temizle

        bellek_kovalarini_temizle(600)
    except Exception as hata:
        print(f"[BELLEK] yorum kovalari temizlenemedi: {hata}", flush=True)


def _bellek_temizleme_dongusu():
    while True:
        try:
            _eski_bellek_kayitlarini_sil()
        except Exception as hata:
            print(f"[BELLEK] temizlik atlandi: {hata}", flush=True)
        socketio.sleep(60)


def soketleri_bagla():
    """Tüm sahne, özel oda, reji ve mikrofon Socket.IO olaylarını bir kez bağlar."""
    global _SOKETLER_BAGLI
    if _SOKETLER_BAGLI:
        return
    _SOKETLER_BAGLI = True

    onceki_disconnect = None
    try:
        onceki_disconnect = (socketio.server.handlers.get("/") or {}).get("disconnect")
    except Exception:
        onceki_disconnect = None

    @socketio.on("connect")
    def handle_connect():
        try:
            try:
                kid = int(session.get("kullanici_id") or 0)
            except (TypeError, ValueError):
                kid = 0
            if kid > 0:
                join_room(f"kullanici_{kid}")
            for kimlik in _izleyici_kimlikleri():
                _kimligi_bagla(request.sid, kimlik)
            izleyici_sayisini_yayinla()
        finally:
            db.session.remove()

    @socketio.on("disconnect")
    def handle_disconnect(*args):
        try:
            sid = args[0] if args and isinstance(args[0], str) else getattr(request, "sid", "")
            if callable(onceki_disconnect):
                try:
                    if sid:
                        onceki_disconnect(sid)
                    else:
                        onceki_disconnect(*args)
                except TypeError:
                    try:
                        onceki_disconnect(*args)
                    except TypeError:
                        onceki_disconnect()
                except Exception as hata:
                    print(f"[SOKET] kamera kopma atlandi: {hata}", flush=True)
            if sid:
                _izleyici_sid_sil(sid)
            izleyici_sayisini_yayinla()
        finally:
            db.session.remove()

    @socketio.on("join_admin")
    def handle_join_admin():
        if _reji_yetkili_mi():
            join_room("admin_room")

    @socketio.on("yonetici_duzeltmesi")
    def yonetici_duzeltmesi(veri):
        try:
            if not _reji_yetkili_mi():
                return
            veri = veri or {}
            metin = _patron_papaganini_sil(ses_metnini_temizle(veri.get("metin")))
            if len(metin) < 2:
                return
            dukkan = dukkan_dogrula(veri.get("dukkan") or "gumus")
            anahtar = f"{dukkan}:{metin.casefold()}"
            simdi = time.time()
            if simdi - _son_duzeltme_ani.get(anahtar, 0) < 8:
                return
            _son_duzeltme_ani[anahtar] = simdi
            socketio.start_background_task(_patron_emrini_uygula, dukkan, metin)
        finally:
            db.session.remove()

    @socketio.on("reji_ses_komutu")
    def reji_ses_komutu(veri):
        try:
            _reji_ses_komutunu_al(veri)
        finally:
            db.session.remove()

    @socketio.on("patron_ses_komut")
    def patron_ses_komut(veri):
        try:
            _reji_ses_komutunu_al(veri)
        finally:
            db.session.remove()

    @socketio.on("patron_yayin_metni")
    def patron_yayin_metni(veri):
        try:
            if not _reji_yetkili_mi():
                return
            veri = veri or {}
            metin = ses_metnini_temizle(veri.get("metin"))
            if len(metin) < 2:
                return
            for dukkan in _reji_hedef_listesi(veri.get("dukkan") or veri.get("room") or "gumus"):
                _patron_yayinina_cevap(dukkan, metin)
        finally:
            db.session.remove()

    @socketio.on("moderator_ses_parcasi")
    def moderator_ses_parcasi(veri):
        try:
            if not _reji_yetkili_mi():
                return
            veri = veri or {}
            parca = str(veri.get("parca") or "")
            if not parca or len(parca) > 400000:
                return
            try:
                sira = int(veri.get("seq") if veri.get("seq") is not None else (veri.get("sira") or 0))
            except (TypeError, ValueError):
                sira = 0
            try:
                ornek_hizi = int(veri.get("rate") or 16000)
            except (TypeError, ValueError):
                ornek_hizi = 16000
            if ornek_hizi < 8000 or ornek_hizi > 48000:
                ornek_hizi = 16000
            mime = str(veri.get("mime") or "audio/webm;codecs=opus")[:80]
            for dukkan in diger_canli_kapi.hedeflerden_digeri_cikar(
                _reji_hedef_listesi(veri.get("dukkan") or veri.get("room") or "gumus")
            ):
                _iki_odayi(
                    "izleyici_moderator_sesi",
                    {
                        "dukkan": dukkan,
                        "parca": parca,
                        "mime": mime,
                        "rate": ornek_hizi,
                        "seq": sira,
                        "sira": sira,
                    },
                    dukkan,
                )
        finally:
            db.session.remove()

    @socketio.on("admin_voice_broadcast")
    def admin_voice_broadcast(veri):
        try:
            veri = veri or {}
            ses = str(veri.get("audio") or "")
            if not ses or len(ses) > 8000000:
                return
            if not _reji_yetkili_mi():
                return
            hedefler = diger_canli_kapi.hedeflerden_digeri_cikar(
                _reji_hedef_listesi(veri.get("dukkan") or veri.get("room") or "gumus")
            )
            for dukkan in hedefler:
                _iki_odayi(
                    "play_admin_audio_blob",
                    {"audio": ses, "dukkan": dukkan, "mime": veri.get("mime") or ""},
                    dukkan,
                )
        finally:
            db.session.remove()

    @socketio.on("admin_voice_chunk")
    def admin_voice_chunk(veri):
        try:
            if not _reji_yetkili_mi():
                return
            veri = veri or {}
            parca = veri.get("parca") or veri.get("chunk") or veri.get("data") or ""
            if isinstance(parca, bytes):
                parca = base64.b64encode(parca).decode("ascii")
            parca = str(parca or "")
            if not parca or len(parca) > 400000:
                return
            try:
                sira = int(veri.get("seq") or 0)
            except (TypeError, ValueError):
                sira = 0
            hedefler = diger_canli_kapi.hedeflerden_digeri_cikar(
                _reji_hedef_listesi(veri.get("dukkan") or veri.get("room") or "gumus")
            )
            for dukkan in hedefler:
                _iki_odayi(
                    "play_admin_voice",
                    {
                        "parca": parca,
                        "mime": str(veri.get("mime") or "audio/webm;codecs=opus")[:80],
                        "seq": sira,
                        "dukkan": dukkan,
                    },
                    dukkan,
                )
        finally:
            db.session.remove()

    @socketio.on("admin_voice_end")
    def admin_voice_end(veri=None):
        try:
            if not _reji_yetkili_mi():
                return
            veri = veri or {}
            hedefler = diger_canli_kapi.hedeflerden_digeri_cikar(
                _reji_hedef_listesi(veri.get("dukkan") or veri.get("room") or "gumus")
            )
            for dukkan in hedefler:
                _iki_odayi("play_admin_voice", {"bitti": True, "dukkan": dukkan}, dukkan)
        finally:
            db.session.remove()

    @socketio.on("join_dukkan")
    def handle_join_dukkan(data):
        try:
            veri = data or {}
            dukkan = dukkan_dogrula(veri.get("dukkan", "diger"))
            if veri.get("dinle"):
                if _reji_yetkili_mi() and dukkan == "diger":
                    join_room(dukkan)
                return
            ad = str(veri.get("isim") or "").strip()[:40] or "Misafir"
            for kimlik in _izleyici_kimlikleri(veri):
                _kimligi_bagla(request.sid, kimlik)
            izleyici_adlari[request.sid] = ad
            sokete_kullanici_bagla(request.sid, veri.get("kullanici_id"))
            try:
                kayit_no = (
                    int(veri.get("kullanici_id"))
                    if veri.get("kullanici_id") not in (None, "", "null")
                    else None
                )
            except (TypeError, ValueError):
                kayit_no = None
            _sahne_izleyicisi_yaz(request.sid, dukkan, ad, kayit_no)
            join_room(dukkan)
            try:
                oturum_kid = int(session.get("kullanici_id") or 0)
            except (TypeError, ValueError):
                oturum_kid = 0
            if oturum_kid > 0:
                join_room(f"kullanici_{oturum_kid}")
            if dukkan == "diger" and not _reji_yetkili_mi():
                if diger_canli_kapi.dokun(
                    request.sid, veri.get("oturum"), veri.get("nesil"), ad, kayit_no,
                ):
                    _diger_izleyici_duyur()
            izleyici_sayisini_yayinla()
            if dukkan == "diger":
                sayi, isimler = diger_canli_kapi.anlik()
            else:
                sayi, isimler = _dukkan_izleyici_ozeti(dukkan)
            emit(
                "izleyici_sayisi_guncelle",
                {"dukkan": dukkan, "sayi": sayi, "isimler": isimler},
            )
            _katilana_sahneyi_ver(dukkan)
            if dukkan == "diger":
                emit("diger_mikrofon_durum", _diger_mikrofon_paketi(), to=request.sid)
                emit("diger_spiker_durum", _diger_spiker_paketi(), to=request.sid)
        finally:
            db.session.remove()

    @socketio.on("leave_dukkan")
    def handle_leave_dukkan(data):
        ham = str((data or {}).get("dukkan") or "").strip().lower()
        dukkan = dukkan_dogrula(ham or "gumus")
        leave_room(dukkan)
        if ham == "diger" and diger_canli_kapi.sid_dusur(request.sid):
            _diger_izleyici_duyur()
        with _ozel_kilit:
            if _sid_dukkan.get(request.sid) == dukkan:
                _sid_dukkan.pop(request.sid, None)
                (_dukkan_izleyici.get(dukkan) or {}).pop(request.sid, None)
        _ozel_odayi_kapat(request.sid)
        izleyici_sayisini_yayinla()

    @socketio.on("diger_izleyici_nabiz")
    def diger_izleyici_nabiz(veri):
        try:
            if _reji_yetkili_mi():
                return
            veri = veri or {}
            if str(veri.get("dukkan") or "").strip().lower() != "diger":
                return
            ad = str(veri.get("isim") or "").strip()[:40] or "Misafir"
            try:
                kayit_no = (
                    int(veri.get("kullanici_id"))
                    if veri.get("kullanici_id") not in (None, "", "null")
                    else None
                )
            except (TypeError, ValueError):
                kayit_no = None
            if diger_canli_kapi.dokun(
                request.sid, veri.get("oturum"), veri.get("nesil"), ad, kayit_no
            ):
                _diger_izleyici_duyur()
        finally:
            db.session.remove()

    @socketio.on("diger_izleyici_ayril")
    def diger_izleyici_ayril_olayi(veri):
        try:
            if session.get("is_admin"):
                return
            veri = veri or {}
            if str(veri.get("dukkan") or "").strip().lower() != "diger":
                return
            if diger_canli_kapi.ayril(veri.get("oturum"), veri.get("nesil")):
                _diger_izleyici_duyur()
        finally:
            db.session.remove()

    @socketio.on("diger_spiker_anahtar")
    def diger_spiker_anahtar(veri):
        try:
            if not _reji_yetkili_mi():
                return
            veri = veri or {}
            if str(veri.get("dukkan") or "").strip().lower() != "diger":
                return
            if bool(veri.get("kapali")):
                _diger_spiker_sessizlestir()
            else:
                diger_canli_kapi.ac()
            _diger_spiker_durumunu_duyur()
        finally:
            db.session.remove()

    @socketio.on("diger_mikrofon_durum")
    def diger_mikrofon_durum(veri):
        try:
            if not _reji_yetkili_mi():
                return
            veri = veri or {}
            if str(veri.get("dukkan") or "").strip().lower() != "diger":
                return
            diger_canli_kapi.mic_kapat(bool(veri.get("mic_kapali")))
            _diger_mikrofon_duyur()
        finally:
            db.session.remove()

    @socketio.on("diger_reji_mikrofon_mute")
    def diger_reji_mikrofon_mute(veri):
        try:
            if not _reji_yetkili_mi():
                return
            veri = veri or {}
            if str(veri.get("dukkan") or "").strip().lower() != "diger":
                return
            diger_canli_kapi.mikrofon_kis(bool(veri.get("mute")))
            _diger_mikrofon_duyur()
        finally:
            db.session.remove()

    @socketio.on("ozel_sohbet_liste")
    def ozel_sohbet_liste(veri=None):
        dukkan = _sid_dukkan.get(request.sid) or dukkan_dogrula((veri or {}).get("dukkan"))
        with _ozel_kilit:
            kayitlar = [
                {"sid": sid, "ad": (bilgi.get("ad") or "İzleyici")}
                for sid, bilgi in (_dukkan_izleyici.get(dukkan) or {}).items()
                if sid != request.sid
            ]
        emit("ozel_sohbet_liste", {"dukkan": dukkan, "izleyiciler": kayitlar})

    @socketio.on("ozel_sohbet_davet")
    def ozel_sohbet_davet(veri):
        hedef = str((veri or {}).get("hedef_sid") or "")
        ben = request.sid
        with _ozel_kilit:
            dukkan = _sid_dukkan.get(ben)
            if not dukkan or _sid_dukkan.get(hedef) != dukkan or hedef == ben:
                emit("ozel_sohbet_hata", {"mesaj": "Bu izleyici artık bu sahnede değil."})
                return
            davet_id = uuid.uuid4().hex[:12]
            _ozel_davet[davet_id] = {"kimden": ben, "kime": hedef, "dukkan": dukkan}
            ad = (_dukkan_izleyici.get(dukkan) or {}).get(ben, {}).get("ad") or "İzleyici"
        socketio.emit("ozel_sohbet_davet", {"davet_id": davet_id, "ad": ad}, room=hedef)
        emit("ozel_sohbet_bilgi", {"mesaj": "Sohbet daveti gönderildi."})

    @socketio.on("ozel_sohbet_yanit")
    def ozel_sohbet_yanit(veri):
        davet_id = str((veri or {}).get("davet_id") or "")
        with _ozel_kilit:
            davet = _ozel_davet.get(davet_id)
            if not davet or davet.get("kime") != request.sid:
                return
            _ozel_davet.pop(davet_id, None)
            if not (veri or {}).get("kabul"):
                socketio.emit(
                    "ozel_sohbet_bilgi",
                    {"mesaj": "Sohbet daveti reddedildi."},
                    room=davet["kimden"],
                )
                return
            if _sid_dukkan.get(davet["kimden"]) != davet["dukkan"] or _sid_dukkan.get(davet["kime"]) != davet["dukkan"]:
                emit("ozel_sohbet_hata", {"mesaj": "Davet artık geçerli değil."})
                return
            oda_id = uuid.uuid4().hex[:12]
            _ozel_oda[oda_id] = {
                "uyeler": {davet["kimden"], davet["kime"]},
                "dukkan": davet["dukkan"],
            }
            dukkan = davet["dukkan"]
            ad_kimden = (_dukkan_izleyici.get(dukkan) or {}).get(davet["kimden"], {}).get("ad") or "İzleyici"
            ad_kime = (_dukkan_izleyici.get(dukkan) or {}).get(davet["kime"], {}).get("ad") or "İzleyici"
            kimden = davet["kimden"]
            kime = davet["kime"]
        socketio.emit("ozel_sohbet_acildi", {"oda_id": oda_id, "karsi_ad": ad_kime}, room=kimden)
        socketio.emit("ozel_sohbet_acildi", {"oda_id": oda_id, "karsi_ad": ad_kimden}, room=kime)

    @socketio.on("ozel_sohbet_mesaj")
    def ozel_sohbet_mesaj(veri):
        oda_id = str((veri or {}).get("oda_id") or "")
        metin = str((veri or {}).get("metin") or "").strip()[:500]
        if not metin:
            return
        if metin_uygunsuz_mu(metin):
            emit("ozel_sohbet_hata", {"mesaj": "Mesaj iletilemedi."})
            return
        with _ozel_kilit:
            oda = _ozel_oda.get(oda_id)
            if not oda or request.sid not in oda.get("uyeler", ()):
                return
            dukkan = oda.get("dukkan") or _sid_dukkan.get(request.sid)
            ad = (_dukkan_izleyici.get(dukkan) or {}).get(request.sid, {}).get("ad") or "İzleyici"
            uyeler = set(oda["uyeler"])
        for sid in uyeler:
            socketio.emit(
                "ozel_sohbet_mesaj",
                {"oda_id": oda_id, "ad": ad, "metin": metin, "benim": sid == request.sid},
                room=sid,
            )

    @socketio.on("anons_bitti")
    def anons_bitti(veri):
        try:
            if not _reji_yetkili_mi():
                return
            veri = veri or {}
            if str(veri.get("tur") or "") not in ("satis", "zafer"):
                return
            dukkan = dukkan_dogrula(veri.get("dukkan") or "gumus")
            _satis_tebrik_bitti(dukkan)
        finally:
            db.session.remove()

    @socketio.on("ahmet_ses_iste")
    def ahmet_ses_iste(veri):
        try:
            veri = veri or {}
            dukkan = dukkan_dogrula(veri.get("dukkan") or "gumus")
            oda = odalar.get(dukkan) or {}
            durum = (oda.get("durum") or {}).get("durum")
            if not oda.get("aktif_urun_id") or durum in ("bosta", "Satıldı", "Pas"):
                return
            if _reji_yetkili_mi():
                metin = str(veri.get("metin") or "").strip()
            else:
                urun = db.session.get(Urun, oda.get("aktif_urun_id"))
                metin = str(getattr(urun, "tanitim_yazisi", "") or "").strip()
            if metin:
                ahmet_ses_akisi(dukkan, metin, tur="tanitim", kesinti=False)
        finally:
            db.session.remove()

    @socketio.on("admin_sesli_komut")
    def handle_admin_sesli_komut(data):
        if not _reji_yetkili_mi():
            return
        dukkan = (data or {}).get("dukkan", "gumus")
        metin = ((data or {}).get("metin") or "").strip()
        if metin:
            ahmet_usta_anons_yap(dukkan, metin)


__all__ = [
    "_bellek_temizleme_dongusu",
    "_diger_izleyici_duyur",
    "_eski_bellek_kayitlarini_sil",
    "_izleyici_hayalet_dongusu",
    "dukkan_izleyici_sayisi",
    "izleyici_sayisini_yayinla",
    "soketleri_bagla",
]

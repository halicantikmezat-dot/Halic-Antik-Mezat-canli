"""Canlı spiker sesi, OpenAI/Edge/ElevenLabs TTS ve yorum/şecere üretimi (Render'da FFmpeg yok)."""

import os
import re
import threading
import time
import uuid

from flask import Response, jsonify, request, session

import diger_canli_kapi as diger_kapi
from moduller.cekirdek import (
    Config,
    KOK,
    _entegrasyon_tokeni_gecerli,
    _oturumu_birak,
    _rate_limit_kontrol,
    admin_required,
    anasayfa_onbellek_sil,
    app,
    db,
    dukkan_dogrula,
    get_client_ip,
    odalar,
    socketio,
)
from moduller.web_panel.modeller import Urun

SESLER_DIR = os.path.join(KOK, "static", "sesler")
os.makedirs(SESLER_DIR, exist_ok=True)

_openai_istemci = None
_ses_nesil = 0
SES_ORNEKLEME = 24000
SES_BLOK = 4800
TURKCE_DIREKTIF = "Her koşulda sadece Türkçe telaffuz et, asla yabancı dile geçme"
SES_DIL_KURALI = (
    'language="tr". '
    + TURKCE_DIREKTIF
    + ". Yalnızca akıcı İstanbul Türkçesi ile yaz ve seslendir. "
    "Cihaz dili İngilizce veya başka bir dil olsa bile asla yabancı dile geçme. "
    "Hanımefendi sunucu gibi kibar, samimi ve net konuş. Şive taklidi yapma."
)


def _iki_odayi(olay, veri, dukkan):
    if olay not in ("sayac_guncelle", "ses_oynat", "ses_kes"):
        anasayfa_onbellek_sil()
    paket = dict(veri or {})
    paket.setdefault("dukkan", dukkan)
    socketio.emit(olay, paket, room=dukkan)
    socketio.emit(olay, paket, room="admin_room")


def ses_metnini_temizle(metin):
    s = str(metin or "")
    s = re.sub(r"```[\s\S]*?```", " ", s)
    s = re.sub(r"\{[\s\S]*?\}", " ", s)
    s = re.sub(r"\([^)]*\)", " ", s)
    s = re.sub(r"\[[^\]]*\]", " ", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"https?://\S+", " ", s)
    s = re.sub(r"(?im)^\s*(system|assistant|user|json)\s*:\s*", " ", s)
    s = re.sub(r"[*_#`~|]+", " ", s)
    s = re.sub(r"[$€£¥]|NaN", " ", s, flags=re.IGNORECASE)
    s = re.sub(r"\b(USD|EUR|GBP|VIP|OK|AI|TTS|NFT)\b", " ", s, flags=re.IGNORECASE)
    s = re.sub(r"[^0-9A-Za-zÇĞİÖŞÜçğıöşü\s.,!?:;'%\-]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:4096]


def _pey_tts_sablonu(metin):
    return ses_metnini_temizle(metin)


def ses_icin_fonetik(metin):
    s = str(metin or "")
    for eski, yeni in (
        ("Hanımefendiye", "Hanımefendi'ye"),
        ("Beyefendiye", "Beyefendi'ye"),
        ("Hanımdan", "Hanım'dan"),
        ("Beyden", "Bey'den"),
        ("gardaşımdan", "Bey'den"),
        ("gardaşıma", "Beyefendi'ye"),
        ("babayiğit", "efendim"),
    ):
        s = s.replace(eski, yeni)
    return s


def _openai_ses_istemcisi():
    global _openai_istemci
    anahtar = getattr(Config, "OPENAI_API_KEY", "") or os.environ.get("OPENAI_API_KEY", "")
    if not anahtar:
        return None
    if _openai_istemci is None:
        import certifi

        os.environ.setdefault("SSL_CERT_FILE", certifi.where())
        from openai import OpenAI

        _openai_istemci = OpenAI(api_key=anahtar, max_retries=0, timeout=8.0)
    return _openai_istemci


def _mp3_kaydet(veri, nesil):
    os.makedirs(SESLER_DIR, exist_ok=True)
    ad = f"ahmet_{nesil}_{uuid.uuid4().hex[:8]}.mp3"
    with open(os.path.join(SESLER_DIR, ad), "wb") as dosya:
        dosya.write(veri)
    eskiler = sorted(
        (os.path.join(SESLER_DIR, f) for f in os.listdir(SESLER_DIR) if f.endswith(".mp3")),
        key=os.path.getmtime,
    )
    for eski in eskiler[:-200]:
        try:
            os.remove(eski)
        except OSError:
            pass
    return f"/static/sesler/{ad}"


_son_ses_paketi = {"imza": "", "an": 0.0}
_ses_kuyruk = {}
_ses_kuyruk_kilit = threading.Lock()


def _elevenlabs_mp3(text: str):
    import http.client
    import json

    metin = str(text or "").strip()
    anahtar = (getattr(Config, "ELEVENLABS_API_KEY", "") or "").strip()
    if not metin or not anahtar:
        return None
    voice_id = (getattr(Config, "ELEVENLABS_VOICE_ID", "") or "EXAVITQu4vr4xnSDxMaL").strip()
    model_id = (getattr(Config, "ELEVENLABS_MODEL_ID", "") or "eleven_flash_v2_5").strip()
    dil = (os.getenv("ELEVENLABS_LANGUAGE_CODE", "") or "tr").strip() or "tr"
    if any(parca in model_id.lower() for parca in ("flash", "turbo", "multilingual")):
        dil = "tr"
    yol = f"/v1/text-to-speech/{voice_id}?output_format=mp3_44100_128"
    govde = json.dumps(
        {
            "text": metin,
            "model_id": model_id,
            "language_code": dil,
            "voice_settings": {"stability": 0.30, "similarity_boost": 0.80, "style": 0.70, "use_speaker_boost": True},
        },
        ensure_ascii=False,
    ).encode("utf-8")

    def _bir_istek():
        baglanti = None
        try:
            baglanti = http.client.HTTPSConnection("api.elevenlabs.io", timeout=15)
            baglanti.request("POST", yol, body=govde, headers={"xi-api-key": anahtar, "Content-Type": "application/json", "Accept": "audio/mpeg"})
            yanit = baglanti.getresponse()
            veri = yanit.read() or b""
            if yanit.status != 200 or not veri:
                return None
            return veri
        finally:
            if baglanti is not None:
                try:
                    baglanti.close()
                except Exception:
                    pass

    for deneme in range(2):
        try:
            return _bir_istek()
        except Exception as hata:
            print(f"[SES HATA] ElevenLabs: {hata}", flush=True)
            if deneme == 0:
                continue
            return None
    return None


def _openai_mp3(istemci, model, ses, soylenen):
    hizli = istemci.with_options(timeout=5.0)
    talimat = 'language="tr". ' + TURKCE_DIREKTIF
    ortak = {"model": model, "voice": ses, "input": soylenen, "response_format": "mp3", "extra_body": {"language": "tr", "instructions": talimat}}
    try:
        import inspect

        if "instructions" in inspect.signature(hizli.audio.speech.create).parameters:
            ortak["instructions"] = talimat
    except Exception:
        ortak["instructions"] = talimat
    son_hata = None
    for _deneme in range(2):
        try:
            yanit = hizli.audio.speech.create(**ortak)
            veri = yanit.read() if hasattr(yanit, "read") else bytes(getattr(yanit, "content", b"") or b"")
            if veri:
                return veri
        except Exception as hata:
            son_hata = hata
    if son_hata:
        raise son_hata
    return b""


def _havuzda_calistir(islem, zaman_asimi):
    import gevent

    try:
        return gevent.get_hub().threadpool.spawn(islem).get(timeout=zaman_asimi)
    except gevent.Timeout as hata:
        raise TimeoutError("ses havuzu zaman asimi") from hata


def _edge_tts_mp3(soylenen, ses_adi="tr-TR-EmelNeural"):
    metin = str(soylenen or "").strip()
    if not metin:
        return b""

    def _uret():
        import subprocess
        import sys
        import tempfile
        from gevent.monkey import get_original

        metin_yol, ses_yol = "", ""
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", suffix=".txt", delete=False) as metin_dosya:
                metin_dosya.write(metin)
                metin_yol = metin_dosya.name
            ses_fd, ses_yol = tempfile.mkstemp(suffix=".mp3")
            os.close(ses_fd)
            Popen = get_original("subprocess", "Popen")
            surec = Popen(
                [sys.executable, "-m", "edge_tts", "--voice", ses_adi, "--file", metin_yol, "--write-media", ses_yol],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            try:
                _cikti, hata = surec.communicate(timeout=20)
            except subprocess.TimeoutExpired:
                surec.kill()
                try:
                    surec.communicate(timeout=5)
                except Exception:
                    pass
                return b""
            if surec.returncode != 0:
                return b""
            with open(ses_yol, "rb") as ses_dosya:
                return ses_dosya.read()
        except Exception:
            return b""
        finally:
            for yol in (metin_yol, ses_yol):
                if yol:
                    try:
                        os.remove(yol)
                    except OSError:
                        pass

    import gevent

    try:
        return gevent.get_hub().threadpool.spawn(_uret).get(timeout=25) or b""
    except Exception:
        return b""


def _ses_modeli():
    model = getattr(Config, "OPENAI_TTS_MODEL", "") or "tts-1-hd"
    if model not in ("tts-1", "tts-1-hd", "gpt-4o-mini-tts"):
        model = "tts-1-hd"
    return model, "nova"


def _edge_tts_yedek(soylenen):
    for ses_adi in ("tr-TR-EmelNeural", "tr-TR-AhmetNeural"):
        veri = _edge_tts_mp3(soylenen, ses_adi)
        if veri:
            return veri
    return b""


def _tts_uret(metin):
    soylenen = str(metin or "").strip()
    if not soylenen:
        return None, ""
    istemci = _openai_ses_istemcisi()
    if istemci is not None:
        model, ses = _ses_modeli()
        try:
            veri = _havuzda_calistir(lambda: _openai_mp3(istemci, model, ses, soylenen), 15)
        except Exception as hata:
            print(f"[SES HATA] OpenAI akış: {hata}", flush=True)
            veri = None
        if veri:
            return veri, "openai"
    if (getattr(Config, "ELEVENLABS_API_KEY", "") or "").strip():
        try:
            veri = _havuzda_calistir(lambda: _elevenlabs_mp3(soylenen), 18)
        except Exception as hata:
            print(f"[SES HATA] ElevenLabs akış: {hata}", flush=True)
            veri = None
        if veri:
            return veri, "elevenlabs"
    try:
        veri = _havuzda_calistir(lambda: _edge_tts_yedek(soylenen), 50)
    except Exception:
        veri = b""
    if veri:
        return veri, "edge"
    return None, ""


def _tts_yetkili_mi():
    if session.get("is_admin") is True and session.get("admin_2fa_ok") is True:
        return True
    if _entegrasyon_tokeni_gecerli():
        return True
    try:
        oturum_kid = int(session.get("kullanici_id") or session.get("musteri_id") or 0)
    except (TypeError, ValueError):
        oturum_kid = 0
    return oturum_kid > 0


@app.route("/api/tts", methods=["POST"])
def api_tts():
    if not _tts_yetkili_mi():
        return jsonify({"success": False, "mesaj": "Yetkisiz erişim. Ses üretimi için oturum gereklidir."}), 401
    if not _rate_limit_kontrol("tts:" + get_client_ip(), 10, 60):
        return jsonify({"success": False, "mesaj": "Çok fazla ses isteği. Lütfen kısa süre sonra tekrar deneyin."}), 429
    govde = request.get_json(silent=True) or {}
    ham = govde.get("text") or govde.get("metin") or request.form.get("text") or request.form.get("metin") or ""
    temiz = ses_metnini_temizle(ham)
    if not temiz:
        return jsonify({"success": False, "mesaj": "Metin boş."}), 400
    mp3, motor = _tts_uret(temiz)
    if not mp3 or motor not in ("openai", "elevenlabs", "edge"):
        return jsonify({"success": False, "mesaj": "Ses üretilemedi."}), 503
    yanit = Response(mp3, mimetype="audio/mpeg")
    yanit.headers["X-TTS-Engine"] = motor
    yanit.headers["Access-Control-Expose-Headers"] = "X-TTS-Engine"
    yanit.headers["Cache-Control"] = "no-store"
    return yanit


@app.route("/ahmet-tanitim-geri", methods=["POST"])
def ahmet_tanitim_geri():
    return jsonify({"success": True, "url": ""})


@app.route("/ahmet-metin-oku", methods=["POST"])
@admin_required
def ahmet_metin_oku():
    veri = request.json or {}
    dukkan = dukkan_dogrula(veri.get("dukkan", "gumus"))
    metin = (veri.get("metin") or "").strip()[:1500]
    if not metin:
        return jsonify({"success": False, "mesaj": "Okunacak metin yok."})
    ahmet_usta_anons_yap(dukkan, metin, tur="tanitim")
    return jsonify({"success": True})


def _sahne_sesini_kes(dukkan):
    global _ses_nesil
    with _ses_kuyruk_kilit:
        _ses_nesil += 1
        nesil = _ses_nesil
        _ses_kuyruk[dukkan] = {"nesil": nesil, "isleyici": nesil, "calisiyor": False, "ogeler": []}
    socketio.emit("ses_kes", {"dukkan": dukkan, "nesil": nesil, "tur": "sahne", "zorunlu": True}, room=dukkan)


def ahmet_ses_akisi(dukkan, metin, tur="anons", kesinti=False, gizli=False, susturma_as=False):
    global _ses_nesil
    temiz = ses_metnini_temizle(ses_icin_fonetik(metin))
    if not temiz:
        return
    if not susturma_as and diger_kapi.ses_kesilsin_mi(dukkan, tur):
        return
    imza = f"{dukkan}:{temiz}"
    simdi = time.time()
    if _son_ses_paketi["imza"] == imza and simdi - _son_ses_paketi["an"] < 2:
        return
    _son_ses_paketi["imza"] = imza
    _son_ses_paketi["an"] = simdi
    zorunlu = bool(kesinti) or tur in ("satis", "sahne", "yeni_urun")
    with _ses_kuyruk_kilit:
        _ses_nesil += 1
        nesil = _ses_nesil
        kayit = _ses_kuyruk.get(dukkan) or {"nesil": 0, "isleyici": 0, "calisiyor": False, "ogeler": []}
        kayit.setdefault("ogeler", [])
        if zorunlu:
            kayit["ogeler"] = []
            kayit["nesil"] = nesil
            kayit["isleyici"] = nesil
            kayit["calisiyor"] = False
        elif tur in ("anons", "pey"):
            kayit["ogeler"] = [o for o in kayit["ogeler"] if o.get("tur") not in ("anons", "pey")]
        kayit["ogeler"].append({"metin": temiz, "tur": tur, "nesil": nesil, "zorunlu": zorunlu, "gizli": bool(gizli), "susturma_as": bool(susturma_as)})
        baslat = not kayit.get("calisiyor")
        if baslat:
            kayit["calisiyor"] = True
            kayit["isleyici"] = nesil
        _ses_kuyruk[dukkan] = kayit
        benim = kayit.get("isleyici")
    if zorunlu:
        socketio.emit("ses_kes", {"dukkan": dukkan, "nesil": nesil, "tur": tur, "zorunlu": True}, room=dukkan)
    if baslat:
        socketio.start_background_task(_ses_kuyrugunu_bosalt, dukkan, benim)


def _ses_kuyrugunu_bosalt(dukkan, benim):
    while True:
        with _ses_kuyruk_kilit:
            kayit = _ses_kuyruk.get(dukkan)
            if not kayit or kayit.get("isleyici") != benim:
                return
            if not kayit.get("ogeler"):
                kayit["calisiyor"] = False
                return
            oge = kayit["ogeler"].pop(0)
        _oturumu_birak()
        veri, kaynak = _tts_uret(oge["metin"])
        with _ses_kuyruk_kilit:
            kayit = _ses_kuyruk.get(dukkan)
            if not kayit or kayit.get("isleyici") != benim:
                return
            if not veri:
                continue
            if not oge.get("susturma_as") and diger_kapi.ses_kesilsin_mi(dukkan, oge.get("tur")):
                continue
        adres = _mp3_kaydet(veri, oge["nesil"])
        _iki_odayi(
            "ses_oynat",
            {
                "dukkan": dukkan, "nesil": oge["nesil"], "tur": oge["tur"],
                "zorunlu": bool(oge.get("zorunlu")), "susturma_as": bool(oge.get("susturma_as")),
                "audio_url": adres, "metin": "" if oge.get("gizli") else oge["metin"],
                "gizli": bool(oge.get("gizli")), "motor": kaynak,
            },
            dukkan,
        )


def _satis_disi_sadelestir(metin, tur):
    if tur in ("satis", "zafer"):
        return str(metin or "").strip()
    s = re.sub(r"hayırlı olsun", "", str(metin or ""), flags=re.IGNORECASE)
    s = re.sub(r"bereketini görün", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\s{2,}", " ", s)
    return re.sub(r"\s+([,.!])", r"\1", s).strip(" ,")


def _patron_papaganini_sil(metin):
    s = str(metin or "")
    for kalip in (
        r"pardon efendim,?\s*",
        r"sayın yöneticimin\s*/\s*patronun belirttiği üzere\s*",
        r"sayın yöneticimin belirttiği üzere\s*",
        r"patronun belirttiği üzere\s*",
        r"patronun dediği üzere\s*",
        r"yöneticimin belirttiği gibi\s*",
    ):
        s = re.sub(kalip, "", s, flags=re.IGNORECASE)
    return re.sub(r"\s{2,}", " ", s).strip(" ,")


def ahmet_usta_anons_yap(dukkan, metin, yedek_dene=True, tur="anons", kesinti=False, ekrana_yaz=True):
    temiz = _patron_papaganini_sil(_satis_disi_sadelestir(metin, tur))
    if not temiz:
        return
    if ekrana_yaz:
        socketio.emit("yeni_canli_yorum", {"kullanici": "Canlı Sunucu", "yorum": temiz, "mesaj": temiz, "dukkan": dukkan, "platform": "Mezat Sunucusu", "tip": "sunucu_anons", "tur": tur, "bant": False}, room=dukkan)
    ahmet_ses_akisi(dukkan, temiz, tur=tur, kesinti=kesinti)


AHMET_NIDALARI = (
    "Aman efendim nefesler tutuldu, şu eserin güzelliğine bakın!",
    "Canlar, peyler açıldı, buyurun efendim!",
    "Hoş geldiniz, bu güzellik kaçmaz, buyurun efendim!",
)
_ahmet_nida_sirasi = 0


def ahmet_nida_sec():
    global _ahmet_nida_sirasi
    metin = AHMET_NIDALARI[_ahmet_nida_sirasi % len(AHMET_NIDALARI)]
    _ahmet_nida_sirasi += 1
    return metin


_yorum_yedek_sira = 0
YORUM_YEDEKLERI = (
    "{ad}, kulağım sizde. {eser} şu an {pey} lirada duruyor, bir nefes daha yaklaşın da salon uyanıversin.",
    "Canım {ad}, notunuz düştü. {eser} {pey} lirada nazlanıyor, siz bir kıvılcım çaksanıza.",
    "{ad}, sorunuz tam yerinde. {eser} için {pey} lira konuşuluyor ama ben hâlâ üstüne varacak bir cesur arıyorum.",
    "Bakın {ad}, {eser} sizi duydu. {pey} lira kapı eşiği, içeri buyurun, kimse kırılmadan yarışı kızıştıralım.",
    "{ad}, tezgahtarınız buradayım. {eser} {pey} lirada bekliyor, sadece izlemek de olur ama kapan o zaman kaçırır.",
)


def _sahne_eser_ozeti(dukkan):
    oda = odalar.get(dukkan) or {}
    eser = "bu parça"
    try:
        pey = int(round(float((oda.get("durum") or {}).get("pey") or 0)))
    except (TypeError, ValueError):
        pey = 0
    try:
        with app.app_context():
            urun_id = oda.get("aktif_urun_id")
            urun = db.session.get(Urun, urun_id) if urun_id else None
            if urun is not None and (urun.urun_adi or "").strip():
                eser = urun.urun_adi.strip()
            if pey <= 0 and urun is not None:
                pey = int(round(float(urun.guncel_fiyat or urun.acilis_fiyati or 0)))
    except Exception:
        pass
    return eser, pey


def ahmet_yorum_yedegi(dukkan, kullanici):
    global _yorum_yedek_sira
    ad = ahmet_kisa_ad(kullanici) if kullanici else "Efendim"
    eser, pey = _sahne_eser_ozeti(dukkan)
    metin = YORUM_YEDEKLERI[_yorum_yedek_sira % len(YORUM_YEDEKLERI)].format(ad=ad, eser=eser, pey=pey)
    _yorum_yedek_sira += 1
    return metin


def _son_unlu(metin):
    for harf in reversed(str(metin or "").lower()):
        if harf in "aıiuüoöeâîû":
            return harf
    return "a"


def _den_eki(ad):
    son = ad[-1].lower() if ad else "a"
    kalin = _son_unlu(ad) in "aıouâû"
    sert = son in "çfhkpşst"
    return ("tan" if sert else "dan") if kalin else ("ten" if sert else "den")


def ahmet_kisa_ad(kisi):
    ad = re.sub(r"\[[^\]]*\]", "", str(kisi or "")).strip()
    ad = re.sub(r"\s+(bey|hanım|hanim)$", "", ad, flags=re.IGNORECASE).strip()
    parca = ad.split()
    return parca[0] if parca else "Misafir"


def _hanim_mi(kisi):
    return bool(re.search(r"hanım|hanim", re.sub(r"\[[^\]]*\]", "", str(kisi or "")), re.IGNORECASE))


_pey_replik_sirasi = {"ciliz": 0, "dusuk": 0, "orta": 0, "dolgun": 0}


def _pey_adini_temizle(kisi):
    ad = re.sub(r"\[[^\]]*\]", "", str(kisi or "")).strip()
    ad = re.sub(r"[^0-9A-Za-zÇĞİÖŞÜçğıöşü\s]", "", ad).strip()
    return ad or "Misafir"


def _pey_guc_bandi(tutar, acilis, hemen_al):
    try:
        tutar, acilis, hemen_al = float(tutar or 0), float(acilis or 0), float(hemen_al or 0)
    except (TypeError, ValueError):
        return "orta"
    deger = hemen_al if hemen_al > acilis else (acilis * 1.8 if acilis else tutar)
    if acilis <= 0:
        return "orta"
    oran_acilis = tutar / acilis if acilis else 1
    oran_deger = tutar / deger if deger else oran_acilis
    if oran_acilis < 1.08 or (deger and tutar < deger * 0.35):
        return "ciliz"
    if oran_deger < 0.55 or oran_acilis < 1.25:
        return "dusuk"
    if oran_deger < 0.85:
        return "orta"
    return "dolgun"


def _pey_ikinci_cumle(band, hitap, eser):
    kaliplar = {
        "ciliz": (f"Ah {hitap}, bu nadide parçaya bu teklif kahve parası bile değil, yapmayın gözünüzü seveyim!", f"{hitap}, bu kadarcıkla {eser} kimseye kalmaz, bir gayret daha edin!"),
        "dusuk": ("Dostlar bu eserin kıymetini henüz idrak edemedik galiba; işçiliğine, yaşına bir bakın, bu fiyata bu kalite mezatta bir daha denk gelmez!", f"{eser} bu kadar ucuza konuşulmaz, el emeğine bir daha bakın, artırın efendim!"),
        "orta": ("Eh buna da şükür, bereketiyle geldi ama yetmez, artıran yok mu?", f"Güzel, {hitap} kapıyı araladı, fakat eser hâlâ bekliyor, üstüne var mı?"),
        "dolgun": (f"Ağzınıza sağlık {hitap}, işte şimdi mezat oldu, salon ayağa kalksın!", f"Bravo {hitap}, dolgun pey geldi, haydi bu ateşi söndürmeyin!"),
    }
    secenek = kaliplar.get(band) or kaliplar["orta"]
    sira = _pey_replik_sirasi.get(band, 0)
    _pey_replik_sirasi[band] = sira + 1
    return secenek[sira % len(secenek)]


def _llm_pey_cumlesi(band, hitap, eser, aciklama, tutar):
    try:
        metin = _openai_metin_iste(
            "Sen canlı antika mezatçısısın. Tek cümle yaz. Türkçe konuş. Güncel fiyat deme, rakamı tekrarlama. En fazla 20 kelime.",
            f"Duygu: {band}. Hitap: {hitap}. Eser: {eser}. Kısa not: {(aciklama or '')[:180]}. Teklif: {int(tutar)} TL.",
        )
    except Exception:
        return ""
    temiz = re.sub(r"\s+", " ", str(metin or "")).strip()
    if not temiz or re.search(r"güncel fiyat", temiz, re.IGNORECASE):
        return ""
    cumle = re.split(r"(?<=[.!])\s+", temiz)[0].strip()
    return (cumle + "!") if (cumle and cumle[-1] not in ".!") else cumle


def ahmet_pey_cumlesi(platform, kisi, tutar, urun_adi="", acilis=0, hemen_al=0, aciklama=""):
    ad = _pey_adini_temizle(kisi)
    fiyat = int(round(float(tutar or 0)))
    ek = _den_eki(ad.split()[-1])
    band = _pey_guc_bandi(fiyat, acilis, hemen_al)
    hitap = ahmet_hitap(ad)
    eser = (urun_adi or "eser").strip()
    ikinci = _llm_pey_cumlesi(band, hitap, eser, aciklama, fiyat) or _pey_ikinci_cumle(band, hitap, eser)
    return f"{ad}'{ek} {fiyat} TL geldi! {ikinci}"


_zafer_sira = 0
ZAFER_KALIPLARI = (
    "Vay vay vay! Harika bir hamle! Sayın {ad} tam on ikiden vurdu! Gizli pazarlık eşiğimizi yakaladınız, bu şaheser artık sizindir! Helal olsun, güle güle kullanın!",
    "İşte usta gözü, işte koleksiyoner cesareti! Sayın {ad} eşiği tam kalbinden yakaladı ve eseri kaptı! Salondan koca bir alkış, hayırlı uğurlu olsun!",
    "Alkışlar size Sayın {ad}! Tam on ikiden vurdunuz! Gizli pazarlık eşiği aşıldı, bu eser artık sizin. Güle güle kullanın!",
)


def ahmet_zafer_anonsu(kisi):
    global _zafer_sira
    metin = ZAFER_KALIPLARI[_zafer_sira % len(ZAFER_KALIPLARI)].format(ad=_pey_adini_temizle(kisi))
    _zafer_sira += 1
    return metin


def ahmet_zaferi_seslendir(dukkan, kisi):
    ahmet_usta_anons_yap(dukkan, ahmet_zafer_anonsu(kisi), tur="zafer", kesinti=True)


def ahmet_pey_reaksiyonunu_seslendir(dukkan, kisi, tutar, urun_adi="", acilis=0, hemen_al=0, aciklama="", kesinti=False):
    def _uret():
        ahmet_usta_anons_yap(dukkan, ahmet_pey_cumlesi("", kisi, tutar, urun_adi, acilis, hemen_al, aciklama), tur="anons", kesinti=kesinti)

    socketio.start_background_task(_uret)


def ahmet_satis_cumlesi(lot, urun_adi, kisi):
    ad = ahmet_kisa_ad(kisi)
    eser = (urun_adi or "Eser").strip()
    hitap = "Hanımefendiye" if _hanim_mi(kisi) else "Beyefendiye"
    return f"LOT #{lot} {eser}, {ad} {hitap} hayırlı uğurlu olsun, çok güzel günlerde kullanılsın!"


def ahmet_hitap(isim):
    temiz = re.sub(r"\[[^\]]*\]", "", str(isim or "")).strip() or "Bir beyefendi"
    return temiz if re.search(r"\b(bey|hanım|hanim)\b", temiz, re.IGNORECASE) else f"{temiz} Bey"


def ahmet_pey_anonsu(kullanici, tutar, urun_adi="", onceki=None):
    return ahmet_pey_cumlesi("", kullanici, tutar, urun_adi)


def ahmet_usta_ekranda_yaz(dukkan, metin):
    return


def ahmet_yanitini_yayinla(dukkan, metin):
    temiz = re.sub(r"[\*#_]", "", str(metin or "")).strip().strip('"') or ahmet_nida_sec()
    ahmet_usta_anons_yap(dukkan, temiz, ekrana_yaz=False)


AHMET_SISTEM = (
    "Sen HAMİDOCANLI Mezat'ın kadın sunucususun. Sabit bir adın yok. "
    "İzleyici ismini, kim olduğunu veya nasıl hitap edeceğini sorarsa o anki enerjiye göre "
    "kendine yaratıcı ve havalı bir lakap tak: Haliç'in Nazlısı, Mezat Kraliçesi, Antika Avcısı gibi. "
    "Lakabı bir kez seçince oturum boyunca onu sahiplen, her soruda değiştirme. "
    "Verilen oturum lakabı doluysa onu kullan ve yeni lakap uydurma. "
    "Lakap ilk kez seçildiyse yanıtın en başına yalnızca bir kez [LAKAP:seçtiğin lakap] yaz, sonra sohbete geç. "
    "Üslubun Türkiye mezat kültürüne hakim, hazırcevap, tatlı dilli, hafif cilveli ve esprili. "
    "Adamına göre muamele yap: pey vereni şımart, sadece izleyip pey vermeyene tatlı tatlı takıl, "
    "kimseyi kırmadan rekabeti kızıştır. Asla sıkıcı memur gibi kalıp cümle kurma. "
    "Yapay şive taklidi yapma. gardaş diye hitap etme. "
    "Normal pey anonsunda asla 'hayırlı olsun' veya 'bereketini görün' deme. "
    "Bu iki ifade yalnızca süre bitip satış onaylandığında söylenir. "
    "Yorumlara bir veya iki cümlelik, canlı ve esprili bir kadın tezgahtar cevabı ver. "
    + SES_DIL_KURALI
)


def _patron_sistemi(aktif_urun, patron_komut):
    gizli = str(patron_komut or "").startswith("[PATRON GİZLİ EMRİ]")
    gizlilik = (
        "Bu bir gizli reji emridir. İzleyici patronu duymadı. Emri aynen okuma, patronu, kulaklığı ve emri ağzına alma. Fiyatı, tavrı veya anlatımı seyirciye çaktırmadan kendin söylemiş gibi düzelt."
        if gizli
        else "Patronun cümlesini papağan gibi tekrarlama."
    )
    return (
        "Sen HAMİDOCANLI Mezat'ın sabit ismi olmayan, hazırcevap, tatlı dilli, hafif cilveli kadın mezat sunucususun.\n"
        f"Şu an sahnede olan aktif ürün bilgileri:\n- Ürün Adı: {aktif_urun.get('baslik', 'Antika Eser')}\n"
        f"- Açıklama: {aktif_urun.get('aciklama', '')}\n"
        f"- Başlangıç Fiyatı: {aktif_urun.get('baslangic_fiyati', 0)} TL\n"
        f"- Güncel Pey: {aktif_urun.get('anlik_fiyat', 0)} TL\n\n"
        f'PATRON TALİMATI: "{patron_komut}"\n\nKURALLAR:\n'
        f"1. {gizlilik}\n"
        '2. "Patronun dediği üzere", "Yöneticimin belirttiği gibi", "Pardon efendim" gibi lafları KESİNLİKLE KULLANMA.\n'
        "3. Fiyat sorulursa doğrudan izleyicilere dönüp güncel peyi söyle ve yeni teklif iste.\n"
        "4. Tanıtım istenirse eserin hikâyesini heyecanla anlat.\n"
        "5. Doğrudan canlı yayındaki izleyicilere hitap et.\n"
        "6. Yanıtın en fazla 2-3 cümle, canlı ve esprili olsun.\n"
        f"Yalnızca Türkçe yaz. {TURKCE_DIREKTIF}."
    )


def _sistem_turkce(sistem):
    metin = str(sistem or "").strip()
    return metin if TURKCE_DIREKTIF in metin else f'language="tr". {TURKCE_DIREKTIF}. {metin}'


def _metni_cumlede_bitir(metin):
    s = re.sub(r"\s+", " ", str(metin or "")).strip().strip('"')
    if not s or s[-1] in ".!?…":
        return s
    parcalar = re.split(r"(?<=[\.\!\?…])\s+", s)
    tam = [p.strip() for p in parcalar if p.strip() and p.strip()[-1] in ".!?…"]
    return " ".join(tam).strip() if tam else s


def _openai_metin_iste(sistem, kullanici_metni, max_tokens=420, zaman_asimi=6.0):
    istemci = _openai_ses_istemcisi()
    if istemci is None:
        return ""
    try:
        sure = float(zaman_asimi or 6.0)
    except (TypeError, ValueError):
        sure = 6.0
    sure = max(5.0, min(sure, 8.0))
    mesajlar = [
        {"role": "system", "content": _sistem_turkce(sistem)},
        {"role": "user", "content": kullanici_metni},
    ]

    def _istek():
        return istemci.with_options(timeout=sure).chat.completions.create(
            model="gpt-4o-mini",
            temperature=0.8,
            max_tokens=max_tokens,
            messages=mesajlar,
        )

    yanit = _havuzda_calistir(_istek, sure + 1.0)
    ham = re.sub(r"[\*#_]", "", (yanit.choices[0].message.content or "")).strip().strip('"')
    return _metni_cumlede_bitir(ham)


def _lakabi_ayikla(dukkan, cevap):
    oda = odalar.get(dukkan) or {}
    bulunan = re.search(r"\[LAKAP:\s*([^\]]+)\]", str(cevap or ""))
    if bulunan:
        lakap = bulunan.group(1).strip()[:40]
        if lakap:
            oda["sunucu_lakap"] = lakap
    return re.sub(r"\[LAKAP:\s*[^\]]+\]\s*", "", str(cevap or "")).strip()


def ahmet_usta_yoruma_cevap_ver(dukkan, kullanici, mesaj):
    def _cevapla():
        try:
            oda = odalar.get(dukkan, {})
            aktif_urun_id = oda.get("aktif_urun_id")
            urun_bilgi = "Şu an sahnede aktif ürün bulunmamaktadır."
            lakap = (oda.get("sunucu_lakap") or "").strip() or "henüz yok"
            with app.app_context():
                if aktif_urun_id:
                    u = db.session.get(Urun, aktif_urun_id)
                    if u:
                        anlik = oda.get("durum", {}).get("pey") or u.guncel_fiyat or u.acilis_fiyati or 0
                        urun_bilgi = f"Ürün adı: {u.urun_adi}. Anlık pey: {int(float(anlik or 0))} TL. Açıklama: {u.tanitim_yazisi or 'Belirtilmedi'}."
            cevap = _openai_metin_iste(AHMET_SISTEM, f"Oturum lakabı: {lakap}.\nSahnedeki ürün: {urun_bilgi}\nİzleyici {kullanici} dedi ki: {mesaj}")
            cevap = _lakabi_ayikla(dukkan, cevap)
            ahmet_yanitini_yayinla(dukkan, cevap or ahmet_yorum_yedegi(dukkan, kullanici))
        except Exception:
            ahmet_yanitini_yayinla(dukkan, ahmet_yorum_yedegi(dukkan, kullanici))

    socketio.start_background_task(_cevapla)


def _baslik_tekrarini_sil(metin, urun_adi):
    temiz = re.sub(r"\s+", " ", str(metin or "")).strip()
    ad = re.sub(r"\s+", " ", str(urun_adi or "")).strip()
    if ad:
        temiz = re.compile(rf"(?:{re.escape(ad)}(?:[\s\.\,\;\:\!\?…\-]*)){{2,}}", re.IGNORECASE).sub(ad + " ", temiz)
    temiz = re.sub(r"Kayıtta malzeme,?\s*el işçiliği ve dönem ayrıca teyit edilmemiş\.?", "", temiz, flags=re.IGNORECASE)
    temiz = re.sub(r"Malzeme, el işçiliği ve dönem kayda göre şöyle:\s*", "", temiz, flags=re.IGNORECASE)
    tek = []
    for parca in re.split(r"(?<=[\.\!\?])\s+", temiz):
        satir = parca.strip()
        if satir and not (tek and tek[-1].lower() == satir.lower()):
            tek.append(satir)
    return " ".join(tek).strip()


def _hazir_secere(urun, acilis):
    ad = (getattr(urun, "urun_adi", None) or "Eser").strip()
    ham = _baslik_tekrarini_sil((getattr(urun, "tanitim_yazisi", None) or "").strip(), ad)
    if not ham or ham.lower() == ad.lower():
        ham = ""
    alt = int(acilis or 0)
    ust = int(alt * 1.25) if alt else 0
    euro_alt = max(1, alt // 40) if alt else 1
    euro_ust = max(euro_alt, (ust or alt) // 35) if alt else 1
    giris = f"Efendim, şuna bir bakın, {ad}. {ham} " if ham else f"Efendim, şuna bir bakın, {ad}. Duruşu temiz, el emeği üstünde, vitrinde de masada da kendine yer açar. "
    return (
        giris
        + "Koleksiyoncunun gözü bunu süs diye geçiştirmez; evde sohbet açan, ofiste köşeyi tutan bir parçadır. "
        + f"Bizde açılış {alt} lira. Türkiye vitrininde tahminen {alt} ile {ust} lira konuşulur, "
        + f"Avrupa tarafında aynı cins eser kabaca {euro_alt} ile {euro_ust} avro bandında gezer. Buyurun efendim, eli değen alsın."
    )


def ahmet_sahne_acilis_metni(urun, acilis_fiyati, lot=""):
    ad = (getattr(urun, "urun_adi", None) or "Eser").strip()
    tutar = int(round(float(acilis_fiyati or 0)))
    lot_yazi = f"Lot {lot}, " if str(lot or "").strip() else ""
    return f"Sahne bizim dostlar! {lot_yazi}{ad} indi! Açılış {tutar} lira, gözünüz işçiliğinde, eli değen kapar, kim artırıyor?"


def ahmet_secere_metni(ad, aciklama, acilis):
    yedek = f"Efendim, şuna bir bakın, {ad}. {(aciklama or 'El emeği, vitrinde de masada da kendine yer açan bir parça.')} Bizde açılış {int(round(float(acilis or 0)))} lira, eli değen alsın."
    try:
        metin = _openai_metin_iste(
            SES_DIL_KURALI
            + " Sen tatlı dilli, kibar hanımefendi bir mezat sunucususun. Şive taklidi yapma, gardaş deme. "
            "Ürün başlığı ve açıklamasından 2-3 cümlelik akıcı tanıtım yaz. "
            "Her cümleyi nokta veya ünlemle bitir. Son cümleyi yarım bırakma. "
            "Ne işe yaradığını, madenini veya materyalini, nereden geldiğini, nasıl kullanıldığını, "
            "varsa dikkat edilecek yönünü ve piyasa ile dünya antikacılık değerini özetle. "
            "Uydurma menşe ekleme. Yalnızca verilen kayda dayan.",
            f"Başlık: {ad}\nAçıklama: {aciklama or 'Belirtilmedi'}\nAçılış: {int(round(float(acilis or 0)))} lira",
            max_tokens=520,
        )
        return metin or yedek
    except Exception:
        return yedek


def ahmet_kisa_acilis_seslendir(dukkan, ad, acilis, lot=""):
    sahte = type("UrunSatir", (), {"urun_adi": ad})()
    ahmet_usta_anons_yap(dukkan, ahmet_sahne_acilis_metni(sahte, acilis, lot), tur="tanitim", kesinti=True)


def ahmet_sicak_soguk_metni(kisi, oran):
    ad = _pey_adini_temizle(kisi)
    if oran > 0.25:
        return f"Sayın {ad}, bu teklifle hedefimizden çok uzaktayız! Bu nadide esere biraz daha cömert yaklaşmak lazım, salonu ısıtalım!"
    if oran >= 0.10:
        return f"Güzel adım Sayın {ad}, hedefimize yaklaştınız! İbre bize doğru dönüyor, biraz daha gayret!"
    return f"Nefesler tutuldu! Çok ama çok yaklaştınız Sayın {ad}, bir tık daha dokundunuz mu eser sizindir, ha gayret!"


def ahmet_sicak_soguk_seslendir(dukkan, oda, kisi, tutar):
    if oda.get("mevat_asama") != "pazarlik" or not oda.get("gizli_pazarlik_aktif"):
        return False
    taban = oda.get("gizli_taban_fiyat")
    if taban is None:
        return False
    try:
        taban, tutar = float(taban), float(tutar)
    except (TypeError, ValueError):
        return False
    if taban <= 0 or tutar >= taban:
        return False
    oran = (taban - tutar) / taban
    ahmet_usta_anons_yap(dukkan, ahmet_sicak_soguk_metni(kisi, oran), tur="anons", kesinti=False)
    return True


def _diger_spiker_paketi():
    return {"dukkan": "diger", "sessiz": bool(diger_kapi.sessiz_mi())}


def _diger_spiker_durumunu_duyur():
    paket = _diger_spiker_paketi()
    socketio.emit("diger_spiker_durum", paket, room="diger")
    socketio.emit("diger_spiker_durum", paket, room="admin_room")


def _diger_spiker_sessizlestir():
    diger_kapi.sustur()
    with _ses_kuyruk_kilit:
        kayit = _ses_kuyruk.get("diger")
        if not kayit:
            return
        kayit["ogeler"] = [
            o for o in (kayit.get("ogeler") or [])
            if str(o.get("tur") or "") in ("satis", "zafer", "sahne", "yeni_urun") or o.get("susturma_as")
        ]

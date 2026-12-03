"""Mezat sahne yönetimi ve dükkan canlılık motoru (`moduller/yayin_koprusu`).

Kök dizindeki `diger_canli_kapi.py`, `diger_canli_sahne.py` ve `dukkan_kalici_durum.py`
modüllerini kullanarak sahne boşaltma, canlı sahneyi bırakma, sahne duyurusu ve
dükkan canlılık/otonom bayraklarını yönetir.
"""

import diger_canli_kapi
import diger_canli_sahne
from moduller.cekirdek import (
    DUKKANLAR,
    anasayfa_onbellek_sil,
    db,
    dukkan_kalici_durum,
    oda_kilitleri,
    odalar,
    socketio,
)
from moduller.web_panel.modeller import Urun
from moduller.yayin_koprusu.spiker_ses import _iki_odayi, _sahne_sesini_kes

if dukkan_kalici_durum is None:
    try:
        import dukkan_kalici_durum as _dukkan_kalici_durum

        dukkan_kalici_durum = _dukkan_kalici_durum
    except Exception:
        dukkan_kalici_durum = None

_canli_otorite = set()
_otonom_toplu_islem = False


def _yerel_canli_mi(oda):
    """Canlılık kuralı: sahnede ürün var ve durumu Satıldı değil."""
    if not oda:
        return False
    sahne = str((oda.get("durum") or {}).get("durum") or "")
    if sahne == "Satıldı":
        return False
    return bool(oda.get("aktif_urun_id"))


def _dukkan_etiketi(kod):
    bilgi = DUKKANLAR.get(kod) or {}
    return str(bilgi.get("ad") or kod or "")


def _gizli_pazarligi_kapat(oda):
    oda["gizli_pazarlik_aktif"] = False
    oda["gizli_taban_fiyat"] = None
    if oda.get("mevat_asama") == "pazarlik":
        oda["mevat_asama"] = ""


def _pey_duyur(dukkan, paket):
    """Pey hem dükkan sahnesine hem yönetici odasına gider."""
    anasayfa_onbellek_sil()
    govde = dict(paket or {})
    govde["dukkan"] = dukkan
    govde["dukkan_etiket"] = _dukkan_etiketi(dukkan)
    socketio.emit("pey_guncellendi", govde, room=dukkan)
    socketio.emit("pey_guncellendi", govde, room="admin_room")


def dukkan_otonom_mu(kod):
    """Otonom bayrağının tek kaynağı kalıcı kayıttır."""
    if dukkan_kalici_durum is not None:
        try:
            return bool(dukkan_kalici_durum.otonom_mu(kod))
        except Exception:
            pass
    return bool((odalar.get(kod) or {}).get("otonom_aktif"))


def dukkan_canli_mi(kod):
    """Yerel sahne bu sürecin otoritesindeyse o esastır; değilse kalıcı kayıt."""
    oda = odalar.get(kod) or {}
    if kod in _canli_otorite:
        return _yerel_canli_mi(oda)
    if _yerel_canli_mi(oda):
        _canli_otorite.add(kod)
        return True
    if dukkan_kalici_durum is None:
        return False
    try:
        return bool(dukkan_kalici_durum.canli_mi(kod))
    except Exception:
        return False


def _dukkan_canli_haritasi():
    return {kod: dukkan_canli_mi(kod) for kod in odalar}


def _dukkan_canli_yayinla():
    harita = _dukkan_canli_haritasi()
    if dukkan_kalici_durum is not None and not _otonom_toplu_islem:
        for kod, canli in harita.items():
            try:
                dukkan_kalici_durum.kaydet(kod, canli_durum=canli)
            except Exception as hata:
                print(f"[DUKKAN DURUM] canli yazilamadi {kod}: {hata}", flush=True)
    paket = {"dukkanlar": harita}
    socketio.emit("dukkan_canli_durumu", paket)
    socketio.emit("dukkan_canli_durumu", paket, room="admin_room")


def _sahneyi_bosa_al(dukkan, neden, sesi_kes=True):
    """Ürün satılınca veya geri çekilince sahneyi boşalt. Satış tebriği kuyruktayken ses kesilmez."""
    _canli_otorite.add(dukkan)
    oda = odalar.get(dukkan)
    if dukkan == "diger" and oda is not None and oda.get("aktif_urun_id"):
        try:
            biten = db.session.get(Urun, oda.get("aktif_urun_id"))
            if diger_canli_sahne.kaynak_mi(biten):
                diger_canli_sahne.taramayi_sil()
                oda["canli_secere"] = ""
                _iki_odayi(
                    "diger_canli_sahne",
                    {
                        "canli_yayin": False,
                        "secere": "",
                        "tarandi": False,
                        "urun_adi": "",
                        "ai": False,
                    },
                    dukkan,
                )
        except Exception:
            db.session.rollback()
    if oda is not None:
        oda["aktif_urun_id"] = None
        oda["durum"]["durum"] = "bosta"
        if neden != "satildi":
            oda.pop("son_satis", None)
    if sesi_kes:
        _sahne_sesini_kes(dukkan)
    mesaj = (
        "Sıradaki ürün hazırlanıyor..."
        if neden == "satildi"
        else "Yeni ürün sahneye bekleniyor..."
    )
    _iki_odayi(
        "sahne_bosta",
        {
            "dukkan": dukkan,
            "neden": neden,
            "mesaj": mesaj,
            "sesi_koru": not sesi_kes,
        },
        dukkan,
    )
    _dukkan_canli_yayinla()


def _diger_canli_sahneyi_birak():
    """Özel yayın kapanınca yalnız geçici canlı ürünü sahneden indirir."""
    dukkan = "diger"
    oda = odalar.get(dukkan)
    if oda is None or not oda.get("aktif_urun_id"):
        return
    urun = db.session.get(Urun, oda.get("aktif_urun_id"))
    if not diger_canli_sahne.kaynak_mi(urun):
        return
    with oda_kilitleri[dukkan]:
        oda["sayac_aktif"] = False
        oda["sayac_gorev_id"] = int(oda.get("sayac_gorev_id") or 0) + 1
        oda["durum"]["pey"] = 0
        oda["durum"]["kazanan"] = "Yok"
        oda["durum"]["kazanan_id"] = None
        oda["aktif_urun_id"] = None
        _gizli_pazarligi_kapat(oda)
    _sahneyi_bosa_al(dukkan, "bekleme")


def sahneyi_herkese_yayinla(dukkan, urun_paket, pey_paket=None, yeni_urun=False):
    """Sahne değişimini ilgili dükkân odasına bir kez duyurur."""
    oda = odalar.get(dukkan)
    if oda is not None and urun_paket:
        oda.pop("son_satis", None)
    yayin = dict(urun_paket) if urun_paket else urun_paket
    if yayin:
        yayin["dukkan"] = dukkan
        yayin["sahne_dukkan"] = dukkan
    if yeni_urun:
        _sahne_sesini_kes(dukkan)
        socketio.emit(
            "yeni_urun_sahneye_alindi",
            {"dukkan": dukkan, "urun_id": (yayin or {}).get("id")},
            room=dukkan,
        )
    socketio.emit("yeni_sahne_urunu", yayin, room=dukkan)
    if yayin:
        socketio.emit("yeni_sahne_urunu", yayin, room="admin_room")
    if pey_paket:
        _pey_duyur(dukkan, pey_paket)
    _dukkan_canli_yayinla()


__all__ = [
    "diger_canli_kapi",
    "diger_canli_sahne",
    "dukkan_kalici_durum",
    "dukkan_otonom_mu",
    "dukkan_canli_mi",
    "_sahneyi_bosa_al",
    "_diger_canli_sahneyi_birak",
    "sahneyi_herkese_yayinla",
]

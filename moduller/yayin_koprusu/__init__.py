"""Yayın Köprüsü kümesi (`moduller/yayin_koprusu`): spiker sesi, mezat motoru, reji soketleri, VDS aktarıcı ve rotalar."""

from flask import session

from moduller.cekirdek import app, socketio
from moduller.yayin_koprusu import (
    canli_rotalar,
    mezat_motoru,
    reji_ve_soket,
    spiker_ses,
    vds_aktarici,
)


def yayin_koprusu_bagla():
    """VDS blueprint, canlı sahne/pey rotaları, WebRTC kamera sinyali ve Socket.IO reji olaylarını bağlar."""
    if vds_aktarici.vds_bp.name not in app.blueprints:
        app.register_blueprint(vds_aktarici.vds_bp)

    if canli_rotalar.bp.name not in app.blueprints:
        app.register_blueprint(canli_rotalar.bp)

    try:
        from kamera_sinyal import bagla as _kamera_sinyal_bagla

        _kamera_sinyal_bagla(
            socketio,
            lambda: bool(session.get("is_admin") is True and session.get("admin_2fa_ok") is True),
        )
    except Exception as hata:
        print(f"[BOOT] kamera sinyal atlandi: {hata}", flush=True)

    reji_ve_soket.soketleri_bagla()
    return app


def arkaplan_gorevlerini_baslat():
    """Sunucu açıldıktan sonra bellek temizliği, hayalet izleyici ve otonom gözcü döngülerini başlatır."""
    import diger_canli_kapi

    socketio.start_background_task(reji_ve_soket._bellek_temizleme_dongusu)
    socketio.start_background_task(reji_ve_soket._izleyici_hayalet_dongusu)
    socketio.start_background_task(
        diger_canli_kapi.temizlik_dongusu,
        socketio.sleep,
        reji_ve_soket._diger_izleyici_duyur,
    )
    socketio.start_background_task(mezat_motoru._otonom_gozcusu)


__all__ = [
    "arkaplan_gorevlerini_baslat",
    "canli_rotalar",
    "mezat_motoru",
    "reji_ve_soket",
    "spiker_ses",
    "vds_aktarici",
    "yayin_koprusu_bagla",
]

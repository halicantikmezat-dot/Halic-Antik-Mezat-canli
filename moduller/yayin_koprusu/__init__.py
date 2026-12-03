"""Yayın Köprüsü kümesi (`moduller/yayin_koprusu`): spiker sesi, mezat motoru, VDS aktarıcı ve kamera sinyali."""

from flask import session

from moduller.cekirdek import app, socketio
from moduller.yayin_koprusu import mezat_motoru, spiker_ses, vds_aktarici


def yayin_koprusu_bagla():
    """VDS blueprint ve WebRTC kamera sinyal köprüsünü bağlar."""
    if vds_aktarici.vds_bp.name not in app.blueprints:
        app.register_blueprint(vds_aktarici.vds_bp)

    try:
        from kamera_sinyal import bagla as _kamera_sinyal_bagla

        _kamera_sinyal_bagla(socketio, lambda: bool(session.get("is_admin")))
    except Exception as hata:
        print(f"[BOOT] kamera sinyal atlandi: {hata}", flush=True)

    return app


__all__ = [
    "mezat_motoru",
    "spiker_ses",
    "vds_aktarici",
    "yayin_koprusu_bagla",
]

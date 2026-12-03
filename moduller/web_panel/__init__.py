"""Web Panel kümesi (`moduller/web_panel`): modeller, güvenlik, vitrin/sepet, yönetim/lojistik ve dış panolar."""

from moduller.cekirdek import DUKKANLAR, admin_required, app, db, dukkan_dogrula, socketio
from moduller.web_panel import guvenlik, modeller, vitrin_ve_sepet, yonetim_ve_lojistik

_pazaryeri_semasi = None


def web_panel_bagla():
    """Pazaryeri, tedarikçi, katalog, kampanya ve fanus panolarını bağlar."""
    global _pazaryeri_semasi

    try:
        from pazaryeri import init_pazaryeri, pazaryeri_bp, pazaryeri_semasini_hazirla

        _pazaryeri_semasi = pazaryeri_semasini_hazirla
        init_pazaryeri(app, db, admin_required)
        if pazaryeri_bp.name not in app.blueprints:
            app.register_blueprint(pazaryeri_bp, url_prefix="/admin/pazaryeri")
    except Exception as hata:
        print(f"[BOOT] pazaryeri atlandi: {hata}", flush=True)

    try:
        from tedarikci_havuzu import tedarikci_bp

        if tedarikci_bp.name not in app.blueprints:
            app.register_blueprint(tedarikci_bp)
    except Exception as hata:
        print(f"[BOOT] tedarikci atlandi: {hata}", flush=True)

    try:
        from kampanya_duyuru import bagla as _kampanya_duyuru_bagla

        _kampanya_duyuru_bagla(app)
    except Exception as hata:
        print(f"[BOOT] kampanya duyuru atlandi: {hata}", flush=True)

    try:
        from fanus_yarisi import bagla as _fanus_yarisi_bagla

        _fanus_yarisi_bagla(app, db, socketio, dukkan_dogrula)
    except Exception as hata:
        print(f"[BOOT] fanus yarisi atlandi: {hata}", flush=True)

    return app


def pazaryeri_tablolari_hazirla():
    if _pazaryeri_semasi is not None:
        _pazaryeri_semasi(app, db)


__all__ = [
    "guvenlik",
    "modeller",
    "pazaryeri_tablolari_hazirla",
    "vitrin_ve_sepet",
    "web_panel_bagla",
    "yonetim_ve_lojistik",
]

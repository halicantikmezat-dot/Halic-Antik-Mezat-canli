"""Sosyal Havuz ve Yorum/Yayın Köprüsü kümesi (`moduller/sosyal_havuz`)."""

from flask import request

from moduller.sosyal_havuz import (
    canli_durum_ve_pey,
    durum_deposu,
    kalici_depo_ve_push,
    meta_ve_dinleyici,
    orkestrator,
    reji_duvari,
    sosyal_kopru,
    yayin_hedefleri,
)


def sosyal_havuz_bagla(app, admin_required_fn, socketio=None):
    """Tüm canlı yayın havuzu, reji duvarı, push ve çoklu köprü blueprint'lerini bağlar."""
    if "canli_yayin_durum" not in app.view_functions:
        app.add_url_rule(
            "/api/canli-yayin/durum",
            endpoint="canli_yayin_durum",
            view_func=canli_durum_ve_pey.durum_yaniti,
            methods=["GET"],
        )

    if "canli_yayin_kontrol" not in app.view_functions:
        def _kontrol_sar():
            yanit = canli_durum_ve_pey.kontrol_yaniti()
            try:
                gelen = request.get_json(silent=True) or {}
                islem = str(gelen.get("islem") or "").strip().lower()
                if islem in ("baslat", "ac", "start", "durdur", "kapat", "stop"):
                    govde = yanit.get_json(silent=True) if hasattr(yanit, "get_json") else None
                    if isinstance(govde, dict) and govde.get("success") and socketio is not None:
                        socketio.emit(
                            "aktif_canli_yayin",
                            {
                                "aktif": bool(govde.get("aktif")),
                                "aktif_dukkan": govde.get("aktif_dukkan") or "",
                                "dukkan_adi": govde.get("dukkan_adi") or "",
                                "yayin_basligi": govde.get("yayin_basligi") or "",
                                "yayin_url": govde.get("yayin_url") or "",
                                "platformlar": govde.get("platformlar") or {},
                                "baslangic_zamani": govde.get("baslangic_zamani") or "",
                                "dinleyiciler": govde.get("dinleyiciler") or {},
                                "push_public_key": govde.get("push_public_key") or "",
                            },
                            namespace="/",
                        )
                    if islem in ("durdur", "kapat", "stop"):
                        from moduller.yayin_koprusu.mezat_motoru import _diger_canli_sahneyi_birak

                        _diger_canli_sahneyi_birak()
            except Exception as hata:
                print(f"[CANLI YAYIN] global soket yayini: {hata}", flush=True)
            return yanit

        app.add_url_rule(
            "/api/canli-yayin/kontrol",
            endpoint="canli_yayin_kontrol",
            view_func=admin_required_fn(_kontrol_sar),
            methods=["POST"],
        )

    if "canli_yayin_webhook_yorum" not in app.view_functions:
        app.add_url_rule(
            "/api/canli-yayin/webhook-yorum",
            endpoint="canli_yayin_webhook_yorum",
            view_func=canli_durum_ve_pey.webhook_yorum_yaniti,
            methods=["POST"],
        )
    if "canli_havuz_meta_webhook" not in app.view_functions:
        app.add_url_rule(
            "/api/canli-havuz/meta-webhook",
            endpoint="canli_havuz_meta_webhook",
            view_func=canli_durum_ve_pey.meta_webhook_yaniti,
            methods=["GET", "POST"],
        )
    if "canli_yayin_push_abone" not in app.view_functions:
        app.add_url_rule(
            "/api/canli-yayin/push-abone",
            endpoint="canli_yayin_push_abone",
            view_func=kalici_depo_ve_push.push_abone_yaniti,
            methods=["POST"],
        )
    if "canli_yayin_reji_platform" not in app.view_functions:
        app.add_url_rule(
            "/api/canli-yayin/reji-platform",
            endpoint="canli_yayin_reji_platform",
            view_func=admin_required_fn(reji_duvari.reji_platform_yaniti),
            methods=["POST"],
        )

    if sosyal_kopru.bp.name not in app.blueprints:
        app.register_blueprint(sosyal_kopru.bp)
    if orkestrator.bp.name not in app.blueprints:
        app.register_blueprint(orkestrator.bp)

    return app


__all__ = [
    "canli_durum_ve_pey",
    "durum_deposu",
    "kalici_depo_ve_push",
    "meta_ve_dinleyici",
    "orkestrator",
    "reji_duvari",
    "sosyal_havuz_bagla",
    "sosyal_kopru",
    "yayin_hedefleri",
]

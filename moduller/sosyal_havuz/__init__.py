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

    _bagla_parametreleri(hafif=True)
    return app


def _bagla_parametreleri(hafif=True):
    from moduller.cekirdek import (
        DUKKANLAR,
        app as _app,
        db as _db,
        dukkan_dogrula,
        oda_kilitleri,
        odalar,
        socketio as _socketio,
    )
    from moduller.web_panel.modeller import Teklif, Urun
    from moduller.yayin_koprusu.mezat_motoru import (
        _acilis_tabani,
        _gizli_esige_vardi,
        _kopru_kabul,
        _nabiz_dokun,
        _pazarlik_erken_sat,
        _pey_duyur,
        _pey_kabul_mu,
        diger_otonom_pas_gec,
        turkce_tutar_coz,
    )
    from moduller.yayin_koprusu.spiker_ses import (
        _iki_odayi,
        ahmet_pey_reaksiyonunu_seslendir,
        ahmet_sicak_soguk_seslendir,
    )

    hedef = canli_durum_ve_pey.hafif_bagla if hafif else canli_durum_ve_pey.bagla
    hedef(
        app=_app,
        db=_db,
        socketio=_socketio,
        dukkanlar=DUKKANLAR,
        odalar=odalar,
        oda_kilitleri=oda_kilitleri,
        dukkan_dogrula=dukkan_dogrula,
        urun_model=Urun,
        teklif_model=Teklif,
        tutar_coz=turkce_tutar_coz,
        pey_kabul=_pey_kabul_mu,
        gizli_esik=_gizli_esige_vardi,
        erken_sat=_pazarlik_erken_sat,
        iki_oda=_iki_odayi,
        nabiz=_nabiz_dokun,
        pey_duyur=_pey_duyur,
        pey_ses=ahmet_pey_reaksiyonunu_seslendir,
        sicak_soguk=ahmet_sicak_soguk_seslendir,
        acilis_tabani=_acilis_tabani,
        kopru_kabul=_kopru_kabul,
        otonom_pas=diger_otonom_pas_gec,
    )


def canli_yayin_calisma_bagla():
    """Sunucu açıldıktan sonra Redis, veritabanı deposu ve aktif sosyal dinleyicileri bağlar."""
    try:
        _bagla_parametreleri(hafif=False)
        print("[BOOT] canli yayin havuzu tam baglandi", flush=True)
    except Exception as hata:
        print(f"[BOOT] canli yayin baglantisi atlandi: {hata}", flush=True)


__all__ = [
    "canli_durum_ve_pey",
    "canli_yayin_calisma_bagla",
    "durum_deposu",
    "kalici_depo_ve_push",
    "meta_ve_dinleyici",
    "orkestrator",
    "reji_duvari",
    "sosyal_havuz_bagla",
    "sosyal_kopru",
    "yayin_hedefleri",
]

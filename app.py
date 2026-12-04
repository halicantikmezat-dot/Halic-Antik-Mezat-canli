"""HAMİDOCANLI Modüler Giriş Noktası.

`moduller.cekirdek` üzerindeki `app`, `db`, `socketio` nesnelerini ve 4 bağımsız
modül paketini (`web_panel`, `yayin_koprusu`, `sosyal_havuz`, `xml_ve_botlar`)
yükler. Render üzerinde sıfır FFmpeg ve sıfır tarayıcı `restream_parca` yükü
çalıştırır; çoklu RTMP/RTMPS dağıtımı tamamen VDS aktarıcısına izoledir.
"""

import os
import sys

from moduller.cekirdek import (
    DUKKANLAR,
    IS_SQLITE,
    admin_required,
    app,
    db,
    dukkan_dogrula,
    gevent_nefes_al,
    oda_kilitleri,
    odalar,
    socketio,
)
from sqlalchemy import text
from moduller import sosyal_havuz, web_panel, xml_ve_botlar, yayin_koprusu

web_panel.web_panel_bagla()
yayin_koprusu.yayin_koprusu_bagla()
sosyal_havuz.sosyal_havuz_bagla(app, admin_required, socketio=socketio)
try:
    from moduller.sosyal_uyelik_kilidi import bagla as sosyal_uyelik_kilidi_bagla

    sosyal_uyelik_kilidi_bagla(app)
except Exception as _uyelik_hata:
    print(f"[BOOT] sosyal uyelik kilidi atlandi: {_uyelik_hata}", flush=True)
xml_ve_botlar.bot_yardimci.katalog_havuzunu_bagla()

try:
    app.jinja_env.get_template("admin.html")
except Exception as _sablon_hata:
    print(f"[BOOT] admin.html on-derleme atlandi: {_sablon_hata}", flush=True)


def _sema_adimi_calistir(etiket, islev, zaman_sn=1.5):
    """Tek worker event loop'u ve DB kilit kuyruğunu bloklamadan şema adımı çalıştırır."""
    try:
        import gevent as _gv
    except Exception:
        _gv = None
    gevent_nefes_al()
    zaman_asimi = _gv.Timeout(zaman_sn, False) if _gv is not None else None
    if zaman_asimi is not None:
        zaman_asimi.start()
    try:
        with app.app_context():
            if not IS_SQLITE:
                try:
                    db.session.execute(text("SET LOCAL lock_timeout = '1200ms'"))
                    db.session.execute(text("SET LOCAL statement_timeout = '1500ms'"))
                except Exception:
                    db.session.rollback()
            islev()
    except BaseException as hata:
        try:
            with app.app_context():
                db.session.rollback()
        except Exception:
            pass
        print(f"[BOOT] {etiket} atlandi: {hata}", flush=True)
    finally:
        if zaman_asimi is not None:
            zaman_asimi.cancel()
        try:
            with app.app_context():
                db.session.remove()
        except Exception:
            pass
    if _gv is not None:
        _gv.sleep(0.2)


def _arkaplan_yayin_baslangic():
    """Port açılır açılmaz otonom gözcü ve sahne kurtarma görevlerini başlatır."""
    try:
        with app.app_context():
            yayin_koprusu.arkaplan_gorevlerini_baslat()
            db.session.remove()
    except Exception as hata:
        print(f"[BOOT] yayin koprusu arkaplan atlandi: {hata}", flush=True)


def _arkaplan_agir_baslangic():
    """Port açıldıktan sonra şema adımlarını kilit çakışması olmadan sırayla çalıştırır."""
    web_panel.modeller.veritabani_onarimini_bir_kez_baslat()
    try:
        import gevent as _gv

        _gv.sleep(1.5)
    except Exception:
        pass
    _sema_adimi_calistir("pazaryeri tablo hazirlama", web_panel.pazaryeri_tablolari_hazirla, 1.5)

    def _tedarikci_sema():
        import tedarikci_havuzu as _th

        _th._sema_emin_ol()

    _sema_adimi_calistir("tedarikci sema hazirlama", _tedarikci_sema, 1.5)
    _sema_adimi_calistir("pos tablo hazirlama", web_panel.vitrin_ve_sepet._pos_tabloyu_hazirla, 1.5)
    try:
        gevent_nefes_al()
        xml_ve_botlar.stok_senkron.xml_stok_zamanlayiciyi_baslat()
    except Exception as hata:
        print(f"[BOOT] xml senkron atlandi: {hata}", flush=True)


if __name__ == "__main__" or "gunicorn" in sys.modules:
    import gevent as _gevent_boot

    _gevent_boot.spawn_later(1, _arkaplan_yayin_baslangic)
    _gevent_boot.spawn_later(3, sosyal_havuz.canli_yayin_calisma_bagla)
    _gevent_boot.spawn_later(8, _arkaplan_agir_baslangic)

print("[BOOT] moduler mimari hazir (Render FFmpeg=0, restream_parca=0)", flush=True)

__all__ = [
    "app",
    "db",
    "socketio",
    "DUKKANLAR",
    "odalar",
    "oda_kilitleri",
    "dukkan_dogrula",
    "web_panel",
    "yayin_koprusu",
    "sosyal_havuz",
    "xml_ve_botlar",
]

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    print(f"HAMİDOCANLI Modüler Mezat Portalı http://127.0.0.1:{port} adresinde başlatılıyor...")
    socketio.run(app, host="0.0.0.0", port=port, debug=True, use_reloader=False)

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
    admin_required,
    app,
    db,
    dukkan_dogrula,
    oda_kilitleri,
    odalar,
    socketio,
)
from moduller import sosyal_havuz, web_panel, xml_ve_botlar, yayin_koprusu

web_panel.web_panel_bagla()
yayin_koprusu.yayin_koprusu_bagla()
sosyal_havuz.sosyal_havuz_bagla(app, admin_required, socketio=socketio)
xml_ve_botlar.bot_yardimci.katalog_havuzunu_bagla()

def _arkaplan_yayin_baslangic():
    """Port açılır açılmaz otonom gözcü ve sahne kurtarma görevlerini başlatır."""
    try:
        with app.app_context():
            yayin_koprusu.arkaplan_gorevlerini_baslat()
            db.session.remove()
    except Exception as hata:
        print(f"[BOOT] yayin koprusu arkaplan atlandi: {hata}", flush=True)


def _arkaplan_agir_baslangic():
    """Port açıldıktan sonra onarım ve XML senkronunu başlatır."""
    web_panel.modeller.veritabani_onarimini_bir_kez_baslat()
    try:
        with app.app_context():
            try:
                web_panel.pazaryeri_tablolari_hazirla()
            except Exception as hata:
                print(f"[BOOT] pazaryeri tablo hazirlama atlandi: {hata}", flush=True)
            finally:
                db.session.remove()
            try:
                import tedarikci_havuzu as _th

                _th._sema_emin_ol()
            except Exception as hata:
                print(f"[BOOT] tedarikci sema hazirlama atlandi: {hata}", flush=True)
            finally:
                db.session.remove()
            try:
                web_panel.vitrin_ve_sepet._pos_tabloyu_hazirla()
            except Exception as hata:
                print(f"[BOOT] pos tablo hazirlama atlandi: {hata}", flush=True)
            finally:
                db.session.remove()
    except Exception as hata:
        print(f"[BOOT] arkaplan sema hazirlama atlandi: {hata}", flush=True)
    try:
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

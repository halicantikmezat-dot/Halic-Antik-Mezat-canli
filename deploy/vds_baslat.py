"""VDS hafif başlatıcı: ingest HTTP alıcısı + hedef dağıtım döngüsü.

`moduller.*` paketlerinin `__init__` dosyaları tüm Flask/DB çekirdeğini içe aktarır; VDS'de buna gerek yoktur
(bellek tasarrufu, DB/Redis bağımlılığı yok). Bu başlatıcı yalnızca boş paket yer tutucuları kaydeder ve
`moduller/yayin_koprusu/vds_aktarici.py` dosyasını `__main__` olarak çalıştırır. Uygulama kodu değişmez.

Kullanım:  python deploy/vds_baslat.py
Gerekli paketler: flask, requests (ffmpeg PATH'te olmalı).
"""

import os
import runpy
import sys
import types

KOK = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
if KOK not in sys.path:
    sys.path.insert(0, KOK)

# Python 3.6 uyumu (ThreadingHTTPServer, UTF-8 çıktı); dosya yoksa sessizce atlanır, 3.7+ üzerinde etkisizdir.
try:
    import vds_py36_uyum  # noqa: F401
except ModuleNotFoundError as _hata:
    if _hata.name != "vds_py36_uyum":
        raise

for _ad, _yol in (
    ("moduller", os.path.join(KOK, "moduller")),
    ("moduller.sosyal_havuz", os.path.join(KOK, "moduller", "sosyal_havuz")),
    ("moduller.yayin_koprusu", os.path.join(KOK, "moduller", "yayin_koprusu")),
):
    if _ad not in sys.modules:
        _paket = types.ModuleType(_ad)
        _paket.__path__ = [_yol]
        sys.modules[_ad] = _paket

if __name__ == "__main__":
    runpy.run_module("moduller.yayin_koprusu.vds_aktarici", run_name="__main__", alter_sys=False)

"""Kırmızı alarm kapanışları. Pey motoruna ve diğer salon akışına yazmaz."""

import os
import tempfile
import unittest
from unittest.mock import patch


class _Yanit:
    def __init__(self, kod, veri):
        self.status_code = kod
        self._veri = veri

    def json(self):
        return self._veri


class KirmiziAlarmTesti(unittest.TestCase):
    def test_yazili_tutar_kapidan_gecer(self):
        from moduller.sosyal_uyelik_kilidi.kapi import _pey_tutari

        self.assertEqual(_pey_tutari("beş bin"), 5000)
        self.assertEqual(_pey_tutari("5 bin"), 5000)
        self.assertGreater(_pey_tutari("2 buçuk bin") or 0, 0)

    def _kilitli_diger(self):
        return (
            patch("moduller.sosyal_uyelik_kilidi.kapi.ozel_oda_kapsaminda_mi", return_value=True),
            patch("moduller.sosyal_uyelik_kilidi.kapi.depo.kilit_aktif_mi", return_value=True),
            patch("moduller.sosyal_uyelik_kilidi.kapi.depo.sema_hazir_mi", return_value=True),
            patch("moduller.sosyal_uyelik_kilidi.kapi.depo.uye_bul", return_value=None),
            patch("moduller.sosyal_uyelik_kilidi.kapi.depo.deneme_yaz", return_value=None),
        )

    def test_bes_bin_kayitsiz_sessiz(self):
        from moduller.sosyal_uyelik_kilidi.kapi import havuz_karari

        with self._kilitli_diger()[0], self._kilitli_diger()[1], self._kilitli_diger()[2], self._kilitli_diger()[3], self._kilitli_diger()[4]:
            karar = havuz_karari("instagram", "ismail", "beş bin", "diger")
        self.assertEqual(karar["dur"], "sessiz")
        self.assertEqual(karar["tutar"], 5000)

    def test_bucuk_bin_kayitsiz_sessiz(self):
        from moduller.sosyal_uyelik_kilidi.kapi import havuz_karari

        with self._kilitli_diger()[0], self._kilitli_diger()[1], self._kilitli_diger()[2], self._kilitli_diger()[3], self._kilitli_diger()[4]:
            karar = havuz_karari("instagram", "ismail", "2 buçuk bin", "diger")
        self.assertEqual(karar["dur"], "sessiz")
        self.assertGreater(karar.get("tutar") or 0, 0)

    def test_sema_yokken_sessiz(self):
        from moduller.sosyal_uyelik_kilidi.kapi import havuz_karari

        with patch("moduller.sosyal_uyelik_kilidi.kapi.ozel_oda_kapsaminda_mi", return_value=True), \
             patch("moduller.sosyal_uyelik_kilidi.kapi.depo.kilit_aktif_mi", return_value=True), \
             patch("moduller.sosyal_uyelik_kilidi.kapi.depo.sema_hazir_mi", return_value=False):
            karar = havuz_karari("instagram", "ismail", "500", "diger")
        self.assertEqual(karar["dur"], "sessiz")

    def test_uye_arama_hatasi_sessiz(self):
        from moduller.sosyal_uyelik_kilidi.kapi import havuz_karari

        with patch("moduller.sosyal_uyelik_kilidi.kapi.ozel_oda_kapsaminda_mi", return_value=True), \
             patch("moduller.sosyal_uyelik_kilidi.kapi.depo.kilit_aktif_mi", return_value=True), \
             patch("moduller.sosyal_uyelik_kilidi.kapi.depo.sema_hazir_mi", return_value=True), \
             patch("moduller.sosyal_uyelik_kilidi.kapi.depo.uye_bul", side_effect=RuntimeError("db")), \
             patch("moduller.sosyal_uyelik_kilidi.kapi.depo.deneme_yaz", return_value=None):
            karar = havuz_karari("youtube", "ali", "500", "diger")
        self.assertEqual(karar["dur"], "sessiz")

    def test_diger_salonlar_eski_akista(self):
        from moduller.sosyal_uyelik_kilidi.kapi import havuz_karari
        from moduller.sosyal_havuz.canli_durum_ve_pey import _ozel_kilit_sessiz_zorunlu

        for dukkan in ("gumus", "antika", "toptan"):
            karar = havuz_karari("instagram", "ismail", "beş bin", dukkan)
            self.assertEqual(karar["dur"], "eski", dukkan)
            self.assertFalse(_ozel_kilit_sessiz_zorunlu(dukkan))

    def test_ismail_iki_kat(self):
        from moduller.sosyal_uyelik_kilidi.depo import nik_bicimleri
        from moduller.sosyal_uyelik_kilidi.tekil_pey import ascii_kucuk, turkce_kucuk

        self.assertEqual(ascii_kucuk("ISMAIL"), "ismail")
        turkce = turkce_kucuk("ISMAIL")
        self.assertIn("ismail", nik_bicimleri("ISMAIL"))
        self.assertIn(turkce, nik_bicimleri("ISMAIL"))
        self.assertIn(turkce, nik_bicimleri("ismail"))
        self.assertIn("ismail", nik_bicimleri(turkce))

    def test_instagram_cok_satir(self):
        from sosyal_isci import instagram_cok_satir_birlestir
        from moduller.sosyal_havuz.instagram_bridge import instagram_satir_ayir

        birlesik = instagram_cok_satir_birlestir("Ayşe\n1500")
        self.assertEqual(birlesik, "Ayşe 1500")
        self.assertEqual(instagram_satir_ayir(birlesik), ("Ayşe", "1500"))
        self.assertEqual(instagram_cok_satir_birlestir("Ayşe\naldım"), "Ayşe aldım")
        self.assertEqual(instagram_cok_satir_birlestir("Ayşe\nçok güzel"), "Ayşe")

    def test_bot_basarisizken_havuz_anahtari_durur(self):
        from canli_bot import spiker_pey_kapisi
        from moduller.sosyal_uyelik_kilidi import tekil_pey

        with tempfile.TemporaryDirectory() as klasor:
            eski = tekil_pey._KLASOR
            tekil_pey._KLASOR = klasor
            try:
                self.assertFalse(spiker_pey_kapisi("instagram", "ali", "beş bin", _Yanit(401, {"success": False})))
                self.assertFalse(spiker_pey_kapisi("instagram", "veli", "500", _Yanit(200, {"success": False})))
                self.assertEqual(os.listdir(klasor), [])
                self.assertFalse(tekil_pey.pey_tekrari_mi("instagram", "ali", "beş bin"))
                spiker_pey_kapisi("instagram", "ali", "500 lira", _Yanit(200, {"success": True, "tip": "pey"}))
                self.assertFalse(tekil_pey.pey_tekrari_mi("instagram", "ali", "500 lira"))
                self.assertTrue(tekil_pey.pey_tekrari_mi("spiker", "ali", "500 lira"))
            finally:
                tekil_pey._KLASOR = eski

    def test_proxyfix(self):
        from werkzeug.middleware.proxy_fix import ProxyFix
        from moduller.cekirdek import app

        self.assertIsInstance(app.wsgi_app, ProxyFix)
        self.assertEqual(app.wsgi_app.x_for, 1)
        self.assertEqual(app.wsgi_app.x_proto, 1)
        self.assertEqual(app.wsgi_app.x_host, 1)


if __name__ == "__main__":
    unittest.main()

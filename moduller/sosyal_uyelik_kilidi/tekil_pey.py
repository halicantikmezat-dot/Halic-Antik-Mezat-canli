"""Özel oda yorum tekilleştirme ve yalın hemen-al ayrımı.

Veritabanına ve pey motoruna yazmaz. Aynı yorumun havuz ve spiker
kapısından 3 saniye içinde ikinci kez pey olmasını engeller.
"""

import hashlib
import os
import re
import time

_TR_HARF = str.maketrans({
    "İ": "i",
    "I": "ı",
    "Ş": "ş",
    "Ğ": "ğ",
    "Ü": "ü",
    "Ö": "ö",
    "Ç": "ç",
})
_SON_ISARET = ".,!?"
_TUTAR_RE = re.compile(r"(?<!\d)\d{2,7}(?!\d)")
_YAZILI_BIN = re.compile(
    r"(?:^|\s)(?:\d+(?:\s+bu[cç]uk)?\s*bin\b|"
    r"(?:bir|iki|üç|uc|dört|dort|beş|bes|altı|alti|yedi|sekiz|dokuz|"
    r"on|yirmi|otuz|kırk|kirk|elli|altmış|altmis|yetmiş|yetmis|seksen|doksan|"
    r"yüz|yuz)(?:\s+bu[cç]uk)?\s+bin\b)"
)
_YALIN_ALIM = {
    "hemen al",
    "hemenal",
    "aldım",
    "aldim",
    "aldık",
    "aldik",
    "benim",
    "ürün benim",
    "urun benim",
    "mal benim",
}
_PENCERE_SN = 3.0
_KLASOR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "instance",
    "pey_tekil",
)


def turkce_kucuk(ham):
    metin = str(ham or "").replace("\u0307", "")
    return metin.translate(_TR_HARF).casefold()


def ascii_kucuk(ham):
    """İngilizce I, Türkçe İ ve ı hepsi i olur. ISMAIL ile ismail aynı katlanır."""
    metin = str(ham or "").replace("\u0307", "")
    metin = metin.replace("İ", "i").replace("I", "i").replace("ı", "i")
    return metin.casefold()


def acik_tutar_var(metin):
    """Rakamlı pey, tek haneli binlik ve yazılı bin. '5 bin' ile 'beş bin' tutardır."""
    ham = turkce_kucuk(metin)
    if _TUTAR_RE.search(ham):
        return True
    return _YAZILI_BIN.search(ham) is not None


def yalin_metin(ham):
    metin = turkce_kucuk(ham)
    metin = " ".join(metin.split()).strip(_SON_ISARET).strip()
    return metin


def yalin_alim_mi(metin):
    """Tutar varsa hemen al değildir. 'benim' yalnızca tam cümlede sayılır."""
    if acik_tutar_var(metin):
        return False
    return yalin_metin(metin) in _YALIN_ALIM


def _parca(ham, sinir):
    metin = turkce_kucuk(ham).replace("\u200b", "").replace("\ufeff", "").strip()
    metin = metin.lstrip("@").strip()
    metin = " ".join(metin.split()).strip(_SON_ISARET).strip()
    return metin[:sinir]


def pey_tekrari_mi(platform, kullanici, mesaj, pencere=_PENCERE_SN):
    """True ise bu anahtar pencerede zaten pey yazma hakkını aldı."""
    govde = "\n".join((
        _parca(platform, 40),
        _parca(kullanici, 80),
        _parca(mesaj, 500),
    ))
    if not govde.strip():
        return False
    ozet = hashlib.sha1(govde.encode("utf-8")).hexdigest()
    try:
        os.makedirs(_KLASOR, exist_ok=True)
        yol = os.path.join(_KLASOR, ozet)
        simdi = time.time()
        try:
            fd = os.open(yol, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                yas = simdi - os.path.getmtime(yol)
            except OSError:
                return True
            if yas < float(pencere):
                return True
            try:
                os.remove(yol)
            except OSError:
                return True
            try:
                fd = os.open(yol, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                return True
        try:
            os.write(fd, str(simdi).encode("ascii"))
        finally:
            os.close(fd)
        return False
    except Exception:
        return False

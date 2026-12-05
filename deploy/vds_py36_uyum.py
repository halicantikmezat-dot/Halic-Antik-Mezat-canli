"""Python 3.6 uyum yamasi (yalnızca VDS başlatıcısı `deploy/vds_baslat.py` içindir).

`moduller/yayin_koprusu/vds_aktarici.py` Python 3.7+ ile eklenen `http.server.ThreadingHTTPServer` sınıfını
içe aktarır. CentOS/RHEL 7-8 gibi Python 3.6.8 kullanan VDS'lerde bu içe aktarma
"ImportError: cannot import name 'ThreadingHTTPServer'" ile servisi çökertir.

Bu modül, sınıf yoksa 3.7+ ile birebir aynı tanımı (`ThreadingMixIn` + `HTTPServer`, `daemon_threads=True`)
`http.server` içine ekler. Uygulama kodu değişmez; Python 3.7+ üzerinde hiçbir şey yapmaz.

Ayrıca Python 3.6'da (PEP 538/540 yok) LANG ayarsız/C yerelinde stdout/stderr ASCII olur ve
Türkçe karakterli `print` çağrıları `UnicodeEncodeError` ile süreci düşürür; bu durumda akışlar UTF-8'e alınır.
"""
import http.server
import io
import socketserver
import sys

if not hasattr(http.server, "ThreadingHTTPServer"):

    class ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
        daemon_threads = True

    ThreadingHTTPServer.__module__ = "http.server"
    http.server.ThreadingHTTPServer = ThreadingHTTPServer


def _utf8_zorla(ad):
    akim = getattr(sys, ad, None)
    if akim is None:
        return
    kodlama = (getattr(akim, "encoding", "") or "").lower().replace("-", "").replace("_", "")
    if kodlama == "utf8":
        return
    tampon = getattr(akim, "buffer", None)
    if tampon is None:
        return
    try:
        akim.flush()
    except Exception:
        pass
    # Eski akış sys.__stdout__/__stderr__ üzerinden canlı kalır; tampon kapanmaz.
    setattr(
        sys,
        ad,
        io.TextIOWrapper(tampon, encoding="utf-8", errors="replace", line_buffering=True, write_through=True),
    )


if sys.version_info < (3, 7):
    _utf8_zorla("stdout")
    _utf8_zorla("stderr")

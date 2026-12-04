"""Sosyal üyelik kilidi.

Canlı pey, sayaç ve mevcut tabloların sütunları burada değiştirilmez.
Yeni sütunlar yalnızca `ADD COLUMN IF NOT EXISTS ... DEFAULT NULL` ile eklenir.
Şalter kapanınca dinleyici, bu modüle hiç sormadan eski akışına döner.
"""

from moduller.sosyal_uyelik_kilidi.rotalar import bp


def bagla(app):
    """Blueprint'i kaydeder, şalteri yükler ve şemayı arka planda hazırlar."""
    if bp.name not in app.blueprints:
        app.register_blueprint(bp)
    try:
        from moduller.sosyal_uyelik_kilidi.depo import arka_planda_hazirla

        arka_planda_hazirla(app)
    except Exception as hata:
        print(f"[SOSYAL UYELIK] baslangic atlandi: {hata}", flush=True)
    return app


__all__ = ["bagla", "bp"]

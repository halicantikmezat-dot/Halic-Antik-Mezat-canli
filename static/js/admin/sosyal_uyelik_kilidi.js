(function () {
    function kacis(deger) {
        return String(deger == null ? "" : deger)
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;");
    }

    var PLATFORM = [
        ["tiktok", "tiktok_nik", "TikTok", "TT", "#111827", "#ffffff"],
        ["instagram", "instagram_nik", "Instagram", "IG", "#be185d", "#ffffff"],
        ["youtube", "youtube_nik", "YouTube", "YT", "#b91c1c", "#ffffff"],
        ["facebook", "facebook_nik", "Facebook", "FB", "#1d4ed8", "#ffffff"],
        ["kick", "kick_nik", "Kick", "KK", "#166534", "#dcfce7"]
    ];
    var acikUyeId = 0;

    function durumYaz(metin) {
        var kutu = document.getElementById("sosyalUyelikYonetimDurum");
        if (kutu) kutu.textContent = metin || "";
    }

    window.sosyalRozetHtml = function (kaynak, silinebilir, uyeId) {
        var veri = kaynak || {};
        return PLATFORM.map(function (satir) {
            var nik = String(veri[satir[1]] || "").trim();
            if (!nik) return "";
            var stil = "background:" + satir[4] + ";color:" + satir[5] + ";";
            if (silinebilir) {
                return '<button type="button" class="sosyal-rozet sosyal-rozet-sil" data-uye="' + Number(uyeId)
                    + '" data-platform="' + satir[0] + '" title="@' + kacis(nik) + ' kaldır" style="' + stil + '">'
                    + satir[3] + " ×</button>";
            }
            return '<span class="sosyal-rozet" title="@' + kacis(nik) + '" style="' + stil + '">' + satir[3] + "</span>";
        }).join("");
    };

    function jsonIste(adres, secenek) {
        return fetch(adres, secenek || { credentials: "same-origin", cache: "no-store", headers: { "Accept": "application/json" } })
            .then(function (yanit) {
                var tur = (yanit.headers && yanit.headers.get("content-type")) || "";
                if (tur.indexOf("application/json") === -1) throw new Error("Oturum gerekli.");
                return yanit.json().then(function (veri) {
                    if (!yanit.ok || (veri && veri.success === false)) throw new Error((veri && veri.mesaj) || "İşlem tamamlanamadı.");
                    return veri;
                });
            });
    }

    function uyeSecenekleri(uyeler) {
        var html = uyeler.map(function (uye) {
            return '<option value="' + Number(uye.id) + '">' + kacis(uye.gorunen || uye.ad_soyad) + "</option>";
        }).join("");
        ["sosyalUyelikUyeSec", "sosyalUyelikAktarHedef"].forEach(function (id) {
            var kutu = document.getElementById(id);
            if (kutu) kutu.innerHTML = html || '<option value="">Üye yok</option>';
        });
    }

    function uyeListesi(uyeler) {
        var kutu = document.getElementById("sosyalUyelikUyeListe");
        if (!kutu) return;
        if (!uyeler.length) {
            kutu.textContent = "Kayıtlı üye yok.";
            return;
        }
        kutu.innerHTML = uyeler.map(function (uye) {
            var rozet = window.sosyalRozetHtml(uye, true, uye.id);
            return '<div class="item-row"><span><b>' + kacis(uye.gorunen || uye.ad_soyad) + "</b> "
                + (rozet ? '<span class="sosyal-uye-rozetler">' + rozet + "</span>" : "")
                + "<br><small>" + kacis(uye.telefon || "") + "</small></span></div>";
        }).join("");
    }

    function denemeler(satirlar, uyeler) {
        var kutu = document.getElementById("sosyalUyelikDenemeler");
        if (!kutu) return;
        if (!satirlar.length) {
            kutu.innerHTML = '<div style="color:#94a3b8; font-size:12px;">Kayıtsız pey denemesi yok.</div>';
            return;
        }
        var secenek = uyeler.map(function (uye) {
            return '<option value="' + Number(uye.id) + '">' + kacis(uye.gorunen || uye.ad_soyad) + "</option>";
        }).join("");
        kutu.innerHTML = '<table><thead><tr><th>Zaman</th><th>Platform</th><th>Nik</th><th>Mesaj</th><th></th></tr></thead><tbody>'
            + satirlar.map(function (satir) {
                var bag = satir.baglandi_mi
                    ? "Bağlandı"
                    : '<select class="sosyal-uyelik-hedef" style="margin:0; max-width:180px;">' + secenek + '</select> '
                        + '<button type="button" class="btn btn-green btn-sm sosyal-uyelik-bagla" data-id="' + Number(satir.id) + '">Müşteriye Bağla</button>';
                return "<tr><td>" + kacis(satir.olusturma) + "</td><td>" + kacis(satir.platform) + "</td><td>"
                    + kacis(satir.nik) + "</td><td>" + kacis(satir.mesaj) + "</td><td>" + bag + "</td></tr>";
            }).join("")
            + "</tbody></table>";
    }

    var sonUyeler = [];

    function yenile() {
        return jsonIste("/admin/sosyal-uyelik/uyeler").then(function (veri) {
            sonUyeler = veri.uyeler || [];
            uyeSecenekleri(sonUyeler);
            uyeListesi(sonUyeler);
            return jsonIste("/admin/sosyal-uyelik/denemeler");
        }).then(function (veri) {
            denemeler((veri && veri.denemeler) || [], sonUyeler);
        }).catch(function (hata) {
            durumYaz(hata.message || "Liste alınamadı.");
        });
    }

    function salteriYukle() {
        var kutu = document.getElementById("sosyalUyelikKilitAktif");
        if (!kutu) return;
        jsonIste("/admin/sosyal-uyelik/durum").then(function (veri) {
            kutu.checked = !!veri.aktif;
        }).catch(function () {});
        kutu.addEventListener("change", function () {
            jsonIste("/admin/sosyal-uyelik/anahtar", {
                method: "POST",
                credentials: "same-origin",
                headers: { "Content-Type": "application/json", "Accept": "application/json" },
                body: JSON.stringify({ aktif: kutu.checked, sosyal_uyelik_kilidi_aktif: kutu.checked })
            }).then(function (veri) {
                var yazi = document.getElementById("sosyalUyelikSalterDurum");
                if (yazi) yazi.textContent = veri.mesaj || (veri.aktif ? "Kilit açık." : "Kilit kapalı.");
            }).catch(function (hata) {
                kutu.checked = !kutu.checked;
                var yazi = document.getElementById("sosyalUyelikSalterDurum");
                if (yazi) yazi.textContent = hata.message || "Şalter kaydedilemedi.";
            });
        });
    }

    var yeni = document.getElementById("sosyalUyelikYeniKod");
    if (yeni) yeni.addEventListener("click", function () {
        var secim = document.getElementById("sosyalUyelikUyeSec");
        jsonIste("/admin/sosyal-uyelik/yeni-kod", {
            method: "POST",
            credentials: "same-origin",
            headers: { "Content-Type": "application/json", "Accept": "application/json" },
            body: JSON.stringify({ uye_id: secim ? secim.value : "" })
        }).then(function (veri) {
            durumYaz(veri.mesaj + " " + (veri.gorunen || ""));
            yenile();
        }).catch(function (hata) { durumYaz(hata.message); });
    });

    var aktar = document.getElementById("sosyalUyelikAktar");
    if (aktar) aktar.addEventListener("click", function () {
        var kod = document.getElementById("sosyalUyelikAktarKod");
        var hedef = document.getElementById("sosyalUyelikAktarHedef");
        jsonIste("/admin/sosyal-uyelik/aktar", {
            method: "POST",
            credentials: "same-origin",
            headers: { "Content-Type": "application/json", "Accept": "application/json" },
            body: JSON.stringify({ kod: kod ? kod.value : "", hedef_uye_id: hedef ? hedef.value : "" })
        }).then(function (veri) {
            durumYaz(veri.mesaj || "Kod aktarıldı.");
            yenile();
        }).catch(function (hata) { durumYaz(hata.message); });
    });

    document.addEventListener("click", function (olay) {
        var dugme = olay.target && olay.target.closest ? olay.target.closest(".sosyal-uyelik-bagla") : null;
        if (!dugme) return;
        var satir = dugme.parentNode;
        var secim = satir ? satir.querySelector(".sosyal-uyelik-hedef") : null;
        jsonIste("/admin/sosyal-uyelik/deneme-bagla", {
            method: "POST",
            credentials: "same-origin",
            headers: { "Content-Type": "application/json", "Accept": "application/json" },
            body: JSON.stringify({ deneme_id: dugme.getAttribute("data-id"), uye_id: secim ? secim.value : "" })
        }).then(function (veri) {
            durumYaz(veri.mesaj || "Müşteriye bağlandı.");
            yenile();
        }).catch(function (hata) { durumYaz(hata.message); });
    });

    function puanTablosunuYenile() {
        if (typeof veriCekAdmin === "function") veriCekAdmin(true);
    }

    window.musteriBaglantiYeniKod = function (uyeId) {
        jsonIste("/admin/sosyal-uyelik/yeni-kod", {
            method: "POST",
            credentials: "same-origin",
            headers: { "Content-Type": "application/json", "Accept": "application/json" },
            body: JSON.stringify({ uye_id: uyeId })
        }).then(function (veri) {
            durumYaz((veri.mesaj || "Yeni kod üretildi.") + " " + (veri.gorunen || ""));
            yenile();
            puanTablosunuYenile();
        }).catch(function (hata) { durumYaz(hata.message); });
    };

    window.musteriBaglantiKodAktar = function (uyeId) {
        jsonIste("/admin/sosyal-uyelik/uyeler").then(function (veri) {
            var uyeler = veri.uyeler || [];
            var kaynak = null;
            uyeler.forEach(function (uye) {
                if (Number(uye.id) === Number(uyeId)) kaynak = uye;
            });
            if (!kaynak || !kaynak.baglanti_kodu) {
                durumYaz("Bu üyede aktarılacak kod yok.");
                return;
            }
            var eski = document.getElementById("baglantiKodAktarPerde");
            if (eski) eski.remove();
            var hedefler = uyeler.filter(function (uye) { return Number(uye.id) !== Number(uyeId); });
            var perde = document.createElement("div");
            perde.id = "baglantiKodAktarPerde";
            perde.style.cssText = "position:fixed;inset:0;background:rgba(0,0,0,.55);z-index:9999;display:flex;align-items:center;justify-content:center;padding:16px;";
            var kutu = document.createElement("div");
            kutu.style.cssText = "background:#0f172a;color:#e2e8f0;padding:16px;border-radius:10px;width:min(420px,100%);";
            kutu.innerHTML = "<div style='font-weight:700;margin-bottom:8px;'>" + kacis(kaynak.gorunen || kaynak.ad_soyad) + " kodunu aktar</div>"
                + "<select id='baglantiKodAktarHedef' style='width:100%;margin:0 0 10px;'>"
                + (hedefler.length
                    ? hedefler.map(function (uye) {
                        return "<option value='" + Number(uye.id) + "'>" + kacis(uye.gorunen || uye.ad_soyad) + "</option>";
                    }).join("")
                    : "<option value=''>Başka üye yok</option>")
                + "</select>"
                + "<div style='display:flex;gap:6px;'><button type='button' id='baglantiKodAktarOnay' class='btn btn-green btn-sm'>Aktar</button><button type='button' id='baglantiKodAktarVazgec' class='btn btn-red btn-sm'>Vazgeç</button></div>";
            perde.appendChild(kutu);
            document.body.appendChild(perde);
            document.getElementById("baglantiKodAktarVazgec").addEventListener("click", function () { perde.remove(); });
            document.getElementById("baglantiKodAktarOnay").addEventListener("click", function () {
                var hedef = document.getElementById("baglantiKodAktarHedef");
                jsonIste("/admin/sosyal-uyelik/aktar", {
                    method: "POST",
                    credentials: "same-origin",
                    headers: { "Content-Type": "application/json", "Accept": "application/json" },
                    body: JSON.stringify({ kod: kaynak.baglanti_kodu, hedef_uye_id: hedef ? hedef.value : "" })
                }).then(function (sonuc) {
                    perde.remove();
                    durumYaz(sonuc.mesaj || "Kod aktarıldı.");
                    yenile();
                    puanTablosunuYenile();
                }).catch(function (hata) { durumYaz(hata.message); });
            });
        }).catch(function (hata) { durumYaz(hata.message); });
    };

    function hesapDurum(metin, renk) {
        var kutu = document.getElementById("sosyalHesapDurum");
        if (!kutu) return;
        kutu.textContent = metin || "";
        kutu.style.color = renk || "#94a3b8";
    }

    function profilSlotlari(profil) {
        var harita = {};
        ((profil && profil.platformlar) || []).forEach(function (slot) { harita[slot.platform] = slot; });
        return PLATFORM.map(function (satir) {
            var slot = harita[satir[0]] || {};
            var nik = slot.nik || "";
            var rozet = nik
                ? '<span style="color:#4ade80; font-weight:800;">Bağlı: @' + kacis(nik) + "</span>"
                : '<span style="color:#94a3b8;">Boş</span>';
            return '<div class="sosyal-admin-slot" style="border:1px solid #1e293b; border-radius:8px; padding:8px;">'
                + '<div style="display:flex; justify-content:space-between; gap:8px; margin-bottom:6px;"><b>'
                + satir[2] + "</b>" + rozet + "</div>"
                + '<div style="display:flex; flex-wrap:wrap; gap:6px;">'
                + '<input type="text" class="sosyal-admin-nik" data-platform="' + satir[0] + '" maxlength="80" placeholder="@kullanici_adi" value="'
                + (nik ? "@" + kacis(nik) : "") + '" style="margin:0; flex:1; min-width:140px;">'
                + '<button type="button" class="btn btn-green btn-sm sosyal-admin-kaydet" data-platform="' + satir[0] + '">Kaydet / Güncelle</button>'
                + (nik ? '<button type="button" class="btn btn-red btn-sm sosyal-admin-sil" data-platform="' + satir[0] + '">Sil</button>' : "")
                + "</div></div>";
        }).join("");
    }

    function hesapPerdesi(acik) {
        var perde = document.getElementById("sosyalHesapPerde");
        if (perde) perde.style.display = acik ? "flex" : "none";
    }

    function hesaplariCiz(profil) {
        var baslik = document.getElementById("sosyalHesapBaslik");
        var slotlar = document.getElementById("sosyalHesapSlotlar");
        if (baslik) baslik.textContent = (profil && (profil.gorunen || profil.ad_soyad)) || "Sosyal Hesaplar";
        if (slotlar) slotlar.innerHTML = profilSlotlari(profil);
    }

    function uyeProfili(uyeId) {
        return jsonIste("/admin/sosyal-uyelik/uyeler").then(function (veri) {
            var bulunan = null;
            (veri.uyeler || []).forEach(function (uye) {
                if (Number(uye.id) === Number(uyeId)) bulunan = uye;
            });
            if (!bulunan) throw new Error("Üye bulunamadı.");
            return {
                ad_soyad: bulunan.ad_soyad,
                gorunen: bulunan.gorunen,
                platformlar: PLATFORM.map(function (satir) {
                    return { platform: satir[0], ad: satir[2], nik: bulunan[satir[1]] || "", bagli: !!bulunan[satir[1]] };
                })
            };
        });
    }

    window.sosyalHesaplariAc = function (uyeId) {
        acikUyeId = Number(uyeId) || 0;
        hesapDurum("Yükleniyor...", "#94a3b8");
        hesapPerdesi(true);
        uyeProfili(acikUyeId).then(function (profil) {
            hesaplariCiz(profil);
            hesapDurum("", "#94a3b8");
        }).catch(function (hata) {
            hesapDurum(hata.message || "Üye okunamadı.", "#fca5a5");
        });
    };

    function nikIsle(uyeId, adres, platform, nik) {
        var govde = { uye_id: uyeId, platform: platform };
        if (nik !== undefined) govde.nik = nik;
        return jsonIste(adres, {
            method: "POST",
            credentials: "same-origin",
            headers: { "Content-Type": "application/json", "Accept": "application/json" },
            body: JSON.stringify(govde)
        });
    }

    document.addEventListener("click", function (olay) {
        var hedef = olay.target && olay.target.closest ? olay.target : null;
        if (!hedef || !hedef.closest) return;
        var silRozet = hedef.closest(".sosyal-rozet-sil");
        if (silRozet) {
            olay.preventDefault();
            nikIsle(silRozet.getAttribute("data-uye"), "/admin/sosyal-uyelik/nik-sil", silRozet.getAttribute("data-platform")).then(function (veri) {
                durumYaz(veri.mesaj || "Sosyal hesap kaldırıldı.");
                if (acikUyeId && Number(silRozet.getAttribute("data-uye")) === acikUyeId && veri.profil) hesaplariCiz(veri.profil);
                yenile();
                puanTablosunuYenile();
            }).catch(function (hata) { durumYaz(hata.message); });
            return;
        }
        var kaydet = hedef.closest(".sosyal-admin-kaydet");
        var sil = hedef.closest(".sosyal-admin-sil");
        if (!kaydet && !sil) return;
        var dugme = kaydet || sil;
        var platform = dugme.getAttribute("data-platform");
        var kutu = dugme.closest(".sosyal-admin-slot");
        var girdi = kutu ? kutu.querySelector(".sosyal-admin-nik") : null;
        var istek = kaydet
            ? nikIsle(acikUyeId, "/admin/sosyal-uyelik/nik-kaydet", platform, girdi ? girdi.value : "")
            : nikIsle(acikUyeId, "/admin/sosyal-uyelik/nik-sil", platform);
        istek.then(function (veri) {
            hesapDurum(veri.mesaj || "Kaydedildi.", "#86efac");
            durumYaz(veri.mesaj || "Kaydedildi.");
            if (veri.profil) hesaplariCiz(veri.profil);
            yenile();
            puanTablosunuYenile();
        }).catch(function (hata) { hesapDurum(hata.message || "İşlem yapılamadı.", "#fca5a5"); });
    });

    var hesapKapat = document.getElementById("sosyalHesapKapat");
    if (hesapKapat) hesapKapat.addEventListener("click", function () {
        acikUyeId = 0;
        hesapPerdesi(false);
    });

    salteriYukle();
    if (document.getElementById("sosyalUyelikYonetim")) yenile();
})();

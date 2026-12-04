(function () {
    function kacis(deger) {
        return String(deger == null ? "" : deger)
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;");
    }

    function durumYaz(metin) {
        var kutu = document.getElementById("sosyalUyelikYonetimDurum");
        if (kutu) kutu.textContent = metin || "";
    }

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
            var slot = ["tiktok_nik", "instagram_nik", "youtube_nik", "facebook_nik", "kick_nik"].filter(function (ad) {
                return uye[ad];
            }).map(function (ad) { return ad.replace("_nik", "") + " @" + uye[ad]; }).join(" · ");
            return '<div class="item-row"><span><b>' + kacis(uye.gorunen || uye.ad_soyad) + "</b><br><small>"
                + kacis(uye.telefon || "") + (slot ? (" · " + kacis(slot)) : "") + "</small></span></div>";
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

    salteriYukle();
    if (document.getElementById("sosyalUyelikYonetim")) yenile();
})();

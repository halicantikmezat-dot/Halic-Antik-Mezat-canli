(function () {
    function kacis(deger) {
        return String(deger == null ? "" : deger)
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;");
    }

    function kopyala(metin, durum) {
        var bitti = function () { if (durum) durum.textContent = "Kopyalandı: " + metin; };
        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(metin).then(bitti).catch(function () {
                window.prompt("Bağlantı kodu", metin);
                bitti();
            });
            return;
        }
        window.prompt("Bağlantı kodu", metin);
        bitti();
    }

    function platformHtml(paket, sifirla) {
        var satirlar = (paket && paket.platformlar) || [];
        if (!satirlar.length) return "";
        return satirlar.map(function (slot) {
            var durum = slot.bagli ? ("bağlı: @" + kacis(slot.nik)) : "bağlı değil";
            var dugme = "";
            if (sifirla && slot.bagli) {
                dugme = ' <button type="button" data-platform="' + kacis(slot.platform) + '" class="sosyal-uyelik-sifirla" style="margin-left:6px;">Sıfırla</button>';
            }
            return "<div>" + kacis(slot.ad) + ": " + durum + dugme + "</div>";
        }).join("");
    }

    function durumYaz(metin, renk) {
        var kutu = document.getElementById("sosyalUyelikDurum");
        if (!kutu) return;
        kutu.textContent = metin || "";
        kutu.style.color = renk || "#cbd5e1";
    }

    function slotHtml(paket) {
        var satirlar = (paket && paket.platformlar) || [];
        return satirlar.map(function (slot) {
            var rozet = slot.bagli
                ? '<span style="color:#4ade80; font-weight:800;">Bağlı: @' + kacis(slot.nik) + "</span>"
                : '<span style="color:#94a3b8;">Bağlı değil</span>';
            var kaldir = slot.bagli
                ? '<button type="button" data-platform="' + kacis(slot.platform) + '" class="sosyal-uyelik-sifirla btn-bid" style="width:auto; background:#7f1d1d; color:#fff; padding:8px 10px;">Bağlantıyı Kaldır / Sıfırla</button>'
                : "";
            return '<div class="sosyal-slot" style="border:1px solid #1e293b; border-radius:8px; padding:8px;">'
                + '<div style="display:flex; justify-content:space-between; gap:8px; font-size:13px; color:#e2e8f0; margin-bottom:6px;"><b>'
                + kacis(slot.ad) + "</b>" + rozet + "</div>"
                + '<input type="text" class="sosyal-uyelik-nik" data-platform="' + kacis(slot.platform) + '" maxlength="80" placeholder="@kullanici_adi" value="'
                + (slot.bagli ? "@" + kacis(slot.nik) : "") + '" style="width:100%; margin:0 0 6px;">'
                + '<div style="display:flex; flex-wrap:wrap; gap:6px;">'
                + '<button type="button" data-platform="' + kacis(slot.platform) + '" class="sosyal-uyelik-kaydet btn-bid" style="width:auto; padding:8px 10px;">Kaydet / Güncelle</button>'
                + kaldir + "</div></div>";
        }).join("");
    }

    function profiliCiz(paket) {
        var kod = document.getElementById("sosyalUyelikKodSatir");
        var platformlar = document.getElementById("sosyalUyelikPlatformlar");
        if (!kod) return;
        kod.textContent = paket && paket.gorunen ? paket.gorunen : "—";
        if (platformlar) platformlar.innerHTML = slotHtml(paket);
        var kopya = document.getElementById("sosyalUyelikKopya");
        if (kopya) kopya.onclick = function () {
            if (!paket || !paket.gorunen) return;
            kopyala(paket.gorunen, { set textContent(_yazi) { durumYaz("Kopyalandı.", "#86efac"); } });
        };
    }

    function koduYukle() {
        return fetch("/api/uyelik-baglanti", { credentials: "same-origin", cache: "no-store", headers: { "Accept": "application/json" } })
            .then(function (yanit) { return yanit.json().then(function (veri) { return { yanit: yanit, veri: veri }; }); })
            .then(function (paket) {
                if (!paket.yanit.ok || !paket.veri || !paket.veri.success) return null;
                profiliCiz(paket.veri);
                return paket.veri;
            })
            .catch(function () { return null; });
    }

    function kayitEkraniniAc(paket) {
        var modal = document.getElementById("sosyalUyelikKodModal");
        if (!modal || !paket || !paket.gorunen) return;
        var kod = document.getElementById("sosyalUyelikKayitKod");
        var platformlar = document.getElementById("sosyalUyelikKayitPlatformlar");
        if (kod) kod.textContent = paket.gorunen;
        if (platformlar) platformlar.innerHTML = platformHtml(paket, false);
        var kopya = document.getElementById("sosyalUyelikKayitKopya");
        if (kopya) kopya.onclick = function () { kopyala(paket.gorunen, kod); };
        modal.style.display = "flex";
        sessionStorage.removeItem("halic_baglanti_kodu_goster");
    }

    function yanitOku(yanit) {
        return yanit.json().then(function (veri) {
            return { tamam: yanit.ok && veri && veri.success, veri: veri || {} };
        }).catch(function () {
            return { tamam: false, veri: { mesaj: "Sunucu yanıtı okunamadı." } };
        });
    }

    document.addEventListener("click", function (olay) {
        var kaydet = olay.target && olay.target.closest ? olay.target.closest(".sosyal-uyelik-kaydet") : null;
        if (kaydet) {
            var platform = kaydet.getAttribute("data-platform");
            var kutu = kaydet.closest ? kaydet.closest(".sosyal-slot") : null;
            var girdi = kutu ? kutu.querySelector(".sosyal-uyelik-nik") : null;
            fetch("/api/uyelik-baglanti/kaydet", {
                method: "POST",
                credentials: "same-origin",
                headers: { "Content-Type": "application/json", "Accept": "application/json" },
                body: JSON.stringify({ platform: platform, nik: girdi ? girdi.value : "" })
            }).then(yanitOku).then(function (paket) {
                if (!paket.tamam) {
                    durumYaz((paket.veri && paket.veri.mesaj) || "Kayıt yapılamadı.", "#fca5a5");
                    return;
                }
                durumYaz(paket.veri.mesaj || "Kaydedildi.", "#86efac");
                if (paket.veri.profil) profiliCiz(paket.veri.profil);
            }).catch(function () { durumYaz("Sosyal hesap kaydedilemedi.", "#fca5a5"); });
            return;
        }
        var dugme = olay.target && olay.target.closest ? olay.target.closest(".sosyal-uyelik-sifirla") : null;
        if (!dugme) return;
        var platform = dugme.getAttribute("data-platform");
        if (!platform) return;
        if (!window.confirm("Bu platform bağlantısı kaldırılsın mı?")) return;
        fetch("/api/uyelik-baglanti/sifirla", {
            method: "POST",
            credentials: "same-origin",
            headers: { "Content-Type": "application/json", "Accept": "application/json" },
            body: JSON.stringify({ platform: platform })
        }).then(yanitOku).then(function (paket) {
            if (!paket.tamam) {
                durumYaz((paket.veri && paket.veri.mesaj) || "Bağlantı kaldırılamadı.", "#fca5a5");
                return;
            }
            durumYaz("Platform bağlantısı sıfırlandı.", "#86efac");
            if (paket.veri && paket.veri.profil) profiliCiz(paket.veri.profil);
            else koduYukle();
        }).catch(function () { durumYaz("Bağlantı kaldırılamadı.", "#fca5a5"); });
    });

    var kayitKapat = document.getElementById("sosyalUyelikKayitKapat");
    if (kayitKapat) kayitKapat.onclick = function () {
        var modal = document.getElementById("sosyalUyelikKodModal");
        if (modal) modal.style.display = "none";
    };

    var profil = document.getElementById("profileModal");
    if (profil && window.MutationObserver) {
        new MutationObserver(function () {
            if (profil.style.display === "flex" || profil.style.display === "block") koduYukle();
        }).observe(profil, { attributes: true, attributeFilter: ["style"] });
    }

    function kayitIzle(kutu, anahtar) {
        if (!kutu || !window.MutationObserver) return;
        var onceki = localStorage.getItem(anahtar) || "";
        new MutationObserver(function () {
            var acik = kutu.style.display === "flex" || kutu.style.display === "block";
            if (acik) {
                onceki = localStorage.getItem(anahtar) || "";
                return;
            }
            var simdi = localStorage.getItem(anahtar) || "";
            if (simdi && simdi !== onceki) sessionStorage.setItem("halic_baglanti_kodu_goster", "1");
            onceki = simdi;
        }).observe(kutu, { attributes: true, attributeFilter: ["style"] });
    }

    kayitIzle(document.getElementById("dogrulamaModal"), "halic_antik_dogrulandi");
    kayitIzle(document.getElementById("authRegisterModal"), "giris_yapildi");

    if (sessionStorage.getItem("halic_baglanti_kodu_goster") === "1") {
        koduYukle().then(function (paket) {
            if (paket) kayitEkraniniAc(paket);
            else sessionStorage.removeItem("halic_baglanti_kodu_goster");
        });
    }
})();

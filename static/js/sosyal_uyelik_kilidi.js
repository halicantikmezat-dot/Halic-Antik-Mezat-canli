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

    function profiliCiz(paket) {
        var kod = document.getElementById("sosyalUyelikKodSatir");
        var platformlar = document.getElementById("sosyalUyelikPlatformlar");
        if (!kod) return;
        kod.textContent = paket && paket.gorunen ? paket.gorunen : "—";
        if (platformlar) platformlar.innerHTML = platformHtml(paket, true);
        var kopya = document.getElementById("sosyalUyelikKopya");
        if (kopya) kopya.onclick = function () {
            if (paket && paket.gorunen) kopyala(paket.gorunen, kod);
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

    document.addEventListener("click", function (olay) {
        var dugme = olay.target && olay.target.closest ? olay.target.closest(".sosyal-uyelik-sifirla") : null;
        if (!dugme) return;
        var platform = dugme.getAttribute("data-platform");
        if (!platform) return;
        if (!window.confirm("Bu platform bağlantısı sıfırlansın mı?")) return;
        fetch("/api/uyelik-baglanti/sifirla", {
            method: "POST",
            credentials: "same-origin",
            headers: { "Content-Type": "application/json", "Accept": "application/json" },
            body: JSON.stringify({ platform: platform })
        }).then(function (yanit) { return yanit.json(); }).then(function () {
            koduYukle();
        }).catch(function () {});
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

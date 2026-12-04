(function () {
    var acikButon = null;

    function kacis(deger) {
        return String(deger == null ? "" : deger)
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;");
    }

    function durumYazisi(durum) {
        if (durum === "onayli") return "Onaylı";
        if (durum === "engellendi") return "Banlı";
        return "Bekliyor";
    }

    function menuKapat() {
        var menu = document.getElementById("musteriPuanMenu");
        if (menu) menu.remove();
        if (acikButon) acikButon.classList.remove("acik");
        acikButon = null;
    }

    function menuYerlestir(menu, buton) {
        var kutu = buton.getBoundingClientRect();
        var genislik = menu.offsetWidth;
        var yukseklik = menu.offsetHeight;
        var sol = kutu.right - genislik;
        var ust = kutu.bottom + 6;
        if (sol < 8) sol = 8;
        if (sol + genislik > window.innerWidth - 8) sol = window.innerWidth - genislik - 8;
        if (ust + yukseklik > window.innerHeight - 8) ust = kutu.top - yukseklik - 6;
        if (ust < 8) ust = 8;
        menu.style.left = sol + "px";
        menu.style.top = ust + "px";
    }

    function eylemCalistir(eylem, uyeId) {
        menuKapat();
        if (eylem === "yeni" && typeof musteriBaglantiYeniKod === "function") musteriBaglantiYeniKod(uyeId);
        else if (eylem === "aktar" && typeof musteriBaglantiKodAktar === "function") musteriBaglantiKodAktar(uyeId);
        else if (eylem === "sosyal" && typeof sosyalHesaplariAc === "function") sosyalHesaplariAc(uyeId);
        else if (eylem === "ban" && typeof musteriDurumDegistir === "function") musteriDurumDegistir(uyeId, "engellendi");
        else if (eylem === "kaldir" && typeof musteriDurumDegistir === "function") musteriDurumDegistir(uyeId, "onayli");
        else if (eylem === "sil" && typeof musteriSil === "function") musteriSil(uyeId);
    }

    function menuAc(buton) {
        if (acikButon === buton) {
            menuKapat();
            return;
        }
        menuKapat();
        var uyeId = Number(buton.getAttribute("data-id"));
        var menu = document.createElement("div");
        menu.id = "musteriPuanMenu";
        menu.className = "musteri-puan-menu";
        menu.setAttribute("role", "menu");
        menu.innerHTML = '<div class="musteri-puan-menu-durum">%' + kacis(buton.getAttribute("data-puan"))
            + " • " + kacis(durumYazisi(buton.getAttribute("data-durum"))) + "</div>"
            + '<button type="button" data-eylem="yeni">Yeni Kod Üret</button>'
            + '<button type="button" data-eylem="aktar">Kod Aktar</button>'
            + '<button type="button" data-eylem="sosyal">Sosyal Hesapları Yönet</button>'
            + '<button type="button" data-eylem="ban">Banla</button>'
            + '<button type="button" data-eylem="kaldir">Banı Kaldır</button>'
            + '<button type="button" class="tehlike" data-eylem="sil">Sil</button>';
        document.body.appendChild(menu);
        menuYerlestir(menu, buton);
        acikButon = buton;
        buton.classList.add("acik");
        menu.addEventListener("click", function (olay) {
            var hedef = olay.target && olay.target.closest ? olay.target.closest("button[data-eylem]") : null;
            if (!hedef) return;
            olay.stopPropagation();
            eylemCalistir(hedef.getAttribute("data-eylem"), uyeId);
        });
    }

    window.musteriPuanMenuyuKapat = menuKapat;

    window.musteriPuanBantEkle = function (liste, m) {
        if (!liste || !m) return;
        var kod = String(m.baglanti_kodu || "").trim();
        var rozet = typeof window.sosyalRozetHtml === "function" ? window.sosyalRozetHtml(m.sosyal || {}, false, m.id) : "";
        var bant = document.createElement("div");
        bant.className = "musteri-puan-bant";
        bant.innerHTML = (kod ? '<span class="musteri-puan-kod">' + kacis(kod) + "</span>" : "")
            + '<div class="musteri-puan-orta"><span class="musteri-puan-ad">' + kacis(m.ad || "") + "</span>"
            + (rozet ? '<span class="musteri-puan-rozetler">' + rozet + "</span>" : "")
            + '<span class="musteri-puan-iletisim"><span class="musteri-puan-tel">' + kacis(m.tel || "-") + "</span>"
            + '<span class="musteri-puan-ip">' + kacis(m.ip || "-") + "</span></span></div>"
            + '<button type="button" class="musteri-puan-islem" data-id="' + Number(m.id) + '" data-durum="'
            + kacis(m.durum || "") + '" data-puan="' + kacis(m.puan) + '">İşlemler ▾</button>';
        liste.appendChild(bant);
    };

    document.addEventListener("click", function (olay) {
        var buton = olay.target && olay.target.closest ? olay.target.closest(".musteri-puan-islem") : null;
        if (buton) {
            olay.preventDefault();
            olay.stopPropagation();
            menuAc(buton);
            return;
        }
        if (olay.target && olay.target.closest && olay.target.closest("#musteriPuanMenu")) return;
        menuKapat();
    });

    window.addEventListener("resize", menuKapat);
    document.addEventListener("scroll", function (olay) {
        var hedef = olay.target;
        if (hedef && hedef.id === "musteriPuanTablo") menuKapat();
    }, true);
})();

    function lojistikPencereAc() {
        const pencere = window.open("", "_blank", "width=760,height=920");
        if (!pencere) {
            alert("Yazdırma penceresi açılamadı. Tarayıcının açılır pencerelere izin verdiğinden emin olun.");
            return null;
        }
        pencere.document.open();
        pencere.document.write("<!DOCTYPE html><html><head><meta charset='utf-8'><title>Hazırlanıyor</title></head><body>Hazırlanıyor...</body></html>");
        pencere.document.close();
        return pencere;
    }

    function lojistikSayfaYaz(pencere, html) {
        if (!pencere) return;
        pencere.document.open();
        pencere.document.write(html);
        pencere.document.close();
    }

    function kargoBarkoduYazdir(buton) {
        playClickSound();
        const kod = buton.getAttribute("data-kod");
        const dosya = lojistikDosyalar[kod];
        if (!dosya || !dosya.lojistik) {
            alert("Bu sepet için koli kodu henüz oluşmadı.");
            return;
        }
        const loj = dosya.lojistik;
        const pencere = lojistikPencereAc();
        if (!pencere) return;
        fetch("/admin/lojistik/etiket", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                koli_kodu: loj.koli_kodu,
                alici: dosya.musteri_adi || "",
                telefon: loj.telefon || "",
                adres: loj.adres || "",
                adet: loj.adet || 0
            })
        }).then(function (cevap) {
            return cevap.text();
        }).then(function (sayfa) {
            lojistikSayfaYaz(pencere, sayfa);
        }).catch(function () {
            lojistikSayfaYaz(pencere, "<p>Etiket hazırlanamadı.</p>");
        });
    }

    function kuryeIcmaliYazdir() {
        playClickSound();
        const depo = sevkiyatDeposuOku();
        const bugun = lojistikBugun();
        const harita = {};
        Object.keys(depo).forEach(function (kod) {
            const kayit = depo[kod];
            if (kayit && kayit.gun === bugun && kayit.secili && kayit.koli_kodu) harita[kod] = kayit;
        });
        document.querySelectorAll(".sevkiyat-hazir:checked").forEach(function (kutu) {
            const kod = kutu.getAttribute("data-kod");
            if (kod) harita[kod] = sevkiyatSatiri(kod);
        });
        const koliler = Object.keys(harita).map(function (kod) { return harita[kod]; });
        const pencere = lojistikPencereAc();
        if (!pencere) return;
        fetch("/admin/lojistik/icmal", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ koliler: koliler })
        }).then(function (cevap) {
            return cevap.text();
        }).then(function (sayfa) {
            lojistikSayfaYaz(pencere, sayfa);
        }).catch(function () {
            lojistikSayfaYaz(pencere, "<p>İcmal hazırlanamadı.</p>");
        });
    }

    setInterval(lojistikRozetleriniTazele, 60000);

    function kargoModalAc(urunId) {
        playClickSound();
        const kayit = kargoUrunleri[String(urunId)] || {};
        document.getElementById('kargoUrunId').value = urunId;
        document.getElementById('kargoUrunOzet').textContent = "Lot #" + (kayit.lot || "") + " " + (kayit.ad || "");
        const firma = document.getElementById('kargoFirmasi');
        const bilinen = Array.from(firma.options).some(opt => opt.value === kayit.firma);
        firma.value = bilinen ? kayit.firma : "Yurtiçi Kargo";
        document.getElementById('kargoTakipNo').value = kayit.takip || "";
        const link = document.getElementById('kargoBarkodLink');
        if (kayit.barkod) {
            link.href = kayit.barkod;
            link.style.display = "block";
        } else {
            link.style.display = "none";
            link.href = "#";
        }
        document.getElementById('kargoDurum').textContent = "";
        document.getElementById('kargoModal').style.display = "flex";
    }

    function kargoKaydet() {
        playClickSound();
        const urunId = document.getElementById('kargoUrunId').value;
        const durum = document.getElementById('kargoDurum');
        durum.textContent = "Kaydediliyor...";
        fetch('/admin/kargo-olustur', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                urun_id: urunId,
                kargo_firmasi: document.getElementById('kargoFirmasi').value,
                takip_no: document.getElementById('kargoTakipNo').value
            })
        }).then(r => r.json()).then(data => {
            if (!data.success) {
                durum.textContent = data.mesaj || "Kargo kaydı yapılamadı.";
                return;
            }
            durum.textContent = data.mesaj || "Kargo kaydedildi.";
            const kayit = kargoUrunleri[String(urunId)] || {};
            kayit.firma = data.kargo_firmasi || kayit.firma;
            kayit.takip = data.takip_no || "";
            kayit.barkod = data.kargo_barkod_url || "";
            kargoUrunleri[String(urunId)] = kayit;
            const link = document.getElementById('kargoBarkodLink');
            if (kayit.barkod) {
                link.href = kayit.barkod;
                link.style.display = "block";
            }
            veriCekAdmin();
        }).catch(() => {
            durum.textContent = "Kargo isteği tamamlanamadı.";
        });
    }

    function tekilUrunuIptalEt(urunId, musteriAdi, urunAdiEncoded) {
        playClickSound();
        let urunAdi = decodeURIComponent(urunAdiEncoded);
        if(!confirm(`Sayın ${musteriAdi} dosyasından "${urunAdi}" ürününü çıkarmak ve tekrar satış havuzuna almak istediğinize emin misiniz?`)) return;

        fetch('/tek-urun-iptal-et', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ urun_id: urunId, musteri_adi: musteriAdi })
        })
        .then(r => r.json())
        .then(res => {
            if(res.success) {
                alert(res.mesaj || "Ürün başarıyla iptal edildi.");
                veriCekAdmin();
                adminUrunAra();
            } else alert(res.mesaj || "İptal işlemi başarısız!");
        });
    }

    function musteriDosyasiSil(musteriAdi) {
        playClickSound();
        if(!confirm(`${musteriAdi} isimli müşterinin kazandığı TÜM ürünleri iptal edip satış havuzuna geri almak ve ciroyu sıfırlamak istiyor musunuz?`)) return;
        
        fetch('/musteri-dosya-sil', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ musteri_adi: musteriAdi })
        })
        .then(res => res.json())
        .then(d => {
            if(d.success) {
                alert(d.mesaj || "Müşteri dosyası sıfırlandı.");
                veriCekAdmin();
                adminUrunAra();
            } else alert(d.error || d.mesaj || "Silme başarısız!");
        });
    }

    function excelRaporSil() {
        playClickSound();
        if (!confirm('Kayıtlı Excel raporu silinsin mi?')) return;
        fetch('/excel-rapor-sil', { method: 'POST' }).then(r => r.json()).then(d => alert(d.mesaj || 'Silindi.'));
    }

    function excelRaporSifirla() {
        playClickSound();
        if (!confirm('Excel raporu boş sayfa olarak sıfırlansın mı?')) return;
        fetch('/excel-rapor-sifirla', { method: 'POST' }).then(r => r.json()).then(d => alert(d.mesaj || 'Sıfırlandı.'));
    }

    function excelRaporYukle(input) {
        if (!input.files || !input.files[0]) return;
        const formData = new FormData();
        formData.append('dosya', input.files[0]);
        fetch('/excel-rapor-yukle', { method: 'POST', body: formData })
            .then(r => r.json())
            .then(d => alert(d.mesaj || 'Güncellendi.'));
        input.value = '';
    }

    function xmlMetinKacis(metin) {
        return String(metin == null ? "" : metin).replace(/[&<>"']/g, function (ch) {
            return {"&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;"}[ch];
        });
    }

    function xmlLaboratuvarRaporunuGizle() {
        const kutu = document.getElementById("xmlLaboratuvarRapor");
        if (kutu) kutu.style.display = "none";
    }

    function xmlLaboratuvarRaporunuYaz(data) {
        const kutu = document.getElementById("xmlLaboratuvarRapor");
        const ozet = document.getElementById("xmlLaboratuvarOzet");
        const tablo = document.getElementById("xmlLaboratuvarTablo");
        if (!kutu || !ozet || !tablo) return;
        ozet.textContent = data.mesaj || "";
        const onizleme = data.onizleme || [];
        if (!onizleme.length) {
            tablo.innerHTML = "";
        } else {
            let html = '<table style="width:100%; border-collapse:collapse; font-size:11px; margin-top:8px;">'
                + '<thead><tr><th style="text-align:left; padding:4px;">Ürün</th><th style="text-align:left; padding:4px;">Dükkan</th>'
                + '<th style="text-align:left; padding:4px;">Fiyat</th><th style="text-align:left; padding:4px;">Durum</th></tr></thead><tbody>';
            onizleme.forEach(function (satir) {
                const durum = satir.kayda_uygun ? "aktarılacak" : ("atlanır: " + (satir.neden || "eksik"));
                html += "<tr><td style=\"padding:4px;\">" + xmlMetinKacis(satir.ad) + "</td>"
                    + "<td style=\"padding:4px;\">" + xmlMetinKacis(satir.dukkan_ad || satir.dukkan) + "</td>"
                    + "<td style=\"padding:4px;\">" + xmlMetinKacis(satir.fiyat == null ? "-" : satir.fiyat) + "</td>"
                    + "<td style=\"padding:4px;\">" + xmlMetinKacis(durum) + "</td></tr>";
            });
            html += "</tbody></table>";
            tablo.innerHTML = html;
        }
        kutu.style.display = "block";
    }

    function xmlDukkanGorunenAd(kod) {
        const bilgi = (typeof dukkanlar === "object" && dukkanlar) ? dukkanlar[kod] : null;
        return (bilgi && bilgi.ad) || kod;
    }

    function xmlVarsayilanKurallariYaz(kurallar) {
        const liste = document.getElementById("xmlVarsayilanKuralListesi");
        if (!liste) return;
        const parcalar = (kurallar || []).map(function (kural) {
            return kural.kelime + " = " + xmlDukkanGorunenAd(kural.dukkan);
        });
        liste.textContent = parcalar.length ? ("Yerleşik: " + parcalar.join(" · ")) : "";
    }

    function xmlKuralListesiniYaz(kurallar) {
        const liste = document.getElementById("xmlKuralListesi");
        if (!liste) return;
        liste.innerHTML = "";
        (kurallar || []).forEach(function (kural) {
            const li = document.createElement("li");
            li.style.cssText = "font-size:12px; margin:4px 0; display:flex; gap:8px; align-items:center;";
            const yazi = document.createElement("span");
            yazi.textContent = kural.kelime + " = " + xmlDukkanGorunenAd(kural.dukkan);
            const sil = document.createElement("button");
            sil.type = "button";
            sil.className = "btn btn-red btn-sm";
            sil.textContent = "Sil";
            sil.onclick = function () { xmlKuralSil(kural.kelime); };
            li.appendChild(yazi);
            li.appendChild(sil);
            liste.appendChild(li);
        });
    }

    function laboratuvarKurallariniGetir() {
        fetch("/api/xml-laboratuvar-kurallar")
            .then(function (r) { return r.json(); })
            .then(function (data) {
                if (data && data.success) {
                    xmlKuralListesiniYaz(data.kurallar || []);
                    xmlVarsayilanKurallariYaz(data.varsayilan || []);
                }
            })
            .catch(function () {});
    }

    function xmlKuralEkle() {
        playClickSound();
        const kelimeAlani = document.getElementById("xmlKuralKelime");
        const dukkanAlani = document.getElementById("xmlKuralDukkan");
        const kelime = (kelimeAlani && kelimeAlani.value || "").trim();
        const dukkan = dukkanAlani ? dukkanAlani.value : "";
        if (!kelime) return alert("Kelime yazın. Örnek: kehribar");
        fetch("/api/xml-laboratuvar-kurallar", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ kelime: kelime, dukkan: dukkan })
        })
        .then(function (r) { return r.json(); })
        .then(function (data) {
            if (!data.success) return alert(data.mesaj || "Kural kaydedilemedi.");
            if (kelimeAlani) kelimeAlani.value = "";
            xmlKuralListesiniYaz(data.kurallar || []);
        })
        .catch(function () { alert("Kural kaydı tamamlanamadı."); });
    }

    function xmlKuralSil(kelime) {
        playClickSound();
        fetch("/api/xml-laboratuvar-kurallar", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ sil: kelime })
        })
        .then(function (r) { return r.json(); })
        .then(function (data) {
            if (data && data.success) xmlKuralListesiniYaz(data.kurallar || []);
            else alert((data && data.mesaj) || "Kural silinemedi.");
        })
        .catch(function () { alert("Kural silme isteği tamamlanamadı."); });
    }

    function xmlToptanciListesiniYaz(kayitlar) {
        const liste = document.getElementById('xmlToptanciListesi');
        if (!liste) return;
        const satirlar = kayitlar || [];
        if (!satirlar.length) {
            liste.innerHTML = '<div style="font-size:12px; color:#94a3b8;">Kayıtlı toptancı XML yok.</div>';
            return;
        }
        liste.innerHTML = satirlar.map(function (k) {
            const id = htmlKacis(k.id || '');
            const aktif = !!k.aktif;
            return '<div style="display:flex; gap:6px; align-items:center; flex-wrap:wrap; margin-top:6px; font-size:12px;">'
                + '<b>' + htmlKacis(k.ad || '') + '</b>'
                + '<span style="color:#94a3b8; word-break:break-all;">' + htmlKacis(k.url || '') + '</span>'
                + '<span style="color:' + (aktif ? '#86efac' : '#fca5a5') + ';">' + (aktif ? 'Aktif' : 'Pasif') + '</span>'
                + '<span style="color:#86efac;">Son senkron: ' + htmlKacis(k.son_senkron || '—') + '</span>'
                + (k.kota_kalan ? '<span style="color:#fde68a;">Bekleme: ' + htmlKacis(k.kota_kalan) + '</span>' : '')
                + (k.son_hata && !k.kota_kalan ? '<span style="color:#fca5a5;">' + htmlKacis(k.son_hata) + '</span>' : '')
                + '<label style="color:#fef08a;">Kâr % <input id="xmlKar-' + id + '" type="number" min="0" step="1" value="' + htmlKacis(k.kar_orani || 0) + '" style="width:70px; margin:0;"></label>'
                + '<button type="button" class="btn btn-yellow btn-sm" onclick="xmlToptanciKarKaydet(\'' + id + '\')">Kârı Kaydet</button>'
                + '<button type="button" class="btn btn-sm" onclick="xmlToptanciDurum(\'' + id + '\', ' + (aktif ? 'false' : 'true') + ')">' + (aktif ? 'Pasifleştir' : 'Aktifleştir') + '</button>'
                + '<button type="button" class="btn btn-blue btn-sm" onclick="xmlToptanciSenkron(\'' + id + '\')">Şimdi Senkronize Et</button>'
                + '<button type="button" class="btn btn-red btn-sm" onclick="xmlToptanciSil(\'' + id + '\')">Sil</button>'
                + '</div>';
        }).join('');
    }

    function xmlToptanciListesiniYukle() {
        fetch('/api/xml-toptancilar')
            .then(r => r.json())
            .then(d => {
                if (!d || !d.success) return;
                xmlToptanciListesiniYaz(d.toptancilar || []);
                const urlInput = document.getElementById('topluUrl');
                if (urlInput && !urlInput.value.trim() && d.url) urlInput.value = d.url;
            })
            .catch(() => {});
    }

    function xmlToptanciIstek(govde) {
        return fetch('/api/xml-toptancilar', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(govde)
        }).then(r => r.json()).then(d => {
            if (!d || !d.success) {
                alert((d && d.mesaj) || 'İşlem yapılamadı.');
                return;
            }
            xmlToptanciListesiniYaz(d.toptancilar || []);
            if (d.mesaj) alert(d.mesaj);
            setTimeout(xmlToptanciListesiniYukle, 8000);
            if (govde && govde.senkron) {
                setTimeout(xmlToptanciListesiniYukle, 30000);
                setTimeout(xmlToptanciListesiniYukle, 90000);
            }
        }).catch(() => alert('Toptancı listesi kaydedilemedi.'));
    }

    function xmlStokSenkronKaydet() {
        playClickSound();
        const urlInput = document.getElementById('topluUrl');
        const adInput = document.getElementById('xmlToptanciAd');
        const url = urlInput ? urlInput.value.trim() : '';
        const ad = adInput ? adInput.value.trim() : '';
        const karInput = document.getElementById('xmlToptanciKar');
        const kar = karInput ? karInput.value : 0;
        if (!url) return alert('Önce canlı XML linkini yazın.');
        xmlToptanciIstek({ url: url, ad: ad, kar_orani: kar });
    }

    function xmlToptanciDurum(id, aktif) {
        playClickSound();
        xmlToptanciIstek({ id: id, aktif: aktif });
    }

    function xmlToptanciKarKaydet(id) {
        playClickSound();
        const alan = document.getElementById('xmlKar-' + id);
        xmlToptanciIstek({ id: id, kar_orani: alan ? alan.value : 0 });
    }

    function xmlToptanciSenkron(id) {
        playClickSound();
        xmlToptanciIstek({ id: id, senkron: true });
    }

    function xmlToptanciSil(id) {
        playClickSound();
        if (!confirm('Bu toptancı XML kaydı silinsin mi?')) return;
        xmlToptanciIstek({ id: id, sil: true });
    }

    function xmlLinkiTemizle() {
        playClickSound();
        fetch('/xml-link-temizle', { method: 'POST' })
            .then(r => r.json())
            .then(d => {
                const urlInput = document.getElementById('topluUrl');
                const durum = document.getElementById('topluDurum');
                if (urlInput) urlInput.value = '';
                if (durum) durum.innerText = d.mesaj || 'XML linki silindi.';
                xmlLaboratuvarRaporunuGizle();
            });
    }

    function topluUrunYukle(e) {
        e.preventDefault();
        playClickSound();
        const dosyaInput = document.getElementById('topluDosya');
        const urlInput = document.getElementById('topluUrl');
        const durum = document.getElementById('topluDurum');

        if (!dosyaInput.files[0] && !urlInput.value.trim()) {
            return alert("Lütfen bir dosya seçin veya canlı XML bağlantı linki girin!");
        }

        const formData = new FormData();
        if (dosyaInput.files[0]) formData.append('dosya', dosyaInput.files[0]);
        else if (urlInput.value.trim()) formData.append('xml_url', urlInput.value.trim());

        durum.innerText = "Taranıyor, veritabanına yazılmıyor...";
        xmlLaboratuvarRaporunuGizle();

        fetch('/toplu-urun-yukle', { method: 'POST', body: formData })
        .then(res => res.json())
        .then(data => {
            durum.innerText = data.mesaj || "";
            if (data.success) {
                xmlLaboratuvarRaporunuYaz(data);
            } else {
                alert("Hata: " + (data.mesaj || "Tarama tamamlanamadı."));
            }
        })
        .catch(function () {
            durum.innerText = "Tarama isteği tamamlanamadı.";
        });
    }

    function xmlDagitimiOnayla() {
        playClickSound();
        if (!confirm("Taranan uygun ürünler işlensin mi? Kendi eklediğiniz aktif ürünlere dokunulmaz. Aynı adlı aktif XML ürünleri güncellenir, satılmış olanlar yeni lot olarak eklenir.")) return;
        const durum = document.getElementById("topluDurum");
        const buton = document.getElementById("xmlOnayButonu");
        if (buton) buton.disabled = true;
        if (durum) durum.innerText = "Dağıtım kaydediliyor...";
        fetch("/api/xml-dagitimi-onayla", { method: "POST" })
        .then(function (r) { return r.json(); })
        .then(function (data) {
            if (durum) durum.innerText = data.mesaj || "";
            alert(data.mesaj || (data.success ? "Aktarıldı." : "Aktarım yapılamadı."));
            if (data.success) {
                const dosyaInput = document.getElementById("topluDosya");
                const urlInput = document.getElementById("topluUrl");
                if (dosyaInput) dosyaInput.value = "";
                if (urlInput) urlInput.value = "";
                xmlLaboratuvarRaporunuGizle();
                kategorileriDoldurAdmin();
                veriCekAdmin();
                adminUrunAra();
                dukkanlariYukleAdmin();
            }
        })
        .catch(function () {
            if (durum) durum.innerText = "Aktarım isteği tamamlanamadı.";
        })
        .finally(function () {
            if (buton) buton.disabled = false;
        });
    }

    function xmlUrunleriniTemizle() {
        playClickSound();
        if (!confirm("XML kaynaklı, satılmamış aktif ürünler çöp kutusuna alınsın mı? Kendi manuel ürünleriniz ve satılmış kayıtlar durur.")) return;
        const durum = document.getElementById("topluDurum");
        if (durum) durum.innerText = "Eski XML ürünleri temizleniyor...";
        fetch("/api/xml-urunleri-temizle", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({})
        })
        .then(function (r) { return r.json(); })
        .then(function (data) {
            const yazi = (data && (data.error || data.mesaj)) || "";
            if (durum) durum.innerText = yazi;
            alert(yazi || (data && data.success ? "Temizlendi." : "Temizlik yapılamadı."));
            if (data.success) {
                veriCekAdmin();
                adminUrunAra();
                dukkanlariYukleAdmin();
            }
        })
        .catch(function () {
            if (durum) durum.innerText = "Temizlik isteği tamamlanamadı.";
        });
    }

    function dukkanKatalogTemizle() {
        playClickSound();
        const kod = typeof seciliDukkan === "string" ? seciliDukkan : "";
        const ad = (typeof dukkanlar !== "undefined" && dukkanlar[kod] && dukkanlar[kod].ad) ? dukkanlar[kod].ad : (kod || "seçili dükkan");
        if (!confirm(ad + " dükkanında vitrinde görünen satılmamış ürünlerin tümü çöp kutusuna alınsın mı? Satılmış kayıtlar ve diğer dükkanlar durur.")) return;
        const durum = document.getElementById("topluDurum");
        if (durum) durum.innerText = ad + " kataloğu temizleniyor...";
        fetch("/api/dukkan-katalog-temizle", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ dukkan_id: kod })
        })
        .then(function (r) { return r.json(); })
        .then(function (data) {
            if (durum) durum.innerText = data.mesaj || "";
            alert(data.mesaj || (data.success ? "Temizlendi." : "Temizlik yapılamadı."));
            if (data.success) {
                veriCekAdmin();
                adminUrunAra();
                dukkanlariYukleAdmin();
            }
        })
        .catch(function () {
            if (durum) durum.innerText = "Dükkan temizliği tamamlanamadı.";
        });
    }

    function onTeklifDuzenleModalAc(otId) {
        playClickSound();
        let ot = tumOnTeklifler.find(x => x.id === otId) || tumOnTeklifler[otId];
        if(!ot) return;
        document.getElementById('edit_ot_id').value = ot.id || otId;
        document.getElementById('edit_ot_musteri').value = ot.musteri_adi;
        document.getElementById('edit_ot_tutar').value = ot.teklif;
        document.getElementById('onTeklifDuzenleModal').style.display = 'flex';
    }

    function onTeklifGuncelleKaydet() {
        playClickSound();
        let id = document.getElementById('edit_ot_id').value;
        let musteri = document.getElementById('edit_ot_musteri').value.trim();
        let teklif = document.getElementById('edit_ot_tutar').value;
        if(!musteri || !teklif) return alert("Lütfen alanları boş bırakmayınız!");

        fetch('/on-teklif-guncelle', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ id: id, musteri_adi: musteri, teklif: teklif })
        })
        .then(res => res.json())
        .then(d => {
            if(d.success) {
                modalKapat('onTeklifDuzenleModal');
                veriCekAdmin();
                adminUrunAra();
            } else alert(d.mesaj || "Güncelleme başarısız.");
        });
    }

    function onTeklifSil(id) {
        playClickSound();
        if(!confirm("Bu ön teklifi silmek istediğinize emin misiniz?")) return;
        fetch('/on-teklif-sil', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ id: id })
        }).then(res => res.json()).then(d => {
            if(d.success) { veriCekAdmin(); adminUrunAra(); }
        });
    }

    function smsGonderDetayli(musteri, tutar, urunlerMetniEncoded) {
        playClickSound();
        let urunler = decodeURIComponent(urunlerMetniEncoded || "");
        fetch('/admin/sms-gonder', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                musteri_adi: musteri,
                tutar: tutar,
                urunler_metni: urunler
            })
        }).then(function (r) { return r.json(); }).then(function (res) {
            alert((res && res.mesaj) || "Bildirim işlendi.");
        }).catch(function () {
            alert("Bildirim servisiyle bağlantı kurulamadı.");
        });
    }

    function sikayetleriGetir() {
        fetch('/sikayet-oneri-listele')
        .then(res => res.json())
        .then(data => {
            let tablo = document.getElementById('sikayetOneriTablo');
            tablo.innerHTML = "";
            if(!data || data.length === 0) {
                tablo.innerHTML = '<tr><td colspan="6" style="text-align:center; color:#94a3b8;">Kayıtlı bildirim bulunmuyor.</td></tr>';
                return;
            }
            data.forEach(k => {
                let tr = document.createElement('tr');
                let badge = k.durum === 'Yeni' ? '<span style="color:#d4af37; font-weight:bold;">Yeni</span>' : (k.durum === 'Düzeltildi' ? '<span style="color:#34d399; font-weight:bold;">Düzeltildi</span>' : '<span style="color:#38bdf8;">İncelendi</span>');
                tr.innerHTML = `
                    <td>${k.tarih}</td>
                    <td><b>${k.musteri_adi}</b></td>
                    <td><span style="color:#38bdf8;">${k.tur}</span></td>
                    <td><b>${k.konu}:</b> ${k.mesaj}</td>
                    <td><small>${ipMaskele(k.ip)}</small></td>
                    <td>
                        ${badge}
                        <button class="btn btn-green btn-sm" style="margin-left:4px;" onclick="itirazDuzeltBildir(${k.id}, '${k.kaynak || "sikayet"}')">✅ Düzelt & Bildir</button>
                        <button class="btn btn-red btn-sm" style="margin-left:2px;" onclick="sikayetSil(${k.id}, '${k.kaynak || "sikayet"}')">Sil</button>
                    </td>
                `;
                tablo.appendChild(tr);
            });
        }).catch(() => {});
    }

    function itirazDuzeltBildir(id, kaynak) {
        playClickSound();
        fetch('/itiraz-duzelt-bildir', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ id: id, kaynak: kaynak || 'sikayet' })
        }).then(res => res.json()).then(d => {
            if(d.success) {
                alert("✅ İtiraz düzeltildi ve müşterinin ekranına anlık bildirim iletildi.");
                sikayetleriGetir();
            }
        });
    }

    function sikayetSil(id, kaynak) {
        playClickSound();
        if(!confirm("Bu itiraz/şikayet kaydını silmek istiyor musunuz?")) return;
        fetch('/sikayet-oneri-sil', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ id: id, kaynak: kaynak || 'sikayet' })
        }).then(res => res.json()).then(d => {
            if(d.success) sikayetleriGetir();
        });
    }

    async function urunYukle(e) {
        e.preventDefault();
        playClickSound();
        try {
            const dosyalar = Array.from(medyaDosyaHavuzu.files || []);
            const medyaUrlleri = [];
            if (dosyalar.length) {
                const imzaYaniti = await fetch('/api/cloudinary-imza', { method: 'POST' });
                const imza = await imzaYaniti.json().catch(() => ({}));
                if (!imzaYaniti.ok || !imza.success || !imza.cloud_name || !imza.signature) {
                    alert(imza.mesaj || "Cloudinary imzası alınamadı.");
                    return;
                }
                for (const dosya of dosyalar) {
                    const yukleme = new FormData();
                    yukleme.append('file', dosya, dosya.name);
                    yukleme.append('api_key', imza.api_key);
                    yukleme.append('timestamp', String(imza.timestamp));
                    yukleme.append('folder', imza.folder || 'halic-antik');
                    yukleme.append('signature', imza.signature);
                    const bulut = await fetch(
                        'https://api.cloudinary.com/v1_1/' + imza.cloud_name + '/auto/upload',
                        { method: 'POST', body: yukleme }
                    );
                    const sonuc = await bulut.json().catch(() => ({}));
                    const adres = String((sonuc && sonuc.secure_url) || '');
                    if (!bulut.ok || adres.indexOf('https://res.cloudinary.com/') !== 0) {
                        const detay = (sonuc && sonuc.error && sonuc.error.message)
                            || sonuc.mesaj
                            || ('HTTP ' + bulut.status);
                        alert('Cloudinary yüklemesi başarısız: ' + detay);
                        return;
                    }
                    medyaUrlleri.push(adres);
                }
            }

            const formData = new FormData();
            formData.append('dukkan', seciliDukkan);
            formData.append('lot', document.getElementById('lot').value);
            formData.append('ad', document.getElementById('ad').value);
            formData.append('tedarikci_id', document.getElementById('tedarikci_id').value);
            formData.append('kategori', document.getElementById('kategori').value);
            formData.append('fiyat', document.getElementById('fiyat').value);
            formData.append('hemen_al_fiyat', document.getElementById('hemen_al_fiyat').value);
            formData.append('tanitim_yazisi', document.getElementById('tanitim_yazisi').value);
            medyaUrlleri.forEach(url => formData.append('medya_urls', url));

            const kayit = await fetch('/urun-ekle', { method: 'POST', body: formData });
            const d = await kayit.json().catch(() => ({}));
            if (d.success) {
                alert(`✅ Ürün başarıyla [${dukkanlar[seciliDukkan] ? dukkanlar[seciliDukkan].ad : seciliDukkan}] dükkanına kaydedildi ve abonelere bildiri gönderildi.`);
                document.getElementById('urunForm').reset();
                document.getElementById('formDukkan').value = seciliDukkan;
                medyaDosyaHavuzu.items.clear();
                medyaArayuzunuGuncelle();
                if (d.lot_no) document.getElementById('lot').value = parseInt(d.lot_no) + 1;
                kategorileriDoldurAdmin();
                veriCekAdmin();
                adminUrunAra();
            } else {
                alert("Hata: " + (d.mesaj || "Ürün kaydedilemedi."));
            }
        } catch (hata) {
            alert("Yükleme hatası: " + (hata && hata.message ? hata.message : hata));
        }
    }

    function duzenleModalAc(urunId) {
        playClickSound();
        let mevcutUrun = (tumArsivUrunleri || []).find(u => String(u.id) === String(urunId) || String(u.lot) === String(urunId));
        if (mevcutUrun) return formDoldurVeAc(mevcutUrun);

        fetch(`/admin/urun-ara?dukkan=${encodeURIComponent(seciliDukkan || 'gumus')}&arama=&limit=100`, {
            credentials: 'same-origin',
            cache: 'no-store',
            headers: { 'Accept': 'application/json' }
        })
        .then(r => r.json())
        .then(res => {
            let urunler = res.urunler || [];
            let urun = urunler.find(u => String(u.id) === String(urunId) || String(u.lot) === String(urunId));
            if(!urun) return alert("Ürün bilgisi alınamadı!");
            formDoldurVeAc(urun);
        });

        function formDoldurVeAc(urun) {
            document.getElementById('edit_id').value = urun.id;
            document.getElementById('edit_lot').value = urun.lot;
            document.getElementById('edit_ad').value = urun.ad;
            let dukkanVal = urun.dukkan || seciliDukkan;
            let dukkanSelect = document.getElementById('edit_dukkan');
            if (dukkanSelect) dukkanSelect.value = dukkanVal;
            document.getElementById('edit_tedarikci_id').value = urun.tedarikci_id || "";
            document.getElementById('edit_kategori').value = urun.kategori || "Hediyelik eşya";
            document.getElementById('edit_fiyat').value = urun.fiyat;
            document.getElementById('edit_hemen_al_fiyat').value = urun.hemen_al_fiyat || 0;
            document.getElementById('edit_tanitim').value = urun.tanitim_yazisi || urun.aciklama || "";
            document.getElementById('duzenleModal').style.display = 'flex';
        }
    }

    function urunGuncelleKaydet() {
        playClickSound();
        let id = document.getElementById('edit_id').value;
        let dukkan = document.getElementById('edit_dukkan').value;
        let lot = document.getElementById('edit_lot').value;
        let ad = document.getElementById('edit_ad').value;
        let tedarikci_id = document.getElementById('edit_tedarikci_id').value;
        let kategori = document.getElementById('edit_kategori').value;
        let fiyat = document.getElementById('edit_fiyat').value;
        let hemen_al_fiyat = document.getElementById('edit_hemen_al_fiyat').value;
        let tanitim_yazisi = document.getElementById('edit_tanitim').value;

        if(!ad || !fiyat) return alert("Lütfen ürün adı ve fiyat alanlarını doldurun!");

        fetch('/urun-guncelle', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                id: id, dukkan: dukkan, lot: lot, ad: ad, tedarikci_id: tedarikci_id, kategori: kategori,
                fiyat: fiyat, hemen_al_fiyat: hemen_al_fiyat, tanitim_yazisi: tanitim_yazisi
            })
        })
        .then(res => res.json())
        .then(d => {
            if(d.success) {
                alert("✅ Ürün güncellendi.");
                modalKapat('duzenleModal');
                kategorileriDoldurAdmin();
                veriCekAdmin();
                adminUrunAra();
            } else alert(d.mesaj || "Güncelleme başarısız.");
        });
    }

    function sahneyeAl(id) {
        playClickSound();
        fetch('/sahneye-al', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ urun_id: id })
        }).then(res => res.json()).then(d => {
            if(!d.success) alert(d.mesaj || "Hata oluştu");
            else veriCekAdmin();
        });
    }

    function urunSil(id) {
        playClickSound();
        if(!confirm("Bu ürünü silip çöp kutusuna taşımak istediğinize emin misiniz?")) return;
        fetch('/urun-sil', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ id: id })
        }).then(res => res.json()).then(d => {
            if(d.success) {
                kategorileriDoldurAdmin();
                veriCekAdmin();
                adminUrunAra();
            }
        });
    }

    function musteriDurumDegistir(id, durum) {
        playClickSound();
        fetch('/musteri-durum-guncelle', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ kullanici_id: id, durum: durum })
        }).then(res => res.json()).then(d => {
            if(d.success) veriCekAdmin();
        });
    }

    function musteriSil(id) {
        playClickSound();
        if(!confirm("Bu kullanıcıyı silip çöp kutusuna taşımak istediğinize emin misiniz?")) return;
        fetch('/musteri-sil', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ kullanici_id: id })
        }).then(res => res.json()).then(d => {
            if(d.success) veriCekAdmin();
        });
    }

    let digerUrunTarandi = false;
    let digerSecereMetni = '';

    let digerHavuzSekme = "teklif";
    let digerHavuzZamanlayici = null;
    let digerHavuzAramaZaman = null;

    function digerHavuzKacis(deger) {
        return String(deger == null ? "" : deger)
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;");
    }

    function digerHavuzTl(sayi) {
        return Math.round(Number(sayi) || 0).toLocaleString("tr-TR") + " TL";
    }

    function digerHavuzPaneliniGuncelle() {
        const panel = document.getElementById("digerHavuzPanel");
        if (!panel) return;
        const acik = seciliDukkan === "diger";
        panel.hidden = !acik;
        if (!acik) {
            if (digerHavuzZamanlayici) {
                clearInterval(digerHavuzZamanlayici);
                digerHavuzZamanlayici = null;
            }
            return;
        }
        digerHavuzYukle();
        sahneKuyrugunuYukle();
        if (!digerHavuzZamanlayici) digerHavuzZamanlayici = setInterval(digerHavuzYukle, 8000);
    }

    function digerHavuzSekmesi(sekme) {
        digerHavuzSekme = sekme === "tum" ? "tum" : "teklif";
        const teklifBtn = document.getElementById("digerHavuzSekmeTeklif");
        const tumBtn = document.getElementById("digerHavuzSekmeTum");
        const filtre = document.getElementById("digerHavuzFiltre");
        if (teklifBtn) teklifBtn.classList.toggle("secili", digerHavuzSekme === "teklif");
        if (tumBtn) tumBtn.classList.toggle("secili", digerHavuzSekme === "tum");
        if (filtre) {
            filtre.hidden = digerHavuzSekme !== "tum";
            filtre.style.display = digerHavuzSekme === "tum" ? "flex" : "none";
        }
        digerHavuzYukle();
    }

    function digerHavuzAramaYazildi() {
        clearTimeout(digerHavuzAramaZaman);
        digerHavuzAramaZaman = setTimeout(digerHavuzYukle, 300);
    }

    function digerHavuzSatirHtml(satir) {
        const tutar = satir.teklif_id ? satir.on_teklif : satir.acilis_fiyat;
        const etiket = satir.teklif_id
            ? ("Ön teklif " + digerHavuzTl(tutar) + (satir.teklif_veren ? " — " + satir.teklif_veren : ""))
            : ("Açılış " + digerHavuzTl(satir.acilis_fiyat));
        const gorsel = '<img src="' + digerHavuzKacis(satir.gorsel || "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7") + '" alt="">';
        return '<div class="havuz-satir">'
            + gorsel
            + '<div style="flex:1; min-width:0;">'
            + '<div class="havuz-etiket">' + digerHavuzKacis(satir.dukkan_adi || satir.dukkan) + '</div>'
            + '<div style="font-size:12px; font-weight:700; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">'
            + digerHavuzKacis(satir.baslik || "Ürün") + '</div>'
            + '<div style="font-size:11px; color:#86efac;">' + digerHavuzKacis(etiket) + '</div>'
            + '</div>'
            + '<div style="display:flex; gap:4px; flex:none;">'
            + '<button type="button" class="btn btn-green btn-sm" data-havuz-sahne="1" data-urun="'
            + digerHavuzKacis(satir.urun_id) + '" data-dukkan="' + digerHavuzKacis(satir.dukkan)
            + '">Sahneye Al</button>'
            + '<button type="button" class="btn btn-sm" style="background:#b45309; color:#fff;" data-havuz-sira="1" data-urun="'
            + digerHavuzKacis(satir.urun_id) + '" data-dukkan="' + digerHavuzKacis(satir.dukkan)
            + '">Sıraya Ekle</button></div></div>';
    }

    function digerHavuzYukle() {
        if (seciliDukkan !== "diger") return;
        const dukkanAlan = document.getElementById("digerHavuzDukkan");
        const aramaAlan = document.getElementById("digerHavuzArama");
        const dukkan = dukkanAlan ? dukkanAlan.value : "";
        const arama = aramaAlan ? aramaAlan.value.trim() : "";
        const adres = "/api/diger/havuz-urunler?dukkan=" + encodeURIComponent(dukkan)
            + "&arama=" + encodeURIComponent(arama);
        fetch(adres).then(function (r) { return r.json(); }).then(function (data) {
            if (seciliDukkan !== "diger") return;
            const gelen = data || {};
            const rozet = document.getElementById("digerHavuzRozet");
            const teklifler = gelen.on_teklifliler || [];
            if (rozet) rozet.textContent = String(teklifler.length);
            if (dukkanAlan && dukkanAlan.options.length === 0) {
                dukkanAlan.innerHTML = '<option value="">Tüm Dükkanlar</option>';
                (gelen.dukkanlar || []).forEach(function (d) {
                    const opt = document.createElement("option");
                    opt.value = d.kod;
                    opt.textContent = d.ad || d.kod;
                    dukkanAlan.appendChild(opt);
                });
            }
            const liste = document.getElementById("digerHavuzListe");
            if (!liste) return;
            const satirlar = digerHavuzSekme === "tum" ? (gelen.tum_urunler || []) : teklifler;
            if (!satirlar.length) {
                liste.innerHTML = '<div style="color:#94a3b8; font-size:12px;">'
                    + (digerHavuzSekme === "tum" ? "Bu filtrede ürün yok." : "Gelen ön teklif yok.")
                    + '</div>';
                return;
            }
            liste.innerHTML = satirlar.map(digerHavuzSatirHtml).join("");
        }).catch(function () {
            const durum = document.getElementById("digerHavuzDurum");
            if (durum) durum.textContent = "Liste yenilenemedi";
        });
    }

    function havuzdanSahneyeAl(urunId, dukkan) {
        playClickSound();
        const durum = document.getElementById("digerHavuzDurum");
        if (durum) durum.textContent = "Sahneye alınıyor...";
        fetch("/api/diger/havuzdan-sahneye-al", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ urun_id: Number(urunId), kaynak_dukkan: dukkan })
        }).then(function (r) { return r.json(); }).then(function (data) {
            if (!data || !data.success) {
                if (durum) durum.textContent = "";
                alert((data && data.mesaj) || "Sahneye alınamadı.");
                return;
            }
            if (durum) durum.textContent = "Yayın başladı";
            if (typeof veriCekAdmin === "function") veriCekAdmin();
            digerHavuzYukle();
        }).catch(function () {
            if (durum) durum.textContent = "";
            alert("Sahneye alınamadı.");
        });
    }

    const digerHavuzListe = document.getElementById("digerHavuzListe");
    if (digerHavuzListe && !digerHavuzListe.dataset.baglandi) {
        digerHavuzListe.dataset.baglandi = "1";
        digerHavuzListe.addEventListener("click", function (olay) {
            const sira = olay.target.closest("[data-havuz-sira]");
            if (sira) {
                sahneKuyrugunaEkle(sira.getAttribute("data-urun"), sira.getAttribute("data-dukkan"));
                return;
            }
            const btn = olay.target.closest("[data-havuz-sahne]");
            if (!btn) return;
            havuzdanSahneyeAl(btn.getAttribute("data-urun"), btn.getAttribute("data-dukkan"));
        });
    }

    function digerCanliDurumunuUygula(data) {
        data = data || {};
        digerSecereMetni = String(data.secere || '');
        digerUrunTarandi = !!(data.tarandi || data.ai) && !!digerSecereMetni;
        const btn = document.getElementById('btnUrunuTanit');
        if (btn) btn.disabled = !digerSecereMetni;
        const durum = document.getElementById('digerTaraDurum');
        if (durum) durum.textContent = digerSecereMetni ? ((data.urun_adi || data.ad || 'Ürün') + ' — tanıtım hazır') : '';
        if (data.ad || data.urun_adi) {
            const baslik = document.getElementById('aktifUrunAdi');
            if (baslik && data.lot && seciliDukkan === 'diger') {
                baslik.innerText = dukkanEtiketi('diger') + ' LOT #' + data.lot + ' - ' + (data.ad || data.urun_adi);
            }
        }
    }

    function iriunKareAl() {
        return new Promise(function (resolve) {
            let bitti = false;
            function bitir(sonuc) {
                if (bitti) return;
                bitti = true;
                resolve(sonuc || '');
            }
            const akis = (typeof restreamAkis !== 'undefined') ? restreamAkis : null;
            if (!akis || !akis.getVideoTracks || !akis.getVideoTracks().length) {
                bitir('');
                return;
            }
            const video = document.createElement('video');
            video.muted = true;
            video.playsInline = true;
            video.srcObject = akis;
            function ciz() {
                if (!video.videoWidth) return false;
                const olcek = Math.min(1, 1024 / video.videoWidth);
                const tuval = document.createElement('canvas');
                tuval.width = Math.max(1, Math.round(video.videoWidth * olcek));
                tuval.height = Math.max(1, Math.round(video.videoHeight * olcek));
                const ctx = tuval.getContext('2d');
                if (!ctx) return false;
                ctx.drawImage(video, 0, 0, tuval.width, tuval.height);
                try { bitir(tuval.toDataURL('image/jpeg', 0.72)); } catch (e) { bitir(''); }
                try { video.pause(); } catch (e2) {}
                video.srcObject = null;
                return true;
            }
            video.onloadeddata = function () { ciz(); };
            const oynat = video.play();
            if (oynat && oynat.then) oynat.then(function () { ciz(); }).catch(function () {});
            setTimeout(function () { if (!ciz()) bitir(''); }, 700);
        });
    }

    function digerKameradanTara(bitti) {
        if (seciliDukkan !== 'diger') {
            if (typeof bitti === 'function') bitti();
            return;
        }
        let bittiMi = false;
        function bitir() {
            if (bittiMi) return;
            bittiMi = true;
            if (typeof bitti === 'function') bitti();
        }
        const zaman = setTimeout(bitir, 14000);
        const durum = document.getElementById('digerTaraDurum');
        if (durum) durum.textContent = 'Kamera taranıyor...';
        iriunKareAl().then(function (kare) {
            return fetch('/api/diger/kameradan-tara', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ dukkan: 'diger', kare: kare })
            }).then(function (r) { return r.json(); });
        }).then(function (data) {
            digerCanliDurumunuUygula(data || {});
        }).catch(function () {
            if (durum) durum.textContent = 'Tarama tamamlanamadı. Canlı Yayın Ürünü ile devam edilir.';
        }).finally(function () {
            clearTimeout(zaman);
            bitir();
        });
    }

    function digerUrunuTanit() {
        if (seciliDukkan !== 'diger') return;
        playClickSound();
        if (!digerSecereMetni) return alert('Önce Kameradan Tara ile ürünü okutun.');
        fetch('/api/diger/urun-tanit', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ dukkan: 'diger', secere: digerSecereMetni })
        }).then(function (r) { return r.json(); }).then(function (data) {
            if (!data || !data.success) alert((data && data.mesaj) || 'Tanıtım gönderilemedi.');
        }).catch(function () { alert('Tanıtım gönderilemedi.'); });
    }

    socket.on('diger_canli_sahne', function (data) {
        if (!data || seciliDukkan !== 'diger') return;
        digerCanliDurumunuUygula(data);
    });

    function sahneKuyrugunuCiz(liste) {
        const kutu = document.getElementById("sahneKuyrukListe");
        const btn = document.getElementById("btnSiradakiniSahneyeAl");
        const satirlar = Array.isArray(liste) ? liste : [];
        if (btn) btn.disabled = satirlar.length === 0;
        if (!kutu) return;
        if (!satirlar.length) {
            kutu.innerHTML = '<div style="color:#94a3b8; font-size:12px;">Sırada ürün yok.</div>';
            return;
        }
        kutu.innerHTML = satirlar.map(function (satir) {
            const fiyat = digerHavuzTl(satir.baslangic_fiyati);
            return '<div class="sahne-kuyruk-kart">'
                + '<img src="' + digerHavuzKacis(satir.gorsel || "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7") + '" alt="">'
                + '<div style="flex:1; min-width:0;">'
                + '<div style="font-size:11px; font-weight:700; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">Lot #'
                + digerHavuzKacis(satir.lot_no) + ' ' + digerHavuzKacis(satir.baslik || "Ürün") + '</div>'
                + '<div style="font-size:11px; color:#86efac;">' + digerHavuzKacis(fiyat) + '</div>'
                + '</div>'
                + '<button type="button" class="btn btn-red btn-sm" data-kuyruk-cikar="'
                + digerHavuzKacis(satir.urun_id) + '">Çıkar</button></div>';
        }).join("");
    }

    function sahneKuyrugunuYukle() {
        if (seciliDukkan !== "diger") return;
        fetch("/api/diger/sahne-kuyrugu?t=" + Date.now(), { cache: "no-store" })
            .then(function (r) { return r.json(); })
            .then(function (data) {
                if (seciliDukkan !== "diger") return;
                sahneKuyrugunuCiz((data && data.siradaki_urunler) || []);
            })
            .catch(function () {});
    }

    function sahneKuyrugunaEkle(urunId, dukkan) {
        playClickSound();
        fetch("/api/diger/sahne-kuyrugu/ekle", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ urun_id: Number(urunId), kaynak_dukkan: dukkan || "" })
        }).then(function (r) { return r.json(); }).then(function (data) {
            if (!data || !data.success) {
                alert((data && data.mesaj) || "Sıraya eklenemedi.");
                if (data && data.siradaki_urunler) sahneKuyrugunuCiz(data.siradaki_urunler);
                return;
            }
            sahneKuyrugunuCiz(data.siradaki_urunler || []);
        }).catch(function () { alert("Sıraya eklenemedi."); });
    }

    function sahneKuyrugundanCikar(urunId) {
        playClickSound();
        fetch("/api/diger/sahne-kuyrugu/cikar", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ urun_id: Number(urunId) })
        }).then(function (r) { return r.json(); }).then(function (data) {
            if (!data || !data.success) {
                alert((data && data.mesaj) || "Sıradan çıkarılamadı.");
            }
            if (data && data.siradaki_urunler) sahneKuyrugunuCiz(data.siradaki_urunler);
        }).catch(function () { alert("Sıradan çıkarılamadı."); });
    }

    function siradakiniSahneyeAl() {
        playClickSound();
        const btn = document.getElementById("btnSiradakiniSahneyeAl");
        if (btn) btn.disabled = true;
        fetch("/api/diger/sahne-kuyrugu/sahneye-al", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: "{}"
        }).then(function (r) { return r.json(); }).then(function (data) {
            if (data && data.siradaki_urunler) sahneKuyrugunuCiz(data.siradaki_urunler);
            else if (btn) btn.disabled = false;
            if (!data || !data.success) {
                alert((data && data.mesaj) || "Sıradaki ürün sahneye alınamadı.");
                return;
            }
            if (typeof veriCekAdmin === "function") veriCekAdmin();
            digerHavuzYukle();
        }).catch(function () {
            if (btn) btn.disabled = false;
            alert("Sıradaki ürün sahneye alınamadı.");
        });
    }

    const sahneKuyrukListe = document.getElementById("sahneKuyrukListe");
    if (sahneKuyrukListe && !sahneKuyrukListe.dataset.baglandi) {
        sahneKuyrukListe.dataset.baglandi = "1";
        sahneKuyrukListe.addEventListener("click", function (olay) {
            const btn = olay.target.closest("[data-kuyruk-cikar]");
            if (!btn) return;
            sahneKuyrugundanCikar(btn.getAttribute("data-kuyruk-cikar"));
        });
    }

    socket.on("sahne_kuyrugu_guncellendi", function (data) {
        if (!data || data.dukkan && data.dukkan !== "diger" || seciliDukkan !== "diger") return;
        sahneKuyrugunuCiz(data.siradaki_urunler || []);
    });

    function _adminRejiButonlariKilitle(secici, kilitli) {
        if (!secici) return;
        document.querySelectorAll(secici).forEach(function (el) {
            el.disabled = !!kilitli;
        });
    }

    function _adminRejiAksiyonFetch(url, paket, secici, varsayilanHata) {
        const controller = (typeof AbortController !== "undefined") ? new AbortController() : null;
        const zamanAsimi = controller ? setTimeout(function () { controller.abort(); }, 12000) : null;
        _adminRejiButonlariKilitle(secici, true);
        return fetch(url, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(paket || {}),
            signal: controller ? controller.signal : undefined
        }).then(function (yanit) {
            return yanit.text().then(function (metin) {
                let veri = null;
                try { veri = metin ? JSON.parse(metin) : {}; } catch (_e) { veri = null; }
                if (!yanit.ok) {
                    const mesaj = (veri && veri.mesaj) || ("Sunucu hatası (HTTP " + yanit.status + "). Lütfen tekrar deneyin.");
                    throw new Error(mesaj);
                }
                return veri || {};
            });
        }).then(function (veri) {
            if (veri && veri.success === false) {
                alert(veri.mesaj || varsayilanHata || "İşlem tamamlanamadı.");
            }
            return veri;
        }).catch(function (hata) {
            if (hata && hata.name === "AbortError") {
                alert("Sunucu yanıt süresi doldu (zaman aşımı). Buton kilidi açıldı, tekrar deneyebilirsiniz.");
            } else {
                alert((hata && hata.message) || varsayilanHata || "Bağlantı hatası. Lütfen tekrar deneyin.");
            }
            return null;
        }).finally(function () {
            if (zamanAsimi) clearTimeout(zamanAsimi);
            _adminRejiButonlariKilitle(secici, false);
        });
    }

    function mezatIstegiGonder(sure, dukkan) {
        const paket = { dukkan: dukkan, sure: sure };
        if (dukkan === 'diger' && Number(sure) >= 180) {
            const acilisKutu = document.getElementById('cyManuelAcilisFiyat');
            const hemenKutu = document.getElementById('cyManuelHemenAlFiyat');
            const acilisHam = acilisKutu ? parseFloat(acilisKutu.value) : NaN;
            const hemenHam = hemenKutu ? parseFloat(hemenKutu.value) : NaN;
            paket.acilis_fiyat = (!acilisHam || acilisHam < 10) ? 10 : acilisHam;
            if (hemenHam && hemenHam >= 1) paket.hemen_al_fiyat = hemenHam;
        }
        _adminRejiAksiyonFetch(
            '/mezat-baslat',
            paket,
            'button[onclick*="mezatBaslat"]',
            'Mezat başlatılamadı veya süre güncellenemedi.'
        );
    }

    function mezatBaslat(sure) {
        playClickSound();
        const dukkan = seciliDukkan;
        if (dukkan === 'diger' && Number(sure) === 180 && !digerUrunTarandi) {
            digerKameradanTara(function () { mezatIstegiGonder(sure, dukkan); });
            return;
        }
        mezatIstegiGonder(sure, dukkan);
    }

    function sonPeyiIptalEt() {
        playClickSound();
        if (!confirm("Son verilen pey teklifini iptal etmek istiyor musunuz?")) return;
        _adminRejiAksiyonFetch(
            '/son-peyi-iptal-et',
            { dukkan: seciliDukkan },
            'button[onclick*="sonPeyiIptalEt"]',
            'Son pey iptal edilemedi.'
        );
    }

    function satisBitir() {
        playClickSound();
        if (!confirm("Bu ürünün satışını onaylayıp mezatı bitirmek istiyor musunuz?")) return;
        _adminRejiAksiyonFetch(
            '/satis-bitir',
            { dukkan: seciliDukkan },
            'button[onclick*="satisBitir"]',
            'Satış bitirilemedi.'
        );
    }

    const ADMIN_MUZIK_ALANLARI = {
        nostalji: "adminMuzikNostalji",
        tsm: "adminMuzikTsm",
        akustik: "adminMuzikAkustik",
        fon: "adminMuzikFon"
    };

    function adminMuzikIstasyonlariniYukle() {
        fetch("/api/muzik-istasyonlari")
            .then(r => r.json())
            .then(res => {
                const istasyonlar = (res && res.istasyonlar) || {};
                Object.keys(ADMIN_MUZIK_ALANLARI).forEach(kod => {
                    const alan = document.getElementById(ADMIN_MUZIK_ALANLARI[kod]);
                    const kayit = istasyonlar[kod];
                    if (alan && kayit && kayit.id) alan.value = kayit.id;
                });
            })
            .catch(() => {});
    }

    function adminCanliMuzikGuncelle() {
        playClickSound();
        const istasyonlar = {};
        for (const kod in ADMIN_MUZIK_ALANLARI) {
            const alan = document.getElementById(ADMIN_MUZIK_ALANLARI[kod]);
            const deger = alan ? alan.value.trim() : "";
            if (!deger) return alert("Her kategori için bir YouTube video veya liste kimliği girin.");
            istasyonlar[kod] = deger;
        }
        const durum = document.getElementById("adminMuzikDurum");
        if (durum) durum.textContent = "Kaydediliyor...";
        fetch('/api/admin/muzik-link-guncelle', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({ istasyonlar: istasyonlar })
        }).then(r => r.json()).then(res => {
            if (res.success) {
                if (res.istasyonlar) {
                    Object.keys(ADMIN_MUZIK_ALANLARI).forEach(kod => {
                        const alan = document.getElementById(ADMIN_MUZIK_ALANLARI[kod]);
                        if (alan && res.istasyonlar[kod]) alan.value = res.istasyonlar[kod].id;
                    });
                }
                if (durum) durum.textContent = "Kaydedildi";
                alert("✅ Müzik istasyonları güncellendi.");
            } else {
                if (durum) durum.textContent = "";
                alert("Hata: " + (res.mesaj || "Kayıt başarısız"));
            }
        }).catch(() => {
            if (durum) durum.textContent = "";
            alert("Müzik ayarları kaydedilemedi.");
        });
    }

    // Müzik istasyonları ve XML toptancı listesi açılışta kademeli (staggered) yüklenir.

    function yeniUrunKartlariniBas(urunler) {
        const liste = document.getElementById('yeniUrunListesi');
        const sayac = document.getElementById('yeniUrunSayisi');
        if (!liste) return;
        const kayitlar = urunler || [];
        if (sayac) sayac.textContent = `(${kayitlar.length})`;
        if (!kayitlar.length) {
            liste.innerHTML = '<div style="color:#94a3b8; font-size:12px; padding:6px;">Yeni etiketinde ürün yok.</div>';
            return;
        }
        liste.innerHTML = kayitlar.map(u => {
            const dukkanAdi = u.dukkan_adi || u.dukkan || "";
            const baslik = u.baslik || u.urun_adi || u.ad || "";
            const lot = u.lot_no != null ? u.lot_no : u.lot;
            const fiyat = u.baslangic_fiyati != null ? u.baslangic_fiyati : u.fiyat;
            return `
                <div class="item-row">
                    <span><b>Lot #${lot}</b> - ${baslik} (${fiyat} TL) <small style="color:#94a3b8;">[${dukkanAdi}]</small></span>
                    <div class="actions">
                        <button type="button" class="btn btn-red btn-sm" onclick="yeniUrundenCikar(${u.id})">Yenilerden Çıkar</button>
                    </div>
                </div>
            `;
        }).join("");
    }

    function yeniUrunlerSekmesiniAc() {
        playClickSound();
        document.querySelectorAll('.shop-tab').forEach(t => t.classList.remove('active'));
        const sekme = document.getElementById('tab_yeni_urunler');
        if (sekme) sekme.classList.add('active');
        const panel = document.getElementById('yeniUrunlerPanel');
        if (panel) panel.hidden = false;
        const liste = document.getElementById('yeniUrunListesi');
        if (liste) liste.innerHTML = '<div style="color:#94a3b8; font-size:12px; padding:6px;">Yükleniyor...</div>';
        fetch('/api/yeni-urunler?t=' + Date.now(), { cache: 'no-store' })
            .then(r => r.json())
            .then(data => yeniUrunKartlariniBas((data && data.urunler) || []))
            .catch(() => {
                if (liste) liste.innerHTML = "";
                const sayac = document.getElementById('yeniUrunSayisi');
                if (sayac) sayac.textContent = "(0)";
            });
    }

    function yeniUrundenCikar(urunId) {
        playClickSound();
        if (!confirm("Bu ürün yeni etiketinden çıksın mı? Dükkan listesinde kalır.")) return;
        fetch('/api/admin/yeni-urun-cikar', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ urun_id: urunId })
        }).then(r => r.json()).then(data => {
            if (!data.success) return alert(data.mesaj || "İşlem yapılamadı.");
            yeniUrunKartlariniBas(data.urunler || []);
        }).catch(() => alert("Yeni etiketinden çıkarılamadı."));
    }

    function modalKapat(id) {
        playClickSound();
        document.getElementById(id).style.display = 'none';
    }

    var DAVET_KARTI_METNI = [
        "🏛️ HAMİDOCANLI CANLI — KAPALIÇARŞI'NIN 17 MEZAT SALONU CEBİNİZDE! ✨",
        "Kıymetli Koleksiyonerlerimiz ve Değerli Dostlarımız; Türkiye'nin ilk 17 Salonlu, 7/24 Yapay Zeka & Canlı Reji Destekli Yeni Nesil Mezat Platformunda bizimle olduğunuz için gönülden teşekkür ederiz.",
        "🌐 Ana Giriş: https://hamidocanli.com/",
        "• Antika: https://hamidocanli.com/?dukkan=antika",
        "• Gümüş: https://hamidocanli.com/?dukkan=gumus",
        "• Bakır / Pirinç: https://hamidocanli.com/?dukkan=bakir",
        "• Porselen / Seramik: https://hamidocanli.com/?dukkan=porselen",
        "• Bijuteri: https://hamidocanli.com/?dukkan=bijuteri",
        "• Tasarım: https://hamidocanli.com/?dukkan=tasarim",
        "• Klasik Arabalar: https://hamidocanli.com/?dukkan=modelaraba",
        "• Elektronik: https://hamidocanli.com/?dukkan=elektronik",
        "• Hırdavat & Yapı: https://hamidocanli.com/?dukkan=hirdavat",
        "• Kozmetik: https://hamidocanli.com/?dukkan=kozmetik",
        "• Plak / Kaset: https://hamidocanli.com/?dukkan=plak",
        "• Hediyelik & Retro: https://hamidocanli.com/?dukkan=retro",
        "• Ev & Yaşam: https://hamidocanli.com/?dukkan=evyasam",
        "• Tekstil: https://hamidocanli.com/?dukkan=tekstil",
        "• Oyuncaklar: https://hamidocanli.com/?dukkan=karma",
        "• Toptan: https://hamidocanli.com/?dukkan=toptan",
        "• Diğer - Her Şey: https://hamidocanli.com/?dukkan=diger"
    ].join("\n");

    function operasyonKilavuzuAc() {
        playClickSound();
        var kutu = document.getElementById("modalOperasyon");
        if (kutu) kutu.style.display = "flex";
    }

    function davetKartiKopyala() {
        playClickSound();
        var metin = DAVET_KARTI_METNI;
        var durum = document.getElementById("davetKartiDurum");
        var oldu = false;
        var alan = document.createElement("textarea");
        alan.value = metin;
        alan.setAttribute("readonly", "");
        alan.style.position = "fixed";
        alan.style.top = "0";
        alan.style.left = "0";
        alan.style.width = "1px";
        alan.style.height = "1px";
        alan.style.opacity = "0";
        alan.style.fontSize = "16px";
        document.body.appendChild(alan);
        alan.focus();
        alan.select();
        try { alan.setSelectionRange(0, metin.length); } catch (e) {}
        try { oldu = document.execCommand("copy"); } catch (e) { oldu = false; }
        document.body.removeChild(alan);
        var yaz = function (yazi) { if (durum) durum.textContent = yazi; };
        if (oldu) {
            yaz("Kart kopyalandı. Bağlantılar tam https adresidir.");
            return;
        }
        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(metin).then(function () {
                yaz("Kart kopyalandı. Bağlantılar tam https adresidir.");
            }).catch(function () {
                yaz("Kopyalanamadı. Kart metnini basılı tutup seçin.");
            });
            return;
        }
        yaz("Kopyalanamadı. Kart metnini basılı tutup seçin.");
    }

    function davetKartiWhatsapp() {
        playClickSound();
        window.open("https://wa.me/?text=" + encodeURIComponent(DAVET_KARTI_METNI), "_blank");
    }

    let studyoDosyalar = [];
    let studyoOnizlemeAdresi = "";
    let studyoHazirlik = Promise.resolve();
    const studyoMedyaOzet = { sikisan: 0, kazanc: 0 };

    function studyoBoyutYazi(bayt) {
        if (bayt >= 1048576) return (bayt / 1048576).toFixed(1).replace(".", ",") + " MB";
        return Math.max(1, Math.round(bayt / 1024)) + " KB";
    }

    function studyoOzetYaz() {
        const ozet = document.getElementById("studyoDosyaOzet");
        if (!ozet) return;
        const gorseller = studyoDosyalar.filter(d => d.type && d.type.startsWith("image/"));
        const videolar = studyoDosyalar.filter(d => d.type && d.type.startsWith("video/"));
        if (!studyoDosyalar.length) {
            ozet.textContent = "";
            return;
        }
        const satir = [];
        if (gorseller.length) {
            satir.push(studyoMedyaOzet.sikisan + " fotoğraf sıkıştırıldı");
            satir.push(studyoMedyaOzet.kazanc > 0 ? studyoBoyutYazi(studyoMedyaOzet.kazanc) + " kazanç" : "ek boyut kazancı yok");
            satir.push("kapak görseli ayarlandı");
        }
        if (videolar.length) satir.push(videolar.length + " video sırada");
        ozet.style.color = "#d6c089";
        ozet.textContent = satir.join(" · ");
    }

    function studyoGorselYukle(dosya) {
        return new Promise(resolve => {
            const adres = URL.createObjectURL(dosya);
            const img = new Image();
            img.onload = () => {
                URL.revokeObjectURL(adres);
                resolve(img);
            };
            img.onerror = () => {
                URL.revokeObjectURL(adres);
                resolve(null);
            };
            img.src = adres;
        });
    }

    function studyoJpegBlob(tuval, kalite) {
        return new Promise(resolve => {
            tuval.toBlob(blob => resolve(blob || null), "image/jpeg", kalite);
        });
    }

    async function studyoFotoHazirla(dosya) {
        if (!dosya || !dosya.type || !dosya.type.startsWith("image/")) {
            return { dosya: dosya, sikisti: false, kazanc: 0 };
        }
        const kaynak = await studyoGorselYukle(dosya);
        const genis = kaynak ? (kaynak.naturalWidth || kaynak.width) : 0;
        const yuksek = kaynak ? (kaynak.naturalHeight || kaynak.height) : 0;
        if (!genis || !yuksek) return { dosya: dosya, sikisti: false, kazanc: 0 };
        const olcek = genis > 1200;
        if (!olcek && dosya.size <= 300 * 1024) return { dosya: dosya, sikisti: false, kazanc: 0 };
        const hedefGen = olcek ? 1200 : genis;
        const hedefYuk = Math.max(1, Math.round(yuksek * (hedefGen / genis)));
        const tuval = document.createElement("canvas");
        tuval.width = hedefGen;
        tuval.height = hedefYuk;
        const ctx = tuval.getContext("2d");
        if (!ctx) return { dosya: dosya, sikisti: false, kazanc: 0 };
        ctx.fillStyle = "#ffffff";
        ctx.fillRect(0, 0, hedefGen, hedefYuk);
        ctx.drawImage(kaynak, 0, 0, hedefGen, hedefYuk);
        let kalite = 0.84;
        let blob = await studyoJpegBlob(tuval, kalite);
        while (blob && blob.size > 300 * 1024 && kalite > 0.5) {
            kalite = Math.round((kalite - 0.06) * 100) / 100;
            blob = await studyoJpegBlob(tuval, kalite);
        }
        if (!blob) return { dosya: dosya, sikisti: false, kazanc: 0 };
        if (!olcek && blob.size >= dosya.size) return { dosya: dosya, sikisti: false, kazanc: 0 };
        const ad = (String(dosya.name || "fotograf").replace(/\.[^.]+$/, "") || "fotograf") + ".jpg";
        const yeni = new File([blob], ad, { type: "image/jpeg", lastModified: Date.now() });
        return { dosya: yeni, sikisti: true, kazanc: Math.max(0, dosya.size - yeni.size) };
    }

    async function studyoGeleniHazirla(gelen) {
        const sonuclar = await Promise.all(gelen.map(studyoFotoHazirla));
        sonuclar.forEach(sonuc => {
            studyoDosyalar.push(sonuc.dosya);
            if (sonuc.sikisti) studyoMedyaOzet.sikisan += 1;
            studyoMedyaOzet.kazanc += sonuc.kazanc || 0;
        });
        const gorseller = [];
        const videolar = [];
        studyoDosyalar.forEach(dosya => {
            if (dosya.type && dosya.type.startsWith("video/")) videolar.push(dosya);
            else gorseller.push(dosya);
        });
        studyoDosyalar = gorseller.concat(videolar);
        studyoOzetYaz();
        studyoOnizle();
    }

    function studyoTedarikciSecenekleriYaz(liste, seciliId) {
        const secim = document.getElementById('studyoTedarikci');
        if (!secim) return;
        const onceki = seciliId != null && seciliId !== '' ? String(seciliId) : secim.value;
        secim.innerHTML = '';
        const sabit = document.createElement('option');
        sabit.value = '';
        sabit.textContent = 'Kendi Bünyemiz (HAMİDOCANLI)';
        secim.appendChild(sabit);
        (liste || []).forEach(t => {
            if (!t || t.id == null) return;
            const opt = document.createElement('option');
            opt.value = String(t.id);
            const ad = t.ad_soyad || 'Tedarikçi';
            opt.textContent = t.telefon ? (ad + ' (' + t.telefon + ')') : ad;
            secim.appendChild(opt);
        });
        secim.value = onceki;
        if (secim.value !== String(onceki || '')) secim.value = '';
    }

    function studyoTedarikcileriDoldur(seciliId) {
        return fetch('/admin/pazaryeri/api/veriler')
            .then(r => r.json())
            .then(d => {
                studyoTedarikciSecenekleriYaz((d && d.tedarikciler) || [], seciliId);
            })
            .catch(() => {});
    }

    function studyoTedarikciKaydet() {
        const adKutu = document.getElementById('studyoYeniTedarikciAd');
        const telKutu = document.getElementById('studyoYeniTedarikciTel');
        const durum = document.getElementById('studyoTedarikciHizliDurum');
        const ad = (adKutu && adKutu.value || '').trim();
        const tel = (telKutu && telKutu.value || '').trim();
        if (!ad || !tel) {
            if (durum) durum.textContent = 'Ad soyad ve telefon gerekli.';
            return;
        }
        if (durum) durum.textContent = 'Kaydediliyor...';
        fetch('/admin/pazaryeri/api/tedarikci-ekle', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ ad_soyad: ad, telefon: tel, iban: '', komisyon: 15 })
        })
            .then(r => r.json().catch(() => ({})))
            .then(data => {
                if (!data || !data.success) {
                    if (durum) durum.textContent = (data && data.mesaj) || 'Kayıt yapılamadı.';
                    return null;
                }
                return fetch('/admin/pazaryeri/api/veriler').then(r => r.json());
            })
            .then(d => {
                if (!d) return;
                const liste = d.tedarikciler || [];
                const bulunan = liste.find(t => String((t && t.ad_soyad) || '').trim() === ad && String((t && t.telefon) || '').trim() === tel);
                studyoTedarikciSecenekleriYaz(liste, bulunan ? bulunan.id : '');
                if (adKutu) adKutu.value = '';
                if (telKutu) telKutu.value = '';
                if (durum) durum.textContent = bulunan ? 'Tedarikçi kaydedildi ve seçildi.' : 'Tedarikçi kaydedildi.';
                if (bulunan) {
                    ['tedarikci_id', 'edit_tedarikci_id'].forEach(id => {
                        const ana = document.getElementById(id);
                        if (!ana || ana.querySelector('option[value="' + String(bulunan.id) + '"]')) return;
                        const opt = document.createElement('option');
                        opt.value = String(bulunan.id);
                        opt.textContent = (bulunan.ad_soyad || 'Tedarikçi') + (bulunan.telefon ? ' (' + bulunan.telefon + ')' : '');
                        ana.appendChild(opt);
                    });
                }
            })
            .catch(() => {
                if (durum) durum.textContent = 'Kayıt isteği tamamlanamadı.';
            });
    }

    function studyoAc() {
        playClickSound();
        const pencere = document.getElementById('modalStudyo');
        if (pencere) pencere.style.display = 'flex';
        studyoDukkanlariDoldur();
        studyoTedarikcileriDoldur();
        katalogHavuzuYukle();
    }

    function studyoDukkanlariDoldur() {
        const secim = document.getElementById('studyoDukkan');
        if (!secim) return;
        const yaz = (kaynak) => {
            const onceki = secim.value;
            secim.innerHTML = "";
            Object.keys(kaynak || {}).forEach(kod => {
                const opt = document.createElement('option');
                opt.value = kod;
                opt.textContent = (kaynak[kod] && kaynak[kod].ad) ? kaynak[kod].ad : kod;
                secim.appendChild(opt);
            });
            if (onceki) secim.value = onceki;
            else if (typeof seciliDukkan !== "undefined") secim.value = seciliDukkan;
        };
        if (dukkanlar && Object.keys(dukkanlar).length) {
            yaz(dukkanlar);
            return;
        }
        fetch('/api/dukkanlar').then(r => r.json()).then(data => yaz(data.dukkanlar || {})).catch(() => {});
    }

    function studyoDosyaEkle(liste) {
        const gelen = Array.from(liste || []).filter(dosya => {
            return dosya && dosya.type && (dosya.type.startsWith("image/") || dosya.type.startsWith("video/"));
        });
        if (!gelen.length) return;
        const ozet = document.getElementById("studyoDosyaOzet");
        if (ozet) {
            ozet.style.color = "#94a3b8";
            ozet.textContent = "Medya optimize ediliyor…";
        }
        studyoHazirlik = studyoHazirlik
            .catch(() => {})
            .then(() => studyoGeleniHazirla(gelen))
            .catch(() => studyoOzetYaz());
    }

    function studyoOnizle() {
        const kutu = document.getElementById('studyoOnizleme');
        if (!kutu) return;
        if (studyoOnizlemeAdresi) {
            URL.revokeObjectURL(studyoOnizlemeAdresi);
            studyoOnizlemeAdresi = "";
        }
        const dosya = studyoDosyalar[0];
        if (!dosya) {
            kutu.innerHTML = '<span style="color:#64748b; font-size:12px;">Önizleme burada görünür</span>';
            return;
        }
        studyoOnizlemeAdresi = URL.createObjectURL(dosya);
        kutu.innerHTML = "";
        if (dosya.type.startsWith('video/')) {
            const video = document.createElement('video');
            video.src = studyoOnizlemeAdresi;
            video.controls = true;
            video.muted = false;
            video.playsInline = true;
            kutu.appendChild(video);
        } else {
            const img = document.createElement('img');
            img.src = studyoOnizlemeAdresi;
            img.alt = "";
            kutu.appendChild(img);
        }
    }

    async function studyoAnalizEt() {
        playClickSound();
        const durum = document.getElementById('studyoDurum');
        try { await studyoHazirlik; } catch (e) {}
        const gorsel = studyoDosyalar.find(d => d.type.startsWith('image/'));
        if (!gorsel) {
            if (durum) durum.textContent = "Şecere için bir fotoğraf ekleyin. Video kayda gider, analiz fotoğraftan yapılır.";
            return;
        }
        if (durum) durum.textContent = "AI inceliyor...";
        const paket = new FormData();
        paket.append('gorsel', gorsel, gorsel.name);
        fetch('/api/studyo/analiz', { method: 'POST', body: paket })
            .then(r => r.json())
            .then(data => {
                if (!data.success) {
                    if (durum) durum.textContent = data.mesaj || "Analiz tamamlanamadı.";
                    return;
                }
                const a = data.analiz || {};
                document.getElementById('studyoBaslik').value = a.baslik || "";
                document.getElementById('studyoMalzeme').value = a.malzeme || "";
                document.getElementById('studyoBoyut').value = a.boyut || "";
                document.getElementById('studyoSecere').value = a.secere || "";
                document.getElementById('studyoKondisyon').value = a.kondisyon || "";
                document.getElementById('studyoFiyat').value = a.baslangic_fiyati || "";
                document.getElementById('studyoHemenAl').value = a.hemen_al_fiyati || "";
                if (durum) durum.textContent = "Alanlar doldu. İsterseniz düzeltip dükkana aktarın.";
            })
            .catch(() => {
                if (durum) durum.textContent = "Analiz isteği tamamlanamadı.";
            });
    }

    async function studyoAktar() {
        playClickSound();
        const durum = document.getElementById('studyoDurum');
        const baslik = (document.getElementById('studyoBaslik').value || "").trim();
        if (!baslik) {
            if (durum) durum.textContent = "Ürün başlığı gerekli.";
            return;
        }
        try { await studyoHazirlik; } catch (e) {}
        if (!studyoDosyalar.length) {
            if (durum) durum.textContent = "En az bir fotoğraf veya video ekleyin.";
            return;
        }
        if (durum) durum.textContent = "Cloudinary imzası alınıyor...";
        try {
            const imzaYaniti = await fetch('/api/cloudinary-imza', { method: 'POST' });
            const imza = await imzaYaniti.json().catch(() => ({}));
            if (!imzaYaniti.ok || !imza.success || !imza.cloud_name || !imza.signature) {
                if (durum) durum.textContent = imza.mesaj || "Cloudinary imzası alınamadı.";
                return;
            }
            const medyaUrlleri = [];
            for (let sira = 0; sira < studyoDosyalar.length; sira++) {
                const dosya = studyoDosyalar[sira];
                if (durum) durum.textContent = "Buluta yükleniyor (" + (sira + 1) + "/" + studyoDosyalar.length + ")...";
                const yukleme = new FormData();
                yukleme.append('file', dosya, dosya.name);
                yukleme.append('api_key', imza.api_key);
                yukleme.append('timestamp', String(imza.timestamp));
                yukleme.append('folder', imza.folder || 'halic-antik');
                yukleme.append('signature', imza.signature);
                const bulut = await fetch(
                    'https://api.cloudinary.com/v1_1/' + imza.cloud_name + '/auto/upload',
                    { method: 'POST', body: yukleme }
                );
                const sonuc = await bulut.json().catch(() => ({}));
                const adres = String((sonuc && sonuc.secure_url) || '');
                if (!bulut.ok || adres.indexOf('https://res.cloudinary.com/') !== 0) {
                    const detay = (sonuc && sonuc.error && sonuc.error.message)
                        || sonuc.mesaj
                        || ('HTTP ' + bulut.status);
                    if (durum) durum.textContent = "Cloudinary yüklemesi başarısız: " + detay;
                    return;
                }
                medyaUrlleri.push(adres);
            }
            if (durum) durum.textContent = "Dükkana aktarılıyor...";
            const paket = new FormData();
            paket.append('medya_urlleri', JSON.stringify(medyaUrlleri));
            paket.append('baslik', baslik);
            paket.append('malzeme', document.getElementById('studyoMalzeme').value || "");
            paket.append('boyut', document.getElementById('studyoBoyut').value || "");
            paket.append('secere', document.getElementById('studyoSecere').value || "");
            paket.append('kondisyon', document.getElementById('studyoKondisyon').value || "");
            paket.append('baslangic_fiyati', document.getElementById('studyoFiyat').value || "0");
            paket.append('hemen_al_fiyati', document.getElementById('studyoHemenAl').value || "0");
            paket.append('dukkan', document.getElementById('studyoDukkan').value || "gumus");
            const kaynakSecim = document.getElementById('studyoTedarikci');
            const kaynakDeger = kaynakSecim ? String(kaynakSecim.value || '').trim() : '';
            paket.append('tedarikci_id', kaynakDeger);
            const kayit = await fetch('/api/studyo/transfer', { method: 'POST', body: paket });
            const data = await kayit.json().catch(() => ({}));
            if (!data.success) {
                if (durum) durum.textContent = data.mesaj || "Aktarım yapılamadı.";
                return;
            }
            if (durum) durum.textContent = "Kaydedildi. Lot #" + data.lot_no + " yeni ürün havuzuna girdi.";
            studyoDosyalar = [];
            studyoMedyaOzet.sikisan = 0;
            studyoMedyaOzet.kazanc = 0;
            studyoOnizle();
            const ozet = document.getElementById('studyoDosyaOzet');
            if (ozet) ozet.textContent = "";
        } catch (e) {
            if (durum) durum.textContent = "Aktarım isteği tamamlanamadı.";
        }
    }

    (function studyoBirakKur() {
        const alan = document.getElementById('studyoBirak');
        const girdi = document.getElementById('studyoDosya');
        if (!alan || !girdi) return;
        alan.addEventListener('click', () => girdi.click());
        girdi.addEventListener('change', () => {
            studyoDosyaEkle(girdi.files);
            girdi.value = "";
        });
        ['dragenter', 'dragover'].forEach(ad => {
            alan.addEventListener(ad, (e) => {
                e.preventDefault();
                alan.classList.add('ustunde');
            });
        });
        ['dragleave', 'drop'].forEach(ad => {
            alan.addEventListener(ad, (e) => {
                e.preventDefault();
                alan.classList.remove('ustunde');
            });
        });
        alan.addEventListener('drop', (e) => {
            studyoDosyaEkle(e.dataTransfer && e.dataTransfer.files);
        });
    })();

    let katalogOgeler = [];
    let katalogSeciliId = "";
    let katalogTaramaSuruyor = false;

    function studyoModu(mod) {
        const tekli = document.getElementById("studyoTekliAlan");
        const havuz = document.getElementById("studyoHavuzAlan");
        const tekliBtn = document.getElementById("studyoModTekli");
        const havuzBtn = document.getElementById("studyoModHavuz");
        const havuzModu = mod === "havuz";
        if (tekli) tekli.hidden = havuzModu;
        if (havuz) havuz.hidden = !havuzModu;
        if (tekliBtn) tekliBtn.classList.toggle("secili", !havuzModu);
        if (havuzBtn) havuzBtn.classList.toggle("secili", havuzModu);
        if (havuzModu) katalogHavuzuYukle();
    }

    function katalogFormOku() {
        return {
            baslik: (document.getElementById("studyoBaslik").value || "").trim(),
            malzeme: document.getElementById("studyoMalzeme").value || "",
            boyut: document.getElementById("studyoBoyut").value || "",
            secere: document.getElementById("studyoSecere").value || "",
            kondisyon: document.getElementById("studyoKondisyon").value || "",
            baslangic_fiyati: document.getElementById("studyoFiyat").value || "0",
            hemen_al_fiyati: document.getElementById("studyoHemenAl").value || "0",
            dukkan: (document.getElementById("studyoDukkan").value || "")
        };
    }

    function katalogFormaYaz(oge) {
        document.getElementById("studyoBaslik").value = (oge && oge.baslik) || "";
        document.getElementById("studyoMalzeme").value = (oge && oge.malzeme) || "";
        document.getElementById("studyoBoyut").value = (oge && oge.boyut) || "";
        document.getElementById("studyoSecere").value = (oge && oge.secere) || "";
        document.getElementById("studyoKondisyon").value = (oge && oge.kondisyon) || "";
        document.getElementById("studyoFiyat").value = oge && oge.baslangic_fiyati ? oge.baslangic_fiyati : "";
        document.getElementById("studyoHemenAl").value = oge && oge.hemen_al_fiyati ? oge.hemen_al_fiyati : "";
        const dukkan = document.getElementById("studyoDukkan");
        if (dukkan && oge && oge.dukkan) dukkan.value = oge.dukkan;
    }

    function katalogListeYaz() {
        const kutu = document.getElementById("katalogListe");
        if (!kutu) return;
        kutu.innerHTML = "";
        if (!katalogOgeler.length) {
            kutu.innerHTML = '<div style="font-size:12px; color:#64748b;">Havuz boş. Fotoğraf veya video ekleyin.</div>';
            return;
        }
        katalogOgeler.forEach(function (oge) {
            const dugme = document.createElement("button");
            dugme.type = "button";
            dugme.className = "katalog-oge" + (oge.id === katalogSeciliId ? " secili" : "");
            if (oge.tur === "video") {
                const video = document.createElement("video");
                video.src = oge.medya_url;
                video.muted = true;
                video.playsInline = true;
                video.preload = "metadata";
                dugme.appendChild(video);
            } else {
                const img = document.createElement("img");
                img.src = oge.medya_url;
                img.alt = "";
                dugme.appendChild(img);
            }
            const yazi = document.createElement("span");
            const baslik = oge.baslik || oge.ad || "Adsız";
            yazi.textContent = baslik + " — Durum: " + (oge.durum || "Bekliyor");
            dugme.appendChild(yazi);
            dugme.addEventListener("click", function () { katalogSec(oge.id); });
            kutu.appendChild(dugme);
        });
    }

    function katalogHavuzuYukle() {
        return fetch("/api/katalog-havuzu")
            .then(function (r) { return r.json(); })
            .then(function (data) {
                katalogOgeler = (data && data.ogeler) || [];
                if (katalogSeciliId && !katalogOgeler.some(function (oge) { return oge.id === katalogSeciliId; })) {
                    katalogSeciliId = "";
                }
                katalogListeYaz();
                const durum = document.getElementById("katalogHavuzDurum");
                if (durum && data) {
                    durum.textContent = "Bekliyor " + (data.bekleyen || 0) + " · Kontrole hazır " + (data.hazir || 0) + " · Onaylandı " + (data.onaylanan || 0);
                }
                return data;
            })
            .catch(function () { return null; });
    }

    function katalogFormuKaydet() {
        if (!katalogSeciliId) return Promise.resolve(null);
        return fetch("/api/katalog-havuzu/" + encodeURIComponent(katalogSeciliId), {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(katalogFormOku())
        }).then(function (r) { return r.json(); }).catch(function () { return null; });
    }

    function katalogSec(id) {
        const onceki = katalogSeciliId;
        const gecis = onceki && onceki !== id ? katalogFormuKaydet() : Promise.resolve(null);
        gecis.then(function () {
            katalogSeciliId = id;
            const oge = katalogOgeler.find(function (kayit) { return kayit.id === id; });
            if (oge) katalogFormaYaz(oge);
            katalogListeYaz();
            if (onceki && onceki !== id) katalogHavuzuYukle();
        });
    }

    function katalogHavuzunaEkle() {
        const girdi = document.getElementById("katalogDosya");
        const durum = document.getElementById("katalogHavuzDurum");
        const dosyalar = girdi && girdi.files ? Array.from(girdi.files) : [];
        if (!dosyalar.length) {
            if (durum) durum.textContent = "Önce fotoğraf veya video seçin.";
            return;
        }
        const paket = new FormData();
        dosyalar.forEach(function (dosya) { paket.append("dosyalar", dosya, dosya.name); });
        if (durum) durum.textContent = "Havuza ekleniyor...";
        fetch("/api/katalog-havuzu/ekle", { method: "POST", body: paket })
            .then(function (r) { return r.json(); })
            .then(function (data) {
                if (girdi) girdi.value = "";
                if (!data || data.success === false) {
                    if (durum) durum.textContent = (data && data.mesaj) || "Havuza eklenemedi.";
                }
                katalogOgeler = (data && data.ogeler) || katalogOgeler;
                katalogListeYaz();
                if (data && data.success !== false && durum) {
                    durum.textContent = (data.eklenen || 0) + " öğe eklendi. Durum: Bekliyor.";
                }
            })
            .catch(function () {
                if (durum) durum.textContent = "Havuz isteği tamamlanamadı.";
            });
    }

    async function katalogTaramaBaslat() {
        if (katalogTaramaSuruyor) return;
        katalogTaramaSuruyor = true;
        const dugme = document.getElementById("katalogTaraBtn");
        const sayac = document.getElementById("katalogTaramaDurum");
        if (dugme) dugme.disabled = true;
        try {
            let tur = 0;
            while (katalogTaramaSuruyor) {
                const yanit = await fetch("/api/katalog-havuzu/tara-siradaki", { method: "POST" });
                const data = await yanit.json().catch(function () { return {}; });
                tur += 1;
                const toplam = (data && data.toplam) || 0;
                const kalan = (data && data.bekleyen) || 0;
                const biten = Math.max(0, toplam - kalan);
                if (sayac) sayac.textContent = data && data.bitti ? "Tarama bitti. " + biten + " / " + toplam : "Taranıyor " + biten + " / " + toplam;
                if (data && data.ogeler) {
                    katalogOgeler = data.ogeler;
                    katalogListeYaz();
                    if (katalogSeciliId) {
                        const secili = katalogOgeler.find(function (oge) { return oge.id === katalogSeciliId; });
                        if (secili) katalogFormaYaz(secili);
                    }
                }
                const durum = document.getElementById("katalogHavuzDurum");
                if (durum && data) {
                    durum.textContent = "Bekliyor " + (data.bekleyen || 0) + " · Kontrole hazır " + (data.hazir || 0) + " · Onaylandı " + (data.onaylanan || 0);
                }
                if (!data || data.bitti || data.success === false) break;
                if (tur > 500) break;
                await new Promise(function (bekle) { setTimeout(bekle, 40); });
            }
        } catch (e) {
            if (sayac) sayac.textContent = "Tarama isteği tamamlanamadı.";
        }
        katalogTaramaSuruyor = false;
        if (dugme) dugme.disabled = false;
    }

    function katalogOnayla() {
        if (!katalogSeciliId) {
            const durum = document.getElementById("katalogHavuzDurum");
            if (durum) durum.textContent = "Önce havuzdan bir ürün seçin.";
            return;
        }
        fetch("/api/katalog-havuzu/" + encodeURIComponent(katalogSeciliId) + "/onayla", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(katalogFormOku())
        })
            .then(function (r) { return r.json(); })
            .then(function (data) {
                const durum = document.getElementById("katalogHavuzDurum");
                if (!data || !data.success) {
                    if (durum) durum.textContent = (data && data.mesaj) || "Onay kaydedilemedi.";
                    return;
                }
                if (durum) durum.textContent = "Durum: Onaylandı.";
                katalogHavuzuYukle();
            })
            .catch(function () {
                const durum = document.getElementById("katalogHavuzDurum");
                if (durum) durum.textContent = "Onay isteği tamamlanamadı.";
            });
    }

    function katalogSecileniSil() {
        if (!katalogSeciliId) return;
        const silinen = katalogSeciliId;
        fetch("/api/katalog-havuzu/" + encodeURIComponent(silinen) + "/sil", { method: "POST" })
            .then(function (r) { return r.json(); })
            .then(function (data) {
                if (katalogSeciliId === silinen) katalogSeciliId = "";
                katalogOgeler = (data && data.ogeler) || [];
                katalogListeYaz();
                const durum = document.getElementById("katalogHavuzDurum");
                if (durum && data) {
                    durum.textContent = "Öğe havuzdan silindi. Bekliyor " + (data.bekleyen || 0);
                }
            })
            .catch(function () {});
    }

    function katalogXmlAktar() {
        const durum = document.getElementById("katalogHavuzDurum");
        if (durum) durum.textContent = "Onaylananlar XML havuzuna aktarılıyor...";
        fetch("/api/katalog-havuzu/xml-aktar", { method: "POST" })
            .then(function (r) { return r.json(); })
            .then(function (data) {
                if (!data || !data.success) {
                    if (durum) durum.textContent = (data && data.mesaj) || "Aktarım yapılamadı.";
                    return;
                }
                katalogSeciliId = "";
                if (durum) {
                    durum.textContent = data.mesaj + (data.fiyatsiz ? " Açılış fiyatı boş olanlar laboratuvarda elenir." : "");
                }
                katalogHavuzuYukle();
            })
            .catch(function () {
                if (durum) durum.textContent = "XML aktarımı tamamlanamadı.";
            });
    }

    function kendiXmlAdresi(dukkan) {
        const kok = window.location.origin + "/api/kendi-xml";
        if (!dukkan) return kok;
        return kok + "?dukkan=" + encodeURIComponent(dukkan);
    }

    function kendiXmlKopyala() {
        const adres = kendiXmlAdresi("");
        const durum = document.getElementById("kendiXmlDurum");
        const bitti = function () { if (durum) durum.textContent = "Kopyalandı: " + adres; };
        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(adres).then(bitti).catch(function () {
                window.prompt("XML linki", adres);
                bitti();
            });
            return;
        }
        window.prompt("XML linki", adres);
        bitti();
    }

    function kendiXmlLaboratuvaraBagla() {
        const dukkan = (typeof seciliDukkan !== "undefined" && seciliDukkan) ? seciliDukkan : "gumus";
        const adres = kendiXmlAdresi(dukkan);
        const giris = document.getElementById("topluUrl");
        const dosya = document.getElementById("topluDosya");
        const durum = document.getElementById("kendiXmlDurum");
        if (dosya) dosya.value = "";
        if (giris) giris.value = adres;
        if (durum) durum.textContent = "Laboratuvar mevcut tarama motoruna bağlandı.";
        const form = document.getElementById("topluYukleForm");
        if (form && typeof form.requestSubmit === "function") form.requestSubmit();
        else if (form) form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    }

    function htmlKacis(deger) {
        return String(deger == null ? '' : deger)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function uyeFormunuTemizle() {
        document.getElementById('uyeKayitId').value = '';
        document.getElementById('uyeAd').value = '';
        document.getElementById('uyeTel').value = '';
        document.getElementById('uyeMail').value = '';
        document.getElementById('uyeAdres').value = '';
    }

    function uyeDuzenle(id) {
        const kayit = (window.uyeKayitlari || []).find(function (u) { return String(u.id) === String(id); });
        if (!kayit) return;
        document.getElementById('uyeKayitId').value = kayit.id;
        document.getElementById('uyeAd').value = kayit.ad_soyad || '';
        document.getElementById('uyeTel').value = kayit.telefon || '';
        document.getElementById('uyeMail').value = kayit.email || '';
        document.getElementById('uyeAdres').value = kayit.adres || '';
    }

    let _uyeYukleController = null;

    function _uyeHataBas(kutu, mesaj) {
        if (!kutu) return;
        kutu.innerHTML = '<div style="color:#f87171; font-size:12px; padding:6px; display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap;">'
            + '<span>' + htmlKacis(mesaj || 'Üyeler alınamadı.') + '</span>'
            + '<button type="button" class="btn btn-blue btn-sm" onclick="uyeleriYukle()">🔄 Yeniden Dene</button>'
            + '</div>';
    }

    function uyeleriYukle() {
        const kutu = document.getElementById('uyeYonetimListesi');
        if (!kutu) return;
        if (_uyeYukleController) {
            try { _uyeYukleController.abort(); } catch (e) {}
        }
        const ctrl = (typeof AbortController !== 'undefined') ? new AbortController() : null;
        _uyeYukleController = ctrl;
        let zamanAsimiOldu = false;
        const zamanAsimi = ctrl ? setTimeout(function () {
            zamanAsimiOldu = true;
            try { ctrl.abort(); } catch (e) {}
        }, 8000) : null;

        kutu.innerHTML = '<div style="color:#94a3b8; font-size:12px; padding:6px;">Üyeler yükleniyor...</div>';
        fetch('/admin/uyeler', {
            credentials: 'same-origin',
            cache: 'no-store',
            headers: { 'Accept': 'application/json' },
            signal: ctrl ? ctrl.signal : undefined
        })
            .then(function (r) {
                const ct = (r.headers && r.headers.get('content-type')) || '';
                if (r.status === 401 || r.status === 403 || r.redirected || ct.indexOf('application/json') === -1) {
                    throw new Error(r.status === 401 || r.status === 403 ? 'Oturum süresi doldu, sayfayı yenileyin.' : 'Sunucu geçersiz yanıt döndü.');
                }
                return r.json().then(function (data) {
                    if (!r.ok) throw new Error((data && data.mesaj) || ('HTTP ' + r.status));
                    return data;
                });
            })
            .then(function (data) {
                if (ctrl && _uyeYukleController !== ctrl) return;
                if (!data || data.success === false) {
                    _uyeHataBas(kutu, (data && data.mesaj) || 'Üyeler yüklenemedi.');
                    return;
                }
                const uyeler = Array.isArray(data.uyeler) ? data.uyeler : [];
                window.uyeKayitlari = uyeler;
                if (!uyeler.length) {
                    kutu.innerHTML = '<div style="color:#94a3b8;">Kayıtlı üye yok.</div>';
                    return;
                }
                kutu.innerHTML = uyeler.map(function (u) {
                    return '<div class="item-row"><span><b>' + htmlKacis(u.ad_soyad) + '</b><br><small>'
                        + htmlKacis(u.telefon) + ' · ' + htmlKacis(u.email || '-') + '</small></span><div class="actions">'
                        + '<button class="btn btn-yellow btn-sm" onclick="uyeDuzenle(' + Number(u.id) + ')">Düzenle</button>'
                        + '<button class="btn btn-red btn-sm" onclick="uyeYonetimSil(' + Number(u.id) + ')">Sil</button></div></div>';
                }).join('');
            })
            .catch(function (err) {
                if (ctrl && _uyeYukleController !== ctrl) return;
                if (err && err.name === 'AbortError' && !zamanAsimiOldu) return;
                const mesaj = zamanAsimiOldu
                    ? 'Üye listesi 8 sn içinde yanıt vermedi (zaman aşımı).'
                    : ((err && err.message) ? err.message : 'Üyeler alınamadı.');
                _uyeHataBas(kutu, mesaj);
            })
            .finally(function () {
                if (zamanAsimi) clearTimeout(zamanAsimi);
            });
    }

    function uyeKaydet() {
        const govde = {
            id: document.getElementById('uyeKayitId').value,
            ad_soyad: document.getElementById('uyeAd').value.trim(),
            telefon: document.getElementById('uyeTel').value.trim(),
            email: document.getElementById('uyeMail').value.trim(),
            adres: document.getElementById('uyeAdres').value.trim()
        };
        fetch('/admin/uye-kaydet', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(govde)
        }).then(function (r) { return r.json(); }).then(function (data) {
            alert((data && data.mesaj) || 'Kaydedildi.');
            if (data && data.success) {
                uyeFormunuTemizle();
                uyeleriYukle();
                if (typeof veriCekAdmin === 'function') veriCekAdmin();
            }
        }).catch(function () { alert('Üye kaydedilemedi.'); });
    }

    function uyeYonetimSil(id) {
        if (!confirm('Bu üyeyi silmek istiyor musunuz?')) return;
        fetch('/musteri-sil', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ kullanici_id: id })
        }).then(function (r) { return r.json(); }).then(function (data) {
            alert((data && data.mesaj) || 'Silindi.');
            uyeleriYukle();
            if (typeof veriCekAdmin === 'function') veriCekAdmin();
        }).catch(function () { alert('Üye silinemedi.'); });
    }

    function icerikMaddeFormunuDoldur(tur, id) {
        const havuz = tur === 'rehber' ? (window.rehberMaddeleri || []) : (window.kuralMaddeleri || []);
        const kayit = havuz.find(function (m) { return String(m.id) === String(id); });
        if (!kayit) return;
        const onek = tur === 'rehber' ? 'rehber' : 'kural';
        document.getElementById(onek + 'MaddeId').value = kayit.id;
        document.getElementById(onek + 'MaddeBaslik').value = kayit.baslik || '';
        document.getElementById(onek + 'MaddeMetin').value = kayit.metin || '';
    }

    function icerikListesiniCiz(tur, maddeler) {
        const kutu = document.getElementById(tur === 'rehber' ? 'rehberMaddeListesi' : 'kuralMaddeListesi');
        if (!kutu) return;
        if (tur === 'rehber') window.rehberMaddeleri = maddeler;
        else window.kuralMaddeleri = maddeler;
        if (!maddeler.length) {
            kutu.innerHTML = '<div style="color:#94a3b8;">Madde yok.</div>';
            return;
        }
        kutu.innerHTML = maddeler.map(function (m, index) {
            return '<div class="item-row"><span><b>' + (index + 1) + '.</b> ' + htmlKacis(m.baslik) + '</span><div class="actions">'
                + '<button class="btn btn-blue btn-sm" onclick="icerikMaddeTasi(\'' + tur + '\',' + Number(m.id) + ',-1)">↑</button>'
                + '<button class="btn btn-blue btn-sm" onclick="icerikMaddeTasi(\'' + tur + '\',' + Number(m.id) + ',1)">↓</button>'
                + '<button class="btn btn-yellow btn-sm" onclick="icerikMaddeFormunuDoldur(\'' + tur + '\',' + Number(m.id) + ')">Düzenle</button>'
                + '<button class="btn btn-red btn-sm" onclick="icerikMaddeSil(' + Number(m.id) + ')">Sil</button></div></div>';
        }).join('');
    }

    function icerikPanelleriniYukle() {
        fetch('/admin/icerik-maddeleri').then(function (r) { return r.json(); }).then(function (data) {
            icerikListesiniCiz('rehber', (data && data.rehber) || []);
            icerikListesiniCiz('kural', (data && data.kural) || []);
        }).catch(function () {});
    }

    function icerikMaddeKaydet(tur) {
        const onek = tur === 'rehber' ? 'rehber' : 'kural';
        fetch('/admin/icerik-madde-kaydet', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                tur: tur,
                id: document.getElementById(onek + 'MaddeId').value,
                baslik: document.getElementById(onek + 'MaddeBaslik').value.trim(),
                metin: document.getElementById(onek + 'MaddeMetin').value.trim()
            })
        }).then(function (r) { return r.json(); }).then(function (data) {
            alert((data && data.mesaj) || (data && data.success ? 'Kaydedildi.' : 'Kaydedilemedi.'));
            if (!data || !data.success) return;
            document.getElementById(onek + 'MaddeId').value = '';
            document.getElementById(onek + 'MaddeBaslik').value = '';
            document.getElementById(onek + 'MaddeMetin').value = '';
            icerikPanelleriniYukle();
        }).catch(function () { alert('Madde kaydedilemedi.'); });
    }

    function icerikMaddeSil(id) {
        if (!confirm('Bu maddeyi silmek istiyor musunuz?')) return;
        fetch('/admin/icerik-madde-sil', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ id: id })
        }).then(function (r) { return r.json(); }).then(function () {
            icerikPanelleriniYukle();
        }).catch(function () { alert('Madde silinemedi.'); });
    }

    function icerikMaddeTasi(tur, id, yon) {
        fetch('/admin/icerik-madde-sirala', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ tur: tur, id: id, yon: yon })
        }).then(function (r) { return r.json(); }).then(function (data) {
            if (data && data.maddeler) icerikListesiniCiz(tur, data.maddeler);
            else icerikPanelleriniYukle();
        }).catch(function () {});
    }

    // Üye listesi ve içerik maddeleri açılışta kademeli (staggered) yüklenir.

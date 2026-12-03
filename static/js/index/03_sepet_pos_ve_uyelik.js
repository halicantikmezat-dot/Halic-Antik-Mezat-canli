    let _hemenAlGonderiliyor = false;

    function hemenAl() {
        const canliTeklif = document.getElementById('btnHemenAl');
        if (canliTeklif && canliTeklif.getAttribute('data-canli-pey') === '1') {
            serbestPeyVer();
            return;
        }
        if (digerCanliPey && !(aktifHemenAlStatik > 0)) return;
        playUserClickSound();
        if (_hemenAlGonderiliyor) return;
        if (!kullaniciGirisKontrol() || !dogrulamaKontrol() || sahnedekiUrunSatildiMi || !aktifSahneUrunId) return;
        let dinamikBedel = dinamikHemenAlFiyatiHesapla(sonGorulenPey, aktifHemenAlStatik);
        if (!confirm(`Bu ürünü ${dinamikBedel.toLocaleString('tr-TR')} TL bedelle HEMEN SATIN ALMAK istiyor musunuz?`)) return;
        _hemenAlGonderiliyor = true;
        if (canliTeklif) canliTeklif.disabled = true;
        const controller = (typeof AbortController !== 'undefined') ? new AbortController() : null;
        const zamanAsimi = controller ? setTimeout(function () { controller.abort(); }, 12000) : null;
        fetch('/pey-ver', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            signal: controller ? controller.signal : undefined,
            body: JSON.stringify({ 
                dukkan: aktifDukkan,
                urun_id: aktifSahneUrunId, 
                musteri_id: kullaniciId,
                musteri_adi: kullaniciAdi,
                telefon: kullaniciTel,
                cihaz_kodu: cihazKimligi(),
                miktar: dinamikBedel, 
                islem: 'hemen_al' 
            })
        }).then(function (res) {
            return res.text().then(function (metin) {
                let d = null;
                try { d = metin ? JSON.parse(metin) : {}; } catch (_e) { d = null; }
                if (!res.ok) {
                    throw new Error((d && d.mesaj) || ("Sunucu yanıt vermedi (HTTP " + res.status + "). Tekrar deneyebilirsiniz."));
                }
                return d || {};
            });
        }).then(d => {
            if (onOdemeYanitiMi(d)) return;
            if(d.success) {
                document.getElementById('congratsModal').style.display = 'flex';
                sepetAdediGuncelle();
            } else alert(d.mesaj || "İşlem yapılamadı.");
        }).catch(err => {
            if (err && err.name === 'AbortError') {
                alert("Sunucu yanıt süresi doldu (zaman aşımı). Lütfen tekrar deneyin.");
            } else {
                alert((err && err.message) || "Bağlantı hatası: Hemen Al isteği tamamlanamadı.");
            }
        }).finally(() => {
            if (zamanAsimi) clearTimeout(zamanAsimi);
            _hemenAlGonderiliyor = false;
            if (canliTeklif) canliTeklif.disabled = false;
        });
    }

    function sahnedekiUrunuTakipEt() {
        playUserClickSound();
        if (!kullaniciGirisKontrol() || !aktifSahneUrunId) return;
        fetch('/urun-takip-et', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({ musteri_id: kullaniciId, urun_id: aktifSahneUrunId })
        }).then(r => r.json()).then(res => alert(res.mesaj));
    }

    function openSepetModal() { 
        playUserClickSound(); 
        if (!kullaniciGirisKontrol()) return; 
        document.getElementById('sepetModal').style.display = 'flex'; 
        sepetVerileriniGetir(); 
    }
    
    function sepetAdediGuncelle() {
        if (!kullaniciId && !kullaniciAdi) return;
        const targetUrl = kullaniciId ? `/sepet-getir/${kullaniciId}` : `/sepet-getir/0?ad=${encodeURIComponent(kullaniciAdi)}`;
        fetch(targetUrl).then(r => r.json()).then(res => {
            if (res.success && res.urunler) document.getElementById('sepetAdet').innerText = res.urunler.length;
        }).catch(e=>{});
    }

    function sepetVerileriniGetir() {
        const targetUrl = kullaniciId ? `/sepet-getir/${kullaniciId}` : `/sepet-getir/0?ad=${encodeURIComponent(kullaniciAdi)}`;
        fetch(targetUrl, { cache: "no-store", credentials: "same-origin" }).then(async r => {
            const res = await r.json().catch(() => ({}));
            return { ok: r.ok, status: r.status, res };
        }).then(({ ok, status, res }) => {
            const listDiv = document.getElementById('sepetUrunlerListesi');
            if (status === 401 || (res && res.oturum_gerekli)) {
                listDiv.innerHTML = '<p style="color:#f59e0b; font-size:10px; padding:8px 0;">Oturumunuz sona erdi, lütfen tekrar giriş yapın.</p>';
                document.getElementById('sepetAraToplam').innerText = formatFiyat(0);
                document.getElementById('sepetKargoDestek').innerText = formatFiyat(0);
                document.getElementById('sepetKargoDestekEtiket').innerText = 'Paylaşım ve beğeni kargo desteği (kargo bedeli):';
                document.getElementById('sepetKargo').innerText = formatFiyat(0);
                document.getElementById('sepetGenelToplam').innerText = formatFiyat(0);
                document.getElementById('sepetAdet').innerText = "0";
                if (typeof kargoCubugunuYaz === "function") kargoCubugunuYaz(kumbaraYerel(0, 0));
                return;
            }
            if (!ok || !res.success || !res.urunler || res.urunler.length === 0) {
                listDiv.innerHTML = '<p style="color:var(--text-muted); font-size:9px; padding:8px 0;">Sepetiniz boş.</p>';
                document.getElementById('sepetAraToplam').innerText = formatFiyat(0);
                document.getElementById('sepetKargoDestek').innerText = formatFiyat(0);
                document.getElementById('sepetKargoDestekEtiket').innerText = 'Paylaşım ve beğeni kargo desteği (kargo bedeli):';
                document.getElementById('sepetKargo').innerText = formatFiyat(0);
                document.getElementById('sepetGenelToplam').innerText = formatFiyat(0);
                document.getElementById('sepetAdet').innerText = "0";
                if (typeof kargoCubugunuYaz === "function") kargoCubugunuYaz(kumbaraYerel(0, 0));
                return;
            }
            if (typeof kargoCubugunuYaz === "function") {
                kargoCubugunuYaz(res.sepet || kumbaraYerel(res.toplam_tutar || res.ara_toplam || 0, res.kargo_destegi || 0));
            }
            document.getElementById('sepetAdet').innerText = res.urunler.length;
            const urunNet = res.toplam_tutar != null ? res.toplam_tutar : res.ara_toplam;
            const odenecek = res.net_odenecek != null ? res.net_odenecek : res.genel_toplam;
            document.getElementById('sepetAraToplam').innerText = formatFiyat(urunNet);
            document.getElementById('sepetKargoDestekEtiket').innerText = (res.kargo_destek_etiket || 'Paylaşım ve beğeni kargo desteği (kargo bedeli)') + ':';
            document.getElementById('sepetKargoDestek').innerText = formatFiyat(res.kargo_destegi || 0);
            document.getElementById('sepetKargo').innerText = formatFiyat(res.kargo_ucreti || 0);
            document.getElementById('sepetGenelToplam').innerText = formatFiyat(odenecek);
            let html = '<table class="table-custom"><thead><tr><th>Lot</th><th>Ürün Adı</th><th>Tutar</th></tr></thead><tbody>';
            res.urunler.forEach(item => {
                html += `<tr><td><b>#${escapeHtml(item.lot)}</b></td><td>${escapeHtml(item.ad)}</td><td style="color:#34d399; font-weight:bold;">${formatFiyat(item.fiyat)}</td></tr>`;
            });
            html += '</tbody></table>';
            listDiv.innerHTML = html;
        });
    }

    function openGecmisModal() { 
        playUserClickSound(); 
        if (!kullaniciGirisKontrol()) return; 
        document.getElementById('gecmisModal').style.display = 'flex'; 
        gecmisVerileriniGetir(); 
    }
    
    function gecmisVerileriniGetir() {
        const targetUrl = kullaniciId ? `/siparis-gecmisi/${kullaniciId}` : `/siparis-gecmisi/0?ad=${encodeURIComponent(kullaniciAdi)}`;
        fetch(targetUrl, { cache: "no-store", credentials: "same-origin" }).then(async r => {
            const res = await r.json().catch(() => ({}));
            return { ok: r.ok, status: r.status, res };
        }).then(({ ok, status, res }) => {
            const listDiv = document.getElementById('gecmisUrunlerListesi');
            if (status === 401 || (res && res.oturum_gerekli)) {
                listDiv.innerHTML = '<p style="color:#f59e0b; font-size:10px; padding:8px 0;">Oturumunuz sona erdi, lütfen tekrar giriş yapın.</p>';
                document.getElementById('gecmisToplamHarcama').innerText = formatFiyat(0);
                return;
            }
            const liste = (res && (res.siparisler || res.urunler)) || [];
            if (!ok || !res || !res.success || liste.length === 0) {
                listDiv.innerHTML = '<p style="color:var(--text-muted); font-size:9px; padding:8px 0;">Tamamlanmış sipariş geçmişiniz bulunmuyor.</p>';
                document.getElementById('gecmisToplamHarcama').innerText = formatFiyat(0);
                return;
            }
            const toplam = res.toplam_harcama != null ? res.toplam_harcama : (res.ara_toplam || 0);
            document.getElementById('gecmisToplamHarcama').innerText = formatFiyat(toplam);
            let html = '<table class="table-custom"><thead><tr><th>Lot / No</th><th>Ürün</th><th>Durum</th><th>Fiyat</th></tr></thead><tbody>';
            liste.forEach(item => {
                const takip = item.kargo_takip ? ` (${escapeHtml(item.kargo_takip)})` : '';
                html += `<tr><td>#${escapeHtml(item.lot || item.siparis_no || '-')}</td><td>${escapeHtml(item.ad)}</td><td><small>${escapeHtml(item.durum || 'Onaylandı')}${takip}</small></td><td style="color:var(--accent-gold); font-weight:bold;">${formatFiyat(item.fiyat)}</td></tr>`;
            });
            html += '</tbody></table>';
            listDiv.innerHTML = html;
        }).catch(() => {});
    }

    function onTeklifGonder() {
        playUserClickSound();
        if (!kullaniciGirisKontrol()) return;
        let urunId = secilenArsivUrunId;
        let teklifMiktari = parseFloat(document.getElementById('onTeklifMiktari').value);
        if(!urunId || isNaN(teklifMiktari) || teklifMiktari <= 0) return alert("Geçerli teklif girin!");

        const secilenUrun = sonBulunanUrunler.find(u => String(u.id) === String(urunId));
        let tabanFiyat = secilenUrun ? parseFloat(secilenUrun.fiyat || 0) : 0;

        if (tabanFiyat > 0 && teklifMiktari >= (tabanFiyat * 5)) {
            let onay = confirm(
                `⚠️ DİKKAT: Açılış fiyatı ${tabanFiyat.toLocaleString('tr-TR')} TL olan bu esere ` +
                `${teklifMiktari.toLocaleString('tr-TR')} TL ön teklif veriyorsunuz (5 katından fazla).\n\n` +
                `Bu tutarı onaylıyor musunuz?`
            );
            if (!onay) return;
        }

        fetch('/on-teklif-ver', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({ 
                dukkan: aktifDukkan,
                urun_id: urunId, 
                musteri_id: kullaniciId,
                musteri_adi: kullaniciAdi,
                teklif: teklifMiktari,
                cihaz_kodu: cihazKimligi()
            })
        }).then(res => res.json()).then(d => {
            if (onOdemeYanitiMi(d)) return;
            if (d.success) {
                yuzerCanliTeklifBildir();
                alert(d.mesaj || "Ön teklif başarıyla kaydedildi.");
                document.getElementById('onTeklifMiktari').value = "";
            } else {
                alert(d.mesaj);
            }
        });
    }

    function kayitOlModal() {
        playUserClickSound();
        let ad = document.getElementById('k_ad').value.trim();
        let tel = document.getElementById('k_tel').value.trim();
        let mail = document.getElementById('k_mail').value.trim();
        let adres = document.getElementById('k_adres').value.trim();
        const buton = document.getElementById('kayitOlButonu');

        if (!ad || !tel || !mail) return alert("Lütfen Ad, Telefon ve E-posta alanlarını eksiksiz doldurun");
        const sozlesme = document.getElementById('k_sozlesme');
        if (!sozlesme || !sozlesme.checked) return alert("Mezat şartnamesini okudum, kabul ediyorum kutusunu işaretleyin");
        if (buton) {
            buton.disabled = true;
            buton.textContent = "Kaydediliyor...";
        }

        fetch('/kayit', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({ ad, ad_soyad: ad, tel, telefon: tel, mail, email: mail, adres, sozlesme: true, cihaz_kodu: cihazKimligi() })
        }).then(res => res.json()).then(d => {
            if (d && d.ban) {
                banEkrani(d.mesaj || d.message);
                if (buton) { buton.disabled = false; buton.textContent = "💾 Onayla & Kaydol"; }
                return;
            }
            if (d && d.dogrulama_gerekli) {
                kullaniciId = parseInt(d.musteri_id, 10) || null;
                kullaniciAdi = ad;
                kullaniciTel = tel;
                kullaniciDogrulandi = false;
                if (d.musteri_id) localStorage.setItem('halic_antik_id', d.musteri_id);
                localStorage.setItem('halic_antik_ad', ad);
                localStorage.setItem('halic_antik_tel', tel);
                localStorage.setItem('halic_antik_mail', mail);
                localStorage.setItem('halic_antik_dogrulandi', '0');
                localStorage.setItem('halic_otp_bekliyor', '1');
                closeModal('authRegisterModal');
                dogrulamaPenceresiniAc();
                const satir = document.getElementById('testKodSatiri');
                if (satir) satir.textContent = d.test_kod ? ('Test kodu: ' + d.test_kod) : 'E-postanıza gelen 6 haneli doğrulama kodunu girin.';
                if (buton) { buton.disabled = false; buton.textContent = "💾 Onayla & Kaydol"; }
                return;
            }
            const oldu = d && (d.status === "success" || d.success);
            if (!oldu) {
                alert((d && (d.message || d.mesaj)) || "Kayıt tamamlanamadı.");
                if (buton) {
                    buton.disabled = false;
                    buton.textContent = "💾 Onayla & Kaydol";
                }
                return;
            }
            const kisi = d.user || d || {};
            const kayitId = kisi.id || d.user && d.user.id || d.id || d.musteri_id || "";
            const kayitAd = kisi.ad_soyad || d.ad_soyad || kisi.ad || ad;
            const kayitTel = kisi.telefon || kisi.tel || tel;
            const kayitMail = kisi.email || kisi.mail || mail;
            const kayitAdres = kisi.adres || adres;
            localStorage.setItem('kullanici_id', kayitId);
            localStorage.setItem('musteri_id', kayitId);
            localStorage.setItem('kullanici_adi', kayitAd);
            localStorage.setItem('kullanici_tel', kayitTel);
            localStorage.setItem('giris_yapildi', 'true');
            sessionStorage.setItem('kullanici_id', kayitId);
            sessionStorage.setItem('musteri_id', kayitId);
            sessionStorage.setItem('kullanici_adi', kayitAd);
            sessionStorage.setItem('kullanici_tel', kayitTel);
            sessionStorage.setItem('giris_yapildi', 'true');
            localStorage.setItem('halic_antik_ad', kayitAd);
            localStorage.setItem('halic_antik_tel', kayitTel);
            localStorage.setItem('halic_antik_mail', kayitMail);
            localStorage.setItem('halic_antik_adres', kayitAdres);
            localStorage.setItem('halic_antik_id', kayitId);
            localStorage.setItem('halic_antik_dogrulandi', '1');
            sessionStorage.setItem('halic_antik_id', kayitId);
            sessionStorage.setItem('halic_antik_ad', kayitAd);
            sessionStorage.setItem('halic_antik_tel', kayitTel);
            sessionStorage.setItem('halic_antik_mail', kayitMail);
            sessionStorage.setItem('halic_antik_adres', kayitAdres);
            window.currentUser = kisi.id ? kisi : { id: kayitId, ad_soyad: kayitAd, telefon: kayitTel, email: kayitMail };
            window.mevcutKullanici = window.currentUser;
            kullaniciId = parseInt(kayitId, 10) || null;
            kullaniciAdi = kayitAd;
            kullaniciTel = kayitTel;
            kullaniciMail = kayitMail;
            kullaniciDogrulandi = true;
            const gosterge = document.getElementById('aktifKullaniciGosterge');
            if (gosterge) gosterge.innerText = kayitAd;
            const kayitPencere = document.getElementById('kayitModal') || document.getElementById('authRegisterModal');
            if (kayitPencere) kayitPencere.style.display = 'none';
            closeModal('authRegisterModal');
            window.location.reload();
        }).catch(function () {
            alert("Kayıt sunucusuna ulaşılamadı.");
            if (buton) {
                buton.disabled = false;
                buton.textContent = "💾 Onayla & Kaydol";
            }
        });
    }

    function openRegisterModal() {
        playUserClickSound();
        if (!kullaniciGirisKontrol()) {
            document.getElementById('authRegisterModal').style.display = 'flex';
        } else {
            document.getElementById('p_ad').value = kullaniciAdi;
            document.getElementById('p_tel').value = kullaniciTel || '';
            document.getElementById('p_mail').value = kullaniciMail || '';
            document.getElementById('p_adres').value = localStorage.getItem('halic_antik_adres') || '';
            document.getElementById('profileModal').style.display = 'flex';
        }
    }

    function profilGuncelle() {
        playUserClickSound();
        let yeniAd = document.getElementById('p_ad').value.trim();
        let tel = document.getElementById('p_tel').value.trim();
        let mail = document.getElementById('p_mail').value.trim();
        let adres = document.getElementById('p_adres').value.trim();
        if (!yeniAd || !tel) return alert("Ad ve telefon zorunludur.");
        if (!kullaniciId) return alert("Önce kayıt olun.");

        fetch('/profil-guncelle', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                musteri_id: kullaniciId,
                ad: yeniAd,
                tel: tel,
                mail: mail,
                adres: adres,
                cihaz_kodu: cihazKimligi()
            })
        }).then(res => res.json()).then(d => {
            if (!d.success) {
                alert(d.mesaj || "Profil güncellenemedi.");
                return;
            }
            localStorage.setItem('halic_antik_ad', yeniAd);
            localStorage.setItem('halic_antik_tel', tel);
            localStorage.setItem('halic_antik_mail', mail);
            localStorage.setItem('halic_antik_adres', adres);
            kullaniciAdi = yeniAd;
            kullaniciTel = tel;
            kullaniciMail = mail;
            document.getElementById('aktifKullaniciGosterge').innerText = yeniAd;
            closeModal('profileModal');
            alert(d.mesaj || "Profil başarıyla güncellendi.");
            sepetAdediGuncelle();
        }).catch(function () {
            alert("Profil sunucusuna ulaşılamadı.");
        });
    }

    function oturumKalintilariniSil() {
        try { localStorage.clear(); } catch (e) {}
        try { sessionStorage.clear(); } catch (e) {}
        document.cookie.split(";").forEach(function (parca) {
            const ad = parca.split("=")[0].trim();
            if (!ad) return;
            document.cookie = ad + "=;expires=Thu, 01 Jan 1970 00:00:00 GMT;path=/";
        });
    }

    function hesabiTamamenSil() {
        if (!confirm("Hesabınızı sıfırlayıp yeniden kayıt olmak istiyor musunuz?")) return;
        const id = kullaniciId;
        const istek = id
            ? fetch('/hesap_sifirla', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                credentials: 'same-origin',
                body: JSON.stringify({ musteri_id: id })
            })
            : Promise.resolve({ ok: true, json: () => Promise.resolve({ success: true }) });
        istek
            .then(async function (r) {
                const veri = r && typeof r.json === 'function' ? await r.json().catch(() => ({})) : {};
                if (r && r.ok === false && (!veri || !veri.success)) {
                    throw new Error((veri && veri.mesaj) || "Hesap sıfırlanamadı.");
                }
                oturumKalintilariniSil();
                window.location.reload();
            })
            .catch(function (err) {
                alert((err && err.message) || "Hesap sıfırlanırken bağlantı hatası oluştu.");
            });
    }

    function elestiriGonder() {
        playUserClickSound();
        if (!kullaniciId || !kullaniciDogrulandi) {
            alert("Görüş bildirmek için giriş yapmalısınız");
            const kayit = document.getElementById('authRegisterModal');
            if (!kullaniciId && kayit) kayit.style.display = 'flex';
            else dogrulamaPenceresiniAc();
            return;
        }
        const hedef = document.getElementById('elestiri_hedef');
        const kutu = document.getElementById('elestiri_mesaj');
        const mesaj = (kutu ? kutu.value : '').trim();
        if (mesaj.length < 3) return alert("Eleştirinizi birkaç kelimeyle yazın.");
        fetch('/elestiri-gonder', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                dukkan: aktifDukkan,
                musteri: kullaniciAdi || "Misafir",
                musteri_id: kullaniciId,
                hedef: hedef ? hedef.value : "Mezat",
                mesaj: mesaj
            })
        }).then(r => r.json()).then(d => {
            if (d.ban) banEkrani(d.mesaj);
            else if (d.kayit_gerekli) alert(d.mesaj || "Görüş bildirmek için giriş yapmalısınız");
            else alert(d.mesaj || "İletildi.");
            if (d.success && kutu) kutu.value = "";
        }).catch(() => alert("Eleştiri iletilemedi."));
    }

    function sikayetGonder() {
        playUserClickSound();
        if (!kullaniciId || !kullaniciDogrulandi) {
            alert("Görüş bildirmek için giriş yapmalısınız");
            const kayit = document.getElementById('authRegisterModal');
            if (!kullaniciId && kayit) kayit.style.display = 'flex';
            else dogrulamaPenceresiniAc();
            return;
        }
        let tur = document.getElementById('fb_tur').value;
        let konu = document.getElementById('fb_konu').value.trim();
        let mesaj = document.getElementById('fb_mesaj').value.trim();
        if(!konu || !mesaj) return alert("Lütfen konu ve mesaj alanlarını doldurun!");

        fetch('/sikayet-gonder', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            credentials: 'same-origin',
            body: JSON.stringify({ 
                dukkan: aktifDukkan, 
                kullanici_id: kullaniciId,
                kullanici: kullaniciAdi || "Misafir", 
                tur: tur,
                konu: konu,
                mesaj: mesaj
            })
        }).then(res => res.json()).then(d => {
            if (!d.success) {
                if (d.ban) banEkrani(d.mesaj);
                else alert(d.mesaj || "Bildirim iletilemedi.");
                return;
            }
            document.getElementById('fb_konu').value = "";
            document.getElementById('fb_mesaj').value = "";
            alert(d.mesaj || "Bildiriminiz mezat yönetimine iletildi.");
            closeModal('feedbackModal');
        }).catch(() => alert("Bildirim gönderilirken bağlantı hatası oluştu."));
    }

    function openFeedbackModal() { playUserClickSound(); document.getElementById('feedbackModal').style.display = 'flex'; }
    
    function sepettenOdemeyeGec() {
        closeModal('sepetModal');
        openPosModalDirect();
    }

    function openPosModalDirect() {
        playUserClickSound();
        if (!kullaniciGirisKontrol()) return;

        const sepetUrl = kullaniciId ? `/sepet-getir/${kullaniciId}` : `/sepet-getir/0?ad=${encodeURIComponent(kullaniciAdi)}`;
        fetch(sepetUrl, { cache: "no-store", credentials: "same-origin" })
            .then(r => r.json().catch(() => ({})))
            .then(sepet => {
                if (sepet && sepet.success) {
                    const liste = Array.isArray(sepet.urunler) ? sepet.urunler : [];
                    const ara = Number(sepet.toplam_tutar != null ? sepet.toplam_tutar : (sepet.ara_toplam || 0)) || 0;
                    const kargo = Number(sepet.kargo_ucreti || 0) || 0;
                    const destek = Number(sepet.kargo_destegi || 0) || 0;
                    const net = Number(sepet.net_odenecek != null ? sepet.net_odenecek : (sepet.genel_toplam != null ? sepet.genel_toplam : (ara + kargo - destek))) || 0;
                    try {
                        localStorage.setItem('halic_pos_sepet', JSON.stringify({
                            musteri_id: kullaniciId,
                            ad: kullaniciAdi,
                            tel: kullaniciTel,
                            urunler: liste,
                            ara_toplam: ara,
                            kdv_tutari: 0,
                            kargo_ucreti: kargo,
                            kargo_destegi: destek,
                            kargo_destek_yuzde: Number(sepet.kargo_destek_yuzde || 0) || 0,
                            kargo_destek_etiket: sepet.kargo_destek_etiket || 'Paylaşım ve beğeni kargo desteği (kargo bedeli)',
                            genel_toplam: net
                        }));
                    } catch (e) {}
                }
            })
            .catch(() => {})
            .finally(() => {
                fetch('/odeme-baslat', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    credentials: 'same-origin',
                    body: JSON.stringify({
                        musteri_id: kullaniciId,
                        ad: kullaniciAdi,
                        tel: kullaniciTel
                    })
                }).then(r => r.json()).then(res => {
                    if (res.success && res.yonlendir) {
                        window.location.href = res.yonlendir;
                    } else {
                        alert(res.mesaj || "Ödeme başlatılamadı.");
                    }
                }).catch(() => {
                    alert("Ödeme servisiyle bağlantı kurulamadı.");
                });
            });
    }

    function closeModal(id) {
        playUserClickSound();
        if (id === 'rehberModal') rehberKilavuzSesiniKapat();
        const kutu = document.getElementById(id);
        if (kutu) kutu.style.display = 'none';
        if (id === 'sepetModal' || id === 'gecmisModal' || id === 'profileModal' || id === 'authRegisterModal' || id === 'feedbackModal' || id === 'posModal') {
            menuGeriGetir();
        }
    }

    function sesliDinle() {
        playUserClickSound();
    }

    function urunYapisalVeri(urun) {
        const etiket = document.getElementById('urunJsonLd');
        const ogUrl = document.querySelector('meta[property="og:url"]');
        const ogTitle = document.querySelector('meta[property="og:title"]');
        const ogImage = document.querySelector('meta[property="og:image"]');
        const ogDesc = document.querySelector('meta[property="og:description"]');
        const kanonik = 'https://hamidocanli.com/?dukkan=' + encodeURIComponent(aktifDukkan || 'diger');
        if (ogUrl) ogUrl.setAttribute('content', kanonik);
        if (!urun) {
            if (etiket) {
                etiket.textContent = JSON.stringify({
                    '@context': 'https://schema.org',
                    '@type': 'BroadcastEvent',
                    name: ((dukkanlar[aktifDukkan] && dukkanlar[aktifDukkan].ad) || 'HAMİDOCANLI') + ' Canlı Mezat',
                    isLiveBroadcast: true,
                    url: kanonik
                });
            }
            return;
        }
        const ad = 'LOT #' + (urun.lot || '') + ' - ' + (urun.ad || '');
        const fiyat = Number(urun.guncel_fiyat || urun.fiyat || 0);
        const gorselHam = (urun.fotograflar && urun.fotograflar[0]) || '/static/img/varsayilan_urun.png';
        const gorsel = /^https?:\/\//i.test(gorselHam) ? gorselHam : ('https://hamidocanli.com' + (gorselHam.charAt(0) === '/' ? gorselHam : '/' + gorselHam));
        const aciklamaHam = (urun.tanitim_yazisi || 'HAMİDOCANLI canlı mezat eseri').slice(0, 180);
        const aciklama = window.canliYayinBuDukkan ? (aciklamaHam + ' Şu an canlı mezattayız.').slice(0, 200) : aciklamaHam;
        const baslik = window.canliYayinBuDukkan ? ('🔴 CANLI | ' + ad) : ad;
        const yayinAdi = (sonCanliYayin && sonCanliYayin.yayin_basligi) || baslik;
        document.title = baslik + ' | HAMİDOCANLI Mezat';
        const desc = document.querySelector('meta[name="description"]');
        if (desc) desc.setAttribute('content', aciklama);
        if (ogTitle) ogTitle.setAttribute('content', baslik);
        if (ogImage) ogImage.setAttribute('content', gorsel);
        if (ogDesc) ogDesc.setAttribute('content', aciklama);
        ['twitter:title', 'twitter:description', 'twitter:image'].forEach(function (adim, sira) {
            const et = document.querySelector('meta[name="' + adim + '"]');
            if (!et) return;
            et.setAttribute('content', sira === 0 ? baslik : (sira === 1 ? aciklama : gorsel));
        });
        if (etiket) {
            etiket.textContent = JSON.stringify({
                '@context': 'https://schema.org',
                '@graph': [
                    {
                        '@type': 'Product',
                        name: ad,
                        description: aciklama,
                        image: gorsel,
                        sku: String(urun.lot || urun.id || ''),
                        offers: {
                            '@type': 'Offer',
                            priceCurrency: 'TRY',
                            price: fiyat,
                            availability: 'https://schema.org/InStock',
                            url: kanonik
                        }
                    },
                    {
                        '@type': 'BroadcastEvent',
                        name: yayinAdi,
                        description: aciklama,
                        isLiveBroadcast: true,
                        startDate: (sonCanliYayin && sonCanliYayin.baslangic_zamani) || undefined,
                        url: kanonik,
                        image: gorsel,
                        broadcastOfEvent: {
                            '@type': 'Event',
                            name: baslik,
                            eventAttendanceMode: 'https://schema.org/OnlineEventAttendanceMode',
                            eventStatus: 'https://schema.org/EventScheduled',
                            location: {'@type': 'VirtualLocation', url: kanonik}
                        }
                    }
                ]
            });
        }
    }

    function whatsappPaylas() {
        playUserClickSound();
        const baslik = (document.getElementById('aktif_baslik') || {}).innerText || 'HAMİDOCANLI';
        const metin = baslik + ' ' + window.location.href;
        window.open('https://wa.me/?text=' + encodeURIComponent(metin), '_blank');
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

    function davetKartiDurumYaz(metin) {
        var durum = document.getElementById("davetKartiDurum");
        if (durum) durum.textContent = metin || "";
    }

    function davetKartiKopyala() {
        playUserClickSound();
        var metin = DAVET_KARTI_METNI;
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
        if (oldu) {
            davetKartiDurumYaz("Kart kopyalandı. Bağlantılar tam https adresidir.");
            return;
        }
        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(metin).then(function () {
                davetKartiDurumYaz("Kart kopyalandı. Bağlantılar tam https adresidir.");
            }).catch(function () {
                davetKartiDurumYaz("Kopyalanamadı. Kart metnini basılı tutup seçin.");
            });
            return;
        }
        davetKartiDurumYaz("Kopyalanamadı. Kart metnini basılı tutup seçin.");
    }

    function davetKartiWhatsapp() {
        playUserClickSound();
        window.open("https://wa.me/?text=" + encodeURIComponent(DAVET_KARTI_METNI), "_blank");
    }

    let rehberAdim = 1;
    function rehberVurguyuTemizle() {
        document.querySelectorAll('.rehber-vurgu').forEach(function (el) { el.classList.remove('rehber-vurgu'); });
    }
    function rehberVurgula() {
        rehberVurguyuTemizle();
        const harita = {
            1: ['btnGenelMenu', 'shopNavBar'],
            2: ['btnCanliMuzikToggle', 'btnDinleKisa'],
            3: ['btnYuzdeOn'],
            4: ['btnSerbestPey'],
            5: ['btnHemenAl'],
            6: ['sepetAdet', 'btnPosFooter']
        };
        (harita[rehberAdim] || []).forEach(function (id) {
            const el = document.getElementById(id);
            if (el) el.classList.add('rehber-vurgu');
        });
        document.querySelectorAll('#rehberAdimlar [data-rehber]').forEach(function (li) {
            const secili = li.getAttribute('data-rehber') === String(rehberAdim);
            li.classList.toggle('rehber-vurgu', secili);
            if (secili && li.scrollIntoView) li.scrollIntoView({ block: 'nearest' });
        });
    }
    function rehberAdimSayisi() {
        const adet = document.querySelectorAll('#rehberAdimlar [data-rehber]').length;
        return adet > 0 ? adet : 5;
    }
    function kayitliZiyaretciMi() {
        if (kullaniciId) return true;
        const id = localStorage.getItem('halic_antik_id')
            || localStorage.getItem('kullanici_id')
            || localStorage.getItem('musteri_id');
        return !!(id && id !== 'null' && id !== 'undefined');
    }
    function nasilKullanilirAc() {
        playUserClickSound();
        const menu = document.getElementById('genelMenu');
        if (menu && menu.classList.contains('acik')) genelMenuAcKapa();
        rehberAdim = 1;
        const kutu = document.getElementById('rehberModal');
        if (kutu) kutu.style.display = 'flex';
        rehberVideoAlaniniKur();
        rehberVurgula();
        rehberAdiminiOynat();
    }
    function rehberMetniniTemizle(ham) {
        var s = String(ham || "");
        s = s.replace(/%XX/gi, "belirlenen yüzde");
        s = s.replace(/%\s*(\d+)/g, "yüzde $1");
        s = s.replace(/[\uD800-\uDBFF][\uDC00-\uDFFF]/g, " ");
        s = s.replace(/[\u2600-\u27BF\uFE0F\u200D]/g, " ");
        s = s.replace(/[^\w\sÇĞİÖŞÜçğıöşü.,!?:;'\-]/g, " ");
        s = s.replace(/_/g, " ");
        return s.replace(/\s+/g, " ").trim();
    }
    function rehberKartiMetni(kart) {
        if (!kart) return "";
        var paragraf = kart.querySelector("p");
        var ham = paragraf ? (paragraf.innerText || paragraf.textContent || "") : (kart.innerText || "");
        return rehberMetniniTemizle(ham);
    }
    function rehberAdiminiOynat() {
        var durum = document.getElementById('rehberDurum');
        var kart = document.querySelector('#rehberAdimlar [data-rehber="' + rehberAdim + '"]');
        var metin = rehberKartiMetni(kart);
        if (!metin) {
            sunucuTtsDurdur();
            if (durum) durum.textContent = "Adım metni ekranda duruyor.";
            return;
        }
        rehberSesNesil += 1;
        var nesil = rehberSesNesil;
        rehberCanliSesiBeklet();
        if (durum) durum.textContent = "Adım " + rehberAdim + " okunuyor.";
        sunucuTtsCal(metin, "", function () {
            if (nesil !== rehberSesNesil) return;
            rehberCanliSesiSurdur();
            if (durum) durum.textContent = "Adım " + rehberAdim + " sesi bitti.";
        });
    }
    function rehberSonraki() {
        const adet = rehberAdimSayisi();
        rehberAdim = rehberAdim >= adet ? 1 : rehberAdim + 1;
        rehberVurgula();
        rehberAdiminiOynat();
    }
    function rehberKapat() {
        const menuden = menuGeriDon;
        rehberVurguyuTemizle();
        const kutu = document.getElementById('rehberModal');
        if (kutu) kutu.style.display = 'none';
        rehberKilavuzSesiniKapat();
        if (menuden) menuGeriGetir();
        if (!kayitliZiyaretciMi()) {
            const kayit = document.getElementById('authRegisterModal');
            if (kayit) kayit.style.display = 'flex';
        }
    }

    const REHBER_VIDEO_URL = "";
    var rehberDurdurulanlar = [];
    var rehberSesNesil = 0;

    function rehberKilavuzMetni() {
        var parcalar = [];
        document.querySelectorAll("#rehberAdimlar [data-rehber]").forEach(function (kart) {
            var yazi = rehberKartiMetni(kart);
            if (yazi) parcalar.push(yazi);
        });
        return parcalar.join(" ");
    }

    function rehberCanliSesiBeklet() {
        [currentAudio, moderatorAkisSesi, window.aktifSes, document.getElementById("stageVideo")].forEach(function (el) {
            if (!el || el.paused || rehberDurdurulanlar.indexOf(el) !== -1) return;
            try {
                el.pause();
                rehberDurdurulanlar.push(el);
            } catch (e) {}
        });
    }

    function rehberCanliSesiSurdur() {
        var liste = rehberDurdurulanlar.splice(0, rehberDurdurulanlar.length);
        liste.forEach(function (el) {
            try {
                if (!el || !el.paused) return;
                var oynat = el.play();
                if (oynat && typeof oynat.catch === "function") oynat.catch(function () {});
            } catch (e) {}
        });
    }

    function rehberVideosunuDurdur() {
        var video = document.getElementById("rehberVideo");
        if (!video) return;
        try { video.pause(); } catch (e) {}
    }

    function rehberKilavuzSesiniKapat() {
        rehberSesNesil += 1;
        rehberVideosunuDurdur();
        sunucuTtsDurdur();
        rehberCanliSesiSurdur();
    }

    function rehberKilavuzuDurdur() {
        rehberKilavuzSesiniKapat();
        var durum = document.getElementById("rehberDurum");
        if (durum) durum.textContent = "Kılavuz sesi durduruldu.";
    }

    function rehberKilavuzuSesliDinle() {
        var durum = document.getElementById("rehberDurum");
        var metin = rehberKilavuzMetni();
        if (!metin) {
            if (durum) durum.textContent = "Aşağıdaki adımları okuyabilirsiniz.";
            return;
        }
        rehberSesNesil += 1;
        var nesil = rehberSesNesil;
        rehberCanliSesiBeklet();
        if (durum) durum.textContent = "Kılavuz Türkçe okunuyor.";
        sunucuTtsCal(metin, "", function () {
            if (nesil !== rehberSesNesil) return;
            rehberCanliSesiSurdur();
            if (durum) durum.textContent = "Kılavuz sesi bitti.";
        });
    }

    function rehberYoutubeEmbed(url) {
        var id = "";
        var kisa = String(url).match(/youtu\.be\/([A-Za-z0-9_-]{6,})/);
        var izle = String(url).match(/[?&]v=([A-Za-z0-9_-]{6,})/);
        var gomulu = String(url).match(/youtube\.com\/embed\/([A-Za-z0-9_-]{6,})/);
        if (kisa) id = kisa[1];
        else if (izle) id = izle[1];
        else if (gomulu) id = gomulu[1];
        return id ? ("https://www.youtube.com/embed/" + id) : "";
    }

    function rehberVideoAlaniniKur() {
        var alan = document.getElementById("rehberVideoAlani");
        if (!alan) return;
        var url = String(REHBER_VIDEO_URL || "").trim();
        if (!url) {
            alan.innerHTML = '<div style="background:#1e293b; color:#fef08a; border:1px solid #334155; border-radius:10px; padding:10px 12px; font-size:14px; line-height:1.45;">🎥 Video Rehber Yakında Eklenecek — Şimdilik Sesli Dinleyebilir veya Aşağıdaki 6 Adımı İnceleyebilirsiniz</div>';
            return;
        }
        var embed = rehberYoutubeEmbed(url);
        if (embed) {
            alan.innerHTML = '<div style="position:relative; width:100%; padding-top:56.25%; background:#000; border-radius:10px; overflow:hidden;"><iframe src="' + embed + '" title="Kullanma kılavuzu" style="position:absolute; inset:0; width:100%; height:100%; border:0;" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowfullscreen></iframe></div>';
            return;
        }
        if (/\.mp4(\?|#|$)/i.test(url)) {
            var src = url.replace(/"/g, "%22");
            alan.innerHTML = '<video id="rehberVideo" controls playsinline preload="metadata" style="width:100%; max-height:42vh; border-radius:10px; background:#000;" src="' + src + '"></video>';
            return;
        }
        alan.innerHTML = '<div style="background:#1e293b; color:#fef08a; border:1px solid #334155; border-radius:10px; padding:10px 12px; font-size:14px; line-height:1.45;">🎥 Video Rehber Yakında Eklenecek — Şimdilik Sesli Dinleyebilir veya Aşağıdaki 6 Adımı İnceleyebilirsiniz</div>';
    }
    rehberVideoAlaniniKur();

    function icerikMaddeleriniCiz(hedefId, maddeler) {
        const kutu = document.getElementById(hedefId);
        if (!kutu || !maddeler || !maddeler.length) return;
        if (hedefId === 'rehberAdimlar') return;
        kutu.innerHTML = maddeler.map(function (m) {
            return '<h3>' + escapeHtml(m.baslik || '') + '</h3><p>' + escapeHtml(m.metin || '') + '</p>';
        }).join('');
    }

    function icerikKaynaklariniYukle() {
        fetch('/icerik-maddeleri?tur=kural').then(function (r) { return r.json(); }).then(function (data) {
            if (data && data.maddeler && data.maddeler.length) icerikMaddeleriniCiz('kuralMaddeleri', data.maddeler);
        }).catch(function () {});
    }
    icerikKaynaklariniYukle();

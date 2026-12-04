    document.addEventListener("click", function (olay) {
        var hedef = olay.target && olay.target.closest
            ? olay.target.closest("button, a, .btn, .shop-tab, label, [role='button'], input[type='button'], input[type='submit'], summary")
            : null;
        if (!hedef) return;
        try {
            var Ses = window.AudioContext || window.webkitAudioContext;
            if (!Ses) return;
            if (!window._adminAudioCtx || window._adminAudioCtx.state === "closed") {
                window._adminAudioCtx = new Ses();
            }
            var ctx = window._adminAudioCtx;
            var cal = function () {
                try {
                    var osc = ctx.createOscillator();
                    var kazanc = ctx.createGain();
                    osc.type = "sine";
                    osc.frequency.value = 880;
                    kazanc.gain.setValueAtTime(0.07, ctx.currentTime);
                    osc.connect(kazanc);
                    kazanc.connect(ctx.destination);
                    osc.start();
                    osc.stop(ctx.currentTime + 0.1);
                } catch (err) {}
            };
            if (ctx.state === "suspended") {
                var acilis = ctx.resume();
                if (acilis && acilis.then) acilis.then(cal).catch(function () {});
                else cal();
            } else {
                cal();
            }
        } catch (err) {}
    }, true);

    const KURUMSAL_BILGILER = {
        sirketUnvani: "HAMİDOCANLI MEZAT (Şirket Resmi Ünvanı Girilecek)",
        vergiDairesi: "Vergi Dairesi ve VKN Girilecek",
        mersisNo: "MERSİS No Girilecek",
        bankaAdi: "Banka Adı Girilecek",
        aliciAdi: "Resmi Hesap Sahibi Ünvanı Girilecek",
        iban: "TR00 0000 0000 0000 0000 0000 00",
        acikAdres: "Açık Şirket / Galeri Adresi Girilecek, İstanbul",
        haritaUrl: "https://maps.google.com/?q=Istanbul",
        telefon: "+90 (5XX) XXX XX XX",
        eposta: "info@hamidocanli.com"
    };

    function kurumsalAdminYaz(id, deger) {
        const el = document.getElementById(id);
        if (el) el.value = deger == null ? "" : String(deger);
    }

    function kurumsalAdminDoldur(kayit) {
        const bilgi = kayit || KURUMSAL_BILGILER;
        kurumsalAdminYaz("adminSirketUnvani", bilgi.sirketUnvani);
        kurumsalAdminYaz("adminVergiDairesi", bilgi.vergiDairesi);
        kurumsalAdminYaz("adminMersisNo", bilgi.mersisNo);
        kurumsalAdminYaz("adminAcikAdres", bilgi.acikAdres);
        kurumsalAdminYaz("adminHaritaUrl", bilgi.haritaUrl);
        kurumsalAdminYaz("adminTelefon", bilgi.telefon);
        kurumsalAdminYaz("adminEposta", bilgi.eposta);
        kurumsalAdminYaz("adminBankaAdi", bilgi.bankaAdi);
        kurumsalAdminYaz("adminAliciAdi", bilgi.aliciAdi);
        kurumsalAdminYaz("adminIban", bilgi.iban);
    }

    function kurumsalAdminAc() {
        if (typeof playClickSound === "function") playClickSound();
        kurumsalAdminDoldur(KURUMSAL_BILGILER);
        const durum = document.getElementById("adminIbanDurum");
        if (durum) durum.textContent = "";
        const kutu = document.getElementById("modalKurumsalBanka");
        if (kutu) kutu.style.display = "flex";
        fetch("/kurumsal-bilgiler")
            .then(function (r) { return r.json(); })
            .then(function (data) {
                if (!data || typeof data !== "object") return;
                Object.keys(KURUMSAL_BILGILER).forEach(function (alan) {
                    if (data[alan] != null) KURUMSAL_BILGILER[alan] = String(data[alan]);
                });
                kurumsalAdminDoldur(data);
            })
            .catch(function () {});
    }

    function kurumsalAdminKaydet() {
        if (typeof playClickSound === "function") playClickSound();
        const paket = {
            sirketUnvani: (document.getElementById("adminSirketUnvani") || {}).value || "",
            vergiDairesi: (document.getElementById("adminVergiDairesi") || {}).value || "",
            mersisNo: (document.getElementById("adminMersisNo") || {}).value || "",
            acikAdres: (document.getElementById("adminAcikAdres") || {}).value || "",
            haritaUrl: (document.getElementById("adminHaritaUrl") || {}).value || "",
            telefon: (document.getElementById("adminTelefon") || {}).value || "",
            eposta: (document.getElementById("adminEposta") || {}).value || "",
            bankaAdi: (document.getElementById("adminBankaAdi") || {}).value || "",
            aliciAdi: (document.getElementById("adminAliciAdi") || {}).value || "",
            iban: (document.getElementById("adminIban") || {}).value || ""
        };
        const durum = document.getElementById("adminIbanDurum");
        fetch("/admin/kurumsal-bilgiler", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(paket)
        }).then(function (r) { return r.json(); }).then(function (data) {
            if (data && data.success) {
                Object.keys(KURUMSAL_BILGILER).forEach(function (alan) {
                    if (data[alan] != null) KURUMSAL_BILGILER[alan] = String(data[alan]);
                });
                if (durum) durum.textContent = "✓ Kurumsal bilgiler kaydedildi";
                return;
            }
            if (durum) durum.textContent = (data && data.mesaj) || "Kayıt yapılamadı.";
        }).catch(function () {
            if (durum) durum.textContent = "Kayıt yapılamadı.";
        });
    }

    function kurumsalAdminKapat() {
        if (typeof playClickSound === "function") playClickSound();
        const kutu = document.getElementById("modalKurumsalBanka");
        if (kutu) kutu.style.display = "none";
    }

    function adminIbanKopyala() {
        const kutuIban = document.getElementById("adminIban");
        const iban = String((kutuIban && kutuIban.value) || KURUMSAL_BILGILER.iban || "");
        const durum = document.getElementById("adminIbanDurum");
        const bildir = function () { if (durum) durum.textContent = "✓ IBAN Kopyalandı"; };
        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(iban).then(bildir).catch(function () { bildir(); });
            return;
        }
        bildir();
    }

    function mezatSocketAdresi() {
        const host = window.location.hostname;
        if ((host === 'localhost' || host === '127.0.0.1') && window.location.port === '5000') {
            return window.location.origin;
        }
        if (host === 'localhost' || host === '127.0.0.1') return 'http://' + host + ':5000';
        return window.location.origin;
    }

    const socket = io(mezatSocketAdresi(), {
        transports: ['websocket', 'polling'],
        secure: mezatSocketAdresi().indexOf('https://') === 0,
        withCredentials: true,
        reconnection: true,
        reconnectionAttempts: Infinity,
        reconnectionDelay: 1000,
        upgrade: true,
        rememberUpgrade: true
    });
    const adminOlayImzalari = {};
    function adminImzaTemizle(simdi) {
        const anahtarlar = Object.keys(adminOlayImzalari);
        if (anahtarlar.length < 40) return;
        anahtarlar.forEach(function (anahtar) {
            if (simdi - adminOlayImzalari[anahtar] > 3000) delete adminOlayImzalari[anahtar];
        });
    }
    function adminOlayBirKez(olay, data) {
        let ham = olay;
        try { ham += "|" + JSON.stringify(data || {}); } catch (e) { ham += "|" + String(data); }
        const simdi = Date.now();
        if (adminOlayImzalari[ham] && simdi - adminOlayImzalari[ham] < 450) return false;
        adminOlayImzalari[ham] = simdi;
        adminImzaTemizle(simdi);
        return true;
    }

    let adminKararZamanlayici = null;
    function adminKararSayaciniKur(kalan, asama) {
        if (adminKararZamanlayici) {
            clearInterval(adminKararZamanlayici);
            adminKararZamanlayici = null;
        }
        if (asama !== "karar") return;
        const sn = Math.max(0, parseInt(kalan, 10) || 0);
        const durum = document.getElementById("aktifDurum");
        if (!durum) return;
        durum.classList.remove("satildi-yazi");
        durum.innerText = "Karar: " + sn + " sn";
    }

    function adminCanliLotuTemizle() {
        if (adminKararZamanlayici) {
            clearInterval(adminKararZamanlayici);
            adminKararZamanlayici = null;
        }
        const ad = document.getElementById("aktifUrunAdi");
        const fiyat = document.getElementById("aktifFiyat");
        const kazanan = document.getElementById("aktifKazanan");
        const durum = document.getElementById("aktifDurum");
        if (ad) ad.innerText = "Sahnede aktif ürün yok";
        if (fiyat) fiyat.innerText = "0 TL";
        if (kazanan) kazanan.innerText = "Yok";
        const gorsel = document.getElementById("aktifUrunGorsel");
        if (gorsel) {
            gorsel.style.display = "none";
            gorsel.removeAttribute("src");
        }
        if (durum) {
            durum.classList.remove("satildi-yazi");
            durum.innerText = "Bekliyor";
        }
    }

    function yoneticiOdayaGir() {
        socket.emit("join_admin");
        const kod = (typeof seciliDukkan === "string" && seciliDukkan) ? seciliDukkan : "diger";
        socket.emit("join_dukkan", { dukkan: kod, isim: "Yonetici" });
        if (kod !== "diger") {
            socket.emit("join_dukkan", { dukkan: "diger", isim: "Yonetici", dinle: true });
        }
        if (typeof kameraYayininiYenile === "function") kameraYayininiYenile();
        if (typeof digerYayinSesIzleriniUygula === "function") digerYayinSesIzleriniUygula();
    }
    socket.on("connect", yoneticiOdayaGir);
    if (socket.io && socket.io.on) socket.io.on("reconnect", yoneticiOdayaGir);

    let adminSesAcik = false;
    let currentAudio = null;
    let sonSesImza = "";
    let sonSesAni = 0;

    function calanSesiDurdur() {
        if (currentAudio) {
            currentAudio.onended = null;
            currentAudio.onerror = null;
            try {
                currentAudio.pause();
                currentAudio.currentTime = 0;
            } catch (e) {}
            currentAudio.src = "";
            currentAudio = null;
        }
        if (window.aktifSes) {
            try {
                window.aktifSes.pause();
                window.aktifSes.currentTime = 0;
            } catch (e) {}
            window.aktifSes = null;
        }
    }

    function sesKaynagi(data) {
        let url = (data && data.audio_url) || "";
        if (url && window.location.protocol === "https:" && url.indexOf("http://") === 0) {
            url = "https://" + url.slice("http://".length);
        }
        if (url) return url;
        if (data && data.audio_base64) return "data:audio/mp3;base64," + data.audio_base64;
        return "";
    }

    function anonsuCal(data) {
        const imza = String((data && (data.nesil || data.audio_url || "")) || "");
        const simdi = Date.now();
        if (imza && imza === sonSesImza && simdi - sonSesAni < 2000) return;
        sonSesImza = imza;
        sonSesAni = simdi;
        const kaynak = sesKaynagi(data);
        if (!kaynak) return;
        calanSesiDurdur();
        const audio = new Audio(kaynak);
        currentAudio = audio;
        window.aktifSes = audio;
        audio.dataset.tur = (data && data.tur) || "";
        audio.play().catch(function (e) { console.log("Ses oynatma engeli:", e); });
    }

    let digerSpikerSessiz = false;

    function digerSpikerOdasiMi() {
        let hedef = "tumu";
        try { hedef = rejiHedefKodu(); } catch (e) { hedef = "tumu"; }
        if (hedef === "diger") return true;
        return typeof seciliDukkan === "string" && seciliDukkan === "diger";
    }

    function digerSpikerKorunanTur(tur) {
        return tur === "satis" || tur === "zafer" || tur === "sahne" || tur === "yeni_urun";
    }

    function digerSpikerDugmesiniCiz() {
        const btn = document.getElementById("btnDigerSpiker");
        if (!btn) return;
        const gorunur = digerSpikerOdasiMi();
        btn.hidden = !gorunur;
        btn.disabled = !gorunur;
        if (digerSpikerSessiz) {
            btn.textContent = "Spiker: OFF";
            btn.style.background = "#7f1d1d";
            btn.style.color = "#fecaca";
        } else {
            btn.textContent = "Spiker: ON";
            btn.style.background = "#166534";
            btn.style.color = "#dcfce7";
        }
    }

    function digerSpikerAdminSesiniKes() {
        if (typeof seciliDukkan !== "string" || seciliDukkan !== "diger") return;
        const tur = currentAudio && currentAudio.dataset ? currentAudio.dataset.tur : "";
        if (!digerSpikerKorunanTur(tur)) calanSesiDurdur();
    }

    function digerSpikerDurumunuUygula(data) {
        if (!data || data.dukkan !== "diger") return;
        digerSpikerSessiz = !!data.sessiz;
        digerSpikerDugmesiniCiz();
        if (digerSpikerSessiz) digerSpikerAdminSesiniKes();
    }

    function digerMikrofonOdasiMi() {
        let hedef = "tumu";
        try { hedef = rejiHedefKodu(); } catch (e) { hedef = "tumu"; }
        if (hedef === "diger") return true;
        return typeof seciliDukkan === "string" && seciliDukkan === "diger";
    }

    function digerMikrofonDurumunuBildir() {
        if (!digerMikrofonOdasiMi() || !socket) return;
        const rejiKapali = typeof digerRejiMute !== "undefined" && !!digerRejiMute;
        socket.emit("diger_mikrofon_durum", {
            dukkan: "diger",
            mic_kapali: rejiKapali
        });
    }

    function digerYayinSesIzleriniUygula() {
        if (!digerMikrofonOdasiMi()) return;
        const rejiKapali = typeof digerRejiMute !== "undefined" && !!digerRejiMute;
        const acik = !rejiKapali;
        let patronDahil = false;
        try { patronDahil = rejiHedefKodu() === "diger"; } catch (e) { patronDahil = false; }
        function yaz(akis) {
            if (!akis || !akis.getAudioTracks) return;
            akis.getAudioTracks().forEach(function (iz) {
                try { iz.enabled = acik; } catch (err) {}
            });
        }
        if (typeof restreamAkis !== "undefined" && restreamAkis) yaz(restreamAkis);
        if (patronDahil && typeof patronYayinda !== "undefined" && patronYayinda && typeof moderatorAkis !== "undefined") {
            yaz(moderatorAkis);
        }
    }

    const adminSesDugmesi = document.getElementById("adminSesDugmesi");
    if (adminSesDugmesi) {
        adminSesDugmesi.addEventListener("click", function () {
            adminSesAcik = !adminSesAcik;
            adminSesDugmesi.textContent = adminSesAcik ? "Ses açık" : "Ses kapalı";
            adminSesDugmesi.style.background = adminSesAcik ? "#166534" : "";
            if (!adminSesAcik) calanSesiDurdur();
        });
    }

    const btnDigerSpiker = document.getElementById("btnDigerSpiker");
    if (btnDigerSpiker) {
        btnDigerSpiker.addEventListener("click", function () {
            if (!digerSpikerOdasiMi() || !socket) return;
            socket.emit("diger_spiker_anahtar", { dukkan: "diger", kapali: !digerSpikerSessiz });
        });
    }
    socket.on("diger_spiker_durum", digerSpikerDurumunuUygula);

    socket.on("ses_oynat", function (data) {
        if (!adminSesAcik) return;
        if (data && data.dukkan && data.dukkan !== seciliDukkan) return;
        if (data && data.dukkan === "diger" && digerSpikerSessiz && !data.susturma_as && !digerSpikerKorunanTur(String(data.tur || "anons"))) return;
        anonsuCal(data);
    });

    const SUNUCU_DUKKANLAR = (window.__ADMIN_CONFIG__ && window.__ADMIN_CONFIG__.sunucuDukkanlar) || {};
    let seciliDukkan = (window.__ADMIN_CONFIG__ && window.__ADMIN_CONFIG__.seciliDukkan) || 'diger';
    let dukkanlar = Object.assign({}, SUNUCU_DUKKANLAR);
    let otonomDurumlari = {};

    let tumOnTeklifler = [];
    let tumArsivUrunleri = [];
    let audioCtx = null;
    let yukleniyorMu = false;
    let sonVeriCekmeZamani = 0;
    let adminAramaTimer = null;
    let toplamYorumSayisi = 0;
    let rejiAkisFiltresi = 'tumu';
    let rejiOzelOnceki = null;
    let rejiBekleyenHedef = null;
    let rejiSessizZamanlayici = null;

    const medyaDosyaHavuzu = new DataTransfer();

    // BAS-KONUŞ (MEDIA RECORDER) DEĞİŞKENLERİ
    let mediaRecorder = null;
    let audioChunks = [];

    function dukkanArayuzunuCiz(kaynak) {
        const hedefKaynak = (kaynak && Object.keys(kaynak).length) ? kaynak : SUNUCU_DUKKANLAR;
        if (!hedefKaynak || !Object.keys(hedefKaynak).length) return;
        dukkanlar = hedefKaynak;

        const ustSecici = document.getElementById('adminUstDukkanSecici');
        if (ustSecici) {
            ustSecici.innerHTML = '';
            for (const [kod, d] of Object.entries(dukkanlar)) {
                const opt = document.createElement('option');
                opt.value = kod;
                opt.textContent = (d && d.ad) ? d.ad : kod;
                ustSecici.appendChild(opt);
            }
            if (seciliDukkan && [...ustSecici.options].some(o => o.value === seciliDukkan)) {
                ustSecici.value = seciliDukkan;
            }
        }

        const rejiSecim = document.getElementById('rejiHedefDukkan');
        if (rejiSecim) {
            const onceki = rejiSecim.value || 'tumu';
            rejiSecim.innerHTML = '<option value="tumu">Tüm Dükkanlar (Toplu Yayın)</option>';
            for (const [kod, d] of Object.entries(dukkanlar)) {
                const opt = document.createElement('option');
                opt.value = kod;
                opt.textContent = (d && d.ad) ? d.ad : kod;
                rejiSecim.appendChild(opt);
            }
            if (rejiBekleyenHedef && [...rejiSecim.options].some(function (o) { return o.value === rejiBekleyenHedef; })) {
                rejiSecim.value = rejiBekleyenHedef;
                rejiBekleyenHedef = null;
            } else {
                rejiSecim.value = [...rejiSecim.options].some(function (o) { return o.value === onceki; }) ? onceki : 'tumu';
            }
            if (!rejiSecim.dataset.spikerBagli) {
                rejiSecim.dataset.spikerBagli = "1";
                rejiSecim.addEventListener("change", function () {
                    if (typeof digerSpikerDugmesiniCiz === "function") digerSpikerDugmesiniCiz();
                });
            }
        }

        const shopBar = document.getElementById('shopBar');
        if (shopBar) {
            shopBar.innerHTML = '';
            for (const [kod, d] of Object.entries(dukkanlar)) {
                const btn = document.createElement('div');
                btn.className = `shop-tab ${kod === seciliDukkan ? 'active' : ''}`;
                btn.id = `tab_${kod}`;
                btn.innerHTML = `<span class="dot"></span> ${(d && d.ad) ? d.ad : kod}`;
                btn.onclick = () => dukkanSec(kod);
                shopBar.appendChild(btn);
            }
            const yeniSekme = document.createElement('div');
            yeniSekme.className = 'shop-tab';
            yeniSekme.id = 'tab_yeni_urunler';
            yeniSekme.innerHTML = '🔥 Yeni Ürünler';
            yeniSekme.onclick = () => yeniUrunlerSekmesiniAc();
            shopBar.appendChild(yeniSekme);
        }
    }

    async function dukkanlariYukleAdmin() {
        dukkanArayuzunuCiz(dukkanlar);
        if (!dukkanlar || Object.keys(dukkanlar).length === 0) {
            try {
                const res = await fetch('/api/dukkanlar');
                if (res.ok) {
                    const data = await res.json();
                    const gelen = (data && data.dukkanlar && typeof data.dukkanlar === 'object') ? data.dukkanlar : {};
                    if (Object.keys(gelen).length > 0) {
                        dukkanArayuzunuCiz(gelen);
                    }
                }
            } catch (e) {
                console.error("Dükkanlar yüklenemedi, sunucu listesi kullanılıyor:", e);
            }
        }
        dukkanSec(seciliDukkan);
    }

    document.addEventListener('DOMContentLoaded', function () {
        dukkanArayuzunuCiz(dukkanlar);
    });

    function dukkanSec(kod) {
        playClickSound();
        const yeniPanel = document.getElementById('yeniUrunlerPanel');
        if (yeniPanel) yeniPanel.hidden = true;
        if (seciliDukkan && seciliDukkan !== kod && seciliDukkan !== "diger") {
            socket.emit('leave_dukkan', { dukkan: seciliDukkan });
        }
        seciliDukkan = kod;
        socket.emit('join_dukkan', { dukkan: seciliDukkan, isim: "Yonetici" });
        if (kod !== "diger") {
            socket.emit('join_dukkan', { dukkan: "diger", isim: "Yonetici", dinle: true });
        }

        document.querySelectorAll('.shop-tab').forEach(t => t.classList.remove('active'));
        const activeTab = document.getElementById(`tab_${kod}`);
        if (activeTab) activeTab.classList.add('active');

        const ustSecici = document.getElementById('adminUstDukkanSecici');
        if (ustSecici && ustSecici.value !== kod) ustSecici.value = kod;

        const ad = dukkanlar[kod] ? dukkanlar[kod].ad : kod;
        document.getElementById('seciliDukkanRozet').innerText = ad.toUpperCase();
        document.getElementById('urunEkleBaslik').innerText = `➕ Manuel Tek Ürün Ekle (${ad})`;
        document.getElementById('otonomBaslikMetni').innerText = `🤖 7/24 Otonom Mezat (${ad})`;
        document.getElementById('formDukkan').value = kod;

        document.getElementById('linkCanliEkran').href = `/?dukkan=${kod}`;
        document.getElementById('linkVitrin').href = `/vitrin?dukkan=${kod}`;
        const cyFiyatSatiri = document.getElementById('cyManuelFiyatSatiri');
        if (cyFiyatSatiri) cyFiyatSatiri.style.display = kod === 'diger' ? 'grid' : 'none';
        const cyTaraSatiri = document.getElementById('cyTaraSatiri');
        if (cyTaraSatiri) cyTaraSatiri.style.display = kod === 'diger' ? 'flex' : 'none';
        if (typeof digerHavuzPaneliniGuncelle === "function") digerHavuzPaneliniGuncelle();
        if (typeof digerSpikerDugmesiniCiz === "function") digerSpikerDugmesiniCiz();

        if (Object.prototype.hasOwnProperty.call(otonomDurumlari, kod)) {
            otonomButonlariniCiz(!!otonomDurumlari[kod]);
        } else {
            otonomButonlariniCiz(false);
        }
        fetch("/canli-durum?dukkan=" + encodeURIComponent(kod), { cache: "no-store" })
            .then(function (r) { return r.json(); })
            .then(function (data) {
                if (!data || kod !== seciliDukkan) return;
                if (typeof data.otonom_aktif !== "undefined") {
                    otonomDurumlari[kod] = !!data.otonom_aktif;
                    otonomButonlariniCiz(!!data.otonom_aktif);
                }
                adminSahneyiUygula(data);
            })
            .catch(function () {});
        veriCekAdmin(true);
        adminUrunAra();
        canliYayinPaneliCiz();
    }

    let canliYayinKaydi = null;
    const CANLI_YAYIN_DUKKANI = 'diger';
    const canliKanalAlanlari = [
        ['youtube', 'cyYoutube'],
        ['instagram', 'cyInstagram'],
        ['facebook', 'cyFacebook'],
        ['tiktok', 'cyTiktok'],
        ['kick', 'cyKick'],
        ['twitch', 'cyTwitch'],
        ['x', 'cyX'],
        ['telegram', 'cyTelegram']
    ];

    function canliYayinNotu(metin) {
        const kutu = document.getElementById('canliYayinNot');
        if (kutu) kutu.textContent = metin || '';
    }

    function canliYayinFormu(islem) {
        const kanallar = {};
        canliKanalAlanlari.forEach(function (cift) {
            const alan = document.getElementById(cift[1]);
            kanallar[cift[0]] = alan ? alan.value.trim() : '';
        });
        return {
            islem: islem,
            dukkan: CANLI_YAYIN_DUKKANI,
            yayin_basligi: (document.getElementById('cyBaslik') || {}).value || '',
            yayin_url: (document.getElementById('cyUrl') || {}).value || '',
            kanallar: kanallar,
            webhook_url: (document.getElementById('cyWebhook') || {}).value || '',
            duyuru_metni: (document.getElementById('cyDuyuru') || {}).value || ''
        };
    }

    function canliYayinPaneliCiz() {
        const kayit = canliYayinKaydi || {};
        const ayar = kayit.ayarlar || {};
        const kanallar = ayar.kanallar || kayit.platformlar || {};
        const taslak = (ayar.taslaklar && ayar.taslaklar[CANLI_YAYIN_DUKKANI]) || {};
        const burada = !!(kayit.aktif && canliDigerDukkaniMi(kayit.aktif_dukkan));
        const baslik = document.getElementById('cyBaslik');
        const url = document.getElementById('cyUrl');
        if (baslik && document.activeElement !== baslik) {
            baslik.value = burada ? (kayit.yayin_basligi || '') : (taslak.yayin_basligi || '');
        }
        if (url && document.activeElement !== url) {
            url.value = burada ? (kayit.yayin_url || '') : (taslak.yayin_url || '');
        }
        canliKanalAlanlari.forEach(function (cift) {
            const alan = document.getElementById(cift[1]);
            if (alan && document.activeElement !== alan) alan.value = kanallar[cift[0]] || '';
        });
        const ttAlan = document.getElementById('cyTiktok');
        const ttEski = document.getElementById('tiktokUser');
        if (ttAlan && ttEski && document.activeElement !== ttAlan && document.activeElement !== ttEski && ttAlan.value.trim()) {
            ttEski.value = ttAlan.value.trim().replace(/^@/, '');
        }
        const webhook = document.getElementById('cyWebhook');
        const duyuru = document.getElementById('cyDuyuru');
        if (webhook && document.activeElement !== webhook) webhook.value = ayar.webhook_url || '';
        if (duyuru && document.activeElement !== duyuru) duyuru.value = ayar.duyuru_metni || '';
        const anahtar = document.getElementById('cyAnahtar');
        if (anahtar) {
            anahtar.textContent = burada ? 'Diğer - Her Şey Canlı Yayını Durdur' : 'Diğer - Her Şey Canlı Yayın Başlat';
            anahtar.className = burada ? 'btn btn-yellow' : 'btn btn-red';
        }
        const satir = document.getElementById('canliYayinDurumSatiri');
        if (satir) {
            if (burada) {
                satir.textContent = 'Diğer - Her Şey şu an özel canlı yayında. Durdurunca dükkan otonom mezata döner.';
            } else {
                satir.textContent = 'Özel canlı yayın kapalı. Diğer - Her Şey otonom mezatta.';
            }
        }
        canliDinleyiciRozetleri(kayit.dinleyiciler || {});
        rejiOzelYayinGorunumu(burada);
    }

    function rejiHedefiYaz(kod) {
        const secim = document.getElementById('rejiHedefDukkan');
        if (!secim) return false;
        const hedef = String(kod || '').trim().toLowerCase();
        const varMi = [...secim.options].some(function (o) { return o.value === hedef; });
        if (!varMi) return false;
        secim.value = hedef;
        return true;
    }

    function rejiOzelYayinGorunumu(acik) {
        const simdi = !!acik;
        if (rejiOzelOnceki !== simdi) {
            const onceki = rejiOzelOnceki;
            rejiOzelOnceki = simdi;
            const hedef = simdi ? CANLI_YAYIN_DUKKANI : 'tumu';
            if (simdi || onceki === true) {
                if (!rejiHedefiYaz(hedef)) rejiBekleyenHedef = hedef;
                else rejiBekleyenHedef = null;
            }
        }
        rejiIzgarayiCiz(simdi);
        if (typeof digerSpikerDugmesiniCiz === "function") digerSpikerDugmesiniCiz();
    }

    function rejiCerceveyiSessizlestir() {
        const cerceve = document.getElementById('rejiSahneOnizleme');
        if (!cerceve) return;
        let win;
        try { win = cerceve.contentWindow; } catch (e) { return; }
        if (!win) return;
        try {
            const proto = win.HTMLMediaElement && win.HTMLMediaElement.prototype;
            if (proto && !proto.__rejiSessiz) {
                const eskiPlay = proto.play;
                proto.play = function () {
                    this.muted = true;
                    try { this.volume = 0; } catch (err) {}
                    return eskiPlay.apply(this, arguments);
                };
                proto.__rejiSessiz = true;
            }
            if (!win.__rejiAudioSessiz && typeof win.Audio === 'function') {
                const Orig = win.Audio;
                function SessizAudio(src) {
                    const a = arguments.length ? new Orig(src) : new Orig();
                    a.muted = true;
                    try { a.volume = 0; } catch (err) {}
                    return a;
                }
                SessizAudio.prototype = Orig.prototype;
                win.Audio = SessizAudio;
                win.__rejiAudioSessiz = true;
            }
            if (win.document) {
                win.document.querySelectorAll('audio, video').forEach(function (el) {
                    el.muted = true;
                    try { el.volume = 0; } catch (err) {}
                });
            }
        } catch (e) {}
    }

    function rejiSahneBoyutunuCevir() {
        const sutun = document.getElementById('rejiSahneSutunu');
        const dugme = document.getElementById('rejiSahneBoyut');
        if (!sutun) return;
        const dar = sutun.classList.toggle('reji-sahne-dar');
        if (!dugme) return;
        dugme.textContent = dar ? 'Genişlet' : 'Küçült';
        dugme.setAttribute('aria-pressed', dar ? 'true' : 'false');
        dugme.title = dar ? 'Sahne önizlemesini genişlet' : 'Sahne önizlemesini küçült';
    }

    function rejiIzgarayiCiz(acik) {
        const kapsayici = document.getElementById('rejiKapsayici');
        const sutun = document.getElementById('rejiSahneSutunu');
        const cerceve = document.getElementById('rejiSahneOnizleme');
        if (kapsayici) kapsayici.classList.toggle('reji-dikey', !!acik);
        if (sutun) sutun.setAttribute('aria-hidden', acik ? 'false' : 'true');
        if (!cerceve) return;
        if (acik) {
            const hedef = '/?dukkan=' + encodeURIComponent(CANLI_YAYIN_DUKKANI);
            if (cerceve.getAttribute('data-yuklu') !== hedef) {
                cerceve.onload = function () { rejiCerceveyiSessizlestir(); };
                cerceve.src = hedef;
                cerceve.setAttribute('data-yuklu', hedef);
            }
            if (!rejiSessizZamanlayici) {
                rejiSessizZamanlayici = setInterval(rejiCerceveyiSessizlestir, 1000);
            }
            return;
        }
        if (rejiSessizZamanlayici) {
            clearInterval(rejiSessizZamanlayici);
            rejiSessizZamanlayici = null;
        }
        if (cerceve.getAttribute('data-yuklu')) {
            cerceve.onload = null;
            cerceve.src = 'about:blank';
            cerceve.removeAttribute('data-yuklu');
        }
    }

    function rejiFiltreDugmeleriniCiz() {
        const tumuSecili = rejiAkisFiltresi !== 'ozel';
        const tumuBtn = document.getElementById('rejiFiltreTumu');
        const ozelBtn = document.getElementById('rejiFiltreOzel');
        if (tumuBtn) {
            tumuBtn.className = 'btn btn-sm' + (tumuSecili ? ' btn-yellow' : '');
            tumuBtn.style.background = tumuSecili ? '' : '#1e293b';
            tumuBtn.style.color = tumuSecili ? '' : '#e2e8f0';
        }
        if (ozelBtn) {
            ozelBtn.className = 'btn btn-sm' + (tumuSecili ? '' : ' btn-yellow');
            ozelBtn.style.background = tumuSecili ? '#1e293b' : '';
            ozelBtn.style.color = tumuSecili ? '#e2e8f0' : '';
        }
    }

    function rejiSatiriniFiltrele(satir) {
        if (!satir || satir.id === 'sohbetBosUyarisi') return;
        const kod = String(satir.getAttribute('data-dukkan') || '').trim().toLowerCase();
        const goster = rejiAkisFiltresi !== 'ozel' || !kod || kod === CANLI_YAYIN_DUKKANI;
        satir.style.display = goster ? '' : 'none';
    }

    function rejiAkisFiltresiSec(mod) {
        rejiAkisFiltresi = mod === 'ozel' ? 'ozel' : 'tumu';
        rejiFiltreDugmeleriniCiz();
        const kutu = document.getElementById('adminCanliSohbetAlani');
        if (!kutu) return;
        Array.from(kutu.children).forEach(rejiSatiriniFiltrele);
    }

    function canliRozetBoyasi(el, acik) {
        if (!el) return;
        el.style.background = acik ? '#14532d' : '#1e293b';
        el.style.color = acik ? '#86efac' : '#cbd5e1';
    }

    let sonDinleyiciOlcum = {};
    window.__sosyalKopruKanallari = window.__sosyalKopruKanallari || [];

    function canliDinleyiciRozetleri(hamDin) {
        if (hamDin && Object.keys(hamDin).length) {
            sonDinleyiciOlcum = Object.assign({}, hamDin);
        }
        const din = Object.assign({}, sonDinleyiciOlcum || {});
        const aktifKanallar = (window.__sosyalKopruKanallari || []).filter(function (k) {
            return k && k.aktif;
        });
        aktifKanallar.forEach(function (k) {
            const p = String(k.platform || '').toLowerCase();
            if (p === 'youtube' || p === 'tiktok' || p === 'twitch' || p === 'kick') {
                din[p] = 'bagli';
            } else if (p === 'facebook' || p === 'instagram') {
                din.meta = 'bagli';
            }
        });

        const youtube = document.getElementById('cyRozetYoutube');
        const tiktok = document.getElementById('cyRozetTiktok');
        const twitch = document.getElementById('cyRozetTwitch');
        const kick = document.getElementById('cyRozetKick');
        const meta = document.getElementById('cyRozetMeta');
        const webhook = document.getElementById('cyRozetWebhook');
        const push = document.getElementById('cyRozetPush');
        const sayac = document.getElementById('cyHavuzSayac');
        const ek = document.getElementById('cyEkKaynakDurum');
        if (youtube) {
            const ytBagli = din.youtube === 'bagli';
            const ytMesaj = String(din.youtube_mesaj || '').trim();
            youtube.textContent = 'YouTube: ' + (ytBagli ? 'bağlı' : 'kapalı');
            youtube.title = ytMesaj || (ytBagli ? 'YouTube sohbeti bağlı' : 'YouTube dinleyici kapalı');
        }
        if (tiktok) {
            const ttBagli = din.tiktok === 'bagli';
            const ttMesaj = String(din.tiktok_mesaj || '').trim();
            const ttCevrimdisi = /useroffline|user offline|yayın bekleniyor/i.test(ttMesaj);
            tiktok.textContent = ttCevrimdisi ? 'TikTok: Yayın Bekleniyor (Çevrimdışı)' : ('TikTok: ' + (ttBagli ? 'bağlı' : 'kapalı'));
            tiktok.title = ttCevrimdisi ? 'Yayın Bekleniyor (Çevrimdışı)' : (ttMesaj || (ttBagli ? 'TikTok sohbeti bağlı' : 'TikTok dinleyici kapalı'));
        }
        if (twitch) {
            const twBagli = din.twitch === 'bagli';
            twitch.textContent = 'Twitch: ' + (twBagli ? 'bağlı' : 'kapalı');
            twitch.title = String(din.twitch_mesaj || '').trim() || (twBagli ? 'Twitch sohbeti bağlı' : 'Twitch dinleyici kapalı');
        }
        if (kick) {
            const kkBagli = din.kick === 'bagli';
            kick.textContent = 'Kick: ' + (kkBagli ? 'bağlı' : 'kapalı');
            kick.title = String(din.kick_mesaj || '').trim() || (kkBagli ? 'Kick sohbeti bağlı' : 'Kick dinleyici kapalı');
        }
        if (meta) {
            const metaBagli = din.meta === 'bagli';
            meta.textContent = 'Meta: ' + (metaBagli ? 'bağlı' : 'kapalı');
            meta.title = String(din.meta_mesaj || '').trim() || (metaBagli ? 'Meta yorum ucu açık' : 'Meta yorum ucu kapalı');
        }
        const webhookAktif = din.webhook === 'aktif';
        if (webhook) webhook.textContent = 'Webhook: ' + (webhookAktif ? 'aktif' : 'kapalı');
        canliRozetBoyasi(youtube, din.youtube === 'bagli');
        canliRozetBoyasi(tiktok, din.tiktok === 'bagli');
        canliRozetBoyasi(twitch, din.twitch === 'bagli');
        canliRozetBoyasi(kick, din.kick === 'bagli');
        canliRozetBoyasi(meta, din.meta === 'bagli');
        canliRozetBoyasi(webhook, webhookAktif);
        if (ek) {
            const bagli = [];
            if (din.twitch === 'bagli') bagli.push('Twitch');
            if (din.kick === 'bagli') bagli.push('Kick');
            if (din.meta === 'bagli') bagli.push('Meta');
            if (aktifKanallar.length) {
                bagli.push('Çoklu Havuz (' + aktifKanallar.length + ' aktif sayfa)');
            }
            ek.textContent = bagli.length ? ('Bağlı ek kaynaklar: ' + bagli.join(', ')) : '';
        }
        if (push) push.textContent = 'Web Push Abone: ' + (Number(din.push_abone) || 0);
        if (sayac) {
            sayac.textContent = 'Toplam Yorum: ' + (Number(din.toplam_yorum) || 0)
                + ' · Otomatik Pey: ' + (Number(din.otomatik_pey) || 0);
        }
        sosyalKopruDurumunuCiz(din);
    }

    function sosyalKopruDurumunuCiz(din) {
        const ozet = din || sonDinleyiciOlcum || {};
        const youtube = document.getElementById('cyRozetYoutube');
        const tiktok = document.getElementById('cyRozetTiktok');
        const meta = document.getElementById('cyRozetMeta');
        const twitch = document.getElementById('cyRozetTwitch');
        const kick = document.getElementById('cyRozetKick');
        const sayilar = ozet.coklu_sayfalar || {};
        const harita = [
            [youtube, 'YouTube', ozet.youtube === 'bagli', Number(sayilar.youtube || 0)],
            [tiktok, 'TikTok', ozet.tiktok === 'bagli', Number(sayilar.tiktok || 0)],
            [twitch, 'Twitch', ozet.twitch === 'bagli', Number(sayilar.twitch || 0)],
            [kick, 'Kick', ozet.kick === 'bagli', Number(sayilar.kick || 0)],
            [meta, 'Meta', ozet.meta === 'bagli', Number(sayilar.facebook || 0) + Number(sayilar.instagram || 0)],
        ];
        harita.forEach(function (kalem) {
            const el = kalem[0], etiket = kalem[1], bagli = kalem[2], adet = kalem[3];
            if (!el || !adet) return;
            if (bagli) el.textContent = etiket + ': bağlı (' + adet + ' sayfa)';
        });
    }

    window.sosyalKopruRozetleriniEsitle = function (kanallar, tazeDin) {
        window.__sosyalKopruKanallari = Array.isArray(kanallar) ? kanallar : [];
        if (tazeDin && Object.keys(tazeDin).length) {
            sonDinleyiciOlcum = Object.assign({}, tazeDin);
        }
        canliDinleyiciRozetleri(sonDinleyiciOlcum);
    };

    function sosyalKopruHedefi(platform) {
        if (platform === 'tiktok') {
            const alan = document.getElementById('cyTiktok');
            const eski = document.getElementById('tiktokUser');
            const deger = (alan && alan.value.trim()) || (eski && eski.value.trim()) || '';
            if (alan && deger && document.activeElement !== alan) alan.value = deger;
            if (eski && deger && document.activeElement !== eski) eski.value = deger.replace(/^@/, '');
            return deger;
        }
        const kimlik = platform === 'instagram' ? 'cyInstagram' : 'cyFacebook';
        const alan = document.getElementById(kimlik);
        return alan ? alan.value.trim() : '';
    }

    function sosyalKopru(platform, komut) {
        const hedef = sosyalKopruHedefi(platform);
        if (komut === 'baslat' && !hedef) {
            canliYayinNotu(platform + ' için kullanıcı adı veya yayın adresi gerekli.');
            return;
        }
        const orkAlan = document.getElementById('orkHedef-' + platform);
        if (orkAlan && hedef && document.activeElement !== orkAlan) orkAlan.value = hedef;
        const adres = komut === 'durdur' ? '/admin/sosyal-orkestrator/durdur' : '/admin/sosyal-orkestrator/baglan';
        const govde = komut === 'durdur' ? { platform: platform } : { platform: platform, hedef: hedef };
        fetch(adres, {
            method: 'POST',
            credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' },
            body: JSON.stringify(govde)
        })
            .then(function (yanit) { return yanit.json().then(function (veri) { return { kod: yanit.status, veri: veri }; }); })
            .then(function (paketYanit) {
                const veri = paketYanit.veri || {};
                if (paketYanit.kod >= 400 || veri.success === false) {
                    canliYayinNotu(veri.mesaj || 'Köprü işlemi tamamlanamadı.');
                } else {
                    canliYayinNotu(veri.mesaj || 'Köprü güncellendi.');
                }
                if (veri.platformlar && window.orkestratorKartlariniCiz) window.orkestratorKartlariniCiz(veri.platformlar);
            })
            .catch(function () { canliYayinNotu('Köprü bağlantısı kurulamadı.'); });
    }

    function canliYayinDurumunuAl() {
        fetch('/api/canli-yayin/durum', { credentials: 'same-origin' })
            .then(function (yanit) { return yanit.json(); })
            .then(function (veri) {
                canliYayinKaydi = veri || {};
                if (veri && Array.isArray(veri.ice_servers) && veri.ice_servers.length) {
                    window.halicBuzSunuculari = veri.ice_servers;
                }
                canliYayinPaneliCiz();
            })
            .catch(function () {});
    }

    function canliDigerDukkaniMi(ham) {
        const kat = String(ham || '').trim().toLowerCase()
            .replace(/ı/g, 'i').replace(/ş/g, 's').replace(/ğ/g, 'g')
            .replace(/ü/g, 'u').replace(/ö/g, 'o').replace(/ç/g, 'c')
            .replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
        return kat === 'diger' || kat === 'dukkan-diger' || kat === 'diger-her-sey' || kat === 'her-sey';
    }

    function rejiBaglantisiniYenile() {
        if (!socket) {
            canliYayinNotu('Reji soketi yok. Sayfayı yenileyin.');
            return;
        }
        if (socket.connected) return;
        canliYayinNotu('Reji bağlantısı koptu. Yeniden bağlanılıyor...');
        try { socket.connect(); } catch (err) {}
    }

    function canliYayinGonder(islem) {
        const ayarKaydi = islem === 'ayar_kaydet';
        const denetleyici = typeof AbortController === 'function' ? new AbortController() : null;
        const zamanAsimi = denetleyici ? setTimeout(function () { denetleyici.abort(); }, 25000) : null;
        const istek = {
            method: 'POST',
            credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(canliYayinFormu(islem))
        };
        if (denetleyici) istek.signal = denetleyici.signal;
        return fetch('/api/canli-yayin/kontrol', istek)
            .then(function (yanit) { return yanit.json().then(function (veri) { return { kod: yanit.status, veri: veri }; }); })
            .then(function (paket) {
                if (!paket.veri || paket.veri.success === false) {
                    const mesaj = (paket.veri && paket.veri.mesaj) || 'İşlem tamamlanamadı.';
                    canliYayinNotu(mesaj);
                    throw new Error(mesaj);
                }
                canliYayinKaydi = paket.veri;
                if (ayarKaydi) window.__restreamUrlZorla = true;
                canliYayinPaneliCiz();
                canliYayinNotu(paket.veri.mesaj || 'Kaydedildi.');
                if (ayarKaydi && window.kampanyaOnay) window.kampanyaOnay('Ayarlar kaydedildi');
            })
            .catch(function (err) {
                if (err && err.name === 'AbortError') {
                    canliYayinNotu('Sunucu yanıtı gecikti. Buton yeniden kullanılabilir.');
                } else if (!err || err.name !== 'Error') {
                    canliYayinNotu('Bağlantı kurulamadı.');
                }
                throw err;
            })
            .finally(function () { if (zamanAsimi) clearTimeout(zamanAsimi); });
    }

    var canliYayinIslemSuruyor = false;

    async function canliYayinAnahtar() {
        if (canliYayinIslemSuruyor) return;
        canliYayinIslemSuruyor = true;
        const anahtar = document.getElementById('cyAnahtar');
        try {
            if (anahtar) anahtar.disabled = true;
            rejiBaglantisiniYenile();
            const burada = canliYayinKaydi && canliYayinKaydi.aktif && canliDigerDukkaniMi(canliYayinKaydi.aktif_dukkan);
            canliYayinNotu(burada ? 'Canlı yayın durduruluyor...' : 'Diğer - Her Şey canlı yayını başlatılıyor...');
            await canliYayinGonder(burada ? 'durdur' : 'baslat');
        } catch (err) {
            const mesaj = err && err.name === 'AbortError'
                ? 'Sunucu yanıtı gecikti. Buton yeniden kullanılabilir.'
                : ((err && err.message) || 'Canlı yayın işlemi tamamlanamadı.');
            canliYayinNotu(mesaj);
        } finally {
            canliYayinIslemSuruyor = false;
            if (anahtar) anahtar.disabled = false;
        }
    }

    function canliYayinAyarKaydet() {
        canliYayinGonder('ayar_kaydet').catch(function () {});
    }

    function canliWebhookTest() {
        canliYayinGonder('webhook_test').catch(function () {});
    }

    function panoyaYaz(metin) {
        const yazi = String(metin || '').trim();
        if (!yazi) {
            canliYayinNotu('Kopyalanacak metin yok.');
            return;
        }
        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(yazi).then(function () {
                canliYayinNotu('Panoya kopyalandı.');
            }).catch(function () { panoyaYedek(yazi); });
            return;
        }
        panoyaYedek(yazi);
    }

    function panoyaYedek(yazi) {
        const alan = document.createElement('textarea');
        alan.value = yazi;
        alan.setAttribute('readonly', '');
        alan.style.position = 'fixed';
        alan.style.left = '-9999px';
        document.body.appendChild(alan);
        alan.select();
        try {
            document.execCommand('copy');
            canliYayinNotu('Panoya kopyalandı.');
        } catch (e) {
            canliYayinNotu('Kopyalama başarısız.');
        }
        alan.remove();
    }

    function canliSosyalKopyala() {
        const satirlar = [];
        canliKanalAlanlari.forEach(function (cift) {
            const alan = document.getElementById(cift[1]);
            const deger = alan ? alan.value.trim() : '';
            if (deger) satirlar.push(cift[0] + ': ' + deger);
        });
        panoyaYaz(satirlar.join('\n'));
    }

    function canliDuyuruKopyala() {
        const ayar = (canliYayinKaydi && canliYayinKaydi.ayarlar) || {};
        const ad = (dukkanlar[CANLI_YAYIN_DUKKANI] && dukkanlar[CANLI_YAYIN_DUKKANI].ad) || 'Diğer - Her Şey';
        const link = 'https://hamidocanli.com/?dukkan=' + encodeURIComponent(CANLI_YAYIN_DUKKANI);
        let metin = String((document.getElementById('cyDuyuru') || {}).value || '').trim();
        if (!metin) metin = String(ayar.duyuru_hazir || '').trim();
        if (!metin) {
            metin = '🔴 CANLI MEZAT BAŞLADI! ' + ad + ' Dükkanında Şu An Canlı Yayın Var — Hemen Katıl\n' + link;
        }
        metin = metin.replaceAll('{dukkan_adi}', ad).replaceAll('{dukkan}', CANLI_YAYIN_DUKKANI).replaceAll('{link}', link);
        panoyaYaz(metin);
    }

    socket.on('aktif_canli_yayin', function (veri) {
        canliYayinKaydi = Object.assign({}, canliYayinKaydi || {}, veri || {});
        canliYayinPaneliCiz();
    });
    socket.on('canli_havuz_olcum', function (veri) {
        if (!veri) return;
        canliYayinKaydi = Object.assign({}, canliYayinKaydi || {}, { dinleyiciler: veri });
        canliDinleyiciRozetleri(veri);
    });
    const _restreamEskiForm = canliYayinFormu;
    canliYayinFormu = function (islem) {
        const paket = _restreamEskiForm(islem);
        const ek = restreamAlanlari();
        paket.restream_rtmp_url = ek.restream_rtmp_url;
        paket.restream_stream_key = ek.restream_stream_key;
        paket.restream_video_id = ek.restream_video_id;
        paket.restream_audio_id = ek.restream_audio_id;
        return paket;
    };
    const _restreamEskiCiz = canliYayinPaneliCiz;
    canliYayinPaneliCiz = function () {
        _restreamEskiCiz();
        restreamAlanlariniDoldur();
        restreamKopruSenkron();
    };
    const cyRestreamKeyGoster = document.getElementById('cyRestreamKeyGoster');
    if (cyRestreamKeyGoster) {
        cyRestreamKeyGoster.addEventListener('click', function () {
            const alan = document.getElementById('cyRestreamKey');
            if (!alan) return;
            const acik = alan.type === 'password';
            alan.type = acik ? 'text' : 'password';
            cyRestreamKeyGoster.textContent = acik ? 'Gizle' : 'Göster';
        });
    }

    let sosyalHavuzDahilSayisi = 0;
    let sosyalHavuzDokunma = 0;

    function sosyalHavuzSecili() {
        if (typeof sosyalHavuzDahilSayisi === 'number' && sosyalHavuzDahilSayisi > 0) return true;
        const kutular = document.querySelectorAll('.syh-dahil');
        for (let i = 0; i < kutular.length; i++) {
            if (kutular[i].checked) return true;
        }
        return false;
    }

    function kopruMedyasiGerekli() {
        const alan = restreamAlanlari();
        const digerCanli = typeof iriunCanliMi === 'function' && iriunCanliMi();
        return !!(alan.restream_rtmp_url && alan.restream_stream_key) || sosyalHavuzSecili() || digerCanli;
    }

    const SYH_DURUM = {
        pasif: ['Pasif', '#334155', '#cbd5e1'],
        bekliyor: ['Bekliyor', '#713f12', '#fde68a'],
        yayinda: ['Canlı', '#14532d', '#86efac'],
        hata: ['Hata', '#7f1d1d', '#fecaca']
    };
    let sosyalHavuzImza = '';
    let sosyalHavuzZamanlayici = null;

    function sosyalHavuzNotu(metin, hata) {
        const kutu = document.getElementById('syhNot');
        if (!kutu) return;
        kutu.style.color = hata ? '#fecaca' : '#86efac';
        kutu.textContent = metin || '';
    }

    function sosyalHavuzGonder(islem, ek) {
        sosyalHavuzDokunma = Date.now();
        return fetch('/api/canli-yayin/kontrol', {
            method: 'POST',
            credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(Object.assign({ islem: islem }, ek || {}))
        }).then(function (yanit) { return yanit.json(); });
    }

    function sosyalHavuzYayiniTazele() {
        if (typeof iriunCanliMi !== 'function' || !iriunCanliMi()) return;
        if (typeof iriunVideoCanli !== 'function' || !iriunVideoCanli(restreamAkis)) return;
        if (!sosyalHavuzSecili() && !kopruMedyasiGerekli()) return;
        if (!restreamKayit || restreamKayit.state === 'inactive') restreamKaydiBaslat();
    }

    function sosyalHavuzRozet(durum) {
        return SYH_DURUM[durum] || SYH_DURUM.pasif;
    }

    function sosyalHavuzImzaHesapla(hesaplar) {
        return (hesaplar || []).map(function (kayit) {
            return [
                kayit.id,
                kayit.ad,
                kayit.rtmp_url,
                kayit.dahil ? '1' : '0',
                String(kayit.stream_key_uzunluk || 0),
                String(kayit.stream_key_son6 || '')
            ].join('\u001f');
        }).join('\u001e');
    }

    function sosyalHavuzHataMetni(kayit) {
        if (!kayit || kayit.durum !== 'hata') return '';
        return String(kayit.son_hata || kayit.hata || '').trim();
    }

    function sosyalHavuzHataYaz(kayit) {
        const satir = document.querySelector('[data-syh-hata="' + kayit.id + '"]');
        if (!satir) return;
        const metin = sosyalHavuzHataMetni(kayit);
        satir.textContent = metin;
        satir.style.display = metin ? 'block' : 'none';
    }

    function sosyalHavuzRozetleriGuncelle(hesaplar) {
        (hesaplar || []).forEach(function (kayit) {
            const rozet = document.querySelector('[data-syh-rozet="' + kayit.id + '"]');
            if (rozet) {
                const boya = sosyalHavuzRozet(kayit.durum);
                rozet.textContent = boya[0];
                rozet.style.background = boya[1];
                rozet.style.color = boya[2];
                const metin = sosyalHavuzHataMetni(kayit);
                rozet.title = metin;
            }
            sosyalHavuzHataYaz(kayit);
        });
    }

    function sosyalHavuzSatir(kayit) {
        const satir = document.createElement('div');
        satir.setAttribute('data-syh-satir', kayit.id);
        satir.style.cssText = 'display:flex; flex-direction:column; gap:6px; padding:8px; border:1px solid #334155; border-radius:8px; background:#0f172a;';
        const ust = document.createElement('div');
        ust.style.cssText = 'display:flex; flex-wrap:wrap; gap:8px; align-items:center; justify-content:space-between;';
        const sol = document.createElement('label');
        sol.style.cssText = 'display:flex; align-items:center; gap:6px; margin:0; font-size:12px; color:#e2e8f0;';
        const kutu = document.createElement('input');
        kutu.type = 'checkbox';
        kutu.className = 'syh-dahil';
        kutu.setAttribute('data-syh-dahil', kayit.id);
        kutu.checked = !!kayit.dahil;
        const yazi = document.createElement('span');
        yazi.textContent = 'Yayına Dahil Et';
        sol.appendChild(kutu);
        sol.appendChild(yazi);
        const boya = sosyalHavuzRozet(kayit.durum);
        const hataMetni = sosyalHavuzHataMetni(kayit);
        const rozet = document.createElement('span');
        rozet.setAttribute('data-syh-rozet', kayit.id);
        rozet.textContent = boya[0];
        rozet.title = hataMetni;
        rozet.style.cssText = 'padding:3px 8px; border-radius:999px; font-size:12px; background:' + boya[1] + '; color:' + boya[2] + ';';
        const hata = document.createElement('div');
        hata.setAttribute('data-syh-hata', kayit.id);
        hata.textContent = hataMetni;
        hata.style.cssText = 'display:' + (hataMetni ? 'block' : 'none') + '; flex:1 1 100%; margin:0; font-size:11px; line-height:1.35; color:#fecaca; background:#450a0a; border:1px solid #7f1d1d; border-radius:6px; padding:4px 6px; white-space:pre-wrap; word-break:break-word;';
        ust.appendChild(sol);
        ust.appendChild(rozet);
        ust.appendChild(hata);
        const ad = document.createElement('div');
        ad.style.cssText = 'font-size:13px; color:#f8fafc; font-weight:bold;';
        ad.textContent = kayit.ad || '';
        const urlInput = document.createElement('input');
        urlInput.type = 'text';
        urlInput.setAttribute('data-syh-url', kayit.id);
        urlInput.value = kayit.rtmp_url || '';
        urlInput.autocomplete = 'off';
        urlInput.spellcheck = false;
        urlInput.placeholder = 'RTMP/RTMPS Sunucu URL';
        urlInput.style.cssText = 'width:100%; margin:0; font-size:11px; color:#cbd5e1; background:#0b1220; border:1px solid #334155; border-radius:6px; padding:5px 8px;';
        const ozet = document.createElement('div');
        ozet.setAttribute('data-syh-ozet', kayit.id);
        const keyUzunluk = Number(kayit.stream_key_uzunluk || 0);
        const keySon6 = String(kayit.stream_key_son6 || '');
        ozet.style.cssText = 'font-size:11px; font-weight:600; color:' + (keyUzunluk > 0 ? '#86efac' : '#fde68a') + ';';
        ozet.textContent = keyUzunluk > 0
            ? ('🔑 Kayıtlı anahtar: ...' + keySon6 + ' (' + keyUzunluk + ' karakter)')
            : '⚠️ Kayıtlı yayın anahtarı yok';
        const alt = document.createElement('div');
        alt.style.cssText = 'display:flex; gap:6px; align-items:center; flex-wrap:wrap;';
        const anahtar = document.createElement('input');
        anahtar.type = 'password';
        anahtar.setAttribute('data-syh-key', kayit.id);
        anahtar.value = '';
        anahtar.maxLength = 1500;
        anahtar.autocomplete = 'new-password';
        anahtar.spellcheck = false;
        anahtar.placeholder = keyUzunluk > 0
            ? ('Yeni anahtar girin veya Göster ile inceleyin (...' + keySon6 + ' · ' + keyUzunluk + ' krk)')
            : 'Yayın Anahtarı (Stream Key)';
        anahtar.style.cssText = 'flex:1; min-width:180px; margin:0;';
        const goster = document.createElement('button');
        goster.type = 'button';
        goster.className = 'btn btn-sm';
        goster.style.cssText = 'background:#0f172a; color:#93c5fd; border:1px solid #334155;';
        goster.setAttribute('data-syh-goster', kayit.id);
        goster.textContent = '👁️ Göster';
        const guncelle = document.createElement('button');
        guncelle.type = 'button';
        guncelle.className = 'btn btn-sm';
        guncelle.style.cssText = 'background:#1e293b; color:#e2e8f0;';
        guncelle.setAttribute('data-syh-guncelle', kayit.id);
        guncelle.textContent = 'Güncelle';
        const sil = document.createElement('button');
        sil.type = 'button';
        sil.className = 'btn btn-red btn-sm';
        sil.setAttribute('data-syh-sil', kayit.id);
        sil.textContent = 'Sil';
        alt.appendChild(anahtar);
        alt.appendChild(goster);
        alt.appendChild(guncelle);
        alt.appendChild(sil);
        satir.appendChild(ust);
        satir.appendChild(ad);
        satir.appendChild(urlInput);
        satir.appendChild(ozet);
        satir.appendChild(alt);
        return satir;
    }

    function sosyalHavuzCiz(hesaplar) {
        const liste = document.getElementById('syhListe');
        if (!liste) return;
        const dizi = Array.isArray(hesaplar) ? hesaplar : [];
        sosyalHavuzDahilSayisi = dizi.filter(function (kayit) { return kayit && kayit.dahil; }).length;
        const imza = sosyalHavuzImzaHesapla(dizi);
        if (imza === sosyalHavuzImza && liste.childElementCount) {
            sosyalHavuzRozetleriGuncelle(dizi);
            return;
        }
        const odak = document.activeElement;
        const odakId = odak && odak.getAttribute ? odak.getAttribute('data-syh-key') : '';
        const odakDeger = odakId ? odak.value : '';
        const odakBas = odakId && typeof odak.selectionStart === 'number' ? odak.selectionStart : null;
        liste.replaceChildren();
        if (!dizi.length) {
            const bos = document.createElement('div');
            bos.style.cssText = 'font-size:12px; color:#94a3b8;';
            bos.textContent = 'Kayıtlı hesap yok. Üstten dilediğiniz kadar ekleyebilirsiniz.';
            liste.appendChild(bos);
        } else {
            dizi.forEach(function (kayit) {
                if (kayit && kayit.id) liste.appendChild(sosyalHavuzSatir(kayit));
            });
        }
        sosyalHavuzImza = imza;
        if (odakId) {
            const alan = liste.querySelector('[data-syh-key="' + odakId + '"]');
            if (alan) {
                alan.value = odakDeger;
                alan.focus();
                if (odakBas !== null && alan.setSelectionRange) {
                    try { alan.setSelectionRange(odakBas, odakBas); } catch (e) {}
                }
            }
        }
    }

    function sosyalHavuzUygula(veri, sessiz) {
        if (!veri || veri.success === false) {
            sosyalHavuzNotu((veri && veri.mesaj) || 'Havuz kaydedilemedi.', true);
            return;
        }
        if (Array.isArray(veri.hesaplar)) sosyalHavuzCiz(veri.hesaplar);
        if (!sessiz && veri.mesaj) sosyalHavuzNotu(veri.mesaj, false);
    }

    let sosyalHavuzIlkYuklendi = false;
    let canliYayinIlkYuklendi = false;

    function sosyalHavuzYukle(sessiz) {
        if (!sessiz && document.visibilityState === 'hidden') return;
        if (!sessiz && Date.now() - sosyalHavuzDokunma < 1200) return;
        sosyalHavuzIlkYuklendi = true;
        sosyalHavuzGonder('sosyal_havuz_liste').then(function (veri) {
            const onceki = sosyalHavuzDahilSayisi;
            sosyalHavuzUygula(veri, true);
            if (sosyalHavuzDahilSayisi > 0 && onceki === 0) {
                if (typeof iriunVideoCanli === 'function' && iriunVideoCanli(restreamAkis) && (!restreamKayit || restreamKayit.state === 'inactive')) {
                    restreamKaydiBaslat();
                }
            }
        }).catch(function () {});
    }

    function sosyalHavuzBaslat() {
        const ekle = document.getElementById('syhEkle');
        const liste = document.getElementById('syhListe');
        if (ekle) {
            ekle.addEventListener('click', function () {
                const ad = document.getElementById('syhAd');
                const url = document.getElementById('syhUrl');
                const anahtar = document.getElementById('syhKey');
                sosyalHavuzGonder('sosyal_havuz_ekle', {
                    ad: ad ? ad.value : '',
                    rtmp_url: url ? url.value : '',
                    stream_key: anahtar ? anahtar.value : ''
                }).then(function (veri) {
                    sosyalHavuzUygula(veri, false);
                    if (veri && veri.success !== false) {
                        if (ad) ad.value = '';
                        if (url) url.value = '';
                        if (anahtar) anahtar.value = '';
                    }
                }).catch(function () { sosyalHavuzNotu('Bağlantı kurulamadı.', true); });
            });
        }
        if (liste) {
            liste.addEventListener('change', function (olay) {
                const hedef = olay.target;
                if (!hedef || !hedef.getAttribute) return;
                const kim = hedef.getAttribute('data-syh-dahil');
                if (!kim) return;
                sosyalHavuzGonder('sosyal_havuz_dahil', { id: kim, dahil: !!hedef.checked }).then(function (veri) {
                    sosyalHavuzUygula(veri, false);
                    if (!veri || veri.success === false) return;
                    if (hedef.checked) sosyalHavuzYayiniTazele();
                    else if (!kopruMedyasiGerekli() && restreamKayit && restreamKayit.state !== 'inactive') {
                        try { restreamKayit.stop(); } catch (e) {}
                        restreamKayit = null;
                    }
                }).catch(function () { sosyalHavuzNotu('Bağlantı kurulamadı.', true); });
            });
            liste.addEventListener('click', function (olay) {
                const hedef = olay.target;
                if (!hedef || !hedef.getAttribute) return;
                const gosterId = hedef.getAttribute('data-syh-goster');
                const guncelle = hedef.getAttribute('data-syh-guncelle');
                const sil = hedef.getAttribute('data-syh-sil');
                if (gosterId) {
                    const alan = liste.querySelector('[data-syh-key="' + gosterId + '"]');
                    if (!alan) return;
                    if (alan.type === 'text') {
                        alan.type = 'password';
                        hedef.textContent = '👁️ Göster';
                        return;
                    }
                    if (String(alan.value || '').trim()) {
                        alan.type = 'text';
                        hedef.textContent = '🙈 Gizle';
                        return;
                    }
                    sosyalHavuzGonder('sosyal_havuz_anahtar_goster', { id: gosterId }).then(function (veri) {
                        if (!veri || veri.success === false) {
                            sosyalHavuzNotu((veri && veri.mesaj) || 'Anahtar okunamadı.', true);
                            return;
                        }
                        alan.value = veri.stream_key || '';
                        alan.type = 'text';
                        hedef.textContent = '🙈 Gizle';
                    }).catch(function () { sosyalHavuzNotu('Anahtar okunamadı.', true); });
                    return;
                }
                if (guncelle) {
                    const alan = liste.querySelector('[data-syh-key="' + guncelle + '"]');
                    const urlAlan = liste.querySelector('[data-syh-url="' + guncelle + '"]');
                    const kutu = liste.querySelector('[data-syh-dahil="' + guncelle + '"]');
                    const girilenKey = alan ? String(alan.value || '').trim() : '';
                    const girilenUrl = urlAlan ? String(urlAlan.value || '').trim() : '';
                    sosyalHavuzGonder('sosyal_havuz_guncelle', {
                        id: guncelle,
                        rtmp_url: girilenUrl,
                        stream_key: girilenKey,
                        yayin_anahtari: girilenKey
                    }).then(function (veri) {
                        sosyalHavuzUygula(veri, false);
                        if (veri && veri.success !== false) {
                            const tazeAlan = liste.querySelector('[data-syh-key="' + guncelle + '"]');
                            const tazeBtn = liste.querySelector('[data-syh-goster="' + guncelle + '"]');
                            if (tazeAlan) {
                                tazeAlan.value = '';
                                tazeAlan.type = 'password';
                            }
                            if (tazeBtn) tazeBtn.textContent = '👁️ Göster';
                            if (kutu && kutu.checked) sosyalHavuzYayiniTazele();
                        }
                    }).catch(function () { sosyalHavuzNotu('Bağlantı kurulamadı.', true); });
                    return;
                }
                if (!sil) return;
                if (!window.confirm('Bu hesap havuzdan silinsin mi?')) return;
                sosyalHavuzGonder('sosyal_havuz_sil', { id: sil }).then(function (veri) {
                    sosyalHavuzUygula(veri, false);
                }).catch(function () { sosyalHavuzNotu('Bağlantı kurulamadı.', true); });
            });
        }
        const canliKart = document.getElementById('canliYayinKarti');
        if (canliKart) {
            canliKart.addEventListener('toggle', function () {
                if (!canliKart.open) return;
                canliYayinIlkYuklendi = true;
                canliYayinDurumunuAl();
                sosyalHavuzYukle(true);
            });
        }
        setTimeout(function () {
            if (!canliYayinIlkYuklendi) {
                canliYayinIlkYuklendi = true;
                canliYayinDurumunuAl();
            }
        }, 1800);
        setTimeout(function () {
            if (!sosyalHavuzIlkYuklendi && document.visibilityState !== 'hidden') {
                sosyalHavuzYukle(true);
            }
        }, 3200);
        if (sosyalHavuzZamanlayici) clearInterval(sosyalHavuzZamanlayici);
        sosyalHavuzZamanlayici = setInterval(function () {
            if (document.visibilityState !== 'visible') return;
            sosyalHavuzYukle(false);
        }, 15000);
    }
    sosyalHavuzBaslat();

    const REJI_IKON = {
        youtube: '▶', tiktok: '♪', instagram: '◎', facebook: 'f',
        kick: 'K', x: '𝕏', telegram: '✈', ozel: '✦'
    };
    const REJI_TUR_ETIKET = {
        youtube: 'YouTube', tiktok: 'TikTok', instagram: 'Instagram', facebook: 'Facebook',
        kick: 'Kick', x: 'X', telegram: 'Telegram', ozel: 'Özel'
    };
    let rejiDuvarSonImza = '';

    function rejiNotu(metin) {
        const kutu = document.getElementById('rejiPlatformNot');
        if (kutu) kutu.textContent = metin || '';
    }

    function rejiPlatformlari() {
        const ayar = (canliYayinKaydi && canliYayinKaydi.ayarlar) || {};
        return Array.isArray(ayar.reji_platformlari) ? ayar.reji_platformlari : [];
    }

    function rejiPlatformBul(id) {
        const kim = String(id || '');
        return rejiPlatformlari().filter(function (kayit) { return kayit && kayit.id === kim; })[0] || null;
    }

    function rejiYapiImza(liste) {
        return (liste || []).map(function (kayit) {
            return [kayit.id, kayit.ad, kayit.tur, kayit.yayin_url, kayit.sohbet_id, kayit.aktif ? '1' : '0'].join('\u001f');
        }).join('\u001e');
    }

    function rejiImza(satir) {
        const veri = satir || {};
        return [veri.zaman || '', veri.kullanici || '', veri.mesaj || '', veri.pey ? '1' : '0', veri.yanit ? '1' : '0'].join('|');
    }

    function rejiTurCoz(platform) {
        const ham = String(platform || '').trim().toLowerCase();
        if (ham === 'twitter') return 'x';
        if (Object.prototype.hasOwnProperty.call(REJI_TUR_ETIKET, ham)) return ham;
        const etiketler = Object.keys(REJI_TUR_ETIKET);
        for (let i = 0; i < etiketler.length; i++) {
            if (REJI_TUR_ETIKET[etiketler[i]].toLowerCase() === ham) return etiketler[i];
        }
        return '';
    }

    function rejiFormAc(kayit) {
        const kutu = document.getElementById('rejiDuvarKutu');
        const form = document.getElementById('rejiPlatformForm');
        if (kutu) kutu.open = true;
        if (!form) return;
        document.getElementById('rejiFormId').value = kayit && kayit.id ? kayit.id : '';
        document.getElementById('rejiFormAd').value = kayit && kayit.ad ? kayit.ad : '';
        document.getElementById('rejiFormTur').value = kayit && REJI_TUR_ETIKET[kayit.tur] ? kayit.tur : 'ozel';
        document.getElementById('rejiFormUrl').value = kayit && kayit.yayin_url ? kayit.yayin_url : '';
        document.getElementById('rejiFormSohbet').value = kayit && kayit.sohbet_id ? kayit.sohbet_id : '';
        document.getElementById('rejiFormAktif').checked = !kayit || kayit.aktif !== false;
        form.style.display = 'grid';
        const ad = document.getElementById('rejiFormAd');
        if (ad) ad.focus();
    }

    function rejiFormKapat() {
        const form = document.getElementById('rejiPlatformForm');
        if (form) form.style.display = 'none';
        const kim = document.getElementById('rejiFormId');
        if (kim) kim.value = '';
    }

    function rejiEkranBellek() {
        const bellek = {};
        document.querySelectorAll('.reji-telefon').forEach(function (kart) {
            const id = kart.getAttribute('data-id');
            const ekran = kart.querySelector('.reji-ekran');
            if (!id || !ekran) return;
            const satirlar = [];
            ekran.querySelectorAll('[data-imza]').forEach(function (satir) {
                satirlar.push({
                    zaman: satir.getAttribute('data-zaman') || '',
                    kullanici: satir.getAttribute('data-kullanici') || '',
                    mesaj: satir.getAttribute('data-mesaj') || '',
                    pey: satir.getAttribute('data-pey') === '1',
                    yanit: satir.getAttribute('data-yanit') === '1'
                });
            });
            bellek[id] = satirlar.slice(-40);
        });
        return bellek;
    }

    function rejiAkilariBirlestir(liste, bellek) {
        (liste || []).forEach(function (kayit) {
            const eski = (bellek && bellek[kayit.id]) || [];
            const birlesik = eski.slice();
            (kayit.son_akis || []).forEach(function (satir) {
                const imza = rejiImza(satir);
                const varMi = birlesik.some(function (oge) { return rejiImza(oge) === imza; });
                if (!varMi) birlesik.push(satir);
            });
            kayit.son_akis = birlesik.slice(-40);
        });
        return liste;
    }

    function rejiPlatformIstegi(govde) {
        const bellek = rejiEkranBellek();
        return fetch('/api/canli-yayin/reji-platform', {
            method: 'POST',
            credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(govde || {})
        }).then(function (yanit) {
            return yanit.json().then(function (veri) { return veri || {}; });
        }).then(function (veri) {
            if (veri.success === false) {
                rejiNotu(veri.mesaj || 'Platform işlemi tamamlanamadı.');
                return veri;
            }
            if (Array.isArray(veri.reji_platformlari)) {
                if (!canliYayinKaydi) canliYayinKaydi = {};
                if (!canliYayinKaydi.ayarlar) canliYayinKaydi.ayarlar = {};
                canliYayinKaydi.ayarlar.reji_platformlari = rejiAkilariBirlestir(veri.reji_platformlari, bellek);
                rejiDuvarSonImza = '';
                rejiDuvarCiz();
            }
            if (veri.mesaj) rejiNotu(veri.mesaj);
            return veri;
        }).catch(function () {
            rejiNotu('Bağlantı kurulamadı.');
            return { success: false };
        });
    }

    function rejiFormKaydet() {
        const id = (document.getElementById('rejiFormId').value || '').trim();
        const govde = {
            islem: id ? 'platform_duzenle' : 'platform_ekle',
            id: id,
            ad: (document.getElementById('rejiFormAd').value || '').trim(),
            tur: document.getElementById('rejiFormTur').value,
            yayin_url: (document.getElementById('rejiFormUrl').value || '').trim(),
            sohbet_id: (document.getElementById('rejiFormSohbet').value || '').trim(),
            aktif: !!document.getElementById('rejiFormAktif').checked
        };
        if (!govde.ad) {
            rejiNotu('Platform adı gerekli.');
            return;
        }
        rejiPlatformIstegi(govde).then(function (veri) {
            if (veri && veri.success !== false) rejiFormKapat();
        });
    }

    function rejiYayiniGor(url) {
        const adres = String(url || '').trim();
        if (!/^https?:\/\//i.test(adres)) {
            rejiNotu('Bu platformda yayın linki yok.');
            return;
        }
        window.open(adres, 'rejiYayinOnizleme', 'popup=yes,width=390,height=700');
    }

    function rejiCevapGonder(id) {
        let girdi = null;
        document.querySelectorAll('.reji-telefon').forEach(function (kart) {
            if (kart.getAttribute('data-id') === id) girdi = kart.querySelector('.reji-cevap');
        });
        const metin = girdi ? girdi.value.trim() : '';
        if (!metin) {
            rejiNotu('Yanıt metni gerekli.');
            return;
        }
        rejiPlatformIstegi({ islem: 'platform_cevap', id: id, mesaj: metin }).then(function (veri) {
            if (veri && veri.success !== false && girdi) girdi.value = '';
        });
    }

    function rejiSatirBuKarta(kart, data) {
        const id = kart.getAttribute('data-id');
        const veri = data || {};
        if (veri.platform_id) return veri.platform_id === id;
        const idler = Array.isArray(veri.reji_idler) ? veri.reji_idler : [];
        return idler.indexOf(id) !== -1;
    }

    function rejiKartaSatir(kart, data) {
        const ekran = kart.querySelector('.reji-ekran');
        if (!ekran) return;
        const veri = data || {};
        const satir = {
            zaman: veri.zaman || '',
            kullanici: veri.kullanici || 'İzleyici',
            mesaj: veri.mesaj || '',
            pey: !!veri.pey,
            yanit: !!veri.yanit
        };
        if (!satir.mesaj) return;
        const imza = rejiImza(satir);
        let varMi = false;
        ekran.querySelectorAll('[data-imza]').forEach(function (oge) {
            if (oge.getAttribute('data-imza') === imza) varMi = true;
        });
        if (varMi) return;
        const kutu = document.createElement('div');
        kutu.setAttribute('data-imza', imza);
        kutu.setAttribute('data-zaman', satir.zaman);
        kutu.setAttribute('data-kullanici', satir.kullanici);
        kutu.setAttribute('data-mesaj', satir.mesaj);
        kutu.setAttribute('data-pey', satir.pey ? '1' : '0');
        kutu.setAttribute('data-yanit', satir.yanit ? '1' : '0');
        kutu.style.cssText = 'background:#111827; border-radius:8px; padding:6px 8px; font-size:12px;';
        const ust = document.createElement('div');
        ust.style.cssText = 'display:flex; justify-content:space-between; gap:6px; color:' + (satir.pey ? '#fde68a' : (satir.yanit ? '#86efac' : '#7dd3fc')) + '; font-weight:bold;';
        const kim = document.createElement('span');
        kim.textContent = satir.kullanici;
        const saat = document.createElement('span');
        saat.style.cssText = 'color:#94a3b8; font-weight:normal; font-size:10px;';
        saat.textContent = satir.zaman;
        ust.appendChild(kim);
        ust.appendChild(saat);
        const govde = document.createElement('div');
        govde.style.cssText = 'color:#f8fafc; word-break:break-word; margin-top:2px;';
        govde.textContent = satir.mesaj;
        kutu.appendChild(ust);
        kutu.appendChild(govde);
        ekran.appendChild(kutu);
        ekran.scrollTop = ekran.scrollHeight;
    }

    function rejiDuvarSatiri(data) {
        document.querySelectorAll('.reji-telefon').forEach(function (kart) {
            if (rejiSatirBuKarta(kart, data)) rejiKartaSatir(kart, data);
        });
    }

    function rejiMiniButon(etiket, islem, id) {
        const dugme = document.createElement('button');
        dugme.type = 'button';
        dugme.className = 'btn btn-sm';
        dugme.style.cssText = 'background:#1e293b; color:#e2e8f0; padding:3px 6px; font-size:11px;';
        dugme.textContent = etiket;
        dugme.setAttribute('data-reji-islem', islem);
        dugme.setAttribute('data-reji-id', id || '');
        return dugme;
    }

    function rejiYonetimCiz(liste) {
        const kutu = document.getElementById('rejiPlatformListe');
        if (!kutu) return;
        kutu.replaceChildren();
        (liste || []).forEach(function (kayit) {
            const satir = document.createElement('div');
            satir.style.cssText = 'display:flex; flex-wrap:wrap; gap:6px; align-items:center; background:#0f172a; border-radius:8px; padding:6px 8px;';
            const ad = document.createElement('span');
            ad.style.cssText = 'font-size:12px; color:#f8fafc; font-weight:bold;';
            ad.textContent = (REJI_IKON[kayit.tur] || '✦') + ' ' + (kayit.ad || '');
            const tur = document.createElement('span');
            tur.style.cssText = 'font-size:11px; color:#94a3b8;';
            tur.textContent = REJI_TUR_ETIKET[kayit.tur] || 'Özel';
            const lamba = document.createElement('span');
            lamba.style.cssText = 'font-size:11px; color:' + (kayit.aktif ? '#86efac' : '#fca5a5') + ';';
            lamba.textContent = kayit.aktif ? '● açık' : '● pasif';
            satir.appendChild(ad);
            satir.appendChild(tur);
            satir.appendChild(lamba);
            satir.appendChild(rejiMiniButon('Düzenle', 'duzenle', kayit.id));
            satir.appendChild(rejiMiniButon(kayit.aktif ? 'Pasif yap' : 'Aç', 'aktif', kayit.id));
            satir.appendChild(rejiMiniButon('Sil', 'sil', kayit.id));
            kutu.appendChild(satir);
        });
    }

    function rejiTelefonCiz(kayit) {
        const kart = document.createElement('article');
        kart.className = 'reji-telefon';
        kart.setAttribute('data-id', kayit.id);
        kart.setAttribute('data-tur', kayit.tur || '');
        kart.setAttribute('data-aktif', '1');
        kart.style.cssText = 'width:300px; height:580px; flex:0 0 300px; box-sizing:border-box; background:#0f172a; border:1px solid #334155; border-radius:28px; padding:12px; display:flex; flex-direction:column; gap:8px;';
        const ust = document.createElement('div');
        ust.style.cssText = 'display:flex; flex-direction:column; gap:6px;';
        const baslik = document.createElement('div');
        baslik.style.cssText = 'display:flex; align-items:center; gap:6px; min-width:0;';
        const ikon = document.createElement('span');
        ikon.textContent = REJI_IKON[kayit.tur] || '✦';
        ikon.style.color = '#fde68a';
        const ad = document.createElement('strong');
        ad.style.cssText = 'flex:1; min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; color:#f8fafc; font-size:13px;';
        ad.textContent = kayit.ad || '';
        const lamba = document.createElement('span');
        lamba.title = 'Canlı';
        lamba.style.cssText = 'width:10px; height:10px; border-radius:50%; background:#22c55e; box-shadow:0 0 8px #22c55e; flex:0 0 auto;';
        baslik.appendChild(ikon);
        baslik.appendChild(ad);
        baslik.appendChild(lamba);
        const dugmeler = document.createElement('div');
        dugmeler.style.cssText = 'display:flex; flex-wrap:wrap; gap:4px;';
        dugmeler.appendChild(rejiMiniButon('Düzenle', 'duzenle', kayit.id));
        dugmeler.appendChild(rejiMiniButon('Pasif yap', 'pasif', kayit.id));
        const gor = rejiMiniButon('👁️ Yayını Gör', 'gor', kayit.id);
        gor.setAttribute('data-reji-url', kayit.yayin_url || '');
        dugmeler.appendChild(gor);
        ust.appendChild(baslik);
        if (kayit.sohbet_id) {
            const sohbet = document.createElement('div');
            sohbet.style.cssText = 'font-size:10px; color:#94a3b8; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;';
            sohbet.textContent = kayit.sohbet_id;
            ust.appendChild(sohbet);
        }
        ust.appendChild(dugmeler);
        const ekran = document.createElement('div');
        ekran.className = 'reji-ekran';
        ekran.style.cssText = 'flex:1; min-height:0; overflow:auto; background:#020617; border-radius:16px; padding:8px; display:flex; flex-direction:column; gap:6px;';
        const cubuk = document.createElement('div');
        cubuk.style.cssText = 'display:flex; gap:6px; align-items:center;';
        const girdi = document.createElement('input');
        girdi.type = 'text';
        girdi.className = 'reji-cevap';
        girdi.maxLength = 500;
        girdi.placeholder = 'Cevap / Müdahale Yaz...';
        girdi.setAttribute('autocomplete', 'off');
        girdi.setAttribute('data-lpignore', 'true');
        girdi.style.cssText = 'flex:1; margin:0; min-width:0;';
        const gonder = document.createElement('button');
        gonder.type = 'button';
        gonder.className = 'btn btn-yellow btn-sm';
        gonder.textContent = 'Gönder';
        gonder.setAttribute('data-reji-islem', 'cevap');
        gonder.setAttribute('data-reji-id', kayit.id);
        cubuk.appendChild(girdi);
        cubuk.appendChild(gonder);
        kart.appendChild(ust);
        kart.appendChild(ekran);
        kart.appendChild(cubuk);
        (kayit.son_akis || []).forEach(function (satir) {
            rejiKartaSatir(kart, satir);
        });
        return kart;
    }

    function rejiDuvarCiz() {
        const liste = rejiPlatformlari();
        const imza = rejiYapiImza(liste);
        if (imza === rejiDuvarSonImza && document.getElementById('rejiDuvar')) return;
        rejiDuvarSonImza = imza;
        rejiYonetimCiz(liste);
        const duvar = document.getElementById('rejiDuvar');
        if (!duvar) return;
        duvar.replaceChildren();
        const aktifler = liste.filter(function (kayit) { return kayit && kayit.aktif; });
        if (!aktifler.length) {
            const bos = document.createElement('div');
            bos.style.cssText = 'font-size:12px; color:#94a3b8;';
            bos.textContent = 'Aktif platform yok. Yeni platform ekleyin veya pasif kaydı açın.';
            duvar.appendChild(bos);
            return;
        }
        aktifler.forEach(function (kayit) { duvar.appendChild(rejiTelefonCiz(kayit)); });
    }

    function rejiTikla(olay) {
        const hedef = olay.target.closest('[data-reji-islem]');
        const kutu = document.getElementById('rejiDuvarKutu');
        if (!hedef || !kutu || !kutu.contains(hedef)) return;
        const islem = hedef.getAttribute('data-reji-islem');
        const id = hedef.getAttribute('data-reji-id') || '';
        const kayit = rejiPlatformBul(id);
        if (islem === 'duzenle' && kayit) {
            rejiFormAc(kayit);
            return;
        }
        if (islem === 'gor') {
            rejiYayiniGor(hedef.getAttribute('data-reji-url') || (kayit && kayit.yayin_url));
            return;
        }
        if (islem === 'pasif' && id) {
            rejiPlatformIstegi({ islem: 'platform_aktif', id: id, aktif: false });
            return;
        }
        if (islem === 'aktif' && kayit) {
            rejiPlatformIstegi({ islem: 'platform_aktif', id: id, aktif: !kayit.aktif });
            return;
        }
        if (islem === 'sil' && id) {
            if (!window.confirm('Bu platform kaydı silinsin mi?')) return;
            rejiPlatformIstegi({ islem: 'platform_sil', id: id });
            return;
        }
        if (islem === 'cevap' && id) rejiCevapGonder(id);
    }

    const rejiDuvarKutu = document.getElementById('rejiDuvarKutu');
    if (rejiDuvarKutu) {
        rejiDuvarKutu.addEventListener('click', rejiTikla);
        rejiDuvarKutu.addEventListener('keydown', function (olay) {
            if (olay.key !== 'Enter' || !olay.target.classList.contains('reji-cevap')) return;
            olay.preventDefault();
            const kart = olay.target.closest('.reji-telefon');
            if (kart) rejiCevapGonder(kart.getAttribute('data-id'));
        });
    }
    const rejiPlatformEkleAc = document.getElementById('rejiPlatformEkleAc');
    if (rejiPlatformEkleAc) rejiPlatformEkleAc.addEventListener('click', function () { rejiFormAc(null); });
    const rejiFormKaydetDugme = document.getElementById('rejiFormKaydet');
    if (rejiFormKaydetDugme) rejiFormKaydetDugme.addEventListener('click', rejiFormKaydet);
    const rejiFormVazgec = document.getElementById('rejiFormVazgec');
    if (rejiFormVazgec) rejiFormVazgec.addEventListener('click', rejiFormKapat);
    const _rejiDuvarEskiCiz = canliYayinPaneliCiz;
    canliYayinPaneliCiz = function () {
        _rejiDuvarEskiCiz();
        try { rejiDuvarCiz(); } catch (hata) { console.error(hata); }
    };
    socket.on('reji_duvar_satiri', function (data) {
        rejiDuvarSatiri(data || {});
    });
    socket.on('pey_guncellendi', function (data) {
        if (!data || !adminOlayBirKez('reji_pey_duvar', data)) return;
        const tur = rejiTurCoz(data.platform || '');
        if (!tur) return;
        const idler = rejiPlatformlari().filter(function (kayit) {
            return kayit && kayit.aktif && kayit.tur === tur;
        }).map(function (kayit) { return kayit.id; });
        rejiDuvarSatiri({
            tur: tur,
            reji_idler: idler,
            kullanici: data.ad || data.kazanan || 'Pey',
            mesaj: 'PEY ' + (data.pey != null ? data.pey : '') + ' TL',
            pey: true,
            zaman: ''
        });
    });


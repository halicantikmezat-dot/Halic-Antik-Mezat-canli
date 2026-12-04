    // === ŞİRKET VE BANKA BİLGİLERİ ŞABLONU (BURADAN DÜZENLEYİN) ===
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

    function kurumsalBilgileriYerlestir() {
        document.querySelectorAll("[data-kurumsal]").forEach(function (el) {
            var alan = el.getAttribute("data-kurumsal");
            el.textContent = KURUMSAL_BILGILER[alan] == null ? "" : String(KURUMSAL_BILGILER[alan]);
        });
        var harita = document.getElementById("kurumsalHarita");
        if (harita) {
            harita.href = String(KURUMSAL_BILGILER.haritaUrl || "#");
            harita.target = "_blank";
            harita.rel = "noopener noreferrer";
        }
        document.querySelectorAll(".iban-kopyala").forEach(function (btn) {
            if (btn.dataset.bagli === "1") return;
            btn.dataset.bagli = "1";
            btn.addEventListener("click", function () {
                var iban = String(KURUMSAL_BILGILER.iban || "");
                var eski = "📋 IBAN Kopyala";
                var bildir = function () {
                    btn.textContent = "✓ IBAN Kopyalandı";
                    setTimeout(function () { btn.textContent = eski; }, 2000);
                };
                if (navigator.clipboard && navigator.clipboard.writeText) {
                    navigator.clipboard.writeText(iban).then(bildir).catch(function () {
                        kurumsalYedekKopyala(iban);
                        bildir();
                    });
                    return;
                }
                kurumsalYedekKopyala(iban);
                bildir();
            });
        });
    }

    function kurumsalYedekKopyala(metin) {
        var alan = document.createElement("textarea");
        alan.value = metin;
        alan.setAttribute("readonly", "");
        alan.style.position = "fixed";
        alan.style.left = "-9999px";
        document.body.appendChild(alan);
        alan.select();
        try { document.execCommand("copy"); } catch (e) {}
        document.body.removeChild(alan);
    }

    function kurumsalBilgileriSunucudanAl() {
        fetch("/kurumsal-bilgiler")
            .then(function (r) { return r.json(); })
            .then(function (data) {
                if (!data || typeof data !== "object") return;
                Object.keys(KURUMSAL_BILGILER).forEach(function (alan) {
                    if (data[alan] != null) KURUMSAL_BILGILER[alan] = String(data[alan]);
                });
                kurumsalBilgileriYerlestir();
            })
            .catch(function () {});
    }

    document.addEventListener("DOMContentLoaded", function () {
        kurumsalBilgileriYerlestir();
    });
    window.addEventListener("load", function () {
        setTimeout(kurumsalBilgileriSunucudanAl, 2500);
    });

    function cihazKimligi() {
        let id = '';
        try { id = localStorage.getItem('halic_cihaz_id') || ''; } catch (e) {}
        if (!id) {
            id = (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : (String(Date.now()) + Math.random().toString(16).slice(2));
            try { localStorage.setItem('halic_cihaz_id', id); } catch (e) {}
        }
        document.cookie = 'halic_cihaz=' + encodeURIComponent(id) + ';path=/;max-age=31536000;SameSite=Lax';
        return id;
    }
    cihazKimligi();

    function escapeHtml(str) {
        if (!str) return '';
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');
    }

    function mezatSocketAdresi() {
        const host = window.location.hostname;
        if (host === 'localhost' || host === '127.0.0.1') return 'http://localhost:5000';
        return window.location.origin;
    }

    const socket = io(mezatSocketAdresi(), { 
        transports: ['websocket', 'polling'],
        secure: mezatSocketAdresi().indexOf('https://') === 0,
        reconnection: true,
        reconnectionAttempts: Infinity,
        reconnectionDelay: 1000,
        upgrade: true,
        rememberUpgrade: true
    });

    const urlParams = new URLSearchParams(window.location.search);
    const rozetDukkan = document.getElementById('aktifDukkanRozet');
    const sunucuDukkan = (rozetDukkan ? (rozetDukkan.getAttribute('data-dukkan') || '') : '').trim().toLowerCase();
    const urlDukkan = (urlParams.get('dukkan') || '').trim().toLowerCase();
    let aktifDukkan = urlDukkan || sunucuDukkan || 'diger';
    let dukkanlar = {};

    let kullaniciAdi = "", kullaniciId = null, kullaniciTel = "", kullaniciMail = "";
    let kullaniciDogrulandi = false;
    let secilenArsivUrunId = null;
    let aktifSahneUrunId = null;
    let sahnedekiUrunSatildiMi = false;
    let sahneKapali = false;
    let digerCanliPey = false;
    let digerSecere = "";

    function digerCanliPeyMi(urun) {
        if (aktifDukkan !== 'diger' || !urun) return false;
        const ad = String(urun.ad || urun.urun_adi || '');
        return ad === 'Canlı Yayın Ürünü' || urun.kaynak_tipi === 'canli_yayin';
    }
    let sahneBeklemeMetni = "Yeni ürün sahneye bekleniyor...";
    let sonBulunanUrunler = [];
    let audioCtx = null;
    let hlsInstance = null;
    let sonYuklenenSahneMedyaUrl = null;
    let sonGorulenPey = 0;
    let aktifAcilisFiyati = 0;
    let serbestArtis = false;
    let aktifUrunMedyalari = [];
    let peyGonderiliyorMu = false;
    let aramaZamanlayici = null;
    let katalogAramaNesli = 0;
    let kategoriFiltreNesli = 0;
    let aktifHemenAlStatik = 0;

    let zoomDonguZamanlayici = null;
    let tanitimModuAktif = false;

    let aktifParaBirimi = "TRY";
    const kurlar = { "TRY": 1.0, "USD": 34.20, "EUR": 37.50 };

    let izleyiciRecorder = null;
    let izleyiciStream = null;
    let izleyiciChunks = [];
    let sesTanima = null;
    let sesDinleniyor = false;
    let sesBitirIstendi = false;
    let sesMetin = '';

    const sahneDom = {
        yuzer: document.getElementById("yuzerSohbet"),
        online: document.getElementById("onlineCount"),
        cornerIz: document.getElementById("cornerIzleyici")
    };
    let sesNesil = 0;
    let sesKaynaklari = [];
    let sesZaman = 0;
    let sesArtik = new Uint8Array(0);

    function sesBaglaminiAc() {
        if (!audioCtx) audioCtx = new (window.AudioContext || window.webkitAudioContext)();
        if (audioCtx.state === 'suspended' || audioCtx.state === 'interrupted') {
            audioCtx.resume().catch(function () {});
        }
        return audioCtx;
    }

    function sesAkisiniKes() {
        sesArtik = new Uint8Array(0);
        sesZaman = 0;
        sesKaynaklari.forEach(function (kaynak) {
            try { kaynak.stop(); } catch (e) {}
        });
        sesKaynaklari = [];
    }

    function pcmCoz(b64) {
        const ikili = atob(b64);
        const bayt = new Uint8Array(ikili.length);
        for (let i = 0; i < ikili.length; i++) bayt[i] = ikili.charCodeAt(i);
        return bayt;
    }

    function pcmBirlestir(eski, yeni) {
        if (!eski.length) return yeni;
        const birlesik = new Uint8Array(eski.length + yeni.length);
        birlesik.set(eski, 0);
        birlesik.set(yeni, eski.length);
        return birlesik;
    }

    function pcmTamponuOynat(ornekler, ornekleme) {
        const ctx = sesBaglaminiAc();
        const oran = ornekleme || 24000;
        const yuzer = new Float32Array(ornekler.length);
        for (let i = 0; i < ornekler.length; i++) yuzer[i] = ornekler[i] / 32768;
        const tampon = ctx.createBuffer(1, yuzer.length, oran);
        tampon.copyToChannel(yuzer, 0);
        const kaynak = ctx.createBufferSource();
        kaynak.buffer = tampon;
        kaynak.connect(ctx.destination);
        const simdi = ctx.currentTime;
        if (sesZaman < simdi + 0.02) sesZaman = simdi + 0.03;
        kaynak.start(sesZaman);
        sesZaman += tampon.duration;
        sesKaynaklari.push(kaynak);
        kaynak.onended = function () {
            const sira = sesKaynaklari.indexOf(kaynak);
            if (sira >= 0) sesKaynaklari.splice(sira, 1);
        };
    }

    function sesParcasiAl(data) {
        if (!data || data.dukkan !== aktifDukkan || data.nesil !== sesNesil || !data.pcm) return;
        const bayt = pcmBirlestir(sesArtik, pcmCoz(data.pcm));
        const tam = bayt.length - (bayt.length % 2);
        if (tam < 2) {
            sesArtik = bayt;
            return;
        }
        sesArtik = bayt.slice(tam);
        const ornek = new Int16Array(bayt.buffer, bayt.byteOffset, tam / 2);
        pcmTamponuOynat(ornek, data.ornekleme || 24000);
    }

    async function dukkanMenuYukle() {
        try {
            const res = await fetch('/api/dukkanlar', { cache: 'no-store' });
            if (!res.ok) return;
            const data = await res.json();
            const gelen = (data && data.dukkanlar) ? data.dukkanlar : {};
            if (!Object.keys(gelen).length) return;
            dukkanlar = gelen;

            const navBar = document.getElementById('menuDukkanlar');
            const serit = document.getElementById('shopNavBar');
            if (navBar) navBar.innerHTML = '';
            if (serit) serit.innerHTML = '';
            for (const [kod, d] of Object.entries(dukkanlar)) {
                if (navBar) {
                    const btn = document.createElement('a');
                    const siniflar = [];
                    if (kod === aktifDukkan) siniflar.push('active');
                    if (!d.canli) siniflar.push('dukkan-sonuk');
                    btn.className = siniflar.join(' ');
                    btn.href = `/?dukkan=${encodeURIComponent(kod)}`;
                    btn.setAttribute('data-dukkan', kod);
                    btn.innerHTML = escapeHtml(d.ad) + (d.canli ? ' <span class="canli-rozet"><span class="canli-nokta"></span> CANLI</span>' : '');
                    btn.addEventListener('click', function (e) {
                        if (e.defaultPrevented) return;
                        e.preventDefault();
                        dukkanDegistir(kod);
                    });
                    navBar.appendChild(btn);
                }
                if (serit) {
                    const gecis = document.createElement('a');
                    gecis.className = 'shop-nav-btn' + (kod === aktifDukkan ? ' active' : '');
                    gecis.href = `/?dukkan=${encodeURIComponent(kod)}`;
                    gecis.setAttribute('data-dukkan', kod);
                    gecis.innerHTML = escapeHtml(d.ad) + (d.canli ? ' <span class="canli-nokta"></span>' : '');
                    gecis.addEventListener('click', function (e) {
                        if (e.defaultPrevented) return;
                        e.preventDefault();
                        dukkanDegistir(kod);
                    });
                    serit.appendChild(gecis);
                }
            }
            if (typeof canliYayinSekmeNoktasi === 'function') canliYayinSekmeNoktasi();

            const ad = dukkanlar[aktifDukkan] ? dukkanlar[aktifDukkan].ad : aktifDukkan.toUpperCase();
            document.getElementById('aktifDukkanRozet').innerText = ad.toUpperCase();
            document.getElementById('linkVitrin').href = `/vitrin?dukkan=${encodeURIComponent(aktifDukkan)}`;
        } catch(e) {}
    }

    function dukkanCanliIsaretle(harita) {
        if (!harita) return;
        Object.keys(harita).forEach(function (kod) {
            const canli = !!harita[kod];
            if (dukkanlar[kod]) dukkanlar[kod].canli = canli;
            document.querySelectorAll('[data-dukkan="' + kod + '"]').forEach(function (el) {
                el.classList.toggle('dukkan-sonuk', !canli && !el.classList.contains('shop-nav-btn'));
                const nokta = el.querySelector('.canli-nokta');
                const rozet = el.querySelector('.canli-rozet');
                if (canli && !nokta) {
                    if (el.classList.contains('shop-nav-btn')) {
                        el.insertAdjacentHTML('beforeend', ' <span class="canli-nokta"></span>');
                    } else {
                        el.insertAdjacentHTML('beforeend', ' <span class="canli-rozet"><span class="canli-nokta"></span> CANLI</span>');
                    }
                } else if (!canli) {
                    if (rozet) rozet.remove();
                    else if (nokta) nokta.remove();
                }
            });
            if (typeof canliYayinSekmeNoktasi === 'function') canliYayinSekmeNoktasi();
        });
    }

    let digerIzleyiciZamanlayici = null;
    let digerIzleyiciNesil = 0;
    let digerIzleyiciDinleyiciKuruldu = false;

    function digerIzleyiciOturum() {
        let token = sessionStorage.getItem('diger_izleyici_oturum');
        if (!token) {
            token = (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : (String(Date.now()) + Math.random().toString(16).slice(2));
            sessionStorage.setItem('diger_izleyici_oturum', token);
        }
        return token;
    }

    function digerIzleyiciNesilAl() {
        if (!digerIzleyiciNesil) {
            digerIzleyiciNesil = Number(sessionStorage.getItem('diger_izleyici_nesil') || '0') + 1;
            sessionStorage.setItem('diger_izleyici_nesil', String(digerIzleyiciNesil));
        }
        return digerIzleyiciNesil;
    }

    function digerIzleyiciPaket() {
        const kayitli = (localStorage.getItem('halic_antik_ad') || kullaniciAdi || 'Misafir').replace(/^\[.*?\]\s*/, '').trim();
        return {
            dukkan: 'diger',
            oturum: digerIzleyiciOturum(),
            nesil: digerIzleyiciNesilAl(),
            isim: kayitli || 'Misafir',
            kullanici_id: kullaniciId || ''
        };
    }

    function digerIzleyiciNabiz() {
        if (aktifDukkan !== 'diger' || !socket || !socket.connected) return;
        socket.emit('diger_izleyici_nabiz', digerIzleyiciPaket());
    }

    function digerIzleyiciAyrilIste() {
        if (aktifDukkan !== 'diger' || !digerIzleyiciNesil) return;
        const paket = digerIzleyiciPaket();
        const govde = JSON.stringify(paket);
        if (navigator.sendBeacon) {
            try {
                navigator.sendBeacon('/api/diger/izleyici-ayril', new Blob([govde], { type: 'application/json' }));
            } catch (e) {}
        }
        if (socket && socket.connected) socket.emit('diger_izleyici_ayril', paket);
    }

    function digerIzleyiciIzle() {
        if (aktifDukkan !== 'diger') {
            if (digerIzleyiciZamanlayici) {
                clearInterval(digerIzleyiciZamanlayici);
                digerIzleyiciZamanlayici = null;
            }
            return;
        }
        digerIzleyiciDinleyicileriKur();
        digerIzleyiciNabiz();
        if (!digerIzleyiciZamanlayici) {
            digerIzleyiciZamanlayici = setInterval(digerIzleyiciNabiz, 5000);
        }
    }

    function digerIzleyiciDinleyicileriKur() {
        if (digerIzleyiciDinleyiciKuruldu) return;
        digerIzleyiciDinleyiciKuruldu = true;
        const sayfadanCik = function () {
            if (digerIzleyiciZamanlayici) {
                clearInterval(digerIzleyiciZamanlayici);
                digerIzleyiciZamanlayici = null;
            }
            digerIzleyiciAyrilIste();
        };
        window.addEventListener('pagehide', sayfadanCik);
        window.addEventListener('beforeunload', sayfadanCik);
        document.addEventListener('visibilitychange', function () {
            if (aktifDukkan !== 'diger') return;
            if (document.visibilityState === 'hidden') sayfadanCik();
            else digerIzleyiciIzle();
        });
    }

    function dukkanDegistir(kod) {
        kod = String(kod || '').trim().toLowerCase();
        if (!kod || kod === aktifDukkan) return;
        if (aktifDukkan === 'diger' && kod !== 'diger') {
            if (digerIzleyiciZamanlayici) {
                clearInterval(digerIzleyiciZamanlayici);
                digerIzleyiciZamanlayici = null;
            }
            digerIzleyiciAyrilIste();
            digerKameraSahneyiBirak();
        }
        socket.emit('leave_dukkan', { dukkan: aktifDukkan });
        aktifDukkan = kod;
        const adres = new URL(window.location.href);
        adres.searchParams.set('dukkan', kod);
        history.replaceState({}, '', adres.pathname + adres.search);
        const ad = dukkanlar[kod] ? dukkanlar[kod].ad : kod;
        const rozet = document.getElementById('aktifDukkanRozet');
        if (rozet) {
            rozet.innerText = String(ad).toUpperCase();
            rozet.setAttribute('data-dukkan', kod);
        }
        const vitrin = document.getElementById('linkVitrin');
        if (vitrin) vitrin.href = '/vitrin?dukkan=' + encodeURIComponent(kod);
        document.querySelectorAll('#shopNavBar a, #menuDukkanlar a').forEach(function (el) {
            el.classList.toggle('active', el.getAttribute('data-dukkan') === kod);
        });
        if (katalogPaneliAcikMi()) katalogAcikkenDukkanYenile();
        satildiDamgasiniGizle();
        kargoKumbarasiniCiz();
        odayaKatil();
        canliDurumuGetirHafif(true);
        canliYayinArayuzunuCiz();
    }

    function odayaKatil() {
        const kayitli = (localStorage.getItem('halic_antik_ad') || kullaniciAdi || 'Misafir').replace(/^\[.*?\]\s*/, '').trim();
        const paket = { dukkan: aktifDukkan, isim: kayitli || 'Misafir', kullanici_id: kullaniciId || '' };
        if (aktifDukkan === 'diger') {
            const kimlik = digerIzleyiciPaket();
            paket.oturum = kimlik.oturum;
            paket.nesil = kimlik.nesil;
        }
        socket.emit('join_dukkan', paket);
        digerIzleyiciIzle();
        canliKameraIzle();
        azSonraSahneyiGetir();
    }

    let izleyiciIsimleri = [];
    let incelemeAcik = false;
    let canliSahneAnlik = null;
    let katalogdan_incelemeye_gecildi = false;
    let katalogKaydirmaKonumu = 0;
    let katalogCekmeceKaydirma = 0;

    function genelMenuAcKapa() {
        const menu = document.getElementById('genelMenu');
        const perde = document.getElementById('menuPerde');
        if (!menu) return;
        const acik = menu.classList.toggle('acik');
        if (perde) perde.hidden = !acik;
        if (acik) dukkanMenuYukle();
    }

    let menuGeriDon = false;

    function menuIslem(fn) {
        menuGeriDon = true;
        const menu = document.getElementById('genelMenu');
        const perde = document.getElementById('menuPerde');
        if (menu) menu.classList.remove('acik');
        if (perde) perde.hidden = true;
        if (typeof fn === 'function') fn();
    }

    function menuGeriGetir() {
        if (!menuGeriDon) return false;
        menuGeriDon = false;
        const menu = document.getElementById('genelMenu');
        const perde = document.getElementById('menuPerde');
        if (menu) menu.classList.add('acik');
        if (perde) perde.hidden = false;
        if (typeof dukkanMenuYukle === 'function') dukkanMenuYukle();
        return true;
    }

    function kurumsalIzleyiciAc() {
        kurumsalBilgileriYerlestir();
        const kutu = document.getElementById('kurumsalIzleyiciModal');
        if (kutu) kutu.style.display = 'flex';
        fetch("/kurumsal-bilgiler?t=" + Date.now(), { cache: "no-store" })
            .then(function (r) { return r.json(); })
            .then(function (data) {
                if (!data || typeof data !== "object") return;
                Object.keys(KURUMSAL_BILGILER).forEach(function (alan) {
                    if (data[alan] != null) KURUMSAL_BILGILER[alan] = String(data[alan]);
                });
                kurumsalBilgileriYerlestir();
            })
            .catch(function () {});
    }

    function kurumsalIzleyiciKapat() {
        const kutu = document.getElementById('kurumsalIzleyiciModal');
        if (kutu) kutu.style.display = 'none';
        menuGeriGetir();
    }

    let dinlemeAcik = false;
    let tanitimIptal = false;

    function dinlemeyiDurdur() {
        sesNesil = 0;
        sesAkisiniKes();
    }

    function dinleDugmesiniYaz(yazi) {
        const btn = document.getElementById('btnDinleKisa');
        if (!btn) return;
        btn.title = yazi;
        btn.setAttribute("aria-label", yazi);
        btn.textContent = String(yazi).indexOf('Konuşuyor') >= 0 ? '🗣️' : '🔊';
    }

    function baslikTekrariTemizle(metin) {
        let s = String(metin || '').replace(/\s+/g, ' ').trim();
        s = s.replace(/Kayıtta malzeme,?\s*el işçiliği ve dönem ayrıca teyit edilmemiş\.?/gi, '');
        s = s.replace(/Malzeme, el işçiliği ve dönem kayda göre şöyle:\s*/gi, '');
        const baslikEl = document.getElementById('aktif_baslik');
        const baslik = (baslikEl ? baslikEl.textContent : '').replace(/^LOT\s*#\S+\s*-\s*/i, '').trim();
        if (baslik.length > 3) {
            const kacis = baslik.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
            s = s.replace(new RegExp('(?:' + kacis + '[\\s\\.…,!-]*){2,}', 'gi'), baslik + ' ');
        }
        return s.replace(/\s+/g, ' ').trim();
    }

    function sahneVideosu() {
        const video = document.getElementById('stageVideo');
        if (!video || !video.isConnected) return null;
        const stil = window.getComputedStyle(video);
        if (stil.display === 'none' || stil.visibility === 'hidden') return null;
        return video;
    }

    function tanitimSesiniDurdur() {
        tanitimIptal = true;
        anonsKuyrugu = anonsKuyrugu.filter(function (oge) {
            return !oge || oge.tur !== 'tanitim';
        });
        if (!currentAudio || currentAudio.dataset.tur !== 'tanitim') return;
        currentAudio.onended = null;
        currentAudio.onerror = null;
        try {
            currentAudio.pause();
            currentAudio.currentTime = 0;
        } catch (e) {}
        if (window.aktifSes === currentAudio) window.aktifSes = null;
        currentAudio = null;
        anonsMesgul = false;
        if (anonsKuyrugu.length) anonsBaslat(anonsKuyrugu.shift());
    }

    function bilgiKartiniAcKapa() {
        if (aktifDukkan === 'diger') {
            canliSesleriAc();
            return;
        }
        const video = sahneVideosu();
        if (video) {
            video.muted = !video.muted;
            const btn = document.getElementById('btnDinleKisa');
            if (btn) {
                btn.textContent = video.muted ? '🔇' : '🔊';
                btn.title = video.muted ? 'Ses Kapalı' : 'Ses Açık';
                btn.setAttribute("aria-label", video.muted ? "Sesi aç" : "Sesi kapat");
            }
            return;
        }
        const kart = document.getElementById('bilgiKarti');
        if (!kart) return;
        if (dinlemeAcik) {
            dinlemeAcik = false;
            kart.hidden = true;
            tanitimSesiniDurdur();
            dinleDugmesiniYaz('🔊 Dinle');
            return;
        }
        dinlemeAcik = true;
        tanitimIptal = false;
        kart.hidden = false;
        dinleDugmesiniYaz('🔊 Konuşuyor...');
        sahneAnlatiminiBaslat();
    }

    let sunucuTtsSes = null;
    let sunucuTtsNesil = 0;
    let slaytEslikAni = 0;
    let slaytEslikSira = 0;
    const SLAYT_ESLIKLERI = [
        "Bakın şu işçiliğe, detaylara yakından bakın dostlar!",
        "Şu köşeyi kaçırmayın, el emeği burada konuşuyor.",
        "Yaklaşın, bu karede parça kendini ele veriyor.",
        "Bir de bu açıdan bakın, vitrin böyle durmaz."
    ];

    function sunucuTtsDurdur() {
        sunucuTtsNesil += 1;
        if (!sunucuTtsSes) return;
        try {
            sunucuTtsSes.onended = null;
            sunucuTtsSes.onerror = null;
            sunucuTtsSes.pause();
        } catch (e) {}
        sunucuTtsSes = null;
    }

    function sunucuTtsCal(metin, bildirim, bitti) {
        const yazi = String(metin || "").trim();
        sunucuTtsNesil += 1;
        const nesil = sunucuTtsNesil;
        if (!yazi) {
            if (typeof bitti === "function") bitti();
            return;
        }
        if (bildirim && typeof showToast === "function") showToast(bildirim);
        if (sunucuTtsSes) {
            try {
                sunucuTtsSes.onended = null;
                sunucuTtsSes.onerror = null;
                sunucuTtsSes.pause();
            } catch (e) {}
            sunucuTtsSes = null;
        }
        fetch("/api/tts", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ text: yazi })
        }).then(function (r) {
            if (!r.ok) throw new Error("tts");
            return r.blob();
        }).then(function (blob) {
            if (nesil !== sunucuTtsNesil) return;
            if (!blob || !blob.size) throw new Error("bos");
            if (sunucuTtsSes) {
                try { sunucuTtsSes.pause(); } catch (e) {}
            }
            const url = URL.createObjectURL(blob);
            sunucuTtsSes = new Audio(url);
            sunucuTtsSes.setAttribute("playsinline", "");
            sunucuTtsSes.playsInline = true;
            var bittiCagrildi = false;
            function bitir() {
                if (nesil !== sunucuTtsNesil || bittiCagrildi) return;
                bittiCagrildi = true;
                if (typeof bitti === "function") bitti();
            }
            sunucuTtsSes.onended = bitir;
            sunucuTtsSes.onerror = bitir;
            sunucuTtsSes.play().catch(function () {
                if (nesil !== sunucuTtsNesil) return;
                if (typeof bitti === "function") bitti();
            });
        }).catch(function () {
            if (nesil !== sunucuTtsNesil) return;
            if (typeof showToast === "function") showToast("Ses şu an çıkmadı, metin ekranda duruyor.");
            if (typeof bitti === "function") bitti();
        });
    }

    function slaytSunucuEsligi() {
        return;
    }

    function sahneAnlatiminiBaslat() {
        if (sahneKapali || sahnedekiUrunSatildiMi || !aktifSahneUrunId) {
            showToast("Bu ürün satılmıştır, sıradaki eser sahneye alınacaktır.");
            return;
        }
        const tanitim = document.getElementById('tanitimMetni');
        const okunacak = ((tanitim && tanitim.textContent) || '').trim();
        if (!okunacak || /sahnede ürün bulunmamaktadır|sahneye bekleniyor|hazırlanıyor/i.test(okunacak)) {
            showToast("Bu ürün satılmıştır, sıradaki eser sahneye alınacaktır.");
            return;
        }
        sunucuTtsCal(okunacak, "Eser Hikâyesi Okunuyor");
    }

    function izleyiciListesiniAc() {
        const liste = document.getElementById('izleyiciIsimListesi');
        const modal = document.getElementById('izleyiciModal');
        if (!liste || !modal) return;
        liste.innerHTML = '';
        const adlar = izleyiciIsimleri.length ? izleyiciIsimleri : ['Henüz isim bildiren izleyici yok'];
        adlar.forEach(function (ad) {
            const li = document.createElement('li');
            li.textContent = ad;
            liste.appendChild(li);
        });
        modal.style.display = 'flex';
    }

    function kayanBantaEkle(html) {
        const ticker = document.getElementById('bidTickerStream');
        if (!ticker) return;
        const item = document.createElement('div');
        item.className = 'pey-ticker-oge';
        item.innerHTML = html;
        ticker.appendChild(item);
        const ogeler = ticker.getElementsByClassName('pey-ticker-oge');
        while (ogeler.length > 2) ogeler[0].remove();
    }

    function kisaIsim(ad) {
        return String(ad || 'Yok').replace(/^\[.*?\]\s*/, '').trim() || 'Yok';
    }

    function platformRozeti(platform) {
        const p = String(platform || 'Web').toLowerCase();
        if (p.indexOf('facebook') !== -1 || p.indexOf('[fb]') !== -1 || p === 'fb') return { ikon: 'f', etiket: 'FB' };
        if (p.indexOf('instagram') !== -1 || p.indexOf('[ig]') !== -1 || p === 'ig') return { ikon: '◎', etiket: 'IG' };
        if (p.indexOf('tiktok') !== -1 || p.indexOf('[tt]') !== -1 || p === 'tt') return { ikon: '♪', etiket: 'TT' };
        if (p.indexOf('youtube') !== -1 || p.indexOf('[yt]') !== -1 || p === 'yt') return { ikon: '▷', etiket: 'YT' };
        return { ikon: '●', etiket: 'WEB' };
    }

    function peyBandinaYaz(platform, ad, tutar) {
        const rozet = platformRozeti(platform);
        kayanBantaEkle(`${rozet.ikon} [${rozet.etiket}] ${escapeHtml(kisaIsim(ad))}: ${formatFiyat(tutar)}`);
    }

    let digerCanliMicKapali = false;
    let digerSpikerSessiz = false;
    let patronSesIstendi = false;
    let spikerSesIstendi = false;
    let izleyiciSesKapisiAcik = false;
    let digerSecereSesi = null;
    let canliKameraPc = null;
    let canliKameraYayinci = '';
    let canliKameraBuzKuyrugu = [];
    let canliKameraYayinda = false;
    let canliKameraBekleme = null;
    let yuzerCanliAcik = false;
    let yuzerCanliZamanlayici = null;
    let yuzerCanliHazir = false;
    let yuzerCanliBaglaniyor = false;

    function canliKameraVideosunuAyir() {
        const video = document.getElementById('canliKameraVideo');
        if (video && video.parentNode) video.parentNode.removeChild(video);
        return video;
    }

    function canliKameraVideosunuYerlestir(video) {
        const el = video || document.getElementById('canliKameraVideo');
        if (!el) return;
        const canli = !!(el.srcObject && el.srcObject.getVideoTracks && el.srcObject.getVideoTracks().some(function (iz) { return iz.readyState === 'live'; }));
        if (yuzerCanliAcik) {
            const slot = document.getElementById('yuzerCanliVideo');
            if (slot && el.parentNode !== slot) slot.appendChild(el);
            const sahne = document.getElementById('medyaKapsayici');
            if (sahne) {
                sahne.classList.remove('canli-kamera-acik');
                sahne.classList.remove('kamera-bekliyor');
            }
            return;
        }
        const kutu = document.getElementById('medyaKapsayici');
        if (!kutu) return;
        if (el.parentNode !== kutu) kutu.appendChild(el);
        kutu.classList.toggle('canli-kamera-acik', canli);
        if (canli) kutu.classList.remove('kamera-bekliyor');
    }

    function canliKameraBeklemeDurdur() {
        if (!canliKameraBekleme) return;
        clearInterval(canliKameraBekleme);
        canliKameraBekleme = null;
    }

    function canliKameraBeklemesiGoster() {
        if (yuzerCanliAcik) return;
        const kutu = document.getElementById('medyaKapsayici');
        const video = document.getElementById('canliKameraVideo');
        if (video) video.srcObject = null;
        if (!kutu) return;
        kutu.classList.remove('canli-kamera-acik');
        kutu.classList.add('kamera-bekliyor');
        let yazi = kutu.querySelector('[data-kamera-bekleme]');
        if (!yazi) {
            yazi = document.createElement('p');
            yazi.setAttribute('data-kamera-bekleme', '1');
            yazi.style.cssText = 'color: var(--text-muted); font-size: 10px; font-weight:bold;';
            yazi.textContent = '📺 Canlı Sahne Bekleniyor...';
            kutu.appendChild(yazi);
        }
    }

    function canliKameraBeklet() {
        if (aktifDukkan !== 'diger') {
            if (yuzerCanliAcik && yuzerCanliYayinVarMi()) return;
            canliKameraKapat();
            return;
        }
        if (canliKameraPc) {
            try { canliKameraPc.close(); } catch (e) {}
            canliKameraPc = null;
        }
        canliKameraBuzKuyrugu = [];
        canliKameraBeklemesiGoster();
        if (canliKameraBekleme) return;
        canliKameraBekleme = setInterval(function () {
            if (aktifDukkan !== 'diger') {
                canliKameraBeklemeDurdur();
                return;
            }
            const video = document.getElementById('canliKameraVideo');
            const suruyor = video && video.srcObject && video.srcObject.getVideoTracks && video.srcObject.getVideoTracks().some(function (iz) { return iz.readyState === 'live'; });
            if (suruyor) {
                canliKameraBeklemeDurdur();
                return;
            }
            canliKameraIzle();
        }, 2000);
    }

    function sahneKutusunuYaz(kutu, html) {
        const bekliyor = kutu.classList.contains('kamera-bekliyor');
        const video = canliKameraVideosunuAyir();
        kutu.innerHTML = html;
        canliKameraVideosunuYerlestir(video);
        if (bekliyor) canliKameraBeklemesiGoster();
    }

    function canliKameraSesiniAc(zorla) {
        const video = document.getElementById('canliKameraVideo');
        if (!video || !video.srcObject) return;
        if (digerCanliMicKapali && !zorla && !patronSesIstendi) {
            video.muted = true;
            try { video.volume = 0; } catch (e) {}
            if (video.srcObject.getAudioTracks) {
                video.srcObject.getAudioTracks().forEach(function (iz) {
                    try { iz.enabled = false; } catch (err) {}
                });
            }
            return;
        }
        if (video.srcObject.getAudioTracks) {
            video.srcObject.getAudioTracks().forEach(function (iz) {
                try { iz.enabled = true; } catch (err) {}
            });
        }
        video.muted = false;
        video.removeAttribute("muted");
        try { video.volume = 1; } catch (e) {}
        const deneme = video.play();
        if (deneme && deneme.catch) deneme.catch(function () {});
    }

    function canliKameraBuzEkle(pc, aday) {
        if (!pc || !aday) return;
        if (!pc.remoteDescription) {
            canliKameraBuzKuyrugu.push(aday);
            return;
        }
        pc.addIceCandidate(aday).catch(function () {});
    }

    function canliKameraKapat(koruPencere) {
        canliKameraYayinda = false;
        canliKameraYayinci = '';
        canliKameraBuzKuyrugu = [];
        canliKameraBeklemeDurdur();
        if (canliKameraPc) {
            try { canliKameraPc.close(); } catch (e) {}
            canliKameraPc = null;
        }
        if (!koruPencere) yuzerCanliGizle();
        const video = document.getElementById('canliKameraVideo');
        if (video) {
            video.srcObject = null;
            if (!koruPencere) video.muted = true;
        }
        if (!koruPencere) canliKameraVideosunuYerlestir(video);
        const kutu = document.getElementById('medyaKapsayici');
        if (kutu && !koruPencere) {
            kutu.classList.remove('canli-kamera-acik');
            kutu.classList.remove('kamera-bekliyor');
            const yazi = kutu.querySelector('[data-kamera-bekleme]');
            if (yazi) yazi.remove();
        }
    }

    function yuzerCanliYayinVarMi() {
        const video = document.getElementById('canliKameraVideo');
        if (!video || !video.srcObject || !video.srcObject.getVideoTracks) return false;
        return video.srcObject.getVideoTracks().some(function (iz) { return iz.readyState === 'live'; });
    }

    function yuzerPipDestekli() {
        const video = document.getElementById('canliKameraVideo');
        if (!video) return false;
        if (document.pictureInPictureEnabled && typeof video.requestPictureInPicture === 'function') return true;
        return typeof video.webkitSetPresentationMode === 'function';
    }

    function yuzerDisPencere() {
        const video = document.getElementById('canliKameraVideo');
        if (!video) return;
        if (document.pictureInPictureElement === video) {
            document.exitPictureInPicture().catch(function () {});
            return;
        }
        if (document.pictureInPictureEnabled && typeof video.requestPictureInPicture === 'function') {
            const istek = video.requestPictureInPicture();
            if (istek && istek.catch) istek.catch(function () {});
            return;
        }
        if (typeof video.webkitSetPresentationMode === 'function') {
            const mod = video.webkitPresentationMode === 'picture-in-picture' ? 'inline' : 'picture-in-picture';
            video.webkitSetPresentationMode(mod);
        }
    }

    function yuzerCanliSureMetni(data) {
        if (!data || data.asama === 'bekliyor' || !data.aktif_urun) return '--';
        const ham = Math.max(0, parseInt(data.kalan_sure != null ? data.kalan_sure : data.kalan, 10) || 0);
        if (data.asama === 'pazarlik') {
            if (digerCanliPey) {
                return Math.floor(ham / 60) + ':' + String(ham % 60).padStart(2, '0');
            }
            const sn = Math.max(0, ham - 60);
            return Math.floor(sn / 60) + ':' + String(sn % 60).padStart(2, '0');
        }
        if (data.asama === 'karar') return String(ham).padStart(2, '0');
        if (data.sayac_gorunsun === false) return '--';
        return String(ham).padStart(2, '0');
    }

    function yuzerCanliSeridiYaz(data) {
        const urun = data && data.aktif_urun;
        const adEl = document.getElementById('yuzerCanliAd');
        const peyEl = document.getElementById('yuzerCanliPey');
        const sureEl = document.getElementById('yuzerCanliSure');
        if (adEl) adEl.textContent = urun ? String(urun.ad || 'Canlı ürün') : 'Sahne bekleniyor';
        const pey = data && data.pey != null ? data.pey : (urun ? urun.guncel_fiyat : null);
        if (peyEl) peyEl.textContent = pey == null ? '—' : formatFiyat(pey);
        if (sureEl) sureEl.textContent = yuzerCanliSureMetni(data || {});
    }

    function yuzerCanliAnlikYaz() {
        const ad = document.getElementById('aktif_baslik');
        const pey = document.getElementById('currentBid');
        const sure = document.getElementById('timerDigits');
        const adEl = document.getElementById('yuzerCanliAd');
        const peyEl = document.getElementById('yuzerCanliPey');
        const sureEl = document.getElementById('yuzerCanliSure');
        const adYazi = ad ? String(ad.textContent || '').replace(/^LOT\s*#\S+\s*-\s*/i, '').trim() : '';
        if (adEl) adEl.textContent = adYazi || 'Canlı ürün';
        if (peyEl) peyEl.textContent = pey && String(pey.textContent || '').trim() ? (String(pey.textContent).trim() + ' TL') : '—';
        if (sureEl) sureEl.textContent = sure && String(sure.textContent || '').trim() ? String(sure.textContent).trim() : '--';
    }

    function yuzerCanliSor() {
        if (!yuzerCanliAcik) return;
        if (!yuzerCanliYayinVarMi()) {
            if (yuzerCanliBaglaniyor) return;
            canliKameraKapat();
            return;
        }
        fetch('/canli-durum?dukkan=diger&t=' + Date.now(), { cache: 'no-store' })
            .then(function (r) { return r.json(); })
            .then(function (data) {
                if (!yuzerCanliAcik || !data || data.dukkan && data.dukkan !== 'diger') return;
                yuzerCanliSeridiYaz(data);
            })
            .catch(function () {});
    }

    function yuzerCanliEtkilesim() {
        if (yuzerCanliHazir) return;
        const kutu = document.getElementById('yuzerCanli');
        const tutamac = document.getElementById('yuzerCanliTutamac');
        if (!kutu || !tutamac) return;
        yuzerCanliHazir = true;
        let suruk = null;
        tutamac.addEventListener('pointerdown', function (e) {
            if (e.target.closest && e.target.closest('button')) return;
            const rect = kutu.getBoundingClientRect();
            suruk = { x: e.clientX - rect.left, y: e.clientY - rect.top };
            try { tutamac.setPointerCapture(e.pointerId); } catch (err) {}
        });
        tutamac.addEventListener('pointermove', function (e) {
            if (!suruk) return;
            const gen = kutu.offsetWidth || 160;
            const yuk = kutu.offsetHeight || 220;
            let sol = e.clientX - suruk.x;
            let ust = e.clientY - suruk.y;
            sol = Math.max(4, Math.min(sol, window.innerWidth - gen - 4));
            ust = Math.max(4, Math.min(ust, window.innerHeight - yuk - 4));
            kutu.style.left = sol + 'px';
            kutu.style.top = ust + 'px';
            kutu.style.right = 'auto';
            kutu.style.bottom = 'auto';
        });
        function birak() { suruk = null; }
        tutamac.addEventListener('pointerup', birak);
        tutamac.addEventListener('pointercancel', birak);
    }

    function yuzerCanliGizle() {
        yuzerCanliAcik = false;
        if (yuzerCanliZamanlayici) {
            clearInterval(yuzerCanliZamanlayici);
            yuzerCanliZamanlayici = null;
        }
        const bildirim = document.getElementById('yuzerCanliBildirim');
        if (bildirim) bildirim.hidden = true;
        const pencere = document.getElementById('yuzerCanli');
        if (pencere) pencere.hidden = true;
        const video = document.getElementById('canliKameraVideo');
        if (video && document.pictureInPictureElement === video && document.exitPictureInPicture) {
            document.exitPictureInPicture().catch(function () {});
        }
    }

    function yuzerCanliAc() {
        if (!yuzerCanliYayinVarMi()) {
            yuzerCanliGizle();
            return;
        }
        const ilk = !yuzerCanliAcik;
        yuzerCanliAcik = true;
        canliKameraVideosunuYerlestir(document.getElementById('canliKameraVideo'));
        const kutu = document.getElementById('yuzerCanli');
        if (kutu) kutu.hidden = false;
        const pip = document.getElementById('yuzerCanliPip');
        if (pip) pip.hidden = !yuzerPipDestekli();
        if (ilk) yuzerCanliAnlikYaz();
        canliKameraSesiniAc();
        yuzerCanliEtkilesim();
        yuzerCanliSor();
        if (!yuzerCanliZamanlayici) yuzerCanliZamanlayici = setInterval(yuzerCanliSor, 10000);
    }

    function yuzerCanliSahneyeBirak() {
        yuzerCanliGizle();
        canliKameraVideosunuYerlestir(document.getElementById('canliKameraVideo'));
    }

    function yuzerCanliSahneyeDon() {
        const bildirim = document.getElementById('yuzerCanliBildirim');
        if (bildirim) bildirim.hidden = true;
        if (aktifDukkan !== 'diger') dukkanDegistir('diger');
        else yuzerCanliSahneyeBirak();
    }

    function yuzerCanliKapat() {
        canliKameraKapat();
    }

    function yuzerCanliTeklifBildir() {
        if (!yuzerCanliAcik) return;
        const bildirim = document.getElementById('yuzerCanliBildirim');
        if (bildirim) bildirim.hidden = false;
    }

    function digerKameraSahneyiBirak() {
        const kutu = document.getElementById('medyaKapsayici');
        if (kutu) {
            kutu.classList.remove('canli-kamera-acik');
            kutu.classList.remove('kamera-bekliyor');
            const yazi = kutu.querySelector('[data-kamera-bekleme]');
            if (yazi) yazi.remove();
        }
        const video = document.getElementById('canliKameraVideo');
        const slot = document.getElementById('yuzerCanliVideo');
        if (video && slot && video.parentNode !== slot) slot.appendChild(video);
    }

    function canliKameraIzle() {
        if (aktifDukkan !== 'diger') {
            digerKameraSahneyiBirak();
            if (yuzerCanliYayinVarMi()) yuzerCanliAc();
            else if (!yuzerCanliAcik) canliKameraKapat();
            return;
        }
        if (yuzerCanliAcik) yuzerCanliSahneyeBirak();
        if (socket && socket.connected) socket.emit('kamera_izle', { dukkan: 'diger' });
    }

    function buzSunuculari() {
        if (window.halicBuzSunuculari && window.halicBuzSunuculari.length) return window.halicBuzSunuculari;
        return [
            { urls: 'stun:stun.l.google.com:19302' },
            { urls: 'stun:stun1.l.google.com:19302' },
            { urls: 'turn:openrelay.metered.ca:80', username: 'openrelayproject', credential: 'openrelayproject' },
            { urls: 'turn:openrelay.metered.ca:443', username: 'openrelayproject', credential: 'openrelayproject' },
            { urls: 'turn:openrelay.metered.ca:443?transport=tcp', username: 'openrelayproject', credential: 'openrelayproject' }
        ];
    }

    function canliKameraTeklif(veri) {
        const pencerede = yuzerCanliAcik;
        if ((aktifDukkan !== 'diger' && !pencerede) || !veri || !veri.sdp || !window.RTCPeerConnection) return;
        yuzerCanliBaglaniyor = pencerede;
        canliKameraKapat(pencerede);
        canliKameraYayinci = String(veri.yayinci || '');
        const pc = new RTCPeerConnection({ iceServers: buzSunuculari() });
        canliKameraPc = pc;
        pc.ontrack = function (olay) {
            const video = document.getElementById('canliKameraVideo');
            const akis = (olay.streams && olay.streams[0]) || new MediaStream([olay.track]);
            if (!video) return;
            yuzerCanliBaglaniyor = false;
            canliKameraYayinda = true;
            canliKameraBeklemeDurdur();
            if (olay.track) olay.track.onended = function () { canliKameraBeklet(); };
            video.srcObject = akis;
            video.muted = !(patronSesIstendi || izleyiciSesKapisiAcik);
            if (video.muted) video.setAttribute("muted", "");
            else video.removeAttribute("muted");
            if (digerCanliMicKapali && !patronSesIstendi && akis.getAudioTracks) {
                akis.getAudioTracks().forEach(function (iz) {
                    try { iz.enabled = false; } catch (err) {}
                });
            }
            canliKameraVideosunuYerlestir(video);
            if (yuzerCanliAcik || patronSesIstendi || izleyiciSesKapisiAcik) canliKameraSesiniAc(patronSesIstendi || izleyiciSesKapisiAcik);
            else {
                const deneme = video.play();
                if (deneme && deneme.catch) deneme.catch(function () {});
            }
        };
        pc.onicecandidate = function (olay) {
            if (!olay.candidate || !canliKameraYayinci) return;
            socket.emit('kamera_buz', {
                hedef: canliKameraYayinci,
                candidate: olay.candidate.toJSON ? olay.candidate.toJSON() : olay.candidate
            });
        };
        pc.setRemoteDescription(veri.sdp).then(function () {
            const bekleyen = canliKameraBuzKuyrugu.splice(0);
            bekleyen.forEach(function (aday) { pc.addIceCandidate(aday).catch(function () {}); });
            return pc.createAnswer();
        }).then(function (yanit) {
            return pc.setLocalDescription(yanit);
        }).then(function () {
            if (!canliKameraYayinci || !pc.localDescription) return;
            socket.emit('kamera_yanit', {
                hedef: canliKameraYayinci,
                sdp: { type: pc.localDescription.type, sdp: pc.localDescription.sdp }
            });
        }).catch(function () {
            yuzerCanliBaglaniyor = false;
            if (canliKameraYayinda) canliKameraBeklet();
            else canliKameraKapat();
        });
    }

    let _ilkSoketBaglandi = false;
    function baglantiyiTazele() {
        odayaKatil();
        if (_ilkSoketBaglandi) {
            canliDurumuGetirHafif(true);
            if (typeof canliYayinDurumunuAl === 'function') canliYayinDurumunuAl(true);
            return;
        }
        _ilkSoketBaglandi = true;
        canliDurumuGetirHafif(false);
        if (typeof canliYayinDurumunuAl === 'function') canliYayinDurumunuAl(false);
    }
    socket.on('connect', baglantiyiTazele);
    socket.on('kamera_yayin_var', function (veri) {
        if (!veri || String(veri.dukkan || '') !== 'diger') return;
        if (aktifDukkan !== 'diger') return;
        canliKameraIzle();
    });
    socket.on('kamera_yayin_bitti', function (veri) {
        if (veri && veri.dukkan && veri.dukkan !== 'diger') return;
        if (aktifDukkan === 'diger' && canliKameraYayinda) canliKameraBeklet();
        else canliKameraKapat();
    });
    socket.on('kamera_teklif', canliKameraTeklif);
    socket.on('kamera_buz', function (veri) {
        if (!veri || !canliKameraPc) return;
        if (veri.sid && canliKameraYayinci && veri.sid !== canliKameraYayinci) return;
        canliKameraBuzEkle(canliKameraPc, veri.candidate);
    });
    if (socket.io) {
        socket.io.on('reconnect', baglantiyiTazele);
    }

    window.addEventListener('beforeunload', () => {
        socket.emit('leave_dukkan', { dukkan: aktifDukkan });
    });

    let tanitimSlaytZamanlayici = null;
    let tanitimBaslatZamanlayici = null;
    let tanitimSlaytAdim = 0;
    const kenBurnsKoseler = ['kb-orta', 'kb-sag-ust', 'kb-sol-alt', 'kb-sag-alt'];

    function tanitimKaresiniGoster() {
        if (!tanitimModuAktif) return;
        const kutu = document.getElementById('medyaKapsayici');
        if (!kutu) return;
        kutu.classList.add('tanitim-zoom');
        const gorsel = kutu.querySelector('img');
        if (!gorsel) return;
        gorsel.className = kenBurnsKoseler[tanitimSlaytAdim % kenBurnsKoseler.length];
        gorsel.style.animation = 'none';
        void gorsel.offsetWidth;
        gorsel.style.animation = '';
    }

    function kenBurnsBaslat() {
        zoomEfektiDurdur();
        if (tanitimSlaytZamanlayici) {
            clearInterval(tanitimSlaytZamanlayici);
            tanitimSlaytZamanlayici = null;
        }
        tanitimSlaytAdim = 0;
        tanitimKaresiniGoster();
    }

    function kenBurnsDurdur() {
        if (tanitimBaslatZamanlayici) {
            clearTimeout(tanitimBaslatZamanlayici);
            tanitimBaslatZamanlayici = null;
        }
        if (tanitimSlaytZamanlayici) {
            clearInterval(tanitimSlaytZamanlayici);
            tanitimSlaytZamanlayici = null;
        }
        const kutu = document.getElementById('medyaKapsayici');
        if (kutu) kutu.classList.remove('tanitim-zoom');
    }

    function zoomEfektiBaslat() {
        zoomEfektiDurdur();
        const img = document.querySelector('#medyaKapsayici img');
        if (!img) return;

        let adim = 0;
        img.className = 'zoom-genel-plan';

        zoomDonguZamanlayici = setInterval(() => {
            const aktifImg = document.querySelector('#medyaKapsayici img');
            if (!aktifImg) return;

            adim = (adim + 1) % 4;
            if (adim === 1) aktifImg.className = 'zoom-ust-detay';
            else if (adim === 2) aktifImg.className = 'zoom-govde-isilik';
            else if (adim === 3) aktifImg.className = 'zoom-damga-kaide';
            else aktifImg.className = 'zoom-genel-plan';
        }, 8000);
    }

    function zoomEfektiDurdur() {
        if (zoomDonguZamanlayici) {
            clearInterval(zoomDonguZamanlayici);
            zoomDonguZamanlayici = null;
        }
        const img = document.querySelector('#medyaKapsayici img');
        if (img) img.className = 'zoom-genel-plan';
    }

    socket.on('tanitim_basladi', function(data) {
        if (data && data.dukkan === aktifDukkan) {
            tanitimModuAktif = true;
            sahnedekiUrunSatildiMi = false;
            if (tanitimBaslatZamanlayici) {
                clearTimeout(tanitimBaslatZamanlayici);
                tanitimBaslatZamanlayici = null;
            }
            tanitimBaslatZamanlayici = setTimeout(kenBurnsBaslat, 400);
            if (data.pazarlik) {
                serbestArtis = true;
                return;
            }

            const digits = document.getElementById('timerDigits');
            const statusTitle = document.getElementById('timerStatusTitle');
            const cockpit = document.getElementById('mezatSayaci');
            const dial = document.getElementById('futuristicDial');

            if (cockpit) cockpit.classList.remove('urgent');
            if (digits) {
                digits.classList.remove('satildi-yazi', 'pazarlik-sayac');
                digits.innerText = "🔍";
            }
            if (statusTitle) statusTitle.innerText = "ESER İNCELENİYOR";
            if (dial) dial.style.strokeDashoffset = 0;
        }
    });

    socket.on('sayac_baslat', function(data) {
        if (data && data.dukkan === aktifDukkan) {
            tanitimModuAktif = false;
            kenBurnsDurdur();
            zoomEfektiDurdur();
            serbestArtis = false;

            const digits = document.getElementById('timerDigits');
            const statusTitle = document.getElementById('timerStatusTitle');
            const cockpit = document.getElementById('mezatSayaci');

            if (digits) digits.innerText = "60";
            if (statusTitle) statusTitle.innerText = "KARAR ANI: 60 SN";
            if (cockpit) cockpit.classList.remove('urgent');
            sureUzatildiSesiCal();
        }
    });

    function cekmeceSekmeAc(sekme) {
        const kutu = document.getElementById('altCekmece');
        const sohbet = document.getElementById('chatDrawer');
        const elestiri = document.getElementById('elestiriPaneli');
        const katalog = document.getElementById('catalogDrawer');
        if (kutu) kutu.classList.add('acik');
        if (sohbet) sohbet.style.display = sekme === 'sohbet' ? 'block' : 'none';
        if (elestiri) elestiri.style.display = sekme === 'elestiri' ? 'block' : 'none';
        if (katalog) katalog.style.display = sekme === 'katalog' ? 'block' : 'none';
        if (sekme === 'katalog') {
            kategorileriDoldurIzleyici();
            katalogSunucudanAra();
        }
    }

    function toggleAltCekmece() {
        playUserClickSound();
        const kutu = document.getElementById('altCekmece');
        if (!kutu) return;
        if (kutu.classList.contains('acik')) {
            const katalog = document.getElementById('catalogDrawer');
            if (katalog && katalog.style.display === 'block') return;
            kutu.classList.remove('acik');
            return;
        }
        cekmeceSekmeAc('elestiri');
    }

    function altCekmeceKapat() {
        playUserClickSound();
        katalogdan_incelemeye_gecildi = false;
        katalogKaydirmaKonumu = 0;
        katalogCekmeceKaydirma = 0;
        const kutu = document.getElementById('altCekmece');
        if (kutu) kutu.classList.remove('acik');
        const katalog = document.getElementById('catalogDrawer');
        if (katalog) katalog.style.display = 'none';
        menuGeriGetir();
    }

    function toggleChatDrawer() {
        toggleAltCekmece();
    }

    var mesajGonderGizleZaman = null;

    function mesajGonderGorunumu(goster) {
        var mikrofon = document.getElementById('btnIzleyiciSes');
        var gonder = document.getElementById('btnMesajGonder');
        if (gonder) gonder.style.display = goster ? 'inline-flex' : 'none';
        if (mikrofon) mikrofon.style.display = goster ? 'none' : '';
    }

    function mesajKutusunuTopla() {
        if (mesajGonderGizleZaman) {
            clearTimeout(mesajGonderGizleZaman);
            mesajGonderGizleZaman = null;
        }
        var kutu = document.getElementById('hibritKapsul');
        var input = document.getElementById('chatMesajGirdi');
        if (input) input.value = '';
        if (kutu) kutu.classList.remove('yazi-modu');
        mesajGonderGorunumu(false);
        if (input && document.activeElement === input) input.blur();
    }

    var mesajGonderKilit = false;
    function mesajGonderTikla(e) {
        if (e) e.preventDefault();
        if (mesajGonderKilit) return;
        mesajGonderKilit = true;
        setTimeout(function () { mesajGonderKilit = false; }, 400);
        izleyiciMesajGonder();
    }

    function hibritYaziAc() {
        if (mesajGonderGizleZaman) {
            clearTimeout(mesajGonderGizleZaman);
            mesajGonderGizleZaman = null;
        }
        var kutu = document.getElementById('hibritKapsul');
        if (kutu) kutu.classList.add('yazi-modu');
        mesajGonderGorunumu(true);
    }

    function hibritYaziKapat() {
        if (mesajGonderGizleZaman) clearTimeout(mesajGonderGizleZaman);
        mesajGonderGizleZaman = setTimeout(function () {
            mesajGonderGizleZaman = null;
            var input = document.getElementById('chatMesajGirdi');
            if (input && document.activeElement === input) return;
            mesajKutusunuTopla();
        }, 320);
    }

    function kayitUyarisiAc() {
        alert("Teklif verebilmek için lütfen önce kayıt olun ve giriş yapın");
        const kayit = document.getElementById('authRegisterModal');
        if (!kullaniciId && kayit) kayit.style.display = 'flex';
        else if (!kullaniciDogrulandi) dogrulamaPenceresiniAc();
    }

    function banEkrani(mesaj) {
        alert(mesaj || "Hesabınız yönetici tarafından askıya alınmıştır. Detaylar için mezat yönetimi ile iletişime geçin");
        localStorage.removeItem('halic_antik_ad');
        localStorage.removeItem('halic_antik_id');
        localStorage.removeItem('halic_antik_tel');
        localStorage.removeItem('halic_antik_mail');
        localStorage.removeItem('halic_antik_dogrulandi');
        kullaniciId = null;
        kullaniciAdi = "";
        kullaniciDogrulandi = false;
    }
    function izleyiciMesajGonder() {
        playUserClickSound();

        const input = document.getElementById('chatMesajGirdi');
        const mesaj = (input ? input.value : '').trim();
        if (!mesaj) return;
        if (sozdenTutar(mesaj) > 0 && (!kullaniciId || !kullaniciDogrulandi)) {
            kayitUyarisiAc();
            return;
        }
        showToast(sozdenTutar(mesaj) > 0
            ? "✓ Peyiniz alındı, mezat sunucusu anons ediyor..."
            : "✓ Mesajınız sahneye düştü");

        let gonderen = kullaniciAdi || "Ziyaretçi";

        fetch('/api/chat/mesaj-gonder', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                dukkan: aktifDukkan,
                kullanici_id: kullaniciId,
                kullanici: gonderen,
                mesaj: mesaj,
                platform: 'Web'
            })
        })
        .then(r => r.json())
        .then(res => {
            if (!res.success) {
                if (res.ban) banEkrani(res.mesaj);
                else if (res.kayit_gerekli) kayitUyarisiAc();
                else alert("Uyarı: " + (res.mesaj || "Mesaj iletilemedi"));
            }
        })
        .catch(err => {
            alert("Bağlantı hatası: Sunucuya ulaşılamadı!");
        });

        if (input) input.value = "";
    }

    const btnIzleyiciSes = document.getElementById('btnIzleyiciSes');

    function mikrofonHatasi(err) {
        const ad = (err && (err.name || err.error)) || '';
        if (ad === 'NotAllowedError' || ad === 'PermissionDeniedError' || ad === 'not-allowed') {
            return "Mikrofon izni kapalı. Adres çubuğundaki kilit simgesinden mikrofona izin verin. Sayfa http://127.0.0.1:5000 üzerinden açık olmalı.";
        }
        if (ad === 'NotFoundError' || ad === 'audio-capture') {
            return "Mikrofon bulunamadı. Aygıtın bağlı ve başka bir program tarafından kilitli olmadığını kontrol edin.";
        }
        if (ad === 'SecurityError' || ad === 'service-not-allowed') {
            return "Tarayıcı mikrofonu bu adreste açmadı. Canlı sahneyi http://127.0.0.1:5000 olarak açın.";
        }
        return "Mikrofon açılamadı: " + (err && err.message ? err.message : err);
    }

    function sozdenTutar(metin) {
        const t = String(metin || '').toLocaleLowerCase('tr-TR');
        const rakamlar = [];
        const re = /(\d{1,3}(?:\.\d{3})+|\d+)/g;
        let eslesen;
        while ((eslesen = re.exec(t))) {
            const n = parseInt(eslesen[1].replace(/\./g, ''), 10);
            if (n > 0) rakamlar.push(n);
        }
        if (rakamlar.length) return Math.max.apply(null, rakamlar);
        const bir = { bir: 1, iki: 2, üç: 3, uc: 3, dört: 4, dort: 4, beş: 5, bes: 5, altı: 6, alti: 6, yedi: 7, sekiz: 8, dokuz: 9 };
        const on = { on: 10, yirmi: 20, otuz: 30, kırk: 40, kirk: 40, elli: 50, altmış: 60, altmis: 60, yetmiş: 70, yetmis: 70, seksen: 80, doksan: 90 };
        const kelimeler = t.split(/[^a-zçğıöşü0-9]+/).filter(Boolean);
        let toplam = 0, ara = 0, gordu = false;
        kelimeler.forEach(function (k) {
            if (!gordu && bir[k] == null && on[k] == null && k !== 'yüz' && k !== 'yuz' && k !== 'bin') return;
            if (bir[k] != null) { ara += bir[k]; gordu = true; }
            else if (on[k] != null) { ara += on[k]; gordu = true; }
            else if (k === 'yüz' || k === 'yuz') { ara = (ara || 1) * 100; gordu = true; }
            else if (k === 'bin') { toplam += (ara || 1) * 1000; ara = 0; gordu = true; }
        });
        return gordu ? (toplam + ara) : 0;
    }

    function sozlesmeyiIsle(metin) {
        const temiz = (metin || '').trim();
        if (!temiz) return;
        const tutar = sozdenTutar(temiz);
        if (tutar > 0) {
            if (!kullaniciId || !kullaniciAdi || kullaniciAdi === "Misafir" || !kullaniciDogrulandi) {
                const giris = document.getElementById('chatMesajGirdi');
                if (giris) giris.value = temiz;
                kayitUyarisiAc();
                return;
            }
            const taban = sonGorulenPey || 0;
            if (serbestArtis) {
                if (aktifAcilisFiyati > 0 && tutar < aktifAcilisFiyati) {
                    alert("Teklif açılış fiyatının (" + Math.round(aktifAcilisFiyati).toLocaleString('tr-TR') + " TL) altına inemez.");
                    return;
                }
                if (taban > 0 && tutar <= taban) {
                    alert("Teklif en az " + Math.round(taban + 1).toLocaleString('tr-TR') + " TL olmalıdır.");
                    return;
                }
            } else {
                const minKabul = minimumPeyTabani(taban);
                if (taban > 0 && tutar < minKabul) {
                    alert(gecersizPeyUyarisi(minKabul));
                    return;
                }
            }
            fahisPeyKontrol(tutar, function () { peyGonder(tutar); });
            return;
        }
        const input = document.getElementById('chatMesajGirdi');
        if (input) input.value = temiz;
        izleyiciMesajGonder();
    }

    function sesKaydiYedekBaslat() {
        if (!izleyiciStream) return;
        try {
            izleyiciRecorder = new MediaRecorder(izleyiciStream);
        } catch (err) {
            return;
        }
        izleyiciChunks = [];
        izleyiciRecorder.ondataavailable = function (e) {
            if (e.data && e.data.size > 0) izleyiciChunks.push(e.data);
        };
        izleyiciRecorder.onstop = function () {
            if (!izleyiciChunks.length || !kullaniciId) {
                if (izleyiciStream) {
                    izleyiciStream.getTracks().forEach(function (track) { track.stop(); });
                    izleyiciStream = null;
                }
                return;
            }
            const audioBlob = new Blob(izleyiciChunks, { type: 'audio/webm' });
            const formData = new FormData();
            formData.append('ses', audioBlob, 'izleyici_ses.webm');
            formData.append('dukkan', aktifDukkan);
            formData.append('kullanici_id', kullaniciId);
            fetch('/api/izleyici/bas-konus-ses', { method: 'POST', body: formData })
                .catch(function (err) { console.error("Ses aktarım hatası:", err); });
            if (izleyiciStream) {
                izleyiciStream.getTracks().forEach(function (track) { track.stop(); });
                izleyiciStream = null;
            }
        };
        izleyiciRecorder.start();
    }

    async function izleyiciSesBaslat(e) {
        if (e && e.preventDefault) e.preventDefault();
        if (sesDinleniyor) return;
        sesDinleniyor = true;
        sesBitirIstendi = false;
        sesMetin = '';
        if (btnIzleyiciSes) {
            btnIzleyiciSes.classList.add('kayit-aktif');
            btnIzleyiciSes.innerText = "🔴";
        }
        try {
            if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
                throw new Error("Bu tarayıcı mikrofonu açamıyor. Chrome ile http://127.0.0.1:5000 kullanın.");
            }
            izleyiciStream = await navigator.mediaDevices.getUserMedia({ audio: true });
            if (sesBitirIstendi) {
                izleyiciStream.getTracks().forEach(function (track) { track.stop(); });
                izleyiciStream = null;
                sesDinleniyor = false;
                if (btnIzleyiciSes) {
                    btnIzleyiciSes.classList.remove('kayit-aktif');
                    btnIzleyiciSes.innerText = "🎤";
                }
                return;
            }
        } catch (err) {
            sesDinleniyor = false;
            if (btnIzleyiciSes) {
                btnIzleyiciSes.classList.remove('kayit-aktif');
                btnIzleyiciSes.innerText = "🎤";
            }
            alert(mikrofonHatasi(err));
            return;
        }

        const Tanima = window.SpeechRecognition || window.webkitSpeechRecognition;
        if (!Tanima) {
            sesKaydiYedekBaslat();
            return;
        }
        if (izleyiciStream) {
            izleyiciStream.getTracks().forEach(function (track) { track.stop(); });
            izleyiciStream = null;
        }
        sesTanima = new Tanima();
        sesTanima.lang = 'tr-TR';
        sesTanima.continuous = true;
        sesTanima.interimResults = false;
        sesTanima.onresult = function (ev) {
            for (let i = ev.resultIndex; i < ev.results.length; i++) {
                if (ev.results[i].isFinal) sesMetin += ' ' + ev.results[i][0].transcript;
            }
        };
        sesTanima.onerror = function (ev) {
            if (ev.error === 'no-speech' || ev.error === 'aborted') return;
            console.error("Mikrofon tanıma hatası:", ev.error);
            if (ev.error === 'not-allowed' || ev.error === 'service-not-allowed') {
                alert(mikrofonHatasi(ev));
            }
        };
        sesTanima.onend = function () {
            if (sesDinleniyor && !sesBitirIstendi) {
                try { sesTanima.start(); } catch (err) {}
                return;
            }
            const metin = sesMetin.trim();
            sesMetin = '';
            sesDinleniyor = false;
            sozlesmeyiIsle(metin);
        };
        try {
            sesTanima.start();
        } catch (err) {
            sesDinleniyor = false;
            if (btnIzleyiciSes) {
                btnIzleyiciSes.classList.remove('kayit-aktif');
                btnIzleyiciSes.innerText = "🎤";
            }
            alert(mikrofonHatasi(err));
        }
    }

    function izleyiciSesBitir() {
        sesBitirIstendi = true;
        sesDinleniyor = false;
        if (sesTanima) {
            try { sesTanima.stop(); } catch (err) {}
        }
        if (izleyiciRecorder && izleyiciRecorder.state !== 'inactive') {
            izleyiciRecorder.stop();
        }
        if (btnIzleyiciSes) {
            btnIzleyiciSes.classList.remove('kayit-aktif');
            btnIzleyiciSes.innerText = "🎤";
        }
    }

    if (btnIzleyiciSes) {
        btnIzleyiciSes.addEventListener('contextmenu', function (e) {
            e.preventDefault();
            return false;
        });
        btnIzleyiciSes.addEventListener('pointerdown', function (e) {
            e.preventDefault();
            try { btnIzleyiciSes.setPointerCapture(e.pointerId); } catch (err) {}
            izleyiciSesBaslat(e);
        });
        btnIzleyiciSes.addEventListener('pointerup', izleyiciSesBitir);
        btnIzleyiciSes.addEventListener('pointercancel', izleyiciSesBitir);
    }

    socket.on("kullanici_engellendi", function(data) {
        if (!data || String(data.kullanici_id) !== String(kullaniciId)) return;
        banEkrani(data.mesaj);
    });

    function odaEsit(gelen) {
        const a = String(gelen || '').trim().toLowerCase();
        const b = String(aktifDukkan || '').trim().toLowerCase();
        if (a === b) return true;
        const ozel = { 'diger': 1, 'dukkan-diger': 1, 'diger-her-sey': 1, 'her-sey': 1 };
        return !!(ozel[a] && ozel[b]);
    }

    function yorumSeridineEkle(ad, metin) {
        const bant = document.getElementById("yorumSeridiMetin");
        const serit = document.getElementById("izleyiciKayanMetin");
        if (!bant || !serit) return;
        const temiz = String(metin || "").replace(/\s+/g, " ").trim();
        if (!temiz) return;
        const satir = String(ad || "İzleyici").trim() + ": " + temiz;
        const son = bant.lastElementChild;
        if (son && son.textContent === satir) return;
        const oge = document.createElement("span");
        oge.className = "bant-oge";
        oge.textContent = satir;
        bant.appendChild(oge);
        while (bant.children.length > 6) bant.removeChild(bant.firstChild);
        serit.classList.remove("bos");
        const kutu = document.getElementById("hibritKapsul");
        const giris = document.getElementById("chatMesajGirdi");
        const yaziyor = (kutu && kutu.classList.contains("yazi-modu")) || (giris && (document.activeElement === giris || String(giris.value || "").trim()));
        if (yaziyor) serit.setAttribute("aria-hidden", "true");
        else serit.setAttribute("aria-hidden", "false");
    }

    function gercekIzleyiciYorumuMu(data) {
        if (!data || data.bant === false) return false;
        const ad = String(data.kullanici || "").trim();
        const plat = String(data.platform || "").trim();
        if (!ad) return false;
        if (data.tip === "ahmet_anons" || data.tip === "sunucu_anons") return false;
        const tur = String(data.tur || "");
        if (tur === "tanitim" || tur === "pey" || tur === "sayac" || tur === "anons" || tur === "secere" || tur === "satis" || tur === "zafer") return false;
        if (/canl[ıi]\s*sunucu|canl[ıi]\s*tan[ıi]t|^ahmet usta$/i.test(ad)) return false;
        if (ad === "Patron" || ad === "Yönetici" || plat === "Patron" || plat === "Mezat Sunucusu") return false;
        return true;
    }

    function sahneYorumunuGoster() {
        return;
    }

    socket.on("yeni_canli_yorum", function(data) {
        if (!data || !odaEsit(data.dukkan)) return;
        if (data.tur === "baglanti") {
            const kutuOnay = document.getElementById("izleyiciChatKutusu");
            const onayMetni = data.mesaj || data.yorum || "";
            if (kutuOnay && onayMetni) {
                const onay = document.createElement("div");
                onay.className = "chat-item baglanti-onay";
                onay.style.cssText = "background:#052e1a;border:1px solid #16a34a;color:#bbf7d0;border-radius:8px;padding:6px 8px;margin:4px 0;font-size:13px;font-weight:700;";
                onay.textContent = onayMetni;
                kutuOnay.appendChild(onay);
                kutuOnay.scrollTop = kutuOnay.scrollHeight;
            }
            return;
        }
        if (data.tur === "elestiri" || data.platform === "Eleştiri") return;
        const metin = data.mesaj || data.yorum || "";
        if (!metin) return;
        const ahmetMi = /ahmet/i.test(data.kullanici || "") || data.tip === "ahmet_anons" || data.tur === "tanitim" || data.tur === "pey" || data.tur === "sayac" || data.tur === "anons";
        if (ahmetMi) {
            const temizMetin = baslikTekrariTemizle(metin);
            const tanitim = document.getElementById("tanitimMetni");
            const anons = document.getElementById("lotAnonsMetni");
            if (data.tur === "tanitim") {
                if (tanitim) tanitim.textContent = temizMetin;
                if (anons) anons.textContent = "";
                return;
            }
            if (anons && (!tanitim || tanitim.textContent.trim() !== temizMetin)) {
                anons.textContent = temizMetin;
            }
            const spikerMetni = data.tip === "ahmet_anons" || data.tip === "sunucu_anons" || data.tur === "tanitim" || data.tur === "pey" || data.tur === "sayac" || data.tur === "anons" || data.platform === "Mezat Sunucusu" || /canl[ıi]\s*sunucu/i.test(data.kullanici || "");
            if (spikerMetni) return;
        }
        if (!gercekIzleyiciYorumuMu(data)) return;
        yorumSeridineEkle(data.kullanici || "İzleyici", metin);
        const kutu = document.getElementById('izleyiciChatKutusu');
        if (kutu) {
            const satir = document.createElement('div');
            satir.className = 'chat-item';
            const etiket = data.rozet || (data.platform ? ('[' + data.platform + ']') : '');
        const rozet = (data.havuz && etiket)
                ? `<span class="platform-rozet">${escapeHtml(etiket)}</span> `
                : '';
            satir.innerHTML = `<span class="mesaj-govde">${rozet}<b>${escapeHtml(data.kullanici || 'İzleyici')}:</b> ${escapeHtml(metin)}</span><button type="button" class="mesaj-kalp" aria-label="Beğen">❤️ <span>0</span></button>`;
            kutu.appendChild(satir);
            kutu.scrollTop = kutu.scrollHeight;
        }
    });

    let sonCanliYayin = window.__ILK_CANLI_YAYIN__ || null;
    const CANLI_KAPSUL_METIN = 'Canlı Yayın — Katıl';
    const kanalSirasi = [
        ['youtube', 'YT', 'YouTube'],
        ['instagram', 'IG', 'Instagram'],
        ['facebook', 'FB', 'Facebook'],
        ['tiktok', 'TT', 'TikTok'],
        ['kick', 'K', 'Kick'],
        ['twitch', 'TW', 'Twitch'],
        ['x', 'X', 'X'],
        ['telegram', 'TG', 'Telegram']
    ];

    function sahneKanallariniCiz(kayit, burada) {
        const kutu = document.getElementById('sahneKanallar');
        if (!kutu) return;
        kutu.innerHTML = '';
        if (!burada) {
            kutu.hidden = true;
            return;
        }
        const platformlar = (kayit && kayit.platformlar) || {};
        let sayi = 0;
        kanalSirasi.forEach(function (cift) {
            const adres = platformlar[cift[0]];
            if (!adres) return;
            sayi += 1;
            const link = document.createElement('a');
            link.href = adres;
            link.target = '_blank';
            link.rel = 'noopener noreferrer';
            link.textContent = cift[1];
            link.title = cift[2];
            link.setAttribute('aria-label', cift[2]);
            kutu.appendChild(link);
        });
        kutu.hidden = sayi === 0;
    }

    function canliYayinArayuzunuCiz(veri) {
        if (veri) sonCanliYayin = veri;
        const kayit = sonCanliYayin;
        const serit = document.getElementById('canliYonlendirmeSeridi');
        const aktif = !!(kayit && kayit.aktif && kayit.aktif_dukkan === 'diger');
        const burada = aktif && aktifDukkan === 'diger';
        window.canliYayinBuDukkan = burada;
        if (serit) {
            const metin = document.getElementById('canliYonlendirmeMetin');
            serit.classList.toggle('kanal-kapsul', burada);
            if (aktif && !burada) {
                serit.hidden = false;
                serit.classList.add('gorunur');
                if (metin) metin.textContent = CANLI_KAPSUL_METIN;
                serit.dataset.hedef = 'diger';
            } else if (burada) {
                serit.hidden = false;
                serit.classList.add('gorunur');
                if (metin) metin.textContent = 'Tüm Kanallarımız';
                serit.dataset.hedef = '';
            } else {
                serit.hidden = true;
                serit.classList.remove('gorunur');
                if (metin) metin.textContent = '';
            }
            canliSeritOlcusunuEsitle();
        }
        if (!burada && typeof tumKanallariAcKapa === 'function') tumKanallariAcKapa(false);
        canliYayinSekmeNoktasi();
        sahneKanallariniCiz(kayit, burada);
        window.ozelDigerCanliOdasi = burada;
        if (typeof window.bildirimZiliniUygula === 'function') window.bildirimZiliniUygula();
        if (kayit && kayit.push_public_key) window.canliPushPublicKey = kayit.push_public_key;
        if (kayit && Array.isArray(kayit.ice_servers) && kayit.ice_servers.length) {
            window.halicBuzSunuculari = kayit.ice_servers;
        }
    }

    let sonCanliYayinAlAn = window.__ILK_CANLI_YAYIN__ ? Date.now() : 0;
    let canliYayinIstekAktif = false;

    function canliYayinDurumunuAl(zorla) {
        const simdi = Date.now();
        if (canliYayinIstekAktif) return;
        if (!zorla && sonCanliYayinAlAn && (simdi - sonCanliYayinAlAn) < 5000) return;
        canliYayinIstekAktif = true;
        sonCanliYayinAlAn = simdi;
        fetch('/api/canli-yayin/durum?t=' + simdi, {
            cache: 'no-store',
            headers: { 'Cache-Control': 'no-store', 'Pragma': 'no-cache' }
        })
            .then(function (yanit) { return yanit.json(); })
            .then(function (veri) { canliYayinArayuzunuCiz(veri || {}); })
            .catch(function () {})
            .finally(function () { canliYayinIstekAktif = false; });
    }

    function canliSeritOlcusunuEsitle() {
        const yigin = document.getElementById('pwaIndirYigin');
        const dugme = document.getElementById('pwaIndirPey');
        if (!yigin) return;
        let gizli = !dugme || dugme.hidden;
        if (dugme && !gizli) {
            const stil = window.getComputedStyle(dugme);
            gizli = stil.display === 'none' || stil.visibility === 'hidden';
        }
        yigin.classList.toggle('buton-gizli', !!gizli);
        yigin.style.display = 'flex';
        yigin.style.visibility = 'visible';
        yigin.style.height = '32px';
        yigin.style.minHeight = '32px';
        yigin.style.width = '';
        yigin.style.removeProperty('--pwa-es-genislik');
    }

    function canliYayinSekmeNoktasi() {
        const ozel = !!(sonCanliYayin && sonCanliYayin.aktif && sonCanliYayin.aktif_dukkan === 'diger');
        document.querySelectorAll('#shopNavBar .canli-yayin-nokta').forEach(function (el) { el.remove(); });
        document.querySelectorAll('#shopNavBar [data-dukkan="diger"]').forEach(function (el) {
            const noktalar = el.querySelectorAll('.canli-nokta');
            if (ozel) {
                if (!noktalar.length) el.insertAdjacentHTML('beforeend', ' <span class="canli-nokta"></span>');
                el.querySelectorAll('.canli-nokta').forEach(function (nokta, sira) {
                    if (sira > 0) nokta.remove();
                });
                return;
            }
            const kod = el.getAttribute('data-dukkan');
            const canli = !!(dukkanlar[kod] && dukkanlar[kod].canli);
            if (!canli) {
                noktalar.forEach(function (nokta) { nokta.remove(); });
            } else if (noktalar.length > 1) {
                noktalar.forEach(function (nokta, sira) { if (sira > 0) nokta.remove(); });
            }
        });
    }

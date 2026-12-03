    const TUM_KANALLAR = [
        ['youtube', 'YouTube'],
        ['tiktok', 'TikTok'],
        ['instagram', 'Instagram'],
        ['facebook', 'Facebook'],
        ['kick', 'Kick'],
        ['twitch', 'Twitch'],
        ['x', 'X'],
        ['telegram', 'Telegram']
    ];

    function tumKanallarMenusunuCiz() {
        const menu = document.getElementById('tumKanallarMenu');
        if (!menu) return;
        menu.innerHTML = '';
        const platformlar = (sonCanliYayin && sonCanliYayin.platformlar) || {};
        TUM_KANALLAR.forEach(function (cift) {
            const adres = kanalBaglantisi(cift[0], platformlar[cift[0]]);
            if (!adres) return;
            const oge = document.createElement('a');
            oge.href = adres;
            oge.target = '_blank';
            oge.rel = 'noopener noreferrer';
            oge.textContent = cift[1];
            menu.appendChild(oge);
        });
    }

    function kanalBaglantisi(kod, ham) {
        const adres = String(ham || '').trim();
        if (!adres) return '';
        if (/^https?:\/\//i.test(adres)) return adres;
        if (kod === 'youtube' && /^[A-Za-z0-9_-]{11}$/.test(adres)) {
            return 'https://www.youtube.com/watch?v=' + adres;
        }
        if (kod === 'tiktok' && /^@?[A-Za-z0-9._]{2,32}$/.test(adres)) {
            return 'https://www.tiktok.com/@' + adres.replace(/^@/, '');
        }
        if (kod === 'twitch' && /^@?[A-Za-z0-9_]{3,25}$/.test(adres)) {
            return 'https://www.twitch.tv/' + adres.replace(/^@/, '');
        }
        if (kod === 'kick' && /^@?[A-Za-z0-9_-]{2,25}$/.test(adres)) {
            return 'https://kick.com/' + adres.replace(/^@/, '');
        }
        return '';
    }

    function tumKanallariAcKapa(zorla) {
        const menu = document.getElementById('tumKanallarMenu');
        if (!menu) return;
        const ac = typeof zorla === 'boolean' ? zorla : menu.hidden;
        if (ac && window.canliYayinBuDukkan) {
            tumKanallarMenusunuCiz();
            menu.hidden = menu.childElementCount === 0;
        } else {
            menu.hidden = true;
        }
    }

    function ucusanKalp() {
        const sahne = document.getElementById('canliKalpSahne');
        if (!sahne) return;
        if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
        while (sahne.childElementCount > 10) sahne.removeChild(sahne.firstChild);
        const renkler = ['#fb7185', '#f43f5e', '#fda4af', '#f9a8d4', '#e11d48'];
        const kalp = document.createElement('span');
        kalp.className = 'ucusan-kalp';
        kalp.textContent = '❤';
        kalp.style.left = (4 + Math.random() * 36) + 'px';
        kalp.style.color = renkler[Math.floor(Math.random() * renkler.length)];
        sahne.appendChild(kalp);
        setTimeout(function () { if (kalp.parentNode) kalp.remove(); }, 1800);
    }

    const canliSerit = document.getElementById('canliYonlendirmeSeridi');
    if (canliSerit) {
        canliSerit.addEventListener('click', function (e) {
            if (window.canliYayinBuDukkan) {
                e.preventDefault();
                tumKanallariAcKapa();
                return;
            }
            window.location.href = '/?dukkan=diger';
        });
    }
    document.addEventListener('click', function (e) {
        const menu = document.getElementById('tumKanallarMenu');
        if (!menu || menu.hidden) return;
        if (canliSerit && canliSerit.contains(e.target)) return;
        if (menu.contains(e.target)) return;
        menu.hidden = true;
    });
    socket.on('aktif_canli_yayin', function (veri) {
        canliYayinArayuzunuCiz(veri || {});
        const paket = veri || {};
        if (!(paket.aktif && paket.aktif_dukkan === 'diger')) canliKameraKapat();
    });
    socket.on('canli_kalp', function (veri) {
        if (!veri || (veri.dukkan && veri.dukkan !== aktifDukkan)) return;
        ucusanKalp();
    });
    const sohbetKalpKutusu = document.getElementById('izleyiciChatKutusu');
    if (sohbetKalpKutusu) {
        sohbetKalpKutusu.addEventListener('click', function (e) {
            const dugme = e.target.closest ? e.target.closest('.mesaj-kalp') : null;
            if (!dugme || !sohbetKalpKutusu.contains(dugme)) return;
            e.preventDefault();
            const sayi = dugme.querySelector('span');
            const adet = (parseInt(sayi && sayi.textContent, 10) || 0) + 1;
            if (sayi) sayi.textContent = String(adet);
            ucusanKalp();
        });
    }
    if (sonCanliYayin) {
        canliYayinArayuzunuCiz(sonCanliYayin);
    } else if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', function () { canliYayinDurumunuAl(false); });
    } else {
        canliYayinDurumunuAl(false);
    }
    setInterval(function () {
        if (document.visibilityState === 'hidden') return;
        canliYayinDurumunuAl(false);
    }, 45000);
    document.addEventListener('visibilitychange', function () {
        if (document.visibilityState === 'visible') canliYayinDurumunuAl(false);
    });
    window.addEventListener('focus', function () { canliYayinDurumunuAl(false); });
    window.addEventListener('pageshow', function (ev) {
        if (ev && ev.persisted) canliYayinDurumunuAl(true);
    });
    window.addEventListener('resize', canliSeritOlcusunuEsitle);

    function cekicVur() {
        const ctx = sesBaglaminiAc();
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = 'triangle';
        osc.frequency.setValueAtTime(180, ctx.currentTime);
        osc.frequency.exponentialRampToValueAtTime(55, ctx.currentTime + 0.12);
        gain.gain.setValueAtTime(0.45, ctx.currentTime);
        gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.22);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start();
        osc.stop(ctx.currentTime + 0.24);
    }

    socket.on("ses_kes", function (data) {
        if (!data || data.dukkan !== aktifDukkan) return;
        const zorunlu = data.zorunlu || data.tur === "satis" || data.tur === "sahne" || data.tur === "yeni_urun";
        if (!zorunlu) return;
        if (tebrikSuruyorMu() && data.tur !== 'satis' && data.tur !== 'zafer') return;
        sesNesil = data.nesil;
        sesKuyrugunuTemizle();
        sesBaglaminiAc();
        if (data.tur === 'satis') cekicVur();
    });

    let currentAudio = null;
    let sonSesImza = "";
    let sonSesAni = 0;
    let anonsKuyrugu = [];
    let anonsMesgul = false;

    function tebrikSuruyorMu() {
        if (currentAudio && (currentAudio.dataset.tur === 'satis' || currentAudio.dataset.tur === 'zafer')) return true;
        return anonsKuyrugu.some(function (oge) {
            return oge && (oge.tur === 'satis' || oge.tur === 'zafer');
        });
    }

    function anonsBittiyseBildir(data) {
        const tur = String((data && data.tur) || '');
        if (tur !== 'satis' && tur !== 'zafer') return;
        if (data && data._anonsBittiGitti) return;
        if (data) data._anonsBittiGitti = true;
        socket.emit('anons_bitti', { dukkan: aktifDukkan, tur: tur, nesil: data && data.nesil });
    }

    function sesKuyrugunuTemizle() {
        anonsKuyrugu = [];
        anonsMesgul = false;
        calanSesiDurdur();
    }

    function anonsSiradaki() {
        const sonraki = anonsKuyrugu.shift();
        if (sonraki) {
            anonsBaslat(sonraki);
            return;
        }
        anonsMesgul = false;
        if (!window.moderatorKonusuyor) muzigiNormaleDondur();
    }

    function anonsBaslat(data) {
        if (data && data.tur === "tanitim" && tanitimIptal) {
            anonsMesgul = false;
            anonsSiradaki();
            return;
        }
        if (window.moderatorKonusuyor) {
            anonsKuyrugu.unshift(data);
            anonsMesgul = false;
            return;
        }
        const kaynak = sesKaynagi(data);
        if (!kaynak) {
            anonsBittiyseBildir(data);
            anonsSiradaki();
            return;
        }
        calanSesiDurdur();
        anonsMesgul = true;
        const audio = new Audio(kaynak);
        currentAudio = audio;
        window.aktifSes = audio;
        audio.dataset.tur = (data && data.tur) || "";
        muzigiKis();
        audio.onended = function () {
            const zaferdi = audio.dataset.tur === "zafer";
            anonsBittiyseBildir(data);
            if (currentAudio === audio) {
                currentAudio = null;
                if (window.aktifSes === audio) window.aktifSes = null;
            }
            if (zaferdi) window.zaferMuzikKilit = false;
            anonsSiradaki();
        };
        audio.onerror = audio.onended;
        const oynat = audio.play();
        if (oynat && typeof oynat.catch === "function") {
            oynat.catch(function (e) {
                console.log("Ses oynatma engeli:", e);
                if (typeof audio.onended === "function") audio.onended();
            });
        }
    }

    function bekleyenAnonslariSadelestir(data) {
        if (data && (data.tur === "satis" || data.tur === "zafer")) return;
        anonsKuyrugu = anonsKuyrugu.filter(function (oge) {
            return oge && (oge.tur === "satis" || oge.tur === "zafer");
        });
    }

    function anonsuCal(data) {
        if (!data) return;
        if (data.nesil && Number(data.nesil) < Number(sesNesil || 0)) return;
        const imza = String(data.nesil || data.audio_url || "");
        const simdi = Date.now();
        if (imza && imza === sonSesImza && simdi - sonSesAni < 2000) return;
        sonSesImza = imza;
        sonSesAni = simdi;
        sesBaglaminiAc();
        if ((data.tur === "anons" || data.tur === "pey") && !data.zorunlu) {
            anonsKuyrugu = anonsKuyrugu.filter(function (oge) {
                return !oge || (oge.tur !== "anons" && oge.tur !== "pey");
            });
            if (currentAudio && (currentAudio.dataset.tur === "anons" || currentAudio.dataset.tur === "pey")) {
                calanSesiDurdur();
                anonsMesgul = false;
            }
        }
        if (data.zorunlu) {
            anonsKuyrugu = [];
            calanSesiDurdur();
            anonsMesgul = false;
        } else if (window.moderatorKonusuyor) {
            bekleyenAnonslariSadelestir(data);
            anonsKuyrugu.push(data);
            return;
        }
        if (anonsMesgul && !data.zorunlu) {
            bekleyenAnonslariSadelestir(data);
            const tebrik = currentAudio && (currentAudio.dataset.tur === "satis" || currentAudio.dataset.tur === "zafer");
            if (!tebrik) {
                calanSesiDurdur();
                anonsMesgul = false;
            } else {
                anonsKuyrugu.push(data);
                return;
            }
        }
        anonsBaslat(data);
    }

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

    let muzikKisitli = false;
    const MUZIK_TAVAN = 50;
    const MUZIK_KISIK = 5;
    let muzikSimdi = MUZIK_TAVAN;
    let muzikHedef = MUZIK_TAVAN;
    let muzikFade = null;
    var izleyiciMuzikAcik = false;
    var izleyiciMuzikSes = 100;
    var izleyiciMuzikKategori = "nostalji";
    try {
        var kayitliMuzikTercihi = JSON.parse(localStorage.getItem("halicMuzikTercih") || "null");
        if (kayitliMuzikTercihi && typeof kayitliMuzikTercihi === "object") {
            if (kayitliMuzikTercihi.acik === true) izleyiciMuzikAcik = true;
            if (typeof kayitliMuzikTercihi.ses === "number") {
                izleyiciMuzikSes = Math.max(0, Math.min(100, kayitliMuzikTercihi.ses));
            }
            if (["nostalji", "tsm", "akustik", "fon"].indexOf(kayitliMuzikTercihi.kategori) >= 0) {
                izleyiciMuzikKategori = kayitliMuzikTercihi.kategori;
            }
        }
    } catch (e) {}
    window.izleyiciMuzikKapali = !izleyiciMuzikAcik;

    function izleyiciMuzikCarpani() {
        if (window.izleyiciMuzikKapali) return 0;
        return Math.max(0, Math.min(100, izleyiciMuzikSes)) / 100;
    }

    function muzikSeviyeYaz(seviye) {
        const deger = Math.max(0, Math.min(100, seviye));
        if (typeof ytAudioPlayer !== "undefined" && ytAudioPlayer && typeof ytAudioPlayer.setVolume === "function") {
            try {
                const carpan = izleyiciMuzikCarpani();
                ytAudioPlayer.setVolume(Math.round(deger * carpan));
            } catch (e) {}
        }
        document.querySelectorAll("audio").forEach(function (el) {
            if (el === currentAudio || el === moderatorAkisSesi) return;
            el.volume = deger / 100;
        });
    }

    function muzikYumusat(hedef) {
        muzikHedef = Math.max(0, Math.min(MUZIK_TAVAN, hedef));
        if (muzikFade) cancelAnimationFrame(muzikFade);
        const adim = function () {
            const fark = muzikHedef - muzikSimdi;
            if (Math.abs(fark) < 0.4) {
                muzikSimdi = muzikHedef;
                muzikSeviyeYaz(muzikSimdi);
                muzikFade = null;
                return;
            }
            muzikSimdi += fark * 0.045;
            muzikSeviyeYaz(muzikSimdi);
            muzikFade = requestAnimationFrame(adim);
        };
        muzikFade = requestAnimationFrame(adim);
    }

    function muzigiKis() {
        muzikKisitli = true;
        if (muzikFade) cancelAnimationFrame(muzikFade);
        muzikFade = null;
        muzikHedef = MUZIK_KISIK;
        muzikSimdi = MUZIK_KISIK;
        muzikSeviyeYaz(MUZIK_KISIK);
    }

    function muzigiNormaleDondur() {
        if (window.zaferMuzikKilit) return;
        muzikKisitli = false;
        muzikYumusat(MUZIK_TAVAN);
    }

    function anonsuDevamEt() {
        window.moderatorKonusuyor = false;
        if (currentAudio && currentAudio.paused && currentAudio.src) {
            const oynat = currentAudio.play();
            if (oynat && typeof oynat.catch === "function") oynat.catch(function () {});
            return;
        }
        if (anonsKuyrugu.length && !anonsMesgul) {
            anonsBaslat(anonsKuyrugu.shift());
            return;
        }
        if (!(currentAudio && !currentAudio.paused)) muzigiNormaleDondur();
    }

    let moderatorAkisSesi = null;
    let moderatorKaynak = null;
    let moderatorTampon = null;
    let moderatorParcaKuyrugu = [];
    let moderatorSonSeq = 0;
    let moderatorSusma = null;
    let moderatorPcmZaman = 0;
    let iosSesAcildi = false;

    function iosSesKapisiniAc() {
        const ctx = sesBaglaminiAc();
        if (!ctx) return;
        const devam = ctx.resume();
        if (devam && typeof devam.catch === "function") devam.catch(function () {});
        if (iosSesAcildi) return;
        iosSesAcildi = true;
        try {
            const buf = ctx.createBuffer(1, 1, 22050);
            const src = ctx.createBufferSource();
            src.buffer = buf;
            src.connect(ctx.destination);
            src.start(0);
        } catch (e) {}
        const sessiz = new Audio("data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQAAAAA=");
        sessiz.setAttribute("playsinline", "");
        sessiz.playsInline = true;
        sessiz.play().catch(function () {});
    }

    function b64Bayt(b64) {
        const ikili = atob(b64);
        const bayt = new Uint8Array(ikili.length);
        for (let i = 0; i < ikili.length; i++) bayt[i] = ikili.charCodeAt(i);
        return bayt;
    }

    function moderatorTamponBosalt() {
        if (!moderatorTampon || moderatorTampon.updating || !moderatorParcaKuyrugu.length) return;
        const parca = moderatorParcaKuyrugu.shift();
        try {
            moderatorTampon.appendBuffer(parca);
        } catch (e) {
            moderatorParcaKuyrugu.unshift(parca);
        }
    }

    function moderatorMimeUygun(mime) {
        if (!window.MediaSource || typeof MediaSource.isTypeSupported !== "function") return "";
        const adaylar = [mime || "", "audio/mp4;codecs=mp4a.40.2", "audio/mp4", "audio/aac", "audio/webm;codecs=opus", "audio/webm"];
        for (let i = 0; i < adaylar.length; i++) {
            if (!adaylar[i]) continue;
            try {
                if (MediaSource.isTypeSupported(adaylar[i])) return adaylar[i];
            } catch (e) {}
        }
        return "";
    }

    function moderatorPcmCal(bayt, rate) {
        const ctx = sesBaglaminiAc();
        if (!ctx || !bayt || bayt.length < 2) return;
        const ornek = Math.floor(bayt.length / 2);
        const buf = ctx.createBuffer(1, ornek, rate || 16000);
        const kanal = buf.getChannelData(0);
        const gor = new DataView(bayt.buffer, bayt.byteOffset, ornek * 2);
        for (let i = 0; i < ornek; i++) kanal[i] = gor.getInt16(i * 2, true) / 32768;
        const src = ctx.createBufferSource();
        src.buffer = buf;
        src.connect(ctx.destination);
        const simdi = ctx.currentTime + 0.03;
        if (moderatorPcmZaman < simdi) moderatorPcmZaman = simdi;
        src.start(moderatorPcmZaman);
        moderatorPcmZaman += buf.duration;
    }

    function moderatorAkisiKur(mime) {
        const uygun = moderatorMimeUygun(mime);
        if (!uygun) return false;
        if (moderatorAkisSesi) {
            try { moderatorAkisSesi.pause(); } catch (e) {}
            if (moderatorAkisSesi.src) URL.revokeObjectURL(moderatorAkisSesi.src);
        }
        moderatorParcaKuyrugu = [];
        moderatorTampon = null;
        moderatorKaynak = new MediaSource();
        moderatorAkisSesi = new Audio();
        moderatorAkisSesi.setAttribute("playsinline", "");
        moderatorAkisSesi.playsInline = true;
        moderatorAkisSesi.src = URL.createObjectURL(moderatorKaynak);
        moderatorAkisSesi.play().catch(function (e) { console.log("Ses oynatma engeli:", e); });
        moderatorKaynak.addEventListener("sourceopen", function () {
            try {
                moderatorTampon = moderatorKaynak.addSourceBuffer(uygun);
            } catch (e) {
                moderatorTampon = null;
            }
            if (!moderatorTampon) return;
            moderatorTampon.mode = "sequence";
            moderatorTampon.addEventListener("updateend", moderatorTamponBosalt);
            moderatorTamponBosalt();
        });
        return true;
    }

    function digerCanliMikrofonuSustur() {
        const video = document.getElementById('canliKameraVideo');
        if (video) {
            video.muted = true;
            try { video.volume = 0; } catch (e) {}
            if (video.srcObject && video.srcObject.getAudioTracks) {
                video.srcObject.getAudioTracks().forEach(function (iz) {
                    try { iz.enabled = false; } catch (err) {}
                });
            }
        }
        if (aktifDukkan !== 'diger') return;
        moderatorParcaKuyrugu = [];
        if (typeof adminSesKuyruk !== 'undefined') adminSesKuyruk = [];
        [moderatorAkisSesi, (typeof yoneticiSes !== 'undefined' ? yoneticiSes : null)].forEach(function (ses) {
            if (!ses) return;
            try { ses.pause(); } catch (e) {}
            try { ses.currentTime = 0; } catch (e) {}
        });
    }

    function digerCanliMikrofonDurumu(data) {
        if (!data || data.dukkan !== 'diger') return;
        const kes = !!(data.sus || data.mic_kapali);
        digerCanliMicKapali = kes;
        if (kes) patronSesIstendi = false;
        if (kes) {
            digerCanliMikrofonuSustur();
            return;
        }
        if (aktifDukkan === 'diger' || yuzerCanliAcik) canliKameraSesiniAc();
    }

    socket.on("diger_mikrofon_durum", digerCanliMikrofonDurumu);

    socket.on("izleyici_moderator_sesi", function (data) {
        if (!data || !data.parca) return;
        if (data.dukkan && data.dukkan !== aktifDukkan) return;
        if (data.dukkan === 'diger' && digerCanliMicKapali && !patronSesIstendi) return;
        const seq = Number(data.seq || data.sira || 0);
        if (seq && seq === moderatorSonSeq) return;
        if (seq) moderatorSonSeq = seq;
        window.moderatorKonusuyor = true;
        muzigiKis();
        iosSesKapisiniAc();
        if (currentAudio && !currentAudio.paused) {
            try { currentAudio.pause(); } catch (e) {}
        }
        const mime = String(data.mime || "");
        const pcm = mime.indexOf("pcm") >= 0 || mime.indexOf("l16") >= 0;
        if (pcm) {
            if (seq === 1) moderatorPcmZaman = 0;
            moderatorPcmCal(b64Bayt(data.parca), Number(data.rate) || 16000);
        } else if (seq === 1 || !moderatorKaynak) {
            if (moderatorAkisiKur(mime)) {
                moderatorParcaKuyrugu.push(b64Bayt(data.parca));
                moderatorTamponBosalt();
            } else {
                moderatorPcmCal(b64Bayt(data.parca), Number(data.rate) || 16000);
            }
        } else {
            moderatorParcaKuyrugu.push(b64Bayt(data.parca));
            moderatorTamponBosalt();
        }
        clearTimeout(moderatorSusma);
        moderatorSusma = setTimeout(function () {
            anonsuDevamEt();
        }, 1200);
    });

    let adminSesKuyruk = [];
    let adminSesTampon = null;
    let adminSesKaynak = null;

    function adminSesBosalt() {
        if (!adminSesTampon || adminSesTampon.updating || !adminSesKuyruk.length) return;
        const parca = adminSesKuyruk.shift();
        try {
            adminSesTampon.appendBuffer(parca);
        } catch (e) {
            adminSesKuyruk.unshift(parca);
        }
    }

    function adminSesKur(mime) {
        const uygun = moderatorMimeUygun(mime);
        if (!uygun) return false;
        if (moderatorAkisSesi) {
            try { moderatorAkisSesi.pause(); } catch (e) {}
            if (moderatorAkisSesi.src) URL.revokeObjectURL(moderatorAkisSesi.src);
        }
        adminSesKuyruk = [];
        adminSesTampon = null;
        adminSesKaynak = new MediaSource();
        moderatorAkisSesi = new Audio();
        moderatorAkisSesi.setAttribute("playsinline", "");
        moderatorAkisSesi.playsInline = true;
        moderatorAkisSesi.volume = 1;
        moderatorAkisSesi.src = URL.createObjectURL(adminSesKaynak);
        adminSesKaynak.addEventListener("sourceopen", function () {
            try {
                adminSesTampon = adminSesKaynak.addSourceBuffer(uygun);
            } catch (e) {
                adminSesTampon = null;
                return;
            }
            adminSesTampon.mode = "sequence";
            adminSesTampon.addEventListener("updateend", adminSesBosalt);
            adminSesBosalt();
            moderatorAkisSesi.play().catch(function (e) { console.log("Ses oynatma engeli:", e); });
        });
        return true;
    }

    function adminSesCoz(bayt, mime) {
        const ctx = sesBaglaminiAc();
        if (!ctx || !bayt) return;
        const kopya = bayt.buffer.slice(bayt.byteOffset, bayt.byteOffset + bayt.byteLength);
        ctx.decodeAudioData(kopya).then(function (buf) {
            const src = ctx.createBufferSource();
            src.buffer = buf;
            src.connect(ctx.destination);
            src.start();
        }).catch(function () {
            try {
                const url = URL.createObjectURL(new Blob([bayt], { type: mime || "audio/webm" }));
                const ses = new Audio(url);
                ses.setAttribute("playsinline", "");
                ses.playsInline = true;
                ses.volume = 1;
                moderatorAkisSesi = ses;
                ses.play().catch(function (e) { console.log("Ses oynatma engeli:", e); });
            } catch (e) {}
        });
    }

    let yoneticiSes = null;
    socket.on("play_admin_audio_blob", function (data) {
        if (data && data.dukkan && data.dukkan !== aktifDukkan) return;
        if (data && data.dukkan === 'diger' && digerCanliMicKapali && !patronSesIstendi) return;
        console.log("[IZLEYICI MIC] Yönetici ses paketi alındı!");
        if (!data || !data.audio) return;
        iosSesKapisiniAc();
        if (yoneticiSes) {
            try {
                yoneticiSes.onended = null;
                yoneticiSes.pause();
            } catch (e) {}
        }
        const snd = new Audio("data:audio/webm;base64," + data.audio);
        yoneticiSes = snd;
        moderatorAkisSesi = snd;
        snd.volume = 1;
        snd.setAttribute("playsinline", "");
        snd.playsInline = true;
        window.moderatorKonusuyor = true;
        muzigiKis();
        if (currentAudio && !currentAudio.paused) {
            try { currentAudio.pause(); } catch (e) {}
        }
        snd.onended = function () {
            anonsuDevamEt();
        };
        snd.play().catch(function (e) {
            console.log("Ses oynatma engeli:", e);
            anonsuDevamEt();
        });
    });

    socket.on("play_admin_voice", function (data) {
        if (!data) return;
        if (data.dukkan && data.dukkan !== aktifDukkan) return;
        if (data.dukkan === 'diger' && digerCanliMicKapali && !patronSesIstendi) return;
        if (data.bitti) {
            clearTimeout(moderatorSusma);
            anonsuDevamEt();
            return;
        }
        if (!data.parca) return;
        console.log("[MIC] Ses çalınıyor");
        iosSesKapisiniAc();
        window.moderatorKonusuyor = true;
        muzigiKis();
        if (currentAudio && !currentAudio.paused) {
            try { currentAudio.pause(); } catch (e) {}
        }
        const seq = Number(data.seq || 0);
        const mime = String(data.mime || "audio/webm;codecs=opus");
        const bayt = b64Bayt(data.parca);
        if (seq <= 1 || !adminSesKaynak) {
            if (adminSesKur(mime)) {
                adminSesKuyruk.push(bayt);
                adminSesBosalt();
            } else {
                adminSesKaynak = null;
                adminSesTampon = null;
                adminSesCoz(bayt, mime);
            }
        } else {
            adminSesKuyruk.push(bayt);
            adminSesBosalt();
        }
        clearTimeout(moderatorSusma);
        moderatorSusma = setTimeout(function () {
            anonsuDevamEt();
        }, 1200);
    });

    function digerSpikerKorunanTur(tur) {
        return tur === "satis" || tur === "zafer" || tur === "sahne" || tur === "yeni_urun";
    }

    function digerSpikerSesiniKes() {
        if (aktifDukkan !== "diger") return;
        if (digerSecereSesi) {
            try {
                digerSecereSesi.pause();
                digerSecereSesi.src = "";
            } catch (e) {}
            digerSecereSesi = null;
        }
        anonsKuyrugu = anonsKuyrugu.filter(function (oge) {
            return oge && (digerSpikerKorunanTur(oge.tur) || oge.susturma_as);
        });
        const tur = currentAudio && currentAudio.dataset ? currentAudio.dataset.tur : "";
        if (currentAudio && !digerSpikerKorunanTur(tur)) {
            calanSesiDurdur();
            anonsMesgul = false;
            if (anonsKuyrugu.length) anonsSiradaki();
        }
    }

    socket.on("diger_spiker_durum", function (data) {
        if (!data || data.dukkan !== "diger") return;
        digerSpikerSessiz = !!data.sessiz;
        if (digerSpikerSessiz) spikerSesIstendi = false;
        if (digerSpikerSessiz) digerSpikerSesiniKes();
    });

    socket.on("ses_oynat", function (data) {
        const dukkan = data && (data.dukkan || data.dukkan_kodu);
        if (dukkan && dukkan !== aktifDukkan) return;
        if (dukkan === "diger" && digerSpikerSessiz && !spikerSesIstendi && !(data && data.susturma_as) && !digerSpikerKorunanTur(String((data && data.tur) || "anons"))) return;
        anonsuCal(data);
    });

    document.addEventListener("pointerdown", function () {
        ekranKilidiniAcikTut();
        iosSesKapisiniAc();
    });
    document.addEventListener("touchstart", function () {
        iosSesKapisiniAc();
    }, { passive: true });

    let wakeLock = null;
    function sessizTuvalYedegi() {
        if (window.__sessizTuval) return;
        window.__sessizTuval = true;
        const tuval = document.createElement("canvas");
        tuval.width = 1;
        tuval.height = 1;
        tuval.style.cssText = "position:fixed;left:0;top:0;width:1px;height:1px;opacity:0;pointer-events:none;";
        document.body.appendChild(tuval);
        const ctx = tuval.getContext("2d");
        let video = null;
        try {
            const akis = tuval.captureStream(1);
            video = document.createElement("video");
            video.muted = true;
            video.setAttribute("playsinline", "");
            video.playsInline = true;
            video.loop = true;
            video.srcObject = akis;
            video.style.cssText = tuval.style.cssText;
            document.body.appendChild(video);
        } catch (e) {}
        function ciz() {
            if (ctx) {
                ctx.fillStyle = "#000";
                ctx.fillRect(0, 0, 1, 1);
            }
            requestAnimationFrame(ciz);
        }
        ciz();
        if (video) video.play().catch(function () {});
    }
    async function ekranKilidiniAcikTut() {
        try {
            if ('wakeLock' in navigator) {
                wakeLock = await navigator.wakeLock.request('screen');
                console.log("Ekran uyanık kalma kilidi aktif.");
                return;
            }
        } catch (err) {
            console.log("Wake Lock hatası:", err);
        }
        sessizTuvalYedegi();
    }
    document.addEventListener('visibilitychange', async () => {
        if (wakeLock !== null && document.visibilityState === 'visible') {
            await ekranKilidiniAcikTut();
        }
    });
    ekranKilidiniAcikTut();

    socket.on("tanitim_sayac", function(data) {
        if (!data || data.dukkan !== aktifDukkan) return;
        tanitimModuAktif = true;
        const digits = document.getElementById('timerDigits');
        const statusTitle = document.getElementById('timerStatusTitle');
        const dial = document.getElementById('futuristicDial');
        if (digits) digits.innerText = String(data.kalan);
        if (statusTitle) statusTitle.innerText = "TANITIM " + data.kalan + " SN";
        if (dial) dial.style.strokeDashoffset = 125.6 - (125.6 * Math.max(0, data.kalan) / 120);
    });

    socket.on("pey_gecildi_uyarisi", function(data) {
        if (data && data.dukkan && data.dukkan !== aktifDukkan) return;
        showToast(`⚠️ ${data.mesaj}`);
        playTone(300, 0.4, 'sawtooth', 0.5);
    });

    socket.on("itiraz_duzeltildi", function(data) {
        if (!data) return;
        if (data.musteri_id && kullaniciId && Number(data.musteri_id) !== Number(kullaniciId)) return;
        if (!data.musteri_id && data.musteri_adi && kullaniciAdi && String(data.musteri_adi).toLowerCase() !== String(kullaniciAdi).toLowerCase()) return;
        showToast(`✅ ${data.mesaj || "İtirazınız incelendi ve düzeltildi."}`);
        playTone(720, 0.3, 'sine', 0.35);
    });

    socket.on("musteri_bildirimi", function(data) {
        if (!data) return;
        if (data.musteri_id && kullaniciId && Number(data.musteri_id) !== Number(kullaniciId)) return;
        showToast(`🔔 ${data.mesaj || "Ödeme / sipariş hatırlatması"}`);
        playTone(660, 0.25, 'sine', 0.3);
    });

    socket.on("yeni_urun_bildirimi", function(data) {
        if (data.dukkan === aktifDukkan) {
            showToast(`🔔 ${data.mesaj}`);
            playTone(880, 0.3, 'sine', 0.3);
        }
    });

    function aktifUrunKarekodAc() {
        playUserClickSound();
        const aktifUrl = `${window.location.origin}/?dukkan=${encodeURIComponent(aktifDukkan)}`;
        document.getElementById('qrUrunGorsel').src = `https://api.qrserver.com/v1/create-qr-code/?size=180x180&data=${encodeURIComponent(aktifUrl)}`;
        document.getElementById('modalUrunQr').style.display = 'flex';
    }

    function qrLinkiKopyala() {
        playUserClickSound();
        const aktifUrl = `${window.location.origin}/?dukkan=${encodeURIComponent(aktifDukkan)}`;
        navigator.clipboard.writeText(aktifUrl).then(() => {
            alert("📋 Mezat bağlantısı panoya kopyalandı!");
        });
    }

    function dinamikHemenAlFiyatiHesapla(mevcutPey, statikHemenAl) {
        let p = parseFloat(mevcutPey) || 0;
        let s = parseFloat(statikHemenAl) || 0;
        if (s > 0 && p < s) return s;
        let artis = Math.max(50, Math.round(p * 0.10));
        return Math.round(p + artis);
    }

    function kurallariAc() { playUserClickSound(); document.getElementById('modalKurallar').style.display = 'flex'; }
    function sartnameyiKayitUstundeAc(olay) {
        if (olay) olay.preventDefault();
        const kutu = document.getElementById('modalKurallar');
        if (!kutu) return;
        kutu.style.zIndex = '4000';
        kutu.style.display = 'flex';
    }
    function kurallariKapat() {
        playUserClickSound();
        document.getElementById('modalKurallar').style.display = 'none';
        menuGeriGetir();
    }

    function formatFiyat(tlTutari) {
        let t = parseFloat(tlTutari) || 0;
        if (aktifParaBirimi === "USD") return `$${(t / kurlar.USD).toFixed(2)}`;
        if (aktifParaBirimi === "EUR") return `€${(t / kurlar.EUR).toFixed(2)}`;
        return `${Math.round(t).toLocaleString('tr-TR')} TL`;
    }

    function paraBirimiDegistir() {
        aktifParaBirimi = document.getElementById('currencySelector').value;
        const curLabel = document.getElementById('currentBidCurrency');
        if (curLabel) curLabel.innerText = aktifParaBirimi;
        
        let cFiyat = sonGorulenPey || 0;
        document.getElementById('currentBid').innerText = Math.round(cFiyat / kurlar[aktifParaBirimi]).toLocaleString('tr-TR');
        if (document.getElementById('sepetModal').style.display === 'flex') sepetVerileriniGetir();
    }

    function acikSesleriSurdur() {
        [currentAudio, moderatorAkisSesi, yoneticiSes, digerSecereSesi].forEach(function (ses) {
            if (!ses) return;
            try {
                ses.muted = false;
                ses.volume = 1;
            } catch (e) {}
            const oynat = ses.play();
            if (oynat && oynat.catch) oynat.catch(function () {});
        });
    }

    function canliSesleriAc() {
        patronSesIstendi = true;
        spikerSesIstendi = true;
        izleyiciSesKapisiAcik = true;
        iosSesKapisiniAc();
        sesKilidiAc();
        canliKameraSesiniAc(true);
        acikSesleriSurdur();
        const prompt = document.getElementById('audioUnlockPrompt');
        if (prompt) prompt.style.display = 'none';
        const btn = document.getElementById('btnDinleKisa');
        if (btn) {
            btn.textContent = '🔊';
            btn.title = 'Patron ve spiker sesi açık';
            btn.setAttribute('aria-label', 'Patron ve spiker sesi açık');
        }
    }

    function sesKilidiManuelAc() {
        canliSesleriAc();
        playUserClickSound();
    }

    function sesKilidiAc() {
        if (!audioCtx) audioCtx = new (window.AudioContext || window.webkitAudioContext)();
        if (audioCtx.state === 'suspended' || audioCtx.state === 'interrupted') {
            audioCtx.resume().catch(e => console.warn("AudioContext resume engeli:", e));
        }
        const v = document.getElementById('stageVideo');
        if (v && v.paused) v.play().catch(e => {});
        canliKameraSesiniAc(patronSesIstendi || izleyiciSesKapisiAcik);
        if (izleyiciSesKapisiAcik) acikSesleriSurdur();
        const prompt = document.getElementById('audioUnlockPrompt');
        if (prompt) prompt.style.display = 'none';
        if (typeof izleyiciMuzikKilittenSonra === "function") izleyiciMuzikKilittenSonra();
    }

    function playTone(freq, duration, type = 'sine', gainVal = 0.2) {
        try {
            sesKilidiAc();
            if (!audioCtx) return;
            const osc = audioCtx.createOscillator();
            const gain = audioCtx.createGain();
            osc.type = type;
            osc.frequency.setValueAtTime(freq, audioCtx.currentTime);
            gain.gain.setValueAtTime(gainVal, audioCtx.currentTime);
            gain.gain.exponentialRampToValueAtTime(0.0001, audioCtx.currentTime + duration);
            osc.connect(gain);
            gain.connect(audioCtx.destination);
            osc.start();
            osc.stop(audioCtx.currentTime + duration);
        } catch(e) {}
    }

    function playUserClickSound() { playTone(700, 0.05, 'sine', 0.12); }
    function gongSesiCal() { playTone(440, 1.2, 'triangle', 0.45); setTimeout(() => playTone(880, 0.8, 'sine', 0.25), 60); }
    function sureUzatildiSesiCal() { playTone(587.33, 0.15, 'sine', 0.35); setTimeout(() => playTone(880.00, 0.35, 'triangle', 0.45), 100); }
    function tokmakSesiCal() { playTone(180, 0.4, 'sawtooth', 0.5); setTimeout(() => playTone(110, 0.6, 'sine', 0.6), 140); }

    function mekanikTikTakSesiCal(acilMi = false) {
        try {
            sesKilidiAc();
            if (!audioCtx) return;
            const now = audioCtx.currentTime;
            const osc = audioCtx.createOscillator();
            const gain = audioCtx.createGain();
            osc.type = 'triangle';
            osc.frequency.setValueAtTime(acilMi ? 1300 : 900, now);
            osc.frequency.exponentialRampToValueAtTime(120, now + 0.035);
            gain.gain.setValueAtTime(acilMi ? 0.35 : 0.18, now);
            gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.035);
            osc.connect(gain);
            gain.connect(audioCtx.destination);
            osc.start(now);
            osc.stop(now + 0.035);
        } catch(e) {}
    }

    function showToast(mesaj) {
        const toast = document.getElementById('liveToast');
        toast.innerText = mesaj;
        toast.style.display = 'block';
        setTimeout(() => { toast.style.display = 'none'; }, 4500);
    }

    function toggleFullscreen() { playUserClickSound(); document.getElementById('stageWrapper').classList.toggle('fullscreen'); }

    function toggleCatalogDrawer() {
        playUserClickSound();
        cekmeceSekmeAc('katalog');
    }

    function debounceKatalogArama() {
        clearTimeout(aramaZamanlayici);
        aramaZamanlayici = setTimeout(katalogSunucudanAra, 300);
    }

    function katalogUrununuUyarla(u) {
        const fotolar = Array.isArray(u.fotograflar) ? u.fotograflar : [];
        const hemen = Number(u.hemen_al != null ? u.hemen_al : (u.hemen_al_fiyat != null ? u.hemen_al_fiyat : (u.hemen_al_fiyati || 0))) || 0;
        const fiyat = Number(u.fiyat || 0) || 0;
        return {
            id: u.id,
            lot: u.lot,
            ad: u.ad || "",
            fiyat: fiyat,
            hemen_al: hemen,
            hemen_al_fiyat: hemen,
            hemen_al_fiyati: hemen,
            resim: u.resim || fotolar[0] || u.video || "",
            kategori: u.kategori || "Genel",
            durum: u.durum || "",
            guncel_fiyat: u.guncel_fiyat != null ? u.guncel_fiyat : fiyat,
            tanitim_yazisi: u.tanitim_yazisi || "",
            fotograflar: fotolar,
            video: u.video || "",
            ses: u.ses || ""
        };
    }

    function katalogPaneliAcikMi() {
        const kutu = document.getElementById('altCekmece');
        const katalog = document.getElementById('catalogDrawer');
        return !!(kutu && kutu.classList.contains('acik') && katalog && katalog.style.display === 'block');
    }

    function katalogAcikkenDukkanYenile() {
        clearTimeout(aramaZamanlayici);
        aramaZamanlayici = null;
        katalogdan_incelemeye_gecildi = false;
        katalogKaydirmaKonumu = 0;
        katalogCekmeceKaydirma = 0;
        if (incelemeAcik) {
            incelemeAcik = false;
            sonYuklenenSahneMedyaUrl = null;
            sahneMedyaImza = "";
            canliSahneAnlik = null;
            const serit = document.getElementById('incelemeSeridi');
            if (serit) serit.hidden = true;
        }
        const arama = document.getElementById('katalogAramaInput');
        if (arama) arama.value = '';
        const kat = document.getElementById('kategoriFiltre');
        if (kat) kat.value = '';
        secilenArsivUrunId = null;
        const onizleme = document.getElementById('secilenUrunOnizleme');
        if (onizleme) onizleme.style.display = 'none';
        const kutu = document.getElementById('altCekmece');
        const katalog = document.getElementById('catalogDrawer');
        if (kutu) kutu.classList.add('acik');
        if (katalog) katalog.style.display = 'block';
        const liste = document.getElementById('katalogSonucListesi');
        if (liste) liste.scrollTop = 0;
        if (kutu) kutu.scrollTop = 0;
        kategorileriDoldurIzleyici();
        katalogSunucudanAra();
    }

    async function katalogSunucudanAra() {
        const nesil = ++katalogAramaNesli;
        const dukkan = aktifDukkan;
        const arama = (document.getElementById('katalogAramaInput').value || '').trim();
        const kat = (document.getElementById('kategoriFiltre').value || '').trim();
        const listeDiv = document.getElementById('katalogSonucListesi');
        if (!listeDiv) return;
        listeDiv.innerHTML = '<div style="color: var(--text-muted); font-size: 10px; text-align: center; padding: 4px;">Aranıyor...</div>';

        try {
            const res = await fetch(`/vitrin-urunler?dukkan=${encodeURIComponent(dukkan)}&arama=${encodeURIComponent(arama)}&kategori=${encodeURIComponent(kat)}`);
            if (nesil !== katalogAramaNesli) return;
            const data = await res.json();
            if (nesil !== katalogAramaNesli) return;
            const urunler = (data.urunler || []).map(katalogUrununuUyarla);
            if (!urunler.length) {
                listeDiv.innerHTML = '<div style="color: var(--text-muted); font-size: 10px; text-align: center; padding: 4px;">Bu dükkanda ürün bulunamadı.</div>';
                sonBulunanUrunler = [];
                return;
            }
            sonBulunanUrunler = urunler;
            listeDiv.innerHTML = "";
            urunler.forEach(u => {
                let div = document.createElement('div');
                div.style.cssText = "display:flex; justify-content:space-between; align-items:center; background:#080c13; padding:4px 5px; border-radius:4px; border:1px solid #1c2541;";
                div.innerHTML = `
                    <div style="font-size:16px; color:#ffffff; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; margin-right:4px;">
                        <b style="color:var(--accent-gold);">LOT #${escapeHtml(u.lot)}</b> - ${escapeHtml(u.ad)} 
                        <span style="color:#34d399; font-weight:bold;">(${formatFiyat(u.fiyat)})</span>
                    </div>
                    <button class="btn-bid btn-action-blue" style="padding:2px 5px; font-size:8px; white-space:nowrap; width:auto;" onclick="urunIncele(${Number(u.id)})">Ürün İncele</button>
                    <button class="btn-bid btn-action-green" style="padding:2px 5px; font-size:8px; white-space:nowrap; width:auto;" onclick="urunSecManuel(${encodeURIComponent(u.id)})">Teklif</button>
                `;
                listeDiv.appendChild(div);
            });
        } catch (e) {
            if (nesil !== katalogAramaNesli) return;
            listeDiv.innerHTML = '<div style="color: #ef4444; font-size: 10px; text-align: center; padding: 4px;">Hata oluştu.</div>';
        }
    }

    function urunSecManuel(urunId) {
        playUserClickSound();
        secilenArsivUrunId = urunId;
        const onizlemeKutusu = document.getElementById('secilenUrunOnizleme');
        const secilenUrun = sonBulunanUrunler.find(u => String(u.id) === String(secilenArsivUrunId));
        if (secilenUrun) {
            onizlemeKutusu.style.display = 'block';
            document.getElementById('secilenUrunBaslik').innerText = `LOT #${secilenUrun.lot} - ${secilenUrun.ad}`;
            document.getElementById('secilenUrunKategori').innerText = secilenUrun.kategori || "Genel";
            document.getElementById('secilenUrunAcilis').innerText = formatFiyat(secilenUrun.fiyat || 0);
            let canliGuncelFiyat = secilenUrun.guncel_fiyat || secilenUrun.fiyat || 0;
            document.getElementById('secilenUrunGuncelPey').innerText = formatFiyat(canliGuncelFiyat);
            const hemenAlBedeli = (secilenUrun.hemen_al_fiyat !== undefined && secilenUrun.hemen_al_fiyat > 0) ? secilenUrun.hemen_al_fiyat : (secilenUrun.hemen_al_fiyati || 0);
            document.getElementById('secilenUrunHemenAl').innerText = formatFiyat(hemenAlBedeli);
            document.getElementById('secilenUrunSecere').innerText = secilenUrun.tanitim_yazisi || "Açıklama girilmemiş.";
        }
    }

    function incelemeOnTeklifiniYaz(urun) {
        const on = urun && urun.on_teklif;
        const tutar = on ? Number(on.tutar || on.teklif || 0) : Number((urun && (urun.guncel_fiyat || urun.fiyat)) || 0);
        const bid = document.getElementById('currentBid');
        if (bid) bid.innerText = Math.round(tutar || 0).toLocaleString('tr-TR');
        const acilis = document.getElementById('cornerAcilisFiyat');
        if (acilis) acilis.innerText = formatFiyat((urun && urun.fiyat) || 0);
        const hemen = document.getElementById('cornerHemenAlFiyat');
        if (hemen) hemen.innerText = formatFiyat((urun && (urun.hemen_al_fiyat || urun.hemen_al_fiyati)) || 0);
        const anons = document.getElementById('lotAnonsMetni');
        if (anons) {
            anons.textContent = on
                ? ('Ön teklif: ' + formatFiyat(on.tutar || on.teklif || 0) + (on.musteri_adi ? ' — ' + on.musteri_adi : ''))
                : ('Henüz ön teklif yok. Açılış: ' + formatFiyat((urun && urun.fiyat) || 0));
        }
        const kart = document.getElementById('bilgiKarti');
        if (kart) kart.hidden = false;
        const tanitim = document.getElementById('tanitimMetni');
        if (tanitim) tanitim.innerText = baslikTekrariTemizle((urun && urun.tanitim_yazisi) || 'Açıklama girilmemiş.');
    }

    function katalogCekmecesiniKapat() {
        const kutu = document.getElementById('altCekmece');
        if (kutu) kutu.classList.remove('acik');
        const katalog = document.getElementById('catalogDrawer');
        if (katalog) katalog.style.display = 'none';
    }

    function katalogListesiniGeriAc() {
        const kutu = document.getElementById('altCekmece');
        const sohbet = document.getElementById('chatDrawer');
        const elestiri = document.getElementById('elestiriPaneli');
        const katalog = document.getElementById('catalogDrawer');
        if (sohbet) sohbet.style.display = 'none';
        if (elestiri) elestiri.style.display = 'none';
        if (katalog) katalog.style.display = 'block';
        if (kutu) kutu.classList.add('acik');
        const konum = katalogKaydirmaKonumu;
        const cekmeceKonum = katalogCekmeceKaydirma;
        const uygula = function () {
            const liste = document.getElementById('katalogSonucListesi');
            if (liste) liste.scrollTop = konum;
            if (kutu) kutu.scrollTop = cekmeceKonum;
        };
        uygula();
        requestAnimationFrame(function () {
            uygula();
            requestAnimationFrame(uygula);
        });
    }

    function urunIncele(urunId) {
        const secilen = sonBulunanUrunler.find(u => String(u.id) === String(urunId));
        if (!secilen) return;
        const liste = document.getElementById('katalogSonucListesi');
        const cekmece = document.getElementById('altCekmece');
        katalogKaydirmaKonumu = liste ? liste.scrollTop : 0;
        katalogCekmeceKaydirma = cekmece ? cekmece.scrollTop : 0;
        katalogdan_incelemeye_gecildi = true;
        katalogCekmecesiniKapat();
        const eskiId = aktifSahneUrunId;
        const eskiSatildi = sahnedekiUrunSatildiMi;
        const eskiHemen = aktifHemenAlStatik;
        incelemeAcik = true;
        sonYuklenenSahneMedyaUrl = null;
        sahneMedyaImza = "";
        const sahneyeBas = function (urun) {
            sahneyiGuncelle(urun, "İnceleme", (urun.on_teklif && urun.on_teklif.tutar) || urun.guncel_fiyat || urun.fiyat, "Önizleme", "inceleme");
            aktifSahneUrunId = eskiId;
            sahnedekiUrunSatildiMi = eskiSatildi;
            aktifHemenAlStatik = eskiHemen;
            incelemeOnTeklifiniYaz(urun);
            const serit = document.getElementById('incelemeSeridi');
            if (serit) serit.hidden = false;
        };
        sahneyeBas(secilen);
        fetch('/urun-incele/' + encodeURIComponent(urunId))
            .then(function (r) { return r.json(); })
            .then(function (data) {
                if (!data || !data.urun) return;
                const tam = data.urun;
                if (!Array.isArray(tam.fotograflar)) tam.fotograflar = secilen.fotograflar || [];
                sonYuklenenSahneMedyaUrl = null;
                sahneMedyaImza = "";
                sahneyeBas(tam);
            })
            .catch(function () {});
    }

    function incelemeKapat() {
        incelemeAcik = false;
        const serit = document.getElementById('incelemeSeridi');
        if (serit) serit.hidden = true;
        sonYuklenenSahneMedyaUrl = null;
        if (canliSahneAnlik) {
            sahneyiGuncelle(canliSahneAnlik.urunObj, canliSahneAnlik.durum, canliSahneAnlik.peyTutar, canliSahneAnlik.kazananKisi);
        } else {
            canliDurumuGetirHafif();
        }
        if (katalogdan_incelemeye_gecildi) katalogListesiniGeriAc();
    }

    function katalogUrununuSepeteEkle() {
        playUserClickSound();
        if (!kullaniciGirisKontrol() || !secilenArsivUrunId) return;
        fetch('/sepete-ekle', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({ musteri_id: kullaniciId, urun_id: secilenArsivUrunId, cihaz_kodu: cihazKimligi() })
        }).then(r => r.json()).then(res => {
            if (onOdemeYanitiMi(res)) return;
            alert(res.mesaj); 
            sepetAdediGuncelle(); 
        });
    }

    function katalogUrununuTakipEt() {
        playUserClickSound();
        if (!kullaniciGirisKontrol() || !secilenArsivUrunId) return;
        fetch('/urun-takip-et', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({ musteri_id: kullaniciId, urun_id: secilenArsivUrunId })
        }).then(r => r.json()).then(res => alert(res.mesaj));
    }

    function katalogKapat() {
        playUserClickSound();
        katalogdan_incelemeye_gecildi = false;
        katalogKaydirmaKonumu = 0;
        katalogCekmeceKaydirma = 0;
        const kutu = document.getElementById('altCekmece');
        if (kutu) kutu.classList.remove('acik');
        document.getElementById('catalogDrawer').style.display = 'none';
        secilenArsivUrunId = null;
        document.getElementById('secilenUrunOnizleme').style.display = 'none';
        if (!menuGeriGetir() && !incelemeAcik) canliDurumuGetirHafif();
    }

    function toggleAudio() {
        playUserClickSound();
        const video = document.getElementById('stageVideo');
        if (video) {
            video.muted = !video.muted;
            document.getElementById('mainAudioBtn').innerText = video.muted ? "🔇 Ses Kapalı" : "🔊 Ses Açık";
        }
    }

    function kategorileriDoldurIzleyici() {
        const nesil = ++kategoriFiltreNesli;
        fetch('/kategoriler-listesi').then(res => res.json()).then(data => {
            if (nesil !== kategoriFiltreNesli) return;
            const select = document.getElementById('kategoriFiltre');
            if (!select) return;
            let eskiSecim = select.value;
            select.innerHTML = '<option value="">Tüm Kategoriler</option>';
            if (data && data.length > 0) {
                data.forEach(kat => {
                    let opt = document.createElement('option');
                    opt.value = kat; opt.innerText = kat; select.appendChild(opt);
                });
            }
            if (eskiSecim) select.value = eskiSecim;
        }).catch(e=>{});
    }

    let sonCanliDurumAlAn = 0;
    let canliDurumIstekAktif = false;

    function canliDurumuGetirHafif(zorla) {
        const simdi = Date.now();
        if (!zorla) {
            if (canliDurumIstekAktif) return;
            if (window.__ILK_SAHNE_ZAMANI__ && (simdi - window.__ILK_SAHNE_ZAMANI__) < 5000) return;
            if (sonCanliDurumAlAn && (simdi - sonCanliDurumAlAn) < 4000) return;
        }
        canliDurumIstekAktif = true;
        sonCanliDurumAlAn = simdi;
        fetch(`/canli-durum?dukkan=${encodeURIComponent(aktifDukkan)}`, { cache: "no-store" }).then(res => res.json()).then(data => {
            if (!data || (data.dukkan && data.dukkan !== aktifDukkan)) return;
            if (aktifDukkan === 'diger') digerSecere = data.secere || '';
            else digerSecere = '';
            canliAsamayiCiz(data);
            let gelenPey = parseFloat(data.pey || (data.aktif_urun ? data.aktif_urun.guncel_fiyat : 0));
            sonGorulenPey = gelenPey;
            if (secilenArsivUrunId) return;
            if (data.aktif_urun) {
                sahneyiGuncelle(data.aktif_urun, data.durum, gelenPey, data.kazanan, "sahne");
                return;
            }
            sahneyiGuncelle(null);
            if (data.son_satis && data.son_satis.kazanan) satildiDamgasiniGoster(data.son_satis.kazanan);
        }).catch(e=>{}).finally(() => { canliDurumIstekAktif = false; });
    }

    window.onload = function() {
        dukkanMenuYukle();
        const kayitId = localStorage.getItem('kullanici_id') || sessionStorage.getItem('kullanici_id') || localStorage.getItem('musteri_id') || localStorage.getItem('halic_antik_id');
        const kayitAd = localStorage.getItem('kullanici_adi') || sessionStorage.getItem('kullanici_adi') || localStorage.getItem('halic_antik_ad');
        const kayitTel = localStorage.getItem('kullanici_tel') || sessionStorage.getItem('kullanici_tel') || localStorage.getItem('halic_antik_tel');
        const kayitMail = localStorage.getItem('halic_antik_mail') || sessionStorage.getItem('halic_antik_mail');
        const girisVar = localStorage.getItem('giris_yapildi') === 'true' || sessionStorage.getItem('giris_yapildi') === 'true';
        const dogrulanmisBayrak = localStorage.getItem('halic_antik_dogrulandi') || sessionStorage.getItem('halic_antik_dogrulandi');
        if ((kayitAd && kayitAd !== "null" && kayitAd !== "undefined") || (girisVar && kayitId)) {
            kullaniciAdi = (kayitAd || "").replace(/^\[.*?\]\s*/, '').trim();
            kullaniciId = kayitId ? parseInt(kayitId, 10) : null;
            if (!kullaniciId) kullaniciId = null;
            kullaniciTel = kayitTel || "";
            kullaniciMail = kayitMail || "";
            kullaniciDogrulandi = (dogrulanmisBayrak === '1');
            const gosterge = document.getElementById('aktifKullaniciGosterge');
            if (gosterge && kullaniciAdi) gosterge.innerText = kullaniciAdi;
            sepetAdediGuncelle();
            if (kullaniciId) {
                fetch('/dogrulama-durum?id=' + kullaniciId).then(r => r.json()).then(d => {
                    if (d && d.is_banned) {
                        banEkrani(d.mesaj);
                        return;
                    }
                    if (d && d.success) {
                        kullaniciDogrulandi = !!d.is_verified;
                        try { localStorage.setItem('halic_antik_dogrulandi', kullaniciDogrulandi ? '1' : '0'); } catch (e) {}
                    }
                }).catch(function () {});
            }
        }
        canliDurumuGetirHafif(false);
        kargoKumbarasiniCiz();
    };

    socket.on('urun_takip_bildirimi', function(data) {
        if (data && data.dukkan && data.dukkan !== aktifDukkan) return;
        showToast(`🔔 ${data.mesaj}`);
        playTone(600, 0.2, 'sine', 0.2);
    });

    socket.on('izleyici_sayisi_guncelle', function(data) {
        if(data && (data.dukkan === aktifDukkan || !data.dukkan) && data.sayi !== undefined) {
            const sayac = document.getElementById('onlineCount');
            if (sayac) sayac.innerText = data.sayi;
            const kose = document.getElementById('cornerIzleyici');
            if (kose) kose.innerText = data.sayi;
            if (Array.isArray(data.isimler)) izleyiciIsimleri = data.isimler;
        }
    });

    socket.on('yeni_sahne_urunu', function(urun) {
        const dukkan = urun && (urun.sahne_dukkan || urun.dukkan || urun.dukkan_kodu);
        if (urun && (!dukkan || dukkan === aktifDukkan)) {
            secilenArsivUrunId = null;
            sahneKapali = false;
            const onizleme = document.getElementById('secilenUrunOnizleme');
            if (onizleme) onizleme.style.display = 'none';
            if (typeof kenBurnsDurdur === "function") kenBurnsDurdur();
            const acilisPey = parseFloat(urun.guncel_fiyat || urun.fiyat || 0);
            if (!isNaN(acilisPey)) sonGorulenPey = acilisPey;
            sahneyiGuncelle(urun, urun.durum || "Bekliyor", acilisPey, urun.kazanan || "Yok", "sahne");
        }
    });

    socket.on('yeni_urun_sahneye_alindi', function (data) {
        if (data && data.dukkan && data.dukkan !== aktifDukkan) return;
        sesKuyrugunuTemizle();
        sahneKapali = false;
        sahnedekiUrunSatildiMi = false;
        const rozet = document.getElementById('sahneBeklemeRozeti');
        if (rozet) rozet.style.display = 'none';
        kazananKartiOtomatikKapat();
        const muhur = document.getElementById('zaferMuhur');
        if (muhur) muhur.classList.remove('acik');
        const digits = document.getElementById('timerDigits');
        const statusTitle = document.getElementById('timerStatusTitle');
        const cockpit = document.getElementById('mezatSayaci');
        const soldBanner = document.getElementById('soldBanner');
        if (digits) {
            digits.classList.remove('satildi-yazi');
            digits.classList.add('pazarlik-sayac');
            digits.innerText = "3:00";
        }
        if (statusTitle) statusTitle.innerText = "PAZARLIK";
        if (cockpit) cockpit.classList.remove('urgent');
        if (soldBanner) soldBanner.style.display = 'none';
        ["btnYuzdeOn", "btnSerbestPey", "btnHemenAl"].forEach(function (id) {
            const btn = document.getElementById(id);
            if (btn) btn.classList.remove('btn-disabled-sold');
        });
        const btnHemenAl = document.getElementById('btnHemenAl');
        if (btnHemenAl && btnHemenAl.innerText.indexOf("SATILDI") !== -1) btnHemenAl.innerText = "Hemen Al";
    });

    function canliLotAlaniniTemizle() {
        sahneKapali = true;
        const baslik = document.getElementById("aktif_baslik");
        const fiyat = document.getElementById("currentBid");
        const kazanan = document.getElementById("aktif_kazanan");
        const medya = document.getElementById("medyaKapsayici");
        const lot = document.getElementById("cornerLotNo");
        if (baslik) baslik.innerText = "Sahnede aktif ürün yok";
        if (fiyat) fiyat.innerText = "0";
        if (kazanan) kazanan.innerText = "Yok";
        if (lot) lot.innerText = "LOT #000";
        if (medya) sahneKutusunuYaz(medya, '<p style="color: var(--text-muted); font-size: 10px; font-weight:bold;">📺 Canlı Sahne Bekleniyor...</p>');
        sonGorulenPey = 0;
    }

    function canliAsamayiCiz(data) {
        if (!data || (data.dukkan && data.dukkan !== aktifDukkan)) return;
        if (data.aktif_urun) {
            sahneKapali = false;
            const gelenPey = parseFloat(data.pey || data.aktif_urun.guncel_fiyat || data.aktif_urun.fiyat || 0);
            if (!isNaN(gelenPey)) sonGorulenPey = gelenPey;
            sahneyiGuncelle(data.aktif_urun, data.durum, gelenPey, data.kazanan, "sahne");
        }
        const ham = parseInt(data.kalan_sure !== undefined ? data.kalan_sure : data.kalan, 10);
        if (!isNaN(ham)) {
            sayacPaketiniCiz({
                dukkan: aktifDukkan,
                kalan: ham,
                kalan_sure: ham,
                toplam: data.toplam,
                asama: data.asama,
                sayac_gorunsun: data.asama === "pazarlik" || data.asama === "karar"
            });
        }
    }

    socket.on("sahne_durumu", function (data) {
        canliAsamayiCiz(data);
    });

    socket.on('sahne_bosta', function (data) {
        if (data && data.dukkan && data.dukkan !== aktifDukkan) return;
        sahneyiBosalt(data && data.mesaj, !!(data && data.sesi_koru));
        if (!data || data.neden !== 'satildi') satildiDamgasiniGizle();
        const digits = document.getElementById('timerDigits');
        const statusTitle = document.getElementById('timerStatusTitle');
        const cockpit = document.getElementById('mezatSayaci');
        if (digits) digits.innerText = "--";
        if (statusTitle) statusTitle.innerText = "BEKLİYOR";
        if (cockpit) cockpit.classList.remove("urgent");
        sonGorulenPey = 0;
    });

    socket.on('dukkan_canli_durumu', function (data) {
        dukkanCanliIsaretle(data && data.dukkanlar);
    });

    socket.on('pey_guncellendi', function(data) {
        if (data && data.dukkan === aktifDukkan && !sahneKapali) {
            let fiyat = parseFloat(data.pey || data.guncel_fiyat || 0);
            let kisi = data.ad || data.kazanan || data.kazanan_ad || "Yok";
            if (fiyat > sonGorulenPey) {
                if (!(currentAudio && !currentAudio.paused)) {
                    muzigiKis();
                    clearTimeout(window.peyMuzikZaman);
                    window.peyMuzikZaman = setTimeout(function () {
                        if (!window.moderatorKonusuyor && !(currentAudio && !currentAudio.paused) && !anonsMesgul) muzigiNormaleDondur();
                    }, 1200);
                }
                peyBandinaYaz(data.platform || data.kazanan, kisi, fiyat);
            }
            sonGorulenPey = fiyat;
            document.getElementById('currentBid').innerText = Math.round(fiyat).toLocaleString('tr-TR');
            document.getElementById('aktif_kazanan').innerText = kisaIsim(kisi);
            let dinamikBedel = dinamikHemenAlFiyatiHesapla(fiyat, aktifHemenAlStatik);
            const btnHemenAl = document.getElementById('btnHemenAl');
            if (btnHemenAl && !sahnedekiUrunSatildiMi) {
                btnHemenAl.innerText = `Hemen Al (${dinamikBedel.toLocaleString('tr-TR')} TL)`;
            }
            const cornerHemenAl = document.getElementById('cornerHemenAlFiyat');
            if (cornerHemenAl) cornerHemenAl.innerText = formatFiyat(dinamikBedel);
        }
    });

    function pazarlikPopupKapat() {
        const pop = document.getElementById('pazarlikPopup');
        if (pop) pop.classList.remove('acik');
    }

    function peyVermeButonlariniKilitle() {
        sahnedekiUrunSatildiMi = true;
        const btnYuzdeOn = document.getElementById('btnYuzdeOn');
        const btnSerbest = document.getElementById('btnSerbestPey');
        const btnHemenAl = document.getElementById('btnHemenAl');
        if (btnYuzdeOn) btnYuzdeOn.classList.add('btn-disabled-sold');
        if (btnSerbest) btnSerbest.classList.add('btn-disabled-sold');
        if (btnHemenAl) {
            btnHemenAl.classList.add('btn-disabled-sold');
            btnHemenAl.innerText = "🔒 BU ÜRÜN SATILDI";
        }
    }

    socket.on('urun_satildi_erken', function(data) {
        if (!data || (data.dukkan && data.dukkan !== aktifDukkan)) return;
        zoomEfektiDurdur();
        kenBurnsDurdur();
        tanitimModuAktif = false;
        const digits = document.getElementById('timerDigits');
        const statusTitle = document.getElementById('timerStatusTitle');
        const cockpit = document.getElementById('mezatSayaci');
        if (cockpit) cockpit.classList.add('urgent');
        if (digits) {
            digits.classList.remove('pazarlik-sayac');
            digits.classList.add('satildi-yazi');
            digits.innerText = "SATILDI";
        }
        if (statusTitle) statusTitle.innerText = "SATILDI";
        if (data.fiyat !== undefined) {
            const bid = document.getElementById('currentBid');
            if (bid) bid.innerText = Math.round(parseFloat(data.fiyat) || 0).toLocaleString('tr-TR');
        }
        if (data.kazanan) {
            const kazanan = document.getElementById('aktif_kazanan');
            if (kazanan) kazanan.innerText = kisaIsim(data.kazanan);
        }
        const soldBanner = document.getElementById('soldBanner');
        if (soldBanner) {
            soldBanner.style.display = 'block';
            soldBanner.style.background = 'linear-gradient(90deg, #1b4d3e, #059669, #1b4d3e)';
            soldBanner.innerHTML = `🎉 SATILDI: <span>${escapeHtml(data.kazanan || '')}</span> (${formatFiyat(data.fiyat || 0)})`;
        }
        peyVermeButonlariniKilitle();
        zaferKutlamasiniAc(data);
        canliLotAlaniniTemizle();
    });

    function zaferKonfetiBirak() {
        const alan = document.getElementById('zaferKonfeti');
        if (!alan) return;
        alan.innerHTML = "";
        const renkler = ["#fbbf24", "#fde68a", "#fffbeb", "#f59e0b", "#fcd34d"];
        for (let i = 0; i < 32; i++) {
            const parc = document.createElement("i");
            parc.style.left = (Math.random() * 100) + "%";
            parc.style.background = renkler[i % renkler.length];
            parc.style.animationDelay = (Math.random() * 0.35) + "s";
            parc.style.animationDuration = (2.2 + Math.random() * 1.1) + "s";
            alan.appendChild(parc);
        }
        setTimeout(function () { alan.innerHTML = ""; }, 3400);
    }

    function satildiDamgasiniGoster(ad) {
        const muhur = document.getElementById("zaferMuhur");
        const muhurAd = document.getElementById("zaferMuhurAd");
        const isim = String(ad || "").trim();
        if (!muhur || !isim || isim.toLowerCase() === "yok") return;
        if (muhurAd) muhurAd.textContent = isim;
        muhur.classList.add("acik");
    }

    function satildiDamgasiniGizle() {
        const muhur = document.getElementById("zaferMuhur");
        if (muhur) muhur.classList.remove("acik");
    }

    function kazananMetniSadelestir(ham) {
        return String(ham || "").replace(/\[[^\]]+\]/g, " ").replace(/\s+/g, " ").trim().toLocaleLowerCase("tr-TR");
    }

    function izleyiciKazananMi(data) {
        if (!data || data.satildi_mi === false) return false;
        const kid = data.kazanan_id;
        const kidVar = kid !== undefined && kid !== null && String(kid) !== "" && String(kid) !== "null" && String(kid) !== "None";
        if (kullaniciId && kidVar) return String(kullaniciId) === String(kid);
        const gelen = kazananMetniSadelestir(data.kazanan_adi || data.kazanan || "");
        const benim = kazananMetniSadelestir(kullaniciAdi || "");
        if (!gelen || gelen === "yok" || gelen === "kimse" || gelen === "-" || !benim) return false;
        return gelen === benim;
    }

    function kumbaraTl(deger) {
        return Math.round(Number(deger) || 0).toLocaleString("tr-TR") + " TL";
    }

    function kumbaraYerel(toplam, adet) {
        const tutar = Math.round(Number(toplam) || 0);
        const kargo = tutar > 0 ? 150 : 0;
        const kalan = tutar >= 750 ? 0 : (750 - Math.max(tutar, 0));
        return {
            toplam_tutar: tutar,
            kargo_ucreti: kargo,
            kargo_destegi: 0,
            kargo_destek_yuzde: 0,
            kargo_destek_etiket: "Paylaşım ve beğeni kargo desteği (kargo bedeli)",
            net_odenecek: tutar + kargo,
            sonraki_baraj_kalan: kalan,
            sonraki_kargo_destegi: 0,
            urun_sayisi: adet || 0
        };
    }

    function kargoKurallarAc() {
        const kutu = document.getElementById("kargoKurallarModal");
        if (kutu) kutu.style.display = "flex";
    }

    function kargoKurallarKapat() {
        const kutu = document.getElementById("kargoKurallarModal");
        if (kutu) kutu.style.display = "none";
        if (typeof menuGeriGetir === "function") menuGeriGetir();
    }

    function kargoFanusEtiket(destek) {
        const n = Math.round(Number(destek) || 0);
        if (n >= 10000) return Math.round(n / 1000) + "k₺";
        return n.toLocaleString("tr-TR") + "₺";
    }

    function kargoCubugunuYaz(sepet) {
        const ozet = sepet || kumbaraYerel(0, 0);
        window.kargoFanusSepet = ozet;
        const fanus = document.getElementById("kargoFanus");
        const sivi = document.getElementById("kargoFanusSivi");
        const tutar = document.getElementById("kargoFanusTutar");
        const toplam = Number(ozet.toplam_tutar) || 0;
        const destek = Number(ozet.kargo_destegi) || 0;
        const kalan = Number(ozet.sonraki_baraj_kalan);
        const barajKalan = isFinite(kalan) ? kalan : 750;
        const yuzde = toplam <= 0 ? 0 : (toplam >= 750 ? 100 : (toplam / 750) * 100);
        const seviye = toplam <= 0 ? 18 : Math.max(18, Math.min(100, yuzde));
        const acik = destek > 0;
        const etiket = ozet.kargo_destek_etiket || "Paylaşım ve beğeni kargo desteği (kargo bedeli)";
        let yazi;
        if (toplam <= 0) {
            yazi = "Otomatik kargo desteği yoktur. Paylaşım, beğeni ve etkileşim hak edişi kazanılırsa kargo ücretinin %10'u, sepet 750 TL ve üzerinde %20'si uygulanır. Komisyon %15 veya %25 değilse destek 0 TL kalır.";
        } else if (destek <= 0) {
            yazi = "Sepetin: " + kumbaraTl(toplam)
                + " · Paylaşım ve beğeni kargo desteği 0 TL. Hak ediş yoksa veya komisyon %15/%25 değilse destek kapalıdır.";
        } else if (barajKalan > 0) {
            yazi = "Sepetin: " + kumbaraTl(toplam)
                + " · " + etiket + ": " + kumbaraTl(destek)
                + " — " + kumbaraTl(barajKalan)
                + " daha alırsan kargo bedelinin %20'si açılır.";
        } else {
            yazi = "Sepetin: " + kumbaraTl(toplam)
                + " · " + etiket + ": " + kumbaraTl(destek)
                + ". İndirim yalnız kargo ücretinden düşülür.";
        }
        if (fanus) {
            fanus.classList.toggle("dolu", acik);
            fanus.title = yazi;
            fanus.setAttribute("aria-label", acik ? ("Paylaşım ve beğeni kargo desteği " + kargoFanusEtiket(destek)) : "Kargo kumbarası");
        }
        if (sivi) sivi.style.height = seviye + "%";
        if (tutar) tutar.textContent = acik ? kargoFanusEtiket(destek) : "";
        const sepetYazi = document.getElementById("kargoOzetSepet");
        const destekYazi = document.getElementById("kargoOzetDestek");
        const kalanYazi = document.getElementById("kargoOzetKalan");
        if (sepetYazi) sepetYazi.textContent = kumbaraTl(toplam);
        if (destekYazi) destekYazi.textContent = kumbaraTl(destek);
        if (kalanYazi) kalanYazi.textContent = kumbaraTl(barajKalan);
    }

    function kargoSepetiniGetir(isim) {
        if (kullaniciId) {
            return fetch("/sepet-getir/" + encodeURIComponent(kullaniciId), {
                cache: "no-store",
                credentials: "same-origin"
            }).then(function (r) { return r.json(); }).then(function (veri) {
                if (!veri || !veri.success) return { sepet: kumbaraYerel(0, 0), kayitlar: [] };
                return {
                    sepet: veri.sepet || kumbaraYerel(veri.toplam_tutar || veri.ara_toplam || 0, veri.kargo_destegi || 0),
                    kayitlar: veri.urunler || []
                };
            }).catch(function () { return null; });
        }
        const ad = String(isim || kullaniciAdi || "").trim();
        if (!ad) return Promise.resolve({ sepet: kumbaraYerel(0, 0), kayitlar: [] });
        return fetch("/api/diger/musteri-sepeti?isim=" + encodeURIComponent(ad), {
            cache: "no-store",
            credentials: "same-origin"
        }).then(function (r) { return r.json(); }).catch(function () { return null; });
    }

    function kargoKumbarasiniCiz() {
        const serit = document.getElementById("kargoFanus");
        const menu = document.getElementById("menuKargoKurallar");
        if (serit) serit.hidden = false;
        if (menu) menu.hidden = false;
        const ad = String(kullaniciAdi || "").trim();
        if (!ad) {
            kargoCubugunuYaz(kumbaraYerel(0, 0));
            return;
        }
        kargoSepetiniGetir(ad).then(function (paket) {
            kargoCubugunuYaz((paket && paket.sepet) || kumbaraYerel(0, 0));
        });
    }

    function zaferSepetiniYaz(sepet, goster) {
        const kutu = document.getElementById("zaferSepet");
        const not = document.getElementById("zaferKargoNot");
        if (!goster) {
            if (kutu) kutu.hidden = true;
            if (not) not.hidden = true;
            return;
        }
        const ozet = sepet || kumbaraYerel(0, 0);
        const toplam = document.getElementById("zaferSepetToplam");
        const destek = document.getElementById("zaferKargoDestek");
        const net = document.getElementById("zaferNet");
        if (toplam) toplam.textContent = kumbaraTl(ozet.toplam_tutar);
        if (destek) destek.textContent = kumbaraTl(ozet.kargo_destegi);
        if (net) net.textContent = kumbaraTl(ozet.net_odenecek);
        if (kutu) kutu.hidden = false;
        if (not) not.hidden = false;
    }

    function kazananSiparisiniYaz(data) {
        const fiyatHam = data && data.son_fiyat != null ? data.son_fiyat : (data && data.fiyat);
        const fiyat = Math.round(parseFloat(fiyatHam) || 0);
        const lot = data && data.lot_no != null && data.lot_no !== "" ? data.lot_no : "";
        window.kazananSiparis = {
            lot: lot,
            ad: (data && data.urun_adi) || "Eser",
            fiyat: fiyat
        };
    }

    function kazananKartiKapat(otomatik) {
        if (otomatik && Date.now() - (window.kazananKartAcilis || 0) < 15000) return;
        const kart = document.getElementById("zaferKart");
        if (kart) kart.classList.remove("acik");
        clearTimeout(window.zaferKartZaman);
    }

    function kazananKartiOtomatikKapat() {
        kazananKartiKapat(true);
    }

    function kazananWhatsappOnayla() {
        if (typeof playUserClickSound === "function") playUserClickSound();
        const sip = window.kazananSiparis || {};
        const lot = sip.lot === 0 || sip.lot ? sip.lot : "...";
        const ad = sip.ad || "ürün";
        const fiyat = Math.round(parseFloat(sip.fiyat) || 0).toLocaleString("tr-TR");
        const metin = "Merhaba, canlı yayında Lot #" + lot + " " + ad + " ürününü " + fiyat + " TL'ye kazandım, siparişimi onaylıyorum.";
        let rakam = String((typeof KURUMSAL_BILGILER !== "undefined" && KURUMSAL_BILGILER.telefon) || "").replace(/\D/g, "");
        if (rakam.indexOf("90") !== 0 && rakam.length === 10) rakam = "90" + rakam;
        if (rakam.indexOf("0") === 0) rakam = "9" + rakam;
        const hedef = rakam.length >= 11 ? ("https://wa.me/" + rakam) : "https://wa.me/";
        window.open(hedef + "?text=" + encodeURIComponent(metin), "_blank", "noopener");
    }

    function kazananOdemeyeGit() {
        if (typeof openPosModalDirect === "function") openPosModalDirect();
        else window.location.href = "/pos";
    }

    function zaferKutlamasiniAc(data) {
        const gorunenAd = (data && (data.kazanan_adi || data.kazanan)) ? String(data.kazanan_adi || data.kazanan) : "";
        if (!izleyiciKazananMi(data)) {
            const kart = document.getElementById("zaferKart");
            if (kart) kart.classList.remove("acik");
            satildiDamgasiniGoster(gorunenAd);
            return;
        }
        kazananSiparisiniYaz(data || {});
        satildiDamgasiniGizle();
        const ad = kazananMetniSadelestir(gorunenAd) ? String(gorunenAd).replace(/\[[^\]]+\]/g, " ").replace(/\s+/g, " ").trim() : (kullaniciAdi || "Misafir");
        const sip = window.kazananSiparis || {};
        const fiyat = Math.round(parseFloat(sip.fiyat) || 0).toLocaleString("tr-TR");
        const kart = document.getElementById("zaferKart");
        const alt = document.getElementById("zaferAlt");
        const fiyatYazi = document.getElementById("zaferFiyat");
        const lotYazi = sip.lot === 0 || sip.lot ? ("Lot #" + sip.lot + " · ") : "";
        if (alt) alt.textContent = "Sayın " + ad + ", " + lotYazi + (sip.ad || "eser") + " sizin oldu.";
        if (fiyatYazi) fiyatYazi.textContent = fiyat + " TL";
        const digerKazanan = aktifDukkan === "diger";
        zaferSepetiniYaz(kumbaraYerel(sip.fiyat, sip.fiyat ? 1 : 0), digerKazanan);
        kargoSepetiniGetir(gorunenAd || kullaniciAdi).then(function (paket) {
            const gelen = paket && paket.sepet;
            if (!gelen) return;
            const kayitlar = paket.kayitlar || [];
            const varMi = kayitlar.some(function (satir) {
                const ayniLot = String(satir.lot_no) === String(sip.lot);
                const ayniFiyat = Math.round(Number(satir.son_fiyat) || 0) === Math.round(Number(sip.fiyat) || 0);
                return ayniLot && ayniFiyat;
            });
            const ozet = (varMi || !(Number(sip.fiyat) > 0))
                ? gelen
                : kumbaraYerel((Number(gelen.toplam_tutar) || 0) + (Number(sip.fiyat) || 0), (Number(gelen.urun_sayisi) || 0) + 1);
            if (digerKazanan && aktifDukkan === "diger") {
                const kartAcik = document.getElementById("zaferKart");
                if (kartAcik && kartAcik.classList.contains("acik")) zaferSepetiniYaz(ozet, true);
            }
            kargoCubugunuYaz(ozet);
        });
        if (kart) kart.classList.add("acik");
        window.kazananKartAcilis = Date.now();
        window.zaferMuzikKilit = true;
        muzigiKis();
        zaferKonfetiBirak();
        clearTimeout(window.zaferKartZaman);
        clearTimeout(window.zaferMuzikZaman);
        window.zaferMuzikZaman = setTimeout(function () {
            window.zaferMuzikKilit = false;
            if (!(currentAudio && !currentAudio.paused)) muzigiNormaleDondur();
        }, 20000);
    }

    socket.on('pazarlik_kapandi', function(data) {
        if (!data || (data.dukkan && data.dukkan !== aktifDukkan) || sahneKapali) return;
        serbestArtis = false;
        sahnedekiUrunSatildiMi = false;
        const fiyat = parseFloat(data.pey || 0);
        sonGorulenPey = fiyat;
        const bid = document.getElementById('currentBid');
        if (bid) bid.innerText = Math.round(fiyat).toLocaleString('tr-TR');
        const kazanan = document.getElementById('aktif_kazanan');
        if (kazanan) kazanan.innerText = 'Yok';
        const statusTitle = document.getElementById('timerStatusTitle');
        if (statusTitle) statusTitle.innerText = digerCanliPey ? 'KARAR AŞAMASI' : 'SON 60 SANİYE';
        if (typeof showToast === 'function') showToast(data.mesaj || 'Pazarlık bitti, son karar süresi başladı');
    });

    function sayacPaketiniCiz(data) {
            let kalan = data.kalan_sure !== undefined ? data.kalan_sure : data.kalan;
            const digits = document.getElementById('timerDigits');
            const cockpit = document.getElementById('mezatSayaci');
            const dial = document.getElementById('futuristicDial');
            const statusTitle = document.getElementById('timerStatusTitle');

            if (data.asama === 'bekliyor') {
                serbestArtis = false;
                sahnedekiUrunSatildiMi = false;
                if (digits) {
                    digits.classList.remove('satildi-yazi', 'pazarlik-sayac');
                    digits.innerText = '2:00';
                }
                if (dial) dial.style.strokeDashoffset = 0;
                if (cockpit) cockpit.classList.remove('urgent');
                if (statusTitle) statusTitle.innerText = 'BEKLİYOR';
                return;
            }

            if (data.asama === 'pazarlik') {
                serbestArtis = true;
                const ham = Math.max(0, parseInt(kalan, 10) || 0);
                if (digerCanliPey) {
                    if (digits) {
                        digits.classList.remove('satildi-yazi');
                        digits.classList.add('pazarlik-sayac');
                        digits.innerText = Math.floor(ham / 60) + ':' + String(ham % 60).padStart(2, '0');
                    }
                    const oran = Math.max(0, Math.min(1, ham / 180));
                    if (dial) dial.style.strokeDashoffset = 125.6 - (125.6 * oran);
                    if (cockpit) cockpit.classList.toggle('urgent', ham > 0 && ham <= 15);
                    if (statusTitle) statusTitle.innerText = ham > 60 ? 'PAZARLIK AŞAMASI' : 'KARAR AŞAMASI';
                    if (ham > 0 && ham <= 15) mekanikTikTakSesiCal(true);
                    return;
                }
                const sn = Math.max(0, ham - 60);
                if (digits) {
                    digits.classList.remove('satildi-yazi');
                    digits.classList.add('pazarlik-sayac');
                    digits.innerText = Math.floor(sn / 60) + ':' + String(sn % 60).padStart(2, '0');
                }
                const progressPercent = Math.max(0, Math.min(1, sn / 120));
                if (dial) dial.style.strokeDashoffset = 125.6 - (125.6 * progressPercent);
                if (cockpit) cockpit.classList.toggle('urgent', sn > 0 && sn <= 15);
                if (statusTitle) statusTitle.innerText = sn <= 15 ? "PAZARLIK SON " + sn : "PAZARLIK";
                if (sn > 0 && sn <= 15) mekanikTikTakSesiCal(true);
                return;
            }

            if (digits) digits.classList.remove('satildi-yazi', 'pazarlik-sayac');
            serbestArtis = false;

            if (!data.sayac_gorunsun || kalan > 60) {
                if (digits) digits.innerText = "🔍";
                if (statusTitle) statusTitle.innerText = "ESER İNCELENİYOR";
                return;
            }

            if (digits) digits.innerText = String(kalan).padStart(2, '0');
            let progressPercent = Math.max(0, Math.min(1, kalan / 60));
            if (dial) dial.style.strokeDashoffset = 125.6 - (125.6 * progressPercent);

            if (kalan > 0) {
                let acilDurum = (kalan <= 15);
                mekanikTikTakSesiCal(acilDurum);
                if (digerCanliPey) {
                    if (cockpit) cockpit.classList.toggle('urgent', acilDurum);
                    if (statusTitle) statusTitle.innerText = "KARAR AŞAMASI";
                } else if (acilDurum) {
                    if (cockpit) cockpit.classList.add('urgent');
                    if (statusTitle) statusTitle.innerText = "⚠ SON " + kalan + " SN!";
                } else {
                    if (cockpit) cockpit.classList.remove('urgent');
                    if (statusTitle) statusTitle.innerText = "GERİ SAYIM SÜRÜYOR";
                }
            }
    }

    socket.on('sayac_guncelle', function(data) {
        if (!data || data.dukkan !== aktifDukkan) return;
        if (sahneKapali && !aktifSahneUrunId) return;
        sayacPaketiniCiz(data);
    });

    socket.on('sayac_uzatildi', function(data) {
        if (data && data.dukkan === aktifDukkan) {
            const digits = document.getElementById('timerDigits');
            const statusTitle = document.getElementById('timerStatusTitle');
            const cockpit = document.getElementById('mezatSayaci');
            const dial = document.getElementById('futuristicDial');
            sureUzatildiSesiCal();
            let yeniSure = Number(data.kalan_sure || data.kalan || 15);
            if (digits) digits.innerText = String(yeniSure).padStart(2, '0');
            if (statusTitle) statusTitle.innerText = "🔥 15 SN UZATILDI!";
            if (cockpit) {
                if (yeniSure <= 15) cockpit.classList.add('urgent');
                else cockpit.classList.remove('urgent');
            }
            if (dial) dial.style.strokeDashoffset = 125.6 - (125.6 * (Math.min(15, yeniSure) / 60));
        }
    });

    socket.on('sayac_bitti', function(data) {
        if (data && data.dukkan === aktifDukkan && !sahneKapali) {
            zoomEfektiDurdur();
            serbestArtis = false;
            const digits = document.getElementById('timerDigits');
            const statusTitle = document.getElementById('timerStatusTitle');
            const cockpit = document.getElementById('mezatSayaci');
            
            if (cockpit) cockpit.classList.remove('urgent');
            if (digits) digits.innerText = "00";

            let satildi = data.satildi_mi !== undefined ? data.satildi_mi : (data.kazanan && data.kazanan !== "Yok");
            tokmakSesiCal();

            let soldBanner = document.getElementById('soldBanner');
            if (soldBanner) {
                sahnedekiUrunSatildiMi = true;
                soldBanner.style.display = 'block';
                if (satildi) {
                    soldBanner.style.background = 'linear-gradient(90deg, #1b4d3e, #059669, #1b4d3e)';
                    soldBanner.innerHTML = `🎉 SATILDI: <span>${escapeHtml(data.kazanan)}</span> (${formatFiyat(data.fiyat || 0)})<div style="font-size: 8px; font-weight: bold; color: #fef08a; margin-top: 1px;">⏳ Sıradaki parça hazırlanıyor...</div>`;
                    if (statusTitle) statusTitle.innerText = "🔨 SATILDI!";
                    satildiDamgasiniGoster(data.kazanan_adi || data.kazanan);
                } else {
                    soldBanner.style.background = 'linear-gradient(90deg, #334155, #475569, #334155)';
                    soldBanner.innerHTML = `⚠️ BU ÜRÜN PAS GEÇİLDİ (Teklif Gelmedi)<div style="font-size: 8px; font-weight: bold; color: #fef08a; margin-top: 1px;">⏳ Sıradaki parça hazırlanıyor...</div>`;
                    if (statusTitle) statusTitle.innerText = "↩ PAS GEÇİLDİ";
                }

                const btnYuzdeOn = document.getElementById('btnYuzdeOn');
                const btnSerbest = document.getElementById('btnSerbestPey');
                const btnHemenAl = document.getElementById('btnHemenAl');
                if (btnYuzdeOn) btnYuzdeOn.classList.add('btn-disabled-sold');
                if (btnSerbest) btnSerbest.classList.add('btn-disabled-sold');
                if (btnHemenAl) {
                    btnHemenAl.classList.add('btn-disabled-sold');
                    btnHemenAl.innerText = satildi ? "🔒 BU ÜRÜN SATILDI" : "🔒 ÜRÜN GERİ ÇEKİLDİ";
                }
            }
            if (!satildi) sahneyiBosalt("Yeni ürün sahneye bekleniyor...");
            canliLotAlaniniTemizle();
            if (satildi) zaferKutlamasiniAc(data);
        }
    });

    function sahneyiBosalt(mesaj, sesiKoru) {
        sahneBeklemeMetni = mesaj || "Sıradaki ürün hazırlanıyor...";
        if (!sesiKoru && !tebrikSuruyorMu()) sesKuyrugunuTemizle();
        zoomEfektiDurdur();
        if (typeof kenBurnsDurdur === "function") kenBurnsDurdur();
        tanitimModuAktif = false;
        sahneyiGuncelle(null);
    }

    function sahneyiGuncelle(urunObj, durum, peyTutar, kazananKisi, kaynak) {
        if (kaynak !== "inceleme") {
            canliSahneAnlik = { urunObj: urunObj, durum: durum, peyTutar: peyTutar, kazananKisi: kazananKisi };
            if (incelemeAcik) return;
        }
        let soldBanner = document.getElementById('soldBanner');
        let thumbsDiv = document.getElementById('stageThumbs');
        let btnYuzdeOn = document.getElementById('btnYuzdeOn');
        let btnSerbest = document.getElementById('btnSerbestPey');
        let btnHemenAl = document.getElementById('btnHemenAl');

            if (!urunObj) {
            aktifSahneUrunId = null;
            sahnedekiUrunSatildiMi = true;
            sahneKapali = true;
            serbestArtis = false;
            aktifHemenAlStatik = 0;
            urunYapisalVeri(null);
            document.getElementById('aktif_baslik').innerText = sahneBeklemeMetni;
            document.getElementById('currentBid').innerText = "0";
            document.getElementById('cornerAcilisFiyat').innerText = formatFiyat(0);
            document.getElementById('cornerHemenAlFiyat').innerText = formatFiyat(0);
            document.getElementById('cornerLotNo').innerText = "LOT #000";
            document.getElementById('tanitimMetni').innerText = sahneBeklemeMetni;
            document.getElementById('timerStatusTitle').innerText = "SAHNE BOŞ";
            soldBanner.style.display = 'none';
            thumbsDiv.style.display = 'none';
            const rozet = document.getElementById('sahneBeklemeRozeti');
            if (rozet) {
                rozet.style.display = 'block';
                rozet.textContent = sahneBeklemeMetni;
            }
            if (btnYuzdeOn) btnYuzdeOn.classList.add('btn-disabled-sold');
            if (btnSerbest) btnSerbest.classList.add('btn-disabled-sold');
            if (btnHemenAl) {
                btnHemenAl.classList.add('btn-disabled-sold');
                btnHemenAl.innerText = "🔒 Sıradaki ürün bekleniyor";
                btnHemenAl.removeAttribute('data-canli-pey');
            }
            digerCanliPey = false;
            digerSecere = "";
            digerVitrinKontrolleriniCiz();
            
            if (hlsInstance) {
                hlsInstance.detachMedia();
                hlsInstance.destroy();
                hlsInstance = null;
            }
            let medyaDiv = document.getElementById('medyaKapsayici');
            sahneKutusunuYaz(medyaDiv, '<p style="color: var(--text-muted); font-size: 10px; font-weight:bold;">📺 Canlı Sahne Bekleniyor...</p>');
            sonYuklenenSahneMedyaUrl = null;
            sahneMedyaDongusunuDurdur();
            aktifSahneMedyaIndex = 0;
            sahneMedyaImza = "";
            return;
        }

        urunYapisalVeri(urunObj);
        document.getElementById('aktif_baslik').innerText = `LOT #${urunObj.lot} - ${urunObj.ad}`;
        document.getElementById('tanitimMetni').innerText = baslikTekrariTemizle(urunObj.tanitim_yazisi || "Açıklama girilmemiş.");
        document.getElementById('cornerLotNo').innerText = `LOT #${urunObj.lot}`;
        if (kaynak === "inceleme") {
            aktifUrunMedyalari = [];
        } else {
        aktifSahneUrunId = urunObj.id;
        if (durum !== "Satıldı" && urunObj.durum !== "Satıldı" && durum !== "Pas") {
            sahneKapali = false;
            sahnedekiUrunSatildiMi = false;
            const rozet = document.getElementById('sahneBeklemeRozeti');
            if (rozet) rozet.style.display = 'none';
        }
        aktifHemenAlStatik = parseFloat(urunObj.hemen_al_fiyati || urunObj.hemen_al_fiyat || 0);
        aktifAcilisFiyati = parseFloat(urunObj.fiyat || urunObj.acilis_fiyati || 0);
        digerCanliPey = digerCanliPeyMi(urunObj);
        document.getElementById('cornerAcilisFiyat').innerText = formatFiyat(urunObj.fiyat || 0);
        let aktifPey = parseFloat(peyTutar || urunObj.guncel_fiyat || urunObj.fiyat || 0);
        let dinamikBedel = dinamikHemenAlFiyatiHesapla(aktifPey, aktifHemenAlStatik);
        if (digerCanliPey && !(aktifHemenAlStatik > 0)) dinamikBedel = 0;
        document.getElementById('cornerHemenAlFiyat').innerText = formatFiyat(dinamikBedel);

        if (durum === "Satıldı" || urunObj.durum === "Satıldı") {
            sahnedekiUrunSatildiMi = true;
            satildiDamgasiniGoster(kazananKisi);
            soldBanner.style.display = 'block';
            soldBanner.style.background = 'linear-gradient(90deg, #1b4d3e, #059669, #1b4d3e)';
            soldBanner.innerHTML = `🎉 SATILDI: <span>${escapeHtml(kazananKisi || 'Alıcı')}</span> (${formatFiyat(aktifPey)})<div style="font-size: 8px; font-weight: bold; color: #fef08a; margin-top: 1px;">⏳ Sıradaki parça hazırlanıyor...</div>`;
            document.getElementById('timerStatusTitle').innerText = "🔨 SATILDI";
            if (btnYuzdeOn) btnYuzdeOn.classList.add('btn-disabled-sold');
            if (btnSerbest) btnSerbest.classList.add('btn-disabled-sold');
            if (btnHemenAl) {
                btnHemenAl.classList.add('btn-disabled-sold');
                btnHemenAl.innerText = "🔒 BU ÜRÜN SATILDI";
            }
        } else {
            sahnedekiUrunSatildiMi = false;
            satildiDamgasiniGizle();
            pazarlikPopupKapat();
            soldBanner.style.display = 'none';
            document.getElementById('currentBid').innerText = Math.round(aktifPey).toLocaleString('tr-TR');
            document.getElementById('aktif_kazanan').innerText = kisaIsim(kazananKisi || "Henüz Yok");
            if (btnYuzdeOn) btnYuzdeOn.classList.remove('btn-disabled-sold');
            if (btnSerbest) btnSerbest.classList.remove('btn-disabled-sold');
            if (btnHemenAl) {
                btnHemenAl.classList.remove('btn-disabled-sold');
                btnHemenAl.removeAttribute('data-canli-pey');
                if (digerCanliPey && !(aktifHemenAlStatik > 0)) {
                    btnHemenAl.classList.add('btn-disabled-sold');
                    btnHemenAl.innerText = 'Hemen Al';
                } else {
                    btnHemenAl.innerText = `Hemen Al (${Math.round(dinamikBedel).toLocaleString('tr-TR')} TL)`;
                }
            }
        }
        }

        aktifUrunMedyalari = [];
        const videoUrl = (urunObj.video || "").trim();
        if (videoUrl) aktifUrunMedyalari.push({ tip: 'video', url: videoUrl });
        if (urunObj.fotograflar && Array.isArray(urunObj.fotograflar)) {
            urunObj.fotograflar.forEach(f => {
                const adres = (f || "").trim();
                if (!adres || adres === videoUrl) return;
                aktifUrunMedyalari.push({
                    tip: (isVideoUrl(adres) || videoDosyasiMi(adres)) ? 'video' : 'foto',
                    url: adres
                });
            });
        }
        if (!videoUrl) {
            const sakliVideo = aktifUrunMedyalari.find(m => m.tip === 'video');
            if (sakliVideo) {
                aktifUrunMedyalari = [sakliVideo].concat(
                    aktifUrunMedyalari.filter(m => m !== sakliVideo)
                );
            }
        }
        if (urunObj.canli_yayin_hls) aktifUrunMedyalari.push({ tip: 'hls', url: urunObj.canli_yayin_hls });

        const medyaImza = String(urunObj.id || "") + "|" + aktifUrunMedyalari.map(m => (m.tip || "") + ":" + (m.url || "")).join("||");
        const ayniMedya = medyaImza === sahneMedyaImza && aktifUrunMedyalari.length > 0;
        if (!ayniMedya) {
            sahneMedyaImza = medyaImza;
            aktifSahneMedyaIndex = 0;
            sahneMedyaDongusunuDurdur();
            sonYuklenenSahneMedyaUrl = null;
        }
        if (aktifSahneMedyaIndex >= aktifUrunMedyalari.length) aktifSahneMedyaIndex = 0;

        if (aktifUrunMedyalari.length > 1) {
            thumbsDiv.style.display = 'flex';
            thumbsDiv.innerHTML = aktifUrunMedyalari.map((m, idx) => {
                const sinif = `thumb-item ${idx === aktifSahneMedyaIndex ? 'active' : ''}`;
                const src = sahneMedyaAdresi(m.url);
                if (m.tip === 'hls') {
                    return `<video src="${src}" class="${sinif}" controls playsinline onclick="medyaDegistir(${idx})"></video>`;
                }
                if (m.tip === 'video' || isVideoUrl(src) || isVideoUrl(m.url)) {
                    return `<span class="${sinif}" onclick="medyaDegistir(${idx})" style="display:inline-block;overflow:hidden;padding:0;"><video src="${src}" controls preload="metadata" playsinline style="width:100%; height:100%; object-fit:cover; display:block; pointer-events:none;"></video></span>`;
                }
                return `<img src="${src}" class="${sinif}" alt="" loading="lazy" decoding="async" onclick="medyaDegistir(${idx})">`;
            }).join('');
        } else {
            thumbsDiv.style.display = 'none';
        }

        if (!ayniMedya && aktifUrunMedyalari.length > 0) {
            medyaGoster(aktifUrunMedyalari[aktifSahneMedyaIndex] || aktifUrunMedyalari[0]);
        } else if (!aktifUrunMedyalari.length) {
            if (hlsInstance) {
                hlsInstance.detachMedia();
                hlsInstance.destroy();
                hlsInstance = null;
            }
            let medyaDiv = document.getElementById('medyaKapsayici');
            sahneKutusunuYaz(medyaDiv, '<p style="color: var(--text-muted); font-size: 10px; font-weight:bold;">📷 Görsel Eklenmemiş</p>');
            sonYuklenenSahneMedyaUrl = null;
        }
    }

    let aktifSahneMedyaIndex = 0;
    let sahneMedyaDonguZamanlayici = null;
    let sahneMedyaImza = "";

    function sahneMedyaDongusunuDurdur() {
        if (sahneMedyaDonguZamanlayici) {
            clearTimeout(sahneMedyaDonguZamanlayici);
            sahneMedyaDonguZamanlayici = null;
        }
    }

    function sahneMedyaSonrakineGec() {
        if (!aktifUrunMedyalari || aktifUrunMedyalari.length < 2) return;
        const sonraki = (aktifSahneMedyaIndex + 1) % aktifUrunMedyalari.length;
        medyaDegistir(sonraki, true);
    }

    function sahneMedyaSonrakiniPlanla(medya) {
        sahneMedyaDongusunuDurdur();
        if (!medya || !aktifUrunMedyalari || aktifUrunMedyalari.length < 2) return;
        const videoMu = medya.tip === "video" || medya.tip === "hls" || isVideoUrl(medya.url) || videoDosyasiMi(medya.url);
        if (videoMu) return;
        sahneMedyaDonguZamanlayici = setTimeout(sahneMedyaSonrakineGec, 4000);
    }

    function sahneVideosunuOynat(v, tekMedya) {
        if (!v) return;
        v.loop = !!tekMedya;
        v.muted = false;
        v.playsInline = true;
        const oynat = () => {
            const deneme = v.play();
            if (deneme && deneme.catch) {
                deneme.catch(() => {
                    v.muted = true;
                    v.play().catch(() => {});
                });
            }
        };
        if (!tekMedya) {
            const buIndex = aktifSahneMedyaIndex;
            v.addEventListener("ended", () => {
                if (aktifSahneMedyaIndex !== buIndex) return;
                if (!aktifUrunMedyalari || aktifUrunMedyalari.length < 2) return;
                sahneMedyaSonrakineGec();
            });
        }
        v.addEventListener("canplay", oynat, { once: true });
        oynat();
    }

    function medyaDegistir(index, otomatik) {
        if (!otomatik) playUserClickSound();
        if (!aktifUrunMedyalari[index]) return;
        const onceki = aktifSahneMedyaIndex;
        sahneMedyaDongusunuDurdur();
        aktifSahneMedyaIndex = index;
        document.querySelectorAll("#stageThumbs .thumb-item").forEach((el, i) => {
            el.classList.toggle("active", i === index);
        });
        medyaGoster(aktifUrunMedyalari[index]);
        if (onceki !== index) slaytSunucuEsligi();
    }

    function isVideoUrl(url) {
        const metin = String(url || "").toLowerCase();
        return metin.indexOf(".mp4") !== -1
            || metin.indexOf(".webm") !== -1
            || metin.indexOf(".mov") !== -1
            || metin.indexOf(".m4v") !== -1;
    }

    function videoDosyasiMi(url) {
        if (isVideoUrl(url)) return true;
        return /\.ogg(\?|#|$)/i.test(String(url || "").split("?")[0]);
    }

    function sahneMedyaAdresi(url) {
        const temiz = String(url || "").trim();
        if (/^https?:\/\//i.test(temiz)) return temiz;
        try {
            return encodeURI(temiz);
        } catch (e) {
            return temiz;
        }
    }

    function medyaGoster(medya) {
        if (!medya) return;
        sahneMedyaDongusunuDurdur();
        if (medya.url === sonYuklenenSahneMedyaUrl) {
            sahneMedyaSonrakiniPlanla(medya);
            return;
        }
        sonYuklenenSahneMedyaUrl = medya.url;

        let medyaDiv = document.getElementById('medyaKapsayici');
        const canliVideo = canliKameraVideosunuAyir();

        if (hlsInstance) {
            hlsInstance.detachMedia();
            hlsInstance.destroy();
            hlsInstance = null;
        }

        medyaDiv.innerHTML = "";

        if (medya.tip === 'hls' || (typeof medya.url === 'string' && medya.url.endsWith('.m3u8'))) {
            let v = document.createElement('video');
            v.id = "stageVideo";
            v.autoplay = true;
            v.muted = false;
            v.playsInline = true;
            v.controls = true;
            medyaDiv.appendChild(v);

            if (Hls.isSupported()) {
                hlsInstance = new Hls({ 
                    enableWorker: true, 
                    lowLatencyMode: true,
                    backBufferLength: 30
                });
                hlsInstance.loadSource(medya.url);
                hlsInstance.attachMedia(v);
                hlsInstance.on(Hls.Events.MANIFEST_PARSED, () => v.play().catch(e => {}));
            } else if (v.canPlayType('application/vnd.apple.mpegurl')) {
                v.src = medya.url;
                v.addEventListener('loadedmetadata', () => v.play().catch(e => {}));
            }
            if (aktifUrunMedyalari.length > 1) {
                const buIndex = aktifSahneMedyaIndex;
                v.addEventListener("ended", () => {
                    if (aktifSahneMedyaIndex !== buIndex) return;
                    sahneMedyaSonrakineGec();
                });
            }
        } else if (medya.tip === 'video' || isVideoUrl(medya.url) || videoDosyasiMi(medya.url)) {
            const src = sahneMedyaAdresi(medya.url);
            const tekMedya = aktifUrunMedyalari.length <= 1;
            const sahneKutu = medyaDiv;
            sahneKutu.innerHTML = `<video id="stageVideo" src="${src}" autoplay controls ${tekMedya ? "loop" : ""} playsinline preload="auto" style="width:100%; height:100%; object-fit:contain; display:block; background:#000;"></video>`;
            const v = sahneKutu.querySelector('#stageVideo');
            if (v) { v.load(); sahneVideosunuOynat(v, tekMedya); }
        } else {
            let img = document.createElement('img');
            img.src = sahneMedyaAdresi(medya.url);
            img.alt = "";
            img.style.width = "100%";
            img.style.height = "100%";
            img.style.maxWidth = "100%";
            img.style.maxHeight = "100%";
            img.style.objectFit = "contain";
            img.style.margin = "0 auto";
            const kutu = document.getElementById('medyaKapsayici');
            img.className = (kutu && kutu.classList.contains('tanitim-zoom')) ? '' : 'zoom-genel-plan';
            medyaDiv.appendChild(img);
        }
        canliKameraVideosunuYerlestir(canliVideo);
        if (medyaDiv.classList.contains('kamera-bekliyor')) canliKameraBeklemesiGoster();
        sahneMedyaSonrakiniPlanla(medya);
        digerVitrinKontrolleriniCiz();
    }

    function oturumVarMi() {
        const bellek = window.mevcutKullanici || window.currentUser || null;
        const bellekId = bellek && typeof bellek === 'object' ? bellek.id : bellek;
        const id = localStorage.getItem('kullanici_id')
            || sessionStorage.getItem('kullanici_id')
            || localStorage.getItem('musteri_id')
            || sessionStorage.getItem('musteri_id')
            || localStorage.getItem('halic_antik_id')
            || bellekId;
        const ad = localStorage.getItem('kullanici_adi')
            || sessionStorage.getItem('kullanici_adi')
            || localStorage.getItem('halic_antik_ad')
            || (bellek && bellek.ad_soyad)
            || (bellek && bellek.ad);
        const tel = localStorage.getItem('kullanici_tel')
            || sessionStorage.getItem('kullanici_tel')
            || localStorage.getItem('halic_antik_tel')
            || (bellek && (bellek.telefon || bellek.tel));
        const sayi = parseInt(id || '', 10);
        if (sayi) kullaniciId = sayi;
        if (ad && ad !== 'null' && ad !== 'undefined') kullaniciAdi = String(ad).replace(/^\[.*?\]\s*/, '').trim();
        if (tel) kullaniciTel = tel;
        if (sayi || bellek) {
            const bayrak = localStorage.getItem('halic_antik_dogrulandi') === '1'
                || sessionStorage.getItem('halic_antik_dogrulandi') === '1';
            kullaniciDogrulandi = bayrak;
            window.mevcutKullanici = window.mevcutKullanici || { id: sayi || id, ad_soyad: kullaniciAdi, telefon: kullaniciTel };
            window.currentUser = window.currentUser || window.mevcutKullanici;
            return kullaniciDogrulandi;
        }
        return false;
    }

    function kullaniciGirisKontrol() {
        if (!oturumVarMi()) {
            if (kullaniciId && localStorage.getItem('halic_otp_bekliyor') === '1') {
                dogrulamaPenceresiniAc();
                return false;
            }
            document.getElementById('authRegisterModal').style.display = 'flex';
            return false;
        }
        return true;
    }

    function onOdemeYanitiMi(d) {
        if (!d || !d.on_odeme_gerekli) return false;
        alert(d.mesaj);
        openPosModalDirect();
        return true;
    }

    function dogrulamaPenceresiniAc() {
        const satir = document.getElementById('testKodSatiri');
        if (satir) satir.textContent = 'E-postanıza gelen 6 haneli doğrulama kodunu girin.';
        const kutu = document.getElementById('dogrulamaModal');
        if (kutu) kutu.style.display = 'flex';
    }

    function dogrulamaKontrol() {
        return kullaniciGirisKontrol();
    }

    function dogrulamayiGonder() {
        const kod = (document.getElementById('dogrulamaKodu').value || '').trim();
        fetch('/dogrulama-tamamla', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({ musteri_id: kullaniciId, kod: kod, cihaz_kodu: cihazKimligi() })
        }).then(r => r.json()).then(d => {
            if (d.ban) { banEkrani(d.mesaj); return; }
            if (!d.success) {
                alert(d.mesaj || 'Doğrulama kodu hatalı.');
                return;
            }
            const kisi = d.user || {};
            const kayitId = kisi.id || d.musteri_id || kullaniciId;
            const kayitAd = kisi.ad_soyad || kisi.ad || kullaniciAdi || document.getElementById('k_ad').value.trim();
            const kayitTel = kisi.telefon || kisi.tel || kullaniciTel || document.getElementById('k_tel').value.trim();
            const kayitMail = kisi.email || kisi.mail || document.getElementById('k_mail').value.trim();
            localStorage.setItem('kullanici_id', kayitId);
            localStorage.setItem('musteri_id', kayitId);
            localStorage.setItem('kullanici_adi', kayitAd);
            localStorage.setItem('kullanici_tel', kayitTel);
            localStorage.setItem('giris_yapildi', 'true');
            localStorage.setItem('halic_antik_ad', kayitAd);
            localStorage.setItem('halic_antik_tel', kayitTel);
            localStorage.setItem('halic_antik_mail', kayitMail);
            localStorage.setItem('halic_antik_id', kayitId);
            localStorage.setItem('halic_antik_dogrulandi', '1');
            localStorage.removeItem('halic_otp_bekliyor');
            sessionStorage.setItem('halic_antik_dogrulandi', '1');
            kullaniciId = parseInt(kayitId, 10) || null;
            kullaniciAdi = kayitAd;
            kullaniciTel = kayitTel;
            kullaniciDogrulandi = true;
            closeModal('dogrulamaModal');
            alert(d.mesaj || 'Doğrulama tamamlandı.');
            window.location.reload();
        }).catch(function () { alert('Doğrulama sunucusuna ulaşılamadı.'); });
    }

    function minimumPeyTabani(mevcutFiyat) {
        const fiyat = Number(mevcutFiyat) || 0;
        if (fiyat <= 0) return 1;
        const taban = Math.ceil(fiyat * 1.10);
        return Math.max(taban, Math.floor(fiyat) + 1);
    }

    function asgariArtisHesapla(mevcutFiyat) {
        const fiyat = Number(mevcutFiyat) || 0;
        if (fiyat <= 0) return 1;
        return minimumPeyTabani(fiyat) - fiyat;
    }

    function gecersizPeyUyarisi(gereken) {
        return "Geçersiz Teklif! En az %10 artışla minimum " + Math.round(gereken).toLocaleString('tr-TR') + " TL verebilirsiniz.";
    }

    function digerHizliAdimlar() {
        const hemen = Number(aktifHemenAlStatik) || 0;
        const acilis = Number(aktifAcilisFiyati) || 0;
        const baz = hemen > 0 ? hemen : acilis;
        const adim2 = Math.max(1, Math.round(baz * 0.10));
        const adim1 = Math.max(1, Math.round(adim2 / 2));
        return { adim1: adim1, adim2: adim2 };
    }

    function digerVitrinKontrolleriniCiz() {
        const satir = document.getElementById('peyButonSatiri');
        const b1 = document.getElementById('btnDigerAdim1');
        const b2 = document.getElementById('btnDigerAdim2');
        const dinle = document.getElementById('btnUrunuDinle');
        const kart = document.getElementById('digerDinleKart');
        const canli = aktifDukkan === 'diger' && digerCanliPey && !!aktifSahneUrunId && !sahnedekiUrunSatildiMi && !sahneKapali;
        const adim = canli ? digerHizliAdimlar() : null;
        [b1, b2].forEach(function (btn, index) {
            if (!btn) return;
            btn.hidden = !adim;
            btn.classList.toggle('acik', !!adim);
            if (adim) btn.textContent = '+' + (index === 0 ? adim.adim1 : adim.adim2) + ' TL';
        });
        if (satir) satir.classList.toggle('diger-hizli', !!adim);
        const dinlet = canli && String(digerSecere || '').trim().length > 0;
        if (dinle) {
            dinle.hidden = !dinlet;
            dinle.classList.toggle('acik', dinlet);
        }
        if (!dinlet && kart) kart.hidden = true;
    }

    function digerHizliPey(hangisi) {
        playUserClickSound();
        if (aktifDukkan !== 'diger' || !digerCanliPey || !kullaniciGirisKontrol() || sahnedekiUrunSatildiMi || !aktifSahneUrunId) return;
        const adim = digerHizliAdimlar();
        const artis = hangisi === 2 ? adim.adim2 : adim.adim1;
        peyGonder((Number(sonGorulenPey) || 0) + artis);
    }

    function digerSecereyiDinle() {
        playUserClickSound();
        const yazi = String(digerSecere || '').trim();
        if (aktifDukkan !== 'diger' || digerSpikerSessiz || !digerCanliPey || !yazi) return;
        const kart = document.getElementById('digerDinleKart');
        const metin = document.getElementById('digerDinleMetin');
        if (metin) metin.textContent = yazi;
        if (kart) kart.hidden = false;
        fetch('/api/tts', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ text: yazi })
        }).then(function (r) {
            if (!r.ok) throw new Error('tts');
            return r.blob();
        }).then(function (blob) {
            if (!blob || !blob.size) throw new Error('bos');
            if (digerSpikerSessiz || aktifDukkan !== "diger") return;
            const ses = new Audio(URL.createObjectURL(blob));
            digerSecereSesi = ses;
            ses.setAttribute('playsinline', '');
            ses.play().catch(function () {});
        }).catch(function () {});
    }

    socket.on('diger_canli_sahne', function (data) {
        if (!data || aktifDukkan !== 'diger') return;
        if (data.canli_yayin === false) digerSecere = '';
        else if (typeof data.secere === 'string') digerSecere = data.secere;
        if (data.ad || data.urun_adi) {
            const baslik = document.getElementById('aktif_baslik');
            if (baslik && aktifSahneUrunId) baslik.innerText = 'LOT #' + (data.lot || '') + ' - ' + (data.ad || data.urun_adi);
        }
        if (!digerSecere) {
            const kart = document.getElementById('digerDinleKart');
            if (kart) kart.hidden = true;
        }
        digerVitrinKontrolleriniCiz();
    });

    function azSonraKacis(deger) {
        return String(deger == null ? "" : deger)
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;");
    }

    function azSonraSahneyiCiz(liste) {
        const kutu = document.getElementById("azSonraSahne");
        const satirlarKutusu = document.getElementById("azSonraSahneListe");
        if (!kutu || !satirlarKutusu) return;
        const satirlar = (aktifDukkan === "diger" && Array.isArray(liste)) ? liste.slice(0, 5) : [];
        if (!satirlar.length) {
            kutu.hidden = true;
            satirlarKutusu.innerHTML = "";
            return;
        }
        satirlarKutusu.innerHTML = satirlar.map(function (satir) {
            const fiyat = Math.round(Number(satir.baslangic_fiyati) || 0).toLocaleString("tr-TR") + " TL";
            const gorsel = satir.gorsel
                ? '<img src="' + azSonraKacis(satir.gorsel) + '" alt="">'
                : "";
            return '<div class="az-sonra-kart">' + gorsel
                + '<div style="min-width:0;">'
                + '<div class="az-sonra-ad">' + azSonraKacis(satir.baslik || "Ürün") + '</div>'
                + '<div class="az-sonra-fiyat">' + azSonraKacis(fiyat) + '</div>'
                + '</div></div>';
        }).join("");
        kutu.hidden = false;
    }

    function azSonraSahneyiGetir() {
        if (aktifDukkan !== "diger") {
            azSonraSahneyiCiz([]);
            return;
        }
        fetch("/api/diger/sahne-kuyrugu?t=" + Date.now(), { cache: "no-store" })
            .then(function (r) { return r.json(); })
            .then(function (data) {
                if (aktifDukkan !== "diger") return;
                azSonraSahneyiCiz((data && data.siradaki_urunler) || []);
            })
            .catch(function () {});
    }

    socket.on("sahne_kuyrugu_guncellendi", function (data) {
        if (!data || (data.dukkan && data.dukkan !== "diger") || aktifDukkan !== "diger") {
            if (aktifDukkan !== "diger") azSonraSahneyiCiz([]);
            return;
        }
        azSonraSahneyiCiz(data.siradaki_urunler || []);
    });

    function yuzdeOnPeyVer() {
        playUserClickSound();
        if (!kullaniciGirisKontrol() || sahnedekiUrunSatildiMi || !aktifSahneUrunId) return;
        
        let current = sonGorulenPey || 0;
        if (digerCanliPey) {
            const taban = current > 0 ? current : (aktifAcilisFiyati || 0);
            peyGonder(taban > 0 ? minimumPeyTabani(taban) : 10);
            return;
        }
        peyGonder(minimumPeyTabani(current));
    }

    function serbestPeyVer() {
        playUserClickSound();
        if (!kullaniciGirisKontrol() || sahnedekiUrunSatildiMi || !aktifSahneUrunId) return;
        
        let current = sonGorulenPey || 0;
        let minKabulFiyat = serbestArtis
            ? Math.max(current + 1, aktifAcilisFiyati || 0)
            : current + asgariArtisHesapla(current);
        if (digerCanliPey) {
            const taban = current > 0 ? current : (aktifAcilisFiyati || 0);
            minKabulFiyat = taban + digerHizliAdimlar().adim1;
        }
        
        let miktar = prompt(`Mevcut Fiyat: ${current.toLocaleString('tr-TR')} TL\nMinimum Teklif: ${minKabulFiyat.toLocaleString('tr-TR')} TL\n\nTeklifinizi yazın (TL):`);
        if (!miktar) return;
        
        let tutar = parseFloat(miktar.replace(/\./g, '').replace(/,/g, '.'));
        if (digerCanliPey) {
            if (isNaN(tutar) || tutar < minKabulFiyat) {
                alert(gecersizPeyUyarisi(minKabulFiyat));
                return;
            }
            fahisPeyKontrol(tutar, function () { peyGonder(tutar); });
            return;
        }
        if (isNaN(tutar)) {
            alert(serbestArtis ? "Geçerli bir tutar yazın." : gecersizPeyUyarisi(minKabulFiyat));
            return;
        }
        if (serbestArtis && aktifAcilisFiyati > 0 && tutar < aktifAcilisFiyati) {
            alert("Teklif açılış fiyatının (" + Math.round(aktifAcilisFiyati).toLocaleString('tr-TR') + " TL) altına inemez.");
            return;
        }
        if (current > 0 && tutar < minKabulFiyat) {
            alert(serbestArtis
                ? "Teklif en az " + Math.round(minKabulFiyat).toLocaleString('tr-TR') + " TL olmalıdır."
                : gecersizPeyUyarisi(minKabulFiyat));
            return;
        }

        fahisPeyKontrol(tutar, function () { peyGonder(tutar); });
    }

    let fahisOnayKuyrugu = null;

    function fahisPeyKontrol(tutar, onaylaninca) {
        const current = Number(sonGorulenPey) || 0;
        const acilis = Number(aktifAcilisFiyati) || 0;
        const hemen = Number(aktifHemenAlStatik) || 0;
        const ucKatAsildi = (current > 0 && tutar > current * 3) || (acilis > 0 && tutar > acilis * 3);
        const hemenAsildi = hemen > 0 && tutar > hemen * 1.5;
        if (!ucKatAsildi && !hemenAsildi) {
            onaylaninca();
            return;
        }
        const yazi = document.getElementById("fahisPeyMetni");
        const tutarYazi = Math.round(tutar).toLocaleString("tr-TR");
        if (yazi) {
            yazi.textContent = "⚠️ Dikkat: Yüksek Teklif! " + tutarYazi + " TL teklif vermek üzeresiniz. Sehven fazla sıfır basmış olabilir misiniz? Teklifinizi onaylıyor musunuz?";
        }
        fahisOnayKuyrugu = onaylaninca;
        const modal = document.getElementById("fahisPeyModal");
        if (modal) modal.style.display = "flex";
    }

    function fahisPeyKapat(onay) {
        const modal = document.getElementById("fahisPeyModal");
        if (modal) modal.style.display = "none";
        const devam = fahisOnayKuyrugu;
        fahisOnayKuyrugu = null;
        if (onay && typeof devam === "function") devam();
    }

    function _peyButonKilidiAyarla(kilitli) {
        ['btnPeyArtir', 'btnSerbestPey', 'btnHemenAl'].forEach(function (id) {
            const el = document.getElementById(id);
            if (el) el.disabled = !!kilitli;
        });
        document.querySelectorAll('.btn-pey-hizli, button[onclick*="otomatikArtir"], button[onclick*="serbestPeyVer"]').forEach(function (el) {
            el.disabled = !!kilitli;
        });
    }

    function peyGonder(miktar) {
        if (!dogrulamaKontrol()) return;
        if (peyGonderiliyorMu) return;
        peyGonderiliyorMu = true;
        _peyButonKilidiAyarla(true);
        const controller = (typeof AbortController !== 'undefined') ? new AbortController() : null;
        const zamanAsimi = controller ? setTimeout(function () { controller.abort(); }, 12000) : null;
        let hataOldu = false;
        showToast("✓ Peyiniz alındı, mezat sunucusu anons ediyor...");
        fetch('/pey-ver', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            signal: controller ? controller.signal : undefined,
            body: JSON.stringify({ 
                dukkan: aktifDukkan,
                urun_id: aktifSahneUrunId, 
                musteri_id: kullaniciId,
                kullanici_id: kullaniciId,
                musteri_adi: kullaniciAdi,
                telefon: kullaniciTel,
                cihaz_kodu: cihazKimligi(),
                miktar: miktar,
                platform: 'Web',
                islem: 'pey' 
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
            if (!d.success && d.dogrulama_gerekli) {
                kullaniciDogrulandi = false;
                localStorage.setItem('halic_antik_dogrulandi', '0');
                alert(d.mesaj);
                dogrulamaPenceresiniAc();
                return;
            }
            if(!d.success) {
                hataOldu = true;
                if (d.ban) banEkrani(d.mesaj);
                else if (d.kayit_gerekli || d.dogrulama_gerekli) kayitUyarisiAc();
                else alert(d.mesaj || "Pey verilemedi!");
            }
        }).catch(err => {
            hataOldu = true;
            if (err && err.name === 'AbortError') {
                alert("Sunucu yanıt süresi doldu (zaman aşımı). Lütfen tekrar deneyin.");
            } else {
                alert((err && err.message) || "Bağlantı hatası: Pey gönderilemedi.");
            }
        }).finally(() => {
            if (zamanAsimi) clearTimeout(zamanAsimi);
            if (hataOldu) {
                peyGonderiliyorMu = false;
                _peyButonKilidiAyarla(false);
            } else {
                setTimeout(() => {
                    peyGonderiliyorMu = false;
                    _peyButonKilidiAyarla(false);
                }, 600);
            }
        });
    }

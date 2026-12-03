    let ozelSohbetOda = '';

    function ozelSohbetDurumYaz(metin) {
        const el = document.getElementById('ozelSohbetDurum');
        if (el) el.textContent = metin || '';
    }

    function ozelSohbetAc() {
        playUserClickSound();
        ozelSohbetOda = '';
        const pencere = document.getElementById('ozelSohbetPencere');
        const liste = document.getElementById('ozelSohbetListe');
        const baslik = document.getElementById('ozelSohbetBaslik');
        if (pencere) pencere.hidden = true;
        if (liste) {
            liste.hidden = false;
            liste.innerHTML = '<p style="color:#cbd5e1;">İzleyiciler yükleniyor...</p>';
        }
        if (baslik) baslik.textContent = '💬 Sahnedeki izleyiciler';
        document.getElementById('ozelSohbetModal').style.display = 'flex';
        socket.emit('ozel_sohbet_liste', { dukkan: aktifDukkan });
        ozelSohbetDurumYaz('Bu sahnedeki çevrimiçi izleyiciler.');
    }

    function ozelSohbetKapat() {
        playUserClickSound();
        const kutu = document.getElementById('ozelSohbetModal');
        if (kutu) kutu.style.display = 'none';
        menuGeriGetir();
    }

    (function ozelSohbetSurukleKur() {
        const tutamac = document.getElementById('ozelSohbetBaslikSatiri');
        const kutu = document.getElementById('ozelSohbetKutu');
        if (!tutamac || !kutu) return;
        let surukleniyor = false;
        let farkX = 0;
        let farkY = 0;
        tutamac.addEventListener('pointerdown', function (e) {
            if (e.target.closest('button')) return;
            surukleniyor = true;
            const olcu = kutu.getBoundingClientRect();
            farkX = e.clientX - olcu.left;
            farkY = e.clientY - olcu.top;
            kutu.style.position = 'fixed';
            kutu.style.left = olcu.left + 'px';
            kutu.style.top = olcu.top + 'px';
            kutu.style.bottom = 'auto';
            kutu.style.right = 'auto';
            kutu.style.margin = '0';
            kutu.style.transform = 'none';
            try { tutamac.setPointerCapture(e.pointerId); } catch (err) {}
            e.preventDefault();
        });
        tutamac.addEventListener('pointermove', function (e) {
            if (!surukleniyor) return;
            const genislik = kutu.offsetWidth;
            const yukseklik = kutu.offsetHeight;
            const x = Math.max(0, Math.min(window.innerWidth - genislik, e.clientX - farkX));
            const y = Math.max(0, Math.min(window.innerHeight - yukseklik, e.clientY - farkY));
            kutu.style.left = x + 'px';
            kutu.style.top = y + 'px';
        });
        function suruklemeyiBitir() { surukleniyor = false; }
        tutamac.addEventListener('pointerup', suruklemeyiBitir);
        tutamac.addEventListener('pointercancel', suruklemeyiBitir);
    })();

    function ozelSohbetDavet(sid) {
        socket.emit('ozel_sohbet_davet', { hedef_sid: sid });
    }

    function ozelSohbetYanit(davetId, kabul) {
        socket.emit('ozel_sohbet_yanit', { davet_id: davetId, kabul: !!kabul });
        if (!kabul) ozelSohbetDurumYaz('Davet reddedildi.');
    }

    function ozelSohbetGonder() {
        const girdi = document.getElementById('ozelSohbetGirdi');
        const metin = ((girdi && girdi.value) || '').trim();
        if (!metin || !ozelSohbetOda) return;
        socket.emit('ozel_sohbet_mesaj', { oda_id: ozelSohbetOda, metin: metin });
        girdi.value = '';
    }

    function ozelSohbetSatir(ad, metin, benim) {
        const akis = document.getElementById('ozelSohbetAkis');
        if (!akis) return;
        const satir = document.createElement('div');
        satir.style.margin = '0 0 6px';
        satir.style.textAlign = benim ? 'right' : 'left';
        satir.innerHTML = '<b>' + escapeHtml(ad || '') + ':</b> ' + escapeHtml(metin || '');
        akis.appendChild(satir);
        akis.scrollTop = akis.scrollHeight;
    }

    socket.on('ozel_sohbet_liste', function (data) {
        const liste = document.getElementById('ozelSohbetListe');
        if (!liste || ozelSohbetOda) return;
        const kisiler = (data && data.izleyiciler) || [];
        liste.innerHTML = '';
        if (!kisiler.length) {
            liste.innerHTML = '<p style="color:#cbd5e1;">Bu sahnede başka çevrimiçi izleyici yok.</p>';
            return;
        }
        kisiler.forEach(function (kisi) {
            const satir = document.createElement('div');
            satir.style.cssText = 'display:flex; justify-content:space-between; gap:8px; align-items:center; padding:8px 0; border-bottom:1px solid #334155;';
            const ad = document.createElement('span');
            ad.textContent = kisi.ad || 'İzleyici';
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'btn-bid btn-action-blue';
            btn.style.width = 'auto';
            btn.style.padding = '6px 10px';
            btn.textContent = 'Davet et';
            btn.onclick = function () { ozelSohbetDavet(kisi.sid); };
            satir.appendChild(ad);
            satir.appendChild(btn);
            liste.appendChild(satir);
        });
    });

    socket.on('ozel_sohbet_davet', function (data) {
        if (!data) return;
        const modal = document.getElementById('ozelSohbetModal');
        const liste = document.getElementById('ozelSohbetListe');
        if (modal) modal.style.display = 'flex';
        if (liste) liste.hidden = false;
        ozelSohbetDurumYaz((data.ad || 'Bir izleyici') + ' özel sohbet daveti gönderdi.');
        const kutu = document.createElement('div');
        kutu.style.marginTop = '8px';
        const yazi = document.createElement('p');
        yazi.textContent = (data.ad || 'Bir izleyici') + ' sizinle konuşmak istiyor.';
        const kabul = document.createElement('button');
        kabul.type = 'button';
        kabul.className = 'btn-bid btn-action-green';
        kabul.textContent = 'Kabul et';
        kabul.onclick = function () { ozelSohbetYanit(data.davet_id, true); kutu.remove(); };
        const ret = document.createElement('button');
        ret.type = 'button';
        ret.className = 'btn-bid';
        ret.style.background = '#475569';
        ret.style.color = '#fff';
        ret.textContent = 'Reddet';
        ret.onclick = function () { ozelSohbetYanit(data.davet_id, false); kutu.remove(); };
        kutu.appendChild(yazi);
        kutu.appendChild(kabul);
        kutu.appendChild(ret);
        if (liste) liste.prepend(kutu);
    });

    socket.on('ozel_sohbet_acildi', function (data) {
        ozelSohbetOda = (data && data.oda_id) || '';
        const liste = document.getElementById('ozelSohbetListe');
        const pencere = document.getElementById('ozelSohbetPencere');
        const akis = document.getElementById('ozelSohbetAkis');
        const baslik = document.getElementById('ozelSohbetBaslik');
        if (liste) liste.hidden = true;
        if (pencere) pencere.hidden = false;
        if (akis) akis.innerHTML = '';
        if (baslik) baslik.textContent = '💬 ' + ((data && data.karsi_ad) || 'Özel sohbet');
        const modal = document.getElementById('ozelSohbetModal');
        if (modal) modal.style.display = 'flex';
        ozelSohbetDurumYaz('Özel sohbet açıldı.');
    });

    socket.on('ozel_sohbet_mesaj', function (data) {
        if (!data || data.oda_id !== ozelSohbetOda) return;
        ozelSohbetSatir(data.ad, data.metin, !!data.benim);
    });

    socket.on('ozel_sohbet_bilgi', function (data) {
        ozelSohbetDurumYaz((data && data.mesaj) || '');
    });

    socket.on('ozel_sohbet_hata', function (data) {
        ozelSohbetDurumYaz((data && data.mesaj) || 'Sohbet iletilemedi.');
    });

    socket.on('ozel_sohbet_kapandi', function (data) {
        if (data && data.oda_id && ozelSohbetOda && data.oda_id !== ozelSohbetOda) return;
        ozelSohbetOda = '';
        ozelSohbetDurumYaz((data && data.mesaj) || 'Sohbet kapandı.');
    });

    var ytApiEtiketiEklendi = false;
    var muzikBekleyenIslem = null;

    function youtubeMuzikApiYukle() {
        if (ytAudioPlayer || ytApiEtiketiEklendi) return;
        if (window.YT && window.YT.Player) {
            ytApiEtiketiEklendi = true;
            onYouTubeIframeAPIReady();
            return;
        }
        ytApiEtiketiEklendi = true;
        var tag = document.createElement('script');
        tag.src = "https://www.youtube.com/iframe_api";
        var firstScriptTag = document.getElementsByTagName('script')[0];
        firstScriptTag.parentNode.insertBefore(tag, firstScriptTag);
    }

    var ytAudioPlayer = null;
    var muzikCaliyorMu = false;
    var muzikIstasyonlari = {
        nostalji: { id: "j12l7mQANFU", tur: "video", ad: "Nostalji / Taş Plak" },
        tsm: { id: "j12l7mQANFU", tur: "video", ad: "Türk Sanat Müziği" },
        akustik: { id: "j12l7mQANFU", tur: "video", ad: "Akustik / Enstrümantal" },
        fon: { id: "j12l7mQANFU", tur: "video", ad: "Dinlendirici / Fon" }
    };

    function muzikTercihiniSakla() {
        window.izleyiciMuzikKapali = !izleyiciMuzikAcik;
        try {
            localStorage.setItem("halicMuzikTercih", JSON.stringify({
                acik: izleyiciMuzikAcik,
                ses: izleyiciMuzikSes,
                kategori: izleyiciMuzikKategori
            }));
        } catch (e) {}
    }

    function muzikArayuzunuGuncelle() {
        document.querySelectorAll(".muzik-kat").forEach(function (btn) {
            btn.classList.toggle("secili", btn.getAttribute("data-muzik-kategori") === izleyiciMuzikKategori);
        });
        var kaydirac = document.getElementById("muzikSesKaydirac");
        var yuzde = document.getElementById("muzikSesYuzde");
        if (kaydirac) kaydirac.value = String(Math.round(izleyiciMuzikSes));
        if (yuzde) yuzde.textContent = String(Math.round(izleyiciMuzikSes));
        var acKapa = document.getElementById("muzikAcKapaBtn");
        if (acKapa) acKapa.textContent = izleyiciMuzikAcik ? "Müziği Kapat" : "Müziği Aç";
        var btn = document.getElementById("btnCanliMuzikToggle");
        if (btn) btn.classList.toggle("muzik-aktif", !!izleyiciMuzikAcik);
    }

    function muzikMenusuAcKapa(olay) {
        if (olay) olay.stopPropagation();
        playUserClickSound();
        youtubeMuzikApiYukle();
        var menu = document.getElementById("muzikMenu");
        var btn = document.getElementById("btnCanliMuzikToggle");
        if (!menu) return;
        menu.hidden = !menu.hidden;
        if (btn) btn.setAttribute("aria-expanded", menu.hidden ? "false" : "true");
    }

    function muzikCercevesiniHazirla() {
        if (!ytAudioPlayer || typeof ytAudioPlayer.getIframe !== "function") return null;
        try {
            var cerceve = ytAudioPlayer.getIframe();
            if (!cerceve) return null;
            cerceve.setAttribute("allow", "autoplay; encrypted-media; picture-in-picture");
            cerceve.setAttribute("playsinline", "1");
            cerceve.setAttribute("referrerpolicy", "strict-origin-when-cross-origin");
            return cerceve;
        } catch (e) {
            return null;
        }
    }

    function muzikKullaniciOynat() {
        if (!ytAudioPlayer || typeof ytAudioPlayer.playVideo !== "function") return;
        var cerceve = muzikCercevesiniHazirla();
        try { if (typeof ytAudioPlayer.unMute === "function") ytAudioPlayer.unMute(); } catch (e) {}
        try { ytAudioPlayer.playVideo(); } catch (e) {}
        if (!cerceve || !cerceve.contentWindow) return;
        try {
            cerceve.contentWindow.postMessage('{"event":"command","func":"unMute","args":""}', "*");
            cerceve.contentWindow.postMessage('{"event":"command","func":"playVideo","args":""}', "*");
        } catch (e) {}
    }

    function muzikAyniKaynaktaMi(kaynak) {
        if (!kaynak || !ytAudioPlayer) return false;
        try {
            if (kaynak.tur === "playlist") {
                var liste = typeof ytAudioPlayer.getPlaylist === "function" ? ytAudioPlayer.getPlaylist() : null;
                return !!(liste && liste.length && liste.indexOf(kaynak.id) >= 0);
            }
            var data = typeof ytAudioPlayer.getVideoData === "function" ? ytAudioPlayer.getVideoData() : null;
            return !!(data && data.video_id === kaynak.id);
        } catch (e) {
            return false;
        }
    }

    function muzikKaynaginiYukle(cal) {
        var kaynak = muzikIstasyonlari[izleyiciMuzikKategori] || muzikIstasyonlari.nostalji;
        if (!ytAudioPlayer || !kaynak || !kaynak.id) return;
        var playlist = kaynak.tur === "playlist";
        var ayni = muzikAyniKaynaktaMi(kaynak);
        try {
            if (ayni && cal) {
                muzikKullaniciOynat();
            } else if (playlist) {
                var paket = { listType: "playlist", list: kaynak.id, index: 0 };
                if (cal && typeof ytAudioPlayer.loadPlaylist === "function") ytAudioPlayer.loadPlaylist(paket);
                else if (typeof ytAudioPlayer.cuePlaylist === "function") ytAudioPlayer.cuePlaylist(paket);
                if (cal) muzikKullaniciOynat();
            } else if (cal && typeof ytAudioPlayer.loadVideoById === "function") {
                ytAudioPlayer.loadVideoById(kaynak.id);
                muzikKullaniciOynat();
            } else if (typeof ytAudioPlayer.cueVideoById === "function") {
                ytAudioPlayer.cueVideoById(kaynak.id);
            }
        } catch (e) {}
        if (!muzikKisitli) {
            muzikSimdi = MUZIK_TAVAN;
            muzikHedef = MUZIK_TAVAN;
        }
        muzikSeviyeYaz(muzikKisitli ? MUZIK_KISIK : MUZIK_TAVAN);
    }

    function muzikKategoriSec(kod) {
        playUserClickSound();
        if (!muzikIstasyonlari[kod]) return;
        if (!ytAudioPlayer || typeof ytAudioPlayer.playVideo !== "function") {
            muzikBekleyenIslem = function () { muzikKategoriUygula(kod); };
            youtubeMuzikApiYukle();
            return;
        }
        muzikKategoriUygula(kod);
    }

    function muzikKategoriUygula(kod) {
        if (!muzikIstasyonlari[kod]) return;
        izleyiciMuzikKategori = kod;
        izleyiciMuzikAcik = true;
        window.izleyiciMuzikKapali = false;
        muzikTercihiniSakla();
        muzikArayuzunuGuncelle();
        muzikKaynaginiYukle(true);
    }

    function muzikSesKaydir(deger) {
        izleyiciMuzikSes = Math.max(0, Math.min(100, Number(deger) || 0));
        muzikTercihiniSakla();
        var yuzde = document.getElementById("muzikSesYuzde");
        if (yuzde) yuzde.textContent = String(Math.round(izleyiciMuzikSes));
        muzikSeviyeYaz(muzikSimdi);
    }

    function izleyiciMuzikKilittenSonra() {
        if (!izleyiciMuzikAcik || muzikCaliyorMu) return;
        if (!ytAudioPlayer || typeof ytAudioPlayer.playVideo !== "function") return;
        var durum = -1;
        try { durum = ytAudioPlayer.getPlayerState(); } catch (e) { return; }
        if (durum === YT.PlayerState.PLAYING || durum === YT.PlayerState.BUFFERING) return;
        var kaynak = muzikIstasyonlari[izleyiciMuzikKategori] || muzikIstasyonlari.nostalji;
        if (durum === YT.PlayerState.PAUSED || durum === YT.PlayerState.CUED || (durum === YT.PlayerState.UNSTARTED && muzikAyniKaynaktaMi(kaynak))) {
            muzikKullaniciOynat();
            return;
        }
        muzikKaynaginiYukle(true);
    }

    function muzikIstasyonlariniIsle(gelen) {
        if (!gelen || typeof gelen !== "object") return;
        var onceki = (muzikIstasyonlari[izleyiciMuzikKategori] || {}).id;
        ["nostalji", "tsm", "akustik", "fon"].forEach(function (kod) {
            var kayit = gelen[kod];
            if (!kayit || !kayit.id) return;
            muzikIstasyonlari[kod] = {
                id: String(kayit.id),
                tur: kayit.tur === "playlist" ? "playlist" : "video",
                ad: kayit.ad || muzikIstasyonlari[kod].ad
            };
        });
        var sonraki = (muzikIstasyonlari[izleyiciMuzikKategori] || {}).id;
        if (izleyiciMuzikAcik && onceki !== sonraki) muzikKaynaginiYukle(true);
    }

    function onYouTubeIframeAPIReady() {
        var baslangic = (muzikIstasyonlari[izleyiciMuzikKategori] || muzikIstasyonlari.nostalji).id || "j12l7mQANFU";
        var oynaticiAyar = { autoplay: 0, controls: 0, disablekb: 1, fs: 0, playsinline: 1, rel: 0 };
        if (window.location.protocol === "http:" || window.location.protocol === "https:") {
            oynaticiAyar.origin = window.location.origin;
        }
        ytAudioPlayer = new YT.Player('ytBackgroundAudioPlayer', {
            height: '160',
            width: '160',
            videoId: baslangic,
            playerVars: oynaticiAyar,
            events: {
                'onReady': function () {
                    muzikCercevesiniHazirla();
                    muzikArayuzunuGuncelle();
                    muzikSeviyeYaz(MUZIK_TAVAN);
                    if (muzikBekleyenIslem) {
                        var islem = muzikBekleyenIslem;
                        muzikBekleyenIslem = null;
                        islem();
                        return;
                    }
                    if (izleyiciMuzikAcik) muzikKaynaginiYukle(true);
                },
                'onStateChange': onYtAudioStateChange
            }
        });
    }

    function onYtAudioStateChange(event) {
        var btn = document.getElementById('btnCanliMuzikToggle');
        if (event.data === YT.PlayerState.PLAYING && window.izleyiciMuzikKapali) {
            try { ytAudioPlayer.pauseVideo(); } catch (e) {}
            return;
        }
        if (event.data === YT.PlayerState.PLAYING) {
            muzikCaliyorMu = true;
            if (!muzikKisitli) {
                muzikSimdi = MUZIK_TAVAN;
                muzikHedef = MUZIK_TAVAN;
                muzikSeviyeYaz(MUZIK_TAVAN);
            }
        } else if (event.data === YT.PlayerState.PAUSED || event.data === YT.PlayerState.ENDED || event.data === YT.PlayerState.CUED) {
            muzikCaliyorMu = false;
        }
        if (btn) btn.classList.toggle("muzik-aktif", !!izleyiciMuzikAcik);
        var acKapa = document.getElementById("muzikAcKapaBtn");
        if (acKapa) acKapa.textContent = izleyiciMuzikAcik ? "Müziği Kapat" : "Müziği Aç";
    }

    function canliMuzikAcKapa() {
        playUserClickSound();
        if (!ytAudioPlayer || typeof ytAudioPlayer.playVideo !== 'function') {
            muzikBekleyenIslem = canliMuzikDurumunuUygula;
            youtubeMuzikApiYukle();
            return;
        }
        canliMuzikDurumunuUygula();
    }

    function canliMuzikDurumunuUygula() {
        if (!ytAudioPlayer || typeof ytAudioPlayer.playVideo !== 'function') return;
        if (izleyiciMuzikAcik) {
            izleyiciMuzikAcik = false;
            window.izleyiciMuzikKapali = true;
            muzikTercihiniSakla();
            ytAudioPlayer.pauseVideo();
            muzikSeviyeYaz(muzikKisitli ? MUZIK_KISIK : muzikSimdi);
        } else {
            izleyiciMuzikAcik = true;
            window.izleyiciMuzikKapali = false;
            muzikTercihiniSakla();
            muzikKaynaginiYukle(true);
        }
        muzikArayuzunuGuncelle();
    }

    document.addEventListener("click", function (e) {
        var menu = document.getElementById("muzikMenu");
        var btn = document.getElementById("btnCanliMuzikToggle");
        if (!menu || menu.hidden) return;
        if (menu.contains(e.target) || (btn && btn.contains(e.target))) return;
        menu.hidden = true;
        if (btn) btn.setAttribute("aria-expanded", "false");
    });

    muzikArayuzunuGuncelle();
    fetch("/api/muzik-istasyonlari")
        .then(function (r) { return r.json(); })
        .then(function (res) { muzikIstasyonlariniIsle(res && res.istasyonlar); })
        .catch(function () {});

    (function sahneDokunmaKur() {
        const kutu = document.getElementById('medyaKapsayici');
        if (!kutu) return;
        let olcek = 1;
        let panX = 0;
        let panY = 0;
        let panBas = null;
        let pinchBas = null;
        let sonDokunus = 0;
        let anlatimZaman = null;
        let hareket = 0;
        let basX = 0;
        let basY = 0;
        const parmaklar = new Map();

        function medya() {
            return kutu.querySelector('img, video');
        }

        function mesafe(a, b) {
            return Math.hypot(a.x - b.x, a.y - b.y);
        }

        function orta(noktalar) {
            return {
                x: (noktalar[0].x + noktalar[1].x) / 2,
                y: (noktalar[0].y + noktalar[1].y) / 2
            };
        }

        function sinirla() {
            olcek = Math.min(3, Math.max(1, olcek));
            if (olcek <= 1.01) {
                olcek = 1;
                panX = 0;
                panY = 0;
                return;
            }
            const el = medya();
            const w = el ? el.offsetWidth : kutu.clientWidth;
            const h = el ? el.offsetHeight : kutu.clientHeight;
            const limitX = Math.max(0, (w * olcek - kutu.clientWidth) / 2);
            const limitY = Math.max(0, (h * olcek - kutu.clientHeight) / 2);
            panX = Math.max(-limitX, Math.min(limitX, panX));
            panY = Math.max(-limitY, Math.min(limitY, panY));
        }

        function uygula() {
            sinirla();
            const el = medya();
            kutu.classList.toggle('pinch-aktif', olcek > 1);
            kutu.style.setProperty('--pinch', String(olcek));
            kutu.style.setProperty('--pan-x', panX + 'px');
            kutu.style.setProperty('--pan-y', panY + 'px');
            if (!el) return;
            if (olcek <= 1) {
                el.style.removeProperty('transform');
                el.style.removeProperty('transform-origin');
                el.style.removeProperty('animation');
                return;
            }
            el.style.setProperty('transform-origin', 'center center', 'important');
            el.style.setProperty('animation', 'none', 'important');
            el.style.setProperty('transform', 'translate(' + panX + 'px, ' + panY + 'px) scale(' + olcek + ')', 'important');
        }

        function zumNoktasi(yeniOlcek, clientX, clientY) {
            const r = kutu.getBoundingClientRect();
            const cx = r.left + r.width / 2;
            const cy = r.top + r.height / 2;
            const yerelX = (clientX - cx - panX) / olcek;
            const yerelY = (clientY - cy - panY) / olcek;
            olcek = Math.min(3, Math.max(1, yeniOlcek));
            panX = clientX - cx - yerelX * olcek;
            panY = clientY - cy - yerelY * olcek;
            uygula();
        }

        function kaydirmaBagla() {
            if (parmaklar.size !== 1 || olcek <= 1) {
                panBas = null;
                return;
            }
            const nokta = parmaklar.values().next().value;
            panBas = { x: nokta.x, y: nokta.y, ox: panX, oy: panY };
        }

        kutu.addEventListener('pointerdown', function (e) {
            if (e.target.closest('button, a, input, textarea, select')) return;
            if (e.pointerType !== 'touch') {
                try { kutu.setPointerCapture(e.pointerId); } catch (err) {}
            }
            parmaklar.set(e.pointerId, { x: e.clientX, y: e.clientY, tur: e.pointerType });
            hareket = 0;
            if (parmaklar.size === 1) {
                basX = e.clientX;
                basY = e.clientY;
            }
            if (parmaklar.size >= 2) {
                if (e.pointerType === 'touch') {
                    pinchBas = null;
                    panBas = null;
                    parmaklar.clear();
                    return;
                }
                const noktalar = Array.from(parmaklar.values());
                const odak = orta(noktalar);
                pinchBas = {
                    mesafe: mesafe(noktalar[0], noktalar[1]) || 1,
                    olcek: olcek,
                    x: odak.x,
                    y: odak.y
                };
                panBas = null;
                clearTimeout(anlatimZaman);
                return;
            }
            kaydirmaBagla();
        });

        kutu.addEventListener('pointermove', function (e) {
            if (!parmaklar.has(e.pointerId)) return;
            const onceki = parmaklar.get(e.pointerId);
            const simdi = { x: e.clientX, y: e.clientY };
            hareket += Math.hypot(simdi.x - onceki.x, simdi.y - onceki.y);
            parmaklar.set(e.pointerId, simdi);
            if (e.pointerType === 'touch' && parmaklar.size >= 2) {
                pinchBas = null;
                panBas = null;
                parmaklar.clear();
                return;
            }
            if (parmaklar.size >= 2) {
                const noktalar = Array.from(parmaklar.values());
                const odak = orta(noktalar);
                if (!pinchBas) {
                    pinchBas = { mesafe: mesafe(noktalar[0], noktalar[1]) || 1, olcek: olcek, x: odak.x, y: odak.y };
                }
                const oran = (mesafe(noktalar[0], noktalar[1]) || 1) / pinchBas.mesafe;
                zumNoktasi(pinchBas.olcek * oran, odak.x, odak.y);
                pinchBas.x = odak.x;
                pinchBas.y = odak.y;
                return;
            }
            if (panBas && olcek > 1) {
                panX = panBas.ox + (e.clientX - panBas.x);
                panY = panBas.oy + (e.clientY - panBas.y);
                uygula();
            }
        });

        function parmakBirak(e) {
            if (!parmaklar.has(e.pointerId)) return;
            parmaklar.delete(e.pointerId);
            pinchBas = null;
            if (parmaklar.size === 1) {
                kaydirmaBagla();
                return;
            }
            panBas = null;
            if (parmaklar.size > 0) return;
            const dx = e.clientX - basX;
            const dy = e.clientY - basY;
            if (olcek <= 1.02 && Math.abs(dx) > 42 && Math.abs(dx) > Math.abs(dy) && aktifUrunMedyalari && aktifUrunMedyalari.length > 1) {
                clearTimeout(anlatimZaman);
                medyaDegistir((aktifSahneMedyaIndex + (dx < 0 ? 1 : -1) + aktifUrunMedyalari.length) % aktifUrunMedyalari.length, true);
                return;
            }
            const kutuOlcu = kutu.getBoundingClientRect();
            const ortada = e.clientX > kutuOlcu.left + kutuOlcu.width * 0.28
                && e.clientX < kutuOlcu.left + kutuOlcu.width * 0.72
                && e.clientY > kutuOlcu.top + kutuOlcu.height * 0.22
                && e.clientY < kutuOlcu.top + kutuOlcu.height * 0.78;
            if (!ortada) return;
            const zaman = Date.now();
            if (zaman - sonDokunus < 300) {
                sonDokunus = 0;
                clearTimeout(anlatimZaman);
                olcek = 1;
                panX = 0;
                panY = 0;
                uygula();
                return;
            }
            sonDokunus = zaman;
            if (hareket > 12) return;
            clearTimeout(anlatimZaman);
            anlatimZaman = setTimeout(function () {
                if (sahneKapali || sahnedekiUrunSatildiMi || !aktifSahneUrunId) {
                    showToast("Bu ürün satılmıştır, sıradaki eser sahneye alınacaktır.");
                    return;
                }
                sahneAnlatiminiBaslat();
            }, 300);
        }

        kutu.addEventListener('pointerup', parmakBirak);
        kutu.addEventListener('pointercancel', parmakBirak);

        kutu.addEventListener('wheel', function (e) {
            if (e.target.closest('button, a, input, textarea, select')) return;
            if (!e.ctrlKey && !e.metaKey) return;
            e.preventDefault();
            zumNoktasi(olcek * (e.deltaY < 0 ? 1.08 : 0.92), e.clientX, e.clientY);
        }, { passive: false });
    })();

    socket.on('canli_muzik_istasyonlari', function (data) {
        muzikIstasyonlariniIsle(data && data.istasyonlar);
    });

    socket.on('canli_muzik_degisti', function (data) {
        if (!data || !data.video_id) return;
        var kategori = data.kategori || "nostalji";
        if (!muzikIstasyonlari[kategori]) kategori = "nostalji";
        var onceki = muzikIstasyonlari[kategori].id;
        muzikIstasyonlari[kategori].id = String(data.video_id);
        muzikIstasyonlari[kategori].tur = data.tur === "playlist" ? "playlist" : "video";
        if (izleyiciMuzikAcik && izleyiciMuzikKategori === kategori && onceki !== data.video_id) {
            muzikKaynaginiYukle(true);
        }
    });

    var yeniSlaytListe = [];
    var yeniSlaytSira = 0;
    var yeniSlaytZaman = null;

    function yeniSlaytSayaciniYaz() {
        var rozet = document.getElementById("yeniSlaytSayac");
        if (!rozet) return;
        if (!yeniSlaytListe.length) {
            rozet.hidden = true;
            rozet.textContent = "";
            return;
        }
        var sira = (yeniSlaytSira % yeniSlaytListe.length) + 1;
        rozet.hidden = false;
        rozet.textContent = sira + " / " + yeniSlaytListe.length;
    }

    function yeniSlaytZamaniniBaslat() {
        if (yeniSlaytZaman) {
            clearInterval(yeniSlaytZaman);
            yeniSlaytZaman = null;
        }
        if (yeniSlaytListe.length < 2) return;
        yeniSlaytZaman = setInterval(yeniSlaytIlerlet, 10000);
    }

    function yeniSlaytGit(adim, sessiz) {
        if (!yeniSlaytListe.length) return;
        if (!sessiz && typeof playUserClickSound === "function") playUserClickSound();
        var adet = yeniSlaytListe.length;
        yeniSlaytSira = (yeniSlaytSira + adim + adet) % adet;
        yeniSlaytKaresiniCiz();
        yeniSlaytZamaniniBaslat();
    }

    function yeniSlaytKaresiniCiz() {
        var kare = document.getElementById("yeniSlaytKare");
        var alt = document.getElementById("yeniSlaytAlt");
        yeniSlaytSayaciniYaz();
        if (!kare || !alt) return;
        var serit = document.getElementById("yeniSlaytSerit");
        var dukkanRozet = document.getElementById("yeniSlaytDukkanRozet");
        if (!yeniSlaytListe.length) {
            kare.classList.remove("tiklanir");
            alt.classList.remove("tiklanir");
            if (serit) serit.hidden = true;
            kare.innerHTML = '<div class="yeni-slayt-bos">Son eklenen ürün bulunmuyor.</div>';
            alt.innerHTML = "";
            return;
        }
        kare.classList.add("tiklanir");
        alt.classList.add("tiklanir");
        var urun = yeniSlaytListe[yeniSlaytSira % yeniSlaytListe.length];
        if (serit) serit.hidden = false;
        if (dukkanRozet) dukkanRozet.textContent = "🏪 " + yeniSlaytDukkanAdi(urun) + " Vitrini";
        var medya = yeniSlaytMedyasi(urun);
        if (medya.tip === "video") {
            kare.innerHTML = '<video autoplay controls loop playsinline preload="auto" style="width:100%; height:100%; object-fit:contain;"></video>';
            var video = kare.querySelector("video");
            if (video) {
                video.src = sahneMedyaAdresi(medya.url);
                video.load();
                video.addEventListener("click", function (event) {
                    if (yeniSlaytVideoKontrolunde(event)) event.stopPropagation();
                });
                var oynat = video.play();
                if (oynat && typeof oynat.catch === "function") oynat.catch(function () {});
            }
        } else if (medya.tip === "foto") {
            kare.innerHTML = '<img alt="" loading="lazy" decoding="async" src="' + escapeHtml(medya.url) + '">';
        } else {
            kare.innerHTML = '<div class="yeni-slayt-bos">Bu üründe görsel yok</div>';
        }
        var acilis = Number(urun.baslangic_fiyati != null ? urun.baslangic_fiyati : (urun.fiyat || 0));
        var lot = urun.lot_no != null ? urun.lot_no : urun.lot;
        var ad = urun.baslik || urun.urun_adi || urun.ad || "";
        alt.innerHTML =
            '<div class="yeni-slayt-rozet">🔥 YENİ</div>' +
            '<div class="yeni-slayt-lot">LOT #' + escapeHtml(lot) + '</div>' +
            '<div class="yeni-slayt-ad">' + escapeHtml(ad) + '</div>' +
            '<div class="yeni-slayt-fiyat">Başlangıç pey: ' + Math.round(acilis).toLocaleString("tr-TR") + ' TL</div>';
    }

    function yeniSlaytDukkanAdi(urun) {
        var hazir = String((urun && urun.dukkan_adi) || "").trim();
        if (hazir) return hazir;
        var kod = String((urun && (urun.dukkan || urun.dukkan_id || urun.dukkan_kodu)) || "").trim();
        if (kod && typeof dukkanlar === "object" && dukkanlar[kod] && dukkanlar[kod].ad) {
            return String(dukkanlar[kod].ad);
        }
        var bilinen = {
            gumus: "Gümüş",
            antika: "Antika",
            toptan: "Toptan",
            kozmetik: "Kozmetik",
            bijuteri: "Bijuteri",
            hirdavat: "Hırdavat & Yapı",
            tasarim: "Tasarım",
            modelaraba: "Klasik Arabalar",
            porselen: "Porselen / Seramik",
            bakir: "Bakır / Pirinç / Madenler",
            elektronik: "Elektronik",
            plak: "Plak / Kaset",
            retro: "Hediyelik & Retro",
            evyasam: "Ev & Yaşam",
            tekstil: "Tekstil",
            karma: "Oyuncaklar",
            diger: "Diğer - Her Şey"
        };
        return bilinen[kod] || kod || "Dükkan";
    }

    function yeniSlaytVideoKontrolunde(event) {
        var hedef = event && event.target;
        if (!hedef || !hedef.closest) return false;
        var video = hedef.closest("video");
        if (!video) return false;
        var kutu = video.getBoundingClientRect();
        if (!kutu.height) return true;
        return (event.clientY - kutu.top) >= (kutu.height - 48);
    }

    function yeniSlaytInceleKaydi(urun) {
        var fotolar = Array.isArray(urun.fotograflar) ? urun.fotograflar.slice() : [];
        var gorsel = String(urun.gorsel || "").trim();
        var video = String(urun.video || urun.video_yolu || "").trim();
        if (gorsel && fotolar.indexOf(gorsel) === -1) fotolar.unshift(gorsel);
        if (!fotolar.length && video) fotolar = [video];
        return {
            id: urun.id,
            lot: urun.lot_no != null ? urun.lot_no : urun.lot,
            ad: urun.baslik || urun.urun_adi || urun.ad || "",
            fiyat: urun.baslangic_fiyati != null ? urun.baslangic_fiyati : (urun.fiyat || 0),
            guncel_fiyat: urun.guncel_fiyat || urun.fiyat || urun.baslangic_fiyati || 0,
            hemen_al_fiyat: urun.hemen_al_fiyat || urun.hemen_al_fiyati || 0,
            kategori: urun.kategori || "Genel",
            tanitim_yazisi: urun.tanitim_yazisi || urun.aciklama || "",
            fotograflar: fotolar,
            video: video,
            dukkan: urun.dukkan || urun.dukkan_id || urun.dukkan_kodu || aktifDukkan
        };
    }

    function yeniSlaytDukkaninaGec(kod) {
        kod = String(kod || "").trim() || aktifDukkan;
        if (typeof dukkanSec === "function") {
            dukkanSec(kod);
        } else if (typeof dukkanDegistir === "function") {
            dukkanDegistir(kod);
        }
        if (kod === aktifDukkan) return;
        socket.emit("leave_dukkan", { dukkan: aktifDukkan });
        aktifDukkan = kod;
        try {
            var adres = new URL(window.location.href);
            adres.searchParams.set("dukkan", kod);
            history.replaceState(null, "", adres.pathname + adres.search);
        } catch (e) {}
        odayaKatil();
        dukkanMenuYukle();
        canliYayinArayuzunuCiz();
    }

    function yeniSlaytUrununeGit(urun) {
        if (!urun) return;
        var kod = String(urun.dukkan || urun.dukkan_id || urun.dukkan_kodu || aktifDukkan).trim() || aktifDukkan;
        var urunId = urun.id != null ? String(urun.id) : "";
        var lot = urun.lot_no != null ? urun.lot_no : urun.lot;
        var adres = "/vitrin?dukkan=" + encodeURIComponent(kod);
        if (urunId) adres += "&urun=" + encodeURIComponent(urunId);
        if (lot != null && String(lot) !== "") adres += "&lot=" + encodeURIComponent(lot);
        window.location.href = adres;
    }

    function yeniSlaytKartTikla(event) {
        var gitButonu = event.target && event.target.closest && event.target.closest(".yeni-slayt-git");
        if (!gitButonu && event.target && event.target.closest && event.target.closest("button, a")) return;
        if (yeniSlaytVideoKontrolunde(event)) return;
        var urun = yeniSlaytListe.length ? yeniSlaytListe[yeniSlaytSira % yeniSlaytListe.length] : null;
        if (!urun) return;
        yeniSlaytUrununeGit(urun);
    }

    function yeniSlaytVideoMu(url) {
        return /\.(mp4|webm|ogg|mov|m4v|m3u8)(\?|$)/i.test(String(url || ""));
    }

    function yeniSlaytMedyasi(urun) {
        var video = String(urun.video_yolu || urun.video || "").trim();
        var gorsel = String(urun.gorsel || "").trim();
        var fotolar = urun.fotograflar || [];
        if (!video) {
            for (var i = 0; i < fotolar.length; i++) {
                if (yeniSlaytVideoMu(fotolar[i])) {
                    video = String(fotolar[i]).trim();
                    break;
                }
            }
        }
        if (!gorsel) {
            for (var j = 0; j < fotolar.length; j++) {
                if (fotolar[j] && !yeniSlaytVideoMu(fotolar[j])) {
                    gorsel = String(fotolar[j]).trim();
                    break;
                }
            }
        }
        if (video) return { tip: "video", url: video };
        if (gorsel) return { tip: "foto", url: gorsel };
        return { tip: "", url: "" };
    }

    function yeniSlaytIlerlet() {
        if (yeniSlaytListe.length < 2) {
            yeniSlaytKaresiniCiz();
            return;
        }
        yeniSlaytSira = (yeniSlaytSira + 1) % yeniSlaytListe.length;
        yeniSlaytKaresiniCiz();
    }

    function yeniSlaytiKapat() {
        if (yeniSlaytZaman) {
            clearInterval(yeniSlaytZaman);
            yeniSlaytZaman = null;
        }
        var perde = document.getElementById("yeniSlayt");
        if (perde) perde.hidden = true;
        menuGeriGetir();
    }

    function yeniSlaytiAc() {
        if (typeof playUserClickSound === "function") playUserClickSound();
        fetch("/api/yeni-urunler?t=" + Date.now(), { cache: "no-store" })
            .then(function (r) { return r.json(); })
            .then(function (data) {
                yeniSlaytListe = (data && data.urunler) || [];
                yeniSlaytSira = 0;
                var perde = document.getElementById("yeniSlayt");
                if (!perde) return;
                perde.hidden = false;
                yeniSlaytKaresiniCiz();
                yeniSlaytZamaniniBaslat();
            })
            .catch(function () {
                yeniSlaytListe = [];
                yeniSlaytSira = 0;
                var perde = document.getElementById("yeniSlayt");
                if (!perde) return;
                perde.hidden = false;
                yeniSlaytKaresiniCiz();
            });
    }

    socket.on("yeni_urunler_degisti", function () {
        var perde = document.getElementById("yeniSlayt");
        if (!perde || perde.hidden) return;
        fetch("/api/yeni-urunler?t=" + Date.now(), { cache: "no-store" })
            .then(function (r) { return r.json(); })
            .then(function (data) {
                yeniSlaytListe = (data && data.urunler) || [];
                if (yeniSlaytSira >= yeniSlaytListe.length) yeniSlaytSira = 0;
                yeniSlaytKaresiniCiz();
            })
            .catch(function () {});
    });

    (function yeniSlaytKaydirmaKur() {
        var perde = document.getElementById("yeniSlayt");
        if (!perde) return;
        var basX = 0;
        var basY = 0;
        var izleniyor = false;
        var kare = document.getElementById("yeniSlaytKare");
        var alt = document.getElementById("yeniSlaytAlt");
        if (kare) kare.addEventListener("click", yeniSlaytKartTikla);
        if (alt) alt.addEventListener("click", yeniSlaytKartTikla);
        var serit = document.getElementById("yeniSlaytSerit");
        if (serit) serit.addEventListener("click", yeniSlaytKartTikla);
        perde.addEventListener("touchstart", function (e) {
            if (e.target.closest("button")) return;
            if (!e.touches || !e.touches.length) return;
            izleniyor = true;
            basX = e.touches[0].clientX;
            basY = e.touches[0].clientY;
        }, { passive: true });
        perde.addEventListener("touchend", function (e) {
            if (!izleniyor) return;
            izleniyor = false;
            var parmak = e.changedTouches && e.changedTouches[0];
            if (!parmak) return;
            var yatay = parmak.clientX - basX;
            var dikey = parmak.clientY - basY;
            if (Math.abs(yatay) < 48 || Math.abs(yatay) < Math.abs(dikey)) return;
            yeniSlaytGit(yatay < 0 ? 1 : -1, true);
        }, { passive: true });
    })();

    (function dukkanSeridiKaydir() {
        var serit = document.getElementById("shopNavBar");
        if (!serit) return;
        serit.addEventListener("wheel", function (e) {
            var yatay = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
            if (!yatay) return;
            serit.scrollLeft += yatay;
            e.preventDefault();
        }, { passive: false });

        var surukleniyor = false;
        var kaydi = false;
        var tiklamaEngel = false;
        var basX = 0;
        var basScroll = 0;
        serit.addEventListener("dragstart", function (e) { e.preventDefault(); });
        serit.addEventListener("pointerdown", function (e) {
            if (e.pointerType === "touch" || e.button !== 0) return;
            surukleniyor = true;
            kaydi = false;
            basX = e.clientX;
            basScroll = serit.scrollLeft;
        });
        serit.addEventListener("pointermove", function (e) {
            if (!surukleniyor || e.pointerType === "touch") return;
            var dx = e.clientX - basX;
            if (Math.abs(dx) <= 6) return;
            kaydi = true;
            tiklamaEngel = true;
            serit.classList.add("kaydiriliyor");
            if (serit.setPointerCapture) {
                try { serit.setPointerCapture(e.pointerId); } catch (err) {}
            }
            serit.scrollLeft = basScroll - dx;
        });
        function suruklemeyiBitir(e) {
            if (!surukleniyor) return;
            surukleniyor = false;
            serit.classList.remove("kaydiriliyor");
            if (e && serit.releasePointerCapture) {
                try { serit.releasePointerCapture(e.pointerId); } catch (err) {}
            }
            if (!kaydi) tiklamaEngel = false;
        }
        serit.addEventListener("pointerup", suruklemeyiBitir);
        serit.addEventListener("pointercancel", function (e) {
            suruklemeyiBitir(e);
            tiklamaEngel = false;
            kaydi = false;
        });
        serit.addEventListener("click", function (e) {
            if (!tiklamaEngel) return;
            tiklamaEngel = false;
            kaydi = false;
            e.preventDefault();
            e.stopPropagation();
        }, true);
    })();

    var sonTepkiPuani = 0;

    function lotVitriniKapat() {
        var kutu = document.getElementById("lotVitrin");
        if (kutu) kutu.hidden = true;
    }

    function lotVitriniCiz(liste) {
        var hedef = document.getElementById("lotVitrinListe");
        if (!hedef) return;
        var satirlar = Array.isArray(liste) ? liste.slice(0, 3) : [];
        if (!satirlar.length) {
            hedef.innerHTML = '<p class="lot-vitrin-bos">Sıradaki ürünler hazırlanıyor</p>';
            return;
        }
        hedef.innerHTML = satirlar.map(function (satir) {
            var fiyat = Math.round(Number(satir.fiyat) || 0).toLocaleString("tr-TR") + " TL";
            var foto = satir.foto
                ? '<img src="' + azSonraKacis(satir.foto) + '" alt="">'
                : '<img alt="" src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7">';
            return '<div class="lot-vitrin-kart">' + foto
                + '<div style="min-width:0;flex:1;">'
                + '<div class="lot-no">LOT #' + azSonraKacis(satir.lot) + '</div>'
                + '<div class="lot-ad">' + azSonraKacis(satir.ad || "Ürün") + '</div>'
                + '<div class="lot-fiyat">Açılış ' + azSonraKacis(fiyat) + '</div>'
                + '</div></div>';
        }).join("");
    }

    function lotVitriniAc() {
        var kutu = document.getElementById("lotVitrin");
        var hedef = document.getElementById("lotVitrinListe");
        if (!kutu || !hedef) return;
        if (!kutu.hidden) {
            lotVitriniKapat();
            return;
        }
        kutu.hidden = false;
        hedef.innerHTML = '<p class="lot-vitrin-bos">Sıradaki ürünler hazırlanıyor</p>';
        fetch("/api/siradaki-lotlar?dukkan=" + encodeURIComponent(aktifDukkan) + "&t=" + Date.now(), { cache: "no-store" })
            .then(function (r) { return r.json(); })
            .then(function (data) { lotVitriniCiz((data && data.urunler) || []); })
            .catch(function () { lotVitriniCiz([]); });
    }

    var tepkiKapanis = 0;

    function tepkiMenusunuKapat() {
        var menu = document.getElementById("tepkiMenu");
        var dugme = document.getElementById("tepkiFanus");
        if (tepkiKapanis) {
            clearTimeout(tepkiKapanis);
            tepkiKapanis = 0;
        }
        if (menu) menu.hidden = true;
        if (dugme) dugme.setAttribute("aria-expanded", "false");
    }

    function tepkiMenusunuAc() {
        var menu = document.getElementById("tepkiMenu");
        var dugme = document.getElementById("tepkiFanus");
        if (!menu) return;
        if (!menu.hidden) {
            tepkiMenusunuKapat();
            return;
        }
        menu.hidden = false;
        if (dugme) dugme.setAttribute("aria-expanded", "true");
        if (tepkiKapanis) clearTimeout(tepkiKapanis);
        tepkiKapanis = setTimeout(tepkiMenusunuKapat, 5000);
    }

    function hizliTepkiSec(simge) {
        hizliTepkiGonder(simge);
        tepkiMenusunuKapat();
    }

    function hizliTepkiGonder(simge) {
        var sahne = document.getElementById("tepkiSahne");
        if (sahne) {
            var balon = document.createElement("span");
            balon.className = "tepki-balon";
            balon.textContent = simge;
            balon.style.setProperty("--tepki-kayma", ((Math.random() * 28) - 20).toFixed(0) + "px");
            sahne.appendChild(balon);
            setTimeout(function () { if (balon.parentNode) balon.parentNode.removeChild(balon); }, 2700);
        }
        var simdi = Date.now();
        if (!kullaniciId || (simdi - sonTepkiPuani) < 15000) return;
        sonTepkiPuani = simdi;
        fetch("/api/fanus/tepki", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            credentials: "same-origin",
            body: JSON.stringify({ simge: simge, dukkan: aktifDukkan, kullanici_id: kullaniciId })
        }).then(function (r) { return r.json(); }).then(function (veri) {
            if (veri && veri.bekle) sonTepkiPuani = Date.now();
            if (veri && veri.puan === false && !veri.bekle) sonTepkiPuani = 0;
        }).catch(function () { sonTepkiPuani = 0; });
    }

    document.addEventListener("click", function (e) {
        var kutu = document.getElementById("lotVitrin");
        var dugme = document.getElementById("lotFanus");
        if (!kutu || kutu.hidden) return;
        if (kutu.contains(e.target) || (dugme && dugme.contains(e.target))) return;
        lotVitriniKapat();
    });
    document.addEventListener("click", function (e) {
        var kutu = document.getElementById("tepkiKutu");
        var menu = document.getElementById("tepkiMenu");
        if (!menu || menu.hidden || !kutu) return;
        if (kutu.contains(e.target)) return;
        tepkiMenusunuKapat();
    });

    (function ilkSahneyiBas() {
        var ham = document.getElementById("ilkSahneVerisi");
        if (!ham || typeof sahneyiGuncelle !== "function") return;
        var paket;
        try { paket = JSON.parse(ham.textContent || ""); } catch (e) { return; }
        if (!paket || typeof paket !== "object") return;
        window.__ILK_SAHNE_ZAMANI__ = Date.now();
        if (typeof canliAsamayiCiz === "function") canliAsamayiCiz(paket);
        if (!paket.aktif_urun) {
            if (paket.son_satis && paket.son_satis.kazanan && typeof satildiDamgasiniGoster === "function") {
                satildiDamgasiniGoster(paket.son_satis.kazanan);
            }
            return;
        }
        var pey = parseFloat(paket.pey || paket.aktif_urun.guncel_fiyat || paket.aktif_urun.fiyat || 0);
        if (typeof sonGorulenPey !== "undefined") sonGorulenPey = pey;
        sahneyiGuncelle(paket.aktif_urun, paket.durum, pey, paket.kazanan);
    })();

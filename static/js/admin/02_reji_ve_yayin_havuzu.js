    restreamCihazlariYukle();

    let restreamAkis = null;
    let restreamKayit = null;
    let restreamAcik = false;
    let restreamImza = '';
    let restreamKuyruk = Promise.resolve();
    let restreamYeniden = 0;

    function restreamDurumYaz(metin) {
        const kutu = document.getElementById('cyRestreamDurum');
        if (kutu) kutu.textContent = metin || '';
    }

    function restreamAlanlari() {
        const url = document.getElementById('cyRestreamUrl');
        const anahtar = document.getElementById('cyRestreamKey');
        const kamera = document.getElementById('cyRestreamKamera');
        const mikrofon = document.getElementById('cyRestreamMikrofon');
        return {
            restream_rtmp_url: url ? String(url.value || '').trim() : '',
            restream_stream_key: anahtar ? String(anahtar.value || '').trim() : '',
            restream_video_id: kamera ? String(kamera.value || '').trim() : '',
            restream_audio_id: mikrofon ? String(mikrofon.value || '').trim() : ''
        };
    }

    function restreamAlanlariniDoldur() {
        const ayar = (canliYayinKaydi && canliYayinKaydi.ayarlar) || {};
        const url = document.getElementById('cyRestreamUrl');
        const anahtar = document.getElementById('cyRestreamKey');
        const kamera = document.getElementById('cyRestreamKamera');
        const mikrofon = document.getElementById('cyRestreamMikrofon');
        const urlZorla = !!window.__restreamUrlZorla;
        if (urlZorla) window.__restreamUrlZorla = false;
        if (url && Object.prototype.hasOwnProperty.call(ayar, 'restream_rtmp_url') && (urlZorla || (document.activeElement !== url && !url.dataset.yaziliyor))) {
            url.value = ayar.restream_rtmp_url == null ? '' : String(ayar.restream_rtmp_url);
            if (urlZorla) delete url.dataset.yaziliyor;
        }
        if (anahtar && document.activeElement !== anahtar && Object.prototype.hasOwnProperty.call(ayar, 'restream_stream_key')) {
            anahtar.value = ayar.restream_stream_key || '';
        }
        if (kamera && document.activeElement !== kamera) {
            // Kamera bu tarayıcıya bağlıdır: bu tarayıcıdaki son seçim (otomatik dahil) sunucu değerinden önceliklidir.
            const tercih = kameraTercihOku();
            const hedefId = tercih ? String(tercih.id || '') : String(ayar.restream_video_id || '');
            if (hedefId) {
                if (!restreamSecenekVar(kamera, hedefId)) kameraYerTutucuEkle(kamera, hedefId, tercih && tercih.etiket);
                kamera.value = hedefId;
            } else if (tercih) {
                kamera.value = '';
            }
        }
        if (mikrofon && document.activeElement !== mikrofon && ayar.restream_audio_id && restreamSecenekVar(mikrofon, ayar.restream_audio_id)) {
            mikrofon.value = ayar.restream_audio_id;
        }
    }

    const restreamUrlKutusu = document.getElementById('cyRestreamUrl');
    if (restreamUrlKutusu) {
        restreamUrlKutusu.addEventListener('input', function () {
            restreamUrlKutusu.dataset.yaziliyor = '1';
        });
    }

    function restreamSecenekVar(secim, deger) {
        return Array.from(secim.options).some(function (oge) { return oge.value === deger; });
    }

    // Kamera/kaynak soyutlaması: Iriun yalnızca varsayılan öncelik listesinin ilk kalemidir.
    // Başka kaynak eklemek için sayfada window.halicKameraOncelik = ['iriun', 'droidcam', 'obs'] gibi tanımlanır.
    function kameraOncelikListesi() {
        const ozel = window.halicKameraOncelik;
        const ham = Array.isArray(ozel) && ozel.length ? ozel : ['iriun', 'droidcam', 'epoccam', 'camo', 'ivcam'];
        return ham.map(function (x) { return String(x || '').toLowerCase(); }).filter(Boolean);
    }

    function kameraOnceligi(etiket) {
        const ad = String(etiket || '').toLowerCase();
        const liste = kameraOncelikListesi();
        for (let i = 0; i < liste.length; i++) {
            if (ad.indexOf(liste[i]) !== -1) return i;
        }
        return liste.length;
    }

    function kameraTercihOku() {
        try {
            const ham = window.localStorage && window.localStorage.getItem('halic_kamera_tercih');
            const veri = ham ? JSON.parse(ham) : null;
            return veri && typeof veri === 'object' ? veri : null;
        } catch (e) { return null; }
    }

    function kameraTercihYaz(id, etiket) {
        try {
            if (window.localStorage) {
                window.localStorage.setItem('halic_kamera_tercih', JSON.stringify({ id: String(id || ''), etiket: String(etiket || ''), an: Date.now() }));
            }
        } catch (e) {}
    }

    function kameraYerTutucuEkle(kutu, id, etiket) {
        const oge = document.createElement('option');
        oge.value = id;
        oge.textContent = '(takılı değil) ' + (etiket || 'Seçilen kamera');
        kutu.appendChild(oge);
    }

    function restreamCihazSirasi(liste) {
        return liste.slice().sort(function (a, b) {
            return kameraOnceligi(a.label) - kameraOnceligi(b.label);
        });
    }

    function restreamSecenekleriDoldur(id, liste, bosEtiket) {
        const secim = document.getElementById(id);
        if (!secim) return;
        const onceki = secim.value;
        secim.replaceChildren();
        const bos = document.createElement('option');
        bos.value = '';
        bos.textContent = bosEtiket;
        secim.appendChild(bos);
        restreamCihazSirasi(liste).forEach(function (cihaz, sira) {
            const oge = document.createElement('option');
            oge.value = String(cihaz.deviceId || '');
            const etiket = cihaz.label || ((id === 'cyRestreamKamera' ? 'Kamera ' : 'Mikrofon ') + (sira + 1));
            oge.textContent = etiket;
            secim.appendChild(oge);
        });
        if (onceki && !restreamSecenekVar(secim, onceki) && id === 'cyRestreamKamera') {
            // Seçili kamera çıkarıldı/koptu: seçimi sessizce "otomatik"e düşürme, geri takılınca yeniden kullanılsın.
            const tercih = kameraTercihOku();
            kameraYerTutucuEkle(secim, onceki, tercih && tercih.id === onceki ? tercih.etiket : '');
        }
        if (onceki && restreamSecenekVar(secim, onceki)) secim.value = onceki;
    }
    function restreamCihazlariYukle() {
        if (!navigator.mediaDevices || !navigator.mediaDevices.enumerateDevices) {
            restreamDurumYaz('Bu tarayıcı kamera listesini vermiyor.');
            return;
        }
        navigator.mediaDevices.enumerateDevices().then(function (liste) {
            const video = liste.filter(function (cihaz) { return cihaz.kind === 'videoinput'; });
            const ses = liste.filter(function (cihaz) { return cihaz.kind === 'audioinput'; });
            restreamSecenekleriDoldur('cyRestreamKamera', video, 'Otomatik kamera (arka)');
            restreamSecenekleriDoldur('cyRestreamMikrofon', ses, 'Mikrofon seçin');
            restreamAlanlariniDoldur();
        }).catch(function () {
            restreamDurumYaz('Cihaz listesi alınamadı.');
        });
    }

    function restreamVideoKisit(alan) {
        if (alan && alan.restream_video_id) return { deviceId: { exact: alan.restream_video_id } };
        return { facingMode: { ideal: 'environment' } };
    }

    function restreamKameraAkisiAl(alan) {
        const ses = (alan && alan.restream_audio_id)
            ? { deviceId: { exact: alan.restream_audio_id } }
            : true;
        const denemeler = [
            { video: restreamVideoKisit(alan), audio: ses },
            { video: { facingMode: { ideal: 'environment' } }, audio: true },
            { video: { facingMode: 'user' }, audio: true },
            { video: true, audio: true },
            { video: { facingMode: { ideal: 'environment' } } },
            { video: true }
        ];
        let zincir = Promise.reject();
        denemeler.forEach(function (kisit) {
            zincir = zincir.catch(function () {
                return navigator.mediaDevices.getUserMedia(kisit);
            });
        });
        return zincir;
    }

    function restreamCihazIzni() {
        if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
            restreamDurumYaz('Kamera izni bu tarayıcıda yok.');
            return;
        }
        const seciliKamera = (function () {
            const kutu = document.getElementById('cyRestreamKamera');
            const oge = kutu && kutu.options[kutu.selectedIndex];
            return oge ? String(oge.value || '') : '';
        })();
        restreamKameraAkisiAl(restreamAlanlari()).then(function (akis) {
            akis.getTracks().forEach(function (iz) { iz.stop(); });
            restreamCihazlariYukle();
            const kutu = document.getElementById('cyRestreamKamera');
            if (kutu && seciliKamera && restreamSecenekVar(kutu, seciliKamera)) kutu.value = seciliKamera;
        }).catch(function () {
            restreamDurumYaz('Kamera izni verilmedi. Seçili kamera duruyor, web yayını etkilenmedi.');
        });
    }

    function restreamMime(akis) {
        const sesVar = !!(akis && akis.getAudioTracks && akis.getAudioTracks().length);
        const adaylar = sesVar
            ? ['video/webm;codecs=vp8,opus', 'video/webm;codecs=vp8', 'video/webm', 'video/mp4;codecs=avc1,mp4a.40.2', 'video/mp4']
            : ['video/webm;codecs=vp8', 'video/webm', 'video/mp4'];
        if (!window.MediaRecorder) return '';
        if (typeof MediaRecorder.isTypeSupported !== 'function') {
            const ios = /iPad|iPhone|iPod/.test(navigator.userAgent || '')
                || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
            return ios ? 'video/mp4' : '';
        }
        for (let i = 0; i < adaylar.length; i++) {
            if (MediaRecorder.isTypeSupported(adaylar[i])) return adaylar[i];
        }
        return '';
    }

    let iriunBekleme = null;
    let iriunDenemeSuruyor = false;
    let iriunEtiketIzni = false;
    let iriunDenemeBasi = 0;
    let iriunDenemeJeton = 0;
    let kaynakKayipDeneme = 0;
    let kaynakBekliyor = false;
    let restreamDuraklatildi = false;
    let restreamDuraklatSure = 0;

    // Yayın kapalıyken/sunucu parçayı reddedince kaydı durdurur; yayın tekrar açılınca senkron kaldığı yerden başlatır.
    function restreamKaydiDuraklat(bekleMs) {
        restreamDuraklatildi = true;
        restreamDuraklatSure = Date.now() + (bekleMs || 0);
        if (restreamKayit) {
            restreamKayit.__durdu = true;
            if (restreamKayit.state !== 'inactive') {
                try { restreamKayit.stop(); } catch (e) {}
            }
        }
        restreamKayit = null;
    }

    function iriunCanliMi() {
        const kayit = canliYayinKaydi || {};
        return !!(kayit.aktif && canliDigerDukkaniMi(kayit.aktif_dukkan));
    }

    function iriunVideoCanli(akis) {
        if (!akis || !akis.getVideoTracks) return false;
        return akis.getVideoTracks().some(function (iz) { return iz.readyState === 'live'; });
    }

    function iriunBeklemeyiDurdur() {
        if (!iriunBekleme) return;
        clearInterval(iriunBekleme);
        iriunBekleme = null;
    }

    function iriunSecimiYaz(deviceId) {
        const kutu = document.getElementById('cyRestreamKamera');
        if (!kutu || !deviceId) return;
        if (!restreamSecenekVar(kutu, deviceId)) {
            const oge = document.createElement('option');
            oge.value = deviceId;
            oge.textContent = 'Seçilen kamera';
            kutu.appendChild(oge);
        }
        if (document.activeElement !== kutu) kutu.value = deviceId;
    }

    function iriunCihazBul() {
        if (!navigator.mediaDevices || !navigator.mediaDevices.enumerateDevices) return Promise.resolve('');
        return navigator.mediaDevices.enumerateDevices().then(function (liste) {
            const video = (liste || []).filter(function (cihaz) { return cihaz.kind === 'videoinput'; });
            const kutu = document.getElementById('cyRestreamKamera');
            const secili = kutu ? String(kutu.value || '') : String((restreamAlanlari().restream_video_id) || '');
            const tercih = kameraTercihOku();
            const etiketli = function (cihaz) { return cihaz && cihaz.deviceId && String(cihaz.label || '').trim(); };
            kaynakBekliyor = false;
            // 1) Açıkça seçilen kaynak takılıysa onu kullan.
            if (secili && video.some(function (cihaz) { return cihaz.deviceId === secili; })) {
                kaynakKayipDeneme = 0;
                return secili;
            }
            // 2) Seçilen kaynağın kimliği değiştiyse son seçimin etiketiyle yeniden eşle (aynı kamera, yeni kimlik).
            if (tercih && tercih.etiket) {
                const ayni = video.find(function (cihaz) { return etiketli(cihaz) && cihaz.label === tercih.etiket; });
                if (ayni && (secili || tercih.id)) { kaynakKayipDeneme = 0; return String(ayni.deviceId); }
            }
            // 3) Seçili kaynak şu an yok (koptu/çıkarıldı): kısa süre geri gelmesini bekle, rastgele kameraya kayma.
            if (secili) {
                kaynakKayipDeneme += 1;
                if (kaynakKayipDeneme <= 5) {
                    kaynakBekliyor = true;
                    return '';
                }
            }
            // 4) Otomatik: öncelik listesindeki (Iriun, DroidCam...) ilk takılı kaynak; yoksa tarayıcı varsayılanı.
            let enIyi = null;
            let enIyiSira = kameraOncelikListesi().length;
            video.forEach(function (cihaz) {
                if (!etiketli(cihaz)) return;
                const sira = kameraOnceligi(cihaz.label);
                if (sira < enIyiSira) { enIyi = cihaz; enIyiSira = sira; }
            });
            return enIyi ? String(enIyi.deviceId) : '';
        }).catch(function () { return ''; });
    }

    function iriunIzleriDinle(akis) {
        if (!akis || !akis.getVideoTracks) return;
        akis.getVideoTracks().forEach(function (iz) {
            iz.onended = function () {
                if (!restreamAcik || !iriunCanliMi()) return;
                iriunAkisiDusur();
            };
        });
    }

    function iriunAkisiBagla(akis, deviceId) {
        if (restreamAkis && restreamAkis !== akis) {
            restreamAkis.getTracks().forEach(function (iz) { try { iz.stop(); } catch (e) {} });
        }
        if (restreamKayit && restreamKayit.state !== 'inactive') {
            try { restreamKayit.stop(); } catch (e) {}
        }
        restreamKayit = null;
        restreamAkis = akis;
        kaynakKayipDeneme = 0;
        restreamDuraklatildi = false;
        if (typeof digerYayinSesIzleriniUygula === "function") digerYayinSesIzleriniUygula();
        iriunIzleriDinle(akis);
        if (deviceId) iriunSecimiYaz(deviceId);
        kameraYayininiAc();
        const alan = restreamAlanlari();
        if (kopruMedyasiGerekli()) restreamKaydiBaslat();
        const sesVar = akis.getAudioTracks && akis.getAudioTracks().length > 0;
        restreamDurumYaz(sesVar
            ? 'Kamera açık. Vitrin, sahne izleme ve Restream aynı görüntüyü alıyor.'
            : 'Mikrofon açılamadı, kamera açık. Vitrin ve Restream görüntüsü sürüyor.');
    }

    function iriunAkisiDusur() {
        if (!restreamAcik) return;
        if (restreamKayit && restreamKayit.state !== 'inactive') {
            try { restreamKayit.stop(); } catch (e) {}
        }
        restreamKayit = null;
        kameraYayininiKapat();
        if (restreamAkis) {
            const akis = restreamAkis;
            restreamAkis = null;
            akis.getTracks().forEach(function (iz) { try { iz.stop(); } catch (e) {} });
        }
        restreamDurumYaz('Kamera bağlantısı bekleniyor...');
        iriunBeklemeyiBaslat();
    }

    function iriunBeklemeyiBaslat() {
        if (!iriunCanliMi()) return;
        restreamAcik = true;
        if (!iriunVideoCanli(restreamAkis)) restreamDurumYaz('Kamera bağlantısı bekleniyor...');
        if (iriunBekleme) return;
        iriunBekleme = setInterval(iriunYenidenDene, 2000);
        iriunYenidenDene();
    }

    function iriunYenidenDene() {
        if (!restreamAcik || !iriunCanliMi()) {
            iriunBeklemeyiDurdur();
            return;
        }
        if (iriunVideoCanli(restreamAkis)) return;
        // Takılı kalmış (hiç dönmeyen) bir deneme bekleme döngüsünü kilitlemesin: 15 sn sonra yeni deneme açılır.
        if (iriunDenemeSuruyor && Date.now() - iriunDenemeBasi < 15000) return;
        if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return;
        iriunDenemeSuruyor = true;
        iriunDenemeBasi = Date.now();
        const jeton = ++iriunDenemeJeton;
        iriunCihazBul().then(function (deviceId) {
            if (deviceId || iriunEtiketIzni) return deviceId || '';
            iriunEtiketIzni = true;
            return navigator.mediaDevices.getUserMedia({ video: true }).then(function (gecici) {
                gecici.getTracks().forEach(function (iz) { try { iz.stop(); } catch (e) {} });
                return iriunCihazBul();
            }).catch(function () { return ''; });
        }).then(function (deviceId) {
            if (!restreamAcik || !iriunCanliMi() || iriunVideoCanli(restreamAkis)) return null;
            if (kaynakBekliyor && !deviceId) {
                restreamDurumYaz('Seçili kamera/kaynak bekleniyor... Takılınca otomatik bağlanır.');
                return null;
            }
            const alan = restreamAlanlari();
            return restreamKameraAkisiAl({
                restream_video_id: deviceId || '',
                restream_audio_id: alan.restream_audio_id
            }).then(function (akis) {
                let secilen = deviceId || '';
                try {
                    const iz = akis.getVideoTracks()[0];
                    const ayar = iz && iz.getSettings ? iz.getSettings() : null;
                    if (ayar && ayar.deviceId) secilen = String(ayar.deviceId);
                } catch (e) {}
                return { akis: akis, deviceId: secilen };
            });
        }).then(function (sonuc) {
            if (jeton !== iriunDenemeJeton) {
                // Eski (geç dönen) deneme: yeni deneme açıldıysa bu akışı bırak.
                if (sonuc && sonuc.akis) sonuc.akis.getTracks().forEach(function (iz) { try { iz.stop(); } catch (e) {} });
                return;
            }
            iriunDenemeSuruyor = false;
            if (!sonuc) return;
            if (!restreamAcik || !iriunCanliMi()) {
                sonuc.akis.getTracks().forEach(function (iz) { try { iz.stop(); } catch (e) {} });
                return;
            }
            iriunBeklemeyiDurdur();
            iriunAkisiBagla(sonuc.akis, sonuc.deviceId);
        }).catch(function () {
            if (jeton !== iriunDenemeJeton) return;
            iriunDenemeSuruyor = false;
            if (restreamAcik && iriunCanliMi() && !iriunVideoCanli(restreamAkis)) {
                restreamDurumYaz('Kamera bağlantısı bekleniyor...');
            }
        });
    }

    function restreamKopruSenkron() {
        const kayit = canliYayinKaydi || {};
        const ayar = kayit.ayarlar || {};
        const acik = iriunCanliMi();
        const alan = restreamAlanlari();
        const restreamHazir = !!(alan.restream_rtmp_url && alan.restream_stream_key);
        const medyaGerekli = kopruMedyasiGerekli();
        const imza = String(ayar.restream_imza || '');
        if (!acik) {
            iriunBeklemeyiDurdur();
            restreamKopruKapat();
            restreamDurumYaz('');
            return;
        }
        if (!medyaGerekli && restreamKayit) {
            if (restreamKayit.state !== 'inactive') {
                try { restreamKayit.stop(); } catch (e) {}
            }
            restreamKayit = null;
        }
        if (restreamAcik && restreamHazir && imza && imza !== restreamImza && iriunVideoCanli(restreamAkis)) {
            restreamImza = imza;
            restreamKaydiYenile();
        }
        if (!restreamAcik) {
            restreamImza = imza;
            restreamKopruAc();
            return;
        }
        if (restreamDuraklatildi && medyaGerekli && Date.now() >= restreamDuraklatSure && iriunVideoCanli(restreamAkis)) {
            restreamDuraklatildi = false;
            if (!restreamKayit || restreamKayit.state === 'inactive') restreamKaydiBaslat();
        }
        if (!iriunVideoCanli(restreamAkis)) iriunBeklemeyiBaslat();
    }

    function restreamKopruAc() {
        if (iriunVideoCanli(restreamAkis)) return;
        restreamAcik = true;
        restreamYeniden = 0;
        iriunBeklemeyiBaslat();
    }

    function restreamKayitAc(akis, mime) {
        const secenek = { videoBitsPerSecond: 2200000 };
        if (mime) secenek.mimeType = mime;
        try { return new MediaRecorder(akis, secenek); } catch (e) {}
        try { return new MediaRecorder(akis, { videoBitsPerSecond: 2200000 }); } catch (e2) {}
        try { return new MediaRecorder(akis); } catch (e3) {}
        try { return new MediaRecorder(akis, { mimeType: 'video/mp4', videoBitsPerSecond: 2200000 }); } catch (e4) {}
        return null;
    }

    function restreamKaydiBaslat() {
        if (!restreamAkis || !window.MediaRecorder) return;
        if (!iriunCanliMi()) return; // Diğer yayını kapalıyken parça akışı başlatma
        const mime = restreamMime(restreamAkis);
        const rec = restreamKayitAc(restreamAkis, mime);
        if (!rec) {
            restreamDurumYaz('Tarayıcı kayıt biçimi Restream köprüsüne uymadı. Kamera vitrinde açık.');
            return;
        }
        const gidenMime = rec.mimeType || mime || '';
        let ilk = true;
        rec.ondataavailable = function (olay) {
            if (!olay.data || !olay.data.size || !restreamAcik || rec.__durdu) return;
            if (!iriunCanliMi()) {
                // Yayın kapandı: parça gönderme; açılınca senkron kaydı yeni başlıkla yeniden başlatır.
                restreamKaydiDuraklat(0);
                return;
            }
            restreamParcaGonder(olay.data, ilk, rec.mimeType || gidenMime);
            ilk = false;
        };
        rec.onerror = function () {
            restreamDurumYaz('Köprü kaydı kesildi. Web yayını sürüyor.');
        };
        try {
            rec.start(1000);
        } catch (e) {
            restreamDurumYaz('Köprü kaydı başlamadı. Kamera vitrinde açık.');
            return;
        }
        restreamKayit = rec;
    }

    function restreamParcaGonder(blob, baslik, mime) {
        restreamKuyruk = restreamKuyruk.then(function () {
            return blobBase64(blob).then(function (b64) {
                if (!b64 || !restreamAcik) return null;
                return fetch('/api/canli-yayin/kontrol', {
                    method: 'POST',
                    credentials: 'same-origin',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        islem: 'restream_parca',
                        parca: b64,
                        baslik: !!baslik,
                        mime: mime || ''
                    })
                }).then(function (yanit) { return yanit.json(); }).then(function (veri) {
                    if (!restreamAcik || !veri) return null;
                    if (veri.yayin_kapali) {
                        // Sunucu yayını kapalı görüyor: parça zorlama, kısa bekleyip senkronla yeniden dene.
                        restreamKaydiDuraklat(5000);
                        return null;
                    }
                    if (Array.isArray(veri.hesaplar)) {
                        sosyalHavuzRozetleriGuncelle(veri.hesaplar);
                    }
                    if (veri.vds_canli || veri.restream) {
                        if (iriunVideoCanli(restreamAkis)) {
                            restreamDurumYaz(veri.mesaj || 'VDS (94.102.2.52) üzerinden çoklu sosyal medya yayını canlı aktarılıyor.');
                        }
                        restreamYeniden = 0;
                    } else if (veri.mesaj && iriunVideoCanli(restreamAkis)) {
                        restreamDurumYaz(veri.mesaj);
                    }
                    if (veri.yeniden && restreamYeniden < 2) {
                        restreamYeniden += 1;
                        restreamKaydiYenile();
                    }
                    return null;
                });
            });
        }).catch(function () {});
    }

    function restreamKaydiYenile() {
        if (restreamKayit && restreamKayit.state !== 'inactive') {
            try { restreamKayit.stop(); } catch (e) {}
        }
        restreamKayit = null;
        restreamKaydiBaslat();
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

    const kameraBaglantilari = {};

    function kameraAdayi(aday) {
        if (!aday) return null;
        return aday.toJSON ? aday.toJSON() : aday;
    }

    function kameraBaglantiKapat(sid) {
        const pc = kameraBaglantilari[sid];
        if (!pc) return;
        try { pc.close(); } catch (e) {}
        delete kameraBaglantilari[sid];
    }

    function kameraYayininiKapat() {
        Object.keys(kameraBaglantilari).forEach(kameraBaglantiKapat);
        if (socket && socket.connected) socket.emit('kamera_yayin_bitti', { dukkan: CANLI_YAYIN_DUKKANI });
    }

    function kameraYayininiYenile() {
        if (!restreamAkis || !socket || !socket.connected) return;
        socket.emit('kamera_yayin_basla', { dukkan: CANLI_YAYIN_DUKKANI });
    }

    function kameraTeklifGonder(sid) {
        if (!sid || !restreamAkis || !window.RTCPeerConnection) return;
        kameraBaglantiKapat(sid);
        const pc = new RTCPeerConnection({ iceServers: buzSunuculari() });
        kameraBaglantilari[sid] = pc;
        restreamAkis.getTracks().forEach(function (iz) {
            pc.addTrack(iz, restreamAkis);
        });
        pc.onicecandidate = function (olay) {
            const candidate = kameraAdayi(olay.candidate);
            if (!candidate) return;
            socket.emit('kamera_buz', { hedef: sid, candidate: candidate });
        };
        pc.createOffer().then(function (teklif) {
            return pc.setLocalDescription(teklif);
        }).then(function () {
            if (!kameraBaglantilari[sid] || !pc.localDescription) return;
            socket.emit('kamera_teklif', {
                hedef: sid,
                sdp: { type: pc.localDescription.type, sdp: pc.localDescription.sdp }
            });
        }).catch(function () {
            kameraBaglantiKapat(sid);
        });
    }

    function kameraYayininiAc() {
        kameraYayininiYenile();
    }

    socket.on('kamera_izleyici', function (veri) {
        if (!veri || !veri.sid || !restreamAkis) return;
        kameraTeklifGonder(veri.sid);
    });
    socket.on('kamera_yanit', function (veri) {
        const pc = veri && kameraBaglantilari[veri.sid];
        if (!pc || !veri.sdp) return;
        pc.setRemoteDescription(veri.sdp).then(function () {
            const bekleyen = pc.__bekleyen || [];
            pc.__bekleyen = [];
            bekleyen.forEach(function (aday) {
                pc.addIceCandidate(aday).catch(function () {});
            });
        }).catch(function () {});
    });
    socket.on('kamera_buz', function (veri) {
        const pc = veri && kameraBaglantilari[veri.sid];
        if (!pc || !veri.candidate) return;
        if (!pc.remoteDescription) {
            pc.__bekleyen = pc.__bekleyen || [];
            pc.__bekleyen.push(veri.candidate);
            return;
        }
        pc.addIceCandidate(veri.candidate).catch(function () {});
    });
    socket.on('kamera_izleyici_ayrildi', function (veri) {
        if (veri && veri.sid) kameraBaglantiKapat(veri.sid);
    });

    function restreamKopruKapat() {
        restreamAcik = false;
        restreamImza = '';
        restreamDuraklatildi = false;
        kaynakKayipDeneme = 0;
        iriunDenemeJeton += 1; // yarıda kalan kamera denemeleri kapanmış köprüye akış bağlamasın
        iriunDenemeSuruyor = false;
        iriunBeklemeyiDurdur();
        kameraYayininiKapat();
        if (restreamKayit && restreamKayit.state !== 'inactive') {
            try { restreamKayit.stop(); } catch (e) {}
        }
        restreamKayit = null;
        if (restreamAkis) {
            restreamAkis.getTracks().forEach(function (iz) { try { iz.stop(); } catch (e) {} });
            restreamAkis = null;
        }
    }

    // Kaynak değişimi: kullanıcı başka kamera seçince seçim hatırlanır, canlıysa akış yeni kaynağa geçer.
    (function kameraKaynakDinleyicileri() {
        const kutu = document.getElementById('cyRestreamKamera');
        if (kutu && !kutu.dataset.kaynakDinleyici) {
            kutu.dataset.kaynakDinleyici = '1';
            kutu.addEventListener('change', function () {
                const oge = kutu.options[kutu.selectedIndex];
                const etiket = oge && kutu.value ? String(oge.textContent || '').replace(/^\(takılı değil\)\s*/, '') : '';
                kameraTercihYaz(kutu.value, etiket);
                kaynakKayipDeneme = 0;
                if (restreamAcik && iriunCanliMi() && iriunVideoCanli(restreamAkis)) iriunAkisiDusur();
            });
        }
        // Cihaz takılıp çıkarılınca listeyi tazele; kaynak bekleniyorsa 2 sn'lik döngüyü beklemeden hemen dene.
        if (navigator.mediaDevices && typeof navigator.mediaDevices.addEventListener === 'function') {
            navigator.mediaDevices.addEventListener('devicechange', function () {
                restreamCihazlariYukle();
                if (restreamAcik && iriunCanliMi() && !iriunVideoCanli(restreamAkis)) iriunYenidenDene();
            });
        }
    })();

    function dukkanEtiketi(kod) {
        const ad = (dukkanlar[kod] && dukkanlar[kod].ad) || kod || "";
        return "[" + String(ad).toUpperCase() + "]";
    }

    function rejiHedefKodu() {
        const secim = document.getElementById("rejiHedefDukkan");
        const deger = secim ? String(secim.value || "").trim().toLowerCase() : "";
        return deger || "tumu";
    }

    function adminAkisaSatirEkle(baslik, metin) {
        const sohbetKutusu = document.getElementById("adminCanliSohbetAlani");
        if (!sohbetKutusu) return;
        const bosUyari = document.getElementById("sohbetBosUyarisi");
        if (bosUyari) bosUyari.remove();
        toplamYorumSayisi++;
        const sayac = document.getElementById("yorumSayaci");
        if (sayac) sayac.innerText = toplamYorumSayisi + " Mesaj";
        const satir = document.createElement("div");
        satir.style.cssText = "background:#18202c; border-left:3px solid #34d399; padding:6px 10px; border-radius:4px; font-size:11px;";
        const ust = document.createElement("div");
        ust.style.cssText = "font-weight:bold; color:#34d399; margin-bottom:2px;";
        ust.textContent = baslik;
        const govde = document.createElement("div");
        govde.style.cssText = "color:#f8fafc; font-size:12px; word-break:break-word;";
        govde.textContent = metin;
        satir.appendChild(ust);
        satir.appendChild(govde);
        sohbetKutusu.appendChild(satir);
        sohbetKutusu.scrollTop = sohbetKutusu.scrollHeight;
    }

    // Gizli reji yalnız bas-konuşta sunucuya gider. Patron yayını ve Ses açıkken mikrofon doğrudan salona akar.
    const btnBasKonus = document.getElementById('btnBasKonus');
    let moderatorAkis = null;
    let moderatorBasili = false;
    let moderatorSira = 0;
    let patronYayinda = false;
    let digerRejiMute = false;
    let gizliRejiAkis = null;
    let gizliRejiKaydi = null;
    let patronTaniyici = null;
    let yayinKaydi = null;
    function moderatorMime() {
        const adaylar = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"];
        if (!window.MediaRecorder || !MediaRecorder.isTypeSupported) return "";
        for (let i = 0; i < adaylar.length; i++) {
            if (MediaRecorder.isTypeSupported(adaylar[i])) return adaylar[i];
        }
        return "";
    }

    function blobBase64(blob) {
        return new Promise(function (resolve) {
            const okuyucu = new FileReader();
            okuyucu.onloadend = function () {
                const sonuc = String(okuyucu.result || "");
                const im = sonuc.indexOf(";base64,");
                resolve(im >= 0 ? sonuc.slice(im + 8) : "");
            };
            okuyucu.onerror = function () { resolve(""); };
            okuyucu.readAsDataURL(blob);
        });
    }

    function rejiLogYaz(mesaj) {
        const sohbetKutusu = document.getElementById("adminCanliSohbetAlani");
        const yazi = String(mesaj || "[Gizli Reji Komutu İletildi]");
        if (!sohbetKutusu) {
            console.log(yazi);
            return;
        }
        const bosUyari = document.getElementById("sohbetBosUyarisi");
        if (bosUyari) bosUyari.remove();
        const satir = document.createElement("div");
        satir.style.cssText = "background:#18202c; border-left:3px solid #d4af37; padding:6px 10px; border-radius:4px; font-size:11px;";
        const baslik = document.createElement("div");
        baslik.style.cssText = "font-weight:bold; color:#d4af37; margin-bottom:2px;";
        baslik.textContent = "🎙️ [Gizli Reji]";
        const govde = document.createElement("div");
        govde.style.cssText = "color:#f8fafc; font-size:12px; word-break:break-word;";
        govde.textContent = yazi;
        satir.appendChild(baslik);
        satir.appendChild(govde);
        sohbetKutusu.appendChild(satir);
        sohbetKutusu.scrollTop = sohbetKutusu.scrollHeight;
    }

    function moderatorDilimiBaslat() {
        if (!moderatorBasili || !moderatorAkis || !window.MediaRecorder) return;
        audioChunks = [];
        let rec;
        try {
            rec = new MediaRecorder(moderatorAkis);
        } catch (e) {
            const mime = moderatorMime();
            rec = mime ? new MediaRecorder(moderatorAkis, { mimeType: mime }) : new MediaRecorder(moderatorAkis);
        }
        mediaRecorder = rec;
        rec.ondataavailable = function (ev) {
            if (ev.data && ev.data.size > 0) audioChunks.push(ev.data);
        };
        rec.onstop = function () {
            const parcalar = audioChunks.slice();
            audioChunks = [];
            const tur = (rec.mimeType || "audio/webm").indexOf("wav") >= 0 ? "audio/wav" : "audio/webm";
            const butun = new Blob(parcalar, { type: tur });
            if (moderatorAkis) {
                moderatorAkis.getTracks().forEach(function (track) { track.stop(); });
                moderatorAkis = null;
            }
            mediaRecorder = null;
            if (!butun.size || butun.size < 400) {
                rejiLogYaz("[Gizli Reji] Kayıt çok kısa veya sessiz. Mikrofonu basılı tutup net konuşun, sonra bırakın.");
                return;
            }
            const okuyucu = new FileReader();
            okuyucu.onloadend = function () {
                const sonuc = String(okuyucu.result || "");
                const im = sonuc.indexOf(";base64,");
                const base64Data = im >= 0 ? sonuc.slice(im + 8) : "";
                if (!base64Data) return;
                const oda = rejiHedefKodu();
                if (!base64Data || base64Data.length < 80) {
                    rejiLogYaz("[Gizli Reji] Kayıt boş veya çok kısa. Mikrofonu basılı tutup net konuşun, sonra bırakın.");
                    return;
                }
                socket.emit("reji_ses_komutu", {
                    audio: base64Data,
                    room: oda,
                    mime: tur,
                    gizli: true
                });
                console.log("[GİZLİ REJİ] Ses yalnız sunucuya gitti, boyut:", base64Data.length);
            };
            okuyucu.readAsDataURL(butun);
        };
        rec.start(250);
        console.log("[MIC] Kayıt başladı");
    }

    function digerRejiCanliSesiKapat(kapali) {
        digerRejiMute = !!kapali;
        if (typeof digerYayinSesIzleriniUygula === "function") digerYayinSesIzleriniUygula();
        if (socket) socket.emit('diger_reji_mikrofon_mute', { mute: !!kapali, dukkan: 'diger' });
    }

    async function gizliRejiAyriKayitBaslat(oda) {
        const hedefOda = oda || rejiHedefKodu();
        gizliRejiAkis = await navigator.mediaDevices.getUserMedia({ audio: true });
        if (!moderatorBasili) {
            gizliRejiAkis.getTracks().forEach(function (track) { track.stop(); });
            gizliRejiAkis = null;
            return;
        }
        const parcalar = [];
        let rec;
        try {
            rec = new MediaRecorder(gizliRejiAkis);
        } catch (e) {
            const mime = moderatorMime();
            rec = mime ? new MediaRecorder(gizliRejiAkis, { mimeType: mime }) : new MediaRecorder(gizliRejiAkis);
        }
        gizliRejiKaydi = rec;
        rec.ondataavailable = function (ev) {
            if (ev.data && ev.data.size > 0) parcalar.push(ev.data);
        };
        rec.onstop = function () {
            const tur = (rec.mimeType || 'audio/webm').indexOf('wav') >= 0 ? 'audio/wav' : 'audio/webm';
            const butun = new Blob(parcalar, { type: tur });
            if (gizliRejiAkis) {
                gizliRejiAkis.getTracks().forEach(function (track) { track.stop(); });
                gizliRejiAkis = null;
            }
            if (gizliRejiKaydi === rec) gizliRejiKaydi = null;
            if (!butun.size || butun.size < 400) {
                rejiLogYaz('[Gizli Reji] Kayıt çok kısa veya sessiz. Mikrofonu basılı tutup net konuşun, sonra bırakın.');
                return;
            }
            const okuyucu = new FileReader();
            okuyucu.onloadend = function () {
                const sonuc = String(okuyucu.result || '');
                const im = sonuc.indexOf(';base64,');
                const base64Data = im >= 0 ? sonuc.slice(im + 8) : '';
                if (!base64Data || base64Data.length < 80) {
                    rejiLogYaz('[Gizli Reji] Kayıt boş veya çok kısa. Mikrofonu basılı tutup net konuşun, sonra bırakın.');
                    return;
                }
                socket.emit('reji_ses_komutu', {
                    audio: base64Data,
                    room: hedefOda,
                    mime: tur,
                    gizli: true
                });
            };
            okuyucu.readAsDataURL(butun);
        };
        rec.start(250);
    }

    async function basKonusBaslat(e) {
        if (e) e.preventDefault();
        if (moderatorBasili) return;
        const hedef = rejiHedefKodu();
        const diger = hedef === 'diger';
        const digerIzleyici = diger || seciliDukkan === 'diger';
        moderatorBasili = true;
        if (digerIzleyici && (adminSesAcik || diger)) digerRejiCanliSesiKapat(true);
        if (patronYayinda) {
            try {
                await gizliRejiAyriKayitBaslat(hedef);
                if (!moderatorBasili) return;
                if (btnBasKonus) {
                    btnBasKonus.classList.add('kayit-aktif');
                    btnBasKonus.innerText = "🔴 Gizli reji... Bırakın!";
                }
            } catch (err) {
                moderatorBasili = false;
                digerRejiCanliSesiKapat(false);
                console.log("[MIC] Kayıt engeli:", err);
                alert("Mikrofon erişim izni verilmedi: " + err);
            }
            return;
        }
        try {
            moderatorAkis = await navigator.mediaDevices.getUserMedia({ audio: true });
            if (!moderatorBasili) {
                moderatorAkis.getTracks().forEach(function (track) { track.stop(); });
                moderatorAkis = null;
                if (digerRejiMute) digerRejiCanliSesiKapat(false);
                return;
            }
            moderatorDilimiBaslat();
            if (btnBasKonus) {
                btnBasKonus.classList.add('kayit-aktif');
                btnBasKonus.innerText = "🔴 Gizli reji... Bırakın!";
            }
        } catch (err) {
            moderatorBasili = false;
            if (digerRejiMute) digerRejiCanliSesiKapat(false);
            console.log("[MIC] Kayıt engeli:", err);
            alert("Mikrofon erişim izni verilmedi: " + err);
        }
    }

    function basKonusBitir() {
        if (digerRejiMute) digerRejiCanliSesiKapat(false);
        if (gizliRejiKaydi && gizliRejiKaydi.state === 'recording') {
            moderatorBasili = false;
            try { gizliRejiKaydi.stop(); } catch (e) {}
            if (btnBasKonus) {
                btnBasKonus.classList.remove('kayit-aktif');
                btnBasKonus.innerText = "🎙️ Bas-Konuş (Gizli Reji)";
            }
            if (patronYayinda && adminSesAcik) patronCanliSesiBaslat();
            return;
        }
        if (patronYayinda) {
            moderatorBasili = false;
            if (adminSesAcik) patronCanliSesiBaslat();
            return;
        }
        if (!moderatorBasili && !(mediaRecorder && mediaRecorder.state === "recording")) return;
        moderatorBasili = false;
        if (mediaRecorder && mediaRecorder.state === "recording") {
            try { mediaRecorder.stop(); } catch (e) {}
        } else if (moderatorAkis) {
            moderatorAkis.getTracks().forEach(function (track) { track.stop(); });
            moderatorAkis = null;
        }
        if (btnBasKonus) {
            btnBasKonus.classList.remove('kayit-aktif');
            btnBasKonus.innerText = "🎙️ Bas-Konuş (Gizli Reji)";
        }
    }

    function patronTanimaBaslat() {
        const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
        if (!Rec) return;
        patronTanimaDurdur();
        patronTaniyici = new Rec();
        patronTaniyici.lang = "tr-TR";
        patronTaniyici.continuous = true;
        patronTaniyici.interimResults = false;
        patronTaniyici.onresult = function (ev) {
            const sonuc = ev.results[ev.results.length - 1];
            if (!sonuc || !sonuc.isFinal) return;
            const metin = String((sonuc[0] && sonuc[0].transcript) || "").trim();
            if (metin.length < 2) return;
            socket.emit("patron_yayin_metni", { dukkan: rejiHedefKodu(), metin: metin });
        };
        patronTaniyici.onend = function () {
            if (!patronYayinda || !patronTaniyici) return;
            try { patronTaniyici.start(); } catch (e) {}
        };
        try { patronTaniyici.start(); } catch (e) {}
    }

    function patronTanimaDurdur() {
        if (!patronTaniyici) return;
        patronTaniyici.onend = null;
        try { patronTaniyici.stop(); } catch (e) {}
        patronTaniyici = null;
    }

    let patronSesKaynak = null;
    let patronSesIslem = null;
    let patronSesCtx = null;
    let patronPcmSira = 0;

    function pcmBase64(float32) {
        const n = float32.length;
        const bayt = new Uint8Array(n * 2);
        const gor = new DataView(bayt.buffer);
        for (let i = 0; i < n; i++) {
            let s = float32[i];
            if (s > 1) s = 1;
            else if (s < -1) s = -1;
            gor.setInt16(i * 2, s < 0 ? Math.round(s * 32768) : Math.round(s * 32767), true);
        }
        let ikili = "";
        for (let i = 0; i < bayt.length; i += 8192) {
            ikili += String.fromCharCode.apply(null, bayt.subarray(i, Math.min(i + 8192, bayt.length)));
        }
        return btoa(ikili);
    }

    function patronCanliSesDurdur() {
        if (yayinKaydi && yayinKaydi.state === "recording") {
            try { yayinKaydi.stop(); } catch (e) {}
        }
        yayinKaydi = null;
        if (patronSesIslem) {
            patronSesIslem.onaudioprocess = null;
            try { patronSesIslem.disconnect(); } catch (e) {}
            patronSesIslem = null;
        }
        if (patronSesKaynak) {
            try { patronSesKaynak.disconnect(); } catch (e) {}
            patronSesKaynak = null;
        }
        if (patronSesCtx) {
            const ctx = patronSesCtx;
            patronSesCtx = null;
            try { ctx.close(); } catch (e) {}
        }
    }

    function patronCanliSesiBaslat() {
        if (!patronYayinda || !adminSesAcik || !moderatorAkis || moderatorBasili) return;
        patronTanimaDurdur();
        if (patronSesIslem) return;
        const Ctx = window.AudioContext || window.webkitAudioContext;
        if (!Ctx || typeof Ctx.prototype.createScriptProcessor !== "function") {
            yayinDilimiBaslat();
            return;
        }
        try {
            patronSesCtx = new Ctx();
            const sessiz = patronSesCtx.createGain();
            sessiz.gain.value = 0;
            patronSesKaynak = patronSesCtx.createMediaStreamSource(moderatorAkis);
            patronSesIslem = patronSesCtx.createScriptProcessor(4096, 1, 1);
            patronPcmSira = 0;
            patronSesIslem.onaudioprocess = function (ev) {
                if (!patronYayinda || moderatorBasili) return;
                const hedef = rejiHedefKodu();
                if (hedef === "diger" && digerRejiMute) return;
                const ornek = ev.inputBuffer.getChannelData(0);
                let enerji = 0;
                for (let i = 0; i < ornek.length; i += 8) enerji += ornek[i] * ornek[i];
                if (enerji / Math.ceil(ornek.length / 8) < 0.0004) return;
                const b64 = pcmBase64(ornek);
                if (!b64) return;
                patronPcmSira += 1;
                socket.emit("moderator_ses_parcasi", {
                    dukkan: hedef,
                    parca: b64,
                    mime: "audio/pcm",
                    rate: patronSesCtx ? patronSesCtx.sampleRate : 48000,
                    seq: patronPcmSira,
                    sira: patronPcmSira
                });
            };
            patronSesKaynak.connect(patronSesIslem);
            patronSesIslem.connect(sessiz);
            sessiz.connect(patronSesCtx.destination);
            if (patronSesCtx.state === "suspended") patronSesCtx.resume().catch(function () {});
        } catch (e) {
            patronCanliSesDurdur();
            yayinDilimiBaslat();
        }
    }

    function yayinDilimiBaslat() {
        if (!patronYayinda || !moderatorAkis || !window.MediaRecorder) return;
        const mime = moderatorMime();
        let rec;
        try {
            rec = mime ? new MediaRecorder(moderatorAkis, { mimeType: mime }) : new MediaRecorder(moderatorAkis);
        } catch (e) {
            rec = new MediaRecorder(moderatorAkis);
        }
        yayinKaydi = rec;
        moderatorSira = 0;
        rec.ondataavailable = function (ev) {
            if (!patronYayinda || !ev.data || !ev.data.size) return;
            const hedef = rejiHedefKodu();
            if (hedef === "diger" && digerRejiMute) return;
            blobBase64(ev.data).then(function (b64) {
                const hedefSimdi = rejiHedefKodu();
                if (hedefSimdi === "diger" && digerRejiMute) return;
                if (!b64 || !patronYayinda) return;
                moderatorSira += 1;
                socket.emit("moderator_ses_parcasi", {
                    dukkan: rejiHedefKodu(),
                    parca: b64,
                    mime: rec.mimeType || mime || "audio/webm",
                    seq: moderatorSira,
                    sira: moderatorSira
                });
            });
        };
        rec.onstop = function () {
            if (yayinKaydi === rec) yayinKaydi = null;
        };
        rec.start(400);
    }

    async function patronYayininiAc() {
        if (moderatorBasili) basKonusBitir();
        try {
            moderatorAkis = await navigator.mediaDevices.getUserMedia({ audio: true });
            if (!patronYayinda) {
                moderatorAkis.getTracks().forEach(function (track) { track.stop(); });
                moderatorAkis = null;
                return;
            }
            if (typeof digerYayinSesIzleriniUygula === "function") digerYayinSesIzleriniUygula();
            patronTanimaDurdur();
            patronCanliSesiBaslat();
        } catch (err) {
            patronYayinda = false;
            alert("Mikrofon erişim izni verilmedi: " + err);
        }
    }

    function patronYayininiKapat() {
        patronTanimaDurdur();
        patronCanliSesDurdur();
        if (yayinKaydi && yayinKaydi.state === "recording") {
            try { yayinKaydi.stop(); } catch (e) {}
        }
        yayinKaydi = null;
        if (moderatorAkis) {
            moderatorAkis.getTracks().forEach(function (track) { track.stop(); });
            moderatorAkis = null;
        }
    }

    function patronModuAcKapa() {
        patronYayinda = !patronYayinda;
        const btn = document.getElementById("btnPatronYayin");
        if (btn) {
            btn.textContent = patronYayinda ? "Patron Yayında ●" : "Patron Yayında (Sürekli Canlı Dinleme)";
            btn.style.background = patronYayinda ? "#881337" : "";
        }
        if (patronYayinda) {
            patronYayininiAc();
            return;
        }
        patronYayininiKapat();
    }

    if (btnBasKonus) {
        btnBasKonus.addEventListener('mousedown', basKonusBaslat);
        btnBasKonus.addEventListener('touchstart', basKonusBaslat, { passive: false });
        btnBasKonus.addEventListener('mouseup', basKonusBitir);
        btnBasKonus.addEventListener('mouseleave', basKonusBitir);
        btnBasKonus.addEventListener('touchend', basKonusBitir);
        btnBasKonus.addEventListener('touchcancel', basKonusBitir);
    }

    const btnPatronYayin = document.getElementById("btnPatronYayin");
    if (btnPatronYayin) btnPatronYayin.addEventListener("click", patronModuAcKapa);

    // CANLI SOHBET VE MEZAT SUNUCUSU AKIŞI
    let sonAdminYorumImzalari = [];
    socket.on("yeni_canli_yorum", function(data) {
        const imza = [data && data.dukkan, data && data.zaman, data && data.kullanici, data && data.mesaj].join("|");
        if (imza && sonAdminYorumImzalari.indexOf(imza) !== -1) return;
        sonAdminYorumImzalari.push(imza);
        if (sonAdminYorumImzalari.length > 30) sonAdminYorumImzalari.shift();
        if (data && data.tur === "baglanti") {
            const onayKutusu = document.getElementById("adminCanliSohbetAlani");
            if (!onayKutusu) return;
            const bosOnay = document.getElementById("sohbetBosUyarisi");
            if (bosOnay) bosOnay.remove();
            toplamYorumSayisi++;
            const onaySayac = document.getElementById("yorumSayaci");
            if (onaySayac) onaySayac.innerText = toplamYorumSayisi + " Mesaj";
            const onaySatir = document.createElement("div");
            onaySatir.setAttribute("data-dukkan", String(data.dukkan || "").trim().toLowerCase());
            onaySatir.style.cssText = "background:#052e1a; border-left:3px solid #22c55e; padding:6px 10px; border-radius:4px; color:#bbf7d0; font-size:12px; font-weight:700;";
            onaySatir.textContent = data.mesaj || "";
            onayKutusu.appendChild(onaySatir);
            rejiSatiriniFiltrele(onaySatir);
            if (onaySatir.style.display !== "none") onayKutusu.scrollTop = onayKutusu.scrollHeight;
            return;
        }
        if (!data || typeof data !== "object") return;
        const sohbetKutusu = document.getElementById("adminCanliSohbetAlani");
        if (!sohbetKutusu) return;
        const bosUyari = document.getElementById("sohbetBosUyarisi");
        if (bosUyari) bosUyari.remove();

        toplamYorumSayisi++;
        const yorumSayaciEl = document.getElementById("yorumSayaci");
        if (yorumSayaciEl) yorumSayaciEl.innerText = toplamYorumSayisi + " Mesaj";

        const platformAd = data.platform || "Web";
        const rozet = platformSohbetRozeti(platformAd);
        if (data && data.havuz && data.rozet && String(data.rozet).indexOf(" - ") !== -1) {
            rozet.rozet.textContent = String(data.rozet);
        }
        const yeniSatir = document.createElement("div");
        yeniSatir.setAttribute("data-dukkan", String((data && data.dukkan) || "").trim().toLowerCase());
        yeniSatir.style.cssText = "background:#18202c; border-left:3px solid " + rozet.kenar + "; padding:6px 10px; border-radius:4px; box-shadow:0 1px 3px rgba(0,0,0,0.3); font-size:11px;";

        const ust = document.createElement("div");
        ust.style.cssText = "display:flex; justify-content:space-between; align-items:center; gap:6px; margin-bottom:2px;";
        const sol = document.createElement("span");
        sol.style.cssText = "font-weight:bold; color:#f8fafc; display:flex; align-items:center; gap:4px; flex-wrap:wrap;";
        sol.appendChild(rozet.rozet);
        if (data.dukkan) {
            const dukkan = document.createElement("span");
            dukkan.textContent = dukkanEtiketi(data.dukkan);
            dukkan.style.color = "#fde68a";
            sol.appendChild(dukkan);
        }
        const ad = document.createElement("span");
        ad.textContent = data.kullanici || "İzleyici";
        sol.appendChild(ad);
        const zaman = document.createElement("span");
        zaman.style.cssText = "font-size:10px; color:#94a3b8; white-space:nowrap;";
        zaman.textContent = data.zaman || "";
        ust.appendChild(sol);
        ust.appendChild(zaman);
        const govde = document.createElement("div");
        govde.style.cssText = "color:#f8fafc; font-size:12px; word-break:break-word;";
        govde.textContent = data.mesaj || "";
        yeniSatir.appendChild(ust);
        yeniSatir.appendChild(govde);

        sohbetKutusu.appendChild(yeniSatir);
        rejiSatiriniFiltrele(yeniSatir);
        if (yeniSatir.style.display !== "none") sohbetKutusu.scrollTop = sohbetKutusu.scrollHeight;
    });

    socket.on("reji_geri_bildirim", function (data) {
        rejiLogYaz((data && data.mesaj) || "[Gizli Reji Komutu İletildi]");
    });

    // YASAL VE HUKUKİ SÖZLEŞME İŞLEMLERİ
    function sozlesmeModalAc() {
        playClickSound();
        document.getElementById('modalSozlesmeler').style.display = 'flex';
        sozlesmeleriGetir();
    }

    function sozlesmeKaydet() {
        playClickSound();
        const ad = document.getElementById('soz_ad').value.trim();
        const tc = document.getElementById('soz_tc').value.trim();
        const tel = document.getElementById('soz_tel').value.trim();
        const urun = document.getElementById('soz_urun').value.trim();

        if (!ad || !tc || !tel || !urun) {
            return alert("Lütfen ad, TC, telefon ve ürün alanlarını doldurunuz!");
        }

        const veri = {
            ad_soyad: ad,
            tc: tc,
            tel: tel,
            iban: document.getElementById('soz_iban').value.trim(),
            kategori: document.getElementById('soz_kat').value.trim(),
            urun_adi: urun,
            tahmini_deger: document.getElementById('soz_deger').value,
            komisyon: document.getElementById('soz_komisyon').value,
            adres: document.getElementById('soz_adres').value.trim(),
            ekspertiz_notu: document.getElementById('soz_ekspertiz').value.trim()
        };

        fetch('/admin/sozlesme-ekle', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(veri)
        })
        .then(r => r.json())
        .then(res => {
            if (res.success) {
                alert("✅ Hukuki sözleşme oluşturuldu: " + res.sozlesme_no);
                document.getElementById('soz_ad').value = '';
                document.getElementById('soz_tc').value = '';
                document.getElementById('soz_tel').value = '';
                document.getElementById('soz_urun').value = '';
                sozlesmeleriGetir();
                sozlesmeBaskiAc(res.id);
            } else {
                alert("Hata: " + res.mesaj);
            }
        });
    }

    function sozlesmeleriGetir() {
        fetch('/admin/sozlesmeler-listele')
        .then(r => r.json())
        .then(res => {
            const tbody = document.getElementById('sozlesmeTabloBody');
            tbody.innerHTML = '';
            if (!res.sozlesmeler || res.sozlesmeler.length === 0) {
                tbody.innerHTML = '<tr><td colspan="7" style="text-align:center; color:#94a3b8;">Kayıtlı sözleşme yok.</td></tr>';
                return;
            }
            res.sozlesmeler.forEach(s => {
                let tr = document.createElement('tr');
                tr.innerHTML = `
                    <td><b style="color:var(--accent-gold);">${s.no}</b></td>
                    <td><b>${s.ad}</b></td>
                    <td>${s.tc} <br><small style="color:#94a3b8;">${s.tel}</small></td>
                    <td>${s.urun}</td>
                    <td style="color:#34d399; font-weight:bold;">${s.deger} TL</td>
                    <td><small>${s.tarih}</small></td>
                    <td>
                        <button onclick="sozlesmeBaskiAc(${s.id})" class="btn btn-blue btn-sm">🖨️ Yazdır</button>
                    </td>
                `;
                tbody.appendChild(tr);
            });
        });
    }

    function sozlesmeBaskiAc(id) {
        playClickSound();
        fetch(`/admin/sozlesme-detay/${id}`)
        .then(r => r.json())
        .then(res => {
            if (!res.success) return alert("Belge alınamadı.");
            const s = res.sozlesme;
            document.getElementById('baskiBelgeNo').innerText = s.no;
            document.getElementById('baskiTarih').innerText = s.tarih;
            document.getElementById('baskiAd').innerText = s.ad;
            document.getElementById('baskiTc').innerText = s.tc;
            document.getElementById('baskiTel').innerText = s.tel;
            document.getElementById('baskiAdres').innerText = s.adres || "-";
            document.getElementById('baskiIban').innerText = s.iban || "-";
            document.getElementById('baskiUrun').innerText = s.urun;
            document.getElementById('baskiKategori').innerText = s.kategori || "Antika";
            document.getElementById('baskiNot').innerText = s.ekspertiz_notu || "Kondisyon iyi, hasarsız.";
            document.getElementById('baskiDeger').innerText = s.deger + " TL";
            document.getElementById('baskiKomisyon').innerText = s.komisyon;

            document.getElementById('modalSozlesmeBaski').style.display = 'flex';
        });
    }

    function karekodModalAc() {
        playClickSound();
        const aktifUrl = `${window.location.origin}/?dukkan=${seciliDukkan}`;
        document.getElementById('karekodResim').src = `https://api.qrserver.com/v1/create-qr-code/?size=180x180&data=${encodeURIComponent(aktifUrl)}`;
        document.getElementById('karekodUrlMetni').innerText = aktifUrl;
        document.getElementById('modalKarekod').style.display = 'flex';
    }

    function karekodLinkKopyala() {
        playClickSound();
        const aktifUrl = `${window.location.origin}/?dukkan=${seciliDukkan}`;
        navigator.clipboard.writeText(aktifUrl).then(() => {
            alert("📋 Mezat linki panoya kopyalandı!");
        });
    }

    function dosyaSecildi(input) {
        if (!input.files || input.files.length === 0) return;
        for (let i = 0; i < input.files.length; i++) {
            if (medyaDosyaHavuzu.items.length >= 10) {
                alert("En fazla 10 medya dosyası yükleyebilirsiniz!");
                break;
            }
            medyaDosyaHavuzu.items.add(input.files[i]);
        }
        input.value = "";
        medyaArayuzunuGuncelle();
    }

    function medyaDosyasiSil(index) {
        playClickSound();
        medyaDosyaHavuzu.items.remove(index);
        medyaArayuzunuGuncelle();
    }

    function medyaArayuzunuGuncelle() {
        const listeDiv = document.getElementById('secilenDosyalarListesi');
        const sayiMetni = document.getElementById('medyaSayisiMetni');
        const toplam = medyaDosyaHavuzu.files.length;

        sayiMetni.innerText = `${toplam}/10 Seçildi`;

        if (toplam === 0) {
            listeDiv.innerHTML = '<span style="font-size: 11px; color: #64748b;">Henüz dosya eklenmedi.</span>';
            return;
        }

        let html = '';
        Array.from(medyaDosyaHavuzu.files).forEach((file, idx) => {
            let kisaAd = file.name.length > 18 ? file.name.substring(0, 15) + '...' : file.name;
            html += `
                <div class="medya-etiket">
                    <span>${kisaAd}</span>
                    <button type="button" onclick="medyaDosyasiSil(${idx})" title="Kaldır">✕</button>
                </div>
            `;
        });
        listeDiv.innerHTML = html;
    }

    function playClickSound() {
        try {
            if (!audioCtx) audioCtx = new (window.AudioContext || window.webkitAudioContext)();
            if (audioCtx.state === 'suspended') audioCtx.resume();
            const osc = audioCtx.createOscillator();
            const gain = audioCtx.createGain();
            osc.type = 'sine';
            osc.frequency.setValueAtTime(800, audioCtx.currentTime);
            gain.gain.setValueAtTime(0.15, audioCtx.currentTime);
            gain.gain.exponentialRampToValueAtTime(0.001, audioCtx.currentTime + 0.08);
            osc.connect(gain);
            gain.connect(audioCtx.destination);
            osc.start();
            osc.stop(audioCtx.currentTime + 0.08);
        } catch(e) {}
    }

    function copKutusunuAc() {
        playClickSound();
        document.getElementById('modalCopKutusu').style.display = 'flex';
        copVerileriniGetir();
    }

    function copKutusunuKapat() {
        playClickSound();
        document.getElementById('modalCopKutusu').style.display = 'none';
    }

    function copVerileriniGetir() {
        fetch('/cop-kutusu-listele')
            .then(r => r.json())
            .then(res => {
                if (!res.success) return;
                const urunDiv = document.getElementById('copUrunlerListesi');
                if (res.urunler.length === 0) {
                    urunDiv.innerHTML = '<p style="color:#888; padding:8px 0;">Çöp kutusunda ürün yok.</p>';
                } else {
                    let h = '<table><thead><tr><th>Lot</th><th>Ürün Adı</th><th>Fiyat</th><th>Silinme Tarihi</th><th>İşlem</th></tr></thead><tbody>';
                    res.urunler.forEach(u => {
                        h += `<tr>
                            <td>#${u.lot}</td>
                            <td>${u.ad}</td>
                            <td>${u.fiyat} TL</td>
                            <td>${u.silinme_tarihi}</td>
                            <td>
                                <button onclick="coptenGeriYukle('urun', ${u.id})" class="btn btn-green btn-sm">Geri Yükle</button>
                                <button onclick="coptenKaliciSil('urun', ${u.id})" class="btn btn-red btn-sm" style="margin-left:4px;">Kalıcı Sil</button>
                            </td>
                        </tr>`;
                    });
                    h += '</tbody></table>';
                    urunDiv.innerHTML = h;
                }

                const musDiv = document.getElementById('copMusterilerListesi');
                if (res.musteriler.length === 0) {
                    musDiv.innerHTML = '<p style="color:#888; padding:8px 0;">Çöp kutusunda müşteri yok.</p>';
                } else {
                    let mh = '<table><thead><tr><th>Ad Soyad</th><th>Telefon</th><th>Silinme Tarihi</th><th>İşlem</th></tr></thead><tbody>';
                    res.musteriler.forEach(m => {
                        mh += `<tr>
                            <td>${m.ad}</td>
                            <td>${m.tel}</td>
                            <td>${m.silinme_tarihi}</td>
                            <td>
                                <button onclick="coptenGeriYukle('musteri', ${m.id})" class="btn btn-green btn-sm">Geri Yükle</button>
                                <button onclick="coptenKaliciSil('musteri', ${m.id})" class="btn btn-red btn-sm" style="margin-left:4px;">Kalıcı Sil</button>
                            </td>
                        </tr>`;
                    });
                    mh += '</tbody></table>';
                    musDiv.innerHTML = mh;
                }

                document.getElementById('copSayisi').innerText = (res.urunler.length + res.musteriler.length);
            }).catch(() => {});
    }

    function coptenGeriYukle(tur, id) {
        playClickSound();
        if (!confirm('Bu kaydı geri yüklemek istediğinize emin misiniz?')) return;
        fetch('/cop-kutusundan-geri-yukle', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ tur: tur, id: id })
        }).then(r => r.json()).then(res => {
            alert(res.mesaj);
            copVerileriniGetir();
            adminUrunAra();
        });
    }

    function copKutusunuKaliciBosalt() {
        playClickSound();
        if (!confirm("DİKKAT: Çöp kutusundaki tüm ürünler veritabanından kalıcı silinecek. Geri yüklenemez. Onaylıyor musunuz?")) return;
        fetch("/cop-kutusunu-kalici-bosalt", { method: "POST" })
        .then(function (r) { return r.json(); })
        .then(function (res) {
            alert(res.mesaj || (res.success ? "Çöp kutusu boşaltıldı." : "Boşaltılamadı."));
            copVerileriniGetir();
            adminUrunAra();
        })
        .catch(function () {
            alert("Çöp kutusu boşaltılamadı.");
        });
    }

    function coptenKaliciSil(tur, id) {
        playClickSound();
        if (!confirm('DİKKAT: Bu kayıt veritabanından tamamen silinecek! Onaylıyor musunuz?')) return;
        fetch('/cop-kutusundan-kalici-sil', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ tur: tur, id: id })
        }).then(r => r.json()).then(res => {
            alert(res.mesaj);
            copVerileriniGetir();
        });
    }

    function sifreDegistirModalAc() {
        playClickSound();
        document.getElementById('modalSifreDegistir').style.display = 'flex';
    }

    function sifreDegistirModalKapat() {
        playClickSound();
        document.getElementById('modalSifreDegistir').style.display = 'none';
    }

    function sifreKaydet() {
        playClickSound();
        const eski = document.getElementById('txtEskiSifre').value;
        const yeni = document.getElementById('txtYeniSifre').value;
        if (!eski || !yeni) return alert('Lütfen tüm alanları doldurun.');

        fetch('/admin-sifre-degistir', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ eski_sifre: eski, yeni_sifre: yeni })
        }).then(r => r.json()).then(res => {
            alert(res.mesaj);
            if (res.success) sifreDegistirModalKapat();
        });
    }

    function adminCikisYap() {
        playClickSound();
        fetch('/admin-cikis-yap').then(() => { window.location.href = '/'; });
    }

    function platformSohbetRozeti(platformAd) {
        const ham = String(platformAd || "Web");
        const k = ham.toLocaleLowerCase("tr-TR");
        let etiket = ham;
        let bg = "#334155";
        let kenar = "#38bdf8";
        if (ham === "Mezat Sunucusu" || ham === "Canlı Sunucu") {
            etiket = ham;
            bg = "#d4af37";
            kenar = "#d4af37";
        } else if (k.indexOf("tiktok") >= 0) {
            etiket = "TikTok";
            bg = "linear-gradient(90deg,#06b6d4,#ef4444)";
            kenar = "#ef4444";
        } else if (k.indexOf("instagram") >= 0) {
            etiket = "Instagram";
            bg = "linear-gradient(90deg,#ec4899,#7c3aed)";
            kenar = "#ec4899";
        } else if (k.indexOf("facebook") >= 0) {
            etiket = "Facebook";
            bg = "#1877F2";
            kenar = "#1877F2";
        } else if (k.indexOf("youtube") >= 0) {
            etiket = "YouTube";
            bg = "#ef4444";
            kenar = "#ef4444";
        } else if (k.indexOf("web") >= 0) {
            etiket = "Web";
            bg = "#16a34a";
            kenar = "#16a34a";
        }
        const rozet = document.createElement("span");
        rozet.textContent = "[" + etiket + "]";
        rozet.style.cssText = "display:inline-block; padding:1px 6px; border-radius:999px; background:" + bg + "; color:#fff; font-weight:800; letter-spacing:0.2px;";
        return { rozet: rozet, kenar: kenar };
    }

    function tiktokBaglan() {
        playClickSound();
        const user = document.getElementById('tiktokUser').value.trim();
        if (!user) return alert('Lütfen TikTok kullanıcı adı girin!');
        const cy = document.getElementById('cyTiktok');
        if (cy) cy.value = user;
        sosyalKopru('tiktok', 'baslat');
    }

    function tiktokDurdur() {
        playClickSound();
        sosyalKopru('tiktok', 'durdur');
    }

    function otonomButonlariniCiz(aktif) {
        const baslat = document.getElementById('btnOtonomBaslat');
        const durdur = document.getElementById('btnOtonomDurdur');
        aktif = !!aktif;
        if (baslat) {
            baslat.style.display = aktif ? 'none' : 'inline-flex';
            baslat.textContent = 'Başlat ▶';
        }
        if (durdur) {
            durdur.style.display = aktif ? 'inline-flex' : 'none';
            durdur.textContent = 'Durdur ⏸';
        }
        const baslik = document.getElementById('otonomBaslikMetni');
        if (baslik) baslik.style.color = aktif ? 'var(--accent-green, #2ecc71)' : 'var(--accent-gold)';
    }

    function otonomKontrolGonder(durum, dukkan) {
        playClickSound();
        fetch('/api/admin/otonom-mezat-kontrol', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({ dukkan: dukkan, aktif: durum })
        })
        .then(function (r) {
            return r.text().then(function (yazi) {
                let res = null;
                try { res = yazi ? JSON.parse(yazi) : null; } catch (e) { res = null; }
                return { ok: r.ok, res: res };
            });
        })
        .then(function (paket) {
            const res = paket.res || {};
            if (!paket.ok || res.success !== true) {
                alert(res.mesaj || 'Otonom mezat işlemi tamamlanamadı.');
                veriCekAdmin(true);
                return;
            }
            if (dukkan === 'tumu') {
                Object.keys(dukkanlar).forEach(function (k) { otonomDurumlari[k] = durum; });
            } else {
                otonomDurumlari[seciliDukkan] = durum;
            }
            if (res.durumlar && typeof res.durumlar === 'object' && (!durum || dukkan !== 'tumu')) {
                Object.keys(res.durumlar).forEach(function (k) {
                    if (dukkan === 'tumu' || k === seciliDukkan) otonomDurumlari[k] = !!res.durumlar[k];
                });
            }
            otonomButonlariniCiz(!!otonomDurumlari[seciliDukkan]);
            alert(res.mesaj || 'İşlem tamam.');
        })
        .catch(function () {
            alert('Bağlantı hatası: otonom mezat isteği sunucuya ulaşamadı.');
        });
    }

    function otonomAyarla(durum) {
        otonomKontrolGonder(durum, seciliDukkan);
    }

    function tumunuOtonomAyarla(durum) {
        otonomKontrolGonder(durum, 'tumu');
    }

    socket.on('otonom_durum_degisti', function(data) {
        if (!data || !data.dukkan) return;
        otonomDurumlari[data.dukkan] = !!data.aktif;
        if (data.dukkan === seciliDukkan) otonomButonlariniCiz(!!data.aktif);
    });

    socket.on('otonom_hata', function(data) {
        const yer = data && data.dukkan ? data.dukkan + ': ' : '';
        alert(yer + ((data && data.mesaj) || 'Otonom döngü hata verdi.'));
    });

    function manuelKarUygula() {
        playClickSound();
        const alan = document.getElementById('manuelKarOrani');
        const oran = alan ? alan.value : '';
        if (!confirm('Yalnızca kendi eklediğiniz manuel ürünlere %' + oran + ' uygulanacak. XML ürünleri değişmez. Yanlışsa geri alınabilir. Onaylıyor musunuz?')) return;
        fetch('/api/manuel-kar', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ oran: oran })
        }).then(r => r.json()).then(data => {
            alert((data && data.mesaj) || 'İşlem tamamlanamadı.');
            if (data && data.success) adminUrunAra();
        }).catch(() => alert('Manuel kâr uygulanamadı.'));
    }

    function manuelKarGeriAl() {
        playClickSound();
        if (!confirm('Son manuel fiyat artışı geri alınsın mı? XML ürünleri değişmez.')) return;
        fetch('/api/manuel-kar', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ geri_al: true })
        }).then(r => r.json()).then(data => {
            alert((data && data.mesaj) || 'Geri alma tamamlanamadı.');
            if (data && data.success) adminUrunAra();
        }).catch(() => alert('Fiyatlar geri alınamadı.'));
    }

    let _tedarikcilerYuklendi = false;
    let _xmlKurallariYuklendi = false;

    function tedarikcileriYukleAdmin() {
        _tedarikcilerYuklendi = true;
        fetch('/admin/pazaryeri/api/veriler')
        .then(r => r.json())
        .then(d => {
            if(!d.tedarikciler) return;
            const tSelect = document.getElementById('tedarikci_id');
            const editTSelect = document.getElementById('edit_tedarikci_id');
            let options = '<option value="">-- Tedarikçi / Satıcı Seçin (Opsiyonel) --</option>';
            d.tedarikciler.forEach(t => {
                options += `<option value="${t.id}">${t.ad_soyad} (${t.telefon})</option>`;
            });
            if(tSelect) tSelect.innerHTML = options;
            if(editTSelect) editTSelect.innerHTML = '<option value="">-- Tedarikçi Yok --</option>' + options.replace('<option value="">-- Tedarikçi / Satıcı Seçin (Opsiyonel) --</option>', '');
        }).catch(()=>{ _tedarikcilerYuklendi = false; });
    }

    function kategorileriDoldurAdmin() {
        fetch('/kategoriler-listesi')
        .then(res => res.json())
        .then(data => {
            if (!data || data.length === 0) return;
            const filtreSelect = document.getElementById('kategoriFiltre');
            const dataList = document.getElementById('kategoriDatalist');
            let seciliFiltre = filtreSelect ? filtreSelect.value : '';
            if (filtreSelect) {
                filtreSelect.innerHTML = '<option value="">Tüm Kategoriler</option>';
                data.forEach(k => {
                    let opt = document.createElement('option');
                    opt.value = k; opt.innerText = k; filtreSelect.appendChild(opt);
                });
                if (seciliFiltre) filtreSelect.value = seciliFiltre;
            }
            if (dataList) {
                dataList.innerHTML = '';
                data.forEach(k => {
                    let opt = document.createElement('option');
                    opt.value = k; opt.innerText = k; dataList.appendChild(opt);
                });
            }
        }).catch(() => {});
    }

    window.onload = async function() {
        await dukkanlariYukleAdmin();

        const xmlKuralKutu = document.getElementById('xmlKuralKutu');
        if (xmlKuralKutu) {
            xmlKuralKutu.addEventListener('toggle', function () {
                if (xmlKuralKutu.open && !_xmlKurallariYuklendi) {
                    _xmlKurallariYuklendi = true;
                    if (typeof laboratuvarKurallariniGetir === 'function') laboratuvarKurallariniGetir();
                }
            });
        }
        const tedarikciSecim = document.getElementById('tedarikci_id');
        if (tedarikciSecim) {
            tedarikciSecim.addEventListener('focus', function () {
                if (!_tedarikcilerYuklendi) tedarikcileriYukleAdmin();
            }, { once: true });
        }

        // İkincil listeleri ilk açılış fırtınası oluşturmamak için kademeli yükle
        setTimeout(kategorileriDoldurAdmin, 900);
        setTimeout(digerSatisListesiniYenile, 1300);
        setTimeout(function () { if (typeof uyeleriYukle === 'function') uyeleriYukle(); }, 1700);
        setTimeout(function () { if (!_tedarikcilerYuklendi) tedarikcileriYukleAdmin(); }, 2300);
        setTimeout(function () { if (typeof sikayetleriGetir === 'function') sikayetleriGetir(); }, 2900);
        setTimeout(function () { if (typeof icerikPanelleriniYukle === 'function') icerikPanelleriniYukle(); }, 3400);
        setTimeout(function () { if (typeof xmlToptanciListesiniYukle === 'function') xmlToptanciListesiniYukle(); }, 3900);
        setTimeout(function () { if (typeof adminMuzikIstasyonlariniYukle === 'function') adminMuzikIstasyonlariniYukle(); }, 4300);
    };

    socket.on('yeni_sahne_urunu', function(urun) {
        if (urun && urun.dukkan === seciliDukkan) {
            document.getElementById('aktifUrunAdi').innerText = dukkanEtiketi(urun.dukkan) + ` LOT #${urun.lot} - ${urun.ad}`;
            document.getElementById('aktifFiyat').innerText = `${urun.guncel_fiyat || urun.fiyat} TL`;
            document.getElementById('aktifKazanan').innerText = urun.kazanan || "Yok";
            adminGorseliYaz(urun);
            const durumKutusu = document.getElementById('aktifDurum');
            durumKutusu.classList.remove('satildi-yazi');
            durumKutusu.innerText = urun.durum || "Bekliyor";
        }
    });

    let sonAdminPeyImza = "";
    socket.on('pey_guncellendi', function(data) {
        if (!adminOlayBirKez("pey_guncellendi", data)) return;
        if (!data || !data.dukkan) return;
        const imza = [data.dukkan, data.urun_id, data.pey, data.kazanan].join("|");
        if (imza === sonAdminPeyImza) return;
        sonAdminPeyImza = imza;
        const etiket = data.dukkan_etiket || dukkanEtiketi(data.dukkan);
        const kazanan = data.kazanan || data.ad || "Yok";
        const gercekPey = kazanan && String(kazanan).toLowerCase() !== "yok";
        const sonSatir = document.getElementById("sonGelenPey");
        if (sonSatir && gercekPey) {
            sonSatir.textContent = etiket + " " + kazanan + " — " + data.pey + " TL";
        }
        if (gercekPey) {
            adminAkisaSatirEkle(etiket + " Pey", kazanan + " — " + data.pey + " TL");
        }
        if (data.dukkan === seciliDukkan) {
            if (data.pey !== undefined) document.getElementById('aktifFiyat').innerText = data.pey + " TL";
            if (data.kazanan !== undefined) document.getElementById('aktifKazanan').innerText = (gercekPey ? etiket + " " : "") + (data.kazanan || "Yok");
        }
    });

    function adminDigerSayacYazisi(asama, ham) {
        const sn = Math.max(0, parseInt(ham, 10) || 0);
        if (asama === "pazarlik") {
            const yazi = Math.floor(sn / 60) + ":" + String(sn % 60).padStart(2, "0");
            return (sn > 60 ? "Pazarlık: " : "Karar: ") + yazi;
        }
        if (asama === "karar") return "Karar: " + String(sn).padStart(2, "0");
        return "";
    }

    socket.on('sayac_guncelle', function(data) {
        if (!adminOlayBirKez("sayac_guncelle", data)) return;
        if(data && data.dukkan === seciliDukkan && data.kalan !== undefined) {
            const durum = document.getElementById('aktifDurum');
            durum.classList.remove('satildi-yazi');
            const ham = parseInt(data.kalan_sure !== undefined ? data.kalan_sure : data.kalan, 10) || 0;
            if (seciliDukkan === "diger" && (data.asama === "pazarlik" || data.asama === "karar")) {
                if (adminKararZamanlayici) {
                    clearInterval(adminKararZamanlayici);
                    adminKararZamanlayici = null;
                }
                durum.innerText = adminDigerSayacYazisi(data.asama, ham);
                return;
            }
            if (data.asama === "karar") {
                adminKararSayaciniKur(ham, "karar");
                return;
            }
            if (adminKararZamanlayici) {
                clearInterval(adminKararZamanlayici);
                adminKararZamanlayici = null;
            }
            const gorunen = data.asama === "pazarlik" ? Math.max(0, ham - 60) : ham;
            const etiket = data.asama === 'pazarlik' ? 'Pazarlık' : 'Geri Sayım';
            durum.innerText = `${etiket}: ${gorunen} sn`;
        }
    });

    function adminGorseliYaz(urun) {
        const img = document.getElementById("aktifUrunGorsel");
        if (!img) return;
        const liste = urun && urun.fotograflar;
        const adres = (liste && liste.length) ? String(liste[0] || "") : "";
        if (!adres || /\.(mp4|webm|mov)(\?|$)/i.test(adres)) {
            img.style.display = "none";
            img.removeAttribute("src");
            return;
        }
        img.src = adres;
        img.style.display = "block";
    }

    function adminSahneyiUygula(data) {
        if (!data || data.dukkan !== seciliDukkan) return;
        const urun = data.aktif_urun;
        if (!urun) {
            adminCanliLotuTemizle();
            return;
        }
        const ad = document.getElementById("aktifUrunAdi");
        const fiyat = document.getElementById("aktifFiyat");
        const kazanan = document.getElementById("aktifKazanan");
        if (ad) ad.innerText = dukkanEtiketi(data.dukkan) + " LOT #" + (urun.lot || "") + " - " + (urun.ad || "");
        if (fiyat) fiyat.innerText = (data.pey || urun.guncel_fiyat || urun.fiyat || 0) + " TL";
        if (kazanan) kazanan.innerText = data.kazanan || urun.kazanan || "Yok";
        adminGorseliYaz(urun);
        const ham = parseInt(data.kalan_sure !== undefined ? data.kalan_sure : data.kalan, 10) || 0;
        if (seciliDukkan === "diger" && (data.asama === "pazarlik" || data.asama === "karar")) {
            if (adminKararZamanlayici) {
                clearInterval(adminKararZamanlayici);
                adminKararZamanlayici = null;
            }
            const durum = document.getElementById("aktifDurum");
            if (durum) durum.innerText = adminDigerSayacYazisi(data.asama, ham);
        } else if (data.asama === "karar") {
            adminKararSayaciniKur(ham, "karar");
        } else {
            const durum = document.getElementById("aktifDurum");
            const gorunen = data.asama === "pazarlik" ? Math.max(0, ham - 60) : ham;
            if (durum) durum.innerText = (data.asama === "pazarlik" ? "Pazarlık: " : "Durum: ") + gorunen + " sn";
        }
    }

    socket.on("sahne_durumu", function (data) {
        if (!adminOlayBirKez("sahne_durumu", data)) return;
        adminSahneyiUygula(data);
    });

    socket.on('pazarlik_kapandi', function(data) {
        if (!adminOlayBirKez("pazarlik_kapandi", data)) return;
        if (!data || data.dukkan !== seciliDukkan) return;
        const durum = document.getElementById('aktifDurum');
        if (durum) {
            durum.classList.remove('satildi-yazi');
            durum.innerText = data.mesaj || 'Pazarlık bitti, son karar süresi başladı';
        }
        if (data.pey !== undefined) document.getElementById('aktifFiyat').innerText = `${data.pey} TL`;
        document.getElementById('aktifKazanan').innerText = 'Yok';
    });

    let digerSatisKayitlari = [];
    const digerPlatformRenk = {
        Web: "#334155",
        TikTok: "#111827",
        Instagram: "#9d174d",
        Facebook: "#1d4ed8"
    };

    function adminKumbaraTl(deger) {
        return Math.round(Number(deger) || 0).toLocaleString("tr-TR") + " TL";
    }

    function digerSatisListesiniCiz() {
        const liste = document.getElementById("digerSatisListesi");
        const sayac = document.getElementById("digerSatisSayac");
        if (sayac) sayac.textContent = digerSatisKayitlari.length + " satış";
        if (!liste) return;
        liste.innerHTML = "";
        if (!digerSatisKayitlari.length) {
            const bos = document.createElement("div");
            bos.style.cssText = "font-size:11px; color:#64748b;";
            bos.textContent = "Henüz canlı satış yok.";
            liste.appendChild(bos);
            return;
        }
        digerSatisKayitlari.forEach(function (kayit) {
            const satir = document.createElement("div");
            satir.style.cssText = "background:#0f141c; border:1px solid #334155; border-radius:6px; padding:6px; display:flex; flex-direction:column; gap:4px;";
            const ust = document.createElement("div");
            ust.style.cssText = "display:flex; justify-content:space-between; gap:6px; align-items:flex-start;";
            const sol = document.createElement("div");
            sol.style.cssText = "min-width:0; font-size:11px; color:#f8fafc; line-height:1.35;";
            const baslik = document.createElement("div");
            baslik.style.fontWeight = "800";
            baslik.textContent = "Lot #" + (kayit.lot_no !== undefined && kayit.lot_no !== "" ? kayit.lot_no : "-") + " · " + (kayit.urun_adi || "Eser");
            const alt = document.createElement("div");
            alt.style.cssText = "display:flex; flex-wrap:wrap; gap:4px; align-items:center; margin-top:2px;";
            const ad = document.createElement("span");
            ad.textContent = kayit.kazanan_adi || "Yok";
            const rozet = document.createElement("span");
            const platform = kayit.kazanan_platform || "Web";
            rozet.textContent = platform;
            rozet.style.cssText = "font-size:10px; font-weight:800; color:#fff; border-radius:999px; padding:1px 6px; background:" + (digerPlatformRenk[platform] || "#334155") + ";";
            const tutar = document.createElement("span");
            tutar.style.color = "#fef08a";
            tutar.textContent = (kayit.son_fiyat != null ? kayit.son_fiyat : 0) + " TL";
            const saat = document.createElement("span");
            saat.style.color = "#94a3b8";
            saat.textContent = kayit.saat || "";
            const durum = document.createElement("span");
            durum.style.color = kayit.durum === "Ödendi" ? "#86efac" : "#fdba74";
            durum.textContent = kayit.durum || "Ödeme Bekliyor";
            alt.appendChild(ad);
            alt.appendChild(rozet);
            alt.appendChild(tutar);
            alt.appendChild(saat);
            alt.appendChild(durum);
            sol.appendChild(baslik);
            sol.appendChild(alt);
            const sepet = kayit.sepet;
            if (sepet && Number(sepet.urun_sayisi) > 1) {
                const ozet = document.createElement("div");
                ozet.style.cssText = "font-size:10px; color:#86efac; line-height:1.35; margin-top:2px;";
                ozet.textContent = "Birleşik sepet: " + sepet.urun_sayisi
                    + " ürün · Toplam " + adminKumbaraTl(sepet.toplam_tutar)
                    + " · " + (sepet.kargo_destek_etiket || "Paylaşım ve beğeni kargo desteği (kargo bedeli)") + ": " + adminKumbaraTl(sepet.kargo_destegi)
                    + " · Ödenecek Net: " + adminKumbaraTl(sepet.net_odenecek);
                sol.appendChild(ozet);
            }
            ust.appendChild(sol);
            satir.appendChild(ust);
            const dugmeler = document.createElement("div");
            dugmeler.style.cssText = "display:flex; gap:4px;";
            const wp = document.createElement("button");
            wp.type = "button";
            wp.className = "btn btn-sm";
            wp.style.cssText = "background:#128C7E; color:#fff; flex:1;";
            wp.textContent = "WhatsApp Mesajı Kopyala / Gönder";
            wp.addEventListener("click", function () { digerSatisWhatsapp(kayit.id, wp); });
            const oden = document.createElement("button");
            oden.type = "button";
            oden.className = "btn btn-sm btn-green";
            oden.textContent = kayit.durum === "Ödendi" ? "Ödendi" : "Ödendi İşaretle";
            oden.disabled = kayit.durum === "Ödendi";
            oden.addEventListener("click", function () { digerSatisOdendi(kayit.id); });
            dugmeler.appendChild(wp);
            dugmeler.appendChild(oden);
            satir.appendChild(dugmeler);
            liste.appendChild(satir);
        });
    }

    function digerSatisListesiniYenile() {
        fetch("/api/diger/satis-kayitlari", { credentials: "same-origin" })
            .then(function (r) { return r.json(); })
            .then(function (data) {
                digerSatisKayitlari = (data && data.kayitlar) || [];
                digerSatisListesiniCiz();
            })
            .catch(function () {});
    }

    function digerSatisWhatsapp(id, dugme) {
        const kayit = digerSatisKayitlari.find(function (satir) { return String(satir.id) === String(id); });
        if (!kayit) return;
        const metin = kayit.mesaj || "";
        const ac = function () {
            const tel = String(kayit.telefon || "").replace(/\D/g, "");
            const url = tel.length >= 10
                ? ("https://wa.me/" + tel + "?text=" + encodeURIComponent(metin))
                : ("https://wa.me/?text=" + encodeURIComponent(metin));
            window.open(url, "_blank", "noopener");
        };
        const onceki = dugme ? dugme.textContent : "";
        if (dugme) dugme.textContent = "Kopyalandı";
        const geri = function () {
            if (dugme) setTimeout(function () { dugme.textContent = onceki; }, 1200);
            ac();
        };
        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(metin).then(geri).catch(geri);
            return;
        }
        geri();
    }

    function digerSatisOdendi(id) {
        fetch("/api/diger/satis-odendi", {
            method: "POST",
            credentials: "same-origin",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ id: id })
        }).then(function (r) { return r.json(); }).then(function () {
            digerSatisListesiniYenile();
        }).catch(function () {});
    }

    socket.on('urun_satildi_erken', function(data) {
        if (!adminOlayBirKez("urun_satildi_erken", data)) return;
        if (data && data.dukkan === "diger") digerSatisListesiniYenile();
        if (!data || data.dukkan !== seciliDukkan) return;
        const detay = document.getElementById('pazarlikPopupDetay');
        if (detay) detay.innerText = data.mesaj || 'Pazarlık Başarılı - Ürün Satıldı!';
        const pop = document.getElementById('pazarlikPopup');
        if (pop) pop.classList.add('acik');
        adminCanliLotuTemizle();
    });

    socket.on('admin_satis_guncelle', function (data) {
        if (!data || data.dukkan === "diger") digerSatisListesiniYenile();
        veriCekAdmin();
        if (typeof adminUrunAra === "function") adminUrunAra();
        if (seciliDukkan === "diger" && typeof digerHavuzYukle === "function") digerHavuzYukle();
    });

    socket.on('sayac_bitti', function(data) {
        if (!adminOlayBirKez("sayac_bitti", data)) return;
        if (data && data.dukkan === "diger" && data.satildi_mi) digerSatisListesiniYenile();
        if(data && data.dukkan === seciliDukkan) {
            document.getElementById('aktifDurum').innerText = data.satildi_mi ? "Satıldı — sıradaki ürün hazırlanıyor" : "Pas — yeni ürün bekleniyor";
            setTimeout(() => {
                veriCekAdmin();
                adminUrunAra();
                if (seciliDukkan === "diger" && typeof digerHavuzYukle === "function") digerHavuzYukle();
            }, 1000);
        }
    });

    socket.on('sahne_bosta', function(data) {
        if (!adminOlayBirKez("sahne_bosta", data)) return;
        if (!data || data.dukkan !== seciliDukkan) return;
        adminCanliLotuTemizle();
        const durum = document.getElementById('aktifDurum');
        if (durum) durum.innerText = data.mesaj || "Sıradaki ürün hazırlanıyor...";
    });

    socket.on('yeni_urun_sahneye_alindi', function(data) {
        if (!data || data.dukkan !== seciliDukkan) return;
        const durum = document.getElementById('aktifDurum');
        if (durum) {
            durum.classList.remove('satildi-yazi');
            durum.innerText = "Bekliyor";
        }
    });

    function ipMaskele(ip) {
        const s = String(ip || '').trim();
        return (s && s !== '-') ? '***.***.***' : '-';
    }

    function onayBekleyenSatiriEkle(m) {
        const onayListesi = document.getElementById('onayBekleyenlerListesi');
        if (!onayListesi || !m || !m.id) return;
        if (document.getElementById('bekleyen-satir-' + m.id)) return;
        if ((onayListesi.textContent || '').indexOf('yok') !== -1) onayListesi.innerHTML = '';
        const div = document.createElement('div');
        div.className = 'item-row';
        div.id = 'bekleyen-satir-' + m.id;
        div.innerHTML = `
            <span><b>${m.ad}</b> (${m.tel}) <small style="color:#94a3b8;">IP: ${ipMaskele(m.ip)}</small></span>
            <div class="actions">
                <button class="btn btn-green btn-sm" onclick="musteriDurumDegistir(${m.id}, 'onayli')">Onayla</button>
                <button class="btn btn-red btn-sm" onclick="musteriDurumDegistir(${m.id}, 'engellendi')">Banla</button>
                <button class="btn btn-red btn-sm" onclick="musteriSil(${m.id})">Sil</button>
            </div>
        `;
        onayListesi.prepend(div);
        const rozet = document.getElementById('bekleyenSayisiRozet');
        const adet = onayListesi.querySelectorAll('.item-row').length;
        if (rozet) rozet.innerText = adet + ' Bekleyen';
    }

    function elestiriSatiriEkle(k) {
        const tablo = document.getElementById('sikayetOneriTablo');
        if (!tablo || !k) return;
        if ((tablo.textContent || '').indexOf('bulunmuyor') !== -1) tablo.innerHTML = '';
        const kaynak = k.kaynak || 'elestiri';
        const tr = document.createElement('tr');
        tr.innerHTML = `
            <td>${k.tarih || '-'}</td>
            <td><b>${k.musteri_adi || 'Misafir'}</b></td>
            <td><span style="color:#38bdf8;">${k.tur || 'Eleştiri'}</span></td>
            <td><b>${k.konu || '-'}:</b> ${k.mesaj || ''}</td>
            <td><small>${ipMaskele(k.ip)}</small></td>
            <td>
                <span style="color:#d4af37; font-weight:bold;">${k.durum || 'Yeni'}</span>
                <button class="btn btn-green btn-sm" style="margin-left:4px;" onclick="itirazDuzeltBildir(${k.id}, '${kaynak}')">✅ Düzelt & Bildir</button>
                <button class="btn btn-red btn-sm" style="margin-left:2px;" onclick="sikayetSil(${k.id}, '${kaynak}')">Sil</button>
            </td>
        `;
        tablo.prepend(tr);
    }

    socket.on('yeni_elestiri', elestiriSatiriEkle);

    socket.on('izleyici_sayisi_guncelle', function(data) {
        if(data && data.dukkan === seciliDukkan && data.sayi !== undefined) {
            document.getElementById('izleyiciSayisi').innerText = data.sayi;
        }
    });

    let _adminAramaController = null;

    function _adminHavuzEsc(metin) {
        if (typeof htmlKacis === 'function') return htmlKacis(metin);
        return String(metin === undefined || metin === null ? '' : metin)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    }

    function _adminAramaHatasiBas(liste, mesaj, renk) {
        if (!liste) return;
        const yazi = _adminHavuzEsc(mesaj || 'Ürünler yüklenemedi.');
        liste.innerHTML = `<div style="color:${renk || '#ef4444'}; font-size:12px; padding:6px; display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap;"><span>${yazi}</span><button type="button" class="btn btn-blue btn-sm" onclick="adminUrunAra(1)">🔄 Yeniden Dene</button></div>`;
    }

    function adminUrunAra(deneme) {
        clearTimeout(adminAramaTimer);
        const gecikme = deneme ? 50 : 200;
        adminAramaTimer = setTimeout(() => {
            const aramaEl = document.getElementById('adminAramaInput');
            const katEl = document.getElementById('kategoriFiltre');
            const liste = document.getElementById('urunlerArsivListesi');
            if (!liste) return;

            const arama = aramaEl ? (aramaEl.value || '').trim() : '';
            const seciliKategori = katEl ? (katEl.value || '').trim() : '';
            const aktifKod = encodeURIComponent(seciliDukkan || 'gumus');

            if (_adminAramaController) {
                try { _adminAramaController.abort(); } catch (e) {}
            }
            const ctrl = (typeof AbortController !== 'undefined') ? new AbortController() : null;
            _adminAramaController = ctrl;
            let zamanAsimiOldu = false;
            const zamanAsimi = ctrl ? setTimeout(() => {
                zamanAsimiOldu = true;
                try { ctrl.abort(); } catch (e) {}
            }, 8000) : null;

            liste.innerHTML = '<div style="color: #94a3b8; font-size: 12px; padding: 6px;">Aranıyor...</div>';

            const url = `/admin/urun-ara?dukkan=${aktifKod}&arama=${encodeURIComponent(arama)}&kategori=${encodeURIComponent(seciliKategori)}&limit=100`;
            fetch(url, {
                credentials: 'same-origin',
                cache: 'no-store',
                headers: { 'Accept': 'application/json' },
                signal: ctrl ? ctrl.signal : undefined
            })
                .then(async res => {
                    const icerikTipi = (res.headers && res.headers.get('content-type')) || '';
                    if (res.status === 401 || res.status === 403 || res.redirected || icerikTipi.indexOf('application/json') === -1) {
                        throw new Error(res.status === 401 || res.status === 403 ? 'Oturum süresi doldu, sayfayı yenileyin.' : `Sunucu geçersiz yanıt döndü (HTTP ${res.status}).`);
                    }
                    const data = await res.json();
                    if (!res.ok) {
                        throw new Error((data && (data.hata || data.mesaj)) || `HTTP ${res.status}`);
                    }
                    return data;
                })
                .then(data => {
                    if (ctrl && _adminAramaController !== ctrl) return;
                    liste.innerHTML = "";
                    if (!data || data.success === false) {
                        const hataMetni = (data && (data.hata || data.mesaj)) || 'Ürünler yüklenemedi.';
                        _adminAramaHatasiBas(liste, hataMetni, '#f59e0b');
                        tumArsivUrunleri = [];
                        return;
                    }
                    const urunler = Array.isArray(data.urunler) ? data.urunler : [];
                    if (urunler.length === 0) {
                        liste.innerHTML = '<div style="color: #94a3b8; font-size: 12px; padding: 6px;">Bu dükkanda ürün bulunamadı.</div>';
                        tumArsivUrunleri = [];
                        return;
                    }
                    tumArsivUrunleri = urunler;

                    urunler.forEach(u => {
                        let div = document.createElement('div');
                        div.className = 'item-row';
                        const stokSayisi = (u.stok_adedi === undefined || u.stok_adedi === null) ? 1 : u.stok_adedi;
                        div.innerHTML = `
                            <span><b>Lot #${_adminHavuzEsc(u.lot)}</b> - ${_adminHavuzEsc(u.ad)} (${_adminHavuzEsc(u.fiyat)} TL) <small style="color:#94a3b8;">[${_adminHavuzEsc(u.kategori || 'Genel')}]</small> <small style="color:#86efac;">Stok: ${_adminHavuzEsc(stokSayisi)} Adet</small></span>
                            <div class="actions">
                                <button class="btn btn-sm" style="background:#0284c7; color:#fff;" onclick="urunOnizleModalAc(${Number(u.id)})">👁️ Gör</button>
                                <button class="btn btn-blue btn-sm" onclick="sahneyeAl(${Number(u.id)})">🎬 Sahneye Al</button>
                                <button class="btn btn-yellow btn-sm" onclick="duzenleModalAc(${Number(u.id)})">✏️ Düzenle</button>
                                <button class="btn btn-red btn-sm" onclick="urunSil(${Number(u.id)})">Sil</button>
                            </div>
                        `;
                        liste.appendChild(div);
                    });
                })
                .catch(err => {
                    if (ctrl && _adminAramaController !== ctrl) return;
                    if (err && err.name === 'AbortError' && !zamanAsimiOldu) return;
                    const mesaj = zamanAsimiOldu
                        ? 'Ürün listesi 8 sn içinde yanıt vermedi (zaman aşımı).'
                        : ((err && err.message) ? err.message : 'Arama hatası!');
                    _adminAramaHatasiBas(liste, mesaj, '#ef4444');
                })
                .finally(() => {
                    if (zamanAsimi) clearTimeout(zamanAsimi);
                });
        }, gecikme);
    }

    function isVideoUrl(url) {
        const metin = String(url || "").toLowerCase();
        return metin.indexOf(".mp4") !== -1
            || metin.indexOf(".webm") !== -1
            || metin.indexOf(".mov") !== -1
            || metin.indexOf(".m4v") !== -1;
    }

    function onizlemeVideoMu(url) {
        if (isVideoUrl(url)) return true;
        return /\.ogg(\?|#|$)/i.test(String(url || "").split("?")[0]);
    }

    function onizlemeMedyaAdresi(url) {
        const temiz = String(url || "").trim();
        if (/^https?:\/\//i.test(temiz)) return temiz;
        try {
            return encodeURI(temiz);
        } catch (e) {
            return temiz;
        }
    }

    function onizlemeVideoKaynagi(urun) {
        const video = String((urun && urun.video) || "").trim();
        if (video) return video;
        const fotolar = (urun && urun.fotograflar) || [];
        for (let i = 0; i < fotolar.length; i++) {
            const adres = String(fotolar[i] || "").trim();
            if (onizlemeVideoMu(adres)) return adres;
        }
        return "";
    }

    function urunOnizleModalAc(urunId) {
        playClickSound();
        const urun = tumArsivUrunleri.find(u => String(u.id) === String(urunId));
        if (!urun) return alert("Ürün detayları alınamadı!");

        document.getElementById('prevLotBaslik').innerText = `🔍 Lot #${urun.lot} Önizleme`;
        document.getElementById('prevUrunAdi').innerText = urun.ad;
        
        let dukkanAdi = dukkanlar[urun.dukkan] ? dukkanlar[urun.dukkan].ad : (urun.dukkan || seciliDukkan);
        document.getElementById('prevDukkan').innerText = dukkanAdi;
        document.getElementById('prevKategori').innerText = urun.kategori || "Genel";
        document.getElementById('prevFiyat').innerText = `${urun.fiyat} TL`;
        
        const hemenAl = (urun.hemen_al_fiyat !== undefined && urun.hemen_al_fiyat > 0) ? urun.hemen_al_fiyat : (urun.hemen_al_fiyati || 0);
        if (hemenAl > 0) {
            document.getElementById('prevHemenAl').innerText = `${hemenAl} TL`;
            document.getElementById('prevHemenAlSatir').style.display = 'inline';
        } else {
            document.getElementById('prevHemenAlSatir').style.display = 'none';
        }

        document.getElementById('prevTanitim').innerText = urun.tanitim_yazisi || urun.aciklama || "Açıklama girilmemiş.";

        const medyaAlani = document.getElementById('prevMedyaAlani');
        medyaAlani.innerHTML = "";

        const videoKaynak = onizlemeVideoKaynagi(urun);
        const ilkGorsel = (urun.fotograflar && urun.fotograflar.length > 0) ? String(urun.fotograflar[0] || "").trim() : "";
        const onizlemeSrc = videoKaynak || ilkGorsel;
        if (onizlemeSrc && (videoKaynak || isVideoUrl(onizlemeSrc))) {
            const src = onizlemeMedyaAdresi(onizlemeSrc);
            medyaAlani.innerHTML = `<video src="${src}" controls autoplay loop playsinline style="width:100%; max-height:360px; object-fit:contain;"></video>`;
            const v = medyaAlani.querySelector('video');
            if (v) { v.muted = false; v.load(); v.play().catch(()=>{}); }
        } else if (ilkGorsel) {
            const img = document.createElement('img');
            img.src = onizlemeMedyaAdresi(ilkGorsel);
            medyaAlani.appendChild(img);
        } else {
            medyaAlani.innerHTML = '<span style="color:#64748b; font-size:12px;">📷 Bu ürüne ait görsel bulunmuyor.</span>';
        }

        const sahneBtn = document.getElementById('btnPrevSahneyeAl');
        sahneBtn.onclick = function() {
            sahneyeAl(urun.id);
            modalKapat('modalUrunOnizle');
        };

        document.getElementById('modalUrunOnizle').style.display = 'flex';
    }

    let veriIstekNo = 0;
    function veriCekAdmin(zorla) {
        if (yukleniyorMu && !zorla) return Promise.resolve();
        yukleniyorMu = true;
        sonVeriCekmeZamani = Date.now();
        const istek = ++veriIstekNo;
        const istenenDukkan = seciliDukkan;

        return fetch(`/durum-getir?dukkan=${istenenDukkan}`)
        .then(res => res.json())
        .then(data => {
            if (istek !== veriIstekNo || istenenDukkan !== seciliDukkan) return;
            if (data && typeof data.otonom_aktif !== "undefined") {
                otonomDurumlari[istenenDukkan] = !!data.otonom_aktif;
                otonomButonlariniCiz(!!data.otonom_aktif);
            }
            if(data.aktif_urun) {
                document.getElementById('aktifUrunAdi').innerText = dukkanEtiketi(istenenDukkan) + ` LOT #${data.aktif_urun.lot} - ${data.aktif_urun.ad}`;
                document.getElementById('aktifFiyat').innerText = `${data.pey || data.aktif_urun.guncel_fiyat || data.aktif_urun.fiyat} TL`;
                const kazananYazi = data.kazanan || "Yok";
                document.getElementById('aktifKazanan').innerText = kazananYazi;
                const sonSatir = document.getElementById("sonGelenPey");
                if (sonSatir && String(kazananYazi).toLowerCase() !== "yok") {
                    sonSatir.textContent = dukkanEtiketi(istenenDukkan) + " " + kazananYazi + " — " + (data.pey || data.aktif_urun.guncel_fiyat || data.aktif_urun.fiyat) + " TL";
                }
                document.getElementById('aktifDurum').innerText = data.durum;
            } else {
                document.getElementById('aktifUrunAdi').innerText = "Sahnede aktif ürün yok";
                document.getElementById('aktifFiyat').innerText = "0 TL";
                document.getElementById('aktifKazanan').innerText = "Yok";
                const bosDurum = document.getElementById('aktifDurum');
                bosDurum.classList.remove('satildi-yazi');
                bosDurum.innerText = "Bekliyor";
            }

            if(data.on_teklifler) {
                tumOnTeklifler = data.on_teklifler;
                let liste = document.getElementById('onTekliflerListesi');
                liste.innerHTML = "";
                if(data.on_teklifler.length === 0) {
                    liste.innerHTML = '<div style="color: #94a3b8; font-size: 12px;">Bu dükkanda henüz gelen ön teklif yok...</div>';
                } else {
                    data.on_teklifler.forEach((ot, index) => {
                        let div = document.createElement('div');
                        div.className = 'item-row';
                        div.innerHTML = `
                            <span><b>Lot #${ot.lot}</b> (${ot.urun_adi}) - <b>${ot.musteri_adi}</b>: <span style="color:#34d399; font-weight:bold;">${ot.teklif} TL</span></span>
                            <div class="actions">
                                <button class="btn btn-blue btn-sm" onclick="sahneyeAl(${ot.urun_id})">🎬 Sahneye Al</button>
                                ${seciliDukkan === "diger" ? `<button class="btn btn-sm" style="background:#b45309; color:#fff;" onclick="sahneKuyrugunaEkle(${ot.urun_id}, 'diger')">Sıraya Ekle</button>` : ""}
                                <button class="btn btn-yellow btn-sm" onclick="onTeklifDuzenleModalAc(${ot.id || index})">✏️ Düzenle</button>
                                <button class="btn btn-red btn-sm" onclick="onTeklifSil(${ot.id || index})">Sil</button>
                            </div>
                        `;
                        liste.appendChild(div);
                    });
                }
            }

            if(data.musteriler) {
                let onayListesi = document.getElementById('onayBekleyenlerListesi');
                let puanTablo = document.getElementById('musteriPuanTablo');
                onayListesi.innerHTML = "";
                if (typeof musteriPuanMenuyuKapat === "function") musteriPuanMenuyuKapat();
                puanTablo.innerHTML = "";
                let bekleyenSayisi = 0;

                data.musteriler.forEach(m => {
                    if(m.durum === 'bekliyor') {
                        bekleyenSayisi++;
                        let div = document.createElement('div');
                        div.className = 'item-row';
                        div.innerHTML = `
                            <span><b>${m.ad}</b> (${m.tel}) <small style="color:#94a3b8;">IP: ${ipMaskele(m.ip)}</small></span>
                            <div class="actions">
                                <button class="btn btn-green btn-sm" onclick="musteriDurumDegistir(${m.id}, 'onayli')">Onayla</button>
                                <button class="btn btn-red btn-sm" onclick="musteriDurumDegistir(${m.id}, 'engellendi')">Banla</button>
                                <button class="btn btn-red btn-sm" onclick="musteriSil(${m.id})">Sil</button>
                            </div>
                        `;
                        onayListesi.appendChild(div);
                    }

                    if (typeof musteriPuanBantEkle === "function") musteriPuanBantEkle(puanTablo, m);
                });

                document.getElementById('bekleyenSayisiRozet').innerText = `${bekleyenSayisi} Bekleyen`;
                if(bekleyenSayisi === 0) {
                    onayListesi.innerHTML = '<div style="color: #94a3b8; font-size: 12px;">Onay bekleyen müşteri yok.</div>';
                }
            }

            if(data.gruplanmis_dosyalar) {
                let tablo = document.getElementById('musteriDosyalariTablo');
                tablo.innerHTML = "";
                let genelCiro = 0;
                kargoUrunleri = {};
                lojistikDosyalar = {};

                if(data.gruplanmis_dosyalar.length === 0) {
                    tablo.innerHTML = '<tr><td colspan="4" style="text-align: center; color: #94a3b8;">Bu dükkanda henüz satılan ürün yok.</td></tr>';
                } else {
                    data.gruplanmis_dosyalar.forEach(dosya => {
                        genelCiro += parseFloat(dosya.toplam_tutar || 0);
                        const loj = dosya.lojistik || {};
                        const koliKodu = String(loj.koli_kodu || "");
                        if (koliKodu) lojistikDosyalar[koliKodu] = dosya;
                        let urunlerHtml = '<div class="urun-chip-container">';
                        dosya.urunler.forEach(u => {
                            kargoUrunleri[String(u.urun_id)] = {
                                lot: u.lot,
                                ad: u.urun_adi || "",
                                firma: u.kargo_firmasi || "Yurtiçi Kargo",
                                takip: u.kargo_takip_no || "",
                                barkod: u.kargo_barkod_url || ""
                            };
                            const takipNotu = u.kargo_takip_no
                                ? `<small style="display:block; color:#94a3b8;">Kargo: ${u.kargo_firmasi || ""} · ${u.kargo_takip_no}</small>`
                                : "";
                            urunlerHtml += `
                                <div class="urun-chip">
                                    <span><b>Lot #${u.lot}</b> - ${u.urun_adi} <span style="color:#34d399; font-weight:bold;">(${u.fiyat} TL)</span>${takipNotu}</span>
                                    <span style="display:flex; gap:4px;">
                                        <button type="button" class="btn-chip-kargo" onclick="kargoModalAc(${u.urun_id})">🚚 Kargo</button>
                                        <button class="btn-chip-sil" onclick="tekilUrunuIptalEt(${u.urun_id}, '${dosya.musteri_adi}', '${encodeURIComponent(u.urun_adi)}')">✕ İptal Et</button>
                                    </span>
                                </div>
                            `;
                        });
                        urunlerHtml += '</div>';

                        let urunlerMetniDuz = dosya.urunler.map(u => `Lot #${u.lot} (${u.urun_adi} - ${u.fiyat} TL)`).join(', ');
                        let telTemiz = (dosya.telefon && dosya.telefon !== "-") ? String(dosya.telefon).replace(/\D/g, '') : '';
                        if (telTemiz.startsWith('0')) telTemiz = '90' + telTemiz.substring(1);
                        else if (telTemiz.length === 10) telTemiz = '90' + telTemiz;

                        let waMesaj = encodeURIComponent(`Sayın ${dosya.musteri_adi}, HAMİDOCANLI'tan kazandığınız ürünler:\n${dosya.urunler.map(u => `• Lot #${u.lot} - ${u.urun_adi} (${u.fiyat} TL)`).join('\n')}\n\nToplam Borcunuz: ${dosya.toplam_tutar} TL'dir.`);
                        
                        const rozet = lojistikRozet(loj.ilk_kazanma);
                        const sevkiyatKaydi = sevkiyatDeposuOku()[koliKodu] || {};
                        const bugunSecili = sevkiyatKaydi.gun === lojistikBugun() && sevkiyatKaydi.secili;
                        let tr = document.createElement('tr');
                        tr.innerHTML = `
                            <td>
                                <b>${dosya.musteri_adi}</b><br><small style="color:#94a3b8;">${dosya.telefon || '-'}</small>
                                <div class="loj-rozet loj-${rozet.sinif}" data-ilk="${lojistikKacis(loj.ilk_kazanma || "")}">${lojistikKacis(rozet.metin)}</div>
                                <label class="loj-hazir"><input type="checkbox" class="sevkiyat-hazir" data-kod="${lojistikKacis(koliKodu)}" ${bugunSecili ? "checked" : ""} onchange="sevkiyatKutusuDegisti(this)"> Sevkiyata hazır</label>
                                <input class="loj-desi" data-kod="${lojistikKacis(koliKodu)}" placeholder="Desi/Not" value="${lojistikKacis(sevkiyatKaydi.desi_not || "")}" onchange="sevkiyatNotuDegisti(this)">
                            </td>
                            <td>${urunlerHtml}</td>
                            <td style="color:#34d399; font-weight:bold; font-size:14px;">${Number(dosya.toplam_tutar).toLocaleString('tr-TR')} TL</td>
                            <td>
                                <button class="btn btn-red btn-sm" onclick="musteriDosyasiSil('${dosya.musteri_adi}')" style="margin-bottom:4px; width:100%;">🗑️ Tüm Dosyayı Sil</button>
                                <div style="display:flex; gap:3px;">
                                    <a href="https://wa.me/${telTemiz}?text=${waMesaj}" target="_blank" class="btn btn-green btn-sm" style="text-decoration:none; flex:1;" onclick="playClickSound()">💬 WP</a>
                                    <button class="btn btn-blue btn-sm" style="flex:1;" onclick="smsGonderDetayli('${dosya.musteri_adi}', '${dosya.toplam_tutar}', '${encodeURIComponent(urunlerMetniDuz)}')">📱 SMS</button>
                                </div>
                                <button type="button" class="btn btn-yellow btn-sm" style="width:100%; margin-top:4px;" data-kod="${lojistikKacis(koliKodu)}" onclick="kargoBarkoduYazdir(this)">Kargo Barkodu Yazdır</button>
                            </td>
                        `;
                        tablo.appendChild(tr);
                    });
                    lojistikRozetleriniTazele();
                }
                document.getElementById('toplamCiro').innerText = `${Number(genelCiro).toLocaleString('tr-TR')} TL`;
            }
        })
        .catch(() => {})
        .finally(() => { if (istek === veriIstekNo) yukleniyorMu = false; });
    }

    let kargoUrunleri = {};
    let lojistikDosyalar = {};
    const LOJISTIK_UCRETSIZ_MS = 168 * 60 * 60 * 1000;
    const LOJISTIK_YESIL_MS = 120 * 60 * 60 * 1000;

    function lojistikKacis(metin) {
        return String(metin ?? "").replace(/[&<>"']/g, function (karakter) {
            return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[karakter];
        });
    }

    function lojistikBugun() {
        return new Date(Date.now() + 3 * 60 * 60 * 1000).toISOString().slice(0, 10);
    }

    function lojistikRozet(ilkIso) {
        if (!ilkIso) return { sinif: "yesil", metin: "Açık Kutu - Kalan: —" };
        const baslangic = new Date(ilkIso).getTime();
        if (!baslangic) return { sinif: "yesil", metin: "Açık Kutu - Kalan: —" };
        let gecen = Date.now() - baslangic;
        if (gecen < 0) gecen = 0;
        if (gecen < LOJISTIK_YESIL_MS) {
            const kalan = LOJISTIK_UCRETSIZ_MS - gecen;
            const gun = Math.floor(kalan / 86400000);
            const saat = Math.floor((kalan % 86400000) / 3600000);
            return { sinif: "yesil", metin: "Açık Kutu - Kalan: " + gun + " Gün " + saat + " Saat" };
        }
        if (gecen < LOJISTIK_UCRETSIZ_MS) {
            return { sinif: "sari", metin: "Sevk Zamanı - Son Günler" };
        }
        const ekstra = Math.floor((gecen - LOJISTIK_UCRETSIZ_MS) / 86400000) + 1;
        return { sinif: "kirmizi", metin: "Süre Doldu - Günlük Ardiye Başladı (+" + ekstra + " Gün)" };
    }

    function lojistikRozetleriniTazele() {
        document.querySelectorAll(".loj-rozet").forEach(function (rozet) {
            const durum = lojistikRozet(rozet.getAttribute("data-ilk"));
            rozet.className = "loj-rozet loj-" + durum.sinif;
            rozet.textContent = durum.metin;
        });
    }

    function sevkiyatDeposuOku() {
        try {
            const ham = JSON.parse(localStorage.getItem("halicSevkiyatHazir") || "{}");
            return ham && typeof ham === "object" ? ham : {};
        } catch (e) {
            return {};
        }
    }

    function sevkiyatDeposuYaz(depo) {
        localStorage.setItem("halicSevkiyatHazir", JSON.stringify(depo));
    }

    function sevkiyatSatiri(kod) {
        const dosya = lojistikDosyalar[kod] || {};
        const loj = dosya.lojistik || {};
        const notKutusu = document.querySelector('.loj-desi[data-kod="' + kod + '"]');
        return {
            koli_kodu: loj.koli_kodu || kod,
            alici: dosya.musteri_adi || "",
            telefon: loj.telefon || "",
            adres: loj.adres || "",
            ilce_il: loj.ilce_il || "",
            adet: loj.adet || 0,
            desi_not: notKutusu ? notKutusu.value : "",
            gun: lojistikBugun(),
            secili: true
        };
    }

    function sevkiyatKutusuDegisti(kutu) {
        const kod = kutu.getAttribute("data-kod");
        if (!kod) return;
        const depo = sevkiyatDeposuOku();
        if (kutu.checked) depo[kod] = sevkiyatSatiri(kod);
        else delete depo[kod];
        sevkiyatDeposuYaz(depo);
    }

    function sevkiyatNotuDegisti(girdi) {
        const kod = girdi.getAttribute("data-kod");
        const kutu = document.querySelector('.sevkiyat-hazir[data-kod="' + kod + '"]');
        if (!kutu || !kutu.checked) return;
        const depo = sevkiyatDeposuOku();
        depo[kod] = sevkiyatSatiri(kod);
        sevkiyatDeposuYaz(depo);
    }

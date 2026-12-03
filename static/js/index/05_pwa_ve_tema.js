    (function pwaKurulum() {
        var bekleyenKurulum = null;

        function uygulamaIcinde() {
            return window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone === true;
        }
        function iosMu() {
            return /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
        }
        function tetikleriGizle() {
            var dugmeler = document.querySelectorAll(".pwa-indir-tetik");
            for (var i = 0; i < dugmeler.length; i++) dugmeler[i].hidden = true;
            var ipucu = document.getElementById("pwaIosIpucu");
            if (ipucu) ipucu.hidden = true;
            if (typeof canliSeritOlcusunuEsitle === "function") canliSeritOlcusunuEsitle();
        }
        function urlBase64ToUint8Array(base64String) {
            var padding = "=".repeat((4 - (base64String.length % 4)) % 4);
            var base64 = (base64String + padding).replace(/-/g, "+").replace(/_/g, "/");
            var raw = window.atob(base64);
            var output = new Uint8Array(raw.length);
            for (var i = 0; i < raw.length; i++) output[i] = raw.charCodeAt(i);
            return output;
        }
        function bildirimDugmeleriniGizle() {
            var ust = document.getElementById("btnBildirimAc");
            var menu = document.getElementById("btnBildirimMenu");
            if (ust) ust.hidden = true;
            if (menu) menu.hidden = true;
        }
        function bildirimDugmeleriniGoster() {
            var ust = document.getElementById("btnBildirimAc");
            var menu = document.getElementById("btnBildirimMenu");
            if (ust) ust.hidden = !!window.ozelDigerCanliOdasi;
            if (menu) menu.hidden = false;
        }
        function bildirimDestegiVar() {
            return ("Notification" in window) && ("serviceWorker" in navigator) && ("PushManager" in window);
        }
        function bildirimDugmesiniHazirla() {
            if (!bildirimDestegiVar() || Notification.permission === "denied") return;
            if (Notification.permission !== "granted") {
                bildirimDugmeleriniGoster();
                return;
            }
            navigator.serviceWorker.getRegistration("/").then(function (reg) {
                if (!reg || !reg.pushManager) {
                    bildirimDugmeleriniGoster();
                    return;
                }
                return reg.pushManager.getSubscription().then(function (abone) {
                    if (!abone) bildirimDugmeleriniGoster();
                });
            }).catch(function () { bildirimDugmeleriniGoster(); });
        }
        window.bildirimAboneliginiAc = function () {
            if (!bildirimDestegiVar()) return;
            var izinSoz = Notification.permission === "granted"
                ? Promise.resolve("granted")
                : Notification.requestPermission();
            Promise.resolve(izinSoz).then(function (izin) {
                if (izin !== "granted") {
                    if (izin === "denied") bildirimDugmeleriniGizle();
                    return;
                }
                return fetch("/api/canli-yayin/durum", { cache: "no-store" })
                    .then(function (yanit) { return yanit.json(); })
                    .then(function (veri) {
                        var anahtar = (veri && veri.push_public_key) || window.canliPushPublicKey || "";
                        if (!anahtar) return;
                        return navigator.serviceWorker.register("/sw.js", { scope: "/" })
                            .then(function () { return navigator.serviceWorker.ready; })
                            .then(function (reg) {
                                return reg.pushManager.subscribe({
                                    userVisibleOnly: true,
                                    applicationServerKey: urlBase64ToUint8Array(anahtar)
                                });
                            })
                            .then(function (abone) {
                                var json = abone.toJSON();
                                return fetch("/api/canli-yayin/push-abone", {
                                    method: "POST",
                                    headers: { "Content-Type": "application/json" },
                                    body: JSON.stringify(json)
                                });
                            })
                            .then(function () { bildirimDugmeleriniGizle(); });
                    });
            }).catch(function () {});
        };
        window.bildirimZiliniUygula = function () {
            var ust = document.getElementById("btnBildirimAc");
            if (window.ozelDigerCanliOdasi) {
                if (ust) ust.hidden = true;
                return;
            }
            bildirimDugmesiniHazirla();
        };
        var bildirimUst = document.getElementById("btnBildirimAc");
        if (bildirimUst) bildirimUst.addEventListener("click", function () { window.bildirimAboneliginiAc(); });
        window.bildirimZiliniUygula();
        function uygulamaIciTarayici() {
            return /Instagram|FBAN|FBAV|FB_IAB|WhatsApp|Line\/|TikTok|Musical\.ly|Snapchat|Twitter/i.test(navigator.userAgent || "");
        }
        function kurulumSekmesi(ad) {
            var dugmeler = document.querySelectorAll("[data-kurulum]");
            var paneller = document.querySelectorAll("[data-kurulum-panel]");
            for (var i = 0; i < dugmeler.length; i++) {
                dugmeler[i].classList.toggle("secili", dugmeler[i].getAttribute("data-kurulum") === ad);
            }
            for (var j = 0; j < paneller.length; j++) {
                paneller[j].hidden = paneller[j].getAttribute("data-kurulum-panel") !== ad;
            }
            var uyari = document.getElementById("kurulumUygulamaIci");
            if (uyari) uyari.hidden = !(ad === "iphone" && uygulamaIciTarayici());
        }
        function kurulumCihazi() {
            if (iosMu()) return "iphone";
            if (/Android/i.test(navigator.userAgent || "")) return "android";
            return "bilgisayar";
        }
        function bildirimDurumunuYaz() {
            var satir = document.getElementById("kurulumBildirimDurum");
            if (!satir) return;
            if (!("Notification" in window)) {
                satir.textContent = "Bu tarayıcı bildirim iznini desteklemiyor.";
                return;
            }
            if (Notification.permission === "granted") satir.textContent = "Bildirimler açık.";
            else if (Notification.permission === "denied") satir.textContent = "Bildirimler engelli. Tarayıcı ayarından açabilirsiniz.";
            else satir.textContent = "Bildirim izni henüz verilmedi.";
        }
        function kurulumPenceresiniAc() {
            var ipucu = document.getElementById("pwaIosIpucu");
            if (!ipucu) return;
            kurulumSekmesi(kurulumCihazi());
            bildirimDurumunuYaz();
            ipucu.hidden = false;
        }
        window.pwaUygulamayiIndir = function () {
            if (bekleyenKurulum && !iosMu() && !uygulamaIciTarayici() && !uygulamaIcinde()) {
                var olay = bekleyenKurulum;
                bekleyenKurulum = null;
                olay.prompt();
                if (olay.userChoice && olay.userChoice.then) {
                    olay.userChoice.then(function () {}).catch(function () {});
                }
                return;
            }
            kurulumPenceresiniAc();
        };
        if (uygulamaIcinde()) tetikleriGizle();
        window.addEventListener("beforeinstallprompt", function (olay) {
            if (iosMu()) return;
            olay.preventDefault();
            bekleyenKurulum = olay;
        });
        window.addEventListener("appinstalled", tetikleriGizle);
        var ipucuKutu = document.getElementById("pwaIosIpucu");
        if (ipucuKutu) {
            ipucuKutu.addEventListener("click", function (e) {
                if (e.target === ipucuKutu) ipucuKutu.hidden = true;
            });
        }
        var kapat = document.getElementById("pwaIosIpucuKapat");
        if (kapat) {
            kapat.addEventListener("click", function () {
                var ipucu = document.getElementById("pwaIosIpucu");
                if (ipucu) ipucu.hidden = true;
            });
        }
        var sekmeler = document.querySelectorAll("[data-kurulum]");
        for (var s = 0; s < sekmeler.length; s++) {
            sekmeler[s].addEventListener("click", function () {
                kurulumSekmesi(this.getAttribute("data-kurulum"));
            });
        }
        var bildirimKur = document.getElementById("kurulumBildirimAc");
        if (bildirimKur) {
            bildirimKur.addEventListener("click", function () {
                if (typeof window.bildirimAboneliginiAc === "function") window.bildirimAboneliginiAc();
                setTimeout(bildirimDurumunuYaz, 400);
                setTimeout(bildirimDurumunuYaz, 1600);
            });
        }
        if ("serviceWorker" in navigator) {
            window.addEventListener("load", function () {
                navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(function () {});
            });
        }
    })();

    (function () {
        var anahtar = "sahneTema";
        function oku() {
            try { return localStorage.getItem(anahtar) === "beyaz" ? "beyaz" : "siyah"; }
            catch (e) { return "siyah"; }
        }
        function yaz(tema) {
            try { localStorage.setItem(anahtar, tema); } catch (e) {}
        }
        function uygula(tema) {
            var beyaz = tema === "beyaz";
            if (beyaz) document.documentElement.setAttribute("data-sahne-tema", "beyaz");
            else document.documentElement.removeAttribute("data-sahne-tema");
            var btn = document.getElementById("temaFanus");
            if (!btn) return;
            btn.setAttribute("aria-pressed", beyaz ? "true" : "false");
            btn.setAttribute("aria-label", beyaz ? "Siyah sahneye geç" : "Beyaz sahneye geç");
            btn.setAttribute("title", beyaz ? "Siyah sahne" : "Beyaz sahne");
        }
        uygula(oku());
        var dugme = document.getElementById("temaFanus");
        if (dugme) {
            dugme.addEventListener("click", function () {
                var sonraki = document.documentElement.getAttribute("data-sahne-tema") === "beyaz" ? "siyah" : "beyaz";
                yaz(sonraki);
                uygula(sonraki);
            });
        }
    })();

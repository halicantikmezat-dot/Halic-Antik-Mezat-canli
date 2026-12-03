"use strict";

const http = require("http");
const https = require("https");
const path = require("path");
const { URL } = require("url");
const WebSocket = require("ws");
require("dotenv").config({ path: path.resolve(__dirname, "..", ".env") });

const CHROME_PORT = Number(process.env.CHROME_DEBUG_PORT || 9222);
const CHROME_HOST = process.env.CHROME_DEBUG_HOST || "127.0.0.1";
const POLL_MS = Number(process.env.OTONOM_SEF_POLL_MS || 2500);
const HAVUZ_API_URL = (
  process.env.HAVUZ_API_URL ||
  process.env.RENDER_API_URL ||
  "https://hamidocanli.com"
).replace(/\/+$/, "");
const ENTEGRASYON_TOKEN = (
  process.env.ENTEGRASYON_TOKEN || process.env.WEBHOOK_SECRET || process.env.CANLI_WEBHOOK_SECRET || ""
).trim();
const WEBHOOK_SECRET = (process.env.CANLI_WEBHOOK_SECRET || process.env.WEBHOOK_SECRET || "").trim();
const AKTIF_DUKKAN = (process.env.OTONOM_SEF_DUKKAN || "diger").trim();

const PLATFORMLAR = [
  { kod: "instagram", esles: /(^|\.)instagram\.com$/i },
  { kod: "facebook", esles: /(^|\.)facebook\.com$/i },
  { kod: "tiktok", esles: /(^|\.)tiktok\.com$/i },
  { kod: "youtube", esles: /(^|\.)(youtube\.com|youtu\.be)$/i },
  { kod: "kick", esles: /(^|\.)kick\.com$/i },
  { kod: "twitch", esles: /(^|\.)twitch\.tv$/i },
  { kod: "web", esles: /(^|\.)hamidocanli\.com$/i },
];

const bagliSekmeler = new Map(); // tabId -> { ws, platform, url, sonYorumlar: Set }
const gonderilenImzalar = new Map(); // imza -> timestamp

function temizleEskiImzalar() {
  const sinir = Date.now() - 120000;
  for (const [anahtar, zaman] of gonderilenImzalar.entries()) {
    if (zaman < sinir) gonderilenImzalar.delete(anahtar);
  }
}

function platformBul(sayfaUrl) {
  try {
    const host = new URL(sayfaUrl).hostname;
    for (const p of PLATFORMLAR) {
      if (p.esles.test(host)) return p.kod;
    }
  } catch (_) {}
  return "";
}

function httpGetJson(urlStr) {
  return new Promise((resolve, reject) => {
    const req = http.get(urlStr, { timeout: 2500 }, (res) => {
      let ham = "";
      res.on("data", (c) => (ham += c));
      res.on("end", () => {
        try {
          resolve(JSON.parse(ham));
        } catch (err) {
          reject(err);
        }
      });
    });
    req.on("error", reject);
    req.on("timeout", () => {
      req.destroy(new Error("CDP liste zaman aşımı"));
    });
  });
}

function webhookYorumGonder(platform, kullanici, mesaj) {
  if (!kullanici || !mesaj) return;
  const imza = `${platform}|${kullanici.trim().toLowerCase()}|${mesaj.trim().toLowerCase()}`;
  const simdi = Date.now();
  if (gonderilenImzalar.has(imza) && simdi - gonderilenImzalar.get(imza) < 15000) {
    return;
  }
  gonderilenImzalar.set(imza, simdi);
  temizleEskiImzalar();

  const hedefUrl = new URL(`${HAVUZ_API_URL}/api/canli-yayin/webhook-yorum`);
  const govde = JSON.stringify({
    platform,
    kullanici: kullanici.slice(0, 80),
    mesaj: mesaj.slice(0, 500),
    dukkan: AKTIF_DUKKAN,
    kaynak: "otonom_sef_9222",
  });
  const basliklar = {
    "Content-Type": "application/json",
    "Content-Length": Buffer.byteLength(govde),
  };
  if (ENTEGRASYON_TOKEN) basliklar["X-Entegrasyon-Token"] = ENTEGRASYON_TOKEN;
  if (WEBHOOK_SECRET) basliklar["X-Webhook-Secret"] = WEBHOOK_SECRET;

  const istemci = hedefUrl.protocol === "https:" ? https : http;
  const req = istemci.request(
    {
      hostname: hedefUrl.hostname,
      port: hedefUrl.port || (hedefUrl.protocol === "https:" ? 443 : 80),
      path: hedefUrl.pathname + hedefUrl.search,
      method: "POST",
      headers: basliklar,
      timeout: 5000,
    },
    (res) => {
      if (res.statusCode >= 400) {
        console.error(`[OTONOM-SEF] Webhook hata kodu: ${res.statusCode} (${platform})`);
      }
      res.resume();
    }
  );
  req.on("error", (err) => {
    console.warn(`[OTONOM-SEF] Yorum iletim hatası (${platform}): ${err.message}`);
  });
  req.write(govde);
  req.end();
}

const TARAMA_BETIGI = `(() => {
  if (window.__otonomSefKuyruk) {
    const cikti = window.__otonomSefKuyruk.splice(0, 50);
    return JSON.stringify(cikti);
  }
  window.__otonomSefKuyruk = [];
  window.__otonomSefGorulen = new Set();

  const ekle = (kullanici, mesaj) => {
    const k = String(kullanici || "").replace(/\\s+/g, " ").trim();
    const m = String(mesaj || "").replace(/\\s+/g, " ").trim();
    if (!k || !m) return;
    const imza = k + "|" + m;
    if (window.__otonomSefGorulen.has(imza)) return;
    window.__otonomSefGorulen.add(imza);
    if (window.__otonomSefGorulen.size > 1500) {
      const ilk = window.__otonomSefGorulen.values().next().value;
      window.__otonomSefGorulen.delete(ilk);
    }
    window.__otonomSefKuyruk.push({ kullanici: k, mesaj: m });
  };

  const tara = () => {
    const host = location.hostname.toLowerCase();
    if (host.includes("tiktok.com")) {
      document.querySelectorAll('[data-e2e="chat-message"], [class*="DivChatMessage"]').forEach((el) => {
        const ad = el.querySelector('[data-e2e="message-owner-name"], [class*="SpanUserName"]');
        const yazi = el.querySelector('[data-e2e="chat-message-text"], [class*="SpanChatMessageText"]');
        if (ad && yazi) ekle(ad.textContent, yazi.textContent);
      });
    } else if (host.includes("instagram.com")) {
      document.querySelectorAll('section ul li, div[role="listitem"]').forEach((el) => {
        const parcalar = Array.from(el.querySelectorAll("span, a")).map((x) => x.textContent.trim()).filter(Boolean);
        if (parcalar.length >= 2) ekle(parcalar[0], parcalar.slice(1).join(" "));
      });
    } else if (host.includes("facebook.com")) {
      document.querySelectorAll('[role="article"], [data-testid="live_video_comment"]').forEach((el) => {
        const ad = el.querySelector("strong, h4, a[role='link'] span");
        const yazi = el.querySelector('div[dir="auto"]');
        if (ad && yazi && ad.textContent !== yazi.textContent) ekle(ad.textContent, yazi.textContent);
      });
    } else if (host.includes("youtube.com")) {
      document.querySelectorAll("yt-live-chat-text-message-renderer").forEach((el) => {
        const ad = el.querySelector("#author-name");
        const yazi = el.querySelector("#message");
        if (ad && yazi) ekle(ad.textContent, yazi.textContent);
      });
    } else if (host.includes("twitch.tv")) {
      document.querySelectorAll('[data-a-target="chat-line-message"]').forEach((el) => {
        const ad = el.querySelector('[data-a-target="chat-message-username"]');
        const yazi = el.querySelector('[data-a-target="chat-message-text"]');
        if (ad && yazi) ekle(ad.textContent, yazi.textContent);
      });
    } else if (host.includes("kick.com")) {
      document.querySelectorAll('[data-chat-entry], .chat-entry').forEach((el) => {
        const ad = el.querySelector('.chat-entry-username, button[title]');
        const yazi = el.querySelector('.chat-entry-content, span.font-normal');
        if (ad && yazi) ekle(ad.textContent, yazi.textContent);
      });
    }
  };

  tara();
  const gozlemci = new MutationObserver(() => tara());
  if (document.body) {
    gozlemci.observe(document.body, { childList: true, subtree: true });
  }
  return JSON.stringify(window.__otonomSefKuyruk.splice(0, 50));
})()`;

function sekmeyeBaglan(sekme, platform) {
  if (!sekme.webSocketDebuggerUrl) return;
  const ws = new WebSocket(sekme.webSocketDebuggerUrl);
  let komutNo = 1;

  const oturum = {
    ws,
    platform,
    url: sekme.url,
    timer: null,
  };
  bagliSekmeler.set(sekme.id, oturum);

  ws.on("open", () => {
    console.log(`[OTONOM-SEF] Bağlandı: [${platform}] ${sekme.title || sekme.url}`);
    oturum.timer = setInterval(() => {
      if (ws.readyState !== WebSocket.OPEN) return;
      const id = komutNo++;
      ws.send(
        JSON.stringify({
          id,
          method: "Runtime.evaluate",
          params: { expression: TARAMA_BETIGI, returnByValue: true },
        })
      );
    }, 1500);
  });

  ws.on("message", (ham) => {
    try {
      const veri = JSON.parse(ham.toString());
      const deger = veri && veri.result && veri.result.result && veri.result.result.value;
      if (typeof deger !== "string" || !deger.startsWith("[")) return;
      const yorumlar = JSON.parse(deger);
      for (const y of yorumlar) {
        if (y && y.kullanici && y.mesaj) {
          console.log(`[YORUM][${platform}] ${y.kullanici}: ${y.mesaj}`);
          webhookYorumGonder(platform, y.kullanici, y.mesaj);
        }
      }
    } catch (_) {}
  });

  const kapat = () => {
    if (oturum.timer) clearInterval(oturum.timer);
    bagliSekmeler.delete(sekme.id);
  };
  ws.on("close", kapat);
  ws.on("error", kapat);
}

async function sekmeleriTara() {
  try {
    const sekmeler = await httpGetJson(`http://${CHROME_HOST}:${CHROME_PORT}/json/list`);
    if (!Array.isArray(sekmeler)) return;
    const aktifIdler = new Set();

    for (const s of sekmeler) {
      if (!s || s.type !== "page" || !s.url) continue;
      const platform = platformBul(s.url);
      if (!platform) continue;
      aktifIdler.add(s.id);
      if (!bagliSekmeler.has(s.id)) {
        sekmeyeBaglan(s, platform);
      }
    }

    for (const [id, oturum] of bagliSekmeler.entries()) {
      if (!aktifIdler.has(id)) {
        if (oturum.timer) clearInterval(oturum.timer);
        try {
          oturum.ws.close();
        } catch (_) {}
        bagliSekmeler.delete(id);
      }
    }
  } catch (err) {
    if (!err.message.includes("ECONNREFUSED")) {
      console.warn(`[OTONOM-SEF] Chrome 9222 tarama uyarısı: ${err.message}`);
    }
  }
}

process.on("uncaughtException", (err) => {
  console.error("[OTONOM-SEF] Beklenmeyen hata yakalandı:", err.message);
});
process.on("unhandledRejection", (err) => {
  console.error("[OTONOM-SEF] Yakalanmayan söz hatası:", err && err.message ? err.message : err);
});

console.log(
  `[OTONOM-SEF] Gözcü başlatıldı. Chrome CDP=${CHROME_HOST}:${CHROME_PORT} | Hedef=${HAVUZ_API_URL} | Token=${
    ENTEGRASYON_TOKEN ? "VAR" : "YOK"
  }`
);
sekmeleriTara();
setInterval(sekmeleriTara, POLL_MS);

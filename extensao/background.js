// Leitor Offline — service worker da extensão.
// Faz a ponte entre a página (content.js) e o servidor local (app.py), e injeta o leitor sob demanda.
"use strict";

const DEFAULT_SERVER = "http://127.0.0.1:5005";
const NATIVE_HOST = "com.leitor_offline.host";   // registrado pelo instalar-extensao.bat

async function serverUrl() {
  const { server } = await chrome.storage.local.get("server");
  return (server || DEFAULT_SERVER).replace(/\/+$/, "");
}

// ------------------------------------------------------------------ injeção
async function inject(tabId) {
  await chrome.scripting.insertCSS({ target: { tabId }, files: ["content.css"] });
  await chrome.scripting.executeScript({ target: { tabId }, files: ["content.js"] });
}

async function send(tab, msg) {
  try {
    await inject(tab.id);
    await chrome.tabs.sendMessage(tab.id, msg);
  } catch (e) {
    // páginas internas (chrome://, loja de extensões, visualizador de PDF...) não aceitam scripts
    chrome.action.setBadgeBackgroundColor({ color: "#c0392b", tabId: tab.id });
    chrome.action.setBadgeText({ text: "!", tabId: tab.id });
    chrome.action.setTitle({ tabId: tab.id, title: "O navegador não permite ler esta página. Abra um site comum (ou abra o arquivo no Leitor Offline)." });
    setTimeout(() => chrome.action.setBadgeText({ text: "", tabId: tab.id }), 4000);
  }
}

chrome.action.onClicked.addListener((tab) => send(tab, { cmd: "action" }));

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({ id: "ler-selecao", title: "Ler seleção em voz alta", contexts: ["selection"] });
    chrome.contextMenus.create({ id: "ler-pagina", title: "Ler esta página em voz alta", contexts: ["page"] });
    chrome.contextMenus.create({ id: "ler-inicio", title: "Ler esta página desde o início", contexts: ["page"] });
  });
});

chrome.contextMenus.onClicked.addListener((info, tab) => {
  if (!tab) return;
  const mode = { "ler-selecao": "selection", "ler-pagina": "page", "ler-inicio": "top" }[info.menuItemId];
  if (mode) send(tab, { cmd: "start", mode });
});

// ------------------------------------------------------------------ ponte com o servidor local
function toBase64(buf) {
  const bytes = new Uint8Array(buf);
  let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  return btoa(bin);
}

async function isUp(base) {
  try {
    const r = await fetch(base + "/api/status", { signal: AbortSignal.timeout(2000) });
    return r.ok && (await r.json()).app === "leitor-offline";
  } catch (_) { return false; }
}

// Garante que o programa está aberto; se não estiver, pede ao host nativo para abri-lo.
let launching = null;
async function ensureServer() {
  if (await isUp(await serverUrl())) return { started: false };
  if (!launching) {
    launching = (async () => {
      let r;
      try {
        r = await chrome.runtime.sendNativeMessage(NATIVE_HOST, { cmd: "start" });
      } catch (e) {
        throw new Error(/not found|forbidden|não encontrado/i.test(e.message) ? "NO_HOST" : "OFFLINE");
      }
      if (!r || !r.ok) throw new Error((r && r.error) || "OFFLINE");
      await chrome.storage.local.set({ server: r.url });
      return { started: !!r.started };
    })().finally(() => { launching = null; });
  }
  return launching;
}

async function callServer(path, body, retried) {
  const base = await serverUrl();
  let r;
  try {
    r = await fetch(base + path, body === undefined ? {} : {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
  } catch (e) {
    if (retried) throw new Error("OFFLINE");
    await ensureServer();               // programa fechou ou mudou de porta: reabre e tenta de novo
    return callServer(path, body, true);
  }
  if (!r.ok) {
    let msg = `Erro ${r.status} do servidor.`;
    try { msg = (await r.json()).erro || msg; } catch (_) {}
    throw new Error(msg);
  }
  return r;
}

chrome.runtime.onMessage.addListener((msg, _sender, reply) => {
  (async () => {
    if (msg.type === "api") {
      const r = await callServer(msg.path, msg.body);
      return { ok: true, data: await r.json() };
    }
    if (msg.type === "tts") {
      const r = await callServer("/api/tts", { text: msg.text, voice: msg.voice, speed: msg.speed });
      return { ok: true, audio: toBase64(await r.arrayBuffer()) };
    }
    if (msg.type === "ensure") {
      return { ok: true, ...(await ensureServer()), url: await serverUrl() };
    }
    if (msg.type === "options") {
      chrome.runtime.openOptionsPage();
      return { ok: true };
    }
    return { ok: false, error: "Mensagem desconhecida." };
  })().then(reply, (e) => reply({ ok: false, error: e.message }));
  return true; // resposta assíncrona
});

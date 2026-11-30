"use strict";
const DEFAULT_SERVER = "http://127.0.0.1:5005";
const $ = (id) => document.getElementById(id);
const msg = (text, cls) => { $("msg").textContent = text; $("msg").className = cls || ""; };
const value = () => ($("server").value.trim() || DEFAULT_SERVER).replace(/\/+$/, "");

chrome.storage.local.get("server").then(({ server }) => { $("server").value = server || DEFAULT_SERVER; });

$("save").onclick = async () => {
  const v = value();
  if (!/^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?$/.test(v)) { msg("Use um endereço local, ex.: http://127.0.0.1:5005", "err"); return; }
  await chrome.storage.local.set({ server: v });
  msg("Salvo.", "ok");
};
$("test").onclick = async () => {
  msg("Testando (abre o programa se estiver fechado)…");
  await chrome.storage.local.set({ server: value() });
  const r = await chrome.runtime.sendMessage({ type: "ensure" });
  if (!r || !r.ok) {
    const e = r && r.error;
    msg(e === "NO_HOST" ? "O programa está fechado e a abertura automática não está instalada. Rode o instalar-extensao.bat (uma vez) ou abra o iniciar.bat."
      : e === "OFFLINE" ? "Não consegui conectar. Confira a porta mostrada na janela do programa." : e, "err");
    return;
  }
  $("server").value = r.url;
  try {
    const j = await (await fetch(r.url + "/api/status")).json();
    const extra = [j.features && j.features.ocr ? "OCR ✓" : "OCR ✗", j.features && j.features.mp3 ? "MP3 ✓" : "MP3 ✗"].join(" · ");
    msg((r.started ? "Programa aberto agora. " : "") + (j.ready ? "Conectado! Vozes prontas. " : (j.error || "Sem vozes instaladas. ")) + extra, j.ready ? "ok" : "err");
  } catch (_) { msg("Conectado, mas a resposta foi inesperada.", "err"); }
};

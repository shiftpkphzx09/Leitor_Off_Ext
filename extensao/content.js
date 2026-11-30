// Leitor Offline — leitor injetado na página.
// Extrai o texto principal, divide em frases (via servidor local), destaca frase e palavra
// na própria página (CSS Custom Highlight API, sem alterar o HTML) e toca o áudio (Web Audio).
(() => {
"use strict";
if (window.__leitorOffline) return;   // já injetado nesta aba: só o listener de mensagens importa
window.__leitorOffline = true;

const HOST_ID = "leitor-offline-host";
const AHEAD = 3;                                  // frases preparadas à frente
const GAP_SENTENCE = 90, GAP_PARAGRAPH = 380;     // pausas naturais (ms)
const MAX_BLOCKS = 5000;
const SKIP_TAGS = new Set(["script", "style", "noscript", "template", "svg", "canvas", "iframe", "object", "embed",
  "video", "audio", "select", "option", "textarea", "input", "button", "pre", "math", "head", "title"]);
const EXCLUDE = "nav, aside, footer, form, menu, dialog, [role=navigation], [role=complementary], [role=contentinfo]," +
  "[role=banner], [role=search], [role=dialog], [aria-hidden=true], [hidden], .sr-only, .visually-hidden, .screen-reader-text";
const HL = typeof CSS !== "undefined" && CSS.highlights && typeof Highlight === "function";
const ICON_PLAY = "M8 5v14l11-7z", ICON_PAUSE = "M6 5h4v14H6zm8 0h4v14h-4z";

const P = {
  active: false, mode: "page", blocks: [], segs: [], idx: 0, playing: false, gen: 0,
  voices: null, voice: null, speed: 1, langKey: "pt", cps: 15,
  ctx: null, src: null, startedAt: 0, dur: 0, words: null, wordIdx: -1, gapTimer: null,
  userScrolledAt: 0, startedSelection: "", needsRestart: false,
};

// ================================================================== comunicação com a extensão
function rt(msg) {
  return new Promise((resolve, reject) => {
    try {
      chrome.runtime.sendMessage(msg, (r) => {
        if (chrome.runtime.lastError) return reject(new Error(chrome.runtime.lastError.message));
        r && r.ok ? resolve(r) : reject(new Error(r ? r.error : "Sem resposta da extensão."));
      });
    } catch (e) { reject(e); }
  });
}
const api = (path, body) => rt({ type: "api", path, body }).then((r) => r.data);

function friendlyError(e) {
  const m = (e && e.message) || String(e);
  if (m === "OFFLINE") return "Não consegui falar com o Leitor Offline. Abra o iniciar.bat e clique em ▶.";
  if (m === "NO_HOST") return "O Leitor Offline não está aberto. Abra o iniciar.bat (ou rode o instalar-extensao.bat uma vez para a extensão abri-lo sozinha) e clique em ▶.";
  if (/context invalidated|Receiving end/i.test(m)) return "A extensão foi atualizada. Recarregue a página (F5).";
  return m;
}

// ================================================================== extração do texto
const styles = new WeakMap();
function styleOf(el) {
  let s = styles.get(el);
  if (!s) { s = getComputedStyle(el); styles.set(el, s); }
  return s;
}
const blockCache = new WeakMap();
function blockOf(el, root) {
  const start = el;
  if (blockCache.has(start)) return blockCache.get(start);
  while (el !== root && el.parentElement) {
    const d = styleOf(el).display;
    if (!(d.startsWith("inline") || d === "contents" || d.startsWith("ruby"))) break;
    el = el.parentElement;
  }
  blockCache.set(start, el);
  return el;
}

function isSpace(c) {
  return c <= 32 || c === 160 || c === 0x1680 || (c >= 0x2000 && c <= 0x200a) || c === 0x2028 || c === 0x2029 ||
    c === 0x202f || c === 0x205f || c === 0x3000;
}
function isIgnorable(c) { return c === 0xad || (c >= 0x200b && c <= 0x200d) || c === 0x2060 || c === 0xfeff; }

function newBlock(el) { return { el, norm: "", nodes: [], offs: [] }; }
function pushChar(b, ch, node, off) { b.norm += ch; b.nodes.push(node); b.offs.push(off); }
function addText(b, node, s, e) {
  const t = node.nodeValue;
  let chunk = "";   // acumula para não concatenar caractere a caractere
  const flush = () => { if (chunk) { b.norm += chunk; chunk = ""; } };
  for (let i = s; i < e; i++) {
    const c = t.charCodeAt(i);
    if (isIgnorable(c)) continue;
    if (isSpace(c)) {
      const last = chunk ? chunk[chunk.length - 1] : b.norm[b.norm.length - 1];
      if ((b.norm || chunk) && last !== " ") { chunk += " "; b.nodes.push(node); b.offs.push(i); }
    } else { chunk += t[i]; b.nodes.push(node); b.offs.push(i); }
  }
  flush();
}

/** Junta os nós de texto visíveis em blocos (parágrafos) na ordem do documento.
 *  Com `range`, pega só o que está dentro da seleção. */
function collectBlocks(root, range) {
  const blocks = [];
  let cur = null, pendingBreak = false;
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, {
    acceptNode(n) {
      if (range && !range.intersectsNode(n)) return NodeFilter.FILTER_REJECT;
      if (n.nodeType !== 1) return NodeFilter.FILTER_ACCEPT;
      // <pre> normalmente é código, mas alguns sites (ex.: Wattpad) põem a história em <pre><p>…</p></pre>
      if (n.localName === "pre" && n.querySelector("p")) return NodeFilter.FILTER_ACCEPT;
      if (SKIP_TAGS.has(n.localName) || n.id === HOST_ID) return NodeFilter.FILTER_REJECT;
      if (!range && n !== root && n.matches(EXCLUDE)) return NodeFilter.FILTER_REJECT;
      if (styleOf(n).display === "none") return NodeFilter.FILTER_REJECT;
      return NodeFilter.FILTER_ACCEPT;
    },
  });
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    if (n.nodeType === 1) {
      if (n.localName === "br" || n.localName === "hr" || n.localName === "img") pendingBreak = true;
      continue;
    }
    const parent = n.parentElement;
    if (!parent || !n.nodeValue) continue;
    const st = styleOf(parent);
    if (st.visibility !== "visible" || st.opacity === "0") continue;
    let s = 0, e = n.nodeValue.length;
    if (range) {
      if (n === range.startContainer) s = range.startOffset;
      if (n === range.endContainer) e = range.endOffset;
      if (s >= e) continue;
    }
    const bel = blockOf(parent, root);
    if (!cur || cur.el !== bel) { cur = newBlock(bel); blocks.push(cur); pendingBreak = false; }
    else if (pendingBreak) {
      if (cur.norm && !cur.norm.endsWith(" ")) pushChar(cur, " ", n, s);
      pendingBreak = false;
    }
    addText(cur, n, s, e);
  }
  const out = [];
  for (const b of blocks) {
    while (b.norm.endsWith(" ")) { b.norm = b.norm.slice(0, -1); b.nodes.pop(); b.offs.pop(); }
    if (/[\p{L}\p{N}]/u.test(b.norm)) out.push(b);
  }
  return out.slice(0, MAX_BLOCKS);
}

/** Acha o contêiner do conteúdo principal (artigo) da página. */
function findRoot() {
  const pLen = (el) => { let n = 0; for (const p of el.querySelectorAll("p")) n += p.textContent.length; return n; };
  const cands = [...document.querySelectorAll("article, main, [role=main], [itemprop=articleBody], .post-content, .entry-content, .article-body")]
    .map((el) => ({ el, len: pLen(el) })).filter((c) => c.len > 0);
  cands.sort((a, b) => b.len - a.len);
  let best = cands[0];
  if (best) {
    // desce para um candidato interno que concentre quase todo o texto (ex.: <article> dentro de <main>)
    for (const c of cands) if (c.el !== best.el && best.el.contains(c.el) && c.len >= best.len * 0.75) best = c;
    if (best.len >= 400) return best.el;
  }
  const byParent = new Map();
  for (const p of document.querySelectorAll("p")) {
    const len = p.textContent.trim().length;
    if (len >= 40) byParent.set(p.parentElement, (byParent.get(p.parentElement) || 0) + len);
  }
  let pb = null, ps = 0;
  for (const [el, s] of byParent) if (s > ps) { pb = el; ps = s; }
  return pb && ps >= 400 ? pb : document.body;
}

function mainTitleBlocks(root) {
  if (root.querySelector("h1")) return [];
  const h1 = [...document.querySelectorAll("h1")].find((h) =>
    (h.compareDocumentPosition(root) & Node.DOCUMENT_POSITION_FOLLOWING) && h.getClientRects().length);
  return h1 ? collectBlocks(h1, null) : [];
}

// ================================================================== frases <-> trechos da página
function buildSegments(blocks, sentencesPerBlock) {
  const segs = [];
  blocks.forEach((b, bi) => {
    const sents = sentencesPerBlock[bi] || [];
    let cursor = 0;
    sents.forEach((text, si) => {
      let at = b.norm.indexOf(text, cursor);
      const seg = { text, b: bi, start: null, end: null, last: si === sents.length - 1 };
      if (at >= 0) { seg.start = at; seg.end = at + text.length; cursor = seg.end; }
      segs.push(seg);
    });
  });
  return segs;
}

function rangeOf(b, s, e) {
  const r = document.createRange();
  try {
    r.setStart(b.nodes[s], b.offs[s]);
    r.setEnd(b.nodes[e - 1], b.offs[e - 1] + 1);
  } catch (_) { r.selectNodeContents(b.el); }
  return r;
}
function segRange(seg) {
  const b = P.blocks[seg.b];
  return seg.start == null ? rangeOf(b, 0, b.norm.length) : rangeOf(b, seg.start, seg.end);
}

function firstVisibleSeg() {
  if (window.scrollY < 150) return 0;
  for (let i = 0; i < P.segs.length; i++) {
    const r = segRange(P.segs[i]).getBoundingClientRect();
    if (r.bottom > 40 && (r.width || r.height)) return i;
  }
  return 0;
}

// ================================================================== lembrar onde parou (por página)
const POS_PREFIX = "pos:";
const MAX_SAVED_PAGES = 300;
const pageKey = () => POS_PREFIX + location.origin + location.pathname + location.search;
let saveTimer = null;
function savePosition() {
  if (P.mode !== "page" && P.mode !== "top") return;
  clearTimeout(saveTimer);
  saveTimer = setTimeout(async () => {
    try {
      await chrome.storage.local.set({ [pageKey()]: { idx: P.idx, total: P.segs.length, t: Date.now(), title: document.title } });
      const all = await chrome.storage.local.get(null);
      const keys = Object.keys(all).filter((k) => k.startsWith(POS_PREFIX));
      if (keys.length > MAX_SAVED_PAGES) {
        keys.sort((a, b) => (all[a].t || 0) - (all[b].t || 0));
        await chrome.storage.local.remove(keys.slice(0, keys.length - MAX_SAVED_PAGES));
      }
    } catch (_) {}
  }, 1500);
}
async function savedPosition() {
  try {
    const key = pageKey(), v = (await chrome.storage.local.get(key))[key];
    // só vale se a página ainda tem praticamente o mesmo texto
    if (v && v.idx > 0 && Math.abs(v.total - P.segs.length) <= Math.max(2, P.segs.length * 0.05) && v.idx < P.segs.length - 1) return v.idx;
  } catch (_) {}
  return null;
}

// ================================================================== destaque e rolagem
function highlight(name, range) {
  if (!HL) return;
  if (range) CSS.highlights.set(name, new Highlight(range)); else CSS.highlights.delete(name);
}
function setCurrent(i, scroll = true) {
  P.idx = i;
  P.words = null; P.wordIdx = -1;
  highlight("leitor-palavra", null);
  const seg = P.segs[i];
  if (!seg) return;
  const r = segRange(seg);
  highlight("leitor-frase", r);
  if (scroll) keepInView(r, seg);
  updateProgress();
  savePosition();
}
function keepInView(range, seg) {
  if (Date.now() - P.userScrolledAt < 3000) return;
  const rect = range.getBoundingClientRect();
  if (!rect.width && !rect.height) return;
  if (rect.top >= 70 && rect.bottom <= innerHeight - 140) return;
  const se = document.scrollingElement || document.documentElement;
  const before = se.scrollTop;
  window.scrollBy({ top: rect.top - innerHeight * 0.3, behavior: Math.abs(rect.top) > 4000 ? "instant" : "smooth" });
  // página com rolagem num contêiner interno (a janela não rola)
  if (se.scrollHeight <= innerHeight + 4 || (se.scrollTop === before && rect.top < 0)) {
    const el = P.blocks[seg.b].el;
    el.scrollIntoView({ block: rect.height > innerHeight * 0.5 ? "start" : "center", behavior: "smooth" });
  }
}
for (const ev of ["wheel", "touchmove"]) window.addEventListener(ev, () => { P.userScrolledAt = Date.now(); }, { passive: true, capture: true });
window.addEventListener("keydown", (e) => {
  if (["PageUp", "PageDown", "Home", "End", "ArrowUp", "ArrowDown"].includes(e.key)) P.userScrolledAt = Date.now();
}, { passive: true, capture: true });

function setupWords(i) {
  const seg = P.segs[i];
  if (!HL || seg.start == null) return;
  const b = P.blocks[seg.b], list = [];
  for (const m of seg.text.matchAll(/\S+/g)) list.push({ s: seg.start + m.index, e: seg.start + m.index + m[0].length, w: m[0].length + 2 });
  const total = list.reduce((a, w) => a + w.w, 0) || 1;
  let acc = 0;
  for (const w of list) { acc += w.w; w.endFrac = acc / total; }
  P.words = { b, list };
  P.wordIdx = -1;
}
let tickRunning = false;
function tick() {
  if (!P.active) { tickRunning = false; return; }
  if (P.playing && P.src && P.words && P.dur > 0) {
    const f = (P.ctx.currentTime - P.startedAt) / P.dur, list = P.words.list;
    let k = P.wordIdx < 0 ? 0 : P.wordIdx;
    while (k < list.length - 1 && f >= list[k].endFrac) k++;
    if (k !== P.wordIdx && list[k]) { P.wordIdx = k; highlight("leitor-palavra", rangeOf(P.words.b, list[k].s, list[k].e)); }
  }
  requestAnimationFrame(tick);
}

// ================================================================== áudio
const cache = new Map();   // "voz|velocidade|i" -> { promise, buf }
const keyFor = (i) => `${P.voice}|${P.speed}|${i}`;

function ensureCtx() {
  if (!P.ctx || P.ctx.state === "closed") P.ctx = new AudioContext();
  return P.ctx;
}
function decode(b64) {
  const bin = atob(b64), bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return ensureCtx().decodeAudioData(bytes.buffer);
}
function fetchSeg(i) {
  const key = keyFor(i);
  let e = cache.get(key);
  if (e) return e;
  e = { buf: null };
  e.promise = rt({ type: "tts", text: P.segs[i].text, voice: P.voice, speed: P.speed })
    .then((r) => decode(r.audio)).then((buf) => (e.buf = buf));
  e.promise.catch(() => cache.delete(key));
  cache.set(key, e);
  return e;
}
function prefetch(from) {
  for (let k = from; k < Math.min(P.segs.length, from + AHEAD + 1); k++) fetchSeg(k);
  for (const key of cache.keys()) {
    const i = parseInt(key.slice(key.lastIndexOf("|") + 1), 10);
    if (i < from - 2 || i > from + AHEAD + 2) cache.delete(key);
  }
}

function stopSource() {
  if (!P.src) return;
  P.src.onended = null;
  try { P.src.stop(); } catch (_) {}
  P.src = null;
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function play(i) {
  if (!P.segs.length || !P.voice) return;
  i = Math.max(0, Math.min(P.segs.length - 1, i));
  const gen = ++P.gen;
  clearTimeout(P.gapTimer);
  stopSource();
  P.playing = true;
  setCurrent(i);
  ui();
  const ctx = ensureCtx();
  if (ctx.state !== "running") { try { await Promise.race([ctx.resume(), sleep(400)]); } catch (_) {} }
  if (gen !== P.gen) return;
  if (ctx.state !== "running") { P.playing = false; ui(); setStatus("Clique em ▶ para começar a ouvir."); return; }
  const entry = fetchSeg(i);
  prefetch(i);
  if (!entry.buf) setStatus("Preparando voz…", true);
  let buf;
  try { buf = await entry.promise; } catch (e) {
    if (gen !== P.gen) return;
    P.playing = false; ui(); setStatus(friendlyError(e), false, true); return;
  }
  if (gen !== P.gen || !P.playing) return;
  setStatus("");
  const src = ctx.createBufferSource();
  src.buffer = buf;
  src.connect(ctx.destination);
  src.onended = () => { if (P.src === src) { P.src = null; onEnded(gen); } };
  P.src = src; P.dur = buf.duration; P.startedAt = ctx.currentTime;
  src.start();
  setupWords(i);
  if (buf.duration > 0) P.cps = P.cps * 0.7 + (P.segs[i].text.length / (buf.duration * P.speed)) * 0.3;
}
function onEnded(gen) {
  if (gen !== P.gen || !P.playing) return;
  if (P.idx >= P.segs.length - 1) {
    P.playing = false; ui(); setStatus("Fim da leitura.");
    highlight("leitor-palavra", null);
    return;
  }
  const seg = P.segs[P.idx];
  P.gapTimer = setTimeout(() => { if (gen === P.gen && P.playing) play(P.idx + 1); }, seg.last ? GAP_PARAGRAPH : GAP_SENTENCE);
}
function pause() {
  P.playing = false;
  clearTimeout(P.gapTimer);
  if (P.src && P.ctx) P.ctx.suspend();
  ui(); setStatus("Pausado.");
}
function resume() {
  if (P.needsRestart || !P.segs.length) { start(P.mode); return; }
  if (P.src && P.ctx && P.ctx.state === "suspended") {
    P.playing = true; ui(); setStatus("");
    P.ctx.resume();
  } else play(P.idx);
}
function restartCurrent() { cache.clear(); if (P.playing) play(P.idx); }

// ================================================================== vozes
function langKeyOfPage() {
  const l = (document.documentElement.lang || document.querySelector("meta[http-equiv=content-language]")?.content || "").toLowerCase();
  return l.slice(0, 2) || "pt";
}
async function chooseVoice() {
  if (!P.voices) P.voices = await api("/api/voices");
  if (!P.voices.length) throw new Error("Nenhuma voz instalada no Leitor Offline. Rode: python baixar_modelos.py");
  const st = await chrome.storage.local.get(["speed", "voiceFor_" + P.langKey, "voiceFor_pt"]);
  P.speed = parseFloat(st.speed) || 1;
  const exists = (id) => id && P.voices.some((v) => v.id === id);
  const saved = st["voiceFor_" + P.langKey];
  const match = P.voices.find((v) => v.lang.startsWith(P.langKey));
  P.voice = exists(saved) ? saved : match ? match.id : exists(st.voiceFor_pt) ? st.voiceFor_pt : P.voices[0].id;
}

// ================================================================== início da leitura
async function start(mode) {
  stopAll(false);
  P.active = true;
  P.mode = mode || "page";
  P.needsRestart = false;
  mountPanel();
  setStatus("Lendo a página…", true);
  const sel = getSelection();
  let range = null;
  if ((P.mode === "selection" || P.mode === "auto") && sel.rangeCount && !sel.isCollapsed && sel.toString().trim()
      && !(panelHost && panelHost.contains(sel.anchorNode))) {
    range = sel.getRangeAt(0).cloneRange();
  }
  if (P.mode === "auto" || (P.mode === "selection" && !range)) P.mode = range ? "selection" : "page";
  P.startedSelection = range ? sel.toString() : "";
  try {
    let blocks;
    if (range) {
      let root = range.commonAncestorContainer;
      if (root.nodeType !== 1) root = root.parentElement;
      blocks = collectBlocks(root, range);
    } else {
      const root = findRoot();
      blocks = mainTitleBlocks(root).concat(collectBlocks(root, null));
    }
    if (!blocks.length) { setStatus("Não encontrei texto para ler aqui.", false, true); P.needsRestart = true; return; }
    P.langKey = langKeyOfPage();
    const slow = setTimeout(() => setStatus("Abrindo o Leitor Offline…", true), 700);
    try { await rt({ type: "ensure" }); } finally { clearTimeout(slow); }
    setStatus("Lendo a página…", true);
    await chooseVoice();
    fillVoices();
    const seg = await api("/api/segment", { blocks: blocks.map((b) => b.norm) });
    P.blocks = blocks;
    P.segs = buildSegments(blocks, seg.blocks);
    if (!P.segs.length) { setStatus("Não encontrei texto para ler aqui.", false, true); P.needsRestart = true; return; }
    if (range) sel.removeAllRanges();
    setStatus("");
    let first = range || P.mode === "top" ? 0 : firstVisibleSeg();
    const saved = P.mode === "page" && first === 0 ? await savedPosition() : null;
    if (saved != null) { first = saved; P.userScrolledAt = 0; }
    play(first);
    if (saved != null) setTimeout(() => { if (P.active && !$("status").classList.contains("err")) flash(`Continuando de onde você parou (${Math.round((saved / P.segs.length) * 100)}%). Para recomeçar: botão direito → “desde o início”.`); }, 50);
    if (!tickRunning) { tickRunning = true; requestAnimationFrame(tick); }
  } catch (e) {
    P.needsRestart = true;
    setStatus(friendlyError(e), false, true);
    ui();
  }
}

function stopAll(removePanel) {
  P.gen++;
  P.playing = false;
  clearTimeout(P.gapTimer);
  stopSource();
  if (P.ctx && P.ctx.state === "suspended") P.ctx.resume();
  cache.clear();
  highlight("leitor-frase", null);
  highlight("leitor-palavra", null);
  P.segs = []; P.blocks = []; P.words = null;
  if (removePanel) {
    P.active = false;
    if (panelHost) { panelHost.remove(); panelHost = null; }
    if (P.ctx) { P.ctx.close(); P.ctx = null; }
  }
}

// Alt+clique num trecho da página: começa a ler dali
document.addEventListener("click", (e) => {
  if (!P.active || !e.altKey || !P.segs.length) return;
  let node = null, off = 0;
  if (document.caretPositionFromPoint) {
    const c = document.caretPositionFromPoint(e.clientX, e.clientY);
    if (c) { node = c.offsetNode; off = c.offset; }
  } else if (document.caretRangeFromPoint) {
    const c = document.caretRangeFromPoint(e.clientX, e.clientY);
    if (c) { node = c.startContainer; off = c.startOffset; }
  }
  if (!node) return;
  for (let i = 0; i < P.segs.length; i++) {
    const r = segRange(P.segs[i]);
    try {
      if (r.isPointInRange(node, off)) {
        e.preventDefault(); e.stopPropagation();
        P.userScrolledAt = 0;
        play(i);
        return;
      }
    } catch (_) {}
  }
}, true);

// ================================================================== painel (Shadow DOM: imune ao CSS do site)
let panelHost = null, $ = null;
const PANEL_CSS = `
:host{all:initial}
.panel{--bg:#fff;--text:#1c2033;--muted:#6b7089;--line:#e3e6ef;--accent:#4f5df5;--ink:#fff;--soft:rgba(79,93,245,.13);--danger:#c0392b;
  position:fixed;left:50%;bottom:18px;transform:translateX(-50%);z-index:2147483647;display:flex;flex-direction:column;gap:6px;
  width:min(640px,calc(100vw - 24px));box-sizing:border-box;padding:10px 12px 10px;border-radius:16px;background:var(--bg);color:var(--text);
  border:1px solid var(--line);box-shadow:0 10px 36px rgba(20,24,40,.22);font:13px/1.35 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
@media (prefers-color-scheme:dark){.panel{--bg:#1b1e2d;--text:#e8eaf4;--muted:#9aa0bd;--line:#2b2f45;--accent:#7b88ff;--ink:#10122a;--soft:rgba(123,136,255,.17);--danger:#ff7b6b;box-shadow:0 10px 36px rgba(0,0,0,.5)}}
.row{display:flex;align-items:center;gap:6px;min-width:0}
.logo{width:26px;height:26px;border-radius:8px;background:var(--accent);display:grid;place-items:center;flex:none}
.logo svg{width:15px;height:15px;fill:var(--ink)}
button,select{font:inherit;color:inherit}
.ic{border:0;background:transparent;width:34px;height:34px;border-radius:50%;display:grid;place-items:center;cursor:pointer;flex:none;padding:0}
.ic:hover{background:var(--soft)}
.ic svg{width:20px;height:20px;fill:var(--text)}
.ic[disabled]{opacity:.35;cursor:default}
.play{width:42px;height:42px;background:var(--accent)}
.play:hover{background:var(--accent);filter:brightness(1.08)}
.play svg{fill:var(--ink);width:22px;height:22px}
.info{flex:1;min-width:0;display:flex;flex-direction:column;gap:1px;padding:0 4px}
.status{color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.status.err{color:var(--danger);white-space:normal}
.status.busy::before{content:"";display:inline-block;width:8px;height:8px;border:2px solid var(--line);border-top-color:var(--accent);border-radius:50%;margin-right:6px;animation:sp .8s linear infinite;vertical-align:-1px}
@keyframes sp{to{transform:rotate(360deg)}}
.prog{color:var(--muted);font-size:12px;white-space:nowrap}
select{border:1px solid var(--line);background:var(--bg);border-radius:9px;padding:5px 6px;max-width:170px;cursor:pointer}
.bar{height:3px;border-radius:2px;background:var(--line);overflow:hidden}
.bar i{display:block;height:100%;width:0;background:var(--accent);transition:width .3s}
.tip{color:var(--muted);font-size:11px}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
@media (max-width:520px){select{max-width:110px}.tip{display:none}}
`;
const svg = (d) => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${d}"/></svg>`;

function mountPanel() {
  if (panelHost && panelHost.isConnected) return;
  panelHost = document.createElement("div");
  panelHost.id = HOST_ID;
  const sh = panelHost.attachShadow({ mode: "closed" });
  sh.innerHTML = `<style>${PANEL_CSS}</style>
  <div class="panel" role="region" aria-label="Leitor Offline">
    <div class="row">
      <div class="logo" title="Leitor Offline">${svg("M3 10v4h4l5 4V6L7 10H3zm13.5 2A4.5 4.5 0 0 0 14 8v8a4.5 4.5 0 0 0 2.5-4zM14 3.2v2.1a7 7 0 0 1 0 13.4v2.1a9 9 0 0 0 0-17.6z")}</div>
      <button class="ic" id="prev" title="Frase anterior" aria-label="Frase anterior">${svg("M6 6h2v12H6zm3.5 6 8.5 6V6z")}</button>
      <button class="ic play" id="play" title="Ler / pausar (Alt+Shift+L)" aria-label="Ler">${svg(ICON_PLAY)}</button>
      <button class="ic" id="next" title="Próxima frase" aria-label="Próxima frase">${svg("M6 18l8.5-6L6 6zM16 6h2v12h-2z")}</button>
      <div class="info"><span class="status" id="status" aria-live="polite"></span><span class="prog" id="prog"></span></div>
      <select id="speed" aria-label="Velocidade" title="Velocidade">
        <option value="0.75">0,75×</option><option value="1">1×</option><option value="1.25">1,25×</option>
        <option value="1.5">1,5×</option><option value="1.75">1,75×</option><option value="2">2×</option>
      </select>
      <select id="voice" aria-label="Voz" title="Voz"></select>
      <button class="ic" id="close" title="Fechar leitor" aria-label="Fechar">${svg("M18.3 5.7 12 12l6.3 6.3-1.4 1.4L10.6 13.4 4.3 19.7 2.9 18.3 9.2 12 2.9 5.7l1.4-1.4 6.3 6.3 6.3-6.3z")}</button>
    </div>
    <div class="bar"><i id="bar"></i></div>
    <div class="tip">Dica: <b>Alt + clique</b> num trecho da página para ler a partir dele. Selecione um texto e use <b>Alt+Shift+L</b> para ler só ele.</div>
  </div>`;
  $ = (id) => sh.getElementById(id);
  $("play").onclick = () => (P.playing ? pause() : resume());
  $("prev").onclick = () => { P.userScrolledAt = 0; const t = P.src && P.ctx ? P.ctx.currentTime - P.startedAt : 0; play(P.playing && t > 2 ? P.idx : P.idx - 1); };
  $("next").onclick = () => { P.userScrolledAt = 0; play(P.idx + 1); };
  $("close").onclick = () => stopAll(true);
  $("speed").onchange = () => { P.speed = parseFloat($("speed").value); chrome.storage.local.set({ speed: P.speed }); restartCurrent(); };
  $("voice").onchange = () => {
    P.voice = $("voice").value;
    chrome.storage.local.set({ ["voiceFor_" + P.langKey]: P.voice });
    restartCurrent();
  };
  // as teclas dentro do painel não devem acionar atalhos do site
  sh.addEventListener("keydown", (e) => e.stopPropagation());
  document.documentElement.appendChild(panelHost);
  ui();
}

function fillVoices() {
  if (!$) return;
  const sel = $("voice");
  sel.textContent = "";
  const groups = new Map();
  for (const v of P.voices || []) {
    const label = v.engine === "piper" ? `${v.language} · rápidas` : v.language;
    if (!groups.has(label)) { const g = document.createElement("optgroup"); g.label = label; groups.set(label, g); sel.appendChild(g); }
    const o = document.createElement("option");
    o.value = v.id;
    o.textContent = `${v.name} (${v.gender === "F" ? "fem." : "masc."})`;
    groups.get(label).appendChild(o);
  }
  sel.value = P.voice;
  const sp = $("speed");
  sp.value = [...sp.options].some((o) => parseFloat(o.value) === P.speed) ? String(P.speed) : "1";
}

function ui() {
  if (!$) return;
  const playIcon = $("play").querySelector("path");
  playIcon.setAttribute("d", P.playing ? ICON_PAUSE : ICON_PLAY);
  $("play").setAttribute("aria-label", P.playing ? "Pausar" : "Ler");
  const has = P.segs.length > 0;
  $("prev").disabled = !has || P.idx <= 0;
  $("next").disabled = !has || P.idx >= P.segs.length - 1;
}
function setStatus(text, busy, err) {
  if (!$) return;
  const s = $("status");
  s.textContent = text || "";
  s.classList.toggle("busy", !!busy);
  s.classList.toggle("err", !!err);
  if (!text) updateProgress();
}
let flashTimer = null;
function flash(text) {
  setStatus(text);
  clearTimeout(flashTimer);
  flashTimer = setTimeout(() => { if ($ && $("status").textContent === text) setStatus(""); }, 6000);
}
function updateProgress() {
  if (!$) return;
  const n = P.segs.length;
  if (!n) { $("prog").textContent = ""; $("bar").style.width = "0"; return; }
  let chars = 0;
  for (let k = P.idx; k < n; k++) chars += P.segs[k].text.length;
  const secs = chars / Math.max(4, P.cps * P.speed);
  const left = secs < 60 ? "< 1 min" : secs < 3600 ? `~${Math.round(secs / 60)} min` : `~${Math.floor(secs / 3600)} h ${Math.round((secs % 3600) / 60)} min`;
  $("prog").textContent = `Frase ${P.idx + 1} de ${n} · ${left} restantes${P.mode === "selection" ? " · seleção" : ""}`;
  $("bar").style.width = `${((P.idx + 1) / n) * 100}%`;
  if (!$("status").textContent) $("status").textContent = (document.title || "Página").slice(0, 90);
  ui();
}

// ================================================================== mensagens do background
chrome.runtime.onMessage.addListener((msg) => {
  if (msg.cmd === "start") { start(msg.mode); return; }
  if (msg.cmd === "action") {
    const sel = getSelection(), selText = sel && !sel.isCollapsed ? sel.toString().trim() : "";
    if (!P.active || (selText && selText !== P.startedSelection.trim())) start("auto");
    else if (P.playing) pause();
    else resume();
  }
});
})();

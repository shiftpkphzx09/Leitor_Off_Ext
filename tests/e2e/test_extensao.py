"""Extensão de verdade num Chromium de verdade: abre um artigo, lê, destaca, abre o programa sozinha e lembra a posição.

Precisa de: pip install pytest playwright && python -m playwright install chromium
O teste da abertura automática precisa do host nativo registrado (instalar-extensao.bat) e do programa FECHADO.
"""
import functools
import http.server
import json
import os
import shutil
import tempfile
import threading
import time
import urllib.request

import pytest
from playwright.sync_api import sync_playwright

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
EXT = os.path.join(ROOT, "extensao")
EXT_ID = "ahlmjhblhblekacfihhajfboiakiacel"
PORT_FILE = os.path.join(ROOT, "dados", "porta.json")

ARTICLE = """<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><title>Artigo de teste</title></head>
<body>
<nav><a href="#">Início</a> <a href="#">Notícias</a> <a href="#">Esportes</a> Menu do site que não deve ser lido.</nav>
<h1>Como a leitura em voz alta ajuda nos estudos</h1>
<article>
  <p>A primeira frase do artigo fala sobre <em>estudos</em>. O <a href="#">Dr. Silva</a> concorda com a ideia.</p>
  <p>Este é o segundo parágrafo, com uma frase só e um pouco mais longa que as outras.</p>
  <ul><li>Primeiro item da lista.</li><li>Segundo item da lista.</li></ul>
  <p>Último parágrafo do texto principal. Fim.</p>
  <footer>Rodapé do artigo que não deve ser lido.</footer>
</article>
<aside>Barra lateral com propaganda que não deve ser lida.</aside>
</body></html>"""


def server_url():
    try:
        with open(PORT_FILE, encoding="utf-8") as f:
            url = f"http://127.0.0.1:{json.load(f)['port']}"
        urllib.request.urlopen(url + "/api/status", timeout=1)
        return url
    except Exception:  # noqa: BLE001
        return None


@pytest.fixture(scope="module")
def site():
    d = tempfile.mkdtemp()
    with open(os.path.join(d, "artigo.html"), "w", encoding="utf-8") as f:
        f.write(ARTICLE)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=d)
    handler.log_message = lambda *a, **k: None
    handler.log_error = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


@pytest.fixture(scope="module")
def ctx():
    profile = tempfile.mkdtemp()
    with sync_playwright() as p:
        c = p.chromium.launch_persistent_context(profile, channel="chromium", headless=True, args=[
            f"--disable-extensions-except={EXT}", f"--load-extension={EXT}",
            "--autoplay-policy=no-user-gesture-required"])
        sw = c.service_workers[0] if c.service_workers else c.wait_for_event("serviceworker")
        c.sw = sw
        yield c
        c.close()
    shutil.rmtree(profile, ignore_errors=True)


def sentence(page):
    return page.evaluate("CSS.highlights.has('leitor-frase') ? [...CSS.highlights.get('leitor-frase')][0].toString() : null")


def word(page):
    return page.evaluate("CSS.highlights.has('leitor-palavra') ? [...CSS.highlights.get('leitor-palavra')][0].toString() : null")


def start(ctx, page, mode):
    ctx.sw.evaluate("""async ([url, mode]) => {
        const [tab] = await chrome.tabs.query({ url });
        await send(tab, { cmd: "start", mode });
    }""", [page.url, mode])


def test_extension_id_is_fixed(ctx):
    assert ctx.sw.url.startswith(f"chrome-extension://{EXT_ID}/")


def test_reads_article_with_highlight_and_autostart(ctx, site):
    page = ctx.new_page()
    page.goto(site + "/artigo.html")
    t0 = time.time()
    start(ctx, page, "top")      # se o programa estiver fechado, a extensão abre sozinha (host nativo)
    page.wait_for_function("CSS.highlights.has('leitor-frase')", timeout=90000)
    assert server_url(), "o programa deveria estar aberto agora"
    assert sentence(page) == "Como a leitura em voz alta ajuda nos estudos"     # título fora do <article> entra primeiro
    page.wait_for_function("CSS.highlights.has('leitor-palavra')", timeout=60000)  # áudio tocando: palavra destacada
    seen = set()
    deadline = time.time() + 60
    while time.time() < deadline and len(seen) < 4:
        s = sentence(page)
        if s:
            seen.add(s)
        time.sleep(0.1)
    assert "A primeira frase do artigo fala sobre estudos." in seen
    assert "O Dr. Silva concorda com a ideia." in seen          # link no meio da frase, abreviação respeitada
    assert page.locator("#leitor-offline-host").count() == 1    # painel na página
    print(f"\nprimeira fala em {time.time() - t0:.1f}s")
    page.close()


def test_skips_nav_aside_footer_and_reads_selection(ctx, site):
    page = ctx.new_page()
    page.goto(site + "/artigo.html")
    # seleciona só o segundo item da lista
    page.evaluate("""() => { const li = document.querySelectorAll('li')[1]; const r = document.createRange();
                      r.selectNodeContents(li); getSelection().removeAllRanges(); getSelection().addRange(r); }""")
    start(ctx, page, "selection")
    page.wait_for_function("CSS.highlights.has('leitor-frase')", timeout=30000)
    assert sentence(page) == "Segundo item da lista."
    page.close()


def test_whole_page_segments_exclude_boilerplate(ctx, site):
    page = ctx.new_page()
    page.goto(site + "/artigo.html")
    start(ctx, page, "top")
    page.wait_for_function("CSS.highlights.has('leitor-frase')", timeout=30000)
    # Alt+clique no último parágrafo pula a leitura para ele
    last = page.locator("article p").last
    box = last.bounding_box()
    last.click(modifiers=["Alt"], position={"x": 5, "y": box["height"] / 2})
    page.wait_for_function("CSS.highlights.has('leitor-frase') && [...CSS.highlights.get('leitor-frase')][0].toString().startsWith('Último')", timeout=10000)
    page.wait_for_function("!CSS.highlights.has('leitor-palavra') || [...CSS.highlights.get('leitor-frase')][0].toString() === 'Fim.'", timeout=30000)
    for _ in range(100):
        s = sentence(page)
        assert "Rodapé" not in (s or "") and "propaganda" not in (s or "") and "Menu" not in (s or "")
        time.sleep(0.05)
    page.close()


def test_remembers_position(ctx, site):
    page = ctx.new_page()
    page.goto(site + "/artigo.html")
    start(ctx, page, "top")
    page.wait_for_function("CSS.highlights.has('leitor-frase')", timeout=30000)
    page.wait_for_function("[...CSS.highlights.get('leitor-frase')][0].toString().startsWith('Este é o segundo')", timeout=60000)
    time.sleep(2)   # posição é salva 1,5 s depois
    saved = ctx.sw.evaluate("async (k) => (await chrome.storage.local.get(k))[k]", "pos:" + site + "/artigo.html")
    assert saved and saved["idx"] >= 3
    page.close()
    page = ctx.new_page()
    page.goto(site + "/artigo.html")
    start(ctx, page, "page")
    page.wait_for_function("CSS.highlights.has('leitor-frase')", timeout=30000)
    assert sentence(page) != "Como a leitura em voz alta ajuda nos estudos"   # continuou de onde parou
    page.close()

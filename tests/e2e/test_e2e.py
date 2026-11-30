"""Testes de ponta a ponta: servidor real + vozes reais + navegador real."""
import os, socket, subprocess, sys, time, urllib.request, tempfile
import pytest
from playwright.sync_api import sync_playwright

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from make_pdf import make_pdf  # noqa: E402

SHOTS = os.path.join(ROOT, "shots")
TEXT_PT = ("Olá, este é o primeiro teste de leitura. Aqui vem a segunda frase, um pouco maior que a anterior. "
           "E esta é a terceira frase.\n\nUm novo parágrafo começa agora. Fim do texto.")
TEXT_EN = ("The quick brown fox jumps over the lazy dog and then it runs to the river because the water is cold. "
           "This is a longer text in English that should be detected by the language hint, since the words are common. "
           "We have many of the things that you need for this test and they are all in the same place.")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); return s.getsockname()[1]


@pytest.fixture(scope="module")
def base():
    port = free_port()
    env = dict(os.environ, LEITOR_DADOS=tempfile.mkdtemp())   # não mexe na biblioteca real do usuário
    proc = subprocess.Popen([sys.executable, os.path.join(ROOT, "app.py"), "--port", str(port), "--no-browser"],
                            cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
    url = f"http://127.0.0.1:{port}"
    for _ in range(60):
        try:
            urllib.request.urlopen(url + "/api/status", timeout=1); break
        except Exception:
            time.sleep(0.3)
    yield url
    proc.terminate(); proc.wait(timeout=10)


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
        yield b
        b.close()


@pytest.fixture()
def page(browser, base):
    ctx = browser.new_context(viewport={"width": 1100, "height": 800}, locale="pt-BR")
    pg = ctx.new_page()
    pg.requests, pg.errors = [], []
    pg.on("request", lambda r: pg.requests.append(r.url))
    pg.on("pageerror", lambda e: pg.errors.append(str(e)))
    pg.on("console", lambda m: pg.errors.append(m.text) if m.type == "error" else None)
    pg.goto(base)
    pg.wait_for_function("document.querySelectorAll('#voice option').length > 0")
    yield pg
    ctx.close()


def use_fast_voice(pg):
    pg.select_option("#voice", "piper_cadu")


def start(pg, text=TEXT_PT, voice_fast=True):
    if voice_fast: use_fast_voice(pg)
    pg.fill("#paste", text)
    pg.click("#btn-read")
    pg.wait_for_selector("#reader:not([hidden])")



def test_initial_state(page):
    assert page.is_visible("#home") and page.is_hidden("#reader")
    assert page.is_disabled("#play")
    opts = page.eval_on_selector_all("#voice option", "o => o.map(x => x.value)")
    assert "pf_dora" in opts and "piper_cadu" in opts
    assert page.is_hidden("#banner-engine")
    assert page.evaluate("document.documentElement.lang") == "pt-BR"


def test_empty_text_shows_message(page):
    page.click("#btn-read")
    page.wait_for_selector("#banner-engine:not([hidden])")
    assert "Cole um texto" in page.inner_text("#banner-engine")


def test_paste_read_play_highlight_and_advance(page):
    start(page)
    sents = page.locator("#reader .s")
    assert sents.count() == 6 - 0 or sents.count() >= 5
    assert page.is_enabled("#play")
    page.click("#play")
    page.wait_for_selector("#reader .s.cur .w.cur", timeout=60000)           # destaque de palavra
    assert page.evaluate("window.leitor.playing") is True
    page.wait_for_function("window.leitor.idx >= 1", timeout=60000)           # avançou para a 2ª frase sozinho
    assert page.locator("#reader .s.cur").get_attribute("data-i") == "1"
    page.screenshot(path=os.path.join(SHOTS, "reading-light.png"))


def test_audio_actually_plays(page):
    start(page)
    page.click("#play")
    page.wait_for_function("window.leitor.playing", timeout=60000)
    # o elemento <audio> do player não está no DOM; consulta via requisições + estado do player
    page.wait_for_function("window.leitor.idx === 0 && document.querySelector('#reader .w.cur') !== null", timeout=60000)
    assert page.evaluate("document.querySelector('#play').getAttribute('aria-label')") == "Pausar"
    t = page.evaluate("""async () => { const a = window.leitor.audio; const t0 = a.currentTime; await new Promise(r => setTimeout(r, 700)); return [t0, a.currentTime, a.paused, a.duration]; }""")
    assert t[1] > t[0] and t[2] is False and t[3] > 1


def test_pause_resume_and_keyboard(page):
    start(page)
    page.click("#play")
    page.wait_for_selector("#reader .w.cur", timeout=60000)
    page.keyboard.press("Space")
    assert page.evaluate("window.leitor.playing") is False and page.evaluate("window.leitor.audio.paused") is True
    t0 = page.evaluate("window.leitor.audio.currentTime")
    page.wait_for_timeout(600)
    assert page.evaluate("window.leitor.audio.currentTime") == t0              # realmente parou
    page.keyboard.press("Space")
    page.wait_for_function(f"window.leitor.audio.currentTime > {t0}", timeout=15000)
    assert page.evaluate("window.leitor.playing") is True


def test_next_prev_click_and_seek(page):
    start(page)
    page.click("#next"); assert page.evaluate("window.leitor.idx") == 1
    page.click("#prev"); assert page.evaluate("window.leitor.idx") == 0
    page.click("#reader .s[data-i='3']")
    page.wait_for_selector("#reader .s[data-i='3'].cur .w.cur", timeout=60000)
    assert page.evaluate("window.leitor.playing") is True
    page.fill("#seek", "2") if False else page.evaluate("document.querySelector('#seek').value=1;document.querySelector('#seek').dispatchEvent(new Event('input'))")
    page.wait_for_function("window.leitor.idx === 1", timeout=5000)


def test_speed_changes_audio_length(page):
    start(page, voice_fast=True)
    def dur(speed):
        page.select_option("#speed", speed)
        page.click("#reader .s[data-i='1']")
        page.wait_for_selector("#reader .s[data-i='1'].cur .w.cur", timeout=60000)
        return page.evaluate("window.leitor.audio.duration")
    d1, d2 = dur("1"), dur("2")
    assert d2 < d1 * 0.75, (d1, d2)


def test_voice_switch_to_natural_voice_works(page):
    start(page, text="Olá. Teste curto.", voice_fast=False)
    page.select_option("#voice", "pf_dora")
    page.click("#play")
    page.wait_for_selector("#reader .w.cur", timeout=120000)
    assert page.evaluate("window.leitor.voice") == "pf_dora"
    assert page.evaluate("window.leitor.audio.duration") > 0.3


def test_reaches_end_and_resets(page):
    start(page, text="Frase um. Frase dois.")
    page.click("#play")
    page.wait_for_function("window.leitor.playing === false && window.leitor.idx === 0 && document.querySelector('#status').textContent.includes('Fim')", timeout=90000)
    assert page.evaluate("document.querySelector('#play').getAttribute('aria-label')") == "Ler"


def test_pdf_upload_reads_clean_text(page):
    path = os.path.join(tempfile.mkdtemp(), "relatorio.pdf")
    open(path, "wb").write(make_pdf(pages=4))
    use_fast_voice(page)
    page.set_input_files("#file", path)
    page.wait_for_selector("#reader:not([hidden])", timeout=20000)
    text = page.inner_text("#reader")
    assert "Confidencial" not in text and "mercado" in text and "página 1" in text.lower()
    assert "relatorio" in page.inner_text("#title") and "4 págs" in page.inner_text("#title")
    page.click("#play")
    page.wait_for_selector("#reader .w.cur", timeout=60000)
    page.screenshot(path=os.path.join(SHOTS, "pdf.png"))


def test_blank_pdf_error(page):
    path = os.path.join(tempfile.mkdtemp(), "scan.pdf")
    open(path, "wb").write(make_pdf(pages=2, empty=True))
    page.set_input_files("#file", path)
    page.wait_for_selector("#banner-engine:not([hidden])", timeout=10000)
    assert "Não encontrei texto" in page.inner_text("#banner-engine")
    assert page.is_visible("#home")


def test_txt_file_and_new_text_button(page):
    path = os.path.join(tempfile.mkdtemp(), "nota.txt")
    open(path, "w", encoding="utf-8").write("Primeira linha de teste. Segunda linha de teste.")
    page.set_input_files("#file", path)
    page.wait_for_selector("#reader:not([hidden])")
    assert page.locator("#reader .s").count() == 2
    page.click("#btn-new")
    assert page.is_visible("#home") and page.is_hidden("#reader")


def test_language_hint_for_english_text(page):
    start(page, text=TEXT_EN)
    page.wait_for_selector("#banner-hint:not([hidden])")
    assert "English" in page.inner_text("#banner-hint")
    page.click("#hint-ok")
    assert page.evaluate("window.leitor.voice").startswith(("a", "b"))
    page.click("#play")
    page.wait_for_selector("#reader .w.cur", timeout=120000)


def test_theme_and_font_controls(page):
    start(page)
    before = page.evaluate("getComputedStyle(document.querySelector('#reader')).fontSize")
    page.click("#btn-fs\\+")
    assert page.evaluate("getComputedStyle(document.querySelector('#reader')).fontSize") != before
    page.click("#btn-theme")
    assert page.evaluate("document.documentElement.dataset.theme") in ("dark", "light")
    page.screenshot(path=os.path.join(SHOTS, "reading-theme2.png"))


def test_mobile_layout_no_horizontal_scroll(browser, base):
    ctx = browser.new_context(viewport={"width": 390, "height": 800}, is_mobile=True)
    pg = ctx.new_page(); pg.goto(base)
    pg.wait_for_function("document.querySelectorAll('#voice option').length > 0")
    pg.fill("#paste", TEXT_PT); pg.click("#btn-read")
    pg.wait_for_selector("#reader:not([hidden])")
    assert pg.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
    pg.screenshot(path=os.path.join(SHOTS, "mobile.png"))
    ctx.close()


def test_everything_stays_local(page):
    start(page)
    page.click("#play")
    page.wait_for_selector("#reader .w.cur", timeout=60000)
    outside = [u for u in page.requests if not u.startswith(("http://127.0.0.1", "blob:", "data:"))]
    assert outside == [], outside
    assert page.errors == [], page.errors


def test_long_text_jump_keeps_current_sentence_in_view(page):
    text = " ".join(f"Esta é a frase número {i} do texto longo." for i in range(400))
    start(page, text=text)
    page.click("#play")
    page.wait_for_selector("#reader .w.cur", timeout=60000)
    page.evaluate("document.querySelector('#seek').value=300;document.querySelector('#seek').dispatchEvent(new Event('input'))")
    page.wait_for_function("window.leitor.idx === 300 && document.querySelector('#reader .w.cur')", timeout=60000)
    page.wait_for_function("(() => { const r = document.querySelector('.s.cur').getBoundingClientRect(); return r.top > 0 && r.bottom < innerHeight; })()", timeout=5000)


# ---------------------------------------------------------------- recentes, retomar, MP3, OCR
def test_recent_list_and_resume_position(page):
    text = "Frase número um. Frase número dois. Frase número três. Frase número quatro. Frase número cinco."
    start(page, text)
    page.click("#reader .s[data-i='3']")                      # começa a ler da 4ª frase
    page.wait_for_function("window.leitor.idx === 3")
    page.keyboard.press("Space")                               # pausa
    page.wait_for_timeout(1800)                                # a posição é salva 1,5 s depois
    page.click("#btn-new")
    page.wait_for_selector("#recent:not([hidden]) .rec")
    if page.is_visible("#btn-more"):
        page.click("#btn-more")
    item = page.locator(".rec", has_text="Frase número um.")
    assert "60% lido" in item.inner_text()
    item.locator(".open").click()
    page.wait_for_selector("#reader:not([hidden])")
    assert page.evaluate("window.leitor.idx") == 3              # voltou onde parou
    assert "onde você parou" in page.inner_text("#banner-hint")
    page.click("#hint-ok")                                     # "Voltar ao início"
    assert page.evaluate("window.leitor.idx") == 0
    page.click("#btn-new")
    page.wait_for_selector(".rec")
    n = page.locator(".rec").count()
    page.locator(".rec", has_text="Frase número um.").locator(".del").click()
    page.wait_for_function(f"document.querySelectorAll('.rec').length === {n - 1}")


def test_export_mp3_download(page):
    start(page, "Primeira frase do áudio. Segunda frase do áudio.")
    assert page.is_visible("#btn-mp3")
    with page.expect_download(timeout=120000) as dl:
        page.click("#btn-mp3")
    d = dl.value
    assert d.suggested_filename.endswith(".mp3")
    path = d.path()
    data = open(path, "rb").read()
    assert len(data) > 5000 and (data[:3] == b"ID3" or data[0] == 0xFF)
    page.wait_for_selector("#banner-export:not([hidden])")
    assert "MP3 pronto" in page.inner_text("#banner-export")


def test_scanned_pdf_via_ocr(page):
    import ocr
    if ocr.backend() is None:
        pytest.skip("OCR indisponível")
    from make_pdf import make_scanned_pdf
    path = os.path.join(tempfile.mkdtemp(), "escaneado.pdf")
    open(path, "wb").write(make_scanned_pdf(2))
    page.set_input_files("#file", path)
    page.wait_for_selector("#reader:not([hidden])", timeout=60000)
    assert "Silva" in page.inner_text("#reader")
    assert "OCR" in page.inner_text("#banner-hint")

"""Leitura de arquivos (PDF, TXT, MD, HTML, DOCX) -> estrutura de parágrafos/frases."""
import io
import re
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter
from html.parser import HTMLParser
from pathlib import PurePath

from textproc import build_document, parse_text, split_paragraphs, clean


class DocumentError(Exception):
    """Erro amigável, em português, mostrado ao usuário."""


def decode_bytes(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16") if data[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig",):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            pass
    try:
        return data.decode("cp1252")
    except UnicodeDecodeError:
        return data.decode("latin-1", errors="replace")


# ---------------------------------------------------------------- PDF
_PAGE_NUM = re.compile(r"^(?:p[áa]g(?:ina)?\.?\s*)?\d{1,4}(?:\s*(?:de|/)\s*\d{1,4})?$", re.I)
_TERMINAL = re.compile(r"[.!?…:;][\"”’')\]»]*$")


def _norm_margin(text: str) -> str:
    return re.sub(r"\d+", "#", re.sub(r"\s+", " ", text.strip().lower()))


def _join_lines(raw: str) -> str:
    lines = [l.strip() for l in raw.replace("\r", "").split("\n") if l.strip()]
    out = ""
    for line in lines:
        if not out:
            out = line
        elif re.search(r"[A-Za-zÀ-ÿ]-$", out) and line[:1].islower():
            out = out[:-1] + line  # palavra hifenizada no fim da linha
        else:
            out += " " + line
    return re.sub(r"\s+", " ", out).strip()


MIN_PAGE_TEXT = 15   # menos que isso numa página com imagem = página escaneada (vai para o OCR)


def _page_blocks(page) -> list[tuple[str, bool]]:
    h = page.rect.height or 842
    blocks = []
    for b in page.get_text("blocks"):
        if b[6] != 0:
            continue
        text = _join_lines(b[4])
        if text:
            blocks.append((text, b[3] < h * 0.09 or b[1] > h * 0.91))
    return blocks


def _ocr_blocks(page) -> list[tuple[str, bool]]:
    import ocr
    out = []
    for text, top, bottom in ocr.ocr_page(page):
        text = _join_lines(text)
        if text:
            out.append((text, bottom < 0.09 or top > 0.91))
    return out


def extract_pdf(data: bytes) -> tuple[list[tuple[int, str]], int, int]:
    """Devolve (parágrafos [(página, texto)], nº de páginas, nº de páginas lidas por OCR)."""
    try:
        import pymupdf as fitz  # PyMuPDF (nome novo)
    except ImportError:  # versões antigas
        import fitz

    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as e:  # noqa: BLE001
        raise DocumentError("Não consegui abrir este PDF (arquivo corrompido?).") from e
    if doc.needs_pass:
        raise DocumentError("Este PDF é protegido por senha.")
    import ocr
    n_pages = doc.page_count
    page_blocks: list[list[tuple[str, bool]]] = []  # (texto, está_na_margem)
    margin_counts: Counter = Counter()
    ocr_pages, ocr_error = 0, None
    for page in doc:
        blocks = _page_blocks(page)
        if sum(len(t) for t, _ in blocks) < MIN_PAGE_TEXT and page.get_images() and ocr_error is None:
            if ocr_pages >= ocr.MAX_OCR_PAGES:
                ocr_error = DocumentError(f"PDF escaneado longo demais para o OCR (limite de {ocr.MAX_OCR_PAGES} páginas).")
            else:
                try:
                    found = _ocr_blocks(page)
                    if found:
                        blocks, ocr_pages = found, ocr_pages + 1
                except ocr.OcrUnavailable as e:
                    ocr_error = DocumentError(str(e))
                except Exception:  # noqa: BLE001 - uma página ruim não derruba o documento
                    pass
        page_blocks.append(blocks)
        for key in {_norm_margin(t) for t, m in blocks if m}:
            margin_counts[key] += 1
    repeated = {k for k, c in margin_counts.items() if n_pages >= 3 and c >= max(3, n_pages * 0.5)}
    paragraphs: list[tuple[int, str]] = []
    for pno, blocks in enumerate(page_blocks, start=1):
        for text, in_margin in blocks:
            if in_margin and (_norm_margin(text) in repeated or _PAGE_NUM.match(text.strip())):
                continue
            if paragraphs and not _TERMINAL.search(paragraphs[-1][1]) and text[:1].islower():
                prev_page, prev = paragraphs[-1]
                paragraphs[-1] = (prev_page, prev + " " + text)  # parágrafo que continua (coluna/página)
            else:
                paragraphs.append((pno, text))
    doc.close()
    if not paragraphs and ocr_error:
        raise ocr_error
    return paragraphs, n_pages, ocr_pages


# ---------------------------------------------------------------- HTML / DOCX / MD
class _Stripper(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section", "article", "blockquote"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head", "noscript"):
            self.skip += 1
        if tag in self.BLOCK:
            self.out.append("\n\n" if tag != "br" else "\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head", "noscript") and self.skip:
            self.skip -= 1
        if tag in self.BLOCK:
            self.out.append("\n\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def html_to_text(html: str) -> str:
    s = _Stripper()
    s.feed(html)
    return "".join(s.out)


def markdown_to_text(md: str) -> str:
    md = re.sub(r"```.*?```", " ", md, flags=re.S)
    md = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", md)
    md = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", md)
    md = re.sub(r"https?://\S+", " ", md)
    md = re.sub(r"^\s{0,3}#{1,6}\s*", "", md, flags=re.M)
    md = re.sub(r"^\s*[-*+]\s+", "\n", md, flags=re.M)
    md = re.sub(r"^\s*\d+[.)]\s+", "\n", md, flags=re.M)
    md = re.sub(r"[*_`~>]+", "", md)
    return md


def docx_to_text(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            root = ET.fromstring(z.read("word/document.xml"))
    except Exception as e:  # noqa: BLE001
        raise DocumentError("Não consegui ler este arquivo DOCX.") from e
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    paras = []
    for p in root.iter(ns + "p"):
        paras.append("".join(t.text or "" for t in p.iter(ns + "t")))
    return "\n\n".join(paras)


# ---------------------------------------------------------------- entrada principal
IMAGES = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".gif", ".webp"}
SUPPORTED = {".pdf", ".txt", ".md", ".markdown", ".html", ".htm", ".docx", ".text"} | IMAGES


def load_document(filename: str, data: bytes) -> dict:
    ext = PurePath(filename or "").suffix.lower()
    if ext not in SUPPORTED:
        raise DocumentError(f"Formato '{ext or '?'}' não suportado. Use PDF, DOCX, TXT, MD, HTML ou imagem.")
    if ext in IMAGES:
        import ocr
        try:
            blocks = ocr.ocr_image(data)
        except ocr.OcrUnavailable as e:
            raise DocumentError("O reconhecimento de texto (OCR) não está disponível neste computador.") from e
        except ValueError as e:
            raise DocumentError(str(e)) from e
        doc = build_document([(None, p) for p in (_join_lines(b) for b in blocks) if p])
        if not doc["paragraphs"]:
            raise DocumentError("Não encontrei texto nesta imagem.")
        doc["ocr"] = True
        return doc
    if ext == ".pdf":
        paragraphs, n_pages, ocr_pages = extract_pdf(data)
        doc = build_document(paragraphs, pages=n_pages)
        doc["ocr"] = ocr_pages > 0
        if not doc["paragraphs"]:
            raise DocumentError("Não encontrei texto neste PDF (nem como texto selecionável, nem lendo as imagens das páginas).")
        return doc
    if ext == ".docx":
        text = docx_to_text(data)
    elif ext in (".html", ".htm"):
        text = html_to_text(decode_bytes(data))
    elif ext in (".md", ".markdown"):
        text = markdown_to_text(decode_bytes(data))
    else:
        text = decode_bytes(data)
    doc = parse_text(text)
    if not doc["paragraphs"]:
        raise DocumentError("O arquivo não contém texto para ler.")
    return doc

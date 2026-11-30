"""OCR offline para PDFs escaneados e imagens.

Ordem de preferência:
  1. OCR do próprio Windows (Windows.Media.Ocr) — já vem no Windows 10/11, sem instalar nada além dos pacotes `winrt-*`.
  2. Tesseract (via PyMuPDF), se estiver instalado (Linux/macOS ou Windows com Tesseract).
Cada página vira uma lista de blocos (texto, topo, base) com coordenadas relativas à altura da página (0..1).
"""
import asyncio
import os
import shutil
import statistics
import threading

OCR_DPI = 200
MAX_OCR_PAGES = 500

_lock = threading.Lock()
_backend: str | None | bool = False   # False = ainda não detectado


class OcrUnavailable(Exception):
    pass


# ---------------------------------------------------------------- detecção
def _windows_engine():
    from winrt.windows.globalization import Language
    from winrt.windows.media.ocr import OcrEngine

    for tag in ("pt-BR", "pt-PT", "pt"):
        lang = Language(tag)
        if OcrEngine.is_language_supported(lang):
            return OcrEngine.try_create_from_language(lang)
    return OcrEngine.try_create_from_user_profile_languages()


def _tesseract_ok() -> bool:
    if os.environ.get("TESSDATA_PREFIX"):
        return True
    exe = shutil.which("tesseract")
    if not exe:
        for p in (r"C:\Program Files\Tesseract-OCR\tesseract.exe", r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"):
            if os.path.exists(p):
                exe = p
                break
    if not exe:
        return False
    tessdata = os.path.join(os.path.dirname(exe), "tessdata")
    if os.path.isdir(tessdata):
        os.environ.setdefault("TESSDATA_PREFIX", tessdata)
    return True


def backend() -> str | None:
    """'windows', 'tesseract' ou None."""
    global _backend
    if _backend is False:
        found = None
        try:
            if _windows_engine() is not None:
                found = "windows"
        except Exception:  # noqa: BLE001 - pacote winrt ausente ou sistema não-Windows
            pass
        if not found and _tesseract_ok():
            found = "tesseract"
        _backend = found
    return _backend


UNAVAILABLE_MSG = ("Este PDF não tem texto selecionável (parece escaneado/imagem) e o reconhecimento de texto (OCR) "
                   "não está disponível neste computador. No Windows 10/11 ele funciona sozinho; em outros sistemas, "
                   "instale o Tesseract com o idioma português.")


# ---------------------------------------------------------------- Windows OCR
async def _win_ocr(png: bytes):
    from winrt.windows.graphics.imaging import BitmapDecoder
    from winrt.windows.storage.streams import DataWriter, InMemoryRandomAccessStream

    stream = InMemoryRandomAccessStream()
    writer = DataWriter(stream)
    writer.write_bytes(png)
    await writer.store_async()
    await writer.flush_async()
    writer.detach_stream()
    stream.seek(0)
    decoder = await BitmapDecoder.create_async(stream)
    bitmap = await decoder.get_software_bitmap_async()
    result = await _windows_engine().recognize_async(bitmap)
    lines = []
    for line in result.lines:
        words = list(line.words)
        if not words:
            continue
        top = min(w.bounding_rect.y for w in words)
        bottom = max(w.bounding_rect.y + w.bounding_rect.height for w in words)
        left = min(w.bounding_rect.x for w in words)
        lines.append((line.text, top, bottom, left))
    return lines


def _group_lines(lines, height: float) -> list[tuple[str, float, float]]:
    """Agrupa linhas em parágrafos pelo espaço vertical entre elas."""
    if not lines:
        return []
    lines = sorted(lines, key=lambda l: l[1])
    med_h = statistics.median(l[2] - l[1] for l in lines) or 1
    blocks, cur = [], [lines[0]]
    for prev, line in zip(lines, lines[1:]):
        gap = line[1] - prev[2]
        if gap > med_h * 0.9:
            blocks.append(cur)
            cur = []
        cur.append(line)
    blocks.append(cur)
    out = []
    for b in blocks:
        out.append(("\n".join(l[0] for l in b), b[0][1] / height, b[-1][2] / height))
    return out


def _ocr_png_windows(png: bytes, height: int):
    lines = asyncio.run(_win_ocr(png))
    return _group_lines(lines, height)


# ---------------------------------------------------------------- Tesseract (via PyMuPDF)
def _ocr_page_tesseract(page):
    tp = page.get_textpage_ocr(language="por+eng", dpi=OCR_DPI, full=True)
    h = page.rect.height or 842
    return [(b[4], b[1] / h, b[3] / h) for b in page.get_text("blocks", textpage=tp) if b[6] == 0 and b[4].strip()]


# ---------------------------------------------------------------- API
def ocr_page(page) -> list[tuple[str, float, float]]:
    """OCR de uma página do PyMuPDF. Devolve [(texto, topo, base)] com topo/base em fração da altura."""
    kind = backend()
    if kind is None:
        raise OcrUnavailable(UNAVAILABLE_MSG)
    with _lock:
        if kind == "windows":
            import pymupdf
            pix = page.get_pixmap(dpi=OCR_DPI, colorspace=pymupdf.csRGB, alpha=False)
            return _ocr_png_windows(pix.tobytes("png"), pix.height)
        return _ocr_page_tesseract(page)


def ocr_image(data: bytes) -> list[str]:
    """OCR de um arquivo de imagem (PNG, JPG, ...). Devolve a lista de parágrafos."""
    import pymupdf
    try:
        img = pymupdf.open(stream=data)
        pdf = pymupdf.open("pdf", img.convert_to_pdf())
    except Exception as e:  # noqa: BLE001
        raise ValueError("Não consegui abrir esta imagem.") from e
    blocks = []
    for page in pdf:
        blocks.extend(t for t, _, _ in ocr_page(page))
    return blocks

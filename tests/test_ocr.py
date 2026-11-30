import pytest
import ocr
from documents import load_document
from make_pdf import make_scanned_pdf, make_text_png

needs_ocr = pytest.mark.skipif(ocr.backend() is None, reason="OCR indisponível neste sistema")


def flat(doc):
    return " ".join(s for p in doc["paragraphs"] for s in p["sentences"])


@needs_ocr
def test_scanned_pdf_is_read_with_ocr():
    doc = load_document("scan.pdf", make_scanned_pdf(3))
    text = flat(doc)
    assert doc["ocr"] is True and doc["stats"]["pages"] == 3
    assert "Silva" in text and "mercado" in text          # hifenização juntada também no OCR
    assert "Confidencial" not in text and "Página 1 de" not in text   # cabeçalho/rodapé removidos


@needs_ocr
def test_image_is_read_with_ocr():
    doc = load_document("foto.png", make_text_png())
    assert doc["ocr"] is True and "mundo" in flat(doc)


def test_text_pdf_does_not_use_ocr():
    from make_pdf import make_pdf
    assert load_document("a.pdf", make_pdf(2))["ocr"] is False


def test_library_limit(tmp_path):
    from library import Library
    lib = Library(str(tmp_path), max_docs=2)
    ids = [lib.save({"title": str(i), "paragraphs": [{"page": None, "sentences": [f"Frase {i}."]}],
                     "stats": {"sentences": 1}})["id"] for i in range(3)]
    assert {m["id"] for m in lib.list()} == set(ids[1:])
    assert lib.get(ids[0]) is None

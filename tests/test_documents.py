import io, zipfile
import pytest
from documents import load_document, DocumentError
from make_pdf import make_pdf


def flat(doc):
    return [s for p in doc["paragraphs"] for s in p["sentences"]]


def test_pdf_removes_header_footer():
    doc = load_document("rel.pdf", make_pdf(pages=5))
    text = " ".join(flat(doc))
    assert "Confidencial" not in text and "Relatório Anual" not in text
    assert "Página 1 de" not in text and "de 5" not in text
    assert doc["stats"]["pages"] == 5


def test_pdf_hyphenation_joined():
    text = " ".join(flat(load_document("a.pdf", make_pdf(pages=3))))
    assert "mercado" in text and "exemplo" in text
    assert "merca-" not in text and "exem-" not in text


def test_pdf_abbreviation_sentences():
    sents = flat(load_document("a.pdf", make_pdf(pages=3)))
    assert any(s.startswith("O Sr. Silva comprou 3,5 kg de maçã.") for s in sents)


def test_pdf_paragraph_continues_across_pages():
    text = " ".join(flat(load_document("a.pdf", make_pdf(pages=3))))
    assert "não termina aqui continuando a frase da página anterior" in text


def test_pdf_page_numbers_recorded():
    doc = load_document("a.pdf", make_pdf(pages=3))
    pages = {p["page"] for p in doc["paragraphs"]}
    assert 1 in pages and 2 in pages


def test_pdf_scanned_raises_clear_error():
    with pytest.raises(DocumentError) as e:
        load_document("scan.pdf", make_pdf(pages=2, empty=True))
    assert "texto" in str(e.value).lower()


def test_corrupt_pdf():
    with pytest.raises(DocumentError):
        load_document("x.pdf", b"%PDF-1.4 lixo")


def test_txt_utf8_and_latin1():
    assert flat(load_document("a.txt", "Olá, coração. Tudo bem?".encode("utf-8"))) == ["Olá, coração.", "Tudo bem?"]
    assert flat(load_document("a.txt", "Olá, coração.".encode("latin-1"))) == ["Olá, coração."]


def test_markdown_symbols_stripped():
    doc = load_document("a.md", "# Título\n\nTexto com **negrito** e [link](http://x.com) aqui.\n\n- item um\n- item dois".encode())
    text = " ".join(flat(doc))
    assert "#" not in text and "**" not in text and "http" not in text
    assert "negrito" in text and "link" in text and "item um" in text


def test_html_stripped():
    html = b"<html><head><style>p{}</style><script>var x=1;</script></head><body><h1>Oi</h1><p>Texto <b>forte</b>.</p></body></html>"
    text = " ".join(flat(load_document("a.html", html)))
    assert "var x" not in text and "p{}" not in text and "Texto forte." in text


def test_docx():
    xml = ('<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
           '<w:p><w:r><w:t>Primeiro parágrafo.</w:t></w:r></w:p><w:p><w:r><w:t>Segundo </w:t></w:r><w:r><w:t>parágrafo.</w:t></w:r></w:p>'
           '</w:body></w:document>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", xml)
    doc = load_document("a.docx", buf.getvalue())
    assert flat(doc) == ["Primeiro parágrafo.", "Segundo parágrafo."]


def test_unsupported_extension():
    with pytest.raises(DocumentError):
        load_document("a.exe", b"MZ")

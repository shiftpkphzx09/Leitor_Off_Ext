"""Gera PDFs de teste (cabeçalho/rodapé repetidos, hifenização, parágrafos entre páginas)."""
import pymupdf as fitz

BODY = [
    ["O Sr. Silva comprou 3,5 kg de maçã. Depois foi ao merca-", "do e viu o Dr. Souza. Ele disse: \"Olá!\" e saiu."],
    ["Segundo parágrafo da página. Contém uma frase sem final claro e que", "continua na página seguinte porque não termina aqui"],
    ["continuando a frase da página anterior. Fim do bloco."],
    ["Terceiro parágrafo com exem-", "plo de palavra separada."],
]


def make_pdf(pages=4, header=True, footer=True, empty=False) -> bytes:
    doc = fitz.open()
    for n in range(1, pages + 1):
        page = doc.new_page(width=595, height=842)
        if empty:
            continue
        if header:
            page.insert_text((72, 40), "Relatório Anual 2026 - Confidencial", fontsize=9)
        if footer:
            page.insert_text((260, 815), f"Página {n} de {pages}", fontsize=9)
        y = 120
        paras = BODY[(n - 1) % len(BODY):] if n > 1 else BODY[:2]
        if n == 2:
            paras = BODY[2:]
        for lines in paras:
            for line in lines:
                page.insert_text((72, y), line, fontsize=11)
                y += 15
            y += 28  # espaço entre parágrafos
    data = doc.tobytes()
    doc.close()
    return data


def make_scanned_pdf(pages=3) -> bytes:
    """Mesmo conteúdo de make_pdf, mas cada página vira uma imagem (sem texto selecionável)."""
    src = fitz.open(stream=make_pdf(pages))
    out = fitz.open()
    for p in src:
        pix = p.get_pixmap(dpi=150)
        np_ = out.new_page(width=p.rect.width, height=p.rect.height)
        np_.insert_image(np_.rect, pixmap=pix)
    data = out.tobytes()
    out.close(); src.close()
    return data


def make_text_png(text="Olá, mundo. Esta imagem tem texto em português.") -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=500, height=120)
    page.insert_text((20, 60), text, fontsize=14)
    return page.get_pixmap(dpi=150).tobytes("png")

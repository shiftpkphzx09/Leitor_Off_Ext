"""Limpeza de texto, divisão em parágrafos e frases (otimizado para português)."""
import re

MAX_SEGMENT = 260  # tamanho máximo de um trecho enviado ao sintetizador

ABBREV = {
    "sr", "sra", "srta", "dr", "dra", "prof", "profa", "eng", "av", "ex", "pág", "pag", "fig", "cap",
    "vol", "art", "tel", "obs", "cia", "ltda", "ed", "p", "pp", "min", "máx", "aprox", "mr", "mrs",
    "ms", "st", "vs", "nº", "no", "cel", "gen", "ten", "cap", "dep", "sen", "exmo", "exma", "pe",
    "ilmo", "ilma", "etc.", "jr", "sto", "sta", "fl", "fls", "inc", "apt", "cj", "esq", "dir", "pl",
}

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f​‌‍﻿­]")
_BOUNDARY = re.compile(r"([.!?…]+[\"”’')\]»]*)(\s+)")
_OPENERS = "\"“‘'(«[¿¡—–-"


def clean(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ")
    text = _CONTROL.sub("", text)
    text = re.sub(r"[ \t -   　]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _ends_sentence(s: str) -> bool:
    return bool(re.search(r"[.!?…:][\"”’')\]»]*$", s))


def split_paragraphs(text: str) -> list[str]:
    """Blocos separados por linha em branco; quebras simples viram espaço (texto 'quebrado' de PDF),
    exceto quando a linha anterior termina uma frase ou é curta como um título."""
    paragraphs: list[str] = []
    for block in re.split(r"\n\s*\n", clean(text)):
        cur: list[str] = []
        lines = [l.strip() for l in block.split("\n") if l.strip()]
        for i, line in enumerate(lines):
            cur.append(line)
            if i + 1 < len(lines):
                nxt = lines[i + 1]
                short_title = len(line) < 50 and not re.search(r"[,;]$", line) and nxt[:1].isupper() and not _ends_sentence(line) and len(lines) > 1 and _looks_like_title(line)
                if _ends_sentence(line) and nxt[:1] in ("•", "-", "–", "*") or short_title:
                    paragraphs.append(" ".join(cur))
                    cur = []
        if cur:
            paragraphs.append(" ".join(cur))
    return [re.sub(r"\s+", " ", p).strip() for p in paragraphs if p.strip()]


def _looks_like_title(line: str) -> bool:
    words = line.split()
    return len(words) <= 8 and not line.endswith((",", ";"))


def _chunk(sentence: str) -> list[str]:
    if len(sentence) <= MAX_SEGMENT:
        return [sentence]
    pieces = re.split(r"(?<=[,;:])\s+", sentence)
    out: list[str] = []
    cur = ""
    for piece in pieces:
        for sub in _hard_wrap(piece):
            if cur and len(cur) + 1 + len(sub) > MAX_SEGMENT:
                out.append(cur)
                cur = sub
            else:
                cur = f"{cur} {sub}".strip()
    if cur:
        out.append(cur)
    return out


def _hard_wrap(piece: str) -> list[str]:
    if len(piece) <= MAX_SEGMENT:
        return [piece]
    out, cur = [], ""
    for w in piece.split(" "):
        if cur and len(cur) + 1 + len(w) > MAX_SEGMENT:
            out.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        out.append(cur)
    return out


def split_sentences(paragraph: str) -> list[str]:
    par = re.sub(r"\s+", " ", paragraph).strip()
    if not par:
        return []
    sentences: list[str] = []
    start = 0
    for m in _BOUNDARY.finditer(par):
        end = m.end(1)
        nxt = par[m.end():m.end() + 1]
        if not nxt:
            continue
        # a próxima frase deve começar com maiúscula, número ou abertura de aspas
        if not (nxt.isupper() or nxt.isdigit() or nxt in _OPENERS):
            continue
        marks = m.group(1)
        if marks == ".":
            before = par[start:m.start(1)]
            tok = re.search(r"([\w.ºª°]+)$", before)
            word = tok.group(1) if tok else ""
            low = word.lower().strip(".")
            if low in ABBREV or (len(word) == 1 and word.isalpha() and word.isupper()):
                continue
            if re.fullmatch(r"(?:[A-Za-zÀ-ú]\.)+[A-Za-zÀ-ú]", word):  # "p.ex", "a.C"
                continue
        sentences.append(par[start:end].strip())
        start = m.end()
    tail = par[start:].strip()
    if tail:
        sentences.append(tail)
    out: list[str] = []
    for s in sentences:
        out.extend(_chunk(s))
    return out


def build_document(paragraphs: list[tuple[int | None, str]], pages: int | None = None) -> dict:
    result = []
    n_sent = 0
    n_chars = 0
    for page, text in paragraphs:
        sents = split_sentences(text)
        if not sents:
            continue
        n_sent += len(sents)
        n_chars += sum(len(s) for s in sents)
        result.append({"page": page, "sentences": sents})
    return {"paragraphs": result, "stats": {"sentences": n_sent, "chars": n_chars, "pages": pages}}


def parse_text(text: str) -> dict:
    return build_document([(None, p) for p in split_paragraphs(text)])

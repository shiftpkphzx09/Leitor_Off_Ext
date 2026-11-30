"""Prepara o texto para ser falado: expande abreviações, remove símbolos que o sintetizador lê mal."""
import re
import unicodedata

_URL = re.compile(r"(?:https?://|www\.)\S+", re.I)
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
_CITATION = re.compile(r"\[\s*\d+(?:\s*[,–-]\s*\d+)*\s*\]")
_REAIS = re.compile(r"R\$\s*(\d{1,3}(?:\.\d{3})*|\d+)(?:,(\d{1,2}))?")
_THOUSANDS = re.compile(r"(?<=\d)\.(?=\d{3}(?:\D|$))")

ABBREV = {
    "sr": "senhor", "sra": "senhora", "srta": "senhorita", "srs": "senhores", "sras": "senhoras",
    "dr": "doutor", "dra": "doutora", "drs": "doutores", "dras": "doutoras",
    "prof": "professor", "profa": "professora", "profs": "professores", "profas": "professoras",
    "eng": "engenheiro", "enga": "engenheira", "av": "avenida", "exmo": "excelentíssimo",
    "exma": "excelentíssima", "ilmo": "ilustríssimo", "ilma": "ilustríssima", "pág": "página",
    "pag": "página", "págs": "páginas", "pags": "páginas", "cap": "capítulo", "caps": "capítulos",
    "fig": "figura", "figs": "figuras", "tel": "telefone", "ed": "edição", "vol": "volume",
    "vols": "volumes", "art": "artigo", "arts": "artigos", "núm": "número", "num": "número",
    "obs": "observação", "ref": "referência", "refs": "referências", "jr": "júnior",
    "ltda": "limitada", "cia": "companhia", "apt": "apartamento", "aprox": "aproximadamente",
    "etc": "etcétera", "cf": "conforme", "gen": "general", "cel": "coronel", "sgt": "sargento",
}
_ABBREV_RE = re.compile(r"(?<![\wÀ-ÿ])(" + "|".join(sorted(ABBREV, key=len, reverse=True)) + r")\.", re.I)
_PHRASES = [
    (re.compile(r"\bp\.\s?ex\.", re.I), "por exemplo"),
    (re.compile(r"\be\.g\.", re.I), "por exemplo"),
    (re.compile(r"\bi\.e\.", re.I), "isto é"),
    (re.compile(r"\ba\.\s?C\."), "antes de Cristo"),
    (re.compile(r"\bd\.\s?C\."), "depois de Cristo"),
    (re.compile(r"\bn\.?[ºo°]\s?(?=\d)", re.I), "número "),
    (re.compile(r"(?<=\d)\s?°\s?C\b"), " graus Celsius"),
    (re.compile(r"(?<=\d)\s?km\b"), " quilômetros"),
    (re.compile(r"(?<=\d)\s?kg\b"), " quilos"),
    (re.compile(r"(?<=\d)\s?cm\b"), " centímetros"),
    (re.compile(r"(?<=\d)\s?mm\b"), " milímetros"),
]


def _expand_abbrev(m: re.Match) -> str:
    raw = m.group(1)
    word = ABBREV[raw.lower()]
    word = word.capitalize() if raw[:1].isupper() else word
    return word + ("." if not m.string[m.end():].strip() else "")  # mantém o ponto final do texto


def _reais(m: re.Match) -> str:
    whole = m.group(1).replace(".", "")
    cents = m.group(2)
    out = f"{whole} {'real' if whole == '1' else 'reais'}"
    if cents and int(cents) > 0:
        c = int(cents.ljust(2, "0"))
        out += f" e {c} {'centavo' if c == 1 else 'centavos'}"
    return out


def prepare_speech(text: str) -> str | None:
    """Devolve o texto pronto para falar, ou None se não houver nada pronunciável."""
    t = text
    for rx, repl in _PHRASES:
        t = rx.sub(repl, t)
    t = _ABBREV_RE.sub(_expand_abbrev, t)
    t = _URL.sub(" link ", t)
    t = _EMAIL.sub(" e-mail ", t)
    t = _CITATION.sub("", t)
    t = _REAIS.sub(_reais, t)
    t = _THOUSANDS.sub("", t)
    t = t.replace("&", " e ").replace("§", " parágrafo ")
    t = re.sub(r"^\s*[—–-]\s+", "", t)       # travessão de diálogo no começo
    t = re.sub(r"\s[—–]\s", ", ", t)         # travessão como pausa
    t = t.translate({ord(c): None for c in "“”«»\"*_#~^|\\<>{}"})
    t = t.replace("…", "...").replace("‘", "'").replace("’", "'")
    t = "".join(c for c in t if unicodedata.category(c) not in ("So", "Cs", "Co", "Cn", "Cc", "Cf"))
    t = re.sub(r"\s+", " ", t).strip()
    return t if re.search(r"[\wÀ-ÿ]", t) else None

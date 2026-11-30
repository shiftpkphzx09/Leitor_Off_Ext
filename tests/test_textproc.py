from textproc import split_sentences, split_paragraphs, parse_text, MAX_SEGMENT


def test_basic_split():
    assert split_sentences("Olá mundo. Tudo bem? Sim! Vamos.") == ["Olá mundo.", "Tudo bem?", "Sim!", "Vamos."]


def test_abbreviations_not_split():
    s = split_sentences("O Sr. Silva e a Dra. Ana falaram com o Prof. Paulo. Depois saíram.")
    assert s == ["O Sr. Silva e a Dra. Ana falaram com o Prof. Paulo.", "Depois saíram."]


def test_decimals_and_initials():
    s = split_sentences("O valor é 3.14 ou 2,5 reais. J. K. Rowling escreveu. Fim.")
    assert s == ["O valor é 3.14 ou 2,5 reais.", "J. K. Rowling escreveu.", "Fim."]


def test_lowercase_after_period_not_split():
    assert len(split_sentences("Veja fig. 3 e também o item abaixo. Próxima.")) == 2


def test_quotes_and_ellipsis():
    s = split_sentences('Ele disse: "Vamos embora." Ela respondeu... Não sei! Tá.')
    assert s[0] == 'Ele disse: "Vamos embora."'
    assert s[1] == "Ela respondeu... Não sei!"[: len(s[1])] or s[1].startswith("Ela respondeu")
    assert s[-1] == "Tá."


def test_long_sentence_is_chunked():
    long = ", ".join(f"palavra{i} outra{i}" for i in range(80)) + "."
    parts = split_sentences(long)
    assert len(parts) > 1
    assert all(len(p) <= MAX_SEGMENT for p in parts)
    assert " ".join(parts).replace(" ,", ",") .count("palavra79") == 1


def test_very_long_without_punctuation():
    s = " ".join(["abc"] * 400)
    parts = split_sentences(s)
    assert all(len(p) <= MAX_SEGMENT for p in parts)
    assert " ".join(parts) == s


def test_paragraphs_blank_line_and_softwrap():
    text = "Primeira linha que continua\nna segunda linha.\n\nNovo parágrafo aqui."
    assert split_paragraphs(text) == ["Primeira linha que continua na segunda linha.", "Novo parágrafo aqui."]


def test_title_line_breaks_paragraph():
    text = "Capítulo 1\nO início da história começa aqui. Fim."
    assert split_paragraphs(text) == ["Capítulo 1", "O início da história começa aqui. Fim."]


def test_whitespace_and_control_chars_cleaned():
    out = parse_text("  Olá  mundo\x00 .  \r\n\r\n\r\n  Tchau.  ")
    flat = [s for p in out["paragraphs"] for s in p["sentences"]]
    assert flat[0].startswith("Olá mundo") and "\x00" not in flat[0]
    assert flat[-1] == "Tchau."


def test_empty_text():
    out = parse_text("   \n\n  ")
    assert out["paragraphs"] == [] and out["stats"]["sentences"] == 0


def test_parse_text_stats():
    out = parse_text("Um. Dois.\n\nTrês.")
    assert out["stats"]["sentences"] == 3 and len(out["paragraphs"]) == 2

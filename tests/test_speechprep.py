from speechprep import prepare_speech


def test_abbreviations_expanded():
    assert prepare_speech("O Sr. Silva e a Dra. Ana") == "O Senhor Silva e a Doutora Ana"


def test_currency_and_thousands():
    assert prepare_speech("Custa R$ 1.250,50 hoje") == "Custa 1250 reais e 50 centavos hoje"
    assert prepare_speech("Paguei R$ 1,00") == "Paguei 1 real"


def test_urls_emails_citations_removed():
    out = prepare_speech("Veja https://exemplo.com/x e escreva a joao@x.com [12] [3, 4].")
    assert "http" not in out and "@" not in out and "[" not in out
    assert "link" in out and "e-mail" in out


def test_symbols_and_emoji_removed_quotes_kept_text():
    assert prepare_speech("“Olá” *mundo* 😀") == "Olá mundo"


def test_dash_as_pause():
    assert prepare_speech("Ele foi — e voltou.") == "Ele foi, e voltou."


def test_units():
    assert prepare_speech("Corri 5 km e 3,5 kg") == "Corri 5 quilômetros e 3,5 quilos"


def test_unpronounceable_returns_none():
    assert prepare_speech("— * — !!!") is None
    assert prepare_speech("   ") is None


def test_plain_text_untouched():
    assert prepare_speech("Uma frase normal, com vírgula.") == "Uma frase normal, com vírgula."

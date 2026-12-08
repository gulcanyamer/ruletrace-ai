from ruletrace.text import (
    detect_language,
    jaccard,
    quote_in_text,
    shingles,
    split_sentences,
    stem,
    tokenize,
)


def test_stem_handles_plurals_and_suffixes():
    assert stem("devices") == "device"
    assert stem("logs") == "log"
    assert stem("policies") == "policy"
    assert stem("classes") == "class"
    assert stem("access") == "access"
    assert stem("retained") == "retain"


def test_tokenize_removes_stopwords_and_keeps_acronyms():
    assert tokenize("The AI tools must be approved") == ["ai", "tool", "approv"]


def test_detect_language():
    assert detect_language("Şifremi ne sıklıkla değiştirmeliyim?") == "tr"
    assert detect_language("How often should I change my password?") == "en"


def test_quote_in_text_ignores_case_and_spacing():
    source = "4.1 Passwords must be at least 14 characters long."
    assert quote_in_text("passwords must be  at least 14 characters", source)
    assert not quote_in_text("passwords must be at least 12 characters", source)
    assert not quote_in_text("", source)


def test_split_sentences():
    assert split_sentences("One rule. Two rules! 3. Three") == [
        "One rule.",
        "Two rules!",
        "3. Three",
    ]


def test_jaccard_of_shingles():
    a = shingles("employees must change their passwords every 90 days")
    assert jaccard(a, a) == 1.0
    assert jaccard(a, shingles("annual leave is 25 days per year for staff")) == 0.0

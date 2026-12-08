"""Text utilities shared by ingestion, retrieval and rule analysis.

Kept dependency-free on purpose: the tokenizer and the tiny stemmer are easy to
read, easy to test and good enough for a policy corpus.
"""

from __future__ import annotations

import re
import unicodedata

_TOKEN_RE = re.compile(r"[a-z0-9çğıöşü]+(?:[.\-][a-z0-9]+)*")
# Split after . ! ? unless the period ends a bare number such as "Section 3."
_SENTENCE_RE = re.compile(r"(?<=[.!?])(?<!\s\d\.)(?<!\s\d\d\.)\s+(?=[A-Z0-9\"'(])")

EN_STOPWORDS = frozenset(
    [
        "a",
        "an",
        "the",
        "and",
        "or",
        "of",
        "to",
        "in",
        "on",
        "for",
        "at",
        "by",
        "with",
        "from",
        "as",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "this",
        "that",
        "these",
        "those",
        "it",
        "its",
        "it's",
        "into",
        "than",
        "then",
        "there",
        "their",
        "them",
        "they",
        "we",
        "our",
        "you",
        "your",
        "he",
        "she",
        "his",
        "her",
        "do",
        "does",
        "did",
        "can",
        "could",
        "should",
        "would",
        "will",
        "shall",
        "may",
        "might",
        "must",
        "not",
        "no",
        "yes",
        "if",
        "unless",
        "about",
        "what",
        "which",
        "who",
        "whom",
        "when",
        "where",
        "why",
        "how",
        "any",
        "all",
        "each",
        "every",
        "per",
        "such",
        "other",
        "only",
        "also",
        "more",
        "most",
        "less",
        "i",
        "me",
        "my",
        "am",
        "have",
        "has",
        "had",
        "having",
        "up",
        "down",
        "out",
        "over",
        "under",
        "again",
        "further",
        "once",
        "here",
        "both",
        "few",
        "some",
        "own",
        "same",
        "so",
        "too",
        "very",
        "s",
        "t",
        "just",
        "don",
        "now",
        "via",
        "within",
        "without",
        "between",
        "after",
        "before",
        "during",
    ]
)
# Modal verbs carry the meaning of a rule; keep them out of the stop list used for rules.
RULE_KEEP = frozenset({"must", "not", "no", "may", "shall", "unless", "only", "every", "within"})

TR_STOPWORDS = frozenset(
    [
        "ve",
        "veya",
        "ile",
        "bir",
        "bu",
        "şu",
        "o",
        "da",
        "de",
        "mi",
        "mı",
        "mu",
        "mü",
        "için",
        "gibi",
        "kadar",
        "ne",
        "nasıl",
        "hangi",
        "neden",
        "kim",
        "var",
        "yok",
        "ise",
        "ama",
        "fakat",
        "çünkü",
        "daha",
        "en",
        "çok",
        "az",
        "her",
        "hiç",
        "olarak",
        "olan",
        "olur",
        "olması",
        "ya",
    ]
)

_TR_CHARS = set("çğışöüÇĞİŞÖÜ")
_TR_HINTS = frozenset(
    [
        "ve",
        "bir",
        "mi",
        "mı",
        "mu",
        "mü",
        "nedir",
        "nasıl",
        "hangi",
        "kaç",
        "gün",
        "saat",
        "şifre",
        "parola",
        "çalışan",
        "politika",
        "gerekir",
        "gerekiyor",
        "zorunlu",
        "mudur",
        "midir",
        "var",
        "yok",
        "için",
        "ile",
        "olan",
        "kişisel",
        "yurt",
        "dışı",
    ]
)


def normalize(text: str) -> str:
    """Unicode-normalize and collapse whitespace."""
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("­", "")  # soft hyphen
    return re.sub(r"\s+", " ", text).strip()


def turkish_lower(text: str) -> str:
    """Lowercase that handles Turkish dotted capital I.

    Dotless 'I' is lowered to 'i' (not 'ı') because the corpus is English and
    acronyms such as 'AI' or 'IT' must keep their spelling.
    """
    return text.replace("İ", "i").lower()


def detect_language(text: str) -> str:
    """Return 'tr' or 'en'. A heuristic: Turkish letters or frequent Turkish words."""
    if any(ch in _TR_CHARS for ch in text):
        return "tr"
    words = set(re.findall(r"\w+", turkish_lower(text)))
    return "tr" if len(words & _TR_HINTS) >= 2 else "en"


def stem(token: str) -> str:
    """A deliberately small English suffix stripper (not a full Porter stemmer)."""
    if len(token) <= 3 or token.isdigit():
        return token
    if token.endswith("ies") and len(token) > 4:
        return token[:-3] + "y"
    if token.endswith(("sses", "xes", "zes", "ches", "shes")):
        return token[:-2]
    if token.endswith("s") and not token.endswith(("ss", "us", "is")):
        return token[:-1]
    for suffix in ("ing", "ed"):
        if token.endswith(suffix) and len(token) - len(suffix) >= 4:
            return token[: -len(suffix)]
    return token


def tokenize(text: str, *, remove_stopwords: bool = True, stemming: bool = True) -> list[str]:
    tokens = _TOKEN_RE.findall(turkish_lower(normalize(text)))
    if remove_stopwords:
        tokens = [t for t in tokens if t not in EN_STOPWORDS and t not in TR_STOPWORDS]
    if stemming:
        tokens = [stem(t) for t in tokens]
    return tokens


def split_sentences(text: str) -> list[str]:
    parts = [p.strip() for p in _SENTENCE_RE.split(normalize(text))]
    return [p for p in parts if p]


def shingles(text: str, size: int = 5) -> set[str]:
    words = tokenize(text, remove_stopwords=False, stemming=False)
    if len(words) < size:
        return {" ".join(words)} if words else set()
    return {" ".join(words[i : i + size]) for i in range(len(words) - size + 1)}


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def quote_in_text(quote: str, source: str) -> bool:
    """Check whether a quotation appears in the source, ignoring case, spacing and punctuation."""

    def squash(s: str) -> str:
        return re.sub(r"[^a-z0-9çğıöşü]+", " ", turkish_lower(normalize(s))).strip()

    q = squash(quote)
    return bool(q) and q in squash(source)

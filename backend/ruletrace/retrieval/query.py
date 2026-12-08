"""Query analysis: language detection, version hints and Turkish-to-English expansion.

The demo corpus is English. For Turkish questions a small domain glossary adds
English equivalents of policy terms, so keyword retrieval still has something
to match. This is a pragmatic fallback for the offline mode; a multilingual
embedding model (sentence-transformers backend) is the real solution and the
evaluation reports both.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ruletrace.text import detect_language, turkish_lower

# Turkish stem prefix -> English expansion terms.
TR_EN_GLOSSARY: dict[str, str] = {
    "şifre": "password",
    "parola": "password",
    "değiştir": "change rotation",
    "rotasyon": "rotation",
    "karakter": "characters long",
    "uzunluk": "length characters",
    "çok faktör": "multi-factor authentication mfa",
    "mfa": "mfa multi-factor",
    "yurt dışı": "abroad",
    "yurtdışı": "abroad",
    "seyahat": "travel",
    "uzaktan": "remote work",
    "çalış": "work employees",
    "kişisel": "personal",
    "cihaz": "device devices",
    "bilgisayar": "laptop device",
    "dizüstü": "laptop",
    "gizli": "confidential",
    "kısıtlı": "restricted",
    "veri": "data",
    "olay": "incident",
    "güvenlik": "security",
    "bildir": "report",
    "saat": "hours",
    "gün": "days",
    "ay ": "months",
    "yıllık izin": "annual leave days",
    "izin": "leave approval",
    "onay": "approval",
    "kayıt": "logs records",
    "log": "logs",
    "sakla": "retained retention",
    "saklama": "retention retained",
    "ekran": "screen",
    "kilit": "lock",
    "tedarikçi": "vendor",
    "yapay zeka": "ai generative tools",
    "yapay zekâ": "ai generative tools",
    "masraf": "expense reimburse",
    "harcama": "expense",
    "ev ofis": "home office equipment",
    "ekipman": "equipment",
    "yönetici": "administrators manager",
    "hesap": "account accounts",
    "erişim": "access",
    "şifreleme": "encryption encrypted",
    "sözleşme": "contracts",
    "sürüm": "version",
    "eski": "previous old",
    "yeni": "new",
    "hastalık": "sick leave medical certificate",
    "fazla mesai": "overtime",
    "çalışma saat": "working hours",
    "deneme süresi": "probation",
    "stajyer": "interns",
    "kaç": "how many",
    "zorunlu": "must mandatory",
    "gerekli": "required must",
    "yasak": "prohibited must not",
    "kullan": "use",
}

# Acronyms and document codes (VPN, MFA, POL-SEC-001) are the same in both
# languages, so they are carried over to the English expansion unchanged.
LANGUAGE_NEUTRAL_RE = re.compile(r"\b(?:[A-Z]{2,}[A-Z0-9]*(?:-[A-Z0-9]+)*)\b")

VERSION_HINT_RE = re.compile(
    r"\b(v\d+(\.\d+)?|version \d+(\.\d+)?|(the )?(previous|old|older|earlier|current|latest|new) version( of)?|"
    r"superseded|before the update|changed|changes|eski sürüm|önceki sürüm|sürüm \d+(\.\d+)?)",
    re.IGNORECASE,
)


@dataclass
class AnalyzedQuery:
    original: str
    language: str
    retrieval_text: str
    expansions: list[str] = field(default_factory=list)
    mentions_versions: bool = False


def analyze_query(query: str) -> AnalyzedQuery:
    language = detect_language(query)
    expansions: list[str] = []
    if language == "tr":
        lowered = turkish_lower(query) + " "
        for tr, en in TR_EN_GLOSSARY.items():
            if tr in lowered:
                expansions.append(en)
        for token in LANGUAGE_NEUTRAL_RE.findall(query):
            if token.lower() not in " ".join(expansions):
                expansions.append(token)
    retrieval_text = query if not expansions else f"{query} {' '.join(expansions)}"
    return AnalyzedQuery(
        original=query,
        language=language,
        retrieval_text=retrieval_text,
        expansions=expansions,
        mentions_versions=bool(VERSION_HINT_RE.search(query)),
    )

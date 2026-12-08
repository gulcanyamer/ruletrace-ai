"""Rule-based document type classification and topic tagging.

A transparent keyword approach is used instead of a trained classifier: the
corpus is small, labels are few and the output must be explainable. Each
classification records which signal produced it.
"""

from __future__ import annotations

from collections import Counter

from ruletrace.text import tokenize

DOC_TYPES: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    # type: (code prefixes, title keywords)
    "procedure": (("SOP",), ("procedure", "process", "runbook")),
    "standard": ((), ("standard",)),
    "handbook": (("HB",), ("handbook", "manual")),
    "guideline": ((), ("guideline", "guide", "guidance")),
    "schedule": ((), ("schedule", "register")),
    "policy": (("POL",), ("policy", "policies")),
}

# Topic taxonomy for policy documents. Keywords are stemmed with the same
# tokenizer used for retrieval, so 'passwords' matches 'password'.
TOPICS: dict[str, tuple[str, ...]] = {
    "authentication": ("password", "mfa", "multi-factor", "authentication", "credential"),
    "access_control": ("access", "privileged", "account", "review", "least privilege"),
    "devices": ("device", "laptop", "personal", "byod", "mdm", "encryption", "screen"),
    "remote_work": ("remote", "abroad", "home office", "vpn", "location", "travel"),
    "data_protection": (
        "confidential",
        "restricted",
        "classification",
        "personal data",
        "transfer",
    ),
    "incident_response": ("incident", "breach", "soc", "severity", "report"),
    "retention": ("retain", "retention", "delete", "disposal", "legal hold", "log"),
    "vendor_management": ("vendor", "supplier", "questionnaire", "processing agreement"),
    "hr": ("leave", "working hours", "overtime", "expense", "conduct", "probation"),
    "ai_usage": ("ai", "generative", "artificial intelligence"),
}

_TOPIC_TOKENS = {
    topic: [tuple(tokenize(k, remove_stopwords=False)) for k in keywords]
    for topic, keywords in TOPICS.items()
}


def classify_document(title: str, doc_code: str | None) -> tuple[str, str]:
    """Return (doc_type, reason)."""
    prefix = (doc_code or "").split("-")[0]
    title_l = title.lower()
    for doc_type, (prefixes, _) in DOC_TYPES.items():
        if prefix and prefix in prefixes and doc_type != "policy":
            return doc_type, f"document code prefix '{prefix}'"
    for doc_type, (_, keywords) in DOC_TYPES.items():
        for kw in keywords:
            if kw in title_l.split() or kw in title_l:
                return doc_type, f"title keyword '{kw}'"
    if prefix == "POL":
        return "policy", "document code prefix 'POL'"
    return "other", "no matching signal"


def topic_scores(text: str) -> Counter[str]:
    tokens = tokenize(text, remove_stopwords=False)
    joined = " " + " ".join(tokens) + " "
    scores: Counter[str] = Counter()
    for topic, phrases in _TOPIC_TOKENS.items():
        for phrase in phrases:
            if not phrase:
                continue
            hits = joined.count(" " + " ".join(phrase) + " ")
            if hits:
                scores[topic] += hits
    return scores


def tag_topics(text: str, max_topics: int = 4, min_hits: int = 2) -> list[str]:
    scores = topic_scores(text)
    return [t for t, c in scores.most_common(max_topics) if c >= min_hits]

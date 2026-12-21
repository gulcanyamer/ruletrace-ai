"""Extract structured, normative rules from policy clauses.

A rule is a sentence that obliges, prohibits, permits or exempts something.
Each rule is annotated with machine-comparable attributes:

- modality: obligation | prohibition | permission | exemption
- quantities: numbers with units and a bound (min, max, period, exact)
- conditions: 'unless', 'if', 'only ...', 'subject to', 'with approval' clauses
- scope: qualifiers that narrow who/where the rule applies (abroad, interns, ...)
- data classes: Public / Internal / Confidential / Restricted
- topics: fine-grained subjects used to find comparable rules across documents

The extraction is pattern-based. It is transparent and fast, and its errors
are easy to inspect, which matters more here than squeezing out recall. Its
limits (long compound sentences, implicit rules, unusual wording) are listed in
docs/limitations.md.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import StrEnum

from ruletrace.retrieval.index import ChunkRecord
from ruletrace.text import split_sentences, tokenize


class Modality(StrEnum):
    OBLIGATION = "obligation"
    PROHIBITION = "prohibition"
    PERMISSION = "permission"
    EXEMPTION = "exemption"


@dataclass(frozen=True, slots=True)
class Quantity:
    value: float
    unit: str  # normalised unit, e.g. 'hours', 'days', 'characters'
    dimension: str  # 'time', 'length', 'money', 'count'
    bound: str  # 'min' | 'max' | 'period' | 'exact'
    text: str

    @property
    def normalised(self) -> float:
        return self.value * _TIME_IN_HOURS.get(self.unit, 1.0)


@dataclass(slots=True)
class Rule:
    rule_id: str
    record: ChunkRecord
    sentence: str
    modality: Modality
    quantities: list[Quantity] = field(default_factory=list)
    conditions: list[str] = field(default_factory=list)
    scope: set[str] = field(default_factory=set)
    data_classes: set[str] = field(default_factory=set)
    topics: set[str] = field(default_factory=set)
    content_tokens: set[str] = field(default_factory=set)
    # Content tokens of the main clause, with conditions ('unless ...', 'with
    # approval ...') removed: what the rule is about, not when it applies.
    subject_tokens: set[str] = field(default_factory=set)
    main_clause: str = ""

    @property
    def is_conditional(self) -> bool:
        return bool(self.conditions)


# --------------------------------------------------------------------- patterns

_MODALITY_PATTERNS: list[tuple[Modality, re.Pattern[str]]] = [
    (
        Modality.EXEMPTION,
        re.compile(
            r"\b(is|are) not (required|mandatory|necessary)\b|\bno longer required\b|\bneed not\b"
            r"|\bnot mandatory\b|\b(is|are) optional\b",
            re.I,
        ),
    ),
    (
        Modality.PROHIBITION,
        re.compile(
            r"\b(must|shall|may|can) ?(not|never)\b|\bcannot\b|\b(is|are) (not permitted|prohibited|forbidden|not allowed)\b",
            re.I,
        ),
    ),
    (
        Modality.OBLIGATION,
        re.compile(
            r"\b(must|shall|is required to|are required to|is required|are required|requires?)\b"
            r"|\b(is|are) mandatory\b",
            re.I,
        ),
    ),
    (
        Modality.PERMISSION,
        re.compile(
            r"\b(may|can|is permitted|are permitted|is allowed|are allowed|are eligible|is eligible|is entitled|are entitled)\b",
            re.I,
        ),
    ),
]

_CONDITION_RE = re.compile(
    r"\b(unless\b[^.,;]*|if\b[^.,;]*|only (?:through|if|when|with|after|for)\b[^.,;]*|except\b[^.,;]*|"
    r"subject to\b[^.,;]*|provided that\b[^.,;]*|with (?:prior )?(?:written )?(?:approval|sponsor approval)\b[^.,;]*|"
    r"(?:requires|require) prior\b[^.;]*|when\b[^.,;]*)",
    re.I,
)

_SCOPE_TERMS = {
    "abroad": r"\babroad\b|\btravel(l)?ing\b|\binternational\b",
    "high_risk_country": r"\bhigh-risk\b",
    "public_space": r"\bpublic (spaces?|wi-?fi)\b",
    "administrators": r"\badministrators?\b|\bprivileged\b",
    "contractors": r"\bcontractors?\b",
    "interns": r"\binterns?\b",
    "personal_data": r"\bpersonal data\b",
    "production": r"\bproduction\b",
}
_SCOPE_RES = {k: re.compile(v, re.I) for k, v in _SCOPE_TERMS.items()}

_CLASS = r"(?:public|internal|confidential|restricted)"
_DATA_NOUN = r"(?:data|information|documents?|files?)"

_UNITS = {
    "minute": ("minutes", "time"),
    "minutes": ("minutes", "time"),
    "hour": ("hours", "time"),
    "hours": ("hours", "time"),
    "day": ("days", "time"),
    "days": ("days", "time"),
    "business day": ("business_days", "time"),
    "business days": ("business_days", "time"),
    "week": ("weeks", "time"),
    "weeks": ("weeks", "time"),
    "month": ("months", "time"),
    "months": ("months", "time"),
    "year": ("years", "time"),
    "years": ("years", "time"),
    "character": ("characters", "length"),
    "characters": ("characters", "length"),
    "eur": ("EUR", "money"),
    "euro": ("EUR", "money"),
    "euros": ("EUR", "money"),
    "attempt": ("attempts", "count"),
    "attempts": ("attempts", "count"),
    "failed login attempts": ("attempts", "count"),
}
_TIME_IN_HOURS = {
    "minutes": 1 / 60,
    "hours": 1,
    "days": 24,
    "business_days": 24 * 7 / 5,
    "weeks": 168,
    "months": 730,
    "years": 8760,
}
_QUANTITY_RE = re.compile(
    r"(?P<num>\d+(?:\.\d+)?)\s*(?P<unit>business days?|failed login attempts|minutes?|hours?|days?|weeks?|months?|years?|characters?|eur|euros?|attempts?)\b",
    re.I,
)
_WORD_QUANTITIES = {
    r"\bevery quarter\b|\bquarterly\b": (3, "months", "period"),
    r"\bannually\b|\bevery year\b": (12, "months", "period"),
    r"\bimmediately\b": (0, "hours", "max"),
}
_BOUND_HINTS = [
    ("min", re.compile(r"(at least|minimum of|no less than|not less than)\s*$", re.I)),
    (
        "max",
        re.compile(
            r"(maximum of|up to|within|no older than|not exceed|no more than|at most|maximum)\s*$",
            re.I,
        ),
    ),
    ("period", re.compile(r"(every|each)\s*$", re.I)),
]

# Fine-grained rule topics: (all-of tokens, any-of tokens). Tokens are stemmed.
RULE_TOPICS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "password_rotation": (("password",), ("change", "rotation", "rotate")),
    "password_length": (("password",), ("character", "length", "long")),
    "mfa": ((), ("mfa", "multi-factor")),
    "screen_lock": (("screen", "lock"), ()),
    "account_lockout": (("lock",), ("fail", "login", "attempt")),
    "incident_reporting": (("incident",), ("report",)),
    "log_retention": (("log",), ("retain", "retention")),
    "work_abroad": (("abroad",), ("work",)),
    "work_abroad_approval": (("abroad", "approval"), ()),
    "personal_devices": (("personal", "device"), ()),
    "device_data_access": (
        ("device",),
        ("confidential", "restricted", "internal", "company-managed"),
    ),
    "data_transfer": (("transfer",), ("data",)),
    "ai_tools": ((), ("ai", "generative")),
    "vendor_assessment": (("vendor",), ("assessment", "questionnaire", "audit")),
    "access_review": (("access", "review"), ()),
    "home_office_expense": ((), ("reimburse",)),
    "annual_leave": (("leave",), ("annual", "carri", "carry")),
    "account_deprovisioning": (("account",), ("disabl", "expire")),
    "remote_access_channel": ((), ("vpn", "vdi")),
}

# Sections that describe the document rather than state rules.
NON_NORMATIVE_SECTIONS = {"purpose", "welcome", "introduction", "definitions", "overview"}

# Synonyms folded together when comparing rule wording.
SYNONYMS = {"rotation": "change", "rotate": "change", "laptop": "device", "computer": "device"}

# Phrases that turn an obligation into an implicit prohibition of the contrasting
# term, e.g. "must use company-managed devices" implies "personal devices must not".
CONTRASTS = [("company-managed", "personal")]


# --------------------------------------------------------------------- extraction


def detect_modality(sentence: str) -> Modality | None:
    for modality, pattern in _MODALITY_PATTERNS:
        if pattern.search(sentence):
            return modality
    return None


def extract_quantities(sentence: str) -> list[Quantity]:
    found: list[Quantity] = []
    for m in _QUANTITY_RE.finditer(sentence):
        unit, dimension = _UNITS[m.group("unit").lower()]
        before = sentence[max(0, m.start() - 30) : m.start()]
        bound = "exact"
        for name, pattern in _BOUND_HINTS:
            if pattern.search(before):
                bound = name
                break
        found.append(Quantity(float(m.group("num")), unit, dimension, bound, m.group(0)))
    for pattern, (value, unit, bound) in _WORD_QUANTITIES.items():
        wm = re.search(pattern, sentence, re.I)
        if wm:
            found.append(Quantity(float(value), unit, "time", bound, wm.group(0)))
    return found


def extract_data_classes(sentence: str) -> set[str]:
    classes = set()
    for m in re.finditer(
        rf"\b{_CLASS}(?:\s+(?:or|and)\s+{_CLASS})*\s+{_DATA_NOUN}\b", sentence, re.I
    ):
        classes.update(c.lower() for c in re.findall(_CLASS, m.group(0), re.I))
    return classes


def extract_topics(sentence: str) -> set[str]:
    tokens = set(tokenize(sentence, remove_stopwords=False))
    joined = sentence.lower()
    topics = set()
    for topic, (all_of, any_of) in RULE_TOPICS.items():

        def has(term: str) -> bool:
            return term in tokens or (("-" in term or " " in term) and term in joined)

        if all(has(t) for t in all_of) and (not any_of or any(has(t) for t in any_of)):
            topics.add(topic)
    return topics


def _conditions(sentence: str) -> list[str]:
    found = [c.strip() for c in _CONDITION_RE.findall(sentence)]
    # "Only X may ..." restricts a permission to X.
    lead = re.match(r"^only\b(.+?)\b(may|can|are permitted|is permitted)\b", sentence, re.I)
    if lead:
        found.insert(0, ("only" + lead.group(1)).strip())
    return found


def extract_rules(record: ChunkRecord) -> list[Rule]:
    if record.injection_flags:
        return []  # untrusted, instruction-like text is never treated as policy
    if (record.section_title or "").strip().lower() in NON_NORMATIVE_SECTIONS:
        return []
    text = re.sub(r"^\d+(?:\.\d+)+\s+", "", record.text)
    rules: list[Rule] = []
    for n, sentence in enumerate(split_sentences(text)):
        modality = detect_modality(sentence)
        if modality is None:
            continue
        conditions = _conditions(sentence)
        main_clause = sentence
        for condition in conditions:
            main_clause = main_clause.replace(condition, " ")
        rules.append(
            Rule(
                rule_id=f"{record.chunk_id}:{n}",
                record=record,
                sentence=sentence,
                modality=modality,
                quantities=extract_quantities(sentence),
                conditions=conditions,
                scope={name for name, rx in _SCOPE_RES.items() if rx.search(sentence)},
                data_classes=extract_data_classes(sentence),
                topics=extract_topics(sentence),
                content_tokens=_content_tokens(sentence),
                subject_tokens=_content_tokens(main_clause),
                main_clause=" ".join(main_clause.split()),
            )
        )
    return rules


def _content_tokens(text: str) -> set[str]:
    return {SYNONYMS.get(t, t) for t in tokenize(text) if not t.isdigit() and t not in _UNIT_TOKENS}


_UNIT_TOKENS = {"minut", "minute", "hour", "day", "week", "month", "year", "character", "eur"}

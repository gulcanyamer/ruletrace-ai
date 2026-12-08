"""Policy compliance scenario simulator (decision support).

1. Extract facets from the scenario (device, location, data class, actions,
   VPN, approval, MDM enrolment, duration) with transparent keyword rules.
2. Extract the same facets from every current rule and decide which rules apply.
3. Evaluate each applicable rule: violated, requirement to verify, satisfied,
   or conditional permission.
4. Combine into one outcome, list missing information, risk indicators and
   next steps.

The output is a structured starting point for a human reviewer. It is not a
legal or official compliance decision, and the UI says so.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import StrEnum

from ruletrace.retrieval.index import ChunkRecord
from ruletrace.rules.conflicts import ConflictFinding
from ruletrace.rules.extraction import Modality, Rule, extract_data_classes, extract_rules
from ruletrace.text import turkish_lower


class Outcome(StrEnum):
    COMPLIANT = "compliant"
    NON_COMPLIANT = "non_compliant"
    CONDITIONALLY_COMPLIANT = "conditionally_compliant"
    INSUFFICIENT_INFORMATION = "insufficient_information"
    CONFLICTING_POLICIES = "conflicting_policies_human_review"


class RuleStatus(StrEnum):
    VIOLATED = "violated"
    TO_VERIFY = "requirement_to_verify"
    SATISFIED = "satisfied"
    CONDITIONAL_PERMISSION = "conditional_permission"
    PERMITTED = "permitted"


# ------------------------------------------------------------------- facets

# Naming a foreign country is read as "abroad"; the home country of the
# fictional company is not modelled, which is listed as a limitation.
_COUNTRIES = (
    r"\b(?:from|in|to) (?:spain|germany|france|italy|portugal|greece|netherlands|poland|"
    r"united states|usa|canada|brazil|mexico|japan|china|india|singapore|australia|"
    r"united kingdom|uk|ireland|turkey|türkiye|egypt|south africa|uae|dubai)\b"
)

_PATTERNS: dict[str, dict[str, str]] = {
    "device": {
        "personal": r"personal (laptop|device|computer|phone|tablet)|own (laptop|device|computer|phone)|byod|kişisel (bilgisayar|cihaz|laptop|telefon|dizüstü)|kendi (bilgisayar|cihaz|laptop|telefon)",
        "company": r"company[- ](managed|issued|owned)?\s*(laptop|device|computer)|work laptop|loaner laptop|şirket (bilgisayar|cihaz|laptop)",
    },
    "location": {
        "high_risk": r"high-risk|yüksek riskli",
        "abroad": r"abroad|overseas|another country|foreign country|while travel(l)?ing|international travel|yurt ?dışı|seyahat|"
        + _COUNTRIES,
        "domestic": r"from home|home office|in the office|evden|ofisten",
    },
}
_ACTIONS = {
    "access": r"\baccess|open|view|read|work on|eriş|aç|çalış",
    "store": r"\bstor(e|ing)|download|save|kaydet|indir|sakla",
    "share_external": r"\bshare|send|e-?mail (it|them|files)? to|forward|paylaş|gönder",
    "ai_tool": r"chatgpt|generative ai|\bai tool|\bllm\b|yapay zek",
    "transfer_abroad": r"transfer\w* (it |them |data )?(outside|abroad)|move data (outside|abroad)",
    "removable_media": r"usb|removable|flash drive|harici disk",
}
_YES_NO = {
    "vpn": (
        r"\bvpn\b|\bvdi\b",
        r"without (a |the |using )?(the )?(corporate )?vpn|no vpn|vpn(siz| kullanmadan)",
    ),
    "approval": (
        r"(has|have|got|with|obtained) (written |prior )?approval|approved by|onay(ı|lı| aldı)",
        r"without (any )?approval|not approved|onaysız|onay almadan",
    ),
    "mdm": (
        r"enrolled in (the )?(company )?mdm|mdm[- ]enrolled|mdm'?ye kayıtlı",
        r"not enrolled|without mdm|unmanaged|mdm'?ye kayıtlı değil",
    ),
    "public_wifi": (r"public wi-?fi|café|cafe|airport|hotel wi-?fi|halka açık", r"$^"),
    "external_ai": (
        r"chatgpt|public (ai|chatbot)|external (ai|generative)|gemini|copilot",
        r"company-hosted|internal ai tool|şirket içi",
    ),
}
_DURATION = re.compile(r"(\d+)\s*(days?|gün|weeks?|hafta|months?|ay)\b", re.I)


@dataclass(slots=True)
class Facets:
    device: str | None = None
    location: str | None = None
    data_classes: set[str] = field(default_factory=set)
    actions: set[str] = field(default_factory=set)
    vpn: bool | None = None
    approval: bool | None = None
    mdm: bool | None = None
    public_wifi: bool | None = None
    external_ai: bool | None = None
    duration_days: float | None = None


def extract_facets(text: str) -> Facets:
    low = turkish_lower(text)
    f = Facets()
    for dim, options in _PATTERNS.items():
        for value, pattern in options.items():
            if re.search(pattern, low):
                setattr(f, dim, value)
                break
    f.data_classes = extract_data_classes(text)
    for word, cls in (("gizli", "confidential"), ("kısıtlı", "restricted"), ("dahili", "internal")):
        if word in low:
            f.data_classes.add(cls)
    if re.search(r"customer personal data|müşteri kişisel veri", low):
        f.data_classes.add("restricted")
    if re.search(r"source code|kaynak kod|customer contract|financial forecast", low):
        f.data_classes.add("confidential")
    if not f.data_classes:
        m = re.search(r"\b(confidential|restricted|internal)\b", low)
        if m:
            f.data_classes.add(m.group(1))
    f.actions = {a for a, p in _ACTIONS.items() if re.search(p, low)}
    for name, (yes, no) in _YES_NO.items():
        if re.search(no, low):
            setattr(f, name, False)
        elif re.search(yes, low):
            setattr(f, name, True)
    m = _DURATION.search(low)
    if m:
        n = float(m.group(1))
        unit = m.group(2)
        f.duration_days = n * (
            7
            if unit.startswith(("week", "hafta"))
            else 30
            if unit.startswith(("month", "ay"))
            else 1
        )
    return f


def _rule_facets(rule: Rule) -> tuple[Facets, Modality]:
    """Facets of a rule, with 'must use company-managed devices' read as 'personal devices must not'."""
    facets = extract_facets(rule.sentence)
    facets.data_classes = set(rule.data_classes)
    modality = rule.modality
    low = rule.sentence.lower()
    if modality == Modality.OBLIGATION and "company-managed" in low:
        facets.device, modality = "personal", Modality.PROHIBITION
    if "abroad" in rule.scope or "abroad" in low:
        facets.location = facets.location or "abroad"
    # Rule wording about access is generic; only distinctive actions restrict applicability.
    facets.actions &= {"share_external", "ai_tool", "transfer_abroad", "removable_media"}
    return facets, modality


# ------------------------------------------------------------------- evaluation


@dataclass(slots=True)
class RuleAssessment:
    rule: Rule
    status: RuleStatus
    explanation: str
    unknowns: list[str] = field(default_factory=list)


@dataclass(slots=True)
class ScenarioResult:
    scenario: str
    facets: Facets
    outcome: Outcome
    summary: str
    assessments: list[RuleAssessment]
    conflicts: list[ConflictFinding]
    missing_information: list[str]
    risk_indicators: list[str]
    next_steps: list[str]
    disclaimer: str = (
        "Decision support only. This is an automated reading of the policy documents, "
        "not a legal or official compliance decision. A responsible person must review it."
    )


def _location_relation(rule_loc: str | None, scen_loc: str | None) -> str:
    if rule_loc is None:
        return "n/a"
    if scen_loc is None:
        return "unknown"
    if rule_loc == scen_loc or (rule_loc == "abroad" and scen_loc == "high_risk"):
        return "match"
    if rule_loc == "high_risk" and scen_loc == "abroad":
        return "unknown"
    return "mismatch"


_MISSING_QUESTIONS = {
    "device": "Is the device company-managed or personal?",
    "location": "Where will the work take place (country, and is it on the high-risk travel list)?",
    "high_risk": "Is the destination country on the high-risk travel list?",
    "data_class": "What is the classification of the data involved (Public, Internal, Confidential, Restricted)?",
    "vpn": "Will the corporate VPN or VDI be used?",
    "approval": "Has the required approval been obtained (who approved it)?",
    "mdm": "Is the personal device enrolled in the company MDM system?",
    "duration": "How many days will the person work from abroad this calendar year?",
}


def assess_rule(rule: Rule, s: Facets) -> RuleAssessment | None:
    rf, modality = _rule_facets(rule)
    unknowns: list[str] = []
    positive = 0
    # Device
    if rf.device:
        if s.device is None:
            unknowns.append("device")
        elif rf.device != s.device:
            return None
        else:
            positive += 1
    # Location
    rel = _location_relation(rf.location, s.location)
    if rel == "mismatch":
        return None
    if rel == "match":
        positive += 1
    elif rel == "unknown":
        unknowns.append("high_risk" if rf.location == "high_risk" else "location")
    # Distinctive actions
    if rf.actions:
        if not (rf.actions & s.actions):
            return None
        positive += 1
    # Data classes: only narrows, never makes a rule applicable on its own.
    if rf.data_classes:
        if s.data_classes and not (rf.data_classes & s.data_classes):
            return None
        if not s.data_classes:
            unknowns.append("data_class")
    if positive == 0:
        return None

    low = rule.sentence.lower()
    label = rule.record.citation_label
    if modality == Modality.PROHIBITION:
        only_action_match = bool(rf.actions) and not rf.device and rf.location is None
        if only_action_match and not (rf.data_classes & s.data_classes):
            return RuleAssessment(
                rule,
                RuleStatus.TO_VERIFY,
                f"{label} restricts this kind of activity; check whether it applies.",
                unknowns,
            )
        if unknowns:
            return RuleAssessment(
                rule,
                RuleStatus.TO_VERIFY,
                f"{label} prohibits this if {', '.join(unknowns)} match the rule.",
                unknowns,
            )
        return RuleAssessment(
            rule, RuleStatus.VIOLATED, f"{label} prohibits what the scenario describes.", unknowns
        )
    if modality in (Modality.OBLIGATION, Modality.EXEMPTION):
        needs = [n for n in ("vpn", "approval", "mdm") if n in low or (n == "vpn" and "vdi" in low)]
        for n in needs:
            value = getattr(s, n)
            if value is False:
                return RuleAssessment(
                    rule,
                    RuleStatus.VIOLATED,
                    f"{label} requires {n.upper() if n != 'approval' else 'approval'}, which the scenario says is missing.",
                    unknowns,
                )
            if value is None:
                unknowns.append(n)
        if needs and not unknowns:
            return RuleAssessment(
                rule,
                RuleStatus.SATISFIED,
                f"The scenario states that the requirement in {label} is met.",
                unknowns,
            )
        return RuleAssessment(
            rule,
            RuleStatus.TO_VERIFY,
            f"{label} sets a requirement that must be confirmed.",
            unknowns,
        )
    # Permission
    for q in rule.quantities:
        if (
            q.unit == "days"
            and q.bound == "max"
            and s.duration_days is not None
            and "abroad" in low
            and s.duration_days > q.value
        ):
            return RuleAssessment(
                rule,
                RuleStatus.VIOLATED,
                f"{label} permits at most {q.text}; the scenario describes {s.duration_days:g} days.",
                unknowns,
            )
    if rule.is_conditional:
        cond = rule.conditions[0].lower()
        # Known conditions that the scenario can settle.
        if "mdm" in cond and s.mdm is False:
            return None  # the permission does not apply to unenrolled devices
        if "hosted by the company" in cond and s.external_ai:
            return None  # the permission covers company-hosted AI tools only
        if "mdm" in cond and s.mdm is None:
            unknowns.append("mdm")
        return RuleAssessment(
            rule,
            RuleStatus.CONDITIONAL_PERMISSION,
            f"{label} permits this only under a condition: '{rule.conditions[0]}'.",
            unknowns,
        )
    if (
        any(q.unit == "days" and q.bound == "max" for q in rule.quantities)
        and s.duration_days is None
    ):
        unknowns.append("duration")
    return RuleAssessment(rule, RuleStatus.PERMITTED, f"{label} permits this.", unknowns)


def _risk_indicators(s: Facets) -> list[str]:
    risks = []
    sensitive = s.data_classes & {"confidential", "restricted"}
    if s.device == "personal" and sensitive:
        risks.append(f"High: {'/'.join(sorted(sensitive)).title()} data on a personal device.")
    elif s.device == "personal":
        risks.append("Medium: personal device used for work.")
    if s.location == "high_risk":
        risks.append("High: destination on the high-risk travel list.")
    elif s.location == "abroad":
        risks.append("Medium: work from abroad (data transfer and device theft risk).")
    if s.public_wifi:
        risks.append("Medium: public Wi-Fi network.")
    if s.vpn is False:
        risks.append("High: no VPN for remote access.")
    if "ai_tool" in s.actions and sensitive:
        risks.append("High: sensitive data entered into an AI tool.")
    if "share_external" in s.actions and sensitive:
        risks.append("High: sensitive data shared externally.")
    return risks


def simulate(
    scenario: str, records: list[ChunkRecord], conflicts: list[ConflictFinding]
) -> ScenarioResult:
    facets = extract_facets(scenario)
    rules = [r for rec in records if rec.is_latest for r in extract_rules(rec)]
    assessments = [a for a in (assess_rule(r, facets) for r in rules) if a is not None]

    applicable_chunks = {a.rule.record.chunk_id for a in assessments}
    related_conflicts = [
        c
        for c in conflicts
        if c.rule_a.record.chunk_id in applicable_chunks
        and c.rule_b.record.chunk_id in applicable_chunks
    ]
    violated = [a for a in assessments if a.status == RuleStatus.VIOLATED]
    permissive_ids = {
        a.rule.record.chunk_id
        for a in assessments
        if a.status in (RuleStatus.CONDITIONAL_PERMISSION, RuleStatus.PERMITTED)
    }
    contested = set()
    for c in related_conflicts:
        ids = {c.rule_a.record.chunk_id, c.rule_b.record.chunk_id}
        if ids & permissive_ids:
            contested |= ids
    uncontested_violations = [a for a in violated if a.rule.record.chunk_id not in contested]

    unknowns = sorted({u for a in assessments for u in a.unknowns})
    missing = [_MISSING_QUESTIONS[u] for u in unknowns if u in _MISSING_QUESTIONS]

    if not assessments:
        outcome = Outcome.INSUFFICIENT_INFORMATION
        summary = "No policy rule could be matched to this scenario. Add details such as the device, location and type of data."
        missing = missing or [_MISSING_QUESTIONS[k] for k in ("device", "location", "data_class")]
    elif uncontested_violations:
        outcome = Outcome.NON_COMPLIANT
        summary = f"The scenario appears to violate {len(uncontested_violations)} rule(s) that no other policy contradicts."
    elif violated and related_conflicts:
        outcome = Outcome.CONFLICTING_POLICIES
        summary = "Applicable policies disagree about this scenario. A policy owner must decide."
    elif any(
        a.status in (RuleStatus.TO_VERIFY, RuleStatus.CONDITIONAL_PERMISSION) for a in assessments
    ):
        if (
            unknowns
            and not any(a.status == RuleStatus.CONDITIONAL_PERMISSION for a in assessments)
            and len(unknowns) >= 2
        ):
            outcome = Outcome.INSUFFICIENT_INFORMATION
            summary = "Key facts are missing to decide which rules apply."
        else:
            outcome = Outcome.CONDITIONALLY_COMPLIANT
            summary = "The scenario can be acceptable if the listed conditions are met."
    else:
        outcome = Outcome.COMPLIANT
        summary = "No applicable rule is violated based on the facts given."

    steps: list[str] = []
    for a in uncontested_violations:
        steps.append(
            f'Do not proceed as described: {a.rule.record.citation_label} says "{a.rule.sentence}"'
        )
    for a in assessments:
        if a.status in (RuleStatus.TO_VERIFY, RuleStatus.CONDITIONAL_PERMISSION):
            steps.append(f"Confirm: {a.rule.sentence} ({a.rule.record.citation_label})")
    for c in related_conflicts:
        steps.append(
            f"Escalate the conflict between {c.rule_a.record.citation_label} and "
            f"{c.rule_b.record.citation_label} to the policy owners."
        )
    if missing:
        steps.append("Collect the missing information listed above and run the analysis again.")
    order = {
        RuleStatus.VIOLATED: 0,
        RuleStatus.TO_VERIFY: 1,
        RuleStatus.CONDITIONAL_PERMISSION: 2,
        RuleStatus.PERMITTED: 3,
        RuleStatus.SATISFIED: 4,
    }
    assessments.sort(key=lambda a: order[a.status])
    return ScenarioResult(
        scenario=scenario,
        facets=facets,
        outcome=outcome,
        summary=summary,
        assessments=assessments,
        conflicts=related_conflicts,
        missing_information=missing,
        risk_indicators=_risk_indicators(facets),
        next_steps=list(dict.fromkeys(steps))[:10],
    )

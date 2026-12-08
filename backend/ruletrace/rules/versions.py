"""Clause-level comparison of two versions of the same document.

Clauses are aligned by content similarity rather than by number, because
sections get renumbered between versions (e.g. 'Exceptions' moves from section
8 to 9 when a new section is inserted). Each aligned pair is labelled
unchanged, renumbered or modified; leftovers are added or removed. For modified
clauses, a word-level diff and rule-level changes (modality, numbers) are
reported.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from enum import StrEnum

from ruletrace.retrieval.index import ChunkRecord
from ruletrace.rules.extraction import detect_modality, extract_quantities, extract_topics

MATCH_THRESHOLD = 0.5
_NUMBER_PREFIX = re.compile(r"^\d+(?:\.\d+)+\s+")


class ChangeKind(StrEnum):
    UNCHANGED = "unchanged"
    RENUMBERED = "renumbered"
    MODIFIED = "modified"
    ADDED = "added"
    REMOVED = "removed"


@dataclass(slots=True)
class DiffSegment:
    op: str  # 'equal' | 'insert' | 'delete'
    text: str


@dataclass(slots=True)
class ClauseChange:
    kind: ChangeKind
    old: ChunkRecord | None
    new: ChunkRecord | None
    similarity: float
    diff: list[DiffSegment] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def body(record: ChunkRecord) -> str:
    return _NUMBER_PREFIX.sub("", record.text).strip()


def _similarity(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a.lower().split(), b.lower().split()).ratio()


def word_diff(old: str, new: str) -> list[DiffSegment]:
    a, b = old.split(), new.split()
    segments: list[DiffSegment] = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b).get_opcodes():
        if op == "equal":
            segments.append(DiffSegment("equal", " ".join(a[i1:i2])))
        else:
            if i2 > i1:
                segments.append(DiffSegment("delete", " ".join(a[i1:i2])))
            if j2 > j1:
                segments.append(DiffSegment("insert", " ".join(b[j1:j2])))
    return segments


def _rule_notes(old: str, new: str) -> list[str]:
    notes = []
    m_old, m_new = detect_modality(old), detect_modality(new)
    if m_old != m_new:
        notes.append(
            f"Requirement type changed: {m_old.value if m_old else 'statement'} -> "
            f"{m_new.value if m_new else 'statement'}."
        )
    q_old = {(q.dimension, q.bound): q for q in extract_quantities(old)}
    q_new = {(q.dimension, q.bound): q for q in extract_quantities(new)}
    for key in q_old.keys() & q_new.keys():
        if q_old[key].normalised != q_new[key].normalised:
            notes.append(f"Value changed: {q_old[key].text} -> {q_new[key].text}.")
    for key in q_old.keys() - q_new.keys():
        notes.append(f"Value removed: {q_old[key].text}.")
    for key in q_new.keys() - q_old.keys():
        notes.append(f"Value added: {q_new[key].text}.")
    return notes


def compare_versions(old: list[ChunkRecord], new: list[ChunkRecord]) -> list[ClauseChange]:
    old_bodies = [body(r) for r in old]
    new_bodies = [body(r) for r in new]
    scored = []
    for i, ob in enumerate(old_bodies):
        for j, nb in enumerate(new_bodies):
            sim = _similarity(ob, nb)
            if sim >= MATCH_THRESHOLD:
                same_id = old[i].clause_id == new[j].clause_id
                scored.append((sim, same_id, i, j))
    scored.sort(reverse=True)
    matched_old: dict[int, tuple[int, float]] = {}
    used_new: set[int] = set()
    for sim, _, i, j in scored:
        if i in matched_old or j in used_new:
            continue
        matched_old[i] = (j, sim)
        used_new.add(j)

    # Second pass: a rule that was rewritten (low wording overlap) but covers the same
    # topic in the same section is a modification, not a removal plus an addition.
    for i, o in enumerate(old):
        if i in matched_old:
            continue
        o_topics = extract_topics(old_bodies[i])
        for j, n in enumerate(new):
            if j in used_new or not o_topics or o.section_title != n.section_title:
                continue
            if o_topics & extract_topics(new_bodies[j]):
                matched_old[i] = (j, _similarity(old_bodies[i], new_bodies[j]))
                used_new.add(j)
                break

    changes: list[ClauseChange] = []
    new_to_old = {j: (i, sim) for i, (j, sim) in matched_old.items()}
    for j, rec in enumerate(new):
        if j in new_to_old:
            i, sim = new_to_old[j]
            if old_bodies[i] == new_bodies[j]:
                kind = (
                    ChangeKind.UNCHANGED
                    if old[i].clause_id == rec.clause_id
                    else ChangeKind.RENUMBERED
                )
                changes.append(ClauseChange(kind, old[i], rec, 1.0))
            else:
                changes.append(
                    ClauseChange(
                        ChangeKind.MODIFIED,
                        old[i],
                        rec,
                        round(sim, 3),
                        word_diff(old_bodies[i], new_bodies[j]),
                        _rule_notes(old_bodies[i], new_bodies[j])
                        + (["Rule rewritten on the same topic."] if sim < MATCH_THRESHOLD else []),
                    )
                )
        else:
            changes.append(ClauseChange(ChangeKind.ADDED, None, rec, 0.0))
    # Insert removed clauses next to their old neighbours for readable output.
    for i, rec in enumerate(old):
        if i not in matched_old:
            pos = _insert_position(changes, old, i)
            changes.insert(pos, ClauseChange(ChangeKind.REMOVED, rec, None, 0.0))
    return changes


def _insert_position(changes: list[ClauseChange], old: list[ChunkRecord], i: int) -> int:
    for k in range(i - 1, -1, -1):
        for pos, ch in enumerate(changes):
            if ch.old is old[k]:
                return pos + 1
    return 0

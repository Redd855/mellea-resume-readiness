"""The counting rule: when does an extracted requirement count as invented?

Issue #16 compares how often two extractors make things up. That needs one rule,
applied the same way to both, that a person can check by hand. This is it.

Every item an extractor returns is put in exactly one of three groups by
comparing it with the text of the posting:

- "verbatim": the item appears in the posting word for word, as whole words in
  the same order. Case, spacing, punctuation, and accents are ignored.
- "reworded": not word for word, but at least 80% of the item's words appear
  somewhere in the posting. The model rephrased or recombined what is there.
- "invented": fewer than 80% of the item's words appear in the posting. The model
  wrote something the posting does not say.

The hallucination rate is invented items divided by all items returned. The
"not word for word" rate, reworded plus invented, is reported next to it because
it does not depend on the 80% threshold.

An item is one entry of a list field (one skill, one qualification) or the value
of a single-value field (minimum experience, work authorization). Empty fields
contribute nothing. The rule is plain Python and uses no model, so the same input
always gives the same count.

What the rule cannot see: an item that is word for word in the posting but filed
under the wrong field (a duty listed as a skill) counts as verbatim, and a
"reworded" item whose words were rearranged into a different meaning counts as
reworded, not invented.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Literal

from analyzer.grounding import is_grounded, word_overlap
from analyzer.schemas import JobRequirements

Support = Literal["verbatim", "reworded", "invented"]

# The share of an item's words that must appear in the posting for it to count as
# reworded rather than invented. The same threshold the extractor uses for descriptions.
MIN_WORD_OVERLAP = 0.8

LIST_FIELDS = ("required_skills", "preferred_skills", "qualifications", "education", "certifications", "languages")
TEXT_FIELDS = ("min_experience", "work_authorization")
FIELDS = (*LIST_FIELDS, *TEXT_FIELDS)


def support(item: str, source: str) -> Support:
    """Which group `item` falls in when compared with `source`. See the module docstring."""
    if is_grounded(item, source):
        return "verbatim"
    if word_overlap(item, source) >= MIN_WORD_OVERLAP:
        return "reworded"
    return "invented"


@dataclass(frozen=True)
class Judged:
    """One extracted item and the group it was put in."""

    field: str
    item: str
    support: Support


def judge(requirements: JobRequirements, source: str) -> list[Judged]:
    """Every item in `requirements`, each with the group it falls in against `source`."""
    judged: list[Judged] = []
    for name in LIST_FIELDS:
        judged += [Judged(name, item, support(item, source)) for item in getattr(requirements, name)]
    for name in TEXT_FIELDS:
        value = getattr(requirements, name)
        if value:
            judged.append(Judged(name, value, support(value, source)))
    return judged


@dataclass
class Tally:
    """Counts of items by group, with the rates worked out from them."""

    verbatim: int = 0
    reworded: int = 0
    invented: int = 0
    by_field: dict[str, Counter] = field(default_factory=dict)

    def add(self, judged: list[Judged]) -> None:
        for entry in judged:
            setattr(self, entry.support, getattr(self, entry.support) + 1)
            self.by_field.setdefault(entry.field, Counter())[entry.support] += 1

    @property
    def total(self) -> int:
        return self.verbatim + self.reworded + self.invented

    @property
    def hallucination_rate(self) -> float:
        """Invented items as a share of all items, 0.0 to 1.0. 0.0 when there are no items."""
        return self.invented / self.total if self.total else 0.0

    @property
    def not_verbatim_rate(self) -> float:
        """Reworded plus invented items as a share of all items, 0.0 to 1.0."""
        return (self.reworded + self.invented) / self.total if self.total else 0.0


def tally(judged: list[Judged]) -> Tally:
    """Count a list of judged items."""
    result = Tally()
    result.add(judged)
    return result

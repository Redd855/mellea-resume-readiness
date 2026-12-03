"""Measure how often the posting extractor invents requirements, before and after repair."""

from __future__ import annotations

import argparse
import inspect
import json
from pathlib import Path

from mellea import MelleaSession, start_session
from mellea.stdlib.sampling import RepairTemplateStrategy
from pydantic import ValidationError

from analyzer.extract_posting import (
    DEFAULT_POSTINGS,
    _education_text,
    _EducationSection,
    _QualificationsSection,
    _SkillsSection,
    extract_posting_education,
    extract_posting_qualifications,
    extract_posting_skills,
)
from analyzer.extract_resume import MODEL_OPTIONS
from analyzer.hallucination import judge, tally
from analyzer.posting_layout import posting_text
from analyzer.posting_grounding import posting_grounding_requirement
from analyzer.schemas import JobRequirements, Schema

RESULTS = Path(__file__).resolve().parent.parent / "results" / "grounding_rate.json"


def ask(m: MelleaSession, extractor, section: type[Schema], posting: dict, text: str, repair: bool, budget: int = 3) -> Schema:
    """Ask the model for one section of the requirements, with or without repair"""

    instruction = inspect.getdoc(extractor._function._func) + "\n\nJob posting:\n" + text # Group 10's instructions plus the posting text
    if repair:
        # check with the grounding requirement and retry with feedback if it fails
        checks = [posting_grounding_requirement(posting)]
        answer = m.instruct(instruction, format=section, model_options=MODEL_OPTIONS, requirements=checks, strategy=RepairTemplateStrategy(loop_budget=budget))
    else:
        # no checks, no retries
        answer = m.instruct(instruction, format=section, model_options=MODEL_OPTIONS, strategy=None)

    return section.model_validate_json(answer.value)


def extract(m: MelleaSession, posting: dict, repair: bool, budget: int = 3) -> JobRequirements:
    """
    Extract one posting's requirements three passes (skills, then qualifications, then education).
    This skips Group 10's ground_requirements clean-up since that step deletes invented items, which would hide what we are measuring.
    """
    text = posting_text(posting)
    skills = ask(m, extract_posting_skills, _SkillsSection, posting, text, repair, budget)
    quals = ask(m, extract_posting_qualifications, _QualificationsSection, posting,text, repair, budget)
    schooling = ask(m, extract_posting_education, _EducationSection, posting, _education_text(text), repair, budget)
    return JobRequirements(
        required_skills=skills.required_skills,
        preferred_skills=skills.preferred_skills,
        qualifications=quals.qualifications,
        education=[*schooling.education, *quals.education],
        certifications=quals.certifications,
        languages=quals.languages,
    )


def measure(postings: list[dict], m: MelleaSession, budget: int = 3) -> list[dict]:
    """Score every posting before and after repair. One result row per posting."""
    rows = []

    for number, posting in enumerate(postings, start=1):
        row = {"id": posting.get("id"), "title": posting.get("title")}
        print(f"[{number}/{len(postings)}] {row['title']}")

        try:
            # Run each posting twice, once without repair, once with it
            for label, repair in (("before", False), ("after", True)):
                job = extract(m, posting, repair=repair, budget=budget)
                judged = judge(job, posting_text(posting))
                counts = tally(judged)
                row[f"{label}_total"] = counts.total
                row[f"{label}_verbatim"] = counts.verbatim
                row[f"{label}_reworded"] = counts.reworded
                row[f"{label}_invented"] = counts.invented
                # Collect the items that were not word for word
                not_verbatim = []
                for j in judged:
                    if j.support != "verbatim":
                        not_verbatim.append(f"{j.field}: {j.item} ({j.support})")
                row[f"{label}_not_verbatim_items"] = "; ".join(not_verbatim)

        except ValidationError as e:
            row["error"] = f"unreadable answer: {e.errors()[0]['msg']}"
        print(f"    {row}")
        rows.append(row)
    return rows


def summary(rows: list[dict]) -> str:
    """The before/after table for the README."""
    # Keep only the postings that worked
    ok = []
    for r in rows:
        if "error" not in r:
            ok.append(r)

    lines = [
        "| | Items | Word for word | Reworded | Invented | Grounding rate | Hallucination rate |", "|---|---|---|---|---|---|---|",
    ]

    for label in ("before", "after"):
        # Add up the counts across all postings
        total = 0
        verbatim = 0
        reworded = 0
        invented = 0
        for r in ok:
            total += r[f"{label}_total"]
            verbatim += r[f"{label}_verbatim"]
            reworded += r[f"{label}_reworded"]
            invented += r[f"{label}_invented"]

        # Percentages
        if total:
            grounding = f"{100 * verbatim / total:.1f}%"
            hallucination = f"{100 * invented / total:.1f}%"
        else:
            grounding = "n/a"
            hallucination = "n/a"

        if label == "before":
            name = "Before (plain extraction)"
        else:
            name = "After (grounding requirement + repair)"

        lines.append(f"| {name} | {total} | {verbatim} | {reworded} | {invented} | {grounding} | {hallucination} |")

    lines.append(f"\n{len(ok)} postings measured, {len(rows) - len(ok)} skipped for unreadable answers.")

    return "\n".join(lines)


def main() -> None:
    # Command-line options
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--postings", type=Path, default=DEFAULT_POSTINGS, help="postings JSON file from data/")
    parser.add_argument("--limit", type=int, default=15, help="how many postings to measure (default 15)")
    parser.add_argument("--budget", type=int, default=3, help="how many tries repair gets (default 3)")
    args = parser.parse_args()

    # Load the first --limit postings and measure them
    postings = json.loads(args.postings.read_text())["postings"][: args.limit]
    rows = measure(postings, start_session(), budget=args.budget)

    results = {
        "postings_file": args.postings.name,
        "postings": len(rows),
        "repair_tries": args.budget,
        "rule": "analyzer/hallucination.py: verbatim = word for word; reworded = at least 80% of its words are in the posting; invented = fewer",
        "per_posting": rows,
    }
    RESULTS.parent.mkdir(exist_ok=True)
    RESULTS.write_text(json.dumps(results, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    print(f"\nSaved per-posting results to {RESULTS}\n")
    print(summary(rows))


if __name__ == "__main__":
    main()
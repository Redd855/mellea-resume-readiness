from __future__ import annotations

import re

from mellea import MelleaSession, generative, start_session
from analyzer.schemas import ResumeSuggestion
from analyzer.grounding import is_grounded, normalize
from analyzer.extract_resume import MODEL_OPTIONS
from analyzer.posting_layout import posting_text
from analyzer.match import Match


@generative
def _suggest(
    missing_skill: str,
    posting_reference: str,
    posting: str
) -> ResumeSuggestion:
    """Write one professional draft resume bullet.

    Address the provided missing skill using the provided
    posting reference and the duties in the job posting.

    - Begin with a past-tense action verb.
    - Describe a specific, practical accomplishment.
    - Use natural, professional resume language.
    - Do not mention the job posting.
    - Do not invent employers, metrics, or achieved results.
    - Do not change the missing skill or posting reference.

    This is a proposed accomplishment the applicant could
    work toward, not a claim about existing experience.
    """


def find_reference(skill: str, text: str) -> str | None:

    normalized_skill = normalize(skill).strip()

    if not normalized_skill:
        return None

    sections = re.split(r"(?<=[.!?])\s+|\n+", text)

    for section in sections:

        section = section.strip()
        normalized_section = normalize(section).strip()

        if (
            f" {normalized_skill} " in f" {normalized_section} "
            and is_grounded(skill, section)
        ):
            return section

    # Fall back to the skill if it appears in the posting.
    if (
        f" {normalized_skill} " in f" {normalize(text).strip()} "
        and is_grounded(skill, text)
    ):
        return skill

    return None


def ground_suggestions(
    suggestions: list[ResumeSuggestion],
    missing_skills: list[str],
    text: str
) -> list[ResumeSuggestion]:

    valid = []
    seen = set()
    normalized_text = normalize(text).strip()

    for suggestion in suggestions:

        print(f"\nChecking suggestion: {suggestion.bullet}")

        if suggestion.missing_skill not in missing_skills:
            print("Rejected: Missing skill does not match")
            continue

        if not is_grounded(suggestion.posting_reference, text):
            print("Rejected: Reference is not grounded")
            continue

        reference = normalize(suggestion.posting_reference).strip()

        if not reference or (
            f" {reference} " not in f" {normalized_text} "
        ):
            print("Rejected: Reference is not present in posting")
            continue

        if not is_grounded(
            suggestion.missing_skill,
            suggestion.posting_reference
        ):
            print("Rejected: Reference does not mention skill")
            continue

        bullet = normalize(suggestion.bullet).strip()

        if not bullet or bullet in seen:
            print("Rejected: Empty or duplicate bullet")
            continue

        seen.add(bullet)
        valid.append(suggestion)

        print("Accepted: Suggestion passed all checks")

    return valid[:5]


def generate_suggestions(
    posting: dict | str,
    match_result: Match,
    m: MelleaSession | None = None
) -> list[ResumeSuggestion]:

    if not match_result.missing:
        return []

    text = (
        posting_text(posting)
        if isinstance(posting, dict)
        else posting
    )

    if not text.strip():
        raise ValueError("posting text is empty")

    session = m if m is not None else start_session()

    valid = []

    for attempt in range(3):

        print(f"\nGeneration attempt {attempt + 1}/3")

        for skill in match_result.missing:

            reference = find_reference(skill, text)

            if reference is None:
                print(f"No grounded reference found for: {skill}")
                continue

            print(f"\nGenerating suggestion for: {skill}")
            print(f"Reference: {reference}")

            result = _suggest(
                session,
                missing_skill=skill,
                posting_reference=reference,
                posting=text,
                model_options=MODEL_OPTIONS
            )

            suggestion = ResumeSuggestion(
                missing_skill=skill,
                bullet=result.bullet,
                posting_reference=reference
            )

            print("\nGenerated suggestion:")
            print(suggestion.model_dump())

            valid = ground_suggestions(
                valid + [suggestion],
                match_result.missing,
                text
            )

            print(f"\nValid suggestions: {len(valid)}")

            if len(valid) >= 5:
                return valid

        if len(valid) >= 3:
            return valid

    raise ValueError(
        "Unable to generate at least 3 grounded suggestions"
    )
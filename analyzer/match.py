"""Compare a ResumeProfile with JobRequirements: a score and the list of what is missing.

Use it from code:

    from analyzer.match import match
    result = match(resume, job)
    result.score      # share of the checked requirements the resume meets, 0-100, or None
    result.missing    # requirements the resume does not meet, in the posting's wording

Or from the command line, run from the project root:

    uv run python -m analyzer.match                                    # a hand-made resume and posting, no model
    uv run python -m analyzer.match --llm                              # the same, plus the model's suggestions
    uv run python -m analyzer.match --resume-index 656 --posting-index 0   # real data (calls the model to extract)

Every requirement gets one of four results:

- "met": the resume has it. Decided in plain Python, so it can be checked by hand.
- "missing": the resume says something that does not meet it, or says nothing where it would.
- "possible": only with `use_llm=True`. The model thinks a resume skill covers it under
  another name, and nothing in code can confirm that. It is reported, never counted.
- "unverified": the resume does not say (citizenship or total experience, usually).

The score counts met against met + missing + possible. Unverified requirements are
left out of it and listed separately.
"""

from __future__ import annotations

import argparse
import re
import sys
from typing import Literal

from mellea import MelleaSession, generative, start_session
from pydantic import BaseModel, Field

from analyzer.extract_resume import MODEL_OPTIONS
from analyzer.grounding import normalize
from analyzer.schemas import JobRequirements, ResumeProfile

Kind = Literal["skill", "certification", "language", "education", "experience", "work_authorization"]
Status = Literal["met", "missing", "possible", "unverified"]


class Check(BaseModel):
    """One requirement from the posting and whether the resume meets it."""

    kind: Kind
    requirement: str = Field(description="The requirement in the posting's wording")
    status: Status
    evidence: str | None = Field(default=None, description="What on the resume decided it, in the resume's wording")
    how: str | None = Field(default=None, description="Why it counted: 'same name', 'abbreviation', 'suggested by the model', ...")


class Match(BaseModel):
    """The result of comparing one resume with one posting."""

    score: float | None = Field(
        description="Share of the checked requirements the resume meets, 0-100. None when there was nothing to check."
    )
    missing: list[str] = Field(default_factory=list, description="Requirements the resume does not meet")
    possible: list[str] = Field(default_factory=list, description="Requirements only the model thinks are covered; not counted")
    unverified: list[str] = Field(default_factory=list, description="Requirements the resume says nothing about")
    missing_preferred: list[str] = Field(default_factory=list, description="Preferred skills not on the resume; not scored")
    checks: list[Check] = Field(default_factory=list, description="Every requirement with its result and the evidence")


# --------------------------------------------------------------------------- comparing names

# Words that add nothing to a skill's name: "Python skills" is "Python".
_FILLER = {
    "a", "an", "and", "the", "of", "in", "with", "to", "for", "or", "on",
    "skill", "skills", "experience", "knowledge", "ability", "abilities", "proficiency", "proficient",
    "strong", "good", "excellent", "basic", "advanced", "working", "understanding", "familiarity",
}

# Words too general to stand for a longer requirement on their own. A resume that
# lists "Management" has not shown "Project management".
_GENERIC = {
    "management", "development", "support", "analysis", "design", "system", "systems", "service", "services",
    "operations", "planning", "training", "administration", "engineering", "technology", "software",
    "applications", "application", "tools", "programming", "testing", "security", "data", "it", "computer",
}

# Other names for the same thing. Each maps to the form compared on.
# These stand in for a word wherever it appears: "MS Excel" is "Microsoft Excel".
_WORD_ALIASES = {
    "k8s": "kubernetes",
    "postgres": "postgresql",
    "ms": "microsoft",
    "golang": "go",
    "nodejs": "node js",
    "dotnet": "net",
    "csharp": "c#",
    "cpp": "c++",
    "ux": "user experience",
    "ui": "user interface",
}
# These only count when they are the whole name: "JS" is JavaScript, but the "js" in "Node.js" is not.
_NAME_ALIASES = {
    "js": "javascript",
    "ts": "typescript",
    "py": "python",
    "db": "database",
}


def _fold(word: str) -> str:
    """A word without its plural "s": "databases" and "database" compare equal. Short words are left alone ("aws")."""
    return word[:-1] if len(word) > 4 and word.endswith("s") and not word.endswith("ss") else word


_FILLER = {_fold(word) for word in _FILLER}
_GENERIC = {_fold(word) for word in _GENERIC}


def _words(text: str) -> list[str]:
    """The words a name is compared on: lowercase, other names replaced, plurals folded."""
    words = normalize(text).split()
    if len(words) == 1:
        words = _NAME_ALIASES.get(words[0], words[0]).split()
    return [_fold(part) for word in words for part in _WORD_ALIASES.get(word, word).split()]


def _content(words: list[str]) -> list[str]:
    return [word for word in words if word not in _FILLER]


def _is_acronym(short: list[str], long: list[str]) -> bool:
    """True if `short` is one word made of the first letters of `long` ("ml" and "machine learning")."""
    return len(short) == 1 and len(long) >= 2 and short[0] == "".join(word[0] for word in long)


def same_skill(required: str, has: str) -> str | None:
    """How a resume entry `has` meets the requirement `required`, or None if it does not.

    Decided in plain Python, in this order:

    1. "same name": equal once case, punctuation, plurals, and filler words are ignored
       ("Problem Solving" and "Problem solving skills"), including a known other name
       ("JS" and "JavaScript").
    2. "more specific": the resume entry contains the requirement as whole words
       ("Python" is met by "Python programming").
    3. "part of the requirement": the requirement contains the resume entry as whole
       words ("SQL databases" is met by "SQL"), unless the resume entry is only a
       general word ("Management" does not meet "Project management").
    4. "abbreviation": one is the initials of the other ("ML" and "Machine Learning").

    Whole words only: "Java" never meets "JavaScript", and "C" never meets "C++".
    """
    need, have = _content(_words(required)), _content(_words(has))
    if not need or not have:
        return None
    if need == have:
        return "same name"
    need_text, have_text = f" {' '.join(need)} ", f" {' '.join(have)} "
    if need_text in have_text:
        return "more specific"
    if have_text in need_text and not all(word in _GENERIC for word in have):
        return "part of the requirement"
    if _is_acronym(need, have) or _is_acronym(have, need):
        return "abbreviation"
    return None


# The ways a resume entry can meet a requirement, strongest first.
_STRENGTH = ("same name", "more specific", "abbreviation", "part of the requirement")


def _find(required: str, entries: list[str]) -> tuple[str, str] | None:
    """The resume entry that best meets `required`, with how it does, or None if none does."""
    best: tuple[str, str] | None = None
    for entry in entries:
        how = same_skill(required, entry)
        if how and (best is None or _STRENGTH.index(how) < _STRENGTH.index(best[1])):
            best = (entry, how)
    return best


# --------------------------------------------------------------------------- education

# Levels of schooling, lowest to highest. Each has the words that name it and, separately,
# the abbreviations. Abbreviations are only trusted in a short degree name from a resume:
# in a sentence, "BE" and "MA" are ordinary words ("must BE from an accredited school").
_LEVEL_NAMES = ("high school", "associate degree or diploma", "bachelor's degree", "master's degree", "doctorate")
_LEVEL_WORDS = (
    re.compile(r"\bhigh school\b|\bged\b|\bsecondary school\b", re.IGNORECASE),
    re.compile(r"\bassociate'?s?\b|\bdiploma\b", re.IGNORECASE),
    re.compile(r"\bbachelor'?s?\b|\bbaccalaureate\b|\bundergraduate degree\b|\b4-year course of study\b", re.IGNORECASE),
    re.compile(r"\bmaster'?s?\b|\bgraduate degree\b", re.IGNORECASE),
    re.compile(r"\bdoctora(?:te|l)\b|\bdoctor of\b", re.IGNORECASE),
)
_LEVEL_ABBREVIATIONS = (
    re.compile(r"\b(?:HSC|SSC)\b|\b1[02]th\b"),
    None,
    re.compile(r"\bB(?:A|S|Sc|E|Tech|Com|CA|BA|Eng|Arch|Pharm|Ed|CS)\b"),
    re.compile(r"\bM(?:A|S|Sc|E|Tech|Com|CA|BA|Eng|CS|Phil|Ed)\b"),
    re.compile(r"\bPh ?D\b|\bJD\b"),
)


def education_level(text: str, abbreviations: bool = False) -> int | None:
    """The highest level of schooling `text` names: 0 high school ... 4 doctorate. None if it names none.

    With `abbreviations=True`, degree abbreviations count too, with or without full
    stops: "B.E", "BE", "M.Tech", "MCA", "Ph.D". Use that only for a short degree
    name, never for a sentence.
    """
    found = [level for level, pattern in enumerate(_LEVEL_WORDS) if pattern.search(text)]
    if abbreviations:
        plain = text.replace(".", "")
        found += [level for level, pattern in enumerate(_LEVEL_ABBREVIATIONS) if pattern and pattern.search(plain)]
    return max(found) if found else None


def _check_education(resume: ResumeProfile, job: JobRequirements) -> Check | None:
    """One check for all of the posting's education entries, which are treated as alternatives.

    Federal postings list ways to qualify ("a bachelor's degree, OR 24 semester hours,
    OR a master's degree"), so the bar is the lowest level any entry names.
    """
    if not job.education:
        return None
    requirement = "; ".join(job.education)
    levels = [level for level in (education_level(entry) for entry in job.education) if level is not None]
    if not levels:
        return Check(kind="education", requirement=requirement, status="unverified", how="the posting names no degree level")
    bar = min(levels)
    held = [
        (education_level(entry.degree or "", abbreviations=True), entry.degree)
        for entry in resume.education
    ]
    held = [(level, name) for level, name in held if level is not None]
    if not held:
        status: Status = "unverified" if resume.education else "missing"
        how = "the resume's education names no degree level" if resume.education else "the resume lists no education"
        return Check(kind="education", requirement=requirement, status=status, how=how)
    level, name = max(held, key=lambda pair: pair[0])
    return Check(
        kind="education",
        requirement=requirement,
        status="met" if level >= bar else "missing",
        evidence=name,
        how=f"the resume shows: {_LEVEL_NAMES[level]}; the posting asks for at least: {_LEVEL_NAMES[bar]}",
    )


# --------------------------------------------------------------------------- experience

_NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}
_AMOUNT = re.compile(
    r"(?P<number>\d+(?:\.\d+)?|one|two|three|four|five|six|seven|eight|nine|ten)\+?\s*(?:\(\d+\)\s*)?(?:full\s+)?"
    r"(?P<unit>years?|yrs?|months?|weeks?)",
    re.IGNORECASE,
)


def months(text: str | None) -> float | None:
    """A length of time as months: "one year" is 12, "2 years 7 months" is 31, "52 weeks" is 12. None if unreadable.

    "Less than 1 year" has no usable amount and gives None.
    """
    if not text or re.search(r"\bless than\b", text, re.IGNORECASE):
        return None
    total, found = 0.0, False
    for match in _AMOUNT.finditer(text):
        number = match["number"].lower()
        value = float(_NUMBER_WORDS.get(number, number))
        unit = match["unit"].lower()
        total += value * 12 if unit.startswith(("year", "yr")) else value if unit.startswith("month") else value * 12 / 52
        found = True
    return round(total, 1) if found else None


def _check_experience(resume: ResumeProfile, job: JobRequirements) -> Check | None:
    """Minimum experience against what the resume states.

    A stated total decides it either way. Without one, the longest time the resume
    gives for a single skill is a floor: it can show the bar is met, never that it is not.
    """
    if not job.min_experience:
        return None
    needed = months(job.min_experience)
    if needed is None:
        return Check(kind="experience", requirement=job.min_experience, status="unverified", how="the posting's amount could not be read")
    stated = months(resume.total_experience)
    if stated is not None:
        return Check(
            kind="experience",
            requirement=job.min_experience,
            status="met" if stated >= needed else "missing",
            evidence=resume.total_experience,
            how="total experience stated on the resume",
        )
    longest = max(
        ((months(item.duration), item) for item in resume.skill_experience if months(item.duration) is not None),
        key=lambda pair: pair[0],
        default=None,
    )
    if longest and longest[0] >= needed:
        return Check(
            kind="experience",
            requirement=job.min_experience,
            status="met",
            evidence=f"{longest[1].skill}: {longest[1].duration}",
            how="the longest time the resume gives for one skill",
        )
    return Check(kind="experience", requirement=job.min_experience, status="unverified", how="the resume states no total experience")


def _check_work_authorization(resume: ResumeProfile, job: JobRequirements) -> Check | None:
    if not job.work_authorization:
        return None
    if not resume.work_authorization:
        return Check(kind="work_authorization", requirement=job.work_authorization, status="unverified", how="the resume does not state it")
    how = same_skill(job.work_authorization, resume.work_authorization)
    return Check(
        kind="work_authorization",
        requirement=job.work_authorization,
        status="met" if how else "missing",
        evidence=resume.work_authorization,
        how=how or "the resume states something else",
    )


# --------------------------------------------------------------------------- the model's suggestions


class _Equals(BaseModel):
    required: str
    resume_skill: str | None = None


class _EqualsList(BaseModel):
    pairs: list[_Equals] = Field(default_factory=list)


@generative
def find_equal_skills(required_skills: list[str], resume_skills: list[str]) -> _EqualsList:
    """For each required skill, name the resume skill that means the same thing:
    an abbreviation, another name for it, or a more specific version of it.
    Use null when no resume skill means the same thing.
    Only use resume skills copied exactly from the list.
    """


def _suggestions(missing: list[str], resume_skills: list[str], m: MelleaSession) -> dict[str, str]:
    """Resume skills the model thinks cover requirements that code could not match.

    Only two things are checked: the requirement was one that was asked about, and the
    skill named is really on the resume. Whether they mean the same thing is the
    model's opinion. On a test set it named a wrong skill for 2 of 18 different pairs
    and found 9 of 16 real ones, which is why a suggestion is never counted in the score.
    """
    answer = find_equal_skills(m, required_skills=missing, resume_skills=resume_skills, model_options=MODEL_OPTIONS)
    on_resume = {normalize(skill): skill for skill in resume_skills}
    asked = {normalize(skill): skill for skill in missing}
    suggested: dict[str, str] = {}
    for pair in answer.pairs:
        if pair.resume_skill and normalize(pair.resume_skill) in on_resume and normalize(pair.required) in asked:
            suggested.setdefault(asked[normalize(pair.required)], on_resume[normalize(pair.resume_skill)])
    return suggested


# --------------------------------------------------------------------------- the match


def match(resume: ResumeProfile, job: JobRequirements, use_llm: bool = False, m: MelleaSession | None = None) -> Match:
    """Compare a resume with a posting.

    Checks required skills, certifications, languages, education, minimum experience,
    and work authorization. Preferred skills are listed when missing but not scored.

    With `use_llm=True`, required skills that code could not match are shown to the
    model, and any resume skill it names is reported as "possible". Pass a session as
    `m` to reuse it; otherwise a default one (Ollama + Granite) is started.
    """
    # A certification or a spoken language can also show up as a skill, so each is looked for in both places.
    skills = [*resume.skills, *(item.skill for item in resume.skill_experience if item.skill)]
    checks: list[Check] = []

    def check_names(kind: Kind, requirements: list[str], entries: list[str]) -> None:
        for requirement in requirements:
            found = _find(requirement, entries)
            if found:
                checks.append(Check(kind=kind, requirement=requirement, status="met", evidence=found[0], how=found[1]))
            else:
                checks.append(Check(kind=kind, requirement=requirement, status="missing"))

    check_names("skill", job.required_skills, [*skills, *resume.certifications])
    check_names("certification", job.certifications, [*resume.certifications, *skills])
    check_names("language", job.languages, [*resume.languages, *skills])
    for check in (_check_education(resume, job), _check_experience(resume, job), _check_work_authorization(resume, job)):
        if check:
            checks.append(check)

    unmatched = [check for check in checks if check.kind == "skill" and check.status == "missing"]
    if use_llm and unmatched and skills:
        session = m if m is not None else start_session()
        suggested = _suggestions([check.requirement for check in unmatched], skills, session)
        for check in unmatched:
            if check.requirement in suggested:
                check.status, check.evidence, check.how = "possible", suggested[check.requirement], "suggested by the model"

    met = sum(check.status == "met" for check in checks)
    judged = sum(check.status in ("met", "missing", "possible") for check in checks)
    return Match(
        # With nothing to check there is no score. 100% would read as a perfect match.
        score=round(100 * met / judged, 1) if judged else None,
        missing=[check.requirement for check in checks if check.status == "missing"],
        possible=[check.requirement for check in checks if check.status == "possible"],
        unverified=[check.requirement for check in checks if check.status == "unverified"],
        missing_preferred=[skill for skill in job.preferred_skills if not _find(skill, skills)],
        checks=checks,
    )


def describe(result: Match) -> str:
    """The result as the lines the command line prints."""
    judged = [check for check in result.checks if check.status != "unverified"]
    met = sum(check.status == "met" for check in judged)
    if result.score is None:
        lines = ["Match score: none (the posting has no requirement the resume could be checked against)"]
    else:
        lines = [f"Match score: {result.score}% ({met} of {len(judged)} requirements met)"]
    lines += [f"Missing: {item}" for item in result.missing]
    for check in result.checks:
        if check.status == "possible":
            lines.append(f"Possible: {check.requirement} (the model suggests the resume's \"{check.evidence}\"; not counted)")
    lines += [f"Not stated on the resume: {item}" for item in result.unverified]
    lines += [f"Missing (preferred, not scored): {item}" for item in result.missing_preferred]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """Print the score and the missing list for one resume and one posting."""
    parser = argparse.ArgumentParser(description="Compare one resume with one posting.")
    parser.add_argument("--llm", action="store_true", help="also ask the model which resume skills cover the unmatched ones")
    parser.add_argument("--resume-index", type=int, metavar="I", help="resume #I in data/resumes.json (calls the model to extract it)")
    parser.add_argument("--posting-index", type=int, metavar="J", help="posting #J in the saved IT postings (calls the model to extract it)")
    parser.add_argument("--evidence", action="store_true", help="also print what on the resume met each requirement")
    args = parser.parse_args(argv)

    if (args.resume_index is None) != (args.posting_index is None):
        parser.error("give both --resume-index and --posting-index, or neither")
    session = None
    if args.resume_index is None:
        resume = ResumeProfile(
            skills=["Python programming", "SQL", "JS", "Node.js", "Git"],
            certifications=["CompTIA Security+"],
            total_experience="2 years",
        )
        job = JobRequirements(
            required_skills=["Python", "JavaScript", "node js", "SQL databases", "Version control", "Linux"],
            certifications=["CompTIA Security+"],
            min_experience="one year",
            work_authorization="U.S. Citizen",
        )
    else:
        import json

        from analyzer.extract_posting import DEFAULT_POSTINGS, extract_requirements
        from analyzer.extract_resume import extract_resume
        from scripts.load_resumes import load_resumes

        resumes = load_resumes()
        postings = json.loads(DEFAULT_POSTINGS.read_text(encoding="utf-8"))["postings"]
        if not 0 <= args.resume_index < len(resumes) or not 0 <= args.posting_index < len(postings):
            print(f"index out of range (resumes 0-{len(resumes) - 1}, postings 0-{len(postings) - 1})", file=sys.stderr)
            return 1
        session = start_session()
        print(f"Posting: {postings[args.posting_index].get('title')}", file=sys.stderr)
        resume = extract_resume(resumes[args.resume_index]["resume"], session)
        job = extract_requirements(postings[args.posting_index], session)

    result = match(resume, job, use_llm=args.llm, m=session)
    print(describe(result))
    if args.evidence:
        for check in result.checks:
            if check.status == "met":
                print(f"Met: {check.requirement} <- {check.evidence} ({check.how})")
    return 0


if __name__ == "__main__":
    sys.exit(main())

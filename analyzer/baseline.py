"""The baseline: one plain prompt to the model, with nothing to keep it honest.

This is the posting extractor as it would be written without Mellea. It asks the
same model, with the same settings, for the same eight fields as
`analyzer.extract_posting`, but:

- one prompt for everything, instead of focused passes;
- the answer is free text that is hoped to be JSON, instead of a typed result;
- nothing fixed is read from the posting in code;
- nothing in the answer is checked against the posting.

It exists to be measured against the Mellea version (issue #16). Do not use it
for real work.

Use it from code:

    from analyzer.baseline import extract_requirements_baseline
    answer = extract_requirements_baseline(posting)
    answer.requirements   # a JobRequirements, or None if the answer was unreadable

Or from the command line, run from the project root:

    uv run python -m analyzer.baseline --index 0
    uv run python -m analyzer.baseline --index 0 --told    # same, plus "copy from the posting, add nothing"
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import ollama

from analyzer.extract_posting import DEFAULT_POSTINGS, _read_posting, _source_text
from analyzer.schemas import JobRequirements

# The same model and settings the Mellea version uses (see MODEL_OPTIONS in
# analyzer/extract_resume.py), so the only difference being measured is the method.
MODEL = "granite4.2:3b"
OLLAMA_OPTIONS = {"temperature": 0.0, "num_ctx": 16384, "num_predict": 4000}

LIST_FIELDS = ("required_skills", "preferred_skills", "qualifications", "education", "certifications", "languages")
TEXT_FIELDS = ("min_experience", "work_authorization")

PROMPT = """Read the job posting below and list what the job requires.

Answer with a JSON object that has exactly these keys:
- "required_skills": the skills, tools, technologies, and competencies the posting requires (list of short strings)
- "preferred_skills": the skills the posting calls preferred, desired, or a plus (list of short strings)
- "qualifications": the experience or qualifications an applicant must have (list of short phrases)
- "education": the degrees or schooling the posting requires (list of strings)
- "certifications": the certifications or licenses the posting requires (list of strings)
- "languages": the spoken languages the posting requires (list of strings)
- "min_experience": the minimum experience the posting requires, such as "one year" (string or null)
- "work_authorization": the citizenship, visa, or clearance the posting requires (string or null)

Use an empty list or null when the posting states nothing for a key.
{rules}
Job posting:
{posting}
"""

# Added to the prompt for the "told" baseline: the same request, plus an instruction
# not to make anything up. Still one prompt, and still nothing checks the answer.
TOLD_RULES = """
Copy every item from the posting, in the posting's own words. Do not add, guess,
or infer anything that is not written in the posting.
"""


@dataclass(frozen=True)
class BaselineAnswer:
    """What the plain prompt returned for one posting."""

    raw: str  # the model's answer, exactly as it came back
    requirements: JobRequirements | None  # None when the answer could not be read as JSON
    error: str | None = None  # why it could not be read, when it could not


def _as_text(value: object) -> str | None:
    """One item as a string. The model sometimes returns an object where a string was asked for."""
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return ", ".join(str(part) for part in value.values() if part not in (None, "", [], {})) or None
    if isinstance(value, list):
        return ", ".join(str(part) for part in value if part not in (None, "")) or None
    return str(value)


def parse_answer(raw: str) -> JobRequirements:
    """Read the model's free-text answer as JobRequirements, as forgivingly as is reasonable.

    Code fences and any text around the JSON object are ignored, a single string
    where a list was asked for becomes a one-item list, and unknown keys are
    dropped. Raises ValueError when no JSON object can be found or read: a plain
    prompt gives no guarantee that there is one.
    """
    start, end = raw.find("{"), raw.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("no JSON object in the answer")
    try:
        data = json.loads(raw[start : end + 1])
    except json.JSONDecodeError as e:
        raise ValueError(f"answer is not valid JSON: {e.msg}") from e
    if not isinstance(data, dict):
        raise ValueError("answer is not a JSON object")

    fields: dict[str, object] = {}
    for name in LIST_FIELDS:
        value = data.get(name)
        items = value if isinstance(value, list) else [] if value is None else [value]
        fields[name] = [text for text in (_as_text(item) for item in items) if text]
    for name in TEXT_FIELDS:
        fields[name] = _as_text(data.get(name))
    # JobRequirements only tidies (trims, drops blanks and repeats). It checks nothing against the posting.
    return JobRequirements.model_validate(fields)


def build_prompt(text: str, told: bool = False) -> str:
    """The prompt sent to the model for a posting's text."""
    return PROMPT.format(posting=text, rules=TOLD_RULES if told else "")


def extract_requirements_baseline(posting: dict | str, told: bool = False, model: str = MODEL) -> BaselineAnswer:
    """Ask the model for a posting's requirements with one plain prompt and no checks.

    With `told=True` the prompt also tells the model to copy from the posting and
    add nothing. That is the most a prompt alone can do: the answer is still not
    checked by anything.
    """
    text = _source_text(posting)
    if not text.strip():
        raise ValueError("posting text is empty")
    response = ollama.chat(
        model=model,
        messages=[{"role": "user", "content": build_prompt(text, told)}],
        options=OLLAMA_OPTIONS,
        think=False,
    )
    raw = response.message.content or ""
    try:
        return BaselineAnswer(raw=raw, requirements=parse_answer(raw))
    except ValueError as e:
        return BaselineAnswer(raw=raw, requirements=None, error=str(e))


def main(argv: list[str] | None = None) -> int:
    """Run the baseline on one posting and print what it returned. Exit code 0 = readable, 1 = not."""
    parser = argparse.ArgumentParser(description="Extract a posting's requirements with one plain prompt (the baseline).")
    parser.add_argument("--postings", type=Path, default=DEFAULT_POSTINGS, metavar="PATH", help="a saved postings file")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--index", type=int, default=0, metavar="I", help="posting #I in --postings (default 0)")
    source.add_argument("--file", type=Path, metavar="PATH", help="one posting: a .json posting object or a text file")
    parser.add_argument("--told", action="store_true", help="also tell the model to copy from the posting and add nothing")
    args = parser.parse_args(argv)

    try:
        posting = _read_posting(args)
        answer = extract_requirements_baseline(posting, told=args.told)
    except (OSError, IndexError, ValueError) as e:
        print(e, file=sys.stderr)
        return 1
    if answer.requirements is None:
        print(f"Unreadable answer ({answer.error}):\n{answer.raw}", file=sys.stderr)
        return 1
    print(answer.requirements.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

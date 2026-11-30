"""Check extracted job requirements against the original posting."""

import argparse
import json
from pathlib import Path

from mellea import start_session
from mellea.backends.dummy import DummyBackend
from mellea.core import Backend, ModelOutputThunk, Requirement, ValidationResult
from mellea.stdlib.context import SimpleContext
from mellea.stdlib.functional import validate
from mellea.stdlib.requirements import simple_validate
from pydantic import ValidationError

from analyzer.grounding import ungrounded
from analyzer.posting_layout import posting_text
from analyzer.schemas import JobRequirements


def posting_grounding_requirement(posting: dict) -> Requirement:
    """Require each extracted requirement to have a normalized phrase in the posting."""
    source = posting_text(posting)
    if not source:
        raise ValueError("posting text is empty")

    def check(requirements_json: str) -> tuple[bool, str]:
        try:
            requirements = JobRequirements.model_validate_json(requirements_json)
        except ValidationError as exc:
            return False, f"Invalid JobRequirements JSON: {exc.errors()[0]['msg']}"

        unsupported = []
        for field, value in requirements.model_dump(exclude_none=True).items():
            items = value if isinstance(value, list) else [value]
            for item in ungrounded(items, source):
                unsupported.append(f"{field}: {item!r}")
        if unsupported:
            return False, "Unsupported requirements:\n" + "\n".join(unsupported)
        return True, "Every extracted requirement phrase appears in the posting."

    return Requirement(
        "Each extracted job requirement must appear in the posting.",
        validation_fn=simple_validate(check),
        check_only=True,
    )

def parse_judge_verdict(reply) -> bool:
    first_line = str(reply).strip().partition("\n")[0].strip().upper()

    if first_line == "YES":
        return True
    if first_line == "NO":
        return False
    raise ValueError("Expected YES or NO on the first line.")

def posting_ground_requirement_llm(posting: dict) -> Requirement:
    """Require each extracted requirement to appear in the posting as judged by LLM."""

    source = posting_text(posting)
    if not source:
        raise ValueError("posting text is empty")

    return Requirement(
        "Check only the nonempty values in the extracted JSON. "
        "Use the posting as evidence. Do not require the extraction to list "
        "everything in the posting. "
        "Write YES alone on the first line if every extracted value is supported."
        "Otherwise, write NO alone on the first line, then list each unsupported "
        "field and value copied from the extracted JSON.\n\n"
        f"<job_posting>\n{source}\n</job_posting>",
        output_to_bool=parse_judge_verdict,
        check_only=True,
    )

def validate_posting_requirements(
    posting: dict, requirements: JobRequirements
) -> ValidationResult:
    """Run the Mellea requirement against an assembled extraction without inference."""
    requirement = posting_grounding_requirement(posting)
    output = ModelOutputThunk(value=requirements.model_dump_json())
    context = SimpleContext().add(output)
    # An empty dummy backend fails if validation tries to call a model.
    return validate(requirement, context, DummyBackend([]))[0]

def validate_posting_requirements_combined(
        posting: dict, requirements: JobRequirements, backend: Backend
) -> list[ValidationResult]:
    """Run the Mellea requirement against an assembled extraction with inference."""
    requirement = [posting_grounding_requirement(posting), posting_ground_requirement_llm(posting)]
    output = ModelOutputThunk(value=requirements.model_dump_json())
    context = SimpleContext().add(output)
    return validate(requirement, context, backend)

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("posting", type=Path, help="Original job posting as a single JSON object")
    parser.add_argument("--requirements", type=Path, help="Use saved JobRequirements JSON without extracting again")
    args = parser.parse_args(argv)
    try:
        posting = json.loads(args.posting.read_text(encoding="utf-8-sig"))
        if not isinstance(posting, dict) or not posting_text(posting):
            raise ValueError("expected a single posting JSON object with source text")
        if args.requirements:
            requirements = JobRequirements.model_validate_json(
                args.requirements.read_text(encoding="utf-8-sig")
            )
        else:
            from analyzer.extract_posting import extract_requirements
            requirements = extract_requirements(posting)
        session = start_session()
        python_result, llm_result = validate_posting_requirements_combined(posting, requirements, session.backend)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print("Python check:", python_result.reason)
    if llm_result.as_bool():
        print("LLM check: passed")
    else:
        print("LLM check: failed")
        print(llm_result.reason or llm_result.error)
    return 0 if python_result.as_bool() and llm_result.as_bool() else 1


if __name__ == "__main__":
    raise SystemExit(main())

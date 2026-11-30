import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from mellea.backends.dummy import DummyBackend
from mellea.core import ModelOutputThunk
from mellea.stdlib.context import SimpleContext
from mellea.stdlib.functional import validate

from analyzer.posting_grounding import (
    main,
    posting_grounding_requirement,
    validate_posting_requirements,
)
from analyzer.schemas import JobRequirements


class PostingGroundingTests(unittest.TestCase):
    def test_accepts_normalized_phrases_in_saved_posting(self):
        posting = {"qualifications": "Use NODE.JS and C++. Must be a U.S. Citizen."}
        requirements = JobRequirements(
            required_skills=["node js", "C++"], work_authorization="US Citizen"
        )
        self.assertTrue(validate_posting_requirements(posting, requirements).as_bool())

    def test_reports_missing_phrases_and_preserves_input(self):
        posting = {
            "qualifications": "JavaScript required. Python is useful. Three years of experience preferred."
        }
        requirements = JobRequirements(
            required_skills=["Java", "Python"],
            qualifications=["Python experience required"],
            min_experience="five years",
        )
        result = validate_posting_requirements(posting, requirements)
        self.assertFalse(result.as_bool())
        self.assertIn("required_skills: 'Java'", result.reason)
        self.assertIn("qualifications: 'Python experience required'", result.reason)
        self.assertIn("min_experience: 'five years'", result.reason)
        self.assertNotIn("required_skills: 'Python'", result.reason)
        self.assertEqual(requirements.required_skills, ["Java", "Python"])

    def test_fails_invalid_output_without_a_model(self):
        requirement = posting_grounding_requirement({"qualifications": "Python required."})
        context = SimpleContext().add(ModelOutputThunk(value="invalid JSON"))
        result = validate(requirement, context, DummyBackend([]))[0]
        self.assertTrue(requirement.check_only)
        self.assertFalse(result.as_bool())
        self.assertIn("Invalid JobRequirements JSON", result.reason)

    def test_rejects_empty_posting(self):
        with self.assertRaisesRegex(ValueError, "posting text is empty"):
            posting_grounding_requirement({"qualifications": "  "})

    def test_cli_uses_checked_extraction_or_saved_requirements(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        posting = directory / "posting.json"
        posting.write_text('{"qualifications": "Python required."}', encoding="utf-8")
        saved = directory / "requirements.json"
        saved.write_text('{"required_skills": ["Java"]}', encoding="utf-8")

        extract = self.enterContext(patch("analyzer.extract_posting.extract_requirements"))
        extract.return_value = JobRequirements(required_skills=["Python"])
        output = self.enterContext(redirect_stdout(io.StringIO()))

        self.assertEqual(main([str(posting)]), 0)
        self.assertEqual(main([str(posting), "--requirements", str(saved)]), 1)

        extract.assert_called_once_with({"qualifications": "Python required."})
        self.assertIn("required_skills: 'Java'", output.getvalue())

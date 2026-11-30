"""Tests for the plain-prompt baseline. Only the last class calls the model, and it is opt-in:

    RUN_LLM_TESTS=1 uv run python -m unittest tests.test_baseline -v
"""

from __future__ import annotations

import json
import os
import unittest
from pathlib import Path

from analyzer.baseline import TOLD_RULES, build_prompt, extract_requirements_baseline, main, parse_answer

SAMPLE = Path(__file__).parent / "fixtures" / "sample_posting.json"
RUN_LLM_TESTS = os.environ.get("RUN_LLM_TESTS") == "1"

GOOD = json.dumps(
    {
        "required_skills": ["Python", "SQL"],
        "preferred_skills": [],
        "qualifications": ["one year of experience"],
        "education": ["bachelor's degree"],
        "certifications": [],
        "languages": [],
        "min_experience": "one year",
        "work_authorization": "U.S. Citizen",
    }
)


class ParseAnswerTests(unittest.TestCase):
    def test_reads_a_plain_json_answer(self) -> None:
        requirements = parse_answer(GOOD)
        self.assertEqual(requirements.required_skills, ["Python", "SQL"])
        self.assertEqual(requirements.education, ["bachelor's degree"])
        self.assertEqual((requirements.min_experience, requirements.work_authorization), ("one year", "U.S. Citizen"))

    def test_ignores_a_code_fence_and_text_around_the_json(self) -> None:
        raw = f"Here is the result:\n```json\n{GOOD}\n```\nLet me know if you need anything else."
        self.assertEqual(parse_answer(raw).required_skills, ["Python", "SQL"])

    def test_missing_keys_are_empty(self) -> None:
        requirements = parse_answer('{"required_skills": ["Python"]}')
        self.assertEqual(requirements.required_skills, ["Python"])
        self.assertEqual(requirements.qualifications, [])
        self.assertIsNone(requirements.min_experience)

    def test_a_single_string_where_a_list_was_asked_for_becomes_one_item(self) -> None:
        self.assertEqual(parse_answer('{"education": "bachelor\'s degree"}').education, ["bachelor's degree"])

    def test_an_object_or_a_list_where_a_string_was_asked_for_is_flattened(self) -> None:
        raw = '{"required_skills": [{"name": "Python", "level": "advanced"}, ["SQL", "NoSQL"]], "min_experience": {"years": 2}}'
        requirements = parse_answer(raw)
        self.assertEqual(requirements.required_skills, ["Python, advanced", "SQL, NoSQL"])
        self.assertEqual(requirements.min_experience, "2")

    def test_unknown_keys_and_placeholders_are_dropped(self) -> None:
        requirements = parse_answer('{"salary": "$90,000", "certifications": ["N/A", "PMP"], "work_authorization": "None"}')
        self.assertEqual(requirements.certifications, ["PMP"])
        self.assertIsNone(requirements.work_authorization)

    def test_an_answer_with_no_json_is_an_error(self) -> None:
        for raw in ("", "I could not find any requirements.", "{not json at all}", '["just", "a", "list"]'):
            with self.assertRaises(ValueError, msg=raw):
                parse_answer(raw)

    def test_an_answer_cut_off_mid_json_is_an_error(self) -> None:
        with self.assertRaises(ValueError):
            parse_answer(GOOD[: len(GOOD) // 2])

    def test_nothing_is_checked_against_a_posting(self) -> None:
        # The baseline keeps whatever the model said. That is the point of it.
        self.assertEqual(parse_answer('{"required_skills": ["Telepathy"]}').required_skills, ["Telepathy"])


class PromptTests(unittest.TestCase):
    def test_the_prompt_asks_for_every_field_and_includes_the_posting(self) -> None:
        prompt = build_prompt("POSTING TEXT HERE")
        self.assertIn("POSTING TEXT HERE", prompt)
        for key in (
            "required_skills", "preferred_skills", "qualifications", "education",
            "certifications", "languages", "min_experience", "work_authorization",
        ):
            self.assertIn(f'"{key}"', prompt)

    def test_only_the_told_prompt_says_to_copy_and_add_nothing(self) -> None:
        self.assertNotIn(TOLD_RULES.strip(), build_prompt("x"))
        self.assertIn(TOLD_RULES.strip(), build_prompt("x", told=True))
        self.assertNotIn("Do not add", build_prompt("x"))

    def test_the_two_prompts_differ_only_by_that_instruction(self) -> None:
        self.assertEqual(build_prompt("x", told=True).replace(TOLD_RULES, ""), build_prompt("x"))


class InputTests(unittest.TestCase):
    def test_empty_text_is_rejected_before_calling_the_model(self) -> None:
        with self.assertRaises(ValueError):
            extract_requirements_baseline("  \n ")

    def test_cli_rejects_an_index_out_of_range(self) -> None:
        self.assertEqual(main(["--index", "999"]), 1)


@unittest.skipUnless(RUN_LLM_TESTS, "set RUN_LLM_TESTS=1 to call the model")
class BaselineOnTheSamplePostingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.posting = json.loads(SAMPLE.read_text(encoding="utf-8"))
        cls.answer = extract_requirements_baseline(cls.posting)
        cls.told = extract_requirements_baseline(cls.posting, told=True)

    def test_both_prompts_return_a_readable_answer(self) -> None:
        for answer in (self.answer, self.told):
            self.assertIsNotNone(answer.requirements, answer.error)
            self.assertTrue(answer.raw.strip())

    def test_both_prompts_return_some_requirements(self) -> None:
        for answer in (self.answer, self.told):
            requirements = answer.requirements
            self.assertTrue(requirements.required_skills or requirements.qualifications)


if __name__ == "__main__":
    unittest.main()

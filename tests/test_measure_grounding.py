import json
import unittest

from mellea import MelleaSession
from mellea.backends.dummy import DummyBackend
from mellea.core.base import GenerateLog
from mellea.stdlib.context import SimpleContext

from analyzer.measure_grounding import extract, measure, summary

POSTING = {"id": "1", "title": "IT Specialist", "qualifications": "Customer Service is required."}

# Fixed answers the fake model gives
SKILLS_INVENTED = json.dumps({"required_skills": ["Customer Service", "Kubernetes"], "preferred_skills": []})
SKILLS_FIXED = json.dumps({"required_skills": ["Customer Service"], "preferred_skills": []})
QUALS = json.dumps({"qualifications": [], "education": [], "certifications": [], "languages": []})
EDU = json.dumps({"education": []})


class FakeModel(DummyBackend):
    def __init__(self, answers):
        super().__init__(answers)
        self.requests = []

    async def _generate_from_context(self, action, ctx, *, format=None, **kwargs):
        self.requests.append(str(getattr(action, "_repair_string", "") or ""))
        output, new_ctx = await super()._generate_from_context(action, ctx, format=None, **kwargs)
        output._generate_log = GenerateLog(prompt="", result=output, is_final_result=True)
        output.parsed_repr = action.parse(output) if hasattr(action, "parse") else output.value
        return output, new_ctx


def session(answers):
    model = FakeModel(answers)
    return MelleaSession(model, ctx=SimpleContext()), model


class MeasureGroundingTests(unittest.TestCase):
    def test_before_keeps_the_invented_skill(self):
        m, _ = session([SKILLS_INVENTED, QUALS, EDU])
        job = extract(m, POSTING, repair=False)
        self.assertEqual(job.required_skills, ["Customer Service", "Kubernetes"])

    def test_repair_tells_the_model_what_failed_and_fixes_it(self):
        m, model = session([SKILLS_INVENTED, SKILLS_FIXED, QUALS, EDU])
        job = extract(m, POSTING, repair=True)
        self.assertEqual(job.required_skills, ["Customer Service"])
        self.assertIn("Kubernetes", model.requests[1])
        self.assertIn("not in the posting, remove it", model.requests[1])
        self.assertIn("Keep every other item", model.requests[1])

    def test_retry_message_gives_the_posting_words_for_a_reworded_item(self):
        posting = {"id": "4", "title": "IT Specialist", "qualifications": "Perform account management."}
        reworded = json.dumps({"required_skills": ["performing account management"], "preferred_skills": []})
        fixed = json.dumps({"required_skills": ["Perform account management"], "preferred_skills": []})
        m, model = session([reworded, fixed, QUALS, EDU])
        job = extract(m, posting, repair=True)
        self.assertEqual(job.required_skills, ["Perform account management"])
        self.assertIn("replace with the posting's words: 'Perform account management", model.requests[1])

    def test_keeps_the_first_try_when_no_try_passes(self):
        posting = {"id": "3", "title": "IT Specialist", "qualifications": "Customer Service and Python are required."}
        first = json.dumps({"required_skills": ["Customer Service", "Python", "Kubernetes"], "preferred_skills": []})
        echoed = json.dumps({"required_skills": ["Kubernetes"], "preferred_skills": []})
        m, _ = session([first, echoed, QUALS, EDU])
        job = extract(m, posting, repair=True, budget=2)
        self.assertEqual(job.required_skills, ["Customer Service", "Python", "Kubernetes"])

    def test_education_pass_is_checked_and_repaired_too(self):
        posting = {"id": "2", "title": "IT Specialist",
                   "qualifications": "Customer Service is required. Bachelor's degree in Computer Science."}
        invented = json.dumps({"education": ["PhD in Physics"]})
        fixed = json.dumps({"education": ["Bachelor's degree in Computer Science"]})
        m, model = session([SKILLS_FIXED, QUALS, invented, fixed])
        job = extract(m, posting, repair=True)
        self.assertEqual(job.education, ["Bachelor's degree in Computer Science"])
        self.assertIn("PhD in Physics", model.requests[3])

    def test_measure_counts_before_and_after(self):
        m, _ = session([SKILLS_INVENTED, QUALS, EDU, SKILLS_INVENTED, SKILLS_FIXED, QUALS, EDU])
        row = measure([POSTING], m)[0]
        self.assertEqual((row["before_total"], row["before_verbatim"], row["before_invented"]), (2, 1, 1))
        self.assertEqual((row["after_total"], row["after_verbatim"], row["after_invented"]), (1, 1, 0))
        self.assertEqual(row["before_not_verbatim_items"], "required_skills: Kubernetes (invented)")
        self.assertEqual(row["after_not_verbatim_items"], "")

    def test_summary_adds_up_postings_and_skips_errors(self):
        rows = [
            {"before_total": 2, "before_verbatim": 1, "before_reworded": 0, "before_invented": 1,
             "after_total": 1, "after_verbatim": 1, "after_reworded": 0, "after_invented": 0},
            {"before_total": 2, "before_verbatim": 2, "before_reworded": 0, "before_invented": 0,
             "after_total": 2, "after_verbatim": 2, "after_reworded": 0, "after_invented": 0},
            {"error": "unreadable answer"},
        ]
        table = summary(rows)
        self.assertIn("| Before (plain extraction) | 4 | 3 | 0 | 1 | 75.0% | 25.0% |", table)
        self.assertIn("| After (grounding requirement + repair) | 3 | 3 | 0 | 0 | 100.0% | 0.0% |", table)
        self.assertIn("2 postings measured, 1 skipped", table)

    def test_summary_with_no_items_says_n_a(self):
        rows = [{"before_total": 0, "before_verbatim": 0, "before_reworded": 0, "before_invented": 0,
                 "after_total": 0, "after_verbatim": 0, "after_reworded": 0, "after_invented": 0}]
        self.assertIn("n/a", summary(rows))


if __name__ == "__main__":
    unittest.main()
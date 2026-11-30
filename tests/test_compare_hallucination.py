"""Tests for the arithmetic in the comparison script. No model calls."""

from __future__ import annotations

import logging
import unittest

from analyzer.posting_layout import posting_text
from analyzer.schemas import JobRequirements
from scripts.compare_hallucination import (
    ANSWERS_FILE,
    LABELS,
    SUMMARY_FILE,
    VERSIONS,
    fixed_facts,
    identical_postings,
    main,
    percent,
    rebuild,
    record,
    recount,
    report,
    save,
    summarize,
)

POSTING = {
    "title": "IT Specialist",
    "summary": "Support staff across the agency.",
    "duties": ["Install and configure IT equipment."],
    "qualifications": (
        "You must be a U.S. Citizen. You must have one year of specialized experience installing IT equipment.\n"
        "Attention to Detail - Is thorough when performing work.\n"
        "Customer Service - Works with clients to assess their needs."
    ),
}
TEXT = posting_text(POSTING)


def setUpModule() -> None:
    logging.disable(logging.WARNING)  # the grounding check logs what it removes


def tearDownModule() -> None:
    logging.disable(logging.NOTSET)


def result(items: list[tuple[str, str, str]], readable: bool = True, facts: dict | None = None) -> dict:
    """A saved result for one version on one posting."""
    return {
        "readable": readable,
        # `overlap` is the share of the item's words in the posting; these defaults match the group.
        "items": [
            {"field": f, "item": i, "support": s, "overlap": {"verbatim": 1.0, "reworded": 0.85, "invented": 0.4}[s]}
            for f, i, s in items
        ],
        "fixed_facts": facts or {},
        "seconds": 1.0,
        "error": None if readable else "no JSON object in the answer",
    }


def row(**versions: dict) -> dict:
    empty = result([])
    return {"file": "postings_test.json", "index": 0, "title": "IT Specialist", "chars": len(TEXT),
            "versions": {name: versions.get(name, empty) for name in VERSIONS}}


class FixedFactsTests(unittest.TestCase):
    def test_reports_each_fact_the_posting_states(self) -> None:
        answer = JobRequirements(
            required_skills=["Attention to Detail", "Python"], min_experience="one year", work_authorization="U.S. Citizen"
        )
        self.assertEqual(
            fixed_facts(answer, TEXT),
            {"work_authorization": True, "min_experience": True, "competencies": [1, 2]},
        )

    def test_a_longer_answer_that_contains_the_fact_counts(self) -> None:
        answer = JobRequirements(min_experience="one year of specialized experience", work_authorization="Must be a US Citizen")
        facts = fixed_facts(answer, TEXT)
        self.assertTrue(facts["min_experience"])
        self.assertTrue(facts["work_authorization"])

    def test_a_missing_or_wrong_answer_does_not_count(self) -> None:
        facts = fixed_facts(JobRequirements(min_experience="five years"), TEXT)
        self.assertEqual((facts["work_authorization"], facts["min_experience"], facts["competencies"]), (False, False, [0, 2]))

    def test_an_unreadable_answer_found_nothing(self) -> None:
        self.assertEqual(fixed_facts(None, TEXT), {"work_authorization": False, "min_experience": False, "competencies": [0, 2]})

    def test_a_posting_that_states_none_of_them_has_nothing_to_find(self) -> None:
        self.assertEqual(fixed_facts(JobRequirements(), "Help run the front desk."), {})


class RecordTests(unittest.TestCase):
    def test_judges_every_item_against_the_posting(self) -> None:
        saved = record(JobRequirements(required_skills=["Attention to Detail", "Kubernetes"], work_authorization="U.S. Citizen"), TEXT)
        self.assertTrue(saved["readable"])
        self.assertEqual(
            [(item["item"], item["support"]) for item in saved["items"]],
            [("Attention to Detail", "verbatim"), ("Kubernetes", "invented"), ("U.S. Citizen", "verbatim")],
        )

    def test_each_item_carries_the_share_of_its_words_that_are_in_the_posting(self) -> None:
        saved = record(JobRequirements(required_skills=["Attention to Detail", "Kubernetes", "IT equipment repair"]), TEXT)
        self.assertEqual([item["overlap"] for item in saved["items"]], [1.0, 0.0, 0.667])

    def test_an_unreadable_answer_has_no_items(self) -> None:
        saved = record(None, TEXT)
        self.assertEqual((saved["readable"], saved["items"]), (False, []))


class SummarizeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.rows = [
            row(baseline=result(
                [("required_skills", "Python", "invented"), ("required_skills", "a b c d e f g", "reworded"),
                 ("qualifications", "one year of experience", "verbatim"), ("min_experience", "one year", "verbatim")],
                facts={"work_authorization": False, "min_experience": True, "competencies": [1, 4]},
            )),
            row(baseline=result([], readable=False, facts={"work_authorization": False})),
            row(baseline=result([("education", "bachelor's degree", "verbatim")], facts={"competencies": [2, 2]})),
        ]

    def test_pools_items_over_postings(self) -> None:
        summary = summarize(self.rows, "baseline")
        self.assertEqual(summary["postings"], 3)
        self.assertEqual((summary["items"], summary["verbatim"], summary["reworded"], summary["invented"]), (5, 3, 1, 1))
        self.assertAlmostEqual(summary["hallucination_rate"], 1 / 5)
        self.assertAlmostEqual(summary["not_verbatim_rate"], 2 / 5)

    def test_counts_unreadable_answers_and_postings_with_an_invented_item(self) -> None:
        summary = summarize(self.rows, "baseline")
        self.assertEqual((summary["unreadable"], summary["postings_with_invented"]), (1, 1))

    def test_counts_skills_that_are_really_sentences(self) -> None:
        summary = summarize(self.rows, "baseline")
        self.assertEqual((summary["skills"], summary["long_skills"]), (2, 1))

    def test_counts_items_with_under_half_their_words_in_the_posting(self) -> None:
        summary = summarize(self.rows, "baseline")
        # Only the invented item was given an overlap under 0.5 by the helper above.
        self.assertEqual(summary["mostly_new"], 1)
        self.assertAlmostEqual(summary["mostly_new_rate"], 1 / 5)

    def test_adds_up_the_fixed_facts(self) -> None:
        facts = summarize(self.rows, "baseline")["fixed_facts"]
        self.assertEqual(facts, {"work_authorization": [0, 2], "min_experience": [1, 1], "competencies": [3, 6]})

    def test_breaks_the_counts_down_by_field(self) -> None:
        by_field = summarize(self.rows, "baseline")["by_field"]
        self.assertEqual(by_field["required_skills"], {"verbatim": 0, "reworded": 1, "invented": 1})
        self.assertEqual(by_field["education"]["verbatim"], 1)

    def test_a_version_that_returned_nothing_has_a_rate_of_zero(self) -> None:
        summary = summarize(self.rows, "mellea")
        self.assertEqual((summary["items"], summary["hallucination_rate"], summary["not_verbatim_rate"]), (0, 0.0, 0.0))


class IdenticalPostingsTests(unittest.TestCase):
    def test_counts_postings_whose_answers_did_not_change_between_runs(self) -> None:
        same = result([("required_skills", "x", "verbatim")])
        first = [row(baseline=same), row(baseline=same) | {"index": 1}]
        second = [row(baseline=same), row(baseline=result([("required_skills", "y", "verbatim")])) | {"index": 1}]
        self.assertEqual(identical_postings(first, first, "baseline"), 2)
        self.assertEqual(identical_postings(first, second, "baseline"), 1)

    def test_a_change_of_judgement_alone_is_not_a_different_answer(self) -> None:
        first = [row(baseline=result([("required_skills", "x", "verbatim")]))]
        second = [row(baseline=result([("required_skills", "x", "invented")]))]
        self.assertEqual(identical_postings(first, second, "baseline"), 1)


class RecountTests(unittest.TestCase):
    def test_rebuild_gives_back_the_requirements_that_were_judged(self) -> None:
        original = JobRequirements(
            required_skills=["Attention to Detail", "Kubernetes"], qualifications=["one year of specialized experience"],
            min_experience="one year", work_authorization="U.S. Citizen",
        )
        self.assertEqual(rebuild(record(original, TEXT)), original)
        self.assertIsNone(rebuild(record(None, TEXT)))

    def test_recount_judges_saved_answers_again_and_rechecks_the_mellea_version(self) -> None:
        unchecked = JobRequirements(required_skills=["Attention to Detail", "Kubernetes"], work_authorization="U.S. Citizen")
        stale = result([("required_skills", "Attention to Detail", "invented")])  # a wrong, out-of-date judgement
        saved = [[row(
            baseline=record(JobRequirements(required_skills=["Kubernetes"]), TEXT) | {"seconds": 2.0, "error": None},
            mellea_unchecked=record(unchecked, TEXT) | {"seconds": 3.0, "error": None},
            mellea=stale,
        )]]
        postings = [{"file": "postings_test.json", "index": 0, "posting": POSTING}]
        versions = recount(saved, postings)[0][0]["versions"]
        self.assertEqual([i["support"] for i in versions["baseline"]["items"]], ["invented"])
        self.assertEqual(versions["baseline"]["seconds"], 2.0)
        self.assertEqual([i["item"] for i in versions["mellea_unchecked"]["items"]], ["Attention to Detail", "Kubernetes", "U.S. Citizen"])
        # The checked version is worked out from the unchecked one: the invented skill is gone.
        self.assertEqual(
            [(i["item"], i["support"]) for i in versions["mellea"]["items"]],
            [("Attention to Detail", "verbatim"), ("U.S. Citizen", "verbatim")],
        )


class ReportTests(unittest.TestCase):
    def setUp(self) -> None:
        rows = [row(
            baseline=result([("required_skills", "x", "invented"), ("required_skills", "y", "verbatim")]),
            mellea=result([("required_skills", "y", "verbatim")], facts={"work_authorization": True}),
        )]
        self.per_run = [{version: summarize(rows, version) for version in VERSIONS}]

    def test_the_report_has_a_row_for_every_version_with_its_numbers(self) -> None:
        text = report(self.per_run)
        for version in VERSIONS:
            self.assertIn(LABELS[version], text)
        self.assertIn("| Baseline (one plain prompt) | 2 | 1 | 0 | 1 | 50.0% | 50.0% |", text)
        self.assertIn("| Mellea (as shipped) | 1 | 1 | 0 | 0 | 0.0% | 0.0% |", text)
        self.assertIn("1 postings. Counts are from the first of 1 run(s).", text)
        self.assertIn("| Baseline (one plain prompt) | 1 of 1 | 1 (50.0%) | 0 of 1 | 0 of 2 |", text)

    def test_one_run_has_no_repeatability_table(self) -> None:
        self.assertNotIn("in each run", report(self.per_run))

    def test_several_runs_show_the_rate_in_each_and_how_many_postings_repeated(self) -> None:
        repeats = {version: [1, 0] for version in VERSIONS}
        text = report(self.per_run * 3, repeats)
        self.assertIn("Counts are from the first of 3 run(s).", text)
        self.assertIn("| Baseline (one plain prompt) | 50.0%, 50.0%, 50.0% | 0 of 1 |", text)

    def test_percent(self) -> None:
        self.assertEqual((percent(0), percent(0.1234), percent(1)), ("0.0%", "12.3%", "100.0%"))


class RecordedResultsTests(unittest.TestCase):
    """The numbers in the README must be the ones in results/. No model calls."""

    @classmethod
    def setUpClass(cls) -> None:
        import json
        from pathlib import Path

        root = Path(__file__).resolve().parent.parent
        cls.summary = json.loads((root / "results" / SUMMARY_FILE).read_text(encoding="utf-8"))
        cls.answers = json.loads((root / "results" / ANSWERS_FILE).read_text(encoding="utf-8"))
        cls.readme = (root / "README.md").read_text(encoding="utf-8")

    def test_every_table_row_in_the_readme_matches_the_saved_summary(self) -> None:
        tables = report(self.summary["per_run"], self.summary["postings_identical_to_run_1"])
        rows = [line for line in tables.splitlines() if line.startswith("|")]
        self.assertGreater(len(rows), 30)
        for line in rows:
            self.assertIn(line, self.readme)

    def test_the_saved_summary_is_what_the_saved_answers_add_up_to(self) -> None:
        for number, rows in enumerate(self.answers["runs"]):
            for version in VERSIONS:
                self.assertEqual(summarize(rows, version), self.summary["per_run"][number][version], (number, version))

    def test_the_saved_answers_cover_every_saved_posting_in_every_run(self) -> None:
        self.assertEqual(self.answers["run_count"], len(self.answers["runs"]))
        for rows in self.answers["runs"]:
            self.assertEqual(len(rows), self.answers["postings"])
            self.assertEqual(len({(row["file"], row["index"]) for row in rows}), len(rows))

    def test_the_shipped_extractor_has_no_invented_item_in_the_saved_answers(self) -> None:
        for run in self.summary["per_run"]:
            self.assertEqual(run["mellea"]["invented"], 0)
            self.assertGreater(run["baseline"]["invented"], run["baseline_told"]["invented"])


class SaveAndRecountFilesTests(unittest.TestCase):
    def test_saved_answers_can_be_read_back_and_counted_again_without_the_model(self) -> None:
        import json
        import tempfile
        from pathlib import Path

        answer = record(JobRequirements(required_skills=["Attention to Detail", "Kubernetes"]), TEXT) | {"seconds": 1.0, "error": None}
        runs = [[row(baseline=answer, baseline_told=answer, mellea_unchecked=answer, mellea=answer)]]
        per_run = [{version: summarize(runs[0], version) for version in VERSIONS}]
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            summary_path, answers_path = save(out, {"run_at": "2026-01-01T00:00:00+00:00", "run_count": 1}, runs, per_run, {})
            self.assertEqual((summary_path.name, answers_path.name), (SUMMARY_FILE, ANSWERS_FILE))
            summary, answers = json.loads(summary_path.read_text()), json.loads(answers_path.read_text())
            self.assertEqual(summary["per_run"][0]["baseline"]["invented"], 1)
            self.assertEqual(answers["run_at"], "2026-01-01T00:00:00+00:00")
            self.assertEqual(answers["runs"], runs)

    def test_recount_without_saved_answers_fails_cleanly(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(main(["--recount", "--out", folder]), 1)


if __name__ == "__main__":
    unittest.main()

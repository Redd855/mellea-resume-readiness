"""Tests for the counting rule used to compare the baseline with the Mellea extractor. No model calls."""

from __future__ import annotations

import unittest

from analyzer.hallucination import FIELDS, MIN_WORD_OVERLAP, Judged, judge, support, tally
from analyzer.schemas import JobRequirements

POSTING = (
    "You must be a U.S. Citizen to apply. You must have one year of specialized experience "
    "installing, configuring, and troubleshooting IT equipment and software applications. "
    "Attention to Detail - Is thorough when performing work. Experience with Node.js is required."
)


class SupportTests(unittest.TestCase):
    def test_an_item_copied_from_the_posting_is_verbatim(self) -> None:
        for item in ("U.S. Citizen", "Attention to Detail", "one year", "IT equipment and software applications"):
            self.assertEqual(support(item, POSTING), "verbatim", item)

    def test_case_punctuation_and_spacing_do_not_matter(self) -> None:
        for item in ("attention to detail", "US citizen", "node js", "IT equipment & software applications"):
            self.assertEqual(support(item, POSTING), "verbatim", item)

    def test_the_postings_words_in_a_different_order_are_reworded(self) -> None:
        for item in ("troubleshooting and configuring IT equipment", "experience installing software applications"):
            self.assertEqual(support(item, POSTING), "reworded", item)

    def test_words_the_posting_does_not_use_are_invented(self) -> None:
        for item in ("cloud infrastructure management", "Python", "Top Secret clearance", "bachelor's degree in engineering"):
            self.assertEqual(support(item, POSTING), "invented", item)

    def test_only_whole_words_count(self) -> None:
        # "Node" alone, or "Java" inside "JavaScript", is not the posting's wording.
        self.assertEqual(support("applicat", POSTING), "invented")
        self.assertEqual(support("Java", POSTING + " JavaScript is a plus."), "invented")

    def test_the_boundary_between_reworded_and_invented_is_the_stated_share_of_words(self) -> None:
        self.assertEqual(MIN_WORD_OVERLAP, 0.8)
        # Five words, four of them in the posting: exactly 80%, so reworded.
        self.assertEqual(support("troubleshooting software equipment applications remotely", POSTING), "reworded")
        # Five words, three of them in the posting: 60%, so invented.
        self.assertEqual(support("troubleshooting software equipment remotely daily", POSTING), "invented")


class JudgeTests(unittest.TestCase):
    def test_every_item_in_every_field_is_judged_once(self) -> None:
        requirements = JobRequirements(
            required_skills=["Attention to Detail", "Python"],
            preferred_skills=["cloud infrastructure management"],
            qualifications=["experience installing software applications"],
            education=["bachelor's degree"],
            certifications=["PMP"],
            languages=["Spanish"],
            min_experience="one year",
            work_authorization="U.S. Citizen",
        )
        judged = judge(requirements, POSTING)
        self.assertEqual(len(judged), 9)
        self.assertEqual({entry.field for entry in judged}, set(FIELDS))
        by_item = {entry.item: entry.support for entry in judged}
        self.assertEqual(by_item["Attention to Detail"], "verbatim")
        self.assertEqual(by_item["experience installing software applications"], "reworded")
        self.assertEqual(by_item["cloud infrastructure management"], "invented")
        self.assertEqual(by_item["U.S. Citizen"], "verbatim")

    def test_empty_fields_contribute_nothing(self) -> None:
        self.assertEqual(judge(JobRequirements(), POSTING), [])
        self.assertEqual(len(judge(JobRequirements(required_skills=["Python"]), POSTING)), 1)


class TallyTests(unittest.TestCase):
    def test_counts_and_rates(self) -> None:
        judged = [
            Judged("required_skills", "a", "verbatim"),
            Judged("required_skills", "b", "verbatim"),
            Judged("required_skills", "c", "invented"),
            Judged("qualifications", "d", "reworded"),
            Judged("qualifications", "e", "invented"),
        ]
        result = tally(judged)
        self.assertEqual((result.verbatim, result.reworded, result.invented, result.total), (2, 1, 2, 5))
        self.assertAlmostEqual(result.hallucination_rate, 0.4)
        self.assertAlmostEqual(result.not_verbatim_rate, 0.6)
        self.assertEqual(result.by_field["required_skills"]["invented"], 1)
        self.assertEqual(result.by_field["qualifications"]["reworded"], 1)

    def test_no_items_gives_a_rate_of_zero_rather_than_an_error(self) -> None:
        result = tally([])
        self.assertEqual((result.total, result.hallucination_rate, result.not_verbatim_rate), (0, 0.0, 0.0))

    def test_tallies_add_up_across_postings(self) -> None:
        result = tally([Judged("education", "a", "verbatim")])
        result.add([Judged("education", "b", "invented"), Judged("languages", "c", "invented")])
        self.assertEqual((result.total, result.invented), (3, 2))
        self.assertEqual(result.by_field["education"], {"verbatim": 1, "invented": 1})


if __name__ == "__main__":
    unittest.main()

"""Tests for the match between a resume and a posting.

Everything except the last class runs without the model:

    uv run python -m unittest tests.test_match -v
    RUN_LLM_TESTS=1 uv run python -m unittest tests.test_match -v   # also the model's suggestions
"""

from __future__ import annotations

import contextlib
import io
import os
import unittest
from unittest import mock

from analyzer import match as module
from analyzer.match import Match, describe, education_level, main, match, months, same_skill
from analyzer.schemas import Education, JobRequirements, ResumeProfile, SkillExperience

RUN_LLM_TESTS = os.environ.get("RUN_LLM_TESTS") == "1"

# Pairs with a known answer: (what the posting requires, what the resume lists).
SAME_BY_CODE = [
    ("JavaScript", "JS"),
    ("PostgreSQL", "Postgres"),
    ("Machine Learning", "ML"),
    ("Kubernetes", "K8s"),
    ("Microsoft Excel", "MS Excel"),
    ("Oral Communication", "Communication Skills"),
    ("Problem Solving", "Problem Solving Skills"),
    ("Amazon Web Services", "AWS"),
    ("Structured Query Language", "SQL"),
]
SAME_BUT_ONLY_A_PERSON_WOULD_KNOW = [
    ("version control", "Git"),
    ("containerization", "Docker"),
    ("spreadsheets", "Excel"),
    ("relational databases", "MySQL"),
    ("cloud computing", "AWS"),
    ("source control", "GitHub"),
    ("statistical analysis", "Statistics"),
]
DIFFERENT = [
    ("System Administrator", "Network Administration"),
    ("operational and technical security controls", "Network Security"),
    ("Linux", "Windows"),
    ("Kubernetes", "Docker"),
    ("JavaScript", "Java"),
    ("C#", "C"),
    ("Customer Service", "Python"),
    ("Attention to Detail", "SQL"),
    ("Oracle", "MySQL"),
    ("Tableau", "Excel"),
    ("Project management", "Risk / Client Management"),
    ("Agile product management", "SAFe - Agile Craft"),
    ("Stakeholder engagement", "Selenium"),
    ("Cybersecurity", "Machine learning"),
    ("Accounting", "Hibernate"),
    ("Spanish", "Python"),
    ("Civil engineering", "Software Testing / Quality Assurance"),
    ("Contract negotiation", "JSP"),
]


def resume(*skills: str, **fields) -> ResumeProfile:
    return ResumeProfile(skills=list(skills), **fields)


def job(*required: str, **fields) -> JobRequirements:
    return JobRequirements(required_skills=list(required), **fields)


def statuses(result: Match) -> dict[str, str]:
    return {check.requirement: check.status for check in result.checks}


class SameSkillTests(unittest.TestCase):
    def test_the_same_name_written_differently(self) -> None:
        for required, has in [("Python", "python"), ("Node.js", "node js"), ("Naive Bayes", "Naïve Bayes"), ("CI/CD", "ci cd")]:
            self.assertEqual(same_skill(required, has), "same name", (required, has))

    def test_filler_words_and_plurals_do_not_matter(self) -> None:
        for required, has in [
            ("Problem Solving", "Problem solving skills"),
            ("Databases", "database"),
            ("Python", "Knowledge of Python"),
            ("Communication", "Excellent communication skills"),
        ]:
            self.assertEqual(same_skill(required, has), "same name", (required, has))

    def test_a_known_other_name(self) -> None:
        for required, has in [("JavaScript", "JS"), ("TypeScript", "TS"), ("Kubernetes", "K8s"), ("PostgreSQL", "Postgres"),
                              ("Microsoft Excel", "MS Excel"), ("Node.js", "NodeJS")]:
            self.assertEqual(same_skill(required, has), "same name", (required, has))
            self.assertEqual(same_skill(has, required), "same name", (has, required))

    def test_js_is_javascript_but_not_node_js(self) -> None:
        self.assertEqual(same_skill("JavaScript", "JS"), "same name")
        self.assertIsNone(same_skill("Node.js", "JS"))
        self.assertIsNone(same_skill("JavaScript", "Node.js"))

    def test_a_more_specific_resume_skill_meets_a_general_requirement(self) -> None:
        self.assertEqual(same_skill("Python", "Python programming"), "more specific")
        self.assertEqual(same_skill("Management", "Project management"), "more specific")

    def test_a_resume_skill_can_be_part_of_a_longer_requirement(self) -> None:
        self.assertEqual(same_skill("SQL databases", "SQL"), "part of the requirement")
        self.assertEqual(same_skill("Oral Communication", "Communication Skills"), "part of the requirement")

    def test_a_general_word_alone_does_not_meet_a_longer_requirement(self) -> None:
        for required, has in [
            ("Project management", "Management"),
            ("IT equipment and software applications", "IT"),
            ("Network Security", "Security"),
            ("Data analysis", "Data"),
            ("Customer Service", "Services"),
        ]:
            self.assertIsNone(same_skill(required, has), (required, has))

    def test_initials(self) -> None:
        for required, has in [("Machine Learning", "ML"), ("Amazon Web Services", "AWS"), ("SQL", "Structured Query Language")]:
            self.assertEqual(same_skill(required, has), "abbreviation", (required, has))

    def test_only_whole_words_count(self) -> None:
        for required, has in [("JavaScript", "Java"), ("Java", "JavaScript"), ("C++", "C"), ("C#", "C"), ("R", "React")]:
            self.assertIsNone(same_skill(required, has), (required, has))

    def test_nothing_meets_or_is_met_by_an_empty_name(self) -> None:
        for required, has in [("", "Python"), ("Python", ""), ("skills", "Python"), ("Python", "and the")]:
            self.assertIsNone(same_skill(required, has), (required, has))

    def test_known_pairs_that_are_the_same(self) -> None:
        for required, has in SAME_BY_CODE:
            self.assertIsNotNone(same_skill(required, has), (required, has))

    def test_known_pairs_that_are_different_are_never_matched(self) -> None:
        for required, has in DIFFERENT:
            self.assertIsNone(same_skill(required, has), (required, has))

    def test_pairs_only_a_person_would_know_are_not_guessed_by_code(self) -> None:
        # "Git" is version control, but nothing in the two names says so. Code leaves these alone.
        for required, has in SAME_BUT_ONLY_A_PERSON_WOULD_KNOW:
            self.assertIsNone(same_skill(required, has), (required, has))


class SkillMatchTests(unittest.TestCase):
    def test_score_is_the_share_of_requirements_met(self) -> None:
        result = match(resume("Python programming", "SQL", "Git"), job("Python", "SQL databases", "Linux", "Docker"))
        self.assertEqual(result.score, 50.0)
        self.assertEqual(result.missing, ["Linux", "Docker"])

    def test_missing_items_are_in_the_postings_wording_and_order(self) -> None:
        result = match(resume("python"), job("Attention to Detail", "Python", "Oral Communication"))
        self.assertEqual(result.missing, ["Attention to Detail", "Oral Communication"])

    def test_everything_met(self) -> None:
        result = match(resume("Python", "SQL"), job("Python", "SQL"))
        self.assertEqual((result.score, result.missing), (100.0, []))

    def test_nothing_met(self) -> None:
        result = match(resume("Photoshop"), job("Python", "SQL"))
        self.assertEqual((result.score, result.missing), (0.0, ["Python", "SQL"]))

    def test_an_empty_resume_meets_nothing(self) -> None:
        self.assertEqual(match(ResumeProfile(), job("Python", "SQL")).score, 0.0)

    def test_the_score_is_rounded_to_one_decimal(self) -> None:
        self.assertEqual(match(resume("a1"), job("a1", "b2", "c3")).score, 33.3)

    def test_each_check_records_what_on_the_resume_met_it(self) -> None:
        result = match(resume("Git", "Python programming"), job("Python", "Linux"))
        python, linux = result.checks
        self.assertEqual((python.kind, python.status, python.evidence, python.how), ("skill", "met", "Python programming", "more specific"))
        self.assertEqual((linux.status, linux.evidence), ("missing", None))

    def test_the_strongest_match_is_the_evidence(self) -> None:
        # "JS" must not be credited for Node.js when the resume also lists Node.js itself.
        result = match(resume("JS", "SQL things", "Node.js", "SQL"), job("node js", "SQL"))
        self.assertEqual([check.evidence for check in result.checks], ["Node.js", "SQL"])

    def test_a_skill_the_resume_only_gives_a_duration_for_counts(self) -> None:
        profile = ResumeProfile(skill_experience=[SkillExperience(skill="Oracle", duration="6 months")])
        self.assertEqual(match(profile, job("Oracle")).score, 100.0)

    def test_a_certification_listed_as_a_required_skill_is_found_under_certifications(self) -> None:
        self.assertEqual(match(resume(certifications=["PMP"]), job("PMP")).score, 100.0)

    def test_preferred_skills_are_listed_but_not_scored(self) -> None:
        result = match(resume("Python"), job("Python", preferred_skills=["Docker", "python"]))
        self.assertEqual((result.score, result.missing, result.missing_preferred), (100.0, [], ["Docker"]))


class NoRequirementsTests(unittest.TestCase):
    def test_a_posting_with_nothing_to_check_has_no_score(self) -> None:
        # It used to score 100%, which read as a perfect match for a posting that failed to extract.
        result = match(resume("Python"), JobRequirements())
        self.assertIsNone(result.score)
        self.assertEqual((result.missing, result.checks), ([], []))

    def test_only_preferred_skills_is_still_nothing_to_score(self) -> None:
        self.assertIsNone(match(resume("Python"), JobRequirements(preferred_skills=["Docker"])).score)

    def test_only_requirements_the_resume_is_silent_on_is_still_no_score(self) -> None:
        result = match(resume("Python"), JobRequirements(work_authorization="U.S. Citizen"))
        self.assertIsNone(result.score)
        self.assertEqual(result.unverified, ["U.S. Citizen"])


class CertificationAndLanguageTests(unittest.TestCase):
    def test_a_required_certification_is_checked(self) -> None:
        posting = job("Python", certifications=["CompTIA Security+", "PMP"])
        result = match(resume("Python", certifications=["Comptia Security+"]), posting)
        self.assertEqual(statuses(result), {"Python": "met", "CompTIA Security+": "met", "PMP": "missing"})
        self.assertEqual((result.score, result.missing), (66.7, ["PMP"]))
        self.assertEqual(result.checks[1].kind, "certification")

    def test_a_required_language_is_checked(self) -> None:
        result = match(resume(languages=["English", "Spanish"]), JobRequirements(languages=["Spanish", "French"]))
        self.assertEqual(statuses(result), {"Spanish": "met", "French": "missing"})
        self.assertEqual(result.checks[0].kind, "language")


class EducationTests(unittest.TestCase):
    def test_levels_named_in_words(self) -> None:
        for text, level in [
            ("high school diploma or GED", 1),
            ("Associate's degree in nursing", 1),
            ("A 4-year course of study leading to a bachelor's degree with a major in any field", 2),
            ("master's or equivalent graduate degree", 3),
            ("Successful completion of a Ph.D. or equivalent doctoral degree", 4),
            ("At least 24 semester hours in accounting", None),
        ]:
            self.assertEqual(education_level(text), level, text)

    def test_abbreviations_only_count_when_asked_for(self) -> None:
        for degree, level in [("B.E", 2), ("BE Electronics", 2), ("B.Tech", 2), ("BSc", 2), ("M.C.A.", 3), ("MBA", 3),
                              ("ME(computers)", 3), ("Ph.D.", 4), ("S.S.C.", 0), ("H.S.C", 0), ("Commerce", None)]:
            self.assertEqual(education_level(degree, abbreviations=True), level, degree)
        # In a sentence, "BE" and "MA" are ordinary words.
        self.assertIsNone(education_level("The education MUST BE from an accredited school"))
        self.assertIsNone(education_level("MA is not a degree here"))

    def test_a_degree_at_or_above_the_bar_meets_it(self) -> None:
        posting = JobRequirements(education=["bachelor's degree in any field"])
        for degree in ("B.E", "Bachelor of Science", "M.C.A.", "Ph.D."):
            result = match(ResumeProfile(education=[Education(degree=degree)]), posting)
            self.assertEqual((result.checks[0].status, result.checks[0].evidence), ("met", degree), degree)

    def test_a_degree_below_the_bar_is_missing(self) -> None:
        result = match(ResumeProfile(education=[Education(degree="Diploma")]), JobRequirements(education=["master's degree"]))
        check = result.checks[0]
        self.assertEqual((check.kind, check.status, check.evidence), ("education", "missing", "Diploma"))
        self.assertEqual(result.missing, ["master's degree"])
        self.assertIn("master's degree", check.how)

    def test_the_highest_degree_on_the_resume_is_the_one_compared(self) -> None:
        profile = ResumeProfile(education=[Education(degree="S.S.C."), Education(degree="M.Tech"), Education(degree="B.E")])
        result = match(profile, JobRequirements(education=["master's degree"]))
        self.assertEqual((result.checks[0].status, result.checks[0].evidence), ("met", "M.Tech"))

    def test_several_education_entries_are_alternatives(self) -> None:
        # "a bachelor's degree, OR 24 semester hours, OR a master's degree": the lowest named level is the bar.
        posting = JobRequirements(education=["a master's degree", "a bachelor's degree with a major in any field", "24 semester hours"])
        result = match(ResumeProfile(education=[Education(degree="B.Com")]), posting)
        self.assertEqual(len(result.checks), 1)
        self.assertEqual(result.checks[0].status, "met")

    def test_no_education_on_the_resume_is_missing(self) -> None:
        result = match(resume("Python"), JobRequirements(education=["bachelor's degree"]))
        self.assertEqual(result.checks[0].status, "missing")

    def test_an_unreadable_side_is_unverified_rather_than_guessed(self) -> None:
        no_level_in_posting = match(ResumeProfile(education=[Education(degree="B.E")]), JobRequirements(education=["24 semester hours in accounting"]))
        no_level_on_resume = match(ResumeProfile(education=[Education(institution="Harvard")]), JobRequirements(education=["bachelor's degree"]))
        self.assertEqual(no_level_in_posting.checks[0].status, "unverified")
        self.assertEqual(no_level_on_resume.checks[0].status, "unverified")
        self.assertIsNone(no_level_in_posting.score)


class DurationTests(unittest.TestCase):
    def test_reads_lengths_of_time_as_months(self) -> None:
        for text, expected in [
            ("one year", 12), ("two (2) full years", 24), ("52 weeks", 12), ("18 months", 18), ("2 Years 7 Months", 31),
            ("9yrs", 108), ("1.5 years", 18), ("5+ years", 60), ("24 months", 24),
        ]:
            self.assertEqual(months(text), expected, text)

    def test_unreadable_amounts_give_none(self) -> None:
        for text in (None, "", "soon", "Less than 1 year months", "several years"):
            self.assertIsNone(months(text), text)


class ExperienceTests(unittest.TestCase):
    POSTING = JobRequirements(min_experience="one year")

    def test_a_stated_total_at_or_above_the_minimum_meets_it(self) -> None:
        for stated in ("1 year", "2 years", "18 months", "5+ years"):
            check = match(ResumeProfile(total_experience=stated), self.POSTING).checks[0]
            self.assertEqual((check.kind, check.status, check.evidence), ("experience", "met", stated), stated)

    def test_a_stated_total_below_the_minimum_is_missing(self) -> None:
        result = match(ResumeProfile(total_experience="6 months"), self.POSTING)
        self.assertEqual((result.checks[0].status, result.missing, result.score), ("missing", ["one year"], 0.0))

    def test_a_long_enough_time_on_one_skill_shows_the_minimum_is_met(self) -> None:
        profile = ResumeProfile(skill_experience=[SkillExperience(skill="SQL", duration="6 months"), SkillExperience(skill="Testing", duration="63 months")])
        check = match(profile, self.POSTING).checks[-1]
        self.assertEqual((check.status, check.evidence), ("met", "Testing: 63 months"))

    def test_short_times_on_skills_do_not_show_it_is_missing(self) -> None:
        # Six months of SQL says nothing about how long the person has worked in total.
        profile = ResumeProfile(skill_experience=[SkillExperience(skill="SQL", duration="6 months"), SkillExperience(skill="AWS", duration="Less than 1 year months")])
        result = match(profile, self.POSTING)
        self.assertEqual(result.checks[-1].status, "unverified")
        self.assertEqual(result.unverified, ["one year"])

    def test_a_resume_that_says_nothing_is_unverified(self) -> None:
        self.assertEqual(match(resume("Python"), self.POSTING).checks[0].status, "unverified")

    def test_an_unreadable_minimum_is_unverified(self) -> None:
        result = match(ResumeProfile(total_experience="2 years"), JobRequirements(min_experience="substantial experience"))
        self.assertEqual(result.checks[0].status, "unverified")


class WorkAuthorizationTests(unittest.TestCase):
    def test_the_same_status_written_differently_meets_it(self) -> None:
        for stated in ("U.S. Citizen", "US citizen", "US Citizens"):
            check = match(ResumeProfile(work_authorization=stated), JobRequirements(work_authorization="U.S. Citizen")).checks[0]
            self.assertEqual((check.kind, check.status, check.evidence), ("work_authorization", "met", stated), stated)

    def test_one_of_two_accepted_statuses_meets_it(self) -> None:
        posting = JobRequirements(work_authorization="U.S. Citizen or U.S. National")
        self.assertEqual(match(ResumeProfile(work_authorization="US citizen"), posting).checks[0].status, "met")

    def test_a_different_status_is_missing(self) -> None:
        result = match(ResumeProfile(work_authorization="Indian citizen"), JobRequirements(work_authorization="U.S. Citizen"))
        self.assertEqual((result.checks[0].status, result.checks[0].evidence, result.missing), ("missing", "Indian citizen", ["U.S. Citizen"]))

    def test_a_resume_that_does_not_say_is_unverified_and_not_penalised(self) -> None:
        result = match(resume("Python"), job("Python", work_authorization="U.S. Citizen"))
        self.assertEqual((result.score, result.missing, result.unverified), (100.0, [], ["U.S. Citizen"]))


class WholePostingTests(unittest.TestCase):
    def test_every_kind_of_requirement_is_checked_and_scored_together(self) -> None:
        profile = ResumeProfile(
            skills=["Python", "SQL"],
            certifications=["CompTIA Security+"],
            languages=["English"],
            education=[Education(degree="B.S. in Computer Science")],
            total_experience="6 months",
        )
        posting = JobRequirements(
            required_skills=["Python", "Linux"],
            certifications=["CompTIA Security+"],
            languages=["Spanish"],
            education=["bachelor's degree"],
            min_experience="one year",
            work_authorization="U.S. Citizen",
        )
        result = match(profile, posting)
        self.assertEqual(
            [(check.kind, check.status) for check in result.checks],
            [("skill", "met"), ("skill", "missing"), ("certification", "met"), ("language", "missing"),
             ("education", "met"), ("experience", "missing"), ("work_authorization", "unverified")],
        )
        # Three of the six that could be judged are met; citizenship is left out of the score.
        self.assertEqual(result.score, 50.0)
        self.assertEqual(result.missing, ["Linux", "Spanish", "one year"])
        self.assertEqual(result.unverified, ["U.S. Citizen"])

    def test_the_result_keeps_the_agreed_shape(self) -> None:
        # Other groups read `score` and `missing` (the week-1 interface contract).
        result = match(resume("Python"), job("Python", "Linux"))
        self.assertIsInstance(result.score, float)
        self.assertEqual(result.missing, ["Linux"])
        self.assertEqual(Match.model_validate_json(result.model_dump_json()), result)


class ModelSuggestionTests(unittest.TestCase):
    """The model's suggestions, with the model replaced by a stand-in. No model calls."""

    def run_with(self, pairs: list[tuple[str, str | None]], profile: ResumeProfile, posting: JobRequirements) -> tuple[Match, mock.Mock]:
        answer = module._EqualsList(pairs=[module._Equals(required=required, resume_skill=skill) for required, skill in pairs])
        with mock.patch.object(module, "find_equal_skills", return_value=answer) as stand_in:
            return match(profile, posting, use_llm=True, m=object()), stand_in

    def test_a_suggestion_is_reported_as_possible_and_never_counted(self) -> None:
        result, _ = self.run_with([("Version control", "Git")], resume("Python", "Git"), job("Python", "Version control", "Linux"))
        self.assertEqual(statuses(result), {"Python": "met", "Version control": "possible", "Linux": "missing"})
        self.assertEqual((result.possible, result.missing), (["Version control"], ["Linux"]))
        # One of three met, whatever the model says about the second.
        self.assertEqual(result.score, 33.3)
        check = result.checks[1]
        self.assertEqual((check.evidence, check.how), ("Git", "suggested by the model"))

    def test_the_score_is_the_same_with_or_without_the_model(self) -> None:
        profile, posting = resume("Git", "Docker"), job("Version control", "Containerization", "Linux")
        with_model, _ = self.run_with([("Version control", "Git"), ("Containerization", "Docker")], profile, posting)
        self.assertEqual(with_model.score, match(profile, posting).score)
        self.assertEqual(with_model.possible, ["Version control", "Containerization"])

    def test_a_skill_that_is_not_on_the_resume_is_ignored(self) -> None:
        result, _ = self.run_with([("Linux", "Ubuntu")], resume("Python"), job("Linux"))
        self.assertEqual((result.checks[0].status, result.possible), ("missing", []))

    def test_a_requirement_that_was_not_asked_about_is_ignored(self) -> None:
        result, _ = self.run_with([("Kubernetes", "Git"), ("Linux", None)], resume("Git"), job("Linux"))
        self.assertEqual((result.checks[0].status, result.possible), ("missing", []))

    def test_the_model_is_only_shown_what_code_could_not_match(self) -> None:
        _, stand_in = self.run_with([], resume("Python", "Git"), job("Python", "Version control", certifications=["PMP"]))
        self.assertEqual(stand_in.call_args.kwargs["required_skills"], ["Version control"])
        self.assertEqual(stand_in.call_args.kwargs["resume_skills"], ["Python", "Git"])

    def test_the_model_is_not_called_when_there_is_nothing_to_ask(self) -> None:
        for profile, posting in [(resume("Python"), job("Python")), (ResumeProfile(), job("Python")), (resume("Python"), JobRequirements())]:
            _, stand_in = self.run_with([("Python", "Python")], profile, posting)
            stand_in.assert_not_called()

    def test_the_model_is_not_called_unless_asked_for(self) -> None:
        with mock.patch.object(module, "find_equal_skills") as stand_in:
            match(resume("Git"), job("Version control"))
            stand_in.assert_not_called()

    def test_known_different_pairs_are_never_counted_even_if_the_model_names_them(self) -> None:
        for required, has in DIFFERENT:
            result, _ = self.run_with([(required, has)], resume(has), job(required))
            self.assertEqual(result.score, 0.0, (required, has))
            self.assertEqual(result.checks[0].status, "possible", (required, has))


class DescribeTests(unittest.TestCase):
    def test_lists_the_score_and_each_missing_item(self) -> None:
        text = describe(match(resume("Python"), job("Python", "Linux", "Docker", work_authorization="U.S. Citizen", preferred_skills=["Rust"])))
        self.assertEqual(
            text.splitlines(),
            [
                "Match score: 33.3% (1 of 3 requirements met)",
                "Missing: Linux",
                "Missing: Docker",
                "Not stated on the resume: U.S. Citizen",
                "Missing (preferred, not scored): Rust",
            ],
        )

    def test_says_so_when_there_is_no_score(self) -> None:
        self.assertIn("Match score: none", describe(match(resume("Python"), JobRequirements())))

    def test_shows_a_suggestion_with_the_resume_skill_it_names(self) -> None:
        result = Match(score=0.0, possible=["Version control"], checks=[
            module.Check(kind="skill", requirement="Version control", status="possible", evidence="Git", how="suggested by the model"),
        ])
        self.assertIn('Possible: Version control (the model suggests the resume\'s "Git"; not counted)', describe(result))


class CommandLineTests(unittest.TestCase):
    def run_main(self, *args: str) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(list(args))
        return code, out.getvalue()

    def test_the_example_prints_a_score_and_a_missing_list_without_the_model(self) -> None:
        code, text = self.run_main()
        self.assertEqual(code, 0)
        lines = text.splitlines()
        self.assertEqual(lines[0], "Match score: 75.0% (6 of 8 requirements met)")
        self.assertIn("Missing: Linux", lines)
        self.assertIn("Missing: Version control", lines)
        self.assertIn("Not stated on the resume: U.S. Citizen", lines)

    def test_evidence_shows_what_met_each_requirement(self) -> None:
        _, text = self.run_main("--evidence")
        self.assertIn("Met: JavaScript <- JS (same name)", text)
        self.assertIn("Met: node js <- Node.js (same name)", text)

    def test_a_resume_index_without_a_posting_index_is_an_error(self) -> None:
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            main(["--resume-index", "1"])


@unittest.skipUnless(RUN_LLM_TESTS, "set RUN_LLM_TESTS=1 to call the model")
class ModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from mellea import start_session

        cls.session = start_session()

    def test_the_model_can_only_add_possible_items_never_met_ones(self) -> None:
        profile = resume("Git", "Network Security", "Risk / Client Management", "Windows")
        posting = job("Version control", "operational and technical security controls", "Project management", "Linux")
        plain = match(profile, posting)
        with_model = match(profile, posting, use_llm=True, m=self.session)
        self.assertEqual(with_model.score, plain.score)
        self.assertEqual(with_model.score, 0.0)
        self.assertEqual(sorted(with_model.missing + with_model.possible), sorted(plain.missing))

    def test_every_suggestion_names_a_skill_that_is_on_the_resume(self) -> None:
        profile = resume("Git", "Docker", "Excel", "MySQL")
        result = match(profile, job("Version control", "Containerization", "Spreadsheets", "Relational databases"), use_llm=True, m=self.session)
        for check in result.checks:
            if check.status == "possible":
                self.assertIn(check.evidence, profile.skills)


if __name__ == "__main__":
    unittest.main()

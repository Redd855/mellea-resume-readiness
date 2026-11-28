from analyzer.schemas import ResumeSuggestion
from analyzer.suggest import ground_suggestions


def test_valid_suggestion():
    posting = "Experience developing REST APIs using Python."

    suggestion = ResumeSuggestion(
        missing_skill="Python",
        bullet="Developed REST APIs using Python.",
        posting_reference=posting
    )

    result = ground_suggestions(
        [suggestion], ["Python"], posting
    )

    assert len(result) == 1


def test_invalid_reference():
    posting = "Experience developing REST APIs using Python."

    suggestion = ResumeSuggestion(
        missing_skill="Python",
        bullet="Developed applications using Python.",
        posting_reference="Experience using Python and AWS."
    )

    result = ground_suggestions(
        [suggestion], ["Python"], posting
    )

    assert len(result) == 0


def test_unrelated_skill():
    posting = "Experience using Python and Java."

    suggestion = ResumeSuggestion(
        missing_skill="Java",
        bullet="Developed applications using Java.",
        posting_reference=posting
    )

    result = ground_suggestions(
        [suggestion], ["Python"], posting
    )

    assert len(result) == 0


def test_duplicate_suggestions():
    posting = "Experience developing applications using Python."

    suggestion = ResumeSuggestion(
        missing_skill="Python",
        bullet="Developed applications using Python.",
        posting_reference=posting
    )

    result = ground_suggestions(
        [suggestion, suggestion], ["Python"], posting
    )

    assert len(result) == 1


def test_max_suggestions():
    posting = "Experience developing applications using Python."

    suggestions = [
        ResumeSuggestion(
            missing_skill="Python",
            bullet=f"Developed Python application {i}.",
            posting_reference=posting
        )
        for i in range(6)
    ]

    result = ground_suggestions(
        suggestions, ["Python"], posting
    )

    assert len(result) == 5
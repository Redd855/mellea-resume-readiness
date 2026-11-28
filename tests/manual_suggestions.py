import json

from analyzer.extract_resume import extract_resume
from analyzer.extract_posting import extract_requirements
from analyzer.match import match
from analyzer.suggest import generate_suggestions
from analyzer.grounding import is_grounded
from analyzer.posting_layout import posting_text


with open("data/postings_information-technology_miami-fl.json",
          encoding="utf-8") as file:
    postings = json.load(file)["postings"]

with open("data/resumes.json", encoding="utf-8") as file:
    resumes = json.load(file)["resumes"]


posting = postings[0]
resume_text = resumes[1]["resume"]

print("Job title:", posting["title"])
print("Resume category:", resumes[1]["category"])

print("\nExtracting resume...")
resume = extract_resume(resume_text)

print("\nExtracting job requirements...")
job = extract_requirements(posting)

print("\nMatching skills...")
result = match(resume, job)

print("Match score:", result.score)
print("Missing skills:", result.missing)

print("\nGenerating suggestions...")
suggestions = generate_suggestions(posting, result)

text = posting_text(posting)

for i, suggestion in enumerate(suggestions, 1):
    print(f"\nSuggestion {i}")
    print("Missing skill:", suggestion.missing_skill)
    print("Resume bullet:", suggestion.bullet)
    print("Posting reference:", suggestion.posting_reference)
    print("Grounded:", is_grounded(suggestion.posting_reference, text))

assert result.missing, "Choose a posting and resume with missing skills."
assert 3 <= len(suggestions) <= 5

for suggestion in suggestions:
    assert suggestion.missing_skill in result.missing
    assert is_grounded(suggestion.posting_reference, text)

print("\nAll integration checks passed.")
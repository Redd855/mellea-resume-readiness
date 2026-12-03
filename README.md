# mellea-resume-readiness

FIU Student Mellea Project: Resume Skills-Gap Analyzer

Compare a resume against a real job posting and see exactly which skills are missing — plus suggestions to close the gap. Built with Mellea so every "(missing) skill" is grounded in the actual postings, never made up.

## Setup

### Prerequisites
- **Python 3.11+**. uv can install it for you if you don't have it.
- **[uv](https://docs.astral.sh/uv/)**, the Python package and environment manager:
  ```bash
  # macOS / Linux
  curl -LsSf https://astral.sh/uv/install.sh | sh
  # Windows (PowerShell)
  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
  ```
- **An LLM backend**: [Ollama](https://ollama.com) running an IBM Granite model locally, or a hosted Granite endpoint.

### Install
```bash
git clone https://github.com/swith004/mellea-resume-readiness.git   # or your fork
cd mellea-resume-readiness
uv sync          # creates .venv with Python 3.11 and installs Mellea from uv.lock
```

### Verify
```bash
uv run main.py
# -> mellea-resume-readiness is set up. Mellea version: 0.8.0
```

### Backend (Ollama + Granite)
```bash
ollama pull granite4.2:3b     # default model used by mellea.start_session()
ollama serve                  # if Ollama isn't already running
```

### Day-to-day
- Run anything inside the environment with `uv run <command>`, or activate it with `source .venv/bin/activate` (Windows: `.venv\Scripts\activate`).
- Add a dependency with `uv add <package>`. This updates `pyproject.toml` and `uv.lock`, so commit both.
- No uv? Plain pip works too: `python3.11 -m venv .venv && source .venv/bin/activate && pip install mellea`.


## Test data: real job postings

`data/` holds real postings pulled from the [USAJOBS Search API](https://developer.usajobs.gov/), saved as JSON. The included file, `data/postings_information-technology_miami-fl.json`, has 20 postings for the keyword "information technology" in Miami, FL. Each file records the query, when it was fetched, and a list of postings with `title`, `organization`, `locations`, `salary`, `summary`, `duties`, `qualifications`, `url`, and so on.

### Re-running the fetch
1. Request a free API key at <https://developer.usajobs.gov/apirequest/>.
2. Add the key and the email you registered with to `.env` (this file is gitignored):
   ```
   USAJOBS_API_KEY=your-key
   USAJOBS_EMAIL=you@example.com
   ```
3. Run the fetch. It asks for a keyword and a location:
   ```
   $ uv run scripts/fetch_postings.py
   Keyword: cybersecurity
   Location: Miami, FL
   Saved 20 postings (20 available) to data/postings_cybersecurity_miami-fl.json
   ```
   You can also pass them as options to skip the prompts. Both options are required when the script isn't run from a terminal (for example, from another script):
   ```bash
   uv run scripts/fetch_postings.py --keyword "cybersecurity" --location "Orlando, FL"
   ```
   The output goes to `data/postings_<keyword>_<location>.json`, overwriting any earlier fetch of the same query. Run `--help` to see all options.

> **Tip:** USAJOBS only lists federal jobs, and federal job titles rarely say "software developer". That keyword returned just 1 posting in Miami, while "information technology" returned 188, and the top 20 are almost all tech roles. That's the search used for the included file.

## Test data: sample resumes

`scripts/fetch_resumes.py` downloads the [Resume Dataset](https://huggingface.co/datasets/Sachinkelenjaguri/Resume_dataset) from Hugging Face and saves it as JSON. The included file, `data/resumes.json`, has 962 resumes across 25 job categories (only 166 are unique, the source repeats the rest). It records the source, when it was fetched, and a list of resumes with `category` and `resume` (the full text).

### Re-running the fetch
No API key is needed:
```bash
uv run scripts/fetch_resumes.py
```
The output goes to `data/resumes.json`, overwriting any earlier fetch.

### Browsing and loading the resumes
`scripts/load_resumes.py` reads `data/resumes.json` and prints the resumes. With no arguments it lists all 962 resumes, duplicates included, one line each: `#<index>  [<category>]  <char count>  <first 60 chars>...`, then a summary line.
```bash
uv run scripts/load_resumes.py # lists every resume
uv run scripts/load_resumes.py --category "Data Science" --unique --limit 5
uv run scripts/load_resumes.py --search "tensorflow" --full --limit 1
uv run scripts/load_resumes.py --index 12 --full
```

The flags are optional and can be combined. A resume must match all of them to be shown.

| Flag | What it does |
| --- | --- |
| `--category NAME` | Only resumes in this category (case-insensitive). An unknown name prints the valid categories with counts and exits with status 2. |
| `--search TEXT` | Only resumes whose text contains `TEXT` (case-insensitive). |
| `--unique` | Drop duplicate resume texts, keeping the first. |
| `--limit N` | Show at most `N` resumes. |
| `--index I` | Show only resume `#I`. Indexes start at 0 and always refer to the position in the file, whatever other filters are used. |
| `--full` | Print the complete resume text (with a header line) instead of the one-line summary. |
| `--max-chars N` | With `--full`, cut each resume off after `N` characters and note how many were left out. Default `0` means no limit. |
| `--list-categories` | Print each category and its resume count, then exit. |


## Group 10: schemas, matching, and baseline

**Authors:** Andres Zubizarreta, Carmen Cura, and Sergio Zubizarreta.

Group 10 built the part of the analyzer that turns raw text into typed data, compares the two, and measures how reliable the result is. Each assigned issue has its own pull request and its own section in this README.

| Issue | What it adds | Pull request | README section |
| --- | --- | --- | --- |
| [#10](https://github.com/swith004/mellea-resume-readiness/issues/10) | `ResumeProfile`: a resume as typed data | [#18](https://github.com/swith004/mellea-resume-readiness/pull/18) | [Resume extraction](#resume-extraction-resumeprofile) |
| [#9](https://github.com/swith004/mellea-resume-readiness/issues/9) | `JobRequirements`: a job posting as typed data | [#19](https://github.com/swith004/mellea-resume-readiness/pull/19) | [Posting extraction](#posting-extraction-jobrequirements) |
| [#13](https://github.com/swith004/mellea-resume-readiness/issues/13) | `match()`: a score and the list of what is missing | [#20](https://github.com/swith004/mellea-resume-readiness/pull/20) | [Match score](#match-score-match) |
| [#16](https://github.com/swith004/mellea-resume-readiness/issues/16) | Baseline vs Mellea: how often each invents requirements | [#22](https://github.com/swith004/mellea-resume-readiness/pull/22) | [Baseline vs Mellea](#baseline-vs-mellea-how-often-each-invents-requirements) |

The pull requests are stacked: each one builds on the one before it, so they merge in the order #18, #19, #20, #22.

### Reproducing our work from a fresh clone

Until the pull requests are merged, all four issues are together on the `main` branch of our fork (and on `issue-16-baseline`). After they are merged, clone this repository instead:
```bash
git clone https://github.com/andreszubi/mellea-resume-readiness.git
cd mellea-resume-readiness
uv sync                        # installs everything from uv.lock (see Setup above for uv itself)
ollama pull granite4.2:3b      # the model; only the commands marked "needs Ollama" use it
```

Run the tests. These do not call the model, so they pass without Ollama:
```bash
uv run python -m unittest discover -s tests -t .
# -> Ran 315 tests ... OK (skipped=34)
```

Run each issue's acceptance check:
```bash
# Issue #10: a sample resume comes back as a fully populated ResumeProfile (needs Ollama)
uv run python -m analyzer.extract_resume --file tests/fixtures/sample_resume.txt
# -> prints the profile as JSON, then: Fully populated: 8 skills, 2 jobs, 2 education entries, 1 projects, 2 certifications

# Issue #9: a sample posting comes back as fully populated JobRequirements (needs Ollama)
uv run python -m analyzer.extract_posting --file tests/fixtures/sample_posting.json
# -> prints the requirements as JSON, then: Fully populated: 4 required skills, 0 preferred skills, 3 qualifications, 0 certifications

# Issue #13: one resume and one posting give a score and a missing list (no model needed)
uv run python -m analyzer.match
# -> Match score: 75.0% (6 of 8 requirements met)
# -> Missing: Version control
# -> Missing: Linux
# -> Not stated on the resume: U.S. Citizen

# Issue #16: the hallucination rates, counted again from the saved answers (no model needed)
uv run python -m scripts.compare_hallucination --recount
# -> | Baseline (one plain prompt) | 761 | 303 | 354 | 104 | 13.7% | 60.2% |
# -> | Mellea (as shipped) | 707 | 671 | 36 | 0 | 0.0% | 5.1% |
```

The 34 skipped tests are the ones that call the model. To run them too, with Ollama running:
```bash
RUN_LLM_TESTS=1 uv run python -m unittest discover -s tests -t .
# -> Ran 315 tests ... OK
```

## Resume extraction: `ResumeProfile`

`analyzer/` turns raw resume text into typed data.

### The data classes
`analyzer/schemas.py` holds the data classes and nothing else, so any group can import them and build test objects by hand:
```python
from analyzer import Education, Experience, ResumeProfile

profile = ResumeProfile(
    skills=["Python", "SQL"],
    experience=[Experience(title="Intern", organization="Acme")],
    education=[Education(degree="B.S.", field_of_study="Computer Science")],
)
```

| `ResumeProfile` field | Type | What it holds |
| --- | --- | --- |
| `skills` | `list[str]` | Skills, tools, and technologies, one per item |
| `skill_experience` | `list[SkillExperience]` | How long a skill has been used, where the resume says so: `skill`, `duration` |
| `experience` | `list[Experience]` | Jobs and internships: `title`, `organization`, `start`, `end`, `description` |
| `projects` | `list[Project]` | Named projects, kept apart from jobs: `name`, `description` |
| `education` | `list[Education]` | Degrees and diplomas: `degree`, `field_of_study`, `institution`, `year`, `grade` |
| `certifications` | `list[str]` | Certifications, licenses, and completed training courses |
| `achievements` | `list[str]` | Awards, honors, scholarships, and publications |
| `languages` | `list[str]` | Spoken languages (kept out of `skills`) |
| `total_experience` | `str \| None` | Total work experience, only when the resume states it (`"5 years"`) |
| `work_authorization` | `str \| None` | Citizenship, visa status, or security clearance, only when stated |

- `skills`, `experience`, and `education` are the core sections. `profile.missing_sections()` lists the core sections that came back empty, and `profile.is_fully_populated` is true when none did. Everything else is filled only when the resume has it.
- Every field inside an entry is optional and is `None` when the resume does not state it. Dates, durations, and grades are kept as written (`"May 2021"`, `"Present"`, `"24 months"`, `"3.6 GPA"`).
- Lists of plain strings are trimmed and de-duplicated ignoring case.
- Why these fields: the job postings ask for years of experience (35 of 40), certifications or licenses (25 of 40), citizenship (25 of 40), and a degree (22 of 40), so the profile records what a resume says about each.
- Left out on purpose: name, contact details, date of birth, gender, and marital status. A skills-gap check does not need them, and they should not influence it. Also left out: summary text, links, and hobbies, which no posting requirement is matched against.

### The extractor
`analyzer/extract_resume.py` holds the Mellea `@generative` functions and the `extract_resume(text) -> ResumeProfile` wrapper around them:
```python
from analyzer.extract_resume import extract_resume

profile = extract_resume(resume_text)
```
It reads the resume in focused passes (skills, work history, education, and a few stated facts), because the model mixed sections up when asked for everything at once. Three things are read directly from the text instead of being left to the model:
- Lines such as `Python - Experience - 24 months` (`analyzer/grounding.py`).
- A stated total such as `5 years of experience` (`analyzer/grounding.py`).
- Labelled employers such as `company - Acme Corp` or `Employer: Acme Corp` (`analyzer/layout.py`). Every labelled employer becomes a job, and the model describes each job from that job's own text.

When a resume does not label its employers, a second pass asks the model only for employer names and adds any the work-history pass left out.

### Nothing invented
Before a profile is returned, `ground_profile` checks it against the resume text in plain Python (`analyzer/grounding.py`), so the result does not rely on the model being honest:
- A skill, certification, job title, employer, degree, field, school, or project name must appear in the resume as whole words (ignoring case, spacing, punctuation, and accents). If the model only changed a spelling, the resume's wording is restored; otherwise the value is removed.
- Every word of a date or duration must come from the resume, and a date the resume states once cannot sit on both a school and a job.
- A description or achievement is removed when fewer than 80% of its words come from the resume.
- A value must suit its field. A spoken language must be a known one (so `Java` is not a language), an achievement must mention an award, rank, or publication, a grade must look like a grade, and work authorization must mention citizenship, a visa, or a clearance.

Everything removed is logged as a warning.

### Running it
Run from the project root. It prints the profile as JSON and exits with status 1 if a core section is empty:
```bash
uv run python -m analyzer.extract_resume --index 1                       # resume #1 in data/resumes.json
uv run python -m analyzer.extract_resume --file tests/fixtures/sample_resume.txt
```

### Tests
```bash
uv run python -m unittest discover -s tests -t .                         # no model calls
RUN_LLM_TESTS=1 uv run python -m unittest tests.test_extract_resume      # calls the model
```

### How well it does
Measured on the 166 unique resumes in `data/resumes.json`, using the employers those resumes label (`company - ...`, 372 in all) as the answer key:

| | Employers found | Resumes with every employer found |
| --- | --- | --- |
| Model alone, one work-history pass | 286 of 372 (76.9%) | 113 of 166 |
| With labelled employers read from the text | 370 of 372 (99.5%) | 164 of 166 |
| Same resumes with the labels removed | 280 of 372 (75.3%) | 108 of 166 |

The two not found in the second row are resumes whose label reads "Na" and "None". The third row is the case of a resume that does not label its employers: there the second, employers-only pass is what lifts recall from 54.8% to 75.3%. No run produced an unreadable answer.

### Known limits
The default model is small (Granite 4.2, 3B).
- On a resume that does not label its employers, about one employer in four is still missed.
- The employers-only pass adds names with no title or description. Most are real employers, but some are clients, courts, or product names that the resume mentions. A job with only an `organization` came from that pass.
- The model sometimes files a value under the wrong field (a job title as a field of study, for example).
- Stated total experience and skill durations are only read in the common layouts (`5 years of experience`, `Python - Experience - 24 months`).

The checks above stop the extractor from adding things the resume does not say; they cannot make it find everything.

## Posting extraction: `JobRequirements`

`analyzer/` also turns a job posting into typed data, built the same way as the resume extractor so the two can be compared field by field.

### The data class
`JobRequirements` lives in `analyzer/schemas.py` next to `ResumeProfile`, so any group can build one by hand:
```python
from analyzer import JobRequirements

requirements = JobRequirements(
    required_skills=["Customer Service", "Active Directory"],
    qualifications=["installing, configuring, and troubleshooting IT equipment"],
    work_authorization="U.S. Citizen",
)
```

| `JobRequirements` field | Type | What it holds | Compared with `ResumeProfile` |
| --- | --- | --- | --- |
| `required_skills` | `list[str]` | Skills, tools, and competencies the posting requires | `skills` |
| `preferred_skills` | `list[str]` | Skills the posting calls preferred, desired, or a plus | `skills` |
| `qualifications` | `list[str]` | Required experience or qualification statements, in the posting's words | `experience`, `projects` |
| `education` | `list[str]` | Required degrees or schooling | `education` |
| `certifications` | `list[str]` | Required certifications and licenses | `certifications` |
| `languages` | `list[str]` | Required spoken languages | `languages` |
| `min_experience` | `str \| None` | Minimum experience, as written (`"one year"`) | `total_experience` |
| `work_authorization` | `str \| None` | Required citizenship, visa, or clearance (`"U.S. Citizen"`) | `work_authorization` |

- `required_skills` and `qualifications` are the core sections that `missing_sections()` and `is_fully_populated` check. `preferred_skills` is not core: most USAJOBS postings mark nothing as preferred.
- A skill listed as both required and preferred is kept once, as required, so the match step does not count it twice.
- Left out on purpose: title, agency, salary, and locations. The posting dict already has them, and none of them is a requirement a resume can meet.

### The extractor
`analyzer/extract_posting.py` holds the Mellea `@generative` functions and the `extract_requirements(posting) -> JobRequirements` wrapper. It takes a posting dict from `data/postings_*.json` or plain posting text:
```python
from analyzer.extract_posting import extract_requirements

requirements = extract_requirements(posting)
```
`posting_text()` joins the posting's `summary`, `duties`, `qualifications`, `education`, and `requirements` fields, each with a label. That text is what the model reads and what every value is checked against. The model gets three focused passes: skills; qualifications, certifications, and languages; and education, which reads only the Qualifications and Education sections (asked about education with the whole posting in front of it, the model found a requirement in 1 of the 21 saved postings that state one; with its own pass it finds one in 18). Three things are read straight from the text in `analyzer/posting_layout.py`, because USAJOBS writes them the same way every time:
- Citizenship (`You must be a U.S. Citizen ...`), or a security clearance.
- Minimum experience (`one year of specialized experience ...`). Definitions such as "One year of experience refers to full-time work" are skipped.
- OPM competencies listed as `Name - definition` in the Qualifications section (`Attention to Detail - Is thorough ...`).

On the 40 saved postings, these readers find citizenship in 22, minimum experience in 29, and a competency list in 12, with no model calls.

### Nothing invented
`ground_requirements` checks the result against the posting in plain Python, reusing `analyzer/grounding.py`:
- A skill must appear in the posting as whole words; a label in front of it is trimmed, and a "skill" longer than six words is dropped.
- Certifications and languages must appear word for word (a changed spelling is restored), and a language must be a known spoken language.
- A qualification or education entry is removed when fewer than 80% of its words come from the posting. An education entry must name a degree or schooling, so the boilerplate "There is no educational substitution at this grade level" is not kept.
- Minimum experience and work authorization must come word for word from the posting.

Everything removed is logged as a warning. Pass a list to collect it as well, which is how the baseline comparison (#16) counts invented values. An entry with a reason in parentheses, such as `(a sentence, not a skill)`, was in the posting but in the wrong field; an entry with no reason was not in the posting at all:
```python
removed: list[str] = []
requirements = ground_requirements(requirements, text, removed)
```

### Running it
Run from the project root. It prints the requirements as JSON and exits with status 1 if a core section is empty:
```bash
uv run python -m analyzer.extract_posting --index 0        # posting #0 in the IT postings file
uv run python -m analyzer.extract_posting --postings data/postings_construction_miami-fl.json --index 3
uv run python -m analyzer.extract_posting --file tests/fixtures/sample_posting.json
```

### Tests
```bash
uv run python -m unittest discover -s tests -t .                  # no model calls
RUN_LLM_TESTS=1 uv run python -m unittest tests.test_extract_posting  # calls the model
```

### Known limits
- Three of the 40 saved postings (direct-hire notices) are under 1,000 characters and only link elsewhere, so they cannot come back fully populated.
- Federal postings describe skills as competencies and duties more than as tool names, so `required_skills` holds phrases such as "Customer Service" that a resume rarely repeats word for word. Matching them is left to the match step.
- The fixed-wording readers only cover USAJOBS phrasing; postings from other sources rely on the model alone.

## Match score: `match()`

`analyzer/match.py` compares a `ResumeProfile` against `JobRequirements` and returns a score and the list of requirements the resume is missing (issue #13).

```python
from analyzer.match import match

result = match(resume, job)
result.score      # 75.0
result.missing    # ['Version control', 'Linux']
```

### The result

| `Match` field | Type | Meaning |
| --- | --- | --- |
| `score` | `float \| None` | Share of the checked requirements the resume meets, 0–100. `None` when the posting has nothing the resume could be checked against. |
| `missing` | `list[str]` | Requirements the resume does not meet, in the posting's wording. |
| `possible` | `list[str]` | Requirements only the model thinks are covered (see below). Reported, never counted. |
| `unverified` | `list[str]` | Requirements the resume says nothing about, such as citizenship. Left out of the score. |
| `missing_preferred` | `list[str]` | Preferred skills not on the resume. Listed, not scored. |
| `checks` | `list[Check]` | Every requirement with its result and the evidence: `kind`, `requirement`, `status`, `evidence`, `how`. |

`score` and `missing` are the two fields agreed in the week-1 interface contract; the others add detail without changing them.

### What is checked

| Requirement | Compared with | Met when |
| --- | --- | --- |
| Each required skill | `skills`, `skill_experience`, `certifications` | A resume entry is the same skill (rules below). |
| Each certification | `certifications`, `skills` | Same rules as skills. |
| Each spoken language | `languages`, `skills` | Same rules as skills. |
| Education | `education` | The resume's highest degree is at or above the lowest level the posting names. The posting's entries are treated as alternatives, because federal postings list ways to qualify ("a bachelor's degree, OR 24 semester hours, OR ..."). |
| Minimum experience | `total_experience`, else `skill_experience` | A stated total decides it either way. Without one, the longest time given for a single skill can show the minimum is met, never that it is not. |
| Work authorization | `work_authorization` | The resume states the same status. |

When the resume does not say (no citizenship, no stated experience), the requirement is `unverified`, not `missing`: a resume that leaves something out has not failed it.

The score is requirements met divided by requirements that could be judged. A posting with no requirements has no score; it used to score 100%, which read as a perfect match for a posting that had simply failed to extract.

### How two names are compared

All of this is plain Python, so every match can be checked by hand, and `check.how` records which rule applied.

1. **Same name.** Case, punctuation, accents, plurals, and filler words are ignored (`Problem Solving` = `Problem solving skills`), and so are a few known other names (`JS` = `JavaScript`, `K8s` = `Kubernetes`, `MS Excel` = `Microsoft Excel`).
2. **More specific.** The resume entry contains the requirement as whole words (`Python` is met by `Python programming`).
3. **Part of the requirement.** The requirement contains the resume entry as whole words (`SQL databases` is met by `SQL`), unless the resume entry is only a general word: `Management` does not meet `Project management`, and `IT` does not meet `IT equipment and software applications`.
4. **Abbreviation.** One is the initials of the other (`ML` = `Machine Learning`).

Whole words only: `Java` never meets `JavaScript`, and `JS` does not meet `Node.js`.

### The model's suggestions (`use_llm=True`)

Some pairs are the same skill with nothing in the names to show it: `Git` is version control. With `use_llm=True`, the required skills that code could not match are shown to the model, which names the resume skill it thinks covers each one. Code checks only that the named skill is really on the resume. The requirement is then reported as `possible`, with the resume skill as evidence, and **is not counted in the score**.

It is not counted because the model is not reliable enough to decide a score. On 34 pairs with a known answer (16 the same skill, 18 different):

| | Same-skill pairs found (of 16) | Different pairs accepted (of 18) |
| --- | --- | --- |
| The code rules above | 9 | 0 |
| The model step as first written (counted in the score) | 9 | 2 |
| The model step now (reported as `possible`) | 2 more flagged | 2 flagged, 0 counted |

The pairs are in `tests/test_match.py`. As first written, the step also raised one real pairing of a saved posting and resume from 0% to 75%, by crediting a network security resume with "System Administrator".

### Running it

From the project root:
```bash
uv run python -m analyzer.match            # a hand-made resume and posting, no model needed
# -> Match score: 75.0% (6 of 8 requirements met)
# -> Missing: Version control
# -> Missing: Linux
# -> Not stated on the resume: U.S. Citizen

uv run python -m analyzer.match --llm      # adds the model's suggestions (needs Ollama + Granite)
# -> Match score: 75.0% (6 of 8 requirements met)
# -> Missing: Linux
# -> Possible: Version control (the model suggests the resume's "Git"; not counted)
# -> Not stated on the resume: U.S. Citizen

uv run python -m analyzer.match --evidence # also prints what on the resume met each requirement
uv run python -m analyzer.match --resume-index 656 --posting-index 0   # real data; calls the model to extract both
```

### Tests
```bash
uv run python -m unittest tests.test_match                      # no model calls
RUN_LLM_TESTS=1 uv run python -m unittest tests.test_match      # also the model's suggestions
```

### Known limits
- **Real scores are often low.** Many USAJOBS postings list soft-skill competencies ("Customer Service", "Attention to Detail") that resumes rarely name, and the score depends on what the two extractors return.
- **Every requirement counts the same.** A posting with 30 required skills and one citizenship requirement is scored almost entirely on the skills.
- **"Part of the requirement" can be generous.** A resume that lists `React` meets a requirement for `React Native`. `check.how` shows when this rule was the reason.
- **Education is compared by level only**, not by field: a bachelor's degree in any subject meets "a bachelor's degree in engineering".
- **`qualifications` are not scored.** They are sentences ("one year of specialized experience installing ...") that a name comparison cannot judge.
- **Skills only a person would connect are missed by code** (`Git` and version control). The model can flag them as `possible`; it cannot make them count.

## Baseline vs Mellea: how often each invents requirements

Issue #16 asks for the reliability win in numbers: build a plain-prompt extractor with no grounding, and compare how often it and the Mellea extractor make up requirements that are not in the posting.

### What was compared

Four versions of the posting extractor, all using the same model (`granite4.2:3b`), the same settings, and the same posting text:

| Version | What it is |
| --- | --- |
| Baseline | One plain prompt asking for all eight fields as JSON. Nothing checks the answer. (`analyzer/baseline.py`) |
| Baseline, told | The same prompt plus "Copy every item from the posting ... Do not add, guess, or infer anything". Still nothing checks the answer. |
| Mellea, before the check | The Mellea extractor's answer as the model returned it: `@generative` functions with typed results, focused passes, and fixed wording read in code. |
| Mellea, as shipped | The same answer after `ground_requirements` has checked it against the posting. This is what `extract_requirements` returns. |

The second baseline is there because the first one is not told to stay within the posting, and the obvious question is how much a better-worded prompt fixes by itself.

### The counting rule

Every item a version returns (one skill, one qualification, the minimum experience, and so on) is compared with the posting text and put in one of three groups (`analyzer/hallucination.py`):

| Group | Meaning |
| --- | --- |
| Word for word | The item appears in the posting as whole words in the same order. Case, spacing, punctuation, and accents are ignored. |
| Reworded | Not word for word, but at least 80% of the item's words appear somewhere in the posting. |
| Invented | Fewer than 80% of the item's words appear in the posting. |

The **hallucination rate** is invented items divided by all items returned. The rule is plain Python with no model in it, so the same answers always give the same count, and anyone can check an item by searching the posting.

### Results

40 saved postings (20 information technology, 20 construction). Counts are from the first of 3 runs.

| Version | Items returned | Word for word | Reworded | Invented | Hallucination rate | Not word for word |
| --- | --- | --- | --- | --- | --- | --- |
| Baseline (one plain prompt) | 761 | 303 | 354 | 104 | 13.7% | 60.2% |
| Baseline, told to copy and add nothing | 676 | 502 | 168 | 6 | 0.9% | 25.7% |
| Mellea, before the grounding check | 922 | 717 | 174 | 31 | 3.4% | 22.2% |
| Mellea (as shipped) | 707 | 671 | 36 | 0 | 0.0% | 5.1% |

| Version | Postings with an invented item | Items with under half their words in the posting | Unreadable answers | "Skills" longer than 6 words |
| --- | --- | --- | --- | --- |
| Baseline (one plain prompt) | 26 of 40 | 32 (4.2%) | 3 of 40 | 135 of 442 |
| Baseline, told to copy and add nothing | 2 of 40 | 0 (0.0%) | 1 of 40 | 212 of 276 |
| Mellea, before the grounding check | 16 of 40 | 8 (0.9%) | 0 of 40 | 87 of 618 |
| Mellea (as shipped) | 0 of 40 | 0 (0.0%) | 0 of 40 | 0 of 408 |

Some requirements are stated in fixed wording, so plain Python can find them and serve as an answer key: a citizenship requirement (22 postings), a minimum amount of experience (29 postings), and named competencies such as "Attention to Detail" (51 names across 12 postings).

| Version | Citizenship requirement found | Minimum experience found | Named competencies found |
| --- | --- | --- | --- |
| Baseline (one plain prompt) | 20 of 22 | 22 of 29 | 4 of 51 |
| Baseline, told to copy and add nothing | 22 of 22 | 15 of 29 | 8 of 51 |
| Mellea, before the grounding check | 22 of 22 | 29 of 29 | 51 of 51 |
| Mellea (as shipped) | 22 of 22 | 29 of 29 | 51 of 51 |

| Invented, by field | Baseline (one plain prompt) | Baseline, told to copy and add nothing | Mellea, before the grounding check | Mellea (as shipped) |
| --- | --- | --- | --- | --- |
| `required_skills` | 35 of 336 | 3 of 260 | 31 of 618 | 0 of 408 |
| `preferred_skills` | 52 of 106 | 3 of 16 | none returned | none returned |
| `qualifications` | 9 of 219 | 0 of 290 | 0 of 211 | 0 of 211 |
| `education` | 3 of 42 | 0 of 65 | 0 of 42 | 0 of 37 |
| `certifications` | 3 of 8 | 0 of 4 | none returned | none returned |
| `languages` | 2 of 3 | 0 of 1 | none returned | none returned |
| `min_experience` | 0 of 27 | 0 of 18 | 0 of 29 | 0 of 29 |
| `work_authorization` | 0 of 20 | 0 of 22 | 0 of 22 | 0 of 22 |

The three runs agree: the model is run at temperature 0, and at least 39 of the 40 postings got identical answers every time.

| Version | Hallucination rate in each run | Postings with identical answers in every run |
| --- | --- | --- |
| Baseline (one plain prompt) | 13.7%, 13.7%, 13.7% | 39 of 40 |
| Baseline, told to copy and add nothing | 0.9%, 0.9%, 0.9% | 40 of 40 |
| Mellea, before the grounding check | 3.4%, 3.3%, 3.3% | 39 of 40 |
| Mellea (as shipped) | 0.0%, 0.0%, 0.0% | 39 of 40 |

What the baseline invented, for example:

| Posting | Field | The baseline returned | In the posting? |
| --- | --- | --- | --- |
| Program Analyst | `preferred_skills` | "machine learning for acquisition insights" | No. The posting never mentions machine learning. |
| Construction Analyst (REAC) | `preferred_skills` | "proficiency in data analysis software (e.g., Excel, Tableau, or similar)" | No. Neither product is named. |
| IT Program Manager (Policy and Planning) | `preferred_skills` | "international partnership coordination" | No. None of the three words appears. |
| Senior Advisor - SI Enablement and Data Strategy | `preferred_skills` | "cloud analytics platforms" | No. |

Half of the plain baseline's invented items (52 of 104) are "preferred skills". It filled that field for 25 of the 40 postings; these postings do not mark any skill as preferred, and the Mellea version returned none.

### Why Mellea helped

1. **Nothing invented reaches the caller.** The plain prompt made up 13.7% of what it returned (104 of 761 items), in 26 of 40 postings. The shipped Mellea extractor made up 0 of 707. That zero is by construction: `ground_requirements` checks every item against the posting in plain Python and removes what fails, so it holds for the next posting too, not only for these 40.
2. **The check is what does it, not the instructions.** Mellea's own prompts already tell the model to copy from the posting, and before the check its answer was still 3.4% invented (31 of 922): skill names the model put together itself, such as "database management" and "UX design" for postings that never use those phrases. Of those 922 items the check passed 682 unchanged. It stopped all 31 invented ones, 138 reworded skills, 66 whole sentences that had been listed as skills, and 5 education entries: 215 of the 240 were dropped, and 25 were cut down to the part that is in the posting.
3. **The answer is always readable.** A plain prompt returns text that is hoped to be JSON; 3 of 40 answers (1 of 40 when told to copy) could not be read at all. Mellea's typed results were readable 40 times out of 40.
4. **It finds what the posting plainly states.** Reading fixed wording in code and asking the model in focused passes found every citizenship requirement, every minimum experience, and all 51 named competencies. The baselines found 4 and 8 of the 51 competencies, and the minimum experience in 22 and 15 of 29 postings.
5. **Fields hold what they are for.** Told to copy, the baseline copied whole sentences into `required_skills`: 212 of its 276 "skills" are longer than six words. The shipped Mellea extractor returned none.

One thing the numbers do not support: that a plain prompt cannot be made honest. Telling the baseline to copy and add nothing cut its hallucination rate from 13.7% to 0.9% (6 of 676). On this one measure, wording did most of the work. What Mellea added was the last step from "rarely" to "never, and checked", plus points 3 to 5, which no instruction fixed.

### Limits of this comparison

- **The shipped version's 0.0% is guaranteed by its own check**, which uses the same word-overlap test as the counting rule. The informative rows are the other three, which nothing filtered.
- **"Invented" is a word test, not a judgement of meaning.** A short item with one changed word form ("hardware and software configuration" where the posting says "configuring") falls under 80% and counts as invented. The stricter column, under half the words in the posting, avoids that: 4.2% for the plain baseline, 0.9% for Mellea before its check, and 0.0% for the other two.
- **Misfiled items are not counted.** An item that is in the posting but under the wrong field counts as word for word. The "skills longer than 6 words" column is the only measure of that here.
- **Requirements only.** The issue also mentions suggestions, but suggested resume bullets (#14) do not exist yet, so there was nothing to compare.
- **"Mellea" in these results refers to Group 10's extractor** with its plain-Python cleanup. These results were recorded before the Issue #11 grounding checks and Issue #12 repair work.
- **One small model and 40 federal postings** from two searches. Three of the postings are short notices with no requirements in them.

### Reproducing it

Run from the project root. The first command calls the model for every posting (about 25 minutes for 3 runs); the second only counts the saved answers again, which takes a few seconds and needs no model.

```bash
uv run python -m scripts.compare_hallucination               # run everything and print the tables above
uv run python -m scripts.compare_hallucination --recount     # count the saved answers again
uv run python -m analyzer.baseline --index 0                 # see the baseline's answer for one posting
```

The results are saved in `results/`: `hallucination_summary.json` has the counts, and `hallucination_answers.json` has every item each version returned for each posting, with the group it was put in.

```bash
uv run python -m unittest tests.test_hallucination tests.test_baseline tests.test_compare_hallucination   # no model calls
RUN_LLM_TESTS=1 uv run python -m unittest tests.test_baseline                                             # calls the model
```

## Group 11 — Posting grounding (Issue #11)

The grounding command checks extracted `JobRequirements` against the original posting. The Python check looks for each phrase in the posting text. The LLM judge checks whether the posting supports each extracted value. The command prints both results and exits with `0` when both pass or `1` when either fails.

From the project root, run this bundled example with Ollama running and Granite downloaded:

```powershell
# Extract requirements from the sample posting, then run both checks.
uv run python -m analyzer.posting_grounding tests/fixtures/sample_posting.json
```

To check saved requirements, replace `<posting-file>` and `<requirements-file>` with the paths to your original posting JSON and its corresponding requirements JSON. The placeholders are example arguments.

```powershell
uv run python -m analyzer.posting_grounding "<posting-file>" --requirements "<requirements-file>"
```

`--requirements` skips extraction. The LLM judge still uses Ollama. The automated tests use simulated judge replies and run without Ollama:

```powershell
uv run python -m unittest tests.test_posting_grounding -v
```
## Grounding: before and after repair (Issue #12)

We ran the first 15 IT postings through Group 10's extractor twice:

- **Before:** the model's first answer, with no checking.
- **After:** the same request, checked with the grounding requirement. If an item isn't in the posting, Mellea tells the model the posting's real wording (or to remove the item) and lets it try again, up to 3 times.

Both are scored with Group 10's counting rule.

| | Items | Word for word | Reworded | Invented | Grounding rate | Hallucination rate |
|---|---|---|---|---|---|---|
| Before | 304 | 257 | 39 | 8 | 84.5% | 2.6% |
| After repair | 213 | 211 | 2 | 0 | 99.1% | 0.0% |

**Results:** repair removed every invented item and fixed almost all reworded ones. The trade-off is shorter answers, because the model also drops some correct items while repairing. Small differences between single postings are noise, since Granite doesn't always give the same answer twice.

Per-posting results are in `results/grounding_rate.json`.

### Running it

    uv run python -m analyzer.measure_grounding --limit 15   # needs Ollama
    uv run python -m unittest tests.test_measure_grounding   # no model needed

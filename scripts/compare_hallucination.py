"""Measure how often the baseline and the Mellea extractor invent requirements (issue #16).

Runs four versions of the posting extractor over the saved postings and counts,
with the rule in `analyzer/hallucination.py`, how many of the items each returns
are word for word in the posting, reworded, or invented:

- baseline: one plain prompt, nothing checked (`analyzer/baseline.py`)
- baseline_told: the same prompt plus "copy from the posting, add nothing"
- mellea_unchecked: the Mellea extractor's answer before its grounding check
- mellea: the Mellea extractor as shipped (`analyzer.extract_posting.extract_requirements`)

The two Mellea rows come from the same model answer, so the difference between
them is exactly what the grounding check removed or corrected.

Run from the project root (needs Ollama running with granite4.2:3b):

    uv run python -m scripts.compare_hallucination               # all saved postings, 3 runs
    uv run python -m scripts.compare_hallucination --limit 5 --runs 1 --out /tmp/quick
    uv run python -m scripts.compare_hallucination --recount     # no model: count the saved answers again

Writes two files to results/ and prints the tables that are in the README:

- hallucination_summary.json: the counts
- hallucination_answers.json: every answer from every version, judged item by item
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from analyzer.grounding import normalize, word_overlap
from analyzer.hallucination import FIELDS, TEXT_FIELDS, judge
from analyzer.posting_layout import posting_text, stated_competencies, stated_min_experience, stated_work_authorization
from analyzer.schemas import JobRequirements

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
RESULTS_DIR = PROJECT_ROOT / "results"
SUMMARY_FILE = "hallucination_summary.json"
ANSWERS_FILE = "hallucination_answers.json"

VERSIONS = ("baseline", "baseline_told", "mellea_unchecked", "mellea")
LABELS = {
    "baseline": "Baseline (one plain prompt)",
    "baseline_told": "Baseline, told to copy and add nothing",
    "mellea_unchecked": "Mellea, before the grounding check",
    "mellea": "Mellea (as shipped)",
}
GROUPS = ("verbatim", "reworded", "invented")
SKILL_FIELDS = ("required_skills", "preferred_skills")
MAX_SKILL_WORDS = 6  # the extractor's own limit: a longer "skill" is a sentence
MOSTLY_NEW = 0.5  # an item with less than this share of its words in the posting is "mostly new"
FACTS = ("work_authorization", "min_experience", "competencies")


def load_postings(files: list[Path]) -> list[dict]:
    """Every posting in `files`, each tagged with where it came from."""
    postings = []
    for file in files:
        for index, posting in enumerate(json.loads(file.read_text(encoding="utf-8"))["postings"]):
            postings.append({"file": file.name, "index": index, "posting": posting})
    return postings


def fixed_facts(requirements: JobRequirements | None, text: str) -> dict:
    """Did the answer include the facts the posting states in fixed wording?

    The answer key is read from the posting in plain Python: the citizenship
    requirement, the minimum experience, and the named competencies. For each one
    the posting states, records whether the answer has it.
    """
    citizenship, experience, competencies = stated_work_authorization(text), stated_min_experience(text), stated_competencies(text)
    found: dict[str, object] = {}
    if citizenship:
        answer = requirements.work_authorization if requirements else None
        found["work_authorization"] = bool(answer and normalize(citizenship) in normalize(answer))
    if experience:
        answer = requirements.min_experience if requirements else None
        found["min_experience"] = bool(answer and normalize(experience) in normalize(answer))
    if competencies:
        skills = {normalize(skill) for skill in (requirements.required_skills if requirements else [])}
        found["competencies"] = [sum(normalize(name) in skills for name in competencies), len(competencies)]
    return found


def record(requirements: JobRequirements | None, text: str) -> dict:
    """What one version returned for one posting, judged item by item.

    Each item also carries `overlap`: the share of its words that are in the posting.
    """
    judged = judge(requirements, text) if requirements else []
    return {
        "readable": requirements is not None,
        "items": [
            {"field": entry.field, "item": entry.item, "support": entry.support, "overlap": round(word_overlap(entry.item, text), 3)}
            for entry in judged
        ],
        "fixed_facts": fixed_facts(requirements, text),
    }


def rebuild(result: dict) -> JobRequirements | None:
    """The JobRequirements a saved result was judged from, or None if the answer was unreadable."""
    if not result["readable"]:
        return None
    fields: dict[str, object] = {name: [] for name in FIELDS if name not in TEXT_FIELDS}
    for item in result["items"]:
        if item["field"] in TEXT_FIELDS:
            fields[item["field"]] = item["item"]
        else:
            fields[item["field"]].append(item["item"])
    return JobRequirements.model_validate(fields)


def recount(runs: list[list[dict]], postings: list[dict]) -> list[list[dict]]:
    """Judge saved model answers again, without calling the model.

    The baseline answers and the Mellea answer before its check are taken from the
    saved results as they are. The checked Mellea version is worked out again from
    the unchecked one, because the check is plain Python. Use this after a change
    to the counting rule or to the check.
    """
    from analyzer.extract_posting import ground_requirements

    texts = {(entry["file"], entry["index"]): posting_text(entry["posting"]) for entry in postings}
    recounted = []
    for rows in runs:
        new_rows = []
        for row in rows:
            text = texts[(row["file"], row["index"])]
            versions = {}
            for version, result in row["versions"].items():
                requirements = rebuild(row["versions"]["mellea_unchecked"] if version == "mellea" else result)
                if version == "mellea" and requirements is not None:
                    requirements = ground_requirements(requirements, text)
                versions[version] = record(requirements, text) | {"seconds": result["seconds"], "error": result["error"]}
            new_rows.append(row | {"versions": versions})
        recounted.append(new_rows)
    return recounted


def run_once(postings: list[dict], session) -> list[dict]:
    """Run every version over every posting once."""
    from analyzer.baseline import extract_requirements_baseline
    from analyzer.extract_posting import ExtractionError, extract_requirements_unchecked, ground_requirements

    rows = []
    for number, entry in enumerate(postings, start=1):
        posting, text = entry["posting"], posting_text(entry["posting"])
        row = {"file": entry["file"], "index": entry["index"], "title": posting.get("title"), "chars": len(text), "versions": {}}
        if not text.strip():
            continue

        for version, told in (("baseline", False), ("baseline_told", True)):
            started = time.time()
            baseline = extract_requirements_baseline(posting, told=told)
            row["versions"][version] = record(baseline.requirements, text) | {
                "seconds": round(time.time() - started, 1),
                "error": baseline.error,
            }

        started = time.time()
        try:
            unchecked = extract_requirements_unchecked(posting, session)
            checked = ground_requirements(unchecked, text)
            error = None
        except ExtractionError as e:
            unchecked = checked = None
            error = str(e)
        seconds = round(time.time() - started, 1)
        row["versions"]["mellea_unchecked"] = record(unchecked, text) | {"seconds": seconds, "error": error}
        row["versions"]["mellea"] = record(checked, text) | {"seconds": seconds, "error": error}
        rows.append(row)
        print(f"  posting {number}/{len(postings)}: {posting.get('title', '')[:50]}", file=sys.stderr, flush=True)
    return rows


def summarize(rows: list[dict], version: str) -> dict:
    """Pool one version's results over every posting in one run."""
    counts = dict.fromkeys(GROUPS, 0)
    by_field = {name: dict.fromkeys(GROUPS, 0) for name in FIELDS}
    unreadable = with_invented = long_skills = skills = mostly_new = 0
    facts = {name: [0, 0] for name in FACTS}
    for row in rows:
        result = row["versions"][version]
        unreadable += not result["readable"]
        with_invented += any(item["support"] == "invented" for item in result["items"])
        for item in result["items"]:
            counts[item["support"]] += 1
            by_field[item["field"]][item["support"]] += 1
            mostly_new += item["overlap"] < MOSTLY_NEW
            if item["field"] in SKILL_FIELDS:
                skills += 1
                long_skills += len(item["item"].split()) > MAX_SKILL_WORDS
        for name, value in result["fixed_facts"].items():
            if name == "competencies":
                facts[name][0] += value[0]
                facts[name][1] += value[1]
            else:
                facts[name][0] += bool(value)
                facts[name][1] += 1
    total = sum(counts.values())
    return {
        "postings": len(rows),
        "unreadable": unreadable,
        "items": total,
        **counts,
        "hallucination_rate": counts["invented"] / total if total else 0.0,
        "not_verbatim_rate": (counts["reworded"] + counts["invented"]) / total if total else 0.0,
        "mostly_new": mostly_new,
        "mostly_new_rate": mostly_new / total if total else 0.0,
        "postings_with_invented": with_invented,
        "skills": skills,
        "long_skills": long_skills,
        "fixed_facts": facts,
        "by_field": by_field,
    }


def identical_postings(first: list[dict], other: list[dict], version: str) -> int:
    """How many postings got exactly the same items from `version` in two runs."""

    def answers(rows: list[dict]) -> dict:
        return {
            (row["file"], row["index"]): [(item["field"], item["item"]) for item in row["versions"][version]["items"]]
            for row in rows
        }

    one, two = answers(first), answers(other)
    return sum(one[key] == two.get(key) for key in one)


def percent(value: float) -> str:
    return f"{100 * value:.1f}%"


def report(per_run: list[dict[str, dict]], repeats: dict[str, list[int]] | None = None) -> str:
    """The results as the Markdown tables used in the README.

    `per_run` holds one summary per version for each run. The counts shown are from
    the first run; the other runs appear in the last table, which gives the rate in
    each run and, from `repeats`, how many postings got identical answers every time.
    """
    first = per_run[0]
    postings = first[VERSIONS[0]]["postings"]
    lines = [
        f"{postings} postings. Counts are from the first of {len(per_run)} run(s).",
        "",
        "| Version | Items returned | Word for word | Reworded | Invented | Hallucination rate | Not word for word |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for version in VERSIONS:
        s = first[version]
        lines.append(
            f"| {LABELS[version]} | {s['items']} | {s['verbatim']} | {s['reworded']} | {s['invented']} "
            f"| {percent(s['hallucination_rate'])} | {percent(s['not_verbatim_rate'])} |"
        )
    lines += [
        "",
        "| Version | Postings with an invented item | Items with under half their words in the posting "
        "| Unreadable answers | \"Skills\" longer than 6 words |",
        "| --- | --- | --- | --- | --- |",
    ]
    for version in VERSIONS:
        s = first[version]
        lines.append(
            f"| {LABELS[version]} | {s['postings_with_invented']} of {postings} | {s['mostly_new']} ({percent(s['mostly_new_rate'])}) "
            f"| {s['unreadable']} of {postings} | {s['long_skills']} of {s['skills']} |"
        )
    lines += [
        "",
        "| Version | Citizenship requirement found | Minimum experience found | Named competencies found |",
        "| --- | --- | --- | --- |",
    ]
    for version in VERSIONS:
        facts = first[version]["fixed_facts"]
        lines.append(f"| {LABELS[version]} | " + " | ".join(f"{facts[name][0]} of {facts[name][1]}" for name in FACTS) + " |")
    lines += ["", "| Invented, by field | " + " | ".join(LABELS[version] for version in VERSIONS) + " |", "| --- |" + " --- |" * len(VERSIONS)]
    for name in FIELDS:
        cells = []
        for version in VERSIONS:
            counts = first[version]["by_field"][name]
            total = sum(counts.values())
            cells.append(f"{counts['invented']} of {total}" if total else "none returned")
        lines.append(f"| `{name}` | " + " | ".join(cells) + " |")
    if len(per_run) > 1:
        lines += ["", "| Version | Hallucination rate in each run | Postings with identical answers in every run |", "| --- | --- | --- |"]
        for version in VERSIONS:
            rates = ", ".join(percent(run[version]["hallucination_rate"]) for run in per_run)
            same = f"{min(repeats[version])} of {postings}" if repeats else "not compared"
            lines.append(f"| {LABELS[version]} | {rates} | {same} |")
    return "\n".join(lines)


def save(out: Path, header: dict, runs: list[list[dict]], per_run: list[dict], repeats: dict) -> tuple[Path, Path]:
    """Write the summary and the judged answers. Returns the two paths."""
    out.mkdir(parents=True, exist_ok=True)
    summary_path, answers_path = out / SUMMARY_FILE, out / ANSWERS_FILE
    summary = header | {"per_run": per_run, "postings_identical_to_run_1": repeats}
    summary_path.write_text(json.dumps(summary, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    # One line per run keeps this file small enough to commit.
    head = json.dumps(header, ensure_ascii=False)[:-1]
    body = ",\n".join(json.dumps(rows, ensure_ascii=False, separators=(",", ":")) for rows in runs)
    answers_path.write_text(f'{head}, "runs": [\n{body}\n]}}\n', encoding="utf-8")
    return summary_path, answers_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare how often the baseline and the Mellea extractor invent requirements.")
    parser.add_argument("--postings", type=Path, nargs="*", metavar="PATH", help="saved postings files (default: every data/postings_*.json)")
    parser.add_argument("--runs", type=int, default=3, metavar="N", help="times to run every posting (default 3)")
    parser.add_argument("--limit", type=int, metavar="N", help="only the first N postings, for a quick check")
    parser.add_argument("--out", type=Path, default=RESULTS_DIR, metavar="DIR", help="folder for the results (default results/)")
    parser.add_argument(
        "--recount", action="store_true",
        help=f"judge the answers saved in {ANSWERS_FILE} again instead of calling the model",
    )
    args = parser.parse_args(argv)
    if args.runs < 1:
        parser.error("--runs must be at least 1")

    # The extractor logs everything its grounding check removes; that is recorded in the results instead.
    logging.getLogger("analyzer.extract_posting").setLevel(logging.ERROR)
    files = args.postings or sorted(DATA_DIR.glob("postings_*.json"))
    postings = load_postings(files)[: args.limit]
    if not postings:
        print("No postings found.", file=sys.stderr)
        return 1

    if args.recount:
        answers_path = args.out / ANSWERS_FILE
        if not answers_path.is_file():
            print(f"{answers_path} not found; run without --recount first.", file=sys.stderr)
            return 1
        saved = json.loads(answers_path.read_text(encoding="utf-8"))
        runs, run_at = recount(saved["runs"], load_postings(files)), saved["run_at"]
    else:
        from mellea import start_session

        session = start_session()
        runs, run_at = [], datetime.now(timezone.utc).isoformat(timespec="seconds")
        for number in range(1, args.runs + 1):
            print(f"Run {number} of {args.runs}", file=sys.stderr, flush=True)
            runs.append(run_once(postings, session))

    per_run = [{version: summarize(rows, version) for version in VERSIONS} for rows in runs]
    repeats = {version: [identical_postings(runs[0], rows, version) for rows in runs[1:]] for version in VERSIONS}
    header = {
        "run_at": run_at,
        "model": "granite4.2:3b",
        "postings_files": [file.name for file in files],
        "postings": len(runs[0]),
        "run_count": len(runs),
        "rule": "analyzer/hallucination.py: verbatim = word for word; reworded = at least 80% of its words are in the posting; invented = fewer",
    }
    summary_path, answers_path = save(args.out, header, runs, per_run, repeats)
    print(report(per_run, repeats if len(runs) > 1 else None))
    print(f"\nResults: {summary_path} and {answers_path}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())

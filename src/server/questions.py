"""Load and check a questions file (e.g. questions.json).

Other code should call load_questions(path). It either returns a QuestionSet or raises
QuestionsError listing every problem found, so the whole file can be fixed in one go.

You can also check a file from the command line:
    python -m src.server.questions questions.json
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

MIN_CATEGORIES = 5
MAX_CATEGORIES = 6
CLUES_PER_CATEGORY = 5


# ---------------------------------------------------------------------------
# The data, once loaded. frozen=True means these can't be changed by accident.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Clue:
    value: int
    clue: str
    answer: str
    seconds: float | None = None  # answer time for this clue; None = use the default


@dataclass(frozen=True)
class Category:
    name: str
    clues: tuple[Clue, ...]


@dataclass(frozen=True)
class FinalClue:
    category: str
    clue: str
    answer: str


@dataclass(frozen=True)
class QuestionSet:
    title: str
    categories: tuple[Category, ...]
    final: FinalClue | None


class QuestionsError(Exception):
    """The questions file is missing or has problems. .errors lists each one."""

    def __init__(self, path: Path, errors: list[str]):
        self.path = path
        self.errors = errors
        super().__init__(f"{path}: {len(errors)} problem(s)")

    def __str__(self) -> str:
        lines = [f"Problems in {self.path}:"]
        lines += [f"  - {e}" for e in self.errors]
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------

def load_questions(path: str | Path) -> QuestionSet:
    path = Path(path)
    try:
        # utf-8-sig also accepts files saved by Notepad with a hidden "BOM" at the start.
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise QuestionsError(path, ["File not found."]) from None

    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise QuestionsError(
            path, [f"Not valid JSON: {e.msg} (line {e.lineno}, column {e.colno})."]
        ) from None

    errors = validate(data)
    if errors:
        raise QuestionsError(path, errors)
    return _build(data)


# ---------------------------------------------------------------------------
# Checking. Each function returns a list of human-readable problems (empty = OK).
# ---------------------------------------------------------------------------

def _is_text(value) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _is_positive_int(value) -> bool:
    # bool is a kind of int in Python (True == 1), so rule it out explicitly.
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _is_positive_number(value) -> bool:
    """Like _is_positive_int, but decimals such as 7.5 are fine too."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0


def validate(data) -> list[str]:
    """Check already-parsed JSON data. Returns a list of problems."""
    if not isinstance(data, dict):
        return ['The file must contain one JSON object: { "title": ..., "categories": [...] }']

    errors: list[str] = []

    if not _is_text(data.get("title")):
        errors.append('"title" is missing or empty.')

    categories = data.get("categories")
    if not isinstance(categories, list):
        errors.append('"categories" is missing or is not a list [ ... ].')
    else:
        if not MIN_CATEGORIES <= len(categories) <= MAX_CATEGORIES:
            errors.append(
                f"Found {len(categories)} categories; need {MIN_CATEGORIES} to {MAX_CATEGORIES}."
            )
        errors += _validate_categories(categories)

    if "final" in data:  # optional
        errors += _validate_final(data["final"])

    return errors


def _validate_categories(categories: list) -> list[str]:
    errors: list[str] = []
    valid: list[tuple[str, tuple[int, ...]]] = []  # (label, values) of each valid category

    for i, category in enumerate(categories, start=1):
        cat_errors, label, values = _validate_category(i, category)
        errors += cat_errors
        if values is not None:
            valid.append((label, tuple(values)))  # tuples can be counted; lists can't

    # Every category needs the same values, otherwise the grid rows don't line up.
    # Any values are allowed (100-500, 200-1000, ...): the set most categories use is
    # treated as correct, and the odd ones out are reported. On a tie, the earlier wins.
    if valid:
        usual, _count = Counter(values for _label, values in valid).most_common(1)[0]
        for label, values in valid:
            if values != usual:
                errors.append(
                    f"{label} has values {list(values)}, but most categories use "
                    f"{list(usual)}. Every category needs the same values."
                )
    return errors


def _validate_category(i: int, category) -> tuple[list[str], str, list[int] | None]:
    """Returns (problems, label for messages, clue values if they're all valid)."""
    label = f"Category {i}"
    if not isinstance(category, dict):
        return [f'{label}: must be an object with "name" and "clues".'], label, None

    errors: list[str] = []
    if _is_text(category.get("name")):
        label += f' ("{category["name"].strip()}")'
    else:
        errors.append(f'{label}: "name" is missing or empty.')

    clues = category.get("clues")
    if not isinstance(clues, list):
        errors.append(f'{label}: "clues" is missing or is not a list [ ... ].')
        return errors, label, None
    if len(clues) != CLUES_PER_CATEGORY:
        errors.append(f"{label}: has {len(clues)} clues; needs exactly {CLUES_PER_CATEGORY}.")

    values: list[int] | None = []
    for j, clue in enumerate(clues, start=1):
        where = f"{label}, clue {j}"
        if not isinstance(clue, dict):
            errors.append(f'{where}: must be an object with "value", "clue" and "answer".')
            values = None
            continue
        if _is_positive_int(clue.get("value")):
            if values is not None:
                values.append(clue["value"])
        else:
            errors.append(f'{where}: "value" must be a whole number above 0 (e.g. 100).')
            values = None
        for field in ("clue", "answer"):
            if not _is_text(clue.get(field)):
                errors.append(f'{where}: "{field}" is missing or empty.')
        if "seconds" in clue and not _is_positive_number(clue["seconds"]):  # optional
            errors.append(f'{where}: "seconds" must be a number above 0 (e.g. 20).')

    if values and values != sorted(set(values)):
        errors.append(f"{label}: values {values} must go from lowest to highest, with no repeats.")
        values = None

    if len(clues) != CLUES_PER_CATEGORY:
        values = None  # already reported; don't also complain about mismatched rows
    return errors, label, values


def _validate_final(final) -> list[str]:
    if not isinstance(final, dict):
        return ['"final" must be an object with "category", "clue" and "answer".']
    return [
        f'Final: "{field}" is missing or empty.'
        for field in ("category", "clue", "answer")
        if not _is_text(final.get(field))
    ]


# ---------------------------------------------------------------------------
# Building the dataclasses (only called once validate() found no problems).
# ---------------------------------------------------------------------------

def _build(data: dict) -> QuestionSet:
    categories = tuple(
        Category(
            name=c["name"].strip(),
            clues=tuple(
                Clue(
                    value=q["value"],
                    clue=q["clue"].strip(),
                    answer=q["answer"].strip(),
                    seconds=q.get("seconds"),
                )
                for q in c["clues"]
            ),
        )
        for c in data["categories"]
    )
    final = None
    if "final" in data:
        f = data["final"]
        final = FinalClue(f["category"].strip(), f["clue"].strip(), f["answer"].strip())
    return QuestionSet(title=data["title"].strip(), categories=categories, final=final)


def summary(qs: QuestionSet) -> str:
    """One-line description, e.g. for printing at startup."""
    final = "yes" if qs.final else "no"
    return f'"{qs.title}": {len(qs.categories)} categories, final clue: {final}'


# ---------------------------------------------------------------------------
# Command line: python -m src.server.questions [file]
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    file = sys.argv[1] if len(sys.argv) > 1 else "questions.json"
    try:
        qs = load_questions(file)
    except QuestionsError as e:
        print(e)
        sys.exit(1)
    print(f"OK: {summary(qs)}")
    for c in qs.categories:
        print(f"  - {c.name}")

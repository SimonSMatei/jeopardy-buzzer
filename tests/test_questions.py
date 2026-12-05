"""Tests for loading and checking questions files."""

from pathlib import Path

from src.server.questions import load_questions, validate

EXAMPLE = Path(__file__).resolve().parent.parent / "questions.example.json"


def category(name, values=(100, 200, 300, 400, 500), **extra):
    return {"name": name,
            "clues": [{"value": v, "clue": "c", "answer": "a", **extra} for v in values]}


def questions(categories):
    return {"title": "t", "categories": categories}


def test_example_file_is_valid():
    qs = load_questions(EXAMPLE)
    assert len(qs.categories) == 5


def test_any_point_values_are_fine():
    assert validate(questions([category(n, (200, 400, 600, 800, 1000)) for n in "ABCDE"])) == []


def test_odd_category_is_the_one_blamed():
    cats = [category(n) for n in "ABCDE"]
    cats[1] = category("Odd", (100, 200, 300, 400, 600))
    errors = validate(questions(cats))
    assert len(errors) == 1
    assert "Odd" in errors[0]


def test_missing_categories_does_not_crash():
    assert validate({"title": "t"}) == ['"categories" is missing or is not a list [ ... ].']


def test_seconds_is_optional_but_must_be_positive():
    assert validate(questions([category(n, seconds=20) for n in "ABCDE"])) == []
    errors = validate(questions([category(n, seconds=0) for n in "ABCDE"]))
    assert any('"seconds"' in e for e in errors)

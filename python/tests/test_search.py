"""Cross-language examples shared with go/search_test.go."""

import json
from pathlib import Path
from typing import TypedDict

import pytest

from orgdatacore._search import SearchQuery

CASES = Path(__file__).parents[2] / "testdata" / "coverage_search.json"


class SearchCase(TypedDict):
    label: str
    query: str
    match: str | None


@pytest.mark.parametrize("case", json.loads(CASES.read_text(encoding="utf-8")))
def test_unicode_search(case: SearchCase) -> None:
    assert SearchQuery(case["query"], fuzzy=False).match(case["label"]) == case["match"]

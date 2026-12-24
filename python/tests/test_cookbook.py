"""Answer every cookbook entry through the view, from the fixture publications (OCPCRT-1042).

The entries, their answers and the publications come from orgdata-contract, so this reader, the
GraphQL service and the producer are held to the same questions and bytes. Each answer names the
variant it is asked through, so the PII-free audience is covered as well.
"""

import pytest
from orgdata_contract.cookbook import (
    Answer,
    Entry,
    SnippetError,
    compare,
    compare_error,
    has_publication,
    load_entries,
    publication_dir,
    run_python,
    select,
)

from orgdatacore.view import View

# Publications the producer does not write yet. Any other missing publication fails the run.
PENDING = {"coverage": "the OCPCRT-971 coverage fixture has no producer yet"}


def case_marks(entry: Entry, answer: Answer) -> tuple[pytest.MarkDecorator, ...]:
    if has_publication(entry.publication, answer.revision, answer.variant):
        return ()
    if entry.publication in PENDING:
        return (pytest.mark.skip(reason=PENDING[entry.publication]),)
    return ()


def case_id(entry: Entry, answer: Answer) -> str:
    evaluated = f"-{answer.evaluated_at}" if answer.evaluated_at else ""
    return f"{entry.id}-{answer.revision}-{answer.variant}{evaluated}"


CASES = [
    pytest.param(
        entry, answer, id=case_id(entry, answer), marks=case_marks(entry, answer)
    )
    for entry in load_entries().values()
    for answer in entry.answers
]


@pytest.mark.parametrize(("entry", "answer"), CASES)
def test_cookbook_entry(entry: Entry, answer: Answer) -> None:
    directory = publication_dir(entry.publication, answer.revision, answer.variant)
    view = View.open(directory, evaluation_time=answer.evaluation_time)
    try:
        result = run_python(entry.python, view, answer.evaluation_time)
    except SnippetError as error:
        assert compare_error(answer, error) is None
        return
    assert compare(answer, select(result, entry.python.select)) is None


def test_only_known_publications_are_pending() -> None:
    publications = {entry.publication for entry in load_entries().values()}
    assert set(PENDING) <= publications

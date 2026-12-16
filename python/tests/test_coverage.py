"""The same internal index exercises sync, async, Go and cross-language parity."""

from datetime import date
from pathlib import Path

from orgdatacore import (
    AsyncService,
    CoverageIndex,
    CoverageTeam,
    Data,
    DelegatedCoverage,
    MatchKind,
    PersonCoverage,
    ReviewState,
    Service,
    find_coverage,
)
from orgdatacore._internal.testing import FileDataSource

INDEX = Path(__file__).parents[2] / "testdata" / "test_org_data.json"


def test_word_ranking_delegation_and_locations(service: Service) -> None:
    exact, word = service.find_coverage("  NETWORKING ")
    assert (exact.team, exact.match) == ("Product Marketing", MatchKind.EXACT)
    assert (word.team, word.match) == ("Platform PM", MatchKind.WORD)
    assert isinstance(word.entry, PersonCoverage)
    assert word.owner_location and word.owner_location.rhat_geo == "NA"
    assert (
        word.backup_location and word.backup_location.timezone == "America/Los_Angeles"
    )
    assert word.backup_location.rhat_geo is None
    for term in ("Kubernetes", "networking Kubernetes", "gateway", "API", "ovn"):
        assert service.find_coverage(term)[0].entry == word.entry
    (routed,) = service.find_coverage("ingress")
    assert routed.team == word.team and routed.match is MatchKind.EXACT
    assert service.find_coverage("C++")[0].entry.area == "C++ tools"
    assert service.find_coverage("CAFE\u0301")[0].entry.area == "C++ tools"
    for term in ("", "  ", "net", "gateway networking", "C#", "cafe"):
        assert service.find_coverage(term) == []


async def test_async_and_fuzzy_opt_in(service: Service) -> None:
    async_service = AsyncService()
    await async_service.load_from_data_source(FileDataSource(str(INDEX)))
    for typo in ("netwroking", "Kubernets networking", "Kubernettes", "gatewey API"):
        assert not service.find_coverage(typo)
        hits = service.find_coverage(typo, fuzzy=True)
        assert hits and all(h.match is MatchKind.SUGGESTION for h in hits)
        assert hits == await async_service.find_coverage(typo, fuzzy=True)
    for term in ("APX", "kubernets netwroking", "kubernets storage"):
        assert not service.find_coverage(term, fuzzy=True)


def test_standalone_coverage_round_trip() -> None:
    data = Data.model_validate_json(INDEX.read_bytes())
    assert isinstance(data.indexes.coverage, CoverageIndex)
    assert all(isinstance(team, CoverageTeam) for team in data.indexes.coverage.teams)
    assert any(
        isinstance(entry, DelegatedCoverage)
        for team in data.indexes.coverage.teams
        for entry in team.entries
    )
    encoded = data.indexes.coverage.model_dump_json()
    assert CoverageIndex.model_validate_json(encoded) == data.indexes.coverage


def test_quarter_and_assignment_boundaries_without_reloading() -> None:
    data = Data.model_validate_json(INDEX.read_bytes())
    for day, state in (
        (date(2026, 3, 19), ReviewState.UNCONFIRMED),
        (date(2026, 3, 20), ReviewState.CONFIRMED),
        (date(2026, 6, 30), ReviewState.DUE),
        (date(2026, 7, 1), ReviewState.OVERDUE),
    ):
        (hit,) = find_coverage(data, "Launch", today=day)
        assert hit.review_state is state
        assert hit.ended == (day > date(2026, 6, 30))
    assert find_coverage(data, "Networking")[0].review_state is ReviewState.UNCONFIRMED


def test_absent_internal_data_and_unrelated_child() -> None:
    assert not Service().find_coverage("Networking")
    assert not find_coverage(Data.model_validate({}), "Networking")
    data = Data.model_validate_json(INDEX.read_bytes())
    assert data.indexes.coverage
    child = data.indexes.coverage.teams[1]
    child.entries[0] = child.entries[0].model_copy(
        update={"area": "Kubernetes storage"}
    )
    assert [h.team for h in find_coverage(data, "Kubernetes")] == [
        "Platform PM",
        "Product",
    ]
    (route,) = find_coverage(data, "Ingress")
    assert route.team == "Product" and route.owner_location is None
    private = data.model_copy(
        update={"metadata": data.metadata.model_copy(update={"pii_free": True})}
    )
    assert not find_coverage(private, "Networking")

"""Ownership queries against one immutable index snapshot."""

from datetime import UTC, date, datetime
from enum import StrEnum

from pydantic import BaseModel

from ._search import MatchKind, SearchQuery, key
from ._types import CoverageTeam, Data, DelegatedCoverage, PersonCoverage


class ReviewState(StrEnum):
    CONFIRMED = "confirmed"
    DUE = "due"
    OVERDUE = "overdue"
    UNCONFIRMED = "unconfirmed"


class EmployeeLocation(BaseModel):
    rhat_geo: str | None
    timezone: str | None


class CoverageAnswer(BaseModel):
    entry: PersonCoverage | DelegatedCoverage
    team: str
    source: str
    managers: list[str]
    reviewed: str | None
    review_state: ReviewState
    ended: bool
    owner_location: EmployeeLocation | None
    backup_location: EmployeeLocation | None
    match: MatchKind


def _quarter(day: date) -> int:
    return day.year * 4 + (day.month - 1) // 3


def _review_state(reviewed: str | None, today: date) -> ReviewState:
    if reviewed is None or reviewed > today.isoformat():
        return ReviewState.UNCONFIRMED
    age = _quarter(today) - _quarter(date.fromisoformat(reviewed))
    if age == 0:
        return ReviewState.CONFIRMED
    return ReviewState.DUE if age == 1 else ReviewState.OVERDUE


def _rank(hit: CoverageAnswer) -> tuple[bool, bool, bool, str, str]:
    return (
        hit.match is MatchKind.SUGGESTION,
        hit.ended,
        hit.match is not MatchKind.EXACT,
        hit.team,
        hit.entry.area,
    )


def find_coverage(
    data: Data | None, query: str, fuzzy: bool = False, *, today: date | None = None
) -> list[CoverageAnswer]:
    """Resolve a topic without fetching Org or LDAP. Dates use UTC by default."""
    if data is None or data.metadata.pii_free or data.indexes.coverage is None:
        return []
    employees = data.lookups.employees
    teams = data.indexes.coverage.teams
    by_path = {team.path: team for team in teams}
    day = today or datetime.now(UTC).date()
    iso_day = day.isoformat()
    search = SearchQuery(query, fuzzy)
    hits: dict[tuple[str, int], CoverageAnswer] = {}

    def location(uid: str | None) -> EmployeeLocation | None:
        person = employees.get(uid) if uid else None
        if person is None:
            return None
        return EmployeeLocation(
            rhat_geo=person.rhat_geo or None, timezone=person.timezone or None
        )

    def follow(team: CoverageTeam, pos: int, match: MatchKind, seen: set[str]) -> None:
        entry = team.entries[pos]
        ended = entry.ends_on is not None and entry.ends_on < iso_day
        if isinstance(entry, DelegatedCoverage) and not ended:
            child = by_path.get(entry.team)
            if child and child.path not in seen:
                # A word or typo may discover a route, never select its target.
                labels = {key(v) for v in (entry.area, *entry.aliases)}
                found = False
                for i, row in enumerate(child.entries):
                    if row.ends_on is not None and row.ends_on < iso_day:
                        continue
                    if any(key(v) in labels for v in (row.area, *row.aliases)):
                        follow(child, i, match, seen | {child.path})
                        found = True
                if found:
                    return

        person = entry if isinstance(entry, PersonCoverage) else None
        hit = CoverageAnswer(
            entry=entry.model_copy(deep=True),
            team=team.name,
            source=team.source,
            managers=team.managers,
            reviewed=team.reviewed,
            review_state=_review_state(team.reviewed, day),
            ended=ended,
            owner_location=location(person.owner) if person else None,
            backup_location=location(person.backup) if person else None,
            match=match,
        )
        previous = hits.get((team.path, pos))
        if previous is None or _rank(hit) < _rank(previous):
            hits[team.path, pos] = hit

    for team in teams:
        for i, row in enumerate(team.entries):
            match = search.match(row.area, *row.aliases)
            if match:
                follow(team, i, match, {team.path})
    return sorted(hits.values(), key=_rank)

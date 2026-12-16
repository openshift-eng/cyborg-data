"""Cloud account contacts use the component and owner indexes together."""

import pytest

from orgdatacore import Service


def test_cloud_service_contacts(service: Service) -> None:
    contacts = service.get_cloud_service_contacts("shared-cloud")
    assert [c.owner for c in contacts] == service.get_teams_for_component(
        "shared-cloud"
    )
    team, org, group = contacts
    assert team.slack and team.slack.channels[0].channel == "#platform"
    assert len(team.escalation) == 2
    assert list(team.escalation) == service.get_team_escalation("platform-team")
    assert org.owner.type == "org"
    assert org.emails == () and org.slack is None and org.escalation == ()
    assert group.owner.type == "team_group"
    assert group.emails[0].address == "backend@example.com"

    team.slack.channels[0].types.clear()
    team.owner.ownership_types.clear()
    again = service.get_cloud_service_contacts("shared-cloud")
    assert len(again) == 3
    assert again[0].slack and again[0].slack.channels[0].types == ["main"]


@pytest.mark.parametrize(
    "name", ["missing", "unowned-cloud", "platform-api", "Shared-Cloud"]
)
def test_empty_contacts(service: Service, name: str) -> None:
    assert service.get_cloud_service_contacts(name) == []


def test_unloaded_contacts(empty_service: Service) -> None:
    assert empty_service.get_cloud_service_contacts("shared-cloud") == []


def test_exclude_contributors(service: Service) -> None:
    assert service._data is not None
    ownership = service._data.indexes.component_ownership
    ownership["shared-cloud"] = ownership["auth-service"]
    contacts = service.get_cloud_service_contacts("shared-cloud")
    assert [contact.owner.name for contact in contacts] == ["test-team"]

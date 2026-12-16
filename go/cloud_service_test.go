package orgdatacore

import (
	"reflect"
	"testing"
)

func TestGetCloudServiceContacts(t *testing.T) {
	s := setupTestService(t)
	contacts := s.GetCloudServiceContacts("shared-cloud")
	owners := s.GetTeamsForComponent("shared-cloud")
	if len(contacts) != 3 || len(owners) != 3 {
		t.Fatalf("got %d contacts for %d owners", len(contacts), len(owners))
	}
	for i, contact := range contacts {
		if !reflect.DeepEqual(contact.Owner, owners[i]) {
			t.Errorf("contact %d belongs to %+v, want %+v", i, contact.Owner, owners[i])
		}
	}
	team, org, group := contacts[0], contacts[1], contacts[2]
	if team.Slack == nil || len(team.Slack.Channels) != 1 || team.Slack.Channels[0].Channel != "#platform" {
		t.Fatalf("unexpected team Slack config: %+v", team.Slack)
	}
	if len(team.Escalation) != 2 || !reflect.DeepEqual(team.Escalation, s.GetTeamEscalation("platform-team")) {
		t.Errorf("unexpected escalation chain: %+v", team.Escalation)
	}
	if org.Owner.Type != "org" || len(org.Emails) != 0 || org.Slack != nil || len(org.Escalation) != 0 {
		t.Errorf("unexpected org contacts: %+v", org)
	}
	if group.Owner.Type != "team_group" || len(group.Emails) != 1 || group.Emails[0].Address != "backend@example.com" {
		t.Errorf("unexpected team group contacts: %+v", group)
	}

	team.Slack.Channels[0].Types[0] = "changed"
	team.Owner.OwnershipTypes[0] = "changed"
	team.Escalation[0].Name = "changed"
	again := s.GetCloudServiceContacts("shared-cloud")
	if len(again) != 3 || again[0].Slack.Channels[0].Types[0] != "main" || again[0].Escalation[0].Name != "Platform on-call" {
		t.Fatal("changing the result mutated the index")
	}
}

func TestGetCloudServiceContactsEmpty(t *testing.T) {
	s := setupTestService(t)
	for _, name := range []string{"missing", "unowned-cloud", "platform-api", "Shared-Cloud"} {
		if got := s.GetCloudServiceContacts(name); got == nil || len(got) != 0 {
			t.Errorf("expected empty contacts for %q, got %+v", name, got)
		}
	}
	if got := NewService().GetCloudServiceContacts("shared-cloud"); got == nil || len(got) != 0 {
		t.Errorf("expected empty contacts before loading, got %+v", got)
	}
}

func TestCloudServiceContactsExcludeContributors(t *testing.T) {
	s := setupTestService(t)
	ownership := s.data.Indexes.ComponentOwnership
	ownership["shared-cloud"] = ownership["auth-service"]
	contacts := s.GetCloudServiceContacts("shared-cloud")
	if len(contacts) != 1 || contacts[0].Owner.Name != "test-team" {
		t.Fatalf("expected only the owner, got %+v", contacts)
	}
}

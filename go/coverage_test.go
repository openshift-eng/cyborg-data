package orgdatacore

import (
	"testing"
	"time"
)

func TestCoverageSearch(t *testing.T) {
	s := setupTestService(t)
	hits := s.FindCoverage(" NETWORKING ", false)
	if len(hits) != 2 || hits[0].Team != "Product Marketing" || hits[0].Match != MatchExact || hits[1].Team != "Platform PM" || hits[1].Match != MatchWord {
		t.Fatalf("rank or duplicate: %+v", hits)
	}
	hit := hits[1]
	if hit.OwnerLocation == nil || hit.OwnerLocation.RhatGeo != "NA" || hit.BackupLocation == nil || hit.BackupLocation.Timezone != "America/Los_Angeles" || hit.BackupLocation.RhatGeo != "" {
		t.Fatalf("locations: %+v", hit)
	}
	for _, term := range []string{"Kubernetes", "networking Kubernetes", "gateway", "API", "ovn", "ingress", "C++", "CAFE\u0301"} {
		got := s.FindCoverage(term, false)
		if len(got) != 1 || got[0].Team != "Platform PM" {
			t.Errorf("%q => %+v", term, got)
		}
	}
	for _, term := range []string{"", "  ", "net", "gateway networking", "C#", "cafe", "APX", "kubernets netwroking", "kubernets storage"} {
		if hits := s.FindCoverage(term, true); len(hits) != 0 {
			t.Errorf("%q => %+v", term, hits)
		}
	}
	for _, term := range []string{"netwroking", "Kubernets networking", "Kubernettes", "gatewey API"} {
		if len(s.FindCoverage(term, false)) != 0 {
			t.Errorf("suggestion by default for %q", term)
		}
		got := s.FindCoverage(term, true)
		if len(got) == 0 {
			t.Errorf("missing suggestion for %q", term)
		}
		for _, hit := range got {
			if hit.Match != MatchSuggestion {
				t.Errorf("unlabeled suggestion: %+v", hit)
			}
		}
	}
}

func TestCoverageBoundaries(t *testing.T) {
	s := setupTestService(t)
	for _, tc := range []struct {
		day   string
		state ReviewState
		ended bool
	}{
		{"2026-03-19", ReviewUnconfirmed, false}, {"2026-03-20", ReviewConfirmed, false},
		{"2026-06-30", ReviewDue, false}, {"2026-07-01", ReviewOverdue, true},
	} {
		today, err := time.Parse(time.DateOnly, tc.day)
		if err != nil {
			t.Fatal(err)
		}
		hits := findCoverage(s.data, "Launch", false, today)
		if len(hits) != 1 || hits[0].ReviewState != tc.state || hits[0].Ended != tc.ended {
			t.Errorf("%s => %+v", tc.day, hits)
		}
	}
}

func TestCoverageMissingAndDelegated(t *testing.T) {
	s := setupTestService(t)
	s.data.Indexes.Coverage.Teams[1].Entries[0].Area = "Kubernetes storage"
	if len(s.FindCoverage("Kubernetes", false)) != 2 {
		t.Fatal("unrelated child consumed route")
	}
	hits := s.FindCoverage("Ingress", false)
	if len(hits) != 1 || hits[0].Team != "Product" || hits[0].OwnerLocation != nil {
		t.Fatalf("handoff: %+v", hits)
	}
	s.data.Metadata.PIIFree = true
	for _, data := range []*Data{nil, {}, s.data} {
		if len(findCoverage(data, "Networking", false, time.Now())) != 0 {
			t.Fatal("unexpected coverage")
		}
	}
}

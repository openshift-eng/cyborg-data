package orgdatacore

import (
	"encoding/json"
	"os"
	"testing"
)

func TestUnicodeCoverageSearch(t *testing.T) {
	raw, err := os.ReadFile("../testdata/coverage_search.json")
	if err != nil {
		t.Fatal(err)
	}
	var cases []struct {
		Label string
		Query string
		Match MatchKind
	}
	if err := json.Unmarshal(raw, &cases); err != nil {
		t.Fatal(err)
	}
	for _, tc := range cases {
		if got := newSearchQuery(tc.Query, false).match(tc.Label); got != tc.Match {
			t.Errorf("%q in %q: got %q, want %q", tc.Query, tc.Label, got, tc.Match)
		}
	}
}

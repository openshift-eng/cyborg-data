package orgdatacore

import (
	"encoding/json"
	"testing"
)

func TestGetCohortByName(t *testing.T) {
	service := NewService()
	service.data = &Data{
		Lookups: Lookups{
			Cohorts: map[string]Cohort{
				"HCM All": {
					UID:   "cohort1",
					Name:  "HCM All",
					Type:  "cohort",
					Group: Group{Type: GroupType{Name: "cohort"}},
				},
			},
		},
	}

	if got := service.GetCohortByName("HCM All"); got == nil || got.UID != "cohort1" {
		t.Errorf("expected cohort1, got %+v", got)
	}
	if got := service.GetCohortByName("Nonexistent"); got != nil {
		t.Errorf("expected nil, got %+v", got)
	}
}

func TestGetAllCohorts(t *testing.T) {
	service := NewService()
	service.data = &Data{
		Lookups: Lookups{
			Cohorts: map[string]Cohort{
				"A": {UID: "c1", Name: "A"},
				"B": {UID: "c2", Name: "B"},
			},
		},
	}
	if names := service.GetAllCohortNames(); len(names) != 2 {
		t.Errorf("expected 2 cohort names, got %d", len(names))
	}
	if cohorts := service.GetAllCohorts(); len(cohorts) != 2 {
		t.Errorf("expected 2 cohorts, got %d", len(cohorts))
	}
}

func TestGroupTypeVisualizeUnmarshal(t *testing.T) {
	var gt GroupType
	if err := json.Unmarshal([]byte(`{"name":"team","visualize":true,"visualize_group":["ocp","rosa"]}`), &gt); err != nil {
		t.Fatal(err)
	}
	if !gt.Visualize || len(gt.VisualizeGroup) != 2 || gt.VisualizeGroup[0] != "ocp" {
		t.Errorf("visualize not parsed: %+v", gt)
	}
}

func TestComponentVisualizeUnmarshal(t *testing.T) {
	var c Component
	raw := `{"name":"c","component":{"type":{"name":"system","visualize":true,"visualize_group":["ocp"]}}}`
	if err := json.Unmarshal([]byte(raw), &c); err != nil {
		t.Fatal(err)
	}
	if c.Type != "system" || !c.Visualize || len(c.VisualizeGroup) != 1 || c.VisualizeGroup[0] != "ocp" {
		t.Errorf("component visualize not parsed: %+v", c)
	}
}

// A top-level "type" must not prevent visualization settings from being
// decoded out of the nested type object.
func TestComponentVisualizeUnmarshalWithTopLevelType(t *testing.T) {
	var c Component
	raw := `{"name":"c","type":"system","component":{"type":{"name":"service","visualize":true,"visualize_group":["ocp"]}}}`
	if err := json.Unmarshal([]byte(raw), &c); err != nil {
		t.Fatal(err)
	}
	if c.Type != "system" {
		t.Errorf("top-level type should take precedence, got %q", c.Type)
	}
	if !c.Visualize || len(c.VisualizeGroup) != 1 || c.VisualizeGroup[0] != "ocp" {
		t.Errorf("component visualize not parsed with top-level type: %+v", c)
	}
}

// Top-level visualization settings take precedence over the nested ones.
func TestComponentVisualizeUnmarshalTopLevelPrecedence(t *testing.T) {
	var c Component
	raw := `{"name":"c","visualize":true,"visualize_group":["rosa"],"component":{"type":{"name":"system","visualize":false,"visualize_group":["ocp"]}}}`
	if err := json.Unmarshal([]byte(raw), &c); err != nil {
		t.Fatal(err)
	}
	if c.Type != "system" || !c.Visualize || len(c.VisualizeGroup) != 1 || c.VisualizeGroup[0] != "rosa" {
		t.Errorf("top-level visualize settings should win: %+v", c)
	}
}

// An explicit top-level visualize:false / visualize_group:[] must not be
// overridden by nested values; only absent keys fall back to the nested ones.
func TestComponentVisualizeExplicitTopLevelFalseAndEmpty(t *testing.T) {
	var c Component
	raw := `{"name":"c","visualize":false,"visualize_group":[],"component":{"type":{"name":"system","visualize":true,"visualize_group":["ocp"]}}}`
	if err := json.Unmarshal([]byte(raw), &c); err != nil {
		t.Fatal(err)
	}
	if c.Visualize {
		t.Errorf("explicit top-level visualize:false was overridden: %+v", c)
	}
	if len(c.VisualizeGroup) != 0 {
		t.Errorf("explicit top-level visualize_group:[] was overridden: %+v", c)
	}
	if c.Type != "system" {
		t.Errorf("nested type name not applied: %+v", c)
	}
}

// A nested type that is neither a valid type object nor a valid string is a
// decoding error, even when a top-level type is already set.
func TestComponentNestedTypeInvalidReturnsError(t *testing.T) {
	for _, raw := range []string{
		`{"name":"c","component":{"type":{"name":"system","visualize":"yes"}}}`,
		`{"name":"c","type":"system","component":{"type":{"name":"system","visualize":"yes"}}}`,
		`{"name":"c","component":{"type":42}}`,
	} {
		var c Component
		if err := json.Unmarshal([]byte(raw), &c); err == nil {
			t.Errorf("expected decoding error for %s, got %+v", raw, c)
		}
	}
}

// An empty string form is valid JSON and must not error (nor set a type).
func TestComponentNestedTypeEmptyStringOK(t *testing.T) {
	var c Component
	raw := `{"name":"c","component":{"type":""}}`
	if err := json.Unmarshal([]byte(raw), &c); err != nil {
		t.Fatal(err)
	}
	if c.Type != "" {
		t.Errorf("empty string type should not set a type: %+v", c)
	}
}

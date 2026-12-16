package orgdatacore

import (
	"slices"
	"sort"
	"time"
)

// CoverageIndex is present only on internal indexes that publish ownership.
type CoverageIndex struct {
	Version int            `json:"version"`
	Teams   []CoverageTeam `json:"teams"`
}
type CoverageTeam struct {
	Path     string          `json:"path"`
	Name     string          `json:"name"`
	Source   string          `json:"source"`
	Managers []string        `json:"managers"`
	Reviewed string          `json:"reviewed"`
	Entries  []CoverageEntry `json:"entries"`
}

type CoverageType string

const (
	CoverageProduct    CoverageType = "product"
	CoverageTechnology CoverageType = "technology"
	CoverageArea       CoverageType = "area"
	CoverageActivity   CoverageType = "activity"
	CoverageCustomer   CoverageType = "customer"
)

// CoverageEntry names either a person or a delegated team path.
type CoverageEntry struct {
	Area    string       `json:"area"`
	Type    CoverageType `json:"type"`
	Aliases []string     `json:"aliases"`
	Notes   string       `json:"notes,omitempty"`
	EndsOn  string       `json:"ends_on,omitempty"`
	Owner   string       `json:"owner,omitempty"`
	Backup  string       `json:"backup,omitempty"`
	Team    string       `json:"team,omitempty"`
}

func (e CoverageEntry) labels() []string      { return append([]string{e.Area}, e.Aliases...) }
func (e CoverageEntry) ended(day string) bool { return e.EndsOn != "" && e.EndsOn < day }

type ReviewState string

const (
	ReviewConfirmed   ReviewState = "confirmed"
	ReviewDue         ReviewState = "due"
	ReviewOverdue     ReviewState = "overdue"
	ReviewUnconfirmed ReviewState = "unconfirmed"
)

type EmployeeLocation struct {
	RhatGeo  string `json:"rhat_geo,omitempty"`
	Timezone string `json:"timezone,omitempty"`
}

type CoverageAnswer struct {
	Entry          CoverageEntry     `json:"entry"`
	Team           string            `json:"team"`
	Source         string            `json:"source"`
	Managers       []string          `json:"managers"`
	Reviewed       string            `json:"reviewed,omitempty"`
	ReviewState    ReviewState       `json:"review_state"`
	Ended          bool              `json:"ended"`
	OwnerLocation  *EmployeeLocation `json:"owner_location,omitempty"`
	BackupLocation *EmployeeLocation `json:"backup_location,omitempty"`
	Match          MatchKind         `json:"match"`
}

func quarter(day time.Time) int { return day.Year()*4 + (int(day.Month())-1)/3 }
func reviewState(reviewed string, today time.Time) ReviewState {
	day, err := time.Parse(time.DateOnly, reviewed)
	if err != nil || day.After(today) {
		return ReviewUnconfirmed
	}
	switch quarter(today) - quarter(day) {
	case 0:
		return ReviewConfirmed
	case 1:
		return ReviewDue
	default:
		return ReviewOverdue
	}
}

func (a CoverageAnswer) before(b CoverageAnswer) bool {
	if (a.Match == MatchSuggestion) != (b.Match == MatchSuggestion) {
		return a.Match != MatchSuggestion
	}
	if a.Ended != b.Ended {
		return !a.Ended
	}
	if a.Match != b.Match {
		return a.Match == MatchExact
	}
	if a.Team != b.Team {
		return a.Team < b.Team
	}
	return a.Entry.Area < b.Entry.Area
}

// FindCoverage resolves a topic in the current snapshot. Typo suggestions are opt-in.
func (s *Service) FindCoverage(query string, fuzzy bool) []CoverageAnswer {
	s.mu.RLock()
	data := s.data
	s.mu.RUnlock()
	return findCoverage(data, query, fuzzy, time.Now().UTC())
}

type coverageRow struct {
	path     string
	position int
}

type coverageLookup struct {
	data      *Data
	teams     map[string]CoverageTeam
	today     time.Time
	day       string
	hits      []CoverageAnswer
	positions map[coverageRow]int
}

func findCoverage(data *Data, query string, fuzzy bool, today time.Time) []CoverageAnswer {
	if data == nil || data.Metadata.PIIFree || data.Indexes.Coverage == nil {
		return []CoverageAnswer{}
	}
	index := data.Indexes.Coverage
	lookup := coverageLookup{
		data: data, teams: make(map[string]CoverageTeam),
		today: today.UTC(), day: today.UTC().Format(time.DateOnly),
		hits: []CoverageAnswer{}, positions: make(map[coverageRow]int),
	}
	for _, team := range index.Teams {
		lookup.teams[team.Path] = team
	}
	search := newSearchQuery(query, fuzzy)
	for _, team := range index.Teams {
		for i, entry := range team.Entries {
			if match := search.match(entry.labels()...); match != "" {
				lookup.follow(team, i, match, make(map[string]bool))
			}
		}
	}
	sort.SliceStable(lookup.hits, func(i, j int) bool { return lookup.hits[i].before(lookup.hits[j]) })
	return lookup.hits
}

func (l *coverageLookup) location(uid string) *EmployeeLocation {
	person, ok := l.data.Lookups.Employees[uid]
	if uid == "" || !ok {
		return nil
	}
	return &EmployeeLocation{RhatGeo: person.RhatGeo, Timezone: person.Timezone}
}

func (l *coverageLookup) follow(team CoverageTeam, pos int, match MatchKind, seen map[string]bool) {
	seen[team.Path] = true
	defer delete(seen, team.Path)
	entry := team.Entries[pos]
	child, ok := l.teams[entry.Team]
	if entry.Team != "" && ok && !seen[child.Path] && !entry.ended(l.day) {
		// A search term may discover a route, but only shared exact labels resolve it.
		found := false
		labels := make(map[string]bool)
		for _, label := range entry.labels() {
			labels[searchKey(label)] = true
		}
		for i, row := range child.Entries {
			if row.ended(l.day) {
				continue
			}
			for _, label := range row.labels() {
				if labels[searchKey(label)] {
					l.follow(child, i, match, seen)
					found = true
					break
				}
			}
		}
		if found {
			return
		}
	}
	entry.Aliases = slices.Clone(entry.Aliases)
	hit := CoverageAnswer{
		Entry: entry, Team: team.Name, Source: team.Source, Managers: slices.Clone(team.Managers),
		Reviewed: team.Reviewed, ReviewState: reviewState(team.Reviewed, l.today), Ended: entry.ended(l.day),
		OwnerLocation: l.location(entry.Owner), BackupLocation: l.location(entry.Backup), Match: match,
	}
	key := coverageRow{team.Path, pos}
	if old, ok := l.positions[key]; ok {
		if hit.before(l.hits[old]) {
			l.hits[old] = hit
		}
		return
	}
	l.positions[key] = len(l.hits)
	l.hits = append(l.hits, hit)
}
